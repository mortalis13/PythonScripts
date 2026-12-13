A suite of **Python** scripts for various tasks:  
(files/text manipulation, HTTP requests, file downloads, web parsers etc.)

`/modules`
- `file_system_functions` - Functions for retrieving of lists of filenames, paths, for removing files etc.
- `general_functions` - Functions for regex search, filenames normalization

`/audio`
- `audio_fft_calc` - Gets FFT data for an audio file, builds graphs for frequency distribution
- `audio_wave_plot` - Plots a graph for an audio wave in the time domain
- `create_sine_wav` - Writes sine wave data to a wav file
- `cue_split` - Splits FLAC, APE audio files by a CUE-file
- `fft_manual_calc` - Calculates FFT for an audio using the original algorithm
- `play_wave` - Plays a sine wave using `PyAudio`

`/extraction`
- `extract_audio_pcm` - Writes audio data from a .wav file as text
- `game_font_extractor` - Extracts fonts from the Assassin's Creed game data
- `wav_extractor` - Extracts WAV audio data from a binary file

`/fileops`
  - `archive_process` - Scans ZIP files and gets their content
  - `convert_encoding` - Converts text encoding for all files in a folder
  - `copy_files` - Batch copies files with a filter
  - `directory_structure_duplicate` - Makes a duplicate of a folder tree without copying files
  - `dump_directory` - Recursively scans a directory and writes its structure to a text file
  - `dump_files` - Generates a flat files list for a directory
  - `find_string_in_files` - Finds text by a pattern in all files from a directory
  - `ftp_list` - Gets a list of files in FTP directories
  - `fuzzy_rename` - Renames files in a folder by mapping full name to a partial text
  - `merge_files` - Combines multiple files into one
  - `multi_rename` - Renames multiple files using a naming map
  - `pdf_merge` - Combines multiple PDF or image files
  - `pdf_process` - Extracts information from a PDF file
  - `randomize_album` - Selects a random music album and copies it
  - `rename_files_from_list` - Renames all files in a folder
  - `rename_fix_encoding` - Fixes encoding in file names from a folder
  - `replace_string_in_files` - Replaces a string in all text files in a folder

`/scrapers`
- `amazon_deals_scraper` - Extracts promotions from Amazon by a set of parameters
- `amazon_search` - Searches Amazon marketplace by keywords and exports the result
- `bankia_api` - Shows bank account balance and last operations
- `digikey_parser` - Extracts products data from DigiKey custom category filters
- `file_downloader` - Downloads files from a server by direct links
- `game_extractor_catalog_downloader` - Downloads catalog of games supported on https://watto.org/game_extractor.html
- `game_ost_downloader` - Downloads audio from Video Game Music website https://downloads.khinsider.com
- `metaltabs_downloader` - Downloads tabs from metaltabs.org
- `pluto_tv_scraper` - Tools for processing Pluto TV channel streams
- `proxy_downloader` - Downloads a file through a proxy IP from a list
- `rapidgator_downloader` - Downloads a file from rapidgator.net by file ID
- `tabs_downloader` - Downloader for Guitar Pro tabs from ultimate-guitar.com
- `vimeo_downloader` - Downloads a mp4 video from vimeo.com
- `web_scraper` - Generic web scraper template

`/video`
- `cut_video_by_ranges` - Extracts selected chunks from a video and merges them into a new video file
- `m3u8_downloader` - Downloads an HLS (m3u8) stream and merges its segments into a single video file
- `m3u_process` - Multiple tools to process or get data from m3u playlists
- `youtube_api` - Gets information from YouTube channels

`/ai`
- `copilot_rest` - Github Copilot REST tester

`/telegram`
- `download_files` - Downloads all files of given type from a channel
- `snippets` - Utilities for getting information by channel

`/rsa` - Example of REST endpoint requiring RSA certificate
- generate a certificate and key with `gen.py`
- run `server.py`
- test the endpoint with `client.py` or with a REST call to `GET https://localhost:5000/items`

---

- `apk_names` - Gets app names from APK files in a folder
- `auto_sys_proxy` - Sets system proxy from a dynamically retrieved proxies list
- `covid_stat_csv` - Shows world statistics on COVID-19 spread
- `get_java_imports` - Extracts Java imports from a directory
- `gmail_api_remove_unread` - Removes unread messages from a Gmail account using Gmail API
- `gmail_api_send` - Sends an email using Gmail API
- `google_keep_export` - Exports Google Keep notes to a text file
- `google_search` - Downloads a page with Google search results
- `rss_service` - Retrieves information from a RSS feed and sends an email with the parsed data
- `torrent_parse` - Extracts a torrent file contents to a text file
- `tumblr_api` - Basic usage of Tumblr API
- `win_daily_uptime` - Prints total Windows uptime by day


## Notes
To run a script that imports a shared local module (`from modules...`), call it from the root folder as `python -m folder.script`.  
For example: `python -m audio.audio_tag_copy`
