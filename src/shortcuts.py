"""Desktop and application-menu shortcuts for Byonix and BYOND."""
from pathlib import Path
import os
import shutil
import shlex
import subprocess as sp
import sys

import engine as e

APPS = ('byonix', 'byond')
PLACES = ('desktop', 'menu')
FILENAMES = {'byonix': 'byonix.desktop', 'byond': 'byond.desktop'}
ICONS = {
    'byonix': ('byonix_icon.png', 'byonix.png'),
    'byond': ('byond_icon.png', 'byond.png'),
}


def desktop_dir():
    configured = os.environ.get('XDG_DESKTOP_DIR', '').strip()
    if configured:
        path = Path(configured).expanduser()
        if path.is_absolute():
            return path
    try:
        output = sp.check_output(['xdg-user-dir', 'DESKTOP'], text=True,
                                 timeout=3, stderr=sp.DEVNULL).strip()
        path = Path(output)
        if output and path.is_absolute() and path != Path.home():
            return path
    except (OSError, sp.SubprocessError):
        pass
    return Path.home() / 'Desktop'


def menu_dir():
    return e.DATA.parent / 'applications'


def icon_dir():
    return e.DATA.parent / 'icons' / 'hicolor' / '48x48' / 'apps'


def assets_dir():
    path = e.BASE / 'assets'
    return path if path.is_dir() else e.BASE.parent / 'assets'


def target(app, place):
    if app not in FILENAMES:
        raise ValueError('Unknown shortcut application.')
    if place == 'desktop':
        return desktop_dir() / FILENAMES[app]
    if place == 'menu':
        return menu_dir() / FILENAMES[app]
    raise ValueError('Unknown shortcut location.')


def _quote(arg):
    arg = str(arg)
    if not arg or any(ch in arg for ch in '\n\r\x00'):
        raise ValueError('Invalid shortcut path.')
    quoted = []
    for ch in arg:
        if ch == '%':
            quoted.append('%%')
        elif ch in '\\"`$':
            quoted.append('\\' + ch)
        else:
            quoted.append(ch)
    return '"' + ''.join(quoted) + '"'


def appimage():
    raw = os.environ.get('BYONIX_APPIMAGE', '').strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else None


def _exec_line(app):
    portable = appimage()
    if portable:
        command = _quote(portable)
        return f'{command} %u' if app == 'byonix' else f'{command} --byond'
    python = _quote(e.python())
    if app == 'byonix':
        return f'{python} -B {_quote(e.BASE / "main.py")} %u'
    launch = _quote(e.BASE / 'launch.py')
    return f'env BYONIX_AUTO_PROVISION=1 {python} -B {launch} pager'


def sync_appimage(create=False):
    """Manage AppImage launchers without replacing a regular installation."""
    portable = appimage()
    if not portable:
        return False
    changed = False
    path = target('byonix', 'menu')
    if create or path.is_file():
        data = entry_text('byonix').encode('utf-8')
        old = path.read_bytes() if path.is_file() else b''
        portable_entry = b'.AppImage' in old
        if (create and not path.is_file()) or (portable_entry and old != data):
            set_shortcut('byonix', 'menu', True)
            changed = True
    wrapper = Path.home() / '.local/bin/byonix'
    if create or wrapper.is_file():
        data = f'#!/bin/sh\n# Byonix AppImage\nexec {shlex.quote(str(portable))} "$@"\n'.encode('utf-8')
        old = wrapper.read_bytes() if wrapper.is_file() else b''
        managed = not wrapper.is_file() or b'Byonix AppImage' in old or b'.AppImage' in old
        if managed and old != data:
            wrapper.parent.mkdir(parents=True, exist_ok=True)
            e.atomic(wrapper, data)
            wrapper.chmod(0o755)
            changed = True
    return changed


def entry_text(app):
    if app == 'byonix':
        name = 'Byonix'
        icon = 'byonix'
        extra = 'MimeType=x-scheme-handler/byond;\nStartupWMClass=byonix\n'
    elif app == 'byond':
        name = 'BYOND'
        icon = 'byond'
        extra = ''
    else:
        raise ValueError('Unknown shortcut application.')
    return (
        '[Desktop Entry]\n'
        'Type=Application\n'
        f'Name={name}\n'
        f'Exec={_exec_line(app)}\n'
        f'Icon={icon}\n'
        f'{extra}'
        'Terminal=false\n'
        'Categories=Game;\n'
    )


def install_icon(app):
    source_name, target_name = ICONS[app]
    source = assets_dir() / source_name
    if not source.is_file():
        return
    target_path = icon_dir() / target_name
    data = source.read_bytes()
    if target_path.is_file() and target_path.read_bytes() == data:
        return
    target_path.parent.mkdir(parents=True, exist_ok=True)
    e.atomic(target_path, data)
    target_path.chmod(0o644)


def enabled(app, place):
    return target(app, place).is_file()


def refresh_menu():
    apps = menu_dir()
    if not apps.is_dir():
        return
    commands = [['update-desktop-database', str(apps)], ['kbuildsycoca6', '--noincremental']]
    for command in commands:
        if not shutil.which(command[0]):
            continue
        try:
            sp.run(command, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=8, check=False)
        except (OSError, sp.SubprocessError):
            pass


def set_shortcut(app, place, on):
    path = target(app, place)
    if on:
        install_icon(app)
        e.atomic(path, entry_text(app).encode('utf-8'))
        path.chmod(0o755 if place == 'desktop' else 0o644)
    else:
        path.unlink(missing_ok=True)
    if place == 'menu':
        refresh_menu()
