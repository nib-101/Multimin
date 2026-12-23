import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
import notifications
import private_store
import releases
import wizard


class SetupTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.directory,self.data = Path(root.name)/'credentials',Path(root.name)/'data'
        self.directory.mkdir()
        self.data.mkdir()
        app,self.token,self.done = wizard.create(self.directory,self.data)
        self.client = app.test_client()
        self.origin = 'http://127.0.0.1:8787'
        self.password = 'temporary test password'

    def submit(self,**kw):
        return self.client.post('/setup',base_url=kw.get('base',self.origin),
            headers={'Origin':kw.get('origin',self.origin),'X-Setup':kw.get('token',self.token)},
            json=dict(password=kw.get('password',self.password),repeat=kw.get('repeat',self.password))).status_code

    def test_link_and_origin(self):
        self.assertEqual(self.submit(token='wrong'),403)
        self.assertEqual(self.submit(origin='https://example.org'),403)
        self.assertEqual(self.submit(base='http://example.org'),403)
        self.assertEqual(self.submit(password='abc',repeat='abc'),400)
        self.assertEqual(self.submit(repeat='no'),400)
        with patch('wizard.time.monotonic',return_value=10**12):
            self.assertEqual(self.submit(),410)
        self.assertFalse(self.done.is_set())
        self.assertFalse(list(self.directory.iterdir()))

    def test_once_only(self):
        self.assertEqual(self.submit(),204)
        self.assertTrue(self.done.is_set())
        self.assertEqual(self.submit(),410)
        verifier = (self.directory/'admin.hash').read_text().strip()
        self.assertTrue(private_store.Admin(verifier).matches(self.password))
        Fernet((self.directory/'key').read_bytes().strip())
        with self.assertRaises(ValueError):
            wizard.create(self.directory,self.data)

    def test_existing_data(self):
        (self.data/'access.json').write_text('{}')
        self.assertEqual(self.submit(),409)
        with self.assertRaises(ValueError):
            wizard.create(self.directory,self.data)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.alerts = notifications.Notifications(None,Fernet(Fernet.generate_key()),{})
        self.checks = releases.Checks(self.alerts,threading.Lock())

    def test_order(self):
        rows = [dict(tag_name=t,draft=False,prerelease=True)
                for t in ('v0.1.0-beta.10','v0.1.0-beta.9','v0.2.0-rc.1','not a tag')]
        rows.append(dict(tag_name='v1.0.0',draft=True))
        self.assertEqual(releases.latest(rows),'v0.1.0-beta.10')
        rows.append(dict(tag_name='v0.1.0',draft=False,prerelease=False))
        self.assertEqual(releases.latest(rows),'v0.1.0')
        self.assertFalse(releases.available('v'+releases.VERSION))
        self.assertFalse(releases.available('v0.1.0-beta.1'))
        with patch.object(releases,'VERSION','0.1.0'):
            rows.append(dict(tag_name='v0.2.0-beta.1',draft=False,prerelease=True))
            self.assertEqual(releases.latest(rows),'v0.1.0')

    @patch('releases.fetch',return_value='v0.1.0-beta.10')
    def test_schedule_and_restart(self,fetch):
        self.assertFalse(self.checks.check())
        fetch.assert_not_called()
        self.alerts.config['checkDaily'] = True
        self.assertTrue(self.checks.check())
        self.assertTrue(self.checks.status()['available'])
        self.assertFalse(self.checks.check(manual=True))
        restarted = releases.Checks(self.alerts,threading.Lock())
        self.assertFalse(restarted.check())
        fetch.assert_called_once()
        with patch('releases.time.time',return_value=self.checks.status()['checked']+86400):
            self.assertTrue(restarted.check())

    def test_manual_failure_keeps_result(self):
        self.alerts.data['release'] = dict(tag='v0.2.0',checked=500)
        with patch('releases.fetch',side_effect=TimeoutError):
            self.assertTrue(self.checks.check(manual=True))
        self.assertTrue(self.checks.status()['failed'])
        self.assertEqual(self.checks.status()['tag'],'v0.2.0')

    def test_pushover_opt_in_quiet_and_acknowledgement(self):
        body = self.alerts.public()
        body['settings'].update(enabled=True)
        body.update(user='u'*30,token='t'*30)
        self.alerts.configure(body,{},100)
        self.alerts.data['release'] = dict(tag='v0.2.0',checked=100)
        self.assertEqual(list(self.alerts.plans({},101)),[])
        self.alerts.config['releasePush'] = True
        with patch('notifications.quiet',return_value=True):
            self.assertEqual(list(self.alerts.plans({},102)),[])
        plan, = self.alerts.plans({},103)
        self.assertIsNone(plan[0])
        self.assertIn('v0.2.0',plan[2])
        self.alerts.acknowledge(None,plan[-1])
        self.assertEqual(list(self.alerts.plans({},104)),[])
