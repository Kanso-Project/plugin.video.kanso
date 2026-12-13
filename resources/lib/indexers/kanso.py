import datetime
import time
import random

from functools import partial
from resources.lib.ui import utils, database, client, control
from resources.lib import indexers


class KansoAPI:
    def __init__(self):
        self.baseUrl = control.MAL_API_BASE_URL
        # Simkl API setup
        api_info = database.get_info('Simkl')
        self.simklClientID = api_info.get('client_id', '') if api_info else ''
        self.simklBaseUrl = "https://api.simkl.com"
        self.simklImagePath = "https://wsrv.nl/?url=https://simkl.in/episodes/%s_w.webp"
        # AniDB API setup
        anidb_info = database.get_info('AniDB')
        self.anidbClientName = anidb_info.get('client_id', '') if anidb_info else ''
        self.anidbBaseUrl = 'http://api.anidb.net:9001/httpapi'
        # AniZip API setup
        self.anizipBaseUrl = "https://api.ani.zip"
        # Kitsu API setup
        self.kitsuBaseUrl = "https://kitsu.io/api/edge"

    def get_kitsu_id(self, mal_id):
        meta_ids = database.resolve_mappings_with_fallback(
            mal_id, required_keys=('kitsu_id',), require_all=False
        )
        return meta_ids.get('kitsu_id')

    def get_kitsu_episode_meta(self, mal_id):
        kitsu_id = self.get_kitsu_id(mal_id)
        if not kitsu_id:
            return []
        url = f'{self.kitsuBaseUrl}/anime/{kitsu_id}/episodes'

        # Fetch first page to determine total pages
        params = {'page[limit]': 20, 'page[offset]': 0}
        response = client.get(url, params=params)
        if not response:
            return []

        res = response.json()
        res_data = res['data']

        # If only one page, return immediately
        if 'next' not in res['links']:
            return res_data

        # Calculate total pages needed
        try:
            total_count = res.get('meta', {}).get('count', len(res_data) * 2)
            total_pages = (total_count // 20) + (1 if total_count % 20 else 0)
        except Exception:
            # Fallback: fetch until no 'next' link
            total_pages = 10  # Conservative estimate

        control.log(f"Kitsu: Fetching ~{total_pages} pages of episodes in parallel")

        def fetch_page(page_num):
            try:
                delay = (page_num % 3) * 0.7
                if delay > 0 and control.monitor.waitForAbort(delay):
                    return []
                if control.abort_requested():
                    return []
                params = {
                    'page[limit]': 20,
                    'page[offset]': page_num * 20
                }
                page_response = client.get(url, params=params)
                if page_response:
                    page_res = page_response.json()
                    return page_res['data'] if page_res.get('data') else []
                return []
            except Exception as e:
                control.log(f"Kitsu: Failed to fetch page {page_num}: {str(e)}")
                return []

        # Fetch remaining pages in parallel
        page_numbers = list(range(1, total_pages))
        all_page_results = utils.parallel_process(page_numbers, fetch_page)

        # Combine all results
        for page_data in all_page_results:
            if page_data:  # Only extend if we got data
                res_data.extend(page_data)
            else:
                break  # Stop if we hit an empty page

        control.log(f"Kitsu: Fetched {len(res_data)} episodes total")
        return res_data

    def get_anizip_episode_meta(self, mal_id):
        params = {
            'mal_id': mal_id
        }
        response = client.get(f'{self.anizipBaseUrl}/mappings', params=params)
        episodes = []
        if response:
            result = response.json()
            if 'episodes' in result:
                for res in result['episodes']:
                    if str(res).isdigit():
                        ep = result['episodes'][res]
                        episodes.append(ep)
        return episodes

    def get_anidb_id(self, mal_id):
        meta_ids = database.resolve_mappings_with_fallback(
            mal_id, required_keys=('anidb_id',), require_all=False
        )
        return meta_ids.get('anidb_id')

    def get_anidb_episode_meta(self, mal_id):
        anidb_id = self.get_anidb_id(mal_id)
        if not anidb_id:
            return []
        from resources.lib.indexers.anidb import ANIDBAPI
        response = ANIDBAPI().get_anime(anidb_id, max_wait=8)
        episodes = []
        if response:
            import xml.etree.ElementTree as ET
            try:
                root = ET.fromstring(response.text)
            except ET.ParseError:
                return []
            for ep in root.findall('.//episode'):
                epno_elem = ep.find('epno')
                epno_text = epno_elem.text if epno_elem is not None else None
                if epno_text is None:
                    continue
                try:
                    episode_num = int(epno_text)
                except ValueError:
                    continue
                title_elem = ep.find("title[@{http://www.w3.org/XML/1998/namespace}lang='en']")
                title_val = title_elem.text if title_elem is not None else f"Episode {episode_num}"
                rating_elem = ep.find('rating')
                if rating_elem is not None:
                    rating_val = rating_elem.text
                    votes_val = rating_elem.get('votes')
                else:
                    rating_val = None
                    votes_val = None
                length_elem = ep.find('length')
                episodes.append({
                    'type': 'episode',
                    'episode': episode_num,
                    'anidb_id': ep.get('id'),
                    'title': title_val,
                    'airdate': ep.find('airdate').text if ep.find('airdate') is not None else '',
                    'summary': ep.find('summary').text if ep.find('summary') is not None else '',
                    'rating': rating_val,
                    'votes': votes_val,
                    'length': length_elem.text if length_elem is not None else None,
                })
        return episodes

    def get_simkl_id(self, mal_id):
        """Resolve Simkl ID from offline mappings.db / runtime overlay before live Simkl API lookup."""
        meta_ids = database.resolve_mappings_with_fallback(
            mal_id, required_keys=('simkl_id',), require_all=False
        )
        if meta_ids and meta_ids.get('simkl_id'):
            return meta_ids['simkl_id']

        show_ids = database.get_show(mal_id)
        if isinstance(show_ids, dict) and show_ids.get('simkl_id'):
            return show_ids['simkl_id']

        params = {
            'mal': mal_id,
            'client_id': self.simklClientID
        }
        response = client.get(f'{self.simklBaseUrl}/search/id', params=params)
        r = control.safe_json(response, default=[]) if response else []
        if isinstance(r, list) and r:
            simkl_id = ((r[0] or {}).get('ids') or {}).get('simkl')
            if simkl_id and show_ids:
                database.add_mapping_id(mal_id, 'simkl_id', simkl_id)
            return simkl_id
        return None

    def get_simkl_episode_meta(self, mal_id):
        simkl_id = self.get_simkl_id(mal_id)
        if not simkl_id:
            return []
        params = {
            'extended': 'full',
            'client_id': self.simklClientID
        }
        response = client.get(f'{self.simklBaseUrl}/anime/episodes/{simkl_id}', params=params)
        if response:
            return response.json()
        return []

    def get_anime_info(self, mal_id):
        response = client.get(f'{self.baseUrl}/anime/{mal_id}')
        if response:
            return response.json()['data']

    def get_episode_meta(self, mal_id):
        url = f'{self.baseUrl}/anime/{mal_id}/episodes'
        response = client.get(url)
        if not response:
            return []

        res = response.json()
        res_data = res['data']

        # If only one page, return immediately
        if not res['pagination']['has_next_page']:
            return res_data

        # Fetch all pages in batches to respect Jikan's 3 req/sec rate limit
        last_page = res['pagination']['last_visible_page']
        control.log(f"Jikan: Fetching {last_page} pages of episodes (3 req/sec limit)")

        def fetch_page(page_num):
            try:
                params = {'page': page_num}
                page_response = client.get(url, params=params)
                if page_response:
                    return page_response.json()['data']
                return []
            except Exception as e:
                control.log(f"Jikan: Failed to fetch page {page_num}: {str(e)}")
                return []

        # Split remaining pages into batches of 3 to respect rate limit
        page_numbers = list(range(2, last_page + 1))
        batches = [page_numbers[i:i + 3] for i in range(0, len(page_numbers), 3)]

        all_page_results = []
        for i, batch in enumerate(batches):
            if control.abort_requested():
                break
            if i > 0:
                if control.monitor.waitForAbort(1.1):
                    break

            # Fetch 3 pages in parallel (respects 3 req/sec limit)
            batch_results = utils.parallel_process(batch, fetch_page)
            all_page_results.extend(batch_results)

        # Combine all results
        for page_data in all_page_results:
            res_data.extend(page_data)

        control.log(f"Jikan: Fetched {len(res_data)} episodes total")
        return res_data

    def parse_episode_view(self, res, mal_id, season, poster, fanart, clearart, clearlogo, eps_watched, update_time, tvshowtitle, dub_data, filler_data, episodes=None, meta_cache=None):
        from resources.lib.ui import discover_catalog
        raw_ep_num = res.get('episode', res.get('mal_id'))
        if raw_ep_num is None and isinstance(res.get('attributes'), dict):
            raw_ep_num = res['attributes'].get('number')
        episode_num = str(raw_ep_num)
        # Use cached meta lists
        anidb_meta_list = meta_cache.get('anidb') if meta_cache else None
        simkl_meta_list = meta_cache.get('simkl') if meta_cache else None
        jikan_meta_list = meta_cache.get('jikan') if meta_cache else None
        anizip_meta_list = meta_cache.get('anizip') if meta_cache else None
        kitsu_meta_list = meta_cache.get('kitsu') if meta_cache else None

        # Find episode meta for this episode
        anidb_meta = None
        if anidb_meta_list:
            for ep in anidb_meta_list:
                if str(ep.get('episode')) == episode_num:
                    anidb_meta = ep
                    break
        simkl_meta = None
        if simkl_meta_list:
            for ep in simkl_meta_list:
                if str(ep.get('episode')) == episode_num:
                    simkl_meta = ep
                    break
        jikan_meta = None
        if jikan_meta_list:
            for ep in jikan_meta_list:
                if str(ep.get('mal_id', ep.get('episode'))) == episode_num:
                    jikan_meta = ep
                    break
        anizip_meta = None
        if anizip_meta_list:
            for ep in anizip_meta_list:
                if str(ep.get('episode')) == episode_num:
                    anizip_meta = ep
                    break
        kitsu_meta = None
        if kitsu_meta_list:
            for ep in kitsu_meta_list:
                if str(ep.get('attributes', {}).get('number')) == episode_num:
                    kitsu_meta = ep
                    break

        kodi_meta = database.loads(database.get_show(mal_id)['kodi_meta'])
        episode = res.get('mal_id', res.get('episode'))
        if episode is None and isinstance(res.get('attributes'), dict):
            episode = res['attributes'].get('number')
        try:
            episode = int(episode)
        except (TypeError, ValueError):
            return None
        url = f"{mal_id}/{episode}"

        # Check if should hide unaired episodes - use fallback logic across sources
        aired_date = (
            (anidb_meta.get('airdate') if anidb_meta else None)
            or (simkl_meta.get('date') if simkl_meta else None)
            or (jikan_meta.get('aired') if jikan_meta else None)
            or (anizip_meta.get('airDate') if anizip_meta else None)
            or (kitsu_meta['attributes'].get('airdate') if kitsu_meta and kitsu_meta.get('attributes') else None)
            or ''
        )
        if indexers.should_hide_unaired_episode(aired_date):
            return None

        # Fallback logic for title
        title = (
            (anidb_meta.get('title') if anidb_meta else None)
            or (simkl_meta.get('title') if simkl_meta else None)
            or (jikan_meta.get('title') if jikan_meta else None)
            or (anizip_meta['title']['en'] if anizip_meta and anizip_meta.get('title') and 'en' in anizip_meta['title'] else None)
            or (kitsu_meta['attributes'].get('canonicalTitle') if kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('canonicalTitle') else None)
            or res.get('title')
            or res.get('episode')
            or f"Episode {episode}"
        )
        # Fallback logic for image (AniDB does not provide images)
        jikan_img = ((jikan_meta.get('images') or {}).get('jpg') or {}).get('image_url') if jikan_meta else None
        image = (
            (self.simklImagePath % simkl_meta['img'] if simkl_meta and simkl_meta.get('img') else None)
            or (anizip_meta['image'] if anizip_meta and anizip_meta.get('image') else None)
            or jikan_img
            or (kitsu_meta['attributes']['thumbnail']['original'] if kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('thumbnail') and kitsu_meta['attributes']['thumbnail'].get('original') else None)
            or poster
        )
        # Fallback logic for plot
        plot = (
            (anidb_meta.get('summary') if anidb_meta else None)
            or (simkl_meta.get('description') if simkl_meta else None)
            or (jikan_meta.get('synopsis') if jikan_meta else None)
            or (anizip_meta.get('overview') if anizip_meta else None)
            or (kitsu_meta['attributes'].get('synopsis') if kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('synopsis') else None)
            or 'No plot available'
        )
        info = {
            'UniqueIDs': {
                'mal_id': str(mal_id),
                **database.get_unique_ids(mal_id, 'mal_id')
            },
            'title': title,
            'season': season,
            'episode': episode,
            'plot': plot,
            'tvshowtitle': tvshowtitle,
            'mediatype': 'episode',
            'status': kodi_meta.get('status'),
            'genre': kodi_meta.get('genre'),
            'country': kodi_meta.get('country'),
            'cast': kodi_meta.get('cast'),
            'studio': kodi_meta.get('studio'),
            'mpaa': kodi_meta.get('mpaa'),
        }

        if eps_watched and int(eps_watched) >= episode:
            info['playcount'] = 1

        # Fallback logic for rating (0-10 normalized scale)
        rating = control.safe_call(float, anidb_meta.get('rating')) if anidb_meta and anidb_meta.get('rating') else None
        votes = control.safe_call(int, anidb_meta.get('votes')) if anidb_meta and anidb_meta.get('votes') else None
        if rating is None and simkl_meta and simkl_meta.get('rating'):
            rating = control.safe_call(float, simkl_meta['rating'])
        if rating is None and jikan_meta and jikan_meta.get('score'):
            rating = discover_catalog.scale_tenrai_episode_score(jikan_meta.get('score'))
            if votes is None and jikan_meta.get('votes'):
                votes = control.safe_call(int, jikan_meta.get('votes'))
        if rating is None and anizip_meta and anizip_meta.get('rating'):
            rating = control.safe_call(float, anizip_meta['rating'])
        if rating is None and kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('rating'):
            rating = control.safe_call(float, kitsu_meta['attributes']['rating'])
        if rating is not None:
            rating_dict = {'score': rating}
            if votes:
                rating_dict['votes'] = votes
            info['rating'] = rating_dict

        # Fallback logic for duration (Kodi expects seconds)
        dur_sec = None
        if jikan_meta and jikan_meta.get('duration'):
            dur_sec = control.safe_call(int, jikan_meta.get('duration'))
        if not dur_sec and anizip_meta and (anizip_meta.get('runtime') or anizip_meta.get('length')):
            rt_min = control.safe_call(int, anizip_meta.get('runtime') or anizip_meta.get('length'))
            dur_sec = (rt_min * 60) if rt_min and rt_min > 0 else None
        if not dur_sec and kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('length'):
            kl_min = control.safe_call(int, kitsu_meta['attributes'].get('length'))
            dur_sec = (kl_min * 60) if kl_min and kl_min > 0 else None
        if not dur_sec and anidb_meta and anidb_meta.get('length'):
            al_min = control.safe_call(int, anidb_meta.get('length'))
            dur_sec = (al_min * 60) if al_min and al_min > 0 else None
        if dur_sec and dur_sec > 0:
            info['duration'] = dur_sec

        # Fallback logic for aired date
        aired = control.safe_call(lambda: anidb_meta.get('airdate')[:10]) if anidb_meta and anidb_meta.get('airdate') else None
        if not aired and simkl_meta and simkl_meta.get('date'):
            aired = simkl_meta['date'][:10]
        if not aired and jikan_meta and jikan_meta.get('aired'):
            aired = jikan_meta['aired'][:10]
        if not aired and anizip_meta and (anizip_meta.get('airDate') or anizip_meta.get('airDateUtc')):
            aired = (anizip_meta.get('airDate') or anizip_meta.get('airDateUtc'))[:10]
        if not aired and kitsu_meta and kitsu_meta.get('attributes') and kitsu_meta['attributes'].get('airdate'):
            aired = kitsu_meta['attributes']['airdate']
        if aired:
            info['aired'] = aired

        filler = indexers.lookup_filler_tag(filler_data, episode)
        if not filler and jikan_meta:
            if jikan_meta.get('recap'):
                filler = 'Recap'
            elif jikan_meta.get('filler'):
                filler = 'Filler'

        parsed = indexers.update_database(mal_id, update_time, res, url, image, info, season, episode, episodes, title, fanart, poster, clearart, clearlogo, dub_data, filler)
        return parsed

    def process_episode_view(self, mal_id, poster, fanart, clearart, clearlogo, eps_watched, tvshowtitle, dub_data, filler_data):
        update_time = datetime.date.today().isoformat()
        result = self.get_anime_info(mal_id)
        if not result:
            return []

        title_list = [name['title'] for name in result['titles']]
        season = utils.get_season(title_list, mal_id)

        # Fetch all episode meta from all providers in parallel using ThreadPoolExecutor
        import concurrent.futures
        meta_cache = {}

        def fetch_anidb():
            try:
                return ('anidb', self.get_anidb_episode_meta(mal_id))
            except Exception as e:
                control.log(f"AniDB episode meta fetch failed: {str(e)}")
                return ('anidb', [])

        def fetch_simkl():
            try:
                simkl_raw = self.get_simkl_episode_meta(mal_id)
                filtered = [x for x in simkl_raw if x.get('type') == 'episode'] if isinstance(simkl_raw, list) else []
                return ('simkl', filtered)
            except Exception as e:
                control.log(f"SIMKL episode meta fetch failed: {str(e)}")
                return ('simkl', [])

        def fetch_jikan():
            try:
                return ('jikan', self.get_episode_meta(mal_id))
            except Exception as e:
                control.log(f"Jikan episode meta fetch failed: {str(e)}")
                return ('jikan', [])

        def fetch_anizip():
            try:
                return ('anizip', self.get_anizip_episode_meta(mal_id))
            except Exception as e:
                control.log(f"AniZip episode meta fetch failed: {str(e)}")
                return ('anizip', [])

        def fetch_kitsu():
            try:
                return ('kitsu', self.get_kitsu_episode_meta(mal_id))
            except Exception as e:
                control.log(f"Kitsu episode meta fetch failed: {str(e)}")
                return ('kitsu', [])

        # Fetch from all providers concurrently
        control.log(f"Fetching episode metadata from 5 providers in parallel for MAL ID: {mal_id}")
        with concurrent.futures.ThreadPoolExecutor(max_workers=control.max_threads) as executor:
            futures = [
                executor.submit(fetch_anidb),
                executor.submit(fetch_simkl),
                executor.submit(fetch_jikan),
                executor.submit(fetch_anizip),
                executor.submit(fetch_kitsu)
            ]

            # Wait for all to complete and populate meta_cache
            for future in concurrent.futures.as_completed(futures):
                provider, data = future.result()
                meta_cache[provider] = data

        control.log(f"Episode metadata fetched - AniDB: {len(meta_cache.get('anidb', []))}, SIMKL: {len(meta_cache.get('simkl', []))}, Jikan: {len(meta_cache.get('jikan', []))}, AniZip: {len(meta_cache.get('anizip', []))}, Kitsu: {len(meta_cache.get('kitsu', []))}")

        # Use AniDB as base, fallback to Simkl, Jikan, AniZip, then Kitsu
        base_ep_list = (
            meta_cache.get('anidb')
            or meta_cache.get('simkl')
            or meta_cache.get('jikan')
            or meta_cache.get('anizip')
            or meta_cache.get('kitsu')
            or []
        )

        if not base_ep_list:
            control.log(f"No episode metadata found for MAL ID: {mal_id}")
            return []

        # Parse episodes in parallel for faster processing
        mapfunc = partial(self.parse_episode_view, mal_id=mal_id, season=season, poster=poster, fanart=fanart, clearart=clearart, clearlogo=clearlogo, eps_watched=eps_watched, update_time=update_time, tvshowtitle=tvshowtitle, dub_data=dub_data, filler_data=filler_data, meta_cache=meta_cache)
        all_results = utils.parallel_process(base_ep_list, mapfunc)
        all_results = [r for r in all_results if r is not None]
        all_results = sorted(all_results, key=lambda x: x['info']['episode'])

        if control.getBool('override.meta.api') and control.getBool('override.meta.notify'):
            control.notify("Kanso", f'{tvshowtitle} Added to Database', icon=poster)
        return all_results

    def append_episodes(self, mal_id, episodes, eps_watched, poster, fanart, clearart, clearlogo, tvshowtitle, filler_data=None, dub_data=None):
        _, diff = indexers.get_diff(episodes[-1])
        if diff > control.getInt('interface.check.updates'):
            all_results = self.process_episode_view(mal_id, poster, fanart, clearart, clearlogo, eps_watched, tvshowtitle, dub_data, filler_data)
            if all_results:
                return all_results
        all_results = indexers.process_episodes(episodes, eps_watched, dub_data, mal_id=mal_id)
        return all_results

    def get_episodes(self, mal_id, show_meta):
        kodi_meta = database.loads(database.get_show(mal_id)['kodi_meta'])
        kodi_meta.update(database.loads(show_meta['art']))
        fanart = kodi_meta.get('fanart')
        poster = kodi_meta.get('poster')
        # Handle clearart - support both string (new) and list (legacy) formats
        clearart = kodi_meta.get('clearart', '')
        if isinstance(clearart, list):
            clearart = random.choice(clearart) if clearart else ''
        # Handle clearlogo - support both string (new) and list (legacy) formats
        clearlogo = kodi_meta.get('clearlogo', '')
        if isinstance(clearlogo, list):
            clearlogo = random.choice(clearlogo) if clearlogo else ''
        tvshowtitle = kodi_meta['title_userPreferred']
        if not (eps_watched := kodi_meta.get('eps_watched')) and control.getBool('interface.watchlist.data'):
            from resources.lib.WatchlistFlavor import WatchlistFlavor
            merged = WatchlistFlavor.get_merged_watchlist_eps_watched(mal_id)
            if merged is not None:
                eps_watched = kodi_meta['eps_watched'] = merged
                database.update_kodi_meta(mal_id, kodi_meta)
        episodes = database.get_episode_list(mal_id)
        dub_data = indexers.process_dub(mal_id, kodi_meta['ename']) if control.getBool('jz.dub') else None
        filler_data = indexers.get_show_filler_data(mal_id, kodi_meta)
        if episodes:
            if kodi_meta['status'] not in ["FINISHED", "Finished Airing"]:
                return self.append_episodes(mal_id, episodes, eps_watched, poster, fanart, clearart, clearlogo, tvshowtitle, filler_data, dub_data)
            return indexers.process_episodes(episodes, eps_watched, dub_data, mal_id=mal_id)

        return self.process_episode_view(mal_id, poster, fanart, clearart, clearlogo, eps_watched, tvshowtitle, dub_data, filler_data)

    def get_anime(self, filter_type, page):
        perpage = 25
        params = {
            "limit": perpage,
            "page": page,
            "filter": filter_type
        }
        response = client.get(f'{self.baseUrl}/top/anime', params=params)
        if response:
            return response.json()
