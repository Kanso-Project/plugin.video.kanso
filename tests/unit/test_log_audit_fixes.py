"""Unit tests for 10.13.0.16 log audit fixes (#1-#6).

Covers:
1. service.kanso _wait_for_compatible_plugin() requires AddonManager registration and
   _shutdown_cleanup() releases Kodi SWIG proxies cleanly.
2. AnimePahe rotates across healthy mirrors + translate.goog fallback on 403/empty JSON,
   using 900s per-mirror cooldown, and BrowserBase._get_request() preserves translate.goog query params,
   while client.request() attempts FlareSolverr on Cloudflare 403 when enabled.
3. auto_download_subtitles() attempts up to 10 candidates and deduplicates identical URLs.
4. _attempt_midstream_failover('buffer_stall') skips CircuitBreaker trip & false-positive warning
   when 0 backup candidates exist.
5. control.xbmc_add_dir() / set_videotags() coerce None values so Kodi never receives None strings.
6. enforce_memory_watermark() keeps 900/2600 on <=2048MB sticks and scales to 1152/3200 on >2500MB RAM.
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_PLUGIN_ROOT = _REPO_ROOT
_SERVICE_ROOT = os.path.join(os.path.dirname(_REPO_ROOT), 'service.kanso')
_SERVICE_LIB = os.path.join(_SERVICE_ROOT, 'resources', 'lib')
for p in (_PLUGIN_ROOT, _SERVICE_LIB):
    if p not in sys.path:
        sys.path.insert(0, p)

from kanso_service import daemon as svc_daemon
from resources.lib import subtitles
from resources.lib.pages import animepahe
from resources.lib.subtitles.models import SubtitleResult, VideoMeta
from resources.lib.ui import BrowserBase, client, control, database, domains, player


def _load_service_entrypoint():
    spec = importlib.util.spec_from_file_location('kanso_service_main_test', os.path.join(_SERVICE_ROOT, 'service.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestServiceUpgradeRaceAndCleanup(unittest.TestCase):
    """Item #1: _wait_for_compatible_plugin requires Kodi Addon registration & _shutdown_cleanup releases proxies."""

    def test_wait_for_compatible_plugin_waits_for_kodi_addon_registration(self):
        svc_mod = _load_service_entrypoint()
        attempts = {'count': 0}

        def _fake_addon(addon_id):
            attempts['count'] += 1
            if attempts['count'] < 2:
                raise RuntimeError("Unknown addon id 'plugin.video.kanso'")
            m = MagicMock()
            m.getAddonInfo.return_value = _PLUGIN_ROOT
            return m

        mock_mon = MagicMock()
        mock_mon.abortRequested.return_value = False
        mock_mon.waitForAbort.return_value = False

        with patch.object(svc_mod.xbmcaddon, 'Addon', side_effect=_fake_addon):
            path = svc_mod._wait_for_compatible_plugin(mock_mon, max_wait_s=5.0)

        self.assertEqual(path, _PLUGIN_ROOT)
        self.assertEqual(attempts['count'], 2)
        mock_mon.waitForAbort.assert_called_once_with(1.0)

    def test_shutdown_cleanup_releases_kodi_swig_proxies(self):
        from kanso_service import sync as _sync
        worker = MagicMock()
        worker.monitor = MagicMock()
        standalone = _sync._default_settings()
        standalone.homeWindow._cached = MagicMock()
        standalone.service_settings._addon = MagicMock()
        standalone.service_settings._cached = MagicMock()
        try:
            with patch.object(control, 'release_kodi_proxies') as mock_release, \
                 patch.object(database, 'checkpoint_databases'), \
                 patch.object(database, 'close_all_connections'), \
                 patch.object(svc_daemon.gc, 'collect') as mock_gc:
                svc_daemon._shutdown_cleanup(multipage_worker=worker)
            mock_release.assert_called_once()
            worker.stop.assert_called_once()
            worker.join.assert_called_once_with(timeout=1.0)
            self.assertIsNone(worker.monitor)
            # Even when control.release_kodi_proxies is mocked/older, _shutdown_cleanup still cleans _sync standalone proxies
            self.assertIsNone(_sync._STANDALONE_SETTINGS)
            self.assertIsNone(standalone.homeWindow._cached)
            self.assertIsNone(standalone.service_settings._addon)
            self.assertIsNone(standalone.service_settings._cached)
            mock_gc.assert_called_once()
        finally:
            _sync.cleanup_proxies()

    def test_service_run_loop_leaves_zero_surviving_swig_handles_on_normal_and_early_exit(self):
        import gc
        import time
        from kanso_service import sync as _sync

        class _TrackedSettings:
            def __init__(self, aid):
                self.aid = aid

            def getBool(self, k):
                return False

            def getInt(self, k):
                return int(time.time()) if k.startswith('update.time.') else 0

            def getNumber(self, k):
                return 0.0

            def getString(self, k):
                return ''

            def getStringList(self, k):
                return []

            def getBoolList(self, k):
                return []

            def getIntList(self, k):
                return []

            def getNumberList(self, k):
                return []

            def setBool(self, k, v):
                return True

            def setInt(self, k, v):
                return True

            def setString(self, k, v):
                return True

        class _TrackedAddon:
            def __init__(self, aid=None):
                self.aid = aid or 'service.kanso'

            def getSettings(self):
                return _TrackedSettings(self.aid)

            def getAddonInfo(self, k):
                if k == 'id':
                    return self.aid
                if k == 'path':
                    return _PLUGIN_ROOT if self.aid == 'plugin.video.kanso' else _REPO_ROOT
                return ''

        class _TrackedWindow:
            _props = {}

            def __init__(self, wid=10000):
                self.wid = wid

            def getProperty(self, k):
                return self._props.get(k, '')

            def setProperty(self, k, v):
                self._props[k] = str(v)

            def clearProperty(self, k):
                self._props.pop(k, None)

        svc_mod = _load_service_entrypoint()

        # 1) Early-exit abort when plugin is not ready leaves 0 tracked Addon/Settings/Window handles
        with patch.object(svc_mod.xbmcaddon, 'Addon', _TrackedAddon), \
             patch('kanso_service.migration.xbmcaddon.Addon', _TrackedAddon), \
             patch.object(svc_mod, '_wait_for_compatible_plugin', return_value=None):
            res_early = svc_mod.run_service_loop(monitor=None, max_wait_s=0.1)
        self.assertFalse(res_early)
        surviving_early = [o for o in gc.get_objects() if isinstance(o, (_TrackedAddon, _TrackedSettings, _TrackedWindow))]
        self.assertEqual(surviving_early, [], f"Leaked SWIG handles on early exit: {surviving_early}")

        # 2) Normal service loop exit after standalone sync settings instantiated leaves 0 tracked handles
        class _OneTickMonitor(svc_daemon.Monitor):
            def __init__(self):
                super().__init__()
                self._ticks = 0

            def abortRequested(self):
                return self._ticks >= 1

            def waitForAbort(self, t=0):
                self._ticks += 1
                return True

        control.release_kodi_proxies()
        with patch.object(svc_mod.xbmcaddon, 'Addon', _TrackedAddon), \
             patch('kanso_service.migration.xbmcaddon.Addon', _TrackedAddon), \
             patch('kanso_service.settings_proxy.xbmcaddon.Addon', _TrackedAddon), \
             patch('kanso_service.settings_proxy.xbmcgui.Window', _TrackedWindow), \
             patch.object(svc_daemon, 'Monitor', _OneTickMonitor), \
             patch.object(svc_daemon, 'prefetch_watchlist'), \
             patch.object(svc_daemon, 'prefetch_calendar'), \
             patch.object(svc_daemon, 'refresh_apis'), \
             patch.object(svc_daemon, 'sync_watchlist'), \
             patch.object(_sync, '_maybe_sync_daily_mappings'), \
             patch.object(_sync, 'update_dub_json'), \
             patch('resources.lib.ui.domains.refresh_domains'):
            # Simulate mixed-version boot touching standalone SettingsRouter before teardown
            _sync._default_settings().getBool('general.standby_throttling', True)
            _sync._default_settings().homeWindow.setProperty('kanso.test_prop', '1')
            res_ok = svc_mod.run_service_loop(monitor=None, max_wait_s=5.0)
        self.assertTrue(res_ok)
        surviving = [o for o in gc.get_objects() if isinstance(o, (_TrackedAddon, _TrackedSettings, _TrackedWindow))]
        self.assertEqual(surviving, [], f"Leaked SWIG handles on service shutdown: {surviving}")

    def test_audit_onn_logs_timestamp_cursor_survives_log_rotation(self):
        import tempfile
        from scripts import audit_onn_logs

        with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8') as tf:
            tf.write(
                '| Field | Value |\n|---|---|\n'
                '| Log session started | 2026-12-01 11:15:03 |\n'
                '| **Last line reviewed** | **2026-12-01 14:00:00.500** |\n'
                '| **Next review offset** | **50000** |\n'
            )
            concerns_path = tf.name
        try:
            self.assertEqual(audit_onn_logs.read_concerns_last_reviewed(concerns_path), '2026-12-01 14:00:00.500')
            log_text = (
                '2026-12-01 13:59:59.000 T:1 error <general>: KANSO (1): old error before cursor\n'
                '2026-12-01 14:00:00.500 T:1 error <general>: KANSO (1): exact boundary line\n'
                '2026-12-01 14:00:00.501 T:2 info <general>: KANSO (2): new line after cursor\n'
                '    continuation line for new entry\n'
            )
            rep = audit_onn_logs.analyze_log_text(log_text, requested_offset=0, since_timestamp='2026-12-01 14:00:00.500')
            self.assertEqual(rep['counts']['otaku_errors'], 0)
            self.assertEqual(rep['total_lines'], 2)
            self.assertEqual(rep['last_timestamp'], '2026-12-01 14:00:00.501')
        finally:
            if os.path.exists(concerns_path):
                os.remove(concerns_path)

    def test_addon_proxy_and_service_import_survive_mid_upgrade_plugin_swap(self):
        """v6.10.3 regression: _AddonProxy.getSetting/setSetting fail soft and service._import_plugin_modules
        retries across transient mid-swap AddonManager unregistration without crashing the service daemon."""
        from kanso_service import settings_proxy

        # 1) Layer 2: _AddonProxy fails soft when companion is transiently unregistered
        proxy = settings_proxy._AddonProxy('plugin.video.kanso')
        with patch('kanso_service.migration.is_addon_registered', return_value=False):
            self.assertEqual(proxy.getSetting('interface.icons'), '')
            self.assertIsNone(proxy.setSetting('interface.icons', 'Default'))

        # 2) Layer 3: _import_plugin_modules retries across transient unregistration and succeeds once registered
        svc_mod = _load_service_entrypoint()
        reg_checks = {'n': 0}

        def _flaky_registered(aid):
            reg_checks['n'] += 1
            return reg_checks['n'] >= 2

        mock_mon = MagicMock()
        mock_mon.abortRequested.return_value = False
        mock_mon.waitForAbort.return_value = False
        with patch('kanso_service.migration.is_addon_registered', side_effect=_flaky_registered):
            res = svc_mod._import_plugin_modules(mock_mon, max_wait_s=5.0)
        self.assertIsNotNone(res)
        self.assertEqual(len(res), 3)
        self.assertEqual(reg_checks['n'], 2)
        mock_mon.waitForAbort.assert_called_once_with(1.0)

        # 3) Negative: aborts immediately if Kodi requests shutdown during swap retry
        mock_mon_abort = MagicMock()
        mock_mon_abort.abortRequested.return_value = False
        mock_mon_abort.waitForAbort.return_value = True
        with patch('kanso_service.migration.is_addon_registered', return_value=False):
            res_abort = svc_mod._import_plugin_modules(mock_mon_abort, max_wait_s=5.0)
        self.assertIsNone(res_abort)


