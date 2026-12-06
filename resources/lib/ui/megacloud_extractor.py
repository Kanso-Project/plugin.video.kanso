"""
MegaCloud/VidCloud plugin adapter delegating to ``service.kanso.megacloud``.

Imports the pure-Python ``kanso_megacloud`` package exposed via
``service.kanso.megacloud``'s ``xbmc.python.module`` extension and injects
Kanso's hardened ``client.get`` transport, ``control.dataPath`` key cache,
and optional external ``ms_enable`` / ``ms_url`` HTTP solver override while
preserving every ``resources.lib.ui.megacloud_extractor.*`` call site and
unit-test mock target.
"""
import urllib.parse

from kanso_megacloud import (
    DEFAULT_KEYS,
    DEFAULT_KEY_URLS,
    MegacloudDecryptor,
    extract_megacloud_sources as _core_extract_megacloud_sources,
    get_decryption_keys as _core_get_decryption_keys,
)
from resources.lib.ui import client, control

KEY_URLS = list(DEFAULT_KEY_URLS)


def _kanso_http_get(url: str, headers=None, timeout: float = 10.0) -> str:
    """Adapter bridging ``kanso_megacloud`` HTTP requests onto ``client.get``."""
    resp = client.get(url, headers=headers, timeout=float(timeout))
    if not resp:
        return ''
    return getattr(resp, 'text', '') or ''


def _get_decryption_keys(force_refresh: bool = False):
    """Return MegaCloud decryption keys via ``service.kanso.megacloud`` 3-tier cache."""
    cache_dir = getattr(control, 'dataPath', '') or ''
    return _core_get_decryption_keys(
        force_refresh=force_refresh,
        cache_dir=cache_dir,
        http_get_fn=_kanso_http_get,
        log_fn=control.log,
    )


def extract_megacloud_sources(embed_url, referer="https://hianime.to/"):
    """Extract video sources, subtitles, and skip markers from MegaCloud/Rabbitstream embeds.

    Checks the optional external solver override (``ms_enable`` / ``ms_url``)
    first, then delegates in-process to ``kanso_megacloud.extract_megacloud_sources``.
    """
    if not embed_url:
        return None

    # Optional external HTTP solver override if explicitly enabled by user
    try:
        if control.getBool('ms_enable') is True:
            ms_url = control.getSetting('ms_url')
            if ms_url and ms_url.startswith('http'):
                try:
                    control.log(f"Megacloud: Trying external solver at {ms_url}", level='info')
                    ext_url = f"{ms_url.rstrip('/')}/get?url={urllib.parse.quote(embed_url)}"
                    ext_resp = client.get(ext_url, timeout=10)
                    if ext_resp and ext_resp.text:
                        ext_data = ext_resp.json()
                        if ext_data and (ext_data.get('sources') or ext_data.get('tracks')):
                            return ext_data
                except Exception as exc:
                    control.log(
                        f"Megacloud: External solver failed ({exc}), falling back to kanso_megacloud",
                        level='warning',
                    )
    except Exception as exc:
        control.log(f"Megacloud: External solver check error: {exc}", level='debug')

    cache_dir = getattr(control, 'dataPath', '') or ''
    return _core_extract_megacloud_sources(
        embed_url,
        referer=referer,
        cache_dir=cache_dir,
        http_get_fn=_kanso_http_get,
        log_fn=control.log,
        raise_on_error=False,
    )


__all__ = [
    "DEFAULT_KEYS",
    "KEY_URLS",
    "MegacloudDecryptor",
    "_get_decryption_keys",
    "extract_megacloud_sources",
]
