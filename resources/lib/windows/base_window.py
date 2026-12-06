from contextlib import contextmanager
import random
import weakref
import xbmcgui

from resources.lib.ui import control, database

# Session-based cache for artwork selections to avoid repeated random.choice() calls
_artwork_cache = {}

# Standard Kodi + Android TV back/cancel action IDs
BACK_ACTION_IDS = (9, 10, 92, 216)


def clear_artwork_cache():
    """Clear in-memory window artwork cache to release texture handles."""
    global _artwork_cache
    _artwork_cache.clear()


@contextmanager
def open_modal(dialog_cls, *args, **kwargs):
    """Short-lived helper context manager ensuring modal WindowXML close() and del.

    Use only in short helper functions that return immediately so the caller's
    reference to *dlg* does not outlive the dialog. For long-lived playback loops
    (e.g. WatchlistPlayer), use ``run_modal()`` instead.
    """
    dlg = dialog_cls(*args, **kwargs)
    try:
        yield dlg
    finally:
        try:
            dlg.close()
        except Exception:
            pass
        del dlg


def run_modal(dialog_cls, *args, extractor=None, **kwargs):
    """Instantiate, display via doModal(), extract result before close, and dispose C++ SWIG dialog.

    Never exposes the WindowXMLDialog reference to the caller's frame (safe for
    long-lived marathon playback loops per C-06 / SWIG teardown hygiene).
    """
    dlg = None
    try:
        dlg = dialog_cls(*args, **kwargs)
        result = dlg.doModal()
        if callable(extractor):
            return extractor(dlg, result)
        return result
    finally:
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
            del dlg


