# -*- coding: utf-8 -*-
"""
Unit tests for GitHub Issue #3 ([Refactor v1.1.0] Rename internal legacy Python symbols):
- Canonical KansoBrowser / indexers.kanso / indexers.kanso_next_up symbols
- Backward-compatible re-export shims (OtakuBrowser, indexers.otaku, indexers.otaku_next_up, control.OTAKU_*)
- Non-destructive SQLite activities.otaku_version -> kanso_version column migration
- Automatic browser.api / meta.api 'otaku' -> 'kanso' upgrade migration & runtime fallback
- Settings backup kanso_backup_version export + legacy otaku_backup_version import normalization
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401
from resources.lib import KansoBrowser as kanso_browser_mod
from resources.lib import OtakuBrowser as legacy_browser_mod
from resources.lib import MalBrowser as mal_browser_mod
from resources.lib import MetaBrowser
from resources.lib.indexers import kanso as kanso_indexer_mod
from resources.lib.indexers import otaku as legacy_indexer_mod
from resources.lib.indexers import kanso_next_up as kanso_next_up_mod
from resources.lib.indexers import otaku_next_up as legacy_next_up_mod
from resources.lib.ui import control, database, database_sync, kodi_video_db, player, settings_manager


class TestIssue3KansoSymbolRenameAndShims(unittest.TestCase):
    """Verify canonical v1.1.0 symbols and backward-compatible migration shims."""

    def tearDown(self):
        MetaBrowser._BROWSER_INSTANCE = None
        MetaBrowser._NEXT_UP_API = None
        control.homeWindow.clearProperty(control._LEGACY_API_MIGRATED_PROP)
        control.setSetting('browser.api', 'kanso')
        control.setSetting('meta.api', 'simkl')

    def test_module_and_class_shims_point_to_canonical_kanso_classes(self):
        self.assertIs(legacy_browser_mod.OtakuBrowser, kanso_browser_mod.KansoBrowser)
        self.assertIs(legacy_indexer_mod.OtakuAPI, kanso_indexer_mod.KansoAPI)
        self.assertIs(legacy_next_up_mod.Otaku_Next_Up_API, kanso_next_up_mod.KansoNextUpAPI)
        self.assertTrue(issubclass(kanso_next_up_mod.KansoNextUpAPI, kanso_indexer_mod.KansoAPI))

        self.assertIs(kanso_browser_mod.KansoBrowser.process_otaku_view, kanso_browser_mod.KansoBrowser.process_kanso_view)
        self.assertIs(kanso_browser_mod.KansoBrowser.base_otaku_view, kanso_browser_mod.KansoBrowser.base_kanso_view)
        self.assertIs(mal_browser_mod.MalBrowser.process_kanso_view, mal_browser_mod.MalBrowser.process_mal_view)
        self.assertIs(player.WatchlistPlayer._ensure_otaku_playlist, player.WatchlistPlayer._ensure_kanso_playlist)

        # Control artwork constants & bookmark patterns keep backward-compatible aliases
        self.assertEqual(control.OTAKU_FANART, control.KANSO_FANART)
        self.assertEqual(control.OTAKU_LOGO_PATH, control.KANSO_LOGO_PATH)
        self.assertEqual(control.OTAKU_LOGO2_PATH, control.KANSO_LOGO2_PATH)
        self.assertEqual(control.OTAKU_LOGO3_PATH, control.KANSO_LOGO3_PATH)
        self.assertEqual(control.OTAKU_ICONS_PATH, control.KANSO_ICONS_PATH)
        self.assertEqual(control.OTAKU_GENRE_PATH, control.KANSO_GENRE_PATH)
        self.assertEqual(control.OTAKU_STUDIOS_PATH, control.KANSO_STUDIOS_PATH)
        self.assertEqual(kodi_video_db.OTAKU_BOOKMARK_THUMB_PATTERNS, kodi_video_db.KANSO_BOOKMARK_THUMB_PATTERNS)

    def test_legacy_api_settings_auto_migrate_to_kanso_once_per_session(self):
        control.homeWindow.clearProperty(control._LEGACY_API_MIGRATED_PROP)
        control.setSetting('browser.api', 'otaku')
        control.setSetting('meta.api', 'otaku')

        migrated = control.migrate_legacy_api_settings()
        self.assertTrue(migrated)
        self.assertEqual(control.getSetting('browser.api'), 'kanso')
        self.assertEqual(control.getSetting('meta.api'), 'kanso')
        self.assertEqual(control.homeWindow.getProperty(control._LEGACY_API_MIGRATED_PROP), '1')

        # Second call without force=True is a fast no-op
        control.setSetting('browser.api', 'otaku')
        self.assertFalse(control.migrate_legacy_api_settings())
        self.assertEqual(control.getSetting('browser.api'), 'otaku')

        # force=True re-runs migration
        self.assertTrue(control.migrate_legacy_api_settings(force=True))
        self.assertEqual(control.getSetting('browser.api'), 'kanso')

    def test_metabrowser_resolves_kanso_and_legacy_otaku_seamlessly(self):
        for api_val in ('kanso', 'otaku'):
            MetaBrowser._BROWSER_INSTANCE = None
            control.setSetting('browser.api', api_val)
            browser = MetaBrowser._get_browser()
            self.assertIsInstance(browser, kanso_browser_mod.KansoBrowser)

        MetaBrowser._NEXT_UP_API = None
        next_up = MetaBrowser._get_next_up_api()
        self.assertIsInstance(next_up, kanso_next_up_mod.KansoNextUpAPI)

        with patch.object(kanso_indexer_mod.KansoAPI, 'get_episodes', return_value=[{'ep': 1}]) as mock_ep:
            self.assertEqual(MetaBrowser._fetch_episodes_for_provider('kanso', 1, {}), [{'ep': 1}])
            self.assertEqual(MetaBrowser._fetch_episodes_for_provider('otaku', 1, {}), [{'ep': 1}])
            self.assertEqual(mock_ep.call_count, 2)

    def test_sqlite_activities_otaku_version_migrates_non_destructively_to_kanso_version(self):
        with tempfile.TemporaryDirectory(prefix='kanso_issue3_db_') as td:
            db_path = os.path.join(td, 'malSync.db')
            conn = sqlite3.connect(db_path)
            conn.execute('CREATE TABLE activities (sync_id INTEGER PRIMARY KEY, otaku_version TEXT NOT NULL)')
            conn.execute("INSERT INTO activities(sync_id, otaku_version) VALUES(1, '1.0.17')")
            conn.commit()
            conn.close()

            orig_db = control.malSyncDB
            try:
                control.malSyncDB = db_path
                database.close_thread_connections()
                database_sync.SyncDatabase._ensure_column_migrations()
                # Idempotent second run must not raise
                database_sync.SyncDatabase._ensure_column_migrations()
                database.close_thread_connections()
            finally:
                control.malSyncDB = orig_db
                database.close_thread_connections()

            verify = sqlite3.connect(db_path)
            cols = [row[1] for row in verify.execute('PRAGMA table_info(activities)').fetchall()]
            row = verify.execute('SELECT sync_id, kanso_version FROM activities WHERE sync_id=1').fetchone()
            verify.close()

            self.assertIn('kanso_version', cols)
            self.assertNotIn('otaku_version', cols)
            self.assertEqual(row, (1, '1.0.17'))

    def test_settings_backup_exports_kanso_version_and_imports_legacy_otaku_backup(self):
        with tempfile.TemporaryDirectory(prefix='kanso_issue3_bk_') as td:
            ok, out_path, count = settings_manager.export_settings('settings', td)
            self.assertTrue(ok)
            self.assertGreater(count, 0)
            with open(out_path, 'r', encoding='utf-8') as f:
                exported = json.load(f)
            self.assertEqual(exported.get('kanso_backup_version'), 2)
            self.assertNotIn('otaku_backup_version', exported)

            # Import a legacy v1.0.x backup with otaku_backup_version & browser.api/meta.api = 'otaku'
            legacy_path = os.path.join(td, 'legacy_backup.json')
            legacy_payload = {
                'otaku_backup_version': 2,
                'scope': 'settings',
                'settings': {
                    'browser.api': 'otaku',
                    'meta.api': 'otaku',
                },
            }
            with open(legacy_path, 'w', encoding='utf-8') as f:
                json.dump(legacy_payload, f)

            control.setSetting('browser.api', 'anilist')
            control.setSetting('meta.api', 'simkl')
            imp_ok, imp_count = settings_manager.import_settings('settings', legacy_path)
            self.assertTrue(imp_ok)
            self.assertEqual(imp_count, 2)
            self.assertEqual(control.getSetting('browser.api'), 'kanso')
            self.assertEqual(control.getSetting('meta.api'), 'kanso')


if __name__ == '__main__':
    unittest.main()
