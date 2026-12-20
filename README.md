![Multimin — One dashboard for your Webmin servers](docs/images/multimin.svg)

<p align="center">
  <strong>Beta 0.1.0-beta.1</strong> &nbsp; · &nbsp; Docker &nbsp; · &nbsp; AMD64 + ARM64 &nbsp; · &nbsp; <a href="LICENSE">MIT</a>
</p>
<p align="center">
  <a href="#try-the-demo">Try the demo</a> &nbsp; · &nbsp; <a href="#installation">Installation</a> &nbsp; · &nbsp; <a href="docs/guide.md">Operator guide</a> &nbsp; · &nbsp; <a href="SECURITY.md">Security</a>
</p>

I built Multimin because checking for updates in my homelab meant opening one Webmin tab after another. I wanted to see which machines needed attention, pick the packages I was ready to install, and leave the rest for another day.

This is my first time sharing a project like this. I vibe coded much of it with AI help, and I use it on my own servers. If you’ve ever lost track of which machine you just updated, I hope it helps you too.

![Fleet overview in Violet dark mode. Atlas and Cedar have updates available, and Cedar also has a reboot flag.](docs/images/overview.png)

*All screenshots use fictional servers. The reboot flag shows what Webmin reports now. It can change after an update.*

## A maintenance run

1. **Find the right machines.** Filter by group or tag, then check the visible servers. Schedule future checks if you’d like a heads-up through Pushover.
2. **Choose what to install.** Compare package versions, select individual updates, or narrow the list to packages Webmin marks as security updates. Review the selection for each machine before starting a bulk install.
3. **Check the result.** See which versions Webmin reports afterward, look for services that haven’t come back, and search Activity for what changed. Reboots require a separate confirmation.

Scheduled checks never install packages. APT resolves versions and dependencies at install time.

## A closer look

Multimin includes four illustrated themes, each with light and dark modes. Open a view below to see it full size.

<details>
<summary><strong>Monitoring · Lagoon</strong> — CPU, memory, disk, services and Docker containers</summary>

![Monitoring in Lagoon light mode with utilization gauges, uptime and individual service and container states](docs/images/monitoring.png)

Discover services and containers on each server and choose which ones to follow. A running service can still be unhealthy, so I keep a separate uptime monitor for end-to-end checks.

</details>

<details>
<summary><strong>Certificates · Rose</strong> — expiration warnings and self-signed renewal</summary>

![Certificate inventory in Rose dark mode showing Beacon inside the selected 60-day warning window](docs/images/certificates.png)

