# -*- coding: utf-8 -*-
"""ui/db/mappings.py - Read-Only mappings.db, anime_metadata.db & info.db Lookups."""

import json
import os
import re
import time
from sqlite3 import dbapi2

from resources.lib.ui import control, source_utils
from resources.lib.ui.db import db as _db

_SCHEMA_CACHE = {}
_MAL_PIC_REL_RE = re.compile(r'^\d+/\d+\.(?:jpg|jpeg|png|webp)$', re.IGNORECASE)


def normalize_mal_picture_url(pic):
    """Normalize a raw mappings.db/anime_metadata.db picture field to a valid HTTP(S) URL or ''."""
    s = str(pic or '').strip()
    if not s:
        return ''
    low = s.lower()
    if 'no_pic' in low or low.startswith(('pics/', 'primary/')):
        return ''
    if low.startswith(('http://', 'https://')):
        return s
    if _MAL_PIC_REL_RE.match(s):
        return f'https://cdn.myanimelist.net/images/anime/{s}'
    return ''


def _schema_cache_key(db_path, kind):
    try:
        st = os.stat(db_path)
        return (os.path.abspath(db_path), kind, int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return None


def _get_cached_tables(cur, db_path=None):
    ck = _schema_cache_key(db_path, 'tables') if db_path else None
    if ck is not None and ck in _SCHEMA_CACHE:
        return _SCHEMA_CACHE[ck]
    tables = {
        r.get('name')
        for r in (cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() or [])
        if r.get('name')
    }
    if ck is not None:
        if len(_SCHEMA_CACHE) > 64:
            _SCHEMA_CACHE.clear()
        _SCHEMA_CACHE[ck] = tables
    return tables


def _get_cached_columns(cur, table_name, db_path=None):
    ck = _schema_cache_key(db_path, f'cols:{table_name}') if db_path else None
    if ck is not None and ck in _SCHEMA_CACHE:
        return _SCHEMA_CACHE[ck]
    cols = {
        r.get('name')
        for r in (cur.execute(f"PRAGMA table_info({table_name})").fetchall() or [])
        if r.get('name')
    }
    if ck is not None:
        if len(_SCHEMA_CACHE) > 64:
            _SCHEMA_CACHE.clear()
        _SCHEMA_CACHE[ck] = cols
    return cols


def get_mappings(anime_id, send_id):
    if not anime_id or not send_id:
        return {}
    try:
        _db()._validate_identifier(send_id)
    except Exception:
        return {}
    if getattr(control, 'mappingDB', None) and os.path.exists(control.mappingDB):
        for attempt in range(2):
            try:
                with _db().SQL(control.mappingDB, is_readonly=True) as cur:
                    cur.execute(f'SELECT * FROM anime WHERE {send_id}=? ORDER BY mal_id ASC LIMIT 1', (anime_id,))
                    rows = cur.fetchall()
                    if rows:
                        return rows[0]
                break
            except dbapi2.ProgrammingError as exc:
                if attempt == 0 and 'closed database' in str(exc).lower():
                    _db().close_thread_connections(control.mappingDB)
                    continue
                break
            except Exception:
                break
    meta_path = getattr(control, 'metadataDB', None)
    if meta_path and os.path.exists(meta_path):
        try:
            with _db().SQL(meta_path, is_readonly=True) as mcur:
                tables = _get_cached_tables(mcur, meta_path)
                if 'external_ids' in tables:
                    ecols = _get_cached_columns(mcur, 'external_ids', meta_path)
                    if send_id in ecols:
                        erow = mcur.execute(
                            f'SELECT * FROM external_ids WHERE {send_id}=? ORDER BY mal_id ASC LIMIT 1',
                            (anime_id,),
                        ).fetchone()
                        if erow:
                            out = dict(erow)
                            if 'anime_metadata' in tables and out.get('mal_id'):
                                mrow = mcur.execute(
                                    'SELECT * FROM anime_metadata WHERE mal_id=?', (out['mal_id'],)
                                ).fetchone()
                                if mrow:
                                    for k, v in mrow.items():
                                        if k not in out and v is not None:
                                            out[k] = v
                            out.setdefault('_mapping_source', 'anime_metadata.db')
                            return out
        except Exception:
            pass
    return {}


def _format_unique_ids_row(row, srow=None):
    raw_uids = {
        'mal_id':     row.get('mal_id'),
        'mal':        row.get('mal_id'),
        'mal_dub_id': row.get('mal_dub_id'),
        'anilist_id': row.get('anilist_id'),
        'kitsu_id':   row.get('kitsu_id'),
        'anidb':      row.get('anidb_id'),
        'simkl':      row.get('simkl_id'),
        'tvdb':       row.get('thetvdb_id'),
        'tmdb':       row.get('themoviedb_id'),
        'imdb':       row.get('imdb_id'),
        'trakt':      row.get('trakt_id'),
        'trakt_slug': row.get('trakt_slug'),
    }
    if srow:
        for sk, uk in (
            ('livechart_id', 'livechart'),
            ('anisearch_id', 'anisearch'),
            ('anime_planet_id', 'anime_planet'),
            ('animenewsnetwork_id', 'ann'),
        ):
            if srow.get(sk) is not None:
                raw_uids[uk] = srow[sk]
    return {
        k: v for k, v in raw_uids.items()
        if v is not None and str(v).strip() not in ('', 'None', 'null')
    }


def get_unique_ids(anime_id, send_id):
    if not anime_id or not send_id:
        return {}
    map_path = getattr(control, 'mappingDB', None)
    if not map_path or not os.path.exists(map_path):
        return {}
    try:
        _db()._validate_identifier(send_id)
        with _db().SQL(map_path, is_readonly=True) as cur:
            acols = _get_cached_columns(cur, 'anime', map_path)
            slug_col = ', trakt_slug' if 'trakt_slug' in acols else ''
            cur.execute(
                f'SELECT mal_id, mal_dub_id, anilist_id, kitsu_id, anidb_id, '
                f'simkl_id, thetvdb_id, themoviedb_id, imdb_id, trakt_id{slug_col} '
                f'FROM anime WHERE {send_id}=? ORDER BY mal_id ASC LIMIT 1',
                (anime_id,),
            )
            row = cur.fetchone()
            if not row:
                return {}
            srow = None
            if 'schedule_ids' in _get_cached_tables(cur, map_path) and row.get('mal_id'):
                srow = cur.execute('SELECT * FROM schedule_ids WHERE mal_id=?', (row['mal_id'],)).fetchone()
            return _format_unique_ids_row(row, srow)
    except Exception:
        pass
    return {}


def get_unique_ids_batch(mal_ids):
    """Batch-fetch UniqueID dicts for a collection of MAL IDs in 2 indexed SQLite queries."""
    mids = sorted({_coerce_pos_int(m) for m in (mal_ids or ()) if _coerce_pos_int(m)})
    if not mids:
        return {}
    out = {}
    map_path = getattr(control, 'mappingDB', None)
    if map_path and os.path.exists(map_path):
        try:
            with _db().SQL(map_path, is_readonly=True) as cur:
                tables = _get_cached_tables(cur, map_path)
                if 'anime' in tables:
                    acols = _get_cached_columns(cur, 'anime', map_path)
                    slug_col = ', trakt_slug' if 'trakt_slug' in acols else ''
                    has_sched = 'schedule_ids' in tables
                    for i in range(0, len(mids), 200):
                        chunk = mids[i:i + 200]
                        ph = ','.join('?' for _ in chunk)
                        rows = cur.execute(
                            f'SELECT mal_id, mal_dub_id, anilist_id, kitsu_id, anidb_id, '
                            f'simkl_id, thetvdb_id, themoviedb_id, imdb_id, trakt_id{slug_col} '
                            f'FROM anime WHERE mal_id IN ({ph})',
                            tuple(chunk),
                        ).fetchall() or []
                        sched_by_mid = {}
                        if has_sched and rows:
                            for sr in cur.execute(
                                f'SELECT * FROM schedule_ids WHERE mal_id IN ({ph})',
                                tuple(chunk),
                            ).fetchall() or []:
                                smid = _coerce_pos_int(sr.get('mal_id'))
                                if smid:
                                    sched_by_mid[smid] = sr
                        for r in rows:
                            rmid = _coerce_pos_int(r.get('mal_id'))
                            if rmid:
                                out[rmid] = _format_unique_ids_row(r, sched_by_mid.get(rmid))
        except Exception:
            pass

    missing = [m for m in mids if m not in out]
    meta_path = getattr(control, 'metadataDB', None)
    if missing and meta_path and os.path.exists(meta_path):
        try:
            with _db().SQL(meta_path, is_readonly=True) as mcur:
                mtables = _get_cached_tables(mcur, meta_path)
                if 'external_ids' in mtables:
                    for i in range(0, len(missing), 200):
                        chunk = missing[i:i + 200]
                        ph = ','.join('?' for _ in chunk)
                        for er in mcur.execute(
                            f'SELECT * FROM external_ids WHERE mal_id IN ({ph})',
                            tuple(chunk),
                        ).fetchall() or []:
                            emid = _coerce_pos_int(er.get('mal_id'))
                            if emid:
                                out[emid] = _format_unique_ids_row(er, er)
        except Exception:
            pass
    return out


def get_mal_ids(anime_id, send_id):
    if not anime_id or not send_id:
        return []
    if not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    try:
        _db()._validate_identifier(send_id)
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            cur.execute(
                f'SELECT * FROM anime WHERE {send_id}=? ORDER BY mal_id ASC', (anime_id,))
            return cur.fetchall() or []
    except Exception:
        pass
    return []

def get_tvdb_rules(mal_id):
    """Fetch optional split-cour / absolute episode rules from mappings.db tvdb_rules table."""
    if not mal_id:
        return []
    if not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    rows = []
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            has_tbl = cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tvdb_rules'"
            ).fetchone()
            if not has_tbl:
                return []
            cur.execute(
                'SELECT * FROM tvdb_rules WHERE mal_id=? ORDER BY season, range_start',
                (int(mal_id),),
            )
            rows = cur.fetchall() or []
    except Exception:
        return []
    return rows

