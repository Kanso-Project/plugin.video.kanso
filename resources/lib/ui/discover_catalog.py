# -*- coding: utf-8 -*-
"""Shared catalog definitions and helpers for Meta API discovery & Year/Season browsing."""

import datetime

from resources.lib.ui import control, database, utils


# Sort options for By Year & Season and Discover facet views
SORT_OPTIONS = (
    ('popular', 'Most Popular'),
    ('score', 'Top Rated'),
    ('trending', 'Trending'),
    ('favourites', 'Most Favourited'),
)
SORT_LABELS = dict(SORT_OPTIONS)

# Unified format options: (slug, display_label, mal_type, anilist_format)
FORMAT_OPTIONS = (
    ('tv', 'TV Shows', 'tv', 'TV'),
    ('movie', 'Movies', 'movie', 'MOVIE'),
    ('tv_short', 'TV Shorts', 'tv_special', 'TV_SHORT'),
    ('ova', 'OVAs', 'ova', 'OVA'),
    ('ona', 'ONAs', 'ona', 'ONA'),
    ('special', 'Specials', 'special', 'SPECIAL'),
    ('music', 'Music Videos', 'music', 'MUSIC'),
)
FORMAT_LABELS = {row[0]: row[1] for row in FORMAT_OPTIONS}
FORMAT_TO_MAL = {row[0]: row[2] for row in FORMAT_OPTIONS}
FORMAT_TO_ANILIST = {row[0]: row[3] for row in FORMAT_OPTIONS}

# Map category menu suffixes (e.g., '_tv_show', '_movie') to FORMAT_OPTIONS slug
CATEGORY_SUFFIX_TO_FORMAT = {
    'movie': 'movie',
    'tv_show': 'tv',
    'tv_short': 'tv_short',
    'special': 'special',
    'ova': 'ova',
    'ona': 'ona',
    'music': 'music',
}

# Seasonal cours in calendar order
SEASONS_ORDER = (
    ('WINTER', 'Winter', 'Jan–Mar'),
    ('SPRING', 'Spring', 'Apr–Jun'),
    ('SUMMER', 'Summer', 'Jul–Sep'),
    ('FALL', 'Fall', 'Oct–Dec'),
)

# 5 Official Anime Demographics: (slug, label, mal_genre_id, anilist_tag, description)
DEMOGRAPHICS = (
    ('shounen', 'Shounen', '27', 'Shounen', 'Action-driven, coming-of-age and adventure anime aimed at young male audiences'),
    ('seinen', 'Seinen', '42', 'Seinen', 'Mature themes, complex storytelling, and psychological depth for adult audiences'),
    ('shoujo', 'Shoujo', '25', 'Shoujo', 'Emotion-forward romance, drama, and personal growth stories'),
    ('josei', 'Josei', '43', 'Josei', 'Realistic adult relationships, slice-of-life, and character studies'),
    ('kids', 'Kids / Family', '15', 'Kids', 'All-ages family-friendly adventures and classics'),
)
DEMOGRAPHICS_BY_SLUG = {row[0]: row for row in DEMOGRAPHICS}

# Curated high-demand Themes missing from the standard 19 genres:
# (slug, label, mal_theme_id, anilist_tag, description)
CURATED_THEMES = (
    ('isekai', 'Isekai (Another World)', '62', 'Isekai', 'Transported or reincarnated into fantasy or alternate worlds'),
    ('time_travel', 'Time Travel', '78', 'Time Manipulation', 'Time loops, temporal paradoxes, and timeline-altering plots'),
    ('military', 'Military & Warfare', '38', 'Military', 'Tactical combat, armed conflicts, and military drama'),
    ('historical', 'Historical', '13', 'Historical', 'Period dramas set across historical eras'),
    ('detective', 'Detective & Crime', '39', 'Detective', 'Investigations, whodunits, and criminal masterminds'),
    ('school', 'School Life', '23', 'School', 'Academy rivalries, clubs, and high-school drama'),
    ('gore', 'Dark & Gore', '58', 'Gore', 'Gritty, visceral, and uncompromising dark storytelling'),
    ('space', 'Space & Sci-Fi Opera', '29', 'Space', 'Interstellar voyages, space colonies, and galactic conflicts'),
    ('martial_arts', 'Martial Arts', '17', 'Martial Arts', 'Hand-to-hand combat, tournaments, and dojo mastery'),
    ('mythology', 'Mythology & Folklore', '6', 'Mythology', 'Gods, yokai, spirits, and mythic legends'),
    ('survival', 'Survival & Battle Royale', '76', 'Survival', 'High-stakes survival games and desperate endurance'),
    ('video_game', 'Video Game Worlds', '79', 'Video Games', 'MMORPG realms, virtual reality, and esports'),
    ('cgdct', 'Cute Girls Doing Cute Things', '52', 'Cute Girls Doing Cute Things', 'Cozy, lighthearted hobby and friendship comedies'),
    ('idol', 'Idol & Performing Arts', '60', 'Idol', 'Stage performances, music groups, and showbiz dreams'),
    ('vampire', 'Vampires', '32', 'Vampire', 'Gothic horror, bloodlines, and immortal antiheroes'),
    ('reincarnation', 'Reincarnation', '72', 'Reincarnation', 'Second chances at life with past-life memories'),
    ('super_power', 'Super Power', '31', 'Super Power', 'Extraordinary abilities, espers, and heroic battles'),
    ('parody', 'Parody & Satire', '20', 'Parody', 'Self-aware comedy spoofing anime tropes and pop culture'),
)
THEMES_BY_SLUG = {row[0]: row for row in CURATED_THEMES}

