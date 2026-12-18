#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
V2_ROOT="$(cd "$ROOT/../.." && pwd)"
INFRA="$V2_ROOT/infrastructure"
TOPOLOGY="$ROOT/topology.clab.yml"
source "$INFRA/runtime_controller.sh"

AUTHORIZATION=""
EVIDENCE=""
MIN_FREE_BYTES=""
ARTIFACTS=""
EXECUTION_BOUNDARY_BASELINE=""
INDEPENDENT_GUEST_VERIFICATION=""
CANONICAL_ARTIFACT_MANIFEST=""
PREPARED_TOPOLOGY=""
RUN_ID=""
DOCKER_DAEMON_ID=""
MULTI_VTEP_SETUP_STAGE="preflight"
MULTI_VTEP_FAILURE_CAPTURED="false"
MULTI_VTEP_FAILURE_REASON=""
MULTI_VTEP_FAILED_COMMAND="unknown"
MULTI_VTEP_FAILED_LINE="0"

multi_vtep_set_stage() {
  MULTI_VTEP_SETUP_STAGE="$1"
  python3 -B "$V2_ROOT/core/execution_events.py" "standalone-multivtep-type2" "$1" "${RUN_ID:-}" || true
}

multi_vtep_capture_failure_diagnostics() {
  local status="$1"
  local failed_command="$2"
  local failed_line="$3"
  local manifest_path="$ARTIFACTS"
  if [[ -n "$CANONICAL_ARTIFACT_MANIFEST" && -f "$CANONICAL_ARTIFACT_MANIFEST" ]]; then
    manifest_path="$CANONICAL_ARTIFACT_MANIFEST"
  fi
  [[ "$MULTI_VTEP_FAILURE_CAPTURED" == "true" ]] && return 0
  MULTI_VTEP_FAILURE_CAPTURED="true"
  [[ -n "$EVIDENCE" ]] || return 0
  python3 -B "$INFRA/startup_diagnostics.py" \
    --evidence "$EVIDENCE" \
    --ownership "$EVIDENCE/standalone-multi-vtep-ownership.json" \
    --manifest "$manifest_path" \
    --failed-command "$failed_command" \
    --failed-status "$status" \
    --stage "${MULTI_VTEP_SETUP_STAGE}:line-${failed_line}" >/dev/null 2>&1 || true
}

multi_vtep_fail() {
  local reason="$1"
  local status="${2:-1}"
  MULTI_VTEP_FAILURE_REASON="$reason"
  MULTI_VTEP_FAILED_COMMAND="$reason"
  echo "$reason" >&2
  exit "$status"
}

multi_vtep_on_error() {
  local status="$?"
  MULTI_VTEP_FAILED_LINE="${BASH_LINENO[0]:-0}"
  MULTI_VTEP_FAILED_COMMAND="${BASH_COMMAND:-unknown}"
  return "$status"
}

multi_vtep_on_exit() {
  local status="$?"
  trap - EXIT ERR
  if (( status == 0 )); then
    exit 0
  fi
  set +e
  local failed_command="$MULTI_VTEP_FAILED_COMMAND"
  if [[ -n "$MULTI_VTEP_FAILURE_REASON" ]]; then
    failed_command="$MULTI_VTEP_FAILURE_REASON"
  fi
  local failed_line="$MULTI_VTEP_FAILED_LINE"
  multi_vtep_capture_failure_diagnostics "$status" "$failed_command" "$failed_line"
  exit "$status"
}

usage() {
  cat <<'EOF'
Usage:
  setup.sh --authorization PRIVATE_AUTHORIZATION.json --evidence PRIVATE_EVIDENCE_DIR \
                 --min-free-bytes OWNER_APPROVED_NUMBER --artifacts ARTIFACTS.json \
                 --execution-boundary-baseline OWNER_APPROVED_BASELINE.json \
                 --independent-guest-verification LIBVIRT_SSH_VERIFICATION.json
EOF
}

while (($#)); do
  case "$1" in
    --authorization) AUTHORIZATION="$2"; shift 2 ;;
    --evidence) EVIDENCE="$2"; shift 2 ;;
    --min-free-bytes) MIN_FREE_BYTES="$2"; shift 2 ;;
    --artifacts) ARTIFACTS="$2"; shift 2 ;;
    --execution-boundary-baseline) EXECUTION_BOUNDARY_BASELINE="$2"; shift 2 ;;
    --independent-guest-verification) INDEPENDENT_GUEST_VERIFICATION="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$AUTHORIZATION" || -z "$EVIDENCE" || -z "$MIN_FREE_BYTES" || -z "$ARTIFACTS" \
  || -z "$EXECUTION_BOUNDARY_BASELINE" || -z "$INDEPENDENT_GUEST_VERIFICATION" ]]; then
  usage >&2
  exit 2
fi

[[ "$MIN_FREE_BYTES" =~ ^[0-9]+$ ]] || {
  echo "--min-free-bytes must be an owner-approved decimal byte count" >&2
  exit 1
}

[[ -f "$AUTHORIZATION" && ! -L "$AUTHORIZATION" ]] || {
  echo "authorization must be a private regular file, not a symlink" >&2
  exit 1
}

mkdir -p -m 700 "$EVIDENCE"
[[ ! -L "$EVIDENCE" ]] || {
  echo "evidence path must not be a symlink" >&2
  exit 1
}

if [[ "$(stat -c '%u:%a' "$AUTHORIZATION")" != "$(id -u):600" ]]; then
  echo "authorization must be owned by the executing user and mode 0600" >&2
  exit 1
fi
if [[ "$(stat -c '%u:%a' "$EVIDENCE")" != "$(id -u):700" ]]; then
  echo "evidence directory must be owned by the executing user and mode 0700" >&2
  exit 1
fi

free_bytes="$(df -PB1 "$EVIDENCE" | awk 'NR==2 {print $4}')"
(( free_bytes >= MIN_FREE_BYTES )) || {
  echo "free bytes below owner-approved minimum: $free_bytes < $MIN_FREE_BYTES" >&2
  exit 1
}

