# -*- coding: utf-8 -*-
"""
database.py - Kanso Database & Caching Layer (Domain Store Facade)
==================================================================
Thin backward-compatible facade re-exporting cohesive domain stores under
`resources.lib.ui.db.*` so all production callers and test monkeypatches
(`database.SQL`, `database.get_mappings`, `database._tables_ready`, etc.)
continue working identically.
"""

import ast  # noqa: F401
import atexit  # noqa: F401
import builtins  # noqa: F401
import hashlib  # noqa: F401
import io  # noqa: F401
import json  # noqa: F401
import os  # noqa: F401
import pickle  # noqa: F401
import random  # noqa: F401
import re  # noqa: F401
import threading  # noqa: F401
import time  # noqa: F401

import xbmcgui  # noqa: F401
import xbmcvfs  # noqa: F401
from sqlite3 import OperationalError, dbapi2  # noqa: F401

from kanso_service import sqlite_pool as _sqlite_pool  # noqa: F401
from resources.lib.ui import control, source_utils  # noqa: F401

from resources.lib.ui.db.connection import (  # noqa: F401
    _SAFE_PICKLE_BUILTINS,
    _SafeUnpickler,
    _json_default,
    dumps,
    _JSON_PARSE_MISS,
    loads,
    _thread_local,
    _conns_lock,
    _all_thread_conns,
    _dict_factory,
    _get_thread_conns,
    _is_db_corruption_error,
    execute_write_with_retry,
    prune_dead_thread_connections,
    shrink_thread_connections,
    close_thread_connections,
    close_all_connections,
    _quarantine_and_recover_db,
    _resolve_mmap_size_bytes,
    SQL,
    _tables_ready,
    _tables_ready_lock,
    _ensure_table,
    _VALID_SYNC_TABLES,
    _IDENTIFIER_RE,
    _validate_identifier,
    verify_sqlite_integrity,
)

from resources.lib.ui.db.cache import (  # noqa: F401
    _window,
    _MEM_GEN_PROP,
    _MEM_KEYS_PROP,
    _MAX_MEM_CACHE_BYTES,
    _get_mem_prefix,
    _register_mem_key,
    _bump_mem_generation,
    _mem_get,
    _mem_set,
    _mem_del,
    _init_cache_table,
    _is_empty_result,
    _last_get_cache_hit,
    was_last_get_cache_hit,
    get,
    _coalesce_locks,
    _coalesce_meta_lock,
    _legacy_build_cleaned,
    get_coalesced,
    remove,
    peek,
    _hash_function,
    generate_md5,
    is_cache_valid,
    _cache_write,
    _cache_delete,
    hash_function,
    cache_get,
    cache_insert,
    cache_remove,
    cache_clear,
    cache_clear_providers,
    cache_clear_scrapers,
    cache_clear_metadata,
    prune_expired_cache,
    checkpoint_databases,
)

from resources.lib.ui.db.shows import (  # noqa: F401
    _SYNC_TABLE_DDLS,
    _ensure_sync_table,
    get_show,
    update_show,
    get_show_meta,
    update_show_meta,
    update_kodi_meta,
    add_mapping_id,
    get_show_data,
    update_show_data,
    get_episode,
    get_episode_list,
    update_episode,
    update_show_season,
    update_episode_column,
    update_episode_batch,
    remove_from_database,
    set_season_pack,
    get_season_pack,
    clear_season_pack,
    _has_cache_id,
    set_episode_sources,
    get_episode_sources,
    clear_episode_sources,
    save_last_played_source,
    get_last_played_source,
)

from resources.lib.ui.db.mappings import (  # noqa: F401
    normalize_mal_picture_url,
    get_mappings,
    get_unique_ids,
    get_unique_ids_batch,
    get_mal_ids,
    get_tvdb_rules,
    get_mappings_metadata,
    get_metadata_db_info,
    get_offline_anime_metadata,
    enrich_rows_from_metadata_db,
    enrich_kodi_items_from_metadata_db,
    _mapping_tables,
    _mapping_anime_columns,
    get_mapping_aliases,
    _MAPPING_FMT_MAP,
    _MAPPING_SEASON_ORDER,
    _normalize_mapping_format,
    _mapping_select_columns,
    get_mapping_years,
    _MAPPING_FMT_LABELS,
    get_mapping_season_counts,
    browse_mappings_by_year_season,
    search_mappings_by_title,
    _FRANCHISE_ORDER,
    get_franchise_entries,
    get_franchise_watch_order,
    get_sequel_mal_id,
    get_schedule_ids,
    get_mapping_filler_map,
    get_episode_offset_from_mappings,
    _coerce_pos_int,
    resolve_mappings_with_fallback,
    _BUILTIN_API_INFO,
    get_info,
)

from resources.lib.ui.db.watchlist import (  # noqa: F401
    _WATCHLIST_SORT_COLUMNS,
    get_watchlist_cache,
    get_watchlist_cache_count,
    get_watchlist_cache_last_updated,
    save_watchlist_cache,
    _extract_mal_id,
    clear_watchlist_cache,
    is_watchlist_cache_valid,
    get_watchlist_activity,
    save_watchlist_activity,
    clear_watchlist_activity,
    get_all_watchlist_mal_ids,
    save_anilist_enrichment_batch,
    get_anilist_enrichment_batch,
    clear_anilist_enrichment,
    _SEARCH_TYPES,
    _validate_search_type,
    _ensure_search_tables,
    getSearchHistory,
    addSearchHistory,
    clearSearchHistory,
    clearSearchCatagory,
    remove_search,
)

from resources.lib.ui.db.telemetry import (  # noqa: F401
    _format_db_bytes,
    _PROVIDER_CACHE_TOKENS,
    _METADATA_CACHE_TOKENS,
    _all_database_specs,
    get_database_telemetry,
    get_database_stats,
    _SCRAPER_LATENCY_CACHE_KEY,
    _SCRAPER_ANALYTICS_CACHE_KEY,
    _SCRAPER_LATENCY_MAX_SAMPLES,
    _SCRAPER_LATENCY_LOCK,
    _percentile,
    _read_cache_json_dict,
    _append_latency_sample_locked,
    record_provider_latency,
    record_provider_scrape_event,
    get_provider_p90_latencies,
    get_scraper_analytics_snapshot,
    get_cache_breakdown,
    get_scraper_metrics_report,
    clear_scraper_metrics,
    vacuum_all_databases,
    check_database_integrity,
)

from resources.lib.ui.db.jobs import (  # noqa: F401
    _init_multipage_jobs_table,
    enqueue_multipage_job,
    dequeue_multipage_job,
    update_multipage_job_progress,
    mark_multipage_job_done,
    mark_multipage_job_failed,
    prune_stale_multipage_jobs,
    _ensure_scrobble_retry_queue_table,
    enqueue_scrobble_retry,
    get_due_scrobble_retries,
    list_scrobble_retry_queue,
    remove_scrobble_retry,
    _pb_failover_key,
    save_playback_failover_context,
    get_playback_failover_context,
)

from resources.lib.ui.db.overrides import (  # noqa: F401
    _ensure_series_overrides_table,
    get_series_override,
    set_series_override,
    update_series_sub_offset,
    pin_series_release_group,
    unpin_series_release_group,
    exclude_series_release_group,
    delete_series_override,
    list_series_overrides,
)
