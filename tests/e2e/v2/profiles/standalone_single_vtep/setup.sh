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
SINGLE_VTEP_SETUP_STAGE="preflight"
SINGLE_VTEP_FAILURE_CAPTURED="false"
SINGLE_VTEP_FAILURE_REASON=""
SINGLE_VTEP_FAILED_COMMAND="unknown"
SINGLE_VTEP_FAILED_LINE="0"
CANONICAL_ARTIFACT_MANIFEST=""
ARTIFACT_VERIFICATION_RECORD=""

single_vtep_set_stage() {
  SINGLE_VTEP_SETUP_STAGE="$1"
  python3 -B "$V2_ROOT/core/execution_events.py" "standalone-type2" "$1" "${run_identity:-}" || true
}

single_vtep_capture_failure_diagnostics() {
  local status="$1"
  local failed_command="$2"
  local failed_line="$3"
  local manifest_path="$ARTIFACTS"
  if [[ -n "$CANONICAL_ARTIFACT_MANIFEST" && -f "$CANONICAL_ARTIFACT_MANIFEST" ]]; then
    manifest_path="$CANONICAL_ARTIFACT_MANIFEST"
  fi
  [[ "$SINGLE_VTEP_FAILURE_CAPTURED" == "true" ]] && return 0
  SINGLE_VTEP_FAILURE_CAPTURED="true"
  [[ -n "$EVIDENCE" ]] || return 0
  python3 -B "$INFRA/startup_diagnostics.py" \
    --evidence "$EVIDENCE" \
    --ownership "$EVIDENCE/standalone-single-vtep-ownership.json" \
    --manifest "$manifest_path" \
    --failed-command "$failed_command" \
    --failed-status "$status" \
    --stage "${SINGLE_VTEP_SETUP_STAGE}:line-${failed_line}" >/dev/null 2>&1 || true
}

single_vtep_fail() {
  local reason="$1"
  local status="${2:-1}"
  SINGLE_VTEP_FAILURE_REASON="$reason"
  SINGLE_VTEP_FAILED_COMMAND="$reason"
  echo "$reason" >&2
  exit "$status"
}

single_vtep_on_error() {
  local status="$?"
  SINGLE_VTEP_FAILED_LINE="${BASH_LINENO[0]:-0}"
  SINGLE_VTEP_FAILED_COMMAND="${BASH_COMMAND:-unknown}"
  return "$status"
}

single_vtep_on_exit() {
  local status="$?"
  trap - EXIT ERR
  if (( status == 0 )); then
    exit 0
  fi
  set +e
  local failed_command="$SINGLE_VTEP_FAILED_COMMAND"
  if [[ -n "$SINGLE_VTEP_FAILURE_REASON" ]]; then
    failed_command="$SINGLE_VTEP_FAILURE_REASON"
  fi
  local failed_line="$SINGLE_VTEP_FAILED_LINE"
  single_vtep_capture_failure_diagnostics "$status" "$failed_command" "$failed_line"
  exit "$status"
}

usage() {
  cat <<'EOF'
Usage:
  setup.sh --authorization PRIVATE_AUTHORIZATION.json --evidence PRIVATE_EVIDENCE_DIR \
           --min-free-bytes OWNER_APPROVED_NUMBER --artifacts ARTIFACTS.json \
           --execution-boundary-baseline OWNER_APPROVED_BASELINE.json \
           --independent-guest-verification LIBVIRT_SSH_VERIFICATION.json

Mutation is fail-closed and is not VM-C. The external provisioner must
independently supply a dedicated host and one-use authorization receipt.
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
if [[ -L "$AUTHORIZATION" || ! -f "$AUTHORIZATION" ]]; then
  echo "authorization must be a private regular file, not a symlink" >&2
  exit 1
fi
if [[ "$(stat -c '%u:%a' "$AUTHORIZATION")" != "$(id -u):600" ]]; then
  echo "authorization must be owned by the executing user and mode 0600" >&2
  exit 1
fi
if [[ -L "$EVIDENCE" ]]; then
  echo "evidence path must not be a symlink" >&2
  exit 1
fi
mkdir -p -m 700 "$EVIDENCE"
if [[ "$(stat -c '%u:%a' "$EVIDENCE")" != "$(id -u):700" ]]; then
  echo "evidence directory must be owned by the executing user and mode 0700" >&2
  exit 1
fi
[[ "$MIN_FREE_BYTES" =~ ^[0-9]+$ ]] || {
  echo "--min-free-bytes must be an owner-approved decimal byte count" >&2
  exit 1
}
free_bytes="$(df -PB1 "$EVIDENCE" | awk 'NR==2 {print $4}')"
(( free_bytes >= MIN_FREE_BYTES )) || {
  echo "free bytes below owner-approved minimum: $free_bytes < $MIN_FREE_BYTES" >&2
  exit 1
}

single_vtep_set_stage "execution-boundary-verification"
python3 -B "$INFRA/execution_boundary_gate.py" verify \
  --authorization "$AUTHORIZATION" \
  --execution-boundary-baseline "$EXECUTION_BOUNDARY_BASELINE" \
  --independent-guest-verification "$INDEPENDENT_GUEST_VERIFICATION" \
  --scope standalone-type2 \
  --receipt "$EVIDENCE/execution-boundary-preflight.json" >/dev/null || {
  single_vtep_fail "execution boundary verification failed"
}

run_identity="$(python3 -B - "$V2_ROOT" "$AUTHORIZATION" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from infrastructure.context import load_authorization
doc=load_authorization(sys.argv[2])
import re
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}",doc["runID"]):
    raise SystemExit("invalid run identity")
