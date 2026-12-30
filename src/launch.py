#!/usr/bin/env python3
import sys, subprocess as sp, socket, os, re, json, time, fcntl
from pathlib import Path
import engine as e
import i18n
import network as net
import bundle
import service
import wineenv

import session
import shutil
import connection

def map_rate(path):
    return session.frames(path).get('fps')


def check_name(key):
    mapping = {
        'BYOND · Dream Seeker': 'BYOND',
        'Wine · EGL': 'EGL в Wine',
        'Реестр Wine': 'Реестр Wine',
        'Браузер WebView2': 'Браузер',
        'Браузер IE': 'Браузер',
        'Прямое подключение': 'Сеть',
        connection.LABEL: 'Прокси',
        'sing-box': 'sing-box',
        'Radmin VPN': 'Radmin VPN',
    }
    if key.startswith('Графика · '):
        return 'Графика'
    if key == e.CHROMIUM_LABEL or key.endswith(' · BYOND 516+'):
        return 'Панели Chromium'
    return mapping.get(key, key)

def tunnel_supported():
    return bool(shutil.which('socat') and os.access('/dev/net/tun',os.R_OK|os.W_OK))

def status(mode):
    p=e.profile(mode)
    conf=e.load()
    checks={}
    external=conf.get('wine_version','byonix')!='byonix'
    cold=not external and bundle.available() and not bundle.ready()
    wine_label=e.wine_label(conf)
    checks[wine_label]=cold or e.wine_ok(conf)
    if not e.renderer_compatible(conf,mode):
        checks[f'Графика · {conf["renderer"]}']=False
    if not external and mode in (1,2) and conf['renderer'] in e.SPECIAL:
        import byonix24
        checks[wine_label] &= byonix24.ready(mode)
    byond_files=wineenv.byond_files(conf.get('byond_version',''))
    checks['BYOND · Dream Seeker']=all((e.folder(mode)/n).is_file() for n in byond_files)
    checks['Реестр Wine']=e.check_reg(p)
    if conf.get('wine_egl','auto')!='auto':
        checks['Wine · EGL']=wineenv.egl_status(conf)['ok']
    browser=e.browser_engine(conf)
    compatible=e.browser_compatible(conf)
    if browser=='chromium':
        checks['Браузер WebView2']=compatible and e.webview(mode)
    else:
        checks['Браузер IE']=compatible
    if mode in (1,2) and conf['native_online' if mode==1 else 'native_local']:
        import native_session
        if not wineenv.webview_supported(conf.get('byond_version','')):
            checks[e.CHROMIUM_LABEL+' · BYOND 516+']=False
        else:
            if browser=='chromium' and (mode==2 or not e.webview(mode)):
                checks.pop('Браузер WebView2',None)
            if mode!=2:
                checks['BYOND · Dream Seeker']=all((e.folder(mode)/name).is_file() for name in byond_files)
            checks[e.CHROMIUM_LABEL]=native_session.ready()
    proxy_error=''
    sing_error=''
    tunnel_ok=None
    proxy_changed=False
    proxy_hard=False
    direct=False
    game_route=None
    route_error=''
    if mode==1:
        try:
            game_route=connection.route('game')
        except RuntimeError as fault:
            route_error=str(fault)
            proxy_hard=True
        direct=game_route==connection.DIRECT
    if direct:
        checks['Прямое подключение']=True
    elif mode!=2:
        try:
            net.check_proxy('game') if mode==1 else net.check_proxy()
            checks[connection.LABEL]=True
        except (OSError,RuntimeError,sp.SubprocessError) as fault:
            checks[connection.LABEL]=False
            proxy_error=str(fault) if isinstance(fault,RuntimeError) else 'Требуется проверка SOCKS5 в настройках → Прокси.'
            proxy_error=proxy_error or route_error
        try:
            connection.binary()
            checks['sing-box']=True
            tunnel_ok=tunnel_supported()
            if not tunnel_ok:
                checks[connection.LABEL]=False
                proxy_hard=True
                if not proxy_error:proxy_error='Для SOCKS5 требуются socat и доступ к /dev/net/tun.'
        except RuntimeError as fault:
            checks['sing-box']=False
            sing_error=str(fault)
            proxy_hard=True
            if not proxy_error:proxy_error=sing_error
    strict=bool(conf.get('proxy_block',True) or conf.get('proxy_bypass_regions'))
    proxy_blocked=bool(proxy_error and (mode!=1 or proxy_hard or strict))
    if mode==0:
        checks['Radmin VPN']=(cold or (net.rv/'app/wine/bin/wine').is_file()) and all(x.is_file() for x in [net.rv/'launch.sh',e.DATA.parent/'radmin-vpn-linux/wineprefix/drive_c/Program Files (x86)/Radmin VPN/RvControlSvc.exe'])
    game=e.running(mode)
    if mode==1 and game:
        proxy_changed=game_route is None or not connection.matches(connection.runtime()/'upstream',game_route)
    ping=None
    route=False
    if mode==0 and (ns:=net.namespace()):
        try:
            route=sp.run(ns+[e.python(),str(e.BASE/'network.py'),'--route'],timeout=3).returncode==0
            if game and route:
                raw=net.read(*ns,'ss','-Htin',f'dst {net.target()[0]} and dport = :{net.target()[1]}')
                m=re.search(r'\brtt:([\d.]+)',raw)
                if m:ping=round(float(m[1]))
        except (OSError,sp.SubprocessError):pass
    log=[e.DATA/'client.log',e.BASE/'online/network.log',e.DATA/'mode2.log'][mode]
    live=session.inspect(game,mode) if game else {}
    if game:live.update(session.live_frames(mode,log))
    if mode==1:route=direct_session(game) if direct else live.get('tunnel',False)
    fps=live.get('fps')
    account=compatible and (True if browser=='ie' else e.webview(mode))
    diagnostics=[]
    def diag(label, status, detail):
        diagnostics.append(dict(label=label, status=status, detail=detail))
    wine_ok=bool(checks.get(wine_label))
    if cold and wine_ok:
        diag('Wine','ok','Комплект Wine будет распакован при первом запуске.')
    elif wine_ok:
        diag('Wine','ok','Wine готов к запуску.')
    else:
        diag('Wine','error','Wine не прошёл проверку. Требуется другая сборка Wine в настройках.')
    if any(k.startswith('Графика · ') for k in checks):
        diag('Графика','error','Рендерер несовместим с выбранным Wine. Требуются другой рендерер или сборка Wine.')
    else:
        diag('Графика','ok',str(conf.get('renderer','')))
    if checks.get('BYOND · Dream Seeker'):
        diag('BYOND','ok','Dream Seeker установлен.')
    else:
        diag('BYOND','error','Dream Seeker не найден. Требуется установка BYOND в настройках.')
    if checks.get('Реестр Wine'):
        diag('Реестр Wine','ok','Реестр Wine исправен.')
    else:
        diag('Реестр Wine','error','Реестр Wine повреждён. Требуется восстановление.')
    if 'Wine · EGL' in checks:
        ok=bool(checks['Wine · EGL'])
        diag('EGL в Wine','ok' if ok else 'error','EGL доступен.' if ok else 'EGL недоступен для выбранной сборки Wine.')
    browser_ok=bool(checks.get('Браузер WebView2' if browser=='chromium' else 'Браузер IE'))
    if browser_ok:
        browser_detail='WebView2 работает.' if browser=='chromium' else 'Internet Explorer работает.'
    elif not compatible:
        browser_detail='Движок браузера несовместим с версией BYOND. Требуется другой движок в настройках.'
    elif browser=='chromium':
        browser_detail='WebView2 не установлен. Требуются Internet Explorer или установка WebView2.'
    else:
        browser_detail='Internet Explorer недоступен. Требуется WebView2 в настройках.'
    diag('Браузер','ok' if browser_ok else 'error',browser_detail)
    if e.CHROMIUM_LABEL+' · BYOND 516+' in checks:
        diag('Панели Chromium','error','Требуется BYOND 516 или новее.')
    elif e.CHROMIUM_LABEL in checks:
        ok=bool(checks[e.CHROMIUM_LABEL])
        diag('Панели Chromium','ok' if ok else 'error','Панели Chromium готовы.' if ok else 'Панели Chromium недоступны. Требуется переустановка сборки или отключение нативных панелей.')
    if mode==0:
        ok=bool(checks.get('Radmin VPN'))
        diag('Radmin VPN','ok' if ok else 'error','Комплект Radmin VPN готов.' if ok else 'Комплект Radmin VPN не найден. Требуется переустановка сборки.')
    elif mode==1:
        if direct:
            diag('Сеть','ok','Прямое подключение.')
        else:
            proxy_ok=bool(checks.get(connection.LABEL))
            if proxy_ok:
                address=getattr(game_route,'address','')
                proxy_detail=f'{address}, соединение работает.' if address else 'SOCKS5 доступен.'
            else:
                proxy_detail=proxy_error or route_error or 'SOCKS5 недоступен. Проверь профиль в настройках → Прокси.'
            diag('Прокси','ok' if proxy_ok else 'error',proxy_detail)
            if 'sing-box' in checks:
                ok=bool(checks['sing-box'])
                diag('sing-box','ok' if ok else 'error','Исполняемый файл найден.' if ok else (sing_error or 'Исполняемый файл не найден.'))
            if tunnel_ok is True:
                diag('Туннель','ok','socat и /dev/net/tun доступны.')
            elif tunnel_ok is False:
                diag('Туннель','error','Требуются socat и доступ к /dev/net/tun.')
            if game and proxy_changed:
                diag('Маршрут игры','warn','Перезапустите игру для применения прокси или прямого подключения.')
            elif game:
                if direct:
                    diag('Подключение игры','ok' if route else 'error',
                         'Игра работает напрямую.' if route else 'Прямое подключение не подтверждено. Требуется перезапуск игры.')
                else:
                    connected=route and checks.get(connection.LABEL)
                    diag('Подключение игры','ok' if connected else 'error',
                         'Игра работает через прокси.' if connected else 'Туннель или SOCKS5 не подтверждены. Требуется перезапуск игры.')
        diag('Вход BYOND','ok' if account else 'warn',
             'Аккаунт BYOND доступен.' if account else 'Доступен только гостевой вход. Для входа в аккаунт требуется WebView2.')
    elif mode==2 and e.LOCAL_UNIT:
        try:
            active=service.external_state(e.LOCAL_UNIT) in ('active','activating','running','started')
        except Exception:
            active=False
        diag('Локальная служба','ok' if active else 'warn',
             'Служба активна.' if active else 'Служба остановлена. Включение доступно кнопкой ниже.')
    return dict(direct=direct,account=account,proxy_changed=proxy_changed,proxy_error=proxy_error,proxy_blocked=proxy_blocked,live=live,checks=checks,diagnostics=diagnostics,game=game,fps=fps,ping=ping,route=route,mode=mode)

