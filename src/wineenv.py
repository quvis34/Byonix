"""Wine runners, BYOND builds and the configurable Wine environment."""
import json, hashlib, mmap, os, re, shutil, struct, subprocess as sp, tempfile
from pathlib import Path
from urllib.parse import quote
import browser_download
import i18n

DEFAULT_BYOND='516.1694'
BYOND_MIGRATIONS={'516.1688':DEFAULT_BYOND}
BYOND_BUILDS={
    '516.1694':dict(
        url='https://www.byond.com/download/build/516/516.1694_byond.exe',
        sha256='b58c6fd032db5004834fb9a2d86b681abea41fd7ad856703a716c913c91b3dc5',
        size=7285709),
}
BROWSER_HEADERS=(
    '--user-agent','Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    '-H','Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
    '-H','Accept-Language: en-US,en;q=0.9',
)
BYOND_RE=re.compile(r'^\d{3,4}\.\d{4,6}$')
D3D9_PAYLOAD_SHA256='265888c31ca78dffa290c39cb7e50bfb02762590e41927906e46fb32f01497fa'
WEB_ENGINES=('auto','ie','chromium')
EGL_MODES=('auto','on','off')
CHROMIUM_MAJOR=516
CORE_BYOND_FILES=('byond.exe','dreamseeker.exe','byondcore.dll','byondext.dll','byondwin.dll','fmodex.dll')
EGL_CACHE={}
WINE_ID_RE=re.compile(r'^(?:byonix|system|custom|lutris:[^/\\\x00]{1,128}|steam:[^/\\\x00]{1,128})$')
RESERVED_ENV={
    'PATH','HOME','WINEPREFIX','WINELOADER','WINESERVER','WINEARCH','WINEDEBUG',
    'WINEDLLOVERRIDES','WINEDLLPATH','WINEPATH','DXVK_CONFIG','DXVK_HUD','DXVK_LOG_LEVEL',
    'WEBVIEW2_USER_DATA_FOLDER','WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS',
    'LD_PRELOAD','LD_LIBRARY_PATH','LD_AUDIT','PYTHONPATH','PYTHONHOME','BASH_ENV','ENV',
}
PROBE_CACHE={}

def valid_wine_id(value):
    return isinstance(value,str) and bool(WINE_ID_RE.fullmatch(value))

def valid_byond(version):
    return isinstance(version,str) and bool(BYOND_RE.fullmatch(version))

def byond_build(version):
    if not valid_byond(version):raise ValueError('Укажи версию BYOND в формате 516.1694.')
    known=BYOND_BUILDS.get(version)
    if known:return dict(known)
    major=version.split('.',1)[0]
    return dict(url=f'https://www.byond.com/download/build/{major}/{version}_byond.exe',
                sha256='',size=0)

def _digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()

def _valid_byond_file(path,build):
    try:
        path=Path(path)
        size=path.stat().st_size
        if size<=100_000:return False
        if build.get('size') and size!=build['size']:return False
        with path.open('rb') as handle:
            if handle.read(2)!=b'MZ':return False
        return not build.get('sha256') or _digest(path)==build['sha256']
    except OSError:
        return False

def byond_major(version):
    return int(version.split('.',1)[0]) if valid_byond(version) else 0

def webview_supported(version):
    return byond_major(version)>=CHROMIUM_MAJOR

def byond_files(version):
    return CORE_BYOND_FILES + (('WebView2Loader.dll',) if webview_supported(version) else ())

def effective_browser(conf):
    selected=(conf or {}).get('web_engine','auto')
    if selected in ('ie','chromium'):return selected
    return 'chromium' if webview_supported((conf or {}).get('byond_version',DEFAULT_BYOND)) else 'ie'

def browser_compatible(conf):
    selected=(conf or {}).get('web_engine','auto')
    if selected=='auto':return True
    supported=webview_supported((conf or {}).get('byond_version',DEFAULT_BYOND))
    return supported if selected=='chromium' else not supported

def browser_label(conf):
    return 'Chromium (WebView2)' if effective_browser(conf)=='chromium' else 'Internet Explorer'

def _xdg_data():
    xdg=Path(os.environ.get('XDG_DATA_HOME',''))
    return (xdg if xdg.is_absolute() else Path.home()/'.local/share')

def versions_dir():
    import engine as e
    return e.BYOND/'versions'

def _safe_name(name):
    return (isinstance(name,str) and name not in ('','.','..') and '\x00' not in name
            and '/' not in name and '\\' not in name and Path(name).name==name)

def _runner_roots():
    roots=[
        (_xdg_data()/'lutris/runners/wine','lutris'),
        (Path.home()/'.local/share/lutris/runners/wine','lutris'),
    ]
    steam=os.environ.get('STEAM_COMPAT_CLIENT_INSTALL_PATH','')
    if steam:
        roots.append((Path(steam)/'compatibilitytools.d','steam'))
    roots.extend([
        (Path.home()/'.steam/root/compatibilitytools.d','steam'),
        (Path.home()/'.steam/steam/compatibilitytools.d','steam'),
        (Path.home()/'.local/share/Steam/compatibilitytools.d','steam'),
    ])
    seen=set()
    result=[]
    for root,kind in roots:
        try:key=str(root.resolve())
        except OSError:key=str(root)
        if key in seen or not root.is_dir():continue
        seen.add(key)
        result.append((root,kind))
    return result

def _wine_paths(root):
    for wine in (root/'files/bin/wine',root/'bin/wine'):
        if wine.is_file() and os.access(wine,os.X_OK):
            server=wine.with_name('wineserver')
            if not (server.is_file() and os.access(server,os.X_OK)):
                server=root/'files/bin/wineserver'
            if not (server.is_file() and os.access(server,os.X_OK)):
                server=root/'bin/wineserver'
            if server.is_file() and os.access(server,os.X_OK):
                return wine,server
    return None,None

def _display_name(version_id,wine_path=''):
    if version_id=='byonix':return 'Встроенный Wine 11.23'
    if version_id=='system':return 'Системный Wine'
    if version_id=='custom':
        name=Path(wine_path).name if wine_path else ''
        return f'Своя сборка: {name}' if name else 'Своя сборка Wine'
    if version_id.startswith('lutris:'):return 'Lutris: '+version_id.split(':',1)[1]
    if version_id.startswith('steam:'):return 'Steam: '+version_id.split(':',1)[1]
    return 'Wine'

