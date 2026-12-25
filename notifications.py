"""Notification policy and Pushover delivery. Only deliver() performs network I/O."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import http.client
import private_store
import releases
import json
import os
import re
import secrets
from urllib.parse import urlencode

CATEGORIES = {
    'updates':'Software updates available', 'security':'Security updates available',
    'installed':'Installation verified', 'failed':'Installation needs attention',
    'reboot':'Reboot required', 'offline':'Server unreachable', 'online':'Server reconnected',
    'service':'Service stopped', 'serviceUp':'Service recovered',
    'docker':'Container stopped or unhealthy', 'dockerUp':'Container recovered',
    'expiring':'Certificate expiring soon', 'expired':'Certificate expired',
    'rebootAttention':'Reboot needs attention', 'rebootDone':'Reboot confirmed',
    'renewal':'Certificate renewal needs attention'}
DEFAULTS = {k:k in ('updates','security','failed','reboot','expiring','expired','renewal','rebootAttention')
            for k in CATEGORIES}
BASE = dict(checkDaily=False,releasePush=False,enabled=False, minimal=True, device='', sound='', url='', schedule='manual', daily='08:00',
            zone='UTC', quiet=False, start='22:00', end='07:00', threshold=2, days=30)
ENV = {'token':'PUSHOVER_TOKEN','user':'PUSHOVER_USER','device':'PUSHOVER_DEVICE',
       'sound':'PUSHOVER_SOUND','url':'MULTIMIN_URL','enabled':'PUSHOVER_ENABLED'}


def deliver(config, title, message):
    if config.get('minimal'):
        title = 'Multimin'
        message = 'An event needs your attention. Open Multimin for details.'
    fields = dict(token=config['token'], user=config['user'], title=title[:240],
                  message=message[:1024])
    for k in ('device','sound'):
        if config[k]:
            fields[k] = config[k]
    if config['url'] and not config.get('minimal'):
        fields.update(url=config['url'], url_title='Open Multimin')
    conn = http.client.HTTPSConnection('api.pushover.net', timeout=10)
    try:
        conn.request('POST','/1/messages.json',urlencode(fields),
                     {'Content-Type':'application/x-www-form-urlencoded'})
        res = conn.getresponse()
        if res.status == 200 and json.loads(res.read(16384)).get('status') == 1:
            return True, 'Accepted by Pushover', False
        if 400<=res.status<500 and res.status not in (408,425,429):
            return False, f'Delivery paused (HTTP {res.status}). Check Pushover settings and save again.', True
        return False, f'Pushover returned HTTP {res.status}. Check credentials, device and quota.', False
    except Exception:
        return False, 'Could not confirm delivery. Check network and Pushover status.', False
    finally:
        conn.close()


def next_scan(cfg, now):
    schedule = cfg['schedule']
    if schedule == 'manual':
        return None
    if schedule != 'daily':
        return now + int(schedule)*3600
    local = datetime.fromtimestamp(now, ZoneInfo(cfg['zone']))
    hour, minute = map(int,cfg['daily'].split(':'))
    target = local.replace(hour=hour,minute=minute,second=0,microsecond=0,fold=0)
    if target.timestamp() <= now:
        target += timedelta(days=1)
    return int(target.timestamp())


def quiet(cfg, now):
    if not cfg['quiet']:
        return False
    current = datetime.fromtimestamp(now,ZoneInfo(cfg['zone'])).strftime('%H:%M')
    start,end = cfg['start'],cfg['end']
    return start <= current < end if start < end else current >= start or current < end


class Notifications:
    def __init__(self, path, cipher, environ=None):
        self.path, self.cipher = path, cipher
        self.data = private_store.read_json(path,{}) if path else {}
        if 'preferences' in self.data:
            self.data['preferences'] = {**DEFAULTS, **self.data['preferences']}
        env = os.environ if environ is None else environ
        self.managed = {k:env[v] for k,v in ENV.items() if env.get(v)}
        for name in ('token','user'):
            value = private_store.setting(ENV[name],env)
            if value:
                self.managed[name] = value
        if 'enabled' in self.managed:
            self.managed['enabled'] = self.managed['enabled'].lower() in ('1','true','yes')
        self.config = {**BASE, **self.data.get('settings',{}), **self.managed}
        if 'settings' not in self.data and env.get('TZ'):
            try:
                self.config['zone'] = ZoneInfo(env['TZ']).key
            except (ValueError,ZoneInfoNotFoundError):
                pass
        self.revision = secrets.token_hex(12)
        self.last = None

    def save(self):
        if self.path:
            raw = json.dumps(self.data)
            if raw != self.last:
                private_store.write_private(self.path,raw)
                self.last = raw

    def credentials(self):
        result = self.config.copy()
        for k in ('token','user'):
            if k not in self.managed:
                result[k] = self.cipher.decrypt(self.data[k].encode()).decode() if self.data.get(k) else ''
        return result

    def delivery_result(self, success, detail, permanent):
        if success:
            self.data.pop('deliveryPaused',None)
        elif permanent:
            self.data['deliveryPaused'] = detail
        self.save()

    def public(self):
        return dict(deliveryPaused=self.data.get('deliveryPaused'),settings={k:self.config[k] for k in BASE}, managed=list(self.managed),
                    stored={k:bool(self.managed.get(k) or self.data.get(k)) for k in ('token','user')},
                    labels=CATEGORIES, preferences=self.data.get('preferences',DEFAULTS).copy(),
                    overrides=self.data.get('overrides',{}), next=self.data.get('next'),
                    last=self.data.get('last'), revision=self.revision)

    def configure(self, body, hosts, now):
        if not isinstance(body,dict) or body.get('revision') != self.revision:
            raise ValueError('Reload Settings before saving.')
        cfg = body.get('settings')
        if not isinstance(cfg,dict) or cfg.keys()!=BASE.keys():
            raise ValueError('Incomplete settings.')
        cfg = {**cfg, **self.managed}
        if any(type(cfg[k]) is not type(v) for k,v in BASE.items()):
            raise ValueError('Invalid setting type.')
        if cfg['schedule'] not in ('manual','1','6','12','daily') or not 1<=cfg['threshold']<=10 or not 1<=cfg['days']<=365:
            raise ValueError('Check the scan interval, threshold and expiry days.')
        if any(not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',cfg[k]) for k in ('daily','start','end')):
            raise ValueError('Enter valid times.')
        if cfg['quiet'] and cfg['start']==cfg['end']:
            raise ValueError('Quiet hours must have different start and end times.')
        try:
            ZoneInfo(cfg['zone'])
        except (ZoneInfoNotFoundError,ValueError):
            raise ValueError('Use a time zone like America/New_York.') from None
        if cfg['url'] and not re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[\w./-]*)?',cfg['url']):
            raise ValueError('Enter a dashboard URL without credentials or a query.')
        if not re.fullmatch('[a-zA-Z0-9_-]{0,25}',cfg['device']) or not re.fullmatch('[a-zA-Z0-9_-]{0,64}',cfg['sound']):
            raise ValueError('Check the device and sound names.')
        prefs, overrides = body.get('preferences'), body.get('overrides')
        if not isinstance(prefs,dict) or prefs.keys()!=DEFAULTS.keys() or not isinstance(overrides,dict):
            raise ValueError('Invalid notification preferences.')
        for key, choices in [(None,prefs),*overrides.items()]:
            if (key is not None and key not in hosts or not isinstance(choices,dict)
                    or any(k not in DEFAULTS or type(v)!=bool for k,v in choices.items())):
                raise ValueError('Invalid override. Refresh the server list.')
        changes = {}
        for k in ('token','user'):
            if k in self.managed:
                continue
            value = body.get(k,'')
            if value:
                if not isinstance(value,str) or not re.fullmatch('[a-zA-Z0-9]{30}',value):
                    raise ValueError('Use a 30-character Pushover token and user key.')
                changes[k] = self.cipher.encrypt(value.encode()).decode()
            elif body.get('clear'):
                changes[k] = ''
            if cfg['enabled'] and not changes.get(k,self.data.get(k)):
                raise ValueError('Both Pushover credentials are required to enable delivery.')
        if any(self.config[k]!=cfg[k] for k in ('daily','zone','schedule')):
            self.data['next'] = next_scan(cfg,now)
        if not cfg['enabled'] or changes:
            self.data.pop('tracking',None)
        self.data.pop('deliveryPaused',None)
        self.config = cfg
        self.data.update(settings={k:cfg[k] for k in BASE if k not in self.managed},
                         preferences=prefs, overrides=overrides, **changes)
        self.revision = secrets.token_hex(12)
        self.save()

    def due(self, now):
        if not self.data.get('next') or now < self.data['next']:
            return False
        self.data.update(last=now,next=next_scan(self.config,now))
        self.save()
        return True

    def enabled(self, key, category):
        return self.data.get('overrides',{}).get(key,{}).get(category,
                    self.data.get('preferences',DEFAULTS)[category])

    def clean_hosts(self, hosts, invalidate=False):
        changed = False
        for field in ('tracking','overrides'):
            records = self.data.get(field,{})
            for key in set(records)-set(hosts):
                del records[key]
                changed = True
        if changed or invalidate:
            self.revision = secrets.token_hex(12)
            self.save()

    def state(self,key):
        return self.data.setdefault('tracking',{}).setdefault(key,{})

    def operation(self, key, h, event):
        if not self.config['enabled'] or not key:
            return
        st = self.state(key)
        kind, outcome = event['kind'], event['outcome']
        if outcome=='Running':
            if kind in ('Install','Reboot','Certificate'):
                st['maintenance'] = event['time']+600
            return
        if kind in ('Install','Reboot','Certificate'):
            st['maintenance'] = event['time']+300
        category = None
        if kind=='Reboot':
            if outcome=='Attention':
                category = 'rebootAttention'
            elif event['status']=='Reboot confirmed':
                category = 'rebootDone'
        if kind=='Install':
            category = 'installed' if outcome=='Verified' else 'failed'
        if kind=='Certificate' and outcome=='Attention':
            category = 'renewal'
        if category and self.enabled(key,category):
            st.setdefault('jobs',{})[event['id']] = [category,event['status']]
        if event['status'] in ('Current','Updates available'):
            packages = set(h['packages'])
            security = set(h.get('security',[]))
            wanted = {p for p in packages if self.enabled(key,'security' if p in security else 'updates')}
            pending = (wanted-set(st.get('known',[]))) | (wanted & set(st.get('pending',[])))
            st.update(known=sorted(wanted),pending=sorted(pending))
            if not wanted:
                st.pop('pending',None)
            if h.get('reboot') is not None:
                st['reboot'] = bool(h.get('reboot'))

    def observe(self,key,h,now):
        st = self.state(key)
        if h.get('status') in ('Installing','Rebooting','Renewing'):
            return
        link, metrics = h.get('link',{}), h.get('metrics',{})
        readings = {'host':('offline','online',link.get('checked'),bool(link.get('reason')),'Unreachable')}
        for field,category,default in [('services','service',['webmin']),('containers','docker',[])]:
            for name in h.get(field,default):
                value = metrics.get(field,{}).get(name,'Unknown')
                if link.get('reason') or value in ('Unknown','Starting','Removing'):
                    down = None
                else:
                    down = value not in ('Healthy','Running')
                readings[category+':'+name] = (category,category+'Up',metrics.get('checked'),down,value)
        checks = st.setdefault('checks',{})
        for name in list(checks):
            if name not in readings:
                del checks[name]
        for name,(bad,good,stamp,down,value) in readings.items():
            item = checks.setdefault(name,dict(count=0))
            if not stamp or stamp==item.get('stamp'):
                continue
            item.update(stamp=stamp)
            if stamp <= st.get('maintenance',0):
                item['count'] = 0
                item.pop('pending',None)
                continue
            if down is None:
                item['count'] = 0
                item.pop('pending',None)
                continue
            if down:
                if not item['count'] and not item.get('sent'):
                    item['since'] = stamp
                item['count'] += 1
                item['pending'] = bad if item['count']>=self.config['threshold'] and not item.get('sent') else None
            else:
                item['count'] = 0
                item['pending'] = good if item.get('sent') and self.enabled(key,good) else None
                if not item['pending']:
                    item['sent'] = False
            item['value'] = value

    def plans(self, hosts, now, scanning=False):
        """Produce deliveries with acknowledgements applied only after acceptance."""
        if self.data.get('deliveryPaused') or not self.config['enabled'] or not all(self.managed.get(k) or self.data.get(k) for k in ('token','user')):
            return
        for key,h in hosts.items():
            self.observe(key,h,now)
        if quiet(self.config,now):
            return
        release = self.data.get('release',{})
        tag = release.get('tag')
        if (self.config['releasePush'] and not release.get('failed') and releases.available(tag)
                and release.get('sent')!=tag and now-release.get('checked',0)<86400):
            yield None,'New Multimin version',f'{tag} is available. Open Settings for upgrade instructions.',('release',tag)
        updates, lines, count, secure = [], [], 0, 0
        for key,h in hosts.items():
            st = self.state(key)
            name = h['name'][:100]
            pending = [p for p in st.get('pending',[]) if self.enabled(key,
                       'security' if p in h.get('security',[]) else 'updates')]
            if pending and not scanning and h.get('status')=='Updates available':
                n = len(set(pending).intersection(h.get('security',[])))
                count += len(pending)
                secure += n
                lines.append(f'{name} · {len(pending)} new ({n} security)')
                updates.append((key,st['pending']))
            for uid,(category,status) in list(st.get('jobs',{}).items()):
                if self.enabled(key,category):
                    yield key,CATEGORIES[category],f'{name} · {status}',('job',uid)
                else:
                    del st['jobs'][uid]
            if not st.get('reboot'):
                st.pop('rebootSent',None)
            elif not st.get('rebootSent') and self.enabled(key,'reboot'):
                yield key,CATEGORIES['reboot'],name+' flagged a pending reboot.',('reboot',)
            cert = h.get('certificate',{})
            if cert.get('expires'):
                seconds = datetime.fromisoformat(cert['expires']).timestamp()-now
                category = 'expired' if seconds<=0 else 'expiring'
                marker = [cert.get('pin'),cert['expires'],category]
                if (seconds<=86400*self.config['days'] and self.enabled(key,category)
                        and marker!=st.get('certificate')):
                    yield key,CATEGORIES[category],name+' · Expiry '+cert['expires'][:10],('certificate',marker)
            if now < st.get('maintenance',0) or h.get('status') in ('Installing','Rebooting','Renewing'):
                continue
            for target,item in st['checks'].items():
                category = item.get('pending')
                if not category or not self.enabled(key,category):
                    continue
                label = name if target=='host' else name+' · '+target.split(':',1)[1]
                minutes = max(0,(item['stamp']-item['since'])//60)
                value = 'Reconnected' if category=='online' else item['value']
                yield key,CATEGORIES[category],f'{label} · {value} · {minutes} min since first failure',('check',target,category)
        if updates:
            title = f'{count} new software update'+('s' if count!=1 else '')
            yield None,title,f'{len(updates)} servers · {secure} security updates\n'+'\n'.join(lines),('updates',updates)

    def acknowledge(self,key,action):
        if action[0]=='release':
            self.data['release']['sent'] = action[1]
            return
        if action[0]=='updates':
            for server,sent in action[1]:
                st = self.state(server)
                st['pending'] = sorted(set(st.get('pending',[]))-set(sent))
            return
        st = self.state(key)
        if action[0]=='job':
            st['jobs'].pop(action[1],None)
        elif action[0]=='reboot':
            st['rebootSent'] = True
        elif action[0]=='certificate':
            st['certificate'] = action[1]
        elif action[0]=='check':
            item = st['checks'][action[1]]
            item['sent'] = action[2] in ('offline','service','docker')
            item['pending'] = None
