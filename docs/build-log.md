# Build log

## 2026-08-30 — initial build

Built to the pattern of `treykee/ansible-role-unifi-network`: same repo
furniture (`.ansible-lint`, `.yamllint`, `.prettierrc`, `.gitignore`,
`.devcontainer`, `.github/workflows`, `molecule/{default,pipeline,resources}`),
same task decomposition (`main.yml` orchestrating `set-vars`,
`initialize-<OS family>`, `resolve-install-state`, `pre-tasks`, install,
`set-firewalld`, `post-tasks`), same OS-family `include_vars` / `include_tasks`
`with_first_found` dispatch, same `molecule-idempotence-notest` tagging, same
`vars/main.yml` port table shape, and the same handler contract driven by a
play-level `target_state`.

### Decisions

| Decision | Reasoning |
| --- | --- |
| Alpine dropped from the matrix | UniFi OS Server needs glibc 2.31+ and systemd; Alpine has neither. Documented in `docs/research-notes.md`. |
| No `unifi.service` template | Unlike the Network role, the installer creates and owns `uosserver.service`. The role manages state, not the unit. |
| No `unifi_java_version` / `mongodb_version` equivalent | UniFi OS Server bundles its own runtime inside a Podman container. The version-matrix logic in the Network role's `set-vars.yml` has no counterpart here. |
| Installer resolved from Ubiquiti's firmware API | Download URLs are opaque per-build blobs and cannot be templated from a version number. The API also yields a SHA256 that `get_url` verifies, so no checksum goes stale in `defaults/main.yml`. |
| `unifi_os_server_installer_url` / `_local_path` kept | Escape hatch for air-gapped hosts and for API changes. |
| Requirements asserted, distributions not pinned | podman 4.9.3 is the real gate. Asserting it lets a backported podman on an older release work, and gives a clear failure message where it will not. |
| ufw fallback added | The Network role only handled firewalld; the Debian/Ubuntu hosts this role targets most often run ufw instead. firewalld wins where both exist. |
| `unifi_os_server_install_application` toggle | Lets CI exercise everything except the 800 MB installer, which cannot run in a container. |

### New tasks not present in the Network role

- `assert-platform.yml` — OS family, architecture, and systemd gates.
- `assert-prerequisites.yml` — podman, glibc, RAM and free-space minimums.
- `resolve-installer.yml` — firmware API discovery, pinning, and the
  `_uos_install_required` decision.
- `set-ufw.yml` — Debian/Ubuntu firewall path.

### Verification

`ansible-lint` and `yamllint` could not be installed (no PyPI egress from either
workspace), so two scripts under `tests/` were written and run in their place:

- `tests/validate_role.py` — parses all 28 YAML documents, compiles every Jinja
  expression and every `.j2` template, checks task structure (named, FQCN
  modules, `include_tasks` targets exist), and applies the `.yamllint` rules that
  matter (tabs, trailing whitespace, 120-column limit, document start, newline
  at EOF). **0 errors, 0 warnings.**
- `tests/test_resolve_logic.py` — evaluates the role's real Jinja expressions
  against a fixture matching the live firmware API payload: architecture
  mapping, build selection per platform, checksum and target-version derivation,
  version-string normalisation, pinned-release selection, the five
  `_uos_install_required` cases, required-vs-optional port filtering, and the
  firewalld template render. **26 assertions, 0 failures.**

Both run against the repo with `python3 tests/<script>.py` and need only PyYAML
and Jinja2. `molecule test -s pipeline` remains the integration gate once
tooling is available.

### Still open

- The installer's non-interactive behaviour is inferred from community install
  scripts that pipe it unattended; `unifi_os_server_installer_args` exists to
  pass a flag if a future build starts prompting.
- `podman.socket` is enabled in the `initialize-*` tasks as a convenience; the
  installer itself uses rootful Podman directly and may not need it.
- Debian 12 / Ubuntu 22.04 support would need a backports task; deliberately not
  written until there is a host that needs it.

## 2026-08-31 — Molecule scenarios rewritten ansible-native

The scenarios copied from `ansible-role-unifi-network` targeted the Molecule
v6-era schema. Current Molecule ("ansible-native") **removed driver plugins and
the `platforms:` key**: you use the `default` driver with your own `create.yml`
and `destroy.yml`, and declare instances as ordinary inventory hosts. Nothing
using `driver: podman` + `platforms:` will run on it.

### What changed

| Before | After |
| --- | --- |
| `driver: {name: podman}` + `platforms:` list | `default` driver; `containers.podman.podman_container` in `resources/playbooks/create.yml` / `destroy.yml` |
| Molecule-generated inventory | `molecule/<scenario>/inventory/hosts.yml`, group `molecule`, `ansible_connection: containers.podman.podman` |
| `provisioner.playbooks`, `provisioner.config_options` | `ansible.playbooks`, `ansible.cfg`, `ansible.env`, `ansible.executor.args` |
| `lint:` key in `molecule.yml` (deprecated) | a separate `lint` job in CI, `make lint` locally |
| `molecule/default` was a shim | `default` is now a real one-container fast loop (Debian 13) |
| CI matrix via `MOLECULE_PLATFORM_NAME` | one `pipeline` run creating all four distro containers |
| `molecule-plugins[podman]` in requirements | removed — it is the deprecated driver-plugin path |

