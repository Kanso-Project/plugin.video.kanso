# -*- coding: utf-8 -*-
"""Dedicated Settings-Style Diagnostics, Health & Maintenance Center Modal.

Consolidates all 15+ diagnostic, telemetry, cache, database, watchlist maintenance,
and configuration backup/reset tools into a 6-category Kodi Settings-style WindowXML:
  1. System Health       (Diagnostics, 1-Click Repair, Solver/Net Probes, Orphan Cleanup)
  2. Scrapers & Mirrors  (Hydrated Circuit Breakers, Real-Time p50/p90 & Hit Rates, Mirrors)
  3. Databases & Storage (6-DB Footprint, Integrity Check, Vacuum, Re-Sync Mappings, Rebuild)
  4. Watchlist & Sync    (Sync Complete Lists, Drift Auditor, Sync Telemetry & Retry Queue)
  5. Cache & Cleanup     (Provider/Debrid/Metadata/All Caches, Selected Fanart, Search/Watch History)
  6. Backup & Reset      (Backup Config, Restore Config, Safe Reset, Wipe Addon Data)

Follows all Kodi 20/21/22 WindowXML invariants:
  - BaseWindow inheritance & run_modal() deterministic SWIG disposal
  - In-place ControlList mutation via update_list_in_place() (zero .reset() on populated lists)
  - Single onClick dispatch (never intercepts Action IDs 7/100 in onAction)
  - Full BACK_ACTION_IDS support including Android TV Action 216
  - Zero blocking sleep() calls and <=64KB Window property enforcement
"""

import os
import xbmcgui

from resources.lib.ui import control, database, diagnostics_telemetry, domains
from resources.lib.windows.base_window import BaseWindow, run_modal


CATEGORY_ORDER = (
    ('overview', 'System Health', 'Environment, Repair & Probes'),
    ('scrapers', 'Scrapers & Mirrors', 'Circuits, Live Latency & Domains'),
    ('databases', 'Databases & Storage', '6 DBs, Integrity, Vacuum & Mappings'),
    ('watchlists', 'Watchlist & Sync', 'Trackers, Telemetry & Drift Auditor'),
    ('cleanup', 'Cache & Cleanup', 'Caches, Selected Fanart & History'),
    ('backup', 'Backup & Reset', 'Backup, Restore, Reset & Wipe'),
)

VALID_CATEGORIES = frozenset(c[0] for c in CATEGORY_ORDER)


def _bind_category_item(li, item, _idx):
    li.setLabel(str(item.get('label') or ''))
    li.setProperty('cat_id', str(item.get('cat_id') or ''))
    li.setProperty('subtitle', str(item.get('subtitle') or ''))
    li.setProperty('badge', str(item.get('badge') or ''))
    li.setProperty('tone', str(item.get('tone') or 'info'))
    li.setProperty('is_active', 'true' if item.get('is_active') else 'false')


def _bind_detail_item(li, item, _idx):
    li.setLabel(str(item.get('label') or ''))
    li.setProperty('subtitle', str(item.get('subtitle') or ''))
    li.setProperty('badge', str(item.get('badge') or ''))
    li.setProperty('tone', str(item.get('tone') or 'info'))
    li.setProperty('action_id', str(item.get('action_id') or ''))
    li.setProperty('payload', str(item.get('payload') or ''))


