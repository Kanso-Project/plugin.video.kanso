# -*- coding: utf-8 -*-
"""
Unit tests for ONN 10.13.0.16 Performance, Scraper Speedup, Smart Tail Cap,
MegaPlay Negative Cache, Lazy Route Loading, and CPythonInvoker SWIG Exit Fixes.
"""

import os
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401
from resources.lib.ui import control, domains, megaplay_extractor, player, router
from resources.lib.endpoints import malsync
from resources.lib.pages import Sources, animetosho, hianime, nekobt


class TestComponent1SwigAndPlayerExit(unittest.TestCase):
    """Component 1: Zero SWIG leaks on control init and clean WatchlistPlayer stop."""

    def test_control_does_not_leak_init_addon_global(self):
        self.assertFalse(
            hasattr(control, '_init_addon'),
            "control._init_addon must be deleted immediately after reading addon id",
        )

    def test_async_skip_times_aborts_immediately_when_playback_stopped(self):
        wp = player.WatchlistPlayer()
        wp.provider = 'anikoto'
        wp.introdb_enable = True
        wp.animeskip_enable = True
        wp._playback_stopped = False

        calls = []

        def fake_embed(_prov):
            calls.append('embed')
            # Simulate user pressing Stop during the first skip provider call
            wp._playback_stopped = True

        wp.process_embed = fake_embed
        wp.process_aniskip = lambda: calls.append('aniskip')
        wp.process_introdb = lambda: calls.append('introdb')
        wp.process_animeskip = lambda: calls.append('animeskip')
        wp._publish_scene_markers = lambda: calls.append('publish')

        wp._async_process_skip_times()
        self.assertIsNotNone(wp._skip_thread)
        self.assertEqual(wp._skip_thread.name, 'Kanso-SkipTimesThread')
        wp._skip_done_event.wait(timeout=2.0)
        wp._skip_thread.join(timeout=2.0)

        self.assertEqual(calls, ['embed'])
        self.assertFalse(wp._skip_processed)

    def test_keepalive_cleanup_waits_for_skip_thread_and_releases_proxies(self):
        wp = player.WatchlistPlayer()
        wp.isPlayingVideo = MagicMock(return_value=False)
        wp.isPlaying = MagicMock(return_value=False)
        wp.vtag = MagicMock()
        wp._playback_stopped = False

        done_ev = threading.Event()
        wp._skip_done_event = done_ev
        released = []

        def worker():
            time.sleep(0.05)
            done_ev.set()

        t = threading.Thread(target=worker, daemon=True)
        wp._skip_thread = t
        t.start()

        fake_monitor = MagicMock()
        fake_monitor.playbackerror = False
        fake_monitor.waitForAbort.return_value = True

        with patch.object(player, 'Monitor', return_value=fake_monitor), \
                patch.object(control, 'release_kodi_proxies', side_effect=lambda: released.append(True)):
            wp.keepAlive()

        self.assertTrue(wp._playback_stopped)
        self.assertTrue(done_ev.is_set())
        self.assertIsNone(wp._skip_thread)
        self.assertIsNone(wp.vtag)
        self.assertIsNone(wp._monitor)
        self.assertEqual(released, [True])


