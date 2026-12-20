# plugin.video.kanso Architecture Roadmap & Release Milestone Ledger (`docs/PLANS.md`)

**Active Production Release:** `plugin.video.kanso v6.11.2` | `service.kanso v1.3.4` | `context.kanso v1.0.51` | `service.subtitles.kanso v1.1.2`  
**Completed Major Milestones:** `v6.3.0` ([QA_SIGNOFF.md](teamwork/sprints/v6.3.0/QA_SIGNOFF.md)) → `v6.4.0`–`v6.4.11` → `v6.5.0`–`v6.9.7` → `v6.10.0`–`v6.11.2` ([CONCERNS.md](CONCERNS.md))  
**Verification Gate:** `python3 scripts/verify_all.py --fail-below 95` + `python3 scripts/e2e_v630_suite.py` + Local Headless Flatpak Kodi 21.3 (Omega) & Kodi 22.0-RC2 (Piers) E2E (`scripts/test_kodi_installs.py`)

---

## 1. Mandatory Environment & Safety Boundary Policy

| Environment | Role | Permitted Operations | Forbidden Operations |
|---|---|---|---|
| **Local Workspace & Unit/Lint Gate** (`<workspace-root>/plugin.video.kanso/`) | Primary engineering & hermetic test sandbox | File edits, AST/doc/quality linters, offline unit & integration tests (`scripts/verify_all.py`, `scripts/qa_fast.py`) | Escaping above `<workspace-root>/plugin.video.kanso/`, unmocked network sockets in unit tests, GPG-signed commits |
| **Local Headless Kodi 21/22 E2E Harness** (`tv.kodi.Kodi 21.3-Omega` & `22.0~rc2-Piers` via `xvfb-run` / `scripts/test_kodi_installs.py`) | **ONLY** runtime test bed for addon installs, WindowXML rendering, and E2E playback | Installing test builds, JSON-RPC probing, Xvfb screenshot captures, hermetic & live stream verification | Touching production user hardware |
| **live Kodi test device (`$KANSO_LOG_HOST`)** | Production end-user media center | **STRICTLY READ-ONLY LOG REVIEW ONLY** (`http://<device-ip>:8081/tail?offset=<N>` via `../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md`) | **NEVER** push code, sideload zips, edit files in place, trigger `UpdateAddonRepos`, mutate `Addons33.db`, or modify configs. Updates arrive strictly via the standard Kodi CDN repository (`https://kanso-project.github.io/`). |

---

## 2. Current Baseline & Verification Metrics (`v6.11.2` Quad-Addon Baseline)

- **Quad-Addon Footprint**: `4` add-ons (`plugin.video.kanso v6.11.2` [`157` `.py`], `service.kanso v1.3.4` [`13` `.py`, `10` AST-enforced leaves], `service.subtitles.kanso v1.1.2` [`1` `.py`], `context.kanso v1.0.51` [`1` runtime `.py` + `2` scripts]), **`172` tracked source files**, **`2,517` functions (`1,728` public)**, **`43` 1080i skin XMLs**, **`522` declared settings** (`431` plugin + `62` service + `29` subtitle), `SCHEMA_VERSION = '1.0.17'`, **11-row `SeriesProfileDialog`**, and the **6-category `DiagnosticsHubDialog` (`diagnostics_hub.xml`)**.
- **Unified Offline Verification Gate (`python3 scripts/verify_all.py --fail-below 95`)**: **PASS**
  - **Silo 1 (`ruff`)**: `E9,F63,F7,F82,F811,F405,F541` across all **4 add-ons**, `tests/`, and `scripts/` — **0 violations**.
  - **Silo 2 (`compileall`)**: Bytecode compilation across Python 3.11–3.14 — **0 errors**.
  - **Silo 3 (`unittest+cov` / `--runner pytest` default, `--runner unittest` fallback)**: **`1,478` `pytest` main tests** across `tests/lint/`, `tests/unit/`, and `tests/integration/` under strict project warnings-as-errors (`-W error::DeprecationWarning:resources -W error::ResourceWarning:resources`).
  - **Silo 4 (`coverage`)**: **100.0% module coverage (`172/172` files)** and **`100.00%` function coverage** (`2,517/2,517` functions, `1,728/1,728` public, against mechanically enforced `--fail-below 95`) via zero-overhead PEP 669 `sys.monitoring`.
