"""Wave 5 coverage tests: WatchlistFlavor/* and indexers/*."""

import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from resources.lib.WatchlistFlavor import WatchlistFlavor
from resources.lib.WatchlistFlavor.AniList import AniListWLF
from resources.lib.WatchlistFlavor.MyAnimeList import MyAnimeListWLF
from resources.lib.WatchlistFlavor.Simkl import SimklWLF
from resources.lib.WatchlistFlavor.WatchlistFlavorBase import WatchlistFlavorBase
from resources.lib.indexers import anidb, anizip, jikanmoe, kitsu, otaku, simkl
from resources.lib.ui import control


def _resp(payload=None, ok=True, status=200):
    r = MagicMock()
    r.ok = ok
    r.status_code = status
    r.json.return_value = payload if payload is not None else {}
    return r


class TestWave5Indexers(unittest.TestCase):
    def _show_row(self):
        return {
            'kodi_meta': json.dumps({
                'status': 'RELEASING',
                'genre': ['Action'],
                'country': 'JP',
                'cast': [],
                'studio': ['Bones'],
                'rating': {'score': 8.5, 'votes': 100},
                'mpaa': 'TV-14',
                'title_userPreferred': 'Show Title',
                'ename': 'Show Title',
                'poster': 'p.jpg',
                'fanart': 'f.jpg',
                'clearart': ['ca.png'],
                'clearlogo': ['cl.png'],
                'eps_watched': 1,
            })
        }

    def _show_meta(self):
        return {'art': json.dumps({'poster': 'p.jpg', 'fanart': 'f.jpg'})}

    def test_anidb_indexer(self):
        api = anidb.ANIDBAPI()
        old_date = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
        with patch('resources.lib.indexers.anidb.database.get_show', return_value=self._show_row()), \
             patch('resources.lib.indexers.anidb.database.get_unique_ids', return_value={'anidb_id': '10'}), \
             patch('resources.lib.indexers.anidb.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.anidb.indexers.update_database', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch.object(api, 'get_anidb_id', return_value='10'), \
             patch.object(api, 'get_episode_meta', return_value={'alt_titles': [{'name': 'Show'}], 'episodes': [{'episode': 1, 'title': 'Ep 1', 'airdate': '2024-01-01', 'rating': '8.0', 'votes': '10', 'anidb_id': 1}]}), \
             patch('resources.lib.indexers.anidb.utils.get_season', return_value=1), \
             patch('resources.lib.indexers.anidb.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': old_date}]]), \
             patch('resources.lib.indexers.anidb.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.anidb.control.getBool', return_value=False), \
             patch('resources.lib.indexers.anidb.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)

    def test_anizip_indexer(self):
        api = anizip.ANIZIPAPI()
        with patch('resources.lib.indexers.anizip.database.get_show', return_value=self._show_row()), \
             patch.object(api, 'get_anime_info', return_value={'episodes': {'1': {'episode': '1', 'seasonNumber': 1}}}), \
             patch.object(api, 'parse_episode_view', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch('resources.lib.indexers.anizip.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': '2024-01-01'}]]), \
             patch('resources.lib.indexers.anizip.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.anizip.control.getBool', return_value=False), \
             patch('resources.lib.indexers.anizip.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)

    def test_jikanmoe_indexer(self):
        api = jikanmoe.JikanAPI()
        p1 = _resp({'data': [{'mal_id': 1, 'title': 'Ep 1', 'aired': '2024-01-01'}], 'pagination': {'has_next_page': True, 'last_visible_page': 2}})
        p2 = _resp({'data': [{'mal_id': 2, 'title': 'Ep 2', 'aired': '2024-01-08'}]})
        with patch('resources.lib.indexers.jikanmoe.client.get', side_effect=[p1, p2, _resp({'data': [{'mal_id': 1}]})]):
            eps = api.get_episode_meta(1)
            anime = api.get_anime('airing', 1)
        self.assertEqual(len(eps), 2)
        self.assertIn('data', anime)

        with patch('resources.lib.indexers.jikanmoe.database.get_show', return_value=self._show_row()), \
             patch('resources.lib.indexers.jikanmoe.database.get_unique_ids', return_value={'mal_id': '1'}), \
             patch('resources.lib.indexers.jikanmoe.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.jikanmoe.indexers.update_database', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch.object(api, 'get_anime_info', return_value={'titles': [{'title': 'Show'}]}), \
             patch.object(api, 'get_episode_meta', return_value=[{'mal_id': 1, 'title': 'Ep 1', 'aired': '2024-01-01'}]), \
             patch('resources.lib.indexers.jikanmoe.utils.get_season', return_value=1), \
             patch('resources.lib.indexers.jikanmoe.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': '2024-01-01'}]]), \
             patch('resources.lib.indexers.jikanmoe.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.jikanmoe.control.getBool', return_value=False), \
             patch('resources.lib.indexers.jikanmoe.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)

    def test_kitsu_indexer(self):
        api = kitsu.KitsuAPI()
        with patch.object(api, 'get_kitsu_id', return_value='9'), \
             patch('resources.lib.indexers.kitsu.client.get', side_effect=[_resp({'data': {'id': '9'}}), _resp({'data': [{'id': '1'}]})]):
            self.assertEqual(api.get_anime_info(1)['id'], '9')
            self.assertEqual(len(api.get_anime('current', 1)['data']), 1)

        ep_item = {'attributes': {'number': 1, 'canonicalTitle': 'Ep 1', 'synopsis': 'Plot', 'airdate': '2024-01-01', 'thumbnail': {'original': 't.jpg'}}}
        with patch('resources.lib.indexers.kitsu.database.get_show', return_value=self._show_row()), \
             patch('resources.lib.indexers.kitsu.database.get_unique_ids', return_value={'kitsu_id': '9'}), \
             patch('resources.lib.indexers.kitsu.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.kitsu.indexers.update_database', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch.object(api, 'get_kitsu_id', return_value='9'), \
             patch.object(api, 'get_anime_info', return_value={'attributes': {'titles': {'en': 'Show'}}}), \
             patch.object(api, 'get_episode_meta', return_value=[ep_item]), \
             patch('resources.lib.indexers.kitsu.utils.get_season', return_value=1), \
             patch('resources.lib.indexers.kitsu.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': '2024-01-01'}]]), \
             patch('resources.lib.indexers.kitsu.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.kitsu.control.getBool', return_value=False), \
             patch('resources.lib.indexers.kitsu.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)

    def test_simkl_indexer(self):
        api = simkl.SIMKLAPI()
        with patch('resources.lib.indexers.simkl.database.get_show', return_value={'simkl_id': '77'}), \
             patch('resources.lib.indexers.simkl.client.get', return_value=_resp({'title': 'Show'})):
            self.assertEqual(api.get_anime_info(1)['title'], 'Show')

        ep_item = {'type': 'episode', 'episode': 1, 'title': 'Ep 1', 'date': '2024-01-01', 'img': 'i'}
        with patch('resources.lib.indexers.simkl.database.get_show', return_value=self._show_row()), \
             patch('resources.lib.indexers.simkl.database.get_unique_ids', return_value={'mal_id': '1'}), \
             patch('resources.lib.indexers.simkl.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.simkl.indexers.update_database', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch.object(api, 'get_anime_info', return_value={'alt_titles': [{'name': 'Show'}]}), \
             patch.object(api, 'get_episode_meta', return_value=[ep_item]), \
             patch('resources.lib.indexers.simkl.utils.get_season', return_value=1), \
             patch('resources.lib.indexers.simkl.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': '2024-01-01'}]]), \
             patch('resources.lib.indexers.simkl.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.simkl.control.getBool', return_value=False), \
             patch('resources.lib.indexers.simkl.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)

    def test_otaku_indexer(self):
        api = otaku.OtakuAPI()
        k_p1 = _resp({'data': [{'attributes': {'number': 1}}], 'links': {'next': 'u'}, 'meta': {'count': 25}})
        k_p2 = _resp({'data': [{'attributes': {'number': 2}}]})
        j_p1 = _resp({'data': [{'mal_id': 1, 'episode': 1}], 'pagination': {'has_next_page': True, 'last_visible_page': 2}})
        j_p2 = _resp({'data': [{'mal_id': 2, 'episode': 2}]})
        with patch.object(api, 'get_kitsu_id', return_value='9'), \
             patch.object(api, 'get_anidb_id', return_value='10'), \
             patch('resources.lib.indexers.otaku.client.get', side_effect=[
                 k_p1, k_p2, j_p1, j_p2, _resp({'data': [{'mal_id': 1}]}),
                 _resp({'data': {'titles': [{'title': 'Show'}]}}),
                 MagicMock(text='<anime><episodes><episode id="1"><epno type="1">1</epno><title xml:lang="en">Ep 1</title><airdate>2024-01-01</airdate></episode></episodes></anime>'),
             ]), \
             patch('resources.lib.indexers.otaku.control.getInt', return_value=0), \
             patch('resources.lib.indexers.otaku.control.setInt'), \
             patch('resources.lib.indexers.otaku.control.monitor.waitForAbort', return_value=False):
            self.assertEqual(len(api.get_kitsu_episode_meta(1)), 2)
            self.assertEqual(len(api.get_episode_meta(1)), 2)
            self.assertIn('data', api.get_anime('airing', 1))
            self.assertIn('titles', api.get_anime_info(1))
            self.assertIsInstance(api.get_anidb_episode_meta(1), list)

        with patch('resources.lib.indexers.otaku.database.get_show', return_value=self._show_row()), \
             patch('resources.lib.indexers.otaku.database.get_unique_ids', return_value={'mal_id': '1'}), \
             patch('resources.lib.indexers.otaku.indexers.should_hide_unaired_episode', return_value=False), \
             patch('resources.lib.indexers.otaku.indexers.update_database', return_value={'info': {'episode': 1}, 'name': 'Ep 1'}), \
             patch.object(api, 'get_anime_info', return_value={'titles': [{'title': 'Show'}]}), \
             patch.object(api, 'get_anidb_episode_meta', return_value=[{'episode': 1, 'title': 'Ep 1', 'airdate': '2024-01-01'}]), \
             patch.object(api, 'get_simkl_episode_meta', return_value=[{'type': 'episode', 'episode': 1}]), \
             patch.object(api, 'get_episode_meta', return_value=[{'mal_id': 1, 'episode': 1}]), \
             patch.object(api, 'get_anizip_episode_meta', return_value=[{'episode': '1'}]), \
             patch.object(api, 'get_kitsu_episode_meta', return_value=[{'attributes': {'number': 1}}]), \
             patch('resources.lib.indexers.otaku.utils.get_season', return_value=1), \
             patch('resources.lib.indexers.otaku.database.get_episode_list', side_effect=[[], [{'season': 1, 'last_updated': '2024-01-01'}]]), \
             patch('resources.lib.indexers.otaku.indexers.get_diff', return_value=('2025-01-01', 99)), \
             patch('resources.lib.indexers.otaku.control.getBool', return_value=False), \
             patch('resources.lib.indexers.otaku.control.getInt', return_value=1):
            r1 = api.get_episodes(1, self._show_meta())
            r2 = api.get_episodes(1, self._show_meta())
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 1)


