# -*- coding: utf-8 -*-
"""Comprehensive regression and behavior tests for all 10 Otaku-Testing (#158-#161) ports."""

import base64
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from resources.lib import MalBrowser as mal_browser_mod
from resources.lib import pages
from resources.lib.WatchlistFlavor import WatchlistFlavor
from resources.lib.WatchlistFlavor.Kitsu import KitsuWLF
from resources.lib.debrid import all_debrid, debrid_link, real_debrid, torbox
from resources.lib.indexers import anidb
from resources.lib.pages import nekobt, scraper_bridge
from resources.lib.ui import client, control, database, get_meta, source_utils, utils
from resources.lib.windows import resolver as resolver_mod
from resources.lib.windows import sort_select


class _FakeResp:
    def __init__(self, payload=None, ok=True, status_code=200, text=''):
        self._payload = payload
        self.ok = ok
        self.status_code = status_code
        self.text = text

    def json(self, default=None):
        if isinstance(self._payload, Exception):
            if default is not None:
                return default
            raise self._payload
        return self._payload if self._payload is not None else default


# ── Item #1: SeaDex Provider (Consolidated via service.scraper.kanso) ──────

def test_seadex_end_to_end_and_helpers(monkeypatch):
    """SeaDex bridge delegates to service.scraper.kanso, filters episodes, checks Debrid, and tags SEADEX/BEST."""
    ext_sd = scraper_bridge._get_external_torrent_module('seadex')
    assert ext_sd is not None
    hex_hash = 'a' * 40
    raw_bytes = bytes.fromhex('b' * 40)
    b32_hash = base64.b32encode(raw_bytes).decode('ascii')

    assert ext_sd.normalize_info_hash(hex_hash.upper()) == hex_hash
    assert ext_sd.normalize_info_hash(b32_hash) == 'b' * 40
    assert ext_sd.normalize_info_hash('bad') == ''
    assert ext_sd.format_size(1024 ** 3) == '1.00 GB'
    assert ext_sd.format_size('invalid') == '0 B'

    # Test anilist_by_mal via service.scraper.kanso http client
    monkeypatch.setattr(scraper_bridge, '_should_abort_scrape', lambda: False)
    monkeypatch.setattr(ext_sd.http, 'post', lambda *a, **kw: _FakeResp({'data': {'Media': {'id': 9999}}}))
    assert ext_sd.Sources.anilist_by_mal(12345) == 9999

    # Test _get_anilist_id live fallback + persistence in plugin.video.kanso
    saved_map = {}
    monkeypatch.setattr(database, 'get_mappings', lambda *a, **kw: {})
    monkeypatch.setattr(database, 'get', lambda fn, ttl, *args, **kw: fn(*args))
    monkeypatch.setattr(database, 'add_mapping_id', lambda mid, col, val: saved_map.update({col: (mid, val)}))

    src = scraper_bridge.SeaDexBridgeSources()
    assert src._get_anilist_id(12345, ext_sd.Sources) == 9999
    assert saved_map['anilist_id'] == (12345, 9999)

    # Test full get_sources flow with batch files, best/dual flags, and Debrid split
    payload = {
        'items': [{
            'expand': {
                'trs': [
                    {
                        'infoHash': hex_hash,
                        'releaseGroup': 'SubsPlease',
                        'tracker': 'Nyaa',
                        'isBest': True,
                        'dualAudio': True,
                        'files': [
                            {'name': 'Show/Show - 01 [1080p].mkv', 'length': 500_000_000},
                            {'name': 'Show/Show - 02 [1080p].mkv', 'length': 520_000_000},
                        ],
                    },
                    {
                        'infoHash': b32_hash,
                        'releaseGroup': 'OtherGroup',
                        'tracker': 'Nyaa',
                        'isBest': False,
                        'dualAudio': False,
                        'files': [
                            {'name': 'Show/Show - 05 [720p].mkv', 'length': 300_000_000},
                        ],
                    },
                ],
            },
        }],
    }
    monkeypatch.setattr(ext_sd.http, 'get', lambda *a, **kw: _FakeResp(payload))

    class _FakeDebrid:
        def torrentCacheCheck(self, items, **kw):
            cached = [dict(i, debrid_provider='Real-Debrid') for i in items if i['hash'] == hex_hash]
            uncached = [dict(i, debrid_provider='Real-Debrid') for i in items if i['hash'] != hex_hash]
            return cached, uncached

    monkeypatch.setattr(scraper_bridge, 'Debrid', _FakeDebrid)
    monkeypatch.setattr(control, 'getBool', lambda k, default=False: True if k == 'show.uncached' else default)

    res = src.get_sources('Show', 12345, 2, 'Finished Airing', 'tv', season=1, hints={})
    assert len(res['cached']) == 1
    assert res['cached'][0]['provider'] == 'seadex'
    assert 'SEADEX' in res['cached'][0]['info']
    assert 'BEST' in res['cached'][0]['info']
    assert '[Dual Audio]' in res['cached'][0]['release_title']
    assert '[Batch]' in res['cached'][0]['release_title']
    assert res['cached'][0]['episode_byte_size'] == 520_000_000
    assert res['uncached'] == []


