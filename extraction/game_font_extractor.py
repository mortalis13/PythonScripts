# Extracts fonts from the Assassin's Creed game data
# Use a tool that extracts the corresponding data file (e.g. Ubisoft Forge and Data tools by Delutto)
# and follow this chain:
# Game_Folder -> DataPC.forge -> 114-Game Bootstrap Settings.data -> 40-Font Manager ACVI.1641561018

import os

data_path = '../data/40-Font Manager ACVI.1641561018'
out_dir = '../data/fonts'


def save_data(source_file, save_path):
  if not os.path.exists(os.path.dirname(save_path)):
    os.makedirs(os.path.dirname(save_path))
  
  with open(save_path, 'wb') as output_file:
    data_size = source_file.read(4)
    data_size = int.from_bytes(data_size, 'little')
    output_file.write(source_file.read(data_size))
  
  print(f'Saved file: {save_path}')


def run():
  data_file = open(data_path, 'rb')

  start_marker = b'\xec\xa7\xa6\x70'
  finder = b''
  i = 1

  while True:
    b = data_file.read(1)
    if not b:
      break
    
    finder += b
    if finder.endswith(start_marker):
      save_data(data_file, f'{out_dir}/Font_{i}.ttf')
      finder = b''
      i += 1
    
  print(f'Saved total of {i-1} files')

  data_file.close()


run()
