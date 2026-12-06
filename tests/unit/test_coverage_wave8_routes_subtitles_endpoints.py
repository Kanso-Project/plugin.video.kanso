"""Wave 8 coverage tests: routes, subtitles, endpoints, subtitle service entrypoint."""

import base64
import gzip
import importlib.util
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from resources.lib import subtitles
from resources.lib.endpoints import introdb
from resources.lib.routes import history, playback, tools_diagnostics, tools_settings
from resources.lib.subtitles.models import SubtitleResult
from resources.lib.subtitles.services import (
    addic7ed,
    animetosho as sub_animetosho,
    bsplayer,
    opensubtitles,
    podnadpisi,
    subdl,
    subsource,
)
from resources.lib.ui import control
from tests.kodi_profile import KodiProfile


def _load_subtitle_service():
    svc_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
        'service.subtitles.kanso',
        'service.py',
    )
    spec = importlib.util.spec_from_file_location('otaku_sub_service_main', svc_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestWave8RoutesAndEndpoints(unittest.TestCase):
    def test_introdb_get_segments(self):
        self.assertIsNone(introdb.get_segments(''))
        with patch('resources.lib.endpoints.introdb.database.get', return_value={'intro': {'start_sec': 10, 'end_sec': 95}}):
            seg = introdb.get_segments('tt1234567', season=1, episode=2, is_movie=False)
        self.assertEqual(seg['intro']['start_sec'], 10)

    def test_history_routes_and_add_watch_history(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_wh = control.watch_history_json
            control.watch_history_json = os.path.join(tmpdir, 'watch_history.json')
            try:
                with open(control.watch_history_json, 'w', encoding='utf-8') as f:
                    json.dump({'history': [{'mal_id': 1, 'title': 'Show', 'poster': 'p.jpg', 'UniqueIDs': {'mal_id': '1'}}]}, f)
                items = history.add_watch_history([{'name': 'Base'}])
                self.assertGreater(len(items), 1)

                with patch('resources.lib.routes.history.control.setSetting') as mock_set, \
                     patch('resources.lib.routes.history.control.notify'), \
                     patch('resources.lib.routes.history.control.refresh'):
                    history.CLEAR_LAST_WATCHED('', {})
                    history.REMOVE_WATCH_HISTORY('1/', {})
                mock_set.assert_called_once_with('addon.last_watched', '')
                with open(control.watch_history_json, 'r', encoding='utf-8') as f:
                    self.assertEqual(json.load(f)['history'], [])
            finally:
                control.watch_history_json = orig_wh

    def test_playback_helpers_and_play_movie(self):
        self.assertEqual(playback.remove_punctuation('Re:Zero - Starting!'), 'ReZero  Starting')
        with patch('resources.lib.indexers.jikanmoe.JikanAPI.get_episode_meta', return_value=[{'mal_id': 1, 'title': 'Episode 1'}]), \
             patch('resources.lib.routes.playback.database.get_show', return_value={'kodi_meta': json.dumps({'name': 'Show'})}):
            self.assertEqual(playback.find_episode_by_title([5114, 1], ['Episode 1'], show_title='Show')['episode_number'], 1)

        with KodiProfile('22', strict_skin_controls=True), \
             patch('resources.lib.windows.resolver.Resolver.doModal', return_value='http://cdn.example/v.mkv'):
            out = playback._show_resolver({'mal_id': 1}, [{'release_title': 'Show'}])
        self.assertEqual(out, 'http://cdn.example/v.mkv')

        with patch('resources.lib.OtakuBrowser.OtakuBrowser.get_anime_data'), \
             patch('resources.lib.routes.playback.database.get_show_meta', return_value=None), \
             patch('resources.lib.routes.playback.database.get_show', return_value=None), \
             patch('resources.lib.routes.playback.control.exit_code') as mock_exit:
            playback.PLAY_MOVIE('5114/0', {})
        mock_exit.assert_called_once()

    def test_tools_diagnostics_and_settings_routes(self):
        with patch('resources.lib.routes.tools_diagnostics.control.ok_dialog'), \
             patch('xbmcplugin.endOfDirectory'):
            tools_diagnostics.PROBE_SETTINGS('', {})

        with patch('resources.lib.routes.tools_settings._extract_fanart_list', return_value=['http://img/f1.jpg']), \
             patch('resources.lib.routes.tools_settings.control.getStringList', side_effect=[[], []]), \
             patch('resources.lib.routes.tools_settings.control.setStringList') as mock_set_list, \
             patch('resources.lib.routes.tools_settings.control.ok_dialog'), \
             patch('resources.lib.routes.tools_settings.control.ADDON.openSettings') as mock_open, \
             patch('resources.lib.routes.tools_settings.control.clearSettingsCache'), \
             patch('resources.lib.routes.tools_settings.control.process_context'), \
             patch('resources.lib.routes.tools_settings.control.setBool') as mock_set_bool, \
             patch('resources.lib.routes.tools_settings.control.setInt') as mock_set_int, \
             patch('resources.lib.routes.tools_settings.control.setSetting') as mock_set_str:
            tools_settings.FANART('5114/0', {})
            tools_settings.SETTINGS('', {})
            tools_settings.SET_SETTINGS('', {'b': 'true', 'b2': 'false', 'i': '42', 'general.filters': 'a,b', 's': 'val'})
        self.assertEqual(mock_set_list.call_count, 3)
        mock_open.assert_called_once()
        mock_set_bool.assert_any_call('b', True)
        mock_set_bool.assert_any_call('b2', False)
        mock_set_int.assert_called_with('i', 42)
        mock_set_str.assert_called_with('s', 'val')


class TestWave8SubtitlesAndServiceMain(unittest.TestCase):
    def test_subtitles_manual_search_and_service_downloads(self):
        with patch('resources.lib.subtitles.get_subtitles_settings', return_value={'subtitles.enabled': True}), \
             patch('resources.lib.subtitles.get_meta_for_manual_search', return_value=MagicMock()), \
             patch('resources.lib.subtitles.search_all_services', return_value=['sub1']):
            self.assertEqual(subtitles.manual_search_subtitles('Show'), ['sub1'])

        delay = sub_animetosho._parse_retry_after(MagicMock(headers={'Retry-After': '1.5'}))
        self.assertTrue(1.5 <= delay <= 3.0)

        res_item = MagicMock(
            download_url='https://example.com/sub.srt',
            action_args={'referer': 'https://example.com', 'sub_id': '12', 'file_id': 99, 'token': 'tok', 'apikey': 'k'},
        )
        ok_bytes = MagicMock(status_code=200, content=b'1\n00:00:01,000 --> 00:00:02,000\nHi\n')
        gzipped = base64.b64encode(gzip.compress(b'subdata')).decode('ascii')
        bs_resp = MagicMock(status_code=200, text=f'<root><data>{gzipped}</data></root>')
        os_tok_resp = MagicMock(status_code=200)
        os_tok_resp.json.return_value = {'link': 'https://dl.example/sub.srt'}

        with patch('resources.lib.ui.client.get', return_value=ok_bytes), \
             patch('resources.lib.ui.client.post', side_effect=[bs_resp, os_tok_resp]):
            self.assertEqual(addic7ed.Addic7edService.download(res_item, {}), ok_bytes.content)
            self.assertEqual(bsplayer.BSPlayerService.download(res_item, {}), b'subdata')
            self.assertEqual(opensubtitles.OpenSubtitlesService.download(res_item, {}), ok_bytes.content)
            self.assertEqual(podnadpisi.PodnadpisiService.download(res_item, {}), ok_bytes.content)
            self.assertEqual(subdl.SubDLService.download(res_item, {}), ok_bytes.content)
            self.assertEqual(subsource.SubSourceService.download(res_item, {}), ok_bytes.content)

    def test_subtitle_service_main_entrypoint(self):
        sub_svc = _load_subtitle_service()
        with patch.object(sub_svc, 'handle_request', return_value=0) as mock_handle:
            rc = sub_svc.main(['service.py', '7', '?action=search'])
        self.assertEqual(rc, 0)
        mock_handle.assert_called_once_with(7, '?action=search')
