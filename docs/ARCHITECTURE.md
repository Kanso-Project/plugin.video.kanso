# plugin.video.kanso Architecture & Subsystem Guide

Detailed reference for developers and contributors working on the quad-addon suite (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, and `context.kanso`). For strict engineering invariants and guardrails, see [AGENTS.md](../AGENTS.md). For deep-dive specifications, see:
- **Features & Integrations**: [FEATURES.md](FEATURES.md) & [INTEGRATIONS.md](INTEGRATIONS.md)
- **Configuration & Presets**: [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md)
- **Schemas & State**: [DATA_MODELS_AND_STATE.md](DATA_MODELS_AND_STATE.md)
- **Routes & WindowXML UI**: [ROUTING_AND_UI_MAP.md](ROUTING_AND_UI_MAP.md)
- **Scoring Math & State Machines**: [ALGORITHMS_AND_LOGIC.md](ALGORITHMS_AND_LOGIC.md)
- **Scrapers, Extractors & Debrid**: [SCRAPERS_AND_EXTRACTORS.md](SCRAPERS_AND_EXTRACTORS.md)
- **Testing & Inventory**: [TESTING.md](TESTING.md) & [TESTS.md](TESTS.md)

---

## 1. Repository & Module Map

```text
plugin.video.kanso/
├── plugin.video.kanso/           # v6.12.0 primary video add-on (167 .py modules)
│   ├── default.py                      # Plugin router dispatch (deferred changelog offload, ?content_type=video/reload ignored, modal/widget guarded)
│   ├── service.py                      # Intentionally retained thin backwards-compatible shim delegating to kanso_service.{daemon,sync}
│   ├── Instructions.txt                # Intentionally retained runtime text asset read by service.py instructions viewer
│   ├── icon.png, fanart.png, poster.png, logo.png  # Intentionally retained legacy root PNGs referenced by skin XMLs, diagnostics & asset tests (addon.xml <assets> uses resources/kanso_*.png)
│   └── resources/
│       ├── settings.xml                # 431 declared settings across 10 categories (312 visible levels 0-3, 119 internal level-4)
│       ├── data/domains.json           # Dynamic provider domain registry & mirror lists
│       ├── skins/Default/1080i/        # 43 custom 1080i WindowXML / WindowXMLDialog templates (+ diagnostics_hub.xml, 5-view Source Select filter bar)
│       └── lib/
│           ├── Main.py & routes/       # Explicit re-exports, Discover Hub (AutoWidget-pure leaf lists), 4 individual watchlist menu slots, 10-item Tools Menu + modular routes (cloud, history, playback, search, subtitles, tools facade + tools_{auth,db,settings,diagnostics})
│           ├── pages/                  # TorrentScraperBase (torrent_base.py) + curated SeaDex & TsukiHime + torrent/embed bridge via service.scraper.kanso & orchestrator (__init__.py)
│           ├── debrid/                 # Real-Debrid, Premiumize, AllDebrid, Debrid-Link, TorBox, EasyDebrid, Easynews
│           ├── ui/                     # control.py (slim facade), database.py (thin facade) + ui/db/{connection,cache,shows,mappings,watchlist,telemetry,jobs,overrides}.py, kodi_dialogs.py, system_info.py, listitem_builder.py, kodi_video_db.py, diagnostics_telemetry.py, player.py, playback_monitor.py, scrobble_dispatcher.py, router.py, database_sync.py, client.py, domains.py, source_utils.py, embed_extractor.py, settings_manager.py
│           ├── subtitles/              # Subtitle Intelligence v2 (8 providers, Season Pack demotion, S1E21+ search, SDH stripper, chapter calibration, dual BCP 47 / ISO 639-2 matcher)
│           ├── endpoints/              # 15 endpoint modules (anilist, mal, malsync, tmdb, tvdb, anidb, simkl, mdblist, fanart, animeschedule, teamup, anime_filler, aniskip, anime_skip, introdb)
│           ├── indexers/               # 7 indexers (otaku, otaku_next_up, jikanmoe, anizip, kitsu, simkl, anidb)
│           ├── WatchlistFlavor/        # AniList, MyAnimeList, Kitsu, Simkl sync, Conflict Engine & Drift Auditor
│           └── windows/                # 21 custom WindowXML controllers (diagnostics_hub, resolver, source_select, get_sources_window, filter_select, sort_select, series_profile, stats_window, anichart, menu_order, settings_backup, etc.)
├── service.kanso/                # v1.3.5 background daemon (xbmc.service) + shared module (xbmc.python.module; 13 .py files)
│   ├── service.py                      # Zero-plugin-import pre-prune migration (service+subtitle), up-to-30s AddonManager readiness wait, 15s _import_plugin_modules() mid-upgrade retry, standby-aware loop, <2s zero-leak SWIG teardown + gc.collect()
│   └── resources/
│       ├── settings.xml                # 62 declared settings across 3 categories (Cache & Database, Maintenance [+ open_diagnostics_hub], Solvers, Network & Debug — 53 visible + 9 level-4)
│       └── lib/kanso_service/          # 12 modules: __init__, daemon + 10 AST-enforced zero-plugin/zero-3rd-party leaves (circuit_breaker, connectivity, http_client, metrics, migration, safe_json, settings_proxy, sqlite_pool, sync, vfs)
├── service.subtitles.kanso/      # v1.1.2 native Kodi xbmc.subtitle.module companion (service.py — no default.py; 29 settings across 2 categories: Subtitle Service, Subtitle Providers; offscreen=True batched items)
├── context.kanso/                # v1.0.51 standalone widget-aware context menu add-on (default.py with Home widget ActivateWindow navigation, 18 context items, RO info.db API client keys table `info`, 494 deduplicated studio PNGs/style + 21 genre PNGs)
├── scripts/                            # verify_all.py, qa_fast.py, e2e_v630_suite.py, release_addon.py, audit_function_coverage.py, test_kodi_installs.py (live log auditor lives in ../development.kanso/scripts/audit_onn_logs.py)
├── tests/                              # 1,412 pytest main tests across 137 files + 140 e2e_v630_suite.py tests (dual Kodi 21/22 mocks, AST/quality/doc lints, 576-title dataset)
└── docs/                               # README.md, FEATURES.md, INTEGRATIONS.md, ARCHITECTURE.md, CONFIGURATION_GUIDE.md, DATA_MODELS_AND_STATE.md, ROUTING_AND_UI_MAP.md, ALGORITHMS_AND_LOGIC.md, SCRAPERS_AND_EXTRACTORS.md, PLANS.md, TESTING.md, TESTS.md, AUTOMATION.md, CONCERNS.md
```

