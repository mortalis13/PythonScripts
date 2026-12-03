"""
Downloads audio from Video Game Music website https://downloads.khinsider.com

pip install requests beautifulsoup4 playwright
"""
import os
import time
import random

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright


URL = 'https://downloads.khinsider.com/game-soundtracks/album/...'
OUTPUT = 'downloads'

USER_AGENT = (
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:158.0) Gecko/20100101 Firefox/158.0'
)


def fetch_with_browser(url: str) -> tuple[str, dict]:
  """
  Loads the given URL in a real (Playwright-driven) browser so Cloudflare's
  JS challenge can run, then returns the rendered HTML and the resulting
  cookies so plain `requests` calls can reuse the Cloudflare clearance.

  Args:
    url (str): The URL of the page to load.

  Returns:
    tuple[str, dict]: The page HTML and a dict of cookies.
  """
  print(f'Checking {url}')
  with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    try:
      page = browser.new_page(user_agent=USER_AGENT)
      page.goto(url, wait_until='networkidle', timeout=30000)
      page.wait_for_timeout(3000)
      html = page.content()
      cookies = {c['name']: c['value'] for c in page.context.cookies()}
    finally:
      browser.close()
    
  print(f'Got {url}')
  return html, cookies


def download_file(session: requests.Session, url: str, dest_folder: str) -> None:
  """
  Downloads a file from the given URL and saves it to the specified destination folder.

  Args:
    session (requests.Session): Session holding Cloudflare clearance cookies.
    url (str): The URL of the file to download.
    dest_folder (str): The folder where the downloaded file will be saved.
  """
  if not os.path.exists(dest_folder):
    os.makedirs(dest_folder)

  filename = os.path.join(dest_folder, requests.utils.unquote(url.split('/')[-1]))
  response = session.get(url, stream=True)

  if response.status_code == 200:
    with open(filename, 'wb') as file:
      for chunk in response.iter_content(1024):
        file.write(chunk)
  else:
    print(f'Failed to download {url}')


def extract_download_cells(soup: BeautifulSoup) -> list:
  """
  Extracts all cells with class 'playlistDownloadSong' from the parsed HTML content.

  Args:
    soup (BeautifulSoup): Parsed HTML content of the page.

  Returns:
    list: List of cells containing download links.
  """
  songlist_table = soup.find('table', id='songlist')
  return songlist_table.find_all('td', class_='playlistDownloadSong')


def get_download_link(session: requests.Session, cell: BeautifulSoup) -> str:
  """
  Extracts the actual download link from the given cell.

  Args:
    session (requests.Session): Session holding Cloudflare clearance cookies.
    cell (BeautifulSoup): A cell containing a partial download link.

  Returns:
    str: The actual download link.
  """
  link_tag = cell.find('a')
  if link_tag and 'href' in link_tag.attrs:
    partial_url = link_tag['href']
    full_url = f'https://downloads.khinsider.com{partial_url}'
    print(f'> Checking for {full_url}')

    song_response = session.get(full_url)
    song_response.raise_for_status()

    song_soup = BeautifulSoup(song_response.content, 'html.parser')
    download_link_tag = song_soup.find('a', href=lambda href: href.endswith('.mp3'))

    if download_link_tag:
      return download_link_tag['href']
    else:
      print('No link found')
  return ''


def run(url: str) -> None:
  """
  Main function to scrape the download links and download the files.

  Args:
    url (str): The URL of the page to scrape.
  """
  html, cookies = fetch_with_browser(url)
  soup = BeautifulSoup(html, 'html.parser')
  download_cells = extract_download_cells(soup)

  session = requests.Session()
  session.headers.update({'User-Agent': USER_AGENT, 'Referer': url})
  session.cookies.update(cookies)

  total = len(download_cells)
  curr = 1

  print(f'Total {total}')
  print(f'Saving to "{OUTPUT}"')
  print()

  for cell in download_cells:
    download_link = get_download_link(session, cell)
    if download_link:
      print(f'URL: {download_link}, {curr}/{total}')
      download_file(session, download_link, OUTPUT)
      curr += 1
      time.sleep(random.uniform(0.2, 0.7))


run(URL)
