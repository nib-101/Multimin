![Multimin — One dashboard for your Webmin servers](docs/images/multimin.svg)

<p align="center">
  <strong>Beta 0.1.0-beta.1</strong> &nbsp; · &nbsp; Docker &nbsp; · &nbsp; AMD64 + ARM64 &nbsp; · &nbsp; <a href="LICENSE">MIT</a>
</p>
<p align="center">
  <a href="#try-the-demo">Try the demo</a> &nbsp; · &nbsp; <a href="#connect-your-first-server">Installation</a> &nbsp; · &nbsp; <a href="docs/guide.md">Operator guide</a> &nbsp; · &nbsp; <a href="SECURITY.md">Security</a>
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

## Connect your first server

Start with a disposable Debian or Ubuntu machine using APT. Multimin uses Webmin’s existing HTTPS RPC interface, so there’s no separate Multimin agent to install. You’ll need Webmin Basic authentication, RPC privileges and the package updates module. The [compatibility notes](docs/guide.md#scope) cover the tested versions and fallback behavior.

> [!WARNING]
> Treat saved Webmin credentials as root-equivalent. Keep the dashboard on a private management network. Use a trusted HTTPS proxy for LAN access and enable two-factor authentication. Never expose the dashboard directly to the internet.

For a **new installation from source**, run from the cloned repository. If you downloaded the prebuilt Compose starter, use INSTALL.md instead. If you already have data, follow the [migration guide](docs/guide.md#migration) instead.

```sh
mkdir -p certs
docker compose run --rm --build setup
docker compose up -d --build multimin
```

Open [127.0.0.1:8787](http://127.0.0.1:8787) on the Docker host or through an SSH tunnel. Sign in as `admin` with the password you just chose. Set up 2FA in **Settings → Account security**, then choose **Add server**.

Before trusting a self-signed certificate, verify its fingerprint from the server console or a trusted SSH session. Back up the encryption key and data before relying on the dashboard.

[HTTPS setup](docs/guide.md#https-reverse-proxy) · [Certificate trust](docs/guide.md#self-signed-webmin-certificates) · [Backup and restore](docs/guide.md#encrypted-backups-and-relocation) · [Pushover](docs/guide.md#scheduled-checks-and-pushover)

## Security and testing

I’ve spent a lot of time on security because a mistake here could affect several machines at once. Two AI-assisted reviews led to fixes and new tests. **Multimin hasn’t had an independent human security review.** Please evaluate it carefully and [report security concerns privately](SECURITY.md).

The [verification workflow](.github/workflows/verify.yml) runs on AMD64 and ARM64. It builds and scans the container, exercises sign-in and recovery, and tests individual and bulk updates on disposable Webmin servers. The reboot test uses a simulation. [Run the checks yourself](RELEASE.md#local-verification).

## License

[MIT](LICENSE). Third-party components retain their own licenses. Multimin is an independent project and is not affiliated with Webmin.
