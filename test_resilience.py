import json
import math
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

os.environ['DEMO'] = '1'
import app
import rpc_limits
import telemetry


class RemoteData(unittest.TestCase):
    def test_invalid_disk_is_unknown(self):
        with patch.object(telemetry, 'read', return_value='cpu 1 2 3 4'), \
             patch.object(telemetry.native, 'module_call', return_value=['inf',0,0,'inf']), \
             patch.object(telemetry.time, 'sleep'):
            stats = telemetry.collect(None, [])
        self.assertIsNone(stats['disk'])
        self.assertEqual(telemetry.percent(1e308,1e308),100)
        json.dumps(stats, allow_nan=False)
        with self.assertRaises(ValueError):
            app.app.json.dumps(dict(cpu=math.nan))

    def test_old_state_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'state.json'
            path.write_text('[{"bad":{"metrics":{"disk":NaN,"cpu":Infinity,"memory":1e999}},'
                            '"good":{"metrics":{"disk":25}}},[]]')
            hosts, events = app.private_store.read_json(path,None)
            with patch.multiple(app, hosts=hosts, events=events, path=path):
                response = app.app.test_client().get('/state')
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json['hosts'][1]['metrics']['disk'],25)
                self.assertEqual(list(hosts['bad']['metrics'].values()),[None]*3)
                with patch.object(app,'demo',False):
                    app.save()
                self.assertEqual(json.loads(path.read_text()),[hosts,events])
                hosts['bad']['metrics']['disk'] = math.inf
                with patch.object(app,'demo',False), self.assertRaises(ValueError):
                    app.save()
                self.assertIsNone(json.loads(path.read_text())[0]['bad']['metrics']['disk'])

    def test_plan_limits_before_install(self):
        row = dict(name='alpha',system='apt',version='2')
        for rows in ([row]*4097, [dict(row,version='x'*257)],
                     [dict(row,version='x'*150)]*2000):
            h = dict(name='test',packages=['alpha 2'])
            with patch.multiple(app,demo=False,events=[]), patch.object(app,'save'), \
                 patch.object(app,'alerts'), patch.object(app,'call',side_effect=[rows,'']) as call:
                app.run(h,h['packages'])
                self.assertEqual(call.call_count,2)
                self.assertEqual(h['status'],'Check failed')
        large = [dict(row,name='test-'+str(i)) for i in range(3000)]
        with patch.object(app,'call',side_effect=[large,'']):
            self.assertEqual(len(app.scan({})),3000)

    def test_inventory_limits(self):
        with patch.object(telemetry.native,'module_call',return_value=['abc']*10001):
            self.assertEqual(telemetry.container_sample(None,['abc']),{'abc':'Unknown'})
        with patch.object(telemetry.native,'decode',return_value={'status':'1','rv':'x'*513}):
            with self.assertRaises(ValueError):
                telemetry.read(lambda body:b'', 'kernel')
        with self.assertRaises(ValueError):
            app.native.decode('ARRAY,UNDEF,UNDEF',budget=[1])


class Deadlines(unittest.TestCase):
    def test_slow_stream_interrupted(self):
        client, server = socket.socketpair()
        conn = Mock(sock=client,close=client.close)
        def send():
            try:
                for _ in range(100):
                    server.sendall(b'.')
                    time.sleep(.025)
            except OSError:
                pass
        with server,client:
            thread = threading.Thread(target=send)
            thread.start()
            start = time.monotonic()
            with self.assertRaises(TimeoutError), rpc_limits.connected(conn,'slow',.25):
                while client.recv(1):
                    pass
            thread.join(1)
            self.assertLess(time.monotonic()-start,1.5)
            self.assertFalse(thread.is_alive())

    def test_host_isolation(self):
        with rpc_limits.connected(Mock(),'one',2), rpc_limits.connected(Mock(),'one',2):
            with self.assertRaises(rpc_limits.Busy), rpc_limits.connected(Mock(),'ONE',2):
                self.fail()
            with rpc_limits.connected(Mock(),'two',2):
                pass
        self.assertNotIn('one',rpc_limits._active)

    def test_late_dial_disposed(self):
        gate, closed = threading.Event(), threading.Event()
        conn = Mock()
        conn.connect.side_effect = lambda:gate.wait(2)
        conn.close.side_effect = closed.set
        try:
            with self.assertRaises(TimeoutError), rpc_limits.connected(conn,'late',.1):
                self.fail()
            conn.request.assert_not_called()
        finally:
            gate.set()
        self.assertTrue(closed.wait(1))


class Monitoring(unittest.TestCase):
    def test_cycle_failure_does_not_end_loop(self):
        with patch.multiple(app,monitor_enabled=True,last_cycle=time.monotonic()-151), \
             patch.object(app,'monitor_cycle',side_effect=[OSError(),True]), \
             patch.object(app.time,'sleep',side_effect=[None,StopIteration()]):
            check = lambda:app.app.test_client().get('/healthz').status_code
            self.assertEqual(check(),503)
            with self.assertRaises(StopIteration):
                app.monitor()
            self.assertEqual(check(),200)

    def test_bad_record_and_retention_do_not_stop_other_hosts(self):
        hosts = {'broken':{'metrics':None},'ok':dict(status='Current',certAttempt=time.time())}
        with patch.object(app,'hosts',hosts), patch.object(app,'expire_history',side_effect=OSError), \
             patch.object(app,'schedule_metrics') as schedule:
            self.assertFalse(app.monitor_cycle())
            schedule.assert_called_once_with(['ok'])


