# plugin.video.kanso Scrapers, Embed Extractors & Debrid Playbook

This playbook documents the implementation contracts, anti-bot fallbacks, mirror rotation strategies, and debrid cache-check workflows for all 17 scraper modules in [`resources/lib/pages/`](../resources/lib/pages/), the embed extractor pipeline in [`resources/lib/ui/`](../resources/lib/ui/), and the 10 modules (7 providers + cache/cloud/coordinator) in [`resources/lib/debrid/`](../resources/lib/debrid/).

---

## 1. Scraper Orchestration & Execution Pool ([`pages/__init__.py`](../resources/lib/pages/__init__.py))

### 1.1 Parallel Worker Lifecycle
- **Fan-Out Dispatch**: `getSourcesHelper()` spawns semaphore-throttled (`scraper.concurrency.workers`, bounded `2..16`) worker threads across four provider classes:
  1. **Torrent Scrapers** (`nyaa`, `animetosho`, `nekobt`, `torrentio`, `bitsearch`, `piratebay`)
  2. **Debrid Cloud & Local Scanners** (`debrid_cloudfiles`, `localfiles`)
  3. **Usenet / Hoster Scrapers** (`easynews`)
  4. **Direct Embed Scrapers** (`animepahe`, `gogo` [`gogoanime.py`], `hianime`, `anikoto`, `watchnixtoons2`)
- **Timeout, Early-Exit & `LatencyGrace` Modes**:
  - **Standard Mode (`rescrape=False, source_select=False`)**: Runs up to `min(30, max(5, general.timeout or 20))` seconds (default **`20s`**). Supports per-class early termination (`general.terminate.oncloud`, `general.terminate.onlocal`, `general.terminate.ontorrent`). If the primary deadline expires with `0` cached torrents/cloud/local files while embed workers are still active, **LatencyGrace** extends the deadline once by **`+2.0s` to `+8.0s`** derived from per-provider p90 latencies (`scraper_latency_samples_v1`, `min_samples=3`) or **`4.0s`** cold-start default.
  - **Full Discovery Modes (`source_select=True` vs `rescrape=True`)**:
    - Both enforce a **`30s`** deadline and disable early termination and `LatencyGrace`.
    - **`rescrape=True` additionally** resets `AdaptiveCircuitBreaker` (`circuit_breaker.reset()`), clears negative mirror cooldowns (`domains.clear_mirror_failures()`), and bypasses per-provider `database.get()` and local `debrid_cache` reads so every enabled scraper and mirror runs completely fresh.
- **Real-Time Analytics & Cross-Invoker Hydration (`v6.11.0`)**:
  - Every worker (`_torrent_sources_worker`, `_hoster_sources_worker`, `_embed_sources_worker`) inspects thread-local `database.was_last_get_cache_hit()` and calls `database.record_provider_scrape_event(provider, elapsed_s, cache_hit=..., source_count=..., error=..., category=...)`, writing compact JSON to `scraper_analytics_v2` (strictly keeping cache hits out of live `p50`/`p90` latency buffers).
  - Dashboards (`database.get_scraper_metrics_report()`, `DiagnosticsHubDialog`) always hydrate persisted cross-invoker state via `circuit_breaker.get_snapshot()` and `domains.get_failed_mirrors()`, and `database.clear_scraper_metrics()` resets breakers, mirror cooldowns, latency/analytics buffers, and provider cache entries together.

---

## 2. Torrent, Cloud, Local & Hoster Scrapers

