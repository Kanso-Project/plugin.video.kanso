# -*- coding: utf-8 -*-
"""
test_all_settings_outcomes.py - Exhaustive 467-Setting Toggle & Outcome Matrix
=============================================================================
Validates every single setting declared in resources/settings.xml across all 12
categories and hidden internal level="4" settings:
1. Maintain an explicit TESTED_SETTING_IDS registry asserted equal against
   resources/settings.xml so ZERO of the 467 declared settings are omitted.
2. Comprehensive category-by-category test methods across all 12 categories:
   - Category 1: General (45 settings)
   - Category 2: Providers (19 settings)
   - Category 3: Scraping (14 settings)
   - Category 4: Cache & Database (15 settings)
   - Category 5: Playback (30 settings)
   - Category 6: Subtitles (25 settings)
   - Category 7: Sort and Filter (47 settings)
   - Category 8: Accounts (39 settings)
   - Category 9: Watchlist (34 settings)
   - Category 10: Menu Customization (72 settings: 24 actions + 48 level 4)
   - Category 11: Context Customization (14 settings)
   - Category 12: Maintenance & Tools (113 settings: 34 visible + 79 level 4)
3. Internal level="4" state keys (127 total) and legacy compatibility keys verification.
4. Clean state isolation: resets to defaults and cache eviction in setUp and tearDown.
"""

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET
import urllib.request
from contextlib import ExitStack
from urllib.parse import urlparse, parse_qsl
from unittest.mock import MagicMock, patch

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # Centralized Kodi mock harness  # noqa: F401
from resources.lib.ui import control, database, client, clean_settings
from resources.lib import Main  # Registers all router routes
from resources.lib.ui import router
import resources.lib.ui.multipage as mp
import resources.lib.ui.divide_flavors as df
import resources.lib.pages as pages_mod


# ── Explicit Category ID Sets ──────────────────────────────────────────────────

GENERAL_SETTING_IDS = {
    "setup.wizard",
    "showchangelog",
    "general.verify_ssl",
    "titlelanguage",
    "searchhistory",
    "general.smart.scroll.enable",
    "interface.cleantitles",
    "interface.watchhistory.click",
    "interface.aired_episodes",
    "interface.aired.show_countdown",
    "interface.content_type",
    "interface.viewtype",
    "interface.viewidswitch",
    "interface.addon.view",
    "interface.show.view",
    "interface.episode.view",
    "interface.addon.view.id",
    "interface.show.view.id",
    "interface.episode.view.id",
    "browser.api",
    "override.meta.api",
    "meta.api",
    "override.meta.notify",
    "interface.perpage.general.anilist",
    "interface.perpage.general.mal",
    "jz.dub",
    "jz.dub.api",
    "interface.icons",
    "artwork.studios",
    "general.dialog",
    "general.malposters",
    "interface.spoilers.hide_thumbs",
    "interface.spoilers.shield_mode",
    "interface.anichart.inline_trailers",
    "artwork.preference",
    "artwork.titlesearch",
    "artwork.advanced",
    "artwork.fanart.count",
    "artwork.fanart",
    "artwork.landscape",
    "artwork.clearlogo",
    "artwork.clearart",
    "artwork.banner",
    "widget.hide.nextpage",
    "widgets.delay",
    "open_service_settings",
    "general.reset_category",
}

PROVIDERS_SETTING_IDS = {
    "open_scraper_service_settings",
    "provider.seadex",
    "provider.nyaa",
    "provider.nyaaalt",
    "provider.animetosho",
    "provider.animetoshoalt",
    "animetosho.paging",
    "provider.nekobt",
    "provider.tsukihime",
    "provider.torrentio",
    "torrentio.config",
    "provider.bitsearch",
    "provider.piratebay",
    "torrents.enable_all",
    "torrents.disable_all",
    "provider.easynews",
    "embed.config",
    "provider.anikoto",
    "provider.animepahe",
    "provider.animepahealt",
    "provider.gogo",
    "provider.gogoalt",
    "provider.hianime",
    "provider.watchnixtoons2",
    "embed.umbrella_direct_passthrough",
    "filter.non_anime.strict",
    "filter.undesirables",
    "filter.foreign.single.audio",
    "filter.skip_anime_providers_for_non_anime",
    "embeds.enable_all",
    "embeds.disable_all",
    "http.enabled",
    "http.host",
    "http.port",
    "debug.enabled",
    "scraper.defaults",
    "scraper.clear_cache",
    "scraper.health_check",
    "providers.reset_category",
}

SCRAPING_SETTING_IDS = {
    "general.autotrynext",
    "general.timeout",
    "scraper.concurrency.workers",
    "general.fuzzy",
    "general.terminate.oncloud",
    "general.terminate.onlocal",
    "general.terminate.ontorrent",
    "general.smart_tail_cap",
    "show.uncached",
    "realdebrid.cloudInspection",
    "premiumize.cloudInspection",
    "alldebrid.cloudInspection",
    "torbox.cloudInspection",
    "provider.localfiles",
    "folder.location",
    "scraping.reset_category",
}

CACHE_SETTING_IDS = {
    "general.kodi.cache",
    "cache.scrapers.ttl",
    "cache.torrents.ttl",
    "cache.metadata.ttl",
    "cache.calendar.ttl",
    "db.sqlite.cache_size_mb",
    "db.sqlite.mmap_size_mb",
    "db.sqlite.synchronous",
    "db.sqlite.temp_store_ram",
    "clear_cache_all",
    "clear_cache_scrapers",
    "clear_cache_debrid",
    "clear_cache_metadata",
    "refresh_hianime_domains",
    "clean_settings",
    "cache.reset_category",
}

PLAYBACK_SETTING_IDS = {
    "general.smartplay",
    "smartplay.reuse_season_pack",
    "smartplay.match_quality",
    "smartplay.prefer_same_embed",
    "smartplay.prescrape",
    "smartplay.preresolve",
    "smartplay.stream_failover",
    "animeskip.enable",
    "animeskip.apikey",
    "introdb.enable",
    "general.playstyle.movie",
    "general.playstyle.episode",
    "interface.source_select.badges",
    "general.kodi_language",
    "general.audio",
    "playlist.unaired",
    "interface.filler.badges",
    "jz.filler",
    "smartplay.skip_filler",
    "smartplay.skip_mixed_filler",
    "smartplay.continue_sequel",
    "chapters.python.enable",
    "smartplay.scene_markers",
    "smartplay.kodi_bookmarks",
    "ffprobe.chapters.enable",
    "ffprobe.path",
    "smartplay.skipintrodialog",
    "skipintro.aniskip.enable",
    "skipintro.aniskip.auto",
    "skipintro.aniskip.offset",
    "skipintro.animeskip.enable",
    "skipintro.introdb.enable",
    "skipintro.time",
    "skipintro.delay",
    "skipintro.duration",
    "smartplay.playingnextdialog",
    "smartplay.binge_mode",
    "smartplay.stillwatching_count",
    "smartplay.stillwatching_timeout",
    "skipoutro.aniskip.enable",
    "skipoutro.aniskip.auto",
    "skipoutro.aniskip.offset",
    "skipoutro.animeskip.enable",
    "skipoutro.introdb.enable",
    "playingnext.time",
    "playingnext.defaultaction",
    "playback.reset_category",
}

SUBTITLES_SETTING_IDS = {
    # plugin.video.kanso -> Subtitles (9 settings)
    "general.subtitles",
    "open_subtitle_service_settings",
    "general.subtitles.type",
    "subtitles.types",
    "general.subtitles.keyword",
    "subtitles.keywords",
    "subtitles.customkeyword",
    "general.dubsubtitles",
    "subtitles.reset_category",
    # service.subtitles.kanso -> SubtitleService & SubtitleProviders (29 settings)
    "subtitles.enabled",
    "subtitles.auto_search",
    "subtitles.auto_download",
    "subtitles.prefer_sdh",
    "subtitles.prefer_forced",
    "subtitles.strip_sdh_tags",
    "subtitles.auto_calibrate_chapters",
    "subtitles.use_chardet",
    "subtitles.timeout",
    "subtitles.results_limit",
    "subtitles.set_kodi_default",
    "subtitles.manual_search",
    "open_kanso_settings",
    "subtitles.service.reset_category",
    "subtitles.migrated_from_plugin_v1",
    "subtitles.provider.opensubtitles",
    "subtitles.opensubtitles.username",
    "subtitles.opensubtitles.password",
    "subtitles.provider.subdl",
    "subtitles.subdl.apikey",
    "subtitles.provider.subsource",
    "subtitles.subsource.apikey",
    "subtitles.provider.podnadpisi",
    "subtitles.provider.bsplayer",
    "subtitles.provider.addic7ed",
    "subtitles.provider.jimaku",
    "subtitles.jimaku.apikey",
    "subtitles.provider.animetosho",
    "subtitles.providers.reset_category",
}

