# -*- coding: utf-8 -*-
"""Regression tests for 10.13.0.16 live log fixes (HiAnime abort/gate guard, LatencyGrace, playbackerror failover)."""

import threading
from unittest.mock import MagicMock

from resources.lib import pages
from resources.lib.pages import hianime
from resources.lib.ui import client, control, database, domains, player


def test_hianime_skips_mirrors_and_pw_fallback_when_gate_tripped(monkeypatch):
    """When dns_gate is tripped, HiAnime must not hammer mirrors or call hianime.pw."""
    monkeypatch.setattr(database, 'get_show', lambda mal_id: {'kodi_meta': '{"name": "Test Anime"}'})
    monkeypatch.setattr(domains, 'get_healthy_mirrors', lambda _: ['https://hianime.at/', 'https://hianime.ba/'])
    monkeypatch.setattr(client, 'is_connectivity_gate_tripped', lambda: True)

    pw_called = {'count': 0}
    scrape_called = {'count': 0}

    def fail_if_pw(*args, **kwargs):
        pw_called['count'] += 1
        return True, []

    monkeypatch.setattr(domains, 'is_internet_available', lambda: True)
    monkeypatch.setattr(domains, 'refresh_hianime_domains', fail_if_pw)

    src = hianime.Sources()
    monkeypatch.setattr(src, '_scrape_mirror', lambda *a, **kw: scrape_called.__setitem__('count', scrape_called['count'] + 1) or [])
    result = src.get_sources(60948, 3)

    assert result == []
    assert scrape_called['count'] == 0
    assert pw_called['count'] == 0


def test_hianime_aborts_before_pw_fallback_when_scrape_canceled(monkeypatch):
    """Once parent getSources() times out and sets _cancel_event, HiAnime must exit without touching hianime.pw."""
    monkeypatch.setattr(database, 'get_show', lambda mal_id: {'kodi_meta': '{"name": "Test Anime"}'})
    monkeypatch.setattr(domains, 'get_healthy_mirrors', lambda _: ['https://hianime.at/'])
    monkeypatch.setattr(client, 'is_connectivity_gate_tripped', lambda: False)

    ev = threading.Event()
    pages._tls_scrape.cancel_event = ev
    pw_called = {'count': 0}

    def failing_mirror(*args, **kwargs):
        # Parent getSources() hits deadline while mirror request was in-flight
        ev.set()
        raise ConnectionError("mirror timeout")

    monkeypatch.setattr(domains, 'is_internet_available', lambda: True)
    monkeypatch.setattr(
        domains,
        'refresh_hianime_domains',
        lambda **kw: (pw_called.__setitem__('count', pw_called['count'] + 1) or (False, [])),
    )

    try:
        src = hianime.Sources()
        monkeypatch.setattr(src, '_scrape_mirror', failing_mirror)
        result = src.get_sources(60948, 3)
        assert result == []
        assert pw_called['count'] == 0
    finally:
        pages._tls_scrape.cancel_event = None


def test_player_keepalive_playbackerror_clears_preresolved_and_attempts_failover(monkeypatch):
    """On OpenDemuxStream playbackerror during startup, keepAlive clears stale preResolved_* and tries failover."""
    p = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
    p.mal_id = 60948
    p.episode = 2
    p.media_type = 'episode'
    p.resume = 31
    p.current_time = 31
    p.path = ''
    p._failover_triggered = False
    p._user_stopped_or_errored = False
    p._playback_stopped = False

    control.playerWindow.setProperty('kanso.preResolved_url', 'https://dead.cdn/ep2.mkv')
    control.playerWindow.setProperty('kanso.preResolved_malId', '60948')
    control.playerWindow.setProperty('kanso.preResolved_episode', '2')

    fake_monitor = MagicMock()
    fake_monitor.playbackerror = True
    monkeypatch.setattr(player, 'Monitor', lambda: fake_monitor)

    failover_reasons = []
    finalize_calls = []

    def fake_failover(reason):
        failover_reasons.append(reason)
        # Pre-resolved property MUST already have been cleared before failover runs!
        assert control.playerWindow.getProperty('kanso.preResolved_url') == ''
        return True

    monkeypatch.setattr(p, '_attempt_midstream_failover', fake_failover)
    monkeypatch.setattr(p, '_finalize_keepalive_cleanup', lambda: finalize_calls.append(1))
    monkeypatch.setattr(p, '_cleanup_kodi_bookmarks', lambda: None)

    p.keepAlive()

    assert failover_reasons == ['playback_error']
    assert len(finalize_calls) == 1
    assert control.playerWindow.getProperty('kanso.preResolved_url') == ''


