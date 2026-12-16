# -*- coding: utf-8 -*-
"""Unit tests for Wave 3 extracted player submodules: playback_monitor.py & scrobble_dispatcher.py."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TESTS_ROOT = os.path.dirname(_TEST_DIR)
_REPO_ROOT = os.path.dirname(_TESTS_ROOT)
_PLUGIN_ROOT = _REPO_ROOT
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from resources.lib.ui import control, playback_monitor, player, scrobble_dispatcher


class TestPlaybackMonitorSubmodule(unittest.TestCase):
    def test_select_subtitle_stream_prefers_dialog_over_signs_and_rejects_negative_only(self):
        streams = [
            {'index': 0, 'language': 'eng', 'name': 'English Signs & Songs', 'isforced': True},
            {'index': 1, 'language': 'eng', 'name': 'English Full Dialogue', 'isdefault': True},
        ]
        self.assertEqual(playback_monitor.select_subtitle_stream(streams, target_mode='dialog', preferred_lang='eng'), 1)
        self.assertEqual(playback_monitor.select_subtitle_stream(streams, target_mode='signs', preferred_lang='eng'), 0)

        # Foreign-only signs stream in dialog mode scores negative -> rejected (returns None)
        bad_streams = [{'index': 0, 'language': 'ger', 'name': 'German Forced', 'isforced': True}]
        self.assertIsNone(playback_monitor.select_subtitle_stream(bad_streams, target_mode='dialog', preferred_lang='eng'))
        self.assertIsNone(playback_monitor.select_subtitle_stream([], target_mode='dialog', preferred_lang='eng'))

    def test_resolve_series_playback_overrides_parses_valid_and_ignores_invalid(self):
        self.assertEqual(playback_monitor.resolve_series_playback_overrides(None), {})
        ov = playback_monitor.resolve_series_playback_overrides({
            'audio_lang': 'dub',
            'sub_lang': 'eng',
            'sub_mode': 'signs',
            'intro_offset_s': '-3',
            'outro_offset_s': 'bad',
        })
        self.assertEqual(ov['preferred_audio'], 1)
        self.assertEqual(ov['preferred_subtitle_setting'], 1)
        self.assertEqual(ov['preferred_subtitle_keyword'], 2)
        self.assertEqual(ov['skipintro_offset'], -3)
        self.assertNotIn('skipoutro_offset', ov)

    def test_filler_skip_strict_vs_mixed_and_all_filler_fallback(self):
        episodes = [
            {'number': 1, 'filler': 'Canon'},
            {'number': 2, 'filler': '[COLOR red]Filler[/COLOR]'},
            {'number': 3, 'filler': 'Mixed Canon/Filler'},
            {'number': 4, 'filler': 'Canon'},
        ]
        # Strict skip_filler skips Ep 2, lands on Ep 3 (Mixed)
        nxt_strict = playback_monitor.get_next_playable_episode(
            1, episodes, '100', series_override={'skip_filler_mode': 'skip'}, filler_loader=lambda eps: {}
        )
        self.assertEqual(nxt_strict, 3)

        # Skip mixed skips Ep 2 and Ep 3, lands on Ep 4
        nxt_mixed = playback_monitor.get_next_playable_episode(
            1, episodes, '100', series_override={'skip_filler_mode': 'skip_mixed'}, filler_loader=lambda eps: {}
        )
        self.assertEqual(nxt_mixed, 4)

        # All remaining episodes are filler -> preserves current_ep + 1 instead of stalling
        all_filler = [{'number': 2, 'filler': 'Filler'}, {'number': 3, 'filler': 'Recap'}]
        nxt_fallback = playback_monitor.get_next_playable_episode(
            1, all_filler, '100', series_override={'skip_filler_mode': 'skip'}, filler_loader=lambda eps: {}
        )
        self.assertEqual(nxt_fallback, 2)

    def test_resolve_resume_target_file_rewrites_http_urls_and_handles_missing_ids(self):
        with patch.object(control, 'ADDON_ID', 'plugin.video.kanso'):
            self.assertEqual(
                playback_monitor.resolve_resume_target_file('https://cdn.example/ep1.mkv', '', '52991', 3),
                'plugin://plugin.video.kanso/play/52991/3',
            )
            self.assertEqual(
                playback_monitor.resolve_resume_target_file('https://cdn.example/ep1.mkv', '', '', None),
                '',
            )
            self.assertEqual(
                playback_monitor.resolve_resume_target_file('', 'plugin://plugin.video.kanso/play/1/2', '1', 2),
                'plugin://plugin.video.kanso/play/1/2',
            )

    def test_premature_eof_and_stagnant_stall_evaluators(self):
        # Mid-stream premature EOF -> True
        self.assertTrue(playback_monitor.should_attempt_premature_eof_failover(False, False, 1440, 600))
        # User stopped, already failed over, short video, or near-EOF (>85%) -> False
        self.assertFalse(playback_monitor.should_attempt_premature_eof_failover(True, False, 1440, 600))
        self.assertFalse(playback_monitor.should_attempt_premature_eof_failover(False, True, 1440, 600))
        self.assertFalse(playback_monitor.should_attempt_premature_eof_failover(False, False, 90, 45))
        self.assertFalse(playback_monitor.should_attempt_premature_eof_failover(False, False, 1440, 1300))

        # Paused video resets stagnant cycles
        self.assertEqual(playback_monitor.evaluate_stagnant_stall(True, 1440, 200, 200, 5, threshold=6), (0, 200, False))
        # Stagnant hitting threshold triggers failover
        self.assertEqual(playback_monitor.evaluate_stagnant_stall(False, 1440, 200, 200, 5, threshold=6), (6, 200, True))
        # Progressing resets cycles
        self.assertEqual(playback_monitor.evaluate_stagnant_stall(False, 1440, 205, 200, 5, threshold=6), (0, 205, False))

    def test_parse_kodi_chapters_and_extract_skip_windows_ignores_preview_only_outro(self):
        raw = [
            {'title': 'Opening', 'time': {'hours': 0, 'minutes': 1, 'seconds': 30, 'milliseconds': 0}},
            {'title': 'Part A', 'time': 180.0},
            {'title': 'Next Episode Preview', 'time': 1380.0},
        ]
        parsed = playback_monitor.parse_kodi_chapters(raw, total_time=1440)
        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]['start'], 90.0)
        self.assertEqual(parsed[0]['end'], 180.0)
        self.assertEqual(parsed[-1]['end'], 1440.0)

        windows = playback_monitor.extract_chapter_skip_windows(parsed, total_time=1440)
        self.assertIsNotNone(windows['intro'])
        self.assertEqual((windows['intro']['start'], windows['intro']['end']), (90, 180))
        # "Next Episode Preview" without ending/credit keyword must NOT be picked as outro
        self.assertIsNone(windows['outro'])

    def test_find_contiguous_skip_end_merges_back_to_back_recap_and_intro(self):
        markers = [
            {'title': 'Recap', 'start': 10.0, 'end': 70.0, 'kind': 'recap'},
            {'title': 'Opening', 'start': 75.0, 'end': 165.0, 'kind': 'intro'},
            {'title': 'Part A', 'start': 165.0, 'end': 800.0, 'kind': 'chapter'},
        ]
        self.assertEqual(playback_monitor.find_contiguous_skip_end(markers, current_time=15, default_end=70), 165)
        self.assertIsNone(playback_monitor.find_contiguous_skip_end(markers, current_time=300, default_end=165))
        self.assertIsNone(playback_monitor.find_contiguous_skip_end([], current_time=15, default_end=70))

    def test_generic_six_chapter_anime_extracts_intro_and_outro(self):
        chapters = [
            {'title': 'Chapter 01', 'start': 0.0, 'end': 43.0},
            {'title': 'Chapter 02', 'start': 43.0, 'end': 133.0},
            {'title': 'Chapter 03', 'start': 133.0, 'end': 633.0},
            {'title': 'Chapter 04', 'start': 633.0, 'end': 1311.1},
            {'title': 'Chapter 05', 'start': 1311.1, 'end': 1401.0},
            {'title': 'Chapter 06', 'start': 1401.0, 'end': 1417.0},
        ]
        windows = playback_monitor.extract_chapter_skip_windows(chapters, total_time=1417.0)
        self.assertIsNotNone(windows['intro'])
        self.assertEqual((windows['intro']['start'], windows['intro']['end']), (43.0, 133.0))
        self.assertIsNotNone(windows['outro'])
        self.assertEqual((windows['outro']['start'], windows['outro']['end']), (1311.1, 1401.0))

    def test_apply_skip_interval_rejects_early_mid_episode_outro(self):
        from resources.lib.ui import player as player_mod

        stub = player_mod.WatchlistPlayer.__new__(player_mod.WatchlistPlayer)
        stub.total_time = 1417.0
        stub.skipintro_offset = 0
        stub.skipoutro_offset = 0
        stub.skipintro_from_chapters = False
        stub.skipoutro_from_chapters = False

        with patch.object(control, 'log'):
            self.assertFalse(stub._apply_skip_interval('outro', {'startTime': 1004, 'endTime': 1095}, 'aniskip'))
            self.assertTrue(stub._apply_skip_interval('outro', {'startTime': 1311, 'endTime': 1401}, 'aniskip'))
            self.assertEqual((stub.skipoutro_start, stub.skipoutro_end), (1311.0, 1401.0))


class TestScrobbleDispatcherSubmodule(unittest.TestCase):
    def test_compute_watched_percent_handles_zero_and_none_total(self):
        self.assertEqual(scrobble_dispatcher.compute_watched_percent(600, 0), 0)
        self.assertEqual(scrobble_dispatcher.compute_watched_percent(600, None), 0)
        self.assertAlmostEqual(scrobble_dispatcher.compute_watched_percent(720, 1440), 50.0)

    def test_dispatch_watched_progress_isolates_db_errors_and_respects_abort(self):
        callback = MagicMock(return_value=True)
        with patch.object(scrobble_dispatcher.database, 'get_show', side_effect=RuntimeError('db locked')), \
             patch('resources.lib.Main.save_to_watch_history') as mock_hist, \
             patch.object(control.monitor, 'waitForAbort', return_value=True), \
             patch.object(scrobble_dispatcher.service, 'sync_watchlist') as mock_sync, \
             patch.object(control, 'log'):
            scrobble_dispatcher.dispatch_watched_progress('52991', 5, watchlist_update_fn=callback)
        mock_hist.assert_called_once_with('52991', 5)
        callback.assert_called_once_with('52991', 5)
        # waitForAbort(3) returned True -> sync_watchlist must NOT run during shutdown
        mock_sync.assert_not_called()

    def test_persist_video_resume_point_skips_short_or_empty_file(self):
        with patch.object(control, 'jsonrpc') as mock_rpc:
            self.assertFalse(scrobble_dispatcher.persist_video_resume_point('', 100, 1440))
            self.assertFalse(scrobble_dispatcher.persist_video_resume_point('plugin://x/play/1/1', 30, 60))
            mock_rpc.assert_not_called()
            self.assertTrue(scrobble_dispatcher.persist_video_resume_point('plugin://x/play/1/1', 500, 1440))
            mock_rpc.assert_called_once()

    def test_refresh_widgets_if_idle_respects_abort_and_active_playback(self):
        with patch.object(control, 'abort_requested', return_value=True), \
             patch.object(control, 'execute') as mock_exec:
            self.assertFalse(scrobble_dispatcher.refresh_widgets_if_idle())
            mock_exec.assert_not_called()

        with patch.object(control, 'abort_requested', return_value=False), \
             patch.object(control, 'execute') as mock_exec:
            self.assertFalse(scrobble_dispatcher.refresh_widgets_if_idle(is_playing_fn=lambda: True))
            mock_exec.assert_not_called()

    def test_build_and_publish_trakt_ids_filters_nulls_and_clears_when_disabled(self):
        with patch.object(scrobble_dispatcher.database, 'get_mappings', return_value={
            'trakt_id': '12345', 'imdb_id': 'tt1234567', 'themoviedb_id': '0', 'thetvdb_id': 'None'
        }), patch.object(scrobble_dispatcher.database, 'get_unique_ids', return_value={}):
            ids = scrobble_dispatcher.build_trakt_ids('52991', fetch_remote=False)
        self.assertEqual(ids, {'trakt': 12345, 'imdb': 'tt1234567'})

        with patch.object(control, 'getBool', return_value=False), \
             patch.object(control, 'clearGlobalProp') as mock_clear:
            self.assertEqual(scrobble_dispatcher.publish_trakt_ids('52991'), {})
            mock_clear.assert_called_once_with('script.trakt.ids')

    def test_player_facade_reexports_exact_identities(self):
        self.assertIs(player.is_language_match, playback_monitor.is_language_match)
        self.assertIs(player.build_scene_markers, playback_monitor.build_scene_markers)
        self.assertIs(player.resolve_trakt_season_episode, scrobble_dispatcher.resolve_trakt_season_episode)
        self.assertIs(player.publish_trakt_ids, scrobble_dispatcher.publish_trakt_ids)
