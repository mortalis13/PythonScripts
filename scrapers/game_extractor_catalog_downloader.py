# Downloads the specs.html pages for the games referenced on the Game Extractor main page
# Only downloads new pages, not already present locally
# Resulting index.html lists all the downloaded links

# pip install requests beautifulsoup4 playwright

import os
import re
import shutil
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

BASE_URL = "https://watto.org/game_extractor.html"
DOMAIN = "www.watto.org"
OUTPUT_DIR = "game_extractor_specs"

def sanitize_filename(url):
    parsed = urlparse(url)
    fname = parsed.path.strip("/").replace("/", "_")
    if parsed.query:
        params = []
        for pair in parsed.query.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                params.append(f"{k}_{v}")
            else:
                params.append(pair)
        fname += "_" + "_".join(params)
    if not fname:
        fname = "index"
    if not fname.endswith(".html"):
        fname += ".html"
    fname = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', fname)
    return fname

def get_specs_links_from_main(html):
    soup = BeautifulSoup(html, "html.parser")
    url_to_tags = {}
    for a in soup.find_all("a", href=True):
        href = a['href']
        if href.startswith("http") and DOMAIN not in href:
            continue
        if href.startswith("#"):
            continue
        full_url = urljoin(BASE_URL, href)
        parsed = urlparse(full_url)
        if DOMAIN in parsed.netloc and parsed.path.endswith("specs.html"):
            url_to_tags.setdefault(full_url, []).append(a)
    
    unique_urls = list(url_to_tags.keys())
    return unique_urls

def save_rendered_page(playwright, url, out_path):
    browser = playwright.chromium.launch()
    page = browser.new_page()
    page.goto(url, wait_until="networkidle")
    html = page.content()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    browser.close()

def save_styles():
    url = 'https://www.watto.org/style.css'
    resp = requests.get(url)
    resp.raise_for_status()
    text = resp.text
    
    out_path = os.path.join(OUTPUT_DIR, 'style.css')
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)

def save_index(original_html, downloaded_links, url_to_local, output_dir):
    soup = BeautifulSoup(original_html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a['href']
        full_url = urljoin(BASE_URL, href)
        if full_url in downloaded_links:
            a['href'] = url_to_local[full_url]
    main_out_path = os.path.join(output_dir, "index.html")
    with open(main_out_path, "w", encoding="utf-8") as f:
        f.write(str(soup))

def run():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    resp = requests.get(BASE_URL)
    resp.raise_for_status()
    main_html = resp.text

    save_styles()

    links = get_specs_links_from_main(main_html)
    total = len(links)
    print(f"Found {total} specs.html links")
    
    i = 1

    url_to_local = {}
    downloaded_links = set()
    
    with sync_playwright() as p:
        for url in links:
            fname = sanitize_filename(url)
            out_path = os.path.join(OUTPUT_DIR, fname)
            
            if not os.path.exists(out_path):
                print(f"[{i}/{total}] {url} -> {out_path}")
                save_rendered_page(p, url, out_path)
            
            url_to_local[url] = fname
            downloaded_links.add(url)
            i += 1

    save_index(main_html, downloaded_links, url_to_local, OUTPUT_DIR)
    print(f"Done. Open {os.path.join(OUTPUT_DIR, 'index.html')} in your browser")


run()
    