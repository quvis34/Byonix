"""Download and install the runtime pieces that are not part of the launcher."""
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path

import browser_download
import engine as e
import i18n
import wineenv

BYOND_VERSION = wineenv.DEFAULT_BYOND
VC_NAME = 'vc_redist.x86.exe'
VC_SHA = '0c09f2611660441084ce0df425c51c11e147e6447963c3690f97e0b25c55ed64'
VC_URL = ('https://download.visualstudio.microsoft.com/download/pr/'
          '3d45ef10-4d79-4d96-ba6f-3b0615ee9602/'
          '0C09F2611660441084CE0DF425C51C11E147E6447963C3690F97E0B25C55ED64/'
          'VC_redist.x86.exe')
WEBVIEW2_NAME = 'MicrosoftEdgeWebview2Setup.exe'
WEBVIEW2_URL = 'https://go.microsoft.com/fwlink/?linkid=2124703'
WEBVIEW2_FULL_NAME = 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe'
WEBVIEW2_FULL_URL = 'https://go.microsoft.com/fwlink/?linkid=2124701'
WEBVIEW2_MIN = (153, 0, 0, 0)
GECKO_VERSION = wineenv.GECKO_VERSION
GECKO_URL = 'https://dl.winehq.org/wine/wine-gecko/{version}/wine-gecko-{version}-{arch}.msi'
GECKO_SHA = {
    'x86': '26cecc47706b091908f7f814bddb074c61beb8063318e9efc5a7f789857793d6',
    'x86_64': 'e590b7d988a32d6aa4cf1d8aa3aa3d33766fdd4cf4c89c2dcc2095ecb28d066f',
}
MANUAL = {
    'byond': 'https://www.byond.com/download/',
    'webview2': 'https://developer.microsoft.com/microsoft-edge/webview2/',
    'gecko': 'https://dl.winehq.org/wine/wine-gecko/',
    'vc': 'https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist',
}
MAX_DOWNLOAD = 900 * 1024 * 1024


def log(message):
    print(message, file=sys.stderr, flush=True)


def _cache_dirs():
    return [e.DATA / 'downloads', Path.home() / 'Downloads',
            e.BASE.parent / 'downloads', e.BASE / 'downloads']


def manual_info(names=None, conf=None):
    conf = dict(conf or e.load())
    names = set(names if names is not None else missing(conf))
    cache = e.DATA / 'downloads'
    items = []
    if 'BYOND' in names:
        version = wineenv.byond_target(conf)
        build = wineenv.byond_build(version)
        items.append(dict(name='BYOND', files=[dict(
            filename=f'{version}_byond.exe', url=build['url'], sha256=build['sha256'])]))
    if 'Wine Gecko' in names:
        items.append(dict(name='Wine Gecko', files=[
            dict(filename=f'wine-gecko-{GECKO_VERSION}-{arch}.msi',
                 url=GECKO_URL.format(version=GECKO_VERSION, arch=arch),
                 sha256=GECKO_SHA.get(arch, ''))
            for arch, _ in wineenv.GECKO_ARCHES]))
    if 'WebView2' in names:
        items.append(dict(name='WebView2', files=[dict(
            filename=WEBVIEW2_FULL_NAME, url=WEBVIEW2_FULL_URL, sha256='')]))
    if 'Visual C++/DirectX' in names:
        items.append(dict(name='Visual C++', files=[dict(
            filename=VC_NAME, url=VC_URL, sha256=VC_SHA)]))
    for item in items:
        item['paths'] = [cache / entry['filename'] for entry in item['files']]
    return items


def _find(name, sha=None):
    for folder in _cache_dirs():
        path = folder / name
        if path.is_file() and (not sha or _digest(path) == sha):
            return path
    return None


def _digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _curl_base():
    return ['curl', '-q', '--fail', '--silent', '--show-error', '--location', '--http1.1',
            '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '20',
            '--speed-limit', '256', '--speed-time', '15',
            *wineenv.BROWSER_HEADERS, *wineenv._download_args()]


