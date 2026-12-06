import time

from resources.lib.ui import client

baseUrl = 'https://api.malsync.moe'

_SITE_KEYS = frozenset(['Gogoanime', 'Zoro', 'animepahe'])
_CACHE = {}
_CACHE_TTL_SECS = 24 * 3600
_FAILURE_COOLDOWN_UNTIL = 0.0
_FAILURE_COOLDOWN_SECS = 600.0
_REQUEST_TIMEOUT = 4.0


def clear_cache():
    """Clear in-memory MALSync positive cache and failure cooldown."""
    global _FAILURE_COOLDOWN_UNTIL
    _CACHE.clear()
    _FAILURE_COOLDOWN_UNTIL = 0.0


def fetch_mal_anime(mal_id):
    """Single MAL Sync API fetch with 24h positive cache, tight timeout, and failure cooldown."""
    global _FAILURE_COOLDOWN_UNTIL
    key = str(mal_id or '').strip()
    if not key:
        return None
    now = time.monotonic()
    cached = _CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    if _FAILURE_COOLDOWN_UNTIL > now:
        return None

    try:
        response = client.get(f'{baseUrl}/mal/anime/{key}', timeout=_REQUEST_TIMEOUT)
    except Exception:
        _FAILURE_COOLDOWN_UNTIL = now + _FAILURE_COOLDOWN_SECS
        return None
    if not response or not getattr(response, 'ok', False):
        status = getattr(response, 'status_code', None) if response else None
        if status is None or (isinstance(status, int) and status >= 500):
            _FAILURE_COOLDOWN_UNTIL = now + _FAILURE_COOLDOWN_SECS
        return None
    try:
        data = response.json()
    except (ValueError, TypeError):
        return None
    if isinstance(data, dict):
        _CACHE[key] = (now + _CACHE_TTL_SECS, data)
        return data
    return None


def get_slugs(mal_id, site='', mal_data=None):
    slugs = []
    if site in _SITE_KEYS:
        data = mal_data if mal_data is not None else fetch_mal_anime(mal_id)
        if not data:
            return slugs
        resp = data.get('Sites', {}).get(site)
        if resp:
            for key in resp.keys():
                slugs.append(resp[key].get('url'))
    return slugs


def get_title(mal_id, site='', mal_data=None):
    if site in _SITE_KEYS:
        data = mal_data if mal_data is not None else fetch_mal_anime(mal_id)
        if not data:
            return None
        resp = data.get('Sites', {}).get(site)
        if resp:
            for key in resp.keys():
                title = resp[key].get('title')
                if title:
                    return title
    return None


def get_label_title(mal_id, site='animepahe', mal_data=None):
    """
    Label for UI / release_title: prefer site-specific title if present,
    else MAL Sync root title (same JSON as Sites). No extra HTTP when mal_data is passed.
    """
    data = mal_data if mal_data is not None else fetch_mal_anime(mal_id)
    if not data:
        return None
    if site in _SITE_KEYS:
        site_entries = data.get('Sites', {}).get(site) or {}
        for key in site_entries.keys():
            t = site_entries[key].get('title')
            if t:
                return t
    return data.get('title')
