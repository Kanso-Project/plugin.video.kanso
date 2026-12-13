# -*- coding: utf-8 -*-
"""
    Kanso Add-on - ListItem & Directory Builder Helpers
    Extracted from ui/control.py (Wave 1) to isolate Kodi ListItem metadata,
    studio logo resolution, and directory batch emission behind control.py
    re-exports while preserving dynamic mock/patch targets on control.*.
"""

import os
import re
import random
import threading
import time
import unicodedata
from functools import partial
from concurrent.futures import ThreadPoolExecutor

import xbmc


_route_timing_local = threading.local()


def reset_route_timing():
    """Reset per-thread directory draw timing counters for the current plugin invocation."""
    _route_timing_local.stats = {
        'draw_ms': 0,
        'post_ms': 0,
        'items': 0,
        'cache_disc': None,
        'content': '',
        'draws': 0,
    }


def get_route_timing():
    """Return a copy of the current thread's directory draw timing counters."""
    stats = getattr(_route_timing_local, 'stats', None)
    return dict(stats) if isinstance(stats, dict) else {}


def _record_draw_phase(draw_ms=0, post_ms=0, items=0, cache_disc=None, content=None, increment_draws=False):
    stats = getattr(_route_timing_local, 'stats', None)
    if not isinstance(stats, dict):
        stats = {
            'draw_ms': 0,
            'post_ms': 0,
            'items': 0,
            'cache_disc': None,
            'content': '',
            'draws': 0,
        }
        _route_timing_local.stats = stats
    if draw_ms:
        stats['draw_ms'] += int(draw_ms)
    if post_ms:
        stats['post_ms'] += int(post_ms)
    if items:
        stats['items'] += int(items)
    if cache_disc is not None:
        stats['cache_disc'] = bool(cache_disc)
    if content is not None:
        stats['content'] = str(content)
    if increment_draws:
        stats['draws'] += 1


def _ctrl():
    from resources.lib.ui import control
    return control


# ═══════════════════════════════════════════════════════════════════════════
#  Studio Logo Resolution
# ═══════════════════════════════════════════════════════════════════════════

_studio_logo_index_cache = {}
_STUDIO_LOGO_ALIASES = {
    'ajiadoanimationworks': 'ajiado',
    'bandainamcopictures': 'bnpictures',
    'bnp': 'bnpictures',
    'bibury': 'biburyanimationstudios',
    'biburyanimationstudio': 'biburyanimationstudios',
    'bonesfilm': 'bones',
    'cygames': 'cygamespictures',
    'eightbit': '8bit',
    'gokumi': 'studiogokumi',
    'haoliners': 'haolinersanimation',
    'haolinersanimationleague': 'haolinersanimation',
    'nbcuniversal': 'nbcuniversalentertainmentjapan',
    'olmdigital': 'olm',
    'pierrotfilms': 'pierrot',
    'studio4degc': 'studio4c',
    'studioghibli': 'ghibli',
    'studiogokimi': 'studiogokumi',
    'studiopierrot': 'pierrot',
}


def _normalize_studio_slug(name: str) -> str:
    ascii_name = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]+', '', ascii_name.lower())


def get_studio_logo_path(studio_name: str, style: str = 'coloured') -> str:
    """Resolve high-resolution anime studio logo path in context.kanso with normalization."""
    if not studio_name or style in (None, '', 'none'):
        return ''
    control = _ctrl()
    style_dir = 'white' if str(style).lower() == 'white' else 'coloured'
    studios_root = os.path.join(control.CONTEXT_ADDON_PATH, 'resources', 'images', 'studios', style_dir)

    # 1. Exact file match
    exact_path = os.path.join(studios_root, f"{studio_name}.png")
    if os.path.exists(exact_path):
        return exact_path

    # 2. Normalized alphanumeric match via cached directory index
    cache = control._studio_logo_index_cache
    if style_dir not in cache:
        try:
            if os.path.exists(studios_root):
                cache[style_dir] = {
                    _normalize_studio_slug(os.path.splitext(f)[0]): os.path.join(studios_root, f)
                    for f in os.listdir(studios_root) if f.lower().endswith('.png')
                }
            else:
                cache[style_dir] = {}
        except Exception:
            cache[style_dir] = {}

    norm_target = _normalize_studio_slug(studio_name)
    norm_target = _STUDIO_LOGO_ALIASES.get(norm_target, norm_target)
    match = cache[style_dir].get(norm_target)
    if match and os.path.exists(match):
        return match

    return exact_path


