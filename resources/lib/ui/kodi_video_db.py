# -*- coding: utf-8 -*-
"""
    Kanso Add-on - Read-Only Kodi MyVideos Database Helper
    Extracted from ui/player.py (Wave 1) to unify Kodi 22 dynamic video DB
    resolution (`control.get_database_name('video')`) with highest-numbered
    `MyVideos<NNN>.db` fallback and strictly read-only SQLite URI (`?mode=ro`)
    queries for persisted per-file subtitle delay.
"""

import os
import re
import sqlite3
from pathlib import Path

import xbmcvfs
from resources.lib.ui import control

KODI_VIDEO_DB_RE = re.compile(r'^MyVideos(\d+)\.db$', re.IGNORECASE)

BOOKMARK_TYPE_STANDARD = 0

BOOKMARK_BADGE_FILES = {
    'intro_start': 'bookmark_intro_start.png',
    'intro_end': 'bookmark_episode.png',
    'outro_start': 'bookmark_outro_start.png',
    'outro_end': 'bookmark_outro_end.png',
    'recap_start': 'bookmark_recap.png',
    'recap_end': 'bookmark_recap.png',
    'post_credits': 'bookmark_post_credits.png',
}

KANSO_BOOKMARK_THUMB_PATTERNS = (
    '%/resources/images/bookmarks/bookmark_%.png',
    '%\\resources\\images\\bookmarks\\bookmark_%.png',
)
OTAKU_BOOKMARK_THUMB_PATTERNS = KANSO_BOOKMARK_THUMB_PATTERNS


def get_bookmark_badge_path(kind):
    """Return absolute path to the bundled 16:9 PNG badge for a bookmark kind."""
    fname = BOOKMARK_BADGE_FILES.get(str(kind or '').strip().lower())
    if not fname:
        return ''
    return os.path.join(control.IMAGES_PATH, 'bookmarks', fname)


def split_kodi_video_path(file_url):
    """Split a media URL/path into (strPath, strFilename) matching Kodi's CVideoDatabase::SplitPath.

    Mirrors xbmc/video/VideoDatabase.cpp SplitPath() + URIUtils::Split() + URIUtils::AddSlashAtEnd():
    - plugin:// URLs store base path (without ?query, trailing '/') in strPath and full URL in strFilename.
    - HTTP(S)/VFS URLs split at the last '/' or '\\', strip trailing '?...'/'|...' from strFilename,
      ensure a trailing '/' before '|protocol_options', and preserve '|protocol_options' on strPath.
    """
    raw = str(file_url or '').strip()
    if not raw:
        return '', ''

    low = raw.lower()
    if low.startswith('plugin://'):
        base_no_opts = raw.split('?', 1)[0]
        if '?' in raw:
            str_path = base_no_opts
        else:
            sep_idx = base_no_opts.rfind('/')
            str_path = base_no_opts[:sep_idx + 1] if sep_idx >= 0 else base_no_opts
        if str_path and not str_path.endswith('/'):
            str_path += '/'
        return str_path, raw

    is_url = '://' in raw
    proto_opts = ''
    if is_url and '|' in raw:
        url_body, proto_opts = raw.split('|', 1)
    else:
        url_body = raw

    sep_idx = -1
    for i in range(len(raw) - 1, -1, -1):
        ch = raw[i]
        if ch in ('/', '\\') or (ch == ':' and i == 1):
            sep_idx = i
            break

    if sep_idx >= 0:
        str_path = raw[:sep_idx + 1]
        str_filename = raw[sep_idx + 1:]
    else:
        str_path = ''
        str_filename = raw

    if is_url:
        # Match URIUtils::Split stripping from last '?' or '|' on filename
        last_q = str_filename.rfind('?')
        last_p = str_filename.rfind('|')
        cut = max(last_q, last_p)
        if cut >= 0:
            str_filename = str_filename[:cut]

        # Ensure strPath comes from url_body cleanly when protocol options contain '/'
        if proto_opts:
            body_sep = max(url_body.rfind('/'), url_body.rfind('\\'))
            if body_sep >= 0:
                str_path = url_body[:body_sep + 1]
                if not str_filename:
                    fn = url_body[body_sep + 1:]
                    q_pos = fn.rfind('?')
                    str_filename = fn[:q_pos] if q_pos >= 0 else fn
            if str_path and not str_path.endswith('/'):
                str_path += '/'
            str_path = f"{str_path}|{proto_opts}"
        elif str_path and not str_path.endswith('/'):
            str_path += '/'
    elif str_path and not (str_path.endswith('/') or str_path.endswith('\\')):
        str_path += '\\' if '\\' in str_path else '/'

    return str_path, str_filename


def _has_required_bookmark_tables(cur):
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('path', 'files', 'bookmark')"
    ).fetchall()
    return len({r[0] for r in rows}) == 3


