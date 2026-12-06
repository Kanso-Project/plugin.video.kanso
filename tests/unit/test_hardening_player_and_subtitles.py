"""Option A.2 negative-path hardening tests for embed_extractor, SubSource, and WatchlistPlayer."""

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

from resources.lib.ui import control, embed_extractor, player
from resources.lib.subtitles.models import VideoMeta, SubtitleResult
from resources.lib.subtitles.services.subsource import SubSourceService


class TestEmbedExtractorSubtitleHardening(unittest.TestCase):
    def test_validate_and_normalize_rejects_empty_html_json_and_cueless(self):
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('', 'a.vtt')[2], 'empty_body')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('\ufeff   \n', 'a.vtt')[2], 'empty_after_strip')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('<!DOCTYPE html><html>err</html>', 'a.vtt')[2], 'html_error_page')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('{"error": "forbidden"}', 'a.vtt')[2], 'json_error_body')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('WEBVTT\n\nNo cues here', 'a.vtt')[2], 'vtt_missing_cues')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('plain text without ass header', 'a.ass')[2], 'ass_missing_header')
        self.assertEqual(embed_extractor._validate_and_normalize_sub_content('just some lines\nno timestamps', 'a.srt')[2], 'srt_missing_cues')

    def test_validate_and_normalize_strips_bom_sanitizes_malformed_vtt_and_promotes_short_cues(self):
        raw_vtt = '\ufeff\n\n00:01.000 --> 00:03.000\n<}Hello</i>\n'
        norm, ext, reason = embed_extractor._validate_and_normalize_sub_content(raw_vtt, 'https://cdn.example/sub.srt')
        self.assertEqual(reason, 'ok')
        self.assertEqual(ext, '.vtt')
        self.assertTrue(norm.startswith('WEBVTT\n\n'))
        self.assertNotIn('<}', norm)

    def test_get_sub_falls_back_from_proxy_html_to_origin_and_uses_unique_sub_tag(self):
        proxy_url = 'https://proxy.example/sub?url=https%3A%2F%2Forigin.example%2Fen.vtt'
        html_resp = MagicMock(text='<html><body>502 Bad Gateway</body></html>')
        vtt_resp = MagicMock(text='WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nLine 1\n\n00:00:04.000 --> 00:00:06.000\nLine 2\n')

        with patch('resources.lib.ui.embed_extractor.client.get', side_effect=[html_resp, vtt_resp]) as mget, \
             patch('resources.lib.ui.embed_extractor.control.atomic_write_text', return_value=True) as mwrite:
            path = embed_extractor.get_sub(proxy_url, 'eng', sub_tag='nonce42')

        self.assertIsInstance(path, dict)
        self.assertIn('nonce42', path['path'])
        self.assertEqual(mget.call_count, 2)
        self.assertEqual(mwrite.call_count, 1)

    def test_get_sub_returns_none_when_atomic_write_fails(self):
        vtt_resp = MagicMock(text='WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello\n')
        with patch('resources.lib.ui.embed_extractor.client.get', return_value=vtt_resp), \
             patch('resources.lib.ui.embed_extractor.control.atomic_write_text', return_value=False):
            path = embed_extractor.get_sub('https://cdn.example/en.vtt', 'eng', sub_tag='failwrite')
        self.assertIsNone(path)


class TestSubSourceNegativePaths(unittest.TestCase):
    def test_subsource_search_handles_missing_key_http_500_and_malformed_json(self):
        meta = VideoMeta(title='Flame of Recca', tvshow='Flame of Recca', episode='7', season='1', is_tvshow=True, languages=['English'])
        self.assertEqual(SubSourceService.search(meta, {'subtitles.subsource.apikey': ''}), [])

        r500 = MagicMock(status_code=500)
        r500.json.return_value = {}
        with patch('resources.lib.subtitles.services.subsource.client.get', return_value=r500):
            self.assertEqual(SubSourceService.search(meta, {'subtitles.subsource.apikey': 'key123'}), [])

        r_bad = MagicMock(status_code=200)
        r_bad.json.return_value = 'not-a-dict'
        with patch('resources.lib.subtitles.services.subsource.client.get', return_value=r_bad):
            self.assertEqual(SubSourceService.search(meta, {'subtitles.subsource.apikey': 'key123'}), [])

    def test_subsource_download_handles_empty_body_missing_url_and_exception(self):
        res_no_url = SubtitleResult(service_name='subsource', display_name='SubSource', name='a.srt', lang='English', lang_code='en', download_url='')
        self.assertIsNone(SubSourceService.download(res_no_url, {}))

        res_ok = SubtitleResult(service_name='subsource', display_name='SubSource', name='a.srt', lang='English', lang_code='en', download_url='https://api.subsource.net/api/v1/subtitles/1/download')
        empty_resp = MagicMock(status_code=200, content=b'')
        with patch('resources.lib.subtitles.services.subsource.client.get', return_value=empty_resp):
            data = SubSourceService.download(res_ok, {'subtitles.subsource.apikey': 'k'})
        self.assertEqual(data, b'')

        with patch('resources.lib.subtitles.services.subsource.client.get', side_effect=OSError('reset')):
            self.assertIsNone(SubSourceService.download(res_ok, {'subtitles.subsource.apikey': 'k'}))


class TestPlayerNegativePaths(unittest.TestCase):
    def test_query_demuxer_chapters_handles_invalid_jsonrpc_payloads(self):
        wp = player.WatchlistPlayer()
        for bad_resp in ('', 'not-json', '{}', '{"result": {}}', '{"result": {"chapters": "bad"}}'):
            with patch('resources.lib.ui.player.xbmc.executeJSONRPC', return_value=bad_resp):
                self.assertFalse(wp.query_demuxer_chapters())

    def test_read_kodi_subtitle_delay_missing_db_returns_none(self):
        self.assertIsNone(player._read_kodi_subtitle_delay_ms(['/fake/path.mkv'], db_path='/nonexistent/MyVideos999.db'))
        self.assertIsNone(player._read_kodi_subtitle_delay_ms([]))

    def test_safe_seek_time_catches_eof_runtime_error(self):
        wp = player.WatchlistPlayer()
        with patch.object(wp, 'isPlaying', return_value=True), \
             patch.object(wp, 'seekTime', side_effect=RuntimeError('Player closed at EOF')):
            self.assertFalse(wp._safe_seek_time(1400.0))

    def test_is_skipped_filler_episode_boundaries(self):
        filler_map = {1: 'Canon', 2: 'Filler', 3: 'Mixed', 4: 'Recap'}
        self.assertFalse(player.WatchlistPlayer._is_skipped_filler_episode({'number': 1}, filler_map, True, True))
        self.assertTrue(player.WatchlistPlayer._is_skipped_filler_episode({'number': 2}, filler_map, True, False))
        self.assertFalse(player.WatchlistPlayer._is_skipped_filler_episode({'number': 3}, filler_map, True, False))
        self.assertTrue(player.WatchlistPlayer._is_skipped_filler_episode({'number': 3}, filler_map, True, True))
        self.assertFalse(player.WatchlistPlayer._is_skipped_filler_episode({'number': 3}, filler_map, False, True))
        self.assertFalse(player.WatchlistPlayer._is_skipped_filler_episode({'number': 'bad'}, filler_map, True, True))


if __name__ == '__main__':
    unittest.main()
