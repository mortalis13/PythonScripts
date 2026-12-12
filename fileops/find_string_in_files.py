"""
Finds text by a pattern in all files from a directory and writes result to a text file
"""
import re

from modules.file_system_functions import *

path = "c:/dir"
out_file = "c:/find_result.txt"

pattern = r'text(\d\d)_\d{4}.pdf'

def find_in_file(file_path, pattern, group=False):
  with open(file_path, 'r', encoding='utf-8') as f:
    doc = f.read()
  
  match = re.search(pattern, doc)
  if not match:
    return None
  
  return match.group(group)


def run():
  files = get_filepaths_in_tree(path)
  
  with open(out_file, 'w', encoding='utf-8') as f:
    for item in files:
      text = find_in_file(item, pattern, group=1)
      if text:
        f.write(text + '\n')

run()
