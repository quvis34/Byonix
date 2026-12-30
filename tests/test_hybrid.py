import json
import socket
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
import main, hub, session, launch, connection
import engine as e

URL = 'byond://station.example:1234'
ENTRY = dict(address=URL, online=True, players=3, name='Luna', topic_status=dict(map_name='Sigma'))


class Hybrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(e, 'DATA', Path(self.temp)))

    def test_filter(self):
        accepted = {
            'byond://localhost:3': 'byond://localhost:3',
            '127.0.0.1:8080': 'byond://127.0.0.1:8080',
            '26.4.2.1:33': 'byond://26.4.2.1:33',
            '10.0.0.1:404': 'byond://10.0.0.1:404',
            'byond://[::1]:1337': 'byond://[::1]:1337',
        }
        for url, expected in accepted.items():
            self.assertEqual(hub.address(url), expected)
        for url in [URL + '?x', URL + ';x', 'https://google.com', '999.1.1.1:33',
                    'localhost:0', 'localhost:65536', 'bad..host:3', None, 1]:
            self.assertFalse(hub.address(url))
        data = hub.parse([None, dict(ENTRY, online=False, address='offline.example:1234'),
                          dict(ENTRY, name='Hi\u202e\nTest', players=-2), ENTRY])
        self.assertEqual(data, {URL: dict(name='Hi Test', map='Sigma', players=None)})

    def test_catalog_details(self):
        rich = dict(ENTRY, max_players='32', ping=18.6, round_id=42, mode='Secret',
                    description='<b>html</b>', status='<span>html</span>', world_id=55,
                    topic_status=dict(map_name='Sigma', gamestate='Игра', server_note='ok',
                                      round_duration=3661, popcap=90, admins=2,
                                      api_key='hide', secret_token='hide'))
        row = hub.parse([rich])[URL]
        self.assertNotIn('max_players', row)
        self.assertEqual(row['ping'], 19)
        self.assertEqual(row['round_id'], '42')
        self.assertEqual(row['mode'], 'Secret')
        self.assertEqual(row['round_time'], '3661')
        self.assertEqual(row['game_state'], 'Игра')
        self.assertEqual(row['extra'], {'server_note': 'ok'})
        hub.save('stations.json', dict(timestamp=int(time.time()), rows={URL: row}))
        self.assertEqual(hub.cached()[0][URL], row)

    def test_favorite_metadata_survives_catalog_changes(self):
        outside = 'byond://outside.example:4321'
        hub.save('stations.json', dict(timestamp=100, rows={URL: {'name': 'Luna', 'players': 1}}))
        hub.save('favorites.json', {URL: 'Luna', outside: 'Outside'})
        hub.remember_favorite(outside, {'name': 'Outside', 'map': 'Box', 'players': 7})
        rows = hub.cached()[0]
        self.assertEqual(rows[outside], {'name': 'Outside', 'map': 'Box', 'players': 7})
        hub.remember_favorite(URL, {'name': 'Luna', 'map': 'Old', 'players': 1})
        hub.save('stations.json', dict(timestamp=101, rows={URL: {'name': 'Luna', 'map': 'New', 'players': 9}}))
        rows = hub.cached()[0]
        self.assertEqual(rows[URL]['map'], 'New')
        self.assertEqual(rows[URL]['players'], 9)
        self.assertEqual(rows[outside]['players'], 7)
        hub.forget_favorite(outside)
        stars = hub.favorites()
        stars.pop(outside)
        hub.save('favorites.json', stars)
        self.assertNotIn(outside, hub.cached()[0])

    def test_measured_ping_is_cached_for_same_catalog(self):
        hub.save('stations.json', dict(timestamp=100, rows={URL: {'name': 'Luna', 'map': 'Sigma'}}))
        hub.save('pings.json', dict(timestamp=100, rows={URL: 37}))
        self.assertEqual(hub.cached()[0][URL]['ping'], 37)
        hub.save('stations.json', dict(timestamp=101, rows={URL: {'name': 'Luna', 'map': 'Sigma'}}))
        self.assertNotIn('ping', hub.cached()[0][URL])

    def test_manual_tcp_ping(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(('127.0.0.1', 0))
        listener.listen(8)
        port = listener.getsockname()[1]
        url = f'byond://127.0.0.1:{port}'
        hub.save('stations.json', dict(timestamp=123, rows={url: {'name': 'Local', 'players': 1}}))
        try:
            with patch.object(connection, 'direct_route', return_value=True):
                self.assertEqual(hub.ping_all(), 1)
            rows = hub.cached()[0]
            self.assertIsInstance(rows[url]['ping'], int)
            self.assertGreaterEqual(rows[url]['ping'], 0)
        finally:
            listener.close()

    def test_proxy_ping_does_not_fall_back_to_direct(self):
        hub.save('stations.json', dict(timestamp=123, rows={URL: {'name': 'Luna'}}))
        with patch.object(connection, 'direct_route', return_value=False), \
                patch.object(hub.network, 'check_proxy', side_effect=RuntimeError('proxy down')):
            self.assertRaises(RuntimeError, hub.ping_all)

    def test_ss13_catalog_is_default_and_other_games_can_override(self):
        with patch.object(e, 'LAYOUT', {}), patch.dict(os.environ, {'BYONIX_CATALOG_URL': ''}):
            self.assertEqual(hub.catalog_urls(), [hub.DEFAULT_ENDPOINT])
        layout = {'catalog_url': 'https://example.org/servers.json'}
        with patch.object(e, 'LAYOUT', layout), patch.dict(os.environ, {'BYONIX_CATALOG_URL': ''}):
            self.assertEqual(hub.catalog_urls(), ['https://example.org/servers.json'])
        layout = {'catalog_urls': ['https://example.org/a.json', 'https://example.org/b.json']}
        with patch.object(e, 'LAYOUT', layout), patch.dict(os.environ, {'BYONIX_CATALOG_URL': ''}):
            self.assertEqual(hub.catalog_urls(), layout['catalog_urls'])

    def test_direct_listing(self):
        connection.save_direct()
        with patch.object(hub.network,'check_proxy') as check, patch.object(sp,'run') as run:
            run.return_value.stdout=json.dumps([ENTRY]).encode()
            self.assertEqual(hub.update(),1)
            check.assert_not_called()
            argv=run.call_args.args[0]
            self.assertEqual(argv[argv.index('--proxy')+1],'')
            self.assertEqual(argv[argv.index('--noproxy')+1],'*')
            self.assertEqual(run.call_args.kwargs['env'],{'PATH':os.defpath})

    def test_proxy_only(self):
        with patch.object(hub.network, 'check_proxy', side_effect=RuntimeError), patch.object(sp, 'run') as run:
            self.assertRaises(RuntimeError, hub.update)
            run.assert_not_called()
        with patch.object(hub.network, 'check_proxy',return_value=connection.parse('127.0.0.1:17891')), patch.object(sp, 'run') as run:
            run.return_value.stdout = json.dumps([ENTRY]).encode()
            self.assertEqual(hub.update(), 1)
            argv = run.call_args.args[0]
            self.assertEqual(argv[1], '-q')
            self.assertEqual(argv[argv.index('--proxy') + 1], 'socks5h://127.0.0.1:17891')
            self.assertEqual(argv[argv.index('--noproxy') + 1], '')
            self.assertNotIn('-L', argv)
            run.return_value.stdout = b'[]'
            self.assertRaises(ValueError, hub.update)
            self.assertIn(URL, hub.cached()[0])

    def test_ui(self):
        hub.save('stations.json', dict(timestamp=int(time.time()), rows=hub.parse([ENTRY])))
        with patch.object(main.Window, 'refresh'), patch.object(main.Window, 'launch') as launch_game:
            win = main.Window()
            self.addCleanup(win.close)
            win.switch(3)
            browser = win.stations
            browser.query.setText('sigma')
            self.assertEqual(browser.selected(), URL)
            browser.favorite.click()
            browser.only.click()
            self.assertEqual(hub.favorites(), {URL:'Luna'})
            win.start.click()
            self.assertEqual(win.pages.currentIndex(), 0)
            self.assertEqual(win.banner.url.text(), URL)
            win.accept_url('byond://127.0.0.1:1')
            self.assertEqual(win.banner.url.text(), 'byond://127.0.0.1:1')
            win.accept_url('https://google.com')
            self.assertEqual(win.banner.url.text(), 'byond://127.0.0.1:1')
            win.accept_url(URL)
            win.banner.star.click()
            self.assertEqual(hub.favorites(), {})
            launch_game.assert_not_called()

    def test_game_already_open(self):
        with patch.object(main.Window, 'refresh'), patch.object(session,'focus',return_value=True) as focus:
            w = main.Window()
            self.addCleanup(w.close)
            w.last = dict(mode=1, game=100, checks={})
            w.accept_url(URL)
            with patch.object(main,'QProcess') as proc:
                w.launch()
                focus.assert_called_once_with(1)
                proc.assert_not_called()

    def test_tunnel(self):
        net = Path(self.temp)/'net'
        net.mkdir()
        (net/'dev').write_text('lo: ...\n ss13tun: ...\n')
        (net/'route').write_text('Iface Destination\nss13tun 00000000\n')
        self.assertTrue(session.isolated(net.parent))
        (net/'dev').write_text('lo: ...\n ss13tun: ...\n eth0: ...\n')
        self.assertFalse(session.isolated(net.parent))
        with patch.object(e, 'running', return_value=13), patch.object(session, 'inspect') as inspect:
            inspect.return_value = {'tunnel': False}
            self.assertRaises(RuntimeError,launch.await_online)
            inspect.return_value = {'tunnel': True}
            self.assertIn('ss13tun', launch.await_online())
            self.assertIn('Пока', launch.await_online(0))

    def test_display_wakes_up(self):
        off=b'Screen 0: minimum 16 x 16, current 0 x 0, maximum 32767 x 32767\n'
        on=off.replace(b'current 0 x 0',b'current 1920 x 1080')
        with patch.object(launch.sp,'check_output',side_effect=[off,off,on]),patch.object(launch.time,'sleep') as sleep:
            launch.wait_for_display()
            self.assertEqual(sleep.call_count,2)
        with patch.object(launch.sp,'check_output',return_value=off),patch.object(launch.time,'sleep'):
            self.assertRaisesRegex(RuntimeError,'0×0',launch.wait_for_display)

    def test_optional_display_probe(self):
        with patch.object(launch.sp,'check_output',side_effect=FileNotFoundError),patch.object(launch.time,'sleep') as sleep:
            launch.wait_for_display()
            sleep.assert_not_called()

    def test_meter(self):
        log = Path(self.temp)/'sample.log'
        log.write_bytes(b'Byonix cache uploaded=15 pixels=100\nByonix shm 1252x988 in 10000ms: copy=555 gdi=0 hidden=0\n')
        self.assertEqual(session.frames(log), dict(fps=55.5, size='1252 × 988', reuse=85.0))

    def test_forward(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            env = dict(os.environ, HOME=tmp, XDG_RUNTIME_DIR=tmp, XDG_DATA_HOME=tmp)
            cmd = [sys.executable, '-B', str(e.BASE/'main.py')]
            with sp.Popen(cmd, env=env) as first:
                try:
                    settings = Path(tmp)/'byonix/settings.json'
                    for _ in range(100):
                        if settings.exists() or first.poll() is not None:
                            break
                        time.sleep(.04)
                    self.assertTrue(settings.exists())
                    sp.run([*cmd, URL], env=env, check=True, timeout=4)
                    for _ in range(100):
                        if json.loads(settings.read_text())['address'] == URL:
                            break
                        time.sleep(.02)
                    self.assertEqual(json.loads(settings.read_text())['address'], URL)
                    self.assertIsNone(first.poll())
                finally:
                    first.terminate()
                    first.wait(timeout=3)
