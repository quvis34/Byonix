"""Private Wine environment for BYOND, never the Radmin service."""
import hashlib, json, os, re, socket, subprocess as sp, sys, tempfile, time
from pathlib import Path
from ipaddress import ip_address
import wineenv, i18n

VERSION='0.3.2-beta'
CHROMIUM_LABEL=f'Chromium · Byonix {VERSION}'
BASE=Path(__file__).resolve().parent
def data_dir():
    xdg=Path(os.environ.get('XDG_DATA_HOME',''))
    base=xdg if xdg.is_absolute() else Path.home()/'.local/share'
    current=base/'byonix'
    legacy=base/'byonixloader'
    if not current.exists() and legacy.is_dir():return legacy
    return current

DATA=data_dir()
PORTABLE='runtime/portable'
def portable_root(base=None):
    root=(Path(base) if base is not None else BASE)/PORTABLE
    return root if (root/'bin/python3').is_file() and (root/'bin/python3.real').is_file() else None

def python(base=None):
    root=portable_root(base)
    return str(root/'bin/python3') if root else sys.executable

def portable_environment(root, env=None):
    root=Path(root)
    result=os.environ.copy() if env is None else dict(env)
    result.pop('PYTHONHOME',None)
    result.pop('PYTHONPATH',None)
    result.update(PYTHONHOME=str(root),PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
                  BYONIX_QT_ROOT=str(root),LD_LIBRARY_PATH=str(root/'lib'),
                  QT_PLUGIN_PATH=str(root/'lib/qt6/plugins'),
                  QML_IMPORT_PATH=str(root/'lib/qt6/qml'),
                  QML2_IMPORT_PATH=str(root/'lib/qt6/qml'),
                  QTWEBENGINEPROCESS_PATH=str(root/'lib/qt6/QtWebEngineProcess'),
                  QTWEBENGINE_RESOURCES_PATH=str(root/'share/qt6/resources'),
                  QTWEBENGINE_LOCALES_PATH=str(root/'share/qt6/translations/qtwebengine_locales'))
    path=result.get('PATH','')
    result['PATH']=str(root/'bin')+(os.pathsep+path if path else '')
    return result

def layout():
    try:
        cfg=json.loads((DATA/'layout.json').read_text())
        if not isinstance(cfg,dict):raise ValueError
        return cfg
    except FileNotFoundError:return {}
    except (ValueError,OSError) as exc:raise RuntimeError('Проверь layout.json в каталоге Byonix.') from exc

LAYOUT=layout()
BYOND=Path(LAYOUT.get('byond_root',DATA/'byond')).expanduser()
if not BYOND.is_absolute():raise RuntimeError('byond_root должен быть абсолютным путём.')
DEFAULT_PREFIX='prefix-main'
LEGACY_PREFIX='prefix-online'
PREFIX=None
raw_prefixes=LAYOUT.get('prefixes',{})
if not isinstance(raw_prefixes,dict):raise RuntimeError('Проверь prefixes в layout.json.')
_value=raw_prefixes.get(DEFAULT_PREFIX)
if _value is None:
    _value=raw_prefixes.get(LEGACY_PREFIX)
if _value is not None:
    if (not isinstance(_value,str) or not _value.strip() or any(ch in _value for ch in '\x00\r\n')):
        raise RuntimeError('Проверь prefixes в layout.json.')
    _path=Path(_value).expanduser()
    if not _path.is_absolute():raise RuntimeError('Путь префикса должен быть абсолютным.')
    PREFIX=_path
LOCAL_PORT=LAYOUT.get('local_port',1337)
if type(LOCAL_PORT)!=int or not 1<=LOCAL_PORT<=65535:raise RuntimeError('Проверь local_port.')
LOCAL_URL=f'byond://127.0.0.1:{LOCAL_PORT}'
LOCAL_UNIT=LAYOUT.get('local_service','')
if LOCAL_UNIT and not re.fullmatch(r'[A-Za-z0-9_][a-zA-Z0-9_.@-]*[.]service',LOCAL_UNIT):
    raise RuntimeError('Проверь local_service.')
