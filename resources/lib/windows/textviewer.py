from resources.lib.windows.base_window import BaseWindow

# Stay safely under BaseWindow's 64 KB (65,536 byte) UTF-8 Window property ceiling
_MAX_TEXTVIEWER_PROP_BYTES = 60000
_TRUNCATION_NOTICE = '\n\n... [Older history truncated — see full file in add-on folder] ...'


def _fit_window_property_text(text, max_bytes=_MAX_TEXTVIEWER_PROP_BYTES):
    """Truncate oversized viewer text on a clean line boundary within max_bytes UTF-8."""
    if not text:
        return ''
    val = str(text)
    encoded = val.encode('utf-8', errors='replace')
    if len(encoded) <= max_bytes:
        return val
    notice_bytes = _TRUNCATION_NOTICE.encode('utf-8')
    budget = max(0, max_bytes - len(notice_bytes))
    clipped = encoded[:budget].decode('utf-8', errors='ignore')
    last_nl = clipped.rfind('\n')
    if last_nl > 0:
        clipped = clipped[:last_nl]
    return clipped.rstrip() + _TRUNCATION_NOTICE


class TextViewerXML(BaseWindow):
    def __init__(self, xmlFilename: str, scriptPath: str, *args, **kwargs):
        super().__init__(xmlFilename, scriptPath)
        self.heading = kwargs.get('heading')
        self.instructions_text = kwargs.get('instructions_text')
        self.changelog_text = kwargs.get('changelog_text')
        self.news_text = kwargs.get('news_text')
        self.actioned = None

    def run(self):
        self.doModal()
        self.clearProperties()

    def onInit(self):
        self.set_properties()
        try:
            self.setFocusId(2062)
        except Exception:
            try:
                self.setFocusId(2060)
            except Exception:
                pass

    def onClick(self, controlID):
        self.handle_action(controlID)

    def handle_action(self, controlID):
        self.actioned = True
        self.close()

    def onAction(self, action):
        # Handle all back, previous menu, escape, stop, and context-dismiss actions
        # 9: ACTION_BACK, 10: ACTION_PREVIOUS_MENU, 13: ACTION_STOP,
        # 92: ACTION_NAV_BACK, 110: ACTION_CONTEXT_MENU, 216: KEY_ESC
        if self.is_back_action(action, extra_ids=(13, 110)):
            self.actioned = True
            self.close()
            return

        try:
            super().onAction(action)
        except Exception:
            pass

    def set_properties(self):
        self.setProperty('kanso.news_text', _fit_window_property_text(self.news_text))
        self.setProperty('kanso.changelog_text', _fit_window_property_text(self.changelog_text))
        self.setProperty('kanso.text', _fit_window_property_text(self.instructions_text))
        self.setProperty('kanso.heading', _fit_window_property_text(self.heading, max_bytes=4096))
