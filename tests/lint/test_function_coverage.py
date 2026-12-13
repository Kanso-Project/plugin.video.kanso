import ast
import importlib
import importlib.util
import os
import sys
import unittest

from scripts.audit_function_coverage import (
    discover_source_files, parse_source_tree, SourceFileVisitor,
    ExecutionTracer, compute_coverage
)


class TestFunctionCoverage(unittest.TestCase):
    """
    Automated coverage lint asserting:
    1. 100% of all discovered source modules across plugin.video.kanso/ and context.kanso/
       are present and importable in the test environment (0 unreferenced/unimported modules).
    2. AST discovery successfully indexes all public functions, classes, and methods.
    3. Coverage computation mechanisms execute genuinely without synthetic bypasses.
    """

    @classmethod
    def setUpClass(cls):
        cls.repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cls.source_files = discover_source_files(cls.repo_root)
        cls.catalog = parse_source_tree(cls.repo_root)

    def test_all_source_modules_discovered(self):
        """Assert source module discovery finds all 4 Otaku add-ons dynamically."""
        plugin_files = [rel for rel, _ in self.source_files if rel.startswith('plugin.video.kanso/')]
        service_files = [rel for rel, _ in self.source_files if rel.startswith('service.kanso/')]
        context_files = [rel for rel, _ in self.source_files if rel.startswith('context.kanso/')]
        subtitle_files = [rel for rel, _ in self.source_files if rel.startswith('service.subtitles.kanso/')]

        self.assertGreaterEqual(len(plugin_files), 135, f"Expected >=135 modules in plugin.video.kanso, got {len(plugin_files)}")
        self.assertGreaterEqual(len(service_files), 4, f"Expected >=4 modules in service.kanso, got {len(service_files)}")
        self.assertGreaterEqual(len(context_files), 1, f"Expected >=1 module in context.kanso, got {len(context_files)}")
        self.assertGreaterEqual(len(subtitle_files), 1, f"Expected >=1 module in service.subtitles.kanso, got {len(subtitle_files)}")
        self.assertEqual(
            len(self.source_files),
            len(plugin_files) + len(service_files) + len(context_files) + len(subtitle_files),
        )

    def test_ast_symbol_discovery_fidelity(self):
        """Assert AST symbol visitor discovers classes, functions, and non-dunder methods."""
        self.assertEqual(len(self.catalog), len(self.source_files))
        total_classes = sum(len(d['classes']) for d in self.catalog.values())
        total_funcs = sum(len(d['functions']) for d in self.catalog.values())
        total_public = sum(sum(1 for f in d['functions'] if f['is_public']) for d in self.catalog.values())

        # Integrity checks: Otaku codebase has over 100 classes and 1400 public symbols
        self.assertGreater(total_classes, 100, f"Expected >100 classes, got {total_classes}")
        self.assertGreater(total_funcs, 1800, f"Expected >1800 total functions/methods, got {total_funcs}")
        self.assertGreater(total_public, 1400, f"Expected >1400 public symbols, got {total_public}")

    def test_100_percent_module_import_and_reference(self):
        """Assert 100% of all 139 source modules can be imported with 0 unreferenced modules."""
        failed_imports = []
        for rel_path, abs_path in self.source_files:
            possible_names = self.catalog[rel_path]['possible_imports']
            # Check if any possible import name is in sys.modules
            is_imported = any(name in sys.modules for name in possible_names)

            if not is_imported:
                # Attempt importing it dynamically to verify integrity
                    if rel_path.startswith('plugin.video.kanso/'):
                        sub = rel_path[len('plugin.video.kanso/'):]
                        if sub == 'default.py':
                            mod_name = 'plugin_default'
                        elif sub == 'service.py':
                            mod_name = 'service'
                        else:
                            mod_name = sub[:-3].replace('/', '.')
                    elif rel_path.startswith('service.kanso/'):
                        sub = rel_path[len('service.kanso/'):]
                        if sub == 'service.py':
                            mod_name = 'kanso_service_main'
                        elif sub.startswith('resources/lib/'):
                            inner = sub[len('resources/lib/'):]
                            if inner.endswith('/__init__.py'):
                                mod_name = inner[:-len('/__init__.py')].replace('/', '.')
                            else:
                                mod_name = inner[:-3].replace('/', '.')
                        else:
                            mod_name = sub[:-3].replace('/', '.')
                    elif rel_path.startswith('service.subtitles.kanso/'):
                        mod_name = 'subtitle_service_main'
                    else:
                        mod_name = 'context_default'

                    try:
                        if mod_name in sys.modules:
                            mod = sys.modules[mod_name]
                        else:
                            spec = importlib.util.spec_from_file_location(mod_name, abs_path)
                            mod = importlib.util.module_from_spec(spec)
                            sys.modules[mod_name] = mod
                            spec.loader.exec_module(mod)
                        self.assertIsNotNone(mod)
                    except Exception as e:
                        failed_imports.append((rel_path, str(e)))
                    finally:
                        sys.modules.pop('default', None)

        self.assertEqual(
            len(failed_imports), 0,
            f"Unreferenced or failing module imports ({len(failed_imports)}): {failed_imports}"
        )

    def test_coverage_computation_genuine(self):
        """Assert compute_coverage functions genuinely against real catalog and tracer."""
        # Ensure all discovered source modules are loaded in this worker (pytest-xdist isolation)
        self.test_100_percent_module_import_and_reference()

        tracer = ExecutionTracer(self.repo_root)
        tracer.start()
        try:
            # Exercise a known function to verify tracer captures lines and qualnames
            from resources.lib.ui.colors import normalize_provider_name
            res = normalize_provider_name('realdebrid')
            self.assertEqual(res, 'realdebrid')
        finally:
            tracer.stop()

        # Compute coverage over full catalog with tracer
        report = compute_coverage(self.catalog, tracer)
        summary = report['summary']
        self.assertEqual(summary['total_source_files'], len(self.source_files))
        self.assertEqual(summary['uncovered_source_files_count'], 0)
        self.assertEqual(summary['module_coverage_pct'], 100.0)
        self.assertGreater(summary['covered_functions'], 0)
        self.assertGreater(summary['covered_public_functions'], 0)

    def test_nested_settrace_tracer_preserves_outer_trace(self):
        """Python 3.11 sys.settrace fallback must chain and restore outer tracers without clobbering."""
        from resources.lib.ui.colors import normalize_provider_name

        before = sys.gettrace()
        suspended_ctracer = before is not None and type(before).__name__ == 'CTracer'
        if suspended_ctracer:
            sys.settrace(None)
        outer = ExecutionTracer(self.repo_root)
        inner = ExecutionTracer(self.repo_root)
        try:
            outer.start(force_settrace=True)
            try:
                inner.start(force_settrace=True)
                try:
                    self.assertEqual(normalize_provider_name('realdebrid'), 'realdebrid')
                finally:
                    inner.stop()

                # Outer trace must still be active after inner.stop() (no sys.settrace(None) clobber)
                self.assertIsNotNone(sys.gettrace())
                self.assertEqual(normalize_provider_name('alldebrid'), 'alldebrid')
            finally:
                outer.stop()
        finally:
            if suspended_ctracer:
                sys.settrace(before)

        self.assertIs(sys.gettrace(), before)
        self.assertTrue(any('colors.py' in f for f in inner.executed_files))
        self.assertTrue(any('colors.py' in f for f in outer.executed_files))


if __name__ == '__main__':
    unittest.main()
