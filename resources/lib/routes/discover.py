# -*- coding: utf-8 -*-
"""Meta API Discovery Hub, Live + Offline By Year & Season, and OP/ED Themes routes."""

import datetime
import os
import urllib.parse

from resources.lib import MetaBrowser
from resources.lib.ui import control, database, discover_catalog, listitem_builder, utils
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui.router import Route, multi_route


_MAL_KANSO_APIS = frozenset(('mal', 'kanso', 'otaku'))

_BROWSE_YEAR_SEASON_ROUTES = (
    'browse_year_season',
    'browse_year_season_movie',
    'browse_year_season_tv_show',
    'browse_year_season_tv_short',
    'browse_year_season_special',
    'browse_year_season_ova',
    'browse_year_season_ona',
    'browse_year_season_music',
)

_SUFFIX_TO_FMT = {
    'browse_year_season_movie': 'movie',
    'browse_year_season_tv_show': 'tv',
    'browse_year_season_tv_short': 'tv_short',
    'browse_year_season_special': 'special',
    'browse_year_season_ova': 'ova',
    'browse_year_season_ona': 'ona',
    'browse_year_season_music': 'music',
}


def _is_anilist_api():
    return control.getStr('browser.api') not in _MAL_KANSO_APIS


def _menu_view_type():
    return 'addons' if control.getBool('interface.content_type') else ''


def _parse_page(params):
    try:
        return max(1, int((params or {}).get('page', 1) or 1))
    except (ValueError, TypeError):
        return 1


def _parse_format(params):
    fmt = str((params or {}).get('format', '') or '').strip().lower()
    if fmt in discover_catalog.CATEGORY_SUFFIX_TO_FORMAT:
        fmt = discover_catalog.CATEGORY_SUFFIX_TO_FORMAT[fmt]
    return fmt if fmt in discover_catalog.FORMAT_LABELS else ''


def _parse_sort(params, default='popular'):
    val = str((params or {}).get('sort', '') or '').strip().lower()
    return val if val in discover_catalog.SORT_LABELS else default


def _build_qs(**kwargs):
    clean = {k: str(v) for k, v in kwargs.items() if v}
    return f"?{urllib.parse.urlencode(clean)}" if clean else ""


def _fetch_offline_year_counts(_mtime_key=0):
    counts = {}
    for row in database.get_mapping_years(limit=120) or []:
        yr = int(row['year'])
        counts[yr] = int(row.get('count') or 0)
    return counts


def _resolve_years_catalog():
    """Merge live Meta API season catalog with mtime-cached offline mappings.db year counts."""
    offline_counts = {}
    try:
        db_sig = None
        if getattr(control, 'mappingDB', None) and os.path.exists(control.mappingDB):
            st = os.stat(control.mappingDB)
            db_sig = f"{int(st.st_mtime_ns)}:{st.st_size}"
        if db_sig:
            cached_counts = database.get(_fetch_offline_year_counts, 12, db_sig)
            if isinstance(cached_counts, dict):
                offline_counts = cached_counts
        else:
            offline_counts = _fetch_offline_year_counts()
    except Exception:
        try:
            offline_counts = _fetch_offline_year_counts()
        except Exception:
            pass

    live_catalog = []
    try:
        live_catalog = MetaBrowser.BROWSER.get_seasons_catalog() or []
    except Exception as e:
        control.log(f"discover: live seasons catalog unavailable, using offline fallback: {e}", 'warning')

    merged = {}
    for entry in live_catalog:
        yr = int(entry['year'])
        merged[yr] = {
            'year': yr,
            'seasons': list(entry.get('seasons') or ['winter', 'spring', 'summer', 'fall']),
            'count': offline_counts.get(yr),
        }
    for yr, cnt in offline_counts.items():
        if yr not in merged:
            merged[yr] = {
                'year': yr,
                'seasons': ['winter', 'spring', 'summer', 'fall'],
                'count': cnt,
            }
    return sorted(merged.values(), key=lambda r: r['year'], reverse=True)


def _format_year_item(entry, media_fmt=''):
    yr = int(entry['year'])
    cnt = entry.get('count')
    fmt_tag = f" • {discover_catalog.FORMAT_LABELS[media_fmt]}" if media_fmt else ""
    label = f"{yr} ({cnt})" if cnt else f"{yr}"
    if media_fmt:
        label = f"{label}{fmt_tag}"
    qs = _build_qs(format=media_fmt)
    plot = f"Browse {discover_catalog.FORMAT_LABELS[media_fmt] if media_fmt else 'anime'} from {yr} by season"
    return utils.allocate_item(
        label,
        f"browse_year/{yr}{qs}",
        True,
        False,
        [],
        'airing_anime_calendar.png',
        {'plot': plot},
    )