| Module | Provider ID | Source Type | Architecture & Key Invariants |
|---|---|---|---|
| [`pages/nyaa.py`](../resources/lib/pages/nyaa.py) | `nyaa` | `torrent` | Queries Nyaa (`https://nyaa.si/` <-> `https://nyaa-si.translate.goog/?_x_tr_sl=es&_x_tr_tl=en&_x_tr_hl=en`) HTML listings. Merges episode queries and `show_pack` batch queries into a **single** `parallel_process` pool, parses rows via BeautifulSoup `.find()`/`.find_all()` (zero `soupsieve`), deduplicates magnet infohashes, and invokes a **single batched** `Debrid().torrentCacheCheck()`. Implements thread-safe sticky `direct <-> translate.goog` alt-host switching. |
| [`pages/animetosho.py`](../resources/lib/pages/animetosho.py) | `animetosho` | `torrent` | Scrapes AnimeTosho search HTML (`https://animetosho.net/search` <-> `https://animetosho-net.translate.goog/`), merging primary, batch, AniDB ID (`aids`), season variation, and `show_pack` tasks into one `parallel_process` pool. Deduplicates hashes prior to single-batch `torrentCacheCheck()` and falls back between direct and `translate.goog` proxy on HTTP `>= 400` or connection errors. |
| [`pages/torrentio.py`](../resources/lib/pages/torrentio.py) | `torrentio` | `torrent` | Queries Stremio-compatible Torrentio manifest API (`torrentio.strem.fun`) using `imdb_id` / `kitsu_id` (`stream/series/kitsu:<id>:<ep>.json`). Extracts infohashes, file indexes, and embedded seeder/size metadata before batch debrid cache verification. |
| [`pages/nekobt.py`](../resources/lib/pages/nekobt.py) | `nekobt` | `torrent` | Queries NekoBT JSON API (`nekobt.to/api/v1/torrents/search`) with automatic token/pagination handling, title isolation scoring, and single-batch debrid cache check. |
| [`pages/bitsearch.py`](../resources/lib/pages/bitsearch.py) | `bitsearch` | `torrent` | Scrapes Bitsearch magnet listings (`bitsearch.to/search`) with `isolate_show_title` + `score_title_candidate` filtering and batch debrid verification. |
| [`pages/piratebay.py`](../resources/lib/pages/piratebay.py) | `piratebay` | `torrent` | Queries Apibay JSON endpoint (`apibay.org/q.php`) in category `200` (Video), converts infohashes to magnet URIs, filters via `source_utils`, and batch-checks debrid cache. |
| [`pages/debrid_cloudfiles.py`](../resources/lib/pages/debrid_cloudfiles.py) | `cloud` | `cloud` | Searches the user's personal cloud storage across enabled debrid accounts (`Real-Debrid`, `AllDebrid`, `Premiumize`, `TorBox`, `Debrid-Link`) for pre-existing matching episode files (`cached=True`). |
| [`pages/localfiles.py`](../resources/lib/pages/localfiles.py) | `local` | `local` | Recursively scans the configured local/SMB/NFS media directory (`folder.location`) for matching anime video files (`.mkv`, `.mp4`, `.avi`) and sidecar subtitles. |
| [`pages/easynews.py`](../resources/lib/pages/easynews.py) | `easynews` | `hoster` | Queries Easynews Usenet member search API (`members.easynews.com/2.0/search/solr-search/`), filters out password-protected/virus/sample archives, and builds direct authenticated HTTP stream URLs via [`debrid/easynews.py`](../resources/lib/debrid/easynews.py). |

> [!IMPORTANT]
> **Torrent Scraper Mandatory Rules**:
> 1. **Single-Batch Debrid Cache Check**: Never call `Debrid().torrentCacheCheck()` inside per-query loops. Merge all episode and `show_pack` queries into one candidate list, deduplicate by lowercase `hash`, run `source_utils.filter_sources()` (which expands sequel aliases via `expand_sequel_season_aliases()`), and execute **one** `torrentCacheCheck()` call per scraper.
> 2. **Query-String-Safe `translate.goog` Joining**: Always append query parameters using `'&' if '?' in url else '?'` (and `domains.join_url()`) because `translate.goog` URLs already contain `?_x_tr_sl=...&_x_tr_tl=en&_x_tr_hl=en`.

---

## 3. Direct Embed Scrapers & Extractor Chain

### 3.1 Embed Scrapers (`pages/*.py`)

