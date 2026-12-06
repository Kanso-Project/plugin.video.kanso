"""Option A.2 negative-path hardening tests for debrid providers, debrid_cloud, and resolver.resolve_silent."""

import os
import sys
import time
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

from resources.lib.ui import control, database
from resources.lib.debrid.real_debrid import RealDebrid
from resources.lib.debrid.all_debrid import AllDebrid
from resources.lib.debrid.premiumize import Premiumize
from resources.lib.debrid.torbox import TorBox
from resources.lib.debrid.debrid_link import DebridLink
from resources.lib.debrid.easydebrid import EasyDebrid
from resources.lib.windows import resolver


def _mock_resp(status_code=200, json_val=None, headers=None, text='', ok=None):
    r = MagicMock()
    r.status_code = status_code
    r.ok = (200 <= status_code < 300) if ok is None else ok
    r.headers = headers or {}
    r.text = text
    if isinstance(json_val, Exception):
        r.json.side_effect = json_val
    else:
        r.json.return_value = {} if json_val is None else json_val
    return r


class TestDebridNegativePaths(unittest.TestCase):
    def tearDown(self):
        for key in ('realdebrid.token', 'realdebrid.refresh', 'debridlink.token', 'debridlink.refresh'):
            control.setSetting(key, '')
        control.setInt('realdebrid.expiry', 0)
        control.setInt('debridlink.expiry', 0)

    def test_premiumize_429_caps_retry_after_and_aborts_on_shutdown(self):
        pm = Premiumize()
        r429 = _mock_resp(429, headers={'Retry-After': '999'})
        r200 = _mock_resp(200, json_val={'status': 'success'})
        waits = []
        with patch('resources.lib.debrid.premiumize.client.get', side_effect=[r429, r200]), \
             patch.object(control.monitor, 'waitForAbort', side_effect=lambda s: (waits.append(s), False)[1]):
            res = pm._request_with_backoff('get', 'https://www.premiumize.me/api/account/info')
        self.assertIs(res, r200)
        self.assertEqual(len(waits), 1)
        self.assertLessEqual(waits[0], 3.5)
        self.assertGreaterEqual(waits[0], 3.0)

        # Invalid Retry-After header + abort during backoff returns None without retrying
        r429_bad = _mock_resp(429, headers={'Retry-After': 'not-a-number'})
        with patch('resources.lib.debrid.premiumize.client.get', return_value=r429_bad) as mget, \
             patch.object(control.monitor, 'waitForAbort', return_value=True):
            res_abort = pm._request_with_backoff('get', 'https://www.premiumize.me/api/account/info')
        self.assertIsNone(res_abort)
        self.assertEqual(mget.call_count, 1)

    def test_debrid_link_429_backoff_and_proactive_oauth_refresh(self):
        control.setSetting('debridlink.token', 'tok_old')
        control.setSetting('debridlink.refresh', 'ref_old')
        control.setInt('debridlink.expiry', int(time.time()) + 120)  # inside 300s refresh window
        dl = DebridLink()
        with patch.object(dl, 'refreshToken') as mref:
            hdrs = dl.headers()
        self.assertEqual(mref.call_count, 1)
        self.assertIn('Authorization', hdrs)

        r429 = _mock_resp(429, headers={'Retry-After': '0.1'})
        r200 = _mock_resp(200, json_val={'success': True})
        with patch('resources.lib.debrid.debrid_link.client.post', side_effect=[r429, r200]), \
             patch.object(control.monitor, 'waitForAbort', return_value=False) as mwait:
            out = dl._request_with_backoff('post', 'https://debrid-link.fr/api/v2/seedbox/add')
        self.assertIs(out, r200)
        self.assertGreaterEqual(mwait.call_args[0][0], 1.0)

    def test_easydebrid_503_and_429_backoff_and_malformed_files(self):
        ed = EasyDebrid()
        r503 = _mock_resp(503, headers={'Retry-After': '2'})
        r200 = _mock_resp(200, json_val={'files': []})
        with patch('resources.lib.debrid.easydebrid.client.post', side_effect=[r503, r200]), \
             patch.object(control.monitor, 'waitForAbort', return_value=False):
            link = ed.resolve_hoster('magnet:?xt=urn:btih:abc', episode='1', pack_select=False)
        self.assertIsNone(link)

        # Abort during 429 returns None cleanly
        r429 = _mock_resp(429, headers={'Retry-After': 'bad'})
        with patch('resources.lib.debrid.easydebrid.client.get', return_value=r429), \
             patch.object(control.monitor, 'waitForAbort', return_value=True):
            self.assertFalse(ed.status())

    def test_realdebrid_proactive_refresh_and_html_challenge_handling(self):
        control.setSetting('realdebrid.token', 'rd_tok')
        control.setSetting('realdebrid.refresh', 'rd_ref')
        control.setInt('realdebrid.expiry', int(time.time()) + 60)  # inside 300s buffer
        rd = RealDebrid()
        with patch.object(rd, 'refreshToken') as mref:
            hdrs = rd.headers()
        self.assertEqual(mref.call_count, 1)
        self.assertEqual(hdrs['Authorization'], 'Bearer rd_tok')

        # HTML error page during auth_loop returns False cleanly
        r_html = _mock_resp(200, json_val=ValueError('<html>502 Bad Gateway</html>'), ok=True)
        with patch('resources.lib.debrid.real_debrid.client.get', return_value=r_html):
            self.assertFalse(rd.auth_loop())

    def test_alldebrid_and_torbox_negative_auth_and_status(self):
        ad = AllDebrid()
        with patch('resources.lib.debrid.all_debrid.client.get', return_value=_mock_resp(502, ok=False)), \
             patch('resources.lib.debrid.all_debrid.control.ok_dialog') as mok:
            ad.status()
        self.assertEqual(mok.call_count, 1)

        tb = TorBox()
        with patch('resources.lib.debrid.torbox.client.get', return_value=_mock_resp(503, ok=False)), \
             patch('resources.lib.debrid.torbox.control.ok_dialog') as mok2:
            tb.auth()
        self.assertEqual(mok2.call_count, 1)

        # Malformed JSON from device/start
        with patch('resources.lib.debrid.torbox.client.get', return_value=_mock_resp(200, json_val=ValueError('bad json'), ok=True)), \
             patch('resources.lib.debrid.torbox.control.ok_dialog') as mok3:
            tb.auth()
        self.assertEqual(mok3.call_count, 1)