multi_vtep_set_stage "execution-boundary-verification"
python3 -B "$INFRA/execution_boundary_gate.py" verify \
  --authorization "$AUTHORIZATION" \
  --execution-boundary-baseline "$EXECUTION_BOUNDARY_BASELINE" \
  --independent-guest-verification "$INDEPENDENT_GUEST_VERIFICATION" \
  --scope standalone-multivtep-type2 \
  --receipt "$EVIDENCE/execution-boundary-preflight.json" >/dev/null || {
  multi_vtep_fail "execution boundary verification failed"
}

RUN_ID="$(
  python3 -B - "$V2_ROOT" "$AUTHORIZATION" <<'PY'
import re
import sys
sys.path.insert(0, sys.argv[1])
from infrastructure.context import load_authorization
doc = load_authorization(sys.argv[2], expected_scope="standalone-multivtep-type2")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}", doc["runID"]):
    raise SystemExit("invalid run identity")
print(doc["runID"])
PY
)"

EVIDENCE="$(realpath "$EVIDENCE")"
for marker in "standalone-multi-vtep-ownership.json" "standalone-multi-vtep-result.json" suite-evidence-v1.json; do
  [[ ! -e "$EVIDENCE/$marker" && ! -L "$EVIDENCE/$marker" ]] || { echo "evidence already used" >&2; exit 1; }
done
LEASE="$EVIDENCE/$RUN_ID.lease"
exec 9>"$LEASE"
chmod 600 "$LEASE"
flock -n 9 || {
  echo "exclusive run lease is already held" >&2
  exit 1
}
printf '%s\n' "$RUN_ID" >&9
trap 'multi_vtep_on_error' ERR
trap 'multi_vtep_on_exit' EXIT

for tool in containerlab docker; do
  command -v "$tool" >/dev/null || {
    multi_vtep_fail "missing required host tool: $tool"
  }
done

containers="$(docker container ls -a --format '{{.Names}}')"
networks="$(docker network ls --format '{{.Name}}')"
if grep -Eq '^clab-evpn-standalone-multi-vtep-' <<<"$containers" || grep -Fxq evpn-standalone-multi-vtep-mgmt <<<"$networks"; then
  multi_vtep_fail "conflicting Standalone Multi-VTEP resources"
fi

python3 -B "$INFRA/standalone_network_guard.py" --subnet 172.30.246.0/24 || \
  multi_vtep_fail "management subnet is not available"

multi_vtep_set_stage "artifact-input-validation"
CANONICAL_ARTIFACT_MANIFEST="$EVIDENCE/artifacts-input.manifest.json"
ARTIFACT_VERIFICATION_RECORD="$EVIDENCE/artifacts-verification-record.json"
python3 -B - "$V2_ROOT" "$ARTIFACTS" \
  "$V2_ROOT/../../../tools/e2e/v2/artifacts.py" \
  "$CANONICAL_ARTIFACT_MANIFEST" \
  "$ARTIFACT_VERIFICATION_RECORD" <<'PY'
import json
import sys

sys.path.insert(0, sys.argv[1])
from evidence import artifact_input_manifest

input_manifest = artifact_input_manifest.load_manifest(sys.argv[2], require_paths_exist=True)
artifact_input_manifest.write_private_json_exclusive(sys.argv[4], input_manifest)
result = artifact_input_manifest.run_verifier(input_manifest, sys.argv[3])
if result.returncode:
    raise SystemExit("artifact verification failed:\n" + result.stdout + result.stderr)
verification_record = json.loads(result.stdout)
artifact_input_manifest.write_private_json_exclusive(sys.argv[5], verification_record)
PY

multi_vtep_set_stage "guest-free-space-post-artifacts"
python3 -B "$INFRA/execution_boundary_gate.py" disk \
  --path "$EVIDENCE" \
  --min-bytes 85899345920 \
  --receipt "$EVIDENCE/guest-free-space-post-artifacts.json" >/dev/null || {
  multi_vtep_fail "guest disk space verification failed after artifact preparation"
}

DOCKER_DAEMON_ID="$(docker info --format '{{.ID}}')" || {
  multi_vtep_fail "Docker daemon identity inspection failed before provisioning"
}

python3 -B - "$EVIDENCE/standalone-multi-vtep-ownership.json" "$RUN_ID" "$DOCKER_DAEMON_ID" "$AUTHORIZATION" <<'PY'
import json
import sys
auth = json.load(open(sys.argv[4]))
if auth["dockerDaemonIdentity"] != sys.argv[3]:
    raise SystemExit("daemon changed")
doc = {
    "hostIdentity": auth["hostIdentity"],
    "bootIdentity": auth["bootIdentity"],
    "name": "evpn-standalone-multi-vtep",
    "scope": "standalone-multivtep-type2",
    "runID": sys.argv[2],
    "dockerDaemonIdentity": sys.argv[3],
    "containers": {},
    "networks": {},
    "namespaces": {},
    "phase": "reserved",
}
open(sys.argv[1], "x").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
chmod 600 "$EVIDENCE/standalone-multi-vtep-ownership.json"

PREPARED_TOPOLOGY="$EVIDENCE/topology-multi-vtep-prepared.clab.yml"
multi_vtep_set_stage "prepare-topology"
python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" "$TOPOLOGY" "$ROOT" "$PREPARED_TOPOLOGY" "$EVIDENCE/standalone-multi-vtep-ownership.json" <<'PY'
import hashlib
import json
import os
from pathlib import Path
import sys
import yaml

doc = json.load(open(sys.argv[1]))
topo = yaml.safe_load(open(sys.argv[2]))
topology_root = Path(sys.argv[3])
prep_topology = Path(sys.argv[4])
ownership_path = Path(sys.argv[5])

for node in topo.get("topology", {}).get("nodes", {}).values():
    binds = list(node.get("binds", []))
    for i, bind in enumerate(binds):
        if not isinstance(bind, str) or ":" not in bind:
            continue
        parts = bind.split(":")
        if len(parts) not in (2, 3):
            raise SystemExit(f"invalid bind: {bind}")
        source = os.path.abspath(os.path.join(topology_root, parts[0]))
        if not os.path.exists(source):
            raise SystemExit(f"bind source not found: {source}")
        binds[i] = ":".join([source, *parts[1:]])
    node["binds"] = binds

