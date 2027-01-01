"""Install a local Byonix distribution without copying any existing Wine prefix."""
import argparse, fcntl, hashlib, json, os, platform, re, shlex, shutil, subprocess as sp
import sys, tarfile, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
PAYLOAD=HERE/'runtime/payload'
sys.path.insert(0,str(HERE/'src'))
import browser_download
import engine as e
import wineenv

BYOND='516.1694_byond.exe'
VC='vc_redist.x86.exe'
SING='sing-box.tar.gz'
SOURCES={
    BYOND:('b58c6fd032db5004834fb9a2d86b681abea41fd7ad856703a716c913c91b3dc5',
           'https://www.byond.com/download/build/516/516.1694_byond.exe'),
    VC:('0c09f2611660441084ce0df425c51c11e147e6447963c3690f97e0b25c55ed64',
        'https://download.visualstudio.microsoft.com/download/pr/3d45ef10-4d79-4d96-ba6f-3b0615ee9602/0C09F2611660441084CE0DF425C51C11E147E6447963C3690F97E0B25C55ED64/VC_redist.x86.exe'),
    SING:('24cadd90f6907ea0c5786a7dd61a3bfc1aa6b6fd0c4455fcf8737b57f6018f33',
          'https://github.com/SagerNet/sing-box/releases/download/v1.14.9/sing-box-1.14.9-linux-amd64.tar.gz')}
# Source path -> installed path. Keep the existing app/main.py entry point.
# Only files needed on the installed machine are copied into the app.
LIBS=('stage','cache','feedback','input','perf','controls')
MAP_DRIVERS=('win32u','win32u-feedback','winex11','winex11-cache',
             'winex11-controls','winex11-input','winex11-perf')
APP_FILES={
    **{'src/'+name:name for name in (
        'main.py','engine.py','i18n.py','theme.py','hub.py','native_session.py','session.py','monitor.py',
        'connection.py','bundle.py','network.py','launch.py','stations.py','local.py',
        'byonix24.py','byonix_log.py','idle.py','notice.py','artwork.py','wineenv.py','provision.py',
        'browser_download.py','service.py','shortcuts.py')},
    **{'src/online/'+name:'online/'+name for name in (
        'launch.py','client.py','relay.py','pager.py','inside.sh','direct.sh','pager.sh',
        'tunnel.json','nsswitch.conf','resolv.conf')},
    **{'assets/banners/'+name:'assets/banners/'+name
       for name in (f'banner-{index:02d}.jpg' for index in range(1, 42))},
    **{'assets/fonts/'+name:'assets/fonts/'+name for name in (
        'NotoSans-Regular.ttf','NotoSans-Bold.ttf','NotoSans-Italic.ttf',
        'NotoSans-BoldItalic.ttf','NotoSans-LICENSE.txt')},
    **{'assets/icons/'+name:'assets/icons/'+name for name in (
        'plus.png','refresh.png','star.png','star-outline.png','github.png','web.png','check-light.svg','stripe.svg')},
    **{name:name for name in (
        'assets/byonix_icon.png','assets/byond_icon.png','assets/byonix.appdata.xml','assets/tick.svg','assets/chevron.svg','LICENSE','README.md','licenses/NOTICE.md',
        'licenses/AUTHORS','licenses/COPYING.LIB','licenses/Wine-LICENSE',
        'licenses/DXVK-LICENSE','licenses/DXBC-SPIRV-LICENSE','licenses/GPL-3.0.txt',
        'licenses/LGPL-3.0.txt','licenses/PyQt6-LICENSE.txt','licenses/PyQt6-sip-LICENSE.txt',
        'licenses/Qt-LICENSE.txt','licenses/Python-LICENSE.txt')},
    **{'runtime/payload/'+name:name for name in (
        'byonix-desktop.exe','byonix-panels.exe','native/ByonixChromium','native/ByonixView.dll',
        'vulkan/d3d9.dll')},
    'runtime/payload/d3d9.dll':'runtime/d3d9.dll',
    'runtime/payload/libbyonix-nosync.so':'runtime/libbyonix-nosync.so',
}
PAYLOAD_FILES=(
    'wine.tar.gz','d3d9.dll','libbyonix-nosync.so','byonix-desktop.exe','byonix-panels.exe',
    'native/ByonixChromium','native/ByonixView.dll','vulkan/d3d9.dll',
    *('map/'+name+'.so' for name in MAP_DRIVERS))

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def verified(path,expected):
    if digest(path)!=expected:raise RuntimeError('Checksum mismatch. Check file '+path.name)
    return path

