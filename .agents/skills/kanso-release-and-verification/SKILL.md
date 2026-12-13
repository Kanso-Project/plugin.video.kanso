---
name: kanso-release-and-verification
description: >-
  Multi-channel Kanso-Project verification gate and GitHub Actions release runbook
  for plugin.video.kanso and all companion repos (service.scraper.kanso, service.kanso,
  service.kanso.megacloud, service.subtitles.kanso, context.kanso, plugin.autowidget.kanso,
  repository.kanso, and kanso-project.github.io) via kanso_release.py, kanso_status.py,
  batched repository_dispatch (batch_update), incremental Pages assembly, and live
  CDN SHA-256 verification.
---

# Kanso-Project Multi-Channel Verification & Release Runbook

Never push code or modify live Kodi devices (`10.13.0.16`). Every release flows exclusively through GitHub Actions (`v*` tag -> GitHub Releases -> `repository_dispatch` to `repository.kanso` -> incremental orphan Pages deploy to `https://kanso-project.github.io/`).

## 1. Primary Single-Command Release Orchestrator (`kanso_release.py`)

Always inspect workspace & live CDN state first:
```bash
python3 /mnt/sharedroot/projects/Kanso-Project/development.kanso/scripts/kanso_status.py
```

Then run a dry-run and release via **`kanso_release.py`** (supports single or multi-addon releases across `omega`, `piers`, and `repo` channels):
```bash
python3 /mnt/sharedroot/projects/Kanso-Project/development.kanso/scripts/kanso_release.py \
  --addons plugin.video.kanso \
  --channels omega piers \
  --bump patch \
  --title "<Short Banner <=32 chars>" \
  -m "- Bullet 1" \
  --dry-run
```
Remove `--dry-run` to execute the full pipeline. `kanso_release.py` automatically:
1. Sorts requested addons in strict bottom-up dependency order (`service.kanso` / `service.kanso.megacloud` / `service.scraper.kanso` / `context.kanso` / `service.subtitles.kanso` / `plugin.autowidget.kanso` -> `plugin.video.kanso` last).
2. Runs per-repo pre-flight gates (`verify_all.py --fail-below 95` + `e2e_v630_suite.py` for `plugin.video.kanso`; `ruff`, `pytest -W error::ResourceWarning`, `compileall` for standalone repos).
3. Rolls versions cleanly (never reuses tags/versions; URL-safe `.omega.N` / `.piers.N` suffixes, never `+`), targeting `<addon\b[^>]*\bversion="[^"]+"` (`count=1`), syncing `changelog.txt` (`Changelog v<ver>`) and `news.txt` (`=`/`-` dividers `<= 32` chars).
4. Merges `main` into `omega`/`piers` while preserving every channel-pinned companion `<import addon="..." version="X.Y.Z.{omega,piers}.N"/>` in `addon.xml`, committing with `--no-gpg-sign` and tagging with `--no-sign`.
5. Batches multi-addon/multi-channel releases using `[skip-repo-dispatch]` tag markers, waits for all addon Release workflows to publish GitHub Releases, then sends **one** `repository_dispatch` (`types: [batch_update]`) to `repository.kanso` so all channels land in a single commit and single GitHub Pages deploy.
6. Watches `repository.kanso` `Update Modules & Publish Pages` and `kanso-project.github.io` `pages-build-deployment` (auto-retrying GitHub Pages `syncing_files` 10m timeouts via `POST repos/Kanso-Project/kanso-project.github.io/pages/builds`), then verifies live CDN `addons.xml.gz` SHA-256 and version parity across channels.

## 2. Pipeline Architecture & Invariants

