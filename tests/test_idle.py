from pathlib import Path
import tempfile, unittest, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import idle

class TestOnline(unittest.TestCase):
    def setUp(self):
        env=tempfile.TemporaryDirectory()
        self.addCleanup(env.cleanup)
        self.root=Path(env.name)
        self.add('MicrosoftEdgeUp',b'C:\\Program Files (x86)\\Microsoft\\EdgeUpdate\\MicrosoftEdgeUpdate.exe\0/c\0')
    def add(self,name,cmd=b'other'):
        p=self.root/str(len(list(self.root.iterdir()))+1);p.mkdir()
        (p/'comm').write_text(name)
        (p/'environ').write_bytes(b'WINEPREFIX=/test\0')
        (p/'cmdline').write_bytes(cmd)
        return p
    def test_idle(self):
        self.add('wineserver')
        self.assertTrue(idle.idle_updater('/test',self.root))
        self.assertFalse(idle.idle_updater('/other',self.root))
    def test_running(self):
        for name in ('byond.exe','dreamseeker.exe','CrBrowserMain','installer.exe','MicrosoftEdgeUp'):
            app=self.add(name)
            self.assertFalse(idle.idle_updater('/test',self.root))
            (app/'environ').write_bytes(b'WINEPREFIX=/other\0')
    def test_active_update(self):
        (self.root/'1/cmdline').write_bytes(b'C:\\Microsoft\\EdgeUpdate\\MicrosoftEdgeUpdate.exe\0/update\0')
        self.assertFalse(idle.idle_updater('/test',self.root))
if __name__=='__main__':unittest.main()
