"""Start the read-only, compressed Wine bundle before creating private namespaces."""
import fcntl, hashlib, os, shutil, subprocess as sp, tempfile, time
from pathlib import Path

BASE=Path(__file__).resolve().parent
DIR=BASE/'lite'
TREE=DIR/'tree'
IMAGE=DIR/'wine.sqfs'
TOOL=DIR/'squashfuse_ll'

def compact():
    return (BASE/'runtime').is_symlink() and (BASE/'runtime').readlink()==Path('lite/tree/runtime')

def available():
    if not compact():return False
    try:
        return (IMAGE.stat().st_size>0 and (DIR/'wine.sha256').is_file()
                and (os.access(TOOL,os.X_OK) or bool(shutil.which('unsquashfs'))))
    except OSError:return False

def ready():
    return all((TREE/d/'bin/wine').is_file() and (TREE/d/'bin/wineserver').is_file()
               for d in ('runtime','vpn'))

def ensure():
    if not compact():return
    with (DIR/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if ready():return
        with IMAGE.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=(DIR/'wine.sha256').read_text().split()[0]:
                raise RuntimeError('Контрольная сумма образа Wine не совпала.')
        TREE.mkdir(exist_ok=True)
        if os.access('/dev/fuse',os.R_OK|os.W_OK) and os.access(TOOL,os.X_OK):
            import service
            try:
                service.run('byonix-wine-data',[str(TOOL),'-f','-s','-o','ro,nodev,nosuid',
                                              str(IMAGE),str(TREE)],timeout=10)
            except (OSError,sp.SubprocessError):pass
            else:
                for _ in range(240):
                    if ready():return
                    time.sleep(.05)
        if ready():return
        if TREE.is_mount() or any(TREE.iterdir()) or not shutil.which('unsquashfs'):
            raise RuntimeError('Не удалось открыть сжатый комплект Wine.')
        # In a session without FUSE, extract once, without touching any prefix.
        with tempfile.TemporaryDirectory(dir=DIR) as tmp:
            out=Path(tmp)/'tree'
            sp.run(['unsquashfs','-quiet','-no-progress','-processors','2','-d',str(out),
                    str(IMAGE)],check=True,timeout=150)
            os.replace(out,TREE)
        if not ready():raise RuntimeError('Ошибка распаковки комплекта Wine.')

if __name__=='__main__':
    import sys, i18n
    try:ensure()
    except Exception as error:
        print(i18n.english(str(error)),file=sys.stderr)
        sys.exit(1)

def release_if_idle():
    """Called on the host after the private online namespace is gone."""
    if not compact() or not TREE.is_mount():return
    import engine
    with (engine.DATA/'play.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        import service
        own=os.environ.get('BYONIX_SERVICE_NAME','')
        if service.backend()=='systemd':
            others=sp.check_output(['systemctl','--user','list-units','--plain','--no-legend',
                                   '--state=active,activating','byonix-1-*','byonix-2-*',
                                   'byonix-radmin-*','radmin-byonix-proxy.service'],text=True)
            for line in others.splitlines():
                unit=line.split()[0] if line.strip() else ''
                if unit and unit.removesuffix('.service')!=own and '/'+unit not in Path('/proc/self/cgroup').read_text():return
        else:
            for name in service.active_names(('byonix-1-','byonix-2-','byonix-radmin-','radmin-byonix-proxy')):
                if name!=own:return
        if any(engine.running(i,True) for i in range(3)):return
        service.stop('byonix-wine-data')
