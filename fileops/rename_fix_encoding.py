"""
Fixes encoding in file names from a folder
"""
import os

from modules.file_system_functions import *

path = "c:/dir"

from_enc = 'latin1'
to_enc = 'utf8'

def run():
  print(f'Trying to fix encoding {from_enc} -> {to_enc} for files in folder: "{path}"')
  files_list = get_filenames(path)
  
  i = 0
  for file_name in files_list:
    new_name = file_name.encode(from_enc).decode(to_enc)
    
    from_name = path + '/' + file_name
    to_name = path + '/' + new_name
    
    if new_name != file_name:
      os.rename(from_name, to_name)
      i += 1
  
  print(f'Fixed {i} files')

run()