# Source Materials: (slug, label, mal_source, anilist_source, description)
SOURCES = (
    ('original', 'Original Anime', 'Original', 'ORIGINAL', 'Created directly as anime with no prior manga or novel source'),
    ('manga', 'Manga Adaptations', 'Manga', 'MANGA', 'Adapted from serialized Japanese manga'),
    ('light_novel', 'Light Novel Adaptations', 'Light novel', 'LIGHT_NOVEL', 'Adapted from illustrated Japanese light novels'),
    ('visual_novel', 'Visual Novel Adaptations', 'Visual novel', 'VISUAL_NOVEL', 'Adapted from interactive visual novels'),
    ('video_game', 'Video Game Adaptations', 'Game', 'VIDEO_GAME', 'Adapted from console, PC, or mobile games'),
    ('web_novel', 'Web Novel & Web Manga', 'Web novel', 'WEB_NOVEL', 'Adapted from online web fiction and web comics'),
)
SOURCES_BY_SLUG = {row[0]: row for row in SOURCES}

# Country / Origin: (code, label, description)
ORIGINS = (
    ('JP', 'Japanese Anime (JP)', 'Classic and modern productions from Japanese animation studios'),
    ('CN', 'Chinese Donghua (CN)', 'Chinese animated series and films (Donghua)'),
    ('KR', 'Korean Aeni (KR)', 'South Korean animated productions and webtoon adaptations'),
)
ORIGINS_BY_CODE = {row[0]: row for row in ORIGINS}

# Broadcast Weekdays
WEEKDAYS = (
    ('monday', 'Monday'),
    ('tuesday', 'Tuesday'),
    ('wednesday', 'Wednesday'),
    ('thursday', 'Thursday'),
    ('friday', 'Friday'),
    ('saturday', 'Saturday'),
    ('sunday', 'Sunday'),
)
WEEKDAYS_BY_SLUG = dict(WEEKDAYS)

# Curated & Live Pulse Collection Specs (slug -> title_string_id, icon, description)
COLLECTION_SPECS = {
    'airing_top': (30782, 'airing_anime.png', 'Highest-rated anime currently airing this season'),
    'upcoming': (30783, 'airing_anime.png', 'Most anticipated unreleased and upcoming anime'),
    'growing': (30784, 'trending.png', 'Anime gaining the most new viewers over the last 7 days'),
    'rising': (30785, 'trending.png', 'Shows with the biggest rating surges over the past 30 days'),
    'completed_classics': (30811, 'top_100_anime.png', 'Finished series rated 8.0+ ready to binge from start to finish'),
    'hidden_gems': (30812, 'favourites.png', 'Critically acclaimed 7.8+ shows outside the mainstream spotlight'),
    'short_binge': (30813, 'voted.png', 'Complete 1-cour anime (4–13 episodes) rated 7.5+ for a weekend binge'),
    'award_winning': (30814, 'top_100_anime.png', 'Critically awarded and festival-honored anime titles'),
    'english_dub': (30815, 'popular.png', 'Popular anime catalog verified with English voice dubs'),
}


def resolve_api_format(fmt_slug, is_anilist=False):
    """Map normalized format slug (e.g. 'tv', 'movie') to MAL/Tenrai or AniList enum."""
    slug = str(fmt_slug or '').strip().lower()
    if not slug:
        return None
    if slug in CATEGORY_SUFFIX_TO_FORMAT:
        slug = CATEGORY_SUFFIX_TO_FORMAT[slug]
    return FORMAT_TO_ANILIST.get(slug) if is_anilist else FORMAT_TO_MAL.get(slug)


