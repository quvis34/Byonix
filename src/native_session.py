"""Linux Chromium for local and online games. No changes to BYOND files."""
from contextlib import contextmanager
import hashlib
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess as sp
import sys
import tempfile
import time
import engine as e

ARTIFACTS = {
    'ByonixChromium': 'abff9dca7dba5784846f7f7188dc4adf2c3a24dd28c08683a7fc3d34f876a39a',
    'ByonixView.dll': '1cbfb5473466f6c8785b3acaac29c2e4c44ef013dcf7f106c54e71787180e8dd'
}
PORT = e.LOCAL_PORT
URL = e.LOCAL_URL


def ready():
    try:
        return all(hashlib.sha256((e.BASE/'native'/file).read_bytes()).hexdigest() == digest
                   for file, digest in ARTIFACTS.items()) and os.access(e.BASE/'native/ByonixChromium', os.X_OK)
    except OSError:
        return False


def browser_env():
    env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy') and not k.startswith('QTWEBENGINE_')}
    cfg=e.load()
    theme=cfg.get('theme','light')
    chat=cfg.get('chat_theme') or ('light' if theme=='light' else 'dark')
    env.update(QT_QPA_PLATFORM='xcb',QT_SCALE_FACTOR='1',QT_ENABLE_HIGHDPI_SCALING='0',
               BYONIX_THEME=theme,BYONIX_CHAT_THEME=chat,
               BYONIX_LEGACY_THEME='1' if cfg.get('legacy_theme') else '0',
               BYONIX_SETTINGS=str(e.DATA/'settings.json'))
    bundle=os.environ.get('BYONIX_QT_ROOT','')
    if bundle and Path(bundle).is_absolute():
        root=Path(bundle)
        env.update(QT_PLUGIN_PATH=str(root/'lib/qt6/plugins'),
                   QML_IMPORT_PATH=str(root/'lib/qt6/qml'),QML2_IMPORT_PATH=str(root/'lib/qt6/qml'),
                   QTWEBENGINEPROCESS_PATH=str(root/'lib/qt6/QtWebEngineProcess'),
                   QTWEBENGINE_RESOURCES_PATH=str(root/'share/qt6/resources'),
                   QTWEBENGINE_LOCALES_PATH=str(root/'share/qt6/translations/qtwebengine_locales'))
        libraries=str(root/'lib')
        existing=env.get('LD_LIBRARY_PATH','')
        if existing and existing!=libraries:libraries+=':'+existing
        env['LD_LIBRARY_PATH']=libraries
    return env


def recover_spool(mode):
    # Only the holder of the corresponding session lock may reclaim an empty
    # mount point left by a previous interrupted namespace.
    path=e.profile(mode)/'drive_c/byonix'
    if (path.is_dir() and not path.is_symlink() and not path.is_mount()
            and path.stat().st_uid==os.getuid() and not e.running(mode,True)):
        try:path.rmdir()
        except OSError:pass

@contextmanager
def online_dir():
    """Reserve the mount point outside the child so even an aborted run cleans up."""
    root=e.profile(1)/'drive_c/byonix'
    if not ready() or not (e.folder(1)/'WebView2Loader.dll').is_file():
        raise RuntimeError('Chromium or WebView2 components are missing.')
    try:
        root.mkdir(mode=0o700)
    except FileExistsError:
        raise RuntimeError('C:\\byonix is already in use in the online profile. Disable Chromium or check the folder.')
    try:
        yield root
    finally:
        root.rmdir()


def check_tunnel():
    import session, connection
    if connection.direct_child():return
    if not session.isolated(Path('/proc/self')):
        raise RuntimeError('A separate ss13tun tunnel is required for online panels.')


def mount_online():
    # Both network modes isolate mounts and PIDs before dropping privileges.
    # Only the processes in this mount namespace see the two read-only views.
    check_tunnel()
    root=e.profile(1)/'drive_c/byonix'
    loader=e.folder(1)/'WebView2Loader.dll'
    if (not ready() or not root.is_dir() or root.is_symlink() or any(root.iterdir())
            or not loader.is_file() or loader.is_symlink()
            or os.getuid()==0 or Path('/proc/1/comm').read_text().strip()!='bash'):
        raise RuntimeError('Invalid BYOND environment.')
    sp.run(['mount','-t','tmpfs','-o','mode=0700,noexec,nodev,nosuid,size=40m','tmpfs',root],check=True)
    stock=root/'ByonixStock.dll'
    stock.touch(exist_ok=False)
    for src,dst in ((loader,stock),(e.BASE/'native/ByonixView.dll',loader)):
        sp.run(['mount','--bind',src,dst],check=True)
        sp.run(['mount','-o','remount,bind,ro,nosuid,nodev',dst],check=True)
    (root/'online.flag').touch()


