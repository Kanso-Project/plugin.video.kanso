# -*- coding: utf-8 -*-
"""Thin plugin.video.kanso bridge to the standalone `service.scraper.kanso` (`kanso`) module.

Hosts the shared external scraper discovery/cache/health helpers plus the consolidated
`SeaDexBridgeSources` and `TsukiHimeBridgeSources` adapters (retiring duplicate local copies
in `resources/lib/pages/` while preserving Kodi DB caching, Debrid batching, and source filters).
"""

import importlib
from functools import partial
from types import SimpleNamespace

from resources.lib.debrid import Debrid
from resources.lib.ui import client, control, database, source_utils, utils


def get_scraper_module():
    """Import and return the standalone `kanso` package from `service.scraper.kanso/lib`."""
    try:
        import kanso
        return kanso
    except ImportError:
        try:
            control._ensure_kanso_service_on_path()
            import kanso
            return kanso
        except Exception as e:
            control.log(f'ScraperBridge: service.scraper.kanso unavailable ({e})', 'debug')
            return None


def _get_external_torrent_module(provider_name):
    """Return `kanso.sources_kanso.torrents.<provider_name>` from `service.scraper.kanso`, or None."""
    if get_scraper_module() is None:
        return None
    try:
        return importlib.import_module(f'kanso.sources_kanso.torrents.{provider_name}')
    except Exception as e:
        control.log(f'ScraperBridge: provider module {provider_name} unavailable ({e})', 'warning')
        return None


def clear_external_scraper_caches():
    """Clear negative caches, mirror cooldowns, and circuit breakers in service.scraper.kanso."""
    mod = get_scraper_module()
    if mod is None:
        return False
    try:
        return bool(mod.clear_caches())
    except Exception:
        return False


def get_external_scraper_health():
    """Return structured health snapshot from service.scraper.kanso (or None if unavailable)."""
    mod = get_scraper_module()
    if mod is None:
        return None
    try:
        return mod.health_check()
    except Exception:
        return None


def _should_abort_scrape():
    if control.abort_requested() or client.is_connectivity_gate_tripped():
        return True
    try:
        from resources.lib import pages as _pages
        return _pages.is_scrape_canceled()
    except Exception:
        return False