def say(s):print(s,flush=True)
def require(cond,text):
    if not cond:raise RuntimeError(text)

def verify_payload(root=PAYLOAD):
    manifest_path=root/'SHA256SUMS'
    require(manifest_path.is_file(),'Download the Byonix archive for Linux x86_64 from https://github.com/quvis34/byonix/releases')
    expected=set(PAYLOAD_FILES)
    manifest={}
    for line in manifest_path.read_text().splitlines():
        if not line.strip():continue
        parts=line.split()
        require(len(parts)==2 and re.fullmatch(r'[0-9a-f]{64}',parts[0]),'The package manifest is invalid.')
        sha,name=parts
        require(name in expected and name not in manifest,'Unknown component.')
        manifest[name]=sha
    require(set(manifest)==expected,'The package is incomplete.')
    require(manifest['byonix-desktop.exe']==e.DESKTOP_SHA256
            and manifest['byonix-panels.exe']==e.PANELS_SHA256,
            'Checksum mismatch. Check file byonix-desktop.exe')
    for name,sha in manifest.items():
        verified(root/name,sha)

def data_home():
    return e.DATA.parent

def xdg_dir(key):
    try:
        path=sp.check_output(['xdg-user-dir',key],text=True,timeout=4,stderr=sp.DEVNULL).strip()
        if path and Path(path).is_absolute() and Path(path)!=Path.home():return Path(path)
    except (OSError,sp.SubprocessError):pass
    return None

def artifact(name,options,cache):
    sha,url=SOURCES[name]
    for folder in (options.sources,HERE/'downloads',cache):
        if folder and (folder/name).is_file():return verified(folder/name,sha)
    for folder in (xdg_dir('DOWNLOAD'),Path.home()/'Downloads'):
        if folder and (folder/name).is_file() and digest(folder/name)==sha:return folder/name
    msg=f'Place {name} in {options.sources or HERE/"downloads"} and retry installation. Source {url}'
    if options.offline:raise RuntimeError(msg)
    say('Downloading '+name)
    cache.mkdir(parents=True,exist_ok=True)
    curl=['curl','-q','--fail','--silent','--show-error','--location','--http1.1','--proto','=https','--proto-redir','=https',
          '--max-filesize','120000000','--connect-timeout','12','--max-time','240',
          '--speed-limit','256','--speed-time','15',*wineenv.BROWSER_HEADERS,
          *wineenv._download_args()]
    with tempfile.NamedTemporaryFile(dir=cache) as tmp:
        if sp.run([*curl,'-o',tmp.name,url]).returncode:
            try:browser_download.download(url,Path(tmp.name),timeout=300)
            except Exception:raise RuntimeError(msg)
        verified(Path(tmp.name),sha)
        e.atomic(cache/name,Path(tmp.name).read_bytes())
    return cache/name