def _remote_info(url):
    args = [*_curl_base(), '--head', '--max-time', '45', url]
    try:
        result = sp.run(args, capture_output=True, text=True, timeout=55)
    except sp.SubprocessError:
        return 0, False
    if result.returncode:
        return 0, False
    size = 0
    ranges = False
    for line in result.stdout.splitlines():
        key, sep, value = line.partition(':')
        if not sep:
            continue
        key = key.strip().lower()
        value = value.strip()
        if key == 'content-length' and value.isdigit():
            size = int(value)
        elif key == 'accept-ranges' and value.lower() == 'bytes':
            ranges = True
    return size, ranges


def _attempt(curl_args, path, headers, timeout):
    path.unlink(missing_ok=True)
    headers.unlink(missing_ok=True)
    try:
        result = sp.run([*curl_args, '--dump-header', str(headers), '-o', str(path)], timeout=timeout)
    except sp.SubprocessError:
        return False
    return result.returncode == 0 and path.is_file()


def _download_range(url, start, end, path, total=None, attempts=8):
    expected = end - start + 1
    base = [*_curl_base(), '--max-time', '300']
    for _ in range(attempts):
        have = path.stat().st_size if path.is_file() else 0
        if have >= expected:
            return
        offset = start + have
        attempt = Path(str(path) + '.attempt')
        headers = Path(str(path) + '.headers')
        valid = False
        if _attempt([*base, '--max-filesize', str(expected),
                     '--range', f'{offset}-{end}', url], attempt, headers, 320):
            valid = (_range_response(headers, offset, end, total)
                     and attempt.stat().st_size == end - offset + 1)
        if valid:
            with path.open('ab') as output, attempt.open('rb') as source:
                shutil.copyfileobj(source, output)
        attempt.unlink(missing_ok=True)
        headers.unlink(missing_ok=True)
        if valid and path.stat().st_size >= expected:
            return
    raise RuntimeError('Загрузка части файла не завершилась.')


def _download_parallel(url, part, size):
    chunk = 4 * 1024 * 1024
    count = (size + chunk - 1) // chunk
    work = part.parent / ('.' + part.name + '.parts')
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    seeded = part.is_file() and part.stat().st_size
    try:
        with part.open('rb') as source:
            for i in range(count):
                start = i * chunk
                end = min(size, start + chunk) - 1
                target = work / f'{i:05d}'
                if seeded and start + seeded >= end + 1:
                    source.seek(start)
                    target.write_bytes(source.read(end - start + 1))
        for i in range(count):
            start = i * chunk
            end = min(size, start + chunk) - 1
            target = work / f'{i:05d}'
            if target.is_file() and target.stat().st_size == end - start + 1:
                continue
            target.unlink(missing_ok=True)
        from concurrent.futures import ThreadPoolExecutor, as_completed
        jobs = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            for i in range(count):
                start = i * chunk
                end = min(size, start + chunk) - 1
                target = work / f'{i:05d}'
                if target.is_file() and target.stat().st_size == end - start + 1:
                    continue
                jobs.append(pool.submit(_download_range, url, start, end, target, size, attempts=2))
            done = 0
            for job in as_completed(jobs):
                job.result()
                done += 1
                if done % 8 == 0:
                    log(f'Downloaded {done}/{len(jobs)} parts…')
        temp = part.with_name(part.name + '.join')
        with temp.open('wb') as output:
            for i in range(count):
                with (work / f'{i:05d}').open('rb') as source:
                    shutil.copyfileobj(source, output)
        if temp.stat().st_size != size:
            temp.unlink(missing_ok=True)
            raise RuntimeError('Размер загруженного файла не совпал.')
        os.replace(temp, part)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _http_status(path):
    status = 0
    try:
        lines = Path(path).read_text(errors='replace').splitlines()
    except OSError:
        return status
    for line in lines:
        match = re.match(r'HTTP/\S+\s+(\d{3})\b', line)
        if match:
            status = int(match.group(1))
    return status


def _http_header(path, name):
    value = ''
    try:
        lines = Path(path).read_text(errors='replace').splitlines()
    except OSError:
        return value
    for line in lines:
        key, sep, content = line.partition(':')
        if sep and key.strip().lower() == name.lower():
            value = content.strip()
    return value


