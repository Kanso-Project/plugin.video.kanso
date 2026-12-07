# Standardized Otaku Test Bootstrap
import os
import sys

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # Centralized Kodi mock harness  # noqa: F401

import json
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from kodi_profile import KodiProfile
from resources.lib import Main
from resources.lib.pages import Sources, circuit_breaker
from resources.lib.routes import tools_diagnostics, tools_settings
from resources.lib.ui import control, database, diagnostics_telemetry, domains
from resources.lib.ui.router import ROUTES, router_process
from resources.lib.windows.diagnostics_hub import (
    CATEGORY_ORDER,
    DiagnosticsHubDialog,
    open_diagnostics_hub,
)


class _SpyControlList:
    """In-memory ControlList spy verifying in-place updates with zero .reset() calls."""

    def __init__(self):
        self._items = []
        self._selected = 0
        self.reset_called = False

    def addItem(self, item):
        self._items.append(item)

    def removeItem(self, idx):
        if 0 <= idx < len(self._items):
            self._items.pop(idx)

    def reset(self):
        self.reset_called = True
        self._items.clear()
        self._selected = 0

    def size(self):
        return len(self._items)

    def getListItem(self, idx):
        return self._items[idx] if 0 <= idx < len(self._items) else None

    def getSelectedPosition(self):
        return self._selected if self._items else -1

    def selectItem(self, idx):
        self._selected = idx


