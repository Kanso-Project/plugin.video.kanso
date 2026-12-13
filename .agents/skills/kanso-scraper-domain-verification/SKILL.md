---
name: kanso-scraper-domain-verification
description: >-
  End-to-end live verification runbook for auditing, researching, and updating
  Kanso scraper domains, mirrors, and translate.goog proxies across
  plugin.video.kanso and service.scraper.kanso before committing changes.
  Use when adding, replacing, or troubleshooting torrent/embed scraper domains.
---

# Kanso Scraper Domain & Endpoint Verification Runbook

Never add a domain or proxy to `domains.py` / `domains.json` based solely on
homepage `HTTP 200`, web search results, or NextDNS whitelisting. Never bypass
CAPTCHAs or Cloudflare Turnstile challenges — report anti-bot blocks honestly.

## 1. Inventory Actual Scraper Endpoints
Before testing any candidate domain, inspect the scraper source in both
`plugin.video.kanso/resources/lib/pages/` and
`service.scraper.kanso/lib/kanso/sources_kanso/` to confirm the **exact**
paths, query parameters, headers, and HTML/JSON selectors used:
- **GogoAnime / Anitaku**: WordPress Animestream (`/?s=<query>`, `div.bsx`, `div.eplister`, base64 `<select name="mirror">` / `<button class="server-item">`) vs. legacy (`/search.html?keyword=`, `p.name`, `anime_muti_link`).
- **HiAnime**: `/search?keyword=<query>` (`div.flw-item`) **and** `/api/theme/episode/list/<id>` (`X-Requested-With: XMLHttpRequest`).
- **AnimePahe**: `/api?m=search&q=<query>` (must return JSON `{"data": [...]}`).
- **AniKoto / MegaPlay**: official hub (`https://anikoto.site/`), embed page (`window.MP_CFG` or `id="megaplay-player" data-id`), playlist `#EXTM3U`, and `Range` segment probe.
- **Torrent APIs / Proxies**: `nyaa.si` / `nyaa-si.translate.goog` (`?f=0&c=1_2&q=`), `animetosho.net` / `animetosho-net.translate.goog` (`/search?q=`), `seadex.moe` (`/api/collections/entries/records`), `api.tsukihime.org` (`/v1/animes/mal/<id>`), `nekobt.to` (`/api/v1/media/search`), `torrentio.strem.fun` (`/stream/series/...json`), `bitsearch.eu` (`/search?q=`), `apibay.org` (`/q.php?q=`).

## 2. Live End-to-End Verification Checklist
For every candidate domain/proxy, verify **every stage** via `curl` / Python:
1. **DNS / TLS check**: Distinguish local NextDNS blocks (`SSL: WRONG_VERSION_NUMBER` on port 443) from dead/expired certs (`CERTIFICATE_VERIFY_FAILED`) or `HTTP 403 Just a moment...` / `Attention Required! | Cloudflare`.
2. **Search / API check**: Hit the real search/API endpoint and confirm expected HTML selectors or valid JSON schema (never count a redirect to `/` or Google Translate *"Can't translate this page"* as a pass).
3. **Stream / Media check (embeds)**: Follow search → series → episode → embed URL → playlist `#EXTM3U` → `Range: bytes=0-1023` (or short download) segment check + subtitle `WEBVTT` check, verifying the exact required `Referer` header (e.g., `megaplays.se` requires `Referer: https://anitaku.com.ro/`).

## 3. Present Candidate Matrix Before Editing
Present a 3-section table (**Verified Live End-to-End**, **Existing Re-Verified**, **Rejected / Dead / Blocked**) to the user and wait for explicit approval before editing production domain maps.

## 4. Lockstep Sync & Verification
Once approved:
1. Update `domains.py`, `resources/data/domains.json`, `_normalize_legacy_domains()`, and any parser/extractor updates in **both** `plugin.video.kanso` and `service.scraper.kanso`.
2. Update and add unit tests covering positive, negative, and migration paths.
3. Run `service.scraper.kanso` (`pytest`, `ruff`, `compileall`) and `plugin.video.kanso` (`python3 scripts/verify_all.py --fail-below 95` + `python3 scripts/e2e_v630_suite.py`).
4. List any newly introduced verified domains for the user's NextDNS whitelist.
