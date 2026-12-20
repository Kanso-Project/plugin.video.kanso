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

from resources.lib.ui import control, router
from resources.lib.windows import menu_order
from resources.lib import Main


class TestMenuOrder(unittest.TestCase):

    def setUp(self):
        control.clearSettingsCache()
        control.clearGlobalProp('kanso.menu.needs_refresh')

    def tearDown(self):
        control.clearSettingsCache()
        control.clearGlobalProp('kanso.menu.needs_refresh')

    def test_default_menu_items_structure(self):
        """Verify DEFAULT_MENU_ITEMS contains 29 distinct items (including 4 watchlists, browse_year_season, discover) and valid metadata."""
        self.assertEqual(len(menu_order.DEFAULT_MENU_ITEMS), 29)
        self.assertEqual(len(menu_order.DEFAULT_ORDER), 29)
        self.assertEqual(len(set(menu_order.DEFAULT_ORDER)), 29)
        self.assertEqual(menu_order.DEFAULT_ORDER[:4], list(menu_order.WATCHLIST_MENU_IDS))
        self.assertIn('browse_year_season', menu_order.DEFAULT_ORDER)
        self.assertIn('discover', menu_order.DEFAULT_ORDER)

        for item_id, string_id, default_en, icon in menu_order.DEFAULT_MENU_ITEMS:
            self.assertIn(item_id, menu_order.MENU_ITEM_METADATA)
            self.assertIsInstance(string_id, int)
            self.assertIsInstance(default_en, bool)
            self.assertTrue(icon.endswith('.png'))

    def test_get_item_label_unnumbered(self):
        """Test resolving clean unnumbered localized string for menu items."""
        with patch('resources.lib.ui.control.lang', side_effect=lambda x: f"Label_{x}"):
            lbl = menu_order.get_item_label('watchlist')
            self.assertEqual(lbl, "Label_30162")
            # Verify no numbers or indices prefixed
            self.assertFalse(lbl.startswith(('0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '[')))

            lbl_custom = menu_order.get_item_label('airing_calendar')
            self.assertEqual(lbl_custom, "Label_30001")

            lbl_fallback = menu_order.get_item_label('custom_addon_tool')
            self.assertEqual(lbl_fallback, "Custom Addon Tool")

    def test_load_menu_order_defaults(self):
        """Test default loading when no settings exist."""
        with patch('resources.lib.ui.control.getSetting', return_value=''), \
             patch('resources.lib.ui.control.getStringList', return_value=[]):
            ordered_ids, enabled_set = menu_order.load_menu_order()
            self.assertEqual(ordered_ids, menu_order.DEFAULT_ORDER)
            self.assertEqual(enabled_set, set(menu_order.DEFAULT_ENABLED))

    def test_load_menu_order_legacy_watchlist_inclusion(self):
        """Test backward compatibility: individual watchlists auto-added if order unset and config lacks them."""
        with patch('resources.lib.ui.control.getSetting', return_value=''), \
             patch('resources.lib.ui.control.getStringList', return_value=['last_watched', 'trending']):
            ordered_ids, enabled_set = menu_order.load_menu_order()
            self.assertEqual(ordered_ids, menu_order.DEFAULT_ORDER)
            for wl_id in menu_order.WATCHLIST_MENU_IDS:
                self.assertIn(wl_id, enabled_set)
            self.assertIn('last_watched', enabled_set)
            self.assertIn('trending', enabled_set)

    def test_load_menu_order_migrates_legacy_watchlist_in_place(self):
        """Legacy 'watchlist' in custom order/config expands in-place to the 4 individual watchlists."""
        with patch('resources.lib.ui.control.getSetting', return_value='search,watchlist,tools'), \
             patch('resources.lib.ui.control.getStringList', return_value=['search', 'watchlist', 'tools']):
            ordered_ids, enabled_set = menu_order.load_menu_order()
            self.assertEqual(ordered_ids[:6], ['search', *menu_order.WATCHLIST_MENU_IDS, 'tools'])
            self.assertNotIn('watchlist', enabled_set)
            for wl_id in menu_order.WATCHLIST_MENU_IDS:
                self.assertIn(wl_id, enabled_set)

        # If user previously customized order and explicitly hid legacy 'watchlist', keep all 4 hidden
        with patch('resources.lib.ui.control.getSetting', return_value='search,watchlist,tools'), \
             patch('resources.lib.ui.control.getStringList', return_value=['search', 'tools']):
            ordered_ids, enabled_set = menu_order.load_menu_order()
            self.assertEqual(ordered_ids[:6], ['search', *menu_order.WATCHLIST_MENU_IDS, 'tools'])
            for wl_id in menu_order.WATCHLIST_MENU_IDS:
                self.assertNotIn(wl_id, enabled_set)

    def test_load_menu_order_custom(self):
        """Test loading custom order with missing defaults appended."""
        custom_order_str = 'search,trending,tools'
        custom_config = ['search', 'tools']
        with patch('resources.lib.ui.control.getSetting', return_value=custom_order_str), \
             patch('resources.lib.ui.control.getStringList', return_value=custom_config):
            ordered_ids, enabled_set = menu_order.load_menu_order()
            self.assertEqual(ordered_ids[:3], ['search', 'trending', 'tools'])
            self.assertEqual(len(ordered_ids), 29)
            self.assertEqual(enabled_set, {'search', 'tools'})

    def test_save_menu_order(self):
        """Test saving updates settings, sets refresh flag, and triggers refresh."""
        ordered_ids = ['search', 'watchlist', 'trending', 'tools']
        enabled_set = {'search', 'tools'}

        with patch('resources.lib.ui.control.setSetting') as mock_set_setting, \
             patch('resources.lib.ui.control.setStringList') as mock_set_string_list, \
             patch('resources.lib.ui.control.setGlobalProp') as mock_set_prop, \
             patch('resources.lib.ui.control.clearSettingsCache') as mock_clear, \
             patch('resources.lib.ui.control.refresh') as mock_refresh:

            menu_order.save_menu_order(ordered_ids, enabled_set)

            mock_set_setting.assert_called_once_with('menu.mainmenu.order', 'search,watchlist,trending,tools')
            mock_set_string_list.assert_called_once_with('menu.mainmenu.config', ['search', 'tools'])
            mock_set_prop.assert_called_once_with('kanso.menu.needs_refresh', 'true')
            mock_clear.assert_called_once()
            mock_refresh.assert_called_once()

    def test_move_item(self):
        """Test move_item boundary and displacement logic."""
        items = ['A', 'B', 'C', 'D', 'E']

        # Move Up (C from index 2 to index 1)
        new_idx = menu_order.move_item(items, 2, 1)
        self.assertEqual(new_idx, 1)
        self.assertEqual(items, ['A', 'C', 'B', 'D', 'E'])

        # Move Down (C from index 1 to index 3)
        new_idx = menu_order.move_item(items, 1, 3)
        self.assertEqual(new_idx, 3)
        self.assertEqual(items, ['A', 'B', 'D', 'C', 'E'])

        # Move to Top (C to index 0)
        new_idx = menu_order.move_item(items, 3, 0)
        self.assertEqual(new_idx, 0)
        self.assertEqual(items, ['C', 'A', 'B', 'D', 'E'])

        # Move to Bottom (C to index 4)
        new_idx = menu_order.move_item(items, 0, 4)
        self.assertEqual(new_idx, 4)
        self.assertEqual(items, ['A', 'B', 'D', 'E', 'C'])

        # Out of bounds clamping
        new_idx = menu_order.move_item(items, 4, 100)
        self.assertEqual(new_idx, 4)
        new_idx = menu_order.move_item(items, 4, -10)
        self.assertEqual(new_idx, 0)
        self.assertEqual(items, ['C', 'A', 'B', 'D', 'E'])

    def test_collect_category_menu_items_respects_custom_order(self):
        """Test that _collect_category_menu_items strictly yields items in user-configured order."""
        custom_order = 'search,tools,trending,airing_calendar,watchlist'
        enabled_config = ['search', 'tools', 'watchlist']  # trending and calendar disabled

        mock_main_items = [
            ('Calendar', 'airing_calendar', 'cal.png', {}),
            ('Trending', 'trending', 'trend.png', {}),
            ('Search', 'search', 'search.png', {}),
            ('Tools', 'tools', 'tools.png', {}),
        ]
        mock_watchlist = [("My AniList", "watchlist/anilist", "al.png", {})]

        with patch('resources.lib.ui.control.getSetting', return_value=custom_order), \
             patch('resources.lib.ui.control.getStringList', return_value=enabled_config), \
             patch('resources.lib.Main.get_menu_items', return_value=mock_main_items), \
             patch('resources.lib.Main.add_watchlist', return_value=mock_watchlist):

            result = Main._collect_category_menu_items('main', 'menu.mainmenu.config', '')

            # Expected order: search, tools, watchlist
            result_keys = [itm[1] for itm in result]
            self.assertEqual(result_keys, ['search', 'tools', 'watchlist/anilist'])

    def test_collect_category_menu_items_legacy_fallback(self):
        """Test legacy fallback when menu.mainmenu.order is empty."""
        enabled_config = ['airing_calendar', 'trending']
        mock_main_items = [
            ('Calendar', 'airing_calendar', 'cal.png', {}),
            ('Trending', 'trending', 'trend.png', {}),
            ('Search', 'search', 'search.png', {}),
        ]
        mock_watchlist = [("My AniList", "watchlist/anilist", "al.png", {})]

        with patch('resources.lib.ui.control.getSetting', return_value=''), \
             patch('resources.lib.ui.control.getStringList', return_value=enabled_config), \
             patch('resources.lib.Main.get_menu_items', return_value=mock_main_items), \
             patch('resources.lib.Main.add_watchlist', return_value=mock_watchlist), \
             patch('resources.lib.Main.add_last_watched', return_value=[]), \
             patch('resources.lib.Main.add_watch_history', return_value=[]), \
             patch('resources.lib.Main.add_next_up', return_value=[]), \
             patch('resources.lib.Main.add_my_cloud', return_value=[]):

            result = Main._collect_category_menu_items('main', 'menu.mainmenu.config', '')
            # Watchlist prepended at top in legacy mode
            self.assertEqual(result[0][1], 'watchlist/anilist')
            self.assertEqual(result[1][1], 'airing_calendar')
            self.assertEqual(result[2][1], 'trending')

    def test_tools_menu_excludes_menu_order(self):
        """Verify _tools_menu no longer duplicates menu_order (lives in Settings -> Menu Customization)."""
        tools = Main._tools_menu()
        tool_paths = [t[1] for t in tools]
        self.assertNotIn('menu_order', tool_paths)

    def test_route_menu_order_registered(self):
        """Verify route @Route('menu_order') is registered and callable."""
        registered_paths = [r.path for r in router.ROUTES]
        self.assertIn('menu_order', registered_paths)
        route_obj = next(r for r in router.ROUTES if r.path == 'menu_order')
        self.assertTrue(callable(route_obj.func))

    def test_menu_order_dialog_actions_and_buttons(self):
        """Test MenuOrderDialog button handlers (Move Up, Down, Top, Bottom, Toggle, Reset, Save)."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH)
        dlg.onInit()

        # Initial state
        self.assertFalse(dlg.modified)
        first_item = dlg.ordered_ids[0]
        second_item = dlg.ordered_ids[1]

        # 1. Select index 1 and Move Up (Button 3001)
        dlg.list_control.selectItem(1)
        dlg.onClick(3001)
        self.assertTrue(dlg.modified)
        self.assertEqual(dlg.ordered_ids[0], second_item)
        self.assertEqual(dlg.ordered_ids[1], first_item)

        # 2. Select index 0 and Move Down (Button 3002)
        dlg.list_control.selectItem(0)
        dlg.onClick(3002)
        self.assertEqual(dlg.ordered_ids[0], first_item)
        self.assertEqual(dlg.ordered_ids[1], second_item)

        # 3. Select index 5 and Move to Top (Button 3003)
        target_item = dlg.ordered_ids[5]
        dlg.list_control.selectItem(5)
        dlg.onClick(3003)
        self.assertEqual(dlg.ordered_ids[0], target_item)

        # 4. Select index 0 and Move to Bottom (Button 3004)
        bottom_item = dlg.ordered_ids[0]
        dlg.list_control.selectItem(0)
        dlg.onClick(3004)
        self.assertEqual(dlg.ordered_ids[-1], bottom_item)

        # 5. Toggle Visibility (Button 3005)
        dlg.list_control.selectItem(0)
        curr_id = dlg.ordered_ids[0]
        was_enabled = curr_id in dlg.enabled_set
        dlg.onClick(3005)
        self.assertEqual(curr_id in dlg.enabled_set, not was_enabled)
        # Toggle back via list click (Control ID 1000)
        dlg.onClick(1000)
        self.assertEqual(curr_id in dlg.enabled_set, was_enabled)

        # 5b. Toggle All On / Off (Button 3009)
        dlg.onClick(3009)
        # If it was partially enabled, toggling all turns all ON
        self.assertEqual(len(dlg.enabled_set), len(dlg.ordered_ids))
        # Clicking again turns all OFF
        dlg.onClick(3009)
        self.assertEqual(len(dlg.enabled_set), 0)

        # 6. Reset to Defaults (Button 3006)
        with patch('resources.lib.ui.control.yesno_dialog', return_value=True):
            dlg.onClick(3006)
            self.assertEqual(dlg.ordered_ids, menu_order.DEFAULT_ORDER)
            self.assertEqual(dlg.enabled_set, set(menu_order.DEFAULT_ENABLED))

        # 7. Save & Apply (Button 3007)
        with patch('resources.lib.windows.menu_order.save_menu_order') as mock_save, \
             patch('resources.lib.ui.control.notify') as mock_notify:
            dlg.onClick(3007)
            mock_save.assert_called_once_with(dlg.ordered_ids, dlg.enabled_set, dlg.menu_key)
            mock_notify.assert_called_once()
            self.assertTrue(dlg._win_closed)

    def test_toggle_visibility_in_place_no_reset(self):
        """Verify toggle_visibility mutates ListItem in-place and never calls reset()."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH)
        dlg.onInit()

        # Select index 3
        dlg.list_control.selectItem(3)
        target_id = dlg.ordered_ids[3]
        initial_order = list(dlg.ordered_ids)

        with patch.object(dlg.list_control, 'reset') as mock_reset:
            # 1. Toggle visibility on index 3
            dlg.toggle_visibility(3)
            # Must NOT call reset() on the list
            mock_reset.assert_not_called()

            # Item order must remain 100% identical
            self.assertEqual(dlg.ordered_ids, initial_order)

            # Property on ListItem must be updated in-place
            li = dlg.list_control.getListItem(3)
            self.assertIsNotNone(li)
            badge = li.getProperty('status_badge')
            is_en = target_id in dlg.enabled_set
            expected_badge = '[COLOR deepskyblue][B]ON[/B][/COLOR]' if is_en else '[COLOR grey][B]OFF[/B][/COLOR]'
            self.assertEqual(badge, expected_badge)
            self.assertEqual(li.getProperty('is_enabled'), 'true' if is_en else 'false')

    def test_toggle_all_in_place_no_reset(self):
        """Verify toggle_all flips all items and mutates ListItems in-place without calling reset()."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH)
        dlg.onInit()

        initial_order = list(dlg.ordered_ids)

        with patch.object(dlg.list_control, 'reset') as mock_reset:
            # 1. Turn all ON from partial
            dlg.toggle_all()
            mock_reset.assert_not_called()
            self.assertEqual(len(dlg.enabled_set), len(dlg.ordered_ids))
            self.assertEqual(dlg.ordered_ids, initial_order)

            # Check all items have enabled badge
            for i in range(len(dlg.ordered_ids)):
                li = dlg.list_control.getListItem(i)
                self.assertEqual(li.getProperty('status_badge'), '[COLOR deepskyblue][B]ON[/B][/COLOR]')
                self.assertEqual(li.getProperty('is_enabled'), 'true')

            # 2. Turn all OFF from all ON
            dlg.toggle_all()
            mock_reset.assert_not_called()
            self.assertEqual(len(dlg.enabled_set), 0)
            self.assertEqual(dlg.ordered_ids, initial_order)

            # Check all items have disabled badge
            for i in range(len(dlg.ordered_ids)):
                li = dlg.list_control.getListItem(i)
                self.assertEqual(li.getProperty('status_badge'), '[COLOR grey][B]OFF[/B][/COLOR]')
                self.assertEqual(li.getProperty('is_enabled'), 'false')

    def test_clicking_list_item_only_toggles_and_never_moves(self):
        """Verify clicking on a list item (Control ID 1000) only toggles visibility and NEVER moves the item."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH)
        dlg.onInit()

        # Select an item that is NOT at the top (e.g., index 4)
        dlg.list_control.selectItem(4)
        item_at_4 = dlg.ordered_ids[4]
        initial_order = list(dlg.ordered_ids)
        was_enabled = item_at_4 in dlg.enabled_set

        # Click the list item directly (Control 1000)
        dlg.onClick(1000)

        # Order must remain completely unchanged
        self.assertEqual(dlg.ordered_ids, initial_order)
        self.assertEqual(dlg.ordered_ids[4], item_at_4)

        # Visibility must be cleanly flipped
        self.assertEqual(item_at_4 in dlg.enabled_set, not was_enabled)

        # Click again to toggle back
        dlg.onClick(1000)
        self.assertEqual(dlg.ordered_ids, initial_order)
        self.assertEqual(item_at_4 in dlg.enabled_set, was_enabled)

    def test_onaction_back_and_cancel_handling(self):
        """Verify onAction properly routes back actions (9, 10, 92, 110, 216) to cancel_and_close."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH)
        dlg.onInit()

        mock_action = MagicMock()
        with patch.object(dlg, 'cancel_and_close') as mock_cancel:
            for action_code in [9, 10, 92, 110, 216]:
                mock_action.getId.return_value = action_code
                dlg.onAction(mock_action)
            self.assertEqual(mock_cancel.call_count, 5)

        # Action 7 (Enter) is not intercepted by onAction, avoiding duplicate event dispatch
        with patch.object(dlg, 'onClick') as mock_click, \
             patch.object(dlg, 'toggle_visibility') as mock_toggle:
            mock_action.getId.return_value = 7
            dlg.onAction(mock_action)
            mock_click.assert_not_called()
            mock_toggle.assert_not_called()

    def test_open_menu_order_dialog_lifecycle(self):
        """Test open_menu_order_dialog instantiates MenuOrderDialog and executes doModal."""
        with patch.object(menu_order.MenuOrderDialog, 'doModal') as mock_modal:
            menu_order.open_menu_order_dialog('menu.mainmenu')
            mock_modal.assert_called_once()

    def test_menu_config_registry_all_categories(self):
        """Verify get_menu_config returns valid metadata across all 24 menu configurations."""
        # 1. Main Menus
        cfg_main = menu_order.get_menu_config('menu.mainmenu')
        self.assertEqual(len(cfg_main['items']), 29)
        self.assertEqual(cfg_main['order_key'], 'menu.mainmenu.order')
        self.assertEqual(cfg_main['config_key'], 'menu.mainmenu.config')

        cfg_sub = menu_order.get_menu_config('menu.submenu')
        self.assertEqual(len(cfg_sub['items']), 20)
        self.assertEqual(cfg_sub['order_key'], 'menu.submenu.order')
        self.assertEqual(cfg_sub['config_key'], 'menu.submenu.config')

        cfg_genres = menu_order.get_menu_config('menu.genres')
        self.assertEqual(len(cfg_genres['items']), 20)
        self.assertEqual(cfg_genres['order_key'], 'menu.genres.order')
        self.assertEqual(cfg_genres['config_key'], 'menu.genres.config')
        self.assertIn('genres//', cfg_genres['valid_ids'])

        # 2. Movie Category
        cfg_movie_main = menu_order.get_menu_config('movie.mainmenu')
        self.assertEqual(len(cfg_movie_main['items']), 14)
        self.assertIn('browse_year_season_movie', cfg_movie_main['valid_ids'])
        self.assertEqual(cfg_movie_main['order_key'], 'movie.mainmenu.order')
        self.assertEqual(cfg_movie_main['config_key'], 'movie.mainmenu.config')

        cfg_movie_sub = menu_order.get_menu_config('movie.submenu')
        self.assertEqual(len(cfg_movie_sub['items']), 20)
        self.assertEqual(cfg_movie_sub['order_key'], 'movie.submenu.order')

        # 3. TV Show, Specials, Music
        cfg_tv_sub = menu_order.get_menu_config('tv_show.submenu')
        self.assertEqual(len(cfg_tv_sub['items']), 20)
        self.assertTrue(all(x.endswith('_tv_show') for x in cfg_tv_sub['valid_ids']))

        cfg_spec_genres = menu_order.get_menu_config('special.genres')
        self.assertEqual(len(cfg_spec_genres['items']), 20)
        self.assertIn('genres_special//', cfg_spec_genres['valid_ids'])

        cfg_music_main = menu_order.get_menu_config('music.mainmenu')
        self.assertEqual(len(cfg_music_main['items']), 14)
        self.assertIn('browse_year_season_music', cfg_music_main['valid_ids'])
        self.assertTrue(all(x.endswith('_music') for x in cfg_music_main['valid_ids']))

    def test_load_and_save_menu_order_multicategory(self):
        """Test load_menu_order and save_menu_order for non-main categories (e.g. movie.mainmenu, tv_show.submenu)."""
        # Save custom movie mainmenu
        custom_movie_order = ['trending_movie', 'popular_movie', 'last_watched_movie']
        enabled_movie = {'trending_movie', 'popular_movie'}

        with patch('resources.lib.ui.control.setSetting') as mock_set_setting, \
             patch('resources.lib.ui.control.setStringList') as mock_set_string_list, \
             patch('resources.lib.ui.control.setGlobalProp') as mock_set_prop, \
             patch('resources.lib.ui.control.clearSettingsCache'), \
             patch('resources.lib.ui.control.refresh'):

            menu_order.save_menu_order(custom_movie_order, enabled_movie, menu_key='movie.mainmenu')
            mock_set_setting.assert_called_once_with('movie.mainmenu.order', 'trending_movie,popular_movie,last_watched_movie')
            mock_set_string_list.assert_called_once_with('movie.mainmenu.config', ['trending_movie', 'popular_movie'])
            mock_set_prop.assert_called_once_with('kanso.menu.needs_refresh', 'true')

        # Load back custom movie mainmenu
        with patch('resources.lib.ui.control.getSetting', return_value='trending_movie,popular_movie,last_watched_movie'), \
             patch('resources.lib.ui.control.getStringList', return_value=['trending_movie', 'popular_movie']):
            ordered_ids, enabled_set = menu_order.load_menu_order('movie.mainmenu')
            self.assertEqual(ordered_ids[:3], ['trending_movie', 'popular_movie', 'last_watched_movie'])
            self.assertEqual(len(ordered_ids), 14)
            self.assertEqual(enabled_set, {'trending_movie', 'popular_movie'})

    def test_collect_category_menu_items_respects_custom_order_movie(self):
        """Test that sub-category main menus (movies) respect user-configured movie.mainmenu.order."""
        custom_order = 'trending_movie,popular_movie,last_watched_movie'
        enabled_config = ['trending_movie', 'last_watched_movie']

        mock_movie_items = [
            ('Popular', 'popular_movie', 'pop.png', {}),
            ('Trending', 'trending_movie', 'trend.png', {}),
        ]

        with patch('resources.lib.ui.control.getSetting', return_value=custom_order), \
             patch('resources.lib.ui.control.getStringList', return_value=enabled_config), \
             patch('resources.lib.Main.get_menu_items', return_value=mock_movie_items), \
             patch('resources.lib.Main.add_last_watched', return_value=[('Last Watched', 'last_watched_movie', 'lw.png', {})]):

            result = Main._collect_category_menu_items('movies', 'movie.mainmenu.config', '_movie')

            # Expected order based on custom_order: trending_movie, last_watched_movie
            result_keys = [itm[1] for itm in result]
            self.assertEqual(result_keys, ['trending_movie', 'last_watched_movie'])

    def test_draw_filtered_submenu_respects_custom_order(self):
        """Test that _draw_filtered_submenu respects configured order in <category>.submenu.order."""
        mock_sub_items = [
            ('Popular Last Year', 'popular_last_year', 'pop.png', {}),
            ('Trending Last Year', 'trending_last_year', 'trend.png', {}),
            ('All Time Trending', 'all_time_trending', 'trend.png', {}),
        ]
        custom_sub_order = 'all_time_trending,popular_last_year,trending_last_year'
        enabled_sub_config = ['all_time_trending', 'popular_last_year']

        with patch('resources.lib.Main.get_menu_items', return_value=mock_sub_items), \
             patch('resources.lib.ui.control.getStringList', return_value=enabled_sub_config), \
             patch('resources.lib.ui.control.getSetting', return_value=custom_sub_order), \
             patch('resources.lib.ui.control.getBool', return_value=False), \
             patch('resources.lib.ui.control.draw_items') as mock_draw:

            Main._draw_filtered_submenu('trending', 'menu.submenu.config')
            mock_draw.assert_called_once()
            drawn_items = mock_draw.call_args[0][0]
            drawn_urls = [itm['url'] for itm in drawn_items]
            self.assertEqual(drawn_urls, ['all_time_trending', 'popular_last_year'])

    def test_menu_order_dialog_with_category(self):
        """Test MenuOrderDialog initialization with a specific category (e.g. movie.genres)."""
        dlg = menu_order.MenuOrderDialog("menu_order.xml", control.ADDON_PATH, menu_key="movie.genres")
        dlg.onInit()

        # Dialog header properties (handles mock 'String_30406' or localized 'Genres')
        menu_title = dlg.getProperty('menu_title')
        self.assertTrue("Genres" in menu_title or "30406" in menu_title)
        self.assertEqual(len(dlg.ordered_ids), 20)

        # Mutate visibility on first item
        first_id = dlg.ordered_ids[0]
        was_en = first_id in dlg.enabled_set
        dlg.onClick(1000)
        self.assertEqual(first_id in dlg.enabled_set, not was_en)

    def test_menu_order_icons_and_xml_layout_integrity(self):
        """Verify all menu_order icons exist on disk, zero unsupported Unicode glyphs exist, and XML labels do not overlap/clip."""
        import xml.etree.ElementTree as ET
        import re

        # 1. Verify every icon referenced in menu_order exists on disk
        project_root = os.path.dirname(_REPO_ROOT) if os.path.basename(_REPO_ROOT) == 'tests' else _REPO_ROOT
        all_tuples = (
            list(menu_order.DEFAULT_MENU_ITEMS)
            + list(menu_order._SUBCAT_MAINMENU_ITEMS)
            + list(menu_order._SUBMENU_ITEMS)
            + list(menu_order._GENRE_ITEMS)
        )
        from resources.lib.ui import utils as _utils
        icons_dir = os.path.join(os.path.dirname(project_root), 'context.kanso', 'resources', 'images', 'icons', 'white')
        genres_dir = os.path.join(os.path.dirname(project_root), 'context.kanso', 'resources', 'images', 'genres')
        for item_id, _lid, _def_en, icon_name in all_tuples:
            alias_name = _utils._ICON_ALIASES.get(icon_name)
            icon_exists = (
                os.path.exists(os.path.join(icons_dir, icon_name))
                or (bool(alias_name) and os.path.exists(os.path.join(icons_dir, alias_name)))
                or os.path.exists(os.path.join(genres_dir, icon_name))
            )
            self.assertTrue(icon_exists, f"Missing artwork icon '{icon_name}' for menu item '{item_id}'")

        # 2. Verify zero unsupported Unicode glyphs (e.g. ✓, ✔, ✗, emoji) in menu_order.py and menu_order.xml
        forbidden_glyphs = set('✓✔✗✘⬆⬇👁🔄💾✖')
        py_path = os.path.join(project_root, 'resources', 'lib', 'windows', 'menu_order.py')
        xml_path = os.path.join(project_root, 'resources', 'skins', 'Default', '1080i', 'menu_order.xml')
        for path in (py_path, xml_path):
            with open(path, encoding='utf-8') as f:
                content = f.read()
            found = [ch for ch in forbidden_glyphs if ch in content]
            self.assertEqual(found, [], f"Forbidden unsupported Unicode glyph(s) {found} in {os.path.basename(path)}")

        # 3. Verify XML layout geometry: no horizontal+vertical bounding box overlaps among labels in itemlayout/focusedlayout
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for layout_tag in ('itemlayout', 'focusedlayout'):
            for layout in root.iter(layout_tag):
                labels = []
                for ctrl in layout.findall('control'):
                    if ctrl.get('type') == 'label':
                        left = int(ctrl.findtext('left', '0'))
                        top = int(ctrl.findtext('top', '0'))
                        width = int(ctrl.findtext('width', '0'))
                        height = int(ctrl.findtext('height', '0'))
                        labels.append((left, top, left + width, top + height, ctrl.findtext('label', '')))
                for i in range(len(labels)):
                    for j in range(i + 1, len(labels)):
                        l1, t1, r1, b1, lbl1 = labels[i]
                        l2, t2, r2, b2, lbl2 = labels[j]
                        horiz_overlap = max(l1, l2) < min(r1, r2)
                        vert_overlap = max(t1, t2) < min(b1, b2)
                        self.assertFalse(
                            horiz_overlap and vert_overlap,
                            f"Overlapping label controls in {layout_tag}: {lbl1} ({l1},{t1}-{r1},{b1}) vs {lbl2} ({l2},{t2}-{r2},{b2})",
                        )

        # 4. Verify right-panel action button labels are concise (<= 26 visible characters) so they never clip with '...'
        for btn in root.iter('control'):
            if btn.get('type') == 'button':
                raw_label = btn.findtext('label', '')
                clean_label = re.sub(r'\[/?[^\]]+\]', '', raw_label).strip()
                self.assertLessEqual(
                    len(clean_label), 26,
                    f"Button {btn.get('id')} label '{clean_label}' exceeds 26 chars and risks horizontal clipping",
                )

    def test_individual_watchlists_can_be_moved_and_hidden_independently(self):
        """Individual watchlist entries respect custom Home order & visibility while filtering by flavor."""
        from resources.lib import WatchlistIntegration

        fake_al = MagicMock(flavor_name='anilist', username='Alice', title='AniList', image='anilist.png')
        fake_mal = MagicMock(flavor_name='mal', username='Bob', title='MyAnimeList', image='myanimelist.png')

        # Unauthenticated flavors (kitsu, simkl) produce no Home items even when enabled in menu config
        custom_order = 'watchlist_mal,search,watchlist_simkl,tools,watchlist_anilist'
        enabled_config = ['watchlist_mal', 'search', 'watchlist_simkl', 'tools']  # anilist hidden

        mock_main_items = [
            ('Search', 'search', 'search.png', {}),
            ('Tools', 'tools', 'tools.png', {}),
        ]

        with patch('resources.lib.ui.control.getSetting', return_value=custom_order), \
             patch('resources.lib.ui.control.getStringList', return_value=enabled_config), \
             patch('resources.lib.Main.get_menu_items', return_value=mock_main_items), \
             patch('resources.lib.WatchlistIntegration.WatchlistFlavor.get_enabled_watchlists', return_value=[fake_al, fake_mal]), \
             patch('resources.lib.Main.add_watchlist', side_effect=WatchlistIntegration.add_watchlist):
            result = Main._collect_category_menu_items('main', 'menu.mainmenu.config', '')

        result_keys = [itm[1] for itm in result]
        self.assertEqual(result_keys, ['watchlist/mal', 'search', 'tools'])

    def test_database_sync_migrates_legacy_watchlist_menu_idempotently(self):
        """SyncDatabase._migrate_legacy_watchlist_menu expands legacy 'watchlist' once in-place."""
        from resources.lib.ui.database_sync import SyncDatabase

        store = {
            'menu.mainmenu.order': 'search,watchlist,tools',
            'menu.mainmenu.config': 'search,watchlist,tools',
        }
        with patch('resources.lib.ui.control.getSetting', side_effect=lambda k, default='': store.get(k, default)), \
             patch('resources.lib.ui.control.setSetting', side_effect=lambda k, v: store.__setitem__(k, v)), \
             patch('resources.lib.ui.control.getStringList', side_effect=lambda k: [x for x in store.get(k, '').split(',') if x]), \
             patch('resources.lib.ui.control.setStringList', side_effect=lambda k, lst: store.__setitem__(k, ','.join(lst))):
            SyncDatabase._migrate_legacy_watchlist_menu()
            expected = 'search,watchlist_anilist,watchlist_kitsu,watchlist_mal,watchlist_simkl,tools'
            self.assertEqual(store['menu.mainmenu.order'], expected)
            self.assertEqual(store['menu.mainmenu.config'], expected)
            # Idempotent second run
            SyncDatabase._migrate_legacy_watchlist_menu()
            self.assertEqual(store['menu.mainmenu.order'], expected)
            self.assertEqual(store['menu.mainmenu.config'], expected)


if __name__ == '__main__':
    unittest.main()
