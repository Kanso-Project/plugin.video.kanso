import base64
import itertools
import re
import urllib.parse
from functools import partial
from bs4 import BeautifulSoup

from resources.lib.endpoints import malsync
from resources.lib.ui import control, client, database, source_utils, utils, domains
from resources.lib.ui.BrowserBase import BrowserBase


_GOGO_FAILURE_COOLDOWN = 900


def _should_abort_scrape():
    if control.abort_requested() or client.is_connectivity_gate_tripped():
        return True
    try:
        from resources.lib import pages as _pages
        return _pages.is_scrape_canceled()
    except Exception:
        return False


def get_backup(mal_id, source):
    try:
        slugs = malsync.get_slugs(mal_id, site='Gogoanime')
        if slugs:
            return {s.split('/')[-1]: s for s in slugs if s}
    except Exception as e:
        control.log(f"GogoAnime: MALSync backup lookup failed: {e}", 'warning')
    return {}


class Sources(BrowserBase):
    _BASE_URL = domains.get_domain('gogoanime', 'https://anitaku.com.ro/')
    if not _BASE_URL.endswith('/'):
        _BASE_URL += '/'

    _IFRAME_SRC_RE = re.compile(r'<iframe[^>]+src=["\']([^"\']+)["\']', re.I)

    @staticmethod
    def _extract_slug(href):
        """Extract clean trailing path slug from a relative or absolute series URL."""
        if not href:
            return ''
        parsed = urllib.parse.urlparse(str(href).strip())
        parts = [p for p in (parsed.path or '').split('/') if p]
        return parts[-1].strip() if parts else ''

    @staticmethod
    def _decode_iframe_payload(raw_val):
        """Decode base64-encoded (or plain) Animestream mirror payload and return iframe src URL."""
        val = str(raw_val or '').strip()
        if not val:
            return ''
        if val.startswith(('http://', 'https://', '//')):
            return ('https:' + val) if val.startswith('//') else val
        candidates = [val]
        try:
            pad = '=' * (-len(val) % 4)
            decoded = base64.b64decode(val + pad).decode('utf-8', errors='replace')
            if decoded:
                candidates.insert(0, decoded)
        except Exception:
            pass
        for text in candidates:
            m = Sources._IFRAME_SRC_RE.search(text)
            if m:
                src = m.group(1).strip()
                if src.startswith('//'):
                    src = 'https:' + src
                if src.startswith(('http://', 'https://')):
                    return src
            if text.startswith(('http://', 'https://')):
                return text
        return ''

    @classmethod
    def _parse_search_candidates(cls, html, base_url):
        """Parse both WordPress Animestream (?s=) and legacy GogoAnime search result cards."""
        candidates = {}
        series_urls = {}
        if not html:
            return candidates, series_urls
        soup = BeautifulSoup(html, 'html.parser')

        def _record(href, name):
            href = (href or '').strip()
            if not href:
                return
            slug = cls._extract_slug(href)
            if not slug or slug in candidates:
                return
            if '-episode-' in slug.lower():
                return
            candidates[slug] = (name or slug.replace('-', ' ')).strip()
            series_urls[slug] = urllib.parse.urljoin(base_url, href)

        # 1. WordPress Animestream search cards: <div class="bsx"><a href="...">
        for bsx in soup.find_all('div', class_='bsx'):
            a_tag = bsx.find('a', href=True)
            if a_tag:
                tt = bsx.find(class_='tt')
                cand_name = a_tag.get('title') or (tt.get_text(strip=True) if tt else '') or a_tag.get_text(strip=True)
                _record(a_tag.get('href'), cand_name)

        # 2. Classic GogoAnime search results: <p class="name"><a href="/category/...">
        for p_tag in soup.find_all('p', class_='name'):
            a_tag = p_tag.find('a', href=True)
            if a_tag:
                _record(a_tag.get('href'), a_tag.get('title') or a_tag.get_text(strip=True))

        # 3. Classic image-based links: <div class="img"><a href="/category/...">
        for img_div in soup.find_all('div', class_='img'):
            a_tag = img_div.find('a', href=True)
            if a_tag:
                _record(a_tag.get('href'), a_tag.get('title') or a_tag.get_text(strip=True))

        # 4. Legacy ajax format fallback: <div class="list_search_ajax">
        for item in soup.find_all('div', class_='list_search_ajax'):
            a_tag = item.find('a', href=True)
            if a_tag:
                _record(a_tag.get('href'), a_tag.get_text(strip=True))

        return candidates, series_urls

    @classmethod
    def _extract_episode_servers(cls, html):
        """Return list of (raw_server_name, server_text, embed_url) from Animestream or legacy HTML."""
        soup = BeautifulSoup(html, 'html.parser')
        extracted = []
        seen_urls = set()

        def _add(raw_srv, label, link):
            link = (link or '').strip()
            if link.startswith('//'):
                link = 'https:' + link
            if not link.startswith(('http://', 'https://')) or link in seen_urls:
                return
            seen_urls.add(link)
            extracted.append((raw_srv or '', label or '', link))

        # 1. Classic GogoAnime <div class="anime_muti_link"><ul><li><a data-video="...">
        multi_link = soup.find(class_='anime_muti_link')
        ul_tag = multi_link.find('ul', recursive=False) if multi_link else None
        for element in (ul_tag.find_all('li', recursive=False) if ul_tag else []):
            classes = element.get('class', [])
            raw_server = classes[0] if classes else ''
            a_tag = element.find('a')
            if a_tag and a_tag.get('data-video'):
                _add(raw_server, a_tag.get_text(strip=True), a_tag.get('data-video'))

        # 2. WordPress Animestream <select name="mirror"><option value="base64(<iframe>)">
        for sel in soup.find_all('select'):
            sel_name = str(sel.get('name') or '').lower()
            sel_cls = ' '.join(sel.get('class') or []).lower()
            if 'mirror' not in sel_name and 'mirror' not in sel_cls:
                continue
            for opt in sel.find_all('option'):
                link = cls._decode_iframe_payload(opt.get('value'))
                if link:
                    label = opt.get_text(strip=True)
                    _add(label, label, link)

        # 3. Animestream <button class="server-item" data-value="base64(<iframe>)">
        for btn in soup.find_all('button', attrs={'data-value': True}):
            link = cls._decode_iframe_payload(btn.get('data-value'))
            if link:
                label = btn.get('aria-label') or btn.get_text(strip=True)
                _add(label, label, link)

        # 4. Direct iframe inside player containers if no mirror buttons matched
        if not extracted:
            for cls_name in ('player-embed', 'video-content', 'play-video'):
                box = soup.find(class_=cls_name)
                if box:
                    for iframe in box.find_all('iframe'):
                        src = iframe.get('src') or iframe.get('data-src') or ''
                        if src:
                            _add('embed', 'embed', src)

        return extracted

    @staticmethod
    def _normalize_server_name(raw_server, server_text, link):
        """Map server labels and embed hostnames to canonical embed.config server identifiers."""
        s_low = (raw_server or '').lower()
        t_low = (server_text or '').lower()
        host_low = urllib.parse.urlparse(link or '').netloc.lower()
        if any(k in host_low for k in ('megaplay', 'megacloud', 'megaup', 'megaf', 'rabbitstream', 'rapid-cloud')) or 'megacloud' in t_low or 'megaplay' in t_low:
            return 'megacloud'
        if s_low == 'anime' or 'vidstreaming' in t_low or any(k in host_low for k in ('gogohd', 'embtaku', 'playtaku', 'gotaku', 'goone')):
            return 'vidcdn'
        if 'streamwish' in s_low or 'streamwish' in t_low or any(k in host_low for k in ('streamwish', 'wishembed', 'awish', 'dwish', 'mwish', 'filelions')):
            return 'streamwish'
        if 'mp4upload' in s_low or 'mp4upload' in t_low or 'mp4upload' in host_low:
            return 'mp4upload'
        if 'doodstream' in s_low or 'dood' in t_low or 'dood' in host_low:
            return 'doodstream'
        if 'filemoon' in s_low or 'filemoon' in t_low or any(k in host_low for k in ('filemoon', 'kerapoxy')):
            return 'filemoon'
        if 'streamtape' in s_low or 'streamtape' in t_low or 'streamtape' in host_low:
            return 'streamtape'
        return s_low or (host_low.split('.')[0] if host_low else 'vidcdn')

    def _normalize_title_text(self, text):
        if not text:
            return ''
        return (
            text.replace('’', "'")
            .replace('‘', "'")
            .replace('`', "'")
            .replace('´', "'")
            .replace('ʻ', "'")
            .replace('ʼ', "'")
            .replace('′', "'")
            .replace('“', '"')
            .replace('”', '"')
            .replace('„', '"')
            .replace('‟', '"')
            .replace('—', '-')
            .replace('–', '-')
            .strip()
        )

    def _search_keywords(self, title, kodi_meta=None, mal_id=None):
        keywords = []
        seen = set()

        def add(value):
            value = (value or '').strip()
            if not value:
                return
            key = value.lower()
            if key not in seen:
                seen.add(key)
                keywords.append(value)
            norm_val = self._normalize_title_text(value)
            norm_key = norm_val.lower()
            if norm_key not in seen:
                seen.add(norm_key)
                keywords.append(norm_val)

        add(title)
        for alias in self._collect_title_aliases(mal_id=mal_id, kodi_meta=kodi_meta, limit=6):
            add(alias)

        if ':' in title:
            add(title.split(':', 1)[0].strip())
            add(title.split(':', 1)[1].strip())

        return keywords

    def _score_candidate(self, candidate_name=None, title='', current_year=None, kodi_meta=None, name=None, mal_id=None):
        if candidate_name is None and name is not None:
            candidate_name = name
        if not candidate_name or not title:
            return 0

        if isinstance(current_year, dict):
            kodi_meta = current_year
            current_year = None

        aliases = self._collect_title_aliases(mal_id=mal_id, kodi_meta=kodi_meta, limit=6)
        current_year = self._resolve_target_year(mal_id=mal_id, kodi_meta=kodi_meta, current_year=current_year)

        return source_utils.score_title_candidate(title, candidate_name, aliases=aliases or None, year=current_year)

    def _candidate_mirrors(self):
        """Return healthy GogoAnime/Anitaku mirrors in priority order, excluding mirrors in cooldown."""
        raw = []
        primary = domains.get_domain('gogoanime', 'https://anitaku.com.ro/')
        if primary:
            raw.append(primary)
        for m in domains.get_healthy_mirrors('gogoanime'):
            raw.append(m)

        ordered = []
        seen = set()
        for url in raw:
            u = str(url or '').strip()
            if not u:
                continue
            if not u.endswith('/'):
                u += '/'
            if u not in seen and domains.is_mirror_healthy(u):
                seen.add(u)
                ordered.append(u)
        return ordered

    def get_sources(self, mal_id, episode):
        if _should_abort_scrape():
            return []
        show = database.get_show(mal_id)
        if not show:
            control.log(f"Gogoanime: Show not found in local DB for MAL ID {mal_id}", 'warning')
            return []
        kodi_meta = database.loads(show.get('kodi_meta'))
        raw_title = kodi_meta.get('name') if kodi_meta else ''
        title = self._clean_title(raw_title)
        if not title:
            return []

        mirrors = self._candidate_mirrors()
        if not mirrors:
            control.log("GogoAnime: cooling down after recent failure; skipping scrape", 'info')
            return []

        keywords = self._search_keywords(title, kodi_meta, mal_id=mal_id)
        candidates = {}
        self._series_urls = {}
        mirror_loaded = False

        for mirror in mirrors:
            if _should_abort_scrape():
                control.log("GogoAnime: Aborting mirror scan (scrape canceled or connectivity gate active)", 'info')
                return []
            self._BASE_URL = mirror
            headers = {'Referer': mirror, 'User-Agent': client.randomagent()}
            had_response = False

            for keyword in keywords:
                if _should_abort_scrape():
                    return []
                q = urllib.parse.quote_plus(keyword)
                # Prefer WordPress Animestream (?s=), falling back to legacy search.html?keyword=
                # only when ?s= returns empty or non-Animestream markup.
                search_url = f"{mirror}?s={q}"
                r = database.get(
                    self._send_request,
                    8,
                    search_url,
                    headers=headers
                )
                if not r:
                    legacy_url = f"{mirror}search.html?keyword={q}"
                    r = database.get(
                        self._send_request,
                        8,
                        legacy_url,
                        headers=headers
                    )
                if not r:
                    if not had_response:
                        # Mirror failed to load on first request — fail fast to next fallback mirror
                        break
                    continue

                had_response = True
                found_cands, found_urls = self._parse_search_candidates(r, mirror)
                if not found_cands and 'wp-content' not in r.lower() and 'class="bsx"' not in r.lower() and 'listupd' not in r.lower():
                    legacy_url = f"{mirror}search.html?keyword={q}"
                    r_legacy = database.get(
                        self._send_request,
                        8,
                        legacy_url,
                        headers=headers
                    )
                    if r_legacy:
                        found_cands, found_urls = self._parse_search_candidates(r_legacy, mirror)

                for slug, cand_name in found_cands.items():
                    if slug not in candidates:
                        candidates[slug] = cand_name
                self._series_urls.update(found_urls)

                if candidates:
                    break

            if had_response:
                # Primary/active mirror loaded cleanly — do not probe fallback mirrors even if 0 results
                mirror_loaded = True
                break

            domains.mark_mirror_failure(mirror, cooldown=_GOGO_FAILURE_COOLDOWN)
            control.log(f"GogoAnime: Mirror {mirror} failed to load; marking {_GOGO_FAILURE_COOLDOWN}s cooldown", 'warning')

        if not mirror_loaded:
            control.log("GogoAnime: All mirrors failed to load; returning 0 source(s)", 'warning')
            return []

        # Filter candidates based on user sub/dub preferences
        # 0 = All (default), 1 = Sub only, 2 = Dub only
        source_pref = control.getInt('general.source')
        scored_slugs = []

        for slug, cand_name in candidates.items():
            is_dub = '-dub' in slug.lower() or '(dub)' in cand_name.lower()
            if source_pref == 1 and is_dub:
                continue
            if source_pref == 2 and not is_dub:
                continue

            score = self._score_candidate(cand_name, title, kodi_meta=kodi_meta, mal_id=mal_id)
            if score >= 50:
                scored_slugs.append((slug, score))

        if scored_slugs:
            max_score = max(s[1] for s in scored_slugs)
            cutoff = max(50, max_score - 30)
            slugs = [item[0] for item in sorted(scored_slugs, key=lambda x: x[1], reverse=True) if item[1] >= cutoff]
        else:
            slugs = database.get(get_backup, 168, mal_id, 'Gogoanime')
            if not slugs:
                control.log(f"GogoAnime: Mirror {self._BASE_URL} responded cleanly with 0 matching slugs", 'info')
                return []
            slugs = list(slugs.keys()) if isinstance(slugs, dict) else slugs

        control.log(f"GogoAnime: Processing {len(slugs)} slugs in parallel")
        mapfunc = partial(self._process_gogo, show_id=mal_id, episode=episode)
        all_results = utils.parallel_process(slugs, mapfunc)
        all_results = list(itertools.chain(*all_results))
        return all_results

    def _process_gogo(self, slug, show_id, episode):
        if slug.startswith('http'):
            slug = self._extract_slug(slug)
        lang = 'dub' if '-dub' in slug.lower() else 'sub'
        url = f"{self._BASE_URL}{slug}-episode-{episode}/"
        headers = {'Referer': self._BASE_URL, 'User-Agent': client.randomagent()}
        title = (slug.replace('-', ' ')).title() + f" - Ep {episode}"
        r = database.get(
            self._send_request,
            8,
            url,
            headers=headers
        )
        extracted = self._extract_episode_servers(r) if r else []

        # Fallback to series/category page if direct episode URL 404s or has no servers
        if not extracted:
            series_urls = getattr(self, '_series_urls', None) or {}
            cat_url = series_urls.get(slug) or f"{self._BASE_URL}category/{slug}"
            html = database.get(
                self._send_request,
                8,
                cat_url,
                headers=headers
            )
            if html:
                cat_soup = BeautifulSoup(html, 'html.parser')
                ep_containers = [
                    cat_soup.find('div', class_='eplister'),
                    cat_soup.find(id='episode-items'),
                    cat_soup.find(id='episode_related'),
                ]
                target_a = None
                ep_str = str(episode).strip()
                ep_re = re.compile(rf'-episode-{re.escape(ep_str)}/?$', re.I)
                for container in ep_containers:
                    if not container:
                        continue
                    for a_tag in container.find_all('a', href=True):
                        href = a_tag.get('href', '').strip()
                        txt = a_tag.get_text(strip=True).lower()
                        ep_num_el = a_tag.find(class_='epl-num')
                        ep_num_txt = ep_num_el.get_text(strip=True) if ep_num_el else ''
                        if (
                            ep_re.search(href)
                            or ep_num_txt == ep_str
                            or txt in (f"ep {ep_str}", f"ep. {ep_str}", f"episode {ep_str}")
                        ):
                            target_a = a_tag
                            break
                    if target_a:
                        break

                if target_a and target_a.get('href'):
                    resolved_url = urllib.parse.urljoin(self._BASE_URL, target_a.get('href').strip())
                    r = self._send_request(resolved_url, headers=headers)
                    extracted = self._extract_episode_servers(r) if r else []

        if not extracted:
            return []

        control.log(f"GogoAnime: Found {len(extracted)} servers for episode {episode}")
        enabled_embeds = [e.lower() for e in (self.embeds() or [])]
        sources = []

        for raw_server, server_text, link in extracted:
            server_lower = (raw_server or '').lower()
            norm_server = self._normalize_server_name(raw_server, server_text, link)

            if norm_server in enabled_embeds or server_lower in enabled_embeds:
                display_server = (
                    raw_server.upper()
                    if (server_lower in enabled_embeds and server_lower != 'anime')
                    else norm_server.upper()
                )
                source = {
                    'release_title': title,
                    'hash': link,
                    'type': 'embed',
                    'quality': 0,
                    'debrid_provider': '',
                    'provider': 'gogo',
                    'size': 'NA',
                    'seeders': 0,
                    'byte_size': 0,
                    'info': [f"{display_server} {lang.upper()}"],
                    'lang': 3 if lang == 'dub' else 2,
                    'channel': source_utils.getAudio_channel(title),
                    'sub': source_utils.getSubtitle_lang(title),
                }
                sources.append(source)
                control.log(f"GogoAnime: Found source from server '{display_server}' ({norm_server})")

        return sources