def sync_kodi_bookmarks(
    stream_url,
    entries,
    total_time=0.0,
    db_path=None,
    find_db_fn=None,
    timeout=1.5,
):
    """Write Kanso Intro/Outro/Recap/Post-Credits entries as CBookmark::STANDARD (type=0) rows
    in Kodi's active MyVideos<NNN>.db.

    Strictly isolated from type=1 (RESUME), type=2 (EPISODE), and user-created manual type=0 rows.
    Uses a short BEGIN IMMEDIATE transaction and fails gracefully as a no-op if the database is
    absent (e.g. MariaDB/MySQL), read-only, or locked.
    """
    if not stream_url or not entries:
        return []

    str_path, str_filename = split_kodi_video_path(stream_url)
    if not str_path or not str_filename:
        return []

    finder = find_db_fn or find_kodi_video_db
    target_db = db_path or finder()
    if not target_db or not os.path.isfile(target_db):
        return []

    total_sec = max(0.0, float(total_time or 0.0))
    inserted_ids = []
    conn = None
    in_tx = False
    try:
        conn = sqlite3.connect(os.path.abspath(target_db), timeout=float(timeout), isolation_level=None)
        cur = conn.cursor()
        if not _has_required_bookmark_tables(cur):
            return []

        cur.execute("BEGIN IMMEDIATE")
        in_tx = True

        row = cur.execute("SELECT idPath FROM path WHERE strPath = ?", (str_path,)).fetchone()
        if row is not None:
            id_path = int(row[0])
        else:
            cur.execute("INSERT INTO path (strPath) VALUES (?)", (str_path,))
            id_path = int(cur.lastrowid)

        row = cur.execute(
            "SELECT idFile FROM files WHERE idPath = ? AND strFilename = ?",
            (id_path, str_filename),
        ).fetchone()
        if row is not None:
            id_file = int(row[0])
        else:
            cur.execute(
                "INSERT INTO files (idPath, strFilename) VALUES (?, ?)",
                (id_path, str_filename),
            )
            id_file = int(cur.lastrowid)

        # Idempotent replace: remove only prior Kanso-owned type=0 rows for this idFile
        cur.execute(
            "DELETE FROM bookmark WHERE idFile = ? AND type = ? AND (thumbNailImage LIKE ? OR thumbNailImage LIKE ?)",
            (id_file, BOOKMARK_TYPE_STANDARD, KANSO_BOOKMARK_THUMB_PATTERNS[0], KANSO_BOOKMARK_THUMB_PATTERNS[1]),
        )

        # Preserve any user-created manual type=0 bookmarks already on this file
        existing_user_times = [
            float(r[0])
            for r in cur.execute(
                "SELECT timeInSeconds FROM bookmark WHERE idFile = ? AND type = ?",
                (id_file, BOOKMARK_TYPE_STANDARD),
            ).fetchall()
            if r and r[0] is not None
        ]

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                t_sec = round(float(entry.get('time', 0.0) or 0.0), 2)
            except (TypeError, ValueError):
                continue
            if t_sec <= 0.0:
                continue
            if any(abs(ut - t_sec) <= 0.5 for ut in existing_user_times):
                continue
            thumb = str(entry.get('thumb') or get_bookmark_badge_path(entry.get('kind', '')) or '')
            eff_total = total_sec if total_sec > t_sec else max(total_sec, round(t_sec + 60.0, 2))
            cur.execute(
                "INSERT INTO bookmark (idFile, timeInSeconds, totalTimeInSeconds, thumbNailImage, player, playerState, type) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (id_file, t_sec, eff_total, thumb, 'VideoPlayer', '', BOOKMARK_TYPE_STANDARD),
            )
            if cur.lastrowid is not None:
                inserted_ids.append(int(cur.lastrowid))

        cur.execute("COMMIT")
        in_tx = False
        return inserted_ids
    except Exception as e:
        if conn is not None and in_tx:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        control.log(f"Player: MyVideos bookmark sync skipped/failed: {e}", 'debug')
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def cleanup_kodi_bookmarks(
    bookmark_ids=None,
    sweep_orphans=True,
    db_path=None,
    find_db_fn=None,
    timeout=1.5,
):
    """Remove only Kanso-created CBookmark::STANDARD (type=0) rows from MyVideos<NNN>.db.

    Never touches type=1 (RESUME), type=2 (EPISODE), user-created type=0 rows, or files/path rows.
    """
    clean_ids = []
    for raw_id in (bookmark_ids or ()):
        try:
            clean_ids.append(int(raw_id))
        except (TypeError, ValueError):
            continue

    if not clean_ids and not sweep_orphans:
        return 0

    finder = find_db_fn or find_kodi_video_db
    target_db = db_path or finder()
    if not target_db or not os.path.isfile(target_db):
        return 0

    deleted = 0
    conn = None
    in_tx = False
    try:
        conn = sqlite3.connect(os.path.abspath(target_db), timeout=float(timeout), isolation_level=None)
        cur = conn.cursor()
        if not _has_required_bookmark_tables(cur):
            return 0

        cur.execute("BEGIN IMMEDIATE")
        in_tx = True

        if clean_ids:
            placeholders = ','.join('?' for _ in clean_ids)
            cur.execute(
                f"DELETE FROM bookmark WHERE type = ? AND idBookmark IN ({placeholders})",
                [BOOKMARK_TYPE_STANDARD] + clean_ids,
            )
            deleted += max(0, int(cur.rowcount or 0))

        if sweep_orphans:
            cur.execute(
                "DELETE FROM bookmark WHERE type = ? AND (thumbNailImage LIKE ? OR thumbNailImage LIKE ?)",
                (BOOKMARK_TYPE_STANDARD, KANSO_BOOKMARK_THUMB_PATTERNS[0], KANSO_BOOKMARK_THUMB_PATTERNS[1]),
            )
            deleted += max(0, int(cur.rowcount or 0))

        cur.execute("COMMIT")
        in_tx = False
        return deleted
    except Exception as e:
        if conn is not None and in_tx:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        control.log(f"Player: MyVideos bookmark cleanup skipped/failed: {e}", 'debug')
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def find_kodi_video_db(db_dir=None, get_db_name_fn=None):
    """Return absolute path to the active Kodi MyVideos<NNN>.db, or None.

    When ``db_dir`` is omitted (normal runtime) or ``get_db_name_fn`` is
    explicitly supplied, queries Kodi 22's ``control.get_database_name('video')``
    first and validates that the resolved filename exists inside
    ``special://database/``. Falls back to scanning for the highest-numbered
    ``MyVideos<NNN>.db`` file in the target directory.
    """
    try:
        target_dir = db_dir or xbmcvfs.translatePath('special://database/')
    except Exception:
        target_dir = ''
    if not target_dir or not os.path.isdir(target_dir):
        return None

    # 1. Prefer Kodi 22 C++/JSON-RPC active database name when querying default DB dir
    if db_dir is None or get_db_name_fn is not None:
        resolver = get_db_name_fn or control.get_database_name
        try:
            db_name = str(resolver('video') or '').strip()
        except Exception:
            db_name = ''
        if db_name:
            candidates = [db_name] if db_name.lower().endswith('.db') else [f"{db_name}.db", db_name]
            for cand in candidates:
                if os.path.basename(cand) == cand:
                    full_path = os.path.join(target_dir, cand)
                    if os.path.isfile(full_path):
                        return full_path

    # 2. Fallback: scan target_dir for highest-numbered MyVideos<NNN>.db
    best_num = -1
    best_path = None
    try:
        for entry in os.listdir(target_dir):
            m = KODI_VIDEO_DB_RE.match(entry)
            if not m:
                continue
            num = int(m.group(1))
            full_path = os.path.join(target_dir, entry)
            if num > best_num and os.path.isfile(full_path):
                best_num = num
                best_path = full_path
    except OSError:
        return None
    return best_path


