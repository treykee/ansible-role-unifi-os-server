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