- **Opaque-Box E2E Suite (`python3 scripts/e2e_v630_suite.py`)**: **`140/140` tests passing** (`suite_cr.py`: `72`, `suite_sp.py`: `24`, `suite_nf.py`: `24`, plus `20` inherited `test_v630_wave3_features`; see [TESTS.md](TESTS.md)).
- **Real Headless Kodi 21.3 & 22.0-RC2 E2E (`scripts/test_kodi_installs.py`)**: `clean_audit=True` across all **4 add-ons**, `522/522` settings, `10/10` menus (`tools_menu` = 12 items), and `10/10` custom modals including `diagnostics_hub.xml`.
- **Live Read-Only live Kodi test device (`$KANSO_LOG_HOST`) Telemetry ([CONCERNS.md](CONCERNS.md) timestamp cursor `2026-12-02 13:56:44.085` / `offset=420544`)**:
  - `R-01` through `R-72` verified resolved across production and local E2E (`v6.11.2` `PRODUCTION_CONFIRMED` with `0` Otaku errors, `41/41` `100.0%` Zero-Wait hits, clean `diagnostics_hub.xml` `0` `C-36` errors, and single-mirror `animepahe.pw` scraping).
  - `C-37` hardened through `service.kanso v1.3.4` (`10` leaves), 3-layer mid-upgrade import-race guard + zero-leak `daemon._shutdown_cleanup()` (`SettingsRouter.release_proxies()` + `gc.collect()`), and 32-bit ARM RSS/VmSize scaling (`900 MB` / `2600 MB` on `<= 2 GB` sticks; `1152 MB` RSS / `3400 MB` VmSize on `> 2500 MB` RAM devices). Only passive watch items (`C-14`, `C-35`, `C-37` live marathon telemetry confirmation) remain.

---

## 3. Delivered Architecture Milestones (`v6.3.0` → `v6.11.2`)

### 3.1 `v6.3.0` Tri-Addon Foundation & Resilience Wave (`SP-01..03`, `CR-01..05`, `NF-01..08`)
- **Diagnostics & Asset Hygiene**: Created strictly read-only `../development.kanso/scripts/audit_onn_logs.py` (`SP-03`), deduplicated 41 case-insensitive studio logo groups across `context.kanso` (`530` canonical PNGs per theme, later tightened to `494` zero-slug/SHA-256 duplicates) and optimized root `poster.png`/`icon.png` assets (`CR-01`), enforced SQLite WAL vs. `?mode=ro` URI separation (`CR-02`), converted all 11 remaining `>0.5s` blocking sleeps to `control.monitor.waitForAbort()` (`CR-05`), and locked multi-addon CI/release parity (`CR-03`, `CR-04`).
- **Core Data & Personalization**: Shipped the 3-tier `AdaptiveCircuitBreaker` (`300s -> 900s -> 3600s` + half-open recovery, `NF-04`), compressed `.xz`/`.gz` + SHA-256 + `PRAGMA quick_check` + `.bak` rollback for `mappings.db` (`NF-05`), and the `series_overrides` SQLite table (`NF-06`).
- **Watchlist & Playback Intelligence**: Shipped multi-tracker conflict resolution (`highest_progress`, `primary_wins`, `latest_updated`) + durable `scrobble_retry_queue` (`NF-01`), Cross-Watchlist Drift Auditor (`NF-08`), widget-aware `context.kanso` (`NF-02`), filler/recap badges & auto-skip (`NF-03`), and Subtitle Intelligence v2 (`NF-07`).

