# -*- coding: utf-8 -*-
"""ui/db/connection.py - Safe Serialization, Pooled SQLite WAL Context & Table Bootstrap."""

import atexit
import builtins
import io
import json
import os
import pickle
import re
import threading
import time
from sqlite3 import OperationalError, dbapi2

import xbmcvfs

from kanso_service import sqlite_pool as _sqlite_pool
from resources.lib.ui import control
from resources.lib.ui.db import db as _db

_SAFE_PICKLE_BUILTINS = frozenset({
    'set', 'frozenset', 'slice', 'complex', 'bytearray', 'bytes',
    'dict', 'list', 'tuple', 'str', 'int', 'float', 'bool',
})
_UNPICKLE_ERRORS = (pickle.UnpicklingError, EOFError, AttributeError, ValueError)

class _SafeUnpickler(pickle.Unpickler):
    """Restricted unpickler for legacy SQLite blobs that blocks arbitrary code execution."""

    def find_class(self, module, name):
        if module in ('builtins', '__builtin__') and name in _SAFE_PICKLE_BUILTINS:
            return getattr(builtins, name)
        raise pickle.UnpicklingError(f"Blocked unsafe pickle global: {module}.{name}")

def _json_default(obj):
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    if isinstance(obj, (bytes, bytearray)):
        return obj.decode('utf-8', errors='replace')
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

def dumps(obj):
    """Serialize *obj* to UTF-8 JSON bytes for SQLite storage."""
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj)
    try:
        return json.dumps(obj, ensure_ascii=False, default=_json_default).encode('utf-8')
    except (TypeError, ValueError):
        return pickle.dumps(obj)

_JSON_PARSE_MISS = object()

def loads(blob):
    """Safely deserialize a SQLite blob (UTF-8 JSON or legacy restricted pickle)."""
    if blob is None or blob == b'' or blob == '':
        return {}
    if isinstance(blob, (dict, list)):
        return blob
    if isinstance(blob, (bytes, bytearray)):
        # Pickle protocols 2..5 start with 0x80
        if blob[:1] == b'\x80':
            return _SafeUnpickler(io.BytesIO(blob)).load()
        try:
            decoded = blob.decode('utf-8')
        except UnicodeDecodeError:
            return _SafeUnpickler(io.BytesIO(blob)).load()
        parsed = control.loads_json(decoded, default=_JSON_PARSE_MISS)
        if parsed is not _JSON_PARSE_MISS:
            return parsed
        return _SafeUnpickler(io.BytesIO(blob)).load()
    if isinstance(blob, str):
        parsed = control.loads_json(blob, default=_JSON_PARSE_MISS)
        if parsed is not _JSON_PARSE_MISS:
            return parsed
        return _SafeUnpickler(io.BytesIO(blob.encode('latin-1'))).load()
    return {}

_thread_local = _sqlite_pool._thread_local

_conns_lock = _sqlite_pool._conns_lock

_all_thread_conns = _sqlite_pool._all_thread_conns

_dict_factory = _sqlite_pool.dict_factory

_get_thread_conns = _sqlite_pool.get_thread_conns

_is_db_corruption_error = _sqlite_pool.is_db_corruption_error

execute_write_with_retry = _sqlite_pool.execute_write_with_retry

def prune_dead_thread_connections():
    """Close and remove SQLite connections belonging to worker threads that have exited."""
    _sqlite_pool.prune_dead_thread_connections(log_fn=control.log)

def shrink_thread_connections():
    """Execute PRAGMA shrink_memory on open thread-local SQLite connections."""
    fn = getattr(_sqlite_pool, 'shrink_thread_connections', None)
    if callable(fn):
        return fn(log_fn=control.log)
    return 0


def close_thread_connections(path=None):
    """Close cached SQLite connections for the current thread and prune dead worker threads."""
    _sqlite_pool.close_thread_connections(path=path, log_fn=control.log)

def close_all_connections(path=None):
    """Close cached SQLite connections across all threads in this interpreter."""
    _sqlite_pool.close_all_connections(path=path, log_fn=control.log)

atexit.register(close_all_connections)

