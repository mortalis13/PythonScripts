# Downloads a file from rapidgator.net using its API
# Accepts file ID or the full link that includes file ID
# Extracts rar archives and renames files if 'map' file with full names is present

# pip install requests rarfile

import os
import re
import sys
import difflib

import requests
import rarfile

EMAIL = ''
PASS = ''

EXTRACT_ARCHIVES = False
EXTRACT_NAME_MAPPING_FILE = 'map'


def normalize_filename(val):
  symbols = [':', '\"', '?', '*', '¿', '¡', '<', '>', '/', '\\', '|']
  for sym in symbols:
    val = val.replace(sym, '.')
  return val

def format_size(byte_size, max_unit=''):
  byte_size = int(byte_size)
  for unit in ['B', 'K', 'M', 'G', 'T', 'P', 'E', 'Z']:
    if abs(byte_size) < 1024.0 or unit == max_unit:
      fmt = '{:.2f} {}'
      if unit == 'B':
        fmt = '{:d} {}'
      res = fmt.format(byte_size, unit)
      return res
    byte_size /= 1024.0
  return '{:.2f} {}'.format(byte_size, 'Yi')


def extract(archive_name):
  if not archive_name.endswith('.rar'):
    print('Only RAR is supported for extraction')
    return
  current_dir = os.getcwd()
  
  mapping_path = os.path.join(current_dir, EXTRACT_NAME_MAPPING_FILE)
  if not os.path.exists(mapping_path):
    print(f'No mapping file "{EXTRACT_NAME_MAPPING_FILE}"')
    return

  archive_path = os.path.join(current_dir, archive_name)
  if not os.path.exists(archive_path):
    print(f'Archive not found: {archive_name}')
    return

  # Fuzzy match the archive name to the list of full names
  with open(mapping_path, 'r', encoding='utf-8') as f:
    full_names = [line.strip() for line in f.readlines()]

  full_name = os.path.splitext(archive_name)[0]
    
  base = os.path.splitext(archive_name)[0].replace('-', ' ').replace('_', ' ').lower()
  matches = difflib.get_close_matches(base, [fn.lower() for fn in full_names], n=1, cutoff=0.1)
  
  if not matches:
    print(f'No close match found for archive: {archive_name}')

  else:  
    for fn in full_names:
      if fn.lower() == matches[0]:
        full_name = normalize_filename(fn)
        break

  # Extract archive
  with rarfile.RarFile(archive_path) as rf:
    rf.extractall(current_dir)
    extracted_files = rf.namelist()

  # Rename extracted files
  for extracted_file in extracted_files:
    extracted_path = os.path.join(current_dir, extracted_file)
    _, ext = os.path.splitext(extracted_file)
    
    new_name = full_name + ext
    new_path = os.path.join(current_dir, new_name)
    
    if not os.path.exists(new_path):
      os.rename(extracted_path, new_path)


def login():
  print('login()')
  url = 'http://rapidgator.net/api/v2/user/login?login={}&password={}'.format(EMAIL, PASS)
  headers = {'User-Agent': "Magic Browser"}
  resp = requests.get(url, headers=headers)
  
  if resp.status_code == 200 and resp.json():
    jresp = resp.json()['response']
    if not jresp:
      print('[SKIP], not jresp, details: ' + str(resp.json()))
      return None
    token = jresp['token']
    print('token: "{}"'.format(token))
    return token
  else:
    print('[ERROR] Incorrect login')
  
  return None


def download_file(file_id, user_token):
  print(f'download_file() {file_id}')
  headers = {'User-Agent': "Magic Browser"}
  
  # -------- Connect
  url = 'http://rapidgator.net/api/v2/file/download?file_id={}&token={}'.format(file_id, user_token)
  
  print('[REQ] {}'.format(url))
  try:
    resp = requests.get(url, timeout=20, headers=headers)
  except Exception as ex:
    print(f'[SKIP] Request error: {ex}')
    return False
  
  if resp.status_code != 200:
    print('[SKIP], status_code: {}, text: {}'.format(resp.status_code, resp.text))
    return False
    
  jresp = resp.json()['response']
  if not jresp:
    print('[ERROR]: "' + resp.json()['details'] + '"')
    print(resp.json())
    return False
  
  # --------- Download
  url = jresp['download_url']
  print('== download_url: ' + url)

  print('\n[REQ] {}'.format(url))
  try:
    resp = requests.get(url, stream=True, headers=headers)
  except:
    print(f'[SKIP] Request error: {ex}')
    return False
  print(resp.headers)
  
  total_bytes = -1
  fp = file_id
  
  try:
    if resp.headers['Content-Type'] == 'application/json':
      print('[SKIP] error in download: ' + str(resp.json()))
      return False
    if resp.headers['Content-Disposition']:
      fp = re.findall('filename="(.+)"', resp.headers['Content-Disposition'])
      if len(fp):
        fp = fp[0]
    total_bytes = resp.headers['Content-Length']
  except:
    print('[ERROR]: Processing headers')
  
  print('\nWriting to "{}"'.format(fp))
  done = 0

  with open(fp, 'wb') as f:
    try:
      print('[DONE] {} / {}     \r'.format(format_size(done), format_size(total_bytes)), end='')
      for chunk in resp.iter_content(2**20):
        done += f.write(chunk)
        print('[DONE] {} / {}     \r'.format(format_size(done), format_size(total_bytes)), end='')
      print()
    except Exception as e:
      print(f'\n[SKIP] Exception reading data: {e}')
      return False
  
  # --------- Post process
  if EXTRACT_ARCHIVES:
    is_archive_part = re.search(r'\.part\d+\.rar$', fp, re.IGNORECASE)
    if not is_archive_part:
      extract(fp)
  
  return True


def run():
  if len(sys.argv) < 2:
    print('Specify file id')
    return
  
  file_id = sys.argv[1]
  if file_id.startswith('https:'):
    file_id = re.findall(r'https://rapidgator.net/file/(\w+)', file_id)[0]
  user_token = login()
  
  if not user_token:
    print('\nError getting user token\n')
    return
  
  res = download_file(file_id, user_token)
  if res:
    print('Downloading finished')


run()
