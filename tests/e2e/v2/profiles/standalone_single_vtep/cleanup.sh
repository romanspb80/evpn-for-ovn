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
[[ -n "$EVIDENCE" ]] || { usage >&2; exit 2; }
[[ -n "$AUTHORIZATION" ]] || { usage >&2; exit 2; }
[[ -d "$EVIDENCE" && ! -L "$EVIDENCE" ]] || {
  echo "evidence must be an existing private directory" >&2
  exit 1
}

run_identity="$(python3 -B - "$V2_ROOT" "$AUTHORIZATION" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from infrastructure.context import load_authorization
doc=load_authorization(sys.argv[2], consumed=True)
print(doc["runID"])
PY
)" || exit 1
exec 9>"$EVIDENCE/$run_identity.lease"
chmod 600 "$EVIDENCE/$run_identity.lease"
flock -n 9 || { echo "exclusive run lease is not held" >&2; exit 1; }

receipt="$EVIDENCE/standalone-single-vtep-ownership.json"
python3 -B - "$receipt" "$run_identity" <<'PY'
import json,sys
doc=json.load(open(sys.argv[1]))
if doc.get("runID")!=sys.argv[2]:
    raise SystemExit("ownership receipt run identity differs from consumed authorization")
PY

[[ -f "$receipt" && ! -L "$receipt" ]] || {
  echo "missing exact Standalone Single-VTEP ownership receipt" >&2
  exit 1
}

python3 -B - "$receipt" <<'PY'
import json, sys
try:
    doc=json.load(open(sys.argv[1]))
except json.JSONDecodeError as error:
    raise SystemExit(f"invalid ownership receipt: {error}")
required={"name","scope","runID","dockerDaemonIdentity","containers","networks","namespaces"}
missing=required-set(doc)
if missing:
    raise SystemExit("missing ownership fields: "+",".join(sorted(missing)))
if doc["name"]!="evpn-standalone-single-vtep" or doc["scope"]!="standalone-type2":
    raise SystemExit("ownership receipt identity mismatch")
PY

docker_daemon="$(docker info --format '{{.ID}}')" || {
  echo "Docker daemon inspection failed; cleanup blocked" >&2
  exit 1
}
python3 -B - "$receipt" "$docker_daemon" <<'PY'
import json, sys
doc=json.load(open(sys.argv[1]))
if doc["dockerDaemonIdentity"]!=sys.argv[2]:
    raise SystemExit("Docker daemon identity changed; cleanup blocked")
PY

# Extract prepared topology path and identity from ownership receipt
PREPARED_TOPOLOGY="$(python3 -B - "$receipt" <<'PY'
import json, sys
doc=json.load(open(sys.argv[1]))
prep_topo=doc.get("preparedTopology",{})
if not prep_topo.get("filePath"):
    raise SystemExit("prepared topology identity missing from ownership receipt; cleanup blocked")
print(prep_topo["filePath"])
PY
)"
[[ -n "$PREPARED_TOPOLOGY" ]] || exit 1

# Verify prepared topology identity before cleanup
if ! python3 -B - "$PREPARED_TOPOLOGY" "$receipt" <<'PY'
import json, hashlib, sys
topo_path=sys.argv[1]
receipt_path=sys.argv[2]
try:
    with open(topo_path,"rb") as f:
        topo_data=f.read()
    topo_digest=hashlib.sha256(topo_data).hexdigest()
except (OSError,IOError) as e:
    raise SystemExit(f"cannot read prepared topology: {e}")
doc=json.load(open(receipt_path))
prep_topo=doc.get("preparedTopology",{})
expected_digest=prep_topo.get("sha256")
if expected_digest!=topo_digest:
    raise SystemExit(f"prepared topology identity mismatch; cleanup blocked")
PY
then
  exit 1
fi