| Module | Provider ID | Status | Architecture, Mirror Rotation & Caching |
|---|---|---|---|
| [`pages/hianime.py`](../resources/lib/pages/hianime.py) | `hianime` | **Active** | Rotates across live healthy mirrors from [`ui/domains.py`](../resources/lib/ui/domains.py) (`hianime.at`, `hianime.ba`, `hianime.gy`, `hianime.lu`, `hianime.tr`, `hianimetv.bz`; auto-refreshes from `hianime.pw` if all fail while internet is reachable). Caches resolved `(mirror, mal_id) -> anime_id` mappings in memory for **24 hours** (`_ANIME_ID_CACHE`), records mirror failures in `Window(10000)` `kanso.failed_mirrors` (cleared by `domains.clear_mirror_failures()` on `rescrape=True`), and extracts `ryu`/`volt`/`ayame` streams via `megaplay_extractor.py` / `megacloud_extractor.py`. |
| [`pages/anikoto.py`](../resources/lib/pages/anikoto.py) | `anikoto` | **Active** | Scrapes AniKoto (`anikoto.com`) and redirect mirrors with category-page HTML fallbacks, normalizes Sub and Dub server candidate lists, and resolves prioritized embed hosts sequentially via `embed_extractor.py`. |
| [`pages/animepahe.py`](../resources/lib/pages/animepahe.py) | `animepahe` | **Active (v6.9.2)** | Rotates across `animepahe.pw`, `animepahe.com`, `animepahe.org`, and `animepahe-pw.translate.goog` proxy. Resolves legacy MALSync `/a/<id>` redirects dynamically to `/anime/{uuid}` sessions on the active origin, applies per-mirror cooldowns (**`900s`** on search-API failure, **`3600s`** on release-API failure), supports FlareSolverr bypass for Cloudflare HTTP 403/JS challenges, and extracts Kwik (`kwik.si` / `kwik.cx`) HLS streams with resolution and Sub/Dub badges. |
| [`pages/gogoanime.py`](../resources/lib/pages/gogoanime.py) | `gogo` | **Active** | Scrapes Gogoanime / Anitaku mirrors (`gogoanime.me`, `anitaku.bz` via `provider.gogoalt`, `anitaku.pe`), resolves both Sub and Dub slug variants with category-page HTML fallback, and extracts prioritized multi-server embed links. |
| [`pages/watchnixtoons2.py`](../resources/lib/pages/watchnixtoons2.py) | `watchnixtoons2` | **Active** | Scrapes WatchNixToons2 / WCO (`wcostream.tv`) catalog endpoints for English Dubbed and Subbed streams and resolves direct MP4/HLS video URLs with required `Referer` headers. |
| [`pages/animekai.py`](../resources/lib/pages/animekai.py) | `animekai` | **Commented Out** | Full 483-line scraper targeting `animekai.to` + `megacloud_extractor.py`; currently commented out in `pages/__init__.py:_EMBED_MODULES` (not a no-op stub). |
| [`pages/aniwave.py`](../resources/lib/pages/aniwave.py), [`pages/animixplay.py`](../resources/lib/pages/animixplay.py) | Defunct stubs | **Disabled / 0ms No-Op** | 17-line no-op stubs returning `[]` immediately for backward settings/module compatibility after upstream site shutdowns. |

