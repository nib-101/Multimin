import errno
import rpc_limits
import perimeter
from flask.json.provider import DefaultJSONProvider
import socket
import telemetry
import maintenance
import notifications
import releases
import certificates
import native
from datetime import datetime, timezone, timedelta
from cryptography import x509
from cryptography.hazmat.primitives import hashes
import base64
import hmac
import http.client
import json
import os
import re
import secrets
import ssl
import threading
import time
import xmlrpc.client as rpc
from xml.parsers import expat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import private_store
import access
from flask import Flask, request, abort, g

class StrictJSON(DefaultJSONProvider):
    def dumps(self, obj, **kwargs):
        return super().dumps(obj, **dict(kwargs, allow_nan=False))


app = Flask(__name__)
app.json = StrictJSON(app)
app.config['MAX_CONTENT_LENGTH'] = 65536
demo = os.getenv('DEMO') == '1'
lock = threading.Lock()
workers = ThreadPoolExecutor(6)
path = Path('/data/state.json')
hosts = {}
events = []
busy = {'Checking', 'Installing', 'Renewing', 'Rebooting'}


def save():
    if not demo:
        private_store.write_private(path,json.dumps([hosts,events], allow_nan=False))


def legacy_event(item):
    if isinstance(item, dict):
        return item
    timestamp, name, status = item
    return dict(time=timestamp, name=name, status=status, kind='Legacy',
                outcome='Legacy', packages=[], id=secrets.token_hex(8))


def record(h, status, *, selection=None, audit=None, detail=None, docker_result=None):
    now = int(time.time())
    h.pop('rebootStage',None)
    h.update(status=status, timestamp=now)
    active = h.pop('operation', None)
    entry = next((e for e in events if e['id'] == active), None) if active else None
    if entry:
        events.remove(entry)
        entry['duration'] = max(0, now-entry['time'])
    else:
        kind = {'Installing':'Install', 'Checking':'Check', 'Renewing':'Certificate', 'Rebooting':'Reboot'}.get(status, 'Server')
        entry = dict(id=secrets.token_hex(12), name=h['name'], address=h.get('address'),
                     server=next((k for k,v in hosts.items() if v is h), None),
                     kind=kind, packages=[{'name':p.partition(' ')[0], 'target':p.partition(' ')[2]}
                                          for p in selection or []])
    outcome = 'Completed'
    if status in busy:
        h['operation'] = entry['id']
        outcome = 'Running'
    elif status not in ('Reboot confirmed','Current','Updates available','Renewed · check updates',
                        'Removed','Certificate trusted','Standard TLS restored'):
        outcome = 'Attention'
    if audit:
        entry.update(audit)
        if outcome == 'Completed':
            if all(p.get('verified') for p in audit['packages']):
                outcome = 'Verified'
            else:
                outcome = 'Attention'
                detail = 'Some installed versions could not be confirmed. Check Webmin before retrying.'
    if status in ('Current', 'Updates available'):
        entry.update(reboot=h.get('reboot'), remaining=len(h['packages']))
    if detail:
        entry['detail'] = detail
    if demo and entry['kind']=='Reboot':
        entry['simulated'] = True
    if docker_result:
        entry['dockerResult'] = docker_result
    entry.update(time=now, status=status, outcome=outcome)
    append_event(entry)
    save()
    if not demo:
        try:
            alerts.operation(entry.get('server'),h,entry)
            alerts.save()
        except Exception as exc:
            app.logger.warning('Notification tracking failed (%s)',type(exc).__name__)


def append_event(entry):
    events.insert(0, entry)
    # Preserve in-flight jobs even if the history fills during an operation.
    if len(events) > 5000:
        for i in range(len(events)-1, -1, -1):
            if events[i]['outcome'] != 'Running':
                events.pop(i)
                break


admin = cipher = None
if not demo:
    admin,cipher = private_store.load_credentials(os.environ)
    private_store.private_directory(path.parent)
alerts = notifications.Notifications(None if demo else path.with_name('notifications.json'),
                                     cipher, {} if demo else None)

def demo_certificate(days, self_signed=True):
    now = datetime.now(timezone.utc)
    return dict(pin=secrets.token_bytes(32).hex(':').upper(), checked=int(now.timestamp()),
                starts=(now-timedelta(days=365 if days<365 else 0)).isoformat(timespec='seconds'),
                expires=(now+timedelta(days=days)).isoformat(timespec='seconds'),
                validity='expired' if days<=0 else 'valid', selfSigned=self_signed)


demo_containers = {'reverse-proxy':'Healthy', 'postgres':'Running', 'backup':'Exited'}


def demo_metrics(n,boot,services):
    now = int(time.time())
    return dict(cpu=n*6, memory=n*12, disk=25+n*7, os='Debian 12', kernel='6.1',
                boot=boot, uptime=now-boot, checked=now, services={s:'Running' for s in services})


if demo:
    if path.exists() or path.with_name('access.json').exists() or path.with_name('notifications.json').exists():
        raise RuntimeError('Demo requires an empty data directory')
    for i, (name, count) in enumerate(zip(
            ['Atlas', 'Orion', 'Nova', 'Kepler', 'Vega', 'Lyra'], [12, 0, 5, 0, 3, 0])):
        cert = demo_certificate([12,-3,85,150,210,300][i], i%3!=2)
        hosts[str(i)] = dict(certificate=cert, pin=cert['pin'] if cert['selfSigned'] else None,
            name=name, address=name.lower()+'.example:10000', reboot=i==0,
            demoBoot=int(time.time())-(i+1)*91800,
            security=['package-1'] if count else [],
            packages=['package-'+str(n+1) for n in range(count)],
            status='Updates available' if count else 'Current',
            timestamp=int(time.time())-120*i, token=str(i))
else:
    hosts, events = private_store.read_json(path, ({}, []))
    private_store.validate_key(cipher, hosts, alerts.data)
    alerts.clean_hosts(hosts)
    events = [legacy_event(item) for item in events]
    for host in hosts.values():
        if host['status'] in busy:
            record(host, 'Interrupted · verify manually')


sessions = None if demo else access.Access(admin,cipher,path.with_name('access.json'),
                                          bool(perimeter.origin) or os.getenv('SECURE_COOKIES')=='1')


@app.before_request
def authorize():
    if request.endpoint=='health':
        return
    perimeter.check()
    if request.method == 'POST':
        if request.headers.get('X-Multimin') != '1':
            abort(403)
        if request.is_json and not isinstance(request.get_json(),dict):
            abort(400)
    if demo or request.endpoint=='favicon':
        return
    if request.endpoint=='static' and request.view_args.get('filename') in (
            'login.js','factor.js','style.css','sky.svg','rose.svg','lagoon.svg','amber.svg','multimin.png'):
        return
    if request.endpoint=='account' and request.view_args.get('op') in ('login','options','resume'):
        return
    g.session = sessions.current()
    if g.session is None:
        if request.endpoint=='index':
            return app.send_static_file('login.html')
        abort(401)
    if request.method=='POST':
        sensitive = request.endpoint in ('renew','set_notifications','test_notification')
        if request.endpoint=='account' and request.view_args['op'] in ('policy','revoke'):
            sensitive = True
        if request.endpoint=='action':
            data = request.get_json()
            if not isinstance(data,dict):
                abort(400)
            sensitive = data.get('op') in ('add','remove','install','trust','unpin')
        if request.endpoint in ('reboot','manage_history','docker_recovery'):
            sensitive = request.view_args['step']=='confirm'
        if sensitive and time.monotonic()-g.session.get('verified',0)>=600:
            return 'Confirm your identity',403,{'X-Multimin-Verify':'1',
                    'X-Multimin-Factor':'1' if sessions.factor else '0'}


