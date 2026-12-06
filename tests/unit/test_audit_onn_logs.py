"""Unit tests for WS-8 telemetry markers (control.log_metric) & WS-7 asset audit."""
# -*- coding: utf-8 -*-

import os
import unittest
from unittest.mock import patch

from resources.lib.ui import control
from scripts import optimize_addon_assets


class TestTelemetryAndAssetAudit(unittest.TestCase):
    """Exercise control.log_metric sanitization and WS-7 asset audit."""

    def test_control_log_metric_sanitizes_newlines_and_whitespace(self):
        logged = []
        with patch('resources.lib.ui.control.log', side_effect=lambda msg, level='info': logged.append((msg, level))):
            control.log_metric(
                'scrape summary\nbad',
                level='info',
                provider='nyaa si',
                elapsed_ms=1234,
                cached_torrents=0,
                ok=True,
                bad_val='line1\nline2\r\nline3',
            )
        self.assertEqual(len(logged), 1)
        msg, lvl = logged[0]
        self.assertEqual(lvl, 'info')
        self.assertNotIn('\n', msg)
        self.assertNotIn('\r', msg)
        self.assertTrue(msg.startswith('KANSO_METRIC event=scrape_summary_bad'))
        self.assertIn('elapsed_ms=1234', msg)
        self.assertIn('cached_torrents=0', msg)
        self.assertIn('ok=true', msg)

    def test_ws7_asset_audit_scans_both_addons_cleanly(self):
        scan = optimize_addon_assets.scan_image_assets()
        self.assertGreaterEqual(scan['total_png_files'], 1400)
        self.assertIn(os.path.join('..', 'context.kanso', 'resources', 'images'), scan['by_root'])
        self.assertIn(os.path.join('resources', 'images'), scan['by_root'])
        self.assertEqual(len(scan['icon_themes']), 8)
        opt_res = optimize_addon_assets.optimize_png_files(scan['_full_paths'][:2], apply=False)
        self.assertEqual(opt_res['mode'], 'audit_only')
        self.assertEqual(opt_res['optimized_files'], 0)


if __name__ == '__main__':
    unittest.main()