HELPER=BASE/'byonix-panels.exe'
DESKTOP_SHA256='3571812ffdc40089380451cde390499db1585c661d7a31a4685c88f89250bd41'
PANELS_SHA256='7a0b354c60282ee5bf6ab981a2253a7ad35d06c7ccd674ac3ad6ce6b594fcae8'
NAMES=['Radmin VPN','Онлайн BYOND','Локальная станция SS13']
THEMES=['light','dark','midnight','amoled']
COLOR_DEFAULTS=dict(ui_bg='#25252a',ui_panel='#202025',ui_input='#2e2e37',ui_control='#464966',
                    ui_border='#6b6f8f',ui_text='#eeeeee',ui_muted='#aaaaaa',ui_accent='#3e6c45')
SERVER_ORDER=('server','mode','map','ping','round_time','players','connect')
SERVER_COLUMNS=('mode','map','ping','round_time','players')
DEFAULT_COLUMNS={key:True for key in SERVER_COLUMNS}
SERVER_DETAILS=('players','map','ping','mode','round_id','round_time','game_state','version','address','extra')
DEFAULT_DETAILS={key:True for key in SERVER_DETAILS}
DEFAULT_DETAILS['extra']=False
LOG_LEVELS=('error','warning','info','debug')
LOG_SIZES=(256,512,1024,4096)
DEFAULT=dict(fps=60,monitor=False,settings_tab=1,language='', autostart_byond=True, renderer='DXVK',ui_theme='byonix',theme='light',chat_theme='',legacy_theme=False,panels=True,native_local=False,native_online=False,web=6,compact=True,quiet=False,mode=1,address='',guard=True,init_system='auto',proxy_launcher=True,proxy_game=True,proxy_byond=False,proxy_block=True,proxy_bypass_regions=False,proxy_debug=False,wine_version='byonix',wine_path='',byond_version=wineenv.DEFAULT_BYOND,web_engine='auto',wine_egl='auto',wine_debug='-all',wine_dll_overrides='',dxvk_hud='',dxvk_config='',wine_env='',server_columns=dict(DEFAULT_COLUMNS),server_order=list(SERVER_ORDER),server_details=dict(DEFAULT_DETAILS),log_enabled=True,log_level='info',log_launcher=True,log_network=True,log_proxy=True,log_launch=True,log_max_kb=1024,**COLOR_DEFAULTS)
SWITCH_VIEW='Для смены браузера полностью выйди из фонового BYOND и запусти игру ещё раз.'
SWITCH_WEB='Для смены движка браузера полностью выйди из фонового BYOND и запусти игру ещё раз.'

def runtime_dir():
    # Keep UNIX sockets short and private even on desktops without logind.
    uid=os.getuid()
    for path in (Path(os.getenv('XDG_RUNTIME_DIR','')), Path('/run/user')/str(uid)):
        try:
            if (path.is_absolute() and path.is_dir() and path.stat().st_uid==uid
                    and not path.stat().st_mode & 0o077 and len(os.fsencode(path))<78):
                return path
        except OSError:pass
    directory=Path('/tmp')/f'byonix-{uid}'
    directory.mkdir(mode=0o700,exist_ok=True)
    metadata=directory.lstat()
    if (directory.is_symlink() or metadata.st_uid!=uid or metadata.st_mode & 0o077
            or not directory.is_dir()):
        raise RuntimeError('Укажи защищённую папку XDG_RUNTIME_DIR.')
    return directory

def online_view():
    path=runtime_dir()/'ss13-online/view'
    try:return path.read_text().strip()
    except OSError:return 'webview2'
SPECIAL={'Vulkan':'3','DXVK Trace':'1'}
RENDERER_ALIASES={'Byonix Vulkan':'Vulkan'}
SWITCH_DRIVER='Для смены графики полностью выйди из фонового BYOND и запусти игру ещё раз.'
def online_driver():
    path=runtime_dir()/'ss13-online/renderer'
    try:return RENDERER_ALIASES.get(path.read_text().strip(), path.read_text().strip())
    except OSError:return 'DXVK'
def online_wine():
    path=runtime_dir()/'ss13-online/wine'
    try:return path.read_text().strip()
    except OSError:return ''
def online_web():
    path=runtime_dir()/'ss13-online/web'
    try:return path.read_text().strip()
    except OSError:return ''
