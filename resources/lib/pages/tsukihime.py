# -*- coding: utf-8 -*-
"""TsukiHime (api.tsukihime.org) ID-indexed torrent provider for Kanso.

Looks up anime directly by MAL/AniList/AniDB ID, fetches episode + batch torrents in parallel,
runs standard source filtering (including sequel alias parity) and a single batched Debrid check.
"""

import base64
import re
from functools import partial
from urllib.parse import quote

from resources.lib.debrid import Debrid
from resources.lib.ui import client, control, database, source_utils, utils
from resources.lib.ui.BrowserBase import BrowserBase

_TRACKERS = (
    'http://nyaa.tracker.wf:7777/announce',
    'udp://tracker.opentrackr.org:1337/announce',
    'udp://open.stealth.si:80/announce',
    'udp://exodus.desync.com:6969/announce',
)
_HASH_RE = re.compile(r'^(?:[0-9a-fA-F]{40}|[A-Za-z2-7]{32})$')
_PAGE_SIZE = 100


def _should_abort_scrape():
    if control.abort_requested() or client.is_connectivity_gate_tripped():
        return True
    try:
        from resources.lib import pages as _pages
        return _pages.is_scrape_canceled()
    except Exception:
        return False


def _api_get(path, params=None):
    """Fetch JSON object from TsukiHime API, or None on any failure/abort."""
    if _should_abort_scrape():
        return None
    response = client.get(f'{Sources._BASE_URL}{path}', params=params, timeout=15)
    if not response or not response.ok:
        return None
    data = response.json(default=None)
    return data if isinstance(data, dict) else None


def _lookup_anime(mal_id, anilist_id=None, anidb_id=None):
    """Resolve TsukiHime anime record by MAL, AniList, or AniDB ID."""
    for route, value in (('mal', mal_id), ('anilist', anilist_id), ('anidb', anidb_id)):
        if not str(value or '').isdigit() or _should_abort_scrape():
            continue
        data = _api_get(f'/v1/animes/{route}/{int(value)}')
        if data and data.get('id'):
            return {'id': int(data['id']), 'is_movie': int(data.get('is_movie') or 0)}
    return None


def _normalize_hash(value):
    """Return lowercase 40-char hex infohash (converting 32-char base32) or ''."""
    raw = str(value or '').strip()
    if not _HASH_RE.match(raw):
        return ''
    if len(raw) == 32:
        try:
            return base64.b32decode(raw.upper()).hex()
        except Exception:
            return ''
    return raw.lower()