def test_player_keepalive_startup_timeout_triggers_failover_and_preserves_resume(monkeypatch):
    """When a stall-reload fails to open before keepAlive's 30s startup budget, trigger startup_timeout failover at self.resume."""
    p = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
    p.mal_id = 8917
    p.episode = 9
    p.media_type = 'episode'
    p.resume = 890
    p.current_time = 0
    p.path = ''
    p._failover_triggered = False
    p._user_stopped_or_errored = False
    p._playback_stopped = False

    control.setBool('smartplay.stream_failover', True)
    control.playerWindow.setProperty('kanso.preResolved_url', 'https://megacloud.animanga.fun/proxy?master.m3u8')
    control.playerWindow.clearProperty('kanso.failover_attempts_8917_9')

    fake_monitor = MagicMock()
    fake_monitor.playbackerror = False
    fake_monitor.abortRequested.return_value = False
    fake_monitor.waitForAbort.return_value = False
    monkeypatch.setattr(player, 'Monitor', lambda: fake_monitor)
    monkeypatch.setattr(p, 'isPlayingVideo', lambda: False)

    handoff_routes = []
    finalize_calls = []
    ctx = {
        'sources': [
            {'provider': 'hianime', 'type': 'direct', 'hash': 'https://megacloud.animanga.fun/proxy?master.m3u8'},
            {'provider': 'Premiumize', 'type': 'torrent', 'hash': 'h_backup_pm'},
        ],
        'candidate_index': 0,
        'tried_candidates': [],
        'active_url': 'https://megacloud.animanga.fun/proxy?master.m3u8',
        'active_host': 'megacloud.animanga.fun',
        'media_type': 'episode',
    }
    backup = {
        'source': ctx['sources'][1],
        'url': 'https://pm.cdn/ep9.mkv',
        'headers': {},
        'sub': [],
    }
    monkeypatch.setattr(player.database, 'get_playback_failover_context', lambda m, e: ctx)
    monkeypatch.setattr(player.database, 'save_playback_failover_context', lambda m, e, d: None)
    monkeypatch.setattr('resources.lib.windows.resolver.resolve_failover_candidate', lambda *a, **kw: backup)
    monkeypatch.setattr(p, '_trigger_stream_handoff', lambda route: (handoff_routes.append(route), True)[1])
    monkeypatch.setattr(p, '_finalize_keepalive_cleanup', lambda: finalize_calls.append(1))
    monkeypatch.setattr(p, '_cleanup_kodi_bookmarks', lambda: None)
    monkeypatch.setattr(control, 'notify', lambda *a, **kw: None)

    p.keepAlive()

    assert fake_monitor.waitForAbort.call_count == 60
    assert len(handoff_routes) == 1
    assert 'play/8917/9?resume=890&auto_resume=1' in handoff_routes[0]
    assert len(finalize_calls) == 1

    # Negative control: when Kodi is aborting, keepAlive must NOT trigger startup_timeout failover
    p2 = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
    p2.mal_id = 8917
    p2.episode = 9
    p2.media_type = 'episode'
    p2.resume = 890
    p2.current_time = 0
    p2.path = ''
    p2._failover_triggered = False
    p2._user_stopped_or_errored = False
    p2._playback_stopped = False

    abort_monitor = MagicMock()
    abort_monitor.playbackerror = False
    abort_monitor.abortRequested.return_value = True
    abort_monitor.waitForAbort.return_value = True
    monkeypatch.setattr(player, 'Monitor', lambda: abort_monitor)
    monkeypatch.setattr(p2, 'isPlayingVideo', lambda: False)
    abort_failovers = []
    monkeypatch.setattr(p2, '_attempt_midstream_failover', lambda reason: (abort_failovers.append(reason), True)[1])
    monkeypatch.setattr(p2, '_finalize_keepalive_cleanup', lambda: None)
    monkeypatch.setattr(p2, '_cleanup_kodi_bookmarks', lambda: None)

    p2.keepAlive()
    assert abort_failovers == []


