# -*- coding: utf-8 -*-
"""
pages/torrent_base.py - Shared Base Class for Kanso Torrent Scrapers
====================================================================
Unifies duplicated deduplication, standardized torrent source dict construction,
single-batch Debrid cache checking, byte-size formatting, title parsing, and
thread-safe direct <-> translate.goog sticky fallback across torrent providers
(nyaa, animetosho, bitsearch, piratebay, nekobt, torrentio).
"""

import re
import threading
from functools import partial

from resources.lib.ui import control, domains, source_utils, utils
from resources.lib.ui.BrowserBase import BrowserBase


class TorrentScraperBase(BrowserBase):
    """Shared helper mixin/base class for torrent scraper Sources classes."""

    def _init_sticky_hosts(self, domain_key, direct_url, alt_url):
        """Initialize thread-safe direct <-> translate.goog sticky fallback host state."""
        self._BASE_URL = domains.get_domain(domain_key, self._BASE_URL) or direct_url
        self._host_lock = threading.Lock()
        self._active_base_url = self._BASE_URL
        self._fallback_base_url = direct_url if 'translate.goog' in self._BASE_URL else alt_url
        self._fallback_logged = False
        self._both_failed_logged = False

    def _fetch_with_sticky_fallback(self, provider_label, try_host_fn, url_override=None):
        """Execute try_host_fn(base_url) -> (payload_or_None, reason) with sticky alt-host failover."""
        with self._host_lock:
            primary_base = url_override or self._active_base_url
            fallback_base = self._fallback_base_url

        payload, primary_reason = try_host_fn(primary_base)
        if payload is not None:
            return payload

        if not url_override and fallback_base and fallback_base != primary_base:
            with self._host_lock:
                should_log = not self._fallback_logged
                if should_log:
                    self._fallback_logged = True
            if should_log:
                control.log(
                    f"{provider_label}: primary host {primary_base} failed ({primary_reason}); "
                    f"trying fallback {fallback_base}",
                    'warning',
                )
            fb_payload, fb_reason = try_host_fn(fallback_base)
            if fb_payload is not None:
                with self._host_lock:
                    if self._active_base_url == primary_base:
                        self._active_base_url = fallback_base
                        self._fallback_base_url = primary_base
                        control.log(f"{provider_label}: switched active host to {fallback_base}", 'info')
                return fb_payload
            with self._host_lock:
                should_log_both = not self._both_failed_logged
                if should_log_both:
                    self._both_failed_logged = True
            if should_log_both:
                control.log(
                    f"{provider_label}: both primary ({primary_reason}) and fallback ({fb_reason}) hosts failed",
                    'warning',
                )
        return None

    @staticmethod
    def _parse_titles(query):
        """Extract individual titles from the '(Title1)|(Title2)' format."""
        return source_utils.parse_query_titles(query)

    _RE_SEASON_SUFFIX = re.compile(
        r'(?:\s*[-:|]\s*|\s+)(?:season\s*\d+|\d+(?:st|nd|rd|th)\s+season|dai\s+\d+\s+ki|s0*\d{1,2}|\(\d{4}\))\s*$',
        re.IGNORECASE,
    )

    @staticmethod
    def _strip_part_titles(titles):
        """Return deduplicated base titles with trailing Part/Cour suffixes removed (only those that changed)."""
        out = []
        seen = set()
        for t in (titles or []):
            base = source_utils.strip_part_suffix(t)
            if base and base.lower() != str(t or '').strip().lower() and len(base) >= 3:
                key = base.lower()
                if key not in seen:
                    seen.add(key)
                    out.append(base)
        return out

    @classmethod
    def _strip_season_titles(cls, titles):
        """Return deduplicated base franchise titles with Season N / Nth Season / Dai N Ki / (YYYY) / arc subtitles stripped."""
        out = []
        seen = set()
        for raw in (titles or []):
            orig = str(raw or '').strip()
            if orig.startswith('(') and orig.endswith(')'):
                orig = orig[1:-1].strip()
            if not orig:
                continue
            cand = orig
            for _ in range(3):
                nxt = cls._RE_SEASON_SUFFIX.sub('', cand).strip(' -:|')
                if nxt == cand:
                    break
                cand = nxt
            if ':' in cand:
                prefix = cand.split(':', 1)[0].strip()
                if len(prefix) >= 3:
                    cand = prefix
            elif ' - ' in cand:
                prefix = cand.split(' - ', 1)[0].strip()
                if len(prefix) >= 3:
                    cand = prefix
            if cand and cand.lower() != orig.lower() and len(cand) >= 3:
                key = cand.lower()
                if key not in seen:
                    seen.add(key)
                    out.append(cand)
        return out

    @staticmethod
    def _format_size(filesize_bytes):
        """Convert integer byte size to human-readable string."""
        try:
            size = int(filesize_bytes)
        except (ValueError, TypeError):
            return '0 B'
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024:
                return f'{size:.2f} {unit}'
            size /= 1024
        return f'{size:.2f} PB'

    @staticmethod
    def _dedup_torrents_by_hash(torrent_groups):
        """Flatten and deduplicate raw torrent dicts by lowercase infohash."""
        seen_hashes = set()
        combined = []
        for group in torrent_groups:
            if not group:
                continue
            items = [group] if isinstance(group, dict) else group
            for t in items:
                h = (t.get('hash') or '').lower()
                if h and h not in seen_hashes:
                    t['hash'] = h
                    seen_hashes.add(h)
                    combined.append(t)
        return combined

    def _check_debrid_cache_and_build(
        self,
        combined,
        episode,
        parse_view_fn,
        *,
        mal_id,
        media_type,
        debrid_cls,
        cache_sort_key='seeders',
        uncached_nonzero_only=False,
        is_show_pack=False,
        pass_show_pack=False,
    ):
        """Run a single batched Debrid().torrentCacheCheck and construct standardized source views."""
        if not combined:
            return []

        cache_list, uncached_raw = debrid_cls().torrentCacheCheck(
            combined,
            mal_id=mal_id,
            episode=episode,
            media_type=media_type,
            rescrape=getattr(self, 'rescrape', False),
        )
        cache_list = sorted(cache_list, key=lambda k: k.get(cache_sort_key, 0), reverse=True)
        if uncached_nonzero_only:
            uncached_list = [i for i in uncached_raw if i.get('seeders', 0) != 0]
        else:
            uncached_list = [i for i in uncached_raw if i.get('seeders', 0) > 0]
        uncached_list = sorted(uncached_list, key=lambda k: k.get('seeders', 0), reverse=True)

        view_kwargs = {'episode': episode}
        if pass_show_pack:
            view_kwargs['is_show_pack'] = is_show_pack

        mapfunc = partial(parse_view_fn, **view_kwargs)
        results = utils.parallel_process(cache_list, mapfunc) if cache_list else []
        if uncached_list and control.getBool('show.uncached'):
            mapfunc2 = partial(parse_view_fn, cached=False, **view_kwargs)
            results += utils.parallel_process(uncached_list, mapfunc2)
        abs_ep = getattr(self, 'absolute_episode', None)
        if abs_ep is not None and str(abs_ep).isdigit() and str(abs_ep).lstrip('0') != str(episode).lstrip('0'):
            abs_zfill = str(abs_ep).zfill(2)
            for src in results:
                if isinstance(src, dict):
                    src['absolute_episode'] = abs_zfill
        return results

    @staticmethod
    def build_torrent_source(
        res,
        episode,
        provider,
        *,
        cached=True,
        is_show_pack=False,
        use_release_info=False,
        parse_size_str=False,
        mark_batch_if_pack=False,
        extra_fields=None,
    ):
        """Build a standardized Kanso torrent source dict from a raw provider item."""
        name = res['name']
        source = {
            'release_title': name,
            'hash': res['hash'],
            'type': 'torrent',
            'quality': source_utils.getQuality(name),
            'debrid_provider': res.get('debrid_provider'),
            'provider': provider,
            'episode_re': episode,
            'size': res['size'],
            'byte_size': res.get('byte_size', 0),
            'info': source_utils.get_release_info(res) if use_release_info else source_utils.getInfo(name),
            'lang': source_utils.getAudio_lang(name),
            'channel': source_utils.getAudio_channel(name),
            'sub': source_utils.getSubtitle_lang(name),
            'cached': cached,
            'seeders': res.get('seeders', 0),
        }
        if extra_fields:
            source.update(extra_fields)

        torrent_url = str(res.get('torrent_url') or res.get('torrent') or '').strip()
        if torrent_url.startswith(('http://', 'https://')) and not source.get('torrent_url'):
            source['torrent_url'] = torrent_url

        if parse_size_str and not source['byte_size']:
            match = re.match(r'([\d.]+)\s*(\w+)', str(res.get('size') or ''))
            if match:
                try:
                    source['byte_size'] = source_utils.convert_to_bytes(float(match.group(1)), match.group(2))
                except (ValueError, KeyError):
                    pass

        if not cached:
            source['magnet'] = res.get('magnet', '')
            source['type'] += ' (uncached)'

        if mark_batch_if_pack:
            if res.get('package') or source_utils.is_season_pack(source):
                source['package'] = True
                source['is_pack'] = True
                if 'BATCH' not in source['info']:
                    source['info'].append('BATCH')
        else:
            source_utils.is_season_pack(source, is_show_pack=is_show_pack)

        return source

    def append_cache_uncached_noduplicates(self):
        """Deduplicate self.sources per (hash, debrid_provider), keeping best seeders/byte_size."""
        unique = {}
        for source in self.sources:
            key = (source.get('hash'), source.get('debrid_provider'))
            if not key[0]:
                continue
            if key in unique:
                current = unique[key]
                if source.get('seeders', -1) > current.get('seeders', -1):
                    unique[key] = source
                elif (
                    source.get('seeders', -1) == current.get('seeders', -1)
                    and source.get('byte_size', 0) > current.get('byte_size', 0)
                ):
                    unique[key] = source
            else:
                unique[key] = source

        self.cached = []
        self.uncached = []
        for source in unique.values():
            if source.get('cached'):
                self.cached.append(source)
            else:
                self.uncached.append(source)
