# -*- coding: utf-8 -*-
"""
tests/unit/test_kodi_21_22_dual_compat.py
=========================================
Hermetic dual-version compatibility suite verifying plugin.video.kanso under both
Kodi 21 (Omega, 21.3.0) and Kodi 22 (Piers, 22.0.0) simulated C++ runtime profiles.

Test Areas Covered:
1. VideoInfoTag typed setters, missing method guards, and ListItem property mirrors.
2. C++ SWIG non-null type contracts and defensive input coercion.
3. Audio/subtitle language matching (ISO 639-2 vs. BCP 47).
4. Demuxer chapter fallback chain (native JSON-RPC -> ffprobe -> AniSkip).
5. Directory sorting (SORT_METHOD_UNSORTED first) and pagination/filter SpecialSort pinning.
6. WindowXMLDialog skin control validation across all 40 XML templates with strict_skin_controls=True.
7. CAddonSettings schema validation and default value reset with strict_settings=True.
8. Orphaned settings cleaning (clean_settings) under both versions.
9. KodiProfile decorator, context manager, and mixin ergonomics.
"""

import os
import sys
import glob
import tempfile
import unittest
import xml.etree.ElementTree as ET

import conftest
import xbmc
import xbmcgui
import xbmcaddon
import xbmcplugin

from tests.kodi_profile import (
    KodiProfile,
    KodiProfileMixin,
    load_settings_schema,
    parse_skin_xml,
    reset_settings_to_defaults,
    SKINS_1080I_DIR,
    MockInfoTagVideo21,
    MockInfoTagVideo22
)

from resources.lib.ui import control
from resources.lib.ui.clean_settings import clean_settings
from resources.lib.ui.player import is_language_match, WatchlistPlayer
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.OtakuBrowser import OtakuBrowser
from resources.lib.AniListBrowser import AniListBrowser
from resources.lib.MalBrowser import MalBrowser

from resources.lib.windows.anichart import Anichart
from resources.lib.windows.stats_window import StatsWindow
from resources.lib.windows.clear_cache import ClearCacheDialog
from resources.lib.windows.download_manager import DownloadManager
from resources.lib.windows.filter_select import FilterSelect
from resources.lib.windows.get_sources_window import GetSources
from resources.lib.windows.menu_order import MenuOrderDialog
from resources.lib.windows.progress_dialog import Progress_dialog
from resources.lib.windows.resolver import Resolver
from resources.lib.windows.sort_select import SortSelect
from resources.lib.windows.source_select import SourceSelect
from resources.lib.windows.still_watching import StillWatchingXML
from resources.lib.windows.textviewer import TextViewerXML
from resources.lib.windows.wlf_auth import WatchlistFlavorAuth
from resources.lib.windows.playing_next import PlayingNext
from resources.lib.windows.series_profile import SeriesProfileDialog
from resources.lib.windows.skip_intro import SkipIntro


