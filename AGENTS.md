# `plugin.video.kanso` Development & Engineering Rules (`AGENTS.md`)

> **Master Rules:** Follow `../development.kanso/AGENTS.md` ([GitHub](https://github.com/Kanso-Project/development.kanso/blob/main/AGENTS.md)). Place optional machine-local notes (local test device IPs, Git signing preferences) in gitignored `AGENTS.local.md`. See [docs/README.md](docs/README.md) for the full docs index and `.agents/skills/` for operational runbooks.

## 0. Standalone Verification & QA Commands

```bash
# Fast incremental loop
python3 scripts/qa_fast.py --tests tests/unit/<target_test>.py

# Full parallel verification gate (pytest-xdist --workers auto, PEP 669 >= 95% func / 100% mod cov)
python3 scripts/verify_all.py --fail-below 95

# Pre-push 4-worker shard parity check + E2E suite
python3 scripts/audit_function_coverage.py --fail-below 95 --workers 4
python3 scripts/e2e_v630_suite.py

# Read-only live telemetry audit (from <workspace-root>/; requires KANSO_LOG_HOST or --host)
python3 ../development.kanso/scripts/audit_onn_logs.py --host "$KANSO_LOG_HOST" --concerns docs/CONCERNS.md --json -
```

---

## 1. Repository Architecture & Module Boundaries
- **`plugin.video.kanso/`**: Flagship Kodi 21 (`omega`) & Kodi 22 (`piers`) video add-on (`default.py`, thin `service.py` shim, `resources/lib/` with `Main.py`, `routes/` incl. `tools_{auth,db,settings,diagnostics}.py`, Discover Hub & 4 individual watchlist menu slots, `pages/` incl. **SeaDex** & **TsukiHime**, `debrid/`, `endpoints/`, `WatchlistFlavor/`, `subtitles/`, `windows/` incl. 5-view Source Select filter bar & `diagnostics_hub.py`), **43** 1080i skin XMLs, and **423** settings (`304` user `<level>1</level>`, `119` internal `<level>4</level>`) across 10 categories.
- **Companion Add-ons (Acyclic DAG `C-27` / `C-28`):**
  - **Don't** `<import addon="plugin.video.kanso"/>` or import `resources.*` from `plugin.video.kanso` in any companion (`service.kanso`, `service.scraper.kanso`, `service.kanso.megacloud`, `context.kanso`, `service.subtitles.kanso`).
  - **Do** keep `ADDON_ID`, `SERVICE_ADDON_ID`, `SUBTITLE_ADDON_ID`, and `SCRAPER_ADDON_ID` statically pinned in `control.py`, syncing via `kanso.{service,subtitle,scraper}_settings_epoch` + mtime cache.
- **`tests/`**: Hermetic offline suite (`conftest.py` socket guard + SWIG mocks, `tests/kodi_profile.py`, `unit/`, `integration/`, `lint/`, `e2e_v630/`, `fixtures/`).

---

## 2. Workspace Governance, Portability & Network Boundaries
- **Portability & Git Hygiene:** **Don't** commit local workstation paths, RFC 1918 LAN IPs, or write `/tmp/` detours when repo scratch/tempdirs work; never push commits or tags without explicit user approval. **Do** pass `--no-gpg-sign` on `git commit` and `--no-sign` on `git tag` in automated environments without GPG access.
- **Read-Only Telemetry & Non-Interference:** **Don't** push files via ADB, sideload builds, run `UpdateAddonRepos`, mutate `Addons33.db`, or restart any live Kodi test device. **Do** audit live devices strictly read-only via `../development.kanso/scripts/audit_onn_logs.py --host "$KANSO_LOG_HOST" --concerns docs/CONCERNS.md` (HTTP GET `/tail?offset=<N>`, durable `Last line reviewed` timestamp cursor).
- **Two-Stage Concern Graduation:** Fixes verified in local headless Kodi 21/22 (`scripts/test_kodi_installs.py`) graduate to **`FIXED_VERIFIED_LOCAL_E2E`**, and advance to **`PRODUCTION_CONFIRMED`** only after passive read-only `audit_onn_logs.py` observation post-CDN update. Keep `C-11` (subtitle parser) vs `C-14` (Premiumize CDN `peer(56)`) separated.

---

## 3. Release Pipeline & Metadata Parity
- **Releases:** Publish strictly via GitHub Releases + `https://kanso-project.github.io/`. Prefer `../development.kanso/scripts/kanso_release.py` (dependency-ordered multi-addon/channel releases, `[skip-repo-dispatch]` + single `batch_update`, Pages retry, live CDN check) and `kanso_status.py`; use `scripts/release_addon.py --dry-run` / `--verify-tag` for single-repo checks.
- **Smart-Classified `release.yml`:** Mechanical `.omega.N`/`.piers.N` merges (zero code diff vs `origin/main`) run the fast gate (~20s); bare `vX.Y.Z` tags and diverged channel hotfixes run full parallel `verify_all.py --fail-below 95` + `e2e_v630_suite.py`. Keep `news.txt` `=`/`-` dividers `<= 32` chars (`textviewer.xml`) and `changelog.txt` / `LICENSE.txt` LF, no BOM, `0644`.

---

## 4. Dual Kodi 21 (Omega) & Kodi 22 (Piers) Compatibility
- **`InfoTagVideo` & SWIG Contracts:** **Don't** call deprecated `ListItem.setInfo()` or pass `None`/`'None'` to C++ SWIG setters. **Do** use `vinfo = li.getVideoInfoTag()` typed setters, `hasattr`-guard Kodi 22+ setters (`setOriginalLanguage`, `setTagLine`, `setSeasonPlot`, `setAvailableFanart`, `setHdrType`) + mirror via `li.setProperty(...)`, coerce C++ args (`str(val or '')`, `int(val or 0)`), and filter art via `control.clean_art_dict(art)`.
- **Dual Language Matching:** Route audio/subtitle selectors through `is_language_match()` (BCP 47 `ja`/`en` + ISO 639-2 `jpn`/`eng`); keep `latin-1` last in encoding fallbacks.
- **Kodi 22 External Subtitle & VFS Contract (`C-11`/`C-29`/`C-30`/`C-32`/`C-33`):** `embed_extractor.get_sub()` strips BOM/whitespace to byte 0, validates cues (`CDVDFactorySubtitle`), promotes hour-less VTT, rejects HTML/JSON stubs with origin fallback, and writes via `control.atomic_write_text(..., vfs_path='special://temp/...')`. Use `os.listdir()` (never `xbmcvfs.listdir()`) in `del_subs()`, clear `kanso.embed_sub_signs_only`/`has_full_dialog` before `get_sub()`, use per-play `sub_tag` nonces, and skip `del_subs()` on Zero-Wait transitions. `auto_download_subtitles()` skips `Mismatch` (`MAX_AUTO_ATTEMPTS = 10`, non-pack before `MAX_PACK_ATTEMPTS = 3`), aborts if not playing, runs OP-at-0s chapter calibration + RO `MyVideos*.db` `SubtitleDelay` persistence, requires `max_sub_ts > video_dur * 1.03` for 25fps PAL rescaling, and triggers `-0.25s` HLS nudge on manual OSD downloads.
- **Sort Contracts & Python 3.12–3.14 Hygiene:** Populate `li.setDateTime("YYYY-MM-DDTHH:MM:SS")` (`hasattr`-guarded) and `info['episodes']`. Zero PEP 594 removed stdlib imports; use `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` + `TLSVersion` bounds; cooperative `super().__init__()`; `None` sentinels instead of mutable defaults; `control.log()` instead of `print()`; keep `schedule_next_page_prefetch` a no-op.

---

## 5. Kodi C++ Settings Schema & Defensive Accessors
- **Don't** read/write settings directly without coercion or declare UI strings outside `#30000`–`#30999` (`#31000+` is skin-reserved).
- **Do** route all reads/writes through `control.py` (`getBool`, `getInt`, `getStr`, `getNumber`, `*List`) with `try...except Exception:`, coerce `settingid`/values before C++ `settings.set*` and cache updates, guard module-load `xbmcaddon.Addon()` for ZIP-upgrade transients, derive `EMBED_SKIP_PREFIXES` from `_EMBED_MODULES` (`pages/__init__.py`), mark internal settings `<level>4</level>`, keep zero duplicate IDs, include new settings & `series_overrides` in `settings_manager.py`, and run `test_settings_schema_and_code_references.py` + `test_clean_settings.py`.

---

## 6. Memory Management & Low-RAM (1GB Android TV) Safeguards
- **64 KB UTF-8 Window Property Ceiling:** Reject payloads `> 65,536` UTF-8 bytes in `BaseWindow`/`_WindowProxy.setProperty`; line-boundary truncate `TextViewerXML` via `_fit_window_property_text()` (`<= 60,000 B`) and store large payloads in SQLite WAL `cache.db`.
- **Modal Disposal, Deferred ChangeLog & Mid-Upgrade SWIG Safety (`C-06`/`C-35`/`C-55`):** Wrap `doModal()`/`.run()` in `run_modal()`/`try...finally: dlg.close(); del dlg`; return `control.exit_code()` on non-directory routes; never call `closeAllDialogs()` in `draw_items()`; stamp `changelog.version` only when ChangeLog popup is eligible (ignoring `?content_type=video`/`?reload=...`); mark modal menu items `isFolder=False, isPlayable=False`; guard companion probes with `is_addon_registered()` + soft `_AddonProxy` + `_import_plugin_modules()` 15s retry; release `SettingsRouter`/`sync` proxies + `gc.collect()` on teardown (skipping `database`/`base_window` imports in `cleanup()`/`clean_memory()` unless already in `sys.modules`); scale 32-bit `MemoryWatermarkGuard` (`900/2600 MB` on `<= 2.5 GB`; `960/2900 MB` on `> 2.5 GB` with critical tier & guarded SQLite `VACUUM`).

---

## 7. SQLite Concurrency, Static Dictionaries & Dual-DB Sync
- **In-Memory Locks & RO Pools (`C-37`):** **Don't** create `*.db.lock` files. **Do** use `threading.RLock()` + `execute_write_with_retry()` (`10–150ms` jittered backoff), default `info.db`/`mappings.db`/`anime_metadata.db` to `is_readonly=True` (`file:{abs_path}?mode=ro`, `uri=True`), skip write PRAGMAs/WAL checkpoints on RO pools, key pools by `(abs_path, is_readonly)`, and enforce `PRAGMA mmap_size = 0` on both RW and RO pools when `control.is_low_memory()` is true.
- **Non-Destructive Column-Level Migrations:** Invoke `SyncDatabase._ensure_column_migrations()` (`PRAGMA table_info` + `ALTER TABLE`) unconditionally on startup (independent of `SCHEMA_VERSION`), preserve `_quarantine_and_recover_db()`, and run passive `PRAGMA wal_checkpoint(PASSIVE)` in background service loops.
- **Slim `v2.9` Daily/Weekly DB Sync:** `kanso_service.sync._maybe_sync_daily_mappings()` syncs `mappings.db` daily and slim `v2.9` `anime_metadata.db` weekly (short-circuiting via `manifest.json` `content_sha256` / `.etag`, validating SHA-256 + `PRAGMA quick_check(1)`, keeping `.bak` auto-restore). Enrich UI via `database.enrich_rows_from_metadata_db()` and probe post-v2.7 columns via `PRAGMA table_info`/`sqlite_master`.

---

## 8. Kodi GUI WindowXML, Event Dispatch & AutoWidget-Safe Lists
- **Single Event Dispatch & `BaseWindow.close()`:** **Don't** handle Action `7`/`100`/double-click in `onAction()` when `onClick(control_id)` exists, or pre-set `self._win_closed = True` before `BaseWindow.close()`. **Do** guard irreversible modal actions with an idempotency flag and assert `xbmcgui.WindowXMLDialog.close` in tests.
- **In-Place `ControlList` Updates:** **Don't** call `list_control.reset()` to refresh rows (evicts C++ focus to index 0). **Do** mutate `getListItem(idx)` in place, trim excess tail items via `removeItem(size - 1)` (`hasattr`-guarded), restore `selectItem(pos)`, and read control state before `self.close()`.
- **Skin XML, `<defaultcontrol>` & AutoWidget-Pure Leaf Lists:** Keep all **43** 1080i XMLs valid (`ElementTree`), handle Android TV Back `[9, 10, 92, 216]`, omit `<defaultcontrol>` on dynamic-list dialogs (`anichart.xml`, `clear_cache.xml`, `diagnostics_hub.xml`, `download_manager.xml`, `menu_order.xml`, `settings_backup.xml`), register `"Default"` with `SORT_METHOD_UNSORTED`, and pin `Next Page` (`bottom`) / filters (`top`). **Don't** inject `[Sort: ...]`/`[Filter: ...]` items into leaf anime listing directories (`By Year & Season`, Discover leaf lists); place `[Sort: ...]` controls on parent Discover/facet menus so AutoWidget groups stay pure anime lists.

---

## 9. Responsive Abort Loops & Teardown Safety
- **Don't** sleep `> 500ms` or ignore `waitForAbort()`'s return value.
- **Do** use `control.monitor.waitForAbort(seconds)` or `<= 200ms` ticks, abort retries and delayed side effects (`sync_watchlist`, post-`RunPlugin` dialogs) when `True`, set `self.canceled = True` in `finally`, check `abort_requested()`, and cap scraper timeouts `<= 30s`.

---

## 10. Scrapers, Scoring, Playback & HTTP Resilience
*(Deep-dive: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SCRAPERS_AND_EXTRACTORS.md](docs/SCRAPERS_AND_EXTRACTORS.md).)*
- **Zero-`soupsieve` BS4 & Domain-Agnostic Scrapers:** **Don't** call `.select()`/`.select_one()` or hardcode domains. **Do** use `.find()`/`.find_all()`, derive origins via `urlparse`, `.rstrip('/')` bases, normalize smart quotes, probe redirects with `Range: bytes=0-0` + `limit=1`, merge `show_pack` into `parallel_process` before one batched `Debrid().torrentCacheCheck()`, and maintain thread-safe direct ↔ `translate.goog` failover.
- **Scoring, Precedence & Filter Bar:** Filter via `isolate_show_title()` / `score_title_candidate()` (exact `>=140`, alias `140`, approved `115–125`, derivatives `<=40`), invoke `expand_sequel_season_aliases()` in both `filter_sources()` and `sortSources()`, enforce Tier 0–3 gating, honor Series Profile `preferred_group`/`preferred_provider` with 0-match fallbacks, keep consolidated SeaDex/TsukiHime routed via `pages/scraper_bridge.py` (`service.scraper.kanso`) + AnimePahe mirror rotation (`900s` cooldown), resolve deduplicated `context.kanso` icons via fallback-only `utils._ICON_ALIASES`, and enforce `Scrape UnCached Sources` across the 5-view Source Select filter bar. Prefer pure-Python `.torrent` bencoded `info.files` parsing over `libtorrent`.
- **Embeds, Chapters, Zero-Wait & Failover (`C-34`/`C-60`/`NF-06`/`O-8`/`O-9`):** Keep `Source Select` & `Rescrape` at `30s` (`early_terminate=False`), `HiAnime._scrape_mirror()` 24h `(mirror, mal_id) -> anime_id` cache while `_resolve_anime_id()` stays uncached, host-scoped `host:mal_id:lang` keys in `kanso.megaplay.dead` (never un-scoped `mal_id:lang` that lets one embed host poison another), `Player.GetChapters` first, `resolve_silent()` pruning, `buffer_stall` (`>= 6` cycles, no CB trip on 0 backups), `_ensure_otaku_playlist()`, `_load_merged_filler_map()`/`_get_next_playable_episode()`, isolated `episode_offset` in `MetaBrowser.get_sources()`, widget refresh on stop, and `%20`-escaped `fanart.py` URLs.
- **HTTP, Debrid, Watchlists & Telemetry (`NF-01`/`NF-04`/`NF-08`):** Cast `float(timeout)`, join params via `domains.join_url()`, test TCP 443 before 53, use `safe_json()`/`loads_json()`, pass `'returnOnlyCookies': False` to FlareSolverr, fail fast (`< 500ms`) on hard CF IP blocks + 600s Turnstile cooldown, retry HTTP 429/503 (`1–3s` jittered `Retry-After`), drain `scrobble_retry_queue`, refresh OAuth with 300s buffer, batch AniList `idMal_in` in 50-item chunks, refresh watchlist cache only on Page 1, require dry-run + `yesno_dialog` in `watchlist_drift_auditor`, and hydrate diagnostics via `circuit_breaker.get_snapshot()`/`domains.get_failed_mirrors()`.

---

## 11. Hermetic Testing, Linters & `pytest-xdist` Isolation
*(Full policy: [docs/TESTING.md](docs/TESTING.md), [docs/AUTOMATION.md](docs/AUTOMATION.md).)*
- Tests must import `tests/conftest.py`, stay 100% offline, validate Kodi 21/22 (`tests/kodi_profile.py`), assert consumer outcomes across all **522** settings (`test_all_settings_outcomes.py`), verify UI under `KodiProfile('22', strict_skin_controls=True)`, and enforce a **2:1 negative/edge-to-happy ratio** on new code.
- **Linters (`tests/lint/`):** `test_suite_quality.py`, `test_ast_integrity.py`, and `test_docs_and_customizations.py` (`AGENTS.md` `< 19,500` soft / `< 22,000` hard cap, `--fail-below 95` parity, portable docs/scripts check, `CONCERN_PATTERNS`, `PLANS.md`, skill frontmatter, companion changelogs, `news.txt` `<= 32` chars).
- **Worker Isolation:** Tests run via `pytest-xdist` (`--workers auto`) and must be worker-order-independent: realistic `conftest.py` stubs, autouse cleanup of transient `kanso.*` window props, 2-arg `getBool(k, default=False)` mocks, never mocking `_init_cache_table` before `database.get()`. Verify with `--workers 4` locally.
