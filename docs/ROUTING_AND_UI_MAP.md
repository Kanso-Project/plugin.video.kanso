# plugin.video.kanso Plugin Routing & WindowXML UI Reference Map

This reference catalogs every `@Route` and `@multi_route` endpoint across `plugin.video.kanso`, every action dispatched by `context.kanso`, the query entrypoint of `service.subtitles.kanso`, and the control ID / property matrix for all **43** `1080i` `WindowXML` templates.

---

## 1. `plugin.video.kanso` Route Registry

Routing is dispatched via [`ui/router.py`](../resources/lib/ui/router.py) (`@Route` and `@multi_route`). Under `default.py` lazy single-module dispatch (`set_lazy_dispatch(True)`), [`Main.py`](../resources/lib/Main.py) and [`ui/utils.py`](../resources/lib/ui/utils.py) defer `MetaBrowser`, `database`, and `WatchlistFlavor` imports (and `WatchlistFlavor` lazy-loads only the requested tracker flavor) so static category/submenu routes (`''`, `tv_shows`, `trending`, `genres`) load only `Main` + `utils` and resolve `sys.argv[0]` dynamically via `_current_plugin_url()` for invoker-reuse safety (`C-58`). Helper `_browser_list_route_paths('<prefix>')` in [`Main.py`](../resources/lib/Main.py) automatically registers **8** route paths per catalog endpoint: `<prefix>` plus 7 media-format suffixed variants (`<prefix>_tv_show`, `<prefix>_movie`, `<prefix>_tv_short`, `<prefix>_special`, `<prefix>_ova`, `<prefix>_ona`, `<prefix>_music`). Similarly, `_wildcard_browser_paths('<prefix>')` registers all 8 wildcard variants (`<prefix>/*`, `<prefix>_tv_show/*`, ...).

### 1.1 Catalog, Browse, Category Menu & Metadata Routes ([`Main.py`](../resources/lib/Main.py))

| Handler Function | Route Pattern(s) | Directory / Modal Mode | Description |
|---|---|---|---|
| `LIST_MENU` | `''` (root) | `draw_items` (`isFolder=True`) | Main menu hub (ordered by `MenuOrderDialog` preferences; honors `kanso.menu.needs_refresh`). |
| `MOVIES_MENU`, `TV_SHOWS_MENU`, `TV_SHORTS_MENU`, `SPECIALS_MENU`, `OVAS_MENU`, `ONAS_MENU`, `MUSIC_MENU` | `movies`, `tv_shows`, `tv_shorts`, `specials`, `ovas`, `onas`, `music` | `draw_items` (`isFolder=True`) | 7 media-type filtered category main menus (`_CATEGORY_MAIN_MENU_ROUTES`), each with independent `.config` / `.order` customization. |
| Filtered Submenu Routes (40 handlers via `_FILTERED_SUBMENU_ROUTES`) | `trending` / `popular` / `voted` / `favourites` / `genres` × (base + `_movie`, `_tv_show`, `_tv_short`, `_special`, `_ova`, `_ona`, `_music`) | `draw_items` (`isFolder=True`) | 40 dynamically registered submenus (`TRENDING_MENU`..`GENRE_MUSIC_MENU`) filtering time-horizon and genre folders per media format. |
| `ANIMES_PAGE` | `animes/*` (`animes/<mal_id>/<eps_watched>`) | `draw_items` (`viewType='episodes'`) | Resolves and renders the episode directory for `<mal_id>` via [`MetaBrowser.get_anime_init()`](../resources/lib/MetaBrowser.py) with `[CANON]`/`[MIXED]`/`[FILLER]`/`[RECAP]` badges. |
| `AIRING_CALENDAR` | `airing_calendar` | Modal `WindowXML` (`anichart.xml`) | Launches the 7-day tabbed `Anichart` airing calendar (`isFolder=False`). |
| `FIND_RECOMMENDATIONS` | `find_recommendations/*` | `draw_items` (`tvshows`) | Fetches similar/recommended anime for `<mal_id>` from active browser flavor (`AniList`/`MAL`/`Otaku`). |
| `FIND_RELATIONS` | `find_relations/*` | `draw_items` (`tvshows`) | Lists sequels, prequels, side-stories, and spin-offs for `<mal_id>`. |
| `WATCH_ORDER` | `watch_order/*` | `draw_items` (`tvshows`) | Traverses release/chronological watch order chain for `<mal_id>`. |
| `ANIME_REVIEWS` / `VIEW_REVIEW` | `anime_reviews/*`, `view_review/*` | Directory -> Modal `TextViewerXML` | Lists user reviews for `<mal_id>` and opens selected full-text review. |
| `ANIME_STATISTICS` | `anime_statistics/*` | Modal `StatsWindow` (`anime_statistics.xml`) | Renders score distribution bar charts and watch status breakdowns for `<mal_id>`. |
| `AIRING_LAST_SEASON` / `AIRING_THIS_SEASON` / `AIRING_NEXT_SEASON` | `_browser_list_route_paths('airing_*_season')` | `draw_items` (`tvshows`) | Seasonal anime directories with pinned `[Filter...]` (`SpecialSort="top"`) and `Next Page` (`SpecialSort="bottom"`). |
| `TRENDING_*` (`LAST_YEAR`, `THIS_YEAR`, `LAST_SEASON`, `THIS_SEASON`, `ALL_TIME_TRENDING`) | `_browser_list_route_paths('trending_*')` | `draw_items` (`tvshows`) | Trending anime lists across all time horizons and 8 format variants. |
| `POPULAR_*` / `VOTED_*` / `FAVOURITES_*` / `TOP_100` | `_browser_list_route_paths('popular_*' \| 'voted_*' \| 'favourites_*' \| 'top_100')` | `draw_items` (`tvshows`) | Popularity, user score, favorites, and Top 100 directories across all 8 format variants. |
| `GENRES` & `GENRE_*` (19 direct genre routes) | `genres/*`, `genres_<fmt>/*` (`_GENRES_WILDCARD_PREFIXES`), `_browser_list_route_paths('genre_action'..'genre_thriller')` | `draw_items` (`tvshows`) | Multi-genre tag picker plus 19 direct single-genre catalog routes across all 8 format variants. |
| `UPDATE_GENRE_SETTINGS` | `update_genre_settings` | Action | Synchronizes genre filter toggle settings for catalog menus. |
| `MULTIPAGE_FILTER` / `MULTIPAGE_CLEAR_FILTER` | `multipage_filter*`, `multipage_clear_filter*` | Action (`Container.Refresh`) | Opens `FilterSelect` modal (`filter_select.xml`) or clears active A-Z / Year / Format / Status / Audio filter on any paginated catalog view. |

