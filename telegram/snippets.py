"""
Various simple operations on channels

"sync" import is needed for the correct client functioning

pip install telethon
"""
from telethon import TelegramClient, sync
from telethon.tl.functions.channels import GetFullChannelRequest

channel_id = -100123123123  # Get with IDBot

api_id = 12341234
api_hash = '12341234123412341234123412341234'

client = TelegramClient('client_session', api_id, api_hash)
client.start()


# Number of messages
total = client.get_messages(channel_id, 0).total
print(f'Total messages: {total}')


# Number of subscribers
channel = client.get_entity(channel_id)
info = client(GetFullChannelRequest(channel=channel))
users = info.full_chat.participants_count

print(info.chats[0].title)
print(users)
