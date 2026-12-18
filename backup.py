"""Offline Multimin backup helper. Run in a network-disabled container only."""
import base64
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import time

from cryptography.fernet import Fernet, InvalidToken
from private_store import Admin, private_directory, validate_key, write_private

FORMAT = 'multimin-backup-v1'
MAX_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE = 96 * 1024 * 1024
DATA = ('state.json', 'notifications.json', 'access.json')
CREDENTIALS = ('key', 'admin.hash')
BUSY = {'Checking', 'Renewing', 'Installing', 'Rebooting'}


class BackupError(ValueError):
    """A fixed diagnostic safe for display to the operator."""


def require(condition, message):
    if not condition:
        raise BackupError(message)


def read_file(path, remaining):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1, 'Expected a regular file')
        raw = f.read(remaining+1)
        require(len(raw)<=remaining, 'Backup input too large')
        return raw


def collect(data, credentials, certs):
    files = {}
    remaining = MAX_BYTES
    for folder, names in ((data,DATA),(credentials,CREDENTIALS),
                          (certs,sorted(p.name for p in certs.iterdir() if p.name.endswith('.crt')))):
        for name in names:
            try:
                raw = read_file(folder/name,remaining)
            except FileNotFoundError:
                if folder==data:
                    continue
                raise
            remaining -= len(raw)
            files[name] = raw.decode('utf-8')
    return files


def validate(files):
    require(isinstance(files,dict) and all(isinstance(v,str) for v in files.values()),'Bad contents')
    require(sum(len(v.encode()) for v in files.values())<=MAX_BYTES,'Oversized backup')
    require(all(k in files for k in CREDENTIALS),'Missing credentials')
    ca_count = 0
    for name,value in files.items():
        if name in DATA+CREDENTIALS:
            continue
        require(re.fullmatch(r'[A-Za-z0-9_.-]+\.crt',name) and not name.startswith('.'),
                'Invalid CA filename')
        require('PRIVATE KEY' not in value,'Private key in CA file')
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=value)
        ca_count += 1
    Admin(files['admin.hash'].strip())
    cipher = Fernet(files['key'].strip().encode())
    hosts,events = json.loads(files.get('state.json','[{},[]]'))
    prefs = json.loads(files.get('notifications.json','{}'))
    require(isinstance(hosts,dict) and isinstance(events,list) and isinstance(prefs,dict),'Bad data')
    require(all(h['status'] not in BUSY for h in hosts.values()),'Wait for jobs to finish')
    require(not any(isinstance(e,dict) and e.get('outcome')=='Running' for e in events),
            'Wait for jobs to finish')
    validate_key(cipher,hosts,prefs)
    factor = None
    if 'access.json' in files:
        blob = json.loads(files['access.json'])
        factor = json.loads(cipher.decrypt(blob['encrypted'].encode()))
        require(factor is None or (factor['secret'] and isinstance(factor['recovery'],list)
                and isinstance(factor['last'],int)), 'Invalid second factor')
    return dict(servers=len(hosts),events=len(events),pins=sum(bool(h.get('pin')) for h in hosts.values()),
                two_factor=factor is not None,ca_certificates=ca_count,
                notification_settings='notifications.json' in files)


def create(key, data, credentials, certs):
    files = collect(data,credentials,certs)
    archive = encrypt(key,files)
    require(collect(data,credentials,certs)==files,'Source changed during backup')
    return archive


def encrypt(key,files):
    validate(files)
    require(base64.urlsafe_b64decode(key)!=base64.urlsafe_b64decode(files['key'].strip()),
            'Use an independent backup key')
    payload = json.dumps(dict(format=FORMAT,created=int(time.time()),files=files),
                         ensure_ascii=False).encode()
    archive = Fernet(key).encrypt(payload)
    require(len(archive)<=MAX_ARCHIVE,'Archive too large')
    return archive


def unpack(key, archive):
    require(0<len(archive)<=MAX_ARCHIVE,'Invalid archive size')
    # Strict encoding also rejects trailing junk ignored by tolerant base64 readers.
    require(base64.urlsafe_b64encode(base64.urlsafe_b64decode(archive))==archive,'Bad encoding')
    payload = json.loads(Fernet(key).decrypt(archive))
    require(payload['format']==FORMAT,'Unsupported backup format')
    summary = validate(payload['files'])
    return payload['files'],dict(summary,created=payload['created'])


