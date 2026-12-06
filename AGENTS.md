# plugin.video.kanso Development & Engineering Rules

Authoritative engineering invariants and operational mandates for `plugin.video.kanso` (`plugin.video.kanso`, `service.kanso`, `context.kanso`, and `service.subtitles.kanso`). See [docs/README.md](docs/README.md) for the full docs index ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATA_MODELS_AND_STATE.md](docs/DATA_MODELS_AND_STATE.md), [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md), [docs/PLANS.md](docs/PLANS.md), [docs/TESTING.md](docs/TESTING.md), [docs/AUTOMATION.md](docs/AUTOMATION.md), [docs/CONCERNS.md](docs/CONCERNS.md)), and `.agents/skills/` for operational runbooks.

---

## 1. Repository Architecture & Module Boundaries
- **`plugin.video.kanso/`** (`v6.11.0`): Primary video add-on for Kodi 20 (Nexus), 21 (Omega), and 22 (Piers); `default.py` (deferred changelog via `RunPlugin`), thin backwards-compat `service.py` shim, `resources/lib/` (`ui/` delegating leaf primitives to `kanso_service`, `ui/diagnostics_telemetry.py`, `Main.py` with 12-item Tools Menu, `routes/` incl. `tools_{auth,db,settings,diagnostics}.py`, `pages/`, `debrid/`, `endpoints/`, `WatchlistFlavor/`, `subtitles/`, `windows/` incl. `diagnostics_hub.py`), **43** 1080i skin XMLs, and **431** settings (312 visible + 119 level-4) across 10 categories.
- **`service.kanso/`** (`v1.3.4`): Background daemon (`xbmc.service`) + shared module (`xbmc.python.module`, `resources/lib/kanso_service/`) owning `daemon.py`, **62** background/cache/maintenance/solver settings (53 visible + 9 level-4 across 3 categories), and **10** AST-enforced zero-plugin / zero-3rd-party leaf modules (`migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`).
- **`context.kanso/`** (`v1.0.51`): Standalone widget-aware context add-on (`_resolve_widget_mal_id()`, `_open_plugin_directory()` using `ActivateWindow(Videos,...,return)` on Home widgets vs `Container.Update(...)` inside `MyVideoNav`, `RunPlugin` for modals, RO `info.db`, 494 deduplicated studio PNGs/style, 0 collisions).
- **`service.subtitles.kanso/`** (`v1.1.2`): Native `xbmc.subtitle.module` service bridging VideoOSD to the 8-provider engine (`OpenSubtitles`, `SubDL`, `SubSource`, `Podnadpisi`, `BSPlayer`, `Addic7ed`, `Jimaku`, `AnimeTosho`) and owning **29** subtitle settings (2 categories: `SubtitleService`, `SubtitleProviders`).
- **Acyclic Quad-Addon DAG (`C-27`) & Cross-Addon Pinning (`C-28`)**: Companion add-ons must NEVER `<import addon="plugin.video.kanso"/>`. Keep `ADDON_ID`, `SERVICE_ADDON_ID`, and `SUBTITLE_ADDON_ID` statically pinned in `control.py`, with `kanso.{service,subtitle}_settings_epoch` + mtime cache sync.
- **`tests/`**: Hermetic offline suite (`conftest.py` socket guard + SWIG mocks, `tests/kodi_profile.py`, `unit/`, `integration/`, `lint/`, `e2e_v630/`, `fixtures/`).

---

## 2. Workspace Governance & Network Boundaries
- **Execution & Git Baseline**: Run `plugin.video.kanso` commands from `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso`. All automated git commits must pass `--no-gpg-sign` and tags `--no-sign`. Never escape above `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso/` or write `/tmp/` detours. Never push commits/tags without explicit user approval.
- **In-Session Execution Fallback**: If subagent quota is exhausted (`429 RESOURCE_EXHAUSTED`) or the user requests in-session work, execute all synthesis and verification directly in-session without spawning `/teamwork`.
- **Two-Stage Concern Lifecycle & Read-Only Production Telemetry**:
  - **100% Read-Only Production (`10.13.0.16`)**: Audit ONN `10.13.0.16` strictly via `python3 scripts/audit_onn_logs.py --concerns docs/CONCERNS.md` (HTTP GET `/tail?offset=<N>`, timestamp-primary `Last line reviewed` cursor durable across Kodi restarts + same-session byte offset fast-path). Zero writes, sideloads, or restarts.
  - **Lifecycle Graduation**: Local headless Kodi 21/22 fixes (`scripts/test_kodi_installs.py`) graduate to **`FIXED_VERIFIED_LOCAL_E2E`**, and advance to **`PRODUCTION_CONFIRMED`** only after passive read-only `audit_onn_logs.py` observation post-CDN update. Keep `C-11` (subtitle parser) vs `C-14` (Premiumize CDN `peer(56)`) separated.

