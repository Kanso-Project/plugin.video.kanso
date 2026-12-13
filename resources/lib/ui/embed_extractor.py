"""embed_extractor.py - Video Embed Extraction Engine
===================================================
Resolves playable video URLs from embed/hosting sites.
Each extractor is registered via __register_extractor and looked up
by URL prefix in load_video_from_url().

Sections
--------
Extractor Dispatch   - load_video_from_url, registry lookup
Helper Functions     - packed-data unpacking, header appending, URL checking
Individual Extractors- one __extract_* per embed host
Extractor Registry   - __register_extractor calls at module level
"""

import base64
import json
import random
import re
import string
import time
import urllib.error
import urllib.parse
import xbmcvfs
import os

from resources.lib.ui import client, control, jsunpack
from resources.lib.ui.pyaes import AESModeOfOperationCBC, Decrypter, Encrypter


_EMBED_EXTRACTORS = {}
_EDGE_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.0.0 Safari/537.36 Edg/116.0.1938.62'
_FF_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/117.0'


# ═══════════════════════════════════════════════════════════════════════════
#  Extractor Dispatch
# ═══════════════════════════════════════════════════════════════════════════

def load_video_from_url(in_url):
    found_extractor = None

    for extractor in list(_EMBED_EXTRACTORS.keys()):
        if in_url.startswith(extractor):
            found_extractor = _EMBED_EXTRACTORS[extractor]
            break

    if found_extractor is None:
        control.log("[*E*] No extractor found for %s" % in_url, level='info')
        return None

    try:
        if found_extractor['preloader'] is not None:
            control.log("Modifying Url: %s" % in_url)
            in_url = found_extractor['preloader'](in_url)

        data = found_extractor['data']
        if data is not None:
            return found_extractor['parser'](in_url,
                                             data)

        control.log("Probing source: %s" % in_url)

        headers = None
        if '|' in in_url:
            in_url, headers_str = in_url.split('|', 1)
            headers = dict([item.split('=', 1) for item in headers_str.split('&') if '=' in item])
            for header in headers:
                headers[header] = urllib.parse.unquote_plus(headers[header])

        response = client.get(in_url, headers=headers)
        return found_extractor['parser'](response.url,
                                         response.text,
                                         response.headers.get('Referer'))
    except urllib.error.URLError:
        return None  # Dead link, Skip result
    except Exception:
        raise

    return None


# ═══════════════════════════════════════════════════════════════════════════
#  Helper Functions
# ═══════════════════════════════════════════════════════════════════════════

def __get_packed_data(html):
    packed_data = ''
    for match in re.finditer(r'''(eval\s*\(function\(p,a,c,k,e,.*?)</script>''', html, re.DOTALL | re.I):
        r = match.group(1)
        t = re.findall(r'(eval\s*\(function\(p,a,c,k,e,)', r, re.DOTALL | re.IGNORECASE)
        if len(t) == 1:
            if jsunpack.detect(r):
                packed_data += jsunpack.unpack(r)
        else:
            t = r.split('eval')
            t = ['eval' + x for x in t if x]
            for r in t:
                if jsunpack.detect(r):
                    packed_data += jsunpack.unpack(r)
    return packed_data


def __append_headers(headers):
    return '|%s' % '&'.join(['%s=%s' % (key, urllib.parse.quote_plus(headers[key])) for key in headers])


def __check_video_list(refer_url, vidlist, add_referer=False,
                       ignore_cookie=False):
    nlist = []
    headers = {}
    if add_referer:
        headers.update({'Referer': refer_url})
    for item in vidlist:
        try:
            item_url = item[1]
            response = client.get(item_url, headers=headers)
            if not response or str(response.status_code) != '200':
                status = response.status_code if response else 'failed'
                control.log("[*] Skiping Invalid Url: %s - status = %s" % (item[1], status), level='error')
                continue  # Skip Item.

            out_url = response.url
            if ignore_cookie:
                out_url = client.strip_cookie_url(out_url)

            nlist.append((item[0], out_url, item[2]))
        except Exception as e:
            # Just don't add source.
            control.log('Error when checking: {0}'.format(e), level='error')
            pass

    return nlist


def __check_video(url):
    response = client.get(url)
    if not response or str(response.status_code) not in ['200', '201']:
        url = None

    return url


# ═══════════════════════════════════════════════════════════════════════════
#  Individual Extractors
# ═══════════════════════════════════════════════════════════════════════════

