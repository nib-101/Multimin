"""Local credential loading and private, atomic JSON persistence."""
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import stat
import tempfile

from cryptography.fernet import Fernet, InvalidToken


def private_directory(directory):
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise RuntimeError('Private directory must be owned by the application user')
    if stat.S_IMODE(info.st_mode) != 0o700:
        directory.chmod(0o700)


def read_json(path, default):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return default
    with os.fdopen(fd, encoding='utf-8') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
            raise RuntimeError('Expected a private, application-owned data file')
        if stat.S_IMODE(info.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
        if path.name == 'state.json':
            # Older telemetry could contain non-standard NaN/Infinity tokens.
            def reading(text):
                value = float(text)
                return value if math.isfinite(value) else None
            return json.load(stream, parse_constant=reading, parse_float=reading)
        return json.load(stream)


def write_private(path, text, *, create=False):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.'+path.name+'.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            os.fchmod(fd, 0o600)
            stream.write(text)
            stream.flush()
            os.fsync(fd)
        if create:
            os.link(name, path)  # Never overwrite an existing key during setup.
        else:
            os.replace(name, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def setting(name, env):
    key = name+'_FILE'
    if key in env:
        if env.get(name):
            raise RuntimeError(f'Set only one of {key} and {name}')
        try:
            value = Path(env[key]).read_text(encoding='utf-8').rstrip('\r\n')
        except (OSError, UnicodeError):
            raise RuntimeError(f'Cannot read {key}') from None
        if not value or '\n' in value or '\r' in value:
            raise RuntimeError(f'Invalid {key}')
        return value
    return env.get(name,'')


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=3,
                          maxmem=64*1024*1024, dklen=32)


def verifier(password):
    if not password:
        raise ValueError('Empty password')
    salt = secrets.token_bytes(16)
    return 'scrypt-v1$'+salt.hex()+'$'+derive(password,salt).hex()


class Admin:
    def __init__(self, encoded):
        try:
            tag, salt, digest = encoded.split('$')
            self.salt, self.digest = bytes.fromhex(salt), bytes.fromhex(digest)
            if tag!='scrypt-v1' or len(self.salt)!=16 or len(self.digest)!=32:
                raise ValueError()
        except ValueError:
            raise RuntimeError('Invalid admin verifier') from None

    def matches(self, password):
        return hmac.compare_digest(derive(password,self.salt),self.digest)


def load_credentials(env):
    encoded = setting('PASSWORD_HASH',env)
    password = setting('PASSWORD',env)
    if bool(encoded)==bool(password):
        raise RuntimeError('Configure exactly one admin password or verifier')
    try:
        cipher = Fernet(setting('KEY',env).encode())
    except ValueError:
        raise RuntimeError('Invalid or missing encryption key') from None
    return Admin(encoded or verifier(password)), cipher


def validate_key(cipher, hosts, notifications):
    try:
        for host in hosts.values():
            cipher.decrypt(host['secret'].encode())
        for field in ('token','user'):
            if notifications.get(field):
                cipher.decrypt(notifications[field].encode())
    except (InvalidToken, KeyError, AttributeError):
        raise RuntimeError('Stored credentials cannot be decrypted. Restore the original key and data.') from None