for node_name in ("ovn-a", "ovn-b"):
    node = topo["topology"]["nodes"][node_name]
    binds = list(node.get("binds", []))
    for key, target in (
        ("nodeAgent", "/usr/local/bin/evpn_node_agent"),
        ("gobgpd", "/opt/evpn-e2e/bin/gobgpd"),
        ("gobgp", "/opt/evpn-e2e/bin/gobgp"),
    ):
        src = str(Path(doc[key]["path"]).absolute())
        mount = f"{src}:{target}:ro"
        if mount not in binds:
            binds.append(mount)
    node["binds"] = binds
    node["image"] = doc["ovn"]["reference"]
    topo["topology"]["nodes"][node_name] = node

external = topo["topology"]["nodes"]["external"]
external["image"] = doc["frr"]["reference"]
topo["topology"]["nodes"]["external"] = external

yaml.safe_dump(topo, prep_topology.open("w"), sort_keys=False)
digest = hashlib.sha256(prep_topology.read_bytes()).hexdigest()

ownership = json.load(ownership_path.open())
ownership["preparedTopology"] = {
    "filePath": str(prep_topology),
    "sha256": digest,
    "phase": "prepared",
}
ownership_path.write_text(json.dumps(ownership, indent=2, sort_keys=True) + "\n")
os.chmod(ownership_path, 0o600)
PY

multi_vtep_set_stage "attempt-budget-reservation"
python3 -B "$INFRA/attempt_budget.py" reserve \
  --authorization "$AUTHORIZATION" \
  --profile standalone-multivtep-type2 \
  --run-id "$RUN_ID" \
  --workspace "$EVIDENCE" \
  --receipt "$EVIDENCE/attempt-reservation.json" >/dev/null || {
  multi_vtep_fail "attempt budget reservation failed"
}

multi_vtep_set_stage "pre-deploy-recheck-critical-inputs"
python3 -B "$INFRA/execution_boundary_gate.py" verify \
  --authorization "$AUTHORIZATION" \
  --execution-boundary-baseline "$EXECUTION_BOUNDARY_BASELINE" \
  --independent-guest-verification "$INDEPENDENT_GUEST_VERIFICATION" \
  --scope standalone-multivtep-type2 \
  --receipt "$EVIDENCE/execution-boundary-predeploy.json" >/dev/null || {
  multi_vtep_fail "execution boundary recheck failed before deployment"
}
python3 -B - "$V2_ROOT" "$CANONICAL_ARTIFACT_MANIFEST" \
  "$V2_ROOT/../../../tools/e2e/v2/artifacts.py" \
  "$EVIDENCE/artifacts-verification-predeploy.json" <<'PY'
import json
import sys

sys.path.insert(0, sys.argv[1])
from evidence import artifact_input_manifest

manifest = artifact_input_manifest.load_manifest(sys.argv[2], require_paths_exist=True)
result = artifact_input_manifest.run_verifier(manifest, sys.argv[3])
if result.returncode:
    raise SystemExit("artifact verification recheck failed:\n" + result.stdout + result.stderr)
artifact_input_manifest.write_private_json_exclusive(sys.argv[4], json.loads(result.stdout))
PY

consumed="$AUTHORIZATION.consumed"
[[ ! -e "$consumed" ]] || {
  multi_vtep_fail "authorization has already been consumed"
}
mv -n "$AUTHORIZATION" "$consumed"
[[ ! -e "$AUTHORIZATION" ]] || {
  multi_vtep_fail "atomic authorization consumption failed"
}
if [[ "$(docker info --format '{{.ID}}')" != "$DOCKER_DAEMON_ID" ]]; then
  multi_vtep_fail "Docker daemon identity changed before deployment"
fi

multi_vtep_set_stage "containerlab-deploy"
containerlab deploy --topo "$PREPARED_TOPOLOGY" --name evpn-standalone-multi-vtep

wait_container() {
  local container="$1"
  for _ in $(seq 1 90); do
    docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null | grep -qx running && return 0
    sleep 1
  done
  multi_vtep_fail "Containerlab node did not become running: $container"
}
wait_container clab-evpn-standalone-multi-vtep-ovn-a
wait_container clab-evpn-standalone-multi-vtep-ovn-b
wait_container clab-evpn-standalone-multi-vtep-external

python3 -B - "$EVIDENCE/standalone-multi-vtep-ownership.json" <<'PY'
import json
import os
import re
import subprocess
import sys
path = sys.argv[1]
doc = json.load(open(path))
for kind, field, names in (
    ("container", "containers", ("clab-evpn-standalone-multi-vtep-ovn-a", "clab-evpn-standalone-multi-vtep-ovn-b", "clab-evpn-standalone-multi-vtep-external")),
    ("network", "networks", ("evpn-standalone-multi-vtep-mgmt",)),
):
    for name in names:
        value = subprocess.check_output(["docker", kind, "inspect", "--format", "{{.Id}}", name], text=True).strip()
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise SystemExit(f"invalid resource identity: {name}")
        doc[field][name] = value
doc["phase"] = "deployed"
open(path, "w").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
os.chmod(path, 0o600)
PY

docker exec clab-evpn-standalone-multi-vtep-ovn-a sh -ec '
  ip addr replace 198.18.10.2/24 dev eth1
  ip addr replace 198.18.11.2/24 dev eth2
  ip link set eth1 up
  ip link set eth2 up
  ovs-vsctl set Open_vSwitch . \
    external_ids:ovn-encap-type=geneve \
    external_ids:ovn-encap-ip=198.18.11.2 \
    external_ids:ovn-evpn-local-ip=198.18.10.2 \
    external_ids:ovn-evpn-vxlan-ports=4789 \
    external_ids:hostname=evpn-standalone-multi-vtep-ovn-a
'
docker exec clab-evpn-standalone-multi-vtep-ovn-b sh -ec '
  ip addr replace 198.18.20.2/24 dev eth1
  ip addr replace 198.18.11.3/24 dev eth2
  ip link set eth1 up
  ip link set eth2 up
  ovs-vsctl set Open_vSwitch . \
    external_ids:ovn-remote=tcp:198.18.11.2:6642 \
    external_ids:ovn-encap-type=geneve \
    external_ids:ovn-encap-ip=198.18.11.3 \
    external_ids:ovn-evpn-local-ip=198.18.20.2 \
    external_ids:ovn-evpn-vxlan-ports=4789 \
    external_ids:hostname=evpn-standalone-multi-vtep-ovn-b
'

