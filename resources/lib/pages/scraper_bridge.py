# -*- coding: utf-8 -*-
"""Thin plugin.video.kanso bridge to the standalone `service.scraper.kanso` (`kanso`) module."""

from resources.lib.ui import control


def get_scraper_module():
    """Import and return the standalone `kanso` package from `service.scraper.kanso/lib`."""
    try:
        import kanso
        return kanso
    except ImportError:
        try:
            control._ensure_kanso_service_on_path()
            import kanso
            return kanso
        except Exception as e:
            control.log(f'ScraperBridge: service.scraper.kanso unavailable ({e})', 'debug')
            return None


def clear_external_scraper_caches():
    """Clear negative caches, mirror cooldowns, and circuit breakers in service.scraper.kanso."""
    mod = get_scraper_module()
    if mod is None:
        return False
    try:
        return bool(mod.clear_caches())
    except Exception:
        return False


def get_external_scraper_health():
    """Return structured health snapshot from service.scraper.kanso (or None if unavailable)."""
    mod = get_scraper_module()
    if mod is None:
        return None
    try:
        return mod.health_check()
    except Exception:
        return None