@app.post('/account/<op>')
def account(op):
    if demo:
        abort(404)
    return sessions.handle(op)


@app.after_request
def headers(response):
    if (request.endpoint=='account' and request.view_args.get('op') in
            ('login','policy','revoke','verify','enroll','enable','disable','logout','logout-all')):
        outcome = 'throttled' if response.status_code==429 else 'accepted' if response.status_code<300 else 'denied'
        app.logger.warning('Account event %s %s',request.view_args['op'],outcome)
    response.headers.update({'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff', 'Referrer-Policy':'no-referrer',
        'Content-Security-Policy': "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"})
    return response


@app.get('/favicon.ico')
@app.get('/multimin-d744ca38.png')
def favicon():
    return app.send_static_file('multimin.png')


@app.get('/')
def index():
    return app.send_static_file('index.html')


def public_fields(value, names):
    return {k:value[k] for k in names.split() if k in value}


def public_host(key, host):
    result = public_fields(host, 'name address groups tags services containers packages security '
                                'status timestamp token transport reboot pin expected backup renewalError')
    for section,fields in (
            ('certificate','checked starts expires pin validity selfSigned error'),
            ('link','seen checked since reason'),
            ('metrics','cpu memory disk os kernel uptime boot services containers checked error')):
        if isinstance(host.get(section),dict):
            result[section] = public_fields(host[section],fields)
    if demo and 'demoBoot' in host and host.get('status')!='Rebooting':
        metrics = demo_metrics(int(key)+1,host['demoBoot'],host.get('services',['webmin']))
        if host.get('containers'):
            metrics['containers'] = {n:demo_containers.get(n,'Missing') for n in host['containers']}
        result['metrics'] = metrics
    if host.get('status')=='Rebooting':
        result['rebootStage'] = host.get('rebootStage','Rebooting…')
    if host.get('dockerRecovery') and host.get('status')!='Rebooting':
        checkpoint = host['dockerRecovery']
        result['dockerReview'] = dict(id=checkpoint['id'],names=list(checkpoint['names'].values()),
                                      stage=checkpoint['stage'],restore=checkpoint['restore'])
    return dict(result,id=key)


def public_event(e):
    result = public_fields(e,'id server name address time duration kind status outcome detail '
                            'securityOnly simulated reported remaining reboot')
    summary = maintenance.reboot_summary(e)
    if summary:
        result['dockerResult'] = summary
    result['packages'] = [public_fields(p,'name previous target installed verified')
                          for p in e.get('packages',[])]
    return result


@app.get('/activity')
def activity():
    with lock:
        return app.json.response([public_event(e) for e in events])


@app.get('/state')
def state():
    with lock:
        return app.json.response(demo=demo,refreshing=list(refreshing),
                                 hosts=[public_host(k,h) for k,h in hosts.items()])


RETENTION = (0,7,30,90,180,365)


def completed_ids(scope, days, now):
    return {e['id'] for e in events if e['outcome']!='Running'
            and (scope=='all' or scope==e.get('server'))
            and (not days or e['time'] < now-days*86400)}


def discard_history(ids):
    if not ids:
        return
    kept = [e for e in events if e['id'] not in ids or e['outcome']=='Running']
    if not demo:
        private_store.write_private(path,json.dumps([hosts,kept], allow_nan=False))
    events[:] = kept


def expire_history():
    days = alerts.data.get('historyDays',0)
    if type(days) is int and days in RETENTION and days:
        discard_history(completed_ids('all',days,time.time()))


@app.get('/privacy')
def privacy():
    with lock:
        names = {key:h['name'] for key,h in hosts.items()}
        for e in events:
            if e.get('server'):
                names.setdefault(e['server'],e['name']+' (removed)')
        return dict(days=alerts.data.get('historyDays',0),total=len(events),servers=names)


@app.post('/privacy/<step>')
def manage_history(step):
    if demo:
        abort(403)
    data = request.get_json()
    if not isinstance(data,dict):
        abort(400)
    with lock:
        current = alerts.data.get('historyDays',0)
        now = time.monotonic()
        if step=='review':
            scope,days,auto = data.get('scope'),data.get('days'),data.get('automatic')
            if (not isinstance(scope,str) or type(days) is not int or days not in RETENTION
                    or type(auto) is not bool or (auto and scope!='all')):
                abort(400)
            ids = set() if auto and not days else completed_ids(scope,days,time.time())
            nonce = secrets.token_urlsafe(24)
            phrase = f'DELETE {len(ids)}' if ids else 'APPLY'
            g.session['cleanup'] = (nonce,now+120,current,auto,days,ids,phrase)
            return dict(nonce=nonce,count=len(ids),phrase=phrase)
        if step!='confirm':
            abort(404)
        plan = g.session.pop('cleanup',None)
        if (not plan or plan[0]!=data.get('nonce') or plan[1]<=now or current!=plan[2]
                or plan[6]!=data.get('confirm')):
            return 'Review the cleanup again before applying it.',409
        _,_,_,auto,days,ids,_ = plan
        if auto:
            alerts.data['historyDays'] = days
            try:
                alerts.save()
            except OSError:
                alerts.data['historyDays'] = current
                raise
        before = len(events)
        discard_history(ids)
        return dict(deleted=before-len(events),days=alerts.data.get('historyDays',0))


def peer_info(sock, *, inspect_only=False):
    cert = x509.load_der_x509_certificate(sock.getpeercert(binary_form=True))
    now = datetime.now(timezone.utc)
    validity = ('expired' if now > cert.not_valid_after_utc else
                'future' if now < cert.not_valid_before_utc else 'valid')
    if not inspect_only and validity != 'valid':
        raise ssl.CertificateError('Certificate outside validity period')
    return dict(pin=cert.fingerprint(hashes.SHA256()).hex(':').upper(),
                subject=cert.subject.rfc4514_string(),
                validity=validity, starts=cert.not_valid_before_utc.isoformat(),
                expires=cert.not_valid_after_utc.isoformat())


def pin_context():
    # Authentication is by exact certificate digest on the same TLS socket.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, address, pin, recovery=False):
        self.recovery = recovery
        super().__init__(address, context=pin_context(), timeout=900)
        self.pin = pin

    def connect(self):
        super().connect()
        try:
            info = peer_info(self.sock, inspect_only=self.recovery)
            if self.recovery and info['validity'] != 'expired':
                raise ssl.CertificateError('Recovery requires expired certificate')
            if not hmac.compare_digest(info['pin'], self.pin):
                raise ssl.CertificateError('Certificate changed')
        except Exception:
            self.close()
            raise



