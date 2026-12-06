# -*- coding: utf-8 -*-
"""ui/db/jobs.py - Multipage Pre-Caching Queue, Scrobble Retry Queue & Playback Failover."""

import json
import re
import time

from resources.lib.ui import control
from resources.lib.ui.db import db as _db

def _init_multipage_jobs_table():
    _db()._ensure_table(
        control.cacheFile, 'multipage_jobs',
        'CREATE TABLE IF NOT EXISTS multipage_jobs ('
        'id INTEGER PRIMARY KEY AUTOINCREMENT, '
        'job_key TEXT UNIQUE, '
        'provider TEXT, '
        'browser_method TEXT, '
        'url_path TEXT, '
        'route TEXT, '
        'params TEXT, '
        'current_page INTEGER, '
        'target_page INTEGER, '
        'status TEXT, '
        'priority INTEGER DEFAULT 0, '
        'error_count INTEGER DEFAULT 0, '
        'last_error TEXT, '
        'created_at INTEGER, '
        'updated_at INTEGER)'
    )
    _db()._ensure_table(
        control.cacheFile, 'multipage_jobs_ix_status',
        'CREATE INDEX IF NOT EXISTS ix_multipage_jobs_status '
        'ON multipage_jobs (status, priority DESC, created_at ASC)'
    )
    _db()._ensure_table(
        control.cacheFile, 'multipage_jobs_ix_updated',
        'CREATE INDEX IF NOT EXISTS ix_multipage_jobs_updated '
        'ON multipage_jobs (updated_at)'
    )

def enqueue_multipage_job(provider, browser_method, url_path, request_params, target_page=20, priority=0, current_page=2):
    """Idempotently enqueue a multipage pre-cache job into multipage_jobs table.

    Returns job_id (str) or None on failure.
    """
    _init_multipage_jobs_table()
    now = int(time.time())

    if isinstance(request_params, (dict, list)):
        params_str = json.dumps(request_params, sort_keys=True)
    else:
        params_str = str(request_params or '')

    route = str(url_path or browser_method or '')
    job_key = f"{provider}:{browser_method}:{url_path}:{_db().generate_md5(params_str)}"

    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute(
                "SELECT id, status, current_page, target_page FROM multipage_jobs WHERE job_key=?",
                (job_key,)
            )
            existing = cur.fetchone()
            if existing:
                job_id = existing['id']
                existing_target = existing['target_page'] or 0
                existing_status = existing['status']

                if existing_status in ('pending', 'running'):
                    if target_page > existing_target:
                        cur.execute(
                            "UPDATE multipage_jobs SET target_page=?, updated_at=? WHERE id=?",
                            (int(target_page), now, job_id)
                        )
                        cur.connection.commit()
                    return str(job_id)
                elif existing_status in ('completed', 'failed'):
                    cur_page = existing['current_page'] or 1
                    if target_page > cur_page or existing_status == 'failed':
                        cur.execute(
                            "UPDATE multipage_jobs SET status='pending', target_page=?, error_count=0, last_error=NULL, updated_at=? WHERE id=?",
                            (int(target_page), now, job_id)
                        )
                        cur.connection.commit()
                    return str(job_id)
                return str(job_id)

            cur.execute(
                "INSERT INTO multipage_jobs "
                "(job_key, provider, browser_method, url_path, route, params, current_page, target_page, status, priority, error_count, last_error, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, 0, NULL, ?, ?)",
                (job_key, str(provider), str(browser_method), str(url_path), route, params_str, int(current_page), int(target_page), int(priority), now, now)
            )
            cur.connection.commit()
            return str(cur.lastrowid)
    except Exception as e:
        control.log(f"enqueue_multipage_job error: {e}", level='error')
        return None

def dequeue_multipage_job(provider=None):
    """Atomically transitions highest priority pending job to 'running' with timestamp.

    Returns job dict or None.
    """
    _init_multipage_jobs_table()
    now = int(time.time())
    try:
        with _db().SQL(control.cacheFile) as cur:
            if provider:
                cur.execute(
                    "SELECT * FROM multipage_jobs WHERE status='pending' AND provider=? ORDER BY priority DESC, created_at ASC LIMIT 1",
                    (provider,)
                )
            else:
                cur.execute(
                    "SELECT * FROM multipage_jobs WHERE status='pending' ORDER BY priority DESC, created_at ASC LIMIT 1"
                )
            job = cur.fetchone()
            if not job:
                return None

            job_id = job['id']
            cur.execute(
                "UPDATE multipage_jobs SET status='running', updated_at=? WHERE id=? AND status='pending'",
                (now, job_id)
            )
            if cur.rowcount > 0:
                cur.connection.commit()
                job_dict = dict(job)
                job_dict['status'] = 'running'
                job_dict['updated_at'] = now
                if 'job_id' not in job_dict and 'id' in job_dict:
                    job_dict['job_id'] = job_dict['id']
                if 'request_params' not in job_dict and 'params' in job_dict:
                    job_dict['request_params'] = job_dict['params']
                return job_dict
            cur.connection.commit()
    except Exception as e:
        control.log(f"dequeue_multipage_job error: {e}", level='error')
    return None

