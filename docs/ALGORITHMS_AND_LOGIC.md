# plugin.video.kanso Core Algorithms, Scoring Formulas & State Machines

This reference specifies the mathematical formulas, relevance gates, state machines, and fallback trees that govern title matching, source sorting, playback failover, subtitle selection and timing sync, chapter/filler skipping, tracker reconciliation, and network resilience.

---

## 1. Candidate Title Isolation, Scoring, 4-Tier Relevance Gate & `sortSources()` Pipeline

Implemented across [`ui/source_utils.py`](../resources/lib/ui/source_utils.py) and [`pages/__init__.py`](../resources/lib/pages/__init__.py).

### 1.1 Title Isolation (`isolate_show_title(release_title)`)
Before matching a torrent or embed release title against a target anime, `isolate_show_title()` strips non-title release noise in a deterministic order:
1. Leading fansub/release group tags in brackets (`[SubsPlease]`, `[Erai-raws]`, `(Hi10)`).
2. File extensions (`.mkv`, `.mp4`, `.avi`) and trailing CRC32 checksums (`[A1B2C3D4]`).
3. Episode/Season/Batch indicators (`- 01`, `S01E01`, `Season 2`, `Part 2`, `Ep 01-12`, `[Batch]`) and everything following the episode delimiter (codec, resolution, audio tags).
4. Punctuation normalization (`cleanTitle()`): lowercases, normalizes Unicode diacritics/apostrophes, and collapses whitespace.

### 1.2 Candidate Title Scoring (`score_title_candidate(query, candidate_title, aliases=None, year=None) -> 0..200`)
`score_title_candidate()` evaluates the candidate (plus `|`-delimited bilingual title segments) against the canonical primary query and all aliases (including sequel season aliases from `expand_sequel_season_aliases()`). Hard disqualifiers immediately yield `0`: mismatched release year, mismatched sequel season (`S02+`), or live-action adaptation mismatch.

| Match Category | Canonical Score | Alias Score | Exact Criteria & Bonuses |
|---|---|---|---|
| **Exact Normalized Match** | **`150`** (`+10` = `160` if year matches) | **`140`** (`+10` = `150` if year matches) | Exact normalized equality (`cleanTitle`), space-collapsed compound Romaji (`len >= 6`), same sequel season, single-article typo (`a`/`an` on `>= 4` tokens), or exact token-set equality with zero unexpected/missing tokens. |
| **Descriptor-Tagged Match** | **`125`** (`+10` = `135` if exact + year matches) | **`115`** (`+10` = `125` if exact + year matches) | Exact title match where one side carries an approved release descriptor tag (`(Dub)`, `(Sub)`, `(TV)`, `(Movie)`, `(Film)`). |
| **Derivative / Partial Overlap** | **`10`** | **`0`** | Short-query (`<= 2` tokens) subset expansion (e.g., `"Re:Monster"` or `"Monster Musume"` against `"Monster"`), or multi-token (`> 2` tokens) title with unexpected/missing tokens that still shares at least one common token on the canonical title. |
| **Rejected / Disqualified** | **`0`** | **`0`** | Zero token overlap, mismatched year, mismatched sequel season (`S02+`), or live-action mismatch. Filtered out by `filter_sources()` and `sortSources()` (`relevance <= 40`). |

### 1.3 Pre-Debrid & Sort-Stage Sequel Alias Parity (`expand_sequel_season_aliases`)
Arc-subtitled sequels (e.g., *"Kimetsu no Yaiba: Yuukaku-hen"* or *"Blue Exorcist: Shimane Illuminati Saga"*) are frequently released by English Dub / Dual-Audio groups under season-numbered titles (*"Demon Slayer Season 2"*, *"Blue Exorcist S03"*).
- `source_utils.expand_sequel_season_aliases(target_title, aliases, season)` **must** be invoked inside **both**:
  1. `source_utils.filter_sources()` **prior** to `Debrid().torrentCacheCheck()` (so season-numbered releases survive pre-debrid filtering).
  2. `pages/__init__.py:sortSources()` (so surviving releases score `>= 140` and enter Tier 0).

### 1.4 4-Tier Relevance Gate (`_get_relevance_tier`) & `sortSources()` Pipeline (v6.6.0–v6.9.4)
`sortSources()` executes in five strict stages so a tangential 4K/1080p match can never outrank an exact match and user/series overrides compose safely:

