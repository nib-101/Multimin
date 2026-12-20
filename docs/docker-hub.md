# Multimin · One dashboard for your Webmin servers

I kept signing in to my Webmin servers one at a time just to see what needed updating. I built Multimin with help from AI coding tools for my own homelab. If you have a few servers of your own, I hope it saves you some time too.

**Experimental beta 0.1.0-beta.1 · Linux AMD64 and ARM64**

Check APT updates across servers, install selected packages and review what changed. Monitor services, Docker containers and certificate expiry. Practice recovering an expired Webmin certificate in the demo before trying it on a server.

## Try the demo

Run the following command, then open [Multimin on this computer](http://127.0.0.1:8788).

```sh
docker run --rm --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true --pids-limit 128 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  -e DEMO=1 -p 127.0.0.1:8788:8080 nib101/multimin:0.1.0-beta.1
```

Try installing a package on Atlas. In Certificates, inspect Orion to practice expired certificate recovery with a sample fingerprint. Review both operations in Activity. Press Ctrl+C to stop. Starting again resets the demo.

The demo uses fictional servers and has no login. Keep it on loopback.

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

Start with a disposable Debian or Ubuntu machine and [connect your first Webmin server](https://github.com/nib-101/Multimin#connect-your-first-server).

[Operator guide](https://github.com/nib-101/Multimin/blob/main/docs/guide.md) · [Security policy](https://github.com/nib-101/Multimin/blob/main/SECURITY.md) · [MIT license](https://github.com/nib-101/Multimin/blob/main/LICENSE)

Two AI-assisted reviews and automated checks have helped me improve Multimin. It has not undergone an independent human security review. This is an independent project with no affiliation with Webmin.

Third-party notices are under `/usr/share/doc/multimin` in the image. [Download the corresponding source and third-party notices](https://github.com/nib-101/Multimin/releases/download/v0.1.0-beta.1/multimin-0.1.0-beta.1-redistribution.zip).
