---
name: otaku-testing-and-qa
description: >-
  Authoring, refactoring, and triaging high-signal offline tests across all 6
  plugin.video.kanso quad-addon testing silos using the default pytest runner,
  pyproject.toml markers (lint, unit, integration, e2e, property, benchmark),
  quad-addon split suites (test_service_addon_split.py, test_subtitle_settings_split.py),
  dual Kodi 21/22 UI/settings behavior, coverage, qa_fast.py, and
  verify_all.py --fail-below 65.
---

# plugin.video.kanso Testing & QA Runbook

Run all commands from `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso`. Never detour scratch files to `/tmp/` when a project scratch directory is available, and never touch `10.13.0.16` during testing.

## 1. Default `pytest` Runner, `pyproject.toml` Markers, Fast Loop & Unified Gate
1. **Default `pytest` Runner & `pyproject.toml` Markers**:
   - `scripts/verify_all.py` defaults to `--runner pytest` (with `--runner unittest` fallback), configured by `pyproject.toml` (`minversion = "7.4"`, `addopts = "-ra --strict-markers --strict-config"`, strict `resources.*` `DeprecationWarning`/`ResourceWarning` errors).
   - Registered markers in `pyproject.toml`: **`lint`**, **`unit`**, **`integration`**, **`e2e`**, **`property`**, and **`benchmark`** (run subsets via `python3 -m pytest -m lint` or `python3 -m pytest -m "unit and not benchmark"`).
   - Verified `v6.11.0` baseline: **`1,412` pytest main tests** + **`140` E2E tests** via `scripts/e2e_v630_suite.py`; **`78.07%`** live function coverage (**`100%`** module coverage across `172` source files, `137` test files) against the `--fail-below 65` gate.
2. **Fast Incremental Developer QA (`scripts/qa_fast.py`)**:
   ```bash
   python3 scripts/qa_fast.py --tests tests/unit/<target_test>.py
   ```
3. **Full Opaque-Box E2E Suite (`scripts/e2e_v630_suite.py`)**:
   ```bash
   python3 scripts/e2e_v630_suite.py
   ```
   (Executes `suite_sp.py`, `suite_cr.py`, and `suite_nf.py` — `140` tests; every `test_*` method in `tests/e2e_v630/suite_*.py` must contain at least one `self.assert*` call directly in its AST body.)
4. **Unified Multi-Silo Gate (`--fail-below 65`) with Targeted Triage**:
   ```bash
   python3 scripts/verify_all.py --fail-below 65 --verbose
   ```
   On failure, re-run only the failing module with strict project warnings via `pytest` (or `-m unittest`):
   ```bash
   python3 -W default -W error::DeprecationWarning:resources -W error::ResourceWarning:resources \
     -m pytest tests/unit/<target_test>.py -v
   ```

## 2. Actionable Test Quality, Quad-Addon Split Suites & Negative-Path Quota (2:1 Minimum)
- **Zero false positives (`tests/lint/test_suite_quality.py`)**: Never write zero-assertion tests, tautologies (`assertTrue(True)`, `assertEqual(x, x)`), broad `except Exception: pass` inside `test_*`, `module_from_spec()` without `exec_module()`, or `assertIsNotNone`-only import checks.
- **Quad-Addon Split & Settings Contract Suites**:
  - `tests/unit/test_service_addon_split.py`: Guards `service.kanso` self-contained `kanso_service/migration.py` (zero plugin imports), `SERVICE_SETTING_SPECS` vs `service.kanso/resources/settings.xml` type parity, plain-text disk readiness check before `sys.path` mutation, resilient `_SettingsProxy` fallback, bidirectional `kanso.service_settings_epoch` invalidation, and dual-profile backup/reset.
  - `tests/unit/test_subtitle_settings_split.py`: Guards `service.subtitles.kanso` `v1.1.0+` on-disk schema readiness, pre-prune raw-XML migration, 3-way `control._settings_target` routing across all `522` settings (`431` plugin + `62` service + `29` subtitle) under `KodiProfile('22', strict_settings=True)`, `kanso.subtitle_settings_epoch` cache invalidation, and tri-profile `settings_manager` backup/reset.
  - `tests/unit/test_diagnostics_hub_and_analytics.py`, `test_changelog_dismissal.py`, `test_log_audit_fixes.py`: Guard `DiagnosticsHubDialog` (`diagnostics_hub.xml` under `KodiProfile('22', strict_skin_controls=True)`), hydrated cross-invoker `circuit_breaker.get_snapshot()` / `domains.get_failed_mirrors()`, live vs. cache-hit `scraper_analytics_v2`, 6-DB telemetry/integrity, `backup_settings`/`restore_settings` aliases, deferred `changelog.version`, and mid-upgrade `_import_plugin_modules()` retry + SWIG teardown.
  - `tests/lint/test_ast_integrity.py`: Enforces `test_zero_circular_addon_dependencies` (acyclic 4-addon manifest graph) and `test_kanso_service_leaf_modules_zero_plugin_imports` (zero `resources.*` / 3rd-party imports across all **10** `kanso_service` leaf modules).