def get_mappings_metadata():
    """Return row count, tvdb_rules, aliases, franchise links, schedule IDs, and build_meta."""
    info = {
        'row_count': 0,
        'rule_count': 0,
        'alias_count': 0,
        'franchise_link_count': 0,
        'schedule_id_count': 0,
        'filler_range_count': 0,
        'last_updated': 0,
        'schema_version': '',
        'built_at_utc': '',
    }
    if not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return info
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            tables = {
                r.get('name')
                for r in (cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() or [])
                if r.get('name')
            }
            for tbl, out_key in (
                ('anime', 'row_count'),
                ('tvdb_rules', 'rule_count'),
                ('anime_aliases', 'alias_count'),
                ('franchise_links', 'franchise_link_count'),
                ('schedule_ids', 'schedule_id_count'),
                ('filler_ranges', 'filler_range_count'),
            ):
                if tbl in tables:
                    row = cur.execute(f'SELECT COUNT(*) AS cnt FROM {tbl}').fetchone()
                    if row:
                        info[out_key] = int(row.get('cnt') or 0)
            if 'activities' in tables:
                act = cur.execute('SELECT last_updated FROM activities WHERE sync_id=1').fetchone()
                if act and str(act.get('last_updated') or '').isdigit():
                    info['last_updated'] = int(act['last_updated'])
            if 'build_meta' in tables:
                for mrow in cur.execute('SELECT key, value FROM build_meta').fetchall() or []:
                    k = mrow.get('key')
                    if k in ('schema_version', 'built_at_utc'):
                        info[k] = str(mrow.get('value') or '')
    except Exception:
        pass
    return info

def get_metadata_db_info():
    """Return row_count, alias_count, external_id_count, synopsis_count, and build_meta for anime_metadata.db."""
    info = {
        'row_count': 0,
        'alias_count': 0,
        'external_id_count': 0,
        'synopsis_count': 0,
        'schema_version': '',
        'built_at_utc': '',
    }
    meta_path = getattr(control, 'metadataDB', None)
    if not meta_path or not os.path.exists(meta_path):
        return info
    try:
        with _db().SQL(meta_path, is_readonly=True) as cur:
            tables = _get_cached_tables(cur, meta_path)
            for tbl, out_key in (
                ('anime_metadata', 'row_count'),
                ('anime_aliases', 'alias_count'),
                ('external_ids', 'external_id_count'),
            ):
                if tbl in tables:
                    row = cur.execute(f'SELECT COUNT(*) AS cnt FROM {tbl}').fetchone()
                    if row:
                        info[out_key] = int(row.get('cnt') or 0)
            if 'build_meta' in tables:
                for mrow in cur.execute('SELECT key, value FROM build_meta').fetchall() or []:
                    k = mrow.get('key')
                    if k == 'synopsis_count':
                        info['synopsis_count'] = int(mrow.get('value') or 0)
                    elif k in ('schema_version', 'built_at_utc'):
                        info[k] = str(mrow.get('value') or '')
    except Exception:
        pass
    return info

