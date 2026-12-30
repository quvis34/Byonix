"""Run Byonix background processes through the configured service manager."""
import json, os, re, shlex, shutil, signal, subprocess as sp, sys, time
from pathlib import Path
import engine

BACKENDS=('auto','systemd','runit','openrc','none')
OPTIONS=[('auto','Авто'),('systemd','systemd'),('runit','runit'),('openrc','OpenRC'),('none','Без службы')]
_NAME=re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.@-]*')
_CHILDREN={}


def _reap(name):
    proc=_CHILDREN.get(name)
    if proc is not None and proc.poll() is not None:_CHILDREN.pop(name,None)


def _which(tool):
    path=shutil.which(tool)
    if path:return path
    for folder in ('/usr/local/sbin','/usr/sbin','/sbin','/usr/local/bin','/usr/bin','/bin'):
        candidate=Path(folder)/tool
        if os.access(candidate,os.X_OK):return str(candidate)
    return None


def available(kind):
    if kind=='systemd':
        if not _which('systemd-run') or not _which('systemctl'):return False
        try:
            return sp.run(['systemctl','--user','show-environment'],stdout=sp.DEVNULL,
                          stderr=sp.DEVNULL,timeout=3).returncode==0
        except (OSError,sp.SubprocessError):return False
    if kind=='runit':return bool(_which('runsv') and _which('sv'))
    if kind=='openrc':return bool(_which('supervise-daemon'))
    return kind=='none'


def requested(conf=None):
    value=(conf if conf is not None else engine.load()).get('init_system','auto')
    return value if value in BACKENDS else 'auto'


def backend(conf=None):
    value=requested(conf)
    if value=='none':return 'none'
    if value=='auto':
        for kind in ('systemd','runit','openrc'):
            if available(kind):return kind
        return 'none'
    return value if available(value) else 'none'


def _clean(name):
    name=str(name)
    if name.endswith('.service'):name=name[:-8]
    if not _NAME.fullmatch(name):raise ValueError('Недопустимое имя службы.')
    return name


def _root():
    root=engine.runtime_dir()/'byonix-services'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    return root


def _meta_path(name):return _root()/(name+'.json')


def _read_meta(name):
    try:
        data=json.loads(_meta_path(name).read_text())
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):return {}


def _write_meta(name,data):engine.atomic(_meta_path(name),json.dumps(data).encode())


def _clear_meta(name):
    try:_meta_path(name).unlink()
    except OSError:pass


def _prepare_log(log,truncate):
    if not log:return None
    path=Path(log)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if truncate:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        os.close(fd)
    return path


def _wrapped(name,cmd):
    return [_which('env') or 'env','BYONIX_SERVICE_NAME='+name,*[str(part) for part in cmd]]


def _pid_alive(pid):
    try:
        raw=Path(f'/proc/{int(pid)}/stat').read_text()
        fields=raw[raw.rfind(')')+2:].split()
        return fields[0] not in ('Z','X')
    except (OSError,ValueError,IndexError):return False


def _group_alive(pgid):
    try:pgid=int(pgid)
    except (TypeError,ValueError):return False
    if pgid<=1:return False
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            raw=(proc/'stat').read_text()
            fields=raw[raw.rfind(')')+2:].split()
            if fields[0] not in ('Z','X') and int(fields[2])==pgid:return True
        except (OSError,ValueError,IndexError):continue
    return False


def _marked_pids(name):
    needle=('BYONIX_SERVICE_NAME='+name).encode()
    pids=[]
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if needle in (proc/'environ').read_bytes().split(b'\0'):
                pids.append(int(proc.name))
        except (OSError,ValueError):continue
    return pids


def _terminate_group(pgid,timeout=3):
    try:pgid=int(pgid)
    except (TypeError,ValueError):return
    if pgid<=1:return
    try:os.killpg(pgid,signal.SIGTERM)
    except (ProcessLookupError,PermissionError):return
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not _group_alive(pgid):return
        time.sleep(.05)
    try:os.killpg(pgid,signal.SIGKILL)
    except (ProcessLookupError,PermissionError):pass


