# -*- coding: utf-8 -*-
"""Backward-compatible shim for legacy indexers.otaku imports (use indexers.kanso)."""

from resources.lib.indexers.kanso import KansoAPI

OtakuAPI = KansoAPI

__all__ = ["KansoAPI", "OtakuAPI"]
