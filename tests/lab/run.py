"""Run from the repository root after bash tests/lab/build.sh."""
import json
import sys
from pathlib import Path
import secrets
import subprocess
import time


def docker(*args, stdin=None):
    return subprocess.run(['docker', *args], check=True, text=True, input=stdin,
                          stdout=subprocess.PIPE).stdout.strip()


network = 'mm-test-' + secrets.token_hex(5)
containers = []
targets = ['one', 'two']
password = secrets.token_hex(20)
client = """
import base64, http.client, json, os, sys
conn = http.client.HTTPConnection('localhost',8080)
headers = {'Content-Type':'application/json','X-Multimin':'1'}
from pathlib import Path
cookie = Path('/tmp/lab-cookie')
if not cookie.exists():
    conn.request('POST','/account/login',json.dumps(dict(username='admin',password=os.environ['PASSWORD'])),headers)
    login = conn.getresponse()
    assert login.status == 200
    cookie.write_text(login.getheader('Set-Cookie').split(';')[0])
    login.read()
headers['Cookie'] = cookie.read_text()
# Docker exec can leave stdin open. Each fixture request is a single JSON line.
body = sys.stdin.readline().strip()
conn.request('POST' if body else 'GET','/action' if body else '/state',body,headers)
r=conn.getresponse()
assert r.status in (200,204), r.status
print(r.read().decode())
"""


def api(**data):
    raw = docker('exec', '-i', network, 'python', '-c', client,
                 stdin=(json.dumps(data) if data else '')+'\n')
    if raw:
        return json.loads(raw)['hosts']


def wait():
    for _ in range(100):
        hosts = api()
        if not any(h['status'] in ('Checking', 'Installing','Rebooting','Renewing') for h in hosts):
            print([(h['name'], h['status'], h['packages']) for h in hosts], flush=True)
            return hosts
        time.sleep(1)
    raise TimeoutError()


def verify(expected):
    for name, versions in zip(targets, expected, strict=True):
        installed = docker('exec', network+'-'+name, 'dpkg-query', '-W',
                           '-f=${Version}', 'mm-alpha', 'mm-beta', 'mm-gamma')
        print(name, installed, flush=True)
        assert installed == versions, (name, installed, versions)


def install(hosts, indexes):
    api(op='install', ids=[h['id'] for h in hosts],
        tokens={h['id']: h['token'] for h in hosts},
        picks={h['id']: picks for h, picks in zip(hosts, indexes, strict=True)})


if len(sys.argv)>2:
    raise SystemExit('Usage: python3 tests/lab/run.py [local-image]')
image = sys.argv[1] if len(sys.argv)==2 else 'multimin-test-app'
if len(sys.argv)==1:
    docker('build','-t',image,'.')
