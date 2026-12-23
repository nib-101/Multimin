"""Provision a separate credentials directory without replacing existing keys."""
import getpass
import re
import sys
from pathlib import Path

from cryptography.fernet import Fernet
from private_store import Admin, private_directory, validate_key, verifier, write_private


def provision(directory, data, legacy=None, *, password=None):
    private_directory(directory)
    key_path, hash_path = directory/'key', directory/'admin.hash'
    if key_path.exists() or hash_path.exists():
        raise ValueError('Credentials already exist. Setup will not replace them.')
    if legacy is None:
        if (data/'state.json').exists() or (data/'notifications.json').exists():
            raise ValueError('Existing data detected. Migrate or restore your key.')
        if password is None:
            if not sys.stdin.isatty():
                raise ValueError('Interactive terminal required for a new installation.')
            password = getpass.getpass('Choose an admin password (at least 15 characters): ')
            if password!=getpass.getpass('Repeat password: '):
                raise ValueError('Passwords differ.')
        if len(password)<15:
            raise ValueError('Password too short.')
        key = Fernet.generate_key().decode()
    else:
        # Accept the original generated format only. Never execute a .env.
        entries = {}
        for line in legacy:
            name, _, value = line.rstrip('\r\n').partition('=')
            if name in ('MULTIMIN_KEY','MULTIMIN_PASSWORD'):
                if name in entries or not re.fullmatch(r'[a-zA-Z0-9_+=.-]+',value):
                    raise ValueError('Unsupported legacy file format.')
                entries[name] = value
        if len(entries)!=2:
            raise ValueError('Missing legacy credentials.')
        password,key = entries['MULTIMIN_PASSWORD'],entries['MULTIMIN_KEY']
        import json
        state, prefs = data/'state.json',data/'notifications.json'
        validate_key(Fernet(key.encode()),json.loads(state.read_text())[0] if state.exists() else {},
                     json.loads(prefs.read_text()) if prefs.exists() else {})
    encoded = verifier(password)
    write_private(key_path,key+'\n',create=True)
    write_private(hash_path,encoded+'\n',create=True)


def change_password(directory):
    if not sys.stdin.isatty():
        raise ValueError('Interactive terminal required')
    path = directory/'admin.hash'
    if not (directory/'key').is_file() or path.is_symlink():
        raise ValueError('Expected existing credentials')
    admin = Admin(path.read_text().strip())
    if not admin.matches(getpass.getpass('Current admin password: ')):
        raise ValueError('Current password incorrect')
    password = getpass.getpass('New password (at least 15 characters): ')
    if (len(password)<15 or admin.matches(password)
            or password!=getpass.getpass('Repeat new password: ')):
        raise ValueError('Passwords differ, unchanged or too short')
    write_private(path,verifier(password)+'\n')


if __name__=='__main__':
    if sys.argv[1:] not in ([],['migrate'],['change-password']):
        sys.exit('Usage: setup_credentials.py [migrate|change-password]')
    try:
        if sys.argv[1:]==['change-password']:
            change_password(Path('/run/mm-secrets'))
        else:
            provision(Path('/run/mm-secrets'),Path('/data'),sys.stdin if len(sys.argv)>1 else None)
    except (ValueError,RuntimeError,OSError) as error:
        sys.exit('Setup failed. Check existing files, permissions and credentials. '+type(error).__name__)
    print('Credentials saved. Back up the private credential volume separately.')
