import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
import notifications as n


class NotificationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'alerts.json'
        self.cipher = Fernet(Fernet.generate_key())
        self.a = n.Notifications(self.path,self.cipher,{})
        self.h = dict(name='Pi',status='Updates available',packages=['a 1','b 2'],security=['a 1'])
        self.hosts = {'pi':self.h}
        form = self.a.public()
        form['settings']['enabled'] = True
        form.update(user='u'*30,token='t'*30)
        self.a.configure(form,self.hosts,100)

    def plans(self,now=500):
        return list(self.a.plans(self.hosts,now))

    def check(self, key='pi'):
        self.a.operation(key,self.hosts[key],dict(status='Updates available',kind='Check',outcome='Completed'))

    def test_credentials(self):
        for text in (self.path.read_text(),json.dumps(self.a.public())):
            self.assertNotIn('u'*30,text)
            self.assertNotIn('t'*30,text)
        restored = n.Notifications(self.path,self.cipher,{'PUSHOVER_USER':'z'*30})
        self.assertEqual(restored.credentials()['user'],'z'*30)
        self.assertEqual(restored.credentials()['token'],'t'*30)
        self.assertIn('user',restored.public()['managed'])

    def test_validation(self):
        for field,value in [('zone','../local'),('daily','27:12'),('schedule','0'),
                            ('url','https://user:pass@example.com'),('days',0),('threshold',-1)]:
            form = self.a.public()
            form['settings'][field] = value
            with self.assertRaises(ValueError):
                self.a.configure(form,self.hosts,0)

    def test_grouped_and_durable(self):
        self.hosts['db'] = dict(self.h,name='DB')
        self.check()
        self.assertFalse(list(self.a.plans(self.hosts,500,True)))
        self.check('db')
        plan, = self.plans()
        self.assertIn('4 new',plan[1])
        self.assertIn('2 security',plan[2])
        self.a.acknowledge(plan[0],plan[3])
        self.a.save()
        self.a = n.Notifications(self.path,self.cipher,{})
        self.check()
        self.assertFalse(self.plans())
        self.h['packages'] = ['a 1','b 3']
        self.check()
        self.assertIn('1 new',self.plans()[0][1])

    def test_override_and_quiet(self):
        self.a.data['overrides'] = {'pi':{'updates':False}}
        self.a.config.update(quiet=True)
        self.check()
        self.assertFalse(self.plans())
        self.assertIn('1 new',self.plans(8*3600)[0][1])

    def test_outage_confirmation(self):
        self.a.data['preferences'].update(service=True,serviceUp=True,docker=True,dockerUp=True)
        self.h.update(containers=['db'],metrics=dict(checked=100,services=dict(webmin='Stopped'),
                                                   containers=dict(db='Unhealthy')))
        self.assertFalse(self.plans())
        self.assertFalse(self.plans())
        self.h['metrics']['checked'] = 400
        plans = self.plans()
        self.assertEqual(len(plans),2)
        self.a.acknowledge('pi',plans[0][3])
        self.h['metrics'].update(checked=700,services=dict(webmin='Running'),containers=dict(db='Healthy'))
        recovery, = self.plans(710)
        self.assertEqual(recovery[1],'Service recovered')
        self.a.acknowledge('pi',recovery[3])
        self.assertFalse(self.plans(720))

    def test_maintenance(self):
        self.a.config.update(threshold=1)
        self.a.data['preferences'].update(offline=True,online=True)
        self.a.operation('pi',self.h,dict(kind='Reboot',outcome='Running',time=50))
        self.h['link']=dict(reason='Timeout',checked=60)
        self.assertFalse(self.plans())
        self.h['link']['checked']=700
        down, = self.plans(700)
        self.a.acknowledge('pi',down[3])
        self.h['link']=dict(checked=800)
        self.assertEqual(self.plans(800)[0][1],'Server reconnected')

    def test_expiry(self):
        self.h['certificate']=dict(expires='1970-01-02T00:00:00+00:00')
        first, = self.plans()
        self.a.acknowledge('pi',first[3])
        self.assertFalse(self.plans())
        self.assertEqual(self.plans(90000)[0][1],'Certificate expired')

    def test_jobs_and_reboot(self):
        self.h['reboot']=True
        self.check()
        for kind in ('Install','Certificate'):
            self.a.operation('pi',self.h,dict(kind=kind,id=kind,status='Failed',time=100,outcome='Attention'))
        plans=self.plans()
        self.assertEqual(len(plans),4)
        for key,_,_,action in plans:
            self.a.acknowledge(key,action)
        self.assertFalse(self.plans())

    def test_reboot_notifications(self):
        event = dict(kind='Reboot',id='job',status='Reboot unconfirmed',time=100,outcome='Attention')
        self.a.operation('pi',self.h,event)
        job, = self.plans()
        self.assertEqual(job[1],'Reboot needs attention')
        self.a.acknowledge('pi',job[3])
        self.assertFalse(self.plans())
        event.update(id='done',status='Reboot confirmed',outcome='Completed')
        self.a.operation('pi',self.h,event)
        self.assertFalse(self.plans())
        self.a.data['preferences']['rebootDone']=True
        self.a.operation('pi',self.h,event)
        self.assertEqual(self.plans()[0][1],'Reboot confirmed')

    def test_old_preferences(self):
        del self.a.data['preferences']['rebootAttention']
        self.a.data['preferences']['reboot']=False
        self.a.save()
        restored = n.Notifications(self.path,self.cipher,{})
        self.assertTrue(restored.enabled('pi','rebootAttention'))
        self.assertFalse(restored.enabled('pi','reboot'))

    def test_daily_and_interval(self):
        now=int(datetime.fromisoformat('2026-01-03T12:00:00+00:00').timestamp())
        self.assertFalse(self.a.due(now))
        body=self.a.public()
        body['settings'].update(schedule='daily',zone='America/New_York',daily='08:00')
        self.a.configure(body,self.hosts,now)
        self.assertFalse(self.a.due(now+3599))
        self.assertTrue(self.a.due(now+3600))
        self.assertFalse(self.a.due(now+3601))
        self.assertEqual(n.next_scan(dict(schedule='6'),now),now+21600)

    @patch('notifications.http.client.HTTPSConnection')
    def test_transport(self,conn):
        res = conn.return_value.getresponse.return_value
        res.status=200
        res.read.return_value=b'{"status":1}'
        self.assertTrue(n.deliver(self.a.credentials(),'Test','Hello')[0])
        res.status=400
        self.assertFalse(n.deliver(self.a.credentials(),'Test','Hello')[0])
        conn.return_value.request.side_effect=TimeoutError()
        self.assertFalse(n.deliver(self.a.credentials(),'Test','Hello')[0])


    @patch('notifications.http.client.HTTPSConnection')
    def test_delivery_pause(self,conn):
        self.assertTrue(self.a.config['minimal'])
        response=conn.return_value.getresponse.return_value
        for status in (429,500,400):
            response.status=status
            self.a.delivery_result(*n.deliver(self.a.credentials(),'Synthetic','Test'))
            self.assertEqual(bool(self.a.public()['deliveryPaused']),status==400)
        restored=n.Notifications(self.path,self.cipher,{})
        self.assertIn('400',restored.public()['deliveryPaused'])
        restored.configure(restored.public(),self.hosts,300)
        self.assertIsNone(restored.public()['deliveryPaused'])


class ScheduleIntegration(unittest.TestCase):
    def test_check_only(self):
        import os
        os.environ["DEMO"] = "1"
        import app
        hosts = {name:dict(name=name, status='Current', transport='Native RPC', packages=[])
                 for name in ('idle','busy','offline','tls')}
        hosts['offline']['link'] = {'reason':'Connection timed out'}
        hosts['busy']['status'] = 'Installing'
        hosts['tls']['status'] = 'TLS error'
        with patch.object(app,'hosts',hosts), patch.object(app,'events',[]), \
                patch.object(app.workers,'submit') as submit, patch.object(app,'save'):
            self.assertEqual(len(app.scheduled_checks()),1)
            submit.assert_called_once_with(app.run,hosts['idle'])
            self.assertEqual(hosts['idle']['status'],'Checking')
