"""
Unit tests for v6.4.2 fixes (Review #24 + C-39..C-48 + Wave 3a polish).
"""

import json
import os
import sys
import time
import types
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
_ADDON_ROOT = _REPO_ROOT
_CTX_ROOT = os.path.join(os.path.dirname(_REPO_ROOT), 'context.kanso')
for _p in (_REPO_ROOT, _ADDON_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tests.conftest  # noqa: E402, F401
from resources.lib.ui import client, control, database_sync, domains, player  # noqa: E402
from resources.lib.routes import playback  # noqa: E402


class TestV642Hardening(unittest.TestCase):

    def setUp(self):
        control.playerWindow.clearProperty('kanso.preResolved_url')
        control.playerWindow.clearProperty('kanso.preResolved_malId')
        control.playerWindow.clearProperty('kanso.preResolved_episode')
        control.playerWindow.clearProperty('kanso.preResolved_data')
        control.playerWindow.clearProperty('kanso.active_source_is_dub')

    def test_c45_preresolved_handoff_skips_probe_within_30m_and_reprobes_after_30m(self):
        pr_data = {
            'url': 'https://cdn.example/master.m3u8',
            'headers': {},
            'source': {'provider': 'hianime', 'type': 'direct', 'info': ['megaplay DUB'], 'lang': 3},
            'sub': [],
            'resolved_at': time.time() - 360,  # 6 minutes old (normal 70%->PlayNext gap)
        }
        control.playerWindow.setProperty('kanso.preResolved_url', pr_data['url'])
        control.playerWindow.setProperty('kanso.preResolved_malId', '51711')
        control.playerWindow.setProperty('kanso.preResolved_episode', '2')
        control.playerWindow.setProperty('kanso.preResolved_data', json.dumps(pr_data))

        with patch('resources.lib.windows.resolver.Resolver.prefetch_play_link') as mock_probe, \
             patch('resources.lib.ui.player.WatchlistPlayer.handle_player'), \
             patch('resources.lib.ui.control.getBool', side_effect=lambda k, default=False: True if k == 'smartplay.preresolve' else default), \
             patch('resources.lib.ui.control.HANDLE', 1), \
             patch('resources.lib.ui.control.exit_code'), \
             patch('xbmcplugin.setResolvedUrl'):
            hit = playback._try_preresolved_handoff('51711', '2', {}, None)
        self.assertTrue(hit)
        mock_probe.assert_not_called()
        self.assertEqual(control.playerWindow.getProperty('kanso.active_source_is_dub'), 'true')

        # Now simulate >30 min stale pre-resolved URL that fails re-probe -> falls back cleanly
        pr_data['resolved_at'] = time.time() - 2400
        control.playerWindow.setProperty('kanso.preResolved_url', pr_data['url'])
        control.playerWindow.setProperty('kanso.preResolved_malId', '51711')
        control.playerWindow.setProperty('kanso.preResolved_episode', '5')
        control.playerWindow.setProperty('kanso.preResolved_data', json.dumps(pr_data))
        with patch('resources.lib.ui.control.getBool', side_effect=lambda k, default=False: True if k == 'smartplay.preresolve' else default), \
             patch('resources.lib.windows.resolver.Resolver.prefetch_play_link', return_value=None) as mock_probe2:
            hit2 = playback._try_preresolved_handoff('51711', '5', {}, None)
        self.assertFalse(hit2)
        mock_probe2.assert_called_once()

    def test_c45_player_onplaybackerror_triggers_startup_failover(self):
        p = player.WatchlistPlayer()
        p.mal_id = 51711
        p.episode = 5
        p.total_time = 0
        p.current_time = 0
        p._user_stopped_or_errored = False
        p._failover_triggered = False
        with patch.object(p, '_attempt_midstream_failover', return_value=True) as mock_failover:
            p.onPlayBackError()
        mock_failover.assert_called_once_with('startup_error')

    def test_c48_single_track_und_audio_uses_dub_hint(self):
        p = player.WatchlistPlayer()
        p.preferred_audio = 1
        p.preferred_subtitle_setting = 1
        p.preferred_subtitle_keyword = 4
        p.preferred_subtitle_type = 0
        p._series_audio_override = False
        p._series_sub_override = False
        p._series_sub_mode_override = False
        control.playerWindow.setProperty('kanso.active_source_is_dub', 'true')

        with patch.object(control, 'getBool', side_effect=lambda k, default=False: {
            'general.kodi_language': False,
            'general.subtitles.keyword': True,
            'general.subtitles.type': False,
            'general.dubsubtitles': False,
            'subtitles.enabled': True,
            'subtitles.auto_search': True,
            'subtitles.prefer_forced': False,
        }.get(k, default)), \
             patch.object(p, '_query_player_streams', return_value=([{'index': 0, 'language': 'und', 'name': ''}], [{'index': 0, 'language': 'eng', 'name': 'English'}])), \
             patch.object(p, 'setAudioStream'), \
             patch.object(p, 'setSubtitleStream'), \
             patch.object(p, 'showSubtitles') as mock_show, \
             patch.object(p, '_trigger_auto_subtitle_download') as mock_dl:
            p.setup_audio_and_subtitles()
        mock_dl.assert_not_called()
        mock_show.assert_called_once_with(False)

    def test_c47_database_sync_merges_new_hianime_embed_servers(self):
        stored = ['vidstreaming', 'megacloud']
        with patch.object(database_sync.control, 'getStringList', return_value=list(stored)), \
             patch.object(database_sync.control, 'setStringList') as mock_set, \
             patch.object(database_sync.control, 'getBool', return_value=False), \
             patch.object(database_sync.SyncDatabase, '_create_all_tables'), \
             patch.object(database_sync.SyncDatabase, 'refresh_activites'), \
             patch.object(database_sync.SyncDatabase, '_migrate_database'):
            sd = database_sync.SyncDatabase.__new__(database_sync.SyncDatabase)
            sd.activites = {'otaku_version': '1.0.14'}
            sd.last_meta_update = database_sync.SyncDatabase.SCHEMA_VERSION
            sd.check_database_version()
        embed_calls = [c[0][1] for c in mock_set.call_args_list if c[0][0] == 'embed.config']
        self.assertTrue(embed_calls)
        merged = embed_calls[-1]
        for srv in ('ryu', 'volt', 'ayame'):
            self.assertIn(srv, merged)
        self.assertIn('vidstreaming', merged)

    def test_c43_client_jpost_preserves_json_content_type_on_cf_retry(self):
        seen_requests = []

        class _FakeResp:
            status = 200
            code = 200
            headers = {}
            def info(self):
                return self.headers
            def read(self):
                return b'{"ok":true}'
            def close(self):
                pass

        import urllib.error
        import io
        cf_err = urllib.error.HTTPError(
            'https://example.test/api',
            403,
            'Forbidden',
            {'Server': 'cloudflare', 'cf-mitigated': 'challenge'},
            io.BytesIO(b'Just a moment...'),
        )

        def _fake_open(req, timeout=None):
            seen_requests.append((req.data, dict(req.header_items())))
            if len(seen_requests) == 1:
                raise cf_err
            return _FakeResp()

        fake_opener = MagicMock()
        fake_opener.open.side_effect = _fake_open

        with patch('urllib.request.build_opener', return_value=fake_opener), \
             patch.object(client.control, 'getBool', side_effect=lambda k, default=False: True if k == 'fs_enable' else default), \
             patch.object(client.cfcookie, 'get', return_value=('cf_clearance=abc', 'TestUA/1.0')):
            res = client.request('https://example.test/api', post={'hello': 'world'}, jpost=True, use_session=False)

        self.assertEqual(res, b'{"ok":true}')
        self.assertEqual(len(seen_requests), 2)
        retry_body, retry_headers = seen_requests[1]
        self.assertEqual(retry_body, b'{"hello": "world"}')
        lower_hdrs = {k.lower(): v for k, v in retry_headers.items()}
        self.assertEqual(lower_hdrs.get('content-type'), 'application/json')

    def test_c41_process_context_and_context_addon_scripts(self):
        with patch.object(control.settings, 'getBool', return_value=True):
            control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.markedasunwatched'), 'true')
        self.assertEqual(control.homeWindow.getProperty('context.kanso.seriesprofile'), 'true')

        import importlib.util
        ctx_path = os.path.join(_CTX_ROOT, 'default.py')
        spec = importlib.util.spec_from_file_location('ctx_default_test', ctx_path)
        ctx_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ctx_mod)

        fake_item = MagicMock()
        fake_item.getPath.return_value = 'plugin://plugin.video.kanso/play/51711/6?auto_resume=1'
        vinfo = MagicMock()
        vinfo.getTitle.return_value = 'Ep 6'
        vinfo.getMediaType.return_value = 'episode'
        vinfo.getTVShowTitle.return_value = ''
        vinfo.getPlot.return_value = ''
        vinfo.getYear.return_value = 0
        vinfo.getPremieredAsW3C.return_value = ''
        vinfo.getSeason.return_value = 1
        vinfo.getEpisode.return_value = 6
        vinfo.getFirstAiredAsW3C.return_value = ''
        vinfo.getRating.return_value = 0
        vinfo.getResumeTime.return_value = 0
        vinfo.getUniqueIDs.return_value = {'mal_id': '51711'}
        fake_item.getVideoInfoTag.return_value = vinfo
        fake_item.getArt.return_value = ''
        fake_item.getProperty.return_value = ''

        executed = []
        with patch.object(sys, 'argv', ['default.py', 'rescrape']), \
             patch.object(sys, 'listitem', fake_item, create=True), \
             patch.object(ctx_mod.xbmc, 'executebuiltin', side_effect=executed.append):
            ctx_mod.main()
        self.assertEqual(len(executed), 1)
        self.assertIn('auto_resume=1', executed[0])
        self.assertIn('rescrape=true', executed[0])

        # Logout slices first path segment only
        fake_item.getPath.return_value = 'plugin://plugin.video.kanso/watchlist/anilist/CURRENT'
        executed.clear()
        with patch.object(sys, 'argv', ['default.py', 'logout']), \
             patch.object(sys, 'listitem', fake_item, create=True), \
             patch.object(ctx_mod.xbmc, 'executebuiltin', side_effect=executed.append):
            ctx_mod.main()
        self.assertEqual(executed, ['RunPlugin(plugin://plugin.video.kanso/watchlist_logout/anilist)'])

    def test_c42_search_filter_non_folder_and_scene_jump_guide(self):
        from resources.lib.routes import discover as discover_routes
        from resources.lib.routes import tools as tools_routes
        from resources.lib import Main
        drawn_hub = []
        drawn_list = []
        fake_browser = MagicMock()
        fake_browser.get_year_season_browse.return_value = []
        with patch('resources.lib.MetaBrowser._get_browser', return_value=fake_browser), \
             patch.object(discover_routes.database, 'get_mapping_season_counts', return_value={'total': 1, 'all_total': 1, 'seasons': [('WINTER', 1)], 'formats': []}), \
             patch.object(discover_routes.database, 'browse_mappings_by_year_season', return_value=([{'mal_id': 1, 'mal_title': 'Test'}], False)), \
             patch.object(discover_routes.utils, 'allocate_offline_mapping_items', return_value=[{'name': 'Test', 'url': 'animes/1/', 'isfolder': True}]), \
             patch.object(discover_routes.control, 'draw_items', side_effect=lambda items, *a: (drawn_hub if not drawn_hub else drawn_list).extend(items)):
            discover_routes.BROWSE_YEAR_SEASON('2025', {})
            discover_routes.BROWSE_YEAR_SEASON('2025/WINTER', {})
        # Year Hub menu keeps non-folder [Sort: ...] action control, while the anime list itself has ONLY anime items
        self.assertTrue(drawn_hub)
        self.assertFalse(drawn_hub[0]['isfolder'])
        self.assertEqual(len(drawn_list), 1)
        self.assertEqual(drawn_list[0]['url'], 'animes/1/')

        tool_urls = [u for _, u, _, _ in Main.get_menu_items('tools')]
        self.assertEqual(
            tool_urls,
            [
                'settings',
                'open_service_settings',
                'open_subtitle_service_settings',
                'open_scraper_service_settings',
                'diagnostics_hub',
                'change_log',
                'sort_select',
                'source_filter',
                'my_cloud',
                'download_manager',
                'setup_wizard',
            ],
        )
        # Removed items (Browse by Year & Season, Jump to Scene / Keymap Guide, Main Menu Items) stay excluded from Tools
        for removed in ('browse_year_season', 'scene_jump_guide', 'menu_order'):
            self.assertNotIn(removed, tool_urls)
        search_items = Main.get_menu_items('search')
        search_urls = [u for _, u, _, _ in search_items]
        self.assertEqual(search_urls, ['search_history_anime', 'search_history_movie', 'search_history_tv_show'])
        main_urls = [u for _, u, _, _ in Main.get_menu_items('main')]
        self.assertIn('browse_year_season', main_urls)
        self.assertIn('discover', main_urls)
        # Legacy & moved routes remain directly registered in router
        from resources.lib.ui.router import ROUTES
        registered = {r.path for r in ROUTES}
        for moved in ('watchlist_drift_auditor', 'watchlist_telemetry', 'backup_settings', 'restore_settings', 'scraper_stats', 'database_stats', 'scene_jump_guide', 'menu_order'):
            self.assertIn(moved, registered)

        with patch('xbmc.Player.isPlayingVideo', return_value=False), \
             patch.object(tools_routes.control, 'textviewer_dialog') as mock_tv, \
             patch.object(tools_routes.control, 'exit_code'):
            tools_routes.SCENE_JUMP_GUIDE('', {})
        mock_tv.assert_called_once()

    def test_wave3a_opensubtitles_401_clears_token_and_animekai_rejects_mismatch(self):
        from resources.lib.subtitles.services import opensubtitles
        from resources.lib.subtitles.models import VideoMeta
        opensubtitles._token_cache = {'token': 'stale-jwt', 'expires_at': time.time() + 3600}
        resp_401 = MagicMock(status_code=401)
        with patch('resources.lib.ui.client.get', return_value=resp_401):
            res = opensubtitles.OpenSubtitlesService.search(VideoMeta(title='Test'), {})
        self.assertEqual(res, [])
        self.assertEqual(opensubtitles._token_cache, {})

        from resources.lib.pages import animekai
        ak = animekai.Sources()
        html_body = '<a class="aitem" href="/watch/completely-wrong-show"><h6 class="title" data-jp="Wrong">Completely Wrong Show</h6></a>'
        fake_json = json.dumps({'result': {'html': html_body}})
        with patch.object(ak, '_get_request', return_value=fake_json):
            slug = ak._search_anime('The Iceblade Sorcerer Shall Rule the World', {}, mal_id=51711)
        self.assertIsNone(slug)

    def test_resolve_trakt_season_episode_handles_multi_season_and_split_cour_tvdb_rules(self):
        from resources.lib.ui import player
        rules = [
            {'season': 1, 'range_start': 1, 'range_end': 8, 'ep_start': 1},
            {'season': 2, 'range_start': 1, 'range_end': 22, 'ep_start': 9},
            {'season': 3, 'range_start': 13, 'range_end': 24, 'ep_start': 31},
        ]
        with patch.object(player.database, 'get_mappings', return_value={'thetvdb_season': 'a'}), \
             patch.object(player.database, 'get_tvdb_rules', return_value=rules):
            self.assertEqual(player.resolve_trakt_season_episode(21, episode=5), (1, 5))
            self.assertEqual(player.resolve_trakt_season_episode(21, episode=10), (2, 2))
            self.assertEqual(player.resolve_trakt_season_episode(21, episode=31), (3, 13))

    def test_v27_metadata_db_aliases_trakt_slug_and_fallback_url(self):
        import sqlite3
        import tempfile
        import service
        from resources.lib.ui import database, player
        self.assertIn('Kanso-Project/database.anime.kanso', service.MAPPINGS_FALLBACK_URL)

        with patch.object(player.database, 'get_mappings', return_value={'trakt_id': 30857, 'trakt_slug': 'cowboy-bebop', 'imdb_id': 'tt0213338'}), \
             patch.object(player.database, 'get_unique_ids', return_value={}):
            ids = player.build_trakt_ids(1, fetch_remote=False)
        self.assertEqual(ids['trakt'], 30857)
        self.assertEqual(ids['slug'], 'cowboy-bebop')

        with tempfile.TemporaryDirectory() as tmp:
            meta_db = os.path.join(tmp, 'anime_metadata.db')
            conn = sqlite3.connect(meta_db)
            conn.execute('CREATE TABLE anime_metadata (mal_id INTEGER PRIMARY KEY, mal_title TEXT, title_english TEXT)')
            conn.execute('CREATE TABLE anime_aliases (mal_id INTEGER NOT NULL, alias TEXT NOT NULL, alias_norm TEXT NOT NULL, source_type TEXT NOT NULL)')
            conn.execute('INSERT INTO anime_metadata VALUES (1, "Cowboy Bebop", "Cowboy Bebop")')
            conn.execute('INSERT INTO anime_aliases VALUES (1, "Kauboi Bibappu", "kauboi bibappu", "romaji")')
            conn.commit()
            conn.close()
            try:
                with patch.object(database.control, 'metadataDB', meta_db), \
                     patch.object(database.control, 'mappingDB', os.path.join(tmp, 'missing_mappings.db')):
                    aliases = database.get_mapping_aliases(1, limit=5)
                self.assertIn('Cowboy Bebop', aliases)
                self.assertIn('Kauboi Bibappu', aliases)
            finally:
                database.close_all_connections(meta_db)


if __name__ == '__main__':
    unittest.main()