# ═══════════════════════════════════════════════════════════════════════════
#  By Year & Season (Main Menu + All Format Category Menus)
# ═══════════════════════════════════════════════════════════════════════════

@multi_route(*_BROWSE_YEAR_SEASON_ROUTES)
def BROWSE_YEAR_MENU(payload, params):
    """Display recent release years + decade folders backed by Live Meta API & offline mappings.db."""
    from resources.lib import Main
    clean_url = (Main.plugin_url or '').split('?')[0].rstrip('/')
    media_fmt = _SUFFIX_TO_FMT.get(clean_url, '') or _parse_format(params)
    qs = _build_qs(format=media_fmt)

    years = _resolve_years_catalog()
    recent, decades = discover_catalog.group_years_into_decades(years)

    items = [_format_year_item(entry, media_fmt=media_fmt) for entry in recent]
    for dec_slug, dec_label, dec_years in decades:
        fmt_tag = f" • {discover_catalog.FORMAT_LABELS[media_fmt]}" if media_fmt else ""
        items.append(
            utils.allocate_item(
                f"{dec_label}{fmt_tag}",
                f"browse_decade/{dec_slug}{qs}",
                True,
                False,
                [],
                'genres_&_tags.png',
                {'plot': f"Browse {len(dec_years)} release years in the {dec_label}"},
            )
        )
    control.draw_items(items, _menu_view_type())


@Route('browse_decade/*')
def BROWSE_DECADE(payload, params):
    """List individual years within a selected decade bucket (e.g. 2010s, classic)."""
    dec_slug = str(payload or '').strip('/').lower()
    media_fmt = _parse_format(params)
    years = _resolve_years_catalog()
    _, decades = discover_catalog.group_years_into_decades(years)
    target_years = []
    for slug, _label, entries in decades:
        if slug == dec_slug:
            target_years = entries
            break
    items = [_format_year_item(entry, media_fmt=media_fmt) for entry in target_years]
    control.draw_items(items, _menu_view_type())


