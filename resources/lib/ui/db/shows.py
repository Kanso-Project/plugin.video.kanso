# -*- coding: utf-8 -*-
"""ui/db/shows.py - Show, Meta, Episode CRUD, Season Packs & Playback Continuity."""

import ast
import json
import time

from resources.lib.ui import control, source_utils
from resources.lib.ui.db import db as _db
from resources.lib.ui.db.connection import _VALID_SYNC_TABLES

_SYNC_TABLE_DDLS = {
    'shows': (
        'CREATE TABLE IF NOT EXISTS shows ('
        'mal_id INTEGER PRIMARY KEY, '
        'anilist_id INTEGER, '
        'simkl_id INTEGER, '
        'kitsu_id INTEGER, '
        'kodi_meta BLOB NOT NULL, '
        'anime_schedule_route TEXT NOT NULL, '
        'UNIQUE(mal_id))'
    ),
    'shows_meta': (
        'CREATE TABLE IF NOT EXISTS shows_meta ('
        'mal_id INTEGER PRIMARY KEY, '
        'meta_ids BLOB, '
        'art BLOB, '
        'UNIQUE(mal_id))'
    ),
    'episodes': (
        'CREATE TABLE IF NOT EXISTS episodes ('
        'mal_id INTEGER NOT NULL, '
        'season INTEGER NOT NULL, '
        'kodi_meta BLOB NOT NULL, '
        'last_updated TEXT NOT NULL, '
        'number INTEGER NOT NULL, '
        'filler TEXT, '
        'anidb_ep_id INTEGER, '
        'FOREIGN KEY(mal_id) REFERENCES shows(mal_id) '
        'ON DELETE CASCADE)'
    ),
    'show_data': (
        'CREATE TABLE IF NOT EXISTS show_data ('
        'mal_id INTEGER PRIMARY KEY, '
        'data BLOB NOT NULL, '
        'last_updated TEXT NOT NULL, '
        'UNIQUE(mal_id))'
    ),
    'watchlist_cache': (
        'CREATE TABLE IF NOT EXISTS watchlist_cache ('
        'id INTEGER PRIMARY KEY AUTOINCREMENT, '
        'service TEXT NOT NULL, '
        'status TEXT NOT NULL, '
        'mal_id INTEGER, '
        'item_order INTEGER NOT NULL, '
        'data BLOB NOT NULL, '
        'last_updated INTEGER NOT NULL, '
        'UNIQUE(service, status, item_order))'
    ),
    'watchlist_activity': (
        'CREATE TABLE IF NOT EXISTS watchlist_activity ('
        'service TEXT PRIMARY KEY, '
        'activity_timestamp TEXT NOT NULL, '
        'last_checked INTEGER NOT NULL)'
    ),
    'anilist_enrichment': (
        'CREATE TABLE IF NOT EXISTS anilist_enrichment ('
        'mal_id INTEGER PRIMARY KEY, '
        'data BLOB NOT NULL, '
        'last_updated INTEGER NOT NULL)'
    ),
}

def _ensure_sync_table(table_name):
    ddl = _SYNC_TABLE_DDLS.get(table_name)
    if ddl and getattr(control, 'malSyncDB', None):
        _db()._ensure_table(control.malSyncDB, table_name, ddl)

def get_show(mal_id):
    _db()._ensure_sync_table('shows')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('SELECT * FROM shows WHERE mal_id=?', (mal_id,))
        return cur.fetchone()

def update_show(mal_id, kodi_meta, anime_schedule_route=''):
    _db()._ensure_sync_table('shows')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'INSERT INTO shows (mal_id, kodi_meta, anime_schedule_route) VALUES (?, ?, ?) '
            'ON CONFLICT(mal_id) DO UPDATE SET kodi_meta=excluded.kodi_meta, anime_schedule_route=excluded.anime_schedule_route',
            (mal_id, kodi_meta, anime_schedule_route))
        cur.connection.commit()

def get_show_meta(mal_id):
    _db()._ensure_sync_table('shows_meta')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('SELECT * FROM shows_meta WHERE mal_id=?', (mal_id,))
        return cur.fetchone()

def update_show_meta(mal_id, meta_ids, art):
    _db()._ensure_sync_table('shows_meta')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('PRAGMA foreign_keys=OFF')
        cur.execute(
            'REPLACE INTO shows_meta (mal_id, meta_ids, art) VALUES (?, ?, ?)',
            (mal_id, _db().dumps(meta_ids), _db().dumps(art)))
        cur.execute('PRAGMA foreign_keys=ON')
        cur.connection.commit()

