# -*- coding: utf-8 -*-
"""
    Kanso Add-on - Kodi Dialog, Notification, Window Property & URL Helpers
    Extracted from ui/control.py (Wave 3) behind direct control.py re-exports
    while preserving dynamic mock/patch targets on control.*.
"""

import json
import re
import subprocess
import sys
from urllib import parse

import xbmc
import xbmcgui


def _ctrl():
    from resources.lib.ui import control
    return control


# ═══════════════════════════════════════════════════════════════════════════
#  Window Properties, Busy Dialog & URL Helpers
# ═══════════════════════════════════════════════════════════════════════════

def closeBusyDialog():
    ctrl = _ctrl()
    if xbmc.getCondVisibility('Window.IsActive(busydialog)'):
        ctrl.execute('Dialog.Close(busydialog)')
    if xbmc.getCondVisibility('Window.IsActive(busydialognocancel)'):
        ctrl.execute('Dialog.Close(busydialognocancel)')


def copy2clip(txt):
    platform = sys.platform
    if platform == 'win32':
        try:
            subprocess.run(['clip'], input=str(txt), text=True, check=False)
            return True
        except (AttributeError, OSError):
            pass
    return False


def colorstr(text, color='deepskyblue'):
    return f"[COLOR {color}]{text}[/COLOR]"


def refresh():
    _ctrl().execute('Container.Refresh')


def setGlobalProp(property, value):
    ctrl = _ctrl()
    val_str = str(value if value is not None else '')
    if len(val_str.encode('utf-8')) > 65536:
        try:
            ctrl.log(
                f"Global property '{property}' exceeds 64KB ceiling ({len(val_str.encode('utf-8'))} bytes), rejecting write",
                'warning',
            )
        except Exception:
            pass
        return
    ctrl.homeWindow.setProperty(property, val_str)


def getGlobalProp(property):
    return _ctrl().homeWindow.getProperty(property)


def clearGlobalProp(property):
    _ctrl().homeWindow.clearProperty(property)


def getInfoLabel(label):
    return xbmc.getInfoLabel(label)


def lang(x):
    return _ctrl().language(x)


def addon_url(url):
    return f"plugin://{_ctrl().ADDON_ID}/{url}"


def get_plugin_url(url):
    addon_base = _ctrl().addon_url('')
    return url[len(addon_base):]


def get_plugin_params(param):
    return dict(parse.parse_qsl(param.replace('?', '')))


def get_payload_params(url):
    ctrl = _ctrl()
    url_list = url.rsplit('?', 1)
    if len(url_list) == 1:
        url_list.append('')
    payload, params = url_list
    return ctrl.get_plugin_url(payload), ctrl.get_plugin_params(params)


def exit_code():
    ctrl = _ctrl()
    if ctrl.getSetting('reuselanguageinvoker.status') == 'Enabled':
        ctrl.exit_(0)


def keyboard(title, text=''):
    keyboard_ = xbmc.Keyboard(text, title, False)
    keyboard_.doModal()
    if keyboard_.isConfirmed():
        return keyboard_.getText()
    return keyboard_.getText() if keyboard_.isConfirmed() else ""


# ═══════════════════════════════════════════════════════════════════════════
#  GUI - Dialogs, Notifications & JSON-RPC
# ═══════════════════════════════════════════════════════════════════════════

def wait_loop(step: int, timeout: int, path: str, path2: str = '', *, require_item_count=False):
    """
    :param step: Step wait time in ms
    :param timeout: max timeout time in ms
    :param path: path to match Container.FolderPath
    :param path2: path2 to match Container.FolderPath
    :param require_item_count: if True, also wait until Container.NumItems parses as int > 0
    """
    step = max(1, step)
    max_loop = max(1, int(timeout / step))
    for _ in range(max_loop):
        xbmc.sleep(step)
        if xbmcgui.getCurrentWindowId() == 10025:
            kodi_path = xbmc.getInfoLabel('Container.FolderPath')
            paths_ok = path in kodi_path or (path2 and path2 in kodi_path)
            if paths_ok:
                if xbmc.getCondVisibility("Container.IsUpdating"):
                    continue
                if require_item_count:
                    try:
                        n = int(xbmc.getInfoLabel('Container.NumItems'))
                    except ValueError:
                        continue
                    if n <= 0:
                        continue
                break
    else:
        _ctrl().log(f"Waited ({step * max_loop}ms) for path {xbmc.getInfoLabel('Container.FolderPath')}")


