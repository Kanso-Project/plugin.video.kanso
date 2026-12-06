# -*- coding: utf-8 -*-
"""Regression tests for SQLite pool cross-thread close safety and KANSO_METRIC route timing."""

import os
import runpy
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401

from kanso_service import sqlite_pool
from resources.lib.ui import control, database, router
from scripts import audit_onn_logs

_PLUGIN_ROOT = _REPO_ROOT


def _create_sample_mappings_db(db_path):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute('CREATE TABLE anime (mal_id INTEGER PRIMARY KEY, anilist_id INTEGER, title TEXT)')
        conn.execute('INSERT INTO anime VALUES (60552, 180001, "Magilumiere S2")')
        conn.commit()
    finally:
        conn.close()


class TestSqlitePoolConcurrentCloseSafety(unittest.TestCase):
    """Verify active SQL checkouts survive concurrent close_all_connections and control.cleanup."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, 'mappings.db')
        _create_sample_mappings_db(self.db_path)

    def tearDown(self):
        database.close_all_connections()
        self._tmpdir.cleanup()

    def test_close_all_connections_defers_close_until_active_checkout_exits(self):
        """A concurrent close_all_connections() must not close an in-use connection mid-query."""
        in_query = threading.Event()
        allow_fetch = threading.Event()
        errors = []
        rows_out = []

        def _reader():
            try:
                with database.SQL(self.db_path, is_readonly=True) as cur:
                    cur.execute('SELECT * FROM anime WHERE mal_id=?', (60552,))
                    in_query.set()
                    allow_fetch.wait(timeout=3.0)
                    rows_out.extend(cur.fetchall())
            except Exception as exc:
                errors.append(exc)

        t = threading.Thread(target=_reader)
        t.start()
        self.assertTrue(in_query.wait(timeout=3.0), 'reader thread never entered SQL block')

        # Evict and close across all threads while reader is between execute() and fetchall()
        database.close_all_connections(self.db_path)
        allow_fetch.set()
        t.join(timeout=3.0)

        self.assertEqual(errors, [], f'Unexpected SQLite error during concurrent close: {errors}')
        self.assertEqual(len(rows_out), 1)
        self.assertEqual(rows_out[0]['mal_id'], 60552)
        self.assertEqual(sqlite_pool._in_use_conns, {})
        self.assertEqual(sqlite_pool._deferred_close_conns, {})

    def test_control_cleanup_does_not_close_other_threads_active_mappings_query(self):
        """control.cleanup() on Thread B must only close Thread B's pool, never Thread A's."""
        in_query = threading.Event()
        allow_fetch = threading.Event()
        errors = []
        result = []

        def _reader():
            try:
                with patch.object(control, 'mappingDB', self.db_path):
                    with database.SQL(self.db_path, is_readonly=True) as cur:
                        cur.execute('SELECT * FROM anime WHERE mal_id=?', (60552,))
                        in_query.set()
                        allow_fetch.wait(timeout=3.0)
                        result.extend(cur.fetchall())
            except Exception as exc:
                errors.append(exc)

        t = threading.Thread(target=_reader)
        t.start()
        self.assertTrue(in_query.wait(timeout=3.0))

        with patch.object(database, 'close_thread_connections', wraps=database.close_thread_connections) as spy_thread_close, \
             patch.object(database, 'close_all_connections') as spy_all_close:
            control.cleanup()

        allow_fetch.set()
        t.join(timeout=3.0)

        self.assertGreaterEqual(spy_thread_close.call_count, 1)
        spy_all_close.assert_not_called()
        self.assertEqual(errors, [])
        self.assertEqual(result[0]['anilist_id'], 180001)

    def test_sql_enter_self_heals_if_cached_connection_was_closed_externally(self):
        """If a pooled connection was closed externally, SQL.__enter__ transparently reopens it."""
        with database.SQL(self.db_path, is_readonly=True) as cur:
            first_conn = cur.connection
            self.assertEqual(cur.execute('SELECT COUNT(*) AS c FROM anime').fetchone()['c'], 1)

        # Simulate external close of the cached connection object
        first_conn.close()
        self.assertTrue(sqlite_pool.is_closed_db_error(sqlite3.ProgrammingError('Cannot operate on a closed database.')))
        self.assertFalse(sqlite_pool.is_closed_db_error(sqlite3.ProgrammingError('other syntax error')))
        self.assertFalse(sqlite_pool.is_closed_db_error(ValueError('Cannot operate on a closed database.')))

        with database.SQL(self.db_path, is_readonly=True) as cur:
            row = cur.execute('SELECT title FROM anime WHERE mal_id=?', (60552,)).fetchone()
            self.assertEqual(row['title'], 'Magilumiere S2')
            self.assertIsNot(cur.connection, first_conn)

    def test_get_mappings_retries_once_on_closed_database_programming_error(self):
        """get_mappings() recovers cleanly if a closed-DB ProgrammingError occurs on first attempt."""
        attempts = {'n': 0}
        real_sql = database.SQL

        class _FlakyOnceSQL:
            def __init__(self, path, timeout=30, is_readonly=None):
                self._inner = real_sql(path, timeout=timeout, is_readonly=is_readonly)

            def __enter__(self):
                attempts['n'] += 1
                if attempts['n'] == 1:
                    raise sqlite3.ProgrammingError('Cannot operate on a closed database.')
                return self._inner.__enter__()

            def __exit__(self, exc_type, exc_val, exc_tb):
                return self._inner.__exit__(exc_type, exc_val, exc_tb)

        with patch.object(control, 'mappingDB', self.db_path), \
             patch.object(database, 'SQL', _FlakyOnceSQL):
            row = database.get_mappings(60552, 'mal_id')

        self.assertEqual(attempts['n'], 2)
        self.assertEqual(row.get('mal_id'), 60552)
        self.assertEqual(row.get('anilist_id'), 180001)

    def test_acquire_release_none_and_nested_checkouts(self):
        """Nested checkouts keep connection open until the outermost checkout releases."""
        sqlite_pool.acquire_connection(None)
        sqlite_pool.release_connection(None)
        sqlite_pool._close_or_defer(None)

        conn = sqlite3.connect(':memory:')
        sqlite_pool.acquire_connection(conn)
        sqlite_pool.acquire_connection(conn)
        sqlite_pool._close_or_defer(conn)
        # Still open after first release because refcount is 1
        sqlite_pool.release_connection(conn)
        self.assertEqual(conn.execute('SELECT 1').fetchone()[0], 1)
        # Closed deterministically after final release
        sqlite_pool.release_connection(conn)
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute('SELECT 1')


class TestRouteTimingTelemetry(unittest.TestCase):
    """Verify draw_items timing capture, router.emit_route_metric, default.py, and auditor rollups."""

    def test_draw_items_records_route_timing_and_emit_route_metric_formats_fields(self):
        control.reset_route_timing()
        self.assertEqual(control.get_route_timing()['draws'], 0)

        items = [
            {'name': 'Show A', 'url': 'animes/1/', 'image': {}, 'info': {}, 'cm': [], 'isfolder': True, 'isplayable': False},
            {'name': 'Show B', 'url': 'animes/2/', 'image': {}, 'info': {}, 'cm': [], 'isfolder': True, 'isplayable': False},
        ]
        with patch.object(control, 'bulk_draw_items'), \
             patch.object(control, 'is_interactive_video_nav', return_value=False), \
             patch.object(control.xbmcplugin, 'setContent'), \
             patch.object(control.xbmcplugin, 'addSortMethod'), \
             patch.object(control.xbmcplugin, 'endOfDirectory'):
            control.draw_items(items, content_type='tvshows', cacheToDisc=True)

        stats = control.get_route_timing()
        self.assertEqual(stats['draws'], 1)
        self.assertEqual(stats['items'], 2)
        self.assertIs(stats['cache_disc'], True)
        self.assertEqual(stats['content'], 'tvshows')
        self.assertGreaterEqual(stats['draw_ms'], 0)
        self.assertGreaterEqual(stats['post_ms'], 0)

        logged = []
        with patch.object(control, 'log', side_effect=lambda msg, level='info': logged.append((msg, level))):
            line = router.emit_route_metric(
                'tv_shows/trending_this_year',
                init_ms=120,
                delay_ms=0,
                route_ms=250,
                total_ms=370,
                ok=True,
                ctx='widget',
                draw_stats=stats,
                matched_route='tv_shows/trending_this_year',
            )

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0][1], 'info')
        parsed = audit_onn_logs.parse_otaku_metric_line(line)
        self.assertEqual(parsed['event'], 'route')
        self.assertEqual(parsed['route'], 'tv_shows/trending_this_year')
        self.assertEqual(parsed['ctx'], 'widget')
        self.assertIs(parsed['ok'], True)
        self.assertIs(parsed['cache_disc'], True)
        self.assertEqual(parsed['items'], 2)
        self.assertEqual(parsed['content'], 'tvshows')
        self.assertEqual(parsed['init_ms'], 120)
        self.assertEqual(parsed['total_ms'], 370)

    def test_format_route_label_redacts_search_payloads_and_tracks_last_matched(self):
        self.assertEqual(router.format_route_label('', ''), 'root')
        self.assertEqual(router.format_route_label('animes/', 'animes/60552/'), 'animes')
        self.assertEqual(router.format_route_label('', 'search/secret query'), 'search')

        orig_routes = list(router.ROUTES)
        try:
            router.ROUTES[:] = []

            @router.Route('unit_timing_test/*')
            def _handler(payload, params):
                return payload

            res = router.router_process('unit_timing_test/abc/123', {})
            self.assertEqual(res, 'abc/123')
            self.assertEqual(router.get_last_matched_route(), 'unit_timing_test')

            with patch.object(control, 'log'):
                router.router_process('does_not_exist_xyz', {})
            self.assertEqual(router.get_last_matched_route(), 'unmatched')
        finally:
            router.ROUTES[:] = orig_routes

    def test_default_py_emits_route_metric_for_widget_context(self):
        default_path = os.path.join(_PLUGIN_ROOT, 'default.py')
        orig_argv = list(sys.argv)
        emitted = []
        try:
            sys.argv = ['plugin://plugin.video.kanso/tv_shows/trending_this_year', '1', '']
            with patch.object(control, 'init_session'), \
                 patch.object(control, 'cleanup'), \
                 patch.object(control, 'is_interactive_video_nav', return_value=False), \
                 patch.object(control, 'is_addon_visible', return_value=False), \
                 patch.object(control, 'has_active_modal_dialog', return_value=False), \
                 patch.object(control.xbmc, 'getCondVisibility', return_value=False), \
                 patch.object(control, 'getInt', return_value=0), \
                 patch.object(control, 'getBool', return_value=False), \
                 patch.object(control, 'getSetting', return_value=control.ADDON_VERSION), \
                 patch('resources.lib.ui.router.router_process'), \
                 patch('resources.lib.ui.router.get_last_matched_route', return_value='tv_shows/trending_this_year'), \
                 patch.object(control, 'log_metric', side_effect=lambda ev, **kw: emitted.append((ev, kw))):
                runpy.run_path(default_path, run_name='__main__')

            route_events = [kw for ev, kw in emitted if ev == 'route']
            self.assertEqual(len(route_events), 1)
            ev = route_events[0]
            self.assertEqual(ev['route'], 'tv_shows/trending_this_year')
            self.assertEqual(ev['ctx'], 'widget')
            self.assertIs(ev['ok'], True)
            self.assertGreaterEqual(ev['total_ms'], 0)
            self.assertGreaterEqual(ev['init_ms'], 0)
        finally:
            sys.argv = orig_argv

    def test_audit_onn_logs_rolls_up_route_timing_events(self):
        sample_log = "\n".join([
            "2026-12-05 18:00:01 T:1 info <general>: KANSO (10): KANSO_METRIC event=route build_ms=150 cache_disc=true content=tvshows ctx=widget delay_ms=0 draw_ms=50 init_ms=300 items=38 ok=true post_ms=0 route=tv_shows/trending_this_year total_ms=500",
            "2026-12-05 18:00:05 T:2 info <general>: KANSO (11): KANSO_METRIC event=route build_ms=40 cache_disc=false content=addons ctx=interactive delay_ms=0 draw_ms=20 init_ms=320 items=12 ok=true post_ms=120 route=tv_shows total_ms=500",
            "2026-12-05 18:00:10 T:3 info <general>: KANSO (12): KANSO_METRIC event=route build_ms=800 cache_disc=true content=episodes ctx=interactive delay_ms=0 draw_ms=100 init_ms=300 items=24 ok=true post_ms=500 route=animes total_ms=1700",
        ]) + "\n"
        report = audit_onn_logs.analyze_log_text(sample_log, requested_offset=0)
        rt = report['metrics_rollup']['route_timing']
        self.assertEqual(rt['count'], 3)
        self.assertEqual(rt['max_total_ms'], 1700)
        self.assertEqual(rt['avg_total_ms'], 900.0)
        self.assertEqual(rt['widget_count'], 1)
        self.assertEqual(rt['widget_avg_total_ms'], 500.0)
        self.assertEqual(rt['interactive_count'], 2)
        self.assertEqual(rt['interactive_avg_total_ms'], 1100.0)
        self.assertEqual(rt['uncached_dir_count'], 1)
        self.assertEqual(rt['slowest_routes'][0]['route'], 'animes')
        self.assertEqual(rt['slowest_routes'][0]['post_ms'], 500)


if __name__ == '__main__':
    unittest.main()