image = docker('image','inspect','--format','{{.Id}}',image)
docker('network', 'create', '--internal', network)
try:
    pins = {}
    for name in targets:
        node = network+'-'+name
        containers.append(docker('run', '-d', '--network', network, '--name', node,
                                 '--network-alias', name, 'multimin-webmin-fixture'))
        docker('exec', '-i', node, 'chpasswd', stdin='root:'+password+'\n')
        # Use a marker in place of a real reboot and a lab-only boot ID.
        docker('exec',node,'sh','-ec', '''
        cp /proc/sys/kernel/random/boot_id /tmp/lab-boot
        echo '#!/bin/sh' > /tmp/mock-reboot
        echo 'cat /proc/sys/kernel/random/uuid > /tmp/lab-boot' >> /tmp/mock-reboot
        chmod 700 /tmp/mock-reboot
        sed -i 's|^reboot_command=.*|reboot_command=/tmp/mock-reboot|' /etc/webmin/init/config
        grep -qx 'reboot_command=/tmp/mock-reboot' /etc/webmin/init/config
        ''')
        # Use a known DNS subject for the later rotation and rollback test.
        docker('exec', node, 'sh', '-ec', '''
        umask 077
        openssl req -x509 -newkey rsa:2048 -nodes -days 7 -subj "/C=US/ST=Example/L=Town/O=Lab/OU=Test/CN=$1/emailAddress=ops@example.org" \
          -keyout /tmp/test.key -out /tmp/test.crt 2>/dev/null
        cat /tmp/test.key /tmp/test.crt > /etc/webmin/miniserv.pem
        ''', 'fixture', name)
        docker('exec', node, '/etc/webmin/start')
        pins[name] = docker('exec', node, 'openssl', 'x509', '-in', '/etc/webmin/miniserv.pem',
                            '-noout', '-fingerprint', '-sha256').split('=')[-1]
    containers.append(docker('run', '-d', '--network', network, '--name', network,
                             '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
                             '--pids-limit=128', '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m',
                             '--tmpfs=/data:rw,noexec,nosuid,nodev,uid=10001,mode=0700',
                             '-e', 'KEY='+secrets.token_urlsafe(32)+'=', '-e', 'PASSWORD='+password,
                             '-e','MONITOR=1','-e','PYTHONPATH=/app',
                             '-v',str(Path('tests/lab/boot_fixture.py').resolve())+':/boot_fixture.py:ro',
                             '-e','GUNICORN_CMD_ARGS=--config=/boot_fixture.py',
                             image))
    time.sleep(2)
    def feature(route, data):
        raw = docker('exec','-i',network,'python','-c',
                     client.replace("'/action'",repr(route)).replace('200,204','200,202,204'),
                     stdin=json.dumps(data)+'\n')
        return json.loads(raw) if raw else None

    verify(['111','111'])
    for name in targets:
        api(op='add', name=name, address=name, user='root', password=password)
    hosts = wait()
    for h in hosts:
        assert h['name'] in targets and h['certificate']['pin'] == pins[h['name']]
        info = feature('/certificate/'+h['id'], {})
        api(op='trust', ids=[h['id']], pin=info['pin'], inspection=info['inspection'],
            confirm=h['address'],verified=pins[h['name']])
    hosts = wait()
    packages = ['mm-alpha 2', 'mm-beta 2', 'mm-gamma 2']
    assert len(hosts)==2 and all(h['packages']==packages for h in hosts)
    feature('/metrics', {})
    for _ in range(35):
        hosts = api()
        if all('metrics' in h for h in hosts):
            break
        time.sleep(1)
    print('Metrics', [h.get('metrics') for h in hosts], flush=True)
    assert all(h['metrics']['uptime'] and h['metrics']['kernel'] and
               0<=h['metrics']['disk']<=100 and h['metrics']['services']['webmin']=='Running'
               for h in hosts)
    # A paused Webmin accepts TCP but never completes its TLS handshake.
    node = network+'-two'
    docker('pause',node)
    try:
        feature('/metrics', {})
        for _ in range(25):
            offline = api()
            if offline[1].get('link',{}).get('reason'):
                break
            time.sleep(1)
        assert offline[1]['link']['reason']=='Connection timed out'
        assert offline[1]['metrics']==hosts[1]['metrics']
        assert not offline[0]['link'].get('reason')
        print('Outage isolated, previous metrics preserved',flush=True)
    finally:
        docker('unpause',node)
    # Wait for the real background cycle without triggering a manual retry.
    for _ in range(100):
        hosts = api()
        if not hosts[1]['link'].get('reason') and hosts[1]['status']=='Updates available':
            break
        time.sleep(1)
    assert not hosts[1]['link'].get('reason') and hosts[1]['packages']==packages
    print('Reconnected with fresh update list',flush=True)
    assert docker('inspect','--format','{{.State.Health.Status}}',network)=='healthy'
    install(hosts[:1], [[1]])
    hosts = wait()
    verify(['121','111'])
    comparison = feature('/compare', dict(ids=[h['id'] for h in hosts],package='mm-beta'))
    assert [comparison[h['id']] for h in hosts] == ['2','1']
    assert hosts[0]['packages']==packages[::2] and hosts[1]['packages']==packages
    install(hosts, [[0,1],[0,1,2]])
    hosts = wait()
    verify(['222','222'])
    assert all(h['status']=='Current' and not h['packages'] for h in hosts)
    ids = [h['id'] for h in hosts]
    plan = feature('/reboot/review',dict(ids=ids))
    feature('/reboot/confirm',dict(ids=ids,nonce=plan['nonce'],confirm=plan['phrase']))
    hosts = wait()
    history = json.loads(docker('exec', network, 'python', '-c',
                                client.replace("'/state'", "'/activity'"), stdin='\n'))
    assert [e['status'] for e in history if e['kind']=='Connection']==['Reconnected','Unreachable']
    installs = [event for event in history if event['kind']=='Install']
    assert sum(e['status']=='Reboot confirmed' for e in history)==2
    assert len(installs)==3 and all(e['outcome']=='Verified' for e in installs)
    assert [p['name'] for p in installs[-1]['packages']]==['mm-beta']
    assert all(p['previous']=='1' and p['installed']=='2'
               for e in installs for p in e['packages'])
    for name in targets:
        docker('exec','-i',network+'-'+name,'sh','-ec',
               'cat >/usr/bin/docker && chmod 755 /usr/bin/docker',
               stdin=Path('tests/lab/docker-fixture.sh').read_text())
    settings = dict(restore=True,timeout=30)
    plan = feature('/reboot/review',dict(ids=ids,docker=settings))
    assert plan['containers']==[['lab'],['lab']]
    feature('/reboot/confirm',dict(ids=ids,docker=settings,nonce=plan['nonce'],confirm=plan['phrase']))
    hosts = wait()
    assert all(h['status']=='Current' for h in hosts), [h['status'] for h in hosts]
    for name in targets:
        docker('exec',network+'-'+name,'test','-f','/tmp/restored')
    history = json.loads(docker('exec',network,'python','-c',
                                client.replace("'/state'", "'/activity'"),stdin='\n'))
    assert [e['dockerResult'] for e in history if 'dockerResult' in e]==[
        dict(stopped=['lab'],requested=['lab'],healthy=[]) for _ in targets]
    print('Verified assisted reboot on both simulated Docker hosts.',flush=True)
    first = hosts[0]
    node = network+'-one'
    docker('exec',node,'touch','/tmp/refuse-stop')
    request = dict(ids=[first['id']],docker=settings)
    plan = feature('/reboot/review',request)
    feature('/reboot/confirm',dict(request,nonce=plan['nonce'],confirm=plan['phrase']))
    failed = wait()[0]
    assert failed['status']=='Reboot cancelled'
    recovery = dict(id=first['id'],operation=failed['dockerReview']['id'])
    api(op='scan',ids=[first['id']])
    assert wait()[0]['dockerReview']==failed['dockerReview']
    report = feature('/docker-recovery/check',recovery)
    assert report==dict(rebooted=False,containers=[dict(name='lab',status='Running')]),report
    feature('/docker-recovery/confirm',dict(recovery,confirm='REVIEWED'))
    assert 'dockerReview' not in api()[0]
    print('Failed stop, unchanged boot, persistent reminder and review passed',flush=True)
    cert = feature('/certificate/'+first['id'], {})
    assert cert['pin']==pins['one']
    feature('/renew/'+first['id'], dict(pin=cert['pin'],inspection=cert['inspection'],confirm=first['address'],country='US'))
    rotated = wait()[0]
    assert rotated['status']=='Renewed · check updates' and rotated['pin']!=pins['one']
    assert feature('/certificate/'+first['id'], {})['pin']==rotated['pin']
    for pem in ('/etc/webmin/miniserv.pem',rotated['backup']):
        mode = docker('exec',node,'stat','-c','%u:%a','--',pem)
        print('Certificate file ownership and mode',mode,flush=True)
        assert mode in ('0:600','0:400')
    # Restore only the disposable node and check the actual TLS endpoint.
    docker('exec',node,'cp','--',rotated['backup'],'/etc/webmin/miniserv.pem')
    docker('exec',node,'/etc/webmin/restart')
    time.sleep(3)
    assert feature('/certificate/'+first['id'], {})['pin']==pins['one']
    print('Certificate rotation and rollback verified')
    reverted=feature('/certificate/'+first['id'],{})
    api(op='trust',ids=[first['id']],pin=reverted['pin'],inspection=reverted['inspection'],
        confirm=first['address'],verified=pins['one'])
    assert wait()[0]['status']=='Current'
    api(op='unpin',ids=[first['id']],confirm=first['address'],pin=pins['one'])
    unpinned=wait()[0]
    assert unpinned['status']=='TLS error' and not unpinned.get('pin')
    print('Replacement trust and standard TLS restoration verified')
    # Make a fresh, expired certificate on the disposable second node.
    second = hosts[1]
    node = network+'-two'
    docker('exec',node,'sh','-ec','''
    umask 077
    openssl x509 -in /tmp/test.crt -signkey /tmp/test.key -days -1 -out /tmp/old.crt
    cat /tmp/test.key /tmp/old.crt >/etc/webmin/miniserv.pem
    /etc/webmin/restart
    ''')
    time.sleep(3)
    pin=docker('exec',node,'openssl','x509','-in','/etc/webmin/miniserv.pem','-noout',
               '-fingerprint','-sha256').split('=')[-1]
    info=feature('/certificate/'+second['id'],{})
    assert info['validity']=='expired' and info['pin']==pin
    feature('/renew/'+second['id'],dict(pin=pin,inspection=info['inspection'],confirm=second['address'],
                                        verified=pin,country='US'))
    renewed=wait()[1]
    assert renewed['status']=='Renewed · check updates' and renewed['pin']!=pin
    print('Expired recovery verified')
    print('PASS')
except Exception:
    for cid in containers:
        docker('logs','--tail','10',cid)
    raise
finally:
    for cid in containers:
        docker('rm','-f',cid)
    docker('network','rm',network)
