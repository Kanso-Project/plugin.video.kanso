# -*- coding: utf-8 -*-
"""Unit tests for Search menu fix, By Year & Season promotion, Meta API Discover hub, and Meta Episode API upgrades."""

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

import conftest  # Centralized Kodi mock harness  # noqa: F401

from resources.lib import Main
from resources.lib.AniListBrowser import AniListBrowser
from resources.lib.MalBrowser import MalBrowser
from resources.lib.indexers.anidb import ANIDBAPI
from resources.lib.indexers.anizip import ANIZIPAPI
from resources.lib.indexers.jikanmoe import JikanAPI
from resources.lib.indexers.kanso import KansoAPI
from resources.lib.indexers.kitsu import KitsuAPI
from resources.lib.routes import discover as discover_routes
from resources.lib.ui import control, database, discover_catalog, router, utils
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui.database_sync import SyncDatabase


def _sample_mal_anime(mal_id=52991, title='Frieren', score=9.24, episodes=28, rating='PG-13'):
    return {
        'mal_id': mal_id,
        'title': title,
        'title_english': title,
        'synopsis': 'A fantasy journey.',
        'rating': rating,
        'duration': '24 min per ep',
        'genres': [{'mal_id': 10, 'name': 'Fantasy'}],
        'studios': [{'mal_id': 11, 'name': 'Madhouse'}],
        'status': 'Finished Airing',
        'aired': {'from': '2023-09-29T00:00:00+00:00'},
        'year': 2023,
        'score': score,
        'scored_by': 500000,
        'episodes': episodes,
        'type': 'TV',
        'images': {
            'webp': {'large_image_url': 'https://img.example/poster.webp'},
            'jpg': {'large_image_url': 'https://img.example/poster.jpg'},
        },
    }


def _sample_al_anime(mal_id=52991, al_id=154587, title='Frieren', score=91, episodes=28, fmt='TV', adult=False):
    return {
        'id': al_id,
        'idMal': mal_id,
        'type': 'ANIME',
        'isAdult': adult,
        'title': {'romaji': title, 'english': title},
        'coverImage': {'extraLarge': 'https://img.example/al.jpg'},
        'bannerImage': 'https://img.example/banner.jpg',
        'startDate': {'year': 2023, 'month': 9, 'day': 29},
        'description': 'A fantasy journey.',
        'synonyms': [],
        'format': fmt,
        'episodes': episodes,
        'status': 'FINISHED',
        'genres': ['Fantasy'],
        'duration': 24,
        'countryOfOrigin': 'JP',
        'averageScore': score,
        'trailer': None,
        'studios': {'edges': [{'isMain': True, 'node': {'name': 'MADHOUSE'}}]},
    }


class TestSearchFixAndMenuPromotion(unittest.TestCase):
    def test_search_menu_has_strictly_three_clean_options(self):
        """Main Menu -> Search must contain only Search Both, Search Movies, and Search TV."""
        import re
        po_path = os.path.join(_REPO_ROOT, 'resources', 'language', 'resource.language.en_gb', 'strings.po')
        with open(po_path, encoding='utf-8') as f:
            po_text = f.read()
        po_map = {
            int(m.group(1)): m.group(2)
            for m in re.finditer(r'msgctxt "#(\d+)"\s+msgid "([^"]*)"', po_text)
        }
        with patch('resources.lib.ui.control.lang', side_effect=lambda sid: po_map.get(sid, '')):
            items = Main.get_menu_items('search')

        self.assertEqual(len(items), 3)
        self.assertEqual([i[0] for i in items], ['Search Both', 'Search Movies', 'Search TV'])
        self.assertEqual([i[1] for i in items], ['search_history_anime', 'search_history_movie', 'search_history_tv_show'])
        for label, _url, _img, _info in items:
            self.assertNotIn('RSS', label)
            self.assertNotIn('Debrid', label)
            self.assertNotIn('Bumper', label)
        # Active settings.xml string IDs #30062-#30065 remain intact
        self.assertIn('Quota', po_map[30062])
        self.assertIn('Lazy', po_map[30064])

    def test_year_season_promoted_to_main_and_all_category_menus(self):
        main_urls = [u for _, u, _, _ in Main.get_menu_items('main')]
        self.assertIn('browse_year_season', main_urls)
        self.assertIn('discover', main_urls)
        for cat_key, suf in Main._CATEGORY_SUFFIX.items():
            cat_urls = [u for _, u, _, _ in Main.get_menu_items(cat_key)]
            self.assertIn(f'browse_year_season{suf}', cat_urls)

    def test_router_resolves_all_discover_and_year_season_routes(self):
        for route_url in (
            'browse_year_season',
            'browse_year_season_movie',
            'browse_year_season_ova',
            'browse_decade/2010s',
            'browse_year/2024/FALL',
            'browse_year_filter/2024/ALL',
            'browse_year_sort/2024/ALL',
            'discover',
            'discover_pulse',
            'discover_curated',
            'discover_facets',
            'discover_collection/hidden_gems',
            'discover_studios',
            'discover_studio/569',
            'discover_top_episodes',
            'discover_recent_episodes',
            'anime_themes/52991',
        ):
            self.assertEqual(router.resolve_route_module(route_url), 'resources.lib.routes.discover')

    def test_migration_inserts_new_menus_once_and_respects_user_hide(self):
        store = {
            'menu.mainmenu.order': 'airing_next_season,trending,search,tools',
            'menu.mainmenu.config': 'airing_next_season,trending,search,tools',
            'movie.mainmenu.order': 'airing_next_season_movie,trending_movie',
            'movie.mainmenu.config': 'airing_next_season_movie,trending_movie',
        }
        with patch('resources.lib.ui.control.getSetting', side_effect=lambda k, default='': store.get(k, default)), \
             patch('resources.lib.ui.control.setSetting', side_effect=lambda k, v: store.__setitem__(k, v)), \
             patch('resources.lib.ui.control.getStringList', side_effect=lambda k: [x for x in store.get(k, '').split(',') if x]), \
             patch('resources.lib.ui.control.setStringList', side_effect=lambda k, lst: store.__setitem__(k, ','.join(lst))):
            SyncDatabase._migrate_discover_and_year_season_menu()
            self.assertEqual(
                store['menu.mainmenu.order'],
                'airing_next_season,browse_year_season,discover,trending,search,tools',
            )
            self.assertEqual(
                store['menu.mainmenu.config'],
                'airing_next_season,browse_year_season,discover,trending,search,tools',
            )
            self.assertEqual(
                store['movie.mainmenu.order'],
                'airing_next_season_movie,browse_year_season_movie,trending_movie',
            )
            self.assertEqual(
                store['movie.mainmenu.config'],
                'airing_next_season_movie,browse_year_season_movie,trending_movie',
            )

            # Simulate user hiding discover (stays in .order, removed from .config) -> migration MUST NOT re-enable it
            store['menu.mainmenu.config'] = 'airing_next_season,browse_year_season,trending,search,tools'
            SyncDatabase._migrate_discover_and_year_season_menu()
            self.assertNotIn('discover', store['menu.mainmenu.config'].split(','))


