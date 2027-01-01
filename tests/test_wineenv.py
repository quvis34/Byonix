import hashlib
import os
import tempfile
import unittest
from pathlib import Path
import json
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import engine as e
import launch
import main
import wineenv


def json_load(path):
    return json.loads(path.read_text())


def app_tree(root, marker=b'x', loader=True):
    app = root / 'drive_c/Program Files (x86)/BYOND'
    (app / 'bin').mkdir(parents=True)
    (app / 'cfg').mkdir(parents=True)
    files = ['byond.exe', 'dreamseeker.exe', 'byondcore.dll', 'byondext.dll',
             'byondwin.dll', 'fmodex.dll']
    if loader:
        files.append('WebView2Loader.dll')
    for name in files:
        (app / 'bin' / name).write_bytes(marker * 1200)
    (app / 'cfg' / 'byond.txt').write_bytes(marker)
    return app


def fake_wine(directory, version='wine-9.0'):
    binary = directory / 'bin'
    binary.mkdir(parents=True)
    wine = binary / 'wine'
    server = binary / 'wineserver'
    wine.write_text('#!/bin/sh\necho "' + version + '"\n')
    server.write_text('#!/bin/sh\nexit 0\n')
    wine.chmod(0o755)
    server.chmod(0o755)
    return wine, server


