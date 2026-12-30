"""Build a self-contained Byonix AppImage from the current checkout."""
import argparse
import collections
import hashlib
import os
import re
import shutil
import stat
import subprocess as sp
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'runtime'))
import setup_byonix as s

VERSION = s.e.VERSION
TOOL_VERSION = '1.9.1'
TOOL_SHA256 = 'ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0'
TOOL_URL = ('https://github.com/AppImage/appimagetool/releases/download/'
            + TOOL_VERSION + '/appimagetool-x86_64.AppImage')
EXCLUDED = {
    'linux-vdso.so.1', 'linux-vdso32.so.1', 'linux-vdso64.so.1',
    'ld-linux-x86-64.so.2', 'ld-linux-x86-64.so.3', 'ld-linux-aarch64.so.1',
    'libc.so.6', 'libm.so.6', 'libmvec.so.1', 'libdl.so.2', 'libpthread.so.0',
    'librt.so.1', 'libresolv.so.2', 'libutil.so.1', 'libnsl.so.1', 'libanl.so.1',
    'libdrm.so.2', 'libgbm.so.1', 'libEGL.so.1', 'libGL.so.1', 'libGLESv2.so.2',
    'libGLX.so.0', 'libOpenGL.so.0', 'libGLdispatch.so.0', 'libvulkan.so.1',
}
SKIP_STDLIB = {
    'site-packages', 'dist-packages', 'test', 'tests', 'idlelib', 'tkinter',
    'turtledemo', 'ensurepip', 'pydoc_data', 'venv', '__pycache__',
    'lib2to3', 'pydoc_data',
}
SKIP_DYNLOAD = re.compile(r'^(?:_tkinter|_curses|_ncurses|_dbm|_gdbm|_sqlite3|readline)')
PYQT_MODULES = ('QtCore', 'QtGui', 'QtNetwork', 'QtWidgets')
PLUGIN_DIRS = (
    'platforms', 'xcbglintegrations', 'egldeviceintegrations', 'iconengines',
    'tls', 'networkinformation', 'platforminputcontexts',
    'wayland-decoration-client', 'wayland-graphics-integration-client',
    'wayland-graphics-integration-server', 'wayland-shell-integration',
)
IMAGE_PLUGINS = {
    'libqgif.so', 'libqico.so', 'libqjpeg.so', 'libqsvg.so', 'libqtga.so',
    'libqtiff.so', 'libqwebp.so', 'libqwbmp.so', 'libqicns.so',
}
QML_MODULES = ('QtQuick', 'QtQml', 'QtWebEngine', 'QtWebChannel')


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def copy_tree(src, dst, *, ignore=None):
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=False, ignore=ignore)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def copy_python(appdir):
    py = appdir/'usr/bin/python3'
    py.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(sys.executable).resolve(), py)
    py.chmod(0o755)
    stdlib = Path(sysconfig.get_path('stdlib')).resolve()
    target = appdir/'usr/lib'/('python%d.%d' % sys.version_info[:2])
    target.mkdir(parents=True, exist_ok=True)
    for directory, dirs, files in os.walk(stdlib):
        rel = Path(directory).relative_to(stdlib)
        if rel == Path('.'):
            dirs[:] = [d for d in dirs if d not in SKIP_STDLIB]
        dirs[:] = [d for d in dirs if d != '__pycache__'
                   and not d.startswith('config-')]
        outdir = target/rel
        outdir.mkdir(parents=True, exist_ok=True)
        for name in files:
            if name.endswith(('.pyc', '.pyo')):
                continue
            if rel == Path('lib-dynload') and SKIP_DYNLOAD.match(name):
                continue
            shutil.copy2(Path(directory)/name, outdir/name)


def copy_pyqt(appdir):
    try:
        import PyQt6
    except ImportError as error:
        raise SystemExit('PyQt6 is required on the build machine.') from error
    source = Path(PyQt6.__file__).resolve().parent
    purelib = Path(sysconfig.get_path('purelib'))
    try:
        relative_site = purelib.relative_to('/usr')
    except ValueError:
        relative_site = Path('lib')/('python%d.%d/site-packages' % sys.version_info[:2])
    site = purelib.resolve()
    target = appdir/'usr'/relative_site/'PyQt6'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('__init__.py', 'py.typed'):
        if (source/name).is_file():
            shutil.copy2(source/name, target/name)
    for module in source.glob('*.so'):
        base = module.name
        if base.startswith('sip.') or any(base.startswith(m+'.') for m in PYQT_MODULES):
            shutil.copy2(module, target/base)
    if not any(target.glob('QtCore*.so')):
        raise SystemExit('PyQt6 QtCore extension is missing from the build machine.')
    # Keep the package license/dist-info metadata next to the copied modules.
    for root in {site, source.parent}:
        for pattern in ('pyqt6-*.dist-info', 'pyqt6_sip-*.dist-info',
                        'pyqt6-*.egg-info', 'pyqt6_sip-*.egg-info'):
            for info in root.glob(pattern):
                dest = target.parent/info.name
                if dest.exists():
                    continue
                dest.mkdir()
                for name in ('METADATA', 'PKG-INFO', 'licenses/LICENSE', 'LICENSE'):
                    source_file = info/name
                    if source_file.is_file():
                        shutil.copy2(source_file, dest/source_file.name)