chassis_a_name="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovs-vsctl --if-exists get Open_vSwitch . external_ids:system-id | tr -d '"\r\n')"
chassis_b_name="$(docker exec clab-evpn-standalone-multi-vtep-ovn-b ovs-vsctl --if-exists get Open_vSwitch . external_ids:system-id | tr -d '"\r\n')"
[[ "$chassis_a_name" =~ ^[A-Za-z0-9._:-]+$ ]] || { echo "invalid chassis A identity" >&2; exit 1; }
[[ "$chassis_b_name" =~ ^[A-Za-z0-9._:-]+$ ]] || { echo "invalid chassis B identity" >&2; exit 1; }

chassis_a_uuid=""
chassis_b_uuid=""
for _ in $(seq 1 90); do
  chassis_a_uuid="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl --bare --columns=_uuid find Chassis name="$chassis_a_name" 2>/dev/null | tr -d '[:space:]')"
  chassis_b_uuid="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl --bare --columns=_uuid find Chassis name="$chassis_b_name" 2>/dev/null | tr -d '[:space:]')"
  if [[ "$chassis_a_uuid" =~ ^[0-9a-f-]{36}$ && "$chassis_b_uuid" =~ ^[0-9a-f-]{36}$ ]]; then
    break
  fi
  sleep 1
done
[[ "$chassis_a_uuid" =~ ^[0-9a-f-]{36}$ ]] || { echo "chassis A not registered in OVN SB" >&2; exit 1; }
[[ "$chassis_b_uuid" =~ ^[0-9a-f-]{36}$ ]] || { echo "chassis B not registered in OVN SB" >&2; exit 1; }

docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --may-exist ls-add ls-multi-vtep
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl set-connection ptcp:6641:198.18.11.2
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl set-connection ptcp:6642:198.18.11.2
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl set Logical_Switch ls-multi-vtep \
  other_config:dynamic-routing-vni=1000 \
  other_config:dynamic-routing-bridge-ifname=evpnbr1000 \
  other_config:dynamic-routing-vxlan-ifname=evpnvx1000

docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --may-exist lsp-add ls-multi-vtep multi-vtep-local-a
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-addresses multi-vtep-local-a "02:00:00:fb:00:0a 10.200.1.10"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-port-security multi-vtep-local-a "02:00:00:fb:00:0a 10.200.1.10"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl set Logical_Switch_Port multi-vtep-local-a options:requested-chassis="$chassis_a_name"

docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --may-exist lsp-add ls-multi-vtep multi-vtep-survivor-a
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-addresses multi-vtep-survivor-a "02:00:00:fb:00:0b 10.200.1.11"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-port-security multi-vtep-survivor-a "02:00:00:fb:00:0b 10.200.1.11"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl set Logical_Switch_Port multi-vtep-survivor-a options:requested-chassis="$chassis_a_name"

docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --may-exist lsp-add ls-multi-vtep multi-vtep-local-b
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-addresses multi-vtep-local-b "02:00:00:fb:00:14 10.200.1.20"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl lsp-set-port-security multi-vtep-local-b "02:00:00:fb:00:14 10.200.1.20"
docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl set Logical_Switch_Port multi-vtep-local-b options:requested-chassis="$chassis_b_name"

port_uuid_a="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --bare --columns=_uuid find Logical_Switch_Port name=multi-vtep-local-a | tr -d '[:space:]')"
port_uuid_survivor_a="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --bare --columns=_uuid find Logical_Switch_Port name=multi-vtep-survivor-a | tr -d '[:space:]')"
port_uuid_b="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-nbctl --bare --columns=_uuid find Logical_Switch_Port name=multi-vtep-local-b | tr -d '[:space:]')"
[[ "$port_uuid_a" =~ ^[0-9a-f-]{36}$ && "$port_uuid_survivor_a" =~ ^[0-9a-f-]{36}$ && "$port_uuid_b" =~ ^[0-9a-f-]{36}$ ]] || {
  echo "unable to obtain exact OVN logical-port UUIDs for Standalone Multi-VTEP" >&2
  exit 1
}

docker exec -i clab-evpn-standalone-multi-vtep-ovn-a sh -s -- multi-vtep-local-a multi-a-eth multi-a-if < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-multi-vtep-ovn-a sh -ec '
  ip -n multi-vtep-local-a link set lo up
  ip -n multi-vtep-local-a link set multi-a-if address 02:00:00:fb:00:0a
  ip -n multi-vtep-local-a addr replace 10.200.1.10/24 dev multi-a-if
  ip -n multi-vtep-local-a link set multi-a-if up
  ovs-vsctl --may-exist add-port br-int multi-a-eth -- \
    set interface multi-a-eth type=system external_ids:iface-id=multi-vtep-local-a
  ip link set multi-a-eth up
'
docker exec -i clab-evpn-standalone-multi-vtep-ovn-a sh -s -- multi-vtep-survivor-a multi-surv-eth multi-surv-if < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-multi-vtep-ovn-a sh -ec '
  ip -n multi-vtep-survivor-a link set lo up
  ip -n multi-vtep-survivor-a link set multi-surv-if address 02:00:00:fb:00:0b
  ip -n multi-vtep-survivor-a addr replace 10.200.1.11/24 dev multi-surv-if
  ip -n multi-vtep-survivor-a link set multi-surv-if up
  ovs-vsctl --may-exist add-port br-int multi-surv-eth -- \
    set interface multi-surv-eth type=system external_ids:iface-id=multi-vtep-survivor-a
  ip link set multi-surv-eth up
'

docker exec -i clab-evpn-standalone-multi-vtep-ovn-b sh -s -- multi-vtep-local-b multi-b-eth multi-b-if < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-multi-vtep-ovn-b sh -ec '
  ip -n multi-vtep-local-b link set lo up
  ip -n multi-vtep-local-b link set multi-b-if address 02:00:00:fb:00:14
  ip -n multi-vtep-local-b addr replace 10.200.1.20/24 dev multi-b-if
  ip -n multi-vtep-local-b link set multi-b-if up
  ovs-vsctl --may-exist add-port br-int multi-b-eth -- \
    set interface multi-b-eth type=system external_ids:iface-id=multi-vtep-local-b
  ip link set multi-b-eth up
'

