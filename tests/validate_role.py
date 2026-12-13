import os, re, sys, glob, yaml
from jinja2 import Environment, TemplateSyntaxError

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
errors, warnings = [], []
env = Environment()

yml_files = []
for dp, dn, fn in os.walk(ROOT):
    if "/.git" in dp: continue
    for f in fn:
        if f.endswith((".yml", ".yaml")):
            yml_files.append(os.path.join(dp, f))

docs = {}
for p in sorted(yml_files):
    rel = os.path.relpath(p, ROOT)
    raw = open(p, encoding="utf-8").read()
    # style checks
    for i, line in enumerate(raw.split("\n"), 1):
        if "\t" in line: errors.append(f"{rel}:{i} tab character")
        if line.rstrip("\n") != line.rstrip(): warnings.append(f"{rel}:{i} trailing whitespace")
        if len(line) > 120: warnings.append(f"{rel}:{i} line >120 chars ({len(line)})")
    if not raw.endswith("\n"): errors.append(f"{rel} missing newline at EOF")
    if not raw.startswith("---"): warnings.append(f"{rel} missing document start '---'")
    try:
        docs[rel] = yaml.safe_load(raw)
    except Exception as e:
        errors.append(f"{rel} YAML parse error: {e}")
        continue

# jinja syntax across all scalar strings
# ansible-core <= 2.16 (what Ubuntu 24.04 and Debian 13 install from apt) doubles
# every backslash inside a Jinja expression before rendering it, so a regex like
# '[0-9]+\\.[0-9]+' silently stops matching there while passing on newer cores.
# Conditionals are wrapped in an expression and get the same treatment. Write a
# literal dot as '[.]' instead.
JINJA_SPAN = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
CONDITIONAL_KEYS = {"when", "that", "changed_when", "failed_when", "until"}
def check_backslashes(text, rel, where):
    spans = JINJA_SPAN.findall(text) if ("{{" in text or "{%" in text) else []
    if where.rsplit(".", 1)[-1].split("[")[0] in CONDITIONAL_KEYS:
        spans.append(text)
    for span in spans:
        if "\\" in span:
            errors.append(f"{rel} {where} backslash inside a Jinja expression breaks on "
                          f"ansible-core 2.16; use a character class such as '[.]' -> {span[:90]!r}")

def walk(node, rel, path="$"):
    if isinstance(node, dict):
        for k, v in node.items(): walk(v, rel, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node): walk(v, rel, f"{path}[{i}]")
    elif isinstance(node, str):
        check_backslashes(node, rel, path)
        if "{{" in node or "{%" in node:
            try: env.parse(node)
            except TemplateSyntaxError as e: errors.append(f"{rel} {path} Jinja error: {e} -> {node[:90]!r}")
for rel, d in docs.items(): walk(d, rel)

for p in glob.glob(os.path.join(ROOT, "templates", "*.j2")):
    for span in JINJA_SPAN.findall(open(p, encoding="utf-8").read()):
        if "\\" in span:
            errors.append(f"templates/{os.path.basename(p)} backslash inside a Jinja expression "
                          f"breaks on ansible-core 2.16 -> {span[:90]!r}")
    try: env.parse(open(p, encoding="utf-8").read())
    except TemplateSyntaxError as e: errors.append(f"templates/{os.path.basename(p)} Jinja error: {e}")

# task file structure + include targets + FQCN
MODULE_KEYS = {"name","when","tags","register","loop","loop_control","vars","become","become_user",
 "become_method","block","rescue","always","notify","changed_when","failed_when","ignore_errors",
 "check_mode","delegate_to","with_first_found","environment","until","retries","delay","no_log","run_once"}
