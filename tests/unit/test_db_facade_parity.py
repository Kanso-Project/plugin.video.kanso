"""Parity & monkeypatch-forwarding tests for the ui/database.py -> ui/db/* Wave 4 decomposition."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401

from resources.lib.ui import database
from resources.lib.ui.db import (
    db as db_accessor,
    connection,
    cache,
    shows,
    mappings,
    watchlist,
    telemetry,
    jobs,
    overrides,
)


class TestDatabaseFacadeParity(unittest.TestCase):
    def test_db_accessor_returns_facade_module(self):
        self.assertIs(db_accessor(), database)

    def test_all_domain_modules_reexported_on_database_facade(self):
        expected_symbols = [
            # connection
            'SQL', 'dumps', 'loads', 'prune_dead_thread_connections',
            'close_thread_connections', 'close_all_connections',
            '_tables_ready', '_ensure_table', '_validate_identifier',
            '_is_db_corruption_error', 'execute_write_with_retry', 'verify_sqlite_integrity',
            # cache
            '_window', '_mem_get', '_mem_set', '_mem_del', '_bump_mem_generation',
            'get', 'get_coalesced', 'remove', 'peek', 'was_last_get_cache_hit',
            'cache_get', 'cache_insert', 'cache_remove', 'cache_clear',
            'cache_clear_providers', 'cache_clear_scrapers', 'cache_clear_metadata',
            'prune_expired_cache', 'checkpoint_databases',
            # shows
            'get_show', 'update_show', 'get_show_meta', 'update_show_meta',
            'update_kodi_meta', 'add_mapping_id', 'get_show_data', 'update_show_data',
            'get_episode', 'get_episode_list', 'update_episode', 'update_episode_batch',
            'set_season_pack', 'get_season_pack', 'clear_season_pack',
            'set_episode_sources', 'get_episode_sources', 'clear_episode_sources',
            'save_last_played_source', 'get_last_played_source', 'remove_from_database',
            # mappings
            'get_mappings', 'get_unique_ids', 'get_mal_ids', 'get_tvdb_rules',
            'get_mappings_metadata', 'get_metadata_db_info', 'get_offline_anime_metadata',
            'enrich_rows_from_metadata_db', 'get_mapping_aliases', 'get_franchise_entries',
            'get_franchise_watch_order', 'get_sequel_mal_id', 'get_schedule_ids',
            'get_mapping_filler_map', 'get_episode_offset_from_mappings',
            'resolve_mappings_with_fallback', 'get_info',
            # watchlist
            'get_watchlist_cache', 'get_watchlist_cache_count', 'save_watchlist_cache',
            'clear_watchlist_cache', 'is_watchlist_cache_valid',
            'get_watchlist_activity', 'save_watchlist_activity', 'clear_watchlist_activity',
            'get_all_watchlist_mal_ids', 'save_anilist_enrichment_batch',
            'get_anilist_enrichment_batch', 'clear_anilist_enrichment',
            'getSearchHistory', 'addSearchHistory', 'clearSearchHistory',
            'clearSearchCatagory', 'remove_search',
            # telemetry
            '_format_db_bytes', 'get_database_telemetry', 'get_database_stats',
            'record_provider_latency', 'record_provider_scrape_event',
            'get_provider_p90_latencies', 'get_scraper_analytics_snapshot',
            'get_cache_breakdown', 'get_scraper_metrics_report', 'clear_scraper_metrics',
            'vacuum_all_databases', 'check_database_integrity',
            # jobs
            'enqueue_multipage_job', 'dequeue_multipage_job',
            'update_multipage_job_progress', 'mark_multipage_job_done',
            'mark_multipage_job_failed', 'prune_stale_multipage_jobs',
            'enqueue_scrobble_retry', 'get_due_scrobble_retries',
            'list_scrobble_retry_queue', 'remove_scrobble_retry',
            'save_playback_failover_context', 'get_playback_failover_context',
            # overrides
            'get_series_override', 'set_series_override', 'update_series_sub_offset',
            'pin_series_release_group', 'unpin_series_release_group',
            'exclude_series_release_group', 'delete_series_override', 'list_series_overrides',
        ]
        missing = [sym for sym in expected_symbols if not hasattr(database, sym)]
        self.assertEqual(missing, [], f"Missing re-exported symbols on database facade: {missing}")

        # Verify submodule identity matches facade re-exports
        self.assertIs(database.SQL, connection.SQL)
        self.assertIs(database.get, cache.get)
        self.assertIs(database.get_show, shows.get_show)
        self.assertIs(database.get_mappings, mappings.get_mappings)
        self.assertIs(database.get_watchlist_cache, watchlist.get_watchlist_cache)
        self.assertIs(database.get_database_telemetry, telemetry.get_database_telemetry)
        self.assertIs(database.enqueue_multipage_job, jobs.enqueue_multipage_job)
        self.assertIs(database.get_series_override, overrides.get_series_override)

    def test_monkeypatch_on_database_sql_forwards_into_submodules(self):
        fake_cur = MagicMock()
        fake_cur.fetchone.return_value = {'mal_id': '12345', 'kodi_meta': '{}'}
        fake_cm = MagicMock()
        fake_cm.__enter__.return_value = fake_cur
        fake_cm.__exit__.return_value = False
        with patch.object(database, 'SQL', return_value=fake_cm) as msql:
            row = database.get_show('12345')
        self.assertEqual(row['mal_id'], '12345')
        self.assertGreaterEqual(msql.call_count, 1)

    def test_monkeypatch_on_database_get_mappings_forwards_into_mappings_submodule(self):
        with patch.object(database, 'get_mappings', return_value={'mal_id': 999, 'thetvdb_id': 7777}) as mget:
            res = database.resolve_mappings_with_fallback(999, required_keys=('thetvdb_id',), fetch_remote=False)
        self.assertEqual(res.get('thetvdb_id'), 7777)
        self.assertGreaterEqual(mget.call_count, 1)

    def test_mappings_reads_enforce_readonly_uri_mode(self):
        # Verify get_mappings passes is_readonly=True to database.SQL
        fake_cur = MagicMock()
        fake_cur.fetchall.return_value = [{'mal_id': 1}]
        fake_cm = MagicMock()
        fake_cm.__enter__.return_value = fake_cur
        fake_cm.__exit__.return_value = False
        with patch('resources.lib.ui.db.mappings.os.path.exists', return_value=True), \
             patch.object(database, 'SQL', return_value=fake_cm) as msql:
            database.get_mappings(1, 'mal_id')
        self.assertTrue(msql.call_args.kwargs.get('is_readonly'))


if __name__ == '__main__':
    unittest.main()