# ═══════════════════════════════════════════════════════════════════════════
#  VideoTags - ListItem Metadata Builder
# ═══════════════════════════════════════════════════════════════════════════

def set_videotags(li, info):
    vinfo: xbmc.InfoTagVideo = li.getVideoInfoTag()
    if title := info.get('title') or info.get('title_userPreferred'):
        vinfo.setTitle(str(title))
    if media_type := info.get('mediatype') or info.get('format'):
        vinfo.setMediaType(str(media_type))
    if tvshow_title := info.get('tvshowtitle'):
        vinfo.setTvShowTitle(str(tvshow_title))
    if plot := info.get('plot'):
        vinfo.setPlot(str(plot))
    if season_plot := info.get('season_plot'):
        if hasattr(vinfo, 'setSeasonPlot'):
            try:
                vinfo.setSeasonPlot(str(season_plot))
            except Exception:
                pass
        li.setProperty('SeasonPlot', str(season_plot))
    if year := info.get('year'):
        try:
            vinfo.setYear(int(year))
        except (ValueError, TypeError):
            pass
    elif premiered := info.get('premiered'):
        # Fallback year extraction from Premiered date (YYYY-MM-DD)
        if len(str(premiered)) >= 4 and str(premiered)[:4].isdigit():
            try:
                vinfo.setYear(int(str(premiered)[:4]))
            except (ValueError, TypeError):
                pass
    dt_str = None
    if premiered := info.get('premiered'):
        vinfo.setPremiered(str(premiered))
        dt_str = str(premiered)
    elif aired := info.get('aired'):
        dt_str = str(aired)
    elif year := info.get('year'):
        try:
            fallback_date = f"{int(year):04d}-01-01"
            vinfo.setPremiered(fallback_date)
            dt_str = fallback_date
        except (ValueError, TypeError):
            pass
    if dt_str and hasattr(li, 'setDateTime'):
        dt_clean = dt_str.strip()[:10]
        if len(dt_clean) == 10 and dt_clean[4] == '-' and dt_clean[7] == '-':
            try:
                li.setDateTime(f"{dt_clean}T00:00:00")
            except Exception:
                pass
        elif len(dt_clean) >= 4 and dt_clean[:4].isdigit():
            try:
                li.setDateTime(f"{dt_clean[:4]}-01-01T00:00:00")
            except Exception:
                pass
    if status := info.get('status'):
        vinfo.setTvShowStatus(str(status))
    if genre := info.get('genre'):
        raw_genres = genre if isinstance(genre, list) else [genre]
        clean_genres = [
            str(g).strip()
            for g in raw_genres
            if g is not None and str(g).strip() and str(g).strip().lower() != 'none'
        ]
        if clean_genres:
            vinfo.setGenres(clean_genres)
    if mpaa := info.get('mpaa'):
        vinfo.setMpaa(str(mpaa))
    if rating := info.get('rating') or info.get('score'):
        if isinstance(rating, dict):
            try:
                vinfo.setRating(float(rating.get('score', 0) or 0), int(rating.get('votes', 0) or 0))
            except (ValueError, TypeError):
                vinfo.setRating(0.0, 0)
        else:
            try:
                vinfo.setRating(float(rating), 0)
            except (ValueError, TypeError):
                vinfo.setRating(0.0, 0)
    if (season := info.get('season')) is not None and str(season).strip() != '':
        try:
            vinfo.setSeason(int(season))
        except (ValueError, TypeError):
            pass
    if episode := info.get('episode') or info.get('episodes') or info.get('total_episodes') or info.get('total_episodes_count'):
        try:
            vinfo.setEpisode(int(episode))
        except (ValueError, TypeError):
            pass
    if aired := info.get('aired'):
        vinfo.setFirstAired(str(aired))
    if playcount := info.get('playcount'):
        try:
            vinfo.setPlaycount(int(playcount))
        except (ValueError, TypeError):
            pass
    if duration := info.get('duration'):
        try:
            vinfo.setDuration(int(duration))
        except (ValueError, TypeError):
            pass
    if code := info.get('code'):
        vinfo.setProductionCode(str(code))
    if studio := info.get('studio'):
        if isinstance(studio, list):
            primary_studio = [s.strip() for s in studio if s and isinstance(s, str) and s.strip()][:1]
            if primary_studio:
                vinfo.setStudios(primary_studio)
                li.setProperty('Studios', ' / '.join(str(s) for s in studio if s))
                li.setProperty('Studio', primary_studio[0])
        elif isinstance(studio, str) and studio:
            clean_studios = [s.strip() for s in studio.split(' / ') if s.strip()]
            if clean_studios:
                vinfo.setStudios(clean_studios[:1])
                li.setProperty('Studios', studio)
                li.setProperty('Studio', clean_studios[0])
    if cast := info.get('cast'):
        vinfo.setCast([
            xbmc.Actor(
                str(c.get('name') or ''),
                str(c.get('role') or ''),
                int(c.get('index') or 0),
                str(c.get('thumbnail') or '')
            )
            for c in cast if isinstance(c, dict)
        ])
    if country := info.get('country'):
        raw_countries = country if isinstance(country, list) else [country]
        clean_countries = [
            str(c).strip()
            for c in raw_countries
            if c is not None and str(c).strip() and str(c).strip().lower() != 'none'
        ]
        if clean_countries:
            vinfo.setCountries(clean_countries)
    if originaltitle := info.get('OriginalTitle') or info.get('originaltitle') or info.get('original_title'):
        vinfo.setOriginalTitle(str(originaltitle))
        li.setProperty('originaltitle', str(originaltitle))
        li.setProperty('OriginalTitle', str(originaltitle))
    if trailer := info.get('trailer'):
        vinfo.setTrailer(str(trailer))

    # Kodi 22+ InfoTagVideo enhancements: Tagline & BCP 47 OriginalLanguage
    if tagline := info.get('tagline'):
        if hasattr(vinfo, 'setTagLine'):
            try:
                vinfo.setTagLine(str(tagline))
            except Exception:
                pass
        li.setProperty('tagline', str(tagline))

    if original_language := info.get('originallanguage') or info.get('original_language'):
        if hasattr(vinfo, 'setOriginalLanguage'):
            try:
                vinfo.setOriginalLanguage(str(original_language))
            except Exception:
                pass
        li.setProperty('OriginalLanguage', str(original_language))
    elif country := info.get('country'):
        lang_map = {'JP': 'ja', 'CN': 'zh', 'KR': 'ko', 'US': 'en', 'GB': 'en'}
        c_code = country[0] if isinstance(country, list) and country else country
        if isinstance(c_code, str) and c_code.upper() in lang_map:
            inferred_lang = lang_map[c_code.upper()]
            if hasattr(vinfo, 'setOriginalLanguage'):
                try:
                    vinfo.setOriginalLanguage(inferred_lang)
                except Exception:
                    pass
            li.setProperty('OriginalLanguage', inferred_lang)

    # Kodi 22+ InfoTagVideo available fanart registration
    if fanarts := info.get('available_fanart') or info.get('fanarts'):
        if hasattr(vinfo, 'setAvailableFanart'):
            try:
                if isinstance(fanarts, list):
                    vinfo.setAvailableFanart([str(f) for f in fanarts if f])
            except Exception:
                pass

    if uniqueids := info.get('UniqueIDs'):
        uniqueids = {
            str(key): str(value)
            for key, value in uniqueids.items()
            if value is not None and str(value).strip() not in ('', 'None', 'null')
        }
        if uniqueids:
            default_uid = next(
                (k for k in ('tvdb', 'tmdb', 'imdb', 'trakt', 'mal', 'mal_id', 'anilist') if k in uniqueids),
                next(iter(uniqueids)),
            )
            try:
                vinfo.setUniqueIDs(uniqueids, default_uid)
            except TypeError:
                vinfo.setUniqueIDs(uniqueids)
            if 'imdb' in uniqueids:
                vinfo.setIMDBNumber(str(uniqueids['imdb']))
            for key, value in uniqueids.items():
                li.setProperty(key, str(value))

    if resume := info.get('resume'):
        try:
            vinfo.setResumePoint(float(resume), 1)
        except (ValueError, TypeError):
            pass

    # HDR surfacing: detect ONLY from explicit hdrtype/hdr_type/hdr, stream_info, or release_title
    # (never from generic anime display title info['title'])
    raw_hdr_hint = info.get('hdrtype') or info.get('hdr_type') or info.get('hdr') or ''
    stream_info_obj = info.get('stream_info')
    rel_title_hint = info.get('release_title') or ''
    if raw_hdr_hint or stream_info_obj is not None or rel_title_hint:
        from resources.lib.ui import source_utils as _su
        hdr_type = _su.detect_hdr_type(raw_hdr_hint or rel_title_hint, stream_info=stream_info_obj)
        hdr_badge = _su.format_hdr_badge(hdr_type)
        if hdr_type:
            if hasattr(vinfo, 'setHdrType'):
                try:
                    hdr_map = {'none': 0, 'hdr10': 1, 'hlg': 2, 'dolbyvision': 3, 'dv': 3, 'hdr10plus': 4, 'hdr': 1}
                    raw_low = str(raw_hdr_hint or hdr_type).strip().lower()
                    val = hdr_map.get(raw_low, hdr_map.get(hdr_type.lower(), int(raw_low) if raw_low.isdigit() else 1))
                    vinfo.setHdrType(val)
                except Exception:
                    pass
            li.setProperty('hdr_type', str(hdr_type or ''))
            li.setProperty('hdr_badge', str(hdr_badge or ''))
            li.setProperty('VideoResolution.HDRType', str(raw_hdr_hint or hdr_type or ''))


