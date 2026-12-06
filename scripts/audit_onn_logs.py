#!/usr/bin/env python3
"""
scripts/audit_onn_logs.py - Strictly Read-Only ONN 4K Pro Log Auditor
=====================================================================
Reads incremental Kodi log bytes from the ONN 4K Pro HTTP tail endpoint
(HTTP GET http://10.13.0.16:8081/tail?offset=<N>) or a local log file
(--input) using the cursor recorded in docs/CONCERNS.md.

Strictly read-only:
  - Uses HTTP GET only (urllib.request.Request(..., method='GET')).
  - Never executes subprocess, SSH, ADB, or mutating HTTP requests.
"""

import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = 'http://10.13.0.16:8081/tail'
DEFAULT_CONCERNS = 'docs/CONCERNS.md'

CURSOR_RE = re.compile(r'\*\*Next review offset\*\*\s*\|\s*\*\*(\d+)\*\*')
CURSOR_FALLBACK_RE = re.compile(r'Next review offset\*{0,2}\s*[:|]\s*\*{0,2}(\d+)')
SESSION_START_RE = re.compile(r'\|\s*Log session started\s*\|\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})')
LAST_REVIEWED_RE = re.compile(r'\|\s*\*{0,2}Last line reviewed\*{0,2}\s*\|\s*\*{0,2}(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)\*{0,2}')
FIRST_TIMESTAMP_RE = re.compile(r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)')
LINE_TIMESTAMP_RE = re.compile(r'^\ufeff?(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)')

NOISE_RE = re.compile(
    r'plugin\.video\.umbrella|service\.upnext|/fake/|Control [0-9]+ in window 10025'
    r'|ParseChildManifest|JSONRPC: Empty batch|OutputPicture - timeout|ActiveAE',
    re.IGNORECASE,
)
ERROR_RE = re.compile(
    r'\b(?:error|fatal|critical)\s+<general>|Traceback\s*\(most recent call last\)'
    r'|PythonToCppException|EXCEPTION\s+Thrown|(?:^|\s)(?:ERROR|FATAL|CRITICAL):'
)
WARNING_RE = re.compile(r'\bwarning\s+<general>|(?:^|\s)WARNING:')
OTAKU_RE = re.compile(r'otaku\.rpdev|KANSO', re.IGNORECASE)
LOG_LINE_START_RE = re.compile(r'^\ufeff?\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}')
ADDON_PATH_RE = re.compile(r'(?:[/\\]addons[/\\]|CAddon\[)([a-z0-9_.-]+)', re.IGNORECASE)
_OTAKU_ADDON_IDS = frozenset({
    'plugin.video.kanso',
    'context.kanso',
    'service.subtitles.kanso',
    'service.kanso',
    'repository.kanso.testing',
})

ZERO_WAIT_RE = re.compile(
    r'Zero-Wait Pre-Resolved Stream Hit|Zero-Wait direct stream pre-resolved|resolve_silent',
    re.IGNORECASE,
)
SUBTITLE_RE = re.compile(
    r'CDVDSubtitlesLibass|OpenStream - Unable to create subtitle parser'
    r'|OnDownloadComplete|Signs-only sidecar|Subtitle Service:',
    re.IGNORECASE,
)
ADDON_VERSION_RE = re.compile(
    r"((?:plugin\.video|service|context|service\.subtitles)\.kanso)\s+v?(\d+\.\d+\.\d+)"
)
KANSO_METRIC_RE = re.compile(r'KANSO_METRIC\s+(.+)$')

