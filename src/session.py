"""Read-only Linux session telemetry. No game hooks and no remote probes."""
from pathlib import Path
import os, shutil
import re
import subprocess as sp
import time

FRAME = re.compile(rb'Byonix (?:map|shm) (\d+)x(\d+) in (\d+)ms: copy=(\d+) gdi=(\d+) hidden=(\d+)')
TRANSFER = re.compile(rb'Byonix transfer us=(\d+) full=(\d+) waits=(\d+) worker=([01]) buffers=([12])')
CACHE = re.compile(rb'Byonix cache uploaded=(\d+) pixels=(\d+)')


def dxvk_sample(line):
    """Intervals between map Presents, inclusive CPU times in microseconds."""
    if len(line)>1600 or not line.startswith(b'Byonix dxvk ') or b' frames=' not in line:
        return None
    try:
        fields=dict(x.split('=',1) for x in line.decode('ascii').split()[2:])
        w,h=map(int,fields['map'].split('x'))
        ms,frames,avg,p95,direct,compose=(int(fields[key]) for key in
                                       ('ms','frames','avg','p95','direct','compose'))
        calls,total,_=map(int,fields['present'].split('/'))
        gpu=int(fields['gpu'].split('/')[1])
        dc=int(fields['dc'].split('/')[0])
        queue=int(fields['latency'].split('/')[1])
    except (ValueError, KeyError, IndexError):
        return None
    if (not (480<=w<=32768 and 320<=h<=32768 and 2000<=ms<=3000 and
             1<=frames<=20000 and 0<calls and 0<avg<=1000000 and 0<p95<=1000000)
            or min(total,gpu,dc,direct,compose,queue)<0 or max(gpu,total,queue)>ms*1000):
        return {}
    backend = ('Vulkan + GDI' if dc and direct+compose else 'Vulkan' if direct else
               'DXVK Blit' if compose else 'GDI' if dc else 'DXVK')
    result=dict(fps=round(1e6/avg,1), size=f'{w} × {h}', backend=backend,
                frame_ms=avg/1000, p95_ms=p95/1000,
                present_ms=round(total/calls/1000,3), gpu_ms=round(gpu/frames/1000,3),
                queue_ms=round(queue/frames/1000,3))
    if 'emptyDraws' in fields or 'emptyClears' in fields:
        try:
            draws, clears = int(fields['emptyDraws']), int(fields['emptyClears'])
        except (ValueError, KeyError):
            return {}
        if not (0 <= draws <= 0xffffffff and 0 <= clears <= 0xffffffff):
            return {}
        result.update(empty_draws=round(draws/frames, 1), empty_clears=round(clears/frames, 1))
    if 'p99' in fields:
        try:
            wake,ready,p99,longest,slow=(int(fields[k]) for k in ('wake','ready','p99','longest','slow'))
        except (ValueError, KeyError):
            return {}
        if not (0<=wake<=ready<=calls and p95<=p99<=longest<=1000000 and 0<=slow<=frames):
            return {}
        result.update(p99_ms=p99/1000,peak_ms=longest/1000,slow=slow,wakes=wake)
    return result


# This is a local timing boundary. The first map copy after X11 input
# is not proof of server acknowledgement or visible character movement.
INPUT=re.compile(rb'Byonix input ts=(\d+) ms=(\d+) down=(\d+/\d+/\d+) up=(\d+/\d+/\d+) click=(\d+/\d+/\d+) release=(\d+/\d+/\d+) merged=(\d+)')

def input_sample(path):
    try:
        with path.open('rb') as f:
            f.seek(max(0, f.seek(0,2)-8192))
            lines=f.read(8192).split(b'\n')[:-1]
    except OSError:
        return {}
    for line in reversed(lines):
        if len(line)>320 or not (m:=INPUT.fullmatch(line)):continue
        stamp, ms, *data=m.groups()
        if not 0<=time.time()-int(stamp)<5 or not 2000<=int(ms)<=3000:return {}
        result={}
        for name,value in zip(('down_ms','up_ms','click_ms','release_ms'),data):
            count,total,peak=map(int,value.split(b'/'))
            if not (0<=count<=20000 and 0<=peak<=250000 and peak<=total<=count*peak):return {}
            if count:result[name]=round(total/count/1000,2)
        return result
    return {}


def frames(path):
    try:
        with path.open('rb') as f:
            age = time.time() - os.fstat(f.fileno()).st_mtime
            if age > 13:
                return {}
            size = f.seek(0, 2)
            f.seek(max(0, size - 16384))
            lines = f.read(16384).split(b'\n')[:-1]
    except OSError:
        return {}
    for line in reversed(lines):
        sample = dxvk_sample(line)
        if sample is not None:
            return sample if age <= 4 else {}
    for i in reversed(range(len(lines))):
        m = FRAME.fullmatch(lines[i])
        if not m:
            continue
        w, h, ms, copy, gdi, hidden = map(int, m.groups())
        if w < 480 or h < 320:
            continue
        if hidden or not 10000 <= ms <= 11000:
            return {}
        result = dict(fps=round((copy + gdi) * 1000 / ms, 1), size=f'{w} × {h}')
        if i and lines[i].startswith(b'Byonix shm') and (cache := CACHE.fullmatch(lines[i-1])):
            uploaded, total = map(int, cache.groups())
            if 0 <= uploaded <= total and total:
                result['reuse'] = round((total - uploaded) * 100 / total, 1)
            if i>=2 and (transfer := TRANSFER.fullmatch(lines[i-2])):
                us, full, waits, worker, buffers = map(int,transfer.groups())
                if full <= copy and waits <= copy and us <= ms*1000:
                    result.update(transfer_ms=us/1000, full=full, waits=waits, worker=bool(worker), buffers=buffers)
        return result
    return {}