### 3.2 `v6.4.0`–`v6.4.6` Failover, WindowXML Series Profile & Dual-DB Offline Enrichment
- **`NF-11` (4-Reason Mid-Stream & Startup Failover)**: Implemented `WatchlistPlayer` automatic failover across startup timeout, `onPlayBackError`, premature EOF (`< 80%`), and repeated buffer stalls, re-resolving the next ranked candidate at the current timestamp.
- **`NF-12` (Custom `SeriesProfileDialog` WindowXML)**: Upgraded per-series overrides (`series_profile.xml` + [`windows/series_profile.py`](../resources/lib/windows/series_profile.py)) into a full skin-themed `WindowXMLDialog` with quick diagnostic buttons (`Inspect Mappings`, `Clear Show Cache`, `Rescrape Episode`) and per-cour `episode_offset`.
- **`NF-14` (Kodi 22 Native Scene-Marker Stepping)**: Merged Kodi 22 `Player.GetChapters` demuxer boundaries with `AniSkip`/`Anime-Skip`/`IntroDB` markers (`kanso.scene_markers`, `step_scene_marker/*`, `scene_markers`).
- **`database.anime.kanso` Dual-DB Sync (`mappings.db` + `anime_metadata.db`)**: Wired daily and on-demand sync (`update_mappings_db()`, `update_metadata_db()`) to fetch both `mappings.db` and `anime_metadata.db` with `.etag` sidecars, SHA-256 verification, and offline FTS5 title search (`database.enrich_rows_from_metadata_db()`).

### 3.3 `v6.4.7`–`v6.4.11` Playback Polish, 4-Tag `[CANON]` Parity & Binge Caching
- **`Source Select` & `Rescrape` `30s` Non-Early-Exit Parity (`v6.4.7`)**: Unified `Source Select` (`source_select=true`) and `Rescrape` (`rescrape=true`) under `is_rescrape=True` with a `30s` scraper timeout floor, early-exit disabled, and HiAnime mirror cooldown reset.
- **Home Screen Widget Refresh on Stop (`v6.4.7`)**: Added `WatchlistPlayer._refresh_widgets_on_stop()` (`control.clearSettingsCache()` + `Container.Refresh`) across `onPlayBackEnded`, `onPlayBackStopped`, and `onPlayBackError`.
- **Sparse Signs-Only `.vtt` Skip in Full Dialogue Mode & Subtitle Abort Guard (`v6.4.7`)**: Detected `< 45`-cue Signs-only `.vtt` tracks on English Dub streams and skipped attaching them in Full Dialogue mode so `service.subtitles.kanso` auto-downloads complete dialogue subtitles; added episode-mismatch and playback-stop abort guards to `subtitles/search.py` and `subtitles/download.py`.
- **24h HiAnime `(mirror, mal_id) -> anime_id` Binge Cache & Scrobble Hygiene (`v6.4.8`)**: Cached resolved HiAnime show slugs per mirror for 24h in `_scrape_mirror()` and pruned disabled tracker services from `scrobble_retry_queue` when `enabled_watchlists()` is non-empty.
- **`SeriesProfileDialog` Close Fix (`v6.4.9`), 4-Tag `[CANON]` Badges (`v6.4.10`) & Fanart URL Encoding (`v6.4.11`)**: Fixed `BaseWindow.close()` ordering in `SeriesProfileDialog`, added `[CANON]` (Green) badges alongside `[MIXED]`, `[FILLER]`, and `[RECAP]` (defaulting untagged episodes in sparse filler lists like *Bleach* to `Canon`), and percent-encoded spaces (`%20`) in `endpoints/fanart.py`.

