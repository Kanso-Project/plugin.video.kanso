"""
database_sync.py - Kanso Database Schema Manager
=================================================
Handles table creation and schema versioning.
Called from ``service.py`` on every addon startup.
"""


from datetime import datetime
from resources.lib.ui import control

try:
    from sqlite3 import sqlite_version
except ImportError:
    from sqlite3 import version as sqlite_version  # noQA

from resources.lib.ui.database import SQL


class SyncDatabase:
    """Manages database schema creation and versioning.

    Instantiated once from ``service.py`` at startup.  Ensures every
    required table exists before the addon starts serving requests.
    """

    # Bump this whenever the metadata schema changes;
    # a mismatch triggers re_build_database(silent=True) and refreshes
    # embed host defaults (see check_database_version).
    SCHEMA_VERSION = '1.1.0'

    def __init__(self):
        self.activites = None

        # --- create every table the addon needs ---
        self._create_all_tables()

        # --- version check ---
        self.last_meta_update = self.SCHEMA_VERSION
        self.refresh_activites()
        self.check_database_version()

    # ─── Table Creation ──────────────────────────────────────────────

    def _create_all_tables(self):
        """Ensure every required table and incremental column exists in malSyncDB."""
        self._build_activities()
        self._build_shows()
        self._build_shows_meta()
        self._build_episodes()
        self._build_show_data()
        self._build_watchlist_cache()
        self._build_watchlist_activity()
        self._build_watchlist_view()
        self._build_anilist_enrichment()
        self._build_series_overrides()
        self._build_scrobble_retry_queue()
        self._ensure_column_migrations()

    # --- individual table builders (static, idempotent) ---------------

    @staticmethod
    def _build_activities():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS activities '
                '(sync_id INTEGER PRIMARY KEY, '
                'kanso_version TEXT NOT NULL)')
            cur.connection.commit()

    @staticmethod
    def _build_shows():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS shows ('
                'mal_id INTEGER PRIMARY KEY, '
                'anilist_id INTEGER, '
                'simkl_id INTEGER, '
                'kitsu_id INTEGER, '
                'kodi_meta BLOB NOT NULL, '
                'anime_schedule_route TEXT NOT NULL, '
                'UNIQUE(mal_id))')
            cur.execute(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_shows '
                'ON shows (mal_id ASC)')
            cur.connection.commit()

    @staticmethod
    def _build_shows_meta():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS shows_meta ('
                'mal_id INTEGER PRIMARY KEY, '
                'meta_ids BLOB, '
                'art BLOB, '
                'UNIQUE(mal_id))')
            cur.execute(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_shows_meta '
                'ON shows_meta (mal_id ASC)')
            cur.connection.commit()

    @staticmethod
    def _build_episodes():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS episodes ('
                'mal_id INTEGER NOT NULL, '
                'season INTEGER NOT NULL, '
                'kodi_meta BLOB NOT NULL, '
                'last_updated TEXT NOT NULL, '
                'number INTEGER NOT NULL, '
                'filler TEXT, '
                'anidb_ep_id INTEGER, '
                'FOREIGN KEY(mal_id) REFERENCES shows(mal_id) '
                'ON DELETE CASCADE)')
            cur.execute(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_episodes '
                'ON episodes (mal_id ASC, season ASC, number ASC)')
            cur.connection.commit()

    @staticmethod
    def _build_show_data():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS show_data ('
                'mal_id INTEGER PRIMARY KEY, '
                'data BLOB NOT NULL, '
                'last_updated TEXT NOT NULL, '
                'UNIQUE(mal_id))')
            cur.execute(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_show_data '
                'ON show_data (mal_id ASC)')
            cur.connection.commit()

    @staticmethod
    def _build_watchlist_cache():
        with SQL(control.malSyncDB) as cur:
            # Migrate old table if item_order column is missing
            cur.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='watchlist_cache'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(watchlist_cache)")
                columns = [col['name'] for col in cur.fetchall()]
                if 'item_order' not in columns:
                    cur.execute('DROP TABLE watchlist_cache')

            cur.execute(
                'CREATE TABLE IF NOT EXISTS watchlist_cache ('
                'id INTEGER PRIMARY KEY AUTOINCREMENT, '
                'service TEXT NOT NULL, '
                'status TEXT NOT NULL, '
                'mal_id INTEGER, '
                'item_order INTEGER NOT NULL, '
                'data BLOB NOT NULL, '
                'last_updated INTEGER NOT NULL, '
                'UNIQUE(service, status, item_order))')
            cur.execute(
                'CREATE INDEX IF NOT EXISTS idx_wl_service_status '
                'ON watchlist_cache(service, status)')
            cur.execute(
                'CREATE INDEX IF NOT EXISTS idx_wl_last_updated '
                'ON watchlist_cache(last_updated)')
            cur.connection.commit()
        SyncDatabase._build_watchlist_view()

    @staticmethod
    def _build_watchlist_activity():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS watchlist_activity ('
                'service TEXT PRIMARY KEY, '
                'activity_timestamp TEXT NOT NULL, '
                'last_checked INTEGER NOT NULL)')
            cur.connection.commit()

    @staticmethod
    def _build_watchlist_view():
        with SQL(control.malSyncDB) as cur:
            cur.execute('DROP VIEW IF EXISTS v_watchlist_items')
            cur.execute(
                'CREATE VIEW IF NOT EXISTS v_watchlist_items AS '
                'SELECT '
                '    id, '
                '    service, '
                '    status, '
                '    mal_id, '
                '    item_order, '
                '    data, '
                '    last_updated, '
                '    COALESCE( '
                "        NULLIF(json_extract(data, '$.media.title.english'), ''), "
                "        NULLIF(json_extract(data, '$.node.alternative_titles.en'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.titles.en'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.titles.en_jp'), ''), "
                "        NULLIF(json_extract(data, '$.media.title.romaji'), ''), "
                "        NULLIF(json_extract(data, '$.node.title'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.canonicalTitle'), ''), "
                "        NULLIF(json_extract(data, '$.show.title'), ''), "
                "        '' "
                '    ) AS title_en, '
                '    COALESCE( '
                "        NULLIF(json_extract(data, '$.media.title.romaji'), ''), "
                "        NULLIF(json_extract(data, '$.node.title'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.canonicalTitle'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.titles.en_jp'), ''), "
                "        NULLIF(json_extract(data, '$.show.title'), ''), "
                "        NULLIF(json_extract(data, '$.media.title.english'), ''), "
                "        NULLIF(json_extract(data, '$.node.alternative_titles.en'), ''), "
                "        NULLIF(json_extract(data, '$.anime.attributes.titles.en'), ''), "
                "        '' "
                '    ) AS title_romaji, '
                '    COALESCE( '
                "        CAST(json_extract(data, '$.media.averageScore') AS REAL), "
                "        CAST(json_extract(data, '$.node.mean') * 10 AS REAL), "
                "        CAST(json_extract(data, '$.show.ratings.simkl.rating') * 10 AS REAL), "
                "        CAST(json_extract(data, '$.anime.attributes.averageRating') AS REAL), "
                '        0.0 '
                '    ) AS score, '
                '    COALESCE( '
                "        CAST(json_extract(data, '$.media.episodes') AS INTEGER), "
                "        CAST(json_extract(data, '$.node.num_episodes') AS INTEGER), "
                "        CAST(json_extract(data, '$.total_episodes_count') AS INTEGER), "
                "        CAST(json_extract(data, '$.anime.attributes.episodeCount') AS INTEGER), "
                '        0 '
                '    ) AS total_episodes, '
                '    COALESCE( '
                "        CAST(json_extract(data, '$.progress') AS INTEGER), "
                "        CAST(json_extract(data, '$.list_status.num_episodes_watched') AS INTEGER), "
                "        CAST(json_extract(data, '$.watched_episodes_count') AS INTEGER), "
                "        CAST(json_extract(data, '$.entry.attributes.progress') AS INTEGER), "
                '        0 '
                '    ) AS episodes_watched, '
                '    MAX(0, '
                '        COALESCE( '
                "            CAST(json_extract(data, '$.media.episodes') AS INTEGER), "
                "            CAST(json_extract(data, '$.node.num_episodes') AS INTEGER), "
                "            CAST(json_extract(data, '$.total_episodes_count') AS INTEGER), "
                "            CAST(json_extract(data, '$.anime.attributes.episodeCount') AS INTEGER), "
                '            0 '
                '        ) - '
                '        COALESCE( '
                "            CAST(json_extract(data, '$.progress') AS INTEGER), "
                "            CAST(json_extract(data, '$.list_status.num_episodes_watched') AS INTEGER), "
                "            CAST(json_extract(data, '$.watched_episodes_count') AS INTEGER), "
                "            CAST(json_extract(data, '$.entry.attributes.progress') AS INTEGER), "
                '            0 '
                '        ) '
                '    ) AS episodes_remaining, '
                '    COALESCE( '
                "        CASE WHEN json_extract(data, '$.media.startDate.year') IS NOT NULL "
                "             THEN printf('%04d-%02d-%02d', json_extract(data, '$.media.startDate.year'), COALESCE(json_extract(data, '$.media.startDate.month'), 1), COALESCE(json_extract(data, '$.media.startDate.day'), 1)) "
                '             ELSE NULL END, '
                "        json_extract(data, '$.node.start_date'), "
                "        json_extract(data, '$.show.release_date'), "
                "        json_extract(data, '$.anime.attributes.startDate'), "
                "        '' "
                '    ) AS release_date, '
                '    COALESCE( '
                "        json_extract(data, '$.updatedAt'), "
                "        json_extract(data, '$.list_status.updated_at'), "
                "        json_extract(data, '$.last_watched_at'), "
                "        json_extract(data, '$.entry.attributes.updatedAt'), "
                '        last_updated '
                '    ) AS updated_at '
                'FROM watchlist_cache'
            )
            cur.connection.commit()

    @staticmethod
    def _build_anilist_enrichment():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS anilist_enrichment ('
                'mal_id INTEGER PRIMARY KEY, '
                'data BLOB NOT NULL, '
                'last_updated INTEGER NOT NULL)')
            cur.connection.commit()

    @staticmethod
    def _build_series_overrides():
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'CREATE TABLE IF NOT EXISTS series_overrides ('
                'mal_id INTEGER PRIMARY KEY, '
                'audio_lang TEXT, '
                'sub_lang TEXT, '
                'sub_mode TEXT, '
                'preferred_provider TEXT, '
                'preferred_group TEXT DEFAULT "", '
                'excluded_groups TEXT DEFAULT "", '
                'intro_offset_s INTEGER DEFAULT 0, '
                'outro_offset_s INTEGER DEFAULT 0, '
                'episode_offset INTEGER DEFAULT 0, '
                'sub_offset_ms INTEGER DEFAULT 0, '
                'skip_filler_mode TEXT DEFAULT "default", '
                'updated_at INTEGER NOT NULL)')
            cur.connection.commit()

    @staticmethod
    def _build_scrobble_retry_queue():
        with SQL(control.malSyncDB) as cur:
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
                'UNIQUE(service, action, mal_id))')
            cur.connection.commit()

    # ─── Activities & Version Management ─────────────────────────────

    def refresh_activites(self):
        with SQL(control.malSyncDB) as cur:
            cur.execute('SELECT * FROM activities WHERE sync_id=1')
            self.activites = cur.fetchone()

    def set_base_activites(self):
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'INSERT INTO activities(sync_id, kanso_version) VALUES(1, ?)',
                (self.last_meta_update,))
            cur.connection.commit()

    @staticmethod
    def _ensure_column_migrations():
        """Unconditionally inspect PRAGMA table_info and apply missing columns idempotently."""
        with SQL(control.malSyncDB) as cur:
            # Migrate legacy activities.otaku_version -> kanso_version non-destructively
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='activities'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(activities)")
                cols = {col['name'] for col in cur.fetchall()}
                if 'otaku_version' in cols and 'kanso_version' not in cols:
                    try:
                        cur.execute("ALTER TABLE activities RENAME COLUMN otaku_version TO kanso_version")
                    except Exception:
                        try:
                            cur.execute('ALTER TABLE activities ADD COLUMN kanso_version TEXT NOT NULL DEFAULT ""')
                            cur.execute('UPDATE activities SET kanso_version = otaku_version')
                        except Exception:
                            pass

            # Check watchlist_cache table
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='watchlist_cache'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(watchlist_cache)")
                cols = {col['name'] for col in cur.fetchall()}
                if 'item_order' not in cols:
                    try:
                        cur.execute("ALTER TABLE watchlist_cache ADD COLUMN item_order INTEGER NOT NULL DEFAULT 0")
                    except Exception:
                        pass

            # Check episodes table
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='episodes'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(episodes)")
                cols = {col['name'] for col in cur.fetchall()}
                if 'anidb_ep_id' not in cols:
                    try:
                        cur.execute("ALTER TABLE episodes ADD COLUMN anidb_ep_id INTEGER")
                    except Exception:
                        pass
                if 'filler' not in cols:
                    try:
                        cur.execute("ALTER TABLE episodes ADD COLUMN filler TEXT")
                    except Exception:
                        pass

            # Check series_overrides table for episode_offset, sub_offset_ms, preferred_group, excluded_groups
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='series_overrides'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(series_overrides)")
                cols = {col['name'] for col in cur.fetchall()}
                if 'episode_offset' not in cols:
                    try:
                        cur.execute("ALTER TABLE series_overrides ADD COLUMN episode_offset INTEGER DEFAULT 0")
                    except Exception:
                        pass
                if 'sub_offset_ms' not in cols:
                    try:
                        cur.execute("ALTER TABLE series_overrides ADD COLUMN sub_offset_ms INTEGER DEFAULT 0")
                    except Exception:
                        pass
                if 'preferred_group' not in cols:
                    try:
                        cur.execute('ALTER TABLE series_overrides ADD COLUMN preferred_group TEXT DEFAULT ""')
                    except Exception:
                        pass
                if 'excluded_groups' not in cols:
                    try:
                        cur.execute('ALTER TABLE series_overrides ADD COLUMN excluded_groups TEXT DEFAULT ""')
                    except Exception:
                        pass

            # Check scrobble_retry_queue table for last_error
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='scrobble_retry_queue'")
            if cur.fetchone():
                cur.execute("PRAGMA table_info(scrobble_retry_queue)")
                cols = {col['name'] for col in cur.fetchall()}
                if 'last_error' not in cols:
                    try:
                        cur.execute('ALTER TABLE scrobble_retry_queue ADD COLUMN last_error TEXT DEFAULT ""')
                    except Exception:
                        pass
            cur.connection.commit()

    def _migrate_database(self):
        """Perform non-destructive schema evolution without wiping user metadata."""
        control.log(f"Database: Running non-destructive schema migration to {self.last_meta_update}")
        # 1. Ensure all standard tables, indexes & column migrations exist
        self._create_all_tables()

        # 2. Update kanso_version in activities & migrate legacy 'otaku' API setting values
        with SQL(control.malSyncDB) as cur:
            cur.execute(
                'INSERT OR REPLACE INTO activities(sync_id, kanso_version) VALUES(1, ?)',
                (self.last_meta_update,))
            cur.connection.commit()

        try:
            control.migrate_legacy_api_settings()
        except Exception:
            pass

        # 3. Refresh SQL view
        SyncDatabase._build_watchlist_view()

        # 4. Refresh in-memory activity state
        self.refresh_activites()
        control.log("Database: Non-destructive schema migration complete")

    def check_database_version(self):
        current_ver = (
            (self.activites.get('kanso_version') or self.activites.get('otaku_version'))
            if self.activites else None
        )
        if not self.activites or current_ver != self.last_meta_update:
            first_time = control.getBool('first_time')
            # was_returning_user = not first_time

            if first_time:
                control.setSetting('changelog.version', control.ADDON_VERSION)
                control.setSetting('version', control.ADDON_VERSION)
                choice = control.yesno_dialog(
                    f'{control.ADDON_NAME} - {control.lang(30415)}',
                    "Welcome to Kanso!!!\n"
                    "Would you like to go through the setup wizard?",
                    "No", "Yes")

                if choice == 1:
                    control.setBool('first_time', False)
                    control.execute(
                        'RunPlugin(plugin://plugin.video.kanso/setup_wizard)')
                elif choice == 0:
                    control.setBool('first_time', False)

                self._migrate_database()
                # Clear last_watched setting on first install
                control.setSetting('addon.last_watched', '')
            else:
                # Existing user upgrading: perform non-destructive schema migration
                self._migrate_database()

            # Update every menu configuration
            configs = [
                ('menu.mainmenu.config',
                 'last_watched', 'watch_history', 'next_up'),
                ('movie.mainmenu.config',
                 'last_watched_movie', 'watch_history_movie', 'next_up_movie'),
                ('tv_show.mainmenu.config',
                 'last_watched_tv_show', 'watch_history_tv_show', 'next_up_tv_show'),
                ('tv_short.mainmenu.config',
                 'last_watched_tv_short', 'watch_history_tv_short', 'next_up_tv_short'),
                ('special.mainmenu.config',
                 'last_watched_special', 'watch_history_special', 'next_up_special'),
                ('ova.mainmenu.config',
                 'last_watched_ova', 'watch_history_ova', 'next_up_ova'),
                ('ona.mainmenu.config',
                 'last_watched_ona', 'watch_history_ona', 'next_up_ona'),
                ('music.mainmenu.config',
                 'last_watched_music', 'watch_history_music', 'next_up_music'),
            ]
            for key, lw, wh, nu in configs:
                self._update_menu_config(key, lw, wh, nu)

            from resources.lib.ui.BrowserBase import BrowserBase
            current_embeds = control.getStringList('embed.config')
            if not current_embeds:
                control.setStringList(
                    'embed.config', list(BrowserBase.EMBED_SERVERS_DEFAULT))
            else:
                # Additively merge newly introduced HiAnime servers (ryu/volt/ayame) if none are present yet
                new_hianime = [s for s in ('ryu', 'volt', 'ayame') if s in BrowserBase.EMBED_SERVERS_DEFAULT]
                if new_hianime and not any(s in current_embeds for s in new_hianime):
                    merged_embeds = list(current_embeds) + [s for s in new_hianime if s not in current_embeds]
                    control.setStringList('embed.config', merged_embeds)

        # Run idempotent menu migrations unconditionally so addon hot-updates that do not
        # bump SCHEMA_VERSION still surface newly promoted menu items without overriding hidden choices.
        self._migrate_legacy_watchlist_menu()
        self._migrate_discover_and_year_season_menu()

            # if was_returning_user:
            #     choice = control.yesno_dialog(
            #         f'{control.ADDON_NAME} - {control.lang(30415)}',
            #         'This update includes new source options (such as EasyNews) and may '
            #         'have changed how sort orders work.\n'
            #         'Would you like to open the setup wizard to review your preferences?',
            #         'No', 'Yes')
            #     if choice == 1:
            #         control.execute(
            #             'RunPlugin(plugin://plugin.video.kanso/setup_wizard)')
            #     elif choice == 0:
            #         control.ok_dialog(
            #             f'{control.ADDON_NAME} - {control.lang(30415)}',
            #             'You will need to go to the Tools > Choose Sorting > Choose Preset to set your preferred sorting options.')

    # ─── Menu Configuration Helpers ──────────────────────────────────

    @staticmethod
    def _update_menu_config(config_key, last_watched, watch_history, next_up):
        """Ensure last_watched, watch_history, and next_up exist in a menu."""
        menu = control.getStringList(config_key)
        if not menu:
            return

        # Process each item.  By the time we handle the second/third,
        # the previous items are guaranteed to be in the list.
        for item, insert_after in [
            (last_watched, None),
            (watch_history, last_watched),
            (next_up, watch_history),
        ]:
            if item not in menu:
                if insert_after and insert_after in menu:
                    menu.insert(menu.index(insert_after) + 1, item)
                else:
                    menu.insert(0, item)

        control.setStringList(config_key, menu)

    @staticmethod
    def _migrate_legacy_watchlist_menu():
        """Expand legacy monolithic 'watchlist' entry into individual watchlist menu IDs in-place."""
        wl_ids = ('watchlist_anilist', 'watchlist_kitsu', 'watchlist_mal', 'watchlist_simkl')
        order_raw = control.getSetting('menu.mainmenu.order')
        if order_raw:
            order_list = [x.strip() for x in order_raw.split(',') if x.strip()]
            if 'watchlist' in order_list:
                has_indiv = any(w in order_list for w in wl_ids)
                new_order = []
                for x in order_list:
                    if x == 'watchlist':
                        if not has_indiv:
                            new_order.extend(wl_ids)
                    else:
                        new_order.append(x)
                control.setSetting('menu.mainmenu.order', ','.join(new_order))

        config_list = control.getStringList('menu.mainmenu.config')
        if config_list and 'watchlist' in config_list:
            has_indiv = any(w in config_list for w in wl_ids)
            new_config = []
            for x in config_list:
                if x == 'watchlist':
                    if not has_indiv:
                        new_config.extend(wl_ids)
                else:
                    new_config.append(x)
            control.setStringList('menu.mainmenu.config', new_config)

    @staticmethod
    def _migrate_discover_and_year_season_menu():
        """Idempotently insert newly promoted browse_year_season and discover items for upgrading users.

        Only inserts an ID if it is completely absent from the saved *.order list (items explicitly
        hidden by the user remain listed in *.order, so user hide preferences are preserved).
        """
        def _insert_after(lst, item, anchor):
            if item in lst:
                return False
            if anchor and anchor in lst:
                lst.insert(lst.index(anchor) + 1, item)
            else:
                lst.append(item)
            return True

        def _insert_before(lst, item, anchor):
            if item in lst:
                return False
            if anchor and anchor in lst:
                lst.insert(lst.index(anchor), item)
            else:
                lst.append(item)
            return True

        # 1. Main home menu: browse_year_season (after airing_next_season) & discover (before trending)
        order_raw = control.getSetting('menu.mainmenu.order')
        config_list = control.getStringList('menu.mainmenu.config')
        if order_raw:
            order_list = [x.strip() for x in order_raw.split(',') if x.strip()]
            order_changed = False
            config_changed = False
            if _insert_after(order_list, 'browse_year_season', 'airing_next_season'):
                order_changed = True
                if config_list and _insert_after(config_list, 'browse_year_season', 'airing_next_season'):
                    config_changed = True
            if _insert_before(order_list, 'discover', 'trending'):
                order_changed = True
                if config_list and _insert_before(config_list, 'discover', 'trending'):
                    config_changed = True
            if order_changed:
                control.setSetting('menu.mainmenu.order', ','.join(order_list))
            if config_changed:
                control.setStringList('menu.mainmenu.config', config_list)

        # 2. Format category menus: browse_year_season_{cat} (after airing_next_season_{cat})
        for cat in ('movie', 'tv_show', 'tv_short', 'special', 'ova', 'ona', 'music'):
            o_key = f'{cat}.mainmenu.order'
            c_key = f'{cat}.mainmenu.config'
            item_id = f'browse_year_season_{cat}'
            anchor_id = f'airing_next_season_{cat}'
            c_order_raw = control.getSetting(o_key)
            if not c_order_raw:
                continue
            c_order = [x.strip() for x in c_order_raw.split(',') if x.strip()]
            if _insert_after(c_order, item_id, anchor_id):
                control.setSetting(o_key, ','.join(c_order))
                c_cfg = control.getStringList(c_key)
                if c_cfg and _insert_after(c_cfg, item_id, anchor_id):
                    control.setStringList(c_key, c_cfg)

    # ─── Database Rebuild ────────────────────────────────────────────

    def re_build_database(self, silent=False):
        import service

        if not silent:
            confirm = control.yesno_dialog(
                control.ADDON_NAME, control.lang(30088))
            if confirm == 0:
                return

        service.update_mappings_db()
        service.update_dub_json(force=False)

        try:
            with SQL(control.malSyncDB) as cur:
                cur.execute('DROP VIEW IF EXISTS v_watchlist_items')
                for tbl in (
                    'episodes', 'shows_meta', 'show_data', 'shows',
                    'watchlist_cache', 'watchlist_activity',
                    'anilist_enrichment', 'series_overrides',
                    'scrobble_retry_queue', 'activities'
                ):
                    cur.execute(f'DROP TABLE IF EXISTS {tbl}')
                defer_vacuum, defer_reason = control.should_defer_heavy_db_maintenance()
                if defer_vacuum:
                    control.log(f"re_build_database: deferring SQLite VACUUM under 32-bit memory pressure ({defer_reason})", 'warning')
                    cur.execute('PRAGMA wal_checkpoint(PASSIVE)')
                    cur.execute('PRAGMA shrink_memory')
                else:
                    cur.execute('VACUUM')
                cur.connection.commit()
        except Exception:
            import xbmcvfs
            for suffix in ('', '-wal', '-shm'):
                if xbmcvfs.exists(control.malSyncDB + suffix):
                    xbmcvfs.delete(control.malSyncDB + suffix)

        self._create_all_tables()
        self.set_base_activites()
        self.refresh_activites()

        if not silent:
            control.notify(
                f'{control.ADDON_NAME}: Database',
                'Metadata Database Successfully Cleared',
                sound=False)

    # ─── Legacy public aliases (kept for backward compat) ────────────

    def build_sync_activities(self):
        self._build_activities()

    def build_show_table(self):
        self._build_shows()

    def build_showmeta_table(self):
        self._build_shows_meta()

    def build_episode_table(self):
        self._build_episodes()

    def build_show_data_table(self):
        self._build_show_data()

    def build_watchlist_cache_table(self):
        self._build_watchlist_cache()
        self._build_watchlist_view()

    def build_anilist_enrichment_table(self):
        self._build_anilist_enrichment()
