"""Wave 4 coverage tests: Main, Browsers, AnimeSchedule, WatchlistIntegration."""

import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from resources.lib import (
    AniListBrowser as anilist_mod,
    AnimeSchedule as schedule_mod,
    Main as main_mod,
    MalBrowser as mal_mod,
    MetaBrowser as meta_mod,
    OtakuBrowser as otaku_mod,
    WatchlistIntegration as wi_mod,
)
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui import control
from tests.kodi_profile import KodiProfile


def _json_resp(payload):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = payload
    return r


class TestWave4MainAndWatchlistIntegration(unittest.TestCase):
    def test_main_helpers_and_all_browser_routes(self):
        with patch.object(main_mod, 'plugin_url', 'trending_movie'):
            self.assertIn(main_mod._resolve_browser_format('trending'), ('movie', 'MOVIE'))
        self.assertIsNone(main_mod._resolve_browser_format('trending'))
        self.assertIn('airing/*', main_mod._wildcard_browser_paths('airing'))
        self.assertIn('airing_movie', main_mod._suffix_route_mapping('airing'))
        self.assertTrue(main_mod._category_format_menu('_movie'))
        self.assertTrue(main_mod._stem_menu(main_mod._TRENDING_STEMS, '', 'trending.png'))
        self.assertTrue(main_mod._genre_menu('genres', ''))

        fake_browser = MagicMock()
        for name in (
            'get_airing_last_season', 'get_airing_this_season', 'get_airing_next_season',
            'get_trending_last_year', 'get_trending_this_year', 'get_trending_last_season',
            'get_trending_this_season', 'get_all_time_trending',
            'get_popular_last_year', 'get_popular_this_year', 'get_popular_last_season',
            'get_popular_this_season', 'get_all_time_popular',
            'get_voted_last_year', 'get_voted_this_year', 'get_voted_last_season',
            'get_voted_this_season', 'get_all_time_voted',
            'get_favourites_last_year', 'get_favourites_this_year', 'get_favourites_last_season',
            'get_favourites_this_season', 'get_all_time_favourites',
            'get_top_100', 'get_genres',
            'get_genre_action', 'get_genre_adventure', 'get_genre_comedy', 'get_genre_drama',
            'get_genre_ecchi', 'get_genre_fantasy', 'get_genre_hentai', 'get_genre_horror',
            'get_genre_shoujo', 'get_genre_mecha', 'get_genre_music', 'get_genre_mystery',
            'get_genre_psychological', 'get_genre_romance', 'get_genre_sci_fi',
            'get_genre_slice_of_life', 'get_genre_sports', 'get_genre_supernatural',
            'get_genre_thriller',
        ):
            getattr(fake_browser, name).return_value = [{'name': 'Show', 'url': 'u'}]

        route_fns = [
            main_mod.AIRING_LAST_SEASON, main_mod.AIRING_THIS_SEASON, main_mod.AIRING_NEXT_SEASON,
            main_mod.TRENDING_LAST_YEAR, main_mod.TRENDING_THIS_YEAR, main_mod.TRENDING_LAST_SEASON,
            main_mod.TRENDING_THIS_SEASON, main_mod.ALL_TIME_TRENDING,
            main_mod.POPULAR_LAST_YEAR, main_mod.POPULAR_THIS_YEAR, main_mod.POPULAR_LAST_SEASON,
            main_mod.POPULAR_THIS_SEASON, main_mod.ALL_TIME_POPULAR,
            main_mod.VOTED_LAST_YEAR, main_mod.VOTED_THIS_YEAR, main_mod.VOTED_LAST_SEASON,
            main_mod.VOTED_THIS_SEASON, main_mod.ALL_TIME_VOTED,
            main_mod.FAVOURITES_LAST_YEAR, main_mod.FAVOURITES_THIS_YEAR, main_mod.FAVOURITES_LAST_SEASON,
            main_mod.FAVOURITES_THIS_SEASON, main_mod.ALL_TIME_FAVOURITES,
            main_mod.TOP_100, main_mod.GENRES,
            main_mod.GENRE_ACTION, main_mod.GENRE_ADVENTURE, main_mod.GENRE_COMEDY, main_mod.GENRE_DRAMA,
            main_mod.GENRE_ECCHI, main_mod.GENRE_FANTASY, main_mod.GENRE_HENTAI, main_mod.GENRE_HORROR,
            main_mod.GENRE_SHOUJO, main_mod.GENRE_MECHA, main_mod.GENRE_MUSIC, main_mod.GENRE_MYSTERY,
            main_mod.GENRE_PSYCHOLOGICAL, main_mod.GENRE_ROMANCE, main_mod.GENRE_SCI_FI,
            main_mod.GENRE_SLICE_OF_LIFE, main_mod.GENRE_SPORTS, main_mod.GENRE_SUPERNATURAL,
            main_mod.GENRE_THRILLER,
        ]
        with patch.object(main_mod, 'BROWSER', fake_browser), \
             patch('resources.lib.Main.database.enqueue_multipage_job'), \
             patch('resources.lib.Main.control.draw_items') as mock_draw, \
             patch('resources.lib.Main.control.schedule_next_page_prefetch'), \
             patch('resources.lib.Main.MetaBrowser.get_anime_init', return_value=([{'name': 'Ep 1'}], 'episodes')):
            for fn in route_fns:
                fn('movie', {'page': '1'})
            main_mod.ANIMES_PAGE('5114/', {})
            # Exercise registered submenu handler (sub_handler)
            _, sub_fname, _, _ = main_mod._FILTERED_SUBMENU_ROUTES[0]
            with patch('resources.lib.Main._draw_filtered_submenu') as mock_sub:
                getattr(main_mod, sub_fname)('', {})
                mock_sub.assert_called_once()
        self.assertEqual(mock_draw.call_count, len(route_fns) + 1)

    def test_watchlist_integration_routes_and_helpers(self):
        with patch('resources.lib.WatchlistIntegration.WatchlistFlavor.watchlist_request', return_value=[]), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.get_next_up', return_value=[]), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.watchlist_status_request', return_value=[]), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.watchlist_set_all_status', return_value=True), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.watchlist_set_all_score', return_value=True), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.watchlist_delete_all_anime', return_value=True), \
             patch('resources.lib.WatchlistIntegration.control.draw_items') as mock_draw:
            wi_mod.WATCHLIST('anilist', {})
            wi_mod.NEXT_UP_PAGES('2', {'page': '2'})
            wi_mod.WATCHLIST_STATUS_TYPE_PAGES('anilist/CURRENT/2', {'page': '2'})
            self.assertTrue(wi_mod.set_watchlist_status(1, 'CURRENT'))
            self.assertTrue(wi_mod.set_watchlist_score(1, 9))
            self.assertTrue(wi_mod.delete_watchlist_anime(1))
        self.assertEqual(mock_draw.call_count, 3)


