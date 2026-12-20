"""Start the published README example in a disposable Compose project."""
import http.client
import http.cookiejar
import json
import os
from pathlib import Path
import pty
import secrets
import select
import subprocess
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
URL = 'http://127.0.0.1:8787'


def installation(filename):
    text = (ROOT / filename).read_text()
    return text.split('## Installation\n', 1)[1].split('\n### Advanced configuration', 1)[0]


def provision(folder, env, password):
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(['docker', 'compose', 'run', '--rm', 'setup'],
                              cwd=folder, env=env, stdin=slave, stdout=slave, stderr=slave) as proc:
            try:
                for prompt in (b'15 characters): ', b'Repeat password: '):
                    output = b''
                    deadline = time.monotonic() + 60
                    while prompt not in output:
                        if proc.poll() is not None or time.monotonic() > deadline:
                            raise RuntimeError('Missing setup prompt')
                        if select.select([master], [], [], 0.5)[0]:
                            output += os.read(master, 4096)
                    os.write(master, (password + '\n').encode())
                if proc.wait(timeout=30):
                    raise RuntimeError('Credential setup failed')
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)


def check_login(password):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    for _ in range(100):
        try:
            with client.open(URL, timeout=2) as response:
                if b'id="signIn"' in response.read():
                    break
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.3)
    else:
        raise RuntimeError('Login page unavailable')
    body = json.dumps(dict(username='admin', password=password, code='')).encode()
    headers = {'Content-Type': 'application/json', 'Origin': URL, 'X-Multimin': '1'}
    with client.open(urllib.request.Request(URL + '/account/login', body, headers), timeout=10):
        pass
    with client.open(URL, timeout=5) as response:
        if b'id="fleet"' not in response.read():
            raise RuntimeError('Dashboard unavailable after login')


def verify(folder):
    example = installation('README.md')
    if example != installation('docs/docker-hub.md'):
        raise RuntimeError('GitHub and Docker Hub instructions differ')
    commands = example.split('```sh\n', 1)[1].split('```')[0].splitlines()
    if commands != ['mkdir -p certs', 'docker compose run --rm setup', 'docker compose up -d multimin']:
        raise RuntimeError('Update the test to match the startup commands')
    (folder / 'compose.yaml').write_text(example.split('```yaml\n', 1)[1].split('```')[0])
    (folder / 'certs').mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith('COMPOSE_')}
    env['COMPOSE_PROJECT_NAME'] = 'mmtest' + secrets.token_hex(8)

    def compose(*args):
        subprocess.run(['docker', 'compose', *args], cwd=folder, env=env, check=True, timeout=180)

    password = secrets.token_hex(24)
    compose('config', '--quiet')
    compose('pull', '--policy', 'missing', 'multimin')
    try:
        provision(folder, env, password)
        compose('up', '-d', 'multimin')
        check_login(password)
        compose('up', '-d', '--force-recreate', 'multimin')
        check_login(password)
    finally:
        compose('down', '--volumes')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
    print('Both quick starts match. Login passed before and after recreation.')
