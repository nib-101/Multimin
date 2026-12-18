"""Agentless Linux metrics via Webmin's native RPC interface."""
import math
import re
import time
import native

FILES = {'stat':'/proc/stat', 'mem':'/proc/meminfo', 'uptime':'/proc/uptime',
         'os':'/etc/os-release', 'kernel':'/proc/sys/kernel/osrelease',
         'boot':'/proc/sys/kernel/random/boot_id'}


def read(post, key):
    body = native.encode(dict(action='read', file=FILES[key])).encode('ascii')
    reply = native.decode(post(body).decode('ascii').strip())
    if reply.get('status') != '1':
        raise PermissionError()
    value = reply.get('rv') or ''
    limit = {'stat': 1048576, 'mem': 65536, 'os': 16384}.get(key, 512)
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Invalid telemetry reading')
    return value.strip()


def boot_id(post):
    value = read(post, 'boot')
    if not re.fullmatch('[0-9a-fA-F-]{36}', value):
        raise ValueError('No boot identifier')
    return value


def percent(used, total):
    if math.isfinite(total) and total > 0 and 0 <= used <= total:
        return round(100 * (used / total), 1)


def seconds(value):
    value = float(value)
    if not 0 <= value <= 32503680000:
        raise ValueError('Invalid time')
    return int(value)


def cpu(data):
    fields = data.splitlines()[0].split()
    if fields[0] != 'cpu':
        raise ValueError()
    values = list(map(int, fields[1:9]))
    return sum(values), values[3]+values[4]


def collect(post, services):
    started = time.monotonic()
    first = read(post, 'stat')
    stats = dict(services={})
    def sample(name, fn):
        try:
            stats[name] = fn()
        except Exception:
            stats[name] = None

    def memory():
        values = dict(re.findall(r'^(MemTotal|MemAvailable):\s+(\d+)', read(post,'mem'), re.M))
        total = int(values['MemTotal'])
        return percent(total-int(values['MemAvailable']), total)

    def disk():
        result = native.module_call(post,'mount','local_disk_space', [])
        return percent(float(result[3]),float(result[0]))

    def load():
        before, idle = cpu(first)
        time.sleep(max(0, 1-(time.monotonic()-started)))
        after, last = cpu(read(post,'stat'))
        return percent(after-before-(last-idle),after-before)

    sample('memory', memory)
    sample('disk', disk)
    sample('os', lambda: re.search(r'^PRETTY_NAME=(.*)$',read(post,'os'),re.M)[1].strip('"'))
    sample('kernel', lambda: read(post,'kernel'))
    sample('uptime', lambda: seconds(read(post,'uptime').split()[0]))
    sample('boot', lambda: seconds(re.search(r'^btime (\d+)',first,re.M)[1]))
    sample('cpu', load)
    for name in services:
        try:
            result = native.module_call(post,'init','status_action',[name])
            state = {'1':'Running','0':'Stopped'}.get(result,'Unknown')
        except Exception:
            state = 'Unknown'
        stats['services'][name] = state
    return stats


# Fixed inventory queries. Never interpolate a host label or a browser value.
SERVICE = r'[A-Za-z0-9][A-Za-z0-9_.@-]{0,62}'
CONTAINER = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,254}'
SERVICE_LIST = """(systemctl list-unit-files --type=service --no-legend --no-pager; systemctl list-units --all --type=service --no-legend --plain --no-pager; ls -1 /etc/init.d/) 2>/dev/null"""
DOCKER_LIST = """command -v docker >/dev/null || { echo absent; exit 0; }
timeout 8 docker container ls -a --format '{{.Names}} {{.State}} {{.Status}}' 2>/dev/null && echo complete"""


def inventory(post, query):
    result = native.module_call(post, 'init', 'backquote_command', [query])
    if isinstance(result, str):
        if len(result) > 1048576 or result.count('\n') > 10000:
            raise ValueError('Inventory too large')
        result = result.splitlines()
    if not isinstance(result, list) or len(result) > 10000:
        raise ValueError('Invalid inventory')
    size = 0
    for line in result:
        if not isinstance(line, str) or len(line) > 4096:
            raise ValueError('Invalid inventory entry')
        size += len(line)
        if size > 1048576:
            raise ValueError('Inventory too large')
    return [line.strip() for line in result]


def discover_services(post):
    names = set()
    for line in inventory(post, SERVICE_LIST):
        parts = line.split()
        if not parts or (len(parts)>1 and not parts[0].endswith('.service')):
            continue
        name = parts[0].removesuffix('.service')
        if re.fullmatch(SERVICE, name) and not name.endswith('@') and name != 'README':
            names.add(name)
    return sorted(names, key=str.lower)


def docker_states(post):
    try:
        lines = inventory(post, DOCKER_LIST)
    except Exception:
        return None, 'Docker inventory unavailable'
    if lines == ['absent']:
        return None, 'Docker CLI not found'
    if not lines or lines[-1] != 'complete':
        return None, 'Could not query Docker Engine'
    states = {}
    for line in lines[:-1]:
        parts = line.split(maxsplit=2)
        if len(parts)<2 or not re.fullmatch(CONTAINER, parts[0]):
            return None, 'Incomplete Docker inventory'
        name, state = parts[:2]
        status = parts[2] if len(parts)>2 else ''
        if state == 'running':
            state = next((v for marker,v in [('(unhealthy)','Unhealthy'),('(healthy)','Healthy'),
                         ('(health: starting)','Starting')] if marker in status),'Running')
        states[name] = state.capitalize() if state in ('Running','Healthy','Unhealthy','Starting',
            'paused','restarting','created','exited','dead','removing') else 'Unknown'
    return states, None


def container_sample(post, names):
    states, error = docker_states(post)
    return {name:'Unknown' if error else states.get(name,'Missing') for name in names}
