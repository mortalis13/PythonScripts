"""
Gets data for products from a digikey.com custom category filter.
Create a filter from a category page, and copy the URL of the first page.
The products from all pages will be saved to manifest.csv and all the images downloaded to digikey_images/

pip install -U pyquery requests lzstring seleniumbase==4.49.3

If latest seleniumbase is needed, check the script compatibility,
as the processing may fail due to specific version requirements
"""
import copy
import csv
import json
import os
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qs, urlencode, urlunparse

import seleniumbase
import requests
from pyquery import PyQuery as pq
from lzstring import LZString

def get_dir_id(url: str) -> str:
  return re.search(r'/products/filter/([^/]+/\d+)', url).group(1).replace('/', '_')

# ------------------------------------------------------------
# CONFIG
# ------------------------------------------------------------
URL = "https://www.digikey.com/en/products/filter/usb-cables/455?s=N4IgjCBcoEwAwHYqgMZQGYEMA2BnApgDQgD2UA2iAMxwCsCNIAusQA4AuUIAyuwE4BLAHYBzEAF9iAWhjIQaSPwCuRUhRC1mkkFICcchctVlIlCE3HaAbHIEATLlLBwIbTpBAhi7AJ6t8XJi4aJZAA"

OUT_DIR = "digikey_images/" + get_dir_id(URL)
MANIFEST_NAME = "manifest.csv"
PAGE_DUMP_DIR = "debug_pages"

HEADLESS = "new"           # None for default
UC_RECONNECT_TIME = 4
PAGE_READY_TIMEOUT_S = 30
POLL_INTERVAL_S = 1.0
POST_LOAD_SLEEP_S = 2.0
MAX_PAGES = None
DEFAULT_PP = 25

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

ALLOWED_HOSTS = {"mm.digikey.com", "media.digikey.com", "sc-b.digikeyassets.com"}

# ------------------------------------------------------------
# LOGGING
# ------------------------------------------------------------
def log(msg: str):
    ts = datetime.now().isoformat(timespec="seconds")
    print(f"[{ts}] {msg}")

# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------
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


