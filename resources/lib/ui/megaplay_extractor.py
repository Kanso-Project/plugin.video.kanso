"""MegaPlay video source extractor for Anikoto and compatible embed URLs."""
import base64
import json
import re
import time
import urllib.parse

from resources.lib.ui import client, control, pyaes

_MEGAPLAY_MAL_RE = re.compile(r'/stream/mal/(\d+)/\d+/([a-z0-9_-]+)', re.I)
_DEAD_SERIES_CACHE = {}
_DEAD_SERIES_TTL_SECS = 1800.0  # 30 minutes
_DEAD_SERIES_PROP = 'kanso.megaplay.dead'


def _series_cache_key(embed_url):
    if not embed_url:
        return None
    raw = str(embed_url).strip()
    m = _MEGAPLAY_MAL_RE.search(raw)
    if not m:
        return None
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or '').strip().lower()
    if host.startswith('www.'):
        host = host[4:]
    if not host:
        return None
    return f"{host}:{m.group(1)}:{m.group(2).lower()}"


def _load_dead_series():
    now = time.time()
    try:
        raw = control.homeWindow.getProperty(_DEAD_SERIES_PROP)
        if raw:
            parsed = control.loads_json(raw, default={})
            if isinstance(parsed, dict):
                for k, exp in parsed.items():
                    if (
                        isinstance(k, str)
                        and k.count(':') >= 2
                        and isinstance(exp, (int, float))
                        and exp > now
                    ):
                        _DEAD_SERIES_CACHE[k] = max(float(_DEAD_SERIES_CACHE.get(k, 0.0)), float(exp))
    except Exception:
        pass
    expired = [k for k, exp in list(_DEAD_SERIES_CACHE.items()) if exp <= now]
    for k in expired:
        _DEAD_SERIES_CACHE.pop(k, None)


def _save_dead_series():
    now = time.time()
    active = {k: exp for k, exp in list(_DEAD_SERIES_CACHE.items()) if exp > now}
    if len(active) > 200:
        active = dict(sorted(active.items(), key=lambda kv: kv[1], reverse=True)[:200])
    try:
        if active:
            payload = json.dumps(active, separators=(',', ':'))
            if len(payload.encode('utf-8')) <= 60000:
                control.homeWindow.setProperty(_DEAD_SERIES_PROP, payload)
        else:
            control.homeWindow.clearProperty(_DEAD_SERIES_PROP)
    except Exception:
        pass


def is_dead_megaplay_series(embed_url):
    """Return True if (host, mal_id, lang) recently returned no player id."""
    key = _series_cache_key(embed_url)
    if not key:
        return False
    _load_dead_series()
    return _DEAD_SERIES_CACHE.get(key, 0.0) > time.time()


def mark_dead_megaplay_series(embed_url, ttl_secs=None):
    """Negative-cache a (host, mal_id, lang) tuple whose embed page lacked a player id."""
    key = _series_cache_key(embed_url)
    if not key:
        return
    ttl = float(ttl_secs) if ttl_secs is not None else _DEAD_SERIES_TTL_SECS
    _DEAD_SERIES_CACHE[key] = time.time() + ttl
    _save_dead_series()


def clear_dead_megaplay_cache():
    """Clear MegaPlay dead-series negative cache (invoked on rescrape)."""
    _DEAD_SERIES_CACHE.clear()
    try:
        control.homeWindow.clearProperty(_DEAD_SERIES_PROP)
    except Exception:
        pass


def decrypt_megaplay_source(enc_data):
    key = b"i?LMTAx0Q6,:}50U" + b'\x00' * 16
    iv = b"W0;27ToaUpl_P%'c"
    enc_data = enc_data.replace('-', '+').replace('_', '/')
    n = len(enc_data) % 4
    if n:
        enc_data += "===="[n:]
    decrypter = pyaes.Decrypter(pyaes.AESModeOfOperationCBC(key, iv))
    dec_text = decrypter.feed(base64.b64decode(enc_data))
    dec_text += decrypter.feed()
    data = control.loads_json(dec_text.decode('utf-8', errors='replace'), default={})
    return data.get('file') if isinstance(data, dict) else None


