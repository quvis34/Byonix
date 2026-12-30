import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import engine as e
import main
import wineenv


class Accounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def test_auto_login_registry(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'user.reg'
            path.write_text('WINE REGISTRY Version 2\n\n[Software\\\\Dantom\\\\BYOND] 1\n'
                            '"key-style"="v2"\n\n[Other] 2\n')
            wineenv._set_reg_values(path, {'auto-login': 'on', 'guest-login': 'off'})
            text = path.read_text()
            self.assertIn('"auto-login"="on"', text)
            self.assertIn('"guest-login"="off"', text)
            self.assertIn('\n\n[Other]', text)

    def test_auto_login_enables_pager_config(self):
        with tempfile.TemporaryDirectory() as d:
            prefix = Path(d)
            (prefix / 'user.reg').write_text('WINE REGISTRY Version 2\n\n'
                                             '[Software\\\\Dantom\\\\BYOND] 1\n')
            base = prefix / 'drive_c/users/user/Documents/BYOND'
            (base / 'cfg').mkdir(parents=True)
            (base / 'key.txt').write_text('BEGIN KEY Tester\nabc\nEND KEY\n')
            pager = base / 'cfg/pager.txt'
            pager.write_bytes(b'hub-unreachable 0\r\nauto-login off\r\nrecent-url x\r\n')
            with patch.object(e, 'PREFIX', prefix):
                self.assertTrue(wineenv.ensure_auto_login(1))
                self.assertIn(b'auto-login on\r\n', pager.read_bytes())
                self.assertIn(b'recent-url x\r\n', pager.read_bytes())
                self.assertFalse(wineenv.ensure_auto_login(1))
                pager.unlink()
                self.assertTrue(wineenv.ensure_auto_login(1))
                self.assertEqual(pager.read_bytes(), b'auto-login on\r\n')
                self.assertFalse(wineenv.ensure_auto_login(1))

    def test_account_detection_and_guest_launch(self):
        with tempfile.TemporaryDirectory() as d:
            prefix = Path(d)
            keys = prefix / 'drive_c/users/user/Documents/BYOND/key.txt'
            keys.parent.mkdir(parents=True)
            keys.write_text('BEGIN KEY Guest\nabc\nEND KEY\n')
            with patch.object(e, 'PREFIX', prefix), patch.object(wineenv, 'has_account', return_value=False), \
                    patch.object(e, 'webview', return_value=True), patch.object(e, 'running', side_effect=[0, 5]), \
                    patch.object(e.sp, 'run') as server, patch.object(e.sp, 'Popen') as spawn:
                server.return_value.returncode = 0
                e.begin(1, 'byond://station.example:1234', dict(BYONIX_ONLINE_VIEW='webview2'))
                self.assertEqual(spawn.call_args_list[0].args[0][1:4],
                                 ['byond.exe', '-guest', 'byond://station.example:1234'])

    def test_account_name_from_registry(self):
        with tempfile.TemporaryDirectory() as d:
            prefix = Path(d)
            (prefix / 'user.reg').write_text(
                'WINE REGISTRY Version 2\n\n[Software\\\\Dantom\\\\BYOND] 1\n'
                '"key-info"="CleanerBot\\n***********\\nGuest"\n')
            with patch.object(e, 'PREFIX', prefix):
                self.assertEqual(wineenv.account_name(), 'CleanerBot')
            (prefix / 'user.reg').write_text(
                'WINE REGISTRY Version 2\n\n[Software\\\\Dantom\\\\BYOND] 1\n'
                '"key-info"="Guest\\n***"\n')
            with patch.object(e, 'PREFIX', prefix):
                self.assertEqual(wineenv.account_name(), '')

    def test_header_controls_compact(self):
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
                patch.object(main.Window, 'refresh'), \
                patch.object(wineenv, 'account_name', return_value='CleanerBot'):
            e.save(dict(e.DEFAULT))
            win = main.Window()
            self.addCleanup(win.close)
            win.show()
            self.app.processEvents()
            accounts = win.byond_accounts.geometry()
            self.assertFalse(hasattr(win, 'catalog'))
            self.assertFalse(hasattr(win, 'github'))
            self.assertGreaterEqual(accounts.height(), 28)
            self.assertGreaterEqual(win.stop_byond.height(), 28)
            self.assertEqual(win.byond_accounts.text(), 'CleanerBot (BYOND)')
            self.assertEqual(win.stop_byond.text(), 'Close BYOND')

    def test_server_settings_controls(self):
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
                patch.object(main.Window, 'refresh'), \
                patch.object(wineenv, 'account_name', return_value=''):
            e.save(dict(e.DEFAULT))
            win = main.Window()
            self.addCleanup(win.close)
            win.show()
            self.app.processEvents()
            self.assertIn(('columns', 'round_time'), win.server_controls)
            self.assertIn(('columns', 'mode'), win.server_controls)
            self.assertIn(('details', 'extra'), win.server_controls)
            self.assertTrue(win.server_controls[('columns', 'round_time')].isChecked())
            self.assertTrue(win.server_controls[('columns', 'mode')].isChecked())
            self.assertFalse(win.server_controls[('details', 'extra')].isChecked())
            self.assertEqual(e.load()['server_order'], list(e.SERVER_ORDER))
            win.server_controls[('columns', 'round_time')].setChecked(False)
            win.server_controls[('details', 'extra')].setChecked(True)
            saved = e.load()
            self.assertFalse(saved['server_columns']['round_time'])
            self.assertTrue(saved['server_details']['extra'])
            headers = [w.text() for w in win.stations.list.header.findChildren(main.QLabel)
                       if w.objectName() == 'columnHeader']
            self.assertNotIn('Round time', headers)
            win.order_controls['mode'][1].click()
            self.app.processEvents()
            saved = e.load()
            self.assertEqual(saved['server_order'][:3], ['server', 'map', 'mode'])
            headers = [w.text() for w in win.stations.list.header.findChildren(main.QLabel)
                       if w.objectName() == 'columnHeader']
            self.assertEqual(headers, ['Server', 'Map', 'Mode', 'Ping', 'Players', ''])

    def test_home_controls(self):
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
                patch.object(main.Window, 'refresh'), \
                patch.object(wineenv, 'account_name', return_value=''):
            e.save(dict(e.DEFAULT, autostart_byond=True))
            win = main.Window()
            self.addCleanup(win.close)
            self.assertFalse(hasattr(win, 'local_btn'))
            self.assertFalse(hasattr(win, 'home_columns'))
            self.assertFalse(hasattr(win.stations, 'columns_button'))
            self.assertFalse(hasattr(main, 'ServerColumnsDialog'))
            self.assertEqual(win.home_add.text(), 'Add by IP')
            self.assertEqual(win.byond_accounts.text(), 'BYOND accounts')
            self.assertEqual(win.stop_byond.text(), 'Close BYOND')
            self.assertFalse(hasattr(win.banner, 'pager'))
            self.assertFalse(any(isinstance(w, main.AngleButton) and w.isWindow()
                                 for w in main.QApplication.allWidgets()))
            self.assertTrue(win.controls['autostart_byond'].isChecked())
            emitted = []
            win.favorites.add_requested.disconnect()
            win.favorites.add_requested.connect(lambda: emitted.append(True))
            win.favorites.add.click()
            self.assertEqual(emitted, [True])


if __name__ == '__main__':
    unittest.main()
