import json
import re
import urllib.parse
from functools import partial

from resources.lib.debrid import Debrid
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import database, source_utils, control, client, utils, domains


class Sources(TorrentScraperBase):
    _BASE_URL = domains.get_domain('piratebay', 'https://apibay.org')

    def __init__(self):
        self.media_type = None
        self.cached = []
        self.uncached = []
        self.sources = []
        self.rescrape = False
        self.filter_kwargs = {}
        self.absolute_episode = None

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        self._BASE_URL = domains.get_domain('piratebay', 'https://apibay.org')
        query = self._clean_title(query).replace('-', ' ')
        self.media_type = media_type
        self.rescrape = rescrape
        self.filter_kwargs = source_utils.filter_kwargs(hints)
        self.absolute_episode = (hints or {}).get('absolute_episode')

        if media_type == 'movie':
            return self.get_movie_sources(query, mal_id)

        self.sources = self.get_episode_sources(query, mal_id, episode, season, part, status, include_show=True)

        # Remove duplicate sources
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def get_episode_sources(self, show, mal_id, episode, season, part, status, include_show=False):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'
        titles = self._parse_titles(show)

        search_tasks = []
        episodes = 0
        if status in ["FINISHED", "Finished Airing"]:
            show_data = database.get_show(mal_id)
            if show_data and show_data.get('kodi_meta'):
                try:
                    episodes = int(database.loads(show_data['kodi_meta']).get('episodes', 0) or 0)
                except Exception:
                    episodes = 0
            if not episodes:
                try:
                    m_row = database.get_mappings(mal_id, 'mal_id')
                    if isinstance(m_row, dict) and m_row.get('episodes'):
                        episodes = int(m_row['episodes'])
                except Exception:
                    episodes = 0

        for title in titles:
            # 1. Primary episode search: Title "01" (without "- " so Sphinx does not treat it as negation) or "S01E01"
            query1 = f'{title} {episode_zfill}'
            search_tasks.append({'query': query1, 'name': f'primary_ep:{title}'})

            query2 = f'{title} S{season_zfill}E{episode_zfill}'
            search_tasks.append({'query': query2, 'name': f'primary_season_ep:{title}'})

            # 2. Batch/Complete series search (only for finished shows)
            if status in ["FINISHED", "Finished Airing"]:
                query3 = f'{title} Batch'
                search_tasks.append({'query': query3, 'name': f'batch:{title}'})
                if episodes:
                    episodes_zfill = str(episodes).zfill(2)
                    query_range = f'{title} 01-{episodes_zfill}'
                    search_tasks.append({'query': query_range, 'name': f'range:{title}'})

            if include_show:
                search_tasks.append({'query': title, 'name': f'show:{title}'})

        if self.absolute_episode:
            abs_zfill = str(self.absolute_episode).zfill(2)
            base_titles = self._strip_part_titles(titles) or titles[:1]
            for base in base_titles[:2]:
                search_tasks.append({'query': f'{base} S{season_zfill}E{abs_zfill}', 'name': f'split_cour_se:{base}'})
                search_tasks.append({'query': f'{base} {abs_zfill}', 'name': f'split_cour_ep:{base}'})

        control.log(f"PirateBay: Running {len(search_tasks)} searches for episode {episode_zfill}")

        target_show = titles[0] if titles else None
        target_aliases = titles[1:] if len(titles) > 1 else None

        def run_search(task):
            try:
                raw_results = self._fetch_apibay_results(task['query'], cat='205,208')
                if not raw_results:
                    return []
                filtered = source_utils.filter_sources(
                    'piratebay', raw_results, mal_id, int(season_zfill), int(episode_zfill), part,
                    show_title=target_show, aliases=target_aliases, **self.filter_kwargs
                )
                control.log(f"PirateBay: {task['name']} search returned {len(filtered)} sources")
                return filtered
            except Exception as e:
                control.log(f"PirateBay: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        piratebay_sources = self._check_debrid_cache_and_build(
            combined,
            episode_zfill,
            self.parse_piratebay_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
            is_show_pack=True,
            pass_show_pack=True,
        )
        control.log(f"PirateBay: Episode search complete - returning {len(piratebay_sources)} total sources")
        return piratebay_sources

    def get_show_sources(self, show, mal_id, episode, season, part):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'
        titles = self._parse_titles(show)
        search_tasks = [{'query': title, 'name': f'show:{title}'} for title in titles]

        def run_search(task):
            try:
                raw_results = self._fetch_apibay_results(task['query'], cat='205,208')
                if not raw_results:
                    return []
                return source_utils.filter_sources('piratebay', raw_results, mal_id, int(season_zfill), int(episode_zfill), part)
            except Exception as e:
                control.log(f"PirateBay: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        return self._check_debrid_cache_and_build(
            combined,
            episode_zfill,
            self.parse_piratebay_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
            is_show_pack=True,
            pass_show_pack=True,
        )

    def get_movie_sources(self, query, mal_id):
        control.log(f"PirateBay: Searching movie sources for '{query}'")
        titles = self._parse_titles(query)
        search_tasks = [{'query': title, 'name': f'movie:{title}'} for title in titles]

        def run_search(task):
            try:
                raw_results = self._fetch_apibay_results(task['query'], cat='201,207')
                if not raw_results:
                    return []
                return source_utils.filter_sources('piratebay', raw_results, mal_id)
            except Exception as e:
                control.log(f"PirateBay: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        self.sources = self._check_debrid_cache_and_build(
            combined,
            '1',
            self.parse_piratebay_view,
            mal_id=mal_id,
            media_type='movie',
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def process_piratebay_episodes(self, query, mal_id, episode, season, part):
        raw_results = self._fetch_apibay_results(query, cat='205,208')
        if not raw_results:
            return []
        filtered_list = source_utils.filter_sources('piratebay', raw_results, mal_id, int(season), int(episode), part)
        return self._check_debrid_cache_and_build(
            filtered_list,
            episode,
            self.parse_piratebay_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    def process_piratebay_movie(self, query, mal_id):
        raw_results = self._fetch_apibay_results(query, cat='201,207')
        if not raw_results:
            return []
        filtered_list = source_utils.filter_sources('piratebay', raw_results, mal_id)
        return self._check_debrid_cache_and_build(
            filtered_list,
            '1',
            self.parse_piratebay_view,
            mal_id=mal_id,
            media_type='movie',
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    def _fetch_apibay_results(self, query, cat='205,208'):
        clean_q = re.sub(r'[^A-Za-z0-9\s\.-]+', ' ', query).strip()
        url = f"{self._BASE_URL.rstrip('/')}/q.php?q={urllib.parse.quote_plus(clean_q)}&cat={cat}"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json',
        }

        response = client.get(url, headers=headers, timeout=10)
        if not response:
            return []

        try:
            if hasattr(response, 'json'):
                data = response.json()
            elif isinstance(response, (dict, list)):
                data = response
            else:
                sentinel = object()
                data = control.loads_json(str(response), default=sentinel)
                if data is sentinel:
                    raise ValueError("Invalid JSON payload")
        except Exception as e:
            control.log(f"PirateBay: JSON decode error: {e}", 'warning')
            return []

        return self._parse_apibay_results(data)

    def _parse_apibay_results(self, data):
        if isinstance(data, str):
            data = control.loads_json(data, default=[])

        if not isinstance(data, list):
            return []

        results = []
        seen_hashes = set()

        for item in data:
            try:
                # Handle empty API response
                if not isinstance(item, dict):
                    continue
                if str(item.get('id', '')) == '0' or item.get('name') == 'No results returned':
                    continue

                info_hash = str(item.get('info_hash', '')).strip().lower()
                if not info_hash or len(info_hash) != 40 or info_hash in seen_hashes:
                    continue
                seen_hashes.add(info_hash)

                name = str(item.get('name', '')).strip()
                if not name:
                    continue

                seeders = int(item.get('seeders', 0)) if str(item.get('seeders', '')).isdigit() else 0
                leechers = int(item.get('leechers', 0)) if str(item.get('leechers', '')).isdigit() else 0

                try:
                    byte_size = int(item.get('size', 0))
                except (ValueError, TypeError):
                    byte_size = 0
                size_str = self._format_size(byte_size)

                magnet = f"magnet:?xt=urn:btih:{info_hash}&dn={urllib.parse.quote(name)}"

                results.append({
                    'name': name,
                    'hash': info_hash,
                    'magnet': magnet,
                    'size': size_str,
                    'byte_size': byte_size,
                    'seeders': seeders,
                    'leechers': leechers,
                    'downloads': 0,
                })
            except Exception as e:
                control.log(f"PirateBay: error parsing result: {e}", 'warning')
                continue

        return results

    @staticmethod
    def parse_piratebay_view(res, episode, cached=True, is_show_pack=False):
        return TorrentScraperBase.build_torrent_source(
            res,
            episode,
            'piratebay',
            cached=cached,
            is_show_pack=is_show_pack,
        )
