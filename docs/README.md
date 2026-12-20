# plugin.video.kanso Documentation & Agentic Knowledge Hub

Central index of user guides, architecture specifications, schema/route/algorithm references, testing standards, automation specs, and project skills across the **quad-addon** suite (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, and `context.kanso v1.0.51`).

---

## 1. Quick Task-to-Document Lookup (For Developers & LLM Agents)

| When You Are Working On... | Read This First |
|---|---|
| **Engineering rules, Kodi 21/22 C++ invariants, or release policy** | [AGENTS.md](../AGENTS.md) |
| **Feature capabilities across all 4 add-ons or brainstorming** | [FEATURES.md](FEATURES.md) |
| **Cross-addon IPC (`Window(10000)`), settings split, skin widgets, TMDb Helper, Trakt, or external APIs** | [INTEGRATIONS.md](INTEGRATIONS.md) |
| **SQLite schemas (`malSync.db`, `cache.db`, `search.db`, `mappings.db`, `anime_metadata.db`, `info.db`, RO `MyVideos*.db`), properties, or `source` dicts** | [DATA_MODELS_AND_STATE.md](DATA_MODELS_AND_STATE.md) |
| **Adding/debugging `@Route` URLs, `context.kanso` 18 actions, `service.subtitles.kanso`, or 43 `1080i` `WindowXML` dialogs** | [ROUTING_AND_UI_MAP.md](ROUTING_AND_UI_MAP.md) |
| **Title scoring, 4-tier `sortSources` (Series Profile precedence & release groups), Zero-Wait failover, subtitle timing math, or `[CANON]`/`[FILLER]` skip logic** | [ALGORITHMS_AND_LOGIC.md](ALGORITHMS_AND_LOGIC.md) |
| **Torrent/hoster/embed scrapers (`pages/*.py`), extractors, FlareSolverr/WAF, `ConnectivityGate`, or 7 debrid/usenet providers** | [SCRAPERS_AND_EXTRACTORS.md](SCRAPERS_AND_EXTRACTORS.md) |
| **Writing/expanding unit, integration, lint, or E2E tests and checking coverage gaps** | [TESTS.md](TESTS.md) & [TESTING.md](TESTING.md) |
| **Auditing live live Kodi test device (`$KANSO_LOG_HOST`) production logs or checking open/resolved concerns** | [CONCERNS.md](CONCERNS.md) |
| **Auditing `WindowXML` controllers, `1080i` `<defaultcontrol>` focus, `ListItem`/`InfoTagVideo`/`setArt`, or RO `MyVideos*.db` access** | [KODI_SWIG_AND_UI_STANDARDS.md](KODI_SWIG_AND_UI_STANDARDS.md) |
| **Checking quad-addon transitive imports, `addon.xml` `<requires>` DAG, `sys.path` reach-backs, or direct outbound HTTP call sites** | [TRANSITIVE_IMPORT_MATRIX.md](TRANSITIVE_IMPORT_MATRIX.md) |
| **Looking up every symbol in `ui/control.py`, `ui/client.py`, `ui/player.py`, `routes/tools.py`, or `@Route` discovery mechanics** | [CORE_MODULE_SYMBOLS_AND_ROUTING.md](CORE_MODULE_SYMBOLS_AND_ROUTING.md) |
| **Checking `patch()`/`monkeypatch` targets, mutable globals, `WatchlistPlayer`/`WindowXML` `self.*` test contracts, or `conftest` teardown** | [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md) |
| **Tracking `audit_function_coverage.py` discovery, live quad-addon coverage baseline (`78.07%`), wrapper denominator math, or `test_suite_quality.py`** | [FUNCTION_COVERAGE_CONTINUITY_MATRIX.md](FUNCTION_COVERAGE_CONTINUITY_MATRIX.md) |
| **Mapping subsystems to 6-silo QA commands, AST/doc linter file couplings, 32-bit ARM memory guards, or `--fail-below 95` parity** | [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md) |

---

## 2. Complete Documentation Catalog