class TestDiscoverCatalogHelpers(unittest.TestCase):
    def test_score_scaling_and_sort_format_helpers(self):
        self.assertEqual(discover_catalog.scale_tenrai_episode_score(4.28), 8.56)
        self.assertEqual(discover_catalog.scale_tenrai_episode_score(4.9), 9.8)
        self.assertEqual(discover_catalog.scale_tenrai_episode_score(8.4), 8.4)
        self.assertEqual(discover_catalog.scale_tenrai_episode_score(12.0), 10.0)
        self.assertIsNone(discover_catalog.scale_tenrai_episode_score(0))
        self.assertIsNone(discover_catalog.scale_tenrai_episode_score(None))
        self.assertIsNone(discover_catalog.scale_tenrai_episode_score('bad'))

        self.assertEqual(discover_catalog.resolve_api_format('tv_show', is_anilist=False), 'tv')
        self.assertEqual(discover_catalog.resolve_api_format('tv_show', is_anilist=True), 'TV')
        self.assertEqual(discover_catalog.resolve_api_format('movie', is_anilist=True), 'MOVIE')
        self.assertIsNone(discover_catalog.resolve_api_format('', is_anilist=False))

        for sk in ('popular', 'score', 'trending', 'favourites'):
            self.assertEqual(len(discover_catalog.normalize_mal_sort(sk)), 2)
            self.assertTrue(discover_catalog.normalize_anilist_sort(sk))

    def test_group_years_into_decades(self):
        years = [{'year': y, 'seasons': ['winter']} for y in [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2015, 1998, 1979, 1965]]
        recent, decades = discover_catalog.group_years_into_decades(years)
        self.assertEqual([r['year'] for r in recent], [2026, 2025, 2024, 2023, 2022, 2021])
        dec_slugs = [d[0] for d in decades]
        self.assertEqual(dec_slugs, ['2020s', '2010s', '1990s', 'classic'])
        classic_entries = dict((d[0], d[2]) for d in decades)['classic']
        self.assertEqual([e['year'] for e in classic_entries], [1979, 1965])

    def test_build_top_and_recently_aired_episode_items(self):
        top_payload = {
            'data': [{
                'mal_id': 135,
                'title': 'This Day x And x This Moment',
                'score': 4.9,
                'votes': 4348,
                'duration': 1409,
                'aired': '2014-06-25T00:00:00+00:00',
                'synopsis': 'Legendary finale.',
                'images': {'jpg': {'image_url': 'https://img.example/ep135.jpg'}},
                'entry': {
                    'mal_id': 11061,
                    'title': 'Hunter x Hunter (2011)',
                    'images': {'jpg': {'large_image_url': 'https://img.example/hxh.jpg'}},
                },
            }]
        }
        top_items = discover_catalog.build_top_episode_items(top_payload, 1)
        self.assertEqual(len(top_items), 1)
        self.assertEqual(top_items[0]['url'], 'play/11061/135')
        self.assertEqual(top_items[0]['info']['rating'], {'score': 9.8, 'votes': 4348})
        self.assertEqual(top_items[0]['info']['duration'], 1409)

        schedules = [
            {
                'episode': 5,
                'airingAt': 1700000000,
                'media': {
                    'id': 100, 'idMal': 52991, 'isAdult': False, 'duration': 24, 'averageScore': 91,
                    'title': {'romaji': 'Sousou no Frieren', 'english': 'Frieren'},
                    'coverImage': {'extraLarge': 'https://img.example/c.jpg'},
                    'bannerImage': 'https://img.example/b.jpg',
                },
            },
            {
                'episode': 5, 'airingAt': 1700000000,  # duplicate dedup check
                'media': {'id': 100, 'idMal': 52991, 'isAdult': False, 'title': {'romaji': 'Sousou no Frieren'}},
            },
            {
                'episode': 1, 'airingAt': 1700000000,  # adult filtered check
                'media': {'id': 101, 'idMal': 99999, 'isAdult': True, 'title': {'romaji': 'Adult Show'}},
            },
        ]
        recent_items = discover_catalog.build_recently_aired_items(schedules, include_adult=False)
        self.assertEqual(len(recent_items), 1)
        self.assertEqual(recent_items[0]['url'], 'play/52991/5')
        self.assertEqual(recent_items[0]['info']['duration'], 1440)
        self.assertEqual(recent_items[0]['info']['rating'], {'score': 9.1})