---

### 1.2 Playback, Deep-Link, Scene Jump & Watched-State Routes ([`routes/playback.py`](../resources/lib/routes/playback.py))

| Handler Function | Route Pattern(s) | Mode | Description |
|---|---|---|---|
| `PLAY` | `play/*` (`play/<mal_id>/<episode>`) | Playable (`setResolvedUrl`) | Primary episode playback coordinator. Checks `_try_preresolved_handoff()` first; otherwise invokes `MetaBrowser.get_sources()` (`rescrape=True` vs `source_select=True`), `SourceSelect` or `Resolver.resolve_silent()` pruning, and `WatchlistPlayer.handle_player()`. |
| `PLAY_MOVIE` | `play_movie/*` (`play_movie/<mal_id>/`) | Playable (`setResolvedUrl`) | Movie/OVA playback coordinator (mirrors `PLAY` pipeline with movie scrapers). |
| `TMDB_HELPER` | `tmdb_helper` | Playable / Directory redirect | External player bridge for `plugin.video.themoviedb.helper`. Resolves `mal_id`/`tmdb_id`/`tvdb_id`/`imdb_id`/`title`+`year` and delegates to `PLAY` or `PLAY_MOVIE`. |
| `DEEPLINK` | `deeplink/*` (`deeplink/next_up`, `deeplink/play/<mal_id>/<episode>[?movie=true&source_select=true]`) | Directory / Playable | Android TV launcher deep-link router protected by `_is_stale_deeplink_replay()` (10s `VIEW` intent replay & already-playing guard via `kanso.last_deeplink_sig` / `kanso.last_deeplink_ts`). |
| `PLAYBACK_OPTIONS` | `playback_options/*` (`playback_options/<mal_id>/<episode>`) | Modal 3-Button Dialog | Opens 3-button `control.yesnocustom_dialog()` (`Cancel`, `Source Select`, `Rescrape`) dispatching `play/<mal_id>/<episode>?source_select=true` or `?rescrape=true`. |
| `MARKED_AS_WATCHED` / `MARKED_AS_UNWATCHED` / `MARK_PREVIOUS_WATCHED` | `_wildcard_browser_paths('marked_as_watched' \| 'marked_as_unwatched' \| 'mark_previous_watched')` | Background Action (`RunPlugin`) | Updates watched status locally and across all enabled watchlist flavors (`MAL`, `AniList`, `Kitsu`, `Simkl`) and queues offline failures in `scrobble_retry_queue`. |
| `STEP_SCENE_MARKER` / `SCENE_MARKERS` | `step_scene_marker/*`, `scene_markers` | Active Player Action | Steps forward/backward (`step_scene_marker/next` or `prev`) or opens a chapter/OP/ED picker modal during active playback using `kanso.scene_markers`. |

