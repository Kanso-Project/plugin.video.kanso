# -*- coding: utf-8 -*-
"""ui/db/telemetry.py - Database Telemetry, Scraper Analytics, p90 Latency & Integrity."""

import json
import os
import threading
import time

from resources.lib.ui import control
from resources.lib.ui.db import db as _db

def _format_db_bytes(bytes_count):
    """Format byte count into human-readable string (B, KB, MB, GB)."""
    try:
        b = float(bytes_count or 0)
    except (ValueError, TypeError):
        return "0 B"
    for unit in ['B', 'KB', 'MB', 'GB']:
        if b < 1024.0:
            return f"{b:.2f} {unit}"
        b /= 1024.0
    return f"{b:.2f} TB"

_PROVIDER_CACHE_TOKENS = (
    'seadex', 'nyaa', 'animetosho', 'nekobt', 'tsukihime', 'torrentio', 'bitsearch', 'piratebay', 'easynews',
    'animepahe', 'animix', 'aniwave', 'hianime', 'animekai',
    'anikoto', 'watchnixtoons2', 'gogoanime', 'kaido', 'kissanime',
    'tokyotosho',
)

_METADATA_CACHE_TOKENS = (
    'anilist', 'myanimelist', 'mal', 'kitsu', 'simkl', 'mdblist',
    'tvdb', 'aniskip', 'animeskip', 'introdb', 'jikan', 'anidb', 'anizip', 'fanart',
    'get_base_res', 'get_anime_init', 'get_reviews', 'get_media',
)

def _all_database_specs():
    """Return ordered list of all 6 Kanso SQLite database descriptors (label, path, is_static_ro)."""
    return [
        ('Cache Database', getattr(control, 'cacheFile', None), False),
        ('Watchlist & Metadata Sync', getattr(control, 'malSyncDB', None), False),
        ('Search History', getattr(control, 'searchHistoryDB', None), False),
        ('Anime ID Mappings', getattr(control, 'mappingDB', None), True),
        ('Correlated Metadata', getattr(control, 'metadataDB', None), True),
        ('Static Info Dictionary', getattr(control, 'infoDB', None), True),
    ]

def get_database_telemetry():
    """Return structured telemetry across all 6 Kanso SQLite databases (sizes, pages, tables, rows)."""
    entries = []
    total_storage = 0
    total_rows = 0

    for db_label, db_path, is_ro in _all_database_specs():
        info = {
            'label': db_label,
            'path': db_path or '',
            'exists': bool(db_path and os.path.exists(db_path)),
            'readonly': bool(is_ro),
            'main_bytes': 0,
            'wal_bytes': 0,
            'shm_bytes': 0,
            'total_bytes': 0,
            'journal_mode': 'unknown',
            'page_size': 0,
            'page_count': 0,
            'freelist_count': 0,
            'tables': {},
            'row_count': 0,
            'error': None,
        }
        if info['exists']:
            try:
                main_size = os.path.getsize(db_path)
                wal_path = f"{db_path}-wal"
                shm_path = f"{db_path}-shm"
                wal_size = os.path.getsize(wal_path) if os.path.exists(wal_path) else 0
                shm_size = os.path.getsize(shm_path) if os.path.exists(shm_path) else 0
                db_total = main_size + wal_size + shm_size
                info['main_bytes'] = main_size
                info['wal_bytes'] = wal_size
                info['shm_bytes'] = shm_size
                info['total_bytes'] = db_total
                total_storage += db_total

                with _db().SQL(db_path, is_readonly=True) as cur:
                    cur.execute("PRAGMA journal_mode")
                    info['journal_mode'] = str((cur.fetchone() or {}).get('journal_mode', 'unknown')).upper()
                    cur.execute("PRAGMA page_count")
                    info['page_count'] = int((cur.fetchone() or {}).get('page_count', 0) or 0)
                    cur.execute("PRAGMA page_size")
                    info['page_size'] = int((cur.fetchone() or {}).get('page_size', 0) or 0)
                    cur.execute("PRAGMA freelist_count")
                    info['freelist_count'] = int((cur.fetchone() or {}).get('freelist_count', 0) or 0)

                    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
                    tables = [r['name'] for r in cur.fetchall()]
                    db_rows = 0
                    for tbl in tables:
                        try:
                            cur.execute(f'SELECT COUNT(*) as c FROM "{tbl}"')
                            cnt = int((cur.fetchone() or {}).get('c', 0) or 0)
                            info['tables'][tbl] = cnt
                            db_rows += cnt
                        except Exception:
                            info['tables'][tbl] = None
                    info['row_count'] = db_rows
                    total_rows += db_rows
            except Exception as e:
                info['error'] = str(e)
        entries.append(info)

    return {
        'databases': entries,
        'total_bytes': total_storage,
        'total_rows': total_rows,
        'initialized_count': sum(1 for d in entries if d['exists']),
        'total_count': len(entries),
    }

