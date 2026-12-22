#!/usr/bin/env bash
set -Eeuo pipefail

# Read back the owned fixture's actual FRR configuration. D36 rejects
# unsupported gateway/SVI Type-2 semantics; do not activate the test's
# Node Agents if the fixture still enables those advertisements.
standalone_verify_external_frr_type2_config() {
  local container="$1"
  local evidence="$2"
  local config="$evidence/frr-running-config.txt"
  if [[ -e "$config" || -L "$config" ]]; then
    echo "unexpected existing FRR running-config evidence: $config" >&2
    return 1
  fi
  if ! (set -o noclobber; docker exec "$container" vtysh -c "show running-config" >"$config"); then
    echo "cannot read external FRR running configuration" >&2
    return 1
  fi
  if ! awk '
    $1 == "advertise-all-vni" { workload = 1 }
    $1 == "advertise-default-gw" || $1 == "advertise-svi-ip" {
      unsupported = 1
      print "out-of-scope external FRR advertisement: " $0 > "/dev/stderr"
    }
    END { if (!workload || unsupported) exit 1 }
  ' "$config"; then
    echo "external FRR workload Type-2 advertisement scope is invalid (D36)" >&2
    return 1
  fi
  echo "EXTERNAL_FRR_WORKLOAD_TYPE2_SCOPE_VERIFIED: $container"
}

standalone_prepare_runtime_directories() {
  local container="$1"
  local lab_root="${2:-/run/evpn-node-agent/single-vtep}"
  local gobgp_root="${3:-/run/gobgp}"
  local authorization_dir="${lab_root}/authorization-fence"
  local export_dir="${lab_root}/export-receipts"
  local import_parent="${lab_root}/import-receipts"
  local import_journal="${import_parent}/receipts-v1"

  docker exec "$container" sh -ec '
    set -eu
    lab_root="$1"
    gobgp_root="$2"
    authorization_dir="$3"
    export_dir="$4"
    import_parent="$5"
    import_journal="$6"
    python3 -B - "$gobgp_root" "$lab_root" "$import_parent" \
      "$authorization_dir" "$export_dir" "$import_journal" <<'"'"'PY'"'"'
import os
from pathlib import Path
import stat
import sys

targets = [os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])]
forbidden = [os.path.abspath(sys.argv[4]), os.path.abspath(sys.argv[5]), os.path.abspath(sys.argv[6])]


def _components(path: str) -> list[Path]:
    parts = Path(path).parts
    if not parts:
        return []
    current = Path(parts[0])
    values = [current]
    for part in parts[1:]:
        current /= part
        values.append(current)
    return values


def _validate_dir_component(path: Path) -> None:
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise SystemExit(f"unsafe symlinked runtime path component: {path}")
    if not stat.S_ISDIR(st.st_mode):
        raise SystemExit(f"runtime path component is not a directory: {path}")


def _validate_existing_chain(path: str) -> None:
    for component in _components(path):
        if os.path.lexists(component):
            _validate_dir_component(component)


for path in forbidden:
    if os.path.lexists(path):
        raise SystemExit(f"unexpected existing runtime journal path: {path}")

for path in [*targets, *forbidden]:
    _validate_existing_chain(path)

for target in targets:
    for component in _components(target):
        if os.path.lexists(component):
            _validate_dir_component(component)
            continue
        parent = component.parent
        if not os.path.lexists(parent):
            raise SystemExit(f"runtime parent component is absent: {parent}")
        _validate_dir_component(parent)
        os.mkdir(component, 0o700)

for path in targets:
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise SystemExit(f"required runtime parent is not a directory: {path}")
    if st.st_uid != os.geteuid():
        raise SystemExit(f"required runtime parent is not owned by runtime user: {path}")
    if stat.S_IMODE(st.st_mode) != 0o700:
        raise SystemExit(f"required runtime parent mode is not 0700: {path}")
PY
  ' sh "$lab_root" "$gobgp_root" "$authorization_dir" "$export_dir" "$import_parent" "$import_journal"
}