---

### 1.3 Watchlist, Next Up & Telemetry Routes ([`WatchlistIntegration.py`](../resources/lib/WatchlistIntegration.py))

| Handler Function | Route Pattern(s) | Mode | Description |
|---|---|---|---|
| `WL_LOGIN` / `WL_LOGOUT` | `watchlist_login/*`, `watchlist_logout/*` | Action (`isFolder=False`) | Authenticates (`mal`, `anilist`, `kitsu`, `simkl`) via `WatchlistFlavorAuth` (`wlf_auth_*.xml`) or OAuth device PIN flow, or clears credentials. |
| `WATCHLIST` | `watchlist/*` | `draw_items` (`isFolder=True`) | Renders status buckets (`Next Up`, `Currently Watching`, `Completed`, `On Hold`, `Dropped`, `Plan to Watch`) for a tracker flavor. |
| `NEXT_UP` / `NEXT_UP_PAGES` | `next_up`, `next_up_pages/*` | `draw_items` (`episodes`) | Paginated "Next Up" episode feed across active watchlists (supports home-screen widget embedding). |
| `WATCHLIST_STATUS_TYPE` / `WATCHLIST_STATUS_TYPE_PAGES` | `watchlist_status_type/*`, `watchlist_status_type_pages/*` | `draw_items` (`tvshows`) | Renders shows in a specific status bucket with per-item exception isolation for unrated/unwatched Page 2+ entries. |
| `WATCHLIST_TO_EP` | `watchlist_to_ep/*` | `draw_items` (`episodes`) | Resolves a watchlist show entry directly to its episode directory positioned at `eps_watched`. |
| `CONTEXT_MENU` | `watchlist_manager/*` | Modal Select Dialog | Opens the multi-tracker status, episode progress, and score editor for `<mal_id>`. |
| `PRECACHE_WATCHLIST_NOW` | `precache_watchlist_now` | Background Action | Forces an immediate background sync and metadata pre-cache of active watchlists. |
| `WATCHLIST_TELEMETRY` / `WATCHLIST_DRIFT_AUDITOR` | `watchlist_telemetry`, `watchlist_drift_auditor` | Modal `TextViewerXML` | Displays multi-tracker sync health metrics, scrobble retry queue state, and cross-tracker episode drift audit reports. |

---

### 1.4 Cloud, History, Search, Subtitles & Tools Routes

