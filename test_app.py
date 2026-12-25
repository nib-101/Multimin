import os
import unittest
from unittest.mock import patch

os.environ['DEMO'] = '1'
import app


class Updates(unittest.TestCase):
    @patch.object(app, 'demo', False)
    @patch.object(app, 'save')
    @patch.object(app, 'call')
    def test_plan(self, call, save):
        row = dict(name='example', version='2', system='apt')
        h = dict(name='test', packages=['example 1'])
        call.side_effect = [row, '', row, '', ['example'], [row], [], '', '0']
        app.run(h, h['packages'])
        self.assertEqual(h['status'], 'Plan changed · rescan')
        self.assertEqual(call.call_count, 2)
        app.run(h, h['packages'])
        self.assertEqual(h['status'], 'Current')
        self.assertEqual(call.call_args_list[4].args[1:], ('package_install_multiple', ['example'], 'apt'))

    @patch.object(app, 'call', side_effect=[[], 'repository error'])
    def test_stale(self, call):
        with self.assertRaises(ValueError):
            app.scan({})

class PinTests(unittest.TestCase):
    @patch.object(app.http.client.HTTPSConnection, 'connect')
    @patch.object(app, 'peer_info')
    def test_changed_certificate_blocks_request(self, info, connect):
        info.return_value = {'pin': 'new'}
        conn = app.PinnedConnection('example.org', 'old')
        with self.assertRaises(app.ssl.CertificateError):
            conn.request('POST', '/', headers={'Authorization': 'test'})

    @patch.object(app.http.client.HTTPSConnection, 'connect')
    @patch.object(app, 'peer_info')
    def test_match(self, info, connect):
        info.return_value = {'pin': 'same'}
        app.PinnedConnection('example.org', 'same').connect()

class Diagnostics(unittest.TestCase):
    @patch.object(app, 'demo', False)
    @patch.object(app, 'save')
    @patch.object(app, 'call', side_effect=app.rpc.Fault(2, 'XML::Parser Perl module is not installed'))
    def test_missing_parser(self, call, save):
        host = dict(name='test')
        app.run(host, False)
        self.assertEqual(host['status'], 'Missing XML::Parser')

class NativeTests(unittest.TestCase):
    def test_wire(self):
        n = app.native
        self.assertEqual(n.decode('HASH,VAL%2Cstatus,VAL%2C1'), {'status': '1'})
        values = [None, '', [], {}, {'version': '1:2+3~4%, a'}]
        self.assertEqual(n.decode(n.encode(values)), values)
        for bad in ('HASH,VAL%2Cx', 'ARRAY', 'unexpected'):
            with self.assertRaises(ValueError):
                n.decode(bad)

    @patch.object(app, 'post')
    def test_scan(self, post):
        session = ['/tmp/a', '/tmp/b']
        replies = [{'rv': {'session': session}}, {'arv': []}, {'rv': {}},
                   {'rv': {'session': session}}, {'rv': None}, {'rv': {}}]
        post.side_effect = [app.native.encode(dict(status=1, **r)).encode() for r in replies]
        host = {}
        self.assertEqual(app.scan(host), [])
        self.assertEqual(host['transport'], 'Native RPC')
        commands = [app.native.decode(c.args[2].decode()) for c in post.call_args_list]
        self.assertEqual([c['action'] for c in commands], ['require','call','quit']*2)
        self.assertEqual(commands[1]['session'], session)

    @patch.object(app, 'post')
    def test_fallback_only_on_discovery(self, post):
        post.side_effect = [app.EndpointMissing(), app.rpc.dumps(([],), methodresponse=True).encode()]
        h = {}
        self.assertEqual(app.call(h, 'list_possible_updates', 1), [])
        self.assertEqual(h['transport'], 'XML-RPC')
        post.reset_mock()
        post.side_effect = app.EndpointMissing()
        with self.assertRaises(app.EndpointMissing):
            app.call({}, 'package_install_multiple', ['example'], 'apt')
        post.assert_called_once()

    @patch.object(app, 'post', return_value=b'HASH,VAL%2Cstatus,VAL%2C0')
    def test_denied(self, post):
        with self.assertRaises(PermissionError):
            app.scan({})
        post.assert_called_once()

