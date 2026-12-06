import html
import re
import threading
import urllib.parse
from bs4 import BeautifulSoup

from resources.lib.debrid import Debrid
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import database, source_utils, control, client, utils, domains


class Sources(TorrentScraperBase):
    _BASE_URL = domains.get_domain('bitsearch', 'https://bitsearch.to')
    _MAX_EPISODE_QUERIES = 4
    _FAIL_FAST_THRESHOLD = 2

    def __init__(self):
        self.media_type = None
        self.cached = []
        self.uncached = []
        self.sources = []
        self.rescrape = False
        self.filter_kwargs = {}
        self.absolute_episode = None
        self._fail_lock = threading.Lock()
        self._consecutive_failures = 0
        self._aborted_scrape = False

    def _reset_scrape_circuit(self):
        with self._fail_lock:
            self._consecutive_failures = 0
            self._aborted_scrape = False

    def _is_scrape_aborted(self):
        with self._fail_lock:
            return self._aborted_scrape

    def _record_host_result(self, ok):
        with self._fail_lock:
            if ok:
                self._consecutive_failures = 0
            else:
                self._consecutive_failures += 1
                if self._consecutive_failures >= self._FAIL_FAST_THRESHOLD:
                    self._aborted_scrape = True

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        self._BASE_URL = domains.get_domain('bitsearch', 'https://bitsearch.to')
        self._reset_scrape_circuit()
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
        self._reset_scrape_circuit()

        # Prioritize top 4 deduplicated queries (sort=size on `show` already covers batches/complete packs)
        search_tasks = []
        seen_q = set()

        def _add_task(q, name):
            q_norm = q.strip().lower()
            if q_norm and q_norm not in seen_q and len(search_tasks) < self._MAX_EPISODE_QUERIES:
                seen_q.add(q_norm)
                search_tasks.append({'query': q, 'name': name})

        primary_title = titles[0] if titles else ''
        if self.absolute_episode:
            abs_zfill = str(self.absolute_episode).zfill(2)
            base_titles = self._strip_part_titles(titles)
            base_primary = base_titles[0] if base_titles else primary_title
            if base_primary:
                _add_task(f'{base_primary} S{season_zfill}E{abs_zfill}', f'split_cour_se:{base_primary}')
                _add_task(f'{base_primary} {abs_zfill}', f'split_cour_ep:{base_primary}')
        if primary_title:
            _add_task(f'{primary_title} {episode_zfill}', f'primary_ep:{primary_title}')
            _add_task(f'{primary_title} S{season_zfill}E{episode_zfill}', f'primary_season_ep:{primary_title}')
            if include_show or status in ["FINISHED", "Finished Airing"]:
                _add_task(primary_title, f'show:{primary_title}')
        for alt_title in titles[1:]:
            if include_show or status in ["FINISHED", "Finished Airing"]:
                _add_task(alt_title, f'show:{alt_title}')
            else:
                _add_task(f'{alt_title} {episode_zfill}', f'primary_ep:{alt_title}')

        control.log(f"Bitsearch: Running {len(search_tasks)} searches for episode {episode_zfill}")

        target_aliases = titles[1:] if len(titles) > 1 else None

        def run_search(task):
            if self._is_scrape_aborted() or control.abort_requested():
                return []
            try:
                raw_results = self._fetch_search_results(task['query'])
                if not raw_results:
                    return []
                filtered = source_utils.filter_sources(
                    'bitsearch', raw_results, mal_id, int(season_zfill), int(episode_zfill), part,
                    show_title=primary_title or None, aliases=target_aliases, **self.filter_kwargs
                )
                control.log(f"Bitsearch: {task['name']} search returned {len(filtered)} sources")
                return filtered
            except Exception as e:
                control.log(f"Bitsearch: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        bitsearch_sources = self._check_debrid_cache_and_build(
            combined,
            episode_zfill,
            self.parse_bitsearch_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
            is_show_pack=True,
            pass_show_pack=True,
        )
        control.log(f"Bitsearch: Episode search complete - returning {len(bitsearch_sources)} total sources")
        return bitsearch_sources

    def get_show_sources(self, show, mal_id, episode, season, part):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'
        titles = self._parse_titles(show)[:2]
        search_tasks = [{'query': title, 'name': f'show:{title}'} for title in titles]

        def run_search(task):
            if self._is_scrape_aborted() or control.abort_requested():
                return []
            try:
                raw_results = self._fetch_search_results(task['query'])
                if not raw_results:
                    return []
                return source_utils.filter_sources('bitsearch', raw_results, mal_id, int(season_zfill), int(episode_zfill), part)
            except Exception as e:
                control.log(f"Bitsearch: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        return self._check_debrid_cache_and_build(
            combined,
            episode_zfill,
            self.parse_bitsearch_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
            is_show_pack=True,
            pass_show_pack=True,
        )

    def get_movie_sources(self, query, mal_id):
        control.log(f"Bitsearch: Searching movie sources for '{query}'")
        titles = self._parse_titles(query)[:2]
        search_tasks = [{'query': title, 'name': f'movie:{title}'} for title in titles]

        def run_search(task):
            if self._is_scrape_aborted() or control.abort_requested():
                return []
            try:
                raw_results = self._fetch_search_results(task['query'])
                if not raw_results:
                    return []
                return source_utils.filter_sources('bitsearch', raw_results, mal_id)
            except Exception as e:
                control.log(f"Bitsearch: {task['name']} search failed: {e}", 'error')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search) if search_tasks else []
        combined = self._dedup_torrents_by_hash(all_search_results)
        self.sources = self._check_debrid_cache_and_build(
            combined,
            '1',
            self.parse_bitsearch_view,
            mal_id=mal_id,
            media_type='movie',
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def process_bitsearch_episodes(self, query, mal_id, episode, season, part):
        raw_results = self._fetch_search_results(query)
        if not raw_results:
            return []
        filtered_list = source_utils.filter_sources('bitsearch', raw_results, mal_id, int(season), int(episode), part)
        return self._check_debrid_cache_and_build(
            filtered_list,
            episode,
            self.parse_bitsearch_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    def process_bitsearch_movie(self, query, mal_id):
        raw_results = self._fetch_search_results(query)
        if not raw_results:
            return []
        filtered_list = source_utils.filter_sources('bitsearch', raw_results, mal_id)
        return self._check_debrid_cache_and_build(
            filtered_list,
            '1',
            self.parse_bitsearch_view,
            mal_id=mal_id,
            media_type='movie',
            debrid_cls=Debrid,
            cache_sort_key='seeders',
        )

    def _fetch_search_results(self, query):
        if self._is_scrape_aborted():
            return []
        clean_q = re.sub(r'[^A-Za-z0-9\s\.-]+', ' ', query).strip()
        url = f"{self._BASE_URL.rstrip('/')}/search?q={urllib.parse.quote_plus(clean_q)}&sort=size"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }

        response = client.get(url, headers=headers, timeout=4)
        if not response or getattr(response, 'status_code', None) != 200:
            self._record_host_result(False)
            return []
        self._record_host_result(True)

        html_text = response.text if hasattr(response, 'text') else str(response)
        return self._parse_html_results(html_text)

    def _parse_html_results(self, html_text):
        if not html_text or 'magnet:?' not in html_text:
            return []

        soup = BeautifulSoup(html_text, 'html.parser')
        cards = soup.find_all('div', class_='torrent-result-card')
        results = []
        seen_hashes = set()

        # Fallback if cards not found by class: search all magnet link elements
        if not cards:
            mag_tags = soup.find_all('a', href=lambda h: h and 'magnet:?' in h)
            for mag_tag in mag_tags:
                card = mag_tag.find_parent('div')
                if card and card not in cards:
                    cards.append(card)

        for card in cards:
            try:
                mag_tag = card.find('a', href=lambda h: h and 'magnet:?' in h)
                if not mag_tag:
                    continue

                full_mag = html.unescape(mag_tag['href'])
                hash_match = re.search(r'btih:([a-fA-F0-9]{40})', full_mag, re.I)
                if not hash_match:
                    continue

                info_hash = hash_match.group(1).lower()
                if info_hash in seen_hashes:
                    continue
                seen_hashes.add(info_hash)

                # Title resolution
                title_tag = card.find('h3') or card.find('h2') or card.find('h4') or card.find('h5')
                if title_tag:
                    name = title_tag.get_text(strip=True)
                else:
                    dn_match = re.search(r'dn=([^&]+)', full_mag)
                    if dn_match:
                        name = urllib.parse.unquote(dn_match.group(1))
                    else:
                        name = 'Unknown'
                name = re.sub(r'^\[Bitsearch\.to\]\s*', '', name, flags=re.I).strip()

                card_text = card.get_text(' ', strip=True)

                # Size resolution
                size_match = re.search(r'([\d.]+\s*(?:GB|MB|KB|B))', card_text)
                size_str = size_match.group(1) if size_match else '0 B'

                # Byte size conversion
                byte_size = 0
                sz_parts = re.match(r'([\d.]+)\s*(\w+)', size_str)
                if sz_parts:
                    try:
                        byte_size = source_utils.convert_to_bytes(float(sz_parts.group(1)), sz_parts.group(2))
                    except (ValueError, KeyError):
                        byte_size = 0

                # Swarm metrics
                seed_match = re.search(r'(\d+)\s*seeders', card_text, re.I)
                seeders = int(seed_match.group(1)) if seed_match else 0

                leech_match = re.search(r'(\d+)\s*leechers', card_text, re.I)
                leechers = int(leech_match.group(1)) if leech_match else 0

                dl_match = re.search(r'(\d+)\s*downloads', card_text, re.I)
                downloads = int(dl_match.group(1)) if dl_match else 0

                results.append({
                    'name': name,
                    'hash': info_hash,
                    'magnet': full_mag,
                    'size': size_str,
                    'byte_size': byte_size,
                    'seeders': seeders,
                    'leechers': leechers,
                    'downloads': downloads,
                })
            except Exception as e:
                control.log(f"Bitsearch: error parsing card: {e}", 'warning')
                continue

        return results

    @staticmethod
    def parse_bitsearch_view(res, episode, cached=True, is_show_pack=False):
        return TorrentScraperBase.build_torrent_source(
            res,
            episode,
            'bitsearch',
            cached=cached,
            is_show_pack=is_show_pack,
        )