def get_database_stats():
    """
    Generate structured telemetry report on all Kanso SQLite databases,
    table row counts, page allocations, and storage footprint.
    """
    telemetry = _db().get_database_telemetry()

    lines = []
    lines.append("═══════════════════════════════════════════════════════════════════")
    lines.append("       KANSO DATABASE & STORAGE TELEMETRY REPORT")
    lines.append("═══════════════════════════════════════════════════════════════════")
    lines.append("")

    for db in telemetry['databases']:
        lines.append(f"▶ {db['label']}")
        if not db['path']:
            lines.append("   Path: [Not Configured]")
            lines.append("")
            continue
        lines.append(f"   Path: {db['path']}")
        if not db['exists']:
            lines.append("   Status: File does not exist yet (created on first write)")
            lines.append("")
            continue
        if db['error']:
            lines.append(f"   Error reading telemetry: {db['error']}")
            lines.append("")
            continue

        lines.append(
            f"   Storage: {_db()._format_db_bytes(db['main_bytes'])} (Main) | "
            f"{_db()._format_db_bytes(db['wal_bytes'])} (WAL) | "
            f"{_db()._format_db_bytes(db['shm_bytes'])} (SHM)"
        )
        lines.append(f"   Total Footprint: {_db()._format_db_bytes(db['total_bytes'])}")
        lines.append(
            f"   Engine: Journal={db['journal_mode']} | PageSize={db['page_size']} B | "
            f"Pages={db['page_count']:,} (Free: {db['freelist_count']:,})"
        )
        if db['tables']:
            table_summaries = [
                f"{tbl}: {cnt:,} rows" if isinstance(cnt, int) else f"{tbl}: ?"
                for tbl, cnt in db['tables'].items()
            ]
            lines.append(f"   Tables ({len(db['tables'])}): " + " | ".join(table_summaries))
        else:
            lines.append("   Tables: None")
        lines.append("")

    lines.append("───────────────────────────────────────────────────────────────────")
    lines.append(
        f"Total Kanso Database Footprint: {_db()._format_db_bytes(telemetry['total_bytes'])} "
        f"({telemetry['initialized_count']}/{telemetry['total_count']} DBs, {telemetry['total_rows']:,} rows)"
    )
    lines.append("═══════════════════════════════════════════════════════════════════")
    return "\n".join(lines)

_SCRAPER_LATENCY_CACHE_KEY = 'scraper_latency_samples_v1'

_SCRAPER_ANALYTICS_CACHE_KEY = 'scraper_analytics_v2'

_SCRAPER_LATENCY_MAX_SAMPLES = 20

_SCRAPER_LATENCY_LOCK = threading.Lock() if 'threading' in globals() else __import__('threading').Lock()

def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return None
    idx = max(0, min(len(sorted_vals) - 1, int((pct * len(sorted_vals)) + 0.999999) - 1))
    return round(sorted_vals[idx], 3)

def _read_cache_json_dict(cache_key):
    raw = _db().cache_get(cache_key)
    if not raw:
        return {}
    raw_val = raw.get('value')
    if isinstance(raw_val, str):
        parsed = control.loads_json(raw_val, default={})
        return parsed if isinstance(parsed, dict) else {}
    if isinstance(raw_val, dict):
        return dict(raw_val)
    return {}

def _append_latency_sample_locked(provider: str, val: float):
    data = _read_cache_json_dict(_SCRAPER_LATENCY_CACHE_KEY)
    samples = list(data.get(provider) or [])
    samples.append(round(val, 4))
    if len(samples) > _SCRAPER_LATENCY_MAX_SAMPLES:
        samples = samples[-_SCRAPER_LATENCY_MAX_SAMPLES:]
    data[provider] = samples
    _db().cache_insert(_SCRAPER_LATENCY_CACHE_KEY, json.dumps(data, separators=(',', ':')))

def record_provider_latency(provider: str, elapsed_s: float):
    """Record a bounded (<= 20 samples) per-provider scrape latency ring buffer sample in cache.db."""
    if not provider or elapsed_s is None:
        return
    try:
        val = max(0.0, float(elapsed_s))
    except (TypeError, ValueError):
        return
    with _SCRAPER_LATENCY_LOCK:
        try:
            _append_latency_sample_locked(str(provider), val)
        except Exception:
            pass

