# -*- coding: utf-8 -*-
"""Tools routes - Settings management, Setup Wizard, UI dialogs, fanart & profiles."""

import os

from resources.lib import MetaBrowser
from resources.lib.ui import control, database, utils
from resources.lib.ui.router import Route, multi_route

__all__ = [
    'TOOLS_MENU',
    'SOURCE_FILTER',
    'SCENE_JUMP_GUIDE',
    'FANART_SELECT',
    'FANART',
    'SETTINGS',
    'OPEN_SERVICE_SETTINGS',
    'OPEN_SCRAPER_SERVICE_SETTINGS',
    'CHANGE_LOG',
    'SOLVER_INST',
    'WIPE_ADDON_DATA',
    'RESET_SETTINGS_TO_DEFAULTS',
    'RESET_CATEGORY_SETTINGS',
    'SORT_SELECT',
    'DOWNLOAD_MANAGER',
    'IMPORT_SETTINGS',
    'EXPORT_SETTINGS',
    'INPUTSTREAMADAPTIVE',
    'INPUTSTREAMHELPER',
    'apply_hardware_preset',
    'apply_playback_profile',
    'apply_torrent_providers_preset',
    'apply_embed_providers_preset',
    'SETUP_WIZARD',
    'TOGGLE_LANGUAGE_INVOKER',
    'CLEAN_SETTINGS',
    'MENU_ORDER',
    'SERIES_PROFILE',
    'SET_SETTINGS',
    'SELECT_RELEASE_GROUPS',
]


@Route('tools')
def TOOLS_MENU(payload, params):
    from resources.lib import Main
    TOOLS_ITEMS = Main.get_menu_items('tools')

    view_type = 'addons' if control.getBool('interface.content_type') else ''
    control.draw_items(
        [utils.allocate_item(name, url, (url == 'my_cloud'), False, [], image, info) for name, url, image, info in TOOLS_ITEMS],
        view_type,
    )


@Route('source_filter')
def SOURCE_FILTER(payload, params):
    """Open the filter selection dialog"""
    from resources.lib.windows.filter_select import FilterSelect
    window = None
    try:
        window = FilterSelect("filter_select.xml", control.ADDON_PATH)
        window.doModal()
    finally:
        if window is not None:
            try:
                window.close()
            except Exception:
                pass
            del window


@Route('scene_jump_guide')
def SCENE_JUMP_GUIDE(payload, params):
    """Open Jump to Scene/Chapter when playing video, or display Keymap & Shortcut Guide when idle."""
    import xbmc
    if xbmc.Player().isPlayingVideo():
        control.execute(f"RunPlugin({control.addon_url('jump_to_scene')})")
        return control.exit_code()
    guide = (
        "Kanso - Scene / Chapter Jump & Shortcuts\n"
        + ("=" * 56) + "\n\n"
        "• During Playback:\n"
        "  - Run 'Jump to Scene / Chapter' from the OSD or Tools to jump to\n"
        "    Prologue, Opening (OP), Part A/B, Ending (ED), Preview, or AniSkip\n"
        "    / IntroDB segments.\n\n"
        "• Context Menu Shortcuts (Remote Menu / Long-Press OK):\n"
        "  - Series Playback Profile: per-show audio, subtitle & OP/ED offsets\n"
        "  - Rescrape / Source Select: override stream or debrid host\n"
        "  - Inspect ID Mappings: view MAL / AniList / Kitsu / TVDB / TMDB IDs\n\n"
        "• Optional keymap.xml binding:\n"
        f"  RunPlugin(plugin://{control.ADDON_ID}/jump_to_scene)\n"
    )
    control.textviewer_dialog('Jump to Scene / Chapter & Keymap Guide', guide)
    return control.exit_code()