class WineEnvironment(unittest.TestCase):
    def test_parsers(self):
        self.assertEqual(wineenv.parse_env("# comment\nexport FOO=1\nBAR='two words'\n"),
                         {'FOO': '1', 'BAR': 'two words'})
        for text in ('BROKEN', 'PATH=/tmp', 'WINEPREFIX=/tmp/x', 'BYONIX_ONLINE_VIEW=x',
                     'https_proxy=http://x', 'LD_PRELOAD=x', 'DXVK_CONFIG=x = y'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                wineenv.parse_env(text)
        self.assertEqual(wineenv.normalize_debug(' err+all '), 'err+all')
        self.assertEqual(wineenv.normalize_dll(' d3d9=N,B; mscoree=d '), 'd3d9=n,b;mscoree=d')
        self.assertEqual(wineenv.normalize_hud(' fps, gpuload, fps '), 'fps,gpuload')
        self.assertEqual(wineenv.normalize_config('d3d9.maxFrameRate=30; dxvk.hud = fps'),
                         'd3d9.maxFrameRate = 30; dxvk.hud = fps')
        for bad in ('d3d9', 'd3d9=wat', 'DXVK_CONFIG: bad'):
            with self.subTest(bad=bad):
                fn = wineenv.normalize_config if ':' in bad else wineenv.normalize_dll
                with self.assertRaises(ValueError):
                    fn(bad)
        with self.assertRaises(ValueError):
            wineenv.normalize_debug('ERR+')
        with self.assertRaises(ValueError):
            wineenv.normalize_hud('fps;frametimes')

    def test_bundled_wine_uses_nosync_shim(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            shim = base / 'runtime/libbyonix-nosync.so'
            shim.parent.mkdir(parents=True)
            shim.write_bytes(b'elf')
            with patch.object(e, 'BASE', base), patch.object(e, 'runtime_ok', return_value=True), \
                    patch.object(e, 'running', return_value=0):
                env = e.env_for(1, dict(e.DEFAULT))
            self.assertEqual(env['LD_PRELOAD'], str(shim))

    def test_external_environment(self):
        with tempfile.TemporaryDirectory() as d, patch.object(e, 'DATA', Path(d)), \
                patch.object(e, 'BYOND', Path(d) / 'byond'):
            wine, server = fake_wine(Path(d) / 'runner')
            conf = dict(e.DEFAULT, wine_version='custom', wine_path=str(wine),
                        wine_debug='+seh', wine_dll_overrides='d3d9=n,b;mscoree=d',
                        dxvk_hud='fps, gpuload', dxvk_config='dxvk.hud = fps',
                        wine_env='WINEFSYNC=1\nLANG=ru_RU.UTF-8')
            e.save(conf)
            loaded = e.load()
            self.assertEqual(loaded['wine_dll_overrides'], 'd3d9=n,b;mscoree=d')
            hostile = {
                'https_proxy': 'http://bad', 'DXVK_CONFIG': 'old',
                'LD_PRELOAD': 'bad.so', 'PYTHONPATH': '/bad', 'QT_QPA_PLATFORM': 'bad',
                'WINEARCH': 'win32', 'WINE_PREFIX': 'bad', 'BASH_ENV': '/bad.sh',
                'BYONIX_QT_ROOT': '/bad', 'DYLD_FALLBACK_LIBRARY_PATH': '/bad',
            }
            with patch.dict(os.environ, hostile):
                env = e.env_for(1, loaded)
            self.assertEqual(env['WINELOADER'], str(wine))
            self.assertEqual(env['WINESERVER'], str(server))
            self.assertEqual(env['WINEDEBUG'], '+seh')
            self.assertEqual(env['WINEFSYNC'], '1')
            for key in hostile:
                if key == 'DXVK_CONFIG':
                    continue
                self.assertNotIn(key, env)
            self.assertTrue(env['DXVK_CONFIG'].startswith('dxvk.hud = fps;'))
            self.assertIn('winemenubuilder.exe=d', env['WINEDLLOVERRIDES'])
            self.assertIn('mscoree=d', env['WINEDLLOVERRIDES'])
            self.assertEqual(env['DXVK_HUD'], 'fps,gpuload')
            self.assertTrue(env['DXVK_CONFIG'].startswith('dxvk.hud = fps; d3d9.maxFrameRate = 60'))
            self.assertEqual(e.env_for(1, dict(loaded, wine_env='LC_CTYPE=C'))['LC_CTYPE'], 'C')
            with self.assertRaisesRegex(RuntimeError, 'встроенным Wine'):
                e.env_for(1, dict(loaded, renderer='Vulkan'))
            self.assertIn('DXVK_CONFIG', e.env_for(0, dict(loaded, renderer='Vulkan')))
            missing = dict(loaded, wine_path=str(Path(d) / 'missing' / 'wine'))
            self.assertFalse(e.wine_ok(missing))
            with self.assertRaises(RuntimeError):
                e.env_for(1, missing)
            self.assertEqual(e.wine_label(loaded), 'Wine: Своя сборка: wine')
            with self.assertRaises(ValueError):
                wineenv.parse_env('https_proxy=x')

    def test_runner_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            runner = home / '.local/share/lutris/runners/wine/TestRunner/files'
            fake_wine(runner, 'wine-10.0')
            with patch.dict(os.environ, {'HOME': str(home),
                                          'XDG_DATA_HOME': str(home / '.local/share')}):
                items = wineenv.available_wines()
                ids = {item['id'] for item in items}
                self.assertIn('byonix', ids)
                self.assertIn('custom', ids)
                self.assertIn('lutris:TestRunner', ids)
                self.assertNotIn('lutris:GE-Proton11-7-x86_64', ids)
                info = wineenv.find_wine('lutris:TestRunner')
                self.assertTrue(info['wine'].endswith('files/bin/wine'))
                conf = dict(e.DEFAULT, wine_version='lutris:TestRunner')
                self.assertTrue(wineenv.external_ready(conf))
                self.assertEqual(wineenv.wine_label(conf), 'Wine: Lutris: TestRunner')
                self.assertEqual(wineenv.wine_status(conf)['version'], 'wine-10.0')

    def test_byond_versions(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'running', return_value=0):
                e.save(dict(e.DEFAULT, byond_version='516.1694'))
                first = app_tree(byond / 'prefix-main', b'a')
                self.assertEqual({e.profile(0), e.profile(1), e.profile(2)}, {byond / 'prefix-main'})
                self.assertEqual(wineenv.installed_byond(e.load()), ['516.1694'])
                saved = wineenv.store_current_byond('516.1694')
                self.assertTrue((saved / 'bin/byond.exe').is_file())
                new_root = byond / 'versions/516.1689'
                (new_root / 'bin').mkdir(parents=True)
                (new_root / 'cfg').mkdir()
                for name in ('byond.exe', 'dreamseeker.exe', 'byondcore.dll', 'byondext.dll',
                             'byondwin.dll', 'fmodex.dll'):
                    (new_root / 'bin' / name).write_bytes(b'n' * 1200)
                (new_root / 'cfg/version.txt').write_text('new')
                self.assertEqual(wineenv.installed_byond(e.load()), ['516.1689', '516.1694'])
                wineenv.switch_byond('516.1689', e.load())
                self.assertEqual(e.load()['byond_version'], '516.1689')
                self.assertEqual((first / 'bin/byond.exe').read_bytes(), b'n' * 1200)
                self.assertTrue((first / 'bin/WebView2Loader.dll').is_file())
                wineenv.switch_byond('516.1694', e.load())
                self.assertEqual(e.load()['byond_version'], '516.1694')
                self.assertEqual((first / 'bin/byond.exe').read_bytes(), b'a' * 1200)
                with patch.object(e, 'running', return_value=123):
                    with self.assertRaisesRegex(RuntimeError, 'закрой BYOND'):
                        wineenv.switch_byond('516.1689', e.load())

    def test_default_prefix_migrates_legacy_name(self):
        with tempfile.TemporaryDirectory() as d:
            byond = Path(d) / 'byond'
            legacy = byond / 'prefix-online'
            legacy.mkdir(parents=True)
            (legacy / 'marker').write_text('keep')
            with patch.object(e, 'BYOND', byond), patch.object(e, 'PREFIX', None):
                self.assertEqual(e.profile(1), byond / 'prefix-main')
                self.assertTrue((byond / 'prefix-main' / 'marker').is_file())
                self.assertFalse(legacy.exists())

    def test_legacy_byond_migration(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'PREFIX', None), patch.object(e, 'running', return_value=0):
                old = app_tree(byond / 'prefix-main', b'old', loader=True)
                source = byond / 'versions/516.1694'
                (source / 'bin').mkdir(parents=True)
                (source / 'cfg').mkdir()
                for name in ('byond.exe', 'dreamseeker.exe', 'byondcore.dll',
                             'byondext.dll', 'byondwin.dll', 'fmodex.dll', 'WebView2Loader.dll'):
                    (source / 'bin' / name).write_bytes(b'new' * 1200)
                (source / 'cfg/byond.txt').write_bytes(b'new')
                e.save(dict(e.DEFAULT, byond_version='516.1688'))
                conf = e.load()
                self.assertEqual(wineenv.byond_update(conf), '516.1694')
                self.assertEqual(wineenv.byond_target(conf), '516.1694')
                self.assertEqual(wineenv.migrate_byond(conf), '516.1694')
                self.assertEqual(e.load()['byond_version'], '516.1694')
                self.assertEqual((old / 'bin/byond.exe').read_bytes(), b'new' * 1200)
                self.assertTrue((byond / 'versions/516.1688/bin/byond.exe').is_file())
                self.assertTrue((data / 'byond-migrated.json').is_file())
                self.assertIsNone(wineenv.byond_update(e.load()))
                wineenv.switch_byond('516.1688', e.load())
                self.assertEqual(e.load()['byond_version'], '516.1688')
                self.assertIsNone(wineenv.byond_update(e.load()))

    def test_byond_release_and_browser_download(self):
        self.assertEqual(wineenv.DEFAULT_BYOND, '516.1694')
        build = wineenv.byond_build('516.1694')
        self.assertEqual(build['url'], 'https://www.byond.com/download/build/516/516.1694_byond.exe')
        self.assertEqual(build['sha256'],
                         'b58c6fd032db5004834fb9a2d86b681abea41fd7ad856703a716c913c91b3dc5')
        self.assertEqual(build['size'], 7285709)
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            payload = b'MZ' + b'x' * 120000
            fake = dict(build, sha256=hashlib.sha256(payload).hexdigest(), size=len(payload))
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append(cmd)
                Path(cmd[cmd.index('-o') + 1]).write_bytes(payload)
                return SimpleNamespace(returncode=0, stderr='')

            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.dict(wineenv.BYOND_BUILDS, {'516.1694': fake}), \
                    patch.object(wineenv.shutil, 'which', return_value='/usr/bin/curl'), \
                    patch.object(wineenv.sp, 'run', side_effect=fake_run), \
                    patch.object(wineenv, '_extract_byond', return_value=byond / 'versions/516.1694') as extract:
                target = wineenv.install_byond('516.1694')
            self.assertEqual(target, byond / 'versions/516.1694')
            extract.assert_called_once_with(data / 'downloads/516.1694_byond.exe', '516.1694')
            cmd = calls[0]
            self.assertIn('--http1.1', cmd)
            self.assertEqual(cmd[cmd.index('--user-agent') + 1], wineenv.BROWSER_HEADERS[1])
            self.assertIn('Accept: text/html', cmd[cmd.index('-H') + 1])
            self.assertEqual(cmd[cmd.index('-o') - 1], fake['url'])
            self.assertEqual((data / 'downloads/516.1694_byond.exe').read_bytes(), payload)
            self.assertEqual(wineenv._digest(data / 'downloads/516.1694_byond.exe'), fake['sha256'])

    def test_byond_install(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            cache = data / 'downloads'
            cache.mkdir(parents=True)
            archive = cache / '516.1690_byond.exe'
            archive.write_bytes(b'MZ' + b'0' * 120000)
            def fake_run(cmd, **kwargs):
                out = Path(next(arg[2:] for arg in cmd if arg.startswith('-o')))
                (out / 'bin').mkdir(parents=True)
                (out / 'cfg').mkdir()
                for name in ('byond.exe', 'dreamseeker.exe', 'byondcore.dll', 'byondext.dll',
                             'byondwin.dll', 'fmodex.dll'):
                    (out / 'bin' / name).write_bytes(b'z' * 1200)
                (out / 'cfg' / 'byond.txt').write_text('ok')
                return SimpleNamespace(returncode=0, stderr='')
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(wineenv.shutil, 'which', return_value='/usr/bin/7z'), \
                    patch.object(wineenv.sp, 'run', side_effect=fake_run):
                target = wineenv.install_byond('516.1690')
            self.assertEqual(target, byond / 'versions/516.1690')
            self.assertTrue(wineenv.valid_byond('516.1694'))
            self.assertFalse(wineenv.valid_byond('516'))
            with self.assertRaises(ValueError):
                wineenv.install_byond('bad', cache)

    def test_browser_version_rules(self):
        self.assertTrue(wineenv.webview_supported('516.1694'))
        self.assertTrue(wineenv.webview_supported('517.1234'))
        self.assertFalse(wineenv.webview_supported('515.1644'))
        self.assertFalse(wineenv.webview_supported('514.1589'))
        conf = dict(e.DEFAULT, byond_version='516.1694', web_engine='auto')
        self.assertEqual(wineenv.effective_browser(conf), 'chromium')
        self.assertTrue(wineenv.browser_compatible(conf))
        self.assertIn('WebView2Loader.dll', wineenv.byond_files('516.1694'))
        self.assertNotIn('WebView2Loader.dll', wineenv.byond_files('515.1644'))
        old = dict(conf, byond_version='515.1644')
        self.assertEqual(wineenv.effective_browser(old), 'ie')
        self.assertTrue(wineenv.browser_compatible(old))
        self.assertEqual(wineenv.browser_label(old), 'Internet Explorer')
        self.assertFalse(wineenv.browser_compatible(dict(old, web_engine='chromium')))
        self.assertFalse(wineenv.browser_compatible(dict(conf, web_engine='ie')))
        self.assertTrue(wineenv.browser_compatible(dict(conf, web_engine='chromium')))
        self.assertTrue(wineenv.browser_compatible(dict(old, web_engine='ie')))

    def test_egl_detection_and_toggle(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'runner'
            wine, _ = fake_wine(root)
            x11 = root / 'lib/wine/x86_64-unix/winex11.so'
            x11.parent.mkdir(parents=True)
            conf = dict(e.DEFAULT, wine_version='custom', wine_path=str(wine))
            wineenv.EGL_CACHE.clear()
            x11.write_bytes(b'Using EGL OpenGL backend\x00')
            self.assertTrue(wineenv.egl_status(dict(conf, wine_egl='on'))['ok'])
            self.assertFalse(wineenv.egl_status(dict(conf, wine_egl='off'))['ok'])
            with self.assertRaisesRegex(RuntimeError, 'EGL'):
                wineenv.apply_egl(dict(conf, wine_egl='off'), 1, {'WINEPREFIX': '/x'}, str(wine))
            x11.write_bytes(b'only GLX\x00')
            self.assertFalse(wineenv.egl_status(dict(conf, wine_egl='on'))['ok'])
            self.assertTrue(wineenv.egl_status(dict(conf, wine_egl='off'))['ok'])
            x11.write_bytes(b'UseEGL\x00Using EGL OpenGL backend\x00')
            wineenv.EGL_CACHE.clear()
            for mode in ('auto', 'on', 'off'):
                self.assertTrue(wineenv.egl_status(dict(conf, wine_egl=mode))['ok'])
            env = {'WINEPREFIX': '/x', 'WINEDEBUG': '-all'}
            with patch.object(wineenv.sp, 'run', return_value=SimpleNamespace(returncode=0, stderr='')) as run:
                self.assertTrue(wineenv.apply_egl(dict(conf, wine_egl='on'), 1, env, str(wine)))
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[0], str(wine))
                self.assertEqual(cmd[1], 'reg')
                self.assertIn('UseEGL', cmd)
                self.assertEqual(cmd[cmd.index('/d') + 1], 'Y')
                self.assertIs(run.call_args.kwargs['env'], env)
                self.assertFalse(wineenv.apply_egl(dict(conf, wine_egl='auto'), 1, env, str(wine)))
            with patch.object(wineenv.sp, 'run', return_value=SimpleNamespace(returncode=0, stderr='')) as run:
                wineenv.apply_egl(dict(conf, wine_egl='off'), 1, env, str(wine))
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index('/d') + 1], 'N')

    def test_reuses_x64_webview_from_other_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = data / 'byond'
            source = byond / 'prefix-local'
            target = byond / 'prefix-main'
            webview = source / 'drive_c/Program Files/Microsoft/EdgeWebView/Application/123/msedgewebview2.exe'
            webview.parent.mkdir(parents=True)
            webview.write_bytes(b'x')
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'PREFIX', None), \
                    patch.object(wineenv, 'ensure_gecko', return_value=[]), \
                    patch.object(wineenv, '_support_libs', return_value=[]), \
                    patch.object(wineenv, 'install_payload_d3d9', return_value=False), \
                    patch.object(wineenv, 'has_account', return_value=False):
                result = wineenv.ensure_components(dict(e.DEFAULT), 1)
            self.assertTrue(result['webview'])
            copied = target / 'drive_c/Program Files/Microsoft/EdgeWebView/Application/123/msedgewebview2.exe'
            self.assertTrue(copied.is_file())
            self.assertFalse(wineenv._copy_webview(source, target))

    def test_installs_payload_d3d9_into_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            base = root / 'app'
            data = root / 'data'
            byond = data / 'byond'
            source = base / 'runtime/d3d9.dll'
            source.parent.mkdir(parents=True)
            payload = b'dxvk-d3d9'
            source.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            profile = byond / 'prefix-main'
            target = profile / 'drive_c/windows/syswow64/d3d9.dll'
            with patch.object(e, 'BASE', base), patch.object(e, 'DATA', data), \
                    patch.object(e, 'BYOND', byond), patch.object(e, 'PREFIX', None), \
                    patch.object(wineenv, 'D3D9_PAYLOAD_SHA256', digest), \
                    patch.object(wineenv, 'ensure_gecko', return_value=[]), \
                    patch.object(wineenv, '_support_libs', return_value=[]), \
                    patch.object(wineenv, 'has_account', return_value=False), \
                    patch.object(e, 'webview', return_value=True):
                self.assertFalse(wineenv.d3d9_ready(profile=profile))
                result = wineenv.ensure_components(dict(e.DEFAULT), 1)
                self.assertTrue(target.is_file())
                self.assertEqual(target.read_bytes(), payload)
                self.assertTrue(wineenv.d3d9_ready(profile=profile))
                self.assertIn('d3d9.dll', result['libraries'])
                target.write_bytes(b'builtin')
                self.assertFalse(wineenv.d3d9_ready(profile=profile))
                self.assertTrue(wineenv.install_payload_d3d9(profile=profile))
                self.assertEqual(target.read_bytes(), payload)


    def test_cleans_legacy_font_additions_only_by_hash(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = root / 'data'
            byond = data / 'byond'
            prefix = byond / 'prefix-main'
            binary = prefix / 'drive_c/Program Files (x86)/BYOND/bin'
            fonts = prefix / 'drive_c/windows/Fonts'
            cache_dir = prefix / 'drive_c/users/player/Documents/BYOND/cache'
            for folder in (binary, fonts, cache_dir):
                folder.mkdir(parents=True)
            payload = {
                'smallr4.fnt': b'legacy-font',
                'Grand9K_Pixel.ttf': b'legacy-ttf',
            }
            for name, value in payload.items():
                (fonts / name).write_bytes(value)
            (fonts / 'keep.fnt').write_bytes(b'not ours')
            (binary / 'usp10.dll').write_bytes(b'legacy-usp10')
            (binary / 'other.dll').write_bytes(b'not ours')

            def record(name, data):
                import struct
                return (struct.pack('<I', 18 + len(name) + len(data)) + b'0' * 14
                        + struct.pack('<I', len(data)) + name.encode() + b'\0' + data)

            patched = record('interface/fonts/Grand9K_Pixel.ttf', b'legacy-ttf')
            cache = cache_dir / 'byond.rsc'
            cache.write_bytes(patched)
            system = prefix / 'system.reg'
            system.write_bytes(
                b'WINE REGISTRY Version 2\n'
                b'[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\Fonts] 1\n'
                b'"Grand9K Pixel (TrueType)"="C:\\\\windows\\\\Fonts\\\\Grand9K_Pixel.ttf"\n'
                b'"Spess Font (TrueType)"="C:\\\\windows\\\\Fonts\\\\SpessFont.ttf"\n'
                b'"Small Fonts 4pt Cyrillic"="C:\\\\windows\\\\Fonts\\\\smallr4.fnt"\n'
                b'"Keep"="C:\\\\windows\\\\Fonts\\\\keep.fnt"\n')
            user = prefix / 'user.reg'
            user.write_bytes(
                b'WINE REGISTRY Version 2\n'
                b'[Software\\\\Wine\\\\AppDefaults\\\\dreamseeker.exe\\\\DllOverrides] 1\n'
                b'"usp10"="native,builtin"\n'
                b'"other"="builtin"\n')
            hashes = {
                'smallr4.fnt': hashlib.sha256(payload['smallr4.fnt']).hexdigest(),
                'Grand9K_Pixel.ttf': hashlib.sha256(payload['Grand9K_Pixel.ttf']).hexdigest(),
            }
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'PREFIX', None), patch.object(e, 'running', return_value=0), \
                    patch.object(wineenv, 'LEGACY_FONT_FILES', hashes), \
                    patch.object(wineenv, 'LEGACY_USP10_SHA',
                                 hashlib.sha256(b'legacy-usp10').hexdigest()):
                removed = wineenv.cleanup_legacy_fonts(1)
            self.assertIn('fonts/smallr4.fnt', removed)
            self.assertIn('fonts/Grand9K_Pixel.ttf', removed)
            self.assertIn('bin/usp10.dll', removed)
            self.assertIn('cache/byond.rsc', removed)
            self.assertFalse((fonts / 'smallr4.fnt').exists())
            self.assertFalse((fonts / 'Grand9K_Pixel.ttf').exists())
            self.assertTrue((fonts / 'keep.fnt').exists())
            self.assertFalse((binary / 'usp10.dll').exists())
            self.assertTrue((binary / 'other.dll').exists())
            self.assertFalse(cache.exists())
            self.assertNotIn(b'msserif', system.read_bytes())
            self.assertNotIn(b'smallr4.fnt', system.read_bytes())
            self.assertNotIn(b'Grand9K_Pixel.ttf', system.read_bytes())
            self.assertNotIn(b'SpessFont.ttf', system.read_bytes())
            self.assertIn(b'keep.fnt', system.read_bytes())
            self.assertNotIn(b'usp10', user.read_bytes())
            self.assertIn(b'"other"="builtin"', user.read_bytes())

    def test_prefix_environment_controls(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            conf = dict(e.DEFAULT, byond_version='516.1694')
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'running', return_value=0), patch.object(e, 'check_reg', return_value=False), \
                    patch.object(e, 'LAYOUT', {}), patch.object(e, 'PREFIX', None):
                e.save(conf)
                custom = Path(d) / 'own-prefix'
                self.assertEqual(wineenv.set_prefix(str(custom)), custom)
                self.assertTrue(e.profile() == custom)
                self.assertIn('prefixes', json_load(data / 'layout.json'))
                webview = custom / 'drive_c/Program Files (x86)/Microsoft/EdgeWebView/Application/1/msedgewebview2.exe'
                webview.parent.mkdir(parents=True)
                webview.write_bytes(b'x')
                status = wineenv.prefix_status(conf)
                self.assertTrue(status['exists'])
                self.assertTrue(status['webview'])
                for bad in ('relative/path', '/', ''):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        wineenv.set_prefix(bad)
                file_path = Path(d) / 'file'
                file_path.write_text('x')
                with self.assertRaises(ValueError):
                    wineenv.set_prefix(str(file_path))
                wineenv.set_prefix(None)
                self.assertEqual(e.profile(), byond / 'prefix-main')
                self.assertNotIn('prefixes', json_load(data / 'layout.json'))
                with patch.object(e, 'running', return_value=123):
                    with self.assertRaisesRegex(RuntimeError, 'закрой BYOND'):
                        wineenv.set_prefix(str(custom))

    def test_wine_console_and_tools(self):
        wine = Path('/fake/bin/wine')
        server = Path('/fake/bin/wineserver')
        bins = {'wine': wine, 'server': server, 'bin': wine.parent}
        env = {'WINEPREFIX': '/tmp/prefix'}
        with patch.object(wineenv, '_wine_tool_env', return_value=(env, bins)):
            with patch.object(wineenv, '_terminal', return_value=['/usr/bin/xterm', '-e']), \
                    patch.object(wineenv.sp, 'Popen') as popen:
                self.assertEqual(wineenv.open_console(1, e.DEFAULT), 'terminal')
                cmd = popen.call_args.args[0]
                self.assertEqual(cmd, ['/usr/bin/xterm', '-e', str(wine), 'cmd.exe'])
                self.assertEqual(popen.call_args.kwargs['env'], env)
            with patch.object(wineenv, '_terminal', return_value=None), \
                    patch.object(wineenv.sp, 'Popen') as popen:
                self.assertEqual(wineenv.open_console(1, e.DEFAULT), 'wineconsole')
                self.assertEqual(popen.call_args.args[0], [str(wine), 'wineconsole.exe', 'cmd.exe'])
            with patch.object(wineenv.sp, 'Popen') as popen:
                wineenv.open_tool(1, e.DEFAULT, 'winecfg.exe')
                self.assertEqual(popen.call_args.args[0], [str(wine), 'winecfg.exe'])
            with patch.object(wineenv.sp, 'Popen', side_effect=OSError('no display')):
                with self.assertRaisesRegex(RuntimeError, 'winecfg.exe'):
                    wineenv.open_tool(1, e.DEFAULT, 'winecfg.exe')

    def test_manual_byond_install_file(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            installer = Path(d) / 'byond-installer.exe'
            installer.write_bytes(b'MZ' + b'0' * 120000)
            def fake_run(cmd, **kwargs):
                out = Path(next(arg[2:] for arg in cmd if arg.startswith('-o')))
                (out / 'bin').mkdir(parents=True)
                (out / 'cfg').mkdir()
                for name in ('byond.exe', 'dreamseeker.exe', 'byondcore.dll', 'byondext.dll',
                             'byondwin.dll', 'fmodex.dll'):
                    (out / 'bin' / name).write_bytes(b'z' * 1200)
                (out / 'cfg' / 'byond.txt').write_text('ok')
                return SimpleNamespace(returncode=0, stderr='')
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(wineenv.shutil, 'which', return_value='/usr/bin/7z'), \
                    patch.object(wineenv.sp, 'run', side_effect=fake_run):
                target = wineenv.install_byond_file('515.1644', str(installer))
            self.assertEqual(target, byond / 'versions/515.1644')
            self.assertTrue((target / 'bin/dreamseeker.exe').is_file())
            bad = Path(d) / 'bad.exe'
            bad.write_text('not an installer')
            for version, path in [('515.1644', bad), ('515.1644', Path(d) / 'missing.exe'),
                                  ('bad', installer), ('516.1694', bad)]:
                with self.subTest(version=version, path=path), self.assertRaises(ValueError):
                    wineenv.install_byond_file(version, str(path))

    def test_launch_browser_compatibility(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            conf = dict(e.DEFAULT, byond_version='515.1644', web_engine='auto')
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'running', return_value=0), patch.object(e, 'wine_ok', return_value=True), \
                    patch.object(e, 'check_reg', return_value=True), patch.object(e, 'webview', return_value=False), \
                    patch.object(e, 'LAYOUT', {}), patch.object(e, 'PREFIX', None), \
                    patch.object(launch.bundle, 'available', return_value=False):
                app_tree(e.profile(2), loader=False)
                e.save(conf)
                info = launch.status(2)
                self.assertTrue(info['checks']['BYOND · Dream Seeker'])
                self.assertTrue(info['checks']['Браузер IE'])
                self.assertNotIn('Браузер WebView2', info['checks'])
                e.save(dict(conf, web_engine='chromium'))
                info = launch.status(2)
                self.assertFalse(info['checks']['Браузер WebView2'])
                e.save(dict(conf, byond_version='516.1694', web_engine='auto'))
                info = launch.status(2)
                self.assertFalse(info['checks']['BYOND · Dream Seeker'])
                self.assertFalse(info['checks']['Браузер WebView2'])

    def test_ui_environment_controls(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.object(e, 'running', return_value=0), patch.object(e, 'check_reg', return_value=False), \
                    patch.object(e, 'LAYOUT', {}), patch.object(e, 'PREFIX', None), \
                    patch.object(main.Window, 'refresh'):
                self.app = main.QApplication.instance() or main.QApplication([])
                window = main.Window()
                self.addCleanup(window.close)
                self.assertEqual(window.web_engine_select.currentData(), 'auto')
                window.web_engine_select.setCurrentIndex(window.web_engine_select.findData('ie'))
                self.assertEqual(e.load()['web_engine'], 'ie')
                self.assertIn('incompatible', window.wine_note.text())
                self.assertNotIn('cyrillic_fonts', window.controls)
                window.wine_egl_select.setCurrentIndex(window.wine_egl_select.findData('on'))
                self.assertEqual(e.load()['wine_egl'], 'on')
                custom = Path(d) / 'custom'
                window.prefix_path.setText(str(custom))
                window.save_prefix_path()
                self.assertEqual(e.profile(), custom)
                self.assertIn('custom path', window.prefix_note.text())
                window.reset_prefix_path()
                self.assertEqual(e.profile(), byond / 'prefix-main')
                self.assertIn('default path', window.prefix_note.text())

    def test_status_and_ui_drop_memory(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(e, 'DATA', Path(d)), \
                    patch.object(e, 'BYOND', Path(d) / 'byond'), \
                    patch.object(e, 'running', return_value=0), \
                    patch.object(e, 'wine_ok', return_value=True), \
                    patch.object(e, 'check_reg', return_value=True), \
                    patch.object(e, 'webview', return_value=True), \
                    patch.object(launch.bundle, 'available', return_value=False), \
                    patch.object(launch.sp, 'check_output', return_value=''):
                info = launch.status(2)
            self.assertNotIn('ram', info)
            self.app = main.QApplication.instance() or main.QApplication([])
            with patch.object(e, 'DATA', Path(d)), \
                    patch.object(e, 'BYOND', Path(d) / 'byond'), \
                    patch.object(main.Window, 'refresh'):
                window = main.Window()
                self.addCleanup(window.close)
                self.assertFalse(hasattr(window, 'quick'))
                self.assertFalse(hasattr(window, 'tags'))
                self.assertEqual(window.settings_targets, [1, 5, 7, 6, 4, 8, 2])
                self.assertEqual([b.text() for b in window.settings_tabs.buttons()],
                                 ['Interface', 'Graphics', 'Environment', 'Compatibility', 'Proxy', 'Logs', 'Diagnostics'])
                self.assertTrue(hasattr(window, 'wine_select'))
                self.assertTrue(hasattr(window, 'byond_select'))
                self.assertTrue(hasattr(window, 'web_engine_select'))
                self.assertTrue(hasattr(window, 'wine_egl_select'))
                self.assertTrue(hasattr(window, 'prefix_path'))
                self.assertFalse(hasattr(window, 'prefix_profile'))
                self.assertTrue(hasattr(window, 'prefix_console'))
                self.assertTrue(hasattr(window, 'byond_install_file'))
                self.assertEqual(window.wine_env_edit.toPlainText(), '')
                window.switch(7)
                self.assertEqual(window.pages.currentIndex(), 7)
                self.assertEqual(window.settings_tabs.button(2).text(), 'Environment')
                self.assertTrue(window.settings_tabs.button(2).isChecked())
                window.last = dict(checks={'A': True}, ping=12)
                window.report()
                self.assertNotIn('RAM', main.QApplication.clipboard().text())


if __name__ == '__main__':
    unittest.main()
