# -*- coding: utf-8 -*-
"""Tools routes - System diagnostics, repair, network toggles, probes & debugging."""

import os
import time
import xml.etree.ElementTree as ET

from resources.lib.ui import control, database
from resources.lib.ui.router import Route, multi_route

__all__ = [
    'generate_diagnostics_report',
    'execute_system_repair',
    'DIAGNOSTICS_HUB',
    'SYSTEM_HEALTH_DIAGNOSTICS',
    'TOGGLE_IPV6',
    'TOGGLE_HTTP2',
    'UPDATE_NETWORK_STATUS',
    'PROBE_SETTINGS',
    'WEBPDB_TRACE',
    'UI_REVIEW_WINDOW',
]


def generate_diagnostics_report():
    lines = []
    lines.append("=" * 64)
    lines.append(f"  {control.ADDON_NAME} System Health & Diagnostics Report")
    lines.append(f"  Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 64)
    lines.append("")

    # 1. System & Environment
    lines.append("[1] System Environment")
    lines.append(f"  • Platform:        {control.sys.platform}")
    lines.append(f"  • Python Version:  {control.sys.version.split()[0]}")
    lines.append(f"  • Kodi Version:    {control.kodi_version}")
    lines.append(f"  • Addon Version:   v{control.ADDON_VERSION}")
    import sqlite3
    lines.append(f"  • SQLite Version:  {sqlite3.sqlite_version}")
    lines.append(f"  • Low-RAM Mode:    {'YES' if control.is_low_memory() else 'NO'}")
    is_32 = control.is_32bit_process()
    mem_stats = control.get_process_memory_mb()
    wm_mb = control.getInt('general.memory_watermark_mb', default=900) or 900
    pressure_active = control.getGlobalProp('kanso.memory_pressure') == 'true'
    if mem_stats:
        lines.append(
            f"  • Process Memory:  VmRSS {mem_stats['rss_mb']:.1f} MB / VmSize {mem_stats['vmsize_mb']:.1f} MB "
            f"(32-bit={'YES' if is_32 else 'NO'}, Watermark={wm_mb} MB, Pressure={'ACTIVE' if pressure_active else 'NORMAL'})"
        )
    else:
        lines.append(f"  • Process Memory:  Unavailable on host (32-bit={'YES' if is_32 else 'NO'}, Watermark={wm_mb} MB)")

    try:
        fc_resp = control.jsonrpc({'jsonrpc': '2.0', 'method': 'Settings.GetSettingValue', 'params': {'setting': 'filecache.memorysize'}, 'id': 1})
        fc_val = (fc_resp or {}).get('result', {}).get('value')
        if isinstance(fc_val, (int, float)):
            # Kodi filecache.memorysize can be MB (Kodi 21/22 GUI) or bytes depending on schema
            fc_mb = (fc_val / (1024.0 * 1024.0)) if fc_val > 4096 else float(fc_val)
            lines.append(f"  • Kodi File Cache: {fc_mb:.0f} MB")
            if is_32 and fc_mb > 128:
                lines.append(
                    f"  ! [WARNING] filecache.memorysize={fc_mb:.0f} MB > 128 MB on 32-bit ARM risks std::bad_alloc OOM (C-37). Lower Kodi Video Cache to <= 128 MB."
                )
    except Exception:
        pass
    lines.append("")

    # 2. Debrid Services
    lines.append("[2] Debrid Cloud Providers")
    debrid_keys = [
        ('Real-Debrid', 'realdebrid.token'),
        ('TorBox', 'torbox.token'),
        ('Premiumize', 'premiumize.token'),
        ('AllDebrid', 'alldebrid.token'),
        ('Debrid-Link', 'debridlink.token'),
        ('EasyDebrid', 'easydebrid.token'),
        ('Easynews', 'easynews.user'),
    ]
    for d_name, s_key in debrid_keys:
        token_val = control.getSetting(s_key)
        clean_name = d_name.lower().replace("-", "").replace(" ", "")
        setting_key = 'provider.easynews' if clean_name == 'easynews' else f'{clean_name}.enabled'
        enabled = control.getBool(setting_key, default=True)
        status_str = "AUTHENTICATED" if token_val else "UNCONFIGURED"
        lines.append(f"  • {d_name:<14}: {status_str} (Enabled: {'YES' if enabled else 'NO'})")
    lines.append("")

    # 3. Watchlist Accounts
    lines.append("[3] Watchlist Services")
    watchlist_services = [
        ('Simkl', 'simkl.token', 'simkl.username'),
        ('AniList', 'anilist.token', 'anilist.username'),
        ('MyAnimeList', 'mal.token', 'mal.username'),
        ('Kitsu', 'kitsu.token', 'kitsu.username'),
    ]
    for wl_name, tok_key, usr_key in watchlist_services:
        token_val = control.getSetting(tok_key)
        uname = control.getSetting(usr_key) or '(no username)'
        status_str = f"AUTHENTICATED as {uname}" if token_val else "UNCONFIGURED"
        lines.append(f"  • {wl_name:<14}: {status_str}")
    lines.append("")

    # 4. Database Integrity & Storage
    lines.append("[4] SQLite Databases & Storage")
    dbs = [
        ('Cache Database', getattr(control, 'cacheFile', None)),
        ('Sync Database', getattr(control, 'malSyncDB', None)),
        ('Search History', getattr(control, 'searchHistoryDB', None)),
        ('ID Mappings', getattr(control, 'mappingDB', None)),
        ('Correlated Metadata', getattr(control, 'metadataDB', None)),
        ('Static Info Dictionary', getattr(control, 'infoDB', None)),
    ]
    for db_label, db_file in dbs:
        if not db_file or not os.path.exists(db_file):
            lines.append(f"  • {db_label:<16}: NOT FOUND / UNINITIALIZED")
            continue
        try:
            size_mb = os.path.getsize(db_file) / (1024 * 1024)
            wal_file = db_file + '-wal'
            wal_mb = (os.path.getsize(wal_file) / (1024 * 1024)) if os.path.exists(wal_file) else 0.0
            with database.SQL(db_file, is_readonly=True) as cur:
                cur.execute("PRAGMA integrity_check(1)")
                res = cur.fetchone()
                status = "OK" if res and list(res.values())[0] == 'ok' else "INTEGRITY ERROR"
            extra_info = ""
            if db_label == 'ID Mappings':
                mmeta = database.get_mappings_metadata()
                if mmeta.get('row_count'):
                    age_tag = ""
                    if mmeta.get('last_updated'):
                        age_days = max(0, int((time.time() - mmeta['last_updated']) / 86400))
                        stale = " [STALE >14d]" if age_days > 14 else ""
                        age_tag = f", Age: {age_days}d{stale}"
                    extra_info = f" | Rows: {mmeta['row_count']:,}, Rules: {mmeta.get('rule_count', 0):,}"
                    if mmeta.get('alias_count'):
                        extra_info += f", Aliases: {mmeta['alias_count']:,}"
                    if mmeta.get('franchise_link_count'):
                        extra_info += f", Franchise: {mmeta['franchise_link_count']:,}"
                    extra_info += age_tag
            elif db_label == 'Correlated Metadata':
                cmeta = database.get_metadata_db_info()
                if cmeta.get('row_count'):
                    extra_info = f" | Rows: {cmeta['row_count']:,}, Aliases: {cmeta.get('alias_count', 0):,}"
                    if cmeta.get('synopsis_count'):
                        extra_info += f", Synopses: {cmeta['synopsis_count']:,}"
                    if cmeta.get('external_id_count'):
                        extra_info += f", ExtIDs: {cmeta['external_id_count']:,}"
            lines.append(f"  • {db_label:<20}: {status} | Size: {size_mb:.2f} MB (WAL: {wal_mb:.2f} MB){extra_info}")
        except Exception as e:
            lines.append(f"  • {db_label:<16}: ERROR ({e})")
    lines.append("")

    # 5. Scrapers, Circuit Breakers & FlareSolverr
    lines.append("[5] Scraper Circuit Breakers & Domains")
    from resources.lib.pages import circuit_breaker
    from resources.lib.ui import domains, client
    fs_enabled = control.getBool('fs_enable')
    fs_url = (control.getSetting('fs_url') or 'http://localhost:8191/v1').strip()
    if fs_enabled:
        try:
            fs_base = fs_url[:-3] if fs_url.endswith('/v1') else fs_url
            fs_resp = client.get(fs_base, timeout=2.0)
            fs_health = f"ONLINE (HTTP {fs_resp.status_code})" if fs_resp and fs_resp.status_code else "UNREACHABLE"
        except Exception as e:
            fs_health = f"UNREACHABLE ({e})"
    else:
        fs_health = "DISABLED"
    lines.append(f"  • {'flaresolverr':<16}: {fs_health:<16} | URL: {fs_url}")

    all_scrapers = [
        'seadex', 'nyaa', 'animetosho', 'tsukihime', 'torrentio', 'nekobt', 'bitsearch', 'piratebay',
        'hianime', 'animepahe', 'anikoto', 'watchnixtoons2',
    ]
    snap = circuit_breaker.get_snapshot() if hasattr(circuit_breaker, 'get_snapshot') else {}
    for sc in all_scrapers:
        tripped = circuit_breaker.is_tripped(sc)
        domain = domains.get_domain(sc) if hasattr(domains, 'get_domain') else 'default'
        sc_info = snap.get(sc) if isinstance(snap.get(sc), dict) else {}
        rem = int(sc_info.get('remaining_s', 0) or 0)
        state = f"OPEN ({rem}s)" if tripped and rem > 0 else ("OPEN (TRIPPED)" if tripped else "CLOSED (HEALTHY)")
        lines.append(f"  • {sc:<16}: {state:<16} | Mirror: {domain}")

    failed_mirrors = domains.get_failed_mirrors() if hasattr(domains, 'get_failed_mirrors') else {}
    if failed_mirrors:
        lines.append("  • Mirror Cooldowns:")
        for m_url, rem_s in sorted(failed_mirrors.items()):
            lines.append(f"      - {m_url}: {rem_s}s remaining")

    lines.append("")
    lines.append("[6] Mid-Stream Failover & Debrid CDN Health")
    debrid_entries = {
        k: v for k, v in snap.items()
        if isinstance(v, dict) and v.get('category') == 'debrid'
    }
    if not debrid_entries:
        lines.append("  • All Debrid/CDN stream hosts : HEALTHY (0 tripped)")
    else:
        for host, info in sorted(debrid_entries.items()):
            lines.append(
                f"  • {host:<28}: {info.get('state', 'CLOSED'):<10} | "
                f"Failures: {info.get('failures', 0)} | Cooldown: {info.get('remaining_s', 0)}s"
            )

    lines.append("")
    lines.append("=" * 64)
    lines.append("  End of Diagnostics Report")
    lines.append("=" * 64)
    return "\n".join(lines)


def execute_system_repair():
    progress = control.progressDialog
    progress.create(control.ADDON_NAME, "Executing Kanso System Repair...")
    try:
        progress.update(20, "Checkpointing SQLite databases...")
        database.checkpoint_databases(truncate=True)

        progress.update(40, "Pruning expired cache items...")
        database.prune_expired_cache(max_age_days=7)

        progress.update(60, "Optimizing and vacuuming databases...")
        reclaimed = database.vacuum_all_databases()
        reclaimed_str = database._format_db_bytes(reclaimed)

        progress.update(80, "Resetting scraper circuit breakers...")
        from resources.lib.pages import circuit_breaker
        circuit_breaker.reset()

        progress.update(90, "Refreshing dynamic scraper domains...")
        from resources.lib.ui import domains
        domains.refresh_domains()

        progress.update(100, "Cleaning system memory...")
        control.clean_memory()
    finally:
        progress.close()

    control.notify(
        f"{control.ADDON_NAME}: Repair",
        f"Repair complete! Reclaimed {reclaimed_str}, databases flushed & circuits reset.",
        time=5000,
        sound=False
    )


@multi_route('diagnostics_hub', 'diagnostics_hub/*')
def DIAGNOSTICS_HUB(payload, params):
    """Open the dedicated Settings-style Diagnostics, Health & Maintenance Center modal."""
    from resources.lib.windows.diagnostics_hub import open_diagnostics_hub

    params = params or {}
    cat = (payload or '').strip('/').split('/')[0] if payload else ''
    if not cat:
        cat = str(params.get('category') or 'overview').strip()
    open_diagnostics_hub(initial_category=cat)
    return control.exit_code()


@Route('system_health_diagnostics')
def SYSTEM_HEALTH_DIAGNOSTICS(payload, params):
    params = params or {}
    if str(params.get('legacy', '')).lower() != 'true':
        from resources.lib.windows.diagnostics_hub import open_diagnostics_hub
        open_diagnostics_hub(initial_category='overview')
        return control.exit_code()
    choice = control.select_dialog(
        f"{control.ADDON_NAME}: System Health & Diagnostics",
        [
            "[Diagnostics] View Comprehensive Diagnostics Report",
            "[Repair] Execute 1-Click System Repair & Maintenance"
        ]
    )
    if choice == 0:
        report = generate_diagnostics_report()
        control.textviewer_dialog('Kanso System Health & Diagnostics', report)
    elif choice == 1:
        execute_system_repair()
    return control.exit_code()


def _get_advancedsettings_status(element_name):
    """Helper function to get current status of advancedsettings.xml elements"""
    try:
        if os.path.exists(control.kodi_advancedsettings_path):
            tree = ET.parse(control.kodi_advancedsettings_path)
            root = tree.getroot()
            element = root.find(element_name)
            if element is not None:
                return element.text.lower() == 'true'
        return False  # Default to false if not found or file doesn't exist
    except Exception:
        return False


def _update_network_status():
    """Update the status settings to reflect current advancedsettings.xml state"""
    ipv6_disabled = _get_advancedsettings_status('disableipv6')
    http2_disabled = _get_advancedsettings_status('disablehttp2')

    control.setSetting('ipv6.status', 'Disabled' if ipv6_disabled else 'Enabled')
    control.setSetting('http2.status', 'Disabled' if http2_disabled else 'Enabled')


@Route('toggle_ipv6')
def TOGGLE_IPV6(payload, params):
    """Toggle IPv6 setting in Kodi's advancedsettings.xml"""
    try:
        if os.path.exists(control.kodi_advancedsettings_path):
            tree = ET.parse(control.kodi_advancedsettings_path)
            root = tree.getroot()
        else:
            root = ET.Element('advancedsettings')
            tree = ET.ElementTree(root)

        disableipv6_elem = root.find('disableipv6')
        if disableipv6_elem is None:
            disableipv6_elem = ET.SubElement(root, 'disableipv6')
            disableipv6_elem.text = 'false'

        current_value = disableipv6_elem.text.lower() == 'true'
        new_value = not current_value
        disableipv6_elem.text = 'true' if new_value else 'false'

        tree.write(control.kodi_advancedsettings_path, encoding='utf-8', xml_declaration=True)
        _update_network_status()

        status = "disabled" if new_value else "enabled"
        control.notify(
            title=control.ADDON_NAME,
            text=f"IPv6 {status}. Please restart Kodi for changes to take effect.",
            time=5000
        )

    except Exception as e:
        control.notify(
            title=control.ADDON_NAME,
            text=f"Error toggling IPv6 setting: {str(e)}",
            time=5000
        )
        control.log(f"Error in TOGGLE_IPV6: {str(e)}", level='error')


@Route('toggle_http2')
def TOGGLE_HTTP2(payload, params):
    """Toggle HTTP/2 setting in Kodi's advancedsettings.xml"""
    try:
        if os.path.exists(control.kodi_advancedsettings_path):
            tree = ET.parse(control.kodi_advancedsettings_path)
            root = tree.getroot()
        else:
            root = ET.Element('advancedsettings')
            tree = ET.ElementTree(root)

        disablehttp2_elem = root.find('disablehttp2')
        if disablehttp2_elem is None:
            disablehttp2_elem = ET.SubElement(root, 'disablehttp2')
            disablehttp2_elem.text = 'false'

        current_value = disablehttp2_elem.text.lower() == 'true'
        new_value = not current_value
        disablehttp2_elem.text = 'true' if new_value else 'false'

        tree.write(control.kodi_advancedsettings_path, encoding='utf-8', xml_declaration=True)
        _update_network_status()

        status = "disabled" if new_value else "enabled"
        control.notify(
            title=control.ADDON_NAME,
            text=f"HTTP/2 {status}. Please restart Kodi for changes to take effect.",
            time=5000
        )

    except Exception as e:
        control.notify(
            title=control.ADDON_NAME,
            text=f"Error toggling HTTP/2 setting: {str(e)}",
            time=5000
        )
        control.log(f"Error in TOGGLE_HTTP2: {str(e)}", level='error')


@Route('update_network_status')
def UPDATE_NETWORK_STATUS(payload, params):
    """Update network status settings when settings are opened"""
    _update_network_status()


@Route('probe_settings')
def PROBE_SETTINGS(payload, params):
    """Probe and verify all declared settings and localization strings in Kodi runtime."""
    try:
        import json
        import sys
        import xbmcaddon
        import xbmcplugin

        addon_pairs = [(control.ADDON_ID, control.ADDON_PATH)]
        if control.SERVICE_ADDON_PATH and os.path.isdir(control.SERVICE_ADDON_PATH):
            addon_pairs.append((control.SERVICE_ADDON_ID, control.SERVICE_ADDON_PATH))
        if getattr(control, 'SUBTITLE_ADDON_PATH', '') and os.path.isdir(control.SUBTITLE_ADDON_PATH):
            addon_pairs.append((control.SUBTITLE_ADDON_ID, control.SUBTITLE_ADDON_PATH))
        if getattr(control, 'SCRAPER_ADDON_PATH', '') and os.path.isdir(control.SCRAPER_ADDON_PATH):
            addon_pairs.append((control.SCRAPER_ADDON_ID, control.SCRAPER_ADDON_PATH))

        settings = []
        errors = []
        success_count = 0
        for target_aid, target_path in addon_pairs:
            settings_xml = os.path.join(target_path, 'resources', 'settings.xml')
            if not os.path.isfile(settings_xml):
                continue
            tree = ET.parse(settings_xml)
            settings_elements = [(e.attrib.get('id'), e.attrib.get('type')) for e in tree.findall('.//setting') if e.attrib.get('id')]
            settings.extend(s[0] for s in settings_elements)

            target_addon = xbmcaddon.Addon(target_aid)
            kodi_settings = None
            if hasattr(target_addon, 'getSettings'):
                try:
                    kodi_settings = target_addon.getSettings()
                except Exception as e:
                    errors.append(f"{target_aid}.getSettings() exception: {e}")

            for sid, stype in settings_elements:
                try:
                    if stype == 'action':
                        val = True
                    elif stype == 'boolean':
                        val = target_addon.getSettingBool(sid) if hasattr(target_addon, 'getSettingBool') else control.getBool(sid)
                    elif stype == 'integer':
                        val = target_addon.getSettingInt(sid) if hasattr(target_addon, 'getSettingInt') else control.getInt(sid)
                    elif stype == 'number':
                        val = target_addon.getSettingNumber(sid) if hasattr(target_addon, 'getSettingNumber') else control.getStr(sid)
                    elif stype in ('list[string]', 'list[String]'):
                        if kodi_settings and hasattr(kodi_settings, 'getStringList'):
                            val = kodi_settings.getStringList(sid)
                        else:
                            val = control.getStringList(sid)
                    else:
                        val = target_addon.getSettingString(sid) if hasattr(target_addon, 'getSettingString') else control.getStr(sid)
                    success_count += 1
                except Exception as e:
                    errors.append(f"getSetting({target_aid}:{sid}, type={stype}): {e}")

        addon = xbmcaddon.Addon(control.ADDON_ID)

        # Sample localized strings across #30000-#30999
        strings_verified = 0
        for sid in range(30000, 31000):
            try:
                text = addon.getLocalizedString(sid)
                if text:
                    strings_verified += 1
            except Exception as e:
                errors.append(f"getLocalizedString({sid}): {e}")

        result = {
            "ok": len(errors) == 0,
            "settings_count": len(settings),
            "settings_read": success_count,
            "strings_verified": strings_verified,
            "has_kodi_settings_obj": kodi_settings is not None,
            "errors": errors,
        }
        out_path = os.path.join(control.dataPath, 'settings_probe.json')
        try:
            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2)
        except Exception as e:
            control.log(f"Failed to write settings probe result: {e}", level='error')
    finally:
        try:
            import xbmcplugin
            import sys
            handle = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
            if handle >= 0:
                xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
        except Exception:
            pass


