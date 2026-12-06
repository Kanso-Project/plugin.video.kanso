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
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import xbmcgui
from resources.lib.ui import control, listitem_builder


class TestListItemBuilder(unittest.TestCase):
    """Wave 1 unit tests for ui/listitem_builder.py and control.py re-export continuity."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='otaku_listitem_test_')
        control._directory_ended = False
        control._artwork_cache.clear()
        control._studio_logo_index_cache.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        control._directory_ended = False
        control._artwork_cache.clear()
        control._studio_logo_index_cache.clear()

    # ── Re-export identity & direct bindings ───────────────────────────────

    def test_control_reexports_are_direct_bindings_with_shared_studio_cache(self):
        """control.py must directly bind listitem_builder functions and share _studio_logo_index_cache."""
        for attr in (
            'get_studio_logo_path', 'set_videotags', 'item_looks_like_next_page_row',
            'schedule_next_page_prefetch', 'xbmc_add_dir', 'bulk_draw_items',
            'end_directory', 'draw_items', 'bulk_dir_list', 'get_view_type',
            '_normalize_studio_slug', '_dir_list_item_worker',
        ):
            self.assertIs(getattr(control, attr), getattr(listitem_builder, attr))
        self.assertIs(control._studio_logo_index_cache, listitem_builder._studio_logo_index_cache)
        self.assertIs(control._STUDIO_LOGO_ALIASES, listitem_builder._STUDIO_LOGO_ALIASES)

    # ── Studio logo resolution (happy + edge/negative) ─────────────────────

    def test_get_studio_logo_path_resolves_alias_and_normalizes_unicode(self):
        """Happy + edge: resolves normalized studio slug and alias mapping inside CONTEXT_ADDON_PATH."""
        studio_dir = os.path.join(self.tmp_dir, 'resources', 'images', 'studios', 'coloured')
        os.makedirs(studio_dir, exist_ok=True)
        pierrot_png = os.path.join(studio_dir, 'Pierrot.png')
        with open(pierrot_png, 'wb') as fh:
            fh.write(b'\x89PNG')

        with patch.object(control, 'CONTEXT_ADDON_PATH', self.tmp_dir):
            # Alias: 'Studio Pierrot' -> 'pierrot'
            self.assertEqual(listitem_builder.get_studio_logo_path('Studio Pierrot', 'coloured'), pierrot_png)
            # Diacritic/punctuation normalization
            self.assertEqual(listitem_builder._normalize_studio_slug('A-1 Pictures (Café)'), 'a1picturescafe')

    def test_get_studio_logo_path_rejects_empty_none_or_disabled_style(self):
        """Negative: empty studio name or style in (None, '', 'none') returns empty string."""
        self.assertEqual(listitem_builder.get_studio_logo_path('', 'coloured'), '')
        self.assertEqual(listitem_builder.get_studio_logo_path(None, 'coloured'), '')
        self.assertEqual(listitem_builder.get_studio_logo_path('MAPPA', None), '')
        self.assertEqual(listitem_builder.get_studio_logo_path('MAPPA', ''), '')
        self.assertEqual(listitem_builder.get_studio_logo_path('MAPPA', 'none'), '')

    def test_get_studio_logo_path_handles_missing_directory_gracefully(self):
        """Negative: non-existent studios directory returns exact_path fallback without raising."""
        missing_root = os.path.join(self.tmp_dir, 'does_not_exist')
        with patch.object(control, 'CONTEXT_ADDON_PATH', missing_root):
            res = listitem_builder.get_studio_logo_path('UnknownStudio', 'white')
        self.assertTrue(res.endswith(os.path.join('white', 'UnknownStudio.png')))
        self.assertEqual(control._studio_logo_index_cache.get('white'), {})

    # ── set_videotags (SWIG coercion, Kodi 21/22 parity, invalid types) ────

    def test_set_videotags_populates_metadata_datetime_and_kodi22_tags(self):
        """Happy: populates core InfoTagVideo fields, setDateTime, UniqueIDs, and Kodi 22 tags."""
        li = xbmcgui.ListItem('Episode 1', offscreen=True)
        info = {
            'title': 'Episode 1',
            'mediatype': 'episode',
            'tvshowtitle': 'Frieren',
            'plot': 'Journey begins',
            'season_plot': 'Season 1 arc',
            'premiered': '2023-09-29',
            'genre': ['Fantasy', 'Adventure'],
            'rating': {'score': 9.3, 'votes': 500000},
            'season': 1,
            'episode': 1,
            'duration': 1440,
            'studio': ['Madhouse'],
            'country': ['JP'],
            'tagline': 'Beyond Journey End',
            'UniqueIDs': {'mal_id': 52991, 'imdb': 'tt22248376', 'empty': None, 'bad': 'null'},
            'cast': [{'name': 'Atsumi Tanezaki', 'role': 'Frieren', 'index': 0, 'thumbnail': None}],
        }
        listitem_builder.set_videotags(li, info)
        vinfo = li.getVideoInfoTag()
        self.assertEqual(vinfo.getTitle(), 'Episode 1')
        self.assertEqual(vinfo.getMediaType(), 'episode')
        self.assertEqual(vinfo.getYear(), 2023)
        self.assertEqual(li.getProperty('SeasonPlot'), 'Season 1 arc')
        self.assertEqual(li.getProperty('OriginalLanguage'), 'ja')
        self.assertEqual(li.getProperty('tagline'), 'Beyond Journey End')
        self.assertEqual(li.getProperty('mal_id'), '52991')
        self.assertEqual(li.getProperty('empty'), '')
        self.assertEqual(li.getProperty('bad'), '')

    def test_set_videotags_handles_malformed_numeric_fields_and_non_dict_cast(self):
        """Negative/edge: bad int/float strings and non-dict cast entries never raise."""
        li = xbmcgui.ListItem('BadMeta', offscreen=True)
        info = {
            'year': 'not_a_year',
            'rating': {'score': 'NaN_bad', 'votes': 'bad'},
            'season': 'invalid',
            'episode': 'invalid',
            'playcount': 'invalid',
            'duration': 'invalid',
            'resume': 'invalid',
            'cast': ['not_a_dict', {'name': None, 'role': None, 'index': None, 'thumbnail': None}],
            'UniqueIDs': {'mal_id': '', 'tmdb': 'None'},
        }
        listitem_builder.set_videotags(li, info)
        vinfo = li.getVideoInfoTag()
        self.assertEqual(vinfo.getRating(), (0.0, 0))
        self.assertEqual(li.getProperty('mal_id'), '')

    def test_set_videotags_does_not_false_positive_hdr_on_generic_title(self):
        """Negative: 'HDR' inside generic display title must NOT trigger HDR properties."""
        li = xbmcgui.ListItem('HDR Adventures', offscreen=True)
        listitem_builder.set_videotags(li, {'title': 'My HDR10 DolbyVision Adventure'})
        self.assertEqual(li.getProperty('hdr_type'), '')
        self.assertEqual(li.getProperty('hdr_badge'), '')

    # ── bulk_draw_items / end_directory / xbmc_add_dir / SpecialSort ───────

    def test_bulk_draw_items_passes_total_items_third_argument(self):
        """Wave 1 Kodi best practice: addDirectoryItems MUST receive totalItems=len(list_items)."""
        sample_items = [
            {'name': 'Show A', 'url': 'animes/1/', 'image': {}, 'info': {'title': 'Show A'}, 'cm': [], 'isfolder': True, 'isplayable': False},
            {'name': 'Show B', 'url': 'animes/2/', 'image': {}, 'info': {'title': 'Show B'}, 'cm': [], 'isfolder': True, 'isplayable': False},
        ]
        with patch.object(control.xbmcplugin, 'addDirectoryItems', return_value=True) as mock_add:
            ok = listitem_builder.bulk_draw_items(sample_items)
        self.assertTrue(ok)
        mock_add.assert_called_once()
        args = mock_add.call_args[0]
        self.assertEqual(len(args), 3)
        self.assertEqual(args[0], control.HANDLE)
        self.assertEqual(len(args[1]), 2)
        self.assertEqual(args[2], 2)

    def test_bulk_draw_items_filters_none_entries_and_passes_zero_total_for_empty(self):
        """Negative/edge: None items in video_data are skipped and empty list passes totalItems=0."""
        with patch.object(control.xbmcplugin, 'addDirectoryItems', return_value=True) as mock_add:
            listitem_builder.bulk_draw_items([None, None])
        args = mock_add.call_args[0]
        self.assertEqual(args[1], [])
        self.assertEqual(args[2], 0)

    def test_xbmc_add_dir_pins_next_page_bottom_and_filter_rows_top(self):
        """Edge: Next Page rows receive SpecialSort=bottom and filter rows receive SpecialSort=top."""
        _, li_next, _ = listitem_builder.xbmc_add_dir(
            'Next Page (2)', 'trending?page=2', {'icon': 'special://home/next.png'}, {}, [], True, True, False,
        )
        _, li_filter, _ = listitem_builder.xbmc_add_dir(
            '[Filter...]', 'multipage_filter/trending', {}, {}, [], True, False, False,
        )
        self.assertEqual(li_next.getProperty('SpecialSort'), 'bottom')
        self.assertEqual(li_filter.getProperty('SpecialSort'), 'top')

    def test_xbmc_add_dir_non_bulk_mode_handles_none_name_url_and_bad_cm(self):
        """Negative: None name/url and malformed context menu entries coerce cleanly without TypeError."""
        with patch.object(control.xbmcplugin, 'addDirectoryItem', return_value=True) as mock_single:
            res = listitem_builder.xbmc_add_dir(
                None, None, None, None, [None, ('OnlyOne',), (None, 'cmd'), ('Valid', 'RunPlugin(x)')], False, False, True,
            )
        self.assertTrue(res)
        mock_single.assert_called_once()
        li = mock_single.call_args[0][2]
        self.assertEqual(li.getProperty('IsPlayable'), 'true')

    def test_end_directory_is_idempotent_and_skips_negative_handle(self):
        """Negative/edge: end_directory ignores handle < 0 and only fires endOfDirectory once."""
        with patch.object(control.xbmcplugin, 'endOfDirectory') as mock_end:
            listitem_builder.end_directory(handle=-1, succeeded=False)
            mock_end.assert_not_called()
            self.assertTrue(control._directory_ended)

            control._directory_ended = False
            listitem_builder.end_directory(handle=42, succeeded=True, cacheToDisc=False)
            listitem_builder.end_directory(handle=42, succeeded=True, cacheToDisc=False)
            mock_end.assert_called_once_with(42, succeeded=True, cacheToDisc=False)

    def test_item_looks_like_next_page_row_negative_inputs(self):
        """Negative: non-dict, missing image, or non-next icon returns False."""
        self.assertFalse(listitem_builder.item_looks_like_next_page_row(None))
        self.assertFalse(listitem_builder.item_looks_like_next_page_row('next.png'))
        self.assertFalse(listitem_builder.item_looks_like_next_page_row({'image': 123}))
        self.assertFalse(listitem_builder.item_looks_like_next_page_row({'image': {'icon': 'poster.png'}}))
        self.assertTrue(listitem_builder.item_looks_like_next_page_row({'image': r'C:\icons\Next.PNG'}))

    def test_get_view_type_known_and_unknown_fallback(self):
        """Edge: unknown view names default safely to 50."""
        self.assertEqual(listitem_builder.get_view_type('Poster'), 51)
        self.assertEqual(listitem_builder.get_view_type('List'), 0)
        self.assertEqual(listitem_builder.get_view_type('NonExistentView'), 50)
        self.assertEqual(listitem_builder.get_view_type(None), 50)

    def test_schedule_next_page_prefetch_is_safe_noop(self):
        """Edge: schedule_next_page_prefetch must never invoke the callable in short-lived invokers."""
        sentinel = MagicMock()
        self.assertIsNone(listitem_builder.schedule_next_page_prefetch([{'a': 1}], sentinel))
        sentinel.assert_not_called()


if __name__ == '__main__':
    unittest.main()