---

## 2. Scraping, Filtering & Relevance Pipeline

```mermaid
flowchart LR
    A["MetaBrowser.get_sources()"] --> B["pages/__init__.py<br/>ThreadPoolExecutor (<=30s)"]
    B --> C["Torrent Scrapers<br/>nyaa, animetosho, torrentio,<br/>nekobt, bitsearch, piratebay"]
    B --> D["Embed & Usenet<br/>hianime, anikoto, animepahe,<br/>wco, gogoanime, easynews"]
    C --> E["Direct <-> Alt Host Fallback<br/>+ Parallel show_pack"]
    E --> F["source_utils.filter_sources()<br/>+ expand_sequel_season_aliases()"]
    F --> G["Single Batched<br/>Debrid().torrentCacheCheck()"]
    G --> H["part_filter.filter_sources()<br/>(Chinese hardsub / part / batch)"]
    D --> H
    H --> I["sortSources()<br/>Audio filter -> 4-Tier Relevance Gate -> Series Profile Precedence -> Quality/Size"]
```

Key design principles:
- **Zero-`soupsieve` HTML parsing**: Kodi's bundled `beautifulsoup4` omits `soupsieve`; all scrapers exclusively use `.find()` / `.find_all()`.
- **Parallel single-batch scraping (`nyaa.py`, `animetosho.py`)**: Episode queries and `show_pack` queries run in one `utils.parallel_process` pass, deduplicate candidate hashes, and execute a single batched `Debrid().torrentCacheCheck()` so scrapers complete in ~3–4s well inside a 15s `general.timeout`.
- **Automatic direct ↔ `translate.goog` failover & AnimePahe mirror rotation**:
  - Torrent scrapers (`animetosho.net` ↔ `animetosho-net.translate.goog`, `nyaa.si` ↔ `nyaa-si.translate.goog`) transparently retry the opposite host and sticky-switch for the remainder of the scrape on HTTP errors or missing containers.
  - **AnimePahe (`animepahe.py`)** rotates across healthy `animepahe_mirrors` and `translate.goog` (`BrowserBase._get_request()` query-param safe) with a **900s** per-mirror cooldown instead of a 60-minute single-host lock, while preserving FlareSolverr solving on Cloudflare 403 when enabled.
  - **GogoAnime (`gogoanime.py`)** is toggled via `provider.gogo` / `provider.gogoalt` alongside `hianime`, `anikoto`, `animepahe`, and `watchnixtoons2`.
