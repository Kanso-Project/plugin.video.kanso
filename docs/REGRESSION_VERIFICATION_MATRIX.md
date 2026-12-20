# Regression Verification Matrix & Linter Coupling Reference

> **Related Docs:** [TESTING.md](TESTING.md) · [TESTS.md](TESTS.md) · [AUTOMATION.md](AUTOMATION.md) · [CONCERNS.md](CONCERNS.md) · [FUNCTION_COVERAGE_CONTINUITY_MATRIX.md](FUNCTION_COVERAGE_CONTINUITY_MATRIX.md) · [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md) · [KODI_SWIG_AND_UI_STANDARDS.md](KODI_SWIG_AND_UI_STANDARDS.md) · [TRANSITIVE_IMPORT_MATRIX.md](TRANSITIVE_IMPORT_MATRIX.md)

This document maps every subsystem of the quad-addon suite (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`) to exact commands and pass criteria across all 6 QA silos, enumerates every file path, regex, and allowlist coupled to the **37** AST & doc-drift linters, and codifies the `reuselanguageinvoker`, 32-bit ARM memory, daemon shutdown, and repository parity gates.

---

## 1. Subsystem-to-6-Silo Verification Matrix

| Subsystem | Silo 1/2 Fast Gate (`qa_fast.py`) | Silo 3 Targeted `pytest` Suites (`tests/unit/` + `tests/integration/`) | Silo 4 Opaque E2E (`scripts/e2e_v630_suite.py`) | Silo 5 Full Coverage Gate | Silo 6 Real Kodi 21/22 & Read-Only ONN Audit |
|---|---|---|---|---|---|
| **1. Core UI, SWIG Proxies, Settings & `control.py`** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_cpython_invoker_lifecycle.py tests/unit/test_kodi_21_22_dual_compat.py tests/unit/test_all_settings_outcomes.py tests/unit/test_settings_schema_and_code_references.py tests/unit/test_coverage_core_ui.py tests/unit/test_ui_core_engine.py` | `python3 scripts/e2e_v630_suite.py --tier 1` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` |
| **2. HTTP Client, TLS, WAF/FlareSolverr & `ConnectivityGate`** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_database_and_client.py tests/unit/test_flaresolverr_and_scraper_remediations.py tests/unit/test_performance_and_circuit_breaker.py tests/unit/test_domains.py tests/unit/test_ws1_to_ws5_sprint_features.py` | `python3 scripts/e2e_v630_suite.py --feature CR-04 --feature CR-05` | `python3 scripts/verify_all.py --fail-below 95` | `python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md` *(read-only GET; tracks `C-14`)* |
| **3. Playback, `WatchlistPlayer`, Failover, Chapters & Skip** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_chapter_extractor.py tests/unit/test_chapter_and_window_cleanup.py tests/unit/test_animeskip.py tests/unit/test_introdb.py tests/unit/test_still_watching_and_preresolve.py tests/unit/test_v640_features.py tests/unit/test_log_audit_fixes.py tests/integration/test_resolvers_and_routes.py` | `python3 scripts/e2e_v630_suite.py --tier 2` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 22 --mode hermetic` + read-only ONN audit *(tracks `C-34`)* |
| **4. `WindowXML` Dialogs, `1080i` Skins & Focus Dispatch** | `python3 scripts/qa_fast.py` *(runs all 4 skin XML lints)* | `pytest tests/unit/test_windowxml_event_dispatch.py tests/unit/test_windows_dialogs.py tests/unit/test_diagnostics_hub_and_analytics.py tests/unit/test_changelog_dismissal.py tests/unit/test_clear_cache_dialog.py tests/unit/test_menu_order.py tests/unit/test_settings_manager.py tests/unit/test_release_group_pinning.py tests/unit/test_c34_c35_regressions.py` | `python3 scripts/e2e_v630_suite.py --feature SP-01 --feature SP-02` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` + read-only ONN audit *(tracks `C-06`, `C-35`)* |
| **5. Routes, `Main.py`, Browsers, Watchlists & Indexers** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_settings_routes_audit.py tests/unit/test_end_user_ui_and_routes.py tests/unit/test_routes_and_indexers.py tests/unit/test_browsers_mal_and_otaku_coverage.py tests/unit/test_watchlist_flavors.py tests/unit/test_watchlist_paging.py tests/unit/test_multipage_sorting.py tests/integration/test_end_to_end_user_journeys.py` | `python3 scripts/e2e_v630_suite.py --tier 3` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` |
| **6. Scrapers, Title Scoring, `sortSources` & 7 Debrid Providers** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_centralized_title_scoring.py tests/unit/test_scraper_candidate_scoring.py tests/unit/test_top100_hermetic_regression.py tests/unit/test_scrapers_all.py tests/unit/test_debrid_providers_deep_coverage.py tests/unit/test_debrid_resolvers.py tests/unit/test_embed_extractor_and_context_xml_coverage.py` | `python3 scripts/e2e_v630_suite.py --tier 4` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 22 --mode live --fs-url http://127.0.0.1:8191/v1` *(opt-in live)* |
| **7. SQLite WAL Pools, Mapping DB & Metadata DB** | `python3 scripts/qa_fast.py` | `pytest tests/unit/test_database_and_client.py tests/unit/test_mapping_db_integration.py tests/unit/test_metadata_db_integration.py tests/unit/test_atomic_and_security.py tests/integration/test_full_system_lifecycle.py` | `python3 scripts/e2e_v630_suite.py --feature CR-01 --feature CR-02` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` |
| **8. `service.kanso` Daemon, Memory Guard & Standby** | `python3 scripts/qa_fast.py` *(checks leaf zero-plugin imports & DAG)* | `pytest tests/unit/test_service_addon_split.py tests/unit/test_kodi22_piers_integrations.py tests/unit/test_menu_auto_refresh.py tests/unit/test_resource_and_stability.py tests/unit/test_security_and_memory.py` | `python3 scripts/e2e_v630_suite.py --feature SP-03 --feature NF-16` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` + read-only ONN audit *(tracks `C-37`, `C-38`)* |
| **9. `service.subtitles.kanso` & `context.kanso`** | `python3 scripts/qa_fast.py` *(checks studio logo uniqueness & version parity)* | `pytest tests/unit/test_subtitle_service_and_auto_download.py tests/unit/test_subtitle_settings_split.py tests/unit/test_subtitle_timing_and_delay_persistence.py tests/unit/test_native_anime_subtitle_providers.py tests/unit/test_context_menu_and_actions.py tests/unit/test_anime_studio_resources.py` | `python3 scripts/e2e_v630_suite.py --feature NF-12 --feature NF-13` | `python3 scripts/verify_all.py --fail-below 95` | `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` + read-only ONN audit *(tracks `C-11`)* |

**Universal Pass Criteria Across Silos:**
- **Silo 1 (`ruff` + `compileall`):** `0` errors across `E9,F63,F7,F82,F811,F405,F541` on all 4 add-ons + `tests/` + `scripts/`.
- **Silo 2 (`tests/lint/`):** `47/47` lint tests passing (`28` AST + `9` doc/customization + `5` coverage + `5` suite quality).
- **Silo 3/5 (`verify_all.py --fail-below 95`):** `0` failures, `0` errors, `0` `resources.*` `DeprecationWarning`/`ResourceWarning`, `100.0%` module coverage (`172/172`), `>= 65.0%` live function coverage (**`78.07%`** at `v6.11.0` across `1,412` pytest main tests).
- **Silo 4 (`e2e_v630_suite.py`):** `140/140` opaque-box E2E tests passing (`72` `suite_cr` + `24` `suite_sp` + `24` `suite_nf` + `20` `test_v630_wave3_features`).
- **Silo 6 (`test_kodi_installs.py` / `audit_onn_logs.py`):** Zero fatal `EXCEPTION Thrown`, `SyntaxError`, `ImportError`, `TypeError` (SWIG), or `APP CRASH(NATIVE)` in `kodi.log`; ONN auditing is **strictly read-only HTTP GET** (`--concerns docs/CONCERNS.md --timeout 10.0`).

---

## 2. Complete AST & Doc Linter File-Path Dependency Inventory

Every test in [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py) and [`tests/lint/test_docs_and_customizations.py`](../tests/lint/test_docs_and_customizations.py) is listed below with its exact scanned paths, allowlists, and regex patterns so file moves or renames never silently break CI.

### 2.1 [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py) (All 28 Tests)

`_iter_addon_py_files(include_context=True)` (`L35-52`) walks all 4 add-ons (`plugin.video.kanso`, `service.kanso`, `context.kanso`, `service.subtitles.kanso`), skipping `__pycache__` and `/scripts/`.

| # | Test Method (Line) | Exact Coupled Paths / Allowlists / Regexes |
|---|---|---|
| 1 | `test_all_python_files_pass_ast_parse` (`L218`) | All 4 add-ons via `_iter_addon_py_files()`; floor `> 50` parsed files (`172` live). |
| 2 | `test_zero_bare_excepts` (`L223`) | All 172 files: forbids `ast.ExceptHandler` with `type is None`. |
| 3 | `test_zero_raw_pickle_loads_outside_database` (`L233`) | All 172 files; **allowlist:** `f.endswith('database.py')`. Forbids `pickle.loads(...)`. |
| 4 | `test_zero_unauthorized_pickle_imports` (`L248`) | All 172 files; **allowlist:** `f.endswith('database.py')`. Forbids `import pickle` / `from pickle import ...`. |
| 5 | `test_all_threads_marked_daemon` (`L265`) | All 172 files: every `Thread(...)` / `*.Thread(...)` call must pass `daemon=` keyword. |
| 6 | `test_zero_untimed_urlopen_calls` (`L285`) | All 172 files: every `urlopen(...)` / `*.urlopen(...)` call must pass `timeout=` keyword or `>= 3` positional args. |
| 7 | `test_zero_unsafe_datapath_concatenations` (`L306`) | All 172 files: forbids `control.dataPath + ...` (`ast.BinOp(ast.Add)`). |
| 8 | `test_zero_unchecked_standalone_wait_for_abort` (`L319`) | All 172 files: forbids standalone `ast.Expr` calling `waitForAbort(...)` or `wait_for_abort(...)`. |
| 9 | `test_zero_mutable_default_arguments` (`L331`) | All 172 files: forbids `[]`, `{}`, `set()`, `list()`, `dict()` as function/method default values. |
| 10 | `test_zero_legacy_python2_super_calls` (`L343`) | All 172 files: forbids `super(...)` with any positional or keyword args. |
| 11 | `test_zero_raw_print_calls` (`L355`) | All 172 files: forbids `print(...)` and `builtins.print(...)`. |
| 12 | `test_zero_direct_json_loads_outside_control` (`L367`) | All 172 files; **allowlist:** `plugin.video.kanso/resources/lib/ui/control.py` and `service.kanso/resources/lib/kanso_service/safe_json.py`. Forbids `json.loads(...)` / `from json import loads`. |
| 13 | `test_kanso_service_leaf_modules_zero_plugin_imports` (`L382`) | **All 10 leaf modules under `service.kanso/resources/lib/kanso_service/`:** `migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`. Forbids any `resources.*` / `kanso.rpdev` import AND any 3rd-party `script.module.*` import. |
| 14 | `test_zero_bs4_css_selectors_requiring_soupsieve` (`L402`) | All 172 files: forbids `.select_one(...)` anywhere and `.select(...)` in any file importing `bs4`. |
| 15 | `test_ast_guardrail_detectors_catch_synthetic_violations` (`L414`) | In-memory AST self-test exercising all 7 detector helpers (including `_find_mutating_audit_calls`). |
| 16 | `test_audit_onn_logs_strictly_read_only` (`L451`) | **Exact file:** `development.kanso/scripts/audit_onn_logs.py` (when present locally). Forbids imports `{'subprocess', 'paramiko', 'shutil', 'ftplib', 'telnetlib', 'pty'}`, `os.{system,popen,spawn*,exec*,fork*}`, `method in {'POST','PUT','DELETE','PATCH'}`, `adb` command literals, and untimed `urlopen()`. |
| 17 | `test_zero_repo_root_test_leak_artifacts` (`L475`) | Repo root: forbids `<repo>/special:` and `<repo>/MagicMock` directories; verifies `mock_xbmcvfs.translatePath('special://temp/') == TEST_TEMP_DIR`. |
| 18 | `test_all_skin_xmls_valid_etree` (`L487`) | `plugin.video.kanso/resources/skins/Default/1080i/*.xml`; floor `>= 35` XMLs (`43` live). |
| 19 | `test_skin_xml_defaultcontrol_references` (`L499`) | `1080i/*.xml`: every integer `<defaultcontrol>` must exist in `<control id="...">` or `<param name="id">`. |
| 20 | `test_default_skin_xml_navigation_targets_exist` (`L517`) | `1080i/*.xml` (`>= 35`): every numeric `<onup>`, `<ondown>`, `<onleft>`, `<onright>`, `<pagecontrol>`, `<defaultcontrol>` must exist; forbids duplicate/non-numeric control IDs and `<font>null</font>`. |
| 21 | `test_skin_xml_bbcode_integrity` (`L563`) | `1080i/*.xml`: regex `r'\[COLOR[a-zA-Z]'` (missing space) and balanced `[COLOR]`/`[/COLOR]`, `[UPPERCASE]`, `[LOWERCASE]`, `[B]`, `[I]`. |
| 22 | `test_zero_deprecated_ssl_protocol_constants` (`L585`) | All 172 files: forbids `{'PROTOCOL_TLS', 'PROTOCOL_TLSv1', 'PROTOCOL_TLSv1_1', 'PROTOCOL_TLSv1_2', 'PROTOCOL_SSLv23'}`. |
| 23 | `test_zero_deprecated_listitem_setinfo_calls` (`L597`) | All 172 files: forbids `.setInfo(...)` method calls. |
| 24 | `test_zero_int_timeout_truncation_in_client_py` (`L623`) | **Both HTTP client files:** `plugin.video.kanso/resources/lib/ui/client.py` AND `service.kanso/resources/lib/kanso_service/http_client.py`: forbids `int(<var>)` where `'timeout' in var.lower()`. |
| 25 | `test_zero_circular_addon_dependencies` (`L626`) | All `*/addon.xml` (`>= 4`): DFS cycle check + enforces `service.kanso` and `service.subtitles.kanso` have **0** intra-Otaku `<requires>` dependencies. |
| 26 | `test_zero_case_insensitive_asset_collisions_and_oversized_pngs` (`L671`) | All 4 add-on dirs: zero case-insensitive filename collisions per dir; every add-on must have valid PNG-magic `poster.png` (`< 350 KB`) and `icon.png` (`< 150 KB`). |
| 27 | `test_studio_logos_zero_slug_or_sha256_duplicates` (`L700`) | `context.kanso/resources/images/studios/{coloured,white}/`: `>= 450` files (`494` live), identical filenames between `coloured` & `white`, zero NFKD alphanumeric-slug (`[^a-z0-9]`) or SHA-256 duplicates. |
| 28 | `test_c36_indirect_and_template_setting_keys_resolve_in_settings_xml` (`L731`) | All 3 `settings.xml` manifests (`>= 520` IDs; `522` live = `431 + 62 + 29`) + `plugin` & `service` Python files: resolves 19 f-string template domains (`name`/`flavor`/`prefix`/`embed`, floor `>= 40` resolved keys) against declared `<setting id="...">`. |

### 2.2 [`tests/lint/test_docs_and_customizations.py`](../tests/lint/test_docs_and_customizations.py) (All 9 Tests)

| # | Test Method (Line) | Exact Coupled Paths, Regexes & Thresholds |
|---|---|---|
| 1 | `test_agents_md_within_24kb_context_budget` (`L67`) | [`AGENTS.md`](../AGENTS.md): soft `UserWarning` at `>= 19,500` bytes; hard failure at `>= 22,000` bytes (current live size: **19,038 bytes**). |
| 2 | `test_project_skills_have_valid_frontmatter` (`L83`) | `.agents/skills/*/SKILL.md` (`>= 3` skills; `4` live): YAML `---\n...\n---\n`, `name == folder_name`, regex `r'^[a-z0-9-]+$'`, `len(description) >= 25`. |
| 3 | `test_markdown_relative_links_resolve` (`L97`) | `README.md`, `AGENTS.md`, `CHANGEREPORT.md`, `docs/*.md`, `docs/teamwork/**/*.md`, `.agents/skills/*/SKILL.md` (floor `>= 15` files). Strips fenced code blocks, extracts links via `r'(?<!!)\[[^\]]+\]\(([^)]+)\)'`, ignores `http(s)://`, `mailto:`, `#`, `file://`, `plugin://`, and verifies `os.path.exists(resolved)` (NOTE: in CI clean clones, links MUST target git-tracked files only!). |
| 4 | `test_news_txt_dividers_fit_textviewer_width` (`L132`) | [`plugin.video.kanso/news.txt`](../news.txt): lines consisting solely of `=`/`-` must have length `<= 32` chars (live max: **32**). |
| 5 | `test_concerns_md_has_valid_review_cursor` (`L143`) | [`docs/CONCERNS.md`](CONCERNS.md): must match both primary `Last line reviewed` timestamp (`YYYY-MM-DD HH:MM:SS[.mmm]`) and same-session `r'\*\*Next review offset\*\*\s*\|\s*\*\*(\d+)\*\*'` (`>= 0`). |
| 6 | `test_coverage_fail_below_threshold_parity_across_ci_scripts_and_docs` (`L152`) | Regex `r'--fail-below["\',=\s]+(\d+(?:\.\d+)?)'` must exist and equal **`65.0`** across all **9** files listed in Section 4. |
| 7 | `test_concern_patterns_in_audit_onn_logs_align_with_concerns_md` (`L178`) | Cross-checks all **8** `CONCERN_PATTERNS` keys (`C-06`, `C-11`, `C-14`, `C-34`, `C-35`, `C-36`, `C-37`, `C-38`) in `development.kanso/scripts/audit_onn_logs.py` (when present locally) against table rows in [`docs/CONCERNS.md`](CONCERNS.md) + domain keywords (`CHANGE_LOG`, `subtitle parser`, `peer(56)`, `resolve_silent`, `wlf_auth`). |
| 8 | `test_plans_md_numbered_sections_are_sequential` (`L208`) | [`docs/PLANS.md`](PLANS.md): top-level `^##\s+(\d+)\.\s+` headings (`>= 7`) must be strictly `1..N` with zero skipped numbers. |
| 9 | `test_companion_addon_changelog_version_parity` (`L222`) | `service.kanso`, `context.kanso`, `service.subtitles.kanso`: line 1 of `changelog.txt` must match `^Changelog v<addon.xml version>\b`. |

---

## 3. `reuselanguageinvoker`, 32-Bit ARM Memory & Daemon Shutdown Checklist

### 3.1 `reuselanguageinvoker` Session Hygiene (`plugin.video.kanso`)
- [ ] Every directory route invocation enters via [`default.py:27`](../default.py) -> `control.init_session()` (resets `_directory_ended`, syncs service & subtitle settings epochs, updates `HANDLE`) and exits via `finally: control.cleanup()` (`default.py:95-96`).
- [ ] `control.release_kodi_proxies()` (`control.py:1831-1837`) resets all **12** SWIG proxy caches (`progressDialog`, `homeWindow`, `playerWindow`, `playList`, `ADDON`, `CONTEXT_ADDON`, `SERVICE_ADDON`, `SUBTITLE_ADDON`, `settings`, `service_settings`, `subtitle_settings`, `monitor`) so zero static SWIG wrappers outlive the invocation.
- [ ] Every modal `WindowXMLDialog` is disposed via `del dlg` inside `try...finally` after `doModal()`, and `BaseWindow.cleanup_all()` runs on exit (`control.py:1854`).
- [ ] No payload `> 65,536` bytes is written to `Window(10000)` (`_WindowProxy.setProperty` enforces the 64 KB ceiling at `control.py:301`).

### 3.2 32-Bit Android ARM Memory Watermark Guard (`C-37`, [`control.py:1482-1645`](../resources/lib/ui/control.py))
- [ ] `is_32bit_process()` checks `sys.maxsize <= 2**32`; `get_process_memory_mb()` parses Linux `/proc/self/status` `VmRSS` and `VmSize`.
- [ ] **Standard (`<= 2,500 MB` RAM) 32-bit guards:** Default `general.memory_watermark_mb = 900.0 MB` RSS, `_32BIT_VMSIZE_GUARD_MB = 2,600.0 MB` VmSize.
- [ ] **Auto-scaled (`> 2,500 MB` RAM, e.g., ONN 4K Pro 2,912 MB) 32-bit guards (`control.py:1567-1571`):** When user retains the `900` MB default, RSS watermark scales to **`1,152.0 MB`** and VmSize guard scales to **`3,400.0 MB`**.
- [ ] **Trigger action (`rss_mb >= watermark_mb` or `vmsize_mb >= vmsize_guard_mb`):** Sets `Window(10000)` `kanso.memory_pressure = 'true'` and `kanso.memory_concurrency_limit = '1'`, throttles `multipage_worker.set_memory_pressure(True, max_workers=1)`, runs `clean_memory()`, and calls `_trim_native_heap()` (glibc `malloc_trim(0)` / Android Bionic `mallopt(-101, 0)`).
- [ ] **Hysteresis recovery (`control.py:1622-1640`):** Clears pressure properties and restores worker concurrency only once **both** `rss_mb < 0.85 * watermark_mb` and `vmsize_mb < 0.85 * vmsize_guard_mb`.

### 3.3 `service.kanso` Startup Registration & Deterministic `< 2s` Shutdown
- [ ] **AddonManager Upgrade Registration Wait ([`service.kanso/service.py:33-109`](../../service.kanso/service.py)):** `_wait_for_compatible_plugin(monitor, max_wait_s=30.0)` polls `_locate_otaku_plugin_path(require_registered=True)` with `if monitor.waitForAbort(1.0): return None` so upgrades never race Kodi's AddonManager registration.
- [ ] **Zero-Lag Abort Loops ([`kanso_service/daemon.py:466-695`](../../service.kanso/resources/lib/kanso_service/daemon.py)):** Every sleep loop checks `monitor.abortRequested()`, `_stop_event.is_set()`, and the boolean return value of `waitForAbort(...)`; standby throttling checks `control.is_device_in_standby()` (`daemon.py:501,749`).
- [ ] **Deterministic Shutdown Teardown ([`daemon.py:704-723`](../../service.kanso/resources/lib/kanso_service/daemon.py) `_shutdown_cleanup()`):**
  1. `multipage_worker.stop()` -> `multipage_worker.join(timeout=1.0)`
  2. `database.checkpoint_databases(truncate=False)` (passive WAL checkpoint)
  3. `database.close_all_connections()`
  4. `control.release_kodi_proxies()` (releases all 12 SWIG proxies before Kodi's 5-second `CScriptInvocationManager` kill window).

---

## 4. Repository Size & Threshold Parity Rules

| Guardrail | Current Live Value | Enforced Threshold | Enforcement Source |
|---|---:|---:|---|
| `AGENTS.md` context-budget size | **19,038 bytes** | `< 19,500 B` soft warn / `< 22,000 B` hard fail | `test_docs_and_customizations.py:67-81` |
| `plugin.video.kanso/news.txt` divider width | **32 chars** | `<= 32 chars` (`=` / `-` lines) | `test_docs_and_customizations.py:132-141` |
| Add-on root `poster.png` / `icon.png` sizes (all 4 add-ons) | `< 350 KB` / `< 150 KB` | `< 350 KB` poster / `< 150 KB` icon + PNG magic | `test_ast_integrity.py:687-696` |
| `docs/CONCERNS.md` review cursor | **`2026-12-01 16:15:05.874`** / **`159023`** | Valid timestamp + non-negative offset | `test_docs_and_customizations.py:143-155` |
| Companion `addon.xml` <-> `changelog.txt` version parity | `1.3.4` / `1.0.51` / `1.1.2` | Exact line-1 `Changelog v<ver>` match | `test_docs_and_customizations.py:222-238` |
| **Coverage `--fail-below 95` threshold parity (all 9 files)** | **`65`** in 9/9 files | Exact `65.0` across every file below | `test_docs_and_customizations.py:152-176` |

**Exact 9 Files Enforced for `--fail-below 95` Parity (`test_docs_and_customizations.py:154-164`):**
1. [`README.md`](../README.md)
2. [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)
3. [`.github/workflows/release.yml`](../.github/workflows/release.yml)
4. [`scripts/release_addon.py`](../scripts/release_addon.py)
5. [`scripts/verify_all.py`](../scripts/verify_all.py)
6. [`AGENTS.md`](../AGENTS.md)
7. [`docs/ARCHITECTURE.md`](ARCHITECTURE.md)
8. [`docs/TESTING.md`](TESTING.md)
9. [`docs/AUTOMATION.md`](AUTOMATION.md)
