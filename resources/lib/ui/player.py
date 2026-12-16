"""player.py - Kanso Playback & Playlist Manager
================================================
Manages video playback lifecycle, skip-time processing,
audio/subtitle preferences, watchlist updates, and playlist building.

Architecture
------------
WatchlistPlayer  - Main player class: playback monitoring, skip times, watchlist
PlayerDialogs    - Skip intro / skip outro / playing-next dialog display
Monitor          - Playback error detection with grace period
"""

import os
import re
import time
import threading
import xbmc
import xbmcgui
import xbmcvfs
import service
import json

from resources.lib.ui import control, database, kodi_video_db, playback_monitor, scrobble_dispatcher, source_utils
from resources.lib.endpoints import aniskip, anime_skip, introdb
from resources.lib import indexers
from resources.lib.pages import EMBED_SKIP_PREFIXES
from resources.lib.windows.base_window import run_modal

playList = control.playList
player = xbmc.Player

_KODI_VIDEO_DB_RE = kodi_video_db.KODI_VIDEO_DB_RE
_find_latest_kodi_video_db = kodi_video_db.find_kodi_video_db


def _read_kodi_subtitle_delay_ms(candidate_paths, db_path=None):
    """Read Kodi's persisted per-file SubtitleDelay (ms) from MyVideos<NNN>.db via strictly
    read-only SQLite URI (?mode=ro). Delegates to kodi_video_db while honoring patches on
    player._find_latest_kodi_video_db."""
    return kodi_video_db.read_subtitle_delay_ms(
        candidate_paths,
        db_path=db_path,
        find_db_fn=_find_latest_kodi_video_db,
    )


# ── Re-exports from playback_monitor & scrobble_dispatcher (Wave 3) ──────

SIGNS_SUBTITLE_KEYWORDS = playback_monitor.SIGNS_SUBTITLE_KEYWORDS
DIALOG_SUBTITLE_KEYWORDS = playback_monitor.DIALOG_SUBTITLE_KEYWORDS
LANGUAGE_SYNONYMS = playback_monitor.LANGUAGE_SYNONYMS
is_language_match = playback_monitor.is_language_match
score_subtitle_stream = playback_monitor.score_subtitle_stream
select_subtitle_stream = playback_monitor.select_subtitle_stream

_classify_chapter_kind = playback_monitor._classify_chapter_kind
build_scene_markers = playback_monitor.build_scene_markers
find_next_scene_marker = playback_monitor.find_next_scene_marker
find_prev_scene_marker = playback_monitor.find_prev_scene_marker
format_scene_marker_label = playback_monitor.format_scene_marker_label
fetch_live_scene_markers = playback_monitor.fetch_live_scene_markers
handle_scene_marker_action = playback_monitor.handle_scene_marker_action
build_kodi_bookmark_entries = playback_monitor.build_kodi_bookmark_entries
fetch_skip_windows_for_bookmarks = playback_monitor.fetch_skip_windows_for_bookmarks

resolve_trakt_season_episode = scrobble_dispatcher.resolve_trakt_season_episode
build_trakt_ids = scrobble_dispatcher.build_trakt_ids
publish_trakt_ids = scrobble_dispatcher.publish_trakt_ids
clear_trakt_ids = scrobble_dispatcher.clear_trakt_ids


_KODI_BOOKMARKS_STATE_PROP = 'kanso.kodi_bookmarks_state'


def _kodi_bookmarks_signature(stream_url, entries, total_time=0.0):
    compact = [(str(e.get('kind') or ''), round(float(e.get('time', 0.0) or 0.0), 2)) for e in (entries or ())]
    return json.dumps([str(stream_url or ''), int(round(float(total_time or 0.0))), compact], separators=(',', ':'))


def prepare_preplayback_kodi_bookmarks(
    stream_url,
    mal_id,
    episode,
    media_type='episode',
    provider='',
    chapters=None,
    total_time=0.0,
    budget_s=1.5,
):
    """Best-effort pre-playback sync of Intro/Outro/Recap/Post-Credits into MyVideos*.db (type=0).

    Runs before setResolvedUrl() when smartplay.kodi_bookmarks is enabled and no container
    chapters exist, so Kodi's VideoPlayer::OpenVideoStream loads bookmarks on frame 1
    (enabling seekbar ticks, Up/Down stepping, and VideoOSDBookmarks.xml immediately).
    """
    if not control.getBool('smartplay.kodi_bookmarks', default=False):
        return []
    if str(media_type or '').lower() == 'movie' or not stream_url or chapters:
        return []

    try:
        kodi_video_db.cleanup_kodi_bookmarks(sweep_orphans=True, find_db_fn=_find_latest_kodi_video_db)
        windows = fetch_skip_windows_for_bookmarks(
            mal_id,
            episode,
            provider=provider,
            budget_s=budget_s,
        )
        entries = build_kodi_bookmark_entries(
            intro_start=windows.get('intro_start', 0),
            intro_end=windows.get('intro_end', 0),
            outro_start=windows.get('outro_start', 0),
            outro_end=windows.get('outro_end', 0),
            recap_start=windows.get('recap_start', 0),
            recap_end=windows.get('recap_end', 0),
            post_credits_start=windows.get('post_credits_start', 0),
            post_credits_end=windows.get('post_credits_end', 0),
            total_time=total_time,
        )
        if not entries:
            control.playerWindow.clearProperty(_KODI_BOOKMARKS_STATE_PROP)
            return []
        ids = kodi_video_db.sync_kodi_bookmarks(
            stream_url,
            entries,
            total_time=total_time,
            find_db_fn=_find_latest_kodi_video_db,
        )
        if ids:
            sig = _kodi_bookmarks_signature(stream_url, entries, total_time=total_time)
            control.playerWindow.setProperty(
                _KODI_BOOKMARKS_STATE_PROP,
                json.dumps({'url': str(stream_url), 'ids': ids, 'sig': sig}, separators=(',', ':')),
            )
            control.log(
                f"Player: Synced {len(ids)} Kodi video bookmark(s) (type=0) pre-playback for MAL #{mal_id} ep {episode}",
                'info',
            )
        return ids
    except Exception as e:
        control.log(f"Player: Pre-playback Kodi bookmark sync failed: {e}", 'debug')
        return []