### 3.2 Domain-Agnostic Embed Extractors (`resources/lib/ui/`)
- **[`ui/embed_extractor.py`](../resources/lib/ui/embed_extractor.py)**: Central dispatcher (`load_video_from_url(in_url)`) registering **16** embed host families:
  1. `Mp4Upload` (`mp4upload.com`)
  2. `Kwik` (`kwik.cx`, `kwik.si`)
  3. `YourUpload` (`yourupload.com`)
  4. `MixDrop` (`mixdrop.*`, `mixdroop.*`, `mixdrp.*`)
  5. `OkRu` (`ok.ru`, `odnoklassniki.ru`)
  6. `Doodstream` (`dood.*`, `dooodster.com`, `ds2play.com`, `ds2video.com`)
  7. `GoLoad / Gogo` (`gogo-stream.com`, `gogo-play.net`, `goload.*`, `gogohd.*`, `playtaku.*`, `embtaku.*`, `s3taku.com`)
  8. `StreamTape` (`streamtape.com`)
  9. `Filemoon` (`filemoon.sx`, `kerapoxy.cc`, `smdfs40r.skin`, `1azayf9w.xyz`)
  10. `EmbedRise` (`embedrise.com`)
  11. `StreamWish / FileLions` (`streamwish.*`, `wishembed.pro`, `embedwish.com`, `filelions.*`, `*wish.pro`, `*lions.pro`)
  12. `FuseVideo` (`fusevideo.net`, `fusevideo.io`)
  13. `Voe` (`voe.sx` + rotating clone domains)
  14. `LuluStream / Luluvdo` (`lulustream.com`, `luluvdo.com`, `kinoger.pw`)
  15. `MegaCloud / RabbitStream / RapidCloud / MegaUp` (`megacloud.tv`, `megacloud.blog`, `rabbitstream.net`, `rapid-cloud.co`, `megaf.cc`, `4spromax.site`, `megaup.live`)
  16. `MegaPlay` (`megaplay.buzz`)
  - **Domain-Agnostic Invariant**: Never hardcode single-domain allowlists inside hash decoders or server parsers; dynamically derive API origins via `f"{parsed.scheme}://{parsed.netloc}"`.
  - **Multi-Server Fallback Order**: When a scraper returns a prioritized candidate list of servers, `Resolver` resolves sequentially until a valid stream (`HTTP 200`/`206` probed with `Range: bytes=0-0`) succeeds.
- **[`ui/megaplay_extractor.py`](../resources/lib/ui/megaplay_extractor.py) & [`ui/megacloud_extractor.py`](../resources/lib/ui/megacloud_extractor.py)**:
  - Decrypts MegaPlay / MegaCloud / RapidCloud AJAX `getSources` payloads, extracts `.m3u8` master playlists and `.vtt` subtitle tracks, validates `.vtt` cues via `embed_extractor.get_sub()`, and flags sparse Signs-only tracks (`0 < cues < 45` and `< 3500` chars).

---

## 4. Anti-Bot / Cloudflare WAF Fast-Fail & Debrid Provider Matrix

### 4.1 Cloudflare WAF, FlareSolverr & Shared Network Guards
Implemented across [`ui/client.py`](../resources/lib/ui/client.py), [`kanso_service/circuit_breaker.py`](../../service.kanso/resources/lib/kanso_service/circuit_breaker.py), and [`kanso_service/connectivity.py`](../../service.kanso/resources/lib/kanso_service/connectivity.py):
1. **Hard WAF `<500ms` Fast-Fail**: `_is_cf_hard_waf_block()` detects hard IP blocks (`Attention Required! | Cloudflare`) and immediately aborts without blocking scraper threads or wasting FlareSolverr budget; `AdaptiveCircuitBreaker` (`kanso_service/circuit_breaker.py`) escalates failing hosts across `300s -> 900s -> 3600s` cooldowns.
2. **FlareSolverr Direct HTML Return (`returnOnlyCookies: False`)**: Configured in [`service.kanso/resources/settings.xml`](../../service.kanso/resources/settings.xml) via **`fs_enable`**, **`fs_url`**, and **`fs_timeout`**. Because Python `urllib` fails Cloudflare JA3/JA4 TLS fingerprint checks if `cf_clearance` cookies are replayed, `client.py` requests solved HTML bodies directly (`returnOnlyCookies: False`) from FlareSolverr.
3. **15s Shared `ConnectivityGate`**: [`kanso_service/connectivity.py`](../../service.kanso/resources/lib/kanso_service/connectivity.py) pauses outbound calls for 15s (`kanso.dns_gate_until`) upon `>= 2` distinct host DNS failures within 5s (or failed port-443/53 TCP probe), preventing transient local network outages from falsely tripping `AdaptiveCircuitBreaker`.

