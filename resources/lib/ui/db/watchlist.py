# -*- coding: utf-8 -*-
"""ui/db/watchlist.py - Watchlist Cache, Activity, AniList Enrichment & Search History."""

import time
from sqlite3 import dbapi2

from resources.lib.ui import control
from resources.lib.ui.db import db as _db
from resources.lib.ui.db.connection import _UNPICKLE_ERRORS

_WATCHLIST_SORT_COLUMNS = {
    'title': 'title_en COLLATE NOCASE',
    'title_en': 'title_en COLLATE NOCASE',
    'name': 'title_en COLLATE NOCASE',
    'title_romaji': 'title_romaji COLLATE NOCASE',
    'score': 'score',
    'episodes': 'total_episodes',
    'total_episodes': 'total_episodes',
    'watched': 'episodes_watched',
    'progress': 'episodes_watched',
    'episodes_watched': 'episodes_watched',
    'remaining': 'episodes_remaining',
    'episodes_remaining': 'episodes_remaining',
    'date': 'release_date',
    'release_date': 'release_date',
    'updated': 'updated_at',
    'updated_at': 'updated_at',
    'order': 'item_order',
    'item_order': 'item_order',
    'default': 'item_order'
}

def get_watchlist_cache(service, status, limit=None, offset=0, sort_by=None, order='asc'):
    """Cached watchlist items, optionally sorted and paginated."""
    order_clause = 'DESC' if str(order).upper() == 'DESC' else 'ASC'
    col = _WATCHLIST_SORT_COLUMNS.get(sort_by, 'item_order') if sort_by else 'item_order'

    query = (
        f'SELECT * FROM v_watchlist_items '
        f'WHERE service=? AND status=? '
        f'ORDER BY {col} {order_clause}, id ASC'
    )
    params = [service, status]
    if limit is not None and int(limit) > 0:
        query += ' LIMIT ? OFFSET ?'
        params.extend([int(limit), int(offset)])

    def _exec():
        _db()._ensure_sync_table('watchlist_cache')
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute(query, tuple(params))
            return cur.fetchall()

    res = None
    try:
        res = _exec()
    except Exception:
        pass

    if res is None:
        # View might not exist yet on legacy DBs; build it and retry once
        try:
            from resources.lib.ui.database_sync import SyncDatabase
            SyncDatabase._build_watchlist_view()
            res = _exec()
        except Exception:
            res = None

    if res is None:
        fallback_query = 'SELECT * FROM watchlist_cache WHERE service=? AND status=? ORDER BY item_order ASC, id ASC'
        fparams = [service, status]
        if limit is not None and int(limit) > 0:
            fallback_query += ' LIMIT ? OFFSET ?'
            fparams.extend([int(limit), int(offset)])
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute(fallback_query, tuple(fparams))
            fres = cur.fetchall()
            return fres if fres is not None else []

    return res

def get_watchlist_cache_count(service, status):
    """Count of cached items for a service / status pair."""
    _db()._ensure_sync_table('watchlist_cache')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'SELECT COUNT(*) as count FROM watchlist_cache '
            'WHERE service=? AND status=?', (service, status))
        row = cur.fetchone()
        return row['count'] if row else 0

def get_watchlist_cache_last_updated(service, status):
    """Oldest update timestamp for a service / status pair."""
    _db()._ensure_sync_table('watchlist_cache')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'SELECT MIN(last_updated) as last_updated FROM watchlist_cache '
            'WHERE service=? AND status=?', (service, status))
        row = cur.fetchone()
        return row['last_updated'] if row else None

