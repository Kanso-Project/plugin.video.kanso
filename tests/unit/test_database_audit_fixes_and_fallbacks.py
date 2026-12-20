# -*- coding: utf-8 -*-
"""Comprehensive offline unit tests for K-1, K-4, K-6, K-7 and UX-1..UX-4 database fixes & API fallbacks."""

import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import conftest  # noqa: F401
from resources.lib.ui import control, database, utils
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui.db import mappings as db_mappings


def _build_test_dbs(tmpdir):
    map_db = os.path.join(tmpdir, 'mappings.db')
    meta_db = os.path.join(tmpdir, 'anime_metadata.db')

    mc = sqlite3.connect(map_db)
    mc.execute(
        "CREATE TABLE anime ("
        "mal_id INTEGER PRIMARY KEY, mal_dub_id INTEGER, anilist_id INTEGER, kitsu_id INTEGER, "
        "anidb_id INTEGER, simkl_id INTEGER, thetvdb_id INTEGER, themoviedb_id INTEGER, "
        "imdb_id TEXT, trakt_id INTEGER, mal_title TEXT, mal_picture TEXT, "
        "thetvdb_season INTEGER, thetvdb_part INTEGER, duration INTEGER, score REAL, "
        "status TEXT, anime_media_type TEXT, global_media_type TEXT, "
        "anime_media_episodes TEXT, global_media_episodes TEXT, year INTEGER, "
        "anime_season TEXT, episodes INTEGER, title_english TEXT, genres TEXT, "
        "studios TEXT, start_date TEXT, trakt_slug TEXT)"
    )
    mc.execute("CREATE TABLE anime_aliases (mal_id INTEGER, title TEXT)")
    mc.execute("CREATE TABLE schedule_ids (mal_id INTEGER PRIMARY KEY, livechart_id INTEGER, anisearch_id INTEGER, anime_planet_id TEXT, animenewsnetwork_id INTEGER)")
    mc.execute("CREATE TABLE franchise_links (mal_id INTEGER, related_mal_id INTEGER, relation_type TEXT, source TEXT)")
    mc.execute("CREATE TABLE tvdb_rules (mal_id INTEGER, tvdb_id INTEGER, season INTEGER, rule_type TEXT, range_start INTEGER, range_end INTEGER, ep_start INTEGER, absolute_start INTEGER, source TEXT)")
    mc.execute(
        "CREATE VIRTUAL TABLE anime_fts USING fts5("
        "mal_title, title_english, aliases_text, content='', tokenize='unicode61 remove_diacritics 2')"
    )
    mc.executemany(
        "INSERT INTO anime VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (52991, 52991, 154587, 46474, 17617, 2001, 424536, 209867, 'tt22248376', 198225,
             'Sousou no Frieren', '1689/108450.jpg', 1, 1, 1440, 9.3, 'FINISHED', 'TV', 'show',
             '1-28', '1-28', 2023, 'FALL', 28, 'Frieren: Beyond Journey End', 'Adventure,Fantasy',
             'Madhouse', '2023-09-29', 'frieren'),
            (59978, 59978, 154587, 49240, 18886, 2002, 424536, 209867, 'tt22248376', 198225,
             'Sousou no Frieren (2026)', 'pics/no_pic.png', 2, 1, 1440, 9.1, 'FINISHED', 'TV', 'show',
             '1-12', '1-12', 2026, 'WINTER', 12, 'Frieren Season 2', 'Adventure,Fantasy',
             'Madhouse', '2026-01-16', 'frieren'),
            (50001, None, 100001, None, None, None, None, None, None, None,
             'Alpha Music Video', 'primary/bad.jpg', None, None, 240, 7.2, 'FINISHED', 'MUSIC', 'show',
             '1-1', '1-1', 2023, 'FALL', 1, 'Alpha MV', 'Music', 'Bones', '2023-11-01', None),
            (50002, None, 100002, None, None, None, None, None, None, None,
             'Zeta Action', 'https://s4.anilist.co/zeta.jpg', None, None, 1440, 8.1, 'FINISHED', 'TV', 'show',
             '1-12', '1-12', 2023, 'FALL', 12, 'Zeta Action', 'Action', 'MAPPA', '2023-10-15', None),
        ],
    )
    mc.execute("INSERT INTO schedule_ids VALUES (52991, 1111, 2222, 'frieren', 3333)")
    mc.execute("INSERT INTO franchise_links VALUES (52991, 59978, 'SEQUEL', 'anilist')")
    mc.execute("INSERT INTO franchise_links VALUES (59978, 52991, 'PREQUEL', 'anilist')")
    mc.execute(
        "INSERT INTO anime_fts (rowid, mal_title, title_english, aliases_text) "
        "VALUES (52991, 'Sousou no Frieren', 'Frieren: Beyond Journey End', '葬送のフリーレン elf mage')"
    )
    mc.commit()
    mc.close()

    md = sqlite3.connect(meta_db)
    md.execute(
        "CREATE TABLE anime_metadata ("
        "mal_id INTEGER PRIMARY KEY, mal_title TEXT, title_english TEXT, title_native TEXT, "
        "mal_picture TEXT, anime_media_type TEXT, global_media_type TEXT, status TEXT, "
        "episodes INTEGER, duration INTEGER, score REAL, year INTEGER, anime_season TEXT, "
        "start_date TEXT, end_date TEXT, genres TEXT, studios TEXT, synopsis TEXT, "
        "age_rating TEXT, banner_image TEXT, trailer_yt_id TEXT, country_of_origin TEXT, "
        "dub_status TEXT, provenance_json TEXT)"
    )
    md.execute(
        "CREATE TABLE external_ids ("
        "mal_id INTEGER PRIMARY KEY, mal_dub_id INTEGER, anilist_id INTEGER, kitsu_id INTEGER, "
        "anidb_id INTEGER, simkl_id INTEGER, thetvdb_id INTEGER, themoviedb_id INTEGER, "
        "imdb_id TEXT, trakt_id INTEGER, trakt_slug TEXT, livechart_id INTEGER, "
        "anisearch_id INTEGER, anime_planet_id TEXT, animenewsnetwork_id INTEGER)"
    )
    md.execute(
        "INSERT INTO anime_metadata VALUES ("
        "52991, 'Sousou no Frieren', 'Frieren: Beyond Journey End', '葬送のフリーレン', "
        "'1689/108450.jpg', 'TV', 'show', 'FINISHED', 28, 1440, 9.3, 2023, 'FALL', "
        "'2023-09-29', '2024-03-22', 'Adventure,Fantasy', 'Madhouse', "
        "'An elf mage journeys after defeating the Demon King.', 'PG-13', "
        "'https://s4.anilist.co/frieren_banner.jpg', 'Iwr1aLEDpe4', 'JP', 'COMPLETE', '{}')"
    )
    md.execute(
        "INSERT INTO external_ids VALUES ("
        "52991, 52991, 154587, 46474, 17617, 2001, 424536, 209867, 'tt22248376', 198225, "
        "'frieren', 1111, 2222, 'frieren', 3333)"
    )
    md.commit()
    md.close()
    return map_db, meta_db