def test_hianime_scrape_mirror_aborts_immediately_after_search_when_canceled(monkeypatch):
    """If parent getSources() times out while _resolve_anime_id is in-flight, _scrape_mirror must skip episodes/servers/extraction."""
    monkeypatch.setattr(client, 'is_connectivity_gate_tripped', lambda: False)
    ev = threading.Event()
    pages._tls_scrape.cancel_event = ev

    calls = {'episode': 0, 'servers': 0, 'extract': 0, 'parallel': 0}
    src = hianime.Sources()

    def slow_resolve_anime_id(*args, **kwargs):
        ev.set()  # Parent timed out while search was running
        return '411'

    monkeypatch.setattr(src, '_resolve_anime_id', slow_resolve_anime_id)
    monkeypatch.setattr(src, '_resolve_episode_id', lambda *a, **kw: calls.__setitem__('episode', calls['episode'] + 1) or 'ep-1')
    monkeypatch.setattr(src, '_resolve_servers', lambda *a, **kw: calls.__setitem__('servers', calls['servers'] + 1) or {'dub': [{'url': 'https://megaplay.buzz/e/1', 'name': 'HD-1', 'domain': 'megaplay.buzz'}]})
    monkeypatch.setattr(hianime, 'extract_megaplay_sources', lambda *a, **kw: calls.__setitem__('extract', calls['extract'] + 1) or {'sources': [{'file': 'https://cdn/1.m3u8'}]})
    monkeypatch.setattr(hianime.utils, 'parallel_process', lambda *a, **kw: calls.__setitem__('parallel', calls['parallel'] + 1) or [])

    try:
        res = src._scrape_mirror('https://hianime.at/', "Hell's Paradise", {}, 46569, 1, ['dub'], ['ayame', 'ryu', 'volt'])
        assert res == []
        assert calls == {'episode': 0, 'servers': 0, 'extract': 0, 'parallel': 0}
    finally:
        pages._tls_scrape.cancel_event = None
        hianime._ANIME_ID_CACHE.pop(('https://hianime.at/', '46569'), None)


def test_hianime_scrape_mirror_aborts_before_megaplay_extraction_when_canceled(monkeypatch):
    """If cancel fires after _resolve_servers returns, _scrape_mirror must not call extract_megaplay_sources or parallel_process."""
    monkeypatch.setattr(client, 'is_connectivity_gate_tripped', lambda: False)
    ev = threading.Event()
    pages._tls_scrape.cancel_event = ev

    calls = {'extract': 0, 'parallel': 0}
    src = hianime.Sources()
    monkeypatch.setattr(src, '_resolve_anime_id', lambda *a, **kw: '411')
    monkeypatch.setattr(src, '_resolve_episode_id', lambda *a, **kw: 'ep-1')

    def slow_servers(*args, **kwargs):
        ev.set()
        return {'dub': [{'url': 'https://megaplay.buzz/e/1', 'name': 'HD-1', 'domain': 'megaplay.buzz'}]}

    monkeypatch.setattr(src, '_resolve_servers', slow_servers)
    monkeypatch.setattr(hianime, 'extract_megaplay_sources', lambda *a, **kw: calls.__setitem__('extract', calls['extract'] + 1) or {'sources': [{'file': 'https://cdn/1.m3u8'}]})
    monkeypatch.setattr(hianime.utils, 'parallel_process', lambda *a, **kw: calls.__setitem__('parallel', calls['parallel'] + 1) or [])

    try:
        res = src._scrape_mirror('https://hianime.at/', "Hell's Paradise", {}, 46569, 1, ['dub'], ['ayame', 'ryu', 'volt'])
        assert res == []
        assert calls == {'extract': 0, 'parallel': 0}
    finally:
        pages._tls_scrape.cancel_event = None
        hianime._ANIME_ID_CACHE.pop(('https://hianime.at/', '46569'), None)