### 3.4 `v6.5.0` Core Hardening, `NF-17`, Subtitle Calibration & Coverage Expansion Sprint (`WS-1`–`WS-8`)
- **`WS-1` (Proactive 32-Bit ARM Memory Watermark Guard, `C-37`)**: Lowered `general.memory_watermark_mb` default to `900 MB` (`512–2048 MB`), added `2600 MB` VmSize guard, `libc.so.6` `malloc_trim(0)` -> Bionic `libc.so` `mallopt(-101, 0)` native heap trim fallback, `<85%` hysteresis clearing (`kanso.memory_pressure`), `MultipageWorker` pause/throttle, and `tools.py` `filecache.memorysize > 64 MB` warning.
- **`WS-2` (Shared 15s DNS/Connectivity Gate)**: Added thread-safe `ConnectivityGate` (`>= 2` distinct hostnames within 5s or failed internet probe) gating `client.request()` for `<= 15s` and protecting `AdaptiveCircuitBreaker` from false cooldown escalation during transient DNS drops.
- **`WS-3` (Latency-Aware Adaptive Scrape Deadlines)**: Added bounded `<= 20`-sample per-provider latency ring buffer (`database.record_provider_latency` / `get_provider_p90_latencies`), granting a bounded embed grace (`+2s..+8s` p90 or `4.0s` cold-start) only when cached torrent yield is `0` while honoring `abort_requested()`.
- **`WS-4` (`NF-17` Debrid Cloud Quota Guard & Opt-In Lazy Probe)**: Implemented `ensure_cloud_capacity()` across Real-Debrid, Premiumize, TorBox, and AllDebrid (`debrid.quota_guard=true`, preserving healthy items when `0` stalled exist), plus opt-in `debrid.lazy_cache_probe` (`false` default) probing top-3 Tier-3 candidates (`<= 6s` cap, persisting positive hits only).
- **`WS-5` (Chapter-Aligned Auto Subtitle Calibration)**: Added SQLite `series_overrides.sub_offset_ms` (`SCHEMA_VERSION = '1.0.16'`), opt-in `subtitles.auto_calibrate_chapters` (`false` default) requiring multi-boundary corroboration (`±3s..±12s` within `±1.5s`), and full `service.subtitles.kanso` OSD parity.
- **`WS-6`–`WS-8` (Coverage Expansion, Staged PNG Optimization & `KANSO_METRIC` Telemetry)**: Added browser, debrid, Kitsu watchlist, embed extractor, `context.kanso/addon.xml` visibility matrix, and `NF-17`/`C-37` E2E tests; added `scripts/optimize_addon_assets.py` + staged `oxipng` hook in `.github/workflows/release.yml`; added `control.log_metric()` markers parsed by `../development.kanso/scripts/audit_onn_logs.py --metrics-out`.

### 3.5 `v6.6.0`–`v6.6.4` Release-Group Pinning, Native Anime Subtitles, Kodi 22 Piers & Long-Running Subtitle Search
- **Release-Group Multi-Select & Global Sort/Filter (`v6.6.0`–`v6.6.1`)**: Upgraded SQLite to `SCHEMA_VERSION = '1.0.17'` (`preferred_group`, `excluded_groups`) and expanded `SeriesProfileDialog` to **11 rows** with 40-group multi-select, custom group entry, and mutual exclusivity; added `Settings > Sort and Filter > Release Group Sorting and Filtering` with Equal Boost vs Strict Selection Order tie-breaking; shipped `context.kanso v1.0.50` removing redundant `pinreleasegroup` and adding `context.kanso.seriesprofile`.
- **Native Anime Subtitle Providers (`v6.6.0`)**: Added `JimakuService` (Japanese-only short-circuit, API key auth, `anilist_id -> mal_id -> kitsu_id -> title`, capped 429 retry) and `AnimetoshoSubtitleService` (`eid -> aid -> q` JSON feed, bounded detail fetches `<= 2`, standalone `.ass`/`.srt`/`.xz` attachments with `lzma` extraction and ASS-tag-safe SDH stripping), expanding the subtitle engine to **8 providers**.
- **Kodi 22 "Piers" Native API Integrations (`v6.6.0`)**: Delivered `NF-15` (`interface.anichart.inline_trailers` muted `ControlVideoWindow` preview overlay `2050`/`2051`/`2052` with `kanso.preview_mode` scrobble suppression), `NF-16` (`general.standby_throttling` CEC/power state throttling with resume OAuth/retry catch-up), DV/HDR10/HLG `setHdrType` badge surfacing, and Android TV deep links (`@Route('deeplink/*')` with 10s NTP-safe replay guard), all `hasattr`-guarded for Kodi 20/21.
- **Long-Running (`S1E21+`) & Non-Pack-First Subtitle Hardening (`v6.6.2`–`v6.6.4`)**: Added `client.bypass_connectivity_gate()` isolating subtitle queries from the 15s global DNS gate, `S1E21+` multi-season fallback across OpenSubtitles/SubDL/SubSource/AnimeTosho (3-digit zero-padded episodes, fresh detail budget), non-pack-first ranking (`MAX_PACK_ATTEMPTS = 3`), and per-provider result count telemetry.

