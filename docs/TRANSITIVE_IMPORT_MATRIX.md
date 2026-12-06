# plugin.video.kanso Transitive Import Closure, Manifest & HTTP Transport Matrix

Authoritative AST-verified reference for Kodi `CPythonInvoker` import closures, quad-addon `addon.xml` `<requires>` parity, cross-addon `sys.path` reach-backs, and direct outbound HTTP transport call sites across all 4 add-ons (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`).

> **Related Docs:** [ARCHITECTURE.md](ARCHITECTURE.md) · [INTEGRATIONS.md](INTEGRATIONS.md) · [CORE_MODULE_SYMBOLS_AND_ROUTING.md](CORE_MODULE_SYMBOLS_AND_ROUTING.md) · [SCRAPERS_AND_EXTRACTORS.md](SCRAPERS_AND_EXTRACTORS.md) · [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md) · [AGENTS.md](../AGENTS.md)

---

## 1. Transitive Import Closure Matrix

Every import across the 17 core modules below is classified into four buckets:
1. **Stdlib** (Python 3.11–3.14 standard library; zero PEP 594 removed modules)
2. **Kodi C++** (`xbmc`, `xbmcaddon`, `xbmcgui`, `xbmcvfs`, `xbmcplugin`)
3. **Third-Party Kodi `script.module.*`** (`bs4`, `pyqrcode`, `inputstreamhelper`, `web_pdb`, optional `chardet`)
4. **Intra-Otaku** (`kanso_service.*`, `resources.*`, `service`)

> **Zero `requests` / `urllib3` / `certifi` / `idna` / `six`:** Across all 4 add-ons (**172** runtime source files), **0** files import `requests`, `urllib3`, `certifi`, `idna`, `charset_normalizer`, or `six`. All HTTP transport uses Python stdlib `urllib.request` + `http.client` + `ssl`.

### 1.1 `service.kanso/` — 10 AST-Enforced Leaf Modules vs. Daemon/Entrypoint

All **10** leaf modules under [`service.kanso/resources/lib/kanso_service/`](../../service.kanso/resources/lib/kanso_service) are mechanically guaranteed to have **zero `resources.*` (plugin) imports** and **zero third-party `script.module.*` imports** by `test_kanso_service_leaf_modules_zero_plugin_imports` in [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py):

| Module | Role | Direct Stdlib | Direct Kodi C++ | Direct 3rd-Party | Direct Intra-Otaku | Top-Level Closure (Files / 3rd-Party) | Full Closure incl. Lazy (Files / 3rd-Party) |
|---|---|---|---|---|---|---|---|
| [`kanso_service/__init__.py`](../../service.kanso/resources/lib/kanso_service/__init__.py) | Package init | *(none)* | *(none)* | *(none)* | *(none)* | `0` / *(none)* | `0` / *(none)* |
| [`kanso_service/safe_json.py`](../../service.kanso/resources/lib/kanso_service/safe_json.py) | **Leaf #1** (`safe_json`, `loads_json`) | `json` | *(none)* | *(none)* | *(none)* | `0` / *(none)* | `0` / *(none)* |
| [`kanso_service/sqlite_pool.py`](../../service.kanso/resources/lib/kanso_service/sqlite_pool.py) | **Leaf #2** (thread-local RO/WAL pool + `verify_sqlite_integrity`) | `os`, `random`, `sqlite3`, `threading`, `time`, `urllib` | *(none)* | *(none)* | *(none)* | `0` / *(none)* | `0` / *(none)* |
| [`kanso_service/metrics.py`](../../service.kanso/resources/lib/kanso_service/metrics.py) | **Leaf #3** (`KANSO_METRIC` formatter) | `re` | `xbmc` | *(none)* | *(none)* | `0` / *(none)* | `0` / *(none)* |
| [`kanso_service/migration.py`](../../service.kanso/resources/lib/kanso_service/migration.py) | **Leaf #4** (pre-prune XML migration) | `os`, `xml` | `xbmc`, `xbmcaddon`, `xbmcvfs` | *(none)* | `kanso_service.metrics` | `1` / *(none)* | `1` / *(none)* |
| [`kanso_service/connectivity.py`](../../service.kanso/resources/lib/kanso_service/connectivity.py) | **Leaf #5** (`ConnectivityGate`) | `contextlib`, `errno`, `socket`, `threading`, `time` | `xbmcgui` | *(none)* | `kanso_service.metrics` | `1` / *(none)* | `1` / *(none)* |
| [`kanso_service/circuit_breaker.py`](../../service.kanso/resources/lib/kanso_service/circuit_breaker.py) | **Leaf #6** (`AdaptiveCircuitBreaker`) | `json`, `threading`, `time` | `xbmc`, `xbmcgui` | *(none)* | `kanso_service.connectivity`, `kanso_service.safe_json` | `3` / *(none)* | `3` / *(none)* |
| [`kanso_service/vfs.py`](../../service.kanso/resources/lib/kanso_service/vfs.py) | **Leaf #7** (`atomic_write_*`, `clean_art_dict`) | `json`, `os`, `threading` | `xbmc`, `xbmcvfs` | *(none)* | *(none)* | `0` / *(none)* | `0` / *(none)* |
| [`kanso_service/settings_proxy.py`](../../service.kanso/resources/lib/kanso_service/settings_proxy.py) | **Leaf #8** (6 SWIG proxies, `SettingsRouter`, `release_proxies`) | `json`, `os`, `time` | `xbmc`, `xbmcaddon`, `xbmcgui`, `xbmcvfs` | *(none)* | `kanso_service.{migration,safe_json}` | `2` / *(none)* | `2` / *(none)* |
| [`kanso_service/http_client.py`](../../service.kanso/resources/lib/kanso_service/http_client.py) | **Leaf #9** (HTTP core, `Response`, `Session`, `PROTOCOL_TLS_CLIENT`, `parse_retry_after`) | `email`, `gzip`, `http`, `io`, `json`, `os`, `random`, `re`, `socket`, `ssl`, `sys`, `threading`, `time`, `urllib` | `xbmc`, `xbmcvfs` | *(none)* | `kanso_service.{connectivity,safe_json}` | `3` / *(none)* | `3` / *(none)* |
| [`kanso_service/sync.py`](../../service.kanso/resources/lib/kanso_service/sync.py) | **Leaf #10** (Dual-DB & `dub_json` sync w/ `configure_hooks`) | `gzip`, `hashlib`, `lzma`, `os`, `shutil`, `threading`, `time` | `xbmc`, `xbmcvfs` | *(none)* | `kanso_service.{http_client,safe_json,settings_proxy,sqlite_pool,vfs}` | `8` / *(none)* | `8` / *(none)* |
| [`service.kanso/service.py`](../../service.kanso/service.py) | `xbmc.service` entrypoint | `os`, `sys`, `threading`, `time`, `xml` | `xbmc`, `xbmcaddon`, `xbmcvfs` | *(none)* | Top: `kanso_service.migration`; Lazy (post-registration): `kanso_service.{daemon,sync}`, `resources.lib.ui.{control,database,database_sync,domains}` | `2` / *(none)* | `142` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`kanso_service/daemon.py`](../../service.kanso/resources/lib/kanso_service/daemon.py) | 15-min loop, `MultipageWorker`, `Monitor` | `json`, `os`, `threading`, `time`, `urllib`, `xml` | `xbmc` | *(none)* | `kanso_service.sync`, `service`, `resources.lib.{AniListBrowser,AnimeSchedule,MalBrowser,WatchlistFlavor,debrid,endpoints,ui}` | `10` / *(none)* | `141` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |

### 1.2 Companion Entrypoints & Core `plugin.video.kanso/resources/lib/ui/` Modules

| Module | Direct Stdlib | Direct Kodi C++ | Direct 3rd-Party | Direct Intra-Otaku | Top-Level Closure (Files / 3rd-Party) | Full Closure incl. Lazy (Files / 3rd-Party) |
|---|---|---|---|---|---|---|
| [`service.subtitles.kanso/service.py`](../../service.subtitles.kanso/service.py) | `json`, `os`, `sys`, `threading`, `typing`, `urllib` | `xbmc`, `xbmcaddon`, `xbmcgui`, `xbmcplugin`, `xbmcvfs` | *(none)* | Lazy only: `kanso_service.migration`, `resources.lib.ui.control`, `resources.lib.subtitles`, `resources.lib.subtitles.models` | **`0`** / *(none)* | `139` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`context.kanso/default.py`](../../context.kanso/default.py) | `sys`, `urllib` | `xbmc`, `xbmcgui` | *(none)* | *(none — zero cross-addon imports)* | **`0`** / *(none)* | **`0`** / *(none)* |
| [`ui/control.py`](../resources/lib/ui/control.py) | `concurrent`, `ctypes`, `functools`, `gc`, `json`, `os`, `random`, `re`, `shutil`, `socket`, `subprocess`, `sys`, `threading`, `time`, `unicodedata`, `urllib` | `xbmc`, `xbmcaddon`, `xbmcgui`, `xbmcplugin`, `xbmcvfs` | Lazy: `web_pdb` (`L1704`) | Top: `kanso_service.{metrics,safe_json}`; Lazy: `resources.lib.ui.{database,settings_manager,source_utils}`, `resources.lib.windows.base_window` | **`2`** / *(none)* | `138` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`ui/client.py`](../resources/lib/ui/client.py) | `gzip`, `http`, `io`, `json`, `os`, `random`, `re`, `socket`, `ssl`, `sys`, `threading`, `time`, `urllib` | `xbmcvfs` | *(none)* | Top: `kanso_service.connectivity`, `resources.lib.ui.control`; Lazy: `resources.lib.ui.domains` | **`4`** / *(none)* | `138` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`ui/database.py`](../resources/lib/ui/database.py) | `ast`, `atexit`, `builtins`, `datetime`, `hashlib`, `io`, `json`, `os`, `pickle`, `random`, `re`, `sqlite3`, `threading`, `time`, `traceback` | `xbmcgui`, `xbmcvfs` | *(none)* | Top: `kanso_service.sqlite_pool`, `resources.lib.ui.control`; Lazy: `debrid.debrid_cache`, `indexers.simkl`, `pages`, `ui.{client,database_sync,domains,source_utils}` | **`5`** / *(none)* | `138` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`ui/database_sync.py`](../resources/lib/ui/database_sync.py) | `datetime`, `sqlite3` | `xbmcvfs` | *(none)* | Top: `resources.lib.ui.{control,database}`; Lazy: `resources.lib.ui.BrowserBase`, `service` | **`6`** / *(none)* | `138` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |
| [`ui/player.py`](../resources/lib/ui/player.py) | `json`, `os`, `pathlib`, `re`, `sqlite3`, `threading`, `time`, `urllib` | `xbmc`, `xbmcgui`, `xbmcvfs` | *(none)* | Top: `service`, `resources.lib.{endpoints,indexers,pages,ui.{control,database,source_utils}}`; Lazy: `AnimeSchedule`, `Main`, `MetaBrowser`, `subtitles`, `ui.{domains,embed_extractor,utils}`, `windows.{playing_next,resolver,skip_intro,still_watching}` | **`56`** / `bs4` | `138` / `bs4`, `chardet` (opt), `inputstreamhelper`, `pyqrcode`, `web_pdb` |

---

## 2. `addon.xml` `<requires>` Parity & Acyclic DAG Matrix

Enforced mechanically by `test_zero_circular_addon_dependencies` in [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py) (`C-27` / `R-02`):

| Add-on Manifest | Version | Extension Point(s) | Declared `<requires>` Imports | Intra-Otaku Dependencies |
|---|---|---|---|---|
| [`plugin.video.kanso/addon.xml`](../addon.xml) | `6.11.0` | `xbmc.python.pluginsource` (`default.py`) | `xbmc.python 3.0.1`, `script.module.beautifulsoup4`, `script.module.soupsieve` *(opt)*, `script.module.web-pdb` *(opt)*, `script.module.inputstreamhelper`, `script.module.pyqrcode`, `context.kanso 1.0.51`, `service.subtitles.kanso 1.1.2`, `service.kanso 1.3.4` | Root node (imports all 3 companions; **0** cycles) |
| [`service.kanso/addon.xml`](../../service.kanso/addon.xml) | `1.3.4` | `xbmc.service` (`service.py`), `xbmc.python.module` (`resources/lib`) | `xbmc.python 3.0.1`, `script.module.beautifulsoup4`, `script.module.soupsieve` *(opt)*, `script.module.web-pdb` *(opt)*, `script.module.inputstreamhelper` *(opt)*, `script.module.pyqrcode` | **0** intra-Otaku imports |
| [`service.subtitles.kanso/addon.xml`](../../service.subtitles.kanso/addon.xml) | `1.1.2` | `xbmc.subtitle.module` (`service.py`) | `xbmc.python 3.0.1` | **0** intra-Otaku imports |
| [`context.kanso/addon.xml`](../../context.kanso/addon.xml) | `1.0.51` | `kodi.context.item` (`default.py`) | `xbmc.python 3.0.1` | **0** intra-Otaku imports |

### 2.1 Third-Party `script.module.*` Audit: Real Kodi `CPythonInvoker` vs. Host `pytest`

| Imported Package | Files Importing It | Declared in `addon.xml`? | Kodi `CPythonInvoker` vs. Host `pytest` Behavior |
|---|---|---|---|
| `bs4` (`BeautifulSoup`) | 12 files (`AniListBrowser`, `MalBrowser`, `endpoints/{anime_filler,animeschedule}`, `pages/{animekai,animetosho,aniwave,bitsearch,gogoanime,hianime,nyaa,watchnixtoons2}`) | Yes (`plugin.video` & `service.otaku`: `script.module.beautifulsoup4`) | Kodi bundles BS4 **without** `soupsieve`; `.select()`/`.select_one()` are forbidden by `test_zero_bs4_css_selectors_requiring_soupsieve` |
| `pyqrcode` | 8 files (`WatchlistFlavor/Simkl`, `debrid/{all_debrid,debrid_link,premiumize,real_debrid,torbox}`, `routes/tools`, `ui/utils`) | Yes (`plugin.video` & `service.otaku`: `script.module.pyqrcode`) | Guarded with `ImportError` fallback for text-only OAuth PIN display |
| `inputstreamhelper` | 2 files (`windows/resolver.py`, `routes/tools.py`) | Yes (`plugin.video` required; `service.otaku` optional) | Lazy-imported on DASH/HLS setup and Tools menu action |
| `web_pdb` | 2 files (`ui/control.py`, `routes/tools.py`) | Yes (optional in `plugin.video` & `service.otaku`) | Lazy-imported inside `control._load_web_pdb()` after locating `script.module.web-pdb/libs` on disk |
| `chardet` | 2 files ([`subtitles/encoding.py:11,15`](../resources/lib/subtitles/encoding.py)) | **Not declared** in any `addon.xml` | Intentionally optional: guarded by `try: import chardet except ImportError: HAS_CHARDET = False` (`L10-18`). On host `pytest` `chardet` may be installed in system Python; on real Kodi it is used only if another add-on installed `script.module.chardet`, otherwise `detect_encoding()` falls through cleanly to UTF-8 / BOM / CP1252 / Shift-JIS / Latin-1 heuristics. |

---

## 3. Cross-Addon `sys.path` Reach-Back Inventory (All 8 Mutation Sites)

| File:Line | Mutation | Target Directory | Symbols Imported Across Boundary | Purpose |
|---|---|---|---|---|
| [`service.kanso/service.py:28`](../../service.kanso/service.py) | `sys.path.insert(0, _SERVICE_LIB_DIR)` | `service.kanso/resources/lib` | `kanso_service.{migration,daemon,sync}` | Ensures own `kanso_service` package resolves before Kodi `xbmc.python.module` path injection |
| [`service.kanso/service.py:101`](../../service.kanso/service.py) | `sys.path.insert(0, path)` | `plugin.video.kanso/` | `resources.lib.ui.{control,database,database_sync,domains}` | Executed **only** after `_wait_for_compatible_plugin(require_registered=True)` confirms `plugin.video.kanso` is registered and `>= v6.7.0` |
| [`service.subtitles.kanso/service.py:55`](../../service.subtitles.kanso/service.py) | `sys.path.insert(0, path)` | `plugin.video.kanso/` | `resources.lib.ui.control`, `resources.lib.subtitles`, `resources.lib.subtitles.models` | Acyclic runtime reach-back so Kodi VideoOSD bridges into Otaku's 8-provider subtitle engine without circular `<requires>` |
| [`service.subtitles.kanso/service.py:83`](../../service.subtitles.kanso/service.py) | `sys.path.insert(0, lib_dir)` | `service.kanso/resources/lib` | `kanso_service.migration` | Lazy pre-prune raw-XML fallback migration (`_ensure_subtitle_settings_migrated()`) if subtitle service invokes before `service.kanso` startup |
| [`plugin.video.kanso/resources/lib/ui/control.py:498`](../resources/lib/ui/control.py) | `sys.path.insert(0, lib_dir)` | `service.kanso/resources/lib` | `kanso_service.{metrics,safe_json}` (and subsequently `connectivity`, `circuit_breaker`, `sqlite_pool`) | Fallback path registration in offline tests / pre-registration environments when Kodi hasn't injected `xbmc.python.module` |
| [`plugin.video.kanso/resources/lib/ui/control.py:1701`](../resources/lib/ui/control.py) | `sys.path.append(p)` | `script.module.web-pdb/libs` | `web_pdb` | Lazy Web-PDB debugger loader when user enables remote debugging |
| [`plugin.video.kanso/service.py:42`](../service.py) | `sys.path.insert(0, lib_dir)` | `service.kanso/resources/lib` | `kanso_service.{daemon,sync}` | Backwards-compatibility shim re-exporting `service.*` helpers from `kanso_service` |
| [`plugin.video.kanso/resources/lib/windows/resolver.py:13`](../resources/lib/windows/resolver.py) | `control.sys.path.append(control.dataPath)` | `special://profile/addon_data/plugin.video.kanso/` | Runtime addon-data scripts (legacy resolver hook support) | Appends user addon-data path once at resolver module import |

*(Note: [`context.kanso/default.py`](../../context.kanso/default.py) has **0** `sys.path` mutations and communicates strictly via `xbmc.executebuiltin('RunPlugin(...)')` and `Window(home)` properties.)*

---

## 4. Direct Outbound HTTP Call-Site Inventory

### 4.1 Modules Routed Through [`ui/client.py`](../resources/lib/ui/client.py) (Centralized Transport — 65 Modules)

All standard API, scraper, watchlist, debrid, subtitle, and sync HTTP traffic flows through `ui/client.py` (`request`, `get`, `post`, `put`, `delete`, `head`, `patch`, `session_request`, `get_redirect`), which enforces `float(timeout)`, modern `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` + `TLSVersion` bounds, `ConnectivityGate` (15s DNS drop gate, bypassed cleanly via `bypass_connectivity_gate()` for parallel subtitle queries), FlareSolverr (`returnOnlyCookies: False`), hard Cloudflare WAF fast-fail (`<500ms`), and `AdaptiveCircuitBreaker` integration:

- `resources/lib/` (4): `AniListBrowser.py`, `AnimeSchedule.py`, `MalBrowser.py`, `OtakuBrowser.py`
- `resources/lib/WatchlistFlavor/` (5): `AniList.py`, `Kitsu.py`, `MyAnimeList.py`, `Simkl.py`, `WatchlistFlavorBase.py`
- `resources/lib/debrid/` (7): `all_debrid.py`, `debrid_cache.py`, `debrid_link.py`, `easynews.py`, `premiumize.py`, `real_debrid.py`, `torbox.py`
- `resources/lib/endpoints/` (15): `anidb.py`, `anilist.py`, `anime_filler.py`, `anime_skip.py`, `animeschedule.py`, `aniskip.py`, `fanart.py`, `introdb.py`, `mal.py`, `malsync.py`, `mdblist.py`, `simkl.py`, `teamup.py`, `tmdb.py`, `tvdb.py`
- `resources/lib/indexers/` (6): `anidb.py`, `anizip.py`, `jikanmoe.py`, `kitsu.py`, `kanso.py`, `simkl.py`
- `resources/lib/pages/` (9): `animekai.py`, `animepahe.py`, `animetosho.py`, `bitsearch.py`, `nekobt.py`, `nyaa.py`, `piratebay.py`, `torrentio.py`, `watchnixtoons2.py` *(plus `anikoto.py` and `hianime.py` via `BrowserBase` / `megaplay_extractor` / `megacloud_extractor`)*
- `resources/lib/routes/` (2): `playback.py`, `tools.py`
- `resources/lib/subtitles/services/` (8): `addic7ed.py`, `animetosho.py`, `bsplayer.py`, `jimaku.py`, `opensubtitles.py`, `podnadpisi.py`, `subdl.py`, `subsource.py`
- `resources/lib/ui/` (7): `BrowserBase.py`, `database.py`, `domains.py`, `embed_extractor.py`, `megacloud_extractor.py`, `megaplay_extractor.py`, `settings_manager.py`
- `resources/lib/windows/` (1): `resolver.py`
- `service.kanso/resources/lib/kanso_service/` (1): `sync.py`

### 4.2 Direct Outbound `urllib.request.urlopen` Call Sites Outside `ui/client.py` (All 4 Files / 7 Calls)

Every `urlopen()` call across the entire codebase passes an explicit numeric timeout (enforced by `test_zero_untimed_urlopen_calls` in [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py)):

| File:Line | Call | Timeout | TLS Context | `ConnectivityGate` / `AdaptiveCircuitBreaker` | Rationale |
|---|---|---|---|---|---|
| [`ui/chapter_extractor.py:112`](../resources/lib/ui/chapter_extractor.py) | `urllib.request.urlopen(req, timeout=self.timeout, context=ctx)` | `float` (`self.timeout`, default `6.0s`) | Reuses `client._get_ssl_context()` (fallback `PROTOCOL_TLS_CLIENT` unverified) | Bypassed (direct streaming media CDN) | `Range: bytes=0-0` probe for MKV/MP4 chapter header extraction |
| [`ui/chapter_extractor.py:175`](../resources/lib/ui/chapter_extractor.py) | `urllib.request.urlopen(req, timeout=self.timeout, context=ctx)` | `float` (`self.timeout`) | Reuses `client._get_ssl_context()` | Bypassed | Bounded byte-range chunk reads (`Range: bytes=start-end`) |
| [`ui/ffprobe_chapters.py:281`](../resources/lib/ui/ffprobe_chapters.py) | `urllib.request.urlopen(req, timeout=float(timeout), context=client._get_ssl_context())` | `float` (`float(timeout)`) | Reuses `client._get_ssl_context()` | Bypassed | Partial media probe fallback when native `Player.GetChapters` unavailable |
| [`windows/download_manager.py:260`](../resources/lib/windows/download_manager.py) | `urllib.request.urlopen(request, timeout=15.0, context=ssl_ctx)` | `15.0` (`float`) | `client._get_ssl_context(verify=general.verify_ssl)` | Bypassed | `HEAD` content-length probe before streaming local download |
| [`windows/download_manager.py:266`](../resources/lib/windows/download_manager.py) | `urllib.request.urlopen(get_request, timeout=30.0, context=ssl_ctx)` | `30.0` (`float`) | `client._get_ssl_context(verify=general.verify_ssl)` | Bypassed | Streaming 8 MB chunk download directly to disk (must not buffer in memory) |
| [`context.kanso/scripts/harvest_anime_studios.py:203,217`](../../context.kanso/scripts/harvest_anime_studios.py) | `urllib.request.urlopen(req, timeout=15)` / `timeout=20` | `15` / `20` (`int`) | Python default SSL context | N/A (offline developer CLI asset harvester, never imported by Kodi) | Offline build-time studio logo harvesting script |