def inspect_address(address):
    conn = http.client.HTTPSConnection(address, context=pin_context(), timeout=8)
    with rpc_limits.connected(conn, address, 8):
        return certificates.describe(x509.load_der_x509_certificate(conn.sock.getpeercert(True)))


def connection_issue(exc):
    if isinstance(exc, socket.gaierror):
        return 'DNS lookup failed'
    if isinstance(exc, ConnectionRefusedError):
        return 'Connection refused'
    if isinstance(exc, TimeoutError):
        return 'Connection timed out'
    if isinstance(exc, ConnectionError):
        return 'Connection lost'
    if isinstance(exc, OSError) and exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return 'No route to server'
    return None


def unreachable(h):
    return bool(h.get('link', {}).get('reason'))


def link_result(h, reason=None):
    """Under lock. Keep connectivity independent of operation status and history."""
    now = int(time.time())
    link = h.setdefault('link', {})
    was_down = unreachable(h)
    link['checked'] = now
    if reason:
        if not was_down:
            prior = h.get('metrics', {})
            if not prior.get('error') and prior.get('checked'):
                link.setdefault('seen', prior['checked'])
            link['since'] = now
            h['token'] = secrets.token_hex()
        link['reason'] = reason
    else:
        link['seen'] = now
        link.pop('reason', None)
    if was_down == bool(reason):
        return
    event = dict(id=secrets.token_hex(12), time=now, name=h['name'], address=h.get('address'),
                 server=next((k for k,v in hosts.items() if v is h), None),
                 packages=[], kind='Connection', status='Unreachable' if reason else 'Reconnected',
                 outcome='Attention' if reason else 'Completed')
    if reason:
        event['detail'] = reason
    else:
        event['duration'] = max(0, now-link.pop('since',now))
    append_event(event)


def retry_link(key, h):
    """Probe TLS without credentials. Never replay a write after a disconnect."""
    try:
        info = inspect_address(h['address'])
    except Exception as exc:
        info = None
        reason = connection_issue(exc) or 'TLS handshake failed'
    with lock:
        refreshing.discard(key)
        if hosts.get(key) is not h or not unreachable(h) or h['status'] in busy:
            return
        if info is None:
            link_result(h, reason)
        else:
            h['certificate'] = info
            link_result(h)
            if h['status'] in ('Current','Updates available','Check failed','Unreachable'):
                if info['validity']!='valid' or (h.get('pin') and h['pin']!=info['pin']):
                    record(h, 'TLS error')
                else:
                    record(h, 'Checking')
                    workers.submit(run, h)
        save()


def inspect_host(h):
    token = h.get('token')
    try:
        info = inspect_address(h['address'])
    except Exception as exc:
        info = dict(error=connection_issue(exc) or 'Unable to read certificate', checked=int(time.time()))
        with lock:
            if not any(item is h for item in hosts.values()):
                return info
            if h['status'] not in busy and connection_issue(exc):
                link_result(h, info['error'])
            h['certAttempt'] = info['checked']
            save()
        return info
    with lock:
        if (any(item is h for item in hosts.values()) and h['status'] != 'Renewing'
                and h.get('token') == token):
            h['certificate'] = info
            save()
    return info


@app.post('/certificate/<host_id>')
def certificate(host_id):
    with lock:
        if demo or host_id not in hosts:
            abort(404)
        h = hosts[host_id]
    info = inspect_host(h)
    if 'error' in info:
        return info['error'],400
    with lock:
        if hosts.get(host_id) is not h or h.get('certificate')!=info:
            abort(409)
        nonce = secrets.token_urlsafe(24)
        g.session['inspections'][host_id] = (time.monotonic()+300,nonce,h['address'],
                                             h.get('pin'),info['pin'])
        return dict(info,inspection=nonce)


def inspected(key,h,data):
    challenge = g.session['inspections'].get(key)
    if not challenge or challenge[0]<=time.monotonic():
        return False
    return (challenge[1:]==(data.get('inspection'),h['address'],h.get('pin'),data.get('pin'))
            and data.get('confirm')==h['address']
            and h.get('certificate',{}).get('pin')==data.get('pin'))


def proof_matches(data, pin):
    value = str(data.get('verified','')).strip().upper().replace(':','')
    return hmac.compare_digest(value.encode(),pin.replace(':','').encode())


if demo:
    @app.post('/demo/renew/<key>')
    def simulate_renewal(key):
        data = request.get_json()
        with lock:
            h = hosts.get(key)
            if not demo or not h or h['status'] in busy:
                abort(409)
            c = h['certificate']
            if not c['selfSigned'] or c['pin'] != data.get('pin'):
                return 'Inspect the certificate again.',409
            if data.get('confirm') != h['address']:
                return 'Type the exact example address.',400
            if c['validity']=='expired' and not proof_matches(data,c['pin']):
                return 'Copy the fingerprint from the simulated console.',400
            replacement = demo_certificate(1825)
            h.update(certificate=replacement, pin=replacement['pin'])
            append_event(dict(id=secrets.token_hex(12), time=int(time.time()), name=h['name'],
                              address=h['address'], server=key, simulated=True, kind='Certificate',
                              status='Certificate renewed', outcome='Completed',
                              detail='Simulated replacement verified. Expires '+replacement['expires'][:10]))
            return '',204


def trust_certificate(data):
    ids = data.get('ids')
    if demo or not isinstance(ids,list) or len(ids)!=1 or not isinstance(ids[0],str):
        abort(400)
    key = ids[0]
    with lock:
        h = hosts.get(key)
        if not h or h['status'] in busy or not inspected(key,h,data):
            return 'Inspect the certificate again and confirm the address.',409
        pending = h.get('expected')
        if pending and (data.get('resolve') is not True or
                        data.get('pin') not in (pending,h.get('priorPin',h.get('pin')))):
            return 'Inspect the certificate again and confirm the address.',409
        if not proof_matches(data,data['pin']):
            return 'The independent SHA-256 fingerprint does not match.',400
    # No credentials are sent during this second handshake.
    try:
        live = inspect_address(h['address'])
    except Exception:
        return 'Could not verify the active certificate. Inspect again.',409
    with lock:
        if (hosts.get(key) is not h or h['status'] in busy or h.get('expected')!=pending
                or not inspected(key,h,data) or live['validity']!='valid' or live['pin']!=data['pin']):
            return 'The certificate or server changed. Inspect again.',409
        del g.session['inspections'][key]
        if pending:
            for field in ('expected','priorPin','renewalError'):
                h.pop(field,None)
        h.update(pin=live['pin'],certificate=live,token=secrets.token_hex())
        record(h,'Certificate trusted')
        record(h,'Checking')
        workers.submit(run,h)
    return '',204