def test_seadex_single_file_and_abort(monkeypatch):
    """SeaDex matches single-file movie/ep1 torrents and exits cleanly on abort or missing scraper."""
    ext_sd = scraper_bridge._get_external_torrent_module('seadex')
    assert ext_sd.Sources.has_episode({'files': [('Movie.mkv', 100)]}, {1}) is True
    assert ext_sd.Sources.has_episode({'files': [('Movie.mkv', 100)]}, {2}) is False

    monkeypatch.setattr(scraper_bridge, '_should_abort_scrape', lambda: True)
    src = scraper_bridge.SeaDexBridgeSources()
    assert src.get_sources('Show', 1, 1, 'Finished Airing', 'movie') == {'cached': [], 'uncached': []}

    monkeypatch.setattr(scraper_bridge, '_should_abort_scrape', lambda: False)
    monkeypatch.setattr(scraper_bridge, '_get_external_torrent_module', lambda name: None)
    assert src.get_sources('Show', 1, 1, 'Finished Airing', 'movie') == {'cached': [], 'uncached': []}


# ── Item #2: TsukiHime Provider (Consolidated via service.scraper.kanso) ───

def test_tsukihime_end_to_end_and_helpers(monkeypatch):
    """TsukiHime bridge resolves anime via service.scraper.kanso, fetches episode + batch torrents, and deduplicates."""
    ext_th = scraper_bridge._get_external_torrent_module('tsukihime')
    assert ext_th is not None
    hex_ep = 'c' * 40
    hex_batch = 'd' * 40
    b32_ep = base64.b32encode(bytes.fromhex(hex_ep)).decode('ascii')

    assert ext_th.normalize_hash(b32_ep) == hex_ep
    assert ext_th.normalize_hash(hex_batch.upper()) == hex_batch
    assert ext_th.normalize_hash('not-a-hash') == ''
    assert ext_th.format_size(2048) == '2.00 KB'
    assert ext_th.format_size(None) == '0 B'

    monkeypatch.setattr(scraper_bridge, '_should_abort_scrape', lambda: False)
    monkeypatch.setattr(database, 'get_mappings', lambda *a, **kw: {'anilist_id': 777, 'anidb_id': 888})
    monkeypatch.setattr(database, 'get', lambda fn, ttl, *args, **kw: fn(*args))

    def _fake_get(url, params=None, timeout=15):
        if '/v1/animes/mal/' in url:
            return _FakeResp({'id': 42, 'is_movie': 0})
        if '/v1/animes/42/episodes/3' in url:
            return _FakeResp({
                'total': 1,
                'results': [{'btih': b32_ep, 'name': '[SubsPlease] Test Anime - 03 [1080p].mkv', 'totalsize': 800_000_000, 'source_date': 1700000100}],
            })
        if '/v1/torrents' in url:
            return _FakeResp({
                'results': [{'btih': hex_batch, 'name': '[Judas] Test Anime 01-12 [1080p] [Batch]', 'totalsize': 4_000_000_000, 'episode_no': None, 'filecount': 12, 'source_date': 1700000050}],
            })
        return _FakeResp({}, ok=False, status_code=404)

    monkeypatch.setattr(ext_th.http, 'get', _fake_get)

    class _FakeDebrid:
        def torrentCacheCheck(self, items, **kw):
            cached = [dict(i, debrid_provider='Real-Debrid') for i in items if i['hash'] == hex_ep]
            uncached = [dict(i, debrid_provider='Real-Debrid') for i in items if i['hash'] == hex_batch]
            return cached, uncached

    monkeypatch.setattr(scraper_bridge, 'Debrid', _FakeDebrid)
    monkeypatch.setattr(control, 'getBool', lambda k, default=False: True if k == 'show.uncached' else default)

    src = scraper_bridge.TsukiHimeBridgeSources()
    out = src.get_sources('Test Anime', 555, 3, 'Finished Airing', 'tv', season=1, hints={})
    assert len(out['cached']) == 1
    assert out['cached'][0]['provider'] == 'tsukihime'
    assert out['cached'][0]['hash'] == hex_ep
    assert len(out['uncached']) == 1
    assert out['uncached'][0]['hash'] == hex_batch
    assert out['uncached'][0]['type'] == 'torrent (uncached)'

    # Verify movie path too
    movie_out = src.get_sources('Test Movie', 555, 1, 'Finished Airing', 'movie', hints={})
    assert len(movie_out['uncached']) == 1
    assert 'seadex' in pages._TORRENT_MODULES
    assert 'tsukihime' in pages._TORRENT_MODULES
    assert pages._TORRENT_MODULES['seadex'][0] is scraper_bridge.seadex_provider
    assert pages._TORRENT_MODULES['tsukihime'][0] is scraper_bridge.tsukihime_provider


