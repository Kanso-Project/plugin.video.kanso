"""Wave 6 coverage tests: core UI, database, player, dialogs, crypto, chapter extractors."""

import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import xbmcgui

from resources.lib.ui import (
    chapter_extractor,
    control,
    database,
    database_sync,
    ffprobe_chapters,
    kodi_dialogs,
    megacloud_extractor,
    playback_monitor,
    player,
    settings_manager,
)
from resources.lib.ui.pyaes import aes, blockfeeder
from tests.kodi_profile import KodiProfile


class TestWave6DatabaseAndSync(unittest.TestCase):
    def test_database_and_database_sync_methods(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_cache_db = control.cacheFile
            orig_sync_db = control.malSyncDB
            orig_search_db = control.searchHistoryDB
            control.cacheFile = os.path.join(tmpdir, 'cache.db')
            control.malSyncDB = os.path.join(tmpdir, 'malSync.db')
            control.searchHistoryDB = os.path.join(tmpdir, 'search.db')
            try:
                sync_db = database_sync.SyncDatabase()
                sync_db.build_sync_activities()
                sync_db.build_show_table()
                sync_db.build_showmeta_table()
                sync_db.build_episode_table()
                sync_db.build_show_data_table()
                sync_db.build_anilist_enrichment_table()
                with database_sync.SQL(control.malSyncDB) as cur:
                    cur.execute('DELETE FROM activities')
                    cur.connection.commit()
                sync_db.set_base_activites()

                # hash_function & cache_remove
                h = database.hash_function('test_func', 'arg1')
                self.assertTrue(h)
                database.cache_insert(h, 'val')
                database.cache_remove(h)
                self.assertIsNone(database.cache_get(h))

                # show_meta, mapping, show_data, episode updates
                with database.SQL(control.malSyncDB) as cur:
                    cur.execute("REPLACE INTO shows (mal_id, kodi_meta, anime_schedule_route) VALUES (1, '{}', '')")
                    cur.connection.commit()
                database.update_show_meta(1, {'mal_id': 1}, {'poster': 'p.jpg'})
                database.add_mapping_id(1, 'anilist_id', 999)
                database.update_show_data(1, {'extra': 1}, '2025-01-01')
                self.assertIsNotNone(database.get_show_data(1))

                database.update_episode(1, 1, 1, '2025-01-01', '{}')
                database.update_show_season(1, 2)
                database.update_episode_column(1, 1, 'filler', 'Filler')
                database.update_episode_batch([(1, 2, '{}', '2025-01-01', 2, '', '')])
                self.assertEqual(len(database.get_episode_list(1)), 2)

                database.save_watchlist_activity('anilist', '2025-01-01T00:00:00Z')
                database.save_watchlist_cache('anilist', 'CURRENT', [{'media': {'idMal': 1}, 'data': '{}'}])
                self.assertIsInstance(database.get_all_watchlist_mal_ids(), list)

                database.addSearchHistory('Show', 'anime')
                database.clearSearchCatagory('anime')
                self.assertEqual(database.getSearchHistory('anime'), [])

                with patch('resources.lib.ui.database.get_mappings', return_value=None):
                    self.assertEqual(database.get_franchise_watch_order(1), [])
            finally:
                control.cacheFile = orig_cache_db
                control.malSyncDB = orig_sync_db
                control.searchHistoryDB = orig_search_db


class TestWave6ControlDialogsAndSettingsManager(unittest.TestCase):
    def test_control_and_kodi_dialogs(self):
        self.assertIsNotNone(control.addonInfo('name'))
        control.print('wave6 print', 1)

        @control.timeIt
        def _timed(x):
            return x + 1

        self.assertEqual(_timed(2), 3)
        enc = control.arc4(b'key', b'hello')
        self.assertEqual(control.arc4(b'key', enc), 'hello')

        with patch('resources.lib.ui.settings_manager.wipe_addon_data', return_value=True) as mock_wipe, \
             patch('resources.lib.ui.control.monitor.waitForAbort', return_value=False) as mock_wait:
            control.clear_settings(silent=True)
            self.assertTrue(control.wait_for_abort(0.1) is False)
        mock_wipe.assert_called_once_with(silent=True)
        mock_wait.assert_called_once()

        with self.assertRaises(SystemExit):
            control.exit_(0)

        with patch('resources.lib.ui.kodi_dialogs.xbmc.Keyboard') as mock_kb, \
             patch('resources.lib.ui.kodi_dialogs.xbmc.sleep'), \
             patch('resources.lib.ui.kodi_dialogs.xbmcgui.getCurrentWindowId', return_value=10025), \
             patch('resources.lib.ui.kodi_dialogs.xbmc.getInfoLabel', side_effect=['plugin://plugin.video.kanso/', '1']), \
             patch('resources.lib.ui.kodi_dialogs.xbmcgui.Dialog') as mock_dlg:
            mock_kb.return_value.isConfirmed.return_value = True
            mock_kb.return_value.getText.return_value = 'naruto'
            self.assertEqual(kodi_dialogs.keyboard('Search'), 'naruto')
            kodi_dialogs.wait_loop(1, 5, 'plugin.video.kanso', require_item_count=True)

            mock_dlg.return_value.yesnocustom.return_value = 1
            mock_dlg.return_value.input.return_value = 'txt'
            mock_dlg.return_value.multiselect.return_value = [0]
            mock_dlg.return_value.select.return_value = 0
            mock_dlg.return_value.numeric.return_value = '5'
            mock_dlg.return_value.contextmenu.return_value = 0
            mock_dlg.return_value.browse.return_value = '/tmp'
            self.assertEqual(kodi_dialogs.yesnocustom_dialog('T', 'Msg'), 1)
            self.assertEqual(kodi_dialogs.input_dialog('T'), 'txt')
            self.assertEqual(kodi_dialogs.multiselect_dialog('T', ['A']), [0])
            self.assertEqual(kodi_dialogs.select_dialog('T', ['A']), 0)
            self.assertEqual(kodi_dialogs.numeric_dialog(0, 'T'), '5')
            self.assertEqual(kodi_dialogs.context_menu(['A']), 0)
            self.assertEqual(kodi_dialogs.browse(0, 'T', 'files'), '/tmp')

    def test_settings_manager_heal_accounts(self):
        al_resp = MagicMock(ok=True)
        al_resp.json.return_value = {'data': {'Viewer': {'id': 123, 'name': 'alice'}}}
        mal_resp = MagicMock(ok=True)
        mal_resp.json.return_value = {'id': 456, 'name': 'bob'}
        with patch('resources.lib.ui.client.post', return_value=al_resp), \
             patch('resources.lib.ui.client.get', return_value=mal_resp), \
             patch('resources.lib.ui.settings_manager.control.setSetting') as mock_set:
            self.assertTrue(settings_manager.heal_anilist_account('tok1'))
            self.assertTrue(settings_manager.heal_mal_account('tok2'))
        mock_set.assert_any_call('anilist.username', 'alice')
        mock_set.assert_any_call('mal.username', 'bob')


class TestWave6CryptoChaptersAndPlayer(unittest.TestCase):
    def test_blockfeeder_and_megacloud_decryptor(self):
        key = b'0123456789abcdef'
        cfb = aes.AESModeOfOperationCFB(key, iv=b'0123456789abcdef', segment_size=8)
        self.assertEqual(cfb._can_consume(10), 8)
        enc_cfb = cfb._final_encrypt(b'hi')
        cfb2 = aes.AESModeOfOperationCFB(key, iv=b'0123456789abcdef', segment_size=8)
        self.assertEqual(len(cfb2._final_decrypt(enc_cfb)), 2)

        ctr = aes.AESModeOfOperationCTR(key)
        self.assertEqual(ctr._can_consume(5), 5)
        enc_ctr = ctr._final_encrypt(b'hello')
        ctr2 = aes.AESModeOfOperationCTR(key)
        self.assertEqual(ctr2._final_decrypt(enc_ctr), b'hello')

        dec = megacloud_extractor.MegacloudDecryptor()
        # Non-matching ciphertext still exercises decrypt -> _decrypt_internal -> seed_rand
        import base64
        sample_ct = base64.b64encode(b'hello world 123').decode('ascii')
        out = dec.decrypt(sample_ct, 'nonce123', 'secret456')
        self.assertIsInstance(out, str)

    def test_chapter_extractor_and_ffprobe_chapters(self):
        self.assertIsNone(chapter_extractor.open_stream(''))
        self.assertEqual(chapter_extractor.get_remote_chapters(''), [])

        with tempfile.NamedTemporaryFile(suffix='.mkv') as tf:
            tf.write(b'\x1a\x45\xdf\xa3' + b'\x00' * 16)
            tf.flush()
            with chapter_extractor.open_stream(tf.name) as s:
                self.assertIsNotNone(s)
            with patch('resources.lib.ui.chapter_extractor.parse_mkv_chapters', return_value=[{'title': 'OP', 'start': 0.0, 'end': 90.0}]):
                chaps = chapter_extractor.get_remote_chapters(tf.name)
            self.assertEqual(len(chaps), 1)

            # ffprobe_chapters
            self.assertTrue(ffprobe_chapters._xbmc_bin_dir())
            orig_cached = ffprobe_chapters._ffprobe_cached
            ffprobe_chapters._ffprobe_cached = False
            try:
                with patch('resources.lib.ui.ffprobe_chapters.control.getStr', return_value=''), \
                     patch('resources.lib.ui.ffprobe_chapters.shutil.which', return_value=None):
                    self.assertTrue(ffprobe_chapters.find_ffprobe() in (None, '/usr/bin/ffprobe'))
            finally:
                ffprobe_chapters._ffprobe_cached = orig_cached

            self.assertEqual(ffprobe_chapters.probe_mkv_chapters_ebml(tf.name), [])

    def test_playback_monitor_and_player_methods(self):
        self.assertTrue(playback_monitor.should_show_outro_dialog(True, False, 1200, 1250, 100, 60))
        self.assertTrue(playback_monitor.should_show_outro_dialog(False, False, 0, 100, 30, 60))
        self.assertFalse(playback_monitor.should_show_outro_dialog(False, False, 0, 100, 90, 60))

        with KodiProfile('22', strict_skin_controls=True):
            wp = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
            wp.updated = False
            wp.total_time = 1000
            wp.update_percent = 80
            wp.skipintro_aniskip_enable = True
            wp.skipintro_aniskip = False
            wp.skipintro_offset = 0
            wp.skipoutro_aniskip_enable = True
            wp.skipoutro_aniskip = False
            wp.skipoutro_aniskip_auto = False
            wp.skipoutro_offset = 0
            wp.skipoutro_start = 900
            wp.current_time = 910
            wp.isPlaying = MagicMock(return_value=True)
            wp.getTime = MagicMock(return_value=850)
            wp._update_watched_progress = MagicMock()
            wp.onWatchedPercent()
            wp._update_watched_progress.assert_called_once()
            self.assertTrue(wp._should_show_dialog(50, 60))

            with patch('resources.lib.ui.player.control.getInt', return_value=10), \
                 patch('resources.lib.ui.player.control.setInt'):
                wp.process_embed('hianime')
            self.assertTrue(wp.skipintro_aniskip)

            pd = player.PlayerDialogs()
            pd.playing_file = 'file1.mkv'
            li = xbmcgui.ListItem('Ep 2')
            fake_pl = MagicMock()
            fake_pl.size.return_value = 2
            fake_pl.getposition.return_value = 0
            fake_pl.__getitem__.return_value = li
            with patch.object(player, 'playList', fake_pl), \
                 patch.object(pd, 'getPlayingFile', return_value='file1.mkv'), \
                 patch.object(pd, 'isPlayingVideo', return_value=True), \
                 patch('resources.lib.ui.player.xbmcgui.getCurrentWindowId', return_value=12005), \
                 patch('resources.lib.ui.player.control.getInt', return_value=0), \
                 patch('resources.lib.ui.player.run_modal') as mock_modal:
                pd.display_dialog(False, 1300)
                player.PlayerDialogs.show_skip_intro(True, 90)
            self.assertEqual(mock_modal.call_count, 2)

            mon = player.Monitor()
            mon._created = time.time() - 10
            mon.onNotification('s', 'Player.OnStop', '{}')
            self.assertTrue(mon.playbackerror)
            mon.onNotification('s', 'Player.OnAVStart', '{}')
            self.assertFalse(mon.playbackerror)