def direct_session(pid):
    try:
        return bool(pid and connection.matches(connection.runtime()/'upstream',connection.DIRECT)
                    and connection.netns(pid)==connection.netns())
    except OSError:return False

def await_online(timeout=35,direct=False):
    # systemd-run returning success only confirms dispatch. Wait for Dream Seeker.
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        pid=e.running(1)
        if pid:
            if direct:
                if direct_session(pid):return 'Dream Seeker запущен напрямую'
                raise RuntimeError('Не удалось подтвердить прямое подключение.')
            live=session.inspect(pid,1)
            if live.get('tunnel') is True:
                return 'Dream Seeker запущен через ss13tun'
            if live.get('tunnel') is False:
                raise RuntimeError('Не удалось подтвердить изоляцию игры. Проверь сетевой профиль.')
        time.sleep(.5)
    return 'Пока нет подтверждения запуска. Проверь окно BYOND и журнал режима онлайн.'

def wait_for_display():
    # XWayland may briefly report 0 x 0 while the laptop panel wakes.
    # Only a confirmed empty screen warrants delaying the game.
    for attempt in range(7):
        try:
            info=sp.check_output(['xrandr','--current'],env=dict(os.environ,LC_ALL='C'),
                                 stderr=sp.DEVNULL,timeout=1)
        except (OSError,sp.SubprocessError):
            return
        if not re.search(rb'^Screen \d+:[^\n]*\bcurrent\s+0\s*x\s*0\b',info,re.M):
            return
        if attempt<6:
            time.sleep(.5)
    raise RuntimeError('Система сообщает размер экрана 0×0. Включи дисплей и повтори запуск.')

