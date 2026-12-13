import re
import threading

from functools import partial
from urllib.parse import urljoin
from bs4 import BeautifulSoup, SoupStrainer
from resources.lib.debrid import Debrid
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import database, source_utils, control, client, utils, domains


class Sources(TorrentScraperBase):
    _DIRECT_URL = 'https://nyaa.si/'
    _ALT_URL = 'https://nyaa-si.translate.goog/?_x_tr_sl=es&_x_tr_tl=en&_x_tr_hl=en'
    _BASE_URL = domains.get_domain('nyaa', _DIRECT_URL)

    def __init__(self):
        self._init_sticky_hosts('nyaa', self._DIRECT_URL, self._ALT_URL)
        self.media_type = None
        self.cached = []
        self.uncached = []
        self.sources = []
        self.rescrape = False
        self.filter_kwargs = {}
        self.absolute_episode = None

    def _fetch_html(self, params, url_override=None):
        """Fetch Nyaa search HTML with automatic direct <-> alt proxy fallback and diagnostics."""
        def _try_host(base_url):
            resp = client.get(base_url, params=params)
            if not resp:
                return None, 'no_response'
            status = getattr(resp, 'status_code', 200)
            html = getattr(resp, 'text', '') or ''
            if isinstance(status, int) and status >= 400:
                return None, f'http_{status}'
            if 'table-responsive' not in html and 'No results found' not in html and 'nyaa' not in html.lower():
                return None, f'unexpected_html(len={len(html)})'
            return html, 'ok'

        return self._fetch_with_sticky_fallback('Nyaa', _try_host, url_override=url_override)

    def get_sources(self, query, mal_id, episode, status, media_type, season=None, part=None, rescrape=False, hints=None):
        query = self._clean_title(query).replace('-', ' ')
        self.show = query
        self.media_type = media_type
        self.rescrape = rescrape
        self.filter_kwargs = source_utils.filter_kwargs(hints)
        self.absolute_episode = (hints or {}).get('absolute_episode')
        if media_type == 'movie':
            return self.get_movie_sources(query, mal_id)

        self.sources = self.get_episode_sources(query, mal_id, episode, season, part, status, include_show_pack=True)

        if not self.sources and ':' in query:
            simplified = []
            for t in source_utils.parse_query_titles(query):
                base = t.split(':')[0].strip()
                if base and base not in simplified:
                    simplified.append(base)
            if simplified:
                query2 = '|'.join(f'({b})' for b in simplified)
                self.sources = self.get_episode_sources(query2, mal_id, episode, season, part, status, include_show_pack=True)

        # remove any duplicate sources
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def get_episode_sources(self, show, mal_id, episode, season, part, status, include_show_pack=False):
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'

        # Build all search queries
        search_tasks = []

        # Primary episode search
        query1 = f'{show} "- {episode_zfill}"|"S{season_zfill}E{episode_zfill}"'
        if self.absolute_episode:
            abs_zfill = str(self.absolute_episode).zfill(2)
            query1 += f'|"- {abs_zfill}"|"S{season_zfill}E{abs_zfill}"'
        search_tasks.append({
            'query': query1,
            'params': {'f': '0', 'c': '1_0', 'q': query1.replace(' ', '+'), 's': 'downloads', 'o': 'desc'},
            'name': 'primary'
        })

        # Batch/Complete series search (only for finished shows)
        if status in ["FINISHED", "Finished Airing"]:
            query2 = '%s "Batch"|"Complete Series"' % show
            show_data = database.get_show(mal_id)
            episodes = 0
            if show_data and show_data.get('kodi_meta'):
                try:
                    episodes = database.loads(show_data['kodi_meta']).get('episodes', 0)
                except Exception:
                    episodes = 0
            if episodes:
                episodes_zfill = str(episodes).zfill(2)
                query2 += f'|"01-{episodes_zfill}"|"01~{episodes_zfill}"|"01 - {episodes_zfill}"|"01 ~ {episodes_zfill}"|"E{episodes_zfill}"|"Episode {episodes_zfill}"'
            if season_zfill:
                query2 += f'|"S{season_zfill}"|"Season {season_zfill}"'
            if episode_zfill and season_zfill:
                query2 += f'|"{season_zfill}-{episode_zfill}"|"{season_zfill}~{episode_zfill}"|"{season_zfill} - {episode_zfill}"|"{season_zfill} ~ {episode_zfill}"'
                query2 += f'|"S{season_zfill}E{episode_zfill}"'
            query2 += f'|"- {episode_zfill}"'

            search_tasks.append({
                'query': query2,
                'params': {'f': '0', 'c': '1_0', 'q': query2.replace(' ', '+'), 's': 'seeders', 'o': 'desc'},
                'name': 'batch'
            })

        # Season search
        query4 = show
        if 'season' in show.lower():
            matches = [re.match(r'\(?.+?(?=season)', title.strip(), re.IGNORECASE) for title in show.split('|')]
            cleaned = []
            for m in matches:
                if m:
                    part_str = m.group(0).strip()
                    if part_str.startswith('(') and not part_str.endswith(')'):
                        part_str += ')'
                    if part_str and part_str != '()':
                        cleaned.append(part_str)
            if cleaned:
                query4 = '|'.join(cleaned)

        search_tasks.append({
            'query': query4,
            'params': {'f': '0', 'c': '1_0', 'q': query4.replace(' ', '+')},
            'name': 'additional'
        })

        # C-23: For arc-subtitled sequels (season >= 2 with ':' or ' - '), also search
        # franchise base + SxxExx / Sxx / Season N in parallel so English Dub/Dual-Audio
        # releases omitting the MAL arc subtitle are found on the first pass.
        try:
            season_int = int(season) if season is not None and str(season).isdigit() else 1
        except (ValueError, TypeError):
            season_int = 1
        if season_int >= 2 and (':' in show or ' - ' in show):
            base_titles = []
            for raw_part in show.split('|'):
                cleaned_p = raw_part.strip('() ')
                base = None
                if ':' in cleaned_p:
                    base = cleaned_p.split(':', 1)[0].strip()
                elif ' - ' in cleaned_p:
                    base = cleaned_p.split(' - ', 1)[0].strip()
                if base and len(base) >= 3 and base not in base_titles:
                    base_titles.append(base)
            if base_titles:
                base_expr = '|'.join(f'({b})' for b in base_titles)
                query5 = f'{base_expr} "S{season_zfill}E{episode_zfill}"|"S{season_zfill}"|"Season {season_int}"|"Season {season_zfill}"'
                search_tasks.append({
                    'query': query5,
                    'params': {'f': '0', 'c': '1_0', 'q': query5.replace(' ', '+'), 's': 'downloads', 'o': 'desc'},
                    'name': 'sequel_season_base'
                })

        # Split-cour base-title search (e.g. "Dead Mount Death Play Part 2" -> "(Dead Mount Death Play) - 14|S01E14")
        try:
            part_int = int(part) if part is not None and str(part).isdigit() else 0
        except (ValueError, TypeError):
            part_int = 0
        if self.absolute_episode or part_int >= 2:
            stripped_bases = self._strip_part_titles(self._parse_titles(show))
            if stripped_bases:
                base_expr = '|'.join(f'({b})' for b in stripped_bases)
                abs_zfill = str(self.absolute_episode).zfill(2) if self.absolute_episode else episode_zfill
                query_cour = f'{base_expr} "- {abs_zfill}"|"S{season_zfill}E{abs_zfill}"'
                search_tasks.append({
                    'query': query_cour,
                    'params': {'f': '0', 'c': '1_0', 'q': query_cour.replace(' ', '+'), 's': 'downloads', 'o': 'desc'},
                    'name': 'split_cour_abs'
                })
                if status in ["FINISHED", "Finished Airing"]:
                    query_cour_batch = f'{base_expr} "Batch"|"Complete"|"S{season_zfill}"|"Dual Audio"|"English Dub"'
                    search_tasks.append({
                        'query': query_cour_batch,
                        'params': {'f': '0', 'c': '1_0', 'q': query_cour_batch.replace(' ', '+'), 's': 'seeders', 'o': 'desc'},
                        'name': 'split_cour_batch',
                        'is_show_pack': True,
                    })

        if include_show_pack:
            search_tasks.append({
                'query': show,
                'params': {'f': '0', 'c': '1_0', 'q': show.replace(' ', '+'), 's': 'downloads', 'o': 'desc'},
                'name': 'show_pack',
                'is_show_pack': True,
            })

        # Execute all searches in parallel
        control.log(f"Nyaa: Running {len(search_tasks)} searches in parallel for episode {episode_zfill}")

        def run_search(task):
            try:
                filtered = self._fetch_and_filter_episodes(None, task['params'], mal_id, episode_zfill, season_zfill, part, show_title=show)
                is_pack = bool(task.get('is_show_pack'))
                for item in filtered:
                    item['_is_show_pack'] = is_pack
                control.log(f"Nyaa: {task['name']} search returned {len(filtered)} filtered torrents")
                return filtered
            except Exception as e:
                control.log(f"Nyaa: {task['name']} search failed: {str(e)}", 'warning')
                return []

        all_search_results = utils.parallel_process(search_tasks, run_search)

        # Deduplicate candidate torrents across parallel tasks before calling Debrid().torrentCacheCheck once
        seen_hashes = {}
        combined = []
        for torrents in all_search_results:
            for t in torrents:
                h = t.get('hash', '').lower()
                if not h:
                    continue
                if h not in seen_hashes:
                    t['hash'] = h
                    seen_hashes[h] = t
                    combined.append(t)
                elif not t.get('_is_show_pack') and seen_hashes[h].get('_is_show_pack'):
                    seen_hashes[h]['_is_show_pack'] = False

        if not combined:
            return []

        cache_list, uncashed_list_ = Debrid().torrentCacheCheck(combined, mal_id=mal_id, episode=episode_zfill, media_type=self.media_type, rescrape=self.rescrape)
        cache_list = sorted(cache_list, key=lambda k: k['downloads'], reverse=True)

        uncashed_list = [i for i in uncashed_list_ if i['seeders'] > 0]
        uncashed_list = sorted(uncashed_list, key=lambda k: k['seeders'], reverse=True)

        def _parse_entry(item, cached=True):
            return self.parse_nyaa_view(item, episode=episode_zfill, cached=cached, is_show_pack=bool(item.get('_is_show_pack')))

        nyaa_sources = utils.parallel_process(cache_list, partial(_parse_entry, cached=True)) if cache_list else []
        if control.getBool('show.uncached') and uncashed_list:
            nyaa_sources += utils.parallel_process(uncashed_list, partial(_parse_entry, cached=False))

        if self.absolute_episode is not None and str(self.absolute_episode).isdigit() and str(self.absolute_episode).lstrip('0') != episode_zfill.lstrip('0'):
            abs_zfill = str(self.absolute_episode).zfill(2)
            for src in nyaa_sources:
                if isinstance(src, dict):
                    src['absolute_episode'] = abs_zfill

        control.log(f"Nyaa: Episode search complete - returning {len(nyaa_sources)} total sources")
        return nyaa_sources

    def get_show_sources(self, show, mal_id, episode, season, part):
        control.log(f"Nyaa: Searching show/batch sources for '{show}'")
        season_zfill = str(season).zfill(2) if season else '01'
        episode_zfill = str(episode).zfill(2) if episode is not None else '01'
        query = show

        params = {
            'f': '0',
            'c': '1_0',
            'q': query.replace(' ', '+'),
            's': 'downloads',
            'o': 'desc'
        }

        nyaa_sources = self.process_nyaa_episodes(self._BASE_URL, params, mal_id, episode_zfill, season_zfill, part, show_title=show, is_show_pack=True)
        control.log(f"Nyaa: Show search complete - found {len(nyaa_sources)} sources")
        return nyaa_sources

    def get_movie_sources(self, query, mal_id):
        control.log(f"Nyaa: Searching movie sources for '{query}'")
        params = {
            'f': '0',
            'c': '1_2',
            'q': query.replace(' ', '+'),
            's': 'downloads',
            'o': 'desc'
        }

        self.sources = self.process_nyaa_movie(self._BASE_URL, params, mal_id)

        # make sure no duplicate sources
        self.append_cache_uncached_noduplicates()
        return {'cached': self.cached, 'uncached': self.uncached}

    def _fetch_and_filter_episodes(self, url, params, mal_id, episode_zfill, season_zfill, part, show_title=None):
        html = self._fetch_html(params, url_override=url)
        if html:
            mlink = SoupStrainer('div', {'class': 'table-responsive'})
            soup = BeautifulSoup(html, "html.parser", parse_only=mlink)
            rex = r'(magnet:)+[^"]*'
            list_ = []
            for i in soup.find_all('tr', class_=['danger', 'default', 'success']):
                magnet_tag = i.find('a', {'href': re.compile(rex)})
                if not magnet_tag:
                    continue
                title_links = i.find_all('a', {'class': None})
                if len(title_links) < 2:
                    continue
                tds = i.find_all('td', {'class': 'text-center'})
                if len(tds) < 3:
                    continue
                magnet_href = magnet_tag.get('href', '')
                hashes = re.findall(r'btih:(.*?)(?:&|$)', magnet_href)
                if not hashes:
                    continue
                name = title_links[1].get('title') or title_links[1].text.strip()
                if not name:
                    continue
                dl_tag = i.find('a', {'href': re.compile(r'/download/\d+\.torrent')})
                torrent_url = ''
                if dl_tag and dl_tag.get('href'):
                    dl_base = self._DIRECT_URL if 'translate.goog' in str(url or '') else (url or self._DIRECT_URL)
                    torrent_url = urljoin(dl_base, dl_tag.get('href'))
                entry = {
                    'magnet': magnet_href,
                    'name': name,
                    'size': tds[1].text.replace('i', ''),
                    'downloads': int(tds[-1].text),
                    'seeders': int(tds[-3].text),
                    'hash': hashes[0].lower()
                }
                if torrent_url:
                    entry['torrent_url'] = torrent_url
                list_.append(entry)

            target_show = show_title or getattr(self, 'show', None)
            aliases = None
            if target_show and '|' in target_show:
                parts = [p.strip('() ') for p in target_show.split('|') if p.strip('() ')]
                if parts:
                    target_show = parts[0]
                    if len(parts) > 1:
                        aliases = parts[1:]

            if target_show:
                return source_utils.filter_sources(
                    'nyaa', list_, mal_id, int(season_zfill), int(episode_zfill), part,
                    show_title=target_show, aliases=aliases, **self.filter_kwargs
                )
            return source_utils.filter_sources(
                'nyaa', list_, mal_id, int(season_zfill), int(episode_zfill), part,
                **self.filter_kwargs
            )
        return []

    def process_nyaa_episodes(self, url, params, mal_id, episode_zfill, season_zfill, part, show_title=None, is_show_pack=False):
        filtered_list = self._fetch_and_filter_episodes(url, params, mal_id, episode_zfill, season_zfill, part, show_title=show_title)
        return self._check_debrid_cache_and_build(
            filtered_list,
            episode_zfill,
            self.parse_nyaa_view,
            mal_id=mal_id,
            media_type=self.media_type,
            debrid_cls=Debrid,
            cache_sort_key='downloads',
            is_show_pack=is_show_pack,
            pass_show_pack=True,
        )

    def process_nyaa_movie(self, url, params, mal_id):
        res = self._fetch_html(params, url_override=None if url == self._BASE_URL else url)
        if res:
            results = BeautifulSoup(res, 'html.parser')
            rex = r'(magnet:)+[^"]*'
            search_results = [
                (i.find_all('a', {'href': re.compile(rex)})[0].get('href'),
                 i.find_all('a', {'class': None})[1].get('title'),
                 i.find_all('td', {'class': 'text-center'})[1].text,
                 i.find_all('td', {'class': 'text-center'})[-1].text,
                 i.find_all('td', {'class': 'text-center'})[-3].text
                 ) for i in results.find_all('tr', class_=['danger', 'default', 'success'])
                if i.find_all('a', {'href': re.compile(rex)})
            ]

            list_ = [
                {
                    'magnet': magnet,
                    'name': name,
                    'size': size.replace('i', ''),
                    'downloads': int(downloads),
                    'seeders': int(seeders)
                } for magnet, name, size, downloads, seeders in search_results
            ]

            for idx, torrent in enumerate(list_):
                torrent['hash'] = re.findall(r'btih:(.*?)(?:&|$)', torrent['magnet'])[0].lower()

            filtered_list = source_utils.filter_sources('nyaa', list_, mal_id)
            return self._check_debrid_cache_and_build(
                filtered_list,
                1,
                self.parse_nyaa_view,
                mal_id=mal_id,
                media_type='movie',
                debrid_cls=Debrid,
                cache_sort_key='downloads',
            )
        return []

    @staticmethod
    def parse_nyaa_view(res, episode, cached=True, is_show_pack=False):
        return TorrentScraperBase.build_torrent_source(
            res,
            episode,
            'nyaa',
            cached=cached,
            is_show_pack=is_show_pack,
            use_release_info=True,
            parse_size_str=True,
        )