def update_multipage_job_progress(job_id, current_page):
    """Update current_page and updated_at heartbeat for job."""
    _init_multipage_jobs_table()
    now = int(time.time())
    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute(
                "UPDATE multipage_jobs SET current_page=?, updated_at=? WHERE id=?",
                (int(current_page), now, int(job_id))
            )
            cur.connection.commit()
            return cur.rowcount > 0
    except Exception as e:
        control.log(f"update_multipage_job_progress error: {e}", level='error')
        return False

def mark_multipage_job_done(job_id):
    """Mark job status as 'completed'."""
    _init_multipage_jobs_table()
    now = int(time.time())
    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute(
                "UPDATE multipage_jobs SET status='completed', updated_at=? WHERE id=?",
                (now, int(job_id))
            )
            cur.connection.commit()
            return cur.rowcount > 0
    except Exception as e:
        control.log(f"mark_multipage_job_done error: {e}", level='error')
        return False

def mark_multipage_job_failed(job_id, error=None, max_retries=3):
    """Increment error count. If error_count >= max_retries, mark 'failed', else reset to 'pending'."""
    _init_multipage_jobs_table()
    now = int(time.time())
    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute("SELECT error_count FROM multipage_jobs WHERE id=?", (int(job_id),))
            row = cur.fetchone()
            if not row:
                return False
            error_count = (row['error_count'] or 0) + 1
            new_status = 'failed' if error_count >= max_retries else 'pending'
            err_str = str(error) if error is not None else None
            cur.execute(
                "UPDATE multipage_jobs SET status=?, error_count=?, last_error=?, updated_at=? WHERE id=?",
                (new_status, error_count, err_str, now, int(job_id))
            )
            cur.connection.commit()
            return cur.rowcount > 0
    except Exception as e:
        control.log(f"mark_multipage_job_failed error: {e}", level='error')
        return False

def prune_stale_multipage_jobs(max_age_seconds=86400, running_timeout=300):
    """Reset stale running jobs (>running_timeout) to 'pending' and delete completed/failed jobs older than max_age_seconds.

    Returns total affected rows count.
    """
    _init_multipage_jobs_table()
    now = int(time.time())
    stale_running_cutoff = now - int(running_timeout)
    stale_purge_cutoff = now - int(max_age_seconds)
    total_affected = 0
    try:
        with _db().SQL(control.cacheFile) as cur:
            cur.execute(
                "UPDATE multipage_jobs SET status='pending', updated_at=? WHERE status='running' AND updated_at < ?",
                (now, stale_running_cutoff)
            )
            total_affected += cur.rowcount

            cur.execute(
                "DELETE FROM multipage_jobs WHERE status IN ('completed', 'failed') AND updated_at < ?",
                (stale_purge_cutoff,)
            )
            total_affected += cur.rowcount
            cur.connection.commit()
    except Exception as e:
        control.log(f"prune_stale_multipage_jobs error: {e}", level='error')
    return total_affected

def _ensure_scrobble_retry_queue_table():
    cache_key = f"{control.malSyncDB}:scrobble_retry_queue"
    if cache_key in _db()._tables_ready:
        return
    with _db().SQL(control.malSyncDB) as cur:
        cur.execute(
            'CREATE TABLE IF NOT EXISTS scrobble_retry_queue ('
            'id INTEGER PRIMARY KEY AUTOINCREMENT, '
            'service TEXT NOT NULL, '
            'action TEXT NOT NULL, '
            'mal_id INTEGER NOT NULL, '
            'episode INTEGER DEFAULT 0, '
            'status TEXT DEFAULT "", '
            'score INTEGER DEFAULT 0, '
            'attempts INTEGER DEFAULT 0, '
            'next_retry_at INTEGER NOT NULL, '
            'last_error TEXT DEFAULT "", '
            'created_at INTEGER NOT NULL, '
            'UNIQUE(service, action, mal_id))'
        )
        cur.connection.commit()
    _db()._tables_ready.add(cache_key)