- **2:1 Negative/Edge-to-Happy Quota for New Features (`NF-*`)**: For every happy-path test, include at least two negative/edge-case tests:
  - **Scrobble Queue Backoff (`NF-01`)**: Test `Retry-After` parsing/clamping, attempt increment on failed replay, and pruning after 5 attempts.
  - **Widget & Non-Otaku Item Safety (`NF-02`)**: Test `InfoTagVideo.getUniqueIDs()` (`mal`/`mal_id`) fallback AND empty/non-Otaku `videodb://` items returning `[]`.
  - **Mappings `.bak` Rollback (`NF-05`)**: Test corrupted live `mappings.db` recovery from `.bak` on failed sync download, plus SHA-256 mismatch rejection.
  - **Scraper-Only `episode_offset` & Migration Idempotency (`NF-06`)**: Test `episode_offset` altering `actionArgs['episode']` while leaving `canonical_episode` / scrobble callbacks untouched, `SettingsBackup` round-trip, and `SyncDatabase()` adding missing columns via `_ensure_column_migrations()` even when `SCHEMA_VERSION` matches.
  - **SDH Tag Preservation & Drift Confirmation (`NF-07`/`NF-08`)**: Test ASS `{\an8}` override preservation during SDH tag stripping and `watchlist_drift_auditor` dry-run mutation counts + cancelled `yesno_dialog` (`MockDialog.yesno_response = False`) preventing bulk writes.
- **Settings & WindowXML Tests**: Assert real consumer outcomes (`test_all_settings_outcomes.py`, never `set`→`get` echoes), wrap WindowXML tests in `KodiProfile('22', strict_skin_controls=True)`, keep all `strings.po` IDs inside `#30000`–`#30999`, and assert `xbmcgui.WindowXMLDialog.close` is called when testing modal close buttons/Back actions (subclasses calling `BaseWindow.close()` must never set `_win_closed = True` beforehand).
- **Scraper Hermetic `database.get` Caching**: When adding binge/episode caches to scrapers whose search helpers are tested by mocking `database.get` (e.g., `HiAnime._resolve_anime_id`), apply the cache in the outer orchestrator (`_scrape_mirror`) so `_resolve_anime_id` remains directly testable.
- **Non-vacuous linters (`tests/lint/*.py`)**: Always compute `_REPO_ROOT = os.path.dirname(os.path.dirname(_TEST_DIR))` and assert a minimum scanned-item floor.

## 3. References
- Architecture & 6-silo specification: [docs/TESTING.md](../../../docs/TESTING.md)
- Complete test inventory & expansion roadmap: [docs/TESTS.md](../../../docs/TESTS.md)
- Complete quad-addon feature catalog & integrations: [docs/FEATURES.md](../../../docs/FEATURES.md) & [docs/INTEGRATIONS.md](../../../docs/INTEGRATIONS.md)
- Unified gate JSON schema & CI/Release parity: [docs/AUTOMATION.md](../../../docs/AUTOMATION.md)
- Multi-agent 4-tier QA workflow: [docs/teamwork/TESTING_PROCESS.md](../../../docs/teamwork/TESTING_PROCESS.md)
