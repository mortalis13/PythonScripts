"""
Downloads an HLS (m3u8) stream and merges its segments into a single video file.
Examples:
python m3u8_downloader.py https://nasaplus.akamaized.net/output/10285-4.m3u8
python m3u8_downloader.py https://www.bloomberg.com/media-manifest/videos/ANDROID/WIFI/5dcdc3e5-5198-4cd1-b385-27634141807e.m3u8?idType=BMMP

pip install m3u8 requests pycryptodome
[optional] Install ffmpeg for correct encoding
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import m3u8
import requests

from Crypto.Cipher import AES


def fetch_playlist(url, session):
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    playlist = m3u8.loads(resp.text, uri=url)
    return playlist


def resolve_variant(playlist, session):
    """If given a master playlist, pick the highest-bandwidth variant."""
    if not playlist.is_variant:
        return playlist

    if not playlist.playlists:
        raise ValueError("Master playlist has no variants")

    best = max(playlist.playlists, key=lambda p: p.stream_info.bandwidth or 0)
    variant_url = urljoin(playlist.base_uri, best.uri)
    print(f"Master playlist detected, selecting variant: {variant_url} "
          f"(bandwidth={best.stream_info.bandwidth})")
    return fetch_playlist(variant_url, session)


def get_key(key_obj, session, key_cache):
    if key_obj is None or key_obj.method == "NONE":
        return None, None

    key_uri = urljoin(key_obj.base_uri, key_obj.uri)
    if key_uri not in key_cache:
        resp = session.get(key_uri, timeout=30)
        resp.raise_for_status()
        key_cache[key_uri] = resp.content

    key_bytes = key_cache[key_uri]

    if key_obj.iv:
        iv_hex = key_obj.iv
        if iv_hex.startswith("0x") or iv_hex.startswith("0X"):
            iv_hex = iv_hex[2:]
        iv = bytes.fromhex(iv_hex)
    else:
        iv = None

    return key_bytes, iv


def download_segment(index, seg, session, out_dir, key_cache, retries=3):
    seg_url = urljoin(seg.base_uri, seg.uri)
    dest = os.path.join(out_dir, f"seg_{index:06d}.ts")

    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(seg_url, timeout=30)
            resp.raise_for_status()
            data = resp.content

            key_bytes, iv = get_key(seg.key, session, key_cache)
            if key_bytes:
                if iv is None:
                    iv = index.to_bytes(16, byteorder="big")
                cipher = AES.new(key_bytes, AES.MODE_CBC, iv)
                data = cipher.decrypt(data)
                pad_len = data[-1]
                if 1 <= pad_len <= 16:
                    data = data[:-pad_len]

            with open(dest, "wb") as f:
                f.write(data)
            return index, dest
        except Exception as e:
            last_err = e
            if attempt < retries:
                continue
        
        time.sleep(0.3)
        
    raise RuntimeError(f"Failed to download segment {index} ({seg_url}): {last_err}")


def download_all_segments(playlist, session, out_dir, workers=8):
    segments = playlist.segments
    if not segments:
        raise ValueError("Playlist has no segments")

    print(f"Downloading {len(segments)} segments using {workers} workers...")
    key_cache = {}
    results = {}

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(download_segment, i, seg, session, out_dir, key_cache): i
            for i, seg in enumerate(segments)
        }
        done_count = 0
        for future in as_completed(futures):
            index, path = future.result()
            results[index] = path
            done_count += 1
            print(f"\rDownloaded {done_count}/{len(segments)} segments", end="", flush=True)

    print()
    return [results[i] for i in range(len(segments))]


def merge_with_ffmpeg(segment_paths, out_dir, output_file):
    concat_list_path = os.path.join(out_dir, "concat_list.txt")
    with open(concat_list_path, "w", encoding="utf-8") as f:
        for path in segment_paths:
            escaped = os.path.abspath(path).replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", concat_list_path,
        "-c", "copy",
        output_file,
    ]
    print(f"Merging segments with ffmpeg -> {output_file}")
    subprocess.run(cmd, check=True)


def merge_by_concatenation(segment_paths, output_file):
    print(f"ffmpeg not found; concatenating raw segments -> {output_file}")
    with open(output_file, "wb") as out:
        for path in segment_paths:
            with open(path, "rb") as f:
                shutil.copyfileobj(f, out)


def main():
    parser = argparse.ArgumentParser(description="Download and merge an m3u8 HLS video stream.")
    parser.add_argument("url", help="URL of the .m3u8 playlist")
    parser.add_argument("-o", "--output", default="output.mp4", help="Output video file path")
    parser.add_argument("-w", "--workers", type=int, default=8, help="Number of concurrent download workers")
    parser.add_argument("--keep-temp", action="store_true", help="Keep the temporary directory with downloaded segments")
    parser.add_argument("--header", action="append", default=[], metavar="KEY:VALUE",
                         help="Extra HTTP header to send with requests (repeatable), e.g. --header 'Referer: https://example.com'")
    parser.add_argument("--referer", help="Referer/Origin page to send (default: derived from the playlist URL's own domain; "
                                           "override when segments are hosted on a separate CDN domain, e.g. 'https://www.c-span.org/')")
    args = parser.parse_args()

    if args.referer:
        referer_page = args.referer.rstrip("/") + "/"
    else:
        parsed = urlparse(args.url)
        referer_page = f"{parsed.scheme}://{parsed.netloc}/"
    origin = referer_page.rstrip("/")
    
    print('referer_page', referer_page)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:157.0) Gecko/20100101 Firefox/157.0",
    })
    for header in args.header:
        if ":" not in header:
            print(f"Ignoring malformed header: {header}", file=sys.stderr)
            continue
        key, value = header.split(":", 1)
        session.headers[key.strip()] = value.strip()

    print(f"Fetching playlist: {args.url}")
    playlist = fetch_playlist(args.url, session)
    playlist = resolve_variant(playlist, session)

    temp_dir = tempfile.mkdtemp(prefix="m3u8_dl_")
    try:
        segment_paths = download_all_segments(playlist, session, temp_dir, workers=args.workers)

        output_file = os.path.abspath(args.output)
        if shutil.which("ffmpeg"):
            merge_with_ffmpeg(segment_paths, temp_dir, output_file)
        else:
            merge_by_concatenation(segment_paths, output_file)

        print(f"Done! Saved to {output_file}")
    finally:
        if args.keep_temp:
            print(f"Temporary segments kept at: {temp_dir}")
        else:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
