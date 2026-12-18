import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
import notifications
import private_store as store
from setup_credentials import provision


class PrivateStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.creds = self.data/'secrets'
        self.creds.mkdir()
        self.path = self.data/'state.json'
        self.key = Fernet.generate_key()
        self.cipher = Fernet(self.key)
        self.env = {'KEY_FILE':str(self.creds/'key'),
                    'PASSWORD_HASH_FILE':str(self.creds/'admin.hash')}
        self.legacy = 'MULTIMIN_KEY='+self.key.decode()+'\nMULTIMIN_PASSWORD=synthetic-password\n'

    def test_legacy_migration_preserves_both_stores(self):
        encrypted = self.cipher.encrypt(b'example').decode()
        self.path.write_text(json.dumps([{'a':{'secret':encrypted}},[]]))
        prefs = self.data/'notifications.json'
        prefs.write_text(json.dumps({'token':encrypted,'user':encrypted}))
        provision(self.creds,self.data,io.StringIO(self.legacy))
        admin,cipher = store.load_credentials(self.env)
        self.assertTrue(admin.matches('synthetic-password'))
        self.assertFalse(admin.matches('synthetic-passworD'))
        self.assertTrue(admin.matches('synthetic-password'))
        self.assertNotIn('synthetic-password',(self.creds/'admin.hash').read_text())
        self.assertEqual(cipher.decrypt(encrypted.encode()),b'example')
        self.assertEqual(notifications.Notifications(prefs,cipher,{}).credentials()['user'],'example')
        for p in self.creds.iterdir():
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
        with self.assertRaises(ValueError):
            provision(self.creds,self.data,io.StringIO(self.legacy))

    def test_wrong_key_aborts_before_provisioning(self):
        enc = Fernet(Fernet.generate_key()).encrypt(b'old').decode()
        contents = json.dumps([{'a':{'secret':enc}},[]])
        self.path.write_text(contents)
        with self.assertRaises(RuntimeError):
            provision(self.creds,self.data,io.StringIO(self.legacy))
        with self.assertRaises(ValueError):
            provision(self.creds,self.data)
        self.assertEqual(self.path.read_text(),contents)
        self.assertFalse(list(self.creds.iterdir()))
        with self.assertRaises(RuntimeError):
            store.validate_key(self.cipher,{},dict(token=enc))

    def test_private_files_and_replacement(self):
        self.data.chmod(0o755)
        store.private_directory(self.data)
        self.assertEqual(stat.S_IMODE(self.data.stat().st_mode),0o700)
        for p in (self.path,self.data/'notifications.json'):
            p.write_text('{}')
            p.chmod(0o644)
            self.assertEqual(store.read_json(p,None),{})
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
            store.write_private(p,'[]')
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
            self.assertEqual(p.read_text(),'[]')

    def test_failed_replace_preserves_file(self):
        self.path.write_text('original')
        def fail(src,dst):
            self.assertEqual(stat.S_IMODE(os.stat(src).st_mode),0o600)
            raise OSError()
        with patch.object(os,'replace',side_effect=fail),self.assertRaises(OSError):
            store.write_private(self.path,'replacement')
        self.assertEqual(self.path.read_text(),'original')
        self.assertFalse(list(self.data.glob('.state.json.*')))

    def test_reject_linked_state(self):
        dest = self.data/'other'
        dest.write_text('{}')
        self.path.symlink_to(dest)
        with self.assertRaises(OSError):
            store.read_json(self.path,None)
        self.path.unlink()
        os.link(dest,self.path)
        with self.assertRaises(RuntimeError):
            store.read_json(self.path,None)

    def test_credential_sources(self):
        token = self.creds/'token'
        token.write_text('file-value\n')
        env = dict(PUSHOVER_TOKEN_FILE=str(token))
        channel = notifications.Notifications(None,self.cipher,env)
        self.assertEqual(channel.credentials()['token'],'file-value')
        self.assertNotIn('file-value',json.dumps(channel.public()))
        with self.assertRaises(RuntimeError):
            store.setting('PUSHOVER_TOKEN',dict(env,PUSHOVER_TOKEN='other'))
        with self.assertRaises(RuntimeError):
            store.setting('KEY',self.env)
        token.write_text('')
        with self.assertRaises(RuntimeError):
            store.setting('PUSHOVER_TOKEN',env)

    def test_legacy_environment_still_works(self):
        admin,cipher = store.load_credentials(dict(KEY=self.key.decode(),PASSWORD='legacy'))
        self.assertTrue(admin.matches('legacy'))
        self.assertEqual(cipher.decrypt(self.cipher.encrypt(b'ok')),b'ok')
