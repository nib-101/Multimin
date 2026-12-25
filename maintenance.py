"""Docker-assisted reboot. All mutation targets come from the server-side review."""
import re
import time
from pathlib import Path
import telemetry

DOCKER = 'docker --host unix:///var/run/docker.sock container '
PREFIX = 'unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH; '
LIST = (PREFIX + 'ids=$(timeout 8 ' + DOCKER + 'ls -aq --no-trunc) || exit 1; '
        'if [ -n "$ids" ]; then timeout 10 ' + DOCKER +
        """inspect --format '{{.Id}} {{.Name}} {{.State.Status}} {{.State.StartedAt}} {{.HostConfig.AutoRemove}} {{if index .Config.Labels "com.docker.swarm.service.id"}}task{{else}}local{{end}} {{with index .State "Health"}}{{.Status}}{{else}}none{{end}}' $ids || exit 1; fi; echo complete""")
STOP_SECONDS = (15,30,60,120)
ID = re.compile('[a-f0-9]{64}')


class Halt(Exception):
    pass


def options(value):
    return (isinstance(value, dict) and set(value)=={'restore','timeout'}
            and isinstance(value['restore'],bool) and type(value['timeout']) is int
            and value['timeout'] in STOP_SECONDS)


def inventory(send):
    lines = telemetry.inventory(send, LIST)
    if not lines or lines.pop()!='complete':
        raise ValueError('Incomplete Docker inventory')
    result = {}
    for line in lines:
        ident, name, state, started, remove, mode, health = line.split()
        if (not ID.fullmatch(ident) or ident in result or
                not re.fullmatch('/[a-zA-Z0-9][a-zA-Z0-9_.-]*',name)):
            raise ValueError('Invalid Docker inventory')
        result[ident] = (name[1:],state,started,remove,mode,health)
    return result


def boot(send):
    current = telemetry.boot_id(send).lower()
    if current == Path('/proc/sys/kernel/random/boot_id').read_text().strip().lower():
        raise Halt('Docker assistance is unavailable on the server running Multimin.')
    return current


def review(send):
    before = boot(send)
    rows = inventory(send)
    running = {}
    for ident,(name,state,started,remove,mode,health) in rows.items():
        if state in ('exited','created'):
            continue
        if state!='running' or remove!='false' or mode!='local':
            raise Halt('Check for paused, unstable, auto-removed or Swarm containers first.')
        running[ident] = (name,started)
    if not 1 <= len(running) <= 64:
        raise Halt('Docker assistance needs 1 to 64 running containers per server.')
    return before, running


def change(send, ids, stop_seconds=None):
    if not ids or not all(ID.fullmatch(i) for i in ids):
        raise ValueError('Invalid targets')
    action, limit = 'start', 90
    if stop_seconds is not None:
        if stop_seconds not in STOP_SECONDS:
            raise ValueError('Invalid timeout')
        action, limit = 'stop --time '+str(int(stop_seconds)), stop_seconds+20
    query = (PREFIX + 'timeout '+str(limit)+' '+DOCKER+action+' '+' '.join(ids)
             +' 2>/dev/null && echo complete')
    lines = telemetry.inventory(send,query)
    complete = bool(lines and lines[-1]=='complete')
    done = set(lines).intersection(ids)
    return done, complete and done==set(ids)


def stopped(rows,ident,target):
    return (ident in rows and rows[ident][:3]==(target[0],'exited',target[1]))