def _kill_marked(name):
    pids=[pid for pid in _marked_pids(name) if pid!=os.getpid()]
    for pid in pids:
        try:os.kill(pid,signal.SIGTERM)
        except (ProcessLookupError,PermissionError):pass
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        alive=[pid for pid in pids if _pid_alive(pid)]
        if not alive:return
        time.sleep(.05)
    for pid in pids:
        try:os.kill(pid,signal.SIGKILL)
        except (ProcessLookupError,PermissionError):pass


def _systemd_unit(name):return name+'.service'


def _run_systemd(name,cmd,cwd,log,properties,truncate,timeout=None):
    base=[_which('systemd-run'),'--user','--quiet','--collect','--unit='+name,
          '-p','ExitType=cgroup','-p','UMask=0077']
    if cwd:base+=['--working-directory='+str(cwd)]
    if log:
        base+=['-p','StandardOutput='+('truncate:' if truncate else 'append:')+str(log),
               '-p','StandardError=inherit']
    base+=_wrapped(name,cmd)
    extra=list(properties or ())
    try:
        sp.run([*base[:4],*extra,*base[4:]],check=True,timeout=timeout)
    except sp.CalledProcessError:
        if not extra:raise
        print('Warning: systemd rejected resource limits; retrying without them.',file=sys.stderr,flush=True)
        sp.run(base,check=True,timeout=timeout)
    _write_meta(name,{'backend':'systemd'})


def _run_runit(name,cmd,cwd,log):
    root=_root()/'runit'/name
    old=_read_meta(name)
    if old.get('backend')=='runit' and old.get('supervisor'):
        _terminate_group(old['supervisor'],timeout=1)
    if root.exists():shutil.rmtree(root,ignore_errors=True)
    root.mkdir(parents=True,mode=0o700)
    redirect=(' >>'+shlex.quote(str(log))+' 2>&1') if log else ' >/dev/null 2>&1'
    lines=['#!/bin/sh','umask 077']
    if cwd:lines.append('cd '+shlex.quote(str(cwd))+' || exit 1')
    lines.append('exec '+shlex.join(_wrapped(name,cmd))+redirect)
    run=root/'run'
    run.write_text('\n'.join(lines)+'\n')
    run.chmod(0o700)
    finish=root/'finish'
    finish.write_text('#!/bin/sh\ntouch down\n')
    finish.chmod(0o700)
    proc=sp.Popen([_which('runsv'),str(root)],stdin=sp.DEVNULL,stdout=sp.DEVNULL,
                  stderr=sp.DEVNULL,start_new_session=True)
    _CHILDREN[name]=proc
    _write_meta(name,{'backend':'runit','supervisor':proc.pid})


def _run_openrc(name,cmd,cwd,log,timeout=None):
    root=_root()/'openrc'
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    pidfile=root/(name+'.pid')
    if pidfile.exists():
        try:old=int(pidfile.read_text().strip())
        except (OSError,ValueError):old=0
        if not old or not _pid_alive(old):pidfile.unlink(missing_ok=True)
    args=[_which('supervise-daemon'),'-s','-p',str(pidfile)]
    if cwd:args+=['-d',str(cwd)]
    if log:args+=['-1',str(log),'-2',str(log)]
    args+=['--',*_wrapped(name,cmd)]
    sp.run(args,check=True,timeout=timeout)
    _write_meta(name,{'backend':'openrc','pidfile':str(pidfile)})


def _run_none(name,cmd,cwd,log,truncate):
    if log:
        out=log.open('ab' if not truncate else 'wb')
    else:
        out=sp.DEVNULL
    try:
        proc=sp.Popen(_wrapped(name,cmd),cwd=str(cwd) if cwd else None,stdin=sp.DEVNULL,
                      stdout=out,stderr=sp.STDOUT if log else sp.DEVNULL,
                      start_new_session=True,umask=0o077)
    finally:
        if log:out.close()
    _CHILDREN[name]=proc
    _write_meta(name,{'backend':'none','pid':proc.pid})


