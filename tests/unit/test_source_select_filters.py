# -*- coding: utf-8 -*-
"""Unit tests for SourceSelect 5-mode filter bar, visibility settings, and show.uncached gating."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401
from kodi_profile import KodiProfile
from resources.lib import pages
from resources.lib.ui import control
from resources.lib.windows.source_select import SourceSelect


def _sample_sources():
    return [
        {
            'release_title': '[GetItTwisted] Show - 01 [BD 1080p]',
            'type': 'torrent',
            'cached': True,
            'quality': 3,
            'provider': 'seadex',
            'debrid_provider': 'premiumize',
            'size': '1.80 GB',
            'info': ['1080P'],
            'seeders': 25,
        },
        {
            'release_title': '[UncachedGrp] Show - 01 [1080p]',
            'type': 'torrent (uncached)',
            'cached': False,
            'quality': 3,
            'provider': 'nyaa',
            'debrid_provider': 'premiumize',
            'size': '1.50 GB',
            'info': ['1080P'],
            'seeders': 4,
        },
        {
            'release_title': 'HiAnime HD-1 (Dub)',
            'type': 'embed',
            'quality': 3,
            'provider': 'hianime',
            'debrid_provider': '',
            'size': 'NA',
            'info': ['1080P'],
            'seeders': -1,
        },
        {
            'release_title': 'Cloud Show - 01.mkv',
            'type': 'cloud',
            'quality': 3,
            'provider': 'cloud',
            'debrid_provider': 'premiumize',
            'size': '1.20 GB',
            'info': ['1080P'],
            'seeders': -1,
        },
    ]


class TestSourceSelectFilters(unittest.TestCase):
    def setUp(self):
        control.clearSettingsCache()
        control.setBool('show.uncached', True)
        control.setBool('source_select.filters.enabled', True)
        control.setBool('source_select.filter.both', True)
        control.setBool('source_select.filter.both_uncached', True)
        control.setBool('source_select.filter.cached', True)
        control.setBool('source_select.filter.uncached', True)
        control.setBool('source_select.filter.embeds', True)

    def tearDown(self):
        control.clearSettingsCache()

    def test_default_view_is_both_cached_and_embeds_excluding_uncached(self):
        for xml_file in ('source_select.xml', 'source_select_alt.xml'):
            with KodiProfile('22', strict_skin_controls=True):
                dlg = SourceSelect(xml_file, control.ADDON_PATH, actionArgs={'ui_review': True}, sources=_sample_sources())
                dlg.onInit()

                self.assertEqual(dlg.view_mode, 'both')
                self.assertFalse(dlg.showing_uncached)
                self.assertEqual(dlg.getProperty('filter.bar.visible'), 'true')
                self.assertEqual(dlg.getProperty('filter.active'), 'both')
                # Cached torrent + Embed + Cloud = 3 (uncached excluded by default!)
                titles = [s['release_title'] for s in dlg.displayed_sources]
                self.assertEqual(len(titles), 3)
                self.assertNotIn('[UncachedGrp] Show - 01 [1080p]', titles)
                self.assertIn('[GetItTwisted] Show - 01 [BD 1080p]', titles)
                self.assertIn('HiAnime HD-1 (Dub)', titles)
                self.assertIn('Cloud Show - 01.mkv', titles)

                # Switch to View Both (Including Uncached) -> button 202
                dlg.onClick(202)
                self.assertEqual(dlg.view_mode, 'both_uncached')
                self.assertTrue(dlg.showing_uncached)
                self.assertEqual(len(dlg.displayed_sources), 4)

                # Switch to View Cached -> button 203
                dlg.onClick(203)
                self.assertEqual(dlg.view_mode, 'cached')
                self.assertFalse(dlg.showing_uncached)
                self.assertEqual(
                    {s['release_title'] for s in dlg.displayed_sources},
                    {'[GetItTwisted] Show - 01 [BD 1080p]', 'Cloud Show - 01.mkv'},
                )

                # Switch to View Uncached -> button 204
                dlg.onClick(204)
                self.assertEqual(dlg.view_mode, 'uncached')
                self.assertTrue(dlg.showing_uncached)
                self.assertEqual(
                    [s['release_title'] for s in dlg.displayed_sources],
                    ['[UncachedGrp] Show - 01 [1080p]'],
                )

                # Switch to View Embeds -> button 205
                dlg.onClick(205)
                self.assertEqual(dlg.view_mode, 'embeds')
                self.assertFalse(dlg.showing_uncached)
                self.assertEqual(
                    [s['release_title'] for s in dlg.displayed_sources],
                    ['HiAnime HD-1 (Dub)'],
                )

                # Legacy cycle button 15 wraps back to 'both'
                dlg.onClick(15)
                self.assertEqual(dlg.view_mode, 'both')

    def test_show_uncached_false_hides_uncached_filters_and_strips_uncached_items(self):
        control.setBool('show.uncached', False)
        with KodiProfile('22', strict_skin_controls=True):
            dlg = SourceSelect('source_select.xml', control.ADDON_PATH, actionArgs={'ui_review': True}, sources=_sample_sources())
            dlg.onInit()

            self.assertEqual(dlg.view_mode, 'both')
            self.assertEqual(dlg.getProperty('filter.show.both'), 'true')
            self.assertEqual(dlg.getProperty('filter.show.cached'), 'true')
            self.assertEqual(dlg.getProperty('filter.show.embeds'), 'true')
            self.assertEqual(dlg.getProperty('filter.show.both_uncached'), '')
            self.assertEqual(dlg.getProperty('filter.show.uncached'), '')
            self.assertNotIn('[UncachedGrp] Show - 01 [1080p]', [s['release_title'] for s in dlg.displayed_sources])

            # Clicking hidden uncached buttons 202 / 204 is a no-op
            dlg.onClick(202)
            self.assertEqual(dlg.view_mode, 'both')
            dlg.onClick(204)
            self.assertEqual(dlg.view_mode, 'both')

            # Legacy cycle button 15 only cycles through both -> cached -> embeds
            visited = [dlg.view_mode]
            for _ in range(3):
                dlg.onClick(15)
                visited.append(dlg.view_mode)
            self.assertEqual(visited, ['both', 'cached', 'embeds', 'both'])

    def test_master_filter_disable_and_individual_filter_hiding(self):
        # 1. Master switch OFF hides entire bar and defaults to 'both' (Cached & Embeds)
        control.setBool('source_select.filters.enabled', False)
        with KodiProfile('22', strict_skin_controls=True):
            dlg = SourceSelect('source_select.xml', control.ADDON_PATH, actionArgs={'ui_review': True}, sources=_sample_sources())
            dlg.onInit()
            self.assertEqual(dlg.getProperty('filter.bar.visible'), '')
            self.assertEqual(dlg.view_mode, 'both')
            self.assertEqual(len(dlg.displayed_sources), 3)
            # Clicking any filter button while master toggle is OFF is ignored
            dlg.onClick(205)
            self.assertEqual(dlg.view_mode, 'both')

        # 2. Hiding 'both' and 'uncached' starts on first enabled view ('both_uncached')
        control.setBool('source_select.filters.enabled', True)
        control.setBool('source_select.filter.both', False)
        control.setBool('source_select.filter.uncached', False)
        with KodiProfile('22', strict_skin_controls=True):
            dlg = SourceSelect('source_select.xml', control.ADDON_PATH, actionArgs={'ui_review': True}, sources=_sample_sources())
            dlg.onInit()
            self.assertEqual(dlg.getProperty('filter.bar.visible'), 'true')
            self.assertEqual(dlg.getProperty('filter.show.both'), '')
            self.assertEqual(dlg.getProperty('filter.show.uncached'), '')
            self.assertEqual(dlg.getProperty('filter.show.both_uncached'), 'true')
            self.assertEqual(dlg.view_mode, 'both_uncached')
            self.assertEqual(len(dlg.displayed_sources), 4)

    def test_torrent_sources_worker_strips_cached_uncached_when_show_uncached_disabled(self):
        control.setBool('show.uncached', False)
        worker_host = pages.Sources.__new__(pages.Sources)
        worker_host.canceled = False
        worker_host._results_lock = MagicMock()
        worker_host._results_lock.__enter__ = MagicMock(return_value=None)
        worker_host._results_lock.__exit__ = MagicMock(return_value=False)
        worker_host.torrentUnCacheSources = []
        worker_host.torrentCacheSources = []
        worker_host.torrentSources = []
        worker_host.remainingProviders = ['nyaa']

        stale_cached_payload = {
            'cached': [{'release_title': 'Cached Pack', 'cached': True, 'hash': 'a' * 40}],
            'uncached': [{'release_title': 'Uncached Pack', 'cached': False, 'hash': 'b' * 40}],
        }
        fake_mod = MagicMock()
        fake_mod.Sources.return_value.get_sources = MagicMock(return_value=stale_cached_payload)

        with patch.dict(pages._TORRENT_MODULES, {'nyaa': (fake_mod, 'nyaa')}), \
             patch('resources.lib.pages.database.get', return_value=stale_cached_payload), \
             patch('resources.lib.pages.database.was_last_get_cache_hit', return_value=True), \
             patch('resources.lib.pages.database.record_provider_scrape_event'), \
             patch('resources.lib.pages.circuit_breaker.record_success'):
            worker_host._torrent_sources_worker('nyaa', 'Show', 8917, 1, 'FINISHED', 'episode', False, 1, None)

        self.assertEqual(len(worker_host.torrentCacheSources), 1)
        self.assertEqual(len(worker_host.torrentUnCacheSources), 0)
        self.assertEqual(len(worker_host.torrentSources), 1)
        self.assertTrue(all(s.get('cached') is True for s in worker_host.torrentSources))

    def test_skin_xml_filter_bar_geometry_and_controls(self):
        for fname in ('source_select.xml', 'source_select_alt.xml'):
            xml_path = os.path.join(control.ADDON_PATH, 'resources', 'skins', 'Default', '1080i', fname)
            root = ET.parse(xml_path).getroot()
            ctrl_ids = {c.get('id') for c in root.iter('control') if c.get('id')}
            for expected_id in ('1000', '17', '200', '201', '202', '203', '204', '205'):
                self.assertIn(expected_id, ctrl_ids, f"Missing control id={expected_id} in {fname}")


if __name__ == '__main__':
    unittest.main()