class Selections(unittest.TestCase):
    @patch.object(app, 'demo', False)
    @patch.object(app, 'save')
    @patch.object(app, 'scan', side_effect=[['alpha 1','beta 2'], ['alpha 1']])
    @patch.object(app, 'call')
    def test_subset(self, call, scan, save):
        h = dict(name='test', packages=['alpha 1','beta 2'])
        app.run(h, ['beta 2'])
        self.assertEqual(call.call_args_list[0].args[1:], ('package_install_multiple', ['beta'], 'apt'))
        self.assertEqual(call.call_args_list[2].args[1:], ('check_reboot_required',))
        self.assertEqual(h['packages'], ['alpha 1'])

    @patch.object(app.workers, 'submit')
    def test_validate_batch_before_queue(self, submit):
        client = app.app.test_client()
        data = dict(op='install', ids=['0','2'], tokens={'0':'0','2':'2'})
        def send():
            return client.post('/action', json=data, headers={'X-Multimin':'1'}).status_code
        self.assertEqual(send(), 400)
        for invalid in ([], [-1], [5], [True], ['pkg'], [0,0]):
            data['picks'] = {'0':[0], '2':invalid}
            self.assertEqual(send(), 400)
        data['picks']['2'] = [2]
        data['tokens']['2'] = 'expired'
        self.assertEqual(send(), 409)
        submit.assert_not_called()
        data['tokens']['2'] = '2'
        with patch.object(app, 'hosts', {k:v.copy() for k,v in app.hosts.items()}):
            self.assertEqual(send(), 204)
        self.assertEqual([c.args[-1] for c in submit.call_args_list], [['package-1'],['package-3']])

class Reboots(unittest.TestCase):
    @patch.object(app, 'call', side_effect=['1', '0', None, TimeoutError()])
    def test_reboot(self, call):
        for expected in (True, False, None, None):
            self.assertIs(app.reboot_status({}), expected)

class CertificateDates(unittest.TestCase):
    @patch.object(app.x509, 'load_der_x509_certificate')
    def test_inspect_without_trusting(self, load):
        from datetime import timedelta
        from unittest.mock import Mock
        now = app.datetime.now(app.timezone.utc)
        cert = load.return_value
        cert.fingerprint.return_value = bytes(32)
        for days, expected in [(-2, 'expired'), (1, 'future')]:
            cert.not_valid_before_utc = now + timedelta(days=days)
            cert.not_valid_after_utc = cert.not_valid_before_utc + timedelta(days=1)
            info = app.peer_info(Mock(), inspect_only=True)
            self.assertEqual(info['validity'], expected)
            self.assertEqual(info['pin'], ':'.join(['00']*32))
            with self.assertRaises(app.ssl.CertificateError):
                app.peer_info(Mock())

