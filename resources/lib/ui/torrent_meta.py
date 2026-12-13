# -*- coding: utf-8 -*-
"""
torrent_meta.py - Pure-Python HTTPS .torrent Metadata Parser & Per-Episode Size Resolver
========================================================================================
Decodes bencoded .torrent files (info.files / info.length) without any native binary
dependencies (no libtorrent / P2P / DHT traffic), caches infohash -> file lists in
cache.db (7-day TTL), and resolves exact per-episode byte sizes for cached batch packs
before sortSources() falls back to total-size / episode-count division.
"""

import json
import re

from resources.lib.ui import client, control, database, source_utils, utils

_CACHE_TTL_HOURS = 168  # 7 days (torrent infohash -> file list is immutable)
_MAX_TORRENT_BYTES = 5 * 1024 * 1024  # 5 MiB safety cap
_MAX_BENCODE_DEPTH = 32

_VIDEO_FILE_RE = re.compile(r'\.(?:mkv|mp4|avi|m4v|webm|ts|m2ts|mov)$', re.IGNORECASE)
_EXTRA_VIDEO_RE = re.compile(
    r'(?:^|[/\\_\s\-\[(])(?:ncop|nced|creditless|pv|cm|menu|trailer|teaser|preview|extras?|specials?)(?:[/\\_\s\-\]).0-9]|$)',
    re.IGNORECASE,
)


def _bdecode_next(buf, idx, depth):
    if depth > _MAX_BENCODE_DEPTH:
        raise ValueError("Bencode nesting depth exceeded")
    if idx >= len(buf):
        raise ValueError("Unexpected end of bencode buffer")

    token = buf[idx:idx + 1]
    if token == b'i':
        end = buf.find(b'e', idx + 1)
        if end == -1:
            raise ValueError("Unterminated bencode integer")
        return int(buf[idx + 1:end]), end + 1

    if token == b'l':
        items = []
        pos = idx + 1
        while pos < len(buf) and buf[pos:pos + 1] != b'e':
            val, pos = _bdecode_next(buf, pos, depth + 1)
            items.append(val)
        if pos >= len(buf):
            raise ValueError("Unterminated bencode list")
        return items, pos + 1

    if token == b'd':
        mapping = {}
        pos = idx + 1
        while pos < len(buf) and buf[pos:pos + 1] != b'e':
            key, pos = _bdecode_next(buf, pos, depth + 1)
            if not isinstance(key, bytes):
                raise ValueError("Bencode dictionary key must be bytes")
            val, pos = _bdecode_next(buf, pos, depth + 1)
            mapping[key] = val
        if pos >= len(buf):
            raise ValueError("Unterminated bencode dict")
        return mapping, pos + 1

    if b'0' <= token <= b'9':
        colon = buf.find(b':', idx)
        if colon == -1:
            raise ValueError("Missing colon in bencode byte string")
        length = int(buf[idx:colon])
        if length < 0:
            raise ValueError("Negative bencode byte string length")
        start = colon + 1
        end = start + length
        if end > len(buf):
            raise ValueError("Truncated bencode byte string")
        return buf[start:end], end

    raise ValueError(f"Invalid bencode token at offset {idx}: {token!r}")


