# -*- coding: utf-8 -*-
"""Unit tests for Wave 3 extracted control submodules: ui/kodi_dialogs.py & ui/system_info.py."""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TESTS_ROOT = os.path.dirname(_TEST_DIR)
_REPO_ROOT = os.path.dirname(_TESTS_ROOT)
_PLUGIN_ROOT = _REPO_ROOT
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from resources.lib.ui import control, kodi_dialogs, system_info


class TestKodiDialogsSubmodule(unittest.TestCase):
    def test_sanitize_dialog_text_strips_control_chars_and_null_bytes(self):
        raw = "  Hello\x00World\x07\x1b[COLOR red]Bold[/COLOR]  "
        self.assertEqual(kodi_dialogs.sanitize_dialog_text(raw), "HelloWorld[COLOR red]Bold[/COLOR]")
        self.assertEqual(kodi_dialogs.sanitize_dialog_text(raw, strip_formatting=True), "HelloWorldBold")

    def test_sanitize_dialog_text_edge_none_and_non_string(self):
        self.assertEqual(kodi_dialogs.sanitize_dialog_text(None), "")
        self.assertEqual(kodi_dialogs.sanitize_dialog_text(12345), "12345")

    def test_set_global_prop_rejects_payload_exceeding_64kb_ceiling(self):
        huge = "A" * 70000
        with patch.object(control, 'homeWindow') as mock_win, \
             patch.object(control, 'log') as mock_log:
            kodi_dialogs.setGlobalProp('kanso.test_huge', huge)
            mock_win.setProperty.assert_not_called()
            mock_log.assert_called_once()

    def test_set_global_prop_coerces_none_to_empty_string(self):
        with patch.object(control, 'homeWindow') as mock_win:
            kodi_dialogs.setGlobalProp('kanso.test_none', None)
            mock_win.setProperty.assert_called_once_with('kanso.test_none', '')

    def test_jsonrpc_malformed_response_returns_empty_dict(self):
        with patch('xbmc.executeJSONRPC', return_value='{not valid json'):
            result = kodi_dialogs.jsonrpc({'jsonrpc': '2.0', 'method': 'Ping', 'id': 1})
        self.assertEqual(result, {})

    def test_kodi_get_setting_propagates_control_jsonrpc_patch_and_handles_error(self):
        with patch.object(control, 'jsonrpc', return_value={'result': {'value': 64}}):
            self.assertEqual(kodi_dialogs.kodi_get_setting('filecache.memorysize'), 64)
        with patch.object(control, 'jsonrpc', side_effect=RuntimeError('rpc down')):
            self.assertEqual(kodi_dialogs.kodi_get_setting('filecache.memorysize'), '')

    def test_notify_uses_dynamic_default_icon_and_sanitizes_inputs(self):
        mock_dlg = MagicMock()
        with patch('xbmcgui.Dialog', return_value=mock_dlg), \
             patch.object(control, 'KANSO_LOGO3_PATH', '/mock/logo3.png'):
            kodi_dialogs.notify('Title\x00', 'Body\x07')
        mock_dlg.notification.assert_called_once_with('Title', 'Body', '/mock/logo3.png', 5000, False)

    def test_copy2clip_non_windows_returns_false(self):
        with patch.object(kodi_dialogs.sys, 'platform', 'linux'):
            self.assertFalse(kodi_dialogs.copy2clip('hello'))

    def test_get_payload_params_handles_queryless_and_query_urls(self):
        with patch.object(control, 'ADDON_ID', 'plugin.video.kanso'):
            payload, params = kodi_dialogs.get_payload_params('plugin://plugin.video.kanso/tools')
            self.assertEqual(payload, 'tools')
            self.assertEqual(params, {})
            payload2, params2 = kodi_dialogs.get_payload_params('plugin://plugin.video.kanso/play/1/2?resume=90')
            self.assertEqual(payload2, 'play/1/2')
            self.assertEqual(params2, {'resume': '90'})