# ── Item #3: Provider-Priority Sort Criterion ──────────────────────────────

def test_sort_select_provider_priority_ranking():
    """sort_select supports 'provider' sort criterion and ranks SeaDex > Nyaa > AnimeTosho > NekoBT > TsukiHime."""
    assert 'provider' in sort_select.SORT_METHODS
    assert 'SeaDex' in sort_select.SORT_OPTIONS['provider']
    assert 'TsukiHime' in sort_select.SORT_OPTIONS['provider']

    opts = dict(sort_select.default_sort_options)
    opts['sortmethod.1'] = sort_select.SORT_METHODS.index('provider')
    opts['sortmethod.2'] = 0  # none

    sources = [
        {'provider': 'torrentio', 'release_title': 'T1', 'quality': 3},
        {'provider': 'nyaa', 'release_title': 'N1', 'quality': 3},
        {'provider': 'seadex', 'release_title': 'S1', 'quality': 3},
        {'provider': 'tsukihime', 'release_title': 'TH1', 'quality': 3},
    ]
    ranked = [src['provider'] for src in sort_select.sort_sources_list(sources, opts)]
    assert ranked == ['seadex', 'nyaa', 'tsukihime', 'torrentio']

    # Verify default presets include provider priority slots
    for preset in (
        sort_select.default_sort_options,
        sort_select.default_sub_options,
        sort_select.default_dub_options,
        sort_select.default_multi_audio_options,
        sort_select.default_multi_sub_options,
    ):
        assert preset.get('provider.1') == 0  # SeaDex
        assert preset.get('provider.5') == 4  # TsukiHime


# ── Item #4: Debrid BAD LINK Removal, File Select Cancel, Token Refresh ────

