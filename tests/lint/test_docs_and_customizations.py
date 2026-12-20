# -*- coding: utf-8 -*-
"""
test_docs_and_customizations.py - Workspace Rules, Skills & Docs Drift Linter
=============================================================================
Catches documentation, rule-budget, and LLM customization drift early:
1. plugin.video.kanso/AGENTS.md must stay strictly < 22,000 bytes (below Antigravity's 24 KB truncation cap).
2. Every .agents/skills/*/SKILL.md must have valid YAML frontmatter (name matching folder, description).
3. All relative Markdown links in README.md, AGENTS.md, docs/*.md, and .agents/skills/*/SKILL.md must exist.
4. plugin.video.kanso/news.txt horizontal '=' / '-' dividers must stay <= 32 characters.
5. docs/CONCERNS.md must contain a valid integer Next review offset cursor.
"""

import glob
import os
import re
import sys
import unittest
import warnings
import xml.etree.ElementTree as ET

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_TEST_DIR))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # noqa: F401

AGENTS_MD_SOFT_WARN_BYTES = 19500  # Soft budget warning before approaching 22 KB hard cap
AGENTS_MD_MAX_BYTES = 22000  # 2 KB safety buffer below Antigravity's 24,000-byte per-file rule cap
MD_LINK_RE = re.compile(r'(?<!!)\[[^\]]+\]\(([^)]+)\)')


def _parse_frontmatter(text):
    """Minimal dependency-free YAML frontmatter parser for SKILL.md (supports folded scalars)."""
    if not text.startswith('---\n'):
        return None
    parts = text.split('\n---\n', 1)
    if len(parts) != 2:
        return None
    header = parts[0][4:]
    data = {}
    current_key = None
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line.startswith((' ', '\t')) and ':' in line:
            k, v = line.split(':', 1)
            k = k.strip()
            v = v.strip()
            if v in ('>-', '>', '|-', '|'):
                data[k] = ''
                current_key = k
            else:
                data[k] = v.strip('"\'')
                current_key = k
        elif current_key:
            data[current_key] = (data[current_key] + ' ' + line.strip()).strip()
    return data