class TestComponent2ScraperRootCauseSpeedups(unittest.TestCase):
    """Component 2: HiAnime MALSync lazy fallback, malsync timeout/cache, nekoBT & AnimeTosho."""

    def setUp(self):
        malsync.clear_cache()
        nekobt._MEDIA_ID_CACHE.clear()

    def tearDown(self):
        malsync.clear_cache()
        nekobt._MEDIA_ID_CACHE.clear()

    def test_malsync_positive_cache_and_failure_cooldown(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            'Sites': {
                'Zoro': {'123': {'title': 'One Piece'}}
            }
        }
        with patch.object(malsync.client, 'get', return_value=resp) as mock_get:
            first = malsync.get_title(21, site='Zoro')
            second = malsync.get_title(21, site='Zoro')

        self.assertEqual(first, 'One Piece')
        self.assertEqual(second, 'One Piece')
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_get.call_args.kwargs.get('timeout'), malsync._REQUEST_TIMEOUT)

        malsync.clear_cache()
        with patch.object(malsync.client, 'get', side_effect=TimeoutError('timed out')) as mock_fail:
            res1 = malsync.get_title(99, site='Zoro')
            res2 = malsync.get_title(99, site='Zoro')

        self.assertIsNone(res1)
        self.assertIsNone(res2)
        self.assertEqual(mock_fail.call_count, 1, "Cooldown must suppress repeat calls after failure")

    def test_hianime_skips_malsync_when_primary_search_succeeds_and_falls_back_on_zero(self):
        src = hianime.Sources()
        with patch.object(hianime.malsync, 'get_title', return_value='Should Not Run') as mock_ms:
            kws = src._search_keywords('Bleach', 269)
        self.assertIn('Bleach', kws)
        mock_ms.assert_not_called()

        search_html_hit = '<div class="flw-item"><h3 class="film-name"><a class="dynamic-name" href="/bleach-806" title="Bleach">Bleach</a></h3></div>'
        with patch.object(hianime.database, 'get', return_value=search_html_hit), \
                patch.object(hianime.malsync, 'get_title') as mock_ms_hit:
            aid = src._resolve_anime_id('https://hianime.to/', 'Bleach', {}, 269, {})
        self.assertEqual(aid, '806')
        mock_ms_hit.assert_not_called()

        # Primary search returns empty HTML -> falls back to malsync once
        fallback_html = '<div class="flw-item"><h3 class="film-name"><a class="dynamic-name" href="/shingeki-no-kyojin-112" title="Shingeki no Kyojin">Shingeki no Kyojin</a></h3></div>'
        with patch.object(src, '_search_keywords', return_value=['Attack on Titan']), \
                patch.object(hianime.database, 'get', side_effect=['<html>empty</html>', fallback_html]), \
                patch.object(hianime.malsync, 'get_title', return_value='Shingeki no Kyojin') as mock_ms_fb:
            aid_fb = src._resolve_anime_id('https://hianime.to/', 'Attack on Titan', {}, 16498, {})
        self.assertEqual(aid_fb, '112')
        mock_ms_fb.assert_called_once_with(16498, site='Zoro')

    def test_nekobt_caches_media_id_and_exits_early_on_exact_match(self):
        src = nekobt.Sources()
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            'data': {
                'results': [
                    {'id': 'media-42', 'title': 'Frieren: Beyond Journey\'s End', 'synonyms': []}
                ]
            }
        }
        with patch.object(src, '_get_tvdb_id', return_value=None), \
                patch.object(nekobt.client, 'get', return_value=resp) as mock_get:
            mid1 = src._resolve_media_id(["Frieren: Beyond Journey's End", "Sousou no Frieren", "Alias 3"], mal_id=52991)
            mid2 = src._resolve_media_id(["Frieren: Beyond Journey's End", "Sousou no Frieren"], mal_id=52991)

        self.assertEqual(mid1, 'media-42')
        self.assertEqual(mid2, 'media-42')
        self.assertEqual(mock_get.call_count, 1, "Exact match (>=140) must break early and 2nd lookup must hit cache")
        self.assertEqual(mock_get.call_args.kwargs.get('timeout'), 6)

    def test_animetosho_uses_explicit_8s_timeout(self):
        src = animetosho.Sources()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.text = '<html><body><div id="content">ok</div></body></html>'
        with patch.object(animetosho.client, 'get', return_value=fake_resp) as mock_get:
            res = src._fetch_search_content({'q': 'One Piece'})
        self.assertIsNotNone(res)
        self.assertEqual(res.get_text(), 'ok')
        self.assertEqual(mock_get.call_args.kwargs.get('timeout'), 8)


