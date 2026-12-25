# Multimin 0.1.0-beta.3

[Release downloads](https://github.com/nib-101/Multimin/releases/tag/v0.1.0-beta.3)

I started Multimin because I kept signing into my Webmin servers one at a time to check for updates. I wanted one place to see what needed attention and choose what to install. I built it with a lot of help from AI coding tools, tried it on my own machines, and thought it might be useful to someone else who runs a small homelab.

## New in beta.3

For this update I focused on the question I usually have after restarting a server. Did everything come back?

- See uptime and amber reboot reminders on Overview. Review one server or several, with a countdown and a chance to review again if the confirmation expires.
- Optionally stop running Docker containers before a remote reboot. Multimin checks for a changed boot ID before starting the original containers that still need it. Previously stopped containers stay out of the plan.
- Follow progress on Overview. Expand the reboot in Activity to see which containers are running and which passed Docker health checks.
- Review interrupted reboots in Details. With Pushover enabled, attention alerts are on by default and successful reboot alerts are optional.
- Sign in more smoothly with password managers. The verification code and recovery code now have separate fields.

[Try the local demo](../README.md#try-the-demo) with the fictional Atlas server. [Read the reboot guide](guide.md#docker-assisted-reboots) before using it on a real machine. Docker can force a stop when its timer expires. Keep another way to reach the server, especially if it runs your VPN.

[Upgrade from beta.1 or beta.2](../README.md#installation) · [Back up first](guide.md#encrypted-backups-and-relocation)

## What to expect

- Check APT updates, select individual packages or security updates, and review each server's result in Activity.
- Group servers, compare package versions and monitor services, containers and certificate expiry. Pushover is optional.
- Verify self-signed Webmin certificates and practice renewal on a disposable host before considering a real replacement.

Start with one disposable Debian host. The integration lab uses Debian 12 and Webmin 2.680. Reboots in the lab are simulated. Package managers may pull in dependencies or restart services. Certificate replacement supports a limited set of configurations and can interrupt access. Keep a separate console available.

## Before installing or upgrading

Multimin is designed for one administrator on a private management network. Saved credentials can grant root access across the fleet. Use HTTPS, network restrictions and two-factor authentication. Two AI-assisted reviews and automated checks have helped me find and fix issues. There has been no independent human security review. Please read the [security policy](../SECURITY.md) before connecting a server.

For a new deployment, follow the [installation instructions](../README.md#connect-your-first-server). If you used a development snapshot, wait for active jobs to finish, record the exact previous revision and external configuration, then create and compare an [encrypted backup](guide.md#encrypted-backups-and-relocation). Keep its key separately. Test recovery before upgrading.

To roll back, stop the new instance, use the previous revision in a separate Compose project, restore the pre-upgrade archive into empty volumes and compare it. Restore the previous external configuration. Check sign-in, two-factor enrollment and fleet state before allowing outbound jobs. Keep the other instance stopped. Restoring the dashboard cannot undo changes already made on remote machines.
