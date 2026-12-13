# -*- coding: utf-8 -*-
"""
    Kanso Add-on - Watch Progress Scrobble Dispatch, Resume Bookmarks & Trakt IDs
    Extracted from ui/player.py (Wave 3) behind backwards-compatible re-exports
    while preserving WatchlistPlayer state contracts and mock targets.
"""

import json
import service

from resources.lib.ui import control, database


# ═══════════════════════════════════════════════════════════════════════════
#  Watched Progress, Watch History, Resume Bookmarks & Widget Refresh
# ═══════════════════════════════════════════════════════════════════════════

def compute_watched_percent(current_time, total_time):
    """Return watched percentage (0..100+) or 0 when total_time is 0/None."""
    return (current_time / total_time) * 100 if total_time else 0


def dispatch_watched_progress(mal_id, episode, watchlist_update_fn=None):
    """Update local SQLite eps_watched, watch history, and remote watchlist trackers."""
    try:
        show_meta = database.get_show(mal_id)
        if show_meta and show_meta.get('kodi_meta'):
            kodi_meta = database.loads(show_meta['kodi_meta'])
            current_watched = (
                int(kodi_meta.get('eps_watched') or 0)
                if str(kodi_meta.get('eps_watched') or 0).isdigit()
                else 0
            )
            if int(episode or 1) > current_watched:
                kodi_meta['eps_watched'] = int(episode or 1)
                database.update_kodi_meta(mal_id, kodi_meta)
    except Exception as e:
        control.log(f'Failed to update local eps_watched: {e}', 'warning')

    try:
        from resources.lib import Main
        Main.save_to_watch_history(mal_id, episode)
    except Exception as e:
        control.log(f'Failed to update watch history on watched percent: {e}', 'warning')

    if callable(watchlist_update_fn):
        any_completed = watchlist_update_fn(mal_id, episode)
        if any_completed:
            if not control.monitor.waitForAbort(3):
                service.sync_watchlist(True)


def record_playback_start(mal_id, episode, playlist_size=1):
    """Record current show/episode in watch history, track consecutive autoplay, and flag last_watched."""
    previous_last_watched = control.getSetting('addon.last_watched')
    current_mal_id = str(mal_id)
    try:
        from resources.lib import Main
        Main.save_to_watch_history(mal_id, episode)
    except Exception as e:
        control.log(f'Failed to save watch history: {e}', 'warning')

    # Track consecutive autoplay count for "Still Watching?" binge safeguard
    consecutive_str = control.playerWindow.getProperty('kanso.consecutive_autoplay')
    if not consecutive_str or playlist_size <= 1:
        control.playerWindow.setProperty('kanso.consecutive_autoplay', '1')
    else:
        try:
            cur_count = int(consecutive_str)
        except ValueError:
            cur_count = 0
        control.playerWindow.setProperty('kanso.consecutive_autoplay', str(cur_count + 1))

    if previous_last_watched != current_mal_id:
        control.setSetting('addon.last_watched', current_mal_id)
        control.log(f'Last watched changed from {previous_last_watched} to {current_mal_id}')
        # Defer refresh to avoid blocking playback
        control.setGlobalProp('kanso.menu.needs_refresh', 'true')
    else:
        control.log(f'Last watched show unchanged ({current_mal_id}) - updated episode {episode} in watch history')


def persist_video_resume_point(target_file, position, total_time):
    """Persist or clear Kodi's video resume bookmark via Files.SetFileDetails JSON-RPC."""
    if not target_file or (total_time or 0) <= 60:
        return False
    query = {
        'jsonrpc': '2.0',
        'method': 'Files.SetFileDetails',
        'params': {
            'file': target_file,
            'media': 'video',
            'resume': {
                'position': position,
                'total': total_time,
            },
        },
        'id': 1,
    }
    control.jsonrpc(query)
    return True


def refresh_widgets_if_idle(is_playing_fn=None):
    """Refresh Kodi container widgets if shutdown has not been requested and playback is idle."""
    if control.abort_requested():
        return False
    if callable(is_playing_fn):
        try:
            if is_playing_fn():
                return False
        except Exception:
            pass
    control.clearSettingsCache()
    control.execute('Container.Refresh')
    return True


# ═══════════════════════════════════════════════════════════════════════════
#  Trakt IDs & TVDB Season/Episode Normalization Helpers
# ═══════════════════════════════════════════════════════════════════════════