---

## 3. Deployment & Addon Release Pipeline Mandate
- **Target Device Non-Interference**: Never push files via ADB, trigger `UpdateAddonRepos`, mutate device `Addons33.db`, or send remote control/update commands to live user hardware (`10.13.0.16`). The release boundary strictly ends at GitHub Releases + CDN sync (`https://kanso-project.github.io`).
- **Single-Command Release Orchestrator (`scripts/release_addon.py`)**:
  - Publish releases via `python3 scripts/release_addon.py --bump patch --title "<Banner <=32 chars>" -m "<Bullets>"` (or `--dry-run` / `--verify-tag vX.Y.Z`).
  - Keep `news.txt` horizontal `=`/`-` dividers `<= 32` characters so lines fit inside `textviewer.xml` (`<width>600</width>`) without wrapping.
  - If Step 2 pre-flight fails after Step 1 bumped metadata, run `git checkout -- plugin.video.kanso/{addon.xml,news.txt,changelog.txt}` before retrying `--bump patch`.

---

## 4. Dual Kodi 20/21 (Nexus/Omega) & Kodi 22 (Piers) Compatibility
- **`InfoTagVideo` & SWIG Contracts**: Use `vinfo = li.getVideoInfoTag()` typed setters (never `ListItem.setInfo()`). Guard Kodi 22+ setters (`setOriginalLanguage`, `setTagLine`, `setSeasonPlot`, `setAvailableFanart`, `setHdrType`) with `hasattr` + mirror via `li.setProperty(...)`. Explicitly coerce C++ args (`str(val or '')`, `int(val or 0)` — never `str(None)` / literal `'None'`). Filter artwork via `control.clean_art_dict(art)`.
- **Dual Language Matching**: Route audio/subtitle selectors through `is_language_match()` (BCP 47 `ja`/`en` + ISO 639-2 `jpn`/`eng`); keep `latin-1` last in encoding fallbacks.
- **Kodi 22 External Subtitle & VFS Contract (`C-11`/`C-29`/`C-30`/`C-32`/`C-33`)**: `embed_extractor.get_sub()` strips BOM/whitespace to byte 0, validates cues (`CDVDFactorySubtitle`), promotes hour-less VTT, rejects HTML/JSON stubs with origin fallback, and writes via `control.atomic_write_text(..., vfs_path='special://temp/...')`. Use `os.listdir()` (never `xbmcvfs.listdir()`) in `del_subs()`, clear `kanso.embed_sub_signs_only`/`has_full_dialog` before `get_sub()`, use per-play `sub_tag` nonces, skip `del_subs()` on Zero-Wait transitions. `auto_download_subtitles()` skips `Mismatch` (`MAX_AUTO_ATTEMPTS = 10`, non-pack before `MAX_PACK_ATTEMPTS = 3`), aborts if not playing, runs OP-at-0s chapter calibration + RO `MyVideos*.db` `SubtitleDelay` persistence, requires `max_sub_ts > video_dur * 1.03` for 25fps PAL rescaling, and triggers `-0.25s` HLS nudge on manual OSD downloads.
- **Sort Contracts & Python 3.12–3.14 Hygiene**: Populate `li.setDateTime("YYYY-MM-DDTHH:MM:SS")` (`hasattr`-guarded) and `info['episodes']`. Zero PEP 594 removed stdlib imports; use `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` + `TLSVersion` bounds; cooperative `super().__init__()`; `None` sentinels instead of mutable defaults; `control.log()` instead of `print()`; keep `schedule_next_page_prefetch` a no-op.

---

## 5. Kodi C++ Settings Schema & Defensive Accessors
- Route all setting reads/writes through `control.py` (`getBool`, `getInt`, `getStr`, `getNumber`, `*List`). Guard module-load `xbmcaddon.Addon()` with static fallbacks for ZIP-upgrade transients.
- Coerce `settingid` and `value` with typed defaults *before* calling C++ `settings.set*` and *before* updating `_settings_cache` / `homeWindow`. Wrap all getters/setters in `try...except Exception:`.
- Derive dynamic setting prefixes (e.g., `EMBED_SKIP_PREFIXES`) from a single registry (`_EMBED_MODULES` in `pages/__init__.py`).
- Declare UI strings strictly within Kodi's `#30000`–`#30999` add-on range (`#31000+` is reserved for skins). Use `<level>4</level>` for internal settings, keep zero duplicate IDs, include new settings & `series_overrides` in `settings_manager.py`, and run `test_settings_schema_and_code_references.py` + `test_clean_settings.py`.

