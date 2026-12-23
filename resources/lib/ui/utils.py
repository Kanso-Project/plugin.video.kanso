"""utils.py - List-Item Allocation & Search History
==================================================
Helpers for creating Kodi directory items, managing search history,
detecting season numbers, and running parallel operations.

Sections
--------
Item Allocation   - allocate_item, parse_view, artwork path cache
Search History    - search_history, parse_history_view, URL mappings
Season Detection  - get_season (regex-based from title list)
Parallel Helpers  - parallel_fetch, parallel_process
"""

import importlib
import os
import re
import concurrent.futures

from functools import partial
from resources.lib.ui import control, router as _router_mod


class _LazyUtilsModule:
    """Defer resources.lib.ui.database import on lightweight static menu routes."""

    def __init__(self, mod_path):
        object.__setattr__(self, '_mod_path', mod_path)
        object.__setattr__(self, '_mod', None)

    def __getattr__(self, name):
        mod = object.__getattribute__(self, '_mod')
        if mod is None:
            mod = importlib.import_module(object.__getattribute__(self, '_mod_path'))
            object.__setattr__(self, '_mod', mod)
        return getattr(mod, name)


if _router_mod.is_lazy_dispatch():
    database = _LazyUtilsModule('resources.lib.ui.database')
else:
    from resources.lib.ui import database


# ═══════════════════════════════════════════════════════════════════════════
#  Item Allocation & Artwork Cache
# ═══════════════════════════════════════════════════════════════════════════

# Cache for artwork file paths to avoid repeated os.path.exists() calls
_artwork_path_cache = {}

# Fallback-only icon aliases for byte-identical PNG pairs deduplicated in context.kanso
_ICON_ALIASES = {
    'currently_watching.png': 'current.png',
    'paused.png': 'on_hold.png',
    'watch_history.png': 'sort_select.png',
    'ovas.png': 'onas.png',
    'upcoming.png': 'latest.png',
    'airing_dubbed_anime.png': 'airing_anime.png',
}


def _get_artwork_path(filename):
    """Get artwork path with caching and fallback-only icon alias resolution."""
    if filename in _artwork_path_cache:
        return _artwork_path_cache[filename]

    genre_path = os.path.join(control.KANSO_GENRE_PATH, filename)
    if os.path.exists(genre_path):
        result = genre_path
    else:
        art_path = os.path.join(control.KANSO_ICONS_PATH, filename)
        if os.path.exists(art_path):
            result = art_path
        else:
            alias = _ICON_ALIASES.get(filename)
            alias_path = os.path.join(control.KANSO_ICONS_PATH, alias) if alias else ''
            result = alias_path if (alias_path and os.path.exists(alias_path)) else art_path
    _artwork_path_cache[filename] = result
    return result


def allocate_item(name, url, isfolder, isplayable, cm, image='', info=None, fanart=None, poster=None, landscape=None, banner=None, clearart=None, clearlogo=None):
    if image and '/' not in image:
        image = _get_artwork_path(image)
    if fanart and not isinstance(fanart, list) and '/' not in fanart:
        fanart = _get_artwork_path(fanart)
    if poster and '/' not in poster:
        poster = _get_artwork_path(poster)
    image_dict = {
        'icon': image or '',
        'thumb': image or ''
    }
    if poster:
        image_dict['poster'] = poster
    if fanart:
        image_dict['fanart'] = fanart
    if landscape:
        image_dict['landscape'] = landscape
    if banner:
        image_dict['banner'] = banner
    if clearart:
        image_dict['clearart'] = clearart
    if clearlogo:
        image_dict['clearlogo'] = clearlogo
    return {
        'isfolder': isfolder,
        'isplayable': isplayable,
        'name': name,
        'url': url,
        'info': info,
        'cm': cm,
        'image': image_dict
    }


# ═══════════════════════════════════════════════════════════════════════════
#  Search History & URL Mappings
# ═══════════════════════════════════════════════════════════════════════════

