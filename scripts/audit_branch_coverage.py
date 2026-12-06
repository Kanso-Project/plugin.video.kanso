#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/audit_branch_coverage.py - Line & Branch Coverage Baseline Audit (pytest-cov)
=====================================================================================
Executes the offline plugin.video.kanso test suite under pytest-cov with branch tracking
(--cov-branch) across all 4 add-ons defined in pyproject.toml, prints a ranked
branch-gap report for critical subsystems, and optionally enforces minimum line
and branch coverage floors.

Usage:
  python3 scripts/audit_branch_coverage.py
  python3 scripts/audit_branch_coverage.py --fail-below-line 65 --fail-below-branch 55
  python3 scripts/audit_branch_coverage.py --json /path/to/branch_cov.json --top 25
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))

CRITICAL_PREFIXES = (
    'plugin.video.kanso/resources/lib/debrid/',
    'plugin.video.kanso/resources/lib/pages/',
    'plugin.video.kanso/resources/lib/subtitles/',
    'plugin.video.kanso/resources/lib/ui/player.py',
    'plugin.video.kanso/resources/lib/ui/database',
    'plugin.video.kanso/resources/lib/ui/db/',
    'plugin.video.kanso/resources/lib/ui/embed_extractor.py',
    'plugin.video.kanso/resources/lib/windows/resolver.py',
)


def _normalize_rel(path):
    rel = os.path.relpath(os.path.abspath(path), REPO_ROOT) if os.path.isabs(path) else path
    return rel.replace('\\', '/')


def _summarize_cov_json(cov_data):
    totals = cov_data.get('totals', {})
    num_stmts = int(totals.get('num_statements', 0) or 0)
    covered_lines = int(totals.get('covered_lines', 0) or 0)
    num_branches = int(totals.get('num_branches', 0) or 0)
    covered_branches = int(totals.get('covered_branches', 0) or 0)
    partial_branches = int(totals.get('num_partial_branches', 0) or 0)

    line_pct = round((covered_lines / num_stmts) * 100.0, 2) if num_stmts else 100.0
    branch_pct = round((covered_branches / num_branches) * 100.0, 2) if num_branches else 100.0
    combined_pct = round(float(totals.get('percent_covered', 0.0) or 0.0), 2)

    modules = []
    for raw_path, fdata in (cov_data.get('files') or {}).items():
        rel = _normalize_rel(raw_path)
        s = fdata.get('summary') or {}
        f_stmts = int(s.get('num_statements', 0) or 0)
        f_cov_l = int(s.get('covered_lines', 0) or 0)
        f_br = int(s.get('num_branches', 0) or 0)
        f_cov_b = int(s.get('covered_branches', 0) or 0)
        f_miss_b = max(0, f_br - f_cov_b)
        f_line_pct = round((f_cov_l / f_stmts) * 100.0, 2) if f_stmts else 100.0
        f_br_pct = round((f_cov_b / f_br) * 100.0, 2) if f_br else 100.0
        modules.append({
            'file': rel,
            'statements': f_stmts,
            'covered_lines': f_cov_l,
            'line_pct': f_line_pct,
            'branches': f_br,
            'covered_branches': f_cov_b,
            'missed_branches': f_miss_b,
            'branch_pct': f_br_pct,
            'critical': rel.startswith(CRITICAL_PREFIXES),
        })

    modules.sort(key=lambda m: (-m['missed_branches'], m['branch_pct'], m['file']))
    crit_stmts = sum(m['statements'] for m in modules if m['critical'])
    crit_cov_l = sum(m['covered_lines'] for m in modules if m['critical'])
    crit_br = sum(m['branches'] for m in modules if m['critical'])
    crit_cov_b = sum(m['covered_branches'] for m in modules if m['critical'])

    return {
        'total_files': len(modules),
        'statements': num_stmts,
        'covered_lines': covered_lines,
        'line_coverage_pct': line_pct,
        'branches': num_branches,
        'covered_branches': covered_branches,
        'partial_branches': partial_branches,
        'branch_coverage_pct': branch_pct,
        'combined_coverage_pct': combined_pct,
        'critical_tier': {
            'files': sum(1 for m in modules if m['critical']),
            'statements': crit_stmts,
            'covered_lines': crit_cov_l,
            'line_coverage_pct': round((crit_cov_l / crit_stmts) * 100.0, 2) if crit_stmts else 100.0,
            'branches': crit_br,
            'covered_branches': crit_cov_b,
            'branch_coverage_pct': round((crit_cov_b / crit_br) * 100.0, 2) if crit_br else 100.0,
        },
        'modules': modules,
    }


