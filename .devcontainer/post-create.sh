#!/usr/bin/env bash
# Prepare the container for Molecule dev/test cycles.
#
# Molecule resolves the role under test by its Galaxy name, which will not match
# the checkout directory name (ansible-role-*). Symlinking the workspace into
# ~/.ansible/roles under the name from meta/main.yml makes 'roles: [ns.role]'
# resolve everywhere: devcontainer, CI, and a plain laptop checkout.
set -euo pipefail

WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${WORKSPACE}"

# Mirror the host's SSH identity so that clones - the role's own remote, and
# anything Molecule or a requirements file reaches for - go out over SSH.
bash "${WORKSPACE}/.devcontainer/ssh-from-host.sh"

role_fqn() {
  python3 - "$1" <<'PY'
import sys, yaml
meta = yaml.safe_load(open(sys.argv[1]))["galaxy_info"]
print(f"{meta['namespace']}.{meta['role_name']}")
PY
}

FQN="$(role_fqn meta/main.yml)"
mkdir -p "${HOME}/.ansible/roles"
ln -sfn "${WORKSPACE}" "${HOME}/.ansible/roles/${FQN}"
echo "linked ${HOME}/.ansible/roles/${FQN} -> ${WORKSPACE}"

if [[ -f venv/requirements.txt ]]; then
  python3 -m pip install --quiet --upgrade pip
  python3 -m pip install --quiet -r venv/requirements.txt
fi

if [[ -f requirements.yml ]]; then
  ansible-galaxy collection install --upgrade -r requirements.yml
fi

echo
echo "=== toolchain ==="
ansible --version | head -1
ansible-lint --version | head -1
yamllint --version
molecule --version | head -3
podman --version

echo
echo "=== podman preflight ==="
if podman info >/dev/null 2>&1; then
  podman info --format 'graphDriver: {{.Store.GraphDriverName}}  rootless: {{.Host.Security.Rootless}}  cgroups: {{.Host.CgroupsVersion}}'
else
  echo "podman info FAILED. Molecule cannot create containers." >&2
  echo "Check that the devcontainer was started with the runArgs in .devcontainer/devcontainer.json" >&2
  echo "(--device /dev/fuse, --cap-add SYS_ADMIN, --security-opt seccomp=unconfined)." >&2
fi

echo
echo "Ready. 'make converge' for the fast loop, 'make test-all' for the full matrix."
