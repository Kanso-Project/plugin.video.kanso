# -*- coding: utf-8 -*-
"""Wave 1 Coverage Suite: Debrid Providers, Debrid Cloud VFS & Cloud Routes (53 functions across 11 files)."""

import os
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import MagicMock, patch

_TESTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_PLUGIN_ROOT = _REPO_ROOT
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from resources.lib import debrid
from resources.lib.debrid import (
    all_debrid,
    debrid_cloud,
    debrid_link,
    easydebrid,
    easynews,
    premiumize,
    real_debrid,
    torbox,
)
from resources.lib.pages import debrid_cloudfiles
from resources.lib.routes import cloud as cloud_routes
from resources.lib.ui import control, database


def _fake_resp(ok=True, status_code=200, json_data=None, text=''):
    resp = MagicMock()
    resp.ok = ok
    resp.status_code = status_code
    resp.text = text
    resp.headers = {}
    if isinstance(json_data, Exception):
        resp.json.side_effect = json_data
    else:
        resp.json.return_value = json_data if json_data is not None else {}
    return resp


class TestWave1RealDebridAndTorBox(unittest.TestCase):
    """Covers RealDebrid (11 funcs) and TorBox (4 funcs)."""

    def test_real_debrid_auth_loop_token_status_and_refresh(self):
        rd = real_debrid.RealDebrid()
        rd.ClientID = 'cid'
        rd.DeviceCode = 'dcode'

        # auth_loop: canceled dialog sets OauthTimeout=0 and returns False
        rd.dialog = MagicMock()
        rd.dialog.iscanceled.return_value = True
        rd.OauthTimeout = 100
        self.assertFalse(rd.auth_loop())
        self.assertEqual(rd.OauthTimeout, 0)

        # auth_loop: success persists client_id & client_secret
        rd.dialog.iscanceled.return_value = False
        ok_creds = _fake_resp(json_data={'client_id': 'new_cid', 'client_secret': 'new_sec'})
        with patch.object(real_debrid.client, 'get', return_value=ok_creds):
            self.assertTrue(rd.auth_loop())
        self.assertEqual(rd.ClientID, 'new_cid')
        self.assertEqual(rd.ClientSecret, 'new_sec')

        # auth_loop: ValueError returns False
        bad_creds = _fake_resp(json_data=ValueError('bad json'))
        with patch.object(real_debrid.client, 'get', return_value=bad_creds):
            self.assertFalse(rd.auth_loop())

        # token_request: empty ClientSecret returns early
        rd.ClientSecret = ''
        with patch.object(real_debrid.client, 'post') as mock_post:
            rd.token_request()
        mock_post.assert_not_called()

        # token_request: valid response updates token/refresh/expiry
        rd.ClientSecret = 'new_sec'
        tok_resp = _fake_resp(json_data={'access_token': 'acc_tok', 'refresh_token': 'ref_tok', 'expires_in': 3600})
        with patch.object(real_debrid.client, 'post', return_value=tok_resp):
            rd.token_request()
        self.assertEqual(rd.token, 'acc_tok')
        self.assertEqual(rd.refresh, 'ref_tok')

        # status: non-premium triggers second ok_dialog
        user_resp = _fake_resp(json_data={'username': 'otaku_rd', 'type': 'free'})
        with patch.object(real_debrid.client, 'get', return_value=user_resp), \
             patch.object(control, 'ok_dialog') as mock_ok:
            rd.status()
        self.assertEqual(mock_ok.call_count, 2)
        self.assertEqual(control.getSetting('realdebrid.username'), 'otaku_rd')

        # refreshToken: updates token + username
        ref_resp = _fake_resp(json_data={'access_token': 'acc_2', 'refresh_token': 'ref_2', 'expires_in': 3600})
        usr_resp2 = _fake_resp(json_data={'username': 'otaku_rd_2'})
        with patch.object(real_debrid.client, 'post', return_value=ref_resp), \
             patch.object(real_debrid.client, 'get', return_value=usr_resp2):
            rd.refreshToken()
        self.assertEqual(rd.token, 'acc_2')
        self.assertEqual(control.getSetting('realdebrid.username'), 'otaku_rd_2')

    def test_real_debrid_torrent_ops_cloud_and_uncached(self):
        rd = real_debrid.RealDebrid()

        with patch.object(rd, '_request_with_backoff', side_effect=[
            _fake_resp(json_data={'id': 't1', 'status': 'downloaded', 'links': ['https://rd/l1'], 'files': [{'path': '/ep1.mkv', 'selected': 1}]}),
            _fake_resp(ok=True),
            _fake_resp(json_data={'download': 'https://cdn.rd/ep1.mkv'}),
            _fake_resp(ok=True),
        ]):
            info = rd.torrentInfo('t1')
            self.assertEqual(info['id'], 't1')
            self.assertTrue(rd.torrentSelect('t1', '1'))
            self.assertEqual(rd.resolve_hoster('https://rd/l1'), 'https://cdn.rd/ep1.mkv')
            self.assertTrue(rd.deleteTorrent('t1'))

        # resolve_cloud static helper
        src = {
            'episode': '2',
            'torrent_files': [{'path': '/Show - 01.mkv'}, {'path': '/Show - 02.mkv'}],
            'torrent_info': {'links': ['https://rd/1', 'https://rd/2']},
        }
        with patch('resources.lib.ui.source_utils.get_best_match', return_value={'path': '/Show - 02.mkv'}):
            self.assertEqual(rd.resolve_cloud(src, False), 'https://rd/2')

        # get_torrent_status success + failure
        with patch.object(rd, 'addMagnet', return_value={'id': 't2'}), \
             patch.object(rd, 'torrentSelect', return_value=True), \
             patch.object(rd, 'torrentInfo', return_value={'status': 'downloaded'}):
            tid, status, tinfo = rd.get_torrent_status('magnet:?xt=urn:btih:abc')
        self.assertEqual((tid, status), ('t2', 'downloaded'))
        self.assertEqual(tinfo['status'], 'downloaded')

        # resolve_uncached_source: bad magnet, then downloaded pack
        with patch.object(rd, 'addMagnet', return_value=None), \
             patch.object(control, 'ok_dialog'), \
             patch.object(control, 'progressDialog'):
            self.assertIsNone(rd.resolve_uncached_source({'magnet': 'm1'}, False, True, False))

        with patch.object(rd, 'addMagnet', return_value={'id': 't3'}), \
             patch.object(rd, 'torrentSelect', return_value=True), \
             patch.object(rd, 'torrentInfo', return_value={
                 'status': 'downloaded',
                 'links': ['https://rd/u1'],
                 'files': [{'path': '/ep1.mkv', 'selected': 1}],
             }), \
             patch.object(rd, 'resolve_hoster', return_value='https://cdn.rd/u1.mkv'), \
             patch.object(control, 'progressDialog'):
            link = rd.resolve_uncached_source({'magnet': 'm2'}, False, True, False)
        self.assertEqual(link, 'https://cdn.rd/u1.mkv')

        pm = premiumize.Premiumize()
        with patch.object(pm, 'ensure_cloud_capacity'), \
             patch.object(pm, '_request_with_backoff', return_value=_fake_resp(json_data={'id': 'pm1'})):
            self.assertEqual(pm.addMagnet('magnet:?xt=urn:btih:abc')['id'], 'pm1')

    def test_torbox_auth_loop_refresh_probe_and_list(self):
        tb = torbox.TorBox()
        tb.dialog = MagicMock()
        tb.dialog.iscanceled.return_value = True
        tb.OauthTimeout = 50
        self.assertFalse(tb.auth_loop('dev1'))
        self.assertEqual(tb.OauthTimeout, 0)

        tb.dialog.iscanceled.return_value = False
        with patch.object(torbox.client, 'post', return_value=_fake_resp(json_data={'data': {'access_token': 'tb_tok'}})):
            self.assertTrue(tb.auth_loop('dev1'))
        self.assertEqual(tb.token, 'tb_tok')

        tb.refreshToken()  # explicit no-op

        with patch.object(tb, 'addMagnet', return_value={'torrent_id': 99}), \
             patch.object(tb, 'get_torrent_info', return_value={'download_state': 'cached', 'cached': True}), \
             patch.object(tb, 'delete_torrent') as mock_del:
            self.assertTrue(tb.probe_instant_cache('magnet:?xt=urn:btih:tb1'))
        mock_del.assert_not_called()

        with patch.object(tb, '_request_with_backoff', return_value=_fake_resp(json_data={'data': [{'id': 1, 'name': 'Test'}]})):
            torrents = tb.list_torrents()
        self.assertEqual(len(torrents), 1)
        self.assertEqual(torrents[0]['name'], 'Test')