1. **Resolution, Size, Audio & Derivative Pruning**: Filters by `general.minResolution`..`general.maxResolution`, file size, audio preference, and scores untagged items via `score_title_candidate()`. Whenever any candidate has `relevance >= 100`, all derivative/weak items (`relevance <= 40`) are pruned.
2. **Base Composite Sort**: Applies `sort_select.sort_sources_list()` (multi-level user hierarchy from `sort_options.json`).
3. **Release-Group Exclusion + Safe Fallback**: Merges `general.release_group.excluded` and `series_overrides.excluded_groups` (per-series `preferred_group` overrides global exclusions unless explicitly excluded per-series). Drops matching candidates — **unless** excluding removes 100% of the pool, in which case it falls back to the unfiltered pool to preserve playback.
4. **Ascending 4-Tier Relevance Gate + Multi-Select Preferred Group Intra-Tier Boost**:
   `_get_relevance_tier(item)` maps each candidate to an **ascending** integer tier (lower tier ranks first):
   - **Tier `0` (`relevance >= 140`)**: Exact canonical / alias / sequel-season matches.
   - **Tier `1` (`100 <= relevance < 140`)**: Descriptor-tagged strong matches (`115`–`135`).
   - **Tier `2` (`40 < relevance < 100` or `relevance is None`)**: Partial matches or unscored sources (e.g., direct embeds).
   - **Tier `3` (`relevance <= 40`)**: Derivative / weak matches (only reachable when no `>= 100` candidates exist).

   When `preferred_groups` are configured (per-series `series_overrides.preferred_group` takes precedence over global `general.release_group.preferred`), Python's stable sort uses key `(tier, -group_pin_bonus[, rank])` where matching groups receive a **`+25` intra-tier boost** (`-25` sort key). This strictly stays inside the same relevance tier (never promoting Tier 1–3 over Tier 0 and never dropping non-matching groups). `general.release_group.tiebreak` controls ties among multiple preferred groups: **`0` (Equal Priority)** preserves base sort hierarchy (`sort_options.json`), whereas **`1` (Strict Order)** breaks ties by the user's ordered `effective_pref_list` index.
5. **Series Profile Top Precedence over SmartPlay + Safe Fallback**:
   - If `series_overrides.preferred_provider` is set (matching `provider` or `debrid_provider`), the first matching candidate is promoted to index `0` **only if** `_get_relevance_tier(matching_source) <= _get_relevance_tier(sortedList[0])`.
   - When either `preferred_group` matched or `preferred_provider` was applied (`override_applied = True`), SmartPlay (`last_played_source`) is skipped so explicit Series Profile preferences always take top precedence; if the preferred provider/group is absent from the pool, sorting safely falls back to SmartPlay (`smartplay.prefer_same_embed` / `smartplay.match_quality`, also tier-guarded) and the base sorted list.

---

## 2. Playback Resolution, Zero-Wait Handoff & 4-Reason Failover State Machine

Implemented in [`routes/playback.py`](../resources/lib/routes/playback.py), [`windows/resolver.py`](../resources/lib/windows/resolver.py), [`pages/__init__.py`](../resources/lib/pages/__init__.py), and [`ui/player.py`](../resources/lib/ui/player.py).

```mermaid
stateDiagram-v2
    [*] --> CheckPreResolved: PLAY(mal_id, ep)
    CheckPreResolved --> InstantPlay: Pre-resolved match (idle <= 1800s or re-probe OK, not rescrape/source_select)
    CheckPreResolved --> ScrapeSources: Cache miss, stale fail, or rescrape/source_select
    ScrapeSources --> SourceSelectDialog: play_style == 1 or source_select=true
    ScrapeSources --> SilentPreResolve: SmartPlay Autoplay (play_style == 0)
    SilentPreResolve --> PruneDeadTop: resolve_silent(top_candidate)
    PruneDeadTop --> InstantPlay: Top candidate resolves HTTP 200/206
    PruneDeadTop --> SilentPreResolve: Top dead -> prune & try next candidate
    SourceSelectDialog --> ModalResolver: User selects row
    ModalResolver --> InstantPlay: Resolves stream + saves cache.db failover bundle
    InstantPlay --> ActivePlayback: WatchlistPlayer.handle_player()
    ActivePlayback --> PreScrapeNext: watched_percentage >= 70%
    ActivePlayback --> MidStreamFailover: playback_error / startup_error / premature_eof <85% / buffer_stall
    MidStreamFailover --> InstantPlay: Promote next backup candidate (max 2 attempts, resume -3s)
    ActivePlayback --> ScrobbleAndRefresh: Progress > update_percent or Stop -> _refresh_widgets_on_stop()
```

