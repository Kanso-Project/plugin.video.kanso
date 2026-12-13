"""router.py - URL Route Dispatcher & Lazy Route-Module Loader
==============================================================
Simple decorator-based router: @Route('/path') registers a handler,
ensure_route_loaded() lazily imports only the owning route module for a
plugin URL (cutting cold init_ms on Android ARM & desktop), and
router_process() dispatches incoming plugin URLs to the matching handler.
"""

ROUTES = []
_route_state = None
_lazy_dispatch = False


# Exact first-segment -> module mapping for O(1) lazy route loading
_EXACT_ROUTE_MODULE_MAP = {
    # WatchlistIntegration (home screen widgets & watchlist routes — skip Main.py entirely)
    'watchlist_login': 'resources.lib.WatchlistIntegration',
    'watchlist_logout': 'resources.lib.WatchlistIntegration',
    'watchlist': 'resources.lib.WatchlistIntegration',
    'next_up': 'resources.lib.WatchlistIntegration',
    'next_up_pages': 'resources.lib.WatchlistIntegration',
    'precache_watchlist_now': 'resources.lib.WatchlistIntegration',
    'watchlist_status_type': 'resources.lib.WatchlistIntegration',
    'watchlist_status_type_pages': 'resources.lib.WatchlistIntegration',
    'watchlist_to_ep': 'resources.lib.WatchlistIntegration',
    'watchlist_manager': 'resources.lib.WatchlistIntegration',
    'watchlist_telemetry': 'resources.lib.WatchlistIntegration',
    'watchlist_drift_auditor': 'resources.lib.WatchlistIntegration',
    # routes.cloud
    'my_cloud': 'resources.lib.routes.cloud',
    'play_cloud_file': 'resources.lib.routes.cloud',
    'cloud_create_folder': 'resources.lib.routes.cloud',
    'cloud_rename_item': 'resources.lib.routes.cloud',
    'cloud_move_item': 'resources.lib.routes.cloud',
    'delete_cloud_item': 'resources.lib.routes.cloud',
    'cloud_purge_stalled': 'resources.lib.routes.cloud',
    # routes.history
    'watch_history': 'resources.lib.routes.history',
    'clear_watch_history': 'resources.lib.routes.history',
    'clear_last_watched': 'resources.lib.routes.history',
    'remove_watch_history': 'resources.lib.routes.history',
    # routes.playback
    'play': 'resources.lib.routes.playback',
    'play_movie': 'resources.lib.routes.playback',
    'tmdb_helper': 'resources.lib.routes.playback',
    'playback_options': 'resources.lib.routes.playback',
    'step_scene_marker': 'resources.lib.routes.playback',
    'scene_markers': 'resources.lib.routes.playback',
    'deeplink': 'resources.lib.routes.playback',
    # routes.search
    'search': 'resources.lib.routes.search',
    'remove_search_item': 'resources.lib.routes.search',
    'edit_search_item': 'resources.lib.routes.search',
    # routes.discover
    'browse_year_season': 'resources.lib.routes.discover',
    'browse_decade': 'resources.lib.routes.discover',
    'browse_year': 'resources.lib.routes.discover',
    'browse_year_filter': 'resources.lib.routes.discover',
    'browse_year_sort': 'resources.lib.routes.discover',
    'discover': 'resources.lib.routes.discover',
    'anime_themes': 'resources.lib.routes.discover',
    # routes.subtitles
    'search_subtitles': 'resources.lib.routes.subtitles',
    'subtitles': 'resources.lib.routes.subtitles',
    'set_kodi_subtitle_service': 'resources.lib.routes.subtitles',
    'open_subtitle_settings': 'resources.lib.routes.subtitles',
    'open_subtitle_service_settings': 'resources.lib.routes.subtitles',
    # routes.tools_auth
    'auth': 'resources.lib.routes.tools_auth',
    'refresh': 'resources.lib.routes.tools_auth',
    'completed_sync': 'resources.lib.routes.tools_auth',
    'trakt_settings': 'resources.lib.routes.tools_auth',
    'trakt_script': 'resources.lib.routes.tools_auth',
    # routes.tools_db
    'delete_anime_database': 'resources.lib.routes.tools_db',
    'clear_cache': 'resources.lib.routes.tools_db',
    'clear_scrapers_cache': 'resources.lib.routes.tools_db',
    'clear_debrid_cache': 'resources.lib.routes.tools_db',
    'clear_metadata_cache': 'resources.lib.routes.tools_db',
    'refresh_hianime_domains': 'resources.lib.routes.tools_db',
    'clear_selected_fanart': 'resources.lib.routes.tools_db',
    'rebuild_database': 'resources.lib.routes.tools_db',
    'database_stats': 'resources.lib.routes.tools_db',
    'scraper_stats': 'resources.lib.routes.tools_db',
    'clear_scraper_metrics': 'resources.lib.routes.tools_db',
    'vacuum_databases': 'resources.lib.routes.tools_db',
    'check_db_integrity': 'resources.lib.routes.tools_db',
    'sync_mappings': 'resources.lib.routes.tools_db',
    'inspect_mappings': 'resources.lib.routes.tools_db',
    # routes.tools_diagnostics
    'diagnostics_hub': 'resources.lib.routes.tools_diagnostics',
    'system_health_diagnostics': 'resources.lib.routes.tools_diagnostics',
    'toggle_ipv6': 'resources.lib.routes.tools_diagnostics',
    'toggle_http2': 'resources.lib.routes.tools_diagnostics',
    'update_network_status': 'resources.lib.routes.tools_diagnostics',
    'probe_settings': 'resources.lib.routes.tools_diagnostics',
    'webpdb_trace': 'resources.lib.routes.tools_diagnostics',
    'ui_review_window': 'resources.lib.routes.tools_diagnostics',
    # routes.tools_settings
    'tools': 'resources.lib.routes.tools_settings',
    'source_filter': 'resources.lib.routes.tools_settings',
    'scene_jump_guide': 'resources.lib.routes.tools_settings',
    'fanart_select': 'resources.lib.routes.tools_settings',
    'fanart': 'resources.lib.routes.tools_settings',
    'settings': 'resources.lib.routes.tools_settings',
    'open_service_settings': 'resources.lib.routes.tools_settings',
    'open_scraper_service_settings': 'resources.lib.routes.tools_settings',
    'change_log': 'resources.lib.routes.tools_settings',
    'solver_inst': 'resources.lib.routes.tools_settings',
    'wipe_addon_data': 'resources.lib.routes.tools_settings',
    'reset_settings_to_defaults': 'resources.lib.routes.tools_settings',
    'reset_category_settings': 'resources.lib.routes.tools_settings',
    'sort_select': 'resources.lib.routes.tools_settings',
    'download_manager': 'resources.lib.routes.tools_settings',
    'import_settings': 'resources.lib.routes.tools_settings',
    'restore_settings': 'resources.lib.routes.tools_settings',
    'export_settings': 'resources.lib.routes.tools_settings',
    'backup_settings': 'resources.lib.routes.tools_settings',
    'inputstreamadaptive': 'resources.lib.routes.tools_settings',
    'inputstreamhelper': 'resources.lib.routes.tools_settings',
    'setup_wizard': 'resources.lib.routes.tools_settings',
    'toggleLanguageInvoker': 'resources.lib.routes.tools_settings',
    'clean_settings': 'resources.lib.routes.tools_settings',
    'menu_order': 'resources.lib.routes.tools_settings',
    'series_profile': 'resources.lib.routes.tools_settings',
    'set_settings': 'resources.lib.routes.tools_settings',
    'select_release_groups': 'resources.lib.routes.tools_settings',
}