@Route('browse_year/*')
def BROWSE_YEAR_SEASON(payload, params):
    """Browse anime by release year, seasonal cour, sort order, and optional media format."""
    parts = [p for p in str(payload or '').strip('/').split('/') if p]
    if not parts or not parts[0].isdigit():
        control.draw_items([], 'tvshows')
        return

    year_int = int(parts[0])
    season_tok = parts[1].strip().upper() if len(parts) > 1 else ''
    media_fmt = _parse_format(params)
    sort_key = _parse_sort(params, default='popular')
    qs = _build_qs(format=media_fmt, sort=sort_key if sort_key != 'popular' else '')

    if not season_tok:
        summary = database.get_mapping_season_counts(year_int, media_format=media_fmt)
        total = summary.get('total', 0)
        all_total = summary.get('all_total', total)
        offline_season_map = dict(summary.get('seasons') or [])
        fmt_tag = f" {discover_catalog.FORMAT_LABELS[media_fmt]}" if media_fmt else ""
        sort_label = discover_catalog.SORT_LABELS[sort_key]

        menu_items = [
            utils.allocate_item(
                f"[COLOR skyblue][Sort: {sort_label}][/COLOR]",
                f"browse_year_sort/{year_int}{qs}",
                False,
                False,
                [],
                'sort_select.png',
                {'plot': f"Change sort order for {year_int} (Currently: {sort_label})"},
            ),
            utils.allocate_item(
                f"All {year_int}{fmt_tag} Releases" + (f" ({total})" if total else ""),
                f"browse_year/{year_int}/ALL{qs}",
                True,
                False,
                [],
                'trending.png',
                {'plot': f"All{fmt_tag} anime from {year_int} sorted by {sort_label}"},
            ),
        ]
        for seas_code, seas_name, months in discover_catalog.SEASONS_ORDER:
            cnt = offline_season_map.get(seas_code, 0)
            cnt_tag = f" ({cnt})" if cnt else ""
            menu_items.append(
                utils.allocate_item(
                    f"{seas_name} {year_int}{fmt_tag} ({months}){cnt_tag}",
                    f"browse_year/{year_int}/{seas_code}{qs}",
                    True,
                    False,
                    [],
                    'airing_anime.png',
                    {'plot': f"{seas_name} {year_int}{fmt_tag} releases ({months}) sorted by {sort_label}"},
                )
            )
        if media_fmt:
            clear_qs = _build_qs(sort=sort_key if sort_key != 'popular' else '')
            menu_items.append(
                utils.allocate_item(
                    "[Show All Formats" + (f" ({all_total})" if all_total else "") + "]",
                    f"browse_year/{year_int}{clear_qs}",
                    True,
                    False,
                    [],
                    'genres_&_tags.png',
                    {'plot': f"Clear {discover_catalog.FORMAT_LABELS[media_fmt]} filter for {year_int}"},
                )
            )
        offline_formats = summary.get('formats') or []
        if offline_formats:
            for fk, flabel, fcnt in offline_formats:
                if fk == media_fmt:
                    continue
                f_qs = _build_qs(format=fk, sort=sort_key if sort_key != 'popular' else '')
                menu_items.append(
                    utils.allocate_item(
                        f"[Format: {flabel} ({fcnt})]",
                        f"browse_year/{year_int}{f_qs}",
                        True,
                        False,
                        [],
                        'genres_&_tags.png',
                        {'plot': f"Filter {year_int} catalog to {flabel} only ({fcnt} offline entries)"},
                    )
                )
        else:
            menu_items.append(
                utils.allocate_item(
                    "[COLOR skyblue][Filter Format: All / TV / Movie / OVA / ONA...][/COLOR]",
                    f"browse_year_filter/{year_int}{qs}",
                    False,
                    False,
                    [],
                    'genres_&_tags.png',
                    {'plot': f"Filter {year_int} releases by format"},
                )
            )
        control.draw_items(menu_items, _menu_view_type())
        return

    page = _parse_page(params)
    api_fmt = discover_catalog.resolve_api_format(media_fmt, is_anilist=_is_anilist_api()) if media_fmt else None
    base_url = f"browse_year/{year_int}/{season_tok}{qs}"

    # Primary: Live Meta API (Tenrai / AniList)
    live_items = []
    try:
        live_items = MetaBrowser.BROWSER.get_year_season_browse(
            year_int,
            season=season_tok,
            page=page,
            format=api_fmt,
            sort=sort_key,
            prefix=base_url,
        ) or []
    except Exception as e:
        control.log(f"browse_year live API failed ({year_int}/{season_tok}): {e}", 'warning')

    items = []
    sort_label = discover_catalog.SORT_LABELS[sort_key]

    if live_items:
        control.log(
            f"browse_year {year_int}/{season_tok}: source=live api={control.getStr('browser.api')} "
            f"sort={sort_key} fmt={media_fmt!r} page={page} items={len(live_items)}",
            'info',
        )
        if page == 1:
            items.append(
                utils.allocate_item(
                    f"[COLOR skyblue][Sort: {sort_label}][/COLOR]",
                    f"browse_year_sort/{year_int}/{season_tok}{qs}",
                    False,
                    False,
                    [],
                    'sort_select.png',
                    {'plot': f"Change sort order for {season_tok.title()} {year_int}"},
                )
            )
            if media_fmt:
                clear_qs = _build_qs(sort=sort_key if sort_key != 'popular' else '')
                items.append(
                    utils.allocate_item(
                        f"[COLOR skyblue][Clear Format: {discover_catalog.FORMAT_LABELS[media_fmt]}][/COLOR]",
                        f"browse_year/{year_int}/{season_tok}{clear_qs}",
                        True,
                        False,
                        [],
                        'genres_&_tags.png',
                        {'plot': f"Show all formats for {season_tok.title()} {year_int}"},
                    )
                )
            else:
                items.append(
                    utils.allocate_item(
                        "[COLOR skyblue][Filter Format: All / TV / Movie / OVA / ONA...][/COLOR]",
                        f"browse_year_filter/{year_int}/{season_tok}{qs}",
                        False,
                        False,
                        [],
                        'genres_&_tags.png',
                        {'plot': f"Filter {season_tok.title()} {year_int} releases by format"},
                    )
                )
        items.extend(live_items)
        control.draw_items(items, 'tvshows')
        return

    # Automatic Offline Fallback: mappings.db
    rows, has_next = database.browse_mappings_by_year_season(
        year_int,
        anime_season='' if season_tok == 'ALL' else season_tok,
        media_format=media_fmt,
        page=page,
        per_page=40,
    )
    if page == 1:
        if media_fmt:
            clear_qs = _build_qs(sort=sort_key if sort_key != 'popular' else '')
            items.append(
                utils.allocate_item(
                    f"[COLOR skyblue][Clear Format: {discover_catalog.FORMAT_LABELS[media_fmt]}][/COLOR]",
                    f"browse_year/{year_int}/{season_tok}{clear_qs}",
                    True,
                    False,
                    [],
                    'genres_&_tags.png',
                    {'plot': f"Show all formats for {season_tok.title()} {year_int}"},
                )
            )
        elif rows:
            items.append(
                utils.allocate_item(
                    "[COLOR skyblue][Filter Format: All / TV / Movie / OVA / ONA...][/COLOR]",
                    f"browse_year_filter/{year_int}/{season_tok}{qs}",
                    False,
                    False,
                    [],
                    'genres_&_tags.png',
                    {'plot': f"Filter {season_tok.title()} {year_int} releases by format"},
                )
            )
    items.extend(utils.allocate_offline_mapping_items(rows))
    items.extend(BrowserBase.handle_paging(has_next, base_url, page))
    control.log(
        f"browse_year {year_int}/{season_tok}: source=offline api={control.getStr('browser.api')} "
        f"sort={sort_key} fmt={media_fmt!r} page={page} items={len(rows)}",
        'info',
    )
    control.draw_items(items, 'tvshows')


