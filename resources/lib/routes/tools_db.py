# -*- coding: utf-8 -*-
"""Tools routes - Cache, SQLite database maintenance, telemetry & mapping inspection."""

from resources.lib.ui import control, database, domains
from resources.lib.ui.router import Route

__all__ = [
    'DELETE_ANIME_DATABASE',
    'CLEAR_CACHE',
    'CLEAR_SCRAPERS_CACHE',
    'CLEAR_DEBRID_CACHE',
    'CLEAR_METADATA_CACHE',
    'REFRESH_HIANIME_DOMAINS',
    'CLEAR_SELECTED_FANART',
    'REBUILD_DATABASE',
    'DATABASE_STATS',
    'SCRAPER_STATS',
    'CLEAR_SCRAPER_METRICS',
    'VACUUM_DATABASES',
    'CHECK_DB_INTEGRITY',
    'SYNC_MAPPINGS',
    'INSPECT_MAPPINGS',
]


@Route('delete_anime_database/*')
def DELETE_ANIME_DATABASE(payload, params):
    from resources.lib import Main
    mal_id = Main._extract_mal_id(payload)
    database.remove_from_database('shows', mal_id)
    database.remove_from_database('episodes', mal_id)
    database.remove_from_database('show_data', mal_id)
    database.remove_from_database('shows_meta', mal_id)
    control.notify(control.ADDON_NAME, 'Removed from database')
    control.exit_code()


@Route('clear_cache')
def CLEAR_CACHE(payload, params):
    choice = params.get('select') if params else None
    if not choice:
        try:
            from resources.lib.windows.clear_cache import show_clear_cache_dialog
            choice = show_clear_cache_dialog()
        except Exception as e:
            control.log(f"Error displaying clear cache dialog: {e}", 'error')
            choice = 'cancel'

    if choice == 'providers':
        control.setSetting('last_played_source', str(None))
        database.cache_clear_providers()
    elif choice == 'all':
        control.setSetting('last_played_source', str(None))
        database.cache_clear()
    else:
        control.log("Clear cache cancelled by user", 'debug')


@Route('clear_scrapers_cache')
def CLEAR_SCRAPERS_CACHE(payload, params):
    control.setSetting('last_played_source', str(None))
    database.cache_clear_providers()


@Route('clear_debrid_cache')
def CLEAR_DEBRID_CACHE(payload, params):
    from resources.lib.debrid import debrid_cache
    debrid_cache.clear_debrid_cache()
    control.notify(
        f'{control.ADDON_NAME}: Debrid Cache',
        'Debrid cache successfully cleared', time=5000, sound=False)


@Route('clear_metadata_cache')
def CLEAR_METADATA_CACHE(payload, params):
    database.cache_clear_metadata()


@Route('refresh_hianime_domains')
def REFRESH_HIANIME_DOMAINS(payload, params):
    success, mirrors = domains.refresh_hianime_domains(force=True)
    if success:
        control.notify(
            f'{control.ADDON_NAME}: HiAnime Domains',
            f'Updated {len(mirrors)} mirror(s) from hianime.pw',
            time=5000, sound=False
        )
    else:
        control.notify(
            f'{control.ADDON_NAME}: HiAnime Domains',
            'Failed to update domains from hianime.pw',
            time=5000, sound=False
        )


@Route('clear_selected_fanart')
def CLEAR_SELECTED_FANART(payload, params):
    silent = False

    if not silent:
        confirm = control.yesno_dialog(control.ADDON_NAME, control.lang(30089))
    if confirm == 0:
        return

    # Clear all fanart selections using string lists
    control.setStringList('fanart.mal_ids', [])
    control.setStringList('fanart.selections', [])
    if not silent:
        control.notify(f'{control.ADDON_NAME}: Fanart', 'Fanart Successfully Cleared', sound=False)


@Route('rebuild_database')
def REBUILD_DATABASE(payload, params):
    from resources.lib.ui.database_sync import SyncDatabase
    SyncDatabase().re_build_database()