### Core Architecture & Deep-Dive Engineering References
| Document | Audience | Purpose |
|---|---|---|
| [AGENTS.md](../AGENTS.md) | LLM Agents & Devs | Authoritative engineering invariants (mechanically kept `< 19.5 KB` soft / `< 22 KB` hard cap for untruncated loading). |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Developers & LLMs | Quad-addon system architecture (`v6.11.0`), 10 `kanso_service` shared leaf modules, scraping/analytics/playback/subtitle pipelines, and SQLite split (`SCHEMA_VERSION = '1.0.17'`). |
| [DATA_MODELS_AND_STATE.md](DATA_MODELS_AND_STATE.md) | Developers & LLMs | Exact SQLite schemas (`malSync.db` + `v_watchlist_items`, `cache.db` + `debrid_cache` + `scraper_analytics_v2`, 8-table `search.db`, RO `mappings.db`, `anime_metadata.db`, `info.db`, `MyVideos*.db`), `Window(10000)` property contracts, and dict/JSON schemas. |
| [ROUTING_AND_UI_MAP.md](ROUTING_AND_UI_MAP.md) | Developers & LLMs | Complete `@Route` / `@multi_route` endpoint registry (incl. `diagnostics_hub/*`, `backup_settings`/`restore_settings`, `deeplink/*`), cleaned 12-item Tools Menu, `context.kanso` 18-action table, `service.subtitles.kanso`, and all 43 `1080i` `WindowXML` templates with Control IDs. |
| [ALGORITHMS_AND_LOGIC.md](ALGORITHMS_AND_LOGIC.md) | Developers & LLMs | Mathematical scoring formulas (`score_title_candidate`, Tier 0–3 relevance gate, Series Profile precedence & release-group tie-breaks), live-only `p50`/`p90` scraper analytics, Zero-Wait & 4-reason failover, subtitle timing math, and `[CANON]`/`[FILLER]` skip + `_ensure_otaku_playlist()` replacement. |
| [SCRAPERS_AND_EXTRACTORS.md](SCRAPERS_AND_EXTRACTORS.md) | Developers & LLMs | Per-provider scraper playbook (17 `pages/*.py` modules, real-time analytics hooks, AnimePahe `900s` mirror + `translate.goog` + FlareSolverr), 16 `embed_extractor.py` hosts, hydrated `AdaptiveCircuitBreaker`/`get_failed_mirrors()`, and 7 debrid/usenet providers (`NF-17`). |
| [KODI_SWIG_AND_UI_STANDARDS.md](KODI_SWIG_AND_UI_STANDARDS.md) | Developers & LLMs | AST-verified audit of all 21 `windows/*.py` controllers (incl. `DiagnosticsHubDialog`), all 43 `1080i/*.xml` `<defaultcontrol>` focus targets, `TextViewerXML` 60 KB fit, `ListItem(offscreen)` batching, `InfoTagVideo`/`setArt`/HDR boundaries, SWIG teardown, and RO `MyVideos*.db` access. |
| [TRANSITIVE_IMPORT_MATRIX.md](TRANSITIVE_IMPORT_MATRIX.md) | Developers & LLMs | Transitive import closures across all 4 add-ons (`kanso_service` 10 leaf modules vs. daemon), `addon.xml` `<requires>` DAG & `CPythonInvoker` vs. `pytest` deltas, `sys.path` reach-backs, and direct outbound HTTP call-site inventory. |
| [CORE_MODULE_SYMBOLS_AND_ROUTING.md](CORE_MODULE_SYMBOLS_AND_ROUTING.md) | Developers & LLMs | Measured complexity baseline across core modules, AST symbol inventories for `ui/control.py`, `ui/client.py`, `ui/player.py`, `ui/diagnostics_telemetry.py`, `windows/diagnostics_hub.py`, and `routes/tools.py`, plus `@Route` discovery mechanics. |