def enqueue_scrobble_retry(service_name, action, mal_id, episode=0, status='', score=0, error='', delay_seconds=60, retry_after=None):
    """Insert or update a pending watchlist scrobble retry entry with Retry-After and exponential backoff."""
    if not service_name or not action or not mal_id or not str(mal_id).isdigit():
        return False
    _ensure_scrobble_retry_queue_table()
    now = int(time.time())
    base_delay = max(0, int(delay_seconds if delay_seconds is not None else 60))
    if retry_after is None and error:
        m = re.search(r'retry[-_ ]?after[:=\s]+(\d+(?:\.\d+)?)', str(error), re.IGNORECASE)
        if m:
            retry_after = float(m.group(1))
    retry_after_sec = None
    if retry_after is not None:
        try:
            retry_after_sec = min(3600, max(0, int(float(retry_after))))
        except (ValueError, TypeError):
            retry_after_sec = None
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute(
                'SELECT attempts FROM scrobble_retry_queue WHERE service=? AND action=? AND mal_id=?',
                (str(service_name), str(action), int(mal_id)),
            )
            existing = cur.fetchone()
            attempts = (int(existing.get('attempts') or 0) + 1) if existing else 1
            backoff = min(3600, base_delay * (2 ** max(0, attempts - 1)))
            if retry_after_sec is not None:
                backoff = max(backoff, retry_after_sec)
            next_retry = now + backoff
            _db().execute_write_with_retry(
                cur,
                'INSERT OR REPLACE INTO scrobble_retry_queue '
                '(service, action, mal_id, episode, status, score, attempts, next_retry_at, last_error, created_at) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    str(service_name),
                    str(action),
                    int(mal_id),
                    int(episode or 0),
                    str(status or ''),
                    int(score or 0),
                    attempts,
                    next_retry,
                    str(error or '')[:256],
                    now,
                ),
            )
            cur.connection.commit()
            return True
    except Exception as e:
        control.log(f"enqueue_scrobble_retry error: {e}", level='error')
        return False

def get_due_scrobble_retries(now_ts=None, limit=25):
    """Fetch pending scrobble retry items due at or before now_ts."""
    _ensure_scrobble_retry_queue_table()
    now = int(now_ts if now_ts is not None else time.time())
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute(
                'SELECT * FROM scrobble_retry_queue WHERE next_retry_at <= ? ORDER BY next_retry_at ASC LIMIT ?',
                (now, int(limit or 25)),
            )
            return cur.fetchall() or []
    except Exception as e:
        control.log(f"get_due_scrobble_retries error: {e}", level='warning')
        return []

def list_scrobble_retry_queue():
    """Return all queued scrobble retry entries for telemetry inspection."""
    _ensure_scrobble_retry_queue_table()
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute('SELECT * FROM scrobble_retry_queue ORDER BY next_retry_at ASC')
            return cur.fetchall() or []
    except Exception as e:
        control.log(f"list_scrobble_retry_queue error: {e}", level='warning')
        return []

def remove_scrobble_retry(service_name, action, mal_id):
    """Remove a completed or expired scrobble retry entry."""
    _ensure_scrobble_retry_queue_table()
    try:
        with _db().SQL(control.malSyncDB) as cur:
            cur.execute(
                'DELETE FROM scrobble_retry_queue WHERE service=? AND action=? AND mal_id=?',
                (str(service_name), str(action), int(mal_id)),
            )
            cur.connection.commit()
            return cur.rowcount > 0
    except Exception as e:
        control.log(f"remove_scrobble_retry error: {e}", level='warning')
        return False

def _pb_failover_key(mal_id, episode):
    return f"otaku_pb_failover_{mal_id}_{episode}"

def save_playback_failover_context(mal_id, episode, payload):
    """Store compact ordered source candidates and params in cache.db for mid-stream NF-11 failover."""
    if not mal_id or not isinstance(payload, dict):
        return False
    ep = str(episode if episode is not None else 1)
    try:
        slim_sources = []
        for s in (payload.get('sources') or [])[:30]:
            if not isinstance(s, dict):
                continue
            slim_sources.append({
                'provider': s.get('provider', ''),
                'type': s.get('type', ''),
                'debrid_provider': s.get('debrid_provider', ''),
                'hash': s.get('hash', ''),
                'magnet': s.get('magnet', ''),
                'release_title': s.get('release_title', ''),
                'name': s.get('name', ''),
                'quality': s.get('quality', 0),
                'info': list(s.get('info') or []),
                'size': s.get('size', ''),
                'filename': s.get('filename', ''),
                'episode_re': s.get('episode_re', ''),
                'subs': list(s.get('subs') or [])[:4] if s.get('subs') else [],
            })
        doc = {
            'mal_id': str(mal_id),
            'episode': ep,
            'candidate_index': int(payload.get('candidate_index') or 0),
            'active_url': str(payload.get('active_url') or ''),
            'active_host': str(payload.get('active_host') or ''),
            'debrid_provider': str(payload.get('debrid_provider') or ''),
            'media_type': str(payload.get('media_type') or 'episode'),
            'sources': slim_sources,
            'saved_at': int(time.time()),
        }
        _db().cache_insert(_pb_failover_key(mal_id, ep), json.dumps(doc))
        return True
    except Exception as e:
        control.log(f"save_playback_failover_context error: {e}", level='debug')
        return False

def get_playback_failover_context(mal_id, episode, max_age_seconds=14400):
    """Retrieve stored mid-stream failover context from cache.db if fresh."""
    if not mal_id:
        return None
    ep = str(episode if episode is not None else 1)
    try:
        row = _db().cache_get(_pb_failover_key(mal_id, ep))
        if not row or not row.get('value'):
            return None
        doc = control.loads_json(row['value'], default={})
        if not isinstance(doc, dict) or not doc.get('sources'):
            return None
        saved_at = int(doc.get('saved_at') or 0)
        if saved_at and (time.time() - saved_at) > max_age_seconds:
            return None
        return doc
    except Exception:
        return None
