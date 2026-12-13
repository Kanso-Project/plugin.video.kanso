# Standardized Otaku Test Bootstrap
import os
import sys

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # Centralized Kodi mock harness  # noqa: F401

import unittest
from unittest.mock import patch, MagicMock
import xbmc
import xbmcgui
import xbmcaddon
from resources.lib.ui import control, database


class TestCPythonInvokerLifecycle(unittest.TestCase):

    def test_window_proxy(self):
        """Test _WindowProxy delegates correctly to xbmcgui.Window without holding static SWIG wrappers."""
        win_proxy = control._WindowProxy(10000)
        self.assertIsNone(win_proxy._cached)
        win_proxy.setProperty('test_key', 'test_val')
        self.assertIsNotNone(win_proxy._cached)
        self.assertEqual(win_proxy.getProperty('test_key'), 'test_val')
        self.assertEqual(control.homeWindow.getProperty('test_key'), 'test_val')

        win_proxy.clearProperty('test_key')
        self.assertEqual(win_proxy.getProperty('test_key'), '')

        win_proxy.setProperty('bulk_1', '1')
        win_proxy.setProperty('bulk_2', '2')
        win_proxy.clearProperties()
        self.assertEqual(win_proxy.getProperty('bulk_1'), '')
        self.assertEqual(win_proxy.getProperty('bulk_2'), '')

        # Assert cleanup resets cached SWIG wrapper to None
        win_proxy.cleanup()
        self.assertIsNone(win_proxy._cached)

        # Assert database memory cache uses the proxy rather than leaking a static Window
        self.assertIs(database._window, control.homeWindow)

    def test_playlist_proxy(self):
        """Test _PlayListProxy delegates correctly to xbmc.PlayList without persistent SWIG wrapper leaks."""
        pl_proxy = control._PlayListProxy(xbmc.PLAYLIST_VIDEO)
        self.assertIsNone(pl_proxy._cached)
        pl_proxy.clear()
        self.assertIsNotNone(pl_proxy._cached)
        self.assertEqual(pl_proxy.size(), 0)
        self.assertEqual(len(pl_proxy), 0)

        item = xbmcgui.ListItem(label='Ep 1')
        pl_proxy.add('http://example.com/stream1.mkv', item)
        self.assertEqual(pl_proxy.size(), 1)
        self.assertEqual(len(pl_proxy), 1)

        first_entry = pl_proxy[0]
        self.assertEqual(first_entry[0], 'http://example.com/stream1.mkv')
        self.assertEqual(first_entry[1].getLabel(), 'Ep 1')

        self.assertEqual(pl_proxy.getposition(), 0)
        self.assertTrue(hasattr(pl_proxy, '_get_pl'))

        # Also verify control.playList matches
        self.assertEqual(control.playList.size(), 1)
        control.playList.clear()
        self.assertEqual(control.playList.size(), 0)

        # Assert cleanup resets cached SWIG wrapper to None
        pl_proxy.cleanup()
        self.assertIsNone(pl_proxy._cached)

    def test_progress_dialog_proxy(self):
        """Test _ProgressDialogProxy lifecycle, lazy creation, and explicit teardown to None."""
        prog = control._ProgressDialogProxy()
        self.assertIsNone(prog._dialog)

        # Before create, safe defaults
        self.assertFalse(prog.iscanceled())
        prog.update(50, 'halfway')  # should not crash
        prog.close()  # should not crash
        self.assertIsNone(prog._dialog)

        # Create progress dialog
        prog.create('Otaku Sync', 'Syncing watch history...')
        self.assertIsNotNone(prog._dialog)
        self.assertFalse(prog.iscanceled())

        prog.update(75, 'Almost done')
        self.assertEqual(prog._dialog._pct, 75)

        # Close and cleanup release underlying SWIG reference
        prog.cleanup()
        self.assertIsNone(prog._dialog)

    def test_settings_and_addon_proxy(self):
        """Test _SettingsProxy and _AddonProxy delegating without holding persistent SWIG objects."""
        addon = control._AddonProxy(control.ADDON_ID)
        self.assertIsNone(addon._cached)
        self.assertEqual(addon.getAddonInfo('id'), control.ADDON_ID)
        self.assertIsNotNone(addon._cached)
        self.assertIsInstance(addon.getLocalizedString(32000), str)

        settings = addon.getSettings()
        self.assertIsInstance(settings, control._SettingsProxy)
        self.assertIsNone(settings._cached)
        self.assertIsInstance(settings.getString('general.source'), str)
        self.assertIsNotNone(settings._cached)
        self.assertIsInstance(control.settings.getBool('general.autostart'), bool)
        self.assertIsInstance(control.settings.getInt('general.timeout'), int)
        self.assertIsInstance(control.settings.getNumber('general.timeout'), (int, float))

        # Test list setters/getters
        control.settings.setStringList('test.list', ['a', 'b'])
        self.assertEqual(control.settings.getStringList('test.list'), ['a', 'b'])

        addon.cleanup()
        settings.cleanup()
        self.assertIsNone(addon._cached)
        self.assertIsNone(settings._cached)

    def test_settings_cache_priority_and_eviction(self):
        """Test in-memory settings cache priority, typed resolution, and cache eviction."""
        control.clearSettingsCache()

        # 1. String setting
        control.setSetting('test.str', 'hello')
        self.assertEqual(control.getSetting('test.str'), 'hello')
        self.assertIn('s_test.str', control._settings_cache)

        # 2. Boolean setting
        control.setBool('test.bool', True)
        self.assertTrue(control.getBool('test.bool'))
        self.assertIn('b_test.bool', control._settings_cache)

        # 3. Integer setting
        control.setInt('test.int', 42)
        self.assertEqual(control.getInt('test.int'), 42)
        self.assertIn('i_test.int', control._settings_cache)

        # 4. Number / Float setting
        control.setNumber('test.num', 3.14)
        self.assertAlmostEqual(control.getNumber('test.num'), 3.14, places=2)
        self.assertIn('n_test.num', control._settings_cache)

        # 5. List settings
        control.setStringList('test.slist', ['one', 'two'])
        self.assertEqual(control.getStringList('test.slist'), ['one', 'two'])
        self.assertIn('sl_test.slist', control._settings_cache)

        control.setBoolList('test.blist', [True, False])
        self.assertEqual(control.getBoolList('test.blist'), [True, False])
        self.assertIn('bl_test.blist', control._settings_cache)

        control.setIntList('test.ilist', [1, 2, 3])
        self.assertEqual(control.getIntList('test.ilist'), [1, 2, 3])
        self.assertIn('il_test.ilist', control._settings_cache)

        control.setNumberList('test.nlist', [1.1, 2.2])
        self.assertEqual(control.getNumberList('test.nlist'), [1.1, 2.2])
        self.assertIn('nl_test.nlist', control._settings_cache)

        # 6. Test eviction on update
        control.setBool('test.bool', False)
        self.assertFalse(control.getBool('test.bool'))

        # 7. Test clearSettingsCache
        control.clearSettingsCache()
        self.assertEqual(len(control._settings_cache), 0)

    def test_control_cleanup(self):
        """Test control.cleanup explicitly shuts down open dialogs, resets all proxies, and frees memory."""
        control.progressDialog.create('Cleanup Test', 'Working...')
        self.assertIsNotNone(control.progressDialog._dialog)

        # Populate settings and session caches
        control.getSetting('general.source')
        control.homeWindow.getProperty('test_prop')
        control.playList.size()
        control.ADDON.getAddonInfo('id')
        control.settings.getBool('general.autostart')

        self.assertIsNotNone(control.homeWindow._cached)
        self.assertIsNotNone(control.playList._cached)
        self.assertIsNotNone(control.ADDON._cached)
        self.assertIsNotNone(control.settings._cached)
        self.assertGreater(len(control._settings_cache), 0)

        with patch('resources.lib.ui.control.clean_memory') as mock_clean:
            control.cleanup()
            self.assertIsNone(control.progressDialog._dialog)
            self.assertIsNone(control.homeWindow._cached)
            self.assertIsNone(control.playList._cached)
            self.assertIsNone(control.ADDON._cached)
            self.assertIsNone(control.settings._cached)
            self.assertEqual(len(control._settings_cache), 0)
            mock_clean.assert_called_once()

    def test_set_videotags_hdr_migration(self):
        """Test Kodi 22 setHdrType and backward compatible ListItem VideoResolution.HDRType property."""
        li_hdr10 = xbmcgui.ListItem('HDR10 Anime')
        control.set_videotags(li_hdr10, {'title': 'HDR10 Anime', 'hdr_type': 'hdr10'})
        vtag_hdr10 = li_hdr10.getVideoInfoTag()
        self.assertEqual(vtag_hdr10.getHdrType(), 1)
        self.assertEqual(li_hdr10.getProperty('VideoResolution.HDRType'), 'hdr10')

        li_dv = xbmcgui.ListItem('Dolby Vision Anime')
        control.set_videotags(li_dv, {'title': 'DV Anime', 'hdr': 'dolbyvision'})
        vtag_dv = li_dv.getVideoInfoTag()
        self.assertEqual(vtag_dv.getHdrType(), 3)
        self.assertEqual(li_dv.getProperty('VideoResolution.HDRType'), 'dolbyvision')

        li_dv_short = xbmcgui.ListItem('DV Short Anime')
        control.set_videotags(li_dv_short, {'title': 'DV Short Anime', 'hdr_type': 'dv'})
        vtag_dv_short = li_dv_short.getVideoInfoTag()
        self.assertEqual(vtag_dv_short.getHdrType(), 3)
        self.assertEqual(li_dv_short.getProperty('VideoResolution.HDRType'), 'dv')

    def test_kodi22_videotags_metadata_extensions(self):
        """Test Kodi 22 InfoTagVideo SeasonPlot, AvailableFanart, bidirectional Year fallback, and strict typing."""
        # Test Year fallback from Premiered (and Premiered fallback from Year)
        li_prem = xbmcgui.ListItem('Fall Show')
        control.set_videotags(li_prem, {'title': 'Fall Show', 'premiered': '2024-10-15'})
        vtag_prem = li_prem.getVideoInfoTag()
        self.assertEqual(vtag_prem.getYear(), 2024)
        self.assertEqual(vtag_prem.getPremiered(), '2024-10-15')

        li_year = xbmcgui.ListItem('Spring Show')
        control.set_videotags(li_year, {'title': 'Spring Show', 'year': '2025'})
        vtag_year = li_year.getVideoInfoTag()
        self.assertEqual(vtag_year.getYear(), 2025)
        self.assertEqual(vtag_year.getPremiered(), '2025-01-01')

        # Test SeasonPlot & AvailableFanart
        li_full = xbmcgui.ListItem('Full Metadata Anime')
        control.set_videotags(li_full, {
            'title': 'Full Show',
            'season_plot': 'Season 2 follows the journey...',
            'available_fanart': ['http://example.com/fanart1.jpg', 'http://example.com/fanart2.jpg'],
            'mpaa': 'TV-14',
            'status': 'Continuing',
            'plot': 'Show plot description',
        })
        vtag_full = li_full.getVideoInfoTag()
        self.assertEqual(vtag_full.getSeasonPlot(), 'Season 2 follows the journey...')
        self.assertEqual(len(vtag_full.getAvailableFanart()), 2)
        self.assertEqual(li_full.getProperty('SeasonPlot'), 'Season 2 follows the journey...')

        # Test strict type coercion with None/unclean fields (must never raise exceptions)
        li_dirty = xbmcgui.ListItem('Dirty Metadata Show')
        control.set_videotags(li_dirty, {
            'title': 12345,  # non-string title
            'plot': None,
            'year': 'invalid_year',
            'rating': None,
            'studio': [None, 'MAPPA', ''],
            'country': None,
            'trailer': None,
        })
        vtag_dirty = li_dirty.getVideoInfoTag()
        self.assertEqual(vtag_dirty.getTitle(), '12345')
        self.assertEqual(vtag_dirty.getStudios(), ['MAPPA'])

    def test_kodi22_power_and_cec_helpers(self):
        """Test Kodi 22 native device power state, CEC adapters, and database name helpers."""
        self.assertEqual(control.get_device_power_status(), 'on')
        self.assertFalse(control.is_device_in_standby())
        self.assertEqual(control.get_cec_adapter_names(), [])

        # Test mock power status
        with patch.object(xbmc, 'getDevicePowerStatus', return_value='standby', create=True):
            self.assertEqual(control.get_device_power_status(), 'standby')
            self.assertTrue(control.is_device_in_standby())

        # Test get_database_name resolution
        db_name = control.get_database_name('video')
        self.assertTrue('MyVideos' in db_name or db_name.endswith('.db'))

    def test_kodi22_bcp47_subtitle_precision(self):
        """Test exact BCP 47 matching bonus in score_subtitle_stream."""
        from resources.lib.ui.player import score_subtitle_stream
        sub_pt_br = {'language': 'pt-br', 'name': 'Portuguese (Brazil)'}
        sub_pt_pt = {'language': 'pt-pt', 'name': 'Portuguese (Portugal)'}

        score_br = score_subtitle_stream(sub_pt_br, target_mode='dialog', preferred_lang='pt-br')
        score_pt = score_subtitle_stream(sub_pt_pt, target_mode='dialog', preferred_lang='pt-br')

        # Exact BCP 47 match must outscore generic family match by +200
        self.assertGreater(score_br, score_pt)
        self.assertEqual(score_br - score_pt, 200)

    def test_window_property_64kb_ceiling_guard(self):
        """Properties exceeding 64KB (65536 bytes) must be rejected to prevent heap fragmentation."""
        oversized_data = 'x' * 65537
        control.setGlobalProp('test.oversized', oversized_data)
        self.assertEqual(control.getGlobalProp('test.oversized'), '')

        valid_data = 'x' * 65536
        control.setGlobalProp('test.valid', valid_data)
        self.assertEqual(control.getGlobalProp('test.valid'), valid_data)
        control.homeWindow.clearProperty('test.valid')

    def test_safe_json_sentinel_and_types(self):
        """control.safe_json parses responses, str, bytes, and respects explicit default=None."""
        # 1. Default fallback is empty dict when not specified
        self.assertEqual(control.safe_json(None), {})
        self.assertEqual(control.safe_json(''), {})
        self.assertEqual(control.safe_json('invalid json {'), {})

        # 2. Explicit default=None is respected
        self.assertIsNone(control.safe_json(None, default=None))
        self.assertIsNone(control.safe_json('invalid json', default=None))

        # 3. Explicit default=[] is respected
        self.assertEqual(control.safe_json(None, default=[]), [])
        self.assertEqual(control.safe_json('invalid json', default=[]), [])

        # 4. Valid str and bytes
        self.assertEqual(control.safe_json('{"key": "value"}'), {"key": "value"})
        self.assertEqual(control.safe_json(b'{"key": 123}'), {"key": 123})

        # 5. Object with .json() method (e.g., Response)
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"status": "ok"}
        self.assertEqual(control.safe_json(mock_resp), {"status": "ok"})

        mock_err_resp = MagicMock()
        mock_err_resp.json.side_effect = ValueError("Corrupt")
        self.assertEqual(control.safe_json(mock_err_resp, default=None), None)

    def test_defensive_setting_accessors_edge_cases(self):
        """Defensive setting accessors handle None and invalid types without throwing."""
        # setInt with None or non-integer
        control.setInt('edge.int', None)
        self.assertEqual(control.getInt('edge.int'), 0)
        control.setInt('edge.int', 'not_a_number')
        self.assertEqual(control.getInt('edge.int'), 0)

        # setNumber with None or non-float
        control.setNumber('edge.num', None)
        self.assertEqual(control.getNumber('edge.num'), 0.0)
        control.setNumber('edge.num', 'invalid_float')
        self.assertEqual(control.getNumber('edge.num'), 0.0)

        # setString with None
        control.setString('edge.str', None)
        self.assertEqual(control.getSetting('edge.str'), '')

        # setStringList / setIntList / setBoolList / setNumberList with None or bad items
        control.setStringList('edge.slist', None)
        self.assertEqual(control.getStringList('edge.slist'), [])

        control.setIntList('edge.ilist', [1, 'bad', 3])
        self.assertEqual(control.getIntList('edge.ilist'), [1, 0, 3])

        control.setBoolList('edge.blist', [1, 0, 'yes', ''])
        self.assertEqual(control.getBoolList('edge.blist'), [True, False, True, False])

        control.setNumberList('edge.nlist', [1.5, 'bad', 3.0])
        self.assertEqual(control.getNumberList('edge.nlist'), [1.5, 0.0, 3.0])

    def test_language_and_addon_info_cache_and_hot_update_resilience(self):
        """control.language/addonInfo reuse ADDON proxy, cache strings, and survive transient hot-update unregistration."""
        import os
        import runpy
        import xbmcplugin

        control.release_kodi_proxies()
        self.assertEqual(len(control._lang_cache), 0)

        # 1. language() caches per-session via ADDON and clears on release_kodi_proxies()
        with patch.object(control.ADDON, 'getLocalizedString', return_value='CachedLabel') as mock_loc:
            self.assertEqual(control.language(30001), 'CachedLabel')
            self.assertEqual(control.language(30001), 'CachedLabel')
            mock_loc.assert_called_once_with(30001)
        self.assertEqual(control._lang_cache.get(30001), 'CachedLabel')
        control.release_kodi_proxies()
        self.assertEqual(len(control._lang_cache), 0)

        # 2. Transient hot-update RuntimeError falls back to own-invoker Addon() or '' without poisoning cache
        own_addon = MagicMock()
        own_addon.getLocalizedString.return_value = 'OwnInvokerLabel'
        with patch.object(control.ADDON, 'getLocalizedString', side_effect=RuntimeError("Unknown addon id 'plugin.video.kanso'.")), \
             patch.object(control.xbmcaddon, 'Addon', return_value=own_addon):
            self.assertEqual(control.language(30002), 'OwnInvokerLabel')
        control.release_kodi_proxies()

        with patch.object(control.ADDON, 'getLocalizedString', side_effect=RuntimeError("Unknown addon id 'plugin.video.kanso'.")), \
             patch.object(control.xbmcaddon, 'Addon', side_effect=RuntimeError("Unknown addon id 'plugin.video.kanso'.")):
            self.assertEqual(control.language(30003), '')
        self.assertNotIn(30003, control._lang_cache)

        # 3. addonInfo() populates & falls back to _addon_info_cache during hot-update unregistration
        with patch.object(control.ADDON, 'getAddonInfo', return_value='1.3.10.piers.1'):
            self.assertEqual(control.addonInfo('version'), '1.3.10.piers.1')
        with patch.object(control.ADDON, 'getAddonInfo', side_effect=RuntimeError("Unknown addon id 'plugin.video.kanso'.")):
            self.assertEqual(control.addonInfo('version'), '1.3.10.piers.1')
            self.assertEqual(control.addonInfo('nonexistent_key'), '')

        # 4. default.py logs transient Unknown addon id hot-update races as warning (not unhandled error)
        default_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'default.py'))
        orig_argv = list(sys.argv)
        try:
            sys.argv = ['plugin://plugin.video.kanso/trending_this_season_tv_show', '156', '']
            with patch.object(control, 'init_session'), \
                 patch.object(control, 'cleanup'), \
                 patch.object(control, 'is_addon_visible', return_value=False), \
                 patch.object(control, 'is_interactive_video_nav', return_value=False), \
                 patch.object(control, 'has_active_modal_dialog', return_value=False), \
                 patch.object(control, 'getInt', return_value=0), \
                 patch.object(control, 'getBool', return_value=False), \
                 patch.object(control, 'getSetting', return_value=control.ADDON_VERSION), \
                 patch.object(control, 'log') as mock_log, \
                 patch.object(xbmcplugin, 'endOfDirectory') as mock_eod, \
                 patch('resources.lib.ui.router.ensure_route_loaded'), \
                 patch('resources.lib.ui.router.router_process', side_effect=RuntimeError("Unknown addon id 'plugin.video.kanso'.")):
                runpy.run_path(default_path, run_name='__main__')
            mock_eod.assert_called_with(156, succeeded=False)
            self.assertTrue(
                any(
                    len(c.args) >= 2 and 'Transient addon hot-update race' in str(c.args[0]) and c.args[1] == 'warning'
                    for c in mock_log.call_args_list
                ),
                f"Expected transient warning log, got: {mock_log.call_args_list}",
            )
            self.assertFalse(
                any(
                    len(c.args) >= 2 and 'Unhandled exception' in str(c.args[0]) and c.args[1] == 'error'
                    for c in mock_log.call_args_list
                ),
                f"Did not expect unhandled error log: {mock_log.call_args_list}",
            )
        finally:
            sys.argv = orig_argv


if __name__ == '__main__':
    unittest.main()