def save_watchlist_cache(service, status, items):
    """Replace all cache entries for a service / status pair."""
    from resources.lib.ui.database_sync import SyncDatabase
    SyncDatabase._build_watchlist_cache()
    now = int(time.time())
    rows = [
        (service, status, _extract_mal_id(service, item), idx, _db().dumps(item), now)
        for idx, item in enumerate(items)
    ]
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('BEGIN IMMEDIATE')
        cur.execute(
            'DELETE FROM watchlist_cache WHERE service=? AND status=?',
            (service, status))
        if rows:
            cur.executemany(
                'INSERT INTO watchlist_cache '
                '(service, status, mal_id, item_order, data, last_updated) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                rows)
        cur.execute('COMMIT')

def _extract_mal_id(service, item):
    """Pull MAL ID from a watchlist item based on service structure."""
    extractors = {
        'simkl':   lambda i: i.get('show', {}).get('ids', {}).get('mal'),
        'kitsu':   lambda i: i.get('mal_id'),
        'mal':     lambda i: i.get('node', {}).get('id'),
        'anilist': lambda i: i.get('media', {}).get('idMal'),
    }
    fn = extractors.get(service)
    return fn(item) if fn else None

def clear_watchlist_cache(service=None, status=None):
    """Clear cache, optionally filtered by service and/or status."""
    _db()._ensure_sync_table('watchlist_cache')
    with _db().SQL(control.malSyncDB) as cur:
        if service and status:
            cur.execute(
                'DELETE FROM watchlist_cache WHERE service=? AND status=?',
                (service, status))
        elif service:
            cur.execute(
                'DELETE FROM watchlist_cache WHERE service=?', (service,))
        else:
            cur.execute('DELETE FROM watchlist_cache')
        cur.connection.commit()

def is_watchlist_cache_valid(service, status, cache_hours=24):
    """Safety-net fallback (primary invalidation is activity-based)."""
    last = get_watchlist_cache_last_updated(service, status)
    return _db().is_cache_valid(last, cache_hours) if last else False

def get_watchlist_activity(service):
    """Stored activity record for a watchlist service."""
    _db()._ensure_sync_table('watchlist_activity')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'SELECT * FROM watchlist_activity WHERE service=?', (service,))
        return cur.fetchone()

def save_watchlist_activity(service, activity_timestamp):
    """Save the last known activity timestamp for a service."""
    _db()._ensure_sync_table('watchlist_activity')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'REPLACE INTO watchlist_activity '
            '(service, activity_timestamp, last_checked) VALUES (?, ?, ?)',
            (service, str(activity_timestamp), int(time.time())))
        cur.connection.commit()

def clear_watchlist_activity(service=None):
    """Clear stored activity timestamps."""
    _db()._ensure_sync_table('watchlist_activity')
    try:
        with _db().SQL(control.malSyncDB) as cur:
            if service:
                cur.execute(
                    'DELETE FROM watchlist_activity WHERE service=?',
                    (service,))
            else:
                cur.execute('DELETE FROM watchlist_activity')
            cur.connection.commit()
    except (dbapi2.DatabaseError, dbapi2.OperationalError):
        pass  # table may not exist on first run

def get_all_watchlist_mal_ids():
    """All unique MAL IDs across every cached watchlist entry."""
    _db()._ensure_sync_table('watchlist_cache')
    rows = []
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'SELECT DISTINCT mal_id FROM watchlist_cache '
            'WHERE mal_id IS NOT NULL')
        rows = cur.fetchall() or []
    result = []
    for row in rows:
        try:
            result.append(int(row['mal_id']))
        except (ValueError, TypeError):
            pass
    return result

def save_anilist_enrichment_batch(data_list):
    """Save AniList media objects keyed by ``idMal``."""
    if not data_list:
        return
    _db()._ensure_sync_table('anilist_enrichment')
    now = int(time.time())
    rows = [
        (int(item['idMal']), _db().dumps(item), now)
        for item in data_list if item.get('idMal')
    ]
    if not rows:
        return
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('BEGIN IMMEDIATE')
        cur.executemany(
            'REPLACE INTO anilist_enrichment '
            '(mal_id, data, last_updated) VALUES (?, ?, ?)',
            rows)
        cur.execute('COMMIT')

