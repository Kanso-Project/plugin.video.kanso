# plugin.video.kanso Multi-Agent `/teamwork` Operating Manual (`docs/teamwork/README.md`)

Authoritative coordination protocol, role charters, workspace isolation rules, and quality gates for executing multi-wave **plugin.video.kanso** sprints via `/teamwork`.

> **Current Quad-Addon Baseline (`v6.11.0`):** `plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51` · `SCHEMA_VERSION = '1.0.17'` · `522` settings (`431` plugin + `62` service + `29` subtitle across 3 `settings.xml` files) · `172` source files · `10` AST-enforced `kanso_service` leaves · `43` skin XMLs · `1,412` pytest main tests (`1,485` AST defs) + `140` E2E tests · `78.07%` live function coverage against the `--fail-below 95` gate.

---

## 1. Golden Environmental Invariant (Non-Negotiable)

> [!CAUTION]
> **live Kodi test device (`$KANSO_LOG_HOST`) is a live end-user production media center.**
> - **STRICTLY READ-ONLY LOG REVIEW ONLY** (`http://<device-ip>:8081/tail?offset=<N>` HTTP GET or offline `--input` fixture via `../development.kanso/scripts/audit_onn_logs.py` — zero subprocess SSH/ADB).
> - **NEVER** push files, sideload zips, edit files in place, trigger `UpdateAddonRepos`, manipulate `Addons33.db`, or issue remote control commands to `<device-ip>`.
> - **Local Headless Flatpak Kodi 21 & 22 (`scripts/test_kodi_installs.py`)** is the **ONLY** runtime test bed for quad-addon installation, UI rendering, and E2E playback verification.

---

## 2. Swarm Roster & Role Charters

| Roster Name | Role Title | Primary Ownership | Workspace Mode |
|---|---|---|---|
| `coordinator` | Lead Architect & Release Integrator | Wave scheduling, cross-worker merge integration, 3-file `settings.xml` + `strings.po` schema lock, `scripts/verify_all.py --fail-below 95`, 4-addon headless Kodi 21/22 E2E (`scripts/test_kodi_installs.py`), local `--no-gpg-sign` staging (**no push until approval**) | `inherit` |
| `foundation-qa` | Diagnostics & QA Foundation Engineer | Read-only ONN telemetry audit (`../development.kanso/scripts/audit_onn_logs.py`), `docs/CONCERNS.md` triage (`C-06`, `C-11`, `C-14`, `C-34`–`C-38`), AST/lint/doc guardrails (`tests/lint/`), fast QA runner (`scripts/qa_fast.py`), repo hygiene | `share` |
| `hardening-parity` | Codebase Hardening & Quad-Addon Parity Engineer | Asset hygiene (`scripts/optimize_addon_assets.py` + staged `oxipng`), SQLite WAL / `?mode=ro` URI parity, dual Kodi 21/22 SWIG & modal disposal sweeps, `service.kanso` / `kanso_service` leaf isolation, CI/release packaging parity (4 ZIPs), abort-safe `waitForAbort` & `sanitize_log` | `share` |
| `core-infra` | Core Infrastructure & Schema Engineer | `SyncDatabase` migrations (`SCHEMA_VERSION = '1.0.17'`, unconditional `_ensure_column_migrations()`), self-contained `kanso_service` 10 leaf modules (`migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`), `control.py` 3-way settings proxy & cross-addon cache epochs | `share` |
| `feature-workers` | Parallel Feature Engineers | Feature work packages across `plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, and `context.kanso` with minimum 2:1 negative/edge-to-happy test quota | `share` |
| `e2e-track` | Parallel Opaque-Box E2E Track | Requirement-driven Tier 1–4 E2E regression suites (`tests/e2e_v630/suite_*.py` via `scripts/e2e_v630_suite.py`, `140` E2E tests) | `share` |
| `qa-verifier` | Independent Code Reviewer & E2E QA Auditor | Executes 5-stage `REVIEW_PROCESS.md` audit, anti-placeholder test verification (`test_suite_quality.py`), `scripts/verify_all.py --fail-below 95`, and 4-addon headless Kodi 21/22 E2E signoff | `inherit` |

---

## 3. Shared File Locking & Merge Protocol

To prevent merge conflicts across concurrent workers:
1. **3-File `settings.xml` (`plugin`, `service`, `subtitles`) & `strings.po`**:
   - Workers propose new setting IDs across the 3 `settings.xml` manifests (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`; `522` settings total) and unused string IDs strictly within Kodi's **`#30000`–`#30999`** add-on range (`#31000+` is reserved for skins and rejected by `test_settings_schema_and_code_references.py`), validating immediately with `python3 -m pytest tests/unit/test_settings_schema_and_code_references.py tests/unit/test_clean_settings.py tests/unit/test_all_settings_outcomes.py tests/unit/test_service_addon_split.py tests/unit/test_subtitle_settings_split.py -v`.
