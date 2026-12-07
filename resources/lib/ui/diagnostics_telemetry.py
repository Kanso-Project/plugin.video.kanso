# -*- coding: utf-8 -*-
"""Unified Diagnostics, Health & Maintenance Telemetry Collector.

Pure-Python telemetry aggregator (zero xbmcgui coupling) powering both the
Settings-style DiagnosticsHubDialog and text diagnostic reports.

Default snapshot collection stays strictly local (< 50 ms on ARM) without
blocking network probes or full PRAGMA integrity_check scans unless explicitly
requested by the user.
"""

import os
import sqlite3
import time
import xml.etree.ElementTree as ET

from resources.lib.ui import control, database

PRIMARY_SCRAPERS = (
    ('seadex', 'SeaDex', 'torrent', 'provider.seadex'),
    ('nyaa', 'Nyaa', 'torrent', 'provider.nyaa'),
    ('animetosho', 'AnimeTosho', 'torrent', 'provider.animetosho'),
    ('tsukihime', 'TsukiHime', 'torrent', 'provider.tsukihime'),
    ('torrentio', 'Torrentio', 'torrent', 'provider.torrentio'),
    ('nekobt', 'NekoBT', 'torrent', 'provider.nekobt'),
    ('bitsearch', 'Bitsearch', 'torrent', 'provider.bitsearch'),
    ('piratebay', 'ThePirateBay', 'torrent', 'provider.piratebay'),
    ('hianime', 'HiAnime', 'embed', 'provider.hianime'),
    ('animepahe', 'AnimePahe', 'embed', 'provider.animepahe'),
    ('anikoto', 'AniKoto', 'embed', 'provider.anikoto'),
    ('watchnixtoons2', 'WatchNixtoons2', 'embed', 'provider.watchnixtoons2'),
)

DEBRID_PROVIDERS = (
    ('Real-Debrid', 'realdebrid.token', 'realdebrid.enabled', 'realdebrid.expiry'),
    ('TorBox', 'torbox.token', 'torbox.enabled', ''),
    ('Premiumize', 'premiumize.token', 'premiumize.enabled', ''),
    ('AllDebrid', 'alldebrid.token', 'alldebrid.enabled', ''),
    ('Debrid-Link', 'debridlink.token', 'debridlink.enabled', 'debridlink.expiry'),
    ('EasyDebrid', 'easydebrid.token', 'easydebrid.enabled', ''),
    ('Easynews', 'easynews.user', 'provider.easynews', ''),
)

WATCHLIST_PROVIDERS = (
    ('anilist', 'AniList', 'anilist.token', 'anilist.username', ''),
    ('mal', 'MyAnimeList', 'mal.token', 'mal.username', 'mal.expiry'),
    ('kitsu', 'Kitsu', 'kitsu.token', 'kitsu.username', 'kitsu.expiry'),
    ('simkl', 'Simkl', 'simkl.token', 'simkl.username', ''),
)

CONFLICT_POLICY_NAMES = {
    0: 'Highest Progress Wins',
    1: 'Primary Tracker Wins',
    2: 'Latest Updated Timestamp Wins',
}


def format_relative_age(epoch_ts) -> str:
    """Format an epoch timestamp as a compact relative age string (e.g., '3m ago', '2h ago')."""
    try:
        ts = int(epoch_ts or 0)
    except (TypeError, ValueError):
        return 'never'
    if ts <= 0:
        return 'never'
    delta = max(0, int(time.time()) - ts)
    if delta < 60:
        return f"{delta}s ago"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


def _get_companion_version(addon_id, fallback_proxy=None):
    """Safely read installed version string for one of the 4 Kanso companion add-ons."""
    if fallback_proxy is not None:
        try:
            ver = fallback_proxy.getAddonInfo('version')
            if ver:
                return str(ver)
        except Exception:
            pass
    try:
        import xbmcaddon
        ver = xbmcaddon.Addon(addon_id).getAddonInfo('version')
        if ver:
            return str(ver)
    except Exception:
        pass
    return 'not installed'


def _read_advancedsettings_flag(element_name):
    """Return True if <element_name>true</element_name> exists in Kodi advancedsettings.xml."""
    try:
        adv_path = getattr(control, 'kodi_advancedsettings_path', '')
        if adv_path and os.path.exists(adv_path):
            root = ET.parse(adv_path).getroot()
            elem = root.find(element_name)
            if elem is not None and elem.text:
                return elem.text.strip().lower() == 'true'
    except Exception:
        pass
    return False