def get_offline_anime_metadata(mal_id):
    """Fetch rich correlated metadata + external IDs for *mal_id* from anime_metadata.db (with mappings.db fallback)."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    meta_path = getattr(control, 'metadataDB', None)
    if meta_path and os.path.exists(meta_path):
        try:
            with _db().SQL(meta_path, is_readonly=True) as cur:
                tables = _get_cached_tables(cur, meta_path)
                if 'anime_metadata' in tables:
                    row = cur.execute('SELECT * FROM anime_metadata WHERE mal_id=?', (mid,)).fetchone()
                    if row:
                        out = dict(row)
                        if 'external_ids' in tables:
                            erow = cur.execute('SELECT * FROM external_ids WHERE mal_id=?', (mid,)).fetchone()
                            if erow:
                                for k, v in erow.items():
                                    if k not in out and v is not None:
                                        out[k] = v
                        return out
        except Exception:
            pass
    return _db().get_mappings(mid, 'mal_id') or {}

def enrich_rows_from_metadata_db(rows):
    """Batch-enrich mappings.db anime rows with synopsis, age_rating, banner, trailer, native title, dub_status."""
    if not rows:
        return rows
    meta_path = getattr(control, 'metadataDB', None)
    if not meta_path or not os.path.exists(meta_path):
        return rows
    mids = sorted({_coerce_pos_int(r.get('mal_id')) for r in rows if _coerce_pos_int(r.get('mal_id'))})
    if not mids:
        return rows
    try:
        with _db().SQL(meta_path, is_readonly=True) as cur:
            tables = _get_cached_tables(cur, meta_path)
            if 'anime_metadata' not in tables:
                return rows
            acols = _get_cached_columns(cur, 'anime_metadata', meta_path)
            want_cols = [
                c for c in (
                    'title_native', 'end_date', 'synopsis', 'age_rating',
                    'banner_image', 'trailer_yt_id', 'country_of_origin', 'dub_status',
                )
                if c in acols
            ]
            if not want_cols:
                return rows
            sel_sql = ', '.join(want_cols)
            by_mid = {}
            for i in range(0, len(mids), 200):
                chunk = mids[i:i + 200]
                ph = ','.join('?' for _ in chunk)
                for mrow in cur.execute(
                    f'SELECT mal_id, {sel_sql} FROM anime_metadata WHERE mal_id IN ({ph})',
                    tuple(chunk),
                ).fetchall() or []:
                    by_mid[int(mrow['mal_id'])] = mrow
            for r in rows:
                mid = _coerce_pos_int(r.get('mal_id'))
                extra = by_mid.get(mid)
                if extra:
                    for c in want_cols:
                        if extra.get(c) is not None and not r.get(c):
                            r[c] = extra[c]
    except Exception:
        pass
    return rows

def enrich_kodi_items_from_metadata_db(items):
    """Batch-enrich live Kodi directory items with missing trailer, MPAA, banner, country, and plot from anime_metadata.db."""
    if not items:
        return items
    meta_path = getattr(control, 'metadataDB', None)
    if not meta_path or not os.path.exists(meta_path):
        return items
    item_list = list(items)
    if not item_list:
        return item_list

    def _item_mal_id(it):
        if not isinstance(it, dict):
            return None
        info = it.get('info')
        if isinstance(info, dict):
            uids = info.get('UniqueIDs')
            if isinstance(uids, dict):
                mid = _coerce_pos_int(uids.get('mal_id') or uids.get('mal'))
                if mid:
                    return mid
        url = str(it.get('url') or '').strip('/')
        parts = url.split('/')
        if len(parts) >= 2 and parts[0] in ('animes', 'play_movie', 'play') and parts[1].isdigit():
            return _coerce_pos_int(parts[1])
        return None

    mid_pairs = []
    mids_set = set()
    for it in item_list:
        mid = _item_mal_id(it)
        if mid:
            mid_pairs.append((it, mid))
            mids_set.add(mid)
    if not mids_set:
        return item_list

    try:
        with _db().SQL(meta_path, is_readonly=True) as cur:
            tables = _get_cached_tables(cur, meta_path)
            if 'anime_metadata' not in tables:
                return item_list
            acols = _get_cached_columns(cur, 'anime_metadata', meta_path)
            want_cols = [
                c for c in (
                    'title_native', 'synopsis', 'age_rating', 'banner_image',
                    'trailer_yt_id', 'country_of_origin', 'dub_status',
                )
                if c in acols
            ]
            if not want_cols:
                return item_list
            sel_sql = ', '.join(want_cols)
            by_mid = {}
            mids_sorted = sorted(mids_set)
            for i in range(0, len(mids_sorted), 200):
                chunk = mids_sorted[i:i + 200]
                ph = ','.join('?' for _ in chunk)
                for mrow in cur.execute(
                    f'SELECT mal_id, {sel_sql} FROM anime_metadata WHERE mal_id IN ({ph})',
                    tuple(chunk),
                ).fetchall() or []:
                    by_mid[int(mrow['mal_id'])] = mrow

            for it, mid in mid_pairs:
                extra = by_mid.get(mid)
                if not extra:
                    continue
                info = it.get('info')
                if isinstance(info, dict):
                    if not info.get('trailer') and extra.get('trailer_yt_id'):
                        info['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={extra['trailer_yt_id']}"
                    if not info.get('mpaa') and extra.get('age_rating'):
                        info['mpaa'] = str(extra['age_rating']).strip()
                    if not info.get('country') and extra.get('country_of_origin'):
                        info['country'] = [str(extra['country_of_origin']).strip()]
                    cur_plot = str(info.get('plot') or '').strip()
                    if (not cur_plot or cur_plot.lower() in ('none', 'no plot available')) and extra.get('synopsis'):
                        info['plot'] = str(extra['synopsis']).strip()
                img = it.get('image')
                if isinstance(img, dict) and extra.get('banner_image'):
                    if not img.get('banner'):
                        img['banner'] = extra['banner_image']
                    if not img.get('fanart'):
                        img['fanart'] = extra['banner_image']
    except Exception:
        pass
    return item_list


def _mapping_tables(cur):
    return _get_cached_tables(cur, getattr(control, 'mappingDB', None))


def _mapping_anime_columns(cur):
    return _get_cached_columns(cur, 'anime', getattr(control, 'mappingDB', None))

def get_mapping_aliases(mal_id, limit=12):
    """Return deduplicated alternate titles for *mal_id* from metadataDB / mappings.db."""
    mid = _coerce_pos_int(mal_id)
    has_map = bool(getattr(control, 'mappingDB', None) and os.path.exists(control.mappingDB))
    has_meta = bool(getattr(control, 'metadataDB', None) and os.path.exists(control.metadataDB))
    if not mid or (not has_map and not has_meta):
        return []
    aliases = []
    seen = set()

    def _add(val):
        s = str(val or '').strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            aliases.append(s)

    try:
        meta_path = getattr(control, 'metadataDB', None)
        if meta_path and os.path.exists(meta_path):
            with _db().SQL(meta_path, is_readonly=True) as mcur:
                mtables = {
                    r.get('name')
                    for r in (mcur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() or [])
                    if r.get('name')
                }
                if 'anime_metadata' in mtables:
                    mrow = mcur.execute('SELECT mal_title, title_english FROM anime_metadata WHERE mal_id=?', (mid,)).fetchone()
                    if mrow:
                        _add(mrow.get('title_english'))
                        _add(mrow.get('mal_title'))
                if 'anime_aliases' in mtables:
                    mrows = mcur.execute(
                        'SELECT alias FROM anime_aliases WHERE mal_id=? ORDER BY LENGTH(alias), alias LIMIT ?',
                        (mid, int(limit)),
                    ).fetchall() or []
                    for r in mrows:
                        _add(r.get('alias'))
        if len(aliases) >= limit or not has_map:
            return aliases[:limit]
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            tables = _mapping_tables(cur)
            if 'anime' in tables:
                acols = _mapping_anime_columns(cur)
                if 'title_english' in acols:
                    row = cur.execute('SELECT mal_title, title_english FROM anime WHERE mal_id=?', (mid,)).fetchone()
                    if row:
                        _add(row.get('title_english'))
                        _add(row.get('mal_title'))
                else:
                    row = cur.execute('SELECT mal_title FROM anime WHERE mal_id=?', (mid,)).fetchone()
                    if row:
                        _add(row.get('mal_title'))
            if 'anime_aliases' in tables:
                rows = cur.execute(
                    'SELECT title FROM anime_aliases WHERE mal_id=? ORDER BY LENGTH(title), title LIMIT ?',
                    (mid, int(limit)),
                ).fetchall() or []
                for r in rows:
                    _add(r.get('title'))
    except Exception:
        pass
    return aliases[:limit]

_MAPPING_FMT_MAP = {
    'tv': 'TV', 'TV': 'TV', 'TV_SHOW': 'TV',
    'movie': 'MOVIE', 'MOVIE': 'MOVIE',
    'ova': 'OVA', 'OVA': 'OVA',
    'ona': 'ONA', 'ONA': 'ONA',
    'special': 'SPECIAL', 'SPECIAL': 'SPECIAL', 'tv_special': 'SPECIAL', 'TV_SHORT': 'TV',
    'music': 'MUSIC', 'MUSIC': 'MUSIC',
}

_MAPPING_SEASON_ORDER = ('WINTER', 'SPRING', 'SUMMER', 'FALL')

def _normalize_mapping_format(media_format):
    return _MAPPING_FMT_MAP.get(str(media_format or '').strip(), '')

def _mapping_select_columns(cur):
    acols = _mapping_anime_columns(cur)
    extra_cols = [
        f'a.{c}'
        for c in ('year', 'anime_season', 'title_english', 'genres', 'studios', 'start_date', 'trakt_slug')
        if c in acols
    ]
    cols = (
        'a.mal_id, a.mal_dub_id, a.anilist_id, a.mal_title, a.mal_picture, '
        'a.score, a.status, a.anime_media_type, a.anime_media_episodes, '
        'a.duration, a.thetvdb_id, a.themoviedb_id'
        + (', ' + ', '.join(extra_cols) if extra_cols else '')
    )
    return cols, acols

def get_mapping_years(limit=75):
    """Return [{'year': int, 'count': int}, ...] descending from offline mappings.db."""
    if not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    import datetime
    max_year = datetime.date.today().year + 1
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            if 'anime' not in _mapping_tables(cur):
                return []
            if 'year' not in _mapping_anime_columns(cur):
                return []
            rows = cur.execute(
                'SELECT year, COUNT(*) AS cnt FROM anime '
                'WHERE year IS NOT NULL AND year BETWEEN 1950 AND ? '
                'GROUP BY year ORDER BY year DESC LIMIT ?',
                (int(max_year), int(limit)),
            ).fetchall() or []
            return [{'year': int(r['year']), 'count': int(r['cnt'] or 0)} for r in rows if r.get('year')]
    except Exception:
        return []

_MAPPING_FMT_LABELS = (
    ('tv', 'TV Shows', ('TV', 'TV_SHORT')),
    ('movie', 'Movies', ('MOVIE',)),
    ('ova', 'OVAs', ('OVA',)),
    ('ona', 'ONAs', ('ONA',)),
    ('special', 'Specials', ('SPECIAL',)),
    ('music', 'Music', ('MUSIC',)),
)

def get_mapping_season_counts(year, media_format=''):
    """Return {'total': int, 'all_total': int, 'seasons': [...], 'formats': [...]} for *year*."""
    yr = _coerce_pos_int(year)
    empty = {'total': 0, 'all_total': 0, 'seasons': [], 'formats': []}
    if not yr or not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return empty
    target_fmt = _normalize_mapping_format(media_format)
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            if 'anime' not in _mapping_tables(cur):
                return empty
            acols = _mapping_anime_columns(cur)
            if 'year' not in acols:
                return empty
            all_row = cur.execute('SELECT COUNT(*) AS cnt FROM anime WHERE year=?', (yr,)).fetchone()
            all_total = int((all_row or {}).get('cnt') or 0)
            frows = cur.execute(
                'SELECT UPPER(COALESCE(anime_media_type, "")) AS fmt, COUNT(*) AS cnt '
                'FROM anime WHERE year=? GROUP BY UPPER(COALESCE(anime_media_type, ""))',
                (yr,),
            ).fetchall() or []
            fmt_counts = {str(r.get('fmt') or ''): int(r.get('cnt') or 0) for r in frows}
            formats = []
            for fkey, flabel, db_types in _MAPPING_FMT_LABELS:
                fcnt = sum(fmt_counts.get(dt, 0) for dt in db_types)
                if fcnt > 0:
                    formats.append((fkey, flabel, fcnt))

            if target_fmt:
                tot_row = cur.execute(
                    'SELECT COUNT(*) AS cnt FROM anime WHERE year=? AND anime_media_type=?',
                    (yr, target_fmt),
                ).fetchone()
                total = int((tot_row or {}).get('cnt') or 0)
            else:
                total = all_total

            seasons = []
            if 'anime_season' in acols:
                if target_fmt:
                    srows = cur.execute(
                        'SELECT UPPER(anime_season) AS s, COUNT(*) AS cnt FROM anime '
                        'WHERE year=? AND anime_media_type=? AND anime_season IS NOT NULL '
                        'GROUP BY UPPER(anime_season)',
                        (yr, target_fmt),
                    ).fetchall() or []
                else:
                    srows = cur.execute(
                        'SELECT UPPER(anime_season) AS s, COUNT(*) AS cnt FROM anime '
                        'WHERE year=? AND anime_season IS NOT NULL GROUP BY UPPER(anime_season)',
                        (yr,),
                    ).fetchall() or []
                by_s = {str(r.get('s') or ''): int(r.get('cnt') or 0) for r in srows}
                seasons = [(s, by_s[s]) for s in _MAPPING_SEASON_ORDER if by_s.get(s, 0) > 0]
            return {'total': total, 'all_total': all_total, 'seasons': seasons, 'formats': formats}
    except Exception:
        return empty

def browse_mappings_by_year_season(
    year,
    anime_season='',
    media_format='',
    page=1,
    per_page=40,
    sort_key='score',
    dub_only=False,
    genre='',
    studio='',
):
    """Return (rows, has_next) for *year* + optional *anime_season* / *media_format* / *sort_key* from mappings.db."""
    yr = _coerce_pos_int(year)
    if not yr or not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return [], False
    target_fmt = _normalize_mapping_format(media_format)
    seas_u = str(anime_season or '').strip().upper()
    if seas_u not in _MAPPING_SEASON_ORDER:
        seas_u = ''
    page_num = max(1, int(page or 1))
    limit_n = max(1, int(per_page or 40))
    offset_n = (page_num - 1) * limit_n
    sort_norm = str(sort_key or 'score').strip().lower()

    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            if 'anime' not in _mapping_tables(cur):
                return [], False
            cols, acols = _mapping_select_columns(cur)
            if 'year' not in acols:
                return [], False
            clauses = ['a.year = ?']
            params = [yr]
            if seas_u and 'anime_season' in acols:
                clauses.append('UPPER(a.anime_season) = ?')
                params.append(seas_u)
            if target_fmt:
                clauses.append('a.anime_media_type = ?')
                params.append(target_fmt)
            if dub_only and 'mal_dub_id' in acols:
                clauses.append('a.mal_dub_id IS NOT NULL')
            if genre and 'genres' in acols:
                clauses.append('LOWER(COALESCE(a.genres, "")) LIKE ?')
                params.append(f'%{str(genre).strip().lower()}%')
            if studio and 'studios' in acols:
                clauses.append('LOWER(COALESCE(a.studios, "")) LIKE ?')
                params.append(f'%{str(studio).strip().lower()}%')
            where_sql = ' AND '.join(clauses)
            if sort_norm == 'newest' and 'start_date' in acols:
                order_sql = 'COALESCE(a.start_date, "") DESC, a.mal_id DESC'
            elif sort_norm == 'title':
                title_expr = 'COALESCE(a.title_english, a.mal_title)' if 'title_english' in acols else 'a.mal_title'
                order_sql = f'LOWER({title_expr}) ASC, a.mal_id ASC'
            else:
                order_sql = 'COALESCE(a.score, 0) DESC, a.mal_id DESC'
            params.extend([limit_n + 1, offset_n])
            rows = cur.execute(
                f'SELECT {cols} FROM anime a WHERE {where_sql} '
                f'ORDER BY {order_sql} LIMIT ? OFFSET ?',
                tuple(params),
            ).fetchall() or []
            out = [dict(r) for r in rows]
            has_next = len(out) > limit_n
            return enrich_rows_from_metadata_db(out[:limit_n]), has_next
    except Exception:
        return [], False

def search_mappings_by_title(query, limit=25, media_format=''):
    """Offline title + alias search across mappings.db using FTS5 (v2.6+) with LIKE fallback."""
    q = ' '.join(str(query or '').strip().split())
    if len(q) < 2 or not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    target_fmt = _normalize_mapping_format(media_format)
    esc = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    prefix_pat = f"{esc}%"
    sub_pat = f"%{esc}%"
    q_low = q.lower()
    seen_ids = set()
    candidates = []

    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            tables = _mapping_tables(cur)
            if 'anime' not in tables:
                return []
            cols, acols = _mapping_select_columns(cur)
            fmt_sql = " AND a.anime_media_type = ?" if target_fmt else ""

            def _run_fetch(sql, params):
                for row in (cur.execute(sql, params).fetchall() or []):
                    mid = row.get('mal_id')
                    if mid and mid not in seen_ids:
                        seen_ids.add(mid)
                        candidates.append(dict(row))

            if 'anime_fts' in tables:
                fts_tokens = [tok.replace('"', '') for tok in re.findall(r'[\w]+', q) if tok]
                if fts_tokens:
                    fts_expr = ' '.join(f'"{tok}"*' for tok in fts_tokens[:8])
                    p_fts = (fts_expr, target_fmt, int(limit)) if target_fmt else (fts_expr, int(limit))
                    try:
                        _run_fetch(
                            f"SELECT {cols} FROM anime_fts "
                            f"JOIN anime a ON a.mal_id = anime_fts.rowid "
                            f"WHERE anime_fts MATCH ?{fmt_sql} "
                            f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                            p_fts,
                        )
                    except Exception:
                        pass

            if len(candidates) < limit:
                p_pfx = (prefix_pat, target_fmt, int(limit)) if target_fmt else (prefix_pat, int(limit))
                _run_fetch(
                    f"SELECT {cols} FROM anime a WHERE a.mal_title LIKE ? ESCAPE '\\'{fmt_sql} "
                    f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                    p_pfx,
                )
                if 'title_english' in acols and len(candidates) < limit:
                    _run_fetch(
                        f"SELECT {cols} FROM anime a WHERE a.title_english LIKE ? ESCAPE '\\'{fmt_sql} "
                        f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                        p_pfx,
                    )
                if 'anime_aliases' in tables and len(candidates) < limit:
                    _run_fetch(
                        f"SELECT {cols} FROM anime_aliases al JOIN anime a ON a.mal_id = al.mal_id "
                        f"WHERE al.title LIKE ? ESCAPE '\\'{fmt_sql} "
                        f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                        p_pfx,
                    )
            if len(candidates) < limit:
                p_sub = (sub_pat, target_fmt, int(limit)) if target_fmt else (sub_pat, int(limit))
                _run_fetch(
                    f"SELECT {cols} FROM anime a WHERE a.mal_title LIKE ? ESCAPE '\\'{fmt_sql} "
                    f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                    p_sub,
                )
                if 'title_english' in acols and len(candidates) < limit:
                    _run_fetch(
                        f"SELECT {cols} FROM anime a WHERE a.title_english LIKE ? ESCAPE '\\'{fmt_sql} "
                        f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                        p_sub,
                    )
                if 'anime_aliases' in tables and len(candidates) < limit:
                    _run_fetch(
                        f"SELECT {cols} FROM anime_aliases al JOIN anime a ON a.mal_id = al.mal_id "
                        f"WHERE al.title LIKE ? ESCAPE '\\'{fmt_sql} "
                        f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                        p_sub,
                    )
    except Exception:
        return []

    if len(candidates) < limit:
        meta_path = getattr(control, 'metadataDB', None)
        if meta_path and os.path.exists(meta_path):
            try:
                fts_tokens = [tok.replace('"', '') for tok in re.findall(r'[\w]+', q) if tok]
                if fts_tokens:
                    fts_expr = ' '.join(f'"{tok}"*' for tok in fts_tokens[:8])
                    with _db().SQL(meta_path, is_readonly=True) as mcur:
                        mtables = _get_cached_tables(mcur, meta_path)
                        if 'metadata_fts' in mtables and 'anime_metadata' in mtables:
                            m_fmt_sql = " AND a.anime_media_type = ?" if target_fmt else ""
                            m_params = (fts_expr, target_fmt, int(limit)) if target_fmt else (fts_expr, int(limit))
                            for row in (mcur.execute(
                                f"SELECT a.* FROM metadata_fts "
                                f"JOIN anime_metadata a ON a.mal_id = metadata_fts.rowid "
                                f"WHERE metadata_fts MATCH ?{m_fmt_sql} "
                                f"ORDER BY COALESCE(a.score, 0) DESC LIMIT ?",
                                m_params,
                            ).fetchall() or []):
                                mid = row.get('mal_id')
                                if mid and mid not in seen_ids:
                                    seen_ids.add(mid)
                                    candidates.append(dict(row))
            except Exception:
                pass

    def _rank(r):
        title_l = str(r.get('mal_title') or '').lower()
        eng_l = str(r.get('title_english') or '').lower()
        if title_l == q_low or (eng_l and eng_l == q_low):
            exact = 0
        elif title_l.startswith(q_low) or (eng_l and eng_l.startswith(q_low)):
            exact = 1
        else:
            exact = 2
        return (exact, -(float(r.get('score') or 0.0)), int(r.get('mal_id') or 0))

    candidates.sort(key=_rank)
    return enrich_rows_from_metadata_db(candidates[:limit])

_FRANCHISE_ORDER = {
    'PREQUEL': 0,
    'PARENT': 1,
    'SEQUEL': 2,
    'SIDE_STORY': 3,
    'SPIN_OFF': 4,
    'ALTERNATIVE': 5,
    'SUMMARY': 6,
    'RELATED': 7,
}

def get_franchise_entries(mal_id):
    """Return ordered related anime entries from franchise_links (with thetvdb_id sibling fallback)."""
    mid = _coerce_pos_int(mal_id)
    if not mid or not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    entries = []
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            tables = _mapping_tables(cur)
            if 'anime' not in tables:
                return []
            acols = _mapping_anime_columns(cur)
            extra_a = ''.join(f', a.{c}' for c in ('year', 'anime_season') if c in acols)
            extra_bare = ''.join(f', {c}' for c in ('year', 'anime_season') if c in acols)
            if 'franchise_links' in tables:
                rows = cur.execute(
                    'SELECT fl.related_mal_id AS mal_id, fl.relation_type, fl.source, '
                    'a.mal_title, a.mal_picture, a.score, a.status, a.anime_media_type, '
                    'a.anime_media_episodes, a.duration, a.thetvdb_id, a.thetvdb_season, a.thetvdb_part'
                    f'{extra_a} '
                    'FROM franchise_links fl JOIN anime a ON a.mal_id = fl.related_mal_id '
                    'WHERE fl.mal_id=?',
                    (mid,),
                ).fetchall() or []
                entries = [dict(r) for r in rows]

            if not entries:
                self_row = cur.execute('SELECT thetvdb_id FROM anime WHERE mal_id=?', (mid,)).fetchone()
                tvdb_id = (self_row or {}).get('thetvdb_id')
                if tvdb_id:
                    sibs = cur.execute(
                        'SELECT mal_id, "RELATED" AS relation_type, "tvdb_sibling" AS source, '
                        'mal_title, mal_picture, score, status, anime_media_type, '
                        'anime_media_episodes, duration, thetvdb_id, thetvdb_season, thetvdb_part'
                        f'{extra_bare} '
                        'FROM anime WHERE thetvdb_id=? AND mal_id != ? '
                        'ORDER BY CASE WHEN typeof(thetvdb_season)="integer" THEN thetvdb_season ELSE 999 END, '
                        'COALESCE(thetvdb_part, 1), mal_id',
                        (tvdb_id, mid),
                    ).fetchall() or []
                    entries = [dict(r) for r in sibs]
    except Exception:
        return []

    entries.sort(
        key=lambda r: (
            _FRANCHISE_ORDER.get(str(r.get('relation_type') or 'RELATED').upper(), 9),
            int(r.get('mal_id') or 0),
        )
    )
    return enrich_rows_from_metadata_db(entries)

def get_franchise_watch_order(mal_id, max_hops=12):
    """Walk multi-hop PREQUEL/SEQUEL links offline to return chronological watch order including *mal_id*."""
    mid = _coerce_pos_int(mal_id)
    if not mid or not getattr(control, 'mappingDB', None) or not os.path.exists(control.mappingDB):
        return []
    try:
        with _db().SQL(control.mappingDB, is_readonly=True) as cur:
            tables = _mapping_tables(cur)
            if 'anime' not in tables or 'franchise_links' not in tables:
                return []
            cols, _acols = _mapping_select_columns(cur)
            cur_id = mid
            seen_back = {cur_id}
            for _ in range(int(max_hops)):
                pre = cur.execute(
                    "SELECT related_mal_id FROM franchise_links "
                    "WHERE mal_id=? AND UPPER(relation_type)='PREQUEL' ORDER BY related_mal_id LIMIT 1",
                    (cur_id,),
                ).fetchone()
                nxt_pre = _coerce_pos_int((pre or {}).get('related_mal_id'))
                if not nxt_pre or nxt_pre in seen_back:
                    break
                seen_back.add(nxt_pre)
                cur_id = nxt_pre

            chain = []
            seen_fwd = set()
            while cur_id and cur_id not in seen_fwd and len(chain) < int(max_hops) * 2:
                seen_fwd.add(cur_id)
                row = cur.execute(f"SELECT {cols} FROM anime a WHERE a.mal_id=?", (cur_id,)).fetchone()
                if row:
                    chain.append(dict(row))
                seq = cur.execute(
                    "SELECT fl.related_mal_id FROM franchise_links fl "
                    "JOIN anime a ON a.mal_id = fl.related_mal_id "
                    "WHERE fl.mal_id=? AND UPPER(fl.relation_type)='SEQUEL' "
                    "ORDER BY CASE WHEN UPPER(COALESCE(a.anime_media_type,''))='TV' THEN 0 ELSE 1 END, fl.related_mal_id LIMIT 1",
                    (cur_id,),
                ).fetchone()
                cur_id = _coerce_pos_int((seq or {}).get('related_mal_id'))
            return chain
    except Exception:
        return []

def _fetch_sequel_via_anilist_api(mal_id):
    """Live AniList GraphQL fallback to resolve a released SEQUEL when mappings.db lacks one."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    cache_key = f"runtime_sequel:{mid}"
    try:
        cached = _db().cache_get(cache_key)
        if cached and _db().is_cache_valid(cached['date'], 24):
            val = control.loads_json(cached['value'], {})
            return val if isinstance(val, dict) else {}
    except Exception:
        pass

    result = {}
    try:
        from resources.lib.ui import client
        query = (
            'query ($idMal: Int) { Media(idMal: $idMal, type: ANIME) { '
            'relations { edges { relationType node { id idMal format status episodes '
            'title { romaji english } coverImage { large } } } } } }'
        )
        resp = client.post(
            'https://graphql.anilist.co',
            json_data={'query': query, 'variables': {'idMal': mid}},
            timeout=5,
        )
        if resp and (getattr(resp, 'status_code', None) == 200 or getattr(resp, 'ok', False) is True):
            payload = control.safe_json(resp, default={})
            edges = ((((payload.get('data') or {}).get('Media') or {}).get('relations') or {}).get('edges') or [])
            tv_pref = {'TV': 0, 'ONA': 1, 'MOVIE': 2, 'OVA': 3, 'SPECIAL': 4}
            cands = []
            for edge in edges:
                if str((edge or {}).get('relationType') or '').upper() != 'SEQUEL':
                    continue
                node = (edge or {}).get('node') or {}
                seq_mid = _coerce_pos_int(node.get('idMal'))
                status_u = str(node.get('status') or '').upper()
                if not seq_mid or seq_mid == mid or status_u == 'NOT_YET_RELEASED':
                    continue
                titles = node.get('title') or {}
                cands.append({
                    'mal_id': seq_mid,
                    'anilist_id': _coerce_pos_int(node.get('id')),
                    'mal_title': titles.get('romaji') or titles.get('english') or f'Anime {seq_mid}',
                    'title_english': titles.get('english'),
                    'mal_picture': (node.get('coverImage') or {}).get('large') or '',
                    'anime_media_type': str(node.get('format') or 'TV').upper(),
                    'status': 'FINISHED' if status_u == 'FINISHED' else 'ONGOING',
                    'episodes': node.get('episodes'),
                    'relation_type': 'SEQUEL',
                    'source': 'anilist_api',
                })
            if cands:
                cands.sort(key=lambda e: (tv_pref.get(e['anime_media_type'], 5), int(e['mal_id'])))
                result = cands[0]
    except Exception:
        result = {}

    try:
        _db()._cache_write(cache_key, json.dumps(result))
    except Exception:
        pass
    return result


