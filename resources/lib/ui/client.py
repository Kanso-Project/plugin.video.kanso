"""
client.py - Kanso HTTP Client Plugin Adapter & Challenge Bypass Layer
======================================================================
Wraps shared transport leaf `kanso_service.http_client` with plugin-bound
`ConnectivityGate`, disk cookie storage (`control.dataPath`), and
Cloudflare/DDoS-Guard/FlareSolverr challenge solvers while preserving
every `resources.lib.ui.client.*` mock/patch target.
"""

# -*- coding: utf-8 -*-

import gzip
import http.client
import io
import json
import os
import threading
import time
import urllib.parse
import urllib.request

from resources.lib.ui import control
from kanso_service import http_client as _http, sync as _kanso_sync
from kanso_service.connectivity import (
    _DNS_ERROR_SUBSTRINGS,
    _DNS_ERRNOS,
    _tls_req_state,
    ConnectivityGatedError,
    is_dns_or_network_drop,
    ConnectivityGate as _LeafConnectivityGate,
    bypass_connectivity_gate,
)

# ── Direct Re-Exports from Shared Transport Leaf ──────────────────────────
TRANSLATEPATH = _http.TRANSLATEPATH
CERT_FILE = _http.CERT_FILE
_COOKIE_HEADER = _http._COOKIE_HEADER
_HEADER_RE = _http._HEADER_RE
_JSON_RAISE = _http._JSON_RAISE

_SessionOpenerDict = _http._SessionOpenerDict
_session_lock = _http._session_lock
_session_cookies = _http._session_cookies
_session_openers = _http._session_openers
_session_timestamps = _http._session_timestamps
_SESSION_TIMEOUT = _http._SESSION_TIMEOUT
_USERAGENT_CACHE_TTL = _http._USERAGENT_CACHE_TTL
_CLEANUP_EVERY_N_REQUESTS = _http._CLEANUP_EVERY_N_REQUESTS

Response = _http.Response
Session = _http.Session
request = _http.request
_build_response = _http._build_response
clear_session = _http.clear_session
_validate_url_scheme = _http._validate_url_scheme
_get_ssl_context = _http._get_ssl_context
_cleanup_old_sessions = _http._cleanup_old_sessions
_get_cached_useragent = _http._get_cached_useragent
_basic_request = _http._basic_request
_add_request_header = _http._add_request_header
_get_result = _http._get_result
randomagent = _http.randomagent
randommobileagent = _http.randommobileagent
agent = _http.agent
byteify = _http.byteify
strip_cookie_url = _http.strip_cookie_url
_url_with_headers = _http._url_with_headers
_strip_url = _http._strip_url
parse_retry_after = _http.parse_retry_after


# ═══════════════════════════════════════════════════════════════════════════
#  Plugin-Bound Connectivity Gate
# ═══════════════════════════════════════════════════════════════════════════

def _client_verify_connectivity():
    from resources.lib.ui import domains
    return domains.is_internet_available(timeout=1.0)


class ConnectivityGate(_LeafConnectivityGate):
    """Plugin-bound ConnectivityGate routing window props, metrics, and probe through control/domains."""

    def __init__(self, ttl_seconds=15.0, distinct_window_s=5.0, min_distinct_hosts=2):
        super().__init__(
            ttl_seconds=ttl_seconds,
            distinct_window_s=distinct_window_s,
            min_distinct_hosts=min_distinct_hosts,
            get_prop_fn=lambda k: control.homeWindow.getProperty(k),
            set_prop_fn=lambda k, v: control.homeWindow.setProperty(k, v),
            clear_prop_fn=lambda k: control.homeWindow.clearProperty(k),
            metric_fn=lambda ev, **kw: control.log_metric(ev, **kw),
            verify_connectivity_fn=_client_verify_connectivity,
        )


_connectivity_gate = ConnectivityGate()


def is_connectivity_gate_tripped() -> bool:
    return _connectivity_gate.is_tripped()


def clear_connectivity_gate():
    _connectivity_gate.reset()


# ═══════════════════════════════════════════════════════════════════════════
#  HTTP Verbs - Thin Delegators Preserving `patch('...client.request')`
# ═══════════════════════════════════════════════════════════════════════════