class TestSystemInfoSubmodule(unittest.TestCase):
    def test_get_process_memory_mb_missing_or_corrupt_status_file(self):
        self.assertIsNone(system_info.get_process_memory_mb('/nonexistent/proc/status/file'))
        with tempfile.NamedTemporaryFile('w', delete=False) as tmp:
            tmp.write("Name:\tkodi\nVmRSS:\tnot_an_int kB\n")
            tmp_path = tmp.name
        try:
            self.assertIsNone(system_info.get_process_memory_mb(tmp_path))
        finally:
            os.unlink(tmp_path)

    def test_enforce_memory_watermark_64bit_is_noop(self):
        with tempfile.NamedTemporaryFile('w', delete=False) as tmp:
            tmp.write("VmRSS:\t2048000 kB\nVmSize:\t4096000 kB\n")
            tmp_path = tmp.name
        try:
            res = system_info.enforce_memory_watermark(status_path=tmp_path, force_32bit=False)
            self.assertFalse(res['is_32bit'])
            self.assertFalse(res['triggered'])
            self.assertEqual(res['action'], 'none')
        finally:
            os.unlink(tmp_path)

    def test_enforce_memory_watermark_3gb_scaling_and_hysteresis(self):
        with tempfile.NamedTemporaryFile('w', delete=False) as tmp_hi, \
             tempfile.NamedTemporaryFile('w', delete=False) as tmp_mid, \
             tempfile.NamedTemporaryFile('w', delete=False) as tmp_lo:
            # 1200 MB RSS -> above 1152 MB 3GB+ scaled watermark
            tmp_hi.write("VmRSS:\t1228800 kB\nVmSize:\t2048000 kB\n")
            # 1000 MB RSS -> ~86.8% of 1152 MB (above 85% hysteresis clear threshold)
            # 860 MB RSS -> ~89.6% of 960 MB (above 85% hysteresis threshold, remains throttled)
            tmp_mid.write("VmRSS:\t880640 kB\nVmSize:\t2048000 kB\n")
            # 750 MB RSS -> ~78.1% of 960 MB (below 85% hysteresis clear threshold)
            tmp_lo.write("VmRSS:\t768000 kB\nVmSize:\t2048000 kB\n")
            p_hi, p_mid, p_lo = tmp_hi.name, tmp_mid.name, tmp_lo.name
        try:
            props = {}
            with patch.object(control, 'get_device_ram_mb', return_value=2912), \
                 patch.object(control, 'getInt', return_value=900), \
                 patch.object(control, 'setGlobalProp', side_effect=lambda k, v: props.__setitem__(k, v)), \
                 patch.object(control, 'getGlobalProp', side_effect=lambda k: props.get(k, '')), \
                 patch.object(control, 'clearGlobalProp', side_effect=lambda k: props.pop(k, None)), \
                 patch.object(control, 'clean_memory'), \
                 patch.object(control, 'log'), \
                 patch.object(control, 'log_metric'):
                r_hi = system_info.enforce_memory_watermark(
                    status_path=p_hi, force_32bit=True, trim_fn=lambda: True
                )
                self.assertTrue(r_hi['triggered'])
                self.assertEqual(r_hi['watermark_mb'], 960.0)
                self.assertEqual(r_hi['vmsize_guard_mb'], 2900.0)
                self.assertEqual(r_hi['action'], 'throttle_gc_trim')
                self.assertEqual(props.get(system_info._MEMORY_PRESSURE_PROP), 'true')

                r_mid = system_info.enforce_memory_watermark(status_path=p_mid, force_32bit=True)
                self.assertFalse(r_mid['triggered'])
                self.assertFalse(r_mid['recovered'])
                self.assertEqual(props.get(system_info._MEMORY_PRESSURE_PROP), 'true')

                r_lo = system_info.enforce_memory_watermark(status_path=p_lo, force_32bit=True)
                self.assertTrue(r_lo['recovered'])
                self.assertEqual(r_lo['action'], 'hysteresis_cleared')
                self.assertNotIn(system_info._MEMORY_PRESSURE_PROP, props)
        finally:
            for p in (p_hi, p_mid, p_lo):
                os.unlink(p)

    def test_get_webpdb_port_redirects_adb_5555_and_invalid_values(self):
        self.assertEqual(system_info.get_webpdb_port(5555), 5566)
        self.assertEqual(system_info.get_webpdb_port(0), 5566)
        self.assertEqual(system_info.get_webpdb_port(-10), 5566)
        self.assertEqual(system_info.get_webpdb_port('not_a_port'), 5566)
        self.assertEqual(system_info.get_webpdb_port(5678), 5678)

    def test_webpdb_post_mortem_context_falls_back_to_null_context_on_import_error(self):
        with patch.object(control, '_load_webpdb', side_effect=ImportError('missing')):
            ctx = system_info.webpdb_post_mortem_context(5566)
        self.assertIsInstance(ctx, system_info._NullContext)
        with ctx as entered:
            self.assertIs(entered, ctx)

    def test_is_device_in_standby_kodi22_explicit_active_overrides_screensaver_and_kodi21_falls_back(self):
        with patch.object(control, 'getBool', return_value=True), \
             patch.object(control, '_query_kodi22_power_status', return_value=('on', True)), \
             patch('xbmc.getCondVisibility', return_value=True):
            self.assertFalse(system_info.is_device_in_standby())

        with patch.object(control, 'getBool', return_value=True), \
             patch.object(control, '_query_kodi22_power_status', return_value=('unknown', False)), \
             patch('xbmc.getCondVisibility', return_value=True):
            self.assertTrue(system_info.is_device_in_standby())

        with patch.object(control, 'getBool', return_value=False):
            self.assertFalse(system_info.is_device_in_standby())

    def test_has_active_modal_dialog_and_interactive_video_nav(self):
        with patch('xbmcgui.getCurrentWindowId', return_value=10025), \
             patch('xbmcgui.getCurrentWindowDialogId', return_value=9999):
            self.assertFalse(system_info.has_active_modal_dialog())
            self.assertTrue(system_info.is_interactive_video_nav())

        with patch('xbmcgui.getCurrentWindowId', return_value=10025), \
             patch('xbmcgui.getCurrentWindowDialogId', return_value=12000):
            self.assertTrue(system_info.has_active_modal_dialog())
            self.assertFalse(system_info.is_interactive_video_nav())

    def test_control_facade_reexports_exact_function_identities(self):
        self.assertIs(control.sanitize_dialog_text, kodi_dialogs.sanitize_dialog_text)
        self.assertIs(control.jsonrpc, kodi_dialogs.jsonrpc)
        self.assertIs(control.enforce_memory_watermark, system_info.enforce_memory_watermark)
        self.assertIs(control.is_device_in_standby, system_info.is_device_in_standby)
        self.assertIs(control._NullContext, system_info._NullContext)
