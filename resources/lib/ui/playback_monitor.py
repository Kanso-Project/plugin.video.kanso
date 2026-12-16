# -*- coding: utf-8 -*-
"""
    Kanso Add-on - Playback Monitoring, Stream Selection, Filler & Scene-Marker Helpers
    Extracted from ui/player.py (Wave 3) behind backwards-compatible re-exports
    while preserving all WatchlistPlayer instance state and mock targets.
"""

import re
import xbmc

from resources.lib import indexers
from resources.lib.ui import control, database, source_utils


# ═══════════════════════════════════════════════════════════════════════════
#  Intelligent Audio & Subtitle Track Selection Heuristics
# ═══════════════════════════════════════════════════════════════════════════

SIGNS_SUBTITLE_KEYWORDS = ('signs', 'songs', 's&s', 's/s', 's & s', 's_s', 'forced')
DIALOG_SUBTITLE_KEYWORDS = ('dialogue', 'dialog', 'full', 'main', 'complete')

LANGUAGE_SYNONYMS = {
    'eng': {'eng', 'en', 'en-us', 'en-gb', 'en-au', 'en-ca', 'english'},
    'jpn': {'jpn', 'ja', 'ja-jp', 'japanese', 'jap'},
    'spa': {'spa', 'es', 'es-es', 'es-419', 'es-la', 'es-mx', 'spanish', 'español', 'espanol'},
    'fre': {'fre', 'fra', 'fr', 'fr-fr', 'fr-ca', 'french', 'français', 'francais'},
    'ger': {'ger', 'deu', 'de', 'de-de', 'de-at', 'de-ch', 'german', 'deutsch'},
    'ita': {'ita', 'it', 'it-it', 'italian', 'italiano'},
    'dut': {'dut', 'nld', 'nl', 'nl-nl', 'dutch', 'nederlands'},
    'rus': {'rus', 'ru', 'ru-ru', 'russian', 'русский'},
    'por': {'por', 'pt', 'pt-pt', 'pt-br', 'portuguese', 'português', 'portugues'},
    'kor': {'kor', 'ko', 'ko-kr', 'korean', '한국어'},
    'chi': {'chi', 'zho', 'zh', 'zh-cn', 'zh-tw', 'zh-hans', 'zh-hant', 'chinese', '中文'},
    'ara': {'ara', 'ar', 'arabic', 'العربية'},
    'hin': {'hin', 'hi', 'hindi', 'हिन्दी'},
    'tur': {'tur', 'tr', 'turkish', 'türkçe'},
    'pol': {'pol', 'pl', 'polish', 'polski'},
    'swe': {'swe', 'sv', 'swedish', 'svenska'},
    'nor': {'nor', 'no', 'norwegian', 'norsk'},
    'dan': {'dan', 'da', 'danish', 'dansk'},
    'fin': {'fin', 'fi', 'finnish', 'suomi'},
}

_SERIES_SUB_IDX_MAP = {
    'none': 0, 'eng': 1, 'en': 1, 'jpn': 2, 'ja': 2, 'spa': 3, 'es': 3,
    'fre': 4, 'fra': 4, 'fr': 4, 'ger': 5, 'deu': 5, 'de': 5,
    'ita': 6, 'it': 6, 'dut': 7, 'nld': 7, 'nl': 7, 'rus': 8, 'ru': 8,
    'por': 9, 'pt': 9, 'kor': 10, 'ko': 10, 'chi': 11, 'zho': 11, 'zh': 11,
    'ara': 12, 'ar': 12, 'hin': 13, 'hi': 13, 'tur': 14, 'tr': 14,
    'pol': 15, 'pl': 15, 'swe': 16, 'sv': 16, 'nor': 17, 'no': 17,
    'dan': 18, 'da': 18, 'fin': 19, 'fi': 19,
}


def is_language_match(stream_lang, stream_name, target_lang):
    """
    Check if a stream's language code or name matches the target language.
    Handles Kodi 22 BCP 47 (en, ja, fr), ISO 639-2 (eng, jpn, fra), and full language names.
    """
    if not target_lang:
        return False
    target = target_lang.lower().strip()

    # Find the synonym set for the target
    synonyms = LANGUAGE_SYNONYMS.get(target)
    if not synonyms:
        for _, syns in LANGUAGE_SYNONYMS.items():
            if target in syns:
                synonyms = syns
                break
        else:
            synonyms = {target}

    s_lang = (stream_lang or '').lower().strip()
    s_lang_prefix = s_lang.split('-')[0].split('_')[0] if s_lang else ''

    if s_lang in synonyms or (s_lang_prefix and s_lang_prefix in synonyms):
        return True

    # Try Kodi C++ native ISO 639-2 language normalization (PR #497)
    if s_lang:
        try:
            if hasattr(xbmc, 'convertLanguage') and hasattr(xbmc, 'ISO_639_2'):
                c_target = str(xbmc.convertLanguage(target, xbmc.ISO_639_2) or '').lower().strip()
                c_stream = str(xbmc.convertLanguage(s_lang, xbmc.ISO_639_2) or '').lower().strip()
                if c_target and c_stream and c_target == c_stream:
                    return True
        except Exception:
            pass

    s_name = (stream_name or '').lower().strip()
    if s_name:
        for syn in synonyms:
            if len(syn) > 2 and syn in s_name:
                return True

    return False