| Module | Handler Functions & Route Patterns | Description |
|---|---|---|
| [`routes/cloud.py`](../resources/lib/routes/cloud.py) | `MY_CLOUD` (`my_cloud`, `my_cloud/`), `MY_CLOUD_BROWSER` (`my_cloud/*`), `PLAY_CLOUD_FILE` (`play_cloud_file/*`), `CLOUD_CREATE_FOLDER` (`cloud_create_folder/*`), `CLOUD_RENAME_ITEM` (`cloud_rename_item/*`), `CLOUD_MOVE_ITEM` (`cloud_move_item/*`), `DELETE_CLOUD_ITEM` (`delete_cloud_item/*`), `CLOUD_PURGE_STALLED` (`cloud_purge_stalled/*`) | Full debrid cloud file manager (`Real-Debrid`, `AllDebrid`, `Premiumize`, `Debrid-Link`, `TorBox`) with direct video playback and stalled magnet cleanup. |
| [`routes/history.py`](../resources/lib/routes/history.py) | `WATCH_HISTORY` (`watch_history`, `watch_history/`), `CLEAR_WATCH_HISTORY` (`clear_watch_history`), `CLEAR_LAST_WATCHED` (`clear_last_watched`), `REMOVE_WATCH_HISTORY` (`remove_watch_history/*`) | Local watch history list (`watch_history.json`) and item removal actions. |
| [`routes/search.py`](../resources/lib/routes/search.py) | `SEARCH_MENU` (`search`), `SEARCH_HISTORY` (`search_history_<scope>` for all 8 scopes), `SEARCH` (`search_<scope>/*` for all 8 scopes), `EDIT_SEARCH_ITEM` (`edit_search_item/*`), `REMOVE_SEARCH_ITEM` (`remove_search_item/*`), `CLEAR_SEARCH_HISTORY` (`clear_search_history` + 8 `clear_search_history_<scope>`), `BROWSE_YEAR_MENU` (`browse_year_season`), `BROWSE_YEAR_SEASON` (`browse_year/*`), `BROWSE_YEAR_FILTER` (`browse_year_filter/*`) | 8-scope search (`anime`, `tv_show`, `movie`, `tv_short`, `special`, `ova`, `ona`, `music`) backed by `search.db` plus Year × Season archive browser. |
| [`routes/subtitles.py`](../resources/lib/routes/subtitles.py) | `handle_subtitles_search` (`search_subtitles`, `search_subtitles/*`, `subtitles/search`, `subtitles/search/*`), `handle_set_kodi_subtitle_service` (`set_kodi_subtitle_service`), `handle_open_subtitle_settings` (`open_subtitle_settings`), `handle_open_subtitle_service_settings` (`open_subtitle_service_settings`) | Bridges manual subtitle search into `service.subtitles.kanso`, configures Kodi's default TV/Movie subtitle provider via JSON-RPC, and opens plugin or companion subtitle-service settings dialogs. |
| [`routes/tools.py`](../resources/lib/routes/tools.py) *(facade over `tools_auth.py`, `tools_db.py`, `tools_settings.py`, `tools_diagnostics.py`)* | **Auth & Sync (`tools_auth.py`, 5)**: `AUTH` (`auth/*`), `REFRESH` (`refresh/*`), `COMPLETED_SYNC` (`completed_sync`), `TRAKT_SETTINGS` (`trakt_settings`), `TRAKT_SCRIPT` (`trakt_script`).<br>**Caches & DB (`tools_db.py`, 15)**: `DELETE_ANIME_DATABASE` (`delete_anime_database/*`), `CLEAR_CACHE` (`clear_cache`), `CLEAR_SCRAPERS_CACHE` (`clear_scrapers_cache`), `CLEAR_DEBRID_CACHE` (`clear_debrid_cache`), `CLEAR_METADATA_CACHE` (`clear_metadata_cache`), `REFRESH_HIANIME_DOMAINS` (`refresh_hianime_domains`), `CLEAR_SELECTED_FANART` (`clear_selected_fanart`), `REBUILD_DATABASE` (`rebuild_database`), `DATABASE_STATS` (`database_stats`), `SCRAPER_STATS` (`scraper_stats`), `CLEAR_SCRAPER_METRICS` (`clear_scraper_metrics`), `VACUUM_DATABASES` (`vacuum_databases`), `CHECK_DB_INTEGRITY` (`check_db_integrity`), `SYNC_MAPPINGS` (`sync_mappings`), `INSPECT_MAPPINGS` (`inspect_mappings/*`).<br>**Settings, Menus & Profiles (`tools_settings.py`, 25 handlers / 27 routes)**: `TOOLS_MENU` (`tools` — cleaned 12-item daily-use menu), `SOURCE_FILTER` (`source_filter`), `SCENE_JUMP_GUIDE` (`scene_jump_guide`), `FANART_SELECT` (`fanart_select/*`), `FANART` (`fanart/*`), `SETTINGS` (`settings`), `OPEN_SERVICE_SETTINGS` (`open_service_settings`), `CHANGE_LOG` (`change_log`), `SOLVER_INST` (`solver_inst`), `WIPE_ADDON_DATA` (`wipe_addon_data`), `RESET_SETTINGS_TO_DEFAULTS` (`reset_settings_to_defaults`), `RESET_CATEGORY_SETTINGS` (`reset_category_settings`), `SORT_SELECT` (`sort_select`), `DOWNLOAD_MANAGER` (`download_manager`), `IMPORT_SETTINGS` (`import_settings`, `restore_settings`), `EXPORT_SETTINGS` (`export_settings`, `backup_settings`), `INPUTSTREAMADAPTIVE` (`inputstreamadaptive`), `INPUTSTREAMHELPER` (`inputstreamhelper`), `SETUP_WIZARD` (`setup_wizard`), `TOGGLE_LANGUAGE_INVOKER` (`toggleLanguageInvoker`), `CLEAN_SETTINGS` (`clean_settings`), `MENU_ORDER` (`menu_order`), `SERIES_PROFILE` (`series_profile/*`), `SET_SETTINGS` (`set_settings`), `SELECT_RELEASE_GROUPS` (`select_release_groups/*`).<br>**Diagnostics, Network & Dev (`tools_diagnostics.py`, 8 handlers / 9 routes)**: `DIAGNOSTICS_HUB` (`diagnostics_hub`, `diagnostics_hub/*`), `SYSTEM_HEALTH_DIAGNOSTICS` (`system_health_diagnostics` — opens Hub on `overview` by default; `?legacy=true` fallback), `TOGGLE_IPV6` (`toggle_ipv6`), `TOGGLE_HTTP2` (`toggle_http2`), `UPDATE_NETWORK_STATUS` (`update_network_status`), `PROBE_SETTINGS` (`probe_settings`), `WEBPDB_TRACE` (`webpdb_trace`), `UI_REVIEW_WINDOW` (`ui_review_window/*` incl. `diagnostics_hub`). | Complete 56-route maintenance, authentication, Diagnostics Hub, per-series profile, 6-database integrity, network stack, settings backup/reset, and UI-review suite behind explicit `__all__` facade hygiene. |