- **Unified 0–200 scoring (`source_utils.score_title_candidate`) & Series Playback Profile Strict Precedence**:
  - Exact matches (`>=140`), aliases (`140`), approved descriptors (`115–125`), and strict rejection of derivatives/wrong seasons (`<=40`). Sequel season aliases (`expand_sequel_season_aliases`) are applied both pre-Debrid (`filter_sources`) and post-Debrid (`sortSources`).
  - Inside `sortSources()`, explicit per-series `preferred_group` (multi-select, intra-tier `+25` boost with configurable `Equal Boost` vs `Strict Selection Order` tie-break) and `preferred_provider` overrides take strict precedence over global release-group settings and SmartPlay `last_played_profile` when matching sources exist, and fall back safely to available candidates whenever an override or `excluded_groups` filter yields 0 matches.
- **Unified Adaptive Circuit Breaker (`kanso_service.circuit_breaker` / `domains.AdaptiveCircuitBreaker`)**: Tracks failures across all provider classes (`torrent`, `embed`, `subtitle`, `metadata`, `debrid`) using exponential cooldown tiers (`300s` $\rightarrow$ `900s` $\rightarrow$ `3600s`), `HALF_OPEN` recovery probes, and `Window(10000)` persistence (`pages.circuit_breaker` / `ScraperCircuitBreaker` aliased cleanly).
- **HTTP Transport, WAF, Query Joining & Memory Guard Resilience**:
  - Cast timeouts via `float(timeout)` (never `int(timeout)`), join parameters with `'&' if '?' in url else '?'` (`domains.join_url()` for `translate.goog` `?_x_tr_*`), probe redirects with `Range: bytes=0-0` + `limit=1`, normalize base URLs with `.rstrip('/')` and smart quotes before slugging, and parse JSON strictly via `kanso_service.safe_json` (`control.safe_json()` / `control.loads_json()` / `r.json(default={})`).
  - Probe TCP port `443` HTTPS endpoints before port `53` in `control.is_internet_available()`. Protect `AdaptiveCircuitBreaker` from false escalation during device Wi-Fi/DNS dropouts via the shared 15s `ConnectivityGate` (`>= 2` distinct failing hostnames within 5s or failed internet probe; `kanso.dns_gate_until`), while isolating parallel subtitle provider queries via `client.bypass_connectivity_gate()` so dead subtitle hosts cannot trip the global DNS gate. Use `'returnOnlyCookies': False` for FlareSolverr JA3/JA4 TLS parity with fast-fail on hard Cloudflare WAF blocks.
  - Record bounded (`<= 20` samples) per-provider scrape latency p90 metrics for conditional embed-grace extensions when cached torrent yield is `0`, guard debrid quota saturation (`debrid.quota_guard`, `NF-17`) with opt-in Tier-3 Lazy Top-N probing (`debrid.lazy_cache_probe`), and emit single-line `KANSO_METRIC` telemetry events (`kanso_service.metrics`) aggregated by `../development.kanso/scripts/audit_onn_logs.py`.
  - **Hardware-Aware 32-Bit ARM `MemoryWatermarkGuard` (`control.enforce_memory_watermark()`, `C-37`/`C-55`/`C-59`)**: Enforces `900 MB` RSS / `2600 MB` VmSize on `<= 2500 MB` RAM streaming sticks, automatically scaling to `960 MB` RSS / `2900 MB` VmSize on `> 2500 MB` RAM (`3 GB+`) 32-bit hosts when the `900 MB` `general.memory_watermark_mb` default is preserved, with a critical tier (`kanso.memory_critical`), guarded SQLite `VACUUM` deferral, 60s `service.kanso` active watchdog + `default.py` route-exit check, and `< 85%` hysteresis recovery.
  - Process WCO SUB/DUB sequentially (`inc/embed/index.php` + `/ad-verify`), retain multi-server fallback lists, check `Goldenfreddy0703/Otaku` history/PRs and evaluate `tmdb_mapping_match()` before fuzzy matching, keep `BrowserBase`/`AniListBrowser`/`MalBrowser`/`OtakuBrowser` signatures synced, reject proxy-only scrapers, and keep defunct scrapers (`animixplay`, `aniwave`, `animekai`) as 0ms `[]` stubs.
