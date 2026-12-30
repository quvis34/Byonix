"""Централизованный журнал Byonix с настройками из settings.json."""
from datetime import datetime
import os
from pathlib import Path
import engine as e

LEVELS = {'error': 0, 'warning': 1, 'info': 2, 'debug': 3}
CATEGORIES = {
    'launcher': 'log_launcher',
    'network': 'log_network',
    'proxy': 'log_proxy',
    'launch': 'log_launch',
}
FILE = 'byonix.log'


def log_path():
    return e.DATA / FILE


def enabled(category='launcher', level='info'):
    try:
        conf = e.load()
    except Exception:
        return False
    if not conf.get('log_enabled', True):
        return False
    key = CATEGORIES.get(category, 'log_launcher')
    if not conf.get(key, True):
        return False
    threshold = LEVELS.get(conf.get('log_level', 'info'), 2)
    return LEVELS.get(level, 2) <= threshold


def _rotate(path, maximum):
    try:
        if path.exists() and path.stat().st_size >= maximum:
            backup = path.with_name(path.name + '.1')
            os.replace(path, backup)
    except OSError:
        pass


def write(category, message, level='info'):
    if not enabled(category, level):
        return False
    try:
        conf = e.load()
        maximum = max(64 * 1024, int(conf.get('log_max_kb', 1024)) * 1024)
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate(path, maximum)
        stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        text = str(message).replace('\r\n', '\n').replace('\r', '\n').rstrip()
        line = f'{stamp} [{level.upper()}] [{category}] {text}\n'
        with path.open('a', encoding='utf-8') as stream:
            stream.write(line)
        return True
    except (OSError, ValueError, TypeError):
        return False


def read(path=None, limit=512 * 1024):
    path = Path(path) if path is not None else log_path()
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return ''
    except OSError as err:
        return f'Не удалось прочитать журнал: {err}'
    text = data.decode('utf-8', errors='replace')
    if len(text) > limit:
        return '…\n' + text[-limit:]
    return text