def __extract_yourupload(url, page_content, referer=None):
    r = re.search(r"jwplayerOptions\s*=\s*{\s*file:\s*'([^']+)", page_content)
    headers = {'User-Agent': _EDGE_UA,
               'Referer': url}
    if r:
        return r.group(1) + __append_headers(headers)
    return


def __extract_mp4upload(url, page_content, referer=None):
    page_content += __get_packed_data(page_content)
    r = re.search(r'src\("([^"]+)', page_content) or re.search(r'src:\s*"([^"]+)', page_content)
    headers = {'User-Agent': _EDGE_UA,
               'Referer': url,
               'verifypeer': 'false'}
    if r:
        return r.group(1) + __append_headers(headers)
    return


def __extract_lulu(url, page_content, referer=None):
    page_content += __get_packed_data(page_content)
    r = re.search(r'''sources:\s*\[{file:\s*["']([^"']+)''', page_content)
    ref = urllib.parse.urljoin(url, '/')
    headers = {'User-Agent': _FF_UA,
               'Referer': ref,
               'Origin': ref[:-1]}
    if r:
        return r.group(1) + __append_headers(headers)
    return


def __extract_kwik(url, page_content, referer=None):
    page_content += __get_packed_data(page_content)
    r = re.search(r"const\s*source\s*=\s*'([^']+)", page_content)
    if r:
        ref = urllib.parse.urljoin(url, '/')
        headers = {'User-Agent': _EDGE_UA,
                   'Referer': ref,
                   'Origin': ref[:-1]}
        return r.group(1) + __append_headers(headers)


def __extract_okru(url, page_content, referer=None):
    pattern = r'(?://|\.)(ok\.ru|odnoklassniki\.ru)/(?:videoembed|video|live)/(\d+)'
    host, media_id = re.findall(pattern, url)[0]
    aurl = "http://www.ok.ru/dk"
    data = {'cmd': 'videoPlayerMetadata', 'mid': media_id}
    data = urllib.parse.urlencode(data)
    res = client.post(aurl, data=data)
    if not res:
        return
    html = res.text if hasattr(res, 'text') else str(res)
    json_data = control.loads_json(html, default=None)
    if not isinstance(json_data, dict) or 'error' in json_data:
        return
    strurl = json_data.get('hlsManifestUrl')
    return strurl


def __extract_mixdrop(url, page_content, referer=None):
    r = re.search(r'(?:vsr|wurl|surl)[^=]*=\s*"([^"]+)', __get_packed_data(page_content))
    if r:
        surl = r.group(1)
        if surl.startswith('//'):
            surl = 'https:' + surl
        headers = {'User-Agent': _EDGE_UA,
                   'Referer': url}
        return surl + __append_headers(headers)
    return


def __extract_filemoon(url, page_content, referer=None):
    r = re.search(r'sources:\s*\[{\s*file:\s*"([^"]+)', __get_packed_data(page_content))
    if r:
        surl = r.group(1)
        if surl.startswith('//'):
            surl = 'https:' + surl
        headers = {'User-Agent': _EDGE_UA,
                   'Referer': url}
        return surl + __append_headers(headers)
    return


def __extract_embedrise(url, page_content, referer=None):
    r = re.search(r'<source\s*src="([^"]+)', page_content)
    if r:
        surl = r.group(1)
        if surl.startswith('//'):
            surl = 'https:' + surl
        headers = {'User-Agent': _EDGE_UA,
                   'Referer': url}
        return surl + __append_headers(headers)
    return


def __extract_fusevideo(url, page_content, referer=None):
    r = re.findall(r'<script\s*src="([^"]+)', page_content)
    if r:
        jurl = r[-1]
        res = client.get(jurl, headers={'Referer': url})
        js = res.text if hasattr(res, 'text') else str(res or '')
        match = re.search(r'n\s*=\s*atob\("([^"]+)', js)
        if match:
            jd = base64.b64decode(match.group(1)).decode('utf-8')
            surl = re.search(r'":"(http[^"]+)', jd)
            if surl:
                headers = {'User-Agent': _EDGE_UA, 'Referer': url, 'Accept-Language': 'en'}
                return surl.group(1).replace('\\/', '/') + __append_headers(headers)
    return