class TestComponent3SmartScrapeTailCap(unittest.TestCase):
    """Component 3: Opt-in, failback-safe Smart Scrape Tail Cap across all user setups."""

    def setUp(self):
        control.setBool('general.smart_tail_cap', False)
        control.setInt('general.timeout', 20)
        control.setBool('general.terminate.ontorrent', False)
        control.setBool('general.terminate.oncloud', False)
        control.setBool('general.terminate.onlocal', False)
        control.setBool('provider.localfiles', False)

    def tearDown(self):
        control.setBool('general.smart_tail_cap', False)

    def _run_get_sources_scenario(
        self,
        *,
        smart_tail_cap=True,
        debrid_enabled=True,
        torrent_providers_on=True,
        embed_providers_on=True,
        seed_cached_torrent=False,
        seed_embed=False,
        rescrape=False,
        source_select=False,
    ):
        """Drive Sources.getSources with simulated clock ticks and inspect elapsed_ms / deadline."""
        control.setBool('general.smart_tail_cap', smart_tail_cap)
        control.setInt('general.timeout', 20)

        for p in ('nyaa', 'animetosho', 'nekobt', 'torrentio', 'bitsearch', 'piratebay'):
            control.setBool(f'provider.{p}', torrent_providers_on if p in ('nyaa', 'animetosho') else False)
        for p in ('anikoto', 'hianime', 'animepahe', 'gogo', 'watchnixtoons2'):
            control.setBool(f'provider.{p}', embed_providers_on if p in ('anikoto', 'hianime') else False)

        src = Sources('get_sources.xml', control.ADDON_PATH, actionArgs={})
        src.silent = True
        src.setProperty = MagicMock()
        src.close = MagicMock()

        # Simulate virtual time advancing 1.0s per sleep(100) iteration
        clock = {'t': 0.0}

        def fake_perf_counter():
            return clock['t']

        def fake_sleep(_ms):
            clock['t'] += 1.0
            # Fast workers finish at t=1.0s; slow stragglers ('animetosho' and/or 'hianime') stay pending
            if clock['t'] == 1.0:
                with src._results_lock:
                    if seed_cached_torrent and 'nyaa' in src.remainingProviders:
                        src.torrentCacheSources.append({'release_title': 'Fast.Cached.1080p', 'type': 'torrent'})
                        src.torrentSources.append({'release_title': 'Fast.Cached.1080p', 'type': 'torrent'})
                        src.remainingProviders.remove('nyaa')
                    if seed_embed and 'anikoto' in src.remainingProviders:
                        src.embedSources.append({'release_title': 'Fast.Embed', 'type': 'embed'})
                        src.remainingProviders.remove('anikoto')

        # Prevent real worker threads from running; track which workers were actually started
        started_workers = []

        def fake_start_worker(fn):
            target = getattr(fn, 'func', fn)
            started_workers.append((getattr(target, '__name__', str(target)), getattr(fn, 'args', ())))
            return MagicMock()

        enabled_debrids = {'realdebrid': debrid_enabled}
        enabled_clouds = {'realdebrid': False}

        logged_tail_caps = []
        orig_log = control.log

        def capture_log(msg, level='info'):
            if 'SmartTailCap:' in str(msg):
                logged_tail_caps.append(str(msg))
            return orig_log(msg, level)

        args = {
            'query': 'Test Anime',
            'mal_id': 1,
            'episode': '1',
            'status': 'FINISHED',
            'media_type': 'tv',
            'duration': 24,
            'rescrape': rescrape,
            'source_select': source_select,
        }

        with patch.object(control, 'enabled_debrid', return_value=enabled_debrids), \
                patch.object(control, 'enabled_cloud', return_value=enabled_clouds), \
                patch.object(control, 'sleep', side_effect=fake_sleep), \
                patch.object(control, 'log', side_effect=capture_log), \
                patch.object(Sources, '_start_worker', side_effect=fake_start_worker), \
                patch('resources.lib.pages.time.perf_counter', side_effect=fake_perf_counter), \
                patch('resources.lib.pages.database.get_provider_p90_latencies', return_value={}):
            src.getSources(args)

        return clock['t'], logged_tail_caps, started_workers

    def test_tail_cap_disabled_by_default_runs_full_timeout(self):
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=False,
            debrid_enabled=True,
            torrent_providers_on=True,
            embed_providers_on=True,
            seed_cached_torrent=True,
            seed_embed=True,
        )
        self.assertEqual(logs, [])
        self.assertGreaterEqual(elapsed, 20.0)

    def test_tail_cap_waits_for_embed_failback_when_both_torrents_and_embeds_active(self):
        # Cached torrent arrives, but embeds have NOT returned yet and remain active -> MUST NOT cap
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=True,
            torrent_providers_on=True,
            embed_providers_on=True,
            seed_cached_torrent=True,
            seed_embed=False,
        )
        self.assertEqual(logs, [], "Must wait for embed failback when both torrents and embeds are active")
        self.assertGreaterEqual(elapsed, 20.0)

    def test_tail_cap_triggers_once_both_cached_torrent_and_embed_ready(self):
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=True,
            torrent_providers_on=True,
            embed_providers_on=True,
            seed_cached_torrent=True,
            seed_embed=True,
            rescrape=False,
        )
        self.assertEqual(len(logs), 1)
        # Fast sources ready at t=1.0s + 5.0s autoplay grace => finishes around 6s (far below 20s)
        self.assertLessEqual(elapsed, 7.0)

    def test_tail_cap_rescrape_uses_8s_grace_window(self):
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=True,
            torrent_providers_on=True,
            embed_providers_on=True,
            seed_cached_torrent=True,
            seed_embed=True,
            rescrape=True,
        )
        self.assertEqual(len(logs), 1)
        # Fast sources ready at t=1.0s + 8.0s rescrape grace => ~9s (far below 30s)
        self.assertGreaterEqual(elapsed, 8.0)
        self.assertLessEqual(elapsed, 11.0)

    def test_tail_cap_triggers_on_embeds_when_debrid_authorized_but_all_torrents_disabled(self):
        # User has debrid authorized, but disabled ALL torrent providers -> only embeds are active!
        elapsed, logs, started = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=True,
            torrent_providers_on=False,
            embed_providers_on=True,
            seed_cached_torrent=False,
            seed_embed=True,
        )
        self.assertEqual([w for w in started if w[0] == '_torrent_sources_worker'], [])
        self.assertEqual(len(logs), 1, "Must start countdown on embeds when all torrent providers are disabled")
        self.assertLessEqual(elapsed, 7.0)

    def test_tail_cap_triggers_on_embeds_and_skips_all_torrents_when_no_debrid(self):
        # User has NO debrid enabled, even with torrent provider toggles ON -> 0 torrent workers spawned!
        elapsed, logs, started = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=False,
            torrent_providers_on=True,
            embed_providers_on=True,
            seed_cached_torrent=False,
            seed_embed=True,
        )
        self.assertEqual(
            [w for w in started if w[0] == '_torrent_sources_worker'],
            [],
            "Torrent providers MUST skip scanning when no debrid provider is enabled",
        )
        self.assertEqual(len(logs), 1)
        self.assertLessEqual(elapsed, 7.0)

    def test_tail_cap_triggers_on_cached_torrents_when_all_embeds_disabled(self):
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=True,
            torrent_providers_on=True,
            embed_providers_on=False,
            seed_cached_torrent=True,
            seed_embed=False,
        )
        self.assertEqual(len(logs), 1)
        self.assertLessEqual(elapsed, 7.0)

    def test_tail_cap_never_triggers_with_zero_usable_sources(self):
        elapsed, logs, _ = self._run_get_sources_scenario(
            smart_tail_cap=True,
            debrid_enabled=False,
            torrent_providers_on=False,
            embed_providers_on=True,
            seed_cached_torrent=False,
            seed_embed=False,
        )
        self.assertEqual(logs, [])
        self.assertGreaterEqual(elapsed, 20.0)