@Route('browse_year_filter/*')
def BROWSE_YEAR_FILTER(payload, params):
    """Open format picker dialog for Year/Season browsing and refresh container."""
    parts = [p for p in str(payload or '').strip('/').split('/') if p]
    if not parts or not parts[0].isdigit():
        return
    year_int = int(parts[0])
    season_tok = parts[1].strip().upper() if len(parts) > 1 else ''
    sort_key = _parse_sort(params, default='popular')
    options = ['All Formats'] + [row[1] for row in discover_catalog.FORMAT_OPTIONS]
    title_scope = f"{season_tok.title()} {year_int}" if season_tok else str(year_int)
    choice = control.select_dialog(f"{control.ADDON_NAME}: Filter {title_scope}", options)
    if choice < 0:
        return
    target = f"browse_year/{year_int}/{season_tok}" if season_tok else f"browse_year/{year_int}"
    fmt_slug = discover_catalog.FORMAT_OPTIONS[choice - 1][0] if choice > 0 else ''
    qs = _build_qs(format=fmt_slug, sort=sort_key if sort_key != 'popular' else '')
    control.execute(f"Container.Update({control.addon_url(target + qs)})")


@Route('browse_year_sort/*')
def BROWSE_YEAR_SORT(payload, params):
    """Open sort order picker dialog for Year/Season browsing and refresh container."""
    parts = [p for p in str(payload or '').strip('/').split('/') if p]
    if not parts or not parts[0].isdigit():
        return
    year_int = int(parts[0])
    season_tok = parts[1].strip().upper() if len(parts) > 1 else ''
    media_fmt = _parse_format(params)
    options = [label for _k, label in discover_catalog.SORT_OPTIONS]
    title_scope = f"{season_tok.title()} {year_int}" if season_tok else str(year_int)
    choice = control.select_dialog(f"{control.ADDON_NAME}: Sort {title_scope}", options)
    if choice < 0 or choice >= len(discover_catalog.SORT_OPTIONS):
        return
    sort_key = discover_catalog.SORT_OPTIONS[choice][0]
    target = f"browse_year/{year_int}/{season_tok}" if season_tok else f"browse_year/{year_int}"
    qs = _build_qs(format=media_fmt, sort=sort_key if sort_key != 'popular' else '')
    control.execute(f"Container.Update({control.addon_url(target + qs)})")


# ═══════════════════════════════════════════════════════════════════════════
#  Discover Hub (Option A: 3 Clean Sub-Groups)
# ═══════════════════════════════════════════════════════════════════════════

