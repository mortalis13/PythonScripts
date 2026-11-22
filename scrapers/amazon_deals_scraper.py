"""
Scrapes Amazon 'deals' promotions data by replaying a request captured in a HAR file.

⚠️ Notes
- This script replays your own authenticated browser request (cookies/tokens from HAR).
- Tokens/cookies expire. Re-capture a HAR if you start getting 401/403.
- Be respectful: add delays, keep max pages reasonable, and follow applicable terms.

Usage:
  python amazon_deals_scraper.py --har "path/to/file.har" --out deals --max-pages 5

Outputs:
  deals.jsonl  (one JSON record per promotion)
  deals.csv    (flat table)
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import time
import webbrowser

from dataclasses import asdict, dataclass
from http.cookies import SimpleCookie

import requests

PRODUCT_PAGE = 'https://amazon.com/gp/product/{asin}'

@dataclass
class DealRecord:
  asin: str
  title: str
  deal_type: str
  deal_state: str
  deal_id: str
  deal_start: str
  deal_end: str
  basis_price: float | None
  deal_price: float | None
  savings_percent: int | None
  view_on_amazon: str


def load_har(path: str) -> dict[str, object]:
  with open(path, 'r', encoding='utf-8') as f:
    return json.load(f)


def headers_list_to_dict(headers_list: list[dict[str, str]]) -> dict[str, str]:
  return {h.get('name'): h.get('value') for h in headers_list if h.get('name')}


def query_list_to_dict(qs_list: list[dict[str, str]]) -> dict[str, str]:
  return {q.get('name'): q.get('value') for q in qs_list if q.get('name')}


def cookie_header_to_jar(cookie_header: str) -> requests.cookies.RequestsCookieJar:
  jar = requests.cookies.RequestsCookieJar()
  c = SimpleCookie()
  c.load(cookie_header)
  for k, morsel in c.items():
    jar.set(k, morsel.value)
  return jar


def sanitize_headers(raw: dict[str, str]) -> dict[str, str]:
  """Remove hop-by-hop and problematic headers; keep the important ones."""
  drop = {
    'Host',
    'Connection',
    'Content-Length',
    'Accept-Encoding',  # requests will manage decompression
    'Cookie',           # we use a cookie jar
  }
  return {k: v for k, v in raw.items() if k not in drop and v is not None}


def parse_money(obj: object) -> float | None:
  """Best-effort parse of an Amazon price object, e.g. {"price": "56.99", ...}."""
  try:
    if obj is None:
      return None
    if isinstance(obj, (int, float)):
      return float(obj)
    if isinstance(obj, str):
      return float(obj)
    if not isinstance(obj, dict):
      return None

    price = obj.get('price')
    return float(price) if price is not None else None
  except Exception:
    return None


def parse_savings_percent(deal_badge: dict[str, object]) -> int | None:
  """Extracts the discount percentage from dealBadge.label.content.fragments, e.g. '-52%'."""
  fragments = (
    (deal_badge.get('label', {}) or {}).get('content', {}) or {}
  ).get('fragments', []) or []
  text = ''.join(f.get('text', '') for f in fragments if isinstance(f, dict))
  match = re.search(r'(\d+)\s*%', text)
  return int(match.group(1)) if match else None


def extract_record(product: dict[str, object]) -> DealRecord:
  asin = product.get('asin', '')
  title = product.get('title', '') or ''

  price = product.get('price', {}) or {}
  basis_price = parse_money(price.get('basisPrice'))
  deal_price = parse_money(price.get('priceToPay'))

  deal_badge = product.get('dealBadge', {}) or {}
  savings_percent = parse_savings_percent(deal_badge)

  deal_details = product.get('dealDetails', {}) or {}
  deal_id = deal_details.get('id', '')
  deal_state = deal_details.get('state', '')
  deal_type = deal_details.get('type', '')

  link = product.get('link', '') or ''
  view_on_amazon = f'https://www.amazon.com{link}' if link.startswith('/') else link

  return DealRecord(
    asin=asin,
    title=title,
    deal_type=deal_type,
    deal_state=deal_state,
    deal_id=deal_id,
    deal_start='',
    deal_end='',
    basis_price=basis_price,
    deal_price=deal_price,
    savings_percent=savings_percent,
    view_on_amazon=view_on_amazon,
  )


def extract_products(payload: dict[str, object]) -> tuple[list[dict[str, object]], int | None]:
  products = payload.get('products') or []
  next_index = payload.get('nextIndex')
  try:
    next_index = int(next_index) if next_index is not None else None
  except Exception:
    next_index = None
  return products, next_index


def request_with_retries(
  session: requests.Session,
  url: str,
  params: dict[str, str],
  max_retries: int = 6,
  base_sleep: float = 1.0,
  jitter: float = 0.5,
  timeout: float = 30.0,
) -> requests.Response:
  last_exc = None
  
  for attempt in range(max_retries):
    try:
      r = session.get(url, params=params, timeout=timeout)
  
      if r.status_code in (429, 503, 502, 504):
        time.sleep(base_sleep * (2 ** attempt) + random.random() * jitter)
        continue
  
      r.raise_for_status()
      return r
  
    except Exception as exc:
      last_exc = exc
      time.sleep(base_sleep * (2 ** attempt) + random.random() * jitter)
  
  raise RuntimeError(f'Request failed after {max_retries} retries: {last_exc}')


def scrape(
  har_path: str,
  out_prefix: str,
  max_pages: int,
  sleep_s: float,
  min_discount: int,
  max_discount: int,
  open_in_browser: bool = False
) -> tuple[str, str]:
  har = load_har(har_path)
  entry = har['log']['entries'][0]

  req = entry['request']
  url = req['url'].split('?', 1)[0]

  raw_headers = headers_list_to_dict(req.get('headers', []))
  raw_params = query_list_to_dict(req.get('queryString', []))

  cookie_header = raw_headers.get('Cookie', '') or ''

  session = requests.Session()
  session.headers.update(sanitize_headers(raw_headers))
  if cookie_header:
    session.cookies.update(cookie_header_to_jar(cookie_header))

  jsonl_path = f'{out_prefix}.jsonl'
  csv_path = f'{out_prefix}.csv'
  selected_path = f'{out_prefix}_selected.txt'

  seen_asins = set()
  records = []

  with (
    open(jsonl_path, 'w', encoding='utf-8') as f_jsonl,
    open(csv_path, 'w', encoding='utf-8', newline='') as f_csv,
  ):
    writer: csv.DictWriter | None = None

    current_params = dict(raw_params)
    current_params.setdefault('pageSize', '30')
    current_params['startIndex'] = '0'
    next_index: int | None = None

    for page in range(max_pages):
      if page > 0:
        if next_index is not None:
          current_params['startIndex'] = str(next_index)
        else:
          ps = int(current_params.get('pageSize', '30'))
          si = int(current_params.get('startIndex', '0'))
          current_params['startIndex'] = str(si + ps)

      print(f'[Page {page+1:2}] offset {current_params["startIndex"]:3} [{url}]')

      r = request_with_retries(session, url, current_params)
      payload = r.json()

      products, next_index = extract_products(payload)
      if not products:
        break

      for item in products:
        try:
          rec = extract_record(item)
        except Exception:
          continue

        if not rec.asin or rec.asin in seen_asins:
          continue
        seen_asins.add(rec.asin)

        records.append(rec)
        
        row = asdict(rec)
        f_jsonl.write(json.dumps(row, ensure_ascii=False) + '\n')

        if writer is None:
          writer = csv.DictWriter(f_csv, fieldnames=list(row.keys()))
          writer.writeheader()
        writer.writerow(row)

      time.sleep(max(0.0, sleep_s + random.uniform(-0.2, 0.2)))
    

  # Dump selected entries by discount threshold
  with open(selected_path, 'w', encoding='utf-8') as f_selected:
    sorted_records = sorted(
      records,
      key=lambda r: (r.savings_percent if r.savings_percent is not None else -1),
      reverse=True
    )

    for rec in sorted_records:
      if rec.savings_percent is None: continue
      
      if rec.savings_percent >= min_discount and rec.savings_percent <= max_discount:
        link = PRODUCT_PAGE.format(asin=rec.asin)
        f_selected.write(f'{rec.savings_percent} :: {rec.title} :: [link] ({link})\n')
        
        if open_in_browser:
          webbrowser.open_new_tab(link)

  return jsonl_path


def main() -> None:
  print('Ensure amazon.har contains an updated deals request\n')
  print('=> Open a private tab')
  print('=> Open Dev Tools and enable XHR filter')
  print('=> Open https://amazon.com/deals')
  print('=> Scroll to load the next page')
  print('=> Check for the request to load the items. Currently /d2b/api/v1/products/search')
  print('=> Export to amazon.har')
  print()
  
  ap = argparse.ArgumentParser()
  ap.add_argument('--har', default='amazon.har', help='Path to exported HAR file (JSON)')
  ap.add_argument('--out', default='deals', help='Output prefix (default: deals)')
  ap.add_argument('--max-pages', type=int, default=50, help='Max pages to fetch (default: 50)')
  ap.add_argument('--sleep', type=float, default=1.0, help='Sleep between pages in seconds (default: 1.0)')
  
  ap.add_argument('--min-discount', type=int, default=50, help='Export deals starting with the specified discount')
  ap.add_argument('--max-discount', type=int, default=100, help='Export deals up to the specified discount')
  ap.add_argument('--open-in-browser', type=bool, default=False, help='Open selected links in the default browser')

  args = ap.parse_args()

  jsonl_path = scrape(
    har_path=args.har,
    out_prefix=args.out,
    max_pages=args.max_pages,
    sleep_s=args.sleep,
    min_discount=args.min_discount,
    max_discount=args.max_discount,
    open_in_browser=args.open_in_browser,
  )

  print(f'\nWrote {jsonl_path}')


if __name__ == '__main__':
  main()
