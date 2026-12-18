import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

import backup
import private_store


def ca_pem():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'Fixture CA')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now-timedelta(hours=1)).not_valid_after(now+timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True)
            .sign(key,hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.PEM)


class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.appkey = Fernet.generate_key()
        cls.admin = private_store.verifier('fixture password')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.src = [root/n for n in ('data','creds','certs')]
        self.dst = [root/n for n in ('restore','secrets','ca')]
        for p in self.src+self.dst:
            p.mkdir()
        data,creds,certs = self.src
        self.key = Fernet.generate_key()
        (creds/'key').write_bytes(self.appkey)
        (creds/'admin.hash').write_text(self.admin)
        cipher = Fernet(self.appkey)
        encrypted = cipher.encrypt(b'synthetic-credential').decode()
        state = [{'id':dict(status='Current',name='private server',pin='test',secret=encrypted)},
                 [dict(outcome='Completed',status='Current')]]
        (data/'state.json').write_text(json.dumps(state))
        (data/'notifications.json').write_text(json.dumps(dict(token=encrypted,user=encrypted)))
        factor = dict(secret='synthetic',last=100,recovery=['example'])
        (data/'access.json').write_text(json.dumps(dict(encrypted=cipher.encrypt(json.dumps(factor).encode()).decode())))
        (certs/'example.crt').write_bytes(ca_pem())

    def test_roundtrip(self):
        archive = backup.create(self.key,*self.src)
        self.assertNotIn(b'private server',archive)
        files,summary = backup.unpack(self.key,archive)
        self.assertTrue(summary['two_factor'])
        self.assertEqual(summary['ca_certificates'],1)
        backup.restore(files,*self.dst)
        self.assertEqual(backup.collect(*self.dst),backup.collect(*self.src))
        for directory in self.dst:
            for p in directory.iterdir():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
        with self.assertRaises(ValueError):
            backup.restore(files,*self.dst)

    def test_authentication_and_corruption(self):
        archive = backup.create(self.key,*self.src)
        with self.assertRaises(InvalidToken):
            backup.unpack(Fernet.generate_key(),archive)
        with self.assertRaises((InvalidToken,ValueError)):
            backup.unpack(self.key,archive[:60]+b'!!!!'+archive[64:])
        with self.assertRaises(ValueError):
            backup.create(self.appkey,*self.src)

    def test_fail_before_write(self):
        for field,value in (('../outside','bad'),('key',Fernet.generate_key().decode()),
                            ('access.json','{}'),('state.json','[{"a":{"status":"Installing"}},[]]'),
                            ('secret.crt','-----BEGIN PRIVATE KEY-----')):
            files = backup.collect(*self.src)
            files[field] = value
            with self.assertRaises((ValueError,KeyError,RuntimeError)):
                backup.restore(files,*self.dst)
            self.assertFalse(any(list(p.iterdir()) for p in self.dst))

    def test_preserve_existing_files(self):
        marker = self.dst[1]/'key'
        marker.write_text('existing')
        with self.assertRaises(ValueError):
            backup.restore(backup.collect(*self.src),*self.dst)
        self.assertEqual(marker.read_text(),'existing')
        self.assertFalse(list(self.dst[0].iterdir()))

    def test_rollback_on_write_error(self):
        def writer(path,text,**options):
            if path.name=='key':
                raise OSError()
            private_store.write_private(path,text,**options)
        with patch.object(backup,'write_private',writer),self.assertRaises(OSError):
            backup.restore(backup.collect(*self.src),*self.dst)
        self.assertFalse(any(list(p.iterdir()) for p in self.dst))

    def test_reject_symlink_and_moving_source(self):
        link = self.src[2]/'linked.crt'
        link.symlink_to(self.src[2]/'example.crt')
        with self.assertRaises(OSError):
            backup.create(self.key,*self.src)
        link.unlink()
        files = backup.collect(*self.src)
        with patch.object(backup,'collect',side_effect=[files,{}]),self.assertRaises(ValueError):
            backup.create(self.key,*self.src)

    def test_sign_in_with_restored_authenticator_and_recovery_code(self):
        from flask import Flask
        import access
        import pyotp

        web = Flask(__name__)
        code_seed = pyotp.random_base32()
        recovery = 'synthetic-recovery'
        factor = dict(secret=code_seed,last=0,recovery=[access.recovery_hash(recovery)])
        encrypted = Fernet(self.appkey).encrypt(json.dumps(factor).encode()).decode()
        (self.src[0]/'access.json').write_text(json.dumps(dict(encrypted=encrypted)))
        files,_ = backup.unpack(self.key,backup.create(self.key,*self.src))
        backup.restore(files,*self.dst)
        data,creds,certs = self.dst
        admin,cipher = private_store.load_credentials(dict(
            PASSWORD_HASH_FILE=str(creds/'admin.hash'), KEY_FILE=str(creds/'key')))
        auth = access.Access(admin,cipher,data/'access.json',True)

        @web.post('/<action>')
        def account(action):
            return auth.handle(action)

        client = web.test_client()
        def login(code):
            return client.post('/login',base_url='https://localhost',
                               json=dict(password='fixture password',code=code)).status_code
        self.assertEqual(login(''),400)
        self.assertEqual(login(pyotp.TOTP(code_seed).now()),200)
        self.assertEqual(client.post('/status',base_url='https://localhost').json['remaining'],1)
        self.assertEqual(login(recovery),200)
        auth = access.Access(admin,cipher,data/'access.json',True)
        self.assertEqual(client.post('/status',base_url='https://localhost').status_code,401)
        self.assertEqual(login(recovery),400)

    def test_rotate_to_clean_destination(self):
        original=backup.collect(*self.src)
        rotated=backup.rotate(original)
        self.assertNotEqual(rotated['key'].strip(),original['key'])
        self.assertEqual(rotated['admin.hash'],original['admin.hash'])
        for name in backup.DATA:
            self.assertNotEqual(original[name],rotated[name])
        key=Fernet.generate_key()
        archive=backup.encrypt(key,rotated)
        with self.assertRaises(InvalidToken):
            backup.unpack(self.key,archive)
        files,summary=backup.unpack(key,archive)
        self.assertTrue(summary['two_factor'])
        backup.restore(files,*self.dst)
        self.assertEqual(backup.collect(*self.dst),rotated)
        self.assertEqual(backup.collect(*self.src),original)
        token=json.loads(files['state.json'])[0]['id']['secret'].encode()
        self.assertEqual(Fernet(files['key'].strip().encode()).decrypt(token),b'synthetic-credential')
        with self.assertRaises(InvalidToken):
            Fernet(self.appkey).decrypt(token)

    def test_offline_removal_requires_exact_match(self):
        files=backup.collect(*self.src)
        hosts,events=json.loads(files['state.json'])
        hosts['id']['address']='lab.example:10000'
        files['state.json']=json.dumps([hosts,events])
        files['notifications.json']=json.dumps(dict(tracking={'id':{}},overrides={'id':{}}))
        with self.assertRaises(backup.BackupError):
            backup.rotate(files,'lab.example')
        result=backup.rotate(files,'lab.example:10000')
        self.assertEqual(json.loads(result['state.json']),[{},events])
        self.assertEqual(json.loads(result['notifications.json']),dict(tracking={},overrides={}))

    def test_change_password(self):
        import setup_credentials
        creds=self.src[1]
        with patch('sys.stdin.isatty',return_value=True), patch('getpass.getpass',return_value='wrong'):
            with self.assertRaises(ValueError):
                setup_credentials.change_password(creds)
        self.assertEqual((creds/'admin.hash').read_text(),self.admin)
        password='new synthetic password'
        with patch('sys.stdin.isatty',return_value=True), patch('getpass.getpass',
                side_effect=['fixture password',password,password]):
            setup_credentials.change_password(creds)
        self.assertTrue(private_store.Admin((creds/'admin.hash').read_text().strip()).matches(password))
        self.assertEqual((creds/'key').read_bytes(),self.appkey)