print(doc["runID"])
PY
)"
EVIDENCE="$(realpath "$EVIDENCE")"
for marker in "standalone-single-vtep-ownership.json" "standalone-single-vtep-result.json" suite-evidence-v1.json; do
  [[ ! -e "$EVIDENCE/$marker" && ! -L "$EVIDENCE/$marker" ]] || { echo "evidence already used" >&2; exit 1; }
done
lease="$EVIDENCE/$run_identity.lease"
exec 9>"$lease"
chmod 600 "$lease"
flock -n 9 || {
  echo "exclusive run lease is already held" >&2
  exit 1
}
printf '%s\n' "$run_identity" >&9
trap 'single_vtep_on_error' ERR
trap 'single_vtep_on_exit' EXIT

missing_tools=""
for tool in containerlab docker; do
  command -v "$tool" >/dev/null || missing_tools="$missing_tools $tool"
done
if [[ -n "$missing_tools" ]]; then
  single_vtep_fail "missing required host tools:$missing_tools"
fi
# Successful inventory is required even when no conflicting resources exist.
containers="$(docker container ls -a --format '{{.Names}}')"
networks="$(docker network ls --format '{{.Name}}')"
if grep -Eq '^clab-evpn-standalone-single-vtep-' <<<"$containers" || grep -Fxq evpn-standalone-single-vtep-mgmt <<<"$networks"; then
  single_vtep_fail "conflicting Standalone Single-VTEP resources"
fi

python3 -B "$INFRA/standalone_network_guard.py" --subnet 172.30.245.0/24 || \
  single_vtep_fail "management subnet is not available"

single_vtep_set_stage "artifact-input-validation"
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
cli = sys.argv[3]
result = artifact_input_manifest.run_verifier(input_manifest, cli)
if result.returncode:
    raise SystemExit("artifact verification failed:\n"+result.stdout+result.stderr)
try:
    verification_record = json.loads(result.stdout)
except json.JSONDecodeError as error:
    raise SystemExit(f"artifact verification output is not valid JSON: {error}")
artifact_input_manifest.write_private_json_exclusive(sys.argv[5], verification_record)
PY

single_vtep_set_stage "guest-free-space-post-artifacts"
python3 -B "$INFRA/execution_boundary_gate.py" disk \
  --path "$EVIDENCE" \
  --min-bytes 85899345920 \
  --receipt "$EVIDENCE/guest-free-space-post-artifacts.json" >/dev/null || {
  single_vtep_fail "guest disk space verification failed after artifact preparation"
}

docker_daemon="$(docker info --format '{{.ID}}')" || {
  single_vtep_fail "Docker daemon identity inspection failed before provisioning"
}
python3 -B - "$EVIDENCE/standalone-single-vtep-ownership.json" "$run_identity" "$docker_daemon" "$AUTHORIZATION" <<'PY'
import json,sys
auth=json.load(open(sys.argv[4]))
if auth["dockerDaemonIdentity"]!=sys.argv[3]:
    raise SystemExit("daemon changed")
doc={"hostIdentity":auth["hostIdentity"],"bootIdentity":auth["bootIdentity"],"name":"evpn-standalone-single-vtep","scope":"standalone-type2","runID":sys.argv[2],
     "dockerDaemonIdentity":sys.argv[3],"containers":{},
     "networks":{},"namespaces":{},"phase":"reserved"}
open(sys.argv[1],"x").write(json.dumps(doc,indent=2,sort_keys=True)+"\n")
PY
chmod 600 "$EVIDENCE/standalone-single-vtep-ownership.json"

# Prepare topology with validated artifact identities and image verification
prep_topology="$EVIDENCE/topology-prepared.clab.yml"
topology_dir="$(dirname "$TOPOLOGY")"
single_vtep_set_stage "topology-preparation"
python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" "$TOPOLOGY" "$topology_dir" "$prep_topology" "$EVIDENCE" <<'PY'
import json, sys, os, hashlib
import yaml
from pathlib import Path

doc=json.load(open(sys.argv[1]))
topo_path=sys.argv[2]
topology_dir=sys.argv[3]
prep_topo_path=sys.argv[4]
evidence_dir=sys.argv[5]

with open(topo_path,"r") as f:
    topo=yaml.safe_load(f)

# B. Resolve relative bind paths against topology directory
for node_name, node_config in topo.get("topology",{}).get("nodes",{}).items():
    binds=node_config.get("binds",[])
    for i, bind in enumerate(binds):
        if isinstance(bind, str) and ":" in bind:
            parts=bind.split(":")
            if len(parts) not in (2,3):
                raise SystemExit(f"invalid bind: {bind}")
            abs_source=os.path.abspath(os.path.join(topology_dir,parts[0]))
            if not os.path.exists(abs_source):
                raise SystemExit(f"bind source not found: {abs_source}")
            binds[i]=":".join([abs_source,*parts[1:]])
    node_config["binds"]=binds

# Set OVN image from validated artifact manifest
if "ovn" in doc and "reference" in doc["ovn"]:
    ovn_ref=doc["ovn"]["reference"]
    ovn_node=topo["topology"]["nodes"].get("ovn",{})
    ovn_node["image"]=ovn_ref
    env=ovn_node.get("env",{})
    env["EVPN_OVN_IMAGE"]=ovn_ref
    ovn_node["env"]=env
    topo["topology"]["nodes"]["ovn"]=ovn_node

