# Security policy

Multimin is an experimental, single-administrator tool for a private management network. Access to the dashboard can grant control over all registered hosts. Use HTTPS, two-factor authentication and network restrictions. Keep independent, verified backups.

## Supported versions

There is no publicly supported release yet. During beta, security fixes will target the newest published beta only. Development snapshots may change without notice.

## Reporting a security issue

For a private evaluation, contact the maintainer through the same private channel used to arrange the review. Once a public repository is available, use **Security → Report a vulnerability** in the official repository. If the private reporting option is unavailable, do not file a public issue with sensitive details.

Include the revision or version, deployment type, impact and a minimal example using disposable data. Exclude real server names, credentials, session cookies, recovery codes, certificates with private keys, backups and unredacted logs. Only test systems you control. Please coordinate disclosure privately while the issue is investigated and a fix is prepared.

## Review status

The project has received AI-assisted source reviews, automated tests and isolated integration testing. It has not undergone an independent human security review.
