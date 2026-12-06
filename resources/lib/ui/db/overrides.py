# -*- coding: utf-8 -*-
"""ui/db/overrides.py - Per-Series Playback Profile & Release-Group Overrides."""

import json
import time

from resources.lib.ui import control, source_utils
from resources.lib.ui.db import db as _db

def _ensure_series_overrides_table():
    cache_key = f"{control.malSyncDB}:series_overrides"
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'CREATE TABLE IF NOT EXISTS series_overrides ('
            'mal_id INTEGER PRIMARY KEY, '
            'audio_lang TEXT, '
            'sub_lang TEXT, '
            'sub_mode TEXT, '
            'preferred_provider TEXT, '
            'preferred_group TEXT DEFAULT "", '
            'excluded_groups TEXT DEFAULT "", '
            'intro_offset_s INTEGER DEFAULT 0, '
            'outro_offset_s INTEGER DEFAULT 0, '
            'episode_offset INTEGER DEFAULT 0, '
            'sub_offset_ms INTEGER DEFAULT 0, '
            'skip_filler_mode TEXT DEFAULT "default", '
            'updated_at INTEGER NOT NULL)'
        )
        cur.execute("PRAGMA table_info(series_overrides)")
        cols = {col['name'] for col in cur.fetchall()}
        if 'episode_offset' not in cols:
            try:
                cur.execute("ALTER TABLE series_overrides ADD COLUMN episode_offset INTEGER DEFAULT 0")
            except Exception:
                pass
        if 'sub_offset_ms' not in cols:
            try:
                cur.execute("ALTER TABLE series_overrides ADD COLUMN sub_offset_ms INTEGER DEFAULT 0")
            except Exception:
                pass
        if 'preferred_group' not in cols:
            try:
                cur.execute('ALTER TABLE series_overrides ADD COLUMN preferred_group TEXT DEFAULT ""')
            except Exception:
                pass
        if 'excluded_groups' not in cols:
            try:
                cur.execute('ALTER TABLE series_overrides ADD COLUMN excluded_groups TEXT DEFAULT ""')
            except Exception:
                pass
        cur.connection.commit()
    _db()._tables_ready.add(cache_key)

def get_series_override(mal_id):
    """Retrieve per-series playback/scraper overrides for a MAL ID."""
    if not mal_id or not str(mal_id).isdigit():
        return None
    _ensure_series_overrides_table()
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute('SELECT * FROM series_overrides WHERE mal_id=?', (int(mal_id),))
            row = cur.fetchone()
            if isinstance(row, dict):
                if 'sub_offset_ms' not in row:
                    row['sub_offset_ms'] = 0
                if 'preferred_group' not in row or row['preferred_group'] is None:
                    row['preferred_group'] = ''
                if 'excluded_groups' not in row or row['excluded_groups'] is None:
                    row['excluded_groups'] = ''
            return row
    except Exception as e:
        control.log(f"get_series_override error for {mal_id}: {e}", level='warning')
        return None

def set_series_override(
    mal_id,
    audio_lang=None,
    sub_lang=None,
    sub_mode=None,
    preferred_provider=None,
    intro_offset_s=0,
    outro_offset_s=0,
    skip_filler_mode='default',
    episode_offset=0,
    sub_offset_ms=None,
    preferred_group=None,
    excluded_groups=None,
):
    """Create or update per-series playback/scraper overrides for a MAL ID."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    _ensure_series_overrides_table()
    existing = None
    if sub_offset_ms is None or preferred_group is None or excluded_groups is None:
        existing = get_series_override(mal_id)
    if sub_offset_ms is None:
        sub_offset_ms = int(existing.get('sub_offset_ms') or 0) if isinstance(existing, dict) else 0
    if preferred_group is None:
        preferred_group = str(existing.get('preferred_group') or '').strip() if isinstance(existing, dict) else ''
    else:
        preferred_group = str(preferred_group or '').strip()
    if excluded_groups is None:
        excluded_groups = str(existing.get('excluded_groups') or '').strip() if isinstance(existing, dict) else ''
    else:
        excluded_groups = str(excluded_groups or '').strip()
    now = int(time.time())
    try:
        with _db().SQL(control.malSyncDB) as cur:
            _db().execute_write_with_retry(
                cur,
                'INSERT OR REPLACE INTO series_overrides '
                '(mal_id, audio_lang, sub_lang, sub_mode, preferred_provider, '
                'preferred_group, excluded_groups, '
                'intro_offset_s, outro_offset_s, episode_offset, sub_offset_ms, skip_filler_mode, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    int(mal_id),
                    str(audio_lang or '').strip() or None,
                    str(sub_lang or '').strip() or None,
                    str(sub_mode or '').strip() or None,
                    str(preferred_provider or '').strip() or None,
                    preferred_group,
                    excluded_groups,
                    int(intro_offset_s or 0),
                    int(outro_offset_s or 0),
                    int(episode_offset or 0),
                    int(sub_offset_ms or 0),
                    str(skip_filler_mode or 'default').strip(),
                    now,
                ),
            )
            cur.connection.commit()
            return True
    except Exception as e:
        control.log(f"set_series_override error for {mal_id}: {e}", level='error')
        return False

def update_series_sub_offset(mal_id, sub_offset_ms):
    """Update only series_overrides.sub_offset_ms for *mal_id*, preserving every other override column."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    existing = get_series_override(mal_id) or {}
    return set_series_override(
        mal_id,
        audio_lang=existing.get('audio_lang'),
        sub_lang=existing.get('sub_lang'),
        sub_mode=existing.get('sub_mode'),
        preferred_provider=existing.get('preferred_provider'),
        intro_offset_s=int(existing.get('intro_offset_s') or 0),
        outro_offset_s=int(existing.get('outro_offset_s') or 0),
        skip_filler_mode=existing.get('skip_filler_mode') or 'default',
        episode_offset=int(existing.get('episode_offset') or 0),
        sub_offset_ms=int(sub_offset_ms or 0),
        preferred_group=existing.get('preferred_group'),
        excluded_groups=existing.get('excluded_groups'),
    )

