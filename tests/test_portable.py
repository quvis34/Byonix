import os
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import engine as e, native_session, setup_byonix as s

class Portable(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data=self.home/'New User'/'Данные'
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), XDG_DATA_HOME=str(self.data)))

    def test_xdg(self):
        self.assertEqual(e.data_dir(),self.data/'byonix')
        legacy=self.data/'byonixloader'
        legacy.mkdir(parents=True)
        self.assertEqual(e.data_dir(),legacy)
        (self.data/'byonix').mkdir()
        self.assertEqual(e.data_dir(),self.data/'byonix')
        os.environ['XDG_DATA_HOME']='relative'
        self.assertEqual(e.data_dir(),self.home/'.local/share/byonix')

    def test_station(self):
        folder=e.data_dir()
        folder.mkdir(parents=True)
        (folder/'layout.json').write_text('{"local_port":24880}')
        sp.run([sys.executable,'-B','-c',"""import engine as e, native_session as n
assert e.LOCAL_URL==n.URL=='byond://127.0.0.1:24880'
assert e.BYOND==e.DATA/'byond'
assert not e.LOCAL_UNIT
"""],cwd=e.BASE,check=True)

    def test_guest(self):
        with patch.object(e,'running',side_effect=[0,5]),patch.object(e,'webview',return_value=False), \
                patch.object(e.sp,'run') as server,patch.object(e.sp,'Popen') as spawn:
            server.return_value.returncode=0
            e.begin(1,'byond://station.example:1234',dict(BYONIX_ONLINE_VIEW='chromium'))
            self.assertEqual(spawn.call_args[0][0][1],'dreamseeker.exe')
            spawn.assert_called_once()

    def test_empty_spool(self):
        with patch.object(e,'BYOND',self.home),patch.object(e,'running',return_value=0):
            path=e.profile(1)/'drive_c/byonix'
            path.mkdir(parents=True)
            data=path/'test'
            data.touch()
            native_session.recover_spool(1)
            self.assertTrue(data.exists())
            data.unlink()
            native_session.recover_spool(1)
            self.assertFalse(path.exists())

    def test_checksum(self):
        tmp=self.home/'invalid'
        tmp.write_bytes(b'old file')
        self.assertRaises(RuntimeError,s.verified,tmp,'0'*64)

    def test_payload_manifest_covers_all_binaries(self):
        root=self.home/'payload'
        root.mkdir()
        files={name:name.encode() for name in s.PAYLOAD_FILES}
        for name,data in files.items():
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        lines=[f'{s.digest(root/name)}  {name}' for name in s.PAYLOAD_FILES]
        manifest=root/'SHA256SUMS'
        manifest.write_text('\n'.join(lines)+'\n')
        with patch.object(e,'DESKTOP_SHA256',s.digest(root/'byonix-desktop.exe')), \
                patch.object(e,'PANELS_SHA256',s.digest(root/'byonix-panels.exe')):
            s.verify_payload(root)
            (root/'byonix-panels.exe').write_bytes(b'MZ')
            with self.assertRaises(RuntimeError):
                s.verify_payload(root)
            manifest.write_text('\n'.join(line for line in lines if 'byonix-panels.exe' not in line))
            with self.assertRaisesRegex(RuntimeError,'incomplete'):
                s.verify_payload(root)
            manifest.write_text('\n'.join([*lines,'0'*64+'  unknown.bin']))
            with self.assertRaisesRegex(RuntimeError,'Unknown'):
                s.verify_payload(root)

    def test_runtime_checks_desktop_and_panels_hashes(self):
        base=self.home/'app'
        runtime=base/'runtime'
        (runtime/'share/wine').mkdir(parents=True)
        (runtime/'share/wine/wine.inf').write_text('')
        (runtime/'lib/wine/x86_64-unix').mkdir(parents=True)
        (base/'byonix-desktop.exe').write_bytes(b'MZdesktop')
        (base/'byonix-panels.exe').write_bytes(b'MZpanels')
        (base/'wine').write_bytes(b'\x7fELF')
        (base/'wineserver').write_bytes(b'server')
        (runtime/'lib/wine/x86_64-unix/ntdll.so').write_bytes(b'ntdll')
        (runtime/'lib/wine/x86_64-unix/win32u.so').write_bytes(b'win32u')
        (runtime/'libbyonix-nosync.so').write_bytes(b'nosync')
        hashes={
            b'server':'63699aec0912dcd32f2c35bb4e1f1ea23a64c1c203194f6a199411c85e28c8a8',
            b'ntdll':'ed1bd57e061ed8fe524dcf40d0ac2c3818a58626622f968fe890a2abab7e0a87',
            b'win32u':'8cc2347c021bf6ddaa2e0f2351a18c91f92e052f92074b8dfcb063bfefc1229d',
            b'MZdesktop':'0'*64,
            b'MZpanels':'0'*64,
        }
        def sha256(data):
            return SimpleNamespace(hexdigest=lambda: hashes.get(data,''))
        with patch.object(e,'BASE',base), patch.object(e,'HELPER',base/'byonix-panels.exe'), \
                patch.object(e,'SERVER',base/'wineserver'), patch.object(e,'WINE',base/'wine'), \
                patch.object(e,'RUNTIME',runtime), patch.object(e,'FAST',False), \
                patch.object(e,'hashlib',SimpleNamespace(sha256=sha256)):
            self.assertFalse(e.runtime_ok())
            hashes[b'MZdesktop']=e.DESKTOP_SHA256
            self.assertFalse(e.runtime_ok())
            hashes[b'MZpanels']=e.PANELS_SHA256
            self.assertTrue(e.runtime_ok())
            (runtime/'libbyonix-nosync.so').unlink()
            self.assertFalse(e.runtime_ok())
            (runtime/'libbyonix-nosync.so').write_bytes(b'nosync')
            hashes[b'MZpanels']='0'*64
            self.assertFalse(e.runtime_ok())

    def test_shortcuts(self):
        import argparse
        with patch.object(e,'DATA',e.data_dir()):
            files=s.shortcuts(self.data/'byonix/app',argparse.Namespace(no_desktop=False,desktop=False))
            cmd=files[self.data/'applications/byonix.desktop'][0].decode()
            self.assertIn('"'+str(e.DATA/'app/main.py')+'" %u',cmd)
            self.assertIn('exec ',files[self.home/'.local/bin/byonix'][0].decode())
            self.assertRaises(RuntimeError,s.desktop_arg,'bad\npath')

    def test_appimage_atomic_install(self):
        data = self.data/'byonix'
        e_data = self.enterContext(patch.object(e,'DATA',data))
        self.assertEqual(e_data,data)
        dest = data/'appimage'/e.VERSION
        def fake_runtime(stage, sing):
            (stage/'native').mkdir(parents=True)
            (stage/'runtime/share/wine').mkdir(parents=True)
            (stage/'runtime/portable/bin').mkdir(parents=True)
            (stage/'runtime/portable/lib/qt6').mkdir(parents=True)
            (stage/'runtime/portable/bin/python3').write_text('#!/bin/sh\n')
            (stage/'runtime/portable/bin/python3.real').write_bytes(b'bin')
            (stage/'runtime/portable/lib/qt6/QtWebEngineProcess').write_bytes(b'bin')
            (stage/'main.py').write_text('# app')
            (stage/'native/ByonixChromium').write_bytes(b'bin')
            (stage/'runtime/share/wine/wine.inf').write_text('')
        with patch.object(s,'runtime',side_effect=fake_runtime), \
                patch.object(s,'copy_portable_runtime'):
            self.assertTrue(s.install_appimage(dest))
            self.assertTrue(s.appimage_ready(dest))
            self.assertEqual((dest/'.byonix-install').read_text().strip(),e.VERSION)
            self.assertFalse(s.install_appimage(dest))
            self.assertTrue(s.install_appimage(dest,build='one'))
            self.assertTrue(s.appimage_ready(dest,'one'))
            self.assertFalse(s.appimage_ready(dest,'two'))
            self.assertTrue(s.install_appimage(dest,build='two'))
            (dest/'main.py').write_text('# old')
            self.assertTrue(s.install_appimage(dest,build='three'))
            self.assertTrue(s.appimage_ready(dest,'three'))
            self.assertEqual((dest/'main.py').read_text(),'# app')
            (dest/'.byonix-install').write_text('broken')
            self.assertTrue(s.install_appimage(dest))
            self.assertTrue(s.appimage_ready(dest))
            self.assertEqual((dest/'main.py').read_text(),'# app')

    def test_portable_runtime_copy(self):
        source=self.home/'usr'
        (source/'bin').mkdir(parents=True)
        (source/'bin/python3').write_bytes(b'python')
        (source/'bin/qt.conf').write_text('[Paths]\nPrefix = ..\n')
        version='python%d.%d' % sys.version_info[:2]
        stdlib=source/'lib'/version/'site-packages'/'PyQt6'
        stdlib.mkdir(parents=True)
        (stdlib/'QtCore.so').write_bytes(b'qtcore')
        (source/'lib/qt6').mkdir(parents=True)
        (source/'lib/qt6/QtWebEngineProcess').write_bytes(b'helper')
        resources=source/'share/qt6/resources'
        resources.mkdir(parents=True)
        (resources/'icudtl.dat').write_bytes(b'icu')
        (source/'lib/libQt6Core.so.6').write_bytes(b'lib')
        (source/'lib/private-directory').mkdir()
        dest=self.home/'dest'
        with patch.object(s,'portable_source',return_value=source),patch.object(s,'loadable',return_value=True):
            root=s.copy_portable_runtime(dest)
        self.assertEqual(root,dest/'runtime/portable')
        self.assertTrue((root/'bin/python3').is_file())
        self.assertTrue((root/'bin/python3.real').is_file())
        self.assertTrue((root/'bin/qt.conf').is_file())
        self.assertTrue((root/'lib'/version/'site-packages/PyQt6/QtCore.so').is_file())
        self.assertTrue((root/'lib/qt6/QtWebEngineProcess').is_file())
        self.assertTrue((root/'share/qt6/resources/icudtl.dat').is_file())
        self.assertTrue((root/'lib/libQt6Core.so.6').is_file())
        self.assertFalse((root/'lib/private-directory').exists())
        wrapper=(root/'bin/python3').read_text()
        self.assertIn('export LD_LIBRARY_PATH="$ROOT/lib"',wrapper)
        self.assertIn('export PYTHONHOME="$ROOT"',wrapper)
        self.assertIn('exec "$ROOT/bin/python3.real" -B "$@"',wrapper)
        self.assertTrue((root/'bin/python3').stat().st_mode & 0o111)

    def test_portable_python_environment(self):
        dest=self.home/'app'
        root=dest/'runtime/portable'
        (root/'bin').mkdir(parents=True)
        (root/'bin/python3').write_text('#!/bin/sh\n')
        (root/'bin/python3.real').write_bytes(b'bin')
        with patch.object(e,'BASE',dest):
            self.assertEqual(e.portable_root(),root)
            self.assertEqual(e.python(),str(root/'bin/python3'))
            env=e.portable_environment(root,{'PATH':'/usr/bin','PYTHONPATH':'bad','PYTHONHOME':'/bad'})
            self.assertEqual(env['PYTHONHOME'],str(root))
            self.assertEqual(env['BYONIX_QT_ROOT'],str(root))
            self.assertEqual(env['LD_LIBRARY_PATH'],str(root/'lib'))
            self.assertEqual(env['QTWEBENGINEPROCESS_PATH'],str(root/'lib/qt6/QtWebEngineProcess'))
            self.assertEqual(env['QTWEBENGINE_RESOURCES_PATH'],str(root/'share/qt6/resources'))
            self.assertEqual(env['PATH'],str(root/'bin')+':/usr/bin')
            self.assertNotIn('PYTHONPATH',env)
        with patch.object(e,'BASE',dest/'missing'):
            self.assertIsNone(e.portable_root())
            self.assertEqual(e.python(),sys.executable)

    def test_init_settings_preserves_existing(self):
        data = self.data/'byonix'
        with patch.object(e,'DATA',data), \
                patch.object(e,'save') as save, \
                patch('connection.save_direct') as direct:
            s.init_settings(renderer='DXVK')
            save.assert_called_once()
            direct.assert_called_once()
            data.mkdir(parents=True)
            (data/'settings.json').write_text('{}')
            (data/'proxy.json').write_text('{}')
            s.init_settings(renderer='DXVK')
            save.assert_called_once()
            direct.assert_called_once()

    def test_loadable_keeps_bundled_library_path(self):
        seen = {}
        def run(args, **kwargs):
            seen.update(kwargs['env'])
            return SimpleNamespace(returncode=0,stdout='',stderr='')
        with patch.object(s.sp,'run',side_effect=run), patch.dict(os.environ, {'LD_LIBRARY_PATH':'/bundle/lib'}):
            self.assertTrue(s.loadable(self.home/'dir/lib.so'))
        self.assertEqual(seen['LD_LIBRARY_PATH'],str(self.home/'dir')+':/bundle/lib')

    def test_graphics_probe(self):
        with patch('ctypes.util.find_library',return_value=None):
            self.assertEqual(s.graphics(),'WineD3D')
        with patch('ctypes.util.find_library',return_value='libvulkan.so.1'),patch('shutil.which',return_value='vulkaninfo'):
            for api,renderer in [('1.2.198','WineD3D'),('1.3.280','Vulkan'),('1.4.0','Vulkan')]:
                with patch.object(s.sp,'run') as check:
                    check.return_value.stdout=('apiVersion = '+api).encode()
                    self.assertEqual(s.graphics(),renderer)
    def test_private_socket_path(self):
        directory=self.home/'private'
        directory.mkdir(mode=0o700)
        with patch.dict(os.environ,XDG_RUNTIME_DIR=str(directory)):
            self.assertEqual(e.runtime_dir(),directory)

    def test_source_manifest(self):
        import package
        files=dict(package.tree_files(include_binaries=False))
        self.assertIn('runtime/setup_byonix.py',files)
        self.assertIn('assets/byonix_icon.png',files)
        self.assertIn('src/main.py',files)
        self.assertIn('src/online/client.py',files)
        self.assertFalse(any(name.startswith('runtime/payload/') for name in files))
        for name,path in files.items():
            self.assertTrue(path.is_file() and not path.is_symlink(),name)

    def test_installed_layout(self):
        import package
        dest=self.home/'Prefix with spaces'
        sources=self.home/'unpacked'
        archive=dict(package.files(None))
        self.assertEqual(len(set(s.APP_FILES.values())),len(s.APP_FILES))
        for rel in s.APP_FILES:
            self.assertIn(rel,archive)
            path=sources/rel
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(rel)
        with patch.object(s,'HERE',sources):
            s.copy_files(dest)
        self.assertEqual((dest/'main.py').read_text(),'src/main.py')
        self.assertEqual((dest/'online/client.py').read_text(),'src/online/client.py')
        self.assertTrue((dest/'native/ByonixChromium').is_file())
        self.assertTrue((dest/'runtime/d3d9.dll').is_file())
        self.assertTrue((dest/'assets/tick.svg').is_file())
        self.assertTrue((dest/'licenses/Wine-LICENSE').is_file())
        self.assertFalse(any(p.suffix in ('.patch','.cpp','.c') for p in dest.rglob('*')))

    def test_release_without_local_paths(self):
        import package
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'compiled'
            path.write_bytes(b'code'+b'/ho'+b'me/player/build/test.c')
            self.assertRaises(RuntimeError,package.audit,'module',path)
            path.write_bytes(b'dlls/winex11.drv/event.c')
            package.audit('module',path)