class TestResolverSilentC34Pruning(unittest.TestCase):
    def test_resolve_silent_prunes_dead_upcloud_proxy_and_falls_back_to_second_server(self):
        dead_cand = {
            'provider': 'hianime',
            'type': 'direct',
            'release_title': 'HD-1',
            'url': 'https://upcloud.animanga.fun/proxy?url=https%3A%2F%2Ffetch.nexabloom.top%2Fmaster.m3u8',
            'subs': [],
        }
        good_cand = {
            'provider': 'hianime',
            'type': 'direct',
            'release_title': 'HD-2',
            'url': 'https://megacloud.animanga.fun/proxy?url=https%3A%2F%2Fcdn.example%2Fmaster.m3u8',
            'subs': [{'url': 'https://cdn.example/en.vtt', 'lang': 'English'}],
        }
        sources = [dead_cand, good_cand]

        def _fake_prefetch(link):
            if 'upcloud.animanga.fun' in str(link):
                return None
            return {'url': link, 'headers': {'Referer': 'https://megaplay.buzz/'}}

        with patch('resources.lib.windows.resolver._resolve_candidate_raw_link', side_effect=lambda h, r, s: s['url']), \
             patch.object(resolver.Resolver, 'prefetch_play_link', side_effect=_fake_prefetch), \
             patch('resources.lib.windows.resolver._mark_candidate_mirror_failure') as m_mark, \
             patch('resources.lib.windows.resolver.database.set_episode_sources') as m_set_ep, \
             patch('resources.lib.windows.resolver.database.save_playback_failover_context') as m_save_fo:
            out = resolver.resolve_silent(sources, episode='7', mal_id='238')

        self.assertIsNotNone(out)
        self.assertEqual(out['source']['release_title'], 'HD-2')
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]['release_title'], 'HD-2')
        self.assertEqual(m_mark.call_count, 1)
        self.assertEqual(m_set_ep.call_count, 1)
        self.assertEqual(m_save_fo.call_count, 1)

    def test_resolve_silent_clears_cached_sources_when_all_top_candidates_fail(self):
        sources = [
            None,
            {'provider': 'hianime', 'type': 'direct', 'url': 'https://upcloud.animanga.fun/bad1'},
            {'provider': 'anikoto', 'type': 'direct', 'url': 'https://upcloud.animanga.fun/bad2'},
        ]
        with patch('resources.lib.windows.resolver._resolve_candidate_raw_link', side_effect=RuntimeError('boom')), \
             patch('resources.lib.windows.resolver._mark_candidate_mirror_failure') as m_mark, \
             patch('resources.lib.windows.resolver.database.clear_episode_sources') as m_clear:
            out = resolver.resolve_silent(sources, episode=12, mal_id=19769)

        self.assertIsNone(out)
        self.assertEqual(sources, [])
        self.assertEqual(m_mark.call_count, 2)
        self.assertEqual(m_clear.call_count, 1)

    def test_resolve_silent_empty_and_bool_mal_id_guards(self):
        self.assertIsNone(resolver.resolve_silent([], episode='1', mal_id='100'))
        self.assertIsNone(resolver.resolve_silent(None, episode='1', mal_id='100'))
        sources = [{'provider': 'hianime', 'type': 'direct', 'url': 'https://cdn.example/ok.m3u8'}]
        with patch('resources.lib.windows.resolver._resolve_candidate_raw_link', return_value='https://cdn.example/ok.m3u8'), \
             patch.object(resolver.Resolver, 'prefetch_play_link', return_value={'url': 'https://cdn.example/ok.m3u8', 'headers': {}}), \
             patch('resources.lib.windows.resolver.database.save_playback_failover_context') as m_save:
            out = resolver.resolve_silent(sources, episode=True, mal_id=False)
        self.assertIsNotNone(out)
        self.assertEqual(m_save.call_count, 0)


if __name__ == '__main__':
    unittest.main()
