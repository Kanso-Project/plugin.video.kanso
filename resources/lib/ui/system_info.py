# -*- coding: utf-8 -*-
"""
    Kanso Add-on - System, Memory Watermark, Web-PDB & Kodi 22 Power/CEC Helpers
    Extracted from ui/control.py (Wave 3) behind direct control.py re-exports
    while preserving dynamic mock/patch targets on control.*.
"""

import os
import sys

import xbmc
import xbmcgui
import xbmcvfs


def _ctrl():
    from resources.lib.ui import control
    return control


# ═══════════════════════════════════════════════════════════════════════════
#  Hardware / Memory Detection & C-37 32-Bit Watermark Guard
# ═══════════════════════════════════════════════════════════════════════════

_32BIT_VMSIZE_GUARD_MB = 2600.0
_32BIT_3GB_WATERMARK_MB = 960.0
_32BIT_3GB_VMSIZE_GUARD_MB = 2900.0
_MEMORY_PRESSURE_PROP = 'kanso.memory_pressure'
_MEMORY_CRITICAL_PROP = 'kanso.memory_critical'
_MEMORY_CRITICAL_NOTIFIED_PROP = 'kanso.memory_critical_notified'
_MEMORY_CONCURRENCY_PROP = 'kanso.memory_concurrency_limit'