CONCERN_PATTERNS = {
    'C-06': re.compile(r'CHANGE_LOG.*(?:exit_code|directory|error)|exit_code.*CHANGE_LOG', re.IGNORECASE),
    'C-11': re.compile(r'Unable to create subtitle parser', re.IGNORECASE),
    'C-14': re.compile(r'FillBuffer Failed.*peer\(56\)|receiving data from the peer\(56\)', re.IGNORECASE),
    'C-34': re.compile(r'resolve_silent:?\s*(?:pruned failing|failed|error)|Zero-Wait.*failed', re.IGNORECASE),
    'C-35': re.compile(
        r'WatchlistFlavorAuth.*(?:Closing unattended|idle timeout|error|failed)|wlf_auth_.*(?:error|failed|Closing)|window 12600',
        re.IGNORECASE,
    ),
    'C-36': re.compile(r'EXCEPTION:\s*Invalid setting type|Invalid setting .* for ', re.IGNORECASE),
    'C-37': re.compile(r'malloc\([^)]+\)\s*failed|std::bad_alloc|didn\'t stop in 5 seconds|APP CRASH\(NATIVE\)', re.IGNORECASE),
    'C-38': re.compile(
        r'GetDirectory - Error getting plugin://plugin\.video\.otaku\.rpdev|CGUIMediaWindow::GetDirectory\([^)]*otaku\.rpdev',
        re.IGNORECASE,
    ),
}


def read_concerns_offset(concerns_path):
    """Extract the integer Next review offset cursor from docs/CONCERNS.md."""
    with open(concerns_path, 'r', encoding='utf-8') as f:
        text = f.read()
    m = CURSOR_RE.search(text) or CURSOR_FALLBACK_RE.search(text)
    if not m:
        raise ValueError(f"Could not find 'Next review offset' cursor in {concerns_path}")
    return int(m.group(1))


def read_concerns_session_start(concerns_path):
    """Extract the recorded 'Log session started' timestamp (YYYY-MM-DD HH:MM:SS) from docs/CONCERNS.md."""
    try:
        with open(concerns_path, 'r', encoding='utf-8') as f:
            text = f.read()
        m = SESSION_START_RE.search(text)
        return m.group(1) if m else None
    except OSError:
        return None


def read_concerns_last_reviewed(concerns_path):
    """Extract the primary 'Last line reviewed' timestamp cursor (YYYY-MM-DD HH:MM:SS[.mmm]) from docs/CONCERNS.md."""
    try:
        with open(concerns_path, 'r', encoding='utf-8') as f:
            text = f.read()
        m = LAST_REVIEWED_RE.search(text)
        return m.group(1) if m else None
    except OSError:
        return None


def _normalize_ts(ts_str):
    """Normalize YYYY-MM-DD HH:MM:SS[.mmm] into fixed-width comparable form YYYY-MM-DD HH:MM:SS.mmm."""
    s = str(ts_str or '').strip()
    if not s:
        return ''
    if '.' not in s:
        return f'{s}.000'
    head, frac = s.split('.', 1)
    return f'{head}.{frac[:3].ljust(3, "0")}'


def filter_text_since(text, since_ts):
    """Keep only log lines strictly newer than *since_ts* (preserving continuation lines for kept entries)."""
    cutoff = _normalize_ts(since_ts)
    if not cutoff or not text:
        return text
    kept = []
    keep_current = True
    for line in text.splitlines():
        m = LINE_TIMESTAMP_RE.match(line)
        if m:
            keep_current = _normalize_ts(m.group(1)) > cutoff
        if keep_current:
            kept.append(line)
    return '\n'.join(kept)


def extract_first_log_timestamp(text):
    """Extract the first YYYY-MM-DD HH:MM:SS timestamp from the head of a log string."""
    if not text:
        return None
    m = FIRST_TIMESTAMP_RE.search(text[:2048])
    return m.group(1)[:19] if m else None


def extract_last_log_timestamp(text):
    """Extract the last YYYY-MM-DD HH:MM:SS[.mmm] timestamp from a log string."""
    if not text:
        return None
    for line in reversed(text.splitlines()):
        m = LINE_TIMESTAMP_RE.match(line)
        if m:
            return m.group(1)
    return None


def fetch_log_from_url(url, offset, timeout=10.0, max_bytes=None):
    """Fetch log tail strictly via HTTP GET with explicit timeout."""
    offset = int(offset)
    if offset < 0:
        raise ValueError(f"Offset must be >= 0, got {offset}")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:
        raise ValueError(f"Unsupported or invalid audit URL: {url!r}")
    if parsed.path in ('', '/'):
        parsed = parsed._replace(path='/tail')
    base_url = urllib.parse.urlunparse(parsed)
    sep = '&' if '?' in base_url else '?'
    full_url = f"{base_url}{sep}offset={offset}"
    req = urllib.request.Request(full_url, method='GET')
    with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
        raw_bytes = resp.read(int(max_bytes)) if max_bytes else resp.read()
        seek_hdr = resp.headers.get('X-Seek-Offset') if resp.headers else None
        x_seek = int(seek_hdr) if seek_hdr is not None and str(seek_hdr).strip().isdigit() else None
    return raw_bytes, x_seek


