"""Regression tests for Track 1 hygiene fixes: lazy dict.get() fallbacks & HTTP art URL space encoding."""

import os
import sys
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

from resources.lib.WatchlistFlavor.MyAnimeList import MyAnimeListWLF
from resources.lib.WatchlistFlavor.Kitsu import KitsuWLF
from resources.lib.MalBrowser import MalBrowser
from resources.lib.OtakuBrowser import OtakuBrowser
from kanso_service import vfs as otaku_vfs


class TestHygieneRegressions(unittest.TestCase):
    def test_clean_art_dict_escapes_http_spaces_preserves_local_paths(self):
        raw = {
            'fanart': 'https://assets.fanart.tv/fanart/F_79151 (2).png',
            'poster': ['http://example.com/a b/c (1).jpg'],
            'studio': '/storage/emulated/0/Studio Ghibli/logo.png',
            'thumb': 'special://home/addons/Studio Logo.png',
            'empty': '   ',
            'none_val': None,
        }
        cleaned = otaku_vfs.clean_art_dict(raw)
        self.assertEqual(cleaned['fanart'], 'https://assets.fanart.tv/fanart/F_79151%20(2).png')
        self.assertEqual(cleaned['poster'], 'http://example.com/a%20b/c%20(1).jpg')
        self.assertEqual(cleaned['studio'], '/storage/emulated/0/Studio Ghibli/logo.png')
        self.assertEqual(cleaned['thumb'], 'special://home/addons/Studio Logo.png')
        self.assertNotIn('empty', cleaned)
        self.assertNotIn('none_val', cleaned)

    def test_mal_watchlist_view_large_only_picture_no_keyerror(self):
        wlf = MyAnimeListWLF.__new__(MyAnimeListWLF)
        wlf.title_lang = 'romaji'
        res = {
            'node': {
                'id': 12345,
                'title': 'Test Anime',
                'num_episodes': 12,
                'main_picture': {'large': 'https://cdn.myanimelist.net/large.jpg'},
            },
            'list_status': {'num_episodes_watched': 3, 'score': 8},
        }
        with patch('resources.lib.WatchlistFlavor.MyAnimeList.database.get_unique_ids', return_value={}), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.database.get_show_meta', return_value=None):
            view = wlf._base_watchlist_status_view(res, mal_dub={}, anilist_res=None)
        self.assertEqual(view['image']['poster'], 'https://cdn.myanimelist.net/large.jpg')
        self.assertEqual(view['image']['thumb'], 'https://cdn.myanimelist.net/large.jpg')

    def test_kitsu_watchlist_view_missing_canonical_title_no_keyerror(self):
        wlf = KitsuWLF.__new__(KitsuWLF)
        wlf.title_lang = 'romaji'
        wlf._KitsuWLF__get_title_lang = lambda: 'en'
        wlf.mapping_mal = lambda kid: 777
        res = {'attributes': {'progress': 1, 'ratingTwenty': 16}}
        eres = {
            'id': '99',
            'attributes': {
                'titles': {'en': 'English Title Only'},
                'episodeCount': 12,
                'posterImage': {'original': 'https://kitsu.io/poster.jpg'},
            },
        }
        with patch('resources.lib.WatchlistFlavor.Kitsu.database.get_unique_ids', return_value={}), \
             patch('resources.lib.WatchlistFlavor.Kitsu.database.get_show_meta', return_value=None):
            view = wlf._base_watchlist_view(res, eres, mal_dub={}, mal_id=777, anilist_res=None)
        self.assertIn('English Title Only', view['name'])

    def test_mal_browser_year_present_with_bad_start_date_no_valueerror(self):
        mb = MalBrowser.__new__(MalBrowser)
        mb.title_lang = 'title'
        mb.duration_to_seconds = lambda d: 1440
        mb._merge_offline_metadata_into_kodi_meta = lambda mid, km: km
        res = {
            'mal_id': 9001,
            'title': 'Show X',
            'title_english': 'Show X',
            'episodes': 12,
            'year': 2025,
            'aired': {'from': 'TBD'},
            'images': {'webp': {'large_image_url': 'https://cdn.example/x.webp'}},
            'genres': [],
            'studios': [],
        }
        captured = {}
        with patch('resources.lib.MalBrowser.database.update_show', side_effect=lambda mid, payload: captured.setdefault('meta', payload)):
            mb.database_update_show(res)
        self.assertIn('2025', str(captured['meta']))

    def test_otaku_browser_year_present_with_bad_start_date_no_valueerror(self):
        ob = OtakuBrowser.__new__(OtakuBrowser)
        ob.title_lang = 'title'
        ob.duration_to_seconds = lambda d: 1440
        ob._merge_offline_metadata_into_kodi_meta = lambda mid, km: km
        mal_res = {
            'mal_id': 9002,
            'title': 'Show Y',
            'title_english': 'Show Y',
            'episodes': 12,
            'year': 2026,
            'aired': {'from': 'N/A'},
            'images': {'webp': {'large_image_url': 'https://cdn.example/y.webp'}},
            'genres': [],
            'studios': [],
        }
        captured = {}
        with patch('resources.lib.KansoBrowser.database.update_show', side_effect=lambda mid, payload: captured.setdefault('meta', payload)):
            ob.database_update_show(mal_res=mal_res, anilist_res=None)
        self.assertIn('2026', str(captured['meta']))


if __name__ == '__main__':
    unittest.main()
