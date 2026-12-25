import unittest
from unittest.mock import patch, Mock

import maintenance as m

A, B = 'a'*64, 'b'*64
TARGETS = {A:('web','first'),B:('db','first')}
PLAN = ('before',TARGETS)
SETTINGS = dict(timeout=30,restore=True)


class MaintenanceTests(unittest.TestCase):
    def test_input(self):
        self.assertTrue(m.options(SETTINGS))
        self.assertTrue(m.options(dict(SETTINGS,timeout=120)))
        with patch.object(m.telemetry,'inventory',return_value=[A,'complete']) as inventory:
            self.assertEqual(m.change(None,[A],120),({A},True))
            self.assertIn('timeout 140 ',inventory.call_args.args[1])
            self.assertIn('stop --time 120 ',inventory.call_args.args[1])
        for invalid in (True, {}, dict(SETTINGS,timeout='30'), dict(SETTINGS,restore=1),
                        dict(SETTINGS,ids=[A])):
            self.assertFalse(m.options(invalid))
        with self.assertRaises(ValueError):
            m.change(None,[A+';'],30)

    @patch.object(m.telemetry,'boot_id',return_value='abc')
    @patch.object(m.Path,'read_text',return_value='ABC\n')
    def test_self(self,*_):
        with self.assertRaises(m.Halt):
            m.review(None)

    @patch.object(m,'boot',return_value='before')
    @patch.object(m.telemetry,'inventory')
    def test_inventory(self,inventory,_):
        line = A+' /web running first false local none'
        inventory.return_value=[line]
        with self.assertRaises(ValueError):
            m.review(None)
        for field,replacement in [('false','true'),('running','paused'),('local','task')]:
            inventory.return_value=[line.replace(field,replacement),'complete']
            with self.assertRaises(m.Halt):
                m.review(None)
        inventory.return_value=[line,B+' /db exited first false local none','complete']
        self.assertEqual(m.review(None),('before',{A:TARGETS[A]}))

    @patch.object(m,'change')
    @patch.object(m,'review',return_value=('before',{B:TARGETS[B]}))
    def test_drift(self,review,change):
        with self.assertRaises(m.Halt):
            m.prepare(None,PLAN,SETTINGS,Mock())
        change.assert_not_called()

    @patch.object(m,'review',return_value=PLAN)
    @patch.object(m,'boot',return_value='before')
    @patch.object(m,'inventory',return_value={A:('web','exited','first'),B:('db','running','first')})
    @patch.object(m,'change',return_value=({A},False))
    def test_partial_stop(self,change,*_):
        with self.assertRaises(m.Halt):
            m.prepare(None,PLAN,SETTINGS,Mock())
        change.assert_called_with(None,[A])

    @patch.object(m,'boot',return_value='after')
    @patch.object(m.time,'sleep')
    @patch.object(m.time,'monotonic',side_effect=[0,1,2,3,125])
    @patch.object(m,'inventory',side_effect=[TimeoutError(),
        {A:('web','exited','first'),B:('db','running','second','healthy')},
        {A:('web','running','second','none'),B:('db','running','second','healthy')}])
    @patch.object(m,'change')
    def test_wait_and_skip_auto_started(self,change,*_):
        m.restore(None,PLAN,'after',Mock())
        change.assert_called_once_with(None,[A])

    @patch.object(m,'boot',return_value='after')
    @patch.object(m.time,'sleep')
    @patch.object(m.time,'monotonic',side_effect=[0,1,125])
    @patch.object(m,'inventory',return_value={'c'*64:('web','exited','first'),B:('db','exited','second')})
    @patch.object(m,'change')
    def test_replaced_or_restarted(self,change,*_):
        with self.assertRaises(m.Halt):
            m.restore(None,PLAN,'after',Mock())
        change.assert_not_called()

    @patch.object(m,'boot',return_value='after')
    @patch.object(m,'inventory',return_value={'c'*64:('web','running','second','none'),B:('db','running','second','unhealthy')})
    @patch.object(m,'change')
    def test_read_only_recovery(self,change,*_):
        result=m.inspect_recovery(None,dict(before='before',names={A:'web',B:'db'}))
        self.assertTrue(result['rebooted'])
        self.assertEqual([c['status'] for c in result['containers']],
                         ['Original container missing','Running · unhealthy'])
        change.assert_not_called()

    @patch.object(m,'boot',return_value='after')
    @patch.object(m.time,'sleep')
    @patch.object(m.time,'monotonic',side_effect=[0,1,2,125])
    @patch.object(m,'inventory',side_effect=[
        {A:('web','exited','first')},{A:('web','running','second','healthy')}])
    @patch.object(m,'change',side_effect=TimeoutError)
    def test_lost_start_reply(self,change,*_):
        m.restore(None,('before',{A:TARGETS[A]}),'after',Mock())
        change.assert_called_once()


class RebootReports(unittest.TestCase):
    base = dict(kind='Reboot',status='Reboot confirmed',outcome='Completed')
    prefix = ('Stopping proxy, app, db All reviewed containers stopped. Requesting reboot. '
              'Waiting for a changed boot ID. ')

    def test_old_entry(self):
        detail = (self.prefix+'Boot ID changed. Waiting for Docker. Starting app, db '
                  'Checking container health. All reviewed containers running.')
        event = dict(self.base,detail=detail)
        self.assertEqual(m.reboot_summary(event),
                         dict(stopped=['proxy','app','db'],requested=['app','db']))
        self.assertEqual(event['detail'],detail)
        for invalid in [dict(event,outcome='Attention'),dict(event,detail=detail+' failed'),
                        dict(event,detail=detail.replace('Starting app','Starting unknown'))]:
            self.assertIsNone(m.reboot_summary(invalid))

    def test_left_to_docker(self):
        self.assertEqual(m.reboot_summary(dict(self.base,detail=self.prefix+'Automatic restore skipped.')),
                         dict(stopped=['proxy','app','db']))

    def test_known_fields_only(self):
        data = dict(stopped=['app'],requested=[],healthy=['app'])
        self.assertEqual(m.reboot_summary(dict(self.base,dockerResult=dict(data,secret='private'))),data)
        self.assertIsNone(m.reboot_summary(dict(self.base,dockerResult=dict(data,healthy=['unknown']))))