SWITCH_WINE='Для смены версии Wine полностью выйди из фонового BYOND и запусти игру ещё раз.'
RENDERERS=[*SPECIAL,'DXVK','DXVK 2.2','DXVK Hybrid','DXVK Direct','DXVK Classic','WineD3D']
REG=('system.reg','user.reg','userdef.reg')
UA='--user-agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/80.0.0.0 Safari/537.36 Edg/109.0.1518.140"'
os.umask(0o077)

def load():
    conf=DEFAULT.copy()
    raw={}
    try:
        raw=json.loads((DATA/'settings.json').read_text())
        for k,v in DEFAULT.items():
            if type(raw.get(k))==type(v):conf[k]=raw[k]
    except (OSError,ValueError,AttributeError): pass
    conf['renderer']=RENDERER_ALIASES.get(conf.get('renderer'), conf.get('renderer'))
    old_order_missing=not isinstance(raw,dict) or 'server_order' not in raw
    for k,values in dict(fps=[30,60,90,120,0],web=[4,6,8,0],mode=[1,2],renderer=RENDERERS,ui_theme=['byonix','light','dark','dark_red','dark_purple','midnight','emerald','copper','system','custom'],theme=THEMES,chat_theme=['','light','dark'],init_system=['auto','systemd','runit','openrc','none'],log_level=LOG_LEVELS,log_max_kb=LOG_SIZES,settings_tab=[1,5,7,6,4,8,2]).items():
        if conf[k] not in values:conf[k]=DEFAULT[k]
    for k,value in COLOR_DEFAULTS.items():
        color=conf.get(k)
        if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):
            conf[k]=value
        else:
            conf[k]=color.lower()
    order=conf.get('server_order')
    if not isinstance(order,list):order=[]
    clean=[]
    for key in order:
        if key in SERVER_ORDER and key not in clean:clean.append(key)
    for key in SERVER_ORDER:
        if key not in clean:clean.append(key)
    conf['server_order']=clean
    columns=conf.get('server_columns')
    if old_order_missing or not isinstance(columns,dict):columns={}
    conf['server_columns']={key:bool(columns.get(key,DEFAULT_COLUMNS[key])) for key in SERVER_COLUMNS}
    details=conf.get('server_details')
    if not isinstance(details,dict):details={}
    conf['server_details']={key:bool(details.get(key,DEFAULT_DETAILS[key])) for key in SERVER_DETAILS}
    if not wineenv.valid_wine_id(conf.get('wine_version')):
        conf['wine_version']='byonix'
    path=conf.get('wine_path')
    if not isinstance(path,str) or len(path)>4096 or any(ch in path for ch in '\x00\r\n'):
        conf['wine_path']=''
    else:
        conf['wine_path']=path.strip()
    if not wineenv.valid_byond(conf.get('byond_version')):
        conf['byond_version']=wineenv.DEFAULT_BYOND
    if conf.get('web_engine') not in wineenv.WEB_ENGINES:
        conf['web_engine']='auto'
    if conf.get('wine_egl') not in wineenv.EGL_MODES:
        conf['wine_egl']='auto'
    for key,normalizer,fallback in (
        ('wine_debug',wineenv.normalize_debug,'-all'),
        ('wine_dll_overrides',wineenv.normalize_dll,''),
        ('dxvk_hud',wineenv.normalize_hud,''),
        ('dxvk_config',wineenv.normalize_config,''),
        ('wine_env',wineenv.normalize_env,'')):
        try:conf[key]=normalizer(conf.get(key,fallback))
        except ValueError:conf[key]=fallback
    raw_language=raw.get('language') if isinstance(raw,dict) else None
    conf['language']=raw_language if raw_language in ('en','ru') else i18n.detect_language()
    pinned=RENDERER_ALIASES.get(os.environ.get('BYONIX_SESSION_RENDERER'), os.environ.get('BYONIX_SESSION_RENDERER'))
    if pinned in RENDERERS:conf['renderer']=pinned
    pinned_wine=os.environ.get('BYONIX_SESSION_WINE')
    if wineenv.valid_wine_id(pinned_wine):conf['wine_version']=pinned_wine
    pinned_web=os.environ.get('BYONIX_SESSION_WEB')
    if pinned_web in wineenv.WEB_ENGINES:conf['web_engine']=pinned_web
    return conf