def fetch_log_from_file(input_path, offset=0, max_bytes=None):
    """Read a local log fixture or capture starting from byte offset."""
    offset = int(offset)
    if offset < 0:
        raise ValueError(f"Offset must be >= 0, got {offset}")
    with open(input_path, 'rb') as f:
        if offset > 0:
            f.seek(offset)
        data = f.read(int(max_bytes)) if max_bytes else f.read()
    return data, None


def _compute_rotation_and_next_offset(text, requested_offset, raw_bytes_len, x_seek_offset=None, force_rotated=False):
    """Detect Kodi log rotation and compute the next byte cursor without double-counting EOF headers.

    ONN's HTTP `/tail` server sets `X-Seek-Offset` to the post-read EOF byte offset (which equals
    `raw_bytes_len` when a rotated log is streamed from byte 0), whereas test mocks return seek
    start `0`. Handle both conventions consistently.
    """
    head_window = text[:2048].lstrip('\ufeff \t\r\n')
    rotated = bool(
        force_rotated
        or head_window.startswith('Starting Kodi (')
        or 'Starting Kodi (' in head_window
        or (x_seek_offset is not None and x_seek_offset < requested_offset)
    )
    if rotated and x_seek_offset is not None:
        if x_seek_offset == 0:
            next_offset = raw_bytes_len
        elif x_seek_offset >= raw_bytes_len:
            next_offset = x_seek_offset
        else:
            next_offset = x_seek_offset + raw_bytes_len
    elif rotated:
        next_offset = raw_bytes_len
    else:
        next_offset = requested_offset + raw_bytes_len
    return rotated, next_offset


def _find_foreign_traceback_indices(lines):
    """Return 0-based line indices belonging to non-Otaku multi-line PythonToCppException reports."""
    foreign_indices = set()
    n = len(lines)
    i = 0
    while i < n:
        if 'PythonToCppException' not in lines[i]:
            i += 1
            continue
        end = i + 1
        while end < n:
            ln = lines[end]
            if '-->End of Python script error report<--' in ln:
                end += 1
                break
            if LOG_LINE_START_RE.match(ln):
                break
            end += 1

        block_text = '\n'.join(lines[i:end])
        has_otaku = bool(OTAKU_RE.search(block_text))
        addon_ids = {m.group(1).lower() for m in ADDON_PATH_RE.finditer(block_text)}
        has_foreign = bool(addon_ids - _OTAKU_ADDON_IDS) or bool(NOISE_RE.search(block_text))
        if not has_otaku and has_foreign:
            for k in range(i, end):
                if 'PythonToCpp' in lines[k] or 'Traceback' in lines[k]:
                    foreign_indices.add(k)
        i = end
    return foreign_indices


def parse_otaku_metric_line(line):
    """Parse structured KANSO_METRIC key=value telemetry tokens from a single Kodi log line."""
    if not line:
        return None
    m = KANSO_METRIC_RE.search(line)
    if not m:
        return None
    fields = {}
    for token in m.group(1).strip().split():
        if '=' not in token:
            continue
        k, v = token.split('=', 1)
        if not k:
            continue
        lv = v.lower()
        if lv == 'true':
            fields[k] = True
        elif lv == 'false':
            fields[k] = False
        else:
            try:
                if '.' in v:
                    fields[k] = float(v)
                else:
                    fields[k] = int(v)
            except ValueError:
                fields[k] = v
    if 'event' not in fields:
        return None
    return fields