task_files = [r for r in docs if r.startswith("tasks/")]
for rel in sorted(task_files):
    d = docs[rel]
    if not isinstance(d, list): errors.append(f"{rel} is not a list of tasks"); continue
    def check(tasks, rel):
        for t in tasks:
            if not isinstance(t, dict): errors.append(f"{rel} non-mapping task"); continue
            if "name" not in t: errors.append(f"{rel} task without a name: {list(t)}")
            elif not t["name"][:1].isupper(): warnings.append(f"{rel} name not capitalized: {t['name']!r}")
            for sub in ("block","rescue","always"):
                if sub in t: check(t[sub], rel)
            mods = [k for k in t if k not in MODULE_KEYS]
            for m in mods:
                if "." not in m: errors.append(f"{rel} non-FQCN module '{m}' in {t.get('name')!r}")
            if "ansible.builtin.include_tasks" in t:
                tgt = t["ansible.builtin.include_tasks"]
                if isinstance(tgt, str) and "{{" not in tgt:
                    if not os.path.exists(os.path.join(ROOT,"tasks",tgt)):
                        errors.append(f"{rel} include_tasks target missing: {tgt}")
    check(d, rel)

# variable definition coverage
defined = set()
for rel in ("defaults/main.yml","vars/main.yml","vars/Debian.yml","vars/RedHat.yml"):
    v = docs.get(rel) or {}
    defined |= set(v.keys())
runtime_set = {"unifi_os_server_installed_version","unifi_os_server_podman_version"}
used = set()
for p in yml_files + glob.glob(os.path.join(ROOT,"templates","*.j2")):
    if "/molecule/" in p: continue
    used |= set(re.findall(r"\bunifi_os_server_[a-z0-9_]+", open(p, encoding="utf-8").read()))
missing = sorted(used - defined - runtime_set)
for m in missing: errors.append(f"variable used but never defined: {m}")
unused = sorted(defined - used - {"debian_packages","redhat_packages"})
for u in unused: warnings.append(f"variable defined but never used: {u}")


# molecule scenario sanity (ansible-native: no driver plugins, no platforms)
MOLECULE_TOP = {"ansible","dependency","driver","lint","log","platforms","prerun",
                "provisioner","role_name_check","scenario","shared_state","verifier"}
REMOVED = {"platforms"}
scenarios = [r for r in docs if r.startswith("molecule/") and r.endswith("molecule.yml")]
if not scenarios: errors.append("no molecule scenarios found")
for rel in sorted(scenarios):
    cfg = docs[rel] or {}
    sdir = os.path.join(ROOT, os.path.dirname(rel))
    for k in cfg:
        if k not in MOLECULE_TOP: errors.append(f"{rel} unknown molecule key '{k}'")
        elif k in REMOVED:
            errors.append(f"{rel} '{k}' was removed by ansible-native molecule; "
                          "use the default driver with create/destroy playbooks")
        elif k == "driver":
            # The built-in 'default' (delegated) driver is still configurable:
            # 'molecule login' reads its login_cmd_template. What ansible-native
            # molecule dropped is the driver *plugins*, so reject only those.
            dname = (cfg.get("driver") or {}).get("name", "default")
            if dname != "default":
                errors.append(f"{rel} driver plugin '{dname}' is not supported by "
                              "ansible-native molecule; use the default driver "
                              "with create/destroy playbooks")
        elif k == "lint": warnings.append(f"{rel} 'lint' is deprecated")
    for key, pb in (cfg.get("ansible", {}).get("playbooks") or {}).items():
        if not os.path.exists(os.path.normpath(os.path.join(sdir, pb))):
            errors.append(f"{rel} ansible.playbooks.{key} missing: {pb}")
    inv = os.path.join(sdir, "inventory", "hosts.yml")
    if not os.path.exists(inv):
        errors.append(f"{rel} has no inventory/hosts.yml")
    else:
        hosts = ((yaml.safe_load(open(inv)) or {}).get("all", {})
                 .get("children", {}).get("molecule", {}).get("hosts") or {})
        if not hosts: errors.append(f"{rel} inventory defines no hosts in group 'molecule'")
        for h, hv in hosts.items():
            hv = hv or {}
            for req in ("ansible_connection", "container_image"):
                if req not in hv: errors.append(f"{rel} inventory host '{h}' missing {req}")

print(f"YAML files checked: {len(yml_files)}")
print(f"\n{len(errors)} ERROR(S)")
for e in errors: print("  E:", e)
print(f"\n{len(warnings)} WARNING(S)")
for w in warnings: print("  W:", w)
sys.exit(1 if errors else 0)
