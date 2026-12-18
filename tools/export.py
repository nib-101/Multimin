"""Copy an allowlisted commit tree without history, untracked files or local metadata."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def export(destination):
    revision = git('rev-parse','HEAD').decode().strip()
    if git('diff','--name-only',revision):
        raise SystemExit('Commit or set aside tracked changes before exporting.')
    allowed = set(git('show',revision+':tools/release-files.txt').decode().splitlines())
    files = {}
    for entry in git('ls-tree','-rz',revision).split(b'\0'):
        if not entry:
            continue
        metadata, raw = entry.split(b'\t',1)
        name = raw.decode()
        mode,kind,oid = metadata.split()
        if kind!=b'blob' or mode not in (b'100644',b'100755') or Path(name).is_absolute() or '..' in Path(name).parts:
            raise SystemExit('Unexpected file type or path')
        files[name] = (oid.decode(),mode)
    if set(files)!=allowed:
        raise SystemExit('Review release file list differences: '+repr(sorted(set(files)^allowed)))
    destination.mkdir(mode=0o700)
    for name,(oid,mode) in files.items():
        target = destination/name
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as output:
            output.write(git('cat-file','blob',oid))
        target.chmod(int(mode,8)&0o777)
    print(revision,len(files),'files')


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('Usage: python3 tools/export.py NEW_DIRECTORY')
    export(Path(sys.argv[1]))