_PREFIX_ROUTE_MODULE_RULES = (
    ('marked_as_watched', 'resources.lib.routes.playback'),
    ('marked_as_unwatched', 'resources.lib.routes.playback'),
    ('mark_previous_watched', 'resources.lib.routes.playback'),
    ('search_', 'resources.lib.routes.search'),
    ('clear_search_history', 'resources.lib.routes.search'),
    ('browse_year_season_', 'resources.lib.routes.discover'),
    ('discover_', 'resources.lib.routes.discover'),
)


def set_lazy_dispatch(enabled: bool):
    """Enable/disable lazy route-module imports (used by default.py entrypoint)."""
    global _lazy_dispatch
    _lazy_dispatch = bool(enabled)


def is_lazy_dispatch() -> bool:
    """Return True when default.py lazy single-module dispatch is active."""
    return _lazy_dispatch


def resolve_route_module(url: str) -> str:
    """Return the dotted module path owning ``url`` without importing it."""
    head = str(url or '').strip('/').split('/', 1)[0]
    if not head:
        return 'resources.lib.Main'
    exact = _EXACT_ROUTE_MODULE_MAP.get(head)
    if exact:
        return exact
    for prefix, mod_name in _PREFIX_ROUTE_MODULE_RULES:
        if head.startswith(prefix):
            return mod_name
    return 'resources.lib.Main'