def _extract_fanart_list(mal_id):
    if not mal_id:
        return []

    episode = database.get_episode(mal_id)
    if not episode:
        try:
            MetaBrowser.get_anime_init(mal_id)
            episode = database.get_episode(mal_id)
        except Exception:
            episode = None

    fanart = []
    if episode and episode.get('kodi_meta'):
        try:
            meta = database.loads(episode['kodi_meta'])
            img = meta.get('image') if isinstance(meta.get('image'), dict) else {}
            raw_fanart = img.get('fanart') or meta.get('fanart') or []
            if isinstance(raw_fanart, list):
                fanart = [f for f in raw_fanart if f and isinstance(f, str)]
            elif isinstance(raw_fanart, str) and raw_fanart:
                fanart = [raw_fanart]
        except Exception:
            pass

    if not fanart:
        show = database.get_show(mal_id)
        if show and show.get('kodi_meta'):
            try:
                meta = database.loads(show['kodi_meta'])
                img = meta.get('image') if isinstance(meta.get('image'), dict) else {}
                raw_fanart = img.get('fanart') or meta.get('fanart') or []
                if isinstance(raw_fanart, list):
                    fanart = [f for f in raw_fanart if f and isinstance(f, str)]
                elif isinstance(raw_fanart, str) and raw_fanart:
                    fanart = [raw_fanart]
            except Exception:
                pass

    return fanart


@Route('fanart_select/*')
def FANART_SELECT(payload, params):
    from resources.lib import Main
    mal_id = Main._extract_mal_id(payload)
    if not mal_id:
        return control.exit_code()
    fanart = _extract_fanart_list(mal_id)
    fanart_display = fanart + ["None", "Random (Default)"]
    control.draw_items(
        [utils.allocate_item(f, f'fanart/{mal_id}/{i}', False, False, [], f, {}, fanart=f, landscape=f) for i, f in enumerate(fanart_display)],
        '',
    )


@Route('fanart/*')
def FANART(payload: str, params: dict):
    parts = [p for p in payload.strip('/').split('/') if p]
    mal_id = parts[0] if parts else ''
    select = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    fanart = _extract_fanart_list(mal_id)
    fanart_display = fanart + ["None", "Random"]
    fanart_choices = fanart + ["None", ""]

    if select >= len(fanart_choices):
        return control.exit_code()

    fanart_url = fanart_choices[select]
    display_label = fanart_display[select]

    # Set fanart selection using string lists
    mal_ids = control.getStringList('fanart.mal_ids')
    fanart_selections = control.getStringList('fanart.selections')
    mal_id_str = str(mal_id)

    try:
        # Update existing entry
        index = mal_ids.index(mal_id_str)
        fanart_selections[index] = fanart_url
    except ValueError:
        # Add new entry
        mal_ids.append(mal_id_str)
        fanart_selections.append(fanart_url)

    control.setStringList('fanart.mal_ids', mal_ids)
    control.setStringList('fanart.selections', fanart_selections)
    control.ok_dialog(control.ADDON_NAME, f"Fanart Set to {display_label}")


@Route('settings')
def SETTINGS(payload, params):
    control.ADDON.openSettings()
    control.clearSettingsCache()
    control.process_context()


@Route('open_service_settings')
def OPEN_SERVICE_SETTINGS(payload, params):
    """Open companion service.kanso settings (Cache, Maintenance, Solvers, Network, Debug)."""
    svc_id = getattr(control, 'SERVICE_ADDON_ID', 'service.kanso')
    control.xbmc.executebuiltin(f'Addon.OpenSettings({svc_id})')
    return control.exit_code()


@Route('open_scraper_service_settings')
def OPEN_SCRAPER_SERVICE_SETTINGS(payload, params):
    """Open companion service.scraper.kanso settings (Torrent & Embed providers, External API)."""
    scr_id = getattr(control, 'SCRAPER_ADDON_ID', 'service.scraper.kanso')
    control.xbmc.executebuiltin(f'Addon.OpenSettings({scr_id})')
    return control.exit_code()


@Route('change_log')
def CHANGE_LOG(payload, params):
    control.setSetting('changelog.version', control.ADDON_VERSION)
    control.setSetting('version', control.ADDON_VERSION)
    control.setSetting('kanso.version', control.ADDON_VERSION)
    import service
    service.getChangeLog()
    return control.exit_code()


@Route('solver_inst')
def SOLVER_INST(payload, params):
    import service
    service.getInstructions()
    return control.exit_code()


@Route('wipe_addon_data')
def WIPE_ADDON_DATA(payload, params):
    from resources.lib.ui import settings_manager
    settings_manager.wipe_addon_data(silent=False)
    return control.exit_code()


