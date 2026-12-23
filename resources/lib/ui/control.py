"""
control.py - Kanso Addon Control & Settings Facade
==================================================
Central hub for addon-wide constants, settings routing, logging,
and backwards-compatible re-exports of extracted UI/service helpers.

Architecture
------------
Constants    - Addon ID, paths, database files, Kodi SWIG proxies
Settings     - Cached 3-way SettingsRouter (kanso_service.settings_proxy)
Logging      - Unified sanitized log() & log_metric() helpers
Debrid/WL    - Helper functions for enabled services
GUI/Dialogs  - Re-exported from ui/kodi_dialogs.py
System/HW    - Re-exported from ui/system_info.py (RAM, C-37, Web-PDB, CEC)
VideoTags    - Re-exported from ui/listitem_builder.py
VFS/JSON     - Re-exported from kanso_service.vfs & kanso_service.safe_json
"""

import xbmc
import xbmcgui
import xbmcaddon
import xbmcplugin
import xbmcvfs
import os
import sys
import re

from resources.lib.ui import kodi_dialogs as _kodi_dialogs
from resources.lib.ui import system_info as _system_info


# ═══════════════════════════════════════════════════════════════════════════
#  Constants - Addon Identity & Paths
# ═══════════════════════════════════════════════════════════════════════════

_artwork_cache = {}

# — System / Hardware / Memory Watermark / Web-PDB / CEC Re-exports —
_32BIT_VMSIZE_GUARD_MB = _system_info._32BIT_VMSIZE_GUARD_MB
_MEMORY_PRESSURE_PROP = _system_info._MEMORY_PRESSURE_PROP
_MEMORY_CRITICAL_PROP = _system_info._MEMORY_CRITICAL_PROP
_MEMORY_CRITICAL_NOTIFIED_PROP = _system_info._MEMORY_CRITICAL_NOTIFIED_PROP
_MEMORY_CONCURRENCY_PROP = _system_info._MEMORY_CONCURRENCY_PROP
_CEC_INT_POWER_MAP = _system_info._CEC_INT_POWER_MAP
_STANDBY_POWER_STATES = _system_info._STANDBY_POWER_STATES
_ACTIVE_POWER_STATES = _system_info._ACTIVE_POWER_STATES
_NON_MODAL_DIALOG_IDS = _system_info._NON_MODAL_DIALOG_IDS
_NullContext = _system_info._NullContext

get_device_ram_mb = _system_info.get_device_ram_mb
is_low_memory = _system_info.is_low_memory
_detect_max_threads = _system_info._detect_max_threads
is_32bit_process = _system_info.is_32bit_process
get_process_memory_mb = _system_info.get_process_memory_mb
_trim_native_heap = _system_info._trim_native_heap
should_defer_heavy_db_maintenance = _system_info.should_defer_heavy_db_maintenance
enforce_memory_watermark = _system_info.enforce_memory_watermark
clean_memory = _system_info.clean_memory
_load_webpdb = _system_info._load_webpdb
get_webpdb_port = _system_info.get_webpdb_port
is_webpdb_port_in_use = _system_info.is_webpdb_port_in_use
stop_webpdb_trace = _system_info.stop_webpdb_trace
start_webpdb_trace = _system_info.start_webpdb_trace
webpdb_post_mortem_context = _system_info.webpdb_post_mortem_context
_query_kodi22_power_status = _system_info._query_kodi22_power_status
get_device_power_status = _system_info.get_device_power_status
is_device_in_standby = _system_info.is_device_in_standby
get_cec_adapter_names = _system_info.get_cec_adapter_names
get_database_name = _system_info.get_database_name
has_active_modal_dialog = _system_info.has_active_modal_dialog
is_interactive_video_nav = _system_info.is_interactive_video_nav
is_addon_visible = _system_info.is_addon_visible

max_threads = _detect_max_threads()

try:
    HANDLE = int(sys.argv[1])
except (IndexError, ValueError):
    HANDLE = 0
    try:
        xbmc.log('KANSO (0): No handle found, using default 0', xbmc.LOGDEBUG)
    except Exception:
        pass


def _companion_addon_registered(addon_id):
    """Avoid C++ AddonManager 'Unknown addon id' log noise during simultaneous quad-addon upgrades."""
    try:
        if xbmc.getCondVisibility(f'System.HasAddon({addon_id})'):
            return True
        if (
            xbmc.getCondVisibility('System.HasAddon(xbmc.python)')
            or xbmc.getCondVisibility('System.HasAddon(xbmc.addon)')
        ):
            return False
    except Exception:
        pass
    return True


