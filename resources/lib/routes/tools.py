# -*- coding: utf-8 -*-
"""Tools routes facade - re-exports the 4 domain modules with explicit __all__ hygiene."""

from resources.lib import MetaBrowser
from resources.lib.ui import control, database, domains, utils

from resources.lib.routes import (
    tools_auth as _tools_auth,
    tools_db as _tools_db,
    tools_diagnostics as _tools_diagnostics,
    tools_settings as _tools_settings,
)
from resources.lib.routes.tools_auth import (
    AUTH,
    COMPLETED_SYNC,
    REFRESH,
    TRAKT_SCRIPT,
    TRAKT_SETTINGS,
)
from resources.lib.routes.tools_db import (
    CHECK_DB_INTEGRITY,
    CLEAR_CACHE,
    CLEAR_DEBRID_CACHE,
    CLEAR_METADATA_CACHE,
    CLEAR_SCRAPERS_CACHE,
    CLEAR_SCRAPER_METRICS,
    CLEAR_SELECTED_FANART,
    DATABASE_STATS,
    DELETE_ANIME_DATABASE,
    INSPECT_MAPPINGS,
    REBUILD_DATABASE,
    REFRESH_HIANIME_DOMAINS,
    SCRAPER_STATS,
    SYNC_MAPPINGS,
    VACUUM_DATABASES,
)
from resources.lib.routes.tools_settings import (
    CHANGE_LOG,
    CLEAN_SETTINGS,
    DOWNLOAD_MANAGER,
    EXPORT_SETTINGS,
    FANART,
    FANART_SELECT,
    IMPORT_SETTINGS,
    INPUTSTREAMADAPTIVE,
    INPUTSTREAMHELPER,
    MENU_ORDER,
    OPEN_SERVICE_SETTINGS,
    OPEN_SCRAPER_SERVICE_SETTINGS,
    RESET_CATEGORY_SETTINGS,
    RESET_SETTINGS_TO_DEFAULTS,
    SCENE_JUMP_GUIDE,
    SELECT_RELEASE_GROUPS,
    SERIES_PROFILE,
    SETTINGS,
    SETUP_WIZARD,
    SET_SETTINGS,
    SOLVER_INST,
    SORT_SELECT,
    SOURCE_FILTER,
    TOGGLE_LANGUAGE_INVOKER,
    TOOLS_MENU,
    WIPE_ADDON_DATA,
    _extract_fanart_list,
    apply_embed_providers_preset,
    apply_hardware_preset,
    apply_playback_profile,
    apply_torrent_providers_preset,
)
from resources.lib.routes.tools_diagnostics import (
    DIAGNOSTICS_HUB,
    PROBE_SETTINGS,
    SYSTEM_HEALTH_DIAGNOSTICS,
    TOGGLE_HTTP2,
    TOGGLE_IPV6,
    UI_REVIEW_WINDOW,
    UPDATE_NETWORK_STATUS,
    WEBPDB_TRACE,
    _get_advancedsettings_status,
    _update_network_status,
    execute_system_repair,
    generate_diagnostics_report,
)

# Public route handlers and helpers only (never leak control/database/stdlib into Main.py via `import *`)
__all__ = (
    list(_tools_auth.__all__)
    + list(_tools_db.__all__)
    + list(_tools_settings.__all__)
    + list(_tools_diagnostics.__all__)
)
