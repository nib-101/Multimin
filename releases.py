"""Compare published Multimin tags. Only contact the fixed public GitHub API."""
import http.client
import json
import os
import re
import time

VERSION = '0.1.0-beta.3'
BUILD = os.getenv('MULTIMIN_BUILD','source')
TAG = re.compile(r'v(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})(?:-beta\.([1-9]\d{0,7}))?',re.ASCII)


def order(tag):
    m = TAG.fullmatch(tag) if isinstance(tag,str) else None
    if m:
        major,minor,patch,beta = m.groups()
        return int(major),int(minor),int(patch),beta is None,int(beta or 0)


def latest(rows):
    if not isinstance(rows,list):
        raise ValueError('Invalid release list')
    choices = []
    for row in rows:
        if not isinstance(row,dict) or row.get('draft') is not False:
            continue
        tag = row.get('tag_name')
        version = order(tag)
        if not version or (row.get('prerelease') and version[3]):
            continue
        if version[3] or '-beta.' in VERSION:
            choices.append(tag)
    return max(choices,key=order)


def fetch():
    conn = http.client.HTTPSConnection('api.github.com',timeout=8)
    try:
        conn.request('GET','/repos/nib-101/Multimin/releases?per_page=30',
                     headers={'User-Agent':'Multimin','Accept':'application/vnd.github+json'})
        response = conn.getresponse()
        if response.status!=200:
            raise ValueError('Release list unavailable')
        raw = response.read(2097153)
        if len(raw)>2097152:
            raise ValueError('Release list too large')
        return latest(json.loads(raw))
    finally:
        conn.close()


def available(tag):
    return bool(order(tag) and order(tag)>order('v'+VERSION))


class Checks:
    def __init__(self,alerts,lock):
        self.alerts,self.lock = alerts,lock
        self.running = False
        self.retry = 0

    def status(self):
        data = self.alerts.data.get('release',{})
        tag = data.get('tag')
        return dict(version=VERSION,build=BUILD if BUILD in ('image','private') else 'source',
                    tag=tag if order(tag) else None,available=available(tag),
                    checked=data.get('checked'),failed=data.get('failed',False),running=self.running)

    def check(self,manual=False):
        with self.lock:
            now = int(time.time())
            previous = self.alerts.data.get('release',{})
            if self.running or time.monotonic()<self.retry:
                return False
            if not manual and (not self.alerts.config['checkDaily'] or
                               now-previous.get('attempt',0)<86400):
                return False
            self.running = True
            self.retry = time.monotonic()+60
        try:
            result = dict(previous,attempt=now)
            try:
                result.update(tag=fetch(),checked=now,failed=False)
            except (OSError,http.client.HTTPException,ValueError,RecursionError):
                result.update(failed=True)
            with self.lock:
                self.alerts.data['release'] = result
                self.alerts.save()
            return True
        finally:
            with self.lock:
                self.running = False