def pin_series_release_group(mal_id, group_name):
    """Pin (append) a preferred release group for *mal_id*, preserving other overrides & removing from exclusions."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    clean_group = str(group_name or '').strip()
    if not clean_group:
        return unpin_series_release_group(mal_id)
    norm_target = source_utils.normalize_release_group(clean_group)
    existing = get_series_override(mal_id) or {}
    pref_list = source_utils.parse_release_groups(existing.get('preferred_group') or '')
    if not any(g.lower() == norm_target for g in pref_list):
        pref_list.append(clean_group)
    kept_excl = [
        g for g in source_utils.parse_release_groups(existing.get('excluded_groups') or '')
        if g.lower() != norm_target
    ]
    return set_series_override(
        mal_id,
        audio_lang=existing.get('audio_lang'),
        sub_lang=existing.get('sub_lang'),
        sub_mode=existing.get('sub_mode'),
        preferred_provider=existing.get('preferred_provider'),
        intro_offset_s=int(existing.get('intro_offset_s') or 0),
        outro_offset_s=int(existing.get('outro_offset_s') or 0),
        skip_filler_mode=existing.get('skip_filler_mode') or 'default',
        episode_offset=int(existing.get('episode_offset') or 0),
        sub_offset_ms=int(existing.get('sub_offset_ms') or 0),
        preferred_group=source_utils.format_release_groups_csv(pref_list),
        excluded_groups=source_utils.format_release_groups_csv(kept_excl),
    )

def unpin_series_release_group(mal_id, group_name=None):
    """Remove *group_name* from preferred release groups (or clear all when None), preserving other overrides."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    existing = get_series_override(mal_id)
    if not isinstance(existing, dict):
        return True
    if group_name:
        norm_target = source_utils.normalize_release_group(group_name)
        kept_pref = [
            g for g in source_utils.parse_release_groups(existing.get('preferred_group') or '')
            if g.lower() != norm_target
        ]
        new_pref = source_utils.format_release_groups_csv(kept_pref)
    else:
        new_pref = ''
    return set_series_override(
        mal_id,
        audio_lang=existing.get('audio_lang'),
        sub_lang=existing.get('sub_lang'),
        sub_mode=existing.get('sub_mode'),
        preferred_provider=existing.get('preferred_provider'),
        intro_offset_s=int(existing.get('intro_offset_s') or 0),
        outro_offset_s=int(existing.get('outro_offset_s') or 0),
        skip_filler_mode=existing.get('skip_filler_mode') or 'default',
        episode_offset=int(existing.get('episode_offset') or 0),
        sub_offset_ms=int(existing.get('sub_offset_ms') or 0),
        preferred_group=new_pref,
        excluded_groups=existing.get('excluded_groups') or '',
    )

def exclude_series_release_group(mal_id, group_name, remove=False):
    """Add (or remove) a release group in *mal_id*'s excluded_groups list, preserving other overrides."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    clean_group = str(group_name or '').strip()
    if not clean_group:
        return False
    norm_target = source_utils.normalize_release_group(clean_group)
    existing = get_series_override(mal_id) or {}
    groups = source_utils.parse_release_groups(existing.get('excluded_groups') or '')
    pref_list = source_utils.parse_release_groups(existing.get('preferred_group') or '')
    if remove:
        groups = [g for g in groups if g.lower() != norm_target]
    else:
        if not any(g.lower() == norm_target for g in groups):
            groups.append(clean_group)
        pref_list = [g for g in pref_list if g.lower() != norm_target]
    return set_series_override(
        mal_id,
        audio_lang=existing.get('audio_lang'),
        sub_lang=existing.get('sub_lang'),
        sub_mode=existing.get('sub_mode'),
        preferred_provider=existing.get('preferred_provider'),
        intro_offset_s=int(existing.get('intro_offset_s') or 0),
        outro_offset_s=int(existing.get('outro_offset_s') or 0),
        skip_filler_mode=existing.get('skip_filler_mode') or 'default',
        episode_offset=int(existing.get('episode_offset') or 0),
        sub_offset_ms=int(existing.get('sub_offset_ms') or 0),
        preferred_group=source_utils.format_release_groups_csv(pref_list),
        excluded_groups=source_utils.format_release_groups_csv(groups),
    )

def delete_series_override(mal_id):
    """Remove per-series override profile for a MAL ID."""
    if not mal_id or not str(mal_id).isdigit():
        return False
    _ensure_series_overrides_table()
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute('DELETE FROM series_overrides WHERE mal_id=?', (int(mal_id),))
            cur.connection.commit()
            return cur.rowcount > 0
    except Exception as e:
        control.log(f"delete_series_override error for {mal_id}: {e}", level='error')
        return False

def list_series_overrides():
    """Return all configured per-series override profiles ordered by updated_at DESC."""
    _ensure_series_overrides_table()
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute('SELECT * FROM series_overrides ORDER BY updated_at DESC')
            return cur.fetchall() or []
    except Exception as e:
        control.log(f"list_series_overrides error: {e}", level='warning')
        return []
