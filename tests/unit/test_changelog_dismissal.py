"""
test_changelog_dismissal.py - Unit Tests for Changelog Launch Guard & Dismissal Actions
======================================================================================
Verifies that:
1. TextViewerXML dismisses on Android remote Back button (action 9) and other navigation actions.
2. The changelog route and parameter-less sub-routes do not trigger re-launch loops.
"""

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

import runpy
import unittest
from unittest.mock import MagicMock, patch

from resources.lib.ui import control
from resources.lib.windows.textviewer import TextViewerXML

_PLUGIN_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..', '..'))
_DEFAULT_PY = os.path.join(_PLUGIN_ROOT, 'default.py')


class TestChangelogDismissal(unittest.TestCase):

    def test_textviewer_dismisses_on_back_action_9(self):
        viewer = TextViewerXML.__new__(TextViewerXML)
        viewer.actioned = None
        viewer.close = MagicMock()

        # Action 9 is Kodi standard ACTION_BACK (Android TV Back button)
        action_back = MagicMock()
        action_back.getId.return_value = 9
        viewer.onAction(action_back)

        self.assertTrue(viewer.actioned)
        viewer.close.assert_called_once()

    def test_textviewer_dismisses_on_nav_back_92(self):
        viewer = TextViewerXML.__new__(TextViewerXML)
        viewer.actioned = None
        viewer.close = MagicMock()

        action_nav_back = MagicMock()
        action_nav_back.getId.return_value = 92
        viewer.onAction(action_nav_back)

        self.assertTrue(viewer.actioned)
        viewer.close.assert_called_once()

    def test_textviewer_dismisses_on_click(self):
        viewer = TextViewerXML.__new__(TextViewerXML)
        viewer.actioned = None
        viewer.close = MagicMock()

        viewer.onClick(2062)
        self.assertTrue(viewer.actioned)
        viewer.close.assert_called_once()

    def test_textviewer_dismisses_on_select_action_7(self):
        viewer = TextViewerXML.__new__(TextViewerXML)
        viewer.actioned = None
        viewer.close = MagicMock()

        action_select = MagicMock()
        action_select.getId.return_value = 7
        viewer.onAction(action_select)
        self.assertIsNone(viewer.actioned)

        viewer.onClick(2062)
        self.assertTrue(viewer.actioned)
        viewer.close.assert_called_once()


