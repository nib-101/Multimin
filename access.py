"""Single-worker administrator sessions and optional local TOTP enrollment."""
from collections import deque
import hashlib
import hmac
import json
import secrets
import threading
import time

import pyotp
import segno
from flask import g, abort, request, make_response
from werkzeug.exceptions import TooManyRequests

import private_store

IDLE = 30*60
LIFETIME = 12*3600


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

    def persist(self, factor):
        blob = self.cipher.encrypt(json.dumps(factor).encode()).decode()
        private_store.write_private(self.path,json.dumps(dict(encrypted=blob)))
        self.factor = factor

    def prune(self, now):
        for key,session in list(self.sessions.items()):
            if now-session['last']>=IDLE or now-session['start']>=LIFETIME:
                del self.sessions[key]
            elif session.get('pending',(now+1,))[0]<=now:
                session.pop('pending',None)

    def current(self):
        with self.lock:
            self.prune(time.monotonic())
            return self.sessions.get(request.cookies.get(self.cookie))

    def issue(self, payload, previous=None):
        now = time.monotonic()
        self.prune(now)
        self.sessions.pop(request.cookies.get(self.cookie),None)
        if len(self.sessions)>=16:
            self.sessions.pop(next(iter(self.sessions)))
        token = secrets.token_urlsafe(32)
        session = previous or dict(start=now,inspections={})
        session.update(last=now,verified=now)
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
                return self.complete(op,session,code.strip(),failures)
        finally:
            gate.release()

    def session_action(self, op):
        session = self.current()
        if op!='login' and session is None:
            abort(401)
        if op=='status':
            return dict(enabled=bool(self.factor),sessions=len(self.sessions),
                        remaining=len(self.factor['recovery']) if self.factor else 0,
                        expires=int(min(session['start']+LIFETIME,session['last']+IDLE)-time.monotonic()))
        if op=='touch':
            session['last'] = time.monotonic()
            return '',204
        if op in ('logout','logout-all'):
            if op=='logout-all':
                self.sessions.clear()
            else:
                del self.sessions[request.cookies[self.cookie]]
            response = make_response('',204)
            response.delete_cookie(self.cookie,path='/',secure=self.secure,httponly=True,samesite='Strict')
            return response
        abort(404)

    def complete(self, op, session, code, failures):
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
        if self.factor and not self.verify_factor(code):
            return self.failed(failures,'Sign-in failed. Check your credentials.')
        if op=='verify':
            return self.issue(dict(ok=True),session)
        if op=='disable':
            if not self.factor:
                abort(409)
            self.persist(None)
            self.sessions.clear()
        return self.issue(dict(ok=True))