try:
    _init_addon = xbmcaddon.Addon()
    _detected_id = _init_addon.getAddonInfo('id')
    # When imported by companion add-ons (service.subtitles.kanso, context.kanso, service.kanso),
    # always bind settings, dataPath, and identity to plugin.video.kanso so Kodi 22
    # resolves paths and main settings cleanly without Invalid setting type errors.
    if _detected_id in ('service.subtitles.kanso', 'context.kanso', 'service.kanso'):
        ADDON_ID = 'plugin.video.kanso'
    else:
        ADDON_ID = _detected_id
    if ADDON_ID == _detected_id:
        _target_addon = _init_addon
    else:
        del _init_addon
        if not _companion_addon_registered(ADDON_ID):
            raise RuntimeError(f'{ADDON_ID} not registered')
        _target_addon = xbmcaddon.Addon(ADDON_ID)
    ADDON_NAME = _target_addon.getAddonInfo('name')
    ADDON_VERSION = _target_addon.getAddonInfo('version')
    ADDON_ICON = _target_addon.getAddonInfo('icon')
    KANSO_FANART = _target_addon.getAddonInfo('fanart')
    ADDON_PATH = _target_addon.getAddonInfo('path')
    dataPath = xbmcvfs.translatePath(_target_addon.getAddonInfo('profile'))
    del _target_addon
    if '_init_addon' in locals():
        del _init_addon
except Exception:
    ADDON_ID = 'plugin.video.kanso'
    ADDON_NAME = 'Kanso'
    ADDON_VERSION = '6.0.2'
    ADDON_ICON = ''
    KANSO_FANART = ''
    ADDON_PATH = xbmcvfs.translatePath(f'special://home/addons/{ADDON_ID}/')
    dataPath = xbmcvfs.translatePath(f'special://profile/addon_data/{ADDON_ID}/')
OTAKU_FANART = KANSO_FANART

try:
    _kodi_addon = xbmcaddon.Addon('xbmc.addon')
    kodi_version = float(_kodi_addon.getAddonInfo('version')[:4])
    del _kodi_addon
except Exception:
    kodi_version = 22.0

ADDONS_PATH = xbmcvfs.translatePath('special://home/addons/')
pathExists = xbmcvfs.exists

_settings_cache = {}
_lang_cache = {}
_addon_info_cache = {
    'id': ADDON_ID,
    'name': ADDON_NAME,
    'version': ADDON_VERSION,
    'icon': ADDON_ICON,
    'fanart': KANSO_FANART,
    'path': ADDON_PATH,
    'profile': dataPath,
}


CONTEXT_ADDON_ID = 'context.kanso'
try:
    if not _companion_addon_registered(CONTEXT_ADDON_ID):
        raise RuntimeError(f'{CONTEXT_ADDON_ID} not registered')
    _temp_context = xbmcaddon.Addon(CONTEXT_ADDON_ID)
    CONTEXT_ADDON_PATH = _temp_context.getAddonInfo('path')
    del _temp_context
except Exception:
    CONTEXT_ADDON_PATH = ADDON_PATH
infoDB = os.path.join(CONTEXT_ADDON_PATH, 'info.db')
if not pathExists(infoDB):
    infoDB = os.path.join(ADDON_PATH, 'info.db')

SERVICE_ADDON_ID = 'service.kanso'
try:
    if not _companion_addon_registered(SERVICE_ADDON_ID):
        raise RuntimeError(f'{SERVICE_ADDON_ID} not registered')
    _temp_service = xbmcaddon.Addon(SERVICE_ADDON_ID)
    SERVICE_ADDON_PATH = _temp_service.getAddonInfo('path')
    del _temp_service
except Exception:
    SERVICE_ADDON_PATH = xbmcvfs.translatePath(f'special://home/addons/{SERVICE_ADDON_ID}/')

SUBTITLE_ADDON_ID = 'service.subtitles.kanso'
try:
    if not _companion_addon_registered(SUBTITLE_ADDON_ID):
        raise RuntimeError(f'{SUBTITLE_ADDON_ID} not registered')
    _temp_subtitle = xbmcaddon.Addon(SUBTITLE_ADDON_ID)
    SUBTITLE_ADDON_PATH = _temp_subtitle.getAddonInfo('path')
    del _temp_subtitle
except Exception:
    SUBTITLE_ADDON_PATH = xbmcvfs.translatePath(f'special://home/addons/{SUBTITLE_ADDON_ID}/')

