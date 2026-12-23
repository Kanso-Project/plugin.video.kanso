# plugin.video.kanso Verification Automation & LLM Integration

This document defines the unified verification runner, CI/release gate parity, automated drift linters, and machine-readable JSON interface built for developers and autonomous LLM agents.

---

## 1. Unified Multi-Silo Runner (`scripts/verify_all.py`)

Local development, GitHub Actions CI (`.github/workflows/ci.yml`), Release CI (`.github/workflows/release.yml`), `scripts/release_addon.py`, and LLM agents all invoke the exact same gate:

```bash
# Fast Tier-1 incremental QA (ruff + compileall + lints + targeted tests via .pre-commit-config.yaml)
python3 scripts/qa_fast.py

# Standard developer / CI run (Silos 1–4, --runner pytest default, --fail-below 95, strict project warnings-as-errors)
python3 scripts/verify_all.py --fail-below 95

# Dedicated Opaque-Box E2E Suite (140 tests: suite_cr [72], suite_sp [24], suite_nf [24], inherited test_v630_wave3_features [20])
python3 scripts/e2e_v630_suite.py

# Strictly read-only ONN 4K Pro production telemetry auditor (tracks all 4 Otaku add-ons)
python3 ../development.kanso/scripts/audit_onn_logs.py --concerns docs/CONCERNS.md --json <scratch>/onn_audit.json
```

### JSON Report Schema (`--json`)
On Python 3.12+ (default full gate), `verify_all.py` merges Silos 3 and 4 into a single zero-overhead PEP 669 **`unittest+cov`** silo running `--runner pytest` (`1,412` main tests; covering `1,485` total `test_*` AST defs across `tests/` including E2E) alongside `172/172` source-file coverage across all 4 add-ons (`--skip-coverage`, `--fast`, or Python 3.11 emits separate `"unittest"` / `"coverage"` entries):
```json
{
  "overall_status": "pass",
  "python_version": "3.12.3",
  "total_duration_s": 98.40,
  "strict_project_warnings": true,
  "silos": [
    {"name": "ruff", "status": "pass", "exit_code": 0, "duration_s": 0.14, "command": "ruff check --select E9,F63,F7,F82,F811,F405,F541 plugin.video.kanso context.kanso service.subtitles.kanso service.kanso tests scripts"},
    {"name": "compileall", "status": "pass", "exit_code": 0, "duration_s": 0.36, "command": "... -m compileall -q ..."},
    {"name": "unittest+cov", "status": "pass", "exit_code": 0, "duration_s": 97.90, "command": "... scripts/audit_function_coverage.py --fail-below 95.0 --runner pytest --strict-warnings", "tests_run": 1478, "unittest_duration_s": 96.2, "function_coverage_pct": 100.0, "module_coverage_pct": 100.0}
  ]
}
```
On failure, each failed silo object includes:
- `failed_tests`: exact failing test IDs (`FAILED path::Class::method` for `pytest`, or `test_name (module.Class.method)` for `unittest`)
- `remediation`: actionable next command/fix hint
- `tail`: last 30 lines of captured output

For step-by-step LLM triage, test authoring recipes, and the full **1,485 `test_*` AST definition** (`1,412` `pytest` main + `140` E2E) inventory, see [TESTING.md](TESTING.md), [TESTS.md](TESTS.md), and [kanso-testing-and-qa](../.agents/skills/kanso-testing-and-qa/SKILL.md).

---

## 2. Mechanical Drift Linters (`tests/lint/` — 47 `test_*` defs)

| Linter File | What It Catches Automatically |
|---|---|
| `tests/lint/test_ast_integrity.py` (`28`) | Bare `except:`, BS4 `.select()`/`.select_one()`, direct `json.loads()`, `super(Cls, self)`, mutable default args, raw `print()`, unchecked `waitForAbort()`, deprecated `ssl.PROTOCOL_TLS*`, deprecated `ListItem.setInfo()`, `int(timeout)` in `client.py`, invalid 43-template 1080i skin XML / `<defaultcontrol>` / nav-ID / BBCode, circular **quad-addon** `<requires>` dependencies, **`kanso_service` 10-leaf-module zero-plugin-import isolation**, **`C-36` indirect & f-string template setting key validation** across `settings.xml`, **studio logo slug & SHA-256 deduplication**, case-insensitive asset filename collisions, `>600 KB` PNGs, read-only `audit_onn_logs.py` AST safety, and repo-root VFS/mock leaks. |
| `tests/lint/test_suite_quality.py` (`5`) | Zero-assertion tests, tautological `assertTrue(True)`, broad `except Exception: pass` inside tests, unexecuted `module_from_spec`, and `assertIsNotNone`-only placeholder tests. |
| `tests/lint/test_docs_and_customizations.py` (`9`) | `AGENTS.md >= 22 KB` (soft warning `>= 19.5 KB`, preventing silent 24 KB truncation), invalid `.agents/skills/*/SKILL.md` YAML frontmatter, broken relative Markdown links across `README.md`/`AGENTS.md`/`CHANGEREPORT.md`/`docs/**/*.md`/`skills`, `--fail-below 95` threshold parity across CI/scripts/docs, `CONCERN_PATTERNS` alignment with `docs/CONCERNS.md`, sequential `docs/PLANS.md` sections, `news.txt` dividers `> 32` chars, companion `addon.xml` ↔ `changelog.txt` version parity, and malformed `docs/CONCERNS.md` timestamp + integer cursor. |
| `tests/lint/test_function_coverage.py` (`5`) | Dynamic discovery of 100% of all **4 add-ons** (`plugin.video.kanso`, `service.kanso`, `context.kanso`, and `service.subtitles.kanso` — `172/172` `.py` modules) with zero unreferenced/failing imports. |

---

## 3. CI & Release Pipeline Parity

Both `.github/workflows/ci.yml` (push/PR across Python 3.11–3.14) and `.github/workflows/release.yml` (tag `v*` across Python 3.11–3.13) pass all dynamic workflow expressions through step `env:` blocks (zero inline `${{ ... }}` interpolation in shell `run:` blocks) and execute `scripts/verify_all.py` and `scripts/e2e_v630_suite.py` concurrently (`--fail-below 95 --verbose` single-pass PEP 669 `unittest+cov` on Python 3.12+, `--skip-coverage --verbose` on Python 3.11 to avoid slow `sys.settrace` duplication). Before packaging, `.github/workflows/release.yml` copies all **4 add-ons** into `dist/stage/` and runs staged lossless PNG optimization (`oxipng` via `python3 scripts/optimize_addon_assets.py --apply --target-dir dist/stage`), then strips `tests/`, `docs/`, `teamwork/`, `__pycache__/`, and `scratch/` from all **4 release ZIPs** (`plugin.video.kanso`, `service.kanso`, `context.kanso`, `service.subtitles.kanso`). `scripts/release_addon.py` mirrors the same parallel gate locally (~72s) with automatic metadata rollback if pre-flight fails. See [kanso-release-and-verification](../.agents/skills/kanso-release-and-verification/SKILL.md) and [kanso-teamwork-and-audit](../.agents/skills/kanso-teamwork-and-audit/SKILL.md).