---

## 2. Companion Add-on Routing (`context.kanso` & `service.subtitles.kanso`)

### 2.1 `context.kanso` 18-Action Dispatch Table ([`context.kanso/default.py`](../../context.kanso/default.py))
Every `<item>` in [`context.kanso/addon.xml`](../../context.kanso/addon.xml) invokes `library="default.py" args="<action>"` directly. On external skin widgets (`videodb://`, `library://`, TMDB Helper), `_resolve_widget_mal_id()` resolves `mal_id` from `ListItem.UniqueID(mal_id|mal)`, `ListItem.Property(mal_id|kanso.mal_id)`, or URL query parameters before dispatching. Helper `_open_plugin_directory(url)` uses `ActivateWindow(Videos,<url>,return)` when launched outside `MyVideoNav` (Home screen widgets) and `Container.Update(<url>)` inside `Videos`, while modal `viewstatistics` uses `RunPlugin(...)`:

| Context Arg (`sys.argv[1]`) | Visibility Condition (`addon.xml`) | Builtin Execution Target |
|---|---|---|
| `findrecommendations` | `Window(home).Property(context.kanso.findrecommendations)=true` + Otaku/`mal_id` + `tvshow\|movie` | `_open_plugin_directory` (`ActivateWindow(Videos,...,return)` on Home widgets; `Container.Update(...)` in `Videos`) |
| `findrelations` | `Window(home).Property(context.kanso.findrelations)=true` + Otaku/`mal_id` + `tvshow\|movie` | `_open_plugin_directory` (`find_relations<subpath>`) |
| `getwatchorder` | `Window(home).Property(context.kanso.getwatchorder)=true` + Otaku/`mal_id` + `tvshow\|movie` | `_open_plugin_directory` (`watch_order<subpath>`) |
| `viewreviews` | `Window(home).Property(context.kanso.viewreviews)=true` + Otaku/`mal_id` + `tvshow\|movie` | `_open_plugin_directory` (`anime_reviews<subpath>`) |
| `viewstatistics` | `Window(home).Property(context.kanso.viewstatistics)=true` + Otaku/`mal_id` + `tvshow\|movie` | `RunPlugin(plugin://plugin.video.kanso/anime_statistics<subpath>)` |
| `markedaswatched` | `Window(home).Property(context.kanso.markedaswatched)=true` + Otaku/`mal_id` + `episode\|movie` + `!Player.HasMedia` | `RunPlugin(plugin://plugin.video.kanso/marked_as_watched<target>)` |
| `markedasunwatched` | `Window(home).Property(context.kanso.markedasunwatched)=true` + Otaku/`mal_id` + `episode\|movie` + `!Player.HasMedia` | `RunPlugin(plugin://plugin.video.kanso/marked_as_unwatched<target>)` |
| `markpreviouswatched` | `Window(home).Property(context.kanso.markpreviouswatched)=true` + Otaku/`mal_id` + `episode` + `!Player.HasMedia` | `RunPlugin(plugin://plugin.video.kanso/mark_previous_watched<target>)` |
| `rescrape` | `Window(home).Property(context.kanso.rescrape)=true` + Otaku/`mal_id` + `episode\|movie` + `!Player.HasMedia` | `PlayMedia(plugin://plugin.video.kanso/play<target>?rescrape=true&...)` |
| `sourceselect` | `Window(home).Property(context.kanso.sourceselect)=true` + Otaku/`mal_id` + `episode\|movie` + `!Player.HasMedia` | `PlayMedia(plugin://plugin.video.kanso/play<target>?source_select=true&...)` |
| `logout` | `Window(home).Property(context.kanso.logout)=true` + Otaku path + `/watchlist/` | `RunPlugin(plugin://plugin.video.kanso/watchlist_logout/<flavor>)` |
| `deletefromdatabase` | `Window(home).Property(context.kanso.deletefromdatabase)=true` + Otaku/`mal_id` + `tvshow\|movie` | `RunPlugin(plugin://plugin.video.kanso/delete_anime_database<subpath>)` |
| `watchlist` | `Window(home).Property(context.kanso.watchlist)=true` + Otaku/`mal_id` + `tvshow\|movie` | `RunPlugin(plugin://plugin.video.kanso/watchlist_manager<subpath>)` |
| `fanartselect` | `Window(home).Property(context.kanso.fanartselect)=true` + Otaku/`mal_id` + `tvshow\|movie` | `Container.Update(plugin://plugin.video.kanso/fanart_select<subpath>)` |
| `clearcache` | `Window(home).Property(context.kanso.clearcache)=true` + Otaku path | `RunPlugin(plugin://plugin.video.kanso/clear_cache)` |
| `seriesprofile` | `Window(home).Property(context.kanso.seriesprofile)=true` + Otaku/`mal_id` + `tvshow\|movie\|episode` | `RunPlugin(plugin://plugin.video.kanso/series_profile<subpath>)` |
| `manualsubtitles` | *(No `Window(home)` toggle)* Otaku path or `mal_id` + `[Player.HasVideo \| DBTYPE==episode \| DBTYPE==movie]` | `RunPlugin(plugin://plugin.video.kanso/search_subtitles)` |
| `inspectmappings` | `Window(home).Property(context.kanso.inspectmappings)=true` + Otaku/`mal_id` + `tvshow\|movie\|episode` | `RunPlugin(plugin://plugin.video.kanso/inspect_mappings/<mal_id>)` |

