import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock

from cryptography.fernet import Fernet
import pyotp

os.environ['DEMO']='1'
import app
import access


class AccountTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'access.json'
        self.cipher=Fernet(Fernet.generate_key())
        self.admin=Mock()
        self.admin.matches.side_effect=lambda s:s=='test-password'
        self.sessions=access.Access(self.admin,self.cipher,self.path,True)
        self.host=dict(name='example',status='TLS error',address='webmin.example:10000')
        self.cert=dict(pin=':'.join(['A1']*32),validity='valid',selfSigned=True)
        context=patch.multiple(app, demo=False,sessions=self.sessions,hosts={'lab':self.host},
                               events=[],save=Mock(),workers=Mock(),inspect_address=Mock(return_value=self.cert))
        context.start()
        self.addCleanup(context.stop)
        self.client=app.app.test_client()
        self.headers={'X-Multimin':'1'}
        self.url='https://localhost'

    def post(self,path,client=None,**values):
        return (client or self.client).post(path,headers=self.headers,json=values,base_url=self.url)

    def login(self,client=None,code=''):
        return self.post('/account/login',client,password='test-password',code=code)

    def test_protection(self):
        self.assertEqual(self.client.get('/state',auth=('admin','test-password')).status_code,401)
        self.assertEqual(self.client.post('/account/login',json={'password':'test-password'}).status_code,403)
        cookie=self.login().headers['Set-Cookie']
        for part in ('__Host-multimin','HttpOnly','SameSite=Strict','Secure','Path=/'):
            self.assertIn(part,cookie)
        self.assertEqual(self.post('/account/status').status_code,200)
        self.assertEqual(self.post('/account/logout').status_code,204)
        self.assertEqual(self.post('/account/status').status_code,401)

    def test_invalid_factor_file_fails_closed(self):
        self.path.write_text('null')
        with self.assertRaises(TypeError):
            access.Access(self.admin,self.cipher,self.path,True)

    def test_session_cookie_rotation(self):
        self.login()
        old = self.client.get_cookie(self.sessions.cookie).value
        self.login()
        self.assertNotIn(old,self.sessions.sessions)
        self.assertEqual(len(self.sessions.sessions),1)

    def test_throttle_before_password_work(self):
        with patch('access.time.monotonic',return_value=10):
            for _ in range(5):
                self.assertEqual(self.post('/account/login',password='invalid').status_code,400)
            result=self.login()
            self.assertEqual(result.status_code,429)
            self.assertIn('Retry-After',result.headers)
            self.assertEqual(self.admin.matches.call_count,5)
        with patch('access.time.monotonic',return_value=72):
            self.assertEqual(self.login().status_code,200)

    def test_server_expiry(self):
        for age in (access.IDLE,access.LIFETIME):
            self.login()
            session=next(iter(self.sessions.sessions.values()))
            session['start']-=age
            if age==access.IDLE:
                session['last']-=age
            self.assertEqual(self.post('/account/status').status_code,401)

    def test_revoke_all(self):
        other=app.app.test_client()
        self.login()
        self.login(other)
        self.assertEqual(self.post('/account/status').json['sessions'],2)
        self.post('/account/logout-all')
        self.assertEqual(self.post('/account/status',other).status_code,401)

    @patch('access.time.time',return_value=1800000000)
    def test_factor_restart_replay_and_recovery(self,clock):
        self.login()
        other=app.app.test_client()
        self.login(other)
        otp=self.post('/account/enroll',password='test-password').json
        code=pyotp.TOTP(otp['secret']).at(clock.return_value)
        codes=self.post('/account/enable',code=code).json['codes']
        self.assertEqual(self.post('/account/status',other).status_code,401)
        self.assertNotIn(otp['secret'],self.path.read_text())
        self.assertNotIn(codes[0],self.path.read_text())
        app.sessions=access.Access(self.admin,self.cipher,self.path,True)
        self.assertEqual(self.login().status_code,400)
        self.assertEqual(self.login(code=code).status_code,400)
        clock.return_value+=30
        code=pyotp.TOTP(otp['secret']).at(clock.return_value)
        self.assertEqual(self.login(code=code).status_code,200)
        self.assertEqual(self.login(code=code).status_code,400)
        self.assertEqual(self.login(code=codes[0]).status_code,200)
        self.assertEqual(self.login(code=codes[0]).status_code,400)
        self.assertEqual(self.post('/account/disable',password='test-password',code=codes[1]).status_code,200)
        app.sessions=access.Access(self.admin,self.cipher,self.path,True)
        self.assertEqual(self.login().status_code,200)

    def remember(self):
        self.admin.salt=b'1'*16
        self.admin.digest=b'2'*32
        self.secret=pyotp.random_base32()
        self.sessions.persist(dict(secret=self.secret,last=-1,recovery=[]))
        self.login(code=pyotp.TOTP(self.secret).now())
        self.assertEqual(self.post('/account/policy',idle=240,hours=24,days=7).status_code,204)
        self.post('/account/logout')
        with patch('access.time.time',return_value=1800000000):
            response=self.post('/account/login',password='test-password',remember=True,
                               code=pyotp.TOTP(self.secret).at(1800000000))
        self.assertEqual(response.status_code,200)
        return response

    def restart(self):
        app.sessions=access.Access(self.admin,self.cipher,self.path,True)
        self.sessions=app.sessions

    @patch('access.time.time',return_value=1799999970)
    def test_remembered_device_rotation(self,clock):
        response=self.remember()
        clock.return_value=1800000001
        cookie=self.client.get_cookie(access.DEVICE_COOKIE)
        self.assertTrue(cookie.secure and cookie.http_only)
        self.assertEqual(cookie.same_site,'Strict')
        self.assertIn('Max-Age=604800',str(response.headers))
        self.assertNotIn(cookie.value,self.sessions.device_path.read_text())
        self.restart()
        self.assertEqual(self.post('/account/status').status_code,401)
        self.assertTrue(self.post('/account/options').json['known'])
        self.assertTrue(self.post('/account/resume').json['ok'])
        self.assertNotEqual(cookie.value,self.client.get_cookie(access.DEVICE_COOKIE).value)
        other=app.app.test_client()
        other.set_cookie(access.DEVICE_COOKIE,cookie.value)
        self.assertFalse(self.post('/account/resume',other).json['ok'])
        status=self.post('/account/status').json
        self.assertEqual(status['policy'],dict(idle=240,hours=24,days=7))
        self.assertTrue(status['devices'][0]['current'])
        self.assertNotIn('digest',status['devices'][0])
        for path in ('/action','/account/policy','/account/revoke','/renew/lab','/reboot/confirm'):
            r=self.post(path,op='install')
            self.assertEqual(r.headers.get('X-Multimin-Verify'),'1',path)
        clock.return_value+=30
        self.assertEqual(self.post('/account/verify',password='test-password',
                          code=pyotp.TOTP(self.secret).now()).status_code,200)
        self.assertEqual(self.post('/account/revoke',id=status['devices'][0]['id']).status_code,204)
        self.assertEqual(self.post('/account/status').status_code,401)
        self.restart()
        self.assertFalse(self.post('/account/resume').json['ok'])

    @patch('access.time.time',return_value=1799999970)
    def test_device_deadline_and_password_change(self,clock):
        self.remember()
        clock.return_value=1800000000+604799
        self.restart()
        self.assertIn('Max-Age=1',str(self.post('/account/resume').headers))
        clock.return_value+=1
        self.assertEqual(self.post('/account/status').status_code,401)
        self.assertFalse(self.post('/account/resume').json['ok'])
        clock.return_value=1800000001
        self.admin.digest=b'3'*32
        self.restart()
        self.assertFalse(self.post('/account/resume').json['ok'])

    @patch('access.time.time',return_value=1799999970)
    def test_signout_forgets_device(self,clock):
        self.remember()
        clock.return_value=1800000001
        raw=self.client.get_cookie(access.DEVICE_COOKIE).value
        self.assertEqual(self.post('/account/logout-all').status_code,204)
        self.restart()
        self.client.set_cookie(access.DEVICE_COOKIE,raw)
        self.assertFalse(self.post('/account/resume').json['ok'])

    @patch('access.time.time',return_value=1799999970)
    def test_disable_factor_forgets_browser(self,clock):
        self.remember()
        clock.return_value=1800000030
        raw=self.client.get_cookie(access.DEVICE_COOKIE).value
        self.assertEqual(self.post('/account/disable',password='test-password',
                          code=pyotp.TOTP(self.secret).now()).status_code,200)
        self.restart()
        self.client.set_cookie(access.DEVICE_COOKIE,raw)
        self.assertFalse(self.post('/account/resume').json['ok'])
        self.assertEqual(self.sessions.policy['days'],0)

    @patch('access.time.time',return_value=1799999970)
    def test_change_duration_forgets_devices_without_extending_verification(self,clock):
        self.remember()
        clock.return_value=1800000010
        session=next(iter(self.sessions.sessions.values()))
        verified=session['verified']
        self.assertEqual(self.post('/account/policy',idle=60,hours=12,days=1).status_code,200)
        self.assertEqual(self.post('/account/status').json['devices'],[])
        self.assertEqual(next(iter(self.sessions.sessions.values()))['verified'],verified)
        self.assertIsNone(self.client.get_cookie(access.DEVICE_COOKIE))

    @patch('access.time.time',return_value=1799999970)
    def test_http_and_recovery_cannot_remember(self,clock):
        self.remember()
        clock.return_value=1800000001
        self.assertEqual(self.client.post('/account/options',headers=self.headers,
                         base_url='http://localhost').json['days'],0)
        self.post('/account/logout')
        recovery='AAAA-BBBB-CCCC-DDDD-EEEE'
        self.sessions.persist(dict(self.sessions.factor,recovery=[access.recovery_hash(recovery)]))
        self.assertEqual(self.post('/account/login',password='test-password',
                         remember=True,code=recovery).status_code,400)
        self.assertEqual(self.login(code=recovery).status_code,200)
        self.assertIsNone(self.client.get_cookie(access.DEVICE_COOKIE))

    def test_policy_limits(self):
        self.login()
        for values in [(0,12,0),(240,48,0),(30,12,7),(30,12,True),(30,12,365)]:
            self.assertEqual(self.post('/account/policy',**dict(zip(('idle','hours','days'),values))).status_code,400)
        self.assertEqual(self.post('/account/policy',idle=240,hours=24,days=0).status_code,204)
        session=next(iter(self.sessions.sessions.values()))
        session['last']-=14399
        self.assertEqual(self.post('/account/touch').status_code,204)
        session['start']-=86400
        self.assertEqual(self.post('/account/status').status_code,401)

    def trust(self):
        self.login()
        info=self.post('/certificate/lab').json
        return dict(op='trust',ids=['lab'],pin=info['pin'],inspection=info['inspection'],
                    verified=info['pin'],confirm=self.host['address'])

    def test_trust_is_bound_and_single_use(self):
        body=self.trust()
        other=app.app.test_client()
        self.login(other)
        self.assertEqual(self.post('/action',other,**body).status_code,409)
        for key in ('inspection','confirm','pin','verified'):
            self.assertIn(self.post('/action',**dict(body,**{key:'wrong'})).status_code,(400,409))
        self.assertNotIn('pin',self.host)
        app.workers.submit.assert_not_called()
        self.assertEqual(self.post('/action',**body).status_code,204)
        self.host['status']='Current'
        self.host.pop('pin')
        self.assertEqual(self.post('/action',**body).status_code,409)
        app.workers.submit.assert_called_once()

    def test_expired_inspection(self):
        body=self.trust()
        with patch('app.time.monotonic',return_value=app.time.monotonic()+301):
            self.assertEqual(self.post('/action',**body).status_code,409)
        self.assertNotIn('pin',self.host)

    def test_certificate_changed_or_expired(self):
        self.host['pin']='existing'
        body=self.trust()
        for live in (dict(self.cert,pin='changed'),dict(self.cert,validity='expired')):
            app.inspect_address.return_value=live
            self.assertEqual(self.post('/action',**body).status_code,409)
            self.assertEqual(self.host['pin'],'existing')
        app.workers.submit.assert_not_called()

    def test_sources_and_account_budget(self):
        def attempt(ip,password):
            return self.client.post('/account/login',json=dict(password=password),base_url=self.url,
                headers={**self.headers,'X-Forwarded-For':'203.0.113.9'},environ_base={'REMOTE_ADDR':ip})
        for _ in range(5):
            self.assertEqual(attempt('192.0.2.1','invalid').status_code,400)
        for _ in range(6):
            self.assertEqual(attempt('192.0.2.2','test-password').status_code,200)
        self.assertEqual(attempt('192.0.2.1','test-password').status_code,429)
        for i in range(25):
            self.assertEqual(attempt(f'192.0.2.{10+i}','wrong').status_code,400)
        self.assertEqual(attempt('192.0.2.2','test-password').status_code,429)

    def test_forwarding(self):
        headers={**self.headers,'X-Forwarded-Proto':'https','X-Forwarded-For':'192.0.2.5, 192.0.2.3',
                 'Origin':'https://admin.example'}
        def attempt(peer='192.0.2.1'):
            return self.client.post('/account/login',json=dict(password='wrong'),headers=headers,
                base_url='https://admin.example',environ_base={'REMOTE_ADDR':peer}).status_code
        self.assertEqual(attempt(),403)
        origin,proxy=app.perimeter.configuration('https://admin.example','192.0.2.1')
        with patch.multiple(app.perimeter,origin=origin,proxy=proxy):
            self.assertEqual(attempt('192.0.2.2'),403)
            self.assertEqual(attempt(),400)
            self.assertEqual(self.sessions.failures[-1][1],'192.0.2.3')
            headers['Origin']='https://unknown.example'
            self.assertEqual(attempt(),403)
            headers.pop('Origin')
            headers['X-Forwarded-Proto']='http'
            self.assertEqual(attempt(),403)

    def test_step_up(self):
        body=self.trust()
        old=self.client.get_cookie(self.sessions.cookie).value
        self.sessions.sessions[old]['verified']-=601
        result=self.post('/action',**body)
        self.assertEqual(result.headers['X-Multimin-Verify'],'1')
        self.assertEqual(self.post('/account/verify',password='invalid').status_code,400)
        app.workers.submit.assert_not_called()
        self.assertEqual(self.post('/account/verify',password='test-password').status_code,200)
        self.assertNotIn(old,self.sessions.sessions)
        self.assertEqual(self.post('/action',**body).status_code,204)

    def test_reboot_bound_to_session(self):
        self.host.update(status='Current',transport='Native RPC',token='abc')
        self.login()
        other=app.app.test_client()
        self.login(other)
        body=self.post('/reboot/review',ids=['lab']).json
        data=dict(ids=['lab'],nonce=body['nonce'],confirm=body['phrase'])
        self.assertEqual(self.post('/reboot/confirm',other,**data).status_code,409)
        self.assertEqual(self.post('/reboot/confirm',**data).status_code,202)

    def test_docker_confirmation_uses_reviewed_settings(self):
        self.host.update(status='Current',transport='Native RPC',token='abc')
        self.login()
        options=dict(restore=True,timeout=30)
        plan=('before',{'a'*64:('db','first')})
        with patch.object(app.maintenance,'review',return_value=plan):
            for change in (None,dict(options,restore=False),dict(options,timeout=60)):
                review=self.post('/reboot/review',ids=['lab'],docker=options).json
                self.assertEqual(review['containers'],[['db']])
                request=dict(ids=['lab'],nonce=review['nonce'],confirm=review['phrase'])
                self.assertEqual(self.post('/reboot/confirm',docker=change,**request).status_code,409)
                self.assertEqual(self.post('/reboot/confirm',docker=options,**request).status_code,409)
            app.workers.submit.assert_not_called()
            review=self.post('/reboot/review',ids=['lab'],docker=options).json
            self.assertEqual(self.post('/reboot/confirm',ids=['lab'],docker=options,
                             nonce=review['nonce'],confirm=review['phrase']).status_code,202)
            app.workers.submit.assert_called_once_with(app.reboot_host,self.host,plan,options)

    def test_recovery_requires_current_operation_and_acknowledgment(self):
        checkpoint=dict(id='job',names={'b'*64:'web'},stage='Check Docker',before='boot',restore=True)
        self.host.update(status='Current',transport='Native RPC',token='abc',dockerRecovery=checkpoint)
        self.login()
        visible=self.client.get('/state',base_url=self.url).json['hosts'][0]['dockerReview']
        self.assertEqual(visible,dict(id='job',names=['web'],stage='Check Docker',restore=True))
        self.assertEqual(self.post('/reboot/review',ids=['lab']).status_code,409)
        for operation,confirm,status in [('other','REVIEWED',409),('job','',400),('job','REVIEWED',204)]:
            self.assertIn('dockerRecovery',self.host)
            response=self.post('/docker-recovery/confirm',id='lab',operation=operation,confirm=confirm)
            self.assertEqual(response.status_code,status)
        self.assertNotIn('dockerRecovery',self.host)
        app.workers.submit.assert_not_called()

    def test_account_log_redaction(self):
        with self.assertLogs(app.app.logger,level='WARNING') as records:
            self.login(code='dummy-code')
            self.post('/account/login',password='dummy-invalid')
        output=str(records.output)
        for text in ['test-password','dummy-code','dummy-invalid',self.client.get_cookie(self.sessions.cookie).value]:
            self.assertNotIn(text,output)
        self.assertIn('login accepted',output)
        self.assertIn('login denied',output)

    def test_invalid_requests_rejected(self):
        self.login()
        for endpoint in ['/action','/labels/lab','/compare','/reboot/review','/renew/lab']:
            self.assertEqual(self.client.post(endpoint,base_url=self.url,headers=self.headers,json=[]).status_code,400)
        valid=dict(name='Server',user='admin',address='host.example',password='synthetic')
        for overrides in [dict(user='a:b'),dict(name='X'*101),dict(address=[]),dict(password='')]:
            self.assertEqual(self.post('/action',op='add',**{**valid,**overrides}).status_code,400)
        self.assertEqual(self.post('/action',op='scan',ids=[[]]).status_code,400)
        app.workers.submit.assert_not_called()

    def test_anonymous_budget_isolated_from_confirmation(self):
        self.login()
        self.sessions.failures.extend((app.time.monotonic(),str(i)) for i in range(30))
        self.assertEqual(self.login().status_code,429)
        self.assertEqual(self.post('/account/verify',password='test-password').status_code,200)
        for _ in range(5):
            self.assertEqual(self.post('/account/verify',password='wrong').status_code,400)
        self.assertEqual(self.post('/account/verify',password='test-password').status_code,429)

    def test_password_check_does_not_hold_session_lock(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        self.login()
        entered,release=threading.Event(),threading.Event()
        def wait(password):
            entered.set()
            return release.wait(4)
        self.admin.matches.side_effect=wait
        with ThreadPoolExecutor(2) as pool:
            try:
                request=pool.submit(self.login,app.app.test_client())
                self.assertTrue(entered.wait(2))
                self.assertEqual(pool.submit(self.post,'/account/status').result(timeout=1).status_code,200)
            finally:
                release.set()
            self.assertEqual(request.result().status_code,200)

    def test_enable_cannot_replace_factor(self):
        self.login()
        self.sessions.persist(dict(secret=pyotp.random_base32(),last=0,recovery=[]))
        before=self.path.read_bytes()
        seed=pyotp.random_base32()
        next(iter(self.sessions.sessions.values()))['pending']=(app.time.monotonic()+100,seed)
        self.assertEqual(self.post('/account/enable',code=pyotp.TOTP(seed).now()).status_code,409)
        self.assertEqual(self.path.read_bytes(),before)

    def test_recent_auth_required(self):
        self.login()
        next(iter(self.sessions.sessions.values()))['verified']-=601
        routes=[('/action',dict(op=op)) for op in ('install','trust','unpin','add','remove')]
        routes.extend((path,{}) for path in ('/renew/lab','/notifications','/notifications/test',
                                             '/reboot/confirm','/docker-recovery/confirm','/privacy/confirm'))
        for path,body in routes:
            with self.subTest(path=path,body=body):
                result=self.post(path,**body)
                self.assertEqual(result.status_code,403)
                self.assertEqual(result.headers.get('X-Multimin-Verify'),'1')

    def test_loopback_only(self):
        for host in ['localhost:8080','127.0.0.1','[::1]:8787']:
            self.assertEqual(self.client.get('/',headers={'Host':host}).status_code,200)
        for host in ['localhost.example','127.0.0.2','server.example:8787']:
            self.assertEqual(self.client.get('/',headers={'Host':host}).status_code,403)

    def test_pending_trust_requires_known_pin_and_explicit_confirmation(self):
        body=self.trust()
        self.host.update(expected='different',priorPin='old')
        self.assertEqual(self.post('/action',resolve=True,**body).status_code,409)
        self.host['expected']=body['pin']
        self.assertEqual(self.post('/action',**body).status_code,409)
        self.assertEqual(self.post('/action',resolve=True,**body).status_code,204)
        self.assertNotIn('expected',self.host)
        self.assertNotIn('priorPin',self.host)
