import os
from resources.lib.ui import control, database
from resources.lib.windows.base_window import BaseWindow as _CoreBaseWindow


class BaseWindow(_CoreBaseWindow):

    def __init__(self, xml_file, location, actionArgs=None):
        super().__init__(xml_file, location, actionArgs=None)
        self.actionArgs = actionArgs
        self.canceled = False

        self.setProperty('texture.white', os.path.join(control.IMAGES_PATH, 'white.png'))
        self.setProperty('texture.aver', os.path.join(control.IMAGES_PATH, 'anichart-icon-smile.png'))
        self.setProperty('texture.avernone', os.path.join(control.IMAGES_PATH, 'anichart-icon-none.png'))
        self.setProperty('texture.averstr', os.path.join(control.IMAGES_PATH, 'anichart-icon-null.png'))
        self.setProperty('texture.aversad', os.path.join(control.IMAGES_PATH, 'anichart-icon-frown.png'))
        self.setProperty('texture.popular', os.path.join(control.IMAGES_PATH, 'anichart-icon-popular.png'))
        self.setProperty('texture.mal', os.path.join(control.IMAGES_PATH, 'anichart-icon-mal.png'))
        self.setProperty('texture.anilist', os.path.join(control.IMAGES_PATH, 'anichart-icon-anilist.png'))
        self.setProperty('texture.imdb', os.path.join(control.IMAGES_PATH, 'anichart-icon-imdb.png'))
        self.setProperty('texture.trakt', os.path.join(control.IMAGES_PATH, 'anichart-icon-trakt.png'))
        self.setProperty('texture.tmdb', os.path.join(control.IMAGES_PATH, 'anichart-icon-tmdb.png'))
        self.setProperty('texture.simkl', os.path.join(control.IMAGES_PATH, 'anichart-icon-simkl.png'))
        self.setProperty('kanso.logo', control.OTAKU_LOGO3_PATH)
        self.setProperty('kanso.fanart', control.OTAKU_FANART)
        self.setProperty('settings.color', 'deepskyblue')
        self.setProperty('test.pattern', os.path.join(control.IMAGES_PATH, 'test_pattern.png'))
        self.setProperty('skin.dir', control.ADDON_PATH)

        if actionArgs is None:
            return

        if actionArgs.get('mal_id'):
            show_data = database.get_show(actionArgs['mal_id'])
            if show_data and show_data.get('kodi_meta'):
                self.item_information = database.loads(show_data['kodi_meta'])
            else:
                self.item_information = {}
        elif actionArgs.get('playnext'):
            self.item_information = actionArgs
        else:
            self.item_information = {}

        self.setProperty('item.art.thumb', self.item_information.get('thumb') or '')
        self.setProperty('item.art.poster', self.item_information.get('poster') or '')
        self.setProperty('item.art.fanart', self.item_information.get('fanart') or '')
        self.setProperty('item.info.title', self.item_information.get('name') or '')


AnichartWindow = BaseWindow