class TestAnimePaheMirrorFallbackAndFlareSolverr(unittest.TestCase):
    """Item #2: AnimePahe rotates mirrors + translate.goog with 900s cooldown & attempts FlareSolverr on CF 403."""

    def setUp(self):
        domains.adaptive_circuit_breaker.reset()
        domains.clear_mirror_failures()

    def tearDown(self):
        domains.adaptive_circuit_breaker.reset()
        domains.clear_mirror_failures()

    def test_browserbase_get_request_joins_translate_goog_params_with_ampersand(self):
        captured = {}
        fake_resp = MagicMock()
        fake_resp.text = '{"data": []}'

        def _fake_get(url, headers=None):
            captured['url'] = url
            return fake_resp

        bb = BrowserBase.BrowserBase()
        with patch.object(client, 'get', side_effect=_fake_get):
            res = bb._get_request(
                'https://animepahe-pw.translate.goog/api?_x_tr_sl=auto&_x_tr_tl=en',
                data={'m': 'search', 'q': 'Bleach'},
            )
        self.assertEqual(res, '{"data": []}')
        self.assertIn('?_x_tr_sl=auto&_x_tr_tl=en&m=search&q=Bleach', captured['url'])
        self.assertEqual(captured['url'].count('?'), 1)

    def test_animepahe_rotates_to_healthy_mirror_with_900s_cooldown(self):
        src = animepahe.Sources()
        called_urls = []

        def _fake_query(api_url, headers, query_title):
            called_urls.append(api_url)
            if 'animepahe.pw' in api_url:
                return None, False
            return [{'title': 'Bleach', 'year': 2004, 'session': 'sess-123'}], True

        with patch.object(src, '_collect_search_titles', return_value=(['Bleach'], {})), \
             patch.object(src, '_resolve_session_from_malsync', return_value=None), \
             patch.object(src, '_query_search_api', side_effect=_fake_query), \
             patch.object(src, '_process_ap', return_value=[{'provider': 'animepahe', 'hash': 'ok'}]):
            results = src.get_sources(269, 100)

        self.assertEqual(len(results), 1)
        self.assertGreaterEqual(len(called_urls), 2)
        self.assertIn('animepahe.pw', called_urls[0])
        self.assertFalse(domains.is_mirror_healthy('https://animepahe.pw/'))

    def test_client_request_attempts_flaresolverr_on_animepahe_cf_403_when_enabled(self):
        """Verify client.get() invokes FlareSolverr cfcookie on Cloudflare 403 when fs_enable=True."""
        import urllib.error
        from io import BytesIO

        cf_html = b'<html><head><title>Just a moment...</title></head><body>cloudflare</body></html>'
        err_403 = urllib.error.HTTPError(
            'https://animepahe.pw/api?m=search&q=Bleach',
            403,
            'Forbidden',
            {'Server': 'cloudflare'},
            BytesIO(cf_html),
        )
        fake_solver = MagicMock()
        fake_solver.solve_request.return_value = {
            'status': 200,
            'body': '{"data": [{"title": "Bleach"}]}',
            'cookie': 'cf_clearance=ok',
        }

        def _bool_cfg(k, default=False):
            return k == 'fs_enable'

        with patch('urllib.request.OpenerDirector.open', side_effect=err_403), \
             patch.object(control, 'getBool', side_effect=_bool_cfg), \
             patch.object(client, 'cfcookie', return_value=fake_solver), \
             patch.object(domains.adaptive_circuit_breaker, 'is_tripped', return_value=False), \
             patch.object(domains.adaptive_circuit_breaker, 'record_failure'):
            resp = client.get('https://animepahe.pw/api?m=search&q=Bleach')

        fake_solver.solve_request.assert_called_once()
        self.assertIsNotNone(resp)
        self.assertIn('Bleach', resp.text)


