# -*- coding: utf-8 -*-
"""Unit tests for pure-Python HTTPS .torrent metadata parsing & per-episode size resolution."""

import unittest
from unittest.mock import MagicMock, patch

from resources.lib.pages import Sources as PageSources
from resources.lib.pages import animetosho, nyaa, scraper_bridge
from resources.lib.pages.torrent_base import TorrentScraperBase
from resources.lib.ui import torrent_meta


def _bencode(obj):
    """Minimal bencode encoder helper for constructing synthetic .torrent fixtures."""
    if isinstance(obj, int):
        return f'i{obj}e'.encode('ascii')
    if isinstance(obj, bytes):
        return f'{len(obj)}:'.encode('ascii') + obj
    if isinstance(obj, str):
        raw = obj.encode('utf-8')
        return f'{len(raw)}:'.encode('ascii') + raw
    if isinstance(obj, list):
        return b'l' + b''.join(_bencode(item) for item in obj) + b'e'
    if isinstance(obj, dict):
        parts = [b'd']
        for k in sorted(obj.keys(), key=lambda x: x if isinstance(x, bytes) else x.encode('utf-8')):
            kb = k if isinstance(k, bytes) else k.encode('utf-8')
            parts.append(_bencode(kb))
            parts.append(_bencode(obj[k]))
        parts.append(b'e')
        return b''.join(parts)
    raise TypeError(f'Unsupported type: {type(obj)}')


def _make_multifile_torrent(files_spec):
    """Build a valid bencoded multi-file .torrent payload from [(path_parts, length, extra_dict), ...]."""
    file_entries = []
    for item in files_spec:
        path_parts, length = item[0], item[1]
        extra = item[2] if len(item) > 2 else {}
        entry = {'length': length, 'path': list(path_parts)}
        entry.update(extra)
        file_entries.append(entry)
    return _bencode({
        'announce': 'http://nyaa.tracker.wf:7777/announce',
        'info': {
            'name': 'Show Complete BD',
            'piece length': 262144,
            'pieces': b'\x00' * 20,
            'files': file_entries,
        },
    })


class TestTorrentMetaBencode(unittest.TestCase):
    def test_bdecode_and_extract_multifile_skips_padding_and_supports_utf8(self):
        payload = _make_multifile_torrent([
            (['Episodes', '[GHOST] Bodacious Space Pirates - 01 [BD 1080p].mkv'], 2_100_000_000),
            (['Episodes', '[GHOST] Bodacious Space Pirates - 10 [BD 1080p].mkv'], 2_350_000_000),
            (['.pad', '262144'], 262144, {'attr': b'p'}),
            (['_____padding_file_0_if you see this file'], 65536),
            (['Extras', 'NCOP.mkv'], 180_000_000),
            (['fallback.mkv'], 1_900_000_000, {'path.utf-8': ['Episodes', 'Mouretsu Pirates - 11.mkv']}),
        ])
        files = torrent_meta.extract_files_from_torrent_bytes(payload)
        self.assertEqual(len(files), 4)
        self.assertEqual(files[0], ('Episodes/[GHOST] Bodacious Space Pirates - 01 [BD 1080p].mkv', 2_100_000_000))
        self.assertEqual(files[1], ('Episodes/[GHOST] Bodacious Space Pirates - 10 [BD 1080p].mkv', 2_350_000_000))
        self.assertEqual(files[2], ('Extras/NCOP.mkv', 180_000_000))
        self.assertEqual(files[3], ('Episodes/Mouretsu Pirates - 11.mkv', 1_900_000_000))

    def test_extract_single_file_torrent(self):
        payload = _bencode({
            'info': {
                'name': '[SubsPlease] Frieren - 01 (1080p).mkv',
                'length': 1_450_000_000,
                'piece length': 262144,
                'pieces': b'\x00' * 20,
            },
        })
        files = torrent_meta.extract_files_from_torrent_bytes(payload)
        self.assertEqual(files, [('[SubsPlease] Frieren - 01 (1080p).mkv', 1_450_000_000)])

    def test_bdecode_rejects_malformed_html_and_oversized_payloads(self):
        self.assertEqual(torrent_meta.extract_files_from_torrent_bytes(b'<html>404 Not Found</html>'), [])
        self.assertEqual(torrent_meta.extract_files_from_torrent_bytes(b''), [])
        self.assertEqual(torrent_meta.extract_files_from_torrent_bytes(b'd4:info'), [])
        self.assertEqual(torrent_meta.extract_files_from_torrent_bytes('not-bytes'), [])
        with self.assertRaises(ValueError):
            torrent_meta.bdecode(b'i123')
        with self.assertRaises(ValueError):
            torrent_meta.bdecode(b'l' * 40 + b'e' * 40)
        with self.assertRaises(ValueError):
            torrent_meta.bdecode(b'd1:a' + b'x' * (torrent_meta._MAX_TORRENT_BYTES + 1))

    def test_match_episode_file_size_prefers_main_episode_over_extras(self):
        files = [
            ('Extras/NCOP 01.mkv', 150_000_000),
            ('Extras/NCED 01.mkv', 140_000_000),
            ('Show - 01 [BD 1080p].mkv', 1_800_000_000),
            ('Show - 10 [BD 1080p].mkv', 2_450_000_000),
            ('Show - 10 [BD 1080p].ass', 95_000),
        ]
        ep10_bytes, ep_count = torrent_meta.match_episode_file_size(files, {10})
        self.assertEqual(ep10_bytes, 2_450_000_000)
        self.assertEqual(ep_count, 2)

        ep1_bytes, ep_count1 = torrent_meta.match_episode_file_size(files, {1})
        self.assertEqual(ep1_bytes, 1_800_000_000)
        self.assertEqual(ep_count1, 2)

        # Unmatched episode returns 0 bytes but preserves exact main video count for division fallback
        miss_bytes, miss_count = torrent_meta.match_episode_file_size(files, {26})
        self.assertEqual(miss_bytes, 0)
        self.assertEqual(miss_count, 2)


