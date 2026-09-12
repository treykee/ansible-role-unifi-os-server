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
unifi_os_server_api_url: https://fw-update.ubnt.com/api
unifi_os_server_verify_checksum: true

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

No private key is copied or mounted, because there are none on the host to copy:
every key lives in the 1Password agent and only signatures ever cross into the
container. That agent cannot be bind-mounted either — its socket is a macOS unix
socket, and a podman machine cannot connect to one shared in over virtiofs. It
arrives through the Dev Containers extension's SSH agent forwarding, which
forwards whichever agent the host's `SSH_AUTH_SOCK` names. On macOS that
variable defaults to an empty launchd agent, so the host has to point it at
1Password before VS Code starts:

```console
launchctl setenv SSH_AUTH_SOCK "$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
```

Unlock 1Password before the first clone. It lists public keys while locked but
signs only once unlocked, and the first clone raises an approval prompt on the
host. `postCreateCommand` prints the forwarded keys, so a container that came up
without an agent says so instead of failing later at a clone.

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