def get_format_to_url_mappings():
    format_to_url = {
        'anime': 'search_anime/',
        'tv_show': 'search_tv_show/',
        'movie': 'search_movie/',
        'tv_short': 'search_tv_short/',
        'special': 'search_special/',
        'ova': 'search_ova/',
        'ona': 'search_ona/',
        'music': 'search_music/'
    }

    format_to_url_2 = {
        'anime': 'clear_search_history_anime',
        'tv_show': 'clear_search_history_tv_show',
        'movie': 'clear_search_history_movie',
        'tv_short': 'clear_search_history_tv_short',
        'special': 'clear_search_history_special',
        'ova': 'clear_search_history_ova',
        'ona': 'clear_search_history_ona',
        'music': 'clear_search_history_music'
    }

    return format_to_url, format_to_url_2


def parse_history_view(res, cm):
    from urllib.parse import quote
    format = control.getSetting('format')
    format_to_url, _ = get_format_to_url_mappings()

    url = format_to_url.get(format) or format_to_url['anime']
    encoded_res = quote(res, safe='')
    return allocate_item(res, f'{url}{encoded_res}', True, False, cm, 'search.png', {})


def search_history(search_array, format):
    cm = [('Remove from Item', 'remove_search_item'), ("Edit Search Item...", "edit_search_item")]
    format_to_url, format_to_url_2 = get_format_to_url_mappings()

    result = [allocate_item("New Search", format_to_url.get(format), True, False, [], 'new_search.png', {})]
    mapfun = partial(parse_history_view, cm=cm)
    result.append(allocate_item("Clear Search History...", format_to_url_2.get(format), False, False, [], 'clear_search_history.png', {}))
    result += list(map(mapfun, search_array))
    return result


def parse_view(base, isfolder, isplayable, dub=False):
    if control.getBool('divflavors.showdub') and dub:
        base['name'] += ' [COLOR blue](Dub)[/COLOR]'
        base['info']['title'] = base['name']
    poster = base.get("poster") or base["image"]
    cm = list(base.get('cm') or [])
    parsed_view = allocate_item(base["name"], base["url"], isfolder, isplayable, cm, base["image"], base["info"], fanart=base.get("fanart"), poster=poster, landscape=base.get("landscape"), banner=base.get("banner"), clearart=base.get("clearart"), clearlogo=base.get("clearlogo"))
    if control.getBool('divflavors.dubonly') and not dub:
        parsed_view = None
    return parsed_view


# ═══════════════════════════════════════════════════════════════════════════
#  Season Detection
# ═══════════════════════════════════════════════════════════════════════════

_CJK_NUMERALS = '一二三四五六七八九十'
_SEASON_PATTERNS = (
    r'season[\s._-]*(\d{1,2})\b',                        # Season 2, Season2
    r'\b(\d{1,2})(?:st|nd|rd|th)[\s._-]+season\b',       # 2nd Season
    r'(?<![a-z0-9])s(\d{1,2})(?![a-z0-9])',              # S2, S02
    r'第\s*(\d{1,2})\s*[期季]',                           # 第2期
    rf'第\s*([{_CJK_NUMERALS}])\s*[期季]',                # 第二季
)
# A trailing uppercase Roman numeral marks a sequel ("Overlord III"); V and X are skipped as too ambiguous.
_ROMAN_SEASONS = {'II': 2, 'III': 3, 'IV': 4, 'VI': 6, 'VII': 7, 'VIII': 8, 'IX': 9}
_ROMAN_SEASON_RE = re.compile(r'(?<!\bPart )(?<!\bpart )(?<=\s)(II|III|IV|VI|VII|VIII|IX)(?=\s*(?:\(.*\))?$)')
_CONTINUATION_RE = re.compile(r'\b(?:part|cour)[\s._-]*([2-9])\b|\b([2-9])(?:nd|rd|th)[\s._-]+(?:part|cour)\b', re.IGNORECASE)


def _normalize_title_items(titles_list):
    normalized = []
    for item in (titles_list or []):
        if isinstance(item, dict):
            t_str = item.get('title') or item.get('name') or ''
        elif isinstance(item, (list, tuple)):
            t_str = item[1] if len(item) > 1 else (item[0] if item else '')
        else:
            t_str = item
        if t_str is not None:
            s = str(t_str).strip()
            if s:
                normalized.append(s)
    return normalized


def _mapped_season(mal_id):
    meta_ids = database.resolve_mappings_with_fallback(
        mal_id, required_keys=('thetvdb_season',), require_all=False, fetch_remote=False
    )
    if meta_ids and meta_ids.get('thetvdb_season') is not None:
        tvdb_season = meta_ids.get('thetvdb_season')
        if tvdb_season in (0, '0', 'a'):
            return 1
        try:
            return int(tvdb_season)
        except (ValueError, TypeError):
            pass
    return None


