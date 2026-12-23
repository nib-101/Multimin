# Multimin 0.1.0-beta.2

[Release downloads](https://github.com/nib-101/Multimin/releases/tag/v0.1.0-beta.2)

I started Multimin because I kept signing into my Webmin servers one at a time to check for updates. I wanted one place to see what needed attention and choose what to install. I built it with a lot of help from AI coding tools, tried it on my own machines, and thought it might be useful to someone else who runs a small homelab.

[Try the local demo](../README.md#try-the-demo) before connecting anything. Pick a package on Atlas, try a bulk update, then visit Certificates and practice recovering Orion's expired certificate. The servers and credentials in that walkthrough are fictional.

## New in beta.2

- Create your admin password in the browser with a one-time setup link. The remaining steps are optional. Existing installations go straight to sign-in.
- Choose your session limits and optionally remember a private browser with HTTPS and two-factor authentication. Sensitive actions still require verification.
- Check GitHub for Multimin releases, manually or daily, with optional Pushover alerts. Automatic checks are off by default.
- Find clearer settings for server updates, notifications and Activity history.

[Upgrade from beta.1](../README.md#installation) · [Back up first](guide.md#encrypted-backups-and-relocation)

## What to expect

- Check APT updates, select individual packages or security updates, and review each server's result in Activity.
- Group servers, compare package versions and monitor services, containers and certificate expiry. Pushover is optional.
- Verify self-signed Webmin certificates and practice renewal on a disposable host before considering a real replacement.

Start with one disposable Debian host. The integration lab uses Debian 12 and Webmin 2.680. Reboots in the lab are simulated. Package managers may pull in dependencies or restart services. Certificate replacement supports a limited set of configurations and can interrupt access. Keep a separate console available.

## Before installing or upgrading

Multimin is designed for one administrator on a private management network. Saved credentials can grant root access across the fleet. Use HTTPS, network restrictions and two-factor authentication. Two AI-assisted reviews and automated checks have helped me find and fix issues. There has been no independent human security review. Please read the [security policy](../SECURITY.md) before connecting a server.

For a new deployment, follow the [installation instructions](../README.md#connect-your-first-server). If you used a development snapshot, wait for active jobs to finish, record the exact previous revision and external configuration, then create and compare an [encrypted backup](guide.md#encrypted-backups-and-relocation). Keep its key separately. Test recovery before upgrading.

To roll back, stop the new instance, use the previous revision in a separate Compose project, restore the pre-upgrade archive into empty volumes and compare it. Restore the previous external configuration. Check sign-in, two-factor enrollment and fleet state before allowing outbound jobs. Keep the other instance stopped. Restoring the dashboard cannot undo changes already made on remote machines.