def score_subtitle_stream(sub, target_mode='dialog', preferred_lang='eng', custom_keyword='', preferred_type='isdefault'):
    """
    Score a subtitle stream candidate for intelligent selection.

    :param sub: dict containing 'index', 'name', 'language', 'isdefault', 'isforced', 'isimpaired'
    :param target_mode: 'dialog', 'signs', 'custom', or None
    :param preferred_lang: e.g. 'eng', 'jpn'
    :param custom_keyword: string keyword when target_mode == 'custom'
    :param preferred_type: 'isdefault', 'isforced', 'isimpaired'
    :return: integer score
    """
    sub_lang = (sub.get('language') or '').lower()
    sub_name = (sub.get('name') or '').lower()
    is_default = bool(sub.get('isdefault', False))
    is_forced = bool(sub.get('isforced', False))
    is_impaired = bool(sub.get('isimpaired', False))

    score = 0

    # 1. Preferred Language Match (handles Kodi 22 BCP 47 'en', 'ja', 'pt-br', etc.)
    if preferred_lang and is_language_match(sub_lang, sub_name, preferred_lang):
        # Exact BCP 47 tag match receives higher priority (+1200) over generic language family match (+1000)
        if preferred_lang.lower().strip() == sub_lang.strip():
            score += 1200
        else:
            score += 1000
    elif sub_lang:
        # Penalize non-matching languages when preferred_lang is specified
        score -= 200

    has_signs = any(kw in sub_name for kw in SIGNS_SUBTITLE_KEYWORDS) or is_forced
    has_dialog = any(kw in sub_name for kw in DIALOG_SUBTITLE_KEYWORDS)

    # 2. Target Mode Evaluation
    if target_mode == 'dialog':
        if has_signs:
            score -= 500  # Strong penalty: reject Signs & Songs when Full Dialogue is desired
        elif has_dialog:
            score += 200  # Explicitly marked as dialogue / full
        else:
            score += 100  # Clean unmarked track (e.g. "English" or "") is standard dialogue

        if is_impaired:
            score -= 50  # Deprioritize SDH / impaired unless requested

    elif target_mode == 'signs':
        if has_signs:
            score += 200  # Explicit Signs & Songs / Forced track
        elif has_dialog:
            score -= 500  # Reject Full Dialogue when Signs & Songs is desired
        else:
            score -= 100  # Clean track without signs marker is unlikely to be signs-only

    elif target_mode == 'custom':
        custom_kw = (custom_keyword or '').lower().strip()
        if custom_kw and custom_kw in sub_name:
            score += 250
        elif custom_kw:
            score -= 100

    # 3. Type Attribute Modifiers (Tie-Breaker / Minor preference)
    if preferred_type and sub.get(preferred_type, False):
        score += 10

    # 3b. External Subtitle Preference (C-11): prefer addon-downloaded .vtt/.srt over in-manifest HLS streams on ties
    is_external = bool(sub.get('isexternal', False)) or 'temporarysubs' in sub_name or '(external)' in sub_name
    if is_external:
        score += 25

    # 4. Default Container Flag (Tie-Breaker Only)
    if is_default:
        score += 5

    return score


def select_subtitle_stream(subtitle_streams, target_mode='dialog', preferred_lang='eng', custom_keyword='', preferred_type='isdefault'):
    """
    Select the optimal subtitle stream index from available streams.
    Returns the integer index of the selected stream, or None if no streams available.
    """
    if not subtitle_streams:
        return None

    scored = []
    for idx, sub in enumerate(subtitle_streams):
        stream_index = sub.get('index', idx)
        score = score_subtitle_stream(
            sub,
            target_mode=target_mode,
            preferred_lang=preferred_lang,
            custom_keyword=custom_keyword,
            preferred_type=preferred_type,
        )
        scored.append((score, stream_index))

    # Sort descending by score; on ties, preserve earlier stream index
    scored.sort(key=lambda item: (-item[0], item[1]))
    if scored[0][0] < 0:
        return None
    return scored[0][1]


def resolve_series_playback_overrides(series_override):
    """Parse a per-series override profile row into normalized WatchlistPlayer field overrides."""
    resolved = {}
    if not isinstance(series_override, dict):
        return resolved

    ov_audio = (series_override.get('audio_lang') or '').lower()
    if ov_audio in ('jpn', 'ja', 'japanese', 'sub'):
        resolved['preferred_audio'] = 0
    elif ov_audio in ('eng', 'en', 'english', 'dub'):
        resolved['preferred_audio'] = 1

    ov_sub = (series_override.get('sub_lang') or '').lower()
    if ov_sub in _SERIES_SUB_IDX_MAP:
        resolved['preferred_subtitle_setting'] = _SERIES_SUB_IDX_MAP[ov_sub]

    ov_mode = (series_override.get('sub_mode') or '').lower()
    if ov_mode == 'dialog':
        resolved['preferred_subtitle_keyword'] = 1
    elif ov_mode == 'signs':
        resolved['preferred_subtitle_keyword'] = 2
    elif ov_mode == 'smart':
        resolved['preferred_subtitle_keyword'] = 4

    try:
        ov_in_off = int(series_override.get('intro_offset_s') or 0)
        if ov_in_off != 0:
            resolved['skipintro_offset'] = ov_in_off
    except (ValueError, TypeError):
        pass

    try:
        ov_out_off = int(series_override.get('outro_offset_s') or 0)
        if ov_out_off != 0:
            resolved['skipoutro_offset'] = ov_out_off
    except (ValueError, TypeError):
        pass

    return resolved


# ═══════════════════════════════════════════════════════════════════════════
#  Filler Skip Evaluation & Next Playable Episode
# ═══════════════════════════════════════════════════════════════════════════

def resolve_filler_skip_flags(series_override=None):
    """Return (should_skip_filler, should_skip_mixed) honoring Series Playback Profile over global settings."""
    ov_skip_filler = ''
    if isinstance(series_override, dict):
        ov_skip_filler = (series_override.get('skip_filler_mode') or '').lower()
    if ov_skip_filler in ('skip_mixed', 'mixed', 'all'):
        return True, True
    if ov_skip_filler in ('skip', 'skip_strict', 'true', 'on', 'enabled'):
        return True, False
    if ov_skip_filler in ('off', 'false', 'disabled', 'keep'):
        return False, False
    return (
        control.getBool('smartplay.skip_filler', default=False),
        control.getBool('smartplay.skip_mixed_filler', default=False),
    )