class TestDocsAndCustomizations(unittest.TestCase):
    """Mechanical guardrails for rules, skills, news.txt formatting, and documentation links."""

    def test_agents_md_within_24kb_context_budget(self):
        agents_path = os.path.join(_REPO_ROOT, 'AGENTS.md')
        self.assertTrue(os.path.isfile(agents_path), "AGENTS.md missing at repo root")
        size_bytes = os.path.getsize(agents_path)
        if size_bytes >= AGENTS_MD_SOFT_WARN_BYTES:
            warnings.warn(
                f"AGENTS.md is {size_bytes} bytes (>= {AGENTS_MD_SOFT_WARN_BYTES} soft warning; move verbose prose to docs/ARCHITECTURE.md)",
                UserWarning,
                stacklevel=2,
            )
        self.assertLess(
            size_bytes,
            AGENTS_MD_MAX_BYTES,
            f"AGENTS.md is {size_bytes} bytes (>= {AGENTS_MD_MAX_BYTES} byte budget; risks 24 KB truncation)",
        )

    def test_project_skills_have_valid_frontmatter(self):
        skills_dir = os.path.join(_REPO_ROOT, '.agents', 'skills')
        skill_files = sorted(glob.glob(os.path.join(skills_dir, '*', 'SKILL.md')))
        self.assertGreaterEqual(len(skill_files), 3, "Expected at least 3 project skills under .agents/skills/")
        for sf in skill_files:
            folder_name = os.path.basename(os.path.dirname(sf))
            with open(sf, 'r', encoding='utf-8') as f:
                text = f.read()
            fm = _parse_frontmatter(text)
            self.assertIsNotNone(fm, f"{sf} missing valid YAML frontmatter")
            self.assertEqual(fm.get('name'), folder_name, f"{sf} frontmatter name must match folder '{folder_name}'")
            self.assertRegex(folder_name, r'^[a-z0-9-]+$', f"Skill name '{folder_name}' must be lowercase hyphenated")
            self.assertGreaterEqual(len(fm.get('description', '')), 25, f"{sf} description too short/missing")

    def test_markdown_relative_links_resolve(self):
        md_files = [
            os.path.join(_REPO_ROOT, 'README.md'),
            os.path.join(_REPO_ROOT, 'AGENTS.md'),
            os.path.join(_REPO_ROOT, 'CHANGEREPORT.md'),
        ]
        md_files += sorted(glob.glob(os.path.join(_REPO_ROOT, 'docs', '*.md')))
        md_files += sorted(glob.glob(os.path.join(_REPO_ROOT, 'docs', 'teamwork', '**', '*.md'), recursive=True))
        md_files += sorted(glob.glob(os.path.join(_REPO_ROOT, '.agents', 'skills', '*', 'SKILL.md')))

        broken = []
        scanned = 0
        for mf in md_files:
            if not os.path.isfile(mf):
                continue
            scanned += 1
            with open(mf, 'r', encoding='utf-8') as f:
                text = f.read()
            # Strip fenced code blocks before scanning links
            stripped = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
            base_dir = os.path.dirname(mf)
            for match in MD_LINK_RE.finditer(stripped):
                target = match.group(1).strip()
                if not target or target.startswith(('http://', 'https://', 'mailto:', '#', 'file://', 'plugin://')):
                    continue
                rel_target = target.split('#', 1)[0].split('?', 1)[0].strip()
                if not rel_target:
                    continue
                resolved = os.path.normpath(os.path.join(base_dir, rel_target))
                if not os.path.exists(resolved):
                    broken.append(f"{os.path.relpath(mf, _REPO_ROOT)} -> {target}")

        self.assertGreaterEqual(scanned, 15, f"Expected >= 15 markdown/skill docs scanned, got {scanned}")
        self.assertEqual(broken, [], "Broken relative Markdown links:\n  " + "\n  ".join(broken))

    def test_news_txt_dividers_fit_textviewer_width(self):
        news_path = os.path.join(_REPO_ROOT, 'news.txt')
        self.assertTrue(os.path.isfile(news_path))
        violations = []
        with open(news_path, 'r', encoding='utf-8') as f:
            for lineno, line in enumerate(f, 1):
                s = line.strip()
                if len(s) > 32 and set(s) <= {'=', '-'}:
                    violations.append(f"news.txt:{lineno} divider length {len(s)} > 32")
        self.assertEqual(violations, [], "news.txt horizontal dividers exceed 32-char textviewer.xml limit:\n  " + "\n  ".join(violations))

    def test_concerns_md_has_valid_review_cursor(self):
        concerns_path = os.path.join(_REPO_ROOT, 'docs', 'CONCERNS.md')
        self.assertTrue(os.path.isfile(concerns_path))
        with open(concerns_path, 'r', encoding='utf-8') as f:
            text = f.read()
        ts_match = re.search(
            r'\|\s*\*{0,2}Last line reviewed\*{0,2}\s*\|\s*\*{0,2}(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)\*{0,2}',
            text,
        )
        self.assertIsNotNone(ts_match, "docs/CONCERNS.md missing valid Last line reviewed timestamp cursor (YYYY-MM-DD HH:MM:SS)")
        m = re.search(r'\*\*Next review offset\*\*\s*\|\s*\*\*(\d+)\*\*', text)
        self.assertIsNotNone(m, "docs/CONCERNS.md missing valid **Next review offset** integer cursor")
        self.assertGreaterEqual(int(m.group(1)), 0)

    def test_coverage_fail_below_threshold_parity_across_ci_scripts_and_docs(self):
        """Enforce identical --fail-below 95 threshold across CI, scripts, rules, and docs."""
        targets = [
            'README.md',
            '.github/workflows/ci.yml',
            '.github/workflows/release.yml',
            'scripts/release_addon.py',
            'scripts/verify_all.py',
            'AGENTS.md',
            'docs/ARCHITECTURE.md',
            'docs/TESTING.md',
            'docs/AUTOMATION.md',
        ]
        mismatches = []
        for rel in targets:
            path = os.path.join(_REPO_ROOT, rel)
            self.assertTrue(os.path.isfile(path), f"Missing target file: {rel}")
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
            found = re.findall(r'--fail-below["\',=\s]+(\d+(?:\.\d+)?)', content)
            self.assertTrue(found, f"{rel} has no --fail-below threshold reference")
            for val in found:
                if float(val) != 95.0:
                    mismatches.append(f"{rel}: found --fail-below {val} (expected 95)")
        self.assertEqual(mismatches, [], "Coverage --fail-below threshold drift detected:\n  " + "\n  ".join(mismatches))

    def test_concern_patterns_in_audit_onn_logs_align_with_concerns_md(self):
        """Verify CONCERN_PATTERNS in development.kanso/scripts/audit_onn_logs.py align with docs/CONCERNS.md definitions."""
        import importlib.util
        audit_path = os.path.join(os.path.dirname(_REPO_ROOT), 'development.kanso', 'scripts', 'audit_onn_logs.py')
        if not os.path.isfile(audit_path):
            return
        spec = importlib.util.spec_from_file_location('audit_onn_logs', audit_path)
        audit_onn_logs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit_onn_logs)
        concerns_path = os.path.join(_REPO_ROOT, 'docs', 'CONCERNS.md')
        with open(concerns_path, 'r', encoding='utf-8') as f:
            table_rows = [ln for ln in f.readlines() if ln.lstrip().startswith('|')]

        expected_keywords = {
            'C-06': 'CHANGE_LOG',
            'C-11': 'subtitle parser',
            'C-14': 'peer(56)',
            'C-34': 'resolve_silent',
            'C-35': 'wlf_auth',
        }
        for cid, pattern in audit_onn_logs.CONCERN_PATTERNS.items():
            cid_re = re.compile(rf'(?:^\|\s*{re.escape(cid)}\s*\||^\|\s*R-\d+\s*\|\s*[^|]*\b{re.escape(cid)}\b)')
            matching_rows = [r for r in table_rows if cid_re.search(r)]
            self.assertTrue(matching_rows, f"{cid} in CONCERN_PATTERNS missing from docs/CONCERNS.md Open/Resolved tables")
            if cid in expected_keywords:
                kw = expected_keywords[cid]
                self.assertIn(
                    kw.lower(),
                    pattern.pattern.lower().replace('\\(', '(').replace('\\)', ')'),
                    f"CONCERN_PATTERNS[{cid!r}] regex {pattern.pattern!r} does not match canonical domain keyword {kw!r}",
                )
                self.assertTrue(
                    any(kw.lower() in row.lower() for row in matching_rows),
                    f"docs/CONCERNS.md table row for {cid} missing expected domain keyword {kw!r}",
                )

    def test_plans_md_numbered_sections_are_sequential(self):
        """Ensure top-level numbered sections (## 1. .. ## N.) in docs/PLANS.md have no skipped numbers."""
        plans_path = os.path.join(_REPO_ROOT, 'docs', 'PLANS.md')
        self.assertTrue(os.path.isfile(plans_path))
        with open(plans_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        nums = []
        for line in lines:
            m = re.match(r'^##\s+(\d+)\.\s+', line)
            if m:
                nums.append(int(m.group(1)))
        self.assertGreaterEqual(len(nums), 7, f"Expected >= 7 numbered sections in docs/PLANS.md, found {nums}")
        self.assertEqual(nums, list(range(1, len(nums) + 1)), f"Non-sequential section numbering in docs/PLANS.md: {nums}")

    def test_companion_addon_changelog_version_parity(self):
        """Ensure service.kanso, context.kanso, and service.subtitles.kanso addon.xml versions match changelog.txt top headers."""
        companions = ('service.kanso', 'context.kanso', 'service.subtitles.kanso')
        for aid in companions:
            xml_path = os.path.join(os.path.dirname(_REPO_ROOT), aid, 'addon.xml')
            chg_path = os.path.join(os.path.dirname(_REPO_ROOT), aid, 'changelog.txt')
            self.assertTrue(os.path.isfile(xml_path), f"Missing {xml_path}")
            self.assertTrue(os.path.isfile(chg_path), f"Missing {chg_path}")
            ver = ET.parse(xml_path).getroot().attrib.get('version', '').strip()
            self.assertTrue(ver, f"Missing version in {xml_path}")
            with open(chg_path, 'r', encoding='utf-8') as cf:
                first_line = cf.readline().strip()
            self.assertRegex(
                first_line,
                rf'^Changelog v{re.escape(ver)}\b',
                f"{aid}/changelog.txt top header '{first_line}' does not match addon.xml version v{ver}",
            )

    def test_docs_and_scripts_are_portable_no_local_paths_or_lan_ips(self):
        """Block workstation absolute paths, hardcoded RFC 1918 LAN IPs, and private-repo leaks in PRs."""
        oct_rx = r'(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)'
        patterns = (
            ('mnt_sharedroot', re.compile('/mnt/' + 'sharedroot')),
            ('home_user', re.compile('/ho' + r'me/[A-Za-z0-9._-]+/')),
            ('macos_users', re.compile('/Us' + r'ers/[A-Za-z0-9._-]+/')),
            ('win_users', re.compile('C:\\\\' + 'Us' + 'ers\\\\')),
            ('workstation_user', re.compile(r'\b' + 'llm' + r'user\b')),
            (
                'rfc1918_ip',
                re.compile(
                    rf'(?<![\d.])(?:10\.{oct_rx}\.{oct_rx}\.{oct_rx}'
                    rf'|192\.168\.{oct_rx}\.{oct_rx}'
                    rf'|172\.(?:1[6-9]|2\d|3[01])\.{oct_rx}\.{oct_rx})(?![\d.])'
                ),
            ),
            ('legacy_archive_path', re.compile('RPDevs-' + 'Builds/')),
            ('private_dev_repo', re.compile('pri' + r'vate[^\n]{0,40}development\.kanso', re.IGNORECASE)),
        )
        allow_pragma = '# portability-lint: ' + 'allow'

        targets = [
            os.path.join(_REPO_ROOT, 'AGENTS.md'),
            os.path.join(_REPO_ROOT, 'README.md'),
            os.path.join(_REPO_ROOT, 'changelog.txt'),
        ]
        targets += sorted(glob.glob(os.path.join(_REPO_ROOT, 'docs', '**', '*.md'), recursive=True))
        targets += sorted(glob.glob(os.path.join(_REPO_ROOT, '.agents', 'skills', '*', 'SKILL.md')))
        targets += sorted(glob.glob(os.path.join(_REPO_ROOT, 'scripts', '*.py')))

        scanned = 0
        violations = []
        for fpath in targets:
            if not os.path.isfile(fpath):
                continue
            scanned += 1
            rel = os.path.relpath(fpath, _REPO_ROOT)
            with open(fpath, 'r', encoding='utf-8', errors='replace') as fh:
                for lineno, line in enumerate(fh, 1):
                    if allow_pragma in line:
                        continue
                    for label, rx in patterns:
                        if rx.search(line):
                            violations.append(f"{rel}:{lineno} [{label}]")

        self.assertGreaterEqual(scanned, 20, f"Expected >= 20 docs/skills/scripts scanned, got {scanned}")
        self.assertEqual(violations, [], "Non-portable local paths or LAN IPs detected:\n  " + "\n  ".join(violations))

    def test_documented_architecture_fact_parity(self):
        """Verify stable structural facts (companion requires, curated pages, kanso_service leaves) match docs."""
        xml_path = os.path.join(_REPO_ROOT, 'addon.xml')
        agents_path = os.path.join(_REPO_ROOT, 'AGENTS.md')
        readme_path = os.path.join(_REPO_ROOT, 'README.md')
        arch_path = os.path.join(_REPO_ROOT, 'docs', 'ARCHITECTURE.md')

        root = ET.parse(xml_path).getroot()
        kanso_companions = sorted(
            imp.attrib['addon']
            for imp in root.findall('./requires/import')
            if 'kanso' in imp.attrib.get('addon', '')
        )
        self.assertGreaterEqual(len(kanso_companions), 5, f"Expected >= 5 Kanso companion imports, got {kanso_companions}")

        with open(agents_path, 'r', encoding='utf-8') as fh:
            agents_text = fh.read()
        with open(readme_path, 'r', encoding='utf-8') as fh:
            readme_text = fh.read()
        with open(arch_path, 'r', encoding='utf-8') as fh:
            arch_text = fh.read()

        for companion in kanso_companions:
            self.assertIn(companion, agents_text, f"Companion {companion!r} from addon.xml missing in AGENTS.md")
            self.assertIn(companion, readme_text, f"Companion {companion!r} from addon.xml missing in README.md")

        # Curated providers highlighted in README.md must be bridged via scraper_bridge (and exist in service.scraper.kanso)
        curated_pages = ('seadex', 'tsukihime')
        bridge_path = os.path.join(_REPO_ROOT, 'resources', 'lib', 'pages', 'scraper_bridge.py')
        with open(bridge_path, 'r', encoding='utf-8') as fh:
            bridge_text = fh.read()
        sibling_torrents = os.path.join(
            os.path.dirname(_REPO_ROOT), 'service.scraper.kanso', 'lib', 'kanso', 'sources_kanso', 'torrents'
        )
        checked_pages = 0
        for mod in curated_pages:
            self.assertIn(mod, readme_text.lower(), f"Curated provider {mod!r} missing from README.md")
            self.assertIn(f'{mod}_provider', bridge_text, f"Bridge adapter {mod}_provider missing in scraper_bridge.py")
            if os.path.isdir(sibling_torrents):
                self.assertTrue(
                    os.path.isfile(os.path.join(sibling_torrents, f'{mod}.py')),
                    f"Consolidated provider service.scraper.kanso/.../torrents/{mod}.py missing on disk",
                )
            checked_pages += 1
        self.assertEqual(checked_pages, len(curated_pages))

        # When sibling service.kanso checkout is present, verify every kanso_service leaf module is documented
        sibling_ks_dir = os.path.join(os.path.dirname(_REPO_ROOT), 'service.kanso', 'resources', 'lib', 'kanso_service')
        if os.path.isdir(sibling_ks_dir):
            leaf_modules = sorted(
                os.path.splitext(fn)[0]
                for fn in os.listdir(sibling_ks_dir)
                if fn.endswith('.py') and fn not in ('__init__.py', 'daemon.py')
            )
            self.assertGreaterEqual(len(leaf_modules), 10, f"Expected >= 10 kanso_service leaf modules, got {leaf_modules}")
            for leaf in leaf_modules:
                self.assertIn(
                    leaf,
                    arch_text,
                    f"service.kanso leaf module {leaf!r} missing from docs/ARCHITECTURE.md",
                )


if __name__ == '__main__':
    unittest.main()
