# plugin.video.kanso End-User Configuration Guide & Best Practices

Welcome to the **plugin.video.kanso Configuration Guide** (`v6.11.0` quad-addon suite). This handbook explains all **15 settings categories (522 settings)** organized cleanly across the three configurable add-ons (`plugin.video.kanso`, `service.kanso`, and `service.subtitles.kanso`), tuned hardware presets, and safety guidelines for advanced tuning options so you get maximum reliability without breaking your setup.

> **Related Docs:** [README.md](../README.md) · [FEATURES.md](FEATURES.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DATA_MODELS_AND_STATE.md](DATA_MODELS_AND_STATE.md)

---

## Table of Contents
1. [Quad-Addon Settings Architecture Overview](#1-quad-addon-settings-architecture-overview)
2. [Quick-Start Hardware Presets](#2-quick-start-hardware-presets)
   - [Low-RAM / Streaming Stick Preset (FireStick, Onn TV, 1GB–2GB RAM)](#low-ram--streaming-stick-preset-firestick-onn-tv-1gb2gb-ram)
   - [Mid-Range 3GB Android TV Box Preset (Onn 4K Pro, 3GB 32-Bit ARM)](#mid-range-3gb-android-tv-box-preset-onn-4k-pro-3gb-32-bit-arm)
   - [High-Performance / Power User Preset (Nvidia Shield Pro, PC, 4GB+ RAM)](#high-performance--power-user-preset-nvidia-shield-pro-pc-4gb-ram)
3. [Part A: `plugin.video.kanso` (`v6.11.0`) — 10 Categories](#3-part-a-pluginvideootakurpdev-v6110--10-categories)
   - [Category 1: General](#category-1-general)
   - [Category 2: Providers](#category-2-providers)
   - [Category 3: Scraping](#category-3-scraping)
   - [Category 4: Playback & SmartPlay](#category-4-playback--smartplay)
   - [Category 5: Subtitles (Playback & Embedded Selection)](#category-5-subtitles-playback--embedded-selection)
   - [Category 6: Sort & Filter](#category-6-sort--filter)
   - [Category 7: Accounts (Debrid & Usenet)](#category-7-accounts-debrid--usenet)
   - [Category 8: Watchlist (Sync & Trackers)](#category-8-watchlist-sync--trackers)
   - [Category 9: Menu Customization](#category-9-menu-customization)
   - [Category 10: Context Customization & Per-Series Profiles](#category-10-context-customization--per-series-profiles)
4. [Part B: `service.kanso` (`v1.3.4`) — 3 Categories](#4-part-b-serviceotakurpdev-v134--3-categories)
   - [Category 11: Cache & Database](#category-11-cache--database)
   - [Category 12: Maintenance, Diagnostics & Storage](#category-12-maintenance-diagnostics--storage)
   - [Category 13: Solvers, Network & Debug](#category-13-solvers-network--debug)
5. [Part C: `service.subtitles.kanso` (`v1.1.2`) — 2 Categories](#5-part-c-servicesubtitlesotakurpdev-v112--2-categories)
   - [Category 14: Subtitle Service](#category-14-subtitle-service)
   - [Category 15: Subtitle Providers (8 Providers)](#category-15-subtitle-providers-8-providers)
6. [Advanced Tuning Danger Zones (How Not to Break Your Setup)](#6-advanced-tuning-danger-zones-how-not-to-break-your-setup)
   - [SQLite PRAGMAs: Cache, MMAP & Memory Storage](#sqlite-pragmas-cache-mmap--memory-storage)
   - [CPython Language Invoker (Re-use Language Invoker)](#cpython-language-invoker-re-use-language-invoker)
   - [Custom View IDs](#custom-view-ids)
   - [Stream Size Limits vs. Missing Sources](#stream-size-limits-vs-missing-sources)
   - [Scraper Concurrency & Timeouts](#scraper-concurrency--timeouts)
   - [Data Recovery: Database Rebuild vs. Factory Reset](#data-recovery-database-rebuild-vs-factory-reset)
7. [Troubleshooting & Emergency Recovery](#7-troubleshooting--emergency-recovery)

---

## 1. Quad-Addon Settings Architecture Overview

To keep each add-on's settings menu responsive and stay well inside Kodi's localization string budgets, plugin.video.kanso splits its **15 settings categories (522 declared settings)** across three add-ons—while keeping **1-click shortcuts**, **zero-loss automatic upgrade migration** (`kanso_service/migration.py`), **instant cross-addon sync** (`kanso.service_settings_epoch` / `kanso.subtitle_settings_epoch`), and **unified tri-profile Backup & Restore**:

```text
plugin.video.kanso (v6.11.0) — 10 Categories (431 settings: 312 visible + 119 level-4)
├── 1. General               ── Setup Wizard, service settings shortcut, titles, views, artwork, widgets, Language Invoker
├── 2. Providers             ── Torrent trackers, Easynews Usenet, and direct embed hosters (incl. GogoAnime & AnimePahe)
├── 3. Scraping              ── Concurrency, timeouts, auto-try-next, uncached torrents, cloud inspection, local files
├── 4. Playback              ── SmartPlay, audio preference, chapters, OP/ED auto-skip, filler skipping, InputStream Adaptive
├── 5. Subtitles             ── Embedded subtitle track rules + 1-click shortcut into Otaku Subtitles service settings
├── 6. Sort & Filter         ── Catalog filters, resolution/size limits, release-title & release-group sorting/filtering
├── 7. Accounts              ── 7 Debrid/Usenet authorizations + Debrid Quota Guard & Lazy Cache Probe
├── 8. Watchlist             ── Native 4-tracker sync (AniList, Kitsu, MAL, Simkl), conflict policy, pagination, Trakt bridge
├── 9. Menu Customization    ── Reorder/toggle Main, Sub, and Genre menus across all 8 content types
└── 10. Context Customization── Toggle context.kanso (v1.0.51) actions across lists & Home Screen widgets

service.kanso (v1.3.4) — 3 Categories (62 settings: 30 SERVICE_SETTING_IDS + 32 actions, 53 visible + 9 level-4)
   ↳ Open via Tools → Background Service & Maintenance Settings, or Settings → General → Setup Wizard
├── 11. Cache & Database     ── Cache TTLs, SQLite performance PRAGMAs, selective purges, HiAnime domain refresh
├── 12. Maintenance          ── Diagnostics Hub shortcut (open_diagnostics_hub), DB/scraper diagnostics, 32-bit memory watermark, standby throttling, dual DB sync, backups
└── 13. Solvers, Network & Debug ── FlareSolverr, Megacloud solver, IPv6/HTTP2 toggles, Web-PDB debugger

service.subtitles.kanso (v1.1.2) — 2 Categories (29 settings: 24 SUBTITLE_SETTING_IDS + 5 actions)
   ↳ Open via Tools → Subtitle Service & Providers Settings, or Settings → Subtitles
├── 14. Subtitle Service     ── Master toggle, auto-search/download, SDH stripping, chapter calibration, chardet, Kodi default
└── 15. Subtitle Providers   ── All 8 online subtitle providers (OpenSubtitles, SubDL, SubSource, Podnadpisi, BSPlayer, Addic7ed, Jimaku, AnimeTosho) & API keys
```

---

## 2. Quick-Start Hardware Presets

### Low-RAM / Streaming Stick Preset (FireStick, Onn TV, 1GB–2GB RAM)
For 32-bit streaming sticks and low-memory Android TV devices (`<= 2500 MB` RAM) where OS low-memory kills can occur:

| Add-on & Setting Location | Setting Name | Recommended Value | Reason |
| :--- | :--- | :--- | :--- |
| **Kanso → General → Language Invoker** | CPython Language Invoker (`reuselanguageinvoker`) | **Disabled** | Drops memory footprint between menu runs, preventing OS low-memory kills. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | Cache Size (`db.sqlite.cache_size_mb`) | `16 MB` | Keeps SQLite page cache compact on constrained heap. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | MMAP Size (`db.sqlite.mmap_size_mb`) | `0 MB` (Disabled) | Auto-enforced on `is_low_memory()`; avoids 32-bit virtual-address fragmentation. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | Temp Store in RAM (`db.sqlite.temp_store_ram`) | **Disabled** | Stores temporary sort tables on disk instead of RAM. |
| **Otaku Service → Maintenance → Diagnostics** | Memory Watermark (`general.memory_watermark_mb`) | `900 MB` (Default) | Enforces `900 MB` RSS / `2600 MB` VmSize guard on `<= 2500 MB` sticks. |
| **Kanso → Scraping → General Scraping** | Concurrency Workers (`scraper.concurrency.workers`) | `4` to `6` | Prevents socket/DNS exhaustion on weak Wi-Fi radios. |
| **Kanso → Scraping → General Scraping** | Timeout (`general.timeout`) | `15 seconds` | Gives slower network stacks adequate time to resolve streams. |
| **Kanso → General → Artwork Customization** | Fanart Limit (`artwork.fanart.count`) | `2` to `3` | Reduces background texture caching overhead. |
| **Kanso → Watchlist → General Sync** | Enable Watchlist Paging / Per Page | **Enabled** / `20` | Loads 20 items per page instead of 500+ at once for smooth scrolling. |

---

### Mid-Range 3GB Android TV Box Preset (Onn 4K Pro, 3GB 32-Bit ARM)
For 3GB Android TV boxes running 32-bit Kodi (`> 2500 MB` detected RAM):

| Add-on & Setting Location | Setting Name | Recommended Value | Reason |
| :--- | :--- | :--- | :--- |
| **Otaku Service → Maintenance → Diagnostics** | Memory Watermark (`general.memory_watermark_mb`) | `900 MB` (Default) | Automatically scales to **960 MB RSS / 2900 MB VmSize** on `> 2500 MB` RAM 32-bit hosts (`C-55`/`C-59`), pausing background pre-caching and deferring heavy SQLite `VACUUM` before 32-bit virtual-memory exhaustion. |
| **Otaku Service → Maintenance → Diagnostics** | Standby & CEC Throttling (`general.standby_throttling`) | **Enabled** | Pauses periodic background work during screensaver/standby and catches up promptly on wake. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | Cache Size / MMAP Size | `16`–`32 MB` / `0 MB` | Fast queries while preserving 32-bit virtual-memory headroom. |
| **Kanso → Scraping → General Scraping** | Concurrency Workers / Timeout | `6`–`8` / `12`–`15 seconds` | Balanced scrape speed and Wi-Fi stability. |

---

### High-Performance / Power User Preset (Nvidia Shield Pro, PC, 4GB+ RAM)
For 64-bit boxes, HTPCs, and mini-PCs with ample RAM and fast broadband:

| Add-on & Setting Location | Setting Name | Recommended Value | Reason |
| :--- | :--- | :--- | :--- |
| **Kanso → General → Language Invoker** | CPython Language Invoker (`reuselanguageinvoker`) | **Enabled** | Keeps Python hot in memory for near-instant directory rendering. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | Cache Size (`db.sqlite.cache_size_mb`) | `32 MB` to `64 MB` | Maximum SQLite slider cache for rapid catalog and watchlist queries. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | MMAP Size (`db.sqlite.mmap_size_mb`) | `64 MB` to `128 MB` | Memory-mapped I/O eliminates repeated read syscalls on 64-bit systems. |
| **Otaku Service → Cache & Database → SQLite PRAGMAs** | Temp Store in RAM (`db.sqlite.temp_store_ram`) | **Enabled** | Builds temporary sort/index tables directly in memory. |
| **Kanso → Scraping → General Scraping** | Concurrency Workers (`scraper.concurrency.workers`) | `10` to `12` | Scrapes all providers in parallel in ~3 seconds. |
| **Kanso → Scraping → General Scraping** | Timeout (`general.timeout`) | `10 seconds` | Fails fast on sluggish mirrors. |
| **Kanso → General → Artwork Customization** | Fanart Limit (`artwork.fanart.count`) | `5` to `10` | Full rotating background artwork gallery per show. |
| **Kanso → Watchlist → General Sync** | Prefetch Metadata (`watchlist.prefetch.enabled`) | **Enabled** | Background-caches next episodes for Zero-Wait playback start. |

---

## 3. Part A: `plugin.video.kanso` (`v6.11.0`) — 10 Categories

### Category 1: General
- **Setup Wizard & Service Shortcut**: Re-run the onboarding wizard (`setup.wizard`), toggle *Show Changelog every update* (`showchangelog`), verify SSL (`general.verify_ssl`), or jump straight into `service.kanso` via **Background Service & Maintenance Settings** (`open_service_settings`).
- **Titles, Spoilers & Display**: Choose **English** or **Romaji** (`titlelanguage`), toggle Search History, Smart Scroll, Clean Titles, Airing Countdowns (`interface.aired.show_countdown`), Spoiler Shield (`interface.spoilers.hide_thumbs`, `interface.spoilers.shield_mode`), and opt-in Kodi 22 muted inline AniChart trailer previews (`interface.anichart.inline_trailers`, `NF-15`).
- **View Types & Custom View IDs**: Enable *Custom View Types* (`interface.viewtype`) or skin-specific numeric IDs (`interface.viewidswitch`). Note that `control.draw_items()` automatically protects modal dialogs such as `script.skinshortcuts` (*Customize Main Menu*) so adding Otaku shortcuts never cancels the dialog or mutates view modes.
- **Artwork & Widgets**: Configure studio logo style (`coloured`, `white`, or none — 494 deduplicated studio PNGs/style + 21 genre PNGs in `context.kanso`), artwork providers (Fanart-TV, TMDb, TVDB), `artwork.fanart.count`, and widget options (`widget.hide.nextpage`, `widgets.delay`).
- **Language Invoker**: Toggle `reuselanguageinvoker` (`reuselanguageinvoker.toggle`, relocated from Maintenance in `v6.7.0`).

### Category 2: Providers
Configure your scrape sources:
- **Torrents / Debrid Providers**: `Nyaa` (`provider.nyaa`), `Nyaa Alt` (`provider.nyaaalt`), `AnimeTosho` (`provider.animetosho`), `AnimeTosho Alt` (`provider.animetoshoalt` + `animetosho.paging`), `NekoBT`, `Torrentio` (with custom `torrentio.config`), `Bitsearch`, and `ThePirateBay`.
  - **Automatic Direct ↔ Alt Failover**: Both **AnimeTosho** (`animetosho.net` ↔ `animetosho-net.translate.goog`) and **Nyaa** (`nyaa.si` ↔ `nyaa-si.translate.goog`) automatically fail over to the opposite host and sticky-switch for the remainder of the scrape if the selected host errors or is blocked.
- **Hosters / Usenet**: `Easynews` (`provider.easynews`; authorize under Category 7: Accounts).
- **Direct Embed Providers**: `Anikoto`, `AnimePahe` (`provider.animepahe`, `provider.animepahealt`), `GogoAnime` (`provider.gogo`, `provider.gogoalt` via `gogoanime.py`), `HiAnime` (dynamic mirror switching), and `WatchNixtoons2`.
  - **AnimePahe Mirror & Proxy Rotation**: Automatically rotates across healthy `animepahe_mirrors` and `translate.goog` with a **900s** per-mirror cooldown (instead of a 60-minute single-host lock) and supports FlareSolverr on Cloudflare 403 when enabled in `service.kanso`.

### Category 3: Scraping
- **General Scraping**: *Auto Try Next Source* (`general.autotrynext`), `general.timeout`, `scraper.concurrency.workers`, fuzzy matching (`general.fuzzy`), and early termination toggles (`general.terminate.oncloud`, `onlocal`, `ontorrent`).
- **Show Uncached Torrents (`show.uncached`) & Audio Filtering**: When `show.uncached` is disabled and **Preferred Source Audio** is set to **Dub / Dual-Audio**, only torrents that are *both* cached on your Debrid service *and* carry English/Dual-Audio tracks are kept. Temporarily enabling *Show Uncached* or switching audio filter to *Sub & Dub* reveals uncached or sub-only releases for older/niche sequels.
- **Cloud Inspection & Local Media**: Per-debrid cloud inspection (`realdebrid`, `premiumize`, `alldebrid`, `torbox`) and local NAS/folder scanning (`provider.localfiles`, `folder.location`).

### Category 4: Playback & SmartPlay
- **SmartPlay & Zero-Wait Binge**: Enables automatic next-episode playback (`general.smartplay`), season-pack reuse (`smartplay.reuse_season_pack`), quality & embed continuity (`smartplay.match_quality`, `smartplay.prefer_same_embed`), background pre-scraping/pre-resolving (`smartplay.prescrape`, `smartplay.preresolve`), and automatic mid-stream failover (`smartplay.stream_failover` — rotates after `stagnant_cycles >= 6` / `30s` on `buffer_stall`, skipping circuit-breaker tripping if `0` backup candidates exist so Kodi can reconnect).
- **Audio & Playlist Behavior**: Configure Kodi language passthrough (`general.kodi_language`), preferred audio (`general.audio`), unaired playlist inclusion (`playlist.unaired`), and sequel continuation (`smartplay.continue_sequel`).
- **Chapter Extraction & 3-Way Auto-Skip**: Queries native Kodi 22 `Player.GetChapters` demuxer chapters first, then pure-Python/ffprobe container chapters (`chapters.python.enable`, `ffprobe.chapters.enable`), then community timestamps (`AniSkip -> Anime-Skip -> IntroDB`) with OP/ED offset tuning (`skipintro.aniskip.offset`, `skipoutro.aniskip.offset`) and EOF-safe seeking (`_safe_seek_time()`).
- **Playing Next, Binge Mode & Filler Auto-Skip**: Configure *Playing Next* (`smartplay.playingnextdialog`), *Binge Mode* (`smartplay.binge_mode` + `stillwatching_count`), **Display Filler & Recap Episode Badges** (`interface.filler.badges`), and **Filler Auto-Skip** (`smartplay.skip_filler` = *Skip Filler & Recap*; `smartplay.skip_mixed_filler` = *Skip All Including Mixed*).
  - Even if Kodi's system setting *Play next video automatically* (`videoplayer.autoplaynextitem`) pre-populates the playlist with unfiltered directory items, `WatchlistPlayer._ensure_otaku_playlist()` trims and rebuilds it with filler skipping applied, sharing the same merged filler map across playlist queueing, Zero-Wait pre-scraping, and binge `Up Next` notifications.
- **InputStream Adaptive**: Relocated into Playback (`inputstreamadaptive.enabled`, `inputstreamadaptive.settings`, `inputstreamhelper`).

### Category 5: Subtitles (Playback & Embedded Selection)
- **Playback & Embedded Track Matching**: Keeps Otaku's in-player subtitle controls right alongside Playback: master embedded subtitle preference (`general.subtitles`), **1-click button** (`open_subtitle_service_settings`) to open `service.subtitles.kanso` for all online subtitle engine & provider settings, embedded track type/language/keyword rules (`general.subtitles.type`, `subtitles.types`, `general.subtitles.keyword`, `subtitles.keywords`, `subtitles.customkeyword`), and *Enable Subtitles on Dub* (`general.dubsubtitles`).
- **Dual BCP 47 / ISO 639-2 & Signs-Only Auto-Upgrade**: Matches both Kodi 20/21 (`jpn`/`eng`) and Kodi 22 (`ja`/`en`) stream codes seamlessly, and automatically upgrades sparse `<45`-cue Signs-only embed `.vtt` sidecars to Full Dialogue via `service.subtitles.kanso` when Full Dialogue is requested (or when a per-series subtitle override is configured).

### Category 6: Sort & Filter
- **Content Catalog Filters**: Filter directories by year, season, format, status, age rating, country of origin, genre, Dub-only/Show-Dub flags, and Adult (18+) (`search.adult`).
- **Source Resolution & Size Limits**: Min/max resolution (`4K`, `1080p`, `720p`, `SD`), file filters, and movie/episode GB bounds (`general.movie.maxGB`, `general.episode.maxGB`).
- **Sort Sourcing & Release Title Keyword Filters**: Interactive sort priority presets (`sort_select`), source audio filter (`general.source`), and 5 customizable include/exclude title keyword rules (`AND`/`OR`).
- **Release Group Sorting and Filtering**: Configure global default-empty **Preferred Release Groups** (`general.release_group.preferred` via `select_preferred`), **Multi-Group Sort Tie-Breaking** (`general.release_group.tiebreak`: `Equal Boost` vs `Strict Selection Order`), and **Excluded Release Groups** (`general.release_group.excluded` via `select_excluded`). Per-series selections in *Series Playback Profile* take strict precedence over global and SmartPlay defaults while falling back safely if 0 sources match.

### Category 7: Accounts (Debrid & Usenet)
- **7 Supported Backends**: Real-Debrid, Premiumize, AllDebrid, Debrid-Link, TorBox, EasyDebrid, and Easynews (OAuth device-code auth wherever supported).
- **Debrid Cloud Quota Guard & Opt-In Lazy Probe**: `debrid.quota_guard` (`true` by default) prunes the oldest stalled/error cloud transfers before adding new magnets (`NF-17`), while `debrid.lazy_cache_probe` (`false` opt-in) probes the top-3 Tier-3 candidates if batch cache lookup returns empty.

### Category 8: Watchlist (Sync & Trackers)
- **4 Native Trackers (`WatchlistFlavor`)**: **AniList**, **Kitsu**, **MyAnimeList (MAL)**, and **Simkl** with startup sync, paginated caching (`interface.watchlist.paging`, `interface.perpage.watchlist` 20–40 for 500+ libraries), and proactive background OAuth refresh in `service.kanso`.
- **External Trakt Bridge**: Optional scrobbling (`trakt.enabled`, `trakt.settings`, `trakt.script`) via the official `script.trakt` add-on (`script.trakt.ids` + MDBList ratings).
- **Multi-Tracker Conflict Engine & 429 Retry Queue**: Configure `watchlist.sync.conflict_policy` (`Highest Progress Wins`, `Primary Tracker Wins`, or `Latest Updated Timestamp Wins`). Rate-limited/failed scrobbles persist in `scrobble_retry_queue` and replay automatically in `service.kanso`. Use *Tools → Watchlist Telemetry* and *Cross-Watchlist Drift Auditor* for dry-run inspection and 1-click reconciliation.

### Category 9: Menu Customization
- Toggle, reorder, and reset Main, Sub, and Genre menus across all 8 content buckets (`Main Menus`, `Movies`, `TV Shows`, `TV Shorts`, `Specials`, `OVAs`, `ONAs`, `Music Videos`) via the interactive `menu_order.xml` editor.

### Category 10: Context Customization & Per-Series Profiles
- **Widget-Aware `context.kanso` (`v1.0.51`)**: Toggle any of the configurable context actions (`findrecommendations`, `findrelations`, `getwatchorder`, `viewreviews`, `viewstatistics`, `rescrape`, `sourceselect`, `logout`, `deletefromdatabase`, `watchlist`, `markedaswatched`, `markedasunwatched`, `markpreviouswatched`, `fanartselect`, `clearcache`, `inspectmappings`, `seriesprofile`) across in-addon lists and third-party skin widgets (resolving `mal_id` via `UniqueID`, `ListItem` property, or URL with no-op safety on non-Otaku `videodb://` items; directory views like `Get Watch Order`, `Find Recommendations`, and `Find Relations` use `ActivateWindow(Videos, ..., return)` when invoked outside Kodi's Videos window so widget selections navigate cleanly).
- **11-Row Per-Series Playback Profile (`SeriesProfileDialog`, `series_overrides`, `SCHEMA_VERSION = '1.0.17'`)**: Override Audio Language, Subtitle Language, Subtitle Mode (`Full Dialogue` / `Signs & Songs` / `Smart Pair`), Preferred Provider, Filler Auto-Skip Mode, scraper-only Cour `episode_offset` (never alters watchlist scrobbling), Intro/Outro skip offsets (`-30s` to `+30s`), Subtitle Timing Offset (`sub_offset_ms`), Multi-Select Preferred Release Groups (40 preconfigured groups + custom entry), and Multi-Select Excluded Release Groups per `mal_id`. Per-series overrides take strict precedence in `sortSources()` and `_trigger_auto_subtitle_download()`, falling back safely when 0 candidates match, and are included automatically in Backup & Restore.

---

## 4. Part B: `service.kanso` (`v1.3.4`) — 3 Categories

Open directly from **Tools → Background Service & Maintenance Settings**, **Settings → General → Setup Wizard**, or **Add-ons → My add-ons → Services → Kanso Background Service → Configure**.

### Category 11: Cache & Database
- **Cache Duration (TTL)**: Master cache toggle (`general.kodi.cache`) and independent hour TTL sliders for scrapers (`cache.scrapers.ttl`, default `8h`), torrents (`cache.torrents.ttl`, `24h`), metadata (`cache.metadata.ttl`, `24h`), and calendars (`cache.calendar.ttl`, `24h`).
- **Advanced SQLite Engine PRAGMAs**: `db.sqlite.cache_size_mb` (`2–64 MB`, default `16 MB`), `db.sqlite.mmap_size_mb` (`0–256 MB`, default `32 MB`, forced to `0` on low-RAM hardware), `db.sqlite.synchronous` (`OFF`/`NORMAL`/`FULL`, default `NORMAL`), and `db.sqlite.temp_store_ram`.
- **Cache Actions**: Selective purges (`clear_cache_all`, `clear_cache_scrapers`, `clear_cache_debrid`, `clear_cache_metadata`), live `refresh_hianime_domains`, `clean_settings`, and category reset.

### Category 12: Maintenance, Diagnostics & Storage
- **Diagnostics, Health & Maintenance Center (`open_diagnostics_hub`, `#30121`–`#30122`)**: 1-click launcher opening the dedicated 6-category Settings-style modal (`diagnostics_hub.xml`) consolidating System Health, real-time Scraper Health & Latency Analytics, 6-DB Database & Storage Telemetry, Cache & Media Maintenance, Watchlist Sync & Drift Audit, and Tri-Profile Backup/Restore & Recovery.
- **Database & Storage Diagnostics**: Inspect database/scraper stats (`database_stats`, `scraper_stats`, `clear_scraper_metrics`), run `PRAGMA integrity_check` (`check_db_integrity`) and `VACUUM` (`vacuum_databases`, auto-deferred to low-RAM `PASSIVE` checkpoint under 32-bit memory pressure), tune `general.memory_watermark_mb` (default `900 MB` RSS / `2600 MB` VmSize on `<= 2500 MB` sticks; automatically scales to `960 MB` RSS / `2900 MB` VmSize on `> 2500 MB` 3GB+ 32-bit hosts), and toggle `general.standby_throttling` (`NF-16`).
- **Dual Database Sync (`database.anime.kanso` v2.8)**: *Force Sync Anime Mappings DB* (`sync_mappings`) updates both read-only `?mode=ro` databases (`mappings.db` and correlated `anime_metadata.db`) using `.xz`/`.gz`, ETag + SHA-256 verification, `PRAGMA quick_check(1)`, and `.bak` rollback. System Health displays a **Correlated Metadata** row (rows, aliases, synopses, external IDs); if `anime_metadata.db` is unavailable, Otaku falls back seamlessly to `mappings.db`.
- **Data Recovery & Factory Reset**: View changelog, clear search/watch history or selected fanart, run completed watchlist sync, non-destructively `rebuild_database`, reset settings to defaults, or perform full `wipe_addon_data`.
- **Downloads & Unified Tri-Profile Import/Export**: Set `download.location`, launch `download_manager`, and export/import `.json` backups (`export_settings`/`backup_settings`, `import_settings`/`restore_settings`) covering all three add-ons (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`) plus `series_overrides` profiles.

### Category 13: Solvers, Network & Debug
- **Cloudflare & DDoS-GUARD Solver (FlareSolverr)**: `fs_enable`, `fs_url` (default `http://localhost:8191/v1`), and `fs_timeout` (`60s`). Requests full solved HTML (`returnOnlyCookies: False`) for JA3/JA4 TLS parity and powers Cloudflare 403 fallback on embed mirrors such as AnimePahe.
- **Megacloud Solver**: `ms_enable` and `ms_url` (default `http://localhost:4000/`).
- **Network Settings & Web-PDB**: Toggle IPv6 (`toggle_ipv6`) and HTTP/2 (`toggle_http2`), and configure optional remote debugging (`webpdb.enabled`, `webpdb.port`, `webpdb.mode`, `webpdb.trigger_now`).

---

## 5. Part C: `service.subtitles.kanso` (`v1.1.2`) — 2 Categories

Open directly from **Tools → Subtitle Service & Providers Settings**, **Settings → Subtitles → Open Subtitle Service & Providers Settings**, or **Add-ons → My add-ons → Subtitles → Kanso Subtitles → Configure**.

### Category 14: Subtitle Service
- **Native Subtitle Engine**:
  - `subtitles.enabled`, `subtitles.auto_search`, `subtitles.auto_download` (`MAX_AUTO_ATTEMPTS = 10` with URL deduplication, Season Pack demotion + `MAX_PACK_ATTEMPTS = 3`, `S1E21+` multi-season search, and `client.bypass_connectivity_gate()` isolation so blocked subtitle hosts never trip the global DNS gate).
  - `subtitles.prefer_sdh`, `subtitles.prefer_forced`, and ASS-tag-safe **Strip SDH Hearing-Impaired Tags** (`subtitles.strip_sdh_tags`).
  - **Chapter-Aligned Subtitle Calibration (`subtitles.auto_calibrate_chapters`)**: Opt-in (`false` by default) bounded `±3s..±12s` shift detection supporting OP-at-0s episodes (`intro_start <= 2.0s`) with ASS Title/Sign false-positive guards, synchronized with async `AniSkip`/chapter markers.
  - **Automatic Kodi OSD Subtitle Delay Persistence**: Adjusting Kodi's in-player *Subtitle offset / delay* slider while playing an external Otaku subtitle is read strictly read-only (`?mode=ro`) from `MyVideos*.db` (`settings.SubtitleDelay`) on stop/end and persisted non-destructively to `series_overrides` (`sub_offset_ms`) for subsequent episodes without double-shifting on replay.
  - **Instant Manual HLS Display**: Downloading a subtitle manually through Kodi's OSD `DialogSubtitles.xml` automatically runs `_nudge_hls_subtitle_render()` (`showSubtitles(True)` + `-0.25s` micro-seek) so `inputstream.adaptive` HLS streams render the new track immediately.
  - `subtitles.use_chardet` (UTF-8 encoding auto-detection), `subtitles.timeout` (`5–30s`, default `15s`), and `subtitles.results_limit` (`5–50`, default `20`).
- **Kodi Integration & Actions**: 1-click **Set as Kodi Default Subtitle Service** (`subtitles.set_kodi_default`), **Manual Subtitle Search** (`subtitles.manual_search`), shortcut back to Otaku playback subtitle settings (`open_otaku_settings`), and category reset.

### Category 15: Subtitle Providers (8 Providers)
Enable/disable each provider independently and enter optional credentials/API keys:
1. **OpenSubtitles** (`subtitles.provider.opensubtitles`, optional `username` & masked `password`) — supports `S1E21+` multi-season fallback queries.
2. **SubDL** (`subtitles.provider.subdl`, optional `apikey`) — supports `S1E21+` fallback queries.
3. **SubSource** (`subtitles.provider.subsource`, optional `apikey`) — queries multi-season entries on `S1E21+`.
4. **Podnadpisi** (`subtitles.provider.podnadpisi`).
5. **BSPlayer** (`subtitles.provider.bsplayer`).
6. **Addic7ed** (`subtitles.provider.addic7ed`).
7. **Jimaku (`jimaku.cc`)** (`subtitles.provider.jimaku`, masked `subtitles.jimaku.apikey`) — native Japanese anime subtitles via `anilist_id -> mal_id -> kitsu_id -> title` (zero network calls when API key is blank or non-Japanese is requested).
8. **AnimeTosho** (`subtitles.provider.animetosho`) — extracts standalone `.ass`/`.srt`/`.xz` attachments with 3-digit zero-padded episode and title+episode fallback.

---

## 6. Advanced Tuning Danger Zones (How Not to Break Your Setup)

> [!WARNING]
> Incorrect configuration in these areas can cause severe slowdowns, Kodi crashes, or missing streams. Read these guidelines carefully before modifying advanced settings.

### SQLite PRAGMAs: Cache, MMAP & Memory Storage
Located under: `Otaku Service (service.kanso) → Cache & Database → Advanced SQLite Engine PRAGMAs`

1. **`db.sqlite.mmap_size_mb` (Memory-Mapped I/O)**:
   - *Safe Values*: Automatically forced to `PRAGMA mmap_size = 0` (Disabled) across both read-write and read-only (`info.db`, `mappings.db`, `anime_metadata.db`) pools whenever `control.is_low_memory()` detects 32-bit/low-RAM hardware (`C-37`); `64` to `128 MB` on 64-bit Shield / PC.
   - *Danger*: Setting large MMAP sizes on a 32-bit Android streaming stick causes virtual-address-space fragmentation and native `std::bad_alloc` crashes to the home screen.
2. **`db.sqlite.cache_size_mb` (SQLite Page Cache)**:
   - *Safe Values*: `16 MB` on streaming sticks; `32` to `64 MB` on Shield/PC (`64 MB` slider maximum).
3. **`db.sqlite.temp_store_ram` (In-Memory Temp Store)**:
   - *Safe Values*: `false` (Disk) on low-end devices; `true` on Shield/PC.
   - *Danger*: When enabled on devices with `<2GB` RAM, sorting a large watchlist can exhaust available process RAM.
4. **`db.sqlite.synchronous` (Disk Sync Mode)**:
   - *Default*: `NORMAL`.
   - *Danger*: Setting this to `OFF` can corrupt your watchlist database if your device suffers a sudden power loss or Kodi is force-closed during a write.

---

### CPython Language Invoker (Re-use Language Invoker)
Located under: `Kanso (plugin.video.kanso) → General → Language Invoker`

- **What it does**: Controls whether Kodi terminates the Python interpreter after every menu action (`false`) or keeps it alive in memory (`true`).
- **When to enable (`true`)**: Recommended for powerful devices (Shield Pro, PC, Mac, Linux). Navigating menus is nearly instantaneous because the Python interpreter remains primed.
- **When to disable (`false`)**: Recommended for low-RAM streaming sticks (FireStick 4K, Chromecast with Google TV, Onn 4K). Keeping Python alive continuously consumes 80MB–150MB of RAM. If you encounter crashes returning from video playback, **disable** this setting immediately.

---

### Custom View IDs
Located under: `Kanso (plugin.video.kanso) → General → General Customization`

- **Setting**: `interface.viewidswitch` ("Enable Custom View IDs").
- **Danger**: View IDs are skin-specific integers (e.g., `50`, `500`, `501`). Entering an ID number that your active Kodi skin does not define causes directory listings to appear **blank** or invisible.
- **Recovery**: Open `Kanso → General → General Customization` and toggle *Enable Custom View IDs* to **Off**.

---

### Stream Size Limits vs. Missing Sources
Located under: `Kanso (plugin.video.kanso) → Sort & Filter → Source Filters`

- **Settings**: `general.movie.maxGB` and `general.episode.maxGB`.
- **Common User Error**: Setting the episode size limit too low (e.g., `1 GB`). High-bitrate 1080p anime releases (BDMVs or Dual-Audio releases from SubsPlease or Erai-raws) frequently measure 1.2 GB to 2.5 GB per episode. Setting `1 GB` filters them out and reports **"No stream available"**.
- **Safe Recommendation**: Set Episode Max Size to `0` (Unlimited) or at least `4 GB`. Set Movie Max Size to `0` or `15 GB+`.

---

### Scraper Concurrency & Timeouts
Located under: `Kanso (plugin.video.kanso) → Scraping → General Scraping`

- **Settings**: `scraper.concurrency.workers` and `general.timeout`.
- **Danger**: Setting concurrency workers to `20+` can overwhelm consumer routers and streaming-stick Wi-Fi chips with simultaneous DNS queries and TLS handshakes, causing dropped packets and failed scrapes.
- **Safe Recommendation**: Set workers between `4` and `10`. Keep timeout between `8` and `15` seconds.

---

### Data Recovery: Database Rebuild vs. Factory Reset
Located under: `Otaku Service (service.kanso) → Maintenance → Data Recovery & Factory Reset`

- **Rebuild Database (`rebuild_database`)**:
  - *Safe*: Resets and cleans the internal SQLite schema, clears cache tables, and pulls a fresh copy of your watchlists from your authenticated accounts (AniList, Kitsu, MAL, Simkl).
  - *Does NOT delete*: Account credentials, API keys, Debrid tokens, or settings.
- **Factory Reset (`wipe_addon_data`)**:
  - *DESTRUCTIVE*: Completely wipes add-on data across the suite. All credentials, API tokens, history, `series_overrides`, and custom settings are irreversibly erased. Export a backup first unless performing a full clean reinstall.

---

## 7. Troubleshooting & Emergency Recovery

### Issue: "No Stream Available" on Airing or Sequel Shows
1. Open `Kanso → Sort & Filter → Source Filters` and confirm `Max GB` limits are not set too low.
2. Check `Kanso → Accounts` to confirm your Debrid subscription is active and its OAuth token is valid.
3. Open `Otaku Service → Maintenance → Database & Storage Diagnostics` and run **Force Sync Anime Mappings DB** (`sync_mappings`) to refresh both `mappings.db` and `anime_metadata.db`.

### Issue: Subtitles are Garbled, Missing, or Out of Sync
1. Open `Otaku Subtitles (service.subtitles.kanso) → Subtitle Service` (reachable via `Kanso → Settings → Subtitles` or `Tools`).
2. Confirm **Detect Character Encoding (`subtitles.use_chardet`)** is **Enabled** so legacy encodings convert cleanly to UTF-8.
3. If an external subtitle is shifted by a fixed offset (e.g., commercial bumper difference), adjust Kodi's in-player *Subtitle offset* slider once—Otaku automatically reads your persisted `SubtitleDelay` from `MyVideos*.db` on stop/end and saves it to the show's *Series Playback Profile* for future episodes. You can also opt into `subtitles.auto_calibrate_chapters` for automatic chapter-aligned detection.

### Issue: Directory Listings are Blank or Won't Load
1. Open `Kanso → General → General Customization` and disable **Enable Custom View IDs** (`interface.viewidswitch`).
2. If still blank, open `Otaku Service → Maintenance → Database & Storage Diagnostics` and run **Check SQLite DB Integrity** followed by **Vacuum SQLite Databases**.

---

*plugin.video.kanso Configuration Guide (`v6.11.0`) — Documented and maintained for the RPDevs-Builds Project Workspace.*
