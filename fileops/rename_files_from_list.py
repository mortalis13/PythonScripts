"""
Renames all files in a folder to the names from a text file
"""
import os

from modules.file_system_functions import *
from modules.general_functions import *

path = "c:/dir"
rename_list = "c:/file_names.txt"

def run():
  filenames_src = []
  with open(rename_list, 'r', encoding='utf-8') as file:
    for line in file:
      line = normalize_filename(line.strip())
      filenames_src.append(line)
  
  filenames_dest = get_filenames(path)
  
  i = 0
  for dest_file in filenames_dest:
    source_name = filenames_src[i]
    
    from_name = path + "/" + dest_file
    to_name = path + "/" + source_name
    
    os.rename(from_name, to_name)
    i += 1
  
  print(f'Renamed {i} files')

run()
