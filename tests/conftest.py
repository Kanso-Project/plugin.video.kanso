"""
conftest.py - Centralized Kodi Mock Test Harness
=================================================
Mocks all Kodi C++ Python API modules (xbmc, xbmcaddon, xbmcgui, xbmcvfs, xbmcplugin)
before any add-on modules are imported. Compatible with both pytest and unittest.
Provides full in-memory fidelity for Player, Monitor, ListItem, VideoInfoTag,
WindowXMLDialog, and plugin directory listings.
"""

import os
import sys
import io
import time
import atexit
import shutil
import tempfile
import sqlite3
import random
from unittest.mock import MagicMock

# 1. Ensure plugin.video.kanso, context.kanso, and repo root are on sys.path
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_ROOT = REPO_ROOT
CONTEXT_ROOT = os.path.join(os.path.dirname(REPO_ROOT), 'context.kanso')
SUBTITLE_ROOT = os.path.join(os.path.dirname(REPO_ROOT), 'service.subtitles.kanso')
SERVICE_ROOT = os.path.join(os.path.dirname(REPO_ROOT), 'service.kanso')
SERVICE_LIB_ROOT = os.path.join(SERVICE_ROOT, 'resources', 'lib')
MEGACLOUD_ROOT = os.path.join(os.path.dirname(REPO_ROOT), 'service.kanso.megacloud')
MEGACLOUD_LIB_ROOT = os.path.join(MEGACLOUD_ROOT, 'resources', 'lib')
SCRAPER_ROOT = os.path.join(os.path.dirname(REPO_ROOT), 'service.scraper.kanso')
SCRAPER_LIB_ROOT = os.path.join(SCRAPER_ROOT, 'lib')
TESTS_ROOT = os.path.join(REPO_ROOT, 'tests')