class SeaDexBridgeSources:
    """Consolidated SeaDex adapter delegating API fetch & file parsing to `service.scraper.kanso`."""

    def __init__(self):
        self.sources = []
        self.cached = []
        self.uncached = []

    def _get_anilist_id(self, mal_id, ext_sources_cls):
        mapping = database.get_mappings(mal_id, 'mal_id') or {}
        anilist_id = mapping.get('anilist_id')
        if str(anilist_id or '').isdigit():
            return int(anilist_id)
        anilist_id = database.get(ext_sources_cls.anilist_by_mal, 24, mal_id)
        if anilist_id:
            try:
                database.add_mapping_id(mal_id, 'anilist_id', anilist_id)
            except Exception as e:
                control.log(f'SeaDex: Could not store AniList ID {anilist_id}: {e}', 'warning')
        return anilist_id

    @staticmethod
    def parse_seadex_view(res, episode, cached=True):
        info = source_utils.get_release_info(res)
        if 'SEADEX' not in info:
            info.append('SEADEX')
        if res.get('best') and 'BEST' not in info:
            info.append('BEST')
        source = {
            'release_title': res['name'],
            'hash': res['hash'],
            'type': 'torrent',
            'quality': source_utils.getQuality(res['name']),
            'debrid_provider': res.get('debrid_provider'),
            'provider': 'seadex',
            'episode_re': episode,
            'size': res['size'],
            'byte_size': res.get('byte_size', 0),
            'info': info,
            'lang': source_utils.getAudio_lang(res['name']),
            'channel': source_utils.getAudio_channel(res['name']),
            'sub': source_utils.getSubtitle_lang(res['name']),
            'cached': cached,
            'seeders': res.get('seeders', 0),
        }
        if res.get('package') or res.get('is_pack'):
            source['package'] = True
            source['is_pack'] = True
        if res.get('pack_episode_count'):
            source['pack_episode_count'] = int(res['pack_episode_count'])
        if res.get('episode_byte_size'):
            source['episode_byte_size'] = int(res['episode_byte_size'])
        if not cached:
            source['magnet'] = res['magnet']
            source['type'] += ' (uncached)'
        return source

    def _dedupe_split(self):
        unique = {}
        for src in self.sources:
            key = (src.get('hash'), src.get('debrid_provider'))
            if key[0] and key not in unique:
                unique[key] = src
        self.cached = [s for s in unique.values() if s.get('cached')]
        self.uncached = [s for s in unique.values() if not s.get('cached')]

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        empty = {'cached': [], 'uncached': []}
        if _should_abort_scrape():
            return empty
        ext_mod = _get_external_torrent_module('seadex')
        if ext_mod is None:
            return empty
        try:
            ext_src = ext_mod.Sources()
            hints = hints or {}
            anilist_id = self._get_anilist_id(mal_id, ext_mod.Sources)
            if not anilist_id or _should_abort_scrape():
                return empty

            if rescrape:
                torrents = ext_src.fetch_torrents(anilist_id)
                if torrents is None:
                    torrents = database.get(ext_src.fetch_torrents, 24, anilist_id)
            else:
                torrents = database.get(ext_src.fetch_torrents, 24, anilist_id)
            if not torrents or _should_abort_scrape():
                return empty

            is_movie = media_type == 'movie'
            episode_zfill = '1' if is_movie else str(episode).zfill(2)
            episodes = set()
            if not is_movie:
                for val in (episode, hints.get('season_episode'), hints.get('absolute_episode')):
                    if str(val or '').isdigit():
                        episodes.add(int(val))

            deduped = ext_src.format_torrents_for_episode(
                torrents,
                episodes=None if is_movie else episodes,
                is_movie=is_movie,
            )
            if not deduped or _should_abort_scrape():
                return empty

            cache_list, uncached_list = Debrid().torrentCacheCheck(
                deduped,
                mal_id=mal_id,
                episode=episode_zfill,
                media_type='movie' if is_movie else 'episode',
            )
            cache_list = sorted(cache_list, key=lambda k: not k.get('best'))
            uncached_list = sorted(uncached_list, key=lambda k: not k.get('best'))
            control.log(f'SeaDex: {len(deduped)} torrents -> {len(cache_list)} cached, {len(uncached_list)} uncached')

            self.sources = (
                utils.parallel_process(cache_list, partial(self.parse_seadex_view, episode=episode_zfill))
                if cache_list
                else []
            )
            if control.getBool('show.uncached') and uncached_list:
                self.sources += utils.parallel_process(
                    uncached_list,
                    partial(self.parse_seadex_view, episode=episode_zfill, cached=False),
                )
            self._dedupe_split()
            return {'cached': self.cached, 'uncached': self.uncached}
        except Exception as e:
            control.log(f'SeaDex: Scrape failed: {e}', 'warning')
            return empty