for _ in $(seq 1 90); do
  binding_a="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl --bare --columns=chassis find Port_Binding logical_port=multi-vtep-local-a 2>/dev/null | tr -d '[:space:]')"
  binding_survivor="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl --bare --columns=chassis find Port_Binding logical_port=multi-vtep-survivor-a 2>/dev/null | tr -d '[:space:]')"
  binding_b="$(docker exec clab-evpn-standalone-multi-vtep-ovn-a ovn-sbctl --bare --columns=chassis find Port_Binding logical_port=multi-vtep-local-b 2>/dev/null | tr -d '[:space:]')"
  if [[ "$binding_a" == "$chassis_a_uuid" && "$binding_survivor" == "$chassis_a_uuid" && "$binding_b" == "$chassis_b_uuid" ]]; then
    break
  fi
  sleep 1
done
[[ "$binding_a" == "$chassis_a_uuid" && "$binding_survivor" == "$chassis_a_uuid" && "$binding_b" == "$chassis_b_uuid" ]] || {
  echo "OVN logical-port binding to expected chassis did not become ready for Standalone Multi-VTEP" >&2
  exit 1
}

for container in clab-evpn-standalone-multi-vtep-ovn-a clab-evpn-standalone-multi-vtep-ovn-b; do
  local_vtep="198.18.10.2"
  [[ "$container" == "clab-evpn-standalone-multi-vtep-ovn-b" ]] && local_vtep="198.18.20.2"
  docker exec "$container" sh -ec "
    ip link show evpnbr1000 >/dev/null 2>&1 || ip link add evpnbr1000 type bridge
    ip link set evpnbr1000 up
    ip link show evpnvx1000 >/dev/null 2>&1 || \
      ip link add evpnvx1000 type vxlan id 1000 local $local_vtep dstport 60100 nolearning
    ip link set evpnvx1000 master evpnbr1000
    ip link set evpnvx1000 up
  "
done

for container in clab-evpn-standalone-multi-vtep-ovn-a clab-evpn-standalone-multi-vtep-ovn-b; do
  local_vtep="198.18.10.2"
  [[ "$container" == "clab-evpn-standalone-multi-vtep-ovn-b" ]] && local_vtep="198.18.20.2"
  docker exec -i "$container" python3 -B - "$local_vtep" <<'PY'
import json
import subprocess
import sys

local_vtep = sys.argv[1]

def run(*args):
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(args)} failed: {result.stdout}{result.stderr}")
    return result.stdout.strip()

bridge_links = json.loads(run("ip", "-j", "-d", "link", "show", "dev", "evpnbr1000"))
if len(bridge_links) != 1:
    raise SystemExit("bridge evpnbr1000 is missing")
bridge = bridge_links[0]
if bridge.get("linkinfo", {}).get("info_kind") != "bridge":
    raise SystemExit("evpnbr1000 is not a Linux bridge")
if "UP" not in set(bridge.get("flags") or []):
    raise SystemExit("evpnbr1000 is not operationally up")

vxlan_links = json.loads(run("ip", "-j", "-d", "link", "show", "dev", "evpnvx1000"))
if len(vxlan_links) != 1:
    raise SystemExit("VXLAN netdevice evpnvx1000 is missing")
vxlan = vxlan_links[0]
if vxlan.get("linkinfo", {}).get("info_kind") != "vxlan":
    raise SystemExit("evpnvx1000 is not a Linux VXLAN device")
if vxlan.get("master") != "evpnbr1000":
    raise SystemExit("evpnvx1000 is not enslaved to evpnbr1000")
if "UP" not in set(vxlan.get("flags") or []):
    raise SystemExit("evpnvx1000 is not operationally up")

data = vxlan.get("linkinfo", {}).get("info_data", {})
if int(data.get("id", -1)) != 1000:
    raise SystemExit("evpnvx1000 VNI is not 1000")
if data.get("local") != local_vtep:
    raise SystemExit(f"evpnvx1000 local VTEP is not {local_vtep}")
if int(data.get("port", -1)) != 60100:
    raise SystemExit("evpnvx1000 destination UDP port is not 60100")
remote = data.get("remote")
if remote not in (None, "", "0.0.0.0", "::", "any"):
    raise SystemExit("evpnvx1000 must not have a static remote VTEP")
PY
done

docker exec clab-evpn-standalone-multi-vtep-external sh -ec '
  ip link show br1000 >/dev/null 2>&1 || ip link add br1000 type bridge
  ip link set br1000 up
  ip link show vxlan1000 >/dev/null 2>&1 || \
    ip link add vxlan1000 type vxlan id 1000 local 198.18.10.4 dstport 4789 nolearning
  # Route to both VTEPs using their respective physical underlay interfaces.
  # The single external VTEP address is not a reason to bind VXLAN to eth1.
  ip route get 198.18.10.2 from 198.18.10.4 | grep -Eq " dev eth1( |$)"
  ip route get 198.18.20.2 from 198.18.10.4 | grep -Eq " dev eth2( |$)"
  ip link set vxlan1000 master br1000
  ip link set vxlan1000 up
  bridge fdb append 00:00:00:00:00:00 dev vxlan1000 dst 198.18.10.2 self permanent
  bridge fdb append 00:00:00:00:00:00 dev vxlan1000 dst 198.18.20.2 self permanent
'
docker exec -i clab-evpn-standalone-multi-vtep-external sh -s -- multi-vtep-external multi-ext-eth multi-ext-if < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-multi-vtep-external sh -ec '
  ip -n multi-vtep-external link set lo up
  ip -n multi-vtep-external link set multi-ext-if address 02:00:00:fb:00:65
  ip -n multi-vtep-external addr replace 10.200.1.101/24 dev multi-ext-if
  ip -n multi-vtep-external link set multi-ext-if up
  ip link set multi-ext-eth master br1000
  ip link set multi-ext-eth up
  bridge fdb replace 02:00:00:fb:00:65 dev multi-ext-eth master static
'

docker exec clab-evpn-standalone-multi-vtep-external vtysh -b
frr_ready="false"
for _ in $(seq 1 60); do
  summary="$(docker exec clab-evpn-standalone-multi-vtep-external vtysh -c 'show bgp summary json' 2>/dev/null || true)"
  if grep -q '"198.18.10.2"' <<<"$summary" && grep -q '"198.18.20.2"' <<<"$summary"; then
    frr_ready="true"
    break
  fi
  sleep 1
