# Multimin · One dashboard for your Webmin servers

I kept signing in to my Webmin servers one at a time just to see what needed updating. I built Multimin with help from AI coding tools for my own homelab. If you have a few servers of your own, I hope it saves you some time too.

**Experimental beta 0.1.0-beta.3 · Linux AMD64 and ARM64**

Check APT updates across servers, install selected packages and review what changed. Monitor services, Docker containers and certificate expiry. See uptime and reboot flags at a glance.

**New in beta.3** · Reboot a remote Docker host through Webmin. Review the running containers, choose whether to stop and restart them, then check Activity to see what came back. This is optional and requires no Docker socket mount in Multimin. Have another way into the server if a VPN or proxy might go down. [Read the reboot and recovery guide](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#docker-assisted-reboots).

## Try the demo

Run the following command, then open [Multimin on this computer](http://127.0.0.1:8788).

```sh
docker run --rm --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true --pids-limit 128 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  -e DEMO=1 -p 127.0.0.1:8788:8080 nib101/multimin:0.1.0-beta.3
```

On Atlas, click **Reboot required**, check **Stop running Docker containers before reboot** and select **Review containers**. Confirm the simulation and watch the progress. In **Activity**, expand **Reboot confirmed** to see the results.

Try installing a package on Nova. In Certificates, inspect Orion to practice expired certificate recovery with a sample fingerprint. Review both operations in Activity. Press Ctrl+C to stop. Starting again resets the demo.

The demo uses fictional servers and has no login. Keep it on loopback.

## Installation

### Quick start with Docker Compose

**Upgrading from beta.1 or beta.2?** [Back up and wait for jobs to finish](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#before-stopping-or-upgrading). Keep your existing folder, volumes and settings. Change the image tag in your Compose file to `nib101/multimin:0.1.0-beta.3` and run `docker compose pull multimin && docker compose up -d multimin`. Skip the wizard.

For a new installation, you’ll need Docker with the Compose plugin on AMD64 or ARM64. Choose one way to get started.

- **Prefer a download?** Extract the [starter ZIP](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.3/multimin-0.1.0-beta.3-install.zip) into a new folder and follow `INSTALL.md`. It includes backup and restore tools.
- **Prefer to copy and paste?** Follow the three steps below.

**Keep Multimin private.** It saves Webmin logins that can give full control of your servers. These steps allow access only from the Docker host or through an SSH tunnel. Never expose Multimin directly to the internet.

**1. Create a folder** called `multimin` and open it in your terminal.

<details>
<summary><strong>2. Copy this configuration into a file named compose.yaml in that folder</strong></summary>

```yaml
x-runtime: &runtime
  image: nib101/multimin:0.1.0-beta.3
  read_only: true
  cap_drop: [ALL]
  security_opt: ["no-new-privileges:true"]
  pids_limit: 128
  logging:
    driver: local
    options: {max-size: "5m", max-file: "3"}
  tmpfs:
    - /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777

services:
  multimin:
    <<: *runtime
    restart: unless-stopped
    mem_limit: 512m
    cpus: 2.0
    ports: ["127.0.0.1:8787:8080"]
    volumes:
      - storage:/data
      - credentials:/run/mm-secrets:ro
      - ./certs:/certs:ro
    environment:
      PASSWORD_HASH_FILE: /run/mm-secrets/admin.hash
      MONITOR: "1"
      SECURE_COOKIES: ${SECURE_COOKIES:-0}
      PUBLIC_ORIGIN: ${PUBLIC_ORIGIN:-}
      TRUSTED_PROXY: ${TRUSTED_PROXY:-}
      KEY_FILE: /run/mm-secrets/key
  wizard:
    <<: *runtime
    profiles: [setup]
    ports: ["127.0.0.1:8787:8080"]
    entrypoint: ["python", "wizard.py"]
    healthcheck:
      disable: true
    logging:
      driver: none
    volumes:
      - storage:/data:ro
      - credentials:/run/mm-secrets
volumes:
  storage:
  credentials:
```

</details>

**3. Run the setup wizard** from that folder. Leave the terminal open while you create your account.

```sh
mkdir -p certs
docker compose run --rm --service-ports wizard && docker compose up -d multimin
```

Open the **private link** printed in the terminal within 15 minutes. Keep it secret. Choose a password of at least 15 characters and save it in your password manager. After the dashboard starts, sign in as `admin` in the same tab. The wizard offers two-factor authentication, alerts, themes and your first Webmin connection.

<details>
<summary>Running Docker on another computer?</summary>

On your own computer, replace `user@docker-host` with your SSH login and the address of the machine running Docker.

```sh
ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 user@docker-host
```

Leave that terminal open and use the full private link printed by the wizard. On future visits, open [Multimin](http://127.0.0.1:8787). Press Ctrl+C when you’re done.

</details>

The `storage` and `credentials` volumes keep your data and keys across restarts. Keep the same folder and Compose project name. **Never run `docker compose down -v` on your installation.** It deletes both volumes.

### Complete installation package

To add backup and restore tools to the copy-and-paste installation, replace only `compose.yaml` with the matching file from the starter ZIP. Stay in the same folder, skip setup and verify your first backup.

### Advanced configuration

[HTTPS reverse proxy](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#https-reverse-proxy) · [Backup and restore](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#encrypted-backups-and-relocation) · [Pushover](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#scheduled-checks-and-pushover)

Start with a disposable Debian or Ubuntu machine and [connect your first Webmin server](https://github.com/nib-101/Multimin#connect-your-first-server).

[Operator guide](https://github.com/nib-101/Multimin/blob/main/docs/guide.md) · [Security policy](https://github.com/nib-101/Multimin/blob/main/SECURITY.md) · [MIT license](https://github.com/nib-101/Multimin/blob/main/LICENSE)

Two AI-assisted reviews and automated checks have helped me improve Multimin. It has not undergone an independent human security review. This is an independent project with no affiliation with Webmin.

Third-party notices are under `/usr/share/doc/multimin` in the image. [Download the corresponding source and third-party notices](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.3/multimin-0.1.0-beta.3-redistribution.zip).