def __extract_dood(url, page_content, referer=None):
    def dood_decode(pdata):
        t = string.ascii_letters + string.digits
        return pdata + ''.join([random.choice(t) for _ in range(10)])

    pattern = r'(?://|\.)((?:do*ds?(?:tream|ter)?|ds2(?:play|video))\.(?:com?|watch|to|s[ho]|cx|l[ai]|w[sf]|pm|re|yt|stream|pro))/(?:d|e)/([0-9a-zA-Z]+)'
    match = re.search(r'''dsplayer\.hotkeys[^']+'([^']+).+?function\s*makePlay.+?return[^?]+([^"]+)''', page_content, re.DOTALL)
    if match:
        host, media_id = re.findall(pattern, url)[0]
        token = match.group(2)
        nurl = 'https://{0}{1}'.format(host, match.group(1))
        res = client.get(nurl, headers={'Referer': url})
        if res:
            html = res.text if hasattr(res, 'text') else str(res)
            headers = {'User-Agent': _EDGE_UA,
                       'Referer': url}
            return dood_decode(html) + token + str(int(time.time() * 1000)) + __append_headers(headers)
    return


def __extract_streamtape(url, page_content, referer=None):
    src = re.findall(r'''ById\('.+?=\s*(["']//[^;<]+)''', page_content)
    if src:
        src_url = ''
        parts = src[-1].replace("'", '"').split('+')
        for part in parts:
            p1 = re.findall(r'"([^"]*)', part)[0]
            p2 = 0
            if 'substring' in part:
                subs = re.findall(r'substring\((\d+)', part)
                for sub in subs:
                    p2 += int(sub)
            src_url += p1[p2:]
        src_url += '&stream=1'
        headers = {'User-Agent': _EDGE_UA,
                   'Referer': url}
        src_url = 'https:' + src_url if src_url.startswith('//') else src_url
        return src_url + __append_headers(headers)
    return


def __extract_streamwish(url, page_content, referer=None):
    page_content += __get_packed_data(page_content)
    r = re.search(r'''sources:\s*\[{file:\s*["']([^"']+)''', page_content)
    if r:
        return r.group(1)
    return


def __extract_voe(url, page_content, referer=None):
    r = re.search(r"let\s*(?:wc0|[0-9a-f]+)\s*=\s*'([^']+)", page_content)
    if r:
        try:
            decoded_voe = base64.b64decode(r.group(1)).decode('utf-8', errors='replace')[::-1]
        except Exception:
            decoded_voe = ''
        voe_data = control.loads_json(decoded_voe, default={})
        stream_url = voe_data.get('file') if isinstance(voe_data, dict) else None
        if stream_url:
            headers = {'User-Agent': _EDGE_UA}
            return stream_url + __append_headers(headers)
    r = re.search(r'''mp4["']:\s*["']([^"']+)''', page_content)
    if r:
        headers = {'User-Agent': _EDGE_UA}
        stream_url = r.group(1)
        if not stream_url.startswith('http'):
            stream_url = base64.b64decode(stream_url).decode('utf-8')
        stream_url = stream_url + __append_headers(headers)
        return stream_url
    r = re.search(r'''hls["']:\s*["']([^"']+)''', page_content)
    if r:
        headers = {'User-Agent': _EDGE_UA}
        stream_url = r.group(1)
        if not stream_url.startswith('http'):
            stream_url = base64.b64decode(stream_url).decode('utf-8')
        stream_url = stream_url + __append_headers(headers)
        return stream_url
    return


def __extract_goload(url, page_content, referer=None):
    def _encrypt(msg, key, iv):
        key = control.bin(key)
        encrypter = Encrypter(AESModeOfOperationCBC(key, iv))
        ciphertext = encrypter.feed(msg)
        ciphertext += encrypter.feed()
        ciphertext = base64.b64encode(ciphertext)
        return ciphertext.decode()

    def _decrypt(msg, key, iv):
        ct = base64.b64decode(msg)
        key = control.bin(key)
        decrypter = Decrypter(AESModeOfOperationCBC(key, iv))
        decrypted = decrypter.feed(ct)
        decrypted += decrypter.feed()
        return decrypted.decode()

    pattern = r'(?://|\.)((?:gogo-(?:play|stream)|streamani|go(?:load|one|gohd)|vidstreaming|gembedhd|playgo1|anihdplay|(?:play|emb|go|s3|s3emb)taku1?)\.' \
              r'(?:io|pro|net|com|cc|online))/(?:streaming|embed(?:plus)?|ajax|load)(?:\.php)?\?id=([a-zA-Z0-9-]+)'
    r = re.search(r'crypto-js\.js.+?data-value="([^"]+)', page_content)
    if r:
        host, media_id = re.findall(pattern, url)[0]
        keys = ['37911490979715163134003223491201', '54674138327930866480207815084989']
        iv = control.bin('3134003223491201')
        params = _decrypt(r.group(1), keys[0], iv)
        eurl = 'https://{0}/encrypt-ajax.php?id={1}&alias={2}'.format(
            host, _encrypt(media_id, keys[0], iv), params)
        response = client.get(eurl)
        resp_json = control.safe_json(response, default={})
        enc_payload = resp_json.get('data') if isinstance(resp_json, dict) else None
        if enc_payload:
            try:
                decrypted = _decrypt(enc_payload, keys[1], iv)
            except Exception:
                return
            result = control.loads_json(decrypted, default={})
            if not isinstance(result, dict):
                return
            str_url = ''
            sources_primary = result.get('source') or []
            sources_backup = result.get('source_bk') or []
            if len(sources_primary) > 0 and isinstance(sources_primary[0], dict):
                str_url = sources_primary[0].get('file')
            if not str_url and len(sources_backup) > 0 and isinstance(sources_backup[0], dict):
                str_url = sources_backup[0].get('file')
            if str_url:
                headers = {'User-Agent': _EDGE_UA,
                           'Referer': 'https://{0}/'.format(host),
                           'Origin': 'https://{0}'.format(host)}
                return str_url + __append_headers(headers)
    return


