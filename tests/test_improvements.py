import hashlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import connection
import engine as e
import launch
import main


class Improvements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def test_binary_unpacks_verified_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            downloads = root / 'downloads'
            downloads.mkdir()
            archive = downloads / connection.SING_ARCHIVE
            with tarfile.open(archive, 'w:gz') as bundle:
                payload = b'#!/bin/sh\necho test\n'
                info = tarfile.TarInfo('sing-box-1.14.9-linux-amd64/sing-box')
                info.size = len(payload)
                info.mode = 0o755
                bundle.addfile(info, io.BytesIO(payload))
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            with patch.object(e, 'DATA', root), patch.object(e, 'BASE', root), \
                 patch.object(connection, 'SING_SHA256', digest), \
                 patch.object(connection.shutil, 'which', return_value=None):
                target = Path(connection.binary())
                self.assertEqual(target, root / 'bin/sing-box')
                self.assertEqual(target.read_bytes(), payload)
                self.assertTrue(os.access(target, os.X_OK))
                target.unlink()
                archive.write_bytes(b'broken')
                with self.assertRaises(RuntimeError):
                    connection.binary()
                self.assertFalse(target.exists())

    def test_settings_remember_last_subtab(self):
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
             patch.object(main.Window, 'refresh'):
            e.save(dict(e.DEFAULT, settings_tab=7))
            window = main.Window()
            self.addCleanup(window.close)
            window.tabs.button(1).click()
            self.assertEqual(window.pages.currentIndex(), 7)
            self.assertTrue(window.settings_tabs.button(2).isChecked())
            window.settings_tabs.button(4).click()
            self.assertEqual(e.load()['settings_tab'], 4)
            window.close()
            second = main.Window()
            self.addCleanup(second.close)
            second.tabs.button(1).click()
            self.assertEqual(second.pages.currentIndex(), 4)
            self.assertTrue(second.settings_tabs.button(4).isChecked())

    def test_settings_descriptions_proxy_actions_and_server_clear(self):
        import hub
        from PyQt6.QtWidgets import QLabel, QSpacerItem
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
             patch.object(e, 'BYOND', Path(d) / 'byond'), \
             patch.object(e, 'running', return_value=0), \
             patch.object(e, 'check_reg', return_value=False), \
             patch.object(e, 'LAYOUT', {}), \
             patch.object(e, 'PREFIX', None), \
             patch.object(main.Window, 'refresh'):
            import connection
            connection.save('127.0.0.1:1080')
            hub.save('stations.json', {'timestamp': 1, 'rows': {'byond://127.0.0.1:1234': {'name': 'One'}}})
            hub.save('favorites.json', {'byond://127.0.0.1:1234': 'One'})
            hub.save('pings.json', {'timestamp': 1, 'rows': {}})
            main.i18n.set_language('ru')
            self.addCleanup(main.i18n.set_language, None)
            window = main.Window()
            self.addCleanup(window.close)
            for key in ('init_system', 'panels', 'guard', 'legacy_theme'):
                texts = [label.text() for label in window.controls[key].parentWidget().findChildren(QLabel)]
                descriptions = [text for text in texts if text and text not in ('Служба запуска', 'Стабильное меню', 'Защита памяти', 'Скрипт старых окон')]
                self.assertTrue(descriptions, key)
            page = window.proxy_add.parentWidget()
            layout = page.layout()
            self.assertIsInstance(layout.itemAt(layout.count() - 2).spacerItem(), QSpacerItem)
            actions = layout.itemAt(layout.count() - 1).layout()
            self.assertFalse(hasattr(window, 'proxy_test_note'))
            self.assertFalse(hasattr(window, 'proxy_note'))
            self.assertTrue(hasattr(window, 'proxy_current'))
            self.assertEqual(window.proxy_table.columnCount(), 5)
            self.assertEqual([window.proxy_table.horizontalHeaderItem(i).text() for i in range(5)],
                             ['Профиль', 'Адрес', 'TCP', 'UDP', 'Пинг'])
            self.assertGreaterEqual(actions.count(), 6)
            self.assertEqual(actions.itemAt(0).widget(), window.proxy_add)
            with patch.object(main, 'confirm', return_value=True):
                window.clear_server_cache()
                self.assertFalse((Path(d) / 'stations.json').exists())
                self.assertEqual(window.stations.rows, {})
                self.assertEqual(window.favorites.list.count() if hasattr(window.favorites.list, 'count') else 0, 0)
                window.clear_favorites_list()
                self.assertEqual(hub.favorites(), {})

    def test_diagnostics_english_and_fallback(self):
        info = launch._english_status({
            'checks': {},
            'diagnostics': [{'label': 'Графика', 'status': 'ok', 'detail': 'Прямое подключение.'}],
        })
        self.assertEqual(info['diagnostics'][0]['label'], 'Graphics')
        self.assertEqual(info['diagnostics'][0]['detail'], 'Direct connection.')
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
             patch.object(main.Window, 'refresh'):
            window = main.Window()
            self.addCleanup(window.close)
            window.last = dict(mode=1, checks={'A': True, 'B': False}, ping=12)
            items = window._diagnostic_items()
            self.assertEqual([item['status'] for item in items], ['ok', 'error'])
            window.report()
            text = main.QApplication.clipboard().text()
            self.assertIn('Byonix:', text)
            self.assertNotIn('RAM', text)


if __name__ == '__main__':
    unittest.main()
