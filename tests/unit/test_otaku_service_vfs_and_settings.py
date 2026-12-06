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

import shutil
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock, patch

from resources.lib.ui import control, database
from kanso_service import migration, settings_proxy, sqlite_pool, sync, vfs


class TestOtakuServiceVfsAndSettings(unittest.TestCase):
    """Wave 2 unit tests for kanso_service.{vfs, settings_proxy, sqlite_pool, sync}."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='otaku_w2_vfs_')
        control.clearSettingsCache()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        control.clearSettingsCache()

    # ── Leaf #7: vfs.py (happy + negative/edge) ───────────────────────────

    def test_vfs_direct_reexports_on_control(self):
        """control.py must directly re-export vfs functions with zero wrapper bloat."""
        self.assertIs(control.clean_art_dict, vfs.clean_art_dict)
        self.assertIs(control.atomic_write_json, vfs.atomic_write_json)
        self.assertIs(control.atomic_write_text, vfs.atomic_write_text)
        self.assertIs(control.atomic_write_bytes, vfs.atomic_write_bytes)

    def test_vfs_atomic_write_text_special_temp_vfs_rename_and_fallback(self):
        """Happy + edge: targets special://temp/ via xbmcvfs.rename and falls back to os.replace when rename fails."""
        target = os.path.join(self.tmp_dir, 'ep1.vtt')
        seen_renames = []

        def fake_rename_fail(src, dst):
            seen_renames.append((src, dst))
            return False

        with patch('kanso_service.vfs.xbmcvfs.translatePath', return_value=self.tmp_dir), \
             patch('kanso_service.vfs.xbmcvfs.rename', side_effect=fake_rename_fail):
            ok = vfs.atomic_write_text(target, 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n')

        self.assertTrue(ok)
        self.assertTrue(any(dst == 'special://temp/ep1.vtt' for _, dst in seen_renames))
        with open(target, 'r', encoding='utf-8') as fh:
            self.assertIn('WEBVTT', fh.read())

    def test_vfs_atomic_writes_return_false_and_clean_tmp_on_error(self):
        """Negative: write/serialization failure cleans up .tmp file and returns False."""
        bad_json_path = os.path.join(self.tmp_dir, 'bad.json')
        self.assertFalse(vfs.atomic_write_json(bad_json_path, {'bad': object()}))
        self.assertEqual([f for f in os.listdir(self.tmp_dir) if f.endswith('.tmp')], [])

        bad_bytes_path = os.path.join(self.tmp_dir, 'bad.bin')
        self.assertFalse(vfs.atomic_write_bytes(bad_bytes_path, 'not_bytes'))
        self.assertEqual([f for f in os.listdir(self.tmp_dir) if f.endswith('.tmp')], [])

        # Non-writable target directory path collision (file where dir expected)
        blocker = os.path.join(self.tmp_dir, 'blocker')
        with open(blocker, 'w', encoding='utf-8') as fh:
            fh.write('x')
        self.assertFalse(vfs.atomic_write_text(os.path.join(blocker, 'sub.txt'), 'hello'))

    def test_vfs_clean_art_dict_unwraps_lists_and_rejects_non_strings(self):
        """Edge/negative: unwraps single-item lists, drops None/int/empty strings and non-dict inputs."""
        self.assertEqual(vfs.clean_art_dict(None), {})
        self.assertEqual(vfs.clean_art_dict(['not_a_dict']), {})
        cleaned = vfs.clean_art_dict({
            'poster': ['  https://img/p.jpg  ', 'https://img/p2.jpg'],
            'fanart': 'https://img/f.jpg',
            'clearlogo': '',
            'thumb': None,
            'banner': [12345],
            'icon': 999,
            '': 'empty_key',
        })
        self.assertEqual(cleaned, {'poster': 'https://img/p.jpg', 'fanart': 'https://img/f.jpg'})

    # ── Leaf #8: settings_proxy.py (Catch #1 & Catch #2 verification) ─────

    def test_setting_id_sets_include_native_keys_and_match_companion_xml(self):
        """Catch #1: SERVICE_SETTING_IDS & SUBTITLE_SETTING_IDS compose *_SPECS | *_NATIVE and match settings.xml."""
        self.assertEqual(
            settings_proxy.SERVICE_SETTING_IDS,
            frozenset(migration.SERVICE_SETTING_SPECS) | settings_proxy.SERVICE_NATIVE_SETTING_IDS,
        )
        self.assertEqual(
            settings_proxy.SUBTITLE_SETTING_IDS,
            frozenset(migration.SUBTITLE_SETTING_SPECS) | settings_proxy.SUBTITLE_NATIVE_SETTING_IDS,
        )
        self.assertIn('service.migrated_from_plugin_v1', settings_proxy.SERVICE_SETTING_IDS)
        self.assertIn('subtitles.migrated_from_plugin_v1', settings_proxy.SUBTITLE_SETTING_IDS)

        # Verify every value setting (non-action) in service & subtitle settings.xml is covered
        repo_root = os.path.dirname(os.path.dirname(_TEST_DIR))
        svc_xml = os.path.join(os.path.dirname(repo_root), 'service.kanso', 'resources', 'settings.xml')
        sub_xml = os.path.join(os.path.dirname(repo_root), 'service.subtitles.kanso', 'resources', 'settings.xml')
        svc_val_ids = {
            s.attrib['id'] for s in ET.parse(svc_xml).findall('.//setting')
            if s.attrib.get('id') and s.attrib.get('type') != 'action'
        }
        sub_val_ids = {
            s.attrib['id'] for s in ET.parse(sub_xml).findall('.//setting')
            if s.attrib.get('id') and s.attrib.get('type') != 'action'
        }
        self.assertEqual(settings_proxy.SERVICE_SETTING_IDS, svc_val_ids)
        self.assertEqual(settings_proxy.SUBTITLE_SETTING_IDS, sub_val_ids)

    def test_settings_router_state_host_honors_proxy_and_cross_method_patches(self):
        """Catch #2: patching control.getSetting or control.service_settings is observed by SettingsRouter."""
        with patch.object(control, 'getSetting', return_value='patched_str') as mock_get:
            self.assertEqual(control.getStr('any.key'), 'patched_str')
            mock_get.assert_called_once_with('any.key')

        fake_svc_proxy = MagicMock()
        fake_svc_proxy.getInt.return_value = 42
        control._settings_cache.clear()
        with patch.object(control, 'service_settings', fake_svc_proxy):
            self.assertEqual(control.getInt('cache.torrents.ttl'), 42)
            fake_svc_proxy.getInt.assert_called_once_with('cache.torrents.ttl', 0)

    def test_settings_router_standalone_mode_without_state_host(self):
        """Standalone SettingsRouter(state_host=None) operates cleanly in service.kanso."""
        router = settings_proxy.SettingsRouter(state_host=None)
        proxy, aid = router._settings_target('cache.scrapers.ttl')
        self.assertIs(proxy, router.service_settings)
        self.assertEqual(aid, migration.SERVICE_ADDON_ID)

        sub_proxy, sub_aid = router._settings_target('subtitles.timeout')
        self.assertIs(sub_proxy, router.subtitle_settings)
        self.assertEqual(sub_aid, migration.SUBTITLE_ADDON_ID)

        router.setInt('cache.scrapers.ttl', 'bad_int')
        self.assertEqual(router.getInt('cache.scrapers.ttl'), 0)
        router.setNumber('general.test_num', 'bad_float')
        self.assertEqual(router.getNumber('general.test_num'), 0.0)
        router.clearSettingsCache()
        self.assertEqual(router._settings_cache, {})

    def test_window_proxy_enforces_64kb_utf8_ceiling_and_release_proxies_absorbs_errors(self):
        """Negative: _WindowProxy rejects >64KB UTF-8 payloads; release_proxies absorbs broken proxy.cleanup()."""
        wp = settings_proxy._WindowProxy(10000)
        wp.clearProperty('kanso.w2.big')
        wp.setProperty('kanso.w2.big', '€' * 22000)  # 66,000 UTF-8 bytes > 65,536
        self.assertEqual(wp.getProperty('kanso.w2.big'), '')

        good = MagicMock()
        bad = MagicMock()
        bad.cleanup.side_effect = RuntimeError('swig gone')
        settings_proxy.release_proxies((bad, good))
        bad.cleanup.assert_called_once()
        good.cleanup.assert_called_once()

    # ── sqlite_pool.verify_sqlite_integrity + sync.py Leaf #10 ────────────

    def test_sqlite_pool_verify_integrity_reexported_and_rejects_corrupt_files(self):
        """Happy + negative: verify_sqlite_integrity re-exported on database.py catches missing/corrupt/empty tables."""
        self.assertIs(database.verify_sqlite_integrity, sqlite_pool.verify_sqlite_integrity)

        ok_miss, r_miss = sqlite_pool.verify_sqlite_integrity(os.path.join(self.tmp_dir, 'missing.db'))
        self.assertFalse(ok_miss)
        self.assertEqual(r_miss, 'missing_file')

        bad_hdr = os.path.join(self.tmp_dir, 'not_sqlite.db')
        with open(bad_hdr, 'wb') as fh:
            fh.write(b'NOT_A_SQLITE_FILE_123456')
        ok_hdr, r_hdr = sqlite_pool.verify_sqlite_integrity(bad_hdr)
        self.assertFalse(ok_hdr)
        self.assertEqual(r_hdr, 'invalid_sqlite_header')

        empty_tbl_db = os.path.join(self.tmp_dir, 'empty_tbl.db')
        conn = sqlite3.connect(empty_tbl_db)
        conn.execute('CREATE TABLE anime (mal_id INTEGER PRIMARY KEY)')
        conn.commit()
        conn.close()
        ok_empty, r_empty = sqlite_pool.verify_sqlite_integrity(empty_tbl_db, required_tables=('anime',))
        self.assertFalse(ok_empty)
        self.assertEqual(r_empty, 'empty_table:anime')

        conn = sqlite3.connect(empty_tbl_db)
        conn.execute('INSERT INTO anime VALUES (1)')
        conn.commit()
        conn.close()
        ok_valid, r_valid = sqlite_pool.verify_sqlite_integrity(empty_tbl_db, required_tables=('anime',))
        self.assertTrue(ok_valid)
        self.assertEqual(r_valid, 'ok')

    def test_sync_leaf_standalone_fallback_paths_and_dub_probe(self):
        """Leaf #10: sync.py resolves paths & probes mappings.db cleanly even with settings_host=None."""
        saved_hooks = dict(sync._hooks)
        try:
            sync._hooks['settings_host'] = None
            sync._hooks['get_paths_fn'] = None
            with patch('kanso_service.sync.xbmcvfs.translatePath', return_value=self.tmp_dir):
                paths = sync._paths()
            self.assertEqual(paths['data_path'], self.tmp_dir)
            self.assertEqual(paths['mapping_db'], os.path.join(self.tmp_dir, 'mappings.db'))
            self.assertFalse(sync._mappings_has_dub_data())

            # Create RO mappings.db with a mal_dub_id row
            conn = sqlite3.connect(paths['mapping_db'])
            conn.execute('CREATE TABLE anime (mal_id INTEGER PRIMARY KEY, mal_dub_id INTEGER)')
            conn.execute('INSERT INTO anime VALUES (21, 999)')
            conn.commit()
            conn.close()
            with patch('kanso_service.sync.xbmcvfs.translatePath', return_value=self.tmp_dir):
                self.assertTrue(sync._mappings_has_dub_data())
        finally:
            sync._hooks.update(saved_hooks)

    def test_is_addon_registered_guards_mid_upgrade_unknown_addon_id_race(self):
        """v6.10.1 regression: during simultaneous quad-addon upgrade when xbmc.python is registered
        but service.subtitles.kanso is not yet indexed, skip xbmcaddon.Addon() to prevent
        C++ 'EXCEPTION: Unknown addon id' log noise."""
        def _kodi_upgrade_vis(cond):
            if cond == 'System.HasAddon(xbmc.python)':
                return True
            if cond == 'System.HasAddon(service.subtitles.kanso)':
                return False
            if cond == 'System.HasAddon(service.kanso)':
                return True
            return False

        with patch('kanso_service.migration.xbmc.getCondVisibility', side_effect=_kodi_upgrade_vis):
            self.assertFalse(migration.is_addon_registered('service.subtitles.kanso'))
            self.assertTrue(migration.is_addon_registered('service.kanso'))
            with patch('kanso_service.migration.xbmcaddon.Addon') as mock_addon_ctor:
                migrated = migration.migrate_subtitle_settings()
            self.assertEqual(migrated, 0)
            mock_addon_ctor.assert_not_called()

            proxy = settings_proxy._SettingsProxy('service.subtitles.kanso')
            with patch('kanso_service.settings_proxy.xbmcaddon.Addon') as mock_proxy_ctor:
                self.assertFalse(proxy.getBool('subtitles.enabled', default=False))
            mock_proxy_ctor.assert_not_called()

        # Under minimal stub harness (all getCondVisibility == False), falls through to True
        with patch('kanso_service.migration.xbmc.getCondVisibility', return_value=False):
            self.assertTrue(migration.is_addon_registered('service.subtitles.kanso'))

    def test_settings_router_cleanup_and_sync_standalone_proxy_cleanup(self):
        """v6.10.2 regression: SettingsRouter.cleanup() and sync.cleanup_proxies() release all SWIG handles."""
        # 1) Standalone SettingsRouter(state_host=None) populates proxies then releases them via cleanup()
        router = settings_proxy.SettingsRouter(state_host=None)
        router.homeWindow._cached = MagicMock()
        router.settings._addon = MagicMock()
        router.settings._cached = MagicMock()
        router.service_settings._addon = MagicMock()
        router.service_settings._cached = MagicMock()
        router.subtitle_settings._addon = MagicMock()
        router.subtitle_settings._cached = MagicMock()
        router._settings_cache['s_k'] = 'v'
        router._artwork_cache['a_k'] = 'v'

        router.cleanup()
        self.assertIsNone(router.homeWindow._cached)
        self.assertIsNone(router.settings._addon)
        self.assertIsNone(router.settings._cached)
        self.assertIsNone(router.service_settings._addon)
        self.assertIsNone(router.service_settings._cached)
        self.assertIsNone(router.subtitle_settings._addon)
        self.assertIsNone(router.subtitle_settings._cached)
        self.assertEqual(router._settings_cache, {})
        self.assertEqual(router._artwork_cache, {})

        # 2) sync._STANDALONE_SETTINGS is released & cleared cleanly (and second call is a safe no-op)
        standalone = sync._default_settings()
        standalone.homeWindow._cached = MagicMock()
        standalone.service_settings._cached = MagicMock()
        self.assertIs(sync._STANDALONE_SETTINGS, standalone)
        sync.cleanup_proxies()
        self.assertIsNone(sync._STANDALONE_SETTINGS)
        self.assertIsNone(standalone.homeWindow._cached)
        self.assertIsNone(standalone.service_settings._cached)
        sync.cleanup_proxies()  # idempotent no-op

        # 3) control.release_kodi_proxies() releases control._settings_router (keeping _state_host) + sync standalone
        control._settings_router.homeWindow._cached = MagicMock()
        standalone2 = sync._default_settings()
        standalone2.settings._cached = MagicMock()
        control.release_kodi_proxies()
        self.assertIsNone(control._settings_router.homeWindow._cached)
        self.assertIs(control._settings_router._state_host, control)
        self.assertIsNone(sync._STANDALONE_SETTINGS)
        self.assertIsNone(standalone2.settings._cached)


if __name__ == '__main__':
    unittest.main()
