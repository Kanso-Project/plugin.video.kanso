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

import ast
import glob
import unittest
from unittest.mock import MagicMock, patch

import xbmcgui
from kodi_profile import KodiProfile
from resources.lib.ui import control
from resources.lib.windows.base_window import BaseWindow, BaseWindowXML, BACK_ACTION_IDS, open_modal, run_modal
from resources.lib.windows.anichart import Anichart
from resources.lib.windows.anichart_window import AnichartWindow
from resources.lib.windows.source_select import SourceSelect
from resources.lib.windows.download_manager import DownloadManager
from resources.lib.windows.playing_next import PlayingNext
from resources.lib.windows.skip_intro import SkipIntro
from resources.lib.windows.clear_cache import ClearCacheDialog
from resources.lib.windows.diagnostics_hub import DiagnosticsHubDialog
from resources.lib.windows.settings_backup import SettingsBackupDialog
from resources.lib.windows.stats_window import StatsWindow
from resources.lib.windows.progress_dialog import Progress_dialog
from resources.lib.windows.menu_order import MenuOrderDialog
from resources.lib.windows.series_profile import SeriesProfileDialog
from resources.lib.windows.textviewer import TextViewerXML
from resources.lib.windows.still_watching import StillWatchingXML
from resources.lib.windows.wlf_auth import WatchlistFlavorAuth

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WINDOWS_DIR = os.path.join(REPO_ROOT, 'resources', 'lib', 'windows')
FORBIDDEN_ONACTION_CONSTS = frozenset({7, 100})
FORBIDDEN_ONACTION_SYMBOLS = frozenset({
    'ACTION_SELECT_ITEM',
    'ACTION_MOUSE_LEFT_CLICK',
    'ACTION_MOUSE_DOUBLE_CLICK',
})


def _find_windowxml_double_dispatch_violations(tree, filename='<ast>'):
    """
    AGENTS.md §8: Any WindowXML class defining both onAction and onClick must NEVER
    intercept Action IDs 7/100 or ACTION_SELECT_ITEM / ACTION_MOUSE_LEFT_CLICK /
    ACTION_MOUSE_DOUBLE_CLICK inside onAction().
    """
    violations = []
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        methods = {m.name: m for m in cls.body if isinstance(m, ast.FunctionDef)}
        if 'onAction' not in methods or 'onClick' not in methods:
            continue
        on_action = methods['onAction']
        for sub in ast.walk(on_action):
            if isinstance(sub, ast.Constant) and type(sub.value) is int and sub.value in FORBIDDEN_ONACTION_CONSTS:
                violations.append((filename, sub.lineno, cls.name, f"numeric Action ID {sub.value}"))
            elif isinstance(sub, ast.Attribute) and sub.attr in FORBIDDEN_ONACTION_SYMBOLS:
                violations.append((filename, sub.lineno, cls.name, sub.attr))
            elif isinstance(sub, ast.Name) and sub.id in FORBIDDEN_ONACTION_SYMBOLS:
                violations.append((filename, sub.lineno, cls.name, sub.id))
    return violations


def _find_windowxml_sleep_or_unchecked_abort(tree, filename='<ast>'):
    """AGENTS.md §8 & §9: WindowXML modules must have zero blocking sleep calls and zero unchecked waitForAbort()."""
    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute) and func.attr in ('waitForAbort', 'wait_for_abort'):
                violations.append((filename, node.lineno, 'unchecked waitForAbort'))
            elif isinstance(func, ast.Name) and func.id in ('waitForAbort', 'wait_for_abort'):
                violations.append((filename, node.lineno, 'unchecked waitForAbort'))
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == 'sleep':
                if isinstance(func.value, ast.Name) and func.value.id in ('control', 'xbmc', 'time'):
                    violations.append((filename, node.lineno, f"{func.value.id}.sleep"))
    return violations