def _range_response(path, start, end, total=None):
    if _http_status(path) != 206:
        return False
    match = re.fullmatch(r'bytes\s+(\d+)-(\d+)/(\d+|\*)',
                         _http_header(path, 'content-range'), re.IGNORECASE)
    if not match or int(match.group(1)) != start or int(match.group(2)) != end:
        return False
    if total is None:
        return True
    return match.group(3) != '*' and int(match.group(3)) == total


def _download_single(url, part, size, ranges, attempts=8):
    base = [*_curl_base(), '--max-time', '300', '--max-filesize', str(MAX_DOWNLOAD)]
    attempt = Path(str(part) + '.attempt')
    headers = Path(str(part) + '.headers')
    try:
        for _ in range(attempts):
            have = part.stat().st_size if part.is_file() else 0
            if size and have >= size:
                if have == size:
                    return
                part.unlink()
                have = 0
            resume = bool(have and ranges)
            attempt.unlink(missing_ok=True)
            headers.unlink(missing_ok=True)
            args = [*base]
            if resume:
                args += ['--range', f'{have}-']
            args += ['--dump-header', str(headers), '-o', str(attempt), url]
            returncode = None
            try:
                returncode = sp.run(args, timeout=320).returncode
            except sp.SubprocessError:
                pass
            status = _http_status(headers)
            if attempt.is_file():
                got = attempt.stat().st_size
                if resume and status == 206:
                    if size and have + got > size:
                        raise RuntimeError('Размер загруженного файла не совпал.')
                    with part.open('ab') as output, attempt.open('rb') as source:
                        shutil.copyfileobj(source, output)
                elif status == 200:
                    current = part.stat().st_size if part.is_file() else 0
                    if got > size > 0:
                        raise RuntimeError('Размер загруженного файла не совпал.')
                    if got >= current:
                        os.replace(attempt, part)
                elif status == 416:
                    part.unlink(missing_ok=True)
                attempt.unlink(missing_ok=True)
            if returncode == 0:
                if size and part.is_file() and part.stat().st_size == size:
                    return
                if not size and part.is_file():
                    return
                if part.is_file() and size and part.stat().st_size > size:
                    raise RuntimeError('Размер загруженного файла не совпал.')
        raise RuntimeError('Загрузка не завершилась.')
    finally:
        attempt.unlink(missing_ok=True)
        headers.unlink(missing_ok=True)


def _download(name, url, sha=None):
    cached = _find(name, sha)
    if cached:
        return cached
    target = e.DATA / 'downloads' / name
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = Path(str(target) + '.part')
    log(f'Downloading {name}…')
    size, ranges = _remote_info(url)
    use_parallel = ranges and 16 * 1024 * 1024 < size <= MAX_DOWNLOAD
    try:
        if use_parallel:
            _download_parallel(url, part, size)
        else:
            size = size if 0 < size <= MAX_DOWNLOAD else 0
            _download_single(url, part, size, ranges, attempts=2)
            if size and part.stat().st_size != size:
                raise RuntimeError('Размер загруженного файла не совпал.')
        if sha and _digest(part) != sha:
            raise RuntimeError(f'Контрольная сумма {name} не совпала.')
        os.replace(part, target)
    except Exception as first:
        part.unlink(missing_ok=True)
        try:
            browser_download.download(url, part, timeout=300,
                                      size=size if 0 < size <= MAX_DOWNLOAD else None)
            if sha and _digest(part) != sha:
                raise RuntimeError(f'Контрольная сумма {name} не совпала.')
            os.replace(part, target)
        except Exception:
            part.unlink(missing_ok=True)
            raise RuntimeError(f'Не удалось скачать {name}. Проверь сеть или прокси.') from first
    return target


def _wine(conf, mode):
    safe = dict(conf, renderer='DXVK')
    return e.env_for(mode, safe), e.wine_bins(conf)


def _run_wine(conf, mode, args, timeout=900):
    env, bins = _wine(conf, mode)
    cwd = e.folder(mode) if e.folder(mode).is_dir() else e.profile(mode)
    with tempfile.TemporaryFile() as output:
        result = sp.run([str(bins['wine']), *map(str, args)], env=env, cwd=cwd,
                        stdin=sp.DEVNULL, stdout=output, stderr=sp.STDOUT,
                        timeout=timeout)
        output.seek(0)
        result.stdout = output.read().decode(errors='replace')
    return result


