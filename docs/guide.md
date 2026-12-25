# Multimin operator guide

[Back to Multimin](../README.md) · [Security policy](../SECURITY.md) · [Release checks](../RELEASE.md)

## What do you want to do?

| Task | Where to start |
| --- | --- |
| Try Multimin without connecting a server | [Demo](../README.md#try-the-demo) |
| Run the browser wizard on a fresh source install | [First sign-in](#start) |
| Check for a new Multimin version | [Updating Multimin](#updating-multimin) |
| Install it with Docker | [Quick start](../README.md#installation) |
| Check one server and choose updates | [First update](#operation) |
| Fix a certificate warning | [Self-signed](#self-signed-webmin-certificates) · [Expired](#certificate-monitoring-and-renewal) |
| Change how often you sign in | [Account settings](#admin-sign-in) |
| Reboot a Docker host | [Review containers](#docker-assisted-reboots) · [Check the result](#reading-the-reboot-report) · [Recover](#when-a-reboot-needs-review) |
| Watch services or containers | [Monitoring](#fleet-management-and-monitoring) |
| Get phone alerts | [Pushover](#scheduled-checks-and-pushover) |
| Find or clear past updates | [Activity](#activity-history-and-privacy) |
| Move or upgrade Multimin | [Backup and restore](#encrypted-backups-and-relocation) · [Upgrade checklist](#before-stopping-or-upgrading) |

## Scope

Multimin lets one administrator manage several Webmin servers. Try it on a Debian or Ubuntu test machine that uses APT. You don’t need to install a Multimin agent.

Webmin needs HTTPS, Basic authentication, permission to run remote commands (RPC) and the package updates module. Protect this login like a root password.

<details>
<summary>Tested versions and how Multimin talks to Webmin</summary>

Single and bulk installs were tested on two Debian 12 hosts running Webmin 2.680 and some updates in my homelab. Other versions may behave differently. The package updates module must provide `get_updates_error`.

Multimin tries native Webmin RPC first. If discovery returns HTTP 404, it can try XML-RPC, which requires `XML::Parser`. Later scans try native RPC again. Failed installs are never replayed over another connection. If closing a Webmin session fails, Multimin logs that separately and keeps the operation result.

</details>

## Start

**New installation from source** · Run this once in the repository folder. For the published image, use the [quick start](../README.md#installation). For an existing installation, [check the upgrade steps](#before-stopping-or-upgrading). The wizard will refuse to overwrite your data or credentials.

```sh
mkdir -p certs
docker compose run --rm --build --service-ports wizard && docker compose up -d --build multimin
```

1. Leave the terminal open. It prints a **private setup link** that expires in 15 minutes. Anyone with that link and access to the setup page could create the first account. Keep it out of screenshots and chat.
2. Open the full link on the Docker host. Choose a password of at least 15 characters and save it in your password manager. The setup service creates your encryption key and closes. Wait for the sign-in page.
3. Sign in as `admin`. In the same tab you can enable two-factor authentication, schedule software update checks for your Webmin servers, configure Pushover, choose a theme and connect your first server. Skip anything you don’t need. You can always use Settings, the top bar and Add server later.

**Docker on another machine?** On your computer run `ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 user@docker-host` using your SSH login and Docker host. Leave this terminal open too. Use the printed link exactly as shown, including the part after `#`. Keep the wizard on loopback. For LAN access to the finished dashboard use a [trusted HTTPS proxy](#https-reverse-proxy).

**Lost the link?** Reopen the original link from your terminal. If setup expired before you saved the password, run the wizard command again. If your account was created but startup was interrupted, run only `docker compose up -d --build multimin` and open [Multimin](http://127.0.0.1:8787).

<details>
<summary>Prefer to set the password in a terminal?</summary>

On a fresh installation use these commands instead of the wizard.

```sh
mkdir -p certs
docker compose run --rm --build setup
docker compose up -d --build multimin
```

</details>

Setup writes a random encryption key and a salted scrypt admin verifier to the separate credentials volume. The application mounts this volume read-only at /run/mm-secrets. Back it up separately from the storage volume. Losing the key prevents recovery of saved Webmin and Pushover credentials. Never run `docker compose down -v` on an installation you want to keep.

For the unauthenticated simulation on **127.0.0.1:8788** run
`docker compose --profile preview up -d --build demo`. Restart demo to reset it. Stop it with `docker compose --profile preview stop demo`.

## Admin sign-in

Sign in as `admin` using the password you chose during setup. Open **Settings → Account security**. Keep the dashboard private.

### Protect your account

1. Choose **Set up two-factor authentication** and confirm your password.
2. Scan the QR code in an authenticator app. Enter a six-digit code within five minutes.
3. Save all eight recovery codes in a password manager. Each works once. Turning two-factor authentication on or off signs out your other sessions.

**Lost your phone?** Select **Use a recovery code instead**. Use one recovery code with your password to sign in and a second to turn off two-factor authentication. Set it up again on your new phone. Keep at least two unused codes available.

### Stay signed in on a private device

The default settings lock the dashboard after 30 minutes without activity, after 12 hours total or when Multimin restarts. Background refreshes don’t keep you signed in.

Under **Session security**, choose how long you can be away and the longest a session can last. To skip repeated sign-ins on a private device, follow these steps.

1. Use HTTPS and enable two-factor authentication. Remembering devices is off by default.
2. Choose 1, 7 or 30 days under **Remember devices** and save the settings.
3. At your next sign-in, check **Remember this device** and use a fresh authenticator code. A recovery code won’t remember the browser.

Anyone who can use that browser can reopen the dashboard until the original deadline. After an idle lock, choose **Continue on this device**. Sensitive actions still require verification. **Sign out** forgets this browser. Use **Sign out everywhere** if you lose a device.

<details>
<summary>Deployment defaults, sign-in limits and recovery details</summary>

Sign in with the existing admin password on the Multimin page. The dashboard no longer accepts HTTP Basic authentication. Webmin authentication between Multimin and your servers is unchanged. Keep Multimin on a trusted private network. For HTTPS deployments, configure the external origin and trusted proxy below. This enables a Secure, host-only cookie with the __Host- prefix. The default Compose configuration supports plain HTTP on loopback for local use and SSH tunnels. Never expose that HTTP endpoint directly to the LAN or internet.

Multimin keeps up to 16 live sessions in memory. Use a stable password hash file so remembered devices survive restarts. Encrypted `/data/sessions.json` holds these settings and hashed device tokens. Fleet backups exclude this file.

Deployment defaults are SESSION_IDLE_MINUTES (15, 30, 60, 240 or 480), SESSION_MAX_HOURS (8, 12, 24 or 168) and REMEMBER_DAYS (0, 1, 7 or 30, default 0). Saved settings override these defaults.

Five failed sign-ins per source or 30 overall within one minute temporarily pause sign-in. Signed-in confirmations and two-factor changes share a separate five-failure budget per session per minute. Concurrent authentication attempts in the same category can receive a one-second retry response. Successful checks do not consume or clear this budget. Limits reset on worker restart. Add rate limiting at the reverse proxy as well.

Keep the host clock synchronized. The encrypted access.json file stores the factor and consumed-code state. Include it in backups. A stale restore may reinstate previously used recovery codes or earlier enrollment settings. Re-enroll after recovery. Treat write access to the data volume as administrative access.

</details>

### Confirming sensitive actions

After ten minutes, the next install, reboot confirmation, server addition or removal, certificate trust change or renewal, history cleanup or Pushover change or test requires your password and a fresh second factor if enabled. Verification rotates the session cookie without extending the absolute sign-in lifetime. Review short-lived confirmations again if they expire.

### HTTPS reverse proxy

Local mode accepts only localhost, 127.0.0.1 and [::1] Host values. Keep the loopback binding for local mode. For HTTPS use a containerized reverse proxy with a fixed address on a dedicated existing Docker network. Never trust a shared bridge gateway as the proxy. Other processes on the Docker host may share its address.

Set these variables in your private Compose environment to remove host port publishing with the proxy override.

```ini
PUBLIC_ORIGIN=https://admin.example
TRUSTED_PROXY=192.0.2.10
PROXY_NETWORK=private_proxy
COMPOSE_FILE=compose.yaml:compose.proxy.yaml
```

Confirm that `docker compose config` lists no published ports for multimin before starting it. Keep the resolved configuration private. Use the exact lower-case HTTPS origin without a trailing slash, including any non-default port. Use the fixed source IP Multimin sees for the proxy. The proxy must enforce HTTPS, preserve Host, overwrite X-Forwarded-Proto with https and set or append the actual client address as the last X-Forwarded-For entry. Do not trust inbound forwarding headers from browsers. Restrict access to the backend to this proxy. Changing its IP requires updating TRUSTED_PROXY. This mode automatically enables Secure cookies. Browser POST origins must match. API clients without Origin still need the custom header and authentication. The container health endpoint is independent of the proxy.

## Container security and verification

The runtime supports Linux AMD64 and ARM64. It runs as UID/GID 10001 with a read-only root filesystem, dropped capabilities, privilege escalation disabled and a 128-task limit. Compose mounts a writable data volume and a small temporary filesystem. Ensure any replacement data mount is writable by the configured user. The image has no shell or package manager. Use Docker logs for diagnostics.

The Dockerfile pins the multi-architecture Python base by digest. Python dependencies in requirements.lock have exact versions and SHA-256 hashes for both architectures. When refreshing, resolve Flask, cryptography, Gunicorn and tzdata together in the pinned builder for both targets. Review the full dependency list and wheel hashes against PyPI. Refresh the base digest regularly. Alpine libraries come from the signed distribution repositories at build time, so rebuild with a fresh package index and rescan each release image on both architectures.

```sh
docker build --pull --no-cache -t multimin:check .
docker run --rm --network none -v "$PWD:/app:ro" multimin:check python -m unittest
trivy image --scanners vuln --exit-code 1 --severity HIGH,CRITICAL multimin:check
```

Run the isolated Webmin lab below before deployment. Use the same scanned image for deployment and retain the previous image for rollback.

## Operation

1. Choose **Add server**. Enter a display name, a hostname or IPv4 address and the Webmin login. The default port is 10000.
2. Choose **Save and check**. You can safely stop after the check. If it fails, check the login, RPC permissions, package support and software repositories. For a certificate warning, [verify the certificate](#self-signed-webmin-certificates).
3. Open **Details** on one server. Select just the packages you want. Read the server and update counts on the confirmation button. **Clicking Confirm starts installation.**
4. Open **Activity** to check what changed. Check the reboot notice again after installation.

**Updating several servers?** Select them first. With none selected, **Review updates** includes all visible servers with updates. Up to six can run at once. APT chooses versions at installation time and may change related packages or restart services.

**Lost the connection?** Check Webmin before trying again. An installation can keep running after Multimin stops waiting.

<details>
<summary>Private certificates, network access and logs</summary>

For a private certificate authority, put its PEM certificates in `certs/` with a `.crt` extension. Server names must match their certificates. Run one worker and one replica.

The administrator can register any reachable Webmin address. Limit outgoing connections at the network boundary to approved destinations, DNS and any required Pushover or GitHub access. Verification reflects the target’s own reported package state. Independently confirm important changes.

Account event logs include the action and outcome for authentication, throttling, factor changes and sign-out. Use `docker compose logs multimin` to review them. These messages omit client addresses, usernames, cookies and submitted values. Operational logs can still identify managed servers. Compose uses the local logging driver with three 5 MB files per container. Replace or export logs under your own retention policy before recreating a container.

</details>

## Updating Multimin

**Settings → About Multimin** shows your installed version. Choose **Check for Multimin updates** to ask GitHub for public releases. A notice appears on the dashboard when a newer version is available. Open it for release notes and instructions for your installation.

- **Check for Multimin updates daily** is off by default. Enable it and choose **Save checks and alerts** for automatic checks. Checks run on the Multimin server with monitoring enabled. Manual checks work independently. Allow a minute between checks.
- **Pushover** can send one alert for each new version. Enable Pushover and the Multimin version alert, then save. Quiet hours and minimal messages still apply. This works for manual checks too.
- Beta builds include beta releases. A stable build looks for stable releases. Drafts are ignored. A failed check leaves the last successful result visible.
- Checks contact `api.github.com` over HTTPS. GitHub sees the connection address and a Multimin user agent. The request contains no Webmin credentials, server list or installed version. Comparison happens locally.

**Ready to update?** Read the release notes and follow the [upgrade checklist](#before-stopping-or-upgrading) first. Verify a backup and wait for running jobs. Multimin never updates itself.

For a Docker Hub installation, edit the pinned Multimin image tag in your existing Compose file to match the new release. Leave the folder, project name and volumes in place. Then run this command in that folder.

```sh
docker compose pull multimin && docker compose up -d multimin
```

For a source installation, switch to the reviewed release source in your existing project and run `docker compose up -d --build multimin`. Custom builds should follow their own deployment process. Check the dashboard and resume your schedule. Never run setup again during an upgrade.

## Before stopping or upgrading

Pause scheduled scans, wait for active jobs and avoid starting new work. Run this check immediately before stopping Multimin.

```sh
docker compose exec -T multimin python - <<'PY'
import json, pathlib, sys
p = pathlib.Path('/data/state.json')
hosts, events = json.loads(p.read_text()) if p.exists() else ({}, [])
if any(h.get('operation') or h['status'] in ('Checking','Installing','Rebooting','Renewing') for h in hosts.values()) or any(e.get('outcome')=='Running' for e in events):
    sys.exit('Jobs are active. Wait and repeat the check.')
print('No active jobs recorded.')
PY
```

This is a point-in-time check. It cannot cancel remote work. After an interrupted operation, verify the actual server state before retrying. Resume the previous schedule after startup.

## Migration

### Upgrade from the original generated .env

Keep the same Compose project name and storage volume. Wait for jobs to finish, stop the application and make a protected backup of the data and original credentials before upgrading. With the updated Compose file in place, run

```sh
docker compose stop multimin
docker compose run --rm --build -T setup migrate < .env
docker compose up -d --build multimin
```

The migration reads the original unquoted MULTIMIN_PASSWORD and MULTIMIN_KEY lines without executing the file. It checks the key against saved encrypted records, preserves the password and refuses to replace an existing credential set. Custom password formats may require a manual migration. Confirm login, server connectivity and notification settings before retiring old secrets. Remove the two legacy lines from the active .env after verification. Keep any required rollback copy encrypted and separate from the application.

### Change the admin password

With a verified backup available, stop the service and run the interactive helper in the existing Compose project. Supply the current password and a different new one of at least 15 characters. The helper replaces only the verifier. Two-factor settings remain in effect.

```sh
docker compose stop multimin
docker compose run --rm --build setup change-password
docker compose up -d multimin
```

### Encrypted backups and relocation

Use the offline Compose helpers from this checkout. They share no network with the fleet. The encrypted archive includes the server list, credentials and certificate pins, Activity, monitoring selections, notification settings and delivery state, admin verifier, application encryption key, and optional two-factor enrollment and recovery-code state. It also includes public custom CA files with simple names ending in .crt. The container image, reverse proxy, DNS, external environment settings, externally mounted overrides, live sessions and remote Webmin files are outside the archive.

The archive contains the application key. Protect the independent **backup key** separately. Anyone with both can read the entire backup. Losing that key makes the archive unrecoverable. Keep the original deployment until you have checked the restore. Copy the backup and key to separate protected off-host locations. Never put either in Git.

**Create a backup key once** under the account that runs Compose. Use Bash. Keep the final newline in this one-line key file.

```bash
umask 077
mkdir -p "$HOME/.config/multimin" "$HOME/Backups/Multimin"
key="$HOME/.config/multimin/backup.key"
(set -C; python3 -c 'from secrets import token_urlsafe; print(token_urlsafe(32)+"=")' > "$key")
```

**Back up** after all fleet jobs finish. Build the helper before redirecting its output. Stop the app for a consistent snapshot. The helper checks for running jobs and changes during collection. It accepts up to 64 MiB of input and rejects symlinks, non-regular files, unsafe CA names and PEM private keys in the CA directory.

```bash
(
  set -euo pipefail
  umask 077
  key="$HOME/.config/multimin/backup.key"
  archive="$HOME/Backups/Multimin/multimin-$(date -u +%Y%m%dT%H%M%SZ).mmbak"
  docker compose build backup
  docker compose stop multimin
  trap 'docker compose start multimin' EXIT
  set -C
  docker compose run --rm -T backup create < "$key" > "$archive.partial"
  cat "$key" "$archive.partial" | docker compose run --rm -T backup compare
  mv -n "$archive.partial" "$archive"
)
```

Compare checks the decrypted contents against the source. Only keep a completed .mmbak as a backup. To check a saved archive later, use the verify command below. It checks authentication, structure and credential decryption without comparing to the current fleet.

**Restore to a fresh deployment** using the same release. Use a separate Compose project name and empty storage and credentials volumes. Do not run setup first. The certs directory must be empty and readable by UID 10001. If the backup contains CA files it must also be writable by that UID. With standard rootful Docker on Linux, create an empty certs directory owned by 10001 with mode 0700 for that case. Adjust ownership for user namespace mappings if applicable.

```bash
set -o pipefail
key="$HOME/.config/multimin/backup.key"
archive="$HOME/Backups/Multimin/REPLACE_WITH_BACKUP_NAME.mmbak"
mkdir -p certs
docker compose build backup restore multimin
cat "$key" "$archive" | docker compose run --rm -T backup verify
cat "$key" "$archive" | docker compose run --rm -T restore
cat "$key" "$archive" | docker compose run --rm -T backup compare
```

Stop on any failure. The restore refuses nonempty destinations and verifies the files after writing. It places the application key last. If interrupted, inspect the destination and retry in new empty volumes. Never delete existing production volumes to clear an error.

For a rehearsal, leave the restored application stopped or use a network-isolated instance with MONITOR=0. For a real cutover, stop the original instance, restore the external settings, check the time zone and secure cookie setting, then run `docker compose up -d multimin` on the destination. Overdue scans and pending notifications can resume at startup. Confirm login, history and fleet connectivity. Older backups may re-enable previously consumed recovery codes or restore old certificate pins. Re-enroll two-factor authentication and review trust and notification settings after recovery. Do not run two schedulers against the same fleet.

The runtime also accepts KEY_FILE and PASSWORD_HASH_FILE paths for externally provisioned credentials. For compatibility, KEY and PASSWORD or PASSWORD_FILE are supported with custom Compose configurations. Avoid plaintext environment values. Set only one source per credential. File changes require a restart. Startup stops if stored credentials fail to decrypt. Never resolve this by generating a new key over existing data.

### Rotate encryption keys during an offline restore

Work on a verified backup copy. Set `key` and `archive` to the old key and archive paths. Use a fresh independent key on protected storage separate from the new archive. Run in Bash with a new filename for each output. In this example `newkey` points at a separate mounted key store. The helper rotates the application key and re-encrypts server credentials, notification keys and second-factor state. It leaves the original files and password verifier unchanged.

```bash
(
  set -euo pipefail
  umask 077
  set -C
  newkey=/mnt/private-keys/multimin-new.key
  next="$HOME/Backups/Multimin/rotated.mmbak"
  python3 -c 'from secrets import token_urlsafe; print(token_urlsafe(32)+"=")' > "$newkey"
  cat "$key" "$newkey" "$archive" | docker compose run --rm -T backup rotate > "$next"
  cat "$newkey" "$next" | docker compose run --rm -T backup verify
)
```

For recovery from one unwanted host record, append `--remove-address server.example:10000` immediately after `rotate`. This requires one exact address. It removes that server and its notification tracking and overrides from the new snapshot, retaining Activity. The input must still pass backup validation.

Restore the new archive with its new backup key to empty destinations as described above. Check the result before cutover. The original installation and old archives still use their previous keys. If credentials were exposed, also change the underlying Webmin and Pushover credentials, password and second factor. Re-encryption alone cannot invalidate old copies.

## Self-signed Webmin certificates

Open Details → View certificate. Compare the full SHA-256 fingerprint with the certificate on the server over a trusted channel. For example, on the server run `openssl x509 -in /etc/webmin/miniserv.pem -noout -fingerprint -sha256` if that is the configured certificate file. Choose Review certificate trust, enter the exact address including the port and paste the SHA-256 fingerprint from the trusted console. For a replacement, compare the old and new fingerprints and investigate unexpected changes. The confirmation is bound to your session, server, inspected certificate and previous trust state. Multimin rechecks the peer before saving. Approval expires in five minutes. This replaces issuer and hostname verification for that entry with an exact certificate match. Validity dates are still enforced. Repeat verification after renewal, or use Restore standard TLS to return to normal CA validation.

In Details or Review updates, packages start unchecked. Choose individual updates, all packages on one server, or all listed updates. Confirmation sends only selected packages. Each host rescans first and skips installation if its candidate list changed. APT can also change dependencies. The dashboard does not predict reboot requirements.
After successful live scans and installations, Multimin asks Webmin for the current system reboot flag. Unknown means the check was unavailable. Multimin never schedules a reboot.

## Certificate monitoring and renewal

The live Compose service inspects the TLS certificate presented by each enrolled address hourly without credentials. Certificates → Check certificates refreshes the inventory. Warning thresholds are local to your browser. Dates alone do not establish trust. Monitoring does not trigger renewal.

Renewal is experimental and manual, one server at a time. Tested on disposable Webmin 2.680 on Debian with native RPC, OpenSSL and the default combined key and certificate at /etc/webmin/miniserv.pem. Use only for directly served, self-signed DNS certificates. Avoid proxies, per-IP overrides, shared keys, separate key and cert files, and externally managed certificates. Verify this layout, keep console access and make an independent backup first. Do not make concurrent certificate changes.

Open Certificates → Inspect → Review renewal or Review recovery. Check names and country, then type the address including port. For expired or unpinned certificates obtain the fingerprint independently over trusted SSH or a console on the target.

```sh
sudo openssl x509 -in /etc/webmin/miniserv.pem -noout -fingerprint -sha256
```

Only proceed if you trust the original key. Paste the digest after the equals sign. Recovery authorizes sending stored credentials to that exact expired certificate for this operation only. Ordinary connections continue enforcing expiry. If the key may be compromised, replace it locally instead.

Multimin asks Webmin to generate a 4096-bit RSA key locally for 1825 days, preserving supported subject fields and DNS names and including the connection hostname. It verifies the staged public certificate, backs up the old combined PEM via a hard link, atomically renames the staged PEM over the original and restarts Webmin. It saves the new pin only after seeing the expected valid certificate on a fresh connection. Other clients may need to trust the new certificate.

If activation is interrupted, inspect the expected fingerprint and backup path in Certificates. Check the active PEM and served fingerprint from the console. For manual rollback, copy the verified backup with permissions preserved to a fresh temporary path in /etc/webmin, rename it over miniserv.pem and restart Webmin locally. Restoring an expired certificate restores its expired status. Resolve any discrepancy before reconnecting. After independent verification, reload the certificate and choose Review certificate trust. Confirm the exact address and paste the locally obtained fingerprint. Multimin accepts only a valid expected replacement or known previous certificate after a fresh handshake. An expired rollback needs local renewal. For other unresolved pending records re-enroll only after local verification. Multimin attempts cleanup when validation fails before activation. Backups and abandoned .new-* files contain private keys. Protect them and remove obsolete copies on the server after verification. No automatic rollback or scheduled renewal is performed.

## Fleet order and trust

Overview and Certificates share a sort mode per browser. Reorder opens the full fleet, including servers hidden by search. Drag a row or use the arrows, then save to store the custom order in Multimin. Alphabetical sorting leaves that order intact. New servers append to the custom list.

Valid self-signed certificates awaiting approval show Awaiting trust. Outside the configured warning window, manual renewal is under Advanced options. Inside it, renewal is prominent. Expired certificates use the recovery flow. Sorting and viewing certificates never change trust.

## Repeatable installation tests

From the project root, with Docker, Bash, curl, sha256sum and Python 3.10+ installed, run

```sh
bash tests/lab/build.sh
python3 tests/lab/run.py
```

The build downloads Webmin 2.680 and verifies the Debian archive checksum. The lab runs two disposable Webmin containers and an independent Multimin container on an internal Docker network with no published ports or production volumes. Each target starts with three tiny version 1 packages and a local APT repository offering version 2. The runner checks package versions directly using dpkg-query before and after installing one package on one host and then all remaining packages on both hosts. It checks automatic outage recovery with Gunicorn and MONITOR=1, disk utilization and Webmin status, simulated reboots, certificate rotation with multiple subject fields, rollback, replacement trust, unpinning and expired certificate recovery. The lab redirects the boot ID path for simulated reboots. Containers and the network are removed after the run. The cached test images can be reused with the second command. Never deploy the fixture image as a server.

## Activity history and privacy

Open Activity for the fleet or Details → View activity for a single server. Search names, addresses, packages and versions. Filter by server, action, outcome and local calendar dates. Expand an event to see the Webmin result, package changes, elapsed time, remaining updates and reboot status.

**Can I leave the default alone?** Yes. Under **Settings → Activity history**, Multimin keeps the last 5,000 records. Older finished actions drop off as new ones arrive. Clearing history never uninstalls software or changes a server.

- **Keep less history automatically.** Choose 7, 30, 90, 180 or 365 days and select **Review change**. Confirming immediately deletes older finished actions. The monitor checks again about once a minute. The 5,000-record cap still applies.
- **Clear history once.** Open **Clear history…**, choose one server or all servers, then choose which records to remove. Select **Review deletion**, check the count and type the confirmation within two minutes. This leaves the automatic setting alone.
- **Stop deleting by age.** Choose **Last 5,000 records (default)** and confirm the change. This won’t restore deleted history.

Running actions stay protected. Age is measured in full 24-hour periods from the recorded time.

<details>
<summary>What happens to old records when I remove a server?</summary>

Disconnecting a server removes its active configuration, encrypted login and notification tracking and overrides. By default, its Activity history remains. To remove its finished records too, check the erase option and type its exact address. Links use server IDs. Re-adding the same name creates a new ID. Legacy entries without IDs and older fleet summaries may still include identifying information. Only fleet-wide cleanup covers these entries. Removal does not modify remote servers. Cleanup cannot recall delivered or in-flight messages, erase downloads, clear already open tabs or change existing backups. It is logical deletion from the active files, not secure media erasure.

</details>

**Export CSV** uses the current Activity filters. The summary includes only local dates and counts grouped by action and outcome. The full export includes addresses, package names and versions, timestamps and operational details. Both files can reveal operational patterns. Store them privately. Browser certificate notifications are separate from Pushover and can show server names on the device.

## Fleet management and monitoring

**What does monitoring do?** It checks whether the services and containers you choose are running. For example, a running web server might still be showing an error page. Keep a separate website check if you need to know whether the page loads.

Open Details → Groups, tags & services to assign a server to multiple groups and tags. Use Monitoring → Configure to search systemd and init services (up to eight) and Docker containers (up to 128 per host). Selections persist across searches. Enter an exact service name if discovery misses it. Service names are checked with Webmin’s init module. The default is webmin. Status reflects Webmin’s service state, not application-level availability.

**Uptime** on Overview shows how long each server has been running. Hover over the time or open **Details** to see when it last started. Multimin estimates uptime between checks and shows a dash if the server is unreachable, rebooting or missing a reading from the last ten minutes.

Monitoring samples registered native RPC servers every five minutes. It reads fixed Linux system files for OS, kernel, CPU counters, available memory, uptime and boot time and uses Webmin for local filesystem totals. Containers may report host metrics. Missing measurements are shown as unknown. The sample timestamp indicates freshness.

Discovery uses fixed read-only commands through Webmin native RPC. It requires access to the init module and its command helper. The Docker CLI, timeout utility and access to the local Docker Engine must be available to Webmin. No Docker socket mount or new network listener is needed. Opening Configure queries both inventories. Periodic monitoring only queries Docker on hosts with selected containers, using one listing per sample. A container is tracked by name across recreations. Running reflects process state, while Healthy, Starting and Unhealthy reflect configured Docker health checks. Missing means a completed listing omitted the saved name. Unknown means Docker could not be queried reliably. No automatic restarts are performed.

On Overview, group and tag filters intersect with search. Package comparisons use the checked servers, or all visible servers if none are checked. Enter the exact APT name to compare installed versions. Security only uses Webmin’s security flag from a fresh update check. Multimin checks the flag again before installation. Repositories that omit this flag may have unclassified security fixes. APT can resolve additional dependencies.

Select the amber reboot count on Overview to filter the list. Select it again to clear the filter. The count follows your search, group and tag filters. A server can have all available packages installed and still need a reboot.

Select **Reboot required** in a server row or **Review reboot** in Details to review that server alone. You’ll still need to type the confirmation phrase. For a group, select the servers and use **Reboot selected**.

Reboot selected requires explicit selection, a successful native check and a single-use confirmation within 90 seconds. The countdown shows how much time remains. If it runs out while the confirmation is open, Multimin records **Reboot confirmation expired** in Activity. Choose **Review again** to refresh the list and keep your choices. Type the phrase again to confirm. Servers can go offline simultaneously. The worker requires a boot ID before sending one reboot request and polls for a changed boot ID for about five minutes. Check Activity and verify locally if unconfirmed. The lab substitutes a marker command for Webmin’s reboot command and does not exercise physical restarts.

### Docker-assisted reboots

**Try it first in the [demo](../README.md#try-the-demo).** Click **Reboot required** on Atlas. Select **Stop running Docker containers before reboot** and leave automatic startup checked. Choose **Review containers**. You should see `postgres` and `reverse-proxy`. The backup container is already stopped, so it stays out of the list.

![Reviewing two containers on the fictional Atlas server with 90 seconds to confirm](images/reboot.png)

Type the displayed phrase and confirm. The demo takes about 15 seconds. In **Activity**, expand **Reboot confirmed**. The proxy came up without a start request, and Multimin asked Docker to start the database. Both are running. Only the proxy has a health check. A running database may still be getting ready to accept connections.

**On a real server**, start with one machine you can reach directly. The Webmin account needs permission to reboot and run Docker commands. Multimin uses the Docker CLI on the target through native Webmin RPC. Keep the Docker socket out of Multimin’s own Compose file.

Leave **Stop running Docker containers before reboot** unchecked for a normal reboot. To use it, select up to six remote Docker servers, choose a stop timeout and select **Review containers**. Check each name before typing the confirmation phrase. The stop timer applies to each container. Choose 15, 30 (default), 60 or 120 seconds. Docker asks the containers to stop together and forces any still running to stop when their time runs out. If they all finish earlier, Multimin can proceed sooner. Consider extra time for databases to save their work. This timer is separate from the 90 seconds you have to confirm. Servers proceed independently.

Watch the amber indicator on Overview for progress as Multimin stops containers, waits for the server and checks Docker. Brief steps can finish between screen updates.

Keep **Start them again after reboot** checked to start the same containers once Multimin confirms the reboot. Multimin skips containers Docker already started and leaves previously stopped containers alone. It waits up to about two minutes for Docker and container health checks. Clearing this option still allows Docker’s own restart policies to run.

Use this only if you have another way to reach the server. Stopping a VPN or proxy can leave the server running with containers down. Multimin uses the local Docker socket on each target through Webmin. It requires 1–64 running containers per server and blocks its own host, paused or restarting containers, auto-removing containers and Swarm tasks. It doesn't run Compose or manage dependency order.

If a stop fails, Multimin cancels that server’s reboot and tries to restart containers it can confirm it stopped. If the connection drops, check **Activity** and the server console before trying again. An interrupted operation may need manual recovery.

### Reading the reboot report

Open **Activity**, filter by **Reboot**, then expand the event. Select a container count to see the names. **Original log** shows the sequence of events. Earlier records may only show the log if there isn’t enough information to build a summary.

- **Running without a start request** means Multimin found the container running without asking Docker to start it. Docker restart policies are one possible reason.
- **Start requested by Multimin** lists the containers Multimin asked Docker to start. The running count shows the result.
- **No health check configured** means Docker reported a running process. Check the application itself before relying on it.

### When a reboot needs review

If you see **Check Docker in Details**, open **Details → Check Docker → Check now**. This reads the boot ID and the current status of each original container. A new container with the same name counts as a replacement. A changed boot ID means the server restarted since the attempt. It doesn’t tell you what triggered the restart.

Verify the services on the server and handle any missing or unhealthy containers. Then check the acknowledgment box and choose **Clear reminder**. Clearing the reminder records your review in Activity. It doesn't change anything on the server. Choose **Review later** if you’re unsure. Another reboot through Multimin is blocked until you clear the reminder.

The reminder survives update scans and Multimin restarts. Multimin keeps the original container names, IDs and boot ID with the server until the reminder is cleared or the server is removed. Clearing Activity alone leaves the reminder in place. Multimin won’t replay an interrupted reboot or repeat a start request after a lost response.

Certificates → Enable browser alerts requests permission for local notifications. Keep the dashboard open on HTTPS or localhost. The selected warning window, 14-day, 7-day and expired stages trigger once per certificate and stage in that browser. An in-app banner remains available without notification permission.

## Connection health

Unreachable describes the path from the Multimin container to Webmin. It does not establish that the host itself is down. Overview excludes unreachable servers from current and pending counts. Monitoring preserves the last successful sample as stale when available. Check the failure reason, outage start, last contact and last attempt in Details. Retry connection requests an immediate probe. Ordinary authenticated requests allow six seconds to connect, separately from operation timeouts.

Once a failure is detected, the production monitor retries the TLS handshake about once per minute. After contact returns, normal update checks resume for previously current servers, pending updates and failed checks. Certificate verification and pinning still apply. An uncertain install or reboot must be verified manually. Failed writes are never automatically replayed. Activity → Connection records outage and recovery transitions, with the observed duration on recovery.

## Scheduled checks and Pushover

You can schedule software update checks for your Webmin servers without setting up alerts. Under **Settings → Server update checks**, choose a schedule and select **Save checks and alerts**. This never installs updates.

**Want phone alerts?** In **Pushover**, enter your application token and user key. Choose **minimal alerts** to keep server names, update counts and your dashboard link out of messages. Enable Pushover, choose **Notification rules**, save and send a test. Tests send a real message even during quiet hours.

With Pushover enabled, **Reboot needs attention** is on by default for failed or interrupted reboots. **Reboot confirmed** is optional. Both apply to ordinary and Docker-assisted reboots. A reboot with an unresolved Docker check triggers the attention alert. If you leave startup to Docker, confirmation covers only the reboot.

### Schedule and delivery details

Open Settings (gear) to choose manual, hourly, six-hourly, twelve-hourly or daily update checks. Intervals start when saved. Daily checks follow the selected IANA time zone. Multimin resumes with one catch-up scan after downtime. It skips unreachable, busy and untrusted servers. Scheduled scans never install packages. Run one application worker with MONITOR=1 and persistent /data for scheduling and alert processing.

Register a Pushover application using the 72×72 PNG linked in Settings. Enter the app token and user key, save, then send a test. Tests use saved credentials, bypass quiet hours and can be sent before enabling automatic delivery. A successful response confirms acceptance by Pushover. Check Activity → Notification for results. Set a dashboard URL if you want a return link. Private URLs require your LAN or VPN.

Multimin encrypts Pushover credentials entered through Settings before storing them in /data/notifications.json. Keep the key and data private and back both up. Compose can set PUSHOVER_TOKEN, PUSHOVER_USER, PUSHOVER_DEVICE, PUSHOVER_SOUND, PUSHOVER_ENABLED (true or false) and MULTIMIN_URL. Nonempty overrides lock those fields in Settings. Removing an override restores the previous UI value. Avoid committing credentials. For external secrets, set PUSHOVER_TOKEN_FILE and PUSHOVER_USER_FILE to paths in read-only mounts in a custom Compose override. Leave the corresponding plain values empty. Environment variables are visible to Docker administrators.

Delivery is off by default. Once enabled, the next successful check reports outstanding versions and later checks report new versions. Ordinary and security package categories are independent. Scheduled scans combine results into one summary. Availability alerts are off by default. Override any rule by selecting a server under Notification rules. Failed samples count once each, unknown readings do not imply failure, and recovery requires a previously accepted outage alert. Service and Docker samples normally arrive every five minutes. Maintenance suppresses availability alerts during operations and for five minutes afterward. Quiet hours defer automatic delivery. Transient failures pause the queue for 15 minutes. Permanent HTTP client errors pause automatic delivery across restarts until you save corrected settings or a test succeeds. Ambiguous network failures can cause duplicates.

If you choose detailed alerts, Pushover receives titles, server names, event descriptions, selected service or container names, counts and the optional dashboard link. No Webmin passwords are sent. The notification engine needs outbound HTTPS to api.pushover.net. It cannot report loss of the Multimin host or its own internet connection while offline. Keep independent monitoring for those failures.

New configurations default to **Send minimal alerts without a link**. Existing explicit choices are preserved. Minimal alerts use a generic Multimin message. This also applies to test messages and suppresses the dashboard URL even when configured through Compose. Routing credentials, optional device and sound, and delivery timing remain visible to Pushover. Check Activity locally for the event.

## Remote data limits and monitor health

Multimin allows two concurrent connections per Webmin address. Each RPC HTTP exchange has an elapsed-time deadline including connection setup and response transfer. A connection attempt has at most six seconds. Typical RPC requests have 180 seconds, monitoring requests have 12 seconds and an install request has 900 seconds. An operation may involve several exchanges. A timeout cannot cancel work already running on Webmin. Check an uncertain installation directly before retrying.

A response can contain at most 8,000,000 bytes. Update scans accept up to 4,096 rows and 262,144 combined package name and version characters including separators. Individual names and versions are limited to 255 and 256 characters respectively. An invalid or oversized plan fails the check and prevents installation from that plan. Installed version lookups accept up to 20,000 records. Discovery accepts up to 10,000 lines and 1,048,576 characters. Missing or non-finite utilization readings appear as unknown. Legacy non-finite numbers in state.json become null on the next save.

The Docker health check calls GET /healthz. This unauthenticated endpoint returns only OK or Unavailable. With MONITOR=1 it requires a successful scheduling cycle within 150 seconds. Failed scheduling cycles retry every minute. Individual Webmin outages do not mark the dashboard unhealthy. Check individual samples and service status separately. An unhealthy status alone does not trigger a container restart.