---

## 6. Memory Management & Low-RAM (1GB Android TV) Safeguards
- **64 KB UTF-8 Window Property Ceiling**: Reject payloads `> 65,536` UTF-8 bytes in `BaseWindow`/`_WindowProxy.setProperty`; large viewers (`TextViewerXML`) must line-boundary truncate via `_fit_window_property_text()` (`<= 60,000` B) and large datasets go in SQLite WAL `cache.db`.
- **Modal Disposal, Deferred ChangeLog & Mid-Upgrade SWIG Safety (`C-06`/`C-35`)**: Wrap `doModal()`/`.run()` in `run_modal()`/`try...finally: dlg.close(); del dlg`; return `control.exit_code()` on non-directory routes; never call `closeAllDialogs()` in `draw_items()`; stamp `changelog.version` only when the ChangeLog popup is eligible (ignoring benign `?content_type=video`/`?reload=...` params); guard companion probes with `is_addon_registered()` + soft `_AddonProxy` fallbacks + `_import_plugin_modules()` 15s retry (evicting only newly loaded partial modules); release `SettingsRouter`/`sync` proxies + `gc.collect()` on service teardown; scale 32-bit `MemoryWatermarkGuard` (`900/2600 MB` on `<= 2.5 GB`; `1152/3400 MB` on `> 2.5 GB`).
- **Non-Folder Flag for Modal Menu Items**: Menu items opening modals (e.g., `airing_calendar`, `diagnostics_hub`) must set `isFolder=False, isPlayable=False`.

---

## 7. SQLite Concurrency, Static Dictionaries & Self-Healing
- **In-Memory Locks Only**: Never create `*.db.lock` files. Use `threading.RLock()` and `execute_write_with_retry()` with jittered backoff (`10–150ms`).
- **Read-Only URI & Low-RAM `mmap_size=0` (`C-37`)**: `info.db` / `mappings.db` must default to `is_readonly=True` (`file:{abs_path}?mode=ro`, `uri=True`, `timeout=float(self.timeout)`), skip write PRAGMAs/WAL checkpoints, and key pools by `(abs_path, is_readonly)`. Enforce `PRAGMA mmap_size = 0` on **both** RW and RO pools whenever `control.is_low_memory()` is true.
- **Non-Destructive Column-Level Migrations**: Create tables idempotently via `SyncDatabase._create_all_tables()` and invoke `_ensure_column_migrations()` (`PRAGMA table_info` + `ALTER TABLE`) unconditionally on startup (independent of `SCHEMA_VERSION` equality so mid-sprint dev DBs never skip new columns such as `series_overrides.episode_offset`). Preserve `_quarantine_and_recover_db()` (using `SyncDatabase()`) and passive `PRAGMA wal_checkpoint(PASSIVE)` in `service.py`.
- **Resilient `mappings.db` Sync**: `service.update_mappings_db()` supports `.xz`/`.gz`, validates SHA-256 and `PRAGMA quick_check(1)` via `database.verify_sqlite_integrity()` before swap, keeps `mappings.db.bak`, and auto-restores on failure.

---