def qt_paths():
    from PyQt6.QtCore import QLibraryInfo
    def path(name):
        return Path(QLibraryInfo.path(getattr(QLibraryInfo.LibraryPath, name)))
    return {
        'plugins': path('PluginsPath'),
        'qml': path('QmlImportsPath'),
        'data': path('DataPath'),
        'translations': path('TranslationsPath'),
        'libexec': path('LibraryExecutablesPath'),
    }


def copy_qt(appdir, qt):
    qt_data = appdir/'usr/share/qt6'
    qt_data.mkdir(parents=True, exist_ok=True)
    resources = qt['data']/'resources'
    if resources.is_dir():
        copy_tree(resources, qt_data/'resources')
    translations = qt['translations']
    if translations.is_dir():
        dest = qt_data/'translations'
        dest.mkdir(parents=True, exist_ok=True)
        for file in translations.glob('*.qm'):
            shutil.copy2(file, dest/file.name)
        locales = translations/'qtwebengine_locales'
        if locales.is_dir():
            copy_tree(locales, dest/'qtwebengine_locales')
    plugins = appdir/'usr/lib/qt6/plugins'
    for topic in PLUGIN_DIRS:
        source = qt['plugins']/topic
        if not source.is_dir():
            continue
        destination = plugins/topic
        destination.mkdir(parents=True, exist_ok=True)
        for file in sorted(source.iterdir()):
            if not file.is_file() or file.is_symlink():
                continue
            if topic == 'imageformats' and file.name not in IMAGE_PLUGINS:
                continue
            if topic == 'platforminputcontexts' and 'virtualkeyboard' in file.name:
                continue
            if topic == 'platformthemes':
                continue
            shutil.copy2(file, destination/file.name)
    image_dir = qt['plugins']/'imageformats'
    if image_dir.is_dir():
        destination = plugins/'imageformats'
        destination.mkdir(parents=True, exist_ok=True)
        for name in IMAGE_PLUGINS:
            source = image_dir/name
            if source.is_file() and not source.is_symlink():
                shutil.copy2(source, destination/name)
    qml_target = appdir/'usr/lib/qt6/qml'
    for module in QML_MODULES:
        source = qt['qml']/module
        if source.is_dir():
            copy_tree(source, qml_target/module)
    process = qt['libexec']/'QtWebEngineProcess'
    if not process.is_file():
        raise SystemExit('QtWebEngineProcess is missing on the build machine.')
    process_target = appdir/'usr/lib/qt6/QtWebEngineProcess'
    process_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(process, process_target)
    process_target.chmod(0o755)
    (appdir/'usr/bin/qt.conf').write_text(
        '[Paths]\nPrefix = ..\nLibraries = lib\nPlugins = lib/qt6/plugins\n'
        'Imports = lib/qt6/qml\nQmlImports = lib/qt6/qml\nLibraryExecutables = lib/qt6\n'
        'Data = share/qt6\nTranslations = share/qt6/translations\n', encoding='utf-8')


