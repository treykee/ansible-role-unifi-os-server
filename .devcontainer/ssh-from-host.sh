#!/usr/bin/env bash
# Give the container the host's SSH identity, and make git clone with it.
#
# The host keeps no private keys on disk. Its ~/.ssh/config points IdentityAgent
# at the 1Password agent socket under ~/Library/Group Containers, and every key
# lives in 1Password. Two consequences shape this script:
#
#   * That socket cannot be bind-mounted in. The runtime here is a podman
#     machine, and a macOS unix socket shared into the VM over virtiofs is not
#     connectable from inside it - opening it fails with "Operation not
#     supported". The agent arrives instead through the SSH agent forwarding the
#     Dev Containers extension performs, which relays over its own connection
#     rather than the filesystem and leaves SSH_AUTH_SOCK pointing at a socket
#     it owns. That forwarding picks up whatever agent the *host* SSH_AUTH_SOCK
#     names, which on this host must be the 1Password socket rather than the
#     empty launchd agent macOS provides by default.
#   * The host's IdentityAgent path is meaningless under Linux. Every other
#     directive in ~/.ssh/config is mirrored verbatim; only IdentityAgent is
#     repointed, at the forwarded agent.
#
# Nothing here writes to the host: ~/.ssh is mounted read-only at /mnt/host-ssh
# and copied out of, so a container can never alter the configuration it mirrors.
set -euo pipefail

HOST_SSH="${HOST_SSH_DIR:-/mnt/host-ssh}"

# ssh resolves a leading ~ from the passwd entry rather than from $HOME, so the
# mirror has to land where ssh will actually look for it. The two agree for root
# in this image, but not necessarily for whatever user a rebuild runs as.
passwd_home() {
  local dir
  dir="$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6 || true)"
  printf '%s\n' "${dir:-${HOME}}"
}
SSH_DIR="$(passwd_home)/.ssh"

# GitHub's published host keys, by fingerprint. A key is trusted only after it
# matches one of these, so the keyscan below cannot introduce a host key that
# GitHub did not publish.
# https://docs.github.com/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
GITHUB_FINGERPRINTS=(
  "SHA256:uNiVztksCsDhcc0u9e8BujQXVUpKZIDTMczCvj3tD2s" # RSA
  "SHA256:p2QAMXNIC1TJYWeIOttrVc98/R1BUFWu3/LiyKgUfQM" # ECDSA
  "SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU" # Ed25519
)

warn() { echo "WARNING: $*" >&2; }

mirror_config() {
  if [[ ! -r "${HOST_SSH}/config" ]]; then
    echo "  no ${HOST_SSH}/config to mirror; OpenSSH defaults apply"
    return
  fi
  # 'IdentityAgent SSH_AUTH_SOCK' is the OpenSSH spelling for "whichever agent
  # the environment points at", which is precisely the forwarded one.
  sed -E 's#^([[:space:]]*)[Ii]dentity[Aa]gent[[:space:]]+.*#\1IdentityAgent SSH_AUTH_SOCK#' \
    "${HOST_SSH}/config" >"${SSH_DIR}/config"
  chmod 600 "${SSH_DIR}/config"
  echo "  mirrored config, IdentityAgent repointed at the forwarded agent"
}

mirror_known_hosts() {
  if [[ -r "${HOST_SSH}/known_hosts" ]]; then
    cp "${HOST_SSH}/known_hosts" "${SSH_DIR}/known_hosts"
    echo "  mirrored known_hosts ($(grep -c . "${SSH_DIR}/known_hosts" || true) entries)"
  fi
  touch "${SSH_DIR}/known_hosts"
  chmod 600 "${SSH_DIR}/known_hosts"
}

trust_github() {
  # The host's known_hosts carries its LAN hosts, not github.com. An unknown
  # host key turns a clone into an interactive prompt, and postCreateCommand has
  # no terminal to answer it on.
  if ssh-keygen -F github.com -f "${SSH_DIR}/known_hosts" >/dev/null 2>&1; then
    echo "  github.com already known"
    return
  fi

  local scanned line fingerprint published added=0
  scanned="$(ssh-keyscan -t rsa,ecdsa,ed25519 github.com 2>/dev/null)" || true

  while IFS= read -r line; do
    [[ -n "${line}" && "${line}" != \#* ]] || continue
    fingerprint="$(printf '%s\n' "${line}" | ssh-keygen -lf - 2>/dev/null | awk '{print $2}')"
    for published in "${GITHUB_FINGERPRINTS[@]}"; do
      if [[ "${fingerprint}" == "${published}" ]]; then
        printf '%s\n' "${line}" >>"${SSH_DIR}/known_hosts"
        added=$((added + 1))
        break
      fi
    done
  done <<<"${scanned}"

  if ((added > 0)); then
    echo "  trusted ${added} github.com host key(s) matching the published fingerprints"
  else
    warn "no github.com host key matched GitHub's published fingerprints."
    warn "Cloning from GitHub will fail rather than trust an unverified key."
  fi
}

git_over_ssh() {
  # requirements.yml names its sources by https:// URL because that is what a
  # managed host pulls with. Rewriting only the transport, and only inside this
  # container, lets the devcontainer fetch the very same source over SSH without
  # the file needing to differ between here and the hosts that read it.
  git config --global --replace-all url."git@github.com:".insteadOf "https://github.com/"
  git config --global --add url."git@github.com:".insteadOf "git://github.com/"
  echo "  git rewrites https://github.com/ -> git@github.com: for every clone"
}

check_agent() {
  if ! ssh-add -l >/dev/null 2>&1; then
    warn "no forwarded SSH agent with identities is reachable in this container."
    warn "Cloning over SSH will fail until the host exports SSH_AUTH_SOCK to the"
    warn "1Password agent *before* VS Code starts:"
    warn "  launchctl setenv SSH_AUTH_SOCK \"\${HOME}/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock\""
    warn "then fully quit and reopen VS Code and rebuild this container."
    return
  fi
  ssh-add -l | sed 's/^/  /'

  # `ssh -T git@github.com` greets and exits 1 even when everything works, so the
  # greeting itself is the thing worth testing.
  local reply
  reply="$(ssh -o BatchMode=yes -o ConnectTimeout=10 -T git@github.com 2>&1)" || true
  case "${reply}" in
  *"successfully authenticated"*) echo "  ${reply}" ;;
  *"communication with agent failed"* | *"agent refused operation"*)
    warn "the agent holds the keys but would not sign: ${reply}"
    warn "1Password lists public keys while locked and only signs once unlocked."
    warn "Unlock 1Password on the host - the first clone raises an approval prompt there."
    ;;
  *) warn "github.com did not authenticate this agent: ${reply}" ;;
  esac
}

echo "=== ssh (mirrored from the host) ==="
install -d -m 700 "${SSH_DIR}"
mirror_config
mirror_known_hosts
trust_github
git_over_ssh
check_agent