def main():
    parser = argparse.ArgumentParser(description='plugin.video.kanso line & branch coverage audit via pytest-cov')
    parser.add_argument('--fail-below-line', type=float, default=0.0, help='Minimum line coverage percentage')
    parser.add_argument('--fail-below-branch', type=float, default=0.0, help='Minimum branch coverage percentage')
    parser.add_argument('--top', type=int, default=20, help='Number of highest missed-branch modules to display')
    parser.add_argument('--json', dest='json_path', default=None, help='Write structured JSON summary to path')
    parser.add_argument('--tests', nargs='*', default=None, help='Optional targeted test paths (default: full offline main suite)')
    parser.add_argument('--workers', default='auto', help='pytest-xdist worker count (default: auto; use 0 to disable)')
    parser.add_argument('--no-strict-warnings', action='store_true', help='Disable project warnings-as-errors')
    args = parser.parse_args()

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='otaku_branch_cov_') as tmpdir:
        cov_json_path = os.path.join(tmpdir, 'coverage.json')
        cov_data_file = os.path.join(tmpdir, '.coverage')
        env = os.environ.copy()
        env['COVERAGE_FILE'] = cov_data_file

        warn_flags = ['-W', 'default']
        if not args.no_strict_warnings:
            warn_flags += [
                '-W', 'error::DeprecationWarning:resources',
                '-W', 'error::ResourceWarning:resources',
            ]

        targets = list(args.tests) if args.tests else ['tests']
        import importlib.util
        extra_pytest = []
        if importlib.util.find_spec('pytest_benchmark') is not None:
            extra_pytest.append('--benchmark-disable')
        if str(args.workers) not in ('0', 'none', '') and importlib.util.find_spec('xdist') is not None:
            extra_pytest += ['-n', str(args.workers), '--dist', 'loadfile']

        cmd = [
            sys.executable,
            *warn_flags,
            '-m', 'pytest',
            '-q',
            '--tb=short',
            '-o', 'python_files=test_*.py',
            *extra_pytest,
            '--cov',
            '--cov-branch',
            f'--cov-report=json:{cov_json_path}',
            *targets,
        ]
        proc = subprocess.run(cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True)
        elapsed = round(time.perf_counter() - t0, 2)

        if proc.returncode != 0:
            print("ERROR: pytest-cov test run failed:")
            tail = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip().splitlines()[-40:]
            print('\n'.join(tail))
            return proc.returncode

        if not os.path.isfile(cov_json_path):
            print("ERROR: pytest-cov did not generate coverage JSON report.")
            return 2

        with open(cov_json_path, 'r', encoding='utf-8') as f:
            cov_data = json.load(f)

    summary = _summarize_cov_json(cov_data)
    summary['duration_s'] = elapsed

    print("=" * 80)
    print("  OTAKU-RPDEV LINE & BRANCH COVERAGE AUDIT REPORT (pytest-cov)")
    print("=" * 80)
    print(f"  Tracked Source Files:  {summary['total_files']}")
    print(f"  Line Coverage:         {summary['covered_lines']:,} / {summary['statements']:,} ({summary['line_coverage_pct']:.2f}%)")
    print(f"  Branch Coverage:       {summary['covered_branches']:,} / {summary['branches']:,} ({summary['branch_coverage_pct']:.2f}%) [partial={summary['partial_branches']:,}]")
    print(f"  Combined (cov.py):     {summary['combined_coverage_pct']:.2f}%")
    ct = summary['critical_tier']
    print(
        f"  Critical Tier ({ct['files']} files): "
        f"Line {ct['line_coverage_pct']:.2f}% ({ct['covered_lines']:,}/{ct['statements']:,}) | "
        f"Branch {ct['branch_coverage_pct']:.2f}% ({ct['covered_branches']:,}/{ct['branches']:,})"
    )
    print(f"  Runtime:               {elapsed:.2f}s")
    print("-" * 80)
    print(f"  Top {args.top} Modules by Missed Branches:")
    for m in summary['modules'][:args.top]:
        tag = '*' if m['critical'] else ' '
        print(
            f"  {tag} {m['missed_branches']:4d} missed | Br {m['branch_pct']:6.2f}% | "
            f"Ln {m['line_pct']:6.2f}% | {m['file']}"
        )
    print("=" * 80)

    if args.json_path:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_path)), exist_ok=True)
        with open(args.json_path, 'w', encoding='utf-8') as jf:
            json.dump(summary, jf, indent=2)
        print(f"  JSON report written to {args.json_path}")

    failed = False
    if args.fail_below_line > 0 and summary['line_coverage_pct'] < args.fail_below_line:
        print(f"[FAIL] Line coverage {summary['line_coverage_pct']:.2f}% < {args.fail_below_line:.2f}%")
        failed = True
    if args.fail_below_branch > 0 and summary['branch_coverage_pct'] < args.fail_below_branch:
        print(f"[FAIL] Branch coverage {summary['branch_coverage_pct']:.2f}% < {args.fail_below_branch:.2f}%")
        failed = True
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
