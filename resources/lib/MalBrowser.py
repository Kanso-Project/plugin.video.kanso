import ast
import datetime
import json
import os
import random
import re

from bs4 import BeautifulSoup
from functools import partial

from resources.lib.ui import database, control, client, utils, get_meta
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui.divide_flavors import div_flavor

_MAL_GENRE_PRESETS = (
    ('action', '1'),
    ('adventure', '2'),
    ('comedy', '4'),
    ('drama', '8'),
    ('ecchi', '9'),
    ('fantasy', '10'),
    ('hentai', '12'),
    ('horror', '14'),
    ('shoujo', '25'),
    ('mecha', '18'),
    ('music', '19'),
    ('mystery', '7'),
    ('psychological', '40'),
    ('romance', '22'),
    ('sci_fi', '24'),
    ('slice_of_life', '36'),
    ('sports', '30'),
    ('supernatural', '37'),
    ('thriller', '41'),
)


class MalBrowser(BrowserBase):
    _BASE_URL = control.MAL_API_BASE_URL

    _IX_YEAR_START = 2
    _IX_YEAR_END = 3
    _IX_SEASON_START = 4
    _IX_SEASON_END = 5
    _IX_LAST_SEASON_START = 6
    _IX_LAST_SEASON_END = 7
    _IX_LAST_YEAR_START = 8
    _IX_LAST_YEAR_END = 9

    def __init__(self):
        self.title_lang = ['title', 'title_english'][control.getInt("titlelanguage")]
        self.perpage = control.getInt('interface.perpage.general.mal')
        self.year_type = control.getInt('contentyear.menu') if control.getBool('contentyear.bool') else 0
        self.season_type = control.getInt('contentseason.menu') if control.getBool('contentseason.bool') else -1
        self.format_in_type = ['tv', 'movie', 'tv_special', 'special', 'ova', 'ona', 'music'][control.getInt('contentformat.menu')] if control.getBool('contentformat.bool') else ''
        self.status = ['airing', 'complete', 'upcoming'][control.getInt('contentstatus.menu.mal')] if control.getBool('contentstatus.bool') else ''
        self.rating = ['g', 'pg', 'pg13', 'r17', 'r', 'rx'][control.getInt('contentrating.menu.mal')] if control.getBool('contentrating.bool') else ''
        # Tenrai's sfw=true hides all R+ shows (not just hentai); exclude Rx rating and Hentai/Erotica genres instead.
        self.content_filter = {} if control.getBool('search.adult') else {'rating_exclude': 'rx', 'genres_exclude': '12,49'}
        self.genre = self.load_genres_from_json() if control.getBool('contentgenre.bool') else ''

    def load_genres_from_json(self):
        if os.path.exists(control.genre_json):
            with open(control.genre_json, 'r') as f:
                settings = json.load(f)
                genres = settings.get('selected_genres_mal', [])
                return ', '.join(genres)
        return ''

    def process_mal_view(self, res, base_plugin_url, page, peek_fn=None, filter_text=None):
        res = res or {}
        if not isinstance(res, dict) or 'data' not in res:
            control.log(f'MalBrowser: missing data payload for {base_plugin_url}', 'warning')
            return []
        data = res.get('data') or []
        get_meta.collect_meta(data)
        mapfunc = partial(self.base_mal_view, completed=self.open_completed())
        all_results = list(map(mapfunc, data))
        has_next = (res.get('pagination') or {}).get('has_next_page', False)
        return self.process_multipage_view(
            all_results,
            has_next,
            base_plugin_url,
            page,
            peek_fn=peek_fn,
            filter_text=filter_text
        )

    def process_res(self, res):
        if not res:
            return None
        self.database_update_show(res)
        get_meta.collect_meta([res])
        return database.get_show(res.get('mal_id'))

    def get_season_year(self, period='current'):
        date = datetime.datetime.today()
        year = date.year
        month = date.month
        seasons = ['winter', 'spring', 'summer', 'fall']

        if self.year_type and 1916 < self.year_type <= year + 1:
            year = self.year_type

        season = 'winter'
        if self.season_type > -1:
            if 0 <= self.season_type < 4:
                season = seasons[self.season_type]
                if period == "next":
                    next_season_index = (self.season_type + 1) % 4
                    season = seasons[next_season_index]
                    if season == 'winter':
                        year += 1
                elif period == "last":
                    last_season_index = (self.season_type - 1) % 4
                    season = seasons[last_season_index]
                    if season == 'fall' and month <= 3:
                        year -= 1
        else:
            if period == "next":
                season = seasons[int((month - 1) / 3 + 1) % 4]
                if season == 'winter':
                    year += 1
            elif period == "last":
                season = seasons[int((month - 1) / 3 - 1) % 4]
                if season == 'fall' and month <= 3:
                    year -= 1
            else:
                season = seasons[int((month - 1) / 3)]

        season_start_dates = {
            'winter': datetime.date(year, 1, 1),
            'spring': datetime.date(year, 4, 1),
            'summer': datetime.date(year, 7, 1),
            'fall': datetime.date(year, 10, 1)
        }
        season_end_dates = {
            'winter': datetime.date(year, 3, 31),
            'spring': datetime.date(year, 6, 30),
            'summer': datetime.date(year, 9, 30),
            'fall': datetime.date(year, 12, 31)
        }

        season_start_date = season_start_dates[season]
        season_end_date = season_end_dates[season]

        year_start_date = datetime.date(year, 1, 1)
        year_end_date = datetime.date(year, 12, 31)

        last_season_index = (seasons.index(season) - 1) % 4
        last_season = seasons[last_season_index]
        last_season_year = year if last_season != 'fall' or month > 3 else year - 1
        season_start_date_last = season_start_dates[last_season].replace(year=last_season_year)
        season_end_date_last = season_end_dates[last_season].replace(year=last_season_year)

        year_start_date_last = datetime.date(year - 1, 1, 1)
        year_end_date_last = datetime.date(year - 1, 12, 31)

        next_season_index = (seasons.index(season) + 1) % 4
        next_season = seasons[next_season_index]
        next_season_year = year if next_season != 'winter' else year + 1
        season_start_date_next = season_start_dates[next_season].replace(year=next_season_year)
        season_end_date_next = season_end_dates[next_season].replace(year=next_season_year)

        year_start_date_next = datetime.date(year + 1, 1, 1)
        year_end_date_next = datetime.date(year + 1, 12, 31)

        return (season, year, year_start_date, year_end_date, season_start_date, season_end_date,
                season_start_date_last, season_end_date_last, year_start_date_last, year_end_date_last,
                season_start_date_next, season_end_date_next, year_start_date_next, year_end_date_next)

    def _apply_season_format_params(self, params, format_val):
        if format_val:
            params['filter'] = format_val
        elif self.format_in_type:
            params['filter'] = self.format_in_type

    def _apply_anime_type_params(self, params, format_val):
        if format_val:
            params['type'] = format_val
        elif self.format_in_type:
            params['type'] = self.format_in_type

    def _apply_content_filters(self, params):
        if self.status:
            params['status'] = self.status
        if self.rating:
            params['rating'] = self.rating
        if self.genre:
            params['genres'] = self.genre

    def _browse_mal_anime_list(self, page, format, prefix, route_slug, extra_params=None, relax_on_empty=False, filter_text=None, post_filter=None):
        params = {
            'page': page,
            'limit': self.perpage,
            **self.content_filter,
        }
        if extra_params:
            params.update(extra_params)
        self._apply_anime_type_params(params, format)
        self._apply_content_filters(params)
        mal_res = database.get(self.get_base_res, 24, f"{self._BASE_URL}/anime", params)
        if relax_on_empty and mal_res and not mal_res.get('data'):
            # Jikan interprets multiple genres as strict AND; retry ranked pages without it.
            genres = params.get('genres')
            if isinstance(genres, str) and ',' in genres:
                params_relaxed = dict(params)
                params_relaxed.pop('genres', None)
                mal_res_relaxed = database.get(self.get_base_res, 24, f"{self._BASE_URL}/anime", params_relaxed)
                if mal_res_relaxed and mal_res_relaxed.get('data'):
                    mal_res = mal_res_relaxed

        url = f"{self._BASE_URL}/anime"
        mal_res = self._apply_post_filter(mal_res, post_filter)
        control.log(
            f"mal list {route_slug}: params={params} api_items={len((mal_res or {}).get('data') or [])}", 'info')

        def peek_page(p):
            p_params = dict(params)
            p_params['page'] = p
            cached = self._apply_post_filter(database.peek(self.get_base_res, 24, url, p_params), post_filter)
            if cached and cached.get('data'):
                get_meta.collect_meta(cached['data'])
                mapfunc = partial(self.base_mal_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['data']) if x]
            return None

        return self.process_mal_view(mal_res, self._plugin_page_url(prefix, route_slug), page, peek_fn=peek_page, filter_text=filter_text)

    _browse_anime_list = _browse_mal_anime_list

    def _date_extra_from_bounds(self, sy, mode):
        if mode == 'last_year':
            return {'start_date': sy[self._IX_LAST_YEAR_START], 'end_date': sy[self._IX_LAST_YEAR_END]}
        if mode == 'this_year':
            return {'start_date': sy[self._IX_YEAR_START], 'end_date': sy[self._IX_YEAR_END]}
        if mode == 'last_season':
            return {'start_date': sy[self._IX_LAST_SEASON_START], 'end_date': sy[self._IX_LAST_SEASON_END]}
        if mode == 'this_season':
            return {'start_date': sy[self._IX_SEASON_START], 'end_date': sy[self._IX_SEASON_END]}
        return {}

    @staticmethod
    def _normalize_date_params(params):
        normalized = {}
        for key, value in params.items():
            if value in (None, ''):
                continue
            if hasattr(value, 'isoformat'):
                normalized[key] = value.isoformat()
            else:
                normalized[key] = value
        return normalized

    def _ranked_mal_list(self, page, format, prefix, route_slug, order_by, sort, date_mode=None):
        sy = self.get_season_year('')
        extra = {'order_by': order_by, 'sort': sort}
        post_filter = None
        if date_mode:
            extra.update(self._date_extra_from_bounds(sy, date_mode))
            if date_mode in ('this_season', 'this_year'):
                # Jikan's end_date matches aired.to, which is null for anything still airing,
                # so a future end bound returns nothing. Bound by start only and trim shows
                # that start after the period ends client-side.
                period_end = extra.pop('end_date', None)
                post_filter = self._aired_from_not_after(period_end)
        extra = self._normalize_date_params(extra)
        return self._browse_mal_anime_list(page, format, prefix, route_slug, extra, relax_on_empty=True,
                                           post_filter=post_filter)

    @staticmethod
    def _aired_from_not_after(period_end):
        """Return a predicate keeping items whose aired.from is on/before period_end."""
        if not period_end:
            return None
        limit = period_end.isoformat() if hasattr(period_end, 'isoformat') else str(period_end)
        limit = limit[:10]

        def _keep(item):
            aired_from = ((item or {}).get('aired') or {}).get('from')
            return not aired_from or str(aired_from)[:10] <= limit

        return _keep

    @staticmethod
    def _apply_post_filter(res, post_filter):
        if not post_filter or not res or not res.get('data'):
            return res
        filtered = dict(res)
        filtered['data'] = [x for x in res['data'] if post_filter(x)]
        return filtered

    _ranked_anime_list = _ranked_mal_list

    def _browse_season_airing(self, page, format, prefix, route_slug, period, filter_text=None):
        season, year, _, _, _, _, _, _, _, _, _, _, _, _ = self.get_season_year(period)
        if not season or not year:
            return []
        params = {
            'page': page,
            'limit': self.perpage,
            **self.content_filter,
        }
        self._apply_season_format_params(params, format)
        url = f"{self._BASE_URL}/seasons/{year}/{season}"
        airing = database.get(self.get_base_res, 24, url, params)
        control.log(
            f"season browse (mal/kanso) {route_slug}: url={url} params={params} "
            f"api_items={len((airing or {}).get('data') or [])}", 'info')

        def peek_page(p):
            p_params = dict(params)
            p_params['page'] = p
            cached = database.peek(self.get_base_res, 24, url, p_params)
            if cached and cached.get('data'):
                get_meta.collect_meta(cached['data'])
                mapfunc = partial(self.base_mal_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['data']) if x]
            return None

        return self.process_mal_view(airing, self._plugin_page_url(prefix, route_slug), page, peek_fn=peek_page, filter_text=filter_text)

    def _browse_genre_preset(self, page, format, prefix, route_slug, mal_genre_id, filter_text=None):
        # Fixed MAL genre id — do not merge saved multi-genre settings into `genres`.
        params = {
            'page': page,
            'limit': self.perpage,
            **self.content_filter,
            'order_by': 'members',
            'genres': mal_genre_id,
            'sort': 'desc',
        }
        self._apply_anime_type_params(params, format)
        if self.status:
            params['status'] = self.status
        if self.rating:
            params['rating'] = self.rating
        url = f"{self._BASE_URL}/anime"
        mal_res = database.get(self.get_base_res, 24, url, params)

        def peek_page(p):
            p_params = dict(params)
            p_params['page'] = p
            cached = database.peek(self.get_base_res, 24, url, p_params)
            if cached and cached.get('data'):
                get_meta.collect_meta(cached['data'])
                mapfunc = partial(self.base_mal_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['data']) if x]
            return None

        return self.process_mal_view(mal_res, self._plugin_page_url(prefix, route_slug), page, peek_fn=peek_page, filter_text=filter_text)

    def _fetch_mal_anime_data(self, mal_id, retry_limit=3):
        retries = 0
        while retries < retry_limit:
            res_data = database.get(self.get_base_res, 24, f"{self._BASE_URL}/anime/{mal_id}")
            if res_data is not None and 'data' in res_data:
                return res_data['data']
            retries += 1
            control.sleep(int(100 * retries))
        return None

    def _maybe_throttle_burst(self, count):
        if count % 3 == 0:
            control.sleep(1000)

    def get_anime(self, mal_id):
        res = database.get(self.get_base_res, 24, f"{self._BASE_URL}/anime/{mal_id}")
        if not res or 'data' not in res:
            offline = database.get_offline_anime_metadata(mal_id)
            if not offline:
                return None
            kodi_meta = self._merge_offline_metadata_into_kodi_meta(mal_id, {})
            database.update_show(mal_id, database.dumps(kodi_meta))
            return database.get_show(mal_id)
        return self.process_res(res['data'])

    def get_recommendations(self, mal_id, page):
        recommendations = database.get(self.get_base_res, 24, f'{self._BASE_URL}/anime/{mal_id}/recommendations')
        if not recommendations or 'data' not in recommendations:
            return []
        data_list = recommendations.get('data', [])
        perpage = getattr(self, 'perpage', 25) or 25
        page_slice = data_list[(int(page) - 1) * perpage:int(page) * perpage]
        get_meta.collect_meta(page_slice)

        recommendation_res = []
        count = 0
        for recommendation in page_slice:
            entry = recommendation.get('entry')
            if entry and entry.get('mal_id'):
                data = self._fetch_mal_anime_data(entry['mal_id'])
                if data is not None:
                    data['votes'] = recommendation.get('votes')
                    recommendation_res.append(data)
                count += 1
                self._maybe_throttle_burst(count)

        mapfunc = partial(self.base_mal_view, completed=self.open_completed())
        return list(map(mapfunc, recommendation_res))

    def get_relations(self, mal_id):
        relations = database.get(self.get_base_res, 24, f'{self._BASE_URL}/anime/{mal_id}/relations')
        if not relations or 'data' not in relations:
            return []
        meta_ids = [{'mal_id': entry['mal_id']} for relation in relations['data'] for entry in relation['entry']]
        get_meta.collect_meta(meta_ids)

        relation_res = []
        count = 0
        for relation in relations['data']:
            for entry in relation['entry']:
                if entry['type'] == 'anime':
                    data = self._fetch_mal_anime_data(entry['mal_id'])
                    if data is not None:
                        data['relation'] = relation['relation']
                        relation_res.append(data)
                    count += 1
                    self._maybe_throttle_burst(count)

        mapfunc = partial(self.base_mal_view, completed=self.open_completed())
        return list(map(mapfunc, relation_res))

    @staticmethod
    def _offline_meta_to_mal_item(offline):
        """Convert an anime_metadata.db/mappings.db row into a Jikan-compatible dict for fast watch-order hydration."""
        if not isinstance(offline, dict) or not offline.get('mal_id') or not offline.get('mal_title'):
            return None
        pic = database.normalize_mal_picture_url(offline.get('mal_picture'))
        genres = [
            {'name': g.strip()}
            for g in str(offline.get('genres') or '').split(',')
            if g.strip()
        ]
        studios = [
            {'name': s.strip()}
            for s in str(offline.get('studios') or '').split(',')
            if s.strip()
        ]
        dur_s = offline.get('duration')
        dur_str = f"{int(dur_s) // 60} min per ep" if isinstance(dur_s, (int, float)) and dur_s > 0 else '24 min per ep'
        return {
            'mal_id': int(offline['mal_id']),
            'title': offline.get('mal_title') or '',
            'title_english': offline.get('title_english') or None,
            'type': offline.get('anime_media_type') or 'TV',
            'status': offline.get('status') or 'Finished Airing',
            'episodes': offline.get('episodes'),
            'score': offline.get('score'),
            'year': offline.get('year'),
            'season': str(offline.get('anime_season') or '').lower() or None,
            'synopsis': offline.get('synopsis') or '',
            'rating': offline.get('age_rating') or '',
            'duration': dur_str,
            'aired': {'from': offline.get('start_date') or ''},
            'images': {'jpg': {'large_image_url': pic, 'image_url': pic}, 'webp': {'large_image_url': pic, 'image_url': pic}},
            'genres': genres,
            'studios': studios,
            'trailer': {'youtube_id': offline.get('trailer_yt_id') or ''},
        }

    def get_watch_order(self, mal_id):
        url = 'https://chiaki.site/?/tools/watch_order/id/{}'.format(mal_id)
        response = client.get(url)
        soup = BeautifulSoup(response.text, 'html.parser') if response else None

        watch_order_list = []
        if soup is not None:
            trs = soup.find_all('tr', {'data-id': True})
            mal_ids = []
            for tr in trs:
                did = tr.get('data-id')
                if did and did.isdigit() and did not in mal_ids:
                    mal_ids.append(did)

            if not mal_ids:
                mal_links = soup.find_all('a', href=re.compile(r'https://myanimelist\.net/anime/\d+'))
                for link in mal_links:
                    m = re.search(r'\d+', link['href'])
                    if m and m.group() not in mal_ids:
                        mal_ids.append(m.group())
            get_meta.collect_meta([{'mal_id': mid} for mid in mal_ids])

            api_fetches = 0
            for idmal in mal_ids:
                # Hydrate instantaneously from local anime_metadata.db/mappings.db first;
                # fall back to live MAL/Tenrai API only for shows absent from local DB.
                offline_row = database.get_offline_anime_metadata(idmal)
                data = self._offline_meta_to_mal_item(offline_row)
                if data is None:
                    data = self._fetch_mal_anime_data(idmal)
                    api_fetches += 1
                    if api_fetches % 3 == 0:
                        control.sleep(1000)
                if data is not None:
                    watch_order_list.append(data)

        mapfunc = partial(self.base_mal_view, completed=self.open_completed())
        return list(map(mapfunc, watch_order_list))

    def _fetch_jikan_reviews_json(self, mal_id, page):
        try:
            mid = int(mal_id)
        except (TypeError, ValueError):
            return None
        params = {
            'page': page,
            'preliminary': 'true',
            'spoilers': 'true',
        }
        res = database.get(self.get_base_res, 24, f'{self._BASE_URL}/anime/{mid}/reviews', params)
        if not res or not isinstance(res, dict):
            return None
        return res

    def refetch_reviews_page(self, mal_id, page):
        res = self._fetch_jikan_reviews_json(mal_id, page)
        if res is None:
            return None
        return res.get('data') or []

    def get_reviews_page(self, mal_id, page, path, eps_watched):
        res = self._fetch_jikan_reviews_json(mal_id, page)
        if res is None:
            return None
        reviews = res.get('data') or []
        pagination = res.get('pagination') or {}
        has_next = pagination.get('has_next_page', False)
        items = []
        for idx, review in enumerate(reviews):
            user = review.get('user', {})
            username = user.get('username', 'Anonymous')
            sraw = review.get('score', '?')
            if isinstance(sraw, str) and '/' in sraw:
                score_show = sraw
            else:
                score_show = f'{sraw}/10'
            tags = review.get('tags', [])
            tag_str = tags[0] if tags else ''
            date = review.get('date', '')[:10]
            is_spoiler = review.get('is_spoiler', False)
            is_preliminary = review.get('is_preliminary', False)
            spoiler_tag = ' [COLOR red][Spoiler][/COLOR]' if is_spoiler else ''
            preliminary_tag = ' [COLOR yellow][Preliminary][/COLOR]' if is_preliminary else ''
            title = f"[COLOR deepskyblue]{username}[/COLOR] - {score_show} [COLOR orange][{tag_str}][/COLOR]{spoiler_tag}{preliminary_tag}  ({date})"
            preview = review.get('review', '')[:200].replace('\n', ' ') + '...'
            info = {
                'title': title,
                'plot': preview,
                'mediatype': 'video',
            }
            art_url = user.get('images', {}).get('jpg', {}).get('image_url') or control.KANSO_LOGO3_PATH
            items.append(utils.allocate_item(
                title,
                f'view_review/{mal_id}/{idx}/',
                False, False,
                [],
                art_url,
                info,
                fanart=art_url,
                poster=art_url,
            ))
        if has_next:
            next_title = f'[COLOR deepskyblue]>>> {control.lang(30464)} (Page {page + 1}) >>>[/COLOR]'
            next_url = f'anime_reviews/{path}/{mal_id}/{eps_watched}?page={page + 1}'
            items.append(utils.allocate_item(next_title, next_url, True, False, [], 'next.png', {'plot': next_title}, fanart='next.png'))
        return {'items': items, 'reviews': reviews}

    def get_statistics_payload(self, mal_id):
        try:
            mid = int(mal_id)
        except (TypeError, ValueError):
            return None
        res = database.get(self.get_base_res, 24, f'{self._BASE_URL}/anime/{mid}/statistics')
        if not res or not isinstance(res, dict):
            return None
        data = res.get('data')
        if not data:
            return None
        return data

    def get_search(self, query, page, format, prefix=None):
        params = {
            "q": query,
            "page": page,
            "limit": self.perpage,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        elif self.format_in_type:
            params['type'] = self.format_in_type

        search = database.get(self.get_base_res, 24, f"{self._BASE_URL}/anime", params)
        base_plugin_url = f"{prefix}/{query}?page=%d" if prefix else f"search_anime/{query}?page=%d"
        return self.process_mal_view(search, base_plugin_url, page)

    def get_airing_last_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_last_season', 'last', filter_text=filter_text)

    def get_airing_this_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_this_season', 'this', filter_text=filter_text)

    def get_airing_next_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_next_season', 'next', filter_text=filter_text)

    def get_trending_last_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'trending_last_year', 'members', 'desc', 'last_year')

    def get_trending_this_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'trending_this_year', 'members', 'desc', 'this_year')

    def get_trending_last_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'trending_last_season', 'members', 'desc', 'last_season')

    def get_trending_this_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'trending_this_season', 'members', 'desc', 'this_season')

    def get_all_time_trending(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'all_time_trending', 'members', 'desc')

    def get_popular_last_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'popular_last_year', 'popularity', 'asc', 'last_year')

    def get_popular_this_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'popular_this_year', 'popularity', 'asc', 'this_year')

    def get_popular_last_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'popular_last_season', 'popularity', 'asc', 'last_season')

    def get_popular_this_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'popular_this_season', 'popularity', 'asc', 'this_season')

    def get_all_time_popular(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'all_time_popular', 'popularity', 'asc')

    def get_voted_last_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'voted_last_year', 'score', 'desc', 'last_year')

    def get_voted_this_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'voted_this_year', 'score', 'desc', 'this_year')

    def get_voted_last_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'voted_last_season', 'score', 'desc', 'last_season')

    def get_voted_this_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'voted_this_season', 'score', 'desc', 'this_season')

    def get_all_time_voted(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'all_time_voted', 'score', 'desc')

    def get_favourites_last_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'favourites_last_year', 'favorites', 'desc', 'last_year')

    def get_favourites_this_year(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'favourites_this_year', 'favorites', 'desc', 'this_year')

    def get_favourites_last_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'favourites_last_season', 'favorites', 'desc', 'last_season')

    def get_favourites_this_season(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'favourites_this_season', 'favorites', 'desc', 'this_season')

    def get_all_time_favourites(self, page, format, prefix=None):
        return self._ranked_mal_list(page, format, prefix, 'all_time_favourites', 'favorites', 'desc')

    def get_top_100(self, page, format, prefix=None, filter_text=None):
        params = {
            'page': page,
            'limit': self.perpage,
            **self.content_filter,
        }
        self._apply_anime_type_params(params, format)
        self._apply_content_filters(params)
        url = f"{self._BASE_URL}/top/anime"
        top_100 = database.get(self.get_base_res, 24, url, params)

        def peek_page(p):
            p_params = dict(params)
            p_params['page'] = p
            cached = database.peek(self.get_base_res, 24, url, p_params)
            if cached and cached.get('data'):
                get_meta.collect_meta(cached['data'])
                mapfunc = partial(self.base_mal_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['data']) if x]
            return None

        return self.process_mal_view(top_100, self._plugin_page_url(prefix, 'top_100'), page, peek_fn=peek_page, filter_text=filter_text)

    @staticmethod
    def get_base_res(url, params=None):
        r = client.get(url, params=params)
        if r:
            return r.json()

    def get_genres(self, page, format):
        res = database.get(self.get_base_res, 24, f'{self._BASE_URL}/genres/anime')
        if not res or 'data' not in res:
            return []

        genre = res['data']
        genres_list = [x['name'] for x in genre]
        multiselect = control.multiselect_dialog(control.lang(30040), genres_list, preselect=[])
        if not multiselect:
            return []
        genre_display_list = []
        for selection in multiselect:
            if selection < len(genres_list):
                genre_display_list.append(str(genre[selection]['mal_id']))
        return self.genres_payload(genre_display_list, [], page, format)

    def genres_payload(self, genre_list, tag_list, page, format, prefix=None):
        if not isinstance(genre_list, list):
            genre_list = ast.literal_eval(genre_list)

        genre = ','.join(genre_list)
        params = {
            'page': page,
            'limit': self.perpage,
            'genres': genre,
            **self.content_filter,
            'order_by': 'popularity'
        }

        if format:
            params['type'] = format
        elif self.format_in_type:
            params['type'] = self.format_in_type

        if self.status:
            params['status'] = self.status

        if self.rating:
            params['rating'] = self.rating

        genres = database.get(self.get_base_res, 24, f'{self._BASE_URL}/anime', params)

        try:
            from resources.lib import Main
            prefix = Main.plugin_url.split('/', 1)[0]
            base_plugin_url = f"{prefix}/{genre_list}/{tag_list}?page=%d"
        except Exception:
            base_plugin_url = f"genres/{genre_list}/{tag_list}?page=%d"

        return self.process_mal_view(genres, base_plugin_url, page)

    @div_flavor
    def base_mal_view(self, res, completed=None, mal_dub=None):
        if not completed:
            completed = {}

        mal_id = res['mal_id']

        if not database.get_show(mal_id):
            self.database_update_show(res)

        show_meta = database.get_show_meta(mal_id)
        kodi_meta = database.loads(show_meta.get('art')) if show_meta else {}

        title = res[self.title_lang] or res['title']
        rating = res.get('rating')
        if rating == 'Rx - Hentai':
            title += ' - ' + control.colorstr("Adult", 'red')
        if res.get('relation'):
            title += ' [I]%s[/I]' % control.colorstr(res['relation'], 'limegreen')

        info = {
            'UniqueIDs': {
                'mal_id': str(mal_id),
                **database.get_unique_ids(mal_id, 'mal_id')
            },
            'title': title,
            'plot': res.get('synopsis'),
            'mpaa': rating,
            'duration': self.duration_to_seconds(res.get('duration')),
            'genre': [x['name'] for x in res.get('genres', [])],
            'studio': [x['name'] for x in res.get('studios', [])],
            'status': res.get('status'),
            'mediatype': 'tvshow'
        }

        if completed.get(str(mal_id)):
            info['playcount'] = 1

        try:
            start_date = res['aired']['from']
            info['premiered'] = start_date[:10]
            year_val = res.get('year')
            if year_val is None and start_date and len(start_date) >= 4:
                year_val = int(start_date[:4])
            if year_val is not None:
                info['year'] = year_val
        except (TypeError, ValueError):
            pass

        if isinstance(res.get('score'), float):
            info['rating'] = {'score': res['score']}
            if isinstance(res.get('scored_by'), int):
                info['rating']['votes'] = res['scored_by']

        if res.get('episodes'):
            info['episodes'] = res['episodes']

        if res.get('trailer') and res['trailer'].get('youtube_id'):
            info['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={res['trailer']['youtube_id']}"

        dub = True if mal_dub and mal_dub.get(str(mal_id)) else False

        image = res['images']['webp']['large_image_url']
        base = {
            "name": title,
            "url": f'animes/{mal_id}/',
            "image": image,
            "poster": image,
            'fanart': kodi_meta['fanart'] if kodi_meta.get('fanart') else image,
            "info": info
        }

        base['banner'] = kodi_meta.get('banner', image)
        if kodi_meta.get('thumb'):
            thumb = kodi_meta['thumb']
            base['landscape'] = random.choice(thumb) if isinstance(thumb, list) else thumb
        if kodi_meta.get('clearart'):
            clearart = kodi_meta['clearart']
            base['clearart'] = random.choice(clearart) if isinstance(clearart, list) else clearart
        if kodi_meta.get('clearlogo'):
            clearlogo = kodi_meta['clearlogo']
            base['clearlogo'] = random.choice(clearlogo) if isinstance(clearlogo, list) else clearlogo

        if res['episodes'] == 1:
            base['url'] = f'play_movie/{mal_id}/'
            base['info']['mediatype'] = 'movie'
            return utils.parse_view(base, False, True, dub)
        return utils.parse_view(base, True, False, dub)

    def database_update_show(self, res):
        mal_id = res['mal_id']

        start_date = control.safe_call(lambda: res['aired']['from'])

        title_userPreferred = res[self.title_lang] or res['title']

        name = res['title']
        ename = res['title_english']
        if name and ename:
            titles = f"({name})|({ename})"
        elif name:
            titles = f"({name})"
        elif ename:
            titles = f"({ename})"
        else:
            titles = ''

        kodi_meta = {
            'name': name,
            'ename': ename,
            'title_userPreferred': title_userPreferred,
            'start_date': start_date,
            'query': titles,
            'episodes': res['episodes'],
            'poster': res['images']['webp']['large_image_url'],
            'status': res.get('status'),
            'format': res.get('type'),
            'plot': res.get('synopsis'),
            'duration': self.duration_to_seconds(res.get('duration')),
            'genre': [x['name'] for x in res.get('genres', [])],
            'studio': [x['name'] for x in res.get('studios', [])],
            'mpaa': res.get('rating'),
        }

        try:
            start_date = res['aired']['from']
            kodi_meta['premiered'] = start_date[:10]
            year_val = res.get('year')
            if year_val is None and start_date and len(start_date) >= 4:
                year_val = int(start_date[:4])
            if year_val is not None:
                kodi_meta['year'] = year_val
        except (TypeError, ValueError):
            pass

        if isinstance(res.get('score'), float):
            kodi_meta['rating'] = {'score': res['score']}
            if isinstance(res.get('scored_by'), int):
                kodi_meta['rating']['votes'] = res['scored_by']

        if res.get('trailer') and res['trailer'].get('youtube_id'):
            kodi_meta['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={res['trailer']['youtube_id']}"

        kodi_meta = self._merge_offline_metadata_into_kodi_meta(mal_id, kodi_meta)
        database.update_show(mal_id, database.dumps(kodi_meta))

    def update_genre_settings(self):
        res = database.get(self.get_base_res, 24, f'{self._BASE_URL}/genres/anime')
        if not res or not isinstance(res, dict) or 'data' not in res:
            return [], [], []

        genre = res['data']
        genres_list = [x['name'] for x in genre]

        multiselect = control.multiselect_dialog(control.lang(30040), genres_list, preselect=[])
        if not multiselect:
            return [], [], []

        selected_genres_mal = [str(genre[selection]['mal_id']) for selection in multiselect if selection < len(genres_list)]

        selected_genres_anilist = []

        selected_tags = []

        return selected_genres_mal, selected_genres_anilist, selected_tags

    # ── Meta API Discovery & Live Year/Season Browsing ─────────────────────

    def _browse_discover_url(self, url, params, page, base_url, cache_hours=12, filter_text=None):
        res = database.get(self.get_base_res, cache_hours, url, params)
        if not res or not isinstance(res, dict) or not res.get('data'):
            return []

        def peek_page(p):
            p_params = dict(params)
            p_params['page'] = p
            cached = database.peek(self.get_base_res, cache_hours, url, p_params)
            if cached and cached.get('data'):
                get_meta.collect_meta(cached['data'])
                mapfunc = partial(self.base_mal_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['data']) if x]
            return None

        return self.process_mal_view(res, base_url, int(page), peek_fn=peek_page, filter_text=filter_text)

    def get_seasons_catalog(self):
        """Return list of {'year': int, 'seasons': [...]} from Tenrai /seasons."""
        res = database.get(self.get_base_res, 24, f"{self._BASE_URL}/seasons")
        if not isinstance(res, dict) or not res.get('data'):
            return []
        catalog = []
        for entry in res.get('data') or []:
            if isinstance(entry, dict) and entry.get('year'):
                try:
                    yr = int(entry['year'])
                except (TypeError, ValueError):
                    continue
                seasons = [str(s).lower() for s in (entry.get('seasons') or []) if s]
                catalog.append({'year': yr, 'seasons': seasons})
        return sorted(catalog, key=lambda r: r['year'], reverse=True)

    def get_year_season_browse(self, year, season='ALL', page=1, format=None, sort='popular', prefix=None, filter_text=None):
        """Browse anime by release year and optional season via Tenrai /anime."""
        from resources.lib.ui import discover_catalog
        order_by, sort_dir = discover_catalog.normalize_mal_sort(sort)
        params = {
            'page': int(page),
            'limit': self.perpage,
            'order_by': order_by,
            'sort': sort_dir,
            **self.content_filter,
        }
        season_clean = str(season or 'ALL').strip().lower()
        if season_clean and season_clean != 'all':
            params['season'] = season_clean
            params['season_year'] = int(year)
        else:
            params['year'] = int(year)
        if format:
            params['type'] = format
        base_url = prefix or f"browse_year/{int(year)}/{str(season or 'ALL').upper()}"
        return self._browse_discover_url(f"{self._BASE_URL}/anime", params, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_collection(self, slug, page=1, format=None, prefix=None, filter_text=None):
        """Browse Live Pulse & Curated Collection presets via Tenrai."""
        params = {
            'page': int(page),
            'limit': self.perpage,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        url = f"{self._BASE_URL}/anime"
        cache_hours = 12
        if slug == 'airing_top':
            url = f"{self._BASE_URL}/top/anime"
            params['filter'] = 'airing'
            cache_hours = 6
        elif slug == 'upcoming':
            url = f"{self._BASE_URL}/top/anime"
            params['filter'] = 'upcoming'
            cache_hours = 12
        elif slug == 'growing':
            params.update({'order_by': 'members_gained_7d', 'sort': 'desc'})
            cache_hours = 6
        elif slug == 'rising':
            params.update({'order_by': 'score_change_30d', 'sort': 'desc', 'min_members': 5000})
            cache_hours = 6
        elif slug == 'completed_classics':
            params.update({'status': 'complete', 'min_score': 8, 'order_by': 'score', 'sort': 'desc'})
            cache_hours = 24
        elif slug == 'hidden_gems':
            params.update({'min_score': 7.8, 'max_members': 150000, 'min_members': 5000, 'order_by': 'score', 'sort': 'desc'})
            cache_hours = 24
        elif slug == 'short_binge':
            params.update({'status': 'complete', 'max_episodes': 13, 'min_episodes': 4, 'min_score': 7.5, 'order_by': 'score', 'sort': 'desc'})
            cache_hours = 24
        elif slug == 'award_winning':
            params.update({'genres': '46', 'order_by': 'score', 'sort': 'desc'})
            cache_hours = 24
        elif slug == 'english_dub':
            params.update({'voice_language': 'English', 'order_by': 'popularity', 'sort': 'asc'})
            cache_hours = 24
        else:
            return []
        base_url = prefix or f"discover_collection/{slug}"
        return self._browse_discover_url(url, params, page, base_url, cache_hours=cache_hours, filter_text=filter_text)

    def get_discover_by_demographic(self, slug, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by MAL demographic ID (Shounen/Seinen/Shoujo/Josei/Kids)."""
        from resources.lib.ui import discover_catalog
        spec = discover_catalog.DEMOGRAPHICS_BY_SLUG.get(str(slug or '').lower())
        if not spec:
            return []
        order_by, sort_dir = discover_catalog.normalize_mal_sort(sort)
        params = {
            'page': int(page),
            'limit': self.perpage,
            'genres': spec[2],
            'order_by': order_by,
            'sort': sort_dir,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        base_url = prefix or f"discover_demographic/{slug}"
        return self._browse_discover_url(f"{self._BASE_URL}/anime", params, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_by_theme(self, theme_key, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by curated theme slug or numeric MAL theme ID."""
        from resources.lib.ui import discover_catalog
        key_str = str(theme_key or '').strip()
        spec = discover_catalog.THEMES_BY_SLUG.get(key_str.lower())
        mal_genre_id = spec[2] if spec else (key_str if key_str.isdigit() else '')
        if not mal_genre_id:
            return []
        order_by, sort_dir = discover_catalog.normalize_mal_sort(sort)
        params = {
            'page': int(page),
            'limit': self.perpage,
            'genres': mal_genre_id,
            'order_by': order_by,
            'sort': sort_dir,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        base_url = prefix or f"discover_theme/{key_str}"
        return self._browse_discover_url(f"{self._BASE_URL}/anime", params, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_all_themes(self):
        """Return full Tenrai theme catalog [{'key': str, 'name': str, 'count': int}]."""
        res = database.get(self.get_base_res, 24, f"{self._BASE_URL}/genres/anime", {'filter': 'themes'})
        if not isinstance(res, dict) or not res.get('data'):
            return []
        themes = []
        for entry in res.get('data') or []:
            if isinstance(entry, dict) and entry.get('mal_id') and entry.get('name'):
                themes.append({
                    'key': str(entry['mal_id']),
                    'name': str(entry['name']),
                    'count': int(entry.get('count') or 0),
                })
        return sorted(themes, key=lambda t: (-t['count'], t['name'].lower()))

    def get_discover_by_source(self, slug, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by source material (Original, Manga, Light Novel, etc.)."""
        from resources.lib.ui import discover_catalog
        spec = discover_catalog.SOURCES_BY_SLUG.get(str(slug or '').lower())
        if not spec:
            return []
        order_by, sort_dir = discover_catalog.normalize_mal_sort(sort)
        params = {
            'page': int(page),
            'limit': self.perpage,
            'source': spec[2],
            'order_by': order_by,
            'sort': sort_dir,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        base_url = prefix or f"discover_source/{slug}"
        return self._browse_discover_url(f"{self._BASE_URL}/anime", params, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_by_origin(self, country_code, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by Country / Origin (JP/CN/KR) via AniList GraphQL bridge."""
        from resources.lib.AniListBrowser import AniListBrowser
        from resources.lib.ui import discover_catalog
        al_fmt = discover_catalog.resolve_api_format(format, is_anilist=True) if format else None
        return AniListBrowser().get_discover_by_origin(
            country_code, page=page, format=al_fmt, sort=sort, prefix=prefix, filter_text=filter_text
        )

    def get_studios_list(self, page=1, query=None):
        """Return (studios, has_next) from Tenrai /producers ordered by favorites."""
        params = {'page': int(page), 'limit': 25, 'order_by': 'favorites', 'sort': 'desc'}
        if query:
            params['q'] = str(query).strip()
        res = database.get(self.get_base_res, 24, f"{self._BASE_URL}/producers", params)
        if not isinstance(res, dict) or not res.get('data'):
            return [], False
        studios = []
        for entry in res.get('data') or []:
            if not isinstance(entry, dict) or not entry.get('mal_id'):
                continue
            titles = entry.get('titles') or []
            name = ''
            for t in titles:
                if isinstance(t, dict) and t.get('type') == 'Default' and t.get('title'):
                    name = t['title']
                    break
            if not name and titles and isinstance(titles[0], dict):
                name = titles[0].get('title') or ''
            if not name:
                name = entry.get('name') or f"Studio #{entry['mal_id']}"
            studios.append({
                'id': str(entry['mal_id']),
                'name': str(name),
                'favorites': int(entry.get('favorites') or 0),
                'count': int(entry.get('count') or 0),
            })
        has_next = bool((res.get('pagination') or {}).get('has_next_page'))
        return studios, has_next

    def get_by_studio(self, studio_id, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime produced by a MAL studio/producer ID."""
        from resources.lib.ui import discover_catalog
        order_by, sort_dir = discover_catalog.normalize_mal_sort(sort)
        params = {
            'page': int(page),
            'limit': self.perpage,
            'producers': str(studio_id),
            'order_by': order_by,
            'sort': sort_dir,
            **self.content_filter,
        }
        if format:
            params['type'] = format
        base_url = prefix or f"discover_studio/{studio_id}"
        return self._browse_discover_url(f"{self._BASE_URL}/anime", params, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_weekly_schedule(self, day, page=1, prefix=None):
        """Browse anime airing on a specific weekday via Tenrai /schedules."""
        params = {
            'filter': str(day or 'monday').lower(),
            'page': int(page),
            'limit': self.perpage,
            **self.content_filter,
        }
        base_url = prefix or f"discover_schedule/{str(day or 'monday').lower()}"
        return self._browse_discover_url(f"{self._BASE_URL}/schedules", params, page, base_url, cache_hours=6)

    def get_community_recommendations(self, page=1, prefix=None):
        """Browse recent community-submitted anime recommendations via Tenrai."""
        params = {'page': int(page)}
        res = database.get(self.get_base_res, 6, f"{self._BASE_URL}/recommendations/anime", params)
        if not isinstance(res, dict) or not res.get('data'):
            return []
        seen_ids = set()
        normalized = []
        for rec in res.get('data') or []:
            if not isinstance(rec, dict):
                continue
            note = str(rec.get('content') or '').strip()
            for entry in rec.get('entry') or []:
                if not isinstance(entry, dict) or not entry.get('mal_id'):
                    continue
                mid = entry['mal_id']
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
                imgs = entry.get('images') or {}
                webp = imgs.get('webp') or imgs.get('jpg') or {}
                large_img = webp.get('large_image_url') or webp.get('image_url') or ''
                title = entry.get('title') or f"Anime #{mid}"
                normalized.append({
                    'mal_id': mid,
                    'title': title,
                    'title_english': title,
                    'synopsis': note or f"Community recommended anime: {title}",
                    'images': {'webp': {'large_image_url': large_img}, 'jpg': {'large_image_url': large_img}},
                    'aired': {'from': None},
                    'episodes': None,
                    'duration': '',
                    'genres': [],
                    'studios': [],
                })
        payload = {
            'data': normalized,
            'pagination': res.get('pagination') or {},
        }
        base_url = prefix or 'discover_community_recs'
        return self.process_mal_view(payload, base_url, int(page))

    def get_random_anime(self):
        """Fetch a random anime via Tenrai /random/anime (respecting SFW setting)."""
        allow_adult = control.getBool('search.adult')
        for _ in range(4):
            res = self.get_base_res(f"{self._BASE_URL}/random/anime")
            data = res.get('data') if isinstance(res, dict) else None
            if not isinstance(data, dict) or not data.get('mal_id'):
                continue
            rating = str(data.get('rating') or '')
            genre_ids = {g.get('mal_id') for g in (data.get('genres') or []) if isinstance(g, dict)}
            if not allow_adult and ('Rx' in rating or 12 in genre_ids or 49 in genre_ids):
                continue
            mal_id = int(data['mal_id'])
            self.process_res(data)
            return {
                'mal_id': mal_id,
                'title': data.get(self.title_lang) or data.get('title') or f"Anime #{mal_id}",
                'episodes': data.get('episodes'),
                'type': data.get('type') or '',
            }
        return None

    get_mal_base_res = get_base_res
    process_kanso_view = process_mal_view
    process_otaku_view = process_mal_view


BrowserBase.attach_genre_methods(MalBrowser, _MAL_GENRE_PRESETS)