def compute_metrics_rollup(metric_events):
    """Compute compact longitudinal reliability rollup statistics from parsed KANSO_METRIC events."""
    event_counts = {}
    scrape_elapsed = []
    zero_cached_scrapes = 0
    embed_grace_triggers = 0
    zero_wait_hits = 0
    zero_wait_misses = 0
    failover_success = 0
    failover_failed = 0
    memory_triggers = 0
    memory_recoveries = 0
    dns_tripped = 0
    dns_cleared = 0
    quota_pruned = 0
    lazy_hits = 0
    sub_calibrations = 0
    route_totals = []
    route_inits = []
    route_builds = []
    route_draws = []
    route_posts = []
    widget_totals = []
    interactive_totals = []
    uncached_dir_count = 0
    slowest_candidates = []

    for ev in metric_events:
        name = str(ev.get('event') or 'unknown')
        event_counts[name] = event_counts.get(name, 0) + 1
        if name == 'scrape_summary':
            if isinstance(ev.get('elapsed_ms'), (int, float)):
                scrape_elapsed.append(float(ev['elapsed_ms']))
            if ev.get('cached_torrents') == 0:
                zero_cached_scrapes += 1
            if isinstance(ev.get('embed_grace_s'), (int, float)) and float(ev['embed_grace_s']) > 0:
                embed_grace_triggers += 1
        elif name == 'zero_wait_hit':
            zero_wait_hits += 1
        elif name == 'zero_wait_miss':
            zero_wait_misses += 1
        elif name == 'failover':
            if ev.get('success') is True:
                failover_success += 1
            elif ev.get('success') is False:
                failover_failed += 1
        elif name == 'memory_guard':
            if ev.get('action') == 'hysteresis_cleared':
                memory_recoveries += 1
            else:
                memory_triggers += 1
        elif name == 'dns_gate':
            if ev.get('state') == 'tripped':
                dns_tripped += 1
            elif ev.get('state') == 'cleared':
                dns_cleared += 1
        elif name == 'debrid_quota_prune':
            if isinstance(ev.get('pruned_count'), (int, float)):
                quota_pruned += int(ev['pruned_count'])
        elif name == 'lazy_cache_probe':
            if isinstance(ev.get('hits'), (int, float)):
                lazy_hits += int(ev['hits'])
        elif name == 'sub_calibrate':
            sub_calibrations += 1
        elif name == 'route':
            total_ms = ev.get('total_ms')
            if isinstance(total_ms, (int, float)):
                t_val = float(total_ms)
                route_totals.append(t_val)
                ctx = str(ev.get('ctx') or '')
                if ctx == 'widget':
                    widget_totals.append(t_val)
                elif ctx == 'interactive':
                    interactive_totals.append(t_val)
                slowest_candidates.append({
                    'route': str(ev.get('route') or 'unknown'),
                    'ctx': ctx or 'unknown',
                    'total_ms': int(round(t_val)),
                    'init_ms': int(ev.get('init_ms') or 0),
                    'build_ms': int(ev.get('build_ms') or 0),
                    'draw_ms': int(ev.get('draw_ms') or 0),
                    'post_ms': int(ev.get('post_ms') or 0),
                    'cache_disc': ev.get('cache_disc'),
                })
            if isinstance(ev.get('init_ms'), (int, float)):
                route_inits.append(float(ev['init_ms']))
            if isinstance(ev.get('build_ms'), (int, float)):
                route_builds.append(float(ev['build_ms']))
            if isinstance(ev.get('draw_ms'), (int, float)):
                route_draws.append(float(ev['draw_ms']))
            if isinstance(ev.get('post_ms'), (int, float)):
                route_posts.append(float(ev['post_ms']))
            if ev.get('cache_disc') is False:
                uncached_dir_count += 1

    zw_total = zero_wait_hits + zero_wait_misses
    avg_elapsed = round(sum(scrape_elapsed) / len(scrape_elapsed), 1) if scrape_elapsed else 0.0

    def _avg(vals):
        return round(sum(vals) / len(vals), 1) if vals else 0.0

    slowest_candidates.sort(key=lambda r: r['total_ms'], reverse=True)
    return {
        'total_metric_events': len(metric_events),
        'event_counts': event_counts,
        'scrape_summary': {
            'count': len(scrape_elapsed),
            'avg_elapsed_ms': avg_elapsed,
            'zero_cached_scrapes': zero_cached_scrapes,
            'embed_grace_triggers': embed_grace_triggers,
        },
        'zero_wait': {
            'hits': zero_wait_hits,
            'misses': zero_wait_misses,
            'hit_rate_pct': round((zero_wait_hits / zw_total) * 100.0, 1) if zw_total else None,
        },
        'failover': {'success': failover_success, 'failed': failover_failed},
        'memory_guard': {'triggers': memory_triggers, 'recoveries': memory_recoveries},
        'dns_gate': {'tripped': dns_tripped, 'cleared': dns_cleared},
        'debrid_quota_prune': {'events': event_counts.get('debrid_quota_prune', 0), 'total_pruned': quota_pruned},
        'lazy_cache_probe': {'events': event_counts.get('lazy_cache_probe', 0), 'total_hits': lazy_hits},
        'sub_calibrate': {'events': sub_calibrations},
        'route_timing': {
            'count': len(route_totals),
            'avg_total_ms': _avg(route_totals),
            'max_total_ms': int(round(max(route_totals))) if route_totals else 0,
            'avg_init_ms': _avg(route_inits),
            'avg_build_ms': _avg(route_builds),
            'avg_draw_ms': _avg(route_draws),
            'avg_post_ms': _avg(route_posts),
            'widget_count': len(widget_totals),
            'widget_avg_total_ms': _avg(widget_totals),
            'interactive_count': len(interactive_totals),
            'interactive_avg_total_ms': _avg(interactive_totals),
            'uncached_dir_count': uncached_dir_count,
            'slowest_routes': slowest_candidates[:5],
        },
    }