### 4.2 Debrid Provider Matrix (`resources/lib/debrid/` — 10 Files, 7 Providers)
Coordinated by [`debrid/__init__.py`](../resources/lib/debrid/__init__.py) alongside [`debrid/debrid_cache.py`](../resources/lib/debrid/debrid_cache.py) and [`debrid/debrid_cloud.py`](../resources/lib/debrid/debrid_cloud.py):

| Module | Provider Class | Cache-Check & Opt-In Lazy Probe Strategy | Resolution, Cloud Capacity (NF-17) & Rate-Limit Contract |
|---|---|---|---|
| [`debrid/real_debrid.py`](../resources/lib/debrid/real_debrid.py) | `RealDebrid` | Local SQLite `debrid_cache` + external `Torrentio` & `DMM` checks (`debrid_cache.check_rd_cache()`) + opt-in Top-N `lazy_probe_cached_torrents()` (`debrid.lazy_cache_probe`: adds magnet, selects files, checks `downloaded`, deletes uncached transfers, persists positive hits). | Calls NF-17 `ensure_cloud_capacity(max_active_slots=25)` before adding magnets, selects matching episode file via `source_utils.get_best_match()`, unlocks via `/unrestrict/link`. Honors HTTP 429 `Retry-After` (`<= 3s` + jitter). |
| [`debrid/all_debrid.py`](../resources/lib/debrid/all_debrid.py) | `AllDebrid` | **v4.1 API** (`https://api.alldebrid.com/v4.1`). Local `debrid_cache` + external `AIOStreams` check (`debrid_cache.check_ad_cache()`) + opt-in `lazy_probe_cached_torrents()` (removes uncached magnets immediately). | Calls NF-17 `ensure_cloud_capacity(max_active_slots=25)`, uploads via `/v4.1/magnet/upload`, traverses file tree, unlocks target episode via `/v4.1/link/unlock`. |
| [`debrid/premiumize.py`](../resources/lib/debrid/premiumize.py) | `Premiumize` | `/api/cache/check` batch hash query, falling back to opt-in `lazy_probe_cached_torrents()` (via `transfer/directdl` without leaving uncached debris) if bulk check is blocked. | Uses `/api/transfer/directdl` for instant season-pack file selection and NF-17 `ensure_cloud_capacity(max_active_slots=25)` for uncached transfers. |
| [`debrid/debrid_link.py`](../resources/lib/debrid/debrid_link.py) | `DebridLink` | **Uncached-only in `debrid_link_worker()`** (no bulk cache-check endpoint queried; passes scraped torrents into `debridlinkUnCached`). | Resolves on demand via `/api/v2/seedbox/add`, `/seedbox/{id}/infos`, and `/seedbox/{id}/remove` with episode file matching. |
| [`debrid/torbox.py`](../resources/lib/debrid/torbox.py) | `TorBox` | `/v1/api/torrents/checkcached` (`hash` batch, `list_files=true`), falling back to opt-in `lazy_probe_cached_torrents()` if bulk check is blocked. | Calls NF-17 `ensure_cloud_capacity(max_active_slots=10)`, creates torrent (`/torrents/createtorrent`), matches episode file ID, and calls `/torrents/requestdl`. |
| [`debrid/easydebrid.py`](../resources/lib/debrid/easydebrid.py) | `EasyDebrid` | `/v1/link/lookup` batch magnet cache check (cached-only; does not support uncached torrents). | Generates direct links via `/v1/link/generate` and matches target episode via `source_utils.get_best_match()`. |
| [`debrid/easynews.py`](../resources/lib/debrid/easynews.py) | `Easynews` | Direct Usenet search (`members.easynews.com`), treated as pre-cached hoster streams (`cached_only`). | Resolves authenticated HTTP stream URLs directly for `pages/easynews.py` (no torrent/magnet download stage). |