def manager_available():
    try:return service.backend()!='none'
    except (OSError,sp.SubprocessError):return False


def online_session_active():
    lock=e.runtime_dir()/'ss13-online/session.lock'
    try:
        with lock.open('a') as handle:
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return True
            fcntl.flock(handle,fcntl.LOCK_UN)
    except OSError:pass
    return (e.runtime_dir()/'ss13-online/view').is_file()


def local_status():
    unit=e.LOCAL_UNIT
    kind=service.backend()
    if not unit:
        return dict(configured=False,unit='',state='',active=False,backend=kind)
    state=service.external_state(unit)
    active=state in ('active','activating','running','started')
    return dict(configured=True,unit=unit,state=state,active=active,backend=kind)


def local_action(action):
    unit=e.LOCAL_UNIT
    if not unit:
        raise RuntimeError('Локальная служба не настроена в layout.json.')
    if action not in ('start','stop','restart'):
        raise ValueError('Неизвестное действие службы.')
    if service.backend()=='none':
        raise RuntimeError('Для локальной службы включи systemd, runit или OpenRC.')
    if not service.external(unit,action):
        raise RuntimeError(f'Не удалось выполнить действие «{action}» для {unit}.')
    return dict(local_status(), action=action)


def stop(mode=None):
    modes=(1,2)
    was_running=any(e.running(m,True) for m in modes)
    prefixes=tuple(f'byonix-{m}-' for m in modes)
    names=service.active_names(prefixes)
    if names:
        was_running=True
    for name in names:
        service.stop(name)
    conf=e.load()
    bins=e.wine_bins(conf)
    seen=set()
    for m in modes:
        prefix=e.profile(m)
        if prefix in seen:
            continue
        seen.add(prefix)
        env=dict(os.environ,WINEPREFIX=str(prefix),WINESERVER=str(bins['server']),
                 WINELOADER=str(bins['wine']))
        try:
            sp.run([str(bins['server']),'-k'],env=env,stdin=sp.DEVNULL,
                   stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=6)
        except (OSError,sp.SubprocessError):
            pass
    if not was_running:
        return 'BYOND уже закрыт'
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        if not any(e.running(m,True) for m in modes):
            return 'BYOND закрыт'
        time.sleep(.1)
    return 'BYOND закрывается'