- **Per-Series `episode_offset` Isolation (`MetaBrowser.get_sources`)**: Applies `series_overrides.episode_offset` strictly to outbound scraper `actionArgs['episode']` while keeping `canonical_episode` untouched for local history and remote watchlist scrobbling.

---

## 3. Playback, Zero-Wait Binge, UI Safety & Subtitle Intelligence v2

- **Zero-Wait Pre-Resolved Playback & Mid-Stream Failover**:
  - During active playback, `WatchlistPlayer` pre-scrapes and pre-resolves the next playable episode (pruning failing lead candidates in `resolve_silent()` and saving the remaining list via `database.set_episode_sources()`), bypassing scraping entirely when a cached season pack covers the next episode.
  - Mid-stream failover (`_attempt_midstream_failover`, `NF-11`) rotates to backup candidates on `startup_error`, `premature_eof`, `playback_error`, or `buffer_stall` (`stagnant_cycles >= 6`, i.e. 30s stalled playback). When `buffer_stall` occurs with `0` backup candidates available, `AdaptiveCircuitBreaker` is intentionally not tripped so Kodi can reconnect cleanly.
- **Filler/Canon Badges, Shared Filler Map & Kodi Autoplay-Next Replacement**:
  - `endpoints/anime_filler.py:classify_filler_tag()` and `indexers/__init__.py` append colorized `[CANON]` / `[MIXED]` / `[FILLER]` / `[RECAP]` badges (`interface.filler.badges`, defaulting untagged episodes in sparse filler-mapped shows like *Bleach* to `Canon`).
  - `WatchlistPlayer._ensure_otaku_playlist()` detects when Kodi's `videoplayer.autoplaynextitem` setting pre-populates `PLAYLIST_VIDEO` with unfiltered directory episodes (`playList.size() > 1`), trims trailing items after the current position via `Playlist.Remove` JSON-RPC, and rebuilds through `build_playlist()` with Series Playback Profile / global filler filtering applied (guarded by `kanso.playlist.built_mal_id`).
  - `WatchlistPlayer` shares `_load_merged_filler_map()` (combining `mappings.db` `filler_ranges` + `indexers.get_show_filler_data()`) and `_get_next_playable_episode()` identically across `build_playlist()`, `_trigger_background_prescrape()`, and binge-mode `Up Next` notifications (`Skip Filler & Recap` vs `Skip All Including Mixed`, preserving the queue if all remaining episodes would be skipped).
  - On playback stop/end, `WatchlistPlayer._refresh_widgets_on_stop()` calls `control.clearSettingsCache()` and `control.execute('Container.Refresh')` to refresh Kodi Home Screen widgets.
- **Chapter Priority & EOF-Safe Seeking**:
  1. Native Kodi 22 demuxer chapters (`Player.GetChapters` JSON-RPC) — queried first, decoupled from `ffprobe`.
  2. Pre-probed container chapters (`ffprobe_chapters.attach_to_linkinfo`).
  3. AniSkip / Anime-Skip / IntroDB community timestamps (with per-series `intro_offset_s` / `outro_offset_s` adjustments from `series_overrides`).
  - `WatchlistPlayer._safe_seek_time()` checks active playback and absorbs Kodi's `"not playing any media file"` `RuntimeError` across intro/outro auto-skip seeks in `_run_unified_episode_monitor()`, preventing aborted `keepAlive()` cleanup and `CPythonInvoker` thread leaks.