def _quarantine_and_recover_db(path):
    if not path:
        return
    abs_path = os.path.abspath(path)
    _db().close_thread_connections(abs_path)
    ts = int(time.time())
    control.log(f"CRITICAL: SQLite database corruption detected on {abs_path}. Quarantining database.", level='error')
    for ext in ('', '-wal', '-shm', '-journal'):
        f = abs_path + ext
        if os.path.exists(f):
            try:
                os.rename(f, f"{f}.corrupt.{ts}")
            except OSError as oe:
                control.log(f"Failed to quarantine {f}: {oe}", level='warning')

    cache_path = os.path.abspath(control.cacheFile) if getattr(control, 'cacheFile', None) else ''
    search_path = os.path.abspath(control.searchHistoryDB) if getattr(control, 'searchHistoryDB', None) else ''
    malsync_path = os.path.abspath(control.malSyncDB) if getattr(control, 'malSyncDB', None) else ''
    mapping_path = os.path.abspath(control.mappingDB) if getattr(control, 'mappingDB', None) else ''

    try:
        stale_prefixes = (f"{path}:", f"{abs_path}:")
        for ready_tag in list(_db()._tables_ready):
            if ready_tag.startswith(stale_prefixes):
                _db()._tables_ready.discard(ready_tag)
        if abs_path == cache_path:
            _db()._tables_ready.discard(f"{control.cacheFile}:cache")
            _db()._init_cache_table()
            control.log("Auto-recovery: Re-initialized cache.db schema", level='info')
        elif abs_path == search_path:
            _db()._tables_ready.discard(f"{control.searchHistoryDB}:search_tables")
            _db()._ensure_search_tables()
            control.log("Auto-recovery: Re-initialized search.db schema", level='info')
        elif abs_path == malsync_path:
            from resources.lib.ui.database_sync import SyncDatabase
            SyncDatabase()
            control.log("Auto-recovery: Re-initialized malSync.db schema", level='info')
        elif abs_path == mapping_path:
            control.log("Auto-recovery: mappings.db quarantined; will be restored on next service sync", level='info')
    except Exception as re:
        control.log(f"Auto-recovery schema recreation error for {abs_path}: {re}", level='error')

def _resolve_mmap_size_bytes():
    """Return SQLite mmap_size in bytes; disabled (0) on low-memory / 32-bit hardware (C-37)."""
    if control.is_low_memory():
        return 0
    mmap_setting_mb = control.getInt('db.sqlite.mmap_size_mb') or 32
    return max(0, int(mmap_setting_mb)) * 1048576