class TestBrowserDiscoverBackends(unittest.TestCase):
    def test_mal_browser_all_discover_methods(self):
        mb = MalBrowser()
        sample_resp = {'data': [_sample_mal_anime()], 'pagination': {'has_next_page': True}}

        with patch('resources.lib.ui.database.get', side_effect=lambda fn, dur, *a, **kw: fn(*a, **kw)):
            # 1. Seasons catalog
            with patch.object(mb, 'get_base_res', return_value={'data': [{'year': 2025, 'seasons': ['winter', 'spring']}, {'year': 2024, 'seasons': ['fall']}]}):
                cat = mb.get_seasons_catalog()
                self.assertEqual([c['year'] for c in cat], [2025, 2024])

            # 2. Year/season + collections + demographic + theme + source + studio + schedule
            with patch.object(mb, 'get_base_res', return_value=sample_resp), \
                 patch.object(mb, 'process_mal_view', return_value=[{'name': 'Frieren', 'url': 'animes/52991/'}]) as mock_proc:
                self.assertTrue(mb.get_year_season_browse(2024, 'FALL', page=1, format='tv', sort='score'))
                self.assertTrue(mb.get_year_season_browse(2024, 'ALL', page=1))
                for slug in ('airing_top', 'upcoming', 'growing', 'rising', 'completed_classics', 'hidden_gems', 'short_binge', 'award_winning', 'english_dub'):
                    self.assertTrue(mb.get_discover_collection(slug, page=1))
                self.assertEqual(mb.get_discover_collection('unknown_slug'), [])
                self.assertTrue(mb.get_discover_by_demographic('seinen', page=1, sort='score'))
                self.assertEqual(mb.get_discover_by_demographic('bad'), [])
                self.assertTrue(mb.get_discover_by_theme('isekai', page=1))
                self.assertTrue(mb.get_discover_by_theme('62', page=1))
                self.assertEqual(mb.get_discover_by_theme('invalid_non_digit'), [])
                self.assertTrue(mb.get_discover_by_source('original', page=1))
                self.assertEqual(mb.get_discover_by_source('bad'), [])
                self.assertTrue(mb.get_by_studio('569', page=1))
                self.assertTrue(mb.get_weekly_schedule('monday', page=1))
                self.assertGreater(mock_proc.call_count, 10)

            # 3. All themes & Studios list
            with patch.object(mb, 'get_base_res', return_value={'data': [{'mal_id': 62, 'name': 'Isekai', 'count': 523}]}):
                themes = mb.get_all_themes()
                self.assertEqual(themes[0]['key'], '62')

            with patch.object(mb, 'get_base_res', return_value={
                'data': [{'mal_id': 569, 'titles': [{'type': 'Default', 'title': 'MAPPA'}], 'favorites': 40200, 'count': 127}],
                'pagination': {'has_next_page': True},
            }):
                studios, has_next = mb.get_studios_list(page=1, query='MAPPA')
                self.assertEqual(studios[0]['name'], 'MAPPA')
                self.assertTrue(has_next)

            # 4. Community recommendations & Random anime (with SFW skip!)
            rec_payload = {
                'data': [{'content': 'Great pair!', 'entry': [
                    {'mal_id': 52991, 'title': 'Frieren', 'images': {'webp': {'large_image_url': 'u'}}},
                    {'mal_id': 52991, 'title': 'Frieren', 'images': {'webp': {'large_image_url': 'u'}}},
                ]}],
                'pagination': {'has_next_page': False},
            }
            with patch.object(mb, 'get_base_res', return_value=rec_payload), \
                 patch.object(mb, 'process_mal_view', side_effect=lambda payload, *_a, **_kw: payload['data']):
                recs = mb.get_community_recommendations(page=1)
                self.assertEqual(len(recs), 1)

            adult_res = {'data': _sample_mal_anime(mal_id=999, rating='Rx - Hentai')}
            sfw_res = {'data': _sample_mal_anime(mal_id=52991, rating='PG-13')}
            with patch.object(mb, 'get_base_res', side_effect=[adult_res, sfw_res]), \
                 patch.object(mb, 'process_res'), \
                 patch('resources.lib.ui.control.getBool', return_value=False):
                pick = mb.get_random_anime()
                self.assertEqual(pick['mal_id'], 52991)

            # 5. Universal BrowserBase helpers: top episodes, recently aired, themes
            top_ep_resp = {'data': [{'mal_id': 1, 'title': 'Ep 1', 'score': 4.5, 'duration': 1500, 'entry': {'mal_id': 52991, 'title': 'Frieren'}}], 'pagination': {'has_next_page': False}}
            with patch.object(BrowserBase, '_fetch_tenrai_json', return_value=top_ep_resp):
                self.assertEqual(len(mb.get_top_episodes(1)), 1)
            with patch.object(BrowserBase, '_fetch_anilist_recently_aired_res', return_value={'pageInfo': {'hasNextPage': False}, 'airingSchedules': [{'episode': 2, 'airingAt': 1700000000, 'media': {'id': 1, 'idMal': 52991, 'title': {'romaji': 'Frieren'}}}]}):
                self.assertEqual(len(mb.get_recently_aired_episodes(1)), 1)
            with patch.object(BrowserBase, '_fetch_tenrai_json', return_value={'data': {'openings': ['1: "Yuusha" by YOASOBI'], 'endings': ['1: "Anytime Anywhere" by milet']}}):
                th = mb.get_anime_themes(52991)
                self.assertEqual(len(th['openings']), 1)
                self.assertEqual(len(th['endings']), 1)

    def test_anilist_browser_all_discover_methods(self):
        ab = AniListBrowser()
        page_res = {'pageInfo': {'hasNextPage': True}, 'ANIME': [_sample_al_anime()]}

        with patch('resources.lib.ui.database.get', side_effect=lambda fn, dur, *a, **kw: fn(*a, **kw)):
            cat = ab.get_seasons_catalog()
            self.assertGreater(len(cat), 50)

            with patch.object(ab, 'get_discover_res', return_value=page_res), \
                 patch.object(ab, 'process_anilist_view', return_value=[{'name': 'Frieren', 'url': 'animes/52991/'}]):
                self.assertTrue(ab.get_year_season_browse(2024, 'FALL', page=1, format='TV', sort='score'))
                self.assertTrue(ab.get_year_season_browse(2024, 'ALL', page=1))
                for slug in ('airing_top', 'upcoming', 'growing', 'rising', 'completed_classics', 'hidden_gems', 'short_binge'):
                    self.assertTrue(ab.get_discover_collection(slug, page=1))
                self.assertTrue(ab.get_discover_by_demographic('shounen', page=1))
                self.assertTrue(ab.get_discover_by_theme('isekai', page=1))
                self.assertTrue(ab.get_discover_by_source('light_novel', page=1))
                self.assertTrue(ab.get_discover_by_origin('CN', page=1))
                self.assertEqual(ab.get_discover_by_origin('XX'), [])

            # Studios & By Studio
            mock_studios_resp = MagicMock(text='ok', json=lambda: {
                'data': {'Page': {'pageInfo': {'hasNextPage': False}, 'studios': [
                    {'id': 569, 'name': 'MAPPA', 'isAnimationStudio': True, 'favourites': 18000},
                    {'id': 999, 'name': 'Producer Co', 'isAnimationStudio': False, 'favourites': 500},
                ]}}
            })
            with patch('resources.lib.ui.client.post', return_value=mock_studios_resp):
                studios, has_next = ab.get_studios_list(page=1)
                self.assertEqual(len(studios), 1)
                self.assertEqual(studios[0]['name'], 'MAPPA')
                self.assertFalse(has_next)

            mock_studio_media = MagicMock(text='ok', json=lambda: {
                'data': {'Studio': {'name': 'MAPPA', 'media': {'pageInfo': {'hasNextPage': False}, 'ANIME': [_sample_al_anime()]}}}
            })
            with patch('resources.lib.ui.client.post', return_value=mock_studio_media), \
                 patch.object(ab, 'process_anilist_view', return_value=[{'name': 'Frieren'}]):
                self.assertEqual(len(ab.get_by_studio('569', page=1)), 1)

            # Community recs & Random anime
            mock_recs_resp = MagicMock(text='ok', json=lambda: {
                'data': {'Page': {'pageInfo': {'hasNextPage': False}, 'recommendations': [{'rating': 50, 'mediaRecommendation': _sample_al_anime()}]}}
            })
            with patch('resources.lib.ui.client.post', return_value=mock_recs_resp), \
                 patch.object(ab, 'process_anilist_view', return_value=[{'name': 'Frieren'}]):
                self.assertEqual(len(ab.get_community_recommendations(1)), 1)

            with patch.object(ab, 'get_discover_res', return_value=page_res), \
                 patch.object(ab, 'process_res'):
                pick = ab.get_random_anime()
                self.assertEqual(pick['mal_id'], 52991)


