"""Fallback downloads using browser TLS impersonation, then a headless browser."""
import json
import os
import shutil
import signal
import subprocess as sp
import tempfile
import time
from pathlib import Path

BROWSERS = ('firefox', 'firefox-esr', 'librewolf')


def find_browser():
    override = os.environ.get('BYONIX_BROWSER')
    if override:
        return override if Path(override).is_file() or shutil.which(override) else None
    for name in BROWSERS:
        path = shutil.which(name)
        if path:
            return path
    return None


def _complete_file(folder, size):
    try:
        entries = list(folder.iterdir())
    except OSError:
        return None
    if any(path.name.endswith('.part') for path in entries):
        return None
    files = [path for path in entries if path.is_file() and path.stat().st_size > 0]
    if not files:
        return None
    if size:
        matching = [path for path in files if path.stat().st_size == size]
        return matching[0] if matching else None
    return max(files, key=lambda path: path.stat().st_size)


def _stop(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        process.wait(timeout=3)
    except sp.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            process.wait(timeout=2)
        except sp.TimeoutExpired:
            pass


def _cffi_download(url, dest, timeout, size):
    try:
        from curl_cffi import requests
    except ImportError:
        return False
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.name + '.cffi')
    temp.unlink(missing_ok=True)
    deadline = time.monotonic() + timeout
    response = None
    try:
        response = requests.get(url, impersonate='firefox',
                                timeout=min(30, max(5, timeout)), stream=True)
        response.raise_for_status()
        total = 0
        with temp.open('wb') as output:
            for chunk in response.iter_content(1024 * 1024):
                if time.monotonic() >= deadline:
                    raise TimeoutError('Download timeout')
                if chunk:
                    output.write(chunk)
                    total += len(chunk)
        if size and total != size:
            raise ValueError('Downloaded size mismatch')
        os.replace(temp, dest)
        return True
    except Exception:
        return False
    finally:
        if response is not None:
            close = getattr(response, 'close', None)
            if close is not None:
                close()
        temp.unlink(missing_ok=True)


def download(url, dest, timeout=300, size=None):
    dest = Path(dest)
    if _cffi_download(url, dest, timeout, size):
        return dest
    browser = find_browser()
    if not browser:
        raise RuntimeError('Install curl_cffi or Firefox for the fallback download.')
    with tempfile.TemporaryDirectory(prefix='byonix-download-',
                                     ignore_cleanup_errors=True) as work:
        work = Path(work)
        profile = work / 'profile'
        downloads = work / 'downloads'
        profile.mkdir(mode=0o700)
        downloads.mkdir(mode=0o700)
        prefs = {
            'browser.download.folderList': 2,
            'browser.download.dir': str(downloads),
            'browser.download.useDownloadDir': True,
            'browser.download.always_ask_before_handling_new_types': False,
            'browser.helperApps.neverAsk.saveToDisk': (
                'application/x-msdownload,application/octet-stream,'
                'application/x-msdos-program,application/exe,'
                'application/vnd.microsoft.portable-executable'),
            'browser.download.manager.showWhenStarting': False,
            'browser.download.manager.focusWhenStarting': False,
            'browser.download.alwaysOpenPanel': False,
            'browser.shell.checkDefaultBrowser': False,
            'browser.startup.homepage_override.mstone': 'ignore',
            'browser.aboutwelcome.enabled': False,
            'browser.sessionstore.resume_from_crash': False,
        }
        lines = [f'user_pref({json.dumps(key)}, {json.dumps(value)});'
                 for key, value in prefs.items()]
        (profile / 'user.js').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        env = dict(os.environ, MOZ_HEADLESS='1')
        command = [browser, '--headless', '--no-remote', '--profile', str(profile), url]
        process = sp.Popen(command, stdin=sp.DEVNULL, stdout=sp.DEVNULL,
                           stderr=sp.DEVNULL, start_new_session=True, env=env)
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                complete = _complete_file(downloads, size)
                if complete is not None:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.unlink(missing_ok=True)
                    shutil.move(str(complete), str(dest))
                    return dest
                if process.poll() is not None:
                    complete = _complete_file(downloads, size)
                    if complete is not None:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.unlink(missing_ok=True)
                        shutil.move(str(complete), str(dest))
                        return dest
                    raise RuntimeError('Firefox download failed.')
                time.sleep(0.5)
            raise RuntimeError('Firefox download timed out.')
        finally:
            _stop(process)
