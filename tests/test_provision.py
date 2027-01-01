import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import engine as e
import provision
import wineenv


class Provision(unittest.TestCase):
    def test_browser_headers_in_curl_arguments(self):
        command = provision._curl_base()
        self.assertIn('--http1.1', command)
        self.assertIn('--user-agent', command)
        self.assertIn('Accept: text/html', command[command.index('-H') + 1])
        self.assertIn('Accept-Language:', command[command.index('-H', command.index('-H') + 1) + 1])

    def test_manual_info_names_exact_paths_hashes_and_links(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            with patch.object(e, 'DATA', data), patch.object(e, 'BASE', data / 'base'):
                info = provision.manual_info(
                    ['BYOND', 'Visual C++/DirectX'], dict(e.DEFAULT, byond_version='516.1694'))
        byond = next(item for item in info if item['name'] == 'BYOND')
        byond_url = byond['files'][0]['url']
        self.assertEqual(byond_url,
                         'https://www.byond.com/download/build/516/516.1694_byond.exe')
        self.assertEqual(byond['files'][0]['filename'], '516.1694_byond.exe')
        self.assertEqual(byond['files'][0]['sha256'],
                         'b58c6fd032db5004834fb9a2d86b681abea41fd7ad856703a716c913c91b3dc5')
        self.assertEqual(byond['paths'], [data / 'downloads/516.1694_byond.exe'])
        vc = next(item for item in info if item['name'] == 'Visual C++')
        self.assertEqual(vc['files'][0]['filename'], provision.VC_NAME)
        self.assertEqual(vc['paths'], [data / 'downloads/vc_redist.x86.exe'])
        self.assertTrue(byond_url)

    def test_missing_on_empty_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(e, 'DATA', Path(d)), patch.object(e, 'BYOND', Path(d) / 'byond'), \
                    patch.object(e, 'PREFIX', Path(d) / 'prefix'):
                missing = provision.missing(dict(e.DEFAULT, byond_version='516.1694'), 1)
        self.assertEqual(missing, ['BYOND', 'Wine Gecko', 'WebView2', 'Visual C++/DirectX'])

    def test_directx_installs_payload_d3d9_and_requires_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            prefix = root / 'prefix-main'
            windows = prefix / 'drive_c/windows/syswow64'
            windows.mkdir(parents=True)
            for name in ('mfc140u.dll', 'd3dx9_43.dll', 'd3dcompiler_43.dll'):
                (windows / name).write_bytes(b'x')
            with patch.object(e, 'BYOND', root / 'byond'), patch.object(e, 'PREFIX', prefix):
                with patch.object(wineenv, 'd3d9_ready', return_value=False):
                    self.assertFalse(provision._libs_ready(1))
                    with patch.object(provision, '_byond_ready', return_value=True), \
                            patch.object(wineenv, 'gecko_ready', return_value=True), \
                            patch.object(wineenv, 'effective_browser', return_value='ie'):
                        self.assertIn('Visual C++/DirectX', provision.missing(dict(e.DEFAULT), 1))
                with patch.object(wineenv, 'd3d9_ready', return_value=True):
                    self.assertTrue(provision._libs_ready(1))
                with patch.object(provision, '_find', return_value=None), \
                        patch.object(wineenv, 'install_payload_d3d9', return_value=True) as install:
                    self.assertEqual(provision._directx(dict(e.DEFAULT), 1), ['d3d9.dll'])
                    install.assert_called_once_with(1)

    def test_legacy_byond_update_is_reported_and_manual_target_uses_new_version(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(e, 'DATA', Path(d)), patch.object(e, 'BYOND', Path(d) / 'byond'), \
                    patch.object(provision, '_byond_ready', return_value=True), \
                    patch.object(wineenv, 'gecko_ready', return_value=True), \
                    patch.object(e, 'webview', return_value=True), \
                    patch.object(provision, '_libs_ready', return_value=True):
                conf = dict(e.DEFAULT, byond_version='516.1688')
                self.assertEqual(provision.missing(conf, 1), ['BYOND'])
                info = provision.manual_info(['BYOND'], conf)
                self.assertEqual(info[0]['files'][0]['filename'], '516.1694_byond.exe')
                self.assertEqual(info[0]['files'][0]['url'],
                                 'https://www.byond.com/download/build/516/516.1694_byond.exe')

    def test_ensure_runs_legacy_byond_migration(self):
        with patch.object(wineenv, 'migrate_byond', return_value='516.1694'), \
                patch.object(provision, '_byond_ready', return_value=True), \
                patch.object(wineenv, 'gecko_ready', return_value=True), \
                patch.object(wineenv, 'effective_browser', return_value='ie'), \
                patch.object(provision, '_libs_ready', return_value=True), \
                patch.object(provision, '_install_byond') as byond_install, \
                patch.object(provision, 'install_gecko') as gecko, \
                patch.object(provision, 'install_vc') as vc:
            result = provision.ensure(dict(e.DEFAULT, byond_version='516.1688'), 1)
        self.assertTrue(result['ok'])
        self.assertIn('BYOND update', result['installed'])
        self.assertEqual(result['missing'], [])
        byond_install.assert_called_once()
        gecko.assert_called_once()
        vc.assert_called_once()

    def test_cached_download_avoids_network(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            cache = data / 'downloads'
            cache.mkdir()
            payload = cache / 'component.bin'
            payload.write_bytes(b'cached')
            sha = hashlib.sha256(b'cached').hexdigest()
            with patch.object(e, 'DATA', data), patch.object(provision.sp, 'run') as run:
                self.assertEqual(provision._download('component.bin', 'https://example.invalid/file', sha), payload)
                run.assert_not_called()

    def test_manual_file_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            vc = root / 'vc_redist.x86.exe'
            vc.write_bytes(b'MZ')
            gecko = root / 'wine-gecko-2.47.4-x86.msi'
            gecko.write_bytes(b'msi')
            with patch.object(e, 'DATA', root), patch.object(provision, 'install_vc_file') as install_vc, \
                    patch.object(provision, 'install_gecko_file') as install_gecko:
                self.assertEqual(provision.install_file(vc), 'Visual C++')
                self.assertEqual(provision.install_file(gecko), 'Wine Gecko')
            install_vc.assert_called_once()
            install_gecko.assert_called_once()

    def test_download_resumes_range_and_handles_full_response(self):
        with tempfile.TemporaryDirectory() as d:
            part = Path(d) / 'file.part'
            part.write_bytes(b'abc')
            calls = []

            def fake(cmd, timeout=None):
                calls.append(cmd)
                headers = Path(cmd[cmd.index('--dump-header') + 1])
                attempt = Path(cmd[cmd.index('-o') + 1])
                if len(calls) == 1:
                    self.assertEqual(cmd[cmd.index('--range') + 1], '3-')
                    headers.write_text('HTTP/1.1 206 Partial Content\r\n\r\n')
                    attempt.write_bytes(b'def')
                else:
                    headers.write_text('HTTP/1.1 200 OK\r\n\r\n')
                    attempt.write_bytes(b'abcdef')
                return SimpleNamespace(returncode=0)

            with patch.object(provision.sp, 'run', side_effect=fake):
                provision._download_single('https://example.invalid/file', part, 6, True)
            self.assertEqual(part.read_bytes(), b'abcdef')
            self.assertFalse(Path(str(part) + '.attempt').exists())
            self.assertFalse(Path(str(part) + '.headers').exists())

            part.write_bytes(b'abc')
            calls.clear()

            def ignored(cmd, timeout=None):
                calls.append(cmd)
                headers = Path(cmd[cmd.index('--dump-header') + 1])
                attempt = Path(cmd[cmd.index('-o') + 1])
                headers.write_text('HTTP/1.1 200 OK\r\n\r\n')
                attempt.write_bytes(b'ABCDEF')
                return SimpleNamespace(returncode=0)

            with patch.object(provision.sp, 'run', side_effect=ignored):
                provision._download_single('https://example.invalid/file', part, 6, True)
            self.assertEqual(part.read_bytes(), b'ABCDEF')

    def test_range_download_rejects_missing_partial_status(self):
        with tempfile.TemporaryDirectory() as d:
            part = Path(d) / 'chunk'
            calls = []

            def fake(cmd, timeout=None):
                calls.append(cmd)
                headers = Path(cmd[cmd.index('--dump-header') + 1])
                attempt = Path(cmd[cmd.index('-o') + 1])
                if len(calls) == 1:
                    self.assertEqual(cmd[cmd.index('--range') + 1], '3-5')
                    self.assertEqual(cmd[cmd.index('--max-filesize') + 1], '3')
                    headers.write_text('HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n')
                    attempt.write_bytes(b'abcdef')
                else:
                    headers.write_text(
                        'HTTP/1.1 206 Partial Content\r\n'
                        'Content-Range: bytes 3-5/6\r\n\r\n')
                    attempt.write_bytes(b'def')
                return SimpleNamespace(returncode=0)

            with patch.object(provision.sp, 'run', side_effect=fake):
                provision._download_range('https://example.invalid/file', 3, 5, part, total=6)
            self.assertEqual(part.read_bytes(), b'def')
            self.assertFalse(Path(str(part) + '.attempt').exists())
            self.assertFalse(Path(str(part) + '.headers').exists())

    def test_range_download_rejects_wrong_content_range(self):
        with tempfile.TemporaryDirectory() as d:
            part = Path(d) / 'chunk'

            def bad_range(cmd, timeout=None):
                headers = Path(cmd[cmd.index('--dump-header') + 1])
                attempt = Path(cmd[cmd.index('-o') + 1])
                headers.write_text(
                    'HTTP/1.1 206 Partial Content\r\n'
                    'Content-Range: bytes 0-2/6\r\n\r\n')
                attempt.write_bytes(b'abc')
                return SimpleNamespace(returncode=0)

            with patch.object(provision.sp, 'run', side_effect=bad_range):
                with self.assertRaisesRegex(RuntimeError, 'части файла'):
                    provision._download_range('https://example.invalid/file', 3, 5, part, total=6, attempts=2)
            self.assertFalse(part.exists())
            self.assertFalse(Path(str(part) + '.attempt').exists())
            self.assertFalse(Path(str(part) + '.headers').exists())

    def test_download_timeout_replaces_partial_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            part = Path(d) / 'file.part'
            part.write_bytes(b'abc')
            calls = []

            def fake(cmd, timeout=None):
                calls.append(cmd)
                headers = Path(cmd[cmd.index('--dump-header') + 1])
                attempt = Path(cmd[cmd.index('-o') + 1])
                if len(calls) == 1:
                    headers.write_text('HTTP/1.1 200 OK\r\n\r\n')
                    attempt.write_bytes(b'abcde')
                    raise provision.sp.TimeoutExpired(cmd, timeout)
                self.assertEqual(cmd[cmd.index('--range') + 1], '5-')
                headers.write_text('HTTP/1.1 206 Partial Content\r\n\r\n')
                attempt.write_bytes(b'f')
                return SimpleNamespace(returncode=0)

            with patch.object(provision.sp, 'run', side_effect=fake):
                provision._download_single('https://example.invalid/file', part, 6, True)
            self.assertEqual(part.read_bytes(), b'abcdef')

    def test_webview_update_download_failure_keeps_old_runtime(self):
        with patch.object(e, 'webview_version', return_value='109.0.1518.78'), \
                patch.object(provision, '_find', return_value=None), \
                patch.object(provision, '_download', side_effect=RuntimeError('offline')), \
                patch.object(provision, '_run_wine') as run:
            self.assertFalse(provision.install_webview2(dict(e.DEFAULT), 1))
            run.assert_not_called()

    def test_webview_update_downloads_installer(self):
        version = {'value': '109.0.1518.78'}
        installer = Path('/tmp/MicrosoftEdgeWebView2RuntimeInstallerX64.exe')

        def current(mode=None):
            return version['value']

        def install(conf, mode, args, timeout=900):
            version['value'] = '159.0.4402.78'
            return SimpleNamespace(returncode=0)

        with patch.object(e, 'webview_version', side_effect=current), \
                patch.object(provision, '_find', return_value=None), \
                patch.object(provision, '_download', return_value=installer) as download, \
                patch.object(provision, '_run_wine', side_effect=install):
            self.assertTrue(provision.install_webview2(dict(e.DEFAULT), 1))
            download.assert_called_once_with(provision.WEBVIEW2_FULL_NAME, provision.WEBVIEW2_FULL_URL)

    def test_webview_update_uses_cached_installer(self):
        version = {'value': '109.0.1518.78'}
        installer = Path('/tmp/MicrosoftEdgeWebView2RuntimeInstallerX64.exe')

        def current(mode=None):
            return version['value']

        def install(conf, mode, args, timeout=900):
            version['value'] = '159.0.4402.78'
            self.assertEqual(args, [str(installer), '/silent', '/install'])
            return SimpleNamespace(returncode=0)

        with patch.object(e, 'webview_version', side_effect=current), \
                patch.object(provision, '_find', return_value=installer), \
                patch.object(provision, '_run_wine', side_effect=install):
            self.assertTrue(provision.install_webview2(dict(e.DEFAULT), 1))

    def test_webview_outdated_compares_versions(self):
        with patch.object(provision.wineenv, 'effective_browser', return_value='chromium'):
            for value, expected in [('109.0.1518.78', True), ('153.0.4234.46', False),
                                    ('159.0.4402.78', False), ('', False)]:
                with self.subTest(value=value), patch.object(e, 'webview_version', return_value=value):
                    self.assertEqual(provision.webview_outdated(dict(e.DEFAULT), 1), expected)

    def test_lite_install_skips_byond_downloads(self):
        import setup_byonix as s
        import warnings
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = root / 'data'
            dest = data / 'app'
            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', data / 'byond'), \
                    patch.object(s, 'shortcuts', return_value={}), patch.object(s, 'graphics', return_value='DXVK'), \
                    patch.object(s, 'artifact') as artifact:
                def runtime(stage, sing):
                    (stage / 'main.py').write_text('launcher')
                with patch.object(s, 'runtime', side_effect=runtime), warnings.catch_warnings():
                    warnings.simplefilter('ignore', ResourceWarning)
                    s.install(SimpleNamespace(prefix=dest, offline=False, sources=None,
                                              no_desktop=True, desktop=False, no_sing_box=True))
            self.assertTrue((dest / 'main.py').is_file())
            self.assertTrue((dest / '.byonix-install').is_file())
            self.assertFalse((data / 'byond').exists())
            artifact.assert_not_called()


if __name__ == '__main__':
    unittest.main()