def record_provider_scrape_event(
    provider: str,
    elapsed_s: float,
    *,
    cache_hit: bool = False,
    source_count: int = 0,
    error: str = None,
    category: str = None,
):
    """Record structured real-time scraper analytics (separating live network scrapes from cache hits)."""
    if not provider or elapsed_s is None:
        return
    try:
        val = max(0.0, float(elapsed_s))
    except (TypeError, ValueError):
        return
    prov_key = str(provider)
    cnt = max(0, int(source_count or 0))
    now_ts = int(time.time())
    err_str = str(error).strip()[:120] if error else ''

    with _SCRAPER_LATENCY_LOCK:
        try:
            data = _read_cache_json_dict(_SCRAPER_ANALYTICS_CACHE_KEY)
            entry = data.get(prov_key)
            if not isinstance(entry, dict):
                entry = {}

            if category:
                entry['category'] = str(category)
            entry['live_scans'] = int(entry.get('live_scans', 0) or 0)
            entry['cache_hits'] = int(entry.get('cache_hits', 0) or 0)
            entry['hits'] = int(entry.get('hits', 0) or 0)
            entry['empty'] = int(entry.get('empty', 0) or 0)
            entry['errors'] = int(entry.get('errors', 0) or 0)
            entry['total_sources'] = int(entry.get('total_sources', 0) or 0) + cnt
            samples = [
                round(float(s), 4)
                for s in (entry.get('live_samples') or [])
                if isinstance(s, (int, float)) and s >= 0
            ]

            if cache_hit:
                entry['cache_hits'] += 1
                entry['last_cache_hit_s'] = round(val, 4)
                entry['last_status'] = 'cache'
            else:
                entry['live_scans'] += 1
                if err_str:
                    entry['errors'] += 1
                    entry['last_status'] = 'error'
                    entry['last_error'] = err_str
                elif cnt > 0:
                    entry['hits'] += 1
                    entry['last_status'] = 'hit'
                    entry['last_error'] = ''
                else:
                    entry['empty'] += 1
                    entry['last_status'] = 'empty'
                    entry['last_error'] = ''
                entry['last_latency_s'] = round(val, 4)
                samples.append(round(val, 4))
                if len(samples) > _SCRAPER_LATENCY_MAX_SAMPLES:
                    samples = samples[-_SCRAPER_LATENCY_MAX_SAMPLES:]
                _append_latency_sample_locked(prov_key, val)

            entry['live_samples'] = samples
            entry['last_ts'] = now_ts
            data[prov_key] = entry
            _db().cache_insert(_SCRAPER_ANALYTICS_CACHE_KEY, json.dumps(data, separators=(',', ':')))
        except Exception:
            pass

def get_provider_p90_latencies(min_samples: int = 3) -> dict:
    """Return rolling p90 latency (seconds) per provider from bounded <=20-sample ring buffer."""
    with _SCRAPER_LATENCY_LOCK:
        try:
            data = _read_cache_json_dict(_SCRAPER_LATENCY_CACHE_KEY)
        except Exception:
            return {}

    p90_map = {}
    for prov, samples in data.items():
        if not isinstance(samples, list) or len(samples) < int(min_samples):
            continue
        clean = sorted(float(s) for s in samples if isinstance(s, (int, float)) and s >= 0)
        if len(clean) < int(min_samples):
            continue
        p90_val = _percentile(clean, 0.90)
        if p90_val is not None:
            p90_map[str(prov)] = p90_val
    return p90_map