class TestDefaultPyChangelogDeferral(unittest.TestCase):
    """v6.10.2 regression: default.py defers changelog.version writes until popup is eligible (or showchangelog != 0)."""

    def _run_root_default(
        self,
        *,
        route_path='',
        query_str='',
        showchangelog=0,
        addon_visible=True,
        interactive_nav=None,
        modal_active=False,
        skinsettings_active=False,
        is_playing=False,
        initial_saved_ver='6.10.0',
    ):
        store = {
            'changelog.version': initial_saved_ver,
            'version': initial_saved_ver,
            'kanso.version': initial_saved_ver,
        }
        writes = []

        def _get_setting(k, *a, **kw):
            return store.get(k, '')

        def _set_setting(k, v, *a, **kw):
            store[k] = str(v)
            writes.append((k, str(v)))

        def _get_cond(cond):
            if cond == 'Window.IsActive(skinsettings)':
                return skinsettings_active
            return False

        def _restore_plugin_argv():
            sys.argv[0] = f'plugin://{control.ADDON_ID}/{route_path}'

        is_inter = (addon_visible and not modal_active) if interactive_nav is None else interactive_nav
        orig_argv = list(sys.argv)
        try:
            sys.argv = [f'plugin://{control.ADDON_ID}/{route_path}', '1', query_str]
            with patch.object(control, 'init_session', side_effect=_restore_plugin_argv), \
                 patch.object(control, 'cleanup'), \
                 patch.object(control, 'is_addon_visible', return_value=addon_visible), \
                 patch.object(control, 'is_interactive_video_nav', return_value=is_inter), \
                 patch.object(control, 'has_active_modal_dialog', return_value=modal_active), \
                 patch.object(control, 'getSetting', side_effect=_get_setting), \
                 patch.object(control, 'setSetting', side_effect=_set_setting), \
                 patch.object(control, 'getInt', side_effect=lambda k, *a, **kw: showchangelog if k == 'showchangelog' else 0), \
                 patch.object(control, 'getBool', return_value=False), \
                 patch.object(control.xbmc, 'getCondVisibility', side_effect=_get_cond), \
                 patch.object(control.xbmc.Player, 'isPlaying', return_value=is_playing), \
                 patch.object(control.xbmc, 'executebuiltin') as mock_exec, \
                 patch('resources.lib.ui.router.router_process'):
                runpy.run_path(_DEFAULT_PY, run_name='__main__')
            return store, writes, [str(c) for c in mock_exec.call_args_list]
        finally:
            sys.argv = orig_argv

    def test_background_widget_defers_changelog_version_without_consuming(self):
        store, writes, exec_calls = self._run_root_default(addon_visible=False)
        self.assertEqual(store['changelog.version'], '6.10.0')
        self.assertEqual(store['version'], '6.10.0')
        self.assertFalse(any(k == 'changelog.version' for k, _ in writes))
        self.assertFalse(any('change_log' in c for c in exec_calls))

    def test_active_modal_skinsettings_or_playback_defers_changelog_version(self):
        for scenario, kw in (
            ('modal', {'modal_active': True}),
            ('skinsettings', {'skinsettings_active': True}),
            ('playing', {'is_playing': True}),
        ):
            with self.subTest(scenario=scenario):
                store, writes, exec_calls = self._run_root_default(**kw)
                self.assertEqual(store['changelog.version'], '6.10.0')
                self.assertEqual(store['version'], '6.10.0')
                self.assertFalse(any(k == 'changelog.version' for k, _ in writes))
                self.assertFalse(any('change_log' in c for c in exec_calls))

    def test_interactive_root_visit_after_deferral_launches_and_marks_seen(self):
        # 1) Background Home widget refresh leaves changelog.version unconsumed
        store_bg, _, exec_bg = self._run_root_default(addon_visible=False, initial_saved_ver='6.10.0')
        self.assertEqual(store_bg['changelog.version'], '6.10.0')
        self.assertFalse(any('change_log' in c for c in exec_bg))

        # 2) Subsequent interactive root visit triggers ChangeLog popup and stamps current version
        store_fg, _, exec_fg = self._run_root_default(
            addon_visible=True,
            initial_saved_ver=store_bg['changelog.version'],
        )
        self.assertEqual(store_fg['changelog.version'], control.ADDON_VERSION)
        self.assertEqual(store_fg['version'], control.ADDON_VERSION)
        self.assertEqual(store_fg['kanso.version'], control.ADDON_VERSION)
        self.assertTrue(any('change_log' in c for c in exec_fg))

    def test_showchangelog_disabled_marks_seen_immediately_without_launching(self):
        store, _, exec_calls = self._run_root_default(showchangelog=1, addon_visible=False)
        self.assertEqual(store['changelog.version'], control.ADDON_VERSION)
        self.assertEqual(store['version'], control.ADDON_VERSION)
        self.assertEqual(store['kanso.version'], control.ADDON_VERSION)
        self.assertFalse(any('change_log' in c for c in exec_calls))

    def test_root_launch_with_kodi_content_type_video_or_reload_query_triggers_changelog(self):
        """v6.10.3 regression: Kodi passes ?content_type=video on interactive video plugin launches
        and skins pass ?reload=...; both must still be recognized as root launches."""
        for qs in ('?content_type=video', '?reload=1700000000', '?content_type=video&reload=42'):
            with self.subTest(query=qs):
                store, _, exec_calls = self._run_root_default(query_str=qs, addon_visible=True)
                self.assertEqual(store['changelog.version'], control.ADDON_VERSION)
                self.assertTrue(any('change_log' in c for c in exec_calls))

    def test_top_level_menu_shortcut_triggers_changelog_only_when_interactive_video_nav(self):
        """Interactive MyVideoNav entry into tv_shows triggers ChangeLog; background widget tv_shows defers."""
        store_bg, _, exec_bg = self._run_root_default(
            route_path='tv_shows', addon_visible=False, interactive_nav=False
        )
        self.assertEqual(store_bg['changelog.version'], '6.10.0')
        self.assertFalse(any('change_log' in c for c in exec_bg))

        store_fg, _, exec_fg = self._run_root_default(
            route_path='tv_shows', addon_visible=True, interactive_nav=True
        )
        self.assertEqual(store_fg['changelog.version'], control.ADDON_VERSION)
        self.assertTrue(any('change_log' in c for c in exec_fg))


if __name__ == '__main__':
    unittest.main()