class TestRealTimeScraperAnalytics(unittest.TestCase):
    """Tests for real-time scraper analytics, hydrated breakers, mirror cooldowns & cache breakdown."""

    def setUp(self):
        circuit_breaker.reset()
        domains.clear_mirror_failures()
        database.clear_scraper_metrics()

    def tearDown(self):
        circuit_breaker.reset()
        domains.clear_mirror_failures()
        database.clear_scraper_metrics()

    def test_database_get_tracks_cache_hit_vs_live_miss(self):
        calls = []

        def _sample_fetch(tag):
            calls.append(tag)
            return {'cached': [{'hash': f'h_{tag}'}], 'uncached': []}

        # 1. Cold miss -> live execution
        res1 = database.get(_sample_fetch, 8, 'miss_test_1', key='nyaa')
        self.assertEqual(len(calls), 1)
        self.assertFalse(database.was_last_get_cache_hit())
        self.assertEqual(res1['cached'][0]['hash'], 'h_miss_test_1')

        # 2. Immediate repeat -> Tier 1 RAM cache hit
        res2 = database.get(_sample_fetch, 8, 'miss_test_1', key='nyaa')
        self.assertEqual(len(calls), 1)
        self.assertTrue(database.was_last_get_cache_hit())
        self.assertEqual(res2['cached'][0]['hash'], 'h_miss_test_1')

        # 3. Bust RAM generation -> Tier 2 SQLite cache hit
        database._bump_mem_generation()
        res3 = database.get(_sample_fetch, 8, 'miss_test_1', key='nyaa')
        self.assertEqual(len(calls), 1)
        self.assertTrue(database.was_last_get_cache_hit())
        self.assertEqual(res3['cached'][0]['hash'], 'h_miss_test_1')

    def test_record_provider_scrape_event_separates_live_latency_from_cache_hits(self):
        database.record_provider_scrape_event('nyaa', 0.80, cache_hit=False, source_count=12, category='torrent')
        database.record_provider_scrape_event('nyaa', 1.40, cache_hit=False, source_count=0, category='torrent')
        database.record_provider_scrape_event('nyaa', 2.20, cache_hit=False, source_count=0, error='HTTP 503', category='torrent')
        # Fast cache hits MUST NOT skew live p50/p90 latency samples
        for _ in range(10):
            database.record_provider_scrape_event('nyaa', 0.002, cache_hit=True, source_count=12, category='torrent')

        snap = database.get_scraper_analytics_snapshot()
        self.assertIn('nyaa', snap)
        st = snap['nyaa']
        self.assertEqual(st['category'], 'torrent')
        self.assertEqual(st['live_scans'], 3)
        self.assertEqual(st['cache_hits'], 10)
        self.assertEqual(st['hits'], 1)
        self.assertEqual(st['empty'], 1)
        self.assertEqual(st['errors'], 1)
        self.assertEqual(st['sample_count'], 3)
        self.assertEqual(st['p50_s'], 1.4)
        self.assertEqual(st['p90_s'], 2.2)
        self.assertAlmostEqual(st['hit_rate_pct'], 33.3, places=1)
        self.assertEqual(st['last_error'], 'HTTP 503')

        # Legacy p90 helper remains synced to live samples only
        p90 = database.get_provider_p90_latencies(min_samples=3)
        self.assertEqual(p90.get('nyaa'), 2.2)

    def test_scraper_metrics_report_hydrates_persisted_circuit_breaker_and_mirror_cooldowns(self):
        # Trip circuit breaker (persists to Window(10000) 'kanso.circuit_breaker')
        for _ in range(4):
            circuit_breaker.record_failure('hianime', category='embed')
        self.assertTrue(circuit_breaker.is_tripped('hianime'))

        # Simulate fresh Python invoker (reuselanguageinvoker=false): wipe in-memory dicts ONLY
        with circuit_breaker._lock:
            circuit_breaker._failures.clear()
            circuit_breaker._cooldown_until.clear()
            circuit_breaker._trip_counts.clear()

        # Also mark a mirror as failing (persists to Window(10000) 'kanso.failed_mirrors')
        domains.mark_mirror_failure('https://hianime.to/', cooldown=300)
        domains._FAILED_MIRRORS.clear()  # Simulate fresh invoker memory

        # Seed real-time analytics and hashed scraper cache row
        database.record_provider_scrape_event('nyaa', 0.95, cache_hit=False, source_count=6, category='torrent')
        database.cache_insert('get_sources_abc123_nyaa', "{'cached': []}")
        database.cache_insert('episode_sources_52991_1', "[{'url': 'https://x'}]")

        failed_mirrors = domains.get_failed_mirrors()
        self.assertIn('https://hianime.to/', failed_mirrors)
        self.assertGreater(failed_mirrors['https://hianime.to/'], 0)

        report = database.get_scraper_metrics_report()
        self.assertIn('Tripped Scrapers (Cooling Down)', report)
        self.assertIn('hianime', report)
        self.assertIn('Mirrors in Failure Cooldown', report)
        self.assertIn('https://hianime.to/', report)
        self.assertIn('Real-Time Provider Analytics', report)
        self.assertIn('p50=0.95s', report)

        breakdown = database.get_cache_breakdown()
        self.assertGreaterEqual(breakdown['provider_rows'], 2)

        # Reset clears circuit breakers, mirror cooldowns, analytics, and provider cache
        database.clear_scraper_metrics()
        self.assertFalse(circuit_breaker.is_tripped('hianime'))
        self.assertEqual(domains.get_failed_mirrors(), {})
        self.assertEqual(database.get_scraper_analytics_snapshot(), {})

    def test_scraper_workers_record_real_time_events_on_live_and_cached_scans(self):
        src_obj = Sources.__new__(Sources)
        src_obj.canceled = False
        src_obj._results_lock = __import__('threading').Lock()
        src_obj.torrentUnCacheSources = []
        src_obj.torrentCacheSources = []
        src_obj.torrentSources = []
        src_obj.hosterSources = []
        src_obj.embedSources = []
        src_obj.remainingProviders = ['nyaa', 'hianime']

        fake_torrent_mod = MagicMock()
        fake_torrent_mod.Sources.return_value.get_sources.return_value = {
            'cached': [{'hash': 'aaa', 'provider': 'nyaa'}],
            'uncached': [],
        }
        fake_embed_mod = MagicMock()
        fake_embed_mod.Sources.return_value.get_sources.return_value = [
            {'url': 'https://embed.example/1', 'provider': 'hianime'},
        ]

        with patch.dict('resources.lib.pages._TORRENT_MODULES', {'nyaa': (fake_torrent_mod, 'nyaa_test_k')}), \
             patch.object(control, 'abort_requested', return_value=False):
            # Live scan (rescrape=True)
            src_obj._torrent_sources_worker('nyaa', 'Frieren', 52991, 1, 'FINISHED', 'tv', True, 1, None)
            # Embed live scan via database.get()
            src_obj._embed_sources_worker('hianime', fake_embed_mod, 'hi_test_k', '', False, 52991, 1, 'tv', False)
            # Embed second scan -> cache hit!
            src_obj.remainingProviders.append('hianime')
            src_obj._embed_sources_worker('hianime', fake_embed_mod, 'hi_test_k', '', False, 52991, 1, 'tv', False)

        analytics = database.get_scraper_analytics_snapshot()
        self.assertEqual(analytics['nyaa']['live_scans'], 1)
        self.assertEqual(analytics['nyaa']['hits'], 1)
        self.assertEqual(analytics['nyaa']['total_sources'], 1)
        self.assertEqual(analytics['hianime']['live_scans'], 1)
        self.assertEqual(analytics['hianime']['cache_hits'], 1)
        self.assertEqual(analytics['hianime']['hits'], 1)