def get_scraper_analytics_snapshot() -> dict:
    """Return computed per-provider real-time scraper analytics (live p50/p90, hit rate, cache hits, errors)."""
    with _SCRAPER_LATENCY_LOCK:
        try:
            v2 = _read_cache_json_dict(_SCRAPER_ANALYTICS_CACHE_KEY)
            v1 = _read_cache_json_dict(_SCRAPER_LATENCY_CACHE_KEY)
        except Exception:
            return {}

    providers = set(v2.keys()) | set(v1.keys())
    snapshot = {}
    for prov in sorted(providers):
        raw_entry = v2.get(prov) if isinstance(v2.get(prov), dict) else {}
        raw_samples = raw_entry.get('live_samples')
        if not isinstance(raw_samples, list) or not raw_samples:
            raw_samples = v1.get(prov) if isinstance(v1.get(prov), list) else []
        clean = sorted(float(s) for s in raw_samples if isinstance(s, (int, float)) and s >= 0)

        live_scans = int(raw_entry.get('live_scans', len(clean)) or 0)
        cache_hits = int(raw_entry.get('cache_hits', 0) or 0)
        hits = int(raw_entry.get('hits', 0) or 0)
        empty = int(raw_entry.get('empty', 0) or 0)
        errors = int(raw_entry.get('errors', 0) or 0)
        total_sources = int(raw_entry.get('total_sources', 0) or 0)
        denom = hits + empty + errors
        hit_rate = round((hits / denom) * 100.0, 1) if denom > 0 else None

        snapshot[str(prov)] = {
            'category': str(raw_entry.get('category') or ''),
            'live_scans': live_scans,
            'cache_hits': cache_hits,
            'hits': hits,
            'empty': empty,
            'errors': errors,
            'total_sources': total_sources,
            'hit_rate_pct': hit_rate,
            'sample_count': len(clean),
            'p50_s': _percentile(clean, 0.50),
            'p90_s': _percentile(clean, 0.90),
            'last_latency_s': raw_entry.get('last_latency_s'),
            'last_cache_hit_s': raw_entry.get('last_cache_hit_s'),
            'last_ts': int(raw_entry.get('last_ts', 0) or 0),
            'last_status': str(raw_entry.get('last_status') or ''),
            'last_error': str(raw_entry.get('last_error') or ''),
        }
    return snapshot

def get_cache_breakdown() -> dict:
    """Return accurate SQLite row counts split by provider sources, metadata, debrid hashes, and other rows."""
    result = {
        'exists': False,
        'total_rows': 0,
        'provider_rows': 0,
        'metadata_rows': 0,
        'debrid_rows': 0,
        'other_rows': 0,
        'error': None,
    }
    if not control.cacheFile or not os.path.exists(control.cacheFile):
        return result
    result['exists'] = True
    try:
        with _db().SQL(control.cacheFile, is_readonly=True) as cur:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cache'")
            if cur.fetchone():
                cur.execute("SELECT COUNT(*) as c FROM cache")
                result['total_rows'] = int((cur.fetchone() or {}).get('c', 0) or 0)

                prov_clauses = [
                    "key LIKE 'season_pack_%'",
                    "key LIKE 'episode_sources_%'",
                    "key LIKE 'last_played_%'",
                    "key LIKE 'show_sources_%'",
                    "key LIKE 'show_scrapers_%'",
                    "key LIKE '%get_sources%'",
                ]
                prov_params = []
                for tok in _PROVIDER_CACHE_TOKENS:
                    prov_clauses.append("key LIKE ?")
                    prov_params.append(f'%{tok}%')
                cur.execute(
                    f"SELECT COUNT(*) as c FROM cache WHERE ({' OR '.join(prov_clauses)}) "
                    "AND key NOT IN (?, ?)",
                    tuple(prov_params) + (_SCRAPER_LATENCY_CACHE_KEY, _SCRAPER_ANALYTICS_CACHE_KEY),
                )
                result['provider_rows'] = int((cur.fetchone() or {}).get('c', 0) or 0)

                meta_clauses = ["key LIKE ?" for _ in _METADATA_CACHE_TOKENS]
                meta_params = [f'%{tok}%' for tok in _METADATA_CACHE_TOKENS]
                cur.execute(
                    f"SELECT COUNT(*) as c FROM cache WHERE ({' OR '.join(meta_clauses)})",
                    tuple(meta_params),
                )
                result['metadata_rows'] = int((cur.fetchone() or {}).get('c', 0) or 0)
                result['other_rows'] = max(0, result['total_rows'] - result['provider_rows'] - result['metadata_rows'])

            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='debrid_cache'")
            if cur.fetchone():
                cur.execute("SELECT COUNT(*) as c FROM debrid_cache")
                result['debrid_rows'] = int((cur.fetchone() or {}).get('c', 0) or 0)
    except Exception as e:
        result['error'] = str(e)
    return result