### 2.2 `service.subtitles.kanso` Entrypoint ([`service.subtitles.kanso/service.py`](../../service.subtitles.kanso/service.py))
Implements Kodi's native `xbmc.subtitle.module` extension point (`Window 10153` / `DialogSubtitles.xml`). On every invocation, `handle_request(handle, param_string)` ensures `plugin.video.kanso` is on `sys.path` and runs an idempotent **lazy pre-prune settings migration** (`_ensure_subtitle_settings_migrated()` -> `kanso_service.migration.migrate_subtitle_settings()`) in case `service.kanso` has not executed yet.

| Query Action (`?action=...`) | Behavior & Kodi Contract |
|---|---|
| `action=search` | Reads active playback context (`subtitles.get_meta_from_player()` using `kanso.active_sub_meta`), queries all enabled providers in parallel via `subtitles.search_subtitles()`, and emits ranked `ListItem`s with `thumb` (flag code), `icon` (0–5 rating), `sync` (`'true'` for hash/release/auto-identified), `hearing_imp`, `kanso.auto_identified`, `kanso.match_reason`, and `kanso.service`. |
| `action=manualsearch` | Parses user `searchstring` (`subtitles.get_meta_for_manual_search()`), runs parallel multi-provider search, and emits ranked `ListItem`s encoded with `plugin://service.subtitles.kanso/?action=download&payload=<json>`. |
| `action=download` | Decodes `payload` JSON, downloads, extracts archives (with episode verification), transcodes to UTF-8, validates against Kodi 22's cue contract, applies PAL rescaling and `effective_bake_ms` timing shift into `service.subtitles.kanso`'s `temp/` directory, emits the local file path to Kodi, updates `kanso.subtitle.auto_loaded` / `kanso.subtitle.auto_label`, and launches `_nudge_hls_subtitle_render(delay_s=0.35)` (non-blocking thread doing `showSubtitles(True)` + a `-0.25s` micro-seek when `cur_t > 5.0` so `inputstream.adaptive` HLS flushes and renders the subtitle immediately). |

---

## 3. WindowXML Dialog & 1080i Skin Template Matrix (42 Templates)

**Inheritance Architecture**:
- **11 dialogs** inherit from [`windows/base_window.py:BaseWindow`](../resources/lib/windows/base_window.py) (`DownloadManager`, `FilterSelect`, `GetSources`, `PlayingNext`, `Resolver`, `SeriesProfileDialog`, `SkipIntro`, `SortSelect`, `SourceSelect`, `StillWatchingXML`, `WatchlistFlavorAuth`).
- **`Anichart`** inherits from its dedicated base [`windows/anichart_window.py:BaseWindow`](../resources/lib/windows/anichart_window.py).
- **6 dialogs** inherit directly from `xbmcgui.WindowXMLDialog` (`ClearCacheDialog`, `MenuOrderDialog`, `Progress_dialog`, `SettingsBackupDialog`, `StatsWindow`, `TextViewerXML`).