Check expiry dates across the fleet. For supported self-signed Webmin certificates, you can review a renewal, have Webmin generate the key on the server, and verify the replacement. [Read the trust and recovery steps](docs/guide.md#certificate-monitoring-and-renewal) before using this on a remote machine.

</details>

<details>
<summary><strong>Activity · Amber</strong> — searchable history and package versions</summary>

![Activity in Amber light mode with a package install expanded to show the previous, requested and installed versions](docs/images/activity.png)

Search by server, package or version. Export a daily summary or a detailed CSV, and choose how long to keep the history.

</details>

## Try the demo

[Compose starter](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.1/multimin-0.1.0-beta.1-install.zip) · [Source and license materials](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.1/multimin-0.1.0-beta.1-redistribution.zip) · [Docker Hub](https://hub.docker.com/r/nib101/multimin)

**Prebuilt image** · Extract the Compose starter into a new folder, then run `docker compose --profile preview up -d demo` there. For a real installation, follow the included INSTALL.md.

**Build from source**

With Git, Docker and the Docker Compose plugin installed, run these commands on your computer. The demo uses simulated servers and requires no Webmin credentials.

```sh
git clone --branch v0.1.0-beta.1 https://github.com/nib-101/Multimin.git
cd Multimin
docker compose --profile preview up -d --build demo
```

Open [127.0.0.1:8788](http://127.0.0.1:8788). Try selecting a few packages and running a simulated update. Under **Certificates**, inspect **Atlas** to practice renewal or **Orion** to recover an expired certificate using a sample fingerprint. Check **Activity** for the result. All certificate changes are simulated. Restart the demo container to reset the examples. Keep this unauthenticated preview on loopback.

```sh
docker compose --profile preview stop demo
```

## Installation

### Quick start with Docker Compose

For a **new installation**, create an empty folder named `multimin` and save the following as `compose.yaml` inside it. Use Docker with the Compose plugin on AMD64 or ARM64. Already running Multimin? See [migration](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#migration) first.

**Keep Multimin private.** This single-admin dashboard stores credentials that can grant root access. The example only listens on the Docker host’s loopback interface. Never expose it directly to the internet.

```yaml
x-runtime: &runtime
  image: nib101/multimin:0.1.0-beta.1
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
  setup:
    <<: *runtime
    profiles: [setup]
    network_mode: none
    entrypoint: ["python", "setup_credentials.py"]
    volumes:
      - storage:/data:ro
      - credentials:/run/mm-secrets
volumes:
  storage:
  credentials:
```

Run these commands in that folder. Setup asks you to choose an admin password of at least 15 characters and generates an encryption key. Run setup only once.

```sh
mkdir -p certs
docker compose run --rm setup
docker compose up -d multimin
```

Open [Multimin](http://127.0.0.1:8787) on the Docker host. Sign in as `admin` with your new password and enable two-factor authentication under **Settings → Account security**.

**Running Docker on another machine?** From your computer, run `ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 user@docker-host` with your SSH username and host. Leave the tunnel open and use the same link.

The `storage` and `credentials` volumes keep your data and keys across restarts. Keep the same folder and Compose project name. **Never run `docker compose down -v` on your installation.** It deletes both volumes.

### Complete installation package

The [Compose starter ZIP](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.1/multimin-0.1.0-beta.1-install.zip) includes the demo, backup and restore services, and INSTALL.md. For a fresh install, extract it and follow INSTALL.md. If you used the quick start, replace only `compose.yaml` in the same folder with the matching starter file to add those services. Skip setup and verify a backup before relying on Multimin.

### Advanced configuration

[HTTPS reverse proxy](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#https-reverse-proxy) · [Backup and restore](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#encrypted-backups-and-relocation) · [Pushover](https://github.com/nib-101/Multimin/blob/main/docs/guide.md#scheduled-checks-and-pushover)

### Build from source

For a fresh source install, run these commands inside the cloned repository using its original Compose file.

```sh
mkdir -p certs
docker compose run --rm --build setup
docker compose up -d --build multimin
```

## Connect your first server

Start with a disposable Debian or Ubuntu machine using APT. Multimin uses Webmin’s existing HTTPS RPC interface, so there’s no separate Multimin agent to install. You’ll need Webmin Basic authentication, RPC privileges and the package updates module. The [compatibility notes](docs/guide.md#scope) cover the tested versions and fallback behavior.

Choose **Add server** after signing in. Before trusting a self-signed certificate, verify its fingerprint from the server console or a trusted SSH session. Back up the encryption key and data before relying on the dashboard.

## Security and testing

I’ve spent a lot of time on security because a mistake here could affect several machines at once. Two AI-assisted reviews led to fixes and new tests. **Multimin hasn’t had an independent human security review.** Please evaluate it carefully and [report security concerns privately](SECURITY.md).

The [verification workflow](.github/workflows/verify.yml) runs on AMD64 and ARM64. It builds and scans the container, exercises sign-in and recovery, and tests individual and bulk updates on disposable Webmin servers. The reboot test uses a simulation. [Run the checks yourself](RELEASE.md#local-verification).

## License

[MIT](LICENSE). Third-party components retain their own licenses. Multimin is an independent project and is not affiliated with Webmin.
