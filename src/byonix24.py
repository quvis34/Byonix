"""A read-only D3D9 overlay, scoped to the game's private mount namespace."""
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
import engine as e

BUILT = 'b5e8964ae1b2a594f020147d6c7138084b624b955247203826b49ade9b623059'
ORIGINAL = '265888c31ca78dffa290c39cb7e50bfb02762590e41927906e46fb32f01497fa'

def paths(mode):
    if mode not in (1, 2):
        raise ValueError('Профиль без поддержки Vulkan')
    return e.BASE/'vulkan/d3d9.dll', e.profile(mode)/'drive_c/windows/syswow64/d3d9.dll'

def valid(path, digest):
    return (path.resolve() == path and path.is_file() and path.stat().st_size < 32*1024**2
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest)

def ready(mode):
    try:
        src, dst = paths(mode)
        return valid(src, BUILT) and valid(dst, ORIGINAL)
    except (OSError, RuntimeError):
        return False

def verify(mode):
    src, dst = paths(mode)
    if not dst.samefile(src) or not valid(dst, BUILT) or not os.statvfs(dst).f_flag & os.ST_RDONLY:
        raise RuntimeError('Не удалось подключить проверенный драйвер Vulkan.')

def bind(mode):
    if mode == 1:
        import native_session
        native_session.check_tunnel()
        private = Path('/proc/1/comm').read_text().strip() == 'bash'
    else:
        parent = os.environ.pop('BYONIX_PARENT_MNT', '')
        private = parent and os.readlink('/proc/self/ns/mnt') != parent
        private = private and Path('/proc/self/uid_map').read_text().split() == [str(os.getuid())]*2+['1']
    if not private or not os.getuid() or not ready(mode):
        raise RuntimeError('Неверное окружение Vulkan или несовместимый D3D9.')
    src, dst = paths(mode)
    sp.run(['mount','--bind',src,dst], check=True)
    sp.run(['mount','-o','remount,bind,ro,nosuid,nodev',dst], check=True)
    verify(mode)

def local_command():
    return ['env','BYONIX_PARENT_MNT='+os.readlink('/proc/self/ns/mnt'),
            'unshare','--mount','--map-current-user','--keep-caps',
            e.python(),'-B',str(e.BASE/'byonix24.py'),'local']

if __name__ == '__main__':
    import i18n
    try:
        if sys.argv[1:] == ['online']:
            if e.load()['renderer'] in e.SPECIAL:
                bind(1)
        elif sys.argv[1:] == ['local'] and e.load()['renderer'] in e.SPECIAL:
            bind(2)
            os.execvp('setpriv',['setpriv','--no-new-privs','--inh-caps=-all','--ambient-caps=-all',
                                 '--bounding-set=-all',e.python(),'-B',str(e.BASE/'local.py')])
        else:
            sys.exit(2)
    except (RuntimeError,ValueError,OSError,sp.SubprocessError) as error:
        print(i18n.english(str(error)),file=sys.stderr)
        sys.exit(1)