### 3.6 `v6.7.0`–`v6.8.0` Quad-Addon Background Service & Shared Leaf Infrastructure Extraction
- **Phase 1 Background Service Extraction (`v6.7.0`, `service.kanso v1.0.0`)**: Extracted the persistent `xbmc.service` daemon (startup maintenance, 15-min OAuth/scrobble retry loop, `NF-16` standby throttling, daily `mappings.db`/`anime_metadata.db` sync, `MultipageWorker`, `C-37` memory guard, `<2s` WAL teardown) and `61` Cache/Maintenance/Solvers settings into `service.kanso`, with self-contained pre-prune raw-XML migration, transparent `control.py` proxy routing, `kanso.service_settings_epoch` invalidation, unified v2 backup/restore, and 97+ reclaimed `#30000`–`#30999` string slots.
- **Phase 2 Shared Leaf Module Extraction (`v6.8.0`, `service.kanso v1.1.0`)**: Exposed `xbmc.python.module` zero-plugin-dependency leaf infrastructure under `kanso_service/` (`metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`) consumed by both `service.kanso` and `plugin.video.kanso`, guarded by AST leaf-isolation linting (`test_kanso_service_leaf_modules_zero_plugin_imports`).

### 3.7 `v6.9.0`–`v6.9.7` Subtitle Settings Split, Timing Persistence, Playback Resilience & Documentation Parity
- **Companion Subtitle Service Settings Split (`v6.9.0`, `service.subtitles.kanso v1.1.0` / `service.kanso v1.2.0`)**: Moved all `29` subtitle engine/provider settings across `SubtitleService` & `SubtitleProviders` with dual-trigger pre-prune raw-XML migration, `kanso.subtitle_settings_epoch` watch, tri-profile backup/wipe preserving C-30 `temp/`, and 47 reclaimed `#30000`–`#30999` string slots.
- **Subtitle Timing Persistence & Skin Shortcuts Modal Protection (`v6.9.1`)**: Fixed `kanso.scene_markers` `'kind'`/`'type'` calibration mismatch, added OP-end calibration + ASS Title/Sign false-positive guards, added strictly RO (`?mode=ro`) `MyVideos*.db` `settings.SubtitleDelay` reader + non-destructive `database.update_series_sub_offset()`, and removed `closeAllDialogs()` from `control.draw_items()` behind `is_interactive_video_nav()` so `script.skinshortcuts` Customize Main Menu never cancels.
- **Production Hardening, HLS Nudge & 3 GB+ Memory Scaling (`v6.9.2`–`v6.9.3`, `service.kanso v1.2.1` / `service.subtitles.kanso v1.1.1`)**: Added 30s `AddonManager` registration wait (`require_registered=True`) and `control.release_kodi_proxies()` SWIG cleanup, AnimePahe mirror + `translate.goog` failover (`900s` cooldown + FlareSolverr CF 403), `MAX_AUTO_ATTEMPTS = 10` with URL dedup, `buffer_stall` `30s` guard (no zero-backup circuit-breaker trip), `_nudge_hls_subtitle_render()` (`-0.25s` micro-seek for immediate manual HLS subtitle display), Kodi 22 string coercion, and `> 2500 MB` RAM 32-bit guard scaling (`1152 MB` RSS / `3400 MB` VmSize).
- **Series Profile Precedence, Autoplay Filler Replacement & EOF Seek Guard (`v6.9.4`–`v6.9.6`)**: Enforced Series Playback Profile `preferred_group`/`preferred_provider`/subtitle precedence with safe zero-match fallbacks, unified `_load_merged_filler_map()`/`_get_next_playable_episode()` across `build_playlist()` & pre-scrape, added `_ensure_otaku_playlist()` replacing Kodi `videoplayer.autoplaynextitem` unfiltered items via `Playlist.Remove`, and added `WatchlistPlayer._safe_seek_time()` preventing EOF `RuntimeError` aborts + binge `Up Next` skipped-filler parity.
- **Quad-Addon Documentation & Tooling Sync (`v6.9.7`)**: Added `service.kanso` version tracking to `../development.kanso/scripts/audit_onn_logs.py` and coverage sources to `pyproject.toml`, and reconciled all `docs/*.md` references against the verified `v6.9.7` quad-addon baseline (`157/157` files, `521` settings, `42` 1080i skin XMLs, `1,303` + `140` tests, `76.91%` coverage).