class TestWave1OtherDebridsAndWorkers(unittest.TestCase):
    """Covers EasyDebrid (5), Easynews (5), Premiumize (3), AllDebrid (2), DebridLink (1), Debrid.__init__ (6)."""

    def test_easydebrid_methods(self):
        ed = easydebrid.EasyDebrid()
        with patch.object(ed, '_request_with_backoff', return_value=_fake_resp(json_data={
            'files': [{'filename': 'Show Ep 1.mkv', 'url': 'https://ed/1.mkv'}, {'filename': 'Show Ep 2.mkv', 'url': 'https://ed/2.mkv'}]
        })), patch('resources.lib.ui.source_utils.get_best_match', return_value={'url': 'https://ed/2.mkv'}):
            self.assertEqual(ed.resolve_single_magnet('h', 'magnet:?xt=1', '2', False), 'https://ed/2.mkv')

        with patch.object(ed, '_request_with_backoff', return_value=_fake_resp(json_data={'files': [{'url': 'https://ed/first.mkv'}]})):
            self.assertEqual(ed.resolve_hoster('magnet:?xt=1', '', False), 'https://ed/first.mkv')

        with patch.object(ed, '_request_with_backoff', return_value=_fake_resp(json_data={'cached': [True]})) as mock_req:
            lk = ed.lookup_link('magnet:?xt=1')
        self.assertEqual(lk['cached'], [True])
        self.assertEqual(mock_req.call_args[1]['json_data'], {'urls': ['magnet:?xt=1']})

        self.assertIsNone(ed.resolve_cloud({}, False))
        with patch.object(control, 'ok_dialog') as mock_ok:
            self.assertIsNone(ed.resolve_uncached_source({}, False, False, False))
        mock_ok.assert_called_once()

    def test_easynews_methods(self):
        en = easynews.Easynews()
        self.assertIsNone(en.resolve_single_magnet('h', 'm', '1', False))
        self.assertIsNone(en.resolve_cloud({}, False))
        self.assertIsNone(en.resolve_hoster('m', '1', False))
        with patch.object(control, 'ok_dialog') as mock_ok:
            self.assertIsNone(en.resolve_uncached_source({}, False, False, False))
        mock_ok.assert_called_once()

        control.setSetting('easynews.user', 'eu')
        control.setSetting('easynews.password', 'ep')
        with patch.object(easynews.client, 'get', return_value=_fake_resp(json_data={'data': []})):
            self.assertTrue(en.verify_login())
        with patch.object(easynews.client, 'get', return_value=_fake_resp(ok=False, status_code=401)):
            self.assertFalse(en.verify_login())

    def test_premiumize_alldebrid_and_debridlink_remaining(self):
        pm = premiumize.Premiumize()
        with patch.object(pm, 'direct_download', return_value={'status': 'success', 'content': [{'link': 'https://pm/1.mkv'}]}):
            self.assertTrue(pm.probe_instant_cache('magnet:?xt=pm1'))

        with patch.object(pm, '_request_with_backoff', return_value=_fake_resp(json_data={'transfers': [{'id': 'tr2'}]})):
            self.assertEqual(pm.transfer_list()[0]['id'], 'tr2')

        ad = all_debrid.AllDebrid()
        with patch.object(ad, 'addMagnet', return_value={'magnets': [{'id': 'm1', 'ready': True}]}), \
             patch.object(ad, 'delete_magnet') as mock_del_ad:
            self.assertTrue(ad.probe_instant_cache('magnet:?xt=ad1'))
        mock_del_ad.assert_not_called()

        with patch.object(ad, '_request_with_backoff', return_value=_fake_resp(json_data={'data': {'magnets': [{'id': 'm1'}]}})):
            self.assertEqual(ad.list_torrents(), [{'id': 'm1'}])

        dl = debrid_link.DebridLink()
        self.assertIsNone(dl.resolve_cloud({}, False))

    def test_debrid_coordinator_workers_and_imdb_season(self):
        mgr = debrid.Debrid()
        with patch.object(database, 'resolve_mappings_with_fallback', return_value={'imdb_id': 'tt1234', 'thetvdb_season': '2'}), \
             patch.object(database, 'get_tvdb_rules', return_value=[]):
            imdb_id, season = mgr._get_imdb_and_season(21, 5, 'tv')
        self.assertEqual((imdb_id, season), ('tt1234', 2))

        torrents = [{'hash': 'aaa111', 'magnet': 'magnet:?xt=urn:btih:aaa111'}, {'hash': 'bbb222', 'magnet': 'magnet:?xt=urn:btih:bbb222'}]

        with patch.object(debrid.debrid_cache, 'get_cached_hashes', return_value=[]), \
             patch.object(debrid.debrid_cache, 'acquire_in_flight', side_effect=lambda hs, p: (hs, [])), \
             patch.object(debrid.debrid_cache, 'release_in_flight'), \
             patch.object(debrid.debrid_cache, 'check_ad_cache', return_value=['aaa111']), \
             patch.object(debrid.debrid_cache, 'set_cached_hashes'), \
             patch.object(mgr, '_get_imdb_and_season', return_value=('tt1', 1)):
            mgr.all_debrid_worker([dict(t) for t in torrents], mal_id=1, episode=1, media_type='tv')
        self.assertEqual(len(mgr.alldebridCached), 1)
        self.assertEqual(len(mgr.alldebridUnCached), 1)

        mgr.debrid_link_worker([dict(t) for t in torrents])
        self.assertEqual(len(mgr.debridlinkUnCached), 2)

        with patch.object(premiumize.Premiumize, 'hash_check', return_value={'response': [True, False]}):
            mgr.premiumize_worker([dict(t) for t in torrents])
        self.assertEqual(len(mgr.premiumizeCached), 1)
        self.assertEqual(len(mgr.premiumizeUnCached), 1)

        with patch.object(torbox.TorBox, 'hash_check', return_value=[{'hash': 'BBB222'}]):
            mgr.torbox_worker([dict(t) for t in torrents])
        self.assertEqual(len(mgr.torboxCached), 1)
        self.assertEqual(len(mgr.torboxUnCached), 1)

        with patch.object(easydebrid.EasyDebrid, 'lookup_link', return_value={'cached': [True, False]}):
            mgr.easydebrid_worker([dict(t) for t in torrents])
        self.assertEqual(len(mgr.easydebridCached), 1)


