import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import main

class LauncherModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=main.QApplication.instance() or main.QApplication([])

    def test_profiles(self):
        for old,selected in ((0,1),(1,1),(2,2)):
            with self.subTest(old=old),tempfile.TemporaryDirectory() as d,patch.object(main.e,'DATA',Path(d)),patch.object(main.Window,'refresh'):
                address='byond://station.example:1337'
                main.e.save(dict(main.e.DEFAULT,mode=old,address=address))
                win=main.Window()
                self.addCleanup(win.close)
                self.assertEqual([win.modes.id(b) for b in win.modes.buttons()],[1,2])
                self.assertEqual(win.modes.checkedId(),selected)
                self.assertEqual(main.e.load()['mode'],selected)
                self.assertEqual(win.banner.url.text(),address)
                for mode in (2,1):
                    win.modes.button(mode).click()
                    self.assertEqual(win.banner.url.isHidden(),mode==2)
                    win.last={'mode':mode,'game':0,'checks':{'BYOND':True}}
                    with patch.object(main,'QProcess') as proc:
                        win.launch()
                        proc.return_value.start.assert_called_once_with(sys.executable,
                            [str(main.e.BASE/'launch.py'),'play',str(mode),address if mode==1 else ''])
                    win.busy=False
                    for b in win.modes.buttons():b.setEnabled(True)
                win.close()

    def test_play_labels_and_warnings(self):
        import json
        with tempfile.TemporaryDirectory() as d,patch.object(main.e,'DATA',Path(d)),patch.object(main.Window,'refresh'):
            main.e.save(dict(main.e.DEFAULT,mode=1,native_online=True))
            win=main.Window()
            self.addCleanup(win.close)
            self.assertEqual(win.banner.k.text(),'ONLINE')
            self.assertIn('TGUI',win.banner.native.toolTip())
            data=dict(mode=1,game=0,ram=8,ping=None,checks={
                'Реестр Wine':True,main.e.CHROMIUM_LABEL:True,main.connection.LABEL:True})
            def check():
                with patch.object(win.checker,'readAllStandardOutput',return_value=json.dumps(data).encode()):
                    win.checked(0,None)
            check()
            self.assertTrue(win.info.isHidden())
            data['checks'][main.connection.LABEL]=False
            data['proxy_error']='Проверь прокси'
            check()
            self.assertFalse(win.info.isHidden())
            self.assertEqual(win.info.text(),data['proxy_error'])
            data['checks'][main.connection.LABEL]=True
            check()
            self.assertTrue(win.info.isHidden())
            win.choose(2)
            self.assertEqual(win.banner.k.text(),'LOCAL GAME')
