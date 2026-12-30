from pathlib import Path
import tempfile, os, sys, time, unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine as e, byonix24, launch, session, monitor

ROW = (b'Byonix dxvk tid=88 ms=2000 copies=0 dc=0/0/0 present=100/325000/5000 '
       b'gpu=98/200000/7000 latency=100/117000/5000 map=1251x988 frames=100 avg=20000 p95=23120 direct=100 compose=0\n')

class Vulkan(unittest.TestCase):
    def test_map(self):
        sample=session.dxvk_sample(ROW)
        self.assertEqual(sample, dict(fps=50.,size='1251 × 988',backend='Vulkan',frame_ms=20.,
                                      p95_ms=23.12,present_ms=3.25,gpu_ms=2.,queue_ms=1.17))
        self.assertIn('p95 23.12',monitor.caption(sample))
        self.assertEqual(session.dxvk_sample(ROW.replace(b'dc=0',b'dc=100').replace(
            b'direct=100',b'direct=0'))['backend'],'GDI')
        for bad in (b'avg=0',b'avg=abc',b'avg=-2'):
            self.assertFalse(session.dxvk_sample(ROW.replace(b'avg=20000',bad)))
        self.assertFalse(session.dxvk_sample(ROW.replace(b'ms=2000',b'ms=10000')))

    def test_log(self):
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/'meter'
            log.write_bytes(ROW+b'Byonix map 1252x988 in 10000ms: copy=450 gdi=0 hidden=0\n'+ROW[:70])
            self.assertEqual(session.frames(log)['fps'],50)
            os.utime(log,(time.time()-7,)*2)
            self.assertFalse(session.frames(log))

    @patch.object(e,'runtime_ok',return_value=True)
    def test_overlay(self,_):
        with patch.dict(os.environ,{'BYONIX_DXVK':'2'}),patch.object(byonix24,'verify') as check:
            for mode in (1,2):
                for key,value in e.SPECIAL.items():
                    opts=e.env_for(mode,dict(e.DEFAULT,renderer=key,fps=0))
                    self.assertEqual(opts['BYONIX_DXVK'],value)
                    self.assertIn('d3d9.maxFrameRate = -1',opts['DXVK_CONFIG'])
                    self.assertIn('d3d9.presentInterval = 0',opts['DXVK_CONFIG'])
                    check.assert_called_with(mode)
            self.assertNotIn('BYONIX_DXVK',e.env_for(0,dict(e.DEFAULT,renderer='Vulkan')))
            self.assertNotIn('BYONIX_DXVK',e.env_for(1,e.DEFAULT))

    def test_refuse_unisolated(self):
        with patch.object(session,'isolated',return_value=False),patch.object(byonix24.sp,'run') as command:
            with patch.dict(os.environ,{'BYONIX_PARENT_MNT':os.readlink('/proc/self/ns/mnt')}):
                for mode in (1,2):
                    self.assertRaises(RuntimeError,byonix24.bind,mode)
            command.assert_not_called()

    @patch.object(launch,'stop_background_pager',return_value=False)
    def test_switch(self, stop_pager):
        with tempfile.TemporaryDirectory() as d,patch.object(e,'DATA',Path(d)),patch.object(
                e,'running',side_effect=[0,5]),patch.object(e,'online_view',return_value='webview2'),patch.object(
                e,'online_driver',return_value='DXVK'):
            e.save(dict(e.DEFAULT,renderer='Vulkan'))
            self.assertRaisesRegex(RuntimeError,'смены графики',launch.start,1,'byond://station.example:1234')

    def test_monitor_toggle_and_shutdown(self):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        import main
        app=main.QApplication.instance() or main.QApplication([])
        with tempfile.TemporaryDirectory() as d,patch.object(e,'DATA',Path(d)),patch.object(
                main.Window,'refresh'),patch.object(e,'running',return_value=125) as running,patch.object(
                e,'online_driver',return_value='Vulkan'):
            (Path(d)/'dxvk-1.log').write_bytes(ROW)
            w=main.Window()
            try:
                w.controls['monitor'].click()
                self.assertTrue(e.load()['monitor'])
                self.assertIn('FPS',w.monitor.text())
                self.assertTrue(w.monitor.windowFlags() & main.Qt.WindowType.WindowTransparentForInput)
                self.assertTrue(w.monitor.timer.isActive())
                running.return_value=0
                w.monitor.poll()
                self.assertFalse(w.monitor.isVisible())
            finally:w.close()
            self.assertFalse(w.monitor.timer.isActive())

    def test_pinned_mode_and_fail_closed(self):
        with patch.dict(os.environ,{'BYONIX_SESSION_RENDERER':'DXVK Trace'}),patch.object(
                e,'runtime_ok',return_value=True),patch.object(byonix24,'verify',side_effect=RuntimeError('DLL')):
            self.assertEqual(e.load()['renderer'],'DXVK Trace')
            self.assertRaisesRegex(RuntimeError,'DLL',e.env_for,1,e.load())

    def test_reject_modified_driver(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'file'
            target.write_bytes(b'damaged')
            self.assertFalse(byonix24.valid(target,byonix24.BUILT))
            target.unlink()
            original=Path(d)/'original'
            original.write_bytes(b'original')
            target.symlink_to(original)
            import hashlib
            digest=hashlib.sha256(original.read_bytes()).hexdigest()
            self.assertTrue(byonix24.valid(original,digest))
            self.assertFalse(byonix24.valid(target,digest))
