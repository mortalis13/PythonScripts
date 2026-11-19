"""
Multiple tools to process or get data from m3u playlists
"""
import os


def get_titles(m3u_file: str, is_sorted: bool = False) -> list[str]:
  items = set()
  
  with open(m3u_file, 'r', encoding='utf-8') as file:
    for line in file:
      name_tag = None
      if 'tvg-id' in line:
        name_tag = 'tvg-id'
      if 'tvg-name' in line:
        name_tag = 'tvg-name'
      
      if not name_tag: continue
      
      start_index = line.find(name_tag + '="') + len(name_tag + '="')
      end_index = line.find('"', start_index)
      
      title = line[start_index:end_index].strip()
      if not title: continue
      
      start_index = line.find('group-title="') + len('group-title="')
      end_index = line.find('"', start_index)
      
      group = line[start_index:end_index].strip()
      
      items.add(f'{group} :: {title}')
  
  result = list(items)
  if is_sorted:
    result.sort(key=lambda x: x.lower())
  
  with open(m3u_file.replace('.m3u', '_titles.txt'), 'w', encoding='utf-8') as output_file:
    previous_group = None
    for item in result:
      current_group = item.split(' :: ')[0]
      if previous_group and previous_group != current_group:
        output_file.write('\n')
      output_file.write(f'{item}\n')
      previous_group = current_group
  
  return result


def get_groups(m3u_file: str, is_sorted: bool = False) -> list[str]:
  items = set()
  
  with open(m3u_file, 'r', encoding='utf-8') as file:
    for line in file:
      if 'group-title' in line:
        start_index = line.find('group-title="') + len('group-title="')
        end_index = line.find('"', start_index)
        
        group = line[start_index:end_index].strip()
        if not group: continue
        
        items.add(group)
  
  result = list(items)
  if is_sorted:
    result.sort(key=lambda x: x.lower())
  
  with open(m3u_file.replace('.m3u', '_groups.txt'), 'w', encoding='utf-8') as output_file:
    previous_group = None
    for item in result:
      output_file.write(f'{item}\n')
    
  return result


def get_titles_by_group(m3u_file: str, group_name: str) -> list[str]:
  titles = []

  with open(m3u_file, 'r', encoding='utf-8') as file:
    lines = file.readlines()

  for line in lines:
    if 'group-title' in line:
      start_index = line.find('group-title="') + len('group-title="')
      end_index = line.find('"', start_index)
      current_group = line[start_index:end_index].strip()
      
      if current_group == group_name:
        name_tag = None
        if 'tvg-id' in line:
          name_tag = 'tvg-id'
        if 'tvg-name' in line:
          name_tag = 'tvg-name'
        
        if not name_tag: continue
        
        start_index = line.find(name_tag + '="') + len(name_tag + '="')
        end_index = line.find('"', start_index)
        title = line[start_index:end_index].strip()
        if title:
          titles.append(title)
  
  with open(m3u_file.replace('.m3u', f'_titles_by_group.txt'), 'w', encoding='utf-8') as output_file:
    for title in titles:
      output_file.write(f'{title}\n')

  return titles


def remove_groups_from_playlist(m3u_file: str, groups: str) -> None:
  group_list = [group.strip() for group in groups.strip().split('\n')]
  
  with open(m3u_file, 'r', encoding='utf-8') as file:
    lines = file.readlines()
  
  with open(m3u_file, 'w', encoding='utf-8') as file:
    skip = False
    for line in lines:
      if line.startswith('#EXTINF:'):
        skip = any(group in line for group in group_list)
      if not skip:
        file.write(line)
      if line.strip() == '':
        skip = False


def extract_entries_with_groups(m3u_file: str, groups: str) -> list[str]:
  group_list = [group.strip() for group in groups.strip().split('\n')]
  
  extracted_entries = []
  with open(m3u_file, 'r', encoding='utf-8') as file:
    lines = file.readlines()
  
  
  for i in range(len(lines)):
    if lines[i].startswith('#EXTINF:'):
      for group_title in group_list:
        if f'group-title="{group_title}"' in lines[i]:
          extracted_entries.append(lines[i])
          extracted_entries.append(lines[i + 1])
          break
  
  new_file = m3u_file.replace('.m3u', '_extracted.m3u')
  with open(new_file, 'w', encoding='utf-8') as output_file:
    output_file.write('#EXTM3U\n')
    for entry in extracted_entries:
      output_file.write(entry)
  
  print(f'Saved to "{new_file}"')


def split_m3u_by_size(file_path: str, max_size_mb: int = 10) -> None:
  def write_part(file_path: str, part_number: int, lines: list[str]) -> None:
    """
    Writes a part of the m3u file to a new file.

    Args:
      file_path (str): The path to the original m3u file.
      part_number (int): The part number to be written.
      lines (list[str]): The lines to be written to the part file.
    """
    base_name, ext = os.path.splitext(file_path)
    part_file_path = f'{base_name}_part{part_number}{ext}'
    with open(part_file_path, 'w', encoding='utf-8') as part_file:
      part_file.writelines(lines)
      
  max_size_bytes = max_size_mb * 1024 * 1024
  part_number = 1
  current_size = 0
  current_part = []

  with open(file_path, 'r', encoding='utf-8') as file:
    for line in file:
      line_size = len(line.encode('utf-8'))
      if current_size + line_size > max_size_bytes:
        write_part(file_path, part_number, current_part)
        part_number += 1
        current_size = 0
        current_part = []
      current_part.append(line)
      current_size += line_size

    if current_part:
      write_part(file_path, part_number, current_part)


def run():
  # Channel titles with tvg-id or tvg-name, saves to _titles.txt
  data = get_titles('../data/playlist.m3u', is_sorted=True)
  
  # Channel groups with group-title, saves to _groups.txt
  data = get_groups('../data/playlist.m3u', is_sorted=True)
  
  # Channel titles having specific group-title, saves to _titles_by_group.txt
  data = get_titles_by_group('../data/playlist.m3u', 'Music')
  
  [print(item) for item in data]
  
  # Removes all channels entries having specified groups, modifies the original file
  # remove_groups_from_playlist('../data/playlist.m3u', 'Comedy\nCulture')
  
  # Creates a new playlist with channels belonging to specified groups as _extracted.m3u
  # extract_entries_with_groups('../data/playlist.m3u', 'Comedy\nCulture')
  
  # Splits large playlists preserving channel entries boundaries into files as _partN.m3u
  # split_m3u_by_size('../data/playlist.m3u', max_size_mb=10)

run()