def _extract_mp_cfg_sources(html_text, embed_url):
    """Extract HLS playlist + subtitle tracks from window.MP_CFG (megaplays.se player)."""
    m_cfg = re.search(r'window\.MP_CFG\s*=\s*(\{.*?\});', html_text, re.S)
    if not m_cfg:
        return None
    cfg = control.loads_json(m_cfg.group(1), default=None)
    if not isinstance(cfg, dict):
        return None
    qualities = cfg.get('qualities')
    if not isinstance(qualities, dict) or not qualities:
        return None
    proxy_base = str(cfg.get('proxyBase') or '').strip()
    if not proxy_base:
        parsed = urllib.parse.urlparse(embed_url)
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ''
        proxy_base = f"{origin}/api/playlist.php?t=" if origin else ''
    if not proxy_base:
        return None

    chosen_token = ''
    for pref in ('1080p', '720p', '480p', '360p'):
        tok = str(qualities.get(pref) or '').strip()
        if tok:
            chosen_token = tok
            break
    if not chosen_token:
        for tok in qualities.values():
            if str(tok or '').strip():
                chosen_token = str(tok).strip()
                break
    if not chosen_token:
        return None

    file_url = chosen_token if chosen_token.startswith('http') else f"{proxy_base}{chosen_token}"
    tracks = []
    for sub in cfg.get('subs') or []:
        if isinstance(sub, dict) and sub.get('url'):
            tracks.append({
                'kind': 'captions',
                'file': str(sub['url']).strip(),
                'label': str(sub.get('label') or 'English').strip(),
                'default': bool(sub.get('default')),
            })
    return {'sources': [{'file': file_url}], 'tracks': tracks}


def extract_megaplay_sources(embed_url, referer=None):
    """
    Extract stream data from MegaPlay embed URLs (megaplay.buzz API or megaplays.se MP_CFG).

    Returns dict with sources, tracks, intro, outro — or None on failure.
    """
    if is_dead_megaplay_series(embed_url):
        control.log(f"MegaPlay: Skipping negative-cached series URL: {embed_url}", level='debug')
        return None

    referer = referer or 'https://anikoto.me/'
    user_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0'

    try:
        headers = {
            'User-Agent': user_agent,
            'Referer': referer,
        }
        response = client.get(embed_url, headers=headers, timeout=10)
        if not response or not response.text:
            return None

        mp_cfg = _extract_mp_cfg_sources(response.text, embed_url)
        if mp_cfg:
            return mp_cfg

        match = re.search(
            r'id="megaplay-player"[^>]*data-id="(\d+)"',
            response.text,
            re.I,
        )
        if not match:
            match = re.search(r'data-id="(\d+)"[^>]*data-realid=', response.text, re.I)
        if not match:
            control.log(f"MegaPlay: No player id in embed page: {embed_url}", level='info')
            if getattr(response, 'status_code', 200) in (200, 404):
                mark_dead_megaplay_series(embed_url)
            return None

        player_id = match.group(1)
        parsed = urllib.parse.urlparse(embed_url)
        base_origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else 'https://megaplay.buzz'
        api_url = '{0}/stream/getSources?id={1}'.format(base_origin, player_id)
        headers['X-Requested-With'] = 'XMLHttpRequest'
        api_response = client.get(api_url, headers=headers, timeout=10)
        if not api_response or not api_response.text:
            return None

        data = api_response.json()
        sources = data.get('sources')
        if isinstance(sources, list) and sources:
            pass
        elif isinstance(sources, dict):
            file_url = sources.get('file')
            if file_url:
                data['sources'] = [{'file': file_url}]
        elif data.get('enc'):
            file_url = decrypt_megaplay_source(data.get('enc'))
            if file_url:
                data['sources'] = [{'file': file_url}]

        return data
    except (json.JSONDecodeError, AttributeError, TypeError) as e:
        control.log(f"MegaPlay extractor error: {e}", level='info')
        return None
    except Exception as e:
        control.log(f"MegaPlay extractor error: {e}", level='error')
        return None