class SQL:
    """Thread-local pooled SQLite context manager with optimized PRAGMAs.

    WAL journal mode allows concurrent readers without locking.
    isolation_level=None enables autocommit for faster writes.

    Usage::

        with SQL(db_path) as cursor:
            cursor.execute('SELECT ...')
            cursor.connection.commit()   # needed for writes
    """

    def __init__(self, path, timeout=30, is_readonly=None):
        self.path = path
        self.timeout = timeout
        self._conn = None
        self._cursor = None
        abs_path = os.path.abspath(self.path) if self.path else ''
        info_path = os.path.abspath(control.infoDB) if getattr(control, 'infoDB', None) else ''
        mapping_path = os.path.abspath(control.mappingDB) if getattr(control, 'mappingDB', None) else ''
        self.is_readonly = (abs_path in (info_path, mapping_path)) if is_readonly is None else bool(is_readonly)

    def __enter__(self):
        abs_path = os.path.abspath(self.path)
        info_path = os.path.abspath(control.infoDB) if getattr(control, 'infoDB', None) else ''
        mapping_path = os.path.abspath(control.mappingDB) if getattr(control, 'mappingDB', None) else ''
        if not self.is_readonly and abs_path in (info_path, mapping_path):
            self.is_readonly = True
        is_readonly = self.is_readonly

        if not is_readonly and not xbmcvfs.exists(control.dataPath):
            xbmcvfs.mkdirs(control.dataPath)

        cache_key = (abs_path, is_readonly)

        for attempt in range(2):
            conns = _get_thread_conns()
            st_ino = None
            if os.path.exists(abs_path):
                try:
                    st_ino = os.stat(abs_path).st_ino
                except OSError:
                    st_ino = None

            with _conns_lock:
                if cache_key in conns:
                    cached_conn, cached_ino = conns[cache_key]
                    if st_ino is None or (cached_ino is not None and st_ino != cached_ino):
                        conns.pop(cache_key, None)
                        _close_or_defer = getattr(_sqlite_pool, '_close_or_defer', None)
                        if _close_or_defer is not None:
                            _close_or_defer(cached_conn, log_fn=control.log, label="cached db close error")
                        else:
                            try:
                                cached_conn.close()
                            except (dbapi2.Error, OSError) as e:
                                control.log(f"cached db close error: {e}", 'debug')

            _acquire = getattr(_sqlite_pool, 'acquire_connection', None)
            _release = getattr(_sqlite_pool, 'release_connection', None)
            acquired_conn = None
            try:
                with _conns_lock:
                    existing = conns.get(cache_key)
                    if existing is not None:
                        acquired_conn = existing[0]
                        if _acquire is not None:
                            _acquire(acquired_conn)

                if acquired_conn is None:
                    low_mem = control.is_low_memory()
                    mem_pressure = low_mem and (control.getGlobalProp(control._MEMORY_PRESSURE_PROP) == 'true')
                    if not is_readonly:
                        cache_mb = control.getInt('db.sqlite.cache_size_mb') or (16 if low_mem else 32)
                        temp_store_ram = control.getBool('db.sqlite.temp_store_ram', default=True)
                        if mem_pressure:
                            cache_mb = min(int(cache_mb), 4)
                            temp_store_ram = False
                    else:
                        cache_mb = 0
                        temp_store_ram = False
                    conn = _sqlite_pool.open_sqlite_connection(
                        self.path,
                        timeout=self.timeout,
                        is_readonly=is_readonly,
                        synchronous=control.getSetting('db.sqlite.synchronous') if not is_readonly else '1',
                        cache_mb=cache_mb,
                        mmap_size_bytes=_resolve_mmap_size_bytes() if not is_readonly else 0,
                        temp_store_ram=temp_store_ram,
                        low_memory=low_mem,
                        log_fn=control.log,
                    )
                    if os.path.exists(abs_path):
                        try:
                            st_ino = os.stat(abs_path).st_ino
                        except OSError:
                            st_ino = None
                    with _conns_lock:
                        conns[cache_key] = (conn, st_ino)
                        acquired_conn = conn
                        if _acquire is not None:
                            _acquire(acquired_conn)

                self._conn = acquired_conn
                self._cursor = self._conn.cursor()
                return self._cursor
            except Exception as exc:
                if acquired_conn is not None and _release is not None:
                    _release(acquired_conn, log_fn=control.log)
                _db().close_thread_connections(self.path)
                self._conn = None
                self._cursor = None
                is_closed_err = isinstance(exc, dbapi2.ProgrammingError) and 'closed database' in str(exc).lower()
                if attempt == 0 and is_closed_err:
                    continue
                if attempt == 0 and _db()._is_db_corruption_error(exc):
                    _db()._quarantine_and_recover_db(self.path)
                    continue
                raise

    def __exit__(self, exc_type, exc_val, exc_tb):
        conn = self._conn
        try:
            try:
                if self._cursor is not None:
                    self._cursor.close()
            except dbapi2.Error as e:
                control.log(f"cursor close error: {e}", 'debug')

            if exc_type:
                try:
                    if conn is not None and getattr(conn, 'in_transaction', False):
                        conn.rollback()
                except dbapi2.Error as e:
                    control.log(f"db rollback error: {e}", 'debug')
                _db().close_thread_connections(self.path)

                if _db()._is_db_corruption_error(exc_val):
                    _db()._quarantine_and_recover_db(self.path)

                if exc_type is OperationalError:
                    import traceback
                    control.log('database OperationalError', level='error')
                    control.log(''.join(traceback.format_exception(
                        exc_type, exc_val, exc_tb)), level='error')
                    return False
                import traceback
                control.log('database error', level='error')
                control.log(''.join(traceback.format_exception(
                    exc_type, exc_val, exc_tb)), level='error')
            return False
        finally:
            self._cursor = None
            self._conn = None
            _release = getattr(_sqlite_pool, 'release_connection', None)
            if conn is not None and _release is not None:
                _release(conn, log_fn=control.log)

_tables_ready = set()

_tables_ready_lock = threading.RLock()

def _ensure_table(db_path, name, ddl):
    """Run *ddl* only the first time (*db_path*, *name*) is seen."""
    tag = f"{db_path}:{name}"
    if tag in _db()._tables_ready:
        return
    with _db()._tables_ready_lock:
        if tag in _db()._tables_ready:
            return
        with _db().SQL(db_path) as cur:
            cur.execute(ddl)
            cur.connection.commit()
        _db()._tables_ready.add(tag)

_VALID_SYNC_TABLES = frozenset({'shows', 'episodes', 'shows_meta', 'show_data'})

_IDENTIFIER_RE = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')

def _validate_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return name

verify_sqlite_integrity = _sqlite_pool.verify_sqlite_integrity