def stop_background_pager(mode=1):
    if mode!=1 or e.running(1) or not e.running(1,True) or online_session_active():
        return False
    c=e.load()
    bins=e.wine_bins(c)
    env=dict(os.environ,WINEPREFIX=str(e.profile(mode)),WINESERVER=str(bins['server']),
             WINELOADER=str(bins['wine']))
    try:
        sp.run([str(bins['server']),'-k'],env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,
               stderr=sp.DEVNULL,timeout=6)
    except (OSError,sp.SubprocessError):
        return False
    for _ in range(10):
        if not e.running(mode,True):
            return True
        time.sleep(.1)
    return False

def _pager_prepare(c):
    e.DATA.mkdir(exist_ok=True,parents=True)
    if os.environ.get('BYONIX_AUTO_PROVISION')=='1':
        import provision
        if provision.missing(c,1) or provision.webview_outdated(c,1) or wineenv.byond_update(c):
            prepared=provision.ensure(c,1)
            if not prepared['ok']:
                raise RuntimeError('Не удалось установить компоненты: '+'; '.join(prepared['errors']))
            c=e.load()
    wineenv.ensure_components(c,1)
    if c.get('wine_version','byonix')=='byonix':
        bundle.ensure()
        if not e.runtime_ok():raise RuntimeError('Комплект Wine не прошёл проверку.')
    elif not e.wine_ok(c):
        raise RuntimeError('Выбранный Wine не прошёл проверку.')
    wineenv.ensure_auto_login(1)

def _pager_launch(c,wait=False):
    env=e.env_for(1,dict(c,renderer='DXVK'))
    bins=e.wine_bins(c)
    proc=sp.Popen([str(bins['wine']),'byond.exe'],env=env,cwd=e.folder(1),
                  stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=not wait)
    return proc.wait() if wait else 0

