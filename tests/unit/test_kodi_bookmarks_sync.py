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

import shutil
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from resources.lib.ui import control, database, kodi_video_db, playback_monitor, player


def _create_myvideos_db(db_path):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE path (idPath INTEGER PRIMARY KEY, strPath TEXT)")
        conn.execute("CREATE TABLE files (idFile INTEGER PRIMARY KEY, idPath INTEGER, strFilename TEXT)")
        conn.execute("CREATE TABLE settings (idFile INTEGER PRIMARY KEY, SubtitleDelay REAL)")
        conn.execute(
            "CREATE TABLE bookmark ("
            "idBookmark INTEGER PRIMARY KEY, idFile INTEGER, timeInSeconds DOUBLE, "
            "totalTimeInSeconds DOUBLE, thumbNailImage TEXT, player TEXT, playerState TEXT, type INTEGER)"
        )
        conn.commit()
    finally:
        conn.close()


class TestKodiBookmarksSync(unittest.TestCase):
    """End-to-end & unit tests for opt-in Intro/Outro -> Kodi MyVideos*.db (type=0) sync."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='otaku_kbm_test_')
        self.db_file = os.path.join(self.tmp_dir, 'MyVideos150.db')
        _create_myvideos_db(self.db_file)
        control.playerWindow.clearProperty(player._KODI_BOOKMARKS_STATE_PROP)
        control.setBool('smartplay.kodi_bookmarks', False)
        control.setBool('smartplay.scene_markers', True)
        control.setBool('skipintro.aniskip.enable', True)
        control.setBool('skipoutro.aniskip.enable', True)
        control.setBool('animeskip.enable', True)
        control.setBool('skipintro.animeskip.enable', True)
        control.setBool('skipoutro.animeskip.enable', True)
        control.setBool('introdb.enable', True)
        control.setBool('skipintro.introdb.enable', True)
        control.setBool('skipoutro.introdb.enable', True)
        control.setInt('skipintro.aniskip.offset', 0)
        control.setInt('skipoutro.aniskip.offset', 0)

    def tearDown(self):
        control.playerWindow.clearProperty(player._KODI_BOOKMARKS_STATE_PROP)
        control.setBool('smartplay.kodi_bookmarks', False)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ── build_kodi_bookmark_entries ───────────────────────────────────────

    def test_build_entries_includes_intro_outro_recap_post_credits_and_deduplicates(self):
        """Happy & edge: omits <3s intro start, deduplicates contiguous recap_end/intro_start & outro_end/post_credits."""
        entries = playback_monitor.build_kodi_bookmark_entries(
            recap_start=10,
            recap_end=45,
            intro_start=46,   # within 5s of recap_end -> recap_end suppressed
            intro_end=136,
            outro_start=1310,
            outro_end=1400,
            post_credits_start=1402,  # within 5s of outro_end -> post_credits supersedes outro_end
            post_credits_end=1430,
            total_time=1440,
        )
        kinds_times = [(e['kind'], e['time']) for e in entries]
        self.assertEqual(
            kinds_times,
            [
                ('recap_start', 10.0),
                ('intro_start', 46.0),
                ('intro_end', 136.0),
                ('outro_start', 1310.0),
                ('post_credits', 1402.0),
            ],
        )
        for entry in entries:
            self.assertTrue(os.path.isfile(entry['thumb']), f"Badge PNG missing: {entry['thumb']}")

        # Intro starting at 0-2s omits intro_start, and outro_end at EOF is omitted
        cold_start = playback_monitor.build_kodi_bookmark_entries(
            intro_start=1,
            intro_end=91,
            outro_start=1320,
            outro_end=1439,
            total_time=1440,
        )
        self.assertEqual([(e['kind'], e['time']) for e in cold_start], [('intro_end', 91.0), ('outro_start', 1320.0)])

    # ── fetch_skip_windows_for_bookmarks ──────────────────────────────────

    def test_fetch_skip_windows_cache_hit_makes_zero_network_calls(self):
        """Fast 0ms tier: database.peek hit returns cached IntroDB segments without network calls."""
        def fake_peek(fn, duration, *args, **kwargs):
            if kwargs.get('key') == 'introdb':
                return {
                    'intro': {'start_sec': 132.0, 'end_sec': 220.0},
                    'outro': {'start_sec': 1326.0, 'end_sec': 1416.0},
                    'recap': {'start_sec': 5.0, 'end_sec': 30.0},
                    'post_credits': {'start_sec': 1418.0, 'end_sec': 1435.0},
                }
            return None

        with patch.object(database, 'get_series_override', return_value={'intro_offset_s': -2, 'outro_offset_s': 1}), \
             patch.object(database, 'get_mappings', return_value={'imdb_id': 'tt24805010', 'thetvdb_season': 1}), \
             patch.object(database, 'peek', side_effect=fake_peek), \
             patch('resources.lib.endpoints.aniskip.get_skip_times', side_effect=AssertionError('must not hit network')), \
             patch('resources.lib.endpoints.introdb.get_skip_times', side_effect=AssertionError('must not hit network')):
            res = playback_monitor.fetch_skip_windows_for_bookmarks('54743', 4, budget_s=1.5)

        self.assertFalse(res['timed_out'])
        self.assertEqual((res['intro_start'], res['intro_end']), (130, 218))
        self.assertEqual((res['outro_start'], res['outro_end']), (1327, 1417))
        self.assertEqual((res['recap_start'], res['recap_end']), (5, 30))
        self.assertEqual((res['post_credits_start'], res['post_credits_end']), (1418, 1435))

    def test_fetch_skip_windows_bounded_network_and_timeout(self):
        """Cold miss runs bounded worker; slow API exceeding budget_s returns timed_out=True cleanly."""
        with patch.object(database, 'get_series_override', return_value=None), \
             patch.object(database, 'get_mappings', return_value={'imdb_id': 'tt24805010'}), \
             patch.object(database, 'peek', return_value=None), \
             patch('resources.lib.endpoints.aniskip.get_skip_times', return_value={'results': [{'interval': {'startTime': 48.0, 'endTime': 138.0}}]}), \
             patch('resources.lib.endpoints.anime_skip.get_skip_times', return_value=None), \
             patch('resources.lib.endpoints.introdb.get_skip_times', return_value=None), \
             patch('resources.lib.endpoints.introdb.get_extra_segments', return_value={}):
            res = playback_monitor.fetch_skip_windows_for_bookmarks('54743', 7, budget_s=1.0)
        self.assertFalse(res['timed_out'])
        self.assertEqual((res['intro_start'], res['intro_end']), (48, 138))

        import threading
        release_evt = threading.Event()

        def slow_api(*_args, **_kwargs):
            release_evt.wait(timeout=2.0)
            return None

        with patch.object(database, 'get_series_override', return_value=None), \
             patch.object(database, 'get_mappings', return_value={}), \
             patch.object(database, 'peek', return_value=None), \
             patch('resources.lib.endpoints.aniskip.get_skip_times', side_effect=slow_api), \
             patch('resources.lib.endpoints.anime_skip.get_skip_times', return_value=None), \
             patch('resources.lib.endpoints.introdb.get_skip_times', return_value=None), \
             patch('resources.lib.endpoints.introdb.get_extra_segments', return_value={}):
            t0 = time.monotonic()
            res_slow = playback_monitor.fetch_skip_windows_for_bookmarks('54743', 8, budget_s=0.15)
            elapsed = time.monotonic() - t0
            release_evt.set()
            time.sleep(0.05)
        self.assertTrue(res_slow['timed_out'])
        self.assertLess(elapsed, 0.45)

    # ── Pre-playback, Async Fallback, Chapter Reconciliation & Teardown ───

    def test_preplayback_sync_skips_when_native_chapters_exist_or_movie(self):
        """Native container chapters and movies must not write synthetic Kodi bookmarks."""
        control.setBool('smartplay.kodi_bookmarks', True)
        with patch.object(player, '_find_latest_kodi_video_db', return_value=self.db_file), \
             patch.object(player, 'fetch_skip_windows_for_bookmarks') as mock_fetch:
            self.assertEqual(
                player.prepare_preplayback_kodi_bookmarks(
                    'https://cdn.example.com/ep1.mkv', '54743', 1,
                    chapters=[{'title': 'Opening', 'start': 30.0, 'end': 120.0}],
                ),
                [],
            )
            self.assertEqual(
                player.prepare_preplayback_kodi_bookmarks(
                    'https://cdn.example.com/movie.mkv', '54743', 1, media_type='movie',
                ),
                [],
            )
            mock_fetch.assert_not_called()

    def test_preplayback_sync_and_abort_cleanup_lifecycle(self):
        """Pre-playback writes type=0 bookmarks; startup abort cleans them up cleanly."""
        control.setBool('smartplay.kodi_bookmarks', True)
        stream_url = 'https://cdn.example.com/sto/ep06.mkv'
        with patch.object(player, '_find_latest_kodi_video_db', return_value=self.db_file), \
             patch.object(player, 'fetch_skip_windows_for_bookmarks', return_value={
                 'intro_start': 53, 'intro_end': 143, 'outro_start': 1326, 'outro_end': 1416,
             }):
            ids = player.prepare_preplayback_kodi_bookmarks(stream_url, '54743', 6, total_time=1440.0)
        self.assertEqual(len(ids), 4)
        self.assertTrue(control.playerWindow.getProperty(player._KODI_BOOKMARKS_STATE_PROP))

        with patch.object(player, '_find_latest_kodi_video_db', return_value=self.db_file):
            deleted = player.cleanup_preplayback_kodi_bookmarks()
        self.assertEqual(deleted, 4)
        self.assertEqual(control.playerWindow.getProperty(player._KODI_BOOKMARKS_STATE_PROP), '')

    def test_watchlist_player_async_fallback_chapter_reconciliation_and_stop_cleanup(self):
        """Async IntroDB completion writes type=0 rows; demuxer chapters remove them; stop/end/error cleans up."""
        control.setBool('smartplay.kodi_bookmarks', True)
        stream_url = 'https://cdn.example.com/sto/ep04.mkv'

        wp = player.WatchlistPlayer()
        wp.mal_id = '54743'
        wp.episode = 4
        wp.media_type = 'episode'
        wp._playing_file = stream_url
        wp.total_time = 1440
        wp.skipintro_aniskip = True
        wp.skipintro_start = 132
        wp.skipintro_end = 220
        wp._skipintro_source = 'introdb'
        wp.skipoutro_aniskip = True
        wp.skipoutro_start = 1326
        wp.skipoutro_end = 1416
        wp._skipoutro_source = 'introdb'

        with patch.object(player, '_find_latest_kodi_video_db', return_value=self.db_file):
            # 1. Async fallback via _publish_scene_markers() writes 4 type=0 bookmarks
            wp._publish_scene_markers()
            self.assertEqual(len(wp._kodi_bookmark_ids), 4)

            conn = sqlite3.connect(self.db_file)
            cnt = conn.execute("SELECT COUNT(*) FROM bookmark WHERE type = 0").fetchone()[0]
            conn.close()
            self.assertEqual(cnt, 4)

            # 2. If native Kodi 22 demuxer chapters are discovered later, synthetic bookmarks are removed
            wp.ffprobe_chapters = [{'title': 'Opening', 'start': 132.0, 'end': 220.0}]
            wp._publish_scene_markers()
            self.assertEqual(wp._kodi_bookmark_ids, [])

            conn = sqlite3.connect(self.db_file)
            cnt_after_ch = conn.execute("SELECT COUNT(*) FROM bookmark WHERE type = 0").fetchone()[0]
            conn.close()
            self.assertEqual(cnt_after_ch, 0)

            # 3. Re-sync without chapters and verify onPlayBackStopped cleans up cleanly
            wp.ffprobe_chapters = []
            wp._publish_scene_markers()
            self.assertEqual(len(wp._kodi_bookmark_ids), 4)

            with patch.object(wp, '_refresh_widgets_on_stop'), \
                 patch.object(wp, '_persist_kodi_subtitle_delay'), \
                 patch.object(control, 'enforce_memory_watermark', return_value={'triggered': False}), \
                 patch.object(control, 'clean_memory'):
                wp.onPlayBackStopped()

            self.assertEqual(wp._kodi_bookmark_ids, [])
            conn = sqlite3.connect(self.db_file)
            cnt_after_stop = conn.execute("SELECT COUNT(*) FROM bookmark WHERE type = 0").fetchone()[0]
            conn.close()
            self.assertEqual(cnt_after_stop, 0)

    def test_skip_fallback_order_is_aniskip_then_introdb_then_animeskip(self):
        """Skip stack executes AniSkip -> IntroDB -> Anime-Skip (filling missing outro from Anime-Skip)."""
        call_order = []

        def fake_aniskip(mal_id, ep, stype):
            call_order.append(('aniskip', stype))
            return None

        def fake_introdb(mal_id, ep, stype):
            call_order.append(('introdb', stype))
            if stype == 'op':
                return {'results': [{'interval': {'startTime': 65.0, 'endTime': 155.0}}]}
            return None

        def fake_animeskip(mal_id, ep, stype, client_id=None):
            call_order.append(('animeskip', stype))
            if stype == 'ed':
                return {'results': [{'interval': {'startTime': 1320.0, 'endTime': 1410.0}}]}
            return None

        with patch.object(database, 'get_series_override', return_value=None), \
             patch.object(database, 'get_mappings', return_value={}), \
             patch.object(database, 'peek', return_value=None), \
             patch('resources.lib.endpoints.aniskip.get_skip_times', side_effect=fake_aniskip), \
             patch('resources.lib.endpoints.introdb.get_skip_times', side_effect=fake_introdb), \
             patch('resources.lib.endpoints.introdb.get_extra_segments', return_value={}), \
             patch('resources.lib.endpoints.anime_skip.get_skip_times', side_effect=fake_animeskip):
            res = playback_monitor.fetch_skip_windows_for_bookmarks('54743', 10, budget_s=1.0)

        self.assertEqual((res['intro_start'], res['intro_end']), (65, 155))
        self.assertEqual((res['outro_start'], res['outro_end']), (1320, 1410))
        providers_called = [p for p, _ in call_order]
        self.assertLess(providers_called.index('aniskip'), providers_called.index('introdb'))
        self.assertLess(providers_called.index('introdb'), providers_called.index('animeskip'))
        # Anime-Skip is only queried for missing outro ('ed'), not intro ('op') already filled by IntroDB
        self.assertNotIn(('animeskip', 'op'), call_order)
        self.assertIn(('animeskip', 'ed'), call_order)


if __name__ == '__main__':
    unittest.main()