def restore(files, data, credentials, certs):
    validate(files)
    for root in (data,credentials,certs):
        require(stat.S_ISDIR(root.lstat().st_mode) and not any(root.iterdir()),
                'Restore requires empty destination directories')
    private_directory(data)
    private_directory(credentials)
    created = []
    try:
        # Publish the application key last so a partial restore cannot start.
        for name in sorted(files,key=lambda n:n=='key'):
            root = data if name in DATA else credentials if name in CREDENTIALS else certs
            dest = root/name
            write_private(dest,files[name],create=True)
            created.append(dest)
        require(collect(data,credentials,certs)==files,'Restore verification failed')
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def rotate(files, remove=None):
    """Transform a verified snapshot only. Never edit a live store."""
    validate(files)
    result = files.copy()
    old = Fernet(files['key'].strip().encode())
    key = Fernet.generate_key()
    new = Fernet(key)
    result['key'] = key.decode()+'\n'
    hosts,events = json.loads(files.get('state.json','[{},[]]'))
    prefs = json.loads(files.get('notifications.json','{}'))
    if remove is not None:
        matches = [k for k,h in hosts.items() if h.get('address')==remove]
        require(bool(remove) and len(matches)==1,'Expected one exact registered address')
        del hosts[matches[0]]
        for field in ('tracking','overrides'):
            prefs.get(field,{}).pop(matches[0],None)

    def rewrap(record, field):
        if record.get(field):
            record[field] = new.encrypt(old.decrypt(record[field].encode())).decode()

    for host in hosts.values():
        rewrap(host,'secret')
    for field in ('token','user'):
        rewrap(prefs,field)
    if 'state.json' in files:
        result['state.json'] = json.dumps([hosts,events],allow_nan=False)
    if 'notifications.json' in files:
        result['notifications.json'] = json.dumps(prefs,allow_nan=False)
    if 'access.json' in files:
        access = json.loads(files['access.json'])
        rewrap(access,'encrypted')
        result['access.json'] = json.dumps(access)
    validate(result)
    return result


def main(command):
    roots = Path('/data'),Path('/run/mm-secrets'),Path('/certs')
    key = sys.stdin.buffer.readline(128).rstrip(b'\r\n')
    require(len(key)==44,'Missing backup key')
    if command=='create':
        require(not sys.stdout.isatty(),'Redirect the archive to a private file')
        sys.stdout.buffer.write(create(key,*roots))
        return
    if command=='rotate':
        require(not sys.stdout.isatty(),'Redirect the new encrypted archive')
        require(len(sys.argv) == 2 or (len(sys.argv)==4 and sys.argv[2]=='--remove-address'),
                'Expected rotate [--remove-address host:port]')
        replacement = sys.stdin.buffer.readline(128).rstrip(b'\r\n')
        files,_ = unpack(key,sys.stdin.buffer.read(MAX_ARCHIVE+1))
        require(len(replacement)==44 and base64.urlsafe_b64decode(replacement) not in
                (base64.urlsafe_b64decode(key),base64.urlsafe_b64decode(files['key'].strip())),
                'Use a fresh independent backup key')
        archive = encrypt(replacement,rotate(files,sys.argv[3] if len(sys.argv)==4 else None))
        unpack(replacement,archive)
        sys.stdout.buffer.write(archive)
        return
    files,summary = unpack(key,sys.stdin.buffer.read(MAX_ARCHIVE+1))
    if command=='restore':
        restore(files,*roots)
    elif command=='compare':
        require(collect(*roots)==files,'Restored files do not match')
    elif command!='verify':
        raise ValueError('Unknown command')
    print(json.dumps(summary))


if __name__=='__main__':
    try:
        main(sys.argv[1])
    except BackupError as exc:
        sys.exit(str(exc))
    except InvalidToken:
        sys.exit('Authentication failed. Check the backup key and archive.')
    except Exception as exc:
        # Avoid including file contents or keys in diagnostic output.
        sys.exit('Backup operation failed ('+type(exc).__name__+'). Check the source, job status, permissions and empty restore destinations.')