### Features, Integrations & User Guides
| Document | Audience | Purpose |
|---|---|---|
| [README.md](../README.md) | Everyone | Project overview, CDN installation (`repository.rpdevs-1.0.4.zip`), quad-addon showcase, release highlights (`v5.4.0–v6.11.0`), and quickstart. |
| [FEATURES.md](FEATURES.md) | Everyone & LLMs | Complete feature catalog across `plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, and `context.kanso` (incl. Diagnostics Hub & 12-item Tools Menu) with routes, UI, and extension seams. |
| [INTEGRATIONS.md](INTEGRATIONS.md) | Developers & LLMs | Quad-addon IPC & 3-way settings epoch contracts, Kodi skin/widget refresh & Skin Shortcuts modal protection, TMDb Helper & Trakt bridges, `database.anime.kanso v2.8` dual-DB sync, and external API contracts. |
| [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) | End Users | Hardware presets (incl. 3 GB+ auto-scaled memory watermarks), all 15 settings categories across 3 add-ons (`10 + 3 + 2` / `522` settings), tuning danger zones, and troubleshooting. |
| [CHANGEREPORT.md](../CHANGEREPORT.md) | Maintainers & Reviewers | Historical `v5.3.4 → v6.0.0` architectural evolution report plus `v6.0.0 → v6.11.0` quad-addon, subtitle, refactor, and Diagnostics Hub addenda. |

### Testing, QA, Telemetry & Roadmap
| Document | Audience | Purpose |
|---|---|---|
| [TESTING.md](TESTING.md) | Developers & LLMs | 6-silo testing architecture (`pytest` default runner), dual Kodi 21/22 mock harness, anti-placeholder quality standards, and 522-setting behavioral testing guide. |
| [TESTS.md](TESTS.md) | Everyone & LLMs | Complete test suite inventory (`1,412` pytest main tests + `140` E2E across `137` test files), quad-addon breakdown (`172/172` files), live function coverage snapshot (`78.07%`), and P1–P3 expansion roadmap. |
| [AUTOMATION.md](AUTOMATION.md) | DevOps & LLMs | Unified `scripts/verify_all.py --fail-below 95 --json` gate, 4-ZIP CI/Release parity + staged `oxipng`, AST/quality/doc drift linters, and LLM agent workflow integration. |
| [MOCK_PATCH_AND_STATE_CONTRACTS.md](MOCK_PATCH_AND_STATE_CONTRACTS.md) | Developers & LLMs | Exhaustive AST inventory of `tests/` mock/patch/state mutations (Categories A/B/C), `WatchlistPlayer`/`WindowXML` `self.*` state contracts, import-binding traps, and `release_kodi_proxies()`/`conftest.py`/`KodiProfile` teardown lifecycles. |
| [FUNCTION_COVERAGE_CONTINUITY_MATRIX.md](FUNCTION_COVERAGE_CONTINUITY_MATRIX.md) | Developers & LLMs | `audit_function_coverage.py` discovery & AST accounting spec, live quad-addon coverage baseline (`78.07%` across `172/172` modules), wrapper vs. re-export denominator math, and `test_suite_quality.py` + strict warning hygiene rules. |
| [REGRESSION_VERIFICATION_MATRIX.md](REGRESSION_VERIFICATION_MATRIX.md) | Developers & LLMs | Subsystem × 6-silo verification matrix, AST & doc linter file couplings, `reuselanguageinvoker`/32-bit ARM memory/daemon shutdown checklist, and repository size & `--fail-below 95` parity rules. |
| [CONCERNS.md](CONCERNS.md) | Maintainers & LLMs | Incremental live ONN 4K Pro (`<device-ip>`, Kodi 22) device log review (timestamp-primary cursor `2026-12-01 16:15:05.874` / offset `159023`), open watch items, and `R-01`–`R-71` resolved ledger. |
| [PLANS.md](PLANS.md) | Maintainers & LLMs | Architecture roadmap & release milestone ledger (`v6.3.0` → `v6.11.0` delivered milestones + open strategic backlog). |
| [teamwork/README.md](teamwork/README.md) | Multi-Agent `/teamwork` | Quad-addon swarm operating manual, role charters, [SPRINT_BOARD.md](teamwork/SPRINT_BOARD.md), [REVIEW_PROCESS.md](teamwork/REVIEW_PROCESS.md), [TESTING_PROCESS.md](teamwork/TESTING_PROCESS.md), and [v6.3.0 Sprint Archive](teamwork/sprints/v6.3.0/SPRINT_CHARTER.md). |

---

## 3. Project-Local Agent Skills (`.agents/skills/`)
- [kanso-testing-and-qa](../.agents/skills/kanso-testing-and-qa/SKILL.md): Authoring, refactoring, and triaging high-signal offline tests across all 6 silos (`pytest` markers), anti-placeholder guardrails, strict Kodi 22 UI/522-setting verification, negative-path quotas, and `scripts/verify_all.py --json` LLM triage.
- [kanso-onn-log-review](../.agents/skills/kanso-onn-log-review/SKILL.md): Strictly read-only ONN log auditing (`../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md`), `C-06`/`C-11`/`C-14`/`C-34`–`C-38` taxonomy, two-stage graduation (`FIXED_VERIFIED_LOCAL_E2E` -> `PRODUCTION_CONFIRMED`), and local headless 4-addon Kodi 21/22 verification.
- [kanso-release-and-verification](../.agents/skills/kanso-release-and-verification/SKILL.md): Quad-addon lockstep pre-flight verification (`--fail-below 95`, `e2e_v630_suite.py`), 4-ZIP dry-run audit + staged `oxipng`, and automated tag-to-CDN publishing via `scripts/release_addon.py`.
- [kanso-teamwork-and-audit](../.agents/skills/kanso-teamwork-and-audit/SKILL.md): End-to-end `/plan` -> `/teamwork` (with in-session quota fallback) -> Adversarial Claim-to-Code Closure -> `/learn` self-improvement cycle across all 4 add-ons.