def _token_expiry_status(expiry_key):
    """Return ('valid'|'expiring'|'expired'|'n/a', remaining_s) for an integer OAuth expiry setting."""
    if not expiry_key:
        return 'n/a', None
    # All *.expiry keys in settings.xml are declared as type="integer"; use getInt() to avoid Kodi C++ Invalid setting type errors.
    exp_int = control.getInt(expiry_key, default=0)
    if exp_int <= 0:
        return 'n/a', None
    exp = float(exp_int)
    rem = int(exp - time.time())
    if rem <= 0:
        return 'expired', 0
    if rem <= 300:
        return 'expiring', rem
    return 'valid', rem


def _count_search_history_rows():
    """Return total search history rows across all format tables in search.db."""
    path = getattr(control, 'searchHistoryDB', None)
    if not path or not os.path.exists(path):
        return 0
    total = 0
    try:
        with database.SQL(path, is_readonly=True) as cur:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            tables = [r['name'] for r in (cur.fetchall() or [])]
            for tbl in tables:
                try:
                    cur.execute(f'SELECT COUNT(*) as c FROM "{tbl}"')
                    total += int((cur.fetchone() or {}).get('c', 0) or 0)
                except Exception:
                    continue
    except Exception:
        pass
    return total


def _count_watch_history_entries():
    """Return entry count in local watch_history.json."""
    path = getattr(control, 'watch_history_json', None)
    if not path or not os.path.exists(path):
        return 0
    try:
        with open(path, 'r', encoding='utf-8') as fp:
            data = control.loads_json(fp.read(), default={})
        if isinstance(data, dict) and isinstance(data.get('history'), list):
            return len(data['history'])
    except Exception:
        pass
    return 0


def _count_watchlist_cache_by_service():
    """Return dict of {service: row_count} from malSync.db watchlist_cache table."""
    counts = {}
    path = getattr(control, 'malSyncDB', None)
    if not path or not os.path.exists(path):
        return counts
    try:
        with database.SQL(path, is_readonly=True) as cur:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='watchlist_cache'")
            if not cur.fetchone():
                return counts
            cur.execute("SELECT service, COUNT(*) as c FROM watchlist_cache GROUP BY service")
            for row in (cur.fetchall() or []):
                svc = row.get('service')
                if svc:
                    counts[str(svc)] = int(row.get('c', 0) or 0)
    except Exception:
        pass
    return counts


def _count_series_overrides():
    """Return number of per-series playback override rows in malSync.db."""
    path = getattr(control, 'malSyncDB', None)
    if not path or not os.path.exists(path):
        return 0
    try:
        with database.SQL(path, is_readonly=True) as cur:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='series_overrides'")
            if not cur.fetchone():
                return 0
            cur.execute("SELECT COUNT(*) as c FROM series_overrides")
            return int((cur.fetchone() or {}).get('c', 0) or 0)
    except Exception:
        return 0


def probe_connectivity_and_solver():
    """Run live internet (TCP/443) and FlareSolverr HTTP health probes on demand."""
    from resources.lib.ui import client, domains

    internet_ok = False
    try:
        internet_ok = bool(domains.is_internet_available(timeout=2.0))
    except Exception:
        internet_ok = False

    fs_enabled = control.getBool('fs_enable')
    fs_url = (control.getSetting('fs_url') or 'http://localhost:8191/v1').strip()
    if not fs_enabled:
        fs_status = 'DISABLED'
        fs_ok = True
    else:
        try:
            fs_base = fs_url[:-3] if fs_url.endswith('/v1') else fs_url
            fs_resp = client.get(fs_base, timeout=2.0)
            if fs_resp and fs_resp.status_code:
                fs_status = f"ONLINE (HTTP {fs_resp.status_code})"
                fs_ok = fs_resp.status_code < 500
            else:
                fs_status = 'UNREACHABLE'
                fs_ok = False
        except Exception as e:
            fs_status = f"UNREACHABLE ({str(e)[:60]})"
            fs_ok = False

    return {
        'internet_ok': internet_ok,
        'flaresolverr_enabled': fs_enabled,
        'flaresolverr_url': fs_url,
        'flaresolverr_status': fs_status,
        'flaresolverr_ok': fs_ok,
    }


