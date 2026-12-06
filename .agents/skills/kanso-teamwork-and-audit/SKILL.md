---
name: kanso-teamwork-and-audit
description: >-
  End-to-end plugin.video.kanso engineering lifecycle combining /plan, /teamwork (or
  in-session fallback on quota/request), Stage 3 Adversarial Claim-to-Code Closure,
  and /learn synthesis. Use when planning multi-wave sprints, auditing worker
  completion claims, or eliminating repo-wide documentation/linter drift.
---

# plugin.video.kanso Multi-Agent Execution, Adversarial Closure & `/learn` Cycle

Execute all operations inside `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso/`. Zero writes or mutating commands against `10.13.0.16`.

## 1. Execution Modes (`/teamwork` vs. In-Session Fallback)
1. Use `/plan` first to align read-only baselines (`docs/CONCERNS.md`, `docs/PLANS.md`, `docs/teamwork/SPRINT_BOARD.md`).
2. Execute waves strictly in dependency order with `scripts/verify_all.py --fail-below 65` + `scripts/e2e_v630_suite.py` between gates.
3. **In-Session Fallback Rule**: If spawning `/teamwork` sub-sessions encounters `429 RESOURCE_EXHAUSTED` or the user asks to run in the active session, complete the entire workflow in-session without spawning subagents.

## 2. Mandatory Stage 3 Adversarial Claim-to-Code Closure Audit
Never accept self-reported completion at face value before release or sign-off. Run an independent adversarial trace checking:
1. **Live Call-Site Wiring**: Confirm helpers are wired into production callers (e.g., `scrobble_retry_queue` replay inside `service.kanso` / `kanso_service.daemon`, `episode_offset` isolated to `MetaBrowser.get_sources()` away from `canonical_episode` scrobbling, `watchlist_drift_auditor` dry-run count + `yesno_dialog` gate).
2. **Column-Level Schema Idempotency**: Verify `SyncDatabase._create_all_tables()` (`SCHEMA_VERSION = '1.0.17'`) invokes `_ensure_column_migrations()` (`PRAGMA table_info`) unconditionally on startup regardless of `SCHEMA_VERSION` equality.
3. **3-File Settings, Route & Cross-Invoker Hydration Audit**: Confirm all `522` settings across the 3 `settings.xml` manifests (`431` plugin + `62` service + `29` subtitle) stay within `#30000`–`#30999`, route cleanly via `control._settings_target`, serialize/restore alongside `series_overrides`, every menu route resolves to a live `@Route`/`@multi_route` handler (no dead links like legacy `backup_settings`), and diagnostics hydrate cross-invoker state via `circuit_breaker.get_snapshot()` / `domains.get_failed_mirrors()`.
4. **Quad-Addon Dry-Run Release ZIP, `kanso_service` Leaf Isolation & Concern Taxonomy Check**:
   - Verify dry-run built ZIPs across **all 4 add-ons** (`plugin.video.kanso`, `service.kanso`, `context.kanso`, `service.subtitles.kanso`, matching staged `oxipng` via `scripts/optimize_addon_assets.py --apply` in `release.yml`) strip `tests/`, `docs/`, `teamwork/`, `__pycache__/`, and `scratch/` (plus `scripts/` in `context.kanso`) and contain `0` case collisions.
   - Verify **acyclic quad-addon manifests** (`test_zero_circular_addon_dependencies`) and **`kanso_service` leaf isolation** (`test_kanso_service_leaf_modules_zero_plugin_imports`: zero `resources.*` / 3rd-party imports across all **10** leaf modules: `migration.py`, `metrics.py`, `safe_json.py`, `connectivity.py`, `circuit_breaker.py`, `sqlite_pool.py`, `vfs.py`, `settings_proxy.py`, `http_client.py`, `sync.py`).
   - Verify `CONCERN_PATTERNS` (`C-06`, `C-11`, `C-14`, `C-34`–`C-38`) in `scripts/audit_onn_logs.py` match `docs/CONCERNS.md`.
5. **Negative/Edge Quota (2:1)**: Ensure every `NF-*` package has at least 2 negative/edge tests per happy-path test.

## 3. Post-Release `/learn` Synthesis Loop
1. Extract live ground truth first (all 4 `addon.xml` manifests, 3 `settings.xml` files, `strings.po`, `ALL_SERVICES`, `verify_all.py`, CI workflows, test output).
2. Encode newly discovered bugs or drift patterns directly into executable `tests/lint/` checks (`test_ast_integrity.py`, `test_docs_and_customizations.py`) rather than prose alone.
3. Sync docs (`AGENTS.md < 22,000` bytes, `docs/*.md`, `CHANGEREPORT.md`, `docs/teamwork/*`) and `.agents/skills/*/SKILL.md`.
4. Verify with `scripts/qa_fast.py`, `scripts/verify_all.py --fail-below 65 --verbose`, and `scripts/e2e_v630_suite.py`.

## 4. References
- Governance hub: [docs/teamwork/README.md](../../../docs/teamwork/README.md)
- Code review checklist: [docs/teamwork/REVIEW_PROCESS.md](../../../docs/teamwork/REVIEW_PROCESS.md)
- Phased roadmap: [docs/PLANS.md](../../../docs/PLANS.md)