class TestSubtitleAutoAttemptsAndFailoverAndCoercion(unittest.TestCase):
    """Items #3, #4, #5: Subtitle 10-attempt budget, buffer_stall no-backup guard, None string coercion."""

    def test_auto_download_subtitles_succeeds_after_6_mismatches_and_dedups_urls(self):
        candidates = [
            SubtitleResult('subsource', f'Pack_{i}.zip', f'Pack_{i}.zip', 'English', 'en', f'https://sub/{i}', auto_identified=True)
            for i in range(7)
        ]
        # Duplicate URL on #1 should be skipped without burning an attempt
        candidates.insert(1, SubtitleResult('subsource', 'Dup.zip', 'Dup.zip', 'English', 'en', 'https://sub/0', auto_identified=True))

        meta = VideoMeta(title='Bleach', tvshow='Bleach', season=1, episode=75, preferred_lang='en')
        mock_player = MagicMock()
        mock_player.isPlaying.return_value = True
        mock_player.getTime.return_value = 0.0

        dl_calls = []

        def _fake_download(cand, m, s):
            dl_calls.append(cand.download_url)
            if cand.download_url == 'https://sub/6':
                return '/tmp/bleach_75.ass'
            return None

        with patch.object(subtitles, 'search_subtitles', return_value=candidates), \
             patch.object(subtitles, 'download_subtitle', side_effect=_fake_download), \
             patch.object(subtitles.xbmc, 'Player', return_value=mock_player), \
             patch.object(control, 'setGlobalProp'), \
             patch.object(control, 'notify'):
            ok = subtitles.auto_download_subtitles(meta=meta, settings={'subtitles.auto_search': True, 'subtitles.auto_download': True})

        self.assertTrue(ok)
        self.assertEqual(len(dl_calls), 7)
        self.assertEqual(dl_calls[-1], 'https://sub/6')

    def test_buffer_stall_without_backup_does_not_trip_circuit_breaker(self):
        domains.adaptive_circuit_breaker.reset()
        wp = player.WatchlistPlayer()
        wp.mal_id = 269
        wp.episode = 98
        wp.current_time = 120
        wp.path = 'https://fetch.nexabloom.top/anime/abc/master.m3u8'

        ctx = {
            'active_host': 'fetch.nexabloom.top',
            'active_url': wp.path,
            'sources': [{'hash': wp.path, 'provider': 'hianime'}],
            'candidate_index': 0,
        }
        with patch.object(database, 'get_playback_failover_context', return_value=ctx), \
             patch('resources.lib.windows.resolver.resolve_failover_candidate', return_value=None), \
             patch.object(control, 'log_metric') as mock_metric:
            res = wp._attempt_midstream_failover('buffer_stall')

        self.assertFalse(res)
        self.assertFalse(domains.adaptive_circuit_breaker.is_tripped('fetch.nexabloom.top', category='debrid'))
        mock_metric.assert_not_called()

    def test_xbmc_add_dir_never_passes_none_strings(self):
        mock_li = MagicMock()
        with patch('xbmcgui.ListItem', return_value=mock_li), \
             patch('xbmcplugin.addDirectoryItem', return_value=True):
            res = control.xbmc_add_dir(
                name=None,
                url=None,
                art={'thumb': None, 'poster': 'https://img/p.jpg'},
                info={'title': 'Test', 'code': None, 'hdrtype': 'hdr10'},
                draw_cm=[('Valid', 'action'), (None, 'bad')],
                bulk_add=True,
                isfolder=True,
                isplayable=False,
            )
        self.assertIsInstance(res[0], str)
        for call in mock_li.setProperty.call_args_list:
            self.assertIsNotNone(call[0][0])
            self.assertIsNotNone(call[0][1])
        cm_calls = mock_li.addContextMenuItems.call_args[0][0]
        self.assertEqual(len(cm_calls), 1)
        self.assertEqual(cm_calls[0][0], 'Valid')


