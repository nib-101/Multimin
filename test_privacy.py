import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

os.environ['DEMO']='1'
import app
import notifications


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)
        self.alerts = notifications.Notifications(self.folder/'notifications.json',None,{})
        self.session = {'inspections':{}}
        self.host = dict(name='Example',address='example.test:10000',secret='hidden',
                         status='Current',packages=[],token='review')
        self.now = int(time.time())
        self.old = dict(id='old',time=self.now-40*86400,server='lab',outcome='Completed')
        self.new = dict(self.old,id='new',time=self.now)
        self.active = dict(self.old,id='running',server='peer',outcome='Running')
        self.other = dict(self.old,id='other',server='peer')
        self.events = [self.new,self.active,self.old,self.other]
        p = patch.multiple(app,demo=False,path=self.folder/'state.json',alerts=self.alerts,
                           events=self.events,hosts={'lab':self.host},challenges={})
        p.start()
        self.addCleanup(p.stop)

    def post(self,path,**body):
        with app.app.test_request_context(path,method='POST',json=body):
            app.g.session=self.session
            if path=='/action':
                return app.action()
            return app.manage_history(path)

    def review(self,scope='all',days=30,automatic=False):
        return self.post('review',scope=scope,days=days,automatic=automatic)

    def confirm(self,plan):
        return self.post('confirm',nonce=plan['nonce'],confirm=plan['phrase'])

    def test_public_fields(self):
        host=app.public_host('lab',dict(self.host,futureSecret='hidden',
              metrics=dict(cpu=30,password='hidden'),certificate=dict(pin='pin',fields='hidden')))
        self.assertNotIn('hidden',json.dumps(host))
        self.assertEqual(host['metrics'],{'cpu':30})
        self.assertEqual(host['token'],'review')
        event=app.public_event(dict(self.old,private='hidden',packages=[dict(name='pkg',secret='hidden')]))
        self.assertNotIn('hidden',json.dumps(event))
        self.assertEqual(event['packages'],[{'name':'pkg'}])

    def test_delete_snapshot_only(self):
        plan=self.review(scope='lab')
        self.assertEqual(plan['count'],1)
        late=dict(self.old,id='arrived-later')
        self.events.append(late)
        self.assertEqual(self.confirm(plan)['deleted'],1)
        self.assertEqual(app.events,[self.new,self.active,self.other,late])
        self.assertEqual(self.confirm(plan)[1],409)
        self.assertEqual(json.loads(app.path.read_text())[1],app.events)

    def test_preview_expiry_and_confirmation(self):
        plan=self.review()
        self.assertEqual(self.post('confirm',nonce=plan['nonce'],confirm='DELETE 1')[1],409)
        plan=self.review()
        with patch('app.time.monotonic',return_value=time.monotonic()+121):
            self.assertEqual(self.confirm(plan)[1],409)
        self.assertEqual(len(app.events),4)

    def test_retention_persist_and_stop(self):
        app.expire_history()
        self.assertEqual(len(app.events),4)
        self.assertEqual(self.confirm(self.review(automatic=True))['deleted'],2)
        self.assertEqual(json.loads(self.alerts.path.read_text())['historyDays'],30)
        self.events.append(self.old)
        app.expire_history()
        self.assertEqual(app.events,[self.new,self.active])
        self.confirm(self.review(days=0,automatic=True))
        self.events.append(self.old)
        app.expire_history()
        self.assertIn(self.old,app.events)

    def test_remove_defaults_and_cleanup_while_disabled(self):
        self.alerts.data.update(overrides={'lab':{'docker':True}},tracking={'lab':dict(jobs={})})
        self.assertEqual(self.post('/action',op='remove',ids=['lab'])[1],204)
        self.assertNotIn('lab',app.hosts)
        self.assertIn(self.old,app.events)
        self.assertEqual(app.events[0]['status'],'Removed')
        for field in ('tracking','overrides'):
            self.assertEqual(json.loads(self.alerts.path.read_text())[field],{})

    def test_remove_with_erasure(self):
        payload=dict(op='remove',ids=['lab'],erase=True)
        self.assertEqual(self.post('/action',confirm='wrong',**payload)[1],409)
        self.assertIn('lab',app.hosts)
        self.assertEqual(self.post('/action',confirm=self.host['address'],**payload)[1],204)
        self.assertEqual(app.events,[self.active,self.other])
        self.assertNotIn('hidden',app.path.read_text())

    @patch('notifications.http.client.HTTPSConnection')
    def test_minimal_payload(self,connection):
        response=connection.return_value.getresponse.return_value
        response.status=200
        response.read.return_value=b'{"status":1}'
        config=dict(token='test',user='test',sound='',device='',url='https://private.test',minimal=True)
        for minimal in (True,False):
            config['minimal']=minimal
            notifications.deliver(config,'Private title','Private details')
            fields=parse_qs(connection.return_value.request.call_args.args[2])
            self.assertEqual('url' in fields,not minimal)
            self.assertEqual('Private' in str(fields),not minimal)
            self.assertEqual(fields['token'],['test'])
