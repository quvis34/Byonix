import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import engine
import i18n
import main


class LauncherLanguage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def tearDown(self):
        i18n.set_language(None)

    def test_locale_detection_and_explicit_saved_choice(self):
        with tempfile.TemporaryDirectory() as d, patch.object(engine, 'DATA', Path(d)):
            for env, expected in [
                ({'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'en_US.UTF-8'}, 'en'),
                ({'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'ru_RU.UTF-8'}, 'ru'),
                ({'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'ru_RU.UTF-8', 'BYONIX_LANG': 'en'}, 'en'),
            ]:
                with patch.dict(os.environ, env, clear=True):
                    i18n.set_language(None)
                    self.assertEqual(i18n.current(), expected)
                    self.assertEqual(engine.load()['language'], expected)
            i18n.set_language(None)
            engine.save(dict(engine.DEFAULT, language='en'))
            with patch.dict(os.environ, {'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'ru_RU.UTF-8'}, clear=True):
                i18n.set_language(None)
                self.assertEqual(engine.load()['language'], 'en')
                self.assertEqual(i18n.current(), 'en')

    def test_english_and_russian_window_labels(self):
        with tempfile.TemporaryDirectory() as d, patch.object(engine, 'DATA', Path(d)), \
             patch.object(main.Window, 'refresh'):
            with patch.dict(os.environ, {'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'en_US.UTF-8'}, clear=True):
                i18n.set_language(None)
                engine.save(dict(engine.DEFAULT, language='en'))
                win = main.Window()
                self.assertEqual([b.text() for b in win.settings_tabs.buttons()],
                                 ['Interface', 'Graphics', 'Environment', 'Compatibility',
                                  'Proxy', 'Logs', 'Diagnostics'])
                self.assertEqual(win.controls['language'].currentData(), 'en')
                self.assertTrue(win.proxy_status.isHidden())
                self.assertEqual(win.proxy_status.text(), '')
                win.close()
            with patch.dict(os.environ, {'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'ru_RU.UTF-8'}, clear=True):
                i18n.set_language(None)
                engine.save(dict(engine.DEFAULT, language='ru'))
                win = main.Window()
                self.assertEqual([b.text() for b in win.settings_tabs.buttons()],
                                 ['Интерфейс', 'Графика', 'Окружение', 'Совместимость',
                                  'Прокси', 'Логи', 'Диагностика'])
                self.assertEqual(win.controls['language'].currentData(), 'ru')
                win.close()

    def test_english_helper_always_returns_english(self):
        i18n.set_language('ru')
        self.assertEqual(i18n.english('Прокси недоступен. Проверь адрес и порт.'),
                         'Proxy is unavailable. Check the address and port.')
        self.assertEqual(i18n.english('Не удалось скачать BYOND 516.1694. Проверь сеть или прокси.'),
                         'Could not download BYOND 516.1694. Check the network or proxy.')


if __name__ == '__main__':
    unittest.main()
