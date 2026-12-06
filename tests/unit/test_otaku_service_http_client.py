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

import email.utils
import io
import ssl
import time
import unittest
import urllib.error
from email.message import Message
from unittest.mock import MagicMock, patch

from resources.lib.ui import client
from kanso_service import http_client


def _make_429_error(url, retry_after=None):
    hdrs = Message()
    if retry_after is not None:
        hdrs['Retry-After'] = str(retry_after)
    return urllib.error.HTTPError(url, 429, 'Too Many Requests', hdrs, io.BytesIO(b'rate limited'))


class TestOtakuServiceHttpClient(unittest.TestCase):
    """Wave 2 unit tests for kanso_service/http_client.py (Leaf #9) and ui/client.py adapter."""

    def setUp(self):
        client.clear_session()
        client.clear_connectivity_gate()

    def tearDown(self):
        client.clear_session()
        client.clear_connectivity_gate()

    # ── Re-export identity & verb dispatch continuity (Catch #3) ──────────

    def test_client_reexports_leaf_classes_and_verbs_dispatch_through_client_request(self):
        """Catch #3: classes/utilities are direct re-exports; all 6 HTTP verbs + session_request + Session honor patch('...client.request')."""
        self.assertIs(client.Response, http_client.Response)
        self.assertIs(client.Session, http_client.Session)
        self.assertIs(client._session_openers, http_client._session_openers)
        self.assertIs(client.parse_retry_after, http_client.parse_retry_after)

        fake_tuple = ('{"ok":true}', '200', {'Content-Type': 'application/json'}, {}, 'sid=abc', 'https://example.com/x')
        with patch.object(client, 'request', return_value=fake_tuple) as mock_req:
            self.assertEqual(client.get('https://example.com/x').status_code, 200)
            self.assertEqual(client.post('https://example.com/x', json_data={'a': 1}).status_code, 200)
            self.assertEqual(client.put('https://example.com/x', data={'a': 1}).status_code, 200)
            self.assertEqual(client.patch('https://example.com/x', json_data={'a': 1}).status_code, 200)
            self.assertEqual(client.delete('https://example.com/x').status_code, 200)
            self.assertEqual(client.head('https://example.com/x').text, '')
            self.assertEqual(client.session_request('https://example.com/x'), '{"ok":true}')
            sess = client.Session()
            self.assertEqual(sess.get('https://example.com/x').cookies.get('sid'), 'abc')
            sess.close()
            self.assertEqual(mock_req.call_count, 8)

    # ── PROTOCOL_TLS_CLIENT & SSRF scheme validation ──────────────────────

    def test_ssl_context_uses_protocol_tls_client_for_verified_and_unverified(self):
        """Verify _get_ssl_context builds modern PROTOCOL_TLS_CLIENT contexts without mutating global ssl."""
        http_client._VERIFIED_SSL_CONTEXT = None
        http_client._UNVERIFIED_SSL_CONTEXT = None

        verified = http_client._get_ssl_context(verify=True)
        unverified = http_client._get_ssl_context(verify=False)

        self.assertIsInstance(verified, ssl.SSLContext)
        self.assertEqual(verified.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(verified.check_hostname)

        self.assertIsInstance(unverified, ssl.SSLContext)
        self.assertEqual(unverified.verify_mode, ssl.CERT_NONE)
        self.assertFalse(unverified.check_hostname)

    def test_validate_url_scheme_blocks_non_http_and_empty_urls(self):
        """Negative: file://, ftp://, javascript:, empty strings, and None are blocked."""
        for bad in ('file:///etc/passwd', 'ftp://example.com/a', 'javascript:alert(1)', '', None, '   '):
            with self.assertRaises(ValueError):
                http_client._validate_url_scheme(bad)
        self.assertEqual(http_client._validate_url_scheme('//cdn.example.com/a'), 'https://cdn.example.com/a')
        self.assertIsNone(http_client.request('file:///etc/passwd'))

    # ── parse_retry_after & opt-in retry_429=False/True ───────────────────

    def test_parse_retry_after_numeric_http_date_capped_and_malformed(self):
        """Happy + negative/edge: parses numeric & HTTP-date headers, caps to max_wait=3.0, rejects garbage."""
        self.assertAlmostEqual(http_client.parse_retry_after({'Retry-After': '1.5'}, max_wait=3.0), 1.5)
        self.assertAlmostEqual(http_client.parse_retry_after({'retry-after': '999'}, max_wait=3.0), 3.0)
        self.assertAlmostEqual(http_client.parse_retry_after({'Retry-After': '-5'}, max_wait=3.0), 0.1)
        self.assertAlmostEqual(http_client.parse_retry_after({'Retry-After': 'not-a-date'}, max_wait=3.0), 0.5)
        self.assertAlmostEqual(http_client.parse_retry_after(None, max_wait=3.0), 0.5)

        future_date = email.utils.formatdate(time.time() + 10.0, usegmt=True)
        self.assertAlmostEqual(http_client.parse_retry_after({'Retry-After': future_date}, max_wait=3.0), 3.0)

    def test_retry_429_disabled_by_default_and_retries_once_when_opted_in(self):
        """Decision #3: default retry_429=False does not retry; retry_429=True backs off <=3s via waitForAbort and retries once."""
        fake_ok = MagicMock()
        fake_ok.code = 200
        fake_ok.url = 'https://api.example.com/data'
        fake_ok.headers = {'Content-Type': 'application/json'}
        fake_ok.info.return_value = fake_ok.headers
        fake_ok.read.return_value = b'{"ok": 1}'

        opener_mock = MagicMock()
        opener_mock.open.side_effect = [_make_429_error('https://api.example.com/data', '999'), fake_ok]

        waits = []
        saved_wait = http_client._hooks['wait_abort_fn']
        try:
            http_client._hooks['wait_abort_fn'] = lambda s: (waits.append(s) or False)
            with patch('kanso_service.http_client.urllib.request.build_opener', return_value=opener_mock):
                resp = http_client.get('https://api.example.com/data', timeout=0.5, retry_429=True)
        finally:
            http_client._hooks['wait_abort_fn'] = saved_wait

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'ok': 1})
        self.assertEqual(len(waits), 1)
        self.assertLessEqual(waits[0], 3.0)
        self.assertEqual(opener_mock.open.call_count, 2)
        # Verify sub-second float timeout was preserved without int() truncation
        self.assertEqual(opener_mock.open.call_args_list[0][1]['timeout'], 0.5)

    def test_retry_429_aborts_immediately_when_wait_for_abort_returns_true(self):
        """Negative: Kodi shutdown (waitForAbort -> True) aborts 429 retry without issuing second request."""
        opener_mock = MagicMock()
        opener_mock.open.side_effect = [_make_429_error('https://api.example.com/abort', '2')]

        saved_wait = http_client._hooks['wait_abort_fn']
        try:
            http_client._hooks['wait_abort_fn'] = lambda _s: True
            with patch('kanso_service.http_client.urllib.request.build_opener', return_value=opener_mock):
                resp = http_client.get('https://api.example.com/abort', retry_429=True)
        finally:
            http_client._hooks['wait_abort_fn'] = saved_wait

        self.assertEqual(resp.status_code, 0)
        self.assertEqual(opener_mock.open.call_count, 1)

    def test_response_json_default_and_malformed_body_handling(self):
        """Negative: malformed JSON returns default when provided and raises ValueError otherwise."""
        r = http_client.Response('<html>502 Bad Gateway</html>', status_code=502)
        self.assertFalse(bool(r))
        self.assertEqual(r.json(default={'fallback': True}), {'fallback': True})
        with self.assertRaises(ValueError):
            r.json()


if __name__ == '__main__':
    unittest.main()
