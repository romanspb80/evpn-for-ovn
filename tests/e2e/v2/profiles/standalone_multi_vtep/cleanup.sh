#!/bin/bash
set -Eeuo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
V2_ROOT="$(cd "$ROOT/../.." && pwd)"
INFRA="$V2_ROOT/infrastructure"
EVIDENCE=""
AUTHORIZATION=""

usage() {
  echo "Usage: cleanup.sh --authorization CONSUMED_AUTHORIZATION.json --evidence PRIVATE_EVIDENCE_DIR"
}

while (($#)); do
  case "$1" in
    --evidence) EVIDENCE="$2"; shift 2 ;;
    --authorization) AUTHORIZATION="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[[ -n "$EVIDENCE" && -n "$AUTHORIZATION" ]] || {
  usage >&2
  exit 2
}
[[ -d "$EVIDENCE" && ! -L "$EVIDENCE" ]] || {
  echo "evidence must be an existing private directory" >&2
  exit 1
}

run_identity="$(
  python3 -B - "$V2_ROOT" "$AUTHORIZATION" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from infrastructure.context import load_authorization
doc=load_authorization(sys.argv[2], consumed=True, expected_scope="standalone-multivtep-type2")
print(doc["runID"])
PY
)" || exit 1

exec 9>"$EVIDENCE/$run_identity.lease"
chmod 600 "$EVIDENCE/$run_identity.lease"
flock -n 9 || { echo "exclusive run lease is not held" >&2; exit 1; }

receipt="$EVIDENCE/standalone-multi-vtep-ownership.json"
[[ -f "$receipt" && ! -L "$receipt" ]] || {
  echo "missing exact Standalone Multi-VTEP ownership receipt" >&2
  exit 1
}

python3 -B - "$receipt" "$run_identity" <<'PY'
import json
import sys
doc = json.load(open(sys.argv[1]))
if doc.get("runID") != sys.argv[2]:
    raise SystemExit("ownership receipt run identity differs from consumed authorization")
if doc.get("name") != "evpn-standalone-multi-vtep" or doc.get("scope") != "standalone-multivtep-type2":
    raise SystemExit("ownership receipt identity mismatch")
required = {"containers", "networks", "dockerDaemonIdentity", "preparedTopology"}
missing = sorted(required - set(doc))
if missing:
    raise SystemExit("missing ownership fields: " + ",".join(missing))
PY

docker_daemon="$(docker info --format '{{.ID}}')" || {
  echo "Docker daemon inspection failed; cleanup blocked" >&2
  exit 1
}
python3 -B - "$receipt" "$docker_daemon" <<'PY'
import json
import sys
if json.load(open(sys.argv[1]))["dockerDaemonIdentity"] != sys.argv[2]:
    raise SystemExit("Docker daemon identity changed; cleanup blocked")
PY

PREPARED_TOPOLOGY="$(python3 -B - "$receipt" <<'PY'
import json
import sys
doc = json.load(open(sys.argv[1]))
prep = doc.get("preparedTopology", {})
if not prep.get("filePath"):
    raise SystemExit("prepared topology identity missing from ownership receipt; cleanup blocked")
print(prep["filePath"])
PY
)"

python3 -B - "$PREPARED_TOPOLOGY" "$receipt" <<'PY'
import hashlib
import json
import sys
topo = open(sys.argv[1], "rb").read()
digest = hashlib.sha256(topo).hexdigest()
expected = json.load(open(sys.argv[2]))["preparedTopology"]["sha256"]
if digest != expected:
    raise SystemExit("prepared topology identity mismatch; cleanup blocked")
PY

python3 -B - "$receipt" <<'PY'
import json
import re
import subprocess
import sys
doc = json.load(open(sys.argv[1]))
for field, expected_names in (
    ("containers", {"clab-evpn-standalone-multi-vtep-ovn-a", "clab-evpn-standalone-multi-vtep-ovn-b", "clab-evpn-standalone-multi-vtep-external"}),
    ("networks", {"evpn-standalone-multi-vtep-mgmt"}),
):
    observed = doc.get(field, {})
    if set(observed) != expected_names:
        raise SystemExit(f"incomplete or unexpected ownership state for {field}")
    for name, value in observed.items():
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise SystemExit(f"invalid resource identity in receipt: {name}")
        if field == "containers":
            cmd = ["docker", "inspect", "--format", "{{.Id}}", name]
        else:
            cmd = ["docker", "network", "inspect", "--format", "{{.Id}}", name]
        actual = subprocess.check_output(cmd, text=True).strip()
        if actual != value:
            raise SystemExit(f"resource identity replaced or foreign: {name}")
PY

check_inventory() {
  local phase="$1"
  python3 -B - "$receipt" "$phase" <<'PY'
import json
import subprocess
import sys

doc = json.load(open(sys.argv[1]))
phase = sys.argv[2]
if phase not in {"pre", "post"}:
    raise SystemExit(f"invalid inventory verification phase: {phase}")

def command(label, *args):
    try:
        return subprocess.check_output(["docker", *args], text=True).strip()
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{phase}-destroy inventory command failed ({label}): exit {error.returncode}") from error

if command("daemon", "info", "--format", "{{.ID}}") != doc["dockerDaemonIdentity"]:
    raise SystemExit("daemon changed")

for kind, field, fmt, prefix in (
    ("container", "containers", "{{.ID}} {{.Names}}", "clab-evpn-standalone-multi-vtep-"),
    ("network", "networks", "{{.ID}} {{.Name}}", "evpn-standalone-multi-vtep-mgmt"),
):
    args = [kind, "ls"] + (["-a"] if kind == "container" else []) + ["--no-trunc", "--format", fmt]
    rows = [line.split() for line in command(kind, *args).splitlines()]
    if any(len(row) != 2 for row in rows):
        raise SystemExit(f"{phase}-destroy invalid inventory row shape")
    expected = doc[field]
    found = {name: ident for ident, name in rows if name.startswith(prefix) or ident in expected.values()}
    if found != (expected if phase == "pre" else {}):
        raise SystemExit(f"{phase}-destroy unexpected or remaining resources: {found!r}")
PY
}

check_inventory pre
containerlab destroy --topo "$PREPARED_TOPOLOGY" --name evpn-standalone-multi-vtep --cleanup
check_inventory post

python3 -B - "$EVIDENCE/cleanup-observations-v1.json" "$run_identity" <<'PY'
import json
import os
import sys
payload = {
    "schema": "standalone-cleanup-observations-v1",
    "runIdentity": sys.argv[2],
    "profileScope": "standalone-multivtep-type2",
    "ownedResourceIdentityVerified": True,
    "preparedTopologyIdentityVerified": True,
    "dockerDaemonIdentityVerified": True,
    "preDestroyOwnedInventoryExact": True,
    "postDestroyOwnedInventoryAbsent": True,
    "inventoryCommandFailures": [],
}
tmp = sys.argv[1] + ".tmp"
with open(tmp, "w", encoding="utf-8") as handle:
    json.dump(payload, handle, indent=2, sort_keys=True)
    handle.write("\n")
os.chmod(tmp, 0o600)
os.replace(tmp, sys.argv[1])
PY

python3 -B "$V2_ROOT/evidence/suite_acceptance.py" \
  --profile standalone-multivtep-type2 \
  --evidence-dir "$EVIDENCE" \
  --cleanup-status PASS_INDEPENDENTLY_VERIFIED >/dev/null

echo "Standalone Multi-VTEP owned cleanup completed."