def update_kodi_meta(mal_id, kodi_meta):
    _db()._ensure_sync_table('shows')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'UPDATE shows SET kodi_meta=? WHERE mal_id=?',
            (_db().dumps(kodi_meta), mal_id))
        cur.connection.commit()

def add_mapping_id(mal_id, column, value):
    _db()._validate_identifier(column)
    _db()._ensure_sync_table('shows')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            f'UPDATE shows SET {column}=? WHERE mal_id=?', (value, mal_id))
        cur.connection.commit()

def get_show_data(mal_id):
    _db()._ensure_sync_table('show_data')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('SELECT * FROM show_data WHERE mal_id=?', (mal_id,))
        return cur.fetchone()

def update_show_data(mal_id, data, last_updated=''):
    _db()._ensure_sync_table('show_data')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('PRAGMA foreign_keys=OFF')
        cur.execute(
            'REPLACE INTO show_data '
            '(mal_id, data, last_updated) VALUES (?, ?, ?)',
            (mal_id, _db().dumps(data), last_updated))
        cur.execute('PRAGMA foreign_keys=ON')
        cur.connection.commit()

def get_episode(mal_id, episode=None):
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        if episode:
            cur.execute(
                'SELECT * FROM episodes WHERE mal_id=? AND number=?',
                (mal_id, episode))
        else:
            cur.execute(
                'SELECT * FROM episodes WHERE mal_id=?', (mal_id,))
        return cur.fetchone()

def get_episode_list(mal_id):
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('SELECT * FROM episodes WHERE mal_id=?', (mal_id,))
        return cur.fetchall()

def update_episode(mal_id, season, number, update_time, kodi_meta,
                   filler='', anidb_ep_id=''):
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'REPLACE INTO episodes '
            '(mal_id, season, kodi_meta, last_updated, number, filler, anidb_ep_id) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (mal_id, season, kodi_meta, update_time, number, filler, anidb_ep_id))
        cur.connection.commit()

def update_show_season(mal_id, season):
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'UPDATE OR REPLACE episodes SET season=? WHERE mal_id=? AND season!=?',
            (season, mal_id, season))
        cur.connection.commit()

def update_episode_column(mal_id, episode, column, value):
    _db()._validate_identifier(column)
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            f'UPDATE episodes SET {column}=? WHERE mal_id=? AND number=?',
            (value, mal_id, episode))
        cur.connection.commit()

