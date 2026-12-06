"""Wave 2 coverage tests: scraper modules under resources/lib/pages/."""

import json
import types
import unittest
from unittest.mock import MagicMock, patch

from resources.lib.pages import Sources as PagesOrchestrator
from resources.lib.pages import animekai, animepahe, animetosho, bitsearch, easynews, gogoanime, hianime, nekobt, nyaa, piratebay, torrentio, watchnixtoons2
from resources.lib.ui import control


def _fake_response(status_code=200, text='', json_data=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.content = text.encode('utf-8') if isinstance(text, str) else text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


class TestWave2PagesMiscAndHoster(unittest.TestCase):
    def test_pages_init_apply_embed_skip(self):
        orch = PagesOrchestrator.__new__(PagesOrchestrator)
        sources = [
            {'release_title': 'ep1'},
            {'release_title': 'ep2', 'skip': {'intro': {'start': 10, 'end': 95}, 'outro': {'start': 1300, 'end': 1420}}},
        ]
        with patch.object(control, 'setInt') as mock_set_int:
            orch._apply_embed_skip('otaku', sources)
        self.assertEqual(mock_set_int.call_count, 4)
        mock_set_int.assert_any_call('otaku.skipintro.start', 10)
        mock_set_int.assert_any_call('otaku.skipintro.end', 95)
        mock_set_int.assert_any_call('otaku.skipoutro.start', 1300)
        mock_set_int.assert_any_call('otaku.skipoutro.end', 1420)

    def test_gogoanime_get_backup(self):
        with patch('resources.lib.pages.gogoanime.malsync.get_slugs', return_value=['https://gogoanime.me/category/show-slug']):
            res = gogoanime.get_backup(999, 'Gogoanime')
        self.assertEqual(res, {'show-slug': 'https://gogoanime.me/category/show-slug'})

        with patch('resources.lib.pages.gogoanime.malsync.get_slugs', return_value=[]):
            self.assertEqual(gogoanime.get_backup(999, 'Gogoanime'), {})

    def test_easynews_helpers(self):
        src = easynews.Sources()
        self.assertEqual(src._simplify_title('(Frieren)|(Sousou no Frieren)'), 'Frieren')
        self.assertEqual(src._simplify_title(''), '')

        with patch('resources.lib.pages.easynews.database.get_show', return_value={'kodi_meta': json.dumps({'year': 2023})}), \
             patch.object(src, '_resolve_target_year', return_value='2023'):
            self.assertEqual(src._movie_queries(1, ['Suzume', 'Suzume']), ['Suzume 2023'])

        with patch('resources.lib.pages.easynews.database.get_show', side_effect=RuntimeError('db')):
            self.assertEqual(src._movie_queries(1, ['Suzume']), ['Suzume'])

    def test_animepahe_session_helpers(self):
        src = animepahe.Sources()
        self.assertEqual(src._session_slug_from_animepahe_url('https://animepahe.pw/anime/uuid-1234'), 'uuid-1234')
        self.assertIsNone(src._session_slug_from_animepahe_url(''))

        with patch('resources.lib.pages.animepahe.malsync.get_slugs', return_value=['', '/a/6231', '//animepahe.com/a/99']), \
             patch('resources.lib.pages.animepahe.client.request', side_effect=['https://animepahe.pw/404', 'https://animepahe.pw/anime/slug-ok']):
            self.assertEqual(src._resolve_session_from_malsync(1), 'slug-ok')

        with patch('resources.lib.pages.animepahe.malsync.get_slugs', return_value=[]):
            self.assertIsNone(src._resolve_session_from_malsync(1))


class TestWave2TorrentAndApiScrapers(unittest.TestCase):
    def _sample_torrent(self, name='[SubsPlease] Show - 01 (1080p) [1234ABCD].mkv', h='a' * 40):
        return {
            'name': name,
            'hash': h,
            'magnet': f'magnet:?xt=urn:btih:{h}',
            'size': '1.2 GB',
            'byte_size': 1288490188,
            'downloads': 50,
            'seeders': 25,
            'debrid_provider': 'real_debrid',
        }

    def test_animetosho_process_movie(self):
        src = animetosho.Sources()
        cached = [self._sample_torrent('Show Movie (1080p)')]
        uncached = [self._sample_torrent('Show Movie (720p)', 'b' * 40)]
        with patch.object(src, '_fetch_search_content', return_value=object()), \
             patch.object(src, '_parse_content_entries', return_value=cached + uncached), \
             patch('resources.lib.pages.animetosho.source_utils.filter_sources', return_value=cached + uncached), \
             patch('resources.lib.pages.animetosho.Debrid.torrentCacheCheck', return_value=(cached, uncached)), \
             patch('resources.lib.pages.animetosho.control.getBool', return_value=True):
            res = src.process_animetosho_movie('https://animetosho.org', {'q': 'Show'}, 100)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]['provider'], 'animetosho')
        self.assertIn('uncached', res[1]['type'])

    def test_torrentio_movie_and_episode_paths(self):
        src = torrentio.Sources()
        with patch('resources.lib.pages.torrentio.control.getStringList', return_value=['nyaasi', 'yts']):
            cfg = src._build_config()
        self.assertEqual(cfg, 'providers=nyaasi,yts')

        streams = [
            {'title': '[SubsPlease] Show - 01 (1080p)\n👤 12 💾 1.4 GB ⚙️ nyaa', 'infoHash': 'c' * 40},
            {'title': 'NoHash', 'infoHash': ''},
        ]
        parsed = src._parse_stream_list({'streams': streams})
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]['seeders'], 12)
        self.assertEqual(parsed[0]['size'], '1.4 GB')

        resp = _fake_response(200, json_data={'streams': streams})
        src.imdb_id = 'tt1234567'
        with patch('resources.lib.pages.torrentio.database.get_mappings', return_value={'imdb_id': 'tt1234567'}), \
             patch('resources.lib.pages.torrentio.client.get', return_value=resp), \
             patch('resources.lib.pages.torrentio.source_utils.filter_sources', side_effect=lambda *a, **k: a[1]), \
             patch('resources.lib.pages.torrentio.Debrid.torrentCacheCheck', return_value=(parsed, [])), \
             patch('resources.lib.pages.torrentio.control.getBool', return_value=False):
            ep_res = src.process_torrentio_episodes(1, '1', '1', None)
            mv_res = src.get_movie_sources(1)
        self.assertEqual(len(ep_res), 1)
        self.assertEqual(ep_res[0]['provider'], 'Tio (nyaa)')
        self.assertEqual(len(mv_res['cached']), 1)

    def test_nekobt_helpers_and_movie_sources(self):
        src = nekobt.Sources()
        self.assertEqual(src._format_size(1024 * 1024), '1.00 MB')
        self.assertEqual(src._format_size('bad'), '0 B')

        ep_resp = _fake_response(200, json_data={'data': {'episodes': [{'id': 11, 'season': 1, 'episode': 2}]}})
        with patch('resources.lib.pages.nekobt.client.get', return_value=ep_resp):
            self.assertEqual(src._get_episode_ids(5, 1, 2), ['11'])

        api_item = {
            'title': 'Movie (1080p)',
            'infohash': 'd' * 40,
            'filesize': 2 * 1024 ** 3,
            'seeders': 10,
            'leechers': 1,
            'completed': 5,
        }
        src.media_id = 55
        with patch.object(src, '_search_torrents', return_value=[api_item]), \
             patch('resources.lib.pages.nekobt.source_utils.filter_sources', side_effect=lambda *a, **k: a[1]), \
             patch('resources.lib.pages.nekobt.Debrid.torrentCacheCheck', side_effect=lambda items, **kw: (items, [])), \
             patch('resources.lib.pages.nekobt.control.getBool', return_value=False):
            res = src.get_movie_sources(['Movie'], 7)
        self.assertEqual(len(res['cached']), 1)
        self.assertEqual(res['cached'][0]['provider'], 'nekobt')

    def test_nyaa_show_movie_and_parse_entry(self):
        src = nyaa.Sources()
        h = 'e' * 40
        html_doc = (
            '<div class="table-responsive"><table><tr class="success">'
            '<td class="text-center">cat</td>'
            '<td><a href="/view/1">v</a><a title="[SubsPlease] Show - 01 (1080p)">[SubsPlease] Show - 01 (1080p)</a></td>'
            f'<td class="text-center"><a href="magnet:?xt=urn:btih:{h}">m</a></td>'
            '<td class="text-center">1.4 GiB</td>'
            '<td class="text-center">2025-01-01</td>'
            '<td class="text-center">15</td>'
            '<td class="text-center">2</td>'
            '<td class="text-center">99</td>'
            '</tr></table></div>'
        )
        t_item = self._sample_torrent('[SubsPlease] Show - 01 (1080p)', h)
        t_item['_is_show_pack'] = True
        with patch.object(src, '_fetch_html', return_value=html_doc), \
             patch('resources.lib.pages.nyaa.source_utils.filter_sources', side_effect=lambda *a, **k: a[1]), \
             patch('resources.lib.pages.nyaa.Debrid.torrentCacheCheck', side_effect=lambda items, **kw: (items, [])), \
             patch('resources.lib.pages.nyaa.control.getBool', return_value=False):
            show_res = src.get_show_sources('Show', 1, '1', '1', None)
            mv_res = src.get_movie_sources('Show', 1)
        self.assertEqual(len(show_res), 1)
        self.assertEqual(len(mv_res['cached']), 1)

        # Also hit _parse_entry closure inside get_episode_sources
        with patch.object(src, '_fetch_and_filter_episodes', return_value=[t_item]), \
             patch('resources.lib.pages.nyaa.Debrid.torrentCacheCheck', return_value=([t_item], [])), \
             patch('resources.lib.pages.nyaa.control.getBool', return_value=False):
            ep_res = src.get_episode_sources('Show', 1, '1', '1', None, 'RELEASING')
        self.assertEqual(len(ep_res), 1)

    def test_bitsearch_and_piratebay_show_movie_and_process(self):
        t_item = self._sample_torrent('[SubsPlease] Show - 01 (1080p)', 'f' * 40)

        b_src = bitsearch.Sources()
        with patch.object(b_src, '_fetch_search_results', return_value=[t_item]), \
             patch('resources.lib.pages.bitsearch.source_utils.filter_sources', side_effect=lambda *a, **k: a[1]), \
             patch('resources.lib.pages.bitsearch.Debrid.torrentCacheCheck', side_effect=lambda items, **kw: (items, [])), \
             patch('resources.lib.pages.bitsearch.control.getBool', return_value=False):
            self.assertEqual(len(b_src.get_show_sources('Show', 1, '1', '1', None)), 1)
            self.assertEqual(len(b_src.get_movie_sources('Show', 1)['cached']), 1)
            self.assertEqual(len(b_src.process_bitsearch_episodes('Show', 1, '1', '1', None)), 1)
            self.assertEqual(len(b_src.process_bitsearch_movie('Show', 1)), 1)

        p_src = piratebay.Sources()
        with patch.object(p_src, '_fetch_apibay_results', return_value=[t_item]), \
             patch('resources.lib.pages.piratebay.source_utils.filter_sources', side_effect=lambda *a, **k: a[1]), \
             patch('resources.lib.pages.piratebay.Debrid.torrentCacheCheck', side_effect=lambda items, **kw: (items, [])), \
             patch('resources.lib.pages.piratebay.control.getBool', return_value=False):
            self.assertEqual(len(p_src.get_show_sources('Show', 1, '1', '1', None)), 1)
            self.assertEqual(len(p_src.get_movie_sources('Show', 1)['cached']), 1)
            self.assertEqual(len(p_src.process_piratebay_episodes('Show', 1, '1', '1', None)), 1)
            self.assertEqual(len(p_src.process_piratebay_movie('Show', 1)), 1)