def prepare(send,plan,settings,note):
    before, targets = plan
    if review(send)!=plan:
        raise Halt('Running containers or boot ID changed. Review again.')
    note('Stopping '+', '.join(t[0] for t in targets.values()), stage='Stopping containers…')
    done, ok = change(send,targets,settings['timeout'])
    rows = inventory(send)
    if boot(send)!=before:
        raise Halt('Unexpected reboot. Check containers manually.')
    eligible = [i for i in done if stopped(rows,i,targets[i])]
    if not ok or len(eligible)!=len(targets) or any(
            row[1] not in ('exited','created') for row in rows.values()):
        if eligible:
            note('Stop incomplete. Attempting to restart '+', '.join(targets[i][0] for i in eligible), stage='Restoring containers…')
            try:
                change(send,eligible)
            except Exception:
                # A lost reply never justifies repeating a start.
                note('Restart response unavailable.')
            check = inventory(send)
            recovered = [targets[i][0] for i in eligible if i in check and
                         check[i][:2]==(targets[i][0],'running')]
            if recovered:
                note('Running again: '+', '.join(sorted(recovered))+'.')
        raise Halt('Stop incomplete. Verify containers manually.')
    note('All reviewed containers stopped.')


def restore(send,plan,after,note):
    targets = plan[1]
    deadline = time.monotonic()+120
    requested = None
    pending = [t[0] for t in targets.values()]
    while time.monotonic()<deadline:
        try:
            rows = inventory(send)
        except Exception:
            time.sleep(5)
            continue
        if boot(send)!=after:
            raise Halt('Boot ID changed again. Check containers manually.')
        if requested is None:
            ids = [i for i,t in targets.items() if stopped(rows,i,t)]
            requested = [targets[i][0] for i in ids]
            if ids:
                note('Starting '+', '.join(targets[i][0] for i in ids), stage='Starting containers…')
                try:
                    change(send,ids)
                except Exception:
                    note('Start response unavailable. Checking state without retrying.')

            note('Checking container health.', stage='Verifying containers…')
            if ids:
                continue
        pending = [name for i,(name,_) in targets.items()
                   if i not in rows or rows[i][:2]!=(name,'running')
                   or rows[i][-1] not in ('none','healthy')]
        if not pending:
            note('All reviewed containers running.')
            return dict(requested=requested,
                        healthy=[t[0] for i,t in targets.items() if rows[i][-1]=='healthy'])
        time.sleep(5)
    raise Halt('Check Docker manually. Could not verify '+', '.join(pending))


def inspect_recovery(send, checkpoint):
    """Read-only. Never target a replacement container by its old name."""
    current = boot(send)
    rows = inventory(send)
    if boot(send)!=current:
        raise Halt('Server restarted during the check. Check again.')
    results = []
    for ident,name in checkpoint['names'].items():
        row = rows.get(ident)
        if not row:
            status = 'Original container missing'
        elif row[0]!=name:
            status = 'Container renamed'
        elif row[1]!='running':
            status = row[1]
        elif row[-1]=='none':
            status = 'Running'
        else:
            status = 'Running · '+row[-1]
        results.append(dict(name=name,status=status))
    return dict(rebooted=current!=checkpoint['before'],containers=results)


def reboot_summary(event):
    """Only summarize completed operations. Older entries have text alone."""
    if (event.get('kind')!='Reboot' or event.get('outcome')!='Completed'
            or event.get('status')!='Reboot confirmed'):
        return None
    result = event.get('dockerResult')
    if result is None:
        # Match the complete historical success message, never partial failures.
        match = re.fullmatch(
            r'Stopping (.+?) All reviewed containers stopped\. Requesting reboot\. '
            r'Waiting for a changed boot ID\. (?:Automatic restore skipped\.|'
            r'Boot ID changed\. Waiting for Docker\. (?:Starting (.+?) )?'
            r'(?:Checking container health\. )?All reviewed containers running\.)',
            event.get('detail') or '')
        if not match:
            return None
        result = dict(stopped=match[1].split(', '))
        if not event['detail'].endswith('Automatic restore skipped.'):
            result['requested'] = match[2].split(', ') if match[2] else []
    if not isinstance(result,dict) or not result.get('stopped'):
        return None
    summary = {}
    for key in ('stopped','requested','healthy'):
        if key not in result:
            continue
        names = result[key]
        if (not isinstance(names,list) or len(names)>64 or
                not all(isinstance(n,str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]*',n) for n in names)
                or len(set(names))!=len(names) or not set(names)<=set(result['stopped'])):
            return None
        summary[key] = names
    return summary
