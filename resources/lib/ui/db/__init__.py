# -*- coding: utf-8 -*-
"""ui/db - Cohesive SQLite domain stores behind the resources.lib.ui.database facade."""

import sys


def db():
    """Return the active resources.lib.ui.database facade module (preserving monkeypatch seams)."""
    mod = sys.modules.get('resources.lib.ui.database')
    if mod is None:
        from resources.lib.ui import database as mod
    return mod