def cleanup_preplayback_kodi_bookmarks():
    """Remove any tracked pre-playback Kanso type=0 bookmarks (e.g., on playback startup abort)."""
    raw = control.playerWindow.getProperty(_KODI_BOOKMARKS_STATE_PROP)
    control.playerWindow.clearProperty(_KODI_BOOKMARKS_STATE_PROP)
    state = control.loads_json(raw, default={}) if raw else {}
    ids = state.get('ids') if isinstance(state, dict) else None
    if not ids and not control.getBool('smartplay.kodi_bookmarks', default=False):
        return 0
    return kodi_video_db.cleanup_kodi_bookmarks(
        bookmark_ids=ids,
        sweep_orphans=True,
        find_db_fn=_find_latest_kodi_video_db,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  WatchlistPlayer - Playback Lifecycle & Skip Times
# ═══════════════════════════════════════════════════════════════════════════

class WatchlistPlayer(player):
    def __init__(self):
        super().__init__()
        self.player = xbmc.Player()
        self.vtag = None
        self.episode = None
        self.mal_id = None
        self._watchlist_update = None
        self.current_time = 0
        self.updated = False
        self.media_type = None
        self.update_percent = control.getInt('watchlist.update.percent')
        self.resume = None
        self.path = ''
        self.context = False
        self._monitor = None
        self._skip_processed = False

        self.total_time = None
        self.delay_time = control.getInt('skipintro.delay')
        self.skipintro_aniskip_enable = control.getBool('skipintro.aniskip.enable')
        self.skipintro_aniskip_auto = control.getBool('skipintro.aniskip.auto')
        self.skipoutro_aniskip_enable = control.getBool('skipoutro.aniskip.enable')
        self.skipoutro_aniskip_auto = control.getBool('skipoutro.aniskip.auto')
        self.animeskip_enable = control.getBool('animeskip.enable', True)
        self.animeskip_apikey = control.getSetting('animeskip.apikey') or 'OyThx3MHD7dKuaNOk9c6N2LeR4fOmiRw'
        self.introdb_enable = control.getBool('introdb.enable', True)
        self.skipintro_animeskip_enable = control.getBool('skipintro.animeskip.enable', True)
        self.skipoutro_animeskip_enable = control.getBool('skipoutro.animeskip.enable', True)
        self.skipintro_introdb_enable = control.getBool('skipintro.introdb.enable', True)
        self.skipoutro_introdb_enable = control.getBool('skipoutro.introdb.enable', True)

        self.skipintro_aniskip = False
        self.skipoutro_aniskip = False
        self.skipintro_from_chapters = False
        self.skipoutro_from_chapters = False
        self.skipintro_start = control.getInt('skipintro.delay')
        self.skipintro_end = self.skipintro_start + control.getInt('skipintro.duration')
        self.skipoutro_start = 0
        self.skipoutro_end = 0
        self.skipintro_offset = control.getInt('skipintro.aniskip.offset')
        self.skipoutro_offset = control.getInt('skipoutro.aniskip.offset')

        self.preferred_audio = control.getInt('general.audio')
        self.preferred_subtitle_setting = control.getInt('general.subtitles')
        self.preferred_subtitle_type = control.getInt('subtitles.types')
        self.preferred_subtitle_keyword = control.getInt('subtitles.keywords')

        self.ffprobe_chapters = []
        self.scene_markers = []
        self._skipintro_source = ''
        self._skipoutro_source = ''
        self.recap_start = 0
        self.recap_end = 0
        self.post_credits_start = 0
        self.post_credits_end = 0
        self._failover_triggered = False
        self._playback_stopped = False
        self._playback_ended = False
        self._user_stopped_or_errored = False
        self._skip_done_event = threading.Event()
        self._sub_delay_persisted = False
        self._initial_kodi_sub_delay_ms = 0
        self._playing_file = ''
        self._kodi_bookmark_ids = []
        self._kodi_bookmarks_url = ''
        self._kodi_bookmarks_sig = ''
        self.episodes = []
        self.type = ''
        self.provider = ''
        self.mal_id = ''
        self.episode = 0

    def handle_player(self, mal_id, watchlist_update, episode, resume, path, type, provider, context, ffprobe_chapters=None):
        self.mal_id = mal_id
        self._watchlist_update = watchlist_update
        self.episode = episode
        self.episodes = database.get_episode_list(self.mal_id)
        self.resume = resume
        self.path = path
        self.type = type
        self.provider = provider
        self.context = context
        self.ffprobe_chapters = list(ffprobe_chapters) if ffprobe_chapters else []
        raw_bm_state = control.playerWindow.getProperty(_KODI_BOOKMARKS_STATE_PROP)
        if raw_bm_state:
            bm_state = control.loads_json(raw_bm_state, default={})
            if isinstance(bm_state, dict):
                self._kodi_bookmark_ids = list(bm_state.get('ids') or [])
                self._kodi_bookmarks_url = str(bm_state.get('url') or '')
                self._kodi_bookmarks_sig = str(bm_state.get('sig') or '')
        if self.ffprobe_chapters:
            control.log(
                'ffprobe chapters (%d): %s' % (
                    len(self.ffprobe_chapters),
                    [
                        f"{c.get('title')} ({float(c.get('start') or 0):.1f}-{float(c.get('end') or 0):.1f}s)"
                        for c in self.ffprobe_chapters
                    ],
                ),
                'info',
            )

        # NF-06 / NF-03: Apply per-series override profile if configured
        self._series_audio_override = False
        self._series_sub_override = False
        self._series_sub_mode_override = False
        self.series_override = database.get_series_override(self.mal_id) if self.mal_id else None
        overrides = playback_monitor.resolve_series_playback_overrides(self.series_override)
        if 'preferred_audio' in overrides:
            self.preferred_audio = overrides['preferred_audio']
            self._series_audio_override = True
        if 'preferred_subtitle_setting' in overrides:
            self.preferred_subtitle_setting = overrides['preferred_subtitle_setting']
            self._series_sub_override = True
        if 'preferred_subtitle_keyword' in overrides:
            self.preferred_subtitle_keyword = overrides['preferred_subtitle_keyword']
            self._series_sub_mode_override = True
        if 'skipintro_offset' in overrides:
            self.skipintro_offset = overrides['skipintro_offset']
        if 'skipoutro_offset' in overrides:
            self.skipoutro_offset = overrides['skipoutro_offset']

        # Ensure script.trakt.ids is ready before OnAVStart / keepAlive settles
        if control.getBool('trakt.enabled'):
            publish_trakt_ids(self.mal_id, fetch_remote=False)
        else:
            clear_trakt_ids()

        # Process skip times asynchronously to not block playback
        if not self._skip_processed:
            self._skip_done_event = threading.Event()
            self._async_process_skip_times()

        # Continue with playback initialization
        self.keepAlive()

    def _async_process_skip_times(self):
        """Process skip times in background to avoid blocking playback"""
        done_event = getattr(self, '_skip_done_event', None)
        if done_event is None:
            done_event = threading.Event()
            self._skip_done_event = done_event

        def _process():
            try:
                def _stopped():
                    return bool(getattr(self, '_playback_stopped', False)) or control.abort_requested()

                if _stopped():
                    return
                if self.provider in EMBED_SKIP_PREFIXES:
                    self.process_embed(self.provider)
                if _stopped():
                    return
                self.process_aniskip()
                if _stopped():
                    return
                if self.introdb_enable:
                    self.process_introdb()
                if _stopped():
                    return
                if self.animeskip_enable:
                    self.process_animeskip()
                if _stopped():
                    return
                self._skip_processed = True
                self._publish_scene_markers()
            except Exception as e:
                if not getattr(self, '_playback_stopped', False):
                    control.log(f'Error processing skip times: {e}', 'error')
            finally:
                done_event.set()

        t = threading.Thread(target=_process, name="Kanso-SkipTimesThread", daemon=True)
        self._skip_thread = t
        t.start()

    @staticmethod
    def _clear_subtitle_sync_properties():
        """Clear transient per-playback external subtitle sync tracking properties."""
        for prop in (
            'kanso.subtitle.external_attached',
            'kanso.subtitle.baked_offset_ms',
            'kanso.subtitle.initial_kodi_delay_ms',
        ):
            control.playerWindow.clearProperty(prop)

    def _subtitle_delay_candidate_paths(self):
        """Return deduplicated full file/plugin paths to match Kodi MyVideos*.db settings.SubtitleDelay."""
        candidates = []
        mal_id = getattr(self, 'mal_id', '')
        ep = getattr(self, 'episode', 0)
        media_type = getattr(self, 'media_type', '')
        if mal_id and str(mal_id).isdigit():
            if media_type == 'movie':
                candidates.append(f'plugin://{control.ADDON_ID}/play_movie/{mal_id}/')
                candidates.append(f'plugin://{control.ADDON_ID}/play_movie/{mal_id}')
            elif ep is not None and str(ep) != '':
                candidates.append(f'plugin://{control.ADDON_ID}/play/{mal_id}/{ep}')
        for attr in ('path', '_playing_file'):
            val = getattr(self, attr, '')
            if val:
                candidates.append(str(val))
        try:
            cur_file = self.getPlayingFile()
            if cur_file:
                candidates.append(str(cur_file))
        except Exception:
            pass
        return candidates

    def _ensure_scene_markers_for_subtitle_calibration(self, max_wait_s=1.5):
        """Ensure demuxer chapters and async AniSkip/AnimeSkip/IntroDB markers are published
        to kanso.scene_markers before auto_download_subtitles() runs chapter calibration.
        Fast 0ms no-op when auto-calibration is disabled or a per-series offset is already set."""
        if not control.getBool('subtitles.auto_calibrate_chapters', False):
            return False
        mal_id = getattr(self, 'mal_id', '')
        if mal_id and str(mal_id).isdigit():
            try:
                ov = database.get_series_override(mal_id)
                if isinstance(ov, dict) and int(ov.get('sub_offset_ms') or 0) != 0:
                    return False
            except Exception:
                pass

        if not getattr(self, 'ffprobe_chapters', None):
            try:
                self.query_demuxer_chapters()
            except Exception:
                pass
        if getattr(self, 'ffprobe_chapters', None):
            try:
                self.process_ffprobe_chapter_skips()
            except Exception:
                pass

        done_event = getattr(self, '_skip_done_event', None)
        if done_event is not None and not done_event.is_set() and not getattr(self, '_skip_processed', False):
            deadline = time.monotonic() + max(0.0, float(max_wait_s))
            while not done_event.is_set() and time.monotonic() < deadline:
                if getattr(self, '_playback_stopped', False):
                    break
                step = min(0.15, max(0.01, deadline - time.monotonic()))
                if control.monitor.waitForAbort(step):
                    break

        try:
            self._publish_scene_markers()
            return True
        except Exception:
            return False

    def _persist_kodi_subtitle_delay(self):
        """Persist Kodi's in-player SubtitleDelay adjustment (from MyVideos*.db ?mode=ro) into
        series_overrides.sub_offset_ms for external Kanso subtitles so subsequent episodes
        inherit the user's sync adjustment automatically without double-shifting on replay."""
        if control.getGlobalProp('kanso.preview_mode') == 'true':
            return False
        if getattr(self, '_failover_triggered', False):
            return False
        if getattr(self, '_sub_delay_persisted', False):
            return False

        mal_id = getattr(self, 'mal_id', '')
        try:
            ext_attached = control.playerWindow.getProperty('kanso.subtitle.external_attached') == 'true'
            if not ext_attached or not mal_id or not str(mal_id).isdigit():
                return False

            self._sub_delay_persisted = True
            try:
                baked_offset_ms = int(control.playerWindow.getProperty('kanso.subtitle.baked_offset_ms') or 0)
            except (TypeError, ValueError):
                baked_offset_ms = 0
            try:
                initial_kodi_delay_ms = int(
                    control.playerWindow.getProperty('kanso.subtitle.initial_kodi_delay_ms')
                    or getattr(self, '_initial_kodi_sub_delay_ms', 0)
                    or 0
                )
            except (TypeError, ValueError):
                initial_kodi_delay_ms = 0

            candidates = self._subtitle_delay_candidate_paths()
            final_kodi_delay_ms = _read_kodi_subtitle_delay_ms(candidates)
            if final_kodi_delay_ms is None or final_kodi_delay_ms == initial_kodi_delay_ms:
                if not control.monitor.waitForAbort(0.25):
                    retry_delay = _read_kodi_subtitle_delay_ms(candidates)
                    if retry_delay is not None:
                        final_kodi_delay_ms = retry_delay

            if final_kodi_delay_ms is None:
                return False

            user_delta_ms = final_kodi_delay_ms - initial_kodi_delay_ms
            if abs(user_delta_ms) < 100:
                return False

            raw_total_ms = baked_offset_ms + final_kodi_delay_ms
            new_total_ms = max(-30000, min(30000, int(round(raw_total_ms / 50.0) * 50)))
            if database.update_series_sub_offset(mal_id, new_total_ms):
                control.log_metric(
                    'sub_calibrate',
                    level='info',
                    mal_id=mal_id,
                    offset_ms=new_total_ms,
                    delta_ms=user_delta_ms,
                    source='kodi_delay_persist',
                )
                control.log(
                    f"Player: Saved per-series subtitle offset {new_total_ms:+d}ms for MAL #{mal_id} "
                    f"(kodi_delay={final_kodi_delay_ms:+d}ms, baked={baked_offset_ms:+d}ms)",
                    'info',
                )
                return True
            return False
        except Exception as e:
            control.log(f"Player: Failed persisting Kodi subtitle delay: {e}", 'debug')
            return False
        finally:
            self._clear_subtitle_sync_properties()

    # ── Playback Callbacks ────────────────────────────────────────────────

    @staticmethod
    def _clear_preresolved_properties():
        """Clear Zero-Wait pre-resolved stream window properties."""
        for prop in (
            'kanso.preResolved_url',
            'kanso.preResolved_malId',
            'kanso.preResolved_episode',
            'kanso.preResolved_data',
        ):
            control.playerWindow.clearProperty(prop)

    @staticmethod
    def _clear_scene_markers():
        """Clear published NF-14 scene-marker properties from playerWindow."""
        for prop in ('kanso.scene_markers', 'kanso.current_scene_marker'):
            control.playerWindow.clearProperty(prop)

    def _publish_scene_markers(self):
        """Build unified chapter + API scene markers and publish compact JSON to playerWindow (<8 KB)."""
        if not control.getBool('smartplay.scene_markers', default=True):
            self._clear_scene_markers()
            self._sync_kodi_bookmarks_from_state()
            return []
        markers = build_scene_markers(
            self.ffprobe_chapters,
            aniskip_start=self.skipintro_start if self.skipintro_aniskip else 0,
            aniskip_end=self.skipintro_end if self.skipintro_aniskip else 0,
            aniskip_source=self._skipintro_source or ('chapter' if self.skipintro_from_chapters else ''),
            outro_start=self.skipoutro_start if self.skipoutro_aniskip else 0,
            outro_end=self.skipoutro_end if self.skipoutro_aniskip else 0,
            outro_source=self._skipoutro_source or ('chapter' if self.skipoutro_from_chapters else ''),
            recap_start=getattr(self, 'recap_start', 0) or 0,
            recap_end=getattr(self, 'recap_end', 0) or 0,
            post_credits_start=getattr(self, 'post_credits_start', 0) or 0,
            post_credits_end=getattr(self, 'post_credits_end', 0) or 0,
            total_time=self.total_time or 0,
        )
        self.scene_markers = markers
        if not markers:
            self._clear_scene_markers()
            self._sync_kodi_bookmarks_from_state()
            return []
        trimmed = list(markers)
        while trimmed:
            payload = json.dumps(trimmed, separators=(',', ':'))
            if len(payload.encode('utf-8', errors='replace')) <= 8192:
                control.playerWindow.setProperty('kanso.scene_markers', payload)
                break
            trimmed.pop()
        self._sync_kodi_bookmarks_from_state()
        return markers

    def _resolve_kodi_bookmark_target_url(self):
        """Return the active Kodi GetDynPath() stream URL for MyVideos*.db bookmark syncing."""
        for candidate in (getattr(self, '_playing_file', ''), getattr(self, '_kodi_bookmarks_url', '')):
            val = str(candidate or '').strip()
            if val:
                return val
        try:
            playing = str(self.getPlayingFile() or '').strip()
            if playing:
                self._playing_file = playing
                return playing
        except Exception:
            pass
        return ''

    def _sync_kodi_bookmarks_from_state(self):
        """Async fallback & native-chapter reconciliation for opt-in Kodi type=0 bookmarks."""
        if not control.getBool('smartplay.kodi_bookmarks', default=False):
            return []
        if getattr(self, 'media_type', None) == 'movie':
            return []

        # Native container/demuxer chapters take precedence — remove synthetic bookmarks to avoid duplicates
        if getattr(self, 'ffprobe_chapters', None):
            if self._kodi_bookmark_ids or control.playerWindow.getProperty(_KODI_BOOKMARKS_STATE_PROP):
                self._cleanup_kodi_bookmarks()
            return []

        target_url = self._resolve_kodi_bookmark_target_url()
        if not target_url:
            return []

        total_s = float(getattr(self, 'total_time', 0) or 0)
        entries = build_kodi_bookmark_entries(
            intro_start=self.skipintro_start if self.skipintro_aniskip else 0,
            intro_end=self.skipintro_end if self.skipintro_aniskip else 0,
            outro_start=self.skipoutro_start if self.skipoutro_aniskip else 0,
            outro_end=self.skipoutro_end if self.skipoutro_aniskip else 0,
            recap_start=getattr(self, 'recap_start', 0) or 0,
            recap_end=getattr(self, 'recap_end', 0) or 0,
            post_credits_start=getattr(self, 'post_credits_start', 0) or 0,
            post_credits_end=getattr(self, 'post_credits_end', 0) or 0,
            total_time=total_s,
        )
        if not entries:
            return []

        sig = _kodi_bookmarks_signature(target_url, entries, total_time=total_s)
        if sig == getattr(self, '_kodi_bookmarks_sig', '') and self._kodi_bookmark_ids:
            return list(self._kodi_bookmark_ids)

        ids = kodi_video_db.sync_kodi_bookmarks(
            target_url,
            entries,
            total_time=total_s,
            find_db_fn=_find_latest_kodi_video_db,
        )
        if ids:
            self._kodi_bookmark_ids = ids
            self._kodi_bookmarks_url = target_url
            self._kodi_bookmarks_sig = sig
            control.playerWindow.setProperty(
                _KODI_BOOKMARKS_STATE_PROP,
                json.dumps({'url': target_url, 'ids': ids, 'sig': sig}, separators=(',', ':')),
            )
            control.log(
                f"Player: Synced {len(ids)} Kodi video bookmark(s) (type=0) for MAL #{self.mal_id} ep {self.episode}",
                'info',
            )
        return ids

    def _cleanup_kodi_bookmarks(self):
        """Remove only Kanso-created type=0 bookmarks on playback teardown or native-chapter override."""
        tracked = list(getattr(self, '_kodi_bookmark_ids', None) or [])
        raw = control.playerWindow.getProperty(_KODI_BOOKMARKS_STATE_PROP)
        control.playerWindow.clearProperty(_KODI_BOOKMARKS_STATE_PROP)
        if raw:
            state = control.loads_json(raw, default={})
            if isinstance(state, dict):
                for raw_id in (state.get('ids') or ()):
                    if raw_id not in tracked:
                        tracked.append(raw_id)
        self._kodi_bookmark_ids = []
        self._kodi_bookmarks_url = ''
        self._kodi_bookmarks_sig = ''
        if not tracked and not control.getBool('smartplay.kodi_bookmarks', default=False):
            return 0
        return kodi_video_db.cleanup_kodi_bookmarks(
            bookmark_ids=tracked,
            sweep_orphans=True,
            find_db_fn=_find_latest_kodi_video_db,
        )

    def _trigger_stream_handoff(self, route_path):
        """Stop any wedged VideoPlayer/inputstream.adaptive session before launching replacement PlayMedia."""
        self._failover_triggered = True
        self._playback_stopped = True
        self._clear_scene_markers()
        try:
            if self.isPlaying():
                self.stop()
                for _ in range(15):  # up to 1.5s non-blocking wait for old player exit
                    if not self.isPlaying():
                        break
                    if control.monitor.waitForAbort(0.1):
                        return False
        except Exception:
            pass
        control.execute(f"PlayMedia(plugin://{control.ADDON_ID}/{route_path})")
        return True

    def _attempt_stall_reload(self):
        """On first mid-stream buffer stall for the active stream, reload it once at current position before failover."""
        if not control.getBool('smartplay.stream_failover', default=True):
            return False
        if getattr(self, '_failover_triggered', False) or getattr(self, '_user_stopped_or_errored', False):
            return False
        if not self.mal_id:
            return False
        ep_str = str(self.episode if self.episode not in (None, '') else 1)
        ctx = database.get_playback_failover_context(self.mal_id, ep_str)
        ctx_dict = ctx if isinstance(ctx, dict) else {}

        active_url = str(ctx_dict.get('active_url') or '').strip()
        if not active_url:
            try:
                cand = str(self.getPlayingFile() or '').strip()
            except Exception:
                cand = ''
            if not cand:
                cand = str(self.path or '').strip()
            if cand.lower().startswith(('http://', 'https://')):
                active_url = cand
        if not active_url:
            return False

        stream_sig = active_url.split('|', 1)[0].strip()
        reload_key = f"kanso.stall_reload_{self.mal_id}_{ep_str}"
        if control.playerWindow.getProperty(reload_key) == stream_sig:
            return False

        import urllib.parse
        from resources.lib.ui import utils

        control.playerWindow.setProperty(reload_key, stream_sig)
        resume_pos = max(0, int(self.current_time or 0) - 3)

        sources_list = list(ctx_dict.get('sources') or [])
        try:
            cur_idx = int(ctx_dict.get('candidate_index') or 0)
        except (TypeError, ValueError):
            cur_idx = 0
        cur_src = sources_list[cur_idx] if 0 <= cur_idx < len(sources_list) and isinstance(sources_list[cur_idx], dict) else {}

        pr_payload = json.dumps({
            'headers': ctx_dict.get('active_headers') or {},
            'source': cur_src,
            'sub': ctx_dict.get('active_sub') or [],
        })
        if len(pr_payload.encode('utf-8', errors='replace')) <= 65536:
            control.playerWindow.setProperty('kanso.preResolved_url', active_url)
            control.playerWindow.setProperty('kanso.preResolved_malId', str(self.mal_id))
            control.playerWindow.setProperty('kanso.preResolved_episode', ep_str)
            control.playerWindow.setProperty('kanso.preResolved_data', pr_payload)

        active_host = str(ctx_dict.get('active_host') or '').lower()
        if not active_host and stream_sig.lower().startswith(('http://', 'https://')):
            active_host = urllib.parse.urlparse(stream_sig).netloc.lower()
        control.log(
            f"Player: Mid-stream buffer stall at {int(self.current_time or 0)}s; reloading current stream once before failover",
            'info',
        )
        control.log_metric(
            'stall_reload',
            level='info',
            mal_id=self.mal_id,
            episode=ep_str,
            resume=resume_pos,
            host=active_host or 'unknown',
        )
        control.notify(
            control.ADDON_NAME,
            f"Stream stalled; reloading current stream at {utils.format_time(resume_pos)}",
            time=3000,
            sound=False,
        )
        is_movie = (self.media_type == 'movie') or (ctx_dict.get('media_type') == 'movie')
        route_path = (
            f"play_movie/{self.mal_id}/?resume={resume_pos}&auto_resume=1"
            if is_movie
            else f"play/{self.mal_id}/{ep_str}?resume={resume_pos}&auto_resume=1"
        )
        return self._trigger_stream_handoff(route_path)

    def _handle_buffer_stall(self):
        """Try once to reload the stalled stream, then proceed with backup candidate failover."""
        if self._attempt_stall_reload():
            return True
        return self._attempt_midstream_failover('buffer_stall')

    def _attempt_midstream_failover(self, reason='stream_error'):
        """Attempt seamless mid-stream Debrid/CDN reconnect at current playback position (NF-11)."""
        if not control.getBool('smartplay.stream_failover', default=True):
            return False
        if getattr(self, '_failover_triggered', False) or getattr(self, '_user_stopped_or_errored', False):
            return False
        if not self.mal_id:
            return False
        ep_str = str(self.episode if self.episode not in (None, '') else 1)
        fail_key = f"kanso.failover_attempts_{self.mal_id}_{ep_str}"
        try:
            attempts = int(control.playerWindow.getProperty(fail_key) or 0)
        except (TypeError, ValueError):
            attempts = 0
        if attempts >= 2:
            return False

        import urllib.parse
        from resources.lib.ui import domains, utils
        ctx = database.get_playback_failover_context(self.mal_id, ep_str)
        if not isinstance(ctx, dict):
            return False

        failing_host = str(ctx.get('active_host') or '').lower()
        if not failing_host:
            active_src_url = ''
            try:
                active_src_url = self.getPlayingFile()
            except Exception:
                active_src_url = str(ctx.get('active_url') or self.path or '')
            if active_src_url and active_src_url.lower().startswith(('http://', 'https://')):
                failing_host = urllib.parse.urlparse(active_src_url.split('|', 1)[0]).netloc.lower()
        from resources.lib.windows import resolver as resolver_mod
        sources_list = list(ctx.get('sources') or [])
        try:
            cur_idx = int(ctx.get('candidate_index') or 0)
        except (TypeError, ValueError):
            cur_idx = 0
        tried = list(ctx.get('tried_candidates') or [])
        if 0 <= cur_idx < len(sources_list):
            cur_key = resolver_mod.failover_candidate_key(sources_list[cur_idx])
            if cur_key and cur_key not in tried:
                tried.append(cur_key)

        ctx_for_lookup = dict(ctx)
        ctx_for_lookup['tried_candidates'] = tried
        backup = resolver_mod.resolve_failover_candidate(
            ctx_for_lookup,
            mal_id=self.mal_id,
            episode=ep_str,
            failing_host=failing_host,
        )
        if not backup or not backup.get('url'):
            self._clear_preresolved_properties()
            if reason != 'buffer_stall':
                if failing_host:
                    domains.adaptive_circuit_breaker.record_failure(failing_host, category='debrid')
                elif ctx.get('debrid_provider'):
                    domains.adaptive_circuit_breaker.record_failure(str(ctx['debrid_provider']).lower(), category='debrid')
                control.log_metric(
                    'failover',
                    level='warning',
                    reason=reason,
                    mal_id=self.mal_id,
                    episode=ep_str,
                    attempt=attempts + 1,
                    success=False,
                )
            else:
                control.log(
                    f"Player: Mid-stream buffer stall at {int(self.current_time or 0)}s; no backup candidate available, allowing Kodi reconnect",
                    'info',
                )
            return False

        if failing_host:
            domains.adaptive_circuit_breaker.record_failure(failing_host, category='debrid')
        elif ctx.get('debrid_provider'):
            domains.adaptive_circuit_breaker.record_failure(str(ctx['debrid_provider']).lower(), category='debrid')

        self._failover_triggered = True
        control.playerWindow.setProperty(fail_key, str(attempts + 1))
        cur_pos = int(self.current_time or 0)
        if cur_pos > 0:
            resume_pos = max(0, cur_pos - 3)
        else:
            try:
                resume_pos = max(0, int(float(getattr(self, 'resume', 0) or 0)))
            except (TypeError, ValueError):
                resume_pos = 0
        b_src = backup.get('source') or {}
        b_key = resolver_mod.failover_candidate_key(b_src)
        if b_key and b_key not in tried:
            tried.append(b_key)
        next_idx = cur_idx
        b_hash = str(b_src.get('hash') or b_src.get('url') or '').strip()
        b_prov_name = str(b_src.get('provider') or '').strip().lower()
        for idx, src in enumerate(sources_list):
            if idx > cur_idx and isinstance(src, dict):
                s_hash = str(src.get('hash') or src.get('url') or '').strip()
                s_prov = str(src.get('provider') or '').strip().lower()
                if b_hash and s_hash == b_hash and (not b_prov_name or s_prov == b_prov_name):
                    next_idx = idx
                    break

        b_prov = b_src.get('debrid_provider') or b_src.get('provider') or 'backup'
        b_url = str(backup['url'])
        b_host = urllib.parse.urlparse(b_url.split('|', 1)[0]).netloc.lower()
        updated_ctx = dict(ctx)
        updated_ctx['candidate_index'] = next_idx
        updated_ctx['tried_candidates'] = tried
        updated_ctx['active_url'] = b_url
        updated_ctx['active_host'] = b_host
        updated_ctx['active_headers'] = backup.get('headers') or {}
        updated_ctx['active_sub'] = backup.get('sub') or []
        updated_ctx['debrid_provider'] = b_src.get('debrid_provider', '')
        database.save_playback_failover_context(self.mal_id, ep_str, updated_ctx)
        # Fresh backup candidate gets its own 1-time stall reload budget
        control.playerWindow.clearProperty(f"kanso.stall_reload_{self.mal_id}_{ep_str}")

        pr_payload = json.dumps({
            'headers': backup.get('headers') or {},
            'source': b_src,
            'sub': backup.get('sub') or [],
        })
        if len(pr_payload.encode('utf-8', errors='replace')) <= 65536:
            control.playerWindow.setProperty('kanso.preResolved_url', b_url)
            control.playerWindow.setProperty('kanso.preResolved_malId', str(self.mal_id))
            control.playerWindow.setProperty('kanso.preResolved_episode', ep_str)
            control.playerWindow.setProperty('kanso.preResolved_data', pr_payload)
        control.log_metric(
            'failover',
            level='info',
            reason=reason,
            mal_id=self.mal_id,
            episode=ep_str,
            attempt=attempts + 1,
            success=True,
            provider=b_prov,
        )

        control.notify(
            control.ADDON_NAME,
            f"Stream dropped ({reason}); reconnecting via {b_prov} at {utils.format_time(resume_pos)}",
            time=4000,
            sound=False,
        )
        is_movie = (self.media_type == 'movie') or (ctx.get('media_type') == 'movie')
        route_path = (
            f"play_movie/{self.mal_id}/?resume={resume_pos}&auto_resume=1"
            if is_movie
            else f"play/{self.mal_id}/{ep_str}?resume={resume_pos}&auto_resume=1"
        )
        return self._trigger_stream_handoff(route_path)

    def _resolve_resume_target_file(self):
        """Return a safe non-HTTP(S) file path for Files.SetFileDetails (prevents EOF CCurlFile::Stat HTTP 22 errors)."""
        playing_file = ''
        if not self.path:
            try:
                playing_file = self.getPlayingFile()
            except Exception:
                playing_file = ''
        return playback_monitor.resolve_resume_target_file(
            self.path,
            playing_file,
            getattr(self, 'mal_id', None),
            getattr(self, 'episode', None),
        )

    def _clear_failover_attempts(self):
        if not getattr(self, 'mal_id', None):
            return
        ep_str = str(self.episode if getattr(self, 'episode', None) not in (None, '') else 1)
        control.playerWindow.clearProperty(f"kanso.failover_attempts_{self.mal_id}_{ep_str}")
        control.playerWindow.clearProperty(f"kanso.stall_reload_{self.mal_id}_{ep_str}")

    def onPlayBackStopped(self):
        if control.getGlobalProp('kanso.preview_mode') == 'true':
            return
        if getattr(self, '_failover_triggered', False):
            # NF-11 replacement PlayMedia interrupts old stream: preserve preResolved_*, playList, subs, and script.trakt.ids
            self._playback_stopped = True
            self._clear_scene_markers()
            self._cleanup_kodi_bookmarks()
            return
        self._playback_stopped = True
        self._user_stopped_or_errored = True
        self._persist_kodi_subtitle_delay()
        self._clear_preresolved_properties()
        self._clear_failover_attempts()
        self._clear_scene_markers()
        self._cleanup_kodi_bookmarks()
        clear_trakt_ids()
        control.closeAllDialogs()
        playList.clear()
        control.playerWindow.clearProperty('kanso.playlist.built_mal_id')
        try:
            from resources.lib.ui import embed_extractor
            embed_extractor.del_subs()
        except Exception:
            pass
        target_file = self._resolve_resume_target_file()

        if target_file and (getattr(self, 'total_time', 0) or 0) > 60:
            watched_pct = self.getWatchedPercent()
            if 10 < watched_pct < 90 and 0 < (getattr(self, 'current_time', 0) or 0) < self.total_time:
                scrobble_dispatcher.persist_video_resume_point(target_file, self.current_time, self.total_time)
            elif watched_pct >= 90:
                # Clear bookmark when episode is finished so Kodi does not prompt resume on replay
                scrobble_dispatcher.persist_video_resume_point(target_file, 0, self.total_time)
        try:
            from resources.lib import subtitles
            subtitles.clear_active_playback_meta()
        except Exception:
            pass
        mem_state = control.enforce_memory_watermark(context='playback_stopped')
        if not mem_state.get('triggered'):
            control.clean_memory()
        self._refresh_widgets_on_stop()

    def _refresh_widgets_on_stop(self):
        scrobble_dispatcher.refresh_widgets_if_idle(is_playing_fn=self.isPlaying)

    def onPlayBackEnded(self):
        if control.getGlobalProp('kanso.preview_mode') == 'true':
            return
        if playback_monitor.should_attempt_premature_eof_failover(
            getattr(self, '_user_stopped_or_errored', False),
            getattr(self, '_failover_triggered', False),
            getattr(self, 'total_time', 0),
            getattr(self, 'current_time', 0),
        ):
            if self._attempt_midstream_failover('premature_eof'):
                return
        self._playback_stopped = True
        self._playback_ended = True
        self._persist_kodi_subtitle_delay()
        self._clear_failover_attempts()
        self._clear_scene_markers()
        self._cleanup_kodi_bookmarks()
        control.closeAllDialogs()
        # Only purge temp subs when no next playlist episode is queued; during Zero-Wait
        # transitions, the incoming episode writes its own temp subs concurrently and
        # purges stale ones before writing.
        has_next_item = playList.size() > 1 and (playList.getposition() < 0 or playList.getposition() < playList.size() - 1)
        if not has_next_item:
            clear_trakt_ids()
            try:
                from resources.lib.ui import embed_extractor
                embed_extractor.del_subs()
            except Exception:
                pass
            try:
                from resources.lib import subtitles
                subtitles.clear_active_playback_meta()
            except Exception:
                pass
        target_file = self._resolve_resume_target_file()
        scrobble_dispatcher.persist_video_resume_point(target_file, 0, getattr(self, 'total_time', 0) or 0)
        control.clean_memory()
        if not has_next_item:
            self._refresh_widgets_on_stop()

    def onPlayBackError(self):
        if control.getGlobalProp('kanso.preview_mode') == 'true':
            return
        if (
            not getattr(self, '_user_stopped_or_errored', False)
            and not getattr(self, '_failover_triggered', False)
        ):
            if (getattr(self, 'total_time', 0) or 0) > 60 and (getattr(self, 'current_time', 0) or 0) > 15:
                if self._attempt_midstream_failover('playback_error'):
                    return
            elif getattr(self, 'mal_id', None) and getattr(self, 'episode', None) is not None:
                if self._attempt_midstream_failover('startup_error'):
                    return
        self._playback_stopped = True
        self._user_stopped_or_errored = True
        self._clear_subtitle_sync_properties()
        self._clear_preresolved_properties()
        self._clear_failover_attempts()
        self._clear_scene_markers()
        self._cleanup_kodi_bookmarks()
        clear_trakt_ids()
        control.closeAllDialogs()
        playList.clear()
        control.playerWindow.clearProperty('kanso.playlist.built_mal_id')
        try:
            from resources.lib.ui import embed_extractor
            embed_extractor.del_subs()
        except Exception:
            pass
        try:
            from resources.lib import subtitles
            subtitles.clear_active_playback_meta()
        except Exception:
            pass
        mem_state = control.enforce_memory_watermark(context='playback_stopped')
        if not mem_state.get('triggered'):
            control.clean_memory()
        self._refresh_widgets_on_stop()

    # ── Playlist Building ─────────────────────────────────────────────────

    def _resolve_filler_skip_flags(self):
        """Return (should_skip_filler, should_skip_mixed) honoring Series Playback Profile over global settings."""
        return playback_monitor.resolve_filler_skip_flags(getattr(self, 'series_override', None))

    def _load_merged_filler_map(self, upcoming_episodes):
        """Return {ep_num: filler_tag} combining DB filler_ranges and indexers.get_show_filler_data."""
        return playback_monitor.load_merged_filler_map(self.mal_id, upcoming_episodes)

    @staticmethod
    def _is_skipped_filler_episode(ep_row, filler_map, should_skip_filler, should_skip_mixed):
        """Return True if *ep_row* is a filler/recap (or mixed when enabled) episode that should be skipped."""
        return playback_monitor.is_skipped_filler_episode(
            ep_row, filler_map, should_skip_filler, should_skip_mixed
        )

    def _get_next_playable_episode(self, current_ep: int) -> int:
        """Return the next non-skipped episode number after *current_ep* honoring skip_filler_mode."""
        return playback_monitor.get_next_playable_episode(
            current_ep,
            self.episodes,
            self.mal_id,
            series_override=getattr(self, 'series_override', None),
            filler_loader=self._load_merged_filler_map,
        )

    def _ensure_kanso_playlist(self):
        """Build or rebuild the Kanso playlist when Kodi's autoplaynextitem pre-populated it."""
        if not self.episodes or self.media_type != 'episode':
            return
        pl_size = playList.size()
        if pl_size == 1:
            self.build_playlist()
            return
        if pl_size <= 1:
            return
        built_mal = control.playerWindow.getProperty('kanso.playlist.built_mal_id')
        if built_mal == str(self.mal_id or ''):
            return
        pos = playList.getposition()
        if pos < 0:
            return
        removed = 0
        for idx in range(pl_size - 1, pos, -1):
            try:
                payload = json.dumps({
                    'jsonrpc': '2.0',
                    'method': 'Playlist.Remove',
                    'params': {'playlistid': 1, 'position': idx},
                    'id': 1,
                })
                resp = xbmc.executeJSONRPC(payload)
                if resp and '"error"' not in str(resp):
                    removed += 1
            except Exception as e:
                control.log(f"Player: Playlist.Remove failed at pos {idx}: {e}", 'debug')
                break
        if removed > 0 or pos == pl_size - 1:
            control.log(
                f"Player: Replaced Kodi pre-populated playlist (trimmed {removed} item(s) after pos {pos}) for MAL {self.mal_id}",
                'info'
            )
            self.build_playlist()

    _ensure_otaku_playlist = _ensure_kanso_playlist

    def build_playlist(self):
        control.playerWindow.setProperty('kanso.playlist.built_mal_id', str(self.mal_id or ''))
        def _ep_num(ep):
            try:
                return int(ep.get('number') or 0)
            except (ValueError, TypeError, AttributeError):
                return 0

        sorted_episodes = sorted(self.episodes or [], key=_ep_num)
        if not control.getBool('playlist.unaired'):
            from resources.lib.AnimeSchedule import get_anime_schedule
            airing_anime = get_anime_schedule(self.mal_id)

            if airing_anime and airing_anime.get('current_episode'):
                episode_count = int(airing_anime['current_episode'])
                sorted_episodes = [ep for ep in sorted_episodes if _ep_num(ep) <= episode_count]

        try:
            current_ep = int(self.episode or 0)
        except (ValueError, TypeError):
            current_ep = 0

        upcoming_episodes = [ep for ep in sorted_episodes if _ep_num(ep) > current_ep]

        # NF-03: Binge Auto-Skip Filler Episodes (Series Playback Profile overrides global Filler sub-settings)
        should_skip_filler, should_skip_mixed = self._resolve_filler_skip_flags()
        if should_skip_filler and upcoming_episodes:
            filler_map = self._load_merged_filler_map(upcoming_episodes)
            non_filler = [
                ep for ep in upcoming_episodes
                if not self._is_skipped_filler_episode(ep, filler_map, should_skip_filler, should_skip_mixed)
            ]
            if non_filler:
                skipped_cnt = len(upcoming_episodes) - len(non_filler)
                if skipped_cnt > 0:
                    control.log(f"Player: Binge auto-skip excluded {skipped_cnt} filler episode(s) from playlist", 'info')
                upcoming_episodes = non_filler

        video_data = indexers.process_episodes(upcoming_episodes, '') if upcoming_episodes else []
        playlist = control.bulk_dir_list(video_data, True)

        for i, item in enumerate(playlist):
            url, listitem = item[0], item[1]

            # Calculate the actual episode number from the sorted upcoming episode
            actual_episode_number = _ep_num(upcoming_episodes[i]) if i < len(upcoming_episodes) else (current_ep + i + 1)
            payload = f"{self.mal_id}/{actual_episode_number}"

            # Add context menu with correct episode number
            context_menu = [
                ('Playback Options', f'RunPlugin(plugin://{control.ADDON_ID}/playback_options/{payload})'),
                ('Marked as Watched [COLOR blue]WatchList[/COLOR]', f'RunPlugin(plugin://{control.ADDON_ID}/marked_as_watched/{payload})')
            ]
            listitem.addContextMenuItems(context_menu)

            control.playList.add(url=url, listitem=listitem)

        # Tier-2 finale UX: when on the last episode of a finished season, queue Episode 1 of direct sequel
        if not upcoming_episodes and control.getBool('smartplay.continue_sequel', default=True):
            try:
                seq = database.get_sequel_mal_id(self.mal_id, fetch_remote=True)
                seq_mid = seq.get('mal_id') if isinstance(seq, dict) else None
                if seq_mid and str(seq_mid) != str(self.mal_id):
                    seq_title = (seq.get('mal_title') or f"Anime {seq_mid}").strip()
                    pic = database.normalize_mal_picture_url(seq.get('mal_picture'))
                    is_movie = str(seq.get('anime_media_type') or '').upper() == 'MOVIE'
                    seq_url_path = f"play_movie/{seq_mid}/" if is_movie else f"play/{seq_mid}/1"
                    seq_uid_raw = database.get_unique_ids(seq_mid, 'mal_id') or {}
                    seq_uids = {
                        str(k): str(v)
                        for k, v in seq_uid_raw.items()
                        if v is not None and str(v).strip() not in ('', 'None', 'null')
                    }
                    seq_uids['mal_id'] = str(seq_mid)
                    seq_uids['mal'] = str(seq_mid)
                    seq_season = seq.get('thetvdb_season')
                    seq_info = {
                        'title': seq_title,
                        'tvshowtitle': seq_title,
                        'episode': 1,
                        'mediatype': 'movie' if is_movie else 'episode',
                        'UniqueIDs': seq_uids,
                    }
                    if not is_movie and seq_season is not None and str(seq_season).isdigit():
                        seq_info['season'] = int(seq_season)
                    seq_item = {
                        'url': seq_url_path,
                        'name': f"Sequel: {seq_title} - Episode 1" if not is_movie else f"Sequel: {seq_title}",
                        'isfolder': False,
                        'isplayable': True,
                        'cm': [],
                        'image': {'icon': pic, 'thumb': pic, 'poster': pic} if pic else {},
                        'info': seq_info,
                    }
                    seq_built = control.bulk_dir_list([seq_item], True)
                    for s_url, s_li in seq_built or ():
                        control.playList.add(url=s_url, listitem=s_li)
            except Exception as e:
                control.log(f"Player: build_playlist sequel lookup failed: {e}", 'debug')

    def getWatchedPercent(self):
        return scrobble_dispatcher.compute_watched_percent(self.current_time, self.total_time)

    def _update_watched_progress(self):
        """Update local SQLite eps_watched and remote watchlist trackers once threshold is reached."""
        if self.updated:
            return
        self.updated = True
        scrobble_dispatcher.dispatch_watched_progress(
            self.mal_id,
            self.episode,
            watchlist_update_fn=self._watchlist_update,
        )

    def onWatchedPercent(self):
        while self.isPlaying() and not self.updated:
            try:
                self.current_time = self.getTime()
            except RuntimeError:
                break
            watched_percentage = (self.current_time / self.total_time) * 100 if self.total_time else 0

            if watched_percentage > self.update_percent:
                self._update_watched_progress()
                break
            if control.monitor.waitForAbort(5):
                break

    def _finalize_keepalive_cleanup(self):
        """Signal background skip workers to stop and release SWIG proxies cleanly."""
        self._playback_stopped = True
        done_event = getattr(self, '_skip_done_event', None)
        if done_event is not None and not done_event.is_set():
            done_event.wait(timeout=1.5)
        skip_thread = getattr(self, '_skip_thread', None)
        if skip_thread is not None and skip_thread.is_alive():
            skip_thread.join(timeout=0.5)
        self._skip_thread = None

        if getattr(self, 'vtag', None) is not None:
            self.vtag = None
        if getattr(self, '_monitor', None) is not None:
            del self._monitor
            self._monitor = None

        # Clear pre-resolved stream properties only on explicit stop/error or single-item playback
        # (never wipe fresh preResolved_* properties prepared by active mid-stream NF-11 failover).
        if not getattr(self, '_failover_triggered', False) and (
            getattr(self, '_user_stopped_or_errored', False) or playList.size() <= 1
        ):
            self._clear_preresolved_properties()

        try:
            control.release_kodi_proxies()
        except Exception:
            pass

    def keepAlive(self):
        # Monitor the Playback with optimized wait (30s outlasts Kodi dispatch + 20s CURL open timeout)
        self._monitor = Monitor()
        for i in range(60):  # 60 * 0.5s = 30s startup budget
            if self._monitor.playbackerror:
                self._clear_preresolved_properties()
                if self._attempt_midstream_failover('playback_error'):
                    self._finalize_keepalive_cleanup()
                    return
                self._user_stopped_or_errored = True
                self._cleanup_kodi_bookmarks()
                self._finalize_keepalive_cleanup()
                return control.log('playbackerror', 'warning')
            if self.isPlayingVideo() and self.getTotalTime() != 0:
                break
            if self._monitor.waitForAbort(0.5):  # Check every 0.5 seconds
                break

        # Check if the player is playing a video
        if not self.isPlayingVideo():
            if (
                not self._monitor.abortRequested()
                and not getattr(self, '_playback_ended', False)
                and not getattr(self, '_user_stopped_or_errored', False)
                and not getattr(self, '_failover_triggered', False)
            ):
                pr_mal = control.playerWindow.getProperty('kanso.preResolved_malId')
                pr_ep = control.playerWindow.getProperty('kanso.preResolved_episode')
                if pr_mal == str(getattr(self, 'mal_id', '') or '') and pr_ep == str(getattr(self, 'episode', '') or ''):
                    self._clear_preresolved_properties()
                if self._attempt_midstream_failover('startup_timeout'):
                    self._finalize_keepalive_cleanup()
                    return
            self._cleanup_kodi_bookmarks()
            self._finalize_keepalive_cleanup()
            control.log('Failed to start video playback', 'warning')
            return

        # Video playback confirmed active; clear any stale stop flag from earlier transitions
        self._playback_stopped = False

        # Grab the seek time if available
        if self.resume:
            self.seekTime(self.resume)

        # Grab the video tags
        self.vtag = self.getVideoInfoTag()
        self.media_type = self.vtag.getMediaType()
        self.total_time = int(self.getTotalTime())

        # Continue with the rest of the method after playback is confirmed
        # Trakt scrobbling support (clean non-null IDs with fallback enrichment)
        if control.getBool('trakt.enabled'):
            publish_trakt_ids(self.mal_id, fetch_remote=True)
        else:
            clear_trakt_ids()

        # Always record current show & episode in watch history and consecutive autoplay count
        scrobble_dispatcher.record_playback_start(self.mal_id, self.episode, playlist_size=playList.size())

        # Publish rich active-playback metadata for auto-download & Kodi OSD Subtitle Download service
        try:
            from resources.lib import subtitles as _subs_mod
            _active_video_info = {
                'title': self.vtag.getTitle() if self.vtag else '',
                'tvshowtitle': self.vtag.getTVShowTitle() if self.vtag else '',
                'originaltitle': self.vtag.getOriginalTitle() if self.vtag else '',
                'season': self.vtag.getSeason() if self.vtag else '',
                'episode': self.episode or (self.vtag.getEpisode() if self.vtag else ''),
                'year': self.vtag.getYear() if self.vtag else '',
                'UniqueIDs': database.get_unique_ids(self.mal_id, 'mal_id') or {},
            }
            _subs_mod.publish_active_playback_meta(_active_video_info, mal_id=str(self.mal_id or ''))
        except Exception as e:
            control.log(f'Player: Failed publishing active subtitle meta: {e}', 'debug')

        # Record Kodi's initial per-file SubtitleDelay (read-only MyVideos*.db) before external subs bake offsets
        self._sub_delay_persisted = False
        self._clear_subtitle_sync_properties()
        try:
            self._playing_file = str(self.getPlayingFile() or '')
        except Exception:
            self._playing_file = ''
        init_kodi_delay = _read_kodi_subtitle_delay_ms(self._subtitle_delay_candidate_paths())
        self._initial_kodi_sub_delay_ms = int(init_kodi_delay) if init_kodi_delay is not None else 0
        control.playerWindow.setProperty('kanso.subtitle.initial_kodi_delay_ms', str(self._initial_kodi_sub_delay_ms))

        # Continue with audio/subtitle setup which is needed immediately
        if self.type not in ['embed', 'direct']:
            self.setup_audio_and_subtitles()
        elif self.provider in EMBED_SKIP_PREFIXES:
            self.setup_audio_and_subtitles()
        else:
            # Even for embed/direct streams, verify subtitles exist; auto-download if none attached
            self._ensure_subtitles_available()

        # Handle different media types
        self._ensure_kanso_playlist()

        if self.media_type != 'movie':
            # Demuxer Chapter Fallback Chain:
            # 1. Direct query of native Kodi 22 demuxer chapters (Player.GetChapters), decoupled from ffprobe
            if not self.ffprobe_chapters:
                self.query_demuxer_chapters()

            if self.ffprobe_chapters:
                self.process_ffprobe_chapter_skips()

            # 2. Only wait for external skip APIs when embedded chapters did not already resolve both intro and outro
            if not (self.skipintro_aniskip and self.skipoutro_aniskip):
                timeout = 30
                while not self._skip_processed and timeout > 0:
                    if self._playback_stopped or not self.isPlaying() or (self._monitor and self._monitor.abortRequested()):
                        break
                    xbmc.sleep(100)
                    timeout -= 1
                if not (self.skipintro_aniskip or self.skipoutro_aniskip):
                    self.process_ffprobe_chapter_skips()

            self._publish_scene_markers()

            # Unified playback monitoring loop: handles intro skip, watched %, and outro/playing next concurrently
            self._run_unified_episode_monitor()
        else:
            self.query_demuxer_chapters()
            self._publish_scene_markers()
            self.onWatchedPercent()

        # Continue monitoring until playback finishes (responsive 200ms slices + NF-11 stall watchdog)
        stagnant_cycles = 0
        last_pos = int(self.current_time or 0)
        while not self._playback_stopped and self.isPlaying():
            try:
                cur_pos = int(self.getTime())
                self.current_time = cur_pos
            except RuntimeError:
                break
            paused = bool(xbmc.getCondVisibility("Player.Paused"))
            stagnant_cycles, last_pos, stall_hit = playback_monitor.evaluate_stagnant_stall(
                paused, self.total_time, cur_pos, last_pos, stagnant_cycles, threshold=6
            )
            if stall_hit:
                control.log(f"Player: Mid-stream buffer stall detected at {cur_pos}s (stagnant_cycles={stagnant_cycles}); handling stall recovery", 'info')
                if self._handle_buffer_stall():
                    break
                stagnant_cycles = 0
            for _ in range(25):  # 25 x 200ms = 5000ms max, checks stop/abort every 200ms
                if self._playback_stopped or not self.isPlaying() or (self._monitor and self._monitor.abortRequested()):
                    break
                xbmc.sleep(200)

        # Cleanup — signal background skip workers to stop before releasing SWIG proxies
        self._finalize_keepalive_cleanup()

    # ── Skip Intro / Outro / Playing Next ──────────────────────────────

    def _safe_seek_time(self, target_pos):
        """Seek only while playback is active, absorbing Kodi EOF RuntimeError."""
        if self._playback_stopped or not self.isPlaying():
            return False
        try:
            self.seekTime(target_pos)
            return True
        except RuntimeError as e:
            control.log(f'Player: seekTime({target_pos}) skipped after playback ended: {e}', 'debug')
            return False

    def _run_unified_episode_monitor(self):
        """Unified monitoring loop for intro skip, watched percent, and outro/playing next."""
        intro_enabled = control.getBool('smartplay.skipintrodialog') or self.skipintro_aniskip_auto
        intro_handled = not intro_enabled

        playnext_enabled = control.getBool('smartplay.playingnextdialog')
        playnext_time = control.getInt('playingnext.time') if playnext_enabled else 0
        outro_enabled = (playnext_time > 0) or self.skipoutro_aniskip_auto or (self.skipoutro_aniskip and self.skipoutro_start > 0)
        outro_handled = not outro_enabled
        prescrape_triggered = False
        stagnant_ms = 0
        last_poll_ms = 2000
        last_pos = float(self.current_time or 0)

        while not self._playback_stopped and self.isPlaying() and not (intro_handled and self.updated and outro_handled):
            # When player is paused, yield to prevent CPU churn and preserve hardware-plane rendering
            if xbmc.getCondVisibility("Player.Paused"):
                stagnant_ms = 0
                for _ in range(5):
                    if self._playback_stopped or not self.isPlaying() or (self._monitor and self._monitor.abortRequested()):
                        break
                    xbmc.sleep(200)
                continue

            try:
                exact_pos = float(self.getTime())
                self.current_time = int(exact_pos)
                if (self.total_time or 0) <= 0:
                    self.total_time = int(self.getTotalTime())
            except RuntimeError:
                break

            if (self.total_time or 0) > 120 and abs(exact_pos - last_pos) < 0.5:
                stagnant_ms += last_poll_ms
                if stagnant_ms >= 16000:
                    if self._handle_buffer_stall():
                        break
                    stagnant_ms = 0
            else:
                stagnant_ms = 0
                last_pos = exact_pos

            intro_start = self.skipintro_start if self.skipintro_aniskip else (control.getInt('skipintro.delay') or 1)
            intro_end = self.skipintro_end if self.skipintro_aniskip else intro_start + control.getInt('skipintro.duration')

            # 1. Intro Skip check
            if not intro_handled:
                if exact_pos > intro_end:
                    intro_handled = True
                elif exact_pos >= intro_start:
                    next_end = self._contiguous_skip_end(intro_end) if control.getBool('smartplay.scene_markers', default=True) else None
                    target_end = next_end or intro_end
                    if self.skipintro_aniskip_auto and self.skipintro_aniskip:
                        if self._safe_seek_time(target_end):
                            control.log(f'Auto-skipped intro: {intro_start:g}-{target_end:g}', 'info')
                        else:
                            break
                    else:
                        PlayerDialogs().show_skip_intro(self.skipintro_aniskip, intro_end, next_marker_end=next_end)
                    intro_handled = True

            # 2. Watched Percentage check & 70% Background Pre-Scraping
            if self.total_time > 0:
                watched_percentage = (exact_pos / self.total_time) * 100
                if not self.updated and watched_percentage > self.update_percent:
                    self._update_watched_progress()

                if not prescrape_triggered and watched_percentage >= 70:
                    prescrape_triggered = True
                    self._trigger_background_prescrape()

            # 3. Outro Skip & Playing Next check
            if not outro_handled and self.total_time > 0:
                time_remaining = self.total_time - exact_pos
                if self.skipoutro_aniskip_auto and self.skipoutro_aniskip and exact_pos >= self.skipoutro_start and self.skipoutro_start > 0:
                    if self.skipoutro_end > 0:
                        if self._safe_seek_time(self.skipoutro_end):
                            control.log(f'Auto-skipped outro: {self.skipoutro_start:g}-{self.skipoutro_end:g}', 'info')
                        else:
                            break
                    outro_handled = True
                elif self._should_show_dialog(time_remaining, playnext_time):
                    if not self._check_still_watching():
                        break
                    if control.getBool('smartplay.binge_mode', default=False):
                        try:
                            cur_ep = int(self.episode)
                            next_ep = self._get_next_playable_episode(cur_ep)
                            next_ep_str = f"Episode {next_ep}"
                        except (ValueError, TypeError):
                            next_ep_str = "Next Episode"
                        control.notify(control.ADDON_NAME, f"Up Next: {next_ep_str}...", sound=False)
                        if self.skipoutro_aniskip and self.skipoutro_end > 0:
                            if self._safe_seek_time(self.skipoutro_end):
                                control.log(f'Auto-skipped outro (binge mode): {self.skipoutro_start:g}-{self.skipoutro_end:g}', 'info')
                            else:
                                break
                        outro_handled = True
                    else:
                        if self.skipoutro_aniskip and not self.skipoutro_aniskip_auto:
                            PlayerDialogs().display_dialog(True, self.skipoutro_end)
                        elif not self.skipoutro_aniskip and playnext_time > 0:
                            PlayerDialogs().display_dialog(False, 0)
                        outro_handled = True

            if intro_handled and self.updated and outro_handled:
                break

            # Tighten polling from 2000ms -> 200ms within 6s of an upcoming skip boundary for <=0.2s accuracy
            near_intro = not intro_handled and 0.0 <= (intro_start - exact_pos) <= 6.0
            near_outro = not outro_handled and self.skipoutro_start > 0 and 0.0 <= (self.skipoutro_start - exact_pos) <= 6.0
            poll_slices = 1 if (near_intro or near_outro) else 10
            last_poll_ms = poll_slices * 200
            for _ in range(poll_slices):
                if self._playback_stopped or not self.isPlaying() or (self._monitor and self._monitor.abortRequested()):
                    break
                xbmc.sleep(200)

    def _trigger_background_prescrape(self):
        """Pre-warm scraper cache for the next episode in background at ~70% playback"""
        try:
            if not control.getBool('smartplay.prescrape', default=True):
                return
            if not self.mal_id or getattr(self, 'media_type', None) == 'movie':
                return
            try:
                current_ep = int(self.episode)
            except (ValueError, TypeError):
                return
            next_ep = self._get_next_playable_episode(current_ep)

            # Skip pre-scraping when playing a movie or the final episode of a series
            if self.episodes and next_ep > len(self.episodes):
                return
            if not self.episodes and playList.size() <= 1:
                show_row = database.get_show(self.mal_id)
                if show_row and isinstance(show_row, dict):
                    kodi_meta = database.loads(show_row.get('kodi_meta'))
                    if isinstance(kodi_meta, dict):
                        if str(kodi_meta.get('mediatype') or '').lower() == 'movie':
                            return
                        try:
                            total_eps = int(kodi_meta.get('episodes') or 0)
                        except (ValueError, TypeError):
                            total_eps = 0
                        if total_eps > 0 and next_ep > total_eps:
                            return

            episode_data = database.get_episode(self.mal_id)
            season = episode_data.get('season') if episode_data else None

            # If a cached season pack already covers next_ep, no background scraping is needed
            cached_pack = database.get_season_pack(self.mal_id, season)
            if cached_pack and source_utils.season_pack_covers_episode(cached_pack, next_ep):
                control.log(f"Player: Pre-scrape bypassed — cached season pack covers ep {next_ep}", level='info')
                if control.getBool('smartplay.kodi_bookmarks', default=False):
                    threading.Thread(
                        target=fetch_skip_windows_for_bookmarks,
                        args=(self.mal_id, next_ep),
                        kwargs={'budget_s': 4.0},
                        name="Kanso-SkipWarmThread",
                        daemon=True,
                    ).start()
                return

            def prescrape_worker():
                try:
                    if control.getBool('smartplay.kodi_bookmarks', default=False):
                        fetch_skip_windows_for_bookmarks(self.mal_id, next_ep, budget_s=4.0)
                    control.log(f"Player: Background pre-scraping ep {next_ep} for {self.mal_id}", level='info')
                    if control.is_low_memory():
                        control.log("Player: Throttling background pre-scrape on low-memory device", level='info')
                        if control.monitor.waitForAbort(1):
                            return
                    from resources.lib import MetaBrowser
                    sources = MetaBrowser.get_sources(self.mal_id, next_ep, 'show', rescrape=False, source_select=False, silent=True)
                    if sources:
                        control.log(f"Player: Background pre-scrape complete for ep {next_ep} ({len(sources)} source(s) pre-cached)", level='info')
                        # Zero-Wait Pre-Resolved Stream Handoff
                        if control.getBool('smartplay.preresolve', default=True) and control.getBool('general.smartplay') and control.getInt('general.playstyle.episode') != 1:
                            from resources.lib.windows.resolver import resolve_silent
                            res_data = resolve_silent(sources, next_ep, self.mal_id)
                            if res_data and res_data.get('url'):
                                control.playerWindow.setProperty('kanso.preResolved_url', str(res_data['url']))
                                control.playerWindow.setProperty('kanso.preResolved_malId', str(self.mal_id))
                                control.playerWindow.setProperty('kanso.preResolved_episode', str(next_ep))
                                control.playerWindow.setProperty('kanso.preResolved_data', json.dumps(res_data))
                                control.log(f"Player: Zero-Wait direct stream pre-resolved for {self.mal_id} Ep {next_ep}", level='info')
                            else:
                                control.log(
                                    f"Player: Zero-Wait pre-resolve did not verify a stream for {self.mal_id} Ep {next_ep} ({len(sources)} source(s) remaining in cache)",
                                    level='debug',
                                )
                except Exception as e:
                    control.log(f"Player: Pre-scrape background task error: {e}", level='warning')

            t = threading.Thread(target=prescrape_worker, name="Kanso-PreScrapeThread", daemon=True)
            t.start()
        except Exception as e:
            control.log(f"Player: Failed to launch pre-scrape: {e}", level='warning')

    def _check_still_watching(self):
        """Evaluate if the 'Still Watching?' binge safeguard should be triggered."""
        try:
            stillwatching_count = control.getInt('smartplay.stillwatching_count', default=3)
            if stillwatching_count <= 0:
                return True

            consecutive_str = control.playerWindow.getProperty('kanso.consecutive_autoplay')
            consecutive = int(consecutive_str) if consecutive_str and consecutive_str.isdigit() else 1

            if consecutive >= stillwatching_count:
                control.log(f"Player: Triggering 'Still Watching?' safeguard (consecutive={consecutive}, limit={stillwatching_count})", 'info')
                from resources.lib.windows.still_watching import StillWatchingXML
                title = control.playerWindow.getProperty('item.info.tvshowtitle') or getattr(self, 'title', '')
                keep_watching = run_modal(
                    StillWatchingXML,
                    'still_watching.xml',
                    control.ADDON_PATH,
                    actionArgs={'title': title},
                )
                if keep_watching:
                    control.log("Player: User confirmed 'Keep Watching' — resetting consecutive counter", 'info')
                    control.playerWindow.setProperty('kanso.consecutive_autoplay', '0')
                    return True
                else:
                    control.log("Player: Still Watching unanswered or stopped — halting playback", 'info')
                    self._playback_stopped = True
                    control.playList.clear()
                    self.stop()
                    control.playerWindow.clearProperty('kanso.consecutive_autoplay')
                    return False
            return True
        except Exception as e:
            control.log(f"Player: Error during still watching check: {e}", 'warning')
            return True

    def _should_show_dialog(self, time_remaining, playnext_time):
        """Determine if we should show a dialog - simplified"""
        return playback_monitor.should_show_outro_dialog(
            self.skipoutro_aniskip,
            self.skipoutro_aniskip_auto,
            self.skipoutro_start,
            self.current_time,
            time_remaining,
            playnext_time,
        )

    # ── Audio & Subtitle Setup ────────────────────────────────────────

    def _query_player_streams(self, max_attempts=10):
        """Poll Player.GetProperties for audio & subtitle tracks with brief demuxer warmup."""
        query = {
            'jsonrpc': '2.0',
            "method": "Player.GetProperties",
            "params": {
                "playerid": 1,
                "properties": ["subtitles", "audiostreams"]
            },
            "id": 1
        }
        audio_streams = []
        subtitle_streams = []
        for _ in range(max_attempts):
            response = control.jsonrpc(query)
            if isinstance(response, dict) and 'result' in response:
                player_properties = response['result']
                audio_streams = player_properties.get('audiostreams', []) or []
                subtitle_streams = player_properties.get('subtitles', []) or []
                if audio_streams or subtitle_streams:
                    break
            if control.monitor.waitForAbort(0.2):
                break
        return audio_streams, subtitle_streams

    def _trigger_auto_subtitle_download(self, preferred_subtitle_lang='', is_eng_audio=False):
        """Trigger automatic external subtitle download when no matching subtitles are available."""
        if not control.getBool('subtitles.enabled', True) or not control.getBool('subtitles.auto_search', True):
            return False
        if preferred_subtitle_lang and str(preferred_subtitle_lang).lower() == 'none':
            return False
        # Do not auto-download unwanted full dialogue subs over English Dub unless dubsubtitles, prefer_forced,
        # or an explicit Series Playback Profile subtitle override is configured.
        has_series_sub_override = bool(
            getattr(self, '_series_sub_override', False) or getattr(self, '_series_sub_mode_override', False)
        )
        if is_eng_audio and not has_series_sub_override and not control.getBool('general.dubsubtitles') and not control.getBool('subtitles.prefer_forced'):
            control.log("Player: English audio active with dubsubtitles disabled; skipping external subtitle auto-download", 'debug')
            return False
        try:
            self._ensure_scene_markers_for_subtitle_calibration()
            from resources.lib import subtitles
            control.log("Player: No matching subtitle stream available; triggering native subtitles auto-download", 'info')
            return bool(subtitles.auto_download_subtitles())
        except Exception as e:
            control.log(f"Player: Native subtitles trigger error: {e}", 'warning')
            return False

    def _ensure_subtitles_available(self):
        """Verify subtitle presence for embed/direct/kodi-language streams and auto-download if absent."""
        if not control.getBool('subtitles.enabled', True) or not control.getBool('subtitles.auto_search', True):
            return False
        audio_streams, subtitle_streams = self._query_player_streams(max_attempts=5)
        from resources.lib.subtitles import languages as sub_langs
        preferred_lang = sub_langs.get_preferred_subtitle_language()
        if not preferred_lang or preferred_lang == 'none':
            return False

        # Check if any existing stream already matches preferred language
        has_matching_sub = any(
            is_language_match(s.get('language'), s.get('name'), preferred_lang)
            for s in subtitle_streams
        )
        only_signs_embed = (
            control.getGlobalProp('kanso.embed_sub_signs_only') == 'true'
            and control.getGlobalProp('kanso.embed_sub_has_full_dialog') != 'true'
            and not control.getBool('subtitles.prefer_forced')
        )
        if has_matching_sub and not only_signs_embed:
            return True

        # Determine if active audio is English (for dubsubtitles guard)
        is_eng_audio = False
        if audio_streams:
            first_audio = audio_streams[0]
            is_eng_audio = is_language_match(first_audio.get('language'), first_audio.get('name'), 'eng')
            if not is_eng_audio and len(audio_streams) == 1:
                s_lang_low = str(first_audio.get('language') or '').strip().lower()
                s_name_low = str(first_audio.get('name') or '').strip().lower()
                if s_lang_low in ('', 'und', 'unknown') and not s_name_low:
                    if control.playerWindow.getProperty('kanso.active_source_is_dub') == 'true':
                        is_eng_audio = True
                        control.log("Player: Single-track stream tagged as Dub; treating audio stream 0 as English", 'info')

        return self._trigger_auto_subtitle_download(preferred_subtitle_lang=preferred_lang, is_eng_audio=is_eng_audio)

    def setup_audio_and_subtitles(self):
        """Handle audio and subtitle setup, plus automatic external subtitle download when none exist."""
        kodi_lang_mode = control.getBool('general.kodi_language')
        has_audio_ovr = getattr(self, '_series_audio_override', False)
        has_sub_ovr = getattr(self, '_series_sub_override', False)
        has_mode_ovr = getattr(self, '_series_sub_mode_override', False)

        if kodi_lang_mode and not (has_audio_ovr or has_sub_ovr or has_mode_ovr):
            # Kodi manages language selection, but still auto-download subtitles when no matching track exists
            self._ensure_subtitles_available()
            return

        audios = ['jpn', 'eng']

        subtitles = [
            "none", "eng", "jpn", "spa", "fre", "ger",
            "ita", "dut", "rus", "por", "kor", "chi",
            "ara", "hin", "tur", "pol", "swe", "nor",
            "dan", "fin"
        ]

        types = [
            "isdefault", "isforced", "isimpaired"
        ]

        # Allow Kodi's demuxer a brief window to asynchronously populate stream lists
        audio_streams, subtitle_streams = self._query_player_streams(max_attempts=10)

        preferred_audio_streams = audios[self.preferred_audio] if self.preferred_audio < len(audios) else 'jpn'
        preferred_subtitle_lang = subtitles[self.preferred_subtitle_setting] if self.preferred_subtitle_setting < len(subtitles) else 'eng'
        preferred_subtitle_type = types[self.preferred_subtitle_type] if self.preferred_subtitle_type < len(types) else 'isdefault'

        # Set preferred audio stream using multi-format language and name matching
        selected_audio_stream = None
        if not kodi_lang_mode or has_audio_ovr:
            for stream in audio_streams:
                s_lang = stream.get('language') or ''
                s_name = stream.get('name') or ''
                if is_language_match(s_lang, s_name, preferred_audio_streams):
                    self.setAudioStream(stream['index'])
                    selected_audio_stream = stream
                    control.log(f"Player: Selected audio stream {stream['index']} (lang={s_lang}, name={s_name}) matching '{preferred_audio_streams}'", 'info')
                    break
            else:
                # If no preferred audio stream is found, set to the default audio stream
                for stream in audio_streams:
                    if stream.get('isdefault', False):
                        self.setAudioStream(stream['index'])
                        selected_audio_stream = stream
                        control.log(f"Player: Fallback to default audio stream {stream['index']} (lang={stream.get('language')}, name={stream.get('name')})", 'info')
                        break
                else:
                    # If no default audio stream is found, set to the first available audio stream
                    if audio_streams:
                        self.setAudioStream(audio_streams[0]['index'])
                        selected_audio_stream = audio_streams[0]
                        control.log(f"Player: Fallback to first audio stream {audio_streams[0]['index']} (lang={audio_streams[0].get('language')}, name={audio_streams[0].get('name')})", 'info')
        else:
            for stream in audio_streams:
                if stream.get('isactive') or stream.get('isdefault'):
                    selected_audio_stream = stream
                    break
            if selected_audio_stream is None and audio_streams:
                selected_audio_stream = audio_streams[0]

        is_eng_audio = is_language_match(
            selected_audio_stream.get('language') if selected_audio_stream else '',
            selected_audio_stream.get('name') if selected_audio_stream else '',
            'eng'
        )
        if not is_eng_audio and len(audio_streams) == 1 and selected_audio_stream:
            s_lang_low = str(selected_audio_stream.get('language') or '').strip().lower()
            s_name_low = str(selected_audio_stream.get('name') or '').strip().lower()
            if s_lang_low in ('', 'und', 'unknown') and not s_name_low:
                if control.playerWindow.getProperty('kanso.active_source_is_dub') == 'true':
                    is_eng_audio = True
                    control.log("Player: Single-track stream tagged as Dub; treating audio stream 0 as English", 'info')

        # Determine target subtitle mode: 'dialog', 'signs', 'custom', or None
        if control.getBool('general.subtitles.keyword') or has_mode_ovr:
            kw_setting = self.preferred_subtitle_keyword
            if kw_setting == 4:
                # Option 4: Smart Pair (Dialog for Sub / Signs for Dub)
                target_mode = 'signs' if is_eng_audio else 'dialog'
            elif kw_setting == 2:
                # Option 2: Signs & Songs
                target_mode = 'signs'
            elif kw_setting == 3:
                # Option 3: Custom Keyword
                target_mode = 'custom'
            else:
                # Option 1: Dialog (Forced Full Dialogue everywhere, including English Dub)
                target_mode = 'dialog'
        else:
            target_mode = None

        custom_keyword = control.getSetting('subtitles.customkeyword') if target_mode == 'custom' else ''
        preferred_type = preferred_subtitle_type if control.getBool('general.subtitles.type') else None

        # Select and apply optimal subtitle stream
        subtitle_int = select_subtitle_stream(
            subtitle_streams=subtitle_streams,
            target_mode=target_mode,
            preferred_lang=preferred_subtitle_lang,
            custom_keyword=custom_keyword,
            preferred_type=preferred_type
        )

        if subtitle_int is not None:
            # Detect if the only available subtitle is a Signs/Forced-only track while Full Dialogue is requested
            selected_sub = next(
                (s for idx, s in enumerate(subtitle_streams) if s.get('index', idx) == subtitle_int),
                {},
            )
            sub_name_l = (selected_sub.get('name') or '').lower()
            is_signs_only_sub = bool(
                selected_sub.get('isforced', False)
                or any(kw in sub_name_l for kw in SIGNS_SUBTITLE_KEYWORDS)
                or (
                    control.getGlobalProp('kanso.embed_sub_signs_only') == 'true'
                    and control.getGlobalProp('kanso.embed_sub_has_full_dialog') != 'true'
                    and (len(subtitle_streams) == 1 or sub_name_l in ('', '(external)', 'english', 'eng'))
                )
            )
            want_full_dialogue = (
                target_mode == 'dialog'
                and preferred_subtitle_lang != "none"
                and not control.getBool('subtitles.prefer_forced')
                and (not is_eng_audio or control.getBool('general.dubsubtitles'))
            )

            auto_upgraded = False
            if is_signs_only_sub and want_full_dialogue:
                control.log(
                    "Player: Only Signs/Forced subtitle track available while Full Dialogue is requested; "
                    "triggering native subtitles auto-download",
                    'info',
                )
                auto_upgraded = self._trigger_auto_subtitle_download(
                    preferred_subtitle_lang=preferred_subtitle_lang,
                    is_eng_audio=is_eng_audio,
                )

            if not auto_upgraded:
                self.setSubtitleStream(subtitle_int)
                # Enable and Disable Subtitles based on active audio stream
                if preferred_subtitle_lang == "none":
                    self.showSubtitles(False)
                elif is_eng_audio:
                    # English Dub playing: respect general.dubsubtitles
                    if control.getBool('general.dubsubtitles'):
                        self.showSubtitles(True)
                    else:
                        self.showSubtitles(False)
                else:
                    # Japanese or foreign audio playing: show subtitles
                    self.showSubtitles(True)
        elif preferred_subtitle_lang != "none":
            # No matching internal subtitle stream found in video container:
            # Trigger native external subtitle search and auto-download if enabled
            loaded = self._trigger_auto_subtitle_download(
                preferred_subtitle_lang=preferred_subtitle_lang,
                is_eng_audio=is_eng_audio,
            )
            if not loaded:
                if len(subtitle_streams) > 0 and (not is_eng_audio or control.getBool('general.dubsubtitles')):
                    self.setSubtitleStream(0)
                    self.showSubtitles(True)
                else:
                    self.showSubtitles(False)
        elif not subtitle_streams or preferred_subtitle_lang == "none":
            # No valid subtitle stream found for current stream: ensure subtitles are disabled
            # so lingering external or temp subtitles from earlier episodes are not displayed
            self.showSubtitles(False)

    # ── Skip Time Processing (AniSkip / AnimeSkip / Embed / FFprobe chapters) ─

    def query_demuxer_chapters(self):
        """Query native Kodi 22 demuxer chapters via Player.GetChapters JSON-RPC directly."""
        try:
            res = control.jsonrpc({
                'jsonrpc': '2.0',
                'method': 'Player.GetChapters',
                'params': {'playerid': 1},
                'id': 1
            })
            if isinstance(res, dict) and isinstance(res.get('result'), dict):
                raw_ch = res['result'].get('chapters', [])
                if isinstance(raw_ch, list) and raw_ch:
                    parsed = playback_monitor.parse_kodi_chapters(raw_ch, total_time=self.total_time or 0)
                    if parsed:
                        self.ffprobe_chapters = parsed
                        control.log(f'Player: Populated {len(self.ffprobe_chapters)} chapter(s) via Kodi Player.GetChapters', 'info')
                        return True
        except Exception as e:
            control.log(f'Player: Kodi Player.GetChapters lookup failed: {e}', 'debug')
        return False

    def process_ffprobe_chapter_skips(self):
        """
        Intro/outro windows from native demuxer chapters or ffprobe container chapters.
        Embedded file chapters take priority over crowd-sourced external APIs (AniSkip/IntroDB/Anime-Skip)
        because they are authored directly on keyframes for the exact playing media file.
        """
        if not self.ffprobe_chapters:
            self.query_demuxer_chapters()

        if not self.ffprobe_chapters or not self.total_time:
            return

        windows = playback_monitor.extract_chapter_skip_windows(
            self.ffprobe_chapters,
            self.total_time,
            skipintro_offset=self.skipintro_offset,
            skipoutro_offset=self.skipoutro_offset,
            want_intro=bool(self.skipintro_aniskip_enable),
            want_outro=bool(self.skipoutro_aniskip_enable),
        )
        best_intro = windows.get('intro')
        if best_intro:
            self.skipintro_start = best_intro['start']
            self.skipintro_end = best_intro['end']
            self.skipintro_aniskip = True
            self.skipintro_from_chapters = True
            self._skipintro_source = 'chapter'
            control.log(
                f"Chapter intro [{best_intro['title']}] {self.skipintro_start:g}-{self.skipintro_end:g}s "
                f"(score={best_intro['score']}, priority over AniSkip/IntroDB)",
                'info',
            )
        best_outro = windows.get('outro')
        if best_outro:
            self.skipoutro_start = best_outro['start']
            self.skipoutro_end = best_outro['end']
            self.skipoutro_aniskip = True
            self.skipoutro_from_chapters = True
            self._skipoutro_source = 'chapter'
            control.log(
                f"Chapter outro [{best_outro['title']}] {self.skipoutro_start:g}-{self.skipoutro_end:g}s "
                f"(priority over AniSkip/IntroDB)",
                'info',
            )

    def _apply_skip_interval(self, kind, interval, source_label):
        """Record intro or outro skip bounds with series/global offset and source tag.

        Embedded file chapters always take priority over external skip APIs.
        """
        if not isinstance(interval, dict) or 'startTime' not in interval or 'endTime' not in interval:
            return False
        if kind == 'intro':
            if self.skipintro_from_chapters:
                return False
            self.skipintro_start = round(max(0.0, float(interval['startTime']) + self.skipintro_offset), 2)
            self.skipintro_end = round(float(interval['endTime']) + self.skipintro_offset, 2)
            self.skipintro_aniskip = True
            self.skipintro_from_chapters = False
            self._skipintro_source = source_label
            return True
        if kind == 'outro':
            if self.skipoutro_from_chapters:
                return False
            start = round(max(0.0, float(interval['startTime']) + self.skipoutro_offset), 2)
            end = round(float(interval['endTime']) + self.skipoutro_offset, 2)
            total = float(self.total_time or 0)
            if total > 10.0 and end > total:
                clamped_end = round(total - 0.5, 2)
                if clamped_end > start:
                    end = clamped_end
            if 600.0 <= total <= 3600.0 and (start < total * 0.78 or (total - end) > 150.0):
                control.log(
                    f'Skipping implausible {source_label} outro {start:g}-{end:g}s (total={total:g}s)',
                    'warning',
                )
                return False
            self.skipoutro_start = start
            self.skipoutro_end = end
            self.skipoutro_aniskip = True
            self.skipoutro_from_chapters = False
            self._skipoutro_source = source_label
            return True
        return False

    def process_aniskip(self):
        # AniSkip fallback when embedded chapters did not provide intro/outro
        if self.skipintro_aniskip_enable and not self.skipintro_aniskip:
            skipintro_aniskip_res = aniskip.get_skip_times(self.mal_id, self.episode, 'op')
            if not skipintro_aniskip_res or not skipintro_aniskip_res.get('results'):
                skipintro_aniskip_res = aniskip.get_skip_times(self.mal_id, self.episode, 'mixed-op')
            if skipintro_aniskip_res and skipintro_aniskip_res.get('results'):
                if self._apply_skip_interval('intro', skipintro_aniskip_res['results'][0]['interval'], 'aniskip'):
                    control.log(f'AniSkip: applied intro {self.skipintro_start:g}-{self.skipintro_end:g}s (fallback from chapters)', 'info')

        if self.skipoutro_aniskip_enable and not self.skipoutro_aniskip:
            skipoutro_aniskip_res = aniskip.get_skip_times(self.mal_id, self.episode, 'ed')
            if not skipoutro_aniskip_res or not skipoutro_aniskip_res.get('results'):
                skipoutro_aniskip_res = aniskip.get_skip_times(self.mal_id, self.episode, 'mixed-ed')
            if skipoutro_aniskip_res and skipoutro_aniskip_res.get('results'):
                if self._apply_skip_interval('outro', skipoutro_aniskip_res['results'][0]['interval'], 'aniskip'):
                    control.log(f'AniSkip: applied outro {self.skipoutro_start:g}-{self.skipoutro_end:g}s (fallback from chapters)', 'info')

    def process_animeskip(self):
        # Anime-Skip tertiary fallback when embedded chapters, AniSkip, and IntroDB have no data
        need_intro = (
            self.skipintro_aniskip_enable
            and self.animeskip_enable
            and self.skipintro_animeskip_enable
            and bool(self.animeskip_apikey)
            and not self.skipintro_aniskip
        )
        need_outro = (
            self.skipoutro_aniskip_enable
            and self.animeskip_enable
            and self.skipoutro_animeskip_enable
            and bool(self.animeskip_apikey)
            and not self.skipoutro_aniskip
        )

        if not need_intro and not need_outro:
            return

        if need_intro:
            intro_res = anime_skip.get_skip_times(self.mal_id, self.episode, 'op', client_id=self.animeskip_apikey)
            if intro_res and intro_res.get('results'):
                if self._apply_skip_interval('intro', intro_res['results'][0]['interval'], 'animeskip'):
                    control.log(f'Anime-Skip: applied intro {self.skipintro_start:g}-{self.skipintro_end:g}s (fallback from chapters/AniSkip/IntroDB)', 'info')

        if need_outro:
            outro_res = anime_skip.get_skip_times(self.mal_id, self.episode, 'ed', client_id=self.animeskip_apikey)
            if outro_res and outro_res.get('results'):
                if self._apply_skip_interval('outro', outro_res['results'][0]['interval'], 'animeskip'):
                    control.log(f'Anime-Skip: applied outro {self.skipoutro_start:g}-{self.skipoutro_end:g}s (fallback from chapters/AniSkip/IntroDB)', 'info')

    def process_introdb(self):
        # IntroDB secondary fallback for OP/ED (when chapters & AniSkip lack data) and standalone source for recap/post-credits
        if not self.introdb_enable:
            return
        need_intro = (
            self.skipintro_aniskip_enable
            and self.skipintro_introdb_enable
            and not self.skipintro_aniskip
        )
        need_outro = (
            self.skipoutro_aniskip_enable
            and self.skipoutro_introdb_enable
            and not self.skipoutro_aniskip
        )

        if need_intro:
            intro_res = introdb.get_skip_times(self.mal_id, self.episode, 'op')
            if intro_res and intro_res.get('results'):
                if self._apply_skip_interval('intro', intro_res['results'][0]['interval'], 'introdb'):
                    control.log(f'IntroDB: applied intro {self.skipintro_start:g}-{self.skipintro_end:g}s (fallback from chapters/AniSkip)', 'info')

        if need_outro:
            outro_res = introdb.get_skip_times(self.mal_id, self.episode, 'ed')
            if outro_res and outro_res.get('results'):
                if self._apply_skip_interval('outro', outro_res['results'][0]['interval'], 'introdb'):
                    control.log(f'IntroDB: applied outro {self.skipoutro_start:g}-{self.skipoutro_end:g}s (fallback from chapters/AniSkip)', 'info')

        extras = introdb.get_extra_segments(self.mal_id, self.episode)
        if extras.get('recap'):
            self.recap_start = int(extras['recap']['startTime'])
            self.recap_end = int(extras['recap']['endTime'])
        if extras.get('post_credits'):
            self.post_credits_start = int(extras['post_credits']['startTime'])
            self.post_credits_end = int(extras['post_credits']['endTime'])

    def process_embed(self, embed):
        embed_skipintro_start = control.getInt(f'{embed}.skipintro.start')
        embed_skipintro_end = control.getInt(f'{embed}.skipintro.end')
        embed_skipoutro_start = control.getInt(f'{embed}.skipoutro.start')
        embed_skipoutro_end = control.getInt(f'{embed}.skipoutro.end')
        control.setInt(f'{embed}.skipintro.start', -1)
        control.setInt(f'{embed}.skipintro.end', -1)
        control.setInt(f'{embed}.skipoutro.start', -1)
        control.setInt(f'{embed}.skipoutro.end', -1)
        if self.skipintro_aniskip_enable and not self.skipintro_aniskip:
            if embed_skipintro_start != -1:
                self.skipintro_start = embed_skipintro_start + self.skipintro_offset
                self.skipintro_end = embed_skipintro_end + self.skipintro_offset
                self.skipintro_aniskip = True
        if self.skipoutro_aniskip_enable and not self.skipoutro_aniskip:
            if embed_skipoutro_start != -1:
                self.skipoutro_start = embed_skipoutro_start + self.skipoutro_offset
                self.skipoutro_end = embed_skipoutro_end + self.skipoutro_offset
                self.skipoutro_aniskip = True

    def _contiguous_skip_end(self, default_end):
        """Extend intro skip target if contiguous Recap + Intro segments sit back-to-back."""
        markers = getattr(self, 'scene_markers', None) or self._publish_scene_markers()
        return playback_monitor.find_contiguous_skip_end(
            markers, getattr(self, 'current_time', 0), default_end
        )


# ═══════════════════════════════════════════════════════════════════════════
#  PlayerDialogs - Skip Intro / Outro / Playing Next
# ═══════════════════════════════════════════════════════════════════════════

class PlayerDialogs(xbmc.Player):
    def __init__(self):
        super().__init__()
        try:
            self.playing_file = self.getPlayingFile()
        except RuntimeError:
            self.playing_file = ''

    def display_dialog(self, skipoutro_aniskip, skipoutro_end):
        if playList.size() == 0 or playList.getposition() == (playList.size() - 1):
            return
        try:
            current_file = self.getPlayingFile()
        except RuntimeError:
            return
        if self.playing_file != current_file or not self.isPlayingVideo() or not self._is_video_window_open():
            return
        self._show_playing_next(skipoutro_aniskip, skipoutro_end)

    def _show_playing_next(self, skipoutro_aniskip, skipoutro_end):
        from resources.lib.windows.playing_next import PlayingNext
        args = self._get_next_item_args()
        args['skipoutro_end'] = skipoutro_end
        if skipoutro_aniskip:
            dialog_mapping = {
                0: 'skip_outro_default.xml',
                1: 'skip_outro_ah2.xml',
                2: 'skip_outro_auramod.xml',
                3: 'skip_outro_af.xml',
                4: 'skip_outro_af2.xml',
                5: 'skip_outro_az.xml',
                6: 'skip_outro_tb.xml'
            }

            setting_value = control.getInt('general.dialog')
            xml_file = dialog_mapping.get(setting_value)

            # Call PlayingNext with the retrieved XML file
            if xml_file:
                run_modal(PlayingNext, xml_file, control.ADDON_PATH, actionArgs=args)
        else:
            dialog_mapping = {
                0: 'playing_next_default.xml',
                1: 'playing_next_ah2.xml',
                2: 'playing_next_auramod.xml',
                3: 'playing_next_af.xml',
                4: 'playing_next_af2.xml',
                5: 'playing_next_az.xml',
                6: 'playing_next_tb.xml'
            }

            setting_value = control.getInt('general.dialog')
            xml_file = dialog_mapping.get(setting_value)

            # Call PlayingNext with the retrieved XML file
            if xml_file:
                run_modal(PlayingNext, xml_file, control.ADDON_PATH, actionArgs=args)

    @staticmethod
    def show_skip_intro(skipintro_aniskip, skipintro_end, next_marker_end=None):
        from resources.lib.windows.skip_intro import SkipIntro
        args = {
            'item_type': 'skip_intro',
            'skipintro_aniskip': skipintro_aniskip,
            'skipintro_end': skipintro_end,
            'next_marker_end': next_marker_end,
        }

        dialog_mapping = {
            0: 'skip_intro_default.xml',
            1: 'skip_intro_ah2.xml',
            2: 'skip_intro_auramod.xml',
            3: 'skip_intro_af.xml',
            4: 'skip_intro_af2.xml',
            5: 'skip_intro_az.xml',
            6: 'skip_intro_tb.xml'
        }

        setting_value = control.getInt('general.dialog')
        xml_file = dialog_mapping.get(setting_value)

        # Call SkipIntro with the retrieved XML file
        if xml_file:
            run_modal(SkipIntro, xml_file, control.ADDON_PATH, actionArgs=args)

    @staticmethod
    def _get_next_item_args():
        current_position = playList.getposition()
        _next_info = playList[current_position + 1]
        next_info = {
            'item_type': "playing_next",
            'thumb': [_next_info.getArt('thumb')],
            'name': _next_info.getLabel()
        }
        try:
            vtag = _next_info.getVideoInfoTag()
            if vtag:
                next_info['tvshowtitle'] = getattr(vtag, 'getTVShowTitle', lambda: '')()
                next_info['season'] = getattr(vtag, 'getSeason', lambda: 0)()
                next_info['episode'] = getattr(vtag, 'getEpisode', lambda: 0)()
                next_info['aired'] = (
                    (vtag.getFirstAiredAsW3C() if hasattr(vtag, 'getFirstAiredAsW3C') else '')
                    or (vtag.getPremieredAsW3C() if hasattr(vtag, 'getPremieredAsW3C') else '')
                    or ('' if hasattr(vtag, 'getFirstAiredAsW3C') else getattr(vtag, 'getFirstAired', lambda: '')())
                    or ('' if hasattr(vtag, 'getPremieredAsW3C') else getattr(vtag, 'getPremiered', lambda: '')())
                )
                next_info['rating'] = getattr(vtag, 'getRating', lambda: 0.0)()
                next_info['plot'] = getattr(vtag, 'getPlot', lambda: '')()
        except Exception:
            pass
        return next_info

    @staticmethod
    def _is_video_window_open():
        return False if xbmcgui.getCurrentWindowId() != 12005 else True


# ═══════════════════════════════════════════════════════════════════════════
#  Monitor - Playback Error Detection
# ═══════════════════════════════════════════════════════════════════════════

class Monitor(xbmc.Monitor):
    def __init__(self):
        super().__init__()
        self.playbackerror = False
        self._playback_started = False
        self._created = time.time()

    def onNotification(self, sender, method, data):
        if method == 'Player.OnAVStart':
            self._playback_started = True
            self.playbackerror = False
        elif method == 'Player.OnStop':
            # Ignore OnStop events within 2 seconds of creation — these are
            # leftover from the previous episode's stop (playlist transitions).
            if time.time() - self._created < 2:
                return
            if not self._playback_started:
                self.playbackerror = True