standalone_apply_authorized_lsp_identity() {
  local container="$1"
  local policy_path="${2:-/run/evpn-node-agent/single-vtep/policy.json}"
  local local_lsp="${3:-single-vtep-local}"
  local survivor_lsp="${4:-single-vtep-survivor}"
  local nb_db="${5:-}"

  docker exec -i "$container" python3 -B - "$policy_path" "$local_lsp" "$survivor_lsp" "$nb_db" <<'PY'
import json
import re
import subprocess
import sys

policy_path = sys.argv[1]
targets = sys.argv[2:4]
nb_db = sys.argv[4]

def nbctl(*args, capture_output=False):
    command = ["ovn-nbctl"]
    if nb_db:
        command.append(f"--db={nb_db}")
    command.extend(args)
    if capture_output:
        return subprocess.check_output(command, text=True)
    subprocess.run(command, check=True)

policy = json.load(open(policy_path))
records = policy.get("endpoints")
if not isinstance(records, list):
    raise SystemExit("authorized endpoint policy has no endpoint list")

by_port = {}
for record in records:
    if not isinstance(record, dict):
        raise SystemExit("authorized endpoint policy record is malformed")
    for key in (
        "networkID",
        "endpointID",
        "attachmentID",
        "logicalSwitchPort",
        "logicalSwitchPortUUID",
        "attachmentGeneration",
    ):
        if key not in record:
            raise SystemExit(f"authorized endpoint policy record is missing {key}")
    logical_port = record["logicalSwitchPort"]
    if logical_port in by_port:
        raise SystemExit(f"duplicate authorized logicalSwitchPort: {logical_port}")
    logical_port_uuid = record["logicalSwitchPortUUID"]
    if not isinstance(logical_port_uuid, str) or not re.fullmatch(r"[0-9a-f-]{36}", logical_port_uuid):
        raise SystemExit(f"invalid authorized logicalSwitchPortUUID for {logical_port}")
    generation = record["attachmentGeneration"]
    if not isinstance(generation, int) or generation <= 0:
        raise SystemExit(f"invalid authorized attachmentGeneration for {logical_port}")
    by_port[logical_port] = {
        "networkID": record["networkID"],
        "endpointID": record["endpointID"],
        "attachmentID": record["attachmentID"],
        "logicalSwitchPortUUID": logical_port_uuid,
        "generation": str(generation),
    }

for lsp in targets:
    if lsp not in by_port:
        raise SystemExit(f"missing authorized endpoint policy record for {lsp}")
    data = by_port[lsp]
    nbctl(
        "set",
        "Logical_Switch_Port",
        lsp,
        f"external_ids:evpn.framework/network-id={data['networkID']}",
        f"external_ids:evpn.framework/endpoint-id={data['endpointID']}",
        f"external_ids:evpn.framework/attachment-id={data['attachmentID']}",
        f"external_ids:evpn.framework/attachment-generation={data['generation']}",
    )

for lsp in targets:
    observed = json.loads(nbctl(
        "--format=json",
        "--columns=_uuid,external_ids",
        "find",
        "Logical_Switch_Port",
        f"name={lsp}",
        capture_output=True,
    ))
    rows = observed.get("data") or []
    if len(rows) != 1:
        raise SystemExit(f"authoritative Logical_Switch_Port identity is ambiguous for {lsp}")
    row = rows[0]
    if not (isinstance(row, list) and len(row) == 2):
        raise SystemExit(f"malformed authoritative Logical_Switch_Port observation for {lsp}")
    uuid_atom = row[0]
    if not (isinstance(uuid_atom, list) and len(uuid_atom) == 2 and uuid_atom[0] == "uuid"):
        raise SystemExit(f"malformed authoritative Logical_Switch_Port UUID for {lsp}")
    observed_uuid = uuid_atom[1]
    external_ids = row[1]
    if not (isinstance(external_ids, list) and len(external_ids) == 2 and external_ids[0] == "map"):
        raise SystemExit(f"malformed authoritative external_ids for {lsp}")
    decoded = {}
    for pair in external_ids[1]:
        if not (isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str)):
            raise SystemExit(f"malformed authoritative external_ids entry for {lsp}")
        decoded[pair[0]] = pair[1]
    expected = by_port[lsp]
    if observed_uuid != expected["logicalSwitchPortUUID"]:
        raise SystemExit(
            f"authoritative Logical_Switch_Port UUID mismatch for {lsp}: "
            f"observed={observed_uuid} expected={expected['logicalSwitchPortUUID']}"
        )
    for key, value in (
        ("evpn.framework/network-id", expected["networkID"]),
        ("evpn.framework/endpoint-id", expected["endpointID"]),
        ("evpn.framework/attachment-id", expected["attachmentID"]),
        ("evpn.framework/attachment-generation", expected["generation"]),
    ):
        if decoded.get(key) != value:
            raise SystemExit(f"authoritative external_ids mismatch for {lsp}: {key}")