readers = ThreadPoolExecutor(4)
refreshing = set()
challenges = {}


def rpc_post(h):
    return lambda body: post(h, '/rpc.cgi', body, 12)


def sample_host(key, h):
    token = h.get('token')
    issue = None
    services = h.get('services', ['webmin'])
    containers = h.get('containers', [])
    try:
        if demo:
            n = int(key)+1
            stats = demo_metrics(n,h['demoBoot'],services)
        else:
            stats = telemetry.collect(rpc_post(h), services)
        if containers:
            stats['containers'] = ({n:demo_containers.get(n,'Missing') for n in containers}
                                   if demo else telemetry.container_sample(rpc_post(h), containers))
    except Exception as exc:
        issue = connection_issue(exc)
        stats = dict(error=type(exc).__name__)
    with lock:
        refreshing.discard(key)
        if hosts.get(key) is h and h['status'] not in busy and h.get('token')==token:
            if services != h.get('services',['webmin']) or containers != h.get('containers',[]):
                schedule_metrics([key])
                return
            if issue:
                link_result(h, issue)
            else:
                if 'error' not in stats:
                    link_result(h)
                h['metrics'] = dict(stats, checked=int(time.time()))
            save()


def scheduled_read(task, key, host):
    try:
        task(key, host)
    except Exception:
        with lock:
            refreshing.discard(key)
            app.logger.warning('Background server check failed')


def schedule_metrics(keys):
    for key in keys:
        h = hosts[key]
        if key in refreshing or h['status'] in busy:
            continue
        if unreachable(h):
            readers.submit(scheduled_read, retry_link, key, h)
            refreshing.add(key)
        elif (
                (demo or h.get('transport') == 'Native RPC') and h['status'] not in
                ('TLS error','RPC access denied','Renewal stopped','Verify certificate','Check failed')):
            readers.submit(scheduled_read, sample_host, key, h)
            refreshing.add(key)


@app.post('/retry/<key>')
def retry(key):
    with lock:
        h = hosts.get(key)
        if not h or not unreachable(h) or h['status'] in busy:
            return 'Server state changed. Refresh and try again.', 409
        schedule_metrics([key])
    return '', 202


@app.post('/metrics')
def metrics():
    with lock:
        schedule_metrics(hosts)
    return '', 202





@app.post('/discover/<key>')
def discover(key):
    with lock:
        if key not in hosts:
            abort(404)
        h = hosts[key].copy()
        if demo:
            return dict(services=['cron','docker','nginx','ssh','webmin'], containers=demo_containers)
        if (unreachable(h) or h.get('transport') != 'Native RPC' or
                h['status'] in busy | {'TLS error','RPC access denied','Renewal stopped','Verify certificate'}):
            return 'Discovery needs an idle server with trusted native Webmin access.', 409
    send = rpc_post(h)
    try:
        services = telemetry.discover_services(send)
    except Exception:
        services = []
    containers, error = telemetry.docker_states(send)
    return dict(services=services, containers=containers or {}, dockerError=error)


@app.post('/labels/<key>')
def labels(key):
    data = request.get_json()
    cleaned = {}
    label = (r'[\w][\w .-]{0,39}', 20)
    fields = dict(groups=label, tags=label, services=(telemetry.SERVICE,8),
                  containers=(telemetry.CONTAINER,128))
    for field, (pattern, limit) in fields.items():
        if field == 'containers' and field not in data:
            continue
        values = data.get(field, [])
        if (not isinstance(values,list) or len(values) > limit
                or not all(isinstance(v,str) and re.fullmatch(pattern,v) for v in values)):
            return 'Invalid '+field, 400
        cleaned[field] = list(dict.fromkeys(values))
    with lock:
        if key not in hosts:
            abort(404)
        h = hosts[key]
        changed = h.get('services',['webmin']) != cleaned['services']
        changed |= 'containers' in cleaned and h.get('containers',[]) != cleaned['containers']
        h.update(cleaned)
        if changed:
            h.pop('metrics', None)
            schedule_metrics([key])
        save()
    return '', 204


@app.post('/compare')
def compare():
    data = request.get_json()
    name = data.get('package','')
    if not isinstance(name,str) or not re.fullmatch(r'[a-z0-9][a-z0-9+.:-]{0,150}',name):
        return 'Enter an exact package name', 400
    with lock:
        keys = data.get('ids')
        if not isinstance(keys,list) or not keys or any(not isinstance(k,str) or k not in hosts for k in keys):
            abort(400)
        snapshot = {k:hosts[k].copy() for k in keys}

    def lookup(h):
        if demo:
            return '1.0' if h['packages'] else '2.0'
        if unreachable(h) or h['status'] not in ('Current','Updates available') or not h.get('transport'):
            return 'Unavailable'
        try:
            rows = call(h,'list_current',1)
            rows = package_rows(rows)
            if not rows:
                return 'Unavailable'
            versions = sorted({version(row) for row in rows if row['name']==name})
            if len(versions)>16:
                return 'Unavailable'
            return ', '.join(versions) or 'Not listed'
        except Exception:
            return 'Unavailable'

    jobs = {k:readers.submit(lookup,h) for k,h in snapshot.items()}
    return {k:job.result() for k,job in jobs.items()}


def simulate_reboot(h,plan,settings):
    names = list(plan[1]) if plan else []
    stages = ['Stopping containers…'] if names else []
    stages.extend(['Rebooting…','Waiting for server…'])
    if names and settings['restore']:
        stages.extend(['Waiting for Docker…','Starting containers…','Verifying containers…'])
    for stage in stages:
        with lock:
            h['rebootStage'] = stage
        time.sleep(2)
    with lock:
        h.update(demoBoot=int(time.time()), reboot=False)
    if not names:
        return None,'Simulated reboot.'
    result = dict(stopped=names)
    detail = 'Simulation. Stopped '+', '.join(names)+'. Server rebooted. '
    if settings['restore']:
        result.update(requested=['postgres'],healthy=['reverse-proxy'])
        detail += 'The proxy started automatically. Multimin requested a start for postgres. Both are running.'
    else:
        detail += 'Startup left to Docker. Container status was not checked.'
    return result,detail


