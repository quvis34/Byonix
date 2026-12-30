"""Bootstrap the portable AppImage into user data and start the installed launcher."""
import os
import subprocess as sp
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup_byonix as s

e = s.e


def show_error(text):
    print('Byonix: ' + text, file=sys.stderr, flush=True)
    if (os.environ.get('QT_QPA_PLATFORM') not in ('offscreen', 'minimal')
            and (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))):
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(['byonix'])
            QMessageBox.critical(None, 'Byonix', text)
            app.processEvents()
        except Exception:
            pass


def self_check(dest, build=''):
    portable = dest/'runtime/portable'
    python = portable/'bin/python3'
    if not python.is_file():
        raise RuntimeError('Installed Python runtime is missing.')
    env = e.portable_environment(portable)
    code = ('import PyQt6.QtCore, PyQt6.QtGui, PyQt6.QtWidgets, PyQt6.QtNetwork; '
            'import engine, native_session, shortcuts, hub, session, provision, main')
    sp.run([str(python), '-B', '-c', code], cwd=dest, env=env, check=True)
    native = dest/'native/ByonixChromium'
    if not s.loadable(native, env=env):
        raise RuntimeError('Bundled Qt6 WebEngine failed to load.')
    if not s.appimage_ready(dest, build):
        raise RuntimeError('Installed AppImage payload is incomplete.')
    print('Byonix AppImage self-check passed: '+str(dest), flush=True)


def main():
    byond = False
    check = False
    args = []
    for arg in sys.argv[1:]:
        if arg == '--byond' and not byond and not args:
            byond = True
        elif arg == '--self-check':
            check = True
        else:
            args.append(arg)

    build = os.environ.get('BYONIX_BUILD', '').strip()
    dest = (e.DATA/'appimage'/e.VERSION).resolve()
    history = e.DATA/'appimage'
    had_appimage = history.is_dir() and any(history.iterdir())
    fresh = False
    if not s.appimage_ready(dest, build):
        s.preflight(appimage=True, display=not check)
        sing = None if check else s.optional_sing_box(e.DATA/'downloads')
        fresh = s.install_appimage(dest, build=build, sing=sing)
    s.init_settings()

    import shortcuts
    if not check:
        shortcuts.sync_appimage(create=fresh and not had_appimage)

    if check:
        self_check(dest, build)
        return 0

    portable = dest/'runtime/portable'
    python = portable/'bin/python3'
    if python.is_file():
        env = e.portable_environment(portable)
        executable = str(python)
    else:
        env = os.environ.copy()
        executable = sys.executable
    os.chdir(dest)
    if byond:
        env['BYONIX_AUTO_PROVISION'] = '1'
        command = [executable, '-B', str(dest/'launch.py'), 'pager']
    else:
        command = [executable, '-B', str(dest/'main.py'), *args]
    os.execve(executable, command, env)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as error:
        if os.environ.get('BYONIX_DEBUG'):
            traceback.print_exc()
        show_error(str(error) or error.__class__.__name__)
        sys.exit(1)