python3 -B - "$receipt" <<'PY' || exit 1
import json, sys
doc=json.load(open(sys.argv[1]))
containers=doc.get("containers",{})
networks=doc.get("networks",{})
import re
if set(containers)!={"clab-evpn-standalone-single-vtep-ovn","clab-evpn-standalone-single-vtep-external"} or set(networks)!={"evpn-standalone-single-vtep-mgmt"}:
    raise SystemExit("incomplete or unexpected ownership state; cleanup blocked")
if any(not re.fullmatch(r"[0-9a-f]{64}",v) for v in [*containers.values(),*networks.values()]):
    raise SystemExit("invalid resource identity")
PY

while IFS= read -r name; do
  if ! result="$(docker inspect --format '{{.Id}}' "$name" 2>/dev/null)"; then
    echo "Docker inspection failed for run-owned container: $name" >&2
    exit 1
  fi
  expected="$(python3 -B - "$receipt" "$name" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["containers"].get(sys.argv[2],""))
PY
)"
  if [[ "$expected" != "$result" ]]; then
    echo "container identity replaced or foreign: $name" >&2
    exit 1
  fi
done < <(python3 -B - "$receipt" <<'PY'
import json,sys
print("\n".join(json.load(open(sys.argv[1]))["containers"]))
PY
)

while IFS= read -r name; do
  expected="$(python3 -B - "$receipt" "$name" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["networks"].get(sys.argv[2],""))
PY
)"
  if ! actual="$(docker network inspect --format '{{.Id}}' "$name" 2>/dev/null)"; then
    echo "Docker network inspection failed: $name" >&2
    exit 1
  fi
  [[ "$actual" == "$expected" ]] || {
    echo "network identity replaced or foreign: $name" >&2
    exit 1
  }
done < <(python3 -B - "$receipt" <<'PY'
import json,sys
print("\n".join(json.load(open(sys.argv[1]))["networks"]))
PY
)

# Independent inventories must succeed before and after destruction.
check_inventory() {
  local phase="$1"
  python3 -B - "$receipt" "$phase" <<'PY'
import json, subprocess, sys
receipt=json.load(open(sys.argv[1]))
phase=sys.argv[2]
if phase not in {"pre", "post"}:
    raise SystemExit(f"invalid inventory verification phase: {phase}")
def command(label,*args):
    try:
        return subprocess.check_output(["docker",*args],text=True).strip()
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{phase}-destroy inventory command failed ({label}): exit {error.returncode}") from error
if command("daemon","info","--format","{{.ID}}")!=receipt["dockerDaemonIdentity"]:
    raise SystemExit("daemon changed")
for kind,field,fmt,prefix in (("container","containers","{{.ID}} {{.Names}}","clab-evpn-standalone-single-vtep-"),("network","networks","{{.ID}} {{.Name}}","evpn-standalone-single-vtep-mgmt")):
    args=[kind,"ls"]+(["-a"] if kind=="container" else [])+["--no-trunc","--format",fmt]
    rows=[line.split() for line in command(kind,*args).splitlines()]
    if any(len(row)!=2 for row in rows):
        raise SystemExit(f"{phase}-destroy invalid inventory row shape")
    expected=receipt[field]
    found={name:ident for ident,name in rows if name.startswith(prefix) or ident in expected.values()}
    if found!=(expected if phase=="pre" else {}):
        raise SystemExit(f"{phase}-destroy unexpected or remaining resources: {found!r}")
PY
  local rc=$?
  if (( rc != 0 )); then
    echo "independent inventory failed during ${phase}-destroy verification" >&2
    return "$rc"
  fi
}
check_inventory pre
containerlab destroy --topo "$PREPARED_TOPOLOGY" --name evpn-standalone-single-vtep --cleanup
check_inventory post

python3 -B - "$EVIDENCE/cleanup-observations-v1.json" "$run_identity" <<'PY'
import json
import os
import sys
payload = {
    "schema": "standalone-cleanup-observations-v1",
    "runIdentity": sys.argv[2],
    "profileScope": "standalone-type2",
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
  --profile standalone-type2 \
  --evidence-dir "$EVIDENCE" \
  --cleanup-status PASS_INDEPENDENTLY_VERIFIED >/dev/null
