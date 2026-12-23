"""Single-worker administrator sessions and optional local TOTP enrollment."""
from collections import deque
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

import pyotp
import segno
from flask import g, abort, request, make_response
from werkzeug.exceptions import TooManyRequests

import perimeter
import private_store

IDLE = 30*60
LIFETIME = 12*3600
DEVICE_COOKIE = '__Host-multimin-device'
OPTIONS = {'idle': (15,30,60,240,480), 'hours': (8,12,24,168), 'days': (0,1,7,30)}


def valid_policy(policy):
    return (isinstance(policy,dict) and policy.keys()==OPTIONS.keys() and
            all(type(policy[k]) is int and policy[k] in choices for k,choices in OPTIONS.items()))



def recovery_hash(value):
    return hashlib.sha256(value.upper().replace('-','').encode()).hexdigest()


def verify_step(secret, code, last):
    if len(code)!=6 or not code.isascii() or not code.isdigit():
        return None
    otp = pyotp.TOTP(secret)
    step = int(time.time())//30
    for offset in (0,-1,1):
        counter = step+offset
        if counter>last and hmac.compare_digest(otp.at(counter*30),code):
            return counter
    return None


class Access:
    def __init__(self, admin, cipher, path, secure):
        self.admin, self.cipher, self.path = admin, cipher, path
        self.secure = secure
        self.cookie = '__Host-multimin' if secure else 'multimin_session'
        self.sessions = {}
        self.failures = deque()
        self.login_gate = threading.Lock()
        self.account_gate = threading.Lock()
        self.lock = threading.RLock()
        missing = object()
        blob = private_store.read_json(path,missing)
        self.factor = None
        if blob is not missing:
            self.factor = json.loads(cipher.decrypt(blob['encrypted'].encode()))
            if self.factor is not None and not self.factor.get('secret'):
                raise RuntimeError('Invalid authentication configuration')

        # Local to this installation. Never restore remembered access from a fleet backup.
        self.device_path = path.with_name('sessions.json')
        saved = private_store.read_json(self.device_path,missing)
        self.devices = {}
        self.policy = dict(idle=int(os.getenv('SESSION_IDLE_MINUTES',IDLE//60)),
                           hours=int(os.getenv('SESSION_MAX_HOURS',LIFETIME//3600)),
                           days=int(os.getenv('REMEMBER_DAYS','0')))
        if saved is not missing:
            state = json.loads(cipher.decrypt(saved['sessions'].encode()))
            self.policy = state['policy']
            self.devices = state['devices']
            if self.devices and (not self.secure or not self.factor or not self.policy['days']
                                 or state['binding']!=self.binding()):
                self.save_devices({})

        if not valid_policy(self.policy):
            raise RuntimeError('Invalid session policy')

    def binding(self):
        # A new password verifier or second factor invalidates previously issued cookies.
        return hashlib.sha256(self.admin.salt+self.admin.digest+self.factor['secret'].encode()).hexdigest()

    def can_remember(self):
        # perimeter.check has already verified the proxy and forwarded protocol.
        return bool(self.secure and (request.is_secure or perimeter.origin)
                    and self.factor and self.policy['days'])

    def save_devices(self, devices, policy=None):
        policy = policy or self.policy
        data = dict(policy=policy,devices=devices,binding=self.binding() if devices else None)
        blob = self.cipher.encrypt(json.dumps(data).encode()).decode()
        private_store.write_private(self.device_path,json.dumps(dict(sessions=blob)))
        self.devices, self.policy = devices, policy
        for token,s in list(self.sessions.items()):
            if s.get('device') and s['device'] not in devices:
                del self.sessions[token]

    def live_devices(self):
        now = time.time()
        return {k:d for k,d in self.devices.items() if d['created']<=now<d['expires']}

    def device_id(self):
        raw = request.cookies.get(DEVICE_COOKIE)
        if raw and self.can_remember():
            digest = hashlib.sha256(raw.encode()).hexdigest()
            for key,item in self.live_devices().items():
                if hmac.compare_digest(digest,item['digest']):
                    return key

    def remember(self, devices, key, item, resumed):
        now = int(time.time())
        raw = secrets.token_urlsafe(32)
        devices[key] = dict(item,last=now,digest=hashlib.sha256(raw.encode()).hexdigest())
        self.save_devices(devices)
        response = self.issue(dict(ok=True),device=key,resumed=resumed)
        response.set_cookie(DEVICE_COOKIE,raw,max_age=max(0,item['expires']-now),path='/',
                            secure=True,httponly=True,samesite='Strict')
        return response

    def resume(self):
        with self.lock:
            if self.current() is not None:
                return dict(ok=True)
            key = self.device_id()
            devices = self.live_devices()
            if key not in devices:
                return dict(ok=False)
            # Rotate under the same lock as validation, without extending the deadline.
            return self.remember(devices,key,devices[key],True)

    def login(self, data):
        devices = self.live_devices()
        old = self.device_id()
        if old:
            devices.pop(old,None)
        if data.get('remember') is True and self.can_remember():
            if len(devices)>=16:
                del devices[min(devices,key=lambda k:devices[k]['last'])]
            now = int(time.time())
            ua = request.user_agent.string
            label = next((s for s in ('iPhone','iPad','Android','Macintosh','Windows','Linux')
                          if s in ua),'Browser')
            item = dict(label=label,created=now,expires=now+86400*self.policy['days'])
            return self.remember(devices,secrets.token_hex(12),item,False)
        if old:
            self.save_devices(devices)
        response = self.issue(dict(ok=True))
        if old:
            self.forget_cookie(response)
        return response

    def forget_cookie(self,response):
        response.delete_cookie(DEVICE_COOKIE,path='/',secure=True,httponly=True,samesite='Strict')

    def persist(self, factor):
        blob = self.cipher.encrypt(json.dumps(factor).encode()).decode()
        private_store.write_private(self.path,json.dumps(dict(encrypted=blob)))
        self.factor = factor

    def prune(self, now):
        devices = self.live_devices()
        for key,session in list(self.sessions.items()):
            if (now-session['last']>=self.policy['idle']*60 or
                    now-session['start']>=self.policy['hours']*3600 or
                    (session.get('device') and session['device'] not in devices)):
                del self.sessions[key]
            elif session.get('pending',(now+1,))[0]<=now:
                session.pop('pending',None)

    def current(self):
        with self.lock:
            self.prune(time.monotonic())
            return self.sessions.get(request.cookies.get(self.cookie))

    def issue(self, payload, previous=None, *, device=None, resumed=False, preserve=False):
        now = time.monotonic()
        self.prune(now)
        self.sessions.pop(request.cookies.get(self.cookie),None)
        if len(self.sessions)>=16:
            self.sessions.pop(next(iter(self.sessions)))
        token = secrets.token_urlsafe(32)
        session = previous or dict(start=now,inspections={})
        if not preserve:
            session.update(last=now,verified=float('-inf') if resumed else now)
        if device:
            session['device'] = device
        self.sessions[token] = session
        response = make_response(payload)
        response.set_cookie(self.cookie,token,httponly=True,secure=self.secure,samesite='Strict',path='/')
        return response

    def throttle(self, failures):
        now = time.monotonic()
        while failures and failures[0][0]<=now-60:
            failures.popleft()
        local = [t for t,source in failures if source==getattr(g,'source',request.remote_addr)]
        limit = 30 if failures is self.failures else 5
        if len(failures)>=limit or len(local)>=5:
            first = failures[0][0] if len(failures)>=limit else local[0]
            raise TooManyRequests(retry_after=max(1,int(61+first-now)))

    def failed(self, failures, message):
        failures.append((time.monotonic(),getattr(g,'source',request.remote_addr)))
        return message,400

    def verify_factor(self, code):
        f = self.factor
        step = verify_step(f['secret'],code,f['last'])
        if step is not None:
            self.persist(dict(f,last=step))
            return True
        hashed = recovery_hash(code)
        if hashed in f['recovery']:
            self.persist(dict(f,recovery=[v for v in f['recovery'] if v!=hashed]))
            return True
        return False

    def handle(self, op):
        if op=='options':
            with self.lock:
                return dict(days=self.policy['days'] if self.can_remember() else 0,
                            known=bool(self.device_id()),active=bool(self.current()))
        if op=='resume':
            return self.resume()
        if op not in ('login','enroll','enable','disable','verify'):
            with self.lock:
                return self.session_action(op)
        data = request.get_json()
        if not isinstance(data,dict):
            abort(400)
        password, code = data.get('password',''),data.get('code','')
        if not isinstance(password,str) or not isinstance(code,str):
            abort(400)

        # Serialize attempts within each class without holding the session
        # lock during scrypt. Never queue anonymous requests behind it.
        gate = self.login_gate if op=='login' else self.account_gate
        if not gate.acquire(blocking=False):
            raise TooManyRequests(retry_after=1)
        try:
            with self.lock:
                session = self.current()
                if op!='login' and session is None:
                    abort(401)
                failures = self.failures if op=='login' else session.setdefault('failures',deque())
                self.throttle(failures)
            valid = op=='enable' or (data.get('username','admin')=='admin'
                                     and password and self.admin.matches(password))
            with self.lock:
                if op!='login' and self.current() is not session:
                    abort(401)
                if not valid:
                    return self.failed(failures,'Sign-in failed. Check your credentials.')
                return self.complete(op,session,code.strip(),failures,data)
        finally:
            gate.release()

    def session_action(self, op):
        session = self.current()
        if op!='login' and session is None:
            abort(401)
        https = self.secure and bool(request.is_secure or perimeter.origin)
        if op=='status':
            devices = [dict(id=k,current=k==session.get('device'),
                            **{field:d[field] for field in ('label','created','last','expires')})
                       for k,d in self.live_devices().items()]
            return dict(enabled=bool(self.factor),sessions=len(self.sessions),policy=self.policy,
                        secure=https,devices=devices,
                        remaining=len(self.factor['recovery']) if self.factor else 0,
                        expires=int(min(session['start']+self.policy['hours']*3600,
                                        session['last']+self.policy['idle']*60)-time.monotonic()))
        if op=='policy':
            policy=request.get_json()
            if not valid_policy(policy) or (policy['days'] and not (https and self.factor)):
                abort(400)
            changed = policy['days']!=self.policy['days']
            self.save_devices({} if changed else self.live_devices(),policy)
            response=make_response('',204)
            if changed:
                if session.pop('device',None):
                    response=self.issue(dict(ok=True),session,preserve=True)
                self.forget_cookie(response)
            return response
        if op=='revoke':
            key=request.get_json().get('id')
            devices=self.live_devices()
            if not isinstance(key,str) or key not in devices:
                abort(400)
            del devices[key]
            self.save_devices(devices)
            response=make_response('',204)
            if key==session.get('device'):
                self.forget_cookie(response)
                response.delete_cookie(self.cookie,path='/',secure=self.secure,httponly=True,samesite='Strict')
            return response
        if op=='touch':
            session['last'] = time.monotonic()
            return '',204
        if op in ('logout','logout-all'):
            if op=='logout-all':
                if self.devices:
                    self.save_devices({})
                self.sessions.clear()
            else:
                key=session.get('device') or self.device_id()
                if key:
                    self.save_devices({k:d for k,d in self.live_devices().items() if k!=key})
                self.sessions.pop(request.cookies[self.cookie],None)
            response = make_response('',204)
            response.delete_cookie(self.cookie,path='/',secure=self.secure,httponly=True,samesite='Strict')
            if self.secure:
                self.forget_cookie(response)
            return response
        abort(404)

    def complete(self, op, session, code, failures, data):
        if op=='enable':
            if self.factor is not None:
                abort(409)
            pending = session.get('pending')
            if not pending:
                return 'Start setup again. Enrollment expired.',409
            step = verify_step(pending[1],code,-1)
            if step is None:
                return self.failed(failures,'Check your authenticator code and device clock.')
            codes = ['-'.join(secrets.token_hex(2).upper() for _ in range(5)) for _ in range(8)]
            self.persist(dict(secret=pending[1],last=step,recovery=list(map(recovery_hash,codes))))
            self.sessions.clear()
            return self.issue(dict(codes=codes))
        if op=='enroll':
            if self.factor:
                abort(409)
            secret = pyotp.random_base32()
            session['pending'] = (time.monotonic()+300,secret)
            uri = pyotp.TOTP(secret).provisioning_uri('admin',issuer_name='Multimin')
            matrix = segno.make_qr(uri).matrix
            return dict(secret=secret,qr=[''.join(map(str,row)) for row in matrix])
        if op=='login' and data.get('remember') is True and self.can_remember() and len(code)!=6:
            return self.failed(failures,'Use an authenticator code to remember this browser.')
        if self.factor and not self.verify_factor(code):
            return self.failed(failures,'Sign-in failed. Check your credentials.')
        if op=='verify':
            return self.issue(dict(ok=True),session)
        if op=='disable':
            if not self.factor:
                abort(409)
            if self.devices or self.policy['days']:
                self.save_devices({},dict(self.policy,days=0))
            self.persist(None)
            self.sessions.clear()
            response = self.issue(dict(ok=True))
            if self.secure:
                self.forget_cookie(response)
            return response
        return self.login(data)