def get_sequel_mal_id(mal_id, fetch_remote=False):
    """Return direct released sequel entry dict for *mal_id* from mappings.db, with optional live AniList API fallback."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    if getattr(control, 'mappingDB', None) and os.path.exists(control.mappingDB):
        try:
            entries = get_franchise_entries(mid)
            tv_pref = {'TV': 0, 'ONA': 1, 'MOVIE': 2, 'OVA': 3, 'SPECIAL': 4}
            sequels = [
                e for e in entries
                if str(e.get('relation_type') or '').upper() == 'SEQUEL'
                and str(e.get('status') or '').upper() != 'UPCOMING'
                and _coerce_pos_int(e.get('mal_id')) not in (None, mid)
            ]
            if sequels:
                sequels.sort(
                    key=lambda e: (
                        tv_pref.get(str(e.get('anime_media_type') or '').upper(), 5),
                        int(e.get('mal_id') or 0),
                    )
                )
                return sequels[0]

            # Sibling fallback: next cour/season sharing thetvdb_id
            cur_row = _db().get_mappings(mid, 'mal_id')
            tvdb_id = cur_row.get('thetvdb_id') if cur_row else None
            if tvdb_id and entries:
                c_season = cur_row.get('thetvdb_season')
                c_part = cur_row.get('thetvdb_part') or 1
                if isinstance(c_season, int) and c_season >= 1:
                    next_cour = [
                        e for e in entries
                        if e.get('thetvdb_season') == c_season and (e.get('thetvdb_part') or 1) == c_part + 1
                        and str(e.get('status') or '').upper() != 'UPCOMING'
                    ]
                    if next_cour:
                        return next_cour[0]
                    next_season = [
                        e for e in entries
                        if e.get('thetvdb_season') == c_season + 1
                        and str(e.get('status') or '').upper() != 'UPCOMING'
                    ]
                    if next_season:
                        return next_season[0]
        except Exception:
            pass
    if fetch_remote:
        return _fetch_sequel_via_anilist_api(mid)
    return {}

def get_schedule_ids(mal_id):
    """Return schedule & external encyclopedia IDs from mappings.db schedule_ids or metadataDB."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    if getattr(control, 'mappingDB', None) and os.path.exists(control.mappingDB):
        try:
            with _db().SQL(control.mappingDB, is_readonly=True) as cur:
                if 'schedule_ids' in _mapping_tables(cur):
                    row = cur.execute('SELECT * FROM schedule_ids WHERE mal_id=?', (mid,)).fetchone()
                    if row:
                        return {k: v for k, v in row.items() if k != 'mal_id' and v is not None}
        except Exception:
            pass
    meta_path = getattr(control, 'metadataDB', None)
    if meta_path and os.path.exists(meta_path):
        try:
            with _db().SQL(meta_path, is_readonly=True) as mcur:
                if 'external_ids' in _get_cached_tables(mcur, meta_path):
                    erow = mcur.execute('SELECT * FROM external_ids WHERE mal_id=?', (mid,)).fetchone()
                    if erow:
                        keys = (
                            'syobocal_tid', 'annict_id', 'livechart_id',
                            'anisearch_id', 'anime_planet_id', 'animenewsnetwork_id', 'animecountdown_id',
                        )
                        return {k: erow[k] for k in keys if k in erow and erow[k] is not None}
        except Exception:
            pass
    return {}