@Route('reset_settings_to_defaults')
def RESET_SETTINGS_TO_DEFAULTS(payload, params):
    from resources.lib.ui import settings_manager

    confirm = control.yesno_dialog(
        control.ADDON_NAME,
        "Are you sure you want to reset all settings to defaults?\n\n"
        "[COLOR lime]Safe Reset:[/COLOR] Your account logins, API keys, and Debrid/Watchlist "
        "authorizations will [B]NOT[/B] be touched."
    )
    if not confirm:
        return control.exit_code()

    count = settings_manager.reset_settings_to_defaults(preserve_logins=True)
    control.ok_dialog(
        control.ADDON_NAME,
        f"Reset {count} settings to add-on defaults.\n\nAll account logins and credentials were preserved."
    )
    control.refresh()
    return control.exit_code()


@Route('reset_category_settings')
def RESET_CATEGORY_SETTINGS(payload, params):
    from resources.lib.ui import settings_manager

    category = params.get('category', '')
    if not category:
        return control.exit_code()

    category_name = category.replace('_', ' ').title()
    confirm = control.yesno_dialog(
        control.ADDON_NAME,
        f"Are you sure you want to reset all settings in the '{category_name}' category to add-on defaults?"
    )
    if not confirm:
        return control.exit_code()

    count = settings_manager.reset_category_settings(category)
    control.ok_dialog(
        control.ADDON_NAME,
        f"Reset {count} settings in '{category_name}' to add-on defaults."
    )
    control.refresh()
    return control.exit_code()


@Route('sort_select')
def SORT_SELECT(payload, params):
    from resources.lib.windows.sort_select import SortSelect
    dlg = None
    try:
        dlg = SortSelect('sort_select.xml', control.ADDON_PATH)
        dlg.doModal()
    finally:
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
            del dlg


@Route('download_manager')
def DOWNLOAD_MANAGER(payload, params):
    from resources.lib.windows.download_manager import DownloadManager
    dlg = DownloadManager('download_manager.xml', control.ADDON_PATH)
    try:
        dlg.doModal()
    finally:
        dlg.abort = True
        del dlg


@multi_route('import_settings', 'restore_settings')
def IMPORT_SETTINGS(payload, params):
    from resources.lib.windows.settings_backup import show_settings_backup_dialog
    from resources.lib.ui import settings_manager

    scope = show_settings_backup_dialog(mode='import')
    if scope == 'cancel':
        return control.exit_code()

    import_file = control.browse(1, f"{control.ADDON_NAME}: Select Backup File", 'files', '.json|.xml')
    if not import_file:
        return control.exit_code()

    if not (import_file.endswith('.json') or import_file.endswith('.xml')):
        control.ok_dialog(control.ADDON_NAME, "Invalid File Type!\nPlease select a valid .json or .xml backup file.")
        return control.exit_code()

    scope_name = "All Settings" if scope == 'all' else ("Logins Only" if scope == 'logins' else "Settings Only")
    confirm = control.yesno_dialog(
        control.ADDON_NAME,
        f"Are you sure you want to import {scope_name} from:\n"
        f"{os.path.basename(import_file)}?\n\n"
        f"Existing settings in this scope will be overwritten."
    )
    if not confirm:
        return control.exit_code()

    success, count = settings_manager.import_settings(scope, import_file)
    if success:
        control.ok_dialog(
            control.ADDON_NAME,
            f"Settings imported successfully!\n\n"
            f"Scope: {scope_name}\n"
            f"Settings Restored: {count}"
        )
        control.refresh()
    else:
        control.ok_dialog(control.ADDON_NAME, "Failed to import settings from selected file.")
    return control.exit_code()


@multi_route('export_settings', 'backup_settings')
def EXPORT_SETTINGS(payload, params):
    from resources.lib.windows.settings_backup import show_settings_backup_dialog
    from resources.lib.ui import settings_manager

    scope = show_settings_backup_dialog(mode='export')
    if scope == 'cancel':
        return control.exit_code()

    export_location = control.browse(3, f"{control.ADDON_NAME}: Select Export Directory", 'files')
    if not export_location:
        return control.exit_code()

    success, dest_path, count = settings_manager.export_settings(scope, export_location)
    if success:
        scope_name = "All Settings" if scope == 'all' else ("Logins" if scope == 'logins' else "Preferences")
        control.ok_dialog(
            control.ADDON_NAME,
            f"Settings backup successfully created!\n\n"
            f"Scope: {scope_name}\n"
            f"Settings Exported: {count}\n"
            f"File: {os.path.basename(dest_path)}"
        )
    else:
        control.ok_dialog(control.ADDON_NAME, "Failed to create settings backup.")
    return control.exit_code()


