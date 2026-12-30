import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PyQt6.QtCore import Qt, QProcess
from PyQt6.QtTest import QTest
import engine as e
import hub
import main
import stations as stations_module
from stations import Favorites, Stations


FIRST = 'byond://first.example:1111'
SECOND = 'byond://second.example:2222'


class StationProcessSessions(unittest.TestCase):
    def test_old_qt_without_unix_process_flags(self):
        class OldQProcess:
            pass

        class Process:
            def setUnixProcessParameters(self, *_):
                raise AssertionError('must not be called without flags')

        proc = Process()
        with patch.object(stations_module, 'QProcess', OldQProcess):
            self.assertFalse(stations_module._start_new_session(proc))
        self.assertFalse(getattr(proc, '_byonix_new_session', False))

    def test_new_qt_marks_created_session(self):
        class Process:
            def setUnixProcessParameters(self, value):
                self.value = value

        flag = object()
        fake = type('Qt', (), {'UnixProcessFlag': type('Flags', (), {'CreateNewSession': flag})})
        proc = Process()
        with patch.object(stations_module, 'QProcess', fake):
            self.assertTrue(stations_module._start_new_session(proc))
        self.assertIs(proc.value, flag)
        self.assertTrue(proc._byonix_new_session)


class ServerMenus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.QApplication.instance() or main.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name) / 'data'
        self.data.mkdir()
        patcher = patch.object(e, 'DATA', self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        hub.save('stations.json', {
            'timestamp': 1,
            'rows': {
                FIRST: {'name': 'First', 'map': 'Box', 'players': 10,
                        'max_players': 24, 'ping': 42, 'mode': 'Secret',
                        'round_time': '3661', 'extra': {'website': 'example.org'}},
                SECOND: {'name': 'Second', 'map': 'Meta', 'players': 5},
            },
        })

    def test_single_refresh_button_runs_ping_after_fetch(self):
        class FakeProcess:
            def __init__(self):
                self.started = []

            def setUnixProcessParameters(self, *_):
                pass

            def state(self):
                return QProcess.ProcessState.NotRunning

            def start(self, *args):
                self.started.append(args)

            def readAllStandardOutput(self):
                return b''

            def readAllStandardError(self):
                return b''

        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        work = FakeProcess()
        pings = FakeProcess()
        stations.worker = work
        stations.ping_worker = pings
        self.assertFalse(hasattr(stations, 'ping'))
        self.assertTrue(stations.reload.text())
        stations.reload.click()
        self.assertEqual(len(work.started), 1)
        self.assertFalse(stations.reload.isEnabled())
        stations.finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(len(pings.started), 1)
        self.assertEqual(pings.started[0][1][-1], 'ping')
        self.assertFalse(stations.reload.isEnabled())
        stations.pings_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertTrue(stations.reload.isEnabled())

    def test_plain_fetch_keeps_ping_for_combined_button(self):
        class FakeProcess:
            def __init__(self):
                self.started = []

            def setUnixProcessParameters(self, *_):
                pass

            def state(self):
                return QProcess.ProcessState.NotRunning

            def start(self, *args):
                self.started.append(args)

            def readAllStandardOutput(self):
                return b''

            def readAllStandardError(self):
                return b''

        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        work = FakeProcess()
        pings = FakeProcess()
        stations.worker = work
        stations.ping_worker = pings
        stations.fetch()
        stations.finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(len(work.started), 1)
        self.assertEqual(pings.started, [])
        self.assertTrue(stations.reload.isEnabled())

    def test_players_column_is_left_aligned(self):
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        players_align = entry.players.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        self.assertEqual(players_align, Qt.AlignmentFlag.AlignLeft)
        headers = [label for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader' and label.text() == 'Players']
        self.assertEqual(len(headers), 1)
        header_align = headers[0].alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
        self.assertEqual(header_align, Qt.AlignmentFlag.AlignLeft)

    def test_server_details_and_columns(self):
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        self.assertEqual(entry.players.text(), '10')
        self.assertEqual(entry.ping.text(), '42 ms')
        headers = [label.text() for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader']
        self.assertEqual(headers, ['Server', 'Mode', 'Map', 'Ping', 'Round time', 'Players', ''])
        self.assertEqual(entry.round_time.text(), '1:01:01')
        self.assertEqual(entry.mode._full, 'Secret')
        entry.set_expanded(True)
        self.app.processEvents()
        texts = [label.text() for label in entry.details.findChildren(main.QLabel)]
        self.assertIn(FIRST, texts)
        self.assertIn('Secret', texts)
        self.assertNotIn('10/24', texts)
        self.assertNotIn('Онлайн-сервер · подключение по BYOND', texts)
        self.assertNotIn('example.org', texts)
        stations.set_details(dict(e.DEFAULT_DETAILS, extra=True))
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        self.assertTrue(entry.expanded)
        texts = [label.text() for label in entry.details.findChildren(main.QLabel)]
        self.assertIn('example.org', texts)
        stations.set_columns({'players': False, 'map': True, 'ping': False,
                              'round_time': True, 'mode': True})
        self.app.processEvents()
        headers = [label.text() for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader']
        self.assertEqual(headers, ['Server', 'Mode', 'Map', 'Round time', ''])
        entry = stations.list.entries[FIRST]
        self.assertTrue(entry.expanded)
        self.assertEqual(entry.round_time.text(), '1:01:01')
        self.assertEqual(entry.mode._full, 'Secret')
        self.assertTrue(entry.players.isHidden())

    def test_custom_column_order(self):
        stations = Stations(order=['connect', 'players', 'server', 'round_time',
                                   'ping', 'map', 'mode'])
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        headers = [label.text() for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader']
        self.assertEqual(headers, ['', 'Players', 'Server', 'Round time', 'Ping', 'Map', 'Mode'])
        entry = stations.list.entries[FIRST]
        self.assertEqual(entry.players.width(), stations.list.widths['players'])
        stations.set_order(list(e.SERVER_ORDER))
        self.app.processEvents()
        headers = [label.text() for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader']
        self.assertEqual(headers, ['Server', 'Mode', 'Map', 'Ping', 'Round time', 'Players', ''])

    def test_column_headers_match_dynamic_widths(self):
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        headers = {label.text(): label for label in stations.list.header.findChildren(main.QLabel)
                   if label.objectName() == 'columnHeader'}
        self.assertEqual(headers['Players'].width(), entry.players.width())
        self.assertEqual(headers['Map'].width(), entry.map.width())
        self.assertEqual(headers['Ping'].width(), entry.ping.width())
        self.assertLessEqual(entry.ping.width(), 68)

    def test_scroll_position_survives_refresh(self):
        rows = {f'byond://server{i}.example:1111':
                {'name': f'Server {i}', 'map': 'Box', 'players': i} for i in range(40)}
        hub.save('stations.json', {'timestamp': 1, 'rows': rows})
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(500, 300)
        stations.show()
        self.app.processEvents()
        bar = stations.list.scroll.verticalScrollBar()
        bar.setValue(180)
        before = bar.value()
        self.assertGreater(before, 0)
        stations.populate()
        QTest.qWait(220)
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), before)

    def test_raw_noise_is_hidden_from_details(self):
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        entry.set_expanded(True)
        self.app.processEvents()
        texts = [label.text() for label in entry.details.findChildren(main.QLabel)]
        self.assertNotIn('max_players', texts)
        self.assertNotIn('24', texts)

    def test_server_connect_button_receives_click(self):
        stations = Stations()
        self.addCleanup(stations.close)
        self.addCleanup(stations.shutdown)
        received = []
        stations.connect_requested.connect(received.append)
        stations.resize(760, 420)
        stations.show()
        self.app.processEvents()
        entry = stations.list.entries[FIRST]
        self.assertFalse(entry.connect_cell.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertFalse(entry.connect_button.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        QTest.mouseClick(entry.connect_button, Qt.MouseButton.LeftButton,
                         pos=entry.connect_button.rect().center())
        self.app.processEvents()
        self.assertIn(FIRST, received)
        self.assertFalse(entry.expanded)

    def test_raise_favorite_moves_it_to_top(self):
        hub.save('favorites.json', {FIRST: 'First', SECOND: 'Second'})
        favorites = Favorites()
        self.addCleanup(favorites.close)
        changed = []
        favorites.stars_changed.connect(lambda: changed.append(True))
        favorites.resize(760, 420)
        favorites.show()
        self.app.processEvents()
        self.assertEqual(list(favorites.list.entries), [SECOND, FIRST])
        entry = favorites.list.entries[FIRST]
        entry.set_expanded(True)
        self.app.processEvents()
        self.assertTrue(entry.raise_button.isVisible())
        entry.raise_button.click()
        self.app.processEvents()
        self.assertEqual(list(hub.favorites()), [SECOND, FIRST])
        self.assertEqual(list(favorites.list.entries), [FIRST, SECOND])
        self.assertEqual(favorites.selected(), FIRST)
        self.assertTrue(changed)


if __name__ == '__main__':
    unittest.main()
