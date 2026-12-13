# -*- coding: utf-8 -*-
"""SeaDex (releases.moe) curated torrent provider for Kanso.

Queries SeaDex's PocketBase API directly by AniList ID for community-curated best release(s)
per anime, filters batch file lists by episode number, checks Debrid cache in one batch,
and tags results with SEADEX / BEST.
"""

import base64
import re
from functools import partial
from urllib.parse import quote

from resources.lib.debrid import Debrid
from resources.lib.ui import client, control, database, source_utils, torrent_meta, utils
from resources.lib.ui.BrowserBase import BrowserBase


def _should_abort_scrape():
    if control.abort_requested() or client.is_connectivity_gate_tripped():
        return True
    try:
        from resources.lib import pages as _pages
        return _pages.is_scrape_canceled()
    except Exception:
        return False


class Sources(BrowserBase):
    _BASE_URL = 'https://seadex.moe/api/collections/entries/records'
    _ANILIST_URL = 'https://graphql.anilist.co'
    _TRACKERS = (
        'http://nyaa.tracker.wf:7777/announce',
        'udp://open.stat.eu:6969/announce',
        'udp://tracker.opentrackr.org:1337/announce',
        'udp://exodus.desync.com:6969/announce',
    )
    _VIDEO_FILE = re.compile(r'\.(?:mkv|mp4|avi|m2ts|ts|webm|mov|wmv)$', re.IGNORECASE)
    _EPISODE_TOKEN = re.compile(
        r'\s*(?:\bS\d{1,2}E\d{1,4}(?:v\d)?\b|-\s?\d{1,4}(?:v\d)?(?=[\s\[(._]|$))',
        re.IGNORECASE,
    )

    def __init__(self):
        self.sources = []
        self.cached = []
        self.uncached = []

    @staticmethod
    def _anilist_by_mal(mal_id):
        """Return AniList ID for a MAL ID via AniList GraphQL, or None on failure."""
        if _should_abort_scrape():
            return None
        query = 'query ($idMal: Int) { Media(idMal: $idMal, type: ANIME) { id } }'
        response = client.post(
            Sources._ANILIST_URL,
            json_data={'query': query, 'variables': {'idMal': int(mal_id)}},
            timeout=10,
        )
        if not response or not response.ok:
            return None
        data = response.json(default={})
        media_id = ((data.get('data') or {}).get('Media') or {}).get('id')
        return int(media_id) if str(media_id or '').isdigit() else None

    def _get_anilist_id(self, mal_id):
        mapping = database.get_mappings(mal_id, 'mal_id') or {}
        anilist_id = mapping.get('anilist_id')
        if str(anilist_id or '').isdigit():
            return int(anilist_id)
        anilist_id = database.get(self._anilist_by_mal, 24, mal_id)
        if anilist_id:
            try:
                database.add_mapping_id(mal_id, 'anilist_id', anilist_id)
            except Exception as e:
                control.log(f'SeaDex: Could not store AniList ID {anilist_id}: {e}', 'warning')
        return anilist_id

    @staticmethod
    def _info_hash(value):
        """Return lowercase 40-hex infohash from hex or 32-base32, else None."""
        raw = str(value or '').strip()
        if re.fullmatch(r'[0-9a-fA-F]{40}', raw):
            return raw.lower()
        if re.fullmatch(r'[A-Za-z2-7]{32}', raw):
            try:
                return base64.b16encode(base64.b32decode(raw.upper())).decode('ascii').lower()
            except Exception:
                return None
        return None

    @staticmethod
    def _fetch_torrents(anilist_id):
        """Return recommended torrents for an AniList ID ([] if none, None on request failure)."""
        if _should_abort_scrape():
            return None
        response = client.get(
            Sources._BASE_URL,
            params={'filter': f'alID={int(anilist_id)}', 'expand': 'trs'},
            timeout=15,
        )
        if not response or not response.ok:
            status = getattr(response, 'status_code', None) if response is not None else None
            control.log(
                f'SeaDex: API fetch failed for alID={anilist_id} (status={status})',
                'warning',
            )
            return None
        payload = response.json(default=None)
        if not isinstance(payload, dict):
            control.log(f'SeaDex: API returned non-JSON payload for alID={anilist_id}', 'warning')
            return None
        items = payload.get('items') or []
        torrents = []
        for item in items:
            if not isinstance(item, dict):
                continue
            for tr in (item.get('expand') or {}).get('trs') or []:
                if not isinstance(tr, dict):
                    continue
                info_hash = Sources._info_hash(tr.get('infoHash'))
                if not info_hash:
                    continue
                files = [
                    (str(f.get('name') or ''), int(f.get('length') or 0))
                    for f in (tr.get('files') or [])
                    if isinstance(f, dict)
                ]
                torrents.append({
                    'hash': info_hash,
                    'group': str(tr.get('releaseGroup') or ''),
                    'tracker': str(tr.get('tracker') or ''),
                    'best': bool(tr.get('isBest')),
                    'dual': bool(tr.get('dualAudio')),
                    'files': files,
                })
        return torrents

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

    @classmethod
    def _video_files(cls, torrent):
        return [(name, length) for name, length in (torrent.get('files') or []) if cls._VIDEO_FILE.search(name)]

    _EXTRA_VIDEO = re.compile(
        r'(?:^|[/\\_\s\-\[(])(?:ncop|nced|creditless|pv|cm|menu|trailer|teaser|preview|extras?|specials?)(?:[/\\_\s\-\]).0-9]|$)',
        re.IGNORECASE,
    )

    @classmethod
    def _release_name(cls, torrent):
        """Derive a clean release title from the first main episode video file so quality/audio tags parse accurately."""
        videos = cls._video_files(torrent)
        files = torrent.get('files') or []
        main_videos = [v for v in videos if not cls._EXTRA_VIDEO.search(v[0])]
        chosen = main_videos[0][0] if main_videos else (videos[0][0] if videos else (files[0][0] if files else ''))
        first_name = chosen
        stem = cls._VIDEO_FILE.sub('', first_name)
        name = cls._EPISODE_TOKEN.sub('', stem.rsplit('/', 1)[-1]).strip()
        name = re.sub(r'\s{2,}', ' ', name)
        group = torrent.get('group') or ''
        if group and group.lower() not in name.lower():
            name = f'[{group}] {name}' if name else f'[{group}] SeaDex release'
        if torrent.get('dual') and 'dual audio' not in name.lower():
            name += ' [Dual Audio]'
        if len(videos) > 1:
            name += ' [Batch]'
        return name or 'SeaDex release'

    @classmethod
    def _has_episode(cls, torrent, episodes):
        """Return True when a video file in the torrent matches one of the target episode numbers."""
        videos = cls._video_files(torrent)
        if len(videos) == 1 and 1 in episodes:
            return True
        patterns = [source_utils.get_cache_check_reg(ep) for ep in episodes]
        for name, _ in videos:
            path = re.sub(r'\[.*?]', '', name.rsplit('/', 1)[-1])
            if any(p.search(path) for p in patterns):
                return True
        return False

    def _to_list(self, torrents, episodes=None):
        items = []
        for tr in torrents:
            files = tr.get('files') or []
            byte_size = sum(length for _, length in files)
            name = self._release_name(tr)
            videos = self._video_files(tr)
            ep_bytes, ep_count = torrent_meta.match_episode_file_size(files, episodes)
            if ep_count <= 0:
                main_videos = [v for v in videos if not self._EXTRA_VIDEO.search(v[0])]
                ep_count = len(main_videos) or len(videos)
            trackers = ''.join(f'&tr={quote(t, safe="")}' for t in self._TRACKERS)
            entry = {
                'name': name,
                'magnet': f"magnet:?xt=urn:btih:{tr['hash']}&dn={quote(name)}{trackers}",
                'hash': tr['hash'],
                'size': self._format_size(byte_size),
                'byte_size': byte_size,
                'seeders': 0,
                'leechers': 0,
                'downloads': 0,
                'best': bool(tr.get('best')),
            }
            if ep_bytes > 0:
                entry['episode_byte_size'] = ep_bytes
            if len(videos) > 1:
                entry['package'] = True
                entry['is_pack'] = True
                if ep_count > 1:
                    entry['pack_episode_count'] = ep_count
            items.append(entry)
        return items

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        empty = {'cached': [], 'uncached': []}
        if _should_abort_scrape():
            return empty
        try:
            return self._get_sources(mal_id, episode, media_type, hints or {}, rescrape=bool(rescrape))
        except Exception as e:
            control.log(f'SeaDex: Scrape failed: {e}', 'warning')
            return empty

    def _get_sources(self, mal_id, episode, media_type, hints, rescrape=False):
        empty = {'cached': [], 'uncached': []}
        anilist_id = self._get_anilist_id(mal_id)
        if not anilist_id or _should_abort_scrape():
            return empty
        if rescrape:
            torrents = self._fetch_torrents(anilist_id)
            if torrents is None:
                torrents = database.get(self._fetch_torrents, 24, anilist_id)
        else:
            torrents = database.get(self._fetch_torrents, 24, anilist_id)
        if not torrents or _should_abort_scrape():
            return empty

        is_movie = media_type == 'movie'
        episode_zfill = '1' if is_movie else str(episode).zfill(2)
        episodes = set()
        if not is_movie:
            for val in (episode, hints.get('season_episode'), hints.get('absolute_episode')):
                if str(val or '').isdigit():
                    episodes.add(int(val))
            torrents = [t for t in torrents if self._has_episode(t, episodes)]
            if not torrents:
                return empty

        deduped = list({i['hash']: i for i in self._to_list(torrents, episodes=None if is_movie else episodes)}.values())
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

        mapfunc = partial(self.parse_seadex_view, episode=episode_zfill)
        self.sources = utils.parallel_process(cache_list, mapfunc) if cache_list else []
        if control.getBool('show.uncached') and uncached_list:
            self.sources += utils.parallel_process(
                uncached_list,
                partial(self.parse_seadex_view, episode=episode_zfill, cached=False),
            )
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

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

    def append_cache_uncached_noduplicates(self):
        unique = {}
        for source in self.sources:
            key = (source.get('hash'), source.get('debrid_provider'))
            if key[0] and key not in unique:
                unique[key] = source
        self.cached = [s for s in unique.values() if s.get('cached')]
        self.uncached = [s for s in unique.values() if not s.get('cached')]
