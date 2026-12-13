# -*- coding: utf-8 -*-
"""Shared in-process AST & source text cache for offline lint and schema tests.

Avoids repeatedly re-opening and re-parsing all ~250 repository & test Python
files on every individual test method while staying strictly keyed on
(normpath, st_mtime_ns, st_size) so any modified or temporary file is always
re-parsed cleanly.
"""

import ast
import os

_TEXT_CACHE = {}
_AST_CACHE = {}


def _stat_key(path):
    norm = os.path.normpath(os.path.abspath(path))
    st = os.stat(norm)
    return (norm, st.st_mtime_ns, st.st_size)


def get_file_text(path, errors='strict'):
    """Return cached UTF-8 source text for ``path`` (invalidated on mtime/size change)."""
    key = (_stat_key(path), errors)
    cached = _TEXT_CACHE.get(key)
    if cached is not None:
        return cached
    with open(path, 'r', encoding='utf-8', errors=errors) as fh:
        text = fh.read()
    _TEXT_CACHE[key] = text
    return text


def get_parsed_ast(path, filename=None, errors='strict'):
    """Return cached ``ast.Module`` for ``path`` (invalidated on mtime/size change)."""
    key = (_stat_key(path), errors)
    cached = _AST_CACHE.get(key)
    if cached is not None:
        return cached
    src = get_file_text(path, errors=errors)
    tree = ast.parse(src, filename=filename or path)
    _AST_CACHE[key] = tree
    return tree
