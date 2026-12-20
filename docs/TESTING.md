# plugin.video.kanso Testing Architecture & Quality Standards

plugin.video.kanso uses a **6-silo testing architecture** designed so every test produces an actionable signal (catching real regressions, schema drift, SWIG errors, or user-visible defects) rather than inflating test counts with placeholder checks. For the complete **1,485 `test_*` AST definition** inventory (`1,412` `pytest` main tests + `140` E2E tests), per-file breakdown across all 4 add-ons (`172/172` files), live function coverage (`78.07%` at `v6.11.0`), and expansion roadmap, see [TESTS.md](TESTS.md).

---

## 1. The 6 Testing Silos

| Silo | Location / Command | What It Enforces |
|---|---|---|
| **1. Static & Syntax** | `ruff check --select E9,F63,F7,F82,F811,F405,F541` + `compileall` | Zero syntax errors, undefined names, star-import ambiguities (`F405`), shadowed redefinitions (`F811`), or dead f-strings (`F541`) across all 4 add-ons, `tests/`, and `scripts/`. |
| **2. AST, Quality & Doc Lints** | `tests/lint/` (`test_ast_integrity.py` [`28`], `test_suite_quality.py` [`5`], `test_docs_and_customizations.py` [`9`], `test_function_coverage.py` [`5`] — `47` total) | Mechanical enforcement of `AGENTS.md` invariants (including quad-addon DAG & `kanso_service` 10-leaf isolation), anti-placeholder test quality rules, rule/skill/doc drift checks, and dynamic 100% module import coverage. |
| **3. Behavioral Unit Matrix** | `tests/unit/` (`1,307` AST defs across `119` files) | Dual Kodi 21/22 compatibility (`KodiProfile`), exhaustive **522-setting** consumer-outcome checks (`431` plugin + `62` service + `29` subtitle in `test_all_settings_outcomes.py`), WindowXML/skin/route behavior (`test_end_user_ui_and_routes.py`, `test_coverage_core_ui.py`), scrapers, debrid, 8 subtitle providers, `v6.3.0`–`v6.11.0` regressions (`test_ws1_to_ws5_sprint_features.py`, `test_release_group_pinning.py`, `test_native_anime_subtitle_providers.py`, `test_kodi22_piers_integrations.py`, `test_service_addon_split.py`, `test_subtitle_settings_split.py`, `test_subtitle_timing_and_delay_persistence.py`, `test_log_audit_fixes.py`, `test_changelog_dismissal.py`, `test_diagnostics_hub_and_analytics.py`), and 576-title scoring regression (`test_top100_hermetic_regression.py`). |
| **4. End-to-End Integration & Opaque Suite** | `tests/integration/` (`13` defs) & `tests/e2e_v630/` (`scripts/e2e_v630_suite.py`) | Cross-subsystem offline user journeys + **140** opaque-box E2E tests (`suite_cr.py`: `72`, `suite_sp.py`: `24`, `suite_nf.py`: `24`, plus `20` inherited `test_v630_wave3_features`). Minimum **2:1 negative/edge-to-happy test ratio** required for all `NF-*` features. |
| **5. Coverage Gate** | `scripts/audit_function_coverage.py --fail-below 95` (+ opt-in `scripts/audit_branch_coverage.py` / `verify_all.py --branch-cov`) | 100% source module import coverage across all 4 add-ons (`182/182` files: `167` plugin + `13` service + `1` subtitle + `1` context) and `>= 95%` live-traced function coverage (`sys.monitoring` / `sys.settrace`; **`100.00%`** across `2,519` functions / `1,725` public), plus opt-in `pytest-cov --cov-branch` line & branch coverage baseline (**`76.65%`** line / **`63.15%`** branch across `179` tracked files; Critical Tier **`76.69%`** line / **`62.96%`** branch). |
| **6. Headless Real Kodi 21/22** | `scripts/test_kodi_installs.py` / `kodi-env headless 22` | Real Flatpak Kodi 21.3 (Omega) & 22.0-RC2 (Piers) execution under Xvfb across all 4 add-ons (`plugin.video.kanso`, `service.kanso`, `context.kanso`, and `service.subtitles.kanso`), verifying `522/522` settings, `10/10` menus (`tools_menu` = 12 items), and `10/10` modals (including `diagnostics_hub.xml`) with zero-tolerance `kodi.log` audits. |