## 8. Kodi GUI WindowXML & Single Event Dispatch Protocol
- **Single Event Dispatch & `BaseWindow.close()`**: Never handle Action IDs `7`, `100`, or double-click inside `onAction()` when `onClick(control_id)` exists; guard irreversible modal actions with an idempotency flag. Subclasses calling `BaseWindow.close()` must never set `self._win_closed = True` beforehand (causes `BaseWindow.close()` to return early without calling `super().close()`), and close tests must assert `xbmcgui.WindowXMLDialog.close` is invoked.
- **In-Place `ControlList` Updates**: Never call `list_control.reset()` to toggle/refresh rows (evicts C++ focus to index 0). Mutate `getListItem(idx)` in place, trim excess tail items via `removeItem(size - 1)` (guarded with `hasattr`), and restore `selectItem(pos)`. Retrieve control state *before* calling `self.close()`.
- **Skin XML & `<defaultcontrol>` Integrity**: Keep all **43** 1080i XMLs valid (`ElementTree`), handle Android TV Back `[9, 10, 92, 216]`, and omit `<defaultcontrol>` on dynamic-list dialogs (`anichart.xml`, `clear_cache.xml`, `diagnostics_hub.xml`, `download_manager.xml`, `menu_order.xml`, `settings_backup.xml`; call `setFocusId()` after populating).
- **Sort Methods & Pinning**: Register `"Default"` with `SORT_METHOD_UNSORTED` (never `SORT_METHOD_NONE`). Keep titles in `addSortMethod()` `labelMask` (`"%L"` / `"%H. %T"`) and metadata tokens (`%Y`, `%R`, `%E`, `%P`) strictly in `label2Mask`. Pin `Next Page` (`SpecialSort="bottom"`) and filter rows (`SpecialSort="top"`).
- **Headless Kodi 22 Captures**: In `Window 10140` (Settings), send `Input.Left` before iterating sidebar categories. Capture Xvfb screenshots with `import -window root -quality 92 <path>`.

---

## 9. Responsive Abort Loops & Teardown Safety
- Never execute `xbmc.sleep()` / `time.sleep()` >500ms in player, countdown, scraper, or service loops; use `control.monitor.waitForAbort(seconds)` or `<=200ms` ticks.
- **Always inspect `waitForAbort()`'s return value**: abort retries (`if control.monitor.waitForAbort(s): return None` / `break`) and skip delayed side effects (`sync_watchlist`, post-`RunPlugin` dialogs) when `True`.
- Bound scraper lifecycles (`self.canceled = True` in `finally`, check `abort_requested()`, cap timeouts `<=30s`).

---

## 10. Feature Preservation, Scraper Genericity & Playback Pipeline
*(Detailed scraper/embed flow: [docs/ARCHITECTURE.md §2–3](docs/ARCHITECTURE.md).)*
- **Zero-`soupsieve` BS4**: Never use `.select()` or `.select_one()` (AST lint enforced); use `.find()` / `.find_all()`.
- **Domain-Agnostic Scrapers & Parallel Single-Batch**: Never hardcode domains; derive origins via `urlparse`, `.rstrip('/')` bases, normalize smart quotes before slugging, and probe redirects with `Range: bytes=0-0` + `limit=1`. Torrent scrapers (`nyaa.py`, `animetosho.py`) must merge `show_pack` into `parallel_process`, deduplicate hashes before one batched `Debrid().torrentCacheCheck()`, and use thread-safe direct ↔ `translate.goog` failover (guarding `isinstance(status, int) and status >= 400`).
- **Scoring, Precedence & Sequel Alias Parity**: Filter via `isolate_show_title()` / `score_title_candidate()` (exact `>=140`, alias `140`, approved `115–125`, derivatives `<=40`), invoke `source_utils.expand_sequel_season_aliases()` in **both** `filter_sources()` and `sortSources()`, enforce Tier 0–3 relevance gating, honor Series Profile `preferred_group`/`preferred_provider` top precedence with safe 0-match fallbacks, and rotate AnimePahe mirrors + `translate.goog` (900s cooldown) + FlareSolverr CF 403.
- **Embeds, Chapters, Zero-Wait & Filler Parity (`C-34`/`NF-06`/`O-8`/`O-9`)**: Keep multi-server & category HTML fallbacks, WCO `inc/embed/index.php` + `/ad-verify`, synced `BrowserBase` subclasses, `tmdb_mapping_match()`, and defunct 0ms `[]` stubs. `Source Select` & `Rescrape` use `30s` timeout (`early_terminate=False`; `Rescrape` clears `season_pack` + `domains.clear_mirror_failures()`); `HiAnime._scrape_mirror()` caches `(mirror, mal_id) -> anime_id` 24h while `_resolve_anime_id()` stays uncached. Query `Player.GetChapters` first, prune dead leads in `resolve_silent()`, guard `buffer_stall` (`>= 6` cycles, no CB trip on 0 backups) & `_safe_seek_time()`, replace `autoplaynextitem` queues via `_ensure_otaku_playlist()`, share `_load_merged_filler_map()`/`_get_next_playable_episode()`, honor Series Profile subs over Dub, isolate `episode_offset` to `MetaBrowser.get_sources()`, refresh widgets on stop, and `%20`-escape `fanart.py` URLs.
- **Hydrated Cross-Invoker Telemetry & Adaptive Circuit Breaker (`NF-04`)**: Use `domains.adaptive_circuit_breaker` (`300s->900s->3600s` + half-open probes) across all providers. Under `<reuselanguageinvoker>false</reuselanguageinvoker>`, diagnostics/dashboards MUST hydrate via `circuit_breaker.get_snapshot()` and `domains.get_failed_mirrors()` (never read raw `_failures`/`_cooldown_until`), separate live `scraper_analytics_v2` `p50`/`p90` & hit rates from cache hits via `database.was_last_get_cache_hit()`, cover all 6 SQLite DBs in telemetry/integrity, and keep all moved Tools Menu legacy routes (`backup_settings`/`restore_settings`, etc.) wired alongside `diagnostics_hub`.

