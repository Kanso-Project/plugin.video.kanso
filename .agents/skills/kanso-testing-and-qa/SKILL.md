---
name: kanso-testing-and-qa
description: >-
  Authoring, refactoring, and triaging high-signal offline tests across all
  plugin.video.kanso testing silos using parallel pytest-xdist (--workers auto,
  PEP 669 sharded coverage), pyproject.toml markers (lint, unit, integration, e2e,
  property, benchmark), dual Kodi 21/22 UI/settings behavior, worker-isolation
  invariants, qa_fast.py, e2e_v630_suite.py, and verify_all.py --fail-below 95.
---

# plugin.video.kanso Testing & QA Runbook

Run all commands from `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso`. Never detour scratch files to `/tmp/` when a project scratch directory is available, and never touch `10.13.0.16` during testing.

## 1. Parallel `pytest-xdist` Runner, Markers, Fast Loop & Unified Gate
1. **Default Parallel `pytest` Runner & `pyproject.toml` Markers**:
   - `scripts/verify_all.py` defaults to `--runner pytest` (`--workers auto` via `pytest-xdist` with `--benchmark-disable`), configured by `pyproject.toml` (`minversion = "7.4"`, `addopts = "-ra --strict-markers --strict-config"`, strict `resources.*` `DeprecationWarning`/`ResourceWarning` errors).
   - PEP 669 coverage sharding (`KANSO_COV_SHARD_DIR`) traces each xdist worker independently and merges executed functions/modules via `set.union()` in `scripts/audit_function_coverage.py`. Lint tests share parsed ASTs via `tests/lint/_ast_cache.py`.
   - Registered markers in `pyproject.toml`: **`lint`**, **`unit`**, **`integration`**, **`e2e`**, **`property`**, and **`benchmark`** (run subsets via `python3 -m pytest -m lint` or `python3 -m pytest -m "unit and not benchmark"`).
   - Current verified baseline: **`1,666` pytest main tests** + **`140` E2E tests** via `scripts/e2e_v630_suite.py`; **`99.6%`** live function coverage (**`100.0%`** module coverage across `191` source files) against the **`--fail-below 95`** gate (~72s local / ~47s CI `verify` + ~77s parallel CI `e2e` = ~81s CI wall-clock).
2. **Fast Incremental Developer QA (`scripts/qa_fast.py`)**:
   ```bash
   python3 scripts/qa_fast.py --tests tests/unit/<target_test>.py
   ```
3. **Full Opaque-Box E2E Suite (`scripts/e2e_v630_suite.py`)**:
   ```bash
   python3 scripts/e2e_v630_suite.py
   ```
   (Executes `suite_sp.py`, `suite_cr.py`, and `suite_nf.py` — `140` tests; every `test_*` method in `tests/e2e_v630/suite_*.py` must contain at least one `self.assert*` call directly in its AST body.)
4. **Unified Multi-Silo Gate (`--fail-below 95`) with Targeted Triage**:
   ```bash
   python3 scripts/verify_all.py --fail-below 95 --verbose
   ```
   On failure, reproduce standalone AND under 4 workers (matching GitHub Actions `ubuntu-latest` 4-vCPU sharding):
   ```bash
   python3 -W default -W error::DeprecationWarning:resources -W error::ResourceWarning:resources \
     -m pytest tests/unit/<target_test>.py -v
   python3 scripts/audit_function_coverage.py --fail-below 95 --workers 4
   ```

