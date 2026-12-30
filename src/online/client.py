"""Start Wine only after checking the route selected for this session."""
from pathlib import Path
import os
import socket
import subprocess as sp
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import connection
if not connection.direct_child():
    if set(n for _,n in socket.if_nameindex()) != {'lo','ss13tun'}:
        raise SystemExit('Unexpected network interfaces.')
    if 'dev ss13tun' not in sp.check_output(['ip','route','show','default'],text=True):
        raise SystemExit('Missing proxy route.')
    with socket.create_connection(('127.0.0.1',int(os.environ['BYONIX_RELAY_PORT'])),timeout=4) as check:
        check.sendall(b'\x05\x01\x00')
        if check.recv(2,socket.MSG_WAITALL)!=b'\x05\x00':
            raise SystemExit('No proxy.')
import engine, idle, time, atexit
panels=None
if os.environ.get('BYONIX_ONLINE_VIEW')=='chromium':
    import native_session
    panels=native_session.OnlinePanels()
    atexit.register(panels.close)
def launch(url):
    safe=engine.address(url)
    return engine.begin(1,safe)

with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as control:
    control.bind(sys.argv[1])
    control.settimeout(3)
    app=launch(sys.argv[2])
    waiter=None
    children=[]
    check_at=time.monotonic()+30
    while True:
        if panels:
            control.settimeout(panels.tick())
        if app.poll() is not None:
            if waiter is None:
                check_at=time.monotonic()+30
                conf=engine.load()
                bins=engine.wine_bins(conf)
                waiter=sp.Popen([str(bins['server']),'-w'],env=engine.env_for(1,conf))
            if waiter.poll() is not None:
                raise SystemExit(app.returncode)
        try:
            data=control.recv(16390)
        except socket.timeout:
            if waiter is not None and time.monotonic()>=check_at:
                check_at=time.monotonic()+30
                if idle.finish(engine):
                    break
            continue
        if data==b'+' or data.lower().startswith(b'+byond://'):
            check_at=time.monotonic()+30
            children=[c for c in children if c.poll() is None]
            try:children.append(launch(data[1:].decode()))
            except (ValueError,RuntimeError):continue
