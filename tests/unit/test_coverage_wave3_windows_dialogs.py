"""Wave 3 coverage tests: WindowXML dialogs and Manager under resources/lib/windows/."""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import xbmcgui

from resources.lib.ui import control
from resources.lib.windows import (
    anichart,
    download_manager,
    filter_select,
    get_sources_window,
    playing_next,
    progress_dialog,
    resolver,
    settings_backup,
    skip_intro,
    sort_select,
    source_select,
    stats_window,
    still_watching,
    wlf_auth,
)
from tests.kodi_profile import KodiProfile


class _BackAction:
    def __init__(self, action_id=9):
        self._id = action_id

    def getId(self):
        return self._id


class TestWave3WindowsSimpleDialogs(unittest.TestCase):
    def test_anichart_on_init_and_do_modal(self):
        with KodiProfile('22', strict_skin_controls=True):
            dlg = anichart.Anichart(
                'anichart.xml',
                control.ADDON_PATH,
                get_anime=lambda *a: {},
                anime_items=[
                    {'release_title': 'Show A', 'genres': ['Action', 'Drama'], 'rating': 8.5, 'note': None},
                    None,
                ],
            )
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                dlg.onInit()
                res = dlg.doModal()
            self.assertEqual(dlg.display_list.size(), 1)
            self.assertEqual(dlg.display_list.getListItem(0).getProperty('genres'), 'Action Drama')
            self.assertEqual(res, '')

    def test_filter_select_flip_reset_and_onclick(self):
        with KodiProfile('22', strict_skin_controls=True):
            dlg = filter_select.FilterSelect(
                'filter_select.xml',
                control.ADDON_PATH,
            )
            dlg.current_filters = {'HEVC'}
            dlg.onInit()
            item = dlg.videocodec_list.getListItem(0)
            label = item.getLabel()
            dlg._flip_info(item)
            self.assertEqual(item.getProperty('value'), str(label in dlg.current_filters))

            dlg.onClick(1000)
            dlg.onClick(6003)  # reset_filters
            self.assertEqual(dlg.current_filters, set())
            dlg.onClick(6001)  # close
            dlg.onClick(6002)  # cancel
            self.assertTrue(dlg._cancelled)

    def test_get_sources_window_oninit_domodal_getsources(self):
        with KodiProfile('22', strict_skin_controls=True):
            dlg = get_sources_window.GetSources(
                'get_sources.xml',
                control.ADDON_PATH,
                actionArgs={'ui_review': True},
            )
            dlg.onInit()
            dlg.silent = True
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                res = dlg.doModal()
            self.assertTrue(dlg.canceled)
            self.assertEqual(res, [])

            dlg2 = get_sources_window.GetSources(
                'get_sources.xml',
                control.ADDON_PATH,
                actionArgs={'mal_id': 1},
            )
            dlg2.silent = False
            with patch('resources.lib.windows.get_sources_window.threading.Thread') as mock_thread:
                dlg2.onInit()
                mock_thread.return_value.start.assert_called_once()
            dlg2.getSources({'mal_id': 1})
            self.assertTrue(dlg2.canceled)

    def test_playing_next_and_skip_intro_domodal_and_onclick(self):
        with KodiProfile('22', strict_skin_controls=True):
            player = MagicMock()
            player.getTotalTime.return_value = 1400
            player.getTime.return_value = 10
            pn = playing_next.PlayingNext(
                'playing_next_default.xml',
                control.ADDON_PATH,
                actionArgs={'ui_review': True},
            )
            pn.player = player
            pn.skipoutro_end = 1390
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                pn.doModal()
            pn.onClick(3003)
            player.seekTime.assert_called_with(1390)
            self.assertTrue(pn.closed)

            si = skip_intro.SkipIntro(
                'skip_intro_default.xml',
                control.ADDON_PATH,
                actionArgs={'ui_review': True, 'skipintro_end': 90, 'skipintro_aniskip': False},
            )
            si.player = player
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                si.doModal()
            self.assertFalse(si.closed)

    def test_progress_dialog_settings_backup_stats_still_watching_wlf_auth(self):
        with KodiProfile('22', strict_skin_controls=True):
            # progress_dialog
            pd = progress_dialog.Progress_dialog(
                'progress_dialog.xml',
                control.ADDON_PATH,
                heading='Syncing',
                text='Working...',
                qr_code='qr.png',
                percent=40,
            )
            pd.onInit()
            pd.onAction(_BackAction(92))
            self.assertTrue(pd._cancelled)
            pd._cancelled = False
            pd.onClick(4001)
            self.assertTrue(pd._cancelled)

            # settings_backup
            sb = settings_backup.SettingsBackupDialog('settings_backup.xml', control.ADDON_PATH, mode='export')
            sb.onInit()
            sb.onClick(1000)
            self.assertIn(sb.selected, ('all', 'logins', 'settings'))
            sb.onClick(3001)
            self.assertEqual(sb.selected, 'cancel')

            # stats_window
            sw = stats_window.StatsWindow(
                'anime_statistics.xml',
                control.ADDON_PATH,
                stats={'total': 100, 'watching': 10, 'scores': [{'score': 9, 'percentage': 50, 'votes': 50}]},
                heading='Stats',
            )
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                sw.run()
            sw.onInit()
            self.assertEqual(sw.getProperty('kanso.stats.total'), '100')
            sw.onClick(3001)

            # still_watching
            stw = still_watching.StillWatchingXML(
                'still_watching.xml',
                control.ADDON_PATH,
                actionArgs={'ui_review': True},
            )
            stw.timeout = 0.05
            stw.onInit()
            stw.start_time -= 1.0
            stw.closed = False
            with patch('resources.lib.windows.still_watching.control.monitor.abortRequested', return_value=False):
                stw._monitor()
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                self.assertFalse(stw.doModal())

            # wlf_auth
            wa = wlf_auth.WatchlistFlavorAuth('wlf_auth_anilist.xml', control.ADDON_PATH, flavor='anilist')
            wa.setFocusId(1003)
            with patch.object(wa, '_reset_idle_timer'), patch.object(wa, 'close') as mock_close:
                wa.onTouch(10, 20)
            mock_close.assert_called_once()