def get_device_ram_mb() -> int | None:
    """Return total physical RAM in MB, or None if undetermined."""
    ram_mb = None
    try:
        with open('/proc/meminfo', 'r') as f:
            for line in f:
                if line.startswith('MemTotal:'):
                    ram_mb = int(line.split()[1]) // 1024
                    break
    except (OSError, ValueError, IndexError):
        pass

    if ram_mb is None:
        try:
            ram_mb = (os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')) // (1024 * 1024)
        except (AttributeError, ValueError, OSError):
            pass
    return ram_mb


def is_low_memory() -> bool:
    """Return True if device has <= 2GB RAM or is running on a 32-bit architecture."""
    if sys.maxsize <= 2**31 - 1:
        return True
    ram_fn = getattr(_ctrl(), 'get_device_ram_mb', get_device_ram_mb)
    ram_mb = ram_fn()
    return ram_mb is not None and ram_mb <= 2048


def _detect_max_threads() -> int:
    """Determine thread limit based on available physical memory and CPU count."""
    cpu = os.cpu_count() or 4
    ram_fn = getattr(_ctrl(), 'get_device_ram_mb', get_device_ram_mb)
    ram_mb = ram_fn()

    if ram_mb is not None and ram_mb <= 2048:
        # Low-spec Android TV / Fire TV stick (<= 2 GB RAM)
        return max(2, min(cpu, 4))
    elif ram_mb is not None and ram_mb <= 4096:
        # Mid-tier box (<= 4 GB RAM)
        return max(2, min(cpu, 6))
    else:
        # High-spec device or PC
        return max(2, min(cpu, 8))


def is_32bit_process(force_override=None) -> bool:
    """Return True when running in a 32-bit process (or when explicitly overridden in tests)."""
    if force_override is not None:
        return bool(force_override)
    return sys.maxsize <= (2**32)


def get_process_memory_mb(status_path='/proc/self/status'):
    """Read Linux /proc/self/status VmRSS, VmSize, VmPeak, and Threads, returning None on unsupported platforms."""
    try:
        with open(status_path, 'r', encoding='utf-8', errors='replace') as f:
            rss_kb = None
            vmsize_kb = None
            vmpeak_kb = None
            threads = None
            for line in f:
                if line.startswith('VmRSS:'):
                    parts = line.split()
                    if len(parts) >= 2:
                        rss_kb = int(parts[1])
                elif line.startswith('VmSize:'):
                    parts = line.split()
                    if len(parts) >= 2:
                        vmsize_kb = int(parts[1])
                elif line.startswith('VmPeak:'):
                    parts = line.split()
                    if len(parts) >= 2:
                        vmpeak_kb = int(parts[1])
                elif line.startswith('Threads:'):
                    parts = line.split()
                    if len(parts) >= 2:
                        threads = int(parts[1])
                if rss_kb is not None and vmsize_kb is not None and vmpeak_kb is not None and threads is not None:
                    break
            if rss_kb is None and vmsize_kb is None:
                return None
            out = {
                'rss_mb': round((rss_kb or 0) / 1024.0, 2),
                'vmsize_mb': round((vmsize_kb or 0) / 1024.0, 2),
            }
            if vmpeak_kb is not None:
                out['vmpeak_mb'] = round(vmpeak_kb / 1024.0, 2)
            if threads is not None:
                out['threads'] = threads
            return out
    except (OSError, ValueError, TypeError, IndexError):
        return None


def _trim_native_heap(trim_fn=None) -> bool:
    """Release freed native heap pages via glibc malloc_trim(0) or Android Bionic mallopt(-101, 0)."""
    if trim_fn is not None:
        try:
            return bool(trim_fn())
        except Exception:
            return False
    try:
        import ctypes
        for lib_name in ('libc.so.6', 'libc.so', None):
            try:
                libc = ctypes.CDLL(lib_name)
                trim_func = getattr(libc, 'malloc_trim', None)
                if trim_func:
                    trim_func.argtypes = [ctypes.c_size_t]
                    trim_func.restype = ctypes.c_int
                    trim_func(0)
                    return True
                mallopt_func = getattr(libc, 'mallopt', None)
                if mallopt_func and lib_name == 'libc.so':
                    mallopt_func.argtypes = [ctypes.c_int, ctypes.c_int]
                    mallopt_func.restype = ctypes.c_int
                    if mallopt_func(-101, 0):
                        return True
            except (OSError, AttributeError, TypeError, ValueError):
                continue
    except Exception as e:
        _ctrl().log(f"malloc_trim warning: {e}", 'debug')
    return False


def _resolve_32bit_memory_limits(ctrl):
    """Return ``(watermark_mb, vmsize_guard_mb)`` tuned for 32-bit Android ARM RAM tiers.

    Keeps 900/2600 MB on <= 2.5 GB sticks and scales conservatively to 960/2900 MB
    on 3 GB+ 32-bit devices (below observed 1.0–1.2 GB RSS / 3.4–3.7 GB VmSize
    steady-state SIGABRT/SIGSEGV ceilings in C-55/C-59).
    """
    watermark_mb = float(ctrl.getInt('general.memory_watermark_mb', default=900) or 900)
    if watermark_mb <= 0:
        watermark_mb = 900.0
    vmsize_guard_mb = ctrl._32BIT_VMSIZE_GUARD_MB
    ram_mb = ctrl.get_device_ram_mb()
    if ram_mb is not None and ram_mb > 2500:
        if watermark_mb == 900.0:
            watermark_mb = _32BIT_3GB_WATERMARK_MB
        vmsize_guard_mb = _32BIT_3GB_VMSIZE_GUARD_MB
    return watermark_mb, vmsize_guard_mb


def should_defer_heavy_db_maintenance(status_path='/proc/self/status', force_32bit=None):
    """Return ``(defer: bool, reason: str)`` to prevent 32-bit ARM SQLite VACUUM SIGABRT (C-55/C-59)."""
    ctrl = _ctrl()
    if not ctrl.is_32bit_process(force_override=force_32bit):
        return False, ''
    if ctrl.getGlobalProp(_MEMORY_CRITICAL_PROP) == 'true':
        return True, 'memory_critical_prop'
    if ctrl.getGlobalProp(_MEMORY_PRESSURE_PROP) == 'true':
        return True, 'memory_pressure_prop'
    mem = ctrl.get_process_memory_mb(status_path=status_path)
    if not mem:
        return False, ''
    watermark_mb, vmsize_guard_mb = _resolve_32bit_memory_limits(ctrl)
    rss_mb = mem.get('rss_mb', 0.0)
    vmsize_mb = mem.get('vmsize_mb', 0.0)
    if rss_mb >= (watermark_mb * 0.85):
        return True, f'rss={rss_mb:.1f}MB>=85%({watermark_mb:.0f}MB)'
    if vmsize_mb >= (vmsize_guard_mb * 0.85):
        return True, f'vmsize={vmsize_mb:.1f}MB>=85%({vmsize_guard_mb:.0f}MB)'
    return False, ''


def enforce_memory_watermark(
    context='service',
    multipage_worker=None,
    status_path='/proc/self/status',
    force_32bit=None,
    trim_fn=None,
):
    """Enforce C-37/C-55/C-59 32-bit Android ARM RSS/VmSize watermark guard with critical tier & hysteresis."""
    ctrl = _ctrl()
    is_32bit = ctrl.is_32bit_process(force_override=force_32bit)
    mem = ctrl.get_process_memory_mb(status_path=status_path)
    watermark_mb, vmsize_guard_mb = _resolve_32bit_memory_limits(ctrl)

    result = {
        'is_32bit': is_32bit,
        'rss_mb': mem.get('rss_mb', 0.0) if mem else None,
        'vmsize_mb': mem.get('vmsize_mb', 0.0) if mem else None,
        'watermark_mb': watermark_mb,
        'vmsize_guard_mb': vmsize_guard_mb,
        'triggered': False,
        'critical': False,
        'recovered': False,
        'action': 'none',
    }
    if not is_32bit or mem is None:
        return result

    rss_mb = mem.get('rss_mb', 0.0)
    vmsize_mb = mem.get('vmsize_mb', 0.0)
    rss_hit = rss_mb >= watermark_mb
    vmsize_hit = vmsize_mb >= vmsize_guard_mb
    is_critical = (rss_mb >= watermark_mb * 1.15) or (vmsize_mb >= vmsize_guard_mb * 1.10)

    if rss_hit or vmsize_hit:
        ctrl.setGlobalProp(_MEMORY_PRESSURE_PROP, 'true')
        ctrl.setGlobalProp(_MEMORY_CONCURRENCY_PROP, '1')
        if is_critical:
            ctrl.setGlobalProp(_MEMORY_CRITICAL_PROP, 'true')
        if multipage_worker is not None and hasattr(multipage_worker, 'set_memory_pressure'):
            try:
                multipage_worker.set_memory_pressure(True, max_workers=1)
            except Exception:
                pass
        ctrl.clean_memory(trim_fn=trim_fn)
        trimmed = ctrl._trim_native_heap(trim_fn=trim_fn)
        action = 'throttle_gc_trim' if trimmed else 'throttle_gc_only'
        result['triggered'] = True
        result['critical'] = is_critical
        result['action'] = action
        severity = 'critical' if is_critical else 'warning'
        extra_bits = []
        if 'vmpeak_mb' in mem:
            extra_bits.append(f"VmPeak={mem['vmpeak_mb']:.1f}MB")
        if 'threads' in mem:
            extra_bits.append(f"Threads={mem['threads']}")
        extra_str = f", {', '.join(extra_bits)}" if extra_bits else ''
        ctrl.log(
            f"MemoryWatermarkGuard: 32-bit memory pressure ({context}, {severity}) "
            f"VmRSS={rss_mb:.1f}MB (watermark={watermark_mb:.0f}MB), "
            f"VmSize={vmsize_mb:.1f}MB (guard={vmsize_guard_mb:.0f}MB){extra_str} -> {action}",
            'warning',
        )
        metric_kw = {
            'context': context,
            'severity': severity,
            'rss_mb': rss_mb,
            'vmsize_mb': vmsize_mb,
            'watermark_mb': watermark_mb,
            'vmsize_guard_mb': vmsize_guard_mb,
            'action': action,
        }
        if 'vmpeak_mb' in mem:
            metric_kw['vmpeak_mb'] = mem['vmpeak_mb']
        if 'threads' in mem:
            metric_kw['threads'] = mem['threads']
        ctrl.log_metric('memory_guard', level='warning', **metric_kw)
        if is_critical and ctrl.getGlobalProp(_MEMORY_CRITICAL_NOTIFIED_PROP) != 'true':
            try:
                if not xbmc.Player().isPlaying():
                    ctrl.setGlobalProp(_MEMORY_CRITICAL_NOTIFIED_PROP, 'true')
                    ctrl.notify(
                        ctrl.ADDON_NAME,
                        'High 32-bit memory usage detected; consider restarting Kodi soon.',
                        time=5000,
                        sound=False,
                    )
            except Exception:
                pass
        return result

    # Hysteresis clear when pressure flag is currently active and both RSS & VmSize drop < 85%
    if ctrl.getGlobalProp(_MEMORY_PRESSURE_PROP) == 'true' or ctrl.getGlobalProp(_MEMORY_CRITICAL_PROP) == 'true':
        if rss_mb < (watermark_mb * 0.85) and vmsize_mb < (vmsize_guard_mb * 0.85):
            ctrl.clearGlobalProp(_MEMORY_PRESSURE_PROP)
            ctrl.clearGlobalProp(_MEMORY_CRITICAL_PROP)
            ctrl.clearGlobalProp(_MEMORY_CONCURRENCY_PROP)
            if multipage_worker is not None and hasattr(multipage_worker, 'set_memory_pressure'):
                try:
                    multipage_worker.set_memory_pressure(False, max_workers=None)
                except Exception:
                    pass
            result['recovered'] = True
            result['action'] = 'hysteresis_cleared'
            ctrl.log_metric(
                'memory_guard',
                level='info',
                context=context,
                rss_mb=rss_mb,
                vmsize_mb=vmsize_mb,
                watermark_mb=watermark_mb,
                action='hysteresis_cleared',
            )
    return result


def clean_memory(trim_fn=None):
    """Trigger Python garbage collection, shrink/close loaded SQLite pools, and release heap via malloc_trim/mallopt."""
    ctrl = _ctrl()
    # 1. Clear excessive in-memory artwork cache
    if len(ctrl._artwork_cache) > 200:
        ctrl._artwork_cache.clear()

    if 'resources.lib.windows.base_window' in sys.modules:
        try:
            sys.modules['resources.lib.windows.base_window'].clear_artwork_cache()
        except AttributeError:
            pass

    # 2. Shrink and close thread-local SQLite connections only when database module was actually loaded
    if 'resources.lib.ui.database' in sys.modules:
        db_mod = sys.modules['resources.lib.ui.database']
        try:
            shrink_fn = getattr(db_mod, 'shrink_thread_connections', None)
            if callable(shrink_fn):
                shrink_fn()
        except Exception:
            pass
        try:
            db_mod.close_thread_connections()
        except AttributeError:
            pass

    # 3. Garbage collection
    try:
        import gc
        gc.collect()
    except Exception as e:
        ctrl.log(f"gc.collect warning: {e}", 'debug')

    # 4. Release freed heap pages to OS (Linux glibc & Android Bionic)
    ctrl._trim_native_heap(trim_fn=trim_fn)


# ═══════════════════════════════════════════════════════════════════════════
#  Web-PDB Remote Debugging Helpers
# ═══════════════════════════════════════════════════════════════════════════

def _load_webpdb():
    """Import and return web_pdb, adding script.module.web-pdb paths if needed."""
    try:
        import web_pdb
        return web_pdb
    except ImportError:
        for rel in (
            'special://home/addons/script.module.web-pdb/libs',
            'special://home/addons/script.module.web-pdb/lib',
        ):
            try:
                p = xbmcvfs.translatePath(rel)
                if p and os.path.isdir(p) and p not in sys.path:
                    sys.path.append(p)
            except Exception:
                pass
        import web_pdb
        return web_pdb


def get_webpdb_port(port=None) -> int:
    """Resolve configured Web-PDB port, ensuring port 5555 (ADB) is redirected to 5566."""
    ctrl = _ctrl()
    try:
        target_port = int(port if port is not None else (ctrl.getInt('webpdb.port') or 5566))
    except (TypeError, ValueError):
        target_port = 5566
    if target_port <= 0 or target_port == 5555:
        target_port = 5566
    return target_port


def is_webpdb_port_in_use(port=None) -> bool:
    """Return True if a local TCP listener (such as an active Web-PDB session) is already bound to port."""
    import socket
    target_port = _ctrl().get_webpdb_port(port)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(0.15)
            return sock.connect_ex(('127.0.0.1', target_port)) == 0
        finally:
            sock.close()
    except Exception:
        return False


def stop_webpdb_trace(port=None) -> bool:
    """Stop an active Web-PDB debugging server by closing in-process instances and sending 'c' over ws://127.0.0.1:<port>/ws."""
    import socket
    ctrl = _ctrl()
    target_port = ctrl.get_webpdb_port(port)
    stopped = False

    # 1. If WebPdb.active_instance exists in the current interpreter, release it
    try:
        if 'web_pdb' in sys.modules:
            web_pdb = sys.modules['web_pdb']
            active = getattr(getattr(web_pdb, 'WebPdb', None), 'active_instance', None)
            if active is not None:
                try:
                    active.set_continue()
                except Exception:
                    pass
                try:
                    if hasattr(active, 'console') and active.console is not None:
                        active.console.close()
                except Exception:
                    pass
                stopped = True
    except Exception:
        pass

    # 2. If port is bound (e.g. in another CPythonInvoker sub-interpreter), send 'c\n' via RFC 6455 WebSocket to /ws
    if ctrl.is_webpdb_port_in_use(target_port):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.settimeout(1.0)
                sock.connect(('127.0.0.1', target_port))
                handshake = (
                    f"GET /ws HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{target_port}\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                    f"Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode('ascii')
                sock.sendall(handshake)
                resp = sock.recv(1024)
                if b"101" in resp:
                    # Masked RFC 6455 text frame (opcode 0x81) with payload b"c\n" (len 2, mask 0x12345678)
                    mask = b"\x12\x34\x56\x78"
                    payload = b"c\n"
                    masked_payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                    frame = b"\x81\x82" + mask + masked_payload
                    # Follow with masked close frame (opcode 0x88, len 0)
                    close_frame = b"\x88\x80" + mask
                    sock.sendall(frame + close_frame)
                    stopped = True
                    ctrl.log(f"Stopped active Web-PDB server on port {target_port}", 'info')
            finally:
                sock.close()
        except Exception as e:
            ctrl.log(f"Web-PDB stop probe on port {target_port}: {e}", 'debug')

    return stopped


def start_webpdb_trace(port=None) -> bool:
    """Start an interactive Web-PDB debugging session on the configured port (default 5566)."""
    ctrl = _ctrl()
    target_port = ctrl.get_webpdb_port(port)
    if ctrl.is_webpdb_port_in_use(target_port):
        ctrl.log(f"Web-PDB port {target_port} is already active; skipping duplicate set_trace.", 'info')
        return True
    try:
        web_pdb = ctrl._load_webpdb()
        ctrl.log(f"Starting Web-PDB trace on port {target_port}", 'info')
        web_pdb.set_trace(port=target_port)
        return True
    except Exception as e:
        ctrl.log(f"Web-PDB set_trace failed on port {target_port}: {e}", 'warning')
        return False


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def webpdb_post_mortem_context(port=None):
    """Return web_pdb.catch_post_mortem(port=...) context manager or a safe no-op context."""
    ctrl = _ctrl()
    target_port = ctrl.get_webpdb_port(port)
    try:
        web_pdb = ctrl._load_webpdb()
        if hasattr(web_pdb, 'catch_post_mortem'):
            return web_pdb.catch_post_mortem(port=target_port)
    except Exception as e:
        ctrl.log(f"Web-PDB catch_post_mortem unavailable on port {target_port}: {e}", 'debug')
    return _NullContext()


# ═══════════════════════════════════════════════════════════════════════════
#  Kodi 22 Native Power, CEC, Database & Window Visibility Helpers
# ═══════════════════════════════════════════════════════════════════════════

_CEC_INT_POWER_MAP = {
    0: 'on',
    1: 'standby',
    2: 'in_transition_to_on',
    3: 'in_transition_to_standby',
}
_STANDBY_POWER_STATES = frozenset({
    'standby', 'suspend', 'sleep', 'off', 'dpms', 'in_standby',
    'in_transition_to_standby', 'transition_to_standby',
})
_ACTIVE_POWER_STATES = frozenset({'on', 'active', 'in_transition_to_on', 'transition_to_on'})


def _query_kodi22_power_status():
    """Return ``(status, is_explicit)`` from Kodi 22 ``xbmc.getDevicePowerStatus()``.

    ``is_explicit`` is True only when the Kodi 22 C++ API exists and returned a
    recognized active or standby state; otherwise False (Kodi 20/21 or unknown).
    """
    getter = getattr(xbmc, 'getDevicePowerStatus', None)
    if callable(getter):
        try:
            status = getter()
            if isinstance(status, int) and not isinstance(status, bool):
                mapped = _CEC_INT_POWER_MAP.get(status, 'unknown')
                return mapped, (mapped != 'unknown')
            if isinstance(status, str):
                norm = status.strip().lower()
                if norm.isdigit():
                    mapped = _CEC_INT_POWER_MAP.get(int(norm), 'unknown')
                    return mapped, (mapped != 'unknown')
                if norm and norm != 'unknown':
                    return norm, (norm in _STANDBY_POWER_STATES or norm in _ACTIVE_POWER_STATES)
        except Exception:
            pass
    return 'unknown', False


def get_device_power_status():
    """Query HDMI/CEC display power state natively via Kodi 22 C++ API (defaults to 'on' when unavailable)."""
    status, is_explicit = _ctrl()._query_kodi22_power_status()
    return status if is_explicit else 'on'


def is_device_in_standby():
    """Return True if connected display/AVR is in standby/suspend mode (NF-16).

    Gated by ``general.standby_throttling`` (default True). On Kodi 22, trusts an
    explicit active ('on') response from ``xbmc.getDevicePowerStatus()`` without
    falling back to screensaver visibility; falls back to DPMS/screensaver only
    when power status is unavailable or 'unknown' (e.g., Kodi 20/21).
    """
    ctrl = _ctrl()
    if not ctrl.getBool('general.standby_throttling', True):
        return False
    status, is_explicit = ctrl._query_kodi22_power_status()
    if status in _STANDBY_POWER_STATES:
        return True
    if is_explicit and status in _ACTIVE_POWER_STATES:
        return False
    try:
        return bool(xbmc.getCondVisibility('System.DPMSActive | System.ScreenSaverActive'))
    except Exception:
        return False


def get_cec_adapter_names():
    """Enumerate active HDMI-CEC adapters via Kodi 22 C++ API."""
    getter = getattr(xbmc, 'getCecAdapterNames', None)
    if callable(getter):
        try:
            names = getter()
            if isinstance(names, (list, tuple)):
                return [str(n) for n in names if n is not None]
        except Exception:
            pass
    return []


def get_database_name(db_type='video'):
    """Resolve Kodi database filename dynamically via Kodi 22 C++ API or JSON-RPC."""
    if hasattr(xbmc, 'getDatabaseName'):
        try:
            name = xbmc.getDatabaseName(db_type)
            if isinstance(name, str):
                return name
        except Exception:
            pass
    try:
        res = _ctrl().jsonrpc({'jsonrpc': '2.0', 'method': 'Database.GetDatabaseName', 'params': {'type': db_type}, 'id': 1})
        if name := res.get('result', {}).get('name'):
            return name
    except Exception:
        pass
    return 'MyVideos149.db' if db_type == 'video' else 'MyMusic84.db'


_NON_MODAL_DIALOG_IDS = frozenset({
    9999,   # WINDOW_INVALID (no dialog open)
    10104,  # WINDOW_DIALOG_VOLUME_BAR
    10107,  # WINDOW_DIALOG_KAI_TOAST (notification toast)
    10113,  # WINDOW_DIALOG_MUTE_BUG
    10115,  # WINDOW_DIALOG_SEEK_BAR
    10138,  # WINDOW_DIALOG_BUSY
    10151,  # WINDOW_DIALOG_EXT_PROGRESS
    10160,  # WINDOW_DIALOG_BUSY_NOCANCEL
})


def has_active_modal_dialog():
    """Return True when a user-interactive modal dialog (e.g. script-skinshortcuts,
    DialogSelect, AddonSettings, ContextMenu, Custom Skin Dialog) is active."""
    try:
        dlg_id = xbmcgui.getCurrentWindowDialogId()
        if not isinstance(dlg_id, int) or dlg_id < 1000:
            return False
        return dlg_id not in _NON_MODAL_DIALOG_IDS
    except Exception:
        return False


def is_interactive_video_nav():
    """Return True ONLY when Kodi is actively showing MyVideoNav (10025) with no
    foreign modal dialog (such as Skin Shortcuts or DialogSelect) open above it."""
    try:
        if xbmcgui.getCurrentWindowId() != 10025:
            return False
    except Exception:
        return False
    return not _ctrl().has_active_modal_dialog()


def is_addon_visible():
    try:
        if xbmcgui.getCurrentWindowId() == 10025:
            return True
    except Exception:
        pass
    if xbmc.getInfoLabel('Container.PluginName') == 'plugin.video.kanso':
        return True
    folder_path = xbmc.getInfoLabel('Container.FolderPath')
    if folder_path and 'plugin.video.kanso' in folder_path:
        return True
    return False
