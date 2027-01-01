from pathlib import Path
import unittest,sys,os
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine as e, network as n
class TestPerf(unittest.TestCase):
    @patch.object(e,'runtime_ok',return_value=True)
    def test_graphics(self,_):
        with patch.dict(os.environ,dict(DXVK_FRAME_RATE='10',DXVK_CONFIG='dxvk.hud = fps;',https_proxy='http://test')):
            for mode in range(3):
                for f in (0,30,60,90,120):
                    env=e.env_for(mode,dict(e.DEFAULT,fps=f))
                    self.assertNotIn('DXVK_FRAME_RATE',env)
                    self.assertNotIn('https_proxy',env)
                    self.assertEqual(env['DXVK_CONFIG'],f'dxvk.hud = fps; d3d9.maxFrameRate = {f or -1}; d3d9.maxFrameLatency = 1')
            env=e.env_for(1,dict(e.DEFAULT,renderer='DXVK'))
            self.assertIn('d3d9=n,b',env['WINEDLLOVERRIDES'])
            env=e.env_for(1,dict(e.DEFAULT,renderer='WineD3D'))
            self.assertEqual(env['DXVK_CONFIG'],'dxvk.hud = fps;')
            self.assertIn('d3d9=b',env['WINEDLLOVERRIDES'])
            self.assertNotIn('d3d9=n,b',env['WINEDLLOVERRIDES'])
    def test_limits(self):
        for guard in (True,False):
            with patch.object(e,'load',return_value=dict(e.DEFAULT,guard=guard)):
                self.assertEqual('MemoryMax=55%' in n.limits(),guard)
                self.assertEqual('MemorySwapMax=12%' in n.limits(),guard)
                self.assertIn('CPUWeight=200',n.limits())

class TestTransfer(unittest.TestCase):
    def test_driver_line(self):
        import tempfile, session
        with tempfile.TemporaryDirectory() as d:
            log = Path(d)/'meter'
            sample = (b'Byonix transfer us=393 full=38 waits=11 worker=1 buffers=2\n'
                      b'Byonix cache uploaded=25 pixels=100\n'
                      b'Byonix shm 1251x988 in 10000ms: copy=640 gdi=0 hidden=0\n')
            log.write_bytes(sample)
            self.assertEqual(session.frames(log), dict(fps=64., size='1251 × 988',reuse=75.,
                               transfer_ms=.393,full=38,waits=11,worker=True,buffers=2))
            log.write_bytes(sample.replace(b'full=38', b'full=641'))
            self.assertNotIn('transfer_ms',session.frames(log))
            log.write_bytes(sample.replace(b'hidden=0', b'hidden=3'))
            self.assertFalse(session.frames(log))

    @patch.object(e,'runtime_ok',return_value=True)
    def test_legacy_config(self,_):
        env=e.env_for(1,dict(e.DEFAULT,renderer='DXVK 2.2',fps=0))
        self.assertIn('d3d9.maxFrameRate = -1',env['DXVK_CONFIG'])

if __name__=='__main__':unittest.main()