class RenewalTests(unittest.TestCase):
    def setUp(self):
        self.info = dict(validity='expired', checked=int(app.time.time()),
                         selfSigned=True, unsupported=False, fields={'countryName':'US'},
                         names=['old.example'], pin=':'.join(['AC']*32))
        self.host = dict(name='lab', address='lab.example:10000', status='TLS error',
                         certificate=self.info)
        self.data = dict(country='US', confirm=self.host['address'], pin=self.info['pin'])

    def test_plan(self):
        form = app.certificates.plan(self.info, self.host['address'], 'US')
        self.assertEqual(form['commonName'], 'lab.example old.example')
        for change in [dict(selfSigned=False), dict(validity='future'), dict(unsupported=True),
                       dict(names=['invalid/name'])]:
            with self.assertRaises(ValueError):
                app.certificates.plan(dict(self.info, **change), self.host['address'], 'US')

    @patch.object(app, 'demo', False)
    @patch.object(app, 'save')
    @patch.object(app.workers, 'submit')
    @patch.object(app, 'admin', app.private_store.Admin(app.private_store.verifier('test')))
    def test_recovery(self, submit, save):
        session = dict(verified=app.time.monotonic(),inspections={'lab':(app.time.monotonic()+300,'nonce',self.host['address'],None,self.info['pin'])})
        with patch.dict(app.hosts, lab=self.host), patch.object(app,'sessions') as auth:
            auth.current.return_value = session
            def post(**data):
                return app.app.test_client().post('/renew/lab', json=dict(self.data, inspection='nonce', **data),
                    headers={'X-Multimin':'1'}).status_code
            self.assertEqual(post(), 400)
            self.assertEqual(post(verified='wrong'), 400)
            self.assertEqual(post(confirm='other'), 409)
            self.assertEqual(post(pin='changed'), 409)
            submit.assert_not_called()
            self.assertEqual(post(verified=self.info['pin']), 202)
            self.assertEqual(post(verified=self.info['pin']), 409)
            submit.assert_called_once()
            self.assertNotIn('pin', self.host)

    @patch.object(app.http.client.HTTPSConnection, 'connect')
    @patch.object(app, 'peer_info')
    def test_recovery_still_checks_pin(self, peer, connect):
        peer.return_value = dict(validity='expired', pin='other')
        with self.assertRaises(app.ssl.CertificateError):
            app.PinnedConnection('lab.example','expected', recovery=True).connect()

    def test_non_default_file_stops_before_generation(self):
        from unittest.mock import Mock
        rpc = Mock(return_value='/different')
        with self.assertRaises(ValueError):
            app.certificates.rotate(rpc, self.info, {}, None, None)
        rpc.assert_called_once_with('resolve_links', app.certificates.PEM)

class RenewalTimeoutTests(unittest.TestCase):
    @patch.object(app, 'post', side_effect=TimeoutError)
    @patch.object(app.native, 'certificate_call', side_effect=lambda post, *_: post(b'test'))
    @patch.object(app.certificates, 'rotate', side_effect=lambda rpc, *_: rpc('parse_ssl_key_form'))
    def test_key_generation_timeout(self, rotate, call, post):
        h = dict(name='test', address='test:10000')
        app.rotate_host(h, dict(pin='original', validity='expired'), {})
        self.assertEqual(post.call_args.args[-1], 300)
        self.assertEqual(h['status'], 'Renewal stopped')
        self.assertIn('generating the new key', h['renewalError'])
        self.assertNotIn('pin', h)
        self.assertNotIn('recovery', h)
        post.assert_called_once()

class OrderTests(unittest.TestCase):
    def test_reorder(self):
        with patch.object(app, 'hosts', app.hosts.copy()):
            old = list(app.hosts)
            new = old[::-1]
            first = app.hosts[new[0]]
            def send(ids):
                return app.app.test_client().post('/order', json=dict(ids=ids, previous=old),
                    headers={'X-Multimin':'1'}).status_code
            self.assertEqual(send(new[:-1]), 409)
            self.assertEqual(send([old[0]]*len(old)), 409)
            self.assertEqual(send(new), 204)
            self.assertEqual(list(app.hosts), new)
            self.assertIs(app.hosts[new[0]], first)
            self.assertEqual(send(old), 409)