class TestDiscoverRoutes(unittest.TestCase):
    def test_discover_hub_and_subgroups_structure(self):
        drawn = []
        with patch('resources.lib.ui.control.draw_items', side_effect=lambda items, *_a, **_kw: drawn.append(items)):
            discover_routes.DISCOVER_HUB('', {})
            discover_routes.DISCOVER_PULSE('', {})
            discover_routes.DISCOVER_CURATED('', {})
            discover_routes.DISCOVER_FACETS('', {})

        self.assertEqual([i['url'] for i in drawn[0]], ['discover_pulse', 'discover_curated', 'discover_facets'])
        self.assertEqual(len(drawn[1]), 6)
        self.assertEqual(len(drawn[2]), 8)
        self.assertEqual(len(drawn[3]), 5)

    def test_studios_route_attaches_bundled_studio_logos(self):
        drawn = []
        fake_browser = MagicMock()
        fake_browser.get_studios_list.return_value = (
            [{'id': '569', 'name': 'A-1 Pictures', 'favorites': 22716, 'count': 275}],
            False,
        )
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.control.draw_items', side_effect=lambda items, *_a, **_kw: drawn.append(items)):
            discover_routes.DISCOVER_STUDIOS('', {})

        self.assertEqual(len(drawn[0]), 3)  # [Sort: ...] + [Search Studio] + A-1 Pictures
        self.assertEqual(drawn[0][0]['url'], 'discover_facet_sort/studios')
        self.assertEqual(drawn[0][1]['url'], 'discover_studio_search')
        self.assertEqual(drawn[0][2]['url'], 'discover_studio/569')
        img_field = drawn[0][2]['image']
        thumb_path = img_field.get('thumb', '') if isinstance(img_field, dict) else str(img_field)
        self.assertTrue(thumb_path.endswith('A-1 Pictures.png'), f"Expected A-1 Pictures.png, got {thumb_path!r}")

    def test_browse_year_live_primary_and_category_format_prefilter(self):
        drawn = []
        fake_browser = MagicMock()
        fake_browser.get_seasons_catalog.return_value = [
            {'year': 2025, 'seasons': ['winter', 'spring', 'summer', 'fall']},
            {'year': 2024, 'seasons': ['winter', 'spring', 'summer', 'fall']},
            {'year': 2015, 'seasons': ['winter', 'spring']},
            {'year': 1978, 'seasons': ['fall']},
        ]
        fake_browser.get_year_season_browse.return_value = [{'name': 'Dandadan', 'url': 'animes/57334/'}]
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.database.get_mapping_years', return_value=[]), \
             patch('resources.lib.ui.control.draw_items', side_effect=lambda items, *_a, **_kw: drawn.append(items)), \
             patch.object(Main, 'plugin_url', 'browse_year_season_movie'):
            discover_routes.BROWSE_YEAR_MENU('', {})
            discover_routes.BROWSE_DECADE('2010s', {'format': 'movie'})
            discover_routes.BROWSE_YEAR_SEASON('2024/FALL', {'sort': 'score', 'format': 'movie'})

        self.assertTrue(any('browse_year/2025?format=movie' in i['url'] for i in drawn[0]))
        self.assertTrue(any('browse_decade/2010s?format=movie' in i['url'] for i in drawn[0]))
        self.assertTrue(any('browse_year/2015?format=movie' in i['url'] for i in drawn[1]))
        fake_browser.get_year_season_browse.assert_called_once()
        # Anime list displays ONLY anime items (no synthetic Sort/Filter controls polluting AutoWidget groups)
        self.assertEqual(len(drawn[2]), 1)
        self.assertEqual(drawn[2][0]['url'], 'animes/57334/')

    def test_anime_themes_route_displays_op_and_ed_dialog(self):
        fake_browser = MagicMock()
        fake_browser.get_anime_themes.return_value = {
            'openings': ['1: "Yuusha" by YOASOBI (eps 1-16)'],
            'endings': ['1: "Anytime Anywhere" by milet (eps 1-28)'],
        }
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.database.get_show', return_value={'kodi_meta': database.dumps({'title_userPreferred': 'Frieren'})}), \
             patch('resources.lib.ui.control.textviewer_dialog') as mock_tv:
            discover_routes.ANIME_THEMES('52991', {})

        mock_tv.assert_called_once()
        title_arg, body_arg = mock_tv.call_args[0]
        self.assertIn('Frieren', title_arg)
        self.assertIn('YOASOBI', body_arg)
        self.assertIn('Anytime Anywhere', body_arg)

    def test_schedule_random_facet_leaf_and_sort_routes(self):
        drawn = []
        fake_browser = MagicMock()
        fake_browser.get_random_anime.return_value = {'mal_id': 52991, 'title': 'Frieren', 'episodes': 28, 'type': 'TV'}
        fake_browser.get_discover_collection.return_value = [{'name': 'Frieren', 'url': 'animes/52991/'}]
        fake_browser.get_recently_aired_episodes.return_value = [{'name': 'Ep 1', 'url': 'play/52991/1'}]
        fake_browser.get_top_episodes.return_value = [{'name': 'Ep 135', 'url': 'play/11061/135'}]
        fake_browser.get_weekly_schedule.return_value = [{'name': 'Monday Show', 'url': 'animes/1/'}]
        fake_browser.get_community_recommendations.return_value = [{'name': 'Rec Show', 'url': 'animes/2/'}]
        fake_browser.get_by_studio.return_value = [{'name': 'MAPPA Show', 'url': 'animes/3/'}]
        fake_browser.get_discover_by_demographic.return_value = [{'name': 'Seinen Show', 'url': 'animes/4/'}]
        fake_browser.get_all_themes.return_value = [{'key': '62', 'name': 'Isekai', 'count': 523}]
        fake_browser.get_discover_by_theme.return_value = [{'name': 'Isekai Show', 'url': 'animes/5/'}]
        fake_browser.get_discover_by_source.return_value = [{'name': 'Original Show', 'url': 'animes/6/'}]
        fake_browser.get_discover_by_origin.return_value = [{'name': 'Donghua Show', 'url': 'animes/7/'}]

        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.control.draw_items', side_effect=lambda items, *_a, **_kw: drawn.append(items)):
            discover_routes.DISCOVER_SCHEDULE_MENU('', {})
            discover_routes.DISCOVER_SCHEDULE_DAY('monday', {})
            discover_routes.DISCOVER_COLLECTION('hidden_gems', {})
            discover_routes.DISCOVER_RECENT_EPISODES('', {})
            discover_routes.DISCOVER_TOP_EPISODES('', {})
            discover_routes.DISCOVER_COMMUNITY_RECS('', {})
            discover_routes.DISCOVER_BY_STUDIO('569', {})
            discover_routes.DISCOVER_DEMOGRAPHICS('', {})
            discover_routes.DISCOVER_BY_DEMOGRAPHIC('seinen', {})
            discover_routes.DISCOVER_THEMES('', {})
            discover_routes.DISCOVER_THEMES_ALL('', {})
            discover_routes.DISCOVER_BY_THEME('isekai', {})
            discover_routes.DISCOVER_SOURCES('', {})
            discover_routes.DISCOVER_BY_SOURCE('original', {})
            discover_routes.DISCOVER_ORIGINS('', {})
            discover_routes.DISCOVER_BY_ORIGIN('CN', {})

        self.assertEqual(len(drawn[0]), 7)
        self.assertIn('(Today)', drawn[0][0]['name'])
        self.assertEqual(len(drawn), 16)
        # All 5 facet anime lists (Studio, Demographic, Theme, Source, Origin) must emit ONLY anime (no synthetic Sort pills)
        for idx in (6, 8, 11, 13, 15):
            self.assertEqual(len(drawn[idx]), 1)
            self.assertFalse(any('discover_facet_sort' in i['url'] for i in drawn[idx]))

        # Parent facet menus expose [Sort: ...] at index 0 and propagate ?sort= into child folder URLs
        self.assertEqual(drawn[7][0]['url'], 'discover_facet_sort/demographics')
        self.assertEqual(drawn[9][0]['url'], 'discover_facet_sort/themes')
        self.assertEqual(drawn[10][0]['url'], 'discover_facet_sort/themes_all')
        self.assertEqual(drawn[12][0]['url'], 'discover_facet_sort/sources')
        self.assertEqual(drawn[14][0]['url'], 'discover_facet_sort/origins')

        # Verify non-default sort propagates from parent facet menu into child folder URLs
        drawn_pop = []
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.control.draw_items', side_effect=lambda items, *_a, **_kw: drawn_pop.append(items)):
            discover_routes.DISCOVER_DEMOGRAPHICS('', {'sort': 'popular'})
            discover_routes.DISCOVER_THEMES('', {'sort': 'trending'})
        self.assertIn('[Sort: Most Popular]', drawn_pop[0][0]['name'])
        self.assertTrue(drawn_pop[0][1]['url'].endswith('?sort=popular'))
        self.assertIn('[Sort: Trending]', drawn_pop[1][0]['name'])
        self.assertEqual(drawn_pop[1][1]['url'], 'discover_themes_all?sort=trending')
        self.assertTrue(drawn_pop[1][2]['url'].endswith('?sort=trending'))

        exec_cmds = []
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.ui.control.notify'), \
             patch('resources.lib.ui.control.execute', side_effect=lambda c: exec_cmds.append(c)):
            discover_routes.DISCOVER_RANDOM('', {})
        self.assertTrue(any('animes/52991/' in c for c in exec_cmds))

        sort_cmds = []
        with patch('resources.lib.ui.control.select_dialog', return_value=0), \
             patch('resources.lib.ui.control.keyboard', return_value='MAPPA'), \
             patch('resources.lib.ui.control.execute', side_effect=lambda c: sort_cmds.append(c)):
            discover_routes.DISCOVER_FACET_SORT('studios', {'q': 'MAPPA'})
            discover_routes.DISCOVER_FACET_SORT('demographics', {})
            discover_routes.DISCOVER_FACET_SORT('studio/569', {})
            discover_routes.DISCOVER_STUDIO_SEARCH('', {'sort': 'popular'})
            discover_routes.BROWSE_YEAR_SORT('2024/FALL', {'format': 'tv'})
        self.assertTrue(any('discover_studios?q=MAPPA&sort=popular' in c for c in sort_cmds))
        self.assertTrue(any('discover_demographics?sort=popular' in c for c in sort_cmds))
        self.assertTrue(any('discover_studio/569?sort=popular' in c for c in sort_cmds))
        self.assertTrue(any('discover_studios?q=MAPPA&sort=popular' in c for c in sort_cmds))
        self.assertTrue(any('browse_year/2024/FALL?format=tv' in c for c in sort_cmds))