def load_merged_filler_map(mal_id, upcoming_episodes):
    """Return {ep_num: filler_tag} combining DB filler_ranges and indexers.get_show_filler_data."""
    merged = {}
    try:
        merged.update(database.get_mapping_filler_map(mal_id) or {})
    except Exception:
        pass
    if any(not ep.get('filler') and int(ep.get('number') or 0) not in merged for ep in (upcoming_episodes or [])):
        try:
            show_row = database.get_show(mal_id)
            kodi_meta = database.loads(show_row.get('kodi_meta')) if isinstance(show_row, dict) and show_row.get('kodi_meta') else {}
            idx_map = indexers.get_show_filler_data(mal_id, kodi_meta if isinstance(kodi_meta, dict) else {}) or {}
            for k, v in idx_map.items():
                try:
                    ep_k = int(k)
                except (TypeError, ValueError):
                    continue
                if ep_k not in merged and v:
                    merged[ep_k] = v
        except Exception:
            pass
    return merged


def is_skipped_filler_episode(ep_row, filler_map, should_skip_filler, should_skip_mixed):
    """Return True if *ep_row* is a filler/recap (or mixed when enabled) episode that should be skipped."""
    if not should_skip_filler:
        return False
    try:
        ep_num = int(ep_row.get('number') or 0)
    except (TypeError, ValueError, AttributeError):
        ep_num = 0
    tag = str(ep_row.get('filler') or '').strip()
    if not tag and filler_map and ep_num:
        tag = str(filler_map.get(ep_num) or '').strip()
    low = re.sub(r'\[/?COLOR[^\]]*\]|\[/?B\]', '', tag).strip().lower()
    if not low:
        return False
    if 'mixed' in low or 'canon/filler' in low:
        return should_skip_mixed
    if 'recap' in low or 'filler' in low:
        return True
    return False


def get_next_playable_episode(current_ep: int, episodes, mal_id, series_override=None, filler_loader=None) -> int:
    """Return the next non-skipped episode number after *current_ep* honoring skip_filler_mode."""
    should_skip_filler, should_skip_mixed = resolve_filler_skip_flags(series_override)
    if not should_skip_filler or not episodes:
        return current_ep + 1
    upcoming = sorted(
        [ep for ep in episodes if int(ep.get('number') or 0) > current_ep],
        key=lambda ep: int(ep.get('number') or 0),
    )
    if not upcoming:
        return current_ep + 1
    loader = filler_loader or (lambda eps: load_merged_filler_map(mal_id, eps))
    filler_map = loader(upcoming)
    for ep in upcoming:
        if not is_skipped_filler_episode(ep, filler_map, should_skip_filler, should_skip_mixed):
            try:
                return int(ep.get('number') or (current_ep + 1))
            except (TypeError, ValueError):
                return current_ep + 1
    return current_ep + 1


# ═══════════════════════════════════════════════════════════════════════════
#  Playback State & Failover Decision Evaluators
# ═══════════════════════════════════════════════════════════════════════════

def resolve_resume_target_file(path, playing_file, mal_id, episode):
    """Return a safe non-HTTP(S) file path for Files.SetFileDetails (prevents EOF CCurlFile::Stat HTTP 22 errors)."""
    target_file = path or playing_file or ''
    if not target_file:
        return ''
    if str(target_file).lower().startswith(('http://', 'https://')):
        if mal_id and episode is not None and str(episode) != '':
            return f"plugin://{control.ADDON_ID}/play/{mal_id}/{episode}"
        return ''
    return str(target_file)


def should_attempt_premature_eof_failover(user_stopped_or_errored, failover_triggered, total_time, current_time):
    """Return True if playback ended prematurely in the middle of a stream and qualifies for NF-11 failover."""
    total = total_time or 0
    cur = current_time or 0
    return (
        not user_stopped_or_errored
        and not failover_triggered
        and total > 120
        and 15 < cur < (total * 0.85)
    )


def should_show_outro_dialog(skipoutro_aniskip, skipoutro_aniskip_auto, skipoutro_start, current_time, time_remaining, playnext_time):
    """Determine if an outro-skip or playing-next dialog should trigger at the current playback position."""
    if skipoutro_aniskip and not skipoutro_aniskip_auto:
        return current_time >= skipoutro_start and skipoutro_start > 0
    elif not skipoutro_aniskip and playnext_time > 0:
        return time_remaining <= playnext_time
    return False


def evaluate_stagnant_stall(is_paused, total_time, current_pos, last_pos, stagnant_cycles, threshold=6):
    """Update mid-stream buffer stall watchdog counters and return (new_cycles, new_last_pos, should_failover)."""
    if not is_paused and (total_time or 0) > 120 and abs(current_pos - last_pos) < 1:
        cycles = stagnant_cycles + 1
        if cycles >= threshold:
            return cycles, last_pos, True
        return cycles, last_pos, False
    return 0, current_pos, False


# ═══════════════════════════════════════════════════════════════════════════
#  Chapter Parsing, Skip Window Extraction & NF-14 Scene Markers
# ═══════════════════════════════════════════════════════════════════════════