def test_debrid_no_bad_link_modal_and_single_resolver_toast(monkeypatch):
    """Debrid providers must log warnings (never modal ok_dialog) and resolver emits one non-blocking toast."""
    ok_calls = []
    notify_calls = []
    monkeypatch.setattr(control, 'ok_dialog', lambda *a, **kw: ok_calls.append(a))
    monkeypatch.setattr(control, 'notify', lambda *a, **kw: notify_calls.append(a))

    # AllDebrid
    ad = all_debrid.AllDebrid()
    monkeypatch.setattr(ad, 'addMagnet', lambda m: None)
    assert ad.get_torrent_status('magnet:?xt=urn:btih:1') == (None, None, None)

    # Cancelled File Select in AllDebrid must return None (not fallback to folder_details[0])
    deleted_ad = []
    monkeypatch.setattr(ad, 'addMagnet', lambda m: {'magnets': [{'id': 99}]})
    monkeypatch.setattr(ad, 'magnet_status', lambda mid: {'magnets': {'files': [{'l': 'http://x', 'n': 'ep01.mkv'}]}})
    monkeypatch.setattr(ad, 'delete_magnet', lambda mid: deleted_ad.append(mid))
    monkeypatch.setattr(source_utils, 'get_best_match', lambda *a, **kw: {'path': ''})
    assert ad.resolve_single_magnet('h', 'magnet:?xt=urn:btih:1', 1, True) is None
    assert deleted_ad == [99]

    # DebridLink
    dl = debrid_link.DebridLink()
    monkeypatch.setattr(dl, 'addMagnet', lambda m: None)
    assert dl.get_torrent_status('magnet:?xt=urn:btih:2') == (None, None, None)

    # DebridLink cancelled File Select returns None
    deleted_dl = []
    monkeypatch.setattr(dl, 'addMagnet', lambda m: {'id': 'dl1', 'files': [{'name': 'ep01.mkv', 'downloadUrl': 'http://dl'}]})
    monkeypatch.setattr(dl, 'delete_magnet', lambda mid: deleted_dl.append(mid))
    assert dl.resolve_single_magnet('h', 'magnet:?xt=urn:btih:2', 1, True) is None
    assert deleted_dl == ['dl1']

    # RealDebrid
    rd = real_debrid.RealDebrid()
    monkeypatch.setattr(rd, 'addMagnet', lambda m: None)
    assert rd.get_torrent_status('magnet:?xt=urn:btih:3') == (None, None, None)
    assert rd.resolve_uncached_source({'magnet': 'magnet:?xt=urn:btih:3'}, False, False, False) is None

    # TorBox missing fileId key guard
    tb = torbox.TorBox()
    deleted_tb = []
    monkeypatch.setattr(tb, 'addMagnet', lambda m: {'torrent_id': 7})
    monkeypatch.setattr(tb, 'get_torrent_info', lambda tid: {'files': [{'id': 1, 'name': 'ep01.mkv'}]})
    monkeypatch.setattr(tb, 'delete_torrent', lambda tid: deleted_tb.append(tid))
    assert tb.resolve_single_magnet('h', 'magnet:?xt=urn:btih:4', 1, True) is None
    assert deleted_tb == [7]

    assert ok_calls == [], f"Unexpected modal ok_dialog calls: {ok_calls}"

    # Resolver emits at most ONE non-blocking toast across repeated bad-link attempts
    res_obj = resolver_mod.Resolver.__new__(resolver_mod.Resolver)
    res_obj._bad_link_notified = False
    res_obj.pack_select = False
    res_obj.canceled = False

    class _BadApi:
        def get_torrent_status(self, magnet):
            return None, None, None

    res_obj.resolvers = {'Real-Debrid': _BadApi}
    bad_src = {'debrid_provider': 'Real-Debrid', 'release_title': 'Bad', 'magnet': 'magnet:?xt=urn:btih:bad'}
    res_obj.resolve_uncache(bad_src)
    res_obj.resolve_uncache(bad_src)
    assert len(notify_calls) == 1
    assert 'Real-Debrid' in notify_calls[0][1]


def test_debrid_proactive_init_token_refresh(monkeypatch):
    """RealDebrid and DebridLink proactively refresh near-expiring tokens in __init__."""
    now = int(time.time())
    settings = {
        'realdebrid.refresh': 'rd_ref',
        'realdebrid.token': 'old_rd',
        'realdebrid.client_id': 'cid',
        'realdebrid.secret': 'sec',
        'debridlink.refresh': 'dl_ref',
        'debridlink.token': 'old_dl',
    }
    ints = {'realdebrid.expiry': now + 100, 'debridlink.expiry': now + 100}
    monkeypatch.setattr(control, 'getSetting', lambda k, *a, **kw: settings.get(k, ''))
    monkeypatch.setattr(control, 'getInt', lambda k, *a, **kw: ints.get(k, 0))
    monkeypatch.setattr(control, 'getBool', lambda k, *a, **kw: False)

    refreshed = []
    monkeypatch.setattr(real_debrid.RealDebrid, 'refreshToken', lambda self: refreshed.append('rd'))
    monkeypatch.setattr(debrid_link.DebridLink, 'refreshToken', lambda self: refreshed.append('dl'))

    real_debrid.RealDebrid()
    debrid_link.DebridLink()
    assert refreshed == ['rd', 'dl']


# ── Item #5: Watchlist Failed-Update Retry Queue Hardening ─────────────────