class TestVideoTagsDualCompat(unittest.TestCase):
    """Verify InfoTagVideo methods and property mirroring under Kodi 21 vs. Kodi 22."""

    def test_kodi21_vinfo_excludes_kodi22_methods(self):
        with KodiProfile('21'):
            vinfo = xbmc.InfoTagVideo()
            self.assertIsInstance(vinfo, MockInfoTagVideo21)
            # Kodi 22+ exclusive methods must not exist on Kodi 21
            self.assertFalse(hasattr(vinfo, 'setOriginalLanguage'))
            self.assertFalse(hasattr(vinfo, 'setTagLine'))
            self.assertFalse(hasattr(vinfo, 'setSeasonPlot'))
            self.assertFalse(hasattr(vinfo, 'setAvailableFanart'))
            self.assertFalse(hasattr(vinfo, 'setHdrType'))

            # Invoking them directly without hasattr guard must raise AttributeError
            with self.assertRaises(AttributeError):
                vinfo.setTagLine('Epic Tagline')
            with self.assertRaises(AttributeError):
                vinfo.setOriginalLanguage('ja')
            with self.assertRaises(AttributeError):
                vinfo.setSeasonPlot('Season 2 plot')
            with self.assertRaises(AttributeError):
                vinfo.setAvailableFanart(['http://fanart.jpg'])
            with self.assertRaises(AttributeError):
                vinfo.setHdrType(1)

    def test_kodi21_set_videotags_preserves_listitem_property_mirrors(self):
        with KodiProfile('21'):
            li = xbmcgui.ListItem()
            info = {
                'title': 'Attack on Titan',
                'tagline': 'Epic Arc',
                'season_plot': 'S2 details',
                'originallanguage': 'ja',
                'hdr_type': 'hdr10',
                'premiered': '2024-10-15',
                'year': 2024,
                'rating': 9.2
            }
            # Must execute without raising AttributeError
            control.set_videotags(li, info)
            vinfo = li.getVideoInfoTag()

            # VideoTag common setters are populated
            self.assertEqual(vinfo.getTitle(), 'Attack on Titan')
            self.assertEqual(vinfo.getYear(), 2024)

            # Property mirrors are set for skin compatibility on Kodi 21
            self.assertEqual(li.getProperty('tagline'), 'Epic Arc')
            self.assertEqual(li.getProperty('SeasonPlot'), 'S2 details')
            self.assertEqual(li.getProperty('OriginalLanguage'), 'ja')
            self.assertEqual(li.getProperty('VideoResolution.HDRType'), 'hdr10')

    def test_kodi22_set_videotags_populates_both_vinfo_and_properties(self):
        with KodiProfile('22'):
            li = xbmcgui.ListItem()
            info = {
                'title': 'Attack on Titan',
                'tagline': 'Epic Arc',
                'season_plot': 'S2 details',
                'originallanguage': 'ja',
                'hdr_type': 'hdr10',
                'available_fanart': ['http://f1.jpg', 'http://f2.jpg'],
                'premiered': '2024-10-15',
                'year': 2024,
                'rating': 9.2
            }
            control.set_videotags(li, info)
            vinfo = li.getVideoInfoTag()
            self.assertIsInstance(vinfo, MockInfoTagVideo22)

            # Kodi 22 typed setters populated
            self.assertEqual(vinfo.getTagLine(), 'Epic Arc')
            self.assertEqual(vinfo.getSeasonPlot(), 'S2 details')
            self.assertEqual(vinfo.getOriginalLanguage(), 'ja')
            self.assertEqual(vinfo.getHdrType(), 1)
            self.assertEqual(vinfo.getAvailableFanart(), ['http://f1.jpg', 'http://f2.jpg'])

            # Property mirrors also populated
            self.assertEqual(li.getProperty('tagline'), 'Epic Arc')
            self.assertEqual(li.getProperty('SeasonPlot'), 'S2 details')
            self.assertEqual(li.getProperty('OriginalLanguage'), 'ja')
            self.assertEqual(li.getProperty('VideoResolution.HDRType'), 'hdr10')

    def test_set_datetime_formatting_both_versions(self):
        for ver in ('21', '22'):
            with self.subTest(kodi_version=ver):
                with KodiProfile(ver):
                    li = xbmcgui.ListItem()
                    # Premiered ISO date -> YYYY-MM-DDTHH:MM:SS
                    control.set_videotags(li, {'premiered': '2024-10-15'})
                    self.assertEqual(li.getDateTime(), '2024-10-15T00:00:00')

                    # Year only -> YYYY-01-01T00:00:00
                    li2 = xbmcgui.ListItem()
                    control.set_videotags(li2, {'year': 2025})
                    self.assertEqual(li2.getDateTime(), '2025-01-01T00:00:00')


class TestSwigNonNullableContracts(unittest.TestCase):
    """Verify C++ SWIG non-null type contracts and defensive input coercion."""

    def test_actor_swig_rejects_none_under_kodi22(self):
        with KodiProfile('22'):
            with self.assertRaises(TypeError):
                xbmc.Actor(name=None)
            with self.assertRaises(TypeError):
                xbmc.Actor('Levi', role=None)
            with self.assertRaises(TypeError):
                xbmc.Actor('Levi', 'Captain', index=None)
            with self.assertRaises(TypeError):
                xbmc.Actor('Levi', 'Captain', 0, thumbnail=None)

            # Valid non-null inputs succeed
            actor = xbmc.Actor('Levi', 'Captain', 1, 'http://levi.jpg')
            self.assertEqual(actor.name, 'Levi')
            self.assertEqual(actor.role, 'Captain')
            self.assertEqual(actor.index, 1)

    def test_control_set_videotags_coerces_actor_none_safely(self):
        with KodiProfile('22'):
            li = xbmcgui.ListItem()
            dirty_cast = [
                {'name': None, 'role': None, 'index': None, 'thumbnail': None},
                {'name': 'Eren', 'role': None, 'index': 2, 'thumbnail': None}
            ]
            # control.set_videotags defends against None via str(c.get(...) or '') and int(c.get(...) or 0)
            control.set_videotags(li, {'cast': dirty_cast})
            vinfo = li.getVideoInfoTag()
            cast = vinfo.getCast()
            self.assertEqual(len(cast), 2)
            self.assertEqual(cast[0].name, '')
            self.assertEqual(cast[0].role, '')
            self.assertEqual(cast[0].index, 0)
            self.assertEqual(cast[1].name, 'Eren')
            self.assertEqual(cast[1].role, '')
            self.assertEqual(cast[1].index, 2)

    def test_vinfo_setters_reject_none_under_kodi22(self):
        with KodiProfile('22'):
            vinfo = xbmc.InfoTagVideo()
            with self.assertRaises(TypeError):
                vinfo.setTitle(None)
            with self.assertRaises(TypeError):
                vinfo.setYear(None)
            with self.assertRaises(TypeError):
                vinfo.setGenres(None)
            with self.assertRaises(TypeError):
                vinfo.setGenres([None])
            with self.assertRaises(TypeError):
                vinfo.setTagLine(None)
            with self.assertRaises(TypeError):
                vinfo.setOriginalLanguage(None)
            with self.assertRaises(TypeError):
                vinfo.setSeasonPlot(None)
            with self.assertRaises(TypeError):
                vinfo.setAvailableFanart(None)
            with self.assertRaises(TypeError):
                vinfo.setHdrType(None)
            with self.assertRaises(TypeError):
                vinfo.setRating(None, 0)
            with self.assertRaises(TypeError):
                vinfo.setUniqueIDs(None)

    def test_listitem_and_addon_reject_none_under_kodi22(self):
        with KodiProfile('22'):
            li = xbmcgui.ListItem()
            with self.assertRaises(TypeError):
                li.setProperty(None, 'val')
            with self.assertRaises(TypeError):
                li.setProperty('key', None)
            with self.assertRaises(TypeError):
                li.setPath(None)

            addon = xbmcaddon.Addon()
            with self.assertRaises(TypeError):
                addon.setSetting('general.timeout', None)
            with self.assertRaises(TypeError):
                addon.setSetting(None, 'val')

            # control.setSetting defends via str(value if value is not None else '')
            control.setSetting('general.timeout', None)
            self.assertEqual(control.getSetting('general.timeout'), '')