def parse_kodi_chapters(raw_ch, total_time=0, default_title_prefix=False):
    """Normalize Kodi Player.GetChapters JSON-RPC items into chronological {'title', 'start', 'end'} dicts."""
    parsed = []
    for idx, ch in enumerate(raw_ch or (), 1):
        if not isinstance(ch, dict):
            continue
        fallback_title = f"Chapter {idx}" if default_title_prefix else ''
        ch_title = ch.get('title') or ch.get('name') or fallback_title
        ch_time = ch.get('time')
        if isinstance(ch_time, dict):
            s_time = (
                float(ch_time.get('hours', 0) or 0) * 3600.0
                + float(ch_time.get('minutes', 0) or 0) * 60.0
                + float(ch_time.get('seconds', 0) or 0)
                + (float(ch_time.get('milliseconds', 0) or 0) / 1000.0)
            )
        elif isinstance(ch_time, (int, float)):
            s_time = float(ch_time)
        else:
            s_time = 0.0
        parsed.append({'title': ch_title, 'start': s_time, 'end': 0.0})

    parsed.sort(key=lambda x: x['start'])
    total = float(total_time or 0)
    for idx in range(len(parsed)):
        if idx + 1 < len(parsed):
            parsed[idx]['end'] = parsed[idx + 1]['start']
        elif total > parsed[idx]['start'] or (not default_title_prefix and total > 0):
            parsed[idx]['end'] = total
    return parsed


def extract_chapter_skip_windows(
    chapters,
    total_time,
    skipintro_offset=0,
    skipoutro_offset=0,
    want_intro=True,
    want_outro=True,
):
    """Extract highest-confidence intro and outro skip windows from demuxer/ffprobe chapters."""
    result = {'intro': None, 'outro': None}
    if not chapters or not total_time:
        return result

    total = float(total_time)
    max_end = total + 5.0

    if want_intro:
        intro_cap = max(600.0, total * 0.25)
        intro_candidates = []
        for ch in sorted(chapters, key=lambda c: float(c.get('start', 0) or 0)):
            title = ch.get('title') or ''
            if not source_utils.chapter_title_matches_intro(title):
                continue
            start = max(0.0, float(ch.get('start', 0)) + skipintro_offset)
            end = float(ch.get('end', 0)) + skipintro_offset
            if end <= start:
                end = start + 90.0
            duration = end - start
            if (
                0 <= start < end <= max_end
                and duration >= 4.0
                and duration <= 360.0
                and start <= intro_cap
            ):
                score = getattr(source_utils, 'score_intro_chapter', lambda t, d: 50)(title, duration)
                intro_candidates.append({
                    'title': title,
                    'start': round(start, 2),
                    'end': round(end, 2),
                    'score': score,
                    'raw_start': float(ch.get('start', 0) or 0),
                })

        if intro_candidates:
            result['intro'] = max(intro_candidates, key=lambda c: (c['score'], -c['raw_start']))

    if want_outro:
        preview_only_markers = (
            'next episode',
            'next time',
            '次回予告',
            'episode preview',
            'web preview',
        )
        outro_candidates = []
        for ch in sorted(chapters, key=lambda c: float(c.get('start', 0) or 0)):
            title = ch.get('title') or ''
            if not source_utils.chapter_title_matches_outro(title):
                continue
            st = float(ch.get('start', 0) or 0)
            if st < total * 0.45:
                continue
            tlow = title.lower()
            if any(m in tlow for m in preview_only_markers) and not any(
                k in tlow for k in ('ending', 'credit', 'nced', 'エンディング')
            ):
                continue
            outro_candidates.append(ch)

        if outro_candidates:
            outro_ch = outro_candidates[0]
            title = outro_ch.get('title') or ''
            start = max(0.0, float(outro_ch.get('start', 0)) + skipoutro_offset)
            end = float(outro_ch.get('end', 0)) + skipoutro_offset
            if end <= start:
                end = total
            if total > 10.0 and end > total:
                clamped_end = total - 0.5
                if clamped_end > start:
                    end = clamped_end
            duration = end - start
            if (
                start < end <= max_end
                and duration >= 4.0
                and duration <= 600.0
                and start >= total * 0.4
            ):
                result['outro'] = {
                    'title': title,
                    'start': round(start, 2),
                    'end': round(end, 2),
                }

    # Fallback heuristic for generic unnamed anime chapters (e.g. "Chapter 01..06")
    if 1080.0 <= total <= 1800.0 and len(chapters) >= 4:
        sorted_chs = sorted(chapters, key=lambda c: float(c.get('start', 0) or 0))
        if want_intro and not result['intro']:
            for ch in sorted_chs:
                st_raw = float(ch.get('start', 0) or 0)
                en_raw = float(ch.get('end', 0) or 0)
                dur = en_raw - st_raw
                if 0.0 <= st_raw <= 240.0 and 80.0 <= dur <= 115.0:
                    st = max(0.0, st_raw + skipintro_offset)
                    en = en_raw + skipintro_offset
                    if en > st:
                        result['intro'] = {
                            'title': ch.get('title') or 'Chapter',
                            'start': round(st, 2),
                            'end': round(en, 2),
                            'score': 40,
                            'raw_start': st_raw,
                        }
                        break

        if want_outro and not result['outro']:
            for ch in reversed(sorted_chs):
                st_raw = float(ch.get('start', 0) or 0)
                en_raw = float(ch.get('end', 0) or 0)
                if en_raw <= st_raw:
                    en_raw = total
                dur = en_raw - st_raw
                if st_raw >= total * 0.80 and (total - en_raw) <= 120.0 and 80.0 <= dur <= 115.0:
                    st = max(0.0, st_raw + skipoutro_offset)
                    en = en_raw + skipoutro_offset
                    if total > 10.0 and en > total:
                        en = round(total - 0.5, 2)
                    if en > st:
                        result['outro'] = {
                            'title': ch.get('title') or 'Chapter',
                            'start': round(st, 2),
                            'end': round(en, 2),
                        }
                        break

    return result


def find_contiguous_skip_end(markers, current_time, default_end):
    """Extend intro skip target if contiguous Recap + Intro segments sit back-to-back."""
    if not markers:
        return None
    cur = float(current_time or 0)
    cur_marker = None
    for m in markers:
        if m['start'] - 2 <= cur <= m['end']:
            cur_marker = m
            break
    if not cur_marker or cur_marker.get('kind') not in ('recap', 'intro'):
        return None
    end_target = float(cur_marker.get('end') or default_end or 0)
    for m in markers:
        if m['start'] >= cur_marker['end'] - 1 and m['start'] - end_target <= 12.0 and m.get('kind') in ('recap', 'intro'):
            end_target = max(end_target, float(m.get('end') or end_target))
    return round(end_target, 2) if end_target > (default_end or 0) else None