class OnlinePanels:
    """One off-the-record browser per Dream Seeker, inside the game namespace."""
    def __init__(self):
        check_tunnel()
        # A later preference change applies to the next BYOND session.
        self.direct_ns=(os.readlink('/proc/self/ns/net')
                        if os.environ.get('BYONIX_EXPECTED_SOCKS')=='direct' else None)
        self.root=e.profile(1)/'drive_c/byonix'
        if (not self.root.is_mount() or not (self.root/'online.flag').is_file()
                or not (e.folder(1)/'WebView2Loader.dll').samefile(e.BASE/'native/ByonixView.dll')
                or not ready()):
            raise RuntimeError('Could not prepare online panels.')
        self.current=None
        self.browser=None
        self.last_check=0

    def close(self):
        if self.browser and self.browser.poll() is None:
            self.browser.terminate()
            try:self.browser.wait(3)
            except sp.TimeoutExpired:self.browser.kill();self.browser.wait()
        if self.current is not None:
            shutil.rmtree(self.current,ignore_errors=True)
        self.current=self.browser=None

    def tick(self):
        now=time.monotonic()
        if self.current is not None and now-self.last_check>=1:
            self.last_check=now
            if not e.running(1):
                self.close()
            elif self.browser and self.browser.poll() is not None:
                # Do not replay old commands or close the game on a browser crash.
                self.browser=None
                print('Byonix Chromium stopped. Restart the game to restore panels.',flush=True)
        for directory in self.root.glob('panel-*'):
            if (directory==self.current or not re.fullmatch('panel-[0-9]{1,10}',directory.name)
                    or directory.is_symlink() or not directory.is_dir()):
                continue
            if self.direct_ns is None:
                check_tunnel()
            elif os.readlink('/proc/self/ns/net')!=self.direct_ns:
                raise RuntimeError('The session network environment changed.')
            self.close()
            self.current=directory
            self.last_check=now
            self.browser=sp.Popen([e.BASE/'native/ByonixChromium', e.profile(1),directory.name],env=browser_env())
            print('Byonix Chromium started',flush=True)
        return .5 if self.current else .12


@contextmanager
def client_files(prefix, source):
    # A private copy is essential. Never overwrite the original loader.
    spool = prefix/'drive_c/byonix'
    if os.path.lexists(spool):
        raise RuntimeError('C:\\byonix is already in use. Use normal mode.')
    with tempfile.TemporaryDirectory(prefix='byonix-ui-',dir=prefix/'drive_c') as tmp:
        app = Path(tmp)/'bin'
        app.mkdir()
        for name in ['byond.exe','byondcore.dll','byondext.dll','byondwin.dll','dreamseeker.exe','fmodex.dll']:
            shutil.copy2(source/name,app/name)
        shutil.copytree(source.parent/'cfg',app.parent/'cfg')
        shutil.copy2(e.BASE/'native/ByonixView.dll',app/'WebView2Loader.dll')
        spool.mkdir(mode=0o700)
        try:
            yield app
        finally:
            # The scratch tmpfs disappeared with the child namespace.
            spool.rmdir()


def connected_to_local():
    return any(row.split()[2:4]==[f'0100007F:{PORT:04X}','01']
               for row in Path('/proc/net/tcp').read_text().splitlines()[1:])


