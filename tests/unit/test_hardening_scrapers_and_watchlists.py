"""Option A.2 negative-path hardening tests for WAF fast-fail, URL joining, sequel alias parity, and WatchlistFlavor Page 2+."""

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

from resources.lib.ui import client, domains, source_utils
from resources.lib.pages import Sources as MainSources
from resources.lib.WatchlistFlavor.AniList import AniListWLF
from resources.lib.WatchlistFlavor.Simkl import SimklWLF


class TestScraperAndTransportHardening(unittest.TestCase):
    def test_domains_join_url_preserves_translate_goog_query_params(self):
        alt = 'https://animetosho-net.translate.goog/?_x_tr_sl=es&_x_tr_tl=en'
        joined = domains.join_url(alt, 'search')
        self.assertEqual(joined.count('?'), 1)
        self.assertIn('/search?', joined)
        self.assertIn('_x_tr_sl=es', joined)

    def test_cloudflare_hard_waf_block_detection_fast_fails(self):
        hard_block_html = '<html><head><title>Attention Required! | Cloudflare</title></head><body>Sorry, you have been blocked</body></html>'
        self.assertTrue(client._is_cf_hard_waf_block(hard_block_html))
        self.assertFalse(client._is_cf_hard_waf_block('<html>normal page</html>'))
        self.assertFalse(client._is_cf_solvable_challenge(403, {'cf-mitigated': 'challenge'}, hard_block_html))
        self.assertTrue(client._is_cf_solvable_challenge(403, {'cf-mitigated': 'challenge'}, '<html>__cf_chl_f_tk</html>'))

    def test_sequel_season_aliases_parity_in_filter_and_sort_stages(self):
        aliases = source_utils.expand_sequel_season_aliases(
            'Blue Exorcist: Beyond the Snow Saga',
            ['Ao no Exorcist: Yuki no Hate-hen'],
            season=4,
        )
        self.assertTrue(any('Season 4' in a or 'S04' in a or 'Blue Exorcist' in a for a in aliases))

        # Exact title vs derivative title scoring isolation invariant
        exact_score = source_utils.score_title_candidate('[SubsPlease] Monster - 01 (1080p).mkv', 'Monster')
        deriv_score = source_utils.score_title_candidate('[SubsPlease] Re:Monster - 01 (1080p).mkv', 'Monster')
        self.assertGreaterEqual(exact_score, 140)
        self.assertLessEqual(deriv_score, 40)

        # sortSources filters out derivative title while preserving arc-sequel season-numbered torrent
        torrents = [
            {
                'release_title': '[Judas] Blue Exorcist S04E01 [1080p][Dual-Audio].mkv',
                'quality': 3,
                'type': 'torrent',
                'size': '500 MB',
                'byte_size': 500 * 1024 * 1024,
                'seeders': 50,
                'provider': 'nyaa',
                'cached': True,
                'info': ['DUAL-AUDIO'],
                'lang': 2,
            },
            {
                'release_title': '[SubsPlease] Re:Blue Exorcist - 01 (1080p).mkv',
                'quality': 3,
                'type': 'torrent',
                'size': '500 MB',
                'byte_size': 500 * 1024 * 1024,
                'seeders': 50,
                'provider': 'nyaa',
                'cached': True,
                'info': ['DUAL-AUDIO'],
                'lang': 2,
            },
        ]
        from resources.lib.ui import control
        control.setSetting('general.fileFilter', '0')
        control.setInt('general.source', 0)
        with patch('resources.lib.pages.database.get_mappings', return_value={}), \
             patch('resources.lib.pages.database.get_mapping_aliases', return_value=[]):
            ranked = MainSources.sortSources(
                torrent_list=torrents,
                hoster_list=[],
                embed_list=[],
                cloud_files=[],
                local_files=[],
                media_type='episodes',
                duration=1440,
                mal_id=58516,
                show_title='Blue Exorcist: Beyond the Snow Saga',
                season=4,
            )
        self.assertTrue(any('Blue Exorcist S04E01' in s['release_title'] for s in ranked))

    def test_watchlist_anilist_and_simkl_handle_empty_and_partial_page2_payloads(self):
        al = AniListWLF.__new__(AniListWLF)
        al.title_lang = 'romaji'
        partial_entry = {
            'progress': 0,
            'score': 0,
            'media': {
                'id': 55555,
                'idMal': 44444,
                'title': {'romaji': 'Partial Page2 Show', 'english': None, 'userPreferred': 'Partial Page2 Show'},
                'episodes': None,
                'coverImage': {'extraLarge': 'https://cdn.anilist.co/p.jpg'},
                'startDate': {'year': None, 'month': None, 'day': None},
                'format': 'TV',
            },
        }
        with patch('resources.lib.WatchlistFlavor.AniList.database.get_unique_ids', return_value={}), \
             patch('resources.lib.WatchlistFlavor.AniList.database.get_show_meta', return_value=None):
            view = al.base_watchlist_status_view(partial_entry, mal_dub={})
        self.assertIn('Partial Page2 Show', view['name'])

        sk = SimklWLF.__new__(SimklWLF)
        sk.title_lang = 'romaji'
        sk.token = 'tok'
        sk.client_id = 'cid'
        r503 = MagicMock(ok=False, status_code=503, text='<html>err</html>')
        r503.json.return_value = {}
        with patch('resources.lib.WatchlistFlavor.Simkl.client.get', return_value=r503):
            self.assertIsNone(sk.get_last_activity_timestamp())


if __name__ == '__main__':
    unittest.main()
