"""router.py - URL Route Dispatcher
====================================
Simple decorator-based router: @Route('/path') registers a handler,
router_process() dispatches incoming plugin URLs to the matching handler.
"""

ROUTES = []
_route_state = None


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
