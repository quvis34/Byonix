"""Reproducible, allowlisted Byonix archive. No Wine profiles, caches, captures or logs."""
import argparse, gzip, hashlib, os, tarfile, tempfile
from pathlib import Path
import setup_byonix as s

ROOT=s.HERE
NAME='Byonix-'+s.e.VERSION

def tree_files(*, include_binaries):
    """Enumerate checkout files independently of the external Wine archive."""
    names=set(s.APP_FILES)
    names.update(('install.sh','assets/byonix.desktop','docs/BUILDING.md',
                  'runtime/setup_byonix.py','runtime/package.py','runtime/build-wine.sh',
                  'runtime/build-nosync.sh','runtime/build-dxvk.sh','runtime/build_appimage.py','runtime/build_appimage.sh',
                  'runtime/appimage_boot.py','runtime/appimage/AppRun',
                  'assets/byonix.appdata.xml','patches/dxvk-byonix.patch','tests/offline.sh'))
    names.update('src/native/'+name for name in (
        'desktop.c','panels.c','no_ntsync.c','chromium.cpp','adapter.cpp','adapter.def','interfaces.py','build.sh'))
    names.update('patches/wine/'+part+'.patch' for part in ('visible','dpi','monitor','ratio'))
    names.update('patches/map/'+part+'.patch' for part in ('render',*s.LIBS[1:]))
    names.update('runtime/map/'+part+'.sh' for part in s.LIBS)
    names.update('tests/'+file.name for file in (ROOT/'tests').glob('test_*.py'))
    if include_binaries:
        names.update('runtime/payload/'+part for part in ('d3d9.dll','libbyonix-nosync.so','wine.tar.gz','SHA256SUMS'))
        names.update('runtime/payload/map/'+part+'.so' for part in s.MAP_DRIVERS)
    for name in sorted(names):
        if not include_binaries and name.startswith('runtime/payload/'):continue
        yield name,ROOT/name

def files(source, *, binaries=True):
    yield from tree_files(include_binaries=binaries and source is None)
    if source:
        for name in ('wine-11.23.tar.xz','wine-11.23.tar.xz.sign','winekey.asc'):
            path=source/name
            if name.endswith('.xz'):s.verified(path,'b3eeee8837383b3eefb65e5b95851a2568d1dc54702cb100207dd0082b1a227f')
            yield 'vendor/wine/'+name,path

def audit(rel,path):
    # Fail the build on a local home directory, including in __FILE__ strings.
    if rel.endswith('.tar.xz'):return  # pinned upstream artifact
    def check(f):
        chunk=b''
        while part:=f.read(1024*1024):
            chunk=chunk[-32:]+part
            for directory in ('home','Users'):
                key='/'+directory+'/'
                if key.encode() in chunk or key.encode('utf-16le') in chunk:
                    raise RuntimeError('Private build path in '+rel)
    if rel=='runtime/payload/wine.tar.gz':
        with gzip.open(path) as f:check(f)
    else:
        with path.open('rb') as f:check(f)

def build(out, source, *, binaries=True):
    out.mkdir(parents=True,exist_ok=True)
    name=NAME+('-sources' if not binaries else '-linux-x86_64')+'.tar.gz'
    with tempfile.NamedTemporaryFile(dir=out,delete=False) as tmp:
        with gzip.GzipFile(filename='',fileobj=tmp,mode='wb',mtime=0,compresslevel=2) as gz,tarfile.open(fileobj=gz,mode='w|') as t:
            for rel,path in files(source, binaries=binaries):
                if not path.is_file() or path.is_symlink():raise RuntimeError('Missing regular file '+rel)
                audit(rel,path)
                info=tarfile.TarInfo(NAME+'/'+rel)
                info.mode=0o755 if rel.endswith('.sh') or rel=='runtime/payload/native/ByonixChromium' else 0o644
                info.size=path.stat().st_size
                with path.open('rb') as f:t.addfile(info,f)
    path=out/name
    os.replace(tmp.name,path)
    path.chmod(0o644)
    print(f'{s.digest(path)}  {name}',flush=True)

if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--out',type=Path,required=True)
    args.add_argument('--wine',type=Path,help='directory with upstream Wine source archive, signature and key')
    args=args.parse_args()
    build(args.out, None)
    build(args.out, args.wine, binaries=False)