@Route('webpdb_trace')
def WEBPDB_TRACE(payload, params):
    """Trigger an interactive Web-PDB debugging session on the configured port (default 5566)."""
    port = params.get('port') if isinstance(params, dict) else None
    target_port = control.get_webpdb_port(port)
    # Complete directory transaction before blocking on Web-PDB so GetDirectory never times out
    control.end_directory(succeeded=True, cacheToDisc=False)
    if control.is_webpdb_port_in_use(target_port):
        control.notify(control.ADDON_NAME, f"Web-PDB already active on port {target_port}")
        return control.exit_code()
    ok = control.start_webpdb_trace(port=target_port)
    if not ok:
        control.notify(control.ADDON_NAME, "Web-PDB (script.module.web-pdb) is not available.")
    return control.exit_code()


@Route('ui_review_window/*')
def UI_REVIEW_WINDOW(payload, params):
    """Debug route for headless UI/UX screenshot harness to render any custom WindowXML with mock data."""
    target = payload.strip('/')
    control.end_directory(succeeded=True, cacheToDisc=False)
    if target == 'diagnostics_hub':
        from resources.lib.windows.diagnostics_hub import open_diagnostics_hub
        open_diagnostics_hub(initial_category=str((params or {}).get('category') or 'overview'), ui_review=True)
    elif target == 'wlf_auth_anilist':
        from resources.lib.windows import wlf_auth
        dlg = wlf_auth.WatchlistFlavorAuth('wlf_auth_anilist.xml', control.ADDON_PATH, flavor='anilist')
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'wlf_auth_mal':
        from resources.lib.windows import wlf_auth
        dlg = wlf_auth.WatchlistFlavorAuth('wlf_auth_mal.xml', control.ADDON_PATH, flavor='mal')
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target in ('source_select', 'source_select_alt'):
        from resources.lib.windows.source_select import SourceSelect
        xml_name = f'{target}.xml'
        mock_sources = [
            {'release_title': '[SubsPlease] Sousou no Frieren - 01 (1080p) [HEVC]', 'debrid_provider': 'realdebrid', 'quality': '1080p', 'info': 'HEVC | DUAL-AUDIO | HDR', 'size': '1.42 GB', 'seeders': '84', 'source': 'torrent', 'provider': 'torrentio'},
            {'release_title': '[Erai-raws] Sousou no Frieren - 01 [4K 2160p] [AV1]', 'debrid_provider': 'premiumize', 'quality': '4K', 'info': 'AV1 | MULTI-SUB | 10-BIT', 'size': '3.15 GB', 'seeders': '42', 'source': 'torrent', 'provider': 'nyaa'},
            {'release_title': 'Sousou.no.Frieren.S01E01.720p.WEB-DL.AAC2.0', 'debrid_provider': 'alldebrid', 'quality': '720p', 'info': 'AVC | SUB | 2.0', 'size': '450 MB', 'seeders': '18', 'source': 'hoster', 'provider': 'gogo'},
        ]
        action_args = {'mal_id': '52991', 'episode': '1'}
        dlg = SourceSelect(xml_name, control.ADDON_PATH, actionArgs=action_args, sources=mock_sources)
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'download_manager':
        from resources.lib.windows.download_manager import DownloadManager
        dlg = DownloadManager('download_manager.xml', control.ADDON_PATH)
        dlg.mock_downloads = [
            {
                'hash': 'dl-1',
                'filename': '[SubsPlease] Sousou no Frieren - 01 (1080p) [HEVC].mkv',
                'status': 'Downloading',
                'progress': 68,
                'speed': '14.2 MB/s',
                'eta': '00:01:12',
                'downloaded': '965.6 MB',
                'filesize': '1.42 GB',
            },
            {
                'hash': 'dl-2',
                'filename': '[Erai-raws] Sousou no Frieren - 02 [4K 2160p] [AV1].mkv',
                'status': 'Completed',
                'progress': 100,
                'speed': '0 B/s',
                'eta': '00:00:00',
                'downloaded': '3.15 GB',
                'filesize': '3.15 GB',
            },
        ]
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target in ('get_sources', 'get_sources_alt'):
        from resources.lib.windows.get_sources_window import GetSources
        xml_name = f'{target}.xml'
        action_args = {'mal_id': '52991', 'episode': '1', 'silent': False, 'ui_review': True}
        dlg = GetSources(xml_name, control.ADDON_PATH, actionArgs=action_args)
        dlg.setProperty('process_started', 'true')
        dlg.setProperty('progress', '65')
        dlg.setProperty('remaining_providers_count', '2')
        dlg.setProperty('remaining_providers_list', 'NYAA | HIANIME')
        dlg.setProperty('total_torrents', '14')
        dlg.setProperty('cached_torrents', '10')
        dlg.setProperty('uncached_torrents', '4')
        dlg.setProperty('hoster_sources', '3')
        dlg.setProperty('embed_sources', '6')
        dlg.setProperty('cloud_sources', '1')
        dlg.setProperty('local_sources', '0')
        dlg.setProperty('total_sources', '24')
        dlg.setProperty('4k_sources', '2')
        dlg.setProperty('1080p_sources', '8')
        dlg.setProperty('720p_sources', '4')
        dlg.setProperty('sd_sources', '0')
        dlg.setProperty('eq_sources', '0')
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target in ('resolver', 'resolver_alt'):
        from resources.lib.windows.resolver import Resolver
        xml_name = f'{target}.xml'
        action_args = {'mal_id': '52991', 'episode': '1', 'ui_review': True}
        dlg = Resolver(xml_name, control.ADDON_PATH, actionArgs=action_args, source_select=True)
        dlg.setProperty('release_title', '[SubsPlease] Sousou no Frieren - 01 (1080p) [HEVC]')
        dlg.setProperty('debrid_provider', 'Real-Debrid')
        dlg.setProperty('source_provider', 'Torrentio')
        dlg.setProperty('source_resolution', '1080p')
        dlg.setProperty('source_info', 'HEVC | DUAL-AUDIO | HDR')
        dlg.setProperty('source_type', 'cached_torrent')
        dlg.setProperty('notification_text', 'Resolving source link via Real-Debrid...')
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'still_watching':
        from resources.lib.windows.still_watching import StillWatchingXML
        dlg = StillWatchingXML('still_watching.xml', control.ADDON_PATH, actionArgs={'title': 'Sousou no Frieren', 'timeout': 30, 'ui_review': True})
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'textviewer_reviews':
        from resources.lib.windows.textviewer import TextViewerXML
        dlg = TextViewerXML(
            'textviewer_1.xml',
            control.ADDON_PATH,
            heading='Review by AnimeFan99',
            instructions_text=(
                "By: AnimeFan99 | Score: 10/10 | Recommended | 2024-03-22\n"
                "Reactions - Nice: 45 | Love it: 112 | Well Written: 89\n"
                "------------------------------------------------------------\n\n"
                "Sousou no Frieren is a masterclass in pacing, character development, and atmospheric storytelling.\n"
                "The emotional weight carried by Frieren's memories makes every journey deeply profound.\n"
                "Animation by Madhouse is pristine, and the musical score by Evan Call is simply unforgettable."
            ),
        )
        try:
            dlg.run()
        finally:
            del dlg
    elif target == 'playing_next_default':
        from resources.lib.windows.playing_next import PlayingNext
        thumb_path = os.path.join(control.ADDON_PATH, 'fanart.png')
        dlg = PlayingNext('playing_next_default.xml', control.ADDON_PATH, actionArgs={
            'item_type': 'playing_next',
            'tvshowtitle': 'Sousou no Frieren',
            'title': "2. It Didn't Have to Be Magic...",
            'thumb': thumb_path,
            'skipoutro_end': 1420,
            'ui_review': True,
        })
        dlg.duration = 25
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'skip_intro_default':
        from resources.lib.windows.skip_intro import SkipIntro
        dlg = SkipIntro('skip_intro_default.xml', control.ADDON_PATH, actionArgs={'skipintro_end': 90, 'skipintro_aniskip': True, 'ui_review': True})
        try:
            dlg.doModal()
        finally:
            del dlg
    elif target == 'skip_outro_default':
        from resources.lib.windows.playing_next import PlayingNext
        thumb_path = os.path.join(control.ADDON_PATH, 'fanart.png')
        dlg = PlayingNext('skip_outro_default.xml', control.ADDON_PATH, actionArgs={
            'item_type': 'playing_next',
            'tvshowtitle': 'Sousou no Frieren',
            'title': "2. It Didn't Have to Be Magic...",
            'thumb': thumb_path,
            'skipoutro_end': 1420,
            'ui_review': True,
        })
        dlg.duration = 25
        try:
            dlg.doModal()
        finally:
            del dlg
    return control.exit_code()