def test_watchlist_retry_queue_skips_stale_and_syncs_status(monkeypatch):
    """Retry queue drops stale progress entries, syncs completion on replay, and toasts only on first failure."""
    removed = []
    status_calls = []

    class _FakeFlavor:
        flavor_name = 'anilist'

        def __init__(self, remote_eps, total_eps=12):
            self._remote_eps = remote_eps
            self._total_eps = total_eps

        def get_watchlist_anime_entry(self, mal_id):
            return {'eps_watched': self._remote_eps, 'total_episodes': self._total_eps, 'status': 'CURRENT'}

        def update_list_status(self, mal_id, status):
            status_calls.append((mal_id, status))
            return True

    # 1. Stale retry (remote ep 5 >= queued ep 3) is dropped without calling update_episode
    update_calls = []
    monkeypatch.setattr(database, 'get_due_scrobble_retries', lambda limit=25: [
        {'service': 'anilist', 'action': 'update_episode', 'mal_id': 100, 'episode': 3, 'attempts': 1},
    ])
    monkeypatch.setattr(database, 'remove_scrobble_retry', lambda svc, act, mid: removed.append((svc, act, mid)))
    monkeypatch.setattr(control, 'enabled_watchlists', lambda: ['anilist'])
    monkeypatch.setattr(control, 'abort_requested', lambda: False)
    monkeypatch.setattr(WatchlistFlavor, 'get_flavor_by_name', staticmethod(lambda svc: _FakeFlavor(remote_eps=5)))
    monkeypatch.setattr(WatchlistFlavor, 'watchlist_update_episode_for_flavor', staticmethod(lambda *a: update_calls.append(a) or True))

    assert WatchlistFlavor.process_scrobble_retry_queue() == 0
    assert update_calls == []
    assert removed == [('anilist', 'update_episode', 100)]

    # 2. Successful replay on final episode auto-completes show
    removed.clear()
    status_calls.clear()
    monkeypatch.setattr(database, 'get_due_scrobble_retries', lambda limit=25: [
        {'service': 'anilist', 'action': 'update_episode', 'mal_id': 101, 'episode': 12, 'attempts': 1},
    ])
    monkeypatch.setattr(WatchlistFlavor, 'get_flavor_by_name', staticmethod(lambda svc: _FakeFlavor(remote_eps=11, total_eps=12)))
    monkeypatch.setattr(database, 'get_show', lambda mid: {'kodi_meta': '{"episodes": 12, "status": "Finished Airing"}'})

    assert WatchlistFlavor.process_scrobble_retry_queue() == 1
    assert status_calls == [(101, 'COMPLETED')]

    # 3. First failure emits toast; second failure for same queued show stays silent
    notifies = []
    queue_rows = []
    monkeypatch.setattr(control, 'notify', lambda *a, **kw: notifies.append(a))
    monkeypatch.setattr(database, 'list_scrobble_retry_queue', lambda: list(queue_rows))
    monkeypatch.setattr(
        database,
        'enqueue_scrobble_retry',
        lambda svc, act, mid, **kw: queue_rows.append({'service': svc, 'action': act, 'mal_id': mid}) or True,
    )
    monkeypatch.setattr(database, 'update_kodi_meta', lambda *a, **kw: None)

    class _FailingFlavor:
        flavor_name = 'mal'

        def update_num_episodes(self, mal_id, ep, up_to=False):
            return False

    monkeypatch.setattr(WatchlistFlavor, 'get_all_update_flavors', staticmethod(lambda: [_FailingFlavor()]))
    WatchlistFlavor.watchlist_update_all_episodes(200, 4)
    WatchlistFlavor.watchlist_update_all_episodes(200, 4)
    assert len(notifies) == 1


# ── Item #6: Kitsu KeyError Fix & Live ID Lookup ──────────────────────────

def test_kitsu_live_id_lookup_and_null_safe_entries(monkeypatch):
    """Kitsu resolves missing IDs live from /edge/mappings and returns False (not KeyError) on failed lookups."""
    wlf = KitsuWLF('', 'user', '', 'u1', 'tok', '', 0, 0)
    persisted = {}
    monkeypatch.setattr(database, 'get_show', lambda mid: None)
    monkeypatch.setattr(database, 'get_mappings', lambda *a, **kw: {})
    monkeypatch.setattr(database, 'add_mapping_id', lambda mid, col, val: persisted.update({(mid, col): val}))

    def _fake_get(url, headers=None, params=None):
        if '/edge/mappings' in url:
            return _FakeResp({'data': [{'relationships': {'item': {'data': {'type': 'anime', 'id': '7777'}}}}]})
        # Simulate network/5xx error (no 'data' key)
        return _FakeResp({}, ok=False, status_code=502)

    monkeypatch.setattr(client, 'get', _fake_get)
    assert wlf._get_kitsu_id(54321) == 7777
    assert persisted[(54321, 'kitsu_id')] == 7777

    # All 4 mutation methods must gracefully return False (not crash with KeyError) when get_library_entries fails
    assert wlf.get_library_entries(7777) is None
    assert wlf.update_list_status(54321, 'current') is False
    assert wlf.update_num_episodes(54321, 2) is False
    assert wlf.update_score(54321, 8) is False
    assert wlf.delete_anime(54321) is False