def get_scraper_metrics_report():
    """
    Generate telemetry dashboard report for scrapers, hydrated circuit breakers,
    active mirror cooldowns, real-time live vs cache-hit analytics, and provider cache health.
    """
    lines = []
    lines.append("═══════════════════════════════════════════════════════════════════")
    lines.append("       KANSO SCRAPER HEALTH & LATENCY DASHBOARD")
    lines.append("═══════════════════════════════════════════════════════════════════")
    lines.append("")

    # 1. Hydrated Scraper Circuit Breaker Status (reads Window(10000) across fresh invokers)
    try:
        from resources.lib.pages import circuit_breaker
        snap = circuit_breaker.get_snapshot() if hasattr(circuit_breaker, 'get_snapshot') else {}
        lines.append("▶ Scraper Circuit Breaker Status")
        tripped = {
            p: info for p, info in snap.items()
            if isinstance(info, dict) and info.get('state') == 'OPEN' and info.get('remaining_s', 0) > 0
        }
        half_open = {
            p: info for p, info in snap.items()
            if isinstance(info, dict) and info.get('state') == 'HALF_OPEN'
        }
        with_failures = {
            p: info for p, info in snap.items()
            if isinstance(info, dict) and int(info.get('failures', 0) or 0) > 0
        }

        if tripped:
            lines.append("   ⚠️ Tripped Scrapers (Cooling Down):")
            for provider, info in sorted(tripped.items()):
                lines.append(
                    f"      • {provider}: {info.get('remaining_s', 0)}s remaining "
                    f"({info.get('failures', 0)} error(s), tier={info.get('trips', 1)})"
                )
        elif half_open:
            lines.append("   ⟳ Half-Open Probes (Recovering):")
            for provider, info in sorted(half_open.items()):
                lines.append(f"      • {provider}: probing on next scan ({info.get('failures', 0)} prior error(s))")
        else:
            lines.append("   ✓ All Scraper Circuits Healthy (No Active Tripped Breakers)")

        if with_failures:
            lines.append("   Current Failure Counters:")
            for p, info in sorted(with_failures.items()):
                lines.append(f"      • {p}: {info.get('failures', 0)} error(s) [{info.get('state', 'CLOSED')}]")
        else:
            lines.append("   Failure Counters: All zero")
    except Exception as e:
        lines.append(f"   Circuit Breaker Telemetry Error: {e}")
    lines.append("")

    # 2. Dynamic Domain Mirrors & Active Mirror Cooldowns
    lines.append("▶ Dynamic Domain Mirrors & Cooldowns")
    try:
        from resources.lib.ui import domains
        active_domains = domains.get_all_domains()
        failed_mirrors = domains.get_failed_mirrors() if hasattr(domains, 'get_failed_mirrors') else {}
        if failed_mirrors:
            lines.append("   ⚠️ Mirrors in Failure Cooldown:")
            for m_url, rem_s in sorted(failed_mirrors.items()):
                lines.append(f"      • {m_url}: {rem_s}s remaining")
        else:
            lines.append("   ✓ Mirror Cooldowns: None active")
        if active_domains:
            for scraper_name, d_url in sorted(active_domains.items()):
                if isinstance(d_url, list):
                    lines.append(f"   • {scraper_name}: {len(d_url)} mirror(s) ({', '.join(d_url[:3])})")
                else:
                    lines.append(f"   • {scraper_name}: {d_url}")
        else:
            lines.append("   Using default hardcoded scraper domains")
    except Exception as e:
        lines.append(f"   Domain Mirror Error: {e}")
    lines.append("")

    # 3. Real-Time Provider Analytics (Live Network p50/p90, Hit Rate & Cache Hits)
    analytics = get_scraper_analytics_snapshot()
    if analytics:
        lines.append("▶ Real-Time Provider Analytics (Live Network Scrapes vs Cache Hits)")
        for prov, st in sorted(analytics.items()):
            p50_str = f"{st['p50_s']:.2f}s" if st['p50_s'] is not None else "—"
            p90_str = f"{st['p90_s']:.2f}s" if st['p90_s'] is not None else "—"
            hr_str = f"{st['hit_rate_pct']:.0f}%" if st['hit_rate_pct'] is not None else "—"
            lines.append(
                f"   • {prov:<16}: p50={p50_str} p90={p90_str} | HitRate={hr_str} "
                f"(Live={st['live_scans']}, Cache={st['cache_hits']}, Hits={st['hits']}, "
                f"Empty={st['empty']}, Err={st['errors']}, Sources={st['total_sources']})"
            )
            if st['last_error']:
                lines.append(f"       Last Error: {st['last_error']}")
        lines.append("")
    else:
        lines.append("▶ Real-Time Provider Analytics")
        lines.append("   • No scraper scans recorded yet since last reset.")
        lines.append("")

    # 4. Accurate Scraper & Provider Cache Health
    lines.append("▶ Scraper & Provider Cache Health")
    cb = get_cache_breakdown()
    if cb['error']:
        lines.append(f"   Provider Cache Error: {cb['error']}")
    elif cb['exists']:
        lines.append(f"   • Total Cache Rows: {cb['total_rows']:,}")
        lines.append(f"   • Provider Source Cache Rows: {cb['provider_rows']:,}")
        lines.append(f"   • Metadata Cache Rows: {cb['metadata_rows']:,}")
        lines.append(f"   • Debrid Hash Availability Cache Rows: {cb['debrid_rows']:,}")
    else:
        lines.append("   • Cache database not yet created")

    lines.append("")
    lines.append("───────────────────────────────────────────────────────────────────")
    lines.append("Tip: Reset circuits, mirror cooldowns, and telemetry from the")
    lines.append("Diagnostics, Health & Maintenance Center -> Scrapers & Mirrors.")
    lines.append("═══════════════════════════════════════════════════════════════════")
    return "\n".join(lines)

