# Kanso (`plugin.video.kanso`)

Flagship anime streaming, Discover Hub, Zero-Wait SmartPlay playback, multi-debrid failover, and multi-tracker watchlist Kodi add-on for **Kodi 21 (Omega)** and **Kodi 22 (Piers)**, published via the official **Kanso-Project** multi-channel repository (`https://kanso-project.github.io/`).

## Highlights

- **Discover Hub & AutoWidget-Pure Lists:** Dedicated Discover Hub (`By Studio`, `By Demographic`, `By Theme`, `By Source Material`, `By Country & Origin`, `By Year & Season`) with parent-menu `[Sort: ...]` selectors so leaf anime directories remain clean for [`plugin.autowidget.kanso`](https://github.com/Kanso-Project/plugin.autowidget.kanso) widgets, plus 4 individual Watchlist menu slots (`AniList`, `MyAnimeList`, `Kitsu`, `Simkl`).
- **Modular Scraping & Source Select:** Integrates [`service.scraper.kanso`](https://github.com/Kanso-Project/service.scraper.kanso) (6 Torrent + 5 Embed providers) alongside in-addon **SeaDex** and **TsukiHime** curated release providers, 5-view Source Select filter bar (honoring `Scrape UnCached Sources`), unified 0–200 scoring, Series Playback Profiles, and [`service.kanso.megacloud`](https://github.com/Kanso-Project/service.kanso.megacloud) decryption.
- **Zero-Wait SmartPlay, Chapters & Subtitle Intelligence:** Background next-episode pre-resolution, mid-stream failover, OP/ED chapter & AniSkip auto-skip, filler badges/skip, and 8-provider subtitle integration via [`service.subtitles.kanso`](https://github.com/Kanso-Project/service.subtitles.kanso).
- **Offline Slim `v2.9` SQLite Sync:** Background daily `mappings.db` and weekly slim `v2.9` `anime_metadata.db` synchronization from [`database.anime.kanso`](https://github.com/Kanso-Project/database.anime.kanso) (via [`service.kanso`](https://github.com/Kanso-Project/service.kanso), `content_sha256` gated, strictly read-only URI pools).
- **Widget-Aware Context Menu:** Seamless Home widget and `MyVideoNav` actions via [`context.kanso`](https://github.com/Kanso-Project/context.kanso).

## Installation

Install `repository.kanso-2.0.0.zip` from the Kodi File Manager source `https://kanso-project.github.io/`, then select **Install from repository → Kanso Project Repository → Video add-ons → Kanso**.

## Documentation & Contributor Verification

- **Architecture, Routes, Scrapers & Testing Docs:** [docs/README.md](docs/README.md) and [AGENTS.md](AGENTS.md)
- **Ecosystem Governance & Multi-Repo Quickstart:** [`Kanso-Project/development.kanso`](https://github.com/Kanso-Project/development.kanso)

Run standalone verification gates from the repository root:

```bash
# Unified parallel lint, unit, integration & coverage gate (>= 95% function / 100% module coverage)
python3 scripts/verify_all.py --fail-below 95

# Full opaque-box E2E suite
python3 scripts/e2e_v630_suite.py
```

## License

Licensed under **GPL-3.0-or-later** (see [LICENSE.txt](LICENSE.txt)). Upstream attribution: originally forked and rebuilt from [`Goldenfreddy0703/Otaku`](https://github.com/Goldenfreddy0703/Otaku).