def get_mapping_filler_map(mal_id):
    """Return {ep_num: filler_type} for *mal_id* from mappings.db or metadataDB filler_ranges."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    rows = []
    for db_path in (getattr(control, 'mappingDB', None), getattr(control, 'metadataDB', None)):
        if not db_path or not os.path.exists(db_path):
            continue
        try:
            with _db().SQL(db_path, is_readonly=True) as cur:
                if 'filler_ranges' in _get_cached_tables(cur, db_path):
                    rows = cur.execute(
                        'SELECT ep_start, ep_end, filler_type FROM filler_ranges WHERE mal_id=?',
                        (mid,),
                    ).fetchall() or []
                    if rows:
                        break
        except Exception:
            continue
    if not rows:
        return {}
    out = {}
    for row in rows:
        try:
            ep_s = int(row.get('ep_start') or 0)
            ep_e = int(row.get('ep_end') or 0)
        except (TypeError, ValueError):
            continue
        ftype = str(row.get('filler_type') or '').strip()
        if ep_s >= 1 and ep_e >= ep_s and ftype and (ep_e - ep_s) <= 5000:
            for ep in range(ep_s, ep_e + 1):
                out[ep] = ftype
    return out

def get_episode_offset_from_mappings(mal_id, episode=1):
    """Compute local split-cour / global episode offset using tvdb_rules and global_media_episodes."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return 0
    try:
        ep_num = int(episode) if str(episode or '').isdigit() else 1
    except (ValueError, TypeError):
        ep_num = 1

    # 1. Explicit tvdb_rules offset (range_start - ep_start, with absolute_start fallback)
    for rl in get_tvdb_rules(mid):
        r_start = rl.get('range_start')
        r_end = rl.get('range_end')
        ep_start = rl.get('ep_start') or 1
        abs_start = rl.get('absolute_start')
        if r_start is None and abs_start is None:
            continue
        ep_start_i = int(ep_start)
        if r_start is not None:
            r_start_i = int(r_start)
            local_end = None if r_end is None else ep_start_i + max(0, int(r_end) - r_start_i)
            if ep_num >= ep_start_i and (local_end is None or ep_num <= local_end):
                off = r_start_i - ep_start_i
                if off != 0:
                    return off
        if abs_start is not None:
            abs_start_i = int(abs_start)
            if ep_num >= ep_start_i and abs_start_i > ep_start_i:
                return abs_start_i - ep_start_i

    # 2. Fallback: anime_media_episodes vs global_media_episodes span start diff
    mapping = _db().get_mappings(mid, 'mal_id')
    if mapping:
        a_rng = str(mapping.get('anime_media_episodes') or '')
        g_rng = str(mapping.get('global_media_episodes') or '')
        a_start = int(a_rng.split('-', 1)[0].strip()) if '-' in a_rng and a_rng.split('-', 1)[0].strip().isdigit() else None
        g_start = int(g_rng.split('-', 1)[0].strip()) if '-' in g_rng and g_rng.split('-', 1)[0].strip().isdigit() else None
        if a_start is not None and g_start is not None and g_start > a_start:
            return g_start - a_start
    return 0