def live_frames(mode, fallback):
    # Read the profile-specific log only for a session using the diagnostic DLL.
    import engine as e
    if mode in (1,2):
        renderer=e.online_driver() if mode==1 else e.load()['renderer']
        if renderer in e.SPECIAL:
            log=e.DATA/f'dxvk-{mode}.log'
            sample=frames(log)
            if sample:
                if renderer=='Vulkan':sample.update(input_sample(fallback))
                return sample
    return frames(fallback)


def isolated(proc):
    devices = {l.split(':')[0].strip() for l in (proc/'net/dev').read_text().splitlines() if ':' in l}
    routes = [l.split() for l in (proc/'net/route').read_text().splitlines()[1:]]
    return devices == {'lo', 'ss13tun'} and [r[0] for r in routes if len(r) > 1 and
                                              r[1] == '00000000'] == ['ss13tun']


def inspect(pid, mode):
    proc = Path('/proc', str(pid))
    result = {}
    try:
        if mode == 1:
            result['tunnel'] = isolated(proc)
        status = (proc/'status').read_text()
        if m := re.search(r'^VmRSS:\s+(\d+)', status, re.M):
            result['rss'] = round(int(m[1]) / 1024)
        maps = (proc/'maps').read_bytes().lower()
        if b'/winevulkan.so' in maps and b'/d3d9.dll' in maps:
            result['graphics'] = 'D3D9 / Vulkan'
        elif b'/wined3d.dll' in maps:
            result['graphics'] = 'WineD3D'
    except (OSError, UnicodeError):
        pass
    return result


def game_window(pid):
    # Wine advertises the PID *inside* the game's PID namespace to X11.
    status = Path('/proc', str(pid), 'status').read_text()
    local = next(line.split()[-1] for line in status.splitlines() if line.startswith('NSpid:'))
    raw = sp.check_output(['wmctrl', '-lxGp'], timeout=2).decode(errors='replace')
    windows = []
    for line in raw.splitlines():
        cols = line.split(None, 9)
        if len(cols) >= 8 and cols[2] in {local, str(pid)} and cols[7].lower().endswith('.dreamseeker.exe'):
            windows.append((int(cols[5]) * int(cols[6]), cols[0]))
    return max(windows)[1] if windows else None


def focus(mode):
    import engine
    try:
        pid = engine.running(mode)
        window = game_window(pid) if pid else None
        return bool(window and sp.run(['wmctrl', '-ia', window], timeout=2).returncode == 0)
    except (OSError, ValueError, StopIteration, sp.SubprocessError):
        return False


def pager_windows(mode=1):
    import engine
    prefix=b'WINEPREFIX='+os.fsencode(engine.profile(mode))
    pids=set()
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid!=os.getuid():
                continue
            if prefix not in (proc/'environ').read_bytes().split(b'\0'):
                continue
            pids.add(int(proc.name))
        except (OSError, ValueError):
            pass
    try:
        raw=sp.check_output(['wmctrl','-lxGp'],timeout=2).decode(errors='replace')
    except (OSError,sp.SubprocessError):
        return []
    windows=[]
    for line in raw.splitlines():
        cols=line.split(None,9)
        if len(cols)>=8 and cols[7].lower().endswith('.byond.exe'):
            try:
                pid=int(cols[2])
            except ValueError:
                continue
            if pid in pids:
                windows.append(cols[0])
    return windows


def hide_pager(mode=1):
    hidden=False
    for window in pager_windows(mode):
        try:
            hidden = sp.run(['wmctrl','-ir',window,'-b','add,hidden'],timeout=2).returncode==0 or hidden
        except (OSError,sp.SubprocessError):
            pass
        if shutil.which('xdotool'):
            try:
                sp.run(['xdotool','windowminimize',str(int(window,16))],
                       stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=2)
            except (OSError,sp.SubprocessError,ValueError):
                pass
    return hidden


def show_pager(mode=1):
    shown=False
    for window in pager_windows(mode):
        try:
            sp.run(['wmctrl','-ir',window,'-b','remove,hidden'],timeout=2)
            if sp.run(['wmctrl','-ia',window],timeout=2).returncode==0:
                shown=True
        except (OSError,sp.SubprocessError):
            pass
        if shutil.which('xdotool'):
            try:
                ident=str(int(window,16))
                sp.run(['xdotool','windowmap',ident],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=2)
                sp.run(['xdotool','windowraise',ident],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=2)
                if sp.run(['xdotool','windowactivate',ident],stdout=sp.DEVNULL,
                          stderr=sp.DEVNULL,timeout=2).returncode==0:
                    shown=True
            except (OSError,sp.SubprocessError,ValueError):
                pass
    return shown