SCRAPER_ADDON_ID = 'service.scraper.kanso'
try:
    if not _companion_addon_registered(SCRAPER_ADDON_ID):
        raise RuntimeError(f'{SCRAPER_ADDON_ID} not registered')
    _temp_scraper = xbmcaddon.Addon(SCRAPER_ADDON_ID)
    SCRAPER_ADDON_PATH = _temp_scraper.getAddonInfo('path')
    del _temp_scraper
except Exception:
    SCRAPER_ADDON_PATH = xbmcvfs.translatePath(f'special://home/addons/{SCRAPER_ADDON_ID}/')


def _ensure_kanso_service_on_path():
    """Ensure service.kanso/resources/lib and service.scraper.kanso/lib are on sys.path."""
    candidates = []
    if SERVICE_ADDON_PATH:
        translated = xbmcvfs.translatePath(SERVICE_ADDON_PATH)
        if translated:
            candidates.append(os.path.join(translated, 'resources', 'lib'))
    if SCRAPER_ADDON_PATH:
        translated_scr = xbmcvfs.translatePath(SCRAPER_ADDON_PATH)
        if translated_scr:
            candidates.append(os.path.join(translated_scr, 'lib'))
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    candidates.append(os.path.join(repo_root, SERVICE_ADDON_ID, 'resources', 'lib'))
    candidates.append(os.path.join(repo_root, SCRAPER_ADDON_ID, 'lib'))
    for lib_dir in candidates:
        if lib_dir and os.path.isdir(lib_dir) and lib_dir not in sys.path:
            sys.path.insert(0, lib_dir)


_ensure_kanso_service_on_path()
from kanso_service import (  # noqa: E402
    metrics as _kanso_metrics,
    safe_json as _kanso_safe_json,
    settings_proxy as _kanso_settings,
    sync as _kanso_sync,
    vfs as _kanso_vfs,
)

_SettingsProxy = _kanso_settings._SettingsProxy
_AddonProxy = _kanso_settings._AddonProxy
_WindowProxy = _kanso_settings._WindowProxy
_PlayListProxy = _kanso_settings._PlayListProxy
_ProgressDialogProxy = _kanso_settings._ProgressDialogProxy
_MonitorProxy = _kanso_settings._MonitorProxy

SERVICE_NATIVE_SETTING_IDS = _kanso_settings.SERVICE_NATIVE_SETTING_IDS
SUBTITLE_NATIVE_SETTING_IDS = _kanso_settings.SUBTITLE_NATIVE_SETTING_IDS
SCRAPER_NATIVE_SETTING_IDS = getattr(_kanso_settings, 'SCRAPER_NATIVE_SETTING_IDS', frozenset({'scraper.migrated_from_plugin_v1'}))
SERVICE_SETTING_IDS = _kanso_settings.SERVICE_SETTING_IDS
SUBTITLE_SETTING_IDS = _kanso_settings.SUBTITLE_SETTING_IDS
SCRAPER_SETTING_IDS = getattr(_kanso_settings, 'SCRAPER_SETTING_IDS', frozenset())

_UNSET_STAT = _kanso_settings._UNSET_STAT
_SERVICE_SETTINGS_EPOCH_PROP = _kanso_settings._SERVICE_SETTINGS_EPOCH_PROP
_last_service_settings_epoch = ''
_SUBTITLE_SETTINGS_EPOCH_PROP = _kanso_settings._SUBTITLE_SETTINGS_EPOCH_PROP
_last_subtitle_settings_epoch = ''
_last_subtitle_settings_stat = _UNSET_STAT
_last_subtitle_stat_check_ts = 0.0
_SCRAPER_SETTINGS_EPOCH_PROP = getattr(_kanso_settings, '_SCRAPER_SETTINGS_EPOCH_PROP', 'kanso.scraper_settings_epoch')
_last_scraper_settings_epoch = ''
_last_scraper_settings_stat = _UNSET_STAT
_last_scraper_stat_check_ts = 0.0

ADDON = _AddonProxy(ADDON_ID)
CONTEXT_ADDON = _AddonProxy(CONTEXT_ADDON_ID)
SERVICE_ADDON = _AddonProxy(SERVICE_ADDON_ID)
SUBTITLE_ADDON = _AddonProxy(SUBTITLE_ADDON_ID)
SCRAPER_ADDON = _AddonProxy(SCRAPER_ADDON_ID)
settings = _SettingsProxy(ADDON_ID)
service_settings = _SettingsProxy(SERVICE_ADDON_ID)
subtitle_settings = _SettingsProxy(SUBTITLE_ADDON_ID)
scraper_settings = _SettingsProxy(SCRAPER_ADDON_ID)
monitor = _MonitorProxy()


