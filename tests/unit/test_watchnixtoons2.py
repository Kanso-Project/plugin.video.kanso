"""
test_watchnixtoons2.py - Unit Tests for WatchNixtoons2 Scraper Engine
====================================================================
Tests dynamic embed API origin derivation, embed detection order,
ad-verify payload construction with dynamic netlocs, and responsive abort loops.
"""

# Standardized Otaku Test Bootstrap
import os
import sys

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_TEST_DIR, '..' if os.path.basename(_TEST_DIR) in ('unit', 'integration', 'lint') else '.'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_TESTS_DIR = os.path.join(_REPO_ROOT, 'tests')
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import conftest  # Centralized Kodi mock harness  # noqa: F401

import unittest
from unittest.mock import patch, MagicMock

from resources.lib.pages.watchnixtoons2 import Sources as WNT2Sources
from resources.lib.ui import control


class TestWatchNixtoons2Scraper(unittest.TestCase):
    def setUp(self):
        control.clearSettingsCache()
        self.scraper = WNT2Sources()

    def tearDown(self):
        control.cleanup()

    def test_embed_api_origin_derivation(self):
        """Verify dynamic derivation of embed origins from various mirror schemes and netlocs."""
        self.assertEqual(
            self.scraper._embed_api_origin('https://embed.wcostream.com/inc/embed/index.php?pid=123'),
            'https://embed.wcostream.com/'
        )
        self.assertEqual(
            self.scraper._embed_api_origin('https://cdn2.wcostream.cc/embed/player.php'),
            'https://cdn2.wcostream.cc/'
        )
        self.assertEqual(
            self.scraper._embed_api_origin('http://mirror.wco.tv/inc/embed/index.php'),
            'http://mirror.wco.tv/'
        )
        self.assertEqual(
            self.scraper._embed_api_origin('//mirror.wco.tv/inc/embed/index.php'),
            'https://mirror.wco.tv/'
        )
        # Fallback for invalid or missing netloc
        self.assertEqual(
            self.scraper._embed_api_origin('not-a-valid-url'),
            'https://embed.wcostream.com/'
        )

    def test_find_embed_url_vjs_iframe(self):
        """Verify vjs_iframe pattern detection and is_vhs flag."""
        html = '''
        <div class="player-container">
            <iframe id="cizgi-vjs-1" class="vjs_iframe" rel="nofollow" src="https://embed.wcostream.com/inc/embed/index.php?pid=999"></iframe>
        </div>
        '''
        url, is_vhs = self.scraper._find_embed_url(html, 'https://www.wcostream.tv/watch-anime')
        self.assertEqual(url, 'https://embed.wcostream.com/inc/embed/index.php?pid=999')
        self.assertTrue(is_vhs)

    def test_find_embed_url_uploads(self):
        """Verify uploads iframe pattern detection."""
        html = '''
        <div class="video">
            <iframe id="cizgiuploads0" src="/inc/embed/uploads.php?id=abc123"></iframe>
        </div>
        '''
        url, is_vhs = self.scraper._find_embed_url(html, 'https://www.wcostream.tv/watch-anime')
        self.assertEqual(url, 'https://www.wcostream.tv/inc/embed/uploads.php?id=abc123')
        self.assertFalse(is_vhs)

    def test_api_source_candidates_uses_dynamic_origin(self):
        """Verify _api_source_candidates uses the dynamic embed origin rather than hardcoded domain."""
        player_html = '''
        <script>
            $.getJSON("/inc/embed/video-json.php?id=xyz789", function(data) {
                console.log(data);
            });
        </script>
        <div data-link="/inc/embed/getvidlink.php?v=123"></div>
        '''
        embed_url = 'https://custom-mirror.wcostream.net/inc/embed/index.php?pid=555'
        candidates = self.scraper._api_source_candidates(player_html, embed_url)

        self.assertTrue(any(c.startswith('https://custom-mirror.wcostream.net/') for c in candidates))
        for c in candidates:
            self.assertNotIn('https://embed.wcostream.com', c)

    @patch.object(WNT2Sources, '_make_request')
    @patch('resources.lib.ui.control.monitor.waitForAbort', return_value=False)
    def test_run_wco_ad_verify_uses_dynamic_origin(self, mock_wait, mock_make_request):
        """Verify _prepare_embed_player_url runs index.php + pre-init.js?v2 + advertisement.js + ad-verify using dynamic origin."""
        mock_make_request.return_value = 'ok'
        embed_url = 'https://stream.wco-edge.org/inc/embed/index.php?pid=4321'

        res = self.scraper._prepare_embed_player_url(embed_url)

        self.assertIsNotNone(res)
        self.assertTrue(res.startswith('https://stream.wco-edge.org/inc/embed/video-js-old.php'))

        calls = mock_make_request.call_args_list
        self.assertEqual(len(calls), 4)
        self.assertEqual(embed_url, calls[0][0][0])
        self.assertEqual('https://stream.wco-edge.org/inc/embed/pre-init.js?v2', calls[1][0][0])
        self.assertIn('https://stream.wco-edge.org/assets/ads/advertisement.js', calls[2][0][0])
        self.assertEqual('https://stream.wco-edge.org/ad-verify', calls[3][0][0])
        self.assertEqual(calls[3][1]['headers'].get('Origin'), 'https://stream.wco-edge.org')
        mock_wait.assert_called_with(5.5)

    def test_find_embed_url_skips_vhs_paywall_when_free_embed_present(self):
        """Verify _find_embed_url skips vhs.wcostream.com / pre=1 paywall iframes when free index.php embed exists."""
        html = '''
        <div class="episode-descp">
            <iframe src="https://vhs.wcostream.com/?uuid=abc&pre=1"></iframe>
            <iframe src="https://embed.wcostream.com/inc/embed/index.php?file=test.flv&pid=999"></iframe>
        </div>
        '''
        url, is_vhs = self.scraper._find_embed_url(html, 'https://www.wcostream.tv/watch-anime')
        self.assertEqual(url, 'https://embed.wcostream.com/inc/embed/index.php?file=test.flv&pid=999')
        self.assertFalse(is_vhs)

    @patch.object(WNT2Sources, '_make_request')
    @patch('resources.lib.ui.control.monitor.waitForAbort', return_value=True)
    def test_run_wco_ad_verify_aborts_cleanly(self, mock_wait, mock_make_request):
        """Verify _run_wco_ad_verify returns None immediately when waitForAbort returns True."""
        mock_make_request.return_value = MagicMock(text='ok')
        embed_url = 'https://stream.wco-edge.org/inc/embed/index.php?pid=4321'

        res = self.scraper._prepare_embed_player_url(embed_url)
        self.assertIsNone(res)

    @patch.object(WNT2Sources, '_make_request')
    @patch.object(WNT2Sources, '_follow_redirect_url', side_effect=lambda u, _r: u)
    def test_episode_title_strips_watch_prefix_for_relevance_gate(self, _mock_redir, mock_make_request):
        """WCO 'Watch <Show> Episode N English Dubbed' link titles must normalize so relevance_gate keeps them."""
        from resources.lib.ui import source_utils

        mock_make_request.return_value = (
            '<html><body>'
            '<a href="/cop-craft-episode-1-english-dubbed" '
            'title="Watch Cop Craft Episode 1 English Dubbed online">'
            'Cop Craft Episode 1 English Dubbed</a>'
            '</body></html>'
        )
        eps = self.scraper.get_episodes_from_series('https://www.wcostream.tv/anime/cop-craft')
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]['title'], 'Cop Craft Episode 1 English Dubbed')

        src = self.scraper._build_direct_source(
            'Watch Cop Craft Episode 1 English Dubbed', 'DUB', 3,
            'https://cdn.example/getvid?evid=abc', 'https://embed.example/', 3, 'API FHD DUB'
        )
        self.assertEqual(src['release_title'], 'Cop Craft Episode 1 English Dubbed - DUB')
        score = source_utils.score_title_candidate('Cop Craft', src['release_title'])
        self.assertGreaterEqual(score, 100)

        # Bare WCO episode link text without series name ('Episode 1 English Dubbed FullHD')
        bare_ep = {
            'title': 'Episode 1 English Dubbed FullHD',
            'series_title': 'Goblin Slayer',
            'url': 'https://www.wcostream.tv/goblin-slayer-episode-1-english-dubbed',
        }
        formatted = self.scraper._format_source_title(bare_ep)
        self.assertEqual(formatted, 'Goblin Slayer - Episode 1 English Dubbed FullHD')
        bare_src = self.scraper._build_direct_source(
            formatted, 'DUB', 3,
            'https://cdn.example/getvid?evid=def', 'https://embed.example/', 3, 'API FHD DUB'
        )
        self.assertGreaterEqual(
            source_utils.score_title_candidate('Goblin Slayer', bare_src['release_title']),
            100,
        )


if __name__ == '__main__':
    unittest.main()