class TestWave2EmbedScrapers(unittest.TestCase):
    def test_hianime_helpers_and_extract_server_source(self):
        src = hianime.Sources()
        with patch.object(src, '_get_request', return_value='{"ok": 1}'):
            self.assertEqual(src._get_json_request('https://hianime.to/ajax', {'id': 1}), {'ok': 1})

        # _build_tracks_subs
        subs = src._build_tracks_subs(
            [
                {'kind': 'captions', 'file': 'https://cdn.example/en.vtt', 'label': 'English'},
                {'kind': 'thumbnails', 'file': 'https://cdn.example/th.vtt', 'label': 'Thumb'},
            ],
            '',
            'https://megaplay.buzz/',
        )
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]['name'], 'English')

        # _proxy_playlist and _proxy_subtitle
        proxied_m3u8 = src._proxy_playlist('https://cdn.example/master.m3u8', 'https://proxy.example')
        proxied_sub = src._proxy_subtitle('https://cdn.example/sub.vtt', 'https://proxy.example')
        self.assertIn('https://proxy.example/proxy?url=', proxied_m3u8)
        self.assertIn('https://proxy.example/fetch?url=', proxied_sub)

        # _playlist_quality
        m3u8_body = '#EXTM3U\n#EXT-X-STREAM-INF:RESOLUTION=1920x1080\n1080.m3u8'
        with patch.object(src, '_get_request', return_value=m3u8_body):
            self.assertEqual(src._playlist_quality('https://cdn.example/master.m3u8', 'https://megaplay.buzz/'), 3)

        # _extract_server_source
        task = (
            'volt',
            'sub',
            {
                'sources': [{'file': 'https://cdn.example/master.m3u8'}],
                'tracks': [{'kind': 'captions', 'file': 'https://cdn.example/en.vtt', 'label': 'English'}],
                'intro': {'start': 5, 'end': 90},
                'outro': {'start': 1300, 'end': 1400},
            },
            {},
            'Show',
            1,
        )
        with patch.object(src, '_playlist_quality', return_value=2):
            out = src._extract_server_source(task)
        self.assertIsNotNone(out)
        self.assertEqual(out['quality'], 2)
        self.assertEqual(out['provider'], 'hianime')

    def test_animekai_helpers_and_process_server(self):
        src = animekai.Sources()
        with patch.object(src, '_get_request', return_value='<script id="syncData">{"anime_id": "ani42"}</script>'):
            self.assertEqual(src._get_ani_id('show-1'), 'ani42')

        # _encode_token, _decode_kai, _decode_mega
        enc_resp = _fake_response(200, json_data={'status': 200, 'result': 'TOK_ENC'})
        enc_resp.ok = True
        dec_kai = _fake_response(200, json_data={'status': 200, 'result': {'url': 'https://mega.example/e/1'}})
        dec_kai.ok = True
        dec_mega = _fake_response(200, json_data={'status': 200, 'result': {'sources': [{'file': 'https://cdn.example/v.m3u8'}], 'tracks': []}})
        dec_mega.ok = True
        with patch('resources.lib.pages.animekai.client.get', return_value=enc_resp), \
             patch('resources.lib.pages.animekai.client.post', side_effect=[dec_kai, dec_mega]):
            self.assertEqual(src._encode_token('ani42'), 'TOK_ENC')
            self.assertEqual(src._decode_kai('cipher'), {'url': 'https://mega.example/e/1'})
            self.assertEqual(src._decode_mega('cipher2')['sources'][0]['file'], 'https://cdn.example/v.m3u8')

        with patch.object(src, '_encode_token', return_value='TOK'), \
             patch.object(src, '_get_request', side_effect=[
                 json.dumps({'result': '<div class="eplist"><a num="1" token="ep_tok"></a></div>'}),
                 json.dumps({'result': '<div class="server-items" data-id="sub"><span class="server" data-lid="srv1" data-sid="1" data-eid="e1">MegaUp</span></div>'}),
                 json.dumps({'result': 'encrypted_embed'}),
             ]), \
             patch.object(src, '_decode_kai', return_value={'url': 'https://mega.example/e/1', 'skip': {'intro': [10, 90]}}), \
             patch.object(src, '_decode_mega', return_value={'sources': [{'file': 'https://cdn.example/v.m3u8'}], 'tracks': [{'kind': 'captions', 'file': 'https://cdn.example/s.vtt', 'label': 'English'}]}):
            ep_tok = src._get_episode_token('ani42', 1)
            self.assertEqual(ep_tok, 'ep_tok')
            servers = src._get_servers('ep_tok')
            self.assertIn('sub', servers)
            built = src._resolve_and_build_source({'link_id': 'srv1', 'name': 'MegaUp'}, 'Show', 1, 'sub')
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0]['provider'], 'animekai')

        # Exercise get_sources + inner process_server
        with patch('resources.lib.pages.animekai.database.get_show', return_value={'kodi_meta': json.dumps({'name': 'Show', 'title': 'Show'})}), \
             patch.object(src, '_search_anime', return_value='/watch/show-1'), \
             patch.object(src, '_get_ani_id', return_value='ani42'), \
             patch.object(src, '_get_episode_token', return_value='ep_tok'), \
             patch.object(src, '_get_servers', return_value={'sub': [{'link_id': 'srv1', 'name': 'MegaUp'}]}), \
             patch.object(src, '_resolve_and_build_source', return_value=built):
            sources = src.get_sources(1, 1)
        self.assertEqual(len(sources), 1)