def language(string_id):
    cached = _lang_cache.get(string_id)
    if cached is not None:
        return cached
    try:
        text = ADDON.getLocalizedString(string_id)
    except Exception:
        try:
            text = xbmcaddon.Addon().getLocalizedString(string_id)
        except Exception:
            return ''
    _lang_cache[string_id] = text
    return text


def addonInfo(info_id):
    try:
        val = ADDON.getAddonInfo(info_id)
        if val:
            _addon_info_cache[info_id] = val
        return val
    except Exception:
        return _addon_info_cache.get(info_id, '')


# — External API endpoints —
# Jikan v4-schema-compatible MAL metadata provider. Centralized here so a
# future provider swap (e.g. Jikan -> Tenrai) is a one-line change instead
# of a multi-file find/replace.
MAL_API_BASE_URL = "https://api.tenrai.org/v1"

# — Database files —
cacheFile = os.path.join(dataPath, 'cache.db')
searchHistoryDB = os.path.join(dataPath, 'search.db')
malSyncDB = os.path.join(dataPath, 'malSync.db')
mappingDB = os.path.join(dataPath, 'mappings.db')
metadataDB = os.path.join(dataPath, 'anime_metadata.db')

# — JSON data files —
maldubFile = os.path.join(dataPath, 'mal_dub.json')
downloads_json = os.path.join(dataPath, 'downloads.json')
completed_json = os.path.join(dataPath, 'completed.json')
genre_json = os.path.join(dataPath, 'genres.json')
sort_options_json = os.path.join(dataPath, 'sort_options.json')
watch_history_json = os.path.join(dataPath, 'watch_history.json')
embeds_json = os.path.join(dataPath, 'embeds.json')
animeschedule_calendar_json = os.path.join(dataPath, 'animeschedule_calendar.json')
mal_calendar_json = os.path.join(dataPath, 'mal_calendar.json')
simkl_calendar_json = os.path.join(dataPath, 'simkl_calendar.json')

# — Kodi system paths —
kodi_userdata_path = xbmcvfs.translatePath('special://userdata/')
kodi_advancedsettings_path = os.path.join(kodi_userdata_path, 'advancedsettings.xml')

# — Image / artwork paths —
IMAGES_PATH = os.path.join(ADDON_PATH, 'resources', 'images')
KANSO_LOGO_PATH = os.path.join(ADDON_PATH, 'resources', 'images', 'kanso-logo.png')
KANSO_LOGO2_PATH = os.path.join(ADDON_PATH, 'resources', 'images', 'kanso-logo-small.png')
KANSO_LOGO3_PATH = os.path.join(ADDON_PATH, 'resources', 'images', 'kanso-logo-large.png')
try:
    _icons_theme = ADDON.getSetting("interface.icons") or ''
except Exception:
    _icons_theme = ''
KANSO_ICONS_PATH = os.path.join(CONTEXT_ADDON_PATH, 'resources', 'images', 'icons', _icons_theme)
KANSO_GENRE_PATH = os.path.join(CONTEXT_ADDON_PATH, 'resources', 'images', 'genres')
KANSO_STUDIOS_PATH = os.path.join(CONTEXT_ADDON_PATH, 'resources', 'images', 'studios')

# Backward-compatible aliases for legacy OTAKU_* artwork constants
OTAKU_LOGO_PATH = KANSO_LOGO_PATH
OTAKU_LOGO2_PATH = KANSO_LOGO2_PATH
OTAKU_LOGO3_PATH = KANSO_LOGO3_PATH
OTAKU_ICONS_PATH = KANSO_ICONS_PATH
OTAKU_GENRE_PATH = KANSO_GENRE_PATH
OTAKU_STUDIOS_PATH = KANSO_STUDIOS_PATH

# — Kodi GUI objects —
dialogWindow = xbmcgui.WindowDialog
homeWindow = _WindowProxy(10000)
playerWindow = _WindowProxy(10000)
menuItem = xbmcgui.ListItem
execute = xbmc.executebuiltin
get_region = xbmc.getRegion
trakt_gmt_format = '%Y-%m-%dT%H:%M:%S.000Z'
progressDialog = _ProgressDialogProxy()
playList = _PlayListProxy(xbmc.PLAYLIST_VIDEO)
sleep = xbmc.sleep


# ═══════════════════════════════════════════════════════════════════════════
#  Logging
# ═══════════════════════════════════════════════════════════════════════════