class DiagnosticsHubDialog(BaseWindow):
    """Settings-style 6-category Diagnostics, Health & Maintenance Center modal."""

    CAT_LIST_ID = 1000
    DETAIL_LIST_ID = 2000
    BTN_REFRESH_ID = 3001
    BTN_REPORT_ID = 3002
    BTN_CLOSE_ID = 3003

    def __init__(self, xml_file, location, initial_category='overview', ui_review=False, snapshot=None):
        super().__init__(xml_file, location)
        cat = str(initial_category or 'overview').strip().lower()
        self.active_category = cat if cat in VALID_CATEGORIES else 'overview'
        self.ui_review = bool(ui_review)
        self._cat_list = None
        self._detail_list = None
        self._cat_rows = []
        self._detail_rows = []
        self._integrity_results = None
        self._probe_results = None
        self._snapshot = snapshot

    def onInit(self):
        control.closeBusyDialog()
        try:
            self._cat_list = self.getControl(self.CAT_LIST_ID)
        except Exception as e:
            control.log(f"DiagnosticsHubDialog: Failed to get category list {self.CAT_LIST_ID}: {e}", 'error')
            self._cat_list = None

        try:
            self._detail_list = self.getControl(self.DETAIL_LIST_ID)
        except Exception as e:
            control.log(f"DiagnosticsHubDialog: Failed to get detail list {self.DETAIL_LIST_ID}: {e}", 'error')
            self._detail_list = None

        self._refresh_all(
            status_msg='Select category or press OK to run',
            reset_detail_selection=True,
        )

        initial_idx = self._category_index(self.active_category)
        if self._cat_list is not None:
            try:
                self._cat_list.selectItem(initial_idx)
            except Exception:
                pass
        self.setFocusId(self.CAT_LIST_ID)

    def cleanup(self):
        self._cat_list = None
        self._detail_list = None
        self._cat_rows = []
        self._detail_rows = []
        self._snapshot = None
        super().cleanup()

    def _category_index(self, cat_id):
        for idx, (cid, _, _) in enumerate(CATEGORY_ORDER):
            if cid == cat_id:
                return idx
        return 0

    def _load_snapshot(self):
        if self.ui_review:
            if self._snapshot is None:
                self._snapshot = diagnostics_telemetry.build_mock_hub_snapshot()
            return self._snapshot
        self._snapshot = diagnostics_telemetry.collect_hub_snapshot(
            include_network=False,
            integrity_results=self._integrity_results,
            probe_results=self._probe_results,
        )
        return self._snapshot

    def _refresh_all(self, status_msg=None, reset_detail_selection=False):
        snap = self._load_snapshot()
        self._update_header_properties(snap, status_msg=status_msg)
        self._render_category_rail(snap)
        self._render_right_pane(snap, reset_selection=reset_detail_selection)

    def _update_header_properties(self, snap, status_msg=None):
        health = snap['health']
        sy = snap['system']
        sc = snap['scrapers']
        dbs = snap['databases']
        wl = snap['watchlists']

        grade = str(health.get('grade') or 'HEALTHY')
        issue_cnt = int(health.get('issue_count', 0) or 0)
        badge_text = grade if issue_cnt == 0 else f"{grade} ({issue_cnt})"

        self.setProperty('hub.health_state', grade)
        self.setProperty('hub.health_badge', badge_text)
        self.setProperty(
            'hub.header_summary',
            f"Kodi {sy['kodi_version']}  •  Python {sy['python_version']}  •  "
            f"Otaku v{sy['addon_versions']['plugin']}  •  "
            f"{dbs['initialized_count']}/{dbs['total_count']} DBs ({dbs['total_bytes_str']})  •  "
            f"{sc['tripped_count']} Tripped  •  {wl['drift_count']} Drifts",
        )
        if status_msg:
            self.setProperty('hub.status_bar', f"{status_msg} ({snap['generated_str']})")
        else:
            self.setProperty('hub.status_bar', f"Updated {snap['generated_str']} • OK to run • Back to close")

    def _build_category_rows(self, snap):
        health = snap['health']
        sy = snap['system']
        sc = snap['scrapers']
        dbs = snap['databases']
        wl = snap['watchlists']
        cl = snap['cleanup']
        bk = snap['backup']

        rows = []
        for cid, title, _desc in CATEGORY_ORDER:
            if cid == 'overview':
                grade = health['grade']
                tone = 'ok' if grade == 'HEALTHY' else ('danger' if grade == 'ATTENTION' else 'warn')
                mem = sy.get('mem_stats')
                sub = (
                    f"RSS {mem['rss_mb']:.0f} MB • {sy['debrid_auth_count']} Debrid • {wl['auth_count']} WL"
                    if mem else
                    f"Kodi {sy['kodi_version']} • {sy['debrid_auth_count']} Debrid • {wl['auth_count']} WL"
                )
                badge = 'OK' if grade == 'HEALTHY' else f"{health['issue_count']} WARN"
            elif cid == 'scrapers':
                tripped = sc['tripped_count']
                m_cd = sc['failed_mirror_count']
                tone = 'warn' if (tripped or m_cd) else 'ok'
                p90 = f"avg {sc['avg_p90_s']:.2f}s" if sc['avg_p90_s'] is not None else 'no scans yet'
                sub = f"{sc['total_live_scans']} live • {sc['total_cache_hits']} cache • {p90}"
                badge = f"{tripped} TRIP" if tripped else (f"{m_cd} MIRR" if m_cd else 'HEALTHY')
            elif cid == 'databases':
                err_n = dbs['integrity_errors']
                tone = 'danger' if err_n else ('warn' if dbs['mappings_stale'] else 'ok')
                sub = f"{dbs['initialized_count']}/{dbs['total_count']} DBs • {dbs['total_rows']:,} rows"
                badge = 'ERROR' if err_n else dbs['total_bytes_str']
            elif cid == 'watchlists':
                dr = wl['drift_count']
                rq = wl['retry_count']
                tone = 'warn' if (dr or rq) else 'ok'
                sub = f"{len(wl['enabled'])} enabled • {rq} retries • {dr} drifts"
                badge = f"{dr} DRIFT" if dr else (f"{rq} RETRY" if rq else 'IN SYNC')
            elif cid == 'cleanup':
                cb = cl['cache']
                tone = 'info'
                sub = f"Prov {cb['provider_rows']:,} • Debrid {cb['debrid_rows']:,} • Fanart {cl['selected_fanart_count']}"
                badge = f"{cb['total_rows']:,} ROWS"
            else:  # backup
                tone = 'info'
                sub = f"{bk['canonical_settings_count']} settings • {bk['active_accounts_count']} logins"
                badge = 'SAFE'

            rows.append({
                'cat_id': cid,
                'label': title,
                'subtitle': sub,
                'badge': badge,
                'tone': tone,
                'is_active': (cid == self.active_category),
            })
        return rows

    def _render_category_rail(self, snap):
        self._cat_rows = self._build_category_rows(snap)
        if self._cat_list is not None:
            self.update_list_in_place(
                self._cat_list,
                self._cat_rows,
                _bind_category_item,
                selected_idx=self._category_index(self.active_category),
            )

    def _set_kpis(self, kpi1, kpi2, kpi3, heading):
        for idx, kpi in enumerate((kpi1, kpi2, kpi3), start=1):
            self.setProperty(f'hub.kpi{idx}_label', kpi[0])
            self.setProperty(f'hub.kpi{idx}_value', kpi[1])
            self.setProperty(f'hub.kpi{idx}_sub', kpi[2])
        self.setProperty('hub.category_heading', heading)

    def _build_detail_rows_and_kpis(self, snap):
        cat = self.active_category
        if cat == 'overview':
            return self._build_overview_category(snap)
        if cat == 'scrapers':
            return self._build_scrapers_category(snap)
        if cat == 'databases':
            return self._build_databases_category(snap)
        if cat == 'watchlists':
            return self._build_watchlists_category(snap)
        if cat == 'cleanup':
            return self._build_cleanup_category(snap)
        return self._build_backup_category(snap)

    def _build_overview_category(self, snap):
        sy = snap['system']
        hl = snap['health']
        wl = snap['watchlists']
        mem = sy.get('mem_stats')
        if mem:
            mem_val = f"{mem['rss_mb']:.0f} MB"
            mem_sub = f"VmSize {mem['vmsize_mb']:.0f} MB • Cap {sy['watermark_mb']} MB"
        else:
            mem_val = f"Cap {sy['watermark_mb']} MB"
            mem_sub = f"32-bit={'YES' if sy['is_32bit'] else 'NO'} • Low-RAM={'YES' if sy['low_ram'] else 'NO'}"

        fc_note = (
            f"FileCache {sy['filecache_mb']:.0f} MB" + (' (WARN >64)' if sy['filecache_warning'] else '')
            if sy['filecache_mb'] is not None else
            f"SQLite {sy['sqlite_version']}"
        )
        k1 = ('Overall Health', hl['grade'], f"{hl['issue_count']} active alert(s) • {fc_note}")
        k2 = ('Process Memory', mem_val, mem_sub)
        k3 = ('Accounts & Solver', f"{sy['debrid_auth_count']} Debrid / {wl['auth_count']} WL", f"FlareSolverr: {sy['flaresolverr_status']}")

        vers = sy['addon_versions']
        rows = [
            {
                'label': 'View Full System Diagnostics Report',
                'subtitle': 'Generate comprehensive scrollable report across environment, accounts, DBs & circuits',
                'badge': 'VIEW REPORT',
                'tone': 'action',
                'action_id': 'view_diagnostics_report',
                'payload': '',
            },
            {
                'label': 'Execute 1-Click System Repair',
                'subtitle': 'Checkpoint WAL, prune stale cache, VACUUM DBs, reset circuits, refresh domains & clean RAM',
                'badge': 'RUN REPAIR',
                'tone': 'action',
                'action_id': 'run_system_repair',
                'payload': '',
            },
            {
                'label': 'Test Internet & FlareSolverr Connectivity',
                'subtitle': f"Probe TCP/443 internet reachability & FlareSolverr ({sy['flaresolverr_url']})",
                'badge': sy['flaresolverr_status'][:18],
                'tone': 'warn' if (sy['flaresolverr_enabled'] and 'UNREACHABLE' in sy['flaresolverr_status']) else 'action',
                'action_id': 'probe_connectivity',
                'payload': '',
            },
            {
                'label': 'Prune Orphaned Settings',
                'subtitle': 'Scan userdata settings.xml and remove obsolete keys left from older releases',
                'badge': 'CLEAN',
                'tone': 'action',
                'action_id': 'clean_settings',
                'payload': '',
            },
            {
                'label': 'Network Protocol Status (IPv6 / HTTP2)',
                'subtitle': f"IPv6: {sy['ipv6_status']}  |  HTTP/2: {sy['http2_status']} (click to toggle IPv6 or HTTP/2)",
                'badge': 'CONFIGURE',
                'tone': 'action',
                'action_id': 'configure_network_protocols',
                'payload': '',
            },
            {
                'label': 'Quad-Addon Versions & Runtime',
                'subtitle': (
                    f"Plugin v{vers['plugin']} | Service v{vers['service']} | "
                    f"Subs v{vers['subtitles']} | Context v{vers['context']}"
                ),
                'badge': f"Kodi {sy['kodi_version']}",
                'tone': 'info',
                'action_id': 'view_diagnostics_report',
                'payload': '',
            },
        ]

        for sev, msg in hl['issues']:
            rows.append({
                'label': f"Active Alert: {msg}",
                'subtitle': 'Review details in Full System Diagnostics Report or run 1-Click System Repair',
                'badge': 'CRITICAL' if sev == 'danger' else 'WARNING',
                'tone': 'danger' if sev == 'danger' else 'warn',
                'action_id': 'view_diagnostics_report',
                'payload': '',
            })

        return (k1, k2, k3, 'System Health, Environment & Quick Repair'), rows

    def _build_scrapers_category(self, snap):
        sc = snap['scrapers']
        tripped = sc['tripped_count']
        m_cd = sc['failed_mirror_count']
        p90_val = f"{sc['avg_p90_s']:.2f}s" if sc['avg_p90_s'] is not None else '—'
        hr_val = f"{sc['overall_hit_rate_pct']:.0f}% Hit" if sc['overall_hit_rate_pct'] is not None else 'No live scans'

        k1 = (
            'Circuit Breakers',
            f"{tripped} Tripped" if tripped else 'All Healthy',
            f"{sc['half_open_count']} half-open • {len(sc['debrid_cdn_trips'])} CDN trips",
        )
        k2 = (
            'Mirror Cooldowns',
            f"{m_cd} Cooling" if m_cd else '0 Active',
            f"{len(sc['hianime_mirrors'])} HiAnime mirror(s) tracked",
        )
        k3 = (
            'Live Scrape Analytics',
            f"p90 {p90_val}",
            f"{hr_val} • {sc['total_live_scans']} live / {sc['total_cache_hits']} cache",
        )

        rows = [
            {
                'label': 'View Full Scraper Health & Latency Report',
                'subtitle': 'Hydrated circuit breakers, active mirror cooldowns, live p50/p90 & cache breakdown',
                'badge': 'VIEW REPORT',
                'tone': 'action',
                'action_id': 'view_scraper_report',
                'payload': '',
            },
            {
                'label': 'Refresh HiAnime Mirrors (hianime.pw)',
                'subtitle': f"Currently tracking {len(sc['hianime_mirrors'])} mirror(s); fetch latest live domains",
                'badge': 'REFRESH',
                'tone': 'action',
                'action_id': 'refresh_hianime_domains',
                'payload': '',
            },
            {
                'label': 'Refresh All Scraper Domains',
                'subtitle': 'Re-sync dynamic domain list across all torrent and embed scrapers',
                'badge': 'SYNC ALL',
                'tone': 'action',
                'action_id': 'refresh_all_domains',
                'payload': '',
            },
            {
                'label': 'Reset All Circuits, Mirrors & Telemetry',
                'subtitle': 'Reset tripped breakers, clear mirror cooldowns, zero latency buffers & purge provider cache',
                'badge': 'RESET ALL',
                'tone': 'warn' if (tripped or m_cd) else 'action',
                'action_id': 'clear_scraper_metrics',
                'payload': '',
            },
        ]

        for item in sc['scrapers']:
            state = item['circuit_state']
            rem = item['remaining_s']
            p50 = f"{item['p50_s']:.2f}s" if item['p50_s'] is not None else '—'
            p90 = f"{item['p90_s']:.2f}s" if item['p90_s'] is not None else '—'
            hr = f"{item['hit_rate_pct']:.0f}%" if item['hit_rate_pct'] is not None else '—'
            age = diagnostics_telemetry.format_relative_age(item['last_ts'])
            en_tag = '' if item['enabled'] else ' [OFF]'

            if state == 'OPEN' and rem > 0:
                tone = 'danger'
                badge = f"OPEN {rem}s"
            elif state == 'HALF_OPEN' or item['failures'] > 0:
                tone = 'warn'
                badge = f"{state} ({item['failures']}E)"
            elif not item['enabled']:
                tone = 'info'
                badge = 'DISABLED'
            elif item['p90_s'] is not None:
                tone = 'ok'
                badge = f"OK • {p90} p90"
            else:
                tone = 'ok'
                badge = 'HEALTHY'

            sub = (
                f"[{item['category'].upper()}]{en_tag}  p50={p50} p90={p90} | Hit={hr} "
                f"(Live {item['live_scans']}, Cache {item['cache_hits']}, Err {item['errors']}) | "
                f"{item['domain']} ({age})"
            )
            rows.append({
                'label': f"{item['label']} ({item['id']})",
                'subtitle': sub,
                'badge': badge,
                'tone': tone,
                'action_id': 'inspect_scraper',
                'payload': item['id'],
            })

        return (k1, k2, k3, 'Scraper Health, Real-Time Latency & Domain Mirrors'), rows

    def _build_databases_category(self, snap):
        dbs = snap['databases']
        mmeta = dbs['mappings_meta']
        int_label = (
            f"{dbs['integrity_errors']} Error(s)" if dbs['integrity_errors']
            else ('All OK' if dbs['integrity_checked'] else 'Not Verified')
        )
        map_rows = int(mmeta.get('row_count', 0) or 0)
        map_age = f"{dbs['mappings_age_days']}d old" if dbs['mappings_age_days'] is not None else 'age unknown'
        if dbs['mappings_stale']:
            map_age += ' [STALE]'

        k1 = ('Total DB Footprint', dbs['total_bytes_str'], f"{dbs['initialized_count']}/{dbs['total_count']} DBs • {dbs['total_rows']:,} rows")
        k2 = ('Integrity Status', int_label, 'Run Verify Integrity to scan all 6 DBs')
        k3 = ('ID Mappings DB', f"{map_rows:,} rows", f"{int(mmeta.get('rule_count', 0) or 0):,} rules • {map_age}")

        rows = [
            {
                'label': 'Verify Database Integrity (All 6 Databases)',
                'subtitle': 'Run SQLite PRAGMA integrity_check across cache, sync, search, mappings, metadata & info DBs',
                'badge': 'VERIFY',
                'tone': 'danger' if dbs['integrity_errors'] else 'action',
                'action_id': 'check_db_integrity',
                'payload': '',
            },
            {
                'label': 'Vacuum & Optimize All Databases',
                'subtitle': 'Run VACUUM, WAL TRUNCATE checkpoint & PRAGMA optimize to reclaim fragmented storage',
                'badge': 'OPTIMIZE',
                'tone': 'action',
                'action_id': 'vacuum_databases',
                'payload': '',
            },
            {
                'label': 'Re-Sync Anime ID Mappings & Correlated Metadata',
                'subtitle': f"Mappings: {map_rows:,} rows ({map_age}) | Metadata: {int(dbs['metadata_meta'].get('row_count', 0) or 0):,} rows",
                'badge': 'SYNC NOW',
                'tone': 'warn' if dbs['mappings_stale'] else 'action',
                'action_id': 'sync_mappings',
                'payload': '',
            },
            {
                'label': 'Rebuild Database (malSync.db)',
                'subtitle': 'Recreate local sync database schema and re-sync watchlists without losing addon settings',
                'badge': 'REBUILD',
                'tone': 'warn',
                'action_id': 'rebuild_database',
                'payload': '',
            },
            {
                'label': 'View Full Database & Storage Telemetry Report',
                'subtitle': 'Inspect per-database main/WAL/SHM sizes, page counts, freelist & table row counts',
                'badge': 'VIEW REPORT',
                'tone': 'action',
                'action_id': 'view_database_report',
                'payload': '',
            },
        ]

        for db in dbs['databases']:
            if not db['exists']:
                badge = 'UNINITIALIZED'
                tone = 'info'
                sub = f"{db['path'] or '[Not Configured]'} — created on first write"
            elif db['error']:
                badge = 'READ ERROR'
                tone = 'danger'
                sub = f"Error: {db['error']}"
            else:
                int_val = db.get('integrity')
                if int_val and str(int_val).lower() not in ('ok', 'not initialized'):
                    tone = 'danger'
                    badge = 'CORRUPT'
                else:
                    tone = 'ok'
                    badge = database._format_db_bytes(db['total_bytes'])
                wal_str = database._format_db_bytes(db['wal_bytes'])
                int_tag = f" | Integrity: {str(int_val).upper()}" if int_val else ''
                sub = (
                    f"{db['journal_mode']} | {len(db['tables'])} table(s) | "
                    f"{db['row_count']:,} rows | WAL: {wal_str}{int_tag}"
                )
            rows.append({
                'label': db['label'],
                'subtitle': sub,
                'badge': badge,
                'tone': tone,
                'action_id': 'view_database_report',
                'payload': '',
            })

        return (k1, k2, k3, 'SQLite Databases, Integrity, Optimization & ID Mappings'), rows

    def _build_watchlists_category(self, snap):
        wl = snap['watchlists']
        k1 = ('Connected Trackers', f"{len(wl['enabled'])} Active", f"{wl['auth_count']}/4 authenticated • {wl['conflict_policy']}")
        k2 = ('Watchlist Drift', f"{wl['drift_count']} Drift(s)", f"{wl['planned_mutations']} planned tracker update(s)")
        k3 = ('Scrobble Retry Queue', f"{wl['retry_count']} Pending", '429/offline retry queue in malSync.db')

        rows = [
            {
                'label': 'Sync Complete Lists Now',
                'subtitle': 'Force immediate full synchronization across all linked watchlist services',
                'badge': 'SYNC LISTS',
                'tone': 'action',
                'action_id': 'completed_sync',
                'payload': '',
            },
            {
                'label': 'Watchlist Drift Auditor',
                'subtitle': (
                    f"{wl['drift_count']} show(s) out of sync ({wl['planned_mutations']} planned mutation(s)) — "
                    f"policy: {wl['conflict_policy']}"
                    if wl['drift_count'] else
                    f"All enabled watchlists are in sync (0 drifts) — policy: {wl['conflict_policy']}"
                ),
                'badge': f"AUDIT ({wl['drift_count']})" if wl['drift_count'] else '0 DRIFTS',
                'tone': 'warn' if wl['drift_count'] else 'ok',
                'action_id': 'watchlist_drift_auditor',
                'payload': '',
            },
            {
                'label': 'View Watchlist Sync Telemetry & Retry Queue',
                'subtitle': f"{wl['retry_count']} pending scrobble retry item(s) across {', '.join(wl['enabled']) or 'no trackers'}",
                'badge': 'VIEW REPORT',
                'tone': 'warn' if wl['retry_count'] else 'action',
                'action_id': 'view_watchlist_report',
                'payload': '',
            },
        ]

        for tr in wl['trackers']:
            if tr['authenticated']:
                exp = tr['expiry_state']
                if exp == 'expired':
                    tone = 'warn'
                    badge = 'TOKEN EXPIRED'
                elif exp == 'expiring':
                    tone = 'warn'
                    badge = 'EXPIRING SOON'
                else:
                    tone = 'ok'
                    badge = f"{tr['cached_entries']:,} CACHED"
                sub = f"User: {tr['username']} | Enabled: {'YES' if tr['enabled'] else 'NO'} | Token: {exp.upper()}"
            else:
                tone = 'info'
                badge = 'UNCONFIGURED'
                sub = 'Not authenticated — configure in Settings > Watchlists'
            rows.append({
                'label': f"{tr['name']} Watchlist",
                'subtitle': sub,
                'badge': badge,
                'tone': tone,
                'action_id': 'view_watchlist_report',
                'payload': tr['id'],
            })

        return (k1, k2, k3, 'Watchlist Synchronization, Telemetry & Cross-Tracker Drift'), rows

    def _build_cleanup_category(self, snap):
        cl = snap['cleanup']
        cb = cl['cache']
        k1 = ('Total Cache Rows', f"{cb['total_rows']:,}", f"Other/System: {cb['other_rows']:,}")
        k2 = ('Provider & Debrid', f"{cb['provider_rows']:,} / {cb['debrid_rows']:,}", f"Metadata cache: {cb['metadata_rows']:,} rows")
        k3 = ('History & Fanart', f"{cl['search_history_count'] + cl['watch_history_count']:,} Hist", f"{cl['selected_fanart_count']} custom fanart override(s)")

        rows = [
            {
                'label': 'Clear Provider Cache (Torrents, Embeds & Debrid Hashes)',
                'subtitle': f"Purges {cb['provider_rows']:,} scraper row(s), {cb['debrid_rows']:,} debrid hash(es) & resets circuit breakers",
                'badge': f"{cb['provider_rows']:,} ROWS",
                'tone': 'action',
                'action_id': 'clear_cache_providers',
                'payload': '',
            },
            {
                'label': 'Clear Debrid Hash Availability Cache Only',
                'subtitle': f"Purges {cb['debrid_rows']:,} cached torrent availability hash(es) without clearing scraper results",
                'badge': f"{cb['debrid_rows']:,} HASHES",
                'tone': 'action',
                'action_id': 'clear_cache_debrid',
                'payload': '',
            },
            {
                'label': 'Clear Metadata Cache Only',
                'subtitle': f"Purges {cb['metadata_rows']:,} AniList / MAL / Kitsu / Simkl / AniSkip metadata cache row(s)",
                'badge': f"{cb['metadata_rows']:,} ROWS",
                'tone': 'action',
                'action_id': 'clear_cache_metadata',
                'payload': '',
            },
            {
                'label': 'Clear All Cache & Reset Local Cache DB',
                'subtitle': f"Complete purge of all {cb['total_rows']:,} cache row(s), debrid hashes, watchlist cache & enrichment",
                'badge': 'CLEAR ALL',
                'tone': 'warn',
                'action_id': 'clear_cache_all',
                'payload': '',
            },
            {
                'label': 'Clear Selected Fanart Overrides',
                'subtitle': f"Resets {cl['selected_fanart_count']} custom show fanart selection(s) back to default artwork",
                'badge': f"{cl['selected_fanart_count']} SAVED",
                'tone': 'action',
                'action_id': 'clear_selected_fanart',
                'payload': '',
            },
            {
                'label': 'Clear Search History',
                'subtitle': f"Deletes all {cl['search_history_count']:,} saved search query entry/entries from search.db",
                'badge': f"{cl['search_history_count']:,} ITEMS",
                'tone': 'action',
                'action_id': 'clear_search_history',
                'payload': '',
            },
            {
                'label': 'Clear Watch History',
                'subtitle': f"Deletes local watch_history.json ({cl['watch_history_count']:,} show(s)); online watchlists untouched",
                'badge': f"{cl['watch_history_count']:,} SHOWS",
                'tone': 'action',
                'action_id': 'clear_watch_history',
                'payload': '',
            },
        ]
        return (k1, k2, k3, 'Cache Purging, Custom Fanart & Local History Cleanup'), rows

    def _build_backup_category(self, snap):
        bk = snap['backup']
        sy = snap['system']
        wl = snap['watchlists']
        k1 = ('Managed Settings', f"{bk['canonical_settings_count']:,}", 'Plugin + Service + Subtitle settings')
        k2 = ('Active Accounts', f"{bk['active_accounts_count']}", f"{sy['debrid_auth_count']} Debrid • {wl['auth_count']} Watchlist")
        k3 = ('Series Profiles', f"{bk['series_overrides_count']:,}", 'Included automatically in backups')

        rows = [
            {
                'label': 'Backup Addon Configuration',
                'subtitle': 'Export All Settings, Accounts & Logins, Settings Only, or Subtitles to a portable JSON backup',
                'badge': 'EXPORT',
                'tone': 'action',
                'action_id': 'backup_settings',
                'payload': '',
            },
            {
                'label': 'Restore Addon Configuration',
                'subtitle': 'Import settings and/or credentials from a previously exported .json or legacy .xml backup',
                'badge': 'IMPORT',
                'tone': 'action',
                'action_id': 'restore_settings',
                'payload': '',
            },
            {
                'label': 'Reset Settings to Defaults (Keep Logins)',
                'subtitle': 'Safe reset: restores preferences to addon defaults while preserving Debrid & Watchlist accounts',
                'badge': 'SAFE RESET',
                'tone': 'warn',
                'action_id': 'reset_settings_to_defaults',
                'payload': '',
            },
            {
                'label': 'DANGER ZONE: Wipe Addon Data (Factory Reset)',
                'subtitle': 'Irreversibly deletes all settings, logins, databases, caches & history across Otaku add-ons',
                'badge': 'WIPE DATA',
                'tone': 'danger',
                'action_id': 'wipe_addon_data',
                'payload': '',
            },
        ]
        return (k1, k2, k3, 'Configuration Backup, Restore, Safe Reset & Factory Wipe'), rows

    def _render_right_pane(self, snap, reset_selection=False):
        (k1, k2, k3, heading), detail_rows = self._build_detail_rows_and_kpis(snap)
        self._set_kpis(k1, k2, k3, heading)
        self._detail_rows = detail_rows
        if self._detail_list is not None:
            self.update_list_in_place(
                self._detail_list,
                self._detail_rows,
                _bind_detail_item,
                selected_idx=0 if reset_selection else None,
                preserve_selection=not reset_selection,
            )

    def _sync_category_from_rail(self):
        if self._cat_list is None:
            return
        try:
            pos = self._cat_list.getSelectedPosition()
        except Exception:
            return
        if 0 <= pos < len(CATEGORY_ORDER):
            new_cat = CATEGORY_ORDER[pos][0]
            if new_cat != self.active_category:
                self.active_category = new_cat
                snap = self._snapshot or self._load_snapshot()
                self._render_category_rail(snap)
                self._render_right_pane(snap, reset_selection=True)

    def onAction(self, action):
        """Handle Back/Cancel (including Android TV 216) and live left-rail category preview."""
        if self.is_back_action(action):
            self.close()
            return

        action_id = action.getId()
        # Navigation actions (Left/Right/Up/Down): sync active category live while browsing rail
        if action_id in (1, 2, 3, 4):
            try:
                focus_id = self.getFocusId()
            except Exception:
                focus_id = -1
            if focus_id == self.CAT_LIST_ID:
                self._sync_category_from_rail()

    def onClick(self, control_id):
        """Single event dispatch for sidebar, action rows, and footer buttons."""
        if control_id == self.BTN_CLOSE_ID:
            self.close()
            return
        if control_id == self.BTN_REFRESH_ID:
            self._refresh_all(status_msg='Live telemetry refreshed')
            return
        if control_id == self.BTN_REPORT_ID:
            self._show_category_report(self.active_category)
            return
        if control_id == self.CAT_LIST_ID:
            self._sync_category_from_rail()
            if self._detail_rows:
                self.setFocusId(self.DETAIL_LIST_ID)
            return
        if control_id == self.DETAIL_LIST_ID:
            if self._detail_list is None:
                return
            try:
                pos = self._detail_list.getSelectedPosition()
            except Exception:
                pos = -1
            if 0 <= pos < len(self._detail_rows):
                row = self._detail_rows[pos]
                self._execute_action(row.get('action_id', ''), row.get('payload', ''))

    def _show_category_report(self, category_id):
        heading, body = diagnostics_telemetry.build_category_report(category_id, snapshot=self._snapshot)
        control.textviewer_dialog(heading, body)

    def _prompt_backup_scope(self, mode):
        action_lbl = 'Export' if mode == 'export' else 'Import'
        choice = control.select_dialog(
            f"{control.ADDON_NAME}: Select {action_lbl} Scope",
            [
                f"{action_lbl} All Settings (Full backup incl. logins & profiles)",
                f"{action_lbl} Accounts & Logins (Debrid, Watchlist & Subtitle keys)",
                f"{action_lbl} Settings Only (Preferences without credentials)",
                f"{action_lbl} Subtitle Settings & Providers",
            ],
        )
        scope_map = {0: 'all', 1: 'logins', 2: 'settings', 3: 'subtitles'}
        return scope_map.get(choice, 'cancel')

    def _execute_action(self, action_id, payload=''):
        if not action_id:
            return

        if action_id == 'view_diagnostics_report':
            self._show_category_report('overview')
            return

        if action_id == 'view_scraper_report':
            self._show_category_report('scrapers')
            return

        if action_id == 'view_database_report':
            self._show_category_report('databases')
            return

        if action_id == 'view_watchlist_report':
            self._show_category_report('watchlists')
            return

        if action_id == 'run_system_repair':
            if control.yesno_dialog(
                f"{control.ADDON_NAME}: 1-Click System Repair",
                "Run full system maintenance now?\n\n"
                "Checkpoints SQLite WAL, prunes expired cache, vacuums DBs, "
                "resets circuit breakers, refreshes domains & cleans memory.",
            ):
                from resources.lib.routes.tools_diagnostics import execute_system_repair
                execute_system_repair()
                self._refresh_all(status_msg='System repair completed')
            return

        if action_id == 'probe_connectivity':
            self._probe_results = diagnostics_telemetry.probe_connectivity_and_solver()
            net_lbl = 'ONLINE' if self._probe_results['internet_ok'] else 'OFFLINE'
            control.notify(
                f"{control.ADDON_NAME}: Connectivity",
                f"Internet: {net_lbl} | FlareSolverr: {self._probe_results['flaresolverr_status']}",
                time=4500,
                sound=False,
            )
            self._refresh_all(status_msg=f"Connectivity probed ({net_lbl})")
            return

        if action_id == 'clean_settings':
            from resources.lib.routes.tools_settings import CLEAN_SETTINGS
            CLEAN_SETTINGS('', {})
            self._refresh_all(status_msg='Orphaned settings scan finished')
            return

        if action_id == 'configure_network_protocols':
            sy = (self._snapshot or self._load_snapshot())['system']
            choice = control.select_dialog(
                f"{control.ADDON_NAME}: Network Protocols (advancedsettings.xml)",
                [
                    f"Toggle IPv6 (Currently: {sy['ipv6_status']})",
                    f"Toggle HTTP/2 (Currently: {sy['http2_status']})",
                    'Refresh Network Status',
                ],
            )
            from resources.lib.routes import tools_diagnostics
            if choice == 0:
                tools_diagnostics.TOGGLE_IPV6('', {})
            elif choice == 1:
                tools_diagnostics.TOGGLE_HTTP2('', {})
            elif choice == 2:
                tools_diagnostics.UPDATE_NETWORK_STATUS('', {})
            else:
                return
            self._refresh_all(status_msg='Network status updated')
            return

        if action_id == 'refresh_hianime_domains':
            from resources.lib.routes.tools_db import REFRESH_HIANIME_DOMAINS
            REFRESH_HIANIME_DOMAINS('', {})
            self._refresh_all(status_msg='HiAnime mirrors refreshed')
            return

        if action_id == 'refresh_all_domains':
            domains.refresh_domains()
            control.notify(f"{control.ADDON_NAME}: Domains", 'Scraper domains refreshed', time=4000, sound=False)
            self._refresh_all(status_msg='All scraper domains refreshed')
            return

        if action_id == 'clear_scraper_metrics':
            if control.yesno_dialog(
                f"{control.ADDON_NAME}: Reset Scraper Health & Telemetry",
                "Reset all circuit breakers, clear active mirror cooldowns, zero latency "
                "analytics buffers, and purge cached provider scrapes?",
            ):
                database.clear_scraper_metrics()
                control.notify(control.ADDON_NAME, 'Scraper circuits, mirrors & telemetry reset', time=4000, sound=False)
                self._refresh_all(status_msg='Circuits & telemetry reset')
            return

        if action_id == 'inspect_scraper':
            sc_id = str(payload or '')
            if not sc_id:
                return
            choice = control.select_dialog(
                f"{control.ADDON_NAME}: Scraper '{sc_id}'",
                [
                    f"Reset Circuit Breaker & Mirror Cooldowns for '{sc_id}'",
                    'View Full Scraper Analytics Report',
                ],
            )
            if choice == 0:
                from resources.lib.pages import circuit_breaker
                circuit_breaker.reset(sc_id)
                dom_url = domains.get_domain(sc_id)
                if dom_url:
                    domains.clear_mirror_failures(dom_url)
                if sc_id == 'hianime':
                    for m in domains.get_hianime_mirrors():
                        domains.clear_mirror_failures(m)
                control.notify(control.ADDON_NAME, f"Reset circuit & mirrors for '{sc_id}'", time=3500, sound=False)
                self._refresh_all(status_msg=f"Reset '{sc_id}' circuit")
            elif choice == 1:
                self._show_category_report('scrapers')
            return

        if action_id == 'check_db_integrity':
            all_ok, results = database.check_database_integrity()
            self._integrity_results = results
            if all_ok:
                control.notify(
                    f"{control.ADDON_NAME}: Database Integrity",
                    'Integrity check passed across all 6 databases.',
                    time=4500,
                    sound=False,
                )
            else:
                err_msg = '\n'.join(f"• {name}: {status}" for name, status in results.items())
                control.textviewer_dialog('Database Integrity Issues Found', err_msg)
            self._refresh_all(status_msg='Integrity verified' if all_ok else 'Integrity issues detected')
            return

        if action_id == 'vacuum_databases':
            reclaimed = database.vacuum_all_databases()
            reclaimed_str = database._format_db_bytes(reclaimed)
            control.notify(
                f"{control.ADDON_NAME}: Database",
                f"Databases optimized. Reclaimed {reclaimed_str}",
                time=4500,
                sound=False,
            )
            self._refresh_all(status_msg=f"Vacuumed (reclaimed {reclaimed_str})")
            return

        if action_id == 'sync_mappings':
            from resources.lib.routes.tools_db import SYNC_MAPPINGS
            SYNC_MAPPINGS('', {})
            self._refresh_all(status_msg='ID mappings & metadata synced')
            return

        if action_id == 'rebuild_database':
            if control.yesno_dialog(
                f"{control.ADDON_NAME}: Rebuild Database",
                "Rebuild local SQLite sync database (malSync.db) and re-sync watchlists?\n\n"
                "Your addon settings and logins will NOT be touched.",
            ):
                from resources.lib.routes.tools_db import REBUILD_DATABASE
                REBUILD_DATABASE('', {})
                self._refresh_all(status_msg='Database rebuilt')
            return

        if action_id == 'completed_sync':
            from resources.lib.routes.tools_auth import COMPLETED_SYNC
            COMPLETED_SYNC('', {})
            self._refresh_all(status_msg='Completed lists synced')
            return

        if action_id == 'watchlist_drift_auditor':
            from resources.lib.WatchlistIntegration import WATCHLIST_DRIFT_AUDITOR
            WATCHLIST_DRIFT_AUDITOR('', {})
            self._refresh_all(status_msg='Drift audit completed')
            return

        if action_id == 'clear_cache_providers':
            control.setSetting('last_played_source', str(None))
            database.cache_clear_providers()
            self._refresh_all(status_msg='Provider cache cleared')
            return

        if action_id == 'clear_cache_debrid':
            from resources.lib.routes.tools_db import CLEAR_DEBRID_CACHE
            CLEAR_DEBRID_CACHE('', {})
            self._refresh_all(status_msg='Debrid hash cache cleared')
            return

        if action_id == 'clear_cache_metadata':
            database.cache_clear_metadata()
            self._refresh_all(status_msg='Metadata cache cleared')
            return

        if action_id == 'clear_cache_all':
            if control.yesno_dialog(
                f"{control.ADDON_NAME}: Clear All Cache",
                "Purge ALL addon caches, API metadata, debrid hashes, and local watchlist cache?",
            ):
                control.setSetting('last_played_source', str(None))
                database.cache_clear()
                self._refresh_all(status_msg='All caches cleared')
            return

        if action_id == 'clear_selected_fanart':
            from resources.lib.routes.tools_db import CLEAR_SELECTED_FANART
            CLEAR_SELECTED_FANART('', {})
            self._refresh_all(status_msg='Selected fanart updated')
            return

        if action_id == 'clear_search_history':
            database.clearSearchHistory()
            self._refresh_all(status_msg='Search history updated')
            return

        if action_id == 'clear_watch_history':
            from resources.lib.routes.history import CLEAR_WATCH_HISTORY
            CLEAR_WATCH_HISTORY('', {})
            self._refresh_all(status_msg='Watch history updated')
            return

        if action_id == 'backup_settings':
            from resources.lib.ui import settings_manager
            scope = self._prompt_backup_scope('export')
            if scope == 'cancel':
                return
            export_location = control.browse(3, f"{control.ADDON_NAME}: Select Export Directory", 'files')
            if not export_location:
                return
            success, dest_path, count = settings_manager.export_settings(scope, export_location)
            if success:
                control.ok_dialog(
                    control.ADDON_NAME,
                    f"Settings backup created successfully!\n\n"
                    f"Scope: {scope.title()}\n"
                    f"Settings Exported: {count}\n"
                    f"File: {os.path.basename(dest_path)}",
                )
                self._refresh_all(status_msg=f"Exported {count} settings")
            else:
                control.ok_dialog(control.ADDON_NAME, 'Failed to create settings backup.')
            return

        if action_id == 'restore_settings':
            from resources.lib.ui import settings_manager
            scope = self._prompt_backup_scope('import')
            if scope == 'cancel':
                return
            import_file = control.browse(1, f"{control.ADDON_NAME}: Select Backup File", 'files', '.json|.xml')
            if not import_file:
                return
            if not (import_file.endswith('.json') or import_file.endswith('.xml')):
                control.ok_dialog(control.ADDON_NAME, 'Invalid File Type!\nPlease select a valid .json or .xml backup file.')
                return
            if not control.yesno_dialog(
                control.ADDON_NAME,
                f"Restore {scope.title()} settings from:\n{os.path.basename(import_file)}?\n\n"
                f"Existing settings in this scope will be overwritten.",
            ):
                return
            success, count = settings_manager.import_settings(scope, import_file)
            if success:
                control.ok_dialog(
                    control.ADDON_NAME,
                    f"Settings restored successfully!\n\nScope: {scope.title()}\nSettings Restored: {count}",
                )
                control.refresh()
                self._refresh_all(status_msg=f"Restored {count} settings")
            else:
                control.ok_dialog(control.ADDON_NAME, 'Failed to restore settings from selected file.')
            return

        if action_id == 'reset_settings_to_defaults':
            from resources.lib.routes.tools_settings import RESET_SETTINGS_TO_DEFAULTS
            RESET_SETTINGS_TO_DEFAULTS('', {})
            self._refresh_all(status_msg='Settings reset check finished')
            return

        if action_id == 'wipe_addon_data':
            from resources.lib.ui import settings_manager
            wiped = settings_manager.wipe_addon_data(silent=False)
            if wiped:
                self.close()
            else:
                self._refresh_all(status_msg='Factory wipe cancelled')
            return


