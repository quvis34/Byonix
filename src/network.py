#!/usr/bin/env python3
"""Byonix entry point. The Radmin service owns the private network namespace."""
import fcntl, os, re, socket, subprocess as sp, sys, time
from pathlib import Path
import engine
import i18n
import connection
import service as services
base=Path(__file__).resolve().parent
root=engine.BYOND
rv=base/'rv'
unit='radmin-byonix-proxy.service'
service='byonix-radmin'
def target():
    value=engine.LAYOUT.get('radmin_server','')
    match=re.fullmatch(r'(26(?:[.][0-9]{1,3}){3}):([0-9]{1,5})',str(value))
    if not match or any(int(v)>255 for v in match[1].split('.')) or not 0<int(match[2])<65536:
        raise RuntimeError('Укажи radmin_server в layout.json для отдельного профиля Radmin.')
    return match[1],int(match[2])
os.umask(0o077)

def read(*cmd):
    return sp.check_output(cmd,text=True,stderr=sp.DEVNULL,timeout=7).strip()

def alive(name):
    return services.alive(name)

def notify(msg):
    sp.run(['notify-send','-t','6000','Byonix: Radmin',msg],check=False)

def check_proxy(scope=None):
    if scope is None:
        return connection.checked()
    endpoint = connection.route(scope)
    if endpoint == connection.DIRECT:
        return None
    return connection.probe(endpoint)

def namespace():
    pids=sp.run(['pgrep','-u',str(os.getuid()),'-x','RvControlSvc.ex'],capture_output=True,text=True).stdout.split()
    for pid in pids:
        if not services.owns(unit,pid):
            continue
        return ['nsenter','-t',pid,'--user','--preserve-credentials','--net','--mount','--pid','--',
                'setpriv','--no-new-privs']
    return []

def protected():
    if {n for _,n in socket.if_nameindex()}!={'lo','rvtunnel','radminvpn0'}:
        return False
    if not re.search(r'^CapEff:\s+0+$',Path('/proc/self/status').read_text(),re.M):
        return False
    return ('dev rvtunnel' in read('ip','route','show','default') and
            'dev radminvpn0' in read('ip','route','get',target()[0]))

def game():
    if not protected():
        raise RuntimeError('Нет защищённого маршрута Radmin.')
    if sp.run(['pgrep','-x','dreamseeker.exe'],stdout=sp.DEVNULL).returncode==0:
        return
    host,port=target()
    proc=engine.begin(0,f'byond://{host}:{port}')
    sys.exit(proc.wait())

def limits():
    # Relative share only. Do not change global CPU clocks, nice or power policy.
    args=['-p','CPUWeight=200']
    if engine.load()['guard']:args+=['-p','MemoryMax=55%','-p','MemorySwapMax=12%']
    return args

def run_unit(name,wd,cmd):
    client=name.startswith(service)
    services.run(name,cmd,cwd=wd,log=wd/('client.log' if client else 'session.log'),
                properties=limits() if client else ())

def start(dry):
    engine.DATA.mkdir(parents=True,exist_ok=True)
    target()
    with (engine.DATA/'radmin.lock').open('w') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        check_proxy()
        if not alive(unit):
            if dry:
                print('SOCKS5 OK, Radmin idle, Wine match',engine.wine_ok())
                return
            notify('Запуск Radmin через SOCKS5…')
            run_unit(unit[:-8],rv,['/bin/bash',str(rv/'launch.sh')])
        for i in range(1 if dry else 90):
            ns=namespace()
            if ns and sp.run(ns+[engine.python(),__file__,'--route'],stderr=sp.DEVNULL).returncode==0:
                break
            if not alive(unit): raise RuntimeError('Radmin остановлен. Проверь прокси и повтори запуск.')
            if not dry: time.sleep(1)
        else:
            raise RuntimeError('Проверь, что Radmin подключён к Radmin. Маршрут пока недоступен.')
        running=sp.run(ns+['pgrep','-x','dreamseeker.exe'],stdout=sp.DEVNULL).returncode==0
        if dry:
            print('Proxy, namespace and Radmin route OK. Game running',running,'Wine match',engine.wine_ok())
            return
        if running:
            notify('Client is already open. Skipped duplicate login.')
            return
        notify('Opening Radmin through the BYOND launcher…')
        run_unit(service+'-'+str(os.getpid()),engine.DATA,ns+[engine.python(),__file__,'--game'])
        for _ in range(55):
            if sp.run(ns+['pgrep','-x','dreamseeker.exe'],stdout=sp.DEVNULL).returncode==0: return
            time.sleep(1)
        notify('Check the BYOND login window and the Radmin connection. There will be no retry.')

if __name__=='__main__':
    if sys.argv[1:]==['--game']:
        try: game()
        except (RuntimeError,OSError,sp.SubprocessError) as error:
            print(i18n.english(str(error)),file=sys.stderr)
            sys.exit(1)
    elif sys.argv[1:]==['--route']: sys.exit(0 if protected() else 1)
    elif sys.argv[1:] in ([],['--check']):
        try: start(bool(sys.argv[1:]))
        except (RuntimeError,OSError,sp.SubprocessError) as e:
            if len(sys.argv)>1: print(i18n.english(str(e)),file=sys.stderr)
            else: sp.run([engine.python(),str(base/'notice.py'),str(e)])
            sys.exit(1)
    else: sys.exit(2)