def _pager_tail(path):
    try:return path.read_text(errors='replace').strip()[-240:]
    except OSError:return ''

def _pager_proxied(c):
    endpoint=connection.route('byond')
    if endpoint==connection.DIRECT:
        _pager_launch(c)
        return 'BYOND открыт'
    connection.probe(endpoint)
    connection.binary()
    clean_env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy')}
    clean_env['BYONIX_EXPECTED_SOCKS']=endpoint.key
    log=e.BASE/'online/pager-network.log'
    helper=sp.Popen([e.python(),'-B',str(e.BASE/'online/pager.py')],env=clean_env,
                    stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
    until=time.monotonic()+18
    while time.monotonic()<until:
        if e.running(1,True):return 'BYOND открыт через прокси'
        if helper.poll() is not None:
            detail=_pager_tail(log)
            raise RuntimeError('Не удалось открыть BYOND через прокси.'+(': '+detail if detail else ''))
        time.sleep(.15)
    if e.running(1,True):return 'BYOND открыт через прокси'
    return 'BYOND открывается через прокси'

def pager():
    c=e.load()
    if e.running(1,True):
        for _ in range(20):
            if session.show_pager(1):break
            time.sleep(.1)
        return 'BYOND уже открыт'
    if e.running(2,True):
        session.focus(2)
        return 'BYOND уже открыт'
    _pager_prepare(c)
    return _pager_proxied(e.load())

def pager_inside():
    if os.environ.get('BYONIX_BYOND_INSIDE')!='1':
        raise RuntimeError('Некорректное окружение BYOND.')
    code=_pager_launch(e.load(),wait=True)
    if code:
        raise RuntimeError(f'BYOND завершился с кодом {code}.')
    return 'BYOND закрыт'

def start(mode,s=''):
    c=e.load()
    e.DATA.mkdir(exist_ok=True,parents=True)
    with (e.DATA/'play.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('Запуск уже выполняется.')
        if e.running(mode):return 'Игра уже открыта'
        if mode==1:
            stop_background_pager(mode)
        if os.environ.get('BYONIX_AUTO_PROVISION')=='1':
            import provision
            if provision.missing(c,mode) or provision.webview_outdated(c,mode) or wineenv.byond_update(c):
                prepared=provision.ensure(c,mode)
                if not prepared['ok']:
                    raise RuntimeError('Не удалось установить компоненты: '+'; '.join(prepared['errors']))
                c=e.load()
        target=e.address(s) if mode==1 else ''
        if mode==1 and e.running(1,True):
            if e.online_view()!=('chromium' if c['native_online'] else 'webview2'):
                raise RuntimeError(e.SWITCH_VIEW)
            if e.online_driver()!=c['renderer']:
                raise RuntimeError(e.SWITCH_DRIVER)
            if e.online_wine() not in ('',c.get('wine_version','byonix')):
                raise RuntimeError(e.SWITCH_WINE)
            if e.online_web() not in ('',e.browser_engine(c)):
                raise RuntimeError(e.SWITCH_WEB)
        if mode==1:
            upstream=connection.route('game')
            if e.running(1,True) and not connection.matches(connection.runtime()/'upstream',upstream):
                raise RuntimeError(connection.SWITCH)
        if mode==1 and not target and e.browser_engine(c)=='chromium' and not e.webview(1):
            raise RuntimeError('Для входа в аккаунт установи WebView2. Гостевой вход доступен по адресу сервера.')
        state=status(mode)
        if state.get('proxy_blocked'):raise RuntimeError(state['proxy_error'])
        checks=state['checks']
        block_proxy=bool(c.get('proxy_block',True) or c.get('proxy_bypass_regions'))
        missing=[k for k,v in checks.items() if not v and not (mode==1 and k==connection.LABEL and not block_proxy)]
        if missing:raise RuntimeError('Проверь компоненты: '+', '.join(dict.fromkeys(check_name(k) for k in missing)))
        if c.get('wine_version','byonix')=='byonix':
            bundle.ensure()
            if not e.runtime_ok():raise RuntimeError('Комплект Wine не прошёл проверку.')
        elif not e.wine_ok(c):
            raise RuntimeError('Выбранный Wine не прошёл проверку.')
        wait_for_display()
        wineenv.ensure_components(c,mode)
        wineenv.ensure_auto_login(mode)
        if mode==0:
            net.start(False)
            if not e.running(0):raise RuntimeError('Проверь окно BYOND и соединение Radmin.')
        else:
            cmd=[e.python(),str(e.BASE/'local.py')] if mode==2 else [e.python(),str(e.BASE/'online/launch.py'),target]
            if mode==2 and c['renderer'] in e.SPECIAL:
                import byonix24
                cmd=byonix24.local_command()
            inherit=[key+'='+os.environ[key] for key in ('HOME','DISPLAY','XAUTHORITY','XDG_RUNTIME_DIR','XDG_CONFIG_HOME','XDG_CACHE_HOME','PATH') if os.environ.get(key)]
            cmd=['env','BYONIX_SESSION_RENDERER='+c['renderer'],'BYONIX_SESSION_WEB='+e.browser_engine(c),'XDG_DATA_HOME='+str(e.DATA.parent),*inherit,*cmd]
            if mode==1:cmd.insert(1,'BYONIX_EXPECTED_SOCKS='+upstream.key)
            if mode==1:cmd.insert(1,'BYONIX_SESSION_WINE='+c.get('wine_version','byonix'))
            kind=service.run('byonix-'+str(mode)+'-'+str(os.getpid()),cmd,
                             log=e.DATA/('mode'+str(mode)+'.log'),properties=net.limits())
            if target:return await_online(direct=upstream==connection.DIRECT)
            return 'Запуск передан BYOND' if kind!='none' else 'Клиент запускается без службы'
        return 'Запуск передан BYOND'

def _english_status(data):
    result = dict(data)
    checks = {}
    for key, value in data.get('checks', {}).items():
        if key.startswith('Графика · '):
            key = 'Graphics · ' + key[len('Графика · '):]
        elif key == 'Прямое подключение':
            key = 'Direct connection'
        elif key == 'Прокси SOCKS5':
            key = 'SOCKS5 proxy'
        elif key == 'Реестр Wine':
            key = 'Wine registry'
        elif key.startswith('Браузер '):
            key = key[len('Браузер '):] + ' browser'
        checks[i18n.english(key)] = value
    result['checks'] = checks
    if result.get('diagnostics'):
        result['diagnostics'] = [
            dict(label=i18n.english(str(item.get('label', ''))),
                 status=item.get('status', 'error'),
                 detail=i18n.english(str(item.get('detail', ''))))
            for item in result['diagnostics']]
    if result.get('proxy_error'):
        result['proxy_error'] = i18n.english(str(result['proxy_error']))
    return result

if __name__=='__main__':
    if len(sys.argv)<2:sys.exit(2)
    mode=int(sys.argv[2]) if len(sys.argv)>2 else 1
    if mode not in (0,1,2):sys.exit(2)
    try:
        if sys.argv[1]=='check':
            data=status(mode)
            print(json.dumps(data if os.environ.get('BYONIX_INTERNAL_STATUS')=='1' else _english_status(data),ensure_ascii=False))
        elif sys.argv[1]=='play':print(i18n.english(start(mode,sys.argv[3] if len(sys.argv)>3 else '')))
        elif sys.argv[1]=='pager':print(i18n.english(pager()))
        elif sys.argv[1]=='pager-inside':print(i18n.english(pager_inside()))
        elif sys.argv[1]=='stop':print(i18n.english(stop(int(sys.argv[2]) if len(sys.argv)>2 else None)))
        elif sys.argv[1]=='local-status':print(json.dumps(local_status(),ensure_ascii=False))
        elif sys.argv[1]=='local':
            if len(sys.argv)<3:sys.exit(2)
            print(json.dumps(local_action(sys.argv[2]),ensure_ascii=False))
        elif sys.argv[1]=='restore':e.restore(mode);print('Profile restored')
        else:sys.exit(2)
    except (RuntimeError,ValueError,OSError,sp.SubprocessError) as err:
        print(i18n.english(str(err)));sys.exit(1)