def reboot_host(h, plan=None, settings=None):
    result = None
    history = []
    def note(message, stage=None):
        history.append(message)
        with lock:
            entry = next(e for e in events if e['id']==h['operation'])
            if stage:
                h['rebootStage'] = stage
            checkpoint = h.setdefault('dockerRecovery',dict(
                id=entry['id'], before=plan[0], restore=settings['restore'],
                names={i:t[0] for i,t in plan[1].items()}))
            checkpoint['stage'] = message
            entry['detail'] = ' '.join(history)
            save()

    status = 'Reboot cancelled'
    detail = 'Could not read the boot ID. No reboot requested.'
    try:
        if demo:
            result,detail = simulate_reboot(h,plan,settings)
            status = 'Reboot confirmed'
        else:
            send = rpc_post(h)
            before = telemetry.boot_id(send).lower()
            if plan:
                def docker_send(body):
                    return post(h, '/rpc.cgi', body, max(105, settings['timeout']+40))
                detail = 'No reboot requested. Verify container state manually.'
                maintenance.prepare(docker_send,plan,settings,note)
            if plan:
                note('Requesting reboot. Waiting for a changed boot ID.', stage='Rebooting…')
            status = 'Reboot unconfirmed'
            detail = 'Check the console and running services before retrying.'
            try:
                native.module_call(send,'init','reboot_system',[])
            except Exception:
                # The service can disappear before the RPC response. Never retry.
                pass
            with lock:
                h['rebootStage'] = 'Waiting for server…'
            deadline = time.monotonic()+300
            while time.monotonic()<deadline:
                time.sleep(5)
                try:
                    after = telemetry.boot_id(send).lower()
                except Exception:
                    continue
                if after==before:
                    continue
                if plan:
                    result = dict(stopped=[t[0] for t in plan[1].values()])
                if plan and settings['restore']:
                    status = 'Reboot confirmed · check Docker'
                    detail = 'Verify containers manually.'
                    note('Boot ID changed. Waiting for Docker.', stage='Waiting for Docker…')
                    result.update(maintenance.restore(docker_send,plan,after,note))
                status = 'Reboot confirmed'
                detail = ('Automatic restore skipped.' if plan and not settings['restore']
                          else 'Boot ID changed.' if not plan else '')
                break
    except maintenance.Halt as exc:
        detail = str(exc)
    except Exception as exc:
        app.logger.warning('Reboot check failed (%s)',type(exc).__name__)
    with lock:
        if status!='Reboot cancelled':
            h.pop('metrics',None)
            h.pop('reboot',None)
        if status=='Reboot confirmed':
            h.pop('dockerRecovery',None)
        elif h.get('dockerRecovery'):
            h['dockerRecovery']['stage'] = detail
        record(h,status,detail=' '.join(history+[detail]).strip(),
               docker_result=result if status=='Reboot confirmed' else None)
        if status=='Reboot confirmed':
            record(h,'Checking')
    if status=='Reboot confirmed':
        run(h)


@app.post('/docker-recovery/<step>')
def docker_recovery(step):
    data = request.get_json()
    if demo or step not in ('check','confirm'):
        abort(404)
    if not isinstance(data,dict) or not isinstance(data.get('id'),str):
        abort(400)
    key = data['id']
    with lock:
        h = hosts.get(key)
        checkpoint = h and h.get('dockerRecovery')
        if not checkpoint or checkpoint['id']!=data.get('operation') or h['status'] in busy:
            return 'Server changed or busy. Refresh and review again.',409
        if step=='confirm':
            if data.get('confirm')!='REVIEWED':
                return 'Confirm you verified the server manually.',400
            del h['dockerRecovery']
            if h['status'] in ('Interrupted · verify manually','Reboot cancelled','Reboot unconfirmed','Reboot confirmed · check Docker'):
                h['status'] = 'Docker reviewed · check updates'
            append_event(dict(id=secrets.token_hex(12),server=key,name=h['name'],address=h['address'],
                              time=int(time.time()),kind='Reboot',status='Docker reminder cleared',
                              outcome='Completed',detail='Operator acknowledged the previous reboot.'))
            save()
            return '',204
        target = h.copy()
    try:
        report = maintenance.inspect_recovery(rpc_post(target),checkpoint)
    except Exception:
        return 'Could not verify the server and Docker. Check the server console.',409
    with lock:
        if hosts.get(key) is not h or h.get('dockerRecovery') is not checkpoint or h['token']!=target['token']:
            return 'Server changed. Refresh and review again.',409
    return report


@app.post('/reboot/<step>')
def reboot(step):
    data = request.get_json()
    ids = data.get('ids')
    with lock:
        if (not isinstance(ids,list) or not ids or any(not isinstance(i,str) or i not in hosts
                for i in ids) or len(set(ids))!=len(ids)):
            return 'Select servers explicitly', 400
        pending = challenges if demo else g.session.setdefault('reboots',{})
        nonce = data.get('nonce','')
        if not isinstance(nonce,str):
            abort(400)
        if step in ('expire','confirm') and nonce in pending:
            deadline, original, _, _ = pending[nonce]
            remaining = deadline-time.monotonic()
            if remaining<=0:
                del pending[nonce]
                for key,address,_ in original:
                    if key in hosts and hosts[key]['address']==address:
                        append_event(dict(id=secrets.token_hex(12),server=key,name=hosts[key]['name'],
                            address=address, time=int(time.time()), kind='Reboot', outcome='Expired',
                            status='Reboot confirmation expired',
                            detail='Nothing was stopped or restarted by this request.'))
                save()
                if step=='confirm':
                    return 'Reboot confirmation expired. Review again.',409
            elif step=='expire':
                return dict(remaining=remaining)
        if step=='expire':
            return '',204
        if any(hosts[i].get('dockerRecovery') for i in ids):
            return 'Review the previous Docker reboot in Server details first.',409
        if any(unreachable(hosts[i]) for i in ids):
            return 'Deselect unreachable servers before rebooting.', 409
        if any(hosts[i]['status'] not in ('Current','Updates available') or
               not (demo or hosts[i].get('transport')=='Native RPC') for i in ids):
            return 'Run a successful native update check on each server first.', 409
        scope = [(i,hosts[i]['address'],hosts[i]['token']) for i in ids]
        settings = data.get('docker')
        if settings is not None and (not maintenance.options(settings) or len(ids)>6):
            return 'Choose up to six servers and valid Docker options.',400
        phrase = 'REBOOT '+str(len(ids))+(' WITH DOCKER' if settings else '')
        if step not in ('review','confirm'):
            abort(404)
        if step=='confirm':
            challenge = pending.pop(nonce, None)
            if (not challenge or challenge[1]!=scope or data.get('confirm')!=phrase
                    or settings!=challenge[2]):
                return 'Confirmation expired or invalid. Review again.',409
            for i in ids:
                h = hosts[i]
                h['token'] = secrets.token_hex()
                record(h,'Rebooting')
                workers.submit(reboot_host,h,challenge[3].get(i),settings)
            return '',202
        targets = [hosts[i].copy() for i in ids]

    plans = {}
    if settings and demo:
        plans = {key:(key,{n:(n,None) for n,state in demo_containers.items()
                           if state in ('Running','Healthy')}) for key in ids}
    elif settings:
        try:
            for key,target in zip(ids,targets):
                plans[key] = maintenance.review(rpc_post(target))
        except maintenance.Halt as exc:
            return str(exc),409
        except Exception:
            return 'Could not verify Docker and the boot ID on every server. Nothing stopped.',409
        if len({plan[0] for plan in plans.values()})!=len(ids):
            return 'Select each physical server only once.',409
    with lock:
        nonce = secrets.token_hex(16)
        pending.clear()
        lifetime = 90
        pending[nonce]=(time.monotonic()+lifetime,scope,settings,plans)
        return dict(nonce=nonce,phrase=phrase,seconds=lifetime,addresses=[row[1] for row in scope],
                    containers=[sorted(t[0] for t in plan[1].values()) for plan in plans.values()])


