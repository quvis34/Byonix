from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os,sys
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine,launch,main,native_session

class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=main.QApplication.instance() or main.QApplication([])

    def test_isolated_copy(self):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'BASE',Path(d)):
            prefix=Path(d)
            (prefix/'native').mkdir()
            (prefix/'native/ByonixView.dll').write_bytes(b'adapter')
            source=prefix/'drive_c/source/bin'
            source.mkdir(parents=True)
            (source.parent/'cfg').mkdir()
            for f in ['byond.exe','byondcore.dll','byondext.dll','byondwin.dll','dreamseeker.exe','fmodex.dll','WebView2Loader.dll']:
                (source/f).write_bytes(b'test')
            with native_session.client_files(prefix,source) as app:
                self.assertEqual((app/'WebView2Loader.dll').read_bytes(),b'adapter')
                self.assertEqual((source/'WebView2Loader.dll').read_bytes(),b'test')
                with self.assertRaises(RuntimeError):
                    with native_session.client_files(prefix,source):
                        self.fail()
            self.assertFalse(app.parent.exists())
            self.assertFalse((prefix/'drive_c/byonix').exists())

    @patch.object(native_session,'ready',lambda:True)
    def test_switch(self):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'DATA',Path(d)),patch.object(main.Window,'refresh'):
            w=main.Window()
            self.assertFalse(engine.load()['native_local'])
            self.assertFalse(engine.load()['native_online'])
            self.assertFalse(w.banner.native.isHidden())
            w.choose(2)
            self.assertFalse(w.banner.native.isHidden())
            w.banner.native.click()
            self.assertTrue(engine.load()['native_local'])
            w.choose(1)
            self.assertFalse(w.banner.native.isHidden())
            self.assertFalse(w.banner.native.isChecked())
            with patch.object(engine,'webview',return_value=False),patch.object(engine,'running',return_value=0),patch.object(launch.net,'check_proxy'),patch.object(launch,'tunnel_supported',return_value=True),patch.object(launch.bundle,'available',return_value=False):
                self.assertIn('Браузер WebView2',launch.status(1)['checks'])
                self.assertNotIn(engine.CHROMIUM_LABEL,launch.status(1)['checks'])
                self.assertTrue(launch.status(2)['checks'][engine.CHROMIUM_LABEL])
                w.banner.native.click()
                self.assertTrue(engine.load()['native_online'])
                online=launch.status(1)['checks']
                self.assertNotIn('Браузер WebView2',online)
                with patch.object(engine,'webview',return_value=True):
                    self.assertTrue(launch.status(1)['checks']['Браузер WebView2'])
                self.assertTrue(online[engine.CHROMIUM_LABEL])
                self.assertTrue(online['Прокси SOCKS5'])
                w.choose(2)
                w.banner.native.click()
                self.assertFalse(engine.load()['native_local'])
                w.choose(1)
                self.assertTrue(w.banner.native.isChecked())
            w.close()

    @patch.object(launch,'stop_background_pager',return_value=False)
    def test_existing_session_view_mismatch(self, stop):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'DATA',Path(d)),patch.object(engine,'running',side_effect=[0,5]),patch.object(engine,'online_view',return_value='webview2'):
            engine.save(dict(engine.DEFAULT,native_online=True))
            self.assertRaisesRegex(RuntimeError,'фонового BYOND',launch.start,1,'byond://station.example:1234')

    def test_background_pager_is_closed_before_launch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(engine,'runtime_dir',return_value=root), \
                    patch.object(engine,'running',side_effect=[0,5,0]), \
                    patch.object(engine,'load',return_value=dict(engine.DEFAULT)), \
                    patch.object(engine,'wine_bins',return_value={'server':Path('/bin/true'),'wine':Path('/bin/true')}), \
                    patch.object(engine,'profile',return_value=root/'prefix'), \
                    patch.object(launch.sp,'run') as run:
                self.assertTrue(launch.stop_background_pager(1))
                self.assertEqual(run.call_args.args[0][1],'-k')

    def test_active_session_is_not_treated_as_background_pager(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'ss13-online').mkdir()
            (root/'ss13-online/view').write_text('chromium')
            with patch.object(engine,'runtime_dir',return_value=root), \
                    patch.object(engine,'running',side_effect=[0,5]), \
                    patch.object(engine,'load',return_value=dict(engine.DEFAULT)), \
                    patch.object(engine,'wine_bins',return_value={'server':Path('/bin/true'),'wine':Path('/bin/true')}), \
                    patch.object(launch.sp,'run') as run:
                self.assertFalse(launch.stop_background_pager(1))
                run.assert_not_called()

    def test_windows_helper_only_for_webview(self):
        for view,panels,expected in [('chromium',True,False),('webview2',True,True),('webview2',False,False)]:
            with self.subTest(view=view,panels=panels),patch.object(engine,'webview',return_value=True),patch.object(engine,'running',side_effect=[0,5]), \
                    patch.object(engine,'load',return_value=dict(engine.DEFAULT,panels=panels)), \
                    patch.object(engine.sp,'run') as server,patch.object(engine.sp,'Popen') as spawn:
                server.return_value.returncode=0
                engine.begin(1,'byond://station.example:1234',dict(BYONIX_ONLINE_VIEW=view))
                commands=[call.args[0][1] for call in spawn.call_args_list]
                self.assertEqual(commands[0],'byond.exe')
                self.assertEqual(str(engine.HELPER) in commands,expected)

    @patch.object(native_session,'ready',lambda:True)
    def test_mount_is_temporary(self):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'BYOND',Path(d)):
            app=engine.folder(1)
            app.mkdir(parents=True)
            (app/'WebView2Loader.dll').write_bytes(b'original')
            with self.assertRaisesRegex(RuntimeError,'interrupted'):
                with native_session.online_dir() as root:
                    self.assertTrue(root.is_dir())
                    self.assertRaises(RuntimeError,native_session.online_dir().__enter__)
                    raise RuntimeError('interrupted')
            self.assertFalse(root.exists())
            self.assertEqual((app/'WebView2Loader.dll').read_bytes(),b'original')

    def test_online_network_required(self):
        import session
        with patch.object(session,'isolated',return_value=False),patch.object(native_session.sp,'run') as command:
            self.assertRaises(RuntimeError,native_session.OnlinePanels)
            self.assertRaises(RuntimeError,native_session.mount_online)
            command.assert_not_called()
        with patch.dict(os.environ,{'QTWEBENGINE_DISABLE_SANDBOX':'1','http_proxy':'unused'}):
            env=native_session.browser_env()
            self.assertNotIn('QTWEBENGINE_DISABLE_SANDBOX',env)
            self.assertNotIn('http_proxy',env)

    def test_bundled_qt_paths(self):
        root = Path('/tmp/Example AppDir/usr')
        with patch.dict(os.environ, {'BYONIX_QT_ROOT': str(root)}):
            env = native_session.browser_env()
            self.assertEqual(env['QT_PLUGIN_PATH'], str(root/'lib/qt6/plugins'))
            self.assertEqual(env['QTWEBENGINEPROCESS_PATH'], str(root/'lib/qt6/QtWebEngineProcess'))
            self.assertEqual(env['QTWEBENGINE_RESOURCES_PATH'], str(root/'share/qt6/resources'))
            self.assertEqual(env['QTWEBENGINE_LOCALES_PATH'],
                             str(root/'share/qt6/translations/qtwebengine_locales'))
            self.assertEqual(env['LD_LIBRARY_PATH'], str(root/'lib'))

    def test_no_host_network(self):
        with patch.object(native_session.socket,'if_nameindex',return_value=[(1,'lo'),(2,'eth0')]):
            with self.assertRaises(RuntimeError):
                native_session.run_client(Path('/'),Path('/'),{})
            with self.assertRaises(RuntimeError):
                native_session.enter(-1,Path('/'))