# Pre-compiled regex patterns for sensitive data sanitization
_RE_AUTH_BEARER = re.compile(r'(?i)(bearer\s+)([a-zA-Z0-9_\-\.]{8,})')
_RE_URL_PARAMS = re.compile(r'(?i)([\?&][a-zA-Z0-9_\-\.]*?(?:key|token|auth|secret|password)[a-zA-Z0-9_\-\.]*?=)([^&\s]+)')
_RE_JSON_FIELDS = re.compile(r'(?i)(["\']?[a-zA-Z0-9_\-\.]*?(?:key|token|auth|secret|password)[a-zA-Z0-9_\-\.]*?["\']?\s*[:=]\s*["\'])([^"\']{6,})(["\'])')
_RE_BASIC_AUTH = re.compile(r'(?i)(https?://[^:\s@]+:)([^@\s]+)(@)')

_SENSITIVE_SETTING_KEYS = (
    'realdebrid.token', 'alldebrid.token', 'premiumize.token', 'torbox.token',
    'debridlink.token', 'easydebrid.token', 'simkl.token',
    'mal.token', 'kitsu.token',
    'subtitles.subdl.apikey', 'subtitles.subsource.apikey',
    'subtitles.jimaku.apikey', 'subtitles.opensubtitles.password',
    'animeskip.apikey', 'easynews.password',
)


def sanitize_log(msg) -> str:
    """Scrub authentication tokens, passwords, and sensitive keys from log messages."""
    if not isinstance(msg, str):
        msg = str(msg)

    # Fast-path check: avoid regex passes if no sensitive keywords exist
    lower_msg = msg.lower()
    if not any(k in lower_msg for k in ('bearer', 'token', 'key', 'auth', 'secret', 'pass', 'http://', 'https://')):
        return msg

    msg = _RE_AUTH_BEARER.sub(r'\1[REDACTED]', msg)
    msg = _RE_URL_PARAMS.sub(r'\1[REDACTED]', msg)
    msg = _RE_JSON_FIELDS.sub(r'\1[REDACTED]\3', msg)
    msg = _RE_BASIC_AUTH.sub(r'\1[REDACTED]\3', msg)

    # Scrub active user tokens if configured in settings
    for key in _SENSITIVE_SETTING_KEYS:
        try:
            token = getSetting(key)
            if token and len(token) >= 6 and token in msg:
                msg = msg.replace(token, '[REDACTED]')
        except (TypeError, KeyError, ValueError):
            pass

    return msg


def log(msg, level="debug"):
    if level == 'info':
        level = xbmc.LOGINFO
    elif level == 'warning':
        level = xbmc.LOGWARNING
    elif level == 'error':
        level = xbmc.LOGERROR
    elif level == 'debug':
        level = xbmc.LOGDEBUG
    else:
        level = xbmc.LOGNONE
    sanitized = sanitize_log(msg)
    xbmc.log(f'{ADDON_NAME.upper()} ({HANDLE}): {sanitized}', level)


_METRIC_TOKEN_RE = _kanso_metrics._METRIC_TOKEN_RE


def log_metric(event, level='info', **fields):
    """Emit a single-line structured KANSO_METRIC key=value telemetry marker via log()."""
    line = _kanso_metrics.format_metric_line(event, **fields)
    log(line, level=level)
    return line


def bin(s):
    return s.encode('latin-1')


# ═══════════════════════════════════════════════════════════════════════════
#  Debrid & Watchlist Helpers
# ═══════════════════════════════════════════════════════════════════════════

def enabled_debrid():
    debrids = ['realdebrid', 'debridlink', 'alldebrid', 'premiumize', 'torbox', 'easydebrid']
    return {x: getSetting(f'{x}.token') != '' and getBool(f'{x}.enabled') for x in debrids}


def easynews_enabled():
    """Easynews: account toggle + provider toggle + HTTP Basic credentials (no pin OAuth)."""
    if not getBool('easynews.enabled'):
        return False
    if not getBool('provider.easynews'):
        return False
    return bool(getSetting('easynews.user') and getSetting('easynews.password'))


def enabled_cloud():
    clouds = ['realdebrid', 'alldebrid', 'premiumize', 'torbox']
    return {x: getSetting(f'{x}.token') != '' and getBool(f'{x}.cloudInspection') for x in clouds}


def enabled_watchlists():
    watchlists = ['anilist', 'kitsu', 'mal', 'simkl']
    return [x for x in watchlists if getSetting(f'{x}.token') != '' and getBool(f'{x}.enabled')]


# ═══════════════════════════════════════════════════════════════════════════
#  Settings - Cached Getters & Setters
# ═══════════════════════════════════════════════════════════════════════════

_settings_router = _kanso_settings.SettingsRouter(state_host=sys.modules[__name__])