# ── Item #7: MAL Browser Tenrai Content Filter ─────────────────────────────

def test_mal_browser_tenrai_content_filter(monkeypatch):
    """MalBrowser replaces sfw=true with rating_exclude=rx & genres_exclude=12,49 and guards null payloads."""
    monkeypatch.setattr(control, 'getInt', lambda k, *a, **kw: 20 if 'perpage' in k else 0)
    monkeypatch.setattr(control, 'getBool', lambda k, *a, **kw: False)

    mb = mal_browser_mod.MalBrowser()
    assert mb.content_filter == {'rating_exclude': 'rx', 'genres_exclude': '12,49'}
    assert mb.process_mal_view(None, 'trending?page=%d', 1) == []

    captured = {}

    def _fake_db_get(fn, ttl, url, params=None):
        captured['url'] = url
        captured['params'] = dict(params or {})
        return {'data': [], 'pagination': {'has_next_page': False}}

    monkeypatch.setattr(database, 'get', _fake_db_get)
    mb.get_search('Berserk', 1, 'tv')
    assert 'sfw' not in captured['params']
    assert captured['params']['rating_exclude'] == 'rx'
    assert captured['params']['genres_exclude'] == '12,49'


# ── Item #8: nekoBT Non-Digit TVDB Guard & alt_season / Split-Cour ─────────

def test_utils_source_utils_nekobt_alt_season_and_split_cour(monkeypatch):
    """roman=False ignores 'Lupin III'; alt_season allows S03 releases on S02 TVDB; nekoBT guards non-digit tvdb_id."""
    assert utils._parse_season(['Overlord III'], roman=True) == (3, 'title')
    assert utils._parse_season(['Lupin III'], roman=False) == (1, 'default')

    # get_source_context populates alt_season when TVDB maps to S02 while title says 3rd Season
    monkeypatch.setattr(database, 'resolve_mappings_with_fallback', lambda *a, **kw: {'thetvdb_season': 2, 'thetvdb_id': 'movie'})
    monkeypatch.setattr(database, 'get_episode_offset_from_mappings', lambda *a, **kw: 0)
    monkeypatch.setattr(database, 'update_show_season', lambda *a, **kw: None)
    season, hints = utils.get_source_context(999, {'name': 'My Show 3rd Season', 'ename': 'My Show 3rd Season'}, 2, 4)
    assert season == 2
    assert hints['alt_season'] == 3
    assert hints['tvdb_id'] is None

    # filter_sources accepts alt_season=3 when season=2
    torrents = [
        {'name': '[SubsPlease] My Show S03E04 [1080p].mkv', 'hash': '1' * 40},
        {'name': '[SubsPlease] My Show S01E04 [1080p].mkv', 'hash': '2' * 40},
    ]
    kept = source_utils.filter_sources(
        'nyaa', torrents, 999, season=2, episode=4,
        show_title='My Show 3rd Season',
        **source_utils.filter_kwargs(hints),
    )
    assert [t['hash'] for t in kept] == ['1' * 40]

    # get_best_match must NOT short-circuit to filename when pack_select=True
    files = [{'path': 'Show - 01.mkv'}, {'path': 'Show - 02.mkv'}]
    monkeypatch.setattr(source_utils, 'is_file_ext_valid', lambda p: p.endswith('.mkv'))
    monkeypatch.setattr(source_utils, 'user_select', lambda items, key: [items[1]])
    chosen = source_utils.get_best_match('path', files, '1', pack_select=True, filename='Show - 01.mkv')
    assert chosen['path'] == 'Show - 02.mkv'

    # nekoBT non-digit tvdb_id guard + split-cour season_episode matching
    nb = nekobt.Sources()
    nb.tvdb_hint = 'OVA'
    assert nb._get_tvdb_id(999) is None
    nb.tvdb_hint = '123456'
    assert nb._get_tvdb_id(999) == 123456

    monkeypatch.setattr(
        client,
        'get',
        lambda *a, **kw: _FakeResp({
            'data': {'episodes': [
                {'id': 'ep_c1', 'season': 1, 'episode': 4},
                {'id': 'ep_c2', 'season': 1, 'episode': 16},
            ]},
        }),
    )
    assert nb._get_episode_ids('m1', season=1, episode=4, absolute_episode=16, season_episode=16) == ['ep_c2']