def _parse_season(titles_list, roman=True):
    """Read a season from titles. Returns (season, source).

    source is 'title' for an explicit season marker, or 'default' when nothing
    trustworthy was found, including a bare trailing number ("Kaiju No. 8").
    roman=False ignores Roman numerals, which are often part of the name ("Lupin III").
    """
    titles = _normalize_title_items(titles_list)
    for pattern in _SEASON_PATTERNS:
        for title in titles:
            match = re.search(pattern, title, re.IGNORECASE)
            if match:
                value = match.group(1)
                season = _CJK_NUMERALS.index(value) + 1 if value in _CJK_NUMERALS else int(value)
                if 1 <= season <= 10:
                    return season, 'title'

    for title in (titles if roman else ()):
        match = _ROMAN_SEASON_RE.search(title)
        if match:
            return _ROMAN_SEASONS[match.group(1)], 'title'

    if not any(' part ' in title.lower() or ' cour ' in title.lower() for title in titles):
        for title in titles:
            match = re.search(r'\s(\d+)$', title)
            if match and 1 <= int(match.group(1)) <= 10:
                return int(match.group(1)), 'default'

    for t_str in titles:
        m = re.search(r' (\d)[ rnt][ sdh(]', f' {t_str}  ')
        if m and 1 <= int(m.group(1)) <= 10:
            return int(m.group(1)), 'title'

    return 1, 'default'


def get_season(titles_list, mal_id):
    mapped = _mapped_season(mal_id)
    if mapped is not None:
        return mapped
    return _parse_season(titles_list)[0]


def _fetch_anizip_summary(mal_id):
    from resources.lib.indexers import anizip
    try:
        data = anizip.ANIZIPAPI().get_anime_info(mal_id)
    except Exception as e:
        control.log(f'ani.zip lookup failed for {mal_id}: {e}', 'warning')
        return None
    if not data or not isinstance(data, dict):
        return None

    episodes = data.get('episodes') or {}
    numbers = sorted(int(number) for number in episodes if str(number).isdigit())
    first_key = numbers[0] if numbers else 1
    first = episodes.get(str(first_key), {}) if numbers else {}
    season = first.get('seasonNumber')
    episode_number = first.get('episodeNumber')
    absolute_number = first.get('absoluteEpisodeNumber')
    offset = 0
    if isinstance(absolute_number, int) and absolute_number > first_key:
        offset = absolute_number - first_key
    elif isinstance(episode_number, int) and episode_number > first_key:
        offset = episode_number - first_key

    summary = {
        'season': season if isinstance(season, int) and season > 0 else None,
        'offset': offset,
    }
    tvdb_id = (data.get('mappings') or {}).get('thetvdb_id')
    if tvdb_id:
        summary['tvdb_id'] = tvdb_id
    return summary


def get_anizip_summary(mal_id):
    return database.get(_fetch_anizip_summary, 24, mal_id, key='anizip_summary') or {}


def resolve_season(titles_list, mal_id):
    """Best known season for a show. Returns (season, source)."""
    mapped = _mapped_season(mal_id)
    if mapped is not None:
        return mapped, 'mapping'
    anizip_season = get_anizip_summary(mal_id).get('season')
    if anizip_season:
        return anizip_season, 'anizip'
    return _parse_season(titles_list)