class TestComponent4MegaPlayNegativeCache(unittest.TestCase):
    """Component 4: MegaPlay dead (mal_id, lang) session negative cache & rescrape clear."""

    def setUp(self):
        megaplay_extractor.clear_dead_megaplay_cache()

    def tearDown(self):
        megaplay_extractor.clear_dead_megaplay_cache()

    def test_series_cache_key_parsing(self):
        self.assertEqual(
            megaplay_extractor._series_cache_key('https://megaplay.buzz/stream/mal/60285/1/sub'),
            'megaplay.buzz:60285:sub',
        )
        self.assertEqual(
            megaplay_extractor._series_cache_key('https://WWW.MegaPlay.Buzz:443/stream/mal/60285/12/DUB'),
            'megaplay.buzz:60285:dub',
        )
        self.assertEqual(
            megaplay_extractor._series_cache_key('https://megaplays.se/stream/mal/60285/1/sub'),
            'megaplays.se:60285:sub',
        )
        self.assertEqual(
            megaplay_extractor._series_cache_key('https://zokoanime.video/stream/mal/60285/1/dub'),
            'zokoanime.video:60285:dub',
        )
        self.assertIsNone(megaplay_extractor._series_cache_key('/stream/mal/60285/1/sub'))
        self.assertIsNone(megaplay_extractor._series_cache_key('https://megaplay.buzz/other'))
        self.assertIsNone(megaplay_extractor._series_cache_key(''))

    def test_missing_player_id_marks_series_dead_and_skips_repeat_http_calls(self):
        url_ep1 = 'https://megaplay.buzz/stream/mal/60285/1/sub'
        url_ep2 = 'https://megaplay.buzz/stream/mal/60285/2/sub'
        url_dub = 'https://megaplay.buzz/stream/mal/60285/1/dub'

        dead_resp = MagicMock()
        dead_resp.status_code = 200
        dead_resp.text = '<html><body>No player here</body></html>'

        with patch.object(megaplay_extractor.client, 'get', return_value=dead_resp) as mock_get:
            res1 = megaplay_extractor.extract_megaplay_sources(url_ep1)
            res2 = megaplay_extractor.extract_megaplay_sources(url_ep2)

        self.assertIsNone(res1)
        self.assertIsNone(res2)
        self.assertEqual(mock_get.call_count, 1, "Second episode of same (host, mal_id, sub) must hit negative cache")
        self.assertEqual(mock_get.call_args.kwargs.get('timeout'), 10)
        self.assertTrue(megaplay_extractor.is_dead_megaplay_series(url_ep2))
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(url_dub))

        # Persists via Window(10000) property when in-memory dict is cleared
        megaplay_extractor._DEAD_SERIES_CACHE.clear()
        self.assertTrue(megaplay_extractor.is_dead_megaplay_series(url_ep1))

        # Rescrape clears both megaplay dead cache and malsync cache via domains.clear_mirror_failures()
        malsync._FAILURE_COOLDOWN_UNTIL = time.monotonic() + 300.0
        domains.clear_mirror_failures()
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(url_ep1))
        self.assertEqual(malsync._FAILURE_COOLDOWN_UNTIL, 0.0)

    def test_dead_zokoanime_host_does_not_poison_megaplay_buzz_or_megaplays_se(self):
        zoko_ep9 = 'https://zokoanime.video/stream/mal/61987/9/dub'
        zoko_ep10 = 'https://zokoanime.video/stream/mal/61987/10/dub'
        buzz_ep10 = 'https://megaplay.buzz/stream/mal/61987/10/dub'
        alt_ep10 = 'https://megaplays.se/stream/mal/61987/10/dub'

        dead_resp = MagicMock(status_code=200, text='<html><body>No player</body></html>')
        buzz_embed = MagicMock(status_code=200, text='<div id="megaplay-player" data-id="999"></div>')
        buzz_api = MagicMock(status_code=200, text='{"sources":[{"file":"https://cdn.example/ep10.m3u8"}]}')
        buzz_api.json.return_value = {'sources': [{'file': 'https://cdn.example/ep10.m3u8'}]}

        def fake_get(url, **kwargs):
            if 'zokoanime.video' in url:
                return dead_resp
            if 'getSources?id=999' in url:
                return buzz_api
            if 'megaplay.buzz' in url:
                return buzz_embed
            raise AssertionError(f'Unexpected URL: {url}')

        with patch.object(megaplay_extractor.client, 'get', side_effect=fake_get) as mock_get:
            self.assertIsNone(megaplay_extractor.extract_megaplay_sources(zoko_ep9))
            self.assertIsNone(megaplay_extractor.extract_megaplay_sources(zoko_ep10))
            res = megaplay_extractor.extract_megaplay_sources(buzz_ep10)

        self.assertTrue(megaplay_extractor.is_dead_megaplay_series(zoko_ep10))
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(buzz_ep10))
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(alt_ep10))
        self.assertIsNotNone(res)
        self.assertEqual(res['sources'][0]['file'], 'https://cdn.example/ep10.m3u8')
        # 1 call for zoko_ep9 (zoko_ep10 skipped), 1 for buzz_ep10 embed, 1 for buzz getSources
        self.assertEqual(mock_get.call_count, 3)

    def test_dead_megaplay_buzz_does_not_poison_megaplays_se_fallback(self):
        buzz_ep11 = 'https://megaplay.buzz/stream/mal/61987/11/dub'
        alt_ep11 = 'https://megaplays.se/stream/mal/61987/11/dub'

        dead_resp = MagicMock(status_code=200, text='<html><body>No player</body></html>')
        alt_resp = MagicMock(
            status_code=200,
            text='<script>window.MP_CFG = {"qualities":{"1080p":"https://cdn.example/ep11.m3u8"},"subs":[]};</script>',
        )

        with patch.object(megaplay_extractor.client, 'get', side_effect=[dead_resp, alt_resp]) as mock_get:
            self.assertIsNone(megaplay_extractor.extract_megaplay_sources(buzz_ep11))
            res = megaplay_extractor.extract_megaplay_sources(alt_ep11)

        self.assertTrue(megaplay_extractor.is_dead_megaplay_series(buzz_ep11))
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(alt_ep11))
        self.assertIsNotNone(res)
        self.assertEqual(res['sources'][0]['file'], 'https://cdn.example/ep11.m3u8')
        self.assertEqual(mock_get.call_count, 2)

    def test_legacy_unscoped_window_property_entries_ignored(self):
        import json as _json
        future = time.time() + 1800.0
        megaplay_extractor.control.homeWindow.setProperty(
            megaplay_extractor._DEAD_SERIES_PROP,
            _json.dumps({'61987:dub': future, 'zokoanime.video:61987:dub': future}),
        )
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series('https://megaplay.buzz/stream/mal/61987/10/dub'))
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series('https://megaplays.se/stream/mal/61987/10/dub'))
        self.assertTrue(megaplay_extractor.is_dead_megaplay_series('https://zokoanime.video/stream/mal/61987/10/dub'))
        self.assertNotIn('61987:dub', megaplay_extractor._DEAD_SERIES_CACHE)

    def test_transient_500_does_not_poison_negative_cache(self):
        url = 'https://megaplay.buzz/stream/mal/12345/1/sub'
        err_resp = MagicMock()
        err_resp.status_code = 502
        err_resp.text = 'Bad Gateway'

        with patch.object(megaplay_extractor.client, 'get', return_value=err_resp):
            res = megaplay_extractor.extract_megaplay_sources(url)
        self.assertIsNone(res)
        self.assertFalse(megaplay_extractor.is_dead_megaplay_series(url))


