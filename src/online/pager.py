"""Run the standalone BYOND window through a private network namespace."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys

base = Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent))
import connection
import i18n
import engine
import relay


def fail(reason):
    reason=i18n.english(reason)
    print(reason,file=sys.stderr,flush=True)
    raise SystemExit(1)


def start():
    endpoint=connection.route('byond')
    if endpoint==connection.DIRECT:
        fail('BYOND proxy is disabled.')
    if os.environ.get('BYONIX_EXPECTED_SOCKS',endpoint.key)!=endpoint.key:
        fail('Network mode changed during startup. Start again.')
    proxy=connection.probe(endpoint)
    binary=connection.binary()
    conf=engine.load()
    runtime=connection.runtime()
    runtime.mkdir(mode=0o700,exist_ok=True)
    config_path=runtime/'pager-tunnel.json'
    fd=os.open(str(config_path),os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as handle:
        json.dump(connection.tunnel_config(endpoint,bool(conf.get('proxy_debug'))),handle,ensure_ascii=False)
    env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy')}
    for key in ('BYONIX_DIRECT_NETNS','BYONIX_SING_BOX','BYONIX_RELAY_PORT','BYONIX_TUNNEL_CONFIG'):
        env.pop(key,None)
    env['BYONIX_EXPECTED_SOCKS']=endpoint.key
    env['BYONIX_SING_BOX']=binary
    env['BYONIX_TUNNEL_CONFIG']=str(config_path)
    env['BYONIX_BYOND_INSIDE']='1'
    cmd=[engine.python(),'-B',str(base.parent/'launch.py'),'pager-inside','1']
    log_path=base/'pager-network.log'
    try:
        with log_path.open('w') as log:
            status=relay.run(proxy,cmd,env,log,script='pager.sh')
    finally:
        config_path.unlink(missing_ok=True)
    if status:
        fail('Could not open BYOND through the proxy. Log: '+str(log_path))


try:
    start()
except (OSError,sp.SubprocessError,RuntimeError) as error:
    fail('BYOND proxy error. '+i18n.english(str(error)))
