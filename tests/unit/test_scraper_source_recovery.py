# -*- coding: utf-8 -*-
"""Regression tests for scraper source recovery, ID-based relevance gating, and load-failure-only fallbacks."""

import unittest
from unittest.mock import MagicMock, patch

from resources.lib.pages import Sources, gogoanime, hianime, scraper_bridge
from resources.lib.ui import control, database, domains, player, source_utils


class TestScraperSourceRecovery(unittest.TestCase):
    def setUp(self):
        domains.clear_mirror_failures()
        hianime._ANIME_ID_CACHE.clear()
        control.setSetting('general.fileFilter', '0')
        control.settings.setInt('general.minResolution', 0)
        control.settings.setInt('general.maxResolution', 10)
        control.settings.setInt('general.source', 0)

    def tearDown(self):
        domains.clear_mirror_failures()
        hianime._ANIME_ID_CACHE.clear()

    def test_sort_sources_preserves_id_based_providers_and_drops_text_derivatives(self):
        """ID-based providers (seadex, tsukihime, Tio) survive relevance<=40 while text derivatives drop."""
        torrents = [
            {
                'release_title': '[Salieri] Sword Art Online - 01',
                'hash': 'h_exact',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'size': '1.0 GB',
                'byte_size': 1_000_000_000,
                'seeders': 20,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[Raizel] Sword Art Online + Offline (BD 1080p Dual Audio 10-bit FLAC)',
                'hash': 'h_tsukihime',
                'quality': 3,
                'type': 'torrent',
                'provider': 'tsukihime',
                'size': '1.2 GB',
                'byte_size': 1_200_000_000,
                'seeders': 10,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[ShaqSalazar] Sword Art Online - Collection 1 [Dual Audio]',
                'hash': 'h_tio',
                'quality': 3,
                'type': 'torrent',
                'provider': 'Tio (NyaaSi)',
                'size': '1.1 GB',
                'byte_size': 1_100_000_000,
                'seeders': 15,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[sam] Sword Art Online Plus Extras [BD 1080p FLAC] [Dual Audio]',
                'hash': 'h_seadex',
                'quality': 3,
                'type': 'torrent',
                'provider': 'seadex',
                'size': '1.3 GB',
                'byte_size': 1_300_000_000,
                'seeders': 5,
                'lang': 1,
                'info': ['SEADEX', 'BEST', 'DUAL-AUDIO'],
            },
            {
                'release_title': '[SubsPlease] Sword Art Online Alternative: Gun Gale Online - 01 [1080p]',
                'hash': 'h_deriv',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'size': '1.4 GB',
                'byte_size': 1_400_000_000,
                'seeders': 99,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
        ]

        result = Sources.sortSources(
            torrent_list=torrents,
            hoster_list=[],
            embed_list=[],
            cloud_files=[],
            local_files=[],
            media_type='show',
            duration=24,
            show_title='Sword Art Online',
        )
        kept_hashes = [s['hash'] for s in result]
        self.assertEqual(kept_hashes[0], 'h_exact')
        self.assertIn('h_tsukihime', kept_hashes)
        self.assertIn('h_tio', kept_hashes)
        self.assertIn('h_seadex', kept_hashes)
        self.assertNotIn('h_deriv', kept_hashes)

    def test_sort_sources_uses_show_meta_aliases_even_with_meta_ids(self):
        """show_meta name/ename/title_romaji aliases are included even when meta_ids JSON is present."""
        torrents = [
            {
                'release_title': '[GetItTwisted] Bodacious Space Pirates S01 [1080p Dual Audio]',
                'hash': 'h_en',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'size': '1.0 GB',
                'byte_size': 1_000_000_000,
                'seeders': 10,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[Doki] Mouretsu Pirates - 01 [1080p Dual Audio]',
                'hash': 'h_romaji',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'size': '1.0 GB',
                'byte_size': 1_000_000_000,
                'seeders': 12,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
        ]
        fake_meta = {
            'meta_ids': '{"mal_title": "Bodacious Space Pirates"}',
            'name': 'Mouretsu Pirates',
            'ename': 'Bodacious Space Pirates',
        }
        with patch('resources.lib.pages.database.get_show', return_value=None), \
             patch('resources.lib.pages.database.get_show_meta', return_value=fake_meta), \
             patch('resources.lib.pages.database.get_mapping_aliases', return_value=[]), \
             patch('resources.lib.pages.database.get_anilist_enrichment_batch', return_value={}), \
             patch('resources.lib.pages.database.get_mappings', return_value={}), \
             patch('resources.lib.pages.database.get_series_override', return_value=None):
            result = Sources.sortSources(
                torrent_list=torrents,
                hoster_list=[],
                embed_list=[],
                cloud_files=[],
                local_files=[],
                media_type='show',
                duration=24,
                mal_id=8917,
                show_title='Bodacious Space Pirates',
            )
        kept = {s['hash']: s.get('relevance', 0) for s in result}
        self.assertIn('h_en', kept)
        self.assertIn('h_romaji', kept)
        self.assertGreaterEqual(kept['h_romaji'], 115)

    def test_isolate_and_score_s1_multiseason_packs_and_revisions(self):
        """Multi-season packs covering S1, 01-25v2, v2, Blu-Ray Rip, and Eng Dub pass while sequels/derivatives fail."""
        sao_valid = [
            '[Anime Time] Sword Art Online (S01+S02+S03+S04+Alternative+Movies+Specials+OVAs) [BD]',
            '[Tenrai-Sensei] Sword Art Online S1+S2+S3+S4+Movies+OVAs [BD][1080p][HEVC 10bit x265]',
            '[bonkai77] Sword Art Online (S01+S02+SP) [BD-1080p] [DUAL-AUDIO]',
            '[UDF] Sword Art Online S1 & S2 (BDRip 1080p x264 FLACx2) [dual-audio]',
            '[anime4life.] Sword Art Online S1,S2+Extra Edition (BDRip 1080p AC3) Dual Audio',
            '[NoobSubs] Sword Art Online 01-25v2 (720p Blu-ray eng dub MP4)',
            'Sword Art Online (High Quality)(Dual Audio) [1080p] Blu-Ray Rip',
        ]
        for title in sao_valid:
            score = source_utils.score_title_candidate('Sword Art Online', title, aliases=['Sword Art Online'])
            self.assertGreaterEqual(
                score, 110, f"Expected >=110 for {title!r}, got {score} (iso={source_utils.isolate_show_title(title)!r})"
            )

        bsp_valid = [
            '[Exiled-Destiny] Bodacious Space Pirates v2 [Dual Audio]',
            '[LtN] Bodacious Space Pirates Eng Dub [360p]',
        ]
        for title in bsp_valid:
            score = source_utils.score_title_candidate('Bodacious Space Pirates', title, aliases=['Mouretsu Pirates'])
            self.assertGreaterEqual(
                score, 110, f"Expected >=110 for {title!r}, got {score} (iso={source_utils.isolate_show_title(title)!r})"
            )

        # Negative controls must remain <= 40
        self.assertEqual(source_utils.score_title_candidate('Monster', 'Monster S2 - 01 [1080p]'), 0)
        self.assertLessEqual(source_utils.score_title_candidate('Monster', 'Re:Monster - 01 [1080p]'), 40)
        self.assertLessEqual(source_utils.score_title_candidate('Monster', 'Monster Musume - 01 [1080p]'), 40)
        self.assertLessEqual(
            source_utils.score_title_candidate('Blood Lad', '[Thomku] Blood Lad - OVA [x264 720p BD AAC].mp4', year='2013'),
            40,
        )

    def test_hianime_stops_without_fallbacks_when_primary_loads_zero_results(self):
        """HiAnime must not check fallback mirrors when primary loads cleanly with 0 matching servers/episodes."""
        src = hianime.Sources()
        called_mirrors = []

        def fake_get_request(url, headers=None):
            called_mirrors.append(url)
            if 'search?keyword=' in url:
                return '<div class="flw-item"><h3 class="film-name"><a href="/watch/bleach-806" title="Bleach">Bleach</a></h3></div>'
            if 'api/theme/episode/list/806' in url:
                return '{"html": "<a class=\\"ep-item\\" data-number=\\"1\\" data-id=\\"ep1\\">1</a>"}'
            if 'api/theme/episode/servers?episodeId=ep1' in url:
                # Loaded cleanly, but only has sub servers when dub is requested -> 0 results
                return '{"html": "<div class=\\"server-item\\" data-type=\\"sub\\" data-hash=\\"aHR0cHM6Ly9tZWdhcGxheS5idXp6L2UvMQ==\\">HD-1</div>"}'
            return None

        control.settings.setInt('general.source', 2)  # Dub only
        with patch.object(domains, 'get_healthy_mirrors', return_value=['https://hianime.fm/', 'https://hianime.ba/']), \
             patch('resources.lib.pages.hianime.database.get_show', return_value={'kodi_meta': '{"name": "Bleach"}'}), \
             patch('resources.lib.pages.hianime.database.get', side_effect=lambda fn, ttl, *a, **kw: fn(*a, **kw)), \
             patch.object(src, '_get_request', side_effect=fake_get_request):
            res = src.get_sources(269, 1)

        self.assertEqual(res, [])
        self.assertTrue(all(u.startswith('https://hianime.fm/') for u in called_mirrors))
        self.assertFalse(any('hianime.ba' in u for u in called_mirrors))

    def test_hianime_uses_fallback_when_primary_episode_list_fails_to_load(self):
        """HiAnime tries the fallback mirror when primary mirror fails to load episode list."""
        src = hianime.Sources()
        called_mirrors = []

        def fake_get_request(url, headers=None):
            called_mirrors.append(url)
            if url.startswith('https://hianime.fm/search'):
                return '<div class="flw-item"><h3 class="film-name"><a href="/watch/bleach-806" title="Bleach">Bleach</a></h3></div>'
            if url.startswith('https://hianime.fm/api/theme/episode/list/806'):
                return None  # Primary failed to load!
            if url.startswith('https://hianime.ba/search'):
                return '<html><body>No matches</body></html>'  # Fallback loaded cleanly with 0 results
            return None

        with patch.object(domains, 'get_healthy_mirrors', return_value=['https://hianime.fm/', 'https://hianime.ba/']), \
             patch('resources.lib.pages.hianime.database.get_show', return_value={'kodi_meta': '{"name": "Bleach"}'}), \
             patch('resources.lib.pages.hianime.database.get', side_effect=lambda fn, ttl, *a, **kw: fn(*a, **kw)), \
             patch('resources.lib.pages.hianime.malsync.get_title', return_value=None), \
             patch.object(src, '_get_request', side_effect=fake_get_request):
            res = src.get_sources(269, 1)

        self.assertEqual(res, [])
        self.assertTrue(any('hianime.fm' in u for u in called_mirrors))
        self.assertTrue(any('hianime.ba' in u for u in called_mirrors))
        self.assertFalse(domains.is_mirror_healthy('https://hianime.fm/'))

    def test_gogoanime_stops_on_clean_zero_results_and_falls_back_only_on_load_failure(self):
        """GogoAnime skips fallbacks on clean 0-result load and marks cooldown + rotates only on load failure."""
        src = gogoanime.Sources()
        called = []

        # Case 1: primary loads cleanly with 0 results -> fallback mirror NOT queried
        def clean_empty(url, headers=None):
            called.append(url)
            return '<html><body><div class="items"></div></body></html>'

        with patch.object(domains, 'get_healthy_mirrors', return_value=['https://gogoanime.me/', 'https://anitaku.bz/']), \
             patch.object(domains, 'get_domain', return_value='https://gogoanime.me/'), \
             patch('resources.lib.pages.gogoanime.database.get_show', return_value={'kodi_meta': '{"name": "Bleach"}'}), \
             patch('resources.lib.pages.gogoanime.database.get', side_effect=lambda fn, ttl, *a, **kw: fn(*a, **kw)), \
             patch('resources.lib.pages.gogoanime.get_backup', return_value={}), \
             patch.object(src, '_send_request', side_effect=clean_empty):
            res = src.get_sources(269, 1)

        self.assertEqual(res, [])
        self.assertTrue(all(u.startswith('https://gogoanime.me/') for u in called))
        self.assertFalse(any('anitaku.bz' in u for u in called))

        # Case 2: primary fails to load (None) -> marks cooldown and tries fallback mirror
        called.clear()

        def primary_dead(url, headers=None):
            called.append(url)
            return None

        with patch.object(domains, 'get_healthy_mirrors', return_value=['https://gogoanime.me/', 'https://anitaku.bz/']), \
             patch.object(domains, 'get_domain', return_value='https://gogoanime.me/'), \
             patch('resources.lib.pages.gogoanime.database.get_show', return_value={'kodi_meta': '{"name": "Bleach"}'}), \
             patch('resources.lib.pages.gogoanime.database.get', side_effect=lambda fn, ttl, *a, **kw: fn(*a, **kw)), \
             patch.object(src, '_send_request', side_effect=primary_dead):
            res2 = src.get_sources(269, 1)

        self.assertEqual(res2, [])
        self.assertTrue(any('gogoanime.me' in u for u in called))
        self.assertTrue(any('anitaku.bz' in u for u in called))
        self.assertFalse(domains.is_mirror_healthy('https://gogoanime.me/'))
        self.assertFalse(domains.is_mirror_healthy('https://anitaku.bz/'))

    def test_sort_sources_drops_misindexed_movie_year_mismatch_from_id_provider(self):
        """ID-based providers must NOT bypass relevance_gate when year or movie subtitle mismatches."""
        torrents = [
            {
                'release_title': '[GetItTwisted] Bodacious Space Pirates S01 [BD 1080p AVC Opus Dual-Audio] | Mouretsu Pirates',
                'hash': 'h_tv_s01',
                'quality': 3,
                'type': 'torrent',
                'provider': 'seadex',
                'size': '1.0 GB',
                'byte_size': 1_000_000_000,
                'seeders': 10,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[AnimeRG] Bodacious Space Pirates - Abyss of Hyperspace (2014) Mouretsu Pirates [DUAL AUDIO]',
                'hash': 'h_movie_2014',
                'quality': 3,
                'type': 'torrent',
                'provider': 'tsukihime',
                'size': '1.5 GB',
                'byte_size': 1_500_000_000,
                'seeders': 25,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[ShaqSalazar] Bodacious Space Pirates - Collection 1 + BD-Extras [Blu-ray][1080p][Dual Audio]',
                'hash': 'h_collection',
                'quality': 3,
                'type': 'torrent',
                'provider': 'tsukihime',
                'size': '1.2 GB',
                'byte_size': 1_200_000_000,
                'seeders': 12,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
            {
                'release_title': '[Raizel] Bodacious Space Pirate [BD, 1080p, Dual Audio, FLAC]',
                'hash': 'h_typo_valid',
                'quality': 3,
                'type': 'torrent',
                'provider': 'tsukihime',
                'size': '1.1 GB',
                'byte_size': 1_100_000_000,
                'seeders': 8,
                'lang': 1,
                'info': ['DUAL-AUDIO'],
            },
        ]
        with patch('resources.lib.pages.database.get_mappings', return_value={'year': 2012}), \
             patch('resources.lib.pages.database.get_show', return_value=None), \
             patch('resources.lib.pages.database.get_show_meta', return_value=None), \
             patch('resources.lib.pages.database.get_mapping_aliases', return_value=['Mouretsu Pirates']), \
             patch('resources.lib.pages.database.get_anilist_enrichment_batch', return_value={}), \
             patch('resources.lib.pages.database.get_series_override', return_value=None):
            result = Sources.sortSources(
                torrent_list=torrents,
                hoster_list=[],
                embed_list=[],
                cloud_files=[],
                local_files=[],
                media_type='episode',
                duration=24,
                mal_id=8917,
                show_title='Bodacious Space Pirates',
            )
        kept = [s['hash'] for s in result]
        self.assertIn('h_tv_s01', kept)
        self.assertIn('h_collection', kept)
        self.assertIn('h_typo_valid', kept)
        self.assertNotIn('h_movie_2014', kept)

    def test_seadex_release_name_prefers_episode_file_over_nced_extra(self):
        """SeaDex _release_name skips NCED/NCOP/Menu extras when main episode video files exist."""
        tr = {
            'group': 'sam',
            'dual': True,
            'files': [
                ('[sam] Sword Art Online - NCED 1 [BD 1080p FLAC] [0F3069FD].mkv', 120_000_000),
                ('[sam] Sword Art Online - 01 [BD 1080p FLAC] [11223344].mkv', 950_000_000),
            ],
        }
        ext_sd = scraper_bridge._get_external_torrent_module('seadex')
        name = ext_sd.Sources._release_name(tr)
        self.assertNotIn('NCED', name)
        self.assertIn('Sword Art Online', name)
        self.assertGreaterEqual(source_utils.score_title_candidate('Sword Art Online', name), 125)

    def test_buffer_stall_reloads_current_stream_once_then_fails_over(self):
        """1st stall reloads active stream once (stopping stuck player first); 2nd stall proceeds to failover."""
        control.setBool('smartplay.stream_failover', True)
        control.playerWindow.clearProperty('kanso.failover_attempts_8917_7')
        control.playerWindow.clearProperty('kanso.stall_reload_8917_7')
        domains.adaptive_circuit_breaker.reset()

        active_url = 'https://megacloud.animanga.fun/proxy?url=stream7'
        backup_url = 'https://pm-cdn.example.com/bodacious_ep7.mkv'
        ctx = {
            'sources': [
                {'provider': 'hianime', 'type': 'direct', 'hash': active_url, 'info': ['VOLT DUB']},
                {'provider': 'seadex', 'type': 'torrent', 'debrid_provider': 'Premiumize', 'hash': 'h_pm_1'},
            ],
            'candidate_index': 0,
            'active_url': active_url,
            'active_host': 'megacloud.animanga.fun',
            'active_headers': {'Content-Type': 'application/vnd.apple.mpegurl'},
            'active_sub': [{'url': 'https://megacloud.animanga.fun/sub.vtt', 'lang': 'en'}],
            'debrid_provider': '',
            'media_type': 'episode',
        }

        # ── Stall #1: reload current stream once ──
        events = []
        wp1 = player.WatchlistPlayer()
        wp1.mal_id = 8917
        wp1.episode = 7
        wp1.media_type = 'episode'
        wp1.current_time = 226
        playing_state = [True]

        def fake_stop_1():
            events.append('stop_1')
            playing_state[0] = False

        with patch.object(database, 'get_playback_failover_context', return_value=ctx), \
             patch('resources.lib.windows.resolver.resolve_failover_candidate') as mock_resolve, \
             patch.object(wp1, 'isPlaying', side_effect=lambda: playing_state[0]), \
             patch.object(wp1, 'stop', side_effect=fake_stop_1), \
             patch('resources.lib.ui.control.execute', side_effect=lambda cmd: events.append(cmd)), \
             patch('resources.lib.ui.control.notify'):
            ok1 = wp1._handle_buffer_stall()

        self.assertTrue(ok1)
        mock_resolve.assert_not_called()
        self.assertEqual(control.playerWindow.getProperty('kanso.preResolved_url'), active_url)
        self.assertEqual(control.playerWindow.getProperty('kanso.stall_reload_8917_7'), active_url)
        self.assertEqual(control.playerWindow.getProperty('kanso.failover_attempts_8917_7'), '')
        self.assertEqual(events[0], 'stop_1')
        self.assertIn('play/8917/7?resume=223&auto_resume=1', events[1])
        self.assertFalse(domains.adaptive_circuit_breaker.is_tripped('megacloud.animanga.fun', category='debrid'))

        # ── Stall #2 on same reloaded stream: proceed with backup failover ──
        events2 = []
        wp2 = player.WatchlistPlayer()
        wp2.mal_id = 8917
        wp2.episode = 7
        wp2.media_type = 'episode'
        wp2.current_time = 228
        playing_state2 = [True]

        def fake_stop_2():
            events2.append('stop_2')
            playing_state2[0] = False

        backup_res = {
            'source': ctx['sources'][1],
            'url': backup_url,
            'headers': {'Content-Type': 'video/x-matroska'},
            'sub': [],
        }
        with patch.object(database, 'get_playback_failover_context', return_value=ctx), \
             patch.object(database, 'save_playback_failover_context'), \
             patch('resources.lib.windows.resolver.resolve_failover_candidate', return_value=backup_res) as mock_resolve2, \
             patch.object(wp2, 'isPlaying', side_effect=lambda: playing_state2[0]), \
             patch.object(wp2, 'stop', side_effect=fake_stop_2), \
             patch('resources.lib.ui.control.execute', side_effect=lambda cmd: events2.append(cmd)), \
             patch('resources.lib.ui.control.notify'):
            ok2 = wp2._handle_buffer_stall()

        self.assertTrue(ok2)
        mock_resolve2.assert_called_once()
        self.assertEqual(control.playerWindow.getProperty('kanso.preResolved_url'), backup_url)
        # Reload flag cleared for the newly promoted backup candidate
        self.assertEqual(control.playerWindow.getProperty('kanso.stall_reload_8917_7'), '')
        self.assertEqual(control.playerWindow.getProperty('kanso.failover_attempts_8917_7'), '1')
        self.assertEqual(events2[0], 'stop_2')
        self.assertIn('play/8917/7?resume=225&auto_resume=1', events2[1])

    def test_anitaku_animestream_search_and_base64_mirror_extraction(self):
        """GogoAnime/Anitaku parses WordPress Animestream (?s=, div.bsx, div.eplister, base64 select/button/iframe)."""
        import base64
        src = gogoanime.Sources()
        iframe_mp = '<iframe src="https://megaplays.se/stream/mal/61967/11/sub"></iframe>'
        iframe_mu = '<iframe src="https://megaup.live/e/abc123"></iframe>'
        b64_mp = base64.b64encode(iframe_mp.encode()).decode()
        b64_mu = base64.b64encode(iframe_mu.encode()).decode()

        search_html = (
            '<div class="listupd"><div class="bsx">'
            '<a href="https://anitaku.com.ro/black-clover-season-2/" title="Black Clover Season 2">Black Clover Season 2</a>'
            '</div></div>'
        )
        ep_html = (
            '<select name="mirror">'
            '<option value="">Select Video Server</option>'
            f'<option value="{b64_mp}">Ultra Fast Server</option>'
            f'<option value="{b64_mu}">Standard Server</option>'
            '</select>'
        )

        def fake_send(url, headers=None):
            if '?s=' in url:
                return search_html
            if 'black-clover-season-2-episode-11' in url:
                return ep_html
            return ''

        with patch.object(domains, 'get_healthy_mirrors', return_value=['https://anitaku.com.ro/']), \
             patch.object(domains, 'get_domain', return_value='https://anitaku.com.ro/'), \
             patch('resources.lib.pages.gogoanime.database.get_show', return_value={'kodi_meta': '{"name": "Black Clover Season 2"}'}), \
             patch('resources.lib.pages.gogoanime.database.get', side_effect=lambda fn, ttl, *a, **kw: fn(*a, **kw)), \
             patch.object(src, 'embeds', return_value=['megacloud', 'vidcdn']), \
             patch.object(src, '_send_request', side_effect=fake_send):
            results = src.get_sources(61967, 11)

        urls = [r['hash'] for r in results]
        self.assertIn('https://megaplays.se/stream/mal/61967/11/sub', urls)
        self.assertIn('https://megaup.live/e/abc123', urls)

        # Negative / fallback cases: button.server-item + direct iframe + invalid base64
        btn_html = f'<button class="server-item" data-value="{b64_mp}" aria-label="HD">HD</button>'
        btn_servers = src._extract_episode_servers(btn_html)
        self.assertEqual(btn_servers[0][2], 'https://megaplays.se/stream/mal/61967/11/sub')
        self.assertEqual(src._decode_iframe_payload('!!!not-base64!!!'), '')
        direct_html = '<div class="player-embed"><iframe src="//megaplay.buzz/stream/s-2/123/sub"></iframe></div>'
        self.assertEqual(src._extract_episode_servers(direct_html)[0][2], 'https://megaplay.buzz/stream/s-2/123/sub')

    def test_megaplay_mp_cfg_extraction_and_anikoto_fallback_referer(self):
        """megaplay_extractor parses window.MP_CFG (megaplays.se) and anikoto falls back with anitaku.com.ro Referer."""
        from resources.lib.ui import megaplay_extractor
        from resources.lib.pages import anikoto

        megaplay_extractor.clear_dead_megaplay_cache()
        fake_html = (
            '<script>window.MP_CFG = {"qualities":{"1080p":"tok1080","720p":"tok720"},'
            '"proxyBase":"https://megaplays.se/api/playlist.php?t=",'
            '"subs":[{"url":"https://megaplays.se/api/subtitle.php?t=sub1","label":"English","default":true}]};</script>'
        )
        fake_resp = MagicMock(status_code=200, text=fake_html)
        with patch('resources.lib.ui.megaplay_extractor.client.get', return_value=fake_resp):
            data = megaplay_extractor.extract_megaplay_sources(
                'https://megaplays.se/stream/mal/61967/11/sub',
                referer='https://anitaku.com.ro/',
            )
        self.assertIsNotNone(data)
        self.assertEqual(data['sources'][0]['file'], 'https://megaplays.se/api/playlist.php?t=tok1080')
        self.assertEqual(data['tracks'][0]['file'], 'https://megaplays.se/api/subtitle.php?t=sub1')

        # Negative case: missing/invalid MP_CFG returns None
        self.assertIsNone(megaplay_extractor._extract_mp_cfg_sources('<html>no cfg</html>', 'https://megaplays.se/'))
        self.assertIsNone(megaplay_extractor._extract_mp_cfg_sources('window.MP_CFG = {"qualities":{}};', 'https://megaplays.se/'))

        # Anikoto fallback passes anitaku.com.ro Referer to megaplays.se when megaplay.buzz fails
        called = []

        def fake_extract(embed_url, referer=None):
            called.append((embed_url, referer))
            if 'megaplay.buzz' in embed_url:
                return None
            return {'sources': [{'file': 'https://megaplays.se/api/playlist.php?t=tok1080'}], 'tracks': []}

        src = anikoto.Sources()
        control.setInt('general.source', 1)  # sub only
        try:
            with patch('resources.lib.pages.anikoto.database.get_show', return_value={'kodi_meta': '{"name": "Black Clover"}'}), \
                 patch('resources.lib.pages.anikoto.extract_megaplay_sources', side_effect=fake_extract), \
                 patch.object(src, '_get_request', return_value=''):
                res = src.get_sources(61967, 11)
        finally:
            control.setInt('general.source', 0)

        self.assertEqual(len(res), 1)
        self.assertEqual(called[0], ('https://megaplay.buzz/stream/mal/61967/11/sub', 'https://anikoto.me/'))
        self.assertEqual(called[1], ('https://megaplays.se/stream/mal/61967/11/sub', 'https://anitaku.com.ro/'))

    def test_domains_legacy_migration_and_seadex_rescrape_cache_fallback(self):
        """Legacy gogoanime/anikoto profile caches migrate cleanly and SeaDex falls back to cache on rescrape failure."""
        ext_sd = scraper_bridge._get_external_torrent_module('seadex')
        self.assertIsNotNone(ext_sd)

        migrated = domains._normalize_legacy_domains({
            'gogoanime': 'https://gogoanime.me/',
            'gogoanime_mirrors': ['https://gogoanime.me/', 'https://anitaku.bz/'],
            'anikoto': 'https://anikoto.com/',
        })
        self.assertEqual(migrated['gogoanime'], 'https://anitaku.com.ro/')
        self.assertEqual(migrated['gogoanime_mirrors'], ['https://anitaku.com.ro/'])
        self.assertEqual(migrated['anikoto'], 'https://anikoto.me/')

        # SeaDex logs warning on failed API response and falls back to cached DB entry on rescrape=True
        ext_src = ext_sd.Sources()
        bad_resp = MagicMock(ok=False, status_code=429)
        with patch.object(ext_sd.http, 'get', return_value=bad_resp), \
             patch.object(ext_sd.control, 'log') as mock_log:
            self.assertIsNone(ext_src.fetch_torrents(20))
        self.assertTrue(any('status=429' in str(c.args[0]) for c in mock_log.call_args_list))

        cached_torrents = [{
            'hash': 'a' * 40,
            'name': 'Show [BD 1080p]',
            'best': True,
            'files': [('Show - 01.mkv', 500_000_000)],
        }]
        sd = scraper_bridge.SeaDexBridgeSources()
        with patch.object(sd, '_get_anilist_id', return_value=20), \
             patch.object(ext_sd.Sources, 'fetch_torrents', return_value=None), \
             patch('resources.lib.pages.scraper_bridge.database.get', return_value=cached_torrents) as mock_db_get, \
             patch('resources.lib.pages.scraper_bridge.Debrid.torrentCacheCheck', return_value=([], [])):
            sd.get_sources('Show', 20, 1, 'Finished Airing', 'episode', rescrape=True)
        mock_db_get.assert_called_once()

    def test_sort_sources_batch_size_uses_real_show_ep_count_and_detects_unmarked_bd_packs(self):
        """Multi-episode BD packs divide by real show episode count / pack_episode_count while oversized single eps still drop."""
        gb = 1024 ** 3
        torrents = [
            {
                # S01 pack without explicit 01-26 range: 40 GB / 26 eps = 1.54 GB/ep (old /12 gave 3.33 GB/ep -> dropped!)
                'release_title': '[GetItTwisted] Bodacious Space Pirates S01 [BD 1080p AVC Opus Dual-Audio]',
                'hash': 'h_s01_pack',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'byte_size': int(40 * gb),
                'size': '40.00 GB',
                'info': ['DUAL-AUDIO', 'BD'],
                'lang': 3,
                'package': True,
            },
            {
                # Unmarked full-series BD batch (no S01/Batch/01-26): 32 GB / 26 eps = 1.23 GB/ep -> kept!
                'release_title': '[GHOST] Bodacious Space Pirates (BD 1080p HEVC 10bit Dual Audio AC3)',
                'hash': 'h_ghost_pack',
                'quality': 3,
                'type': 'torrent',
                'provider': 'animetosho',
                'byte_size': int(32 * gb),
                'size': '32.00 GB',
                'info': ['DUAL-AUDIO', 'BD'],
                'lang': 3,
            },
            {
                # Negative control: genuine single episode (explicit "- 10") at 7.5 GB must NOT be divided -> dropped!
                'release_title': '[SubsPlease] Bodacious Space Pirates - 10 (1080p) [Dual-Audio].mkv',
                'hash': 'h_single_huge',
                'quality': 3,
                'type': 'torrent',
                'provider': 'nyaa',
                'byte_size': int(7.5 * gb),
                'size': '7.50 GB',
                'info': ['DUAL-AUDIO'],
                'lang': 3,
            },
        ]
        control.setSetting('general.fileFilter', '2')  # hard limit
        control.settings.setInt('general.episode.maxGB', 2)
        control.settings.setNumber('general.episode.minGB', 0.0)
        try:
            with patch.object(database, 'get_show', return_value={'kodi_meta': '{"name": "Bodacious Space Pirates", "episodes": 26, "year": 2012}'}), \
                 patch.object(database, 'get_show_meta', return_value=None), \
                 patch.object(database, 'get_mapping_aliases', return_value=[]), \
                 patch.object(database, 'get_anilist_enrichment_batch', return_value={}), \
                 patch.object(database, 'get_series_override', return_value=None):
                out = Sources.sortSources(
                    torrents, [], [], [], [], 'episode', 24,
                    mal_id=8917, show_title='Bodacious Space Pirates',
                )
        finally:
            control.setSetting('general.fileFilter', '0')

        hashes = [s['hash'] for s in out]
        self.assertIn('h_s01_pack', hashes)
        self.assertIn('h_ghost_pack', hashes)
        self.assertNotIn('h_single_huge', hashes)

        # Verify SeaDex sets pack_episode_count excluding NCOP/NCED extras and dedup preserves it
        tr_files = [(f'Show - {i:02d}.mkv', 1024 ** 3) for i in range(1, 27)] + [
            ('NCOP.mkv', 200 * 1024 ** 2),
            ('NCED.mkv', 200 * 1024 ** 2),
        ]
        ext_sd = scraper_bridge._get_external_torrent_module('seadex')
        sd_items = ext_sd.Sources().format_torrents_for_episode([{'hash': 'a' * 40, 'group': 'GetItTwisted', 'best': True, 'dual': True, 'files': tr_files}])
        self.assertTrue(sd_items[0]['package'])
        self.assertEqual(sd_items[0]['pack_episode_count'], 26)
        deduped = Sources._dedup_cross_provider_torrents([
            {'hash': 'a' * 40, 'provider': 'seadex', 'seeders': 0, 'package': True, 'is_pack': True, 'pack_episode_count': 26},
            {'hash': 'a' * 40, 'provider': 'bitsearch', 'seeders': 15},
        ])
        self.assertEqual(len(deduped), 1)
        self.assertTrue(deduped[0].get('package'))
        self.assertEqual(deduped[0].get('pack_episode_count'), 26)


if __name__ == '__main__':
    unittest.main()