def preflight(appimage=False, display=True):
    require((PAYLOAD/'SHA256SUMS').is_file(),'Download the Byonix archive for Linux x86_64 from https://github.com/quvis34/byonix/releases')
    require(sys.platform=='linux' and platform.machine() in ('x86_64','amd64'),'This package is built for Linux x86_64.')
    require(sys.version_info>=(3,11) and hasattr(tarfile,'data_filter'),'Python 3.11.4 or newer is required.')
    require(os.getuid()!=0,'Run as your user, without sudo.')
    libc=platform.libc_ver()
    require(libc[0]=='glibc' and tuple(map(int,libc[1].split('.')[:2]))>=(2,38),'Bundled Wine requires glibc 2.38 or newer.')
    tools='bash cabextract curl ip ss unshare setpriv mount ldd'.split()
    missing=[t for t in tools if not shutil.which(t)]
    if not (shutil.which('7zz') or shutil.which('7z')):missing.append('7zip')
    if not appimage:
        try:import PyQt6.QtNetwork,PyQt6.QtWidgets
        except ImportError:missing.append('PyQt6')
    require(not missing,'Install the dependencies from README.md. Missing: '+', '.join(missing))
    optional=[t for t in ('wmctrl','xrandr') if not shutil.which(t)]
    if optional:
        say('Optional window tools are missing: '+', '.join(optional)+'.')
    if not shutil.which('socat') or not os.access('/dev/net/tun',os.R_OK|os.W_OK):
        say('SOCKS5 mode additionally requires socat and access to /dev/net/tun.')
    require(sp.run(['unshare','--map-current-user','--mount','--pid','--fork','true'],stderr=sp.DEVNULL).returncode==0,
            'User namespaces are disabled on this system.')
    verify_payload()
    if display:
        require(bool(os.getenv('DISPLAY')),'X11 or XWayland is required. For a headless test, use xvfb-run.')
    say('Base dependencies and the Wine package are verified.')

def copy_files(dest):
    for source,relative in APP_FILES.items():
        target=dest/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(HERE/source,target)

def loadable(path, env=None):
    current=os.environ if env is None else env
    existing=current.get('LD_LIBRARY_PATH','')
    libraries=str(path.parent)+(':'+existing if existing else '')
    status=sp.run(['ldd',str(path)],env=dict(current,LD_LIBRARY_PATH=libraries,LC_ALL='C'),capture_output=True,text=True)
    return status.returncode==0 and 'not found' not in status.stderr+status.stdout

def portable_source():
    candidates=[]
    root=os.environ.get('BYONIX_QT_ROOT','')
    if root:candidates.append(Path(root))
    appdir=os.environ.get('APPDIR','')
    if appdir:candidates.append(Path(appdir)/'usr')
    candidates.append(Path(sys.executable).resolve().parents[1])
    for path in candidates:
        try:root=path.resolve()
        except OSError:continue
        if ((root/'bin/python3').is_file() and (root/'lib/qt6/QtWebEngineProcess').is_file()
                and (root/'share/qt6/resources').is_dir()):
            return root
    raise RuntimeError('Bundled Python/Qt runtime is missing from the AppImage.')

def copy_portable_runtime(dest):
    """Copy the AppImage Python and Qt runtime so background work survives unmount."""
    source=portable_source()
    root=dest/'runtime/portable'
    (root/'bin').mkdir(parents=True,exist_ok=True)
    shutil.copy2(source/'bin/python3',root/'bin/python3.real')
    (root/'bin/python3.real').chmod(0o755)
    qt_conf=source/'bin/qt.conf'
    if qt_conf.is_file():shutil.copy2(qt_conf,root/'bin/qt.conf')
    version='python%d.%d' % sys.version_info[:2]
    stdlib=source/'lib'/version
    require(stdlib.is_dir(),'Bundled Python library is incomplete.')
    ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo')
    shutil.copytree(stdlib,root/'lib'/version,symlinks=False,ignore=ignore)
    shutil.copytree(source/'lib/qt6',root/'lib/qt6',symlinks=False)
    shutil.copytree(source/'share/qt6',root/'share/qt6',symlinks=False)
    lib=root/'lib'
    for path in (source/'lib').iterdir():
        if path.is_file() and not path.is_symlink():
            shutil.copy2(path,lib/path.name)
    wrapper='''#!/bin/sh
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
export PYTHONHOME="$ROOT"
unset PYTHONPATH
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
export PATH="$ROOT/bin${PATH:+:$PATH}"
export LD_LIBRARY_PATH="$ROOT/lib"
export QT_PLUGIN_PATH="$ROOT/lib/qt6/plugins"
export QML_IMPORT_PATH="$ROOT/lib/qt6/qml"
export QML2_IMPORT_PATH="$ROOT/lib/qt6/qml"
export QTWEBENGINEPROCESS_PATH="$ROOT/lib/qt6/QtWebEngineProcess"
export QTWEBENGINE_RESOURCES_PATH="$ROOT/share/qt6/resources"
export QTWEBENGINE_LOCALES_PATH="$ROOT/share/qt6/translations/qtwebengine_locales"
export BYONIX_QT_ROOT="$ROOT"
exec "$ROOT/bin/python3.real" -B "$@"
'''
    script=root/'bin/python3'
    script.write_text(wrapper,encoding='utf-8')
    script.chmod(0o755)
    require(loadable(root/'bin/python3.real',env=e.portable_environment(root)),
            'Bundled Python runtime failed to load.')
    return root

