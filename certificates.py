"""Inspection and single-host rotation of Webmin's default combined PEM."""
import http.client
import logging
import ipaddress
import re
import secrets
import time
from datetime import datetime, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa

PEM = '/etc/webmin/miniserv.pem'
FIELDS = {'countryName': 'COUNTRY_NAME', 'stateOrProvinceName': 'STATE_OR_PROVINCE_NAME',
          'cityName': 'LOCALITY_NAME', 'organizationName': 'ORGANIZATION_NAME',
          'organizationalUnitName': 'ORGANIZATIONAL_UNIT_NAME', 'emailAddress': 'EMAIL_ADDRESS'}


def fingerprint(cert):
    return cert.fingerprint(hashes.SHA256()).hex(':').upper()


def describe(cert):
    now = datetime.now(timezone.utc)
    start, end = cert.not_valid_before_utc, cert.not_valid_after_utc
    validity = 'expired' if now > end else 'future' if now < start else 'valid'
    try:
        cert.verify_directly_issued_by(cert)
        signed = True
    except (InvalidSignature, ValueError, TypeError, UnsupportedAlgorithm):
        signed = False
    fields = {}
    names = []
    unsupported = False
    for attr in cert.subject:
        if attr.oid == x509.NameOID.COMMON_NAME:
            names.append(attr.value)
        for key, oid in FIELDS.items():
            if attr.oid == getattr(x509.NameOID, oid):
                fields[key] = attr.value
    try:
        for san in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value:
            if isinstance(san, x509.DNSName):
                names.append(san.value)
            else:
                unsupported = True
    except x509.ExtensionNotFound:
        pass
    subject = cert.subject.rfc4514_string()
    if len(subject)>4096 or len(names)>128 or any(len(name)>255 for name in names):
        raise ValueError('Certificate metadata too large')
    return dict(pin=fingerprint(cert), subject=subject,
                validity=validity, starts=start.isoformat(), expires=end.isoformat(),
                selfSigned=signed, fields=fields, names=list(dict.fromkeys(names)),
                unsupported=unsupported, checked=int(time.time()))


def plan(info, address, country):
    if not info['selfSigned'] or info['validity'] == 'future' or info['unsupported']:
        raise ValueError('Only self-signed DNS certificates are supported')
    host = address.split(':')[0]
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError('Connect by DNS name to renew')
    names = list(dict.fromkeys([host] + info['names']))
    if any(len(n) > 253 or not all(re.fullmatch(r'[A-Za-z0-9-]{1,63}', label)
                                  for label in n.split('.')) for n in names):
        raise ValueError('Unsupported DNS name')
    if not isinstance(country, str) or not re.fullmatch('[A-Z]{2}', country):
        raise ValueError('Enter a two-letter country code')
    fields = dict(info['fields'], countryName=country)
    if any(not re.fullmatch(r'[a-zA-Z0-9 ._@-]{1,64}', v) for v in fields.values()):
        raise ValueError('Unsupported certificate subject')
    return dict(fields, commonName=' '.join(names), days='1825', size='4096')


def read_public(rpc, path):
    return x509.load_pem_x509_certificate(rpc('cert_pem_data', path).encode())


def rotate(rpc, info, form, save_pending, probe):
    # No secrets, file paths or RPC method names are accepted from the browser.
    suffix = secrets.token_hex(12)
    staged = PEM + '.new-' + suffix
    backup = PEM + '.backup-' + suffix
    if rpc('resolve_links', PEM) != PEM or fingerprint(read_public(rpc, PEM)) != info['pin']:
        raise ValueError('Default PEM does not match')
    if rpc('parse_ssl_key_form', form, staged):
        raise ValueError('Generation failed')
    try:
        cert = read_public(rpc, staged)
        new = describe(cert)
        key = cert.public_key()
        sans = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        if (not new['selfSigned'] or new['validity'] != 'valid' or new['pin'] == info['pin']
                or not isinstance(key, rsa.RSAPublicKey) or key.key_size != 4096
                or set(sans.get_values_for_type(x509.DNSName)) != set(form['commonName'].split())
                or new['fields'] != {k:v for k,v in form.items() if k in FIELDS}):
            raise ValueError('Staged certificate failed validation')
        if rpc('link_file', PEM, backup) != '1' or fingerprint(read_public(rpc, backup)) != info['pin']:
            raise ValueError('Backup failed')
        save_pending(backup, new['pin'])
    except Exception:
        # Generation finished, but activation has never been attempted.
        # Only this operation's random staging path may be removed.
        try:
            if rpc('unlink_file',staged)!='1':
                raise ValueError('Cleanup failed')
        except Exception:
            logging.getLogger(__name__).warning('Check Webmin for an unused staging file')
        raise
    if rpc('rename_file', staged, PEM) != '1':
        raise ValueError('Activation failed')
    try:
        rpc('restart_miniserv', 1)
    except (OSError, http.client.HTTPException):
        # The restart can end the old pinned connection before RPC cleanup.
        pass
    for _ in range(20):
        try:
            served = probe()
            if served['pin'] == new['pin'] and served['validity'] == 'valid':
                return served
        except OSError:
            pass
        time.sleep(1)
    raise ValueError('Activation unverified')
