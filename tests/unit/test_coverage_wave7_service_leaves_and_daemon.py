"""Wave 7 coverage tests: service.kanso/* modules."""

import io
import json
import os
import tempfile
import time
import unittest
import urllib.request
from unittest.mock import MagicMock, patch

from kanso_service import (
    circuit_breaker,
    connectivity,
    daemon,
    http_client,
    settings_proxy,
    sync,
)
from resources.lib.ui import control


class TestWave7ServiceModules(unittest.TestCase):
    def test_circuit_breaker_and_connectivity_defaults(self):
        with patch('kanso_service.circuit_breaker.xbmcgui.Window') as mock_win, \
             patch('kanso_service.circuit_breaker.xbmc.log') as mock_log:
            mock_win.return_value.getProperty.return_value = 'val'
            self.assertEqual(circuit_breaker._default_get_prop('k'), 'val')
            circuit_breaker._default_set_prop('k', 'v')
            circuit_breaker._default_clear_prop('k')
            circuit_breaker._default_log('hello', 'info')
            mock_win.return_value.setProperty.assert_called_once_with('k', 'v')
            mock_win.return_value.clearProperty.assert_called_once_with('k')
            mock_log.assert_called_once()

        with patch('kanso_service.connectivity.xbmcgui.Window') as mock_win, \
             patch('kanso_service.connectivity.socket.create_connection') as mock_sock:
            mock_win.return_value.getProperty.return_value = 'val2'
            self.assertEqual(connectivity._default_get_prop('k'), 'val2')
            connectivity._default_set_prop('k', 'v2')
            connectivity._default_clear_prop('k')
            self.assertTrue(connectivity.default_probe_connectivity())
            mock_sock.return_value.close.assert_called()

        connectivity.clear_connectivity_gate()
        self.assertFalse(connectivity.is_connectivity_gate_tripped())

    def test_daemon_and_settings_proxy_methods(self):
        daemon.update_calendars()

        with patch('resources.lib.AnimeSchedule.AnimeScheduleCalendar.get_calendar_data', return_value=[]):
            daemon.prefetch_calendar()

        with patch('kanso_service.daemon.control.getSetting', side_effect=['', '', '', '']), \
             patch('kanso_service.daemon.control.getInt', return_value=0):
            daemon.refresh_apis()

        # _get_settings_schema_entries & load_settings
        orig_cache = daemon._SETTINGS_XML_CACHE
        daemon._SETTINGS_XML_CACHE = None
        try:
            entries = daemon._get_settings_schema_entries()
            self.assertTrue(len(entries) > 0)
            daemon.load_settings()
        finally:
            daemon._SETTINGS_XML_CACHE = orig_cache

        # settings_proxy._AddonProxy.openSettings & SettingsRouter.setStr
        addon_proxy = settings_proxy._AddonProxy('plugin.video.kanso')
        with patch.object(addon_proxy, '_get_addon') as mock_get_addon:
            addon_proxy.openSettings()
            mock_get_addon.return_value.openSettings.assert_called_once()

        control.setStr('test.wave7.key', 'wave7_val')
        self.assertEqual(control.getStr('test.wave7.key'), 'wave7_val')

    def test_http_client_methods_and_session(self):
        with patch('kanso_service.http_client.xbmc.log') as mock_log, \
             patch('kanso_service.http_client.xbmc.Monitor') as mock_mon:
            mock_mon.return_value.waitForAbort.return_value = False
            http_client._default_log('msg', 'info')
            self.assertFalse(http_client._default_wait_abort(0.01))
            mock_log.assert_called_once()

        http_client.clear_connectivity_gate()
        self.assertFalse(http_client.is_connectivity_gate_tripped())

        # _cleanup_old_sessions
        http_client._session_timestamps[('old.example', True)] = time.time() - 99999
        http_client._session_cookies['old.example'] = 'c'
        http_client._session_openers[('old.example', True)] = object()
        http_client._cleanup_old_sessions()
        self.assertNotIn(('old.example', True), http_client._session_timestamps)

        # Response.__repr__ & agent()
        resp_obj = http_client.Response('ok', 200, url='https://example.com')
        self.assertIn('200', repr(resp_obj))
        self.assertIn('Mozilla', http_client.agent())

        # post, put, patch, delete, head, session_request, Session.post
        ext = ('{"ok":1}', '200', {'Location': 'https://example.com'}, {}, 'sid=1', 'https://example.com')
        with patch('kanso_service.http_client.request', return_value=ext):
            self.assertEqual(http_client.post('https://example.com', json_data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.post('https://example.com', data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.put('https://example.com', json_data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.put('https://example.com', data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.patch('https://example.com', json_data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.patch('https://example.com', data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.delete('https://example.com', json_data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.delete('https://example.com', data={'a': 1}).status_code, 200)
            self.assertEqual(http_client.delete('https://example.com').status_code, 200)
            self.assertEqual(http_client.head('https://example.com').text, '')
            self.assertEqual(http_client.session_request('https://example.com', method='POST', data={'a': 1}), '{"ok":1}')
            sess = http_client.Session()
            with patch.object(sess, '_request', return_value=resp_obj):
                self.assertEqual(sess.post('https://example.com', json_data={'a': 1}).status_code, 200)

        # NoRedirectHandler.http_error_302 via request(..., redirect=False)
        fake_opener = MagicMock()
        def _fake_open(req, timeout=None):
            for h in fake_opener._handlers:
                if hasattr(h, 'http_error_302'):
                    return h.http_error_302(req, io.BytesIO(b''), 302, 'Found', {'Location': '/next'})
            return None

        with patch('kanso_service.http_client.urllib.request.build_opener') as mock_build, \
             patch('kanso_service.http_client.is_connectivity_gate_tripped', return_value=False):
            def _capture_opener(*handlers):
                fake_opener._handlers = handlers
                fake_opener.open = _fake_open
                return fake_opener
            mock_build.side_effect = _capture_opener
            res = http_client.request('https://example.com/start', redirect=False, output='extended')
        self.assertIsNotNone(res)

    def test_sync_defaults_atomic_writes_and_dub_json(self):
        with patch('kanso_service.sync.xbmc.log') as mock_log, \
             patch('kanso_service.sync.xbmc.getCondVisibility', return_value=False), \
             patch('kanso_service.sync.xbmc.Monitor') as mock_mon:
            mock_mon.return_value.abortRequested.return_value = False
            sync._default_log('sync msg', 'info')
            self.assertFalse(sync._default_is_standby())
            self.assertFalse(sync._default_abort_requested())
            mock_log.assert_called_once()

        with tempfile.TemporaryDirectory() as tmpdir:
            bpath = os.path.join(tmpdir, 'bytes.bin')
            jpath = os.path.join(tmpdir, 'data.json')
            dubpath = os.path.join(tmpdir, 'dub.json')
            self.assertTrue(sync._atomic_write_bytes(bpath, b'abc'))
            self.assertTrue(sync._atomic_write_json(jpath, {'a': 1}))
            self.assertTrue(os.path.exists(bpath))
            self.assertTrue(os.path.exists(jpath))

            fake_resp = MagicMock(status_code=200, headers={'ETag': 'etag-1'})
            fake_resp.json.return_value = {'dubbed': [5114, 1]}
            with patch('kanso_service.sync._mappings_has_dub_data', return_value=False), \
                 patch('kanso_service.sync._paths', return_value={'maldub_file': dubpath}), \
                 patch('kanso_service.sync._get_setting', return_value=''), \
                 patch('kanso_service.sync._set_setting') as mock_set, \
                 patch('kanso_service.sync._http_get', return_value=fake_resp):
                sync.update_dub_json(force=True)
            mock_set.assert_any_call('dub.etag', 'etag-1')
            with open(dubpath, 'r', encoding='utf-8') as f:
                self.assertIn('5114', json.load(f))
