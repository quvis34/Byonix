import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine as e, monitor, session

DX=(b'Byonix dxvk tid=220 ms=2000 copies=0 dc=0/0/0 present=120/1979534/32758 '
    b'gpu=0/0/0 latency=167/1976474/19626 map=900x640 frames=120 avg=16665 p95=16803 '
    b'direct=120 compose=0 wake=47 ready=120 p99=19435 longest=19976 slow=0\n')
IN=(b'Byonix input ts=%d ms=2010 down=4/26887/8002 up=4/23529/6646 click=1/6786/6786 '
    b'release=1/6754/6754 merged=0\n')

class ControlTests(unittest.TestCase):
    @patch.object(e,'runtime_ok',return_value=True)
    def test_native_panel_clipping(self, _ready):
        with patch.dict(os.environ, {'BYONIX_X11_PANELS':'1','BYONIX_ONLINE_VIEW':'chromium'}):
            key='BYONIX_X11_PANELS'
            self.assertEqual(e.env_for(1,e.DEFAULT)[key],'1')
            self.assertNotIn(key,e.env_for(0,e.DEFAULT))
            self.assertNotIn(key,e.env_for(2,e.DEFAULT))
            os.environ['BYONIX_ONLINE_VIEW']='webview2'
            self.assertNotIn(key,e.env_for(1,dict(e.DEFAULT,native_online=True)))
            self.assertEqual(e.env_for(2,dict(e.DEFAULT,native_local=True))[key],'1')

    def test_hot_path(self):
        with tempfile.TemporaryDirectory() as d,patch.object(e,'BASE',Path(d)):
            for folder in ('render23','render26'):(Path(d)/folder).mkdir()
            self.assertEqual(e.wine_tree('Vulkan').name,'render26')
            for tag in ('DXVK','DXVK Trace'):self.assertEqual(e.wine_tree(tag).name,'render23')
            self.assertEqual(e.wine_tree('WineD3D').name,'runtime')
    def test_queue_and_p99(self):
        row=session.dxvk_sample(DX)
        self.assertEqual((row['wakes'],row['p99_ms'],row['peak_ms'],row['slow']),(47,19.435,19.976,0))
        self.assertIn('p99 19.43',monitor.caption(row))
        for bad in [b'wake=999',b'longest=1',b'p99=1',b'slow=###']:
            attr=bad.split(b'=')[0]+b'='
            source=next(field for field in DX.split() if field.startswith(attr))
            self.assertFalse(session.dxvk_sample(DX.replace(source,bad)))
    def test_input_scope(self):
        with tempfile.TemporaryDirectory() as d,patch.object(e,'DATA',Path(d)),patch.object(
                e,'online_driver',return_value='Vulkan'):
            raw=IN%int(time.time())
            log=Path(d)/'input'
            log.write_bytes(raw)
            (Path(d)/'dxvk-1.log').write_bytes(DX)
            sample=session.live_frames(1,log)
            self.assertEqual(sample['down_ms'],6.72)
            self.assertEqual(sample['up_ms'],5.88)
            self.assertEqual(sample['click_ms'],6.79)
            self.assertIn('Ввод:',monitor.caption(sample))
            for bad in (IN%(time.time()-7),raw[:-4],raw.replace(b'26887',b'999999'),
                        raw.replace(b'ms=2010',b'ms=4000')):
                log.write_bytes(bad)
                self.assertNotIn('down_ms',session.live_frames(1,log))
            log.write_bytes(raw)
            with patch.object(e,'online_driver',return_value='DXVK Trace'):
                self.assertNotIn('up_ms',session.live_frames(1,log))