@Route('discover')
def DISCOVER_HUB(payload, params):
    """Top-level Discover hub organized into 3 clean sub-groups."""
    entries = (
        (control.lang(30779), 'discover_pulse', 'airing_anime.png', 'Top airing, upcoming, fastest growing, rising scores, recently aired episodes, and weekly schedule'),
        (control.lang(30780), 'discover_curated', 'top_100_anime.png', 'Completed classics, hidden gems, 1-cour binges, award winners, English dubs, top episodes, and random picks'),
        (control.lang(30781), 'discover_facets', 'genres_&_tags.png', 'Explore by Animation Studio, Demographic, Theme/Sub-Genre, Source Material, or Country/Origin'),
    )
    items = [
        utils.allocate_item(label, path, True, False, [], icon, {'plot': desc})
        for label, path, icon, desc in entries
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_pulse')
def DISCOVER_PULSE(payload, params):
    """Live Pulse & Airing sub-group."""
    entries = (
        (control.lang(30782), 'discover_collection/airing_top', 'airing_anime.png', discover_catalog.COLLECTION_SPECS['airing_top'][2]),
        (control.lang(30783), 'discover_collection/upcoming', 'airing_anime.png', discover_catalog.COLLECTION_SPECS['upcoming'][2]),
        (control.lang(30784), 'discover_collection/growing', 'trending.png', discover_catalog.COLLECTION_SPECS['growing'][2]),
        (control.lang(30785), 'discover_collection/rising', 'trending.png', discover_catalog.COLLECTION_SPECS['rising'][2]),
        (control.lang(30786), 'discover_recent_episodes', 'airing_anime_calendar.png', 'Episodes that just finished airing across currently broadcasting shows'),
        (control.lang(30787), 'discover_schedule', 'airing_anime_calendar.png', 'Browse currently airing shows grouped by broadcast day (Monday through Sunday)'),
    )
    items = [
        utils.allocate_item(label, path, True, False, [], icon, {'plot': desc})
        for label, path, icon, desc in entries
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_curated')
def DISCOVER_CURATED(payload, params):
    """Curated Collections & Mood Lists sub-group."""
    entries = (
        (control.lang(30811), 'discover_collection/completed_classics', 'top_100_anime.png', True, discover_catalog.COLLECTION_SPECS['completed_classics'][2]),
        (control.lang(30812), 'discover_collection/hidden_gems', 'favourites.png', True, discover_catalog.COLLECTION_SPECS['hidden_gems'][2]),
        (control.lang(30813), 'discover_collection/short_binge', 'voted.png', True, discover_catalog.COLLECTION_SPECS['short_binge'][2]),
        (control.lang(30814), 'discover_collection/award_winning', 'top_100_anime.png', True, discover_catalog.COLLECTION_SPECS['award_winning'][2]),
        (control.lang(30815), 'discover_collection/english_dub', 'popular.png', True, discover_catalog.COLLECTION_SPECS['english_dub'][2]),
        (control.lang(30816), 'discover_top_episodes', 'voted.png', True, 'Highest-rated individual anime episodes of all time — click to play'),
        (control.lang(30817), 'discover_community_recs', 'favourites.png', True, 'Recent anime recommended by the community'),
        (control.lang(30818), 'discover_random', 'trending.png', False, 'Pick a random anime and jump straight into its episode list'),
    )
    items = [
        utils.allocate_item(label, path, is_folder, False, [], icon, {'plot': desc})
        for label, path, icon, is_folder, desc in entries
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_facets')
def DISCOVER_FACETS(payload, params):
    """Browse By Craft, Audience & Origin sub-group."""
    entries = (
        (control.lang(30819), 'discover_studios', 'popular.png', 'Explore filmographies of top anime studios with studio logos'),
        (control.lang(30820), 'discover_demographics', 'genres_&_tags.png', 'Browse by Shounen, Seinen, Shoujo, Josei, or Kids'),
        (control.lang(30948), 'discover_themes', 'genres_&_tags.png', 'Explore Isekai, Time Travel, Military, Detective, School, and 50+ themes'),
        (control.lang(30949), 'discover_sources', 'genres_&_tags.png', 'Browse Original Anime, Manga, Light Novel, Visual Novel, and Video Game adaptations'),
        (control.lang(30950), 'discover_origins', 'genres_&_tags.png', 'Browse Japanese Anime (JP), Chinese Donghua (CN), and Korean Aeni (KR)'),
    )
    items = [
        utils.allocate_item(label, path, True, False, [], icon, {'plot': desc})
        for label, path, icon, desc in entries
    ]
    control.draw_items(items, _menu_view_type())


# ── Discover Leaf Views ────────────────────────────────────────────────────

@Route('discover_collection/*')
def DISCOVER_COLLECTION(payload, params):
    slug = str(payload or '').strip('/').lower()
    page = _parse_page(params)
    media_fmt = _parse_format(params)
    api_fmt = discover_catalog.resolve_api_format(media_fmt, is_anilist=_is_anilist_api()) if media_fmt else None
    prefix = f"discover_collection/{slug}{_build_qs(format=media_fmt)}"
    items = MetaBrowser.BROWSER.get_discover_collection(slug, page=page, format=api_fmt, prefix=prefix) or []
    control.draw_items(items, 'tvshows')


@Route('discover_recent_episodes')
def DISCOVER_RECENT_EPISODES(payload, params):
    page = _parse_page(params)
    items = MetaBrowser.BROWSER.get_recently_aired_episodes(page=page, prefix='discover_recent_episodes') or []
    control.draw_items(items, 'episodes')


@Route('discover_top_episodes')
def DISCOVER_TOP_EPISODES(payload, params):
    page = _parse_page(params)
    items = MetaBrowser.BROWSER.get_top_episodes(page=page, prefix='discover_top_episodes') or []
    control.draw_items(items, 'episodes')


@Route('discover_schedule')
def DISCOVER_SCHEDULE_MENU(payload, params):
    today_idx = datetime.date.today().weekday()  # 0=Monday .. 6=Sunday
    ordered = list(discover_catalog.WEEKDAYS[today_idx:]) + list(discover_catalog.WEEKDAYS[:today_idx])
    items = []
    for idx, (slug, label) in enumerate(ordered):
        display = f"{label} (Today)" if idx == 0 else label
        items.append(
            utils.allocate_item(
                display,
                f"discover_schedule/{slug}",
                True,
                False,
                [],
                'airing_anime_calendar.png',
                {'plot': f"Anime scheduled to broadcast on {label}"},
            )
        )
    control.draw_items(items, _menu_view_type())


@Route('discover_schedule/*')
def DISCOVER_SCHEDULE_DAY(payload, params):
    day = str(payload or '').strip('/').lower()
    if day not in discover_catalog.WEEKDAYS_BY_SLUG:
        day = 'monday'
    page = _parse_page(params)
    items = MetaBrowser.BROWSER.get_weekly_schedule(day, page=page, prefix=f"discover_schedule/{day}") or []
    control.draw_items(items, 'tvshows')


@Route('discover_community_recs')
def DISCOVER_COMMUNITY_RECS(payload, params):
    page = _parse_page(params)
    items = MetaBrowser.BROWSER.get_community_recommendations(page=page, prefix='discover_community_recs') or []
    control.draw_items(items, 'tvshows')


@Route('discover_random')
def DISCOVER_RANDOM(payload, params):
    pick = MetaBrowser.BROWSER.get_random_anime()
    if not pick or not pick.get('mal_id'):
        control.notify(control.ADDON_NAME, 'Unable to fetch a random anime right now')
        return
    mal_id = pick['mal_id']
    title = pick.get('title') or f"Anime #{mal_id}"
    control.notify(control.ADDON_NAME, f"Random Pick: {title}")
    if pick.get('episodes') == 1 and str(pick.get('type') or '').upper() == 'MOVIE':
        control.execute(f"PlayMedia({control.addon_url(f'play_movie/{mal_id}/')})")
    else:
        control.execute(f"ActivateWindow(Videos,{control.addon_url(f'animes/{mal_id}/')},return)")


# ── Facet Views (Studio, Demographic, Theme, Source, Origin) ───────────────

def _prepend_facet_sort_pill(items, page, facet_kind, facet_key, sort_key):
    if page != 1:
        return items
    sort_label = discover_catalog.SORT_LABELS[sort_key]
    pill = utils.allocate_item(
        f"[COLOR skyblue][Sort: {sort_label}][/COLOR]",
        f"discover_facet_sort/{facet_kind}/{urllib.parse.quote(str(facet_key), safe='')}",
        False,
        False,
        [],
        'sort_select.png',
        {'plot': f"Change sort order (Currently: {sort_label})"},
    )
    return [pill] + list(items or [])


@Route('discover_facet_sort/*')
def DISCOVER_FACET_SORT(payload, params):
    parts = str(payload or '').strip('/').split('/', 1)
    if len(parts) < 2:
        return
    facet_kind = parts[0].strip().lower()
    facet_key = parts[1].strip()
    route_map = {
        'studio': 'discover_studio',
        'demographic': 'discover_demographic',
        'theme': 'discover_theme',
        'source': 'discover_source',
        'origin': 'discover_origin',
    }
    target_prefix = route_map.get(facet_kind)
    if not target_prefix:
        return
    options = [label for _k, label in discover_catalog.SORT_OPTIONS]
    choice = control.select_dialog(f"{control.ADDON_NAME}: Sort Order", options)
    if choice < 0 or choice >= len(discover_catalog.SORT_OPTIONS):
        return
    sort_key = discover_catalog.SORT_OPTIONS[choice][0]
    qs = _build_qs(sort=sort_key)
    control.execute(f"Container.Update({control.addon_url(f'{target_prefix}/{facet_key}{qs}')})")


@Route('discover_studios')
def DISCOVER_STUDIOS(payload, params):
    page = _parse_page(params)
    query = str((params or {}).get('q', '') or '').strip()
    studios, has_next = MetaBrowser.BROWSER.get_studios_list(page=page, query=query or None)
    items = []
    if page == 1:
        items.append(
            utils.allocate_item(
                f"[COLOR skyblue][{control.lang(30952)}][/COLOR]",
                'discover_studio_search',
                False,
                False,
                [],
                'search.png',
                {'plot': 'Search for any anime studio by name'},
            )
        )
    for st in studios:
        name = st['name']
        favs = st.get('favorites') or 0
        cnt = st.get('count') or 0
        meta_bits = []
        if cnt:
            meta_bits.append(f"{cnt} titles")
        if favs:
            meta_bits.append(f"{favs:,} favs")
        suffix = f" ({' • '.join(meta_bits)})" if meta_bits else ""
        logo_path = listitem_builder.get_studio_logo_path(name, style='coloured')
        icon = logo_path if (logo_path and os.path.exists(logo_path)) else 'popular.png'
        items.append(
            utils.allocate_item(
                f"{name}{suffix}",
                f"discover_studio/{st['id']}",
                True,
                False,
                [],
                icon,
                {'plot': f"Browse anime produced by {name}"},
            )
        )
    base_url = f"discover_studios{_build_qs(q=query)}"
    items.extend(BrowserBase.handle_paging(has_next, base_url, page))
    control.draw_items(items, _menu_view_type())


@Route('discover_studio_search')
def DISCOVER_STUDIO_SEARCH(payload, params):
    query = control.keyboard(control.lang(30952))
    if not query:
        return
    qs = _build_qs(q=query.strip())
    control.execute(f"Container.Update({control.addon_url('discover_studios' + qs)})")


@Route('discover_studio/*')
def DISCOVER_BY_STUDIO(payload, params):
    studio_id = str(payload or '').strip('/')
    page = _parse_page(params)
    sort_key = _parse_sort(params, default='score')
    prefix = f"discover_studio/{studio_id}{_build_qs(sort=sort_key)}"
    raw = MetaBrowser.BROWSER.get_by_studio(studio_id, page=page, sort=sort_key, prefix=prefix) or []
    control.draw_items(_prepend_facet_sort_pill(raw, page, 'studio', studio_id, sort_key), 'tvshows')


@Route('discover_demographics')
def DISCOVER_DEMOGRAPHICS(payload, params):
    items = [
        utils.allocate_item(
            label,
            f"discover_demographic/{slug}",
            True,
            False,
            [],
            'genres_&_tags.png',
            {'plot': desc},
        )
        for slug, label, _mal_id, _al_tag, desc in discover_catalog.DEMOGRAPHICS
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_demographic/*')
def DISCOVER_BY_DEMOGRAPHIC(payload, params):
    slug = str(payload or '').strip('/').lower()
    page = _parse_page(params)
    sort_key = _parse_sort(params, default='score')
    prefix = f"discover_demographic/{slug}{_build_qs(sort=sort_key)}"
    raw = MetaBrowser.BROWSER.get_discover_by_demographic(slug, page=page, sort=sort_key, prefix=prefix) or []
    control.draw_items(_prepend_facet_sort_pill(raw, page, 'demographic', slug, sort_key), 'tvshows')


@Route('discover_themes')
def DISCOVER_THEMES(payload, params):
    items = [
        utils.allocate_item(
            f"[COLOR skyblue][{control.lang(30951)}][/COLOR]",
            'discover_themes_all',
            True,
            False,
            [],
            'genres_&_tags.png',
            {'plot': 'Explore the complete live directory of themes and tags'},
        )
    ]
    for slug, label, _mal_id, _al_tag, desc in discover_catalog.CURATED_THEMES:
        items.append(
            utils.allocate_item(
                label,
                f"discover_theme/{slug}",
                True,
                False,
                [],
                'genres_&_tags.png',
                {'plot': desc},
            )
        )
    control.draw_items(items, _menu_view_type())


@Route('discover_themes_all')
def DISCOVER_THEMES_ALL(payload, params):
    all_themes = MetaBrowser.BROWSER.get_all_themes() or []
    items = []
    for t in all_themes:
        cnt = t.get('count') or 0
        label = f"{t['name']} ({cnt:,})" if cnt else t['name']
        encoded_key = urllib.parse.quote(str(t['key']), safe='')
        items.append(
            utils.allocate_item(
                label,
                f"discover_theme/{encoded_key}",
                True,
                False,
                [],
                'genres_&_tags.png',
                {'plot': f"Browse anime tagged with {t['name']}"},
            )
        )
    control.draw_items(items, _menu_view_type())


@Route('discover_theme/*')
def DISCOVER_BY_THEME(payload, params):
    raw_key = urllib.parse.unquote(str(payload or '').strip('/'))
    page = _parse_page(params)
    sort_key = _parse_sort(params, default='score')
    encoded_key = urllib.parse.quote(raw_key, safe='')
    prefix = f"discover_theme/{encoded_key}{_build_qs(sort=sort_key)}"
    raw = MetaBrowser.BROWSER.get_discover_by_theme(raw_key, page=page, sort=sort_key, prefix=prefix) or []
    control.draw_items(_prepend_facet_sort_pill(raw, page, 'theme', raw_key, sort_key), 'tvshows')


@Route('discover_sources')
def DISCOVER_SOURCES(payload, params):
    items = [
        utils.allocate_item(
            label,
            f"discover_source/{slug}",
            True,
            False,
            [],
            'genres_&_tags.png',
            {'plot': desc},
        )
        for slug, label, _mal_src, _al_src, desc in discover_catalog.SOURCES
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_source/*')
def DISCOVER_BY_SOURCE(payload, params):
    slug = str(payload or '').strip('/').lower()
    page = _parse_page(params)
    sort_key = _parse_sort(params, default='score')
    prefix = f"discover_source/{slug}{_build_qs(sort=sort_key)}"
    raw = MetaBrowser.BROWSER.get_discover_by_source(slug, page=page, sort=sort_key, prefix=prefix) or []
    control.draw_items(_prepend_facet_sort_pill(raw, page, 'source', slug, sort_key), 'tvshows')


@Route('discover_origins')
def DISCOVER_ORIGINS(payload, params):
    items = [
        utils.allocate_item(
            label,
            f"discover_origin/{code}",
            True,
            False,
            [],
            'genres_&_tags.png',
            {'plot': desc},
        )
        for code, label, desc in discover_catalog.ORIGINS
    ]
    control.draw_items(items, _menu_view_type())


@Route('discover_origin/*')
def DISCOVER_BY_ORIGIN(payload, params):
    code = str(payload or '').strip('/').upper()
    page = _parse_page(params)
    sort_key = _parse_sort(params, default='score')
    prefix = f"discover_origin/{code}{_build_qs(sort=sort_key)}"
    raw = MetaBrowser.BROWSER.get_discover_by_origin(code, page=page, sort=sort_key, prefix=prefix) or []
    control.draw_items(_prepend_facet_sort_pill(raw, page, 'origin', code, sort_key), 'tvshows')


# ═══════════════════════════════════════════════════════════════════════════
#  Show OP / ED Theme Songs Viewer
# ═══════════════════════════════════════════════════════════════════════════

@Route('anime_themes/*')
def ANIME_THEMES(payload, params):
    """Display Opening & Ending theme songs from Tenrai /anime/{mal_id}/themes."""
    mal_id = str(payload or '').strip('/').split('/')[0]
    if not mal_id.isdigit():
        return
    themes = MetaBrowser.BROWSER.get_anime_themes(int(mal_id)) or {}
    openings = themes.get('openings') or []
    endings = themes.get('endings') or []
    if not openings and not endings:
        control.notify(control.ADDON_NAME, 'No Opening/Ending theme data available for this show')
        return
    show = database.get_show(int(mal_id))
    show_title = f"Anime #{mal_id}"
    if isinstance(show, dict) and show.get('kodi_meta'):
        try:
            km = database.loads(show['kodi_meta'])
            show_title = km.get('title_userPreferred') or km.get('name') or show_title
        except Exception:
            pass
    lines = []
    if openings:
        lines.append("[B]Opening Themes (OP)[/B]")
        lines.extend(f"  • {op}" for op in openings)
    if endings:
        if lines:
            lines.append("")
        lines.append("[B]Ending Themes (ED)[/B]")
        lines.extend(f"  • {ed}" for ed in endings)
    control.textviewer_dialog(f"{show_title} — {control.lang(30953)}", "\n".join(lines))
