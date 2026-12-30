"""One loopback TCP relay from a private network namespace to the selected SOCKS5 server."""
import json
import os
import socket
import subprocess as sp
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PORTABLE=ROOT/'runtime/portable/bin/python3'
PYTHON=str(PORTABLE) if PORTABLE.is_file() else sys.executable

# Private IPC only. The Chromium guard also reserves this internal port.
# The selected upstream is separate and is never bound in the game namespace.
LOCAL_PORT=json.loads((HERE/'tunnel.json').read_text())['outbounds'][0]['server_port']

def private_listener(channel_fd):
    # Only the listening socket crosses the boundary. The game inherits no
    # host-side socket or control channel.
    if {n for _,n in socket.if_nameindex()}!={'lo'}:
        raise RuntimeError('Expected an isolated network namespace')
    sp.run(['ip','link','set','lo','up'],check=True)
    with socket.socket(fileno=channel_fd) as channel, socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        listener.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        listener.bind(('127.0.0.1',LOCAL_PORT))
        listener.listen(128)
        socket.send_fds(channel,[b'L'],[listener.fileno()])
        channel.settimeout(15)
        if channel.recv(1)!=b'R':raise RuntimeError('Proxy unavailable')

def forward(listener,proxy,log):
    fd=listener.fileno()
    return sp.Popen(['socat',f'ACCEPT-FD:{fd},fork',
                     proxy.target],
                     pass_fds=(fd,),stdout=log,stderr=log)

def run(proxy,cmd,env,log,script='inside.sh'):
    parent,child=socket.socketpair()
    with parent, child:
        private=sp.Popen(['unshare','--map-current-user','--net','--mount','--keep-caps',
                          '--pid','--fork','--kill-child','--mount-proc',PYTHON,
                          str(HERE/'relay.py'),str(child.fileno()),str(HERE/script),*cmd],
                         pass_fds=(child.fileno(),),env=env,stdout=log,stderr=log)
        child.close()
        relay=None
        try:
            parent.settimeout(20)
            msg,fds,_,_=socket.recv_fds(parent,1,1)
            if msg!=b'L' or len(fds)!=1:raise OSError('Could not create local SOCKS channel.')
            with socket.socket(fileno=fds[0]) as listener:
                if listener.getsockname()!=('127.0.0.1',LOCAL_PORT) or not listener.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN):
                    raise OSError('Invalid local proxy address.')
                relay=forward(listener,proxy,log)
            parent.sendall(b'R')
            parent.close()
            return private.wait()
        finally:
            for proc in (private,relay):
                if proc and proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(3)
                    except sp.TimeoutExpired:proc.kill();proc.wait()

if __name__=='__main__':
    private_listener(int(sys.argv[1]))
    script=sys.argv[2] if len(sys.argv)>2 else str(HERE/'inside.sh')
    os.environ['BYONIX_PYTHON']=PYTHON
    os.environ['BYONIX_RELAY_PORT']=str(LOCAL_PORT)
    os.execv('/bin/bash',['/bin/bash',script,*sys.argv[3:]])