class XMLLimits(unittest.TestCase):
    def test_structure_budget(self):
        result=app.rpc.dumps((['test'],),methodresponse=True).encode()
        self.assertEqual(app.xml_result(result),['test'])
        with self.assertRaises(ValueError):
            app.xml_result(b'<methodResponse>'+b'<value>'*65+b'</value>'*65+b'</methodResponse>')


class OperationResults(unittest.TestCase):
    def test_cleanup_failure_does_not_mask_result_or_error(self):
        for result in ('done',PermissionError()):
            def post(body):
                action=app.native.decode(body.decode())['action']
                if action=='quit':
                    raise TimeoutError()
                if action=='call' and isinstance(result,Exception):
                    raise result
                value={'session':['/a','/b']} if action=='require' else result
                return app.native.encode(dict(status='1',rv=value)).encode()
            with self.assertLogs('native',level='WARNING'):
                if isinstance(result,Exception):
                    with self.assertRaises(PermissionError):
                        app.native.call(post,'list_current',[])
                else:
                    self.assertEqual(app.native.call(post,'list_current',[]),result)

    def test_local_capacity_before_dispatch(self):
        for replies in ([rpc_limits.Busy()],[[dict(name='a',version='1',system='apt')],'',rpc_limits.Busy()]):
            with patch.multiple(app,demo=False,save=Mock(),events=[],alerts=Mock()), \
                    patch.object(app,'call',side_effect=replies) as calls:
                h=dict(name='server',packages=['a 1'])
                app.run(h,h['packages'])
                self.assertEqual(h['status'],'Local capacity busy')
                self.assertIn('No install was sent',app.events[0]['detail'])
                self.assertEqual(calls.call_count,len(replies))
                self.assertFalse(app.unreachable(h))

    def test_deleted_inspection(self):
        host=dict(name='example',address='lab:10000',status='Current')
        def remove(_):
            app.hosts.clear()
            raise TimeoutError()
        with patch.multiple(app,events=[],hosts={'a':host},save=Mock()), \
             patch.object(app,'inspect_address',side_effect=remove):
            app.inspect_host(host)
            app.save.assert_not_called()
            self.assertEqual(app.events,[])

    def test_native_rediscovery(self):
        host=dict(transport='XML-RPC')
        with patch.object(app.native,'call',return_value=[]):
            self.assertEqual(app.call(host,'list_possible_updates',1),[])
        self.assertEqual(host['transport'],'Native RPC')

    def test_history_preserves_running(self):
        entries=[dict(outcome='Completed') for i in range(4999)]
        job=dict(outcome='Running')
        with patch.object(app,'events',entries+[job]):
            app.append_event(dict(outcome='Completed'))
            self.assertEqual(len(app.events),5000)
            self.assertIs(app.events[-1],job)

    def test_staging_cleanup_is_restricted(self):
        post=Mock()
        for path in ('/etc/webmin/miniserv.pem','/etc/webmin/miniserv.pem.backup-'+'a'*24,'/tmp/other'):
            with self.assertRaises(ValueError):
                app.native.certificate_call(post,'unlink_file',path)
        post.assert_not_called()

    def test_install_verified_even_when_quit_fails(self):
        actions=[]
        def post(h,path,body,timeout):
            msg=app.native.decode(body.decode())
            if msg['action']=='quit':
                raise rpc_limits.Busy()
            if msg['action']=='require':
                value={'session':['/tmp/a','/tmp/b']}
            else:
                method=msg['func']
                actions.append(method)
                row=dict(name='alpha',system='apt',version='1')
                value={'list_possible_updates':[] if 'package_install_multiple' in actions else [row],
                       'get_updates_error':'','package_install_multiple':['alpha'],
                       'list_current':[row],'check_reboot_required':'0'}[method]
            return app.native.encode(dict(rv=value,status='1')).encode()
        with patch.multiple(app,demo=False,events=[],alerts=Mock(),save=Mock(),post=post), \
             self.assertLogs('native',level='WARNING'):
            h=dict(name='server',packages=['alpha 1'])
            app.run(h,h['packages'])
            self.assertEqual(app.events[0]['outcome'],'Verified')
            self.assertEqual(actions.count('package_install_multiple'),1)

    def test_failed_staged_validation_only_cleans_generated_path(self):
        rpc=Mock(side_effect=[app.certificates.PEM,None,'1'])
        info=dict(pin='old')
        with patch.object(app.certificates,'read_public',side_effect=[Mock(),ValueError()]), \
             patch.object(app.certificates,'fingerprint',return_value='old'), self.assertRaises(ValueError):
            app.certificates.rotate(rpc,info,{},Mock(),Mock())
        generated=rpc.call_args_list[1].args[2]
        self.assertRegex(generated,r'^/etc/webmin/miniserv\.pem\.new-[0-9a-f]{24}$')
        rpc.assert_called_with('unlink_file',generated)
