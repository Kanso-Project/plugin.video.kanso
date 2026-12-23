# -*- coding: utf-8 -*-
"""ui/db/cache.py - Window-Property RAM Cache, 3-Tier SQLite Cache & Maintenance."""

import ast
import hashlib
import os
import re
import threading
import time

from resources.lib.ui import control
from resources.lib.ui.db import db as _db

_window = control.homeWindow

_MEM_GEN_PROP = f'{control.ADDON_ID}_cache_gen'

_MEM_KEYS_PROP = f'{control.ADDON_ID}_cache_keys'

_MAX_MEM_CACHE_BYTES = 65536  # 64 KB ceiling to prevent Kodi GUI memory bloat

def _get_mem_prefix():
    gen = _db()._window.getProperty(_MEM_GEN_PROP) or '0'
    return f'{control.ADDON_ID}_c{gen}_'

def _register_mem_key(full_key):
    """Keep track of active window property keys for generational garbage collection."""
    try:
        existing = _db()._window.getProperty(_MEM_KEYS_PROP) or ''
        keys = set(existing.split(',')) if existing else set()
        if full_key not in keys:
            keys.add(full_key)
            if len(keys) > 500:
                keys = set(list(keys)[-250:])
            _db()._window.setProperty(_MEM_KEYS_PROP, ','.join(keys))
    except Exception:
        pass

def _bump_mem_generation():
    """Increment generation counter and purge window properties from previous generation."""
    try:
        registered = _db()._window.getProperty(_MEM_KEYS_PROP) or ''
        if registered:
            for k in registered.split(','):
                if k:
                    _db()._window.clearProperty(k)
            _db()._window.clearProperty(_MEM_KEYS_PROP)
    except Exception:
        pass

    try:
        gen = int(_db()._window.getProperty(_MEM_GEN_PROP) or '0') + 1
    except ValueError:
        gen = int(time.time())
    _db()._window.setProperty(_MEM_GEN_PROP, str(gen))

def _mem_get(key):
    """Return parsed data or *None* if missing / expired."""
    prefix = _get_mem_prefix()
    raw = _db()._window.getProperty(prefix + key)
    if not raw:
        return None
    try:
        sep = raw.index('|')
        if int(raw[:sep]) > int(time.time()):
            return ast.literal_eval(raw[sep + 1:])
    except (ValueError, SyntaxError) as e:
        control.log(f"_mem_get parse error for {key}: {e}", 'debug')
    _db()._window.clearProperty(prefix + key)
    return None

def _mem_set(key, value_repr, hours):
    """Store *value_repr* (a ``repr()`` string) with an expiry of *hours*. Payloads >64KB bypass RAM window cache."""
    if not value_repr or len(value_repr) > _MAX_MEM_CACHE_BYTES:
        return
    expires = int(time.time() + hours * 3600)
    full_key = _get_mem_prefix() + key
    _db()._window.setProperty(full_key, f"{expires}|{value_repr}")
    _register_mem_key(full_key)

def _mem_del(key):
    """Remove a single key from the RAM cache."""
    _db()._window.clearProperty(_get_mem_prefix() + key)

def _init_cache_table():
    _db()._ensure_table(
        control.cacheFile, 'cache',
        'CREATE TABLE IF NOT EXISTS cache '
        '(key TEXT UNIQUE, value TEXT, date INTEGER)'
    )
    # Index once at init; avoid running DDL on every cache write (hot path).
    _db()._ensure_table(
        control.cacheFile, 'cache_ix_key',
        'CREATE UNIQUE INDEX IF NOT EXISTS ix_cache ON cache (key)'
    )
    _db()._ensure_table(
        control.cacheFile, 'cache_ix_date',
        'CREATE INDEX IF NOT EXISTS ix_cache_date ON cache (date)'
    )

def _is_empty_result(val):
    """Detect empty results that should not poison the cache.
    Includes None, empty sequences, empty dicts, or torrent dicts with empty buckets."""
    if not val:
        return True
    if isinstance(val, dict):
        if not any(val.values()):
            return True
        if all(isinstance(v, (list, tuple, set, dict)) and not v for v in val.values()):
            return True
    return False

_last_get_cache_hit = threading.local()

def was_last_get_cache_hit() -> bool:
    """Return True if the current thread's most recent database.get() call was served from RAM or SQLite cache."""
    return bool(getattr(_last_get_cache_hit, 'hit', False))

