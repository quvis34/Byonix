import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import engine as e
import service
import launch


class ServiceBackend(unittest.TestCase):
    def test_backend_selection(self):
        cases = {
            'auto': ({'systemd': True, 'runit': True, 'openrc': True}, 'systemd'),
            'systemd': ({'systemd': False, 'runit': True, 'openrc': True}, 'none'),
            'runit': ({'systemd': False, 'runit': True, 'openrc': True}, 'runit'),
            'openrc': ({'systemd': False, 'runit': True, 'openrc': True}, 'openrc'),
            'none': ({'systemd': True, 'runit': True, 'openrc': True}, 'none'),
        }
        for configured, (avail, expected) in cases.items():
            with self.subTest(configured=configured), \
                    patch.object(service, 'available', side_effect=lambda kind, a=avail: a.get(kind, kind == 'none')):
                self.assertEqual(service.backend({'init_system': configured}), expected)
        with patch.object(service, 'available', side_effect=lambda kind: kind == 'openrc'):
            self.assertEqual(service.backend({'init_system': 'auto'}), 'openrc')
        with patch.object(service, 'available', side_effect=lambda kind: kind == 'none'):
            self.assertEqual(service.backend({'init_system': 'auto'}), 'none')
        with patch.object(service, 'available', return_value=True):
            self.assertEqual(service.backend({'init_system': 'bad'}), 'systemd')

    def test_systemd_command(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(e, 'runtime_dir', return_value=Path(d)), \
                patch.object(service, 'backend', return_value='systemd'), \
                patch.object(service, '_which', side_effect=lambda name: {
                    'env': '/usr/bin/env', 'systemd-run': '/usr/bin/systemd-run',
                    'systemctl': '/usr/bin/systemctl'}.get(name)), \
                patch.object(service.sp, 'run') as run:
            log = Path(d) / 'game.log'
            service.run('byonix-1-test', ['/bin/echo', 'hello'], cwd='/tmp/work', log=log,
                        properties=['-p', 'CPUWeight=200', '-p', 'MemoryMax=55%'])
            args = run.call_args.args[0]
            self.assertEqual(args[:3], ['/usr/bin/systemd-run', '--user', '--quiet'])
            self.assertIn('--unit=byonix-1-test', args)
            self.assertIn('--working-directory=/tmp/work', args)
            self.assertIn('CPUWeight=200', args)
            self.assertIn('MemoryMax=55%', args)
            self.assertIn('StandardOutput=truncate:' + str(log), args)
            self.assertEqual(args[-4:], ['/usr/bin/env', 'BYONIX_SERVICE_NAME=byonix-1-test', '/bin/echo', 'hello'])
            self.assertTrue(log.exists())
            self.assertEqual(service._read_meta('byonix-1-test'), {'backend': 'systemd'})

    def test_runit_scripts(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(e, 'runtime_dir', return_value=Path(d)), \
                patch.object(service, 'backend', return_value='runit'), \
                patch.object(service, '_which', side_effect=lambda name: {
                    'env': '/usr/bin/env', 'runsv': '/usr/bin/runsv', 'sv': '/usr/bin/sv'}.get(name)), \
                patch.object(service.sp, 'Popen') as popen:
            popen.return_value.pid = 424242
            log = Path(d) / 'game.log'
            service.run('byonix-test-runit', ['/bin/echo', 'hello world'], cwd='/tmp/work', log=log)
            root = Path(d) / 'byonix-services' / 'runit' / 'byonix-test-runit'
            run = (root / 'run').read_text()
            finish = (root / 'finish').read_text()
            self.assertIn('umask 077', run)
            self.assertIn("cd /tmp/work || exit 1", run)
            self.assertIn("BYONIX_SERVICE_NAME=byonix-test-runit /bin/echo 'hello world'", run)
            self.assertIn(str(log), run)
            self.assertIn('touch down', finish)
            self.assertEqual(service._read_meta('byonix-test-runit'),
                             {'backend': 'runit', 'supervisor': 424242})
            self.assertTrue((root / 'run').stat().st_mode & 0o100)

    def test_openrc_command(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(e, 'runtime_dir', return_value=Path(d)), \
                patch.object(service, 'backend', return_value='openrc'), \
                patch.object(service, '_which', side_effect=lambda name: {
                    'env': '/usr/bin/env', 'supervise-daemon': '/sbin/supervise-daemon'}.get(name)), \
                patch.object(service.sp, 'run') as run:
            log = Path(d) / 'game.log'
            service.run('byonix-test-openrc', ['/bin/echo', 'hello'], cwd='/tmp/work', log=log)
            args = run.call_args.args[0]
            self.assertEqual(args[:3], ['/sbin/supervise-daemon', '-s', '-p'])
            self.assertIn('-1', args)
            self.assertIn('-2', args)
            self.assertIn('--', args)
            self.assertEqual(args[args.index('--') + 1:],
                             ['/usr/bin/env', 'BYONIX_SERVICE_NAME=byonix-test-openrc', '/bin/echo', 'hello'])
            self.assertEqual(service._read_meta('byonix-test-openrc')['backend'], 'openrc')

    def test_generic_lifecycle(self):
        with tempfile.TemporaryDirectory() as d, \
                patch.object(e, 'runtime_dir', return_value=Path(d)), \
                patch.object(service, '_alive_systemd', return_value=False):
            conf = {'init_system': 'none'}
            with patch.object(service.engine, 'load', return_value=conf):
                self.assertEqual(service.backend(), 'none')
                log = Path(d) / 'test.log'
                service.run('byonix-test-none', [sys.executable, '-c', 'import time; time.sleep(30)'], log=log)
                try:
                    time.sleep(.2)
                    self.assertTrue(service.alive('byonix-test-none'))
                    pids = service._marked_pids('byonix-test-none')
                    self.assertTrue(pids)
                    self.assertTrue(all(service.owns('byonix-test-none', pid) for pid in pids))
                finally:
                    service.stop('byonix-test-none')
                self.assertFalse(service.alive('byonix-test-none'))
                self.assertEqual(service._marked_pids('byonix-test-none'), [])

    def test_stop_game_and_services(self):
        calls = []
        def running(mode, all_clients=False):
            if not calls:
                calls.append(True)
                return 1
            return 0
        with patch.object(launch.e, 'running', side_effect=running), \
                patch.object(launch.service, 'active_names', return_value=['byonix-1-123']) as names, \
                patch.object(launch.service, 'stop') as stop, \
                patch.object(launch.e, 'wine_bins', return_value={'server': Path('/bin/true'), 'wine': Path('/bin/true')}), \
                patch.object(launch.sp, 'run') as run:
            self.assertEqual(launch.stop(), 'BYOND закрыт')
            names.assert_called_once_with(('byonix-1-', 'byonix-2-'))
            stop.assert_called_once_with('byonix-1-123')
            self.assertEqual(run.call_args.args[0][-1], '-k')

    def test_stop_any_mode_stops_shared_prefix(self):
        with patch.object(launch.e, 'running', return_value=0), \
                patch.object(launch.service, 'active_names', return_value=[]) as names, \
                patch.object(launch.e, 'wine_bins', return_value={'server': Path('/bin/true'), 'wine': Path('/bin/true')}), \
                patch.object(launch.sp, 'run') as run:
            self.assertEqual(launch.stop(2), 'BYOND уже закрыт')
            names.assert_called_once_with(('byonix-1-', 'byonix-2-'))
            self.assertEqual(run.call_count, 1)

    def test_local_service_controls(self):
        with patch.object(launch.e, 'LOCAL_UNIT', 'ss13.service'), \
                patch.object(launch.service, 'backend', return_value='systemd'), \
                patch.object(launch.service, 'external', return_value=True) as external, \
                patch.object(launch.service, 'external_state', return_value='active'):
            self.assertTrue(launch.local_status()['active'])
            result = launch.local_action('restart')
            external.assert_called_with('ss13.service', 'restart')
            self.assertTrue(result['active'])
        with patch.object(launch.e, 'LOCAL_UNIT', ''):
            self.assertFalse(launch.local_status()['configured'])
            self.assertRaises(RuntimeError, launch.local_action, 'start')


class ServiceUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main
        cls.app = main.QApplication.instance() or main.QApplication([])
        cls.main = main

    def test_compatibility_order_and_option(self):
        main = self.main
        with tempfile.TemporaryDirectory() as d, \
                patch.object(e, 'DATA', Path(d)), \
                patch.object(e, 'BYOND', Path(d) / 'byond'), \
                patch.object(e, 'running', return_value=0), \
                patch.object(e, 'check_reg', return_value=False), \
                patch.object(e, 'LAYOUT', {}), \
                patch.object(e, 'PREFIX', None), \
                patch.object(main.Window, 'refresh'):
            import connection
            connection.save('127.0.0.1:1080')
            window = main.Window()
            self.addCleanup(window.close)
            self.assertEqual(window.conf['init_system'], 'auto')
            order = [key for key in window.controls
                     if key in ('panels', 'guard', 'init_system', 'legacy_theme')]
            self.assertEqual(order, ['init_system', 'panels', 'guard', 'legacy_theme'])
            combo = window.controls['init_system']
            combo.setCurrentIndex(combo.findData('none'))
            self.assertEqual(e.load()['init_system'], 'none')
            combo.setCurrentIndex(combo.findData('runit'))
            self.assertEqual(e.load()['init_system'], 'runit')
            self.assertFalse(hasattr(window, 'network_title'))
            self.assertEqual(window.proxy_status.text(), '')
            self.assertTrue(window.proxy_status.isHidden())
            self.assertFalse(hasattr(window, 'proxy_note'))


if __name__ == '__main__':
    unittest.main()
