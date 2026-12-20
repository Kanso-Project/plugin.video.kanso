# plugin.video.kanso Comprehensive Test Suite Inventory & Expansion Guide

Complete audit and reference map of the **plugin.video.kanso** test suite across `tests/lint/`, `tests/unit/`, `tests/integration/`, and `tests/e2e_v630/` — executing **`1,478` `pytest` main tests + `140` `e2e_v630_suite.py` tests**, broken down across all **4 add-ons** (`172` source files, `2,517` functions / `1,728` public) with **`100.00%` (`2,517 / 2,517`)** live function coverage (`--fail-below 95`).

> **Related Docs:** [TESTING.md](TESTING.md) (6-silo rules & how to write tests) · [AUTOMATION.md](AUTOMATION.md) (CI/CD & `verify_all.py`) · [FEATURES.md](FEATURES.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [AGENTS.md](../AGENTS.md)

---

## 1. Suite Executive Summary & Verification Matrix

| Gate / Runner | Command | Scope & What It Executes | Runtime / Threshold |
|---|---|---|---|
| **Fast QA Gate** | `python3 scripts/qa_fast.py` (or `pytest -m lint`) | Ruff (`E9,F63,F7,F82,F811,F405,F541`), `compileall`, `tests/lint/` (`47` tests: `test_ast_integrity` [`28`], `test_docs_and_customizations` [`9`], `test_function_coverage` [`5`], `test_suite_quality` [`5`]) | ~22s; zero warnings/errors |
| **Unified Full Gate** | `python3 scripts/verify_all.py --fail-below 95` | Ruff, `compileall`, all `tests/lint/` + `tests/unit/` + `tests/integration/` (**`1,478` `pytest` main tests** via `--runner pytest` default / `--runner unittest` fallback) + single-pass PEP 669 `unittest+cov` function coverage | ~160s; `>= 95.0%` (**`100.00%` live**) |
| **Pytest Direct & Parallel** | `pytest -q` / `pytest -n auto --dist loadfile` | All `test_*.py` + `suite_*.py` (filterable by `-m "lint\|unit\|integration\|e2e\|property\|benchmark"`) | Multi-core via `pytest-xdist` |
| **Opaque E2E Suite** | `python3 scripts/e2e_v630_suite.py` (or `pytest -m e2e`) | `tests/e2e_v630/` (**`140` runtime tests**: `suite_cr.py` [`72`], `suite_sp.py` [`24`], `suite_nf.py` [`22` AST defs / `24` runtime], plus `20` inherited `test_v630_wave3_features`) | ~86s; strict offline harness |
| **Coverage Audit** | `python3 scripts/audit_function_coverage.py --fail-below 95` | Live-traced function & module coverage across all **4 add-ons** (`172` source files, `2,517` functions / `1,728` public) | `100.0%` files (`172/172`), **`100.00%` functions (`2,517/2,517`)** |
| **Headless Real Kodi** | `python3 scripts/test_kodi_installs.py` | Flatpak Kodi 21.3 & 22.0-RC2 under `xvfb-run` across all 4 add-ons (`522/522` settings, `10/10` menus, `10/10` modals incl. `diagnostics_hub.xml`) + `scripts/kodi_e2e_mock_server.py` | Manual / local E2E verification |
| **ONN Log Audit** | `python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md` | Read-only `<device-ip>` Kodi log pattern, quad-addon version & concern regression check | Read-only HTTP `/tail` |

### Offline Mock & Harness Layer (`tests/`)

- **`tests/conftest.py`**: Blocks live network sockets, stubs `xbmc`, `xbmcaddon`, `xbmcgui` (`MockWindowXMLDialog` with `onInit`/`onAction`/`onClick`/`onFocus` lifecycle), `xbmcplugin`, and `xbmcvfs`, auto-tags `pytest` items with `lint`/`unit`/`integration`/`e2e` markers, and provides reusable `@pytest.fixture` helpers (`kodi_profile`, `kodi22_strict`, `isolated_window_props`, `reset_kodi_settings`).
- **`tests/unit/test_pytest_property_and_time_invariants.py`** (`8`): Property-based fuzzing (`hypothesis` / `@pytest.mark.parametrize` for `isolate_show_title`, `score_title_candidate`, `domains.join_url`, 64KB UTF-8 window property ceiling, and `1.03` PAL subtitle rescaling monotonicity), deterministic time-travel tests (`freezegun` across `AdaptiveCircuitBreaker` `300s -> 900s -> 3600s -> HALF_OPEN -> CLOSED`), and hot-path micro-benchmarks (`pytest-benchmark`).
- **`tests/kodi_profile.py`**: Dual-version `KodiProfile('21'|'22', strict_skin_controls=True)` simulating Kodi 21 (`MockInfoTagVideo21`, ISO 639-2 `jpn`/`eng`, empty chapters) and Kodi 22 (`MockInfoTagVideo22`, strict SWIG non-null contracts, BCP 47 `ja`/`en`, `Player.GetChapters`), plus real `settings.xml` and 43-template 1080i skin XML control validation.
- **`tests/e2e_v630/e2e_helpers.py`**: `E2EHermeticEnv` (isolated temp `userdata`, SQLite DBs, `KodiProfile`) and `E2EMockServer` (local HTTP server for scraper/debrid/subtitle/mappings E2E journeys).

---

## 2. Cross-Addon Lint & Quality Gate (`tests/lint/` — 47 `test_*` defs)

Enforces invariants across all **4 add-ons** (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, and `context.kanso`):

| File | `test_*` | Enforced Invariants |
|---|---|---|
| `tests/lint/test_ast_integrity.py` | `28` | Zero circular `<requires>/<import>` dependencies across all **4 add-ons**, **`kanso_service` 10-leaf-module zero-plugin-import isolation** (`migration`, `metrics`, `safe_json`, `connectivity`, `circuit_breaker`, `sqlite_pool`, `vfs`, `settings_proxy`, `http_client`, `sync`), zero `soupsieve` (`.select`/`.select_one`), `PROTOCOL_TLS_CLIENT` enforcement, zero Python 3.13/3.14 removed stdlib imports, `C-36` indirect/template `settings.xml` parity, 43-template 1080i skin XML `<defaultcontrol>`/nav-ID/BBCode integrity, studio logo slug/SHA-256 deduplication, `WindowXML` disposal, `super().__init__()` |
| `tests/lint/test_docs_and_customizations.py` | `9` | `AGENTS.md` `< 22,000` bytes (soft warning `< 19,500` B), `.agents/skills/*/SKILL.md` YAML frontmatter, relative Markdown link resolution across `README.md`/`docs/*.md`, `news.txt` `<= 32`-char dividers, `CONCERNS.md` timestamp + integer cursor & `CONCERN_PATTERNS` parity, sequential `PLANS.md` sections, `--fail-below 95` parity, companion `addon.xml` ↔ `changelog.txt` version parity |
| `tests/lint/test_function_coverage.py` | `5` | Dynamic 100% module import coverage across all **4 add-ons** (`172/172` `.py` files via `discover_source_files`), ensuring no orphan/untested source file escapes tracking |
| `tests/lint/test_suite_quality.py` | `5` | Anti-placeholder gate: forbids zero-assertion tests, tautologies, `except Exception: pass` in `test_*`, unexecuted `module_from_spec`, and `assertIsNotNone`-only tests |

---

## 3. Per-Addon Test Breakdown

### A. `plugin.video.kanso` (Core Video Add-on — `v6.11.0`, `157` `.py` files, `2,239` functions)

#### 1. Core UI, Router, WindowXML & Settings
- **Settings & Schema**: `test_all_settings_outcomes.py` (`14` — **`522`** declared settings across `431` plugin + `62` service + `29` subtitle), `test_settings_schema_and_code_references.py` (`15`), `test_settings_manager.py` (`13`), `test_settings_routes_audit.py` (`2`), `test_setup_wizard.py` (`12`), `test_clean_settings.py` (`5`), `test_settings_and_changelog.py` (`13`).
- **Sprint Hardening, Release-Group, Kodi 22, Diagnostics Hub & Coverage Expansion**: `test_diagnostics_hub_and_analytics.py` (`10` — 6-category `DiagnosticsHubDialog` under `KodiProfile('22', strict_skin_controls=True)`, `scraper_analytics_v2` live hit/miss/error telemetry, `was_last_get_cache_hit()`, hydrated `circuit_breaker.get_snapshot()` & `domains.get_failed_mirrors()`, 6-DB `get_database_telemetry()`/`check_database_integrity()`, cleaned 12-item Tools Menu, `@multi_route` `backup_settings`/`restore_settings` aliases), `test_ws1_to_ws5_sprint_features.py` (`16` — WS-1..WS-5), `test_coverage_core_ui.py` (`35`), `test_browsers_mal_and_otaku_coverage.py` (`6`), `test_debrid_providers_deep_coverage.py` (`5`), `test_watchlist_kitsu_and_flavors_coverage.py` (`2`), `test_embed_extractor_and_context_xml_coverage.py` (`3`), `test_release_group_pinning.py` (`11` — `SCHEMA_VERSION = '1.0.17'`, 40-group multi-select, global sort/filter tie-breaking, `context.kanso.seriesprofile`), `test_kodi22_piers_integrations.py` (`10` — `NF-15` AniChart inline trailers, `NF-16` CEC/standby throttling, HDR `setHdrType` badges, `@Route('deeplink/*')`), `test_log_audit_fixes.py` (`19` — `v6.9.2`–`v6.10.3` ONN audit fixes: service registration wait, 3-layer mid-upgrade import-race guard, zero-leak SWIG teardown + `gc.collect()`, AnimePahe mirror/CF rotation, `MAX_AUTO_ATTEMPTS=10`, `buffer_stall` 30s guard, HLS `-0.25s` nudge, 3GB+ memory scaling).
- **WindowXML, Core Submodules & Router**: `test_windows_dialogs.py` (`4`), `test_windowxml_event_dispatch.py` (`16`), `test_listitem_builder.py` (`15`), `test_kodi_video_db.py` (`10`), `test_control_submodules.py` (`17`), `test_playback_monitor_and_scrobble.py` (`13`), `test_router_and_tools_split.py` (`8`), `test_end_user_ui_and_routes.py` (`6`), `test_ui_core_engine.py` (`10`), `test_clear_cache_dialog.py` (`11`), `test_menu_order.py` (`23`), `test_menu_auto_refresh.py` (`6`), `test_colors.py` (`3`), `test_changelog_dismissal.py` (`10` — `changelog.version` eligibility gating + `TextViewerXML` 60 KB UTF-8 truncation + `kanso.changelog_pending` fallback), `test_v640_features.py` (`4` — NF-12 11-row `SeriesProfileDialog` save/cancel/back close & overrides).

#### 2. Scrapers, Candidate Scoring & Filtering
- **Top-100 & Scoring Matrix**: `test_top100_hermetic_regression.py` (`5` — 576-title matrix across all 7 scrapers), `test_scraper_candidate_scoring.py` (`16`), `test_centralized_title_scoring.py` (`17`), `test_part_filter.py` (`5`), `test_source_type_filter.py` (`6`).
- **Provider Scrapers & Transport**: `test_scrapers_all.py` (`10`), `test_scrapers_offline.py` (`7`), `test_bitsearch_and_piratebay.py` (`13`), `test_gogoanime.py` (`6`), `test_watchnixtoons2.py` (`7`), `test_megacloud.py` (`6`), `test_flaresolverr_and_scraper_remediations.py` (`10`), `test_domains.py` (`12`), `test_performance_and_circuit_breaker.py` (`6`), `test_coverage_scrapers_debrid.py` (`14`).

#### 3. Debrid, Cloud, Playback, Zero-Wait & Chapters
- **Debrid & Cloud**: `test_debrid_resolvers.py` (`6`), `test_debrid_and_playback_m1c.py` (`8`), `test_cloud_vfs.py` (`5`), `test_premiumize_oauth.py` (`8`).
- **Playback, Failover & Chapters**: `test_still_watching_and_preresolve.py` (`5`), `test_embed_precaching_and_continuity.py` (`6`), `test_chapter_extractor.py` (`14`), `test_chapter_and_window_cleanup.py` (`8`), `test_animeskip.py` (`10`), `test_introdb.py` (`18`), `test_upstream_pr500_tmdb_helper.py` (`3`), `test_upstream_pr497_innovations.py` (`2`).

#### 4. Indexers, Endpoints, Mappings DB & Watchlists
- **Indexers & Endpoints**: `test_coverage_endpoints_indexers.py` (`35` — includes `fanart.py` URL space escaping & `anime_filler`), `test_endpoints_all.py` (`9`), `test_routes_and_indexers.py` (`4`), `test_dub_label.py` (`3`), `test_mal_current_period_ranked_lists.py` (`3`).
- **Mappings & Metadata DBs**: `test_mapping_db_integration.py` (`9` — `filler_ranges`, `[CANON]`/`[MIXED]`/`[FILLER]`/`[RECAP]`, `tvdb_rules`), `test_metadata_db_integration.py` (`3`).
- **Watchlists & Multipage**: `test_all_auth_and_watchlists_hardening.py` (`22`), `test_watchlist_flavors.py` (`6`), `test_watchlist_paging.py` (`14`), `test_watchlist_precaching_and_paging.py` (`6`), `test_watchlist_sorting.py` (`8`), `test_simkl_auth.py` (`8`), `test_multipage_sorting.py` (`55`), `test_multipage_adversarial.py` (`13`), `test_multipage_refresh_and_ceiling_adversarial.py` (`10`).

#### 5. Database, Lifecycle, Security, Kodi 21/22 & Regressions
- **Core Persistence & Stability**: `test_database_and_client.py` (`17`), `test_atomic_and_security.py` (`7`), `test_security_and_memory.py` (`9`), `test_cpython_invoker_lifecycle.py` (`13`), `test_system_health_and_recovery.py` (`6`), `test_kodi_21_22_dual_compat.py` (`32`), `test_mock_harness_capabilities.py` (`7`).
- **Wave / Audit / Regression Suites**: `test_v630_wave3_features.py` (`20`), `test_v642_hardening.py` (`10`), `test_concerns_deep_audit_v629.py` (`13`), `test_concerns_remediations_v625.py` (`12`), `test_review10_fixes_v6211.py` (`7`), `test_review12_fixes_v6213.py` (`5`), `test_upstream_pr_parity_v6210.py` (`8`), `test_audit_remediations.py` (`15`), `test_audit_onn_logs.py` (`3`), `test_challenger_m1_2_adversarial.py` (`14`), `test_challenger_m3_adversarial.py` (`4`), `test_c34_c35_regressions.py` (`9`), `test_milestone2_adversarial_hardening.py` (`6`), `test_milestone_v6_hardening.py` (`12`), `test_performance_and_flair.py` (`11`), `test_project_state_audit_v626.py` (`8`), `test_resilience_and_ui.py` (`10`), `test_resource_and_stability.py` (`10`), `test_stability_fixes.py` (`7`), `test_stability_resilience.py` (`10`), `test_standards_and_security.py` (`5`), `test_standards_resilience.py` (`7`), `test_subsystem_hardening_v597.py` (`11`), `test_subsystem_hardening_v598.py` (`11`).

#### 6. Integration & Opaque E2E (`tests/integration/` & `tests/e2e_v630/`)
- `tests/integration/test_end_to_end_user_journeys.py` (`4`), `test_full_system_lifecycle.py` (`4`), `test_resolvers_and_routes.py` (`5`) — `13` integration tests total.
- `tests/e2e_v630/suite_sp.py` (`24` — stability/performance invariants & `C-37`), `suite_cr.py` (`72` — critical/cross-addon regressions), `suite_nf.py` (`22` AST defs / `24` runtime + `20` inherited `test_v630_wave3_features` — `NF-*` features with >=2:1 negative/edge-to-happy ratio; **`140` total E2E runtime tests**).

---

### B. `service.subtitles.kanso` (Native Subtitle Companion — `v1.1.2`, `1` `.py` file, `13` functions)

- **Test Files**:
  - `tests/unit/test_subtitle_service_and_auto_download.py` (`25`): `action=search`, `action=manualsearch`, `action=download`, `sync`/`hearing_imp` badges, profile `temp/` staging, Kodi 22 BOM/WEBVTT/VFS `g_directoryCache` contract, `auto_download_subtitles` mismatch skipping & playback-stop abort, 25fps PAL rescaling, sparse Signs-only `.vtt` auto-upgrade.
  - `tests/unit/test_subtitles.py` (`26`) & `tests/unit/test_native_subtitles.py` (`25`): **8-provider** engine architecture (`opensubtitles`, `subdl`, `subsource`, `podnadpisi`, `bsplayer`, `addic7ed`, `jimaku`, `animetosho`), archive extraction, SDH tag stripping, language normalization.
  - `tests/unit/test_native_anime_subtitle_providers.py` (`16`): `JimakuService` & `AnimetoshoSubtitleService` (Japanese-only short-circuit, API key auth, `eid -> aid -> q` JSON feed, bounded detail fetches `<= 2`, standalone `.ass`/`.srt`/`.xz` attachments, `S1E21+` fallback, `client.bypass_connectivity_gate()`).
  - `tests/unit/test_subtitle_settings_split.py` (`9`): `v1.1.0+` 29-setting split across `SubtitleService` & `SubtitleProviders`, dual-trigger pre-prune migration with readiness guard, `kanso.subtitle_settings_epoch` invalidation, tri-profile backup/wipe preserving C-30 `temp/`.
  - `tests/unit/test_subtitle_timing_and_delay_persistence.py` (`20`): chapter-aligned subtitle calibration (`kanso.scene_markers` `'kind'`/`'type'`, OP-end calibration, ASS Title/Sign false-positive guards), strictly RO `MyVideos*.db` `SubtitleDelay` persistence (`database.update_series_sub_offset()`), and Skin Shortcuts modal dialog protection.
  - `tests/unit/test_log_audit_fixes.py` (`19`): `MAX_AUTO_ATTEMPTS = 10` with URL dedup, `MAX_PACK_ATTEMPTS = 3` non-pack-first ranking, and `_nudge_hls_subtitle_render()` `-0.25s` HLS micro-seek.
  - `tests/unit/test_coverage_routes_browsers_windows_subtitles.py` (`14`), `tests/unit/test_review10_fixes_v6211.py` (`7`), `tests/e2e_v630/suite_cr.py`, plus `tests/lint/` (`test_ast_integrity.py`, `test_docs_and_customizations.py`, `test_function_coverage.py`).

---

### C. `context.kanso` (Global Context Menu Companion — `v1.0.51`, `1` runtime `.py` + `2` scripts, `8` runtime functions)

- **Coverage**: `context.kanso/default.py` achieves **100.0% (`8/8`)** function coverage.
- **Test Files**:
  - `tests/unit/test_context_menu_and_actions.py` (`7`): dispatches across `addon.xml` actions, `_open_plugin_directory()` (`ActivateWindow(Videos, ..., return)` from Home widgets vs `Container.Update` inside Videos), `_extract_subpath`, `_extract_watch_target`, `get_video_info`.
  - `tests/unit/test_anime_studio_resources.py` (`9`): verifies `studios/` and `genres/` PNG asset packs (`coloured` & `white`, 494 deduplicated studio icons per style) and `info.db` parity.
  - `tests/unit/test_embed_extractor_and_context_xml_coverage.py` (`3`): validates `context.kanso/addon.xml` `<visible>` rule matrix (`DBTYPE`, `Window(home).Property(...)`, `ListItem.UniqueID(mal_id)`).
  - `tests/unit/test_release_group_pinning.py` (`11`), `tests/unit/test_v642_hardening.py` (`10`), `tests/unit/test_v630_wave3_features.py` (`20`), `tests/unit/test_all_settings_outcomes.py` (`14`), `tests/unit/test_concerns_remediations_v625.py` (`12`), `tests/e2e_v630/suite_cr.py`, `suite_nf.py`: widget `UniqueID`/`mal_id` resolution, non-Otaku `videodb://` safety, `context.kanso.seriesprofile` toggle, `process_context()` home-window properties.
  - `tests/lint/`: circular dependency check, studio PNG slug/SHA-256 deduplication, `addon.xml` ↔ `changelog.txt` version parity.

---

### D. `service.kanso` (Companion Background Service & Shared Leaf Module — `v1.3.4`, `13` `.py` files, 10 AST-enforced leaves)

- **Tracked Source Files (`13`)**: `service.kanso/service.py`, plus `service.kanso/resources/lib/kanso_service/` (`__init__.py`, `daemon.py`, and 10 AST-enforced zero-plugin/zero-3rd-party leaves: `migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`).
- **Test Files**:
  - `tests/unit/test_kanso_service_vfs_and_settings.py` (`10`): Leaf #7 `vfs.py` (`special://temp/` `xbmcvfs.rename`, `clean_art_dict`, error `.tmp` cleanup), Leaf #8 `settings_proxy.py` (`SERVICE/SUBTITLE_NATIVE_SETTING_IDS` XML parity, `state_host` proxy/cross-method patching, standalone router, 64 KB cap, `release_proxies()`), `sqlite_pool.verify_sqlite_integrity`, Leaf #10 `sync.py` standalone mode.
  - `tests/unit/test_kanso_service_http_client.py` (`7`): Leaf #9 `http_client.py` (`PROTOCOL_TLS_CLIENT`, `float(timeout)`, `parse_retry_after()`, opt-in `retry_429` + `waitForAbort()` abort, SSRF scheme blocking, `client.request` verb dispatch continuity across all 6 verbs + `session_request` + `Session`).
  - `tests/unit/test_service_addon_split.py` (`19`): zero-plugin-import `migration.py`, `SERVICE_SETTING_IDS` (`30` keys) & `62`-setting `settings.xml` type parity (`53` visible + `9` level-4, including `open_diagnostics_hub`), v1/v2 XML migration idempotency, plain-text v6.7.0+ disk readiness check, resilient settings proxy fallback, bidirectional `kanso.service_settings_epoch` invalidation, and `<2s` shutdown cleanup.
  - `tests/unit/test_subtitle_settings_split.py` (`9`): startup `migrate_subtitle_settings()` trigger and `Monitor.check_subtitle_settings_changed()` / `kanso.subtitle_settings_epoch` mtime/size watch.
  - `tests/unit/test_log_audit_fixes.py` (`19`): `_locate_otaku_plugin_path(require_registered=True)` 30s `AddonManager` upgrade wait, 3-layer mid-upgrade import-race retry + `importlib.invalidate_caches()` + `sys.modules` purge, and `daemon._shutdown_cleanup()` `control.release_kodi_proxies()` + `gc.collect()` zero-leak SWIG handle cleanup.
  - `tests/unit/test_diagnostics_hub_and_analytics.py` (`10`): `AdaptiveCircuitBreaker.get_snapshot()` cross-invoker JSON hydration from `kanso.circuit_breaker_state`.
  - `tests/unit/test_ws1_to_ws5_sprint_features.py` (`16`): `ConnectivityGate` (`kanso_service/connectivity.py`), `KANSO_METRIC` (`kanso_service/metrics.py`), and `C-37` memory watermark guard.
  - `tests/lint/test_ast_integrity.py` (`28`): **`test_kanso_service_leaf_modules_zero_plugin_imports`** (enforcing zero intra-Otaku plugin imports across all `10` leaves: `migration`, `metrics`, `safe_json`, `connectivity`, `circuit_breaker`, `sqlite_pool`, `vfs`, `settings_proxy`, `http_client`, `sync`) and `test_zero_circular_addon_dependencies` (acyclic 4-addon DAG).
  - `tests/lint/test_function_coverage.py` (`5`) & `tests/lint/test_docs_and_customizations.py` (`9`): 100% file discovery across all `13` service modules and `addon.xml` ↔ `changelog.txt` version parity.

---

## 4. Fixtures & Standalone QA Scripts

- **Fixtures (`tests/fixtures/`)**: `top_100_anime_dataset.json`, `comprehensive_anime_dataset.json`, `subtitle_config_all_services.json`, `onn_kodi_log_sample.txt`, `media/sample_chapters.mkv`, `media/sample.srt`, plus JSON/HTML snapshots under `anilist/`, `animeschedule/`, `anizip/`, `debrid/`, `kitsu/`, `mal/`, `scrapers/`, `simkl/`.
- **Additional Scripts (`scripts/`)**: `audit_kodi22_features.py`, `capture_kodi_screenshots.py`, `check_scraper_health.py`, `optimize_addon_assets.py` (staged `oxipng` PNG audit & release optimization across all 4 add-ons), `test_autoskip_coverage.py`.

---

## 5. Live Coverage Snapshot & Expansion Roadmap

From `python3 scripts/audit_function_coverage.py --fail-below 95` (`1,412` `pytest` main tests at `v6.11.0`):
- **Overall**: **`172/172` (`100.0%`)** source files covered across all 4 add-ons; **`78.07%`** total function coverage across **`2,517`** functions (**`1,728`** public functions), `+9.48%` above the `v6.4.11` baseline (`68.59%`) and well above the mechanically enforced `--fail-below 95` threshold.

### Quad-Addon Source & Coverage Inventory (`v6.11.0`)

| Add-on | Tracked `.py` Files | Total Functions | Public Functions | File Coverage |
|---|---|---|---|---|
| `plugin.video.kanso` (`v6.11.0`) | `157` | `2,239` | `1,558` | `100.0%` (`157/157`) |
| `service.kanso` (`v1.3.4`) | `13` | `257` | `165` | `100.0%` (`13/13`) |
| `service.subtitles.kanso` (`v1.1.2`) | `1` | `13` | `3` | `100.0%` (`1/1`) |
| `context.kanso` (`v1.0.51`) | `1` (+`2` offline scripts) | `8` | `2` | `100.0%` (`1/1`) |
| **Total (Quad-Addon)** | **`172`** | **`2,517`** | **`1,728`** | **`100.0%` (`172/172`) · `78.07%` functions** |

### Strategic Expansion Targets by Add-on (Next Target: `>= 80.0%`)

1. **`plugin.video.kanso`**:
   - Expand negative/error-path coverage for `debrid/{all_debrid,debrid_link,torbox,premiumize,easynews}.py` and `pages/{debrid_cloudfiles,localfiles,torrentio,watchnixtoons2}.py` using `E2EMockServer`.
   - Deepen `KodiProfile('22', strict_skin_controls=True)` WindowXML modal coverage across `windows/{anichart,sort_select,stats_window,settings_backup,download_manager}.py` and `routes/tools.py`.
2. **`service.kanso`**:
   - Expand branch coverage across `kanso_service/daemon.py` (`MultipageWorker` pacing/failure recovery, `Monitor._sync_webpdb_state`, periodic tick exception paths) and `kanso_service/sync.py` (`.bak` rollback edge cases, corrupt manifest fallback).
3. **`service.subtitles.kanso`**:
   - Exercise direct `sys.argv` `__main__` entrypoint invocations, corrupted/nested `.rar`/`.7z` archive fallbacks, and multi-language Kodi `DialogSubtitles` edge cases.
4. **`context.kanso`**:
   - Add read-only `?mode=ro` query tests against `context.kanso/info.db` and offline unit tests for `context.kanso/scripts/harvest_anime_studios.py` & `context.kanso/scripts/generate_missing_studios.py`.