def get(function, duration, *args, **kwargs):
    """Cached function call with 3-tier lookup.

    :param function:  Callable to execute on cache miss.
    :param duration:  Cache validity in **hours**.
    :param args/kwargs:  Forwarded to *function* on miss.
        Special kwarg ``key`` is popped and appended to the cache key.
    """
    _last_get_cache_hit.hit = False
    if duration == 24:
        configured_ttl = control.getInt('cache.metadata.ttl')
        if configured_ttl:
            duration = configured_ttl
    elif duration == 8:
        configured_ttl = control.getInt('cache.scrapers.ttl')
        if configured_ttl:
            duration = configured_ttl

    key = _hash_function(function, args, kwargs)
    if 'key' in kwargs:
        key += kwargs.pop('key')

    # --- Tier 1: RAM (instant) ---
    mem = _db()._mem_get(key)
    if mem is not None and not _is_empty_result(mem):
        _last_get_cache_hit.hit = True
        return mem

    # --- Tier 2: SQLite ---
    _db()._init_cache_table()
    row = None
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('SELECT value, date FROM cache WHERE key=?', (key,))
        row = cur.fetchone()

    if row and _db().is_cache_valid(row['date'], duration):
        try:
            data = ast.literal_eval(row['value'])
            if data is not None and not _is_empty_result(data):
                _db()._mem_set(key, row['value'], duration)
                _last_get_cache_hit.hit = True
                return data
        except Exception:
            control.log(
                f"Cache corrupt for key {key}, fetching fresh data",
                level='warning')

    # --- Tier 3: Fresh call ---
    _last_get_cache_hit.hit = False
    result = function(*args, **kwargs)
    if result is None or _is_empty_result(result):
        return result
    result_repr = repr(result)
    _db()._cache_write(key, result_repr)
    _db()._mem_set(key, result_repr, duration)
    return result

_coalesce_locks = {}

_coalesce_meta_lock = threading.Lock()

_legacy_build_cleaned = False

def get_coalesced(function, duration, *args, **kwargs):
    """Share overlapping progress / metadata calls across concurrent Kodi threads.

    Uses an in-process per-key threading.Lock() guarded by _coalesce_meta_lock,
    double-checking RAM and SQLite caches before executing function(*args, **kwargs).
    """
    global _legacy_build_cleaned
    if duration == 24:
        configured_ttl = control.getInt('cache.metadata.ttl')
        if configured_ttl:
            duration = configured_ttl
    elif duration == 8:
        configured_ttl = control.getInt('cache.scrapers.ttl')
        if configured_ttl:
            duration = configured_ttl

    key = _hash_function(function, args, kwargs)
    if 'key' in kwargs:
        key += kwargs.get('key')

    # Tier 1: RAM cache check (instant)
    mem = _db()._mem_get(key)
    if mem is not None and not _is_empty_result(mem):
        return mem

    # Clean up any legacy .build-* SQLite files if present
    if not _legacy_build_cleaned and getattr(control, 'dataPath', None) and os.path.isdir(control.dataPath):
        _legacy_build_cleaned = True
        try:
            for fname in os.listdir(control.dataPath):
                if '.build-' in fname:
                    try:
                        os.remove(os.path.join(control.dataPath, fname))
                    except OSError:
                        pass
        except OSError:
            pass

    with _coalesce_meta_lock:
        if len(_coalesce_locks) > 256:
            # Prune uncontended coalesce locks to keep long-lived service memory bounded
            idle_keys = [k for k, lk in list(_coalesce_locks.items()) if k != key and not lk.locked()]
            for k in idle_keys[:len(_coalesce_locks) - 128]:
                _coalesce_locks.pop(k, None)
        key_lock = _coalesce_locks.get(key)
        if key_lock is None:
            key_lock = threading.Lock()
            _coalesce_locks[key] = key_lock

    with key_lock:
        # Double-check Tier 1: RAM
        mem = _db()._mem_get(key)
        if mem is not None and not _is_empty_result(mem):
            return mem

        # Double-check Tier 2: SQLite and Tier 3: Fresh call via get()
        return _db().get(function, duration, *args, **kwargs)

def remove(function, *args, **kwargs):
    """Remove the cached value for a function call."""
    try:
        key = _hash_function(function, args, kwargs)
        _db()._cache_delete(key)
        _db()._mem_del(key)
        return True
    except Exception:
        return False