def get_source_context(mal_id, kodi_meta, stored_season, episode):
    """Season and filter hints for a scrape. Returns (season, hints)."""
    kodi_meta = kodi_meta or {}
    title_candidates = [t for t in (kodi_meta.get('name'), kodi_meta.get('ename')) if t]
    season, source = resolve_season(title_candidates, mal_id)
    if source == 'default' and stored_season and int(stored_season) > 1:
        season, source = int(stored_season), 'title'
    if stored_season and int(stored_season) != season and source != 'default':
        control.log(f'Correcting stored season {stored_season} -> {season} for {mal_id} ({source})')
        database.update_show_season(mal_id, season)

    mp = database.resolve_mappings_with_fallback(
        mal_id, required_keys=('thetvdb_id', 'global_media_episodes'), require_all=False, fetch_remote=False
    ) or {}
    summary = {}
    offset = database.get_episode_offset_from_mappings(mal_id, episode or 1)
    if not offset:
        has_offline_season_scope = isinstance(mp, dict) and bool(mp) and (
            mp.get('thetvdb_id') is not None
            or mp.get('global_media_episodes')
            or int(season or 1) <= 1
        )
        if not has_offline_season_scope:
            summary = get_anizip_summary(mal_id) or {}
            offset = summary.get('offset') or 0
    try:
        offset_int = int(offset or 0)
        abs_ep = int(episode) + offset_int if offset_int and episode is not None else None
    except (ValueError, TypeError):
        offset_int = 0
        abs_ep = None

    season_episode = None
    if abs_ep is not None and any(_CONTINUATION_RE.search(t) for t in title_candidates):
        season_episode = abs_ep

    tvdb_raw = mp.get('thetvdb_id') or summary.get('tvdb_id')
    tvdb_id = int(tvdb_raw) if str(tvdb_raw or '').isdigit() else None

    hints = {
        'season_source': source,
        'absolute_episode': abs_ep,
        'season_episode': season_episode,
        'episode_offset': offset_int,
        'tvdb_id': tvdb_id,
    }
    if source in ('mapping', 'anizip'):
        # TVDB can keep later parts in an earlier season while releases say "3rd Season".
        # Only accept a higher title season and ignore Roman numerals ("Lupin III").
        title_season, title_source = _parse_season(title_candidates, roman=False)
        if title_source == 'title' and title_season > season:
            hints['alt_season'] = title_season
    return season, hints