_settings_target = _settings_router._settings_target
bump_service_settings_epoch = _settings_router.bump_service_settings_epoch
_sync_service_settings_epoch = _settings_router._sync_service_settings_epoch
_stat_subtitle_settings_file = _settings_router._stat_subtitle_settings_file
_evict_subtitle_settings_cache = _settings_router._evict_subtitle_settings_cache
bump_subtitle_settings_epoch = _settings_router.bump_subtitle_settings_epoch
_sync_subtitle_settings_epoch = _settings_router._sync_subtitle_settings_epoch
_stat_scraper_settings_file = _settings_router._stat_scraper_settings_file
_evict_scraper_settings_cache = _settings_router._evict_scraper_settings_cache
bump_scraper_settings_epoch = _settings_router.bump_scraper_settings_epoch
_sync_scraper_settings_epoch = _settings_router._sync_scraper_settings_epoch
_sync_companion_epoch_for_key = _settings_router._sync_companion_epoch_for_key
_bump_companion_epoch_for_addon = _settings_router._bump_companion_epoch_for_addon

getSetting = _settings_router.getSetting
getString = getSetting
getBool = _settings_router.getBool
getInt = _settings_router.getInt
getStr = _settings_router.getStr
getNumber = _settings_router.getNumber
getStringList = _settings_router.getStringList
getBoolList = _settings_router.getBoolList
getIntList = _settings_router.getIntList
getNumberList = _settings_router.getNumberList

_evict_setting = _settings_router._evict_setting
setSetting = _settings_router.setSetting
setBool = _settings_router.setBool
setInt = _settings_router.setInt
setStr = _settings_router.setStr
setString = setSetting
setNumber = _settings_router.setNumber
setStringList = _settings_router.setStringList
setBoolList = _settings_router.setBoolList
setIntList = _settings_router.setIntList
setNumberList = _settings_router.setNumberList
clearSettingsCache = _settings_router.clearSettingsCache


# ═══════════════════════════════════════════════════════════════════════════
#  Context Menu - Dynamic Property Caching
# ═══════════════════════════════════════════════════════════════════════════

def process_context():
    """Cache context menu settings into window properties for main, testing, and rpdev addons."""
    context_settings = [
        "context.kanso.findrecommendations",
        "context.kanso.findrelations",
        "context.kanso.getwatchorder",
        "context.kanso.viewreviews",
        "context.kanso.viewstatistics",
        "context.kanso.rescrape",
        "context.kanso.sourceselect",
        "context.kanso.logout",
        "context.kanso.deletefromdatabase",
        "context.kanso.watchlist",
        "context.kanso.markedaswatched",
        "context.kanso.markedasunwatched",
        "context.kanso.markpreviouswatched",
        "context.kanso.fanartselect",
        "context.kanso.clearcache",
        "context.kanso.inspectmappings",
        "context.kanso.seriesprofile",
    ]
    for s_id in context_settings:
        try:
            val_str = str(settings.getBool(s_id)).lower()
            for prefix in ('context.kanso', 'context.kanso.testing'):
                prop_id = s_id.replace('context.kanso', prefix)
                if homeWindow.getProperty(prop_id) != val_str:
                    homeWindow.setProperty(prop_id, val_str)
        except Exception:
            log(f'Failed to cache context setting: {s_id}', 'error')


# ═══════════════════════════════════════════════════════════════════════════
#  GUI - Dialogs, Notifications, Window Properties & URL Re-exports
# ═══════════════════════════════════════════════════════════════════════════

_RE_KODI_TAG = _kodi_dialogs._RE_KODI_TAG
_RE_CONTROL_CHARS = _kodi_dialogs._RE_CONTROL_CHARS

closeBusyDialog = _kodi_dialogs.closeBusyDialog
copy2clip = _kodi_dialogs.copy2clip
colorstr = _kodi_dialogs.colorstr
refresh = _kodi_dialogs.refresh
setGlobalProp = _kodi_dialogs.setGlobalProp
getGlobalProp = _kodi_dialogs.getGlobalProp
clearGlobalProp = _kodi_dialogs.clearGlobalProp
getInfoLabel = _kodi_dialogs.getInfoLabel
lang = _kodi_dialogs.lang
addon_url = _kodi_dialogs.addon_url
get_plugin_url = _kodi_dialogs.get_plugin_url
get_plugin_params = _kodi_dialogs.get_plugin_params
get_payload_params = _kodi_dialogs.get_payload_params
exit_code = _kodi_dialogs.exit_code
keyboard = _kodi_dialogs.keyboard
wait_loop = _kodi_dialogs.wait_loop
sanitize_dialog_text = _kodi_dialogs.sanitize_dialog_text
closeAllDialogs = _kodi_dialogs.closeAllDialogs
ok_dialog = _kodi_dialogs.ok_dialog
textviewer_dialog = _kodi_dialogs.textviewer_dialog
yesno_dialog = _kodi_dialogs.yesno_dialog
yesnocustom_dialog = _kodi_dialogs.yesnocustom_dialog
notify = _kodi_dialogs.notify
input_dialog = _kodi_dialogs.input_dialog
multiselect_dialog = _kodi_dialogs.multiselect_dialog
select_dialog = _kodi_dialogs.select_dialog
numeric_dialog = _kodi_dialogs.numeric_dialog
context_menu = _kodi_dialogs.context_menu
browse = _kodi_dialogs.browse
jsonrpc = _kodi_dialogs.jsonrpc
kodi_get_setting = _kodi_dialogs.kodi_get_setting