def peek(function, duration=24, *args, **kwargs):
    """Non-blocking check of RAM window cache and SQLite cache.db.

    Returns deserialized cached value on hit, None on miss without calling function.
    """
    if not isinstance(duration, (int, float)):
        args = (duration,) + args
        duration = 24

    if duration == 24:
        configured_ttl = control.getInt('cache.metadata.ttl')
        if configured_ttl:
            duration = configured_ttl
    elif duration == 8:
        configured_ttl = control.getInt('cache.scrapers.ttl')
        if configured_ttl:
            duration = configured_ttl

    if isinstance(function, str):
        key = function
    else:
        kwargs_copy = dict(kwargs)
        extra_key = kwargs_copy.pop('key', '')
        key = _hash_function(function, args, kwargs_copy) + extra_key

    # --- Tier 1: RAM (instant) ---
    mem = _db()._mem_get(key)
    if mem is not None and not _is_empty_result(mem):
        return mem

    # --- Tier 2: SQLite ---
    _db()._init_cache_table()
    row = None
    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute('SELECT value, date FROM cache WHERE key=?', (key,))
            row = cur.fetchone()
    except Exception as e:
        control.log(f"peek SQL error: {e}", level='debug')
        return None

    if row and _db().is_cache_valid(row['date'], duration):
        try:
            data = ast.literal_eval(row['value'])
        except Exception:
            try:
                data = control.loads_json(row['value'], None)
            except Exception:
                data = None

        if data is not None and not _is_empty_result(data):
            _db()._mem_set(key, row['value'], duration)
            return data

    return None

def _hash_function(func, args, kwargs):
    name = re.sub(
        r'.+\smethod\s|.+function\s|\sat\s.+|\sof\s.+', '', repr(func))
    return name + _db().generate_md5((args, kwargs))

def generate_md5(*args):
    """MD5 hex-digest of the string representation of *args*."""
    md5 = hashlib.md5()
    for arg in args:
        md5.update(str(arg).encode())
    return md5.hexdigest()

def is_cache_valid(cached_time, hours):
    """True when *cached_time* (epoch) is younger than *hours*."""
    return (int(time.time()) - cached_time) < (hours * 3600)

def _cache_write(key, value_repr):
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        _db().execute_write_with_retry(
            cur,
            'REPLACE INTO cache (key, value, date) VALUES (?, ?, ?)',
            (key, value_repr, int(time.time())))
        cur.connection.commit()

def _cache_delete(key):
    with _db().SQL(control.cacheFile) as cur:
        _db().execute_write_with_retry(
            cur,
            'DELETE FROM cache WHERE key=?',
            (key,))
        cur.connection.commit()

def hash_function(function_instance, *args):
    function_name = re.sub(
        r'.+\smethod\s|.+function\s|\sat\s.+|\sof\s.+', '',
        repr(function_instance))
    return function_name + _db().generate_md5(args)

def cache_get(key):
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('SELECT * FROM cache WHERE key=?', (key,))
        return cur.fetchone()

def cache_insert(key, value):
    _db()._cache_write(key, value)

def cache_remove(key):
    _db()._cache_delete(key)

def cache_clear():
    """Wipe general cache, debrid cache, watchlist cache, activity, and enrichment data."""
    _db()._bump_mem_generation()
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        cur.execute("DELETE FROM cache")
        cur.connection.commit()
        defer_vacuum, defer_reason = control.should_defer_heavy_db_maintenance()
        if defer_vacuum:
            control.log(f"cache_clear: deferring SQLite VACUUM under 32-bit memory pressure ({defer_reason})", 'warning')
            cur.execute("PRAGMA wal_checkpoint(PASSIVE)")
            cur.execute("PRAGMA shrink_memory")
        else:
            cur.execute("VACUUM")
        cur.connection.commit()

    # Clear debrid cache as well
    try:
        from resources.lib.debrid import debrid_cache
        debrid_cache.clear_debrid_cache()
    except Exception as e:
        control.log(f"Error clearing debrid cache: {e}", 'debug')

    # Reset circuit breaker
    try:
        from resources.lib.pages import circuit_breaker
        circuit_breaker.reset()
    except Exception:
        pass

    control.setSetting('last_played_source', str(None))

    _db().clear_watchlist_cache()
    _db().clear_watchlist_activity()
    _db().clear_anilist_enrichment()

    control.notify(
        f'{control.ADDON_NAME}: {control.lang(30086)}',
        control.lang(30087), time=5000, sound=False)