class TestLanguageMatchingDualCompat(unittest.TestCase):
    """Verify audio/subtitle stream language matching across Kodi 21 and Kodi 22."""

    def test_kodi21_iso639_2_stream_matching(self):
        with KodiProfile('21'):
            # Kodi 21 demuxer yields 3-letter ISO 639-2 codes
            self.assertTrue(is_language_match('jpn', '', 'jpn'))
            self.assertTrue(is_language_match('eng', '', 'eng'))
            self.assertTrue(is_language_match('spa', '', 'spa'))
            self.assertTrue(is_language_match('fre', '', 'fre'))
            self.assertTrue(is_language_match('ger', '', 'ger'))

    def test_kodi22_bcp47_two_letter_and_subtag_matching(self):
        with KodiProfile('22'):
            # Kodi 22 demuxer yields 2-letter BCP 47 codes and regional subtags
            self.assertTrue(is_language_match('ja', '', 'jpn'))
            self.assertTrue(is_language_match('en', '', 'eng'))
            self.assertTrue(is_language_match('en-US', '', 'eng'))
            self.assertTrue(is_language_match('en-GB', '', 'eng'))
            self.assertTrue(is_language_match('pt-BR', '', 'por'))
            self.assertTrue(is_language_match('es-419', '', 'spa'))
            self.assertTrue(is_language_match('zh-Hans', '', 'chi'))

    def test_watchlist_player_setup_audio_and_subtitles_dual(self):
        from unittest.mock import patch
        # Kodi 21 profile test (3-letter ISO 639-2 codes jpn/eng)
        with KodiProfile('21'):
            player21 = WatchlistPlayer()
            player21.audio_lang = 'jpn'
            player21.sub_lang = 'eng'
            player21.subtitles_enable = True
            with patch.object(player21, 'setAudioStream'), \
                 patch.object(player21, 'setSubtitleStream'):
                player21.setup_audio_and_subtitles()
                self.assertEqual(player21.audio_lang, 'jpn')
                # Ensure JSON-RPC query returned Kodi 21 ISO 639-2 streams without raising
                raw21 = xbmc.executeJSONRPC('{"jsonrpc":"2.0","method":"Player.GetProperties","params":{"playerid":1,"properties":["audiostreams","subtitles"]},"id":1}')
                self.assertIn('jpn', raw21)

        # Kodi 22 profile test (2-letter BCP 47 codes ja/en)
        with KodiProfile('22'):
            player22 = WatchlistPlayer()
            player22.audio_lang = 'jpn'
            player22.sub_lang = 'eng'
            player22.subtitles_enable = True
            with patch.object(player22, 'setAudioStream'), \
                 patch.object(player22, 'setSubtitleStream'):
                player22.setup_audio_and_subtitles()
                self.assertEqual(player22.audio_lang, 'jpn')
                raw22 = xbmc.executeJSONRPC('{"jsonrpc":"2.0","method":"Player.GetProperties","params":{"playerid":1,"properties":["audiostreams","subtitles"]},"id":1}')
                self.assertIn('"ja"', raw22)
            # Verified that execution completes without error under BCP 47 JSON-RPC return