@Route('inputstreamadaptive')
def INPUTSTREAMADAPTIVE(payload, params):
    import xbmcaddon
    try:
        xbmcaddon.Addon('inputstream.adaptive').openSettings()
    except RuntimeError:
        control.notify(control.ADDON_NAME, "InputStream Adaptive is not installed.")


@Route('inputstreamhelper')
def INPUTSTREAMHELPER(payload, params):
    import xbmcaddon
    import xbmc
    try:
        xbmcaddon.Addon('inputstream.adaptive')
        control.ok_dialog(control.ADDON_NAME, "InputStream Adaptive is already installed.")
    except RuntimeError:
        xbmc.executebuiltin('InstallAddon(inputstream.adaptive)')


def apply_hardware_preset(preset_idx):
    """
    preset_idx:
      0 = High-End (Shield Pro / PC / Mac)
      1 = Balanced (Onn 4K Pro / Fire TV 4K Max)
      2 = Low-RAM (Firestick Lite / Budget TV / RPi)
    """
    if preset_idx == 0:
        control.setInt('scraper.concurrency.workers', 16)
        control.setInt('general.timeout', 20)
        control.setInt('db.sqlite.cache_size_mb', 32)
        control.setInt('db.sqlite.mmap_size_mb', 64)
        control.setBool('general.kodi.cache', True)
        control.setBool('smartplay.preresolve', True)
        control.setBool('clean.memory', False)
        control.log("Setup Wizard: High-End Hardware preset applied (16 workers, 20s timeout, 32MB SQLite cache)")
    elif preset_idx == 1:
        control.setInt('scraper.concurrency.workers', 8)
        control.setInt('general.timeout', 15)
        control.setInt('db.sqlite.cache_size_mb', 16)
        control.setInt('db.sqlite.mmap_size_mb', 32)
        control.setBool('general.kodi.cache', True)
        control.setBool('smartplay.preresolve', True)
        control.setBool('clean.memory', False)
        control.log("Setup Wizard: Balanced Hardware preset applied (8 workers, 15s timeout, 16MB SQLite cache)")
    elif preset_idx == 2:
        control.setInt('scraper.concurrency.workers', 4)
        control.setInt('general.timeout', 12)
        control.setInt('db.sqlite.cache_size_mb', 8)
        control.setInt('db.sqlite.mmap_size_mb', 4)
        control.setBool('general.kodi.cache', False)
        control.setBool('smartplay.preresolve', False)
        control.setBool('clean.memory', True)
        control.log("Setup Wizard: Low-RAM Hardware preset applied (4 workers, 12s timeout, 8MB SQLite cache)")


def apply_playback_profile(profile_idx):
    """
    profile_idx:
      0 = Subbed (Japanese Audio + English Subtitles)
      1 = Dubbed (English Audio + Signs/Songs Subtitles)
    """
    from resources.lib.windows.sort_select import SortSelect
    if profile_idx == 0:
        control.setInt('general.audio', 0)
        control.setInt('general.subtitles', 1)
        control.setBool('general.subtitles.type', True)
        control.setInt('subtitles.types', 1)
        control.setBool('general.subtitles.keyword', True)
        control.setInt('subtitles.keywords', 1)
        control.setBool('general.dubsubtitles', False)
        control.setInt('general.source', 1)
        control.setBool('divflavors.showdub', False)
        control.setBool('jz.dub', False)
        SortSelect.auto_action(0)
        control.log("Setup Wizard: Subbed playback profile applied")
    elif profile_idx == 1:
        control.setInt('general.audio', 1)
        control.setInt('general.subtitles', 0)
        control.setBool('general.subtitles.type', True)
        control.setInt('subtitles.types', 1)
        control.setBool('general.subtitles.keyword', True)
        control.setInt('subtitles.keywords', 2)
        control.setBool('general.dubsubtitles', False)
        control.setInt('general.source', 2)
        control.setBool('divflavors.showdub', True)
        control.setBool('jz.dub', True)
        SortSelect.auto_action(1)
        control.log("Setup Wizard: Dubbed playback profile applied")