# ═══════════════════════════════════════════════════════════════════════════
#  Directory Listing - draw_items / bulk_dir_list / xbmc_add_dir
# ═══════════════════════════════════════════════════════════════════════════

def item_looks_like_next_page_row(item):
    """True when *item* is the standard Next page folder row (next.png artwork)."""
    if not isinstance(item, dict):
        return False
    img = item.get('image')
    if isinstance(img, dict):
        icon = img.get('icon') or ''
    elif isinstance(img, str):
        icon = img
    else:
        icon = ''
    norm = icon.replace('\\', '/').lower()
    return norm.endswith('/next.png') or norm.endswith('next.png')


def schedule_next_page_prefetch(items, prefetch_callable):
    """Prefetching inside short-lived directory invokers causes Kodi CPythonInvoker::onExecutionDone()
    to block waiting for thread termination, leading to 10-30s UI hangs and blocking subsequent directory navigation.
    Retained as safe no-op for backward compatibility."""
    return


def xbmc_add_dir(name, url, art, info, draw_cm, bulk_add, isfolder, isplayable, bulk_prefs=None):
    control = _ctrl()
    u = control.addon_url(str(url or ''))
    liz = control.xbmcgui.ListItem(str(name or ''), offscreen=True)
    if info:
        control.set_videotags(liz, info)
        # Upcoming dub release: render in Label2 (right-aligned between title and watch indicator)
        _code = info.get('code')
        if isinstance(_code, str) and _code.startswith(('Dub ', 'Sub ')) and _code:
            liz.setLabel2(str(_code))
    if draw_cm:
        cm = [
            (
                str(x[0] or ''),
                str(x[1] or '')
                if str(x[1] or '').startswith(('RunPlugin(', 'PlayMedia(', 'Container.', 'ActivateWindow('))
                else f"RunPlugin(plugin://{control.ADDON_ID}/{str(x[1] or '')}/{str(url or '')})"
            )
            for x in draw_cm if x and len(x) >= 2 and x[0] is not None and x[1] is not None
        ]
        if cm:
            liz.addContextMenuItems(cm)
    # Check new artwork.fanart setting (inverted logic from old fanart_disable)
    if bulk_prefs is not None:
        artwork_fanart_enabled = bulk_prefs['artwork_fanart_enabled']
        fanart_select_enabled = bulk_prefs['fanart_select_enabled']
        artwork_clearlogo_enabled = bulk_prefs['artwork_clearlogo_enabled']
        artwork_studios_style = bulk_prefs.get('artwork_studios_style', 'coloured')
        fanart_mal_ids = bulk_prefs.get('fanart_mal_ids')
        fanart_selections = bulk_prefs.get('fanart_selections')
        fanart_map = bulk_prefs.get('fanart_map')
    else:
        artwork_fanart_enabled = control.getBool('artwork.fanart')
        fanart_select_enabled = control.getBool('context.kanso.fanartselect')
        artwork_clearlogo_enabled = control.getBool('artwork.clearlogo')
        artwork_studios_style = control.getSetting('artwork.studios') or 'coloured'
        fanart_mal_ids = None
        fanart_selections = None
        fanart_map = None

    art = dict(art or {})
    if not art.get('fanart') or not artwork_fanart_enabled:
        art['fanart'] = control.KANSO_FANART
    else:
        if isinstance(art['fanart'], list):
            valid_fanarts = [f.strip() for f in art['fanart'] if isinstance(f, str) and f.strip()]
            if not valid_fanarts:
                art['fanart'] = control.KANSO_FANART
            elif fanart_select_enabled:
                if (info or {}).get('UniqueIDs', {}).get('mal_id'):
                    mal_id = str(info["UniqueIDs"]["mal_id"])

                    # Check cache first
                    cache_key = f"fanart_{mal_id}"
                    if cache_key in control._artwork_cache:
                        art['fanart'] = control._artwork_cache[cache_key]
                    else:
                        fanart_select = ''
                        if fanart_map is not None:
                            fanart_select = fanart_map.get(mal_id, '')
                        else:
                            if fanart_mal_ids is not None:
                                mal_ids = fanart_mal_ids
                                fanart_selections_list = fanart_selections or []
                            else:
                                mal_ids = control.getStringList('fanart.mal_ids')
                                fanart_selections_list = control.getStringList('fanart.selections')
                            f_map = dict(zip(mal_ids, fanart_selections_list))
                            fanart_select = f_map.get(mal_id, '')

                        selected = fanart_select if fanart_select else random.choice(valid_fanarts)
                        control._artwork_cache[cache_key] = selected
                        art['fanart'] = selected
                else:
                    art['fanart'] = control.KANSO_FANART
            else:
                # Use cached random selection if available
                cache_key = f"fanart_{url}"
                if cache_key in control._artwork_cache:
                    art['fanart'] = control._artwork_cache[cache_key]
                else:
                    selected = random.choice(valid_fanarts)
                    control._artwork_cache[cache_key] = selected
                    art['fanart'] = selected
        # If fanart is already a string (pre-selected), use it directly

    # Check new artwork.clearlogo setting (inverted logic from old clearlogo_disable)
    if not artwork_clearlogo_enabled or not art.get('clearlogo'):
        art.pop('clearlogo', None)
    # If clearlogo is already a string (pre-selected), use it directly
    # No need for random.choice() since get_meta.py pre-selects it

    # Resolve anime studio logo from context.kanso studio resources
    if artwork_studios_style and artwork_studios_style != 'none' and info:
        studio_val = info.get('studio')
        primary_studio_name = None
        if isinstance(studio_val, list):
            primary_studio_name = next((s.strip() for s in studio_val if s and isinstance(s, str) and s.strip()), None)
        elif isinstance(studio_val, str) and studio_val:
            parts = [s.strip() for s in studio_val.split(' / ') if s.strip()]
            if parts:
                primary_studio_name = parts[0]

        if primary_studio_name:
            studio_art = control.get_studio_logo_path(primary_studio_name, artwork_studios_style)
            if studio_art:
                art['studio'] = studio_art
                art['tvshow.studio'] = studio_art
                liz.setProperty('StudioIcon', studio_art)
                liz.setProperty('StudioLogo', studio_art)
                liz.setProperty('Studio.Icon', studio_art)
                liz.setProperty('Studio.Logo', studio_art)
                liz.setProperty('Studio.1.Icon', studio_art)
                liz.setProperty('Studio.1.Logo', studio_art)
                liz.setProperty('Studio.1.Art', studio_art)
                liz.setProperty('tvshow.studio', studio_art)
                liz.setProperty('Studio', primary_studio_name)

    if isplayable:
        if 'poster' in art and art['poster']:
            art['tvshow.poster'] = art.pop('poster')
        liz.setProperties({'Video': 'true', 'IsPlayable': 'true'})
    clean_art = control.clean_art_dict(art)
    liz.setArt(clean_art)
    # Pin pagination and filter control rows so Kodi sorting never scatters them into content
    if control.item_looks_like_next_page_row({'image': art}) or str(name or '').startswith('Next Page ('):
        liz.setProperty('SpecialSort', 'bottom')
    elif str(url or '').startswith(('multipage_filter', 'multipage_clear_filter', 'browse_year_filter')):
        liz.setProperty('SpecialSort', 'top')
    return (u, liz, isfolder) if bulk_add else control.xbmcplugin.addDirectoryItem(control.HANDLE, u, liz, isfolder)


