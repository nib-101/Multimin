"""One external HTTPS origin behind one explicitly trusted proxy, or loopback."""
import ipaddress
import os
import re
from urllib.parse import urlsplit

from flask import abort, g, request


def configuration(origin, proxy):
    if not origin and not proxy:
        return None, None
    url = urlsplit(origin)
    if (url.scheme != 'https' or not url.hostname or url.port == 0
            or not re.fullmatch(r'[a-zA-Z0-9.-]+',url.hostname)
            or origin != 'https://' + url.hostname + (f':{url.port}' if url.port not in (None,443) else '')):
        raise ValueError('Set PUBLIC_ORIGIN to a canonical HTTPS origin without a trailing slash')
    return origin, ipaddress.ip_address(proxy)


origin, proxy = configuration(os.getenv('PUBLIC_ORIGIN',''),os.getenv('TRUSTED_PROXY',''))


def check():
    host = request.environ.get('HTTP_HOST','').lower()
    peer = request.remote_addr
    if origin:
        if peer != str(proxy) or host != origin[8:] or request.headers.get('X-Forwarded-Proto') != 'https':
            abort(403)
        try:
            peer = str(ipaddress.ip_address(request.headers.get('X-Forwarded-For','').split(',')[-1].strip()))
        except ValueError:
            abort(403)
        expected = origin
    else:
        if not re.fullmatch(r'(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?', host):
            abort(403)
        expected = request.scheme+'://'+host
    if request.method == 'POST' and request.headers.get('Origin',expected) != expected:
        abort(403)
    g.source = peer