### 2.1 Scraping Deadlines, Early Termination, LatencyGrace & `rescrape=True` vs `source_select=True`
- **Standard SmartPlay Scrape (`rescrape=False, source_select=False`)**:
  - Deadline is `min(30, max(5, general.timeout or 20))` seconds (default **`20s`**).
  - Respects per-provider `cache.db` TTL (`cache.scrapers.ttl`, default `8h`) and `AdaptiveCircuitBreaker` skips.
  - **Early Termination**: Aborts the wait loop early once any enabled flag is satisfied: `general.terminate.oncloud` (cloud hit), `general.terminate.onlocal` (local file hit), or `general.terminate.ontorrent` (torrent hit).
  - **Adaptive `LatencyGrace` & Live-Only Real-Time Analytics (`v6.11.0`)**: If the primary deadline expires with `cached_yield == 0` (`torrentCacheSources + cloud_files + local_files == 0`) and embed providers are still running, the deadline extends once by **`+2.0s` to `+8.0s`** computed from `max(p90_latencies) - runtime` via `database.get_provider_p90_latencies(min_samples=3)` (or **`4.0s`** cold-start default when `< 3` samples exist). Thread-local `database.was_last_get_cache_hit()` ensures only live network scrapes (never ~1 ms RAM/SQLite cache hits) feed the bounded `<= 20`-sample ring buffer used for nearest-rank `p50`/`p90` percentiles and hit-rate (`hits / (hits + empty + errors)`) in `database.get_scraper_analytics_snapshot()`.
- **Full Discovery (`source_select=True` vs `rescrape=True`)**:
  - Both modes bypass `kanso.preResolved_*` handoff, enforce a **`30s`** timeout, and disable early termination and `LatencyGrace`.
  - **`rescrape=True` additionally** calls `circuit_breaker.reset()` and `domains.clear_mirror_failures()`, and bypasses per-provider `database.get()` scraper cache and local `debrid_cache` reads so every enabled scraper and mirror runs fresh.

### 2.2 Zero-Wait Pre-Resolve & Idle Re-Probe (`> 1800s`)
- At **`watched_percentage >= 70%`** in `_run_unified_episode_monitor()`, `WatchlistPlayer._trigger_background_prescrape()` resolves the next playable episode (`_get_next_playable_episode()`, skipping filler when configured), caches sources, and calls `resolve_silent()` to populate `kanso.preResolved_url` / `kanso.preResolved_data` (`resolved_at = time.time()`).
- On handoff in `_try_preresolved_handoff()`, if the stream has been sitting idle **`> 1800s` (30 minutes)** since `resolved_at`, Kodi re-probes it via `Resolver.prefetch_play_link()` (`Range: bytes=0-0`); if expired, the mirror is cooled down (`900s`) and playback seamlessly falls back to `Resolver`.