def _coerce_pos_int(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    s = str(val).strip()
    return int(s) if s.isdigit() and int(s) > 0 else None

def resolve_mappings_with_fallback(
    mal_id,
    required_keys=('anidb_id', 'thetvdb_id', 'themoviedb_id'),
    require_all=True,
    fetch_remote=True,
):
    """Return mappings row for *mal_id*, healing missing IDs via metadataDB -> cache.db -> AniZip -> Simkl."""
    mid = _coerce_pos_int(mal_id)
    if not mid:
        return {}
    base = dict(_db().get_mappings(mid, 'mal_id') or {})
    meta_extra = get_offline_anime_metadata(mid) if getattr(control, 'metadataDB', None) and os.path.exists(control.metadataDB) else {}
    if meta_extra:
        for mk, mv in meta_extra.items():
            if mv not in (None, '', 0) and base.get(mk) in (None, '', 0):
                base[mk] = mv
    if required_keys:
        satisfied = (
            all(base.get(k) not in (None, '', 0) for k in required_keys)
            if require_all
            else any(base.get(k) not in (None, '', 0) for k in required_keys)
        )
        if satisfied:
            base.setdefault('_mapping_source', 'mappings.db')
            return base

    cache_key = f"runtime_map:{mid}"
    cached_row = None
    try:
        cached_row = _db().cache_get(cache_key)
    except Exception:
        cached_row = None

    overlay = None
    if cached_row:
        try:
            payload = control.loads_json(cached_row['value'], None)
            if isinstance(payload, dict) and 'data' in payload:
                ttl_hours = 168 if payload.get('hit') else 6
                if _db().is_cache_valid(cached_row['date'], ttl_hours):
                    overlay = payload.get('data') or {}
        except Exception:
            overlay = None

    if overlay is None and fetch_remote:
        overlay = {}
        try:
            from resources.lib.ui import client
            resp = client.get('https://api.ani.zip/mappings', params={'mal_id': mid}, timeout=5)
            if resp and (getattr(resp, 'status_code', None) == 200 or getattr(resp, 'ok', False) is True):
                az = control.safe_json(resp, default={})
                m = az.get('mappings') or {}
                for src_k, dest_k in (
                    ('anilist_id', 'anilist_id'),
                    ('kitsu_id', 'kitsu_id'),
                    ('anidb_id', 'anidb_id'),
                    ('thetvdb_id', 'thetvdb_id'),
                    ('themoviedb_id', 'themoviedb_id'),
                    ('simkl_id', 'simkl_id'),
                    ('trakt_id', 'trakt_id'),
                ):
                    v = _coerce_pos_int(m.get(src_k))
                    if v:
                        overlay[dest_k] = v
                if m.get('imdb_id'):
                    overlay['imdb_id'] = str(m['imdb_id']).strip()
                if m.get('type'):
                    overlay['anime_media_type'] = str(m['type']).strip()
                ep1 = (az.get('episodes') or {}).get('1')
                if isinstance(ep1, dict) and ep1.get('seasonNumber') is not None:
                    s_val = _coerce_pos_int(ep1.get('seasonNumber'))
                    if s_val is not None:
                        overlay['thetvdb_season'] = s_val
        except Exception:
            pass

        if not overlay.get('anidb_id') or not overlay.get('thetvdb_id'):
            try:
                from resources.lib.indexers.simkl import SIMKLAPI
                sids = SIMKLAPI().get_mapping_ids_from_simkl(mid, 'mal') or {}
                for src_k, dest_k in (
                    ('simkl', 'simkl_id'),
                    ('simkl_id', 'simkl_id'),
                    ('anidb', 'anidb_id'),
                    ('anidb_id', 'anidb_id'),
                    ('tvdb', 'thetvdb_id'),
                    ('thetvdb_id', 'thetvdb_id'),
                    ('tmdb', 'themoviedb_id'),
                    ('themoviedb_id', 'themoviedb_id'),
                    ('imdb', 'imdb_id'),
                    ('imdb_id', 'imdb_id'),
                ):
                    if sids.get(src_k) and not overlay.get(dest_k):
                        overlay[dest_k] = _coerce_pos_int(sids[src_k]) if dest_k != 'imdb_id' else sids[src_k]
            except Exception:
                pass

        if not overlay.get('anilist_id') and ('anilist_id' in (required_keys or ()) or not required_keys):
            try:
                from resources.lib.ui import client
                resp = client.post(
                    'https://graphql.anilist.co',
                    json_data={
                        'query': 'query ($idMal: Int) { Media(idMal: $idMal, type: ANIME) { id } }',
                        'variables': {'idMal': mid},
                    },
                    timeout=5,
                )
                if resp and (getattr(resp, 'status_code', None) == 200 or getattr(resp, 'ok', False) is True):
                    al_data = control.safe_json(resp, default={})
                    al_v = _coerce_pos_int(((al_data.get('data') or {}).get('Media') or {}).get('id'))
                    if al_v:
                        overlay['anilist_id'] = al_v
            except Exception:
                pass

        try:
            _db()._cache_write(cache_key, json.dumps({'hit': bool(overlay), 'data': overlay}))
        except Exception:
            pass

    if overlay:
        merged = dict(base)
        merged['mal_id'] = mid
        added_any = False
        for k, v in overlay.items():
            if v not in (None, '', 0) and merged.get(k) in (None, '', 0):
                merged[k] = v
                added_any = True
        if added_any:
            merged['_mapping_source'] = 'mappings.db + live overlay' if base else 'live overlay (AniZip/Simkl)'
            return merged

    if base:
        base.setdefault('_mapping_source', 'mappings.db')
    return base

_BUILTIN_API_INFO = {
    'Simkl': {'api_name': 'Simkl', 'api_key': '', 'client_id': '59dfdc579d244e1edf6f89874d521d37a69a95a1abd349910cb056a1872ba2c8', 'client_secret': '', 'description': 'Simkl API'},
    'MyAnimeList': {'api_name': 'MyAnimeList', 'api_key': '', 'client_id': 'a8d85a4106b259b8c9470011ce2f76bc', 'client_secret': '', 'description': 'MyAnimeList API'},
    'Real-Debrid': {'api_name': 'Real-Debrid', 'api_key': '', 'client_id': 'X245A4XAIBGVM', 'client_secret': '', 'description': 'Real-Debrid API'},
    'Premiumize': {'api_name': 'Premiumize', 'api_key': '', 'client_id': '807831898', 'client_secret': '', 'description': 'Premiumize API'},
    'Debrid-Link': {'api_name': 'Debrid-Link', 'api_key': '', 'client_id': 'sdpBuYFQo6L53s3B4apluw', 'client_secret': '', 'description': 'Debrid-Link API'},
    'Fanart-TV': {'api_name': 'Fanart-TV', 'api_key': 'dfe6380e34f49f9b2b9518184922b49c', 'client_id': '', 'client_secret': '', 'description': 'Fanart-TV API'},
    'Anime-Skip': {'api_name': 'Anime-Skip', 'api_key': '', 'client_id': 'buT57NJMu4G65vxGJWdj4UXgnq65Agfi', 'client_secret': '', 'description': 'Anime-Skip API'},
    'AniDB': {'api_name': 'AniDB', 'api_key': '', 'client_id': 'otakukodi', 'client_secret': '', 'description': 'AniDB API'},
    'TMDB': {'api_name': 'TMDB', 'api_key': '6974ec27debf5cce1218136e2a36f64b', 'client_id': '', 'client_secret': '', 'description': 'The Movie Database API'},
    'Teamup': {'api_name': 'Teamup', 'api_key': '7d05c918d14d9a89347492f8916e3a76457de61dd3303e9a31aecb971d6c8149', 'client_id': '', 'client_secret': '', 'description': 'Teamup API'},
    'AnimeSchedule': {'api_name': 'AnimeSchedule', 'api_key': '', 'client_id': '2zuyXQUF6qxMqaEXZ6nP', 'client_secret': 'mSFcWD3lXURQXPAoKHKI5qpV42x6oq', 'description': 'AnimeSchedule API'},
    'MDBList': {'api_name': 'MDBList', 'api_key': '7zya5tee3ruf73cubnb85dsyr', 'client_id': '', 'client_secret': '', 'description': 'MDBList API'},
    'TVDB': {'api_name': 'TVDB', 'api_key': 'edae60dc-1b44-4bac-8db7-65c0aaf5258b', 'client_id': '', 'client_secret': '', 'description': 'TheTVDB API'},
    'Trakt': {'api_name': 'Trakt', 'api_key': '', 'client_id': 'e6a379effbda0b40f5ae06d39336b3c716c7fb86562327a0125f29959b5d5c79', 'client_secret': '0bf24cdc6a51673f23ce065738f9cd35d87196f129ea8836f6372a53fa5d5b76', 'description': 'Trakt API'}
}

def get_info(api_name):
    row = None
    try:
        if getattr(control, 'infoDB', None) and os.path.exists(control.infoDB):
            with _db().SQL(control.infoDB, is_readonly=True) as cur:
                cur.execute('SELECT * FROM info WHERE api_name=?', (api_name,))
                row = cur.fetchone()
    except (dbapi2.DatabaseError, dbapi2.OperationalError) as e:
        control.log(f"get_info error for {api_name}: {e}", 'debug')
    if row and (row.get('client_id') or row.get('api_key')):
        return row
    fallback = _BUILTIN_API_INFO.get(api_name)
    if fallback:
        return dict(fallback)
    return row or {'api_name': api_name, 'client_id': '', 'client_secret': '', 'api_key': ''}