> [!CAUTION]
> **Three Mandatory WindowXML Invariants**:
> 1. **In-Place `ListItem` Mutation**: Never call `self.list_control.reset()` to refresh rows; mutate existing items via `self.list_control.getListItem(idx).setProperty(...)` and trim tail rows with `removeItem(size - 1)` to prevent Kodi C++ focus eviction.
> 2. **Single Event Dispatch**: When `onClick(self, controlID)` is implemented, never handle Action ID `7` (`ACTION_SELECT_ITEM`) or `100` (`ACTION_MOUSE_LEFT_CLICK`) inside `onAction()`; Kodi dispatches `onClick()` automatically.
> 3. **Clean Dialog Teardown**: Never set `self._win_closed = True` before calling `self.close()` (`BaseWindow.close()` short-circuits if `_win_closed` is already `True`), and always `del dlg` inside `try...finally` after `doModal()`.

| Python Controller (`resources/lib/windows/`) | 1080i XML Template(s) (`resources/skins/Default/1080i/`) | Interactive / Key Control IDs | Key Window / ListItem Properties |
|---|---|---|---|
| [`anichart.py:Anichart`](../resources/lib/windows/anichart.py) (base: [`anichart_window.py`](../resources/lib/windows/anichart_window.py)) | `anichart.xml` | `1001` (Poster/Backdrop Image), `1000` (Anime Grid Panel), `60` (Scrollbar), `2050`/`2051`/`2052` (NF-15 Kodi 22+ Inline Trailer Preview Group/VideoWindow/Label) | `item.info.title`, `item.info.plot`, `item.info.aired`, `item.art.poster`, `anichart.trailer_active` |
| [`stats_window.py:StatsWindow`](../resources/lib/windows/stats_window.py) *(direct `WindowXMLDialog`)* | `anime_statistics.xml` | `3001` (Close), `4001`–`4010` (Score Progress Bars 1–10), `4101`–`4110` (Score Row Groups 1–10) | `kanso.stats.total`, status distribution properties |
| [`clear_cache.py:ClearCacheDialog`](../resources/lib/windows/clear_cache.py) *(direct `WindowXMLDialog`)* | `clear_cache.xml` | `1000` (Cache Tier List), `3001` (Cancel) | `cache.option_title`, `cache.option_description` |
| [`download_manager.py:DownloadManager`](../resources/lib/windows/download_manager.py) | `download_manager.xml` | `1000` (Queue List), `17` (Scrollbar), `2000` (Action Grouplist), `3100` (Clear Completed), `3101` (Close) | `item.info.filename`, `item.info.status`, `item.info.progress`, `item.info.speed`, `item.info.eta`, `item.info.filesize`, `item.info.downloaded` |
| [`filter_select.py:FilterSelect`](../resources/lib/windows/filter_select.py) | `filter_select.xml` | `1000`/`1111` (A-Z), `2000`/`2222` (Year), `3000`/`3333` (Format), `4000`/`4444` (Status), `5000`/`5555` (Audio), `6000` (Grouplist), `6001`–`6003` (Close/Cancel/Reset) | `label`, `value`, `is_enabled` |
| [`get_sources_window.py:GetSources`](../resources/lib/windows/get_sources_window.py) | `get_sources.xml`, `get_sources_alt.xml` | `1001` (Poster/Backdrop Image), `2000` (Provider Status List) | `4k_sources`, `1080p_sources`, `720p_sources`, `sd_sources`, `total_sources`, `cached_torrents`, `uncached_torrents`, `cloud_sources`, `embed_sources`, `local_sources`, `remaining_providers_count`, `remaining_providers_list` |
| [`menu_order.py:MenuOrderDialog`](../resources/lib/windows/menu_order.py) *(direct `WindowXMLDialog`)* | `menu_order.xml` | `1000` (Menu Item List), `17` (Scrollbar), `2000` (Action Grouplist), `3001` (Move Up), `3002` (Move Down), `3003` (Move to Top), `3004` (Move to Bottom), `3005` (Toggle Visibility), `3009` (Toggle All On/Off), `3006` (Reset to Default Order), `3007` (Save & Apply), `3008` (Cancel) | `menu_title`, `menu_description`, `status_badge`, `is_enabled` |
| [`playing_next.py:PlayingNext`](../resources/lib/windows/playing_next.py) | `playing_next_default.xml`, `_af.xml`, `_af2.xml`, `_ah2.xml`, `_auramod.xml`, `_az.xml`, `_tb.xml` | `3001` (Play Now), `3002` (Close), `3014` (Countdown Progress) | `item.info.title`, `item.info.tvshowtitle`, `item.info.episode`, `item.art.thumb`, `skip_preview` |
| [`skip_intro.py:SkipIntro`](../resources/lib/windows/skip_intro.py) | `skip_intro_default.xml`, `_af.xml`, `_af2.xml`, `_ah2.xml`, `_auramod.xml`, `_az.xml`, `_tb.xml` + `skip_outro_*.xml` | `3001` (Skip Intro / Play Now on outro), `3002` (Close/Dismiss), `3003` (Skip Outro), `3014` (Progress on outro) | `kanso.skipintro.label`, `skip_preview` |
| [`still_watching.py:StillWatchingXML`](../resources/lib/windows/still_watching.py) | `still_watching.xml` | `3001` (Keep Watching), `3002` (Stop Playback), `3014` (Progress) | `stillwatching.title`, `stillwatching.prompt` |
| [`progress_dialog.py:Progress_dialog`](../resources/lib/windows/progress_dialog.py) *(direct `WindowXMLDialog`)* | `progress_dialog.xml` | `3002` (Heading/Status Label), `3005` (Body Label), `3003` (Progress Bar), `4001` (Cancel Button) | `qr_code`, `kanso.text`, `kanso.heading`, `progress` |
| [`resolver.py:Resolver`](../resources/lib/windows/resolver.py) | `resolver.xml`, `resolver_alt.xml` | `1001` (Poster/Backdrop Image; Cancel handled via Back/Esc `onAction`) | `source_provider`, `source_resolution`, `source_size`, `source_info`, `release_title`, `debrid_provider` |
| [`source_select.py:SourceSelect`](../resources/lib/windows/source_select.py) | `source_select.xml`, `source_select_alt.xml` | `1000` (Source List), `1001` (Poster Image), `15` (View Cached Button), `17` (Scrollbar) | `source_provider`, `source_type`, `source_resolution`, `source_size`, `source_seeders`, `source_info`, `release_title`, `debrid_provider` |
| [`series_profile.py:SeriesProfileDialog`](../resources/lib/windows/series_profile.py) | `series_profile.xml` | `1000` (11-Row Override List incl. `preferred_group`, `excluded_groups`), `17` (Scrollbar), `2000` (Action Grouplist), `3001` (Edit), `3002`/`3003` (-1/+1 Step), `3004` (Reset), `3005` (Save), `3006` (Cancel) | `series_title`, `series_subtitle`, `series_poster`, `field_key`, `value_badge`, `is_overridden`, `skip_preview` |
| [`settings_backup.py:SettingsBackupDialog`](../resources/lib/windows/settings_backup.py) *(direct `WindowXMLDialog`)* | `settings_backup.xml` | `1000` (Backup Action List), `3001` (Cancel) | `backup.header`, `backup.subtitle`, `title`, `description` |
| [`sort_select.py:SortSelect`](../resources/lib/windows/sort_select.py) | `sort_select.xml` | `1000`–`8000` (8 Sort Level Grouplists + `1111`–`8888` ToggleButtons + `X001`–`X009` Option Buttons), `9000` (Action Grouplist), `9001`–`9007` (Close/Save/Reset/4 Presets) | `max_level`, `sortmethod.<N>.label.<M>` |
| [`textviewer.py:TextViewerXML`](../resources/lib/windows/textviewer.py) *(direct `WindowXMLDialog`)* | `textviewer.xml`, `textviewer_1.xml` | `2000` (Changelog / Main Textbox), `2001` (News Textbox in `textviewer.xml`), `2060` (Main Scrollbar), `1941` (News Scrollbar in `textviewer.xml`), `2062` (Dismiss Button) | `kanso.heading`, `kanso.text`, `kanso.changelog_text`, `kanso.news_text` |
| [`wlf_auth.py:WatchlistFlavorAuth`](../resources/lib/windows/wlf_auth.py) | `wlf_auth_anilist.xml`, `wlf_auth_mal.xml` | `4000` (Auth Panel Group), `1000` (Username / Auth URL Edit), `1001` (Auth Token Edit, AniList only), `2000` (Button Grouplist), `1002` (Authorize Button), `1003` (Cancel Button) | `qr_code`, `kanso.service` |
| [`diagnostics_hub.py:DiagnosticsHubDialog`](../resources/lib/windows/diagnostics_hub.py) | `diagnostics_hub.xml` | `1000` (Left Rail 6-Category Sidebar List), `2000` (Right Pane Interactive Actions & Telemetry List), `17` (Vertical Scrollbar), `3000` (Footer Grouplist), `3001` (Refresh Live Data), `3002` (Full Text Report), `3003` (Close) | `hub.health_state`, `hub.health_badge`, `hub.header_summary`, `hub.status_bar`, `hub.category_heading`, `hub.kpi{1..3}_{label,value,sub}` |