def _profile(mode):
    return e.profile(mode)


def _byond_ready(conf, mode):
    return e.check_reg(_profile(mode)) and (e.folder(mode) / 'dreamseeker.exe').is_file()


def _libs_ready(mode):
    windows = _profile(mode) / 'drive_c/windows/syswow64'
    return wineenv.d3d9_ready(mode) and all((windows / name).is_file()
               for name in ('mfc140u.dll', 'd3dx9_43.dll', 'd3dcompiler_43.dll'))


def missing(conf=None, mode=1):
    conf = dict(conf or e.load())
    result = []
    if wineenv.byond_update(conf) or not _byond_ready(conf, mode):
        result.append('BYOND')
    if not wineenv.gecko_ready(mode):
        result.append('Wine Gecko')
    if wineenv.effective_browser(conf) == 'chromium' and not e.webview(mode):
        result.append('WebView2')
    if not _libs_ready(mode):
        result.append('Visual C++/DirectX')
    return result


def _install_byond(conf, mode):
    source = wineenv.byond_source(conf.get('byond_version', BYOND_VERSION))
    if not source:
        log('Downloading BYOND…')
        source = wineenv.install_byond(conf.get('byond_version', BYOND_VERSION))
    if not _byond_ready(conf, mode):
        log('Creating Wine prefix and copying BYOND…')
        wineenv.prepare_prefix(conf)
    if not _byond_ready(conf, mode):
        raise RuntimeError('BYOND установлен, но профиль Wine не готов.')


def _install_msi(conf, mode, msi):
    winpath = 'Z:' + str(msi).replace('/', '\\')
    result = _run_wine(conf, mode, ['msiexec', '/i', winpath, '/qn', '/norestart'])
    if result.returncode:
        raise RuntimeError('Установщик MSI завершился с ошибкой.')


def _extract_gecko(msi, target):
    tool = shutil.which('msiextract')
    if not tool:
        return False
    with tempfile.TemporaryDirectory() as work:
        result = sp.run([tool, '-C', work, str(msi)], capture_output=True, text=True)
        if result.returncode:
            return False
        found = next((path.parent for path in Path(work).rglob('mozglue.dll')), None)
        if not found:
            return False
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(found, target)
        return (target / 'mozglue.dll').is_file()


def install_gecko(conf=None, mode=1):
    conf = dict(conf or e.load())
    installed = wineenv.ensure_gecko(mode)
    if wineenv.gecko_ready(mode):
        return installed
    for arch, sub in wineenv.GECKO_ARCHES:
        name = f'wine-gecko-{GECKO_VERSION}-{arch}'
        target = _profile(mode) / 'drive_c/windows' / sub / 'gecko' / name
        if (target / 'mozglue.dll').is_file():
            continue
        filename = f'wine-gecko-{GECKO_VERSION}-{arch}.msi'
        msi = _download(filename, GECKO_URL.format(version=GECKO_VERSION, arch=arch),
                        GECKO_SHA.get(arch))
        try:
            _install_msi(conf, mode, msi)
        except (OSError, sp.SubprocessError, RuntimeError):
            if not _extract_gecko(msi, target):
                raise
        installed.append(name)
    if not wineenv.gecko_ready(mode):
        raise RuntimeError('Wine Gecko не установился. Укажи MSI вручную.')
    return installed


def install_gecko_file(conf, mode, path):
    path = Path(path)
    if path.suffix.lower() != '.msi':
        raise ValueError('Для Wine Gecko нужен файл .msi.')
    _install_msi(conf, mode, path)
    if not wineenv.gecko_ready(mode):
        for arch, sub in wineenv.GECKO_ARCHES:
            target = _profile(mode) / 'drive_c/windows' / sub / 'gecko' / f'wine-gecko-{GECKO_VERSION}-{arch}'
            _extract_gecko(path, target)
    if not wineenv.gecko_ready(mode):
        raise RuntimeError('Wine Gecko не установился из выбранного файла.')


