import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import engine as e
import main
import shortcuts

REPO = Path(__file__).resolve().parents[1]


class Shortcuts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data_home = self.root / 'data'
        self.data = self.data_home / 'byonix'
        self.data.mkdir(parents=True)
        self.base = self.root / 'App With Space'
        self.base.mkdir()
        (self.base / 'main.py').write_text('')
        (self.base / 'launch.py').write_text('')
        assets = self.base / 'assets'
        assets.mkdir()
        for name in ('byonix_icon.png', 'byond_icon.png'):
            shutil.copyfile(REPO / 'assets' / name, assets / name)
        self.desktop = self.root / 'Desktop'
        self.desktop.mkdir()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.enterContext(patch.dict(os.environ, {'HOME': str(self.home)}))
        self.enterContext(patch.object(e, 'DATA', self.data))
        self.enterContext(patch.object(e, 'BASE', self.base))
        self.enterContext(patch.object(shortcuts, 'desktop_dir', return_value=self.desktop))
        self.enterContext(patch.object(shortcuts, 'refresh_menu', return_value=None))

    def test_byonix_desktop_shortcut(self):
        path = self.desktop / 'byonix.desktop'
        shortcuts.set_shortcut('byonix', 'desktop', True)
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o755)
        text = path.read_text()
        self.assertIn('Name=Byonix\n', text)
        self.assertEqual(text.count('Name=Byonix\n'), 1)
        self.assertNotIn('GenericName', text)
        self.assertNotIn('Comment', text)
        self.assertNotIn('Keywords', text)
        self.assertNotIn('SS13', text)
        self.assertIn('Icon=byonix\n', text)
        self.assertIn('MimeType=x-scheme-handler/byond;\n', text)
        self.assertIn(f'-B "{self.base / "main.py"}" %u\n', text)
        icon = self.data_home / 'icons/hicolor/48x48/apps/byonix.png'
        self.assertEqual(icon.read_bytes(), (self.base / 'assets/byonix_icon.png').read_bytes())
        shortcuts.set_shortcut('byonix', 'desktop', False)
        self.assertFalse(path.exists())

    def test_byonix_menu_shortcut(self):
        path = self.data_home / 'applications/byonix.desktop'
        shortcuts.set_shortcut('byonix', 'menu', True)
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
        self.assertTrue(shortcuts.enabled('byonix', 'menu'))
        shortcuts.set_shortcut('byonix', 'menu', False)
        self.assertFalse(path.exists())
        self.assertFalse(shortcuts.enabled('byonix', 'menu'))

    def test_appimage_shortcuts(self):
        first = self.root / 'Apps/Byonix One.AppImage'
        second = self.root / 'Apps/Byonix Two.AppImage'
        with patch.dict(os.environ, {'BYONIX_APPIMAGE': str(first)}):
            self.assertEqual(shortcuts.appimage(), first)
            byonix = shortcuts.entry_text('byonix')
            self.assertIn(f'Exec="{first}" %u\n', byonix)
            self.assertIn('Exec="' + str(first) + '" --byond\n', shortcuts.entry_text('byond'))
            self.assertFalse(shortcuts.sync_appimage(create=False))
            self.assertFalse(shortcuts.enabled('byonix', 'menu'))
            self.assertTrue(shortcuts.sync_appimage(create=True))
            path = self.data_home / 'applications/byonix.desktop'
            self.assertIn(str(first), path.read_text())
            wrapper = self.home / '.local/bin/byonix'
            self.assertIn(str(first), wrapper.read_text())
            self.assertEqual(wrapper.stat().st_mode & 0o777, 0o755)
        with patch.dict(os.environ, {'BYONIX_APPIMAGE': str(second)}):
            self.assertTrue(shortcuts.sync_appimage(create=False))
            self.assertIn(str(second), path.read_text())
            self.assertIn(str(second), wrapper.read_text())
            path.unlink()
            self.assertFalse(shortcuts.sync_appimage(create=False))
            self.assertFalse(path.exists())
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(shortcuts.appimage())
            self.assertFalse(shortcuts.sync_appimage(create=True))

    def test_appimage_does_not_replace_regular_shortcuts(self):
        shortcuts.set_shortcut('byonix', 'menu', True)
        wrapper = self.home / '.local/bin/byonix'
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text('#!/bin/sh\nexec /usr/bin/python3 -B "/app/main.py" "$@"\n')
        menu = self.data_home / 'applications/byonix.desktop'
        before_menu = menu.read_text()
        before_wrapper = wrapper.read_text()
        portable = self.root / 'Apps/Byonix.AppImage'
        with patch.dict(os.environ, {'BYONIX_APPIMAGE': str(portable)}):
            self.assertFalse(shortcuts.sync_appimage(create=True))
        self.assertEqual(menu.read_text(), before_menu)
        self.assertEqual(wrapper.read_text(), before_wrapper)

    def test_appimage_original_exec_is_not_rewritten_in_installed_metadata(self):
        source = (REPO / 'assets/byonix.desktop').read_text()
        self.assertIn('Exec=byonix %u\n', source)
        self.assertNotIn('Comment', source)
        self.assertNotIn('GenericName', source)
        self.assertNotIn('Keywords', source)
        metadata = (REPO / 'assets/byonix.appdata.xml').read_text()
        self.assertIn('<id>io.github.quvis34.Byonix</id>', metadata)
        self.assertIn('<url type="homepage">https://github.com/quvis34/byonix</url>', metadata)
        self.assertIn('<description>', metadata)
        self.assertNotIn('Space Station 13', metadata)
        self.assertNotIn('BYOND', metadata)
        self.assertTrue((REPO / 'assets/byonix.appdata.xml').is_file())

    def test_byond_shortcut(self):
        path = self.desktop / 'byond.desktop'
        shortcuts.set_shortcut('byond', 'desktop', True)
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o755)
        text = path.read_text()
        self.assertIn('Name=BYOND\n', text)
        self.assertIn('Icon=byond\n', text)
        self.assertNotIn('MimeType=', text)
        self.assertIn('Exec=env BYONIX_AUTO_PROVISION=1 ', text)
        self.assertIn(f'-B "{self.base / "launch.py"}" pager\n', text)
        icon = self.data_home / 'icons/hicolor/48x48/apps/byond.png'
        self.assertEqual(icon.read_bytes(), (self.base / 'assets/byond_icon.png').read_bytes())
        shortcuts.set_shortcut('byond', 'desktop', False)
        self.assertFalse(path.exists())

    def test_window_branding_and_toggles(self):
        self.app = main.QApplication.instance() or main.QApplication([])
        with patch.object(e, 'BASE', REPO / 'src'), patch.object(main.Window, 'refresh'):
            window = main.Window()
            self.addCleanup(window.close)
            self.assertEqual(window.windowTitle(), f'Byonix {e.VERSION}')
            byonix = window.shortcut_controls[('byonix', 'desktop')]
            byond = window.shortcut_controls[('byond', 'menu')]
            self.assertFalse(byonix.isChecked())
            self.assertFalse(byond.isChecked())
            byonix.setChecked(True)
            self.assertTrue((self.desktop / 'byonix.desktop').is_file())
            self.assertIn('Byonix', window.shortcut_note.text())
            byonix.setChecked(False)
            self.assertFalse((self.desktop / 'byonix.desktop').exists())
            byond.setChecked(True)
            self.assertTrue((self.data_home / 'applications/byond.desktop').is_file())
            self.assertIn('BYOND', window.shortcut_note.text())
            byond.setChecked(False)
            self.assertFalse((self.data_home / 'applications/byond.desktop').exists())


if __name__ == '__main__':
    unittest.main()