def bulk_draw_items(video_data):
    control = _ctrl()
    list_items = control.bulk_dir_list(video_data, True)
    return control.xbmcplugin.addDirectoryItems(control.HANDLE, list_items, len(list_items))


def end_directory(handle=None, succeeded=True, cacheToDisc=False):
    control = _ctrl()
    if control._directory_ended:
        return
    try:
        h = control.HANDLE if handle is None else handle
        if h is not None and h >= 0:
            control.xbmcplugin.endOfDirectory(h, succeeded=succeeded, cacheToDisc=cacheToDisc)
    except Exception:
        pass
    control._directory_ended = True


def draw_items(video_data, content_type='', cacheToDisc=True):
    control = _ctrl()
    _xbmc = control.xbmc
    _xbmcgui = control.xbmcgui
    _xbmcplugin = control.xbmcplugin
    _t_draw_start = time.perf_counter()
    if content_type in ('tvshows', 'movies', 'videos') and video_data:
        try:
            from resources.lib.ui import database as _db_mod
            video_data = _db_mod.enrich_kodi_items_from_metadata_db(video_data)
        except Exception:
            pass
    try:
        _item_count = len(video_data) if video_data is not None else 0
    except TypeError:
        _item_count = 0
    control.bulk_draw_items(video_data)
    if content_type:
        _xbmcplugin.setContent(control.HANDLE, content_type)
    if content_type == 'episodes':
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_UNSORTED, "%H. %T", "%R | %P")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_EPISODE, "%H. %T", "%R | %P")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_VIDEO_RATING, "%H. %T", "%R")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_DATE, "%H. %T", "%Y")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_PLAYCOUNT, "%H. %T", "%P")
    elif content_type in ('tvshows', 'movies', 'videos', 'seasons'):
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_UNSORTED, "%L", "%R")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_LABEL_IGNORE_THE, "%L", "%R")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_DATE, "%L", "%Y")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_VIDEO_RATING, "%L", "%R")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_EPISODE, "%L", "%E")
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_PLAYCOUNT, "%L", "%P")
    else:
        _xbmcplugin.addSortMethod(control.HANDLE, _xbmcplugin.SORT_METHOD_UNSORTED, "%L", "%R")
    _xbmcplugin.endOfDirectory(control.HANDLE, cacheToDisc=cacheToDisc)
    control._directory_ended = True
    _t_eod = time.perf_counter()
    _record_draw_phase(
        draw_ms=int(round((_t_eod - _t_draw_start) * 1000)),
        items=_item_count,
        cache_disc=bool(cacheToDisc),
        content=str(content_type or ''),
        increment_draws=True,
    )
    try:
        if not control.is_interactive_video_nav():
            # Never close dialogs, mutate view modes, or stall smart-scroll when invoked via
            # Files.GetDirectory() from Skin Shortcuts, Home widgets, or while a modal dialog is open.
            return
        control.closeBusyDialog()
        if control.getBool('interface.viewtype'):
            _xbmc.sleep(100)  # Delay so the directory is painted before changing view mode
            if control.getBool('interface.viewidswitch'):
                if content_type == '' or content_type == 'addons':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.getInt('interface.addon.view.id'))
                elif content_type == 'tvshows':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.getInt('interface.show.view.id'))
                elif content_type == 'episodes':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.getInt('interface.episode.view.id'))
            else:
                if content_type == '' or content_type == 'addons':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.get_view_type(control.getSetting('interface.addon.view')))
                elif content_type == 'tvshows':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.get_view_type(control.getSetting('interface.show.view')))
                elif content_type == 'episodes':
                    _xbmc.executebuiltin('Container.SetViewMode(%d)' % control.get_view_type(control.getSetting('interface.episode.view')))

        if content_type == "episodes" and control.getBool('general.smart.scroll.enable'):
            if control.getBool('interface.viewtype'):
                _xbmc.sleep(150)  # View mode change can repaint the list; let infolabels settle
            control.wait_loop(50, 4500, f"plugin://{control.ADDON_ID}/animes", f'plugin://{control.ADDON_ID}/watchlist_to_ep',
                              require_item_count=True)
            win_obj = None
            try:
                for _ in range(16):
                    try:
                        window_id = _xbmcgui.getCurrentWindowId()
                        if window_id != 10025:
                            _xbmc.sleep(80)
                            continue
                        if win_obj is None:
                            win_obj = _xbmcgui.Window(10025)
                        active_id = win_obj.getFocusId()
                    except Exception:
                        _xbmc.sleep(80)
                        continue
                    if not active_id:
                        _xbmc.sleep(80)
                        continue
                    try:
                        num_watched = int(_xbmc.getInfoLabel("Container.TotalWatched"))
                        total_ep = int(_xbmc.getInfoLabel('Container.NumItems'))
                        all_items = int(_xbmc.getInfoLabel('Container.NumAllItems'))
                    except ValueError:
                        _xbmc.sleep(80)
                        continue
                    if all_items <= 0:
                        _xbmc.sleep(80)
                        continue
                    offset = 1 if all_items > total_ep else 0
                    target_index = num_watched + offset
                    if not (0 < target_index < all_items):
                        break
                    _xbmc.executebuiltin('Action(firstpage)')
                    _xbmc.sleep(50)
                    _xbmc.executebuiltin(f'Control.SetFocus({active_id}, {target_index})')
                    break
            finally:
                if win_obj is not None:
                    del win_obj
    finally:
        _record_draw_phase(post_ms=int(round((time.perf_counter() - _t_eod) * 1000)))