def _version(value):
    try:
        parts = tuple(int(part) for part in str(value).split('.'))
    except ValueError:
        return ()
    return parts + (0,) * max(0, 4 - len(parts))


def webview_outdated(conf=None, mode=1):
    conf = dict(conf or e.load())
    if wineenv.effective_browser(conf) != 'chromium':
        return False
    version = e.webview_version(mode)
    return bool(version) and _version(version) < WEBVIEW2_MIN


def install_webview2(conf=None, mode=1):
    conf = dict(conf or e.load())
    current = e.webview_version(mode)
    if current and _version(current) >= WEBVIEW2_MIN:
        return False
    fallback = bool(current)
    if not current:
        # Reuse an already downloaded runtime from another Wine prefix.
        for candidate in sorted(e.DATA.glob('byond/prefix-*')):
            if candidate != _profile(mode):
                wineenv._copy_webview(candidate, _profile(mode))
                copied = e.webview_version(mode)
                if copied and _version(copied) >= WEBVIEW2_MIN:
                    return True
                if copied:
                    fallback = True
    installer = _find(WEBVIEW2_FULL_NAME)
    if not installer:
        try:
            installer = _download(WEBVIEW2_FULL_NAME, WEBVIEW2_FULL_URL)
        except RuntimeError:
            if fallback:
                log('WebView2 was not updated; keeping the installed version.')
                return False
            raise
    log('Updating WebView2…' if fallback else 'Installing WebView2…')
    result = _run_wine(conf, mode, [str(installer), '/silent', '/install'])
    if result.returncode or not e.webview(mode):
        if fallback:
            log('WebView2 was not updated; keeping the installed version.')
            return False
        raise RuntimeError('WebView2 не установился. Скачай установщик вручную.')
    if not e.webview_version(mode) or _version(e.webview_version(mode)) < WEBVIEW2_MIN:
        if fallback:
            log('WebView2 remained at the old version.')
            return False
        raise RuntimeError('WebView2 не найден после установки. Скачай установщик вручную.')
    return True


def install_webview2_file(conf, mode, path):
    result = _run_wine(conf, mode, [str(Path(path)), '/silent', '/install'])
    if result.returncode or not e.webview(mode):
        raise RuntimeError('WebView2 не установился из выбранного файла.')


def install_vc(conf=None, mode=1):
    conf = dict(conf or e.load())
    windows = _profile(mode) / 'drive_c/windows/syswow64'
    if (windows / 'mfc140u.dll').is_file():
        return False
    installer = _find(VC_NAME, VC_SHA) or _download(VC_NAME, VC_URL, VC_SHA)
    log('Installing Visual C++ components…')
    result = _run_wine(conf, mode, [str(installer), '/install', '/quiet', '/norestart'])
    if result.returncode:
        raise RuntimeError('Visual C++ не установился. Укажи vc_redist.x86.exe вручную.')
    if not (windows / 'mfc140u.dll').is_file():
        raise RuntimeError('Visual C++ не установил mfc140u.dll. Укажи установщик вручную.')
    return True


def install_vc_file(conf, mode, path):
    result = _run_wine(conf, mode, [str(Path(path)), '/install', '/quiet', '/norestart'])
    windows = _profile(mode) / 'drive_c/windows/syswow64'
    if result.returncode or not (windows / 'mfc140u.dll').is_file():
        raise RuntimeError('Visual C++ не установился из выбранного файла.')