class TsukiHimeBridgeSources:
    """Consolidated TsukiHime adapter delegating API lookups & fetches to `service.scraper.kanso`."""

    def __init__(self):
        self.cached = []
        self.uncached = []
        self.sources = []

    def _resolve_anime(self, mal_id, ext_src, rescrape=False):
        mapping = database.get_mappings(mal_id, 'mal_id') or {}
        anilist_id = mapping.get('anilist_id')
        anidb_id = mapping.get('anidb_id')
        if not anilist_id and not anidb_id:
            try:
                resolved = database.resolve_mappings_with_fallback(
                    mal_id,
                    required_keys=('anilist_id', 'anidb_id'),
                    require_all=False,
                    fetch_remote=True,
                ) or {}
                anilist_id = resolved.get('anilist_id')
                anidb_id = resolved.get('anidb_id')
            except Exception:
                pass
        if rescrape:
            return ext_src.lookup_anime(mal_id, anilist_id, anidb_id)
        return database.get(ext_src.lookup_anime, 24, mal_id, anilist_id, anidb_id, key='tsukihime')

    @staticmethod
    def parse_tsukihime_view(res, episode, cached=True):
        source = {
            'release_title': res['name'],
            'hash': res['hash'],
            'type': 'torrent',
            'quality': source_utils.getQuality(res['name']),
            'debrid_provider': res.get('debrid_provider'),
            'provider': 'tsukihime',
            'episode_re': episode,
            'size': res['size'],
            'byte_size': res.get('byte_size', 0),
            'info': source_utils.get_release_info(res),
            'lang': source_utils.getAudio_lang(res['name']),
            'channel': source_utils.getAudio_channel(res['name']),
            'sub': source_utils.getSubtitle_lang(res['name']),
            'cached': cached,
            'seeders': res.get('seeders', 0),
        }
        if res.get('package') or res.get('is_pack'):
            source['package'] = True
            source['is_pack'] = True
        if not cached:
            source['magnet'] = res['magnet']
            source['type'] += ' (uncached)'
        return source

    def _debrid_split(self, filtered, mal_id, episode, media_type):
        if not filtered or _should_abort_scrape():
            return []
        cache_list, uncached_list = Debrid().torrentCacheCheck(
            filtered, mal_id=mal_id, episode=episode, media_type=media_type
        )
        cache_list = sorted(cache_list, key=lambda k: k.get('date', 0), reverse=True)
        uncached_list = sorted(uncached_list, key=lambda k: k.get('date', 0), reverse=True)
        control.log(f'TsukiHime: {len(filtered)} torrents -> {len(cache_list)} cached, {len(uncached_list)} uncached')
        results = []
        if cache_list:
            results += utils.parallel_process(cache_list, partial(self.parse_tsukihime_view, episode=episode))
        if control.getBool('show.uncached') and uncached_list:
            results += utils.parallel_process(
                uncached_list, partial(self.parse_tsukihime_view, episode=episode, cached=False)
            )
        return results

    def _dedupe_split(self):
        unique = {}
        for src in self.sources:
            key = (src.get('hash'), src.get('debrid_provider'))
            if not key[0]:
                continue
            current = unique.get(key)
            if current is None or src.get('byte_size', 0) > current.get('byte_size', 0):
                unique[key] = src
        self.cached = [s for s in unique.values() if s.get('cached')]
        self.uncached = [s for s in unique.values() if not s.get('cached')]

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        empty = {'cached': [], 'uncached': []}
        if _should_abort_scrape():
            return empty
        ext_mod = _get_external_torrent_module('tsukihime')
        if ext_mod is None:
            return empty
        try:
            ext_src = ext_mod.Sources()
            hints = hints or {}
            filter_kwargs = source_utils.filter_kwargs(hints)
            anime = self._resolve_anime(mal_id, ext_src, rescrape=bool(rescrape))
            if not anime or _should_abort_scrape():
                return empty

            if media_type == 'movie':
                raw = ext_src.fetch_raw_torrents(anime['id'], media_type='movie')
                entries = ext_src.results_to_entries(raw)
                if not entries or _should_abort_scrape():
                    return empty
                filtered = source_utils.filter_sources('tsukihime', entries, mal_id)
                control.log(f'TsukiHime: movie {len(raw)} raw, {len(entries)} unique, {len(filtered)} after filter')
                self.sources = self._debrid_split(filtered, mal_id, '1', 'movie')
            else:
                season_zfill = str(season).zfill(2) if season else '01'
                episode_zfill = str(episode).zfill(2)
                numbers = [
                    n for n in (episode, hints.get('season_episode'), hints.get('absolute_episode'))
                    if str(n or '').isdigit()
                ]
                raw = ext_src.fetch_raw_torrents(anime['id'], episodes=numbers, media_type='tv')
                entries = ext_src.results_to_entries(raw)
                if not entries or _should_abort_scrape():
                    return empty
                filtered = source_utils.filter_sources(
                    'tsukihime', entries, mal_id, int(season_zfill), int(episode_zfill), part, **filter_kwargs
                )
                control.log(f'TsukiHime: {len(raw)} raw, {len(entries)} unique, {len(filtered)} after filter')
                self.sources = self._debrid_split(filtered, mal_id, episode_zfill, 'episode')

            self._dedupe_split()
            control.log(f'TsukiHime: {len(self.cached)} cached, {len(self.uncached)} uncached returned')
            return {'cached': self.cached, 'uncached': self.uncached}
        except Exception as e:
            control.log(f'TsukiHime: scrape failed: {e}', 'warning')
            return empty


seadex_provider = SimpleNamespace(Sources=SeaDexBridgeSources)
tsukihime_provider = SimpleNamespace(Sources=TsukiHimeBridgeSources)
