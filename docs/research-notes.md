# UniFi OS Server — research notes

Compiled 2026-08-30. Everything below drove a decision in the role; sources are
listed at the bottom.

## What the software is

UniFi OS Server is Ubiquiti's self-hosted UniFi OS console. Unlike the older
UniFi Network application (a Java/MongoDB tarball), it ships as a large
self-extracting installer that unpacks a rootful **Podman** container plus
systemd units. There is no distribution package and no APT/YUM repository.

Consequences for the role:

- There is nothing to install with a package manager, so the role's job is
  prerequisites + fetch + run installer + firewall, not file layout.
- The installer owns `/usr/bin/uosserver`, the `uosserver` user and group, and
  the `uosserver.service` / `uosserver-updater.service` units. The role does not
  template a unit file — it defers to the installer and manages state only.
- Uninstall is `uosserver-purge`, which is destructive; the role does not call
  it.

## Platform support

Ubiquiti documents: Ubuntu 24.04+, Debian 13+, "or any modern Linux
distribution" meeting these requirements:

| Requirement | Minimum |
| --- | --- |
| init | systemd |
| libc | glibc 2.31 |
| podman | 4.9.3 (pasta networking) |
| slirp4netns | 1.2 |
| CPU | x86-64 or arm64 (no 32-bit) |
| RAM | 2 GB |
| Storage | 10 GB free |
| Network | 100 Mbps wired |

Practical distribution mapping:

| Distribution | Stock podman | Usable |
| --- | --- | --- |
| Ubuntu 24.04 LTS | 4.9.3 | yes |
| Ubuntu 22.04 LTS | 3.4.4 | no, needs a backport |
| Debian 13 (trixie) | 5.x | yes |
| Debian 12 (bookworm) | 4.3.1 | no, needs a backport |
| RHEL / Rocky / Alma 9.4+ | 4.9.4 | yes |
| RHEL / Rocky / Alma 10 | 5.x | yes |
| Fedora 40+ | 5.x | yes |

**Alpine is excluded.** It is musl-based (no glibc 2.31) and does not use
systemd, so neither the binary nor the units will run. This is the one place the
role's platform matrix deliberately differs from `ansible-role-unifi-network`.

The role asserts the podman/glibc/RAM/disk minimums rather than pinning a list
of distribution versions, so a backported podman on an older release is allowed
to work.

## Installer acquisition — why auto-discovery

Installer URLs are opaque, per-build blobs. Two real examples:

```text
https://fw-download.ubnt.com/data/unifi-os-server/9aee-linux-x64-5.1.37-a88d909c-2ac0-43f8-bb22-2bff3b673cbb.37-x64
https://fw-download.ubnt.com/data/unifi-os-server/e060-linux-arm64-5.1.37-eafe439e-ca8f-4aeb-bd82-85d2edf345ff.37-arm64
```

The leading four hex characters and the embedded UUID are per-build, so a
version number cannot be templated into a URL the way
`ansible-role-unifi-network` does for `UniFi.unix.zip`.

Ubiquiti's firmware API resolves them. It is unauthenticated and returns HAL
JSON:

```text
GET https://fw-update.ubnt.com/api/firmware-latest
      ?filter=eq~~product~~unifi-os-server
      &filter=eq~~channel~~release
```

```json
{
  "_embedded": {
    "firmware": [
      {
        "channel": "release",
        "created": "2026-08-20T10:25:33Z",
        "file_size": 770167957,
        "id": "0925420d-e5ad-4878-92ab-3564b28bfbcf",
        "md5": "cf787f0073f6c851487be36ebc2e4fff",
        "sha256_checksum": "6a3d5069e6412fcb7d15e0a97bd013eea130a62565276d4b5e53b314de2a3e4d",
        "platform": "linux-arm64",
        "product": "unifi-os-server",
        "version": "v5.1.37",
        "version_major": 5,
        "version_minor": 1,
        "version_patch": 37,
        "_links": { "data": { "href": "https://fw-download.ubnt.com/data/..." } }
      }
    ]
  }
}
```

Notes that shaped `tasks/resolve-installer.yml`:

- Platform tokens are `linux-x64` and `linux-arm64`; macOS and Windows builds
  appear in the same array, so the role filters client-side on `platform`.
- `sha256_checksum` (not `sha256`) is the key name. The role feeds it to
  `get_url` as `sha256:<value>`, so the download is verified without shipping a
  checksum that goes stale in `defaults/main.yml`.
- `version` is prefixed with `v`. The role normalises both directions so
  `unifi_os_server_version: 5.1.37` and `v5.1.37` both work.
- `/api/firmware` (used for pinned versions) honours the `version` filter but
  was observed **ignoring** the `platform` filter, so the role filters on both
  `platform` and `version` client-side there too.
- Latest release observed while building this role: **v5.1.37, 2026-08-20**.

`unifi_os_server_installer_url` and `unifi_os_server_installer_local_path`
remain as escape hatches for air-gapped hosts or if the API shape changes.

## Idempotency

`uosserver version` reports the installed release. The role compares it against
the resolved target and only runs the installer when the binary is absent, the
versions differ, or `unifi_os_server_force_reinstall` is set. That keeps a
re-run from re-downloading ~800 MB.

## Testing limits

The installer boots a rootful Podman container and needs cgroup/namespace
access that a CI container will not grant, and the download is ~800 MB. The
`pipeline` Molecule scenario therefore sets
`unifi_os_server_install_application: false` and validates the parts that can
run there: platform asserts, prerequisite installation, install-state
discovery, firmware API resolution, and firewall configuration.

## Migrating from UniFi Network Server (added 2026-12-13)

- Ubiquiti's own steps: back up the Network Server, **close it before
  installing UniFi OS Server**, then install. The installer only auto-migrates
  on macOS and Windows; on Linux the backup is restored by hand.
- The `.unf` is restored in UniFi OS under Settings > Control Plane > Backups
  after setup. Community write-ups recommend skipping the restore offered by the
  setup wizard and restoring inside Network instead.
- Devices informing to the same host on 8080 re-attach without `set-inform`.
- The captive portal moves from 8843 to 8444.
- A backup from a much older Network version has been reported to be rejected
  as "incompatible or corrupted"; keep the legacy application current first.
- Legacy layouts: Debian package — app `/usr/lib/unifi`, data
  `/var/lib/unifi` (backups in `backup/autobackup`), logs `/var/log/unifi`;
  `treykee.unifi_network` tarball — `/opt/unifi -> /opt/unifi-<ver>` (logs
  inside it), data `/var/opt/unifi/data`.

## Sources

- [Self-Hosting UniFi — Ubiquiti Help Center](https://help.ui.com/hc/en-us/articles/34210126298775-Self-Hosting-UniFi)
- [Ubiquiti firmware API — unifi-os-server](https://fw-update.ubnt.com/api/firmware-latest?filter=eq~~product~~unifi-os-server)
- [Install UniFi OS Server on Ubuntu 24.04 LTS — ComputingForGeeks](https://computingforgeeks.com/install-unifi-os-server-ubuntu/)
- [Complete UniFi OS Server Installation on Linux — Crosstalk Solutions](https://www.crosstalksolutions.com/complete-unifi-os-server-installation-on-linux-best-practices/)
- [How to install UniFi OS Server on Linux — UniHosted](https://www.unihosted.com/blog/how-to-install-unifi-os-server-on-linux)
- [How to Install UniFi OS Server on Linux (2026) — FiskerTech](https://fiskertech.com/how-to-install-unifi-os-server-on-linux-2026/)
- [Installing UniFi OS Server on the Raspberry Pi — Pi My Life Up](https://pimylifeup.com/raspberry-pi-unifi-os-server/)
- [dgodibadze/UniFi_OS_Server install script](https://github.com/dgodibadze/UniFi_OS_Server)
- [UniFi Backups and Migration — Ubiquiti Help Center](https://help.ui.com/hc/en-us/articles/360008976393)
- [Migrate UniFi Legacy Network Server to UniFi OS Server — ITProExpert](https://itproexpert.com/migrate-unifi-legacy-network-server-to-unifi-server-os-self-hosted/)