class TestMemoryWatermarkHardwareScaling(unittest.TestCase):
    """Item #6: 900/2600 on <=2GB sticks; 1152/3400 on >2500MB RAM devices when default 900."""

    def _write_status(self, tmpdir, rss_mb, vmsize_mb):
        p = os.path.join(tmpdir, 'status')
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(f"VmSize:\t{int(vmsize_mb * 1024)} kB\nVmRSS:\t{int(rss_mb * 1024)} kB\n")
        return p

    def test_scales_to_1152_and_3400_on_3gb_device_without_triggering_at_1050_or_3250(self):
        control.clearGlobalProp('kanso.memory_pressure')
        with tempfile.TemporaryDirectory() as tmpdir:
            p = self._write_status(tmpdir, rss_mb=1050, vmsize_mb=3250)
            with patch.object(control, 'get_device_ram_mb', return_value=2912), \
                 patch.object(control, 'getInt', return_value=900):
                res = control.enforce_memory_watermark(status_path=p, force_32bit=True, trim_fn=lambda: False)
            self.assertFalse(res['triggered'])
            self.assertEqual(res['watermark_mb'], 1152.0)
            self.assertEqual(res['vmsize_guard_mb'], 3400.0)

            # Still triggers if RSS >= 1152 MB
            p_high = self._write_status(tmpdir, rss_mb=1180, vmsize_mb=3250)
            with patch.object(control, 'get_device_ram_mb', return_value=2912), \
                 patch.object(control, 'getInt', return_value=900):
                res_high = control.enforce_memory_watermark(status_path=p_high, force_32bit=True, trim_fn=lambda: False)
            self.assertTrue(res_high['triggered'])
        control.clearGlobalProp('kanso.memory_pressure')