def _dir_list_item_worker(item, bulk_add, bulk_prefs):
    return _ctrl().xbmc_add_dir(
        item['name'], item['url'], dict(item.get('image') or {}), item['info'], item['cm'],
        bulk_add, item['isfolder'], item['isplayable'], bulk_prefs,
    )


def bulk_dir_list(video_data, bulk_add=True):
    control = _ctrl()
    artwork_fanart_enabled = control.getBool('artwork.fanart')
    fanart_select_enabled = control.getBool('context.kanso.fanartselect')
    bulk_prefs = {
        'artwork_fanart_enabled': artwork_fanart_enabled,
        'fanart_select_enabled': fanart_select_enabled,
        'artwork_clearlogo_enabled': control.getBool('artwork.clearlogo'),
        'artwork_studios_style': control.getSetting('artwork.studios') or 'coloured',
    }
    if artwork_fanart_enabled and fanart_select_enabled:
        f_ids = control.getStringList('fanart.mal_ids')
        f_sels = control.getStringList('fanart.selections')
        bulk_prefs['fanart_mal_ids'] = f_ids
        bulk_prefs['fanart_selections'] = f_sels
        bulk_prefs['fanart_map'] = dict(zip(f_ids, f_sels))
    mapfunc = partial(_dir_list_item_worker, bulk_add=bulk_add, bulk_prefs=bulk_prefs)
    with ThreadPoolExecutor(max_workers=control.max_threads) as executor:
        list_items = list(executor.map(mapfunc, filter(None, video_data)))
    return list_items


# ═══════════════════════════════════════════════════════════════════════════
#  View Types
# ═══════════════════════════════════════════════════════════════════════════

def get_view_type(viewtype):
    viewTypes = {
        'Default': 50,
        'Poster': 51,
        'Icon Wall': 52,
        'Shift': 53,
        'Info Wall': 54,
        'Wide List': 55,
        'Wall': 500,
        'Banner': 501,
        'Fanart': 502,
        'List': 0,
    }
    return viewTypes.get(viewtype, 50)