def scale_tenrai_episode_score(raw_score):
    """Convert Tenrai/MAL episode score (0-5 scale) to Kodi's 0-10 rating scale."""
    if raw_score is None:
        return None
    try:
        val = float(raw_score)
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    if val <= 5.0:
        return round(val * 2.0, 2)
    return round(min(val, 10.0), 2)


def normalize_mal_sort(sort_key):
    """Return (order_by, sort_dir) for Tenrai /anime."""
    key = str(sort_key or 'popular').strip().lower()
    if key == 'score':
        return ('score', 'desc')
    if key == 'trending':
        return ('members_gained_7d', 'desc')
    if key == 'favourites':
        return ('favorites', 'desc')
    return ('members', 'desc')


def normalize_anilist_sort(sort_key):
    """Return [MediaSort] list for AniList GraphQL."""
    key = str(sort_key or 'popular').strip().lower()
    if key == 'score':
        return ['SCORE_DESC', 'POPULARITY_DESC']
    if key == 'trending':
        return ['TRENDING_DESC', 'POPULARITY_DESC']
    if key == 'favourites':
        return ['FAVOURITES_DESC', 'SCORE_DESC']
    return ['POPULARITY_DESC', 'SCORE_DESC']


def group_years_into_decades(years_list):
    """Split sorted descending year dicts into (recent_years, decade_buckets).

    Each input entry is {'year': int, 'seasons': [...], 'count': int|None}.
    Returns:
        recent_years: up to 6 most recent years
        decades: list of (decade_slug, label, year_entries)
    """
    sorted_years = sorted(
        [y for y in (years_list or []) if isinstance(y, dict) and y.get('year')],
        key=lambda r: int(r['year']),
        reverse=True,
    )
    recent = sorted_years[:6]
    decade_map = {}
    classic = []
    for entry in sorted_years:
        yr = int(entry['year'])
        if yr < 1980:
            classic.append(entry)
        else:
            dec = (yr // 10) * 10
            decade_map.setdefault(dec, []).append(entry)
    decades = []
    for dec in sorted(decade_map.keys(), reverse=True):
        decades.append((f"{dec}s", f"{dec}s ({len(decade_map[dec])} yrs)", decade_map[dec]))
    if classic:
        decades.append(('classic', f"{control.lang(30954)} ({len(classic)} yrs)", classic))
    return recent, decades


def build_top_episode_items(res, page):
    """Convert Tenrai /top/episodes payload into playable Kodi episode ListItem dicts."""
    if not isinstance(res, dict) or not res.get('data'):
        return []
    raw_eps = [ep for ep in (res.get('data') or []) if isinstance(ep, dict)]
    uid_batch = database.get_unique_ids_batch(
        [(ep.get('entry') or {}).get('mal_id') for ep in raw_eps if (ep.get('entry') or {}).get('mal_id')]
    )
    items = []
    for ep in raw_eps:
        entry = ep.get('entry') or {}
        show_mal_id = entry.get('mal_id')
        ep_num = ep.get('mal_id')
        if not show_mal_id or not ep_num:
            continue
        show_title = entry.get('title') or f"Anime #{show_mal_id}"
        ep_title = ep.get('title') or f"Episode {ep_num}"
        label = f"{show_title} — Ep {ep_num}: {ep_title}"
        entry_imgs = (entry.get('images') or {}).get('jpg') or {}
        ep_imgs = (ep.get('images') or {}).get('jpg') or {}
        poster = entry_imgs.get('large_image_url') or entry_imgs.get('image_url') or ''
        thumb = ep_imgs.get('image_url') or poster
        score_10 = scale_tenrai_episode_score(ep.get('score'))
        votes = int(ep.get('votes') or 0)
        mid_int = int(show_mal_id) if str(show_mal_id).isdigit() else None
        extra_uids = uid_batch.get(mid_int) if mid_int else None
        if extra_uids is None:
            extra_uids = database.get_unique_ids(show_mal_id, 'mal_id')
        info = {
            'UniqueIDs': {
                'mal_id': str(show_mal_id),
                **(extra_uids or {}),
            },
            'title': label,
            'tvshowtitle': show_title,
            'episode': int(ep_num),
            'season': 1,
            'mediatype': 'episode',
            'plot': ep.get('synopsis') or 'No plot available',
        }
        if score_10 is not None:
            info['rating'] = {'score': score_10, 'votes': votes}
        if ep.get('aired'):
            info['aired'] = str(ep['aired'])[:10]
        dur = ep.get('duration')
        if isinstance(dur, (int, float)) and dur > 0:
            info['duration'] = int(dur)
        cm = [
            ('Browse All Episodes', f'ActivateWindow(Videos,plugin://{control.ADDON_ID}/animes/{show_mal_id}/)'),
            (control.lang(30953), f'RunPlugin(plugin://{control.ADDON_ID}/anime_themes/{show_mal_id})'),
        ]
        items.append(
            utils.allocate_item(
                label,
                f"play/{show_mal_id}/{ep_num}",
                False,
                True,
                cm,
                thumb,
                info,
                fanart=poster or thumb,
                poster=poster or thumb,
            )
        )
    return items


def build_recently_aired_items(schedules, include_adult=False):
    """Convert AniList airingSchedules nodes into playable Kodi episode ListItem dicts."""
    if not isinstance(schedules, list):
        return []
    title_pref = control.getInt('titlelanguage')  # 0=romaji, 1=english
    uid_batch = database.get_unique_ids_batch(
        [((n.get('media') or {}).get('idMal')) for n in schedules if isinstance(n, dict) and (n.get('media') or {}).get('idMal')]
    )
    items = []
    seen = set()
    for node in schedules:
        if not isinstance(node, dict):
            continue
        media = node.get('media') or {}
        if media.get('isAdult') and not include_adult:
            continue
        mal_id = media.get('idMal')
        ep_num = node.get('episode')
        if not mal_id or not ep_num:
            continue
        dedup_key = (int(mal_id), int(ep_num))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        titles = media.get('title') or {}
        show_title = (
            (titles.get('english') or titles.get('romaji'))
            if title_pref == 1
            else (titles.get('romaji') or titles.get('english'))
        ) or f"Anime #{mal_id}"
        airing_at = node.get('airingAt')
        aired_str = ''
        time_tag = ''
        if airing_at:
            try:
                dt = datetime.datetime.fromtimestamp(int(airing_at), tz=datetime.timezone.utc)
                aired_str = dt.strftime('%Y-%m-%d')
                delta_h = int((datetime.datetime.now(tz=datetime.timezone.utc) - dt).total_seconds() // 3600)
                if 0 <= delta_h < 1:
                    time_tag = 'Just aired'
                elif 1 <= delta_h < 24:
                    time_tag = f'{delta_h}h ago'
                elif 24 <= delta_h < 168:
                    time_tag = f'{delta_h // 24}d ago'
                else:
                    time_tag = aired_str
            except Exception:
                pass
        suffix = f" ({time_tag})" if time_tag else ""
        label = f"{show_title} — Episode {ep_num}{suffix}"
        cover = (media.get('coverImage') or {}).get('extraLarge') or ''
        fanart = media.get('bannerImage') or cover
        mid_int = int(mal_id) if str(mal_id).isdigit() else None
        extra_uids = uid_batch.get(mid_int) if mid_int else None
        if extra_uids is None:
            extra_uids = database.get_unique_ids(mal_id, 'mal_id')
        info = {
            'UniqueIDs': {
                'mal_id': str(mal_id),
                'anilist_id': str(media.get('id') or ''),
                **(extra_uids or {}),
            },
            'title': label,
            'tvshowtitle': show_title,
            'episode': int(ep_num),
            'season': 1,
            'mediatype': 'episode',
            'plot': f"Recently aired Episode {ep_num} of {show_title}" + (f" ({aired_str})" if aired_str else ""),
        }
        if aired_str:
            info['aired'] = aired_str
        avg_score = media.get('averageScore')
        if avg_score:
            info['rating'] = {'score': round(float(avg_score) / 10.0, 2)}
        dur = media.get('duration')
        if isinstance(dur, (int, float)) and dur > 0:
            info['duration'] = int(dur) * 60
        cm = [
            ('Browse All Episodes', f'ActivateWindow(Videos,plugin://{control.ADDON_ID}/animes/{mal_id}/)'),
            (control.lang(30953), f'RunPlugin(plugin://{control.ADDON_ID}/anime_themes/{mal_id})'),
        ]
        items.append(
            utils.allocate_item(
                label,
                f"play/{mal_id}/{ep_num}",
                False,
                True,
                cm,
                cover,
                info,
                fanart=fanart,
                poster=cover,
            )
        )
    return items
