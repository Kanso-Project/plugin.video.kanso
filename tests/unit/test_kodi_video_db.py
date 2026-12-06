# Standardized Otaku Test Bootstrap
import os
import sys

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # Centralized Kodi mock harness  # noqa: F401

import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from resources.lib.ui import control, kodi_video_db, player


def _build_video_db(path, rows=()):
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE path (idPath INTEGER PRIMARY KEY, strPath TEXT)")
        conn.execute("CREATE TABLE files (idFile INTEGER PRIMARY KEY, idPath INTEGER, strFilename TEXT)")
        conn.execute("CREATE TABLE settings (idFile INTEGER PRIMARY KEY, SubtitleDelay REAL)")
        for idx, (str_path, filename, delay) in enumerate(rows, start=1):
            conn.execute("INSERT INTO path VALUES (?, ?)", (idx, str_path))
            conn.execute("INSERT INTO files VALUES (?, ?, ?)", (idx, idx, filename))
            conn.execute("INSERT INTO settings VALUES (?, ?)", (idx, delay))
        conn.commit()
    finally:
        conn.close()


class TestKodiVideoDb(unittest.TestCase):
    """Wave 1 unit tests for ui/kodi_video_db.py and ui/player.py re-export continuity."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='otaku_kvdb_test_')

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ── Re-export continuity ──────────────────────────────────────────────

    def test_player_reexports_kodi_video_db_symbols(self):
        """player.py must expose _KODI_VIDEO_DB_RE and _find_latest_kodi_video_db directly."""
        self.assertIs(player._KODI_VIDEO_DB_RE, kodi_video_db.KODI_VIDEO_DB_RE)
        self.assertIs(player._find_latest_kodi_video_db, kodi_video_db.find_kodi_video_db)

    # ── find_kodi_video_db (Kodi 22 API preference + highest-number fallback + negative) ─

    def test_find_kodi_video_db_prefers_kodi22_database_name_when_present(self):
        """Happy: when get_database_name('video') resolves to an existing file in special://database/, use it."""
        db_131 = os.path.join(self.tmp_dir, 'MyVideos131.db')
        db_149 = os.path.join(self.tmp_dir, 'MyVideos149.db')
        _build_video_db(db_131)
        _build_video_db(db_149)

        with patch('xbmcvfs.translatePath', return_value=self.tmp_dir), \
             patch.object(control, 'get_database_name', return_value='MyVideos131'):
            found = kodi_video_db.find_kodi_video_db()
        self.assertEqual(found, db_131)

    def test_find_kodi_video_db_falls_back_to_highest_numbered_db_when_api_missing(self):
        """Edge: when get_database_name points to nonexistent file or raises, scan highest MyVideos<NNN>.db."""
        db_121 = os.path.join(self.tmp_dir, 'MyVideos121.db')
        db_136 = os.path.join(self.tmp_dir, 'MyVideos136.db')
        other_file = os.path.join(self.tmp_dir, 'Textures13.db')
        _build_video_db(db_121)
        _build_video_db(db_136)
        with open(other_file, 'wb') as fh:
            fh.write(b'')

        with patch('xbmcvfs.translatePath', return_value=self.tmp_dir), \
             patch.object(control, 'get_database_name', side_effect=RuntimeError('no api')):
            found = kodi_video_db.find_kodi_video_db()
        self.assertEqual(found, db_136)

    def test_find_kodi_video_db_rejects_path_traversal_name_from_api(self):
        """Negative: path traversal name returned by get_database_name must be rejected."""
        outside_db = os.path.join(self.tmp_dir, 'outside.db')
        nested_dir = os.path.join(self.tmp_dir, 'dbdir')
        os.makedirs(nested_dir, exist_ok=True)
        _build_video_db(outside_db)
        real_db = os.path.join(nested_dir, 'MyVideos131.db')
        _build_video_db(real_db)

        found = kodi_video_db.find_kodi_video_db(
            db_dir=nested_dir,
            get_db_name_fn=lambda _t: '../outside.db',
        )
        self.assertEqual(found, real_db)

    def test_find_kodi_video_db_returns_none_for_missing_or_empty_dir(self):
        """Negative: missing directory, translatePath exception, or dir with no MyVideos*.db returns None."""
        self.assertIsNone(kodi_video_db.find_kodi_video_db(db_dir=os.path.join(self.tmp_dir, 'nope')))
        self.assertIsNone(kodi_video_db.find_kodi_video_db(db_dir=self.tmp_dir))
        with patch('xbmcvfs.translatePath', side_effect=OSError('vfs error')):
            self.assertIsNone(kodi_video_db.find_kodi_video_db())

    def test_find_kodi_video_db_ignores_subdirectories_matching_pattern(self):
        """Negative: a directory named MyVideos999.db must be ignored in favor of actual files."""
        os.makedirs(os.path.join(self.tmp_dir, 'MyVideos999.db'), exist_ok=True)
        real_db = os.path.join(self.tmp_dir, 'MyVideos131.db')
        _build_video_db(real_db)
        self.assertEqual(kodi_video_db.find_kodi_video_db(db_dir=self.tmp_dir), real_db)

    # ── read_subtitle_delay_ms (happy + pipe-header stripping + read-only + negative) ─

    def test_read_subtitle_delay_ms_strips_kodi_pipe_headers_and_rounds_to_ms(self):
        """Happy: matches stripped stream URL (before |User-Agent=...) and rounds seconds to int ms."""
        db_file = os.path.join(self.tmp_dir, 'MyVideos136.db')
        _build_video_db(db_file, [
            ('https://cdn.example.com/anime/', 'ep01.mkv', -2.75),
        ])
        res = kodi_video_db.read_subtitle_delay_ms(
            ['https://cdn.example.com/anime/ep01.mkv|User-Agent=Kodi'],
            db_path=db_file,
        )
        self.assertEqual(res, -2750)

    def test_read_subtitle_delay_ms_honors_player_find_db_patch(self):
        """Continuity: patching player._find_latest_kodi_video_db intercepts player._read_kodi_subtitle_delay_ms."""
        db_file = os.path.join(self.tmp_dir, 'MyVideos136.db')
        _build_video_db(db_file, [('plugin://plugin.video.kanso/play/1/', '2', 1.25)])
        with patch.object(player, '_find_latest_kodi_video_db', return_value=db_file):
            res = player._read_kodi_subtitle_delay_ms(['plugin://plugin.video.kanso/play/1/2'])
        self.assertEqual(res, 1250)

    def test_read_subtitle_delay_ms_enforces_readonly_uri_and_closes_on_error(self):
        """Negative: corrupt DB or missing table returns None and uses ?mode=ro URI without leaking handles."""
        corrupt_db = os.path.join(self.tmp_dir, 'MyVideos136.db')
        conn = sqlite3.connect(corrupt_db)
        conn.execute("CREATE TABLE unrelated (id INTEGER)")
        conn.commit()
        conn.close()

        captured_uris = []
        orig_connect = sqlite3.connect

        def spy_connect(db_uri, *args, **kwargs):
            captured_uris.append((db_uri, kwargs.get('uri')))
            return orig_connect(db_uri, *args, **kwargs)

        with patch.object(kodi_video_db.sqlite3, 'connect', side_effect=spy_connect):
            res = kodi_video_db.read_subtitle_delay_ms(['ep01.mkv'], db_path=corrupt_db)

        self.assertIsNone(res)
        self.assertEqual(len(captured_uris), 1)
        self.assertTrue(captured_uris[0][0].endswith('?mode=ro'))
        self.assertTrue(captured_uris[0][1])

    def test_read_subtitle_delay_ms_negative_inputs_return_none(self):
        """Negative: empty/whitespace candidates, missing DB file, or NULL SubtitleDelay return None."""
        self.assertIsNone(kodi_video_db.read_subtitle_delay_ms([]))
        self.assertIsNone(kodi_video_db.read_subtitle_delay_ms(['', '   ', None]))
        self.assertIsNone(kodi_video_db.read_subtitle_delay_ms(['ep01.mkv'], db_path=os.path.join(self.tmp_dir, 'missing.db')))

        db_file = os.path.join(self.tmp_dir, 'MyVideos136.db')
        _build_video_db(db_file, [('plugin://x/', 'ep01.mkv', None)])
        self.assertIsNone(kodi_video_db.read_subtitle_delay_ms(['plugin://x/ep01.mkv'], db_path=db_file))
        self.assertIsNone(kodi_video_db.read_subtitle_delay_ms(['nonexistent.mkv'], db_path=db_file))

    # ── Kodi Bookmarks (CBookmark::STANDARD, type=0) sync & cleanup ──────

    @staticmethod
    def _build_bookmark_db(path):
        conn = sqlite3.connect(path)
        try:
            conn.execute("CREATE TABLE path (idPath INTEGER PRIMARY KEY, strPath TEXT)")
            conn.execute("CREATE TABLE files (idFile INTEGER PRIMARY KEY, idPath INTEGER, strFilename TEXT)")
            conn.execute("CREATE TABLE settings (idFile INTEGER PRIMARY KEY, SubtitleDelay REAL)")
            conn.execute(
                "CREATE TABLE bookmark ("
                "idBookmark INTEGER PRIMARY KEY, idFile INTEGER, timeInSeconds DOUBLE, "
                "totalTimeInSeconds DOUBLE, thumbNailImage TEXT, player TEXT, playerState TEXT, type INTEGER)"
            )
            conn.commit()
        finally:
            conn.close()

    def test_split_kodi_video_path_matches_kodi_video_database_rules(self):
        """Happy & edge: HTTPS URLs, query strings, pipe protocol options, plugin://, and local paths."""
        self.assertEqual(
            kodi_video_db.split_kodi_video_path('https://cdn.example.com/a/b/ep01.mkv'),
            ('https://cdn.example.com/a/b/', 'ep01.mkv'),
        )
        self.assertEqual(
            kodi_video_db.split_kodi_video_path('https://cdn.example.com/a/b/ep01.mkv?token=xyz'),
            ('https://cdn.example.com/a/b/', 'ep01.mkv'),
        )
        self.assertEqual(
            kodi_video_db.split_kodi_video_path('https://cdn.example.com/a/b/ep01.mkv|User-Agent=Kodi&Referer=https%3A%2F%2Fsite.com'),
            ('https://cdn.example.com/a/b/|User-Agent=Kodi&Referer=https%3A%2F%2Fsite.com', 'ep01.mkv'),
        )
        self.assertEqual(
            kodi_video_db.split_kodi_video_path('plugin://plugin.video.kanso/play/54743/4'),
            ('plugin://plugin.video.kanso/play/54743/', 'plugin://plugin.video.kanso/play/54743/4'),
        )
        self.assertEqual(
            kodi_video_db.split_kodi_video_path('plugin://plugin.video.kanso/play/54743/4?resume=100'),
            ('plugin://plugin.video.kanso/play/54743/4/', 'plugin://plugin.video.kanso/play/54743/4?resume=100'),
        )
        self.assertEqual(kodi_video_db.split_kodi_video_path(''), ('', ''))

    def test_get_bookmark_badge_path_resolves_bundled_pngs(self):
        """Every declared bookmark kind resolves to an existing bundled PNG badge (<16 KB)."""
        for kind in kodi_video_db.BOOKMARK_BADGE_FILES:
            badge_path = kodi_video_db.get_bookmark_badge_path(kind)
            self.assertTrue(os.path.isfile(badge_path), f"Missing badge PNG for {kind}: {badge_path}")
            self.assertLess(os.path.getsize(badge_path), 16384)
        self.assertEqual(kodi_video_db.get_bookmark_badge_path('unknown_kind'), '')

    def test_sync_and_cleanup_kodi_bookmarks_preserves_resume_and_user_bookmarks(self):
        """Happy & isolation: type=0 Otaku rows sync idempotently and clean up without touching type=1/2 or user rows."""
        db_file = os.path.join(self.tmp_dir, 'MyVideos150.db')
        self._build_bookmark_db(db_file)

        stream_url = 'https://cdn.example.com/dl/Dead_Mount_S01E16.mkv'
        # Pre-seed a resume bookmark (type=1), an episode bookmark (type=2), and a user manual bookmark (type=0)
        conn = sqlite3.connect(db_file)
        conn.execute("INSERT INTO path (idPath, strPath) VALUES (1, 'https://cdn.example.com/dl/')")
        conn.execute("INSERT INTO files (idFile, idPath, strFilename) VALUES (10, 1, 'Dead_Mount_S01E16.mkv')")
        conn.execute(
            "INSERT INTO bookmark VALUES (101, 10, 500.0, 1440.0, '', 'VideoPlayer', '', 1)"
        )
        conn.execute(
            "INSERT INTO bookmark VALUES (102, 10, 720.0, 1440.0, '/thumbs/ep.jpg', 'VideoPlayer', '', 2)"
        )
        conn.execute(
            "INSERT INTO bookmark VALUES (103, 10, 132.0, 1440.0, '/profile/Thumbnails/Video/Bookmarks/abc_132.jpg', 'VideoPlayer', '', 0)"
        )
        conn.commit()
        conn.close()

        entries = [
            {'kind': 'intro_start', 'time': 132.0, 'thumb': kodi_video_db.get_bookmark_badge_path('intro_start')},
            {'kind': 'intro_end', 'time': 220.0, 'thumb': kodi_video_db.get_bookmark_badge_path('intro_end')},
            {'kind': 'outro_start', 'time': 1326.0, 'thumb': kodi_video_db.get_bookmark_badge_path('outro_start')},
        ]
        ids = kodi_video_db.sync_kodi_bookmarks(stream_url, entries, total_time=1440.0, db_path=db_file)
        # 132.0 skipped because user manual bookmark already sits at 132.0 (±0.5s guard)
        self.assertEqual(len(ids), 2)

        # Re-sync idempotently with updated total_time (must replace only prior Otaku rows, no duplicates)
        ids_2 = kodi_video_db.sync_kodi_bookmarks(stream_url, entries, total_time=1450.0, db_path=db_file)
        self.assertEqual(len(ids_2), 2)

        conn = sqlite3.connect(db_file)
        rows = conn.execute(
            "SELECT idBookmark, timeInSeconds, totalTimeInSeconds, thumbNailImage, player, playerState, type "
            "FROM bookmark WHERE idFile = 10 ORDER BY idBookmark"
        ).fetchall()
        conn.close()
        # 3 pre-seeded rows + 2 Otaku rows
        self.assertEqual(len(rows), 5)
        otaku_rows = [r for r in rows if r[0] in ids_2]
        self.assertEqual([r[1] for r in otaku_rows], [220.0, 1326.0])
        for r in otaku_rows:
            self.assertEqual(r[2], 1450.0)
            self.assertEqual(r[4], 'VideoPlayer')
            self.assertEqual(r[5], '')
            self.assertEqual(r[6], 0)

        # Cleanup removes ONLY Otaku type=0 rows; resume, episode, user manual, files, and path remain intact
        deleted = kodi_video_db.cleanup_kodi_bookmarks(bookmark_ids=ids_2, sweep_orphans=True, db_path=db_file)
        self.assertEqual(deleted, 2)

        conn = sqlite3.connect(db_file)
        remaining = conn.execute("SELECT idBookmark, type FROM bookmark ORDER BY idBookmark").fetchall()
        files_cnt = conn.execute("SELECT COUNT(*) FROM files WHERE idFile = 10").fetchone()[0]
        conn.close()
        self.assertEqual(remaining, [(101, 1), (102, 2), (103, 0)])
        self.assertEqual(files_cnt, 1)

    def test_sync_and_cleanup_graceful_noop_on_missing_or_incomplete_db(self):
        """Negative: missing DB (MariaDB/MySQL), missing bookmark table, or empty inputs no-op safely."""
        missing_db = os.path.join(self.tmp_dir, 'missing.db')
        self.assertEqual(kodi_video_db.sync_kodi_bookmarks('', [{'kind': 'intro_end', 'time': 90}], db_path=missing_db), [])
        self.assertEqual(kodi_video_db.sync_kodi_bookmarks('https://x/a.mkv', [], db_path=missing_db), [])
        self.assertEqual(kodi_video_db.sync_kodi_bookmarks('https://x/a.mkv', [{'kind': 'intro_end', 'time': 90}], db_path=missing_db), [])
        self.assertEqual(kodi_video_db.cleanup_kodi_bookmarks(bookmark_ids=[1], db_path=missing_db), 0)
        self.assertEqual(kodi_video_db.cleanup_kodi_bookmarks(bookmark_ids=[], sweep_orphans=False, db_path=missing_db), 0)

        # DB without bookmark table
        no_bm_db = os.path.join(self.tmp_dir, 'MyVideos150.db')
        _build_video_db(no_bm_db)
        self.assertEqual(
            kodi_video_db.sync_kodi_bookmarks('https://x/a.mkv', [{'kind': 'intro_end', 'time': 90}], db_path=no_bm_db),
            [],
        )
        self.assertEqual(kodi_video_db.cleanup_kodi_bookmarks(bookmark_ids=[1], db_path=no_bm_db), 0)


if __name__ == '__main__':
    unittest.main()
