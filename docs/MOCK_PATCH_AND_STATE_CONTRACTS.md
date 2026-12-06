# Mock, Patch, and Test-State Contracts

> **Related Docs:** [CORE_MODULE_SYMBOLS_AND_ROUTING.md](CORE_MODULE_SYMBOLS_AND_ROUTING.md) · [KODI_SWIG_AND_UI_STANDARDS.md](KODI_SWIG_AND_UI_STANDARDS.md) · [TRANSITIVE_IMPORT_MATRIX.md](TRANSITIVE_IMPORT_MATRIX.md) · [FUNCTION_COVERAGE_CONTINUITY_MATRIX.md](FUNCTION_COVERAGE_CONTINUITY_MATRIX.md) · [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md) · [TESTING.md](TESTING.md) · [TESTS.md](TESTS.md)

This document is an AST-verified ground-truth catalog of every mock/patch target, mutable module global, singleton proxy, `WatchlistPlayer`/`WindowXML` direct instance attribute contract, and test harness teardown lifecycle across `tests/` (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`). Following Waves 1–3 facade decomposition and `v6.11.0` Diagnostics Hub / real-time scraper analytics additions (`ui/diagnostics_telemetry.py`, `windows/diagnostics_hub.py`, `test_diagnostics_hub_and_analytics.py`), all Category A/B/C patch targets on `control.*`, `client.*`, `player.*`, and `routes.tools.*` remain 100% live via dynamic `_ctrl()` / `state_host` resolution, thin `client.<verb> -> client.request` delegation, and `routes/tools.py` non-`__all__` module imports (`control`, `database`, `domains`, `utils`).

---

## 1. Test-Suite Patch & Mutation Baseline (AST Scan Across All 129 `tests/**/*.py`)

An exhaustive AST walk over all **129** test and harness Python files under `tests/` (`tests/unit/`, `tests/integration/`, `tests/lint/`, `tests/e2e_v630/`, `tests/conftest.py`, `tests/kodi_profile.py`) records **2,201** patching and state-mutation operations:

| Mechanism | AST Hits | Primary Scope |
|---|---:|---|
| `unittest.mock.patch(...)` (string target) | 1,227 | Core module functions, `windows.*` dialogs, scrapers, debrid, watchlists |
| `unittest.mock.patch.object(...)` | 756 | Core modules (`control`, `client`, `player`), singletons (`monitor`, `playList`), DB/service symbols |
| Direct attribute writes (`mod.attr = ...`) | 134 | `conftest.*` harness overrides, `control.*` DB paths & flags, `WatchlistPlayer` instance state |
| `pytest` `monkeypatch.setattr(...)` | 75 | `control.*`, `client.*`, `subtitles.*` providers |
| `unittest.mock.patch.dict(...)` | 5 | Environment / module dict overrides |
| Direct dict-item writes (`mod._dict[...] = ...`) | 4 | `control._artwork_cache`, `control._settings_cache`, `conftest._settings_store` |
| **Total** | **2,201** | **1,094** hits on core UI/windows/harness/siblings + **1,107** on domain modules (`pages`, `debrid`, `endpoints`, `database`, `kanso_service`, etc.) |

---

## 2. Category A — Patched Callables & Class Methods (Exact Target Inventory)

Every `patch`, `patch.object`, and `monkeypatch.setattr` target hitting callables on [`ui/control.py`](../resources/lib/ui/control.py), [`ui/client.py`](../resources/lib/ui/client.py), [`ui/player.py`](../resources/lib/ui/player.py), and [`windows/`](../resources/lib/windows/base_window.py) is enumerated below. Note that `control.execute`, `control.sleep`, `control.safe_json`, and `control.pathExists` are module-level callable aliases (see Section 5.1) and are also cross-listed here.

### 2.1 Core `resources.lib.ui.control` Callables (68 Targets, 510 Hits: 485 Functions + 25 Callable Aliases)

| Patch Target (`resources.lib.ui.control.*`) | Hits | Mechanisms | Representative `tests/` Call Sites |
|---|---:|---|---|
| `getBool` | 92 | `patch`, `patch.object` | `unit/test_all_settings_outcomes.py:1029`, `unit/test_animeskip.py:70`, `unit/test_challenger_m1_2_adversarial.py:72`, `unit/test_chapter_extractor.py:287` |
| `getInt` | 43 | `patch`, `patch.object` | `unit/test_animeskip.py:69`, `unit/test_audit_remediations.py:72`, `unit/test_concerns_remediations_v625.py:195`, `unit/test_coverage_core_ui.py:168` |
| `jsonrpc` | 28 | `patch`, `patch.object`, `monkeypatch` | `unit/test_challenger_m1_2_adversarial.py:73,114,143,162`, `unit/test_concerns_deep_audit_v629.py:117,134` |
| `getSetting` | 26 | `patch`, `patch.object` | `unit/test_animeskip.py:71`, `unit/test_coverage_routes_browsers_windows_subtitles.py:28,77,260`, `unit/test_coverage_scrapers_debrid.py:118` |
| `refresh` | 18 | `patch`, `patch.object` | `unit/test_all_settings_outcomes.py:695`, `unit/test_context_menu_and_actions.py:165,226`, `unit/test_menu_auto_refresh.py:46,67` |
| `closeAllDialogs` | 16 | `patch`, `patch.object` | `unit/test_concerns_deep_audit_v629.py:119,136,208`, `unit/test_milestone_v6_hardening.py:12,32,51` |
| `notify` | 16 | `patch`, `patch.object`, `monkeypatch` | `unit/test_all_settings_outcomes.py:693`, `unit/test_cloud_vfs.py:101`, `unit/test_context_menu_and_actions.py:163,224` |
| `clean_memory` | 15 | `patch`, `patch.object`, `monkeypatch` | `unit/test_concerns_deep_audit_v629.py:118,135,209`, `unit/test_cpython_invoker_lifecycle.py:196`, `unit/test_kodi22_piers_integrations.py:88` |
| `select_dialog` | 15 | `patch`, `monkeypatch` | `unit/test_all_settings_outcomes.py:691`, `unit/test_clear_cache_dialog.py:122`, `unit/test_context_menu_and_actions.py:161,222`, `unit/test_release_group_pinning.py:306` |
| `is_addon_visible` | 14 | `patch`, `patch.object` | `e2e_v630/suite_cr.py:819,828,836`, `unit/test_menu_auto_refresh.py:47,68`, `unit/test_multipage_refresh_and_ceiling_adversarial.py:160` |
| `execute` *(alias `L638`)* | 12 | `patch`, `patch.object`, `monkeypatch` | `e2e_v630/suite_nf.py:290`, `unit/test_all_settings_outcomes.py:694`, `unit/test_context_menu_and_actions.py:164,225` |
| `getStringList` | 11 | `patch` | `unit/test_menu_order.py:62,152,173,440,457,478` |
| `setSetting` | 11 | `patch`, `patch.object` | `unit/test_context_menu_and_actions.py:166,227`, `unit/test_coverage_routes_browsers_windows_subtitles.py:261,288` |
| `yesno_dialog` | 11 | `patch`, `patch.object` | `unit/test_all_settings_outcomes.py:688`, `unit/test_cloud_vfs.py:100`, `unit/test_context_menu_and_actions.py:158,219` |
| `draw_items` | 10 | `patch` | `unit/test_challenger_m1_2_adversarial.py:443,513`, `unit/test_coverage_routes_browsers_windows_subtitles.py:116,121` |
| `log` | 10 | `patch`, `patch.object` | `unit/test_audit_onn_logs.py:19`, `unit/test_chapter_and_window_cleanup.py:119`, `unit/test_concerns_deep_audit_v629.py:177`, `unit/test_coverage_core_ui.py:171` |
| `multiselect_dialog` | 10 | `patch`, `patch.object`, `monkeypatch` | `unit/test_all_settings_outcomes.py:692`, `unit/test_context_menu_and_actions.py:162,223`, `unit/test_release_group_pinning.py:307` |
| `ok_dialog` | 10 | `patch`, `patch.object` | `unit/test_all_auth_and_watchlists_hardening.py:213`, `unit/test_all_settings_outcomes.py:687`, `unit/test_context_menu_and_actions.py:157,218` |
| `atomic_write_text` | 8 | `patch`, `patch.object` | `integration/test_end_to_end_user_journeys.py:150`, `unit/test_concerns_deep_audit_v629.py:169`, `unit/test_coverage_routes_browsers_windows_subtitles.py:287`, `unit/test_project_state_audit_v626.py:324` |
| `is_device_in_standby` | 8 | `patch`, `patch.object`, `monkeypatch` | `unit/test_kodi22_piers_integrations.py:94,103`, `unit/test_mapping_db_integration.py:864`, `unit/test_metadata_db_integration.py:142` |
| `exit_code` | 7 | `patch`, `patch.object`, `monkeypatch` | `e2e_v630/suite_cr.py:586`, `e2e_v630/suite_nf.py:291`, `unit/test_kodi22_piers_integrations.py:302,337` |
| `get_device_ram_mb` | 7 | `patch`, `patch.object` | `e2e_v630/suite_sp.py:723`, `unit/test_log_audit_fixes.py:260,269`, `unit/test_resource_and_stability.py:117` |
| `textviewer_dialog` | 7 | `patch` | `unit/test_all_settings_outcomes.py:690`, `unit/test_challenger_m1_2_adversarial.py:487,505`, `unit/test_context_menu_and_actions.py:160` |
| `clearSettingsCache` | 6 | `patch`, `patch.object` | `unit/test_menu_auto_refresh.py:69,106`, `unit/test_menu_order.py:96,430` |
| `sleep` *(alias `L643`)* | 6 | `patch`, `patch.object` | `unit/test_simkl_auth.py:64,125,159`, `unit/test_subsystem_hardening_v598.py:146` |
| `bulk_dir_list` | 5 | `patch`, `patch.object` | `unit/test_all_settings_outcomes.py:1030,1064`, `unit/test_concerns_deep_audit_v629.py:230`, `unit/test_log_audit_fixes.py:323` |
| `enabled_debrid` | 4 | `patch.object` | `unit/test_atomic_and_security.py:118`, `unit/test_coverage_scrapers_debrid.py:126,241,289` |
| `input_dialog` | 4 | `patch`, `patch.object`, `monkeypatch` | `unit/test_all_auth_and_watchlists_hardening.py:361,366`, `unit/test_multipage_sorting.py:996`, `unit/test_release_group_pinning.py:314` |
| `log_metric` | 4 | `patch`, `patch.object`, `monkeypatch` | `unit/test_kodi22_piers_integrations.py:85`, `unit/test_log_audit_fixes.py:217`, `unit/test_subtitle_timing_and_delay_persistence.py:374`, `unit/test_ws1_to_ws5_sprint_features.py:211` |
| `safe_json` *(alias `L2705`)* | 4 | `patch.object` | `unit/test_introdb.py:44,78,91,105` |
| `setInt` | 4 | `patch`, `patch.object` | `unit/test_context_menu_and_actions.py:167,228`, `unit/test_coverage_endpoints_indexers.py:857`, `unit/test_metadata_db_integration.py:140` |
| `yesnocustom_dialog` | 4 | `patch` | `unit/test_all_settings_outcomes.py:689`, `unit/test_context_menu_and_actions.py:159,220`, `unit/test_settings_routes_audit.py:85` |
| `bulk_draw_items` | 3 | `patch.object` | `unit/test_subtitle_timing_and_delay_persistence.py:487,507,526` |
| `closeBusyDialog` | 3 | `patch.object` | `unit/test_subtitle_timing_and_delay_persistence.py:490,510,529` |
| `context_menu` | 3 | `patch`, `monkeypatch` | `unit/test_concerns_remediations_v625.py:110`, `unit/test_release_group_pinning.py:399`, `unit/test_v640_features.py:157` |
| `get_process_memory_mb` | 3 | `patch` | `unit/test_all_settings_outcomes.py:1395,1403`, `unit/test_ws1_to_ws5_sprint_features.py:163` |
| `is_low_memory` | 3 | `patch`, `patch.object` | `unit/test_resource_and_stability.py:93,193`, `unit/test_v630_wave3_features.py:729` |
| `pathExists` *(alias `L455`)* | 3 | `patch.object` | `unit/test_all_settings_outcomes.py:847`, `unit/test_end_user_ui_and_routes.py:56,69` |
| `schedule_next_page_prefetch` | 3 | `patch` | `unit/test_challenger_m1_2_adversarial.py:444,513`, `unit/test_stability_resilience.py:212` |
| `setGlobalProp` | 3 | `patch`, `patch.object` | `unit/test_log_audit_fixes.py:193`, `unit/test_menu_order.py:95,429` |
| **2-hit targets (12)** | 24 | `patch`, `patch.object`, `monkeypatch` | `_load_webpdb` (`test_all_settings_outcomes.py:1354,1361`), `addon_url` (`test_dub_label.py:49`, `test_stability_resilience.py:192`), `atomic_write_json` (`test_coverage_endpoints_indexers.py:380,424`), `copy2clip` (`test_premiumize_oauth.py:28`, `test_simkl_auth.py:63`), `enabled_watchlists` (`test_subtitle_service_and_auto_download.py:890`, `test_watchlist_precaching_and_paging.py:21`), `get_device_power_status` (`test_kodi22_piers_integrations.py:95,104`), `is_webpdb_port_in_use` (`test_all_settings_outcomes.py:1355,1362`), `keyboard` (`test_context_menu_and_actions.py:170,231`), `lang` (`test_menu_order.py:47`, `test_premiumize_oauth.py:27`), `setBool` (`test_context_menu_and_actions.py:168,229`), `setNumber` (`test_context_menu_and_actions.py:169,230`), `setStringList` (`test_menu_order.py:94,428`) |
| **1-hit targets (16)** | 16 | `patch`, `patch.object`, `monkeypatch` | `_trim_native_heap` (`test_all_settings_outcomes.py:1396`), `abort_requested` (`test_metadata_db_integration.py:141`), `cleanup` (`test_subtitle_timing_and_delay_persistence.py:550`), `easynews_enabled` (`test_upstream_pr_parity_v6210.py:109`), `enabled_cloud` (`test_coverage_scrapers_debrid.py:127`), `enforce_memory_watermark` (`test_kodi22_piers_integrations.py:87`), `getStr` (`test_stability_resilience.py:210`), `init_session` (`test_subtitle_timing_and_delay_persistence.py:549`), `is_32bit_process` (`test_ws1_to_ws5_sprint_features.py:164`), `kodi_get_setting` (`test_performance_and_flair.py:67`), `process_context` (`test_service_addon_split.py:257`), `release_kodi_proxies` (`test_log_audit_fixes.py:73`), `set_videotags` (`test_dub_label.py:48`), `stop_webpdb_trace` (`test_all_settings_outcomes.py:1370`), `wait_for_abort` (`test_audit_remediations.py:48`), `wait_loop` (`test_subtitle_timing_and_delay_persistence.py:491`) |

### 2.2 Core `resources.lib.ui.client` & `resources.lib.ui.player` Callables (18 Targets, 188 Hits)

| Patch Target | Hits | Mechanisms | Exact `tests/` Call Sites |
|---|---:|---|---|
| `resources.lib.ui.client.get` | 110 | `patch`, `patch.object`, `monkeypatch` | `e2e_v630/suite_nf.py:251`, `integration/test_end_to_end_user_journeys.py:104,149`, `unit/test_all_auth_and_watchlists_hardening.py:139,184,230` (+104 more) |
| `resources.lib.ui.client.post` | 41 | `patch` | `unit/test_all_auth_and_watchlists_hardening.py:103,110,138,148,159,183` (+35 more) |
| `resources.lib.ui.client.request` | 11 | `patch` | `unit/test_all_settings_outcomes.py:705`, `unit/test_context_menu_and_actions.py:174,235`, `unit/test_coverage_endpoints_indexers.py:647`, `unit/test_coverage_scrapers_debrid.py:159`, `unit/test_endpoints_all.py:40` (+5 more) |
| `resources.lib.ui.client._basic_request` | 6 | `patch` | `unit/test_database_and_client.py:243,250`, `unit/test_flaresolverr_and_scraper_remediations.py:128,154` (+2 more) |
| `resources.lib.ui.client.store` | 2 | `patch` | `unit/test_flaresolverr_and_scraper_remediations.py:129,155` |
| `resources.lib.ui.client.cfcookie.get` | 2 | `patch`, `patch.object` | `unit/test_flaresolverr_and_scraper_remediations.py:192`, `unit/test_v642_hardening.py:166` |
| `resources.lib.ui.client._get_ssl_context` | 1 | `patch.object` | `unit/test_settings_and_changelog.py:278` |
| `resources.lib.ui.client.cfcookie` | 1 | `patch.object` | `unit/test_log_audit_fixes.py:156` |
| `resources.lib.ui.client.head` | 1 | `patch` | `unit/test_flaresolverr_and_scraper_remediations.py:191` |
| `resources.lib.ui.player._find_latest_kodi_video_db` | 3 | `patch.object` | `unit/test_subtitle_timing_and_delay_persistence.py:372,441,461` |
| `resources.lib.ui.player.WatchlistPlayer` | 2 | `patch` | `unit/test_project_state_audit_v626.py:147`, `unit/test_subtitles.py:558` |
| `resources.lib.ui.player.WatchlistPlayer.handle_player` | 2 | `patch` | `e2e_v630/suite_sp.py:131`, `unit/test_v642_hardening.py:49` |
| `resources.lib.ui.player.WatchlistPlayer._run_unified_episode_monitor` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:180` |
| `resources.lib.ui.player.WatchlistPlayer.getTotalTime` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:184` |
| `resources.lib.ui.player.WatchlistPlayer.isPlaying` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:182` |
| `resources.lib.ui.player.WatchlistPlayer.isPlayingVideo` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:183` |
| `resources.lib.ui.player.WatchlistPlayer.process_ffprobe_chapter_skips` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:179` |
| `resources.lib.ui.player.WatchlistPlayer.query_demuxer_chapters` | 1 | `patch.object` | `unit/test_challenger_m1_2_adversarial.py:178` |

### 2.3 `resources.lib.windows.*` Targets (34 Targets, 67 Hits)

| Patch Target (`resources.lib.windows.*`) | Hits | Exact `tests/` Call Sites |
|---|---:|---|
| `textviewer.TextViewerXML` | 7 | `unit/test_coverage_routes_browsers_windows_subtitles.py:267`, `unit/test_mapping_db_integration.py:288,374,504,588`, `unit/test_v630_wave3_features.py:839` (+1) |
| `wlf_auth.WatchlistFlavorAuth` | 6 | `unit/test_all_settings_outcomes.py:685`, `unit/test_c34_c35_regressions.py:254,277`, `unit/test_context_menu_and_actions.py:154,215`, `unit/test_settings_routes_audit.py:81` |
| `clear_cache.show_clear_cache_dialog` | 3 | `unit/test_clear_cache_dialog.py:130,137,145` |
| `progress_dialog.Progress_dialog.close` | 3 | `unit/test_all_auth_and_watchlists_hardening.py:233,291,330` |
| `resolver.Resolver.prefetch_play_link` | 3 | `unit/test_still_watching_and_preresolve.py:127`, `unit/test_v642_hardening.py:48,66` |
| `resolver.resolve_failover_candidate` | 3 | `unit/test_log_audit_fixes.py:216`, `unit/test_v640_features.py:140,167` |
| `progress_dialog.Progress_dialog.iscanceled` | 2 | `unit/test_all_auth_and_watchlists_hardening.py:232,290` |
| `resolver.Monitor` / `resolver.xbmc.Player` / `resolver.xbmcplugin.setResolvedUrl` | 6 | `unit/test_anime_studio_resources.py:177,178`, `unit/test_project_state_audit_v626.py:163,170,189,191` |
| `sort_select.SortSelect` / `SortSelect.auto_action` | 4 | `unit/test_context_menu_and_actions.py:155,216`, `unit/test_setup_wizard.py:91,100` |
| `source_select.Resolver` *(import-time binding)* | 2 | `unit/test_chapter_and_window_cleanup.py:146`, `unit/test_concerns_remediations_v625.py:109` |
| `wlf_auth.WatchlistFlavorAuth.doModal` / `.close` | 3 | `e2e_v630/suite_sp.py:199,278,279` |
| **1-hit `windows.*` targets (21)** | 25 | `anichart.Anichart` (`test_context_menu_and_actions.py:217`), `anichart.Main.ANIMES_PAGE` (`test_windowxml_event_dispatch.py:283`), `clear_cache.ClearCacheDialog.doModal` (`test_clear_cache_dialog.py:121`), `menu_order.save_menu_order` (`test_menu_order.py:260`), `progress_dialog.Progress_dialog` (constructor mocks), `resolver.Resolver.doModal` (`suite_sp.py:130`), `resolver.control.{playList,set_videotags}` + `resolver.xbmc.getInfoLabel` (`test_anime_studio_resources.py:174-176`), `resolver.database.clear_episode_sources` (`test_project_state_audit_v626.py:190`), `series_profile.SeriesProfileDialog.doModal` (`test_v640_features.py:233`), `settings_backup.SettingsBackupDialog.doModal` (`test_settings_manager.py:406`), `sort_select.sort_sources_list` (`test_settings_and_changelog.py:235`), `source_select.Manager` (`test_concerns_remediations_v625.py:108`), `source_select.SourceSelect.doModal` (`test_v630_wave3_features.py:866`), `source_select.database.{get_show,get_show_meta}` (`test_project_state_audit_v626.py:260-261`), `stats_window.StatsWindow` (`test_context_menu_and_actions.py:156`), `still_watching.StillWatchingXML` (`test_subsystem_hardening_v597.py:167`) |

---

## 3. Category B — Mutable Module-Level Globals, Singletons & Harness Stores

### 3.1 Core Module Globals & Data Paths (`resources.lib.ui.control`, 20 Targets, 75 Hits)

| Target Global | Hits | Mechanisms | Exact `tests/` Sites & Isolation Requirement |
|---|---:|---|---|
| `control.malSyncDB` | 16 | `direct_attr_write`, `patch.object`, `monkeypatch` | `unit/test_atomic_and_security.py:89`, `unit/test_coverage_core_ui.py:165,179,197` (+12); close DB handles before redirecting |
| `control.cacheFile` | 11 | `direct_attr_write`, `patch.object` | `unit/test_atomic_and_security.py:88`, `unit/test_multipage_adversarial.py:39`, `unit/test_multipage_refresh_and_ceiling_adversarial.py:212`, `unit/test_multipage_sorting.py:339` (+7) |
| `control.mappingDB` | 11 | `direct_attr_write`, `patch.object` | `e2e_v630/suite_cr.py:288,356,1211,1420` (+7) |
| `control.metadataDB` | 5 | `patch.object` | `unit/test_metadata_db_integration.py:104,159,174,182` (+1) |
| `control.HANDLE` | 4 | `patch`, `patch.object`, `monkeypatch` | `e2e_v630/suite_nf.py:289`, `unit/test_kodi22_piers_integrations.py:306,317`, `unit/test_v642_hardening.py:51` |
| `control.maldubFile` | 4 | `direct_attr_write` | `unit/test_coverage_core_ui.py:94,101,108,113` |
| `control.searchHistoryDB` | 4 | `direct_attr_write`, `patch.object` | `unit/test_atomic_and_security.py:90`, `unit/test_stability_resilience.py:44,51`, `unit/test_ui_core_engine.py:155` |
| `control.dataPath` | 3 | `direct_attr_write`, `patch.object` | `unit/test_atomic_and_security.py:72`, `unit/test_cloud_vfs.py:33`, `unit/test_service_addon_split.py:243` |
| `control.downloads_json` | 3 | `direct_attr_write`, `patch.object` | `unit/test_stability_resilience.py:46,53`, `unit/test_standards_and_security.py:85` |
| `control.progressDialog` | 3 | `patch`, `patch.object` | `unit/test_end_user_ui_and_routes.py:88,100`, `unit/test_system_health_and_recovery.py:91` |
| `control._directory_ended` | 2 | `direct_attr_write` | `e2e_v630/e2e_helpers.py:767`, `unit/test_concerns_deep_audit_v629.py:193` |
| `control.ADDON_PATH` | 1 | `patch.object` | `e2e_v630/suite_cr.py:736` |
| `control._artwork_cache` | 1 | `dict_item_write` | `unit/test_security_and_memory.py:92` |
| `control._settings_cache` | 1 | `dict_item_write` | `unit/test_service_addon_split.py:224` |
| `control._last_subtitle_settings_epoch` | 1 | `direct_attr_write` | `unit/test_subtitle_settings_split.py:99` |
| `control._last_subtitle_settings_stat` | 1 | `direct_attr_write` | `unit/test_subtitle_settings_split.py:100` |
| `control._last_subtitle_stat_check_ts` | 1 | `direct_attr_write` | `unit/test_subtitle_settings_split.py:101` |
| `control.genre_json` | 1 | `patch.object` | `unit/test_browsers_mal_and_otaku_coverage.py:144` |
| `control.infoDB` | 1 | `direct_attr_write` | `e2e_v630/suite_cr.py:478` |
| `control.mal_calendar_json` | 1 | `patch.object` | `unit/test_subsystem_hardening_v598.py:188` |

### 3.2 Shared Singleton Member Patches (9 Targets, 46 Hits)

| Singleton Member Target | Hits | Mechanisms | Exact `tests/` Sites |
|---|---:|---|---|
| `resources.lib.ui.control.monitor.waitForAbort` | 27 | `patch`, `patch.object`, `monkeypatch` | `unit/test_challenger_m1_2_adversarial.py:261,287,297,316` (+23) |
| `resources.lib.ui.player.playList.add` | 4 | `patch` | `unit/test_all_settings_outcomes.py:1031,1065`, `unit/test_concerns_deep_audit_v629.py:231`, `unit/test_mapping_db_integration.py:447` |
| `resources.lib.ui.player.playList.getposition` | 4 | `patch.object` | `unit/test_log_audit_fixes.py:395,413`, `unit/test_review10_fixes_v6211.py:25,33` |
| `resources.lib.ui.player.playList.size` | 4 | `patch.object` | `unit/test_log_audit_fixes.py:394,412`, `unit/test_review10_fixes_v6211.py:24,32` |
| `resources.lib.ui.control.playerWindow.getProperty` | 3 | `patch`, `patch.object` | `unit/test_log_audit_fixes.py:396,414`, `unit/test_subsystem_hardening_v597.py:166` |
| `resources.lib.ui.control.monitor.abortRequested` | 1 | `patch.object` | `unit/test_c34_c35_regressions.py:359` |
| `resources.lib.ui.control.playList.add` | 1 | `patch.object` | `unit/test_log_audit_fixes.py:324` |
| `resources.lib.ui.control.playerWindow.setProperty` | 1 | `patch.object` | `unit/test_log_audit_fixes.py:397` |
| `resources.lib.ui.control.settings.getBool` | 1 | `patch.object` | `unit/test_v642_hardening.py:177` |

### 3.3 Test Harness Globals (`tests/conftest.py` & `tests/kodi_profile.py`, 28 Targets, 60 Hits)

| Harness Mutation Group | Targets | Mutated By |
|---|---:|---|
| `conftest.mock_xbmc.{Actor,InfoTagVideo,Player,VideoStreamDetail,getCecAdapterNames,getDevicePowerStatus}` & `mock_xbmcgui.{ListItem,ControlVideoWindow}` & `_current_kodi_profile` | 9 | [`tests/kodi_profile.py:614-668`](../tests/kodi_profile.py) (`KodiProfile.__enter__`/`__exit__`), plus `e2e_v630/suite_cr.py:829` |
| `conftest.TEST_{PROFILE,TEMP,USERDATA,ADDON_DATA,PROFILE_ROOT,HOME,XBMC}_DIR` | 7 | [`tests/e2e_v630/e2e_helpers.py:465-471,628-634`](../tests/e2e_v630/e2e_helpers.py) (sandbox swapping per E2E scenario) |
| `conftest.mock_xbmcvfs.{File,translatePath,exists,mkdirs,delete,rename,copy,listdir}` & `mock_xbmc.executebuiltin` & `mock_xbmcgui.Dialog` | 11 | [`tests/e2e_v630/e2e_helpers.py:524-543,616-626,785,794`](../tests/e2e_v630/e2e_helpers.py) |
| `conftest._settings_store` (direct dict write) | 1 | [`tests/unit/test_subtitle_settings_split.py:268,281`](../tests/unit/test_subtitle_settings_split.py) |

---

## 4. Category C — Sibling Module Attribute Patch Targets

When tests patch a dependency through the *importing* module rather than its defining module (`patch('resources.lib.<consumer>.<dep>.<attr>')`), refactoring that consumer's import structure silently breaks those tests unless the attribute remains exposed on the consumer module.

### 4.1 Sibling Attributes Patched on Core Modules (19 Targets, 32 Hits)

| Target Patched via Core Module | Hits | Exact `tests/` Sites |
|---|---:|---|
| `resources.lib.ui.control.xbmc.executebuiltin` | 5 | `unit/test_subtitle_service_and_auto_download.py:409`, `unit/test_subtitle_timing_and_delay_persistence.py:492,511,531` (+1) |
| `resources.lib.ui.control.xbmcplugin.endOfDirectory` | 4 | `unit/test_concerns_deep_audit_v629.py:194`, `unit/test_subtitle_timing_and_delay_persistence.py:488,508,527` |
| `resources.lib.ui.player.control.getBool` | 3 | `unit/test_concerns_remediations_v625.py:319,341,352` |
| `resources.lib.ui.control.xbmcvfs.rename` | 2 | `unit/test_subtitle_service_and_auto_download.py:489,696` |
| `resources.lib.ui.player.database.get_mappings` | 2 | `unit/test_v642_hardening.py:272,285` |
| `resources.lib.ui.player.threading.Thread` | 2 | `unit/test_concerns_remediations_v625.py:343,353` |
| `resources.lib.ui.player.xbmc.executeJSONRPC` | 2 | `unit/test_log_audit_fixes.py:398,415` |
| `resources.lib.ui.client.control.getBool` | 1 | `unit/test_v642_hardening.py:165` |
| `resources.lib.ui.client.time.time` | 1 | `unit/test_ws1_to_ws5_sprint_features.py:206` |
| `resources.lib.ui.client.urllib.request.build_opener` | 1 | `unit/test_native_anime_subtitle_providers.py:352` |
| `resources.lib.ui.control.xbmc.sleep` | 1 | `unit/test_subtitle_timing_and_delay_persistence.py:530` |
| `resources.lib.ui.control.xbmcaddon.Addon` | 1 | `unit/test_subtitle_settings_split.py:249` |
| `resources.lib.ui.control.xbmcgui.ListItem` | 1 | `unit/test_dub_label.py:47` |
| `resources.lib.ui.player.database.{get_show,get_tvdb_rules,get_unique_ids}` | 3 | `unit/test_concerns_remediations_v625.py:342`, `unit/test_v642_hardening.py:273,286` |
| `resources.lib.ui.player.indexers.{get_show_filler_data,process_episodes}` | 2 | `unit/test_log_audit_fixes.py:321,322` |
| `resources.lib.ui.player.xbmc.Player` | 1 | `unit/test_v640_features.py:313` |

### 4.2 Core Modules Patched Through Consumer / Sibling Modules (59 Targets, 83 Hits)

| Consumer Module Namespace | Patched Attributes (Hits) | Exact `tests/` Files |
|---|---|---|
| `resources.lib.ui.embed_extractor` | `client.get` (7), `client.post` (1) | `unit/test_embed_extractor_and_context_xml_coverage.py:179,185,190,202,213` (+3) |
| `resources.lib.pages` (`pages/__init__.py`) | `control.{getInt,getBool,enabled_debrid,enabled_cloud,sleep,log_metric}` (2 each = 12) | `unit/test_ws1_to_ws5_sprint_features.py:293-298,315-320` |
| `resources.lib.WatchlistFlavor.Simkl` | `client.get` (5), `client.post` (3) | `unit/test_simkl_auth.py:60,61,110,122,123,157`, `unit/test_watchlist_flavors.py:106` |
| `resources.lib.WatchlistFlavor.Kitsu` | `client.get` (3), `client.{post,patch,delete}` (3) | `unit/test_watchlist_kitsu_and_flavors_coverage.py:117,146,158,169-171` |
| `resources.lib.WatchlistFlavor.AniList` | `client.post` (1) | `unit/test_watchlist_paging.py:190` |
| `resources.lib.AnimeSchedule` | `client.get` (3) | `unit/test_resilience_and_ui.py:67,85,104` |
| `resources.lib.debrid.{all_debrid,debrid_link,easynews,premiumize,torbox}` | `client.{get,post,delete}` (9), `control.{ok_dialog,notify}` (7) | `unit/test_debrid_providers_deep_coverage.py:53,54,77,86,126,128,174-178,216-220`, `unit/test_subsystem_hardening_v598.py:144`, `unit/test_upstream_pr497_innovations.py:19` |
| `resources.lib.{AniList,Mal,Otaku}Browser` | `client.{get,post}` (4), `control.{getBool,sleep}` (2) | `unit/test_browsers_mal_and_otaku_coverage.py:109,110,128,196,221,272` |
| `resources.lib.ui.database` / `database_sync` | `control.{mappingDB,metadataDB,getBool,getStringList,setStringList}` (5) | `unit/test_v642_hardening.py:114-116,301,302` |
| `resources.lib.pages.{nyaa,animetosho,bitsearch,nekobt,piratebay}` | `client.get` (5) | `unit/test_scrapers_all.py:100,111`, `unit/test_subsystem_hardening_v598.py:51,62,73` |
| `resources.lib.subtitles.services.{subsource,subdl,opensubtitles}` | `client.get` (5) | `unit/test_mapping_db_integration.py:681,701`, `unit/test_subtitle_service_and_auto_download.py:777`, `unit/test_native_anime_subtitle_providers.py:452,485` |
| `resources.lib.routes.{playback,search,tools}` | `playback.database` (1), `search.control.draw_items` (1), `tools.control.{exit_code,textviewer_dialog}` (2) | `unit/test_concerns_deep_audit_v629.py:263`, `unit/test_v642_hardening.py:232,242,243` |
| `resources.lib.{endpoints.tmdb,indexers.otaku,ui.megacloud_extractor}` | `client.get` (3) | `unit/test_mapping_db_integration.py:631,653`, `unit/test_megacloud.py:129` |

---

## 5. `WatchlistPlayer` & `WindowXML` Direct `self.*` State Contracts

Tests in [`tests/unit/`](../tests/unit/test_windowxml_event_dispatch.py) and [`tests/e2e_v630/`](../tests/e2e_v630/suite_cr.py) frequently construct `WatchlistPlayer` or `WindowXMLDialog` subclasses via `cls.__new__(cls)` or lightweight constructors and then **directly write/read internal `self.*` attributes**. Renaming or removing any attribute below breaks existing unit or E2E assertions.

### 5.1 `WatchlistPlayer` `self.*` Attributes (61 Distinct Attributes Across `tests/unit/` & `tests/e2e_v630/`)

| Responsibility Group | Direct Write (`W`) & Read (`R`) Attributes (Count) | Key Test Files |
|---|---|---|
| **Identity & Media Context (9)** | `mal_id` (W:32), `episode` (W:31), `episodes` (W:12), `media_type` (W:11), `path` (W:13, R:2), `item_path` (W:1), `context` (W:3), `type` (W:2), `provider` (W:2) | `e2e_v630/suite_sp.py:114-117`, `unit/test_all_settings_outcomes.py:1021-1043`, `unit/test_concerns_remediations_v625.py:305-336`, `unit/test_log_audit_fixes.py:211-212` |
| **Timeline & Lifecycle Flags (10)** | `total_time` (W:27), `current_time` (W:13), `_playback_stopped` (W:8, R:5), `_playback_ended` (W:3, R:1), `_user_stopped_or_errored` (W:3), `_failover_triggered` (W:2, R:1), `updated` (W:2), `_watchlist_update` (W:1), `stillwatching_count` (W:1), `_skip_done_event` (W:1, R:1) | `e2e_v630/suite_cr.py:1618-1632`, `unit/test_chapter_and_window_cleanup.py:107-114`, `unit/test_concerns_deep_audit_v629.py:202-206`, `unit/test_kodi22_piers_integrations.py:183-185`, `unit/test_v640_features.py:144` |
| **Skip Intervals, Chapters & Offsets (22)** | `skipintro_aniskip` (W:10, R:10), `skipoutro_aniskip` (W:9, R:7), `skipintro_start` (W:4, R:9), `skipintro_end` (W:4, R:9), `skipoutro_start` (W:2, R:7), `skipoutro_end` (W:1, R:5), `ffprobe_chapters` (W:10, R:2), `skipintro_aniskip_enable` (W:9, R:1), `skipoutro_aniskip_enable` (W:8, R:1), `skipintro_offset` (W:7, R:3), `skipoutro_offset` (W:6, R:2), `_skip_processed` (W:4), `skipintro_from_chapters` (W:1, R:3), `skipoutro_from_chapters` (R:1), `animeskip_enable` (W:2, R:1), `animeskip_apikey` (W:2), `skipintro_animeskip_enable` (W:1), `skipoutro_animeskip_enable` (W:1), `skipintro_introdb_enable` (W:1), `skipoutro_introdb_enable` (W:1), `introdb_enable` (R:1), `skipintro_aniskip_auto` (W:1, R:1), `skipoutro_aniskip_auto` (R:1), `_skipintro_source` (W:1), `_skipoutro_source` (W:1) | `e2e_v630/suite_cr.py:1619-1645`, `unit/test_animeskip.py:75-144`, `unit/test_chapter_extractor.py:348-377`, `unit/test_kodi_21_22_dual_compat.py:316-336`, `unit/test_introdb.py:173-174`, `unit/test_v640_features.py:284-288` |
| **Audio, Subtitles, Delay & Series Overrides (17)** | `series_override` (W:5), `preferred_audio` (W:3, R:2), `preferred_subtitle_setting` (W:3, R:2), `preferred_subtitle_keyword` (W:2, R:1), `preferred_subtitle_type` (W:2), `audio_lang` (W:2, R:2), `sub_lang` (W:2), `subtitles_enable` (W:2), `_initial_kodi_sub_delay_ms` (W:2), `_series_sub_override` (W:2), `_series_sub_mode_override` (W:2), `_series_audio_override` (W:1), `_audio_stream` (R:2), `_subtitle_stream` (R:2), `setSubtitleStream` (W:1, R:1), `setAudioStream` (W:1), `showSubtitles` (W:1) | `e2e_v630/suite_cr.py:1603-1608`, `unit/test_subtitle_service_and_auto_download.py:444-465`, `unit/test_subtitle_timing_and_delay_persistence.py:367,436`, `unit/test_v642_hardening.py:85-91`, `unit/test_log_audit_fixes.py:310,334,372-373` |

*(Note: Several tests in `unit/test_chapter_extractor.py:347-355`, `unit/test_debrid_and_playback_m1c.py:165-172`, `unit/test_kodi_21_22_dual_compat.py:316-331`, `unit/test_standards_resilience.py:121-143`, and `unit/test_subsystem_hardening_v597.py:161` assign a `WatchlistPlayer()` instance to a local variable named `player`, shadowing the imported module name `player`.)*

### 5.2 `WindowXML` / Dialog Subclass `self.*` Attributes (56 Distinct Attributes Across `tests/unit/` & `tests/e2e_v630/`)

| Window Family / Subclass | Direct Write (`W`) & Read (`R`) Attributes | Exact `tests/` Sites |
|---|---|---|
| **Common Lifecycle (`BaseWindow` / `WindowXMLDialog`)** | `close` (W:14, R:14), `closed` (W:5, R:4), `_win_closed` (R:8), `getControl` (W:2, R:3), `getFocusId` (W:2), `_controls` (R:1), `setProperty` (W:1), `canceled` (W:1, R:2), `abort` (W:1, R:2), `actionArgs` (R:1), `item_information` (W:1) | `e2e_v630/suite_sp.py:169,175,295,301,328`, `unit/test_c34_c35_regressions.py:308,333,344`, `unit/test_kodi_21_22_dual_compat.py:469-517`, `unit/test_windowxml_event_dispatch.py:199,206,272` |
| **`SourceSelect` & `Resolver`** | `display_list` (W:7, R:20), `displayed_sources` (W:4), `position` (W:4), `resolve_item` (W:2, R:4), `return_data` (W:4, R:4), `params` (W:5), `image` (W:3), `source_select_close` (W:3), `sources` (W:2, R:1), `media_type` (W:1, R:2), `episode` (W:2), `source_select` (W:2), `stream_link` (W:1, R:1), `silent` (R:1), `mal_id` (W:1), `pack_select` (W:1), `play` (W:1), `context` (W:1), `prefetch_play_link` (W:1), `resolve_source` (W:1), `resolvers` (W:1) | `unit/test_all_settings_outcomes.py:1008-1015`, `unit/test_atomic_and_security.py:101-131`, `unit/test_anime_studio_resources.py:140-169`, `unit/test_resilience_and_ui.py:141-153`, `unit/test_windowxml_event_dispatch.py:123-155` |
| **`MenuOrderDialog`, `ClearCacheDialog`, `SeriesProfileDialog`, `SettingsBackupDialog`** | `ordered_ids` (R:30), `list_control` (W:1, R:26), `enabled_set` (R:15), `modified` (R:2), `menu_key` (R:1), `selected` (W:2, R:6), `values` (R:10), `_items_meta` (W:1, R:4), `header` (R:2), `mode` (R:2) | `unit/test_menu_order.py:206-263`, `unit/test_clear_cache_dialog.py:72-119`, `unit/test_release_group_pinning.py:309-326`, `unit/test_settings_manager.py:392-402` |
| **`PlayingNext`, `SkipIntro`, `SkipOutro`, `StillWatchingXML`, `WatchlistFlavorAuth`, `DownloadManager`, `Anichart`** | `actioned` (W:3, R:5), `authorized` (W:1, R:4), `_idle_thread` (R:4), `idle_timeout` (R:1), `player` (W:4, R:1), `duration` (W:1, R:1), `total_time` (W:2), `default_action` (W:1), `playing_file` (W:1), `skipintro_end_skip_time` (R:2), `skipintro_aniskip` (R:1), `downloads` (W:2), `anime_items` (W:1), `anime_path` (W:1) | `e2e_v630/suite_sp.py:186,333`, `unit/test_c34_c35_regressions.py:291,309,345`, `unit/test_subsystem_hardening_v597.py:183-190`, `unit/test_stability_fixes.py:91-105`, `unit/test_windowxml_event_dispatch.py:169-269` |

---

## 6. Binding, Aliasing & State-Isolation Contracts

### 6.1 Module-Attribute vs. `from ... import` Binding Traps (AST-Verified)

1. **`control` is NEVER direct-imported by symbol across all 4 add-ons (`0` files).** Every production consumer imports `from resources.lib.ui import control` and accesses `control.<fn>()` dynamically. Refactoring any file to `from resources.lib.ui.control import getBool` breaks `patch('resources.lib.ui.control.getBool')` (`92` test sites).
2. **Import-time callable aliases inside `control.py`:**
   - `pathExists = xbmcvfs.exists` (`L455`), `execute = xbmc.executebuiltin` (`L638`), `sleep = xbmc.sleep` (`L643`), and `safe_json = _otaku_safe_json.safe_json` (`L2705`). Patching `xbmc.executebuiltin` or `xbmc.sleep` does **not** intercept `control.execute()` or `control.sleep()` — tests must patch `resources.lib.ui.control.{execute,sleep,pathExists,safe_json}`.
3. **Import-time singleton aliases across modules:**
   - [`ui/database.py:310`](../resources/lib/ui/database.py): `_window = control.homeWindow` — verified by identity assertion `self.assertIs(database._window, control.homeWindow)` in [`tests/unit/test_cpython_invoker_lifecycle.py:48`](../tests/unit/test_cpython_invoker_lifecycle.py). Replacing `control.homeWindow` with a brand-new object leaves `database._window` bound to the original proxy; mutate or patch methods on the existing proxy instead.
   - [`ui/player.py:30-31`](../resources/lib/ui/player.py): `playList = control.playList` and `player = xbmc.Player`. Because `player.playList` binds at import time, tests patch `resources.lib.ui.player.playList.{add,size,getposition}` (`12` hits) rather than replacing `control.playList`.
4. **Module-level `from ... import` sites in production code (must be patched at the consumer module):**
   - [`windows/source_select.py:6`](../resources/lib/windows/source_select.py): `from resources.lib.windows.resolver import Resolver` (patched as `resources.lib.windows.source_select.Resolver` in `test_chapter_and_window_cleanup.py:146` & `test_concerns_remediations_v625.py:109`).
   - [`ui/database_sync.py:17`](../resources/lib/ui/database_sync.py): `from resources.lib.ui.database import SQL` (patched as `resources.lib.ui.database_sync.SQL` in `test_subsystem_hardening_v597.py:130`).
   - Function-scoped `from ... import` sites (re-resolved dynamically on each call, so patching the defining module still works): `routes/playback.py:41,139,192`, `routes/tools.py:1453`, `endpoints/anilist.py:135`, `windows/resolver.py:750`, `ui/player.py:1618`, `WatchlistFlavor/*.py`, and `kanso_service/daemon.py:130,177`.

### 6.2 `reuselanguageinvoker` Proxy & Session Lifecycle (`default.py` + `control.py`)

All 3 executable add-on manifests ship `<reuselanguageinvoker>false</reuselanguageinvoker>` by default, and users can opt into `<reuselanguageinvoker>true</reuselanguageinvoker>` via Tools → `toggleLanguageInvoker`. When reuse is enabled, Python module globals persist across Kodi directory clicks inside the shared CPython interpreter. [`default.py:25-96`](../default.py) brackets every route invocation with:

1. **Entry (`default.py:27` -> [`control.init_session()`](../resources/lib/ui/control.py#L1676-L1685)):**
   - Resets `_directory_ended = False`.
   - Calls `_sync_service_settings_epoch()` and `_sync_subtitle_settings_epoch(force_stat=True)` to invalidate stale cross-addon settings caches.
   - Refreshes `HANDLE = int(sys.argv[1])` (fallback `0`).
2. **Exit (`default.py:95-96` `finally:` -> [`control.cleanup()`](../resources/lib/ui/control.py#L1840-L1857)):**
   - Calls `end_directory(succeeded=True, cacheToDisc=False)` and resets `_directory_ended = False`.
   - Calls `clearSettingsCache()` (`_settings_cache.clear()`).
   - Calls `database.close_all_connections()` (closes thread-local WAL SQLite handles).
   - Calls [`control.release_kodi_proxies()`](../resources/lib/ui/control.py#L1831-L1837), invoking `.cleanup()` (`_cached = None` / `_dialog = None`) on all **12** module-level Kodi SWIG proxies:
     `progressDialog`, `homeWindow`, `playerWindow`, `playList`, `ADDON`, `CONTEXT_ADDON`, `SERVICE_ADDON`, `SUBTITLE_ADDON`, `settings`, `service_settings`, `subtitle_settings`, `monitor`.
   - Calls `BaseWindow.cleanup_all()` and `clean_memory()`.

### 6.3 Test Harness Teardown & Hermetic Isolation (`tests/conftest.py` & `tests/kodi_profile.py`)

| Harness Component | Location | Isolation / Teardown Behavior |
|---|---|---|
| **Hermetic Socket Guard** | [`tests/conftest.py:39-66`](../tests/conftest.py) | Replaces `socket.socket.connect` and `connect_ex` to close the socket and raise `ConnectionRefusedError` on any unmocked network attempt unless `KANSO_LIVE_AUDIT=1`. |
| **Temporary Sandbox & `info.db`** | [`tests/conftest.py:69-93`](../tests/conftest.py) | Creates `TEST_SANDBOX_ROOT` via `tempfile.mkdtemp(prefix='otaku_test_')` with `atexit.register(shutil.rmtree, ...)` and seeds `profile_otaku/info.db` with 13 service rows. |
| **Kodi Module Injection** | [`tests/conftest.py:1246-1277`](../tests/conftest.py) | Injects `mock_xbmc`, `mock_xbmcaddon`, `mock_xbmcgui`, `mock_xbmcvfs`, `mock_xbmcplugin` into `sys.modules`, plus fallback stubs for `bs4`, `pyqrcode`, and `inputstreamhelper` if absent, and aliases `conftest` / `tests.conftest`. |
| **`_reset_transient_connectivity_gate` (`autouse=True`)** | [`tests/conftest.py:1334-1349`](../tests/conftest.py) | Runs before and after **every** pytest test: clears `kanso.dns_gate_until`, `kanso.memory_pressure`, and `kanso.memory_concurrency_limit` from `_window_props`, and invokes `client.clear_connectivity_gate()` if `resources.lib.ui.client` is imported. |
| **Opt-In Pytest Fixtures** | [`tests/conftest.py:1301-1333`](../tests/conftest.py) | `kodi_profile` (parametrized `['21', '22']`, `strict_skin_controls=True`), `kodi22_strict`, `isolated_window_props` (snapshots/restores `_window_props`), `reset_kodi_settings` (`reset_settings_to_defaults` -> `restore_fixture_settings`). |
| **`KodiProfile` Context/Decorator Stack** | [`tests/kodi_profile.py:537-732`](../tests/kodi_profile.py) | Protected by `_PROFILE_LOCK` (`threading.RLock`) and nested `_profile_stack`. Saves/restores `mock_xbmc.{InfoTagVideo,Actor,Player,getDevicePowerStatus,getCecAdapterNames,VideoStreamDetail}`, `mock_xbmcgui.{ListItem,ControlVideoWindow}`, `control.kodi_version` (`21.3` vs `22.0`), and `conftest._current_kodi_profile` on `__enter__`/`__exit__`. Enforces `strict_settings` against all 3 `settings.xml` files (`plugin` + `service` + `subtitles`) and `strict_skin_controls` against all `1080i/*.xml` control IDs. |