def read_subtitle_delay_ms(candidate_paths, db_path=None, find_db_fn=None):
    """Read Kodi's persisted per-file SubtitleDelay (ms) from MyVideos<NNN>.db via strictly
    read-only SQLite URI (?mode=ro). Returns int ms or None if unavailable/unset."""
    if not candidate_paths:
        return None
    norm_candidates = []
    seen = set()
    for raw in candidate_paths:
        val = str(raw or '').strip()
        if not val:
            continue
        for variant in (val, val.split('|', 1)[0].strip()):
            if variant and variant not in seen:
                seen.add(variant)
                norm_candidates.append(variant)
    if not norm_candidates:
        return None

    finder = find_db_fn or find_kodi_video_db
    target_db = db_path or finder()
    if not target_db or not os.path.isfile(target_db):
        return None

    conn = None
    try:
        abs_db = os.path.abspath(target_db)
        db_uri = f"{Path(abs_db).as_uri()}?mode=ro"
        conn = sqlite3.connect(db_uri, uri=True, timeout=1.0)
        cur = conn.cursor()
        placeholders = ','.join('?' for _ in norm_candidates)
        sql = (
            "SELECT s.SubtitleDelay "
            "FROM settings s "
            "JOIN files f ON f.idFile = s.idFile "
            "JOIN path p ON p.idPath = f.idPath "
            f"WHERE (p.strPath || f.strFilename) IN ({placeholders}) "
            f"   OR f.strFilename IN ({placeholders}) "
            "ORDER BY s.idFile DESC "
            "LIMIT 1"
        )
        row = cur.execute(sql, norm_candidates + norm_candidates).fetchone()
        if row is None or row[0] is None:
            return None
        return int(round(float(row[0]) * 1000.0))
    except Exception as e:
        control.log(f"Player: Read-only MyVideos SubtitleDelay lookup failed: {e}", 'debug')
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
