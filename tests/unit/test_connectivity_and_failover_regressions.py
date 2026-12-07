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
