# Ansible Role: UniFi OS Server

Installs Ubiquiti UniFi OS Server, and everything it needs, on RHEL and Debian
based distributions.

UniFi OS Server ships as a self-extracting installer that runs the console
inside a rootful Podman container. This role handles the prerequisites Ubiquiti
documents but does not install (podman, slirp4netns, uidmap), resolves the
correct installer for the host architecture, verifies it, runs it, and opens the
required ports.

## Requirements

The host must be x86-64 or arm64, run systemd, and provide glibc 2.31 or later.
Ubiquiti's documented minimums — podman 4.9.3, slirp4netns 1.2, 2 GB RAM and
10 GB free storage — are asserted before installation and can be relaxed with
`unifi_os_server_assert_requirements`.

Podman 4.9.3 is the practical floor for distribution support. Ubuntu 24.04 LTS
and Debian 13 satisfy it from their own repositories; Ubuntu 22.04 (podman 3.4)
and Debian 12 (podman 4.3) do not, and will fail the assertion unless a backport
repository is configured first.

Collections used by this role:

```yaml
collections:
  - name: ansible.posix
  - name: community.general
```

## Role Variables

Available variables are listed below. For default values see `defaults/main.yml`:

```yaml
# Release selection
unifi_os_server_version: latest        # or an exact release, e.g. '5.1.37'
unifi_os_server_channel: release

# Installer acquisition, highest precedence first
unifi_os_server_installer_local_path: ""
unifi_os_server_installer_url: ""
unifi_os_server_installer_checksum: ""
unifi_os_server_installer_args: ""
unifi_os_server_installer_stdin: "y"   # answers the installer's Proceed? prompt
unifi_os_server_api_url: https://fw-update.ubnt.com/api
unifi_os_server_verify_checksum: true
unifi_os_server_download_dir: /var/tmp

# Behaviour
unifi_os_server_install_prerequisites: true
unifi_os_server_install_application: true
unifi_os_server_force_reinstall: false
unifi_os_server_assert_requirements: true

# Service and identity
unifi_os_server_service_name: uosserver
unifi_os_server_service_enabled: true
unifi_os_server_service_state: started
unifi_os_server_console_users: []

# Migration from the legacy UniFi Network Server (see below)
unifi_os_server_migrate_legacy_network: false
unifi_os_server_legacy_services: [unifi, mongod]
unifi_os_server_legacy_paths: [...]          # Debian package and tarball layouts
unifi_os_server_legacy_extra_paths: []
unifi_os_server_legacy_backup_dirs: [...]
unifi_os_server_legacy_backup_file: ""
unifi_os_server_legacy_backup_max_age_hours: 24
unifi_os_server_legacy_archive_dir: /var/backups/unifi-network-legacy

# Networking
unifi_os_server_web_port: 11443
unifi_os_server_manage_firewall: true
unifi_os_server_firewalld_zone: public
unifi_os_server_include_optional_ports: false
```

Ubiquiti's installer URLs are opaque, per-build blobs — the version alone cannot
be turned into a URL. With `unifi_os_server_version: latest` the role asks the
Ubiquiti firmware API for the newest build matching the host's architecture and
uses the SHA256 checksum the API returns. Pin a release by setting an exact
version, or bypass discovery entirely with `unifi_os_server_installer_url` or
`unifi_os_server_installer_local_path`.

Set `unifi_os_server_install_application: false` to install and verify the
prerequisites only. This is what the Molecule scenarios do, because an 800 MB
installer that boots a rootful container cannot run inside a test container.

## Development

Open the repo in the devcontainer; `postCreateCommand` links the role onto the
Ansible roles path, installs the Python and collection dependencies, and runs a
Podman preflight. Then:

```console
make converge    # one Debian 13 container, run the role
make verify      # assertions against the live container
make login       # shell into it
make test        # full sequence, single container
make test-all    # full sequence across Debian 13, Ubuntu 24.04, Rocky 9, Fedora 42
make lint        # yamllint + ansible-lint
make check       # offline validators, no containers or network needed
```

### SSH in the devcontainer

Clones go out over SSH. `postCreateCommand` runs
`.devcontainer/ssh-from-host.sh`, which mirrors the host's `~/.ssh` — mounted
read-only at `/mnt/host-ssh`, so a container can never write back to it. The
config is copied verbatim apart from `IdentityAgent`, repointed at the forwarded
agent, and `known_hosts` is copied and extended with GitHub's host keys, each
one checked against GitHub's published fingerprints before it is trusted. Git is
then set to rewrite `https://github.com/` to `git@github.com:`, so an https
remote or requirements entry is fetched over SSH without having to be respelled.

No private key is copied or mounted. Keys stay in an SSH agent on the host —
typically the one built into your preferred secrets manager — and only
signatures ever cross into the container. A macOS agent socket cannot be
bind-mounted either: a podman machine cannot connect to a unix socket shared in
over virtiofs. The agent arrives through the Dev Containers extension's SSH
agent forwarding, which forwards whichever agent the host's `SSH_AUTH_SOCK`
names. On macOS that variable defaults to an empty launchd agent, so point it
at your agent's socket before VS Code starts:

```console
launchctl setenv SSH_AUTH_SOCK "/path/to/your/agent.sock"
```