# ═══════════════════════════════════════════════════════════════════════════
#  Extractor Registry
# ═══════════════════════════════════════════════════════════════════════════

def __register_extractor(urls, function, url_preloader=None, datas=None):
    if datas is None:
        datas = []
    if type(urls) is not list:
        urls = [urls]

    if not datas:
        datas = [None] * len(urls)

    for url, data in zip(urls, datas):
        _EMBED_EXTRACTORS[url] = {
            "preloader": url_preloader,
            "parser": function,
            "data": data
        }


def __ignore_extractor(url, content, referer=None):
    return None


def __relative_url(original_url, new_url):
    if new_url.startswith("http://") or new_url.startswith("https://"):
        return new_url

    if new_url.startswith("//"):
        return "http:%s" % new_url
    else:
        return urllib.parse.urljoin(original_url, new_url)


# Kodi language code -> label keywords (exact + substring match)
_SUB_LANG_RULES = {
    'eng': ('english', 'en'),
    'jpn': ('japanese', 'ja'),
    'spa': ('spanish', 'español', 'espanol', 'castilian'),
    'por': ('portuguese', 'português', 'portugues', 'brazilian', 'portuguese (br)'),
    'fre': ('french', 'français', 'francais'),
    'ger': ('german', 'deutsch'),
    'ara': ('arabic',),
    'chi': ('chinese', 'mandarin', 'cantonese'),
    'kor': ('korean',),
    'rus': ('russian',),
    'ita': ('italian',),
    'dut': ('dutch',),
    'hin': ('hindi',),
    'tur': ('turkish',),
    'pol': ('polish',),
    'swe': ('swedish',),
    'nor': ('norwegian',),
    'dan': ('danish',),
    'fin': ('finnish',),
}

_SUB_LABEL_EXACT = {
    keyword.lower(): code
    for code, keywords in _SUB_LANG_RULES.items()
    for keyword in keywords
}

# Longer keywords first so e.g. "portuguese (br)" wins over "portuguese"
_SUB_LABEL_KEYWORDS = sorted(
    ((keyword, code) for keyword, code in _SUB_LABEL_EXACT.items() if len(keyword) >= 3),
    key=lambda item: len(item[0]),
    reverse=True,
)

_SUB_URL_PATTERNS = (
    re.compile(r'/subtitles/([a-z]{2,3})-\d+\.vtt', re.I),
    re.compile(r'_sub_([a-z]{2,3})-\d+\.vtt', re.I),
    re.compile(r'_sub_([a-z]{2,3})\.vtt', re.I),
)

_ISO_TO_KODI = {
    'en': 'eng', 'eng': 'eng',
    'es': 'spa', 'spa': 'spa',
    'pt': 'por', 'por': 'por',
    'fr': 'fre', 'fre': 'fre',
    'de': 'ger', 'ger': 'ger',
    'ar': 'ara', 'ara': 'ara',
    'zh': 'chi', 'chi': 'chi',
    'ja': 'jpn', 'jpn': 'jpn',
    'ko': 'kor', 'kor': 'kor',
    'ru': 'rus', 'rus': 'rus',
    'it': 'ita', 'ita': 'ita',
    'nl': 'dut', 'dut': 'dut',
    'hi': 'hin', 'hin': 'hin',
    'tr': 'tur', 'tur': 'tur',
    'pl': 'pol', 'pol': 'pol',
    'sv': 'swe', 'swe': 'swe',
    'no': 'nor', 'nor': 'nor',
    'da': 'dan', 'dan': 'dan',
    'fi': 'fin', 'fin': 'fin',
}


