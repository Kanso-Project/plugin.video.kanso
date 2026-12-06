# plugin.video.kanso Kodi 20/21/22 C++/SWIG & UI Technical Standards

Authoritative AST-verified ground-truth reference for Kodi C++/SWIG window controllers, `1080i` skin XML templates, `xbmcgui.ListItem` / `xbmcplugin` directory batching, `InfoTagVideo` & artwork contracts, and direct read-only Kodi `MyVideos*.db` access across the quad-addon suite (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`).

> **Related Docs:** [ROUTING_AND_UI_MAP.md](ROUTING_AND_UI_MAP.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DATA_MODELS_AND_STATE.md](DATA_MODELS_AND_STATE.md) · [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md) · [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md) · [AGENTS.md](../AGENTS.md)

---

## 1. Window Controller Matrix (`resources/lib/windows/`)

All **21** controller modules under [`plugin.video.kanso/resources/lib/windows/`](../resources/lib/windows) (**25** classes total: **21** `WindowXMLDialog` / base dialog classes plus 4 helper classes: `download_manager.Manager`, `resolver.hook_mimetype`, `resolver.Monitor`, `resolver._HeadlessResolver`).

### 1.1 Event Dispatch, Back-Key, List Refresh, `_win_closed` & Modal Disposal Audit

- **Single Event Dispatch (`onClick` vs. `onAction`):** **0 / 21** window controllers handle Action ID `7` (`ACTION_SELECT_ITEM`) or `100` (`ACTION_MOUSE_LEFT_CLICK`) inside `onAction()` alongside `onClick()`. Every controller that implements `onClick()` delegates selection exclusively to Kodi's native `onClick(control_id)` dispatch (verified against [`tests/unit/test_windowxml_event_dispatch.py`](../tests/unit/test_windowxml_event_dispatch.py)).
- **Unified `BaseWindow` & Android TV Back Key (`216`):** **21 / 21** dialog controllers inherit [`base_window.BaseWindow`](../resources/lib/windows/base_window.py) (directly or via [`anichart_window.BaseWindow`](../resources/lib/windows/anichart_window.py)), giving universal `WeakSet` registration for `BaseWindow.cleanup_all()` and uniform Android TV Back Key (`216`) handling via `BaseWindow.is_back_action(action, extra_ids=...)`.
- **Shared Modal Disposal, 64 KB Property Fitting & In-Place Mutation:** [`base_window.py`](../resources/lib/windows/base_window.py) provides `open_modal()`, `run_modal()`, and `BaseWindow.update_list_in_place()` (zero-`.reset()` `getListItem(idx)` / `removeItem()` mutation used by `diagnostics_hub.py`, `download_manager.py`, `menu_order.py`, and `series_profile.py`). [`textviewer.py`](../resources/lib/windows/textviewer.py) applies `_fit_window_property_text()` (`<= 60,000` UTF-8 bytes on line boundaries) so `kanso.changelog_text` and `kanso.news_text` never breach `BaseWindow`'s 64 KB Window property ceiling.

| Module | Class (Line) | Base Class | Bound XML Template(s) | `onClick` / `onAction` | Back Codes in `onAction` | List Refresh Pattern | `_win_closed` / Teardown Order | Caller Modal Disposal |
|---|---|---|---|---|---|---|---|---|
| [anichart.py](../resources/lib/windows/anichart.py) | `Anichart` (`L54`) | `anichart_window.BaseWindow` | `anichart.xml` | Both (`onClick` + `onDoubleClick` + `onAction` for back/nav/info/touch/context; no `7`/`100`) | `[9, 10, 92, 216, ACTION_NAV_BACK, ACTION_PREVIOUS_MENU]` | Initial `addItems()` only (no `.reset()`) | `close()` stops inline trailer, calls `super().close()` in `try:`, sets `_win_closed = True` in `finally:` (`L174`) | [`Main.py:545`](../resources/lib/Main.py) (`try...finally: del dlg`) |
| [anichart_window.py](../resources/lib/windows/anichart_window.py) | `BaseWindow` / `AnichartWindow` (`L10`) | `base_window.BaseWindow` | *(Base class for `Anichart`)* | Neither | N/A | N/A | Inherits `BaseWindow.close()` + `WeakSet` tracking (`setProperty` None-coercion override only) | Inherited by `Anichart` |
| [base_window.py](../resources/lib/windows/base_window.py) | `BaseWindow` / `BaseWindowXML` (`L62`) | `xbmcgui.WindowXMLDialog` | *(Shared base for all 20 dialogs)* | Neither *(does NOT override `onInit`/`onAction`)* | `BACK_ACTION_IDS = (9, 10, 92, 216)` + `is_back_action()` | `update_list_in_place()` (`getListItem`/`removeItem`, zero `.reset()`) | `close()` guards `_win_closed`, sets `_win_closed = True`, calls `cleanup()`, then `super().close()`; registers weakref in `cleanup_all()`; exposes `open_modal()` & `run_modal()` | Inherited by all dialogs |
| [clear_cache.py](../resources/lib/windows/clear_cache.py) | `ClearCacheDialog` (`L17`) | `base_window.BaseWindow` | `clear_cache.xml` | Both (no `7`/`100` in `onAction`; `[1,2,3,4]` updates description) | `self.is_back_action(action)` (`9, 10, 92, 216`) | One-shot `reset()` in `onInit()`, `selectItem(0)` | Inherits `BaseWindow.close()` | [`clear_cache.py`](../resources/lib/windows/clear_cache.py) (`show_clear_cache_dialog`: `run_modal()`) |
| [diagnostics_hub.py](../resources/lib/windows/diagnostics_hub.py) | `DiagnosticsHubDialog` (`L57`) | `base_window.BaseWindow` | `diagnostics_hub.xml` | Both (no `7`/`100` in `onAction`; `[1,2,3,4]` live-syncs left rail) | `self.is_back_action(action)` (`9, 10, 92, 216`) | Strictly `self.update_list_in_place()` on both `1000` & `2000`; zero `.reset()` | Overrides `cleanup()`, inherits `BaseWindow.close()` | [`diagnostics_hub.py`](../resources/lib/windows/diagnostics_hub.py) (`open_diagnostics_hub`: `run_modal()`) |
| [download_manager.py](../resources/lib/windows/download_manager.py) | `DownloadManager` (`L18`) | `base_window.BaseWindow` | `download_manager.xml` | Both (`onAction` handles back + `117` context menu; no `7`/`100`) | `[9, 10, 92, 216]` | `self.update_list_in_place()` with `offscreen=False` `item_factory` | `close()` sets `self.abort = True`, delegates to `BaseWindow.close()` | [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [filter_select.py](../resources/lib/windows/filter_select.py) | `FilterSelect` (`L7`) | `base_window.BaseWindow` | `filter_select.xml` | Both (no `7`/`100` in `onAction`) | `[9, 10, 92, 110, 117, 216]` | Strictly in-place `getListItem(idx)` (`L67, L98`); zero `.reset()` | `close()` persists `general.filters`, delegates to `BaseWindow.close()` | [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del window`) |
| [get_sources_window.py](../resources/lib/windows/get_sources_window.py) | `GetSources` (`L7`) | `base_window.BaseWindow` | `get_sources.xml`, `get_sources_alt.xml` | `onAction` only (no `onClick`) | `[9, 10, 92, 216]` | Non-focusable status list `2000` `.reset()` on update (`L99`) | `close()` sets `self.canceled = True`, clears lists, delegates to `BaseWindow.close()` | [`pages/__init__.py`](../resources/lib/pages/__init__.py) (`Sources(GetSources)`) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del`) |
| [menu_order.py](../resources/lib/windows/menu_order.py) | `MenuOrderDialog` (`L258`) | `base_window.BaseWindow` | `menu_order.xml` | Both (no `7`/`100` in `onAction`) | `self.is_back_action(action, extra_ids=(110,))` | `self.update_list_in_place()` (`getListItem`/`removeItem`, zero `.reset()`) | `save_and_close()` / `cancel_and_close()` call `self.close()` before setting `_win_closed` (`R-56` fix) | [`menu_order.py`](../resources/lib/windows/menu_order.py) (`open_menu_order_dialog`: `run_modal()`) |
| [playing_next.py](../resources/lib/windows/playing_next.py) | `PlayingNext` (`L7`) | `base_window.BaseWindow` | `playing_next_{default,af,af2,ah2,auramod,az,tb}.xml`, `skip_outro_{default,af,af2,ah2,auramod,az,tb}.xml` | Both (no `7`/`100` in `onAction`) | `[9, 10, 92, 216]` | N/A (buttons + progress bar) | `close()` sets `self.closed = True`, delegates to `BaseWindow.close()` | [`ui/player.py`](../resources/lib/ui/player.py) (`run_modal()`) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [progress_dialog.py](../resources/lib/windows/progress_dialog.py) | `Progress_dialog` (`L4`) | `base_window.BaseWindow` | `progress_dialog.xml` | Both (no `7`/`100` in `onAction`) | `self.is_back_action(action, extra_ids=(110,))` | N/A (non-modal `.show()` QR/OAuth progress overlay) | Sets `self._cancelled = True` on cancel/back, calls `BaseWindow.close()` | Non-modal `.show()` / `.close()` in `Simkl.py`, `all_debrid.py`, `debrid_link.py`, `premiumize.py`, `real_debrid.py`, `torbox.py` |
| [resolver.py](../resources/lib/windows/resolver.py) | `Resolver` (`L138`) | `base_window.BaseWindow` | `resolver.xml`, `resolver_alt.xml` | `onAction` only (no `onClick`) | `[9, 10, 92, 216]` | N/A (status labels only) | `close()` nulls `self.source_select_close`, preserves `self.sources` for failover, delegates to `BaseWindow.close()` | [`routes/playback.py`](../resources/lib/routes/playback.py), [`source_select.py`](../resources/lib/windows/source_select.py), [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del`) |
| [series_profile.py](../resources/lib/windows/series_profile.py) | `SeriesProfileDialog` (`L233`) | `base_window.BaseWindow` | `series_profile.xml` | Both (`onAction` handles back; no `7`/`100`) | `self.is_back_action(action, extra_ids=(110,))` | `self.update_list_in_place()` (`getListItem`/`removeItem`, zero `.reset()`) | Calls `self.close()` (`BaseWindow.close()`) **before** setting `self._win_closed = True` (`R-57` fix) | [`series_profile.py`](../resources/lib/windows/series_profile.py) (`open_series_profile_dialog`: `run_modal()`) |
| [settings_backup.py](../resources/lib/windows/settings_backup.py) | `SettingsBackupDialog` (`L18`) | `base_window.BaseWindow` | `settings_backup.xml` | Both (no `7`/`100` in `onAction`) | `self.is_back_action(action)` (`9, 10, 92, 216`) | One-shot `reset()` in `onInit()`, `selectItem(0)` | Inherits `BaseWindow.close()` | [`settings_backup.py`](../resources/lib/windows/settings_backup.py) (`show_settings_backup_dialog`: `run_modal()`) |
| [skip_intro.py](../resources/lib/windows/skip_intro.py) | `SkipIntro` (`L7`) | `base_window.BaseWindow` | `skip_intro_{default,af,af2,ah2,auramod,az,tb}.xml` | Both (no `7`/`100` in `onAction`) | `[9, 10, 92, 216]` | N/A (buttons only) | `close()` guards `self.closed`, sets `self.closed = True`, clears `self.player = None`, delegates to `BaseWindow.close()` | [`ui/player.py`](../resources/lib/ui/player.py) (`run_modal()`) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [sort_select.py](../resources/lib/windows/sort_select.py) | `SortSelect` (`L434`) | `base_window.BaseWindow` | `sort_select.xml` | Both (no `7`/`100` in `onAction`) | `[9, 10, 92, 110, 216]` | Property-driven button grouplist (zero `.reset()`) | Inherits `BaseWindow.close()` | [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [source_select.py](../resources/lib/windows/source_select.py) | `SourceSelect` (`L10`) | `base_window.BaseWindow` | `source_select.xml`, `source_select_alt.xml` | Both (`onAction` handles back + `117` context; no `7`/`100`) | `[9, 10, 92, 110, 216]` | Full reload `display_list.reset()` in `populate_sources()` (`L114`); in-place `getListItem(idx)` for context actions (`L241`) | `close()` clears `displayed_sources`/`sources`/`display_list`, delegates to `BaseWindow.close()` | [`routes/playback.py`](../resources/lib/routes/playback.py) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [stats_window.py](../resources/lib/windows/stats_window.py) | `StatsWindow` (`L4`) | `base_window.BaseWindow` | `anime_statistics.xml` | Both (no `7`/`100` in `onAction`) | `self.is_back_action(action)` (`9, 10, 92, 216`) | N/A (property labels) | Inherits `BaseWindow.close()` | [`Main.py`](../resources/lib/Main.py) (`try...finally: del window`) |
| [still_watching.py](../resources/lib/windows/still_watching.py) | `StillWatchingXML` (`L16`) | `base_window.BaseWindow` | `still_watching.xml` | Both (no `7`/`100` in `onAction`) | `self.closing_actions` (`[9, 10, 92, 216]`) | N/A (buttons + countdown) | `close()` sets `self.closed = True`, delegates to `BaseWindow.close()` | [`ui/player.py`](../resources/lib/ui/player.py) (`run_modal()`) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |
| [textviewer.py](../resources/lib/windows/textviewer.py) | `TextViewerXML` (`L4`) | `base_window.BaseWindow` | `textviewer.xml`, `textviewer_1.xml` | Both (no `7`/`100` in `onAction`) | `self.is_back_action(action, extra_ids=(13, 110))` | N/A (textbox controls) | Inherits `BaseWindow.close()` (`super().onAction(action)` preserved) | [`service.py`](../service.py) & [`routes/tools.py`](../resources/lib/routes/tools.py) (`try...finally: del`) |
| [wlf_auth.py](../resources/lib/windows/wlf_auth.py) | `WatchlistFlavorAuth` (`L9`) | `base_window.BaseWindow` | `wlf_auth_anilist.xml`, `wlf_auth_mal.xml` | Both (resets 300s idle timer; no `7`/`100` in `onAction`) | `[9, 10, 92, 216]` | N/A (edit + button controls) | `close()` calls `self._stop_idle_timer()`, delegates to `BaseWindow.close()` | [`WatchlistIntegration.py:21`](../resources/lib/WatchlistIntegration.py) & [`routes/tools.py:1371,1378`](../resources/lib/routes/tools.py) (`try...finally: del dlg`) |

*(Helper non-window classes in `resources/lib/windows/`: `download_manager.Manager` at `L129`, `resolver.hook_mimetype` at `L81`, `resolver.Monitor` (`xbmc.Monitor`) at `L888`, `resolver._HeadlessResolver` at `L978`.)*

---

## 2. Skin Template `<defaultcontrol>` & Focus Matrix (All 43 `1080i/*.xml` Templates)

Audited across all **43** templates in [`plugin.video.kanso/resources/skins/Default/1080i/`](../resources/skins/Default/1080i) (validated by `test_all_skin_xmls_valid_etree` and `test_skin_xml_defaultcontrol_references` in [`tests/lint/test_ast_integrity.py`](../tests/lint/test_ast_integrity.py)):

| Template (`1080i/*.xml`) | `<defaultcontrol>` (`always`) | Target Control Type (Visibility) | Dynamic List Controls | Focus Risk Assessment |
|---|---|---|---|---|
| `anichart.xml` | *(omitted)* | N/A | `1000` (`panel`) | Safe — Python calls `setFocusId()` after populating panel `1000` |
| `anime_statistics.xml` | `3001` (`true`) | `button` *(unconditional)* | None | Safe — static Close button |
| `clear_cache.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates list `1000` in `onInit()` before focus |
| `diagnostics_hub.xml` | *(omitted)* | N/A | `1000`, `2000` (`list`) | Safe — Python populates both lists in-place in `onInit()` then calls `setFocusId(1000)` |
| `download_manager.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates list `1000` before focus |
| `filter_select.xml` | `6001` (`true`) | `button` *(unconditional)* | `1000, 2000, 3000, 4000, 5000` (`list`) | Safe — focuses static button `6001` instead of dynamic lists |
| `get_sources.xml`, `get_sources_alt.xml` | *(omitted)* | N/A | `2000` (`list`) | Safe — non-interactive progress overlay |
| `menu_order.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates list `1000` then calls `setFocusId(1000)` |
| `playing_next_default.xml`, `playing_next_af.xml`, `playing_next_az.xml`, `playing_next_tb.xml` | `3001` (`true`) | `button` *(unconditional)* | None | Safe — static Watch Now button |
| `playing_next_auramod.xml`, `skip_outro_auramod.xml` | `3000` (`true`) | `grouplist` *(unconditional)* | None | Safe — button grouplist `3000` |
| `playing_next_af2.xml`, `playing_next_ah2.xml`, `skip_outro_af2.xml`, `skip_outro_ah2.xml` | `3001` (`true`) | *(External skin `<include>` — not defined inline)* | None (`3014` `progress` only) | Skin-dependent — requires Arctic Fuse 2 / Arctic Horizon 2 skin includes (`Dimension_UpNext` / `Object_ItemBack`); safe when active skin matches |
| `progress_dialog.xml` | `4001` *(no `always`)* | `button` *(unconditional)* | None | Safe — static Cancel button |
| `resolver.xml`, `resolver_alt.xml` | *(omitted)* | N/A | None | Safe — non-interactive status dialog |
| `series_profile.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates 11 rows then calls `setFocusId(1000)` |
| `settings_backup.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates options then calls `setFocusId(1000)` |
| `skip_intro_default.xml`, `skip_intro_af.xml`, `skip_intro_af2.xml`, `skip_intro_ah2.xml`, `skip_intro_az.xml`, `skip_intro_tb.xml` | `3001` (`true`) | `button` *(unconditional)* | None | Safe — static Skip Intro button |
| `skip_intro_auramod.xml` | `3001` (`true`) | *(Not defined inline; `3000` `grouplist` only)* | None | Skin-dependent — AuraMOD skin `<include>` provides button `3001` |
| `skip_outro_default.xml`, `skip_outro_af.xml`, `skip_outro_az.xml`, `skip_outro_tb.xml` | `3001` (`true`) | `button` *(unconditional)* | None | Safe — static Skip Outro button |
| `sort_select.xml` | `9001` (`true`) | `button` *(unconditional)* | None | Safe — static Save/Close button |
| `source_select.xml`, `source_select_alt.xml` | *(omitted)* | N/A | `1000` (`list`) | Safe — Python populates source list `1000` before setting focus |
| `still_watching.xml` | `3001` (`true`) | `button` *(unconditional)* | None | Safe — static Continue button |
| `textviewer.xml`, `textviewer_1.xml` | *(omitted)* | N/A | None | Safe — Python focuses Close button `2062` |
| `wlf_auth_anilist.xml`, `wlf_auth_mal.xml` | `1000` *(no `always`)* | `edit` *(unconditional)* | None | Safe — static Username / Auth URL edit field |

---

## 3. `xbmcgui.ListItem` (`offscreen`) & Directory Batching Inventory

### 3.1 Exhaustive `ListItem` Constructor Call Sites (All 17 Sites Across All 4 Add-ons)

| File:Line | Constructor | `offscreen=` | Context / Category |
|---|---|---|---|
| [`routes/cloud.py:142`](../resources/lib/routes/cloud.py) | `xbmcgui.ListItem(offscreen=True)` | `True` | Plugin failure sentinel (`setResolvedUrl(HANDLE, False, ...)`) |
| [`routes/cloud.py:152`](../resources/lib/routes/cloud.py) | `xbmcgui.ListItem(offscreen=True)` | `True` | Plugin failure sentinel (`setResolvedUrl(HANDLE, False, ...)`) |
| [`routes/cloud.py:155`](../resources/lib/routes/cloud.py) | `xbmcgui.ListItem(path=stream_url, offscreen=True)` | `True` | Plugin playable item (`setResolvedUrl`) |
| [`routes/playback.py:156`](../resources/lib/routes/playback.py) | `xbmcgui.ListItem(path=preresolved_url, offscreen=True)` | `True` | Zero-Wait playable item (`setResolvedUrl` / `playList`) |
| [`ui/listitem_builder.py:337`](../resources/lib/ui/listitem_builder.py) | `control.xbmcgui.ListItem(str(name or ''), offscreen=True)` | `True` | Primary plugin directory builder (`xbmc_add_dir`, re-exported on `control.py`) |
| [`windows/resolver.py:381`](../resources/lib/windows/resolver.py) | `xbmcgui.ListItem(path=linkInfo['url'], offscreen=True)` | `True` | Resolved playable item (`setResolvedUrl` / `playList`) |
| [`service.subtitles.kanso/service.py:144`](../../service.subtitles.kanso/service.py) | `xbmcgui.ListItem(label=label, label2=label2, offscreen=True)` | `True` | Subtitle OSD search result directory item |
| [`service.subtitles.kanso/service.py:305`](../../service.subtitles.kanso/service.py) | `xbmcgui.ListItem(label=str(local_path), offscreen=True)` | `True` | Subtitle OSD downloaded file directory item |
| [`windows/anichart.py:124`](../resources/lib/windows/anichart.py) | `xbmcgui.ListItem(..., offscreen=True)` | `True` | `WindowXMLDialog` panel `1000` item (AniChart) |
| [`windows/anichart.py:189`](../resources/lib/windows/anichart.py) | `control.menuItem(label=..., offscreen=True)` | `True` | `WindowXMLDialog` AniChart item (`control.menuItem = xbmcgui.ListItem`) |
| [`windows/base_window.py:282`](../resources/lib/windows/base_window.py) | `xbmcgui.ListItem(label='')` | *(omitted)* | Default factory for live `ControlList` (`update_list_in_place`, used by `menu_order` & `series_profile`) |
| [`windows/clear_cache.py:65`](../resources/lib/windows/clear_cache.py) | `xbmcgui.ListItem(label=...)` | *(omitted)* | Live `WindowXMLDialog` `ControlList` (`1000`) |
| [`windows/download_manager.py:72`](../resources/lib/windows/download_manager.py) | `xbmcgui.ListItem(label=..., offscreen=False)` | `False` | Live `WindowXMLDialog` `ControlList` (`1000`) — mutated dynamically by background updater |
| [`windows/filter_select.py:49`](../resources/lib/windows/filter_select.py) | `xbmcgui.ListItem(label=...)` | *(omitted)* | Live `WindowXMLDialog` `ControlList` (`1000`–`5000`) |
| [`windows/settings_backup.py:127`](../resources/lib/windows/settings_backup.py) | `xbmcgui.ListItem(label=...)` | *(omitted)* | Live `WindowXMLDialog` `ControlList` (`1000`) |
| [`windows/source_select.py:180`](../resources/lib/windows/source_select.py) | `xbmcgui.ListItem(release_title, offscreen=True)` | `True` | `WindowXMLDialog` `ControlList` (`1000`) — populated in bulk |

### 3.2 `xbmcplugin.addDirectoryItem` / `addDirectoryItems` Batching Inventory (4 Sites Total)

| File:Line | API | Usage |
|---|---|---|
| [`ui/listitem_builder.py:463`](../resources/lib/ui/listitem_builder.py) | `control.xbmcplugin.addDirectoryItem(control.HANDLE, u, liz, isfolder)` | Single-item fallback path in `xbmc_add_dir(..., bulk_add=False)` |
| [`ui/listitem_builder.py:469`](../resources/lib/ui/listitem_builder.py) | `control.xbmcplugin.addDirectoryItems(control.HANDLE, list_items, len(list_items))` | Primary batched directory registration via `bulk_draw_items()` → `draw_items()` with explicit `totalItems` |
| [`service.subtitles.kanso/service.py:189`](../../service.subtitles.kanso/service.py) | `xbmcplugin.addDirectoryItems(handle, batch, len(batch))` | Batched subtitle OSD search result registration (`_emit_search_results()`) |
| [`service.subtitles.kanso/service.py:307`](../../service.subtitles.kanso/service.py) | `xbmcplugin.addDirectoryItem(handle, str(local_path), li, isFolder=False)` | Subtitle OSD single downloaded file handoff |

### 3.3 `control.draw_items()` Directory Rendering Invariants ([`ui/listitem_builder.py`](../resources/lib/ui/listitem_builder.py), re-exported on `control.py`)

1. **Sort Methods & Label Masking (`L2472-2486`):**
   - Always registers default sort with **`xbmcplugin.SORT_METHOD_UNSORTED`** (never `SORT_METHOD_NONE`).
   - `content_type == 'episodes'`: `labelMask = "%H. %T"` across all 5 sort methods (`UNSORTED`, `EPISODE`, `VIDEO_RATING`, `DATE`, `PLAYCOUNT`), placing metadata strictly in `label2Mask` (`"%R | %P"`, `"%R"`, `"%Y"`, `"%P"`).
   - `content_type in ('tvshows', 'movies', 'videos', 'seasons')`: `labelMask = "%L"` across all 6 sort methods (`UNSORTED`, `LABEL_IGNORE_THE`, `DATE`, `VIDEO_RATING`, `EPISODE`, `PLAYCOUNT`), with metadata tokens (`"%R"`, `"%Y"`, `"%E"`, `"%P"`) strictly in `label2Mask`.
2. **`SpecialSort` Pinning ([`ui/control.py:2417-2420`](../resources/lib/ui/control.py)):**
   - `Next Page` rows (`item_looks_like_next_page_row` or `name.startswith('Next Page (')`) receive `SpecialSort="bottom"`.
   - Filter control rows (`multipage_filter`, `multipage_clear_filter`, `browse_year_filter`) receive `SpecialSort="top"`.
3. **Modal & `script.skinshortcuts` Protection (`L2489-2493`):**
   - Calls `xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=cacheToDisc)` first, then checks **`if not is_interactive_video_nav(): return`**.
   - Never invokes `closeAllDialogs()`, `closeBusyDialog()`, `Container.SetViewMode()`, or smart-scroll `wait_loop` when called via `Files.GetDirectory()` from `script.skinshortcuts`, Home widgets, or while a modal dialog is active.

---

## 4. `InfoTagVideo` & Artwork Standards Audit

### 4.1 Deprecated API Verification (Production Code Across All 4 Add-ons)

| Deprecated / Legacy API | Production Call Sites | Status |
|---|---|---|
| `ListItem.setInfo(...)` | **0** | Clean — AST-enforced by `test_zero_deprecated_listitem_setinfo_calls` |
| `ListItem.addStreamInfo(...)` | **0** | Clean |
| `ListItem.setUniqueIDs(...)` | **0** on `ListItem` (**2** on `vinfo`: [`ui/control.py:2115,2117`](../resources/lib/ui/control.py)) | Clean — both calls target `vinfo = li.getVideoInfoTag()` with Kodi 20/21 `TypeError` fallback |

### 4.2 `getVideoInfoTag()` Inventory (7 Call Sites)

| File:Line | Receiver | Purpose |
|---|---|---|
| [`ui/control.py:1940`](../resources/lib/ui/control.py) | `li.getVideoInfoTag()` | Primary metadata writer (`set_videotags(li, info)`) |
| [`subtitles/meta.py:249`](../resources/lib/subtitles/meta.py) | `player.getVideoInfoTag()` | Active playback metadata fallback extraction |
| [`ui/player.py:1302`](../resources/lib/ui/player.py) | `self.getVideoInfoTag()` | `WatchlistPlayer.keepAlive()` tag/media-type/subtitle meta capture |
| [`ui/player.py:2369`](../resources/lib/ui/player.py) | `_next_info.getVideoInfoTag()` | `PlayerDialogs` PlayingNext next-episode metadata lookup |
| [`context.kanso/default.py:9`](../../context.kanso/default.py) | `li.getVideoInfoTag()` | Context menu `_get_unique_id()` helper |
| [`context.kanso/default.py:70`](../../context.kanso/default.py) | `item.getVideoInfoTag()` | `_resolve_widget_mal_id()` `UniqueIDs` probe |
| [`context.kanso/default.py:125`](../../context.kanso/default.py) | `item.getVideoInfoTag()` | Context menu episode number lookup (`getEpisode()`) |

### 4.3 `setArt()` & `clean_art_dict()` Inventory (5 `setArt` Sites / 3 `clean_art_dict` Callers)

| File:Line | `setArt()` Call | Filtered Through `clean_art_dict()`? | Notes |
|---|---|---|---|
| [`ui/listitem_builder.py:456`](../resources/lib/ui/listitem_builder.py) | `liz.setArt(clean_art)` | **Yes** (`L455`) | Directory items; unwraps single-item lists, strips non-strings/None |
| [`routes/playback.py:229`](../resources/lib/routes/playback.py) | `item.setArt(clean_art)` | **Yes** (`L227`) | Zero-Wait pre-resolved playable item |
| [`windows/resolver.py:485`](../resources/lib/windows/resolver.py) | `item.setArt(clean_art)` | **Yes** (`L483`) | Resolved playable item |
| [`windows/menu_order.py:309`](../resources/lib/windows/menu_order.py) | `li.setArt(control.clean_art_dict({'icon': icon_path, 'thumb': icon_path}))` | **Yes** (`L309`) | Routed through `control.clean_art_dict()` (Wave 1 SWIG hardening) |
| [`service.subtitles.kanso/service.py:148`](../../service.subtitles.kanso/service.py) | `listitem.setArt({'icon': str(rating), 'thumb': thumb})` | No (direct literal dict) | Coerced string rating (`'0'`–`'5'`) and 2-letter language flag string |

### 4.4 Kodi 22 `hasattr()` Guards & HDR Detection Boundaries ([`ui/listitem_builder.py:100-310`](../resources/lib/ui/listitem_builder.py))

All **7** Kodi 22+ `hasattr()` guards live in `listitem_builder.set_videotags()` (re-exported on `control.set_videotags`) and mirror values to `ListItem.setProperty(...)` for Kodi 20/21 skins:
- `hasattr(vinfo, 'setSeasonPlot')` → mirrored to `li.setProperty('SeasonPlot', ...)`
- `hasattr(li, 'setDateTime')` → ISO `"YYYY-MM-DDTHH:MM:SS"` for `SORT_METHOD_DATE`
- `hasattr(vinfo, 'setTagLine')` → mirrored to `li.setProperty('tagline', ...)`
- `hasattr(vinfo, 'setOriginalLanguage')` (explicit or inferred from `country` map `JP->ja`, `CN->zh`, `KR->ko`, `US/GB->en`) → mirrored to `li.setProperty('OriginalLanguage', ...)`
- `hasattr(vinfo, 'setAvailableFanart')` → list of non-empty fanart strings
- `hasattr(vinfo, 'setHdrType')` → **strict HDR detection boundary**: detects HDR **only** from explicit `info['hdrtype'|'hdr_type'|'hdr']`, `info['stream_info']`, or `info['release_title']` (never from generic display `info['title']`), mapping `none:0, hdr10:1, hlg:2, dolbyvision/dv:3, hdr10plus:4` and mirroring to `hdr_type`, `hdr_badge`, and `VideoResolution.HDRType`.

---

## 5. Direct Kodi `MyVideos*.db` Access Inventory

plugin.video.kanso reads Kodi's native video database **strictly read-only** (`?mode=ro`) in one dedicated module ([`ui/kodi_video_db.py`](../resources/lib/ui/kodi_video_db.py), re-exported on [`ui/player.py`](../resources/lib/ui/player.py)) for subtitle delay persistence—with zero writes to Kodi's internal databases:

| File:Lines | Symbol | Access Mode & Lifecycle | Query / Purpose | Kodi JSON-RPC Parity Note |
|---|---|---|---|---|
| [`ui/control.py`](../resources/lib/ui/control.py) | `get_database_name(db_type='video')` | Kodi 22 `xbmc.getDatabaseName()` → JSON-RPC (`Database.GetDatabaseName`) with `'MyVideos149.db'` fallback | Active Kodi database filename discovery only (no SQLite open) | Uses native Kodi 22 C++ / JSON-RPC API first |
| [`ui/kodi_video_db.py:21-65`](../resources/lib/ui/kodi_video_db.py) | `find_kodi_video_db(db_dir=None, get_db_name_fn=None)` *(re-exported as `player._find_latest_kodi_video_db`)* | Checks `control.get_database_name('video')` inside `special://database/` first (rejecting path traversal), then falls back to highest-numbered `^MyVideos(\d+)\.db$` scan | Locates active `MyVideos<NNN>.db` across Kodi 20/21/22 | Needed because `settings.SubtitleDelay` is not exposed by Kodi's `Player.GetProperties` / `Files.GetFileDetails` JSON-RPC methods |
| [`ui/kodi_video_db.py:68-122`](../resources/lib/ui/kodi_video_db.py) | `read_subtitle_delay_ms(candidate_paths, db_path=None, find_db_fn=None)` *(wrapped as `player._read_kodi_subtitle_delay_ms`)* | `sqlite3.connect(f"{Path(abs_db).as_uri()}?mode=ro", uri=True, timeout=1.0)` with guaranteed `conn.close()` in `finally:` | `SELECT s.SubtitleDelay FROM settings s JOIN files f ON f.idFile = s.idFile JOIN path p ON p.idPath = f.idPath WHERE ... ORDER BY s.idFile DESC LIMIT 1` → converts seconds to integer `ms` | Unpooled short-lived RO handle avoids locking Kodi's own SQLite connection; diffs user OSD tweaks into `series_overrides.sub_offset_ms` via `database.update_series_sub_offset()` |