PY
}

standalone_update_chassis_fields() {
  local container="$1"
  local chassis="$2"
  local runtime_json="${3:-/run/evpn-node-agent/single-vtep/runtime.json}"
  local policy_json="${4:-/run/evpn-node-agent/single-vtep/policy.json}"
  local export_json="${5:-/run/evpn-node-agent/single-vtep/export.json}"

  docker exec -i "$container" python3 -B - "$chassis" "$runtime_json" "$policy_json" "$export_json" <<'PY'
import json
import os
import sys

chassis = sys.argv[1]
targets = (
    (sys.argv[2], "localChassis"),
    (sys.argv[3], "localChassis"),
    (sys.argv[4], "LocalChassis"),
)
for path, field in targets:
    doc = json.load(open(path))
    if field not in doc:
        raise SystemExit(f"missing chassis field in {path}")
    doc[field] = chassis
    with open(path + ".tmp", "w") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
        f.write("\n")
    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)
for path, field in targets:
    observed = json.load(open(path)).get(field)
    if observed != chassis:
        raise SystemExit(
            f"chassis field mismatch in {path}: expected {chassis!r}, got {observed!r}"
        )
PY
}

standalone_provision_trusted_admin_file() {
  local container="$1"
  local source_path="$2"
  local destination_path="$3"
  local expected_uid="${4:-0}"
  local expected_gid="${5:-0}"
  local trusted_root="${6:-/run}"

  [[ -f "$source_path" && ! -L "$source_path" ]] || {
    echo "trusted administrative source must be a regular file: $source_path" >&2
    return 1
  }
  [[ "$expected_uid" =~ ^[0-9]+$ && "$expected_gid" =~ ^[0-9]+$ ]] || {
    echo "trusted administrative expected UID/GID must be decimal integers" >&2
    return 1
  }
  local source_sha256
  source_sha256="$(sha256sum "$source_path" | awk '{print $1}')"

  local provision_script
  provision_script="$(cat <<'PY'
import hashlib
import json
import os
import random
import stat
import sys

destination = sys.argv[1]
expected_sha256 = sys.argv[2]
expected_uid = int(sys.argv[3])
expected_gid = int(sys.argv[4])
trusted_root = sys.argv[5]

MAX_BYTES = 1 << 20
MODE = 0o600


def fail(message: str) -> None:
    raise SystemExit(message)


def check_clean_absolute(path: str, *, label: str, allow_root: bool) -> str:
    if not os.path.isabs(path):
        fail(f"{label} must be an absolute path")
    normalized = os.path.normpath(path)
    if normalized != path:
        fail(f"{label} must be a clean absolute path")
    if not allow_root and normalized == "/":
        fail(f"{label} must not be filesystem root")
    return normalized


def path_parts(path: str) -> list[str]:
    return [component for component in path.split("/") if component]


def ensure_trusted_directory(st: os.stat_result, path: str) -> None:
    if not stat.S_ISDIR(st.st_mode):
        fail(f"trusted path component is not a directory: {path}")
    if st.st_uid != expected_uid or st.st_gid != expected_gid:
        fail(f"trusted path component has unexpected ownership: {path}")
    if stat.S_IMODE(st.st_mode) & 0o022:
        fail(f"trusted path component is writable by group/other: {path}")


def open_trusted_parent(path: str, root: str) -> tuple[int, str]:
    destination_parts = path_parts(path)
    if not destination_parts:
        fail("trusted destination file name is required")
    root_parts = path_parts(root)
    if root_parts and destination_parts[: len(root_parts)] != root_parts:
        fail(f"trusted destination must remain under {root}")
    current_fd = os.open(root, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        ensure_trusted_directory(os.fstat(current_fd), root)
        relative = destination_parts[len(root_parts):]
        if not relative:
            fail("trusted destination file name is required")
        parent_rel = relative[:-1]
        current_path = root.rstrip("/")
        if current_path == "":
            current_path = "/"
        for component in parent_rel:
            next_fd = os.open(component, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
            current_path = f"{current_path}/{component}" if current_path != "/" else f"/{component}"
            ensure_trusted_directory(os.fstat(current_fd), current_path)
        return current_fd, relative[-1]
    except Exception:
        os.close(current_fd)
        raise


payload = sys.stdin.buffer.read(MAX_BYTES + 1)
if len(payload) > MAX_BYTES:
    fail(f"trusted administrative file exceeds {MAX_BYTES} bytes")
observed_sha256 = hashlib.sha256(payload).hexdigest()
if observed_sha256 != expected_sha256:
    fail("trusted administrative source SHA256 mismatch")

destination = check_clean_absolute(destination, label="trusted destination", allow_root=False)
trusted_root = check_clean_absolute(trusted_root, label="trusted root", allow_root=True)

parent_fd, name = open_trusted_parent(destination, trusted_root)
tmp_name = f".{name}.tmp.{os.getpid()}.{random.getrandbits(32):08x}"
tmp_fd = -1
replaced = False
try:
    try:
        existing = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        existing = None
    if existing is not None:
        if not stat.S_ISREG(existing.st_mode):
            fail(f"existing destination is not a regular file: {destination}")
        if existing.st_uid != expected_uid or existing.st_gid != expected_gid:
            fail(f"existing destination ownership mismatch: {destination}")
        if stat.S_IMODE(existing.st_mode) & 0o022:
            fail(f"existing destination is writable by group/other: {destination}")

    tmp_fd = os.open(
        tmp_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
        MODE,
        dir_fd=parent_fd,
    )
    written = os.write(tmp_fd, payload)
    if written != len(payload):
        fail("short write while provisioning trusted administrative file")
    os.fsync(tmp_fd)
    os.fchmod(tmp_fd, MODE)
    os.fchown(tmp_fd, expected_uid, expected_gid)
    tmp_stat = os.fstat(tmp_fd)
    if not stat.S_ISREG(tmp_stat.st_mode):
        fail("temporary trusted administrative file is not regular")
    if tmp_stat.st_uid != expected_uid or tmp_stat.st_gid != expected_gid:
        fail("temporary trusted administrative file ownership mismatch")
    if stat.S_IMODE(tmp_stat.st_mode) != MODE:
        fail("temporary trusted administrative file mode mismatch")
    os.close(tmp_fd)
    tmp_fd = -1

    os.replace(tmp_name, name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
    replaced = True

    final_fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        final_stat = os.fstat(final_fd)
        if not stat.S_ISREG(final_stat.st_mode):
            fail("final trusted administrative file is not regular")
        if final_stat.st_uid != expected_uid or final_stat.st_gid != expected_gid:
            fail("final trusted administrative file ownership mismatch")
        if stat.S_IMODE(final_stat.st_mode) != MODE:
            fail("final trusted administrative file mode mismatch")
        digest = hashlib.sha256()
        while True:
            chunk = os.read(final_fd, 65536)
            if not chunk:
                break
            digest.update(chunk)
    finally:
        os.close(final_fd)
    final_sha256 = digest.hexdigest()
    if final_sha256 != expected_sha256:
        fail("trusted administrative file content mismatch after install")

    print(
        json.dumps(
            {
                "path": destination,
                "fileType": "regular",
                "uid": final_stat.st_uid,
                "gid": final_stat.st_gid,
                "mode": f"{stat.S_IMODE(final_stat.st_mode):04o}",
                "sha256": final_sha256,
                "validationResult": "ok",
            },
            sort_keys=True,
        )
    )
finally:
    if tmp_fd >= 0:
        os.close(tmp_fd)
    if not replaced:
        try:
            os.unlink(tmp_name, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
    os.close(parent_fd)
PY
)"
  docker exec -i "$container" python3 -B -c "$provision_script" \
    "$destination_path" "$source_sha256" "$expected_uid" "$expected_gid" "$trusted_root" <"$source_path"
}

standalone_verify_trusted_admin_files() {
  local container="$1"
  local expected_uid="${2:-0}"
  local expected_gid="${3:-0}"
  local trusted_root="${4:-/run}"
  shift 4
  [[ "$#" -gt 0 ]] || {
    echo "trusted administrative validation requires at least one path" >&2
    return 1
  }
  [[ "$expected_uid" =~ ^[0-9]+$ && "$expected_gid" =~ ^[0-9]+$ ]] || {
    echo "trusted administrative expected UID/GID must be decimal integers" >&2
    return 1
  }

  docker exec -i "$container" python3 -B - "$expected_uid" "$expected_gid" "$trusted_root" "$@" <<'PY'
import hashlib
import json
import os
import stat
import sys

expected_uid = int(sys.argv[1])
expected_gid = int(sys.argv[2])
trusted_root = sys.argv[3]
paths = sys.argv[4:]
required_mode = 0o600


def fail(message: str) -> None:
    raise SystemExit(message)


def check_clean_absolute(path: str, *, label: str, allow_root: bool) -> str:
    if not os.path.isabs(path):
        fail(f"{label} must be an absolute path")
    normalized = os.path.normpath(path)
    if normalized != path:
        fail(f"{label} must be a clean absolute path")
    if not allow_root and normalized == "/":
        fail(f"{label} must not be filesystem root")
    return normalized


def path_parts(path: str) -> list[str]:
    return [component for component in path.split("/") if component]


def ensure_trusted_directory(st: os.stat_result, path: str) -> None:
    if not stat.S_ISDIR(st.st_mode):
        fail(f"trusted path component is not a directory: {path}")
    if st.st_uid != expected_uid or st.st_gid != expected_gid:
        fail(f"trusted path component has unexpected ownership: {path}")
    if stat.S_IMODE(st.st_mode) & 0o022:
        fail(f"trusted path component is writable by group/other: {path}")


def open_trusted_parent(path: str, root: str) -> tuple[int, str]:
    destination_parts = path_parts(path)
    if not destination_parts:
        fail("trusted destination file name is required")
    root_parts = path_parts(root)
    if root_parts and destination_parts[: len(root_parts)] != root_parts:
        fail(f"trusted destination must remain under {root}")
    current_fd = os.open(root, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        ensure_trusted_directory(os.fstat(current_fd), root)
        relative = destination_parts[len(root_parts):]
        if not relative:
            fail("trusted destination file name is required")
        parent_rel = relative[:-1]
        current_path = root.rstrip("/")
        if current_path == "":
            current_path = "/"
        for component in parent_rel:
            next_fd = os.open(component, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
            current_path = f"{current_path}/{component}" if current_path != "/" else f"/{component}"
            ensure_trusted_directory(os.fstat(current_fd), current_path)
        return current_fd, relative[-1]
    except Exception:
        os.close(current_fd)
        raise


trusted_root = check_clean_absolute(trusted_root, label="trusted root", allow_root=True)
results = []
for raw_path in paths:
    path = check_clean_absolute(raw_path, label="trusted destination", allow_root=False)
    parent_fd, name = open_trusted_parent(path, trusted_root)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                fail(f"trusted administrative file is not regular: {path}")
            if st.st_uid != expected_uid or st.st_gid != expected_gid:
                fail(f"trusted administrative file ownership mismatch: {path}")
            mode = stat.S_IMODE(st.st_mode)
            if mode != required_mode:
                fail(f"trusted administrative file must be mode 0600: {path}")
            digest = hashlib.sha256()
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                digest.update(chunk)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    results.append(
        {
            "path": path,
            "fileType": "regular",
            "uid": st.st_uid,
            "gid": st.st_gid,
            "mode": f"{mode:04o}",
            "sha256": digest.hexdigest(),
            "validationResult": "ok",
        }
    )

print(json.dumps({"trustedRoot": trusted_root, "files": results}, sort_keys=True))
PY
}

standalone_chassis_has_expected_encap() {
  local container="$1"
  local chassis_uuid="$2"
  local expected_ip="$3"
  local chassis_json
  local encap_json
  local parse_status
  local parse_output

  SINGLE_VTEP_CHASSIS_LAST_ERROR=""

  if ! chassis_json="$(docker exec "$container" ovn-sbctl --format=json --columns=encaps \
    --if-exists list Chassis "$chassis_uuid" 2>&1)"; then
    SINGLE_VTEP_CHASSIS_LAST_ERROR="failed to query Chassis by UUID ($chassis_uuid): $chassis_json"
    return 2
  fi
  if ! encap_json="$(docker exec "$container" ovn-sbctl --format=json --columns=_uuid,type,ip \
    list Encap 2>&1)"; then
    SINGLE_VTEP_CHASSIS_LAST_ERROR="failed to query Encap table: $encap_json"
    return 2
  fi

  if parse_output="$(
    CHASSIS_JSON="$chassis_json" ENCAP_JSON="$encap_json" python3 -B - "$expected_ip" 2>&1 <<'PY'
import json
import os
import re
import sys


UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def parse_uuid_atom(value, context):
    if not (isinstance(value, list) and len(value) == 2 and value[0] == "uuid"):
        raise SystemExit(f"malformed OVSDB UUID atom for {context}")
    atom = value[1]
    if not (isinstance(atom, str) and UUID_RE.fullmatch(atom)):
        raise SystemExit(f"invalid OVSDB UUID representation for {context}")
    return atom


def parse_uuid_set(value, context):
    if not isinstance(value, list):
        raise SystemExit(f"malformed OVSDB UUID set for {context}")
    if len(value) == 2 and value[0] == "set" and isinstance(value[1], list):
        uuids = []
        for index, item in enumerate(value[1]):
            uuids.append(parse_uuid_atom(item, f"{context}[{index}]"))
        return uuids
    return [parse_uuid_atom(value, context)]


def parse_json_env(name):
    payload = os.environ.get(name, "")
    if not payload:
        return None
    try:
        doc = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(doc, dict):
        return None
    rows = doc.get("data")
    if not isinstance(rows, list):
        return None
    return rows


expected_ip = sys.argv[1]
chassis_rows = parse_json_env("CHASSIS_JSON")
encap_rows = parse_json_env("ENCAP_JSON")
if chassis_rows is None or encap_rows is None:
    raise SystemExit("ovn-sbctl output is not valid JSON")

if len(chassis_rows) > 1:
    raise SystemExit("chassis UUID selection returned multiple rows")

encap_ids = set()
for index, row in enumerate(chassis_rows):
    if not (isinstance(row, list) and len(row) == 1):
        raise SystemExit(f"malformed Chassis encaps row at index {index}")
    for encap_id in parse_uuid_set(row[0], f"Chassis.encaps row {index}"):
        encap_ids.add(encap_id)
if not encap_ids:
    raise SystemExit(10)

for index, row in enumerate(encap_rows):
    if not (isinstance(row, list) and len(row) >= 3):
        raise SystemExit(f"malformed Encap row at index {index}")
    encap_id = parse_uuid_atom(row[0], f"Encap._uuid row {index}")
    if encap_id not in encap_ids:
        continue
    encap_type = row[1]
    encap_ip = row[2]
    if encap_type == "vxlan" and encap_ip == expected_ip:
        raise SystemExit(0)
raise SystemExit(10)
PY
  )"; then
    parse_status=0
  else
    parse_status=$?
  fi

  case "$parse_status" in
    0) return 0 ;;
    10) return 1 ;;
    *)
      SINGLE_VTEP_CHASSIS_LAST_ERROR="invalid OVN SB readiness observation: ${parse_output:-unknown parser error}"
      return 2
      ;;
  esac
}

# Configure Standalone Single-VTEP-specific EVPN external_ids while keeping the existing
# ovn-controller process as the single lifecycle owner.
standalone_prepare_existing_controller() {
  local container="$1"
  local local_vtep="$2"
  local vxlan_ports="$3"
  local attempts="${4:-60}"
  local sleep_seconds="${5:-1}"
  local chassis_raw
  local encap_type
  local encap_ip
  local chassis_uuid
  local controller_pid
  local controller_exe
  local controller_comm

  [[ "$vxlan_ports" =~ ^[0-9]+(,[0-9]+)*$ ]] || {
    echo "invalid OVN EVPN VXLAN UDP port list: $vxlan_ports" >&2
    return 1
  }

  docker exec "$container" ovs-vsctl set Open_vSwitch . \
    external_ids:ovn-evpn-local-ip="$local_vtep" \
    external_ids:ovn-evpn-vxlan-ports="$vxlan_ports" \
    external_ids:hostname=evpn-standalone-single-vtep-ovn

  chassis_raw="$(docker exec "$container" ovs-vsctl --if-exists get Open_vSwitch . external_ids:system-id)"
  SINGLE_VTEP_LOCAL_CHASSIS="${chassis_raw//\"/}"
  SINGLE_VTEP_LOCAL_CHASSIS="${SINGLE_VTEP_LOCAL_CHASSIS//$'\r'/}"
  SINGLE_VTEP_LOCAL_CHASSIS="${SINGLE_VTEP_LOCAL_CHASSIS//$'\n'/}"
  [[ "$SINGLE_VTEP_LOCAL_CHASSIS" =~ ^[A-Za-z0-9._:-]+$ ]] || {
    echo "invalid OVN chassis identity from Open_vSwitch external_ids:system-id" >&2
    return 1
  }

  encap_type="$(docker exec "$container" ovs-vsctl --if-exists get Open_vSwitch . external_ids:ovn-encap-type)"
  encap_type="${encap_type//\"/}"
  encap_type="${encap_type//$'\r'/}"
  encap_type="${encap_type//$'\n'/}"
  [[ "$encap_type" == "vxlan" ]] || {
    echo "unexpected OVN encapsulation type: $encap_type" >&2
    return 1
  }

  encap_ip="$(docker exec "$container" ovs-vsctl --if-exists get Open_vSwitch . external_ids:ovn-encap-ip)"
  encap_ip="${encap_ip//\"/}"
  encap_ip="${encap_ip//$'\r'/}"
  encap_ip="${encap_ip//$'\n'/}"
  [[ "$encap_ip" == "$local_vtep" ]] || {
    echo "unexpected OVN encapsulation IP: $encap_ip" >&2
    return 1
  }

  SINGLE_VTEP_LOCAL_CHASSIS_UUID=""
  for _ in $(seq 1 "$attempts"); do
    controller_pid="$(docker exec "$container" sh -ec \
      'cat /var/run/ovn/ovn-controller.pid 2>/dev/null || true')"
    controller_pid="${controller_pid//$'\r'/}"
    controller_pid="${controller_pid//$'\n'/}"
    if [[ "$controller_pid" =~ ^[1-9][0-9]*$ ]] && \
      docker exec "$container" kill -0 "$controller_pid" >/dev/null 2>&1; then
      controller_exe="$(docker exec "$container" sh -ec \
        "readlink /proc/$controller_pid/exe 2>/dev/null || true")"
      controller_exe="${controller_exe//$'\r'/}"
      controller_exe="${controller_exe//$'\n'/}"
      controller_comm="$(docker exec "$container" sh -ec \
        "cat /proc/$controller_pid/comm 2>/dev/null || true")"
      controller_comm="${controller_comm//$'\r'/}"
      controller_comm="${controller_comm//$'\n'/}"
      if [[ "${controller_exe##*/}" != "ovn-controller" || "$controller_comm" != "ovn-controller" ]]; then
        sleep "$sleep_seconds"
        continue
      fi
      chassis_uuid="$(docker exec "$container" ovn-sbctl --bare --columns=_uuid \
        find Chassis name="$SINGLE_VTEP_LOCAL_CHASSIS" 2>/dev/null | tr -d '[:space:]')"
      if [[ "$chassis_uuid" =~ ^[0-9a-f-]{36}$ ]]; then
        if standalone_chassis_has_expected_encap "$container" "$chassis_uuid" "$local_vtep"; then
          SINGLE_VTEP_LOCAL_CHASSIS_UUID="$chassis_uuid"
          break
        else
          rc=$?
        fi
        if [[ "${rc:-0}" -eq 2 ]]; then
          echo "${SINGLE_VTEP_CHASSIS_LAST_ERROR:-OVN chassis readiness query failed}" >&2
          return 1
        fi
      fi
    fi
    sleep "$sleep_seconds"
  done

  [[ -n "$SINGLE_VTEP_LOCAL_CHASSIS_UUID" ]] || {
    echo "OVN chassis binding did not become ready" >&2
    return 1
  }
}

standalone_observe_native_tunnel_identity() {
  local interfaces_json="$1"
  local ports_json="$2"
  local state_vxlan_name="${3:-evpnvx1000}"
  local helpers_dir
  local parse_output
  local parse_status

  helpers_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  SINGLE_VTEP_NATIVE_TUNNEL_LAST_ERROR=""

  if parse_output="$(
    SINGLE_VTEP_OVS_INTERFACES_JSON="$interfaces_json" \
      SINGLE_VTEP_OVS_PORTS_JSON="$ports_json" \
      python3 -B - "$helpers_dir" "$state_vxlan_name" 2>&1 <<'PY'
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
from infrastructure import standalone_runtime as lab

try:
    observation = lab.observe_native_ovs_tunnel_identity(
        os.environ.get("SINGLE_VTEP_OVS_INTERFACES_JSON", ""),
        os.environ.get("SINGLE_VTEP_OVS_PORTS_JSON", ""),
        sys.argv[2],
    )
except (lab.LabError, json.JSONDecodeError) as error:
    print(str(error))
    raise SystemExit(2)

if not observation.get("ready"):
    print(json.dumps(observation, sort_keys=True))
    raise SystemExit(10)

print(json.dumps(observation, sort_keys=True))
PY
  )"; then
    parse_status=0
  else
    parse_status=$?
  fi
  if [[ "$parse_status" -eq 0 ]]; then
    printf '%s\n' "$parse_output"
    return 0
  fi

  case "$parse_status" in
    10)
      printf '%s\n' "$parse_output"
      return 10
      ;;
    *)
      SINGLE_VTEP_NATIVE_TUNNEL_LAST_ERROR="${parse_output:-unknown parser error}"
      printf '%s\n' "$SINGLE_VTEP_NATIVE_TUNNEL_LAST_ERROR"
      return 2
      ;;
  esac
}

