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
