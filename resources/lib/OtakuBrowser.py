# -*- coding: utf-8 -*-
"""Backward-compatible shim for legacy OtakuBrowser imports (use KansoBrowser)."""

from resources.lib.KansoBrowser import KansoBrowser

OtakuBrowser = KansoBrowser

__all__ = ["KansoBrowser", "OtakuBrowser"]
