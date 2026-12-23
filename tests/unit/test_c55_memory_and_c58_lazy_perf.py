# -*- coding: utf-8 -*-
"""Hermetic unit tests for P0 C-55/C-59 32-bit memory hardening and P1 C-58 lazy route performance."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401,E402

from resources.lib import Main  # noqa: E402
from resources.lib.ui import control, database, database_sync, utils  # noqa: E402


class TestC55MemoryHardening(unittest.TestCase):
    """C-55/C-59: 32-bit ARM critical tier, guarded VACUUM, SQLite pressure clamping & teardown hygiene."""

    def setUp(self):
        for prop in (
            control._MEMORY_PRESSURE_PROP,
            control._MEMORY_CRITICAL_PROP,
            control._MEMORY_CRITICAL_NOTIFIED_PROP,
            control._MEMORY_CONCURRENCY_PROP,
        ):
            control.clearGlobalProp(prop)
        control.setInt('general.memory_watermark_mb', 900)

    def tearDown(self):
        for prop in (
            control._MEMORY_PRESSURE_PROP,
            control._MEMORY_CRITICAL_PROP,
            control._MEMORY_CRITICAL_NOTIFIED_PROP,
            control._MEMORY_CONCURRENCY_PROP,
        ):
            control.clearGlobalProp(prop)
        control.setInt('general.memory_watermark_mb', 900)
        database.close_thread_connections()

    def _write_status(self, tmpdir, rss_mb, vmsize_mb, vmpeak_mb=None, threads=None, name='status'):
        p = os.path.join(tmpdir, name)
        lines = [
            f"VmSize:\t{int(vmsize_mb * 1024)} kB",
            f"VmRSS:\t{int(rss_mb * 1024)} kB",
        ]
        if vmpeak_mb is not None:
            lines.append(f"VmPeak:\t{int(vmpeak_mb * 1024)} kB")
        if threads is not None:
            lines.append(f"Threads:\t{int(threads)}")
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        return p

    def test_critical_tier_parses_vmpeak_threads_notifies_once_and_skips_during_playback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            crit_path = self._write_status(tmpdir, rss_mb=1120, vmsize_mb=3250, vmpeak_mb=3350, threads=42)
            mem = control.get_process_memory_mb(status_path=crit_path)
            self.assertEqual(mem['vmpeak_mb'], 3350.0)
            self.assertEqual(mem['threads'], 42)

            # Negative: while video is playing, critical toast must NOT interrupt playback
            mock_player_playing = MagicMock()
            mock_player_playing.isPlaying.return_value = True
            with patch.object(control, 'get_device_ram_mb', return_value=2912), \
                 patch('resources.lib.ui.system_info.xbmc.Player', return_value=mock_player_playing), \
                 patch.object(control, 'notify') as mock_notify:
                res1 = control.enforce_memory_watermark(
                    context='service_watchdog', status_path=crit_path, force_32bit=True, trim_fn=lambda: True
                )
            self.assertTrue(res1['triggered'])
            self.assertTrue(res1['critical'])
            self.assertEqual(control.getGlobalProp(control._MEMORY_CRITICAL_PROP), 'true')
            self.assertEqual(control.getGlobalProp(control._MEMORY_CRITICAL_NOTIFIED_PROP), '')
            mock_notify.assert_not_called()

            # Happy: when idle, toast fires once and sets session sentinel
            mock_player_idle = MagicMock()
            mock_player_idle.isPlaying.return_value = False
            with patch.object(control, 'get_device_ram_mb', return_value=2912), \
                 patch('resources.lib.ui.system_info.xbmc.Player', return_value=mock_player_idle), \
                 patch.object(control, 'notify') as mock_notify:
                res2 = control.enforce_memory_watermark(
                    context='service_watchdog', status_path=crit_path, force_32bit=True, trim_fn=lambda: True
                )
                # Second call must NOT re-notify in the same session
                control.enforce_memory_watermark(
                    context='service_watchdog', status_path=crit_path, force_32bit=True, trim_fn=lambda: True
                )
            self.assertTrue(res2['critical'])
            mock_notify.assert_called_once()
            self.assertEqual(control.getGlobalProp(control._MEMORY_CRITICAL_NOTIFIED_PROP), 'true')

            # Hysteresis clears both pressure and critical flags
            low_path = self._write_status(tmpdir, rss_mb=650, vmsize_mb=1900)
            with patch.object(control, 'get_device_ram_mb', return_value=2912):
                res_rec = control.enforce_memory_watermark(
                    context='service_watchdog', status_path=low_path, force_32bit=True
                )
            self.assertTrue(res_rec['recovered'])
            self.assertEqual(control.getGlobalProp(control._MEMORY_PRESSURE_PROP), '')
            self.assertEqual(control.getGlobalProp(control._MEMORY_CRITICAL_PROP), '')

    def test_should_defer_heavy_db_maintenance_matrix(self):
        # 64-bit host never defers
        defer_64, _ = control.should_defer_heavy_db_maintenance(force_32bit=False)
        self.assertFalse(defer_64)

        # 32-bit property flags defer immediately
        control.setGlobalProp(control._MEMORY_PRESSURE_PROP, 'true')
        defer_p, reason_p = control.should_defer_heavy_db_maintenance(force_32bit=True)
        self.assertTrue(defer_p)
        self.assertEqual(reason_p, 'memory_pressure_prop')
        control.clearGlobalProp(control._MEMORY_PRESSURE_PROP)

        control.setGlobalProp(control._MEMORY_CRITICAL_PROP, 'true')
        defer_c, reason_c = control.should_defer_heavy_db_maintenance(force_32bit=True)
        self.assertTrue(defer_c)
        self.assertEqual(reason_c, 'memory_critical_prop')
        control.clearGlobalProp(control._MEMORY_CRITICAL_PROP)

        # Live /proc/self/status checks (>= 85% RSS or VmSize defers; below 85% allows; missing allows)
        with tempfile.TemporaryDirectory() as tmpdir:
            low = self._write_status(tmpdir, rss_mb=500, vmsize_mb=1500, name='low.status')
            high_rss = self._write_status(tmpdir, rss_mb=830, vmsize_mb=1500, name='high_rss.status')
            high_vm = self._write_status(tmpdir, rss_mb=500, vmsize_mb=2500, name='high_vm.status')
            with patch.object(control, 'get_device_ram_mb', return_value=2912):
                self.assertEqual(control.should_defer_heavy_db_maintenance(status_path=low, force_32bit=True), (False, ''))
                d_rss, r_rss = control.should_defer_heavy_db_maintenance(status_path=high_rss, force_32bit=True)
                self.assertTrue(d_rss)
                self.assertIn('rss=', r_rss)
                d_vm, r_vm = control.should_defer_heavy_db_maintenance(status_path=high_vm, force_32bit=True)
                self.assertTrue(d_vm)
                self.assertIn('vmsize=', r_vm)
                self.assertEqual(
                    control.should_defer_heavy_db_maintenance(status_path='/nonexistent/status', force_32bit=True),
                    (False, ''),
                )

    def test_guarded_vacuum_skips_vacuum_under_32bit_memory_pressure(self):
        """All 4 SQLite VACUUM sites downgrade to PASSIVE checkpoint + shrink_memory under pressure."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, 'test_vac.db')
            conn = sqlite3.connect(db_path)
            conn.execute('CREATE TABLE cache (key TEXT UNIQUE, value TEXT, date INTEGER)')
            conn.execute("INSERT INTO cache VALUES ('k', 'v', 1)")
            conn.commit()
            conn.close()

            executed_sql = []

            class _SpyCursor:
                def __init__(self, real_cur):
                    self._cur = real_cur
                    self.connection = real_cur.connection

                def execute(self, sql, *args, **kwargs):
                    executed_sql.append(str(sql).strip().upper())
                    return self._cur.execute(sql, *args, **kwargs)

                def __getattr__(self, name):
                    return getattr(self._cur, name)

            real_sql = database.SQL

            class _SpySQL:
                def __init__(self, path, *args, **kwargs):
                    self._inner = real_sql(path, *args, **kwargs)

                def __enter__(self):
                    return _SpyCursor(self._inner.__enter__())

                def __exit__(self, *exc):
                    return self._inner.__exit__(*exc)

            # 1. telemetry.vacuum_all_databases() defers VACUUM under pressure
            with patch.object(control, 'should_defer_heavy_db_maintenance', return_value=(True, 'memory_pressure_prop')), \
                 patch.object(control, 'cacheFile', db_path), \
                 patch.object(control, 'malSyncDB', os.path.join(tmpdir, 'missing1.db')), \
                 patch.object(control, 'searchHistoryDB', os.path.join(tmpdir, 'missing2.db')), \
                 patch.object(database, 'SQL', _SpySQL):
                database.vacuum_all_databases()
            self.assertNotIn('VACUUM', executed_sql)
            self.assertIn('PRAGMA WAL_CHECKPOINT(PASSIVE)', executed_sql)
            self.assertIn('PRAGMA SHRINK_MEMORY', executed_sql)

            # 2. cache_clear() defers VACUUM under pressure
            executed_sql.clear()
            with patch.object(control, 'should_defer_heavy_db_maintenance', return_value=(True, 'memory_pressure_prop')), \
                 patch.object(control, 'cacheFile', db_path), \
                 patch.object(database, 'SQL', _SpySQL), \
                 patch.object(database, '_init_cache_table'), \
                 patch.object(database, 'clear_watchlist_cache'), \
                 patch.object(database, 'clear_watchlist_activity'), \
                 patch.object(database, 'clear_anilist_enrichment'), \
                 patch.object(control, 'notify'):
                database.cache_clear()
            self.assertNotIn('VACUUM', executed_sql)
            self.assertIn('PRAGMA SHRINK_MEMORY', executed_sql)

            # 3. clearSearchHistory() defers VACUUM under pressure
            executed_sql.clear()
            s_path = os.path.join(tmpdir, 'search.db')
            sconn = sqlite3.connect(s_path)
            sconn.execute('CREATE TABLE anime (value TEXT UNIQUE)')
            sconn.commit()
            sconn.close()
            with patch.object(control, 'should_defer_heavy_db_maintenance', return_value=(True, 'memory_pressure_prop')), \
                 patch.object(control, 'searchHistoryDB', s_path), \
                 patch.object(control, 'yesno_dialog', return_value=True), \
                 patch.object(control, 'refresh'), \
                 patch.object(control, 'notify'), \
                 patch.object(database, 'SQL', _SpySQL):
                database.clearSearchHistory()
            self.assertNotIn('VACUUM', executed_sql)
            self.assertIn('PRAGMA SHRINK_MEMORY', executed_sql)

            # 4. SyncDatabase.re_build_database() defers VACUUM under pressure
            executed_sql.clear()
            m_path = os.path.join(tmpdir, 'malSync.db')
            mconn = sqlite3.connect(m_path)
            mconn.execute('CREATE TABLE activities (sync_id INTEGER PRIMARY KEY, otaku_version TEXT)')
            mconn.commit()
            mconn.close()
            sync_db = database_sync.SyncDatabase.__new__(database_sync.SyncDatabase)
            sync_db._create_all_tables = MagicMock()
            sync_db.set_base_activites = MagicMock()
            sync_db.refresh_activites = MagicMock()
            fake_svc = MagicMock()
            with patch.object(control, 'should_defer_heavy_db_maintenance', return_value=(True, 'memory_pressure_prop')), \
                 patch.object(control, 'malSyncDB', m_path), \
                 patch.object(database_sync, 'SQL', _SpySQL), \
                 patch.dict(sys.modules, {'service': fake_svc}):
                sync_db.re_build_database(silent=True)
            self.assertNotIn('VACUUM', executed_sql)
            self.assertIn('PRAGMA SHRINK_MEMORY', executed_sql)

    def test_sqlite_pressure_clamps_rw_cache_and_disables_ram_temp_store(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, 'pressured.db')
            control.setGlobalProp(control._MEMORY_PRESSURE_PROP, 'true')
            control.setInt('db.sqlite.cache_size_mb', 32)
            control.setBool('db.sqlite.temp_store_ram', True)
            database.close_thread_connections()

            with patch.object(control, 'is_low_memory', return_value=True):
                with database.SQL(db_path) as cur:
                    cur.execute('PRAGMA cache_size')
                    self.assertEqual(cur.fetchone()['cache_size'], -4096)
                    cur.execute('PRAGMA temp_store')
                    self.assertNotEqual(cur.fetchone()['temp_store'], 2)
                self.assertGreaterEqual(database.shrink_thread_connections(), 1)
            database.close_thread_connections()

    def test_clean_memory_and_cleanup_do_not_eagerly_import_unloaded_modules(self):
        saved_bw = sys.modules.pop('resources.lib.windows.base_window', None)
        try:
            control.clean_memory(trim_fn=lambda: False)
            self.assertNotIn('resources.lib.windows.base_window', sys.modules)
        finally:
            if saved_bw is not None:
                sys.modules['resources.lib.windows.base_window'] = saved_bw