def bdecode(data):
    """Decode a bencoded byte payload into nested Python objects (dict/list/int/bytes)."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("Expected non-empty bytes for bencode decoding")
    if len(data) > _MAX_TORRENT_BYTES:
        raise ValueError("Torrent payload exceeds safety size limit")
    val, _ = _bdecode_next(bytes(data), 0, 0)
    return val


def _decode_path_segment(raw):
    if isinstance(raw, bytes):
        return raw.decode('utf-8', errors='replace')
    return str(raw)


def extract_files_from_torrent_bytes(data):
    """Parse raw .torrent bytes and return [(relative_path, length_bytes), ...]."""
    if not isinstance(data, (bytes, bytearray)) or not data or data[:1] != b'd':
        return []
    try:
        meta = bdecode(data)
    except (ValueError, TypeError):
        return []
    if not isinstance(meta, dict):
        return []
    info = meta.get(b'info')
    if not isinstance(info, dict):
        return []

    raw_files = info.get(b'files')
    if isinstance(raw_files, list):
        files = []
        for entry in raw_files:
            if not isinstance(entry, dict):
                continue
            attr = entry.get(b'attr')
            if isinstance(attr, bytes) and b'p' in attr:
                continue
            length = entry.get(b'length')
            if not isinstance(length, int) or length <= 0:
                continue
            path_parts = entry.get(b'path.utf-8') or entry.get(b'path')
            if not isinstance(path_parts, list) or not path_parts:
                continue
            decoded_parts = [_decode_path_segment(p) for p in path_parts]
            if any(p.startswith('_____padding_file_') for p in decoded_parts):
                continue
            files.append(('/'.join(decoded_parts), int(length)))
        return files

    length = info.get(b'length')
    name = info.get(b'name.utf-8') or info.get(b'name')
    if isinstance(length, int) and length > 0 and name:
        return [(_decode_path_segment(name), int(length))]
    return []


def match_episode_file_size(files, episodes):
    """Match target episode number(s) against [(path, byte_size), ...].

    Returns (matched_episode_bytes_or_0, main_video_count).
    """
    if not files:
        return 0, 0
    videos = []
    for entry in files:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        name = str(entry[0] or '')
        try:
            length = int(entry[1] or 0)
        except (ValueError, TypeError):
            continue
        if length > 0 and _VIDEO_FILE_RE.search(name):
            videos.append((name, length))
    if not videos:
        return 0, 0

    main_videos = [v for v in videos if not _EXTRA_VIDEO_RE.search(v[0])]
    ep_count = len(main_videos) or len(videos)

    ep_ints = set()
    for ep in (episodes or ()):
        if ep is not None and str(ep).strip().isdigit():
            ep_ints.add(int(str(ep).strip()))

    if not ep_ints:
        return 0, ep_count
    if len(videos) == 1 and 1 in ep_ints:
        return videos[0][1], ep_count

    patterns = [source_utils.get_cache_check_reg(ep) for ep in sorted(ep_ints)]
    for pool in (main_videos, videos):
        matched_sizes = []
        for name, length in pool:
            basename = re.sub(r'\[.*?]', '', name.rsplit('/', 1)[-1])
            if any(p.search(basename) for p in patterns):
                matched_sizes.append(length)
        if matched_sizes:
            return max(matched_sizes), ep_count
    return 0, ep_count


def fetch_torrent_files(infohash, torrent_url, timeout=4.0):
    """Fetch and cache [(path, byte_size), ...] for a .torrent URL keyed by infohash."""
    h = str(infohash or '').strip().lower()
    url = str(torrent_url or '').strip()
    if not h or not url or not url.startswith(('http://', 'https://')):
        return []

    cache_key = f'torrent_meta:{h}'
    try:
        cached = database.peek(cache_key, _CACHE_TTL_HOURS)
        if isinstance(cached, list) and cached:
            return cached
    except Exception:
        pass

    if control.abort_requested() or client.is_connectivity_gate_tripped():
        return []

    try:
        resp = client.get(url, timeout=timeout)
    except Exception as e:
        control.log(f"torrent_meta: fetch failed for {h[:8]}: {e}", 'debug')
        return []
    if not resp or getattr(resp, 'status_code', 0) != 200:
        return []

    raw = getattr(resp, 'content', b'')
    files = extract_files_from_torrent_bytes(raw)
    if files:
        try:
            database.cache_insert(cache_key, json.dumps(files))
        except Exception:
            pass
    return files


def _item_needs_pack_enrichment(item):
    if not isinstance(item, dict) or not item.get('cached'):
        return False
    if item.get('episode_byte_size') or item.get('per_episode_size'):
        return False
    if str(item.get('provider') or '').startswith(('Tio (', 'Torrentio')):
        return False
    url = str(item.get('torrent_url') or '').strip()
    if not url.startswith(('http://', 'https://')) or not item.get('hash'):
        return False

    if source_utils.is_season_pack(item):
        return True
    byte_size = item.get('byte_size')
    if isinstance(byte_size, (int, float)) and byte_size >= 6.0 * (1024.0 ** 3):
        rtitle = item.get('release_title') or item.get('name') or ''
        if not source_utils.is_single_episode(rtitle):
            return True
    return False


def enrich_pack_episode_sizes(torrent_list, media_type='episode', timeout=4.0, max_fetches=8):
    """Populate exact episode_byte_size / pack_episode_count from HTTPS .torrent metadata
    for cached batch packs that do not already carry exact per-episode sizes.
    """
    if media_type == 'movie' or not torrent_list:
        return 0

    candidates = [item for item in torrent_list if _item_needs_pack_enrichment(item)]
    if not candidates:
        return 0

    by_hash = {}
    for item in candidates:
        h = str(item.get('hash') or '').strip().lower()
        if h and h not in by_hash:
            by_hash[h] = str(item['torrent_url']).strip()
            if len(by_hash) >= max_fetches:
                break

    if not by_hash:
        return 0

    tasks = list(by_hash.items())

    def _fetch_one(pair):
        h, url = pair
        return h, fetch_torrent_files(h, url, timeout=timeout)

    if len(tasks) == 1:
        results = [_fetch_one(tasks[0])]
    else:
        results = utils.parallel_process(tasks, _fetch_one) or []

    files_by_hash = {h: files for h, files in results if files}
    if not files_by_hash:
        return 0

    enriched = 0
    for item in candidates:
        h = str(item.get('hash') or '').strip().lower()
        files = files_by_hash.get(h)
        if not files:
            continue
        episodes = set()
        for key in ('episode_re', 'absolute_episode'):
            val = item.get(key)
            if val is not None and str(val).strip().isdigit():
                episodes.add(int(str(val).strip()))
        ep_bytes, ep_count = match_episode_file_size(files, episodes)
        if ep_bytes > 0:
            item['episode_byte_size'] = ep_bytes
            enriched += 1
        if ep_count > 1 and not item.get('pack_episode_count'):
            item['pack_episode_count'] = ep_count
    if enriched:
        control.log(f"torrent_meta: resolved exact episode byte size for {enriched} cached batch pack(s)", 'info')
    return enriched
