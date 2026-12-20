# -*- coding: utf-8 -*-
"""
test_part_filter.py - Unit Tests for Multi-Part Anime and Chinese Hardsub Filter
"""

import unittest
from unittest.mock import patch, MagicMock
from resources.lib.ui import part_filter


class TestPartFilter(unittest.TestCase):

    def test_chinese_hardsub_dropped_when_chinese_not_requested(self):
        sources = [
            {'name': '[SubsPlease] Shingeki no Kyojin - 01 [1080p].mkv', 'type': 'torrent'},
            {'name': '[B-Global] Shingeki no Kyojin - 01 [CHS] [1080p].mp4', 'type': 'torrent'},
            {'name': '[ANi] Shingeki no Kyojin - 01 [CHT] [1080p].mkv', 'type': 'torrent'},
            {'name': '[Erai-raws] Shingeki no Kyojin - 01 [1080p].mkv', 'type': 'torrent'},
        ]
        with patch.object(part_filter, '_user_wants_chinese', return_value=False):
            with patch.object(part_filter, '_get_mappings_info', return_value=None):
                result = part_filter.filter_sources(sources, mal_id=16498, episode=1)
                names = [s['name'] for s in result]
                self.assertIn('[SubsPlease] Shingeki no Kyojin - 01 [1080p].mkv', names)
                self.assertIn('[Erai-raws] Shingeki no Kyojin - 01 [1080p].mkv', names)
                self.assertNotIn('[B-Global] Shingeki no Kyojin - 01 [CHS] [1080p].mp4', names)
                self.assertNotIn('[ANi] Shingeki no Kyojin - 01 [CHT] [1080p].mkv', names)
                self.assertEqual(len(result), 2)

    def test_chinese_hardsub_kept_when_user_wants_chinese(self):
        sources = [
            {'name': '[B-Global] Shingeki no Kyojin - 01 [CHS] [1080p].mp4', 'type': 'torrent'},
            {'name': '[SubsPlease] Shingeki no Kyojin - 01 [1080p].mkv', 'type': 'torrent'},
        ]
        with patch.object(part_filter, '_user_wants_chinese', return_value=True):
            with patch.object(part_filter, '_get_mappings_info', return_value=None):
                result = part_filter.filter_sources(sources, mal_id=16498, episode=1)
                self.assertEqual(len(result), 2)

    def test_multi_part_franchise_filter_drops_wrong_part(self):
        # User is watching Part 2 Episode 1
        sources = [
            {'name': '[SubsPlease] Bleach - Thousand-Year Blood War Part 2 - 01 (1080p).mkv', 'type': 'torrent'},
            {'name': '[SubsPlease] Bleach - Thousand-Year Blood War Part 1 - 01 (1080p).mkv', 'type': 'torrent'},
            {'name': '[Erai-raws] Bleach - Thousand-Year Blood War Cour 2 - 01 [1080p].mkv', 'type': 'torrent'},
            {'name': '[Erai-raws] Bleach - Thousand-Year Blood War Cour 1 - 01 [1080p].mkv', 'type': 'torrent'},
        ]
        mapping_mock = {
            'thetvdb_season': 1,
            'thetvdb_part': 2,
            'anime_media_episodes': '1 - 13',
            'global_media_episodes': '14 - 26',
            'mal_title': 'Bleach: Sennen Kessen-hen - Ketsubetsu-tan'
        }
        with patch.object(part_filter, '_user_wants_chinese', return_value=False):
            with patch.object(part_filter, '_get_mappings_info', return_value=mapping_mock):
                result = part_filter.filter_sources(sources, mal_id=53998, episode=1)
                names = [s['name'] for s in result]
                self.assertIn('[SubsPlease] Bleach - Thousand-Year Blood War Part 2 - 01 (1080p).mkv', names)
                self.assertIn('[Erai-raws] Bleach - Thousand-Year Blood War Cour 2 - 01 [1080p].mkv', names)
                self.assertNotIn('[SubsPlease] Bleach - Thousand-Year Blood War Part 1 - 01 (1080p).mkv', names)
                self.assertNotIn('[Erai-raws] Bleach - Thousand-Year Blood War Cour 1 - 01 [1080p].mkv', names)
                self.assertEqual(len(result), 2)

    def test_multi_part_batch_range_filtering(self):
        # Part 2 episode 1 (global_ep = 17, ep_num = 1)
        sources = [
            {'name': '[SubsPlease] Shingeki no Kyojin (01-16) (1080p) [Batch]', 'type': 'torrent'},
            {'name': '[SubsPlease] Shingeki no Kyojin (17-28) (1080p) [Batch]', 'type': 'torrent'},
            {'name': '[SubsPlease] Shingeki no Kyojin (01-28) (1080p) [Batch]', 'type': 'torrent'},
        ]
        mapping_mock = {
            'thetvdb_season': 4,
            'thetvdb_part': 2,
            'anime_media_episodes': '1 - 12',
            'global_media_episodes': '17 - 28',
            'mal_title': 'Shingeki no Kyojin: The Final Season Part 2'
        }
        with patch.object(part_filter, '_user_wants_chinese', return_value=False):
            with patch.object(part_filter, '_get_mappings_info', return_value=mapping_mock):
                result = part_filter.filter_sources(sources, mal_id=48583, episode=1)
                names = [s['name'] for s in result]
                # Batch 01-16 does not cover episode 17, so it should be dropped!
                self.assertNotIn('[SubsPlease] Shingeki no Kyojin (01-16) (1080p) [Batch]', names)
                self.assertIn('[SubsPlease] Shingeki no Kyojin (17-28) (1080p) [Batch]', names)
                self.assertIn('[SubsPlease] Shingeki no Kyojin (01-28) (1080p) [Batch]', names)
                self.assertEqual(len(result), 2)

    def test_empty_or_none_sources_handled_gracefully(self):
        self.assertEqual(part_filter.filter_sources([]), [])
        self.assertEqual(part_filter.filter_sources(None), [])

    def test_multi_season_non_split_preserves_canonical_s03e01_and_s3_batch(self):
        """Regular Season 3 with cumulative global offset (25-36) must keep S03E01 & S3 [01-12] while dropping S01E01."""
        mapping_mock = {
            'thetvdb_id': 434704,
            'thetvdb_season': 3,
            'thetvdb_part': 2,
            'anime_media_episodes': '1 - 12',
            'global_media_episodes': '25 - 36',
            'mal_title': 'Tensei Kizoku, Kantei Skill de Nariagaru Dai 3 Ki',
        }
        sources = [
            {'name': '[Yameii] As a Reincarnated Aristocrat - S03E01 [English Dub]', 'type': 'torrent'},
            {'name': '[ToonsHub] As a Reincarnated Aristocrat S03E01 1080p CR WEB-DL DUAL AAC2.0', 'type': 'torrent'},
            {'name': '[ASW] Tensei Kizoku - 25 [1080p]', 'type': 'torrent'},
            {'name': '[Prejudice-Studio] Tensei Kizoku S3 [01-12] [1080p]', 'type': 'torrent'},
            {'name': '[Yameii] As a Reincarnated Aristocrat - S01E01 [English Dub]', 'type': 'torrent'},
        ]
        with patch.object(part_filter, '_user_wants_chinese', return_value=False), \
             patch.object(part_filter, '_get_mappings_info', return_value=mapping_mock), \
             patch.object(part_filter, 'part_info', return_value=(3, '', [])), \
             patch.object(part_filter, '_is_same_season_split_cour', return_value=False):
            result = part_filter.filter_sources(sources, mal_id=60601, episode=1, season=3)
            names = [s['name'] for s in result]
            self.assertIn('[Yameii] As a Reincarnated Aristocrat - S03E01 [English Dub]', names)
            self.assertIn('[ToonsHub] As a Reincarnated Aristocrat S03E01 1080p CR WEB-DL DUAL AAC2.0', names)
            self.assertIn('[ASW] Tensei Kizoku - 25 [1080p]', names)
            self.assertIn('[Prejudice-Studio] Tensei Kizoku S3 [01-12] [1080p]', names)
            self.assertNotIn('[Yameii] As a Reincarnated Aristocrat - S01E01 [English Dub]', names)

    def test_webdl_multi_audio_strictly_excludes_multi_subs_only_and_vostfr(self):
        """WEB-DL MULTi / DUAL audio detection must NEVER misclassify Multi-Subs-only or VF/VOSTFR releases as DUB."""
        from resources.lib.ui import source_utils

        should_pass_dub = [
            '[ToonsHub] As a Reincarnated Aristocrat S03E01 1080p CR WEB-DL MULTi AAC2.0 H.264',
            '[VARYG] The Apothecary Diaries S03E01 Locusts 1080p CR WEB-DL MULTi AAC2.0 H.264 (Multi-Subs)',
            '[ToonsHub] As a Reincarnated Aristocrat S03E01 1080p CR WEB-DL DUAL AAC2.0 H.264',
            '[Yameii] The Apothecary Diaries - S03E01 [English Dub] [CR WEB-DL 1080p]',
        ]
        must_reject_dub = [
            '[DKB] Kusuriya no Hitorigoto - S03E11 [1080p][HEVC x265 10bit][Multi-Subs][weekly]',
            '[Erai-raws] Kusuriya no Hitorigoto 3rd Season - 12 [1080p CR WEBRip HEVC AAC][MultiSub]',
            '[Trix] Kusuriya no Hitorigoto S03E11 [WEBRip 1080p AV1 Opus] (Multi Subs, VOSTFR)',
            '[VARYG] The Apothecary Diaries S03E11 The Banquet 1080p CR WEB-DL AAC2.0 H.264 (Multi-Subs)',
            '[ToonsHub] The Apothecary Diaries S03E11 1080p CR WEB-DL AAC2.0 H.264 (Multi-Subs)',
            '[Feibanyama] The Apothecary Diaries S03E01 [CR WebRip 1080p H265 Veryslow AAC Multi-Subs]',
            '[Kosaka] The Apothecary Diaries - S03E11 (WEBRip 1080p AV1 OPUS) [MultiSubs]',
            '[SubGroup] Show S03E01 1080p CR WEB-DL Multi-Subs AAC2.0 H.264',
            'The Apothecary Diaries S03E01 MULTi 1080p CR WEB-DL AAC2.0 x264-Tsundere-Raws (VF, FRENCH, VOSTFR)',
        ]

        for t in should_pass_dub:
            item = {'release_title': t, 'lang': source_utils.getAudio_lang(t), 'info': source_utils.getInfo(t)}
            self.assertIn(item['lang'], (0, 1, 3), f'Expected multi/dual/dub lang for: {t}')
            self.assertEqual(len(source_utils.filter_sources_by_audio([item], 2)), 1, f'Expected DUB keep for: {t}')

        for t in must_reject_dub:
            item = {'release_title': t, 'lang': source_utils.getAudio_lang(t), 'info': source_utils.getInfo(t)}
            self.assertEqual(item['lang'], 2, f'Multi-Subs/VOSTFR release MUST stay SUB (lang=2): {t}')
            self.assertEqual(len(source_utils.filter_sources_by_audio([item], 2)), 0, f'Must NOT pass DUB filter: {t}')

    def test_strip_season_titles_handles_season_dai_ki_and_year(self):
        from resources.lib.pages.torrent_base import TorrentScraperBase

        stripped = TorrentScraperBase._strip_season_titles([
            'Tensei Kizoku, Kantei Skill de Nariagaru Dai 3 Ki',
            "As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World Season 3",
            'Kusuriya no Hitorigoto (2026)',
            'Blue Exorcist: Beyond the Snow Saga',
        ])
        self.assertIn('Tensei Kizoku, Kantei Skill de Nariagaru', stripped)
        self.assertIn("As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World", stripped)
        self.assertIn('Kusuriya no Hitorigoto', stripped)
        self.assertIn('Blue Exorcist', stripped)

    def test_filter_sources_parses_pipe_query_and_keeps_non_split_s03e01_and_abs_ep(self):
        """Pipe-joined (A)|(B) queries on Season 3 must keep S03E01 & - 25 while dropping S01E01 & bare - 01."""
        from resources.lib.ui import source_utils

        show = (
            "(Tensei Kizoku, Kantei Skill de Nariagaru Dai 3 Ki)|"
            "(As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World Season 3)"
        )
        torrents = [
            {'name': '[ToonsHub] As a Reincarnated Aristocrat Ill Use My Appraisal Skill to Rise in the World S03E01 1080p CR WEB-DL DUAL AAC2.0', 'hash': 'h1'},
            {'name': "[Yameii] As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World - S03E01 [English Dub]", 'hash': 'h2'},
            {'name': 'As a Reincarnated Aristocrat Ill Use My Appraisal Skill to Rise in the World S03E01 Headman 1080p CR WEB-DL DUAL-VARYG', 'hash': 'h3'},
            {'name': '[ASW] Tensei Kizoku, Kantei Skill de Nariagaru - 25 [1080p HEVC]', 'hash': 'h4'},
            {'name': "[Yameii] As a Reincarnated Aristocrat, I'll Use My Appraisal Skill to Rise in the World - S01E01 [English Dub]", 'hash': 'bad_s1'},
            {'name': '[SubsPlease] Tensei Kizoku, Kantei Skill de Nariagaru - 01 [1080p]', 'hash': 'bad_ep1'},
        ]
        kept = source_utils.filter_sources(
            'nyaa', torrents, 60601, season='03', episode='01', part=2, show_title=show, absolute_episode=25
        )
        kept_hashes = {x['hash'] for x in kept}
        self.assertEqual(kept_hashes, {'h1', 'h2', 'h3', 'h4'})

    def test_nekobt_get_episode_ids_resolves_season3_ep1_when_absolute_episode_is_25(self):
        """nekoBT must match S03E01 (local episode=1) when absolute_episode=25 is absent from season 3."""
        from resources.lib.pages import nekobt

        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {
            'data': {
                'episodes': [
                    {'id': 358691, 'season': 1, 'episode': 1},
                    {'id': 358703, 'season': 2, 'episode': 1},
                    {'id': 358715, 'season': 3, 'episode': 1},
                ]
            }
        }
        src = nekobt.Sources()
        with patch('resources.lib.pages.nekobt.client.get', return_value=fake_resp):
            ids = src._get_episode_ids('s8146', season=3, episode=1, absolute_episode=25, season_episode=None)
        self.assertEqual(ids, ['358715'])


if __name__ == '__main__':
    unittest.main()
