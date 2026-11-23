"""
Gets products data from digikey.com custom category filters.
Create a filter from a category page, and copy the URL of the first page.
The products from all pages will be saved to manifest.csv and all the images downloaded to digikey_images/

pip install -U lzstring playwright
playwright install
"""
import csv
import os
import re
import time
import json

from copy import deepcopy
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit, urljoin, urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
from lzstring import LZString

# -----------------------------
# CONFIG
# -----------------------------
URL = "https://www.digikey.com/en/products/filter/usb-cables/455?s=N4IgjCBcoEwAwHYqgMZQGYEMA2BnApgDQgD2UA2iAMxwCsCNIAusQA4AuUIAyuwE4BLAHYBzEAF9iAWhjIQaSPwCuRUhRC1mkkFICcchctVlIlCE3HaAbHIEATLlLBwIbTpBAhi7AJ6t8XJi4aJZAA"

OUT_DIR = "digikey_images"
MANIFEST_NAME = "manifest.csv"

HEADLESS = False
NAV_TIMEOUT_MS = 300_000
ROW_TIMEOUT_MS = 300_000
POST_LOAD_SLEEP_MS = 300_000
DEFAULT_TIMEOUT_MS = 300_000

PAGE_SIZE = 25

# 0 means continue until a page returns no new products.
MAX_PAGES = 0

# Speed-up for listing page load (keep images; block only fonts/media)
BLOCK_FONTS_MEDIA_ON_LISTING_LOAD = True

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

ALLOWED_HOSTS = {"mm.digikey.com", "media.digikey.com", "sc-b.digikeyassets.com"}

lzstring = LZString()


# -----------------------------
# LOGGING
# -----------------------------
def log(msg: str):
    ts = datetime.now().isoformat(timespec="seconds")
    print(f"[{ts}] {msg}")

# -----------------------------
# HELPERS
# -----------------------------
def normalize_url(u: str) -> str:
    if not u:
        return ""
    u = u.strip()
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return urljoin("https://www.digikey.com", u)
    return u

def looks_like_image_url(u: str) -> bool:
    try:
        p = urlparse(u)
        if p.scheme not in ("http", "https"):
            return False
        if p.netloc.lower() not in ALLOWED_HOSTS:
            return False
        return re.search(r"\.(jpg|jpeg|png|webp)(\?.*)?$", p.path, re.I) is not None
    except Exception:
        return False