class TestWave4BrowsersAndBase(unittest.TestCase):
    def test_browser_base_helpers_and_meta_otaku_browser(self):
        bb = BrowserBase()
        bb._BASE_URL = 'https://example.com'
        self.assertEqual(bb._to_url('a/b'), 'https://example.com/a/b')
        self.assertEqual(bb._bdecode(bb._bencode('hello')), 'hello')
        self.assertEqual(bb._get_origin('https://example.com/path'), 'https://example.com')
        self.assertEqual(bb._get_size(1048576), '1024.00 KB')
        with patch('resources.lib.ui.BrowserBase.control.select_dialog', return_value=-1):
            self.assertEqual(bb.handle_filter('anime', {}), [])
        redir_resp = MagicMock()
        redir_resp.headers = {'Location': 'https://cdn.example/final'}
        with patch('resources.lib.ui.BrowserBase.client.get', return_value=redir_resp):
            self.assertEqual(bb._get_redirect_url('https://example.com/go'), 'https://cdn.example/final')

        # attach_genre_methods -> inner method()
        ab_genre = anilist_mod.AniListBrowser()
        with patch.object(ab_genre, '_browse_genre_preset', return_value=['ok']):
            self.assertEqual(ab_genre.get_genre_action(1, None), ['ok'])

        # MetaBrowser._fetch_episodes_for_provider
        with patch('resources.lib.indexers.simkl.SIMKLAPI.get_episodes', return_value=['s']), \
             patch('resources.lib.indexers.anizip.ANIZIPAPI.get_episodes', return_value=['az']), \
             patch('resources.lib.indexers.jikanmoe.JikanAPI.get_episodes', return_value=['j']), \
             patch('resources.lib.indexers.anidb.ANIDBAPI.get_episodes', return_value=['ad']), \
             patch('resources.lib.indexers.kitsu.KitsuAPI.get_episodes', return_value=['k']), \
             patch('resources.lib.indexers.otaku.OtakuAPI.get_episodes', return_value=['o']):
            for prov in ('simkl', 'anizip', 'jikanmoe', 'anidb', 'kitsu', 'otaku'):
                self.assertTrue(meta_mod._fetch_episodes_for_provider(prov, 1, {}))
            self.assertIsNone(meta_mod._fetch_episodes_for_provider('unknown', 1, {}))

        # OtakuBrowser.process_mal_view & get_anilist_base_res (fetch_page)
        ob = otaku_mod.OtakuBrowser()
        with patch.object(ob, 'process_otaku_view', return_value=['v']) as mock_ov:
            self.assertEqual(ob.process_mal_view({}, 'url', 1), ['v'])
        mock_ov.assert_called_once()

        p1 = _json_resp({'data': {'Page': {'pageInfo': {'hasNextPage': True}, 'media': [{'id': 1}]}}})
        p2 = _json_resp({'data': {'Page': {'pageInfo': {'hasNextPage': False}, 'media': [{'id': 2}]}}})
        with patch('resources.lib.OtakuBrowser.client.post', side_effect=[p1, p2]):
            media = ob.get_anilist_base_res([1, 2])
        self.assertEqual(len(media), 2)

    def test_anilist_browser_methods_and_peeks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_genre_json = control.genre_json
            control.genre_json = os.path.join(tmpdir, 'genres.json')
            try:
                with open(control.genre_json, 'w', encoding='utf-8') as f:
                    json.dump({'selected_genres_anilist': ['Action'], 'selected_tags': ['Magic']}, f)
                ab = anilist_mod.AniListBrowser()
                self.assertEqual(ab.load_genres_from_json(), ('Action',))
                self.assertEqual(ab.load_tags_from_json(), ('Magic',))
            finally:
                control.genre_json = orig_genre_json

        ab = anilist_mod.AniListBrowser()
        captured_peeks = []

        def _fake_process(data, base_url, page, peek_fn=None, filter_text=''):
            if peek_fn:
                captured_peeks.append(peek_fn(page + 1))
            return [{'name': 'item'}]

        with patch('resources.lib.AniListBrowser.database.get', return_value={'data': {'Page': {'media': [{'id': 1}]}}}), \
             patch.object(ab, 'process_anilist_view', side_effect=_fake_process):
            for mname in (
                'get_trending_last_year', 'get_trending_last_season', 'get_trending_this_season',
                'get_all_time_trending', 'get_popular_this_year', 'get_popular_last_season',
                'get_popular_this_season', 'get_all_time_popular', 'get_voted_last_year',
                'get_voted_this_year', 'get_voted_last_season', 'get_all_time_voted',
                'get_favourites_last_year', 'get_favourites_last_season', 'get_favourites_this_season',
                'get_all_time_favourites',
            ):
                res = getattr(ab, mname)(1, None)
                self.assertEqual(len(res), 1)
        self.assertEqual(len(captured_peeks), 16)

        with patch('resources.lib.AniListBrowser.database.get', return_value={'reviews': {'edges': [{'node': {'id': 1, 'summary': 'good', 'body': 'great', 'rating': 80, 'score': 80, 'user': {'name': 'u'}}}]}}):
            revs = ab.refetch_reviews_page(5114, 1)
        self.assertEqual(len(revs), 1)

        genre_resp = _json_resp({'data': {'genres': ['Action'], 'tags': [{'name': 'Magic', 'isAdult': False}]}})
        anime_resp = _json_resp({'data': {'Page': {'pageInfo': {'hasNextPage': False}, 'ANIME': [{'id': 1, 'idMal': 5114, 'title': {'romaji': 'Show'}, 'genres': ['Action']}]}}})
        with patch('resources.lib.AniListBrowser.client.post', side_effect=[genre_resp, anime_resp]), \
             patch('resources.lib.AniListBrowser.control.multiselect_dialog', return_value=[0, 1]), \
             patch('resources.lib.AniListBrowser.get_meta.collect_meta'), \
             patch.object(ab, 'base_anilist_view', return_value={'name': 'Show'}):
            g_items = ab.get_genres(1, None)
        self.assertEqual(len(g_items), 1)

    def test_mal_browser_methods_and_peeks(self):
        mb = mal_mod.MalBrowser()
        captured_peeks = []

        def _fake_process(mal_res, base_url, page, peek_fn=None, filter_text=''):
            if peek_fn:
                captured_peeks.append(peek_fn(page + 1))
            return [{'name': 'item'}]

        with patch('resources.lib.MalBrowser.database.get', return_value={'data': [{'mal_id': 1}]}), \
             patch.object(mb, 'process_mal_view', side_effect=_fake_process):
            for mname in (
                'get_trending_last_year', 'get_trending_last_season', 'get_trending_this_season',
                'get_all_time_trending', 'get_popular_last_year', 'get_popular_this_year',
                'get_popular_last_season', 'get_all_time_popular', 'get_voted_this_year',
                'get_voted_last_season', 'get_voted_this_season', 'get_all_time_voted',
                'get_favourites_last_year', 'get_favourites_this_year', 'get_favourites_last_season',
                'get_favourites_this_season',
            ):
                res = getattr(mb, mname)(1, None)
                self.assertEqual(len(res), 1)
        self.assertEqual(len(captured_peeks), 16)

        with patch('resources.lib.MalBrowser.client.get', return_value=_json_resp({'data': [{'mal_id': 1}]})), \
             patch('resources.lib.MalBrowser.control.sleep') as mock_sleep:
            self.assertEqual(mb.get_base_res('https://api.jikan.moe/v4/anime'), {'data': [{'mal_id': 1}]})
            mb._maybe_throttle_burst(3)
        mock_sleep.assert_called_once_with(1000)

        with patch('resources.lib.MalBrowser.database.get', side_effect=[
            {'data': [{'entry': {'mal_id': 2}, 'votes': 5}]},
            {'data': [{'relation': 'Sequel', 'entry': [{'type': 'anime', 'mal_id': 3}]}]},
            {'data': [{'mal_id': 1, 'name': 'Action'}]},
            {'data': [{'mal_id': 1, 'title': 'Show'}]},
        ]), \
             patch.object(mb, '_fetch_mal_anime_data', return_value={'mal_id': 2}), \
             patch('resources.lib.MalBrowser.get_meta.collect_meta'), \
             patch.object(mb, 'base_mal_view', return_value={'name': 'Item'}), \
             patch('resources.lib.MalBrowser.control.multiselect_dialog', return_value=[0]), \
             patch.object(mb, 'process_mal_view', return_value=[{'name': 'GenreShow'}]):
            self.assertEqual(len(mb.get_recommendations(1, 1)), 1)
            self.assertEqual(len(mb.get_relations(1)), 1)
            self.assertEqual(len(mb.get_genres(1, None)), 1)

        with patch('resources.lib.MalBrowser.database.get', return_value={'data': [{'mal_id': 9, 'review': 'good', 'score': 8, 'user': {'username': 'u'}, 'reactions': {'overall': 1}, 'date': '2025-01-01', 'tags': []}]}):
            self.assertEqual(len(mb.refetch_reviews_page(1, 1)), 1)