class TestTorrentMetaFetchAndEnrich(unittest.TestCase):
    def test_fetch_torrent_files_caches_by_infohash(self):
        payload = _make_multifile_torrent([
            (['Show - 01.mkv'], 1_500_000_000),
            (['Show - 10.mkv'], 2_200_000_000),
        ])
        mock_resp = MagicMock(status_code=200, content=payload)
        cache_store = {}

        def _fake_peek(key, duration=24):
            raw = cache_store.get(key)
            if raw is None:
                return None
            import json
            return json.loads(raw)

        def _fake_insert(key, val):
            cache_store[key] = val

        with patch('resources.lib.ui.torrent_meta.database.peek', side_effect=_fake_peek), \
             patch('resources.lib.ui.torrent_meta.database.cache_insert', side_effect=_fake_insert), \
             patch('resources.lib.ui.torrent_meta.client.get', return_value=mock_resp) as mock_get, \
             patch('resources.lib.ui.torrent_meta.control.abort_requested', return_value=False), \
             patch('resources.lib.ui.torrent_meta.client.is_connectivity_gate_tripped', return_value=False):
            first = torrent_meta.fetch_torrent_files('ABC123', 'https://nyaa.si/download/123.torrent')
            second = torrent_meta.fetch_torrent_files('abc123', 'https://animetosho.net/storage/torrent/abc.torrent')

        self.assertEqual(len(first), 2)
        self.assertEqual(second, [['Show - 01.mkv', 1_500_000_000], ['Show - 10.mkv', 2_200_000_000]])
        # Second call (even with a different provider URL for the same infohash) hits cache -> 1 HTTP call total
        mock_get.assert_called_once()

    def test_enrich_pack_episode_sizes_dedups_hashes_and_skips_uncached_and_single_ep(self):
        payload = _make_multifile_torrent([
            (['[GHOST] Bodacious Space Pirates - 01.mkv'], 2_000_000_000),
            (['[GHOST] Bodacious Space Pirates - 10.mkv'], 1_850_000_000),
            (['[GHOST] Bodacious Space Pirates - 11.mkv'], 2_100_000_000),
        ])
        mock_resp = MagicMock(status_code=200, content=payload)

        sources = [
            {
                'release_title': '[GHOST] Bodacious Space Pirates (BD 1080p Dual Audio)',
                'hash': 'a' * 40,
                'cached': True,
                'provider': 'nyaa',
                'debrid_provider': 'premiumize',
                'episode_re': '10',
                'byte_size': int(55.4 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/999.torrent',
            },
            # Same hash on a second Debrid provider -> should NOT trigger a duplicate download
            {
                'release_title': '[GHOST] Bodacious Space Pirates (BD 1080p Dual Audio)',
                'hash': 'a' * 40,
                'cached': True,
                'provider': 'nyaa',
                'debrid_provider': 'torbox',
                'episode_re': '10',
                'byte_size': int(55.4 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/999.torrent',
            },
            # Uncached pack -> must be skipped
            {
                'release_title': '[GHOST] Show Complete Batch',
                'hash': 'b' * 40,
                'cached': False,
                'package': True,
                'provider': 'nyaa',
                'episode_re': '10',
                'byte_size': int(40.0 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/888.torrent',
            },
            # Single-episode torrent -> must be skipped
            {
                'release_title': '[SubsPlease] Show - 10 (1080p).mkv',
                'hash': 'c' * 40,
                'cached': True,
                'provider': 'nyaa',
                'episode_re': '10',
                'byte_size': int(1.4 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/777.torrent',
            },
            # Already has exact SeaDex episode_byte_size -> must be skipped
            {
                'release_title': '[Judas] Show [Batch]',
                'hash': 'd' * 40,
                'cached': True,
                'package': True,
                'provider': 'seadex',
                'episode_re': '10',
                'byte_size': int(20.0 * (1024 ** 3)),
                'episode_byte_size': 650_000_000,
                'torrent_url': 'https://nyaa.si/download/666.torrent',
            },
        ]

        with patch('resources.lib.ui.torrent_meta.database.peek', return_value=None), \
             patch('resources.lib.ui.torrent_meta.database.cache_insert'), \
             patch('resources.lib.ui.torrent_meta.client.get', return_value=mock_resp) as mock_get, \
             patch('resources.lib.ui.torrent_meta.control.abort_requested', return_value=False), \
             patch('resources.lib.ui.torrent_meta.client.is_connectivity_gate_tripped', return_value=False):
            enriched = torrent_meta.enrich_pack_episode_sizes(sources, media_type='episode')

        self.assertEqual(enriched, 2)
        mock_get.assert_called_once_with('https://nyaa.si/download/999.torrent', timeout=4.0)
        self.assertEqual(sources[0]['episode_byte_size'], 1_850_000_000)
        self.assertEqual(sources[0]['pack_episode_count'], 3)
        self.assertEqual(sources[1]['episode_byte_size'], 1_850_000_000)
        self.assertNotIn('episode_byte_size', sources[2])
        self.assertNotIn('episode_byte_size', sources[3])


class TestTorrentMetaScraperAndSortIntegration(unittest.TestCase):
    def test_seadex_sets_exact_episode_byte_size_from_files(self):
        ext_sd = scraper_bridge._get_external_torrent_module('seadex')
        self.assertIsNotNone(ext_sd)
        sd_ext = ext_sd.Sources()
        torrents = [{
            'hash': 'f' * 40,
            'group': 'GHOST',
            'tracker': 'Nyaa',
            'best': True,
            'dual': True,
            'files': [
                ('[GHOST] Show - 01.mkv', 2_000_000_000),
                ('[GHOST] Show - 10.mkv', 1_750_000_000),
                ('Extras/NCOP.mkv', 120_000_000),
            ],
        }]
        entries = sd_ext.format_torrents_for_episode(torrents, episodes={10}, is_movie=False)
        self.assertEqual(entries[0]['episode_byte_size'], 1_750_000_000)
        self.assertEqual(entries[0]['pack_episode_count'], 2)
        view = scraper_bridge.SeaDexBridgeSources.parse_seadex_view(entries[0], '10')
        self.assertEqual(view['episode_byte_size'], 1_750_000_000)

    def test_nyaa_and_animetosho_capture_torrent_url_and_dedup_preserves_it(self):
        nyaa_html = (
            '<div class="table-responsive"><table><tbody>'
            '<tr class="success">'
            '<td></td>'
            '<td><a href="/view/1"></a><a href="/view/1" title="[GHOST] Show Complete (BD 1080p)">[GHOST] Show Complete (BD 1080p)</a></td>'
            '<td class="text-center"><a href="/download/12345.torrent">DL</a>'
            '<a href="magnet:?xt=urn:btih:' + 'e' * 40 + '&dn=Show">Mag</a></td>'
            '<td class="text-center">55.4 GiB</td>'
            '<td class="text-center">2025-01-01</td>'
            '<td class="text-center">5</td>'
            '<td class="text-center">1</td>'
            '<td class="text-center">100</td>'
            '</tr></tbody></table></div>'
        )
        ns = nyaa.Sources()
        with patch.object(ns, '_fetch_html', return_value=nyaa_html), \
             patch('resources.lib.pages.nyaa.source_utils.filter_sources', side_effect=lambda _p, lst, *_a, **_kw: lst):
            parsed = ns._fetch_and_filter_episodes('https://nyaa.si/', {}, 8917, '10', '01', None)
        self.assertEqual(parsed[0]['torrent_url'], 'https://nyaa.si/download/12345.torrent')
        nyaa_src = TorrentScraperBase.build_torrent_source(parsed[0], '10', 'nyaa', parse_size_str=True)
        self.assertEqual(nyaa_src['torrent_url'], 'https://nyaa.si/download/12345.torrent')

        # AnimeTosho relative dllink resolves to https://animetosho.net/...
        from bs4 import BeautifulSoup
        at_html = (
            '<div class="home_list_entry">'
            '<div class="link"><a href="/view/1">[GHOST] Show Complete (BD 1080p)</a></div>'
            '<div class="size">55.4 GiB</div>'
            '<a class="dllink" href="/storage/torrent/abc.torrent">Torrent</a>'
            '<a href="magnet:?xt=urn:btih:' + 'e' * 40 + '">Magnet</a>'
            '</div>'
        )
        at = animetosho.Sources()
        at_parsed = at._parse_content_entries(BeautifulSoup(at_html, 'html.parser'))
        self.assertEqual(at_parsed[0]['torrent'], 'https://animetosho.net/storage/torrent/abc.torrent')
        at_src = TorrentScraperBase.build_torrent_source(at_parsed[0], '10', 'animetosho', parse_size_str=True)
        self.assertEqual(at_src['torrent_url'], 'https://animetosho.net/storage/torrent/abc.torrent')

        # Dedup preserves torrent_url & episode_byte_size even if higher-seeder copy lacks them
        bitsearch_winner = {
            'hash': 'e' * 40,
            'debrid_provider': 'premiumize',
            'provider': 'bitsearch',
            'seeders': 50,
            'byte_size': int(55.4 * (1024 ** 3)),
        }
        seadex_loser = {
            'hash': 'e' * 40,
            'debrid_provider': 'premiumize',
            'provider': 'seadex',
            'seeders': 0,
            'episode_byte_size': 1_900_000_000,
            'package': True,
            'is_pack': True,
        }
        deduped = PageSources._dedup_cross_provider_torrents([bitsearch_winner, nyaa_src | {'debrid_provider': 'premiumize'}, seadex_loser])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]['torrent_url'], 'https://nyaa.si/download/12345.torrent')
        self.assertEqual(deduped[0]['episode_byte_size'], 1_900_000_000)

    def test_sort_sources_uses_exact_torrent_meta_and_falls_back_to_episode_division(self):
        # Pack A (55.4 GB total, exact Ep 10 file = 1.9 GB via .torrent) -> PASSES 3 GB maxGB
        payload_pass = _make_multifile_torrent([
            (['[GHOST] Bodacious Space Pirates - 10 [BD 1080p].mkv'], int(1.9 * (1024 ** 3))),
            (['[GHOST] Bodacious Space Pirates - 11 [BD 1080p].mkv'], int(2.2 * (1024 ** 3))),
        ])
        # Pack B (30 GB total, 26 eps -> avg 1.15 GB, BUT actual Ep 10 file is 4.5 GB!) -> REJECTED by 3 GB maxGB
        payload_fail = _make_multifile_torrent([
            (['[Bloat] Bodacious Space Pirates - 10 [BD 1080p].mkv'], int(4.5 * (1024 ** 3))),
            (['[Bloat] Bodacious Space Pirates - 11 [BD 1080p].mkv'], int(1.0 * (1024 ** 3))),
        ])

        def _fake_get(url, timeout=4.0):
            if 'pass.torrent' in url:
                return MagicMock(status_code=200, content=payload_pass)
            if 'fail.torrent' in url:
                return MagicMock(status_code=200, content=payload_fail)
            return MagicMock(status_code=404, content=b'')

        torrents = [
            {
                'release_title': '[GHOST] Bodacious Space Pirates (BD 1080p Dual Audio)',
                'hash': '1' * 40,
                'type': 'torrent',
                'quality': 2,
                'provider': 'nyaa',
                'debrid_provider': 'premiumize',
                'cached': True,
                'episode_re': '10',
                'size': '55.40 GB',
                'byte_size': int(55.4 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/pass.torrent',
                'info': ['1080P', 'DUAL-AUDIO'],
                'lang': 2,
                'seeders': 2,
            },
            {
                'release_title': '[Bloat] Bodacious Space Pirates (BD 1080p Dual Audio)',
                'hash': '2' * 40,
                'type': 'torrent',
                'quality': 2,
                'provider': 'nyaa',
                'debrid_provider': 'premiumize',
                'cached': True,
                'episode_re': '10',
                'size': '30.00 GB',
                'byte_size': int(30.0 * (1024 ** 3)),
                'torrent_url': 'https://nyaa.si/download/fail.torrent',
                'info': ['1080P', 'DUAL-AUDIO'],
                'lang': 2,
                'seeders': 5,
            },
            # Pack C: magnet-only (no torrent_url) -> falls back to real DB ep count (55.4 / 26 = 2.13 GB <= 3 GB)
            {
                'release_title': '[MagnetOnly] Bodacious Space Pirates (BD 1080p Dual Audio)',
                'hash': '3' * 40,
                'type': 'torrent',
                'quality': 2,
                'provider': 'bitsearch',
                'debrid_provider': 'premiumize',
                'cached': True,
                'episode_re': '10',
                'size': '55.40 GB',
                'byte_size': int(55.4 * (1024 ** 3)),
                'info': ['1080P', 'DUAL-AUDIO'],
                'lang': 2,
                'seeders': 3,
            },
        ]

        int_settings = {
            'general.minResolution': 0,
            'general.maxResolution': 4,
            'general.fileFilter': 2,
            'general.episode.maxGB': 3,
            'general.source': 0,
        }
        num_settings = {'general.episode.minGB': 0.0}

        with patch('resources.lib.pages.control.getInt', side_effect=lambda k, default=0: int_settings.get(k, default)), \
             patch('resources.lib.pages.control.getNumber', side_effect=lambda k, default=0.0: num_settings.get(k, default)), \
             patch('resources.lib.pages.control.getBool', return_value=False), \
             patch('resources.lib.pages.control.getStringList', return_value=[]), \
             patch('resources.lib.pages.control.getSetting', return_value=''), \
             patch('resources.lib.pages.database.get_show', return_value={'kodi_meta': '{"episodes": 26}'}), \
             patch('resources.lib.pages.database.get_show_meta', return_value=None), \
             patch('resources.lib.pages.database.get_mapping_aliases', return_value=[]), \
             patch('resources.lib.pages.database.get_anilist_enrichment_batch', return_value={}), \
             patch('resources.lib.pages.database.get_mappings', return_value={}), \
             patch('resources.lib.pages.database.get_series_override', return_value=None), \
             patch('resources.lib.ui.torrent_meta.database.peek', return_value=None), \
             patch('resources.lib.ui.torrent_meta.database.cache_insert'), \
             patch('resources.lib.ui.torrent_meta.client.get', side_effect=_fake_get), \
             patch('resources.lib.ui.torrent_meta.control.abort_requested', return_value=False), \
             patch('resources.lib.ui.torrent_meta.client.is_connectivity_gate_tripped', return_value=False):
            result = PageSources.sortSources(
                torrents, [], [], [], [],
                'episode', 24, mal_id=8917, show_title='Bodacious Space Pirates',
            )

        hashes = {s['hash'] for s in result}
        self.assertIn('1' * 40, hashes)      # Exact 1.9 GB from .torrent -> kept
        self.assertNotIn('2' * 40, hashes)   # Exact 4.5 GB from .torrent -> rejected (> 3 GB)
        self.assertIn('3' * 40, hashes)      # Magnet-only fallback (55.4/26 = 2.13 GB) -> kept


if __name__ == '__main__':
    unittest.main()
