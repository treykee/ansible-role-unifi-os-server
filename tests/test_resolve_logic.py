import os, re, yaml
from jinja2 import Environment

R = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
env = Environment()
env.filters["ternary"] = lambda c, a, b: a if c else b
env.filters["regex_replace"] = lambda s, p, r: re.sub(p, r, s)
env.filters["regex_search"] = lambda s, p: (re.search(p, s).group(0) if re.search(p, s) else None)
env.filters["bool"] = lambda v: str(v).lower() in ("true","yes","1","on") if not isinstance(v,bool) else v

def T(expr, **ctx): return env.from_string(expr).render(**ctx)
def N(expr, **ctx):   # native-ish eval for list/dict results
    from jinja2 import nodes
    return env.compile_expression(expr.strip().removeprefix("{{").removesuffix("}}").strip(), undefined_to_none=True)(**ctx)

# Real firmware-latest payload shape (verified against fw-update.ubnt.com 2026-08-30)
api = {"_embedded": {"firmware": [
 {"channel":"release","platform":"linux-arm64","product":"unifi-os-server","version":"v5.1.37",
  "sha256_checksum":"6a3d5069e6412fcb7d15e0a97bd013eea130a62565276d4b5e53b314de2a3e4d",
  "_links":{"data":{"href":"https://fw-download.ubnt.com/data/unifi-os-server/e060-linux-arm64-5.1.37-eafe439e-ca8f-4aeb-bd82-85d2edf345ff.37-arm64"}}},
 {"channel":"release","platform":"linux-x64","product":"unifi-os-server","version":"v5.1.37",
  "sha256_checksum":"a" * 64,
  "_links":{"data":{"href":"https://fw-download.ubnt.com/data/unifi-os-server/9aee-linux-x64-5.1.37-a88d909c-2ac0-43f8-bb22-2bff3b673cbb.37-x64"}}},
 {"channel":"release","platform":"macOS-dmg-arm64","product":"unifi-os-server","version":"v5.1.37",
  "sha256_checksum":"b" * 64,"_links":{"data":{"href":"https://example.invalid/mac.dmg"}}},
 {"channel":"release","platform":"windows-x64-msi","product":"unifi-os-server","version":"v5.1.37",
  "sha256_checksum":"c" * 64,"_links":{"data":{"href":"https://example.invalid/win.exe"}}},
]}}

defaults = yaml.safe_load(open(f"{R}/defaults/main.yml"))
vmain    = yaml.safe_load(open(f"{R}/vars/main.yml"))
pmap     = vmain["unifi_os_server_platform_map"]

fails = []
def check(label, got, want):
    ok = got == want
    print(("PASS " if ok else "FAIL ") + label)
    if not ok:
        print("      got :", got); print("      want:", want); fails.append(label)

for arch, plat in [("x86_64","linux-x64"),("aarch64","linux-arm64"),("amd64","linux-x64"),("arm64","linux-arm64")]:
    check(f"platform map {arch}", pmap[arch], plat)

sel = "{{ resp.json._embedded.firmware | selectattr('platform','equalto', p) | list | first | default({}, true) }}"
fw = N(sel, resp={"json":api}, p="linux-x64")
check("selects linux-x64 build", fw["platform"], "linux-x64")
check("resolves installer url", fw["_links"]["data"]["href"].endswith("-x64"), True)
check("checksum fact", T("{{ (v | bool) | ternary('sha256:' ~ f.sha256_checksum, '') }}", v=True, f=fw), "sha256:" + "a"*64)
check("checksum disabled", T("{{ (v | bool) | ternary('sha256:' ~ f.sha256_checksum, '') }}", v=False, f=fw), "")
check("target version strips v", T("{{ f.version | regex_replace('^v','') }}", f=fw), "5.1.37")

fw_arm = N(sel, resp={"json":api}, p="linux-arm64")
check("selects linux-arm64 build", fw_arm["_links"]["data"]["href"].endswith("-arm64"), True)

miss = N(sel, resp={"json":api}, p="linux-riscv64")
check("unknown platform yields empty (assert fires)", miss, {})

norm = "{{ v | string | lower | regex_replace('^v','') }}"
for raw, want in [("latest","latest"),("v5.1.37","5.1.37"),("5.1.37","5.1.37"),("V5.1.37","5.1.37")]:
    check(f"version normalise {raw!r}", T(norm, v=raw), want)

pin = ("{{ resp.json._embedded.firmware | selectattr('platform','equalto', p) "
       "| selectattr('version','equalto','v' ~ ver) | list | first | default({}, true) }}")
check("pinned 5.1.37 x64", N(pin, resp={"json":api}, p="linux-x64", ver="5.1.37")["platform"], "linux-x64")
check("pinned unknown version empty", N(pin, resp={"json":api}, p="linux-x64", ver="4.0.0"), {})

req = "{{ (force | bool) or (bp | length == 0) or (tv | length > 0 and iv != tv) }}"
cases = [
  ("fresh host",            dict(force=False, bp="",                 tv="5.1.37", iv=""),       True),
  ("already at target",     dict(force=False, bp="/usr/bin/uosserver", tv="5.1.37", iv="5.1.37"), False),
  ("upgrade available",     dict(force=False, bp="/usr/bin/uosserver", tv="5.1.37", iv="5.0.6"),  True),
  ("forced reinstall",      dict(force=True,  bp="/usr/bin/uosserver", tv="5.1.37", iv="5.1.37"), True),
  ("url supplied, no ver",  dict(force=False, bp="/usr/bin/uosserver", tv="",       iv="5.1.37"), False),
]
for label, ctx, want in cases:
    check(f"install_required: {label}", T(req, **ctx).strip() == "True", want)

ports = vmain["unifi_os_server_ports"]
eff = "{{ ports if (opt | bool) else (ports | rejectattr('optional') | list) }}"
req_ports = N(eff, ports=ports, opt=False)
all_ports = N(eff, ports=ports, opt=True)
check("required port count", len(req_ports), 4)
check("all port count", len(all_ports), len(ports))
check("required ports are the right ones",
      sorted(str(p["port_number"]) for p in req_ports),
      sorted(["3478","8080","10001","{{ unifi_os_server_web_port }}"]))

tpl = env.from_string(open(f"{R}/templates/uosserver.xml.j2").read())
rendered = tpl.render(_uos_effective_ports=[
  {"port_number":3478,"protocol":"udp","usage":"STUN"},
  {"port_number":11443,"protocol":"tcp","usage":"Console"}])
check("firewalld template renders both ports",
      rendered.count("<port ") == 2 and '<port port="11443" protocol="tcp"/>' in rendered, True)

print()
print(f"{len(fails)} failure(s)")
raise SystemExit(1 if fails else 0)