class TestC58LazyImportsAndInvokerReuse(unittest.TestCase):
    """C-58: Static menu zero-DB lazy import fan-out, invoker-safe plugin_url, and per-flavor WatchlistFlavor."""

    def test_static_menu_routes_skip_heavy_imports_in_lazy_dispatch_subprocess(self):
        """Fresh interpreter under set_lazy_dispatch(True) must load <= 3 app modules on root/tv_shows/trending."""
        svc_lib = os.path.join(os.path.dirname(_REPO_ROOT), 'service.kanso', 'resources', 'lib')
        code = (
            "import json, sys\n"
            f"sys.path.insert(0, {_REPO_ROOT!r})\n"
            f"sys.path.insert(0, {_TESTS_DIR!r})\n"
            f"sys.path.insert(0, {svc_lib!r})\n"
            "import conftest\n"
            "from resources.lib.ui import control\n"
            "from resources.lib.ui.router import set_lazy_dispatch, ensure_route_loaded\n"
            "set_lazy_dispatch(True)\n"
            "before = set(sys.modules)\n"
            "ensure_route_loaded('tv_shows')\n"
            "added = sorted(m for m in (set(sys.modules) - before) if m.startswith('resources.'))\n"
            "control.cleanup()\n"
            "after_cleanup = sorted(m for m in (set(sys.modules) - before) if m.startswith('resources.'))\n"
            "print(json.dumps({'added': added, 'after_cleanup': after_cleanup}))\n"
        )
        out = subprocess.check_output([sys.executable, '-c', code], text=True).strip()
        import json
        payload = json.loads(out)
        self.assertEqual(payload['added'], ['resources.lib.Main', 'resources.lib.ui.utils'])
        self.assertEqual(payload['after_cleanup'], ['resources.lib.Main', 'resources.lib.ui.utils'])

    def test_main_add_watchlist_matches_metadata_and_lazy_proxies_load_on_access(self):
        with patch.object(control, 'enabled_watchlists', return_value=['anilist', 'mal', 'unknown']), \
             patch.object(control, 'getSetting', side_effect=lambda k, d='': 'Alice' if k == 'anilist.username' else ''):
            all_items = Main.add_watchlist([])
            self.assertEqual(all_items, [
                ("Alice's AniList", 'watchlist/anilist', 'anilist.png', {}),
                ('MyAnimeList Watchlist', 'watchlist/mal', 'myanimelist.png', {}),
            ])
            only_mal = Main.add_watchlist([], flavor_name='mal')
            self.assertEqual(only_mal, [('MyAnimeList Watchlist', 'watchlist/mal', 'myanimelist.png', {})])

        # Exercise lazy proxy classes directly (verifying attribute delegation)
        proxy_mod = Main._LazyModuleProxy('resources.lib.MetaBrowser')
        self.assertTrue(hasattr(proxy_mod, 'get_anime_init'))
        proxy_utils = utils._LazyUtilsModule('resources.lib.ui.database')
        self.assertTrue(hasattr(proxy_utils, 'get_mappings'))
        proxy_browser = Main._LazyBrowserProxy()
        with patch.object(Main.MetaBrowser, 'BROWSER', MagicMock(marker='ok')):
            self.assertEqual(proxy_browser.marker, 'ok')

    def test_current_plugin_url_tracks_sys_argv_and_respects_test_patches(self):
        orig_url = Main.plugin_url
        orig_init = Main._INITIAL_PLUGIN_URL
        try:
            Main.plugin_url = orig_init
            with patch.object(sys, 'argv', ['plugin://plugin.video.kanso/trending_tv_show', '1', '']):
                self.assertEqual(Main._current_plugin_url(), 'trending_tv_show')
            with patch.object(sys, 'argv', ['plugin://plugin.video.kanso/popular_movie', '2', '']):
                self.assertEqual(Main._current_plugin_url(), 'popular_movie')
            # Explicit test monkeypatch on Main.plugin_url still takes precedence
            Main.plugin_url = 'voted_ova'
            self.assertEqual(Main._current_plugin_url(), 'voted_ova')
        finally:
            Main.plugin_url = orig_url

    def test_draw_browser_page_skips_multipage_enqueue_under_memory_pressure(self):
        control.setGlobalProp(control._MEMORY_PRESSURE_PROP, 'true')
        try:
            mock_method = MagicMock(return_value=[{'name': 'Show 1'}])
            with patch.object(Main, 'BROWSER', MagicMock(get_trending=mock_method)), \
                 patch.object(Main.database, 'enqueue_multipage_job') as mock_enq, \
                 patch.object(control, 'draw_items'), \
                 patch.object(control, 'schedule_next_page_prefetch'):
                Main._draw_browser_page('get_trending', 'trending', {'page': '1'})
            mock_enq.assert_not_called()
        finally:
            control.clearGlobalProp(control._MEMORY_PRESSURE_PROP)

    def test_watchlist_flavor_lazy_getattr_and_on_demand_loading(self):
        import resources.lib.WatchlistFlavor as wlf_pkg

        # Accessing a known flavor attribute lazily resolves it; unknown raises AttributeError
        al_mod = getattr(wlf_pkg, 'AniList')
        self.assertTrue(hasattr(al_mod, 'AniListWLF'))
        with self.assertRaises(AttributeError):
            getattr(wlf_pkg, 'NoSuchFlavorModule')

        # Subprocess isolation: requesting 'anilist' must NOT import Kitsu, MyAnimeList, or Simkl
        svc_lib = os.path.join(os.path.dirname(_REPO_ROOT), 'service.kanso', 'resources', 'lib')
        code = (
            "import json, sys\n"
            f"sys.path.insert(0, {_REPO_ROOT!r})\n"
            f"sys.path.insert(0, {_TESTS_DIR!r})\n"
            f"sys.path.insert(0, {svc_lib!r})\n"
            "import conftest\n"
            "from resources.lib.WatchlistFlavor import WatchlistFlavor\n"
            "from resources.lib.ui import control\n"
            "control.setBool('anilist.enabled', True)\n"
            "control.setSetting('anilist.token', 'tok')\n"
            "fl = WatchlistFlavor.get_flavor_by_name('anilist')\n"
            "loaded = sorted(m.rsplit('.', 1)[-1] for m in sys.modules if m.startswith('resources.lib.WatchlistFlavor.') and not m.endswith('WatchlistFlavorBase'))\n"
            "print(json.dumps({'name': fl.flavor_name if fl else None, 'loaded': loaded}))\n"
        )
        import json
        out = json.loads(subprocess.check_output([sys.executable, '-c', code], text=True).strip())
        self.assertEqual(out['name'], 'anilist')
        self.assertEqual(out['loaded'], ['AniList'])


if __name__ == '__main__':
    unittest.main()