class TestWave1DebridCloudVfsPagesAndRoutes(unittest.TestCase):
    """Covers debrid_cloud (7), pages/debrid_cloudfiles (4), and routes/cloud (5)."""

    def test_debrid_cloud_vfs_listing_move_delete_and_resolve(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vfs_path = os.path.join(tmpdir, 'debrid_cloud_vfs.json')
            with patch.object(debrid_cloud, '_get_vfs_path', return_value=vfs_path):
                p_vfs = {
                    'folders': {'f1': {'name': 'Anime', 'parent_id': 'root'}},
                    'renames': {'folder::f1': 'Anime Renamed'},
                    'file_moves': {
                        't1::link1': {'target_folder_id': 'f1', 'id': 't1', 'file_ref': 'link1', 'title': 'Ep1.mkv', 'size': '500 MB'}
                    },
                    'hidden_files': [],
                    'folder_moves': {},
                }
                root_items = []
                debrid_cloud._append_vfs_subfolders(root_items, 'realdebrid', p_vfs, 'root')
                self.assertEqual(len(root_items), 1)
                self.assertEqual(root_items[0]['title'], 'Anime Renamed')

                folder_items = []
                debrid_cloud._append_moved_files(folder_items, 'realdebrid', p_vfs, 'f1')
                self.assertEqual(len(folder_items), 1)
                self.assertEqual(folder_items[0]['file_ref'], 'link1')

                # move_cloud_item (non-PM VFS & PM API)
                debrid_cloud._save_vfs({'realdebrid': p_vfs})
                self.assertTrue(debrid_cloud.move_cloud_item('realdebrid', 't2', 'f1', item_type='file', file_ref='link2', title='Ep2.mkv', size='300 MB'))
                with patch.object(premiumize.Premiumize, 'move_items', return_value={'status': 'success'}):
                    self.assertTrue(debrid_cloud.move_cloud_item('premiumize', 'f_pm', 'root', item_type='folder'))

                # get_cloud_items & list_cloud_folders (realdebrid)
                with patch.object(real_debrid.RealDebrid, 'list_torrents', return_value=[
                    {'id': 'rd1', 'filename': 'Show.mkv', 'status': 'downloaded', 'bytes': 1024 * 1024}
                ]):
                    cloud_list = debrid_cloud.get_cloud_items('realdebrid')
                    folders = debrid_cloud.list_cloud_folders('realdebrid', parent_id='root')
                self.assertTrue(any(x['title'] == 'Anime Renamed' for x in cloud_list))
                self.assertTrue(any(f['id'] == 'f1' for f in folders))

        # _delete_provider_torrent & resolve_stream_url across providers
        with patch.object(real_debrid.RealDebrid, 'deleteTorrent', return_value=True), \
             patch.object(torbox.TorBox, 'delete_torrent', return_value=True), \
             patch.object(all_debrid.AllDebrid, 'delete_magnet', return_value=True):
            self.assertTrue(debrid_cloud._delete_provider_torrent('realdebrid', '1'))
            self.assertTrue(debrid_cloud._delete_provider_torrent('torbox', '2'))
            self.assertTrue(debrid_cloud._delete_provider_torrent('alldebrid', '3'))
            self.assertFalse(debrid_cloud._delete_provider_torrent('unknown', '4'))

        with patch.object(real_debrid.RealDebrid, 'resolve_hoster', return_value='https://rd/s.mkv'), \
             patch.object(torbox.TorBox, 'request_dl_link', return_value='https://tb/s.mkv'), \
             patch.object(all_debrid.AllDebrid, 'resolve_hoster', return_value='https://ad/s.mkv'):
            self.assertEqual(debrid_cloud.resolve_stream_url('realdebrid', '1', 'ref'), 'https://rd/s.mkv')
            self.assertEqual(debrid_cloud.resolve_stream_url('premiumize', '1', 'https://pm/direct.mkv'), 'https://pm/direct.mkv')
            self.assertEqual(debrid_cloud.resolve_stream_url('torbox', '1', '2'), 'https://tb/s.mkv')
            self.assertEqual(debrid_cloud.resolve_stream_url('alldebrid', '1', 'ref'), 'https://ad/s.mkv')

    def test_debrid_cloudfiles_inspections(self):
        src = debrid_cloudfiles.Sources()
        with patch('xbmc.getSupportedMedia', return_value='.mkv|.mp4'), \
             patch('resources.lib.ui.source_utils.filter_sources', side_effect=lambda _p, items, *_a, **_kw: items), \
             patch('resources.lib.ui.source_utils.get_fuzzy_match', return_value=[0]):
            with patch.object(real_debrid.RealDebrid, 'list_torrents', return_value=[{'id': 'rd1', 'filename': 'Bleach 01.mkv', 'bytes': 1048576}]), \
                 patch.object(real_debrid.RealDebrid, 'torrentInfo', return_value={'files': [{'path': '/Bleach 01.mkv', 'selected': 1}], 'links': ['https://rd/1']}):
                src.rd_cloud_inspection('Bleach', 269, '1')

            with patch.object(premiumize.Premiumize, 'list_folder', return_value=[{'id': 'pm1', 'name': 'Bleach 01.mkv', 'type': 'file', 'link': 'https://pm/1', 'size': 1048576}]):
                src.premiumize_cloud_inspection('Bleach', 269, '1')

            with patch.object(torbox.TorBox, 'list_torrents', return_value=[{'id': 'tb1', 'name': 'Bleach 01.mkv', 'cached': True, 'download_finished': True, 'size': 1048576, 'files': [{'short_name': 'Bleach 01.mkv'}]}]):
                src.torbox_cloud_inspection('Bleach', 269, '1')

            with patch.object(all_debrid.AllDebrid, 'list_torrents', return_value=[{'id': 'ad1', 'filename': 'Bleach 01.mkv', 'link': 'https://ad/1', 'size': 1048576}]), \
                 patch.object(all_debrid.AllDebrid, 'list_saved_links', return_value={}), \
                 patch.object(all_debrid.AllDebrid, 'list_history', return_value={}), \
                 patch.object(all_debrid.AllDebrid, 'resolve_hoster', return_value='https://ad/stream.mkv'):
                src.alldebrid_cloud_inspection('Bleach', 269, '1')

        providers = {c['debrid_provider'] for c in src.cloud_files}
        self.assertEqual(providers, {'Real-Debrid', 'Premiumize', 'TorBox', 'Alldebrid'})

    def test_cloud_routes_directory_play_and_move(self):
        orig_handle = control.HANDLE
        control.HANDLE = 1
        try:
            with patch.object(debrid_cloud, 'get_active_providers', return_value={'realdebrid': 'Real-Debrid', 'torbox': 'TorBox'}), \
                 patch.object(control, 'draw_items') as mock_draw:
                cloud_routes.MY_CLOUD('', {})
            self.assertEqual(len(mock_draw.call_args[0][0]), 2)

            with patch.object(debrid_cloud, 'get_cloud_items', return_value=[
                {'id': 'f1', 'name': 'Folder 1', 'title': 'Folder 1', 'is_folder': True},
                {'id': 'i1', 'name': 'Ep1.mkv', 'title': 'Ep1.mkv', 'is_folder': False, 'file_ref': 'ref1', 'size': '1 GB'},
            ]), patch.object(control, 'draw_items') as mock_draw_dir:
                cloud_routes.MY_CLOUD_BROWSER('realdebrid', {})
            self.assertEqual(len(mock_draw_dir.call_args[0][0]), 4)  # create + purge + folder + file

            with patch.object(debrid_cloud, 'resolve_stream_url', return_value='https://cdn/play.mkv'), \
                 patch('xbmcplugin.setResolvedUrl') as mock_res:
                cloud_routes.PLAY_CLOUD_FILE('realdebrid/i1/ref1', {})
            self.assertTrue(mock_res.call_args[0][1])

            with patch.object(debrid_cloud, 'list_cloud_folders', return_value=[]), \
                 patch.object(control, 'select_dialog', return_value=0), \
                 patch.object(debrid_cloud, 'move_cloud_item', return_value=True) as mock_mv, \
                 patch.object(control, 'notify'), \
                 patch.object(control, 'refresh'):
                cloud_routes.CLOUD_MOVE_ITEM('realdebrid/i1', {'parent_id': 'f1', 'title': 'Ep1.mkv'})
            mock_mv.assert_called_once()
        finally:
            control.HANDLE = orig_handle


if __name__ == '__main__':
    unittest.main()