def runtime(dest,sing):
    copy_files(dest)
    say('Unpacking Wine and graphics drivers…')
    with tarfile.open(PAYLOAD/'wine.tar.gz') as t:
        require(all(m.name.split('/')[0]=='runtime' and '..' not in m.name.split('/') and
                    (m.isfile() or m.isdir()) for m in t),'Invalid Wine image.')
        t.extractall(dest,filter='data')
    for lib in ['ntdll.so','winex11.so','win32u.so']:
        require(loadable(dest/'runtime/lib/wine/x86_64-unix'/lib),'Missing libraries for '+lib+'. Check ldd and X11 dependencies.')
    for script in LIBS:sp.run(['bash',HERE/'runtime/map'/(script+'.sh'),dest],check=True)
    exe=dest/'native/ByonixChromium'
    import native_session
    verified(exe,native_session.ARTIFACTS['ByonixChromium'])
    if not loadable(exe):
        say('Rebuilding ByonixChromium for the installed Qt version…')
        require(shutil.which('g++') and shutil.which('pkg-config'),'Install g++, pkg-config and the Qt6 WebEngine/XCB headers.')
        args=shlex.split(sp.check_output(['pkg-config','--cflags','--libs','Qt6WebEngineWidgets','xcb'],text=True))
        sp.run(['g++','-std=c++20','-O2','-fPIC',HERE/'src/native/chromium.cpp',*args,'-o',exe],check=True)
        require(loadable(exe),'Qt6 WebEngine failed to load.')
        ns=dest/'native_session.py'
        ns.write_text(ns.read_text().replace(native_session.ARTIFACTS['ByonixChromium'],digest(exe)))
    if sing:
        (dest/'bin').mkdir()
        with tarfile.open(sing) as t:
            for name in ('sing-box','LICENSE'):
                f=t.extractfile('sing-box-1.14.9-linux-amd64/'+name)
                target=dest/'bin'/name
                with target.open('wb') as out:shutil.copyfileobj(f,out)
        (dest/'bin/sing-box').chmod(0o755)
    cmd=dest/'bin/sing-box' if sing else shutil.which('sing-box')
    if cmd and sp.run([cmd,'check','-c',dest/'online/tunnel.json']).returncode:
        say('SOCKS5 mode requires a compatible sing-box.')

def unpack(b,v,work):
    client=work/'client'
    client.mkdir()
    files=['byond.exe','dreamseeker.exe','byondcore.dll','byondext.dll','byondwin.dll','fmodex.dll','WebView2Loader.dll']
    sp.run([shutil.which('7zz') or shutil.which('7z'),'x','-y','-o'+str(client),b,'cfg/*','directx/*.cab',
            *['bin/'+name for name in files]],stdout=sp.DEVNULL,check=True)
    require(all((client/'bin'/f).stat().st_size>10000 for f in files),'The BYOND archive is missing components.')
    for name in ('D3DCompiler_43','d3dx9_43'):
        cab=client/'directx'/('Jun2010_'+name+'_x86.cab')
        sp.run(['cabextract','-q','-L','-d',work,'-F',name+'.dll',cab],check=True)
    for f,source in [('a11',v),('mfc140u.dll_x86',work/'a11')]:
        sp.run(['cabextract','-q','-d',work,'-F',f,source],check=True)
    (work/'mfc140u.dll_x86').rename(work/'mfc140u.dll')
    return client