- **Skin Shortcuts & Modal Dialog Protection (`control.draw_items`)**:
  - `closeAllDialogs()` is removed from `control.draw_items()`, and `is_interactive_video_nav()` guards `closeBusyDialog()`, `Container.SetViewMode()`, smart-scroll `wait_loop`, `widgets.delay`, and post-upgrade `change_log` popups whenever a directory is enumerated via `Files.GetDirectory()` from `script.skinshortcuts`, Home widgets, or while a modal dialog is open.
- **Kodi 22 External Subtitle Contract & Subtitle Intelligence v2 (`embed_extractor.py`, `subtitles/`, `service.subtitles.kanso`)**:
  - **8 Online Providers**: `opensubtitles`, `subdl`, `subsource`, `podnadpisi`, `bsplayer`, `addic7ed`, `jimaku` (Japanese-only short-circuit via `anilist_id -> mal_id -> kitsu_id -> title`), and `animetosho` (`.ass`/`.srt`/`.xz` attachment extraction).
  - **Auto-Download, Season Pack Demotion & S1E21+ Search**: `MAX_AUTO_ATTEMPTS = 10` (with URL deduplication & per-candidate rejection diagnostics), `MAX_PACK_ATTEMPTS = 3`, Season Pack demotion (`score -= 0.5`; non-pack `auto_identified` results ranked and attempted strictly before Season Packs), S1E21+ multi-season fallback search across OpenSubtitles, SubDL, SubSource, standalone episode-number matching, and AnimeTosho 3-digit zero-padded + title/episode fallback, all isolated via `client.bypass_connectivity_gate()`.
  - **Series Playback Profile Precedence**: `_trigger_auto_subtitle_download()` honors explicit per-series `sub_lang` / `sub_mode` overrides even during English Dub playback, while sparse `<45`-cue Signs-only embed `.vtt` sidecars (`kanso.embed_sub_signs_only`) auto-upgrade to Full Dialogue when requested.
  - **Kodi 22 Parser Contract & SDH Stripping**: Aligned with `CDVDFactorySubtitle::CreateParser()` — strips UTF-8 BOM + leading whitespace to byte 0, validates `.vtt`/`.srt`/`.ass` cues, auto-promotes hour-less VTT cues, rejects HTML/JSON/cue-less stubs with origin fallback even on HTTP 200 error bodies, and registers `special://temp/` URIs in `g_directoryCache` via `control.atomic_write_text(..., vfs_path=...)` (`os.listdir()` in `del_subs()`, never `xbmcvfs.listdir()`). `subtitles/download.py:strip_sdh_hearing_impaired_tags()` (`subtitles.strip_sdh_tags`) strips SDH brackets/speaker prefixes while preserving ASS `{...}` override tags.
  - **Chapter-Aligned Calibration & Kodi `SubtitleDelay` Persistence**: `detect_chapter_aligned_subtitle_offset_ms()` (`subtitles.auto_calibrate_chapters`) handles bounded `±3s..±12s` shifts including OP-at-0s (`intro_start <= 2.0s`) leading OP-end gap alignment with ASS Title/Sign false-positive guards, synchronized with async `AniSkip`/chapter markers. User in-player Kodi OSD `SubtitleDelay` adjustments are read strictly read-only (`?mode=ro`) from `MyVideos*.db` (`settings.SubtitleDelay`) on playback stop/end and persisted non-destructively via `database.update_series_sub_offset()` without clobbering other series overrides or double-shifting on replay.
  - **Manual OSD HLS Render Nudge**: `service.subtitles.kanso/service.py:_nudge_hls_subtitle_render(delay_s=0.35)` runs `showSubtitles(True)` + a `-0.25s` micro-seek (`cur_t > 5.0`) on `action=download` so `inputstream.adaptive` HLS streams flush and display manually downloaded subtitles immediately.

---

## 4. SQLite Concurrency, Service Lifecycle, Low-RAM & Watchlist Sync Architecture