# Each game launch runs in its own interpreter. Pin its Wine tree for the session.
def wine_tree(renderer):
    renderer=RENDERER_ALIASES.get(renderer,renderer)
    if renderer=='Vulkan' and (BASE/'render26').is_dir():return BASE/'render26'
    if renderer in SPECIAL:renderer='DXVK'
    if renderer=='DXVK' and (BASE/'render23').is_dir():return BASE/'render23'
    if renderer=='DXVK 2.2':renderer='DXVK'
    if renderer=='DXVK' and (BASE/'input2').is_dir():return BASE/'input2'
    if renderer in ('DXVK','DXVK Hybrid') and (BASE/'responsive').is_dir():return BASE/'responsive'
    if renderer=='DXVK' and (BASE/'tiled').is_dir():return BASE/'tiled'
    if renderer in ('DXVK','DXVK Direct') and (BASE/'render').is_dir():return BASE/'render'
    return BASE/'runtime'

RUNTIME=wine_tree(load()['renderer'])
FAST=RUNTIME.name in ('render','tiled','responsive','input2','render23','render26')
X11_HASH=('83a46f19fd0cdaf6945421f875abb01f30694afc04f7f3d09163dec2f6c0e276' if RUNTIME.name=='render26' else
          'd9233213e2b1d49412782483731ee4f975d5e28370fd141cb8f4d4a161693588' if RUNTIME.name=='render23' else
          '6bc6b08573d66f23af3657c6b76a74d42b16d813a294ddf96359ec558ec39250' if RUNTIME.name=='input2' else
          'edf2b004dacd39533c9cc3c43ff637aa5f9e425c89a3a0d7a093284b87875a18' if RUNTIME.name in ('tiled','responsive') else
          '372ab2d88226d7d65dfdc709efe3ca1dd7c4f636c863c61fee428fd3764fc915')
BIN=RUNTIME/'bin'
WINE=BIN/'wine'
SERVER=BIN/'wineserver'

def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(f.name,path)
    d=os.open(path.parent,os.O_DIRECTORY)
    try:os.fsync(d)
    finally:os.close(d)

def save(conf):
    atomic(DATA/'settings.json',json.dumps(conf,ensure_ascii=False,indent=2).encode())