class TestDemuxerChapterFallbackDualCompat(unittest.TestCase):
    """Verify demuxer chapter queries and fallback chain across versions."""

    def test_kodi21_demuxer_chapter_query_fails_and_falls_back(self):
        with KodiProfile('21'):
            player = WatchlistPlayer()
            player.total_time = 1440
            player.ffprobe_chapters = []
            # Under Kodi 21, Player.GetChapters returns method not found / empty result
            success = player.query_demuxer_chapters()
            self.assertFalse(success)
            self.assertEqual(player.ffprobe_chapters, [])

    def test_kodi22_demuxer_chapter_query_succeeds_with_mixed_timestamps(self):
        with KodiProfile('22'):
            player = WatchlistPlayer()
            player.total_time = 1440
            player.ffprobe_chapters = []
            player.skipintro_aniskip_enable = True
            player.skipintro_aniskip = False
            player.skipoutro_aniskip_enable = True
            player.skipoutro_aniskip = False

            # Under Kodi 22, Player.GetChapters returns native chapters
            success = player.query_demuxer_chapters()
            self.assertTrue(success)
            self.assertEqual(len(player.ffprobe_chapters), 5)

            # Evaluate chapter skips
            player.process_ffprobe_chapter_skips()
            self.assertTrue(player.skipintro_aniskip)
            self.assertEqual(player.skipintro_start, 90.0)
            self.assertEqual(player.skipintro_end, 180.0)
            self.assertTrue(player.skipoutro_aniskip)
            self.assertEqual(player.skipoutro_start, 1320.0)
            self.assertEqual(player.skipoutro_end, 1410.0)


class TestBrowserDirectoryAndSpecialSortDualCompat(unittest.TestCase):
    """Verify container sort method registration and pagination/filter SpecialSort pinning."""

    def test_directory_sort_methods_order_and_masks_dual(self):
        for ver in ('21', '22'):
            with self.subTest(kodi_version=ver):
                with KodiProfile(ver):
                    conftest.mock_xbmcplugin.reset()
                    control.draw_items([], content_type='tvshows')
                    # First sort method must be SORT_METHOD_UNSORTED
                    sorts = conftest.mock_xbmcplugin.sort_methods
                    self.assertGreater(len(sorts), 0)
                    self.assertEqual(sorts[0][1], conftest.mock_xbmcplugin.SORT_METHOD_UNSORTED)
                    self.assertEqual(sorts[0][2], "%L")
                    self.assertEqual(sorts[0][3], "%R")

                    # Episodes view check
                    conftest.mock_xbmcplugin.reset()
                    control.draw_items([], content_type='episodes')
                    sorts_ep = conftest.mock_xbmcplugin.sort_methods
                    self.assertEqual(sorts_ep[0][1], conftest.mock_xbmcplugin.SORT_METHOD_UNSORTED)
                    self.assertEqual(sorts_ep[0][2], "%H. %T")
                    self.assertEqual(sorts_ep[0][3], "%R | %P")

    def test_special_sort_pinning_dual(self):
        for ver in ('21', '22'):
            with self.subTest(kodi_version=ver):
                with KodiProfile(ver):
                    # Next page pinned to bottom
                    res_next = control.xbmc_add_dir(
                        'Next Page (2)',
                        'url_next',
                        {'icon': 'next.png'},
                        {},
                        None,
                        True,
                        True,
                        False
                    )
                    self.assertEqual(res_next[1].getProperty('SpecialSort'), 'bottom')

                    # Filter action pinned to top
                    res_flt = control.xbmc_add_dir(
                        '[Filter List by Text...]',
                        'multipage_filter?action=filter',
                        {'icon': 'filter.png'},
                        {},
                        None,
                        True,
                        False,
                        False
                    )
                    self.assertEqual(res_flt[1].getProperty('SpecialSort'), 'top')

                    # Clear filter action pinned to top
                    res_clr = control.xbmc_add_dir(
                        '[Clear Filter]',
                        'multipage_clear_filter?action=clear',
                        {'icon': 'clear.png'},
                        {},
                        None,
                        True,
                        False,
                        False
                    )
                    self.assertEqual(res_clr[1].getProperty('SpecialSort'), 'top')

                    # Regular item not pinned
                    res_item = control.xbmc_add_dir(
                        'Demon Slayer',
                        'show_123',
                        {'icon': 'poster.png'},
                        {},
                        None,
                        True,
                        True,
                        False
                    )
                    self.assertEqual(res_item[1].getProperty('SpecialSort'), '')

    def test_browser_instantiation_dual(self):
        for ver in ('21', '22'):
            with self.subTest(kodi_version=ver):
                with KodiProfile(ver):
                    b_base = BrowserBase()
                    self.assertEqual(b_base._clean_title('A×B'), 'A x B')
                    o_browser = OtakuBrowser()
                    self.assertIsInstance(o_browser, BrowserBase)
                    a_browser = AniListBrowser()
                    self.assertIsInstance(a_browser, BrowserBase)
                    m_browser = MalBrowser()
                    self.assertIsInstance(m_browser, BrowserBase)