class ActivityTests(unittest.TestCase):
    def test_legacy(self):
        entry = app.legacy_event([10, 'node', 'Installing'])
        self.assertEqual(entry['kind'], 'Legacy')
        self.assertEqual(entry['packages'], [])
        self.assertEqual(app.legacy_event(entry), entry)

    @patch.object(app, 'events', [])
    @patch.object(app.time, 'time', side_effect=[100,111])
    def test_single_record(self, now):
        h = dict(name='lab', address='test:10000', secret='never export', packages=['beta 2'])
        with patch.dict(app.hosts, lab=h):
            app.record(h, 'Installing', selection=['alpha 2'])
            item = dict(name='alpha', previous='1', installed='2', target='2', verified=True)
            h['reboot'] = False
            app.record(h, 'Updates available', audit=dict(packages=[item], reported=['alpha']))
        self.assertEqual(len(app.events), 1)
        entry = app.events[0]
        self.assertEqual((entry['duration'],entry['remaining'],entry['server']), (11,1,'lab'))
        self.assertEqual(entry['outcome'], 'Verified')
        self.assertFalse(entry['reboot'])
        self.assertNotIn('secret',entry)

    @patch.object(app, 'events', [])
    @patch.object(app, 'demo', False)
    @patch.object(app, 'save')
    @patch.object(app, 'scan', side_effect=TimeoutError('secret'))
    def test_failed_install(self, scan, save):
        h = dict(name='lab', packages=['example 2'])
        app.record(h, 'Installing', selection=h['packages'])
        app.run(h, h['packages'])
        entry = app.events[0]
        self.assertEqual(entry['outcome'], 'Attention')
        self.assertEqual(entry['packages'][0]['name'], 'example')
        self.assertIn('TimeoutError', entry['detail'])
        self.assertNotIn('secret', entry['detail'])

    @patch.object(app, 'call', return_value=[dict(name='alpha',system='apt',version='1')])
    def test_no_false_success(self, call):
        item = dict(name='alpha',target='2')
        app.verify_versions({}, dict(packages=[item],reported=['alpha']))
        self.assertFalse(item['verified'])

class FleetTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        for name, data in [('hosts', {i:dict(h) for i,h in app.hosts.items()}),
                           ('events', []), ('challenges', {})]:
            ctx = patch.object(app,name,data)
            ctx.start()
            self.addCleanup(ctx.stop)

    def post(self, path, **data):
        return self.client.post(path, json=data, headers={'X-Multimin':'1'})

    @patch.object(app.time,'sleep')
    @patch.object(app.workers,'submit')
    @patch.object(app,'rpc_post')
    @patch.object(app.maintenance,'change')
    def test_demo_reboot_stays_local(self,change,rpc,submit,sleep):
        for restore in (True,False):
            body=dict(ids=['0'],docker=dict(restore=restore,timeout=30))
            plan=self.post('/reboot/review',**body).json
            self.assertEqual(plan['containers'],[['postgres','reverse-proxy']])
            response=self.post('/reboot/confirm',nonce=plan['nonce'],confirm=plan['phrase'],**body)
            self.assertEqual(response.status_code,202)
            job,*args=submit.call_args.args
            job(*args)
            event=next(e for e in app.events if e['kind']=='Reboot')
            self.assertTrue(event['simulated'])
            self.assertEqual(event['status'],'Reboot confirmed')
            self.assertEqual('requested' in event['dockerResult'],restore)
            self.assertFalse(app.hosts['0']['reboot'])
        rpc.assert_not_called()
        change.assert_not_called()

    def test_reboot_expiry(self):
        plan=self.post('/reboot/review',ids=['0']).json
        self.assertEqual(plan['seconds'],90)
        body=dict(ids=['0'],nonce=plan['nonce'])
        original=dict(app.hosts['0'])
        self.assertGreater(self.post('/reboot/expire',**body).json['remaining'],0)
        self.assertFalse(app.events)
        with patch.object(app.time,'monotonic',return_value=app.time.monotonic()+91):
            for _ in range(2):
                self.assertEqual(self.post('/reboot/expire',**body).status_code,204)
            self.assertEqual(self.post('/reboot/confirm',confirm=plan['phrase'],**body).status_code,409)
        self.assertEqual([e['status'] for e in app.events],['Reboot confirmation expired'])
        self.assertEqual(app.hosts['0'],original)

    def test_labels(self):
        self.assertEqual(self.post('/labels/0',groups=['Lab'],tags=['DNS','DNS'],services=['webmin']).status_code,204)
        self.assertEqual(app.hosts['0']['tags'],['DNS'])
        for invalid in ('../init','a b','-bad','service;'):
            self.assertEqual(self.post('/labels/0',services=[invalid]).status_code,400)

    @patch.object(app.workers,'submit')
    def test_reboot_confirmation(self, submit):
        ids=['0','1']
        def review():
            return self.post('/reboot/review',ids=ids).json['nonce']
        def confirm(nonce,targets=ids,text='REBOOT 2'):
            return self.post('/reboot/confirm',ids=targets,nonce=nonce,confirm=text).status_code
        self.assertEqual(confirm(review(),['1','2']),409)
        self.assertEqual(confirm(review(), text='REBOOT'),409)
        n=review()
        with patch.object(app.time,'monotonic',return_value=app.time.monotonic()+100):
            self.assertEqual(confirm(n),409)
        n=review()
        app.hosts['0']['token']='changed'
        self.assertEqual(confirm(n),409)
        submit.assert_not_called()
        n=review()
        self.assertEqual(confirm(n),202)
        self.assertEqual(confirm(n),409)
        self.assertEqual(submit.call_count,2)

    @patch.object(app.workers,'submit')
    def test_security_subset(self,submit):
        h=app.hosts['0']
        data=dict(op='install',securityOnly=True,ids=['0'],tokens={'0':h['token']})
        self.assertEqual(self.post('/action',picks={'0':[1]},**data).status_code,409)
        submit.assert_not_called()
        self.assertEqual(self.post('/action',picks={'0':[0]},**data).status_code,204)
        self.assertEqual(submit.call_args.args[-1],True)

    @patch.object(app,'demo',False)
    @patch.object(app,'save')
    @patch.object(app,'call')
    def test_security_flag_rechecked(self,call,save):
        h=app.hosts['0']
        h['packages']=['example 2']
        row=dict(name='example',version='2',security='0',system='apt')
        call.side_effect=[row,'']
        app.run(h,h['packages'],True)
        self.assertEqual(h['status'],'Plan changed · rescan')
        self.assertEqual(call.call_count,2)

    def test_cpu(self):
        self.assertEqual(app.telemetry.cpu('cpu 10 0 5 80 5 0 0 0 15'), (100,85))