def update_episode_batch(episode_batch):
    """Batch insert/replace episodes in a single transaction using executemany."""
    if not episode_batch:
        return
    _db()._ensure_sync_table('episodes')
    with _db().SQL(control.malSyncDB) as cur:
        cur.executemany(
            'REPLACE INTO episodes '
            '(mal_id, season, kodi_meta, last_updated, number, filler, anidb_ep_id) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            episode_batch)
        cur.connection.commit()

def remove_from_database(table, mal_id):
    if table not in _VALID_SYNC_TABLES:
        raise ValueError(f"Invalid sync table: {table!r}")
    _db()._ensure_sync_table(table)
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(f'DELETE FROM {table} WHERE mal_id=?', (mal_id,))
        cur.connection.commit()

def set_season_pack(mal_id, season, source):
    """Cache the selected season pack source for subsequent episode playback."""
    if not source or not mal_id:
        return
    key = f"season_pack_{mal_id}_{season or 1}"
    source_copy = dict(source)
    source_repr = repr(source_copy)
    duration = 720  # 30 days
    _db()._cache_write(key, source_repr)
    _db()._mem_set(key, source_repr, duration)

def get_season_pack(mal_id, season=1):
    """Retrieve the cached season pack source for this show and season."""
    if not mal_id:
        return None
    key = f"season_pack_{mal_id}_{season or 1}"
    mem = _db()._mem_get(key)
    if mem is not None:
        return mem
    _db()._init_cache_table()
    row = None
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('SELECT value, date FROM cache WHERE key=?', (key,))
        row = cur.fetchone()
    if row and _db().is_cache_valid(row['date'], 720):
        try:
            data = ast.literal_eval(row['value'])
            if data:
                _db()._mem_set(key, row['value'], 720)
                return data
        except (ValueError, SyntaxError) as e:
            control.log(f"cache_get parse error for {key}: {e}", 'debug')
    return None

def clear_season_pack(mal_id=None, season=None):
    """Purge cached season packs from SQLite and memory cache."""
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        if mal_id and season:
            key = f"season_pack_{mal_id}_{season}"
            cur.execute('DELETE FROM cache WHERE key=?', (key,))
            _db()._mem_del(key)
        elif mal_id:
            cur.execute("DELETE FROM cache WHERE key LIKE ?", (f"season_pack_{mal_id}_%",))
            for s in range(1, 10):
                _db()._mem_del(f"season_pack_{mal_id}_{s}")
        else:
            cur.execute("DELETE FROM cache WHERE key LIKE 'season_pack_%'")
            _db()._bump_mem_generation()
        cur.connection.commit()

def _has_cache_id(value):
    """Return True if a cache identifier (mal_id or episode) is non-empty, preserving integer 0."""
    return value is not None and not isinstance(value, bool) and str(value).strip() != ''

def set_episode_sources(mal_id, episode, sources):
    """Cache the scraped/sorted sources list for an episode (e.g. from background pre-scraping)."""
    if not sources or not _has_cache_id(mal_id) or not _has_cache_id(episode):
        return
    key = f"episode_sources_{str(mal_id).strip()}_{str(episode).strip()}"
    sources_repr = repr(sources)
    duration = 4  # 4 hours cache for pre-scraped sources
    _db()._cache_write(key, sources_repr)
    _db()._mem_set(key, sources_repr, duration)

def get_episode_sources(mal_id, episode):
    """Retrieve pre-scraped sources for an episode if valid."""
    if not _has_cache_id(mal_id) or not _has_cache_id(episode):
        return None
    key = f"episode_sources_{str(mal_id).strip()}_{str(episode).strip()}"
    mem = _db()._mem_get(key)
    if mem is not None:
        return mem
    _db()._init_cache_table()
    row = None
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('SELECT value, date FROM cache WHERE key=?', (key,))
        row = cur.fetchone()
    if row and _db().is_cache_valid(row['date'], 4):
        try:
            data = ast.literal_eval(row['value'])
            if data:
                _db()._mem_set(key, row['value'], 4)
                return data
        except (ValueError, SyntaxError) as e:
            control.log(f"cache_get parse error for {key}: {e}", 'debug')
    return None

def clear_episode_sources(mal_id=None, episode=None):
    """Purge cached episode sources from SQLite and memory cache."""
    has_mal = _has_cache_id(mal_id)
    has_ep = _has_cache_id(episode)
    if not (
        (has_mal and has_ep)
        or (has_mal and episode is None)
        or (mal_id is None and episode is None)
    ):
        return
    _db()._init_cache_table()
    with _db().SQL(control.cacheFile) as cur:
        if has_mal and has_ep:
            key = f"episode_sources_{str(mal_id).strip()}_{str(episode).strip()}"
            cur.execute('DELETE FROM cache WHERE key=?', (key,))
            _db()._mem_del(key)
        elif has_mal:
            clean_mal = str(mal_id).strip()
            cur.execute("DELETE FROM cache WHERE key LIKE ?", (f"episode_sources_{clean_mal}_%",))
            _db()._bump_mem_generation()
        else:
            cur.execute("DELETE FROM cache WHERE key LIKE 'episode_sources_%'")
            _db()._bump_mem_generation()
        cur.connection.commit()

def save_last_played_source(mal_id, source):
    """Save structured metadata of the last played source for smart scoring."""
    if not source or not mal_id:
        return
    key = f"last_played_{mal_id}"
    payload = {
        'release_title': source.get('release_title') or source.get('name') or '',
        'release_group': source_utils.extract_release_group(source.get('release_title') or source.get('name') or ''),
        'quality': source.get('quality', 0),
        'provider': source.get('provider', ''),
        'debrid_provider': source.get('debrid_provider', ''),
        'channel': source.get('channel', ''),
        'lang': source.get('lang', 0),
        'sub': source.get('sub', ''),
        'type': source.get('type', ''),
        'package': source_utils.is_season_pack(source),
        'hash': source.get('hash', '')
    }
    _db()._cache_write(key, repr(payload))
    _db()._mem_set(key, repr(payload), 720)

def get_last_played_source(mal_id):
    """Retrieve the last successfully played source profile for a show."""
    if not mal_id:
        return None
    key = f"last_played_{mal_id}"
    mem = _db()._mem_get(key)
    if mem is not None:
        return mem
    _db()._init_cache_table()
    row = None
    with _db().SQL(control.cacheFile) as cur:
        cur.execute('SELECT value, date FROM cache WHERE key=?', (key,))
        row = cur.fetchone()
    if row and _db().is_cache_valid(row['date'], 720):
        try:
            data = ast.literal_eval(row['value'])
            if data:
                _db()._mem_set(key, row['value'], 720)
                return data
        except (ValueError, SyntaxError) as e:
            control.log(f"cache_get parse error for {key}: {e}", 'debug')
    return None