class TestDatabaseAndTelemetryCollector(unittest.TestCase):
    """Tests for 6-DB telemetry/integrity and diagnostics_telemetry collector."""

    def test_database_telemetry_and_integrity_cover_all_six_databases(self):
        tele = database.get_database_telemetry()
        labels = [d['label'] for d in tele['databases']]
        self.assertEqual(len(labels), 6)
        self.assertIn('Cache Database', labels)
        self.assertIn('Correlated Metadata', labels)
        self.assertIn('Static Info Dictionary', labels)

        all_ok, results = database.check_database_integrity()
        self.assertTrue(all_ok)
        self.assertEqual(len(results), 6)
        self.assertIn('Correlated Metadata', results)
        self.assertIn('Static Info Dictionary', results)

        stats_txt = database.get_database_stats()
        self.assertIn('Correlated Metadata', stats_txt)
        self.assertIn('Static Info Dictionary', stats_txt)

    def test_collect_hub_snapshot_and_category_reports(self):
        snap = diagnostics_telemetry.collect_hub_snapshot(include_network=False)
        self.assertIn(snap['health']['grade'], ('HEALTHY', 'DEGRADED', 'ATTENTION'))
        self.assertEqual(len(snap['scrapers']['scrapers']), 12)
        self.assertEqual(len(snap['databases']['databases']), 6)
        self.assertEqual(len(snap['watchlists']['trackers']), 4)
        self.assertGreater(snap['backup']['canonical_settings_count'], 400)

        for cat_id, _, _ in CATEGORY_ORDER:
            heading, body = diagnostics_telemetry.build_category_report(cat_id, snapshot=snap)
            self.assertTrue(heading)
            self.assertGreater(len(body), 40, f"Category {cat_id} report unexpectedly short")

        # Relative age formatting
        self.assertEqual(diagnostics_telemetry.format_relative_age(0), 'never')
        self.assertTrue(diagnostics_telemetry.format_relative_age(int(time.time()) - 15).endswith('s ago'))
        self.assertTrue(diagnostics_telemetry.format_relative_age(int(time.time()) - 180).endswith('m ago'))
        self.assertTrue(diagnostics_telemetry.format_relative_age(int(time.time()) - 7200).endswith('h ago'))
        self.assertTrue(diagnostics_telemetry.format_relative_age(int(time.time()) - 172800).endswith('d ago'))

    def test_probe_connectivity_and_solver(self):
        control.setBool('fs_enable', True)
        control.setSetting('fs_url', 'http://localhost:8191/v1')
        fake_resp = MagicMock(status_code=200)
        with patch('resources.lib.ui.domains.is_internet_available', return_value=True), \
             patch('resources.lib.ui.client.get', return_value=fake_resp):
            res = diagnostics_telemetry.probe_connectivity_and_solver()
        self.assertTrue(res['internet_ok'])
        self.assertTrue(res['flaresolverr_ok'])
        self.assertIn('ONLINE (HTTP 200)', res['flaresolverr_status'])
        control.setBool('fs_enable', False)

    def test_token_expiry_status_reads_integer_settings_without_string_type_error(self):
        """All *.expiry settings are type=integer; _token_expiry_status must use getInt() under strict Kodi 22 settings."""
        with KodiProfile('22', strict_settings=True):
            future_ts = int(time.time()) + 3600
            control.setInt('mal.expiry', future_ts)
            control.setInt('kitsu.expiry', 0)
            status_mal, rem_mal = diagnostics_telemetry._token_expiry_status('mal.expiry')
            status_kitsu, rem_kitsu = diagnostics_telemetry._token_expiry_status('kitsu.expiry')
            self.assertEqual(status_mal, 'valid')
            self.assertGreater(rem_mal, 3500)
            self.assertEqual(status_kitsu, 'n/a')
            self.assertIsNone(rem_kitsu)

    def test_filecache_memorysize_128mb_32bit_arm_threshold(self):
        """32-bit ARM filecache.memorysize <= 128 MB passes cleanly; > 128 MB triggers a warning."""
        with patch.object(control, 'is_32bit_process', return_value=True), \
             patch.object(control, 'get_process_memory_mb', return_value={'rss_mb': 420.0, 'vmsize_mb': 1100.0}), \
             patch.object(control, 'jsonrpc', return_value={'result': {'value': 128}}):
            snap_ok = diagnostics_telemetry.collect_hub_snapshot(include_network=False)
        self.assertFalse(snap_ok['system']['filecache_warning'])
        self.assertFalse(any('filecache.memorysize' in msg for _, msg in snap_ok['health']['issues']))

        with patch.object(control, 'is_32bit_process', return_value=True), \
             patch.object(control, 'get_process_memory_mb', return_value={'rss_mb': 420.0, 'vmsize_mb': 1100.0}), \
             patch.object(control, 'jsonrpc', return_value={'result': {'value': 256}}):
            snap_warn = diagnostics_telemetry.collect_hub_snapshot(include_network=False)
        self.assertTrue(snap_warn['system']['filecache_warning'])
        self.assertTrue(any('filecache.memorysize=256 MB > 128 MB' in msg for _, msg in snap_warn['health']['issues']))

    def test_animepahe_mirrors_exclude_redundant_redirect_domains(self):
        """animepahe.com/.org redirect to animepahe.pw; keep only animepahe.pw in default mirrors."""
        from resources.lib.ui import domains
        self.assertEqual(domains.DEFAULT_DOMAINS['animepahe_mirrors'], ['https://animepahe.pw/'])


