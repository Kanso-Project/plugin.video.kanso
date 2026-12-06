# -*- coding: utf-8 -*-
"""
Unit tests for:
1. Standalone service.scraper.kanso split, 4-way SettingsRouter, one-time migration,
   scraper_bridge, clean_settings protection, and Tools/Settings wiring.
2. Live Kodi 22 regressions:
   - Main.py lazy-dispatch MAIN_MENU with watch_history, last_watched, my_cloud enabled
   - control.migrate_legacy_api_settings() rewriting stale raw userdata settings.xml >otaku< entries
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401
from tests.kodi_profile import KodiProfile, reset_settings_to_defaults, restore_fixture_settings


class TestScraperAddonSplit(unittest.TestCase):
    def setUp(self):
        reset_settings_to_defaults(include_test_fixtures=True)

    def tearDown(self):
        restore_fixture_settings()

    def test_scraper_bridge_imports_and_health_probe(self):
        from resources.lib.pages import scraper_bridge
        mod = scraper_bridge.get_scraper_module()
        self.assertIsNotNone(mod)
        self.assertTrue(callable(getattr(mod, 'sources', None)))
        self.assertTrue(callable(getattr(mod, 'pack_sources', None)))
        self.assertTrue(callable(getattr(mod, 'scrape_torrents', None)))
        self.assertTrue(callable(getattr(mod, 'scrape_embeds', None)))

        health = scraper_bridge.get_external_scraper_health()
        self.assertIsInstance(health, dict)
        self.assertEqual(health.get('addon_id'), 'service.scraper.kanso')
        self.assertEqual(len(health['providers']['torrents']), 6)
        self.assertEqual(len(health['providers']['embeds']), 5)

        cleared = scraper_bridge.clear_external_scraper_caches()
        self.assertTrue(cleared)

    def test_clear_mirror_failures_notifies_external_scraper(self):
        from resources.lib.ui import domains
        with patch('resources.lib.pages.scraper_bridge.clear_external_scraper_caches', return_value=True) as mock_clear:
            domains.clear_mirror_failures()
        mock_clear.assert_called_once()

    def test_control_routes_scraper_settings_through_4way_router(self):
        from resources.lib.ui import control

        self.assertIn('provider.nyaa', control.SCRAPER_SETTING_IDS)
        self.assertIn('provider.hianime', control.SCRAPER_SETTING_IDS)
        self.assertIn('embed.config', control.SCRAPER_SETTING_IDS)
        self.assertIn('torrentio.config', control.SCRAPER_SETTING_IDS)
        self.assertIn('embed.umbrella_direct_passthrough', control.SCRAPER_SETTING_IDS)
        self.assertIn('http.enabled', control.SCRAPER_SETTING_IDS)

        with KodiProfile('22', strict_settings=True):
            control.setBool('provider.nyaa', False)
            self.assertFalse(control.getBool('provider.nyaa'))
            control.setBool('provider.nyaa', True)
            self.assertTrue(control.getBool('provider.nyaa'))

            control.setInt('animetosho.paging', 4)
            self.assertEqual(control.getInt('animetosho.paging'), 4)

            control.setBool('embed.umbrella_direct_passthrough', True)
            self.assertTrue(control.getBool('embed.umbrella_direct_passthrough'))

            control.setInt('http.port', 5129)
            self.assertEqual(control.getInt('http.port'), 5129)

        # Verify epoch bump writes the Kodi window property
        before = conftest._window_props.get(control._SCRAPER_SETTINGS_EPOCH_PROP, '')
        control.bump_scraper_settings_epoch()
        after = conftest._window_props.get(control._SCRAPER_SETTINGS_EPOCH_PROP, '')
        self.assertTrue(after)
        self.assertNotEqual(before, after)

    def test_open_scraper_service_settings_route_and_tools_menu(self):
        from resources.lib.routes import tools_settings
        from resources.lib.ui import control
        from resources.lib import Main

        with patch.object(control.xbmc, 'executebuiltin') as mock_exec, \
             patch.object(control, 'exit_code', return_value=True):
            tools_settings.OPEN_SCRAPER_SERVICE_SETTINGS('', {})
            mock_exec.assert_called_once_with('Addon.OpenSettings(service.scraper.kanso)')

        menu = Main._tools_menu()
        routes = [entry[1] for entry in menu]
        self.assertIn('open_scraper_service_settings', routes)

    def test_migrate_scraper_settings_idempotent_one_time(self):
        from kanso_service import migration

        scraper_store = {
            'scraper.migrated_from_plugin_v1': 'false',
            'provider.nyaa': 'true',
            'provider.nyaaalt': 'false',
            'animetosho.paging': '1',
            'provider.hianime': 'true',
            'embed.config': 'hd-1,hd-2,megacloud',
        }

        scraper_addon = MagicMock()
        s = MagicMock()
        s.getBool.side_effect = lambda k: str(scraper_store.get(k, '')).lower() == 'true'
        s.getInt.side_effect = lambda k: int(scraper_store.get(k, 0) or 0)
        s.getString.side_effect = lambda k: str(scraper_store.get(k, ''))
        s.getStringList.side_effect = lambda k: [x for x in str(scraper_store.get(k, '')).split(',') if x]
        s.setBool.side_effect = lambda k, v: scraper_store.__setitem__(k, 'true' if v else 'false')
        s.setInt.side_effect = lambda k, v: scraper_store.__setitem__(k, str(int(v)))
        s.setString.side_effect = lambda k, v: scraper_store.__setitem__(k, str(v))
        s.setStringList.side_effect = lambda k, v: scraper_store.__setitem__(k, ','.join(v))
        scraper_addon.getSettings.return_value = s
        scraper_addon.getAddonInfo.side_effect = lambda k: conftest.SCRAPER_ROOT if k == 'path' else ''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.xml', delete=False, encoding='utf-8') as tf:
            tf.write(
                '<settings version="2">\n'
                '    <setting id="provider.nyaa">false</setting>\n'
                '    <setting id="provider.nyaaalt">true</setting>\n'
                '    <setting id="animetosho.paging">3</setting>\n'
                '    <setting id="provider.hianime">false</setting>\n'
                '    <setting id="embed.config">hd-1,megacloud</setting>\n'
                '</settings>\n'
            )
            xml_path = tf.name

        try:
            migrated = migration.migrate_scraper_settings(
                plugin_settings_xml=xml_path,
                scraper_addon=scraper_addon,
                scraper_addon_path=conftest.SCRAPER_ROOT,
            )
            self.assertEqual(migrated, 5)
            self.assertEqual(scraper_store['scraper.migrated_from_plugin_v1'], 'true')
            self.assertEqual(scraper_store['provider.nyaa'], 'false')
            self.assertEqual(scraper_store['provider.nyaaalt'], 'true')
            self.assertEqual(scraper_store['animetosho.paging'], '3')
            self.assertEqual(scraper_store['provider.hianime'], 'false')
            self.assertEqual(scraper_store['embed.config'], 'hd-1,megacloud')

            # Second run must be an idempotent no-op
            second = migration.migrate_scraper_settings(
                plugin_settings_xml=xml_path,
                scraper_addon=scraper_addon,
                scraper_addon_path=conftest.SCRAPER_ROOT,
            )
            self.assertEqual(second, 0)
        finally:
            if os.path.exists(xml_path):
                os.unlink(xml_path)

    def test_clean_settings_protects_unmigrated_scraper_settings(self):
        from resources.lib.ui import clean_settings, control, settings_manager

        canonical = settings_manager.get_canonical_settings()
        self.assertIn('provider.nyaa', canonical)
        self.assertIn('provider.hianime', canonical)
        self.assertIn('embed.umbrella_direct_passthrough', canonical)
        self.assertIn('http.enabled', canonical)

        with tempfile.NamedTemporaryFile(mode='w', suffix='.xml', delete=False, encoding='utf-8') as tf:
            tf.write(
                '<settings version="2">\n'
                '    <setting id="general.smartplay">true</setting>\n'
                '    <setting id="provider.nyaa">false</setting>\n'
                '    <setting id="legacy.orphan.key">xyz</setting>\n'
                '</settings>\n'
            )
            xml_path = tf.name

        try:
            # Before migration marker is set, provider.nyaa must be protected from pruning
            control.setBool('scraper.migrated_from_plugin_v1', False)
            count, removed = clean_settings.clean_settings(
                profile_settings_path=xml_path,
                canonical_settings_path=os.path.join(control.ADDON_PATH, 'resources', 'settings.xml'),
            )
            self.assertEqual(count, 1)
            self.assertEqual(removed, ['legacy.orphan.key'])

            # After migration marker is set, old plugin-side provider.nyaa copy can be pruned
            control.setBool('scraper.migrated_from_plugin_v1', True)
            count2, removed2 = clean_settings.clean_settings(
                profile_settings_path=xml_path,
                canonical_settings_path=os.path.join(control.ADDON_PATH, 'resources', 'settings.xml'),
            )
            self.assertEqual(count2, 1)
            self.assertEqual(removed2, ['provider.nyaa'])
        finally:
            if os.path.exists(xml_path):
                os.unlink(xml_path)

    def test_main_menu_lazy_dispatch_with_history_last_watched_and_my_cloud(self):
        """Regression for Kodi 22 NameError when default.py runs Main.py in lazy-dispatch mode."""
        from resources.lib import Main
        from resources.lib.ui import control

        saved = {}
        for sym in ('add_last_watched', 'add_watch_history', 'add_my_cloud'):
            if sym in Main.__dict__:
                saved[sym] = Main.__dict__[sym]
                delattr(Main, sym)

        try:
            control.setSetting(
                'menu.mainmenu.config',
                'last_watched,watch_history,my_cloud,trending,tools',
            )
            control.setSetting('menu.mainmenu.order', '')
            with patch('resources.lib.routes.history.add_last_watched', return_value=[('Last Watched', 'last_watched', 'last_watched.png', {})]) as mock_lw, \
                 patch('resources.lib.routes.history.add_watch_history', return_value=[('Watch History', 'watch_history', 'watch_history.png', {})]) as mock_wh, \
                 patch('resources.lib.routes.cloud.add_my_cloud', return_value=[('My Cloud', 'my_cloud', 'my_cloud.png', {})]) as mock_mc, \
                 patch.object(control, 'draw_items') as mock_draw:
                Main.LIST_MENU('', {})
            mock_lw.assert_called_once()
            mock_wh.assert_called_once()
            mock_mc.assert_called_once()
            mock_draw.assert_called_once()
        finally:
            for sym, val in saved.items():
                setattr(Main, sym, val)

    def test_migrate_legacy_api_settings_rewrites_raw_userdata_xml(self):
        """Regression for Kodi C++ rejecting removed 'otaku' option on load while leaving >otaku< on disk."""
        from resources.lib.ui import control

        user_xml = os.path.join(control.dataPath, 'settings.xml')
        os.makedirs(control.dataPath, exist_ok=True)
        with open(user_xml, 'w', encoding='utf-8') as fh:
            fh.write(
                '<settings version="2">\n'
                '    <setting id="browser.api">otaku</setting>\n'
                '    <setting id="meta.api" default="false">otaku</setting>\n'
                '    <setting id="general.smartplay">true</setting>\n'
                '</settings>\n'
            )

        try:
            # Simulate Kodi C++ returning default 'kanso' even though disk still has >otaku<
            control.setSetting('browser.api', 'kanso')
            control.setSetting('meta.api', 'kanso')
            conftest._window_props.pop(control._LEGACY_API_MIGRATED_PROP, None)

            migrated = control.migrate_legacy_api_settings(force=True)
            self.assertTrue(migrated)

            with open(user_xml, 'r', encoding='utf-8') as fh:
                updated = fh.read()
            self.assertIn('<setting id="browser.api">kanso</setting>', updated)
            self.assertIn('<setting id="meta.api" default="false">kanso</setting>', updated)
            self.assertNotIn('>otaku<', updated)
            self.assertIn('<setting id="general.smartplay">true</setting>', updated)
        finally:
            if os.path.exists(user_xml):
                os.unlink(user_xml)


if __name__ == '__main__':
    unittest.main()