def prefix(dest,profile,work,client):
    profile.mkdir(mode=0o700)
    nosync=dest/'runtime/libbyonix-nosync.so'
    extra={'LD_PRELOAD':str(nosync)} if nosync.is_file() else {}
    env=dict(os.environ,WINEPREFIX=str(profile),WINELOADER=str(dest/'render26/bin/wine'),
             WINESERVER=str(dest/'render26/bin/wineserver'),WINEDEBUG='-all',
             WINEDLLOVERRIDES='winemenubuilder.exe=d;mscoree,mshtml=',**extra)
    wine=env['WINELOADER']
    with (work/'wine.log').open('ab') as log:
        def run(*cmd):sp.run(cmd,env=env,cwd=work,timeout=80,check=True,stdout=log,stderr=log)
        run(wine,'wineboot.exe','-i')
        try:
            for name in ['d3d9','d3dx9_43','d3dcompiler_43','mfc140u']:
                run(wine,'reg','add',r'HKCU\Software\Wine\DllOverrides','/v','*'+name,'/d','native','/f')
        finally:run(env['WINESERVER'],'-w')
    require(e.check_reg(profile),'Wine did not create the profile registry.')
    # Fresh profile only. Do not mix BYOND settings with other Wine installations.
    for link in (profile/'drive_c/users').glob('*/*'):
        if link.is_symlink():
            link.unlink()
            link.mkdir()
    system=profile/'drive_c/windows/syswow64'
    for name in ('d3d9.dll','mfc140u.dll','d3dx9_43.dll','d3dcompiler_43.dll'):
        if (system/name).is_symlink():(system/name).unlink()
        shutil.copyfile((PAYLOAD if name=='d3d9.dll' else work)/name,system/name)
    app=profile/'drive_c/Program Files (x86)/BYOND'
    for folder in ('bin','cfg'):shutil.copytree(client/folder,app/folder)
    wineenv.ensure_gecko(profile=profile)

def desktop_arg(arg):
    arg=str(arg)
    require(not any(c in arg for c in '\n\r\x00'),'Invalid installation path.')
    arg=re.sub(r'(["`$\\])',r'\\\1',arg)
    return '"'+arg.replace('\\','\\\\').replace('%','%%')+'"'

def shortcuts(dest,options):
    py=sys.executable
    entry=dest/'main.py'
    wrapper='#!/bin/sh\nexec '+shlex.join([py,'-B',str(entry)])+' "$@"\n'
    files={Path.home()/'.local/bin/byonix':(wrapper.encode(),0o755)}
    if not options.no_desktop:
        cmd='Exec='+desktop_arg(py)+' -B '+desktop_arg(entry)+' %u'
        template=(HERE/'assets/byonix.desktop').read_text().replace('Exec=byonix %u',cmd).encode()
        files[data_home()/'applications/byonix.desktop']=(template,0o644)
        files[data_home()/'metainfo/io.github.quvis34.Byonix.metainfo.xml']=(
            (HERE/'assets/byonix.appdata.xml').read_bytes(),0o644)
        files[data_home()/'icons/hicolor/48x48/apps/byonix.png']=((HERE/'assets/byonix_icon.png').read_bytes(),0o644)
        if options.desktop:
            directory=xdg_dir('DESKTOP')
            require(directory,'Set the desktop directory in xdg-user-dirs or drop --desktop.')
            files[directory/'byonix.desktop']=(template,0o755)
    return files

def inspect_install(dest):
    sp.run([sys.executable,'-B','-c',"""
import engine as e, native_session as n, byonix24, main
if not (e.runtime_ok() and n.ready() and byonix24.ready(1) and e.check_reg(e.profile())
    and (e.folder()/'dreamseeker.exe').is_file()):
    raise RuntimeError('Installed Byonix verification failed.')
"""],cwd=dest,check=True)

def graphics():
    from ctypes.util import find_library
    if not find_library('vulkan'):return 'WineD3D'
    if shutil.which('vulkaninfo'):
        try:
            info=sp.run(['vulkaninfo','--summary'],capture_output=True,timeout=12,env=dict(os.environ,LC_ALL='C'))
            if not re.search(rb'apiVersion\s*=\s*1\.(?:[3-9]|[1-9][0-9]+)\.',info.stdout):return 'WineD3D'
        except (OSError,sp.SubprocessError):return 'WineD3D'
    return 'Vulkan'