class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.h = dict(name='Lab', address='lab:10000', status='Current', token='a',
                      metrics=dict(checked=50,cpu=25), certificate=dict(pin='saved'))
        for key,value in [('hosts',{'lab':self.h}),('events',[]),('refreshing',set())]:
            ctx = patch.object(app,key,value)
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_causes(self):
        self.assertEqual(app.connection_issue(app.socket.gaierror()),'DNS lookup failed')
        self.assertEqual(app.connection_issue(ConnectionRefusedError()),'Connection refused')
        self.assertEqual(app.connection_issue(TimeoutError()),'Connection timed out')
        self.assertIsNone(app.connection_issue(app.ssl.CertificateError()))
        self.assertIsNone(app.connection_issue(PermissionError()))

    @patch.object(app, 'inspect_address',side_effect=TimeoutError())
    def test_no_spam_or_overwrite(self,inspect):
        for _ in range(3):
            app.inspect_host(self.h)
        self.assertEqual(self.h['certificate']['pin'],'saved')
        self.assertEqual(self.h['link']['seen'],50)
        self.assertEqual(self.h['status'],'Current')
        self.assertNotEqual(self.h['token'],'a')
        self.assertEqual(len(app.events),1)
        app.link_result(self.h)
        app.link_result(self.h)
        self.assertEqual([e['status'] for e in app.events],['Reconnected','Unreachable'])

    @patch.object(app.workers, 'submit')
    def test_no_mutations(self,submit):
        self.h.update(status='Updates available',packages=['example 2'])
        app.link_result(self.h,'Connection lost')
        data=dict(ids=['lab'],op='install',tokens={'lab':self.h['token']},picks={'lab':[0]})
        for path in ('/action','/reboot/review'):
            r=app.app.test_client().post(path,json=data,headers={'X-Multimin':'1'})
            self.assertEqual(r.status_code,409)
        submit.assert_not_called()

    @patch.object(app.workers,'submit')
    @patch.object(app,'inspect_address',return_value=dict(pin='new',validity='valid'))
    def test_uncertain_install_not_replayed(self,inspect,submit):
        self.h.update(status='Verify manually')
        app.link_result(self.h,'Connection lost')
        app.retry_link('lab',self.h)
        submit.assert_not_called()
        self.assertEqual(self.h['status'],'Verify manually')

    @patch.object(app.workers,'submit')
    @patch.object(app,'inspect_address',return_value=dict(pin='new',validity='valid'))
    def test_changed_pin_on_return(self,inspect,submit):
        self.h.update(pin='saved')
        app.link_result(self.h,'Connection lost')
        app.retry_link('lab',self.h)
        submit.assert_not_called()
        self.assertEqual(self.h['status'],'TLS error')
        self.assertEqual(self.h['pin'],'saved')