class Sources(BrowserBase):
    _BASE_URL = 'https://api.tsukihime.org'

    def __init__(self):
        self.cached = []
        self.uncached = []
        self.sources = []
        self.filter_kwargs = {}
        self.season_episode = None
        self.absolute_episode = None

    def _resolve_anime(self, mal_id, rescrape=False):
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
            return _lookup_anime(mal_id, anilist_id, anidb_id)
        return database.get(_lookup_anime, 24, mal_id, anilist_id, anidb_id, key='tsukihime')

    @staticmethod
    def _format_size(filesize_bytes):
        try:
            size = float(filesize_bytes)
        except (ValueError, TypeError):
            return '0 B'
        for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
            if size < 1024:
                return f'{size:.2f} {unit}'
            size /= 1024.0
        return f'{size:.2f} PB'

    @staticmethod
    def _build_magnet(info_hash, name):
        trackers = ''.join(f'&tr={quote(t, safe="")}' for t in _TRACKERS)
        return f'magnet:?xt=urn:btih:{info_hash}&dn={quote(name or "", safe="")}{trackers}'

    def _fetch_episode(self, anime_id, episode):
        results = []
        for offset in (0, _PAGE_SIZE):
            if _should_abort_scrape():
                break
            data = _api_get(
                f'/v1/animes/{anime_id}/episodes/{int(episode)}',
                {'limit': _PAGE_SIZE, 'offset': offset},
            )
            if not data:
                break
            results.extend(data.get('results') or [])
            if int(data.get('total') or 0) <= offset + _PAGE_SIZE:
                break
        return results

    def _fetch_batches(self, anime_id):
        if _should_abort_scrape():
            return []
        data = _api_get(
            '/v1/torrents',
            {'anime_id': anime_id, 'limit': _PAGE_SIZE, 'sort_by': 'totalsize', 'order': 'desc'},
        )
        results = (data or {}).get('results') or []
        return [r for r in results if r.get('episode_no') is None and int(r.get('filecount') or 0) != 1]

    def _results_to_list(self, results):
        items = []
        seen = set()
        for item in results:
            if not isinstance(item, dict):
                continue
            info_hash = _normalize_hash(item.get('btih'))
            if not info_hash or info_hash in seen:
                continue
            seen.add(info_hash)
            name = str(item.get('name') or '')
            size = int(item.get('totalsize') or 0)
            entry = {
                'name': name,
                'magnet': self._build_magnet(info_hash, name),
                'hash': info_hash,
                'size': self._format_size(size),
                'byte_size': size,
                'seeders': 0,
                'leechers': 0,
                'downloads': 0,
                'date': int(item.get('source_date') or 0),
            }
            if item.get('episode_no') is None and int(item.get('filecount') or 0) > 1:
                entry['package'] = True
                entry['is_pack'] = True
            items.append(entry)
        return items

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        empty = {'cached': [], 'uncached': []}
        if _should_abort_scrape():
            return empty
        try:
            hints = hints or {}
            self.filter_kwargs = source_utils.filter_kwargs(hints)
            self.season_episode = hints.get('season_episode')
            self.absolute_episode = hints.get('absolute_episode')

            anime = self._resolve_anime(mal_id, rescrape=bool(rescrape))
            if not anime or _should_abort_scrape():
                return empty

            if media_type == 'movie':
                self.sources = self.get_movie_sources(anime['id'], mal_id)
            else:
                self.sources = self.get_episode_sources(anime['id'], mal_id, episode, season, part)
            self.append_cache_uncached_noduplicates()
            control.log(f'TsukiHime: {len(self.cached)} cached, {len(self.uncached)} uncached returned')
            return {'cached': self.cached, 'uncached': self.uncached}
        except Exception as e:
            control.log(f'TsukiHime: scrape failed: {e}', 'warning')
            return empty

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

    def get_episode_sources(self, anime_id, mal_id, episode, season, part):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2)

        numbers = []
        for number in (episode, self.season_episode, self.absolute_episode):
            if str(number or '').isdigit():
                n = int(number)
                if n > 0 and n not in numbers:
                    numbers.append(n)

        tasks = [('episode', n) for n in numbers] + [('batch', None)]

        def run(task):
            if _should_abort_scrape():
                return []
            kind, number = task
            try:
                return self._fetch_batches(anime_id) if kind == 'batch' else self._fetch_episode(anime_id, number)
            except Exception as e:
                control.log(f'TsukiHime: {kind} request failed: {e}', 'warning')
                return []

        raw = []
        for results in utils.parallel_process(tasks, run):
            raw.extend(results)

        list_ = self._results_to_list(raw)
        if not list_ or _should_abort_scrape():
            return []
        filtered = source_utils.filter_sources(
            'tsukihime', list_, mal_id, int(season_zfill), int(episode_zfill), part, **self.filter_kwargs
        )
        control.log(f'TsukiHime: {len(raw)} raw, {len(list_)} unique, {len(filtered)} after filter')
        return self._debrid_split(filtered, mal_id, episode_zfill, 'episode')

    def get_movie_sources(self, anime_id, mal_id):
        data = _api_get('/v1/torrents', {'anime_id': anime_id, 'limit': _PAGE_SIZE})
        raw = (data or {}).get('results') or []
        list_ = self._results_to_list(raw)
        if not list_ or _should_abort_scrape():
            return []
        filtered = source_utils.filter_sources('tsukihime', list_, mal_id)
        control.log(f'TsukiHime: movie {len(raw)} raw, {len(list_)} unique, {len(filtered)} after filter')
        return self._debrid_split(filtered, mal_id, '1', 'movie')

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

    def append_cache_uncached_noduplicates(self):
        unique = {}
        for source in self.sources:
            key = (source.get('hash'), source.get('debrid_provider'))
            if not key[0]:
                continue
            current = unique.get(key)
            if current is None or source.get('byte_size', 0) > current.get('byte_size', 0):
                unique[key] = source
        self.cached = [s for s in unique.values() if s.get('cached')]
        self.uncached = [s for s in unique.values() if not s.get('cached')]