Your secrets manager documents its agent's socket path. Unlock it before the
first clone: many agents list public keys while locked but sign only once
unlocked, and may raise an approval prompt on the host. `postCreateCommand`
prints the forwarded keys, so a container that came up without an agent says so
instead of failing later at a clone.

Scenarios use Molecule's ansible-native configuration — the `default` driver
with `molecule/resources/playbooks/{create,destroy}.yml` and a Podman inventory
under `molecule/<scenario>/inventory/`. Do not add `molecule-plugins`; the
`driver:`/`platforms:` style it supports has been removed from Molecule.

## Dependencies

None

## Example Playbook

```yaml
- hosts: servers
  roles:
    - treykee.unifi_os_server
```

Pinning a release and granting an operator access to the `uosserver` CLI:

```yaml
- hosts: servers
  vars:
    unifi_os_server_version: "5.1.37"
    unifi_os_server_console_users:
      - trey
  roles:
    - treykee.unifi_os_server
```

## Migrating from the legacy UniFi Network Server

Set `unifi_os_server_migrate_legacy_network: true` to replace a self-hosted
UniFi Network Server (the Java/MongoDB application, from Ubiquiti's apt
repository or `treykee.unifi_network`) on the same host. Ubiquiti has no
automatic migration on Linux, and the two cannot run side by side because they
bind the same ports, so the role does the parts that can be automated and
leaves the restore — which needs the new console's setup wizard — to you.

```yaml
unifi_os_server_migrate_legacy_network: true
# Optional: name the backup instead of letting the role find the newest one.
unifi_os_server_legacy_backup_file: /root/unifi-before-uos.unf
```

What a migrating run does, in order:

1. **Preflight, changing nothing.** Finds the legacy unit, refuses to continue
   without a `.unf` newer than `unifi_os_server_legacy_backup_max_age_hours`
   (24), and checks there is room for an uncompressed copy of the legacy files
   plus UniFi OS Server's own 10 GB.
2. **Downloads and verifies the installer** while the legacy controller is
   still running.
3. **Stops** `unifi` (and `mongod` if present), waits for its ports to close,
   and **archives** every legacy path — application, data and MongoDB, system
   properties and keystore, units, and logs — with GNU tar, keeping numeric
   owners, permissions, ACLs and xattrs. Every `.unf` on the host is copied
   alongside, the gating one is linked as `RESTORE-THIS.unf`, and `SHA256SUMS`
   and a `README.txt` with restore and rollback steps are written. The archive
   is read back and checked before anything else happens.
4. **Disables** the legacy units and **masks** `unifi.service`, so nothing —
   an old ansible-pull included — can start it and take the ports back.
5. **Runs the installer.** If it, or any step from 3 on, fails, the legacy
   services are put back exactly as they were and the run fails.
6. Writes `MIGRATED` in the archive root so later runs never repeat any of it.

Nothing legacy is deleted. Archives land in
`/var/backups/unifi-network-legacy/<timestamp>/`.

Then, by hand:

1. Open `https://<host>:11443/` and complete setup. **Do not restore in the
   setup wizard** — continue without a backup and let Network install.
2. In Network, **Settings > Control Plane > Backups > Restore**, and upload
   `RESTORE-THIS.unf`. Network restarts when it finishes.
3. Devices keep informing to the same host on 8080 and reconnect on their own.

Things that do not carry over: the legacy log files (kept in the archive, but
UniFi OS cannot import them), and statistics or client history beyond what the
`.unf` contains — a settings-only auto-backup has none, so download one with
history from the legacy console first if you want it. The captive portal moves
from 8843 to 8444.

Restore the backup into a Network version **at or above** the one that made it.
Updating the legacy application before taking the backup keeps that gap small.

### Purging the legacy install afterwards

Once UniFi OS Server is running with the restored configuration, set
`unifi_os_server_purge_legacy_network: true` (once, e.g. with `-e`) to remove
the retired controller so nothing can conflict with it later. Before removing
anything the role checks that:

- the migration finished (`MIGRATED` exists),
- UniFi OS Server is installed and running and the legacy unit is not,
- the migration archive passes its `SHA256SUMS`, and
- every path about to be deleted is inside `legacy-network.tar.gz`.

It then purges the `unifi` package, deletes the legacy application, data, log
and configuration paths, removes Ubiquiti's apt repository and key, and writes
`PURGED` so it never runs again. It warns about any cron job or timer that
still runs the old `ansible-pull-unifi-network-server`.

What it keeps: the archive directory (`/var/backups/unifi-network-legacy/`),
the mask on `unifi.service` (so a reinstalled package cannot start and take
the ports), and MongoDB unless `unifi_os_server_purge_legacy_mongodb: true` —
the host may use it for something else. Java and other dependencies stay
unless `unifi_os_server_legacy_purge_autoremove: true`, which also removes any
unrelated orphaned packages.

## Ports

The role opens the required ports listed in `vars/main.yml`. Set
`unifi_os_server_include_optional_ports: true` to also open the optional ones
(portal redirection, syslog capture, speed test, L2 discovery). See
`docs/ports.md` for the full table.

## Operating

The installer owns the `uosserver` systemd unit and CLI:

```console
sudo systemctl status uosserver
sudo uosserver status
sudo uosserver version
sudo uosserver-purge    # removes UniFi OS Server and all of its data
```

The console is served over HTTPS on port 11443.

## License

MIT / BSD

## Author Information

This role was created in 2026 by [Trey Keenon] (<https://www.treykee.me/>)