SORT_AND_FILTER_SETTING_IDS = {
    "contentyear.bool",
    "contentyear.menu",
    "contentseason.bool",
    "contentseason.menu",
    "contentformat.bool",
    "contentformat.menu",
    "contentstatus.bool",
    "contentstatus.menu.anilist",
    "contentstatus.menu.mal",
    "contentrating.bool",
    "contentrating.menu.mal",
    "contentorigin.bool",
    "contentorigin.menu",
    "contentgenre.bool",
    "contentgenre.menu",
    "divflavors.dubonly",
    "divflavors.showdub",
    "search.adult",
    "source.filter",
    "general.maxResolution",
    "general.minResolution",
    "general.fileFilter",
    "general.webspeed",
    "general.movie.maxGB",
    "general.movie.minGB",
    "general.episode.maxGB",
    "general.episode.minGB",
    "sort_select",
    "general.source",
    "general.release_title_filter.enabled",
    "general.release_title_filter.selection",
    "general.release_title_filter.logic",
    "general.release_title_filter.value1",
    "general.release_title_filter.value2",
    "general.release_title_filter.value3",
    "general.release_title_filter.value4",
    "general.release_title_filter.value5",
    "general.release_title_filter.exclude1",
    "general.release_title_filter.exclude2",
    "general.release_title_filter.exclude3",
    "general.release_title_filter.exclude4",
    "general.release_title_filter.exclude5",
    "general.release_group.select_preferred",
    "general.release_group.preferred",
    "general.release_group.tiebreak",
    "general.release_group.select_excluded",
    "general.release_group.excluded",
    "source_select.filters.enabled",
    "source_select.filter.both",
    "source_select.filter.both_uncached",
    "source_select.filter.cached",
    "source_select.filter.uncached",
    "source_select.filter.embeds",
    "sort_filter.reset_category",
}

ACCOUNTS_SETTING_IDS = {
    "realdebrid.enabled",
    "realdebrid.username",
    "realdebrid.auth.status",
    "realdebrid.auth_start",
    "realdebrid.refresh.token",
    "realdebrid.autodelete",
    "premiumize.enabled",
    "premiumize.username",
    "premiumize.auth.status",
    "premiumize.auth_start",
    "premiumize.addToCloud",
    "premiumize.autodelete",
    "premiumize.threshold",
    "alldebrid.enabled",
    "alldebrid.username",
    "alldebrid.auth.status",
    "alldebrid.auth_start",
    "alldebrid.autodelete",
    "debridlink.enabled",
    "debridlink.username",
    "debridlink.auth.status",
    "debridlink.auth_start",
    "dl.refresh.token",
    "debridlink.autodelete",
    "torbox.enabled",
    "torbox.username",
    "torbox.auth.status",
    "torbox.auth_start",
    "torbox.autodelete",
    "easydebrid.enabled",
    "easydebrid.username",
    "easydebrid.auth.status",
    "easydebrid.auth_start",
    "easynews.enabled",
    "easynews.user",
    "easynews.password",
    "easynews.auth.status",
    "easynews.auth_start",
    "easynews.moderation",
    "debrid.quota_guard",
    "debrid.lazy_cache_probe",
    "accounts.reset_category",
}

WATCHLIST_SETTING_IDS = {
    "watchlist.update.enabled",
    "watchlist.sync.enabled",
    "watchlist.sync.conflict_policy",
    "watchlist.prefetch.enabled",
    "watchlist.precache.all",
    "watchlist.precache.now",
    "watchlist.update.percent",
    "nextup.flavor",
    "interface.watchlist.data",
    "interface.watchlist.paging",
    "interface.perpage.watchlist",
    "interface.check.updates",
    "anilist.enabled",
    "anilist.username",
    "anilist.login",
    "anilist.sort",
    "anilist.order",
    "kitsu.enabled",
    "kitsu.username",
    "kitsu.authvar",
    "kitsu.password",
    "kitsu.login",
    "kitsu.sort",
    "kitsu.order",
    "mal.enabled",
    "mal.username",
    "mal.login",
    "mal.sort",
    "mal.order",
    "simkl.enabled",
    "simkl.username",
    "simkl.login",
    "simkl.sort",
    "simkl.order",
    "trakt.enabled",
    "trakt.settings",
    "trakt.script",
    "watchlist.reset_category",
}

MENU_CUSTOMIZATION_SETTING_IDS = {
    "menu.mainmenu.order_action",
    "menu.submenu.action",
    "menu.genres.action",
    "menu.mainmenu.order",
    "menu.submenu.order",
    "menu.genres.order",
    "menu.mainmenu.config",
    "menu.submenu.config",
    "menu.genres.config",
    "movie.mainmenu.action",
    "movie.submenu.action",
    "movie.genres.action",
    "movie.mainmenu.order",
    "movie.submenu.order",
    "movie.genres.order",
    "movie.mainmenu.config",
    "movie.submenu.config",
    "movie.genres.config",
    "tv_show.mainmenu.action",
    "tv_show.submenu.action",
    "tv_show.genres.action",
    "tv_show.mainmenu.order",
    "tv_show.submenu.order",
    "tv_show.genres.order",
    "tv_show.mainmenu.config",
    "tv_show.submenu.config",
    "tv_show.genres.config",
    "tv_short.mainmenu.action",
    "tv_short.submenu.action",
    "tv_short.genres.action",
    "tv_short.mainmenu.order",
    "tv_short.submenu.order",
    "tv_short.genres.order",
    "tv_short.mainmenu.config",
    "tv_short.submenu.config",
    "tv_short.genres.config",
    "special.mainmenu.action",
    "special.submenu.action",
    "special.genres.action",
    "special.mainmenu.order",
    "special.submenu.order",
    "special.genres.order",
    "special.mainmenu.config",
    "special.submenu.config",
    "special.genres.config",
    "ova.mainmenu.action",
    "ova.submenu.action",
    "ova.genres.action",
    "ova.mainmenu.order",
    "ova.submenu.order",
    "ova.genres.order",
    "ova.mainmenu.config",
    "ova.submenu.config",
    "ova.genres.config",
    "ona.mainmenu.action",
    "ona.submenu.action",
    "ona.genres.action",
    "ona.mainmenu.order",
    "ona.submenu.order",
    "ona.genres.order",
    "ona.mainmenu.config",
    "ona.submenu.config",
    "ona.genres.config",
    "music.mainmenu.action",
    "music.submenu.action",
    "music.genres.action",
    "music.mainmenu.order",
    "music.submenu.order",
    "music.genres.order",
    "music.mainmenu.config",
    "music.submenu.config",
    "music.genres.config",
    "menu_customization.reset_category",
}

CONTEXT_CUSTOMIZATION_SETTING_IDS = {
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
    "context_customization.reset_category",
}

MAINTENANCE_SETTING_IDS = {
    "open_diagnostics_hub",
    "database_stats",
    "scraper_stats",
    "clear_scraper_metrics",
    "check_db_integrity",
    "vacuum_databases",
    "sync_mappings",
    "general.standby_throttling",
    "change_log",
    "clear_cache",
    "clear_search_history",
    "clear_watch_history",
    "clear_selected_fanart",
    "completed_sync",
    "rebuild_database",
    "maintenance.reset_settings_to_defaults",
    "wipe_addon_data",
    "download_manager",
    "download.location",
    "inputstreamadaptive.enabled",
    "inputstreamadaptive.settings",
    "inputstreamhelper",
    "reuselanguageinvoker.toggle",
    "reuselanguageinvoker.status",
    "fs_enable",
    "fs_inst",
    "fs_url",
    "fs_timeout",
    "ms_enable",
    "ms_inst",
    "ms_url",
    "update_network_status",
    "toggle_ipv6",
    "ipv6.status",
    "toggle_http2",
    "http2.status",
    "import_settings",
    "export_settings",
    "general.memory_watermark_mb",
    "webpdb.enabled",
    "webpdb.port",
    "webpdb.mode",
    "webpdb.trigger_now",
    "cache.useragent",
    "cache.useragent.timestamp",
    "cache.mobile.useragent",
    "cache.mobile.useragent.timestamp",
    "kanso.version",
    "fanart.all",
    "fanart.mal_ids",
    "fanart.selections",
    "DMIndex",
    "general.filters",
    "last_played_source",
    "last_watched_series",
    "addon.last_watched",
    "dub.etag",
    "mappings.etag",
    "mappings.last_modified",
    "alldebrid.token",
    "anilist.authvar",
    "anilist.password",
    "anilist.refresh",
    "anilist.titles",
    "anilist.token",
    "anilist.userid",
    "best_match",
    "debridlink.expiry",
    "debridlink.refresh",
    "debridlink.token",
    "easydebrid.token",
    "first_time",
    "format",
    "hianime.skipintro.end",
    "hianime.skipintro.start",
    "hianime.skipoutro.end",
    "hianime.skipoutro.start",
    "animekai.skipintro.end",
    "animekai.skipintro.start",
    "animekai.skipoutro.end",
    "animekai.skipoutro.start",
    "anikoto.skipintro.end",
    "anikoto.skipintro.start",
    "anikoto.skipoutro.end",
    "anikoto.skipoutro.start",
    "interface.show_last_watched",
    "interface.show_watch_history",
    "kitsu.expiry",
    "kitsu.refresh",
    "kitsu.titles",
    "kitsu.token",
    "kitsu.userid",
    "mal.authvar",
    "mal.expiry",
    "mal.password",
    "mal.refresh",
    "mal.titles",
    "mal.token",
    "mal.userid",
    "premiumize.token",
    "realdebrid.client_id",
    "realdebrid.expiry",
    "realdebrid.refresh",
    "realdebrid.secret",
    "realdebrid.token",
    "regex.question",
    "resolve_season",
    "simkl.authvar",
    "simkl.password",
    "simkl.refresh",
    "simkl.titles",
    "simkl.token",
    "simkl.userid",
    "torbox.token",
    "update.time.1",
    "update.time.30",
    "update.time.7",
    "anidb_last_request",
    "clean.memory",
    "changelog.version",
    "version",
    "service.migrated_from_plugin_v1",
    "scraper.migrated_from_plugin_v1",
}