def cache_clear_providers():
    """Purge provider and scraper cache (torrents, embeds, season packs, debrid hash cache).

    Guarantees a clean, fresh scrape on next playback without touching
    user watchlist, show/episode metadata, or account databases.
    """
    _db()._bump_mem_generation()
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        # 1. Purge season pack torrent listings and last played sources
        cur.execute("DELETE FROM cache WHERE key LIKE 'season_pack_%'")
        cur.execute("DELETE FROM cache WHERE key LIKE 'episode_sources_%'")
        cur.execute("DELETE FROM cache WHERE key LIKE 'last_played_%'")

        # 2. Purge cached scraper results for all providers (torrents, embeds, hosters)
        provider_tokens = [
            'seadex', 'nyaa', 'animetosho', 'nekobt', 'tsukihime', 'torrentio', 'bitsearch', 'piratebay', 'easynews',
            'animepahe', 'animix', 'aniwave', 'hianime', 'animekai',
            'anikoto', 'watchnixtoons2', 'gogoanime', 'kaido', 'kissanime',
            'tokyotosho'
        ]
        for token in provider_tokens:
            cur.execute("DELETE FROM cache WHERE key LIKE ?", (f'%{token}%',))

        # 3. Purge generic get_sources function hashes
        cur.execute("DELETE FROM cache WHERE key LIKE '%get_sources%'")
        cur.connection.commit()

    # 4. Clear debrid hash availability cache (so hashes are re-checked fresh)
    try:
        from resources.lib.debrid import debrid_cache
        debrid_cache.clear_debrid_cache()
    except Exception as e:
        control.log(f"Error clearing debrid hash cache: {e}", 'warning')

    # 5. Reset scraper circuit breaker so any temporarily tripped scrapers can retry
    try:
        from resources.lib.pages import circuit_breaker
        circuit_breaker.reset()
    except Exception as e:
        control.log(f"Error resetting scraper circuit breaker: {e}", 'debug')

    # 6. Reset last played source setting
    control.setSetting('last_played_source', str(None))

    control.notify(
        f'{control.ADDON_NAME}: Provider Cache',
        'Torrents, embeds & debrid cache cleared for clean rescan.',
        time=4000, sound=False
    )

cache_clear_scrapers = cache_clear_providers

def cache_clear_metadata():
    """Purge metadata provider caches (AniList, MAL, Kitsu, Simkl, MDBList, TVDB, AniSkip)."""
    _db()._bump_mem_generation()
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        metadata_tokens = [
            'anilist', 'myanimelist', 'mal', 'kitsu', 'simkl', 'mdblist',
            'tvdb', 'aniskip', 'animeskip', 'introdb', 'jikan', 'anidb', 'anizip', 'fanart',
            'get_base_res', 'get_anime_init', 'get_reviews', 'get_media'
        ]
        for token in metadata_tokens:
            cur.execute("DELETE FROM cache WHERE key LIKE ?", (f'%{token}%',))
        cur.connection.commit()

    control.notify(
        f'{control.ADDON_NAME}: Metadata Cache',
        'Metadata cache successfully cleared.',
        time=4000, sound=False
    )

def prune_expired_cache(max_age_days=30):
    """Purge stale cache.db entries older than max_age_days to bound disk growth."""
    _db()._init_cache_table()
    cutoff = int(time.time()) - (max_age_days * 86400)
    deleted = 0
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('DELETE FROM cache WHERE date < ?', (cutoff,))
        deleted = cur.rowcount
        cur.connection.commit()
    if deleted > 0:
        control.log(f"Database: Pruned {deleted} stale cache entries older than {max_age_days} days", level='info')
    return deleted

def checkpoint_databases(truncate=True):
    """Run PRAGMA wal_checkpoint(TRUNCATE|PASSIVE) across all databases.

    Flushes the SQLite write-ahead log to disk and (when truncate=True) truncates
    the .db-wal file to 0 bytes and runs PRAGMA optimize. When truncate=False
    (shutdown or periodic passive checkpoint), skips PRAGMA optimize and caps
    busy_timeout to 250ms so service.py teardown never exceeds CPythonInvoker's 5s limit.
    """
    db_paths = [
        getattr(control, 'cacheFile', None),
        getattr(control, 'malSyncDB', None),
        getattr(control, 'searchHistoryDB', None),
    ]
    mode = "TRUNCATE" if truncate else "PASSIVE"
    for path in db_paths:
        if path and os.path.exists(path):
            try:
                with _db().SQL(path) as cur:
                    if not truncate:
                        cur.execute("PRAGMA busy_timeout = 250")
                    cur.execute(f"PRAGMA wal_checkpoint({mode})")
                    if truncate:
                        cur.execute("PRAGMA optimize")
            except Exception as e:
                control.log(f"Failed to checkpoint {path}: {e}", 'warning')