def address(s):
    s=re.sub(r'^byond://','',s.strip(),flags=re.I).removesuffix('/')
    if not s:return ''
    m=re.fullmatch(r'(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]{1,253}):([0-9]{1,5})',s)
    if not m or not 1<=int(m[2])<=65535:raise ValueError('Укажи адрес и порт, например station.example:1234')
    host=m[1].lower()
    if host.startswith('['):
        try:host='['+str(ip_address(host[1:-1]))+']'
        except ValueError:raise ValueError('Проверь IP-адрес.')
    elif re.fullmatch(r'[0-9.]+',host):
        try:ip_address(host)
        except ValueError:raise ValueError('Проверь IP-адрес.')
    elif any(not re.fullmatch(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?',part) for part in host.split('.')):
        raise ValueError('Проверь доменное имя.')
    return f'byond://{host}:{int(m[2])}'

def _prefix_busy(path):
    target=b'WINEPREFIX='+os.fsencode(path)
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid!=os.getuid():continue
            name=(proc/'comm').read_text().strip().lower()
            if name not in ('dreamseeker.exe','byond.exe','wineserver','winedevice.exe','wine','wine64'):continue
            if target in (proc/'environ').read_bytes().split(b'\0'):return True
        except (OSError,UnicodeError):pass
    return False

def _default_prefix():
    target=BYOND/DEFAULT_PREFIX
    legacy=BYOND/LEGACY_PREFIX
    if not target.exists() and legacy.is_dir() and not _prefix_busy(legacy):
        try:
            legacy.rename(target)
        except OSError:
            return legacy
    return target if target.exists() or not legacy.exists() else legacy

def profile(mode=None):return PREFIX or _default_prefix()
def folder(mode=None):return profile(mode)/'drive_c/Program Files (x86)/BYOND/bin'
def webview_version(mode=None):
    base=profile(mode)/'drive_c'
    versions=[]
    for folder in ('Program Files (x86)','Program Files'):
        for exe in (base/folder/'Microsoft/EdgeWebView/Application').glob('*/msedgewebview2.exe'):
            parts=exe.parent.name.split('.')
            if all(part.isdigit() for part in parts):
                versions.append((tuple(map(int,parts)),exe.parent.name))
    return max(versions)[1] if versions else ''
def webview(mode=None):
    return bool(webview_version(mode))

def valid_reg(raw):
    return len(raw)>1000 and raw.startswith(b'WINE REGISTRY Version 2') and b'\x00' not in raw and b'#arch=win64' in raw[:256]
def check_reg(d):
    try:return all(valid_reg((d/name).read_bytes()) for name in REG)
    except OSError:return False

def snapshot(mode):
    p=profile(mode)
    if not check_reg(p):raise RuntimeError('Реестр Wine повреждён. Запуск остановлен. Открой «Диагностика».')
    backup=DATA/'backup'/p.name
    for name in REG:
        raw=(p/name).read_bytes()
        if not valid_reg(raw):raise RuntimeError('Не удалось проверить реестр Wine.')
        if not (backup/'initial'/name).is_file():atomic(backup/'initial'/name,raw)
        atomic(backup/'latest'/name,raw)

def restore(mode):
    p=profile(mode)
    if running(mode,True):raise RuntimeError('Закрой BYOND перед восстановлением.')
    if check_reg(p):raise RuntimeError('Реестр цел. Восстановление не требуется.')
    backup=DATA/'backup'/p.name
    src=next((backup/n for n in ('latest','initial') if check_reg(backup/n)),None)
    if not src:raise RuntimeError('Нет исправной резервной копии этого профиля.')
    bad=backup/('damaged-'+str(time.time_ns()))
    for name in REG:
        if (p/name).is_file():atomic(bad/name,(p/name).read_bytes())
    for name in REG:atomic(p/name,(src/name).read_bytes())

def running(mode,all_clients=False):
    target=b'WINEPREFIX='+os.fsencode(profile(mode))
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid!=os.getuid():continue
            name=(proc/'comm').read_text().strip().lower()
            if name not in (['dreamseeker.exe','byond.exe','wineserver'] if all_clients else ['dreamseeker.exe']):continue
            if target in (proc/'environ').read_bytes().split(b'\0'):return int(proc.name)
        except (OSError,UnicodeError):pass
    return 0

def runtime_ok():
    try:
        return ((BASE/'runtime/libbyonix-nosync.so').is_file()
            and hashlib.sha256(SERVER.read_bytes()).hexdigest()=='63699aec0912dcd32f2c35bb4e1f1ea23a64c1c203194f6a199411c85e28c8a8'
            and WINE.read_bytes()[:4]==b'\x7fELF' and (RUNTIME/'share/wine/wine.inf').is_file()
            and hashlib.sha256((RUNTIME/'lib/wine/x86_64-unix/ntdll.so').read_bytes()).hexdigest()=='ed1bd57e061ed8fe524dcf40d0ac2c3818a58626622f968fe890a2abab7e0a87'
            and hashlib.sha256((RUNTIME/'lib/wine/x86_64-unix/win32u.so').read_bytes()).hexdigest()==(
                '6e0c6e0450912d3665b1dd8ea6df3625b72d500dcb97cb72191e34bac9324c41' if RUNTIME.name in ('responsive','input2','render23','render26') else
                '82df19548944fe69d55f55df4494ccd2ede61575a83fa5d30c329279472f6ae9' if FAST else
                '8cc2347c021bf6ddaa2e0f2351a18c91f92e052f92074b8dfcb063bfefc1229d')
            and (not FAST or hashlib.sha256((RUNTIME/'lib/wine/x86_64-unix/winex11.so').read_bytes()).hexdigest()==X11_HASH)
            and hashlib.sha256((BASE/'byonix-desktop.exe').read_bytes()).hexdigest()==DESKTOP_SHA256
            and hashlib.sha256(HELPER.read_bytes()).hexdigest()==PANELS_SHA256)
    except OSError:return False

def is_byonix_wine(conf=None):
    return (conf or load()).get('wine_version','byonix')=='byonix'

def browser_engine(conf=None):
    return wineenv.effective_browser(conf or load())

def browser_compatible(conf=None):
    return wineenv.browser_compatible(conf or load())

def renderer_compatible(conf=None,mode=None):
    conf=conf or load()
    if conf.get('wine_version','byonix')=='byonix':return True
    if conf.get('renderer') in SPECIAL and (mode is None or mode in (1,2)):return False
    return True

def wine_bins(conf=None):
    conf=conf or load()
    if conf.get('wine_version','byonix')=='byonix':
        return dict(bundle=True,kind='byonix',runtime=RUNTIME,wine=WINE,server=SERVER,bin=BIN,info=None)
    info=wineenv.find_wine(conf.get('wine_version','byonix'),conf.get('wine_path',''))
    missing=Path('/__byonix_missing_wine__')
    if not info:
        return dict(bundle=False,kind='missing',runtime=None,wine=missing,server=missing,bin=missing,info=None)
    wine=Path(info['wine']);server=Path(info['server'])
    return dict(bundle=False,kind=info.get('kind','external'),runtime=None,wine=wine,server=server,
                bin=wine.parent,info=info)

def wine_ok(conf=None):
    conf=conf or load()
    if is_byonix_wine(conf):return runtime_ok()
    return wineenv.external_ready(conf)

def wine_label(conf=None):
    conf=conf or load()
    if is_byonix_wine(conf):return 'Встроенный Wine 11.23'
    return wineenv.wine_label(conf)

def fps_limit(conf):
    value=conf.get('fps',60)
    return value if value in (0,30,60,90,120) else 60

def fps_config(conf,special=False):
    rate=fps_limit(conf) or -1
    return [f'd3d9.maxFrameRate = {rate}','d3d9.maxFrameLatency = 1',
            'd3d9.presentInterval = 0' if special else '']

def merged_dll_overrides(conf):
    base={'winemenubuilder.exe':'d'}
    if is_byonix_wine(conf):
        base.update(d3d9='n,b',d3dx9_43='n,b',d3dcompiler_43='n,b',mfc140u='n,b')
    if conf.get('renderer')=='WineD3D':base['d3d9']='b'
    try:base.update(wineenv.parse_dll(conf.get('wine_dll_overrides','')))
    except ValueError:pass
    return ';'.join(f'{name}={mode}' for name,mode in base.items())

def env_for(mode,conf):
    conf=conf or load()
    if not renderer_compatible(conf,mode):
        raise RuntimeError('Патченая сборка Vulkan и DXVK Trace работают только со встроенным Wine.')
    if is_byonix_wine(conf):
        if not runtime_ok():raise RuntimeError('Проверка комплекта Byonix не пройдена.')
    elif not wineenv.external_ready(conf):
        raise RuntimeError('Выбранный Wine не найден или не запускается.')
    bins=wine_bins(conf)
    inherited_dxvk_config=os.environ.get('DXVK_CONFIG','')
    blocked={'WINEARCH','WINEDLLPATH','WINEPATH','WINEPREFIX','WINELOADER','WINESERVER',
             'WINEDEBUG','WINEDLLOVERRIDES','BASH_ENV','ENV','BYONIX_QT_ROOT'}
    prefixes=('WINE','LD_','PYTHON','QT_','QML','QTWEBENGINE','DYLD_')
    e={k:v for k,v in os.environ.items()
       if not k.lower().endswith('_proxy') and k not in blocked
       and not k.startswith(prefixes)}
    try:user_env=wineenv.parse_env(conf.get('wine_env',''))
    except ValueError:user_env={}
    e.update(user_env)
    flags=UA
    if conf['web']: flags+=' --renderer-process-limit='+str(conf['web'])
    if conf['quiet']: flags+=' --disable-gpu --disable-gpu-compositing'
    if not e.get('LANG'):e['LANG']='C.UTF-8'
    try:debug=wineenv.normalize_debug(conf.get('wine_debug','-all'))
    except ValueError:debug='-all'
    e.update(PATH=str(bins['bin'])+os.pathsep+e.get('PATH',os.defpath),
        WINEPREFIX=str(profile(mode)),WINESERVER=str(bins['server']),WINELOADER=str(bins['wine']),
        WINEDEBUG=debug,DXVK_LOG_LEVEL='error',
        WINEDLLOVERRIDES=merged_dll_overrides(conf),
        WEBVIEW2_USER_DATA_FOLDER=r'C:\BYOND-WebView2',
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=flags)
    nosync=BASE/'runtime/libbyonix-nosync.so'
    if nosync.is_file():
        e['LD_PRELOAD']=str(nosync)
    # DXVK 3.x no longer reads DXVK_FRAME_RATE. Scope the pacing rules
    # to Direct3D 9 so WebView2's DXGI pipeline keeps its own timing.
    e.pop('DXVK_FRAME_RATE',None)
    # Native panels are actual X11 children. Win32 clipping alone cannot
    # protect them from a map copy. Use the active online session's view.
    e.pop('BYONIX_X11_PANELS',None)
    if ((mode==1 and e.get('BYONIX_ONLINE_VIEW')=='chromium') or
        (mode==2 and conf.get('native_local'))):
        e['BYONIX_X11_PANELS']='1'
    e.pop('BYONIX_DXVK',None)
    e.pop('BYONIX_DXVK_LOG',None)
    special=mode in (1,2) and conf['renderer'] in SPECIAL
    if special:
        import byonix24
        byonix24.verify(mode)
        e['BYONIX_DXVK']=SPECIAL[conf['renderer']]
        e['BYONIX_DXVK_LOG']='Z:'+str(DATA/f'dxvk-{mode}.log').replace('/',chr(92))
    if conf['renderer'] in RENDERERS and conf['renderer']!='WineD3D':
        try:configured=wineenv.normalize_config(conf.get('dxvk_config',''))
        except ValueError:configured=''
        cfg=(configured or inherited_dxvk_config).strip().rstrip(';')
        e['DXVK_CONFIG']='; '.join(x for x in (cfg,*fps_config(conf,special)) if x)
        try:hud=wineenv.normalize_hud(conf.get('dxvk_hud',''))
        except ValueError:hud=''
        if hud:e['DXVK_HUD']=hud
    return e

def begin(mode, url, env=None):
    conf=load()
    if running(mode):raise RuntimeError('Игра уже запущена.')
    fresh=not running(mode,True)
    if fresh:snapshot(mode)
    if env is None:env=env_for(mode,conf)
    bins=wine_bins(conf)
    wineenv.apply_egl(conf,mode,env,bins['wine'])
    wine=bins['wine'];server=bins['server']
    result=sp.run([str(server),'-p5'],env=env,stdin=sp.DEVNULL,timeout=10)
    if result.returncode not in (0,2):raise RuntimeError('Не удалось запустить Wine.')
    # Initialise the desktop before launching WebView2 and the event hook.
    if fresh:
        try:
            sp.run([str(wine),str(BASE/'byonix-desktop.exe')],env=env,cwd=folder(mode),
                   stdin=sp.DEVNULL,timeout=25,check=True)
        except (sp.TimeoutExpired,sp.CalledProcessError) as err:
            if not running(mode):
                sp.run([str(server),'-k'],env=env,timeout=6)
            raise RuntimeError('Не удалось подготовить рабочий стол Wine.') from err
    # A browser-less online session still connects through Dream Seeker.
    native_guest=mode==1 and bool(url) and env.get('BYONIX_ONLINE_VIEW')=='chromium' and not webview(mode)
    guest_browser=(mode==1 and bool(url) and not native_guest and webview(mode)
                   and not wineenv.has_account(mode))
    name='dreamseeker.exe' if mode==2 or native_guest else 'byond.exe'
    argv=[str(wine),name]
    if guest_browser:
        argv+=['-guest',url]
    elif url:
        argv.append(url)
    proc=sp.Popen(argv,env=env,cwd=folder(mode))
    # This helper only handles Windows Chrome_WidgetWin_0 controls. Native
    # X11 panels have no such control, so it would keep Wine alive for 180s.
    if conf['panels'] and not (mode==1 and env.get('BYONIX_ONLINE_VIEW')=='chromium'):
        sp.Popen([str(wine),str(HELPER)],env=env,cwd=BASE)
    return proc