def install_marker(build=''):
    return e.VERSION+('\n'+build if build else '')+'\n'

def appimage_ready(dest, build=None):
    """Return True only for a complete app directory for this release and build."""
    try:
        lines=(dest/'.byonix-install').read_text().splitlines()
        if not lines or lines[0].strip()!=e.VERSION:return False
        installed=lines[1].strip() if len(lines)>1 else ''
        if build is not None and installed!=build:return False
        portable=dest/'runtime/portable'
        return ((dest/'main.py').is_file() and (dest/'native/ByonixChromium').is_file()
                and (dest/'runtime/share/wine/wine.inf').is_file()
                and (portable/'bin/python3').is_file() and (portable/'bin/python3.real').is_file()
                and (portable/'lib/qt6/QtWebEngineProcess').is_file())
    except OSError:
        return False


def init_settings(*, renderer=None):
    """Initialize only missing shared settings; never replace user choices."""
    if not (e.DATA/'settings.json').is_file():
        e.save(dict(e.DEFAULT,native_online=True,native_local=True,autostart_byond=True,
                    renderer=renderer or graphics()))
    if not os.path.lexists(e.DATA/'proxy.json'):
        import connection
        connection.save_direct()


def optional_sing_box(cache):
    if shutil.which('sing-box') and not (cache/SING).is_file():
        return None
    try:
        return artifact(SING, argparse.Namespace(sources=None,offline=False),cache)
    except (OSError,RuntimeError) as err:
        say('Installing without the optional sing-box. '+str(err))
        return None