class MockRemovableControlList:
    """Mock ControlList that supports removeItem(idx) to test in-place list mutation."""

    def __init__(self):
        self._items = []
        self._selected = 0
        self.reset_called = False

    def addItem(self, item):
        self._items.append(item)

    def removeItem(self, idx):
        if 0 <= idx < len(self._items):
            self._items.pop(idx)

    def reset(self):
        self.reset_called = True
        self._items.clear()
        self._selected = 0

    def size(self):
        return len(self._items)

    def getListItem(self, idx):
        return self._items[idx] if 0 <= idx < len(self._items) else None

    def getSelectedPosition(self):
        return self._selected if self._items else -1

    def selectItem(self, idx):
        self._selected = idx


class TestWindowXMLEventDispatch(unittest.TestCase):

    def test_source_select_single_event_dispatch_on_click(self):
        """Verify SourceSelect resolves item on onClick(1000) and ignores onAction(7)."""
        ss = SourceSelect.__new__(SourceSelect)
        ss.displayed_sources = [
            {'release_title': 'Episode 1 [1080p]', 'quality': 3, 'type': 'torrent', 'provider': 'Nyaa'}
        ]
        ss.position = 0
        ss.display_list = MagicMock()
        ss.display_list.getSelectedPosition.return_value = 0
        ss.resolve_item = MagicMock()
        ss.close = MagicMock()

        # Action 7 (Enter/Select) should NOT trigger resolve_item directly in onAction
        action_select = MagicMock()
        action_select.getId.return_value = 7
        ss.onAction(action_select)
        ss.resolve_item.assert_not_called()

        # Action 100 should also NOT trigger resolve_item in onAction
        action_100 = MagicMock()
        action_100.getId.return_value = 100
        ss.onAction(action_100)
        ss.resolve_item.assert_not_called()

        # Single event dispatch: onClick(1000) handles the selection cleanly
        ss.onClick(1000)
        ss.resolve_item.assert_called_once()

    def test_source_select_back_action_closes_safely(self):
        """Verify SourceSelect closes and clears playlist on back/cancel actions."""
        ss = SourceSelect.__new__(SourceSelect)
        ss.stream_link = "active_link"
        ss.close = MagicMock()

        action_back = MagicMock()
        action_back.getId.return_value = 92  # ACTION_NAV_BACK
        ss.onAction(action_back)

        self.assertFalse(ss.stream_link)
        ss.close.assert_called_once()

    def test_download_manager_in_place_mutation_with_remove_item(self):
        """Verify DownloadManager trims list via removeItem without calling reset()."""
        dm = DownloadManager.__new__(DownloadManager)
        dm.display_list = MockRemovableControlList()

        # Populate initial 3 items
        initial_downloads = [
            {'filename': 'Ep1.mkv', 'speed': '1 MB/s', 'progress': 50, 'eta': '00:05:00', 'filesize': '500 MB', 'downloaded': '250 MB', 'status': 'Downloading', 'hash': 'h1'},
            {'filename': 'Ep2.mkv', 'speed': '2 MB/s', 'progress': 30, 'eta': '00:10:00', 'filesize': '500 MB', 'downloaded': '150 MB', 'status': 'Downloading', 'hash': 'h2'},
            {'filename': 'Ep3.mkv', 'speed': '3 MB/s', 'progress': 10, 'eta': '00:15:00', 'filesize': '500 MB', 'downloaded': '50 MB', 'status': 'Downloading', 'hash': 'h3'},
        ]
        dm.downloads = initial_downloads
        dm.populate_menu_items()

        self.assertEqual(dm.display_list.size(), 3)
        self.assertFalse(dm.display_list.reset_called)

        # Shrink to 2 items (Ep3 finished/removed) and update Ep1 progress in-place
        dm.downloads = [
            {'filename': 'Ep1.mkv', 'speed': '1.5 MB/s', 'progress': 80, 'eta': '00:02:00', 'filesize': '500 MB', 'downloaded': '400 MB', 'status': 'Downloading', 'hash': 'h1'},
            {'filename': 'Ep2_renamed.mkv', 'speed': '2.5 MB/s', 'progress': 60, 'eta': '00:05:00', 'filesize': '500 MB', 'downloaded': '300 MB', 'status': 'Downloading', 'hash': 'h2'},
        ]
        dm.populate_menu_items()

        # Must have trimmed to 2 items WITHOUT calling destructive reset()
        self.assertEqual(dm.display_list.size(), 2)
        self.assertFalse(dm.display_list.reset_called)

        # Item 0 must have updated properties
        li0 = dm.display_list.getListItem(0)
        self.assertEqual(li0.getProperty('item.info.progress'), '80')
        self.assertEqual(li0.getProperty('item.info.speed'), '1.5 MB/s')

        # Item 1 must have updated label and properties in-place
        li1 = dm.display_list.getListItem(1)
        self.assertEqual(li1.getLabel(), 'Ep2_renamed.mkv')
        self.assertEqual(li1.getProperty('item.info.progress'), '60')

    def test_download_manager_action7_single_dispatch(self):
        """Verify DownloadManager ignores action 7 in onAction, preserving single event dispatch."""
        dm = DownloadManager.__new__(DownloadManager)
        dm.abort = False
        dm.close = MagicMock()

        action = MagicMock()
        action.getId.return_value = 7
        dm.onAction(action)

        self.assertFalse(dm.abort)
        dm.close.assert_not_called()

    def test_playing_next_action7_single_dispatch(self):
        """Verify PlayingNext ignores action 7/100 in onAction and delegates to onClick."""
        pn = PlayingNext.__new__(PlayingNext)
        pn.actioned = False
        pn.close = MagicMock()

        action = MagicMock()
        action.getId.return_value = 7
        pn.onAction(action)
        self.assertFalse(pn.actioned)
        pn.close.assert_not_called()

        action100 = MagicMock()
        action100.getId.return_value = 100
        pn.onAction(action100)
        self.assertFalse(pn.actioned)
        pn.close.assert_not_called()

    def test_skip_intro_action7_single_dispatch(self):
        """Verify SkipIntro ignores action 7/100 in onAction and delegates to onClick."""
        si = SkipIntro.__new__(SkipIntro)
        si.actioned = None
        si.close = MagicMock()

        action = MagicMock()
        action.getId.return_value = 7
        si.onAction(action)
        self.assertIsNone(si.actioned)
        si.close.assert_not_called()

    def test_wlf_auth_action7_single_dispatch(self):
        """Verify WatchlistFlavorAuth ignores action 7 in onAction."""
        wlf = WatchlistFlavorAuth.__new__(WatchlistFlavorAuth)
        wlf.authorized = False
        wlf.close = MagicMock()

        action = MagicMock()
        action.getId.return_value = 7
        wlf.onAction(action)
        self.assertFalse(wlf.authorized)
        wlf.close.assert_not_called()

    def test_still_watching_action7_single_dispatch(self):
        """Verify StillWatchingXML ignores action 7 in onAction and respects closing_actions."""
        sw = StillWatchingXML.__new__(StillWatchingXML)
        sw.closing_actions = (92, 10, 110, 9)
        sw.keep_watching = True
        sw.close = MagicMock()

        action = MagicMock()
        action.getId.return_value = 7
        sw.onAction(action)
        self.assertTrue(sw.keep_watching)
        sw.close.assert_not_called()

    def test_anichart_single_dispatch_and_double_click_idempotency(self):
        """Verify Anichart ignores 7/100 in onAction and guards handle_action with _activated."""
        ac = Anichart.__new__(Anichart)
        ac.anime_items = [{'mal_id': 21, 'release_title': 'One Piece'}]
        ac.position = 0
        ac.anime_path = ''
        ac.display_list = MagicMock()
        ac.display_list.getSelectedPosition.return_value = 0
        ac.getFocusId = MagicMock(return_value=1000)
        ac.close = MagicMock()

        for act_id in (7, 100):
            act = MagicMock()
            act.getId.return_value = act_id
            ac.onAction(act)
        self.assertFalse(getattr(ac, '_activated', False))
        ac.close.assert_not_called()

        with patch('resources.lib.OtakuBrowser.OtakuBrowser') as mock_browser, \
             patch('resources.lib.windows.anichart.Main.ANIMES_PAGE') as mock_animes_page:
            mock_browser.return_value.get_anime_data = MagicMock()
            ac.onClick(1000)
            ac.onDoubleClick(1000)
            self.assertEqual(mock_animes_page.call_count, 1)

    def test_clear_cache_and_textviewer_single_dispatch(self):
        """Verify ClearCacheDialog and TextViewerXML ignore 7/100 in onAction."""
        cc = ClearCacheDialog.__new__(ClearCacheDialog)
        cc.selected = None
        cc.list_control = None
        cc._items_meta = [{'title': 'T', 'description': 'D', 'label': 'L', 'subtitle': 'S', 'action': 'a'}]
        cc.close = MagicMock()

        tv = TextViewerXML.__new__(TextViewerXML)
        tv.actioned = None
        tv.close = MagicMock()

        for act_id in (7, 100):
            act = MagicMock()
            act.getId.return_value = act_id
            cc.onAction(act)
            tv.onAction(act)

        self.assertIsNone(cc.selected)
        cc.close.assert_not_called()
        self.assertIsNone(tv.actioned)
        tv.close.assert_not_called()

    def test_all_windowxml_modules_pass_static_single_dispatch_ast_gate(self):
        """Static AST gate across resources/lib/windows/*.py forbidding Action 7/100 or symbolic select/click in onAction."""
        py_files = sorted(glob.glob(f"{WINDOWS_DIR}/*.py"))
        self.assertGreaterEqual(len(py_files), 15, "Should scan all WindowXML controller modules")

        dispatch_violations = []
        abort_sleep_violations = []
        for path in py_files:
            with open(path, 'rb') as fp:
                tree = ast.parse(fp.read(), filename=path)
            dispatch_violations.extend(_find_windowxml_double_dispatch_violations(tree, path))
            abort_sleep_violations.extend(_find_windowxml_sleep_or_unchecked_abort(tree, path))

        self.assertEqual(
            dispatch_violations,
            [],
            f"WindowXML classes with onClick must not handle select/click in onAction: {dispatch_violations}",
        )
        self.assertEqual(
            abort_sleep_violations,
            [],
            f"WindowXML modules must not use blocking sleep() or unchecked waitForAbort(): {abort_sleep_violations}",
        )

    def test_windowxml_static_ast_detector_catches_synthetic_violations(self):
        """Self-test proving the WindowXML AST gate catches numeric (7/100) and symbolic select/click actions."""
        bad_tree = ast.parse(
            "class BadDialog(WindowXMLDialog):\n"
            "    def onClick(self, cid):\n"
            "        self.activate()\n"
            "    def onAction(self, action):\n"
            "        aid = action.getId()\n"
            "        if aid in (7, 100) or aid == xbmcgui.ACTION_SELECT_ITEM or aid == ACTION_MOUSE_LEFT_CLICK:\n"
            "            self.activate()\n"
            "        control.sleep(1000)\n"
            "        control.monitor.waitForAbort(1)\n"
        )
        dispatch_hits = _find_windowxml_double_dispatch_violations(bad_tree)
        self.assertEqual(len(dispatch_hits), 4)
        sleep_hits = _find_windowxml_sleep_or_unchecked_abort(bad_tree)
        self.assertEqual(len(sleep_hits), 2)

    # ── Wave 1: BaseWindow Unification, Android TV 216, In-Place List & Modal Teardown ──

    def test_base_window_inheritance_and_is_back_action_including_android_tv_216(self):
        """Wave 1: all migrated dialogs inherit BaseWindow and recognize Android TV Back (216)."""
        self.assertIs(BaseWindowXML, BaseWindow)
        self.assertEqual(BACK_ACTION_IDS, (9, 10, 92, 216))
        for cls in (
            AnichartWindow, ClearCacheDialog, DiagnosticsHubDialog, SettingsBackupDialog,
            StatsWindow, TextViewerXML, Progress_dialog, MenuOrderDialog,
            SeriesProfileDialog, DownloadManager,
        ):
            self.assertTrue(issubclass(cls, BaseWindow), f"{cls.__name__} must subclass BaseWindow")

        # Happy + extra_ids + negative cases for is_back_action
        for aid in (9, 10, 92, 216):
            act = MagicMock()
            act.getId.return_value = aid
            self.assertTrue(BaseWindow.is_back_action(act))
            self.assertTrue(BaseWindow.is_back_action(aid))
        self.assertTrue(BaseWindow.is_back_action(110, extra_ids=(110,)))
        self.assertFalse(BaseWindow.is_back_action(7))
        self.assertFalse(BaseWindow.is_back_action(100))
        self.assertFalse(BaseWindow.is_back_action('not_an_int'))
        self.assertFalse(BaseWindow.is_back_action(None))

        # ClearCacheDialog & SettingsBackupDialog now close on Action 216 (Android TV Back)
        cc = ClearCacheDialog.__new__(ClearCacheDialog)
        cc.selected = 'pending'
        cc.list_control = None
        cc._items_meta = []
        cc.close = MagicMock()
        act_216 = MagicMock()
        act_216.getId.return_value = 216
        cc.onAction(act_216)
        self.assertEqual(cc.selected, 'cancel')
        cc.close.assert_called_once()

        sb = SettingsBackupDialog.__new__(SettingsBackupDialog)
        sb.selected = 'pending'
        sb.list_control = None
        sb._items_meta = []
        sb.close = MagicMock()
        sb.onAction(act_216)
        self.assertEqual(sb.selected, 'cancel')
        sb.close.assert_called_once()

    def test_base_window_update_list_in_place_grow_shrink_and_negative_control(self):
        """Wave 1: update_list_in_place grows/updates/shrinks with zero .reset() and handles missing control."""
        win = BaseWindow.__new__(BaseWindow)
        ctrl = MockRemovableControlList()
        win.getControl = MagicMock(return_value=ctrl)

        def binder(li, item, idx):
            li.setLabel(item['name'])
            li.setProperty('idx', str(idx))

        # Initial grow (3 items)
        ok = win.update_list_in_place(ctrl, [{'name': 'A'}, {'name': 'B'}, {'name': 'C'}], binder)
        self.assertTrue(ok)
        self.assertEqual(ctrl.size(), 3)
        self.assertFalse(ctrl.reset_called)

        # Select index 2, then shrink to 2 items -> selection clamps to 1 without .reset()
        ctrl.selectItem(2)
        ok = win.update_list_in_place(ctrl, [{'name': 'A2'}, {'name': 'B2'}], binder)
        self.assertTrue(ok)
        self.assertEqual(ctrl.size(), 2)
        self.assertFalse(ctrl.reset_called)
        self.assertEqual(ctrl.getListItem(0).getLabel(), 'A2')
        self.assertEqual(ctrl.getListItem(1).getLabel(), 'B2')
        self.assertEqual(ctrl.getSelectedPosition(), 1)

        # Shrink to empty list -> trims cleanly without .reset()
        ok = win.update_list_in_place(ctrl, [], binder)
        self.assertTrue(ok)
        self.assertEqual(ctrl.size(), 0)
        self.assertFalse(ctrl.reset_called)

        # Negative: missing control / RuntimeError returns False cleanly
        win.getControl = MagicMock(side_effect=RuntimeError('missing control'))
        self.assertFalse(win.update_list_in_place(9999, [{'name': 'X'}], binder))
        self.assertFalse(win.update_list_in_place(None, [{'name': 'X'}], binder))

    def test_run_modal_and_open_modal_always_close_on_normal_and_exception_paths(self):
        """Wave 1: run_modal and open_modal enforce close() in finally even when doModal raises."""
        class _FakeDialog:
            instances = []

            def __init__(self, xml_file, location, fail=False, result_val='ok'):
                self.xml_file = xml_file
                self.location = location
                self.fail = fail
                self.selected = result_val
                self.closed = False
                self.modal_called = False
                _FakeDialog.instances.append(self)

            def doModal(self):
                self.modal_called = True
                if self.fail:
                    raise RuntimeError('modal boom')
                return 'modal_ret'

            def close(self):
                self.closed = True

        # Happy path: run_modal returns doModal() return value or extractor(dlg)
        ret = run_modal(_FakeDialog, 'a.xml', '/loc')
        self.assertEqual(ret, 'modal_ret')
        self.assertTrue(_FakeDialog.instances[-1].modal_called)
        self.assertTrue(_FakeDialog.instances[-1].closed)

        extracted = run_modal(_FakeDialog, 'b.xml', '/loc', extractor=lambda d, _r: d.selected, result_val='picked')
        self.assertEqual(extracted, 'picked')
        self.assertTrue(_FakeDialog.instances[-1].closed)

        # Negative path: exception inside doModal still invokes close()
        with self.assertRaises(RuntimeError):
            run_modal(_FakeDialog, 'c.xml', '/loc', fail=True)
        self.assertTrue(_FakeDialog.instances[-1].closed)

        # open_modal context manager happy + exception teardown
        with open_modal(_FakeDialog, 'd.xml', '/loc') as dlg:
            self.assertIsInstance(dlg, _FakeDialog)
        self.assertTrue(dlg.closed)

        captured_err_dlg = []
        with self.assertRaises(ValueError):
            with open_modal(_FakeDialog, 'e.xml', '/loc') as dlg2:
                captured_err_dlg.append(dlg2)
                raise ValueError('caller error')
        self.assertTrue(captured_err_dlg[0].closed)

    def test_migrated_dialogs_track_and_cleanup_under_kodi22_strict_skin_profile(self):
        """Wave 1: migrated BaseWindow subclasses register in _active_windows and honor R-56 close order."""
        with KodiProfile('22', strict_skin_controls=True):
            BaseWindow.cleanup_all()
            dlg = ClearCacheDialog('clear_cache.xml', control.ADDON_PATH)
            self.assertIn(dlg, BaseWindow._active_windows)
            BaseWindow.cleanup_all()
            self.assertEqual(len(BaseWindow._active_windows), 0)
            self.assertTrue(dlg._win_closed)

            # R-56 regression check on MenuOrderDialog: cancel_and_close must invoke super().close()
            mo = MenuOrderDialog('menu_order.xml', control.ADDON_PATH)
            with patch.object(xbmcgui.WindowXMLDialog, 'close', autospec=True) as mock_super_close:
                mo.cancel_and_close()
                mock_super_close.assert_called_once_with(mo)
            self.assertTrue(mo._win_closed)
            BaseWindow.cleanup_all()

    def test_textviewer_populates_oversized_real_changelog_and_news_within_64kb_ceiling(self):
        """v6.10.1 regression: TextViewerXML must populate news_text (>69KB) & changelog_text (>146KB)
        without triggering BaseWindow's >64KB skip warning."""
        repo_root = os.path.dirname(os.path.dirname(_TEST_DIR))
        plugin_dir = repo_root
        with open(os.path.join(plugin_dir, 'news.txt'), 'r', encoding='utf-8') as f:
            real_news = f.read()
        with open(os.path.join(plugin_dir, 'changelog.txt'), 'r', encoding='utf-8') as f:
            real_changelog = f.read()
        # Sanity check: real files exceed 64KB, which previously triggered BaseWindow skip
        self.assertGreater(len(real_news.encode('utf-8')), 65536)
        self.assertGreater(len(real_changelog.encode('utf-8')), 65536)

        with KodiProfile('22', strict_skin_controls=True):
            dlg = TextViewerXML(
                'textviewer.xml',
                control.ADDON_PATH,
                heading='[B]Kanso - ChangeLog & News[/B]',
                changelog_text=real_changelog,
                news_text=real_news,
            )
            try:
                with patch.object(control, 'log') as mock_log:
                    dlg.set_properties()
                # Zero oversized-property warnings emitted
                for call in mock_log.call_args_list:
                    self.assertNotIn('skipping oversized property', str(call))
                news_prop = dlg.getProperty('kanso.news_text')
                changelog_prop = dlg.getProperty('kanso.changelog_text')
                self.assertTrue(news_prop, "kanso.news_text must not be empty")
                self.assertTrue(changelog_prop, "kanso.changelog_text must not be empty")
                self.assertLessEqual(len(news_prop.encode('utf-8')), 65536)
                self.assertLessEqual(len(changelog_prop.encode('utf-8')), 65536)
                self.assertIn('KANSO v', news_prop)
                self.assertIn('Changelog v', changelog_prop)
                self.assertIn('Older history truncated', news_prop)
                self.assertIn('Older history truncated', changelog_prop)
            finally:
                dlg.close()
                BaseWindow.cleanup_all()


if __name__ == '__main__':
    unittest.main()