### 3.8 `v6.10.0`–`v6.11.0` Facade Decomposition, Mid-Upgrade Safety, Widget Navigation & Diagnostics Hub Overhaul
- **Waves 1–3 Core Facade & Leaf Decomposition (`v6.10.0`, `service.kanso v1.3.0`, `service.subtitles.kanso v1.1.2`)**: Decomposed core facades (`ui/{listitem_builder,kodi_video_db,kodi_dialogs,system_info,playback_monitor,scrobble_dispatcher}.py`), split `routes/tools.py` into 4 domain modules (`tools_{auth,db,settings,diagnostics}.py`), and expanded `kanso_service` to **10 AST-enforced zero-plugin / zero-3rd-party leaves** (`+ vfs.py, settings_proxy.py, http_client.py, sync.py`).
- **ONN Production Hardening, Widget Nav & ChangeLog Fix (`v6.10.1`–`v6.10.3`, `service.kanso v1.3.1`–`v1.3.3`, `context.kanso v1.0.51`)**: Added 3-layer mid-upgrade import-race protection (`service.py:_import_plugin_modules()` 15s retry + `importlib.invalidate_caches()` + `sys.modules` purge), zero-leak `daemon._shutdown_cleanup()` (`SettingsRouter.release_proxies()` + `gc.collect()`), widget-safe `ActivateWindow(Videos, ..., return)` in `context.kanso`, `changelog.version` eligibility gating + `TextViewerXML` 60 KB UTF-8 cap + `?content_type=video` root-launch handling, and timestamp-first `docs/CONCERNS.md` log review cursors (`audit_onn_logs.py --since`).
- **Diagnostics, Health & Maintenance Center & Real-Time Scraper Analytics (`v6.11.0`, `service.kanso v1.3.4`)**: Shipped the dedicated 6-category Settings-style modal (`diagnostics_hub.xml` + `windows/diagnostics_hub.py` + `ui/diagnostics_telemetry.py`, `open_diagnostics_hub` `#30121`–`#30122` in `service.kanso` [`62` settings]), cleaned Tools Menu (`29 -> 12` items, removing duplicate `browse_year_season`), fixed dead `backup_settings`/`restore_settings` routes via `@multi_route`, wired live hit/miss/error telemetry (`was_last_get_cache_hit()`, `record_provider_scrape_event()`, `scraper_analytics_v2`), hydrated cross-invoker `circuit_breaker.get_snapshot()` & `domains.get_failed_mirrors()`, and expanded `get_database_telemetry()` / `check_database_integrity()` to all 6 SQLite DBs.

---

## 4. Subsystem Architecture & Reference Map

```mermaid
flowchart LR
    subgraph Docs["Authoritative Engineering References (docs/)"]
        F["FEATURES.md\n(Quad-Addon Catalog)"]
        I["INTEGRATIONS.md\n(IPC, Widgets, APIs)"]
        A["ARCHITECTURE.md\n(High-Level Overview)"]
        D["DATA_MODELS_AND_STATE.md\n(SQLite & Window(10000))"]
        R["ROUTING_AND_UI_MAP.md\n(@Routes & 43 WindowXMLs)"]
        L["ALGORITHMS_AND_LOGIC.md\n(Scoring, Failover, Sync Math)"]
        S["SCRAPERS_AND_EXTRACTORS.md\n(17 Scrapers & 7 Debrid/Usenet Providers / 10 Modules)"]
    end

    A --> D
    A --> R
    A --> L
    A --> S
    F --> I
```

---

## 5. Risk Register & Active Mitigations

