# -*- coding: utf-8 -*-
"""Backward-compatible shim for legacy indexers.otaku_next_up imports (use indexers.kanso_next_up)."""

from resources.lib.indexers.kanso_next_up import KansoNextUpAPI

Otaku_Next_Up_API = KansoNextUpAPI

__all__ = ["KansoNextUpAPI", "Otaku_Next_Up_API"]