def get(url, headers=None, timeout=10, verify=True, cookies=None, params=None, redirect=True, bypass_gate=False, retry_429=False):
    """Requests-like GET. Returns a Response object."""
    result = request(
        url, headers=headers or {}, timeout=timeout, verify=verify,
        cookie=cookies, params=params, redirect=redirect,
        output='extended', use_session=True, bypass_gate=bypass_gate, retry_429=retry_429,
    )
    return _build_response(result, url)


def post(url, data=None, json_data=None, headers=None, timeout=10, verify=True, cookies=None, params=None, retry_429=False):
    """Requests-like POST. Returns a Response object."""
    if json_data:
        result = request(
            url, post=json_data, jpost=True, headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    else:
        result = request(
            url, post=data, headers=headers or {}, timeout=timeout,
            verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    return _build_response(result, url)


def put(url, data=None, json_data=None, headers=None, timeout=10, verify=True, cookies=None, params=None, retry_429=False):
    """Requests-like PUT. Returns a Response object."""
    if json_data:
        result = request(
            url, post=json_data, jpost=True, method='PUT', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    else:
        result = request(
            url, post=data, method='PUT', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    return _build_response(result, url)


def patch(url, data=None, json_data=None, headers=None, timeout=10, verify=True, cookies=None, params=None, retry_429=False):
    """Requests-like PATCH. Returns a Response object."""
    if json_data:
        result = request(
            url, post=json_data, jpost=True, method='PATCH', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    else:
        result = request(
            url, post=data, method='PATCH', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    return _build_response(result, url)


def delete(url, data=None, json_data=None, headers=None, timeout=10, verify=True, cookies=None, params=None, retry_429=False):
    """Requests-like DELETE. Returns a Response object."""
    if json_data:
        result = request(
            url, post=json_data, jpost=True, method='DELETE', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    elif data:
        result = request(
            url, post=data, method='DELETE', headers=headers or {},
            timeout=timeout, verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    else:
        result = request(
            url, method='DELETE', headers=headers or {}, timeout=timeout,
            verify=verify, cookie=cookies, params=params,
            output='extended', use_session=True, retry_429=retry_429,
        )
    return _build_response(result, url)


def head(url, headers=None, timeout=10, verify=True, cookies=None, params=None, retry_429=False):
    """Requests-like HEAD (headers only, no body). Returns a Response object."""
    result = request(
        url, headers=headers or {}, timeout=timeout, verify=verify,
        cookie=cookies, params=params, limit='0',
        output='extended', use_session=True, retry_429=retry_429,
    )
    resp = _build_response(result, url)
    resp._raw_content = ''
    return resp


def session_request(url, method='GET', data=None, headers=None, timeout=10, verify=True):
    """Session-based request that maintains cookies across calls."""
    uri = urllib.parse.urlparse(url)
    domain = uri.scheme + '://' + uri.netloc
    if method.upper() == 'POST':
        result = request(url, post=data, headers=headers or {}, timeout=timeout, verify=verify, use_session=True, output='extended')
    else:
        result = request(url, headers=headers or {}, timeout=timeout, verify=verify, use_session=True, output='extended')

    if result and isinstance(result, tuple) and len(result) >= 5:
        content, _response_code, _response_headers, _request_headers, cookie, _response_url = result
        if cookie:
            with _session_lock:
                _session_cookies[domain] = cookie
        return content
    if result:
        return result
    return None


# ═══════════════════════════════════════════════════════════════════════════
#  Disk Cookie Storage
# ═══════════════════════════════════════════════════════════════════════════

def store(ftext, fname):
    safe_name = os.path.basename(fname)
    fpath = os.path.join(control.dataPath, safe_name)
    control.atomic_write_text(fpath, ftext)


def retrieve(fname):
    safe_name = os.path.basename(fname)
    fpath = os.path.join(control.dataPath, safe_name)
    if control.pathExists(fpath):
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                return f.read()
        except Exception as e:
            control.log(f"retrieve error for {safe_name}: {e}", 'warning')
            return None
    return None


def _lookup_disk_cookies(url, req_headers):
    cpath = os.path.basename(urllib.parse.urlparse(url).netloc)
    txt_path = os.path.join(control.dataPath, cpath + '.txt')
    json_path = os.path.join(control.dataPath, cpath + '.json')
    if control.pathExists(txt_path):
        ccookie = retrieve(cpath + '.txt')
        if ccookie:
            req_headers['Cookie'] = ccookie
    elif control.pathExists(json_path):
        raw_json = retrieve(cpath + '.json')
        if raw_json:
            cfhdrs = control.loads_json(raw_json, default={})
            if isinstance(cfhdrs, dict):
                req_headers.update(cfhdrs)


# ═══════════════════════════════════════════════════════════════════════════
#  Challenge Bypass - Cloudflare & DDoS-Guard via FlareSolverr
# ═══════════════════════════════════════════════════════════════════════════

_FS_FAIL_CACHE = {}
_FS_FAIL_LOCK = threading.Lock()
_FS_FAIL_TTL = 600.0
_GC_DOMAINS_CACHE = {'base_url': '', 'ts': 0.0, 'domains': frozenset()}
_GC_DOMAINS_TTL = 30.0


def clear_fs_fail_cache():
    """Clear cached FlareSolverr negative host cooldowns and Gatecrasher domain cache."""
    with _FS_FAIL_LOCK:
        _FS_FAIL_CACHE.clear()
        _GC_DOMAINS_CACHE['base_url'] = ''
        _GC_DOMAINS_CACHE['ts'] = 0.0
        _GC_DOMAINS_CACHE['domains'] = frozenset()


def _gatecrasher_base_url():
    fs_url = (control.getSetting('fs_url') or '').strip()
    if not fs_url.startswith('http'):
        return ''
    base = fs_url.rstrip('/')
    if base.lower().endswith('/v1'):
        base = base[:-3].rstrip('/')
    return base


def _gatecrasher_has_cached_domain(url):
    """Return True if a configured Gatecrasher service holds a live vaulted session for *url*."""
    host = (urllib.parse.urlparse(url or '').hostname or '').lower().strip('.')
    if not host:
        return False
    base = _gatecrasher_base_url()
    if not base:
        return False

    now = time.time()
    cached_domains = None
    with _FS_FAIL_LOCK:
        if _GC_DOMAINS_CACHE['base_url'] == base and (now - _GC_DOMAINS_CACHE['ts']) < _GC_DOMAINS_TTL:
            cached_domains = _GC_DOMAINS_CACHE['domains']

    if cached_domains is None:
        discovered = set()
        conn = None
        try:
            parsed_base = urllib.parse.urlparse(base)
            conn_host = parsed_base.hostname or ''
            if conn_host:
                if parsed_base.scheme.lower() == 'https':
                    conn = http.client.HTTPSConnection(conn_host, parsed_base.port or 443, timeout=4.0)
                else:
                    conn = http.client.HTTPConnection(conn_host, parsed_base.port or 80, timeout=4.0)
                base_path = (parsed_base.path or '').rstrip('/')
                conn.request('GET', f'{base_path}/api/v1/domains', headers={'Accept': 'application/json'})
                resp = conn.getresponse()
                raw_body = resp.read()
                if resp.status == 200:
                    payload = control.loads_json(raw_body.decode('utf-8', errors='ignore'), default={})
                    if isinstance(payload, dict) and isinstance(payload.get('domains'), list):
                        for entry in payload['domains']:
                            if isinstance(entry, dict) and entry.get('configured') and not entry.get('expired'):
                                dom = str(entry.get('domain') or '').lower().strip('.')
                                if dom:
                                    discovered.add(dom)
        except Exception:
            discovered = set()
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        cached_domains = frozenset(discovered)
        with _FS_FAIL_LOCK:
            _GC_DOMAINS_CACHE['base_url'] = base
            _GC_DOMAINS_CACHE['ts'] = time.time()
            _GC_DOMAINS_CACHE['domains'] = cached_domains

    if not cached_domains:
        return False
    bare = host[4:] if host.startswith('www.') else host
    if host in cached_domains or bare in cached_domains:
        return True
    parts = bare.split('.')
    for idx in range(1, len(parts) - 1):
        if '.'.join(parts[idx:]) in cached_domains:
            return True
    return False


def _is_fs_host_in_cooldown(url):
    host = urllib.parse.urlparse(url or '').netloc.lower()
    if not host:
        return False
    with _FS_FAIL_LOCK:
        ts = _FS_FAIL_CACHE.get(host)
        if ts is not None and (time.time() - ts) < _FS_FAIL_TTL:
            return True
        if ts is not None:
            _FS_FAIL_CACHE.pop(host, None)
    return False


def _record_fs_host_failure(url):
    host = urllib.parse.urlparse(url or '').netloc.lower()
    if host:
        with _FS_FAIL_LOCK:
            _FS_FAIL_CACHE[host] = time.time()


def _clear_fs_host_failure(url):
    host = urllib.parse.urlparse(url or '').netloc.lower()
    if host:
        with _FS_FAIL_LOCK:
            _FS_FAIL_CACHE.pop(host, None)


def _is_cf_hard_waf_block(body):
    """Detect unsolvable Cloudflare IP/ASN WAF blocks where FlareSolverr cannot help."""
    if not body or not isinstance(body, str):
        return False
    if 'Attention Required! | Cloudflare' in body:
        return True
    if 'Sorry, you have been blocked' in body and 'cf-error-details' in body:
        return True
    return False


def _is_cf_solvable_challenge(error_code, headers, body):
    """Detect solvable Cloudflare JS/Turnstile challenges including modern cf-mitigated headers."""
    if error_code not in (403, 429, 503):
        return False
    if _is_cf_hard_waf_block(body):
        return False
    try:
        cf_mitigated = (headers.get('cf-mitigated') or headers.get('Cf-Mitigated') or '') if headers else ''
    except Exception:
        cf_mitigated = ''
    if 'challenge' in cf_mitigated.lower():
        return True
    text = body if isinstance(body, str) else ''
    return any(
        marker in text
        for marker in (
            '__cf_chl_f_tk',
            '__cf_chl_jschl_tk__=',
            '/cdn-cgi/challenge-platform/',
            '<title>Just a moment...</title>',
            'Enable JavaScript and cookies to continue',
        )
    )


def _is_ddg_challenge(status_code, server, body):
    """Detect DDoS-Guard 403/503 blocks as well as HTTP 200 JS challenge interstitials."""
    text = body if isinstance(body, str) else ''
    srv = (server or '').lower()
    if 'ddos-guard' in srv and int(status_code or 0) in (403, 429, 503):
        return True
    if any(marker in text for marker in ('check.ddos-guard.net', '<title>DDoS-Guard</title>', '__ddg_mark_')):
        return True
    return False


def _format_solved_response(solved, req_headers, output, start_time):
    """Format a direct FlareSolverr solution dict into client.request()'s requested output shape."""
    body = solved.get('body', '')
    status = int(solved.get('status') or 200)
    raw_headers = solved.get('headers') if isinstance(solved.get('headers'), dict) else {}
    norm_headers = {str(k).title(): str(v) for k, v in raw_headers.items()}
    if 'Content-Type' not in norm_headers:
        norm_headers['Content-Type'] = 'text/html; charset=utf-8'
    cookie_str = solved.get('cookie', '')
    final_url = solved.get('url', '')

    if output == 'cookie':
        return cookie_str
    if output == 'elapsed':
        return int((time.time() * 1000) - start_time)
    if output == 'geturl':
        return final_url
    if output == 'headers':
        return norm_headers
    if output == 'status_code':
        return status
    if output == 'extended':
        return (body, str(status), norm_headers, req_headers, cookie_str, final_url)
    return body


def _execute_flaresolverr(target_url, timeout=None, post=None, return_only_cookies=False):
    """Execute a FlareSolverr v3 request with bounded timeout and per-host negative caching."""
    fs_url = (control.getSetting('fs_url') or '').strip()
    if not fs_url.startswith('http'):
        control.log('Sorry, malformed flaresolverr url')
        return None
    if _is_fs_host_in_cooldown(target_url):
        control.log('Skipping FlareSolverr for %s (host in failure cooldown).' % target_url)
        return None

    fs_setting_timeout = control.getInt('fs_timeout')
    effective_sec = fs_setting_timeout if fs_setting_timeout and fs_setting_timeout > 0 else 30
    effective_sec = min(max(int(effective_sec), 15), 60)

    if post is not None:
        post_str = post.decode('utf-8', errors='ignore') if isinstance(post, (bytes, bytearray)) else str(post)
        payload = {
            'cmd': 'request.post',
            'url': target_url,
            'postData': post_str,
            'returnOnlyCookies': bool(return_only_cookies),
            'maxTimeout': effective_sec * 1000,
        }
    else:
        payload = {
            'cmd': 'request.get',
            'url': target_url,
            'returnOnlyCookies': bool(return_only_cookies),
            'maxTimeout': effective_sec * 1000,
        }

    resp = _basic_request(fs_url, post=payload, timeout=float(effective_sec + 5.0), jpost=True)
    if not resp:
        _record_fs_host_failure(target_url)
        control.log('%s returned %s.' % (target_url, repr(resp)))
        return None

    parsed = control.loads_json(resp, default={})
    soln = parsed.get('solution') if isinstance(parsed, dict) and parsed.get('status') in ('ok', None) else None
    if not isinstance(soln, dict):
        _record_fs_host_failure(target_url)
        control.log('%s returned invalid response. Could not collect tokens.' % target_url)
        return None

    _clear_fs_host_failure(target_url)
    return soln


class cfcookie:
    def __init__(self):
        self.cookie = None
        self.ua = None
        self.last_solution = None

    def get(self, netloc, timeout):
        try:
            self.netloc = netloc
            self.timeout = timeout
            self._get_cookie(netloc, timeout)
            if self.cookie is not None:
                cfdata = json.dumps({'Cookie': self.cookie, 'User-Agent': self.ua})
                store(cfdata, urllib.parse.urlparse(netloc).netloc + '.json')
            return (self.cookie, self.ua)
        except Exception as e:
            control.log('%s returned an error. Could not collect tokens - Error: %s.' % (netloc, str(e)))
            return (self.cookie, self.ua)

    def solve_request(self, url, timeout=None, post=None):
        """Fetch target URL directly via FlareSolverr Chromium to avoid JA3/JA4 TLS fingerprint rejection."""
        try:
            soln = _execute_flaresolverr(url, timeout=timeout, post=post, return_only_cookies=False)
            if not soln:
                return None
            status = int(soln.get('status') or 500)
            cookies_raw = soln.get('cookies') if isinstance(soln.get('cookies'), list) else []
            cookie_str = '; '.join([
                '%s=%s' % (i.get('name'), i.get('value'))
                for i in cookies_raw
                if isinstance(i, dict) and i.get('name')
            ])
            ua_str = soln.get('userAgent')
            if status < 400 and cookie_str:
                self.cookie = cookie_str
                self.ua = ua_str
                host = urllib.parse.urlparse(url).netloc
                if host:
                    store(json.dumps({'Cookie': cookie_str, 'User-Agent': ua_str}), host + '.json')
            self.last_solution = {
                'body': soln.get('response'),
                'status': status,
                'headers': soln.get('headers') if isinstance(soln.get('headers'), dict) else {},
                'cookie': cookie_str,
                'ua': ua_str,
                'url': soln.get('url') or url,
            }
            return self.last_solution
        except Exception as e:
            control.log('FlareSolverr solve_request failed for %s: %s' % (url, str(e)))
            return None

    def _get_cookie(self, netloc, timeout):
        soln = _execute_flaresolverr(netloc, timeout=timeout, return_only_cookies=True)
        if not soln:
            return
        if int(soln.get('status') or 500) < 300:
            cookies_raw = soln.get('cookies') if isinstance(soln.get('cookies'), list) else []
            cookie = '; '.join([
                '%s=%s' % (i.get('name'), i.get('value'))
                for i in cookies_raw
                if isinstance(i, dict) and i.get('name')
            ])
            if 'cf_clearance' in cookie or '__cf_bm' in cookie:
                self.cookie = cookie
                self.ua = soln.get('userAgent')
            else:
                control.log('%s returned cookies without cf_clearance. Could not collect tokens.' % netloc)


class ddgcookie:
    def __init__(self):
        self.cookie = None
        self.ua = None
        self.last_solution = None

    def get(self, netloc, timeout):
        try:
            self.netloc = netloc
            self.timeout = timeout
            self._get_cookie(netloc, timeout)
            if self.cookie is not None:
                cfdata = json.dumps({'Cookie': self.cookie, 'User-Agent': self.ua})
                store(cfdata, urllib.parse.urlparse(netloc).netloc + '.json')
            return (self.cookie, self.ua)
        except Exception as e:
            control.log('%s returned an error. Could not collect tokens - Error: %s.' % (netloc, str(e)))
            return (self.cookie, self.ua)

    def solve_request(self, url, timeout=None, post=None):
        """Fetch DDoS-Guard target URL directly via FlareSolverr and persist modern __ddg* cookies."""
        try:
            soln = _execute_flaresolverr(url, timeout=timeout, post=post, return_only_cookies=False)
            if not soln:
                return None
            status = int(soln.get('status') or 500)
            cookies_raw = soln.get('cookies') if isinstance(soln.get('cookies'), list) else []
            ddg_pairs = [
                '%s=%s' % (i.get('name'), i.get('value'))
                for i in cookies_raw
                if isinstance(i, dict) and i.get('name') and 'ddg' in str(i.get('name')).lower()
            ]
            cookie_str = '; '.join(ddg_pairs) or '; '.join([
                '%s=%s' % (i.get('name'), i.get('value'))
                for i in cookies_raw
                if isinstance(i, dict) and i.get('name')
            ])
            ua_str = soln.get('userAgent')
            if status < 400 and cookie_str:
                self.cookie = cookie_str
                self.ua = ua_str
                host = urllib.parse.urlparse(url).netloc
                if host:
                    store(json.dumps({'Cookie': cookie_str, 'User-Agent': ua_str}), host + '.json')
            self.last_solution = {
                'body': soln.get('response'),
                'status': status,
                'headers': soln.get('headers') if isinstance(soln.get('headers'), dict) else {},
                'cookie': cookie_str,
                'ua': ua_str,
                'url': soln.get('url') or url,
            }
            return self.last_solution
        except Exception as e:
            control.log('FlareSolverr DDG solve_request failed for %s: %s' % (url, str(e)))
            return None

    def _get_cookie(self, netloc, timeout):
        soln = _execute_flaresolverr(netloc, timeout=timeout, return_only_cookies=True)
        if not soln:
            return
        if int(soln.get('status') or 500) < 300:
            cookies_raw = soln.get('cookies') if isinstance(soln.get('cookies'), list) else []
            cookie = '; '.join([
                '%s=%s' % (i.get('name'), i.get('value'))
                for i in cookies_raw
                if isinstance(i, dict) and i.get('name') and 'ddg' in str(i.get('name')).lower()
            ])
            if any(k in cookie for k in ('__ddg1_', '__ddg2_', '__ddg8_', '__ddg9_', '__ddg10_')) or '__ddg' in cookie:
                self.cookie = cookie
                self.ua = soln.get('userAgent')
            else:
                control.log('%s returned cookies without __ddg* tokens. Could not collect tokens.' % netloc)


def _handle_http_error_challenge(
    *, e, url, req_headers, opener, post, jpost, close, redirect, error, verify,
    timeout, output, tls_version, use_session, start_time,
):
    server = e.info().get('Server')
    if server and 'cloudflare' in server.lower():
        if e.info().get('Content-Encoding', '').lower() == 'gzip':
            with gzip.GzipFile(fileobj=io.BytesIO(e.read())) as f:
                result = f.read()
        else:
            result = e.read()
        result = result.decode('utf-8', errors='ignore')
        error_code = e.code

        # If Gatecrasher already holds a live vaulted session for this host (e.g. animepahe.pw),
        # delegate directly to /v1 before hard-WAF / cf-alert-error fast-fail short-circuits it.
        if (
            error_code in (403, 429, 503)
            and (_is_cf_hard_waf_block(result) or (error_code == 403 and 'cf-alert-error' in result))
            and control.getBool('fs_enable')
            and _gatecrasher_has_cached_domain(url)
        ):
            url_parsed = urllib.parse.urlparse(url)
            cf_solver = cfcookie()
            can_direct_solve = (post is None) or (not jpost)
            solved = cf_solver.solve_request(url, timeout, post=post if can_direct_solve else None) if can_direct_solve else None
            if solved and solved.get('status', 500) < 400 and solved.get('body') is not None:
                if use_session and solved.get('cookie'):
                    with _session_lock:
                        _session_cookies['%s://%s' % (url_parsed.scheme, url_parsed.netloc)] = solved['cookie']
                return True, 'return', _format_solved_response(solved, req_headers, output, start_time)

        if _is_cf_hard_waf_block(result):
            url_parsed = urllib.parse.urlparse(url)
            netloc = '%s://%s/' % (url_parsed.scheme, url_parsed.netloc)
            control.log('%s returned a hard Cloudflare WAF IP/ASN block; skipping FlareSolverr.' % netloc)
            if output == 'extended':
                try:
                    err_headers = dict([(item[0].title(), item[1]) for item in list(e.info().items())])
                except Exception:
                    err_headers = {}
                return True, 'return', (result, str(error_code), err_headers, req_headers, '', getattr(e, 'url', url))
            if error is True:
                return True, 'return', result
            return True, 'return', None

        if error_code == 403 and 'cf-alert-error' in result and not tls_version:
            control.log(f"Cloudflare 403 detected for {url}, trying TLS 1.2 bypass")
            for tls_ver in ('TLSv1_2',):
                try:
                    control.log(f"Attempting {tls_ver} bypass")
                    retry_response = request(
                        url, close=close, redirect=redirect, error=error, verify=verify,
                        post=post, headers=req_headers, timeout=timeout, output=output,
                        tls_version=tls_ver, use_session=use_session, jpost=jpost,
                    )
                    if retry_response:
                        if output == 'extended' and isinstance(retry_response, tuple) and len(retry_response) >= 2:
                            try:
                                if int(retry_response[1]) >= 400:
                                    continue
                            except (ValueError, TypeError):
                                pass
                        control.log(f"{tls_ver} bypass successful")
                        return True, 'return', retry_response
                except Exception as retry_error:
                    control.log(f"{tls_ver} bypass failed: {str(retry_error)}")
                    continue
            control.log("All TLS bypass attempts failed")
            if output == 'extended':
                try:
                    err_headers = dict([(item[0].title(), item[1]) for item in list(e.info().items())])
                except Exception:
                    err_headers = {}
                return True, 'return', (result, str(error_code), err_headers, req_headers, '', getattr(e, 'url', url))
            if not error:
                return True, 'return', None
            return True, 'response', e

        if _is_cf_solvable_challenge(error_code, e.info(), result):
            url_parsed = urllib.parse.urlparse(url)
            netloc = '%s://%s/' % (url_parsed.scheme, url_parsed.netloc)
            if control.getBool('fs_enable'):
                cf_solver = cfcookie()
                can_direct_solve = (post is None) or (not jpost)
                solved = cf_solver.solve_request(url, timeout, post=post if can_direct_solve else None) if can_direct_solve else None
                if solved and solved.get('status', 500) < 400 and solved.get('body') is not None:
                    if use_session and solved.get('cookie'):
                        with _session_lock:
                            _session_cookies['%s://%s' % (url_parsed.scheme, url_parsed.netloc)] = solved['cookie']
                    return True, 'return', _format_solved_response(solved, req_headers, output, start_time)

                cf_cookie, cf_ua = (cf_solver.cookie, cf_solver.ua) if can_direct_solve else cf_solver.get(netloc, timeout)
                if cf_cookie is None:
                    control.log('%s has an unsolvable Cloudflare challenge.' % (netloc))
                    if output == 'extended':
                        try:
                            err_headers = dict([(item[0].title(), item[1]) for item in list(e.info().items())])
                        except Exception:
                            err_headers = {}
                        return True, 'return', (result, str(error_code), err_headers, req_headers, '', getattr(e, 'url', url))
                    if not error:
                        return True, 'return', None
                if cf_cookie:
                    req_headers['Cookie'] = cf_cookie
                if cf_ua:
                    req_headers['User-Agent'] = cf_ua
                req = urllib.request.Request(url, data=post)
                _add_request_header(req, req_headers)
                return True, 'response', opener.open(req, timeout=float(timeout) if timeout is not None else 15.0)
            control.log('%s has a Cloudflare challenge.' % (netloc))
            if output == 'extended':
                try:
                    err_headers = dict([(item[0].title(), item[1]) for item in list(e.info().items())])
                except Exception:
                    err_headers = {}
                return True, 'return', (result, str(error_code), err_headers, req_headers, '', getattr(e, 'url', url))
            if not error:
                return True, 'return', None
            return True, 'response', e

        if output == 'extended':
            try:
                err_headers = dict([(item[0].title(), item[1]) for item in list(e.info().items())])
            except Exception:
                err_headers = {}
            return True, 'return', (result, str(error_code), err_headers, req_headers, '', getattr(e, 'url', url))
        if error is True:
            return True, 'return', result
        return True, 'return', None

    if server and 'ddos-guard' in server.lower() and e.code in (403, 429, 503):
        url_parsed = urllib.parse.urlparse(url)
        netloc = '%s://%s/' % (url_parsed.scheme, url_parsed.netloc)
        if control.getBool('fs_enable'):
            ddg_solver = ddgcookie()
            can_direct_solve = (post is None) or (not jpost)
            solved = ddg_solver.solve_request(url, timeout, post=post if can_direct_solve else None) if can_direct_solve else None
            if solved and solved.get('status', 500) < 400 and solved.get('body') is not None:
                if use_session and solved.get('cookie'):
                    with _session_lock:
                        _session_cookies['%s://%s' % (url_parsed.scheme, url_parsed.netloc)] = solved['cookie']
                return True, 'return', _format_solved_response(solved, req_headers, output, start_time)

            ddg_cookie, ddg_ua = (ddg_solver.cookie, ddg_solver.ua) if can_direct_solve else ddg_solver.get(netloc, timeout)
            if ddg_cookie is None:
                control.log('%s has an unsolvable DDos-Guard challenge.' % (netloc))
                if not error:
                    return True, 'return', None
            if ddg_cookie:
                req_headers['Cookie'] = ddg_cookie
            if ddg_ua:
                req_headers['User-Agent'] = ddg_ua
            req = urllib.request.Request(url, data=post)
            _add_request_header(req, req_headers)
            return True, 'response', opener.open(req, timeout=float(timeout) if timeout is not None else 15.0)
        control.log('%s has a DDoS-Guard challenge.' % (netloc))
        if not error:
            return True, 'return', None
        return True, 'response', e

    return False, None, None


def _handle_body_challenge(
    *, url, response, result, req_headers, post, jpost, timeout, output, start_time, use_session, close,
):
    if _is_ddg_challenge(getattr(response, 'code', 200), response.headers.get('Server', ''), result):
        url_parsed = urllib.parse.urlparse(url)
        if control.getBool('fs_enable') and ((post is None) or (not jpost)):
            solved = ddgcookie().solve_request(url, timeout, post=post)
            if solved and solved.get('status', 500) < 400 and solved.get('body') is not None:
                if close:
                    response.close()
                if use_session and solved.get('cookie'):
                    with _session_lock:
                        _session_cookies['%s://%s' % (url_parsed.scheme, url_parsed.netloc)] = solved['cookie']
                return True, _format_solved_response(solved, req_headers, output, start_time)
    return False, None


# Wire plugin hooks into shared transport leaf while preserving dynamic test patches on client.*
_http.configure_hooks(
    log_fn=lambda msg, level='debug': control.log(msg, level),
    verify_ssl_fn=lambda: control.getBool('general.verify_ssl', default=True),
    cookie_lookup_fn=_lookup_disk_cookies,
    http_error_handler_fn=_handle_http_error_challenge,
    body_challenge_handler_fn=_handle_body_challenge,
    clear_solver_cache_fn=clear_fs_fail_cache,
    connectivity_gate=_connectivity_gate,
    wait_abort_fn=lambda s: control.monitor.waitForAbort(s),
    ssl_context_fn=lambda verify=True: _get_ssl_context(verify=verify),
    request_fn=lambda *a, **kw: request(*a, **kw),
)
_kanso_sync.configure_hooks(http_get_fn=lambda url, **kw: get(url, **kw))