class TestWave5WatchlistFlavor(unittest.TestCase):
    def test_watchlist_base_and_dispatcher(self):
        base = WatchlistFlavorBase('user', 'tok')
        self.assertIsNone(base.url)
        self.assertIsNone(base.image)
        self.assertIsNone(base.get_last_activity_timestamp())
        for fn in (WatchlistFlavorBase.login, lambda: base.get_watchlist_status('CURRENT', False, 0, 1), base.watchlist):
            with self.assertRaises(NotImplementedError):
                fn()

        with patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.database.get_show', return_value={'kodi_meta': json.dumps({'fanart': 'f.jpg'})}), \
             patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.database.get_unique_ids', return_value={'mal_id': '1'}), \
             patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.control.getBool', return_value=False), \
             patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.utils.parse_view', return_value={'name': 'Ep 2'}):
            item = base.build_next_up_item({
                'mal_id': 1, 'anilist_id': 10, 'kitsu_id': 5, 'progress': 1,
                'show_title': 'Show', 'total_eps': 12, 'poster': 'p.jpg',
                'is_movie': False, 'next_airing_episode': 3, 'average_score': 8.0, 'duration': 1440,
            })
        self.assertEqual(item['name'], 'Show 01x02 - Episode 2')

        with patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.client.get', side_effect=[
            _resp({'anilist': 10}),
            _resp([{'providerMapping': {'Anilist': 10}}]),
        ]), \
             patch('resources.lib.WatchlistFlavor.WatchlistFlavorBase.database.add_mapping_id'), \
             patch('resources.lib.indexers.simkl.SIMKLAPI.get_mapping_ids_from_simkl', return_value={'anilist_id': 10}):
            self.assertEqual(WatchlistFlavorBase.get_flavor_id_vercel(1, 'anilist_id'), 10)
            self.assertEqual(WatchlistFlavorBase.get_flavor_id_findmyanime(1, 'anilist_id'), 10)
            self.assertEqual(WatchlistFlavorBase.get_flavor_id_simkl(1, 'anilist_id'), 10)

        # WatchlistFlavor dispatcher methods
        with self.assertRaises(Exception):
            WatchlistFlavor()
        with patch('resources.lib.WatchlistFlavor.control.getBool', return_value=False):
            self.assertEqual(WatchlistFlavor.get_all_update_flavors(), [])
            self.assertIsNone(WatchlistFlavor.get_first_enabled_flavor())
        fake_flavor = MagicMock()
        fake_flavor.flavor_name = 'anilist'
        fake_flavor.watchlist.return_value = ['w']
        fake_flavor.update_num_episodes.return_value = True
        fake_flavor.get_watchlist_anime_entry.return_value = {'total_episodes': 12}
        fake_flavor.update_list_status.return_value = True
        fake_flavor.update_score.return_value = True
        fake_flavor.delete_anime.return_value = True
        fake_flavor.save_completed.return_value = {'1': 12}
        fake_flavor.action_statuses.return_value = [('Current', 'CURRENT')]

        with tempfile.TemporaryDirectory() as tmpdir:
            orig_cjson = control.completed_json
            control.completed_json = os.path.join(tmpdir, 'completed.json')
            try:
                with patch.object(WatchlistFlavor, 'get_all_update_flavors', return_value=[fake_flavor]), \
                     patch.object(WatchlistFlavor, 'get_first_enabled_flavor', return_value=fake_flavor), \
                     patch.object(WatchlistFlavor, 'get_flavor_by_name', return_value=fake_flavor), \
                     patch('resources.lib.WatchlistFlavor.control.getBool', return_value=False), \
                     patch('resources.lib.ui.database.get_show', return_value={'kodi_meta': json.dumps({'episodes': 12, 'status': 'FINISHED'})}), \
                     patch('resources.lib.ui.database.update_kodi_meta'), \
                     patch('resources.lib.ui.database.remove_scrobble_retry'):
                    self.assertEqual(len(WatchlistFlavor.watchlist_request('anilist')), 6)
                    WatchlistFlavor.watchlist_update_all_episodes(1, 12)
                    WatchlistFlavor.watchlist_set_all_status(1, 'CURRENT')
                    WatchlistFlavor.watchlist_set_all_score(1, 9)
                    WatchlistFlavor.watchlist_delete_all_anime(1)
                    self.assertEqual(WatchlistFlavor.watchlist_sync_all(), ['anilist'])
                    self.assertEqual(WatchlistFlavor.watchlist_anime_entry_request(1), {'total_episodes': 12})
                    self.assertTrue(WatchlistFlavor.context_statuses_for_flavor('anilist'))
                    self.assertTrue(WatchlistFlavor.watchlist_set_status_for_flavor('anilist', 1, 'CURRENT'))
                    self.assertTrue(WatchlistFlavor.watchlist_set_score_for_flavor('anilist', 1, 9))
                    self.assertTrue(WatchlistFlavor.watchlist_delete_anime_for_flavor('anilist', 1))
            finally:
                control.completed_json = orig_cjson

    def test_anilist_mal_and_simkl_flavors(self):
        # AniListWLF
        al = AniListWLF('u', 'tok', user_id='1')
        self.assertTrue(al.watchlist())
        self.assertTrue(al._base_watchlist_view(('Current', 'CURRENT')))

        al_entry = {
            'progress': 2,
            'score': 8,
            'media': {
                'id': 10, 'idMal': 1, 'episodes': 12, 'format': 'TV', 'averageScore': 80,
                'duration': 24, 'title': {'romaji': 'Show', 'english': 'Show', 'userPreferred': 'Show'},
                'coverImage': {'extraLarge': 'p.jpg'}, 'nextAiringEpisode': {'episode': 5},
                'genres': ['Action'], 'description': 'Desc', 'status': 'RELEASING',
                'startDate': {'year': 2024, 'month': 1, 'day': 1},
            },
        }
        with patch.object(al, 'build_next_up_item', return_value={'name': 'Ep 3'}), \
             patch('resources.lib.WatchlistFlavor.AniList.database.get_watchlist_cache_count', return_value=25), \
             patch('resources.lib.WatchlistFlavor.AniList.database.get_watchlist_cache', return_value=[{'data': json.dumps(al_entry)}]), \
             patch('resources.lib.WatchlistFlavor.AniList.get_meta.collect_meta'), \
             patch('resources.lib.WatchlistFlavor.AniList.control.getBool', return_value=False), \
             patch('resources.lib.WatchlistFlavor.AniList.control.getInt', return_value=20), \
             patch('resources.lib.WatchlistFlavor.AniList.control.is_addon_visible', return_value=True), \
             patch('resources.lib.WatchlistFlavor.AniList.database.is_watchlist_cache_valid', return_value=True), \
             patch('resources.lib.WatchlistFlavor.AniList.utils.parse_view', return_value={'name': 'Show'}):
            self.assertTrue(al._get_next_up_episodes('query', {}, 'CURRENT', 0, 1))
            self.assertIsInstance(al.get_watchlist_status('CURRENT', False, 0, 1, cache_only=True), list)
            self.assertTrue(al._handle_next_up_paging(20, 1))
            self.assertEqual(al.base_watchlist_status_view(al_entry)['name'], 'Show')

        with patch('resources.lib.WatchlistFlavor.AniList.client.post', side_effect=[
            _resp({'data': {'Media': {'id': 10, 'episodes': 12, 'mediaListEntry': {'progress': 1, 'status': 'CURRENT', 'score': 8}}}}),
            _resp({'data': {'MediaListCollection': {'lists': [{'entries': [{'media': {'idMal': 1, 'episodes': 12}}]}]}}}),
            _resp({'data': {'Media': {'id': 10, 'mediaListEntry': {'id': 77}}}}),
            _resp({'data': {}}, ok=True),
            _resp({'data': {}}, ok=True),
            _resp({'data': {'Media': {'id': 10, 'mediaListEntry': {'id': 77}}}}),
            _resp({'data': {}}, ok=True),
        ]), \
             patch.object(al, '_get_anilist_id', return_value=10), \
             patch('resources.lib.ui.database.clear_watchlist_cache'):
            self.assertEqual(al.get_watchlist_anime_entry(1)['eps_watched'], 1)
            self.assertEqual(al.save_completed(), {'1': 12})
            self.assertTrue(al.get_watchlist_anime_info(10))
            self.assertTrue(al.update_list_status(1, 'COMPLETED'))
            self.assertTrue(al.update_score(1, 9))
            self.assertTrue(al.delete_anime(1))

        # MyAnimeListWLF
        mal = MyAnimeListWLF('u', 'tok')
        self.assertTrue(mal.watchlist())
        self.assertTrue(mal.action_statuses())
        mal_item = {
            'node': {'id': 1, 'title': 'Show', 'num_episodes': 12, 'main_picture': {'large': 'p.jpg', 'medium': 'm.jpg'}, 'mean': 8.0, 'media_type': 'tv', 'status': 'currently_airing', 'synopsis': 'Desc', 'genres': [{'name': 'Action'}]},
            'list_status': {'num_episodes_watched': 2, 'status': 'watching', 'score': 8},
        }
        with patch.object(mal, '_base_watchlist_status_view', return_value={'name': 'Show'}), \
             patch.object(mal, 'build_next_up_item', return_value={'name': 'Ep 3'}), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.get_meta.collect_meta'), \
             patch('resources.lib.endpoints.anilist.Anilist.get_enrichment_for_mal_ids', return_value=[]), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.database.get_watchlist_cache_count', return_value=25), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.database.get_watchlist_cache', return_value=[{'data': json.dumps(mal_item)}]), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.control.getBool', return_value=False), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.control.getInt', return_value=20), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.control.is_addon_visible', return_value=True), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.utils.parse_view', return_value={'name': 'Show'}):
            self.assertTrue(mal._process_status_view([mal_item], 'u?page=%d', 1, 0, 20, 25, True))
            self.assertTrue(mal._get_next_up_episodes(0, 1))
            self.assertTrue(mal._handle_next_up_paging(20, 1))

        with patch('resources.lib.WatchlistFlavor.MyAnimeList.utils.parse_view', return_value={'name': 'Show'}), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.control.getBool', return_value=False):
            self.assertEqual(mal._base_watchlist_status_view(mal_item)['name'], 'Show')

        with patch('resources.lib.WatchlistFlavor.MyAnimeList.client.get', side_effect=[
            _resp({'my_list_status': {'num_episodes_watched': 1, 'status': 'watching', 'score': 8}, 'num_episodes': 12}),
            _resp({'data': [{'node': {'id': 1, 'num_episodes': 12}}], 'paging': {}}),
        ]), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.client.put', return_value=_resp({}, ok=True)), \
             patch('resources.lib.WatchlistFlavor.MyAnimeList.client.delete', return_value=_resp({}, ok=True)), \
             patch('resources.lib.ui.database.clear_watchlist_cache'):
            self.assertEqual(mal.get_watchlist_anime_entry(1)['eps_watched'], 1)
            self.assertEqual(mal.get_user_anime_list('completed')[0]['node']['id'], 1)
            self.assertTrue(mal.update_list_status(1, 'completed'))
            self.assertTrue(mal.update_score(1, 9))
            self.assertTrue(mal.delete_anime(1))

        # SimklWLF
        sk = SimklWLF('u', 'tok')
        self.assertTrue(sk.watchlist())
        self.assertTrue(sk.action_statuses())
        self.assertTrue(sk._base_watchlist_view(('Watching', 'watching')))
        sk_item = {'show': {'title': 'Show', 'poster': 'p', 'ids': {'mal': '1', 'anilist': '10', 'kitsu': '5'}}, 'watched_episodes_count': 1, 'total_episodes_count': 12}
        with patch.object(sk, 'build_next_up_item', return_value={'name': 'Ep 2'}), \
             patch('resources.lib.WatchlistFlavor.Simkl.get_meta.collect_meta'), \
             patch('resources.lib.endpoints.anilist.Anilist.get_enrichment_for_mal_ids', return_value=[]), \
             patch('resources.lib.WatchlistFlavor.Simkl.database.get_watchlist_cache_count', return_value=25), \
             patch('resources.lib.WatchlistFlavor.Simkl.database.get_watchlist_cache', return_value=[{'data': json.dumps(sk_item)}]), \
             patch('resources.lib.WatchlistFlavor.Simkl.control.getBool', return_value=False), \
             patch('resources.lib.WatchlistFlavor.Simkl.control.getInt', return_value=20), \
             patch('resources.lib.WatchlistFlavor.Simkl.control.is_addon_visible', return_value=True):
            self.assertTrue(sk._get_next_up_episodes('watching', 0, 1))
            self.assertTrue(sk._handle_next_up_paging(20, 1))

        with patch('resources.lib.WatchlistFlavor.Simkl.client.post', side_effect=[
            _resp([{'result': True, 'episodes_watched': 1, 'list': 'watching', 'user_rating': 8, 'episodes_total': 12}]),
            _resp({'not_found': {}}),
            _resp({'not_found': {}}),
            _resp({'not_found': {}}),
        ]), \
             patch('resources.lib.WatchlistFlavor.Simkl.client.get', return_value=_resp({'anime': [{'show': {'ids': {'mal': 1}}, 'total_episodes_count': 12}]})), \
             patch('resources.lib.ui.database.clear_watchlist_cache'):
            self.assertEqual(sk.get_watchlist_anime_entry(1)['eps_watched'], 1)
            self.assertEqual(sk.save_completed(), {'1': 12})
            self.assertTrue(sk.update_list_status(1, 'watching'))
            self.assertTrue(sk.update_score(1, 9))
            self.assertTrue(sk.delete_anime(1))
