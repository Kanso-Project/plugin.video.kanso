import re

from functools import partial
from resources.lib.debrid import Debrid
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import database, source_utils, control, client, utils, domains


class Sources(TorrentScraperBase):
    _BASE_URL = domains.get_domain('torrentio', 'https://torrentio.strem.fun')

    def __init__(self):
        self.media_type = None
        self.cached = []
        self.uncached = []
        self.sources = []
        self.kitsu_id = None
        self.imdb_id = None
        self.thetvdb_season = None
        self.rescrape = False
        self.filter_kwargs = {}
        self.absolute_episode = None

    def _build_config(self):
        providers = control.getStringList('torrentio.config')
        if providers:
            return f"providers={','.join(providers)}"
        return ''

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        self.media_type = media_type
        self.rescrape = rescrape
        self.filter_kwargs = source_utils.filter_kwargs(hints)
        self.absolute_episode = (hints or {}).get('absolute_episode')

        show_ids = database.resolve_mappings_with_fallback(
            mal_id,
            required_keys=('kitsu_id', 'imdb_id'),
            require_all=False,
            fetch_remote=False,
        )
        if show_ids:
            self.kitsu_id = show_ids.get('kitsu_id')
            self.imdb_id = show_ids.get('imdb_id')
            self.thetvdb_season = show_ids.get('thetvdb_season') or show_ids.get('season')

        if not self.kitsu_id and not self.imdb_id:
            control.log('Torrentio: No kitsu_id or imdb_id found, skipping', 'info')
            return {'cached': [], 'uncached': []}

        if media_type == 'movie':
            return self.get_movie_sources(mal_id)

        episode_num = int(episode) if episode is not None else 1
        self.sources = self.process_torrentio_episodes(mal_id, episode_num, season, part)

        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def get_movie_sources(self, mal_id):
        self.sources = self.process_torrentio_movie(mal_id)

        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def process_torrentio_episodes(self, mal_id, episode, season, part):
        ep_int = int(episode)
        ep_zfill = str(ep_int).zfill(2)
        config = self._build_config()
        path = f"/{config}" if config else ""
        if self.kitsu_id:
            stream_id = f"kitsu:{self.kitsu_id}:{ep_int}"
        else:
            season_num = int(season or self.thetvdb_season or 1)
            imdb_ep = int(self.absolute_episode) if self.absolute_episode else ep_int
            stream_id = f"{self.imdb_id}:{season_num}:{imdb_ep}"
        url = f"{self._BASE_URL}{path}/stream/series/{stream_id}.json"
        control.log(f"Torrentio: Fetching episode sources from {stream_id}")

        response = client.get(url, timeout=10)
        if not response:
            return []

        data = response.json()
        if not data:
            return []

        list_ = self._parse_stream_list(data)
        control.log(f"Torrentio: Got {len(list_)} raw streams")
        if not list_:
            return []

        season_int = int(season) if season else None
        filtered_list = source_utils.filter_sources(
            'torrentio', list_, mal_id, season_int, ep_int, part, **self.filter_kwargs
        )
        control.log(f"Torrentio: {len(filtered_list)} sources after filtering")
        return self._check_debrid_cache_and_build(
            filtered_list,
            ep_zfill,
            self.parse_torrentio_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    def process_torrentio_movie(self, mal_id):
        config = self._build_config()
        path = f"/{config}" if config else ""
        stream_id = f"kitsu:{self.kitsu_id}" if self.kitsu_id else f"{self.imdb_id}"
        url = f"{self._BASE_URL}{path}/stream/movie/{stream_id}.json"
        control.log(f"Torrentio: Fetching movie sources from {stream_id}")

        response = client.get(url, timeout=10)
        if not response:
            return []

        data = response.json()
        if not data:
            return []

        list_ = self._parse_stream_list(data)
        control.log(f"Torrentio: Got {len(list_)} raw movie streams")
        if not list_:
            return []

        filtered_list = source_utils.filter_sources('torrentio', list_, mal_id)
        return self._check_debrid_cache_and_build(
            filtered_list,
            '1',
            self.parse_torrentio_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    @staticmethod
    def _parse_stream_list(data):
        re_seeders = re.compile(r'👤\s*(\d+)')
        re_provider = re.compile(r'⚙️\s*(.+)')

        list_ = []
        for stream in data.get('streams', []):
            torrent_hash = (stream.get('infoHash') or '').lower()
            if not torrent_hash:
                continue

            title = stream.get('title', '')
            name = title.split('\n', 1)[0].strip()
            if not name:
                continue

            behaviorhints = stream.get('behaviorHints', {})
            match_seeders = re_seeders.search(title)
            match_provider = re_provider.search(title)
            size_match = re.search(r'([\d.]+\s*[GMKT]B)', title, re.IGNORECASE)

            list_.append({
                'name': name,
                'hash': torrent_hash,
                'magnet': f"magnet:?xt=urn:btih:{torrent_hash}&dn={name}",
                'filename': behaviorhints.get('filename', ''),
                'size': size_match.group(1) if size_match else 'NA',
                'seeders': int(match_seeders.group(1)) if match_seeders else 0,
                'source_provider': match_provider.group(1).strip() if match_provider else '',
            })

        return list_

    @staticmethod
    def parse_torrentio_view(res, episode, cached=True):
        provider_label = f"Tio ({res['source_provider']})" if res.get('source_provider') else 'Torrentio'
        return TorrentScraperBase.build_torrent_source(
            res,
            episode,
            provider_label,
            cached=cached,
            parse_size_str=True,
            mark_batch_if_pack=True,
            extra_fields={
                'filename': res.get('filename', ''),
                'per_episode_size': True,
            },
        )