def collect_hub_snapshot(include_network=False, integrity_results=None, probe_results=None):
    """Collect a structured, fast (< 50 ms default) snapshot across all 6 Hub categories."""
    now_ts = int(time.time())
    issues = []

    # ── 1. System & Environment ──────────────────────────────────────────
    is_32 = bool(control.is_32bit_process()) if hasattr(control, 'is_32bit_process') else False
    mem_stats = control.get_process_memory_mb() if hasattr(control, 'get_process_memory_mb') else None
    wm_mb = control.getInt('general.memory_watermark_mb', default=900) or 900
    pressure_active = control.getGlobalProp('kanso.memory_pressure') == 'true'
    if pressure_active:
        issues.append(('warn', '32-bit memory pressure guard is active'))

    fc_mb = None
    fc_warning = False
    try:
        fc_resp = control.jsonrpc({
            'jsonrpc': '2.0',
            'method': 'Settings.GetSettingValue',
            'params': {'setting': 'filecache.memorysize'},
            'id': 1,
        })
        fc_val = (fc_resp or {}).get('result', {}).get('value')
        if isinstance(fc_val, (int, float)):
            fc_mb = (fc_val / (1024.0 * 1024.0)) if fc_val > 4096 else float(fc_val)
            if is_32 and fc_mb > 128:
                fc_warning = True
                issues.append(('warn', f'Kodi filecache.memorysize={fc_mb:.0f} MB > 128 MB on 32-bit ARM'))
    except Exception:
        pass

    addon_versions = {
        'plugin': str(getattr(control, 'ADDON_VERSION', '') or 'unknown'),
        'service': _get_companion_version(getattr(control, 'SERVICE_ADDON_ID', 'service.kanso'), getattr(control, 'SERVICE_ADDON', None)),
        'subtitles': _get_companion_version(getattr(control, 'SUBTITLE_ADDON_ID', 'service.subtitles.kanso'), getattr(control, 'SUBTITLE_ADDON', None)),
        'scraper': _get_companion_version(getattr(control, 'SCRAPER_ADDON_ID', 'service.scraper.kanso'), getattr(control, 'SCRAPER_ADDON', None)),
        'context': _get_companion_version(getattr(control, 'CONTEXT_ADDON_ID', 'context.kanso'), getattr(control, 'CONTEXT_ADDON', None)),
    }

    fs_enabled = control.getBool('fs_enable')
    fs_url = (control.getSetting('fs_url') or 'http://localhost:8191/v1').strip()
    net_probe = dict(probe_results) if isinstance(probe_results, dict) else None
    if include_network:
        net_probe = probe_connectivity_and_solver()
    if net_probe:
        fs_status = net_probe.get('flaresolverr_status', 'DISABLED')
        if net_probe.get('flaresolverr_enabled') and not net_probe.get('flaresolverr_ok'):
            issues.append(('warn', f"FlareSolverr unreachable ({fs_status})"))
        if net_probe.get('internet_ok') is False:
            issues.append(('danger', 'Internet connectivity probe failed'))
    else:
        fs_status = 'ENABLED (Not Probed)' if fs_enabled else 'DISABLED'

    ipv6_disabled = _read_advancedsettings_flag('disableipv6')
    http2_disabled = _read_advancedsettings_flag('disablehttp2')

    debrid_list = []
    for d_name, tok_key, en_key, exp_key in DEBRID_PROVIDERS:
        auth = bool(control.getSetting(tok_key))
        enabled = bool(control.getBool(en_key, default=True))
        exp_state, exp_rem = _token_expiry_status(exp_key) if auth else ('n/a', None)
        if auth and exp_state == 'expired':
            issues.append(('warn', f'{d_name} OAuth token expired'))
        debrid_list.append({
            'name': d_name,
            'authenticated': auth,
            'enabled': enabled,
            'expiry_state': exp_state,
            'expiry_rem_s': exp_rem,
        })

    system_section = {
        'platform': str(control.sys.platform),
        'python_version': str(control.sys.version.split()[0]),
        'kodi_version': str(getattr(control, 'kodi_version', '') or 'unknown'),
        'sqlite_version': str(sqlite3.sqlite_version),
        'addon_versions': addon_versions,
        'low_ram': bool(control.is_low_memory()),
        'is_32bit': is_32,
        'mem_stats': mem_stats,
        'watermark_mb': int(wm_mb),
        'memory_pressure': pressure_active,
        'filecache_mb': fc_mb,
        'filecache_warning': fc_warning,
        'ipv6_status': 'Disabled' if ipv6_disabled else 'Enabled',
        'http2_status': 'Disabled' if http2_disabled else 'Enabled',
        'flaresolverr_enabled': fs_enabled,
        'flaresolverr_url': fs_url,
        'flaresolverr_status': fs_status,
        'internet_ok': net_probe.get('internet_ok') if net_probe else None,
        'debrid_providers': debrid_list,
        'debrid_auth_count': sum(1 for d in debrid_list if d['authenticated']),
    }

    # ── 2. Scrapers, Hydrated Circuit Breakers & Mirrors ──────────────────
    from resources.lib.pages import circuit_breaker
    from resources.lib.ui import domains

    cb_snapshot = circuit_breaker.get_snapshot() if hasattr(circuit_breaker, 'get_snapshot') else {}
    failed_mirrors = domains.get_failed_mirrors() if hasattr(domains, 'get_failed_mirrors') else {}
    analytics_map = database.get_scraper_analytics_snapshot()
    cache_breakdown = database.get_cache_breakdown()

    scraper_rows = []
    tripped_count = 0
    half_open_count = 0
    live_p90_vals = []
    total_hits = 0
    total_live_denom = 0
    total_cache_hits = 0

    for sc_key, sc_label, sc_cat, sc_setting in PRIMARY_SCRAPERS:
        cb_info = cb_snapshot.get(sc_key) if isinstance(cb_snapshot.get(sc_key), dict) else {}
        cb_state = str(cb_info.get('state') or 'CLOSED')
        rem_s = int(cb_info.get('remaining_s', 0) or 0)
        failures = int(cb_info.get('failures', 0) or 0)
        trips = int(cb_info.get('trips', 0) or 0)
        if cb_state == 'OPEN' and rem_s > 0:
            tripped_count += 1
        elif cb_state == 'HALF_OPEN':
            half_open_count += 1

        domain_url = domains.get_domain(sc_key) if hasattr(domains, 'get_domain') else ''
        st = analytics_map.get(sc_key) or {}
        if st.get('p90_s') is not None:
            live_p90_vals.append(float(st['p90_s']))
        hits_n = int(st.get('hits', 0) or 0)
        empty_n = int(st.get('empty', 0) or 0)
        err_n = int(st.get('errors', 0) or 0)
        total_hits += hits_n
        total_live_denom += (hits_n + empty_n + err_n)
        total_cache_hits += int(st.get('cache_hits', 0) or 0)

        scraper_rows.append({
            'id': sc_key,
            'label': sc_label,
            'category': sc_cat,
            'enabled': bool(control.getBool(sc_setting, default=True)),
            'domain': str(domain_url or 'default'),
            'circuit_state': cb_state,
            'remaining_s': rem_s,
            'failures': failures,
            'trips': trips,
            'p50_s': st.get('p50_s'),
            'p90_s': st.get('p90_s'),
            'hit_rate_pct': st.get('hit_rate_pct'),
            'live_scans': int(st.get('live_scans', 0) or 0),
            'cache_hits': int(st.get('cache_hits', 0) or 0),
            'hits': hits_n,
            'empty': empty_n,
            'errors': err_n,
            'total_sources': int(st.get('total_sources', 0) or 0),
            'last_ts': int(st.get('last_ts', 0) or 0),
            'last_status': str(st.get('last_status') or ''),
            'last_error': str(st.get('last_error') or ''),
        })

    debrid_cdn_trips = {
        k: v for k, v in cb_snapshot.items()
        if isinstance(v, dict) and v.get('category') == 'debrid'
    }
    if tripped_count > 0:
        issues.append(('warn', f'{tripped_count} scraper circuit breaker(s) tripped'))
    if failed_mirrors:
        issues.append(('warn', f'{len(failed_mirrors)} scraper mirror(s) in cooldown'))
    if debrid_cdn_trips:
        issues.append(('warn', f'{len(debrid_cdn_trips)} Debrid CDN host(s) tripped'))

    avg_p90 = round(sum(live_p90_vals) / len(live_p90_vals), 2) if live_p90_vals else None
    overall_hit_rate = round((total_hits / total_live_denom) * 100.0, 1) if total_live_denom > 0 else None

    scrapers_section = {
        'scrapers': scraper_rows,
        'tripped_count': tripped_count,
        'half_open_count': half_open_count,
        'failed_mirrors': failed_mirrors,
        'failed_mirror_count': len(failed_mirrors),
        'debrid_cdn_trips': debrid_cdn_trips,
        'avg_p90_s': avg_p90,
        'overall_hit_rate_pct': overall_hit_rate,
        'total_live_scans': total_live_denom,
        'total_cache_hits': total_cache_hits,
        'hianime_mirrors': domains.get_hianime_mirrors() if hasattr(domains, 'get_hianime_mirrors') else [],
    }

    # ── 3. Databases & Storage (All 6 DBs) ───────────────────────────────
    db_telemetry = database.get_database_telemetry()
    mmeta = database.get_mappings_metadata() if hasattr(database, 'get_mappings_metadata') else {}
    cmeta = database.get_metadata_db_info() if hasattr(database, 'get_metadata_db_info') else {}
    map_age_days = None
    map_stale = False
    if mmeta and mmeta.get('last_updated'):
        map_age_days = max(0, int((now_ts - float(mmeta['last_updated'])) / 86400))
        map_stale = map_age_days > 14
        if map_stale:
            issues.append(('warn', f'ID Mappings DB is {map_age_days}d old (>14d stale)'))

    int_map = dict(integrity_results) if isinstance(integrity_results, dict) else {}
    integrity_errors = 0
    for db in db_telemetry['databases']:
        status = int_map.get(db['label'])
        db['integrity'] = status
        if status and str(status).lower() not in ('ok', 'not initialized'):
            integrity_errors += 1
        if db.get('error'):
            integrity_errors += 1
    if integrity_errors > 0:
        issues.append(('danger', f'{integrity_errors} database integrity/read error(s)'))

    databases_section = {
        'databases': db_telemetry['databases'],
        'total_bytes': db_telemetry['total_bytes'],
        'total_bytes_str': database._format_db_bytes(db_telemetry['total_bytes']),
        'total_rows': db_telemetry['total_rows'],
        'initialized_count': db_telemetry['initialized_count'],
        'total_count': db_telemetry['total_count'],
        'integrity_checked': bool(int_map),
        'integrity_errors': integrity_errors,
        'mappings_meta': mmeta or {},
        'mappings_age_days': map_age_days,
        'mappings_stale': map_stale,
        'metadata_meta': cmeta or {},
    }

    # ── 4. Watchlist Health, Sync Telemetry & Drift ──────────────────────
    from resources.lib.WatchlistFlavor import WatchlistFlavor

    enabled_wl = list(control.enabled_watchlists() or [])
    policy_idx = control.getInt('watchlist.sync.conflict_policy', default=0)
    policy_name = CONFLICT_POLICY_NAMES.get(policy_idx, 'Highest Progress Wins')
    retry_queue = database.list_scrobble_retry_queue() if hasattr(database, 'list_scrobble_retry_queue') else []
    drifts = WatchlistFlavor.compute_watchlist_drift() if hasattr(WatchlistFlavor, 'compute_watchlist_drift') else []
    planned_mutations = (
        WatchlistFlavor.count_watchlist_drift_mutations(drifts)
        if drifts and hasattr(WatchlistFlavor, 'count_watchlist_drift_mutations')
        else 0
    )
    wl_cache_counts = _count_watchlist_cache_by_service()

    wl_trackers = []
    for svc_key, svc_label, tok_key, usr_key, exp_key in WATCHLIST_PROVIDERS:
        auth = bool(control.getSetting(tok_key))
        uname = str(control.getSetting(usr_key) or '')
        exp_state, exp_rem = _token_expiry_status(exp_key) if auth else ('n/a', None)
        if auth and exp_state == 'expired':
            issues.append(('warn', f'{svc_label} OAuth token expired'))
        wl_trackers.append({
            'id': svc_key,
            'name': svc_label,
            'authenticated': auth,
            'enabled': svc_key in enabled_wl,
            'username': uname or ('(no username)' if auth else ''),
            'expiry_state': exp_state,
            'expiry_rem_s': exp_rem,
            'cached_entries': wl_cache_counts.get(svc_key, 0),
        })

    if retry_queue:
        issues.append(('warn', f'{len(retry_queue)} pending watchlist scrobble retry item(s)'))
    if drifts:
        issues.append(('warn', f'{len(drifts)} cross-watchlist drift(s) detected'))

    watchlists_section = {
        'enabled': enabled_wl,
        'trackers': wl_trackers,
        'auth_count': sum(1 for t in wl_trackers if t['authenticated']),
        'conflict_policy': policy_name,
        'retry_queue': retry_queue,
        'retry_count': len(retry_queue),
        'drifts': drifts,
        'drift_count': len(drifts),
        'planned_mutations': planned_mutations,
    }

    # ── 5. Cache, History & Fanart Cleanup ───────────────────────────────
    fanart_mal_ids = control.getStringList('fanart.mal_ids') or []
    search_rows = _count_search_history_rows()
    watch_rows = _count_watch_history_entries()

    cleanup_section = {
        'cache': cache_breakdown,
        'search_history_count': search_rows,
        'watch_history_count': watch_rows,
        'selected_fanart_count': len(fanart_mal_ids),
    }

    # ── 6. Backup, Restore & Reset Summary ───────────────────────────────
    canonical_count = 0
    try:
        from resources.lib.ui import settings_manager
        canonical_count = len(settings_manager.get_canonical_settings())
    except Exception:
        pass

    backup_section = {
        'canonical_settings_count': canonical_count,
        'active_accounts_count': system_section['debrid_auth_count'] + watchlists_section['auth_count'],
        'series_overrides_count': _count_series_overrides(),
    }

    # ── Overall Health Grade ─────────────────────────────────────────────
    has_danger = any(sev == 'danger' for sev, _ in issues)
    has_warn = any(sev == 'warn' for sev, _ in issues)
    grade = 'ATTENTION' if has_danger else ('DEGRADED' if has_warn else 'HEALTHY')

    return {
        'generated_ts': now_ts,
        'generated_str': time.strftime('%H:%M:%S', time.localtime(now_ts)),
        'health': {
            'grade': grade,
            'issue_count': len(issues),
            'issues': issues,
        },
        'system': system_section,
        'scrapers': scrapers_section,
        'databases': databases_section,
        'watchlists': watchlists_section,
        'cleanup': cleanup_section,
        'backup': backup_section,
    }