class TestSubtitleServiceHlsNudge(unittest.TestCase):
    """Verify service.subtitles.kanso nudges HLS subtitle rendering after manual download."""

    def test_nudge_hls_subtitle_render_shows_subtitles_and_micro_seeks(self):
        sub_svc_path = os.path.join(os.path.dirname(_REPO_ROOT), 'service.subtitles.kanso', 'service.py')
        spec = importlib.util.spec_from_file_location('otaku_sub_service_test', sub_svc_path)
        sub_svc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sub_svc)

        mock_mon = MagicMock()
        mock_mon.waitForAbort.return_value = False
        mock_pl = MagicMock()
        mock_pl.isPlaying.return_value = True
        mock_pl.getTime.return_value = 320.0

        with patch.object(sub_svc.xbmc, 'Monitor', return_value=mock_mon), \
             patch.object(sub_svc.xbmc, 'Player', return_value=mock_pl):
            sub_svc._nudge_hls_subtitle_render(delay_s=0.0)
            import time
            deadline = time.monotonic() + 1.0
            while not mock_pl.seekTime.called and time.monotonic() < deadline:
                time.sleep(0.01)

        mock_pl.showSubtitles.assert_called_once_with(True)
        mock_pl.seekTime.assert_called_once_with(319.75)


class TestSeriesPlaybackProfilePrecedenceAndFillerSkip(unittest.TestCase):
    """Verify Series Playback Profile overrides global settings and filler skipping applies to playlist + pre-scrape."""

    def test_build_playlist_and_next_playable_episode_skip_bleach_ep64_filler_via_indexers_fallback(self):
        wp = player.WatchlistPlayer()
        wp.mal_id = 269
        wp.episode = 63
        wp.series_override = {'skip_filler_mode': 'skip'}
        # Episode rows lack inline 'filler' tag; mappings.db is empty; indexers.get_show_filler_data supplies it
        wp.episodes = [
            {'number': 63, 'kodi_meta': {}},
            {'number': 64, 'kodi_meta': {}},
            {'number': 65, 'kodi_meta': {}},
        ]

        added_urls = []
        with patch.object(database, 'get_mapping_filler_map', return_value={}), \
             patch.object(database, 'get_show', return_value={'kodi_meta': '{}'}), \
             patch.object(player.indexers, 'get_show_filler_data', return_value={63: 'Canon', 64: 'Filler', 65: 'Canon'}), \
             patch.object(player.indexers, 'process_episodes', side_effect=lambda eps, _: [{'name': f"Ep {e['number']}", 'url': f"play/269/{e['number']}", 'image': {}, 'info': {}, 'cm': [], 'isfolder': False, 'isplayable': True} for e in eps]), \
             patch.object(control, 'bulk_dir_list', side_effect=lambda vd, *a: [(f"plugin://{it['url']}", MagicMock()) for it in vd]), \
             patch.object(control.playList, 'add', side_effect=lambda url, listitem=None: added_urls.append(url)), \
             patch.object(control, 'getBool', side_effect=lambda k, default=False: k == 'playlist.unaired'):
            self.assertEqual(wp._get_next_playable_episode(63), 65)
            wp.build_playlist()

        self.assertEqual(added_urls, ['plugin://play/269/65'])

    def test_series_override_keep_overrides_global_skip_filler(self):
        wp = player.WatchlistPlayer()
        wp.mal_id = 269
        wp.series_override = {'skip_filler_mode': 'keep'}
        with patch.object(control, 'getBool', return_value=True):
            skip_f, skip_m = wp._resolve_filler_skip_flags()
        self.assertFalse(skip_f)
        self.assertFalse(skip_m)

    def test_sort_sources_series_overrides_and_fallbacks_when_no_matches(self):
        from resources.lib import pages

        sources = [
            {'release_title': '[Judas] Bleach - 63 (1080p)', 'provider': 'nyaa', 'type': 'torrent', 'relevance': 150, 'quality': 3, 'size': '300 MB', 'byte_size': 300},
            {'release_title': '[SubsPlease] Bleach - 63 (1080p)', 'provider': 'animetosho', 'type': 'torrent', 'relevance': 150, 'quality': 3, 'size': '400 MB', 'byte_size': 400},
        ]

        # 1) Series preferred_provider + preferred_group override global settings when sources exist
        ov_hit = {'preferred_provider': 'animetosho', 'preferred_group': 'SubsPlease', 'excluded_groups': ''}
        with patch.object(database, 'get_series_override', return_value=ov_hit), \
             patch.object(database, 'get_last_played_source', return_value=None), \
             patch.object(control, 'getSetting', side_effect=lambda k, *a, **kw: 'Judas' if k == 'general.release_group.preferred' else ''), \
             patch.object(control, 'getBool', return_value=False), \
             patch.object(control, 'getInt', side_effect=lambda k, *a, **kw: 4 if k == 'general.maxResolution' else 0):
            ranked = pages.Sources.sortSources(list(sources), [], [], [], [], 'tv', 1440, mal_id=269, show_title='Bleach')
        self.assertEqual(ranked[0]['provider'], 'animetosho')

        # 2) Series preferred_provider + preferred_group with NO matching sources fall back cleanly to available sources & SmartPlay
        ov_miss = {'preferred_provider': 'nekobt', 'preferred_group': 'NonExistentGroup', 'excluded_groups': ''}
        with patch.object(database, 'get_series_override', return_value=ov_miss), \
             patch.object(database, 'get_last_played_source', return_value={'provider': 'nyaa', 'type': 'embed', 'lang': 2}), \
             patch.object(control, 'getSetting', return_value=''), \
             patch.object(control, 'getBool', side_effect=lambda k, *a, **kw: k in ('general.smartplay', 'smartplay.prefer_same_embed')), \
             patch.object(control, 'getInt', side_effect=lambda k, *a, **kw: 4 if k == 'general.maxResolution' else 0):
            embed_sources = [dict(s, type='embed', lang=2) for s in sources]
            fallback = pages.Sources.sortSources(embed_sources, [], [], [], [], 'tv', 1440, mal_id=269, show_title='Bleach')
        self.assertEqual(len(fallback), 2)
        self.assertEqual(fallback[0]['provider'], 'nyaa')

    def test_series_sub_override_allows_autodownload_over_english_dub(self):
        wp = player.WatchlistPlayer()
        wp._series_sub_override = True
        wp._series_sub_mode_override = False
        with patch.object(control, 'getBool', side_effect=lambda k, default=False: k in ('subtitles.enabled', 'subtitles.auto_search')), \
             patch('resources.lib.subtitles.auto_download_subtitles', return_value=True) as mock_auto:
            ok = wp._trigger_auto_subtitle_download(preferred_subtitle_lang='eng', is_eng_audio=True)
        self.assertTrue(ok)
        mock_auto.assert_called_once()

    def test_ensure_otaku_playlist_replaces_kodi_autoplaynextitem_playlist(self):
        wp = player.WatchlistPlayer()
        wp.mal_id = 269
        wp.episode = 63
        wp.media_type = 'episode'
        wp.episodes = [{'number': 63}, {'number': 64}, {'number': 65}]

        props = {}
        rpc_calls = []

        def fake_jsonrpc(payload_str):
            rpc_calls.append(json.loads(payload_str))
            return '{"id":1,"jsonrpc":"2.0","result":"OK"}'

        with patch.object(player.playList, 'size', return_value=3), \
             patch.object(player.playList, 'getposition', return_value=0), \
             patch.object(control.playerWindow, 'getProperty', side_effect=lambda k: props.get(k, '')), \
             patch.object(control.playerWindow, 'setProperty', side_effect=lambda k, v: props.__setitem__(k, v)), \
             patch.object(player.xbmc, 'executeJSONRPC', side_effect=fake_jsonrpc), \
             patch.object(wp, 'build_playlist') as mock_build:
            wp._ensure_otaku_playlist()

        self.assertEqual(
            [c['params']['position'] for c in rpc_calls if c['method'] == 'Playlist.Remove'],
            [2, 1],
        )
        mock_build.assert_called_once()

        # Once kanso.playlist.built_mal_id matches, subsequent episodes must not trim/rebuild
        props['kanso.playlist.built_mal_id'] = '269'
        rpc_calls.clear()
        mock_build.reset_mock()
        with patch.object(player.playList, 'size', return_value=2), \
             patch.object(player.playList, 'getposition', return_value=1), \
             patch.object(control.playerWindow, 'getProperty', side_effect=lambda k: props.get(k, '')), \
             patch.object(player.xbmc, 'executeJSONRPC', side_effect=fake_jsonrpc), \
             patch.object(wp, 'build_playlist') as mock_build2:
            wp._ensure_otaku_playlist()

        self.assertEqual(rpc_calls, [])
        mock_build2.assert_not_called()

    def test_safe_seek_time_handles_eof_runtime_error(self):
        wp = player.WatchlistPlayer()
        wp._playback_stopped = False

        # 1) RuntimeError from Kodi when playback ended right before seekTime()
        with patch.object(wp, 'isPlaying', return_value=True), \
             patch.object(wp, 'seekTime', side_effect=RuntimeError('Kodi is not playing any media file')):
            self.assertFalse(wp._safe_seek_time(1442))

        # 2) Not playing -> skips seekTime altogether
        with patch.object(wp, 'isPlaying', return_value=False), \
             patch.object(wp, 'seekTime') as mock_seek:
            self.assertFalse(wp._safe_seek_time(1442))
            mock_seek.assert_not_called()

        # 3) Active playback -> performs seekTime and returns True
        with patch.object(wp, 'isPlaying', return_value=True), \
             patch.object(wp, 'seekTime') as mock_seek:
            self.assertTrue(wp._safe_seek_time(1442))
            mock_seek.assert_called_once_with(1442)


if __name__ == '__main__':
    unittest.main()
