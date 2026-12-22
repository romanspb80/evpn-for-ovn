"""Standalone runtime observations and VM-side bounded packet capture."""

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

CONTAINER_ID_RE = re.compile(r"[0-9a-f]{64}")

NETNS_RE = re.compile(r"net:\[(\d+)\]")

CAPTURE_TIMEOUT_SECONDS = 45
MAX_CAPTURE_TIMEOUT_SECONDS = 600

CAPTURE_MAX_FILE_BYTES = 8 * 1024 * 1024

CAPTURE_FILE_LIMIT_BLOCKS = CAPTURE_MAX_FILE_BYTES // 512

class LabError(RuntimeError):
    pass

def require(condition, message):
    if not condition:
        raise LabError(message)

def docker_exec(container, *args, check=True, timeout=30):
    command = ["docker", "exec", container, *map(str, args)]
    try:
        result = subprocess.run(command, text=True, capture_output=True,
                                timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError(f"command failed: {' '.join(command)}: {error}") from error
    if check and result.returncode != 0:
        raise LabError(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stdout}{result.stderr}"
        )
    return result

def wait_for(predicate, description, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except (LabError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            pass
        time.sleep(1)
    raise LabError(f"timed out waiting for {description}")

def parse_gobgp_evpn_rib(raw):
    doc = json.loads(raw)
    routes = []
    require(isinstance(doc, dict), "GoBGP EVPN RIB is not a JSON object")
    for paths in doc.values():
        require(isinstance(paths, list), "GoBGP EVPN RIB paths are malformed")
        for path in paths:
            nlri = path.get("nlri") or {}
            if nlri.get("type") != 2:
                continue
            value = nlri.get("value") or {}
            mac = value.get("mac")
            ip = value.get("ip", "")
            rd = value.get("rd")
            labels = value.get("labels")
            attrs = {item.get("type"): item for item in path.get("attrs", [])}
            reach = attrs.get(14) or {}
            communities = attrs.get(16) or {}
            rt_values = [
                item.get("value") for item in communities.get("value", [])
                if isinstance(item, dict)
            ]
            encap = any(
                item.get("tunnel_type") == 8
                for item in communities.get("value", [])
                if isinstance(item, dict)
            )
            route = {
                "mac": mac, "ip": ip,
                "rd": rd,
                "labels": labels,
                "vni": labels[0] if isinstance(labels, list) and labels else None,
                "nexthop": reach.get("nexthop"),
                "afi": reach.get("afi"),
                "safi": reach.get("safi"),
                "routeTargets": rt_values,
                "vxlan": encap,
                "peer": path.get("peer-address"),
            }
            routes.append(route)
    return routes

def parse_frr_evpn_rib(raw):
    doc = json.loads(raw)
    routes = []

    def visit(value):
        if isinstance(value, dict):
            if value.get("routeType") == 2:
                mac = value.get("mac")
                ip = value.get("ip")
                nexthops = value.get("nexthops") or []
                communities = value.get("extendedCommunity") or {}
                if mac:
                    routes.append({
                        "mac": mac, "ip": ip or "",
                        "peer": value.get("peerId"),
                        "nexthops": nexthops,
                        "communities": communities,
                    })
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(doc)
    return routes

def parse_ovs_interface_identity(raw):
    table, indexes = _parse_ovsdb_table(
        raw,
        ("_uuid", "name", "type", "ofport", "options", "error"),
        "OVS interface inventory",
    )
    result = {}
    for row in table:
        require(isinstance(row, list), "OVS interface row is malformed")
        require(len(row) > max(indexes.values()),
                "OVS interface row is missing required values")
        name = row[indexes["name"]]
        require(isinstance(name, str) and name,
                "OVS interface name is malformed")
        result[name] = {
            "name": name,
            "uuid": _decode_ovsdb_uuid(
                row[indexes["_uuid"]],
                f"OVS Interface {name} _uuid",
            ),
            "type": row[indexes["type"]],
            "ofport": _decode_ovsdb_ofport(
                row[indexes["ofport"]],
                f"OVS Interface {name} ofport",
            ),
            "options": _decode_ovsdb_map(
                row[indexes["options"]],
                f"OVS Interface {name} options",
            ),
            "error": _decode_ovsdb_error(
                row[indexes["error"]],
                f"OVS Interface {name} error",
            ),
        }
    return result

def parse_ovs_port_inventory(raw):
    table, indexes = _parse_ovsdb_table(
        raw,
        ("name", "interfaces", "external_ids"),
        "OVS port inventory",
    )
    result = []
    for row in table:
        require(isinstance(row, list), "OVS port row is malformed")
        require(len(row) > max(indexes.values()),
                "OVS port row is missing required values")
        name = row[indexes["name"]]
        require(isinstance(name, str) and name,
                "OVS port name is malformed")
        interfaces = [
            _decode_ovsdb_uuid(item, f"OVS Port {name} interface UUID")
            for item in _decode_ovsdb_set(row[indexes["interfaces"]], f"OVS Port {name} interfaces")
        ]
        result.append({
            "name": name,
            "interfaces": interfaces,
            "external_ids": _decode_ovsdb_map(
                row[indexes["external_ids"]],
                f"OVS Port {name} external_ids",
            ),
        })
    return result

def _parse_ovsdb_table(raw, required_columns, table_name):
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as error:
        raise LabError(f"{table_name} is not valid JSON: {error}") from error
    require(isinstance(doc, dict), f"{table_name} payload is malformed")
    headings = doc.get("headings")
    rows = doc.get("data")
    require(isinstance(headings, list), f"{table_name} headings are malformed")
    require(isinstance(rows, list), f"{table_name} rows are malformed")
    missing = [column for column in required_columns if column not in headings]
    require(not missing,
            f"{table_name} columns are incomplete: missing {', '.join(missing)}")
    return rows, {column: headings.index(column) for column in required_columns}

def _decode_ovsdb_uuid(value, context):
    require(
        isinstance(value, list) and len(value) == 2
        and value[0] == "uuid" and isinstance(value[1], str) and value[1],
        f"malformed OVSDB UUID for {context}",
    )
    return value[1]

def _decode_ovsdb_set(value, context):
    if isinstance(value, list) and len(value) == 2 and value[0] == "set":
        entries = value[1]
        require(isinstance(entries, list),
                f"malformed OVSDB set payload for {context}")
        return entries
    if isinstance(value, list) and len(value) == 2 and value[0] == "uuid":
        return [value]
    raise LabError(f"malformed OVSDB set for {context}")

def _decode_ovsdb_map(value, context):
    if isinstance(value, list) and len(value) == 2 and value[0] == "map":
        mapped = {}
        entries = value[1]
        require(isinstance(entries, list),
                f"malformed OVSDB map payload for {context}")
        for entry in entries:
            require(
                isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str),
                f"malformed OVSDB map entry for {context}",
            )
            mapped[entry[0]] = entry[1]
        return mapped
    if isinstance(value, dict):
        return dict(value)
    raise LabError(f"malformed OVSDB map for {context}")

def _decode_ovsdb_ofport(value, context):
    if isinstance(value, list) and len(value) == 2 and value[0] == "set":
        entries = value[1]
        require(isinstance(entries, list),
                f"malformed OVSDB ofport set for {context}")
        if not entries:
            return None
        require(len(entries) == 1,
                f"malformed OVSDB ofport set for {context}")
        return _decode_ovsdb_ofport(entries[0], context)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    raise LabError(f"malformed OVSDB ofport for {context}")

def _decode_ovsdb_error(value, context):
    if isinstance(value, list) and len(value) == 2 and value[0] == "set":
        entries = value[1]
        require(isinstance(entries, list),
                f"malformed OVSDB error set for {context}")
        if not entries:
            return ""
        require(len(entries) == 1,
                f"malformed OVSDB error set for {context}")
        require(isinstance(entries[0], str),
                f"malformed OVSDB error value for {context}")
        return entries[0]
    if value is None:
        return ""
    require(isinstance(value, str),
            f"malformed OVSDB error for {context}")
    return value

def observe_native_ovs_tunnel_identity(interfaces_raw, ports_raw, state_vxlan_name):
    require(isinstance(state_vxlan_name, str) and state_vxlan_name,
            "state VXLAN identity is malformed")
    interfaces = parse_ovs_interface_identity(interfaces_raw)
    require(state_vxlan_name not in interfaces,
            "Linux state VXLAN must not be attached to OVS")
    interfaces_by_uuid = {}
    for name, iface in interfaces.items():
        iface_uuid = iface.get("uuid")
        require(isinstance(iface_uuid, str) and iface_uuid,
                f"OVS Interface {name} UUID is malformed")
        interfaces_by_uuid[iface_uuid] = iface

    port_rows, port_indexes = _parse_ovsdb_table(
        ports_raw,
        ("name", "interfaces", "external_ids"),
        "OVS port inventory",
    )

    marker_candidates = []
    for row in port_rows:
        require(isinstance(row, list), "OVS port row is malformed")
        require(len(row) > max(port_indexes.values()),
                "OVS port row is missing required values")
        port_name = row[port_indexes["name"]]
        require(isinstance(port_name, str) and port_name,
                "OVS port name is malformed")
        external_ids = _decode_ovsdb_map(
            row[port_indexes["external_ids"]],
            f"OVS Port {port_name} external_ids",
        )
        if str(external_ids.get("ovn-evpn-tunnel", "")).lower() != "true":
            continue
        interface_refs = _decode_ovsdb_set(
            row[port_indexes["interfaces"]],
            f"OVS Port {port_name} interfaces",
        )
        for item in interface_refs:
            iface_uuid = _decode_ovsdb_uuid(item, f"OVS Port {port_name} interface UUID")
            iface = interfaces_by_uuid.get(iface_uuid)
            require(iface is not None,
                    f"OVS Port {port_name} references unknown Interface UUID {iface_uuid}")
            marker_candidates.append((port_name, iface))

    if not marker_candidates:
        return {
            "ready": False,
            "pendingReason": "missing expected ovn-evpn-tunnel=true native tunnel",
        }

    unique = []
    seen = set()
    for port_name, iface in marker_candidates:
        key = (port_name, iface["uuid"])
        if key in seen:
            continue
        seen.add(key)
        unique.append((port_name, iface))
    require(len(unique) == 1,
            "native EVPN OVS tunnel identity is ambiguous")

    port_name, tunnel = unique[0]
    require(tunnel.get("type") == "vxlan",
            "native EVPN OVS tunnel type is invalid")
    require((tunnel.get("error") or "") == "",
            f"native EVPN OVS tunnel reports an error: {tunnel.get('error')}")
    options = tunnel.get("options") or {}
    require(str(options.get("local_ip", "")).lower() == "flow",
            "native EVPN OVS tunnel local_ip must be flow")
    require(str(options.get("remote_ip", "")).lower() == "flow",
            "native EVPN OVS tunnel remote_ip must be flow")
    require(str(options.get("key", "")).lower() == "flow",
            "native EVPN OVS tunnel key must be flow")
    require(str(options.get("dst_port", "")) == "4789",
            "native EVPN OVS tunnel dst_port must be 4789")
    if tunnel.get("ofport") is None:
        return {
            "ready": False,
            "pendingReason": "native EVPN OVS tunnel ofport is pending assignment",
            "portName": port_name,
            "tunnelName": tunnel.get("name"),
        }
    require(isinstance(tunnel.get("ofport"), int) and tunnel["ofport"] > 0,
            "native EVPN OVS tunnel ofport is invalid")
    return {
        "ready": True,
        "portName": port_name,
        "tunnel": tunnel,
    }

def parse_tunnel_counters(raw):
    counters = {}
    current_port = None
    for line in raw.splitlines():
        stripped = line.strip()
        match = re.match(r"port\s+([^:]+):", stripped)
        if match:
            current_port = match.group(1).strip()
            stripped = stripped[match.end():]
        if current_port is None:
            continue
        rx = re.search(r"\brx pkts[:=]\s*(\d+)", stripped)
        tx = re.search(r"\btx pkts[:=]\s*(\d+)", stripped)
        if rx:
            counters.setdefault(current_port, {})["rx packets"] = int(rx.group(1))
        if tx:
            counters.setdefault(current_port, {})["tx packets"] = int(tx.group(1))
        rx = re.search(r"\brx packets[:=]\s*(\d+)", stripped)
        tx = re.search(r"\btx packets[:=]\s*(\d+)", stripped)
        if rx:
            counters.setdefault(current_port, {})["rx packets"] = int(rx.group(1))
        if tx:
            counters.setdefault(current_port, {})["tx packets"] = int(tx.group(1))
    return counters

def find_frr_type2(routes, mac, ip):
    matches = [route for route in routes
               if route.get("mac") == mac and route.get("ip") == ip]
    require(len(matches) == 1,
            f"missing or conflicting FRR Type-2 route {mac}/{ip}")
    route = matches[0]
    nexthops = route["nexthops"]
    require(isinstance(nexthops, list) and nexthops,
            f"FRR route {mac}/{ip} lacks next hop")
    communities = route["communities"]
    require("64512:1000" in str(communities) and "ET:8" in str(communities),
            f"FRR route {mac}/{ip} lacks RT/VXLAN evidence")
    return route

def parse_ovs_flows(raw):
    flows = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("NXST") or line.startswith("OFPST"):
            continue
        match = re.search(r"\bcookie=([^, ]+)[^ ]*\s+(.*)", line)
        body = match.group(2) if match else line
        fields = {}
        actions = body.rsplit(" actions=", 1)[1] if " actions=" in body else ""
        match_text = body.rsplit(" actions=", 1)[0]
        for field in match_text.replace(",", " ").split():
            if "=" in field:
                key, value = field.split("=", 1)
                fields[key] = value
        flows.append({"match": fields, "actions": actions})
    return flows

def parse_ovs_flow_output_ports(actions):
    if not isinstance(actions, str):
        return []
    return [int(port) for _, port in re.findall(r"(^|[,(])output:(\d+)(?=,|\)|$)", actions)]

def tunnel_vni_from_fields(match, actions):
    values = []
    for text in (match, actions):
        for candidate in re.findall(r"(?:tun_id|tun_vni)=([^, ]+)", text):
            values.append(candidate)
        for candidate in re.findall(r"(?:set_field|set_tunnel):([^-> ]+)->tun_id", text):
            values.append(candidate)
    return values

def parse_gobgp_neighbor_state(raw, expected_peer):
    require(isinstance(expected_peer, str) and expected_peer,
            "expected GoBGP peer identity is malformed")
    doc = json.loads(raw)
    if isinstance(doc, list):
        peers = doc
    elif isinstance(doc, dict):
        if isinstance(doc.get("neighbors"), list):
            peers = doc["neighbors"]
        else:
            peers = [doc]
    else:
        raise LabError("GoBGP neighbor output is malformed")

    matches = []
    for peer in peers:
        require(isinstance(peer, dict), "GoBGP neighbor entry is malformed")
        conf = peer.get("conf") or {}
        state = peer.get("state") or {}
        neighbor = conf.get("neighbor_address") or state.get("neighbor_address")
        if neighbor == expected_peer:
            matches.append(peer)
    require(len(matches) == 1,
            f"GoBGP peer observation is missing or ambiguous for {expected_peer}")
    state = matches[0].get("state") or {}
    session_state = state.get("session_state")
    if isinstance(session_state, str) and session_state.isdigit():
        session_state = int(session_state)
    established = (
        session_state == 6 or
        str(session_state).strip().upper() == "SESSION_STATE_ESTABLISHED"
    )
    require(established,
            f"GoBGP EVPN peer {expected_peer} is not established (state={session_state!r})")
    def _family_is_evpn(family):
        if not isinstance(family, dict):
            return False
        afi_raw = family.get("afi", "")
        safi_raw = family.get("safi", "")
        afi = str(afi_raw).upper()
        safi = str(safi_raw).upper()
        return (
            ("L2VPN" in afi and "EVPN" in safi) or
            (str(afi_raw).strip() == "25" and str(safi_raw).strip() == "70")
        )

    evpn_family_ready = False
    for afi_safi in matches[0].get("afi_safis") or []:
        if not isinstance(afi_safi, dict):
            continue
        marker = json.dumps(afi_safi, sort_keys=True).lower()
        state = afi_safi.get("state") or {}
        config = afi_safi.get("config") or {}
        family_match = (
            _family_is_evpn(state.get("family") if isinstance(state, dict) else None) or
            _family_is_evpn(config.get("family") if isinstance(config, dict) else None)
        )
        if "evpn" not in marker and not family_match:
            continue
        if isinstance(state, dict):
            candidate = state.get("active")
            if isinstance(candidate, bool):
                evpn_family_ready = candidate
                break
            candidate = state.get("enabled")
            if isinstance(candidate, bool):
                evpn_family_ready = candidate
                break
            if _family_is_evpn(state.get("family")):
                evpn_family_ready = True
                break
        if isinstance(config, dict):
            if str(config.get("afi_safi_name", "")).upper().endswith("L2VPN_EVPN"):
                evpn_family_ready = True
                break
            if _family_is_evpn(config.get("family")):
                evpn_family_ready = True
                break

    return {
        "peer": expected_peer,
        "sessionState": session_state,
        "peerASN": state.get("peer_asn"),
        "evpnFamilyReady": evpn_family_ready,
    }


class CaptureRuntime:
    """VM-side bounded capture and namespace identity primitives."""

    def __init__(self, evidence, execute=False, run_identity=None):
        self.evidence = Path(evidence)
        self.execute = execute
        self.run_identity = run_identity or f"readonly-{int(time.time())}"
        self._capture_prereqs_checked = False

    def host(self, *args, check=True, timeout=30):
        command = list(map(str, args))
        try:
            result = subprocess.run(command, text=True, capture_output=True,
                                    timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise LabError(f"command failed: {' '.join(command)}: {error}") from error
        if check and result.returncode != 0:
            raise LabError(
                f"command failed ({result.returncode}): {' '.join(command)}\n"
                f"{result.stdout}{result.stderr}"
            )
        return result

    @staticmethod
    def _sudo_prefix():
        return [] if os.geteuid() == 0 else ["sudo", "-n"]

    def privileged_host(self, *args, check=True, timeout=30):
        prefix = self._sudo_prefix()
        return self.host(*prefix, *args, check=check, timeout=timeout)

    def verify_capture_prereqs(self):
        if self._capture_prereqs_checked:
            return
        for path in ("/usr/bin/tcpdump", "/usr/bin/nsenter", "/usr/bin/timeout"):
            binary = Path(path)
            require(binary.is_file() and os.access(binary, os.X_OK),
                    f"required VM capture binary is unavailable: {path}")
        self.privileged_host("true", timeout=15)
        probe = self.privileged_host(
            "/usr/bin/nsenter", "--target", "1", "--net", "--",
            "/usr/bin/tcpdump", "-D",
            check=False, timeout=15)
        require(probe.returncode == 0,
                "VM namespace capture prerequisites are not authorized")
        self._capture_prereqs_checked = True

    @staticmethod
    def _parse_proc_start_time(raw, pid):
        line = raw.strip()
        require(line, f"process stat is empty for PID {pid}")
        prefix, separator, suffix = line.rpartition(") ")
        require(separator and prefix.startswith(f"{pid} ("),
                f"process stat is malformed for PID {pid}")
        fields = suffix.split()
        require(len(fields) >= 20, f"process stat is incomplete for PID {pid}")
        return fields[19]

    def _proc_start_time(self, pid):
        stat = self.privileged_host("cat", f"/proc/{pid}/stat").stdout
        return self._parse_proc_start_time(stat, pid)

    def _proc_netns_identity(self, pid):
        ns_path = f"/proc/{pid}/ns/net"
        result = self.privileged_host("readlink", ns_path).stdout.strip()
        match = NETNS_RE.fullmatch(result)
        require(match is not None, f"invalid network namespace identity for PID {pid}")
        inode = self.privileged_host("stat", "-Lc", "%i", ns_path).stdout.strip()
        require(inode.isdigit() and int(inode) > 0,
                f"invalid network namespace inode for PID {pid}")
        return {"path": ns_path, "link": result, "inode": inode}

    def resolve_capture_target(self, receipt, container):
        container_id = (receipt.get("containers") or {}).get(container)
        require(isinstance(container_id, str) and CONTAINER_ID_RE.fullmatch(container_id),
                f"invalid owned container identity for {container}")
        inspect = self.host("docker", "inspect", "--type", "container", "--format",
                            "{{.Id}} {{.State.Running}} {{.State.Pid}} {{.Name}}",
                            container_id).stdout.strip().split(maxsplit=3)
        require(len(inspect) == 4, f"container inspection is incomplete for {container}")
        exact_id, running, pid_raw, name = inspect
        require(exact_id == container_id, f"owned container ID changed for {container}")
        require(name == f"/{container}", f"owned container name mismatch for {container}")
        require(running == "true", f"owned container is not running: {container}")
        require(pid_raw.isdigit(), f"owned container PID is invalid: {container}")
        pid = int(pid_raw)
        require(pid > 0, f"owned container PID is invalid: {container}")
        by_name = self.host("docker", "inspect", "--type", "container", "--format",
                            "{{.Id}}", container).stdout.strip()
        require(by_name == container_id, f"owned container identity mismatch for {container}")
        start_time = self._proc_start_time(pid)
        netns = self._proc_netns_identity(pid)
        return {
            "container": container,
            "containerID": container_id,
            "pid": pid,
            "pidStartTime": start_time,
            "netns": netns,
        }

    def verify_capture_target_identity(self, target):
        inspect = self.host("docker", "inspect", "--type", "container", "--format",
                            "{{.Id}} {{.State.Running}} {{.State.Pid}}",
                            target["containerID"]).stdout.strip().split()
        require(len(inspect) == 3,
                f"container identity re-check is incomplete for {target['container']}")
        exact_id, running, pid_raw = inspect
        require(exact_id == target["containerID"],
                f"container ID changed during capture: {target['container']}")
        require(running == "true",
                f"container stopped during capture: {target['container']}")
        require(pid_raw.isdigit() and int(pid_raw) == target["pid"],
                f"container PID changed during capture: {target['container']}")
        require(self._proc_start_time(target["pid"]) == target["pidStartTime"],
                f"container process identity changed during capture: {target['container']}")
        netns = self._proc_netns_identity(target["pid"])
        require(netns["link"] == target["netns"]["link"],
                f"network namespace identity changed during capture: {target['container']}")
        require(netns["inode"] == target["netns"]["inode"],
                f"network namespace inode changed during capture: {target['container']}")

    @staticmethod
    def _capture_log_tail(path):
        if not path.is_file():
            return ""
        text = path.read_text(errors="replace")
        lines = text.splitlines()
        return "\n".join(lines[-20:])

    @staticmethod
    def _open_private_output(path, *, exclusive=False):
        flags = os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC
        flags |= os.O_EXCL if exclusive else os.O_TRUNC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(path, flags, 0o600)
        return os.fdopen(fd, "wb", buffering=0)

    def start_vm_capture(self, target, side, label, pcap_path, capture_filter, *, capture_interface="eth1", exclusive=False, stream_output=False,
                         timeout_seconds=CAPTURE_TIMEOUT_SECONDS):
        require(type(timeout_seconds) is int and CAPTURE_TIMEOUT_SECONDS <= timeout_seconds <= MAX_CAPTURE_TIMEOUT_SECONDS,
                "capture timeout outside permitted bounds")
        require(capture_interface in {"eth0", "eth1", "eth2"}, "unsupported underlay capture interface")
        require(not stream_output or exclusive, "stream capture requires exclusive output")
        log_path = self.evidence / f"{label}-{side}-capture.log"
        tcpdump_script = (
            "set -eu\n"
            "pid=\"$1\"\n"
            "expected_start=\"$2\"\n"
            "expected_netns=\"$3\"\n"
            "expected_inode=\"$4\"\n"
            "capture_interface=\"$5\"\n"
            "capture_filter=\"$6\"\n"
            "ns_path=\"/proc/${pid}/ns/net\"\n"
            "stat_path=\"/proc/${pid}/stat\"\n"
            "start_time=\"$(python3 -B - \"$stat_path\" \"$pid\" <<'PY'\n"
            "import sys\n"
            "raw=open(sys.argv[1]).read().strip()\n"
            "pid=sys.argv[2]\n"
            "prefix, sep, suffix = raw.rpartition(') ')\n"
            "if not sep or not prefix.startswith(f\"{pid} (\"):\n"
            "    raise SystemExit(2)\n"
            "fields=suffix.split()\n"
            "if len(fields)<20:\n"
            "    raise SystemExit(3)\n"
            "print(fields[19])\n"
            "PY\n"
            ")\"\n"
            "[ \"$start_time\" = \"$expected_start\" ]\n"
            "exec 3<\"$ns_path\"\n"
            "actual_link=\"$(readlink /proc/self/fd/3)\"\n"
            "[ \"$actual_link\" = \"$expected_netns\" ]\n"
            "actual_inode=\"$(stat -Lc '%i' /proc/self/fd/3)\"\n"
            "[ \"$actual_inode\" = \"$expected_inode\" ]\n"
            "ulimit -f " + str(CAPTURE_FILE_LIMIT_BLOCKS) + "\n"
            "exec /usr/bin/nsenter --net=/proc/self/fd/3 -- \\\n"
            "  /usr/bin/timeout --foreground --signal=INT --kill-after=5 "
            + str(timeout_seconds) + " \\\n"
            "  /usr/bin/tcpdump --immediate-mode -nn -U -i \"$capture_interface\" -s 0 \\\n"
            "  -w - \"$capture_filter\"\n"
        )
        command = [
            *self._sudo_prefix(),
            "/bin/sh", "-ec", tcpdump_script, "capture",
            str(target["pid"]),
            target["pidStartTime"],
            target["netns"]["link"],
            target["netns"]["inode"],
            capture_interface,
            capture_filter,
        ]
        log_handle = self._open_private_output(log_path, exclusive=True) if exclusive else log_path.open("w")
        pcap_handle = None
        try:
            pcap_handle = self._open_private_output(pcap_path, exclusive=exclusive)
            started = time.monotonic()
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if stream_output else pcap_handle,
                stderr=log_handle,
                start_new_session=True,
                text=False,
            )
        except OSError as error:
            if pcap_handle is not None and not pcap_handle.closed:
                pcap_handle.close()
            log_handle.close()
            raise LabError(f"{side} capture process failed to start: {error}") from error
        capture = {
            "side": side,
            "interface": capture_interface,
            "timeoutSeconds": timeout_seconds,
            "startedMonotonic": started,
            "pcap": pcap_path,
            "pcapHandle": pcap_handle,
            "logPath": log_path,
            "logHandle": log_handle,
            "process": process,
            "command": command,
            "target": target,
        }
        if stream_output:
            # tcpdump may be confined by AppArmor even with a privileged user.
            # Only the pipe is inherited; the launcher owns the private file.
            writer = threading.Thread(target=self._drain_capture_output,
                args=(process.stdout, pcap_handle, capture), daemon=True,
                name=f"pcap-{side}")
            capture["writer"] = writer
            try:
                writer.start()
            except BaseException:
                process.stdout.close()
                self.stop_capture_processes([capture])
                raise
        return capture

    @staticmethod
    def _drain_capture_output(pipe, output, capture):
        try:
            total = 0
            with pipe, output:
                while True:
                    chunk = pipe.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    require(total <= CAPTURE_MAX_FILE_BYTES, "capture exceeds bounded file size")
                    require(output.write(chunk) == len(chunk), "short capture output write")
        except Exception as error:
            capture["writerError"] = str(error)

    def wait_capture_ready(self, capture, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            process = capture["process"]
            require(not capture.get("writerError"), "capture writer failed: " + str(capture.get("writerError")))
            returncode = process.poll()
            if returncode is not None:
                tail = self._capture_log_tail(capture["logPath"])
                raise LabError(
                    f"{capture['side']} capture terminated before readiness "
                    f"(exit {returncode})\n{tail}"
                )
            tail = self._capture_log_tail(capture["logPath"])
            if f"listening on {capture['interface']}," in tail:
                return
            time.sleep(0.2)
        tail = self._capture_log_tail(capture["logPath"])
        raise LabError(f"timed out waiting for {capture['side']} capture readiness\n{tail}")

    def wait_capture_complete(self, capture, timeout=45):
        process = capture["process"]
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise LabError(f"timed out waiting for {capture['side']} capture completion") from error
        if returncode in (0, 124):
            return {"returncode": returncode, "timedOut": returncode == 124}
        tail = self._capture_log_tail(capture["logPath"])
        raise LabError(
            f"{capture['side']} capture failed with exit {returncode}\n{tail}"
        )

    def assert_capture_active(self, capture, phase):
        process = capture["process"]
        require(not capture.get("writerError"), "capture writer failed: " + str(capture.get("writerError")))
        returncode = process.poll()
        if returncode is None:
            return
        tail = self._capture_log_tail(capture["logPath"])
        timing = ""
        if "startedMonotonic" in capture and "timeoutSeconds" in capture:
            elapsed = max(0.0, time.monotonic() - capture["startedMonotonic"])
            timing = f" after {elapsed:.1f}s (limit {capture['timeoutSeconds']}s)"
        raise LabError(
            f"{capture['side']} capture terminated before {phase} "
            f"(exit {returncode}){timing}\n{tail}"
        )

    def stop_capture_processes(self, captures):
        errors = []
        for capture in captures:
            process = capture.get("process")
            if process is not None and process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGINT)
                    process.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired) as error:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                        process.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                            process.wait(timeout=5)
                        except (OSError, subprocess.TimeoutExpired):
                            errors.append(
                                f"failed to terminate {capture['side']} capture process: {error}"
                            )
            writer = capture.get("writer")
            if writer is not None and writer.ident is not None:
                writer.join(timeout=10)
                if writer.is_alive():
                    errors.append(f"capture writer remained running: {capture['side']}")
                if capture.get("writerError"):
                    errors.append(f"capture writer failed: {capture['side']}: {capture['writerError']}")
            for key in ("pcapHandle", "logHandle"):
                if key == "pcapHandle" and writer is not None and writer.is_alive():
                    continue  # Do not race a live writer closing its own output.
                handle = capture.get(key)
                if handle is not None and not handle.closed:
                    handle.flush()
                    handle.close()
            process = capture.get("process")
            if process is not None and process.poll() is None:
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    errors.append(
                        f"capture wrapper remained running: {capture['side']}"
                    )
        if errors:
            raise LabError("; ".join(errors))