def _probe_wine(wine):
    path=Path(wine)
    try:
        stat=path.stat()
        key=(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
    except OSError:
        return False,''
    if key in PROBE_CACHE:return PROBE_CACHE[key]
    env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy')}
    env['LC_ALL']='C'
    try:
        result=sp.run([str(path),'--version'],capture_output=True,text=True,timeout=4,env=env)
        text=((result.stdout or '')+(result.stderr or '')).strip().splitlines()
        version=text[0][:120] if text else ''
        ok=result.returncode==0 and bool(version)
    except (OSError,sp.SubprocessError):
        ok,version=False,''
    PROBE_CACHE[key]=(ok,version)
    return ok,version

def available_wines(conf=None):
    items=[dict(id='byonix',label='Встроенный Wine 11.23',kind='byonix',name='Встроенный Wine 11.23')]
    syswine=shutil.which('wine')
    if syswine and Path(syswine).is_file():
        items.append(dict(id='system',label='Системный Wine',kind='system',name='Системный Wine'))
    seen=set()
    for root,kind in _runner_roots():
        try:children=sorted(root.iterdir(),key=lambda p:p.name.lower())
        except OSError:continue
        for child in children:
            if child.name.startswith('.') or not child.is_dir():continue
            wine,server=_wine_paths(child)
            if not wine:continue
            try:resolved=str(wine.resolve())
            except OSError:resolved=str(wine)
            if resolved in seen:continue
            seen.add(resolved)
            title=('Lutris: ' if kind=='lutris' else 'Steam: ')+child.name
            items.append(dict(id=kind+':'+child.name,label=title,kind=kind,name=child.name))
    current=(conf or {}).get('wine_version','byonix')
    if valid_wine_id(current) and current not in {item['id'] for item in items}:
        items.append(dict(id=current,label=_display_name(current,(conf or {}).get('wine_path',''))+' (не найдено)',
                          kind='missing',name=_display_name(current)))
    items.append(dict(id='custom',label='Своя сборка Wine',kind='custom',name='Своя сборка Wine'))
    return items

def find_wine(version_id,wine_path=''):
    if not valid_wine_id(version_id):return None
    if version_id=='system':
        wine=shutil.which('wine')
        if not wine:return None
        wine=Path(wine)
        server=wine.with_name('wineserver')
        if not (server.is_file() and os.access(server,os.X_OK)):
            found=shutil.which('wineserver')
            if not found:return None
            server=Path(found)
        return dict(id=version_id,kind='system',name='Системный Wine',wine=str(wine),server=str(server))
    if version_id=='custom':
        if not isinstance(wine_path,str) or not wine_path.strip():return None
        wine=Path(wine_path.strip()).expanduser()
        if not wine.is_absolute() or not wine.is_file() or not os.access(wine,os.X_OK):return None
        server=wine.with_name('wineserver')
        if not (server.is_file() and os.access(server,os.X_OK)):
            found=shutil.which('wineserver')
            if not found:return None
            server=Path(found)
        return dict(id=version_id,kind='custom',name=_display_name(version_id,str(wine)),
                    wine=str(wine),server=str(server))
    if version_id in ('byonix',):return None
    kind,name=version_id.split(':',1)
    if not _safe_name(name):return None
    for root,root_kind in _runner_roots():
        if root_kind!=kind:continue
        runner=root/name
        if not runner.is_dir():continue
        wine,server=_wine_paths(runner)
        if wine:return dict(id=version_id,kind=kind,name=name,wine=str(wine),server=str(server))
    return None

def external_ready(conf):
    version_id=(conf or {}).get('wine_version','byonix')
    if version_id=='byonix':return False
    info=find_wine(version_id,(conf or {}).get('wine_path',''))
    if not info:return False
    ok,version=_probe_wine(info['wine'])
    return ok and bool(version)

def wine_name(conf):
    conf=conf or {}
    version_id=conf.get('wine_version','byonix')
    return _display_name(version_id,conf.get('wine_path',''))

def wine_label(conf):
    conf=conf or {}
    if conf.get('wine_version','byonix')=='byonix':return 'Встроенный Wine 11.23'
    return 'Wine: '+wine_name(conf)

def wine_status(conf):
    conf=conf or {}
    version_id=conf.get('wine_version','byonix')
    if version_id=='byonix':
        return dict(id='byonix',ok=True,name='Встроенный Wine 11.23',
                    detail='Встроенный Wine 11.23. Доступны все режимы графики.')
    info=find_wine(version_id,conf.get('wine_path',''))
    if not info:
        detail='Выбранный Wine не найден. Проверь версию или путь к своей сборке.'
        if version_id=='custom' and not conf.get('wine_path','').strip():
            detail='Укажи путь к исполняемому файлу wine для своей сборки.'
        return dict(id=version_id,ok=False,name=wine_name(conf),detail=detail)
    ok,version=_probe_wine(info['wine'])
    if not ok:
        return dict(id=version_id,ok=False,name=info['name'],
                    detail=f'{_display_name(version_id,info["wine"])}: не удалось запустить {info["wine"]}.')
    return dict(id=version_id,ok=True,name=info['name'],version=version,
                detail=f'{_display_name(version_id,info["wine"])}: {version}, {info["wine"]}')

def parse_env(text):
    if text is None:return {}
    if not isinstance(text,str):raise ValueError('Переменные окружения должны быть текстом.')
    if len(text)>16384:raise ValueError('Слишком много переменных окружения.')
    values={}
    for number,line in enumerate(text.replace('\r\n','\n').replace('\r','\n').split('\n'),1):
        stripped=line.strip()
        if not stripped or stripped.startswith('#'):continue
        match=re.fullmatch(r'(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)',stripped)
        if not match:
            raise ValueError(f'Строка {number}: укажи переменную в формате KEY=VALUE.')
        key,value=match.groups()
        value=value.strip()
        if len(value)>=2 and value[0]==value[-1] and value[0] in ('"',"'"):
            value=value[1:-1]
        if (len(value)>4096 or '\x00' in value or '\n' in value or '\r' in value):
            raise ValueError(f'Строка {number}: недопустимое значение {key}.')
        upper=key.upper()
        if (upper in RESERVED_ENV or upper.startswith(('BYONIX_','LD_','PYTHON'))
                or upper.endswith('_PROXY') or upper=='NO_PROXY'):
            raise ValueError(f'Строка {number}: переменная {key} управляется Byonix.')
        values[key]=value
    return values

def normalize_env(text):
    if text is None:return ''
    if not isinstance(text,str):raise ValueError('Переменные окружения должны быть текстом.')
    parse_env(text)
    return text.strip()

def normalize_debug(value):
    if value is None:return '-all'
    if not isinstance(value,str):raise ValueError('WINEDEBUG должен быть строкой.')
    result=value.strip() or '-all'
    if len(result)>512 or any(ord(ch)<32 for ch in result):
        raise ValueError('WINEDEBUG: недопустимое значение.')
    for token in result.split(','):
        if not re.fullmatch(r'[+-]?[A-Za-z0-9_-]+(?:[+-][A-Za-z0-9_-]+)*',token):
            raise ValueError('WINEDEBUG: каналы перечисляй через запятую, например -all или err+all.')
    return result

def parse_dll(value):
    if value is None:return {}
    if not isinstance(value,str):raise ValueError('Список DLL должен быть строкой.')
    result={}
    for chunk in re.split(r'[;\n]+',value):
        chunk=chunk.strip()
        if not chunk:continue
        if '=' not in chunk:
            raise ValueError('DLL overrides: укажи формат dll=n,b; например d3d9=n,b.')
        name,mode=chunk.split('=',1)
        name=name.strip().lower();mode=mode.strip().lower()
        if not re.fullmatch(r'[a-z0-9_.+-]+',name):
            raise ValueError(f'DLL overrides: недопустимое имя {name}.')
        modes=[part.strip() for part in mode.split(',')]
        if not modes or any(not re.fullmatch(r'(?:native|builtin|disabled?|n|b|d)',part) for part in modes):
            raise ValueError(f'DLL overrides: недопустимый режим для {name}. Используй n, b или d.')
        result[name]=','.join(modes)
    return result

def normalize_dll(value):
    if value is None:return ''
    if not isinstance(value,str):raise ValueError('Список DLL должен быть строкой.')
    if len(value)>1024:raise ValueError('DLL overrides: слишком длинный список.')
    overrides=parse_dll(value)
    return ';'.join(f'{name}={mode}' for name,mode in overrides.items())

def normalize_hud(value):
    if value is None:return ''
    if not isinstance(value,str):raise ValueError('DXVK_HUD должен быть строкой.')
    result=[]
    for token in value.lower().split(','):
        token=token.strip()
        if not token:continue
        if not re.fullmatch(r'[a-z][a-z0-9-]*(?:=[0-9.]+)?',token):
            raise ValueError('DXVK HUD: укажи параметры через запятую, например fps, gpuload.')
        if token not in result:result.append(token)
    if len(','.join(result))>200:raise ValueError('DXVK HUD: слишком длинный список.')
    return ','.join(result)

def normalize_config(value):
    if value is None:return ''
    if not isinstance(value,str):raise ValueError('DXVK_CONFIG должен быть строкой.')
    if len(value)>4096:raise ValueError('DXVK_CONFIG: слишком длинная настройка.')
    result=[]
    for line in value.replace('\r\n','\n').replace('\r','\n').replace(';','\n').split('\n'):
        item=line.strip()
        if not item or item.startswith('#'):continue
        if '=' not in item:
            raise ValueError('DXVK_CONFIG: каждая настройка должна иметь вид key = value.')
        key,val=item.split('=',1)
        key=key.strip();val=val.strip()
        if not re.fullmatch(r'[A-Za-z0-9_.]+',key) or not val or len(val)>200:
            raise ValueError('DXVK_CONFIG: проверь имя или значение настройки.')
        if any(ord(ch)<32 or ch in ';' for ch in val):
            raise ValueError('DXVK_CONFIG: недопустимое значение настройки.')
        result.append(f'{key} = {val}')
    return '; '.join(result)

def _winex11_paths(wine):
    root=Path(wine).parent.parent
    paths=[root/'lib/wine/x86_64-unix/winex11.so',root/'lib/wine/i386-unix/winex11.so',
           root/'lib64/wine/x86_64-unix/winex11.so',root/'lib64/wine/i386-unix/winex11.so',
           Path('/usr/lib/wine/x86_64-unix/winex11.so'),
           Path('/usr/lib/x86_64-linux-gnu/wine/x86_64-unix/winex11.so'),
           Path('/usr/lib64/wine/x86_64-unix/winex11.so')]
    seen=set();result=[]
    for path in paths:
        try:key=str(path.resolve())
        except OSError:key=str(path)
        if key in seen or not path.is_file():continue
        seen.add(key);result.append(path)
    return result

def egl_info(wine):
    for path in _winex11_paths(wine):
        try:
            stat=path.stat();key=(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
        except OSError:continue
        if key in EGL_CACHE:return EGL_CACHE[key]
        try:data=path.read_bytes()
        except OSError:continue
        info=dict(toggle=b'UseEGL\x00' in data,egl=b'Using EGL OpenGL backend' in data,path=str(path))
        EGL_CACHE[key]=info
        return info
    return dict(toggle=False,egl=False,path='')

def egl_status(conf):
    mode=(conf or {}).get('wine_egl','auto')
    if mode=='auto':return dict(ok=True,detail='EGL: как в выбранной сборке Wine.')
    import engine as e
    bins=e.wine_bins(conf)
    if bins.get('kind')=='missing':
        return dict(ok=False,detail='Не удалось проверить EGL: выбранный Wine не найден.')
    info=egl_info(bins['wine'])
    if info['toggle']:
        return dict(ok=True,detail=f'EGL: переключается через UseEGL ({info["path"]}).')
    if mode=='on':
        if info['egl']:return dict(ok=True,detail='EGL: включён на уровне сборки Wine.')
        return dict(ok=False,detail='Эта сборка Wine не поддерживает EGL. Выбери «Как в сборке» или сборку с UseEGL.')
    if not info['egl']:return dict(ok=True,detail='EGL: выключен на уровне сборки Wine.')
    return dict(ok=False,detail='Эта сборка Wine всегда использует EGL и не поддерживает отключение.')

def apply_egl(conf,mode,env,wine):
    setting=(conf or {}).get('wine_egl','auto')
    if setting=='auto':return False
    info=egl_info(wine)
    if info['toggle']:
        value='Y' if setting=='on' else 'N'
        try:
            result=sp.run([str(wine),'reg','add',r'HKCU\Software\Wine\X11 Driver','/v','UseEGL',
                           '/t','REG_SZ','/d',value,'/f'],env=env,stdin=sp.DEVNULL,
                          stdout=sp.DEVNULL,stderr=sp.PIPE,text=True,timeout=20)
        except (OSError,sp.SubprocessError) as exc:
            raise RuntimeError('Не удалось применить настройку EGL в Wine.') from exc
        if result.returncode:
            raise RuntimeError('Не удалось применить настройку EGL в Wine.')
        return True
    if setting=='on' and not info['egl']:
        raise RuntimeError('Эта сборка Wine не поддерживает EGL. Выбери «Как в сборке» или сборку с UseEGL.')
    if setting=='off' and info['egl']:
        raise RuntimeError('Эта сборка Wine всегда использует EGL и не поддерживает отключение.')
    return False

GECKO_VERSION='2.47.4'
GECKO_ARCHES=(('x86','syswow64'),('x86_64','system32'))


def _gecko_roots():
    roots=[Path('/usr/share/wine/gecko'),Path('/usr/local/share/wine/gecko'),
           Path('/usr/lib/wine/gecko'),Path('/opt/wine/share/wine/gecko'),
           Path('/opt/wine-cachyos/share/wine/gecko')]
    import engine as e
    roots.append(e.DATA/'components/gecko')
    return roots


def _gecko_source(arch):
    name=f'wine-gecko-{GECKO_VERSION}-{arch}'
    for root in _gecko_roots():
        path=root/name
        if (path/'VERSION').is_file() and (path/'mozglue.dll').is_file():
            return path
    return None


def gecko_ready(mode=None):
    import engine as e
    windows=e.profile(mode)/'drive_c/windows'
    return all((windows/sub/'gecko'/f'wine-gecko-{GECKO_VERSION}-{arch}'/'mozglue.dll').is_file()
               for arch,sub in GECKO_ARCHES)


def ensure_gecko(mode=None, profile=None):
    import engine as e
    root=Path(profile) if profile is not None else e.profile(mode)
    windows=root/'drive_c/windows'
    installed=[]
    for arch,sub in GECKO_ARCHES:
        name=f'wine-gecko-{GECKO_VERSION}-{arch}'
        target=windows/sub/'gecko'/name
        if (target/'mozglue.dll').is_file():
            continue
        source=_gecko_source(arch)
        if not source:
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp=target.with_name('.'+name+'.tmp')
        if tmp.exists():shutil.rmtree(tmp)
        shutil.copytree(source,tmp)
        if target.exists():shutil.rmtree(target)
        tmp.rename(target)
        installed.append(name)
    return installed


def _account_keys(mode=None):
    import engine as e
    root=e.profile(mode)/'drive_c/users'
    names=[]
    if not root.is_dir():
        return names
    for path in root.glob('*/Documents/BYOND/key.txt'):
        try:
            text=path.read_text(errors='replace')
        except OSError:
            continue
        for line in text.splitlines():
            line=line.strip()
            if line.upper().startswith('BEGIN KEY '):
                name=line[10:].strip()
                if name and name.lower()!='guest':
                    names.append(name)
    return names


def _key_info_name(mode=None):
    import engine as e
    path=e.profile(mode)/'user.reg'
    try:
        lines=path.read_text(errors='replace').splitlines()
    except OSError:
        return ''
    inside=False
    for line in lines:
        if line.startswith('[Software\\\\Dantom\\\\BYOND]'):
            inside=True
            continue
        if inside and line.startswith('['):
            break
        if not inside or not line.startswith('"key-info"='):
            continue
        value=line.split('=',1)[1].strip()
        if len(value)>=2 and value[0]==value[-1]=='"':
            value=value[1:-1]
        value=value.split('\\n',1)[0].split('\n',1)[0]
        value=''.join(ch for ch in value if ch.isprintable()).strip()[:64]
        return value
    return ''


def account_name(mode=None):
    name=_key_info_name(mode)
    if name:
        return '' if name.lower()=='guest' else name
    keys=_account_keys(mode)
    return keys[0] if keys else ''


def has_account(mode=None):
    return bool(_account_keys(mode))


def _set_reg_values(path,values):
    lines=path.read_text(errors='replace').splitlines()
    start=None
    for index,line in enumerate(lines):
        if line.startswith('[Software\\\\Dantom\\\\BYOND]'):
            start=index+1
            break
    if start is None:
        lines.extend(['', '[Software\\\\Dantom\\\\BYOND] 0', *[f'"{k}"="{v}"' for k,v in values.items()]])
    else:
        end=len(lines)
        for index in range(start,len(lines)):
            if lines[index].startswith('['):
                end=index
                break
        section=lines[start:end]
        tail=[]
        while section and not section[-1]:
            tail.append(section.pop())
        for key,value in values.items():
            prefix=f'"{key}"='
            for index,line in enumerate(section):
                if line.startswith(prefix):
                    section[index]=f'"{key}"="{value}"'
                    break
            else:
                section.append(f'"{key}"="{value}"')
        lines[start:end]=section+tail
    import engine as e
    e.atomic(path,('\n'.join(lines)+'\n').encode())


def _ensure_pager_auto_login(mode=None):
    import engine as e
    root=e.profile(mode)/'drive_c/users'
    changed=False
    for key in root.glob('*/Documents/BYOND/key.txt'):
        path=key.parent/'cfg/pager.txt'
        try:raw=path.read_bytes()
        except FileNotFoundError:
            path.parent.mkdir(parents=True,exist_ok=True)
            e.atomic(path,b'auto-login on\r\n')
            changed=True
            continue
        lines=raw.splitlines(keepends=True)
        found=False
        file_changed=False
        for index,line in enumerate(lines):
            body=line.rstrip(b'\r\n')
            if body.startswith(b'auto-login '):
                found=True
                ending=line[len(body):]
                updated=b'auto-login on'+ending
                if updated!=line:
                    lines[index]=updated
                    file_changed=True
        if not found:
            ending=b'\r\n' if b'\r\n' in raw else b'\n'
            if lines and not lines[-1].endswith((b'\n',b'\r')):
                lines[-1]+=ending
            lines.append(b'auto-login on'+ending)
            file_changed=True
        if file_changed:
            e.atomic(path,b''.join(lines))
            changed=True
    return changed


def ensure_auto_login(mode=None):
    import engine as e
    if not has_account(mode):
        return False
    path=e.profile(mode)/'user.reg'
    if not path.is_file():
        return False
    values={'auto-login':'on','guest-login':'off'}
    before=path.read_bytes()
    _set_reg_values(path,values)
    pager=_ensure_pager_auto_login(mode)
    return path.read_bytes()!=before or pager


def _support_libs(profile,mode):
    import engine as e
    target=profile/'drive_c/windows/syswow64'
    target.mkdir(parents=True,exist_ok=True)
    copied=[]
    candidates=[]
    for candidate in sorted(e.DATA.glob('byond/prefix-*')):
        if candidate!=profile:candidates.append(candidate/'drive_c/windows/syswow64')
    candidates.extend([Path.home()/'Games/byond/prefix-main/drive_c/windows/syswow64',
                       Path.home()/'Games/byond/prefix-online/drive_c/windows/syswow64',
                       Path('/usr/lib/wine/i386-windows'),
                       e.BASE/'runtime/lib/wine/i386-windows',
                       e.BASE.parent/'runtime/lib/wine/i386-windows'])
    for name in ('mfc140u.dll','d3dx9_43.dll','d3dcompiler_43.dll'):
        dest=target/name
        if dest.is_file():continue
        for folder in candidates:
            source=folder/name
            if source.is_file():
                shutil.copy2(source,dest)
                copied.append(name)
                break
    return copied


def d3d9_payload_path():
    import engine as e
    for path in (e.BASE/'runtime/d3d9.dll',e.BASE/'runtime/payload/d3d9.dll',
                 e.BASE.parent/'runtime/payload/d3d9.dll'):
        try:
            if (path.is_file() and path.resolve()==path
                    and path.stat().st_size<32*1024**2
                    and _digest(path)==D3D9_PAYLOAD_SHA256):
                return path
        except OSError:continue
    return None


def _d3d9_target(profile):
    return profile/'drive_c/windows/syswow64/d3d9.dll'


def d3d9_ready(mode=None,profile=None):
    import engine as e
    root=Path(profile) if profile is not None else e.profile(mode)
    target=_d3d9_target(root)
    try:
        return (target.resolve()==target and target.is_file()
                and target.stat().st_size<32*1024**2
                and _digest(target)==D3D9_PAYLOAD_SHA256)
    except OSError:return False


def install_payload_d3d9(mode=None,profile=None):
    import engine as e
    root=Path(profile) if profile is not None else e.profile(mode)
    target=_d3d9_target(root)
    if d3d9_ready(profile=root):return False
    source=d3d9_payload_path()
    if not source:raise RuntimeError('В комплекте Byonix нет d3d9.dll DXVK.')
    target.parent.mkdir(parents=True,exist_ok=True)
    tmp=target.with_name('.'+target.name+'.tmp')
    try:
        shutil.copyfile(source,tmp)
        tmp.chmod(0o644)
        if target.exists() or target.is_symlink():target.unlink()
        os.replace(tmp,target)
    finally:tmp.unlink(missing_ok=True)
    return True


LEGACY_FONT_FILES={
    'Grand9K_Pixel.ttf':'8f15b768b5558a1a2c225e9c832ea39736e188f81c5ffd46201b8bfb79ef2092',
    'SpessFont.ttf':'cddb5986b3c18c44d854c0a7dd27e096c503a1945f176e6ed9df4a9d0113a56a',
    'smallr4.fnt':'7dbc06a017fd9cef3e7d3930896ea53b80b4653a3c478f330f7be71ebcc5a829',
    'smallr5.fnt':'8cdf8bd432d2ed97021652aa59594120b7f582fd0f9af8728836440d457b380a',
    'smallr6.fnt':'3b4f777a3b50e2a00fc05f53030ec232cece42339715696466b81d31fd1b3397',
    'smallhi_lat.fnt':'84e5f87bf5bc87cd0aa17db61b7c162e86c341fbb97d1ce9006fcce30f04e8fe',
    'smallhi_ru.fnt':'b67538e549eae10a9f42e2e241228c65aafe4c986c297605a0ce31c073dcee06',
    'msserif5.fnt':'015b2cdf535c4d81632ac559598d323a44f1d6c6f85063f198e606cc202fb537',
    'msserif6.fnt':'aef914ac03997d1a0fb29516badfa60f55e9fc82678f664ffa65500aeebc7f84',
}
LEGACY_FONT_TARGETS=('interface/fonts/Grand9K_Pixel.ttf','interface/fonts/SpessFont.ttf')
LEGACY_FONT_NAMES={
    'Grand9K Pixel (TrueType)':'Grand9K_Pixel.ttf','Spess Font (TrueType)':'SpessFont.ttf',
    'Small Fonts 4pt Cyrillic':'smallr4.fnt','Small Fonts 5pt Cyrillic':'smallr5.fnt',
    'Small Fonts 6pt Cyrillic':'smallr6.fnt','Small Fonts High ANSI':'smallhi_lat.fnt',
    'Small Fonts High Cyrillic':'smallhi_ru.fnt','MS Serif 5pt Cyrillic':'msserif5.fnt',
    'MS Serif 6pt Cyrillic':'msserif6.fnt',
}
LEGACY_FONT_SECTIONS={
    '[Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]',
    '[Software\\Wow6432Node\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]',
}
LEGACY_USP10_SHA='41a703e314eb8e397586b585c93f6e8243eccd44297c240a15c82d01516c35eb'
LEGACY_USP10_SECTION='[Software\\Wine\\AppDefaults\\dreamseeker.exe\\DllOverrides]'


def _legacy_cache_patched(path):
    try:
        with path.open('rb') as source:
            if not os.fstat(source.fileno()).st_size:
                return False
            with mmap.mmap(source.fileno(),0,access=mmap.ACCESS_READ) as view:
                for record_path in LEGACY_FONT_TARGETS:
                    needle=record_path.encode('ascii')+b'\0'
                    cursor=0
                    while True:
                        name=view.find(needle,cursor)
                        if name<0:break
                        cursor=name+1
                        start=name-22
                        if start<0:continue
                        span=struct.unpack_from('<I',view,start)[0]
                        length=struct.unpack_from('<I',view,start+18)[0]
                        if span!=18+len(needle)-1+length:continue
                        data_start=name+len(needle)
                        if data_start+length>len(view):continue
                        digest=hashlib.sha256(view[data_start:data_start+length]).hexdigest()
                        if digest==LEGACY_FONT_FILES[Path(record_path).name]:
                            return True
    except (OSError,ValueError,struct.error):
        return False
    return False


def _clean_legacy_registry(path,section_names,remove):
    try:
        data=path.read_bytes()
    except OSError:
        return False
    lines=data.splitlines(keepends=True)
    output=[]
    inside=False
    changed=False
    for raw in lines:
        line=raw.decode('utf-8',errors='replace').strip().replace('\\\\','\\')
        if line.startswith('['):
            header=line.split(']',1)[0]+']' if ']' in line else line
            inside=header in section_names
        elif inside and remove(line):
            changed=True
            continue
        output.append(raw)
    if not changed:
        return False
    tmp=path.with_name('.'+path.name+'.legacy-font.tmp')
    try:
        tmp.write_bytes(b''.join(output))
        shutil.copymode(path,tmp)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def cleanup_legacy_fonts(mode=None):
    import engine as e
    prefix=e.profile(mode)
    binary=e.folder(mode)
    if not prefix.is_dir() and not binary.is_dir():
        return []
    if e.running(mode,True):
        return []
    removed=[]
    fonts=prefix/'drive_c/windows/Fonts'
    for name,expected in LEGACY_FONT_FILES.items():
        path=fonts/name
        try:
            if path.is_file() and _digest(path)==expected:
                path.unlink()
                removed.append('fonts/'+name)
        except OSError:
            pass
    usp10=binary/'usp10.dll'
    try:
        if usp10.is_file() and _digest(usp10)==LEGACY_USP10_SHA:
            usp10.unlink()
            removed.append('bin/usp10.dll')
    except OSError:
        pass

    def legacy_font_line(line):
        for value_name,filename in LEGACY_FONT_NAMES.items():
            expected=f'"{value_name}"="C:\\windows\\Fonts\\{filename}"'
            if line.lower()==expected.lower():
                return True
        return False

    if _clean_legacy_registry(prefix/'system.reg',LEGACY_FONT_SECTIONS,legacy_font_line):
        removed.append('registry/fonts')
    if _clean_legacy_registry(prefix/'user.reg',{LEGACY_USP10_SECTION},
                              lambda line:line.lower()=='"usp10"="native,builtin"'):
        removed.append('registry/usp10')
    for cache in prefix.glob('drive_c/users/*/Documents/BYOND/cache/byond.rsc'):
        try:
            if _legacy_cache_patched(cache):
                cache.unlink()
                removed.append('cache/byond.rsc')
        except OSError:
            pass
    return removed


def ensure_components(conf=None,mode=None):
    import engine as e
    conf=dict(conf or e.load())
    profile=e.profile(mode)
    cleanup_legacy_fonts(mode)
    result={'gecko':[],'webview':False,'libraries':[],
            'account':has_account(mode)}
    result['gecko']=ensure_gecko(mode)
    result['libraries']=_support_libs(profile,mode)
    if install_payload_d3d9(mode):result['libraries'].append('d3d9.dll')
    if not e.webview(mode):
        for candidate in sorted(e.DATA.glob('byond/prefix-*')):
            if candidate==profile:continue
            if _copy_webview(candidate,profile):
                result['webview']=True
                break
    return result


def prefix_status(conf,mode=None):
    import engine as e
    path=e.profile()
    return dict(path=str(path),exists=path.is_dir(),registry=e.check_reg(path),
                byond=(e.folder()/'dreamseeker.exe').is_file(),webview=e.webview(),
                gecko=gecko_ready(mode),account=has_account(mode))

def set_prefix(path):
    import engine as e
    if e.running(1,True):raise RuntimeError('Сначала полностью закрой BYOND.')
    raw=e.layout()
    if path is None:
        raw.pop('prefixes',None)
        e.PREFIX=None
    else:
        if not isinstance(path,str) or not path.strip() or any(ch in path for ch in '\x00\r\n'):
            raise ValueError('Укажи абсолютный путь к папке префикса.')
        target=Path(path).expanduser()
        if not target.is_absolute() or target==Path('/'):
            raise ValueError('Путь префикса должен быть абсолютным и не может быть корнем /.')
        if target.exists() and not target.is_dir():
            raise ValueError('Путь префикса указывает на файл, а не на папку.')
        raw['prefixes']={e.DEFAULT_PREFIX:str(target)}
        e.PREFIX=target
    e.atomic(e.DATA/'layout.json',json.dumps(raw,ensure_ascii=False,indent=2).encode())
    e.LAYOUT=raw
    return e.profile()

def _wine_tool_env(mode,conf):
    import engine as e
    if not e.wine_ok(conf):raise RuntimeError('Выбранный Wine не найден или не запускается.')
    safe=dict(conf,renderer='DXVK')
    return e.env_for(mode,safe),e.wine_bins(conf)

def _terminal():
    candidates=(('x-terminal-emulator',['-e']),('konsole',['-e']),('gnome-terminal',['--']),
                ('xfce4-terminal',['-x']),('kitty',['-e']),('alacritty',['-e']),
                ('foot',['-e']),('xterm',['-e']))
    for name,args in candidates:
        found=shutil.which(name)
        if found:return [found,*args]
    return None

def open_console(mode,conf):
    import engine as e
    env,bins=_wine_tool_env(mode,conf)
    cmd=[str(bins['wine']),'cmd.exe']
    term=_terminal()
    try:
        if term:
            proc=sp.Popen([*term,*cmd],env=env,cwd=e.folder(mode),stdin=sp.DEVNULL,
                          stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
            return 'terminal'
        proc=sp.Popen([str(bins['wine']),'wineconsole.exe','cmd.exe'],env=env,cwd=e.folder(mode),
                      stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
        return 'wineconsole'
    except OSError as exc:
        raise RuntimeError('Не удалось открыть консоль Wine.') from exc

def open_tool(mode,conf,tool):
    import engine as e
    if tool not in ('winecfg.exe','regedit.exe'):raise ValueError('Неизвестная программа Wine.')
    env,bins=_wine_tool_env(mode,conf)
    try:
        sp.Popen([str(bins['wine']),tool],env=env,cwd=e.folder(mode),stdin=sp.DEVNULL,
                 stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
    except OSError as exc:
        raise RuntimeError(f'Не удалось открыть {tool}.') from exc

def _copy_webview(source,target):
    for base in ('Program Files (x86)','Program Files'):
        src=source/'drive_c'/base/'Microsoft/EdgeWebView'
        dst=target/'drive_c'/base/'Microsoft/EdgeWebView'
        if src.is_dir() and not dst.exists():
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copytree(src,dst)
            return True
    return False

def _stop_wineserver(server,env):
    try:sp.run([str(server),'-k'],env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=8)
    except (OSError,sp.SubprocessError):pass

def prepare_prefix(conf=None):
    import engine as e
    import signal
    conf=dict(conf or e.load())
    if e.running(1,True):raise RuntimeError('Сначала полностью закрой BYOND.')
    target=e.profile()
    target.mkdir(parents=True,exist_ok=True,mode=0o700)
    env=e.env_for(1,dict(conf,renderer='DXVK'))
    bins=e.wine_bins(conf)
    created=not e.check_reg(target)
    if created:
        try:
            proc=sp.Popen([str(bins['wine']),'wineboot.exe','-i'],env=env,cwd=target,
                          stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.PIPE,text=True,start_new_session=True)
            try:
                _,stderr=proc.communicate(timeout=120)
            except sp.TimeoutExpired:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except OSError:pass
                proc.communicate()
                raise
            if proc.returncode:
                raise sp.CalledProcessError(proc.returncode,proc.args,output='',stderr=stderr)
            sp.run([str(bins['server']),'-w'],env=env,stdin=sp.DEVNULL,timeout=20)
        except (OSError,sp.SubprocessError) as exc:
            _stop_wineserver(bins['server'],env)
            raise RuntimeError('Wine не смог создать префикс.') from exc
        if not e.check_reg(target):raise RuntimeError('Wine не создал реестр профиля.')
    app=target/'drive_c/Program Files (x86)/BYOND'
    copied_byond=False
    if not (app/'bin/dreamseeker.exe').is_file():
        source=byond_source(conf.get('byond_version',DEFAULT_BYOND))
        if not source:raise RuntimeError('Нет установленного BYOND для заполнения префикса.')
        app.mkdir(parents=True,exist_ok=True)
        for name in ('bin','cfg'):
            if (source/name).is_dir():shutil.copytree(source/name,app/name,dirs_exist_ok=True)
        loader=next((app_path/'bin/WebView2Loader.dll' for _,app_path in _profile_apps()
                     if (app_path/'bin/WebView2Loader.dll').is_file()),None)
        if webview_supported(conf.get('byond_version',DEFAULT_BYOND)) and not (app/'bin/WebView2Loader.dll').is_file() and loader:
            shutil.copy2(loader,app/'bin/WebView2Loader.dll')
        copied_byond=True
    _support_libs(target,1)
    install_payload_d3d9(profile=target)
    return dict(path=str(target),created=created,byond=copied_byond,webview=e.webview())

def byond_update(conf=None):
    import engine as e
    conf=dict(conf or e.load())
    current=conf.get('byond_version',DEFAULT_BYOND)
    target=BYOND_MIGRATIONS.get(current)
    if not target:return None
    try:
        done=json.loads((e.DATA/'byond-migrated.json').read_text())
        if done.get('from')==current and done.get('to')==target:return None
    except (OSError,ValueError,AttributeError):pass
    return target

def byond_target(conf=None):
    return byond_update(conf) or (conf or {}).get('byond_version',DEFAULT_BYOND)

def migrate_byond(conf=None):
    import engine as e
    conf=dict(conf or e.load())
    target=byond_update(conf)
    if not target:return None
    current=conf.get('byond_version',DEFAULT_BYOND)
    if not byond_source(target):install_byond(target)
    switch_byond(target,conf)
    e.atomic(e.DATA/'byond-migrated.json',json.dumps(dict(**{'from':current},to=target)).encode())
    return target

def installed_byond(conf=None):
    values=set()
    current=(conf or {}).get('byond_version',DEFAULT_BYOND)
    if valid_byond(current):values.add(current)
    root=versions_dir()
    if root.is_dir():
        for child in root.iterdir():
            if child.is_dir() and valid_byond(child.name) and byond_source(child.name):
                values.add(child.name)
    def key(version):
        return tuple(int(part) for part in version.split('.'))
    return sorted(values,key=key)

def byond_source(version):
    if not valid_byond(version):return None
    directory=versions_dir()/version
    needed=('byond.exe','dreamseeker.exe','byondcore.dll','byondext.dll','byondwin.dll','fmodex.dll')
    if all((directory/'bin'/name).is_file() and (directory/'bin'/name).stat().st_size>1000 for name in needed):
        return directory
    return None

def _profile_apps():
    import engine as e
    app=e.profile()/'drive_c/Program Files (x86)/BYOND'
    return [(1,app)] if app.is_dir() and (app/'bin').is_dir() else []

def store_current_byond(version,conf=None):
    version=version or (conf or {}).get('byond_version',DEFAULT_BYOND)
    if not valid_byond(version):raise ValueError('Укажи версию BYOND в формате 516.1694.')
    existing=byond_source(version)
    if existing:return existing
    apps=_profile_apps()
    if not apps:raise RuntimeError('Не найдено установленного BYOND для сохранения версии.')
    source=apps[0][1]
    versions_dir().mkdir(parents=True,exist_ok=True,mode=0o700)
    tmp=Path(tempfile.mkdtemp(dir=versions_dir(),prefix=f'.{version}-'))
    target=versions_dir()/version
    try:
        for name in ('bin','cfg'):
            if not (source/name).is_dir():raise RuntimeError(f'В профиле BYOND отсутствует папка {name}.')
            shutil.copytree(source/name,tmp/name)
        if byond_source(version):return versions_dir()/version
        if target.exists():shutil.rmtree(target)
        tmp.rename(target)
        return target
    except Exception:
        shutil.rmtree(tmp,ignore_errors=True)
        raise

def switch_byond(version,conf=None):
    if not valid_byond(version):raise ValueError('Укажи версию BYOND в формате 516.1694.')
    import engine as e
    conf=dict(conf or e.load())
    current=conf.get('byond_version',DEFAULT_BYOND)
    for mode in (0,1,2):
        if e.running(mode,True):raise RuntimeError('Сначала полностью закрой BYOND.')
    source=byond_source(version)
    apps=[app for _,app in _profile_apps()]
    if not apps:raise RuntimeError('Нет установленных профилей BYOND.')
    if not source:
        if version==current:return version
        raise RuntimeError(f'Версия BYOND {version} не установлена.')
    if version!=current:
        try:store_current_byond(current,conf)
        except RuntimeError:pass
    staged=[]
    try:
        for app in apps:
            for name in ('bin','cfg'):
                src=source/name
                if not src.is_dir():raise RuntimeError(f'Версия BYOND {version} неполная: нет папки {name}.')
                new=app/(name+'.new');old=app/(name+'.old')
                if old.exists():shutil.rmtree(old)
                if new.exists():shutil.rmtree(new)
                shutil.copytree(src,new)
            old_loader=app/'bin/WebView2Loader.dll'
            if (webview_supported(version) and old_loader.is_file()
                    and not (app/'bin.new/WebView2Loader.dll').is_file()):
                shutil.copy2(old_loader,app/'bin.new/WebView2Loader.dll')
            staged.append(app)
        swapped=[]
        try:
            for app in staged:
                for name in ('bin','cfg'):
                    old=app/(name+'.old');new=app/(name+'.new');current_dir=app/name
                    if old.exists():shutil.rmtree(old)
                    if current_dir.exists():current_dir.rename(old)
                    new.rename(current_dir)
                    swapped.append((app,name,old))
        except Exception:
            for app,name,old in reversed(swapped):
                current_dir=app/name
                if current_dir.exists():shutil.rmtree(current_dir,ignore_errors=True)
                if old.exists():old.rename(current_dir)
            raise
        for app,_,old in swapped:
            if old.exists():shutil.rmtree(old,ignore_errors=True)
    except Exception:
        for app in staged:
            for name in ('bin','cfg'):
                for suffix in ('.new','.old'):
                    path=app/(name+suffix)
                    if path.exists():shutil.rmtree(path,ignore_errors=True)
        raise
    conf['byond_version']=version
    e.save(conf)
    return version

def _download_args():
    import engine as e
    proxy_file=e.DATA/'proxy.json'
    import connection
    conf=e.load()
    bypass=bool(conf.get('proxy_bypass_regions'))
    if not connection.scope_enabled('launcher',conf):
        return ['--proxy','','--noproxy','*']
    if not proxy_file.is_file() and not bypass:return []
    if connection.direct_route('launcher'):return ['--proxy','','--noproxy','*']
    endpoint=connection.checked_route('launcher')
    if endpoint==connection.DIRECT:return ['--proxy','','--noproxy','*']
    auth=''
    if endpoint.username or endpoint.password:
        auth=quote(endpoint.username,safe='')+':'+quote(endpoint.password,safe='')+'@'
    return ['--proxy',f'socks5h://{auth}{endpoint.address}','--noproxy','']

def _extract_byond(archive,version):
    tool=shutil.which('7zz') or shutil.which('7z')
    if not tool:raise RuntimeError('Для установки BYOND нужен 7zip (7zz или 7z).')
    versions_dir().mkdir(parents=True,exist_ok=True,mode=0o700)
    tmp=Path(tempfile.mkdtemp(dir=versions_dir(),prefix=f'.{version}-'))
    backup=None
    try:
        result=sp.run([tool,'x','-y','-o'+str(tmp),str(archive),'bin/*','cfg/*'],
                      stdout=sp.DEVNULL,stderr=sp.PIPE,text=True,timeout=180)
        if result.returncode:
            raise RuntimeError('Архив BYOND не распаковался: '+(result.stderr or '').strip()[:160])
        if webview_supported(version) and not (tmp/'bin/WebView2Loader.dll').is_file():
            for _,app in _profile_apps():
                loader=app/'bin/WebView2Loader.dll'
                if loader.is_file():
                    shutil.copy2(loader,tmp/'bin/WebView2Loader.dll')
                    break
        if not all((tmp/'bin'/name).is_file() and (tmp/'bin'/name).stat().st_size>1000 for name in CORE_BYOND_FILES):
            raise RuntimeError('Архив BYOND не содержит всех компонентов.')
        target=versions_dir()/version
        if target.exists():
            backup=Path(tempfile.mkdtemp(dir=versions_dir(),prefix=f'.{version}-old-'))
            backup.rmdir()
            target.rename(backup)
        tmp.rename(target)
        if backup is not None:shutil.rmtree(backup,ignore_errors=True)
        return target
    except Exception:
        if backup is not None and backup.exists() and not (versions_dir()/version).exists():
            backup.rename(versions_dir()/version)
        shutil.rmtree(tmp,ignore_errors=True)
        raise

def _byond_cache_dirs(cache=None):
    import engine as e
    if cache is not None:return [Path(cache)]
    result=[]
    for path in (e.DATA/'downloads',Path.home()/'Downloads',
                 e.BASE.parent/'downloads',e.BASE/'downloads'):
        if path not in result:result.append(path)
    return result

def install_byond(version,cache=None):
    build=byond_build(version)
    existing=byond_source(version)
    if existing:return existing
    import engine as e
    cache_dir=Path(cache) if cache else e.DATA/'downloads'
    cache_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    archive=next((folder/f'{version}_byond.exe' for folder in _byond_cache_dirs(cache)
                  if _valid_byond_file(folder/f'{version}_byond.exe',build)),None)
    if archive is None:
        archive=cache_dir/f'{version}_byond.exe'
        curl=shutil.which('curl')
        if not curl:raise RuntimeError('Для загрузки BYOND нужен curl.')
        args=[curl,'-q','--fail','--silent','--show-error','--location','--http1.1','--proto','=https',
              '--proto-redir','=https','--max-filesize','120000000','--connect-timeout','12',
              '--max-time','300','--speed-limit','256','--speed-time','15',
              *BROWSER_HEADERS,*_download_args(),build['url']]
        with tempfile.NamedTemporaryFile(dir=cache_dir,delete=False) as tmp:
            tmp_path=Path(tmp.name)
        try:
            download=sp.run([*args,'-o',str(tmp_path)],timeout=320)
            if download.returncode or not tmp_path.is_file():
                try:
                    browser_download.download(build['url'],tmp_path,timeout=300,
                                              size=build.get('size'))
                except Exception:
                    raise RuntimeError(f'Не удалось скачать BYOND {version}. Проверь сеть или прокси.')
            if build['sha256'] and _digest(tmp_path)!=build['sha256']:
                raise RuntimeError('Контрольная сумма BYOND не совпала.')
            if not _valid_byond_file(tmp_path,build):
                raise RuntimeError(f'Загруженный файл BYOND {version} повреждён.')
            e.atomic(archive,tmp_path.read_bytes())
        finally:
            tmp_path.unlink(missing_ok=True)
    return _extract_byond(archive,version)

def install_byond_file(version,path):
    build=byond_build(version)
    if not isinstance(path,(str,Path)) or not str(path).strip():
        raise ValueError('Выбери .exe установщик BYOND.')
    source=Path(path).expanduser()
    if not source.is_file():raise ValueError('Файл установщика BYOND не найден.')
    try:
        size=source.stat().st_size
        with source.open('rb') as handle:magic=handle.read(2)
    except OSError as exc:
        raise ValueError('Не удалось прочитать файл установщика BYOND.') from exc
    if size<=100_000 or size>200_000_000 or magic!=b'MZ':
        raise ValueError('Файл не похож на установщик BYOND (.exe).')
    if build['sha256'] and _digest(source)!=build['sha256']:
        raise ValueError('Контрольная сумма BYOND не совпала.')
    return _extract_byond(source,version)

def _main(argv):
    if len(argv)==3 and argv[1]=='install-byond':
        version=argv[2]
        install_byond(version)
        switch_byond(version)
        print(f'BYOND {version} installed')
        return 0
    if len(argv)==4 and argv[1]=='install-byond-file':
        version,path=argv[2],argv[3]
        install_byond_file(version,path)
        switch_byond(version)
        print(f'BYOND {version} installed from file')
        return 0
    if len(argv) in (2,3) and argv[1]=='prepare-prefix':
        info=prepare_prefix()
        print('Prefix prepared: '+info['path'])
        return 0
    print('Usage: wineenv.py install-byond <version> | install-byond-file <version> <file.exe> | prepare-prefix')
    return 2

if __name__=='__main__':
    import sys
    try:sys.exit(_main(sys.argv))
    except (RuntimeError,ValueError,OSError,sp.SubprocessError) as error:
        print(i18n.english(str(error)),file=sys.stderr)
        sys.exit(1)
