# plugin.video.kanso 4-Tier Testing & QA Process (`docs/teamwork/TESTING_PROCESS.md`)

Defines the mandatory 4-tier verification pipeline for the **plugin.video.kanso Quad-Addon Suite (`v6.11.0`)** (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`), enforcing strict separation between the local headless Kodi 21/22 E2E test bed and passive read-only live Kodi test device (`$KANSO_LOG_HOST`) telemetry review.

---

## Tier 1: Real-Time Local Developer & Worker QA (During Authoring)
Executed continuously by each worker before marking any task complete:
1. **Fast Incremental QA Runner & Pre-Commit Hook:**
   ```bash
   python3 scripts/qa_fast.py
   ```
   (Delegates to `scripts/verify_all.py --fast` using the default `--runner pytest` engine: runs `ruff`, `compileall`, AST/quality/doc linters, and targeted tests via `.pre-commit-config.yaml` semantics.)
2. **Minimum 2:1 Negative/Edge-to-Happy Test Quota (Mandatory for `NF-*`):**
   - Every new feature work package must include at least two negative/edge tests per happy-path test (e.g., `.bak` corruption rollback, HTTP 429 `Retry-After` max-attempt pruning, dialog cancellation safety, `episode_offset` scrobble isolation, ASS `{...}` SDH preservation) verified under strict project warnings:
   ```bash
   python3 -W default -W error::DeprecationWarning:resources -W error::ResourceWarning:resources \
     -m pytest tests/unit/<target_test_file>.py -v
   ```
3. **Mechanical Lint & Drift Guardrails:**
   ```bash
   python3 -m pytest \
     tests/lint/test_ast_integrity.py \
     tests/lint/test_suite_quality.py \
     tests/lint/test_docs_and_customizations.py \
     tests/lint/test_function_coverage.py -v
   ```
4. **3-File Settings Schema, Split-Addon Contracts & Orphan Pruner Verification (whenever touching any `settings.xml` or `strings.po`):**
   ```bash
   python3 -m pytest \
     tests/unit/test_settings_schema_and_code_references.py \
     tests/unit/test_clean_settings.py \
     tests/unit/test_all_settings_outcomes.py \
     tests/unit/test_service_addon_split.py \
     tests/unit/test_subtitle_settings_split.py -v
   ```

---

## Tier 2: Unified Multi-Silo Pre-Flight Gate (`scripts/verify_all.py`)
Executed at the end of every wave and identically inside GitHub Actions CI (`ci.yml`, `release.yml`) and `scripts/release_addon.py` (enforcing `--fail-below 95` by default alongside the standalone opaque-box E2E runner):
```bash
python3 scripts/verify_all.py --fail-below 95 --json <scratch>/verify_report.json
python3 scripts/e2e_v630_suite.py
```
- **Silo 1 (`ruff`)**: `ruff check --select E9,F63,F7,F82,F811,F405,F541` across all **6 target directories**: `plugin.video.kanso`, `context.kanso`, `service.subtitles.kanso`, `service.kanso`, `tests`, `scripts`.
- **Silo 2 (`compileall`)**: Bytecode syntax validation across all **6 target directories**.
- **Silo 3 & 4 (`unittest+cov` single-pass PEP 669 on Python 3.12+; split suite + coverage on 3.11)**: Full offline suite via `--runner pytest` default (`--runner unittest` fallback) covering **`1,412` pytest main tests** (`1,485` AST defs across `129` test files) + **`140` E2E tests** via `scripts/e2e_v630_suite.py` with `-W error::DeprecationWarning:resources -W error::ResourceWarning:resources`, and `scripts/audit_function_coverage.py --fail-below 95` enforcing **100% module coverage** (`172` source files) and **`>= 65.0%` function coverage** (live `v6.11.0` baseline: **`78.07%`**).

---

## Tier 3: Local Headless Flatpak Kodi 21.3 (Omega) & Kodi 22.0-RC2 (Piers) E2E Harness
The **ONLY** runtime test environment for installing quad-addon builds, testing C++ settings deserialization across all 3 `settings.xml` manifests, rendering WindowXML dialogs, and verifying playback:
```bash
python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic
```
Verifies all 15 runtime E2E gates inside real isolated Kodi 21 and Kodi 22 Flatpak instances under `xvfb-run`:
1. **Quad-addon installation & manifest registration** (`plugin.video.kanso`, `service.kanso`, `context.kanso`, `service.subtitles.kanso`), including `Addons.GetAddonDetails` validation for both `plugin.video.kanso` and `service.kanso` plus `xbmc.subtitle.module` registration and default TV/movie binding for `service.subtitles.kanso`.
2. **C++ `CAddonSettings` deserialization** & Flatpak external + inside-Kodi `/probe_settings` verification across all **`522` declared settings** (`431` plugin + `62` service + `29` subtitle across 3 `settings.xml` files) with `0` `Invalid setting type` errors.
3. Core directory navigation across all 10 primary menus (`tools_menu` = 12 items).
4. Modal `WindowXML` lifecycle across **10** custom dialogs (including `diagnostics_hub.xml`) with `0` focus or SWIG director leaks.
5. Browser backends (`OtakuBrowser`, `MalBrowser`, `AniListBrowser`) & search.
6. Episode listing, filler/recap badges, and `InfoTagVideo` population.
7. Spoiler shield image masking.
8. Metadata indexers (`Simkl`, `AniZip`, `Jikan`, `Kitsu`, `Otaku`).
9. Setting-effect verification on rendered `ListItem` output across plugin/service/subtitle profiles.
10. Reviews, Watchlist Drift Auditor, Series Override Profile, and System Health routes.
11. `service.kanso` (`service.py` / `kanso_service.daemon`) startup (`clean_settings`, `SyncDatabase._migrate_database()` at `SCHEMA_VERSION = '1.0.17'`, `mappings.db` integrity check, Web-PDB port/stop-on-disable guard).
12. `context.kanso` & `service.subtitles.kanso` companion route execution.
13. `VideoPlayer` playback with chapter population and VFS-registered subtitles.
14. Clean `< 10s` `Application.Quit` teardown (verifying abort-responsive `waitForAbort` loops).
15. Zero-tolerance `kodi.log` audit (`0` Python tracebacks, `0` deprecations, `0` resource warnings, `0` `Invalid setting type`, `0` SWIG leaks, `0` skin errors).

---

## Tier 4: Post-Release Passive Read-Only live Kodi test device (`$KANSO_LOG_HOST`) Telemetry Review (`Two-Stage Graduation`)
Code fixes graduate through **two distinct verification stages**:
1. **`FIXED_VERIFIED_LOCAL_E2E`**: Passed all Tier 1–3 gates including `scripts/verify_all.py --fail-below 95`, `scripts/e2e_v630_suite.py`, and `scripts/test_kodi_installs.py --versions 21 22 --mode hermetic`.
2. **`PRODUCTION_CONFIRMED`**: Executed **after** GitHub Actions publishes all 4 add-ons to `https://kanso-project.github.io/` and the user updates `<device-ip>` via Kodi's standard repository update cycle:
```bash
python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md
```
- Reads `http://<device-ip>:8081/tail?offset=<Next review offset>` strictly read-only (with optional `--metrics-out` longitudinal JSONL rollup).
- Audits real-world playback, Zero-Wait transitions, canonical concerns (`C-06`, `C-11`, `C-14`, `C-34`–`C-38`), quad-addon version telemetry, and watchlist syncs.
- Updates `docs/CONCERNS.md` review cursor and graduates `FIXED_VERIFIED_LOCAL_E2E` concerns to `PRODUCTION_CONFIRMED` / Resolved.