def copy_application(appdir):
    bundle = appdir/'usr/share/byonix'
    bundle.mkdir(parents=True, exist_ok=True)
    def ignore(directory, names):
        return [n for n in names if n in ('__pycache__', 'native') or n.endswith(('.pyc', '.pyo'))]
    shutil.copytree(ROOT/'src', bundle/'src', ignore=ignore)
    native_source = ROOT/'src/native/chromium.cpp'
    if native_source.is_file():
        target = bundle/'src/native/chromium.cpp'
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(native_source, target)
    shutil.copytree(ROOT/'assets', bundle/'assets')
    shutil.copytree(ROOT/'licenses', bundle/'licenses')
    for name in ('LICENSE', 'README.md'):
        shutil.copy2(ROOT/name, bundle/name)
    if (ROOT/'docs').is_dir():
        shutil.copytree(ROOT/'docs', bundle/'docs')
    shutil.copytree(ROOT/'runtime/payload', bundle/'runtime/payload')
    shutil.copytree(ROOT/'runtime/map', bundle/'runtime/map')
    for name in ('setup_byonix.py', 'appimage_boot.py'):
        shutil.copy2(ROOT/'runtime'/name, bundle/'runtime'/name)
    shutil.copy2(ROOT/'runtime/appimage/AppRun', appdir/'AppRun')
    (appdir/'AppRun').chmod(0o755)
    desktop = (ROOT/'assets/byonix.desktop').read_text(encoding='utf-8')
    desktop = desktop.replace('Exec=byonix %u', 'Exec=AppRun %u')
    if 'Version=1.0' not in desktop.splitlines():
        desktop = desktop.replace('Type=Application\n', 'Type=Application\nVersion=1.0\n', 1)
    (appdir/'byonix.desktop').write_text(desktop, encoding='utf-8')
    applications = appdir/'usr/share/applications'
    applications.mkdir(parents=True, exist_ok=True)
    shutil.copy2(appdir/'byonix.desktop', applications/'byonix.desktop')
    icon_src = ROOT/'assets/byonix_icon.png'
    shutil.copy2(icon_src, appdir/'byonix.png')
    shutil.copy2(icon_src, appdir/'.DirIcon')
    icons = appdir/'usr/share/icons/hicolor/48x48/apps'
    icons.mkdir(parents=True, exist_ok=True)
    shutil.copy2(icon_src, icons/'byonix.png')
    byond_icon = ROOT/'assets/byond_icon.png'
    if byond_icon.is_file():
        shutil.copy2(byond_icon, icons/'byond.png')
    metainfo = appdir/'usr/share/metainfo'
    metainfo.mkdir(parents=True, exist_ok=True)
    appdata = ROOT/'assets/byonix.appdata.xml'
    if appdata.is_file():
        shutil.copy2(appdata, metainfo/'io.github.quvis34.Byonix.metainfo.xml')


def is_elf(path):
    try:
        with path.open('rb') as f:
            return f.read(4) == b'\x7fELF'
    except OSError:
        return False


def copy_dependencies(appdir):
    libdir = appdir/'usr/lib'
    env = os.environ.copy()
    env['LD_LIBRARY_PATH'] = str(libdir)
    env['LC_ALL'] = 'C'
    queue = collections.deque()
    skip_payload = (appdir/'usr/share/byonix/runtime/payload/map').resolve()
    for path in appdir.rglob('*'):
        if (path.is_file() and not path.is_symlink() and is_elf(path)
                and not str(path.resolve()).startswith(str(skip_payload) + os.sep)):
            queue.append(path)
    scanned = set()
    copied = set()
    while queue:
        path = queue.popleft()
        if path in scanned:
            continue
        scanned.add(path)
        result = sp.run(['ldd', str(path)], env=env, capture_output=True, text=True)
        text = result.stdout + result.stderr
        if 'not a dynamic executable' in text or 'statically linked' in text:
            continue
        for raw in text.splitlines():
            line = raw.strip()
            if '=>' in line:
                left, right = line.split('=>', 1)
                soname = left.strip()
                rhs = right.strip()
                if rhs.startswith('not found'):
                    raise SystemExit(f'Missing dependency {soname} for {path.relative_to(appdir)}')
                resolved = rhs.split(' (', 1)[0].strip()
                if not resolved.startswith('/') or soname in EXCLUDED:
                    continue
                dep = Path(resolved)
                if str(dep.resolve()).startswith(str(appdir.resolve()) + os.sep):
                    continue
                target = libdir/soname
                if target.exists():
                    continue
                if not dep.is_file():
                    raise SystemExit(f'Missing dependency file {dep}')
                shutil.copy2(dep.resolve(), target)
                target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                copied.add(soname)
                queue.append(target)
            elif line.startswith('/'):
                resolved = line.split(' (', 1)[0].strip()
                if resolved.startswith('/') and Path(resolved).name not in EXCLUDED:
                    dep = Path(resolved)
                    if dep.is_file() and not str(dep.resolve()).startswith(str(appdir.resolve()) + os.sep):
                        # Direct loader entries are glibc and intentionally excluded.
                        if not Path(resolved).name.startswith('ld-linux'):
                            raise SystemExit(f'Unexpected direct dependency {resolved} for {path.relative_to(appdir)}')
    return copied


