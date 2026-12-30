"""Start BYOND with the selected route, or reuse a matching session."""
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import time
from contextlib import nullcontext
import relay

os.umask(0o077)
base = Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent))
import connection
import engine
import i18n
runtime = connection.runtime()
runtime.mkdir(mode=0o700, exist_ok=True)

def fail(reason):
    reason=i18n.english(reason)
    print(reason,file=sys.stderr,flush=True)
    sp.run([engine.python(),str(base.parent/'notice.py'),reason])
    raise SystemExit(1)

def start():
    import engine, native_session, wineenv
    url = sys.argv[1] if len(sys.argv)>1 else ''
    if len(sys.argv)>2 or len(url)>4096 or (url and not url.lower().startswith('byond://')):
        fail('Only byond:// links are allowed.')
    conf=engine.load()
    endpoint=connection.route('game')
    direct=endpoint==connection.DIRECT
    if os.environ.get('BYONIX_EXPECTED_SOCKS', endpoint.key)!=endpoint.key:
        fail('Network mode changed during startup. Start again.')
    proxy=None if direct else connection.probe(endpoint)
    upstream=runtime/'upstream'
    binary=None if direct else connection.binary()
    tunnel_config=runtime/'tunnel.json'
    control = runtime / 'open.sock'
    view = 'chromium' if conf['native_online'] else 'webview2'
    stamp = runtime / 'view'
    renderer = conf['renderer']
    driver = runtime / 'renderer'
    wine_version = conf.get('wine_version','byonix')
    wine_file = runtime / 'wine'
    web_engine = wineenv.effective_browser(conf)
    web_file = runtime / 'web'
    with (runtime / 'session.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not connection.matches(upstream,endpoint):
                fail(connection.SWITCH)
            if engine.online_view()!=view:
                fail(engine.SWITCH_VIEW)
            if engine.online_driver()!=renderer:
                fail(engine.SWITCH_DRIVER)
            if engine.online_wine() not in ('',wine_version):
                fail(engine.SWITCH_WINE)
            if engine.online_web() not in ('',web_engine):
                fail(engine.SWITCH_WEB)
            with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as client:
                for _ in range(25):
                    try:
                        client.sendto(b'+'+url.encode(),str(control))
                        return
                    except (FileNotFoundError, ConnectionRefusedError):
                        time.sleep(.2)
            fail('The previous BYOND session is still starting or exiting. Try again in a few seconds.')
        control.unlink(missing_ok=True)
        if view=="chromium":native_session.recover_spool(1)
        with (base / 'network.log').open('w') as log, (native_session.online_dir() if view=='chromium' else nullcontext()):
            try:
                upstream.write_text(endpoint.key)
                driver.write_text(renderer)
                wine_file.write_text(wine_version)
                web_file.write_text(web_engine)
                stamp.write_text(view)
                env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy')}
                for key in ('BYONIX_DIRECT_NETNS','BYONIX_SING_BOX','BYONIX_RELAY_PORT','BYONIX_TUNNEL_CONFIG'):
                    env.pop(key,None)
                env['BYONIX_EXPECTED_SOCKS']=endpoint.key
                env['BYONIX_ONLINE_VIEW']=view
                env['BYONIX_SESSION_RENDERER']=renderer
                env['BYONIX_SESSION_WEB']=web_engine
                if not direct and (endpoint.username or endpoint.password or conf.get('proxy_debug')):
                    config=connection.tunnel_config(endpoint,bool(conf.get('proxy_debug')))
                    fd=os.open(str(tunnel_config),os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
                    with os.fdopen(fd,'w',encoding='utf-8') as handle:
                        json.dump(config,handle,ensure_ascii=False)
                    env['BYONIX_TUNNEL_CONFIG']=str(tunnel_config)
                cmd=[engine.python(),str(base/'client.py'),str(control),url]
                if direct:
                    env['BYONIX_DIRECT_NETNS']=connection.netns()
                    status=sp.run(['unshare','--map-current-user','--mount','--keep-caps',
                                   '--pid','--fork','--kill-child','--mount-proc','/bin/bash',
                                   str(base/'direct.sh'),*cmd],env=env,stdout=log,stderr=log).returncode
                else:
                    env['BYONIX_SING_BOX']=binary
                    status=relay.run(proxy,cmd,env,log)
            finally:
                upstream.unlink(missing_ok=True)
                tunnel_config.unlink(missing_ok=True)
                stamp.unlink(missing_ok=True)
                driver.unlink(missing_ok=True)
                wine_file.unlink(missing_ok=True)
                web_file.unlink(missing_ok=True)
                control.unlink(missing_ok=True)
            # All processes in this game's private PID namespace have exited.
            sys.path.insert(0,str(base.parent))
            import bundle
            try:bundle.release_if_idle()
            except (OSError,sp.SubprocessError):pass
            if status:
                fail('Could not start the BYOND session. Log: '+str(base / 'network.log'))

try:
    start()
except (OSError,sp.SubprocessError,RuntimeError) as error:
    fail('BYOND launch error. '+i18n.english(str(error)))