class TestDiagnosticsHubModalAndRoutes(unittest.TestCase):
    """Strict Kodi 22 WindowXML modal tests + route parity & Tools Menu cleanup tests."""

    def test_diagnostics_hub_strict_kodi22_skin_controls_and_in_place_switching(self):
        with KodiProfile('22', strict_skin_controls=True):
            dlg = DiagnosticsHubDialog(
                'diagnostics_hub.xml',
                control.ADDON_PATH,
                initial_category='overview',
                ui_review=True,
            )
            cat_spy = _SpyControlList()
            detail_spy = _SpyControlList()

            def _get_ctrl(cid):
                if cid == 1000:
                    return cat_spy
                if cid == 2000:
                    return detail_spy
                return MagicMock()

            dlg.getControl = _get_ctrl
            dlg.setFocusId = MagicMock()
            dlg.getFocusId = MagicMock(return_value=1000)

            dlg.onInit()
            self.assertEqual(cat_spy.size(), 6)
            self.assertGreaterEqual(detail_spy.size(), 6)
            self.assertEqual(dlg.getProperty('hub.health_state'), 'HEALTHY')
            self.assertFalse(cat_spy.reset_called)
            self.assertFalse(detail_spy.reset_called)
            dlg.setFocusId.assert_called_with(1000)

            # Browse all 6 categories via D-pad Down on Left Rail (in-place mutation, zero reset())
            down_act = MagicMock()
            down_act.getId.return_value = 4
            for idx, (cid, _title, _desc) in enumerate(CATEGORY_ORDER):
                cat_spy.selectItem(idx)
                dlg.onAction(down_act)
                self.assertEqual(dlg.active_category, cid)
                self.assertGreaterEqual(detail_spy.size(), 4, f"Category {cid} must populate rows")
                self.assertTrue(dlg.getProperty('hub.kpi1_label'))
                self.assertTrue(dlg.getProperty('hub.category_heading'))

            self.assertFalse(cat_spy.reset_called)
            self.assertFalse(detail_spy.reset_called)

            # Clicking sidebar focuses detail list 2000
            dlg.onClick(1000)
            dlg.setFocusId.assert_called_with(2000)

            # Clicking 3001 refreshes live telemetry in-place
            dlg.onClick(3001)
            self.assertIn('Live telemetry refreshed', dlg.getProperty('hub.status_bar'))
            self.assertFalse(detail_spy.reset_called)

            # Clicking 3002 opens scrollable category text report
            with patch.object(control, 'textviewer_dialog') as mock_tv:
                dlg.onClick(3002)
            mock_tv.assert_called_once()

            # Android TV Action 216 closes dialog cleanly
            dlg.close = MagicMock()
            back_216 = MagicMock()
            back_216.getId.return_value = 216
            dlg.onAction(back_216)
            dlg.close.assert_called_once()

            # Button 3003 closes dialog cleanly
            dlg.close.reset_mock()
            dlg.onClick(3003)
            dlg.close.assert_called_once()

            dlg.cleanup()
            self.assertIsNone(dlg._cat_list)
            self.assertIsNone(dlg._detail_list)

    def test_diagnostics_hub_executes_all_fifteen_overhauled_actions(self):
        dlg = DiagnosticsHubDialog('diagnostics_hub.xml', control.ADDON_PATH, ui_review=True)
        dlg._cat_list = _SpyControlList()
        dlg._detail_list = _SpyControlList()
        dlg._refresh_all = MagicMock()
        dlg.close = MagicMock()

        # 1. System Health report & repair & connectivity probe
        with patch.object(control, 'textviewer_dialog') as mock_tv:
            dlg._execute_action('view_diagnostics_report')
            mock_tv.assert_called_once()

        with patch.object(control, 'yesno_dialog', return_value=True), \
             patch('resources.lib.routes.tools_diagnostics.execute_system_repair') as mock_rep:
            dlg._execute_action('run_system_repair')
            mock_rep.assert_called_once()

        with patch('resources.lib.ui.diagnostics_telemetry.probe_connectivity_and_solver',
                   return_value={'internet_ok': True, 'flaresolverr_status': 'DISABLED'}), \
             patch.object(control, 'notify') as mock_not:
            dlg._execute_action('probe_connectivity')
            mock_not.assert_called_once()

        # 2. Scrapers & Mirrors
        with patch.object(control, 'yesno_dialog', return_value=True), \
             patch.object(database, 'clear_scraper_metrics') as mock_csm, \
             patch.object(control, 'notify'):
            dlg._execute_action('clear_scraper_metrics')
            mock_csm.assert_called_once()

        with patch('resources.lib.routes.tools_db.REFRESH_HIANIME_DOMAINS') as mock_hi:
            dlg._execute_action('refresh_hianime_domains')
            mock_hi.assert_called_once()

        with patch.object(control, 'select_dialog', return_value=0), \
             patch.object(circuit_breaker, 'reset') as mock_cb_rst, \
             patch.object(domains, 'clear_mirror_failures') as mock_mf_clr, \
             patch.object(control, 'notify'):
            dlg._execute_action('inspect_scraper', 'hianime')
            mock_cb_rst.assert_called_once_with('hianime')
            self.assertGreaterEqual(mock_mf_clr.call_count, 1)

        # 3. Databases: integrity, vacuum, sync_mappings, rebuild_database
        with patch.object(database, 'check_database_integrity', return_value=(True, {'Cache Database': 'ok'})), \
             patch.object(control, 'notify') as mock_int_not:
            dlg._execute_action('check_db_integrity')
            mock_int_not.assert_called_once()
            self.assertEqual(dlg._integrity_results, {'Cache Database': 'ok'})

        with patch.object(database, 'vacuum_all_databases', return_value=2048), \
             patch.object(control, 'notify') as mock_vac_not:
            dlg._execute_action('vacuum_databases')
            mock_vac_not.assert_called_once()

        with patch('resources.lib.routes.tools_db.SYNC_MAPPINGS') as mock_sm:
            dlg._execute_action('sync_mappings')
            mock_sm.assert_called_once()

        with patch.object(control, 'yesno_dialog', return_value=True), \
             patch('resources.lib.routes.tools_db.REBUILD_DATABASE') as mock_rb:
            dlg._execute_action('rebuild_database')
            mock_rb.assert_called_once()

        # 4. Watchlists: completed_sync, drift_auditor, telemetry
        with patch('resources.lib.routes.tools_auth.COMPLETED_SYNC') as mock_cs:
            dlg._execute_action('completed_sync')
            mock_cs.assert_called_once()

        with patch('resources.lib.WatchlistIntegration.WATCHLIST_DRIFT_AUDITOR') as mock_da:
            dlg._execute_action('watchlist_drift_auditor')
            mock_da.assert_called_once()

        # 5. Cache & Cleanup: providers, debrid, metadata, all, fanart, search, watch history
        with patch.object(database, 'cache_clear_providers') as mock_ccp:
            dlg._execute_action('clear_cache_providers')
            mock_ccp.assert_called_once()

        with patch('resources.lib.routes.tools_db.CLEAR_DEBRID_CACHE') as mock_cdc:
            dlg._execute_action('clear_cache_debrid')
            mock_cdc.assert_called_once()

        with patch.object(database, 'cache_clear_metadata') as mock_ccm:
            dlg._execute_action('clear_cache_metadata')
            mock_ccm.assert_called_once()

        with patch.object(control, 'yesno_dialog', return_value=True), \
             patch.object(database, 'cache_clear') as mock_cca:
            dlg._execute_action('clear_cache_all')
            mock_cca.assert_called_once()

        with patch('resources.lib.routes.tools_db.CLEAR_SELECTED_FANART') as mock_csf:
            dlg._execute_action('clear_selected_fanart')
            mock_csf.assert_called_once()

        with patch.object(database, 'clearSearchHistory') as mock_csh:
            dlg._execute_action('clear_search_history')
            mock_csh.assert_called_once_with()

        with patch('resources.lib.routes.history.CLEAR_WATCH_HISTORY') as mock_cwh:
            dlg._execute_action('clear_watch_history')
            mock_cwh.assert_called_once()

        # 6. Backup, Restore, Safe Reset & Wipe Addon Data
        with tempfile.TemporaryDirectory() as tmpdir:
            bfile = os.path.join(tmpdir, 'otaku_backup.json')
            with patch.object(control, 'select_dialog', return_value=0), \
                 patch.object(control, 'browse', return_value=tmpdir), \
                 patch('resources.lib.ui.settings_manager.export_settings', return_value=(True, bfile, 42)) as mock_exp, \
                 patch.object(control, 'ok_dialog') as mock_ok:
                dlg._execute_action('backup_settings')
                mock_exp.assert_called_once_with('all', tmpdir)
                mock_ok.assert_called_once()

            with patch.object(control, 'select_dialog', return_value=2), \
                 patch.object(control, 'browse', return_value=bfile), \
                 patch.object(control, 'yesno_dialog', return_value=True), \
                 patch('resources.lib.ui.settings_manager.import_settings', return_value=(True, 18)) as mock_imp, \
                 patch.object(control, 'ok_dialog') as mock_ok2, \
                 patch.object(control, 'refresh'):
                dlg._execute_action('restore_settings')
                mock_imp.assert_called_once_with('settings', bfile)
                mock_ok2.assert_called_once()

        with patch('resources.lib.routes.tools_settings.RESET_SETTINGS_TO_DEFAULTS') as mock_rst:
            dlg._execute_action('reset_settings_to_defaults')
            mock_rst.assert_called_once()

        with patch('resources.lib.ui.settings_manager.wipe_addon_data', return_value=True) as mock_wipe:
            dlg._execute_action('wipe_addon_data')
            mock_wipe.assert_called_once_with(silent=False)
            dlg.close.assert_called_once()

    def test_routes_registration_backup_restore_aliases_and_hub_dispatch(self):
        # All routes (new + legacy + fixed backup_settings / restore_settings) are registered
        registered_exact = {r.path for r in ROUTES if not r.wildcard}
        for route_name in (
            'diagnostics_hub', 'system_health_diagnostics', 'backup_settings', 'restore_settings',
            'export_settings', 'import_settings', 'clear_cache', 'rebuild_database', 'database_stats',
            'scraper_stats', 'vacuum_databases', 'check_db_integrity', 'sync_mappings',
            'wipe_addon_data', 'completed_sync', 'watchlist_drift_auditor', 'watchlist_telemetry',
            'clear_selected_fanart', 'clear_search_history', 'clear_watch_history',
        ):
            self.assertIn(route_name, registered_exact, f"Missing route: {route_name}")

        # diagnostics_hub & diagnostics_hub/scrapers dispatch to open_diagnostics_hub
        with patch('resources.lib.windows.diagnostics_hub.open_diagnostics_hub') as mock_open, \
             patch.object(control, 'exit_code'):
            router_process('diagnostics_hub', {})
            mock_open.assert_called_with(initial_category='overview')

            router_process('diagnostics_hub/scrapers', {})
            mock_open.assert_called_with(initial_category='scrapers')

            # system_health_diagnostics opens hub by default
            mock_open.reset_mock()
            router_process('system_health_diagnostics', {})
            mock_open.assert_called_with(initial_category='overview')

        # system_health_diagnostics?legacy=true still works via legacy select_dialog
        with patch.object(control, 'select_dialog', return_value=0), \
             patch.object(control, 'textviewer_dialog') as mock_tv, \
             patch.object(control, 'exit_code'):
            tools_diagnostics.SYSTEM_HEALTH_DIAGNOSTICS('', {'legacy': 'true'})
            mock_tv.assert_called_once()

        # Previously dead routes backup_settings & restore_settings now dispatch cleanly
        with patch('resources.lib.windows.settings_backup.show_settings_backup_dialog', return_value='cancel') as mock_sb, \
             patch.object(control, 'exit_code'):
            router_process('backup_settings', {})
            mock_sb.assert_called_with(mode='export')
            router_process('restore_settings', {})
            mock_sb.assert_called_with(mode='import')

        # Fallback path when WindowXML fails in open_diagnostics_hub
        with patch('resources.lib.windows.diagnostics_hub.run_modal', side_effect=RuntimeError('No skin')), \
             patch.object(control, 'select_dialog', return_value=1), \
             patch.object(control, 'textviewer_dialog') as mock_fb_tv:
            open_diagnostics_hub('scrapers')
            mock_fb_tv.assert_called_once()

        # UI_REVIEW_WINDOW supports diagnostics_hub target
        with patch.object(control, 'end_directory'), \
             patch.object(control, 'exit_code'), \
             patch('resources.lib.windows.diagnostics_hub.open_diagnostics_hub') as mock_ui_open:
            tools_diagnostics.UI_REVIEW_WINDOW('diagnostics_hub', {'category': 'databases'})
            mock_ui_open.assert_called_once_with(initial_category='databases', ui_review=True)

        # Clean Tools Menu structure (11 items in exact order, no duplicates/removed entries)
        tools_items = Main.get_menu_items('tools')
        self.assertEqual(
            [u for _, u, _, _ in tools_items],
            [
                'settings',
                'open_service_settings',
                'open_subtitle_service_settings',
                'open_scraper_service_settings',
                'diagnostics_hub',
                'change_log',
                'sort_select',
                'source_filter',
                'my_cloud',
                'download_manager',
                'setup_wizard',
            ],
        )


if __name__ == '__main__':
    unittest.main()
