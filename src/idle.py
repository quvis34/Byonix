"""Release a private online namespace left behind by the idle Edge updater."""
from pathlib import Path
import subprocess as sp
import os

SERVICES={'bash','socat','sing-box','services.exe','winedevice.exe','svchost.exe','plugplay.exe','rpcss.exe',
          'lsass.exe','explorer.exe','byonix-panels.exe','wineserver','conhost.exe'}

def idle_updater(prefix,proc=Path('/proc')):
    updater=False
    token=b'WINEPREFIX='+os.fsencode(prefix)
    for path in proc.glob('[0-9]*'):
        try:
            if path.stat().st_uid!=os.getuid():continue
            name=(path/'comm').read_text().strip().lower()
            if name in SERVICES:continue
            if token not in (path/'environ').read_bytes().split(b'\0'):continue
            args=(path/'cmdline').read_bytes().lower().rstrip(b'\0').split(b'\0')
            if name=='microsoftedgeup' and args[0].endswith(b'\\microsoft\\edgeupdate\\microsoftedgeupdate.exe') and args[1:]==[b'/c']:
                updater=True
            else:return False
        except (FileNotFoundError,ProcessLookupError):continue
        except (OSError,UnicodeError):return False
    return updater

def finish(engine):
    # Only called in the dedicated online PID namespace once the pager has exited.
    if not idle_updater(engine.profile(1)):return False
    try:
        conf=engine.load()
        wine=engine.wine_bins(conf)['wine']
        closing=sp.run([str(wine),'wineboot.exe','-e','-s'],
                       env=engine.env_for(1,conf),timeout=10)
        return closing.returncode==0 and idle_updater(engine.profile(1))
    except (OSError,sp.SubprocessError):return False