def run(name,cmd,*,cwd=None,log=None,properties=(),truncate=True,timeout=None):
    name=_clean(name)
    _reap(name)
    log=_prepare_log(log,truncate)
    kind=backend()
    if kind=='systemd':_run_systemd(name,cmd,cwd,log,properties,truncate,timeout)
    elif kind=='runit':_run_runit(name,cmd,cwd,log)
    elif kind=='openrc':_run_openrc(name,cmd,cwd,log,timeout)
    else:_run_none(name,cmd,cwd,log,truncate)
    return kind


def _alive_systemd(name):
    tool=_which('systemctl')
    if not tool:return False
    try:
        return sp.run([tool,'--user','is-active','--quiet',_systemd_unit(name)],
                      stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=3).returncode==0
    except (OSError,sp.SubprocessError):return False


def _alive_runit(name):
    root=_root()/'runit'/name
    tool=_which('sv')
    if not root.is_dir() or not tool:return False
    try:
        result=sp.run([tool,'status',str(root)],capture_output=True,text=True,timeout=3)
    except (OSError,sp.SubprocessError):return False
    return any(line.startswith('run:') for line in result.stdout.splitlines())


def _alive_openrc(name,meta):
    pidfile=Path(meta.get('pidfile') or (_root()/'openrc'/(name+'.pid')))
    try:pid=int(pidfile.read_text().strip())
    except (OSError,ValueError):return False
    return _pid_alive(pid)


def _alive_none(name,meta):
    if meta.get('pid') and _group_alive(meta['pid']):return True
    return bool(_marked_pids(name))


def _alive_kind(kind,name,meta):
    if kind=='systemd':return _alive_systemd(name)
    if kind=='runit':return _alive_runit(name)
    if kind=='openrc':return _alive_openrc(name,meta)
    if kind=='none':return _alive_none(name,meta)
    return False


def alive(name):
    name=_clean(name)
    _reap(name)
    meta=_read_meta(name)
    candidates=[]
    if meta.get('backend') in BACKENDS:candidates.append(meta['backend'])
    current=backend()
    if current not in candidates:candidates.append(current)
    if 'systemd' not in candidates:
        candidates.append('systemd')
    for kind in candidates:
        if _alive_kind(kind,name,meta):return True
    return False


def owns(name,pid):
    name=_clean(name)
    try:lines=Path(f'/proc/{int(pid)}/cgroup').read_text().splitlines()
    except (OSError,ValueError):lines=[]
    if any(line.endswith('/'+_systemd_unit(name)) for line in lines):return True
    try:fields=(Path(f'/proc/{int(pid)}/environ').read_bytes().split(b'\0'))
    except (OSError,ValueError):fields=[]
    if ('BYONIX_SERVICE_NAME='+name).encode() in fields:return True
    meta=_read_meta(name)
    if meta.get('backend') in ('runit','none'):
        try:
            raw=Path(f'/proc/{int(pid)}/stat').read_text()
            stat=raw[raw.rfind(')')+2:].split()
            pgrp=int(stat[2])
            for key in ('supervisor','pid'):
                if meta.get(key) and int(meta[key])==pgrp:return True
        except (OSError,ValueError,IndexError):pass
    return False