def _classify_chapter_kind(title):
    low = str(title or '').strip().lower()
    if any(k in low for k in ('prologue', 'cold open', 'before title', '序章')):
        return 'prologue'
    if any(k in low for k in ('recap', 'previously', 'あらすじ')):
        return 'recap'
    if source_utils.chapter_title_matches_intro(low):
        return 'intro'
    if any(k in low for k in ('preview', 'next episode', 'next time', '次回予告')):
        return 'preview'
    if any(k in low for k in ('post credit', 'post-credit', 'epilogue', 'omake')):
        return 'post_credits'
    if source_utils.chapter_title_matches_outro(low):
        return 'outro'
    return 'chapter'


def build_scene_markers(
    chapters,
    aniskip_start=0,
    aniskip_end=0,
    aniskip_source='',
    outro_start=0,
    outro_end=0,
    outro_source='',
    recap_start=0,
    recap_end=0,
    post_credits_start=0,
    post_credits_end=0,
    total_time=0,
):
    """Merge demuxer chapters with AniSkip/Anime-Skip/IntroDB bounds into chronological scene markers."""
    markers = []
    for idx, ch in enumerate(chapters or (), 1):
        if not isinstance(ch, dict):
            continue
        start = max(0.0, float(ch.get('start', 0) or 0))
        end = float(ch.get('end', 0) or 0)
        if end <= start and total_time and idx == len(chapters):
            end = float(total_time)
        title = str(ch.get('title') or f"Chapter {idx}").strip()
        markers.append({
            'title': title,
            'start': round(start, 2),
            'end': round(max(start, end), 2),
            'kind': _classify_chapter_kind(title),
            'source': 'chapter',
        })

    api_windows = []
    if aniskip_end and float(aniskip_end) > float(aniskip_start or 0):
        api_windows.append((float(aniskip_start or 0), float(aniskip_end), 'Opening', 'intro', aniskip_source or 'aniskip'))
    if outro_end and float(outro_end) > float(outro_start or 0):
        api_windows.append((float(outro_start or 0), float(outro_end), 'Ending', 'outro', outro_source or 'aniskip'))
    if recap_end and float(recap_end) > float(recap_start or 0):
        api_windows.append((float(recap_start or 0), float(recap_end), 'Recap', 'recap', 'introdb'))
    if post_credits_end and float(post_credits_end) > float(post_credits_start or 0):
        api_windows.append((float(post_credits_start or 0), float(post_credits_end), 'Post-Credits', 'post_credits', 'introdb'))

    for w_start, w_end, w_title, w_kind, w_src in api_windows:
        if w_src == 'chapter':
            continue
        target_m = None
        for m in markers:
            if m['kind'] == w_kind:
                target_m = m
                break
        if target_m is None:
            for m in markers:
                if m['kind'] == 'chapter' and abs(m['start'] - w_start) <= 12.0:
                    target_m = m
                    break
        if target_m is not None:
            target_m['kind'] = w_kind
            target_m['start'] = round(w_start, 2)
            target_m['end'] = round(w_end, 2)
            if w_src not in target_m['source']:
                target_m['source'] = f"{target_m['source']}+{w_src}"
        else:
            markers.append({
                'title': w_title,
                'start': round(w_start, 2),
                'end': round(w_end, 2),
                'kind': w_kind,
                'source': w_src,
            })

    markers.sort(key=lambda m: (m['start'], m['end']))
    return markers


def find_next_scene_marker(markers, current_time, min_step=2.0):
    """Return earliest marker starting cleanly ahead of *current_time*."""
    cur = float(current_time or 0)
    for m in sorted(markers or (), key=lambda x: float(x.get('start', 0) or 0)):
        if float(m.get('start', 0) or 0) > cur + float(min_step):
            return m
    return None


def find_prev_scene_marker(markers, current_time, restart_threshold=4.0):
    """Return previous marker before *current_time* (or start of current marker if past threshold)."""
    cur = float(current_time or 0)
    ordered = sorted(markers or (), key=lambda x: float(x.get('start', 0) or 0))
    prior = [m for m in ordered if float(m.get('start', 0) or 0) < cur - float(restart_threshold)]
    if prior:
        return prior[-1]
    return ordered[0] if ordered else None


def format_scene_marker_label(marker):
    """Format a compact [MM:SS] Title (Source) display string for jump menus."""
    start_s = max(0, int(float(marker.get('start', 0) or 0)))
    mm, ss = divmod(start_s, 60)
    title = str(marker.get('title') or 'Scene').strip()
    src = str(marker.get('source') or 'chapter').upper()
    return f"[{mm:02d}:{ss:02d}] {title} ({src})"


def fetch_live_scene_markers():
    """Return active scene markers from playerWindow, or fall back to live Kodi Player.GetChapters."""
    if not control.getBool('smartplay.scene_markers', default=True):
        return []
    raw = control.playerWindow.getProperty('kanso.scene_markers')
    if raw:
        parsed = control.loads_json(raw, default=[])
        if isinstance(parsed, list) and parsed:
            return parsed
    try:
        active_res = control.jsonrpc({'jsonrpc': '2.0', 'method': 'Player.GetActivePlayers', 'id': 1})
        active_players = (active_res or {}).get('result') or []
        vid_players = [ap for ap in active_players if ap.get('type') == 'video']
        pid = (vid_players or active_players or [{}])[0].get('playerid', 1)
        res = control.jsonrpc({'jsonrpc': '2.0', 'method': 'Player.GetChapters', 'params': {'playerid': pid}, 'id': 1})
        raw_ch = ((res or {}).get('result') or {}).get('chapters') or []
        control.log(f"SceneMarkers: live pid={pid!r} active={active_players!r} raw_ch={len(raw_ch)}", 'info')
        total_time = 0.0
        try:
            total_time = float(xbmc.Player().getTotalTime() or 0)
        except Exception:
            total_time = 0.0
        parsed_ch = parse_kodi_chapters(raw_ch, total_time=total_time, default_title_prefix=True)
        return build_scene_markers(parsed_ch, total_time=total_time)
    except Exception as e:
        control.log(f"SceneMarkers: fetch_live_scene_markers failed: {e}", 'warning')
        return []