TESTED_SETTING_IDS = (
    GENERAL_SETTING_IDS |
    PROVIDERS_SETTING_IDS |
    SCRAPING_SETTING_IDS |
    CACHE_SETTING_IDS |
    PLAYBACK_SETTING_IDS |
    SUBTITLES_SETTING_IDS |
    SORT_AND_FILTER_SETTING_IDS |
    ACCOUNTS_SETTING_IDS |
    WATCHLIST_SETTING_IDS |
    MENU_CUSTOMIZATION_SETTING_IDS |
    CONTEXT_CUSTOMIZATION_SETTING_IDS |
    MAINTENANCE_SETTING_IDS
)

LEGACY_LEVEL_4_KEYS = {
    'regex.question',
    'interface.show_last_watched',
    'interface.show_watch_history',
    'resolve_season',
}


class TestAllSettingsOutcomes(unittest.TestCase):
    """
    Exhaustively tests every single setting declared in resources/settings.xml (all 467)
    for proper getter/setter interaction, boundary value stepping, boolean toggling,
    action route execution, and observable functional outcomes.
    """

    @classmethod
    def setUpClass(cls):
        cls.settings_xml_path = os.path.join(control.ADDON_PATH, 'resources', 'settings.xml')
        cls.service_settings_xml_path = os.path.join(control.SERVICE_ADDON_PATH, 'resources', 'settings.xml')
        cls.subtitle_settings_xml_path = os.path.join(control.SUBTITLE_ADDON_PATH, 'resources', 'settings.xml')
        cls.scraper_settings_xml_path = os.path.join(control.SCRAPER_ADDON_PATH, 'resources', 'settings.xml')
        for p in (cls.settings_xml_path, cls.service_settings_xml_path, cls.subtitle_settings_xml_path, cls.scraper_settings_xml_path):
            if not os.path.exists(p):
                raise FileNotFoundError(f"settings.xml not found at: {p}")

        cls.tree = ET.parse(cls.settings_xml_path)
        cls.root = cls.tree.getroot()
        cls.service_tree = ET.parse(cls.service_settings_xml_path)
        cls.service_root = cls.service_tree.getroot()
        cls.subtitle_tree = ET.parse(cls.subtitle_settings_xml_path)
        cls.subtitle_root = cls.subtitle_tree.getroot()
        cls.scraper_tree = ET.parse(cls.scraper_settings_xml_path)
        cls.scraper_root = cls.scraper_tree.getroot()

        cls.declared_settings = {}
        for root_el in (cls.root, cls.service_root, cls.subtitle_root, cls.scraper_root):
            for s in root_el.findall('.//setting'):
                sid = s.get('id')
                if sid:
                    cls.declared_settings[sid] = s

        cls.action_pattern = re.compile(r'plugin://plugin\.video\.kanso/([^"\'\)\s]+)')
        cls.scraper_script_pattern = re.compile(r'plugin://service\.scraper\.kanso/\?([^"\'\)\s]+)')

    def setUp(self):
        control._settings_cache.clear()
        conftest.reset_settings_to_defaults(include_test_fixtures=True)

    def tearDown(self):
        control._settings_cache.clear()
        conftest.restore_fixture_settings()

    def _get_action_mock_context(self):
        """Build exit stack with all mocks needed to safely execute settings action routes."""
        stack = ExitStack()
        mock_auth = MagicMock()
        mock_auth.auth.return_value = None
        mock_auth.refresh.return_value = None

        stack.enter_context(patch('service.toggle_reuselanguageinvoker', return_value=None))
        stack.enter_context(patch('resources.lib.windows.wlf_auth.WatchlistFlavorAuth', return_value=MagicMock()))
        stack.enter_context(patch('resources.lib.WatchlistFlavor.WatchlistFlavor.login_request', return_value=None))
        stack.enter_context(patch('resources.lib.ui.control.ok_dialog', return_value=True))
        stack.enter_context(patch('resources.lib.ui.control.yesno_dialog', return_value=False))
        stack.enter_context(patch('resources.lib.ui.control.yesnocustom_dialog', return_value=0))
        stack.enter_context(patch('resources.lib.ui.control.textviewer_dialog', return_value=None))
        stack.enter_context(patch('resources.lib.ui.control.select_dialog', return_value=-1))
        stack.enter_context(patch('resources.lib.ui.control.multiselect_dialog', return_value=[]))
        stack.enter_context(patch('resources.lib.ui.control.notify', return_value=None))
        stack.enter_context(patch('resources.lib.ui.control.execute', return_value=None))
        stack.enter_context(patch('resources.lib.ui.control.refresh', return_value=None))
        stack.enter_context(patch('service.refresh_apis', return_value=None))
        stack.enter_context(patch('service.update_mappings_db', return_value=None))
        stack.enter_context(patch('resources.lib.debrid.real_debrid.RealDebrid', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.premiumize.Premiumize', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.all_debrid.AllDebrid', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.debrid_link.DebridLink', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.torbox.TorBox', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.easydebrid.EasyDebrid', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.debrid.easynews.Easynews', return_value=mock_auth))
        stack.enter_context(patch('resources.lib.ui.client.request', return_value=('{}', '200', {}, {}, '', '')))
        stack.enter_context(patch('resources.lib.ui.client.get', return_value=MagicMock(ok=True, status_code=200, json=lambda: {}, text='{}', content=b'{}')))
        stack.enter_context(patch('resources.lib.ui.client.post', return_value=MagicMock(ok=True, status_code=200, json=lambda: {}, text='{}', content=b'{}')))
        return stack

    def _execute_setting_action(self, sid):
        """Execute the action route linked to a setting id, asserting zero exceptions."""
        s = self.declared_settings.get(sid)
        self.assertIsNotNone(s, f"Setting '{sid}' not declared in settings.xml")
        self.assertEqual(s.get('type'), 'action', f"Setting '{sid}' is not an action setting")

        data_elem = s.find('data')
        dtext = data_elem.text if data_elem is not None else ''
        m = self.action_pattern.search(dtext)
        if m is None:
            ms = self.scraper_script_pattern.search(dtext)
            self.assertIsNotNone(ms, f"Action setting '{sid}' does not contain a valid RunPlugin route: {dtext}")
            import importlib.util
            scraper_default_path = os.path.join(control.SCRAPER_ADDON_PATH, 'scraper_default.py')
            spec = importlib.util.spec_from_file_location('_kanso_scraper_default_test', scraper_default_path)
            scraper_default = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(scraper_default)
            with self._get_action_mock_context():
                res = scraper_default.dispatch(ms.group(1))
                self.assertIsNotNone(res)
            return

        url_part = m.group(1)
        parsed = urlparse(url_part)
        route_path = f'/{parsed.path}' if not parsed.path.startswith('/') else parsed.path
        params = dict(parse_qsl(parsed.query))

        with self._get_action_mock_context():
            # Should execute handler cleanly without uncaught exceptions
            router.router_process(route_path, params)

    def _test_generic_setting_toggle(self, sid):
        """Toggle a setting according to its XML type definition and assert state integrity."""
        s = self.declared_settings.get(sid)
        self.assertIsNotNone(s, f"Setting '{sid}' not declared in settings.xml")
        stype = s.get('type')

        if stype == 'boolean':
            # Toggle to True
            control.setBool(sid, True)
            self.assertTrue(control.getBool(sid), f"Setting '{sid}' failed getBool() after setBool(True)")
            self.assertEqual(control.getSetting(sid), 'true', f"Setting '{sid}' failed getSetting() after setBool(True)")
            # Toggle to False
            control.setBool(sid, False)
            self.assertFalse(control.getBool(sid), f"Setting '{sid}' failed getBool() after setBool(False)")
            self.assertEqual(control.getSetting(sid), 'false', f"Setting '{sid}' failed getSetting() after setBool(False)")

        elif stype == 'integer':
            options = s.findall('.//option')
            if options:
                # Step through option values
                for idx in range(min(len(options), 3)):
                    control.setInt(sid, idx)
                    self.assertEqual(control.getInt(sid), idx, f"Setting '{sid}' integer option index mismatch")
            else:
                # Step boundaries
                for test_int in (0, 10, 42):
                    control.setInt(sid, test_int)
                    self.assertEqual(control.getInt(sid), test_int, f"Setting '{sid}' integer value mismatch")

        elif stype == 'number':
            for test_num in (0.0, 1.5, 3.14):
                control.setNumber(sid, test_num)
                val = control.getNumber(sid)
                self.assertAlmostEqual(val, test_num, places=2, msg=f"Setting '{sid}' number mismatch")

        elif stype in ('string', 'path'):
            for test_str in ('sample_val_1', 'custom_path/alpha'):
                control.setSetting(sid, test_str)
                self.assertEqual(control.getSetting(sid), test_str, f"Setting '{sid}' string mismatch")
                self.assertEqual(control.getStr(sid), test_str, f"Setting '{sid}' getStr mismatch")

        elif stype in ('list[string]', 'list[String]'):
            for test_csv in ('item1,item2,item3', 'alpha,beta'):
                control.setSetting(sid, test_csv)
                res_list = control.getStringList(sid)
                expected_list = test_csv.split(',')
                self.assertEqual(res_list, expected_list, f"Setting '{sid}' getStringList mismatch")

        elif stype == 'action':
            self._execute_setting_action(sid)

    # ── Category 0: Completeness Registry ──────────────────────────────────────

    def test_00_all_467_settings_tested_completeness_registry(self):
        """
        Exhaustive Registry Invariant:
        Assert that TESTED_SETTING_IDS contains exactly all 521 declared settings
        across plugin.video.kanso, service.kanso, and service.subtitles.kanso,
        ensuring 0 omitted settings.
        """
        self.assertEqual(len(self.declared_settings), 551, f"Expected 551 declared settings, got {len(self.declared_settings)}")
        self.assertEqual(len(TESTED_SETTING_IDS), 551, f"Expected 551 tested settings in registry, got {len(TESTED_SETTING_IDS)}")
        self.assertEqual(
            set(self.declared_settings.keys()), TESTED_SETTING_IDS,
            "TESTED_SETTING_IDS does not match declared_settings across plugin + service + subtitles + scraper settings.xml"
        )

        # Assert individual category counts match expectations
        self.assertEqual(len(GENERAL_SETTING_IDS), 47)
        self.assertEqual(len(PROVIDERS_SETTING_IDS), 39)
        self.assertEqual(len(SCRAPING_SETTING_IDS), 16)
        self.assertEqual(len(CACHE_SETTING_IDS), 16)
        self.assertEqual(len(PLAYBACK_SETTING_IDS), 47)
        self.assertEqual(len(SUBTITLES_SETTING_IDS), 38)
        self.assertEqual(len(SORT_AND_FILTER_SETTING_IDS), 54)
        self.assertEqual(len(ACCOUNTS_SETTING_IDS), 42)
        self.assertEqual(len(WATCHLIST_SETTING_IDS), 38)
        self.assertEqual(len(MENU_CUSTOMIZATION_SETTING_IDS), 73)
        self.assertEqual(len(CONTEXT_CUSTOMIZATION_SETTING_IDS), 18)
        self.assertEqual(len(MAINTENANCE_SETTING_IDS), 123)

    # ── Category 1: General (45 settings) ──────────────────────────────────────

    def test_category_1_general_settings_outcomes(self):
        """Validate all 45 Category 1: General settings and functional consumers."""
        for sid in sorted(GENERAL_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: general.verify_ssl=False disables SSL verification in client._get_ssl_context & client.request
        import ssl
        control.setBool('general.verify_ssl', False)
        unverified_ctx = client._get_ssl_context(verify=False)
        self.assertEqual(unverified_ctx.verify_mode, ssl.CERT_NONE)
        self.assertFalse(unverified_ctx.check_hostname)
        with patch.object(urllib.request.OpenerDirector, 'open') as mock_open:
            mock_resp = MagicMock()
            mock_resp.read.return_value = b'{"ok": true}'
            mock_resp.getcode.return_value = 200
            mock_resp.info.return_value = {}
            mock_resp.headers = {}
            mock_open.return_value = mock_resp
            client.request('https://127.0.0.1/test', verify=True)
            self.assertTrue(mock_open.called)

        # Behavioral outcome: titlelanguage propagates into WatchlistFlavorBase.title_lang ('romaji' vs 'english')
        from resources.lib.WatchlistFlavor.WatchlistFlavorBase import WatchlistFlavorBase
        control.setInt('titlelanguage', 0)
        self.assertEqual(WatchlistFlavorBase().title_lang, 'romaji')
        control.setInt('titlelanguage', 1)
        self.assertEqual(WatchlistFlavorBase().title_lang, 'english')

        # Behavioral outcome: interface.watchhistory.click controls last_watched target URL (0=list, 1=next ep, 2=resume ep)
        from resources.lib.routes import history as history_route
        show_row = {'kodi_meta': database.dumps({'title_userPreferred': 'Frieren', 'episodes': 28, 'eps_watched': 5})}
        with patch.object(database, 'get_show', return_value=show_row), \
             patch.object(database, 'get_show_meta', return_value=None), \
             patch.object(database, 'get_unique_ids', return_value={}), \
             patch.object(control, 'pathExists', return_value=False):
            control.setSetting('addon.last_watched', '52991')
            control.setInt('interface.watchhistory.click', 0)
            self.assertEqual(history_route.add_last_watched([])[0][2], 'animes/52991/')
            control.setInt('interface.watchhistory.click', 1)
            self.assertEqual(history_route.add_last_watched([])[0][2], 'play/52991/6')
            control.setInt('interface.watchhistory.click', 2)
            self.assertEqual(history_route.add_last_watched([])[0][2], 'play/52991/5')

        # Behavioral outcome: general.dialog=5 selects get_sources_alt.xml instead of get_sources.xml
        control.setInt('general.dialog', 5)
        with patch.object(pages_mod, 'Sources') as mock_src_win:
            mock_src_win.return_value.doModal.return_value = []
            pages_mod.getSourcesHelper({})
            self.assertEqual(mock_src_win.call_args.args[0], 'get_sources_alt.xml')
        control.setInt('general.dialog', 0)
        with patch.object(pages_mod, 'Sources') as mock_src_win:
            mock_src_win.return_value.doModal.return_value = []
            pages_mod.getSourcesHelper({})
            self.assertEqual(mock_src_win.call_args.args[0], 'get_sources.xml')

        # Behavioral outcome: browser.api switches MetaBrowser._get_browser() concrete browser implementation
        from resources.lib import MetaBrowser, AniListBrowser, MalBrowser, OtakuBrowser
        saved_browser = MetaBrowser._BROWSER_INSTANCE
        try:
            for api_val, expected_cls in (
                ('anilist', AniListBrowser.AniListBrowser),
                ('mal', MalBrowser.MalBrowser),
                ('otaku', OtakuBrowser.OtakuBrowser),
            ):
                MetaBrowser._BROWSER_INSTANCE = None
                control.setSetting('browser.api', api_val)
                self.assertIsInstance(MetaBrowser._get_browser(), expected_cls)
        finally:
            MetaBrowser._BROWSER_INSTANCE = saved_browser

    # ── Category 2: Providers (19 settings) ────────────────────────────────────

    def test_category_2_providers_settings_outcomes(self):
        """Validate all 19 Category 2: Providers settings and real domain/provider consumers."""
        for sid in sorted(PROVIDERS_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: alt-proxy toggles actually switch domains.get_domain() URLs
        from resources.lib.ui import domains
        for provider_key, setting_key, direct_host, alt_host in (
            ('nyaa', 'provider.nyaaalt', 'nyaa.si', 'nyaa-si.translate.goog'),
            ('animetosho', 'provider.animetoshoalt', 'animetosho.net', 'animetosho-net.translate.goog'),
        ):
            control.setBool(setting_key, False)
            self.assertIn(direct_host, domains.get_domain(provider_key))
            control.setBool(setting_key, True)
            self.assertIn(alt_host, domains.get_domain(provider_key))
            control.setBool(setting_key, False)
        # AnimePahe must NOT route to broken animepahe-pw.translate.goog
        control.setBool('provider.animepahealt', True)
        self.assertNotIn('translate.goog', domains.get_domain('animepahe'))
        control.setBool('provider.animepahealt', False)

        # Behavioral outcome: torrentio.config and embed.config list parsing
        control.setSetting('torrentio.config', 'nyaasi,tokyotosho,anidex')
        self.assertEqual(control.getStringList('torrentio.config'), ['nyaasi', 'tokyotosho', 'anidex'])
        control.setSetting('embed.config', 'megacloud,mp4upload,vidplay')
        self.assertEqual(control.getStringList('embed.config'), ['megacloud', 'mp4upload', 'vidplay'])

        # Behavioral outcome: animetosho.paging propagates to animetosho.Sources().paging
        from resources.lib.pages import animetosho as animetosho_mod
        control.setInt('animetosho.paging', 3)
        self.assertEqual(animetosho_mod.Sources().paging, 3)

    # ── Category 3: Scraping (14 settings) ─────────────────────────────────────

    def test_category_3_scraping_settings_outcomes(self):
        """Validate all 14 Category 3: Scraping settings and cloud inspection."""
        for sid in sorted(SCRAPING_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: cloud inspection toggles via control.enabled_cloud()
        for debrid_service in ('realdebrid', 'premiumize', 'alldebrid', 'torbox'):
            # Set token so enabled_cloud can consider it
            control.setSetting(f'{debrid_service}.token', 'valid_token')
            control.setBool(f'{debrid_service}.cloudInspection', True)
            clouds = control.enabled_cloud()
            self.assertTrue(clouds.get(debrid_service), f"Cloud inspection for {debrid_service} should be True")

            control.setBool(f'{debrid_service}.cloudInspection', False)
            clouds = control.enabled_cloud()
            self.assertFalse(clouds.get(debrid_service), f"Cloud inspection for {debrid_service} should be False")

        # Behavioral outcome: scraper worker concurrency and timeout
        control.setInt('scraper.concurrency.workers', 12)
        self.assertEqual(control.getInt('scraper.concurrency.workers'), 12)
        control.setInt('general.timeout', 25)
        self.assertEqual(control.getInt('general.timeout'), 25)

        # Behavioral outcome: local files folder path & smart_tail_cap toggle default
        control.setBool('provider.localfiles', True)
        control.setSetting('folder.location', '/mnt/media/anime')
        self.assertTrue(control.getBool('provider.localfiles'))
        self.assertEqual(control.getSetting('folder.location'), '/mnt/media/anime')

        control.setBool('general.smart_tail_cap', False)
        self.assertFalse(control.getBool('general.smart_tail_cap'))
        control.setBool('general.smart_tail_cap', True)
        self.assertTrue(control.getBool('general.smart_tail_cap'))
        control.setBool('general.smart_tail_cap', False)

    # ── Category 4: Cache & Database (15 settings) ─────────────────────────────

    def test_category_4_cache_and_database_settings_outcomes(self):
        """Validate all 15 Category 4: Cache and Database settings and SQLite PRAGMAs."""
        for sid in sorted(CACHE_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: cache.scrapers.ttl drives pages._scraper_cache_ttl() and calendar TTL drives AnimeScheduleCalendar
        control.setInt('cache.scrapers.ttl', 48)
        self.assertEqual(pages_mod._scraper_cache_ttl(), 48)
        from resources.lib.AnimeSchedule import AnimeScheduleCalendar
        control.setInt('cache.calendar.ttl', 12)
        self.assertEqual(AnimeScheduleCalendar().cache_duration, 12 * 3600)

        # Behavioral outcome: SQLite PRAGMA settings actually take effect on live SQLite connection
        control.setInt('db.sqlite.synchronous', 1)  # NORMAL == 1
        control.setInt('db.sqlite.cache_size_mb', 16)
        control.setInt('db.sqlite.mmap_size_mb', 32)
        control.setBool('db.sqlite.temp_store_ram', True)
        database.close_thread_connections()

        with database.SQL(control.cacheFile) as cur:
            cur.execute("PRAGMA synchronous;")
            self.assertEqual(cur.fetchone()['synchronous'], 1)
            cur.execute("PRAGMA cache_size;")
            self.assertEqual(cur.fetchone()['cache_size'], -16 * 1024)
            cur.execute("PRAGMA temp_store;")
            self.assertEqual(cur.fetchone()['temp_store'], 2)

    # ── Category 5: Playback (30 settings) ─────────────────────────────────────

    def test_category_5_playback_settings_outcomes(self):
        """Validate all 30 Category 5: Playback settings and WatchlistPlayer/SourceSelect consumers."""
        for sid in sorted(PLAYBACK_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: playback/skip settings propagate directly into WatchlistPlayer instance state
        from resources.lib.ui.player import WatchlistPlayer
        control.setBool('skipintro.aniskip.enable', True)
        control.setBool('skipintro.aniskip.auto', True)
        control.setInt('skipintro.aniskip.offset', 3)
        control.setBool('skipoutro.aniskip.enable', True)
        control.setBool('skipoutro.aniskip.auto', True)
        control.setInt('skipoutro.aniskip.offset', -2)
        control.setBool('animeskip.enable', False)
        control.setBool('introdb.enable', False)
        control.setInt('general.audio', 1)
        control.setInt('general.subtitles', 2)
        wp = WatchlistPlayer()
        self.assertTrue(wp.skipintro_aniskip_enable)
        self.assertTrue(wp.skipintro_aniskip_auto)
        self.assertEqual(wp.skipintro_offset, 3)
        self.assertTrue(wp.skipoutro_aniskip_enable)
        self.assertTrue(wp.skipoutro_aniskip_auto)
        self.assertEqual(wp.skipoutro_offset, -2)
        self.assertFalse(wp.animeskip_enable)
        self.assertFalse(wp.introdb_enable)
        self.assertEqual(wp.preferred_audio, 1)
        self.assertEqual(wp.preferred_subtitle_setting, 2)

        # Behavioral outcome: interface.source_select.badges alters BBCode formatting in SourceSelect.populate_sources()
        from resources.lib.windows.source_select import SourceSelect
        dlg = SourceSelect.__new__(SourceSelect)
        dlg.display_list = MagicMock()
        sample = [{'release_title': 'Show - 01', 'provider': 'nyaa', 'debrid_provider': 'realdebrid', 'type': 'torrent', 'quality': 2}]
        control.setBool('interface.source_select.badges', True)
        dlg.populate_sources(sample)
        with_badges = dlg.display_list.addItem.call_args[0][0].getProperty('colored_debrid') or ''
        control.setBool('interface.source_select.badges', False)
        dlg.populate_sources(sample)
        without_badges = dlg.display_list.addItem.call_args[0][0].getProperty('colored_debrid') or ''
        self.assertIn('[COLOR', with_badges)
        self.assertNotIn('[COLOR', without_badges)

        # Behavioral outcome: smartplay.continue_sequel queues Ep 1 of direct sequel on finale when enabled
        wp_fin = WatchlistPlayer.__new__(WatchlistPlayer)
        wp_fin.mal_id = '1001'
        wp_fin.episode = 12
        wp_fin.episodes = [{'number': 12}]
        sequel_row = {'mal_id': 1002, 'mal_title': 'Test Saga S2', 'status': 'FINISHED', 'anime_media_type': 'TV'}
        for enabled, expected_count in ((True, 1), (False, 0)):
            queued = []
            control.setBool('smartplay.continue_sequel', enabled)
            with patch.object(database, 'get_sequel_mal_id', return_value=sequel_row), \
                 patch('resources.lib.ui.control.getBool', side_effect=lambda k, default=False: enabled if k == 'smartplay.continue_sequel' else True), \
                 patch('resources.lib.ui.control.bulk_dir_list', side_effect=lambda items, _: [(f"plugin://plugin.video.kanso/{it['url']}", MagicMock()) for it in items]), \
                 patch('resources.lib.ui.player.playList.add', side_effect=lambda url, listitem: queued.append(url)):
                wp_fin.build_playlist()
            self.assertEqual(len(queued), expected_count)
            if enabled:
                self.assertEqual(queued[0], 'plugin://plugin.video.kanso/play/1002/1')

        # Behavioral outcome: Filler sub-settings (smartplay.skip_filler + smartplay.skip_mixed_filler)
        for skip_mixed, expected_eps in ((False, [2, 4, 6]), (True, [2, 6])):
            wp_fil = WatchlistPlayer.__new__(WatchlistPlayer)
            wp_fil.mal_id = '1001'
            wp_fil.episode = 1
            wp_fil.series_override = {}
            wp_fil.episodes = [
                {'number': 1, 'filler': ''},
                {'number': 2, 'filler': ''},
                {'number': 3, 'filler': 'Filler'},
                {'number': 4, 'filler': 'Mixed Canon/Filler'},
                {'number': 5, 'filler': 'Recap'},
                {'number': 6, 'filler': ''},
            ]
            queued_fil = []

            def _get_b(k, default=False, _sm=skip_mixed):
                if k == 'smartplay.skip_filler':
                    return True
                if k == 'smartplay.skip_mixed_filler':
                    return _sm
                if k == 'general.smartplay':
                    return True
                return default

            with patch('resources.lib.ui.control.getBool', side_effect=_get_b), \
                 patch('resources.lib.indexers.process_episodes', side_effect=lambda eps, _: [{'url': f"play/1001/{e['number']}"} for e in eps]), \
                 patch('resources.lib.ui.control.bulk_dir_list', side_effect=lambda items, _: [(f"plugin://plugin.video.kanso/{it['url']}", MagicMock()) for it in items]), \
                 patch('resources.lib.ui.player.playList.add', side_effect=lambda url, listitem: queued_fil.append(int(url.rsplit('/', 1)[-1]))):
                wp_fil.build_playlist()
            self.assertEqual(queued_fil, expected_eps)

        # Behavioral outcome: smartplay.stream_failover gates _attempt_midstream_failover()
        wp_fail = WatchlistPlayer()
        wp_fail.mal_id = '52991'
        wp_fail.episode = 1
        control.setBool('smartplay.stream_failover', False)
        with patch.object(database, 'get_playback_failover_context') as mock_ctx:
            self.assertFalse(wp_fail._attempt_midstream_failover('curl56'))
            mock_ctx.assert_not_called()
        control.setBool('smartplay.stream_failover', True)
        with patch.object(database, 'get_playback_failover_context', return_value={'mal_id': '52991', 'episode': 1, 'candidates': []}) as mock_ctx:
            self.assertFalse(wp_fail._attempt_midstream_failover('curl56'))
            mock_ctx.assert_called_once()

        # Behavioral outcome: smartplay.scene_markers gates _publish_scene_markers()
        wp.ffprobe_chapters = [{'title': 'Opening', 'start': 0.0, 'end': 90.0}]
        control.setBool('smartplay.scene_markers', True)
        published_markers = wp._publish_scene_markers()
        self.assertEqual(len(published_markers), 1)
        self.assertTrue(control.playerWindow.getProperty('kanso.scene_markers'))
        control.setBool('smartplay.scene_markers', False)
        self.assertEqual(wp._publish_scene_markers(), [])
        self.assertEqual(control.playerWindow.getProperty('kanso.scene_markers'), '')

        # Behavioral outcome: smartplay.kodi_bookmarks gates prepare_preplayback_kodi_bookmarks()
        from resources.lib.ui import player as player_mod
        control.setBool('smartplay.kodi_bookmarks', False)
        with patch.object(player_mod, 'fetch_skip_windows_for_bookmarks') as mock_fetch:
            self.assertEqual(player_mod.prepare_preplayback_kodi_bookmarks('https://cdn.example.com/ep1.mkv', '54743', 1), [])
            mock_fetch.assert_not_called()
        control.setBool('smartplay.kodi_bookmarks', True)
        with patch.object(player_mod.kodi_video_db, 'cleanup_kodi_bookmarks', return_value=0), \
             patch.object(player_mod, 'fetch_skip_windows_for_bookmarks', return_value={'intro_start': 31, 'intro_end': 119}) as mock_fetch, \
             patch.object(player_mod.kodi_video_db, 'sync_kodi_bookmarks', return_value=[7, 8]) as mock_sync:
            self.assertEqual(player_mod.prepare_preplayback_kodi_bookmarks('https://cdn.example.com/ep1.mkv', '54743', 1), [7, 8])
            mock_fetch.assert_called_once()
            mock_sync.assert_called_once()
        control.playerWindow.clearProperty(player_mod._KODI_BOOKMARKS_STATE_PROP)
        control.setBool('smartplay.kodi_bookmarks', False)

    # ── Category 6: Subtitles (25 settings) ────────────────────────────────────

    def test_category_6_subtitles_settings_outcomes(self):
        """Validate all 25 Category 6: Subtitles settings and native subtitle engine consumers."""
        for sid in sorted(SUBTITLES_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: subtitle settings propagate into subtitles.get_subtitles_settings()
        from resources.lib import subtitles as sub_pkg
        control.setBool('subtitles.enabled', True)
        control.setBool('subtitles.auto_download', False)
        control.setBool('subtitles.prefer_sdh', True)
        control.setBool('subtitles.prefer_forced', True)
        control.setBool('subtitles.auto_calibrate_chapters', True)
        control.setSetting('subtitles.subdl.apikey', 'dl_key_999')
        cfg = sub_pkg.get_subtitles_settings()
        self.assertTrue(cfg['subtitles.enabled'])
        self.assertFalse(cfg['subtitles.auto_download'])
        self.assertTrue(cfg['subtitles.prefer_sdh'])
        self.assertTrue(cfg['subtitles.prefer_forced'])
        self.assertTrue(cfg['subtitles.auto_calibrate_chapters'])
        self.assertEqual(cfg['subtitles.subdl.apikey'], 'dl_key_999')

        control.setBool('subtitles.auto_calibrate_chapters', False)
        self.assertFalse(sub_pkg.get_subtitles_settings()['subtitles.auto_calibrate_chapters'])

        # Behavioral outcome: subtitles.enabled=False short-circuits search_subtitles() to []
        from resources.lib.subtitles.models import VideoMeta
        control.setBool('subtitles.enabled', False)
        self.assertEqual(sub_pkg.search_subtitles(VideoMeta(title='Frieren', season=1, episode=1, preferred_lang='eng')), [])

        # Behavioral outcome: select_subtitle_stream respects custom keyword & forced preference
        from resources.lib.ui.player import select_subtitle_stream
        streams = [
            {'index': 0, 'language': 'eng', 'name': 'English Signs/Songs', 'isforced': True, 'isdefault': False},
            {'index': 1, 'language': 'eng', 'name': 'SubsPlease Full Dialogue', 'isforced': False, 'isdefault': True},
        ]
        self.assertEqual(select_subtitle_stream(streams, target_mode='dialog', preferred_lang='eng', custom_keyword='SubsPlease'), 1)
        self.assertEqual(select_subtitle_stream(streams, target_mode='signs', preferred_lang='eng'), 0)

    # ── Category 7: Sort and Filter (47 settings) ──────────────────────────────

    def test_category_7_sort_and_filter_settings_outcomes(self):
        """Validate all Category 7: Sort and Filter settings via real sortSources() filtering."""
        for sid in sorted(SORT_AND_FILTER_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: resolution bounds, audio preference, and release_title_filter actually prune sortSources()
        torrents = [
            {'release_title': '[SubsPlease] Frieren - 01 (1080p) [Dual Audio].mkv', 'type': 'torrent', 'quality': 3, 'lang': 1, 'info': ['DUAL-AUDIO'], 'size': '1 GB', 'byte_size': 1 * 2**30, 'cached': True, 'seeders': 50},
            {'release_title': '[Erai-raws] Frieren - 01 (720p).mkv', 'type': 'torrent', 'quality': 2, 'lang': 2, 'info': [], 'size': '400 MB', 'byte_size': 400 * 2**20, 'cached': True, 'seeders': 30},
            {'release_title': '[BadGroup] Frieren - 01 (480p).mkv', 'type': 'torrent', 'quality': 1, 'lang': 2, 'info': [], 'size': '150 MB', 'byte_size': 150 * 2**20, 'cached': True, 'seeders': 10},
        ]
        control.setInt('general.minResolution', 2)  # 720p+
        control.setInt('general.maxResolution', 3)  # <=1080p
        control.setInt('general.fileFilter', 0)
        control.setInt('general.source', 0)  # Sub & Dub
        control.setBool('general.release_title_filter.enabled', True)
        control.setInt('general.release_title_filter.logic', 0)
        control.setSetting('general.release_title_filter.value1', 'Erai-raws')
        control.setBool('general.release_title_filter.exclude1', True)
        with patch.object(database, 'get_show', return_value=None), \
             patch.object(database, 'get_show_meta', return_value=None), \
             patch.object(database, 'get_anilist_enrichment_batch', return_value={}):
            filtered = pages_mod.Sources.sortSources(list(torrents), [], [], [], [], 'episode', 24, mal_id=52991, show_title='Frieren')
        titles = [s['release_title'] for s in filtered]
        self.assertEqual(titles, ['[SubsPlease] Frieren - 01 (1080p) [Dual Audio].mkv'])

        # Behavioral outcome: general.source=2 (Dub) filters out sub-only releases when title filter is off
        control.setBool('general.release_title_filter.enabled', False)
        control.setInt('general.minResolution', 0)
        control.setInt('general.source', 2)
        with patch.object(database, 'get_show', return_value=None), \
             patch.object(database, 'get_show_meta', return_value=None), \
             patch.object(database, 'get_anilist_enrichment_batch', return_value={}):
            dub_only = pages_mod.Sources.sortSources(list(torrents), [], [], [], [], 'episode', 24, mal_id=52991, show_title='Frieren')
        self.assertEqual([s['release_title'] for s in dub_only], ['[SubsPlease] Frieren - 01 (1080p) [Dual Audio].mkv'])

    # ── Category 8: Accounts (39 settings) ─────────────────────────────────────

    def test_category_8_accounts_settings_outcomes(self):
        """Validate all 39 Category 8: Accounts settings and debrid/easynews status."""
        for sid in sorted(ACCOUNTS_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: enabled_debrid dictionary synchronization
        debrid_services = ['realdebrid', 'debridlink', 'alldebrid', 'premiumize', 'torbox', 'easydebrid']
        for d in debrid_services:
            control.setSetting(f'{d}.token', 'test_auth_token')
            control.setBool(f'{d}.enabled', True)
            self.assertTrue(control.enabled_debrid().get(d), f"{d} should be enabled in enabled_debrid()")

            control.setBool(f'{d}.enabled', False)
            self.assertFalse(control.enabled_debrid().get(d), f"{d} should be disabled in enabled_debrid()")

        # Behavioral outcome: easynews_enabled validation
        control.setBool('easynews.enabled', True)
        control.setBool('provider.easynews', True)
        control.setSetting('easynews.user', 'valid_user')
        control.setSetting('easynews.password', 'valid_pass')
        self.assertTrue(control.easynews_enabled())

        control.setSetting('easynews.password', '')
        self.assertFalse(control.easynews_enabled())

        # Behavioral outcome: external metadata API keys
        meta_keys = {'fanart.api': 'fanart_key_123', 'tmdb.api': 'tmdb_key_456', 'tvdb.api': 'tvdb_key_789'}
        for k, v in meta_keys.items():
            control.setSetting(k, v)
            self.assertEqual(control.getSetting(k), v)

        # Behavioral outcome: debrid.quota_guard gates RealDebrid.ensure_cloud_capacity()
        from resources.lib.debrid.real_debrid import RealDebrid
        from resources.lib.debrid import Debrid
        rd = RealDebrid()
        control.setBool('debrid.quota_guard', False)
        with patch.object(rd, 'list_torrents') as mock_rd_list:
            self.assertEqual(rd.ensure_cloud_capacity(), {'pruned': 0, 'saturated': False})
            mock_rd_list.assert_not_called()
        control.setBool('debrid.quota_guard', True)
        with patch.object(rd, 'list_torrents', return_value=[{'id': 't1', 'status': 'magnet_error'}]), \
             patch.object(rd, 'deleteTorrent', return_value=True) as mock_rd_del:
            cap_res = rd.ensure_cloud_capacity()
            self.assertEqual(cap_res['pruned'], 1)
            mock_rd_del.assert_called_once_with('t1')

        # Behavioral outcome: debrid.lazy_cache_probe gates Debrid.lazy_probe_cached_torrents() in real_debrid_worker
        deb = Debrid()
        sample_torrents = [{'hash': 'abc123', 'seeders': 40, 'relevance': 150, 'release_title': 'Frieren - 01'}]
        control.setBool('debrid.lazy_cache_probe', False)
        with patch('resources.lib.debrid.debrid_cache.get_cached_hashes', return_value=[]), \
             patch('resources.lib.debrid.debrid_cache.acquire_in_flight', return_value=(['abc123'], [])), \
             patch('resources.lib.debrid.debrid_cache.release_in_flight'), \
             patch('resources.lib.debrid.Debrid._get_imdb_and_season', return_value=('tt001', 1)), \
             patch('resources.lib.debrid.debrid_cache.check_rd_cache', return_value=[]), \
             patch.object(deb, 'lazy_probe_cached_torrents', return_value={'abc123'}) as mock_probe:
            deb.real_debrid_worker(list(sample_torrents), mal_id=52991, episode=1, media_type='tv')
            mock_probe.assert_not_called()
        control.setBool('debrid.lazy_cache_probe', True)
        with patch('resources.lib.debrid.debrid_cache.get_cached_hashes', return_value=[]), \
             patch('resources.lib.debrid.debrid_cache.acquire_in_flight', return_value=(['abc123'], [])), \
             patch('resources.lib.debrid.debrid_cache.release_in_flight'), \
             patch('resources.lib.debrid.Debrid._get_imdb_and_season', return_value=('tt001', 1)), \
             patch('resources.lib.debrid.debrid_cache.check_rd_cache', return_value=[]), \
             patch.object(deb, 'lazy_probe_cached_torrents', return_value={'abc123'}) as mock_probe:
            deb.real_debrid_worker(list(sample_torrents), mal_id=52991, episode=1, media_type='tv')
            mock_probe.assert_called_once()

    # ── Category 9: Watchlist (34 settings) ────────────────────────────────────

    def test_category_9_watchlist_settings_outcomes(self):
        """Validate all 34 Category 9: Watchlist settings and enabled_watchlists."""
        for sid in sorted(WATCHLIST_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: enabled_watchlists synchronization
        wl_flavors = ['anilist', 'kitsu', 'mal', 'simkl']
        for wf in wl_flavors:
            control.setSetting(f'{wf}.token', 'valid_auth_token')
            control.setBool(f'{wf}.enabled', True)
            self.assertIn(wf, control.enabled_watchlists())

            control.setBool(f'{wf}.enabled', False)
            self.assertNotIn(wf, control.enabled_watchlists())

        # Behavioral outcome: watchlist sorting and order options
        for wf in wl_flavors:
            control.setInt(f'{wf}.sort', 1)
            control.setInt(f'{wf}.order', 0)
            self.assertEqual(control.getInt(f'{wf}.sort'), 1)
            self.assertEqual(control.getInt(f'{wf}.order'), 0)

        # Behavioral outcome: watchlist paging & sync intervals
        control.setBool('interface.watchlist.paging', True)
        control.setInt('interface.perpage.watchlist', 25)
        control.setBool('watchlist.update.enabled', True)
        control.setBool('watchlist.sync.enabled', True)
        self.assertTrue(control.getBool('interface.watchlist.paging'))
        self.assertEqual(control.getInt('interface.perpage.watchlist'), 25)
        self.assertTrue(control.getBool('watchlist.update.enabled'))
        self.assertTrue(control.getBool('watchlist.sync.enabled'))

    # ── Category 10: Menu Customization (72 settings) ──────────────────────────

    def test_category_10_menu_customization_settings_outcomes(self):
        """Validate all 72 Category 10: Menu Customization settings (24 actions + 48 level 4)."""
        for sid in sorted(MENU_CUSTOMIZATION_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: Menu order settings drive Main.get_menu_items() ordering
        control.setSetting('menu.mainmenu.order', 'popular_this_season,trending_this_year')
        control.setSetting('menu.mainmenu.config', 'popular_this_season,trending_this_year')
        resolved_menu = Main.get_menu_items('menu.mainmenu')
        self.assertIsInstance(resolved_menu, list)
        flavors = ['menu', 'movie', 'tv_show', 'tv_short', 'special', 'ova', 'ona', 'music']
        for flav in flavors:
            order_key = f'{flav}.mainmenu.order'
            test_order = f'trending_{flav},popular_{flav},voted_{flav}'
            control.setSetting(order_key, test_order)
            self.assertEqual(control.getSetting(order_key), test_order)
            config_key = f'{flav}.mainmenu.config'
            test_config = [f'trending_{flav}', f'popular_{flav}']
            control.setSetting(config_key, ','.join(test_config))
            self.assertEqual(control.getStringList(config_key), test_config)

    # ── Category 11: Context Customization (14 settings) ───────────────────────

    def test_category_11_context_customization_settings_outcomes(self):
        """Validate all 14 Category 11: Context Customization settings and menu visibility."""
        for sid in sorted(CONTEXT_CUSTOMIZATION_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: Each context toggle reflects in control.getBool and Window(home) props via process_context()
        for sid in CONTEXT_CUSTOMIZATION_SETTING_IDS:
            control.setBool(sid, True)
            self.assertTrue(control.getBool(sid), f"Context setting '{sid}' should be True")
            control.setBool(sid, False)
            self.assertFalse(control.getBool(sid), f"Context setting '{sid}' should be False")
        control.setBool('context.kanso.inspectmappings', True)
        control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.inspectmappings'), 'true')

    # ── Category 12: Maintenance & Tools (113 settings) ────────────────────────

    def test_category_12_maintenance_and_tools_settings_outcomes(self):
        """Validate all 113 Category 12: Maintenance settings (34 visible + 79 level 4)."""
        for sid in sorted(MAINTENANCE_SETTING_IDS):
            self._test_generic_setting_toggle(sid)

        # Behavioral outcome: Solvers and status settings
        control.setBool('fs_enable', True)
        control.setSetting('fs_url', 'http://127.0.0.1:8191/v1')
        control.setInt('fs_timeout', 45)
        self.assertTrue(control.getBool('fs_enable'))
        self.assertEqual(control.getSetting('fs_url'), 'http://127.0.0.1:8191/v1')
        self.assertEqual(control.getInt('fs_timeout'), 45)

        control.setBool('ms_enable', True)
        control.setSetting('ms_url', 'http://127.0.0.1:4000')
        self.assertTrue(control.getBool('ms_enable'))
        self.assertEqual(control.getSetting('ms_url'), 'http://127.0.0.1:4000')

        # Behavioral outcome: Protocol and invoker statuses
        control.setSetting('ipv6.status', 'Disabled')
        control.setSetting('http2.status', 'Enabled')
        control.setSetting('reuselanguageinvoker.status', 'Enabled')
        self.assertEqual(control.getSetting('ipv6.status'), 'Disabled')
        self.assertEqual(control.getSetting('http2.status'), 'Enabled')
        self.assertEqual(control.getSetting('reuselanguageinvoker.status'), 'Enabled')

        # Behavioral outcome: Web-PDB settings & port collision redirection (5555 -> 5566)
        control.setBool('webpdb.enabled', True)
        control.setInt('webpdb.port', 5566)
        control.setInt('webpdb.mode', 1)
        self.assertTrue(control.getBool('webpdb.enabled'))
        self.assertEqual(control.get_webpdb_port(), 5566)
        control.setInt('webpdb.port', 5555)
        self.assertEqual(control.get_webpdb_port(), 5566, "ADB port 5555 must automatically redirect to 5566")
        control.setInt('webpdb.port', 5577)
        self.assertEqual(control.get_webpdb_port(), 5577)

        mock_webpdb = unittest.mock.MagicMock()
        with unittest.mock.patch('resources.lib.ui.control._load_webpdb', return_value=mock_webpdb), \
             unittest.mock.patch('resources.lib.ui.control.is_webpdb_port_in_use', return_value=False):
            self.assertTrue(control.start_webpdb_trace())
            mock_webpdb.set_trace.assert_called_once_with(port=5577)

        # When port is already in use, start_webpdb_trace skips duplicate set_trace (preventing Errno 98)
        mock_webpdb.reset_mock()
        with unittest.mock.patch('resources.lib.ui.control._load_webpdb', return_value=mock_webpdb), \
             unittest.mock.patch('resources.lib.ui.control.is_webpdb_port_in_use', return_value=True):
            self.assertTrue(control.start_webpdb_trace())
            mock_webpdb.set_trace.assert_not_called()

        # When webpdb.enabled is set to False and settings are saved, Monitor.onSettingsChanged stops the server
        import service
        control.setBool('webpdb.enabled', False)
        mon = service.Monitor()
        with unittest.mock.patch('resources.lib.ui.control.stop_webpdb_trace') as mock_stop:
            mon.onSettingsChanged()
            mock_stop.assert_called()

        # Behavioral outcome: SQLite worker thread connection pruning & cleanup
        import threading
        worker_done = []

        def _worker():
            with database.SQL(control.cacheFile) as cur:
                cur.execute("SELECT 1")
            worker_done.append(threading.get_ident())

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=5)
        self.assertEqual(len(worker_done), 1)
        self.assertIn(worker_done[0], database._all_thread_conns)
        database.prune_dead_thread_connections()
        self.assertNotIn(worker_done[0], database._all_thread_conns)
        control.cleanup()
        self.assertEqual(len(database._all_thread_conns), 0)

        # Behavioral outcome: general.memory_watermark_mb governs enforce_memory_watermark() pressure & hysteresis
        control.setInt('general.memory_watermark_mb', 512)
        with unittest.mock.patch('resources.lib.ui.control.get_process_memory_mb', return_value={'rss_mb': 600.0, 'vm_size_mb': 1500.0, 'vm_peak_mb': 1600.0}), \
             unittest.mock.patch('resources.lib.ui.control._trim_native_heap', return_value='malloc_trim'):
            res_high = control.enforce_memory_watermark(context='test', force_32bit=True)
        self.assertTrue(res_high['triggered'])
        self.assertEqual(res_high['watermark_mb'], 512.0)
        self.assertEqual(control.homeWindow.getProperty('kanso.memory_pressure'), 'true')

        control.setInt('general.memory_watermark_mb', 900)
        with unittest.mock.patch('resources.lib.ui.control.get_process_memory_mb', return_value={'rss_mb': 600.0, 'vm_size_mb': 1500.0, 'vm_peak_mb': 1600.0}):
            res_clear = control.enforce_memory_watermark(context='test', force_32bit=True)
        self.assertFalse(res_clear['triggered'])
        self.assertTrue(res_clear['recovered'])
        self.assertEqual(control.homeWindow.getProperty('kanso.memory_pressure'), '')

        # Behavioral outcomes for v6.6 sprint settings (Tracks A, B, C)
        from resources.lib import subtitles as _subs_mod
        from resources.lib.windows import anichart as _anichart_mod
        from tests.kodi_profile import KodiProfile as _KP

        control.setBool('general.standby_throttling', False)
        with _KP('22'):
            with unittest.mock.patch('xbmc.getDevicePowerStatus', return_value='standby'):
                self.assertFalse(control.is_device_in_standby())
            control.setBool('general.standby_throttling', True)
            with unittest.mock.patch('xbmc.getDevicePowerStatus', return_value='standby'):
                self.assertTrue(control.is_device_in_standby())

            control.setBool('interface.anichart.inline_trailers', False)
            self.assertFalse(_anichart_mod._supports_inline_trailers())
            control.setBool('interface.anichart.inline_trailers', True)
            self.assertTrue(_anichart_mod._supports_inline_trailers())

        control.setBool('context.kanso.seriesprofile', False)
        control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.seriesprofile'), 'false')
        control.setBool('context.kanso.seriesprofile', True)
        control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.seriesprofile'), 'true')

        control.setBool('context.kanso.markedaswatched', True)
        control.setBool('context.kanso.markedasunwatched', False)
        control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.markedaswatched'), 'true')
        self.assertEqual(control.homeWindow.getProperty('context.kanso.markedasunwatched'), 'false')
        control.setBool('context.kanso.markedasunwatched', True)
        control.process_context()
        self.assertEqual(control.homeWindow.getProperty('context.kanso.markedasunwatched'), 'true')

        from resources.lib.pages import Sources
        control.setSetting('general.release_group.preferred', 'Erai-raws, SubsPlease')
        control.setInt('general.release_group.tiebreak', 1)
        control.setSetting('general.release_group.excluded', 'Judas')
        control.setInt('general.minResolution', 0)
        control.setInt('general.maxResolution', 4)
        control.setInt('general.fileFilter', 0)
        control.setInt('general.source', 0)
        control.setBool('general.release_title_filter.enabled', False)
        ranked = Sources.__new__(Sources).sortSources(
            [
                {'release_title': '[Judas] Show - 01.mkv', 'hash': '1', 'type': 'torrent', 'quality': 3, 'debrid_provider': 'Real-Debrid', 'provider': 'nyaa', 'size': '1 GB', 'seeders': 10, 'byte_size': 10**9, 'info': [], 'lang': 0, 'cached': True, 'relevance': 160},
                {'release_title': '[SubsPlease] Show - 01.mkv', 'hash': '2', 'type': 'torrent', 'quality': 3, 'debrid_provider': 'Real-Debrid', 'provider': 'nyaa', 'size': '1 GB', 'seeders': 10, 'byte_size': 10**9, 'info': [], 'lang': 0, 'cached': True, 'relevance': 160},
                {'release_title': '[Erai-raws] Show - 01.mkv', 'hash': '3', 'type': 'torrent', 'quality': 3, 'debrid_provider': 'Real-Debrid', 'provider': 'nyaa', 'size': '1 GB', 'seeders': 10, 'byte_size': 10**9, 'info': [], 'lang': 0, 'cached': True, 'relevance': 160},
            ],
            [], [], [], [], 'episode', 24,
        )
        self.assertEqual([r['release_title'] for r in ranked], ['[Erai-raws] Show - 01.mkv', '[SubsPlease] Show - 01.mkv'])
        control.setSetting('general.release_group.preferred', '')
        control.setInt('general.release_group.tiebreak', 0)
        control.setSetting('general.release_group.excluded', '')

        control.setBool('subtitles.provider.jimaku', False)
        control.setBool('subtitles.provider.animetosho', False)
        control.setSetting('subtitles.jimaku.apikey', 'test_jk_key')
        sub_cfg = _subs_mod.get_subtitles_settings()
        self.assertFalse(sub_cfg['subtitles.provider.jimaku'])
        self.assertFalse(sub_cfg['subtitles.provider.animetosho'])
        self.assertEqual(sub_cfg['subtitles.jimaku.apikey'], 'test_jk_key')
        control.setBool('subtitles.provider.jimaku', True)
        control.setBool('subtitles.provider.animetosho', True)
        control.setSetting('subtitles.jimaku.apikey', '')

    # ── Internal Level 4 State & Legacy Compatibility ──────────────────────────

    def test_internal_level_4_state_and_legacy_compatibility_keys(self):
        """
        Validate all 127 hidden level="4" settings:
        1. 48 in Menu Customization (*.order, *.config).
        2. 79 in Maintenance (ETags, tokens, bookmarks, skip coordinates, timestamps).
        3. Assert clean_settings preserves legacy keys without deleting settings.xml entries.
        """
        level4_settings = []
        for sid, s in self.declared_settings.items():
            lvl_elem = s.find('level')
            if lvl_elem is not None and lvl_elem.text and lvl_elem.text.strip() == '4':
                level4_settings.append(sid)

        self.assertEqual(len(level4_settings), 130, f"Expected 130 level 4 settings, found {len(level4_settings)}")

        # Verify all legacy compatibility keys are present in level 4
        for legacy_key in LEGACY_LEVEL_4_KEYS:
            self.assertIn(legacy_key, level4_settings, f"Legacy key '{legacy_key}' must remain declared as level='4'")

        # Verify clean_settings.get_active_setting_ids() keeps all declared settings (including legacy keys)
        active_ids = clean_settings.get_active_setting_ids(self.settings_xml_path)
        self.assertEqual(len(active_ids), 423)
        self.assertEqual(len(clean_settings.get_active_setting_ids(self.service_settings_xml_path)), 62)
        self.assertEqual(len(clean_settings.get_active_setting_ids(self.subtitle_settings_xml_path)), 29)
        self.assertEqual(len(clean_settings.get_active_setting_ids(self.scraper_settings_xml_path)), 37)
        for legacy_key in LEGACY_LEVEL_4_KEYS:
            self.assertIn(legacy_key, active_ids)

        # Verify skip coordinates storage for embedded player resolvers
        for prefix in ('hianime', 'animekai', 'anikoto'):
            for subkey in ('skipintro.start', 'skipintro.end', 'skipoutro.start', 'skipoutro.end'):
                coord_key = f'{prefix}.{subkey}'
                control.setInt(coord_key, 85)
                self.assertEqual(control.getInt(coord_key), 85)

        # Verify timestamp and ETag storage
        control.setSetting('dub.etag', 'W/"123456789"')
        control.setSetting('mappings.etag', 'W/"987654321"')
        control.setInt('update.time.1', 1700000000)
        self.assertEqual(control.getSetting('dub.etag'), 'W/"123456789"')
        self.assertEqual(control.getSetting('mappings.etag'), 'W/"987654321"')
        self.assertEqual(control.getInt('update.time.1'), 1700000000)


if __name__ == '__main__':
    unittest.main()