for p in (REPO_ROOT, ADDON_ROOT, CONTEXT_ROOT, SERVICE_LIB_ROOT, MEGACLOUD_LIB_ROOT, SCRAPER_LIB_ROOT, TESTS_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

# Hermetic Network Guard for Unit & Subsystem Tests
# Prevents unmocked live outbound sockets during test execution to ensure fast, deterministic, offline tests
# and prevent ResourceWarning: unclosed socket leaks. Can be bypassed by setting KANSO_LIVE_AUDIT=1.
import socket

_real_socket_connect = socket.socket.connect
_real_socket_connect_ex = socket.socket.connect_ex

def _hermetic_socket_connect(self, address):
    if os.environ.get('KANSO_LIVE_AUDIT') == '1':
        return _real_socket_connect(self, address)
    host = address[0] if isinstance(address, (list, tuple)) and len(address) > 0 else str(address)
    port = address[1] if isinstance(address, (list, tuple)) and len(address) > 1 else '?'
    try:
        self.close()
    except Exception:
        pass
    raise ConnectionRefusedError(
        f"Hermetic test violation: Unmocked network connection attempted to {host}:{port}. "
        f"All network requests in tests must be mocked with unittest.mock.patch."
    )

def _hermetic_socket_connect_ex(self, address):
    if os.environ.get('KANSO_LIVE_AUDIT') == '1':
        return _real_socket_connect_ex(self, address)
    try:
        self.close()
    except Exception:
        pass
    return _hermetic_socket_connect(self, address)

socket.socket.connect = _hermetic_socket_connect
socket.socket.connect_ex = _hermetic_socket_connect_ex

# 2. Setup temporary sandbox directories with test info.db
TEST_SANDBOX_ROOT = tempfile.mkdtemp(prefix='otaku_test_')
atexit.register(shutil.rmtree, TEST_SANDBOX_ROOT, ignore_errors=True)
TEST_PROFILE_DIR = os.path.join(TEST_SANDBOX_ROOT, 'profile_otaku')
TEST_TEMP_DIR = os.path.join(TEST_SANDBOX_ROOT, 'temp')
TEST_USERDATA_DIR = os.path.join(TEST_SANDBOX_ROOT, 'userdata')
TEST_ADDON_DATA_DIR = os.path.join(TEST_SANDBOX_ROOT, 'addon_data')
TEST_PROFILE_ROOT = os.path.join(TEST_SANDBOX_ROOT, 'profile')
TEST_HOME_DIR = os.path.join(TEST_SANDBOX_ROOT, 'home')
TEST_XBMC_DIR = os.path.join(TEST_SANDBOX_ROOT, 'xbmc')
for _sandbox_dir in (
    TEST_PROFILE_DIR,
    TEST_TEMP_DIR,
    TEST_USERDATA_DIR,
    TEST_ADDON_DATA_DIR,
    TEST_PROFILE_ROOT,
    TEST_HOME_DIR,
    TEST_XBMC_DIR,
):
    os.makedirs(_sandbox_dir, exist_ok=True)
info_db_path = os.path.join(TEST_PROFILE_DIR, 'info.db')
with sqlite3.connect(info_db_path) as conn:
    conn.execute('CREATE TABLE IF NOT EXISTS info (api_name TEXT PRIMARY KEY, client_id TEXT, client_secret TEXT, redirect_uri TEXT)')
    for svc in ('Simkl', 'AniDB', 'MyAnimeList', 'Kitsu', 'AniList', 'TMDB', 'TVDB', 'Fanart-TV', 'MDBList', 'AnimeSchedule', 'Real-Debrid', 'AllDebrid', 'TorBox'):
        conn.execute('INSERT OR REPLACE INTO info VALUES (?, ?, ?, ?)', (svc, 'test_id', 'test_secret', 'http://localhost'))
    conn.commit()
# Global active KodiProfile tracker for version simulation
_current_kodi_profile = None


# ── xbmc Models & Classes ──────────────────────────────────────────────────

class MockActor:
    def __init__(self, name='', role='', index=0, thumbnail=''):
        self.name = name
        self.role = role
        self.index = index
        self.thumbnail = thumbnail


class MockInfoTagVideo:
    def __init__(self):
        self._title = ''
        self._media_type = ''
        self._tvshow_title = ''
        self._plot = ''
        self._year = 0
        self._premiered = ''
        self._status = ''
        self._genres = []
        self._mpaa = ''
        self._rating = (0.0, 0)
        self._season = 0
        self._episode = 0
        self._first_aired = ''
        self._playcount = 0
        self._duration = 0
        self._production_code = ''
        self._studios = []
        self._cast = []
        self._countries = []
        self._original_title = ''
        self._trailer = ''
        self._unique_ids = {}
        self._imdb_number = ''
        self._resume_point = 0.0
        self._tagline = ''
        self._original_language = ''

    def setTitle(self, title): self._title = title
    def getTitle(self): return self._title
    def setMediaType(self, mtype): self._media_type = mtype
    def getMediaType(self): return self._media_type
    def setTvShowTitle(self, title): self._tvshow_title = title
    def getTvShowTitle(self): return self._tvshow_title
    def setPlot(self, plot): self._plot = plot
    def getPlot(self): return self._plot
    def setYear(self, year): self._year = int(year) if year else 0
    def getYear(self): return self._year
    def setPremiered(self, premiered): self._premiered = premiered
    def getPremiered(self): return self._premiered
    def setTvShowStatus(self, status): self._status = status
    def getTvShowStatus(self): return self._status
    def setGenres(self, genres): self._genres = genres if isinstance(genres, list) else [genres]
    def getGenres(self): return self._genres
    def setMpaa(self, mpaa): self._mpaa = mpaa
    def getMpaa(self): return self._mpaa
    def setRating(self, score, votes=0): self._rating = (float(score or 0), int(votes or 0))
    def getRating(self): return self._rating
    def setSeason(self, s): self._season = int(s) if s else 0
    def getSeason(self): return self._season
    def setEpisode(self, e): self._episode = int(e) if e else 0
    def getEpisode(self): return self._episode
    def setFirstAired(self, aired): self._first_aired = aired
    def getFirstAired(self): return self._first_aired
    def setPlaycount(self, count): self._playcount = int(count) if count else 0
    def getPlaycount(self): return self._playcount
    def setDuration(self, duration): self._duration = int(duration) if duration else 0
    def getDuration(self): return self._duration
    def setProductionCode(self, code): self._production_code = str(code) if code else ''
    def getProductionCode(self): return self._production_code
    def setStudios(self, studios): self._studios = studios if isinstance(studios, list) else [studios]
    def getStudios(self): return self._studios
    def setCast(self, cast): self._cast = cast if isinstance(cast, list) else [cast]
    def getCast(self): return self._cast
    def setCountries(self, countries): self._countries = countries if isinstance(countries, list) else [countries]
    def getCountries(self): return self._countries
    def setOriginalTitle(self, ot): self._original_title = ot
    def getOriginalTitle(self): return self._original_title
    def setTrailer(self, trailer): self._trailer = trailer
    def getTrailer(self): return self._trailer
    def setUniqueIDs(self, uids): self._unique_ids = dict(uids) if uids else {}
    def getUniqueIDs(self): return self._unique_ids
    def setIMDBNumber(self, imdb): self._imdb_number = str(imdb)
    def getIMDBNumber(self): return self._imdb_number
    def setResumePoint(self, point, total=1): self._resume_point = float(point)
    def getResumePoint(self): return self._resume_point
    def setTagLine(self, tagline): self._tagline = str(tagline or '')
    def getTagLine(self): return self._tagline
    def setOriginalLanguage(self, lang): self._original_language = str(lang or '')
    def getOriginalLanguage(self): return self._original_language
    def setHdrType(self, hdr_type): self._hdr_type = int(hdr_type) if str(hdr_type).isdigit() else 1
    def getHdrType(self): return getattr(self, '_hdr_type', 0)
    def setSeasonPlot(self, plot): self._season_plot = str(plot or '')
    def getSeasonPlot(self): return getattr(self, '_season_plot', '')
    def setAvailableFanart(self, fanarts): self._available_fanart = list(fanarts or [])
    def getAvailableFanart(self): return getattr(self, '_available_fanart', [])


class MockPlayer:
    def __init__(self, *args, **kwargs):
        self._playing = False
        self._playing_video = False
        self._playing_audio = False
        self._time = 0.0
        self._total_time = 0.0
        self._playing_file = ''
        self._vinfo = mock_xbmc.InfoTagVideo()
        self._subtitles = []
        self._subtitle_stream = 0
        self._audio_stream = 0
        self._available_audio = []
        self._available_subtitles = []

    def isPlaying(self): return self._playing
    def isPlayingVideo(self): return self._playing and self._playing_video
    def isPlayingAudio(self): return self._playing and self._playing_audio
    def getTime(self): return self._time
    def getTotalTime(self): return self._total_time
    def seekTime(self, t): self._time = max(0.0, float(t))
    def pause(self): pass
    def play(self, item='', listitem=None, windowed=False, startpos=-1):
        self._playing = True
        self._playing_video = True
        self._playing_file = item
    def stop(self):
        self._playing = False
        self._playing_video = False
        self._playing_audio = False
    def getPlayingFile(self): return self._playing_file
    def getVideoInfoTag(self): return self._vinfo
    def setSubtitleStream(self, idx): self._subtitle_stream = int(idx)
    def setAudioStream(self, idx): self._audio_stream = int(idx)
    def getAvailableSubtitleStreams(self): return list(self._available_subtitles)
    def getAvailableAudioStreams(self): return list(self._available_audio)
    def getSubtitles(self): return list(self._subtitles)
    def showSubtitles(self, visible): pass
    def onPlayBackStarted(self): pass
    def onPlayBackEnded(self): pass
    def onPlayBackStopped(self): pass
    def onPlayBackError(self): pass
    def onAVStarted(self): pass
    def onAVChange(self): pass


class MockMonitor:
    def __init__(self):
        self._abort = False

    def waitForAbort(self, timeout=0):
        if timeout > 0:
            time.sleep(min(float(timeout), 0.02))
        return self._abort

    def abortRequested(self):
        return self._abort

    def requestAbort(self):
        self._abort = True

    def onSettingsChanged(self): pass
    def onCleanStarted(self): pass
    def onCleanFinished(self): pass
    def onScanStarted(self): pass
    def onScanFinished(self): pass


class MockPlayList:
    _shared_playlists = {}

    def __init__(self, playListType=1):
        self.playListType = playListType
        if playListType not in self._shared_playlists:
            self._shared_playlists[playListType] = {'items': [], 'pos': 0}
        self._data = self._shared_playlists[playListType]

    @property
    def _items(self):
        return self._data['items']

    @property
    def _pos(self):
        return self._data['pos']

    @_pos.setter
    def _pos(self, val):
        self._data['pos'] = val

    def add(self, url, listitem=None, index=-1):
        if index < 0 or index >= len(self._items):
            self._items.append((url, listitem))
        else:
            self._items.insert(index, (url, listitem))

    def clear(self):
        self._items.clear()
        self._pos = 0

    def size(self):
        return len(self._items)

    def getposition(self):
        return self._pos

    def __getitem__(self, index):
        return self._items[index]

    def __len__(self):
        return len(self._items)


class MockKeyboard:
    def __init__(self, default='', heading='', hidden=False):
        self._text = default
        self._heading = heading
        self._confirmed = True

    def doModal(self, timeout=0): pass
    def isConfirmed(self): return self._confirmed
    def getText(self): return self._text
    def setText(self, text): self._text = text


mock_xbmc = MagicMock()
mock_xbmc.LOGINFO = 1
mock_xbmc.LOGWARNING = 2
mock_xbmc.LOGERROR = 3
mock_xbmc.LOGDEBUG = 0
mock_xbmc.LOGNONE = -1
mock_xbmc.PLAYLIST_VIDEO = 1
mock_xbmc.ISO_639_1 = 0
mock_xbmc.ISO_639_2 = 1
mock_xbmc.ENGLISH_NAME = 2

_MOCK_ISO_MAP_2 = {
    'ja': 'jpn', 'jpn': 'jpn', 'japanese': 'jpn',
    'en': 'eng', 'eng': 'eng', 'english': 'eng',
    'fr': 'fre', 'fra': 'fre', 'french': 'fre',
    'de': 'ger', 'deu': 'ger', 'german': 'ger',
    'es': 'spa', 'spanish': 'spa',
    'it': 'ita', 'italian': 'ita',
    'pt': 'por', 'portuguese': 'por',
    'ru': 'rus', 'russian': 'rus',
    'zh': 'chi', 'zho': 'chi', 'chinese': 'chi',
    'ko': 'kor', 'korean': 'kor',
    'ar': 'ara', 'arabic': 'ara',
}

_MOCK_ISO_MAP_1 = {
    'ja': 'ja', 'jpn': 'ja', 'japanese': 'ja',
    'en': 'en', 'eng': 'en', 'english': 'en',
    'fr': 'fr', 'fra': 'fr', 'french': 'fr',
    'de': 'de', 'deu': 'de', 'german': 'de',
    'es': 'es', 'spa': 'es', 'spanish': 'es',
    'it': 'it', 'ita': 'it', 'italian': 'it',
    'pt': 'pt', 'por': 'pt', 'portuguese': 'pt',
    'ru': 'ru', 'rus': 'ru', 'russian': 'ru',
    'zh': 'zh', 'chi': 'zh', 'zho': 'zh', 'chinese': 'zh',
    'ko': 'ko', 'kor': 'ko', 'korean': 'ko',
    'ar': 'ar', 'ara': 'ar', 'arabic': 'ar',
}

_MOCK_ENGLISH_MAP = {
    'ja': 'Japanese', 'jpn': 'Japanese', 'japanese': 'Japanese',
    'en': 'English', 'eng': 'English', 'english': 'English',
    'fr': 'French', 'fra': 'French', 'fre': 'French', 'french': 'French',
    'de': 'German', 'deu': 'German', 'ger': 'German', 'german': 'German',
    'es': 'Spanish', 'spa': 'Spanish', 'spanish': 'Spanish',
    'it': 'Italian', 'ita': 'Italian', 'italian': 'Italian',
    'pt': 'Portuguese', 'por': 'Portuguese', 'portuguese': 'Portuguese',
    'ru': 'Russian', 'rus': 'Russian', 'russian': 'Russian',
    'zh': 'Chinese', 'chi': 'Chinese', 'zho': 'Chinese', 'chinese': 'Chinese',
    'ko': 'Korean', 'kor': 'Korean', 'korean': 'Korean',
    'ar': 'Arabic', 'ara': 'Arabic', 'arabic': 'Arabic',
}

def _mock_convert_language(lang, fmt=1):
    if not lang:
        return ''
    lang_clean = str(lang).lower().strip()
    if fmt == 0 or str(fmt) == '0':  # ISO_639_1
        return _MOCK_ISO_MAP_1.get(lang_clean, lang_clean[:2])
    elif fmt == 2 or str(fmt) == '2' or 'ENGLISH' in str(fmt):  # ENGLISH_NAME
        return _MOCK_ENGLISH_MAP.get(lang_clean, lang_clean.capitalize())
    return _MOCK_ISO_MAP_2.get(lang_clean, lang_clean)

mock_xbmc.convertLanguage.side_effect = _mock_convert_language
mock_xbmc.Actor = MockActor
mock_xbmc.InfoTagVideo = MockInfoTagVideo
mock_xbmc.Player = MockPlayer
mock_xbmc.Monitor = MockMonitor
mock_xbmc.PlayList = MockPlayList
mock_xbmc.Keyboard = MockKeyboard
def _mock_execute_jsonrpc(query_str):
    try:
        import json
        q = json.loads(query_str) if isinstance(query_str, str) else query_str
    except Exception:
        return '{"result": "ok"}'

    if not isinstance(q, dict):
        return '{"result": "ok"}'

    method = q.get('method', '')
    req_id = q.get('id', 1)
    params = q.get('params', {})

    active_profile = _current_kodi_profile
    profile_ver = active_profile.version if active_profile else None

    if method == 'Player.GetChapters':
        if profile_ver == '21':
            return json.dumps({
                'jsonrpc': '2.0',
                'id': req_id,
                'error': {'code': -32601, 'message': 'Method not found'}
            })
        elif profile_ver == '22':
            return json.dumps({
                'jsonrpc': '2.0',
                'id': req_id,
                'result': {
                    'chapters': [
                        {'name': 'Prologue', 'title': 'Prologue', 'time': 0.0},
                        {'name': 'OP / Opening', 'title': 'OP / Opening', 'time': {'hours': 0, 'minutes': 1, 'seconds': 30, 'milliseconds': 0}},
                        {'name': 'Part A', 'title': 'Part A', 'time': 180.0},
                        {'name': 'ED / Ending', 'title': 'ED / Ending', 'time': 1320.0},
                        {'name': 'Preview', 'title': 'Preview', 'time': 1410.0}
                    ]
                }
            })


        return '{"result": "ok"}'

    elif method == 'Player.GetProperties':
        props = params.get('properties', [])
        result = {}
        if 'audiostreams' in props:
            if profile_ver == '22':
                result['audiostreams'] = [
                    {'index': 0, 'language': 'ja', 'name': 'Japanese (Stereo)'},
                    {'index': 1, 'language': 'en', 'name': 'English (5.1)'}
                ]
            else:
                result['audiostreams'] = [
                    {'index': 0, 'language': 'jpn', 'name': 'Japanese (Stereo)'},
                    {'index': 1, 'language': 'eng', 'name': 'English (5.1)'}
                ]
        if 'subtitles' in props:
            if profile_ver == '22':
                result['subtitles'] = [
                    {'index': 0, 'language': 'en', 'name': 'English [Full]', 'isdefault': True, 'isforced': False, 'isimpaired': False},
                    {'index': 1, 'language': 'en-US', 'name': 'English [Signs & Songs]', 'isdefault': False, 'isforced': True, 'isimpaired': False}
                ]
            else:
                result['subtitles'] = [
                    {'index': 0, 'language': 'eng', 'name': 'English [Full]', 'isdefault': True, 'isforced': False, 'isimpaired': False},
                    {'index': 1, 'language': 'eng', 'name': 'English [Signs & Songs]', 'isdefault': False, 'isforced': True, 'isimpaired': False}
                ]
        return json.dumps({'jsonrpc': '2.0', 'id': req_id, 'result': result})

    elif method == 'Settings.GetSettingValue':
        setting_id = params.get('setting', '')
        val = _settings_store.get(setting_id, '')
        return json.dumps({'jsonrpc': '2.0', 'id': req_id, 'result': {'value': val}})

    return json.dumps({'jsonrpc': '2.0', 'id': req_id, 'result': 'ok'})

mock_xbmc.executeJSONRPC.side_effect = _mock_execute_jsonrpc
mock_xbmc.executebuiltin = MagicMock()
mock_xbmc.getCondVisibility.side_effect = lambda c: False
mock_xbmc.getInfoLabel.side_effect = lambda lbl: ''
mock_xbmc.getRegion.side_effect = lambda r: 'en'
mock_xbmc.getSupportedMedia.side_effect = lambda m: (
    '.mkv|.mp4|.avi|.mov|.wmv|.m4v|.webm|.flv|.vob|.ogv|.ts|.m2ts|.mts'
    if m == 'video' else ''
)
mock_xbmc.log = MagicMock()
mock_xbmc.sleep = MagicMock()


# ── xbmcgui Models & Classes ───────────────────────────────────────────────

class MockListItem:
    def __init__(self, label='', label2='', path='', offscreen=False):
        self._label = label
        self._label2 = label2
        self._path = path
        self._offscreen = offscreen
        self._art = {}
        self._props = {}
        self._info = {}
        self._cm = []
        self._vinfo = mock_xbmc.InfoTagVideo()
        self._selected = False
        self._datetime = ''

    def getLabel(self): return self._label
    def setLabel(self, label): self._label = str(label)
    def getLabel2(self): return self._label2
    def setLabel2(self, label2): self._label2 = str(label2)
    def setDateTime(self, dt): self._datetime = str(dt)
    def getDateTime(self): return self._datetime
    def getPath(self): return self._path
    def setPath(self, path): self._path = str(path)
    def setArt(self, art): self._art.update(art or {})
    def getArt(self, key=None):
        return self._art.get(key, '') if key else dict(self._art)
    def setProperty(self, k, v): self._props[str(k)] = str(v)
    def setProperties(self, props):
        if props:
            self._props.update({str(k): str(v) for k, v in props.items()})
    def getProperty(self, k): return self._props.get(str(k), '')
    def getVideoInfoTag(self): return self._vinfo
    def setInfo(self, type_, infoLabels):
        self._info.setdefault(type_, {}).update(infoLabels or {})
    def addContextMenuItems(self, items, replaceItems=False):
        if replaceItems:
            self._cm = list(items or [])
        else:
            self._cm.extend(items or [])
    def select(self, selected=True): self._selected = bool(selected)
    def isSelected(self): return self._selected


class MockDialog:
    def __init__(self):
        self.notifications = []
        self.ok_dialogs = []
        self.yesno_response = True
        self.select_response = 0
        self.contextmenu_response = 0
        self.browse_response = ''
        self.input_response = ''
        self.textviewer_contents = []

    def notification(self, heading, message, icon='', time=3000, sound=True):
        self.notifications.append({'heading': heading, 'message': message, 'icon': icon, 'time': time})

    def ok(self, heading, message):
        self.ok_dialogs.append({'heading': heading, 'message': message})
        return True

    def yesno(self, heading, message, nolabel='', yeslabel='', autoclose=0):
        return self.yesno_response

    def yesnocustom(self, heading, message, customlabel='', nolabel='', yeslabel='', autoclose=0, defaultbutton=0):
        return 0

    def select(self, heading, list_, autoclose=0, preselect=-1, useDetails=False):
        return self.select_response

    def input(self, heading='', defaultt='', type=0, autoclose=0):
        return self.input_response

    def multiselect(self, heading, list_, autoclose=0, preselect=None, useDetails=False):
        return preselect or []

    def contextmenu(self, list_):
        return self.contextmenu_response

    def browse(self, type_, heading, shares, mask='', useThumbs=False, treatAsFolder=False, defaultt='', enableMultiple=False):
        return self.browse_response

    def textviewer(self, heading, text):
        self.textviewer_contents.append({'heading': heading, 'text': text})

    def numeric(self, type_, heading, default_value=''):
        return str(default_value)


class MockDialogProgress:
    def __init__(self):
        self._heading = ''
        self._msg = ''
        self._pct = 0
        self._canceled = False
        self._closed = False

    def create(self, heading, message='', line2='', line3=''):
        self._heading = heading
        msg_parts = [p for p in (message, line2, line3) if p]
        self._msg = "\n".join(msg_parts)
        self._pct = 0
        self._canceled = False
        self._closed = False

    def update(self, percent, message='', line2='', line3=''):
        self._pct = percent
        msg_parts = [p for p in (message, line2, line3) if p]
        if msg_parts:
            self._msg = "\n".join(msg_parts)

    def iscanceled(self):
        return self._canceled

    def close(self):
        self._closed = True


class MockControlList:
    def __init__(self):
        self._items = []
        self._selected = 0
        self._visible = True
        self._percent = 0.0
        self._label = ''
        self._control_id = 0
    def addItem(self, item): self._items.append(item)
    def addItems(self, items): self._items.extend(items)
    def reset(self): self._items.clear(); self._selected = 0
    def size(self): return len(self._items)
    def getListItem(self, idx): return self._items[idx] if 0 <= idx < len(self._items) else None
    def getSelectedPosition(self): return self._selected if self._items else -1
    def getSelectedItem(self): return self._items[self._selected] if 0 <= self._selected < len(self._items) else None
    def selectItem(self, idx): self._selected = idx
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def setPercent(self, pct): self._percent = float(pct)
    def getPercent(self): return self._percent
    def setLabel(self, lbl): self._label = str(lbl if lbl is not None else '')
    def getLabel(self): return self._label
    def setText(self, text): self._label = str(text if text is not None else '')
    def getText(self): return self._label
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlProgress:
    def __init__(self):
        self._percent = 0.0
        self._visible = True
        self._control_id = 0
    def setPercent(self, pct): self._percent = float(pct)
    def getPercent(self): return self._percent
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlButton:
    def __init__(self):
        self._label = ''
        self._enabled = True
        self._visible = True
        self._control_id = 0
    def setLabel(self, lbl): self._label = str(lbl if lbl is not None else '')
    def getLabel(self): return self._label
    def setEnabled(self, e): self._enabled = bool(e)
    def getEnabled(self): return self._enabled
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id


class MockControlEdit:
    def __init__(self, text=''):
        self._text = str(text or '')
        self._label = ''
        self._enabled = True
        self._visible = True
        self._control_id = 0
    def getText(self): return self._text
    def setText(self, text): self._text = str(text if text is not None else '')
    def setLabel(self, lbl): self._label = str(lbl if lbl is not None else '')
    def getLabel(self): return self._label
    def setEnabled(self, e): self._enabled = bool(e)
    def getEnabled(self): return self._enabled
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id


class MockControlLabel:
    def __init__(self, label=''):
        self._label = str(label or '')
        self._visible = True
        self._control_id = 0
    def setLabel(self, label): self._label = str(label if label is not None else '')
    def getLabel(self): return self._label
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlTextBox:
    def __init__(self):
        self._text = ''
        self._visible = True
        self._control_id = 0
    def setText(self, text): self._text = str(text if text is not None else '')
    def getText(self): return self._text
    def scroll(self, offset): pass
    def reset(self): self._text = ''
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlImage:
    def __init__(self):
        self._image = ''
        self._visible = True
        self._control_id = 0
    def setImage(self, path): self._image = str(path if path is not None else '')
    def getImage(self): return self._image
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlScrollBar:
    def __init__(self):
        self._visible = True
        self._control_id = 0
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


class MockControlGroup:
    def __init__(self):
        self._visible = True
        self._control_id = 0
    def setVisible(self, v): self._visible = bool(v)
    def isVisible(self): return self._visible
    def getId(self): return self._control_id
    def setEnabled(self, e): pass
    def getEnabled(self): return True


def create_mock_control(ctype, control_id=0):
    ctype_lower = str(ctype or '').lower()
    if ctype_lower in ('list', 'panel'):
        ctrl = MockControlList()
    elif ctype_lower == 'progress':
        ctrl = MockControlProgress()
    elif ctype_lower in ('button', 'togglebutton'):
        ctrl = MockControlButton()
    elif ctype_lower == 'edit':
        ctrl = MockControlEdit()
    elif ctype_lower == 'label':
        ctrl = MockControlLabel()
    elif ctype_lower == 'textbox':
        ctrl = MockControlTextBox()
    elif ctype_lower == 'image':
        ctrl = MockControlImage()
    elif ctype_lower == 'scrollbar':
        ctrl = MockControlScrollBar()
    elif ctype_lower in ('group', 'grouplist'):
        ctrl = MockControlGroup()
    else:
        ctrl = MockControlList()
    ctrl._control_id = control_id
    return ctrl


_window_props = {}
mock_home_win = MagicMock()
mock_home_win.getProperty.side_effect = lambda k: _window_props.get(k, '')
mock_home_win.setProperty.side_effect = lambda k, v: _window_props.__setitem__(k, str(v))
mock_home_win.clearProperty.side_effect = lambda k: _window_props.pop(k, None)
mock_home_win.clearProperties.side_effect = lambda: _window_props.clear()


class SwigClassProtectionMeta(type):
    """
    Emulates SWIG C++ wrapper metaclass behavior in Python 3.14.
    Disallows dynamic class-level attribute injection on WindowXMLDialog / WindowDialog subclasses
    unless the attribute is already declared in the class hierarchy, faithfully mirroring Kodi's
    C++ extension type reflection restrictions.
    """
    def __setattr__(cls, name, value):
        if name.startswith('__') and name.endswith('__'):
            return super().__setattr__(name, value)
        if name not in cls.__dict__ and not any(name in b.__dict__ for b in cls.__mro__):
            raise AttributeError(f"type '{cls.__name__}' has no attribute '{name}'")
        super().__setattr__(name, value)


class MockWindowXMLDialog(metaclass=SwigClassProtectionMeta):
    def __init__(self, xml_file='', xml_path='', default_skin='', default_res=''):
        self._xml_file = xml_file
        self._xml_path = xml_path
        self._props = {}
        self._controls = {}
        self._focus_id = 1000

    def setProperty(self, k, v): self._props[str(k)] = str(v)
    def setProperties(self, props):
        if props:
            self._props.update({str(k): str(v) for k, v in props.items()})
    def getProperty(self, k): return self._props.get(str(k), '')
    def clearProperty(self, k): self._props.pop(str(k), None)
    def clearProperties(self): self._props.clear()
    def onInit(self): pass
    def onAction(self, action): pass
    def onClick(self, control_id): pass
    def onFocus(self, control_id): pass
    def getControl(self, control_id):
        active_profile = _current_kodi_profile
        strict_skin = active_profile and getattr(active_profile, 'strict_skin_controls', False)
        if strict_skin and self._xml_file:
            from tests.kodi_profile import parse_skin_xml
            controls = parse_skin_xml(self._xml_file)
            cid_match = None
            if control_id in controls:
                cid_match = control_id
            elif str(control_id) in controls:
                cid_match = str(control_id)
            elif str(control_id).isdigit() and int(control_id) in controls:
                cid_match = int(control_id)
            if cid_match is None:
                raise RuntimeError(f"Control does not exist {control_id} in skin XML '{self._xml_file}'")


            if control_id not in self._controls:
                ctype = controls[cid_match]
                self._controls[control_id] = create_mock_control(ctype, control_id)
            return self._controls[control_id]
        if control_id not in self._controls:
            self._controls[control_id] = MockControlList()
        return self._controls[control_id]
    def setFocusId(self, control_id): self._focus_id = int(control_id)
    def getFocusId(self): return self._focus_id
    def setFocus(self, control): pass
    def doModal(self): pass
    def close(self): pass
    def show(self): pass


class MockWindowDialog(metaclass=SwigClassProtectionMeta):
    def __init__(self, *args, **kwargs):
        self._props = {}
        self._controls = {}
        self._focus_id = 1000

    def setProperty(self, k, v): self._props[str(k)] = str(v)
    def setProperties(self, props):
        if props:
            self._props.update({str(k): str(v) for k, v in props.items()})
    def getProperty(self, k): return self._props.get(str(k), '')
    def clearProperty(self, k): self._props.pop(str(k), None)
    def clearProperties(self): self._props.clear()
    def onInit(self): pass
    def onAction(self, action): pass
    def onClick(self, control_id): pass
    def onFocus(self, control_id): pass
    def getControl(self, control_id):
        if control_id not in self._controls:
            self._controls[control_id] = MockControlList()
        return self._controls[control_id]
    def setFocusId(self, control_id): self._focus_id = int(control_id)
    def getFocusId(self): return self._focus_id
    def setFocus(self, control): pass
    def doModal(self): pass
    def close(self): pass
    def show(self): pass


mock_xbmcgui = MagicMock()
mock_xbmcgui.ACTION_BACKSPACE = 110
mock_xbmcgui.ACTION_NAV_BACK = 9
mock_xbmcgui.ACTION_PREVIOUS_MENU = 10
mock_xbmcgui.ACTION_SELECT_ITEM = 7
mock_xbmcgui.ACTION_MOUSE_LEFT_CLICK = 100
mock_xbmcgui.ACTION_MOUSE_DOUBLE_CLICK = 101
mock_xbmcgui.ACTION_TOUCH_TAP = 401
mock_xbmcgui.DLG_YESNO_YES_BTN = 11
mock_xbmcgui.INPUT_ALPHANUM = 0
mock_xbmcgui.getCurrentWindowId.return_value = 10000
mock_xbmcgui.getCurrentWindowDialogId.return_value = 9999

mock_xbmcgui.ListItem = MockListItem
mock_xbmcgui.Dialog = MockDialog
mock_xbmcgui.DialogProgress = MockDialogProgress
mock_xbmcgui.ControlList = MockControlList
mock_xbmcgui.ControlProgress = MockControlProgress
mock_xbmcgui.ControlButton = MockControlButton
mock_xbmcgui.ControlEdit = MockControlEdit
mock_xbmcgui.ControlLabel = MockControlLabel
mock_xbmcgui.ControlTextBox = MockControlTextBox
mock_xbmcgui.ControlImage = MockControlImage
mock_xbmcgui.ControlScrollBar = MockControlScrollBar
mock_xbmcgui.ControlGroup = MockControlGroup
mock_xbmcgui.Window.return_value = mock_home_win
mock_xbmcgui.WindowXMLDialog = MockWindowXMLDialog
mock_xbmcgui.WindowDialog = MockWindowDialog


# ── xbmcplugin Models & Registry ───────────────────────────────────────────

class MockPlugin:
    def __init__(self):
        self.directory_items = []
        self.resolved_urls = []
        self.end_of_directory_args = []
        self.content_type = ''
        self.sort_methods = []
        self.properties = {}
        self.SORT_METHOD_NONE = 0
        self.SORT_METHOD_LABEL = 1
        self.SORT_METHOD_LABEL_IGNORE_THE = 2
        self.SORT_METHOD_DATE = 3
        self.SORT_METHOD_YEAR = 17
        self.SORT_METHOD_VIDEO_RATING = 18
        self.SORT_METHOD_DATEADDED = 21
        self.SORT_METHOD_EPISODE = 24
        self.SORT_METHOD_PLAYCOUNT = 37
        self.SORT_METHOD_UNSORTED = 40

    def addDirectoryItem(self, handle, url, listitem, isFolder=False, totalItems=0):
        self.directory_items.append((handle, url, listitem, isFolder))
        return True

    def addDirectoryItems(self, handle, items, totalItems=0):
        for item in items:
            self.directory_items.append((handle, item[0], item[1], item[2]))
        return True

    def endOfDirectory(self, handle, succeeded=True, updateListing=False, cacheToDisc=True):
        self.end_of_directory_args.append((handle, succeeded, updateListing, cacheToDisc))
        return True

    def setResolvedUrl(self, handle, succeeded, listitem):
        self.resolved_urls.append((handle, succeeded, listitem))

    def setContent(self, handle, content):
        self.content_type = content

    def addSortMethod(self, handle, sortMethod, *args, **kwargs):
        self.sort_methods.append((handle, sortMethod) + args)

    def setProperty(self, handle, key, value):
        self.properties[key] = value

    def reset(self):
        self.directory_items.clear()
        self.resolved_urls.clear()
        self.end_of_directory_args.clear()
        self.sort_methods.clear()
        self.properties.clear()


mock_xbmcplugin = MockPlugin()


# ── xbmcvfs Models & Handlers ─────────────────────────────────────────────

class MockVFSFile:
    def __init__(self, path, mode='r'):
        self.path = path
        self.mode = mode
        self._buf = io.BytesIO()
        real_p = mock_xbmcvfs.translatePath(path)
        if 'r' in mode and os.path.exists(real_p):
            with open(real_p, 'rb') as f:
                self._buf = io.BytesIO(f.read())

    def read(self, size=-1):
        res = self._buf.read(size)
        return res.decode('utf-8', errors='ignore') if 'b' not in self.mode else res

    def readBytes(self, size=-1):
        return self._buf.read(size)

    def write(self, data):
        if isinstance(data, str):
            data = data.encode('utf-8')
        return self._buf.write(data)

    def size(self):
        pos = self._buf.tell()
        self._buf.seek(0, io.SEEK_END)
        sz = self._buf.tell()
        self._buf.seek(pos)
        return sz

    def seek(self, offset, whence=0):
        return self._buf.seek(offset, whence)

    def close(self):
        pass


def _translate_special_path(path):
    """Translate Kodi special:// URIs into isolated TEST_SANDBOX_ROOT directories."""
    if not isinstance(path, str):
        raise TypeError(f"xbmcvfs.translatePath expected str, got {type(path).__name__}")
    if not path.startswith('special://'):
        return path
    prefix_map = (
        ('special://profile/addon_data/plugin.video.kanso', TEST_PROFILE_DIR),
        ('special://profile/addon_data', TEST_ADDON_DATA_DIR),
        ('special://profile', TEST_PROFILE_ROOT),
        ('special://userdata/addon_data/plugin.video.kanso', TEST_PROFILE_DIR),
        ('special://userdata/addon_data', TEST_ADDON_DATA_DIR),
        ('special://userdata', TEST_USERDATA_DIR),
        ('special://temp', TEST_TEMP_DIR),
        ('special://home/addons/plugin.video.kanso', ADDON_ROOT),
        ('special://home/addons/context.kanso', CONTEXT_ROOT),
        ('special://home/addons/service.subtitles.kanso', SUBTITLE_ROOT),
        ('special://home/addons/service.scraper.kanso', SCRAPER_ROOT),
        ('special://home/addons/service.kanso.megacloud', MEGACLOUD_ROOT),
        ('special://home/addons/service.kanso', SERVICE_ROOT),
        ('special://home/addons', os.path.join(TEST_HOME_DIR, 'addons')),
        ('special://home', TEST_HOME_DIR),
        ('special://xbmc', TEST_XBMC_DIR),
    )
    for prefix, target in prefix_map:
        if path == prefix or path == prefix + '/':
            return target + (os.sep if path.endswith('/') else '')
        if path.startswith(prefix + '/'):
            rel = path[len(prefix) + 1:].lstrip('/')
            joined = os.path.join(target, rel)
            if path.endswith('/') and not joined.endswith(os.sep):
                joined += os.sep
            return joined
    rel = path[len('special://'):].lstrip('/')
    return os.path.join(TEST_SANDBOX_ROOT, 'special', rel)


def _vfs_delete(path):
    translated = _translate_special_path(path)
    if os.path.exists(translated):
        os.remove(translated)
        return True
    return False


mock_xbmcvfs = MagicMock()
mock_xbmcvfs.File = MockVFSFile
mock_xbmcvfs.translatePath.side_effect = _translate_special_path
mock_xbmcvfs.exists.side_effect = lambda p: os.path.exists(_translate_special_path(p))
mock_xbmcvfs.mkdirs.side_effect = lambda p: os.makedirs(_translate_special_path(p), exist_ok=True) or True
mock_xbmcvfs.delete.side_effect = _vfs_delete
mock_xbmcvfs.listdir.side_effect = lambda p: (
    [d for d in os.listdir(_translate_special_path(p)) if os.path.isdir(os.path.join(_translate_special_path(p), d))],
    [f for f in os.listdir(_translate_special_path(p)) if os.path.isfile(os.path.join(_translate_special_path(p), f))]
) if os.path.exists(_translate_special_path(p)) else ([], [])


# ── xbmcaddon Models & Settings ───────────────────────────────────────────

_settings_store = {
    'menu.mainmenu.config': 'airing_calendar,airing_last_season,airing_this_season,airing_next_season,trending,popular,voted,favourites,top_100,genres,search,tools',
    'kanso.version': '5.5.1',
    'watchlist.update.enabled': 'true',
    'interface.watchlist.paging': 'true',
    'interface.perpage.watchlist': '2',
    'general.minResolution': '0',
    'general.maxResolution': '4',
    'general.fileFilter': '2',
    'general.timeout': '10',
    'general.autodownload.subtitles': 'false',
    'general.smartplay': 'true',
    'smartplay.prescrape': 'true',
    'general.pre_scrape': 'true',
    'general.binge_mode': 'false',
    'general.kodi.cache': 'false',
    'ms_enable': 'false',
    'ms_url': 'http://127.0.0.1:4000',
    'provider.nyaa': 'true',
    'provider.animetosho': 'true',
    'provider.hianime': 'true',
    'realdebrid.enabled': 'true',
    'realdebrid.token': 'test_rd_token_123456789',
    'cache.torrents.ttl': '24',
    'general.standby_throttling': 'true',
    'interface.anichart.inline_trailers': 'true',
    'context.kanso.markedasunwatched': 'true',
    'context.kanso.seriesprofile': 'true',
    'general.release_group.preferred': '',
    'general.release_group.excluded': '',
    'general.release_group.tiebreak': '0',
    'subtitles.provider.jimaku': 'true',
    'subtitles.provider.animetosho': 'true',
}

def addon_side_effect(addon_id=None):
    addon_mock = MagicMock()
    if addon_id == 'xbmc.addon':
        active_profile = _current_kodi_profile
        ver = '22.0.0' if (active_profile and active_profile.version == '22') else '21.3.0' if (active_profile and active_profile.version == '21') else '21.0.0'
        addon_mock.getAddonInfo.side_effect = lambda k: ver if k == 'version' else ''
    else:
        addon_paths = {
            'context.kanso': CONTEXT_ROOT,
            'service.subtitles.kanso': SUBTITLE_ROOT,
            'service.scraper.kanso': SCRAPER_ROOT,
            'service.kanso.megacloud': MEGACLOUD_ROOT,
            'service.kanso': SERVICE_ROOT,
        }
        addon_profiles = {
            'context.kanso': 'special://profile/addon_data/context.kanso',
            'service.subtitles.kanso': 'special://profile/addon_data/service.subtitles.kanso',
            'service.scraper.kanso': 'special://profile/addon_data/service.scraper.kanso',
            'service.kanso.megacloud': 'special://profile/addon_data/service.kanso.megacloud',
            'service.kanso': 'special://profile/addon_data/service.kanso',
        }
        effective_aid = addon_id or 'plugin.video.kanso'
        addon_names = {
            'service.kanso': 'Kanso Background Service',
            'service.subtitles.kanso': 'Kanso Subtitles',
            'service.scraper.kanso': 'Kanso Scraper Module',
            'service.kanso.megacloud': 'Kanso MegaCloud Extractor',
        }
        addon_mock.getAddonInfo.side_effect = lambda k: {
            'id': effective_aid,
            'name': addon_names.get(effective_aid, 'Kanso'),
            'version': '1.0.0',
            'icon': '',
            'fanart': '',
            'path': addon_paths.get(addon_id, ADDON_ROOT),
            'profile': addon_profiles.get(addon_id, TEST_PROFILE_DIR),
        }.get(k, '')

        def _validate_schema(k, expected_types, method_name):
            active_profile = _current_kodi_profile
            if active_profile and getattr(active_profile, 'strict_settings', False):
                from tests.kodi_profile import load_settings_schema
                schema, _ = load_settings_schema(addon_id=effective_aid)
                if k not in schema:
                    raise TypeError(f"Unknown setting ID '{k}' in {effective_aid} strict_settings mode")
                stype = schema[k]
                if expected_types and stype not in expected_types:
                    raise TypeError(f"Setting '{k}' is of type '{stype}', cannot call {method_name}")

        def _check_swig_none(k, v, method_name):
            active_profile = _current_kodi_profile
            if active_profile and active_profile.version == '22':
                if k is None:
                    raise TypeError(f"SWIG contract violation: {method_name} settingid cannot be None")
                if v is None:
                    raise TypeError(f"SWIG contract violation: {method_name} value cannot be None")

        mock_settings = MagicMock()

        def _get_string(k):
            _validate_schema(k, ('string', 'path'), 'getString')
            return _settings_store.get(k, '')

        def _set_string(k, v):
            _check_swig_none(k, v, 'setString')
            _validate_schema(k, ('string', 'path'), 'setString')
            _settings_store[k] = str(v)

        def _get_bool(k):
            _validate_schema(k, ('boolean',), 'getBool')
            return str(_settings_store.get(k, '')).lower() == 'true'

        def _set_bool(k, v):
            _check_swig_none(k, v, 'setBool')
            _validate_schema(k, ('boolean',), 'setBool')
            _settings_store[k] = 'true' if v else 'false'

        def _get_int(k):
            _validate_schema(k, ('integer',), 'getInt')
            try:
                return int(_settings_store.get(k, 0))
            except (ValueError, TypeError):
                return 0

        def _set_int(k, v):
            _check_swig_none(k, v, 'setInt')
            _validate_schema(k, ('integer',), 'setInt')
            _settings_store[k] = str(v)

        def _get_number(k):
            _validate_schema(k, ('number',), 'getNumber')
            try:
                return float(_settings_store.get(k, 0))
            except (ValueError, TypeError):
                return 0.0

        def _set_number(k, v):
            _check_swig_none(k, v, 'setNumber')
            _validate_schema(k, ('number',), 'setNumber')
            _settings_store[k] = str(v)

        def _get_str_list(k):
            _validate_schema(k, ('list[string]', 'list[String]'), 'getStringList')
            val = _settings_store.get(k, '')
            if isinstance(val, list):
                return val
            return [x.strip() for x in val.split(',') if x.strip()] if val else []

        def _set_str_list(k, v):
            _check_swig_none(k, v, 'setStringList')
            _validate_schema(k, ('list[string]', 'list[String]'), 'setStringList')
            if isinstance(v, list):
                _settings_store[k] = ','.join(v)
            else:
                _settings_store[k] = str(v)

        mock_settings.getString.side_effect = _get_string
        mock_settings.setString.side_effect = _set_string
        mock_settings.getBool.side_effect = _get_bool
        mock_settings.setBool.side_effect = _set_bool
        mock_settings.getInt.side_effect = _get_int
        mock_settings.setInt.side_effect = _set_int
        mock_settings.getNumber.side_effect = _get_number
        mock_settings.setNumber.side_effect = _set_number
        mock_settings.getStringList.side_effect = _get_str_list
        mock_settings.setStringList.side_effect = _set_str_list
        mock_settings.getIntList.side_effect = lambda k: [int(x) for x in _get_str_list(k)]
        mock_settings.setIntList.side_effect = lambda k, v: _settings_store.__setitem__(k, ','.join([str(x) for x in v]))
        mock_settings.getBoolList.side_effect = lambda k: [x.lower() == 'true' for x in _get_str_list(k)]
        mock_settings.setBoolList.side_effect = lambda k, v: _settings_store.__setitem__(k, ','.join(['true' if x else 'false' for x in v]))
        mock_settings.getNumberList.side_effect = lambda k: [float(x) for x in _get_str_list(k)]
        mock_settings.setNumberList.side_effect = lambda k, v: _settings_store.__setitem__(k, ','.join([str(x) for x in v]))

        def _addon_set_setting(k, v):
            _check_swig_none(k, v, 'setSetting')
            _validate_schema(k, None, 'setSetting')
            _settings_store[k] = str(v)

        def _addon_get_setting(k):
            _validate_schema(k, None, 'getSetting')
            return _settings_store.get(k, '')

        addon_mock.getLocalizedString.side_effect = lambda string_id: f"String_{string_id}"
        addon_mock.getSettings.return_value = mock_settings
        addon_mock.getSetting.side_effect = _addon_get_setting
        addon_mock.getString.side_effect = _get_string
        addon_mock.getStringList.side_effect = _get_str_list
        addon_mock.getBool.side_effect = _get_bool
        addon_mock.getInt.side_effect = _get_int
        addon_mock.setSetting.side_effect = _addon_set_setting
        addon_mock.setString.side_effect = _set_string
        addon_mock.setStringList.side_effect = _set_str_list
    return addon_mock


def reset_settings_to_defaults(include_test_fixtures=True):
    from tests.kodi_profile import reset_settings_to_defaults as _reset
    return _reset(include_test_fixtures=include_test_fixtures)


def restore_fixture_settings():
    from tests.kodi_profile import restore_fixture_settings as _restore
    return _restore()

mock_xbmcaddon = MagicMock()
mock_xbmcaddon.Addon.side_effect = addon_side_effect

# Install mocks in sys.modules
sys.modules['xbmc'] = mock_xbmc
sys.modules['xbmcaddon'] = mock_xbmcaddon
sys.modules['xbmcgui'] = mock_xbmcgui
sys.modules['xbmcvfs'] = mock_xbmcvfs
sys.modules['xbmcplugin'] = mock_xbmcplugin

# Fallback mocks for external Kodi script modules (bs4, pyqrcode, inputstreamhelper) when running in bare CI
try:
    import bs4
except ImportError:
    mock_bs4 = MagicMock()
    mock_bs4.BeautifulSoup = MagicMock
    mock_bs4.SoupStrainer = MagicMock
    sys.modules['bs4'] = mock_bs4

try:
    import pyqrcode
except ImportError:
    mock_pyqrcode = MagicMock()
    sys.modules['pyqrcode'] = mock_pyqrcode

try:
    import inputstreamhelper
except ImportError:
    mock_inputstreamhelper = MagicMock()
    sys.modules['inputstreamhelper'] = mock_inputstreamhelper

# Module aliasing for test harness
this_mod = sys.modules[__name__]
sys.modules['conftest'] = this_mod
sys.modules['tests.conftest'] = this_mod

# ---------------------------------------------------------------------------
# First-Class Pytest Hooks & Reusable Hermetic Fixtures
# ---------------------------------------------------------------------------
try:
    import pytest
except ImportError:
    pytest = None

if pytest is not None:
    def pytest_collection_modifyitems(config, items):
        """Automatically tag tests with lint/unit/integration/e2e markers by directory."""
        for item in items:
            fspath = str(getattr(item, 'fspath', '') or getattr(item, 'path', '')).replace('\\', '/')
            if '/tests/lint/' in fspath:
                item.add_marker(pytest.mark.lint)
            elif '/tests/integration/' in fspath:
                item.add_marker(pytest.mark.integration)
            elif '/tests/e2e_v630/' in fspath:
                item.add_marker(pytest.mark.e2e)
            elif '/tests/unit/' in fspath:
                item.add_marker(pytest.mark.unit)

    @pytest.fixture(params=['21', '22'])
    def kodi_profile(request):
        """Parametrized dual Kodi 21 (Omega) & Kodi 22 (Piers) strict profile fixture."""
        from tests.kodi_profile import KodiProfile
        with KodiProfile(request.param, strict_skin_controls=True) as prof:
            yield prof

    @pytest.fixture
    def kodi22_strict():
        """Strict Kodi 22 (Piers) profile fixture with 1080i skin control enforcement."""
        from tests.kodi_profile import KodiProfile
        with KodiProfile('22', strict_skin_controls=True) as prof:
            yield prof

    @pytest.fixture
    def isolated_window_props():
        """Snapshot and restore Window(10000) properties around a test."""
        snapshot = dict(_window_props)
        try:
            yield _window_props
        finally:
            _window_props.clear()
            _window_props.update(snapshot)

    @pytest.fixture
    def reset_kodi_settings():
        """Reset addon settings to defaults before the test and restore fixtures after."""
        reset_settings_to_defaults(include_test_fixtures=True)
        try:
            yield _settings_store
        finally:
            restore_fixture_settings()

    @pytest.fixture(autouse=True)
    def _reset_transient_connectivity_gate():
        """Prevent shared WS-2 DNS gate state from leaking across subsequent tests."""
        def _clear():
            _window_props.pop('kanso.dns_gate_until', None)
            _window_props.pop('kanso.memory_pressure', None)
            _window_props.pop('kanso.memory_concurrency_limit', None)
            _window_props.pop('kanso.embed_sub_signs_only', None)
            _window_props.pop('kanso.embed_sub_has_full_dialog', None)
            cmod = sys.modules.get('resources.lib.ui.client')
            if cmod is not None and hasattr(cmod, 'clear_connectivity_gate'):
                cmod.clear_connectivity_gate()

        _clear()
        try:
            yield
        finally:
            _clear()

    _kanso_cov_worker_tracer = None

    def pytest_configure(config):
        """Start PEP 669 ExecutionTracer inside pytest-xdist workers when shard auditing is active."""
        global _kanso_cov_worker_tracer
        shard_dir = os.environ.get('KANSO_COV_SHARD_DIR')
        worker_id = os.environ.get('PYTEST_XDIST_WORKER')
        if shard_dir and worker_id and _kanso_cov_worker_tracer is None:
            try:
                from scripts.audit_function_coverage import ExecutionTracer
                _kanso_cov_worker_tracer = ExecutionTracer()
                _kanso_cov_worker_tracer.start()
            except Exception:
                _kanso_cov_worker_tracer = None

    def pytest_sessionfinish(session, exitstatus):
        """Write worker function/module coverage shard JSON for controller merge."""
        global _kanso_cov_worker_tracer
        shard_dir = os.environ.get('KANSO_COV_SHARD_DIR')
        worker_id = os.environ.get('PYTEST_XDIST_WORKER')
        if not (shard_dir and worker_id and _kanso_cov_worker_tracer is not None):
            return
        import json as _json
        try:
            _kanso_cov_worker_tracer.stop()
            module_files = []
            for mod in list(sys.modules.values()):
                mf = getattr(mod, '__file__', None)
                if mf and not str(mf).startswith('<'):
                    try:
                        module_files.append(os.path.normpath(os.path.abspath(mf)))
                    except Exception:
                        pass
            payload = {
                'executed_files': sorted(_kanso_cov_worker_tracer.executed_files),
                'executed_qualnames': {
                    k: sorted(v) for k, v in _kanso_cov_worker_tracer.executed_qualnames.items()
                },
                'executed_lines': {
                    k: sorted(v) for k, v in _kanso_cov_worker_tracer.executed_lines.items()
                },
                'active_modules': sorted(sys.modules.keys()),
                'module_files': sorted(set(module_files)),
            }
            out_path = os.path.join(shard_dir, f'{worker_id}.json')
            tmp_path = out_path + '.tmp'
            with open(tmp_path, 'w', encoding='utf-8') as fh:
                _json.dump(payload, fh)
            os.replace(tmp_path, out_path)
        finally:
            _kanso_cov_worker_tracer = None


