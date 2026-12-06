"""Unit tests for pages/torrent_base.py (TorrentScraperBase) and bitsearch.py tail-latency circuit breaker."""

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

from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.pages import nyaa, animetosho, bitsearch, piratebay, nekobt, torrentio
from resources.lib.ui import control


class _DummyTorrentScraper(TorrentScraperBase):
    _BASE_URL = 'https://primary.example/'

    def __init__(self):
        self._init_sticky_hosts('nyaa', 'https://primary.example/', 'https://primary-example.translate.goog/?_x_tr_sl=es')
        self.sources = []
        self.cached = []
        self.uncached = []
        self.rescrape = False


class TestTorrentScraperBase(unittest.TestCase):
    def test_all_six_torrent_scrapers_inherit_from_torrent_base(self):
        for mod in (nyaa, animetosho, bitsearch, piratebay, nekobt, torrentio):
            self.assertTrue(issubclass(mod.Sources, TorrentScraperBase), f"{mod.__name__}.Sources must inherit TorrentScraperBase")

    def test_sticky_fallback_switches_active_host_and_logs_both_failed(self):
        s = _DummyTorrentScraper()
        s._active_base_url = 'https://primary.example/'
        s._fallback_base_url = 'https://alt.translate.goog/?_x_tr_sl=es'

        calls = []

        def _try_switch(base_url):
            calls.append(base_url)
            if 'primary.example' in base_url:
                return None, 'http_503'
            return '<html>ok</html>', 'ok'

        out = s._fetch_with_sticky_fallback('TestProv', _try_switch)
        self.assertEqual(out, '<html>ok</html>')
        self.assertEqual(s._active_base_url, 'https://alt.translate.goog/?_x_tr_sl=es')
        self.assertEqual(len(calls), 2)

        # Next call goes straight to the switched sticky host
        out2 = s._fetch_with_sticky_fallback('TestProv', _try_switch)
        self.assertEqual(out2, '<html>ok</html>')
        self.assertEqual(len(calls), 3)

        # Both failing returns None cleanly
        s2 = _DummyTorrentScraper()
        s2._active_base_url = 'https://primary.example/'
        s2._fallback_base_url = 'https://alt.translate.goog/?_x_tr_sl=es'
        self.assertIsNone(s2._fetch_with_sticky_fallback('TestProv', lambda u: (None, 'no_response')))

    def test_format_size_and_parse_titles_and_dedup_by_hash(self):
        self.assertEqual(TorrentScraperBase._format_size(512), '512.00 B')
        self.assertEqual(TorrentScraperBase._format_size(1024 * 1024), '1.00 MB')
        self.assertEqual(TorrentScraperBase._format_size(1024 ** 5), '1.00 PB')
        self.assertEqual(TorrentScraperBase._format_size('invalid'), '0 B')

        titles = TorrentScraperBase._parse_titles('(Flame of Recca)|(Rekka no Honoo)')
        self.assertIn('Flame of Recca', titles)

        deduped = TorrentScraperBase._dedup_torrents_by_hash([
            None,
            {'hash': 'AABB', 'name': 'a'},
            [{'hash': 'aabb', 'name': 'dup'}, {'hash': 'CCDD', 'name': 'b'}, {'hash': '', 'name': 'empty'}],
        ])
        self.assertEqual([d['hash'] for d in deduped], ['aabb', 'ccdd'])

    def test_append_cache_uncached_noduplicates_prefers_seeders_then_bytes(self):
        s = _DummyTorrentScraper()
        s.sources = [
            {'hash': '', 'debrid_provider': 'RD', 'cached': True, 'seeders': 10, 'byte_size': 100},
            {'hash': 'h1', 'debrid_provider': 'RD', 'cached': True, 'seeders': 5, 'byte_size': 100},
            {'hash': 'h1', 'debrid_provider': 'RD', 'cached': True, 'seeders': 15, 'byte_size': 100},
            {'hash': 'h1', 'debrid_provider': 'RD', 'cached': True, 'seeders': 15, 'byte_size': 500},
            {'hash': 'h1', 'debrid_provider': 'PM', 'cached': True, 'seeders': 2, 'byte_size': 100},
            {'hash': 'h2', 'debrid_provider': 'RD', 'cached': False, 'seeders': 8, 'byte_size': 200},
        ]
        s.append_cache_uncached_noduplicates()
        self.assertEqual(len(s.cached), 2)
        self.assertEqual(len(s.uncached), 1)
        rd_h1 = [c for c in s.cached if c['debrid_provider'] == 'RD'][0]
        self.assertEqual(rd_h1['seeders'], 15)
        self.assertEqual(rd_h1['byte_size'], 500)

    def test_build_torrent_source_and_debrid_cache_helper(self):
        item = {
            'name': '[Judas] Frieren S01 Complete Batch [1080p][Dual-Audio]',
            'hash': '1234567890abcdef1234567890abcdef12345678',
            'size': '12.5 GB',
            'seeders': 40,
            'downloads': 100,
            'magnet': 'magnet:?xt=urn:btih:1234567890abcdef1234567890abcdef12345678',
            'debrid_provider': 'Real-Debrid',
            'package': True,
        }
        src = TorrentScraperBase.build_torrent_source(
            item, '01', 'torrentio', cached=False, parse_size_str=True, mark_batch_if_pack=True, extra_fields={'filename': 'ep1.mkv'}
        )
        self.assertEqual(src['type'], 'torrent (uncached)')
        self.assertEqual(src['filename'], 'ep1.mkv')
        self.assertGreater(src['byte_size'], 10_000_000_000)
        self.assertTrue(src['package'])
        self.assertIn('BATCH', src['info'])

        # Exercise _check_debrid_cache_and_build with both cached & uncached
        s = _DummyTorrentScraper()
        fake_debrid_cls = MagicMock()
        fake_debrid_cls.return_value.torrentCacheCheck.return_value = ([dict(item)], [dict(item, seeders=5)])
        control.setBool('show.uncached', True)
        built = s._check_debrid_cache_and_build(
            [dict(item)],
            '01',
            bitsearch.Sources.parse_bitsearch_view,
            mal_id=52991,
            media_type='episode',
            debrid_cls=fake_debrid_cls,
            uncached_nonzero_only=True,
            is_show_pack=True,
            pass_show_pack=True,
        )
        self.assertEqual(len(built), 2)
        self.assertEqual(s._check_debrid_cache_and_build([], '01', bitsearch.Sources.parse_bitsearch_view, mal_id=1, media_type='episode', debrid_cls=fake_debrid_cls), [])