done
[[ "$frr_ready" == "true" ]] || {
  echo "FRR BGP neighbors were not configured on external node" >&2
  exit 1
}

docker exec clab-evpn-standalone-multi-vtep-external vtysh -c "configure terminal" \
  -c "router bgp 64512" \
  -c "address-family l2vpn evpn" \
  -c "no advertise-default-gw" \
  -c "no advertise-svi-ip" \
  -c "advertise ipv4 unicast" \
  -c "end"
standalone_verify_external_frr_type2_config clab-evpn-standalone-multi-vtep-external "$EVIDENCE" || \
  multi_vtep_fail "external FRR workload Type-2 advertisement scope verification failed"

read -r installation_uid node_uid_a node_uid_b service_uid_a service_uid_b < <(
  python3 -B - "$RUN_ID" <<'PY'
import hashlib
import uuid
import sys
seed = sys.argv[1]
ns = uuid.uuid5(uuid.NAMESPACE_URL, f"evpn-standalone-multi-vtep:{seed}")
print(
    str(uuid.uuid5(ns, "installation")),
    str(uuid.uuid5(ns, "node-a")),
    str(uuid.uuid5(ns, "node-b")),
    str(uuid.uuid5(ns, "service-a")),
    str(uuid.uuid5(ns, "service-b")),
)
PY
)

multi_vtep_prepare_node() {
  local container="$1"
  local suffix="$2"
  local local_vtep="$3"
  local peer_ip="$4"
  local node_uid="$5"
  local service_uid="$6"
  local local_chassis="$7"
  local endpoint_lsp="$8"
  local endpoint_uuid="$9"
  local endpoint_id="${10}"
  local endpoint_attachment="${11}"
  local endpoint_mac="${12}"
  local endpoint_ip="${13}"
  local include_survivor="${14}"
  local survivor_uuid="${15:-}"
  local nb_endpoint="${16}"
  local sb_endpoint="${17}"

  local runtime_root="/run/evpn-node-agent/multi-vtep-${suffix}"
  standalone_prepare_runtime_directories "$container" "$runtime_root" /run/gobgp

  docker exec -i "$container" python3 -B - \
    "$runtime_root" "$local_vtep" "$peer_ip" "$installation_uid" "$node_uid" \
    "$local_chassis" "$endpoint_lsp" "$endpoint_uuid" "$endpoint_id" \
    "$endpoint_attachment" "$endpoint_mac" "$endpoint_ip" "$include_survivor" "$survivor_uuid" <<'PY'
import json
import os
import sys

runtime_root = sys.argv[1]
local_vtep = sys.argv[2]
peer_ip = sys.argv[3]
installation_uid = sys.argv[4]
node_uid = sys.argv[5]
local_chassis = sys.argv[6]
endpoint_lsp = sys.argv[7]
endpoint_uuid = sys.argv[8]
endpoint_id = sys.argv[9]
endpoint_attachment = sys.argv[10]
endpoint_mac = sys.argv[11]
endpoint_ip = sys.argv[12]
include_survivor = sys.argv[13] == "true"
survivor_uuid = sys.argv[14]

os.makedirs(runtime_root, mode=0o700, exist_ok=True)

gobgp_config = f"""global:
  config:
    as: 64512
    router-id: {local_vtep}
    port: 179
    local-address-list:
      - {local_vtep}
neighbors:
  - config:
      neighbor-address: {peer_ip}
      peer-as: 64512
    afi-safis:
      - config:
          afi-safi-name: l2vpn-evpn
"""
open("/run/gobgp/gobgpd.yaml", "w").write(gobgp_config)
os.chmod("/run/gobgp/gobgpd.yaml", 0o600)

export = {
    "Enabled": True,
    "DryRun": False,
    "ProcessContinuity": True,
    "NodeName": f"evpn-standalone-multi-vtep-ovn-{('a' if local_vtep == '198.18.10.2' else 'b')}",
    "LocalChassis": local_chassis,
    "GRPCEndpoint": "unix:///run/gobgp/gobgp.sock",
    "ASN": 64512,
    "RouterID": local_vtep,
    "AttestationConfigPath": f"{runtime_root}/speaker.json",
    "Recovery": {
        "StateDirectory": f"{runtime_root}/export-receipts",
        "Domain": {"InstallationUID": installation_uid, "NodeUID": node_uid},
    },
    "Networks": [
        {
            "NetworkID": "multi-vtep-ext",
            "LogicalSwitch": "ls-multi-vtep",
            "Enabled": True,
            "ExporterSource": "framework",
            "VNI": 1000,
            "RouteDistinguisher": f"{local_vtep}:1000",
            "RouteTargets": ["64512:1000"],
            "LocalVTEP": local_vtep,
        }
    ],
}
imp = {
    "Enabled": True,
    "GRPCEndpoint": "unix:///run/gobgp/gobgp.sock",
    "ASN": 64512,
    "RouterID": local_vtep,
    "AttestationConfigPath": f"{runtime_root}/speaker.json",
    "Import": {
        "LocalVTEP": local_vtep,
        "Networks": [
            {
                "NetworkID": "multi-vtep-ext",
                "VNI": 1000,
                "ImportRouteTargets": ["64512:1000"],
                "AllowedVTEPs": ["198.18.10.4", "198.18.20.4"],
            }
        ],
    },
    "Netlink": {
        "Enabled": True,
        "ExclusiveWriter": True,
        "StateDirectory": f"{runtime_root}/import-receipts",
        "Recovery": {"Domain": {"InstallationUID": installation_uid, "NodeUID": node_uid}},
        "Networks": [
            {
                "NetworkID": "multi-vtep-ext",
                "LogicalSwitch": "ls-multi-vtep",
                "VNI": 1000,
                "BridgeDevice": "evpnbr1000",
                "VXLANDevice": "evpnvx1000",
            }
        ],
    },
}
runtime = {
    "enabled": True,
    "enableRemoteImport": True,
    "installationUID": installation_uid,
    "nodeUID": node_uid,
    "localChassis": local_chassis,
    "exporterConfigPath": f"{runtime_root}/export.json",
    "authorizationPolicyPath": f"{runtime_root}/policy.json",
    "authorizationFenceDirectory": f"{runtime_root}/authorization-fence",
}
policy = {
    "version": 1,
    "revision": 1,
    "installationUID": installation_uid,
    "nodeUID": node_uid,
    "localChassis": local_chassis,
    "endpoints": [
        {
            "networkID": "multi-vtep-ext",
            "endpointID": endpoint_id,
            "attachmentID": endpoint_attachment,
            "attachmentGeneration": 1,
            "logicalSwitchPort": endpoint_lsp,
            "logicalSwitchPortUUID": endpoint_uuid,
            "mac": endpoint_mac,
            "ip": endpoint_ip,
        }
    ],
}
if include_survivor:
    policy["endpoints"].append(
        {
            "networkID": "multi-vtep-ext",
            "endpointID": "multi-vtep-survivor-endpoint-a",
            "attachmentID": "multi-vtep-survivor-attachment-a",
            "attachmentGeneration": 1,
            "logicalSwitchPort": "multi-vtep-survivor-a",
            "logicalSwitchPortUUID": survivor_uuid,
            "mac": "02:00:00:fb:00:0b",
            "ip": "10.200.1.11",
        }
    )

for name, data in (
    ("export.json", export),
    ("import.json", imp),
    ("runtime.json", runtime),
    ("policy.json", policy),
):
    target = os.path.join(runtime_root, name)
    with open(target, "w") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(target, 0o600)
PY

  docker exec "$container" sh -ec '
    /opt/evpn-e2e/bin/gobgpd -f /run/gobgp/gobgpd.yaml \
      --api-hosts unix:///run/gobgp/gobgp.sock >/run/gobgp/gobgpd.log 2>&1 &
    echo "$!" >/run/gobgp/gobgpd.pid
  '

  local gobgp_ready="false"
  for _ in $(seq 1 90); do
    if docker exec "$container" /opt/evpn-e2e/bin/gobgp --target unix:///run/gobgp/gobgp.sock \
      neighbor "$peer_ip" -j 2>/dev/null | grep -q '"session_state":6'; then
      gobgp_ready="true"
      break
    fi
    sleep 1
  done
  [[ "$gobgp_ready" == "true" ]] || {
    echo "GoBGP session did not become established in $container" >&2
    exit 1
  }

  local gobgpd_hash
  gobgpd_hash="$(python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" <<'PY'
import json
import sys
print(json.load(open(sys.argv[1]))["gobgpd"]["sha256"])
PY
)"
  local gobgp_config_hash
  gobgp_config_hash="$(docker exec "$container" sha256sum /run/gobgp/gobgpd.yaml | awk '{print $1}')"
  local cgroup
  cgroup="$(docker exec "$container" sh -ec "cat /proc/\$(cat /run/gobgp/gobgpd.pid)/cgroup | tr -d '\n'")"
  cgroup="${cgroup#0::}"

  docker exec -i "$container" python3 -B - "$runtime_root" "$installation_uid" "$node_uid" \
    "$service_uid" "$gobgpd_hash" "$gobgp_config_hash" "$cgroup" "$local_vtep" <<'PY'
