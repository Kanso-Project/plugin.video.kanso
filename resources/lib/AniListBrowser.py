import ast
import datetime
import json
import random
import re
import os

from bs4 import BeautifulSoup
from functools import partial
from resources.lib.ui import database, get_meta, utils, control, client
from resources.lib.ui.BrowserBase import BrowserBase
from resources.lib.ui.divide_flavors import div_flavor

# Route slug -> AniList GenreCollection name (preset menus; not merged with saved genre filters)
_ANILIST_GENRE_PRESETS = (
    ('action', 'Action'),
    ('adventure', 'Adventure'),
    ('comedy', 'Comedy'),
    ('drama', 'Drama'),
    ('ecchi', 'Ecchi'),
    ('fantasy', 'Fantasy'),
    ('hentai', 'Hentai'),
    ('horror', 'Horror'),
    ('shoujo', 'Shoujo'),
    ('mecha', 'Mecha'),
    ('music', 'Music'),
    ('mystery', 'Mystery'),
    ('psychological', 'Psychological'),
    ('romance', 'Romance'),
    ('sci_fi', 'Sci-Fi'),
    ('slice_of_life', 'Slice of Life'),
    ('sports', 'Sports'),
    ('supernatural', 'Supernatural'),
    ('thriller', 'Thriller'),
)


def _apply_mal_picture_to_anime(anime):
    """Replace cover with MAL CDN image when a mapping exists (setting general.malposters)."""
    if not anime or not control.getBool('general.malposters'):
        return
    try:
        anilist_id = anime['id']
        mal_mapping = database.get_mappings(anilist_id, 'anilist_id')
        if mal_mapping and 'mal_picture' in mal_mapping:
            mal_picture = mal_mapping['mal_picture']
            mal_picture_url = mal_picture.rsplit('.', 1)[0] + 'l.' + mal_picture.rsplit('.', 1)[1]
            mal_picture_url = 'https://cdn.myanimelist.net/images/anime/' + mal_picture_url
            anime['coverImage']['extraLarge'] = mal_picture_url
    except Exception:
        pass