class TestBitsearchTailLatencyGuard(unittest.TestCase):
    def test_bitsearch_caps_episode_queries_and_trips_fail_fast_circuit_breaker(self):
        bs = bitsearch.Sources()
        called_queries = []

        def _fake_get(url, headers=None, timeout=None):
            called_queries.append((url, timeout))
            return None  # simulate timeout / unreachable bitsearch.to

        with patch('resources.lib.pages.bitsearch.client.get', side_effect=_fake_get), \
             patch('resources.lib.pages.bitsearch.utils.parallel_process', side_effect=lambda tasks, fn: [fn(t) for t in tasks]):
            res = bs.get_sources('(Flame of Recca)|(Rekka no Honoo)|(Extra Alias)', '238', '1', 'FINISHED', 'episode', season='1')

        self.assertEqual(res, {'cached': [], 'uncached': []})
        # Fail-fast circuit breaker trips after 2 consecutive failures instead of firing 10+ requests
        self.assertEqual(len(called_queries), 2)
        self.assertTrue(all(t == 4 for _, t in called_queries))
        self.assertTrue(bs._is_scrape_aborted())

    def test_bitsearch_caps_total_queries_to_max_four_even_when_healthy(self):
        bs = bitsearch.Sources()
        called_queries = []
        ok_resp = MagicMock(status_code=200, text='<html>no magnets</html>')

        def _fake_get(url, headers=None, timeout=None):
            called_queries.append(url)
            return ok_resp

        with patch('resources.lib.pages.bitsearch.client.get', side_effect=_fake_get), \
             patch('resources.lib.pages.bitsearch.utils.parallel_process', side_effect=lambda tasks, fn: [fn(t) for t in tasks]):
            bs.get_sources('(Title A)|(Title B)|(Title C)', '238', '1', 'FINISHED', 'episode', season='1')

        self.assertLessEqual(len(called_queries), bitsearch.Sources._MAX_EPISODE_QUERIES)
        self.assertFalse(bs._is_scrape_aborted())


if __name__ == '__main__':
    unittest.main()