import json
import os
import sys
runtime_root = sys.argv[1]
template_path = "/opt/evpn-e2e/configs/speaker.json.template"
doc = json.load(open(template_path))
doc["standalone"]["installationUID"] = sys.argv[2]
doc["standalone"]["nodeUID"] = sys.argv[3]
doc["standalone"]["serviceUID"] = sys.argv[4]
doc["standalone"]["executableSHA256"] = sys.argv[5]
doc["standalone"]["goBGPConfigSHA256"] = sys.argv[6]
doc["standalone"]["cgroupPath"] = sys.argv[7]
doc["standalone"]["routerID"] = sys.argv[8]
target = f"{runtime_root}/speaker.json"
open(target, "w").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
os.chmod(target, 0o600)
PY

  standalone_verify_trusted_admin_files "$container" 0 0 /run \
    "${runtime_root}/speaker.json" \
    "${runtime_root}/runtime.json" \
    "${runtime_root}/export.json" \
    "${runtime_root}/import.json" \
    "${runtime_root}/policy.json" \
    /run/gobgp/gobgpd.yaml >/dev/null

  if [[ "$include_survivor" == "true" ]]; then
    standalone_apply_authorized_lsp_identity "$container" "${runtime_root}/policy.json" "$endpoint_lsp" multi-vtep-survivor-a "$nb_endpoint"
  else
    standalone_apply_authorized_lsp_identity "$container" "${runtime_root}/policy.json" "$endpoint_lsp" "$endpoint_lsp" "$nb_endpoint"
  fi

  docker exec "$container" sh -ec "
    /usr/local/bin/evpn_node_agent \
      --mode=real-ovn-ovs --network-backend=linux-veth \
      --ovn-nb-endpoint=${nb_endpoint} \
      --ovn-sb-endpoint=${sb_endpoint} \
      --ovsdb-endpoint=unix:/var/run/openvswitch/db.sock \
      --standalone-evpn-export-config=${runtime_root}/runtime.json \
      --evpn-export-status=${runtime_root}/export-status.json \
      --evpn-export-interval=2s --evpn-export-timeout=30s \
      --evpn-remote-config=${runtime_root}/import.json \
      --evpn-remote-status=${runtime_root}/import-status.json \
      --evpn-remote-interval=2s --evpn-remote-timeout=30s \
      >${runtime_root}/agent.log 2>&1 &
    echo \$! >${runtime_root}/agent.pid
  "
}

multi_vtep_prepare_node clab-evpn-standalone-multi-vtep-ovn-a a 198.18.10.2 198.18.10.4 \
  "$node_uid_a" "$service_uid_a" "$chassis_a_name" \
  multi-vtep-local-a "$port_uuid_a" multi-vtep-local-endpoint-a multi-vtep-local-attachment-a \
  02:00:00:fb:00:0a 10.200.1.10 true "$port_uuid_survivor_a" \
  unix:/var/run/ovn/ovnnb_db.sock unix:/var/run/ovn/ovnsb_db.sock

multi_vtep_prepare_node clab-evpn-standalone-multi-vtep-ovn-b b 198.18.20.2 198.18.20.4 \
  "$node_uid_b" "$service_uid_b" "$chassis_b_name" \
  multi-vtep-local-b "$port_uuid_b" multi-vtep-local-endpoint-b multi-vtep-local-attachment-b \
  02:00:00:fb:00:14 10.200.1.20 false "" \
  tcp:198.18.11.2:6641 tcp:198.18.11.2:6642

