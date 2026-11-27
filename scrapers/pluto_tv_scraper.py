# Tools for processing Pluto TV channel streams

# [Get channels]
# Finds all channels from Pluto TV by location
# and save the data to a JSON file grouped by categories, with channels names and URLs

# The GEO_IP value has to be adjusted according to the location
# It can be ontained from a VPN connection of proxy IP lists

# [Get streams playlist]
# Creates a m3u playlist from Pluto TV channels data
# The input data JSON file is formed by get_pluto_channels.py
# with the format {"category": {"channel_name": "stream_url"}}
# Example:
# {
#   "Action": {
#     "21 Jump Street": "https://pluto.tv/live-tv/686cffbf3ffa5e0c91cdcfb3",
#   }
# }

# In some connections, the additional header passed to the streamlink executable,
# that specifies the destination country IP might work,
# but its results are unstable
# --http-header", f"X-Forwarded-For=IP

# More consistent result is archieved by running the script under a direct VPN connection

# Requirements:
# pip install requests
# https://streamlink.github.io/install.html


import json
import re
import subprocess

from collections import defaultdict

import requests

US = 'us'
DE = 'de'

LOC = US
# LOC = DE

if LOC == US:
  GEO_IP = '23.94.53.137'
elif LOC == DE:
  GEO_IP = '69.168.225.235'
else:
  GEO_IP = None

channels_output = f'channels-{LOC}.json'
output_playlist = f'pluto-{LOC}.m3u'


def __get_channels_grouped_by_category():
    url = "https://api.pluto.tv/v2/channels"

    headers = {'X-Forwarded-For': GEO_IP} if GEO_IP else None
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    channels_api = resp.json()
    
    with open('channels_raw_dump.json', 'w', encoding='utf-8') as f:
        json.dump(channels_api, f, ensure_ascii=False, indent=2)

    # category -> list of channel names
    channels_raw = defaultdict(list)
    for channel in channels_api:
        category = channel['category']
        name = channel['name']
        link = f'https://pluto.tv/live-tv/{channel["_id"]}'
        channels_raw[category].append((name, link))
    
    result = {}
    for category, names in sorted(channels_raw.items()):
        result[category] = {}
        for n in sorted(names):
            result[category][n[0]] = n[1]

    return result


def __get_stream_url(url):
    try:
        # Run streamlink and capture output
        result = subprocess.run(
            ["streamlink", url, "--stream-url"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20
        )
        if result.returncode == 0:
            return result.stdout.strip()
        else:
            print(f"Error for {url}: {result.stderr.strip()} {result.stdout.strip()}")
            return None
    except Exception as e:
        print(f"Exception for {url}: {e}")
        return None


def extract_all_channels():
    channels = __get_channels_grouped_by_category()
    
    with open(channels_output, 'w', encoding='utf-8') as f:
        json.dump(channels, f, ensure_ascii=False, indent=2)
    
    print(f'Saved to "{channels_output}"')


def build_streams_playlist():
    def sanitize_channel_name(name):
        # Remove problematic characters for M3U
        return re.sub(r'[^\w\s\-\!\?\.]', '', name)

    channels_by_category = __get_channels_grouped_by_category()
    
    # Flat name-url list
    channels = {}
    for category_channels in channels_by_category.values():
        for name, url in category_channels.items():
            channels[name] = url
    
    with open(output_playlist, 'w', encoding='utf-8') as f:
        f.write('#EXTM3U\n')
      
        i = 0
        total = len(channels)
        
        for name, url in channels.items():
            i += 1
            print(f'>> [{i}/{total}] {name}')
            
            stream_url = __get_stream_url(url)
            if stream_url:
                safe_name = sanitize_channel_name(name)
                f.write(f'#EXTINF:-1,{safe_name}\n')
                f.write(f'{stream_url}\n')
    
    print(f'\n:: {output_playlist}')


def run():
    extract_all_channels()
    # build_streams_playlist()
    
run()
