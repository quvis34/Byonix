import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import connection as c, engine as e, hub, launch, main

class ProxyConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=main.QApplication.instance() or main.QApplication([])

    def setUp(self):
        self.temp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(e,'DATA',Path(self.temp)))
        self.enterContext(patch.dict(os.environ,{'XDG_RUNTIME_DIR':self.temp,'ALL_PROXY':'socks5://127.0.0.1:8888'}))

    def test_manual_only(self):
        with patch.object(c.socket,'create_connection') as tcp,patch.object(hub.sp,'run') as new:
            with self.assertRaises(RuntimeError):hub.update()
            with patch.object(e,'running',return_value=0):
                with self.assertRaises(RuntimeError):launch.start(1,'byond://station.example:1234')
            (e.DATA/c.FILE).write_text('{"socks5":null}')
            with self.assertRaises(RuntimeError):c.checked()
            tcp.assert_not_called();new.assert_not_called()

    def test_values(self):
        for addr,normal in [('127.0.0.1:7891','127.0.0.1:7891'),(' SOCKS5://LocalHost:1080/ ','localhost:1080'),
                            ('socks5h://[::1]:3010','[::1]:3010'),('socks://exam-ple.net:65535','exam-ple.net:65535')]:
            c.save(addr)
            self.assertEqual(c.load().address,normal)
        self.assertEqual((e.DATA/c.FILE).stat().st_mode & 0o777,0o600)
        for value in ('','http://localhost:9000','localhost:0','localhost:65536','a:b@host:222','127.0.0.1:1080,exec','[::]:1',
                      'a:50/dir','127.0.0.1:1080?x','999.1.1.1:123','foo\n:3','::1:3222','1.2.3.4:5#foo','localhost','0.0.0.0:80'):
            with self.subTest(value=value),self.assertRaises(ValueError):c.save(value)
        self.assertEqual(c.load().address,normal)

    def test_negotiation(self):
        c.save('localhost:1091')
        with patch.object(c.socket,'create_connection') as call:
            stream=call.return_value.__enter__.return_value
            stream.recv.side_effect=[bytes([5,0]),bytes([5,0,0,1]),b'\0'*4,b'\0'*2]*2
            stream.getpeername.return_value=('::1',1091,0,0)
            p=c.checked()
            call.assert_called_once_with(('localhost',1091),timeout=4)
            self.assertIn(c.socket.inet_aton('1.1.1.1'),stream.sendall.call_args_list[-1].args[0])
            self.assertTrue(p.target.startswith('TCP6:[::1]:1091,'))
            cfg=c.router(25100)
            self.assertEqual(cfg['outbounds'][0]['server_port'],1091)
            for replies in ([b'',],[bytes([5,255])],[bytes([5,2])],[b'HT'],
                            [bytes([5,0]),bytes([5,5,0,1])],
                            [bytes([5,0]),bytes([5,0,1,1])],
                            [bytes([5,0]),bytes([5,0,0,9])]):
                stream.recv.side_effect=replies
                with self.assertRaises(RuntimeError):c.checked()
            call.side_effect=OSError
            with self.assertRaises(RuntimeError):c.checked()

    @patch.object(launch,'stop_background_pager',return_value=False)
    def test_background_client(self, stop_pager):
        endpoint=c.save('127.0.0.1:12345')
        marker=c.runtime()/'upstream'
        marker.parent.mkdir()
        marker.write_text(endpoint.key)
        self.assertTrue(c.matches(marker,c.load()))
        c.save('127.0.0.1:4321')
        with patch.object(e,'running',side_effect=[0,5,5]),patch.object(launch,'status') as status:
            self.assertRaisesRegex(RuntimeError,'смены прокси',launch.start,1,'byond://station.example:1234')
            status.assert_not_called()

    def test_tab(self):
        with patch.object(main.Window,'refresh'):
            w=main.Window()
            self.addCleanup(w.close)
            w.last=dict(mode=1,game=0,checks={c.LABEL:False})
            w.launch()
            self.assertEqual(w.pages.currentIndex(),4)
            self.assertEqual(w.proxy_input.text(),'')
            w.proxy_input.setText('bad')
            w.proxy_apply.click()
            self.assertFalse((e.DATA/c.FILE).exists())
            with patch.object(w.proxy_check,'start') as start:
                w.proxy_input.setText('socks5://localhost:9001')
                w.proxy_apply.click()
                start.assert_called_once()
            self.assertEqual(c.load().address,'localhost:9001')

    def test_direct_and_back(self):
        old=c.save('localhost:9001')
        with patch.object(main.Window,'refresh'):
            w=main.Window()
            self.addCleanup(w.close)
            w.direct_apply.click()
            self.assertTrue(c.direct())
            self.assertEqual(c.previous(),old)
            self.assertTrue(w.proxy_status.isHidden())
            self.assertEqual(w.proxy_status.text(), '')
            self.assertFalse(hasattr(w, 'proxy_note'))
            with self.assertRaises(RuntimeError):c.load()
            with patch.object(w.proxy_check,'start'):
                w.proxy_apply.click()
            self.assertFalse(c.direct())
            self.assertEqual(c.load(),old)

    def test_no_direct_fallback(self):
        c.save('localhost:9001')
        with patch.object(c,'probe',side_effect=RuntimeError('offline')),patch.object(hub.sp,'run') as new:
            self.assertRaises(RuntimeError,hub.update)
            new.assert_not_called()
        for bad in ['{}','null','{"mode":"direct","socks5":"localhost:9001"}',
                    '{"mode":"DIRECT"}','{']:
            (e.DATA/c.FILE).write_text(bad)
            self.assertFalse(c.direct())
            self.assertRaises(RuntimeError,c.selected)
        (e.DATA/c.FILE).write_text('{"mode":"direct","previous":true}')
        self.assertTrue(c.direct())
        self.assertIsNone(c.previous())

    def test_direct_no_tunnel(self):
        c.save_direct()
        with patch.object(e,'running',return_value=0),patch.object(c,'binary') as binary,patch.object(c,'probe') as probe:
            info=launch.status(1)
            self.assertTrue(info['direct'])
            self.assertNotIn(c.LABEL,info['checks'])
            self.assertNotIn('sing-box',info['checks'])
            self.assertEqual(info['proxy_error'],'')
            probe.assert_not_called()
            binary.assert_not_called()
        marker=c.runtime()/'upstream'
        marker.parent.mkdir()
        with patch.object(e,'running',return_value=os.getpid()):
            self.assertRaises(RuntimeError,launch.await_online,1,True)
            marker.write_text(c.DIRECT.key)
            self.assertIn('напрямую',launch.await_online(1,True))

    @patch.object(launch,'stop_background_pager',return_value=False)
    def test_pinned_direct_route(self, stop_pager):
        c.save_direct()
        with patch.dict(os.environ,{'XDG_RUNTIME_DIR':self.temp,'BYONIX_DIRECT_NETNS':c.netns(),'BYONIX_EXPECTED_SOCKS':'direct'},clear=True):
            self.assertTrue(c.direct_child())
            with patch.dict(os.environ,{'BYONIX_RELAY_PORT':'9000'}):
                self.assertRaises(RuntimeError,c.direct_child)
            with patch.dict(os.environ,{'BYONIX_DIRECT_NETNS':'net:[0]'}):
                self.assertRaises(RuntimeError,c.direct_child)
            c.save('localhost:9001')
            self.assertRaises(RuntimeError,c.direct_child)
            marker=c.runtime()/'upstream'
            marker.parent.mkdir()
            marker.write_text('direct')
            with patch.object(e,'running',side_effect=[0,5,5]),patch.object(launch,'status') as status:
                self.assertRaises(RuntimeError,launch.start,1,'byond://station.example:1234')
                status.assert_not_called()
