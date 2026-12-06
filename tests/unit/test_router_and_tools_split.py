# -*- coding: utf-8 -*-
"""Unit tests for Wave 3 router.py duplicate/idempotency guard and routes/tools_*.py 4-domain split."""

import ast
import os
import sys
import unittest
from unittest.mock import patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_TESTS_ROOT = os.path.dirname(_TEST_DIR)
_REPO_ROOT = os.path.dirname(_TESTS_ROOT)
_PLUGIN_ROOT = _REPO_ROOT
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from resources.lib.ui import router
from resources.lib.routes import tools, tools_auth, tools_db, tools_diagnostics, tools_settings


class TestRouterIdempotencyAndDuplicateGuard(unittest.TestCase):
    def setUp(self):
        self._saved_routes = list(router.ROUTES)
        router.ROUTES.clear()

    def tearDown(self):
        router.ROUTES.clear()
        router.ROUTES.extend(self._saved_routes)

    def test_identical_route_re_registration_is_idempotent(self):
        def handler(payload, params):
            return 'ok'

        router.Route('test_idem')(handler)
        router.Route('test_idem')(handler)
        self.assertEqual(len(router.ROUTES), 1)
        self.assertEqual(router.router_process('test_idem', {}), 'ok')

    def test_conflicting_route_logs_warning_via_xbmc_and_updates_in_place(self):
        def first(payload, params):
            return 'first'

        def second(payload, params):
            return 'second'

        router.Route('test_dup/*')(first)
        with patch('xbmc.log') as mock_xbmc_log:
            router.Route('test_dup/*')(second)
        self.assertEqual(len(router.ROUTES), 1)
        self.assertEqual(router.router_process('test_dup/123', {}), 'second')
        mock_xbmc_log.assert_called_once()
        self.assertIn("test_dup/*", mock_xbmc_log.call_args[0][0])

    def test_multi_route_deduplicates_identical_paths(self):
        @router.multi_route('a', 'b', 'a')
        def multi(payload, params):
            return payload

        self.assertEqual(len(router.ROUTES), 2)
        self.assertEqual([(r.path, r.wildcard) for r in router.ROUTES], [('a', False), ('b', False)])

    def test_unknown_route_logs_warning_and_returns_none(self):
        with patch('resources.lib.ui.control.log') as mock_log:
            res = router.router_process('nonexistent_route_xyz', {})
        self.assertIsNone(res)
        mock_log.assert_called_once()

    def test_router_module_has_zero_top_level_control_imports(self):
        router_path = os.path.join(_PLUGIN_ROOT, 'resources', 'lib', 'ui', 'router.py')
        with open(router_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read(), filename=router_path)
        top_imports = [
            node for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        self.assertEqual(top_imports, [])


class TestToolsFourDomainSplit(unittest.TestCase):
    def test_tools_facade_has_zero_route_decorators_and_explicit_all_hygiene(self):
        facade_path = os.path.join(_PLUGIN_ROOT, 'resources', 'lib', 'routes', 'tools.py')
        with open(facade_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read(), filename=facade_path)
        func_defs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(func_defs, [])

        # Verify explicit __all__ on facade and all 4 domain modules never leaks control/database/stdlib/Route
        forbidden = {'control', 'database', 'domains', 'utils', 'MetaBrowser', 'Route', 'os', 'time', 'ET'}
        for mod in (tools, tools_auth, tools_db, tools_settings, tools_diagnostics):
            self.assertTrue(hasattr(mod, '__all__'), f'{mod.__name__} missing __all__')
            leaked = forbidden.intersection(set(mod.__all__))
            self.assertEqual(leaked, set(), f'{mod.__name__}.__all__ leaked {leaked}')

    def test_private_helpers_reexported_for_main_py_and_category_c_control_patch(self):
        self.assertTrue(callable(tools._get_advancedsettings_status))
        self.assertTrue(callable(tools._update_network_status))
        self.assertTrue(callable(tools._extract_fanart_list))
        self.assertNotIn('_get_advancedsettings_status', tools.__all__)
        self.assertNotIn('_update_network_status', tools.__all__)

        with patch('xbmc.Player.isPlayingVideo', return_value=False), \
             patch.object(tools.control, 'textviewer_dialog') as mock_tv, \
             patch.object(tools.control, 'exit_code'):
            tools.SCENE_JUMP_GUIDE('', {})
        mock_tv.assert_called_once()

    def test_fanart_select_precedes_fanart_wildcard_and_zero_duplicate_routes(self):
        # Import Main so full live route table is populated
        from resources.lib import Main  # noqa: F401
        keys = [(r.path, r.wildcard) for r in router.ROUTES]
        self.assertEqual(len(keys), len(set(keys)), "Duplicate (path, wildcard) entries detected in router.ROUTES")
        idx_select = keys.index(('fanart_select/', True))
        idx_fanart = keys.index(('fanart/', True))
        self.assertLess(idx_select, idx_fanart)
