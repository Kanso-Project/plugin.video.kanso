---
name: kanso-release-and-verification
description: >-
  Quad-addon lockstep pre-flight gate and automated GitHub Actions release pipeline
  for plugin.video.kanso (plugin.video.kanso, service.kanso,
  service.subtitles.kanso, and context.kanso) via
  verify_all.py --fail-below 65 (--runner pytest default), e2e_v630_suite.py,
  staged oxipng PNG optimization, 4-ZIP dry-run audit, and scripts/release_addon.py.
---

# plugin.video.kanso Quad-Addon Verification & Release Runbook

Run all commands from `/mnt/sharedroot/projects/Kanso-Project/plugin.video.kanso`.

## 0. Fast Deterministic Release Dispatch (Default Path)
When changes are tested and the user asks to release/push a new version, dispatch **one command** directly — do **not** run redundant full `verify_all.py` / `e2e_v630_suite.py` pre-checks beforehand or reinvent git tag commands:
1. Check `git status --short`; commit any pending working-tree edits cleanly (`git commit --no-gpg-sign -m "..."`).
2. Run `python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic` **only if** add-on runtime code changed since the last clean headless Kodi 21/22 run.
3. Dispatch immediately:
   ```bash
   python3 scripts/release_addon.py \
     --bump patch \
     --title "<Short Banner Title <=32 chars>" \
     -m "- Bullet 1;- Bullet 2"
   ```
   Step 1 validates lockstep `<import>` parity across all **4 `addon.xml` manifests** (`plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, `context.kanso`). Step 2 runs `verify_all.py --fail-below 65` (default `--runner pytest`, single-pass PEP 669 `unittest+cov` on Python 3.12+) and `e2e_v630_suite.py` (`140` E2E tests) **concurrently**, auto-rolls back `addon.xml`/`news.txt`/`changelog.txt` if pre-flight fails, pushes `main` + `vX.Y.Z`, watches GitHub Actions (`release.yml`), and verifies GitHub Release (**4 ZIPs** + checksums) + live CDN `https://kanso-project.github.io/`.

## 1. Unified Pre-Flight Gates (CI / Release Parity)
Both `.github/workflows/ci.yml` and `.github/workflows/release.yml` execute `verify_all.py` and `e2e_v630_suite.py` in parallel (`--fail-below 65 --verbose` on Python 3.12+, `--skip-coverage --verbose` on Python 3.11 to avoid slow `sys.settrace` duplication):
```bash
python3 scripts/verify_all.py --fail-below 65 --verbose
python3 scripts/e2e_v630_suite.py
python3 scripts/test_kodi_installs.py --versions 21 22 --mode hermetic
```
- Silos executed by `verify_all.py`: `ruff` (`E9,F63,F7,F82,F811,F405,F541`) and `compileall` across all **6 target directories** (`plugin.video.kanso`, `context.kanso`, `service.subtitles.kanso`, `service.kanso`, `tests`, `scripts`), plus combined single-pass PEP 669 `unittest+cov` on Python 3.12+ using `--runner pytest` by default (`--runner unittest` fallback) covering **`1,412` pytest main tests** + **`140` E2E tests** via `scripts/e2e_v630_suite.py` (strict `resources.*` warnings-as-errors, `100%` module coverage across `172` source files, and `>= 65%` function coverage — live `v6.11.0` baseline `78.07%`).
- Quick incremental check while editing: `python3 scripts/qa_fast.py`.

## 2. Quad-Addon Packaging, Staged `oxipng` Optimization & Dry-Run ZIP Audit
Before tagging a release:
1. Verify all **4 `addon.xml` manifests** (`plugin.video.kanso v6.11.0`, `service.kanso v1.3.4`, `service.subtitles.kanso v1.1.2`, `context.kanso v1.0.51`) form an acyclic DAG (`context.kanso` and `service.subtitles.kanso` import only `xbmc.python`; `service.kanso` imports only `xbmc.python` + standard Kodi script modules with zero intra-Kanso dependencies and zero plugin/3rd-party imports across all **10** `kanso_service` leaf modules), and confirm `plugin.video.kanso/addon.xml` lockstep `<import>` versions match all 3 companion manifests and `changelog.txt` headers.
2. **Staged PNG Optimization (`release.yml`)**: Prior to ZIP assembly, `.github/workflows/release.yml` copies all 4 add-ons into `dist/stage/` and executes lossless `oxipng -o 4 --strip safe` optimization via:
   ```bash
   python3 scripts/optimize_addon_assets.py --apply --target-dir dist/stage
   ```
   (Run `python3 scripts/optimize_addon_assets.py` without `--apply` locally for read-only PNG byte/theme auditing without mutating tracked git assets.)
3. Confirm dry-run release ZIPs for all **4 add-ons** exclude `tests/`, `docs/`, `teamwork/`, `__pycache__/`, and `scratch/` (plus `scripts/` in `context.kanso`), and have `0` case-insensitive filename collisions across studio logos and assets (`CR-01` / `CR-04`).
4. Ensure `news.txt` horizontal `=`/`-` dividers stay `<= 32` characters (multi-line release banners in `update_news_txt()` demote cleanly to 32-char `---` dividers).
5. **Preserve Channel-Pinned `<import>` Versions on Merge:** After merging `main` into `omega` / `piers` (especially with `-X theirs`), restore/verify every companion `<import>` `.{omega,piers}.N` suffix in `addon.xml` and run `python3 -m pytest -q tests/e2e_v630/suite_cr.py -k "news_txt or test_abi_t2_tri_addon_version_lockstep or test_cr04_t1_release_addon_dry_run"` on each channel branch before tagging.

## 3. Automated Tag-Based Release (`scripts/release_addon.py`)
Never push files directly to live Kodi hardware (`10.13.0.16`). Publish strictly via GitHub Actions tag releases (`v*`):
```bash
python3 scripts/release_addon.py \
  --bump patch \
  --title "<Short Banner Title <=32 chars>" \
  -m "- Bullet 1
- Bullet 2"
```
- Use `--dry-run` for metadata + pre-flight validation without committing or pushing, and `--verify-tag vX.Y.Z` to verify GitHub Release assets (`SHA256SUMS.txt`, `MD5SUMS.txt`, and all **4 add-on `.zip`s**: `plugin.video.kanso`, `service.kanso`, `service.subtitles.kanso`, `context.kanso`) plus HTTP 200 CDN availability on `https://kanso-project.github.io/`.
- If Step 2 pre-flight fails after Step 1 bumped metadata files, revert before re-running:
  ```bash
  git checkout -- \
    plugin.video.kanso/addon.xml \
    plugin.video.kanso/news.txt \
    plugin.video.kanso/changelog.txt
  ```
- All manual git commits must pass `--no-gpg-sign` (`git commit --no-gpg-sign -m "..."`) and annotated tags `--no-sign`.

## 4. References
- Pipeline specification: [docs/AUTOMATION.md](../../../docs/AUTOMATION.md)
- Release gate checklist: [docs/teamwork/REVIEW_PROCESS.md](../../../docs/teamwork/REVIEW_PROCESS.md)