def apply_torrent_providers_preset(choice_idx):
    """
    choice_idx:
      0 = Recommended (Nyaa, AnimeTosho, Bitsearch, ThePirateBay)
      1 = All (All 6 torrent indexers)
      2 = None (Disable all torrent scrapers)
    """
    if choice_idx == 0:
        control.setBool('provider.seadex', True)
        control.setBool('provider.nyaa', True)
        control.setBool('provider.animetosho', True)
        control.setBool('provider.tsukihime', True)
        control.setBool('provider.bitsearch', True)
        control.setBool('provider.piratebay', True)
        control.setBool('provider.torrentio', False)
        control.setBool('provider.nekobt', False)
        control.log("Setup Wizard: Recommended torrent providers enabled")
    elif choice_idx == 1:
        control.setBool('provider.seadex', True)
        control.setBool('provider.nyaa', True)
        control.setBool('provider.animetosho', True)
        control.setBool('provider.tsukihime', True)
        control.setBool('provider.bitsearch', True)
        control.setBool('provider.piratebay', True)
        control.setBool('provider.torrentio', True)
        control.setBool('provider.nekobt', True)
        control.log("Setup Wizard: All torrent providers enabled")
    elif choice_idx == 2:
        control.setBool('provider.seadex', False)
        control.setBool('provider.nyaa', False)
        control.setBool('provider.animetosho', False)
        control.setBool('provider.tsukihime', False)
        control.setBool('provider.bitsearch', False)
        control.setBool('provider.piratebay', False)
        control.setBool('provider.torrentio', False)
        control.setBool('provider.nekobt', False)
        control.log("Setup Wizard: All torrent providers disabled")


def apply_embed_providers_preset(choice_idx):
    """
    choice_idx:
      0 = Recommended (HiAnime, AnimePahe, AniKoto, WatchNixtoons2)
      1 = All (All active embed scrapers)
      2 = None (Disable all embed scrapers)
    """
    if choice_idx == 0:
        control.setBool('provider.hianime', True)
        control.setBool('provider.animepahe', True)
        control.setBool('provider.anikoto', True)
        control.setBool('provider.watchnixtoons2', True)
        control.log("Setup Wizard: Recommended embed providers enabled")
    elif choice_idx == 1:
        control.setBool('provider.hianime', True)
        control.setBool('provider.animepahe', True)
        control.setBool('provider.anikoto', True)
        control.setBool('provider.watchnixtoons2', True)
        control.log("Setup Wizard: All embed providers enabled")
    elif choice_idx == 2:
        control.setBool('provider.hianime', False)
        control.setBool('provider.animepahe', False)
        control.setBool('provider.anikoto', False)
        control.setBool('provider.watchnixtoons2', False)
        control.log("Setup Wizard: All embed providers disabled")


