# UniFi OS Server ports

Canonical list lives in `vars/main.yml` as `unifi_os_server_ports`. Ports marked
optional are only opened when `unifi_os_server_include_optional_ports: true`.

| Port | Protocol | Required | Usage |
| --- | --- | --- | --- |
| 443 | tcp | optional | UniFi OS console HTTPS redirection |
| 1900 | udp | optional | "Make application discoverable on L2 network" |
| 3478 | udp | **required** | STUN |
| 5514 | udp | optional | Remote syslog capture |
| 6789 | tcp | optional | UniFi mobile speed test |
| 8080 | tcp | **required** | Device and application communication (inform) |
| 8443 | tcp | optional | Legacy UniFi Network application GUI/API |
| 8843 | tcp | optional | HTTPS portal redirection |
| 8880 | tcp | optional | HTTP portal redirection |
| 9543 | tcp | optional | UniFi OS API |
| 10001 | udp | **required** | Device discovery |
| 11443 | tcp | **required** | UniFi OS console GUI (`unifi_os_server_web_port`) |

Ubiquiti's own minimum for a reachable self-hosted console is 8080/tcp and
3478/udp; 10001/udp and 11443/tcp are treated as required here because adoption
and administration are unusable without them.

The role writes `/etc/firewalld/services/uosserver.xml` from
`templates/uosserver.xml.j2` on hosts running firewalld, and falls back to
`community.general.ufw` rules where ufw is present instead.