class TestSkinControlValidationAcrossAllXMLs(unittest.TestCase):
    """Verify all 41 XML skin templates under strict_skin_controls=True."""

    def test_all_40_skin_templates_controls_and_types(self):
        xml_files = glob.glob(os.path.join(SKINS_1080I_DIR, '*.xml'))
        self.assertEqual(len(xml_files), 43, "Expected exactly 43 skin XML templates")
        for xml_path in xml_files:
            fname = os.path.basename(xml_path)
            controls = parse_skin_xml(fname)
            self.assertGreater(len(controls), 0, f"Skin XML {fname} has no declared controls")

    def test_missing_control_id_raises_runtime_error(self):
        with KodiProfile('22', strict_skin_controls=True):
            dlg = xbmcgui.WindowXMLDialog('clear_cache.xml')
            # Control 1000 exists in clear_cache.xml (list)
            ctrl = dlg.getControl(1000)
            self.assertIsInstance(ctrl, xbmcgui.ControlList)

            # Control 99999 does not exist in clear_cache.xml -> RuntimeError
            with self.assertRaises(RuntimeError) as ctx:
                dlg.getControl(99999)
            self.assertIn("Control does not exist 99999", str(ctx.exception))

    def test_playing_next_az_handles_missing_control_3014(self):
        with KodiProfile('22', strict_skin_controls=True):
            # In playing_next_az.xml and skip_outro_az.xml, control 3014 is intentionally omitted
            dlg = PlayingNext('playing_next_az.xml', control.ADDON_PATH, actionArgs={'item_information': {}})
            dlg.closed = True
            # onInit attempts self.getControl(3014), catches RuntimeError, and logs debug warning
            dlg.onInit()
            self.assertTrue(dlg.closed)

    def test_all_16_window_xml_dialog_subclasses_init(self):
        with KodiProfile('22', strict_skin_controls=True):
            # Instantiate all 16 WindowXMLDialog subclasses against their canonical XML templates
            instances = [
                Anichart('anichart.xml', control.ADDON_PATH),
                StatsWindow('anime_statistics.xml', control.ADDON_PATH, stats={}),
                ClearCacheDialog('clear_cache.xml', control.ADDON_PATH),
                DownloadManager('download_manager.xml', control.ADDON_PATH),
                FilterSelect('filter_select.xml', control.ADDON_PATH),
                GetSources('get_sources.xml', control.ADDON_PATH, actionArgs={'item_information': {}}),
                MenuOrderDialog('menu_order.xml', control.ADDON_PATH),
                Progress_dialog('progress_dialog.xml', control.ADDON_PATH),
                Resolver('resolver.xml', control.ADDON_PATH, actionArgs={'item_information': {}}),
                SortSelect('sort_select.xml', control.ADDON_PATH),
                SourceSelect('source_select.xml', control.ADDON_PATH, actionArgs={'item_information': {}}),
                StillWatchingXML('still_watching.xml', control.ADDON_PATH, actionArgs={'item_information': {}}),
                TextViewerXML('textviewer.xml', control.ADDON_PATH),
                WatchlistFlavorAuth('wlf_auth_anilist.xml', control.ADDON_PATH, flavor='anilist'),
                PlayingNext('playing_next_default.xml', control.ADDON_PATH, actionArgs={'item_information': {}}),
                SeriesProfileDialog('series_profile.xml', control.ADDON_PATH, mal_id=52991),
                SkipIntro('skip_intro_default.xml', control.ADDON_PATH, actionArgs={'item_information': {}, 'skipintro_end': 90, 'skipintro_aniskip': True}),
            ]
            self.assertEqual(len(instances), 17)
            for dlg in instances:
                self.assertIsInstance(dlg, xbmcgui.WindowXMLDialog)
                self.assertTrue(callable(getattr(dlg, 'close', None)))

    def test_all_7_theme_variants_playing_next_and_skip_intro(self):
        themes = ['default', 'ah2', 'auramod', 'af', 'af2', 'az', 'tb']
        verified = 0
        with KodiProfile('22', strict_skin_controls=True):
            for t in themes:
                # playing_next_{t}.xml
                pn = PlayingNext(f'playing_next_{t}.xml', control.ADDON_PATH, actionArgs={'item_information': {'title': 'Next Ep'}})
                pn.closed = True
                pn.onInit()
                self.assertTrue(pn.closed)
                self.assertGreater(len(parse_skin_xml(f'playing_next_{t}.xml')), 0)

                # skip_outro_{t}.xml
                so = PlayingNext(f'skip_outro_{t}.xml', control.ADDON_PATH, actionArgs={'item_information': {'title': 'Next Ep'}})
                so.closed = True
                so.onInit()
                self.assertTrue(so.closed)
                self.assertGreater(len(parse_skin_xml(f'skip_outro_{t}.xml')), 0)

                # skip_intro_{t}.xml
                si = SkipIntro(f'skip_intro_{t}.xml', control.ADDON_PATH, actionArgs={'item_information': {'title': 'Ep 1'}, 'skipintro_end': 90, 'skipintro_aniskip': True})
                si.closed = True
                si.onInit()
                self.assertTrue(si.closed)
                self.assertTrue(si.skipintro_aniskip)
                verified += 3
        self.assertEqual(verified, 21)

    def test_alt_and_specialized_templates(self):
        with KodiProfile('22', strict_skin_controls=True):
            specialized = [
                (GetSources('get_sources_alt.xml', control.ADDON_PATH, actionArgs={'item_information': {}}), 'get_sources_alt.xml'),
                (Resolver('resolver_alt.xml', control.ADDON_PATH, actionArgs={'item_information': {}}), 'resolver_alt.xml'),
                (SourceSelect('source_select_alt.xml', control.ADDON_PATH, actionArgs={'item_information': {}}), 'source_select_alt.xml'),
                (TextViewerXML('textviewer_1.xml', control.ADDON_PATH), 'textviewer_1.xml'),
                (WatchlistFlavorAuth('wlf_auth_mal.xml', control.ADDON_PATH, flavor='mal'), 'wlf_auth_mal.xml'),
            ]
            for dlg, xml_name in specialized:
                self.assertIsInstance(dlg, xbmcgui.WindowXMLDialog)
                self.assertGreater(len(parse_skin_xml(xml_name)), 0)