class TestWave4AnimeSchedule(unittest.TestCase):
    def test_anime_schedule_formatting_and_calendar(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_data = control.dataPath
            control.dataPath = tmpdir
            try:
                sched = schedule_mod.AnimeScheduleCalendar()
                self.assertTrue(sched._has_description({'description': 'Plot here'}))
                self.assertFalse(sched._has_description({}))
                self.assertEqual(sched._extract_mal_id({'websites': {'mal': 'https://myanimelist.net/anime/5114/FMA'}}), 5114)
                self.assertIn('img.animeschedule.net', sched._get_image_url({'imageVersionRoute': 'poster.jpg'}))
                self.assertEqual(sched._clean_html('<i>Hello</i><br/>World.Next'), '[I]Hello[/I][CR]World. Next')

                future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=30)).isoformat().replace('+00:00', 'Z')
                past = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=15)).isoformat().replace('+00:00', 'Z')
                self.assertNotEqual(sched._format_episode_day(future), 'TBA')
                self.assertNotEqual(sched._format_episode_date(future), 'TBA')
                self.assertNotEqual(sched._format_episode_time(future), 'TBA')
                self.assertIn('d ', sched._format_countdown(future))
                self.assertEqual(sched._format_countdown(past), 'Released')
                self.assertEqual(sched._format_streams([{'name': 'Crunchyroll'}, 'Netflix']), 'Crunchyroll, Netflix')
                self.assertGreaterEqual(sched._calculate_current_episode(past, future, 12), 1)

                with patch('resources.lib.endpoints.mdblist.get_ratings_for_mal_ids', return_value={}), \
                     patch('resources.lib.AnimeSchedule.control.getInt', return_value=1):
                    formatted = sched.format_for_anichart([{
                        'mal_id': 5114,
                        'title': 'Show Romaji',
                        'english': 'Show English',
                        'route': 'show-english',
                        'episodeDate': future,
                        'episodeNumber': 3,
                        'episodes': 12,
                        'description': '<p>Desc</p>',
                        'streams': [{'name': 'CR'}],
                    }])
                self.assertEqual(len(formatted), 1)
                self.assertEqual(formatted[0]['release_title'], 'Show English')

                with patch.object(schedule_mod.AnimeScheduleCalendar, 'get_calendar_data', return_value=[{'mal_id': 1}]), \
                     patch.object(schedule_mod.AnimeScheduleCalendar, 'clear_cache', return_value=True) as mock_clear:
                    self.assertEqual(schedule_mod.get_calendar(days=3), [{'mal_id': 1}])
                    self.assertTrue(schedule_mod.clear_calendar_cache())
                mock_clear.assert_called_once()
                sched.clear_cache()
            finally:
                control.dataPath = orig_data