def ensure_route_loaded(url: str) -> str:
    """Import only the single route module owning ``url`` and return its module path."""
    import importlib
    mod_name = resolve_route_module(url)
    importlib.import_module(mod_name)
    return mod_name


def _get_route_state():
    global _route_state
    if _route_state is None:
        import threading
        _route_state = threading.local()
    return _route_state


class Route:
    def __init__(self, route_path):
        self.path = route_path
        self.wildcard = False
        if route_path.endswith("*"):
            self.wildcard = True
            self.path = route_path[:-1]

    def __call__(self, func):
        self.func = func
        for existing in ROUTES:
            if existing.path == self.path and existing.wildcard == self.wildcard:
                if existing.func is func:
                    return func
                try:
                    import xbmc
                    old_name = getattr(existing.func, '__name__', repr(existing.func))
                    new_name = getattr(func, '__name__', repr(func))
                    suffix = '*' if self.wildcard else ''
                    xbmc.log(
                        f"KANSO: Router duplicate route '{self.path}{suffix}' overriding {old_name} with {new_name}",
                        xbmc.LOGWARNING,
                    )
                except Exception:
                    pass
                existing.func = func
                return func
        ROUTES.append(self)
        return func


def multi_route(*paths):
    """Register the same handler for multiple paths (equivalent to stacking @Route)."""
    def decorator(func):
        for path in paths:
            Route(path)(func)
        return func
    return decorator


def format_route_label(route_path, fallback_url=''):
    """Return a clean, query-free route identifier suitable for KANSO_METRIC telemetry."""
    raw = str(route_path or '').strip('/')
    if raw:
        return raw
    fb = str(fallback_url or '').strip('/')
    if not fb:
        return 'root'
    head = fb.split('/', 1)[0].strip()
    return head or 'root'


def get_last_matched_route():
    """Return the matched route pattern from the most recent router_process() call on this thread."""
    return getattr(_get_route_state(), 'last_route', None)


def emit_route_metric(
    plugin_url,
    *,
    init_ms=0,
    delay_ms=0,
    route_ms=0,
    total_ms=0,
    ok=True,
    ctx='interactive',
    draw_stats=None,
    matched_route=None,
):
    """Emit a single-line structured ``KANSO_METRIC event=route`` timing marker."""
    from resources.lib.ui import control

    stats = draw_stats if isinstance(draw_stats, dict) else {}
    draw_ms = max(0, int(stats.get('draw_ms') or 0))
    post_ms = max(0, int(stats.get('post_ms') or 0))
    route_ms_int = max(0, int(route_ms))
    build_ms = max(0, route_ms_int - draw_ms - post_ms)
    items = max(0, int(stats.get('items') or 0))
    cache_disc = stats.get('cache_disc')
    content = stats.get('content') or 'none'
    route_label = format_route_label(matched_route, fallback_url=plugin_url)

    fields = {
        'route': route_label,
        'ctx': str(ctx or 'bg'),
        'ok': bool(ok),
        'init_ms': max(0, int(init_ms)),
        'delay_ms': max(0, int(delay_ms)),
        'build_ms': build_ms,
        'draw_ms': draw_ms,
        'post_ms': post_ms,
        'total_ms': max(0, int(total_ms)),
        'items': items,
        'content': content,
    }
    if cache_disc is not None:
        fields['cache_disc'] = bool(cache_disc)
    return control.log_metric('route', level='info', **fields)


def router_process(url, params=None):
    if not params:
        params = {}
    state = _get_route_state()
    state.last_route = None
    payload = "/".join(url.split("/")[1:])
    for route_obj in ROUTES:
        if url == route_obj.path or (route_obj.wildcard and url.startswith(route_obj.path)):
            state.last_route = format_route_label(route_obj.path, fallback_url=url)
            return route_obj.func(payload, params)
    state.last_route = 'unmatched'
    try:
        from resources.lib.ui import control
        control.log(f"Router: No handler registered for URL '{url}'", 'warning')
    except Exception:
        pass