# ── Item #9: AniDB 24h Ban Cooldown & Atomic 4s Slot Claiming ──────────────

def test_anidb_ban_cooldown_and_atomic_slot_claiming(monkeypatch):
    """AniDB claims 4s slot before waiting via waitForAbort, honors max_wait, and caches 24h bans."""
    api = anidb.ANIDBAPI()
    api.client_name = 'testclient'

    stored_ints = {'anidb_last_request': int(time.time()) + 2}
    cache_store = {}
    wait_calls = []

    monkeypatch.setattr(control, 'abort_requested', lambda: False)
    monkeypatch.setattr(control, 'getInt', lambda k, *a, **kw: stored_ints.get(k, 0))
    monkeypatch.setattr(control, 'setInt', lambda k, v: stored_ints.__setitem__(k, v))
    monkeypatch.setattr(control.monitor, 'waitForAbort', lambda s: wait_calls.append(s) or False)
    monkeypatch.setattr(database, 'cache_get', lambda k: cache_store.get(k))
    monkeypatch.setattr(database, 'cache_insert', lambda k, v: cache_store.__setitem__(k, {'value': v, 'date': 'now'}))
    monkeypatch.setattr(database, 'is_cache_valid', lambda d, h: True)

    # max_wait=1 refuses to wait when slot is 6s away (no network call)
    net_calls = []
    monkeypatch.setattr(client, 'get', lambda *a, **kw: net_calls.append(a) or _FakeResp(text='<error>Banned</error>'))
    assert api.get_anime(100, max_wait=1) is None
    assert net_calls == []

    # Without max_wait, claims slot before waitForAbort and records 24h ban on <error>Banned</error>
    assert api.get_anime(100) is None
    assert len(wait_calls) == 1
    assert len(net_calls) == 1
    assert anidb.BAN_CACHE_KEY in cache_store

    # Subsequent call during 24h cooldown skips network completely
    assert api.get_anime(100) is None
    assert len(net_calls) == 1


# ── Item #10: Artwork Title-Search Fallback ────────────────────────────────

def test_artwork_title_search_candidates_and_discovery(monkeypatch):
    """_artwork_search_titles yields romaji, English, and qualifier-stripped titles; _search_title_ids iterates cleanly."""
    monkeypatch.setattr(
        database,
        'get_show',
        lambda mid: {
            'kodi_meta': '{"ename": "Ghost in the Shell (TV)", "name": "Koukaku Kidoutai (TV)"}',
        },
    )
    titles = get_meta._artwork_search_titles(467, {'mal_title': 'Koukaku Kidoutai (TV)'})
    assert 'Koukaku Kidoutai (TV)' in titles
    assert 'Ghost in the Shell (TV)' in titles
    assert 'Koukaku Kidoutai' in titles
    assert 'Ghost in the Shell' in titles

    tried = []

    class _FakeApi:
        def searchByTitle(self, title, mtype):
            tried.append(title)
            return 1095 if title == 'Ghost in the Shell' else None

    found = get_meta._search_title_ids(_FakeApi(), titles, 'tv', 'TMDB')
    assert found == 1095
    assert 'Ghost in the Shell' in tried


def test_all_torrent_modules_accept_rescrape_before_hints():
    """Every _TORRENT_MODULES provider must accept rescrape= and place rescrape before hints (pages/__init__.py contract)."""
    import inspect

    for name, (mod, _) in pages._TORRENT_MODULES.items():
        params = list(inspect.signature(mod.Sources.get_sources).parameters.keys())
        assert 'rescrape' in params, f"Torrent provider '{name}' missing 'rescrape' parameter: {params}"
        if 'hints' in params:
            assert params.index('rescrape') < params.index('hints'), (
                f"Torrent provider '{name}' must accept 'rescrape' before 'hints': {params}"
            )