class TestComponent5LazyRouteLoading(unittest.TestCase):
    """Component 5: Lazy route-module dispatch and 100% route map parity."""

    def tearDown(self):
        router.set_lazy_dispatch(False)

    def test_lazy_dispatch_flag_and_resolve_route_module(self):
        self.assertFalse(router.is_lazy_dispatch())
        router.set_lazy_dispatch(True)
        self.assertTrue(router.is_lazy_dispatch())
        router.set_lazy_dispatch(False)
        self.assertFalse(router.is_lazy_dispatch())

        self.assertEqual(router.resolve_route_module(''), 'resources.lib.Main')
        self.assertEqual(router.resolve_route_module('play_movie/1/'), 'resources.lib.routes.playback')
        self.assertEqual(router.resolve_route_module('marked_as_watched/1/1'), 'resources.lib.routes.playback')
        self.assertEqual(router.resolve_route_module('search_anime/foo'), 'resources.lib.routes.search')
        self.assertEqual(router.resolve_route_module('clear_search_history_tv'), 'resources.lib.routes.search')
        self.assertEqual(router.resolve_route_module('watchlist_status_type/anilist/CURRENT'), 'resources.lib.WatchlistIntegration')
        self.assertEqual(router.resolve_route_module('next_up'), 'resources.lib.WatchlistIntegration')
        self.assertEqual(router.resolve_route_module('diagnostics_hub'), 'resources.lib.routes.tools_diagnostics')
        self.assertEqual(router.resolve_route_module('unknown_top_level_menu'), 'resources.lib.Main')

        loaded = router.ensure_route_loaded('watchlist_status_type/anilist/CURRENT')
        self.assertEqual(loaded, 'resources.lib.WatchlistIntegration')

    def test_every_registered_route_maps_to_exact_defining_module(self):
        # Ensure Main (and all re-exported route modules) are loaded
        router.set_lazy_dispatch(False)
        from resources.lib import Main  # noqa: F401
        self.assertGreater(len(router.ROUTES), 500)

        mismatches = []
        for r in router.ROUTES:
            func_mod = getattr(r.func, '__module__', '')
            resolved = router.resolve_route_module(r.path)
            if resolved != func_mod:
                mismatches.append((r.path, func_mod, resolved))
        self.assertEqual(
            mismatches,
            [],
            f"All registered routes must resolve to their defining module, mismatches: {mismatches}",
        )

    def test_main_pep562_getattr_fallback(self):
        from resources.lib import Main
        # Directly invoke PEP 562 __getattr__ for a symbol from routes.cloud
        fn = Main.__getattr__('_draw_cloud_directory')
        self.assertTrue(callable(fn))
        with self.assertRaises(AttributeError):
            Main.__getattr__('__definitely_nonexistent_kanso_symbol__')


if __name__ == '__main__':
    unittest.main()
