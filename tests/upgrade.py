"""Offline beta.2 upgrade and archive rehearsal. Use only disposable Docker volumes."""
import base64
import json
import secrets
import subprocess
import sys

# Published beta.2 multi-platform image index.
previous = 'nib101/multimin@sha256:330082617a2a125f37619ad81b3ab97cd599e38abb1d54e0f5e576370884064b'
candidate = sys.argv[1] if len(sys.argv)>1 else 'multimin-test-app'
password = secrets.token_urlsafe()
codes = [secrets.token_hex(10) for _ in range(3)]
key = base64.urlsafe_b64encode(secrets.token_bytes(32))+b'\n'
volumes = []


def docker(*args, data=b''):
    return subprocess.run(['docker',*args],input=data,stdout=subprocess.PIPE,check=True).stdout


def storage():
    mounts = []
    for dest in ('/data','/run/mm-secrets'):
        volume = docker('volume','create').decode().strip()
        volumes.append(volume)
        mounts.extend(['-v',volume+':'+dest])
    return mounts


def run(image, mounts, *args, data=b''):
    return docker('run','--pull=never','--rm','-i','--network','none','--read-only',
                  '--tmpfs','/tmp','--tmpfs','/certs','--cap-drop','ALL',
                  '--security-opt','no-new-privileges',*mounts,image,*args,data=data)


seed = """
import json,sys,pyotp,private_store,notifications,access
from cryptography.fernet import Fernet
from pathlib import Path
password,codes=json.load(sys.stdin)
key=Fernet.generate_key()
cipher=Fernet(key)
def encrypt(value):
    return cipher.encrypt(value.encode()).decode()
host=dict(name='Atlas',address='atlas.example:10000',user='fixture',secret=encrypt('synthetic'),
          token='sample',status='Current',packages=[],groups=['Lab'],tags=['DNS'],pin='ab'*32)
event=dict(id='job',server='atlas',name='Atlas',kind='Check',status='Current',time=123,outcome='Completed')
factor=dict(secret=pyotp.random_base32(),last=-1,recovery=[access.recovery_hash(c) for c in codes])
prefs=dict(notifications.DEFAULTS,reboot=False)
for name, value in {
    '/run/mm-secrets/key':key.decode(),'/run/mm-secrets/admin.hash':private_store.verifier(password),
    '/data/state.json':json.dumps([{'atlas':host},[event]]),
    '/data/access.json':json.dumps(dict(encrypted=encrypt(json.dumps(factor)))),
    '/data/notifications.json':json.dumps(dict(preferences=prefs,token=encrypt('t'*30),user=encrypt('u'*30)))
}.items():
    private_store.write_private(Path(name),value,create=True)
"""

check = """
import os,sys,json
os.environ.update(KEY_FILE='/run/mm-secrets/key',PASSWORD_HASH_FILE='/run/mm-secrets/admin.hash')
import app
password,code,upgraded=json.load(sys.stdin)
client=app.app.test_client()
def login(value):
    return client.post('/account/login',json=dict(username='admin',password=password,code=value),
                       headers={'X-Multimin':'1'})
assert login('').status_code!=200
assert login(code).status_code==200
host,=client.get('/state').json['hosts']
assert host['groups']==['Lab'] and host['tags']==['DNS'] and host['pin']=='ab'*32
assert 'secret' not in host and app.cipher.decrypt(app.hosts['atlas']['secret'].encode())==b'synthetic'
assert client.get('/activity').json[0]['id']=='job'
cfg=client.get('/notifications').json
assert cfg['stored']['token'] and cfg['stored']['user'] and not cfg['preferences']['reboot']
if upgraded:
    assert cfg['preferences']['rebootAttention'] and not cfg['preferences']['rebootDone']
assert login(code).status_code!=200
"""


def check_app(image, mounts, code):
    run(image,mounts,'python','-c',check,data=json.dumps([password,code,image==candidate]).encode())


try:
    original = storage()
    run(previous,original,'python','-c',seed,data=json.dumps([password,codes]).encode())
    check_app(previous,original,codes[0])
    archive = run(previous,original,'python','backup.py','create',data=key)
    for image in (previous,candidate):
        summary = json.loads(run(image,original,'python','backup.py','verify',data=key+archive))
        assert summary['servers']==summary['events']==summary['pins']==1 and summary['two_factor']
    check_app(candidate,original,codes[1])
    print('In-place upgrade passed with 2FA, pins, credentials, preferences and history.')
    for image,payload in ((candidate,archive),(previous,archive),
                          (candidate,run(candidate,original,'python','backup.py','create',data=key))):
        restored = storage()
        for command in ('restore','compare'):
            run(image,restored,'python','backup.py',command,data=key+payload)
        check_app(image,restored,codes[2])
    print('Beta.2 restore, rollback and candidate round trip passed.')
finally:
    for volume in volumes:
        docker('volume','rm',volume)