def handle_scene_marker_action(action='menu'):
    """Execute next/prev/intro/outro step or interactive chapter jump dialog for active player."""
    markers = fetch_live_scene_markers()
    if not markers:
        control.log(f"SceneMarkers: No scene markers or chapters found for action={action!r}", 'info')
        control.notify(control.ADDON_NAME, "No scene markers or chapters found for current video", time=3000, sound=False)
        return False

    p = xbmc.Player()
    if not p.isPlaying():
        control.log(f"SceneMarkers: No active video playback for action={action!r}", 'info')
        control.notify(control.ADDON_NAME, "No active video playback", time=2500, sound=False)
        return False

    try:
        cur_time = float(p.getTime() or 0)
    except Exception:
        cur_time = 0.0

    act = str(action or 'menu').strip().lower()
    target = None
    if act == 'next':
        target = find_next_scene_marker(markers, cur_time)
    elif act == 'prev':
        target = find_prev_scene_marker(markers, cur_time)
    elif act in ('intro', 'outro', 'recap'):
        for m in markers:
            if m.get('kind') == act:
                target = {'start': float(m.get('end') or m.get('start') or 0), 'title': f"Skip {m.get('title')}"}
                break
    else:
        labels = [format_scene_marker_label(m) for m in markers]
        pick = control.select_dialog(f"{control.ADDON_NAME}: Jump to Scene / Chapter", labels)
        if pick < 0 or pick >= len(markers):
            return False
        target = markers[pick]

    if not target:
        control.log(f"SceneMarkers: No {act!r} target remaining at {cur_time:.1f}s (markers={len(markers)})", 'info')
        control.notify(control.ADDON_NAME, f"No {act} scene marker remaining", time=2500, sound=False)
        return False

    seek_pos = max(0.0, float(target.get('start', 0) or 0))
    p.seekTime(seek_pos)
    mm, ss = divmod(int(seek_pos), 60)
    control.playerWindow.setProperty('kanso.current_scene_marker', str(target.get('title') or ''))
    control.log(f"SceneMarkers: action={act!r} from={cur_time:.1f}s -> {target.get('title')!r} ({seek_pos:.1f}s)", 'info')
    control.notify(control.ADDON_NAME, f"Scene: {target.get('title', 'Chapter')} ({mm:02d}:{ss:02d})", time=2500, sound=False)
    return True


# ═══════════════════════════════════════════════════════════════════════════
#  Kodi Native Video Bookmarks (CBookmark::STANDARD, type=0) Sync Helpers
# ═══════════════════════════════════════════════════════════════════════════

_KODI_BOOKMARK_KIND_PRIORITY = {
    'post_credits': 70,
    'intro_end': 60,
    'intro_start': 50,
    'outro_start': 40,
    'outro_end': 30,
    'recap_start': 20,
    'recap_end': 10,
}


def build_kodi_bookmark_entries(
    intro_start=0,
    intro_end=0,
    outro_start=0,
    outro_end=0,
    recap_start=0,
    recap_end=0,
    post_credits_start=0,
    post_credits_end=0,
    total_time=0,
    badge_path_fn=None,
):
    """Build chronologically sorted, deduplicated Kodi type=0 bookmark entries with badge thumbs."""
    from resources.lib.ui import kodi_video_db

    resolver = badge_path_fn or kodi_video_db.get_bookmark_badge_path
    total_s = max(0.0, float(total_time or 0.0))

    raw = []

    r_start = float(recap_start or 0.0)
    r_end = float(recap_end or 0.0)
    i_start = float(intro_start or 0.0)
    i_end = float(intro_end or 0.0)
    o_start = float(outro_start or 0.0)
    o_end = float(outro_end or 0.0)
    pc_start = float(post_credits_start or 0.0)
    _ = post_credits_end  # reserved for callers passing full segment bounds

    if r_end > r_start:
        if r_start >= 3.0:
            raw.append(('recap_start', r_start))
        if not (i_end > i_start and abs(r_end - i_start) <= 5.0):
            raw.append(('recap_end', r_end))

    if i_end > i_start:
        if i_start >= 3.0:
            raw.append(('intro_start', i_start))
        if total_s <= 0.0 or i_end < total_s - 2.0:
            raw.append(('intro_end', i_end))

    if o_start > 0.0 and o_end > o_start:
        raw.append(('outro_start', o_start))
        near_post_credits = pc_start > 0.0 and abs(o_end - pc_start) <= 5.0
        before_eof = total_s <= 0.0 or o_end < total_s - 2.0
        if not near_post_credits and before_eof and (o_end - o_start) > 5.0:
            raw.append(('outro_end', o_end))

    if pc_start > 0.0 and (total_s <= 0.0 or pc_start < total_s - 2.0):
        raw.append(('post_credits', pc_start))

    raw.sort(key=lambda pair: (pair[1], -_KODI_BOOKMARK_KIND_PRIORITY.get(pair[0], 0)))

    deduped = []
    for kind, t_sec in raw:
        t_round = round(t_sec, 2)
        if deduped and abs(t_round - deduped[-1]['time']) <= 2.0:
            prev_prio = _KODI_BOOKMARK_KIND_PRIORITY.get(deduped[-1]['kind'], 0)
            cur_prio = _KODI_BOOKMARK_KIND_PRIORITY.get(kind, 0)
            if cur_prio > prev_prio:
                deduped[-1] = {
                    'kind': kind,
                    'time': t_round,
                    'thumb': str(resolver(kind) or ''),
                }
            continue
        deduped.append({
            'kind': kind,
            'time': t_round,
            'thumb': str(resolver(kind) or ''),
        })

    return deduped