monitor_enabled = not demo and os.getenv('MONITOR') == '1'
last_cycle = None
inspecting = set()


@app.get('/healthz')
def health():
    if monitor_enabled and (last_cycle is None or time.monotonic()-last_cycle > 150):
        return 'Unavailable', 503
    return 'OK', 200


def background_inspection(key, h):
    try:
        inspect_host(h)
    except Exception:
        app.logger.warning('Background certificate inspection failed')
    finally:
        with lock:
            inspecting.discard(key)


def monitor_cycle():
    with lock:
        healthy = True
        try:
            expire_history()
        except Exception:
            healthy = False
            app.logger.warning('History retention failed')
        now = time.time()
        for key,h in list(hosts.items()):
            try:
                if unreachable(h) or now-h.get('metrics',{}).get('checked',0)>=300:
                    schedule_metrics([key])
                if (key not in refreshing and key not in inspecting and not unreachable(h)
                        and h['status'] not in busy and
                        now-max(h.get('certAttempt',0),h.get('certificate',{}).get('checked',0))>=3600):
                    readers.submit(background_inspection,key,h)
                    inspecting.add(key)
            except Exception:
                healthy = False
                app.logger.warning('Could not schedule a server check')
        return healthy


def monitor():
    global last_cycle
    while True:
        try:
            if monitor_cycle():
                last_cycle = time.monotonic()
        except Exception:
            app.logger.warning('Monitor cycle failed. Retrying in 60 seconds.')
        time.sleep(60)


def rotate_host(h, info, form):
    def pending(backup, expected):
        with lock:
            h.update(backup=backup, expected=expected, priorPin=info['pin'])
            save()

    # Ephemeral exact pin for this approved renewal only. Never persist recovery access.
    target = dict(h, pin=info['pin'], recovery=info['validity']=='expired')
    stage = 'preparing renewal'
    timeout = 0

    def rpc_call(method, *args):
        nonlocal stage, timeout
        stage = {
            'resolve_links': 'checking the Webmin key path',
            'cert_pem_data': 'reading the public certificate',
            'parse_ssl_key_form': 'generating the new key and certificate',
            'link_file': 'creating the backup',
            'unlink_file': 'removing the unused staging file',
            'rename_file': 'activating the new certificate',
            'restart_miniserv': 'restarting Webmin',
        }[method]
        timeout = 300 if method == 'parse_ssl_key_form' else 90
        app.logger.info('Renewal %s: %s', h['address'], stage)
        result = native.certificate_call(lambda body: post(target, '/rpc.cgi', body, timeout),
                                         method, *args)
        stage = 'verifying the replacement' if h.get('expected') else 'validating certificate data'
        return result

    try:
        served = certificates.rotate(rpc_call, info, form, pending,
                                     lambda: inspect_address(h['address']))
        with lock:
            h.update(pin=served['pin'], certificate=served, token=secrets.token_hex())
            h.pop('expected', None)
            h.pop('priorPin', None)
            record(h, 'Renewed · check updates')
    except Exception as exc:
        reason = (f'Webmin timed out after {timeout}s while {stage}.'
                  if isinstance(exc, TimeoutError) else
                  f'Renewal stopped while {stage} ({type(exc).__name__}).')
        app.logger.warning('%s: %s', h['address'], reason)
        with lock:
            h['renewalError'] = reason
            record(h, 'Verify certificate' if h.get('expected') else 'Renewal stopped', detail=reason)


@app.post('/renew/<host_id>')
def renew(host_id):
    data = request.get_json()
    with lock:
        if demo or host_id not in hosts:
            abort(404)
        h = hosts[host_id]
        info = h.get('certificate', {})
        if unreachable(h) or h['status'] in busy or h.get('expected'):
            return 'Server busy or awaiting manual verification', 409
        if (not info.get('pin') or not inspected(host_id,h,data)
                or time.time()-info['checked'] > 300 or data.get('confirm') != h['address']):
            return 'Inspect the certificate again and confirm the server address', 409
        if info['validity'] == 'expired' or h.get('pin') != info['pin']:
            if not proof_matches(data,info['pin']):
                return 'Independent SHA-256 fingerprint required', 400
        try:
            form = certificates.plan(info, h['address'], data.get('country'))
        except ValueError as exc:
            return str(exc), 400
        del g.session['inspections'][host_id]
        h.pop('renewalError', None)
        record(h, 'Renewing')
        workers.submit(rotate_host, h, info, form)
    return '', 202


class EndpointMissing(Exception):
    pass


def post(h, path, body, timeout):
    if h.get('pin'):
        conn = PinnedConnection(h['address'], h['pin'], h.get('recovery', False))
    else:
        ctx = ssl.create_default_context()
        for cert in Path('/certs').glob('*.crt'):
            ctx.load_verify_locations(cert)
        conn = http.client.HTTPSConnection(h['address'], context=ctx, timeout=900)
    with rpc_limits.connected(conn, h['address'], timeout):
        token = cipher.decrypt(h['secret'].encode()).decode()
        headers = {'Authorization': 'Basic '+token, 'User-Agent': 'Webmin'}
        if path == '/xmlrpc.cgi':
            headers['Content-Type'] = 'text/xml'
        conn.request('POST', path, body, headers)
        with conn.getresponse() as res:
            if res.status in (401, 403):
                raise PermissionError()
            if res.status == 404:
                raise EndpointMissing(path)
            if res.status != 200:
                raise ValueError('Webmin HTTP error')
            raw = res.read(8_000_001)
            if res.length:
                raise ValueError('Incomplete RPC response')
        if len(raw) > 8_000_000:
            raise ValueError('Oversized RPC response')
        return raw


def xml_result(raw):
    # Permit Webmin's preamble, then validate the exact bytes passed to xmlrpc.
    body = raw[raw.index(b'<methodResponse>'):]
    parser = expat.ParserCreate('UTF-8')
    depth = count = 0

    def start(name, attrs):
        nonlocal depth, count
        depth += 1
        count += 1
        if depth>64 or count>400000 or attrs:
            raise ValueError('Invalid XML-RPC structure')

    def end(name):
        nonlocal depth
        depth -= 1

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(body,True)
    return rpc.loads(body)[0][0]


def call(h, method, *args):
    timeout = {'package_install_multiple': 900, 'check_reboot_required': 15}.get(method, 180)
    if method=='list_possible_updates' or h.get('transport') != 'XML-RPC':
        try:
            result = native.call(lambda body: post(h, '/rpc.cgi', body, timeout), method, args)
        except EndpointMissing:
            if method != 'list_possible_updates':
                raise
        else:
            with lock:
                h['transport'] = 'Native RPC'
            return result
    body = rpc.dumps(args, methodname='package-updates.'+method).encode()
    raw = post(h, '/xmlrpc.cgi', body, timeout)
    result = xml_result(raw)
    with lock:
        h['transport'] = 'XML-RPC'
    return result