def sanitize_filename(s: str, max_len: int = 140) -> str:
    s = (s or "").strip()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[\\/:*?\"<>|]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if len(s) > max_len:
        s = s[:max_len].rstrip("_")
    return s or "unknown"

def try_accept_cookies(page) -> bool:
    candidates = [
        "Accept All", "Accept all", "I Accept", "Agree", "Allow all",
        "Aceptar", "Aceptar todo", "Aceptar todas", "Aceptar todas las cookies", "Permitir todas",
    ]
    for text in candidates:
        try:
            btn = page.get_by_role("button", name=text)
            if btn.count() > 0:
                btn.first.click(timeout=1500)
                log(f"Cookie consent clicked: '{text}'")
                return True
        except Exception:
            pass
    for text in candidates:
        try:
            loc = page.locator(f"text={text}")
            if loc.count() > 0:
                loc.first.click(timeout=1500)
                log(f"Cookie consent clicked (text match): '{text}'")
                return True
        except Exception:
            pass
    return False

def save_debug(page):
    os.makedirs(OUT_DIR, exist_ok=True)
    page.screenshot(path=os.path.join(OUT_DIR, "debug.png"), full_page=True)
    with open(os.path.join(OUT_DIR, "debug.html"), "w", encoding="utf-8") as f:
        f.write(page.content())
    with open(os.path.join(OUT_DIR, "debug_url.txt"), "w", encoding="utf-8") as f:
        f.write(page.url)
    log(f"Debug saved to {OUT_DIR}/debug.*")

# LZString
def get_filter_state(url: str) -> dict:
    """Decode DigiKey's LZString-compressed `s` URL parameter."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))

    encoded_state = query.get("s")
    if not encoded_state:
        return {}

    decoded = lzstring.decompressFromEncodedURIComponent(encoded_state)
    if not decoded:
        raise ValueError("The DigiKey `s` parameter could not be decompressed.")

    try:
        state = json.loads(decoded)
    except json.JSONDecodeError as exc:
        raise ValueError(f"The decompressed DigiKey state is not valid JSON: {decoded}") from exc

    if not isinstance(state, dict):
        raise ValueError(f"Expected DigiKey filter state to be an object, got: {state!r}")

    return state

def build_page_url(
    original_url: str,
    original_state: dict,
    page_number: int,
    page_size: int = PAGE_SIZE,
) -> str:
    """
    Preserve all existing DigiKey filters and sorting, but replace pagination state.
    DigiKey pagination state:
        "5": {
            "p": <1-based page number>,
            "pp": <products per page>
        }
    """
    if page_number < 1:
        raise ValueError("page_number must be at least 1")

    state = deepcopy(original_state)
    state["5"] = {
        "p": page_number,
        "pp": page_size,
    }

    # Compact JSON is important because this value is compressed.
    state_json = json.dumps(state, separators=(",", ":"), ensure_ascii=False)
    encoded_state = lzstring.compressToEncodedURIComponent(state_json)

    parts = urlsplit(original_url)
    query_items = parse_qsl(parts.query, keep_blank_values=True)

    # Preserve any unrelated URL parameters while replacing `s`.
    new_query_items = [(key, value) for key, value in query_items if key != "s"]
    new_query_items.append(("s", encoded_state))
    new_query = urlencode(new_query_items)

    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))

# -----------------------------
# FAST PARSING (single JS pass)
# - choose "first meaningful" cell per row (not td:first-child)
# -----------------------------
def extract_page_items(page):
    t0 = time.perf_counter()
    log("Parsing started (single JS pass; first meaningful cell per row)...")

    js = r"""
    (trs) => trs.map((tr) => {
        const productId =
            tr.getAttribute("data-product-id") ||
            tr.dataset.productId ||
            tr.querySelector("[data-product-id]")?.getAttribute("data-product-id") ||
            "";

        const tds = Array.from(tr.querySelectorAll("td"));

        const hasPartToken = (td) => {
            const txt = (td.textContent || "").trim();
            return /\b[A-Z0-9][A-Z0-9._-]{3,60}\b/.test(txt);
        };

        const hasProductLink = (td) =>
            !!td.querySelector('a[href*="/products/detail/"], a[href*="/products/detail"]');

        let infoTd =
            tds.find(hasPartToken) ||
            tds.find(hasProductLink) ||
            tds.find(td => (td.textContent || "").trim().length > 0) ||
            null;

        const infoText = (infoTd?.textContent || "").trim();

        let productName = "";
        const m = infoText.match(/\b[A-Z0-9][A-Z0-9._-]{3,60}\b/);
        if (m) productName = m[0];

        if (!productName) {
            const a = infoTd?.querySelector("a");
            productName = (a?.textContent || "").trim();
        }

        let description = infoText;
        if (productName && description.startsWith(productName)) {
            description = description.slice(productName.length).trim();
        }

        // Full image URL (prefer data-standard-url)
        const stdEl = tr.querySelector("[data-standard-url]");
        const imgUrl =
            stdEl?.getAttribute("data-standard-url") ||
            tr.querySelector("img[data-standard-url]")?.getAttribute("data-standard-url") ||
            tr.querySelector("img")?.getAttribute("src") ||
            "";

        return {
            product_id: productId,
            product_name: productName,
            description,
            image_url: imgUrl
        };
    })
    """

    rows = page.locator("table tbody tr")
    items = rows.evaluate_all(js)

    cleaned = []
    missing_id = missing_name = missing_img = 0
    for it in items:
        pid = (it.get("product_id") or "").strip()
        name = (it.get("product_name") or "").strip()
        desc = (it.get("description") or "").strip()
        img = normalize_url(it.get("image_url") or "")

        if not pid:
            missing_id += 1
        if not name:
            missing_name += 1
        if not img:
            missing_img += 1

        if pid and name and img:
            cleaned.append({"product_id": pid, "product_name": name, "description": desc, "image_url": img})

    dt = time.perf_counter() - t0
    log(f"Parsing finished in {dt:.2f}s | scanned={len(items)} kept={len(cleaned)} "
        f"missing_id={missing_id} missing_name={missing_name} missing_img={missing_img}")
    if items:
        for i, raw in enumerate(items[:2]):
            log(f"Raw sample {i+1}: id='{raw.get('product_id','')}', name='{raw.get('product_name','')}', img='{str(raw.get('image_url',''))[:80]}...'")
    if cleaned:
        log(f"Kept sample: name='{cleaned[0]['product_name']}', id={cleaned[0]['product_id']}, img='{cleaned[0]['image_url'][:70]}...'")

    return cleaned


def extract_all_pages(page, filtered_url: str):
    """Generate a separate LZString-filtered URL for each page."""
    def item_key(item: dict) -> str:
        return (item.get("product_id") or item.get("product_name") or item.get("image_url") or "").strip()
    
    original_state = get_filter_state(filtered_url)
    log("Decoded filter state: " + json.dumps(original_state, separators=(",", ":"), ensure_ascii=False))

    all_items = []
    seen_products = set()
    previous_signature = None

    page_number = 1

    while True:
        if MAX_PAGES and page_number > MAX_PAGES:
            log(f"Reached MAX_PAGES={MAX_PAGES}")
            break

        page_url = build_page_url(original_url=filtered_url, original_state=original_state, page_number=page_number, page_size=PAGE_SIZE)

        log(f"Loading encoded page {page_number}...")
        log(f"Page URL: {page_url}")

        try:
            page.goto(page_url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
            page.wait_for_selector("table tbody tr", timeout=ROW_TIMEOUT_MS)
            # Give the React table and lazy image attributes a shortstabilization period.
            page.wait_for_timeout(750)
        except PWTimeout:
            log(f"Timed out loading encoded page {page_number}.")
            save_debug(page)
            break

        current_items = extract_page_items(page)
        
        if not current_items:
            log(f"Page {page_number} returned no products. Pagination complete.")
            break

        # Detect a failed cursor that returns the previous page again.
        signature = tuple(item_key(item) for item in current_items[:5])

        if signature and signature == previous_signature:
            log(f"Page {page_number} repeats the previous page. Stopping to avoid duplicate downloads.")
            save_debug(page)
            break

        previous_signature = signature
        new_items = []

        for item in current_items:
            key = item_key(item)
            if not key: continue
            if key in seen_products: continue

            seen_products.add(key)
            new_items.append(item)
            all_items.append(item)

        log(f"Page {page_number}: parsed={len(current_items)}, new={len(new_items)}, total={len(all_items)}")

        # A partial page normally indicates the final page.
        if len(current_items) < PAGE_SIZE:
            log(f"Page {page_number} contains only {len(current_items)} products; last page reached.")
            break

        # If DigiKey returned products but none were new, the encoded
        # cursor was ignored or pagination has wrapped around.
        if not new_items:
            log(f"Page {page_number} produced no new products. Stopping.")
            break

        page_number += 1
        time.sleep(0.5)

    return all_items

# -----------------------------
# DOWNLOAD
# Filename: {idx}__{name}__{desc}__{product_id}.ext  (ID at END)
# -----------------------------
def download_images(context, items):
    os.makedirs(OUT_DIR, exist_ok=True)
    # Manifest will be saved in the script's folder, not under images
    manifest_path = os.path.abspath(MANIFEST_NAME)
    downloaded = []

    log(f"Download started for up to {min(25, len(items))} images...")

    t0 = time.perf_counter()
    with open(manifest_path, "w", newline="", encoding="utf-8") as mf:
        manifest = csv.writer(mf)
        manifest.writerow(["filename", "product_id", "product_name", "description", "image_url"])

        for idx, it in enumerate(items, start=1):
            pid_raw = it["product_id"]
            name_raw = it["product_name"]
            desc_raw = it.get("description", "")
            img_url = it["image_url"]

            if not looks_like_image_url(img_url):
                log(f"Skip (non-image/host): {img_url}")
                continue

            resp = context.request.get(
                img_url,
                headers={
                    "User-Agent": UA,
                    "Referer": "https://www.digikey.com/",
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                },
                timeout=NAV_TIMEOUT_MS
            )
            if not resp.ok:
                log(f"Skip (HTTP {resp.status}): {img_url}")
                continue

            data = resp.body()
            ct = (resp.headers.get("content-type") or "").lower()
            ext = ".jpg"
            if "png" in ct:
                ext = ".png"
            elif "webp" in ct:
                ext = ".webp"
            elif "jpeg" in ct or "jpg" in ct:
                ext = ".jpg"

            pid = sanitize_filename(pid_raw, 32)
            name = sanitize_filename(name_raw, 80)
            desc = sanitize_filename(desc_raw, 90)

            filename = f"{idx:02d}__{name}"
            if desc:
                filename += f"__{desc}"
            filename += f"__{pid}{ext}"  # <-- ID at end

            filename = sanitize_filename(filename, 220)
            if not filename.lower().endswith(ext):
                filename += ext

            path = os.path.join(OUT_DIR, filename)
            if os.path.exists(path):
                path = os.path.join(OUT_DIR, f"{idx:02d}__{name}__{pid}__dup{ext}")
                filename = os.path.basename(path)

            with open(path, "wb") as f:
                f.write(data)

            downloaded.append(path)
            manifest.writerow([filename, pid_raw, name_raw, desc_raw, img_url])
            log(f"Downloaded {len(downloaded):02d}: {filename}")
            time.sleep(0.5)

    dt = time.perf_counter() - t0
    log(f"Download finished: {len(downloaded)} images in {dt:.2f}s")
    log(f"Output folder: {os.path.abspath(OUT_DIR)}")
    log(f"Manifest: {os.path.abspath(manifest_path)}")

    return downloaded

# -----------------------------
# MAIN
# -----------------------------
def main():
    log("Starting script.")
    os.makedirs(OUT_DIR, exist_ok=True)

    with sync_playwright() as p:
        log("Launching Chromium...")

        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(user_agent=UA, locale="en-US")
        page = context.new_page()

        page.set_default_timeout(DEFAULT_TIMEOUT_MS)
        page.set_default_navigation_timeout(NAV_TIMEOUT_MS)

        if BLOCK_FONTS_MEDIA_ON_LISTING_LOAD:
            log("Blocking fonts/media for faster listing load (keeping images)...")
            def block_some(route):
                resource_type = route.request.resource_type
                if resource_type in ("font", "media"):
                    route.abort()
                else:
                    route.continue_()
            page.route("**/*", block_some)

        items = extract_all_pages(page, URL)

        if not items:
            save_debug(page)
            browser.close()
            raise RuntimeError("No products were parsed from any encoded page.")

        log(f"All pages extracted. Unique products={len(items)}")

        download_images(context, items)
        browser.close()

    log("Done.")

if __name__ == "__main__":
    main()