# Set FRR image from validated artifact manifest
if "frr" in doc and "reference" in doc["frr"]:
    frr_ref=doc["frr"]["reference"]
    external_node=topo["topology"]["nodes"].get("external",{})
    external_node["image"]=frr_ref
    topo["topology"]["nodes"]["external"]=external_node

# C. Add Node-Agent mount at the actual invocation path
if "nodeAgent" in doc and "path" in doc["nodeAgent"]:
    agent_path=str(Path(doc["nodeAgent"]["path"]).absolute())
    ovn_node=topo["topology"]["nodes"].get("ovn",{})
    binds=ovn_node.get("binds",[])
    agent_mount=f"{agent_path}:/usr/local/bin/evpn_node_agent:ro"
    if agent_mount not in binds:
        binds.append(agent_mount)
    ovn_node["binds"]=binds
    topo["topology"]["nodes"]["ovn"]=ovn_node

# C. Add gobgpd at the actual invocation path: /opt/evpn-e2e/bin/gobgpd
if "gobgpd" in doc and "path" in doc["gobgpd"]:
    gobgpd_path=str(Path(doc["gobgpd"]["path"]).absolute())
    ovn_node=topo["topology"]["nodes"].get("ovn",{})
    binds=ovn_node.get("binds",[])
    gobgpd_mount=f"{gobgpd_path}:/opt/evpn-e2e/bin/gobgpd:ro"
    if gobgpd_mount not in binds:
        binds.append(gobgpd_mount)
    ovn_node["binds"]=binds
    topo["topology"]["nodes"]["ovn"]=ovn_node

# C. Add gobgp CLI at the actual invocation path: /opt/evpn-e2e/bin/gobgp
if "gobgp" in doc and "path" in doc["gobgp"]:
    gobgp_path=str(Path(doc["gobgp"]["path"]).absolute())
    ovn_node=topo["topology"]["nodes"].get("ovn",{})
    binds=ovn_node.get("binds",[])
    gobgp_mount=f"{gobgp_path}:/opt/evpn-e2e/bin/gobgp:ro"
    if gobgp_mount not in binds:
        binds.append(gobgp_mount)
    ovn_node["binds"]=binds
    topo["topology"]["nodes"]["ovn"]=ovn_node

with open(prep_topo_path,"w") as f:
    yaml.dump(topo,f,default_flow_style=False)

# Record prepared topology identity in ownership receipt
topo_data=open(prep_topo_path,"rb").read()
topo_digest=hashlib.sha256(topo_data).hexdigest()
receipt_path=os.path.join(evidence_dir,"standalone-single-vtep-ownership.json")
if os.path.exists(receipt_path):
    receipt=json.load(open(receipt_path))
    receipt["preparedTopology"]={"filePath":prep_topo_path,"sha256":topo_digest,"phase":"prepared"}
    with open(receipt_path,"w") as f:
        json.dump(receipt,f,indent=2,sort_keys=True)
        f.write("\n")
    os.chmod(receipt_path,0o600)
PY

if [[ -n "$ARTIFACTS" ]]; then
  # D. Pre-deployment image verification
  python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" "$EVIDENCE/image-identities.json" <<'PY'
import json, subprocess, sys, re
doc=json.load(open(sys.argv[1]))

# Verify OVN image is locally available and matches manifest
ovn_ref=doc["ovn"]["reference"]
ovn_id=doc["ovn"]["id"]
r=subprocess.run(["docker","image","inspect","--format","{{.Id}}",ovn_ref],
                 text=True,capture_output=True)
if r.returncode:
    raise SystemExit(f"OVN image not found locally: {ovn_ref}")
if r.stdout.strip()!=ovn_id:
    raise SystemExit(f"OVN image identity mismatch: local={r.stdout.strip()} manifest={ovn_id}")

# Verify FRR image reference and local identity
frr_ref=doc["frr"]["reference"]
r=subprocess.run(["docker","image","inspect","--format","{{.Id}}",frr_ref],
                 text=True,capture_output=True)
if r.returncode:
    raise SystemExit(f"FRR image not found locally: {frr_ref}")
frr_id=r.stdout.strip()
if not re.fullmatch(r"sha256:[0-9a-f]{64}",frr_id):
    raise SystemExit("invalid FRR image ID")
with open(sys.argv[2],"x") as f:
    json.dump({"ovn":ovn_id,"frr":frr_id},f)
PY
fi

single_vtep_set_stage "attempt-budget-reservation"
python3 -B "$INFRA/attempt_budget.py" reserve \
  --authorization "$AUTHORIZATION" \
  --profile standalone-type2 \
  --run-id "$run_identity" \
  --workspace "$EVIDENCE" \
  --receipt "$EVIDENCE/attempt-reservation.json" >/dev/null || {
  single_vtep_fail "attempt budget reservation failed"
}