def build_category_report(category_id, snapshot=None):
    """Build a detailed scrollable TextViewer report tailored to the active Hub category."""
    if category_id == 'overview':
        from resources.lib.routes.tools_diagnostics import generate_diagnostics_report
        return 'Kanso System Health & Diagnostics Report', generate_diagnostics_report()

    if category_id == 'scrapers':
        return 'Kanso Scraper Health & Latency Dashboard', database.get_scraper_metrics_report()

    if category_id == 'databases':
        return 'Kanso Database & Storage Telemetry', database.get_database_stats()

    snap = snapshot or collect_hub_snapshot()

    if category_id == 'watchlists':
        wl = snap['watchlists']
        lines = [
            '=' * 64,
            f"  {control.ADDON_NAME} Multi-Tracker Watchlist Telemetry & Drift",
            '=' * 64,
            f"  • Enabled Trackers:   {', '.join(wl['enabled']) if wl['enabled'] else 'None'}",
            f"  • Conflict Policy:    {wl['conflict_policy']}",
            f"  • Pending Retries:    {wl['retry_count']}",
            f"  • Detected Drifts:    {wl['drift_count']} ({wl['planned_mutations']} planned mutation(s))",
            '',
            '[Connected Watchlist Trackers]',
        ]
        for tr in wl['trackers']:
            if tr['authenticated']:
                exp = f" | Token: {tr['expiry_state'].upper()}" if tr['expiry_state'] != 'n/a' else ''
                lines.append(
                    f"  • {tr['name']:<12}: {tr['username']} | Cached: {tr['cached_entries']:,}{exp}"
                )
            else:
                lines.append(f"  • {tr['name']:<12}: UNCONFIGURED")
        lines.extend(['', '[Pending Scrobble Retry Queue]'])
        if not wl['retry_queue']:
            lines.append('  • Queue is empty (0 pending retries).')
        else:
            for q in wl['retry_queue']:
                lines.append(
                    f"  • [{q.get('service')}] MAL #{q.get('mal_id')} ({q.get('action')} ep={q.get('episode')}) "
                    f"attempts={q.get('attempts')} err={q.get('last_error')}"
                )
        lines.extend(['', '[Cross-Watchlist Episode Drifts]'])
        if not wl['drifts']:
            lines.append('  • All enabled watchlists are in sync (0 drifts found).')
        else:
            for d in wl['drifts']:
                t_parts = [f"{svc}: Ep {td.get('episodes_watched', 0)}" for svc, td in sorted(d['trackers'].items())]
                lines.append(f"  • {d['title']} (MAL #{d['mal_id']}) -> Target Ep {d['target_episode']}")
                lines.append(f"      Trackers: {' | '.join(t_parts)}")
        return 'Watchlist Sync Telemetry & Drift Report', '\n'.join(lines)

    if category_id == 'cleanup':
        cl = snap['cleanup']
        cb = cl['cache']
        lines = [
            '=' * 64,
            f"  {control.ADDON_NAME} Cache, History & Artwork Footprint",
            '=' * 64,
            f"  • Total Cache Rows:         {cb['total_rows']:,}",
            f"  • Provider Source Rows:     {cb['provider_rows']:,}",
            f"  • Metadata Cache Rows:      {cb['metadata_rows']:,}",
            f"  • Debrid Hash Cache Rows:   {cb['debrid_rows']:,}",
            f"  • Other Cache Rows:         {cb['other_rows']:,}",
            '',
            f"  • Saved Search History:     {cl['search_history_count']:,} item(s)",
            f"  • Local Watch History:      {cl['watch_history_count']:,} show(s)",
            f"  • Custom Fanart Overrides:  {cl['selected_fanart_count']:,} show(s)",
            '=' * 64,
        ]
        return 'Cache & Cleanup Summary', '\n'.join(lines)

    # Backup & Reset summary
    bk = snap['backup']
    sy = snap['system']
    wl = snap['watchlists']
    lines = [
        '=' * 64,
        f"  {control.ADDON_NAME} Configuration & Backup Summary",
        '=' * 64,
        f"  • Managed Settings Schema:  {bk['canonical_settings_count']:,} setting(s) across 3 add-ons",
        f"  • Authenticated Debrid:     {sy['debrid_auth_count']} provider(s)",
        f"  • Authenticated Watchlists: {wl['auth_count']} tracker(s)",
        f"  • Per-Series Profiles:      {bk['series_overrides_count']:,} override(s)",
        '',
        'Backup Scopes Available:',
        '  • All Settings: Full configuration, logins & per-series overrides',
        '  • Accounts & Logins: Debrid, Watchlist & Subtitle credentials only',
        '  • Settings Only: Preferences without credentials (safe to share)',
        '  • Subtitles: Subtitle preferences & provider configurations',
        '=' * 64,
    ]
    return 'Configuration & Backup Summary', '\n'.join(lines)