def open_diagnostics_hub(initial_category='overview', ui_review=False):
    """Display the Settings-style Diagnostics, Health & Maintenance Center modal."""
    cat = str(initial_category or 'overview').strip('/').lower()
    if cat not in VALID_CATEGORIES:
        cat = 'overview'
    try:
        return run_modal(
            DiagnosticsHubDialog,
            'diagnostics_hub.xml',
            control.ADDON_PATH,
            initial_category=cat,
            ui_review=ui_review,
        )
    except Exception as e:
        control.log(f"open_diagnostics_hub WindowXML error: {e}, falling back to legacy select_dialog", 'warning')
        from resources.lib.routes.tools_diagnostics import execute_system_repair, generate_diagnostics_report
        choice = control.select_dialog(
            f"{control.ADDON_NAME}: Diagnostics, Health & Maintenance",
            [
                '[Diagnostics] View System Health Report',
                '[Scrapers] View Scraper Health & Latency Report',
                '[Databases] View Database & Storage Report',
                '[Repair] Execute 1-Click System Repair',
            ],
        )
        if choice == 0:
            control.textviewer_dialog('Otaku System Health & Diagnostics', generate_diagnostics_report())
        elif choice == 1:
            control.textviewer_dialog('Otaku Scraper Health & Latency Dashboard', database.get_scraper_metrics_report())
        elif choice == 2:
            control.textviewer_dialog('Otaku Database & Storage Telemetry', database.get_database_stats())
        elif choice == 3:
            execute_system_repair()
        return None
