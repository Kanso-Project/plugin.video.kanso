import xbmc

from resources.lib.ui import control
from resources.lib.windows.base_window import BaseWindow


class SkipIntro(BaseWindow):
    def __init__(self, xml_file, xml_location, actionArgs=None):
        super().__init__(xml_file, xml_location, actionArgs=actionArgs)
        self.player = xbmc.Player()
        try:
            self.total_time = int(self.player.getTotalTime())
        except Exception:
            self.total_time = 1440
        try:
            self.playing_file = self.player.getPlayingFile()
        except Exception:
            self.playing_file = ''
        self.current_time = 0
        self.skipintro_end_skip_time = actionArgs['skipintro_end'] if actionArgs else 90
        self.skipintro_aniskip = actionArgs['skipintro_aniskip'] if actionArgs else False
        self.next_marker_end = actionArgs.get('next_marker_end') if isinstance(actionArgs, dict) else None
        self.closed = False
        self.actioned = None

    def onInit(self):
        label = (
            (self.actionArgs.get('skip_label') if isinstance(self.actionArgs, dict) else '')
            or control.getGlobalProp('kanso.skipintro.label')
            or 'Skip Intro'
        )
        self.setProperty('kanso.skipintro.label', str(label))
        control.setGlobalProp('kanso.skipintro.label', str(label))
        try:
            btn = self.getControl(3001)
            if btn is not None and hasattr(btn, 'setLabel'):
                btn.setLabel(str(label))
        except Exception:
            pass
        if isinstance(self.actionArgs, dict) and self.actionArgs.get('ui_review'):
            return
        self.background_tasks()

    def background_tasks(self):
        """Optimized background task with longer sleep intervals"""
        while not self.closed:
            p = self.player
            if not p:
                break
            try:
                if not p.isPlaying():
                    break
                self.current_time = int(p.getTime())
                if self.total_time <= 0:
                    self.total_time = int(p.getTotalTime())
                end_limit = max(float(self.skipintro_end_skip_time or 0), float(self.next_marker_end or 0))
                if (self.total_time > 0 and (self.total_time - self.current_time <= 2)) or (self.current_time > end_limit):
                    break
            except Exception:
                break
            if control.monitor.waitForAbort(1):
                break
        self.close()

    def doModal(self):
        super().doModal()

    def close(self):
        if getattr(self, 'closed', False):
            return
        self.closed = True
        self.player = None
        super().close()

    def onClick(self, controlId):
        self.handle_action(controlId)

    def handle_action(self, controlId):
        if controlId == 3001:
            self.actioned = True
            target_end = self.next_marker_end or self.skipintro_end_skip_time
            if self.player:
                try:
                    if self.skipintro_aniskip or self.next_marker_end:
                        self.player.seekTime(target_end)
                    else:
                        self.player.seekTime(int(self.player.getTime()) + control.getInt('skipintro.time'))
                except Exception as e:
                    control.log(f'SkipIntro seekTime error: {e}', 'debug')
            self.close()

        if controlId == 3002:
            self.actioned = True
            self.close()

    def onAction(self, action):
        actionID = action.getId()

        if actionID in [9, 10, 92, 216]:
            # BACK / BACKSPACE / ESCAPE (including Android TV remote back action 9)
            self.close()