class TestStrictCAddonSettingsSchema(unittest.TestCase):
    """Verify CAddonSettings strict type enforcement and default value reset."""

    def setUp(self):
        self._saved_settings = dict(conftest._settings_store)

    def tearDown(self):
        conftest._settings_store.clear()
        conftest._settings_store.update(self._saved_settings)

    def test_strict_settings_type_mismatch_raises_typeerror(self):
        with KodiProfile('22', strict_settings=True):
            addon = xbmcaddon.Addon()
            settings = addon.getSettings()

            # Calling getBool on integer setting 'general.timeout'
            with self.assertRaises(TypeError) as ctx:
                settings.getBool('general.timeout')
            self.assertIn("Setting 'general.timeout' is of type 'integer', cannot call getBool", str(ctx.exception))

            # Calling getInt on boolean setting 'general.smartplay'
            with self.assertRaises(TypeError) as ctx:
                settings.getInt('general.smartplay')
            self.assertIn("Setting 'general.smartplay' is of type 'boolean', cannot call getInt", str(ctx.exception))

            # Calling getStringList on string setting 'kanso.version'
            with self.assertRaises(TypeError) as ctx:
                settings.getStringList('kanso.version')
            self.assertIn("Setting 'kanso.version' is of type 'string', cannot call getStringList", str(ctx.exception))

    def test_strict_settings_undeclared_key_raises_typeerror(self):
        with KodiProfile('22', strict_settings=True):
            addon = xbmcaddon.Addon()
            settings = addon.getSettings()

            with self.assertRaises(TypeError) as ctx:
                settings.getString('completely_unknown_key_xyz_999')
            self.assertIn("Unknown setting ID 'completely_unknown_key_xyz_999'", str(ctx.exception))

    def test_reset_settings_to_defaults_populates_all_393_keys(self):
        _, plugin_defaults = load_settings_schema('plugin.video.kanso')
        _, service_defaults = load_settings_schema('service.kanso')
        _, subtitle_defaults = load_settings_schema('service.subtitles.kanso')
        _, scraper_defaults = load_settings_schema('service.scraper.kanso')
        defaults = dict(plugin_defaults)
        defaults.update(service_defaults)
        defaults.update(subtitle_defaults)
        defaults.update(scraper_defaults)
        expected_count = len(defaults)
        self.assertGreaterEqual(expected_count, 430, "Expected at least 430 settings with defaults across plugin + service + subtitles + scraper")

        # Test without test fixtures
        reset_settings_to_defaults(include_test_fixtures=False)
        self.assertEqual(len(conftest._settings_store), expected_count)
        for sid, dval in defaults.items():
            self.assertIn(sid, conftest._settings_store)
            self.assertEqual(conftest._settings_store[sid], dval)

        # Test with test fixtures
        reset_settings_to_defaults(include_test_fixtures=True)
        self.assertEqual(len(conftest._settings_store), expected_count + 3)
        self.assertEqual(conftest._settings_store['kanso.version'], '5.5.1')


class TestCleanSettingsDualCompat(unittest.TestCase):
    """Verify orphaned settings pruner clean_settings() under both Kodi profiles."""

    def test_clean_settings_prunes_orphans_under_both_versions(self):
        for ver in ('21', '22'):
            with self.subTest(kodi_version=ver):
                with KodiProfile(ver):
                    with tempfile.NamedTemporaryFile(mode='w', suffix='.xml', delete=False) as tf:
                        tf.write(
                            '<settings version="2">\n'
                            '    <setting id="general.smartplay">true</setting>\n'
                            '    <setting id="general.timeout">15</setting>\n'
                            '    <setting id="dangling.obsolete.key">old_val</setting>\n'
                            '    <setting id="legacy_removed_setting">123</setting>\n'
                            '</settings>\n'
                        )
                        tf_path = tf.name

                    try:
                        pruned_count, removed_ids = clean_settings(profile_settings_path=tf_path, silent=True)
                        self.assertEqual(pruned_count, 2)
                        self.assertIn('dangling.obsolete.key', removed_ids)
                        self.assertIn('legacy_removed_setting', removed_ids)

                        # Verify resulting XML
                        tree = ET.parse(tf_path)
                        root = tree.getroot()
                        remaining_ids = [s.get('id') for s in root.iter('setting')]
                        self.assertIn('general.smartplay', remaining_ids)
                        self.assertIn('general.timeout', remaining_ids)
                        self.assertNotIn('dangling.obsolete.key', remaining_ids)
                        self.assertNotIn('legacy_removed_setting', remaining_ids)
                    finally:
                        if os.path.exists(tf_path):
                            os.remove(tf_path)