def _code_to_kodi(code):
    code = (code or '').lower()
    return _ISO_TO_KODI.get(code, code if len(code) == 3 else 'und')


def detect_sub_lang(url, label):
    """Resolve Kodi language code from MegaPlay URL + label (never guess English)."""
    url = url or ''
    for pattern in _SUB_URL_PATTERNS:
        match = pattern.search(url)
        if match:
            return _code_to_kodi(match.group(1))

    key = str(label or '').strip().lower()
    if not key:
        return 'und'

    if key in _SUB_LABEL_EXACT:
        return _SUB_LABEL_EXACT[key]

    for keyword, code in _SUB_LABEL_KEYWORDS:
        if keyword in key:
            return code

    return 'und'


def normalize_sub_lang(label):
    return detect_sub_lang('', label)


def _detect_sub_ext(sub_url, content):
    """Pick .ass, .ssa, .vtt, or .srt from body or URL (proxied fetch URLs hide the real extension)."""
    raw_head = (content or '').lstrip('\ufeff').lstrip()
    upper_head = raw_head[:512].upper()
    if upper_head.startswith('WEBVTT'):
        return '.vtt'
    if '[SCRIPT INFO]' in upper_head or '[V4+ STYLES]' in upper_head or '[EVENTS]' in upper_head:
        return '.ass'
    decoded = urllib.parse.unquote(sub_url or '').lower()
    if '.ass' in decoded or (sub_url or '').lower().endswith('.ass'):
        return '.ass'
    if '.ssa' in decoded or (sub_url or '').lower().endswith('.ssa'):
        return '.ssa'
    if '.vtt' in decoded or (sub_url or '').lower().endswith('.vtt'):
        return '.vtt'
    if '.srt' in decoded or (sub_url or '').lower().endswith('.srt'):
        return '.srt'
    return '.srt'


_SRT_CUE_RE = re.compile(r'\d{1,2}:\d{2}:\d{2}[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[.,]\d{3}')
_VTT_SHORT_CUE_RE = re.compile(r'\d{1,2}:\d{2}\.\d{3}\s*-->\s*\d{1,2}:\d{2}\.\d{3}')


def _validate_and_normalize_sub_content(content, sub_url, source_url=None):
    """Validate and normalize subtitle text to match Kodi 22 CDVDFactorySubtitle::CreateParser()."""
    if not content or not content.strip():
        return None, None, 'empty_body'

    # Strip UTF-8 BOM and leading whitespace/blank lines so headers sit at byte 0
    content = content.lstrip('\ufeff').lstrip()
    if not content:
        return None, None, 'empty_after_strip'

    head_lower = content[:64].lower()
    if head_lower.startswith(('<!doctype', '<html', '<head', '<body', '<?xml')):
        return None, None, 'html_error_page'
    if head_lower.startswith(('{', '[')) and '-->' not in content and '[events]' not in content.lower():
        return None, None, 'json_error_body'

    ext = _detect_sub_ext(source_url or sub_url, content)
    if ext == '.vtt':
        if '<}' in content:
            # Sanitize malformed upstream WebVTT tag typos (e.g. "<}text</i>") that trigger CWebVTTHandler errors
            content = re.sub(r'<\}', '', content)
        if '-->' not in content:
            return None, None, 'vtt_missing_cues'
        if not content.upper().startswith('WEBVTT'):
            content = 'WEBVTT\n\n' + content
    elif ext in ('.ass', '.ssa'):
        upper_head = content[:4096].upper()
        if '[EVENTS]' not in upper_head and 'DIALOGUE:' not in upper_head and 'SCRIPTTYPE:' not in upper_head:
            return None, None, 'ass_missing_header'
    else:
        # .srt fallback: verify SubRip cue format (HH:MM:SS,mmm --> HH:MM:SS,mmm),
        # or auto-promote hour-less WebVTT cues (MM:SS.mmm --> MM:SS.mmm) to .vtt
        if not _SRT_CUE_RE.search(content):
            if _VTT_SHORT_CUE_RE.search(content):
                ext = '.vtt'
                if '<}' in content:
                    content = re.sub(r'<\}', '', content)
                if not content.upper().startswith('WEBVTT'):
                    content = 'WEBVTT\n\n' + content
            else:
                return None, None, 'srt_missing_cues'

    return content, ext, 'ok'


def _count_subtitle_cues(content, ext):
    """Count timed subtitle cues to distinguish full dialogue tracks from sparse Signs & Songs sidecars."""
    if not content:
        return 0
    if ext in ('.ass', '.ssa'):
        return len(re.findall(r'(?im)^dialogue:', content))
    return content.count('-->')