class InventoryError(ValueError):
    """Package data cannot be used safely to plan an install."""


def version(row, prefix=''):
    value = str(row.get(prefix+'version') or '')
    epoch = str(row.get(prefix+'epoch') or '0')
    result = epoch+':'+value if epoch!='0' and ':' not in value else value
    if len(result)>256 or (result and not re.fullmatch(r'[!-~]+',result)):
        raise InventoryError('Invalid package version')
    return result


def package_rows(rows, limit=20000):
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or len(rows)>limit:
        raise InventoryError('Package inventory limit')
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('name'),str) or len(row['name'])>255:
            raise InventoryError('Invalid package record')
    return rows


def scan(h, previous=None, security=None):
    rows = call(h, 'list_possible_updates', 1)
    if call(h, 'get_updates_error'):
        raise ValueError('Webmin returned cached data')
    result = []
    size = 0
    for row in package_rows(rows, 4096):
        name = row['name']
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9+_.:-]*', name) or row.get('system') != 'apt':
            raise InventoryError()
        if previous is not None:
            previous[name] = version(row,'old')
        target = version(row)
        size += len(name)+len(target)+len(version(row,'old'))+1
        if not target or size > 262144:
            raise InventoryError('Invalid or oversized update plan')
        pkg = name+' '+target
        if security is not None and str(row.get('security'))=='1':
            security.append(pkg)
        result.append(pkg)
    return sorted(set(result))


def reboot_status(h):
    try:
        result = call(h, 'check_reboot_required')
        return {'0': False, '1': True}.get(str(result))
    except Exception as exc:
        app.logger.warning('Reboot status unavailable (%s)', type(exc).__name__)
        return None


def verify_versions(h, audit):
    try:
        rows = call(h, 'list_current', 1)
        rows = package_rows(rows)
        versions = {row['name']:version(row) for row in rows if row.get('system')=='apt'}
        for item in audit['packages']:
            item['installed'] = versions.get(item['name'])
            item['verified'] = (item['installed'] == item['target']
                                and item['name'] in audit['reported'])
    except Exception as exc:
        app.logger.warning('Installed version check failed (%s)', type(exc).__name__)


def run(h, selection=None, security_only=False):
    install = bool(selection)
    security = []
    audit = None
    stage = 'Checking for updates'
    if install:
        audit = dict(securityOnly=security_only, packages=[dict(name=p.partition(' ')[0], target=p.partition(' ')[2])
                               for p in selection], reported=[])
    try:
        if demo:
            time.sleep(2)
            packages = [p for p in h['packages'] if p not in (selection or ())]
            security = [p for p in packages if p in h.get('security',[])]
            if install:
                audit['simulated'] = True
                for item in audit['packages']:
                    item.update(previous='1', target='2', installed='2', verified=True)
                    audit['reported'].append(item['name'])
        else:
            previous = {}
            packages = scan(h, previous, security)
            if install:
                for item in audit['packages']:
                    item['previous'] = previous.get(item['name'])
                with lock:
                    if packages != h['packages'] or (security_only and not set(selection)<=set(security)):
                        h.update(packages=packages, security=security, token=secrets.token_hex())
                        record(h, 'Plan changed · rescan', audit=audit, detail='Install skipped. The update list changed.')
                        return
                stage = 'Installing packages'
                result = call(h, 'package_install_multiple', [p['name'] for p in audit['packages']], 'apt')
                reported = result if isinstance(result, list) else [result]
                requested = {item['name'] for item in audit['packages']}
                audit['reported'] = sorted(requested.intersection(
                    n for n in reported if isinstance(n, str)))
                verify_versions(h, audit)
                stage = 'Checking remaining updates'
                security = []
                packages = scan(h,security=security)
        reboot = h.get('reboot',False) if demo else reboot_status(h)
        with lock:
            recovered = unreachable(h) or h.get('metrics',{}).get('checked',0) < h.get('link',{}).get('seen',0)
            link_result(h)
            h.update(packages=packages, security=security, reboot=reboot, token=secrets.token_hex())
            record(h, 'Updates available' if packages else 'Current', audit=audit)
            if recovered and not demo:
                schedule_metrics([k for k,v in hosts.items() if v is h])
    except Exception as exc:
        if isinstance(exc, ssl.SSLCertVerificationError) and not install:
            inspect_host(h)
        app.logger.warning('Webmin request failed (%s)', type(exc).__name__)
        with lock:
            issue = connection_issue(exc)
            if issue:
                link_result(h, issue)
            elif isinstance(exc, (ssl.SSLCertVerificationError, PermissionError, rpc.Fault)):
                link_result(h)
            missing_parser = (isinstance(exc, rpc.Fault) and exc.faultCode == 2
                              and 'XML::Parser' in exc.faultString)
            if isinstance(exc,rpc_limits.Busy) and stage in ('Checking for updates','Installing packages'):
                record(h,'Local capacity busy',audit=audit,
                       detail='Multimin connection limit reached. No install was sent. Check again.')
                return
            if isinstance(exc, InventoryError) and stage == 'Checking for updates':
                record(h, 'Check failed', audit=audit,
                       detail='Invalid or oversized package inventory. No updates were installed.')
                return
            record(h, 'Verify manually' if install else
                   'Unreachable' if issue else
                   'RPC access denied' if isinstance(exc, PermissionError) else
                   'Missing XML::Parser' if missing_parser else
                   'TLS error' if isinstance(exc, ssl.SSLError) else 'Check failed',
                   audit=audit, detail=f'{stage} failed ({type(exc).__name__}).')


@app.post('/order')
def reorder():
    data = request.get_json()
    ids = data.get('ids') if isinstance(data, dict) else None
    with lock:
        if (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)
                or len(ids) != len(hosts) or set(ids) != set(hosts)
                or data.get('previous') != list(hosts)):
            return 'Fleet changed. Refresh and try again.', 409
        ordered = {i: hosts[i] for i in ids}
        hosts.clear()
        hosts.update(ordered)
        save()
    return '', 204