Test images are `geerlingguy/docker-<distro>-ansible`, which are built for this:
started with `container_command: /usr/lib/systemd/systemd`,
`container_systemd: always` and `container_privileged: true` so systemd is PID 1
and the role's `service_facts` / `systemd` tasks behave.

### Role resolution

Molecule resolves the role under test by its Galaxy name, which never matches an
`ansible-role-*` checkout directory. Rather than the old trick of checking out
into a directory literally named `treykee.unifi_os_server`, both the devcontainer
and CI now symlink the workspace into `~/.ansible/roles/<namespace>.<role_name>`
— a path already on Ansible's default `roles_path`. `.devcontainer/post-create.sh`
reads the name straight out of `meta/main.yml`, so the same script serves both
repos. `molecule.yml` also sets `ANSIBLE_ROLES_PATH` to the parent directory as a
fallback.

### Devcontainer

`postCreateCommand` now runs `.devcontainer/post-create.sh`, which creates that
symlink, installs `venv/requirements.txt` and `requirements.yml`, prints the
toolchain versions, and runs a `podman info` preflight that names the `runArgs`
to check if nested Podman is not working. A `Makefile` wraps the loop:
`make converge` / `verify` / `login` / `test` / `test-all` / `destroy` / `lint` /
`check`.

### Not verified

None of this was executed. There is no container daemon and no PyPI access in
either workspace this was built from, so Molecule could not be installed or run.
The configuration follows the current Molecule podman example and the published
`molecule.json` schema; `tests/validate_role.py` now also rejects `driver:` and
`platforms:` keys, checks that every `ansible.playbooks` target exists, and
checks each scenario inventory declares hosts with a connection and an image.
First real run is expected to shake out image tags and Podman-in-Podman details.

## 2026-12-13 — Migration from the legacy UniFi Network Server

Added an opt-in path (`unifi_os_server_migrate_legacy_network`) for replacing a
self-hosted UniFi Network Server on the same machine, first needed for the
Raspberry Pi controller running UniFi Network 9.3.45.

### Decisions

- **The role does not take the backup itself.** Producing a `.unf` from the
  legacy application needs an authenticated API call, which would mean storing
  controller credentials for an unattended pull. Instead the run is gated on a
  `.unf` newer than 24 hours (auto-backup or a manual download dropped on the
  host). The gate runs before anything changes.
- **The restore stays manual.** UniFi OS Server's first-run setup (owner
  account / UI.com sign-in) is interactive, and the restore has to happen in
  Network after that. Restoring in the setup wizard was reported to force a
  slower site-by-site migration, so the instructions say to skip it.
- **Download before stop.** The installer is fetched and checksum-verified
  before the legacy controller is stopped, so a slow or failed download never
  leaves the network without a controller.
- **Archive, never delete.** A full GNU tar of every legacy path (numeric
  owners, ACLs, xattrs) taken with services stopped, read back and checked for
  every path before the unit is masked. Logs are preserved this way because
  UniFi OS has no way to import them.
- **Mask, not just disable.** The legacy role is applied by its own pull; a
  masked unit cannot be started by it, so it cannot steal 8080 back.
- **Roll back on failure.** The stop/archive/install steps share a
  block/rescue: any failure restores each legacy unit's prior enabled/active
  state. No `MIGRATED` marker is written, so the next run retries.
- **`/var/tmp` for the download.** Debian 13 and Raspberry Pi OS (trixie) mount
  `/tmp` as tmpfs, too small for an ~800 MB installer on a small Pi.

### Not verified

Written and checked with the offline validators only; no Ansible or container
runtime in the workspace. The first real run is the Pi itself, so take an SD
card image first.

## 2026-12-20 — Purging the legacy install

Added `unifi_os_server_purge_legacy_network` to remove the retired UniFi
Network Server once the migration has proved itself.

### Decisions

- **Prove the way back before deleting.** The archive is the only rollback
  after a purge, so the role re-verifies `SHA256SUMS`, lists the tarball, and
  refuses unless every path it would delete is in it. It also requires
  `MIGRATED`, a running UniFi OS Server and a stopped legacy unit.
- **Keep the mask.** The masked `unifi.service` is a `/dev/null` symlink at one
  of the archived unit paths; it is skipped, so a reinstalled package can never
  start and take 8080/8443 back.
- **MongoDB and autoremove are separate opt-ins.** Either can remove things
  other software on the host depends on.
- **Remove the apt repository**, so `apt upgrade` never tries to reach
  Ubiquiti's legacy repo again; keys matched by name (`*unifi*`, `*ubiquiti*`,
  `*ubnt*`).
- **One-shot.** `PURGED` lists what was removed and stops later runs.

### Not verified

Molecule has no legacy install to purge; the selection and coverage
expressions were exercised by hand against the archive layouts. The Pi is the
first real run.
