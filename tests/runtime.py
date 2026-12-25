"""Exercise the packaged backup CLI and production entry point on synthetic tmpfs only."""
import http.client
import json
import os
from pathlib import Path
import pty
import secrets
import subprocess
import sys
import time

from cryptography.fernet import Fernet
import backup
import private_store

old,new,key = (Fernet.generate_key() for _ in range(3))
password = secrets.token_hex(20)
files = {'key':key.decode(), 'admin.hash':private_store.verifier(password),
         'notifications.json':json.dumps(dict(settings=dict(schedule='1'),next=1)),
         'state.json':json.dumps([{'lab':dict(name='Fixture',address='127.0.0.1:1',
          status='Current',transport='XML-RPC',certAttempt=int(time.time()),packages=[],token='local',
          secret=Fernet(key).encrypt(b'fixture').decode())},[]])}


def cli(args, payload, success=True):
    proc = subprocess.run([sys.executable,'backup.py',*args],input=payload,
                          capture_output=True,timeout=10)
    assert (proc.returncode==0)==success, args
    return proc.stdout


archive=backup.encrypt(old,files)
cli(['verify'],b'invalid\n'+archive,False)
rotated=cli(['rotate'],old+b'\n'+new+b'\n'+archive)
payload=new+b'\n'+rotated
assert json.loads(cli(['verify'],payload))['servers']==1
cli(['restore'],payload)
cli(['compare'],payload)
cli(['restore'],payload,False)
assert backup.unpack(new,cli(['create'],new+b'\n'))[0]==backup.unpack(new,rotated)[0]
master,slave=pty.openpty()
try:
    proc=subprocess.run([sys.executable,'backup.py','create'],input=new+b'\n',
                        stdout=slave,stderr=subprocess.PIPE,timeout=5)
    assert proc.returncode and b'Redirect' in proc.stderr
finally:
    os.close(master)
    os.close(slave)

# Simulate a process exit after stopping containers but before confirming boot.
state_path=Path('/data/state.json')
fixture,history=json.loads(state_path.read_text())
checkpoint=dict(id='interrupted',before='old',names={'a'*64:'db'},restore=True,stage='Waiting for boot')
fixture['paused']=dict(fixture['lab'],name='Paused',status='Rebooting',operation='interrupted',dockerRecovery=checkpoint)
history.append(dict(id='interrupted',server='paused',time=int(time.time()),kind='Reboot',
                    status='Rebooting',name='Paused',outcome='Running'))
private_store.write_private(state_path,json.dumps([fixture,history]))

env=dict(os.environ,MONITOR='1',KEY_FILE='/run/mm-secrets/key',
         PASSWORD_HASH_FILE='/run/mm-secrets/admin.hash')
with subprocess.Popen(sys.argv[1:],env=env) as proc:
    try:
        for _ in range(100):
            assert proc.poll() is None
            try:
                conn=http.client.HTTPConnection('127.0.0.1',8080,timeout=2)
                conn.request('GET','/healthz')
                health=conn.getresponse().status
                conn.close()
                state,events=json.loads(Path('/data/state.json').read_text())
                prefs=json.loads(Path('/data/notifications.json').read_text())
                if (health==200 and prefs.get('last') and prefs['next']>time.time()
                        and any(e['kind']=='Check' for e in events)
                        and state['lab']['status']=='Unreachable'):
                    break
            except ConnectionRefusedError:
                pass
            time.sleep(.2)
        else:
            raise AssertionError('Background schedule did not complete')
        assert state['paused']['dockerRecovery']==checkpoint
        assert [e['status'] for e in events if e['kind']=='Reboot']==['Interrupted · verify manually']
        print('Packaged CLI, Gunicorn, health and scheduled offline check passed')
    finally:
        proc.terminate()