- **Incremental Pages Assembly (`repository.kanso`):** `update_modules.yml` shallow-clones `kanso-project.github.io` into `prev_pages` and runs `python3 _repo_generator.py --previous-dir prev_pages --prefer-gh-release --output-dir dist_pages`. Unchanged addon ZIPs are reused directly (~1s assembly), updated addons adopt the exact verified GitHub Release ZIP (byte-for-byte SHA-256 parity with deterministic timestamps), and `oxipng` is NOT re-run on deploy (pre-optimize PNGs once in source repos).
- **Path-Filtered & Main-Only CI:** `repository.kanso` `ci.yml` is path-filtered so automated submodule pointer bumps never trigger redundant CI. Addon `ci.yml` workflows run on `main` only (no redundant CI on `omega`/`piers` merge pushes).
- **Smart-Classified `plugin.video.kanso` `release.yml`:** Single Python 3.12 gate with a `classify` job (`git diff --quiet origin/main HEAD -- default.py resources/ tests/ scripts/`). Mechanical `.omega.N`/`.piers.N` merges run the fast gate (`verify_all.py --fast` + `release_addon.py --dry-run --skip-tests`, ~20s); bare `vX.Y.Z` tags and diverged channel hotfixes run full parallel `verify_all.py --fail-below 95` + `e2e_v630_suite.py`.
- **New Add-on Registration:** For brand-new add-ons only, register `omega/<addon_id>` (`branch = omega`) and `piers/<addon_id>` (`branch = piers`) submodules in `repository.kanso`, update `tests/test_addon_integrity.py`, commit (`--no-gpg-sign`), and push `main` *before* tagging the add-on.
- **Extension Order & `Textures13.db` Cache Busting:** Multi-role module add-ons MUST place `xbmc.service` or `xbmc.python.pluginsource` **before** `xbmc.python.module`, keep root entrypoints outside `lib/`, and point `<assets>` to a new filename whenever replacing artwork post-initial release.

## 3. Manual Fallback & Emergency Recovery

If performing a manual single-repo release or recovering a stalled Pages deploy:
1. Validate channel lockstep metadata on `omega` and `piers` before tagging `plugin.video.kanso`:
   ```bash
   python3 -m pytest -q tests/e2e_v630/suite_cr.py -k "news_txt or test_abi_t2_tri_addon_version_lockstep or test_cr04_t1_release_addon_dry_run"
   ```
2. Trigger a manual batched Pages publish if needed:
   ```bash
   gh workflow run update_modules.yml -R Kanso-Project/repository.kanso -f pins='[{"addon":"plugin.video.kanso","channel":"omega"},{"addon":"plugin.video.kanso","channel":"piers"}]'
   ```
3. Re-trigger a stalled GitHub Pages `syncing_files` timeout:
   ```bash
   gh api -X POST repos/Kanso-Project/kanso-project.github.io/pages/builds
   ```
4. Sync local mirrors and verify ecosystem parity:
   ```bash
   git -C /mnt/sharedroot/projects/Kanso-Project/repository.kanso pull --ff-only origin main
   git -C /mnt/sharedroot/projects/Kanso-Project/kanso-project.github.io fetch origin main && \
     git -C /mnt/sharedroot/projects/Kanso-Project/kanso-project.github.io reset --hard origin/main
   python3 /mnt/sharedroot/projects/Kanso-Project/development.kanso/scripts/kanso_status.py
   python3 /mnt/sharedroot/projects/Kanso-Project/development.kanso/scripts/verify_kanso_ecosystem.py
   ```

## 4. Archival & References

- Archive all Kanso plans and walkthroughs inside private `/mnt/sharedroot/projects/Kanso-Project/development.kanso/plans/YYYY-MM-DD/<subproject>/`, catalog them in `development.kanso/plans/INDEX.md`, commit (`--no-gpg-sign`), and push to `Kanso-Project/development.kanso`.
- Pipeline specification: [docs/AUTOMATION.md](../../../docs/AUTOMATION.md)
- Release gate checklist: [docs/teamwork/REVIEW_PROCESS.md](../../../docs/teamwork/REVIEW_PROCESS.md)