def appimagetool(explicit=None):
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise SystemExit(f'appimagetool not found: {path}')
        return path
    env_tool = os.environ.get('APPIMAGE_TOOL')
    if env_tool and Path(env_tool).expanduser().is_file():
        return Path(env_tool).expanduser()
    found = shutil.which('appimagetool')
    if found:
        return Path(found)
    cache = Path(os.environ.get('XDG_CACHE_HOME', str(Path.home()/'.cache')))/'byonix'
    tool = cache/'appimagetool-x86_64.AppImage'
    if tool.is_file():
        if digest(tool) == TOOL_SHA256:
            return tool
        tool.unlink()
    cache.mkdir(parents=True, exist_ok=True)
    temp = cache/('appimagetool.part.'+str(os.getpid()))
    print('Downloading appimagetool…', flush=True)
    curl = shutil.which('curl')
    wget = shutil.which('wget')
    try:
        if curl:
            command = [curl, '-fL', '--retry', '3', '--retry-delay', '3',
                       '--connect-timeout', '20', '--max-time', '900', '-o', str(temp), TOOL_URL]
        elif wget:
            command = [wget, '-O', str(temp), TOOL_URL]
        else:
            raise SystemExit('curl or wget is required to download appimagetool.')
        sp.run(command, check=True)
        if digest(temp) != TOOL_SHA256:
            raise SystemExit('appimagetool checksum mismatch; refusing to run it.')
        os.replace(temp, tool)
        tool.chmod(0o755)
    finally:
        temp.unlink(missing_ok=True)
    return tool


def normalize_permissions(appdir):
    for path in [appdir, *appdir.rglob('*')]:
        if path.is_dir():
            path.chmod(0o755)
        elif path.is_file():
            mode = path.stat().st_mode & 0o777
            executable = bool(mode & 0o111)
            path.chmod(0o755 if executable else 0o644)


def content_id(appdir):
    checksum = hashlib.sha256()
    for path in sorted(appdir.rglob('*')):
        rel = path.relative_to(appdir)
        if rel.name == '.byonix-build' or '__pycache__' in rel.parts:
            continue
        if not path.is_file() or path.is_symlink():
            continue
        checksum.update(str(rel).encode('utf-8'))
        checksum.update(b'\0')
        with path.open('rb') as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                checksum.update(chunk)
        checksum.update(b'\0')
    return checksum.hexdigest()


def build_appdir(appdir):
    if appdir.exists():
        shutil.rmtree(appdir)
    appdir.mkdir(parents=True)
    copy_python(appdir)
    copy_pyqt(appdir)
    copy_qt(appdir, qt_paths())
    copy_application(appdir)
    copied = copy_dependencies(appdir)
    normalize_permissions(appdir)
    build_id = content_id(appdir)
    marker = appdir/'.byonix-build'
    marker.write_text(build_id+'\n', encoding='utf-8')
    marker.chmod(0o644)
    print('AppDir prepared: %d bundled shared libraries, build %s' % (len(copied), build_id[:16]), flush=True)


def build(args):
    appdir = args.appdir or Path(tempfile.mkdtemp(prefix='ByonixAppDir-'))
    appdir = appdir.resolve()
    try:
        build_appdir(appdir)
        if args.no_image:
            print('AppDir: '+str(appdir), flush=True)
            return
        tool = appimagetool(args.tool)
        out = args.out.resolve()
        out.mkdir(parents=True, exist_ok=True)
        target = out/f'Byonix-{VERSION}-x86_64.AppImage'
        env = os.environ.copy()
        env['ARCH'] = 'x86_64'
        if tool.suffix == '.AppImage':
            env.setdefault('APPIMAGE_EXTRACT_AND_RUN', '1')
        sp.run([str(tool), '--no-appstream', str(appdir), str(target)], env=env, check=True)
        target.chmod(0o755)
        checksum = digest(target)
        (out/(target.name+'.sha256')).write_text(f'{checksum}  {target.name}\n', encoding='utf-8')
        print(f'{target} ({target.stat().st_size} bytes, sha256 {checksum})', flush=True)
    finally:
        if not args.appdir:
            shutil.rmtree(appdir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description='Build the Byonix AppImage')
    parser.add_argument('--out', type=Path, default=ROOT/'dist', help='output directory')
    parser.add_argument('--appdir', type=Path, help='keep the generated AppDir here')
    parser.add_argument('--no-image', action='store_true', help='only prepare the AppDir')
    parser.add_argument('--tool', help='path to appimagetool')
    args = parser.parse_args()
    build(args)


if __name__ == '__main__':
    main()