def install_appimage(dest, *, renderer=None, build='', sing=None):
    """Atomically install this AppImage release into the user's data directory."""
    dest=Path(dest).resolve()
    e.DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (e.DATA/'appimage-setup.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if appimage_ready(dest,build):return False
        dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        stage=Path(tempfile.mkdtemp(dir=dest.parent,prefix='.install-'))
        old=None
        try:
            runtime(stage,sing)
            copy_portable_runtime(stage)
            (stage/'.byonix-install').write_text(install_marker(build))
            if os.path.lexists(dest):
                old=dest.with_name(dest.name+'.old-'+str(os.getpid()))
                os.replace(dest,old)
            os.replace(stage,dest)
        except BaseException:
            if old is not None and not os.path.lexists(dest):
                os.replace(old,dest)
            shutil.rmtree(stage,ignore_errors=True)
            raise
        if old is not None:shutil.rmtree(old,ignore_errors=True)
        return True


def install_lite(dest,options):
    """Install the launcher only. BYOND and its components are provisioned later."""
    files=shortcuts(dest,options)
    require(e.BYOND==e.DATA/'byond','A different BYOND folder is already configured. Installation stopped.')
    for path in [dest,e.DATA/'settings.json',*files]:
        require(not os.path.lexists(path),'Already exists: '+str(path)+'. Installation stopped to preserve data.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/'app'
        stage.mkdir()
        sing=None if options.no_sing_box else optional_sing_box(e.DATA/'downloads')
        runtime(stage,sing)
        (stage/'.byonix-install').write_text(install_marker())
        stage.rename(dest)
        created=[]
        try:
            e.save(dict(e.DEFAULT,native_online=True,native_local=True,autostart_byond=True,
                        renderer=graphics()))
            created.append(e.DATA/'settings.json')
            if not os.path.lexists(e.DATA/'proxy.json'):
                import connection
                connection.save_direct()
                created.append(e.DATA/'proxy.json')
            for file,(data,mode) in files.items():
                e.atomic(file,data)
                created.append(file)
                file.chmod(mode)
        except BaseException:
            for path in reversed(created):
                if path.is_dir():shutil.rmtree(path,ignore_errors=True)
                else:path.unlink(missing_ok=True)
            dest.rename(stage)
            raise
    say('Launcher installed. BYOND and components will be downloaded on first launch.')
    say('Start it from the application menu or run ~/.local/bin/byonix')

def install(options):
    dest=(options.prefix or e.DATA/'app').resolve()
    e.DATA.mkdir(exist_ok=True,parents=True,mode=0o700)
    lock=(e.DATA/'setup.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if (dest/'main.py').is_file() and (dest/'.byonix-install').is_file():
        try:
            installed=(dest/'.byonix-install').read_text().splitlines()[0].strip()
        except (OSError,IndexError):
            installed=''
        if installed!=e.VERSION:
            raise RuntimeError(f'Byonix {installed or "unknown"} is installed at {dest}; this installer is {e.VERSION}. Back up and remove that directory, or use the AppImage which updates in place.')
        say('Byonix is already installed. Keeping current profiles and settings.')
        return
    if not options.offline and options.sources is None:
        install_lite(dest,options)
        return
    files=shortcuts(dest,options)
    require(e.BYOND==e.DATA/'byond','A different BYOND folder is already configured. Installation stopped.')
    for path in [dest,e.BYOND,e.DATA/'settings.json',e.DATA/'backup',*files]:
        require(not os.path.lexists(path),'Already exists: '+str(path)+'. Installation stopped to preserve data.')
    cache=e.DATA/'downloads'
    b=artifact(BYOND,options,cache)
    v=artifact(VC,options,cache)
    sing=None
    if not options.no_sing_box and (not shutil.which('sing-box') or (options.sources and (options.sources/SING).is_file())):
        try:sing=artifact(SING,options,cache)
        except (OSError,RuntimeError) as err:
            say('Installing without the extra sing-box. '+str(err))
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp,tempfile.TemporaryDirectory(dir=e.DATA) as prep:
        work=Path(prep)
        client=unpack(b,v,work)
        stage=Path(tmp)/'app'
        stage.mkdir()
        runtime(stage,sing)
        (stage/'.byonix-install').write_text(install_marker())
        stage.rename(dest)
        created=[]
        try:
            e.BYOND.mkdir()
            created.append(e.BYOND)
            say('Creating shared Wine prefix…')
            prefix(dest,e.profile(),work,client)
            renderer=graphics()
            say('Selected graphics mode “'+renderer+'”.')
            e.save(dict(e.DEFAULT,native_online=True,native_local=True,renderer=renderer))
            created.append(e.DATA/'settings.json')
            # Only initialize a brand-new install. Missing or corrupt settings on
            # an existing installation must never silently disable a proxy.
            if not os.path.lexists(e.DATA/'proxy.json'):
                import connection
                connection.save_direct()
                created.append(e.DATA/'proxy.json')
            inspect_install(dest)
            (e.DATA/'backup').mkdir()
            created.append(e.DATA/'backup')
            e.snapshot(1)
            for file,(data,mode) in files.items():
                e.atomic(file,data)
                created.append(file)
                file.chmod(mode)
        except BaseException:
            if (work/'wine.log').is_file():e.atomic(e.DATA/'setup.log',(work/'wine.log').read_bytes())
            for path in reversed(created):
                if path.is_dir():path.rename(work/path.name)
                else:path.unlink(missing_ok=True)
            dest.rename(stage)
            raise
    say('Done. Start it from the application menu or run ~/.local/bin/byonix')
    say('Choose a direct connection or SOCKS5 in Settings → Proxy.')

def main():
    parser=argparse.ArgumentParser(description='Byonix for Linux x86_64')
    parser.add_argument('--prefix',type=Path,help='program installation directory')
    parser.add_argument('--sources',type=Path,help='installer files directory')
    parser.add_argument('--offline',action='store_true',help='do not download from the internet')
    parser.add_argument('--no-sing-box',action='store_true',help='do not download the SOCKS5 component')
    parser.add_argument('--check',action='store_true',help='check the system and package')
    desktop=parser.add_mutually_exclusive_group()
    desktop.add_argument('--desktop',action='store_true',help='also create a desktop shortcut')
    desktop.add_argument('--no-desktop',action='store_true',help='skip shortcuts')
    options=parser.parse_args()
    preflight()
    if not options.check:install(options)

if __name__=='__main__':
    try:main()
    except (OSError,RuntimeError,tarfile.TarError,sp.SubprocessError,ValueError,KeyError) as error:
        sys.exit('Installation error. '+str(error))