class TestWave3ResolverSourceSortAndDownloadManager(unittest.TestCase):
    def test_resolver_and_source_select_methods(self):
        with KodiProfile('22', strict_skin_controls=True):
            # SourceSelect
            ss = source_select.SourceSelect(
                'source_select.xml',
                control.ADDON_PATH,
                actionArgs={'ui_review': True},
                sources=[{'release_title': 'Show - 01', 'quality': 2, 'type': 'torrent', 'cached': True, 'info': [], 'size': '1 GB', 'provider': 'nyaa', 'debrid_provider': 'Real-Debrid', 'seeders': 5}],
            )
            ss.handle_action(99)
            with patch.object(xbmcgui.WindowXMLDialog, 'doModal', return_value=None):
                self.assertFalse(ss.doModal())

            # Resolver
            res_dlg = resolver.Resolver('resolver.xml', control.ADDON_PATH, actionArgs={'ui_review': True})
            res_dlg.silent = True
            res_dlg.onInit()
            res_dlg.onAction(_BackAction(92))
            self.assertTrue(res_dlg.canceled)

            sample_src = [{
                'release_title': 'Show - 01 (1080p)',
                'debrid_provider': 'Real-Debrid',
                'provider': 'nyaa',
                'quality': 2,
                'info': ['HEVC'],
                'type': 'torrent',
                'size': '1.0 GB',
                'seeders': 10,
                'magnet': 'magnet:?xt=urn:btih:' + 'a' * 40,
            }]
            res_dlg.canceled = False
            res_dlg.actionArgs = {'mal_id': 1}
            with patch.object(res_dlg, 'reorder_sources', return_value=sample_src), \
                 patch.object(res_dlg, 'resolve', return_value='http://cdn.example/v.mkv') as mock_resolve, \
                 patch('resources.lib.windows.resolver.control.setSetting'):
                res_dlg.doModal(sources=sample_src, args={'mal_id': 1}, pack_select=False)
            mock_resolve.assert_called_once()

            # resolve_uncache
            fake_api = MagicMock()
            fake_api.get_torrent_status.return_value = ('tid-1', 'waiting', {})
            fake_api.resolve_uncached_source.return_value = 'http://cdn.example/cached.mkv'
            res_dlg.resolvers = {'Real-Debrid': lambda: fake_api}
            with patch('resources.lib.windows.resolver.control.yesnocustom_dialog', return_value=0):
                uncached_out = res_dlg.resolve_uncache(sample_src[0])
            self.assertEqual(uncached_out, 'http://cdn.example/cached.mkv')
            fake_api.deleteTorrent.assert_called_once_with('tid-1')

    def test_sort_select_methods_and_presets(self):
        with KodiProfile('22', strict_skin_controls=True), tempfile.TemporaryDirectory() as tmpdir:
            orig_data_path = control.dataPath
            control.dataPath = tmpdir
            try:
                self.assertEqual(sort_select._setting_category('source type.2'), 'source type')
                self.assertEqual(sort_select._seeders_key({'seeders': 15}), 15.0)
                self.assertEqual(sort_select._seeders_key({}), -1.0)

                sort_select.SortSelect.auto_action(0)
                sort_select.SortSelect.auto_action(1)
                sort_select.SortSelect.auto_action(2)
                sort_select.SortSelect.auto_action(3)
                sort_select.SortSelect.auto_action(99)
                self.assertTrue(os.path.exists(os.path.join(tmpdir, 'sort_options.json')))

                dlg = sort_select.SortSelect('sort_select.xml', control.ADDON_PATH)
                dlg.onInit()
                dlg.onClick(1111)  # handle_reverse(1)
                dlg.onClick(1001)  # cycle_info(1, 0)
                with patch('resources.lib.windows.sort_select.control.ok_dialog'), \
                     patch('resources.lib.windows.sort_select.control.yesno_dialog', return_value=True), \
                     patch('resources.lib.windows.sort_select.control.setInt'), \
                     patch('resources.lib.windows.sort_select.control.setBool'):
                    dlg.onClick(9002)
                    dlg.onClick(9003)
                    dlg.onClick(9004)
                    dlg.onClick(9005)
                    dlg.onClick(9006)
                    dlg.onClick(9007)
                self.assertTrue(dlg.getProperty('max_level'))
                dlg.onAction(_BackAction(92))
                dlg.onClick(9001)
            finally:
                control.dataPath = orig_data_path

    def test_download_manager_dialog_and_manager(self):
        with KodiProfile('22', strict_skin_controls=True), tempfile.TemporaryDirectory() as tmpdir:
            orig_downloads_json = control.downloads_json
            control.downloads_json = os.path.join(tmpdir, 'downloads.json')
            try:
                mgr = download_manager.Manager()
                mgr.storage_location = tmpdir
                with patch('resources.lib.windows.download_manager.control.getStringList', return_value=[]), \
                     patch('resources.lib.windows.download_manager.control.setStringList'):
                    self.assertTrue(mgr.create_download_task('hash1'))

                mgr.progress = 50
                mgr.speed = 2048
                mgr.remaining_seconds = 125
                mgr.bytes_consumed = 1048576
                mgr.file_size_display = '2.0 MB'
                mgr.output_filename = 'ep1.mkv'
                mgr.update_download()
                self.assertEqual(mgr.get_remaining_time_display(), '00:02:05')
                self.assertEqual(mgr.get_display_size(1048576), '1.0 MB')
                self.assertEqual(mgr.get_display_speed(), '2 KB/s')
                self.assertEqual(mgr.safe_round(3.6, 0), 4)

                mgr.update_task_info('hash1', {'hash': 'hash1', 'filename': 'ep1.mkv', 'progress': 100, 'speed': '-', 'eta': '00:00:00', 'filesize': '2 MB', 'downloaded': '2 MB', 'status': 'done'})
                with patch('resources.lib.windows.download_manager.control.getStringList', return_value=['hash1']), \
                     patch('resources.lib.windows.download_manager.control.setStringList'):
                    tasks = mgr.get_all_tasks_info()
                    self.assertEqual(len(tasks), 1)
                    mgr.clear_complete()
                    self.assertEqual(mgr.get_all_tasks_info(), [])

                # download_file early return when directory missing after browse
                with patch('resources.lib.windows.download_manager.xbmcvfs.exists', return_value=False), \
                     patch('resources.lib.windows.download_manager.control.browse', return_value='/nonexistent'), \
                     patch('resources.lib.windows.download_manager.control.ok_dialog') as mock_ok:
                    mgr.download_file('https://cdn.example/ep1.mkv|Referer=https%3A%2F%2Fex.com', filename=None)
                mock_ok.assert_called_once()

                # DownloadManager window
                dlg = download_manager.DownloadManager('download_manager.xml', control.ADDON_PATH)
                dlg.mock_downloads = [{'hash': 'h1', 'filename': 'ep1.mkv', 'progress': 50, 'speed': '1 MB/s', 'eta': '00:01:00', 'filesize': '2 MB', 'downloaded': '1 MB', 'status': 'downloading'}]
                dlg.onInit()
                with patch('resources.lib.windows.download_manager.manager.get_all_tasks_info', return_value=[]), \
                     patch('resources.lib.windows.download_manager.manager.clear_complete'), \
                     patch('resources.lib.windows.download_manager.xbmc.Monitor') as mock_mon:
                    mock_mon.return_value.waitForAbort.side_effect = [False, True]
                    dlg.background_info_updater()
                    dlg.abort = False
                    dlg.onClick(3100)
                    dlg.onClick(3101)
                self.assertTrue(dlg.abort)
            finally:
                control.downloads_json = orig_downloads_json