class TestMetaEpisodeApiUpgrades(unittest.TestCase):
    def _mock_show(self):
        return {
            'kodi_meta': database.dumps({
                'status': 'FINISHED',
                'genre': ['Fantasy'],
                'country': ['JP'],
                'cast': [],
                'studio': ['Madhouse'],
                'mpaa': 'PG-13',
            })
        }

    def test_jikan_scales_score_unlocks_synopsis_duration_and_native_filler_recap(self):
        res_recap = {
            'mal_id': 26,
            'title': 'Special Report',
            'aired': '2003-04-02T00:00:00+00:00',
            'score': 4.28,
            'votes': 950,
            'duration': 1559,
            'filler': False,
            'recap': True,
            'synopsis': 'A recap of the Forest of Death.',
            'images': {'jpg': {'image_url': 'https://img.example/cr_thumb.jpg'}},
        }
        captured = {}

        def _fake_update(mal_id, update_time, res, url, image, info, season, episode, episodes, title, fanart, poster, clearart, clearlogo, dub_data, filler, anidb_ep_id=None):
            captured['info'] = info
            captured['image'] = image
            captured['filler'] = filler
            return {'info': info}

        with patch('resources.lib.ui.database.get_show', return_value=self._mock_show()), \
             patch('resources.lib.ui.database.get_unique_ids', return_value={}), \
             patch('resources.lib.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.update_database', side_effect=_fake_update):
            JikanAPI.parse_episode_view(res_recap, 20, 1, 'p.jpg', 'f.jpg', '', '', 0, '2026-12-13', 'Naruto', None, {})

        self.assertEqual(captured['info']['plot'], 'A recap of the Forest of Death.')
        self.assertEqual(captured['info']['rating'], {'score': 8.56, 'votes': 950})
        self.assertEqual(captured['info']['duration'], 1559)
        self.assertEqual(captured['image'], 'https://img.example/cr_thumb.jpg')
        self.assertEqual(captured['filler'], 'Recap')

    def test_anizip_kitsu_anidb_populate_duration_in_seconds(self):
        captured_list = []

        def _fake_update(mal_id, update_time, res, url, image, info, season, episode, episodes, title, fanart, poster, clearart, clearlogo, dub_data, filler, anidb_ep_id=None):
            captured_list.append(info)
            return {'info': info}

        with patch('resources.lib.ui.database.get_show', return_value=self._mock_show()), \
             patch('resources.lib.ui.database.get_unique_ids', return_value={}), \
             patch('resources.lib.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.update_database', side_effect=_fake_update):
            ANIZIPAPI.parse_episode_view(
                {'episode': 1, 'title': {'en': 'Ep 1'}, 'runtime': 26, 'rating': '8.13', 'airDateUtc': '2023-09-29T14:00:00Z'},
                52991, 1, 'p', 'f', '', '', 0, '2026-12-13', 'Frieren', None, {},
            )
            KitsuAPI.parse_episode_view(
                {'attributes': {'number': 1, 'canonicalTitle': 'Ep 1', 'length': 24, 'airdate': '2023-09-29', 'synopsis': 'Hi'}},
                52991, 1, 'p', 'f', '', '', 0, '2026-12-13', 'Frieren', None, {},
            )
            ANIDBAPI.parse_episode_view(
                {'episode': 1, 'title': 'Ep 1', 'length': '25', 'airdate': '2023-09-29', 'rating': '8.5', 'votes': '100'},
                52991, 1, 'p', 'f', '', '', 0, '2026-12-13', 'Frieren', None, {},
            )

        self.assertEqual(captured_list[0]['duration'], 1560)
        self.assertEqual(captured_list[0]['aired'], '2023-09-29')
        self.assertEqual(captured_list[1]['duration'], 1440)
        self.assertEqual(captured_list[2]['duration'], 1500)

    def test_kanso_hybrid_scales_tenrai_score_uses_hd_thumb_duration_filler_and_anizip_fallback(self):
        kapi = KansoAPI()
        meta_cache = {
            'anidb': [],
            'simkl': [],
            'jikan': [{
                'mal_id': 1,
                'title': 'The Journey',
                'score': 4.5,
                'votes': 320,
                'duration': 1559,
                'filler': True,
                'recap': False,
                'aired': '2023-09-29T00:00:00+00:00',
                'synopsis': 'Tenrai synopsis.',
                'images': {'jpg': {'image_url': 'https://img.example/tenrai_hd.jpg'}},
            }],
            'anizip': [{'episode': 1, 'runtime': 26}],
            'kitsu': [],
        }
        captured = {}

        def _fake_update(mal_id, update_time, res, url, image, info, season, episode, episodes, title, fanart, poster, clearart, clearlogo, dub_data, filler, anidb_ep_id=None):
            captured['info'] = info
            captured['image'] = image
            captured['filler'] = filler
            return {'info': info}

        with patch('resources.lib.ui.database.get_show', return_value=self._mock_show()), \
             patch('resources.lib.ui.database.get_unique_ids', return_value={}), \
             patch('resources.lib.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.update_database', side_effect=_fake_update):
            kapi.parse_episode_view(
                {'episode': 1}, 52991, 1, 'poster.jpg', 'fan.jpg', '', '', 0, '2026-12-13', 'Frieren', None, {}, meta_cache=meta_cache
            )

        self.assertEqual(captured['image'], 'https://img.example/tenrai_hd.jpg')
        self.assertEqual(captured['info']['rating'], {'score': 9.0, 'votes': 320})
        self.assertEqual(captured['info']['duration'], 1559)
        self.assertEqual(captured['filler'], 'Filler')

    def test_kanso_hybrid_delegates_anidb_to_ban_cooldown_guard(self):
        kapi = KansoAPI()
        xml_body = '<anime><episodes><episode id="10"><epno>1</epno><length>24</length><title xml:lang="en">Pilot</title></episode></episodes></anime>'
        fake_resp = MagicMock(text=xml_body)
        with patch.object(kapi, 'get_anidb_id', return_value='1234'), \
             patch('resources.lib.indexers.anidb.ANIDBAPI.get_anime', return_value=fake_resp) as mock_get:
            eps = kapi.get_anidb_episode_meta(52991)
        mock_get.assert_called_once_with('1234', max_wait=8)
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]['length'], '24')

    def test_parse_view_attaches_op_ed_themes_context_menu(self):
        base = {
            'name': 'Frieren',
            'url': 'animes/52991/',
            'image': 'poster.jpg',
            'info': {'title': 'Frieren', 'UniqueIDs': {'mal_id': '52991'}},
        }
        item = utils.parse_view(base, True, False, dub=False)
        self.assertTrue(any('anime_themes/52991' in cmd for _lbl, cmd in item['cm']))

    def test_check_database_version_runs_menu_migrations_even_when_schema_unchanged(self):
        """Hot-updates without a DB schema bump must still run idempotent menu migrations."""
        sd = object.__new__(SyncDatabase)
        sd.last_meta_update = '1.0.0'
        sd.activites = {'kanso_version': '1.0.0'}
        with patch.object(SyncDatabase, '_migrate_legacy_watchlist_menu') as mock_wl, \
             patch.object(SyncDatabase, '_migrate_discover_and_year_season_menu') as mock_disc:
            sd.check_database_version()
        mock_wl.assert_called_once()
        mock_disc.assert_called_once()

    def test_yesno_dialog_coerces_none_labels_to_empty_strings(self):
        """Kodi 22 Piers warns if None is passed to xbmcgui.Dialog().yesno()."""
        from resources.lib.ui import kodi_dialogs
        mock_dlg = MagicMock()
        mock_dlg.yesno.return_value = True
        with patch('resources.lib.ui.kodi_dialogs.xbmcgui.Dialog', return_value=mock_dlg):
            res = kodi_dialogs.yesno_dialog('Heading', 'Message')
            self.assertTrue(res)
            mock_dlg.yesno.assert_called_with('Heading', 'Message', '', '')
            kodi_dialogs.yesno_dialog('Heading', 'Message', None, None)
            mock_dlg.yesno.assert_called_with('Heading', 'Message', '', '')

    def test_resolve_years_catalog_caches_offline_counts_by_db_signature(self):
        """Repeat browse_decade calls reuse mtime-keyed cache instead of re-scanning mappings.db."""
        fake_browser = MagicMock()
        fake_browser.get_seasons_catalog.return_value = [{'year': 2025, 'seasons': ['winter']}]
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch('resources.lib.routes.discover.os.path.exists', return_value=True), \
             patch('resources.lib.routes.discover.os.stat', return_value=MagicMock(st_mtime_ns=123456789, st_size=4096)), \
             patch('resources.lib.ui.database.get', return_value={2025: 120, 1979: 15}) as mock_cache_get:
            res = discover_routes._resolve_years_catalog()
        mock_cache_get.assert_called_once()
        by_yr = {r['year']: r['count'] for r in res}
        self.assertEqual(by_yr[2025], 120)
        self.assertEqual(by_yr[1979], 15)


if __name__ == '__main__':
    unittest.main()