class TestWave2WatchNixtoons2(unittest.TestCase):
    def setUp(self):
        self.src = watchnixtoons2.Sources()
        self.src.request_delay = 0.0

    def test_session_title_and_lang_helpers(self):
        s1 = self.src._get_wco_session()
        s2 = self.src._get_wco_session()
        self.assertIs(s1, s2)

        self.assertFalse(self.src._episode_langs_complete({2: {}}))
        self.assertTrue(self.src._episode_langs_complete({2: {}, 3: {}}))

        self.assertEqual(self.src._clean_title('Show (2024) [TV]: Arc'), 'Show')
        self.assertTrue(self.src._is_dub_episode({'title': 'Episode 1 English Dubbed', 'series_title': 'Show'}))
        self.assertFalse(self.src._is_dub_episode({'title': 'Episode 1 English Subbed', 'series_title': 'Show'}))
        self.assertEqual(self.src._episode_lang_key({'title': 'Episode 1 English Dubbed'}), 3)
        self.assertEqual(self.src._parse_episode_range('1-13'), (1, 13))
        self.assertIsNone(self.src._parse_episode_range('bad'))

        self.assertEqual(self.src._episode_season_in_title('Season 2 Episode 4'), 2)
        self.assertTrue(self.src._is_bonus_or_crossover_episode('B.King Episode 17'))
        self.assertFalse(self.src._is_bonus_or_crossover_episode('Season 2 Episode 17'))

    def test_make_request_and_redirect_follow(self):
        fake_sess = MagicMock()
        fake_sess.get.return_value = _fake_response(200, '<html>ok</html>')
        fake_sess.post.return_value = _fake_response(200, '<html>post</html>')
        self.src._thread_local.wco_session = fake_sess

        with patch('resources.lib.pages.watchnixtoons2.control.getBool', return_value=True):
            r1 = self.src._make_request('https://www.wcostream.tv/ep1')
            r2 = self.src._make_request('https://www.wcostream.tv/ep1')  # cached
            r3 = self.src._make_request('https://www.wcostream.tv/search', method='POST', json_data={'a': 1})
        self.assertEqual(r1, '<html>ok</html>')
        self.assertEqual(r2, '<html>ok</html>')
        self.assertEqual(r3, '<html>post</html>')
        self.assertEqual(fake_sess.get.call_count, 1)

        with patch('resources.lib.pages.watchnixtoons2.client.request', side_effect=[
            ('', '302', {'Location': '/cdn/video.mp4'}, {}, {}, 'https://cdn.example/redir'),
            ('', '200', {}, {}, {}, 'https://cdn.example/cdn/video.mp4'),
        ]), patch('resources.lib.pages.watchnixtoons2.control.getBool', return_value=True):
            resolved = self.src._follow_redirect_url('https://cdn.example/redir', 'https://embed.wcostream.com/')
        self.assertEqual(resolved, 'https://cdn.example/cdn/video.mp4')

    def test_player_html_and_stream_extractors(self):
        with patch.object(self.src, '_prepare_embed_player_url', return_value='https://embed.wcostream.com/inc/embed/1'), \
             patch.object(self.src, '_make_request', return_value='<source src="https://cdn.example/v.m3u8">'):
            html_out, url_out = self.src._fetch_player_html('https://embed.wcostream.com/inc/embed/1', 'https://wco/ep1')
        self.assertIn('v.m3u8', html_out)
        self.assertEqual(url_out, 'https://embed.wcostream.com/inc/embed/1')

        with patch.object(self.src, '_follow_redirect_url', side_effect=lambda u, r: u):
            # API sources
            api_html = '$.getJSON("/inc/embed/getvidlink.php?v=abc"'
            api_json = json.dumps({'server': 'https://s1.wco', 'enc': 'e1', 'hd': 'h1', 'fhd': 'f1', 'cdn': 'https://cdn.wco'})
            with patch.object(self.src, '_api_source_candidates', return_value=['https://embed.wcostream.com/inc/embed/getvidlink.php?v=abc']), \
                 patch.object(self.src, '_make_request', return_value=api_json):
                api_sources = self.src._extract_streams_from_player_html(api_html, 'https://embed.wcostream.com/', 'Show', 'SUB', 2)
            self.assertEqual(len(api_sources), 4)

            # M3U8 + JWPlayer
            m3u8_sources = self.src._extract_m3u8_sources_from_html('getRedirectedUrl("https://cdn.wco/p.m3u8")', 'https://embed/', 'Show', 'SUB', 2)
            self.assertEqual(len(m3u8_sources), 1)
            jw_sources = self.src._extract_jwplayer_sources_from_html('sources: [{file: "https://cdn.wco/1080.mp4", label: "1080p"}]', 'https://embed/', 'Show', 'DUB', 3)
            self.assertEqual(jw_sources[0]['quality'], 3)

            # Premium workaround + advanced + iframe + _extract_episode_sources
            ep_html = '<a href="/playlist-cat-jw/123">p</a><iframe src="https://embed.wcostream.com/inc/embed/1"></iframe>'
            with patch.object(self.src, '_make_request', side_effect=[ep_html, '<rss><link>https://cdn.wco/prem.mp4</link></rss>']), \
                 patch.object(self.src, '_find_embed_url', return_value=('https://embed.wcostream.com/inc/embed/1', True)), \
                 patch.object(self.src, '_fetch_player_html', return_value=('<source src="https://cdn.wco/sub.m3u8">', 'https://embed.wcostream.com/inc/embed/1')):
                res_tuple = self.src._extract_episode_sources({'title': 'Episode 1 English Subbed', 'url': 'https://wco/ep1'})
            self.assertIsNotNone(res_tuple)
            self.assertEqual(res_tuple[1], 2)
            self.assertGreaterEqual(len(res_tuple[0]), 2)

            with patch.object(self.src, '_find_embed_url', return_value=('https://embed.wcostream.com/inc/embed/1', True)), \
                 patch.object(self.src, '_fetch_player_html', return_value=('<source src="https://cdn.wco/sub.m3u8">', 'https://embed.wcostream.com/inc/embed/1')):
                iframe_res = self.src._extract_iframe_sources(ep_html, 'SUB', 2, {'url': 'https://wco/ep1', 'title': 'Ep 1'})
            self.assertEqual(len(iframe_res), 1)

    def test_search_series_episodes_and_matching(self):
        q, t = self.src.truncate_search_query('A Very Long Anime Title That Exceeds Forty Characters Easily', max_length=25)
        self.assertLessEqual(len(q), 25)
        self.assertTrue(t)

        search_html = '<div class="cerceve"><div class="aramadabaslik"><a href="/anime/show-sub" title="Show">Show</a></div></div>'
        ep_html = '<a href="/show-episode-1-english-subbed" title="Episode 1 English Subbed">Episode 1 English Subbed</a>'
        with patch.object(self.src, '_make_request', side_effect=[search_html, ep_html, search_html, ep_html]):
            series = self.src.search_series('Show')
            self.assertEqual(len(series), 1)
            eps = self.src.get_episodes_from_series(series[0]['url'])
            self.assertEqual(len(eps), 1)

            picked = self.src._search_and_get_episode('Show', 1, 1, 'SUB')
            self.assertIsNotNone(picked)

        found = {}
        self.src._merge_episode_results(found, [
            {'title': 'Episode 1 English Subbed', 'series_title': 'Show', 'priority': 2},
            {'title': 'Episode 1 English Subbed', 'series_title': 'Show', 'priority': 3},
            {'title': 'Episode 1 English Dubbed', 'series_title': 'Show', 'priority': 1},
        ], 'english')
        self.assertEqual(len(found), 2)
        self.assertTrue(self.src._is_better_episode({'title': 'Episode 1', 'priority': 1}, {'title': 'Episode 1', 'priority': 2}))