@Route('database_stats')
def DATABASE_STATS(payload, params):
    stats = database.get_database_stats()
    control.textviewer_dialog('Otaku Database & Storage Telemetry', stats)


@Route('scraper_stats')
def SCRAPER_STATS(payload, params):
    report = database.get_scraper_metrics_report()
    control.textviewer_dialog('Otaku Scraper Health & Latency Dashboard', report)


@Route('clear_scraper_metrics')
def CLEAR_SCRAPER_METRICS(payload, params):
    database.clear_scraper_metrics()
    control.notify(control.ADDON_NAME, "Scraper telemetry metrics cleared", time=3000)


@Route('vacuum_databases')
def VACUUM_DATABASES(payload, params):
    reclaimed = database.vacuum_all_databases()
    reclaimed_str = database._format_db_bytes(reclaimed)
    control.notify(
        f'{control.ADDON_NAME}: Database',
        f'Databases optimized. Reclaimed {reclaimed_str}',
        time=5000, sound=False)


@Route('check_db_integrity')
def CHECK_DB_INTEGRITY(payload, params):
    all_ok, results = database.check_database_integrity()
    if all_ok:
        control.notify(
            f'{control.ADDON_NAME}: Database Integrity',
            'Integrity check passed. All databases healthy.',
            time=5000, sound=False)
    else:
        err_msg = "\n".join([f"• {name}: {status}" for name, status in results.items()])
        control.textviewer_dialog('Database Integrity Issues Found', err_msg)


@Route('sync_mappings')
def SYNC_MAPPINGS(payload, params):
    import service
    ok_map = service.update_mappings_db()
    ok_meta = service.update_metadata_db()
    mmeta = database.get_mappings_metadata()
    cmeta = database.get_metadata_db_info()
    msg = (
        f"ID Mappings ({mmeta.get('row_count', 0):,}) & Metadata ({cmeta.get('row_count', 0):,}) updated"
        if (ok_map or ok_meta) else
        "Anime ID Mappings & Metadata sync failed"
    )
    control.notify(
        f'{control.ADDON_NAME}: Mappings',
        msg,
        time=5000, sound=False)


