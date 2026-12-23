# -*- coding: utf-8 -*-
"""
    Kanso Add-on

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""

import sys
import time

_t_entry = time.perf_counter()

from resources.lib.ui import control
from resources.lib.ui.router import (
    emit_route_metric,
    ensure_route_loaded,
    get_last_matched_route,
    router_process,
    set_lazy_dispatch,
)


if __name__ == "__main__":
    try:
        control.init_session()
        control.reset_route_timing()
        plugin_url = control.get_plugin_url(sys.argv[0])
        plugin_params = control.get_plugin_params(sys.argv[2])
        set_lazy_dispatch(True)
        ensure_route_loaded(plugin_url)
        _t_after_init = time.perf_counter()
        _init_ms = int(round((_t_after_init - _t_entry) * 1000))
        _route_key = plugin_url.strip('/').split('/')[0] if plugin_url else ''
        _no_delay_routes = (
            'open_settings', 'open_service_settings', 'open_subtitle_service_settings',
            'open_scraper_service_settings',
            'open_subtitle_settings', 'set_kodi_subtitle_service',
            'clear_cache', 'clear_history', 'change_log', 'instructions',
            'diagnostics_hub', 'system_health_diagnostics', 'backup_settings', 'restore_settings',
            'webpdb_trace', 'set_settings', 'probe_settings', 'setup_wizard', 'menu_order',
            'series_profile', 'manual_subtitles', 'scene_markers', 'watchlist_drift_audit',
            'source_filter', 'wlf_auth', 'play', 'play_movie', 'play_latest',
            'rescrape_play', 'force_play', 'toggleLanguageInvoker', 'deeplink',
        )
        _is_visible = control.is_addon_visible()
        _has_modal = control.has_active_modal_dialog()
        if control.is_interactive_video_nav():
            _route_ctx = 'interactive'
        elif _has_modal:
            _route_ctx = 'modal'
        elif not _is_visible:
            _route_ctx = 'widget'
        else:
            _route_ctx = 'bg'
        _delay_ms = 0
        if (
            not _is_visible
            and _route_key not in _no_delay_routes
            and not _has_modal
            and not control.xbmc.getCondVisibility('Window.IsActive(addonsettings)')
            and not control.xbmc.getCondVisibility('Window.IsActive(skinsettings)')
            and not control.xbmc.getCondVisibility('Window.IsActive(selectdialog)')
        ):
            widget_delay = control.getInt('widgets.delay') or 0
            if widget_delay > 0:
                _t_delay = time.perf_counter()
                control.sleep(widget_delay)
                _delay_ms = int(round((time.perf_counter() - _t_delay) * 1000))
        _t_route_start = time.perf_counter()
        _route_ok = True
        try:
            if control.getSetting('kanso.version') != control.ADDON_VERSION:
                try:
                    from resources.lib.ui.database_sync import SyncDatabase
                    SyncDatabase._migrate_legacy_watchlist_menu()
                    SyncDatabase._migrate_discover_and_year_season_menu()
                    control.clearSettingsCache()
                except Exception as _mig_err:
                    control.log(f'Menu upgrade migration skipped: {_mig_err}', 'warning')
            webpdb_enabled = control.getBool('webpdb.enabled')
            if webpdb_enabled and plugin_url.strip('/') != 'webpdb_trace':
                if control.getInt('webpdb.mode') == 1:
                    control.start_webpdb_trace()
                    router_process(plugin_url, plugin_params)
                else:
                    with control.webpdb_post_mortem_context():
                        router_process(plugin_url, plugin_params)
            else:
                router_process(plugin_url, plugin_params)
        except Exception as e:
            _route_ok = False
            _err_msg = str(e).lower()
            if isinstance(e, RuntimeError) and (
                'unknown addon id' in _err_msg
                or 'not registered in addonmanager' in _err_msg
            ):
                control.log(f'Transient addon hot-update race during router_process: {e}', 'warning')
            else:
                control.log(f'Unhandled exception in router_process: {e}', 'error')
            try:
                import xbmcplugin
                handle = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
                if handle >= 0:
                    xbmcplugin.endOfDirectory(handle, succeeded=False)
            except Exception:
                pass
        else:
            # Show changelog modal after the root (or interactive top-level menu) directory invoker finishes if version changed.
            # Ignore benign Kodi/skin launch query params (?content_type=video from <provides>video</provides>, ?reload=...).
            _benign_root_params = ('content_type', 'reload')
            _non_benign_params = {
                k: v for k, v in (plugin_params or {}).items()
                if k not in _benign_root_params
            }
            is_root = (
                plugin_url in ('', '/', f'plugin://{control.ADDON_ID}/', f'plugin://{control.ADDON_ID}')
                and not _non_benign_params
            )
            _top_level_menus = (
                'movies', 'tv_shows', 'tv_shorts', 'specials', 'ovas', 'onas', 'music',
                'watchlist', 'tools', 'search_history',
            )
            is_interactive_entry = is_root or (
                _route_key in _top_level_menus and control.is_interactive_video_nav()
            )
            current_ver = control.ADDON_VERSION
            saved_ver = control.getSetting('changelog.version') or control.getSetting('version')
            if is_interactive_entry and current_ver != saved_ver:
                show_cl = control.getInt('showchangelog')
                if show_cl != 0:
                    control.setSetting('changelog.version', current_ver)
                    control.setSetting('version', current_ver)
                    control.setSetting('kanso.version', current_ver)
                    control.log(f'ChangeLog: auto-show disabled (showchangelog={show_cl}), marked v{current_ver} seen', 'info')
                elif (
                    control.is_addon_visible()
                    and not control.has_active_modal_dialog()
                    and not control.xbmc.getCondVisibility('Window.IsActive(skinsettings)')
                    and not control.xbmc.Player().isPlaying()
                ):
                    control.setSetting('changelog.version', current_ver)
                    control.setSetting('version', current_ver)
                    control.setSetting('kanso.version', current_ver)
                    control.log(f'ChangeLog: auto-dispatching for v{current_ver} (prev={saved_ver}, route={plugin_url!r})', 'info')
                    control.xbmc.executebuiltin(f'RunPlugin(plugin://{control.ADDON_ID}/change_log)')
            elif is_root and control.getSetting('kanso.version') != current_ver:
                control.setSetting('changelog.version', current_ver)
                control.setSetting('version', current_ver)
                control.setSetting('kanso.version', current_ver)
        finally:
            try:
                _t_route_end = time.perf_counter()
                emit_route_metric(
                    plugin_url,
                    init_ms=_init_ms,
                    delay_ms=_delay_ms,
                    route_ms=int(round((_t_route_end - _t_route_start) * 1000)),
                    total_ms=int(round((_t_route_end - _t_entry) * 1000)),
                    ok=_route_ok,
                    ctx=_route_ctx,
                    draw_stats=control.get_route_timing(),
                    matched_route=get_last_matched_route(),
                )
            except Exception:
                pass

        control.log(f'Finished Running: {plugin_url=} {plugin_params=}')
    finally:
        set_lazy_dispatch(False)
        try:
            if control.is_32bit_process():
                control.enforce_memory_watermark(context='route_cleanup')
        except Exception:
            pass
        control.cleanup()