single_vtep_set_stage "pre-deploy-recheck-critical-inputs"
python3 -B "$INFRA/execution_boundary_gate.py" verify \
  --authorization "$AUTHORIZATION" \
  --execution-boundary-baseline "$EXECUTION_BOUNDARY_BASELINE" \
  --independent-guest-verification "$INDEPENDENT_GUEST_VERIFICATION" \
  --scope standalone-type2 \
  --receipt "$EVIDENCE/execution-boundary-predeploy.json" >/dev/null || {
  single_vtep_fail "execution boundary recheck failed before deployment"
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
if [[ -e "$consumed" ]]; then
  single_vtep_fail "authorization has already been consumed"
fi
mv -n "$AUTHORIZATION" "$consumed"
if [[ -e "$AUTHORIZATION" ]]; then
  single_vtep_fail "atomic authorization consumption failed"
fi
if [[ "$(docker info --format '{{.ID}}')" != "$docker_daemon" ]]; then
  single_vtep_fail "Docker daemon identity changed before deployment"
fi
single_vtep_set_stage "containerlab-deploy"
containerlab deploy --topo "$prep_topology" --name evpn-standalone-single-vtep
# Record exact identities before any readiness checks.
python3 -B - "$EVIDENCE/standalone-single-vtep-ownership.json" <<'PY'
import json, os, re, subprocess, sys
path=sys.argv[1]
doc=json.load(open(path))
for kind, field, names in (("container","containers",("clab-evpn-standalone-single-vtep-ovn","clab-evpn-standalone-single-vtep-external")),("network","networks",("evpn-standalone-single-vtep-mgmt",))):
    for name in names:
        value=subprocess.check_output(["docker",kind,"inspect","--format","{{.Id}}",name],text=True).strip()
        if not re.fullmatch(r"[0-9a-f]{64}",value):
            raise SystemExit("invalid resource ID: "+name)
        doc[field][name]=value
        with open(path+".tmp","w") as f:
            json.dump(doc,f,indent=2)
        os.replace(path+".tmp",path)
PY

wait_container() {
  local container="$1"
  for _ in $(seq 1 60); do
    docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null | grep -qx running && return 0
    sleep 1
  done
  single_vtep_fail "Containerlab node did not become running: $container"
}
wait_container clab-evpn-standalone-single-vtep-ovn
wait_container clab-evpn-standalone-single-vtep-external

if [[ -n "$ARTIFACTS" ]]; then
  python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" "$EVIDENCE/image-identities.json" <<'PY'
import json, subprocess, sys
doc=json.load(open(sys.argv[1]))
observed={}
for name,container in (
    ("ovn","clab-evpn-standalone-single-vtep-ovn"),
    ("frr","clab-evpn-standalone-single-vtep-external")):
    r=subprocess.run(["docker","inspect","--format","{{.Image}}",container],
                     text=True,capture_output=True)
    if r.returncode:
        raise SystemExit("runtime image identity inspection failed: "+container)
    observed[name]=r.stdout.strip()
expected_ovn=doc["ovn"]["id"]
if observed["ovn"]!=expected_ovn:
    raise SystemExit(f"OVN runtime image mismatch: observed={observed['ovn']} expected={expected_ovn}")
expected=json.load(open(sys.argv[2]))
if observed != expected:
    raise SystemExit("runtime image identity mismatch")
for key,path in (("nodeAgent","/usr/local/bin/evpn_node_agent"),("gobgpd","/opt/evpn-e2e/bin/gobgpd"),("gobgp","/opt/evpn-e2e/bin/gobgp")):
    digest=subprocess.check_output(["docker","exec","clab-evpn-standalone-single-vtep-ovn","sha256sum",path],text=True).split()[0]
    if digest!=doc[key]["sha256"]:
        raise SystemExit("mounted executable mismatch: "+key)
PY
fi

standalone_prepare_existing_controller clab-evpn-standalone-single-vtep-ovn 198.18.10.2 4789

docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl --may-exist ls-add ls-single-vtep
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl set Logical_Switch ls-single-vtep \
  other_config:dynamic-routing-vni=1000 \
  other_config:dynamic-routing-bridge-ifname=evpnbr1000 \
  other_config:dynamic-routing-vxlan-ifname=evpnvx1000
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl --may-exist lsp-add ls-single-vtep single-vtep-local
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl lsp-set-addresses single-vtep-local \
  "02:00:00:fa:00:0a 10.100.1.10"
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl lsp-set-port-security single-vtep-local \
  "02:00:00:fa:00:0a 10.100.1.10"
port_uuid="$(docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl --bare --columns=_uuid \
  find Logical_Switch_Port name=single-vtep-local)"
[[ "$port_uuid" =~ ^[0-9a-f-]{36}$ ]] || {
  single_vtep_fail "unable to obtain exact OVN logical-port UUID"
}
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl --may-exist lsp-add ls-single-vtep single-vtep-survivor
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl lsp-set-addresses single-vtep-survivor \
  "02:00:00:fa:00:0b 10.100.1.11"
docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl lsp-set-port-security single-vtep-survivor \
  "02:00:00:fa:00:0b 10.100.1.11"
survivor_port_uuid="$(docker exec clab-evpn-standalone-single-vtep-ovn ovn-nbctl --bare --columns=_uuid \
  find Logical_Switch_Port name=single-vtep-survivor)"
[[ "$survivor_port_uuid" =~ ^[0-9a-f-]{36}$ ]] || {
  single_vtep_fail "unable to obtain exact survivor OVN logical-port UUID"
}

# E. Create and configure local endpoint interfaces BEFORE Port_Binding check
docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  ip addr replace 198.18.10.2/24 dev eth1
  ip link set eth1 up
'
docker exec -i clab-evpn-standalone-single-vtep-ovn sh -s -- single-vtep-local single-loc-eth single-loc-if \
  < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  ip -n single-vtep-local link set lo up
  ip -n single-vtep-local link set single-loc-if address 02:00:00:fa:00:0a
  ip -n single-vtep-local addr replace 10.100.1.10/24 dev single-loc-if
  ip -n single-vtep-local link set single-loc-if up
  ovs-vsctl --may-exist add-port br-int single-loc-eth -- \
    set interface single-loc-eth type=system external_ids:iface-id=single-vtep-local
  ip link set single-loc-eth up
'
docker exec -i clab-evpn-standalone-single-vtep-ovn sh -s -- single-vtep-survivor single-surv-eth single-surv-if \
  < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  ip -n single-vtep-survivor link set lo up
  ip -n single-vtep-survivor link set single-surv-if address 02:00:00:fa:00:0b
  ip -n single-vtep-survivor addr replace 10.100.1.11/24 dev single-surv-if
  ip -n single-vtep-survivor link set single-surv-if up
  ovs-vsctl --may-exist add-port br-int single-surv-eth -- \
    set interface single-surv-eth type=system external_ids:iface-id=single-vtep-survivor
  ip link set single-surv-eth up
'

# E. Wait for Port_Binding readiness AFTER interfaces are attached with iface-id
expected_chassis="$SINGLE_VTEP_LOCAL_CHASSIS_UUID"
[[ "$expected_chassis" =~ ^[0-9a-f-]{36}$ ]] || single_vtep_fail "invalid local chassis UUID from readiness helper"
binding_ready=false
for _ in $(seq 1 60); do
  for lsp in single-vtep-local single-vtep-survivor; do
    binding="$(docker exec clab-evpn-standalone-single-vtep-ovn ovn-sbctl --bare --columns=chassis \
      find Port_Binding logical_port="$lsp" 2>/dev/null)"
    # E. Exact chassis verification, not just nonempty check
    if [[ "$binding" != "$expected_chassis" ]]; then
      binding_ready=false
      break
    fi
    binding_ready=true
  done
  [[ "$binding_ready" == true ]] && break
  sleep 1
done
[[ "$binding_ready" == true ]] || {
  single_vtep_fail "OVN logical-port binding to expected chassis did not become ready"
}

# Required external fabric state integration configuration.
# The standalone importer owns FDB/neighbor reconciliation on Linux netdevices.
underlay_addr_json="$(docker exec clab-evpn-standalone-single-vtep-ovn ip -j addr show dev eth1 2>&1)" || {
  single_vtep_fail "failed to inspect OVN underlay interface eth1: $underlay_addr_json"
}
UNDERLAY_ADDR_JSON="$underlay_addr_json" python3 -B - <<'PY'
import json
import os

try:
    rows = json.loads(os.environ["UNDERLAY_ADDR_JSON"])
except json.JSONDecodeError as error:
    raise SystemExit(f"underlay interface inspection is not valid JSON: {error}")
if not isinstance(rows, list) or len(rows) != 1:
    raise SystemExit("underlay interface eth1 observation is malformed")
addr_info = rows[0].get("addr_info") or []
if not any(
    isinstance(item, dict)
    and item.get("family") == "inet"
    and item.get("local") == "198.18.10.2"
    for item in addr_info
):
    raise SystemExit("required OVN underlay local VTEP 198.18.10.2 is missing before state VXLAN creation")
PY

docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  ip link add evpnbr1000 type bridge
  ip link set evpnbr1000 up
  ip link add evpnvx1000 type vxlan id 1000 \
    local 198.18.10.2 dstport 60100 nolearning
  ip link set evpnvx1000 master evpnbr1000
  ip link set evpnvx1000 up
'
docker exec -i clab-evpn-standalone-single-vtep-ovn python3 -B - <<'PY'
import json
import subprocess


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
if data.get("local") != "198.18.10.2":
    raise SystemExit("evpnvx1000 local VTEP is not 198.18.10.2")
if int(data.get("port", -1)) != 60100:
    raise SystemExit("evpnvx1000 destination UDP port is not 60100")
remote = data.get("remote")
if remote not in (None, "", "0.0.0.0", "::", "any"):
    raise SystemExit("evpnvx1000 must not have a static remote VTEP")
PY

standalone_wait_for_native_tunnel_ready clab-evpn-standalone-single-vtep-ovn evpnvx1000 45 1 || \
  single_vtep_fail "native EVPN OVS tunnel readiness failed"

docker exec clab-evpn-standalone-single-vtep-external sh -ec '
  ip addr replace 198.18.10.4/24 dev eth1
  ip link set eth1 up
  ip link add vxlan1000 type vxlan id 1000 dstport 4789 local 198.18.10.4 remote 198.18.10.2
  ip link add br1000 type bridge
  ip link set vxlan1000 master br1000
  ip link set vxlan1000 up
  ip link set br1000 up
'
docker exec -i clab-evpn-standalone-single-vtep-external sh -s -- single-vtep-external single-ext-eth single-ext-if \
  < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-single-vtep-external sh -ec '
  ip -n single-vtep-external link set lo up
  ip -n single-vtep-external link set single-ext-if address 02:00:00:fa:00:65
  ip -n single-vtep-external addr replace 10.100.1.101/24 dev single-ext-if
  ip -n single-vtep-external link set single-ext-if up
  ip link set single-ext-eth master br1000
  ip link set single-ext-eth up
'
docker exec -i clab-evpn-standalone-single-vtep-external sh -s -- single-vtep-survivor single-surv-eth single-surv-if \
  < "$INFRA/endpoint_netns.sh"
docker exec clab-evpn-standalone-single-vtep-external sh -ec '
  ip -n single-vtep-survivor link set lo up
  ip -n single-vtep-survivor link set single-surv-if address 02:00:00:fa:00:66
  ip -n single-vtep-survivor addr replace 10.100.1.102/24 dev single-surv-if
  ip -n single-vtep-survivor link set single-surv-if up
  ip link set single-surv-eth master br1000
  ip link set single-surv-eth up
'

docker exec clab-evpn-standalone-single-vtep-external sh -ec '
  mkdir -p /etc/frr
  cp /etc/frr/frr.conf /etc/frr/frr.conf 2>/dev/null || true
  /usr/lib/frr/frrinit.sh start || true
'
docker exec clab-evpn-standalone-single-vtep-external vtysh -c "configure terminal" \
  -c "router bgp 64512" -c "bgp router-id 198.18.10.4" \
  -c "neighbor 198.18.10.2 remote-as 64512" \
  -c "address-family l2vpn evpn" \
  -c "neighbor 198.18.10.2 activate" -c "advertise-all-vni" \
  -c "no advertise-default-gw" -c "no advertise-svi-ip" \
  -c "vni 1000" -c "rd 64512:1000" \
  -c "route-target import 64512:1000" -c "route-target export 64512:1000" \
  -c "exit-vni" -c "end"
standalone_verify_external_frr_type2_config clab-evpn-standalone-single-vtep-external "$EVIDENCE" || \
  single_vtep_fail "external FRR workload Type-2 advertisement scope verification failed"
docker exec clab-evpn-standalone-single-vtep-external bridge fdb append \
  00:00:00:00:00:00 dev vxlan1000 dst 198.18.10.2 self permanent

single_vtep_set_stage "runtime-directory-preparation"
standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn /run/evpn-node-agent/single-vtep /run/gobgp
docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  cp /opt/evpn-e2e/configs/gobgpd.yaml /run/gobgp/gobgpd.yaml
  chmod 600 /run/gobgp/gobgpd.yaml
  cp /opt/evpn-e2e/configs/export.json /run/evpn-node-agent/single-vtep/export.json
  cp /opt/evpn-e2e/configs/import.json /run/evpn-node-agent/single-vtep/import.json
  cp /opt/evpn-e2e/configs/runtime.json /run/evpn-node-agent/single-vtep/runtime.json
  cp /opt/evpn-e2e/configs/policy.json /run/evpn-node-agent/single-vtep/policy.json
  sed -i "s/SINGLE_VTEP_PORT_UUID/'"$port_uuid"'/" /run/evpn-node-agent/single-vtep/policy.json
  sed -i "s/SINGLE_VTEP_SURVIVOR_PORT_UUID/'"$survivor_port_uuid"'/" /run/evpn-node-agent/single-vtep/policy.json
  chmod 600 /run/evpn-node-agent/single-vtep/*.json
  printf '%s' '"$port_uuid"' >/run/evpn-node-agent/single-vtep/port.uuid
  printf '%s' '"$survivor_port_uuid"' >/run/evpn-node-agent/single-vtep/survivor.port.uuid
  chmod 600 /run/evpn-node-agent/single-vtep/*.uuid
  /opt/evpn-e2e/bin/gobgpd -f /run/gobgp/gobgpd.yaml \
    --api-hosts unix:///run/gobgp/gobgp.sock >/run/gobgp/gobgpd.log 2>&1 &
  pid=$!
  echo "$pid" >/run/gobgp/gobgpd.pid
  start_time="$(awk "{print \$22}" "/proc/$pid/stat")"
  printf "{\"pid\":%s,\"pidStartTime\":\"%s\"}\n" "$pid" "$start_time" \
    >/run/gobgp/gobgpd.launch.identity.json
  chmod 600 /run/gobgp/gobgpd.launch.identity.json
'

single_vtep_set_stage "lsp-authorization-identity"
standalone_apply_authorized_lsp_identity clab-evpn-standalone-single-vtep-ovn /run/evpn-node-agent/single-vtep/policy.json \
  single-vtep-local single-vtep-survivor

standalone_update_chassis_fields clab-evpn-standalone-single-vtep-ovn "$SINGLE_VTEP_LOCAL_CHASSIS"

single_vtep_set_stage "gobgpd-process-observation"
gobgpd_observation="$(
  python3 -B "$INFRA/process_observer.py" \
    --container clab-evpn-standalone-single-vtep-ovn \
    --pid-file /run/gobgp/gobgpd.pid \
    --launch-identity-file /run/gobgp/gobgpd.launch.identity.json \
    --expected-executable /opt/evpn-e2e/bin/gobgpd \
    --expected-sha256 "$(python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" <<'PY'
import json, sys
print(json.load(open(sys.argv[1]))["gobgpd"]["sha256"])
PY
)" \
    --label gobgpd
)" || {
  printf '%s\n' "$gobgpd_observation" >"$EVIDENCE/gobgpd-process-observation.json"
  chmod 600 "$EVIDENCE/gobgpd-process-observation.json"
  single_vtep_fail "gobgpd process observation failed: $gobgpd_observation"
}
printf '%s\n' "$gobgpd_observation" >"$EVIDENCE/gobgpd-process-observation.json"
chmod 600 "$EVIDENCE/gobgpd-process-observation.json"
gobgpd_pid="$(OBS="$gobgpd_observation" python3 -B - <<'PY'
import json
import os
print(json.loads(os.environ["OBS"])["pid"])
PY
)"
gobgpd_hash="$(OBS="$gobgpd_observation" python3 -B - <<'PY'
import json
import os
print(json.loads(os.environ["OBS"])["sha256"])
PY
)"
gobgp_config_hash="$(docker exec clab-evpn-standalone-single-vtep-ovn sha256sum /run/gobgp/gobgpd.yaml | awk '{print $1}')"

gobgp_peer_ready=false
gobgp_last_observation=""
for _ in $(seq 1 90); do
  if ! docker exec clab-evpn-standalone-single-vtep-ovn test -S /run/gobgp/gobgp.sock >/dev/null 2>&1; then
    gobgp_last_observation="GoBGP API socket is not ready"
    sleep 1
    continue
  fi
  gobgp_neighbor_json="$(
    docker exec clab-evpn-standalone-single-vtep-ovn /opt/evpn-e2e/bin/gobgp \
      --target unix:///run/gobgp/gobgp.sock neighbor 198.18.10.4 -j 2>&1
  )" || {
    gobgp_last_observation="GoBGP neighbor observation failed: $gobgp_neighbor_json"
    sleep 1
    continue
  }
  if gobgp_last_observation="$(
    SINGLE_VTEP_GOBGP_NEIGHBOR_JSON="$gobgp_neighbor_json" python3 -B - "$V2_ROOT" 2>&1 <<'PY'
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
from infrastructure import standalone_runtime as lab

state = lab.parse_gobgp_neighbor_state(
    os.environ.get("SINGLE_VTEP_GOBGP_NEIGHBOR_JSON", ""),
    "198.18.10.4",
)
print(json.dumps(state, sort_keys=True))
PY
  )"; then
    gobgp_peer_ready=true
    printf '%s\n' "$gobgp_neighbor_json" >"$EVIDENCE/gobgp-neighbor-ready.json"
    chmod 600 "$EVIDENCE/gobgp-neighbor-ready.json"
    docker exec clab-evpn-standalone-single-vtep-ovn /opt/evpn-e2e/bin/gobgp \
      --target unix:///run/gobgp/gobgp.sock global -j \
      >"$EVIDENCE/gobgp-global-ready.json"
    chmod 600 "$EVIDENCE/gobgp-global-ready.json"
    break
  fi
  sleep 1
done
[[ "$gobgp_peer_ready" == true ]] || {
  if [[ -n "$gobgp_last_observation" ]]; then
    single_vtep_fail "GoBGP speaker/FRR session did not become Established: $gobgp_last_observation"
  fi
  single_vtep_fail "GoBGP speaker/FRR session did not become Established"
}

docker exec clab-evpn-standalone-single-vtep-ovn sh -ec 'cat /proc/'"$gobgpd_pid"'/cgroup | tr -d "\n"' \
  >"$EVIDENCE/gobgp-cgroup.txt"
cgroup="$(cat "$EVIDENCE/gobgp-cgroup.txt")"
cgroup="${cgroup#0::}"
python3 -B - "$INFRA/standalone_configs/speaker.json.template" \
  "$gobgpd_hash" "$gobgp_config_hash" "$cgroup" \
  >"$EVIDENCE/speaker.json" <<'PY'
import json, sys
template=json.load(open(sys.argv[1]))
template["standalone"]["executableSHA256"]=sys.argv[2]
template["standalone"]["goBGPConfigSHA256"]=sys.argv[3]
template["standalone"]["cgroupPath"]=sys.argv[4]
print(json.dumps(template, indent=2, sort_keys=True))
PY
chmod 600 "$EVIDENCE/speaker.json"

single_vtep_set_stage "trusted-admin-speaker-provisioning"
speaker_provisioning_metadata="$(
  standalone_provision_trusted_admin_file \
    clab-evpn-standalone-single-vtep-ovn \
    "$EVIDENCE/speaker.json" \
    /run/evpn-node-agent/single-vtep/speaker.json \
    0 0 /run
)" || {
  single_vtep_fail "trusted speaker attestation provisioning failed"
}
printf '%s\n' "$speaker_provisioning_metadata" >"$EVIDENCE/speaker-provisioning-metadata.json"
chmod 600 "$EVIDENCE/speaker-provisioning-metadata.json"

single_vtep_set_stage "trusted-admin-prestart-validation"
trusted_admin_prestart_metadata="$(
  standalone_verify_trusted_admin_files clab-evpn-standalone-single-vtep-ovn 0 0 /run \
    /run/evpn-node-agent/single-vtep/speaker.json \
    /run/evpn-node-agent/single-vtep/runtime.json \
    /run/evpn-node-agent/single-vtep/export.json \
    /run/evpn-node-agent/single-vtep/import.json \
    /run/evpn-node-agent/single-vtep/policy.json \
    /run/gobgp/gobgpd.yaml
)" || {
  single_vtep_fail "trusted administrative pre-start metadata validation failed"
}
printf '%s\n' "$trusted_admin_prestart_metadata" >"$EVIDENCE/trusted-admin-prestart-metadata.json"
chmod 600 "$EVIDENCE/trusted-admin-prestart-metadata.json"

docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  for _ in $(seq 1 30); do
    test -S /run/openvswitch/db.sock && exit 0
    sleep 1
  done
  exit 1
'
# H. Fail-closed FDB observation: distinguish command failure from successful empty observation
pre_fdb_result=$(docker exec clab-evpn-standalone-single-vtep-ovn bridge -j fdb show 2>&1)
pre_fdb_exit=$?
if [[ $pre_fdb_exit -ne 0 ]]; then
  single_vtep_fail "FDB observation failed: $pre_fdb_result"
fi
python3 -B - "$EVIDENCE/pre-advertisement-state.json" "$pre_fdb_result" <<'PY'
import json, sys
# H. Command succeeded; parse result
try:
    fdb=json.loads(sys.argv[2])
except json.JSONDecodeError as e:
    raise SystemExit(f"unable to parse FDB JSON: {e}")
if not isinstance(fdb,list):
    raise SystemExit("FDB observation is not a list")
if any(row.get("mac")=="02:00:00:fa:00:65" for row in fdb):
    raise SystemExit("remote MAC pre-created before EVPN advertisement")
open(sys.argv[1],"w").write(json.dumps({"remoteMAC":"02:00:00:fa:00:65","fdb":fdb,
                                         "status":"absent-before-product-reconciliation"},indent=2)+"\n")
PY
docker exec clab-evpn-standalone-single-vtep-ovn sh -ec 'test -e /proc/1/ns/net'

docker exec clab-evpn-standalone-single-vtep-ovn sh -ec '
  /usr/local/bin/evpn_node_agent \
    --mode=real-ovn-ovs --network-backend=linux-veth \
    --ovn-nb-endpoint=unix:/var/run/ovn/ovnnb_db.sock \
    --ovn-sb-endpoint=unix:/var/run/ovn/ovnsb_db.sock \
    --ovsdb-endpoint=unix:/var/run/openvswitch/db.sock \
    --standalone-evpn-export-config=/run/evpn-node-agent/single-vtep/runtime.json \
    --evpn-export-status=/run/evpn-node-agent/single-vtep/export-status.json \
    --evpn-export-interval=1s --evpn-export-timeout=3s \
    --evpn-remote-config=/run/evpn-node-agent/single-vtep/import.json \
    --evpn-remote-status=/run/evpn-node-agent/single-vtep/import-status.json \
    --evpn-remote-interval=1s --evpn-remote-timeout=3s \
    >/run/evpn-node-agent/single-vtep/agent.log 2>&1 &
  pid=$!
  echo "$pid" >/run/evpn-node-agent/single-vtep/agent.pid
  start_time="$(awk "{print \$22}" "/proc/$pid/stat")"
  printf "{\"pid\":%s,\"pidStartTime\":\"%s\"}\n" "$pid" "$start_time" \
    >/run/evpn-node-agent/single-vtep/agent.launch.identity.json
  chmod 600 /run/evpn-node-agent/single-vtep/agent.launch.identity.json
'

single_vtep_set_stage "node-agent-process-observation"
node_agent_observation="$(
  python3 -B "$INFRA/process_observer.py" \
    --container clab-evpn-standalone-single-vtep-ovn \
    --pid-file /run/evpn-node-agent/single-vtep/agent.pid \
    --launch-identity-file /run/evpn-node-agent/single-vtep/agent.launch.identity.json \
    --expected-executable /usr/local/bin/evpn_node_agent \
    --expected-sha256 "$(python3 -B - "$CANONICAL_ARTIFACT_MANIFEST" <<'PY'
import json, sys
print(json.load(open(sys.argv[1]))["nodeAgent"]["sha256"])
PY
)" \
    --label node-agent
)" || {
  printf '%s\n' "$node_agent_observation" >"$EVIDENCE/node-agent-process-observation.json"
  chmod 600 "$EVIDENCE/node-agent-process-observation.json"
  single_vtep_fail "Node-Agent process observation failed: $node_agent_observation"
}
printf '%s\n' "$node_agent_observation" >"$EVIDENCE/node-agent-process-observation.json"
chmod 600 "$EVIDENCE/node-agent-process-observation.json"

python3 -B - "$EVIDENCE/standalone-single-vtep-ownership.json" "$SINGLE_VTEP_LOCAL_CHASSIS" "$SINGLE_VTEP_LOCAL_CHASSIS_UUID" <<'PY'
import json
import os
import subprocess
import sys

path = sys.argv[1]
doc = json.load(open(path))
if subprocess.check_output(["docker", "info", "--format", "{{.ID}}"], text=True).strip() != doc["dockerDaemonIdentity"]:
    raise SystemExit("daemon changed")
doc["namespaces"] = {
    "clab-evpn-standalone-single-vtep-ovn": ["single-vtep-local", "single-vtep-survivor"],
    "clab-evpn-standalone-single-vtep-external": ["single-vtep-external", "single-vtep-survivor"],
}
doc["chassisIdentities"] = {"speaker": {"systemID": sys.argv[2], "sbUUID": sys.argv[3]}}
doc["phase"] = "ready"
with open(path + ".tmp", "w") as handle:
    json.dump(doc, handle, indent=2, sort_keys=True)
os.replace(path + ".tmp", path)
PY
trap - ERR EXIT
echo "Standalone Single-VTEP topology deployed. Functional test requires separate owner authorization."