def build_mock_hub_snapshot():
    """Deterministic sample snapshot for headless UI/UX screenshot review."""
    now_ts = int(time.time())
    return {
        'generated_ts': now_ts,
        'generated_str': '18:00:00',
        'health': {
            'grade': 'HEALTHY',
            'issue_count': 0,
            'issues': [],
        },
        'system': {
            'platform': 'linux',
            'python_version': '3.12.7',
            'kodi_version': '22.0',
            'sqlite_version': '3.46.1',
            'addon_versions': {
                'plugin': '6.11.0',
                'service': '1.3.4',
                'subtitles': '1.1.2',
                'context': '1.0.51',
            },
            'low_ram': False,
            'is_32bit': False,
            'mem_stats': {'rss_mb': 312.4, 'vmsize_mb': 784.0},
            'watermark_mb': 900,
            'memory_pressure': False,
            'filecache_mb': 64.0,
            'filecache_warning': False,
            'ipv6_status': 'Enabled',
            'http2_status': 'Disabled',
            'flaresolverr_enabled': False,
            'flaresolverr_url': 'http://localhost:8191/v1',
            'flaresolverr_status': 'DISABLED',
            'internet_ok': True,
            'debrid_providers': [
                {'name': 'Real-Debrid', 'authenticated': True, 'enabled': True, 'expiry_state': 'valid', 'expiry_rem_s': 86400},
                {'name': 'TorBox', 'authenticated': False, 'enabled': False, 'expiry_state': 'n/a', 'expiry_rem_s': None},
            ],
            'debrid_auth_count': 1,
        },
        'scrapers': {
            'scrapers': [
                {
                    'id': 'nyaa', 'label': 'Nyaa', 'category': 'torrent', 'enabled': True,
                    'domain': 'https://nyaa.si/', 'circuit_state': 'CLOSED', 'remaining_s': 0,
                    'failures': 0, 'trips': 0, 'p50_s': 0.58, 'p90_s': 1.12, 'hit_rate_pct': 94.0,
                    'live_scans': 18, 'cache_hits': 12, 'hits': 17, 'empty': 1, 'errors': 0,
                    'total_sources': 248, 'last_ts': now_ts - 180, 'last_status': 'hit', 'last_error': '',
                },
                {
                    'id': 'animetosho', 'label': 'AnimeTosho', 'category': 'torrent', 'enabled': True,
                    'domain': 'https://animetosho.org/', 'circuit_state': 'CLOSED', 'remaining_s': 0,
                    'failures': 0, 'trips': 0, 'p50_s': 0.44, 'p90_s': 0.89, 'hit_rate_pct': 100.0,
                    'live_scans': 15, 'cache_hits': 9, 'hits': 15, 'empty': 0, 'errors': 0,
                    'total_sources': 195, 'last_ts': now_ts - 210, 'last_status': 'hit', 'last_error': '',
                },
                {
                    'id': 'hianime', 'label': 'HiAnime', 'category': 'embed', 'enabled': True,
                    'domain': 'https://hianime.to/', 'circuit_state': 'CLOSED', 'remaining_s': 0,
                    'failures': 0, 'trips': 0, 'p50_s': 0.92, 'p90_s': 1.65, 'hit_rate_pct': 88.0,
                    'live_scans': 16, 'cache_hits': 7, 'hits': 14, 'empty': 2, 'errors': 0,
                    'total_sources': 64, 'last_ts': now_ts - 240, 'last_status': 'hit', 'last_error': '',
                },
            ],
            'tripped_count': 0,
            'half_open_count': 0,
            'failed_mirrors': {},
            'failed_mirror_count': 0,
            'debrid_cdn_trips': {},
            'avg_p90_s': 1.22,
            'overall_hit_rate_pct': 93.9,
            'total_live_scans': 49,
            'total_cache_hits': 28,
            'hianime_mirrors': ['https://hianime.to/', 'https://hianimez.to/'],
        },
        'databases': {
            'databases': [
                {'label': 'Cache Database', 'path': '/mock/cache.db', 'exists': True, 'readonly': False, 'main_bytes': 2457600, 'wal_bytes': 0, 'shm_bytes': 0, 'total_bytes': 2457600, 'journal_mode': 'WAL', 'page_size': 4096, 'page_count': 600, 'freelist_count': 0, 'tables': {'cache': 412, 'debrid_cache': 185}, 'row_count': 597, 'error': None, 'integrity': 'ok'},
                {'label': 'Watchlist & Metadata Sync', 'path': '/mock/malSync.db', 'exists': True, 'readonly': False, 'main_bytes': 1835008, 'wal_bytes': 0, 'shm_bytes': 0, 'total_bytes': 1835008, 'journal_mode': 'WAL', 'page_size': 4096, 'page_count': 448, 'freelist_count': 0, 'tables': {'shows': 84, 'episodes': 1240}, 'row_count': 1324, 'error': None, 'integrity': 'ok'},
                {'label': 'Anime ID Mappings', 'path': '/mock/mappings.db', 'exists': True, 'readonly': True, 'main_bytes': 8912896, 'wal_bytes': 0, 'shm_bytes': 0, 'total_bytes': 8912896, 'journal_mode': 'DELETE', 'page_size': 4096, 'page_count': 2176, 'freelist_count': 0, 'tables': {'mappings': 28450}, 'row_count': 28450, 'error': None, 'integrity': 'ok'},
            ],
            'total_bytes': 13205504,
            'total_bytes_str': '12.59 MB',
            'total_rows': 30371,
            'initialized_count': 3,
            'total_count': 6,
            'integrity_checked': True,
            'integrity_errors': 0,
            'mappings_meta': {'row_count': 28450, 'rule_count': 1280, 'alias_count': 42100},
            'mappings_age_days': 2,
            'mappings_stale': False,
            'metadata_meta': {'row_count': 28400, 'alias_count': 42100},
        },
        'watchlists': {
            'enabled': ['anilist', 'mal'],
            'trackers': [
                {'id': 'anilist', 'name': 'AniList', 'authenticated': True, 'enabled': True, 'username': 'KansoUser', 'expiry_state': 'n/a', 'expiry_rem_s': None, 'cached_entries': 142},
                {'id': 'mal', 'name': 'MyAnimeList', 'authenticated': True, 'enabled': True, 'username': 'KansoUser', 'expiry_state': 'valid', 'expiry_rem_s': 604800, 'cached_entries': 142},
                {'id': 'kitsu', 'name': 'Kitsu', 'authenticated': False, 'enabled': False, 'username': '', 'expiry_state': 'n/a', 'expiry_rem_s': None, 'cached_entries': 0},
                {'id': 'simkl', 'name': 'Simkl', 'authenticated': False, 'enabled': False, 'username': '', 'expiry_state': 'n/a', 'expiry_rem_s': None, 'cached_entries': 0},
            ],
            'auth_count': 2,
            'conflict_policy': 'Highest Progress Wins',
            'retry_queue': [],
            'retry_count': 0,
            'drifts': [],
            'drift_count': 0,
            'planned_mutations': 0,
        },
        'cleanup': {
            'cache': {'exists': True, 'total_rows': 412, 'provider_rows': 146, 'metadata_rows': 234, 'debrid_rows': 185, 'other_rows': 32, 'error': None},
            'search_history_count': 14,
            'watch_history_count': 22,
            'selected_fanart_count': 5,
        },
        'backup': {
            'canonical_settings_count': 530,
            'active_accounts_count': 3,
            'series_overrides_count': 4,
        },
    }