def dump_source(html: str, page_num: int, suffix: str = ""):
    os.makedirs(PAGE_DUMP_DIR, exist_ok=True)
    name = f"page_{page_num:03d}{suffix}.html"
    path = os.path.join(PAGE_DUMP_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def save_debug_artifacts(sb, page_num: int, suffix: str = ""):
    os.makedirs(PAGE_DUMP_DIR, exist_ok=True)
    html = sb.driver.page_source
    dump_source(html, page_num, suffix)
    png_path = os.path.join(PAGE_DUMP_DIR, f"page_{page_num:03d}{suffix}.png")
    try:
        sb.save_screenshot(png_path)
    except Exception:
        pass


def table_row_count(html: str) -> int:
    doc = pq(html)
    best = 0
    for table in doc("table").items():
        count = len(list(table("tbody tr").items()))
        best = max(best, count)
    return best


def looks_like_verification_page(html: str) -> bool:
    low = (html or "").lower()
    signals = (
        "verificación de seguridad",
        "security verification",
        "checking if the site connection is secure",
        "captcha",
        "cloudflare",
        "verify you are human",
        "attention required",
        "just a moment",
    )
    return any(sig in low for sig in signals)


class PageLoadError(Exception):
    pass


def wait_for_listing_html(sb, page_num: int) -> str:
    last_html = ""
    last_rows = 0
    deadline = time.time() + PAGE_READY_TIMEOUT_S
    while time.time() < deadline:
        html = sb.driver.page_source
        last_html = html
        rows = table_row_count(html)
        if rows > 0:
            return html
        last_rows = rows
        time.sleep(POLL_INTERVAL_S)
    dump_source(last_html, page_num, "__timeout")
    if looks_like_verification_page(last_html):
        raise PageLoadError(
            f"Page {page_num}: listing rows never appeared; verification/challenge HTML was detected."
        )
    raise PageLoadError(
        f"Page {page_num}: listing rows never appeared within {PAGE_READY_TIMEOUT_S}s."
    )


# ------------------------------------------------------------
# DIGIKEY s= STATE ENCODE/DECODE
# ------------------------------------------------------------
class DigikeyStateCodec:
    """
    Detects whether DigiKey uses decompressFromEncodedURIComponent or
    decompressFromBase64 for the current 's' value, then reuses the same mode.
    """

    def __init__(self):
        self.lz = LZString()
        self.mode = None  # "uri" or "b64"

    def decode(self, s_value: str) -> dict:
        for mode in ("uri", "b64"):
            try:
                if mode == "uri":
                    raw = self.lz.decompressFromEncodedURIComponent(s_value)
                else:
                    raw = self.lz.decompressFromBase64(s_value)
                if not raw:
                    continue
                obj = json.loads(raw)
                self.mode = mode
                return obj
            except Exception:
                continue
        raise ValueError("Could not decode s= state with lz-string (uri/b64).")

    def encode(self, obj: dict) -> str:
        if not self.mode:
            raise ValueError("Codec mode unknown; call decode() first.")
        raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
        if self.mode == "uri":
            return self.lz.compressToEncodedURIComponent(raw)
        return self.lz.compressToBase64(raw)


def build_url_with_s(base_url: str, s_value: str) -> str:
    u = urlparse(base_url)
    qs = parse_qs(u.query)
    qs["s"] = [s_value]
    new_query = urlencode(qs, doseq=True)
    return urlunparse((u.scheme, u.netloc, u.path, u.params, new_query, u.fragment))


# ------------------------------------------------------------
# HTML LOADING
# ------------------------------------------------------------
def load_page_html(sb, url: str, page_num: int) -> str:
    log(f"Loading page {page_num}: {url}")
    t0 = time.perf_counter()
    sb.uc_open_with_reconnect(url, UC_RECONNECT_TIME)
    sb.sleep(POST_LOAD_SLEEP_S)
    html = wait_for_listing_html(sb, page_num)
    dt = time.perf_counter() - t0
    log(f"Page {page_num} loaded in {dt:.2f}s with {table_row_count(html)} rows.")
    dump_source(html, page_num)
    return html


# ------------------------------------------------------------
# PARSING
# ------------------------------------------------------------
def find_main_table(doc: pq):
    best_table = None
    best_rows = 0
    for table in doc("table").items():
        rows = len(list(table("tbody tr").items()))
        if rows > best_rows:
            best_rows = rows
            best_table = table
    return best_table, best_rows


def text_of(sel: pq) -> str:
    if sel is None:
        return ""
    try:
        return " ".join(sel.text().split())
    except Exception:
        return ""


def extract_items_from_html(html: str):
    doc = pq(html)
    table, row_count = find_main_table(doc)
    if table is None or row_count == 0:
        return []

    headers = [text_of(th) for th in table("thead th").items()]
    cleaned = []

    for tr in table("tbody tr").items():
        product_id = (
            tr.attr("data-product-id")
            or tr.attr("data-product")
            or pq(tr("[data-product-id]").eq(0)).attr("data-product-id")
            or ""
        ).strip()

        tds = [td for td in tr("td").items()]
        if not tds:
            continue

        cols = {}
        for i, td in enumerate(tds):
            key = headers[i] if i < len(headers) and headers[i] else f"col_{i}"
            cols[key] = text_of(td)

        def has_part_token(td):
            return re.search(r"\b[A-Z0-9][A-Z0-9._-]{3,60}\b", text_of(td)) is not None

        def has_product_link(td):
            return len(list(td('a[href*="/products/detail/"]').items())) > 0

        info_td = None
        for candidate in tds:
            if has_product_link(candidate):
                info_td = candidate
                break
        if info_td is None:
            for candidate in tds:
                if has_part_token(candidate):
                    info_td = candidate
                    break
        if info_td is None:
            for candidate in tds:
                if text_of(candidate):
                    info_td = candidate
                    break

        if info_td is None:
            continue

        info_text = text_of(info_td)

        product_name = ""
        m = re.search(r"\b[A-Z0-9][A-Z0-9._-]{3,60}\b", info_text)
        if m:
            product_name = m.group(0)
        if not product_name:
            a = info_td("a").eq(0)
            product_name = text_of(a)

        description = info_text
        if product_name and description.startswith(product_name):
            description = description[len(product_name):].strip()

        detail_href = (
            info_td('a[href*="/products/detail/"]').eq(0).attr("href")
            or tr('a[href*="/products/detail/"]').eq(0).attr("href")
            or ""
        )

        image_url = (
            tr('[data-standard-url]').eq(0).attr("data-standard-url")
            or tr('img[data-standard-url]').eq(0).attr("data-standard-url")
            or tr('img[data-src]').eq(0).attr("data-src")
            or tr('img').eq(0).attr("src")
            or ""
        )

        image_url = normalize_url(image_url)
        detail_url = normalize_url(detail_href)
        product_name = (product_name or "").strip()
        description = (description or "").strip()

        if product_id and product_name:
            cleaned.append({
                "product_id": product_id,
                "product_name": product_name,
                "description": description,
                "detail_url": detail_url,
                "image_url": image_url,
                "columns_json": json.dumps(cols, ensure_ascii=False),
            })

    return cleaned


# ------------------------------------------------------------
# DOWNLOAD + MANIFEST
# ------------------------------------------------------------
def ensure_manifest_header(manifest_path):
    if os.path.exists(manifest_path) and os.path.getsize(manifest_path) > 0:
        return
    with open(manifest_path, "w", newline="", encoding="utf-8") as mf:
        w = csv.writer(mf)
        w.writerow([
            "page", "row_on_page",
            "filename",
            "product_id", "product_name", "description",
            "detail_url", "image_url",
            "columns_json",
        ])


def sync_driver_cookies_to_session(sb, session: requests.Session):
    try:
        for cookie in sb.driver.get_cookies():
            session.cookies.set(
                cookie.get("name"),
                cookie.get("value"),
                domain=cookie.get("domain"),
                path=cookie.get("path", "/"),
            )
    except Exception:
        pass


def detect_ext(resp: requests.Response, url: str) -> str:
    ct = (resp.headers.get("content-type") or "").lower()
    if "png" in ct:
        return ".png"
    if "webp" in ct:
        return ".webp"
    if "jpeg" in ct or "jpg" in ct:
        return ".jpg"
    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.endswith(ext):
            return ext
    return ".jpg"


def download_images(session: requests.Session, items, page_num: int):
    os.makedirs(OUT_DIR, exist_ok=True)
    manifest_path = os.path.abspath(MANIFEST_NAME)
    ensure_manifest_header(manifest_path)

    downloaded = 0
    with open(manifest_path, "a", newline="", encoding="utf-8") as mf:
        w = csv.writer(mf)

        for row_idx, it in enumerate(items, start=1):
            img_url = it.get("image_url", "")
            if not looks_like_image_url(img_url):
                w.writerow([
                    page_num, row_idx,
                    "",
                    it["product_id"], it["product_name"], it.get("description", ""),
                    it.get("detail_url", ""), img_url,
                    it.get("columns_json", ""),
                ])
                continue

            try:
                resp = session.get(img_url, timeout=30)
            except Exception as e:
                log(f"[p{page_num}] Image request failed: {img_url} | {e}")
                w.writerow([
                    page_num, row_idx,
                    "",
                    it["product_id"], it["product_name"], it.get("description", ""),
                    it.get("detail_url", ""), img_url,
                    it.get("columns_json", ""),
                ])
                continue

            if not resp.ok:
                log(f"[p{page_num}] Skip (HTTP {resp.status_code}): {img_url}")
                w.writerow([
                    page_num, row_idx,
                    "",
                    it["product_id"], it["product_name"], it.get("description", ""),
                    it.get("detail_url", ""), img_url,
                    it.get("columns_json", ""),
                ])
                continue

            ext = detect_ext(resp, img_url)
            pid = sanitize_filename(it["product_id"], 32)
            name = sanitize_filename(it["product_name"], 80)
            desc = sanitize_filename(it.get("description", ""), 90)

            filename = f"p{page_num:03d}_{row_idx:02d}__{name}"
            if desc:
                filename += f"__{desc}"
            filename += f"__{pid}{ext}"
            filename = sanitize_filename(filename, 220)
            if not filename.lower().endswith(ext):
                filename += ext

            path = os.path.join(OUT_DIR, filename)
            if os.path.exists(path):
                path = os.path.join(
                    OUT_DIR,
                    f"p{page_num:03d}_{row_idx:02d}__{name}__{pid}__dup{ext}",
                )
                filename = os.path.basename(path)

            with open(path, "wb") as f:
                f.write(resp.content)

            downloaded += 1
            w.writerow([
                page_num, row_idx,
                filename,
                it["product_id"], it["product_name"], it.get("description", ""),
                it.get("detail_url", ""), img_url,
                it.get("columns_json", ""),
            ])

    return downloaded


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------
def main():
    log("Starting SeleniumBase + PyQuery Digi-Key scraper.")
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(PAGE_DUMP_DIR, exist_ok=True)

    parsed = urlparse(URL)
    qs = parse_qs(parsed.query)
    if "s" not in qs or not qs["s"]:
        raise SystemExit("URL must include an s= parameter.")
    s0 = qs["s"][0]

    codec = DigikeyStateCodec()
    base_state = codec.decode(s0)

    pp = DEFAULT_PP
    if isinstance(base_state, dict):
        pp = (base_state.get("5") or {}).get("pp") or DEFAULT_PP

    log(f"Decoded s= OK (mode={codec.mode}). Using pp={pp}.")

    total_rows = 0
    total_downloaded = 0
    page_num = 1
    seen_first_ids = set()

    session = requests.Session()
    session.headers.update({
        "User-Agent": UA,
        "Referer": "https://www.digikey.com/",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    })

    try:
        with seleniumbase.SB(uc=True, headless=HEADLESS) as sb:
            while True:
                if MAX_PAGES is not None and page_num > MAX_PAGES:
                    log(f"Reached MAX_PAGES={MAX_PAGES}. Stopping.")
                    break

                state = copy.deepcopy(base_state)
                state["5"] = {"p": page_num, "pp": pp}
                s_val = codec.encode(state)
                page_url = build_url_with_s(URL, s_val)

                try:
                    html = load_page_html(sb, page_url, page_num)
                except PageLoadError as e:
                    log(str(e))
                    save_debug_artifacts(sb, page_num, "__load_error")
                    break

                items = extract_items_from_html(html)
                if not items:
                    log(f"[p{page_num}] 0 parsed items. Stopping.")
                    save_debug_artifacts(sb, page_num, "__no_items")
                    break

                total_rows += len(items)
                first_id = items[0]["product_id"]
                if first_id in seen_first_ids:
                    log(f"[p{page_num}] First product_id repeated ({first_id}). Likely end / bad paging. Stopping.")
                    break
                seen_first_ids.add(first_id)

                sync_driver_cookies_to_session(sb, session)
                log(f"[p{page_num}] Parsed {len(items)} rows. Downloading images...")
                downloaded = download_images(session, items, page_num)
                total_downloaded += downloaded
                log(f"[p{page_num}] Downloaded {downloaded} images (cumulative {total_downloaded}).")

                if len(items) < pp:
                    log(f"[p{page_num}] Rows < pp ({len(items)} < {pp}). Likely last page. Stopping.")
                    break

                page_num += 1
                time.sleep(0.5)

    finally:
        session.close()

    log(f"Done. Total rows seen={total_rows}, total images downloaded={total_downloaded}.")
    log(f"Images: {os.path.abspath(OUT_DIR)}")
    log(f"Manifest: {os.path.abspath(MANIFEST_NAME)}")


if __name__ == "__main__":
    main()