def run_client(prefix, app, env):
    if {n for _,n in socket.if_nameindex()}!={'lo'} or Path('/proc/net/route').read_text().splitlines()[1:]:
        raise RuntimeError('The test client requires an isolated local network.')
    spool = prefix/'drive_c/byonix'
    if not spool.is_mount():
        raise RuntimeError('The temporary filesystem is unavailable.')
    (spool/'lab.flag').touch()
    qt = sp.Popen([str(e.BASE/'native/ByonixChromium'),str(prefix)],env=browser_env())
    try:
        # Cold QtWebEngine startup can exceed five seconds under memory pressure.
        # Continue immediately on readiness, including on slow first launches.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if qt.poll() is not None:
                raise RuntimeError('Linux Chromium failed to start.')
            if (spool/'qt.ready').exists():
                break
            time.sleep(.05)
        else:
            raise RuntimeError('Linux Chromium did not respond.')
        # Keep the original loader and account UI out of this session.
        sp.run([env['WINESERVER'],'-p3'],env=env,check=True,timeout=10)
        proc = sp.Popen([env['WINELOADER'],str(app/'dreamseeker.exe'),URL],env=env,cwd=app)
        seen = False
        while proc.poll() is None:
            if not seen and connected_to_local():
                print(f'Byonix {e.VERSION} connected to local station',flush=True)
                seen = True
            if qt.poll() is not None:
                raise RuntimeError('Native panels stopped.')
            time.sleep(.5)
        if not seen:
            raise RuntimeError('Could not connect to the local station.')
        sp.run([env['WINESERVER'],'-w'],env=env,timeout=12,check=False)
    finally:
        if qt.poll() is None:
            qt.terminate()
            try:qt.wait(3)
            except sp.TimeoutExpired:qt.kill();qt.wait()


def enter(fd, app):
    prefix=e.profile(2)
    if {n for _,n in socket.if_nameindex()}!={'lo'} or not app.is_relative_to(prefix/'drive_c'):
        raise RuntimeError('Invalid local game environment.')
    sp.run(['ip','link','set','lo','up'],check=True)
    sp.run(['mount','-t','tmpfs','-o','mode=0700,noexec,nodev,nosuid,size=32m','tmpfs',
            str(prefix/'drive_c/byonix')],check=True)
    with socket.socket(fileno=fd) as peer,socket.socket() as listener:
        listener.bind(('127.0.0.1',PORT));listener.listen(16)
        socket.send_fds(peer,[b'L'],[listener.fileno()])
        peer.settimeout(8)
        if peer.recv(1)!=b'R':raise RuntimeError('No local channel.')
    os.execvp('setpriv',['setpriv','--no-new-privs','--inh-caps=-all','--ambient-caps=-all',
                         '--bounding-set=-all',e.python(),'-B',__file__,'inside',str(app)])


def start():
    if not ready() or e.running(2,True):
        raise RuntimeError(f'{e.VERSION} cannot start. Close the local client and check components.')
    recover_spool(2)
    e.snapshot(2)
    with client_files(e.profile(2),e.folder(2)) as app,channel_pair() as pair:
        parent,child=pair
        cmd=['unshare','--map-current-user','--net','--mount','--pid','--fork','--mount-proc','--kill-child',
             '--keep-caps',e.python(),'-B',__file__,'enter',str(child.fileno()),str(app)]
        private=sp.Popen(cmd,pass_fds=(child.fileno(),))
        child.close()
        forward=None
        try:
            parent.settimeout(12)
            msg,fds,_,_=socket.recv_fds(parent,1,1)
            if msg!=b'L' or len(fds)!=1:raise RuntimeError('Could not create the local channel.')
            with socket.socket(fileno=fds[0]) as listener:
                if listener.getsockname()!=('127.0.0.1',PORT):raise RuntimeError('Unexpected listener address.')
                fd=listener.fileno()
                forward=sp.Popen(['socat',f'ACCEPT-FD:{fd},fork',f'TCP4:127.0.0.1:{PORT},nodelay'],
                                 pass_fds=(fd,))
                parent.sendall(b'R')
            if private.wait():raise RuntimeError(f'Byonix {e.VERSION} failed. Disable Chromium for compatibility.')
        finally:
            for p in (private,forward):
                if p and p.poll() is None:
                    p.terminate()
                    try:p.wait(4)
                    except sp.TimeoutExpired:p.kill();p.wait()


@contextmanager
def channel_pair():
    a,b=socket.socketpair()
    with a,b:yield a,b


if __name__=='__main__':
    try:
        if sys.argv[1:] == ['mount-online']:
            mount_online()
        elif sys.argv[1]=='enter':
            enter(int(sys.argv[2]),Path(sys.argv[3]))
        elif sys.argv[1]=='inside':
            run_client(e.profile(2),Path(sys.argv[2]),e.env_for(2,e.load()))
        else:
            raise SystemExit(2)
    except (RuntimeError,OSError,ValueError,sp.SubprocessError) as error:
        print(error,file=sys.stderr)
        sys.exit(1)
