import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import connection as c
import engine as e
import launch
import main
import network
import wineenv


class ProxyOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(e, 'DATA', Path(self.temp)))
        self.enterContext(patch.object(e, 'BASE', Path(__file__).resolve().parents[1] / 'src'))

    def test_defaults(self):
        for key in ('proxy_launcher', 'proxy_game', 'proxy_byond', 'proxy_block',
                    'proxy_bypass_regions', 'proxy_debug'):
            self.assertIn(key, e.DEFAULT)
        self.assertTrue(e.DEFAULT['proxy_launcher'])
        self.assertTrue(e.DEFAULT['proxy_game'])
        self.assertFalse(e.DEFAULT['proxy_byond'])
        self.assertTrue(e.DEFAULT['proxy_block'])
        self.assertFalse(e.DEFAULT['proxy_bypass_regions'])
        self.assertFalse(e.DEFAULT['proxy_debug'])

    def test_scope_routes(self):
        endpoint = c.save('localhost:9001')
        self.assertEqual(c.route('game'), endpoint)
        e.save(dict(e.DEFAULT, proxy_game=False, proxy_byond=False))
        self.assertEqual(c.route('game'), c.DIRECT)
        self.assertTrue(c.direct_route('game'))
        self.assertEqual(c.route('launcher'), endpoint)
        self.assertEqual(c.active_scopes(), ['лаунчер'])
        e.save(dict(e.DEFAULT, proxy_launcher=False, proxy_game=False, proxy_byond=True))
        self.assertEqual(c.active_scopes(), ['BYOND'])
        e.save(dict(e.DEFAULT, proxy_launcher=False, proxy_game=False, proxy_byond=False))
        self.assertEqual(c.active_scopes(), [])
        e.save(dict(e.DEFAULT, proxy_launcher=False, proxy_game=False,
                    proxy_byond=False, proxy_bypass_regions=True))
        self.assertEqual(c.route('launcher'), endpoint)
        self.assertEqual(c.route('game'), endpoint)
        self.assertEqual(c.route('byond'), endpoint)
        self.assertEqual(c.active_scopes(), ['все маршруты (обход регионов)'])

    def test_download_args(self):
        self.assertEqual(wineenv._download_args(), [])
        e.save(dict(e.DEFAULT, proxy_launcher=False))
        self.assertEqual(wineenv._download_args(), ['--proxy', '', '--noproxy', '*'])
        e.save(dict(e.DEFAULT, proxy_bypass_regions=True))
        with self.assertRaises(RuntimeError):
            wineenv._download_args()
        profile = c.upsert_profile('test', 'localhost', 9001, 'user', 'pass')
        endpoint = c.activate_profile(profile.id)
        with patch.object(c, 'probe', return_value=endpoint):
            args = wineenv._download_args()
        self.assertEqual(args[0], '--proxy')
        self.assertTrue(args[1].startswith('socks5h://user:pass@'))
        self.assertEqual(args[2:], ['--noproxy', ''])
        self.assertEqual(endpoint.address, 'localhost:9001')

    def test_check_proxy_scope(self):
        c.save('localhost:9001')
        with patch.object(c, 'probe') as probe:
            probe.return_value = c.parse('localhost:9001')
            network.check_proxy('game')
            probe.assert_called_once()
        e.save(dict(e.DEFAULT, proxy_game=False))
        with patch.object(c, 'probe') as probe:
            self.assertIsNone(network.check_proxy('game'))
            probe.assert_not_called()

    def test_status_and_blocking(self):
        c.save('localhost:9001')
        with patch.object(e, 'running', return_value=0), \
             patch.object(c, 'probe', side_effect=RuntimeError('offline')), \
             patch.object(c, 'binary', return_value='sing-box'), \
             patch.object(launch, 'tunnel_supported', return_value=True):
            e.save(dict(e.DEFAULT, proxy_block=False))
            info = launch.status(1)
            self.assertFalse(info['checks'][c.LABEL])
            self.assertEqual(info['proxy_error'], 'offline')
            self.assertFalse(info['proxy_blocked'])
            e.save(dict(e.DEFAULT, proxy_block=True))
            self.assertTrue(launch.status(1)['proxy_blocked'])
            e.save(dict(e.DEFAULT, proxy_block=False, proxy_bypass_regions=True))
            self.assertTrue(launch.status(1)['proxy_blocked'])

    def test_tunnel_config(self):
        profile = c.upsert_profile('test', 'localhost', 9001, 'user', 'pass')
        endpoint = c.activate_profile(profile.id)
        normal = c.tunnel_config(endpoint)
        self.assertEqual(normal['outbounds'][0]['username'], 'user')
        self.assertTrue(normal['log']['disabled'])
        debug = c.tunnel_config(endpoint, True)
        self.assertEqual(debug['log']['level'], 'debug')
        self.assertFalse(debug['log']['disabled'])

    def test_dialog_toggles(self):
        changed = []
        dialog = main.ProxyOptionsDialog(on_change=lambda: changed.append(True))
        self.addCleanup(dialog.close)
        self.assertTrue(dialog.boxes['proxy_game'].isChecked())
        dialog.boxes['proxy_game'].setChecked(False)
        self.assertFalse(e.load()['proxy_game'])
        self.assertEqual(len(changed), 1)
        dialog.boxes['proxy_bypass_regions'].setChecked(True)
        self.assertFalse(dialog.boxes['proxy_game'].isEnabled())
        self.assertTrue(e.load()['proxy_bypass_regions'])

    def test_pager_shows_existing_window(self):
        with patch.object(e, 'load', return_value=dict(e.DEFAULT)), \
             patch.object(e, 'running', side_effect=lambda mode, all_clients=False: 123 if mode == 1 else 0), \
             patch.object(launch.session, 'show_pager', return_value=True) as show, \
             patch.object(launch, '_pager_prepare') as prepare:
            self.assertIn('уже открыт', launch.pager())
            show.assert_called_once_with(1)
            prepare.assert_not_called()

    def test_pager_launches_when_not_running(self):
        with patch.object(e, 'load', return_value=dict(e.DEFAULT)), \
             patch.object(e, 'running', return_value=0), \
             patch.object(launch, '_pager_prepare') as prepare, \
             patch.object(launch, '_pager_proxied', return_value='BYOND открыт') as proxied:
            self.assertIn('открыт', launch.pager())
            prepare.assert_called_once()
            proxied.assert_called_once()

    def test_pager_inside_env(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                launch.pager_inside()
        with patch.dict(os.environ, {'BYONIX_BYOND_INSIDE': '1'}), \
             patch.object(launch, '_pager_launch', return_value=0) as run:
            self.assertIn('закрыт', launch.pager_inside())
            run.assert_called_once()