def _extract_first_interval(res):
    if isinstance(res, dict) and res.get('results'):
        first = res['results'][0]
        if isinstance(first, dict) and isinstance(first.get('interval'), dict):
            iv = first['interval']
            if 'startTime' in iv and 'endTime' in iv:
                return float(iv['startTime']), float(iv['endTime'])
    return None


def fetch_skip_windows_for_bookmarks(mal_id, episode, provider='', budget_s=1.5, cache_only=False):
    """Fast cache-first + bounded-network skip window lookup for pre-playback Kodi bookmarks.

    Checks local cache.db (0ms via database.peek) across AniSkip, Anime-Skip, and IntroDB;
    on a cold miss when cache_only=False, runs the existing cached skip-API chain in a daemon
    worker capped to budget_s seconds (abort-aware) so playback startup is never blocked.
    """
    import threading
    from resources.lib.endpoints import aniskip, anime_skip, introdb
    from resources.lib.pages import EMBED_SKIP_PREFIXES

    result = {
        'intro_start': 0,
        'intro_end': 0,
        'outro_start': 0,
        'outro_end': 0,
        'recap_start': 0,
        'recap_end': 0,
        'post_credits_start': 0,
        'post_credits_end': 0,
        'timed_out': False,
    }
    if not mal_id:
        return result
    try:
        ep_num = int(episode or 1)
    except (TypeError, ValueError):
        return result

    skipintro_en = control.getBool('skipintro.aniskip.enable')
    skipoutro_en = control.getBool('skipoutro.aniskip.enable')
    animeskip_en = control.getBool('animeskip.enable', True)
    animeskip_key = control.getSetting('animeskip.apikey') or anime_skip.DEFAULT_CLIENT_ID
    animeskip_intro_en = control.getBool('skipintro.animeskip.enable', True)
    animeskip_outro_en = control.getBool('skipoutro.animeskip.enable', True)
    introdb_en = control.getBool('introdb.enable', True)
    introdb_intro_en = control.getBool('skipintro.introdb.enable', True)
    introdb_outro_en = control.getBool('skipoutro.introdb.enable', True)

    intro_offset = control.getInt('skipintro.aniskip.offset')
    outro_offset = control.getInt('skipoutro.aniskip.offset')
    series_override = database.get_series_override(mal_id)
    overrides = resolve_series_playback_overrides(series_override)
    if 'skipintro_offset' in overrides:
        intro_offset = overrides['skipintro_offset']
    if 'skipoutro_offset' in overrides:
        outro_offset = overrides['skipoutro_offset']

    if not (skipintro_en or skipoutro_en or introdb_en):
        return result

    def _apply_intro(start_s, end_s):
        if result['intro_end'] > result['intro_start']:
            return
        result['intro_start'] = max(0, int(start_s) + intro_offset)
        result['intro_end'] = int(end_s) + intro_offset

    def _apply_outro(start_s, end_s):
        if result['outro_end'] > result['outro_start']:
            return
        result['outro_start'] = max(0, int(start_s) + outro_offset)
        result['outro_end'] = int(end_s) + outro_offset

    # 0. Embed skip coordinates already persisted by embed extractor (read-only peek)
    if provider in EMBED_SKIP_PREFIXES:
        emb_in_s = control.getInt(f'{provider}.skipintro.start')
        emb_in_e = control.getInt(f'{provider}.skipintro.end')
        emb_out_s = control.getInt(f'{provider}.skipoutro.start')
        emb_out_e = control.getInt(f'{provider}.skipoutro.end')
        if skipintro_en and emb_in_s != -1 and emb_in_e > emb_in_s:
            _apply_intro(emb_in_s, emb_in_e)
        if skipoutro_en and emb_out_s != -1 and emb_out_e > emb_out_s:
            _apply_outro(emb_out_s, emb_out_e)

    # 1. Instant 0ms cache-only peek (AniSkip -> IntroDB -> Anime-Skip)
    if skipintro_en and result['intro_end'] <= result['intro_start']:
        for stype in ('op', 'mixed-op'):
            iv = _extract_first_interval(database.peek(aniskip._fetch_skip_times, 168, mal_id, ep_num, stype, key='aniskip'))
            if iv:
                _apply_intro(*iv)
                break
    if skipoutro_en and result['outro_end'] <= result['outro_start']:
        for stype in ('ed', 'mixed-ed'):
            iv = _extract_first_interval(database.peek(aniskip._fetch_skip_times, 168, mal_id, ep_num, stype, key='aniskip'))
            if iv:
                _apply_outro(*iv)
                break

    if introdb_en:
        mapping = database.get_mappings(int(mal_id) if str(mal_id).isdigit() else mal_id, 'mal_id') or {}
        imdb_id = mapping.get('imdb_id')
        season_raw = mapping.get('thetvdb_season')
        try:
            season = max(1, int(season_raw)) if season_raw not in (None, '', '0', 0, 'a') else 1
        except (TypeError, ValueError):
            season = 1
        if imdb_id:
            cached_idb = database.peek(introdb._fetch_segments, 168, imdb_id, season, ep_num, False, key='introdb')
            if isinstance(cached_idb, dict):
                intro_seg = cached_idb.get('intro')
                outro_seg = cached_idb.get('outro')
                recap_seg = cached_idb.get('recap')
                post_seg = cached_idb.get('post_credits')
                if skipintro_en and introdb_intro_en and isinstance(intro_seg, dict) and intro_seg.get('start_sec') is not None and intro_seg.get('end_sec') is not None:
                    _apply_intro(intro_seg['start_sec'], intro_seg['end_sec'])
                if skipoutro_en and introdb_outro_en and isinstance(outro_seg, dict) and outro_seg.get('start_sec') is not None and outro_seg.get('end_sec') is not None:
                    _apply_outro(outro_seg['start_sec'], outro_seg['end_sec'])
                if isinstance(recap_seg, dict) and recap_seg.get('start_sec') is not None and recap_seg.get('end_sec') is not None:
                    result['recap_start'] = int(recap_seg['start_sec'])
                    result['recap_end'] = int(recap_seg['end_sec'])
                if isinstance(post_seg, dict) and post_seg.get('start_sec') is not None and post_seg.get('end_sec') is not None:
                    result['post_credits_start'] = int(post_seg['start_sec'])
                    result['post_credits_end'] = int(post_seg['end_sec'])

    if animeskip_en and ((skipintro_en and animeskip_intro_en and result['intro_end'] <= result['intro_start']) or (skipoutro_en and animeskip_outro_en and result['outro_end'] <= result['outro_start'])):
        mapping = database.get_mappings(int(mal_id) if str(mal_id).isdigit() else mal_id, 'mal_id') or {}
        anilist_id = mapping.get('anilist_id') or (int(mal_id) if str(mal_id).isdigit() else mal_id)
        cached_as = database.peek(anime_skip._fetch_skip_times, 168, anilist_id, ep_num, animeskip_key, key='animeskip')
        if isinstance(cached_as, dict):
            if skipintro_en and animeskip_intro_en and isinstance(cached_as.get('op'), dict):
                _apply_intro(cached_as['op']['startTime'], cached_as['op']['endTime'])
            if skipoutro_en and animeskip_outro_en and isinstance(cached_as.get('ed'), dict):
                _apply_outro(cached_as['ed']['startTime'], cached_as['ed']['endTime'])

    have_intro = result['intro_end'] > result['intro_start']
    have_outro = result['outro_end'] > result['outro_start']
    if cache_only or float(budget_s or 0.0) <= 0.0 or (have_intro and have_outro) or (have_intro and not skipoutro_en) or (have_outro and not skipintro_en):
        return result

    # 2. Bounded network fetch (cached into cache.db for 168h so WatchlistPlayer reuses immediately)
    worker_result = dict(result)
    done_evt = threading.Event()

    def _worker():
        try:
            def _w_intro(s, e):
                if worker_result['intro_end'] <= worker_result['intro_start']:
                    worker_result['intro_start'] = max(0, int(s) + intro_offset)
                    worker_result['intro_end'] = int(e) + intro_offset

            def _w_outro(s, e):
                if worker_result['outro_end'] <= worker_result['outro_start']:
                    worker_result['outro_start'] = max(0, int(s) + outro_offset)
                    worker_result['outro_end'] = int(e) + outro_offset

            if skipintro_en and worker_result['intro_end'] <= worker_result['intro_start']:
                for stype in ('op', 'mixed-op'):
                    iv = _extract_first_interval(aniskip.get_skip_times(mal_id, ep_num, stype))
                    if iv:
                        _w_intro(*iv)
                        break
            if skipoutro_en and worker_result['outro_end'] <= worker_result['outro_start']:
                for stype in ('ed', 'mixed-ed'):
                    iv = _extract_first_interval(aniskip.get_skip_times(mal_id, ep_num, stype))
                    if iv:
                        _w_outro(*iv)
                        break

            if introdb_en:
                if skipintro_en and introdb_intro_en and worker_result['intro_end'] <= worker_result['intro_start']:
                    iv = _extract_first_interval(introdb.get_skip_times(mal_id, ep_num, 'op'))
                    if iv:
                        _w_intro(*iv)
                if skipoutro_en and introdb_outro_en and worker_result['outro_end'] <= worker_result['outro_start']:
                    iv = _extract_first_interval(introdb.get_skip_times(mal_id, ep_num, 'ed'))
                    if iv:
                        _w_outro(*iv)
                extras = introdb.get_extra_segments(mal_id, ep_num) or {}
                if extras.get('recap'):
                    worker_result['recap_start'] = int(extras['recap']['startTime'])
                    worker_result['recap_end'] = int(extras['recap']['endTime'])
                if extras.get('post_credits'):
                    worker_result['post_credits_start'] = int(extras['post_credits']['startTime'])
                    worker_result['post_credits_end'] = int(extras['post_credits']['endTime'])

            if animeskip_en:
                if skipintro_en and animeskip_intro_en and worker_result['intro_end'] <= worker_result['intro_start']:
                    iv = _extract_first_interval(anime_skip.get_skip_times(mal_id, ep_num, 'op', client_id=animeskip_key))
                    if iv:
                        _w_intro(*iv)
                if skipoutro_en and animeskip_outro_en and worker_result['outro_end'] <= worker_result['outro_start']:
                    iv = _extract_first_interval(anime_skip.get_skip_times(mal_id, ep_num, 'ed', client_id=animeskip_key))
                    if iv:
                        _w_outro(*iv)
        except Exception as e:
            control.log(f"Player: Bounded pre-playback skip lookup failed: {e}", 'debug')
        finally:
            try:
                database.close_thread_connections()
            except Exception:
                pass
            done_evt.set()

    threading.Thread(target=_worker, daemon=True).start()

    remaining = float(budget_s)
    while remaining > 0.0 and not done_evt.is_set():
        if control.abort_requested():
            result['timed_out'] = True
            return result
        slice_s = min(0.2, remaining)
        if done_evt.wait(slice_s):
            break
        remaining -= slice_s

    if done_evt.is_set():
        return worker_result

    result['timed_out'] = True
    return result