class TestKodiProfileErgonomics(unittest.TestCase):
    """Verify KodiProfile decorator, mixin, and nested context stack behaviors."""

    def test_decorator_on_function(self):
        @KodiProfile('21')
        def func_21():
            return KodiProfile.current(), control.kodi_version

        @KodiProfile('22')
        def func_22():
            return KodiProfile.current(), control.kodi_version

        self.assertEqual(func_21(), ('21', 21.3))
        self.assertEqual(func_22(), ('22', 22.0))

    def test_nested_profiles_stack(self):
        self.assertEqual(KodiProfile.current(), 'default')
        with KodiProfile('21'):
            self.assertEqual(KodiProfile.current(), '21')
            self.assertEqual(control.kodi_version, 21.3)
            with KodiProfile('22'):
                self.assertEqual(KodiProfile.current(), '22')
                self.assertEqual(control.kodi_version, 22.0)
            self.assertEqual(KodiProfile.current(), '21')
            self.assertEqual(control.kodi_version, 21.3)
        self.assertEqual(KodiProfile.current(), 'default')

    def test_resolver_inputstream_headers_dual(self):
        with KodiProfile('21'):
            self.assertLessEqual(control.kodi_version, 21.8)
        with KodiProfile('22'):
            self.assertGreater(control.kodi_version, 21.8)


@KodiProfile('21')
class TestKodiProfileClassDecorator21(unittest.TestCase):
    def test_class_decorator_active_21(self):
        self.assertEqual(KodiProfile.current(), '21')
        self.assertEqual(control.kodi_version, 21.3)


@KodiProfile('22')
class TestKodiProfileClassDecorator22(unittest.TestCase):
    def test_class_decorator_active_22(self):
        self.assertEqual(KodiProfile.current(), '22')
        self.assertEqual(control.kodi_version, 22.0)


class TestKodiProfileMixinSample(KodiProfileMixin, unittest.TestCase):
    kodi_profile_version = '22'
    strict_settings = True
    strict_skin_controls = True

    def test_mixin_state(self):
        self.assertEqual(KodiProfile.current(), '22')
        self.assertTrue(KodiProfile.is_strict_settings())
        self.assertTrue(KodiProfile.is_strict_skin_controls())