### 2.3 The 4 NF-11 Failover Triggers & Player Safeguards (`WatchlistPlayer`)
Backup candidates (up to 30 slimmed dicts) are persisted in `cache.db` (`otaku_pb_failover_<mal_id>_<ep>`). `WatchlistPlayer._attempt_midstream_failover(reason)` promotes the next untried candidate (capped at **2 attempts** per episode via `kanso.failover_attempts_<mal_id>_<ep>`, resuming at `max(0, current_time - 3)`) on four triggers:
1. **`playback_error`**: `onPlayBackError()` fires mid-stream (`total_time > 60` and `current_time > 15`).
2. **`startup_error`**: `onPlayBackError()` fires during startup (`current_time <= 15` with valid `mal_id` and `episode`).
3. **`premature_eof`**: `onPlayBackEnded()` fires before completion (`total_time > 120` and **`15 < current_time < total_time * 0.85`**) without user stop/error.
4. **`buffer_stall`**: Unpaused playback (`total_time > 120`) shows `< 1s` progress for **`stagnant_cycles >= 6`** (`30s` across 5s cycles in `keepAlive`'s monitoring loop; `>= 8` / `16s` across 2s cycles inside `_run_unified_episode_monitor()`).
   - **0-Backup Guard**: If `reason == 'buffer_stall'` and `resolve_failover_candidate()` finds zero backup candidates, `WatchlistPlayer` intentionally **does not** trip `AdaptiveCircuitBreaker` and returns `False`, allowing Kodi's native HTTP reconnect logic to recover.

**Additional Player Safeguards**:
- **`_safe_seek_time(target_pos)`**: Verifies `not self._playback_stopped and self.isPlaying()` before calling `self.seekTime()` and absorbs Kodi EOF `RuntimeError` so auto-skipping intro/outro near stream boundaries never crashes playback loops.
- **`_ensure_otaku_playlist()`**: Detects when Kodi's `autoplaynextitem` pre-populated `playList` without Otaku (`kanso.playlist.built_mal_id != str(mal_id)`), trims trailing Kodi-injected entries via `Playlist.Remove` JSON-RPC, and runs `build_playlist()` (respecting unaired filter, filler skipping, and sequel chaining).

---

## 3. Subtitle Selection, Scoring, Auto-Download & Timing Sync Math

Implemented across [`ui/player.py`](../resources/lib/ui/player.py), [`ui/embed_extractor.py`](../resources/lib/ui/embed_extractor.py), [`subtitles/__init__.py`](../resources/lib/subtitles/__init__.py), [`subtitles/search.py`](../resources/lib/subtitles/search.py), [`subtitles/download.py`](../resources/lib/subtitles/download.py), and [`service.subtitles.kanso/service.py`](../../service.subtitles.kanso/service.py).

### 3.1 Dual BCP 47 & ISO 639-2 Matching, `subtitles.keywords` & Series Profile Override
- `is_language_match(stream_lang, stream_name, target_lang)` normalizes both 3-letter ISO 639-2 codes (`jpn`, `eng` on Kodi 20/21) and 2-letter BCP 47 codes (`ja`, `en` on Kodi 22) alongside track names.
- **Single-Track `lang="und"` English Dub Heuristic**: When a stream has a single unnamed audio track tagged `""`/`"und"`/`"unknown"` and `kanso.active_source_is_dub == "true"` (source `lang == 3`), `WatchlistPlayer` classifies it as English audio.
- **Subtitle Mode (`subtitles.keywords`, gated by `general.subtitles.keyword`)**:
  - `1` = **Dialog** (Forced Full Dialogue everywhere, including English Dub)
  - `2` = **Signs & Songs**
  - `3` = **Custom Keyword** (`subtitles.customkeyword`)
  - `4` = **Smart Pair** (`signs` when English audio is active, `dialog` otherwise)
- **English Dub Guard & Series Playback Profile Override**: `_trigger_auto_subtitle_download()` suppresses unwanted full-dialogue auto-downloads over English Dub audio unless `general.dubsubtitles` is enabled, `subtitles.prefer_forced` is enabled, **or** the active series has an explicit **Series Playback Profile** subtitle override (`_series_sub_override` / `_series_sub_mode_override`), which takes precedence over the global Dub suppression guard.

### 3.2 External `.vtt` Hygiene & Sparse Signs-Only Upgrade (`embed_extractor.get_sub`)
1. **Byte-0 Hygiene & Cue Validation**: Strips UTF-8 BOM (`\ufeff`) and leading whitespace to byte 0, validates `.vtt`/`.srt`/`.ass` cue headers against Kodi 22's `CDVDFactorySubtitle::CreateParser()` contract (rejecting HTML/JSON Cloudflare HTTP 200 pages and falling back to origin `?url=` on proxy failure), writes via `atomic_write_text()`, and tags filenames with unique per-play `sub_tag` nonces to avoid `special://temp/` `g_directoryCache` collisions.
2. **Sparse Signs & Songs Detection**: Flagged when `0 < cue_count < 45 and len(normalized_content) < 3500` (`is_signs_only = True`, sets `kanso.embed_sub_signs_only = 'true'` unless `kanso.embed_sub_has_full_dialog == 'true'`). When `subtitles.keywords == 1` (Full Dialogue) and `not subtitles.prefer_forced`, `Resolver` / `routes/playback.py` skips attaching the sparse signs track so `WatchlistPlayer` upgrades to full dialogue via `subtitles.auto_download_subtitles()`.

### 3.3 Subtitle Candidate Scoring (`subtitles/search.py:score_result`)
`score_result(sub, meta, settings) -> float` computes a floating-point ranking score (higher = better):

| Factor | Exact Float Weight | Condition |
|---|---|---|
| **Preferred Language** | `+1.0` / `-1.0` | `+1.0` when `is_language_match(sub_lang, pref_lang)`, else `-1.0` if `sub_lang` is non-empty. |
| **Title Token Overlap** (`title_overlap_ratio`) | `+0.8` / `+0.2` / `-2.5` | Skipped for hash matches or anime-native exact ID matches. `overlap >= 0.5` -> `+0.8`; `0.0 < overlap < 0.5` -> `+0.2`; `0.0` without release match -> `-2.5` (`Title Mismatch`). |
| **Parsed Season / Episode** | `+1.2` / `+0.4` / `-0.5` / `-1.0` | Exact `(season, episode)` -> `+1.2`; explicit `episodes_range` covering target -> `+0.4`; generic season pack (`episode is None`) -> `-0.5` (not marked `season_pack_match` for `S1E21+`); wrong `(season, episode)` -> `-1.0` (`Mismatch`). |
| **Filename Episode Regexes** | `-1.5` or `+0.8`/`+0.7`/`+0.6`/`+0.5` | Conflicting explicit `SxxEyy` in filename -> `-1.5` (`Mismatch`). Otherwise: `SxxEyy`/`SxEE` -> `+0.8`; `sXX`+`eYY` -> `+0.7`; `Exx` or `- EE` -> `+0.6`; bare absolute `>20` on S1 -> `+0.5`. |
| **Sync / Release Match** | `+0.5` / `+0.4` | `sub.sync` -> `+0.5`; filename release substring match -> `+0.4`. |
| **SDH / Hearing Impaired** | `±0.2` / `±0.1` | `prefer_sdh=True`: `+0.2` SDH / `-0.1` non-SDH. `prefer_sdh=False`: `-0.2` SDH / `+0.1` non-SDH. |
| **Forced / Signs & Songs** | `+0.3`/`-0.2` or `-0.8`/`-0.3`/`+0.2` | `prefer_forced=True`: `+0.3` forced/signs / `-0.2` normal. `prefer_forced=False`: `-0.8` if `is_signs_only` else `-0.3` forced / `+0.2` normal. |
| **Anime-Native Trust, `.ass` & Release Group** | `+0.75`, `+0.55`, `+1.2` | Applied when neither `title_mismatch` nor `ep_mismatch`: `jimaku`/`animetosho` -> `+0.75`; styled `.ass`/`.ssa` (non-forced) -> `+0.55`; release group matching video/preferred group -> `+1.2` (also sets `sub.sync = True`, `Release Group`). |
| **Provider Rating** | `+rating / 10.0` | Adds `sub.rating / 10.0` when `sub.rating > 0`. |

### 3.4 Auto-Download Resilience & HLS Render Nudge (`subtitles/__init__.py`)
- **Bounded Candidate Retry**: Prioritizes non-pack candidates ahead of season packs (`non_pack_candidates + pack_candidates[:MAX_PACK_ATTEMPTS]`) with **`MAX_AUTO_ATTEMPTS = 10`** and **`MAX_PACK_ATTEMPTS = 3`**.
- **Safety Filters**: Skips `Mismatch` / `Title Mismatch`, deduplicates by `(service_name, download_url)`, verifies `player.isPlaying()` before every attempt, and catches `ArchiveEpisodeMismatchError` cleanly to advance to the next candidate.
- **HLS Render Micro-Seek Nudge**: After `setSubtitles()` / `showSubtitles(True)` (and in `service.subtitles.kanso` via `_nudge_hls_subtitle_render(delay_s=0.35)`), performs a `-0.25s` micro-seek (`max(0.0, cur_t - 0.25)`) when `cur_t > 5.0` so `inputstream.adaptive` HLS flushes and renders the newly attached subtitle immediately.

### 3.5 PAL Rescaling, Chapter-Aligned Calibration & Double-Shift Prevention (`subtitles/download.py`)
1. **PAL 25fps -> 23.976fps Drift Correction**:
   - Trigger guard: active player reports `24.8 <= video_fps <= 25.2`, subtitle filename has no `25fps`/`25.000`/`pal` tag, `max_sub_s > 60.0`, `total_time > 300.0`, and **`max_sub_s > total_time * 1.03`** (detecting >3% timestamp overshoot from 23.976fps subs on a 25fps stream).
   - Rescaling formula: multiplies every cue timestamp by **`ratio = 23.976 / video_fps`** (e.g., `~0.95904` at `25.000 fps`).
2. **Chapter-Aligned Calibration (`detect_chapter_aligned_subtitle_offset_ms`)**:
   - Opt-in (`subtitles.auto_calibrate_chapters`) when persisted `series_overrides.sub_offset_ms == 0`.
   - Matches OP-sized silence gaps (`>= max(30.0, intro_dur * 0.65)`) in non-sign dialogue cues against `kanso.scene_markers` (`intro`/`outro`) for bounded broadcast-vs-BD/bumper shifts in **`3000 <= |delta_ms| <= 12000`** (`±3s..±12s`) with `±1.5s` alignment tolerance, requiring a unique (`len(candidates) == 1`) corroborated candidate:
     - Standard OP: requires both `intro_start` + `intro_end` alignment, OR `intro_end` + `outro_start` corroboration.
     - Leading OP-at-0s (`intro_start <= 2.0s`): accepts `intro_end` + `outro_start` corroboration, positive shifts (`delta_ms > 0`, dialogue starting early inside OP music), or negative shifts (`delta_ms < 0`) **only** when duration-overflow corroborated (`last_cue_end > vid_total + 1.5` and shifted `<= vid_total + 2.0`) **and** no synced ASS sign/title card (`_parse_ass_sign_title_cues_seconds`) lies within `[intro_end - 1.5, intro_end + 2.5]`.
   - Persists the calibrated shift to `series_overrides.sub_offset_ms` via `database.update_series_sub_offset()`.
3. **Timing Shift & Double-Shift Prevention**:
   - Reads Kodi's pre-existing per-file `MyVideos*.db` delay (`kanso.subtitle.initial_kodi_delay_ms`) and computes:
     $$\text{effective\_bake\_ms} = \text{series\_shift\_ms} - \text{initial\_kodi\_delay\_ms}$$
   - Shifts every cue timestamp $t' = \max(0, t + \text{effective\_bake\_ms})$, publishes `kanso.subtitle.baked_offset_ms = effective_bake_ms`, and on playback stop `WatchlistPlayer._persist_kodi_subtitle_delay()` reads Kodi's final `SubtitleDelay` to persist `baked_offset_ms + final_kodi_delay_ms` (clamped `±30,000 ms`, 50 ms steps) without double-shifting on replay.

---

## 4. Chapter / OP-ED 3-Tier Fallback & 4-Tag Filler/Canon Auto-Skip Matrix

### 4.1 3-Tier Chapter / OP-ED Detection Chain ([`ui/player.py`](../resources/lib/ui/player.py))
1. **Tier 1 (Kodi 22 Native Demuxer Chapters)**: `query_demuxer_chapters()` calls `Player.GetChapters` JSON-RPC directly (decoupled from `ffprobe`), matching chapter titles against `source_utils.chapter_title_matches_intro()` / `chapter_title_matches_outro()`.
2. **Tier 2 (Pre-Probed Container Chapters)**: Pure-Python HTTP Range EBML/MKV & MP4 ISO BMFF parser in [`ui/chapter_extractor.py`](../resources/lib/ui/chapter_extractor.py) (zero external binaries, 64 KB LRU chunks, strict 2 MB download budget), with optional `ffprobe` binary fallback in [`ui/ffprobe_chapters.py`](../resources/lib/ui/ffprobe_chapters.py).
3. **Tier 3 (Community Timestamp APIs + Series Offset)**: Queries `AniSkip` -> `Anime-Skip` -> `IntroDB` (plus HiAnime/AniKoto embed skip windows) for `(mal_id, episode, duration)`, then shifts start/end timestamps by per-series `intro_offset_s` and `outro_offset_s` from `series_overrides`.

### 4.2 4-Tag Episode Classification & Filler Auto-Skip Pipeline
Episodes are classified in [`endpoints/anime_filler.py`](../resources/lib/endpoints/anime_filler.py) and badged in [`indexers/__init__.py`](../resources/lib/indexers/__init__.py). During playback, `WatchlistPlayer` uses `_load_merged_filler_map()` (merging offline `mappings.db:filler_ranges` with `indexers.get_show_filler_data()`), `_get_next_playable_episode()` (for background pre-scrape and UpNext), and `_ensure_otaku_playlist()` / `build_playlist()` to filter skipped episodes cleanly. For shows with sparse filler lists, any unlisted episode defaults to **`Canon`** (`[CANON]`).

| Episode Tag & Badge | Raw `filler` DB Value | `Highlight Only` (`off`/`default`) | `Skip Filler & Recap` (`skip`) | `Skip All Including Mixed` (`skip_mixed`) |
|---|---|---|---|---|
| **`[CANON]`** (Green) | `'Canon'`, `'Manga Canon'`, `'Anime Canon'` | Play normally | Play normally | Play normally |
| **`[MIXED]`** (Gold) | `'Mixed Canon/Filler'` | Play normally | Play normally | **Auto-skip to next playable episode** |
| **`[FILLER]`** (Red) | `'Filler'` | Play normally | **Auto-skip to next playable episode** | **Auto-skip to next playable episode** |
| **`[RECAP]`** (Orange) | `'Recap'` | Play normally | **Auto-skip to next playable episode** | **Auto-skip to next playable episode** |

---

## 5. Multi-Tracker Conflict Resolution, Circuit Breaker & Connectivity Gate

### 5.1 Multi-Tracker Watchlist Conflict Resolution ([`WatchlistFlavor/__init__.py`](../resources/lib/WatchlistFlavor/__init__.py))
When multiple trackers (`MAL`, `AniList`, `Kitsu`, `Simkl`) are enabled simultaneously:
- **`0 = highest_progress` (Default)**: Selects $\max(\text{eps\_watched})$ across all linked trackers so progress recorded on another device is never overwritten.
- **`1 = primary_wins`**: Always trusts the progress and status of the first enabled / primary display flavor.
- **`2 = latest_updated`**: Selects the record with the newest upstream `updated_at` timestamp (tie-broken by highest episode count).
- **Durable Retry Queue (`scrobble_retry_queue`)**: Failed scrobble mutations increment `attempts`, compute exponential backoff $\Delta t = \min(3600,\ 60 \times 2^{\text{attempts} - 1})$ (or respect `Retry-After` if larger, capped at `3600s`), prune exhausted entries after `attempts >= 5`, and automatically purge rows belonging to disabled services.

### 5.2 3-Tier `AdaptiveCircuitBreaker` & `ConnectivityGate`
Both live as zero-plugin-dependency shared leaf modules under `service.kanso`:
- **`AdaptiveCircuitBreaker`** ([`kanso_service/circuit_breaker.py`](../../service.kanso/resources/lib/kanso_service/circuit_breaker.py), persisted in `Window(10000)` `kanso.circuit_breaker`):
  - **`CLOSED`**: Normal operation. Consecutive timeouts / 5xx / unsolvable WAF errors increment `failures`.
  - **`OPEN` (Escalating Cooldown Tiers)**: Trips when `failures >= failure_threshold` (default `3`), on HTTP `429`, or on failed `HALF_OPEN` probe (and immediately on hard Cloudflare IP blocks):
    - **Tier 1**: `300s` (5 minutes)
    - **Tier 2**: `900s` (15 minutes)
    - **Tier 3**: `3600s` (60 minutes)
  - **`HALF_OPEN`**: Once cooldown expires, allows a single recovery probe; success resets to `CLOSED` (clears failures/trips), while failure escalates to the next `OPEN` tier.
- **`ConnectivityGate`** ([`kanso_service/connectivity.py`](../../service.kanso/resources/lib/kanso_service/connectivity.py), persisted in `Window(10000)` `kanso.dns_gate_until`):
  - Trips a shared **15-second** outbound fast-fail gate when `>= 2` distinct hostnames hit DNS/network-unreachable errors within `5.0s` (or when a single DNS failure coincides with a failed port-443/53 TCP probe to `cloudflare-dns.com:443`, `www.gstatic.com:443`, `1.1.1.1:443`, `1.1.1.1:53`).
  - Shields `AdaptiveCircuitBreaker`: when `is_dns_or_network_drop(exc)` or `is_connectivity_gate_tripped()` is true, `AdaptiveCircuitBreaker.record_failure()` skips cooldown escalation so transient Wi-Fi/router/DNS blips never falsely ban healthy providers.