def test_skip_precision_eof_clamp_and_200ms_boundary_polling(monkeypatch):
    """Verify sub-second float bounds, EOF-safe outro clamp, and 200ms polling near skip boundaries."""
    from resources.lib.ui import playback_monitor

    # 1. Chapter extraction preserves sub-second float precision and clamps outro_end inside total_time
    chapters = [
        {'title': 'Prologue', 'start': 0.0, 'end': 93.45},
        {'title': 'Opening', 'start': 93.45, 'end': 183.45},
        {'title': 'Part A', 'start': 183.45, 'end': 1375.25},
        {'title': 'Ending', 'start': 1375.25, 'end': 1465.0},
    ]
    windows = playback_monitor.extract_chapter_skip_windows(
        chapters, total_time=1465.0, skipintro_offset=0, skipoutro_offset=1
    )
    assert windows['intro']['start'] == 93.45
    assert windows['intro']['end'] == 183.45
    assert windows['outro']['start'] == 1376.25
    assert windows['outro']['end'] == 1464.5  # clamped safely below 1465.0 EOF

    # 2. _run_unified_episode_monitor tightens to 1x200ms near outro boundary and triggers accurately
    p = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
    p.mal_id = 46569
    p.episode = 7
    p.media_type = 'episode'
    p.total_time = 1465
    p.current_time = 1373
    p.updated = True
    p.update_percent = 80
    p._playback_stopped = False
    p._monitor = None
    p.skipintro_aniskip = True
    p.skipintro_aniskip_auto = True
    p.skipintro_start = 93.45
    p.skipintro_end = 183.45
    p.skipoutro_aniskip = True
    p.skipoutro_aniskip_auto = True
    p.skipoutro_start = 1376.25
    p.skipoutro_end = 1464.5

    # Playback approaches 1376.25 in 0.2s steps starting from 1375.85 (within 6s boundary window)
    positions = iter([1375.85, 1376.05, 1376.25])
    seeks = []
    sleep_calls = []

    monkeypatch.setattr(p, 'isPlaying', lambda: True)
    monkeypatch.setattr(p, 'getTime', lambda: next(positions))
    monkeypatch.setattr(p, '_safe_seek_time', lambda target: seeks.append(target) or True)
    monkeypatch.setattr(p, '_trigger_background_prescrape', lambda: None)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda _: False)
    monkeypatch.setattr(player.xbmc, 'sleep', lambda ms: sleep_calls.append(ms))

    p._run_unified_episode_monitor()

    assert seeks == [1464.5]
    # First two iterations waited only 1x200ms each (NOT 10x200ms = 2000ms) while approaching 1376.25!
    assert len(sleep_calls) <= 3
    assert all(ms == 200 for ms in sleep_calls)


def test_apply_skip_interval_never_overwrites_embedded_chapters():
    """Guard inside _apply_skip_interval ensures async API threads cannot race and clobber embedded chapters."""
    p = player.WatchlistPlayer.__new__(player.WatchlistPlayer)
    p.total_time = 1465
    p.skipintro_offset = 0
    p.skipoutro_offset = 1
    p.skipintro_from_chapters = True
    p.skipoutro_from_chapters = True
    p.skipintro_start = 0.0
    p.skipintro_end = 90.0
    p.skipoutro_start = 1376.0
    p.skipoutro_end = 1464.5
    p._skipintro_source = 'chapter'
    p._skipoutro_source = 'chapter'

    assert p._apply_skip_interval('intro', {'startTime': 15.5, 'endTime': 105.2}, 'aniskip') is False
    assert p._apply_skip_interval('outro', {'startTime': 1360.0, 'endTime': 1451.0}, 'aniskip') is False
    assert p.skipintro_start == 0.0
    assert p.skipintro_end == 90.0
    assert p.skipoutro_start == 1376.0
    assert p.skipoutro_end == 1464.5