@Route('setup_wizard')
def SETUP_WIZARD(payload, params):
    from resources.lib.routes.tools_auth import AUTH

    # Step 1: Hardware Performance Preset
    hw_choice = control.select_dialog(
        "Kanso Setup: Hardware Performance Preset",
        [
            "[High-End] Nvidia Shield Pro / PC / Apple TV (16 workers, 20s timeout, 32MB cache)",
            "[Balanced] Onn 4K Pro / Fire TV 4K Max / Chromecast (8 workers, 15s timeout, 16MB cache)",
            "[Low-RAM] Firestick Lite / Budget Smart TV / Raspberry Pi (4 workers, 12s timeout, 8MB cache)"
        ]
    )
    if hw_choice in (0, 1, 2):
        apply_hardware_preset(hw_choice)

    # Step 2: Playback & Language Profile
    play_choice = control.select_dialog(
        "Kanso Setup: Playback & Language Profile",
        [
            "[Subbed] Original Japanese Audio + English Subtitles",
            "[Dubbed] English Audio + Signs/Songs Subtitles"
        ]
    )
    if play_choice in (0, 1):
        apply_playback_profile(play_choice)

    # Step 3: Title Language
    title_choice = control.yesno_dialog(
        control.ADDON_NAME,
        "Please choose your preferred Title Language for Anime content:",
        "English", "Romaji"
    )
    control.setInt('titlelanguage', 0 if title_choice == 1 else 1)

    # Step 4: Torrent Providers Setup (None / All / Recommended)
    torrent_choice = control.select_dialog(
        "Kanso Setup: Torrent Providers",
        [
            "[Recommended] Nyaa, AnimeTosho, Bitsearch, ThePirateBay (Fast & reliable)",
            "[All] Enable all 6 torrent indexers (Includes Torrentio & NekoBT)",
            "[None] Disable all torrent indexers (Optimized for free streaming)"
        ]
    )
    if torrent_choice in (0, 1, 2):
        apply_torrent_providers_preset(torrent_choice)

    # Step 5: Embed Providers Setup (None / All / Recommended)
    embed_choice = control.select_dialog(
        "Kanso Setup: Embed Streaming Providers",
        [
            "[Recommended] HiAnime, AnimePahe, AniKoto, WatchNixtoons2 (Fast & 1080p)",
            "[All] Enable all active embed scrapers",
            "[None] Disable all embed scrapers (Optimized for pure Debrid users)"
        ]
    )
    if embed_choice in (0, 1, 2):
        apply_embed_providers_preset(embed_choice)

    # Step 6: Debrid Account Authorization (Optional)
    debrid_choice = control.select_dialog(
        "Kanso Setup: Debrid Account Authorization (Optional)",
        [
            "Real-Debrid",
            "TorBox",
            "Premiumize",
            "AllDebrid",
            "Debrid-Link",
            "EasyDebrid",
            "Easynews",
            "Skip / Already Authorized"
        ]
    )
    debrid_map = {0: 'realdebrid', 1: 'torbox', 2: 'premiumize', 3: 'alldebrid', 4: 'debridlink', 5: 'easydebrid', 6: 'easynews'}
    if debrid_choice in debrid_map:
        try:
            AUTH(debrid_map[debrid_choice], {})
        except Exception as e:
            control.log(f"Setup Wizard: Debrid auth failed: {e}", 'warning')

    # Step 7: Watchlist Synchronization (Optional)
    watch_choice = control.select_dialog(
        "Kanso Setup: Watchlist Synchronization (Optional)",
        [
            "AniList",
            "MyAnimeList",
            "Simkl",
            "Kitsu",
            "Skip / Already Authorized"
        ]
    )
    watchlist_map = {0: 'anilist', 1: 'mal', 2: 'simkl', 3: 'kitsu'}
    if watch_choice in watchlist_map:
        service_name = watchlist_map[watch_choice]
        try:
            control.execute(f'RunPlugin(plugin://plugin.video.kanso/watchlist_login/{service_name}?auth_dialog=true)')
        except Exception as e:
            control.log(f"Setup Wizard: Watchlist auth failed: {e}", 'warning')

    # Final confirmation
    control.ok_dialog(
        control.ADDON_NAME,
        "Setup Wizard complete! Performance presets, playback preferences, and provider profiles have been successfully applied."
    )


@Route('toggleLanguageInvoker')
def TOGGLE_LANGUAGE_INVOKER(payload, params):
    import service
    service.toggle_reuselanguageinvoker()


@Route('clean_settings')
def CLEAN_SETTINGS(payload, params):
    """Scan and prune obsolete/orphaned settings from userdata settings.xml."""
    try:
        from resources.lib.ui import clean_settings
        count, removed = clean_settings.clean_all_settings()
        if count > 0:
            control.notify(
                title=control.ADDON_NAME,
                text=f"Pruned {count} orphaned setting(s)",
                time=4000
            )
        else:
            control.notify(
                title=control.ADDON_NAME,
                text="Settings file is clean. No orphaned settings found.",
                time=4000
            )
    except Exception as e:
        control.notify(
            title=control.ADDON_NAME,
            text=f"Settings cleanup failed: {str(e)}",
            time=5000
        )
        control.log(f"Error in CLEAN_SETTINGS: {e}", level='error')
    finally:
        try:
            import xbmcplugin
            import sys
            handle = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
            if handle >= 0:
                xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
        except Exception:
            pass


@Route('menu_order')
def MENU_ORDER(payload, params):
    """Open interactive menu order and visibility customization dialog."""
    from resources.lib.windows.menu_order import open_menu_order_dialog
    menu_key = params.get('menu', 'menu.mainmenu')
    open_menu_order_dialog(menu_key)