def allocate_offline_mapping_items(rows, show_relation=False):
    """Build standard Kodi directory items from offline mappings.db anime/franchise rows."""
    uid_batch = {}
    if rows:
        try:
            from resources.lib.ui import database
            rows = database.enrich_rows_from_metadata_db(list(rows))
            uid_batch = database.get_unique_ids_batch([r.get('mal_id') for r in rows if r.get('mal_id')])
        except Exception:
            pass
    from resources.lib.ui import database as _db_u
    prefer_en = control.getInt('titlelanguage') == 1
    out = []
    for row in rows or ():
        mid = row.get('mal_id')
        if not mid:
            continue
        title_cand = (row.get('title_english') or row.get('mal_title')) if prefer_en else (row.get('mal_title') or row.get('title_english'))
        title = (title_cand or f"Anime {mid}").strip()
        rel = str(row.get('relation_type') or '').replace('_', ' ').title()
        display_name = f"{title} [{rel}]" if (show_relation and rel) else title
        pic = _db_u.normalize_mal_picture_url(row.get('mal_picture'))
        mtype_raw = str(row.get('anime_media_type') or 'TV').upper()
        kodi_mtype = 'movie' if mtype_raw == 'MOVIE' else 'tvshow'
        url = f"animes/{mid}/" if mtype_raw != 'MOVIE' else f"play_movie/{mid}/"
        isfolder = (mtype_raw != 'MOVIE')
        isplayable = (mtype_raw == 'MOVIE')
        year_val = row.get('year')
        seas_val = str(row.get('anime_season') or '').strip()
        year_part = f" • {seas_val.title()} {year_val}" if (year_val and seas_val) else (f" • {year_val}" if year_val else "")
        dub_tag = " • Dub" if (row.get('mal_dub_id') or row.get('dub_status')) else ""
        uids = {'mal_id': str(mid), 'mal': str(mid)}
        mid_int = int(mid) if str(mid).isdigit() else None
        if mid_int and mid_int in uid_batch:
            for uk, uv in uid_batch[mid_int].items():
                if uv is not None and str(uv).strip() not in ('', 'None', 'null', '0'):
                    uids[uk] = str(uv)
        for col_k, uid_k in (
            ('anilist_id', 'anilist_id'),
            ('thetvdb_id', 'tvdb'),
            ('themoviedb_id', 'tmdb'),
        ):
            v = row.get(col_k)
            if v is not None and str(v).strip() not in ('', 'None', 'null', '0'):
                uids.setdefault(uid_k, str(v))
        summary_line = f"{mtype_raw}{year_part}{dub_tag} • Episodes: {row.get('anime_media_episodes') or row.get('episodes') or '?'} • Status: {row.get('status') or 'Unknown'}"
        synopsis = str(row.get('synopsis') or '').strip()
        plot_text = f"{summary_line}\n\n{synopsis}" if synopsis else summary_line
        info = {
            'UniqueIDs': uids,
            'title': display_name,
            'mediatype': kodi_mtype,
            'status': row.get('status') or '',
            'plot': plot_text,
        }
        if row.get('mal_title') and row.get('title_english') and row.get('mal_title') != row.get('title_english'):
            info['originaltitle'] = str(row['mal_title']).strip()
        if row.get('genres'):
            raw_g = str(row['genres'])
            info['genre'] = [g.strip() for g in raw_g.split(',') if g.strip()] if ',' in raw_g else raw_g
        if row.get('studios'):
            raw_s = str(row['studios'])
            info['studio'] = [s.strip() for s in raw_s.split(',') if s.strip()] if ',' in raw_s else raw_s
        if row.get('start_date'):
            info['premiered'] = str(row['start_date']).strip()
        if row.get('age_rating'):
            info['mpaa'] = str(row['age_rating']).strip()
        if row.get('country_of_origin'):
            info['country'] = [str(row['country_of_origin']).strip()]
        if row.get('trailer_yt_id'):
            info['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={row['trailer_yt_id']}"
        if year_val:
            try:
                yr_int = int(year_val)
                info['year'] = yr_int
                info.setdefault('premiered', f"{yr_int:04d}-01-01")
            except (TypeError, ValueError):
                pass
        if row.get('score'):
            info['rating'] = {'score': float(row['score'])}
        if row.get('duration'):
            info['duration'] = int(row['duration'])
        banner_art = row.get('banner_image')
        out.append(allocate_item(display_name, url, isfolder, isplayable, [], image=pic, poster=pic, fanart=banner_art, banner=banner_art, info=info))
    return out


# ═══════════════════════════════════════════════════════════════════════════
#  Parallel Helpers
# ═══════════════════════════════════════════════════════════════════════════

def format_time(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)

    return f"{int(hours):02}:{int(minutes):02}:{int(seconds):02}"


def parallel_fetch(requests_list, max_workers=None, timeout=30):
    """
    Execute multiple HTTP requests in parallel using threading.

    Args:
        requests_list: List of dicts with keys: 'func', 'args' (tuple), 'kwargs' (dict)
        max_workers: Max number of concurrent threads (default: control.max_threads)
        timeout: Timeout for all requests combined (default: 30s, set to None for no timeout)

    Returns:
        List of results in same order as requests_list

    Example:
        requests = [
            {'func': client.get, 'args': (url1,), 'kwargs': {'headers': headers}},
            {'func': client.get, 'args': (url2,), 'kwargs': {'timeout': 10}}
        ]
        results = parallel_fetch(requests)
    """
    if max_workers is None:
        max_workers = control.max_threads

    def execute_request(request):
        try:
            func = request['func']
            args = request.get('args', ())
            kwargs = request.get('kwargs', {})
            return func(*args, **kwargs)
        except Exception as e:
            control.log(f"Parallel request error: {str(e)}")
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks and maintain order with a dict mapping futures to original index
        future_to_index = {executor.submit(execute_request, req): idx for idx, req in enumerate(requests_list)}

        # Create a results list to maintain order
        results = [None] * len(requests_list)

        # Collect results as they complete (true parallel execution)
        # No timeout on as_completed since individual requests might take a while
        for future in concurrent.futures.as_completed(future_to_index):
            idx = future_to_index[future]
            try:
                results[idx] = future.result()
            except Exception as e:
                control.log(f"Parallel request failed: {str(e)}")
                results[idx] = None

    return results


def parallel_process(items, process_func, max_workers=None):
    """
    Process multiple items in parallel using threading.

    Args:
        items: List of items to process
        process_func: Function to apply to each item
        max_workers: Max number of concurrent threads (default: control.max_threads)

    Returns:
        List of results in same order as items

    Example:
        slugs = ['slug1', 'slug2', 'slug3']
        results = parallel_process(slugs, lambda slug: scraper._process(slug))
    """
    if max_workers is None:
        max_workers = control.max_threads
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        results = list(executor.map(process_func, items))
    return results
