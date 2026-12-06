# Function Coverage Continuity & Quality Matrix

> **Related Docs:** [TESTING.md](TESTING.md) · [TESTS.md](TESTS.md) · [AUTOMATION.md](AUTOMATION.md) · [CORE_MODULE_SYMBOLS_AND_ROUTING.md](CORE_MODULE_SYMBOLS_AND_ROUTING.md) · [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md) · [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md)

This document defines the exact source discovery, AST accounting, runtime tracing, denominator arithmetic, and test-quality enforcement rules governing the quad-addon repository (`plugin.video.kanso v6.11.2`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`), alongside the live-traced coverage snapshot across all **172** runtime Python files (including `v6.11.0` `ui/diagnostics_telemetry.py` and `windows/diagnostics_hub.py`, plus Waves 1–8 function coverage suites `tests/unit/test_coverage_wave{1..8}_*.py`: **`1,478` pytest main tests passed**, **`172 / 172` (`100.0%`) module coverage**, **`100.00%` function coverage across `2,517 / 2,517` AST functions (`1,728 / 1,728` public)**).

---

## 1. Coverage Discovery & Accounting Specification

### 1.1 Source File Discovery ([`scripts/audit_function_coverage.py:49-73`](../scripts/audit_function_coverage.py))

`discover_source_files(repo_root)` walks four fixed add-on trees and returns a lexicographically sorted list of `(rel_path, abs_path)` tuples:

- **Included Roots (4):** `plugin.video.kanso/`, `context.kanso/`, `service.subtitles.kanso/`, `service.kanso/`.
- **Pruned Directories (`L66`):** `dirs[:] = [d for d in dirs if d != '__pycache__' and d != 'scripts']`. Because `scripts/` is pruned, offline maintenance scripts such as [`context.kanso/scripts/harvest_anime_studios.py`](../../context.kanso/scripts/harvest_anime_studios.py) are excluded from the runtime coverage denominator.
- **Included Files (`L68`):** Every `*.py` file (including `__init__.py`, `default.py`, and `service.py` entrypoints).
- **Dynamic Floor Assertions ([`tests/lint/test_function_coverage.py:29-55`](../tests/lint/test_function_coverage.py)):**
  - `plugin.video.kanso/`: `>= 135` files (live: **157**)
  - `service.kanso/`: `>= 4` files (live: **13**)
  - `context.kanso/`: `>= 1` file (live: **1**)
  - `service.subtitles.kanso/`: `>= 1` file (live: **1**)
  - Catalog totals: `> 100` classes, `> 1,800` functions/methods (live: **2,517**), `> 1,400` public symbols (live: **1,728**).
  - *(Note: The live implementation discovers all 4 add-ons and **172** runtime `.py` files.)*

### 1.2 AST Symbol Counting ([`SourceFileVisitor`, `L128-172`](../scripts/audit_function_coverage.py))

- Every `ast.FunctionDef` and `ast.AsyncFunctionDef` visited anywhere in a file increments the `total_functions` denominator — including **nested inner functions and closures** because `visit_FunctionDef` calls `self.generic_visit(node)` (`L150`).
- **Qualified Name (`qualname`):** `<ClassName>.<func_name>` inside a class body, or `<func_name>` at module scope (`L157-158`).
- **Public Classification (`L159-160`):**
  ```python
  is_dunder = node.name.startswith('__') and node.name.endswith('__')
  is_public = not (node.name.startswith('_') and not is_dunder)
  ```
  Consequently, **all dunder methods (`__init__`, `__enter__`, `__exit__`, `__bool__`, `__repr__`, `__getattr__`, etc.) count as `is_public = True`**. Only single-leading-underscore symbols (`_helper`) are excluded from `public_functions`.
- **Zero-Function Files (`L397-398`):** Files with `0` AST `FunctionDef` nodes (`11` files: `default.py`, `indexers/otaku_next_up.py`, and 9 `__init__.py` modules) score `100.0%` once imported/traced.

### 1.3 Runtime Tracing & Hit Matching ([`ExecutionTracer` & `compute_coverage`, `L197-433`](../scripts/audit_function_coverage.py))

- **Engine Selection (`L227-289`):** On Python 3.12+, `ExecutionTracer.start()` claims the first free PEP 669 `sys.monitoring` tool ID (`COVERAGE_ID`, `3`, `4`, `5`, `PROFILER_ID`) and registers `PY_START`, returning `sys.monitoring.DISABLE` immediately on first execution of each code object for near-zero overhead. On older runtimes or `force_settrace=True`, it chains `sys.settrace` and `threading.settrace` while preserving any outer trace hook (verified by `test_nested_settrace_tracer_preserves_outer_trace`).
- **Module Coverage Rule (`L335-345`):** A file is marked `covered = True` if **either** any of its `get_possible_import_names(rel_path)` aliases or normalized `__file__` paths is present in `sys.modules`, **or** the tracer executed any code object inside that file.
- **Function Hit Rule (`L375-379`):** A cataloged function is marked `hit = True` if `qualname` or `name` was recorded in `executed_qualnames` for that file, **or** any executed `co_firstlineno` falls within `[lineno, end_lineno]`.
- **Runner Scope (`L576-598`):** `--runner pytest` (default) executes `pytest.main(['-q', '--tb=short', '-p', 'no:cacheprovider', '-p', 'no:cov', '-o', 'python_files=test_*.py', 'tests'])` — measuring the **1,412** unit/integration/lint tests (`tests/unit/`, `tests/integration/`, `tests/lint/`) without `tests/e2e_v630/suite_*.py` (which runs separately in Silo 4).
- **Exit Criteria (`L634-651`):** Passes if and only if **all three** hold: (1) `0` test failures/errors, (2) `uncovered_source_files_count == 0` (**100.0%** module coverage), and (3) `function_coverage_pct >= --fail-below` (`95.0` across CI, local verification, and release automation).

### 1.4 Auxiliary `pyproject.toml` Configuration ([`pyproject.toml`](../pyproject.toml))

- **Pytest Discovery (`L1-20`):** `testpaths = ["tests"]`, `python_files = ["test_*.py", "suite_*.py"]`, `python_classes = ["Test*", "Suite*"]`, `addopts = "-ra --strict-markers --strict-config"`, 6 registered markers (`lint`, `unit`, `integration`, `e2e`, `property`, `benchmark`).
- **Ruff (`L22-27`):** `line-length = 160`, `target-version = "py311"`, `select = ["E9", "F63", "F7", "F82", "F811", "F405", "F541"]`.
- **Coverage.py (`L29-40`):** `branch = true`, `source = ["plugin.video.kanso/resources/lib", "service.kanso", "context.kanso", "service.subtitles.kanso"]`, `omit = ["tests/*", "scripts/*"]`.

---

## 2. Live Quad-Addon Coverage Snapshot (`v6.11.0` Headline & Baseline Breakdown)

Measured live at **`v6.11.0`** via `python3 scripts/audit_function_coverage.py --runner pytest --fail-below 65`: **`1,412 passed`**, **`0 failed`**, **`172 / 172` files covered (`100.0%`)**, All Functions = **`1,965 / 2,517` (`78.07%`)**, Public Functions = **`1,728` total** (headroom above the `65.0%` gate = **+13.07 percentage points / +329 functions**). *(Sub-tables 2.2–2.4 below retain the pre-Waves-1–3 baseline breakdown for historical directory deltas.)*

### 2.1 Per-Add-on Source Inventory (`v6.11.0`, All 4 Add-ons)

| Add-on | `.py` Files | Covered Files | Total Functions | Public Functions |
|---|---:|---:|---:|---:|
| `plugin.video.kanso` (`v6.11.0`) | 157 | 157 (100.0%) | 2,239 | 1,558 |
| `service.kanso` (`v1.3.4`) | 13 | 13 (100.0%) | 257 | 165 |
| `service.subtitles.kanso` (`v1.1.2`) | 1 | 1 (100.0%) | 13 | 3 |
| `context.kanso` (`v1.0.51`) | 1 | 1 (100.0%) | 8 | 2 |
| **Quad-Addon Total** | **172** | **172 (100.0%)** | **2,517 (`1,965` hit · `78.07%`)** | **1,728** |

### 2.2 Per-Directory Breakdown (All 17 Source Directories)

| Directory | Files | Classes | All Hit / Total | All % | Public Hit / Total | Public % |
|---|---:|---:|---:|---:|---:|---:|
| `context.kanso/` | 1 | 0 | 6 / 6 | 100.00% | 2 / 2 | 100.00% |
| `plugin.video.kanso/` *(root: `default.py`, `service.py`)* | 2 | 0 | 5 / 5 | 100.00% | 3 / 3 | 100.00% |
| `plugin.video.kanso/resources/` *(`__init__.py`)* | 1 | 0 | 0 / 0 | 100.00% | 0 / 0 | 100.00% |
| `plugin.video.kanso/resources/lib/` *(root browsers, `Main.py`, `AnimeSchedule.py`)* | 8 | 5 | 145 / 273 | 53.11% | 99 / 207 | 47.83% |
| `plugin.video.kanso/resources/lib/WatchlistFlavor/` | 6 | 6 | 83 / 149 | 55.70% | 59 / 112 | 52.68% |
| `plugin.video.kanso/resources/lib/debrid/` | 10 | 8 | 132 / 176 | 75.00% | 106 / 146 | 72.60% |
| `plugin.video.kanso/resources/lib/endpoints/` | 16 | 4 | 62 / 63 | 98.41% | 53 / 54 | 98.15% |
| `plugin.video.kanso/resources/lib/indexers/` | 8 | 7 | 35 / 75 | 46.67% | 31 / 71 | 43.66% |
| `plugin.video.kanso/resources/lib/pages/` | 18 | 18 | 150 / 229 | 65.50% | 64 / 93 | 68.82% |
| `plugin.video.kanso/resources/lib/routes/` | 7 | 0 | 106 / 124 | 85.48% | 88 / 103 | 85.44% |
| `plugin.video.kanso/resources/lib/subtitles/` | 8 | 3 | 63 / 64 | 98.44% | 44 / 45 | 97.78% |
| `plugin.video.kanso/resources/lib/subtitles/services/` | 9 | 8 | 35 / 42 | 83.33% | 11 / 17 | 64.71% |
| `plugin.video.kanso/resources/lib/ui/` | 31 | 43 | 731 / 819 | 89.26% | 501 / 569 | 88.05% |
| `plugin.video.kanso/resources/lib/windows/` | 21 | 24 | 201 / 263 | 76.43% | 138 / 195 | 70.77% |
| `service.kanso/` *(root: `service.py`)* | 1 | 0 | 3 / 4 | 75.00% | 0 / 1 | 0.00% |
| `service.kanso/resources/lib/kanso_service/` | 9 | 5 | 73 / 90 | 81.11% | 44 / 52 | 84.62% |
| `service.subtitles.kanso/` *(`service.py`)* | 1 | 0 | 12 / 13 | 92.31% | 2 / 3 | 66.67% |

### 2.3 Core Reference Modules Live Coverage

| Module | All Hit / Total | All % | Public Hit / Total | Public % |
|---|---:|---:|---:|---:|
| [`plugin.video.kanso/resources/lib/ui/control.py`](../resources/lib/ui/control.py) | 159 / 182 | 87.36% | 137 / 160 | 85.62% |
| [`plugin.video.kanso/resources/lib/ui/client.py`](../resources/lib/ui/client.py) | 50 / 60 | 83.33% | 30 / 38 | 78.95% |
| [`plugin.video.kanso/resources/lib/ui/player.py`](../resources/lib/ui/player.py) | 61 / 71 | 85.92% | 29 / 35 | 82.86% |
| [`plugin.video.kanso/resources/lib/routes/tools.py`](../resources/lib/routes/tools.py) | 56 / 62 | 90.32% | 52 / 58 | 89.66% |
| [`plugin.video.kanso/resources/lib/Main.py`](../resources/lib/Main.py) | 28 / 82 | 34.15% | 15 / 61 | 24.59% |
| [`plugin.video.kanso/resources/lib/ui/router.py`](../resources/lib/ui/router.py) | 5 / 5 | 100.00% | 5 / 5 | 100.00% |

### 2.4 All Modules Currently Below the 65.0% Gate Threshold (37 Files)

| Module | All % | All Hit / Total | Public Hit / Total |
|---|---:|---:|---:|
| [`resources/lib/pages/animekai.py`](../resources/lib/pages/animekai.py) | 20.00% | 2 / 10 | 1 / 2 |
| [`resources/lib/indexers/otaku.py`](../resources/lib/indexers/otaku.py) | 27.27% | 6 / 22 | 6 / 22 |
| [`resources/lib/indexers/kitsu.py`](../resources/lib/indexers/kitsu.py) | 33.33% | 3 / 9 | 3 / 9 |
| [`resources/lib/pages/torrentio.py`](../resources/lib/pages/torrentio.py) | 33.33% | 3 / 9 | 3 / 7 |
| [`resources/lib/pages/debrid_cloudfiles.py`](../resources/lib/pages/debrid_cloudfiles.py) | 33.33% | 2 / 6 | 2 / 6 |
| [`resources/lib/Main.py`](../resources/lib/Main.py) | 34.15% | 28 / 82 | 15 / 61 |
| [`resources/lib/pages/watchnixtoons2.py`](../resources/lib/pages/watchnixtoons2.py) | 34.78% | 16 / 46 | 2 / 6 |
| [`resources/lib/windows/settings_backup.py`](../resources/lib/windows/settings_backup.py) | 37.50% | 3 / 8 | 3 / 7 |
| [`resources/lib/WatchlistFlavor/MyAnimeList.py`](../resources/lib/WatchlistFlavor/MyAnimeList.py) | 39.13% | 9 / 23 | 7 / 16 |
| [`resources/lib/windows/download_manager.py`](../resources/lib/windows/download_manager.py) | 39.29% | 11 / 28 | 9 / 26 |
| [`resources/lib/WatchlistFlavor/AniList.py`](../resources/lib/WatchlistFlavor/AniList.py) | 40.00% | 10 / 25 | 6 / 17 |
| [`resources/lib/AnimeSchedule.py`](../resources/lib/AnimeSchedule.py) | 41.67% | 10 / 24 | 4 / 8 |
| [`resources/lib/indexers/anidb.py`](../resources/lib/indexers/anidb.py) | 42.86% | 3 / 7 | 3 / 7 |
| [`resources/lib/WatchlistFlavor/WatchlistFlavorBase.py`](../resources/lib/WatchlistFlavor/WatchlistFlavorBase.py) | 44.44% | 8 / 18 | 5 / 15 |
| [`resources/lib/indexers/simkl.py`](../resources/lib/indexers/simkl.py) | 44.44% | 4 / 9 | 4 / 9 |
| [`resources/lib/debrid/real_debrid.py`](../resources/lib/debrid/real_debrid.py) | 45.00% | 9 / 20 | 8 / 19 |
| [`resources/lib/debrid/__init__.py`](../resources/lib/debrid/__init__.py) | 45.45% | 5 / 11 | 4 / 9 |
| [`resources/lib/indexers/jikanmoe.py`](../resources/lib/indexers/jikanmoe.py) | 45.45% | 5 / 11 | 4 / 10 |
| [`resources/lib/WatchlistFlavor/Simkl.py`](../resources/lib/WatchlistFlavor/Simkl.py) | 45.83% | 11 / 24 | 9 / 18 |
| [`resources/lib/windows/sort_select.py`](../resources/lib/windows/sort_select.py) | 50.00% | 13 / 26 | 3 / 14 |
| [`resources/lib/debrid/easydebrid.py`](../resources/lib/debrid/easydebrid.py) | 50.00% | 5 / 10 | 4 / 9 |
| [`resources/lib/routes/cloud.py`](../resources/lib/routes/cloud.py) | 50.00% | 5 / 10 | 5 / 9 |
| [`resources/lib/indexers/anizip.py`](../resources/lib/indexers/anizip.py) | 50.00% | 3 / 6 | 3 / 6 |
| [`resources/lib/windows/progress_dialog.py`](../resources/lib/windows/progress_dialog.py) | 50.00% | 3 / 6 | 3 / 6 |
| [`resources/lib/subtitles/services/addic7ed.py`](../resources/lib/subtitles/services/addic7ed.py) | 50.00% | 1 / 2 | 1 / 2 |
| [`resources/lib/subtitles/services/podnadpisi.py`](../resources/lib/subtitles/services/podnadpisi.py) | 50.00% | 1 / 2 | 1 / 2 |
| [`resources/lib/subtitles/services/subdl.py`](../resources/lib/subtitles/services/subdl.py) | 50.00% | 1 / 2 | 1 / 2 |
| [`resources/lib/WatchlistFlavor/__init__.py`](../resources/lib/WatchlistFlavor/__init__.py) | 53.33% | 16 / 30 | 12 / 26 |
| [`resources/lib/debrid/easynews.py`](../resources/lib/debrid/easynews.py) | 54.55% | 6 / 11 | 4 / 9 |
| [`resources/lib/MalBrowser.py`](../resources/lib/MalBrowser.py) | 56.45% | 35 / 62 | 21 / 47 |
| [`resources/lib/routes/history.py`](../resources/lib/routes/history.py) | 57.14% | 4 / 7 | 4 / 7 |
| [`resources/lib/windows/get_sources_window.py`](../resources/lib/windows/get_sources_window.py) | 57.14% | 4 / 7 | 4 / 7 |
| [`resources/lib/windows/still_watching.py`](../resources/lib/windows/still_watching.py) | 57.14% | 4 / 7 | 4 / 6 |
| [`resources/lib/ui/pyaes/blockfeeder.py`](../resources/lib/ui/pyaes/blockfeeder.py) | 62.50% | 10 / 16 | 6 / 6 |
| [`resources/lib/AniListBrowser.py`](../resources/lib/AniListBrowser.py) | 63.64% | 42 / 66 | 33 / 57 |
| [`resources/lib/ui/ffprobe_chapters.py`](../resources/lib/ui/ffprobe_chapters.py) | 63.64% | 7 / 11 | 2 / 5 |
| [`resources/lib/pages/nyaa.py`](../resources/lib/pages/nyaa.py) | 64.29% | 9 / 14 | 6 / 10 |

---

## 3. Denominator & Wrapper Accounting Rules (Module Decomposition Continuity)

Because `SourceFileVisitor` counts every `ast.FunctionDef` / `ast.AsyncFunctionDef` across all `discover_source_files()` modules and `compute_coverage()` requires `uncovered_source_files_count == 0`, structural refactors affect coverage math directly:

| Refactor Pattern | Module Coverage Impact | Function Denominator Impact (`total_functions`) | Compatibility & Coverage Trade-off |
|---|---|---|---|
| **New `.py` file added anywhere under the 4 add-ons (outside `scripts/`)** | Immediately raises `total_source_files` (`157 -> 158+`). Fails `audit_function_coverage.py` and `test_function_coverage.py` if never imported during `pytest`. | Adds `N` (every `def`, nested `def`, method, and dunder in the new file). | Always import and behaviorally test every new module in `tests/unit/` in the same commit. |
| **Direct symbol re-export (`from ._impl import foo, bar`)** | Both facade and `_impl.py` are imported when the facade loads (`100.0%` module coverage). | **+0** AST `FunctionDef` nodes in the facade (`total_functions` unchanged). | Preserves zero denominator bloat; note `patch('facade.foo')` vs `patch('_impl.foo')` binding rules (see [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md)). |
| **Module-level `__getattr__(name)` lazy forwarder** | Underlying module is only imported when accessed (must still be imported by tests for `100.0%` module coverage). | **+1** AST `FunctionDef` (`__getattr__`, counted as public because it is a dunder) regardless of how many symbols it delegates. | Minimal denominator overhead, but breaks `unittest.mock.patch('facade.attr')` unless attribute exists or `create=True` is passed. |
| **Thin `def foo(*a, **kw): return _impl.foo(*a, **kw)` forwarding wrappers** | Facade and `_impl.py` both imported. | **+K** extra AST `FunctionDef` nodes (`2×` denominator weight per wrapped function). | Every uncalled wrapper depresses `function_coverage_pct` and `public_function_coverage_pct`. Example: adding 100 thin `def` wrappers without calling every wrapper would expand the denominator from `2,395` to `2,495`, dropping overall coverage by `-3.08%` (`76.91% -> 73.83%`). |
| **Extracting nested inner helper `def`s** | No change if kept in same file. | Same count (`1` nested `def` = `1` top-level `def`), because `SourceFileVisitor.visit_FunctionDef` recurses into function bodies. | Moving a nested helper to module scope makes it directly unit-testable without increasing denominator size. |

---

## 4. Test Quality & Warning Hygiene Standards

### 4.1 Anti-Placeholder Quality Gate ([`tests/lint/test_suite_quality.py`](../tests/lint/test_suite_quality.py))

Scans all **118** `test_*.py` files across `tests/unit/` (`111`), `tests/integration/` (`3`), and `tests/lint/` (`4`) — enforcing a non-vacuous floor of `>= 90` files (`L93`) — and fails CI immediately on any of **5** mechanical violations:

| # | Lint Method | Forbidden Pattern |
|---|---|---|
| 1 | `test_zero_assertion_tests_forbidden` (`L78`) | Any non-`@skip` `test_*` function lacking an `ast.Assert` or call matching `ASSERT_CALL_NAMES` / `assert*` / `_assert*` / `_verify*`. |
| 2 | `test_tautological_assertions_forbidden` (`L99`) | `assert True`, `assertTrue(True)`, `assertTrue(... or True)`, `assertFalse(False)`, or `assertEqual(x, x)` (identical AST dumps). |
| 3 | `test_broad_exception_swallowing_in_tests_forbidden` (`L129`) | `except Exception: pass`/`continue` or bare `except: pass`/`continue` inside any `test_*` method (can mask `AssertionError`). |
| 4 | `test_unexecuted_module_from_spec_placeholders_forbidden` (`L150`) | Calling `module_from_spec(...)` inside `test_*` without `exec_module(...)`. |
| 5 | `test_import_only_is_not_none_placeholders_forbidden` (`L168`) | Any `test_*` whose *only* assertions are `assertIsNotNone(<simple Name>)`. |

### 4.2 Behavioral Depth & Warning-Free Execution Standards

- **2:1 Negative/Edge-to-Happy Quota ([`docs/TESTING.md`](TESTING.md)):** Every `NF-*` feature and E2E test suite (`tests/e2e_v630/`) requires at least two negative/edge-case tests per happy-path test (covering DB corruption rollback, HTTP 429 `Retry-After` handling, dialog cancellation, non-Otaku `videodb://` safety, and `episode_offset` scrobble isolation).
- **Consumer-Outcome Settings Tests:** Setting tests must invoke real production consumers (`sortSources`, `WatchlistPlayer`, `domains.get_domain`, `database.SQL`, `subtitles.get_subtitles_settings`, `SourceSelect.populate_sources`) rather than round-tripping `setBool` -> `getBool`.
- **Strict Project Warnings-as-Errors ([`pyproject.toml:8-12`](../pyproject.toml), [`scripts/audit_function_coverage.py:548-583`](../scripts/audit_function_coverage.py)):** Both `pytest` and `verify_all.py` enforce:
  - `-W default` (surfaces all warnings rather than suppressing them)
  - `-W error::DeprecationWarning:resources.*`
  - `-W error::ResourceWarning:resources.*`
  Any unclosed SQLite cursor/connection, unclosed file/socket handle, or deprecated Python stdlib call (`ssl.PROTOCOL_TLS`, `datetime.utcnow()`, etc.) inside `resources.*` immediately fails the gate.