# ═══════════════════════════════════════════════════════════════════════════
#  Session Lifecycle & Proxy Cleanup
# ═══════════════════════════════════════════════════════════════════════════

_LEGACY_API_MIGRATED_PROP = 'kanso.migrated_legacy_api'
_LEGACY_API_XML_RE = re.compile(
    r'(<setting\b[^>]*\bid=["\'](browser\.api|meta\.api)["\'][^>]*>)\s*otaku\s*(</setting>)'
)


def migrate_legacy_api_settings(force=False):
    """One-time upgrade shim: migrate stored browser.api/meta.api 'otaku' -> 'kanso'.

    Also inspects raw userdata ``settings.xml`` because Kodi C++ rejects the removed
    ``otaku`` constraint option on load and returns the default ``kanso`` to Python,
    leaving stale ``>otaku<`` entries on disk unless explicitly rewritten.
    """
    try:
        if not force and homeWindow.getProperty(_LEGACY_API_MIGRATED_PROP) == '1':
            return False
    except Exception:
        pass
    migrated = False
    for sid in ('browser.api', 'meta.api'):
        try:
            if getSetting(sid) == 'otaku':
                setSetting(sid, 'kanso')
                migrated = True
        except Exception:
            pass
    try:
        user_settings_xml = os.path.join(dataPath, 'settings.xml')
        if os.path.isfile(user_settings_xml):
            with open(user_settings_xml, 'r', encoding='utf-8', errors='replace') as fh:
                raw_xml = fh.read()
            matches = _LEGACY_API_XML_RE.findall(raw_xml)
            if matches:
                for _prefix, sid, _suffix in matches:
                    try:
                        setSetting(sid, 'kanso')
                    except Exception:
                        pass
                # Re-read in case Kodi C++ skipped flushing when the target equals default
                try:
                    with open(user_settings_xml, 'r', encoding='utf-8', errors='replace') as fh:
                        post_xml = fh.read()
                except Exception:
                    post_xml = raw_xml
                if _LEGACY_API_XML_RE.search(post_xml):
                    rewritten = _LEGACY_API_XML_RE.sub(r'\1kanso\3', post_xml)
                    atomic_write_text(user_settings_xml, rewritten)
                migrated = True
    except Exception:
        pass
    try:
        homeWindow.setProperty(_LEGACY_API_MIGRATED_PROP, '1')
    except Exception:
        pass
    return migrated


def init_session():
    """Refresh session state (HANDLE, _directory_ended, companion settings epochs) on script entry."""
    global HANDLE, _directory_ended
    _directory_ended = False
    _sync_service_settings_epoch()
    _sync_subtitle_settings_epoch(force_stat=True)
    _sync_scraper_settings_epoch(force_stat=True)
    migrate_legacy_api_settings()
    try:
        HANDLE = int(sys.argv[1])
    except (IndexError, ValueError):
        HANDLE = 0


def release_kodi_proxies():
    """Release cached Kodi SWIG proxy handles (Window, Addon, Settings, PlayList, Monitor)."""
    _lang_cache.clear()
    _kanso_settings.release_proxies((
        progressDialog, homeWindow, playerWindow, playList,
        ADDON, CONTEXT_ADDON, SERVICE_ADDON, SUBTITLE_ADDON, SCRAPER_ADDON,
        settings, service_settings, subtitle_settings, scraper_settings, monitor,
        _settings_router,
    ))
    try:
        _kanso_sync.cleanup_proxies()
    except Exception:
        pass