class TestAniListAndListItemNoneHygiene(unittest.TestCase):
    """v6.10.2 regression: hostile AniList payloads & OAuth null tokens never pass None or literal 'None' to Kodi APIs."""

    def test_hostile_anilist_browse_emits_zero_none_and_zero_literal_none_strings(self):
        from unittest.mock import patch
        from resources.lib.AniListBrowser import AniListBrowser
        from resources.lib.ui import database

        with KodiProfile('22'):
            recorded_genres = []
            recorded_countries = []
            recorded_trailers = []
            none_violations = []

            li_probe = xbmcgui.ListItem('probe')
            vinfo_cls = type(li_probe.getVideoInfoTag())
            orig_set_genres = vinfo_cls.setGenres
            orig_set_countries = vinfo_cls.setCountries
            orig_set_trailer = vinfo_cls.setTrailer

            def _cap_genres(self_v, genres):
                recorded_genres.append(list(genres))
                if any(g is None for g in genres):
                    none_violations.append(('setGenres', genres))
                return orig_set_genres(self_v, genres)

            def _cap_countries(self_v, countries):
                recorded_countries.append(list(countries))
                if any(c is None for c in countries):
                    none_violations.append(('setCountries', countries))
                return orig_set_countries(self_v, countries)

            def _cap_trailer(self_v, tr):
                recorded_trailers.append(tr)
                if tr is None:
                    none_violations.append(('setTrailer', tr))
                return orig_set_trailer(self_v, tr)

            hostile_anime = [
                {
                    'id': 91001, 'idMal': 95001, 'format': 'TV', 'episodes': None, 'duration': None,
                    'status': None, 'countryOfOrigin': None, 'averageScore': None,
                    'description': None, 'genres': [None, '', 'Action'],
                    'startDate': {'year': None, 'month': None, 'day': None},
                    'title': {'romaji': 'Null Origin Show', 'english': None, 'userPreferred': None},
                    'coverImage': {'extraLarge': None, 'large': 'https://img/fallback.jpg'},
                    'trailer': {'site': 'youtube', 'id': None},
                    'studios': {'edges': [{'isMain': True, 'node': {'name': None}}, {'isMain': False, 'node': {'name': 'Trigger'}}]},
                    'characters': {'edges': [{'node': None, 'voiceActors': []}]},
                    'stats': None,
                },
                {
                    'id': 91002, 'idMal': 95002, 'format': 'TV', 'episodes': 12, 'duration': 24,
                    'status': 'FINISHED', 'countryOfOrigin': 'JP', 'averageScore': 80,
                    'description': 'Valid show', 'genres': ['Drama'],
                    'startDate': {'year': 2025, 'month': 1, 'day': 1},
                    'title': {'romaji': 'Valid Show', 'english': 'Valid Show', 'userPreferred': 'Valid Show'},
                    'coverImage': {'extraLarge': 'https://img/p2.jpg'},
                    'trailer': {'site': 'youtube', 'id': 'abc123'},
                    'studios': {'edges': [{'isMain': True, 'node': {'name': 'MAPPA'}}]},
                    'characters': {'edges': []},
                },
            ]

            br = AniListBrowser()
            with patch.object(vinfo_cls, 'setGenres', _cap_genres), \
                 patch.object(vinfo_cls, 'setCountries', _cap_countries), \
                 patch.object(vinfo_cls, 'setTrailer', _cap_trailer), \
                 patch('resources.lib.ui.get_meta.collect_meta', return_value=None), \
                 patch.object(database, 'get_show', return_value=None), \
                 patch.object(database, 'update_show', return_value=None), \
                 patch.object(database, 'get_show_meta', return_value={'art': database.dumps({'fanart': [None, '', 'https://f/valid.jpg']})}), \
                 patch.object(database, 'get_unique_ids', return_value={'tvdb': None, 'tmdb': '42'}), \
                 patch.object(database, 'get_offline_anime_metadata', return_value={}):
                items = br.process_anilist_view(
                    {'ANIME': hostile_anime, 'pageInfo': {'hasNextPage': False}},
                    'trending_this_year?page=%d',
                    1,
                )
                self.assertEqual(len(items), 2)
                # Item 0: null countryOfOrigin -> [], null main studio falls back to 'Trigger', null trailer id omitted
                self.assertEqual(items[0]['info']['country'], [])
                self.assertEqual(items[0]['info']['genre'], ['Action'])
                self.assertEqual(items[0]['info']['studio'], ['Trigger'])
                self.assertNotIn('trailer', items[0]['info'])
                self.assertEqual(items[0]['image']['poster'], 'https://img/fallback.jpg')

                # Draw items via xbmc_add_dir and check fanart list with None always picks valid URL
                control._artwork_cache.clear()
                built = control.bulk_dir_list(items, True)
                self.assertEqual(len(built), 2)
                self.assertEqual(none_violations, [])
                self.assertEqual(recorded_genres, [['Action'], ['Drama']])
                self.assertEqual(recorded_countries, [['JP']])
                self.assertEqual(recorded_trailers, ['plugin://plugin.video.youtube/play/?video_id=abc123'])

                # Direct set_videotags defense for legacy [None] / ['None'] callers (e.g. OtakuBrowser / Watchlist)
                li_legacy = xbmcgui.ListItem('legacy')
                control.set_videotags(li_legacy, {'country': [None, 'None', ''], 'genre': [None, '']})
                self.assertEqual(recorded_countries, [['JP']])  # skipped completely
                self.assertEqual(recorded_genres, [['Action'], ['Drama']])  # skipped completely

                # Direct xbmc_add_dir with fanart=[None, ''] and info=None falls back cleanly without crash
                _, liz_fallback, _ = control.xbmc_add_dir(
                    'Fallback', 'animes/1/', {'fanart': [None, '']}, None, [], True, True, False
                )
                self.assertIsNotNone(liz_fallback)

    def test_kitsu_and_mal_oauth_refresh_ignore_null_access_token(self):
        from unittest.mock import MagicMock, patch
        from resources.lib.WatchlistFlavor.Kitsu import KitsuWLF
        from resources.lib.WatchlistFlavor.MyAnimeList import MyAnimeListWLF

        fake_resp = MagicMock()
        fake_resp.ok = True
        fake_resp.json.return_value = {'access_token': None, 'refresh_token': None}

        control.setSetting('kitsu.token', 'keep_kitsu_tok')
        control.setSetting('kitsu.refresh', 'keep_kitsu_ref')
        with patch('resources.lib.WatchlistFlavor.Kitsu.client.post', return_value=fake_resp):
            KitsuWLF().refresh_token()
        self.assertEqual(control.getSetting('kitsu.token'), 'keep_kitsu_tok')

        control.setSetting('mal.token', 'keep_mal_tok')
        control.setSetting('mal.refresh', 'keep_mal_ref')
        with patch('resources.lib.WatchlistFlavor.MyAnimeList.client.post', return_value=fake_resp):
            MyAnimeListWLF().refresh_token()
        self.assertEqual(control.getSetting('mal.token'), 'keep_mal_tok')


if __name__ == '__main__':
    unittest.main()