@Route('series_profile/*')
def SERIES_PROFILE(payload, params):
    """Configure or reset per-series playback and scraper overrides for a MAL ID."""
    from resources.lib import Main
    mal_id = Main._extract_mal_id(payload)
    if not mal_id or not str(mal_id).isdigit():
        control.notify(control.ADDON_NAME, 'Unable to resolve MAL ID for Series Profile')
        return control.exit_code()

    if params and (
        any(k in params for k in ('audio_lang', 'sub_lang', 'sub_mode', 'preferred_provider', 'intro_offset_s', 'outro_offset_s', 'episode_offset', 'sub_offset_ms', 'skip_filler_mode', 'reset'))
    ):
        if str(params.get('reset', '')).lower() == 'true':
            database.delete_series_override(mal_id)
            control.notify(control.ADDON_NAME, f'Reset Series Profile for MAL #{mal_id}')
            return control.exit_code()
        existing = database.get_series_override(mal_id) or {}
        database.set_series_override(
            mal_id,
            audio_lang=params.get('audio_lang', existing.get('audio_lang')),
            sub_lang=params.get('sub_lang', existing.get('sub_lang')),
            sub_mode=params.get('sub_mode', existing.get('sub_mode')),
            preferred_provider=params.get('preferred_provider', existing.get('preferred_provider')),
            intro_offset_s=int(params.get('intro_offset_s', existing.get('intro_offset_s') or 0)),
            outro_offset_s=int(params.get('outro_offset_s', existing.get('outro_offset_s') or 0)),
            episode_offset=int(params.get('episode_offset', existing.get('episode_offset') or 0)),
            sub_offset_ms=int(params.get('sub_offset_ms', existing.get('sub_offset_ms') or 0)),
            skip_filler_mode=params.get('skip_filler_mode', existing.get('skip_filler_mode') or 'default'),
        )
        control.notify(control.ADDON_NAME, f'Saved Series Profile for MAL #{mal_id}')
        return control.exit_code()

    from resources.lib.windows.series_profile import open_series_profile_dialog
    open_series_profile_dialog(mal_id)
    return control.exit_code()


@Route('set_settings')
def SET_SETTINGS(payload, params):
    """Dynamically set settings in Kodi runtime during testing."""
    import sys
    import xbmcplugin
    if params:
        for k, v in params.items():
            if v == 'true':
                control.setBool(k, True)
            elif v == 'false':
                control.setBool(k, False)
            elif v.isdigit():
                control.setInt(k, int(v))
            elif (
                (k.endswith('.config') or k in ('fanart.all', 'fanart.mal_ids', 'fanart.selections', 'DMIndex', 'general.filters'))
                or (',' in v and not k.endswith('.order'))
            ):
                items = [x.strip() for x in v.split(',') if x.strip()]
                control.setStringList(k, items)
            else:
                control.setSetting(k, v)
        control.clearSettingsCache()
        if params.get('webpdb.enabled') == 'false':
            control.stop_webpdb_trace(params.get('webpdb.port'))
    try:
        handle = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
        if handle >= 0:
            xbmcplugin.endOfDirectory(handle, succeeded=True)
    except Exception:
        pass


@Route('select_release_groups/*')
def SELECT_RELEASE_GROUPS(payload, params):
    """Multi-select global Preferred or Excluded Release Groups in Settings > Sort & Filter."""
    from resources.lib.ui import source_utils
    from resources.lib.windows.series_profile import prompt_release_groups_selection

    mode = str(payload or 'preferred').strip('/').lower()
    if mode not in ('preferred', 'excluded'):
        mode = 'preferred'

    setting_id = f'general.release_group.{mode}'
    other_setting_id = 'general.release_group.excluded' if mode == 'preferred' else 'general.release_group.preferred'
    heading = 'Preferred Release Groups' if mode == 'preferred' else 'Excluded Release Groups'

    current_csv = control.getSetting(setting_id) or ''
    updated_csv = prompt_release_groups_selection(heading, current_csv)
    if updated_csv is None:
        return control.exit_code()

    control.setSetting(setting_id, updated_csv)
    chosen_norms = source_utils.parse_release_group_set(updated_csv)
    if chosen_norms:
        other_csv = control.getSetting(other_setting_id) or ''
        other_kept = [
            g for g in source_utils.parse_release_groups(other_csv)
            if g.lower() not in chosen_norms
        ]
        control.setSetting(other_setting_id, source_utils.format_release_groups_csv(other_kept))

    control.notify(
        control.ADDON_NAME,
        f"{heading}: {updated_csv}" if updated_csv else f"Cleared {heading}",
    )
    return control.exit_code()