Run Tier-1 fast incremental QA or the full Silos 1–5 gate anywhere via:
```bash
python3 scripts/qa_fast.py
python3 scripts/e2e_v630_suite.py
python3 scripts/verify_all.py --fail-below 95
python3 scripts/audit_branch_coverage.py --top 25
```

For strictly read-only post-release production telemetry verification on live Kodi test device (`$KANSO_LOG_HOST`), use `python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md` (see [TESTING_PROCESS.md](teamwork/TESTING_PROCESS.md)).

---

## 2. Anti-Placeholder Quality Standards (`tests/lint/test_suite_quality.py`)

To prevent false-positive tests from masking bugs as the suite scales past 1,000 tests, `tests/lint/test_suite_quality.py` **fails CI immediately** on:
- **Zero-assertion tests**: Every `test_*` method must execute at least one concrete assertion.
- **Tautologies**: `assertTrue(True)`, `assertTrue(... or True)`, `assertFalse(False)`, `assertEqual(x, x)`.
- **Swallowed failures**: `except Exception: pass` or bare `except: pass` inside `test_*` methods (which silently catch `AssertionError` and crashes).
- **Unexecuted module specs**: `importlib.util.module_from_spec(...)` without `exec_module(...)`.
- **Import-only placeholders**: Tests whose only assertions are `assertIsNotNone(<var>)`.

### Writing High-Signal Tests
- **Settings tests**: Never just `control.setBool(k, True); assertTrue(control.getBool(k))`. Always invoke the real production consumer (`sortSources`, `WatchlistPlayer`, `domains.get_domain`, `database.SQL` PRAGMA query, `subtitles.get_subtitles_settings`, `SourceSelect.populate_sources`, etc.) and assert the observable behavior change.
- **UI / WindowXML tests**: Wrap dialog tests in `KodiProfile('22', strict_skin_controls=True)` so missing XML control IDs raise `RuntimeError`. Rely on the base `onInit`/`onAction`/`onClick`/`onFocus` hooks on `MockWindowXMLDialog` in `tests/conftest.py` for realistic `super()` dispatch, assert concrete window properties/list items, verify Back actions (`[9, 10, 92, 216]`), and verify `onClick` single-dispatch.
- **2:1 Negative/Edge-to-Happy Quota**: Every new `NF-*` feature must ship at least two negative/edge tests for each happy-path test (covering corruption rollback, HTTP 429 `Retry-After` pruning, dialog cancellation, non-Otaku `videodb://` safety, and `episode_offset` scrobble isolation).
- **Non-Vacuous Linters (`tests/lint/*.py`)**: Files inside `tests/lint/` sit two levels below repo root — always compute `_REPO_ROOT = os.path.dirname(os.path.dirname(_TEST_DIR))` (never a single `..`) and assert a minimum scanned-item floor (e.g., `assertGreaterEqual(scanned, 90)`) so a path bug can never pass silently on 0 files.
- **Project warnings-as-errors**: `verify_all.py` and `audit_function_coverage.py` execute the main suite (`1,412` `pytest` tests by default via `--runner pytest`, or `--runner unittest` fallback) under `-W error::DeprecationWarning:resources -W error::ResourceWarning:resources`, turning any warning emitted by `plugin.video.kanso` into a hard failure.

- **Metadata DB integration (`tests/unit/test_metadata_db_integration.py`)**: Builds hermetic `anime_mappings.db` + `anime_metadata.db` fixtures to verify `get_metadata_db_info()`, `get_offline_anime_metadata()`, row enrichment, `get_unique_ids()` extended IDs, and dual-DB daily sync.
- **Pytest, Property-Based Fuzzing (`hypothesis`), Time-Travel (`freezegun`) & Benchmarks (`pytest-benchmark`)**: Configured via [`pyproject.toml`](../pyproject.toml) (tracking coverage across all 4 add-ons) and [`requirements-dev.txt`](../requirements-dev.txt). Both `scripts/verify_all.py` and `scripts/audit_function_coverage.py` default to `--runner pytest` (falling back cleanly to `--runner unittest` when `pytest` is absent or explicitly requested). Reusable fixtures in `tests/conftest.py` (`kodi_profile`, `kodi22_strict`, `isolated_window_props`, `reset_kodi_settings`) and directory markers (`pytest -m lint`, `-m unit`, `-m integration`, `-m e2e`, `-m property`, `-m benchmark`, or `pytest -n auto --dist loadfile`) are supported out of the box (see [`tests/unit/test_pytest_property_and_time_invariants.py`](../tests/unit/test_pytest_property_and_time_invariants.py)).