@app.post('/action')
def action():
    data = request.get_json()
    op = data.get('op')
    if not isinstance(op,str):
        abort(400)
    if op=='trust':
        return trust_certificate(data)
    plans = {}
    with lock:
        if op == 'add' and not demo:
            for field,limit in (('address',259),('name',100),('user',128),('password',4096)):
                value = data.get(field)
                if (not isinstance(value,str) or not value.strip() or len(value)>limit
                        or not value.isprintable()):
                    return 'Invalid server '+field,400
            if ':' in data['user']:
                return 'A Webmin username cannot include a colon.',400
            addr = data['address'].strip().lower()
            if ':' not in addr:
                addr += ':10000'
            if (not re.fullmatch(r'[a-z0-9][a-z0-9.-]*:[0-9]{1,5}', addr)
                or not 0 < int(addr.split(':')[1]) <= 65535
                or any(h['address']==addr for h in hosts.values())):
                return 'Invalid or duplicate address', 400
            raw = (data['user']+':'+data['password']).encode()
            h = dict(name=data['name'], address=addr, packages=[], token='',
                     secret=cipher.encrypt(base64.b64encode(raw)).decode())
            ids = [secrets.token_hex(8)]
            hosts[ids[0]] = h
            targets = [h]
        else:
            ids = data.get('ids')
            if (not isinstance(ids,list) or not all(isinstance(i,str) for i in ids)
                    or any(type(data[k]) is not bool for k in ('erase','securityOnly') if k in data)):
                abort(400)
            if not ids or len(set(ids)) != len(ids) or any(
                    i not in hosts or hosts[i]['status'] in busy for i in ids):
                return 'Refresh and retry', 409
            targets = [hosts[i] for i in ids]
            if op == 'remove' and not demo and len(ids)==1:
                key = ids[0]
                if data.get('erase') is True:
                    if data.get('confirm')!=targets[0]['address']:
                        return 'Type the exact address to erase linked history.',409
                    ids_to_delete = completed_ids(key,0,time.time())
                    hosts.pop(key)
                    try:
                        if ids_to_delete:
                            discard_history(ids_to_delete)
                        else:
                            save()
                    except OSError:
                        hosts[key] = targets[0]
                        raise
                else:
                    record(targets[0], 'Removed')
                    hosts.pop(key)
                    save()
                g.session['inspections'].pop(key,None)
                for nonce,(_,scope) in list(challenges.items()):
                    if any(item[0]==key for item in scope):
                        del challenges[nonce]
                alerts.clean_hosts(hosts, invalidate=True)
                return '', 204
            if op=='unpin' and not demo and len(ids)==1:
                h = targets[0]
                if (not h.get('pin') or h.get('expected') or data.get('pin')!=h['pin']
                        or data.get('confirm')!=h['address']):
                    return 'Confirm the server address and current trust settings.',409
                g.session['inspections'].pop(ids[0],None)
                h.pop('pin')
                record(h,'Standard TLS restored')
                op = 'scan'
            if op not in ('scan','install'):
                abort(400)
            if op == 'install':
                if any(unreachable(h) for h in targets):
                    return 'Server unreachable. Review the selection again.', 409
                tokens, picks = data.get('tokens'), data.get('picks')
                if not isinstance(tokens, dict) or not isinstance(picks, dict) or set(picks) != set(ids):
                    return 'Select updates and review again.', 400
                for i in ids:
                    h = hosts[i]
                    if h['status'] != 'Updates available' or h['token'] != tokens.get(i):
                        return 'Plan expired. Review again.', 409
                    indexes = picks[i]
                    if (not isinstance(indexes, list) or not indexes
                            or any(type(n) is not int or not 0 <= n < len(h['packages']) for n in indexes)
                            or len(indexes) != len(set(indexes))):
                        return 'Invalid package selection.', 400
                    plans[i] = [h['packages'][n] for n in indexes]
                    if data.get('securityOnly') and not set(plans[i])<=set(h.get('security',[])):
                        return 'Only Webmin security updates are allowed', 409
        for i, h in zip(ids, targets):
            h.pop('reboot', None)
            record(h, 'Installing' if op=='install' else 'Checking', selection=plans.get(i))
            if op=='install' and data.get('securityOnly'):
                workers.submit(run,h,plans[i],True)
            else:
                workers.submit(run,h,plans.get(i))
    return '', 204


release_checks = releases.Checks(alerts,lock)


@app.route('/releases',methods=['GET','POST'])
def release_status():
    if demo:
        abort(404)
    if request.method=='POST' and not release_checks.check(manual=True):
        return 'A check is running or just finished. Try again in a minute.',429
    with lock:
        return release_checks.status()


@app.get('/notifications')
def notification_settings():
    with lock:
        return app.json.response(alerts.public())


@app.post('/notifications')
def set_notifications():
    if demo:
        return 'Settings are read-only in demo mode.', 409
    with lock:
        try:
            alerts.configure(request.get_json(),hosts,int(time.time()))
        except ValueError as exc:
            return str(exc),400
        return app.json.response(alerts.public())


def notification_event(key,title,success,detail):
    h = hosts.get(key,{})
    append_event(dict(id=secrets.token_hex(12), time=int(time.time()), name=h.get('name','Multimin'),
                      address=h.get('address'), server=key, packages=[], kind='Notification',
                      status=title, outcome='Completed' if success else 'Attention', detail=detail))
    save()


@app.post('/notifications/test')
def test_notification():
    if demo:
        abort(403)
    with lock:
        config = alerts.credentials()
        revision = alerts.revision
    if not config['token'] or not config['user']:
        return 'Save your Pushover credentials first.',400
    success,detail,permanent = notifications.deliver(config,'Multimin · Test notification',
                                           'Your Multimin notification channel is connected.')
    with lock:
        if alerts.revision==revision:
            alerts.delivery_result(success,detail,permanent)
        notification_event(None,'Pushover test',success,detail)
    return dict(message=detail) if success else (detail,400)


def scheduled_checks():
    jobs = []
    for h in hosts.values():
        if (not unreachable(h) and h.get('transport') and not h.get('expected')
                and h['status'] in ('Current','Updates available','Check failed','Local capacity busy','Renewed · check updates','Docker reviewed · check updates')):
            record(h,'Checking')
            jobs.append(workers.submit(run,h))
    return jobs


def notification_loop():
    jobs = []
    retry_at = 0
    revision = None
    while True:
        try:
            with lock:
                now = int(time.time())
                jobs = [job for job in jobs if not job.done()]
                if not jobs and alerts.due(now):
                    jobs = scheduled_checks()
                plans = list(alerts.plans(hosts,now,bool(jobs)))
                alerts.save()
                if revision != alerts.revision:
                    retry_at = 0
                    revision = alerts.revision
            for key,title,message,action in plans:
                with lock:
                    if revision!=alerts.revision or time.time()<retry_at:
                        break
                    if key and key not in hosts:
                        continue
                    if action[0]=='check' and hosts[key]['status'] in busy:
                        continue
                    config = alerts.credentials()
                ok,detail,permanent = notifications.deliver(config,'Multimin · '+title,message)
                with lock:
                    if alerts.revision==revision:
                        alerts.delivery_result(ok,detail,permanent)
                    if ok and alerts.revision==revision:
                        alerts.acknowledge(key,action)
                        alerts.save()
                    if not ok:
                        retry_at = time.time()+900
                    if key is None or key in hosts:
                        notification_event(key,title,ok,detail)
        except Exception as exc:
            app.logger.warning('Notification processing failed (%s)',type(exc).__name__)
        time.sleep(15)


def release_loop():
    while True:
        try:
            release_checks.check()
        except Exception as exc:
            app.logger.warning('Release check failed (%s)',type(exc).__name__)
        time.sleep(60)


if monitor_enabled and __name__ == 'app':
    threading.Thread(target=release_loop, daemon=True).start()
    threading.Thread(target=monitor, daemon=True).start()
    threading.Thread(target=notification_loop, daemon=True).start()