class AniListBrowser(BrowserBase):
    _BASE_URL = "https://graphql.anilist.co"

    def __init__(self):
        self.title_lang = ["romaji", 'english'][control.getInt("titlelanguage")]
        self.perpage = control.getInt('interface.perpage.general.anilist')
        self.year_type = control.getInt('contentyear.menu') if control.getBool('contentyear.bool') else 0
        self.season_type = control.getInt('contentseason.menu') if control.getBool('contentseason.bool') else -1
        self.format_in_type = ['TV', 'MOVIE', 'TV_SHORT', 'SPECIAL', 'OVA', 'ONA', 'MUSIC'][control.getInt('contentformat.menu')] if control.getBool('contentformat.bool') else ''
        self.status = ['RELEASING', 'FINISHED', 'NOT_YET_RELEASED', 'CANCELLED'][control.getInt('contentstatus.menu.anilist')] if control.getBool('contentstatus.bool') else ''
        self.countryOfOrigin_type = ['JP', 'KR', 'CN', 'TW'][control.getInt('contentorigin.menu')] if control.getBool('contentorigin.bool') else ''
        self.genre = self.load_genres_from_json() if control.getBool('contentgenre.bool') else ''
        self.tag = self.load_tags_from_json() if control.getBool('contentgenre.bool') else ''

        if self.genre == ('',):
            self.genre = ''

        if self.tag == ('',):
            self.tag = ''

    def load_genres_from_json(self):
        if os.path.exists(control.genre_json):
            with open(control.genre_json, 'r') as f:
                settings = json.load(f)
                return tuple(settings.get('selected_genres_anilist', []))
        return ()

    def load_tags_from_json(self):
        if os.path.exists(control.genre_json):
            with open(control.genre_json, 'r') as f:
                settings = json.load(f)
                return tuple(settings.get('selected_tags', []))
        return ()

    def get_season_year(self, period='current'):
        date = datetime.datetime.today()
        year = date.year
        month = date.month
        seasons = ['WINTER', 'SPRING', 'SUMMER', 'FALL']

        if self.year_type and 1916 < self.year_type <= year + 1:
            year = self.year_type

        if self.season_type > -1:
            season_id = self.season_type
        else:
            season_id = int((month - 1) / 3)

        if period == "next":
            season = seasons[(season_id + 1) % 4]
            if season == 'WINTER':
                year += 1
        elif period == "last":
            season = seasons[(season_id - 1) % 4]
            if season == 'FALL' and month <= 3:
                year -= 1
        else:
            season = seasons[season_id]

        return season, year

    @staticmethod
    def _coerce_anilist_media_format(fmt):
        """GraphQL format_in expects [MediaFormat], not a single enum string."""
        if isinstance(fmt, list):
            return fmt
        return [fmt]

    def _apply_common_list_variables(self, variables, format):
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        elif self.format_in_type:
            variables['format'] = self._coerce_anilist_media_format(self.format_in_type)
        if self.countryOfOrigin_type:
            variables['countryOfOrigin'] = self.countryOfOrigin_type
        if self.status:
            variables['status'] = self.status
        if self.genre:
            variables['includedGenres'] = self.genre
        if self.tag:
            variables['includedTags'] = self.tag

    def _fetch_page_and_process(self, variables, prefix, route_slug, page, format, filter_text=None):
        self._apply_common_list_variables(variables, format)
        data = database.get(self.get_base_res, 24, variables)
        base_url = self._plugin_page_url(prefix, route_slug)

        def peek_page(p):
            vars_p = dict(variables)
            vars_p['page'] = p
            cached = database.peek(self.get_base_res, 24, vars_p)
            if cached and cached.get('ANIME'):
                get_meta.collect_meta(cached['ANIME'])
                mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['ANIME']) if x]
            return None

        return self.process_anilist_view(data, base_url, page, peek_fn=peek_page, filter_text=filter_text)

    def _browse_season_airing(self, page, format, prefix, route_slug, period, sort, filter_text=None):
        season, year = self.get_season_year(period)
        if not season or not year:
            return []
        variables = {
            'page': page,
            'perpage': self.perpage,
            'type': 'ANIME',
            'season': season,
            'seasonYear': int(year),
            'sort': sort,
        }
        control.log(f"season browse (anilist) {route_slug}: variables={variables} format={format!r}", 'info')
        return self._fetch_page_and_process(variables, prefix, route_slug, page, format, filter_text=filter_text)

    def _ranked_media_list(self, page, format, prefix, route_slug, sort, period_mode='all_time'):
        variables = {
            'page': page,
            'perpage': self.perpage,
            'type': 'ANIME',
            'sort': sort,
        }
        if period_mode == 'last_year':
            _, year = self.get_season_year('')
            if not year:
                return []
            variables['year'] = f'{year - 1}%'
        elif period_mode == 'this_year':
            _, year = self.get_season_year('')
            if not year:
                return []
            variables['year'] = f'{year}%'
        elif period_mode == 'last_season':
            season, year = self.get_season_year('last')
            if not season or not year:
                return []
            variables['season'] = season
            variables['year'] = f'{year}%'
        elif period_mode == 'this_season':
            season, year = self.get_season_year('this')
            if not season or not year:
                return []
            variables['season'] = season
            variables['year'] = f'{year}%'
        elif period_mode != 'all_time':
            raise ValueError(period_mode)
        return self._fetch_page_and_process(variables, prefix, route_slug, page, format)

    def _browse_genre_preset(self, page, format, prefix, route_slug, genre_name, filter_text=None):
        variables = {
            'page': page,
            'perpage': self.perpage,
            'type': 'ANIME',
            'includedGenres': genre_name,
            'sort': 'POPULARITY_DESC',
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        elif self.format_in_type:
            variables['format'] = self._coerce_anilist_media_format(self.format_in_type)
        if self.countryOfOrigin_type:
            variables['countryOfOrigin'] = self.countryOfOrigin_type
        if self.status:
            variables['status'] = self.status
        data = database.get(self.get_base_res, 24, variables)
        base_url = self._plugin_page_url(prefix, route_slug)

        def peek_page(p):
            vars_p = dict(variables)
            vars_p['page'] = p
            cached = database.peek(self.get_base_res, 24, vars_p)
            if cached and cached.get('ANIME'):
                get_meta.collect_meta(cached['ANIME'])
                mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['ANIME']) if x]
            return None

        return self.process_anilist_view(data, base_url, page, peek_fn=peek_page, filter_text=filter_text)

    def get_airing_last_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_last_season', 'last', 'TRENDING_DESC', filter_text=filter_text)

    def get_airing_this_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_this_season', 'this', 'POPULARITY_DESC', filter_text=filter_text)

    def get_airing_next_season(self, page, format, prefix=None, filter_text=None):
        return self._browse_season_airing(page, format, prefix, 'airing_next_season', 'next', 'POPULARITY_DESC', filter_text=filter_text)

    def get_trending_last_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'trending_last_year', 'TRENDING_DESC', 'last_year')

    def get_trending_this_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'trending_this_year', 'TRENDING_DESC', 'this_year')

    def get_trending_last_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'trending_last_season', 'TRENDING_DESC', 'last_season')

    def get_trending_this_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'trending_this_season', 'TRENDING_DESC', 'this_season')

    def get_all_time_trending(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'all_time_trending', 'TRENDING_DESC', 'all_time')

    def get_popular_last_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'popular_last_year', 'POPULARITY_DESC', 'last_year')

    def get_popular_this_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'popular_this_year', 'POPULARITY_DESC', 'this_year')

    def get_popular_last_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'popular_last_season', 'POPULARITY_DESC', 'last_season')

    def get_popular_this_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'popular_this_season', 'POPULARITY_DESC', 'this_season')

    def get_all_time_popular(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'all_time_popular', 'POPULARITY_DESC', 'all_time')

    def get_voted_last_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'voted_last_year', 'SCORE_DESC', 'last_year')

    def get_voted_this_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'voted_this_year', 'SCORE_DESC', 'this_year')

    def get_voted_last_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'voted_last_season', 'SCORE_DESC', 'last_season')

    def get_voted_this_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'voted_this_season', 'SCORE_DESC', 'this_season')

    def get_all_time_voted(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'all_time_voted', 'SCORE_DESC', 'all_time')

    def get_favourites_last_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'favourites_last_year', 'FAVOURITES_DESC', 'last_year')

    def get_favourites_this_year(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'favourites_this_year', 'FAVOURITES_DESC', 'this_year')

    def get_favourites_last_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'favourites_last_season', 'FAVOURITES_DESC', 'last_season')

    def get_favourites_this_season(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'favourites_this_season', 'FAVOURITES_DESC', 'this_season')

    def get_all_time_favourites(self, page, format, prefix=None):
        return self._ranked_media_list(page, format, prefix, 'all_time_favourites', 'FAVOURITES_DESC', 'all_time')

    def get_top_100(self, page, format, prefix=None):
        variables = {
            'page': page,
            'perpage': self.perpage,
            'type': 'ANIME',
            'sort': 'SCORE_DESC',
        }
        return self._fetch_page_and_process(variables, prefix, 'top_100', page, format)

    def get_search(self, query, page, format, prefix=None):
        variables = {
            'page': page,
            'perpage': self.perpage,
            'search': query,
            'sort': "SEARCH_MATCH",
            'type': "ANIME"
        }

        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        elif self.format_in_type:
            variables['format'] = self._coerce_anilist_media_format(self.format_in_type)

        search = self.get_search_res(variables)
        if not search:
            search = {'ANIME': [], 'pageInfo': {'hasNextPage': False}}
        if control.getBool('search.adult'):
            variables['isAdult'] = True
            search_adult = self.get_search_res(variables)
            if search_adult and search_adult.get('ANIME'):
                adult_badge = f' - {control.colorstr("Adult", "red")}'
                for i in search_adult['ANIME']:
                    title_dict = i.get('title')
                    if isinstance(title_dict, dict):
                        if title_dict.get('english'):
                            title_dict['english'] = f'{title_dict["english"]}{adult_badge}'
                        if title_dict.get('romaji'):
                            title_dict['romaji'] = f'{title_dict["romaji"]}{adult_badge}'
                search['ANIME'] = (search.get('ANIME') or []) + search_adult['ANIME']
        base_plugin_url = f"{prefix}/{query}?page=%d" if prefix else f"search_anime/{query}?page=%d"
        return self.process_anilist_view(search, base_plugin_url, page)

    def get_recommendations(self, mal_id, page):
        variables = {
            'page': page,
            'perPage': self.perpage,
            'idMal': mal_id
        }
        recommendations = database.get(self.get_recommendations_res, 24, variables)
        return self.process_recommendations_view(recommendations, f'find_recommendations/{mal_id}?page=%d', page)

    def get_relations(self, mal_id):
        variables = {
            'idMal': mal_id
        }
        relations = database.get(self.get_relations_res, 24, variables)
        return self.process_relations_view(relations)

    def get_watch_order(self, mal_id):
        url = 'https://chiaki.site/?/tools/watch_order/id/{}'.format(mal_id)
        response = client.get(url)
        if response:
            soup = BeautifulSoup(response.text, 'html.parser')
        else:
            soup = None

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

            int_mal_ids = []
            for idmal in mal_ids:
                try:
                    int_mal_ids.append(int(idmal))
                except (TypeError, ValueError):
                    pass

            if int_mal_ids:
                try:
                    variables = {
                        'idMal_in': int_mal_ids,
                        'type': "ANIME"
                    }
                    batch_items = database.get(self.get_anilist_res_with_mal_id, 24, variables)
                    if isinstance(batch_items, list):
                        by_mal = {
                            item.get('idMal'): item
                            for item in batch_items
                            if isinstance(item, dict) and item.get('idMal') is not None
                        }
                        watch_order_list = [by_mal[mid] for mid in int_mal_ids if mid in by_mal]
                    elif isinstance(batch_items, dict):
                        watch_order_list.append(batch_items)
                except Exception as e:
                    control.log(f"AniListBrowser: watch order batch fetch failed: {e}", level='warning')

        return self.process_watch_order_view(watch_order_list)

    @staticmethod
    def _normalize_anilist_review_node(node):
        user = node.get('user') or {}
        name = user.get('name') or 'Anonymous'
        avatar = (user.get('avatar') or {}).get('large') or control.KANSO_LOGO3_PATH
        body = node.get('body') or node.get('summary') or ''
        body = re.sub(r'<br\s*/?>', '\n', body, flags=re.I)
        body = re.sub(r'<[^>]+>', '', body)
        rating = node.get('rating')
        tag_list = [str(rating)] if rating else []
        created = node.get('createdAt')
        if isinstance(created, int):
            date_short = datetime.datetime.fromtimestamp(created, datetime.timezone.utc).strftime('%Y-%m-%d')
        else:
            created_text = str(created or '')
            date_short = created_text[:10] if len(created_text) >= 10 else created_text
        score = node.get('score')
        if score is None:
            score_disp = '?'
        elif isinstance(score, int) and score > 10:
            score_disp = f'{score}/100'
        else:
            score_disp = score
        return {
            'user': {'username': name, 'images': {'jpg': {'image_url': avatar}}},
            'score': score_disp,
            'tags': tag_list,
            'date': date_short,
            'is_spoiler': False,
            'is_preliminary': False,
            'reactions': {
                'nice': 0, 'love_it': 0, 'funny': 0, 'informative': 0,
                'well_written': 0, 'creative': 0,
            },
            'review': body,
        }

    def get_media_reviews_res(self, variables):
        query = '''
        query ($idMal: Int, $page: Int, $perPage: Int) {
          Media(idMal: $idMal, type: ANIME) {
            reviews(page: $page, perPage: $perPage, sort: [ID_DESC]) {
              pageInfo {
                hasNextPage
                currentPage
              }
              edges {
                node {
                  summary
                  body
                  score
                  rating
                  createdAt
                  user {
                    name
                    avatar {
                      large
                    }
                  }
                }
              }
            }
          }
        }
        '''
        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response:
            return None
        results = response.json()
        if not results or results.get('errors'):
            return None
        return results.get('data', {}).get('Media')

    def get_media_stats_res(self, variables):
        query = '''
        query ($idMal: Int) {
          Media(idMal: $idMal, type: ANIME) {
            stats {
              statusDistribution {
                status
                amount
              }
              scoreDistribution {
                score
                amount
              }
            }
          }
        }
        '''
        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response:
            return None
        results = response.json()
        if not results or results.get('errors'):
            return None
        media = results.get('data', {}).get('Media')
        if not media:
            return None
        return media.get('stats')

    def _map_anilist_stats_to_stats_window(self, stats):
        if not stats:
            return None
        status_distribution = stats.get('statusDistribution') or []
        sums = {'watching': 0, 'completed': 0, 'on_hold': 0, 'dropped': 0, 'plan_to_watch': 0}
        status_key = {
            'CURRENT': 'watching',
            'PLANNING': 'plan_to_watch',
            'COMPLETED': 'completed',
            'DROPPED': 'dropped',
            'PAUSED': 'on_hold',
        }
        for row in status_distribution:
            st = row.get('status')
            amt = int(row.get('amount') or 0)
            key = status_key.get(st)
            if key:
                sums[key] += amt
        total = sum(sums.values())
        score_dist = stats.get('scoreDistribution') or []
        buckets = {i: {'score': i, 'votes': 0, 'percentage': 0.0} for i in range(1, 11)}
        for entry in score_dist:
            s = entry.get('score')
            if s is None:
                continue
            try:
                si = int(s)
            except (TypeError, ValueError):
                continue
            amt = int(entry.get('amount') or 0)
            if si % 10 == 0 and 10 <= si <= 100:
                bin_idx = si // 10
            elif 1 <= si <= 10:
                bin_idx = si
            else:
                bin_idx = max(1, min(10, (si + 9) // 10))
            buckets[bin_idx]['votes'] += amt
        total_score_votes = sum(buckets[i]['votes'] for i in range(1, 11))
        for i in range(1, 11):
            v = buckets[i]['votes']
            buckets[i]['percentage'] = round((v / total_score_votes) * 100, 1) if total_score_votes else 0.0
        scores_list = [buckets[i] for i in range(1, 11)]
        return {
            'watching': sums['watching'],
            'completed': sums['completed'],
            'on_hold': sums['on_hold'],
            'dropped': sums['dropped'],
            'plan_to_watch': sums['plan_to_watch'],
            'total': total,
            'scores': scores_list,
        }

    def refetch_reviews_page(self, mal_id, page):
        try:
            mid = int(mal_id)
        except (TypeError, ValueError):
            return None
        per_page = min(max(self.perpage, 1), 50)
        variables = {'idMal': mid, 'page': page, 'perPage': per_page}
        media = database.get(self.get_media_reviews_res, 24, variables)
        if not media:
            return None
        rev = media.get('reviews') or {}
        edges = rev.get('edges') or []
        nodes = [e.get('node') for e in edges if e.get('node')]
        return [self._normalize_anilist_review_node(n) for n in nodes]

    def get_reviews_page(self, mal_id, page, path, eps_watched):
        try:
            mid = int(mal_id)
        except (TypeError, ValueError):
            return None
        per_page = min(max(self.perpage, 1), 50)
        variables = {'idMal': mid, 'page': page, 'perPage': per_page}
        media = database.get(self.get_media_reviews_res, 24, variables)
        if not media:
            return None
        rev = media.get('reviews') or {}
        edges = rev.get('edges') or []
        nodes = [e.get('node') for e in edges if e.get('node')]
        reviews = [self._normalize_anilist_review_node(n) for n in nodes]
        page_info = rev.get('pageInfo') or {}
        has_next = page_info.get('hasNextPage', False)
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
            date = (review.get('date') or '')[:10]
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
        variables = {'idMal': mid}
        raw_stats = database.get(self.get_media_stats_res, 24, variables)
        if not raw_stats:
            return None
        return self._map_anilist_stats_to_stats_window(raw_stats)

    def get_anime(self, mal_id):
        variables = {
            'idMal': mal_id,
            'type': "ANIME"
        }
        anilist_res = database.get(self.get_anilist_res, 24, variables)
        if not anilist_res:
            offline = database.get_offline_anime_metadata(mal_id)
            if not offline:
                return None
            kodi_meta = self._merge_offline_metadata_into_kodi_meta(mal_id, {})
            database.update_show(mal_id, database.dumps(kodi_meta))
            return database.get_show(mal_id)
        return self.process_res(anilist_res)

    def get_base_res(self, variables):
        query = '''
        query (
            $page: Int=1,
            $perpage: Int=20,
            $type: MediaType,
            $isAdult: Boolean = false,
            $format: [MediaFormat],
            $countryOfOrigin: CountryCode,
            $season: MediaSeason,
            $seasonYear: Int,
            $includedGenres: [String],
            $includedTags: [String],
            $year: String,
            $status: MediaStatus,
            $sort: [MediaSort] = [POPULARITY_DESC, SCORE_DESC]
        ) {
            Page (page: $page, perPage: $perpage) {
                pageInfo {
                    hasNextPage
                }
                ANIME: media (
                    format_in: $format,
                    type: $type,
                    genre_in: $includedGenres,
                    tag_in: $includedTags,
                    season: $season,
                    seasonYear: $seasonYear,
                    startDate_like: $year,
                    sort: $sort,
                    status: $status,
                    isAdult: $isAdult,
                    countryOfOrigin: $countryOfOrigin
                ) {
                    id
                    idMal
                    title {
                        romaji,
                        english
                    }
                    coverImage {
                        extraLarge
                    }
                    bannerImage
                    startDate {
                        year,
                        month,
                        day
                    }
                    description
                    synonyms
                    format
                    episodes
                    status
                    genres
                    duration
                    countryOfOrigin
                    averageScore
                    stats {
                        scoreDistribution {
                            score
                            amount
                        }
                    }
                    trailer {
                        id
                        site
                    }
                    characters (
                        page: 1,
                        sort: ROLE,
                        perPage: 10,
                    ) {
                        edges {
                            node {
                                name {
                                    userPreferred
                                }
                            }
                            voiceActors (language: JAPANESE) {
                                name {
                                    userPreferred
                                }
                                image {
                                    large
                                }
                            }
                        }
                    }
                    studios {
                        edges {
                            isMain
                            node {
                                name
                            }
                        }
                    }
                }
            }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Page')

        if json_res and json_res.get('ANIME'):
            for anime in json_res['ANIME']:
                _apply_mal_picture_to_anime(anime)

        if json_res:
            return json_res

    def get_search_res(self, variables):
        query = '''
        query (
            $page: Int=1,
            $perpage: Int=20,
            $type: MediaType,
            $isAdult: Boolean = false,
            $format: [MediaFormat],
            $search: String,
            $sort: [MediaSort] = [SCORE_DESC, POPULARITY_DESC]
        ) {
            Page (page: $page, perPage: $perpage) {
                pageInfo {
                    hasNextPage
                }
                ANIME: media (
                    format_in: $format,
                    type: $type,
                    search: $search,
                    sort: $sort,
                    isAdult: $isAdult
                ) {
                    id
                    idMal
                    title {
                        romaji,
                        english
                    }
                    coverImage {
                        extraLarge
                    }
                    bannerImage
                    startDate {
                        year,
                        month,
                        day
                    }
                    description
                    synonyms
                    format
                    episodes
                    status
                    genres
                    duration
                    countryOfOrigin
                    averageScore
                    stats {
                        scoreDistribution {
                            score
                            amount
                        }
                    }
                    trailer {
                        id
                        site
                    }
                    characters (
                        page: 1,
                        sort: ROLE,
                        perPage: 10,
                    ) {
                        edges {
                            node {
                                name {
                                    userPreferred
                                }
                            }
                            voiceActors (language: JAPANESE) {
                                name {
                                    userPreferred
                                }
                                image {
                                    large
                                }
                            }
                        }
                    }
                    studios {
                        edges {
                            isMain
                            node {
                                name
                            }
                        }
                    }
                }
            }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Page')

        if json_res and json_res.get('ANIME'):
            for anime in json_res['ANIME']:
                _apply_mal_picture_to_anime(anime)

        if json_res:
            return json_res

    def get_recommendations_res(self, variables):
        query = '''
        query ($idMal: Int, $page: Int, $perpage: Int=20) {
          Media(idMal: $idMal, type: ANIME) {
            id
            recommendations(page: $page, perPage: $perpage, sort: [RATING_DESC, ID]) {
              pageInfo {
                hasNextPage
              }
              edges {
                node {
                  id
                  rating
                  mediaRecommendation {
                    id
                    idMal
                    title {
                      romaji
                      english
                    }
                    genres
                    averageScore
                    description(asHtml: false)
                    coverImage {
                      extraLarge
                    }
                    bannerImage
                    startDate {
                      year
                      month
                      day
                    }
                    format
                    episodes
                    duration
                    status
                    studios {
                      edges {
                        isMain
                        node {
                          name
                        }
                      }
                    }
                    trailer {
                        id
                        site
                    }
                    stats {
                        scoreDistribution {
                            score
                            amount
                        }
                    }
                    characters (perPage: 10) {
                      edges {
                        node {
                          name {
                            full
                            native
                            userPreferred
                          }
                        }
                        voiceActors(language: JAPANESE) {
                          id
                          name {
                            full
                            native
                            userPreferred
                          }
                          image {
                            large
                          }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Media', {}).get('recommendations')

        if json_res and json_res.get('edges'):
            for recommendation in json_res['edges']:
                anime = recommendation.get('node', {}).get('mediaRecommendation')
                if anime:
                    _apply_mal_picture_to_anime(anime)

        if json_res:
            return json_res

    def get_relations_res(self, variables):
        query = '''
        query ($idMal: Int) {
          Media(idMal: $idMal, type: ANIME) {
            relations {
              edges {
                relationType
                node {
                  id
                  idMal
                  title {
                    romaji
                    english
                  }
                  genres
                  averageScore
                  description(asHtml: false)
                  coverImage {
                    extraLarge
                  }
                  bannerImage
                  startDate {
                    year
                    month
                    day
                  }
                  format
                  episodes
                  duration
                  status
                  studios {
                    edges {
                      isMain
                      node {
                        name
                      }
                    }
                  }
                  trailer {
                    id
                    site
                  }
                  stats {
                    scoreDistribution {
                        score
                        amount
                    }
                  }
                  characters (perPage: 10) {
                    edges {
                      node {
                        name {
                          full
                          native
                          userPreferred
                        }
                      }
                      voiceActors(language: JAPANESE) {
                        id
                        name {
                          full
                          native
                          userPreferred
                        }
                        image {
                          large
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Media', {}).get('relations')

        if json_res and json_res.get('edges'):
            for relation in json_res['edges']:
                _apply_mal_picture_to_anime(relation.get('node'))

        if json_res:
            return json_res

    def get_anilist_res(self, variables):
        query = '''
        query($idMal: Int, $type: MediaType){
            Media(idMal: $idMal, type: $type) {
                id
                idMal
                title {
                    romaji,
                    english
                }
                coverImage {
                    extraLarge
                }
                bannerImage
                startDate {
                    year,
                    month,
                    day
                }
                description
                synonyms
                format
                episodes
                status
                genres
                duration
                countryOfOrigin
                averageScore
                characters (
                    page: 1,
                    sort: ROLE,
                    perPage: 10,
                ) {
                    edges {
                        node {
                            name {
                                userPreferred
                            }
                        }
                        voiceActors (language: JAPANESE) {
                            name {
                                userPreferred
                            }
                            image {
                                large
                            }
                        }
                    }
                }
                studios {
                    edges {
                        isMain
                        node {
                            name
                        }
                    }
                }
                trailer {
                    id
                    site
                }
                stats {
                    scoreDistribution {
                        score
                        amount
                    }
                }
            }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Media')

        if json_res:
            return json_res

    def get_anilist_res_with_mal_id(self, variables):
        if isinstance(variables, dict) and 'idMal_in' in variables:
            query = '''
            query($page: Int=1, $idMal_in: [Int], $type: MediaType) {
                Page(page: $page, perPage: 50) {
                    pageInfo {
                        hasNextPage
                    }
                    media(idMal_in: $idMal_in, type: $type) {
                        id
                        idMal
                        title {
                            userPreferred,
                            romaji,
                            english
                        }
                        coverImage {
                            extraLarge
                        }
                        bannerImage
                        startDate {
                            year,
                            month,
                            day
                        }
                        description
                        synonyms
                        format
                        episodes
                        status
                        genres
                        duration
                        countryOfOrigin
                        averageScore
                        stats {
                            scoreDistribution {
                                score
                                amount
                            }
                        }
                        characters (
                            page: 1,
                            sort: ROLE,
                            perPage: 10,
                        ) {
                            edges {
                                node {
                                    name {
                                        userPreferred
                                    }
                                }
                                voiceActors (language: JAPANESE) {
                                    name {
                                        userPreferred
                                    }
                                    image {
                                        large
                                    }
                                }
                            }
                        }
                        studios {
                            edges {
                                isMain
                                node {
                                    name
                                }
                            }
                        }
                    }
                }
            }
            '''
            all_media = []
            page_num = 1
            while True:
                page_vars = dict(variables)
                page_vars['page'] = page_num
                response = client.post(self._BASE_URL, json_data={'query': query, 'variables': page_vars})
                if not response or not response.text:
                    break
                try:
                    results = response.json()
                except Exception:
                    break
                if not results or "errors" in results:
                    break
                page_data = ((results.get('data') or {}).get('Page')) or {}
                media = page_data.get('media') or []
                for anime in media:
                    _apply_mal_picture_to_anime(anime)
                all_media.extend(media)
                if not (page_data.get('pageInfo') or {}).get('hasNextPage'):
                    break
                page_num += 1
            return all_media

        query = '''
        query($idMal: Int, $type: MediaType){Media(idMal: $idMal, type: $type) {
            id
            idMal
            title {
                userPreferred,
                romaji,
                english
            }
            coverImage {
                extraLarge
            }
            bannerImage
            startDate {
                year,
                month,
                day
            }
            description
            synonyms
            format
            episodes
            status
            genres
            duration
            countryOfOrigin
            averageScore
            stats {
                scoreDistribution {
                    score
                    amount
                }
            }
            characters (
                page: 1,
                sort: ROLE,
                perPage: 10,
            ) {
                edges {
                    node {
                        name {
                            userPreferred
                        }
                    }
                    voiceActors (language: JAPANESE) {
                        name {
                            userPreferred
                        }
                        image {
                            large
                        }
                    }
                }
            }
            studios {
                edges {
                    isMain
                    node {
                        name
                    }
                }
            }
            }
        }
        '''
        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not response.text:
            return None
        try:
            results = response.json()
        except Exception:
            return None

        if not results or "errors" in results.keys():
            return None

        json_res = results.get('data', {}).get('Media')

        if json_res:
            return json_res

    def process_anilist_view(self, json_res, base_plugin_url, page, peek_fn=None, filter_text=None):
        if not json_res or not json_res.get('ANIME'):
            return []
        has_next = json_res.get('pageInfo', {}).get('hasNextPage', False)
        get_meta.collect_meta(json_res['ANIME'])
        mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
        all_results = [x for x in map(mapfunc, json_res['ANIME']) if x]
        return self.process_multipage_view(
            all_results,
            has_next,
            base_plugin_url,
            page,
            peek_fn=peek_fn,
            filter_text=filter_text
        )

    def process_recommendations_view(self, json_res, base_plugin_url, page):
        if not json_res or not json_res.get('edges'):
            return []
        has_next = json_res.get('pageInfo', {}).get('hasNextPage', False)
        res = [edge['node']['mediaRecommendation'] for edge in json_res['edges'] if edge['node'].get('mediaRecommendation')]
        get_meta.collect_meta(res)
        mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
        all_results = [x for x in map(mapfunc, res) if x]
        all_results += self.handle_paging(has_next, base_plugin_url, page)
        return all_results

    def process_relations_view(self, json_res):
        if not json_res or not json_res.get('edges'):
            return []
        res = []
        for edge in json_res['edges']:
            if edge['relationType'] != 'ADAPTATION':
                tnode = edge['node']
                tnode['relationType'] = edge['relationType']
                res.append(tnode)
        get_meta.collect_meta(res)
        mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
        return [x for x in map(mapfunc, res) if x]

    def process_watch_order_view(self, json_res):
        res = json_res or []
        get_meta.collect_meta(res)
        mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
        return [x for x in map(mapfunc, res) if x]

    def process_res(self, res):
        if not res:
            return None
        self.database_update_show(res)
        get_meta.collect_meta([res])
        return database.get_show(res.get('idMal'))

    @div_flavor
    def base_anilist_view(self, res, completed=None, mal_dub=None):
        if not completed:
            completed = {}
        anilist_id = res['id']
        mal_id = res.get('idMal')

        if not mal_id:
            return

        if not database.get_show(mal_id):
            self.database_update_show(res)

        show_meta = database.get_show_meta(mal_id)
        kodi_meta = database.loads(show_meta.get('art')) if show_meta else {}

        title_dict = res.get('title') or {}
        title = title_dict.get(self.title_lang) or title_dict.get('romaji') or title_dict.get('english') or ''

        if res.get('relationType'):
            title += ' [I]%s[/I]' % control.colorstr(res['relationType'], 'limegreen')

        if desc := res.get('description'):
            desc = desc.replace('<i>', '[I]').replace('</i>', '[/I]')
            desc = desc.replace('<b>', '[B]').replace('</b>', '[/B]')
            desc = desc.replace('<br>', '[CR]')
            desc = desc.replace('\n', '')

        country_code = res.get('countryOfOrigin')
        info = {
            'UniqueIDs': {
                'anilist_id': str(anilist_id),
                'mal_id': str(mal_id),
                **(database.get_unique_ids(anilist_id, 'anilist_id') or {}),
                **(database.get_unique_ids(mal_id, 'mal_id') or {})
            },
            'genre': [g for g in (res.get('genres') or []) if g],
            'title': title,
            'plot': desc,
            'status': res.get('status'),
            'mediatype': 'tvshow',
            'country': [country_code] if country_code else []
        }

        if completed.get(str(mal_id)):
            info['playcount'] = 1

        try:
            start_date = res.get('startDate')
            if start_date and start_date.get('year'):
                info['year'] = start_date.get('year')
            info['premiered'] = '{}-{:02}-{:02}'.format(start_date['year'], start_date['month'], start_date['day'])
        except (TypeError, KeyError):
            pass

        try:
            cast = []
            for i, x in enumerate((res.get('characters') or {}).get('edges') or []):
                role = x['node']['name']['userPreferred']
                actor = x['voiceActors'][0]['name']['userPreferred']
                actor_hs = x['voiceActors'][0]['image']['large']
                cast.append({'name': actor, 'role': role, 'thumbnail': actor_hs, 'index': i})
            info['cast'] = cast
        except (IndexError, KeyError, TypeError):
            pass

        edges = (res.get('studios') or {}).get('edges') or []
        main_studios = [
            x['node']['name'] for x in edges
            if x and x.get('isMain') and x.get('node') and x['node'].get('name')
        ]
        info['studio'] = main_studios if main_studios else [
            x['node']['name'] for x in edges
            if x and x.get('node') and x['node'].get('name')
        ]

        try:
            info['rating'] = {'score': res.get('averageScore') / 10.0}
            if res.get('stats') and res['stats'].get('scoreDistribution'):
                total_votes = sum([score['amount'] for score in res['stats']['scoreDistribution']])
                info['rating']['votes'] = total_votes
        except TypeError:
            pass

        if res.get('episodes'):
            info['episodes'] = res['episodes']

        info['duration'] = control.safe_call(lambda: res['duration'] * 60)

        try:
            trailer = res.get('trailer') or {}
            trailer_id = trailer.get('id')
            if trailer_id:
                if trailer.get('site') == 'youtube':
                    info['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={trailer_id}"
                else:
                    info['trailer'] = f"plugin://plugin.video.dailymotion_com/?url={trailer_id}&mode=playVideo"
        except (KeyError, TypeError, AttributeError):
            pass

        dub = True if mal_dub and mal_dub.get(str(mal_id)) else False

        cover_img = res.get('coverImage') or {}
        image = cover_img.get('extraLarge') or cover_img.get('large') or ''
        base = {
            "name": title,
            "url": f'animes/{mal_id}/',
            "image": image,
            "poster": image,
            'fanart': kodi_meta['fanart'] if kodi_meta.get('fanart') else image,
            "info": info
        }

        # Pull all artwork from kodi_meta (already respects settings and is pre-selected)
        if kodi_meta.get('banner'):
            base['banner'] = kodi_meta['banner']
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
        mal_id = res.get('idMal')

        if not mal_id:
            return

        start_date = control.safe_call(lambda: '{}-{:02}-{:02}'.format(res['startDate']['year'], res['startDate']['month'], res['startDate']['day']))

        duration = control.safe_call(lambda: res['duration'] * 60, default=0)

        title_dict = res.get('title') or {}
        title_userPreferred = title_dict.get(self.title_lang) or title_dict.get('romaji') or title_dict.get('english') or ''

        name = title_dict.get('romaji')
        ename = title_dict.get('english')
        if name and ename:
            titles = f"({name})|({ename})"
        elif name:
            titles = f"({name})"
        elif ename:
            titles = f"({ename})"
        else:
            titles = ''

        if desc := res.get('description'):
            desc = desc.replace('<i>', '[I]').replace('</i>', '[/I]')
            desc = desc.replace('<b>', '[B]').replace('</b>', '[/B]')
            desc = desc.replace('<br>', '[CR]')
            desc = desc.replace('\n', '')

        cover_img = res.get('coverImage') or {}
        country_code = res.get('countryOfOrigin')
        kodi_meta = {
            'name': name,
            'ename': ename,
            'title_userPreferred': title_userPreferred,
            'start_date': start_date,
            'query': titles,
            'episodes': res.get('episodes'),
            'poster': cover_img.get('extraLarge') or cover_img.get('large') or '',
            'status': res.get('status'),
            'format': res.get('format', ''),
            'plot': desc,
            'duration': duration,
            'genre': [g for g in (res.get('genres') or []) if g],
            'country': [country_code] if country_code else [],
        }

        try:
            start_date = res.get('startDate')
            if start_date and start_date.get('year'):
                kodi_meta['year'] = start_date.get('year')
            kodi_meta['premiered'] = '{}-{:02}-{:02}'.format(start_date['year'], start_date['month'], start_date['day'])
        except (TypeError, KeyError):
            pass

        try:
            cast = []
            for i, x in enumerate((res.get('characters') or {}).get('edges') or []):
                role = x['node']['name']['userPreferred']
                actor = x['voiceActors'][0]['name']['userPreferred']
                actor_hs = x['voiceActors'][0]['image']['large']
                cast.append({'name': actor, 'role': role, 'thumbnail': actor_hs, 'index': i})
            kodi_meta['cast'] = cast
        except (IndexError, KeyError, TypeError):
            pass

        edges = (res.get('studios') or {}).get('edges') or []
        main_studios = [
            x['node']['name'] for x in edges
            if x and x.get('isMain') and x.get('node') and x['node'].get('name')
        ]
        kodi_meta['studio'] = main_studios if main_studios else [
            x['node']['name'] for x in edges
            if x and x.get('node') and x['node'].get('name')
        ]

        try:
            kodi_meta['rating'] = {'score': res.get('averageScore') / 10.0}
            if res.get('stats') and res['stats'].get('scoreDistribution'):
                total_votes = sum([score['amount'] for score in res['stats']['scoreDistribution']])
                kodi_meta['rating']['votes'] = total_votes
        except TypeError:
            pass

        try:
            trailer = res.get('trailer') or {}
            trailer_id = trailer.get('id')
            if trailer_id:
                if trailer.get('site') == 'youtube':
                    kodi_meta['trailer'] = f"plugin://plugin.video.youtube/play/?video_id={trailer_id}"
                else:
                    kodi_meta['trailer'] = f"plugin://plugin.video.dailymotion_com/?url={trailer_id}&mode=playVideo"
        except (KeyError, TypeError, AttributeError):
            pass

        kodi_meta = self._merge_offline_metadata_into_kodi_meta(mal_id, kodi_meta)
        database.update_show(mal_id, database.dumps(kodi_meta))

    def get_genres(self, page, format):
        query = '''
        query {
            genres: GenreCollection,
            tags: MediaTagCollection {
                name
                isAdult
            }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query})
        if not response:
            return []
        results = response.json()
        res_data = (results or {}).get('data') or {}
        if not res_data or not res_data.get('genres'):
            # genres_list = ['Action', 'Adventure', 'Comedy', 'Drama', 'Ecchi', 'Fantasy', 'Hentai', "Horror", 'Mahou Shoujo', 'Mecha', 'Music', 'Mystery', 'Psychological', 'Romance', 'Sci-Fi', 'Slice of Life', 'Sports', 'Supernatural', 'Thriller']
            genres_list = ['error']
        else:
            genres_list = res_data['genres']
        # if 'Hentai' in genres_list:
        #     genres_list.remove('Hentai')
        tags_list = control.safe_call(lambda: [x['name'] for x in (res_data.get('tags') or []) if not x['isAdult']], default=[])
        multiselect = control.multiselect_dialog(control.lang(30040), genres_list + tags_list, preselect=[])
        if not multiselect:
            return []
        genre_display_list = []
        tag_display_list = []
        for selection in multiselect:
            if selection < len(genres_list):
                genre_display_list.append(genres_list[selection])
            else:
                tag_display_list.append(tags_list[selection - len(genres_list)])
        return self.genres_payload(genre_display_list, tag_display_list, page, format)

    def genres_payload(self, genre_list, tag_list, page, format, prefix=None):
        query = '''
        query (
            $page: Int=1,
            $perpage: Int=20,
            $type: MediaType,
            $isAdult: Boolean = false,
            $format: [MediaFormat],
            $countryOfOrigin: CountryCode,
            $season: MediaSeason,
            $status: MediaStatus,
            $genre_in: [String],
            $tag_in: [String],
            $sort: [MediaSort] = [POPULARITY_DESC]
        ) {
            Page (page: $page, perPage: $perpage) {
                pageInfo {
                    hasNextPage
                }
                ANIME: media (
                    format_in: $format,
                    type: $type,
                    genre_in: $genre_in,
                    tag_in: $tag_in,
                    season: $season,
                    status: $status,
                    isAdult: $isAdult,
                    countryOfOrigin: $countryOfOrigin,
                    sort: $sort
                ) {
                    id
                    idMal
                    title {
                        romaji,
                        english
                    }
                    coverImage {
                        extraLarge
                    }
                    bannerImage
                    startDate {
                        year,
                        month,
                        day
                    }
                    description
                    synonyms
                    format
                    episodes
                    status
                    genres
                    duration
                    isAdult
                    countryOfOrigin
                    averageScore
                    stats {
                        scoreDistribution {
                            score
                            amount
                        }
                    }
                    trailer {
                        id
                        site
                    }
                    characters (
                        page: 1,
                        sort: ROLE,
                        perPage: 10,
                    ) {
                        edges {
                            node {
                                name {
                                    userPreferred
                                }
                            }
                            voiceActors (language: JAPANESE) {
                                name {
                                    userPreferred
                                }
                                image {
                                    large
                                }
                            }
                        }
                    }
                    studios {
                        edges {
                            isMain
                            node {
                                name
                            }
                        }
                    }
                }
            }
        }
        '''

        if not isinstance(genre_list, list):
            genre_list = ast.literal_eval(genre_list)
        if not isinstance(tag_list, list):
            tag_list = ast.literal_eval(tag_list)

        variables = {
            'page': page,
            'perPage': self.perpage,
            'type': "ANIME",
            'genre_in': genre_list if genre_list else None,
            'tag_in': tag_list if tag_list else None,
            'isAdult': 'Hentai' in genre_list,
            'sort': "POPULARITY_DESC"
        }

        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        elif self.format_in_type:
            variables['format'] = self._coerce_anilist_media_format(self.format_in_type)

        if self.countryOfOrigin_type:
            variables['countryOfOrigin'] = self.countryOfOrigin_type

        if self.status:
            variables['status'] = self.status

        try:
            from resources.lib import Main
            prefix = Main.plugin_url.split('/', 1)[0]
            base_plugin_url = f"{prefix}/{genre_list}/{tag_list}?page=%d"
        except Exception:
            base_plugin_url = f"genres/{genre_list}/{tag_list}?page=%d"

        return self.process_genre_view(query, variables, base_plugin_url, page)

    def process_genre_view(self, query, variables, base_plugin_url, page):
        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response:
            return []
        results = response.json()
        res_data = (results or {}).get('data') or {}
        page_data = res_data.get('Page') or {}
        anime_res = page_data.get('ANIME') or []
        hasNextPage = (page_data.get('pageInfo') or {}).get('hasNextPage', False)

        genre_filter = variables.get('genre_in')
        if genre_filter and isinstance(genre_filter, (list, tuple)) and len(genre_filter) > 1:
            genre_set = set(genre_filter)
            anime_res = [a for a in anime_res if genre_set.issubset(set(a.get('genres', [])))]

        for anime in anime_res:
            _apply_mal_picture_to_anime(anime)

        mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
        get_meta.collect_meta(anime_res)
        all_results = list(map(mapfunc, anime_res))
        all_results += self.handle_paging(hasNextPage, base_plugin_url, page)
        return all_results

    def update_genre_settings(self):
        query = '''
        query {
            genres: GenreCollection,
            tags: MediaTagCollection {
                name
                isAdult
            }
        }
        '''

        response = client.post(self._BASE_URL, json_data={'query': query})
        results = response.json() if response and getattr(response, 'ok', False) else None
        data = results.get('data') if isinstance(results, dict) else None
        if not data or not data.get('genres'):
            genres_list = ['Action', 'Adventure', 'Comedy', 'Drama', 'Ecchi', 'Fantasy', 'Hentai', "Horror", 'Mahou Shoujo', 'Mecha', 'Music', 'Mystery', 'Psychological', 'Romance', 'Sci-Fi', 'Slice of Life', 'Sports', 'Supernatural', 'Thriller']
        else:
            genres_list = data['genres']

        tags_list = control.safe_call(lambda: [x['name'] for x in data.get('tags', []) if not x.get('isAdult')], default=[]) if data else []

        multiselect = control.multiselect_dialog(control.lang(30040), genres_list + tags_list, preselect=[])
        if not multiselect:
            return [], [], []

        selected_genres_anilist = []
        selected_tags = []
        selected_genres_mal = []

        for selection in multiselect:
            if selection < len(genres_list):
                selected_genre = genres_list[selection]
                selected_genres_anilist.append(selected_genre)
            else:
                selected_tag = tags_list[selection - len(genres_list)]
                selected_tags.append(selected_tag)

        return selected_genres_mal, selected_genres_anilist, selected_tags

    # ── Meta API Discovery & Live Year/Season Browsing ─────────────────────

    def get_discover_res(self, variables):
        """Extended AniList Page.media query supporting source, score, popularity & episode bounds."""
        query = '''
        query (
            $page: Int=1,
            $perpage: Int=20,
            $type: MediaType=ANIME,
            $isAdult: Boolean=false,
            $format: [MediaFormat],
            $countryOfOrigin: CountryCode,
            $season: MediaSeason,
            $seasonYear: Int,
            $includedGenres: [String],
            $includedTags: [String],
            $source_in: [MediaSource],
            $year: String,
            $status: MediaStatus,
            $averageScore_greater: Int,
            $popularity_greater: Int,
            $popularity_lesser: Int,
            $episodes_greater: Int,
            $episodes_lesser: Int,
            $sort: [MediaSort]=[POPULARITY_DESC, SCORE_DESC]
        ) {
            Page(page: $page, perPage: $perpage) {
                pageInfo {
                    hasNextPage
                }
                ANIME: media(
                    format_in: $format,
                    type: $type,
                    genre_in: $includedGenres,
                    tag_in: $includedTags,
                    source_in: $source_in,
                    season: $season,
                    seasonYear: $seasonYear,
                    startDate_like: $year,
                    sort: $sort,
                    status: $status,
                    isAdult: $isAdult,
                    countryOfOrigin: $countryOfOrigin,
                    averageScore_greater: $averageScore_greater,
                    popularity_greater: $popularity_greater,
                    popularity_lesser: $popularity_lesser,
                    episodes_greater: $episodes_greater,
                    episodes_lesser: $episodes_lesser
                ) {
                    id
                    idMal
                    title {
                        romaji
                        english
                    }
                    coverImage {
                        extraLarge
                    }
                    bannerImage
                    startDate {
                        year
                        month
                        day
                    }
                    description
                    synonyms
                    format
                    episodes
                    status
                    genres
                    duration
                    countryOfOrigin
                    averageScore
                    stats {
                        scoreDistribution {
                            score
                            amount
                        }
                    }
                    trailer {
                        id
                        site
                    }
                    characters(page: 1, sort: ROLE, perPage: 10) {
                        edges {
                            node {
                                name {
                                    userPreferred
                                }
                            }
                            voiceActors(language: JAPANESE) {
                                name {
                                    userPreferred
                                }
                                image {
                                    large
                                }
                            }
                        }
                    }
                    studios {
                        edges {
                            isMain
                            node {
                                name
                            }
                        }
                    }
                }
            }
        }
        '''
        response = client.post(self._BASE_URL, json_data={'query': query, 'variables': variables})
        if not response or not getattr(response, 'text', ''):
            return None
        try:
            results = response.json()
        except Exception:
            return None
        if not isinstance(results, dict) or 'errors' in results:
            return None
        json_res = (results.get('data') or {}).get('Page')
        if json_res and json_res.get('ANIME'):
            for anime in json_res['ANIME']:
                _apply_mal_picture_to_anime(anime)
        return json_res

    def _browse_discover_variables(self, variables, page, base_url, cache_hours=12, filter_text=None):
        if not control.getBool('search.adult'):
            variables['isAdult'] = False
        data = database.get(self.get_discover_res, cache_hours, variables)
        if not isinstance(data, dict) or not data.get('ANIME'):
            return []

        def peek_page(p):
            vars_p = dict(variables)
            vars_p['page'] = p
            cached = database.peek(self.get_discover_res, cache_hours, vars_p)
            if cached and cached.get('ANIME'):
                get_meta.collect_meta(cached['ANIME'])
                mapfunc = partial(self.base_anilist_view, completed=self.open_completed())
                return [x for x in map(mapfunc, cached['ANIME']) if x]
            return None

        return self.process_anilist_view(data, base_url, int(page), peek_fn=peek_page, filter_text=filter_text)

    def get_seasons_catalog(self):
        """Return descending year/season catalog (dynamic + offline mappings.db floor)."""
        current_year = datetime.date.today().year
        all_seasons = ['winter', 'spring', 'summer', 'fall']
        years = {yr: {'year': yr, 'seasons': list(all_seasons)} for yr in range(current_year + 1, 1959, -1)}
        try:
            for row in database.get_mapping_years(limit=120) or []:
                yr = int(row['year'])
                if yr not in years:
                    years[yr] = {'year': yr, 'seasons': list(all_seasons)}
        except Exception:
            pass
        return sorted(years.values(), key=lambda r: r['year'], reverse=True)

    def get_year_season_browse(self, year, season='ALL', page=1, format=None, sort='popular', prefix=None, filter_text=None):
        """Browse anime by release year and optional season via AniList GraphQL."""
        from resources.lib.ui import discover_catalog
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
            'sort': discover_catalog.normalize_anilist_sort(sort),
        }
        season_clean = str(season or 'ALL').strip().upper()
        if season_clean and season_clean != 'ALL':
            variables['season'] = season_clean
            variables['seasonYear'] = int(year)
        else:
            variables['year'] = f"{int(year)}%"
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        base_url = prefix or f"browse_year/{int(year)}/{season_clean}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_collection(self, slug, page=1, format=None, prefix=None, filter_text=None):
        """Browse Live Pulse & Curated Collections via AniList GraphQL (with Tenrai bridge where needed)."""
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        cache_hours = 12
        if slug == 'airing_top':
            variables.update({'status': 'RELEASING', 'sort': ['SCORE_DESC', 'POPULARITY_DESC']})
            cache_hours = 6
        elif slug == 'upcoming':
            variables.update({'status': 'NOT_YET_RELEASED', 'sort': ['POPULARITY_DESC']})
        elif slug == 'growing':
            variables.update({'status': 'RELEASING', 'sort': ['TRENDING_DESC', 'POPULARITY_DESC']})
            cache_hours = 6
        elif slug == 'rising':
            variables.update({'sort': ['UPDATED_AT_DESC', 'SCORE_DESC'], 'averageScore_greater': 70})
            cache_hours = 6
        elif slug == 'completed_classics':
            variables.update({'status': 'FINISHED', 'averageScore_greater': 79, 'sort': ['SCORE_DESC', 'POPULARITY_DESC']})
            cache_hours = 24
        elif slug == 'hidden_gems':
            variables.update({
                'averageScore_greater': 78,
                'popularity_lesser': 80000,
                'popularity_greater': 3000,
                'sort': ['SCORE_DESC', 'POPULARITY_DESC'],
            })
            cache_hours = 24
        elif slug == 'short_binge':
            variables.update({
                'status': 'FINISHED',
                'episodes_lesser': 14,
                'episodes_greater': 3,
                'averageScore_greater': 75,
                'sort': ['SCORE_DESC', 'POPULARITY_DESC'],
            })
            cache_hours = 24
        elif slug in ('award_winning', 'english_dub'):
            from resources.lib.KansoBrowser import KansoBrowser
            from resources.lib.ui import discover_catalog
            mal_fmt = discover_catalog.resolve_api_format(format, is_anilist=False) if format else None
            return KansoBrowser().get_discover_collection(slug, page=page, format=mal_fmt, prefix=prefix, filter_text=filter_text)
        else:
            return []
        base_url = prefix or f"discover_collection/{slug}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=cache_hours, filter_text=filter_text)

    def get_discover_by_demographic(self, slug, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by AniList Demographic tag (Shounen/Seinen/Shoujo/Josei/Kids)."""
        from resources.lib.ui import discover_catalog
        spec = discover_catalog.DEMOGRAPHICS_BY_SLUG.get(str(slug or '').lower())
        if not spec:
            return []
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
            'includedTags': [spec[3]],
            'sort': discover_catalog.normalize_anilist_sort(sort),
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        base_url = prefix or f"discover_demographic/{slug}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_by_theme(self, theme_key, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by curated theme slug or exact AniList tag name."""
        from resources.lib.ui import discover_catalog
        key_str = str(theme_key or '').strip()
        spec = discover_catalog.THEMES_BY_SLUG.get(key_str.lower())
        tag_name = spec[3] if spec else key_str
        if not tag_name:
            return []
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
            'includedTags': [tag_name],
            'sort': discover_catalog.normalize_anilist_sort(sort),
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        base_url = prefix or f"discover_theme/{key_str}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_all_themes(self):
        """Return non-adult AniList MediaTagCollection entries [{'key': name, 'name': name, 'count': 0}]."""
        def _fetch_tags():
            query = 'query { tags: MediaTagCollection { name category isAdult } }'
            resp = client.post(self._BASE_URL, json_data={'query': query})
            if not resp or not getattr(resp, 'text', ''):
                return None
            try:
                return resp.json()
            except Exception:
                return None

        res = database.get(_fetch_tags, 24)
        tags = ((res or {}).get('data') or {}).get('tags') or []
        allow_adult = control.getBool('search.adult')
        out = []
        for t in tags:
            if not isinstance(t, dict) or not t.get('name'):
                continue
            if t.get('isAdult') and not allow_adult:
                continue
            cat = str(t.get('category') or '').strip()
            out.append({
                'key': str(t['name']),
                'name': f"{t['name']} ({cat})" if cat else str(t['name']),
                'count': 0,
            })
        return sorted(out, key=lambda x: x['name'].lower())

    def get_discover_by_source(self, slug, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by AniList MediaSource enum (ORIGINAL, MANGA, LIGHT_NOVEL, etc.)."""
        from resources.lib.ui import discover_catalog
        spec = discover_catalog.SOURCES_BY_SLUG.get(str(slug or '').lower())
        if not spec:
            return []
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
            'source_in': [spec[3]],
            'sort': discover_catalog.normalize_anilist_sort(sort),
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        base_url = prefix or f"discover_source/{slug}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_discover_by_origin(self, country_code, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime by CountryCode (JP, CN, KR) via AniList GraphQL."""
        from resources.lib.ui import discover_catalog
        code = str(country_code or '').strip().upper()
        if code not in discover_catalog.ORIGINS_BY_CODE:
            return []
        variables = {
            'page': int(page),
            'perpage': self.perpage,
            'type': 'ANIME',
            'countryOfOrigin': code,
            'sort': discover_catalog.normalize_anilist_sort(sort),
        }
        if format:
            variables['format'] = self._coerce_anilist_media_format(format)
        base_url = prefix or f"discover_origin/{code}"
        return self._browse_discover_variables(variables, page, base_url, cache_hours=24, filter_text=filter_text)

    def get_studios_list(self, page=1, query=None):
        """Return (studios, has_next) from AniList Page.studios sorted by favourites."""
        def _fetch_studios(p, q):
            gql = '''
            query ($page: Int, $perpage: Int, $search: String) {
                Page(page: $page, perPage: $perpage) {
                    pageInfo { hasNextPage }
                    studios(sort: FAVOURITES_DESC, search: $search) {
                        id
                        name
                        isAnimationStudio
                        favourites
                    }
                }
            }
            '''
            variables = {'page': int(p), 'perpage': 30}
            if q:
                variables['search'] = str(q).strip()
            resp = client.post(self._BASE_URL, json_data={'query': gql, 'variables': variables})
            if not resp or not getattr(resp, 'text', ''):
                return None
            try:
                return resp.json()
            except Exception:
                return None

        res = database.get(_fetch_studios, 24, int(page), query or '')
        page_data = ((res or {}).get('data') or {}).get('Page') or {}
        raw_studios = page_data.get('studios') or []
        studios = []
        for s in raw_studios:
            if not isinstance(s, dict) or not s.get('id'):
                continue
            if not query and s.get('isAnimationStudio') is False:
                continue
            studios.append({
                'id': str(s['id']),
                'name': str(s.get('name') or f"Studio #{s['id']}"),
                'favorites': int(s.get('favourites') or 0),
                'count': 0,
            })
        has_next = bool((page_data.get('pageInfo') or {}).get('hasNextPage'))
        return studios, has_next

    def get_by_studio(self, studio_id, page=1, format=None, sort='score', prefix=None, filter_text=None):
        """Browse anime produced by an AniList Studio ID."""
        from resources.lib.ui import discover_catalog
        al_sort = discover_catalog.normalize_anilist_sort(sort)

        def _fetch_studio_media(sid, p, pp, sort_list):
            gql = '''
            query ($id: Int, $page: Int, $perpage: Int, $sort: [MediaSort]) {
                Studio(id: $id) {
                    name
                    media(page: $page, perPage: $perpage, sort: $sort, isMain: true) {
                        pageInfo { hasNextPage }
                        ANIME: nodes {
                            id
                            idMal
                            type
                            isAdult
                            title { romaji english }
                            coverImage { extraLarge }
                            bannerImage
                            startDate { year month day }
                            description
                            synonyms
                            format
                            episodes
                            status
                            genres
                            duration
                            countryOfOrigin
                            averageScore
                            trailer { id site }
                            studios { edges { isMain node { name } } }
                        }
                    }
                }
            }
            '''
            resp = client.post(
                self._BASE_URL,
                json_data={'query': gql, 'variables': {'id': int(sid), 'page': int(p), 'perpage': int(pp), 'sort': sort_list}},
            )
            if not resp or not getattr(resp, 'text', ''):
                return None
            try:
                return resp.json()
            except Exception:
                return None

        try:
            sid_int = int(studio_id)
        except (TypeError, ValueError):
            return []
        res = database.get(_fetch_studio_media, 24, sid_int, int(page), self.perpage, al_sort)
        media_block = (((res or {}).get('data') or {}).get('Studio') or {}).get('media')
        if not isinstance(media_block, dict) or not media_block.get('ANIME'):
            return []
        allow_adult = control.getBool('search.adult')
        filtered = []
        for anime in media_block['ANIME']:
            if not isinstance(anime, dict):
                continue
            if anime.get('type') and anime.get('type') != 'ANIME':
                continue
            if anime.get('isAdult') and not allow_adult:
                continue
            if format and anime.get('format') != format:
                continue
            _apply_mal_picture_to_anime(anime)
            filtered.append(anime)
        block_clean = {'pageInfo': media_block.get('pageInfo') or {}, 'ANIME': filtered}
        base_url = prefix or f"discover_studio/{studio_id}"
        return self.process_anilist_view(block_clean, base_url, int(page), filter_text=filter_text)

    def get_weekly_schedule(self, day, page=1, prefix=None):
        """Browse weekly broadcast schedule (bridged via KansoBrowser / Tenrai)."""
        from resources.lib.KansoBrowser import KansoBrowser
        return KansoBrowser().get_weekly_schedule(day, page=page, prefix=prefix)

    def get_community_recommendations(self, page=1, prefix=None):
        """Browse top community recommendations via AniList Page.recommendations."""
        def _fetch_recs(p, pp):
            gql = '''
            query ($page: Int, $perpage: Int) {
                Page(page: $page, perPage: $perpage) {
                    pageInfo { hasNextPage }
                    recommendations(sort: RATING_DESC) {
                        rating
                        mediaRecommendation {
                            id
                            idMal
                            type
                            isAdult
                            title { romaji english }
                            coverImage { extraLarge }
                            bannerImage
                            startDate { year month day }
                            description
                            synonyms
                            format
                            episodes
                            status
                            genres
                            duration
                            countryOfOrigin
                            averageScore
                            trailer { id site }
                            studios { edges { isMain node { name } } }
                        }
                    }
                }
            }
            '''
            resp = client.post(self._BASE_URL, json_data={'query': gql, 'variables': {'page': int(p), 'perpage': int(pp)}})
            if not resp or not getattr(resp, 'text', ''):
                return None
            try:
                return resp.json()
            except Exception:
                return None

        res = database.get(_fetch_recs, 6, int(page), self.perpage)
        page_data = ((res or {}).get('data') or {}).get('Page') or {}
        recs = page_data.get('recommendations') or []
        allow_adult = control.getBool('search.adult')
        seen = set()
        animes = []
        for r in recs:
            m = (r or {}).get('mediaRecommendation')
            if not isinstance(m, dict) or not m.get('idMal'):
                continue
            if m.get('type') and m.get('type') != 'ANIME':
                continue
            if m.get('isAdult') and not allow_adult:
                continue
            mid = m['idMal']
            if mid in seen:
                continue
            seen.add(mid)
            _apply_mal_picture_to_anime(m)
            animes.append(m)
        block = {'pageInfo': page_data.get('pageInfo') or {}, 'ANIME': animes}
        base_url = prefix or 'discover_community_recs'
        return self.process_anilist_view(block, base_url, int(page))

    def get_random_anime(self):
        """Pick a random high-rated anime from AniList."""
        rand_page = random.randint(1, 40)
        variables = {
            'page': rand_page,
            'perpage': 10,
            'type': 'ANIME',
            'sort': ['SCORE_DESC', 'POPULARITY_DESC'],
        }
        if not control.getBool('search.adult'):
            variables['isAdult'] = False
        res = self.get_discover_res(variables)
        animes = [a for a in ((res or {}).get('ANIME') or []) if isinstance(a, dict) and a.get('idMal')]
        if not animes:
            return None
        pick = random.choice(animes)
        mal_id = int(pick['idMal'])
        self.process_res(pick)
        titles = pick.get('title') or {}
        title = titles.get(self.title_lang) or titles.get('romaji') or titles.get('english') or f"Anime #{mal_id}"
        return {
            'mal_id': mal_id,
            'title': title,
            'episodes': pick.get('episodes'),
            'type': pick.get('format') or '',
        }


BrowserBase.attach_genre_methods(AniListBrowser, _ANILIST_GENRE_PRESETS)