class TestDatabaseAuditFixesAndFallbacks(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.map_db, self.meta_db = _build_test_dbs(self.tmpdir.name)
        db_mappings._SCHEMA_CACHE.clear()

    def tearDown(self):
        database.close_all_connections()
        db_mappings._SCHEMA_CACHE.clear()
        self.tmpdir.cleanup()

    def test_k1_fts5_search_uses_rowid_and_matches_aliases_without_like_fallback(self):
        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            # 'elf mage' exists ONLY inside anime_fts.aliases_text (not in anime.mal_title or anime_aliases!)
            hits = database.search_mappings_by_title('elf mage', limit=5)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]['mal_id'], 52991)
            # Negative: short (<2 chars) or missing DB returns []
            self.assertEqual(database.search_mappings_by_title('a'), [])
        with patch.object(control, 'mappingDB', os.path.join(self.tmpdir.name, 'missing.db')):
            self.assertEqual(database.search_mappings_by_title('Frieren'), [])

    def test_k4_deterministic_order_schema_cache_and_unique_ids_batch(self):
        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            # Shared anilist_id=154587 must deterministically return lowest mal_id=52991 (never 59978)
            row = database.get_mappings(154587, 'anilist_id')
            self.assertEqual(row['mal_id'], 52991)
            uids = database.get_unique_ids(154587, 'anilist_id')
            self.assertEqual(uids['mal_id'], 52991)
            self.assertEqual(uids['livechart'], 1111)

            # Batch lookup matches single lookup and handles missing/invalid IDs cleanly
            batch = database.get_unique_ids_batch([52991, 59978, None, 'bad', 999999])
            self.assertIn(52991, batch)
            self.assertIn(59978, batch)
            self.assertEqual(batch[52991]['tvdb'], 424536)
            self.assertEqual(batch[52991]['livechart'], 1111)
            self.assertNotIn(999999, batch)
            self.assertEqual(database.get_unique_ids_batch([]), {})
            # Schema cache populated
            self.assertTrue(len(db_mappings._SCHEMA_CACHE) >= 1)

        # Fallback to metadataDB external_ids when mappingDB is absent
        with patch.object(control, 'mappingDB', os.path.join(self.tmpdir.name, 'absent.db')), \
             patch.object(control, 'metadataDB', self.meta_db):
            batch_meta = database.get_unique_ids_batch([52991])
            self.assertEqual(batch_meta[52991]['tvdb'], 424536)

    def test_k6_mal_picture_normalization_in_utils_and_browser_base(self):
        self.assertEqual(database.normalize_mal_picture_url('pics/no_pic.png'), '')
        self.assertEqual(database.normalize_mal_picture_url('primary/bad.jpg'), '')
        self.assertEqual(database.normalize_mal_picture_url('1689/108450.jpg'), 'https://cdn.myanimelist.net/images/anime/1689/108450.jpg')
        self.assertEqual(database.normalize_mal_picture_url('https://s4.anilist.co/zeta.jpg'), 'https://s4.anilist.co/zeta.jpg')
        self.assertEqual(database.normalize_mal_picture_url(None), '')

        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            # BrowserBase._merge_offline_metadata_into_kodi_meta must normalize relative 1689/108450.jpg
            merged = BrowserBase._merge_offline_metadata_into_kodi_meta(52991, {})
            self.assertEqual(merged['poster'], 'https://cdn.myanimelist.net/images/anime/1689/108450.jpg')
            # Placeholder pics/no_pic.png must NOT produce a broken MAL CDN 404 URL
            merged_59978 = BrowserBase._merge_offline_metadata_into_kodi_meta(59978, {})
            self.assertFalse(merged_59978.get('poster'))
            # allocate_offline_mapping_items skips placeholder images
            items = utils.allocate_offline_mapping_items([
                {'mal_id': 59978, 'mal_title': 'Frieren S2', 'mal_picture': 'pics/no_pic.png', 'anime_media_type': 'TV'}
            ])
            self.assertFalse(items[0]['image'].get('poster'))

    def test_k7_and_ux3_music_bucket_sort_parity_and_synthetic_year_fallback(self):
        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            summary = database.get_mapping_season_counts(2023)
            fmt_sum = sum(cnt for _k, _lbl, cnt in summary['formats'])
            self.assertEqual(summary['all_total'], fmt_sum)
            self.assertIn('music', [k for k, _l, _c in summary['formats']])

            # Sort parity: score vs newest vs title + dub_only + genre filter
            by_score, _ = database.browse_mappings_by_year_season(2023, 'FALL', sort_key='score')
            self.assertEqual(by_score[0]['mal_id'], 52991)
            by_newest, _ = database.browse_mappings_by_year_season(2023, 'FALL', sort_key='newest')
            self.assertEqual(by_newest[0]['mal_id'], 50001)  # 2023-11-01
            by_title, _ = database.browse_mappings_by_year_season(2023, 'FALL', sort_key='title')
            self.assertEqual(by_title[0]['mal_id'], 50001)  # Alpha MV
            dubs_only, _ = database.browse_mappings_by_year_season(2023, 'FALL', dub_only=True)
            self.assertEqual([r['mal_id'] for r in dubs_only], [52991])
            action_only, _ = database.browse_mappings_by_year_season(2023, 'FALL', genre='action')
            self.assertEqual([r['mal_id'] for r in action_only], [50002])

        # discover._resolve_years_catalog synthesizes year list when both live API & DB are unavailable
        from resources.lib.routes import discover
        with patch.object(control, 'mappingDB', os.path.join(self.tmpdir.name, 'absent.db')), \
             patch.object(discover.MetaBrowser.BROWSER, 'get_seasons_catalog', return_value=[]):
            years = discover._resolve_years_catalog()
            self.assertGreaterEqual(len(years), 50)
            self.assertLessEqual(years[-1]['year'], 1970)

    def test_ux2_enrich_kodi_items_preserves_live_fields_and_fills_missing(self):
        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            items = [
                {
                    'url': 'animes/52991/',
                    'info': {'UniqueIDs': {'mal_id': '52991'}, 'plot': 'No plot available', 'mpaa': ''},
                    'image': {'poster': 'https://live/p.jpg', 'banner': '', 'fanart': ''},
                },
                {
                    'url': 'animes/52991/',
                    'info': {'UniqueIDs': {'mal_id': '52991'}, 'plot': 'Live plot', 'trailer': 'live://t', 'mpaa': 'TV-14'},
                    'image': {'poster': 'https://live/p.jpg', 'banner': 'https://live/b.jpg', 'fanart': 'https://live/f.jpg'},
                },
            ]
            enriched = database.enrich_kodi_items_from_metadata_db(items)
            # Item 0 received missing fields from anime_metadata.db
            self.assertIn('elf mage', enriched[0]['info']['plot'])
            self.assertEqual(enriched[0]['info']['mpaa'], 'PG-13')
            self.assertEqual(enriched[0]['info']['country'], ['JP'])
            self.assertEqual(enriched[0]['info']['trailer'], 'plugin://plugin.video.youtube/play/?video_id=Iwr1aLEDpe4')
            self.assertEqual(enriched[0]['image']['banner'], 'https://s4.anilist.co/frieren_banner.jpg')
            # Item 1 preserved all live fields without overwrite
            self.assertEqual(enriched[1]['info']['plot'], 'Live plot')
            self.assertEqual(enriched[1]['info']['trailer'], 'live://t')
            self.assertEqual(enriched[1]['info']['mpaa'], 'TV-14')
            self.assertEqual(enriched[1]['image']['banner'], 'https://live/b.jpg')

    def test_ux1_and_ux4_watch_order_db_hydration_and_api_fallbacks(self):
        from resources.lib import Main
        from resources.lib.MalBrowser import MalBrowser
        from resources.lib.pages.scraper_bridge import TsukiHimeBridgeSources as TsukiSources
        from resources.lib.ui import client, scrobble_dispatcher

        with patch.object(control, 'mappingDB', self.map_db), patch.object(control, 'metadataDB', self.meta_db):
            # 1. WATCH_ORDER uses chronological get_franchise_watch_order when Chiaki returns []
            drawn = []
            with patch.object(Main.BROWSER, 'get_watch_order', return_value=[]), \
                 patch.object(control, 'draw_items', side_effect=lambda it, ct='': drawn.extend(it)):
                Main.WATCH_ORDER('59978', {})
            self.assertEqual([i['info']['UniqueIDs']['mal_id'] for i in drawn], ['52991', '59978'])

            # 2. MalBrowser.get_watch_order hydrates DB-present IDs without _fetch_mal_anime_data,
            #    and falls back to _fetch_mal_anime_data ONLY for missing IDs
            chiaki_html = '<table><tr data-id="52991"></tr><tr data-id="77777"></tr></table>'
            mb = MalBrowser()
            fake_resp = MagicMock(text=chiaki_html)
            with patch.object(client, 'get', return_value=fake_resp), \
                 patch('resources.lib.MalBrowser.get_meta.collect_meta'), \
                 patch.object(mb, '_fetch_mal_anime_data', return_value={'mal_id': 77777, 'title': 'Brand New', 'type': 'TV', 'images': {'jpg': {}}}) as m_fetch, \
                 patch.object(mb, 'base_mal_view', side_effect=lambda d, completed=None: {'mal_id': d['mal_id'], 'title': d['title']}):
                wo = mb.get_watch_order(52991)
            self.assertEqual([x['mal_id'] for x in wo], [52991, 77777])
            m_fetch.assert_called_once_with('77777')

            # 3. get_sequel_mal_id falls back to live AniList API when mappings.db lacks sequel
            al_seq_payload = {
                'data': {'Media': {'relations': {'edges': [
                    {'relationType': 'SEQUEL', 'node': {'id': 900001, 'idMal': 61234, 'format': 'TV', 'status': 'RELEASING', 'episodes': 12, 'title': {'romaji': 'Zeta S2', 'english': 'Zeta Season 2'}, 'coverImage': {'large': 'https://img/z2.jpg'}}}
                ]}}}
            }
            al_seq_resp = MagicMock(status_code=200, ok=True)
            al_seq_resp.text = json.dumps(al_seq_payload)
            al_seq_resp.json.return_value = al_seq_payload
            with patch.object(client, 'post', return_value=al_seq_resp), \
                 patch.object(database, 'cache_get', return_value=None), \
                 patch.object(database, '_cache_write'):
                seq = database.get_sequel_mal_id(50002, fetch_remote=True)
            self.assertEqual(seq['mal_id'], 61234)
            self.assertEqual(seq['source'], 'anilist_api')

            # 4. TsukiHime & scrobble_dispatcher fall back to resolve_mappings_with_fallback on DB miss
            ext_th_src = MagicMock()
            ext_th_src.lookup_anime.return_value = {'id': 5, 'is_movie': 0}
            with patch.object(database, 'resolve_mappings_with_fallback', return_value={'anilist_id': 91111, 'anidb_id': 92222, 'thetvdb_season': 3}) as m_res:
                TsukiSources()._resolve_anime(88888, ext_th_src, rescrape=True)
                ext_th_src.lookup_anime.assert_called_once_with(88888, 91111, 92222)
                s_num, ep_num = scrobble_dispatcher.resolve_trakt_season_episode(88888, 4)
                self.assertEqual((s_num, ep_num), (3, 4))
                self.assertEqual(m_res.call_count, 2)

    def test_slim_v29_metadata_db_compatibility(self):
        """Slim v2.9 anime_metadata.db (no provenance_json, anime_aliases, or metadata_fts) works cleanly."""
        with tempfile.TemporaryDirectory() as td:
            from resources.lib.ui import control, database
            from resources.lib.ui.db import mappings as db_mappings

            map_db, _old_meta = _build_test_dbs(td)
            slim_meta = os.path.join(td, 'anime_metadata_v29.db')
            mc = sqlite3.connect(slim_meta)
            mc.execute(
                "CREATE TABLE anime_metadata ("
                "mal_id INTEGER PRIMARY KEY, mal_title TEXT NOT NULL, title_english TEXT, title_native TEXT, "
                "mal_picture TEXT, anime_media_type TEXT NOT NULL, global_media_type TEXT NOT NULL, status TEXT, "
                "episodes INTEGER, duration INTEGER, score REAL, year INTEGER, anime_season TEXT, start_date TEXT, "
                "end_date TEXT, genres TEXT, studios TEXT, synopsis TEXT, age_rating TEXT, banner_image TEXT, "
                "trailer_yt_id TEXT, country_of_origin TEXT, dub_status TEXT)"
            )
            mc.execute(
                "INSERT INTO anime_metadata VALUES ("
                "100, 'Alpha Saga', 'Alpha English', 'アルファ', 'https://cdn.myanimelist.net/a.jpg', 'TV', 'show', "
                "'FINISHED', 12, 1440, 8.7, 2024, 'SPRING', '2024-04-01', '2024-06-30', 'Action', 'MAPPA', "
                "'Clean slim synopsis.', 'PG-13', 'https://s4.anilist.co/b.jpg', 'ytABC', 'JP', 'COMPLETE')"
            )
            mc.execute(
                "CREATE TABLE external_ids ("
                "mal_id INTEGER PRIMARY KEY, mal_dub_id INTEGER, anilist_id INTEGER, kitsu_id INTEGER, "
                "anidb_id INTEGER, simkl_id INTEGER, thetvdb_id INTEGER, themoviedb_id INTEGER, imdb_id TEXT, "
                "trakt_id INTEGER, trakt_slug TEXT, syobocal_tid INTEGER, annict_id INTEGER, livechart_id INTEGER, "
                "anisearch_id INTEGER, anime_planet_id TEXT, animenewsnetwork_id INTEGER, animecountdown_id INTEGER)"
            )
            mc.execute(
                "INSERT INTO external_ids VALUES (100, 100, 1000, 2000, 3000, 4000, 5000, 6000, 'tt0000100', 7000, 'alpha', NULL, NULL, NULL, NULL, NULL, NULL, NULL)"
            )
            mc.execute("CREATE TABLE build_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            mc.executemany(
                "INSERT INTO build_meta VALUES (?, ?)",
                [('schema_version', '2.9'), ('synopsis_count', '1'), ('content_sha256', 'c' * 64)],
            )
            mc.commit()
            mc.close()

            db_mappings._SCHEMA_CACHE.clear()
            with patch.object(control, 'mappingDB', map_db), patch.object(control, 'metadataDB', slim_meta):
                info = database.get_metadata_db_info()
                self.assertEqual(info['schema_version'], '2.9')
                self.assertEqual(info['row_count'], 1)
                self.assertEqual(info['alias_count'], 0)
                self.assertEqual(info['external_id_count'], 1)
                self.assertEqual(info['synopsis_count'], 1)

                meta = database.get_offline_anime_metadata(100)
                self.assertEqual(meta['synopsis'], 'Clean slim synopsis.')
                self.assertEqual(meta['trakt_slug'], 'alpha')

                # Aliases still resolve cleanly from mappings.db
                aliases = database.get_mapping_aliases(100, limit=6)
                self.assertIn('Alpha English', aliases)
                self.assertIn('Alpha Saga', aliases)

                # Kodi ListItem batch enrichment works cleanly against slim v2.9
                items = [{'url': 'animes/100/', 'info': {'UniqueIDs': {'mal_id': '100'}, 'title': 'Alpha', 'plot': '', 'mpaa': ''}, 'image': {}}]
                database.enrich_kodi_items_from_metadata_db(items)
                self.assertEqual(items[0]['info']['mpaa'], 'PG-13')
                self.assertEqual(items[0]['info']['plot'], 'Clean slim synopsis.')


if __name__ == '__main__':
    unittest.main()