def clear_scraper_metrics():
    """Reset scraper circuit breakers, mirror cooldowns, rolling analytics/latency buffers, and provider cache."""
    try:
        from resources.lib.pages import circuit_breaker
        circuit_breaker.reset()
        control.log("ScraperCircuitBreaker: All circuits and counters reset", 'info')
    except Exception as e:
        control.log(f"Error resetting scraper circuit breaker: {e}", 'warning')

    try:
        from resources.lib.ui import domains
        if hasattr(domains, 'clear_mirror_failures'):
            domains.clear_mirror_failures()
    except Exception as e:
        control.log(f"Error clearing mirror failure cooldowns: {e}", 'warning')

    with _SCRAPER_LATENCY_LOCK:
        try:
            _db().cache_insert(_SCRAPER_LATENCY_CACHE_KEY, '{}')
            _db().cache_insert(_SCRAPER_ANALYTICS_CACHE_KEY, '{}')
        except Exception:
            pass

    _db().cache_clear_providers()

def vacuum_all_databases():
    """
    Run SQLite VACUUM and WAL checkpoints across all Kanso databases,
    reclaiming fragmented space and returning the total bytes reclaimed.
    """
    db_paths = [
        getattr(control, 'cacheFile', None),
        getattr(control, 'malSyncDB', None),
        getattr(control, 'searchHistoryDB', None),
    ]

    total_reclaimed = 0
    defer_vacuum, defer_reason = control.should_defer_heavy_db_maintenance()
    if defer_vacuum:
        control.log(
            f"Skipping SQLite VACUUM under 32-bit memory pressure ({defer_reason}); "
            "running low-memory PASSIVE WAL checkpoint + PRAGMA optimize instead",
            'warning',
        )

    for path in db_paths:
        if path and os.path.exists(path):
            try:
                wal_path = f"{path}-wal"
                size_before = os.path.getsize(path) + (os.path.getsize(wal_path) if os.path.exists(wal_path) else 0)

                with _db().SQL(path) as cur:
                    if defer_vacuum:
                        cur.execute("PRAGMA wal_checkpoint(PASSIVE)")
                        cur.execute("PRAGMA optimize")
                        cur.execute("PRAGMA shrink_memory")
                    else:
                        cur.execute("VACUUM")
                        cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                        cur.execute("PRAGMA optimize")

                size_after = os.path.getsize(path) + (os.path.getsize(wal_path) if os.path.exists(wal_path) else 0)
                reclaimed = max(0, size_before - size_after)
                total_reclaimed += reclaimed
                control.log(f"Vacuumed {os.path.basename(path)}: reclaimed {_db()._format_db_bytes(reclaimed)}", 'info')
            except Exception as e:
                control.log(f"Failed to vacuum {path}: {e}", 'warning')

    return total_reclaimed

def check_database_integrity():
    """
    Run PRAGMA integrity_check across all 6 Kanso SQLite databases.
    Returns (all_ok: bool, results: dict of {db_name: status_str}).
    """
    results = {}
    all_ok = True

    for name, path, _ in _all_database_specs():
        if not path or not os.path.exists(path):
            results[name] = "Not initialized"
            continue
        try:
            with _db().SQL(path, is_readonly=True) as cur:
                cur.execute("PRAGMA integrity_check")
                row = cur.fetchone()
                status = row.get('integrity_check', 'ok') if row else 'ok'
                results[name] = status
                if str(status).lower() != 'ok':
                    all_ok = False
        except Exception as e:
            results[name] = f"Error: {e}"
            all_ok = False

    return all_ok, results