def get_sub(sub_url, sub_lang, headers=None, sub_index=0, display_name=None, source_url=None, sub_tag=None):
    if not sub_url:
        return None

    label = display_name or sub_lang
    lang = detect_sub_lang(source_url or sub_url, label)
    if sub_lang and re.match(r'^[a-z]{3}$', str(sub_lang).lower()):
        lang = str(sub_lang).lower()

    # Build ordered candidate list: primary URL first, then origin fallbacks (source_url / ?url=<origin>)
    candidates = [(sub_url, headers)]
    if source_url and isinstance(source_url, str) and source_url.startswith('http') and source_url != sub_url:
        candidates.append((source_url, None))
    try:
        proxied_target = urllib.parse.parse_qs(urllib.parse.urlparse(sub_url).query).get('url', [None])[0]
        if proxied_target and isinstance(proxied_target, str) and proxied_target.startswith('http'):
            if all(c[0] != proxied_target for c in candidates):
                candidates.append((proxied_target, None))
    except Exception:
        pass

    normalized_content = None
    ext = None
    last_reason = 'no_response'

    for cand_idx, (cand_url, cand_headers) in enumerate(candidates):
        if cand_idx > 0:
            control.log(f"get_sub: primary failed ({last_reason}), trying fallback {cand_url}", level='info')
        response = client.get(cand_url, headers=cand_headers)
        if not response:
            try:
                response = client.get(cand_url, headers=cand_headers, verify=False)
            except Exception:
                response = None

        if not response:
            last_reason = 'request_failed'
            continue

        if hasattr(response, 'text'):
            raw_content = response.text
        elif hasattr(response, 'content'):
            raw_content = response.content.decode('utf-8', errors='ignore')
        else:
            raw_content = str(response)

        norm, detected_ext, reason = _validate_and_normalize_sub_content(raw_content, cand_url, source_url=source_url)
        if norm is not None:
            normalized_content = norm
            ext = detected_ext
            break
        last_reason = reason
        log_lvl = 'info' if reason == 'vtt_missing_cues' else 'warning'
        control.log(f"get_sub: rejected subtitle from {cand_url} ({reason})", level=log_lvl)

    if normalized_content is None or ext is None:
        fail_lvl = 'info' if last_reason == 'vtt_missing_cues' else 'warning'
        control.log(f"get_sub: failed to fetch valid subtitle for {sub_url} ({last_reason})", level=fail_lvl)
        return None

    if sub_tag:
        safe_tag = re.sub(r'[^A-Za-z0-9_-]', '', str(sub_tag))
        fname = 'TemporarySubs.{0}.{1}.{2}{3}'.format(safe_tag, sub_index, lang, ext)
    else:
        nonce = int(time.time() * 1000)
        fname = 'TemporarySubs.{0}.{1}.{2}{3}'.format(nonce, sub_index, lang, ext)
    fname = fname.encode(encoding='ascii', errors='ignore').decode(encoding='ascii')
    subtitle = xbmcvfs.translatePath('special://temp/')
    fpath = os.path.join(subtitle, fname)
    vfs_path = 'special://temp/{0}'.format(fname)
    if control.atomic_write_text(fpath, normalized_content) is False:
        control.log(f"get_sub: failed to write subtitle file {fpath}", level='warning')
        return None

    # Defensive Kodi VFS visibility sync: if Kodi's internal subtitle scanner
    # previously cached special://temp/ in g_directoryCache and hides vfs_path,
    # force CFile::OpenForWrite(vfs_path) so g_directoryCache.AddFile() runs for
    # both special://temp/ and the translated OS path before VideoPlayer opens it.
    try:
        if hasattr(xbmcvfs, 'exists') and not xbmcvfs.exists(vfs_path):
            vfs_file = xbmcvfs.File(vfs_path, 'w')
            try:
                vfs_file.write(normalized_content.encode('utf-8'))
            finally:
                vfs_file.close()
    except Exception as vfs_err:
        control.log(f"get_sub: VFS visibility sync warning for {vfs_path}: {vfs_err}", level='debug')

    cue_count = _count_subtitle_cues(normalized_content, ext)
    is_signs_only = bool(0 < cue_count < 45 and len(normalized_content) < 3500)
    if is_signs_only:
        # Mark signs-only embed sidecar so WatchlistPlayer can auto-download full dialogue
        # when the user requests Full Dialogue (subtitles.keywords=1 + dubsubtitles=true)
        if control.getGlobalProp('kanso.embed_sub_has_full_dialog') != 'true':
            control.setGlobalProp('kanso.embed_sub_signs_only', 'true')
        control.log(f"get_sub: detected sparse Signs-only sidecar ({cue_count} cues, {len(normalized_content)} bytes): {fname}", level='info')
    else:
        control.setGlobalProp('kanso.embed_sub_has_full_dialog', 'true')
        control.setGlobalProp('kanso.embed_sub_signs_only', 'false')

    return {
        'path': vfs_path,
        'lang': lang,
        'name': str(label) if label else lang,
        'is_signs_only': is_signs_only,
        'cue_count': cue_count,
    }