def resolve_trakt_season_episode(mal_id, episode=1, is_movie=False):
    """Map canonical MAL episode to TVDB/Trakt seasonal (season, episode) via mappings.db & tvdb_rules."""
    try:
        ep_num = int(episode) if episode is not None and str(episode).isdigit() else 1
    except (TypeError, ValueError):
        ep_num = 1
    if is_movie or not mal_id:
        return (None if is_movie else 1), ep_num

    mp = database.get_mappings(mal_id, 'mal_id') or {}
    rules = database.get_tvdb_rules(mal_id) or []
    for rule in rules:
        r_start = rule.get('range_start')
        r_end = rule.get('range_end')
        r_season = rule.get('season')
        try:
            s_val = int(r_season) if r_season is not None else None
            ep_s = int(rule.get('ep_start') or 1)
            rs = int(r_start) if r_start is not None else None
            re_val = int(r_end) if r_end is not None else None
        except (TypeError, ValueError):
            continue
        if s_val is None or s_val < 0 or rs is None:
            continue
        max_mal_ep = (ep_s + max(0, re_val - rs)) if re_val is not None else None
        if ep_num >= ep_s and (max_mal_ep is None or ep_num <= max_mal_ep):
            return s_val, rs + ep_num - ep_s
        if rs == ep_s and rs <= ep_num <= (re_val if re_val is not None else ep_num):
            return s_val, ep_num

    tvdb_s = mp.get('thetvdb_season')
    if tvdb_s is None and not rules:
        try:
            remote_mp = database.resolve_mappings_with_fallback(
                mal_id,
                required_keys=('thetvdb_season',),
                require_all=False,
                fetch_remote=True,
            ) or {}
            tvdb_s = remote_mp.get('thetvdb_season')
            if not mp:
                mp = remote_mp
        except Exception:
            pass
    if tvdb_s is not None and str(tvdb_s).isdigit():
        s_val = int(tvdb_s)
        g_rng = str(mp.get('global_media_episodes') or '')
        if '-' in g_rng and g_rng.split('-', 1)[0].strip().isdigit():
            g_start = int(g_rng.split('-', 1)[0].strip())
            a_rng = str(mp.get('anime_media_episodes') or '')
            a_start = int(a_rng.split('-', 1)[0].strip()) if '-' in a_rng and a_rng.split('-', 1)[0].strip().isdigit() else 1
            if g_start > a_start and ep_num < g_start:
                return s_val, (g_start - a_start) + ep_num
        return s_val, ep_num
    return None, ep_num


def build_trakt_ids(mal_id, fetch_remote=False):
    """Build clean non-null Trakt external ID dict for script.trakt.ids."""
    if not mal_id:
        return {}
    merged = {}
    if fetch_remote:
        try:
            resolved = database.resolve_mappings_with_fallback(
                mal_id,
                required_keys=('thetvdb_id', 'themoviedb_id', 'imdb_id'),
                require_all=False,
                fetch_remote=True,
            ) or {}
            merged.update(resolved)
        except Exception:
            pass
    else:
        try:
            merged.update(database.get_mappings(mal_id, 'mal_id') or {})
        except Exception:
            pass

    uid_row = database.get_unique_ids(mal_id, 'mal_id') or {}
    out = {}
    key_candidates = (
        ('trakt', merged.get('trakt_id') or uid_row.get('trakt')),
        ('slug', merged.get('trakt_slug')),
        ('imdb', merged.get('imdb_id') or uid_row.get('imdb')),
        ('tmdb', merged.get('themoviedb_id') or uid_row.get('tmdb')),
        ('tvdb', merged.get('thetvdb_id') or uid_row.get('tvdb')),
    )
    for k, raw_v in key_candidates:
        if raw_v is None or isinstance(raw_v, bool):
            continue
        s_val = str(raw_v).strip()
        if not s_val or s_val.lower() in ('none', 'null', '0'):
            continue
        if k in ('trakt', 'tmdb', 'tvdb') and s_val.isdigit():
            out[k] = int(s_val)
        else:
            out[k] = s_val
    return out


def publish_trakt_ids(mal_id, fetch_remote=False):
    """Publish cleaned Trakt IDs JSON to Window(10000) property 'script.trakt.ids'."""
    if not control.getBool('trakt.enabled'):
        clear_trakt_ids()
        return {}
    trakt_ids = build_trakt_ids(mal_id, fetch_remote=fetch_remote)
    control.clearGlobalProp('script.trakt.ids')
    if trakt_ids:
        control.setGlobalProp('script.trakt.ids', json.dumps(trakt_ids))
    return trakt_ids


def clear_trakt_ids():
    """Clear Window(10000) property 'script.trakt.ids' cleanly."""
    control.clearGlobalProp('script.trakt.ids')