standalone_wait_for_native_tunnel_ready() {
  local container="$1"
  local state_vxlan_name="${2:-evpnvx1000}"
  local attempts="${3:-45}"
  local sleep_seconds="${4:-1}"
  local interfaces_json
  local ports_json
  local observation_json=""
  local parse_status
  local parse_output
  local bridge_name

  SINGLE_VTEP_NATIVE_TUNNEL_NAME=""
  SINGLE_VTEP_NATIVE_TUNNEL_PORT=""
  SINGLE_VTEP_NATIVE_TUNNEL_OFPORT=""
  SINGLE_VTEP_NATIVE_TUNNEL_LAST_PENDING=""
  SINGLE_VTEP_NATIVE_TUNNEL_LAST_ERROR=""

  for _ in $(seq 1 "$attempts"); do
    if ! interfaces_json="$(docker exec "$container" ovs-vsctl --format=json \
      --columns=_uuid,name,type,ofport,options,error list Interface 2>&1)"; then
      echo "failed to query OVS Interface inventory: $interfaces_json" >&2
      return 1
    fi
    if ! ports_json="$(docker exec "$container" ovs-vsctl --format=json \
      --columns=name,interfaces,external_ids list Port 2>&1)"; then
      echo "failed to query OVS Port inventory: $ports_json" >&2
      return 1
    fi

    if parse_output="$(standalone_observe_native_tunnel_identity \
      "$interfaces_json" "$ports_json" "$state_vxlan_name" 2>&1)"; then
      parse_status=0
    else
      parse_status=$?
    fi
    if [[ "$parse_status" -eq 0 ]]; then
      observation_json="$parse_output"
      if ! bridge_name="$(docker exec "$container" ovs-vsctl port-to-br "$(
        OBS_JSON="$observation_json" python3 -B - <<'PY'
import json
import os
doc = json.loads(os.environ["OBS_JSON"])
print(doc["portName"])
PY
      )" 2>&1)"; then
        echo "failed to query native EVPN OVS tunnel bridge attachment: $bridge_name" >&2
        return 1
      fi
      bridge_name="${bridge_name//$'\r'/}"
      bridge_name="${bridge_name//$'\n'/}"
      if [[ "$bridge_name" != "br-int" ]]; then
        echo "native EVPN OVS tunnel is not attached to br-int (observed: $bridge_name)" >&2
        return 1
      fi
      read -r SINGLE_VTEP_NATIVE_TUNNEL_NAME SINGLE_VTEP_NATIVE_TUNNEL_PORT SINGLE_VTEP_NATIVE_TUNNEL_OFPORT <<EOF
$(OBS_JSON="$observation_json" python3 -B - <<'PY'
import json
import os
doc = json.loads(os.environ["OBS_JSON"])
tunnel = doc["tunnel"]
print(f"{tunnel['name']} {doc['portName']} {tunnel['ofport']}")
PY
)
EOF
      [[ -n "$SINGLE_VTEP_NATIVE_TUNNEL_NAME" && -n "$SINGLE_VTEP_NATIVE_TUNNEL_PORT" && \
        -n "$SINGLE_VTEP_NATIVE_TUNNEL_OFPORT" ]] || {
        echo "native EVPN OVS tunnel observation is incomplete: $observation_json" >&2
        return 1
      }
      return 0
    fi

    case "$parse_status" in
      10)
        SINGLE_VTEP_NATIVE_TUNNEL_LAST_PENDING="$parse_output"
        ;;
      *)
        echo "${parse_output:-invalid native tunnel observation}" >&2
        return 1
        ;;
    esac
    sleep "$sleep_seconds"
  done

  echo "native EVPN OVS tunnel did not become ready within bounds" >&2
  if [[ -n "$SINGLE_VTEP_NATIVE_TUNNEL_LAST_PENDING" ]]; then
    echo "last observed tunnel state: $SINGLE_VTEP_NATIVE_TUNNEL_LAST_PENDING" >&2
  fi
  return 1
}