2. **`service.kanso` & `kanso_service` Leaf Isolation**:
   - All **10** leaf modules under `service.kanso/resources/lib/kanso_service/` (`migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`) must maintain **zero** imports from `plugin.video.kanso` (`resources.*`) and **zero** 3rd-party `script.module.*` imports, and both `service.kanso/addon.xml` and `service.subtitles.kanso/addon.xml` must maintain zero intra-Otaku `<requires>` dependencies (enforced by `test_kanso_service_leaf_modules_zero_plugin_imports` and `test_zero_circular_addon_dependencies` in `tests/lint/test_ast_integrity.py`).
3. **`resources/lib/ui/database.py` & `resources/lib/ui/database_sync.py`**:
   - Core schema additions (`SCHEMA_VERSION = '1.0.17'`, idempotent `_create_all_tables()` + unconditional `_ensure_column_migrations()` via `PRAGMA table_info`) land in the core infrastructure wave before dependent feature waves build on top of the updated schema.
4. **Quota & In-Session Fallback**:
   - If spawning `/teamwork` sub-sessions hits `429 RESOURCE_EXHAUSTED` or the user asks for in-session execution, execute all remaining synthesis, Stage 3 adversarial checks, and verification gates directly in the main session without sub-sessions.
5. **`AGENTS.md` Context Budget (`< 22,000` bytes)**:
   - Route `AGENTS.md` edits through `coordinator` (or a dedicated documentation worker), immediately running `python3 -m pytest tests/lint/test_docs_and_customizations.py -v` to verify the byte count stays strictly `< 22,000` bytes and all relative Markdown links resolve.
6. **Git Commit Invariant**:
   - Every commit across all workers must pass `--no-gpg-sign` (`git commit --no-gpg-sign -m "..."`), and commits/tags are staged locally only — never pushed until final user approval.

---

## 4. Directory Index (`docs/teamwork/`)

- [SPRINT_BOARD.md](SPRINT_BOARD.md): Living `v6.11.0` quad-addon baseline status and archived completed `v6.3.0` sprint ledger.
- [REVIEW_PROCESS.md](REVIEW_PROCESS.md): 5-stage structured code review checklist enforced before any task moves to `DONE`.
- [TESTING_PROCESS.md](TESTING_PROCESS.md): 4-tier QA verification pipeline (local pytest/lint -> `verify_all.py --fail-below 95` -> 4-addon headless Kodi 21/22 E2E -> post-release passive read-only `<device-ip>` log audit).
- [templates/SPRINT_CYCLE_TEMPLATE.md](templates/SPRINT_CYCLE_TEMPLATE.md): Reusable template for future sprint cycles.
- [templates/ADR_TEMPLATE.md](templates/ADR_TEMPLATE.md): Architecture Decision Record template.
- [sprints/v6.3.0/SPRINT_CHARTER.md](sprints/v6.3.0/SPRINT_CHARTER.md): Archived charter, scope, and architectural boundaries for completed sprint `v6.3.0`.
- [sprints/v6.3.0/TASKS.md](sprints/v6.3.0/TASKS.md): Archived file-level implementation checklist and test mapping for `v6.3.0`.
- [sprints/v6.3.0/QA_SIGNOFF.md](sprints/v6.3.0/QA_SIGNOFF.md): Archived pre-release verification ledger and signoff checklist for `v6.3.0`.