_RE_KODI_TAG = re.compile(
    r'\[/?(?:COLOR(?:\s+[^\]]+|=.*?)?|B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|CR)\]',
    re.IGNORECASE,
)
_RE_CONTROL_CHARS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def sanitize_dialog_text(text, strip_formatting=False) -> str:
    """Sanitize strings passed to Kodi UI dialogs to prevent formatting spoofing and control char injection."""
    if text is None:
        return ''
    if not isinstance(text, str):
        text = str(text)
    # Strip dangerous non-printable control characters and null bytes
    text = _RE_CONTROL_CHARS.sub('', text)
    if strip_formatting:
        text = _RE_KODI_TAG.sub('', text)
    return text.strip()


def closeAllDialogs():
    _ctrl().execute('Dialog.Close(all,true)')


def ok_dialog(title, text):
    s = _ctrl().sanitize_dialog_text
    return xbmcgui.Dialog().ok(s(title), s(text))


def textviewer_dialog(title, text):
    s = _ctrl().sanitize_dialog_text
    xbmcgui.Dialog().textviewer(s(title), s(text))


def yesno_dialog(title, text, nolabel='', yeslabel=''):
    s = _ctrl().sanitize_dialog_text
    return xbmcgui.Dialog().yesno(s(title), s(text), s(nolabel or ''), s(yeslabel or ''))


def yesnocustom_dialog(title, text, customlabel='', nolabel='', yeslabel='', autoclose=0, defaultbutton=0):
    s = _ctrl().sanitize_dialog_text
    return xbmcgui.Dialog().yesnocustom(
        s(title),
        s(text),
        s(customlabel),
        s(nolabel),
        s(yeslabel),
        autoclose,
        defaultbutton,
    )


def notify(title, text, icon=None, time=5000, sound=False):
    ctrl = _ctrl()
    if icon is None:
        icon = ctrl.KANSO_LOGO3_PATH
    s = ctrl.sanitize_dialog_text
    xbmcgui.Dialog().notification(s(title), s(text), icon, time, sound)


def input_dialog(title, input_='', option=0):
    s = _ctrl().sanitize_dialog_text
    return xbmcgui.Dialog().input(s(title), input_, option)


def multiselect_dialog(title, dialog_list, preselect=None):
    s = _ctrl().sanitize_dialog_text
    clean_list = [s(item) if isinstance(item, str) else item for item in dialog_list]
    return xbmcgui.Dialog().multiselect(s(title), clean_list, preselect=preselect)


def select_dialog(title, dialog_list, preselect=0):
    s = _ctrl().sanitize_dialog_text
    clean_list = [s(item) if isinstance(item, str) else item for item in dialog_list]
    return xbmcgui.Dialog().select(s(title), clean_list, preselect=preselect)


def numeric_dialog(type_, heading, default_value=''):
    s = _ctrl().sanitize_dialog_text
    return xbmcgui.Dialog().numeric(type_, s(heading), default_value)


def context_menu(context_list):
    return xbmcgui.Dialog().contextmenu(context_list)


def browse(type_, heading, shares, mask=''):
    return xbmcgui.Dialog().browse(type_, heading, shares, mask)


def jsonrpc(json_data):
    raw = xbmc.executeJSONRPC(json.dumps(json_data))
    return _ctrl().loads_json(raw, default={})


def kodi_get_setting(setting_id):
    """Retrieve a Kodi system/GUI setting value via JSON-RPC."""
    try:
        res = _ctrl().jsonrpc({'jsonrpc': '2.0', 'method': 'Settings.GetSettingValue', 'params': {'setting': setting_id}, 'id': 1})
        val = res.get('result', {}).get('value')
        return val if val is not None else ''
    except Exception:
        return ''
