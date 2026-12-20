---
name: kanso-onn-log-review
description: >-
  Strictly read-only telemetry audit workflow for live Kodi test device (`$KANSO_LOG_HOST`) via
  ../development.kanso/scripts/audit_onn_logs.py, canonical concern taxonomy (C-06, C-11, C-14,
  C-34..C-38), quad-addon version tracking (incl. service.kanso),
  two-stage concern graduation (FIXED_VERIFIED_LOCAL_E2E -> PRODUCTION_CONFIRMED),
  and local headless Kodi 21/22 verification across all 522 settings.
---

# plugin.video.kanso Read-Only ONN Log Review & Local Kodi 21/22 Verification

> [!CAUTION]
> **live Kodi test device (`$KANSO_LOG_HOST`) IS STRICTLY READ-ONLY PRODUCTION TELEMETRY.**
> **NEVER** push files via ADB, sideload builds, edit configs/databases in place, trigger `UpdateAddonRepos`, or restart `<device-ip>`. It receives updates exclusively through the standard Kodi CDN repository (`https://kanso-project.github.io/`). Execute all runtime/install tests in the local headless Flatpak Kodi 21/22 harness.

## 1. Primary Read-Only Log Audit (`../development.kanso/scripts/audit_onn_logs.py`)
Run from `<workspace-root>/plugin.video.kanso/`:
```bash
python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md --json <scratch>/onn_audit.json
```
- Reads primary timestamp cursor `Last line reviewed` (durable across Kodi shutdowns/log rotation) plus same-session fast-path `Next review offset` & `Log session started` from `docs/CONCERNS.md`, issuing **only** an HTTP `GET http://<device-ip>:8081/tail?offset=<N>` (timeout 10s; zero SSH/ADB subprocesses).
- For offline testing against captured fixtures:
  ```bash
  python3 ../development.kanso/scripts/audit_onn_logs.py --input tests/fixtures/onn_kodi_log_sample.txt --offset 0 --json -
  ```
- Always update `Last line reviewed` to `last_timestamp` after each review (and update `Log session started` / `Next review offset` to `next_offset` whenever `rotated` is true or `Log session started` changed).
- **Quad-Addon Version Tracking**: Track all 4 add-ons in `docs/CONCERNS.md` review headers and `_OTAKU_ADDON_IDS` stack attribution: `plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, and `context.kanso`.

## 2. Canonical Concern Taxonomy (`C-06`, `C-11`, `C-14`, `C-34`–`C-38`)
Keep concern IDs strictly separated and aligned with `CONCERN_PATTERNS` in `../development.kanso/scripts/audit_onn_logs.py` (enforced by `tests/lint/test_docs_and_customizations.py`):
- **`C-06`**: `CHANGE_LOG` / `SOLVER_INST` missing `exit_code()` / `GetDirectory - Error getting plugin://`.
- **`C-11`**: `OpenStream - Unable to create subtitle parser` (Kodi 22 WebVTT/ASS VFS / cue failures).
- **`C-14`**: External Premiumize CDN (`energycdn.com`) transient CURL-56 resets (`CCurlFile::CReadState::FillBuffer Failed: Failure when receiving data from the peer(56)`). **Never** conflate `C-14` with subtitle parser (`C-11`) or studio logo collisions (`CR-01`).
- **`C-34`**: Zero-Wait background `resolve_silent()` failing to prune dead lead candidates.
- **`C-35`**: `WatchlistFlavorAuth` modal (`wlf_auth_*`) missing `try...finally` disposal or screensaver idle timeout (`window 12600`).
- **`C-36`**: `EXCEPTION: Invalid setting type` / `Invalid setting ... for ...` (Kodi 22 strict `CAddonSettings` schema mismatch or unreferenced setting key literal).
- **`C-37`**: 32-bit Android ARM native OOM (`malloc(...) failed` / `std::bad_alloc` / `APP CRASH(NATIVE)`) and `service.py` `didn't stop in 5 seconds` invoker teardown kills.
- **`C-38`**: `GetDirectory - Error getting plugin://plugin.video.kanso` / `CGUIMediaWindow::GetDirectory(...kanso.rpdev)` directory-load errors (e.g., post-update `trending_tv_show`/`tv_shows`).

## 3. Local Headless Kodi 21 & 22 E2E Verification (`scripts/test_kodi_installs.py`)
Verify all fixes strictly in local Flatpak Kodi 21 (`21.3-Omega`) & Kodi 22 (`22.0-RC2`):
```bash
python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic
```
Audit the local E2E output for all **4 add-ons** enabled (`plugin.video.kanso`, `service.kanso`, `context.kanso`, `service.subtitles.kanso`), `10/10` menus (`tools_menu` = 12 items), `10/10` modals (incl. `diagnostics_hub.xml`), all **`522` settings across 3 `settings.xml` files** (`431` plugin + `62` service + `29` subtitle), `Mock/Chapters` playback, clean shutdown `< 20s`, and `clean_audit=True` (`0` tracebacks / `Invalid setting type` / SWIG leaks).

## 4. Two-Stage Concern Graduation & Release
1. **`FIXED_VERIFIED_LOCAL_E2E`**: Earned after regression tests + `python3 scripts/verify_all.py --fail-below 95` + `scripts/e2e_v630_suite.py` + `scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` pass locally.
2. **`PRODUCTION_CONFIRMED`**: Earned **only** after release via `scripts/release_addon.py` and passive read-only `../development.kanso/scripts/audit_onn_logs.py` observation once `<device-ip>` updates through Kodi's standard repository cycle.
3. Reference: [docs/CONCERNS.md](../../../docs/CONCERNS.md) and [docs/teamwork/TESTING_PROCESS.md](../../../docs/teamwork/TESTING_PROCESS.md).
