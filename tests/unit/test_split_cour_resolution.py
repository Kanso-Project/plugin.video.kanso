# -*- coding: utf-8 -*-
"""Regression tests for split-cour / Part 2 torrent scraping, Debrid matching, and native subtitles.

Models real-world split-cour franchises such as *Dead Mount Death Play Part 2* (MAL 54743),
where MAL/AniDB tracks Episodes 1-12 while TVDB/TMDB/IMDb/fansubs track Season 1 Episodes 13-24.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from resources.lib import pages
from resources.lib.pages import animetosho, bitsearch, nekobt, nyaa, piratebay, torrentio
from resources.lib.subtitles import meta as sub_meta
from resources.lib.subtitles import search as sub_search
from resources.lib.subtitles.models import SubtitleResult, VideoMeta
from resources.lib.subtitles.services.animetosho import AnimetoshoSubtitleService
from resources.lib.subtitles.services.jimaku import JimakuService
from resources.lib.ui import database, part_filter, source_utils, utils
from resources.lib.windows import resolver


def _resp(status=200, json_data=None, text=''):
    return SimpleNamespace(
        status_code=status,
        ok=(200 <= status < 400),
        text=text,
        content=text.encode('utf-8'),
        headers={},
        json=lambda default=None: json_data if json_data is not None else default,
    )


def test_anizip_summary_split_cour_offset_when_ep_equals_abs():
    anizip_payload = {
        'episodes': {
            '1': {'seasonNumber': 1, 'episodeNumber': 13, 'absoluteEpisodeNumber': 13},
            '2': {'seasonNumber': 1, 'episodeNumber': 14, 'absoluteEpisodeNumber': 14},
        }
    }
    with patch('resources.lib.indexers.anizip.ANIZIPAPI.get_anime_info', return_value=anizip_payload):
        summary = utils._fetch_anizip_summary(54743)
    assert summary == {'season': 1, 'offset': 12}


def test_source_utils_split_cour_helpers_and_curly_tag_isolation():
    assert source_utils.strip_part_suffix('Dead Mount Death Play Part 2') == 'Dead Mount Death Play'
    assert source_utils.strip_part_suffix('Dead Mount Death Play: 2nd Cour') == 'Dead Mount Death Play'
    assert source_utils.strip_part_suffix('Dead Mount Death Play Part II') == 'Dead Mount Death Play'

    aliases = source_utils.expand_split_cour_aliases(
        'Dead Mount Death Play Part 2',
        ['Dead Mount Death Play (2023)'],
        part=2,
        absolute_episode=14,
    )
    assert 'Dead Mount Death Play' in aliases
    assert 'Dead Mount Death Play Cour 2' in aliases
    assert 'Dead Mount Death Play 2nd Cour' in aliases

    # Curly-braced Japanese titles should not tank relevance scoring
    iso = source_utils.isolate_show_title(
        '[INDEX] Dead Mount Death Play {デッドマウント・デスプレイ} [JP.BD][1080p] (Dual Audio)'
    )
    assert iso == 'Dead Mount Death Play'
    score_index = source_utils.score_title_candidate(
        'Dead Mount Death Play Part 2',
        '[INDEX] Dead Mount Death Play {デッドマウント・デスプレイ} [JP.BD][1080p] (Dual Audio)',
        aliases=aliases,
    )
    assert score_index >= 100

    score_cour = source_utils.score_title_candidate(
        'Dead Mount Death Play Part 2',
        '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p][Multiple Subtitle]',
        aliases=aliases,
    )
    assert score_cour >= 140


def test_filter_sources_split_cour_keeps_part2_and_ep14_rejects_part1_ep02():
    candidates = [
        {'name': '[ToonsHub] Dead Mount Death Play - S01E14 (Dual-Audio 1080p x264 AAC)', 'hash': 'aaa1'},
        {'name': '[SubsPlease] Dead Mount Death Play - 14 (1080p) [99A3C3EF].mkv', 'hash': 'aaa2'},
        {'name': '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p][Multiple Subtitle]', 'hash': 'aaa3'},
        {'name': '[Erai-raws] Dead Mount Death Play Part 2 - 01 ~ 12 [1080p][BATCH]', 'hash': 'aaa4'},
        {'name': '[Sokudo] Dead Mount Death Play S01 [1080p AV1][dual audio]', 'hash': 'aaa5'},
        {'name': 'Dead Mount Death Play (2023) S01 EP (01-24) 1080p', 'hash': 'aaa6'},
        # Part 1 leaks that MUST be rejected:
        {'name': '[Yameii] Dead Mount Death Play - S01E02 [English Dub] [1080p]', 'hash': 'bad1'},
        {'name': '[SubsPlease] Dead Mount Death Play - 02 (1080p) [9657C84C].mkv', 'hash': 'bad2'},
        {'name': '[EMBER] Dead Mount Death Play (2023) (Season 1 | Part 01) [1080p] (Batch)', 'hash': 'bad3'},
        {'name': 'Dead Mount Death Play 01-12 [1080p][BATCH]', 'hash': 'bad4'},
    ]
    with patch.object(database, 'resolve_mappings_with_fallback', return_value={'thetvdb_season': 1}), \
         patch.object(database, 'get_mapping_aliases', return_value=['Dead Mount Death Play (2023)']):
        kept = source_utils.filter_sources(
            'nyaa',
            candidates,
            mal_id=54743,
            season=1,
            episode=2,
            part=2,
            show_title='Dead Mount Death Play Part 2',
            absolute_episode=14,
        )
    kept_hashes = {item['hash'] for item in kept}
    assert {'aaa1', 'aaa2', 'aaa3', 'aaa4', 'aaa5', 'aaa6'} <= kept_hashes
    assert kept_hashes.isdisjoint({'bad1', 'bad2', 'bad3', 'bad4'})


def test_part_filter_rejects_unmarked_part1_single_ep_and_supports_2nd_cour():
    mapping = {
        'thetvdb_season': 1,
        'thetvdb_part': 2,
        'anime_media_episodes': '1 - 12',
        'global_media_episodes': '13 - 24',
        'mal_title': 'Dead Mount Death Play Part 2',
    }
    sources = [
        {'release_title': '[Yameii] Dead Mount Death Play - S01E02 [English Dub]', 'type': 'torrent'},
        {'release_title': '[Yameii] Dead Mount Death Play - S01E14 [English Dub]', 'type': 'torrent'},
        {'release_title': '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p]', 'type': 'torrent'},
        {'release_title': '[EMBER] Dead Mount Death Play (Season 1 | Part 01) (Batch)', 'type': 'torrent'},
        {'release_title': '[EMBER] Dead Mount Death Play (Season 1 | Part 02) (Batch)', 'type': 'torrent'},
    ]
    with patch.object(part_filter, '_get_mappings_info', return_value=mapping), \
         patch.object(part_filter, 'part_info', return_value=(2, '', [])), \
         patch.object(part_filter, 'episode_title_words', return_value=set()), \
         patch.object(part_filter, '_user_wants_chinese', return_value=False):
        retained = part_filter.filter_sources(sources, mal_id=54743, episode=2, season=1, part=2)

    titles = [s['release_title'] for s in retained]
    assert '[Yameii] Dead Mount Death Play - S01E14 [English Dub]' in titles
    assert '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p]' in titles
    assert '[EMBER] Dead Mount Death Play (Season 1 | Part 02) (Batch)' in titles
    assert '[Yameii] Dead Mount Death Play - S01E02 [English Dub]' not in titles
    assert '[EMBER] Dead Mount Death Play (Season 1 | Part 01) (Batch)' not in titles


def test_get_best_match_and_resolver_split_cour_file_selection():
    # 1. Full 24-ep S01 pack: '14|02' MUST select S01E14, NOT S01E02
    s01_pack_files = [
        {'path': '/Dead Mount Death Play - S01E02.mkv'},
        {'path': '/Dead Mount Death Play - S01E14.mkv'},
    ]
    with patch.object(source_utils, 'is_file_ext_valid', return_value=True):
        picked = source_utils.get_best_match('path', s01_pack_files, '14|02', pack_select=False)
        assert picked['path'] == '/Dead Mount Death Play - S01E14.mkv'

        # 2. Part 2-only 01-12 pack: '14|02' falls back cleanly to 02 when 14 is absent
        part2_pack_files = [
            {'path': '/[Erai-raws] Dead Mount Death Play Part 2 - 01.mkv'},
            {'path': '/[Erai-raws] Dead Mount Death Play Part 2 - 02.mkv'},
        ]
        picked_p2 = source_utils.get_best_match('path', part2_pack_files, '14|02', pack_select=False)
        assert picked_p2['path'] == '/[Erai-raws] Dead Mount Death Play Part 2 - 02.mkv'

    # 3. Resolver helper preserves Torrentio S01E14 filename hint and produces '14|02'
    src = {
        'episode_re': '02',
        'absolute_episode': '14',
        'filename': 'S01E14-The Corpse [7AA4576C].mkv',
    }
    ep_spec, fname = resolver._prepare_torrent_episode_and_filename(src, '2', mal_id=54743)
    assert ep_spec == '14|02'
    assert fname == 'S01E14-The Corpse [7AA4576C].mkv'

    # 4. season_pack_covers_episode accepts global range 13-24 for absolute_episode=14
    pack_src = {'release_title': 'Dead Mount Death Play 13-24 [1080p][BATCH]', 'package': True}
    assert source_utils.season_pack_covers_episode(pack_src, 2, total_episodes=12, absolute_episode=14) is True


def test_torrentio_uses_absolute_episode_for_imdb_and_filter():
    requested_urls = []

    def _fake_get(url, **kwargs):
        requested_urls.append(url)
        return _resp(200, json_data={
            'streams': [
                {
                    'infoHash': 'a' * 40,
                    'title': '[ToonsHub] Dead Mount Death Play - S01E14 (Dual-Audio 1080p)\n👤 12 💾 1.37 GB ⚙️ NyaaSi',
                    'behaviorHints': {'filename': 'Dead.Mount.Death.Play.S01E14.mkv'},
                }
            ]
        })

    def _fake_cache_check(items, **kwargs):
        for it in items:
            it['debrid_provider'] = 'Real-Debrid'
        return items, []

    with patch.object(database, 'resolve_mappings_with_fallback', return_value={'imdb_id': 'tt27489241', 'thetvdb_season': 1}), \
         patch('resources.lib.pages.torrentio.client.get', side_effect=_fake_get), \
         patch('resources.lib.pages.torrentio.Debrid.torrentCacheCheck', side_effect=_fake_cache_check):
        out = torrentio.Sources().get_sources(
            'Dead Mount Death Play Part 2', 54743, '2', 'FINISHED', 'episode', season=1, part=2,
            hints={'season_source': 'mapping', 'absolute_episode': 14},
        )
    assert any('tt27489241:1:14.json' in u for u in requested_urls)
    assert len(out['cached']) == 1
    assert out['cached'][0]['absolute_episode'] == '14'
    assert out['cached'][0]['filename'] == 'Dead.Mount.Death.Play.S01E14.mkv'


def test_nyaa_and_animetosho_issue_base_title_split_cour_queries():
    nyaa_queries = []
    tosho_queries = []

    def _fake_nyaa_fetch(self, url, params, mal_id, ep, season, part, show_title=None):
        nyaa_queries.append(params.get('q', ''))
        return []

    def _fake_tosho_fetch(self, params, mal_id, ep, season, part, show=None):
        tosho_queries.append(params.get('q', ''))
        return []

    with patch.object(nyaa.Sources, '_fetch_and_filter_episodes', _fake_nyaa_fetch), \
         patch.object(database, 'get_show', return_value=None):
        nyaa.Sources().get_sources(
            '(Dead Mount Death Play Part 2)', 54743, '2', 'FINISHED', 'episode', season=1, part=2,
            hints={'season_source': 'mapping', 'absolute_episode': 14},
        )
    assert any('(Dead+Mount+Death+Play)+"-+14"|"S01E14"' in q for q in nyaa_queries)
    assert any('(Dead+Mount+Death+Play)+"Batch"|"Complete"|"S01"' in q for q in nyaa_queries)

    with patch.object(animetosho.Sources, '_resolve_anidb_id', return_value=None), \
         patch.object(animetosho.Sources, '_fetch_and_filter_episodes', _fake_tosho_fetch), \
         patch.object(database, 'get_show', return_value=None):
        animetosho.Sources().get_sources(
            '(Dead Mount Death Play Part 2)', 54743, '2', 'FINISHED', 'episode', season=1, part=2,
            hints={'season_source': 'mapping', 'absolute_episode': 14},
        )
    assert any('Dead Mount Death Play' in q and 'S01E14' in q and 'Part 2' not in q for q in tosho_queries)


def test_nekobt_rejects_unrelated_fallback_and_resolves_absolute_episode():
    # Case 1: Unrelated search result (Death Parade) must NOT be accepted when TVDB doesn't match
    def _fake_unrelated(url, params=None, **kwargs):
        return _resp(200, json_data={
            'error': False,
            'data': {'results': [{'id': 's3733', 'tvdbId': 289177, 'title': 'Death Parade'}]},
        })

    src = nekobt.Sources()
    with patch.object(src, '_get_tvdb_id', return_value=427239), \
         patch('resources.lib.pages.nekobt.client.get', side_effect=_fake_unrelated):
        assert src._resolve_media_id(['Dead Mount Death Play Part 2'], 54743) is None

    # Case 2: _get_episode_ids resolves S01E14 (not S01E02) when absolute_episode=14
    def _fake_media_eps(url, **kwargs):
        return _resp(200, json_data={
            'error': False,
            'data': {
                'episodes': [
                    {'id': 1002, 'season': 1, 'episode': 2},
                    {'id': 1014, 'season': 1, 'episode': 14},
                ]
            },
        })

    with patch('resources.lib.pages.nekobt.client.get', side_effect=_fake_media_eps):
        ep_ids = src._get_episode_ids('s9999', season=1, episode=2, absolute_episode=14)
    assert ep_ids == ['1014']


def test_bitsearch_and_piratebay_accept_hints_and_query_absolute_episode():
    bs_queries = []
    pb_queries = []

    with patch.object(bitsearch.Sources, '_fetch_search_results', side_effect=lambda q: (bs_queries.append(q), [])[1]):
        bitsearch.Sources().get_sources(
            '(Dead Mount Death Play Part 2)', 54743, '2', 'FINISHED', 'episode', season=1, part=2,
            hints={'season_source': 'mapping', 'absolute_episode': 14},
        )
    assert 'Dead Mount Death Play S01E14' in bs_queries

    with patch.object(piratebay.Sources, '_fetch_apibay_results', side_effect=lambda q, cat='205,208': (pb_queries.append(q), [])[1]), \
         patch.object(database, 'get_show', return_value=None), \
         patch.object(database, 'get_mappings', return_value={}):
        piratebay.Sources().get_sources(
            '(Dead Mount Death Play Part 2)', 54743, '2', 'FINISHED', 'episode', season=1, part=2,
            hints={'season_source': 'mapping', 'absolute_episode': 14},
        )
    assert 'Dead Mount Death Play S01E14' in pb_queries


def test_sort_sources_split_cour_alias_parity():
    torrents = [
        {
            'release_title': '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p][Dual Audio]',
            'type': 'torrent',
            'quality': 3,
            'size': '1.2 GB',
            'byte_size': 1200 * 1024 * 1024,
            'info': ['DUAL-AUDIO'],
            'lang': 1,
            'cached': True,
            'seeders': 25,
            'absolute_episode': '14',
        },
        {
            'release_title': '[INDEX] Dead Mount Death Play {デッドマウント・デスプレイ} [1080p] (Dual Audio)',
            'type': 'torrent',
            'quality': 3,
            'size': '1.4 GB',
            'byte_size': 1400 * 1024 * 1024,
            'info': ['DUAL-AUDIO'],
            'lang': 1,
            'cached': True,
            'seeders': 15,
            'absolute_episode': '14',
        },
    ]
    int_settings = {
        'general.minResolution': 0,
        'general.maxResolution': 4,
        'general.fileFilter': 0,
        'general.source': 2,
    }
    with patch('resources.lib.pages.control.getInt', side_effect=lambda k, default=0: int_settings.get(k, default)), \
         patch('resources.lib.pages.control.getBool', return_value=False), \
         patch('resources.lib.pages.control.getStringList', return_value=[]), \
         patch('resources.lib.pages.control.getSetting', return_value=''), \
         patch.object(database, 'get_show', return_value=None), \
         patch.object(database, 'get_show_meta', return_value=None), \
         patch.object(database, 'get_mapping_aliases', return_value=['Dead Mount Death Play (2023)']), \
         patch.object(database, 'get_anilist_enrichment_batch', return_value={}), \
         patch.object(database, 'get_mappings', return_value={'thetvdb_season': 1, 'thetvdb_part': 2, 'year': 2023}), \
         patch.object(database, 'get_series_override', return_value=None), \
         patch.object(database, 'get_last_played_source', return_value=None):
        ranked = pages.Sources.sortSources(
            torrents, [], [], [], [], 'episode', 24,
            mal_id=54743, show_title='Dead Mount Death Play Part 2', season=1, part=2,
        )
    assert len(ranked) == 2
    assert all(r['relevance'] >= 100 for r in ranked)


def test_subtitle_meta_applies_split_cour_offset_idempotently():
    stored = {}
    with patch.object(database, 'get_episode_offset_from_mappings', return_value=12), \
         patch.object(database, 'get_mappings', return_value={'imdb_id': 'tt27489241', 'thetvdb_season': 1, 'year': 2023}), \
         patch.object(database, 'resolve_mappings_with_fallback', return_value={'anidb_id': 17915, 'anilist_id': 162803, 'kitsu_id': 47195}), \
         patch.object(database, 'get_episode_list', return_value=[{'number': 2, 'anidb_ep_id': 271674}]), \
         patch.object(database, 'get_series_override', return_value=None), \
         patch('resources.lib.subtitles.meta.control.setGlobalProp', side_effect=lambda k, v: stored.__setitem__(k, v)), \
         patch('resources.lib.subtitles.meta.control.getGlobalProp', side_effect=lambda k: stored.get(k, '')):
        sub_meta.publish_active_playback_meta(
            {'tvshowtitle': 'Dead Mount Death Play Part 2', 'season': 1, 'episode': 2},
            mal_id='54743',
        )
        # Re-reading via get_meta_from_player must NOT double-add the +12 offset (stays 14, not 26)
        meta = sub_meta.get_meta_from_player(languages_list=['English'], preferred_lang='en')

    assert meta.tvshow == 'Dead Mount Death Play'
    assert meta.season == '1'
    assert meta.episode == '14'
    assert meta.local_episode == '2'
    assert meta.episode_offset == 12
    assert meta.anidb_id == '17915'
    assert meta.anidb_ep_id == '271674'
    assert meta.imdb_id == 'tt27489241'


def test_animetosho_subtitles_net_schema_and_split_cour_scoring():
    detail_payload = {
        'id': 447309,
        'files': [
            {
                'filename': '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p].mkv',
                'attachments': [
                    {
                        'type': 'subtitle',
                        'info': {'format': 'ASS', 'language_code': 'por', 'name': 'Portuguese(Brazil)', 'forced': False},
                        'url': 'https://storage.animetosho.net/attachments/001c2/832.xz?filename=%5BErai-raws%5D+Dead+Mount+Death+Play+2nd+Cour+-+02_track4.por.ass.xz',
                    },
                    {
                        'type': 'subtitle',
                        'info': {'format': 'ASS', 'language_code': 'eng', 'name': 'English', 'forced': False},
                        'url': 'https://storage.animetosho.net/attachments/001c2/830.xz?filename=%5BErai-raws%5D+Dead+Mount+Death+Play+2nd+Cour+-+02_track3.eng.ass.xz',
                    },
                ],
            }
        ],
    }
    aid_entries = [
        {'id': 447309, 'title': '[Erai-raws] Dead Mount Death Play 2nd Cour - 02 [1080p]', 'num_files': 1, 'seeders': 5},
        {'id': 447310, 'title': '[Erai-raws] Dead Mount Death Play 2nd Cour - 05 [1080p]', 'num_files': 1, 'seeders': 20},
    ]

    def _fake_get(url, **kwargs):
        assert 'feed.animetosho.net/json' in url
        if 'show=torrent' in url:
            return _resp(200, json_data=detail_payload)
        return _resp(200, json_data=aid_entries)

    meta = VideoMeta(
        tvshow='Dead Mount Death Play',
        season='1',
        episode='14',
        local_episode='2',
        episode_offset=12,
        languages=['English'],
        preferred_lang='en',
        anidb_id='17915',
    )
    with patch('resources.lib.ui.client.get', side_effect=_fake_get):
        results = AnimetoshoSubtitleService.search(meta, {'subtitles.timeout': 10})

    # Must pick only the English .ass track (filtering out Portuguese) from Ep 02 (skipping Ep 05)
    assert len(results) == 1
    sub = results[0]
    assert sub.lang_code == 'en'
    assert sub.subtitle_format == 'ass'
    assert '2nd Cour - 02' in sub.name

    # Scoring must accept anime-native local ep 02 as Exact Ep while rejecting OpenSubtitles Part 1 S01E02
    sub_search.score_result(sub, meta, {})
    assert sub.match_reason != 'Mismatch'
    assert sub.auto_identified is True

    wrong_part1_os = SubtitleResult(
        service_name='opensubtitles',
        display_name='OpenSubtitles',
        name='Dead.Mount.Death.Play.S01E02.srt',
        lang='English',
        lang_code='en',
        season=1,
        episode=2,
    )
    sub_search.score_result(wrong_part1_os, meta, {})
    assert wrong_part1_os.match_reason == 'Mismatch'
    assert wrong_part1_os.auto_identified is False


def test_jimaku_prefers_local_episode_for_split_cour_id_match():
    calls = []

    def _fake_get(url, params=None, **kwargs):
        calls.append((url, dict(params or {})))
        if '/entries/search' in url:
            return _resp(200, json_data=[{'id': 555}])
        return _resp(200, json_data=[{'name': 'DMDP_Part2_02.ass', 'url': 'https://jimaku.cc/dl/555/2.ass'}])

    meta = VideoMeta(
        tvshow='Dead Mount Death Play',
        season='1',
        episode='14',
        local_episode='2',
        episode_offset=12,
        languages=['Japanese'],
        preferred_lang='ja',
        anilist_id='162803',
    )
    with patch('resources.lib.ui.client.get', side_effect=_fake_get):
        res = JimakuService.search(meta, {'subtitles.jimaku.apikey': 'test-key', 'subtitles.timeout': 10})

    assert len(res) == 1
    file_call = next(c for c in calls if '/entries/555/files' in c[0])
    assert file_call[1].get('episode') == '2'


def test_debrid_rd_and_ad_cache_check_apply_split_cour_episode_offset():
    from resources.lib.debrid import Debrid, debrid_cache

    assert Debrid._resolve_cache_episode(54743, '03', 'episode') in ('3', '15')
    with patch.object(database, 'get_episode_offset_from_mappings', return_value=12):
        assert Debrid._resolve_cache_episode(54743, '03', 'episode') == '15'
        assert Debrid._resolve_cache_episode(54743, '1', 'movie') == '1'

    seen_rd = []
    seen_ad = []
    deb = Debrid()
    torrents = [{'hash': 'a' * 40, 'name': '[SubsPlease] Dead Mount Death Play - 15 (1080p)'}]
    with patch.object(database, 'get_episode_offset_from_mappings', return_value=12), \
         patch.object(deb, '_get_imdb_and_season', return_value=('tt27489241', 1)), \
         patch.object(debrid_cache, 'acquire_in_flight', return_value=(['a' * 40], [])), \
         patch.object(debrid_cache, 'release_in_flight'), \
         patch.object(debrid_cache, 'set_cached_hashes'), \
         patch.object(debrid_cache, 'check_rd_cache', side_effect=lambda h, imdb, s, ep: (seen_rd.append((imdb, s, ep)), ['a' * 40])[1]), \
         patch.object(debrid_cache, 'check_ad_cache', side_effect=lambda imdb, s, ep: (seen_ad.append((imdb, s, ep)), ['a' * 40])[1]):
        deb.real_debrid_worker([dict(t) for t in torrents], mal_id=54743, episode='03', media_type='episode', rescrape=True)
        deb.all_debrid_worker([dict(t) for t in torrents], mal_id=54743, episode='03', media_type='episode', rescrape=True)

    assert seen_rd == [('tt27489241', 1, '15')]
    assert seen_ad == [('tt27489241', 1, '15')]
    assert debrid_cache._normalize_cache_ep('03') == '3'
    assert debrid_cache._normalize_cache_ep('15') == '15'


def test_source_select_labels_full_season_split_cour_packs_part1_part2():
    from resources.lib.windows.source_select import SourceSelect

    # 1. Full S01 pack spanning Part 1 & Part 2 -> labeled [Part 1 / Part 2] + PART 1/2 badge
    info_s01 = ['AV1', 'DUAL-AUDIO', 'BATCH']
    full_pack = {
        'release_title': '[Sokudo] Dead Mount Death Play S01 [1080p AV1][dual audio]',
        'package': True,
        'episode_re': '03',
        'absolute_episode': '15',
    }
    disp = SourceSelect._format_split_cour_pack_display(full_pack, full_pack['release_title'], info_s01)
    assert disp.endswith('[Part 1 / Part 2]')
    assert 'PART 1/2' in info_s01
    # Original release_title dict value must stay untouched
    assert '[Part 1 / Part 2]' not in full_pack['release_title']

    # 2. Explicit Part 02 pack -> NOT relabeled as Part 1 / Part 2
    info_p2 = ['HEVC', 'DUAL-AUDIO', 'BATCH']
    p2_pack = {
        'release_title': '[EMBER] Dead Mount Death Play (2023) (Season 1 | Part 02) (Batch)',
        'package': True,
        'episode_re': '03',
        'absolute_episode': '15',
    }
    disp_p2 = SourceSelect._format_split_cour_pack_display(p2_pack, p2_pack['release_title'], info_p2)
    assert disp_p2 == p2_pack['release_title']
    assert 'PART 1/2' not in info_p2

    # 3. Single-episode S01E15 -> NOT relabeled
    info_ep = ['DUB']
    single_ep = {
        'release_title': '[Yameii] Dead Mount Death Play - S01E15 [English Dub]',
        'episode_re': '03',
        'absolute_episode': '15',
    }
    disp_ep = SourceSelect._format_split_cour_pack_display(single_ep, single_ep['release_title'], info_ep)
    assert disp_ep == single_ep['release_title']
    assert 'PART 1/2' not in info_ep


def test_sort_sources_preserves_torrentio_per_episode_size_and_dedups_hashes():
    # Torrentio already reports per-episode size (328 MB); must NOT divide by 12 into 27 MB (< minGB=0.1)
    torrents = [
        {
            'release_title': '[EMBER] Dead Mount Death Play (2023) (Season 1 | Part 02) [1080p] [Dual Audio] (Batch)',
            'hash': 'h_ember',
            'type': 'torrent',
            'provider': 'Tio (NyaaSi)',
            'debrid_provider': 'Premiumize',
            'quality': 3,
            'size': '328.73 MB',
            'byte_size': int(328.73 * 1024 * 1024),
            'info': ['HEVC', 'DUAL-AUDIO', 'BATCH'],
            'lang': 1,
            'cached': True,
            'seeders': 40,
            'package': True,
            'is_pack': True,
            'per_episode_size': True,
            'filename': 'S01E15-The Vampire.mkv',
        },
        # Duplicate hash from nyaa + animetosho -> must deduplicate to 1 row keeping best seeders/filename
        {
            'release_title': '[Sokudo] Dead Mount Death Play S01 [1080p AV1][dual audio]',
            'hash': 'h_sokudo',
            'type': 'torrent',
            'provider': 'nyaa',
            'debrid_provider': 'Premiumize',
            'quality': 3,
            'size': '7.2 GB',
            'byte_size': int(7.2 * 1024 ** 3),
            'info': ['AV1', 'DUAL-AUDIO', 'BATCH'],
            'lang': 1,
            'cached': True,
            'seeders': 10,
            'package': True,
            'absolute_episode': '15',
        },
        {
            'release_title': '[Sokudo] Dead Mount Death Play S01 [1080p AV1][dual audio]',
            'hash': 'h_sokudo',
            'type': 'torrent',
            'provider': 'Tio (NyaaSi)',
            'debrid_provider': 'Premiumize',
            'quality': 3,
            'size': '303.4 MB',
            'byte_size': int(303.4 * 1024 * 1024),
            'info': ['AV1', 'DUAL-AUDIO', 'BATCH'],
            'lang': 1,
            'cached': True,
            'seeders': 50,
            'package': True,
            'per_episode_size': True,
            'filename': '[Sokudo] Dead Mount Death Play - S01E15.mkv',
        },
    ]
    int_settings = {
        'general.minResolution': 0,
        'general.maxResolution': 4,
        'general.fileFilter': 2,
        'general.episode.maxGB': 5,
        'general.source': 2,
    }
    with patch('resources.lib.pages.control.getInt', side_effect=lambda k, default=0: int_settings.get(k, default)), \
         patch('resources.lib.pages.control.getNumber', return_value=0.15), \
         patch('resources.lib.pages.control.getBool', return_value=False), \
         patch('resources.lib.pages.control.getStringList', return_value=[]), \
         patch('resources.lib.pages.control.getSetting', return_value=''), \
         patch.object(database, 'get_show', return_value=None), \
         patch.object(database, 'get_show_meta', return_value=None), \
         patch.object(database, 'get_mapping_aliases', return_value=['Dead Mount Death Play (2023)']), \
         patch.object(database, 'get_anilist_enrichment_batch', return_value={}), \
         patch.object(database, 'get_mappings', return_value={'thetvdb_season': 1, 'thetvdb_part': 2, 'year': 2023}), \
         patch.object(database, 'get_series_override', return_value=None), \
         patch.object(database, 'get_last_played_source', return_value=None):
        ranked = pages.Sources.sortSources(
            torrents, [], [], [], [], 'episode', 24,
            mal_id=54743, show_title='Dead Mount Death Play Part 2', season=1, part=2,
        )
    hashes = [r['hash'] for r in ranked]
    assert 'h_ember' in hashes  # Retained! Not double-divided below minGB=0.15
    assert hashes.count('h_sokudo') == 1  # Deduplicated across providers
    sokudo = next(r for r in ranked if r['hash'] == 'h_sokudo')
    assert sokudo['filename'] == '[Sokudo] Dead Mount Death Play - S01E15.mkv'
    assert sokudo['absolute_episode'] == '15'


def test_wbdp_leading_episode_filename_matches_best_match_and_resolver():
    files = [
        {'path': '/[WBDP] 03 - The Necromancer [BD][1080p-FLAC-FLAC][HEVC] [AAAA1111].mkv'},
        {'path': '/[WBDP] 15 - The Vampire [BD][1080p-FLAC-FLAC][HEVC] [1EC6CE8B].mkv'},
    ]
    with patch.object(source_utils, 'is_file_ext_valid', return_value=True):
        picked = source_utils.get_best_match('path', files, '15|03', pack_select=False)
    assert picked['path'].endswith('[1EC6CE8B].mkv')

    src = {
        'episode_re': '03',
        'absolute_episode': '15',
        'filename': '[WBDP] 15 - The Vampire [BD][1080p-FLAC-FLAC][HEVC] [1EC6CE8B].mkv',
    }
    ep_spec, fname = resolver._prepare_torrent_episode_and_filename(src, '3', mal_id=54743)
    assert ep_spec == '15|03'
    assert fname == src['filename']


def test_subtitle_download_extracts_local_ep_from_part2_zip_rejects_part1_zip(tmp_path):
    import io
    import zipfile
    from resources.lib.subtitles import download as sub_dl

    def _make_zip():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            for ep in range(1, 13):
                zf.writestr(
                    f'Dead.Mount.Death.Play.E{ep:02d}.srt',
                    f'1\n00:00:01,000 --> 00:00:04,000\nLine for ep {ep}\n',
                )
        return buf.getvalue()

    zip_bytes = _make_zip()
    meta = VideoMeta(
        tvshow='Dead Mount Death Play',
        season='1',
        episode='15',
        local_episode='3',
        episode_offset=12,
        languages=['English'],
        preferred_lang='en',
    )

    # 1. Explicit Part 2 zip -> falls back to local_episode=3 and succeeds
    p2_res = SubtitleResult(
        service_name='subsource',
        display_name='SubSource',
        name='Dead Mount Death Play Part 2 Ep 01-12',
        lang='English',
        lang_code='en',
        download_url='https://example.test/p2.zip',
    )
    with patch('resources.lib.subtitles.services.subsource.SubSourceService.download', return_value=zip_bytes):
        out_p2 = sub_dl.download_and_prepare_subtitle(p2_res, meta, {}, dest_dir=str(tmp_path))
    assert out_p2 is not None
    with open(out_p2, 'r', encoding='utf-8') as fp:
        assert 'Line for ep 3' in fp.read()

    # 2. Unmarked Part 1 zip -> STILL rejected (must NOT fall back to ep 3 of Part 1!)
    p1_res = SubtitleResult(
        service_name='subsource',
        display_name='SubSource',
        name='Dead Mount Death Play Ep 01-12',
        lang='English',
        lang_code='en',
        download_url='https://example.test/p1.zip',
    )
    with patch('resources.lib.subtitles.services.subsource.SubSourceService.download', return_value=zip_bytes):
        out_p1 = sub_dl.download_and_prepare_subtitle(p1_res, meta, {}, dest_dir=str(tmp_path))
    assert out_p1 is None


def test_archive_namelist_matches_bare_and_episode_prefixed_filenames():
    from resources.lib.subtitles.archive import find_file_in_archive_namelist

    for cand in ('05.srt', 'E05.srt', 'Episode 05.srt', 'Episode.05.eng.srt', 'Ep05_en.ass', 'S01E05.srt'):
        picked = find_file_in_archive_namelist(['01.srt', '15.srt', cand], episode_number='5', season_number='1')
        assert picked == cand, f"Expected {cand!r}, got {picked!r}"

    # Must NOT match episode 15 or year 2023 when asking for episode 5
    assert find_file_in_archive_namelist(['15.srt', 'Episode 15.srt', '2023.srt'], episode_number='5', season_number='1') is None


def test_search_all_services_non_blocking_on_hung_provider_and_skips_bsplayer_alt_title():
    import time as _time
    from resources.lib.subtitles.services.bsplayer import BSPlayerService
    from resources.lib.ui import domains

    class _FastSvc:
        uses_title_query = True

        @classmethod
        def search(cls, meta, settings):
            return [SubtitleResult('fast', 'Fast', 'Dead Mount Death Play - S01E17.srt', 'English', 'en', download_url='https://x/1.srt')]

    hung_started = []

    class _HungSvc:
        uses_title_query = True

        @classmethod
        def search(cls, meta, settings):
            hung_started.append(True)
            _time.sleep(0.4)
            return []

    meta = VideoMeta(
        tvshow='Dead Mount Death Play',
        original_title='Dead Mount Death Play Part 2',
        season='1',
        episode='17',
        imdb_id='tt27489241',
        languages=['English'],
        preferred_lang='en',
    )
    domains.adaptive_circuit_breaker.reset()
    # Set search_budget = timeout + 5 -> mock timeout = -4.9s => budget = 0.1s so _HungSvc (0.4s) times out cleanly
    fake_services = {'fast': _FastSvc, 'hung': _HungSvc}
    t0 = _time.monotonic()
    with patch.object(sub_search, 'ALL_SERVICES', fake_services), \
         patch.object(domains.adaptive_circuit_breaker, 'is_tripped', return_value=False):
        res = sub_search.search_all_services(
            meta,
            {'subtitles.provider.fast': True, 'subtitles.provider.hung': True, 'subtitles.timeout': -4.9},
        )
    elapsed = _time.monotonic() - t0
    assert len(res) == 1
    assert res[0].service_name == 'fast'
    # Non-blocking shutdown returns well before the 0.4s hung thread finishes
    assert elapsed < 0.35

    # BSPlayer is ID-only (uses_title_query=False): alt_meta must NOT issue a duplicate query when imdb_id is set
    assert BSPlayerService.uses_title_query is False
    bsp_calls = []
    with patch('resources.lib.subtitles.services.bsplayer.client.post', side_effect=lambda *a, **k: (bsp_calls.append(1), _resp(200, text='<root/>'))[1]), \
         patch.object(sub_search, 'ALL_SERVICES', {'bsplayer': BSPlayerService}), \
         patch.object(domains.adaptive_circuit_breaker, 'is_tripped', return_value=False):
        sub_search.search_all_services(meta, {'subtitles.provider.bsplayer': True, 'subtitles.timeout': 5})
    assert len(bsp_calls) == 1



