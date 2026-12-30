import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine
import launch


class TestRender(unittest.TestCase):
    def test_map_rate(self):
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/'sample.log'
            sample=b'Byonix map 1252x988 in 10003ms: copy=327 gdi=12 hidden=0\n'
            self.assertIsNone(launch.map_rate(log))
            log.write_bytes(b'noise\n'*1000+sample+b'other\n')
            self.assertEqual(launch.map_rate(log),33.9)
            log.write_bytes(sample.replace(b'Byonix map',b'Byonix shm'))
            self.assertEqual(launch.map_rate(log),33.9)
            os.utime(log,(1,1))
            self.assertIsNone(launch.map_rate(log))
            for bad in (b'hidden=2',b'hidden=0 extra'):
                log.write_bytes(sample.replace(b'hidden=0',bad))
                self.assertIsNone(launch.map_rate(log))

    @patch.object(engine,'runtime_ok',return_value=True)
    def test_classic(self,_):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'DATA',Path(d)):
            engine.save(dict(engine.DEFAULT,renderer='DXVK Classic'))
            config=engine.load()
            self.assertEqual(config['renderer'],'DXVK Classic')
            env=engine.env_for(1,config)
            self.assertIn('d3d9.maxFrameLatency = 1',env['DXVK_CONFIG'])
            self.assertNotIn('d3d9=b',env['WINEDLLOVERRIDES'])

    def test_select_tree(self):
        with tempfile.TemporaryDirectory() as d,patch.object(engine, 'BASE', Path(d)):
            self.assertEqual(engine.wine_tree('DXVK').name,'runtime')
            (Path(d)/'render').mkdir()
            self.assertEqual(engine.wine_tree('DXVK').name,'render')
            (Path(d)/'tiled').mkdir()
            self.assertEqual(engine.wine_tree('DXVK').name,'tiled')
            (Path(d)/'responsive').mkdir()
            self.assertEqual(engine.wine_tree('DXVK').name,'responsive')
            (Path(d)/'input2').mkdir()
            self.assertEqual(engine.wine_tree('DXVK').name,'input2')
            (Path(d)/'render23').mkdir()
            expected={'Vulkan':'render23','DXVK Trace':'render23','DXVK':'render23','DXVK 2.2':'input2','DXVK Hybrid':'responsive','DXVK Direct':'render','DXVK Classic':'runtime','WineD3D':'runtime'}
            for option in engine.RENDERERS:
                self.assertEqual(engine.wine_tree(option).name,expected[option])

    @patch.object(engine,'runtime_ok',return_value=True)
    def test_direct_env(self,_):
        with tempfile.TemporaryDirectory() as d,patch.object(engine,'DATA',Path(d)):
            engine.save(dict(engine.DEFAULT,renderer='DXVK Direct'))
            self.assertEqual(engine.load()['renderer'],'DXVK Direct')
            env=engine.env_for(1,engine.load())
            self.assertIn('d3d9.maxFrameRate = 60',env['DXVK_CONFIG'])