def get_anilist_enrichment_batch(mal_ids, max_age_hours=168):
    """Cached AniList enrichment for given MAL IDs (default 7 days max)."""
    if not mal_ids:
        return {}
    _db()._ensure_sync_table('anilist_enrichment')
    cutoff = int(time.time()) - (max_age_hours * 3600)
    result = {}
    with _db().SQL(control.malSyncDB) as cur:
        ph = ','.join('?' for _ in mal_ids)
        cur.execute(
            f'SELECT * FROM anilist_enrichment '
            f'WHERE mal_id IN ({ph}) AND last_updated > ?',
            [int(m) for m in mal_ids] + [cutoff])
        for row in cur.fetchall():
            try:
                result[row['mal_id']] = _db().loads(row['data'])
            except _UNPICKLE_ERRORS as e:
                control.log(f"get_show_data unpickle error: {e}", 'debug')
    return result

def clear_anilist_enrichment():
    """Clear all AniList enrichment data."""
    _db()._ensure_sync_table('anilist_enrichment')
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute('DELETE FROM anilist_enrichment')
        cur.connection.commit()

_SEARCH_TYPES = (
    'anime', 'movie', 'tv_show', 'tv_short',
    'special', 'ova', 'ona', 'music',
)

def _validate_search_type(media_type):
    if media_type not in _SEARCH_TYPES:
        raise ValueError(f"Invalid search history table: {media_type!r}")
    return media_type

def _ensure_search_tables(cur):
    tag = f"{control.searchHistoryDB}:search_tables"
    if tag in _db()._tables_ready:
        return
    for t in _SEARCH_TYPES:
        cur.execute(f'CREATE TABLE IF NOT EXISTS {t} (value TEXT UNIQUE)')
    _db()._tables_ready.add(tag)

def getSearchHistory(media_type):
    _validate_search_type(media_type)
    with _db().SQL(control.searchHistoryDB) as cur:
        _db()._ensure_search_tables(cur)
        cur.execute(f'SELECT value FROM {media_type} ORDER BY rowid DESC LIMIT 50')
        rows = cur.fetchall()
    return [row['value'] for row in rows]

def addSearchHistory(search_string, media_type):
    _validate_search_type(media_type)
    with _db().SQL(control.searchHistoryDB) as cur:
        _db()._ensure_search_tables(cur)
        cur.execute(
            f'REPLACE INTO {media_type} VALUES (?)', (search_string,))
        cur.connection.commit()

def clearSearchHistory():
    if not control.yesno_dialog(
            control.ADDON_NAME, "Clear all search history?"):
        return
    with _db().SQL(control.searchHistoryDB) as cur:
        for t in _SEARCH_TYPES:
            cur.execute(f'DROP TABLE IF EXISTS {t}')
        defer_vacuum, defer_reason = control.should_defer_heavy_db_maintenance()
        if defer_vacuum:
            control.log(f"clearSearchHistory: deferring SQLite VACUUM under 32-bit memory pressure ({defer_reason})", 'warning')
            cur.execute("PRAGMA wal_checkpoint(PASSIVE)")
            cur.execute("PRAGMA shrink_memory")
        else:
            cur.execute("VACUUM")
        cur.connection.commit()
    _db()._tables_ready.discard(f"{control.searchHistoryDB}:search_tables")
    control.refresh()
    control.notify(
        control.ADDON_NAME, "Search History has been cleared", time=5000)

def clearSearchCatagory(media_type):
    _validate_search_type(media_type)
    if not control.yesno_dialog(
            control.ADDON_NAME, "Clear search history?"):
        return
    with _db().SQL(control.searchHistoryDB) as cur:
        cur.execute(f'DROP TABLE IF EXISTS {media_type}')
        cur.execute(
            f'CREATE TABLE IF NOT EXISTS {media_type} (value TEXT UNIQUE)')
        cur.connection.commit()
    control.refresh()
    control.notify(
        control.ADDON_NAME, "Search History has been cleared", time=5000)

def remove_search(table, value):
    _validate_search_type(table)
    norm = value.strip()
    deleted = 0
    try:
        with _db().SQL(control.searchHistoryDB) as cur:
            _db()._ensure_search_tables(cur)
            cur.execute(f'DELETE FROM {table} WHERE value=?', (norm,))
            deleted = cur.rowcount
            cur.connection.commit()
    except Exception:
        deleted = 0
    control.refresh()
    if deleted == 0:
        control.notify(
            control.ADDON_NAME,
            f"Search item not found: '{norm}'", time=3000)