| Database | Mode | Notes |
|---|---|---|
| `cache.db`, `search.db`, `malSync.db` | Read-Write WAL | `malSync.db` (`SyncDatabase.SCHEMA_VERSION = '1.0.17'`) stores `shows`, `episodes`, `shows_meta`, `show_data`, `watchlist_cache`, `watchlist_activity`, `anilist_enrichment`, `activities`, `series_overrides` (11-row `SeriesProfileDialog`), `scrobble_retry_queue`, and SQL view `v_watchlist_items`. `SyncDatabase._ensure_column_migrations()` runs `PRAGMA table_info` + `ALTER TABLE` unconditionally on startup so mid-sprint columns never drift. |
| `mappings.db`, `anime_metadata.db` | Read-Only URI (`?mode=ro`) | `database.anime.kanso` v2.8 dual static reference databases synced by `kanso_service.sync` (`update_mappings_db()` / `update_metadata_db()`) with `.xz`/`.gz`, ETag + SHA-256 verification, `PRAGMA quick_check(1)` staging, `.bak` backup, and automatic corruption rollback. Skips write PRAGMAs and WAL checkpoints while enforcing `PRAGMA mmap_size = 0` on `is_low_memory()` (`C-37`). |
| `info.db`, `MyVideos*.db` | Read-Only URI (`?mode=ro`) | `context.kanso/info.db` stores API client keys in table `info` for concurrent read-only access; Kodi's highest-numbered `MyVideos*.db` is queried strictly read-only (`?mode=ro`) for `settings.SubtitleDelay` persistence into `series_overrides`. |

- **Background Service Lifecycle & Cross-Addon Settings Routing (`service.kanso v1.3.4`)**:
  - **Startup Order**: Runs self-contained pre-prune raw-XML migration (`kanso_service.migration` for 30 `SERVICE_SETTING_IDS` + 24 `SUBTITLE_SETTING_IDS`, zero plugin imports), waits up to **30s** (`1s` abort-responsive ticks) via `_locate_otaku_plugin_path(require_registered=True)` until Kodi's `AddonManager` registers `plugin.video.kanso`, and guards plugin module imports via `_import_plugin_modules()` 15s abort-responsive retry loop (evicting only newly loaded partial modules).
  - **Transparent 3-Way Settings Routing**: `ui/control.py` transparently routes setting reads/writes across `plugin.video.kanso` (10 categories / 431 settings), `service.kanso` (3 categories / 62 settings), and `service.subtitles.kanso` (2 categories / 29 settings), with live mtime/size watchers bumping `kanso.service_settings_epoch` and `kanso.subtitle_settings_epoch`.
  - **Deterministic Teardown (`<2s`)**: `_shutdown_cleanup()` detaches `multipage_worker.monitor`, joins background workers (`<= 1s`), executes passive WAL checkpoints, closes `kanso_service.sqlite_pool`, releases `SettingsRouter` + `sync` standalone proxies via `control.release_kodi_proxies()`, and calls `gc.collect()` to guarantee zero `CPythonInvoker` SWIG leak warnings.
- **Diagnostics Hub & Cross-Invoker Hydrated Telemetry (`ui/diagnostics_telemetry.py`, `windows/diagnostics_hub.py`, `diagnostics_hub.xml`)**:
  - Consolidates all 15+ diagnostic, cache, 6-DB (`cache.db`, `malSync.db`, `search.db`, `mappings.db`, `anime_metadata.db`, `info.db`), watchlist, and backup/reset tools into a 6-category Settings-style `BaseWindow` modal.
  - Under `<reuselanguageinvoker>false</reuselanguageinvoker>`, dashboards always hydrate via `circuit_breaker.get_snapshot()` and `domains.get_failed_mirrors()`, separate live network scrapes (`scraper_analytics_v2` `p50`/`p90`, hit rate, empty, errors) from cache hits via thread-local `database.was_last_get_cache_hit()`, and report accurate provider/metadata/debrid cache rows via `database.get_cache_breakdown()`.