---

## 11. HTTP Transport, Debrid Resilience, Watchlists & OAuth
*(Full HTTP/WAF/Watchlist details: [docs/ARCHITECTURE.md §4](docs/ARCHITECTURE.md).)*
- Cast timeouts to `float(timeout)`; join query params via `domains.join_url()` (`'&' if '?' in url else '?'`); test TCP 443 before 53 in `is_internet_available()`; use `control.safe_json()` / `loads_json()` / `r.json(default={})` (never bare `json.loads()`).
- Use FlareSolverr `'returnOnlyCookies': False`, fail fast (`<500ms`) on hard Cloudflare IP blocks + 600s Turnstile cooldowns, probe direct CDNs first, retry HTTP 429/503 (`1–3s` jittered `Retry-After` on `waitForAbort()`), and drain persistent retries via `scrobble_retry_queue` in `service.py` (`NF-01`).
- Check OAuth expiry with a 300s buffer; batch AniList `idMal_in` in 50-item chunks; paginate `MediaListCollection`; recognize `WINDOW_VIDEOS` (`10025`); refresh watchlist cache only on Page 1; isolate Page 2+ sparse fields; require dry-run counts + `yesno_dialog` confirmation in `watchlist_drift_auditor` (`NF-08`).

---

## 12. Hermetic Testing, CI & Unified Verification Gate
- Tests must import `tests/conftest.py`, stay offline, validate Kodi 21/22 (`tests/kodi_profile.py`), assert consumer outcomes across all **522** settings (`test_all_settings_outcomes.py`), verify UI/routes (`KodiProfile('22', strict_skin_controls=True)`), and enforce a **2:1 negative/edge-to-happy ratio** on new `NF-*` code.
- **Linters (`tests/lint/`)**: `test_suite_quality.py`, `test_ast_integrity.py` (AST safety, `C-36` setting templates, acyclic 4-addon DAG, studio/asset bounds), and `test_docs_and_customizations.py` (`AGENTS.md` `< 19,500` soft / `< 22,000` hard cap, `--fail-below 95` parity, `CONCERN_PATTERNS`, `PLANS.md`, skill frontmatter, companion changelogs, `news.txt` `<= 32` chars).
- **Pre-Push Gates (`qa_fast.py`, `verify_all.py`, `e2e_v630_suite.py`)**: Fast: `python3 scripts/qa_fast.py`. Full: `python3 scripts/verify_all.py --fail-below 95` (single-pass PEP 669 `pytest`/`unittest` + 100% module coverage + strict `resources.*` warnings-as-errors; CI uses `--skip-coverage` on Python 3.11) + `python3 scripts/e2e_v630_suite.py`. See [docs/TESTING.md](docs/TESTING.md) and [docs/AUTOMATION.md](docs/AUTOMATION.md).

---

## 13. Automated Tag-Based Release & Dual-DB Sync
- **Single-Dispatch Release**: Commit cleanly (`--no-gpg-sign`) and run `python3 scripts/release_addon.py --bump patch --title "<Banner <=32 chars>" -m "<Bullets>"`. It bumps metadata, verifies 4-addon `<import>` parity, runs `verify_all.py --fail-below 95` + `e2e_v630_suite.py` concurrently with auto-rollback, commits/tags (`--no-sign`), pushes, watches CI, and verifies GitHub Release (4 ZIPs) + live CDN `https://kanso-project.github.io/`.
- **Dual DB Sync & Schema Probing**: `kanso_service.sync._maybe_sync_daily_mappings()` syncs `mappings.db` + `anime_metadata.db` (`.etag` + SHA-256 vs `manifest.json`) with `update.time.30` guard; UI enriches via `database.enrich_rows_from_metadata_db()` / `metadata_fts`. Always probe post-v2.7 columns via `PRAGMA table_info`/`sqlite_master`. Keep this file `< 22,000` bytes.
