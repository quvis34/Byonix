"""Start the local Space Station 13 world and open Dream Seeker when ready."""
import fcntl,engine
import os
from pathlib import Path
import subprocess as sp
import time
import service as services

os.umask(0o077)
root = engine.BYOND
log = root / 'ss13-local.log'
prefix = engine.profile()
folder = prefix / 'drive_c/Program Files (x86)/BYOND/bin'
unit = engine.LOCAL_UNIT
title = 'SS13: local server'

def fail(message):
    sp.run(['zenity', '--error', '--title=' + title, '--width=420', '--text=' + message])
    raise SystemExit(1)

def service(action):
    return services.external(unit, action)

def cancel():
    sp.run(['notify-send', 'SS13', 'Station startup canceled. Wait for the server to stop.'])
    if service('stop'):
        sp.run(['notify-send', 'SS13', 'Local server stopped.'])

def connected():
    sockets = sp.check_output(['ss','-Htnp','state','established',f'( dport = :{engine.LOCAL_PORT} )'], text=True)
    return any(f'127.0.0.1:{engine.LOCAL_PORT}' in row and 'dreamseeker.exe' in row for row in sockets.splitlines())

def main():
    with (root / '.ss13-launch.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sp.run(['notify-send', 'SS13', 'The station is already starting.'])
            return
        if not (folder / 'dreamseeker.exe').is_file():
            fail('Dream Seeker client not found in ' + str(folder))
        if not unit:
            if engine.load()['native_local']:
                import native_session
                native_session.start()
            else:
                engine.begin(2,engine.LOCAL_URL).wait()
            return
        kind = services.backend()
        if kind == 'none':
            fail('Enable a systemd, runit or OpenRC user service for the local station.')
        started = not service('is-active')
        if kind == 'systemd' and services.external_state(unit) == 'deactivating':
            sp.run(['notify-send', 'SS13', 'The station is stopping. Start it again after it stops.'])
            return
        if started and not service('start'):
            fail('Could not start the local station. Check ' + str(log))
        native=engine.load()['native_local']
        if native and engine.running(2,True):
            fail('Close the local client first and wait for Wine to exit.')
        if connected():
            sp.run(['notify-send', 'SS13', 'The station is already open in Dream Seeker.'])
            return
        progress = sp.Popen(['zenity','--progress','--pulsate','--auto-close',
            '--width=420','--title=' + title, '--text=Loading station… This usually takes 2–4 minutes.',
            '--cancel-label=Cancel'], stdin=sp.PIPE, text=True)
        begin = time.monotonic()
        error = None
        try:
            while True:
                if progress.poll() is not None:
                    if started:
                        cancel()
                    return
                elapsed = int(time.monotonic() - begin)
                if not service('is-active'):
                    error = 'Station stopped. Startup log: ' + str(log)
                    break
                data = log.read_bytes() if log.exists() else b''
                if b'Initializations complete' in data:
                    break
                if elapsed >= 600:
                    if started:
                        service('stop')
                    error = 'Station did not load within 10 minutes. Log: ' + str(log)
                    break
                stage = 'Loading map'
                for marker, label in [(b'Initialized Mapping ', 'Preparing objects'),
                                      (b'Initialized Atoms ', 'Preparing resources'),
                                      (b'Initialized Map Previews ', 'Lighting and atmosphere')]:
                    if marker in data:
                        stage = label
                try:
                    print(f'# {stage}…  {elapsed//60}:{elapsed%60:02d}\n', file=progress.stdin, flush=True)
                except BrokenPipeError:
                    if started:
                        cancel()
                    return
                time.sleep(1)
        finally:
            progress.communicate()
        if error:
            fail(error)
        if not service('is-active') or connected():
            return
        sp.run(['notify-send', '-t', '5000', 'SS13', 'Station ready. Opening Dream Seeker…'])
        if native:
            import native_session
            native_session.start()
            return
        with (root / 'ss13-client.log').open('w') as out:
            client=engine.begin(2,engine.LOCAL_URL)
            for _ in range(90):
                if connected() or not service('is-active'):
                    return
                if client.poll() not in (0, None):
                    fail('Could not open Dream Seeker. Log: ' + str(out.name))
                time.sleep(1)
            fail('Dream Seeker did not connect within 90 seconds. Log: ' + str(out.name))

if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, sp.SubprocessError) as exc:
        fail(str(exc))