- **Multi-Tracker Conflict Engine & Drift Auditor (`WatchlistFlavor/` & `WatchlistIntegration.py`)**: Resolves multi-tracker progress using `watchlist.sync.conflict_policy` (`0=highest_progress`, `1=primary_wins`, `2=latest_updated`), persists HTTP 429/5xx scrobble failures with `Retry-After` + exponential backoff into `scrobble_retry_queue` (replayed in `kanso_service.daemon`), exposes `watchlist_telemetry`, and provides `watchlist_drift_auditor` with dry-run mutation counts + confirmation dialogs.
- **64 KB Window Property Ceiling**: `BaseWindow`/`_WindowProxy.setProperty` enforces `<= 65,536` UTF-8 bytes; `TextViewerXML._fit_window_property_text()` truncates large `news.txt`/`changelog.txt` payloads cleanly on a line boundary `<= 60,000` bytes; large datasets reside in SQLite WAL tables.
- **Modal Dialog Cleanup & Tri-Profile Backup**: Every `WindowXML` / `WindowXMLDialog` is disposed via `run_modal()` / `try ... finally: dlg.close(); del dlg`, and `SettingsBackupDialog` / `settings_manager.py` backs up and restores all three configurable add-ons alongside `series_overrides` profiles.

---

## 5. Dual Kodi 20/21 & Kodi 22 Testing Architecture

- **Unified Multi-Silo Gate (`scripts/verify_all.py`)**: Shared identically by local development, GitHub Actions CI (`.github/workflows/ci.yml`), release CI (`.github/workflows/release.yml`), and `scripts/release_addon.py`. Runs expanded Ruff (`E9,F63,F7,F82,F811,F405,F541`), `compileall`, the **1,478+** pytest main tests + **140** `e2e_v630_suite.py` tests under strict project warnings-as-errors (`-W error::DeprecationWarning:resources -W error::ResourceWarning:resources`), and `audit_function_coverage.py --fail-below 95` (**172/172** source files / **2,517** functions, **100.00%** live function coverage, 100% module coverage). See [TESTING.md](TESTING.md) and [AUTOMATION.md](AUTOMATION.md).
- **Hermetic Offline Suite (`tests/`)**: `tests/conftest.py` blocks live sockets and provides `MockWindowXMLDialog` lifecycle hooks (`onInit`, `onAction`, `onClick`, `onFocus`); `tests/kodi_profile.py` simulates both Kodi 21 (`MockInfoTagVideo21`, ISO 639-2 `jpn`/`eng`, empty `Player.GetChapters`) and Kodi 22 (`MockInfoTagVideo22`, strict SWIG non-null contracts, BCP 47 `ja`/`en`, native chapters) with real `settings.xml` schema validation across all 3 settings-bearing add-ons (`522` settings) and real **43-template** 1080i skin XML control checks. `tests/lint/` enforces AST invariants (`test_ast_integrity.py`, including zero plugin/3rd-party imports inside all 10 `kanso_service` leaf modules), anti-placeholder test quality (`test_suite_quality.py`), and rule/skill/doc drift (`test_docs_and_customizations.py`).
- **Headless Flatpak E2E (`scripts/test_kodi_installs.py` & `scripts/kodi_e2e_mock_server.py`)**: Runs real `tv.kodi.Kodi//stable` (21.3) and `tv.kodi.Kodi//beta` (22.0) under `xvfb-run` with an ephemeral loopback mock server serving Range-capable MKV streams (`sample_chapters.mkv`), external subtitles, and mock APIs.

---

## 6. Correlated Metadata DB Flow (`control.metadataDB`)

`database.anime.kanso` v2.8 release (`anime_mappings.db.xz`, `anime_metadata.db.xz`, `manifest.json`) -> `kanso_service.sync.update_mappings_db()` / `update_metadata_db()` (ETag + SHA-256 + `PRAGMA quick_check(1)` + `.bak` rollback) -> `resources/lib/ui/database.py` (`get_metadata_db_info()`, `get_offline_anime_metadata()`, `enrich_rows_from_metadata_db()`, `metadata_fts` search) -> `ui/utils.allocate_offline_mapping_items()` (synopsis, `mpaa`, trailer, banner), `OtakuBrowser.database_update_show()` offline fallback, and `routes/tools.py` System Health (`Correlated Metadata` row).