| Risk ID | Description | Likelihood | Impact | Active Mechanical Mitigation |
|---|---|---|---|---|
| **R-01** | `AGENTS.md` exceeds Antigravity's 24 KB per-file context budget | Low | High | `test_docs_and_customizations.py` enforces `< 19,500` byte soft warning and `< 22,000` byte hard limit; detailed schemas and formulas live in `docs/*.md`. |
| **R-02** | Circular `<requires>/<import>` dependency across the **4 add-ons** freezes Kodi 22 `DialogAddonInfo.xml` (`C-27`) | Low | Critical | `context.kanso` and `service.subtitles.kanso` import **only** `xbmc.python`; `service.kanso` imports only `xbmc.python` + third-party `script.module.*` and zero plugin imports in leaf modules; enforced by `test_ast_integrity.py`. |
| **R-03** | Bypassing `xbmcvfs` or reusing subtitle filenames causes Kodi 22 `g_directoryCache` misses (`C-30`/`C-33`) | Low | High | `control.atomic_write_text()` + unique per-play `sub_tag` nonces in `resolver.py` and `routes/playback.py`. |
| **R-04** | `BaseWindow.close()` short-circuiting if `self._win_closed = True` is set before `self.close()` (`R-56`) | Low | High | Window subclasses must call `self.close()` before setting `_win_closed = True`, covered by `test_windowxml_event_dispatch.py`. |
| **R-05** | SQLite schema evolution across existing user `malSync.db` installations | Low | High | Idempotent `CREATE TABLE IF NOT EXISTS` + `PRAGMA table_info` column probes in `database.py` and `database_sync.py`. |

---

## 6. Quantitative Definition of Done (Release & Sprint Gate)

Every feature branch and release must satisfy all five gates before tag push:
1. **Fast Pre-Commit Gate**: `python3 scripts/qa_fast.py` passes in `< 30s` (`ruff`, `compileall`, AST/quality/doc linters [`47` tests], targeted unit tests).
2. **Full 4-Silo Offline Gate**: `python3 scripts/verify_all.py --fail-below 95` passes across all **4 add-ons** with 0 ruff errors, 0 compileall errors, 0 project `DeprecationWarning`/`ResourceWarning`, **`1,478+` `pytest` main tests**, **100% module coverage (`172/172` files)**, **`522` settings + 11-row `SeriesProfileDialog` + 6-category `DiagnosticsHubDialog` parity**, and **`>= 95%` function coverage** (currently **`100.00%`** across `2,517/2,517` functions).
3. **Opaque-Box E2E Suite**: `python3 scripts/e2e_v630_suite.py` passes **`140/140`** tests.
4. **Single-Command Release & CDN Verification**: `python3 scripts/release_addon.py --bump patch --title "<Banner <=32 chars>" -m "<Bullets>"` verifies both gates in parallel, tags `--no-sign`, pushes `main` + `vX.Y.Z`, and confirms HTTP 200 on all **4 release ZIPs** on GitHub Releases and `https://kanso-project.github.io/`.
5. **Post-Release Passive Read-Only Telemetry**: `python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md` confirms zero regressions across all 4 add-ons on `<device-ip>` after standard Kodi repository auto-update.

---

## 7. Forward Strategic Roadmap (Post-`v6.11.2` Backlog)

### 7.1 Active Engineering Sprint (`v6.12.0` — Quality Depth & Wave 4 Architecture Refactor)
- **Option A — Quality Depth (`pytest-cov` Line/Branch Baseline + Negative-Path Hardening)**: Add `scripts/audit_branch_coverage.py` + opt-in `verify_all.py --branch-cov` line & branch coverage reporting, and harden high-risk negative/edge paths in `debrid/`, `pages/`, `player.py`, `resolver.py`, and `subtitles/`.
- **Option B — Wave 4 Architecture Refactor**: Decompose `ui/database.py` (`4,070` lines) into `ui/db/{connection,cache,shows,mappings,watchlist,telemetry,jobs,overrides}.py` behind a 100%-compatible facade, unify torrent scraper boilerplate into `pages/torrent_base.py`, and cap `bitsearch.py` tail-latency fan-out with a per-scrape fail-fast circuit breaker.

### 7.2 Open Forward Backlog (`NF-10`, `NF-13`)
- **`NF-10` — Offline Watchlist & Metadata Snapshot Bundles**: Exportable/importable `.tar.xz` snapshot bundles containing `malSync.db`, `search.db`, and `series_overrides` for 1-click LAN migration between Kodi devices.
- **`NF-13` — Local LAN Peer Cache Discovery (mDNS / ZeroConf)**: Opt-in read-only SQLite metadata & `mappings.db`/`anime_metadata.db` LAN peer sharing across secondary Kodi boxes on the same home subnet.