class BaseWindow(xbmcgui.WindowXMLDialog):
    _active_windows = weakref.WeakSet()
    BACK_ACTION_IDS = BACK_ACTION_IDS

    def __init__(self, xml_file, location, *args, actionArgs=None, **kwargs):
        super().__init__(xml_file, location, *args, **kwargs)
        self._win_closed = False
        self.actionArgs = actionArgs
        try:
            BaseWindow._active_windows.add(self)
        except Exception:
            pass

        control.closeBusyDialog()

        # Early exit for skip_intro to avoid unnecessary processing
        if actionArgs is None or actionArgs.get('item_type') == 'skip_intro':
            return

        # Cache mal_id for reuse
        self._mal_id = actionArgs.get('mal_id')
        item_type = actionArgs.get('item_type')

        # Initialize item_information
        if self._mal_id:
            show_data = database.get_show(self._mal_id)
            if show_data:
                self.item_information = database.loads(show_data['kodi_meta'])
                show_meta = database.get_show_meta(self._mal_id)
                if show_meta:
                    self.item_information.update(database.loads(show_meta.get('art')))
            else:
                self.item_information = {}
        elif item_type == 'playing_next':
            self.item_information = actionArgs
            for prop_key in ('tvshowtitle', 'season', 'episode', 'aired', 'rating'):
                val = actionArgs.get(prop_key)
                if val is not None:
                    if prop_key == 'rating' and isinstance(val, dict):
                        val = val.get('score')
                    self.setProperty(f'item.info.{prop_key}', str(val))
        else:
            self.item_information = {}

        # Set properties efficiently
        self._set_window_properties()

    def _set_window_properties(self):
        """Set window properties in a single method to reduce overhead"""
        global _artwork_cache
        if len(_artwork_cache) > 200:
            _artwork_cache.clear()

        # Handle thumb with caching
        thumb = self.item_information.get('thumb')
        if thumb:
            if isinstance(thumb, list):
                cache_key = f"thumb_{self._mal_id}"
                if cache_key in _artwork_cache:
                    thumb = _artwork_cache[cache_key]
                else:
                    thumb = random.choice(thumb)
                    _artwork_cache[cache_key] = thumb
            self.setProperty('item.art.thumb', thumb)

        # Handle fanart with new artwork.fanart setting and caching
        artwork_fanart_enabled = control.getBool('artwork.fanart')
        fanart = self.item_information.get('fanart')
        if not fanart or not artwork_fanart_enabled:
            fanart = control.KANSO_FANART
        else:
            if isinstance(fanart, list):
                if control.getBool('context.kanso.fanartselect') and self._mal_id:
                    cache_key = f"fanart_{self._mal_id}"
                    if cache_key in _artwork_cache:
                        fanart = _artwork_cache[cache_key]
                    else:
                        # Get fanart selection using string lists
                        mal_ids = control.getStringList('fanart.mal_ids')
                        fanart_selections = control.getStringList('fanart.selections')
                        mal_id_str = str(self._mal_id)

                        try:
                            index = mal_ids.index(mal_id_str)
                            fanart_select = fanart_selections[index] if index < len(fanart_selections) else ''
                            fanart = fanart_select if fanart_select else random.choice(fanart)
                        except (ValueError, IndexError):
                            fanart = random.choice(fanart)
                        _artwork_cache[cache_key] = fanart
                else:
                    cache_key = f"fanart_{self._mal_id}"
                    if cache_key in _artwork_cache:
                        fanart = _artwork_cache[cache_key]
                    else:
                        fanart = random.choice(fanart)
                        _artwork_cache[cache_key] = fanart
            # If fanart is already a string (pre-selected), use it directly

        # Handle clearlogo with new artwork.clearlogo setting
        artwork_clearlogo_enabled = control.getBool('artwork.clearlogo')
        clearlogo = self.item_information.get('clearlogo') or control.KANSO_LOGO2_PATH
        if not artwork_clearlogo_enabled:
            clearlogo = control.KANSO_LOGO2_PATH
        elif isinstance(clearlogo, list):
            if clearlogo:
                # This shouldn't happen with new code, but handle legacy data
                cache_key = f"clearlogo_{self._mal_id}"
                if cache_key in _artwork_cache:
                    clearlogo = _artwork_cache[cache_key]
                else:
                    clearlogo = random.choice(clearlogo)
                    _artwork_cache[cache_key] = clearlogo
            else:
                clearlogo = control.KANSO_LOGO2_PATH
        # If clearlogo is already a string (pre-selected), use it directly

        # Set properties in batch
        poster = self.item_information.get('poster')
        if isinstance(poster, (list, tuple)):
            poster = poster[0] if poster else ''
        self.setProperty('item.art.fanart', fanart or '')
        self.setProperty('item.art.poster', poster or '')
        self.setProperty('item.art.clearlogo', clearlogo or '')
        self.setProperty('item.info.title', self.item_information.get('name') or self.item_information.get('title_userPreferred') or self.item_information.get('title') or '')

        # Movie-specific properties
        if self.item_information.get('format') in ['MOVIE', 'Movie']:
            self.setProperty('item.info.plot', self.item_information.get('plot') or '')
            rating = self.item_information.get('rating')
            if isinstance(rating, dict):
                rating = rating.get('score')
            self.setProperty('item.info.rating', rating if rating is not None else '')
            movie_title = self.item_information.get('title_userPreferred') or self.item_information.get('name') or self.item_information.get('title') or ''
            self.setProperty('item.info.title', movie_title)

    def setProperty(self, key, value):
        """Override WindowXML setProperty to coerce None/lists and enforce the 64KB UTF-8 ceiling."""
        key_str = str(key or '')
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ''
        val_str = '' if value is None else str(value)
        if len(val_str.encode('utf-8', errors='replace')) > 65536:
            control.log(f"BaseWindow: skipping oversized property '{key_str}' (>64KB)", 'warning')
            return
        super().setProperty(key_str, val_str)

    def getControlList(self, control_id):
        """Get and check the control for the ControlList type.

        :param control_id: Control id to get and check for ControlList
        :type control_id: int
        :return: The checked control
        :rtype: xbmcgui.ControlList
        """
        try:
            ctrl = self.getControl(control_id)
        except RuntimeError as e:
            control.log(f'Control does not exist {control_id}', 'error')
            control.log(str(e), 'error')
            raise
        if not isinstance(ctrl, xbmcgui.ControlList):
            raise AttributeError(f"Control with Id {control_id} should be of type ControlList")
        return ctrl

    def cleanup(self):
        """Release internal references, callbacks, and clear properties to allow clean SWIG director destruction."""
        self.item_information = None
        # Note: actionArgs is a dict shared with parent windows/callers; do not mutate
        # or null it here (callers still read it after close()).
        if hasattr(self, 'display_list'):
            self.display_list = None
        try:
            self.clearProperties()
        except Exception:
            pass

    @classmethod
    def is_back_action(cls, action_or_id, extra_ids=()):
        """Return True when *action_or_id* represents a Back/Cancel/Previous-Menu action (incl. Android TV 216)."""
        try:
            action_id = action_or_id.getId() if hasattr(action_or_id, 'getId') else int(action_or_id)
        except (TypeError, ValueError):
            return False
        nav_back = getattr(xbmcgui, 'ACTION_NAV_BACK', 92)
        prev_menu = getattr(xbmcgui, 'ACTION_PREVIOUS_MENU', 10)
        return action_id in cls.BACK_ACTION_IDS or action_id in (nav_back, prev_menu) or action_id in extra_ids

    def update_list_in_place(self, list_control_or_id, items, binder_fn, item_factory=None, selected_idx=None, preserve_selection=True):
        """Mutate an existing ControlList in place without calling reset() on populated rows.

        Updates existing ListItems via ``getListItem(idx)``, appends missing items via
        ``addItem()``, trims excess tail items via ``hasattr``-guarded ``removeItem(size - 1)``
        (falling back to ``reset()`` only when shrinking a control without ``removeItem``),
        and restores ``selectItem(pos)`` cleanly.
        """
        if isinstance(list_control_or_id, int):
            try:
                ctrl = self.getControl(list_control_or_id)
            except Exception:
                return False
        else:
            ctrl = list_control_or_id
        if ctrl is None:
            return False

        if selected_idx is not None:
            target_sel = selected_idx
        elif preserve_selection:
            try:
                target_sel = ctrl.getSelectedPosition()
            except Exception:
                target_sel = 0
        else:
            target_sel = None

        try:
            current_len = ctrl.size()
        except Exception:
            current_len = 0

        items_list = list(items or ())
        target_len = len(items_list)

        def _make_item(item, idx):
            if callable(item_factory):
                return item_factory(item, idx)
            li = xbmcgui.ListItem(label='')
            binder_fn(li, item, idx)
            return li

        if target_len < current_len:
            if hasattr(ctrl, 'removeItem'):
                while ctrl.size() > target_len:
                    ctrl.removeItem(ctrl.size() - 1)
                for idx, item in enumerate(items_list):
                    li = ctrl.getListItem(idx)
                    if li is not None:
                        binder_fn(li, item, idx)
            else:
                ctrl.reset()
                for idx, item in enumerate(items_list):
                    ctrl.addItem(_make_item(item, idx))
        else:
            for idx, item in enumerate(items_list):
                if idx < current_len:
                    li = ctrl.getListItem(idx)
                    if li is not None:
                        binder_fn(li, item, idx)
                else:
                    ctrl.addItem(_make_item(item, idx))

        if target_len > 0 and target_sel is not None:
            clamped = max(0, min(target_len - 1, int(target_sel)))
            try:
                ctrl.selectItem(clamped)
            except Exception:
                pass
        return True

    def close(self):
        """Override close to ensure cleanup and avoid duplicate close calls.

        Subclasses MUST NOT set ``self._win_closed = True`` prior to calling
        ``self.close()`` (R-04 / R-56); let ``BaseWindow.close()`` own the flag.
        """
        if getattr(self, '_win_closed', False):
            return
        self._win_closed = True
        try:
            self.cleanup()
        except Exception:
            pass
        super().close()

    @classmethod
    def cleanup_all(cls):
        """Explicitly close and release any remaining WindowXMLDialog instances before invoker exit."""
        active = list(cls._active_windows)
        for win in active:
            if win is not None:
                try:
                    win.close()
                except Exception:
                    pass
        cls._active_windows.clear()


BaseWindowXML = BaseWindow