def stop(name):
    name=_clean(name)
    _reap(name)
    meta=_read_meta(name)
    kinds=[]
    if meta.get('backend') in BACKENDS:kinds.append(meta['backend'])
    if _alive_systemd(name) and 'systemd' not in kinds:kinds.append('systemd')
    current=backend()
    if current not in kinds:kinds.append(current)
    for kind in kinds:
        if kind=='systemd':
            tool=_which('systemctl')
            if tool:
                try:sp.run([tool,'--user','stop',_systemd_unit(name)],stdout=sp.DEVNULL,
                           stderr=sp.DEVNULL,timeout=12,check=False)
                except (OSError,sp.SubprocessError):pass
        elif kind=='runit':
            root=_root()/'runit'/name
            tool=_which('sv')
            if tool and root.is_dir():
                try:sp.run([tool,'-w','5','down',str(root)],stdout=sp.DEVNULL,
                           stderr=sp.DEVNULL,timeout=8,check=False)
                except (OSError,sp.SubprocessError):pass
            if meta.get('backend')=='runit' and meta.get('supervisor'):
                _terminate_group(meta['supervisor'])
            proc=_CHILDREN.pop(name,None)
            if proc is not None:
                try:proc.wait(timeout=2)
                except sp.TimeoutExpired:pass
            if root.exists():shutil.rmtree(root,ignore_errors=True)
        elif kind=='openrc':
            pidfile=Path(meta.get('pidfile') or (_root()/'openrc'/(name+'.pid')))
            tool=_which('supervise-daemon')
            if tool:
                try:sp.run([tool,'-S','-p',str(pidfile)],stdout=sp.DEVNULL,
                           stderr=sp.DEVNULL,timeout=12,check=False)
                except (OSError,sp.SubprocessError):pass
            try:pid=int(pidfile.read_text().strip())
            except (OSError,ValueError):pid=0
            if pid and _pid_alive(pid):
                _terminate_group(pid,timeout=2)
                if _pid_alive(pid):
                    try:os.kill(pid,signal.SIGKILL)
                    except (ProcessLookupError,PermissionError):pass
            pidfile.unlink(missing_ok=True)
        elif kind=='none':
            pid=meta.get('pid')
            if pid:_terminate_group(pid)
    _kill_marked(name)
    proc=_CHILDREN.pop(name,None)
    if proc is not None:
        try:proc.wait(timeout=2)
        except sp.TimeoutExpired:pass
    _clear_meta(name)


def active_names(prefixes=()):
    prefixes=tuple(str(prefix).removesuffix('.service') for prefix in prefixes)
    names=set()
    root=_root()
    if root.is_dir():
        for path in root.glob('*.json'):
            name=path.stem
            if (not prefixes or name.startswith(prefixes)) and alive(name):names.add(name)
    if available('systemd') and prefixes:
        tool=_which('systemctl')
        try:
            out=sp.check_output([tool,'--user','list-units','--plain','--no-legend',
                                 '--state=active,activating',*[prefix+'*' for prefix in prefixes]],
                                text=True,stderr=sp.DEVNULL,timeout=5)
            for line in out.splitlines():
                fields=line.split()
                if fields:names.add(fields[0].removesuffix('.service'))
        except (OSError,sp.SubprocessError):pass
    return sorted(names)


def external_state(unit):
    kind=backend()
    tool=_which('systemctl') if kind=='systemd' else None
    if tool:
        try:
            return sp.check_output([tool,'--user','show','-p','ActiveState','--value',
                                    str(unit)],text=True,timeout=4).strip()
        except (OSError,sp.SubprocessError):return ''
    if kind=='runit':
        return 'active' if external(unit,'is-active') else 'inactive'
    if kind=='openrc':
        return 'active' if external(unit,'is-active') else 'inactive'
    return ''


def external(unit,action):
    name=str(unit)
    kind=backend()
    if kind=='systemd':
        tool=_which('systemctl')
        if not tool:return False
        try:return sp.run([tool,'--user',action,name],stdout=sp.DEVNULL).returncode==0
        except (OSError,sp.SubprocessError):return False
    if kind=='runit':
        tool=_which('sv')
        if not tool:return False
        service=name.removesuffix('.service')
        try:
            if action=='is-active':
                result=sp.run([tool,'status',service],capture_output=True,text=True,timeout=5)
                return any(line.startswith('run:') for line in result.stdout.splitlines())
            if action=='start':return sp.run([tool,'start',service],stdout=sp.DEVNULL).returncode==0
            if action=='stop':return sp.run([tool,'down',service],stdout=sp.DEVNULL).returncode==0
            if action=='restart':return sp.run([tool,'restart',service],stdout=sp.DEVNULL).returncode==0
        except (OSError,sp.SubprocessError):return False
        return False
    if kind=='openrc':
        tool=_which('rc-service')
        if not tool:return False
        service=name.removesuffix('.service')
        action='status' if action=='is-active' else action
        if action not in ('status','start','stop','restart'):return False
        try:return sp.run([tool,service,action],stdout=sp.DEVNULL).returncode==0
        except (OSError,sp.SubprocessError):return False
    return False
