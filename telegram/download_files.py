"""
Downloads all files with an extension from a channel

"sync" import is needed for the correct client functioning

pip install telethon
"""
from telethon import TelegramClient, sync

channel_id = -100123123123  # Get with IDBot

api_id = 12341234
api_hash = '12341234123412341234123412341234'

extension = 'zip'

client = TelegramClient('client_session', api_id, api_hash)
client.start()


messages = client.iter_messages(channel_id)
total = client.get_messages(channel_id, 0).total

i = 0
for message in messages:
  i += 1
  print(f'[{i:5}/{total}] {str(message.date).replace("+00:00","")} {message.id}')

  try:
    if not message.document: continue
    
    for attr in message.document.attributes:
      if not hasattr(attr, 'file_name'): continue
      
      file_name = attr.file_name.strip()
      if file_name.lower().endswith(f'.{extension}'):
        print(attr.file_name)
        message.download_media()
  
  except Exception as ex:
    print(f'    [ERROR]: {ex}')