def _directx(conf, mode):
    windows = _profile(mode) / 'drive_c/windows/syswow64'
    copied = []
    if wineenv.install_payload_d3d9(mode):
        copied.append('d3d9.dll')
    need = [name for name in ('d3dx9_43.dll', 'd3dcompiler_43.dll')
            if not (windows / name).is_file()]
    if not need:
        return copied
    copied += wineenv._support_libs(_profile(mode), mode)
    need = [name for name in need if not (windows / name).is_file()]
    if not need:
        return copied
    archive = _find(f'{conf.get("byond_version", BYOND_VERSION)}_byond.exe')
    if not archive:
        archive = _find('516.1694_byond.exe')
    if not archive:
        return copied
    tool = shutil.which('7zz') or shutil.which('7z')
    cab = shutil.which('cabextract')
    if not tool or not cab:
        return copied
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        sp.run([tool, 'x', '-y', '-o' + str(work), str(archive), 'directx/*.cab'],
               stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        for name in need:
            source = 'D3DCompiler_43' if name.startswith('d3dcompiler') else 'd3dx9_43'
            files = list(work.rglob(f'Jun2010_{source}_x86.cab'))
            if not files:
                continue
            sp.run([cab, '-q', '-L', '-d', str(work), '-F', name, str(files[0])],
                   stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            found = next((path for path in work.rglob(name) if path.is_file()), None)
            if found:
                shutil.copy2(found, windows / name)
                copied.append(name)
    return copied


def ensure(conf=None, mode=1):
    conf = dict(conf or e.load())
    result = {'ok': False, 'installed': [], 'errors': [], 'missing': []}
    try:
        target = wineenv.migrate_byond(conf)
        if target:
            conf['byond_version'] = target
            result['installed'].append('BYOND update')
    except (OSError, RuntimeError, ValueError, sp.SubprocessError) as error:
        detail = f'BYOND update: {i18n.english(str(error))}'
        result['errors'].append(detail)
        log(detail)
    steps = [('BYOND', lambda: _install_byond(conf, mode)),
             ('Wine Gecko', lambda: install_gecko(conf, mode)),
             ('WebView2', lambda: install_webview2(conf, mode)),
             ('Visual C++', lambda: install_vc(conf, mode)),
             ('DirectX', lambda: _directx(conf, mode))]
    for name, action in steps:
        if name != 'BYOND' and not _byond_ready(conf, mode):
            continue
        if name == 'WebView2' and wineenv.effective_browser(conf) != 'chromium':
            continue
        if name == 'DirectX' and _libs_ready(mode):
            continue
        try:
            changed = action()
            if changed:
                result['installed'].append(name)
        except (OSError, RuntimeError, ValueError, sp.SubprocessError) as error:
            detail = f'{name}: {i18n.english(str(error))}'
            result['errors'].append(detail)
            log(detail)
    result['missing'] = missing(conf, mode)
    result['ok'] = not result['missing'] and not result['errors']
    return result


def install_file(path, conf=None, mode=1):
    conf = dict(conf or e.load())
    path = Path(path)
    if not path.is_file():
        raise ValueError('Файл не найден.')
    name = path.name.casefold()
    if name.endswith('.msi') and 'gecko' in name:
        install_gecko_file(conf, mode, path)
        return 'Wine Gecko'
    if name.endswith('.msi'):
        raise ValueError('Неизвестный MSI. Нужен установщик Wine Gecko.')
    if 'byond' in name or re.search(r'\d{3,4}\.\d{4,6}', name):
        match = re.search(r'(\d{3,4}\.\d{4,6})', name)
        version = match[1] if match else conf.get('byond_version', BYOND_VERSION)
        if not wineenv.valid_byond(version):
            raise ValueError('Не удалось определить версию BYOND по имени файла.')
        wineenv.install_byond_file(version, str(path))
        if conf.get('byond_version') != version:
            conf['byond_version'] = version
            e.save(conf)
        _install_byond(conf, mode)
        return 'BYOND'
    if 'vc_redist' in name or 'visual' in name:
        install_vc_file(conf, mode, path)
        return 'Visual C++'
    if 'webview' in name or 'edge' in name:
        install_webview2_file(conf, mode, path)
        return 'WebView2'
    raise ValueError('Неизвестный установщик. Выбери BYOND, WebView2, Gecko MSI или vc_redist.')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    action = argv[0] if argv else 'ensure'
    try:
        if action == 'missing':
            print(json.dumps(missing(), ensure_ascii=False))
            return 0
        if action == 'ensure':
            result = ensure()
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result['ok'] else 1
        if action == 'install-file' and len(argv) == 2:
            name = install_file(argv[1])
            result = ensure()
            result['installed'].insert(0, name)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result['ok'] else 1
        raise ValueError('Usage: provision.py missing|ensure|install-file FILE')
    except (OSError, RuntimeError, ValueError, sp.SubprocessError) as error:
        print(i18n.english(str(error)), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
