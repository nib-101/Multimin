"""Start the published README example in a disposable Compose project."""
import http.client
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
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
    with tempfile.TemporaryFile() as link:
        with subprocess.Popen(['docker','compose','run','--rm','--service-ports','-T','wizard'],
                              cwd=folder,env=env,stdout=link) as proc:
            try:
                for _ in range(300):
                    lines = os.pread(link.fileno(),4096,0).decode().splitlines()
                    token = next((x.split('#')[1] for x in lines if x.startswith(URL+'/#')),None)
                    if token:
                        break
                    if proc.poll() is not None:
                        raise RuntimeError('Wizard exited early')
                    time.sleep(.2)
                else:
                    raise RuntimeError('Missing wizard link')
                headers = {'Content-Type':'application/json','Origin':URL,'X-Setup':token}
                body = json.dumps(dict(password=password,repeat=password)).encode()
                client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with client.open(urllib.request.Request(URL+'/setup',body,headers),timeout=10) as response:
                    assert response.status==204
                if proc.wait(timeout=30):
                    raise RuntimeError('Wizard failed')
            finally:
                if proc.poll() is None:
                    proc.kill()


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
    if commands != ['mkdir -p certs', 'docker compose run --rm --service-ports wizard && docker compose up -d multimin']:
        raise RuntimeError('Update the test to match the startup commands')
    config = example.split('```yaml\n', 1)[1].split('```')[0]
    candidate = os.getenv('MULTIMIN_TEST_CANDIDATE')=='1'
    if candidate:
        import runpy
        image = 'nib101/multimin:'+runpy.run_path(str(ROOT / 'releases.py'))['VERSION']
        if config.count('image: '+image+'\n')!=1:
            raise RuntimeError('Quick start must reference the candidate version')
        config = config.replace('image: '+image+'\n','image: multimin-test-app\n  pull_policy: never\n')
    (folder / 'compose.yaml').write_text(config)
    (folder / 'certs').mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith('COMPOSE_')}
    env['COMPOSE_PROJECT_NAME'] = 'mmtest' + secrets.token_hex(8)

    def compose(*args):
        subprocess.run(['docker', 'compose', *args], cwd=folder, env=env, check=True, timeout=180)

    password = secrets.token_hex(24)
    compose('config', '--quiet')
    if not candidate:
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
