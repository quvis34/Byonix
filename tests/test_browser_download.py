import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import browser_download
import engine as e
import provision
import setup_byonix
import wineenv


class FakeProcess:
    def __init__(self, pid=424242):
        self.pid = pid

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0


class BrowserDownload(unittest.TestCase):
    def test_complete_file_requires_no_part_and_matching_size(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            final = folder / 'file.exe'
            part = folder / 'file.exe.part'
            final.write_bytes(b'abcd')
            self.assertEqual(browser_download._complete_file(folder, 4), final)
            part.write_bytes(b'x')
            self.assertIsNone(browser_download._complete_file(folder, 4))
            part.unlink()
            final.write_bytes(b'')
            self.assertIsNone(browser_download._complete_file(folder, 0))
            self.assertIsNone(browser_download._complete_file(folder, 5))
            self.assertIsNone(browser_download._complete_file(folder, None))

    def test_download_uses_profile_and_moves_completed_file(self):
        seen = {}

        def fake_popen(command, **kwargs):
            seen['command'] = command
            seen['kwargs'] = kwargs
            profile = Path(command[command.index('--profile') + 1])
            seen['prefs'] = (profile / 'user.js').read_text()
            downloads = profile.parent / 'downloads'
            (downloads / '516.1694_byond.exe').write_bytes(b'payload')
            return FakeProcess()

        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / 'out.bin'
            with patch.dict(os.environ, {'BYONIX_BROWSER': '/usr/bin/firefox'}), \
                    patch.object(browser_download, '_cffi_download', return_value=False), \
                    patch.object(browser_download.sp, 'Popen', side_effect=fake_popen), \
                    patch.object(browser_download.os, 'killpg') as killpg:
                result = browser_download.download(
                    'https://example.invalid/516.1694_byond.exe', dest, timeout=5, size=7)
            self.assertEqual(result, dest)
            self.assertEqual(dest.read_bytes(), b'payload')
            command = seen['command']
            self.assertEqual(command[0], '/usr/bin/firefox')
            self.assertIn('--headless', command)
            self.assertIn('--no-remote', command)
            self.assertIn('--profile', command)
            self.assertEqual(command[-1], 'https://example.invalid/516.1694_byond.exe')
            self.assertIn('browser.download.dir', seen['prefs'])
            self.assertIn('browser.helperApps.neverAsk.saveToDisk', seen['prefs'])
            self.assertTrue(seen['kwargs']['start_new_session'])
            killpg.assert_called_once()

    def test_cffi_download_streams_file(self):
        seen = {}

        class Response:
            def __init__(self):
                self.closed = False

            def __enter__(self):
                return self

            def close(self):
                self.closed = True

            def raise_for_status(self):
                return None

            def iter_content(self, size):
                yield b'ab'
                yield b'cd'

        def fake_get(url, **kwargs):
            seen['url'] = url
            seen['kwargs'] = kwargs
            return Response()

        fake_module = SimpleNamespace(requests=SimpleNamespace(get=fake_get))
        with tempfile.TemporaryDirectory() as d, \
                patch.dict(sys.modules, {'curl_cffi': fake_module}), \
                patch.object(browser_download.shutil, 'which', return_value=None):
            dest = Path(d) / 'out.bin'
            result = browser_download.download('https://example.invalid/file', dest, size=4)
            self.assertEqual(result, dest)
            self.assertEqual(dest.read_bytes(), b'abcd')
            self.assertEqual(seen['kwargs']['impersonate'], 'firefox')
            self.assertTrue(seen['kwargs']['stream'])
            self.assertFalse(Path(str(dest) + '.cffi').exists())

    def test_find_browser_prefers_override(self):
        with patch.dict(os.environ, {'BYONIX_BROWSER': '/missing/firefox'}), \
                patch.object(browser_download.shutil, 'which',
                             side_effect=lambda name: '/usr/bin/firefox' if name == 'firefox' else None):
            self.assertIsNone(browser_download.find_browser())
        with patch.dict(os.environ, {'BYONIX_BROWSER': '/opt/firefox'}), \
                patch.object(browser_download.Path, 'is_file', return_value=True), \
                patch.object(browser_download.shutil, 'which', return_value=None):
            self.assertEqual(browser_download.find_browser(), '/opt/firefox')

    def test_provision_falls_back_to_browser_after_curl_failure(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            payload = b'payload'
            sha = hashlib.sha256(payload).hexdigest()

            def fake_browser(url, dest, **kwargs):
                Path(dest).write_bytes(payload)
                return Path(dest)

            with patch.object(e, 'DATA', data), \
                    patch.object(provision, '_remote_info', return_value=(len(payload), False)), \
                    patch.object(provision, '_download_single', side_effect=RuntimeError('stalled')) as single, \
                    patch.object(provision.browser_download, 'download', side_effect=fake_browser) as browser:
                result = provision._download('component.bin', 'https://example.invalid/file', sha)
            self.assertEqual(result, data / 'downloads/component.bin')
            self.assertEqual(result.read_bytes(), payload)
            self.assertEqual(single.call_args.kwargs['attempts'], 2)
            browser.assert_called_once()

    def test_provision_reports_original_failure_when_browser_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(e, 'DATA', Path(d)), \
                    patch.object(provision, '_remote_info', return_value=(0, False)), \
                    patch.object(provision, '_download_single', side_effect=RuntimeError('stalled')), \
                    patch.object(provision.browser_download, 'download', side_effect=RuntimeError('no browser')):
                with self.assertRaisesRegex(RuntimeError, 'Не удалось скачать component'):
                    provision._download('component.bin', 'https://example.invalid/file')
            self.assertFalse((Path(d) / 'downloads/component.bin.part').exists())

    def test_byond_install_falls_back_to_browser_after_curl_failure(self):
        build = dict(wineenv.BYOND_BUILDS['516.1694'])
        payload = b'MZ' + b'x' * 120000
        fake = dict(build, sha256=hashlib.sha256(payload).hexdigest(), size=len(payload))
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / 'data'
            byond = Path(d) / 'byond'

            def fake_run(command, **kwargs):
                Path(command[command.index('-o') + 1]).write_bytes(b'partial')
                return SimpleNamespace(returncode=28, stderr='')

            def fake_browser(url, dest, **kwargs):
                Path(dest).write_bytes(payload)
                return Path(dest)

            with patch.object(e, 'DATA', data), patch.object(e, 'BYOND', byond), \
                    patch.dict(wineenv.BYOND_BUILDS, {'516.1694': fake}), \
                    patch.object(wineenv.shutil, 'which', return_value='/usr/bin/curl'), \
                    patch.object(wineenv.sp, 'run', side_effect=fake_run), \
                    patch.object(wineenv.browser_download, 'download', side_effect=fake_browser) as browser, \
                    patch.object(wineenv, '_extract_byond', return_value=byond / 'versions/516.1694'):
                target = wineenv.install_byond('516.1694')
            self.assertEqual(target, byond / 'versions/516.1694')
            browser.assert_called_once()
            self.assertEqual((data / 'downloads/516.1694_byond.exe').read_bytes(), payload)

    def test_setup_artifact_falls_back_to_browser_after_curl_failure(self):
        payload = b'installer'
        sha = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sources = root / 'sources'
            cache = root / 'cache'
            options = SimpleNamespace(sources=sources, offline=False)

            def fake_run(command, **kwargs):
                Path(command[command.index('-o') + 1]).write_bytes(b'partial')
                return SimpleNamespace(returncode=28)

            def fake_browser(url, dest, **kwargs):
                Path(dest).write_bytes(payload)
                return Path(dest)

            with patch.dict(setup_byonix.SOURCES, {'test.bin': (sha, 'https://example.invalid/test.bin')}), \
                    patch.object(setup_byonix, 'xdg_dir', return_value=None), \
                    patch.object(setup_byonix.sp, 'run', side_effect=fake_run), \
                    patch.object(setup_byonix.browser_download, 'download', side_effect=fake_browser) as browser:
                result = setup_byonix.artifact('test.bin', options, cache)
            self.assertEqual(result, cache / 'test.bin')
            self.assertEqual(result.read_bytes(), payload)
            browser.assert_called_once()


if __name__ == '__main__':
    unittest.main()