def analyze_log_text(text, requested_offset=0, x_seek_offset=None, raw_bytes_len=None, force_rotated=False, since_timestamp=None):
    """Classify plugin.video.kanso log signals, non-Otaku noise, rotations, and open concerns."""
    requested_offset = int(requested_offset)
    if requested_offset < 0:
        raise ValueError(f"Offset must be >= 0, got {requested_offset}")
    if raw_bytes_len is None:
        raw_bytes_len = len(text.encode('utf-8', errors='replace'))

    rotated, next_offset = _compute_rotation_and_next_offset(
        text, requested_offset, raw_bytes_len, x_seek_offset=x_seek_offset, force_rotated=force_rotated
    )
    if since_timestamp:
        text = filter_text_since(text, since_timestamp)
    first_ts = extract_first_log_timestamp(text)
    last_ts = extract_last_log_timestamp(text)

    otaku_errors = []
    otaku_warnings = []
    noise_filtered = []
    zero_wait_hits = []
    subtitle_events = []
    clean_settings_lines = []
    metric_events = []
    addon_versions = {}
    concerns_hits = {cid: [] for cid in CONCERN_PATTERNS}

    lines = text.splitlines()
    foreign_tb_indices = _find_foreign_traceback_indices(lines)
    for idx, line in enumerate(lines):
        ver_match = ADDON_VERSION_RE.search(line)
        if ver_match:
            addon_versions[ver_match.group(1)] = ver_match.group(2)

        parsed_metric = parse_otaku_metric_line(line)
        if parsed_metric is not None:
            metric_events.append(parsed_metric)

        if 'clean_settings' in line and OTAKU_RE.search(line):
            clean_settings_lines.append(line.strip())

        is_noise = bool(NOISE_RE.search(line)) or (idx in foreign_tb_indices)
        is_otaku = bool(OTAKU_RE.search(line)) and (idx not in foreign_tb_indices)

        if is_noise and (ERROR_RE.search(line) or WARNING_RE.search(line)):
            noise_filtered.append(line.strip())
        else:
            if ERROR_RE.search(line) and (is_otaku or 'PythonToCpp' in line or 'Traceback' in line):
                otaku_errors.append(line.strip())
            elif WARNING_RE.search(line) and is_otaku:
                otaku_warnings.append(line.strip())

        if ZERO_WAIT_RE.search(line):
            zero_wait_hits.append(line.strip())
        if SUBTITLE_RE.search(line):
            subtitle_events.append(line.strip())

        for cid, pattern in CONCERN_PATTERNS.items():
            if pattern.search(line):
                concerns_hits[cid].append(line.strip())

    metrics_rollup = compute_metrics_rollup(metric_events)

    return {
        'status': 'ok',
        'requested_offset': int(requested_offset),
        'x_seek_offset': x_seek_offset,
        'bytes_read': raw_bytes_len,
        'next_offset': next_offset,
        'rotated': rotated,
        'since_timestamp': since_timestamp,
        'first_timestamp': first_ts,
        'last_timestamp': last_ts,
        'total_lines': len(lines),
        'addon_versions': addon_versions,
        'counts': {
            'otaku_errors': len(otaku_errors),
            'otaku_warnings': len(otaku_warnings),
            'non_otaku_noise_filtered': len(noise_filtered),
            'zero_wait': len(zero_wait_hits),
            'subtitles': len(subtitle_events),
            'clean_settings': len(clean_settings_lines),
            'concerns': {cid: len(hits) for cid, hits in concerns_hits.items()},
        },
        'metrics_rollup': metrics_rollup,
        'samples': {
            'otaku_errors': otaku_errors[:10],
            'otaku_warnings': otaku_warnings[:10],
            'zero_wait': zero_wait_hits[:10],
            'subtitles': subtitle_events[:10],
            'clean_settings': clean_settings_lines[:5],
            'metrics': metric_events[:20],
            'concerns': {cid: hits[:5] for cid, hits in concerns_hits.items() if hits},
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Strictly read-only ONN 4K Pro Kodi log auditor')
    parser.add_argument('--concerns', default=DEFAULT_CONCERNS, help='Path to docs/CONCERNS.md cursor file')
    parser.add_argument('--offset', type=int, default=None, help='Override starting byte offset')
    parser.add_argument('--since', default=None, help='Filter log lines strictly after timestamp (YYYY-MM-DD HH:MM:SS[.mmm])')
    parser.add_argument('--url', default=DEFAULT_URL, help='Read-only HTTP tail URL')
    parser.add_argument('--input', dest='input_path', default=None, help='Local log file for offline auditing')
    parser.add_argument('--timeout', type=float, default=10.0, help='HTTP GET timeout in seconds')
    parser.add_argument(
        '--json',
        dest='json_target',
        nargs='?',
        const='-',
        default=None,
        help="Write JSON report ('-' or omitted value prints to stdout)",
    )
    parser.add_argument(
        '--metrics-out',
        dest='metrics_out',
        default=None,
        help="Append compact longitudinal JSONL telemetry record to path",
    )
    args = parser.parse_args(argv)

    offset = int(args.offset) if args.offset is not None else 0
    force_rotated = False

    try:
        expected_session_start = None
        since_timestamp = args.since
        if args.offset is not None:
            offset = int(args.offset)
        elif args.input_path and args.concerns == DEFAULT_CONCERNS and not os.path.exists(args.concerns):
            offset = 0
        else:
            offset = read_concerns_offset(args.concerns)
            expected_session_start = read_concerns_session_start(args.concerns)
            if since_timestamp is None and not args.input_path:
                since_timestamp = read_concerns_last_reviewed(args.concerns)

        if offset < 0:
            raise ValueError(f"Offset must be >= 0, got {offset}")

        if args.input_path:
            file_size = os.path.getsize(args.input_path) if os.path.isfile(args.input_path) else 0
            if args.offset is not None:
                file_offset = int(args.offset)
                effective_offset = file_offset
            elif offset < file_size:
                file_offset = offset
                effective_offset = offset
                if expected_session_start and offset > 0:
                    head_bytes, _ = fetch_log_from_file(args.input_path, offset=0, max_bytes=512)
                    head_ts = extract_first_log_timestamp(head_bytes.decode('utf-8', errors='replace'))
                    if head_ts and head_ts != expected_session_start:
                        file_offset = 0
                        force_rotated = True
            else:
                # Auditing a small pre-captured fixture whose size is below docs/CONCERNS.md cursor
                file_offset = 0
                effective_offset = offset
            raw_bytes, x_seek = fetch_log_from_file(args.input_path, offset=file_offset)
        else:
            raw_bytes, x_seek = fetch_log_from_url(args.url, offset=offset, timeout=args.timeout)
            effective_offset = offset
            if expected_session_start and offset > 0:
                head_slice = raw_bytes[:2048].decode('utf-8', errors='replace')
                already_rotated = ('Starting Kodi (' in head_slice) or (x_seek is not None and x_seek < offset)
                if not already_rotated:
                    head_bytes, _ = fetch_log_from_url(args.url, offset=0, timeout=args.timeout, max_bytes=512)
                    head_ts = extract_first_log_timestamp(head_bytes.decode('utf-8', errors='replace'))
                    if head_ts and head_ts != expected_session_start:
                        raw_bytes, x_seek = fetch_log_from_url(args.url, offset=0, timeout=args.timeout)
                        force_rotated = True
    except (OSError, urllib.error.URLError, ValueError) as exc:
        err_payload = {'status': 'error', 'error': str(exc), 'requested_offset': offset}
        if args.json_target == '-':
            print(json.dumps(err_payload, indent=2))
        elif args.json_target:
            os.makedirs(os.path.dirname(os.path.abspath(args.json_target)), exist_ok=True)
            with open(args.json_target, 'w', encoding='utf-8') as jf:
                json.dump(err_payload, jf, indent=2)
        else:
            print(f"ERROR: Failed to read ONN logs: {exc}", file=sys.stderr)
        return 1

    text = raw_bytes.decode('utf-8', errors='replace')
    report = analyze_log_text(
        text,
        requested_offset=effective_offset,
        x_seek_offset=x_seek,
        raw_bytes_len=len(raw_bytes),
        force_rotated=force_rotated,
        since_timestamp=since_timestamp,
    )

    if args.metrics_out:
        metrics_dir = os.path.dirname(os.path.abspath(args.metrics_out))
        if metrics_dir:
            os.makedirs(metrics_dir, exist_ok=True)
        metric_record = {
            'timestamp_utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'addon_versions': report['addon_versions'],
            'requested_offset': report['requested_offset'],
            'next_offset': report['next_offset'],
            'rotated': report['rotated'],
            'total_lines': report['total_lines'],
            'bytes_read': report['bytes_read'],
            'counts': report['counts'],
            'metrics_rollup': report['metrics_rollup'],
        }
        with open(args.metrics_out, 'a', encoding='utf-8') as mf:
            mf.write(json.dumps(metric_record, ensure_ascii=False) + '\n')

    if args.json_target == '-':
        print(json.dumps(report, indent=2))
    elif args.json_target:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_target)), exist_ok=True)
        with open(args.json_target, 'w', encoding='utf-8') as jf:
            json.dump(report, jf, indent=2)
    else:
        c = report['counts']
        mr = report['metrics_rollup']
        print(
            f"ONN Log Audit: lines={report['total_lines']} bytes={report['bytes_read']} "
            f"rotated={report['rotated']} next_offset={report['next_offset']}"
        )
        print(
            f"  otaku_errors={c['otaku_errors']} otaku_warnings={c['otaku_warnings']} "
            f"noise_filtered={c['non_otaku_noise_filtered']} zero_wait={c['zero_wait']} subtitles={c['subtitles']}"
        )
        if mr['total_metric_events'] > 0:
            print(
                f"  telemetry_events={mr['total_metric_events']} scrape_avg_ms={mr['scrape_summary']['avg_elapsed_ms']} "
                f"zw_hits={mr['zero_wait']['hits']} zw_misses={mr['zero_wait']['misses']} "
                f"mem_triggers={mr['memory_guard']['triggers']} dns_tripped={mr['dns_gate']['tripped']}"
            )
            rt = mr.get('route_timing') or {}
            if rt.get('count', 0) > 0:
                print(
                    f"  route_timing={rt['count']} avg_total_ms={rt['avg_total_ms']} max_ms={rt['max_total_ms']} "
                    f"widget_avg_ms={rt['widget_avg_total_ms']}({rt['widget_count']}) "
                    f"interactive_avg_ms={rt['interactive_avg_total_ms']}({rt['interactive_count']}) "
                    f"uncached={rt['uncached_dir_count']}"
                )
    return 0


if __name__ == '__main__':
    sys.exit(main())