## 2. Parallel `pytest-xdist` Worker-Isolation Checklist
Because tests shard dynamically across parallel worker processes (`gw0..gwN`), **never rely on another test file having run first in the same process**:
1. **Realistic `tests/conftest.py` Kodi Stubs**: Keep mock return values faithful to Kodi C++ contracts (e.g., `xbmc.getSupportedMedia('video')` must return pipe-delimited video extensions `.mkv|.mp4|...`, never `'video'`).
2. **Reset Shared `Window(10000)` Properties**: Any test writing transient `homeWindow`/`playerWindow` flags (e.g., `kanso.embed_sub_signs_only`, `kanso.embed_sub_has_full_dialog`, `kanso.dns_gate_until`, `kanso.memory_*`) must either use the `isolated_window_props` fixture or register cleanup in `_reset_transient_connectivity_gate` in `tests/conftest.py`.
3. **Match Multi-Arg Signatures in Mocks**: Always write `control.getBool` mock lambdas as `lambda k, default=False: ...` (or `lambda k, *a, **kw: ...`), never 1-arg `lambda k: ...`.
4. **Never Mock Out Table Initialization Before Queries**: Do not patch out `database._init_cache_table` before calling `database.get()` — a fresh xdist worker has an empty SQLite sandbox and will fail with `no such table: cache`.
5. **Pre-Push 4-Worker Check**: Run `python3 scripts/verify_all.py --fail-below 95` (or `audit_function_coverage.py --fail-below 95 --workers 4`) before pushing so sharding leaks are caught locally.

## 3. Actionable Test Quality, Split-Addon Contracts & Negative-Path Quota (2:1 Minimum)
- **Zero false positives (`tests/lint/test_suite_quality.py`)**: Never write zero-assertion tests, tautologies (`assertTrue(True)`, `assertEqual(x, x)`), broad `except Exception: pass` inside `test_*`, `module_from_spec()` without `exec_module()`, or `assertIsNotNone`-only import checks.
- **Split-Addon & Settings Contract Suites**:
  - `tests/unit/test_service_addon_split.py`, `test_subtitle_settings_split.py`, `test_scraper_addon_split.py`: Guard acyclic addon manifests, 4-way `SettingsRouter` routing, `kanso.{service,subtitle,scraper}_settings_epoch` invalidation, and `KodiProfile('22', strict_settings=True)` compliance.
  - `tests/lint/test_ast_integrity.py` & `tests/lint/test_docs_and_customizations.py`: Enforce zero circular dependencies, zero plugin imports in `kanso_service` leaf modules, `AGENTS.md` `< 19,500` B soft / `< 22,000` B hard cap, `--fail-below 95` parity, skill frontmatter, and relative Markdown links.
- **2:1 Negative/Edge-to-Happy Quota for New Features (`NF-*`)**: For every happy-path test, include at least two negative/edge-case tests (e.g., backoff/retry exhaustion, corrupted DB rollback, cancelled dialogs, empty/malformed payloads, uncached-source toggle disabled, AutoWidget pure-anime leaf lists).
- **Settings & WindowXML Tests**: Assert real consumer outcomes (`test_all_settings_outcomes.py`, never `set`->`get` echoes), wrap WindowXML tests in `KodiProfile('22', strict_skin_controls=True)`, keep all `strings.po` IDs inside `#30000`–`#30999`, and assert `xbmcgui.WindowXMLDialog.close` is called on modal dismissal.
- **Scraper Hermetic `database.get` Caching**: Apply binge/episode caches in the outer orchestrator (`_scrape_mirror`) so helper methods (`_resolve_anime_id`) remain directly testable.
- **Non-vacuous linters (`tests/lint/*.py`)**: Always compute `_REPO_ROOT = os.path.dirname(os.path.dirname(_TEST_DIR))` and assert a minimum scanned-item floor.

## 4. References
- Architecture & 6-silo specification: [docs/TESTING.md](../../../docs/TESTING.md)
- Complete test inventory & expansion roadmap: [docs/TESTS.md](../../../docs/TESTS.md)
- Complete quad-addon feature catalog & integrations: [docs/FEATURES.md](../../../docs/FEATURES.md) & [docs/INTEGRATIONS.md](../../../docs/INTEGRATIONS.md)
- Unified gate JSON schema & CI/Release parity: [docs/AUTOMATION.md](../../../docs/AUTOMATION.md)
- Multi-agent 4-tier QA workflow: [docs/teamwork/TESTING_PROCESS.md](../../../docs/teamwork/TESTING_PROCESS.md)