class DiscoveryTests(unittest.TestCase):
    @patch.object(app.native, 'module_call')
    def test_service_names(self, call):
        call.return_value = ['webmin.service enabled', 'webmin', 'ssh.service loaded active running',
                             'vpn@.service disabled', 'vpn@home.service enabled', 'bad;name', '../file']
        self.assertEqual(app.telemetry.discover_services(None), ['ssh','vpn@home','webmin'])

    @patch.object(app.native, 'module_call')
    def test_docker_inventory(self, call):
        call.return_value = ['db running Up 2 days (healthy)', 'api running Up 3 hours (unhealthy)',
                             'job exited Exited (0)', 'cache running Up 1 second (health: starting)',
                             'worker paused Up 1 hour (Paused)', 'complete']
        names = ['api','job','db','worker','cache','gone']
        self.assertEqual(app.telemetry.container_sample(None, names),
                         dict(api='Unhealthy',job='Exited',db='Healthy',worker='Paused',
                              cache='Starting',gone='Missing'))
        self.assertEqual(call.call_count,1)
        for response in ([], ['absent'], ['db running Up'], ['complete']):
            call.return_value = response
            self.assertEqual(app.telemetry.container_sample(None,['api'])['api'],
                             'Missing' if response==['complete'] else 'Unknown')

    @patch.object(app, 'save')
    @patch.object(app, 'schedule_metrics')
    def test_selections(self, schedule, save):
        client = app.app.test_client()
        headers = {'X-Multimin':'1'}
        with patch.object(app,'hosts',{'0':dict(app.hosts['0'])}):
            self.assertEqual(client.post('/discover/0').status_code,403)
            self.assertIn('postgres',client.post('/discover/0',headers=headers).json['containers'])
            for name in ('--all','x/y','bad;','$(id)',''):
                self.assertEqual(client.post('/labels/0',headers=headers,json=dict(containers=[name])).status_code,400)
            schedule.assert_not_called()
            payload = dict(services=['webmin'],containers=['postgres'])
            self.assertEqual(client.post('/labels/0',json=payload,headers=headers).status_code,204)
            schedule.assert_called_once_with(['0'])
            self.assertEqual(app.hosts['0']['containers'],['postgres'])

    @patch.object(app,'demo',False)
    @patch.object(app,'rpc_post')
    def test_discovery_requires_trusted_native_server(self, rpc):
        with patch.object(app,'hosts',{'x':dict(status='TLS error',transport='Native RPC')}):
            with app.app.test_request_context('/discover/x',method='POST'):
                self.assertEqual(app.discover('x')[1],409)
                rpc.assert_not_called()


class AssistedRebootTests(unittest.TestCase):
    @patch.object(app,'demo',False)
    @patch.object(app,'record')
    @patch.object(app.maintenance,'restore')
    @patch.object(app.native,'module_call',side_effect=TimeoutError)
    @patch.object(app.telemetry,'boot_id',return_value='before')
    @patch.object(app.maintenance,'prepare')
    @patch.object(app.time,'monotonic',side_effect=[0,301])
    def test_no_replay_or_start_without_boot_change(self,clock,prepare,boot,reboot,restore,record):
        h = dict(operation='job')
        with patch.object(app,'events',[dict(id='job')]), patch.object(app,'save'):
            app.reboot_host(h,('before',{}),dict(restore=True))
        self.assertEqual(h['dockerRecovery']['id'],'job')
        reboot.assert_called_once()
        restore.assert_not_called()
        record.assert_called_once()
        self.assertEqual(record.call_args.args[1],'Reboot unconfirmed')
