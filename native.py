"""Webmin regular RPC. Only the data-only wire format is supported."""
import logging
import re
from urllib.parse import quote, unquote_plus


def encode(value):
    if isinstance(value, dict):
        kind = 'HASH'
        parts = [item for pair in value.items() for item in pair]
    elif isinstance(value, (tuple, list)):
        kind, parts = 'ARRAY', value
    elif value is None:
        return 'UNDEF'
    else:
        return 'VAL,' + quote(str(value), safe='')
    return kind + ',' + ','.join(quote(encode(item), safe='') for item in parts)


def decode(text, depth=0, budget=None):
    if budget is None:
        budget = [400000]
    if depth > 12:
        raise ValueError('RPC nesting limit')
    if text == 'UNDEF':
        return None
    kind, sep, body = text.partition(',')
    if not sep:
        raise ValueError('Malformed RPC value')
    if kind == 'VAL':
        return unquote_plus(body)
    if kind not in ('HASH', 'ARRAY'):
        raise ValueError('Unknown RPC type')
    budget[0] -= body.count(',') + 1
    if budget[0] < 0:
        raise ValueError('RPC item limit')
    items = [decode(unquote_plus(x), depth+1, budget) for x in body.split(',')] if body else []
    if kind == 'ARRAY':
        return items
    if len(items) % 2:
        raise ValueError('Incomplete RPC map')
    return dict(zip(items[::2], items[1::2]))


def call(post, method, args):
    if method not in ('list_current', 'list_possible_updates', 'get_updates_error', 'check_reboot_required', 'package_install_multiple'):
        raise ValueError('Unsupported method')

    return module_call(post, 'package-updates', method, args)


def certificate_call(post, method, *args):
    if method=='unlink_file':
        if len(args)!=1 or not re.fullmatch(r'/etc/webmin/miniserv\.pem\.new-[0-9a-f]{24}',args[0]):
            raise ValueError('Invalid cleanup target')
    elif method not in ('cert_pem_data', 'parse_ssl_key_form', 'rename_file',
                      'link_file', 'restart_miniserv', 'resolve_links'):
        raise ValueError('Unsupported certificate method')
    return module_call(post, 'webmin', method, args)


def module_call(post, module, method, args):
    def request(**data):
        reply = decode(post(encode(data).encode('ascii')).decode('ascii').strip())
        if reply.get('status') != '1':
            raise PermissionError('Webmin denied RPC')
        return reply['arv'] if 'arv' in reply else reply['rv']

    session = request(action='require', module=module,
                      file=module+'-lib.pl', newsession=1)['session']
    if not isinstance(session, list) or len(session) != 2 or not all(
            isinstance(s, str) and len(s) <= 1024 and s.startswith('/') for s in session):
        raise ValueError('Invalid Webmin session')
    try:
        return request(action='call', module=module, func=method, args=args, session=session)
    finally:
        try:
            request(action='quit', session=session)
        except Exception as exc:
            # Cleanup cannot establish whether the original action ran.
            logging.getLogger(__name__).warning('Webmin session cleanup failed (%s)',type(exc).__name__)
