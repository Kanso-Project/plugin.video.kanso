# plugin.video.kanso Data Models, SQLite Schemas & State Contracts

This reference documents every persistent SQLite database schema, in-memory `Window(10000)` / `Window(home)` property contract, JSON file format, and standardized internal Python dictionary schema across the quad-addon ecosystem (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, `context.kanso`).

> [!IMPORTANT]
> **SQLite Concurrency & Connection Pool Invariant**:
> - The thread-local SQLite connection pool lives in [`kanso_service/sqlite_pool.py`](../../service.kanso/resources/lib/kanso_service/sqlite_pool.py), wrapped by the plugin `SQL` context-manager adapter in [`ui/database.py`](../resources/lib/ui/database.py).
> - Read/write user databases (`malSync.db`, `cache.db`, `search.db`) open with `timeout=30.0`, `isolation_level=None`, `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL` (configurable `0=OFF` / `1=NORMAL` / `2=FULL` via `db.sqlite.synchronous`), `PRAGMA cache_size = -<cache_mb * 1024>` (`db.sqlite.cache_size_mb`, defaulting to 16 MB on low-RAM / 32 MB standard, and clamped to `<= 4 MB` with `PRAGMA temp_store = FILE` under 32-bit `kanso.memory_pressure`), `PRAGMA mmap_size` (`db.sqlite.mmap_size_mb`, forced to `0` on low-RAM / 32-bit hardware), and `PRAGMA temp_store = MEMORY` (`db.sqlite.temp_store_ram`). Heavy SQLite `VACUUM` operations defer to `PRAGMA wal_checkpoint(PASSIVE)` + `PRAGMA optimize` + `PRAGMA shrink_memory` when `control.should_defer_heavy_db_maintenance()` triggers on 32-bit ARM (`C-55`/`C-59`).
> - `PRAGMA busy_timeout = 250` is applied **only** during passive WAL checkpoints (`database.checkpoint_databases(truncate=False)`) so daemon shutdown never exceeds Kodi's 5s `CPythonInvoker` limit.
> - Static bundled/companion dictionary databases (`mappings.db`, `anime_metadata.db`, `info.db`, and Kodi's `MyVideos<NNN>.db`) **must** be opened via read-only URI (`file:<path>?mode=ro`), enforcing `PRAGMA mmap_size = 0` and `PRAGMA cache_size = -2048` (2 MiB cap) on low-memory / 32-bit hosts.
> - Connection caches partition handles by `(abs_path, is_readonly)` so read-only readers are never blocked or mixed with write transactions.

---

## 1. Read/Write User SQLite Databases (`special://profile/addon_data/plugin.video.kanso/`)

### 1.1 `malSync.db` (Core Metadata, Episodes, Watchlist & Scrobble State)
Managed by [`ui/database.py`](../resources/lib/ui/database.py) and [`ui/database_sync.py`](../resources/lib/ui/database_sync.py) (`SCHEMA_VERSION = '1.0.17'`). Schema migrations are version-gated via the `activities` table (`otaku_version`) and explicit `ALTER TABLE` column checks.

All serialized BLOB columns (`kodi_meta`, `meta_ids`, `art`, `data`) are written as **UTF-8 JSON bytes** via `database.dumps()`, with a restricted `_SafeUnpickler` legacy fallback in `database.loads()` that blocks unsafe pickle globals while keeping older profiles readable.

| Table / View | Primary Key / Unique Constraint | Columns & Types | Purpose |
|---|---|---|---|
| `activities` | `sync_id INTEGER PRIMARY KEY` | `sync_id INTEGER`, `otaku_version TEXT NOT NULL` | Tracks active `SCHEMA_VERSION` (`1.0.17`) and triggers automatic migrations in [`database_sync.py`](../resources/lib/ui/database_sync.py). |
| `shows` | `mal_id INTEGER PRIMARY KEY` (`UNIQUE(mal_id)`) | `mal_id INTEGER`, `anilist_id INTEGER`, `simkl_id INTEGER`, `kitsu_id INTEGER`, `kodi_meta BLOB NOT NULL`, `anime_schedule_route TEXT NOT NULL` | Core anime series directory. `kodi_meta` stores UTF-8 JSON bytes (`database.dumps()`; `_SafeUnpickler` legacy fallback) with `name`, `title_userPreferred`, `ename`, `synonyms`, `episodes`, `status`, `rating`, `plot`, `year`, `country`, `studio`, and `genre`. |
| `shows_meta` | `mal_id INTEGER PRIMARY KEY` (`UNIQUE(mal_id)`) | `mal_id INTEGER`, `meta_ids BLOB`, `art BLOB` | Cross-provider ID dictionary (`thetvdb_id`, `themoviedb_id`, `anidb_id`, `imdb_id`, `trakt_id`) and multi-provider artwork dictionary (`poster`, `fanart`, `clearlogo`, `clearart`, `banner`, `landscape`, `thumb`). |
| `episodes` | `FOREIGN KEY(mal_id) REFERENCES shows(mal_id) ON DELETE CASCADE`, `UNIQUE(mal_id, season, number)` | `mal_id INTEGER NOT NULL`, `season INTEGER NOT NULL`, `kodi_meta BLOB NOT NULL`, `last_updated TEXT NOT NULL`, `number INTEGER NOT NULL`, `filler TEXT`, `anidb_ep_id INTEGER` | Per-episode metadata (`number` = 1-based episode number). `filler` stores canonical classification (`Canon`, `Manga Canon`, `Anime Canon`, `Mixed Canon/Filler`, `Filler`, `Recap`). `kodi_meta` contains `info` (`title`, `plot`, `aired`, `rating`, `duration`, `episode`, `season`) and `image` (`thumb`, `fanart`). |
| `show_data` | `mal_id INTEGER PRIMARY KEY` (`UNIQUE(mal_id)`) | `mal_id INTEGER`, `data BLOB NOT NULL`, `last_updated TEXT NOT NULL` | Raw upstream show payload cache (Simkl/AniList/MAL episode list response) keyed by `mal_id` and ISO date `last_updated`. |
| `watchlist_cache` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `UNIQUE(service, status, item_order)` | `id INTEGER`, `service TEXT NOT NULL`, `status TEXT NOT NULL`, `mal_id INTEGER`, `item_order INTEGER NOT NULL`, `data BLOB NOT NULL`, `last_updated INTEGER NOT NULL` | Local SQLite cache for user watchlist rows per tracker (`mal`, `anilist`, `kitsu`, `simkl`) and status bucket (`current`, `completed`, `on_hold`, `dropped`, `plan_to_watch`, `next_up`). |
| `v_watchlist_items` *(SQL View)* | View over `watchlist_cache` | `id`, `service`, `status`, `mal_id`, `item_order`, `data`, `last_updated`, `title_en`, `title_romaji`, `score`, `total_episodes`, `episodes_watched`, `episodes_remaining`, `updated_at` | Normalized SQL projection using `json_extract()` across AniList, MAL, Kitsu, and Simkl JSON rows for SQL-level watchlist sorting and filtering without Python-side deserialization. |
| `watchlist_activity` | `service TEXT PRIMARY KEY` | `service TEXT`, `activity_timestamp TEXT NOT NULL`, `last_checked INTEGER NOT NULL` | Last upstream activity hash/timestamp per tracker to support conditional delta-sync without re-downloading unchanged lists. |
| `anilist_enrichment` | `mal_id INTEGER PRIMARY KEY` | `mal_id INTEGER`, `data BLOB NOT NULL`, `last_updated INTEGER NOT NULL` | Cached AniList GraphQL enrichment (`relations`, `recommendations`, `studios`, `characters`, `nextAiringEpisode`, `stats`). |
| `series_overrides` | `mal_id INTEGER PRIMARY KEY` | `mal_id INTEGER`, `audio_lang TEXT`, `sub_lang TEXT`, `sub_mode TEXT`, `preferred_provider TEXT`, `preferred_group TEXT DEFAULT ''`, `excluded_groups TEXT DEFAULT ''`, `intro_offset_s INTEGER DEFAULT 0`, `outro_offset_s INTEGER DEFAULT 0`, `episode_offset INTEGER DEFAULT 0`, `sub_offset_ms INTEGER DEFAULT 0`, `skip_filler_mode TEXT DEFAULT 'default'`, `updated_at INTEGER NOT NULL` | Per-series overrides (`SCHEMA_VERSION = '1.0.17'`) edited via `SeriesProfileDialog` (11-row multi-select editor, [`windows/series_profile.py`](../resources/lib/windows/series_profile.py)), `SourceSelect` 1-click Pin/Exclude, chapter-aligned calibration, and `database.update_series_sub_offset()` (updates `sub_offset_ms` without clobbering other columns). `sub_offset_ms` is clamped to **`±15,000 ms`** in the Series Profile UI and **`±30,000 ms`** (rounded to 50 ms steps) when persisted from Kodi's in-player subtitle delay (`WatchlistPlayer._persist_kodi_subtitle_delay()`). |
| `scrobble_retry_queue` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `UNIQUE(service, action, mal_id)` | `id INTEGER`, `service TEXT NOT NULL`, `action TEXT NOT NULL`, `mal_id INTEGER NOT NULL`, `episode INTEGER DEFAULT 0`, `status TEXT DEFAULT ''`, `score INTEGER DEFAULT 0`, `attempts INTEGER DEFAULT 0`, `next_retry_at INTEGER NOT NULL`, `last_error TEXT DEFAULT ''`, `created_at INTEGER NOT NULL` | Durable offline/429 retry queue for failed tracker scrobble and status-update mutations. Drained at startup and every 15 minutes by [`kanso_service/daemon.py`](../../service.kanso/resources/lib/kanso_service/daemon.py) via `WatchlistFlavor.process_scrobble_retry_queue()`. |

---

### 1.2 `cache.db` (TTL Response Cache, Debrid Hash Cache, Failover Context & Multipage Jobs)

| Table | Primary Key / Unique Constraint | Columns & Types | Purpose |
|---|---|---|---|
| `cache` | `key TEXT UNIQUE` (`ix_cache`, `ix_cache_date`) | `key TEXT UNIQUE`, `value TEXT`, `date INTEGER` | General 3-tier key-value cache (`RAM Window -> cache.db -> fresh API call` via `database.get(fn, duration_hours, *args)`) and >64 KB window-property overflow store. `value` stores either Python `repr()` strings parsed safely via `ast.literal_eval()` or raw JSON text; `date` is the Unix timestamp. |
| `debrid_cache` | `UNIQUE(hash, debrid)` (`ix_debrid_cache_expires`) | `hash TEXT`, `debrid TEXT`, `cached TEXT`, `expires INTEGER` | Managed by [`debrid/debrid_cache.py`](../resources/lib/debrid/debrid_cache.py). Stores verified debrid hash availability (`'True'`/`'False'`) per service with TTL governed by `cache.torrents.ttl` (default `24h`) and probabilistic expired-row pruning. |
| `multipage_jobs` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `job_key TEXT UNIQUE` | `id INTEGER`, `job_key TEXT UNIQUE`, `provider TEXT`, `browser_method TEXT`, `url_path TEXT`, `route TEXT`, `params TEXT`, `current_page INTEGER`, `target_page INTEGER`, `status TEXT`, `priority INTEGER DEFAULT 0`, `error_count INTEGER DEFAULT 0`, `last_error TEXT`, `created_at INTEGER`, `updated_at INTEGER` | Persistent job queue for background multipage catalog prefetching. |

> [!NOTE]
> **Canonical Namespaced Keys in `cache.db` (`cache` table)**:
> - `episode_sources_<mal_id>_<episode>` — Cached sorted source lists for an episode (`repr()` / `ast.literal_eval()`).
> - `season_pack_<mal_id>_<season>` — Cached verified season-pack candidate for binge reuse (`repr()` / `ast.literal_eval()`).
> - `last_played_<mal_id>` — Last successfully played source profile (provider, quality, release title, lang, type; 720h TTL) for SmartPlay consistency.
> - `runtime_map:<mal_id>` — Cached live AniZip/Simkl ID mapping overlay supplementing `mappings.db`.
> - `scraper_latency_samples_v1` — Raw JSON ring buffer (up to 20 **live network** samples per provider; cache hits excluded via thread-local `database.was_last_get_cache_hit()`) powering p90 `LatencyGrace` scrape deadline extensions.
> - `scraper_analytics_v2` — Compact JSON per-provider real-time analytics dict (`category`, `live_scans`, `cache_hits`, `hits`, `empty`, `errors`, `total_sources`, `live_samples` [`<= 20`], `last_latency_s`, `last_cache_hit_s`, `last_ts`, `last_status`, `last_error`) populated on every worker scan by `database.record_provider_scrape_event()` and read via `database.get_scraper_analytics_snapshot()`.
> - `otaku_pb_failover_<mal_id>_<episode>` — Raw JSON NF-11 mid-stream failover bundle (up to 30 slimmed source candidates, `candidate_index`, `active_url`, `active_host`, `debrid_provider`, `media_type`, `saved_at`; 4h TTL), kept in SQLite to honor the 64 KB `Window(10000)` ceiling.
>
> *(Circuit-breaker health and mirror cooldowns live in `Window(10000)` under `kanso.circuit_breaker` and `kanso.failed_mirrors`, hydrated cross-invoker via `circuit_breaker.get_snapshot()` and `domains.get_failed_mirrors()`. Database telemetry via `database.get_database_telemetry()` and `database.check_database_integrity()` inspects all **6** Otaku DBs: `cache.db`, `malSync.db`, `search.db`, `mappings.db`, `anime_metadata.db`, and `info.db`.)*

---

### 1.3 `search.db` (Search History by Media Scope)
Managed by `_SEARCH_TYPES` in [`ui/database.py`](../resources/lib/ui/database.py) (up to 50 most recent queries per table):

| Table | Primary Key / Unique Constraint | Columns & Types | Purpose |
|---|---|---|---|
| `anime` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | General all-anime search history. |
| `movie` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | Anime movie search history. |
| `tv_show` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | TV series search history. |
| `tv_short` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | TV short search history. |
| `special` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | Special search history. |
| `ova` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | OVA search history. |
| `ona` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | ONA search history. |
| `music` | `value TEXT UNIQUE` | `value TEXT UNIQUE` | Anime music video search history. |

---

## 2. Read-Only Static, Synced & External Databases (`?mode=ro`)

### 2.1 `mappings.db` & `anime_metadata.db` (`Kanso-Project/database.anime.kanso` v2.8)
Synced daily while idle (and on-demand via `sync_mappings`) by [`kanso_service/sync.py`](../../service.kanso/resources/lib/kanso_service/sync.py) from the [`Kanso-Project/database.anime.kanso`](https://github.com/Kanso-Project/database.anime.kanso) v2.8 release pipeline (`anime_mappings.db.xz`, `anime_metadata.db.xz`, and `manifest.json` SHA-256 verification + `PRAGMA quick_check` + atomic `os.replace()` with `.bak` rollback), falling back to the bundled `plugin.video.kanso/resources/data/mappings.db` (or `special://profile/addon_data/plugin.video.kanso/mappings.db`).

- **`mappings.db` Tables (`?mode=ro`)**:
  - `anime` — Primary cross-provider ID, title, format, year, season/part, and dub-status index (`mal_id`, `anilist_id`, `kitsu_id`, `simkl_id`, `anidb_id`, `thetvdb_id`, `themoviedb_id`, `imdb_id`, `thetvdb_season`, `thetvdb_part`, `mal_dub_id`, etc.).
  - `tvdb_rules` — Split-cour and absolute episode offset rules (`mal_id`, `season`, `range_start`, `ep_start`, `absolute_start`).
  - `anime_aliases` — Deduplicated alternate Romaji, English, native, and synonym titles per `mal_id`.
  - `franchise_links` — Ordered sequel/prequel/spin-off relation graph (`mal_id`, `related_mal_id`, relation type) powering Watch Order, Relations, and playlist sequel chaining.
  - `schedule_ids` — AnimeSchedule and external encyclopedia IDs keyed by `mal_id`.
  - `filler_ranges` — Offline episode filler/canon/recap ranges (`mal_id`, `ep_start`, `ep_end`, `filler_type`).
  - `anime_fts` — SQLite FTS5 virtual table for instant offline title & alias search.
  - `activities` — Sync timestamp metadata (`sync_id=1`, `last_updated`).
  - `build_meta` — Key-value build provenance (`schema_version`, `built_at_utc`).
- **`anime_metadata.db` Tables (`?mode=ro`)**:
  - `anime_metadata` — Offline pre-aggregated rich metadata (synopses, age ratings, banners, trailers, native titles, dub flags) for batch catalog enrichment without live GraphQL round-trips.
  - `anime_aliases` — Extended title aliases correlated with `anime_metadata`.
  - `external_ids` — Supplementary cross-database external ID mappings keyed by `mal_id`.
  - `metadata_fts` — SQLite FTS5 virtual table backing offline metadata search fallback.
  - `build_meta` — Key-value provenance (`schema_version`, `built_at_utc`, `synopsis_count`).

### 2.2 `context.kanso/info.db` (Static Bundled API Keys)
Bundled at [`context.kanso/info.db`](../../context.kanso/info.db) and opened strictly read-only (`?mode=ro`) via `SQL(control.infoDB)`.
- **`info` table**: `(api_name TEXT PRIMARY KEY, api_key TEXT, client_id TEXT, client_secret TEXT, description TEXT)` — stores bundled API client credentials (e.g., TMDB, TVDB, Fanart, Simkl, MAL/AniList OAuth client metadata).

### 2.3 Kodi Video Database (`MyVideos<NNN>.db`, Read-Only)
Discovered dynamically as the highest-numbered `MyVideos*.db` in `special://database/` by [`ui/player.py`](../resources/lib/ui/player.py) and queried strictly via `?mode=ro` URI (`SELECT s.SubtitleDelay ...`). Never written by Otaku; used solely to read Kodi's per-file `settings.SubtitleDelay` at playback start and stop so in-player subtitle timing tweaks persist cleanly into `malSync.db:series_overrides.sub_offset_ms` without double-shifting.

---

## 3. `Window(10000)` / `Window(home)` Property Registry & 64KB Ceiling

All window property reads and writes route through [`ui/control.py`](../resources/lib/ui/control.py) (`getGlobalProp`, `setGlobalProp`, `clearGlobalProp`, `playerWindow`, `homeWindow`).

> [!WARNING]
> **64KB C++ Window Property Ceiling**:
> Kodi stores `xbmcgui.Window(10000).setProperty(key, val)` in the C++ GUI heap. Payloads exceeding **65,536 bytes** (`len(val.encode('utf-8', errors='replace')) > 65536`) are forbidden in `Window(10000)` and must be offloaded to `cache.db` (as done for `otaku_pb_failover_*` and >64 KB RAM-cache bypasses) to prevent heap fragmentation on 1GB–2GB Android TV devices.

### 3.1 Cross-Addon, Playback, Resilience & UI Window Properties (`Window(10000)`)

| Property Key | Producer | Consumer | Format / Schema | Lifecycle |
|---|---|---|---|---|
| `kanso.mal_id` | `WatchlistPlayer`, `routes/playback.py` | `service.subtitles.kanso`, `context.kanso`, `DEEPLINK` | String integer (`"21"`) | Set on playback start; cleared on playback stop/end/error. |
| `kanso.active_sub_meta` | [`subtitles/meta.py:publish_active_playback_meta`](../resources/lib/subtitles/meta.py) (`ACTIVE_SUB_META_PROP`) | `service.subtitles.kanso/service.py`, `subtitles/*`, `routes/playback.py` | Exact 15-key JSON object: `{"mal_id", "imdb_id", "anilist_id", "anidb_id", "anidb_ep_id", "kitsu_id", "release_group", "preferred_group", "title", "tvshow", "original_title", "season", "episode", "year", "filename"}` (all string values) | Published on playback start (enriched from `mappings.db`, `episodes`, and `series_overrides`); cleared by `clear_active_playback_meta()` on stop/end/error. |
| `kanso.active_source_is_dub` | `Resolver`, `routes/playback.py` | `WatchlistPlayer`, `service.subtitles.kanso` | `"true"` or `""` | Tracks whether the active stream is an English Dub (`lang == 3`) for single-track `"und"` audio heuristics. |
| `kanso.preResolved_malId` | `WatchlistPlayer` (`>= 70%` trigger or NF-11 failover) | `routes/playback.py:_try_preresolved_handoff` | String integer (`"21"`) | Set when background next-episode pre-resolve or failover completes; consumed & cleared on handoff. |
| `kanso.preResolved_episode` | `WatchlistPlayer` | `routes/playback.py:_try_preresolved_handoff` | String integer (`"2"`) | Matched with `kanso.preResolved_malId` to verify exact episode handoff. |
| `kanso.preResolved_url` | `WatchlistPlayer` | `routes/playback.py:_try_preresolved_handoff` | Resolved HTTP/HTTPS stream URL | Direct playable URL for Zero-Wait instant episode transition or failover reconnect. |
| `kanso.preResolved_data` | `WatchlistPlayer` (`resolve_silent()` / NF-11 failover) | `routes/playback.py:_try_preresolved_handoff` | JSON object: `{"url": str, "headers": dict, "source": dict, "sub": list[dict], "resolved_at": float}` | Pre-resolved stream bundle (<= 64 KB). Re-probed via `Resolver.prefetch_play_link()` only if idle `> 1800s` (30 minutes) since `resolved_at`. |
| `kanso.playlist.built_mal_id` | `WatchlistPlayer.build_playlist` | `WatchlistPlayer._ensure_otaku_playlist` | String integer (`"21"`) | Guards against Kodi's `autoplaynextitem` pre-populated playlists; cleared on stop/error. |
| `kanso.consecutive_autoplay` | `WatchlistPlayer` | `StillWatchingXML` (`still_watching.py`) | String integer (`"1"`..`"N"`) | Increments on consecutive UpNext playlist transitions; triggers "Are You Still Watching?" at `smartplay.stillwatching_count` (default 3). |
| `kanso.scene_markers` | `WatchlistPlayer._publish_scene_markers` | `routes/playback.py` (`STEP_SCENE_MARKER`, `SCENE_MARKERS`), `subtitles/download.py` | Compact JSON array (<= 8 KB): `[{"kind": "intro"\|"outro"\|"recap"\|"canon", "label": str, "start": float, "end": float}]` | Active episode chapter/OP/ED/scene markers for instant jump navigation and chapter-aligned subtitle calibration. |
| `kanso.current_scene_marker` | `WatchlistPlayer` | `SkipIntro` (`skip_intro.py`) | JSON object: `{"type": str, "label": str, "start": float, "end": float}` | Currently active skippable segment while inside an OP/ED window. |
| `kanso.skipintro.label` | `WatchlistPlayer` | `skip_intro_*.xml`, `skip_outro_*.xml` | Localized button label (`"Skip Intro"`, `"Skip Outro"`, `"Skip Recap"`) | Bound to button label in Skip Intro/Outro overlay XMLs. |
| `kanso.embed_sub_signs_only` | `embed_extractor.get_sub` | `WatchlistPlayer`, `resolver.py`, `routes/playback.py` | `"true"`, `"false"`, or `""` | Flags that the only extracted embed `.vtt` track was sparse Signs & Songs (`0 < cues < 45` and `< 3500` chars). |
| `kanso.embed_sub_has_full_dialog` | `embed_extractor.get_sub` | `WatchlistPlayer`, `resolver.py`, `routes/playback.py` | `"true"` or `""` | Prevents `kanso.embed_sub_signs_only` from triggering redundant auto-download when a full dialogue embed track also exists. |
| `kanso.subtitle.auto_loaded` | `subtitles.auto_download_subtitles`, `service.subtitles.kanso/service.py` | Skin / OSD indicators | `"true"` or `"false"` | Marks whether an external Otaku subtitle was auto-identified and attached; cleared by `clear_active_playback_meta()`. |
| `kanso.subtitle.auto_label` | `subtitles.auto_download_subtitles`, `service.subtitles.kanso/service.py` | Skin / OSD notifications | Compact string (`"[Auto • Reason] <name> (<Provider>)"`) | Human-readable subtitle badge label for the active external track. |
| `kanso.subtitle.external_attached` | `subtitles/download.py` | `WatchlistPlayer._persist_kodi_subtitle_delay` | `"true"` or `""` | Marks that an external Otaku subtitle was prepared/attached for the active episode; cleared on playback stop/end/error. |
| `kanso.subtitle.baked_offset_ms` | `subtitles/download.py` | `WatchlistPlayer._persist_kodi_subtitle_delay` | Signed integer string (`"-3500"`, `"0"`) | Effective millisecond timing shift baked into the prepared external subtitle (`series_shift_ms - initial_kodi_delay_ms`) to prevent double-shifting on replay. |
| `kanso.subtitle.initial_kodi_delay_ms` | `WatchlistPlayer.keepAlive` | `subtitles/download.py`, `WatchlistPlayer._persist_kodi_subtitle_delay` | Signed integer string (`"0"`, `"-3500"`) | Kodi's pre-existing `MyVideos*.db` `settings.SubtitleDelay` (ms, read via `?mode=ro`) captured at playback start; cleared on playback stop/end/error. |
| `kanso.circuit_breaker` | [`kanso_service/circuit_breaker.py`](../../service.kanso/resources/lib/kanso_service/circuit_breaker.py) (`AdaptiveCircuitBreaker`) | Scrapers, debrid, subtitle providers, `SYSTEM_HEALTH_DIAGNOSTICS` | Compact JSON: `{"failures": {}, "cooldowns": {}, "trips": {}, "categories": {}}` | Cross-invoker persistent state for 3-tier adaptive provider cooldowns (`300s -> 900s -> 3600s`). |
| `kanso.failed_mirrors` | [`ui/domains.py`](../resources/lib/ui/domains.py) (`mark_mirror_failure`, `clear_mirror_failures`) | HiAnime, AnimePahe, Resolver failover | Compact JSON map `{origin: expiry_ts}` | Cross-invoker negative mirror cooldown cache; cleared on manual `rescrape=True`. |
| `kanso.dns_gate_until` | [`kanso_service/connectivity.py`](../../service.kanso/resources/lib/kanso_service/connectivity.py) (`ConnectivityGate`) | `client.request()`, `AdaptiveCircuitBreaker` | Float Unix timestamp string (`<= now + 15.0`) | Shared 15s DNS/connectivity drop gate requiring `>= 2` distinct host failures within 5s or failed port-443/53 TCP probe. |
| `kanso.last_deeplink_sig` / `kanso.last_deeplink_ts` | `routes/playback.py:_is_stale_deeplink_replay` | `routes/playback.py:DEEPLINK` | Signature string + `repr(float)` Unix timestamp | 10-second Android TV `VIEW` intent replay deduplication guard. |
| `kanso.preview_mode` | [`windows/anichart.py`](../resources/lib/windows/anichart.py) | `WatchlistPlayer` (`onPlayBackStopped`/`Ended`/`Error`) | `"true"` or `""` | Active during NF-15 inline trailer previews so player callbacks do not scrobble or wipe state. |
| `kanso.menu.needs_refresh` | `WatchlistPlayer`, `MenuOrderDialog`, `kanso_service/daemon.py` | [`Main.py:_maybe_refresh_main_menu`](../resources/lib/Main.py) | `"true"` or `""` | Signals category menus to clear settings cache and rebuild menu items on next view. |
| `kanso.service_settings_epoch` | `service.kanso` (`Monitor.onSettingsChanged`), `control.set*()` | `control.py` (`_sync_service_settings_epoch`) | Monotonic string integer (`"1"`, `"2"`, ...) | Cross-addon settings cache invalidation counter for `SERVICE_SETTING_IDS`. |
| `kanso.subtitle_settings_epoch` | `service.kanso` (`Monitor.check_subtitle_settings_changed`), `control.set*()` | `control.py` (`_sync_subtitle_settings_epoch`) | Monotonic string integer (`"1"`, `"2"`, ...) | Cross-addon settings cache invalidation counter for `SUBTITLE_SETTING_IDS` (paired with `<10µs` `os.stat` fallback on `service.subtitles.kanso/settings.xml`). |
| `script.trakt.ids` | `WatchlistPlayer.keepAlive` (`publish_trakt_ids`) | `script.trakt` Kodi service | JSON object: `{"tmdb": int, "tvdb": int, "imdb": str, "mal": int, "slug": str}` | Standard Trakt scrobbler interoperability contract; cleared on stop/end/error. |
| `context.kanso.*` | [`ui/control.py:process_context()`](../resources/lib/ui/control.py) | [`context.kanso/addon.xml`](../../context.kanso/addon.xml) `<visible>` conditions | `"true"` or `"false"` | Mirrors context menu visibility settings into `Window(home)` (for main, testing, and rpdev prefixes) at startup and on `onSettingsChanged()`. |
| `kanso.memory_pressure` | [`ui/control.py:enforce_memory_watermark`](../resources/lib/ui/control.py) | `service.kanso` (`MultipageWorker`, 60s watchdog) & `default.py` | `"true"` or `""` | Active on 32-bit hosts when VmRSS >= `general.memory_watermark_mb` (default `900 MB`; auto-scaled to **`960 MB`** on `> 2500 MB` / 3GB+ RAM devices) or VmSize >= `2600 MB` (**`2900 MB`** on 3GB+ RAM devices); pauses multipage enqueue, clamps RW SQLite caches (`<= 4 MB`), defers `VACUUM`, and clears with 85% hysteresis. Critical tier (`1.15x` RSS / `1.10x` VmSize) also sets `kanso.memory_critical = "true"`. |
| `kanso.memory_concurrency_limit` | `control.enforce_memory_watermark` | `service.kanso` / workers | `"1"` or `""` | Concurrency cap published alongside `kanso.memory_pressure`. |

---

## 4. Standardized Internal Python Dictionary & JSON Schemas

### 4.1 Scraper & Resolver `source` Dictionary Contract
Every scraper in [`resources/lib/pages/`](../resources/lib/pages/) returns a list of standardized `source` dictionaries consumed by `source_utils.filter_sources()`, `pages/__init__.py:sortSources()`, `windows/source_select.py`, and `windows/resolver.py`:

```python
{
    "release_title": str,       # Raw release or embed title (e.g., "[SubsPlease] Solo Leveling - 01 (1080p) [ABCD1234].mkv")
    "hash": str,                # Magnet infohash (40-char hex), direct embed URL, or local file path
    "provider": str,            # Lowercase scraper ID (e.g., "nyaa", "animetosho", "hianime", "animepahe", "gogo", "local")
    "type": str,                # "torrent" | "cloud" | "hoster" | "embed" | "local" | "direct"
    "quality": int,             # Resolution tier: 4 (4K/2160p), 3 (1080p), 2 (720p), 1 (SD/480p), 0 (EQ/unknown)
    "debrid_provider": str,     # "Real-Debrid" | "AllDebrid" | "Premiumize" | "Debrid-Link" | "TorBox" | "EasyDebrid" | ""
    "size": str,                # Human-readable size badge (e.g., "1.42 GB")
    "byte_size": int,           # Raw size in bytes for tie-break sorting
    "info": list[str],          # Parsed codec/audio/group tags (e.g., ["HEVC", "10BIT", "DUAL-AUDIO", "AAC", "BATCH"])
    "lang": int,                # Audio language code: 0 (Multi-Audio), 1 (Dual-Audio), 2 (Sub/Japanese), 3 (Dub/English)
    "sub_lang": str,            # Explicit subtitle language code if known (e.g., "eng", "")
    "seeders": int,             # Torrent seeder count (-1 or 0 for embeds/cloud)
    "episode_re": str,          # Matched episode number string for season-pack file extraction
    "cached": bool,             # True for cached debrid torrents / direct embeds; False for uncached magnets
    "relevance": int,           # Populated by filter_sources() / sortSources(): 0..200 score from score_title_candidate().
                                # Ranked by _get_relevance_tier() into ascending tiers 0..3 (Tier 0 >=140 best .. Tier 3 <=40 worst).
}
```

### 4.2 Persistent JSON Files (`special://profile/addon_data/plugin.video.kanso/`)
- **`watch_history.json`**: Ordered JSON array of recently watched show/episode descriptors (`mal_id`, `title`, `episode`, `season`, `poster`, `fanart`, `route`, `timestamp`) capped to prevent unbounded growth.
- **`downloads.json`**: Managed atomically by [`windows/download_manager.py`](../resources/lib/windows/download_manager.py) (`control.downloads_json`, indexed by `DMIndex` setting); JSON map keyed by `url_hash` storing `hash`, `filename`, `status`, `progress`, `filesize`, `downloaded`, `speed`, `eta`, and optional `canceled`.
- **Settings Backup JSON (`otaku_backup_<scope>_<YYYYMMDD_HHMMSS>.json`)**: Managed by [`ui/settings_manager.py`](../resources/lib/ui/settings_manager.py) and [`windows/settings_backup.py`](../resources/lib/windows/settings_backup.py) (`otaku_backup_version: 2`). Captures tri-profile `addon_versions` (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`), filtered `settings` for `scope` (`all`, `logins`, `settings`, `subtitles`), and full `series_overrides` snapshots (for `all` and `settings` scopes).
