import re
import time

from functools import partial
from resources.lib.debrid import Debrid
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import database, source_utils, control, client, utils, domains

_MEDIA_ID_CACHE = {}
_MEDIA_ID_TTL_SECS = 24 * 3600


class Sources(TorrentScraperBase):
    _BASE_URL = domains.get_domain('nekobt', 'https://nekobt.to/api/v1')

    def __init__(self):
        self.media_type = None
        self.cached = []
        self.uncached = []
        self.sources = []
        self.media_id = None
        self.rescrape = False
        self.filter_kwargs = {}
        self.absolute_episode = None
        self.season_episode = None
        self.tvdb_hint = None

    def _get_tvdb_id(self, mal_id):
        """Look up the TVDB ID from mappings.db with live AniZip/Simkl overlay fallback."""
        mapping = database.resolve_mappings_with_fallback(mal_id, required_keys=('thetvdb_id',), fetch_remote=False) or {}
        # Movies, OVAs and specials can store their type ('movie', 'OVA', ...) in thetvdb_id instead of a number
        for tvdb_id in (mapping.get('thetvdb_id'), self.tvdb_hint):
            if str(tvdb_id or '').isdigit():
                return int(tvdb_id)
        return None

    def _resolve_media_id(self, titles, mal_id):
        """Search nekoBT /media/search by title and match by TVDB ID or strict title score (>= 100)."""
        cache_key = str(mal_id) if mal_id is not None else None
        if cache_key and not getattr(self, 'rescrape', False):
            cached = _MEDIA_ID_CACHE.get(cache_key)
            if cached and cached[0] > time.monotonic():
                return cached[1]
        tvdb_id = self._get_tvdb_id(mal_id)
        search_titles = list(titles or [])
        for base in self._strip_part_titles(search_titles) + self._strip_season_titles(search_titles):
            if base not in search_titles:
                search_titles.append(base)
        best_fallback_id = None
        best_fallback_score = 0
        for title in search_titles:
            response = client.get(f"{self._BASE_URL.rstrip('/')}/media/search", params={'query': title, 'limit': 10}, timeout=6)
            if not response or response.status_code != 200:
                continue
            try:
                data = response.json(default={})
                if data.get('error') or 'data' not in data:
                    continue
                results = data['data'].get('results', [])
                # If we have a TVDB ID, match on it for precision
                if tvdb_id:
                    for media in results:
                        if media.get('tvdbId') == tvdb_id:
                            control.log(f"nekoBT: Resolved media_id={media['id']} via TVDB {tvdb_id} for '{title}'")
                            if cache_key:
                                _MEDIA_ID_CACHE[cache_key] = (time.monotonic() + _MEDIA_ID_TTL_SECS, media['id'])
                            return media['id']
                # Fallback: only accept a candidate passing strict title similarity (>= 100)
                for media in results:
                    cand_title = str(media.get('title') or '').strip()
                    if not cand_title:
                        continue
                    score = source_utils.score_title_candidate(title, cand_title, aliases=search_titles)
                    if score >= 100 and score > best_fallback_score:
                        best_fallback_score = score
                        best_fallback_id = media.get('id')
                # Early exit on exact/high-confidence match instead of looping all remaining aliases
                if best_fallback_id and best_fallback_score >= 140:
                    break
            except Exception as e:
                control.log(f"nekoBT: Media search failed for '{title}': {e}")
        if best_fallback_id:
            control.log(f"nekoBT: Using verified title match media_id={best_fallback_id} (score={best_fallback_score})")
            if cache_key:
                _MEDIA_ID_CACHE[cache_key] = (time.monotonic() + _MEDIA_ID_TTL_SECS, best_fallback_id)
            return best_fallback_id
        return None

    def _get_episode_ids(self, media_id, season, episode, absolute_episode=None, season_episode=None):
        """Fetch episode list from /media/<media_id> and find matching nekoBT episode IDs."""
        response = client.get(f"{self._BASE_URL.rstrip('/')}/media/{media_id}", timeout=10)
        if not response or response.status_code != 200:
            return []
        try:
            data = response.json(default={})
            if data.get('error') or 'data' not in data:
                return []
            episodes = data['data'].get('episodes', [])
            season_int = int(season) if season else 1
            matched = []

            # Strategy 0: Exact season + split-cour season_episode match (e.g. Part 2 Ep 4 -> S01E17)
            if season_episode is not None and str(season_episode).isdigit():
                se_int = int(season_episode)
                matched = [str(ep['id']) for ep in episodes if ep.get('season') == season_int and ep.get('episode') == se_int]

            episode_int = int(absolute_episode) if absolute_episode is not None else int(episode)
            local_ep_int = int(episode) if episode is not None and str(episode).isdigit() else episode_int

            # Strategy 1a: Exact season + episode_int match (e.g. split-cour S01E14)
            if not matched:
                matched = [str(ep['id']) for ep in episodes if ep.get('season') == season_int and ep.get('episode') == episode_int]

            # Strategy 1b: Exact season + local episode match for multi-season shows (e.g. S03E01 when abs_ep=25)
            if not matched and season_int >= 2 and local_ep_int != episode_int:
                matched = [str(ep['id']) for ep in episodes if ep.get('season') == season_int and ep.get('episode') == local_ep_int]

            # Strategy 2: Try season 0 (absolute numbering) if no match
            if not matched:
                matched = [str(ep['id']) for ep in episodes if ep.get('season') == 0 and ep.get('episode') == episode_int]

            # Strategy 3: Match just by episode number regardless of season
            if not matched:
                matched = [str(ep['id']) for ep in episodes if ep.get('episode') == episode_int]

            control.log(f"nekoBT: Found episode_ids={matched} for S{season_int:02d}E{episode_int:02d} from {len(episodes)} total episodes")
            return matched
        except Exception as e:
            control.log(f"nekoBT: Failed to get episode IDs: {e}")
            return []

    def _search_torrents(self, params):
        """Execute a search against the nekoBT /torrents/search endpoint."""
        control.log(f"nekoBT: Searching torrents with params: {params}")
        response = client.get(f"{self._BASE_URL.rstrip('/')}/torrents/search", params=params, timeout=10)
        if response and response.status_code == 200:
            try:
                data = response.json(default={})
                if not data.get('error') and 'data' in data:
                    return data['data'].get('results', [])
            except Exception as e:
                control.log(f"nekoBT: Failed to parse torrent response: {e}")
        return []

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        query = self._clean_title(query).replace('-', ' ')
        self.media_type = media_type
        self.rescrape = rescrape
        self.filter_kwargs = source_utils.filter_kwargs(hints)
        self.absolute_episode = (hints or {}).get('absolute_episode')
        self.season_episode = (hints or {}).get('season_episode')
        self.tvdb_hint = (hints or {}).get('tvdb_id')
        titles = self._parse_titles(query)
        control.log(f"nekoBT: Parsed titles: {titles}")

        # Resolve nekoBT's internal media_id using title search + TVDB matching
        self.media_id = self._resolve_media_id(titles, mal_id)
        control.log(f"nekoBT: Resolved media_id={self.media_id} for mal_id={mal_id}")

        # Resolve episode IDs for precise API-level filtering
        self.episode_ids = []
        if self.media_id and media_type != 'movie':
            self.episode_ids = self._get_episode_ids(
                self.media_id, season, episode,
                absolute_episode=self.absolute_episode,
                season_episode=self.season_episode,
            )

        if media_type == 'movie':
            return self.get_movie_sources(titles, mal_id)

        episode_sources = self.get_episode_sources(titles, mal_id, episode, season, part, status)

        # Retry with simplified titles if colon present and no results
        if not episode_sources:
            simplified = [t.split(':')[0].strip() for t in titles if ':' in t]
            if simplified:
                control.log(f"nekoBT: Retrying with simplified titles: {simplified}")
                self.media_id = self._resolve_media_id(simplified, mal_id) or self.media_id
                if self.media_id and not self.episode_ids:
                    self.episode_ids = self._get_episode_ids(
                        self.media_id, season, episode,
                        absolute_episode=self.absolute_episode,
                        season_episode=self.season_episode,
                    )
                episode_sources = self.get_episode_sources(simplified, mal_id, episode, season, part, status)

        self.sources = episode_sources
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def get_episode_sources(self, titles, mal_id, episode, season, part, status):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'
        season_int = int(season) if season and str(season).isdigit() else 1
        if self.season_episode is not None and str(self.season_episode).isdigit():
            hint_ep_zfill = str(self.season_episode).zfill(2)
        elif season_int >= 2:
            hint_ep_zfill = episode_zfill
        else:
            hint_ep_zfill = str(self.absolute_episode).zfill(2) if self.absolute_episode else episode_zfill
        ep_hint = f'S{season_zfill}E{hint_ep_zfill}'

        # Include secondary groups, parent groups, and contributions for full coverage
        group_params = {
            'group_secondary': 'true',
            'group_parents': 'true',
            'uploader_contributions': 'true',
        }

        search_tasks = []

        if self.media_id:
            # 1. Episode-specific search using nekoBT episode IDs (most precise)
            if self.episode_ids:
                search_tasks.append({
                    'params': {
                        'media_id': self.media_id,
                        'episode_ids': ','.join(self.episode_ids),
                        'episode_match_any': 'true',
                        'sort_by': 'seeders',
                        'limit': 100,
                        **group_params
                    },
                    'name': 'episode_ids'
                })

            # 2. Media + episode hint query (API hint system filters server-side)
            search_tasks.append({
                'params': {
                    'media_id': self.media_id,
                    'query': ep_hint,
                    'sort_by': 'seeders',
                    'limit': 100,
                    **group_params
                },
                'name': 'media_id+hint'
            })

            # 3. Media + batch query (catches complete season/series packs)
            search_tasks.append({
                'params': {
                    'media_id': self.media_id,
                    'query': 'batch',
                    'sort_by': 'seeders',
                    'limit': 100,
                    **group_params
                },
                'name': 'media_id+batch'
            })

            # 4. Media + latest sort (catches newer uploads with fewer seeders)
            if self.episode_ids:
                search_tasks.append({
                    'params': {
                        'media_id': self.media_id,
                        'episode_ids': ','.join(self.episode_ids),
                        'episode_match_any': 'true',
                        'sort_by': 'latest',
                        'limit': 100,
                        **group_params
                    },
                    'name': 'episode_ids+latest'
                })

        # Title-based searches as fallback when no media_id was resolved
        if not self.media_id:
            for title in titles:
                search_tasks.append({
                    'params': {
                        'query': f'{title} {ep_hint}',
                        'sort_by': 'seeders',
                        'limit': 50,
                        **group_params
                    },
                    'name': f'title+ep:{title}'
                })
                search_tasks.append({
                    'params': {
                        'query': title,
                        'sort_by': 'seeders',
                        'limit': 50,
                        **group_params
                    },
                    'name': f'title:{title}'
                })

        control.log(f"nekoBT: Running {len(search_tasks)} searches in parallel for {ep_hint}")

        target_show = titles[0] if titles else None
        target_aliases = titles[1:] if len(titles) > 1 else None

        def run_search(task):
            try:
                raw_results = self._search_torrents(task['params'])
                list_ = self._results_to_list(raw_results)
                filtered = source_utils.filter_sources(
                    'nekobt', list_, mal_id, int(season_zfill), int(episode_zfill), part,
                    show_title=target_show, aliases=target_aliases, **self.filter_kwargs
                )
                if task.get('name') == 'media_id+batch':
                    for t in filtered:
                        t['package'] = True
                        t['is_pack'] = True
                control.log(f"nekoBT: {task['name']} returned {len(raw_results)} raw, {len(filtered)} after filter")
                return filtered
            except Exception as e:
                control.log(f"nekoBT: {task['name']} search failed: {e}")
                return []

        all_results = utils.parallel_process(search_tasks, run_search)
        combined = self._dedup_torrents_by_hash(all_results)
        nekobt_sources = self._check_debrid_cache_and_build(
            combined,
            episode_zfill,
            self.parse_nekobt_view,
            mal_id=mal_id,
            media_type='episode',
            debrid_cls=Debrid,
            cache_sort_key='downloads',
        )
        control.log(f"nekoBT: Episode search complete - returning {len(nekobt_sources)} sources")
        return nekobt_sources

    def get_movie_sources(self, titles, mal_id):
        group_params = {
            'group_secondary': 'true',
            'group_parents': 'true',
            'uploader_contributions': 'true',
        }
        search_tasks = []

        if self.media_id:
            search_tasks.append({
                'params': {'media_id': self.media_id, 'sort_by': 'seeders', 'limit': 100, **group_params},
                'name': 'media_id'
            })

        for title in titles:
            search_tasks.append({
                'params': {'query': title, 'sort_by': 'seeders', 'limit': 50, **group_params},
                'name': f'title:{title}'
            })

        def run_search(task):
            try:
                return self._search_torrents(task['params'])
            except Exception as e:
                control.log(f"nekoBT: Movie {task['name']} search failed: {e}")
                return []

        all_api_results = utils.parallel_process(search_tasks, run_search)

        combined = []
        for results in all_api_results:
            combined.extend(results)

        self.sources = self._process_movie_results(combined, mal_id)
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def _results_to_list(self, results):
        """Convert nekoBT API results to standardized torrent list format."""
        list_ = []
        for item in results:
            try:
                magnet = item.get('magnet') or item.get('private_magnet', '')
                infohash = item.get('infohash', '')
                if not magnet and not infohash:
                    continue

                hash_ = infohash.lower() if infohash else re.findall(r'btih:(.*?)(?:&|$)', magnet)[0].lower()
                filesize = int(item.get('filesize', 0))
                list_.append({
                    'name': item.get('title', ''),
                    'magnet': magnet,
                    'hash': hash_.lower(),
                    'size': self._format_size(filesize),
                    'byte_size': filesize,
                    'seeders': int(item.get('seeders', 0)),
                    'leechers': int(item.get('leechers', 0)),
                    'downloads': int(item.get('completed', 0)),
                })
            except Exception as e:
                control.log(f"nekoBT: Failed to parse result: {e}")
                continue
        return list_

    def _process_movie_results(self, results, mal_id):
        if not results:
            return []

        list_ = self._results_to_list(results)
        filtered_list = source_utils.filter_sources('nekobt', list_, mal_id)
        unique_list = self._dedup_torrents_by_hash([filtered_list])
        return self._check_debrid_cache_and_build(
            unique_list,
            '1',
            self.parse_nekobt_view,
            mal_id=mal_id,
            media_type='movie',
            debrid_cls=Debrid,
            cache_sort_key='downloads',
        )

    @staticmethod
    def parse_nekobt_view(res, episode, cached=True):
        return TorrentScraperBase.build_torrent_source(
            res,
            episode,
            'nekobt',
            cached=cached,
            parse_size_str=True,
            mark_batch_if_pack=True,
        )
