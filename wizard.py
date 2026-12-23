"""One-shot loopback setup. Only this temporary service needs writable credentials."""
import hmac
import logging
from pathlib import Path
import secrets
import threading
import time

from flask import Flask, abort, request, send_from_directory
from werkzeug.serving import make_server

import private_store
from setup_credentials import provision


def create(directory, data):
    private_store.private_directory(directory)
    if any(directory.iterdir()) or any(data.iterdir()):
        raise ValueError('Setup needs empty credentials and storage volumes. Start or restore your existing installation.')
    app = Flask(__name__, static_folder=None)
    app.config['MAX_CONTENT_LENGTH'] = 8192
    token = secrets.token_urlsafe(32)
    deadline = time.monotonic()+900
    done = threading.Event()
    lock = threading.Lock()

    @app.before_request
    def local():
        if request.host != '127.0.0.1:8787':
            abort(403)

    @app.after_request
    def protect(response):
        response.headers.update({'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer',
            'X-Content-Type-Options':'nosniff',
            'Content-Security-Policy':"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"})
        return response

    @app.get('/')
    def welcome():
        return send_from_directory('static','wizard.html')

    @app.get('/static/<name>')
    def asset(name):
        if name not in ('wizard.js','style.css','sky.svg','multimin.png'):
            abort(404)
        return send_from_directory('static',name)

    @app.post('/setup')
    def setup():
        if (request.headers.get('Origin')!='http://127.0.0.1:8787'
                or not hmac.compare_digest(token.encode(),request.headers.get('X-Setup','').encode())):
            abort(403)
        form = request.get_json()
        password = form.get('password') if isinstance(form,dict) else None
        if (not isinstance(password,str) or not 15<=len(password)<=256
                or password!=form.get('repeat')):
            abort(400)
        with lock:
            if done.is_set() or time.monotonic()>=deadline:
                abort(410)
            if any(directory.iterdir()) or any(data.iterdir()):
                abort(409)
            provision(directory,data,password=password)
            done.set()
        return '',204

    return app,token,done


if __name__=='__main__':
    try:
        app,token,done = create(Path('/run/mm-secrets'),Path('/data'))
    except ValueError as error:
        raise SystemExit(str(error))
    logging.getLogger('werkzeug').disabled = True
    with make_server('0.0.0.0',8080,app,threaded=True) as server:
        print('Open this private link within 15 minutes. Do not share it.')
        print('http://127.0.0.1:8787/#'+token)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        if not done.wait(900):
            raise SystemExit('Setup expired. Run the wizard command again.')
        server.shutdown()
        print('Account created. Starting Multimin…')