# The external EVPN VTEP is 198.18.10.4 on the external node; ovn-b reaches it via its
# directly connected external underlay neighbor.
docker exec clab-evpn-standalone-multi-vtep-ovn-b \
  ip route replace 198.18.10.4/32 via 198.18.20.4 dev eth1

multi_vtep_enforce_native_chassis_encap() {
  local container="$1"
  local chassis_name="$2"
  local native_encap_ip="$3"
  local local_vtep="$4"

  docker exec "$container" ovs-vsctl set Open_vSwitch . \
    external_ids:ovn-encap-type=geneve \
    external_ids:ovn-encap-ip="$native_encap_ip" \
    external_ids:ovn-evpn-local-ip="$local_vtep" \
    external_ids:ovn-evpn-vxlan-ports=4789

  local ovs_ready="false"
  for _ in $(seq 1 60); do
    if docker exec "$container" sh -ec "
      encap_type=\$(ovs-vsctl --if-exists get Open_vSwitch . external_ids:ovn-encap-type | tr -d '\"\\r\\n')
      encap_ip=\$(ovs-vsctl --if-exists get Open_vSwitch . external_ids:ovn-encap-ip | tr -d '\"\\r\\n')
      [ \"\$encap_type\" = geneve ] && [ \"\$encap_ip\" = \"$native_encap_ip\" ]
    " >/dev/null 2>&1; then
      ovs_ready="true"
      break
    fi
    sleep 1
  done
  [[ "$ovs_ready" == "true" ]] || {
    echo "OVS native encapsulation identity did not become ready in $container" >&2
    exit 1
  }

  local sb_ready="false"
  for _ in $(seq 1 60); do
    if docker exec clab-evpn-standalone-multi-vtep-ovn-a python3 -B - "$chassis_name" "$native_encap_ip" <<'PY' >/dev/null 2>&1
import json
import subprocess
import sys

chassis_name = sys.argv[1]
expected_ip = sys.argv[2]
raw = subprocess.check_output(
    ["ovn-sbctl", "--format=json", "--columns=encaps", "find", "Chassis", f"name={chassis_name}"],
    text=True,
)
rows = json.loads(raw).get("data") or []
if len(rows) != 1 or not isinstance(rows[0], list) or len(rows[0]) != 1:
    raise SystemExit(1)
encaps_field = rows[0][0]
encap_ids = []
if isinstance(encaps_field, list) and len(encaps_field) == 2 and encaps_field[0] == "set":
    for item in encaps_field[1]:
        if not (isinstance(item, list) and len(item) == 2 and item[0] == "uuid"):
            raise SystemExit(1)
        encap_ids.append(item[1])
elif isinstance(encaps_field, list) and len(encaps_field) == 2 and encaps_field[0] == "uuid":
    encap_ids.append(encaps_field[1])
else:
    raise SystemExit(1)

encap_rows = json.loads(
    subprocess.check_output(
        ["ovn-sbctl", "--format=json", "--columns=_uuid,type,ip", "list", "Encap"],
        text=True,
    )
).get("data") or []
by_uuid = {}
for row in encap_rows:
    if not (isinstance(row, list) and len(row) == 3):
        continue
    atom = row[0]
    if not (isinstance(atom, list) and len(atom) == 2 and atom[0] == "uuid"):
        continue
    by_uuid[atom[1]] = {"type": row[1], "ip": row[2]}

for encap_id in encap_ids:
    row = by_uuid.get(encap_id)
    if row and row.get("type") == "geneve" and row.get("ip") == expected_ip:
        raise SystemExit(0)
raise SystemExit(2)
PY
    then
      sb_ready="true"
      break
    fi
    sleep 1
  done
  [[ "$sb_ready" == "true" ]] || {
    echo "OVN SB native encapsulation identity did not become ready for chassis $chassis_name" >&2
    exit 1
  }
}

multi_vtep_enforce_native_chassis_encap clab-evpn-standalone-multi-vtep-ovn-a "$chassis_a_name" 198.18.11.2 198.18.10.2
multi_vtep_enforce_native_chassis_encap clab-evpn-standalone-multi-vtep-ovn-b "$chassis_b_name" 198.18.11.3 198.18.20.2

for item in \
  "clab-evpn-standalone-multi-vtep-ovn-a:/run/evpn-node-agent/multi-vtep-a/export-status.json" \
  "clab-evpn-standalone-multi-vtep-ovn-b:/run/evpn-node-agent/multi-vtep-b/export-status.json"; do
  container="${item%%:*}"
  file="${item#*:}"
  ready="false"
  for _ in $(seq 1 90); do
    if docker exec "$container" test -s "$file" >/dev/null 2>&1; then
      ready="true"
      break
    fi
    sleep 1
  done
  [[ "$ready" == "true" ]] || {
    echo "Node-Agent did not produce export status in $container" >&2
    exit 1
  }
done

python3 -B - "$EVIDENCE/standalone-multi-vtep-ownership.json" "$chassis_a_name" "$chassis_a_uuid" "$chassis_b_name" "$chassis_b_uuid" <<'PY'
import json
import os
import subprocess
import sys

path = sys.argv[1]
doc = json.load(open(path))
if subprocess.check_output(["docker", "info", "--format", "{{.ID}}"], text=True).strip() != doc["dockerDaemonIdentity"]:
    raise SystemExit("daemon changed")
doc["namespaces"] = {
    "clab-evpn-standalone-multi-vtep-ovn-a": ["multi-vtep-local-a", "multi-vtep-survivor-a"],
    "clab-evpn-standalone-multi-vtep-ovn-b": ["multi-vtep-local-b"],
    "clab-evpn-standalone-multi-vtep-external": ["multi-vtep-external"],
}
doc["chassisIdentities"] = {"speaker-a": {"systemID": sys.argv[2], "sbUUID": sys.argv[3]}, "speaker-b": {"systemID": sys.argv[4], "sbUUID": sys.argv[5]}}
doc["phase"] = "ready"
with open(path, "w") as handle:
    json.dump(doc, handle, indent=2, sort_keys=True)
    handle.write("\n")
os.chmod(path, 0o600)
PY

echo "Standalone Multi-VTEP topology deployed. Functional test requires separate owner authorization."