@Route('inspect_mappings/*')
def INSPECT_MAPPINGS(payload, params):
    """Display resolved cross-provider anime ID mappings from mappings.db in a safe modal dialog."""
    raw_parts = [seg for seg in str(payload or '').strip('/').split('/') if seg]
    mal_id = next((seg for seg in raw_parts if seg.isdigit()), '')
    if not mal_id or not mal_id.isdigit():
        control.notify(control.ADDON_NAME, "No anime MAL ID found for item.")
        return control.exit_code()

    mapping_row = database.resolve_mappings_with_fallback(mal_id) or {}
    offline_meta = database.get_offline_anime_metadata(mal_id) or {}
    unique_ids = database.get_unique_ids(mal_id, 'mal_id') or {}
    src_label = mapping_row.get('_mapping_source') or offline_meta.get('_mapping_source') or 'mappings.db'
    show_row = database.get_show(mal_id) or {}
    show_meta = database.loads(show_row.get('kodi_meta')) if show_row.get('kodi_meta') else {}
    title = (
        show_meta.get('title_userPreferred')
        or show_meta.get('ename')
        or show_meta.get('name')
        or mapping_row.get('mal_title')
        or offline_meta.get('mal_title')
        or f"Anime {mal_id}"
    )

    def _fmt(val):
        return str(val) if val not in (None, '', 0, '0') else '—'

    aliases = database.get_mapping_aliases(mal_id, limit=6)
    franchise = database.get_franchise_entries(mal_id)[:6]
    sched_ids = database.get_schedule_ids(mal_id)
    filler_map = database.get_mapping_filler_map(mal_id)

    lines = [
        f"[B]Title:[/B] {title}",
        f"[B]Native Title:[/B] {_fmt(offline_meta.get('title_native'))}",
        "",
        f"[B]Resolved Cross-Tracker IDs ({src_label} read-only URI):[/B]",
        f"  • MyAnimeList (MAL): {_fmt(unique_ids.get('mal_id') or mapping_row.get('mal_id') or mal_id)}",
        f"  • MAL Dub ID / Stat: {_fmt(unique_ids.get('mal_dub_id') or mapping_row.get('mal_dub_id'))} ({_fmt(offline_meta.get('dub_status'))})",
        f"  • AniList ID:        {_fmt(unique_ids.get('anilist_id') or mapping_row.get('anilist_id'))}",
        f"  • Kitsu ID:          {_fmt(unique_ids.get('kitsu_id') or mapping_row.get('kitsu_id'))}",
        f"  • Simkl ID:          {_fmt(unique_ids.get('simkl') or mapping_row.get('simkl_id'))}",
        f"  • AniDB ID:          {_fmt(unique_ids.get('anidb') or mapping_row.get('anidb_id'))}",
        f"  • TheTVDB (TVDB):    {_fmt(unique_ids.get('tvdb') or mapping_row.get('thetvdb_id'))}",
        f"  • TMDb ID:           {_fmt(unique_ids.get('tmdb') or mapping_row.get('themoviedb_id'))}",
        f"  • IMDb ID:           {_fmt(unique_ids.get('imdb') or mapping_row.get('imdb_id'))}",
        f"  • Trakt ID / Slug:   {_fmt(unique_ids.get('trakt') or mapping_row.get('trakt_id'))} / {_fmt(unique_ids.get('trakt_slug') or offline_meta.get('trakt_slug'))}",
        f"  • Syobocal / Annict: {_fmt(sched_ids.get('syobocal_tid'))} / {_fmt(sched_ids.get('annict_id'))}",
        f"  • LiveChart / ANN:   {_fmt(sched_ids.get('livechart_id') or offline_meta.get('livechart_id'))} / {_fmt(sched_ids.get('animenewsnetwork_id') or offline_meta.get('animenewsnetwork_id'))}",
        f"  • AniSearch / A-P:   {_fmt(sched_ids.get('anisearch_id') or offline_meta.get('anisearch_id'))} / {_fmt(sched_ids.get('anime_planet_id') or offline_meta.get('anime_planet_id'))}",
        "",
        f"  • Type / Season / Part: {_fmt(mapping_row.get('anime_media_type') or offline_meta.get('anime_media_type'))} / S{_fmt(mapping_row.get('thetvdb_season'))} / P{_fmt(mapping_row.get('thetvdb_part'))}",
        f"  • Release Year / Cour:  {_fmt(mapping_row.get('year') or offline_meta.get('year'))} / {_fmt(mapping_row.get('anime_season') or offline_meta.get('anime_season'))}",
        f"  • Age Rating / Origin:  {_fmt(offline_meta.get('age_rating'))} / {_fmt(offline_meta.get('country_of_origin'))}",
        f"  • Offline Filler Tags:  {len(filler_map)} episode(s)" if filler_map else "  • Offline Filler Tags:  —",
    ]
    if aliases:
        lines.extend(["", f"[B]Known Aliases ({len(aliases)}):[/B] " + " | ".join(aliases)])
    if franchise:
        lines.extend(["", f"[B]Franchise Links ({len(franchise)}):[/B]"])
        for fe in franchise:
            rel = str(fe.get('relation_type') or 'RELATED').replace('_', ' ').title()
            lines.append(f"  • [{rel}] {fe.get('mal_title') or 'Unknown'} (MAL #{fe.get('mal_id')})")

    from resources.lib.windows.textviewer import TextViewerXML
    window = None
    try:
        window = TextViewerXML(
            'textviewer_1.xml',
            control.ADDON_PATH,
            heading=f"[B]ID Mappings — MAL #{mal_id}[/B]",
            instructions_text="\n".join(lines),
        )
        window.run()
    finally:
        if window is not None:
            try:
                window.close()
            except Exception:
                pass
            del window
    return control.exit_code()
