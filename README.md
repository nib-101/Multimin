![Multimin — One dashboard for your Webmin servers](docs/images/multimin.svg)

<p align="center">
  <strong>Beta 0.1.0-beta.3</strong> &nbsp; · &nbsp; Docker &nbsp; · &nbsp; AMD64 + ARM64 &nbsp; · &nbsp; <a href="LICENSE">MIT</a>
</p>
<p align="center">
  <a href="#try-the-demo">Try the demo</a> &nbsp; · &nbsp; <a href="#installation">Installation</a> &nbsp; · &nbsp; <a href="docs/guide.md">Operator guide</a> &nbsp; · &nbsp; <a href="SECURITY.md">Security</a>
</p>

I built Multimin because checking for updates in my homelab meant opening one Webmin tab after another. I wanted to see which machines needed attention, pick the packages I was ready to install, and leave the rest for another day.

This is my first time sharing a project like this. I vibe coded much of it with AI help, and I use it on my own servers. If you’ve ever lost track of which machine you just updated, I hope it helps you too.

![Fleet overview in Violet dark mode. Uptime is visible for each server and Atlas needs a reboot.](docs/images/overview.png)

*All screenshots use fictional servers. The reboot flag shows what Webmin reports now. It can change after an update.*

## A maintenance run

1. **Find the right machines.** Filter by group or tag, then check the visible servers. Schedule future checks if you’d like a heads-up through Pushover.
2. **Choose what to install.** Compare package versions, select individual updates, or narrow the list to packages Webmin marks as security updates. Review the selection for each machine before starting a bulk install.
3. **Check the result.** See which versions Webmin reports afterward, look for services that haven’t come back, and search Activity for what changed. Reboots require a separate confirmation.
4. **Reboot when you’re ready.** Select the amber badge to review one server, or select several machines together. If you run Docker, you can review the running containers and choose whether Multimin should stop them and bring them back.

Scheduled checks never install packages. APT resolves versions and dependencies at install time.

## New in beta.3 · Rebooting a Docker host

I used to keep two custom commands in Webmin, one to stop my containers before a reboot and another to start them afterward. I wanted to know which containers actually came back. Now I can check that in Activity.

![Simulated Atlas reboot in Activity. Both containers are running. One passed a Docker health check and the other has no check configured.](docs/images/reboot-activity.png)

Docker assistance is optional. It uses Webmin on the remote server and leaves previously stopped containers alone. If the server runs your VPN or proxy, have another way to reach it before stopping anything. [See how it works and what to do if a reboot stalls](docs/guide.md#docker-assisted-reboots).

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

[Compose starter](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.3/multimin-0.1.0-beta.3-install.zip) · [Source and license materials](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.3/multimin-0.1.0-beta.3-redistribution.zip) · [Docker Hub](https://hub.docker.com/r/nib101/multimin)

**Prebuilt image** · Extract the Compose starter into a new folder, then run `docker compose --profile preview up -d demo` there. For a real installation, follow the included INSTALL.md.

**Build from source**

With Git, Docker and the Docker Compose plugin installed, run these commands on your computer. The demo uses simulated servers and requires no Webmin credentials.

```sh
git clone --branch v0.1.0-beta.3 https://github.com/nib-101/Multimin.git
cd Multimin
docker compose --profile preview up -d --build demo
```

Open [127.0.0.1:8788](http://127.0.0.1:8788). Everything in the demo is simulated. Keep this preview on loopback because it has no login.

- **Try a reboot.** On Atlas, select **Reboot required**, enable **Stop running Docker containers before reboot**, then choose **Review containers**. Type the phrase shown and confirm. Watch the amber indicator, then open **Activity → Reboot confirmed** to see which containers came back.
- **Try an update.** Select a few packages on Nova. Check Activity afterward to compare versions.
- **Try a certificate renewal.** Under **Certificates**, inspect Atlas to practice renewal or Orion to recover an expired certificate using a sample fingerprint.

Restart the demo container to reset the examples. To stop the demo, run the following command.

```sh
docker compose --profile preview stop demo
```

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

### Build from source

**First time with this source build?** Start the browser setup wizard in the project folder. Use this only for an empty installation.

```sh
mkdir -p certs
docker compose run --rm --build --service-ports wizard && docker compose up -d --build multimin
```

Open the private link printed in the terminal within 15 minutes. Choose your admin password in the browser and keep the terminal open until Multimin starts. Sign in to set up two-factor authentication, alerts, your theme and your first server. All steps after the password are optional.

[Setup help and remote access](docs/guide.md#start) · [Check for new Multimin releases](docs/guide.md#updating-multimin)

## Connect your first server

Try a Debian or Ubuntu test machine first. You’ll need Webmin with HTTPS, Basic authentication, remote command (RPC) access and the package updates module. [Check compatibility](docs/guide.md#scope).

1. Choose **Add server** and give the machine a name you’ll recognize.
2. Enter its Webmin address (for example, `server.lan:10000`) and Webmin login.
3. Choose **Save and check**. This looks for updates without installing anything.

**Self-signed certificate?** [Verify its fingerprint](docs/guide.md#self-signed-webmin-certificates) from the server console or a trusted SSH session before trusting it.

You can stop here. When you’re ready, [review your first update](docs/guide.md#operation). Back up your data and encryption key before relying on Multimin.

## Security and testing

I’ve spent a lot of time on security because a mistake here could affect several machines at once. Two AI-assisted reviews led to fixes and new tests. **Multimin hasn’t had an independent human security review.** Please evaluate it carefully and [report security concerns privately](SECURITY.md).

The [verification workflow](.github/workflows/verify.yml) runs on AMD64 and ARM64. It builds and scans the container, exercises sign-in and recovery, and tests individual and bulk updates on disposable Webmin servers. The reboot test uses a simulation. [Run the checks yourself](RELEASE.md#local-verification).

## License

[MIT](LICENSE). Third-party components retain their own licenses. Multimin is an independent project and is not affiliated with Webmin.