def cleanup():
    """Explicitly release Kodi GUI dialogs, SQLite connections, and C++ resources on script shutdown."""
    global _directory_ended
    end_directory(succeeded=True, cacheToDisc=False)
    _directory_ended = False
    clearSettingsCache()
    if 'resources.lib.ui.database' in sys.modules:
        try:
            db_mod = sys.modules['resources.lib.ui.database']
            shrink_fn = getattr(db_mod, 'shrink_thread_connections', None)
            if callable(shrink_fn):
                shrink_fn()
            db_mod.close_thread_connections()
        except Exception:
            pass
    release_kodi_proxies()
    if 'resources.lib.windows.base_window' in sys.modules:
        try:
            sys.modules['resources.lib.windows.base_window'].BaseWindow.cleanup_all()
        except Exception:
            pass
    clean_memory()


# ═══════════════════════════════════════════════════════════════════════════
#  Directory Listing - draw_items / bulk_dir_list / xbmc_add_dir
# ═══════════════════════════════════════════════════════════════════════════

clean_art_dict = _kanso_vfs.clean_art_dict

_directory_ended = False

from resources.lib.ui import listitem_builder as _listitem_builder  # noqa: E402

_studio_logo_index_cache = _listitem_builder._studio_logo_index_cache
_STUDIO_LOGO_ALIASES = _listitem_builder._STUDIO_LOGO_ALIASES
_normalize_studio_slug = _listitem_builder._normalize_studio_slug
get_studio_logo_path = _listitem_builder.get_studio_logo_path
set_videotags = _listitem_builder.set_videotags
item_looks_like_next_page_row = _listitem_builder.item_looks_like_next_page_row
schedule_next_page_prefetch = _listitem_builder.schedule_next_page_prefetch
xbmc_add_dir = _listitem_builder.xbmc_add_dir
bulk_draw_items = _listitem_builder.bulk_draw_items
end_directory = _listitem_builder.end_directory
draw_items = _listitem_builder.draw_items
reset_route_timing = _listitem_builder.reset_route_timing
get_route_timing = _listitem_builder.get_route_timing
_dir_list_item_worker = _listitem_builder._dir_list_item_worker
bulk_dir_list = _listitem_builder.bulk_dir_list
get_view_type = _listitem_builder.get_view_type


# ═══════════════════════════════════════════════════════════════════════════
#  Utilities
# ═══════════════════════════════════════════════════════════════════════════

def clear_settings(silent=False):
    """Factory reset add-on data, database, and settings to clean install state."""
    from resources.lib.ui import settings_manager
    return settings_manager.wipe_addon_data(silent=silent)


def exit_(code):
    sys.exit(code)


def abort_requested():
    return monitor.abortRequested()


def wait_for_abort(timeout=1.0):
    return monitor.waitForAbort(timeout)


def arc4(t, n):
    u = 0
    h = ''
    s = list(range(256))
    for e in range(256):
        x = t[e % len(t)]
        u = (u + s[e] + (x if isinstance(x, int) else ord(x))) % 256
        s[e], s[u] = s[u], s[e]

    e = u = 0
    for c in range(len(n)):
        e = (e + 1) % 256
        u = (u + s[e]) % 256
        s[e], s[u] = s[u], s[e]
        h += chr((n[c] if isinstance(n[c], int) else ord(n[c])) ^ s[(s[e] + s[u]) % 256])
    return h


def safe_call(func, *args, default=None, log_msg='', **kwargs):
    """Call func(*args, **kwargs), returning default on any exception.
    Optionally logs the error via control.log() if log_msg is provided."""
    try:
        return func(*args, **kwargs)
    except Exception as e:
        if log_msg:
            log(f'{log_msg}: {e}', 'error')
        return default


_JSON_DEFAULT_SENTINEL = _kanso_safe_json._JSON_DEFAULT_SENTINEL
safe_json = _kanso_safe_json.safe_json
loads_json = _kanso_safe_json.loads_json


def safe_next(iterable, default=None):
    """Safe wrapper around next() that returns default on StopIteration."""
    try:
        return next(iterable)
    except StopIteration:
        return default


atomic_write_json = _kanso_vfs.atomic_write_json
atomic_write_text = _kanso_vfs.atomic_write_text
atomic_write_bytes = _kanso_vfs.atomic_write_bytes


def print(string, *args):
    for i in list(args):
        string = f'{string} {i}'
    textviewer_dialog('print', f'{string}')
    del args, string


def timeIt(func):
    # Thanks to 123Venom
    def wrap(*args, **kwargs):
        import time
        started_at = time.perf_counter()
        result = func(*args, **kwargs)
        log(f">> {__name__}.{func.__name__} <<: {time.perf_counter() - started_at}")
        return result

    return wrap


# Wire plugin host hooks into kanso_service.sync leaf so dynamic test patches on control.* stay transparent
_kanso_sync.configure_hooks(settings_host=sys.modules[__name__])