def _clean_local_sub_dir(special_path, prefix_tuple=None):
    """Remove temporary subtitle files without calling xbmcvfs.listdir().

    Kodi's xbmcvfs.listdir() invokes CDirectory::GetDirectory() without
    DIR_FLAG_BYPASS_CACHE, populating C++ g_directoryCache for both the
    special:// URI and its translated OS path. Any subsequent subtitle file
    written outside CFile::OpenForWrite() is then hidden from CFile::Open(),
    causing OpenStream and CGUIDialogSubtitles::OnDownloadComplete failures.
    """
    try:
        local_dir = xbmcvfs.translatePath(special_path)
        if not local_dir or not os.path.isdir(local_dir):
            return
        norm_special = special_path if str(special_path).endswith('/') else f"{special_path}/"
        for fname in os.listdir(local_dir):
            if prefix_tuple and not fname.startswith(prefix_tuple):
                continue
            fpath = os.path.join(local_dir, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                deleted = False
                if hasattr(xbmcvfs, 'delete'):
                    # Prefer special:// URI when provided so COverrideFile::Delete
                    # clears both special:// and translated g_directoryCache entries.
                    if str(special_path).startswith('special://'):
                        deleted = bool(xbmcvfs.delete(f"{norm_special}{fname}"))
                    if not deleted and os.path.exists(fpath):
                        deleted = bool(xbmcvfs.delete(fpath))
                if not deleted or os.path.exists(fpath):
                    os.remove(fpath)
            except OSError:
                pass
    except Exception:
        pass


def del_subs():
    # Always reset per-episode embed sidecar classification flags so a prior
    # episode's full-dialogue VTT (or failed playback attempt) never masks a
    # new episode's Signs-only sidecar across Zero-Wait or resolver transitions.
    try:
        control.clearGlobalProp('kanso.embed_sub_signs_only')
        control.clearGlobalProp('kanso.embed_sub_has_full_dialog')
    except Exception:
        pass
    _clean_local_sub_dir('special://temp/', prefix_tuple=('TemporarySubs', 'TempSubtitle'))
    _clean_local_sub_dir('special://profile/addon_data/service.subtitles.a4ksubtitles/temp/')
    _clean_local_sub_dir('special://profile/addon_data/plugin.video.kanso/temp/subtitles/')
    _clean_local_sub_dir('special://profile/addon_data/service.subtitles.kanso/temp/')


__register_extractor(["https://www.mp4upload.com/",
                      "https://mp4upload.com/"],
                     __extract_mp4upload)

__register_extractor(["https://kwik.cx/",
                      "https://kwik.si/"],
                     __extract_kwik)

__register_extractor(["https://www.yourupload.com/"],
                     __extract_yourupload)

__register_extractor(["https://mixdrop.co/",
                      "https://mixdrop.to/",
                      "https://mixdrop.sx/",
                      "https://mixdrop.bz/",
                      "https://mixdrop.ch/",
                      "https://mixdrop.ag/",
                      "https://mixdrop.gl/",
                      "https://mixdrop.club/",
                      "https://mixdrop.vc/",
                      "https://mixdroop.bz/",
                      "https://mixdroop.co/",
                      "https://mixdrp.to/",
                      "https://mixdrp.co/"],
                     __extract_mixdrop)

__register_extractor(["https://ok.ru/",
                      "odnoklassniki.ru"],
                     __extract_okru)

__register_extractor(["https://dood.wf/",
                      "https://dood.pm/",
                      "https://dood.cx/",
                      "https://dood.la/",
                      "https://dood.li/",
                      "https://dood.ws/",
                      "https://dood.so/",
                      "https://dood.to/",
                      "https://dood.sh/",
                      "https://dood.re/",
                      "https://dood.yt/",
                      "https://dood.stream/",
                      "https://dooodster.com",
                      "https://dood.watch/",
                      "https://doods.pro/",
                      "https://dooood.com/",
                      "https://doodstream.com/",
                      "https://ds2play.com/",
                      "https://ds2video.com/"],
                     __extract_dood,
                     lambda x: x.replace('.wf/', '.li/'))

__register_extractor(["https://gogo-stream.com/",
                      "https://gogo-play.net/",
                      "https://streamani.net/",
                      "https://goload.one/",
                      "https://goload.io/",
                      "https://goload.pro/",
                      "https://gogohd.net/",
                      "https://gogohd.pro/",
                      "https://gembedhd.com/",
                      "https://playgo1.cc/",
                      "https://anihdplay.com/",
                      "https://playtaku.net/",
                      "https://playtaku.online/",
                      "https://gotaku1.com/",
                      "https://goone.pro/",
                      "https://embtaku.pro/",
                      "https://s3taku.com/",
                      "https://embtaku.com/",
                      "https://s3embtaku.pro/"],
                     __extract_goload)

__register_extractor(["https://streamtape.com/e/"],
                     __extract_streamtape)

__register_extractor(["https://filemoon.sx/e/",
                      "https://kerapoxy.cc/e/",
                      "https://smdfs40r.skin/e/",
                      "https://1azayf9w.xyz/e/"],
                     __extract_filemoon)

__register_extractor(["https://embedrise.com/v/"],
                     __extract_embedrise)

__register_extractor(["https://streamwish.com",
                      "https://streamwish.to",
                      "https://wishembed.pro",
                      "https://streamwish.site",
                      "https://strmwis.xyz",
                      "https://embedwish.com",
                      "https://awish.pro",
                      "https://dwish.pro",
                      "https://mwish.pro",
                      "https://filelions.com",
                      "https://filelions.to",
                      "https://filelions.xyz",
                      "https://filelions.live",
                      "https://filelions.com",
                      "https://alions.pro",
                      "https://dlions.pro",
                      "https://mlions.pro"],
                     __extract_streamwish)

__register_extractor(["https://fusevideo.net/e/",
                      "https://fusevideo.io/e/"],
                     __extract_fusevideo)

__register_extractor(["https://voe.sx/e/",
                      "https://brookethoughi.com/e/",
                      "https://rebeccaneverbase.com/e/",
                      "https://loriwithinfamily.com/e/",
                      "https://donaldlineelse.com/e/"],
                     __extract_voe,
                     lambda x: x.replace('/voe.sx/', '/donaldlineelse.com/'))

__register_extractor(["https://lulustream.com",
                      "https://luluvdo.com",
                      "https://kinoger.pw"],
                     __extract_lulu)


def __extract_megacloud(url, page_content, referer=None):
    try:
        from resources.lib.ui.megacloud_extractor import extract_megacloud_sources
        res = extract_megacloud_sources(url, referer=referer or urllib.parse.urljoin(url, '/'))
        if res and res.get('sources'):
            srclink = res['sources'][0].get('file', '')
            if srclink:
                netloc = urllib.parse.urljoin(url, '/')
                headers = {'User-Agent': 'iPad',
                           'Referer': netloc,
                           'Origin': netloc.rstrip('/')}
                return srclink + __append_headers(headers)
    except Exception as e:
        control.log(f"Megacloud embed extract failed: {e}", 'debug')
    return


__register_extractor(["https://megacloud.tv/embed-2/",
                      "https://megacloud.blog/embed-2/",
                      "https://rabbitstream.net/embed-2/",
                      "https://rapid-cloud.co/embed-2/",
                      "https://megaf.cc/e-1/",
                      "https://4spromax.site/e/",
                      "https://megaup.live/e/"],
                     __extract_megacloud)


def __extract_megaplay(url, page_content, referer=None):
    try:
        from resources.lib.ui.megaplay_extractor import extract_megaplay_sources
        default_ref = 'https://anitaku.com.ro/' if 'megaplays.se' in str(url or '').lower() else 'https://anikoto.me/'
        res = extract_megaplay_sources(url, referer or default_ref)
        if res and res.get('sources'):
            srclink = res['sources'][0].get('file', '')
            if srclink:
                netloc = urllib.parse.urljoin(url, '/')
                headers = {'User-Agent': 'iPad',
                           'Referer': netloc,
                           'Origin': netloc.rstrip('/')}
                return srclink + __append_headers(headers)
    except Exception as e:
        control.log(f"Megaplay embed extract failed: {e}", 'debug')
    return


__register_extractor(["https://megaplay.buzz/",
                      "https://megaplays.se/"],
                     __extract_megaplay)
