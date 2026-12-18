"""Independent decoding of the raw OVSDB tables in a Kubernetes CNI phase."""
import json
from profiles.kubernetes_multi_vtep.profile import NETWORK, canonical_uuid, require

NB_COLUMNS = {"Logical_Switch": ("_uuid", "name", "ports"),
              "Logical_Switch_Port": ("_uuid", "name", "external_ids", "addresses")}
SB_COLUMNS = {"Port_Binding": ("_uuid", "logical_port", "chassis", "up"),
              "Chassis": ("_uuid", "name", "hostname")}
OVS_COLUMNS = {"Open_vSwitch": ("_uuid", "external_ids"),
               "Interface": ("_uuid", "name", "external_ids", "ofport", "error"),
               "Port": ("_uuid", "name", "interfaces"),
               "Bridge": ("_uuid", "name", "ports")}


def _rows(raw, columns):
    require(isinstance(raw, str), "OVSDB evidence must retain raw JSON output")
    document = json.loads(raw)
    headings, data = document["headings"], document["data"]
    require(isinstance(headings, list) and len(headings) == len(set(headings)) and set(headings) == set(columns)
            and isinstance(data, list), "OVSDB evidence columns differ")
    result, ids = [], set()
    for row in data:
        require(isinstance(row, list) and len(row) == len(headings), "malformed OVSDB evidence row")
        item = dict(zip(headings, row))
        item["_uuid"] = _uuid(item["_uuid"])
        require(item["_uuid"] not in ids, "duplicate OVSDB UUID")
        ids.add(item["_uuid"]); result.append(item)
    return result


def _uuid(value):
    require(isinstance(value, list) and len(value) == 2 and value[0] == "uuid", "malformed OVSDB UUID atom")
    return canonical_uuid(value[1], "OVSDB")


def _set(value):
    if isinstance(value, list) and len(value) == 2 and value[0] == "set":
        require(isinstance(value[1], list), "malformed OVSDB set")
        return value[1]
    return [value]


def _uuidset(value):
    result = [_uuid(item) for item in _set(value)]
    require(len(result) == len(set(result)), "duplicate OVSDB set identity")
    return result


def _map(value):
    require(isinstance(value, list) and len(value) == 2 and value[0] == "map" and isinstance(value[1], list),
            "malformed OVSDB map")
    result = {}
    for entry in value[1]:
        require(isinstance(entry, list) and len(entry) == 2 and all(isinstance(v, str) for v in entry) and entry[0] not in result,
                "malformed/duplicate OVSDB map entry")
        result[entry[0]] = entry[1]
    return result


def _optional(value):
    values = _set(value)
    require(len(values) <= 1, "non-unique optional OVSDB value")
    return values[0] if values else None


def _tables(document, contract):
    require(isinstance(document, dict) and set(document) == set(contract), "missing raw OVSDB inventory table")
    return {name: _rows(document[name], cols) for name, cols in contract.items()}


def decode_phase_tables(raw, *, expected):
    nb = _tables(raw["nbTables"], NB_COLUMNS)
    sb = _tables(raw["sbTables"], SB_COLUMNS)
    switches = nb["Logical_Switch"]
    switch_ports = {s["_uuid"]: _uuidset(s["ports"]) for s in switches}
    target = [s for s in switches if s["name"] == NETWORK]
    require(len(target) == 1, "expected one tenant-a switch")
    # Keep every LSP/Port_Binding, including unexpected ownership or stale rows.
    # The validator must not infer absence from filtering away foreign rows.
    nb_ports = []
    for port in nb["Logical_Switch_Port"]:
        members = [s["_uuid"] for s in switches if port["_uuid"] in switch_ports[s["_uuid"]]]
        require(len(members) <= 1, "LSP membership ambiguous")
        nb_ports.append({"name": port["name"], "uuid": port["_uuid"], "switchUUID": members[0] if members else None,
                         "externalIDs": _map(port["external_ids"]), "addresses": _set(port["addresses"])})
    known_nodes = {w["name"]: w for w in expected["workers"]}
    for worker in known_nodes.values():
        matching = [c for c in sb["Chassis"] if c["name"] == worker["chassis"]]
        require(len(matching) == 1 and matching[0]["_uuid"] == worker["chassisUUID"] and
                matching[0]["hostname"] == worker["name"], "SB Chassis identity differs from deployment")
    bindings = []
    for row in sb["Port_Binding"]:
        chassis = _optional(row["chassis"])
        bindings.append({"logicalPort": row["logical_port"], "uuid": row["_uuid"],
                         "chassisUUID": _uuid(chassis) if chassis is not None else None,
                         "up": _optional(row["up"])})
    require(set(raw["ovsTables"]) == set(known_nodes), "OVS table worker membership differs")
    ovs_interfaces, ovs_ports = {}, {}
    for node, worker in known_nodes.items():
        tables = _tables(raw["ovsTables"][node], OVS_COLUMNS)
        roots = tables["Open_vSwitch"]
        require(len(roots) == 1 and _map(roots[0]["external_ids"]).get("system-id") == worker["chassis"],
                "OVS system-id differs from deployment")
        port_interfaces = {p["_uuid"]: _uuidset(p["interfaces"]) for p in tables["Port"]}
        bridge_ports = {b["_uuid"]: _uuidset(b["ports"]) for b in tables["Bridge"]}
        ovs_ports[node] = set(port_interfaces)
        result = []
        for iface in tables["Interface"]:
            memberships = [p for p in tables["Port"] if iface["_uuid"] in port_interfaces[p["_uuid"]]]
            require(len(memberships) <= 1, "OVS interface membership ambiguous")
            port = memberships[0] if memberships else None
            bridges = [b for b in tables["Bridge"] if port and port["_uuid"] in bridge_ports[b["_uuid"]]]
            require(len(bridges) <= 1, "OVS port bridge membership ambiguous")
            bridge = bridges[0] if bridges else None
            ids = _map(iface["external_ids"])
            result.append({"uuid": iface["_uuid"], "name": iface["name"], "externalIDs": ids,
                "workloadUID": ids.get("evpn.framework/workload-uid"), "logicalPort": ids.get("iface-id"),
                "portUUID": port["_uuid"] if port else None, "portName": port["name"] if port else None,
                "portInterfaceCount": len(port_interfaces[port["_uuid"]]) if port else 0,
                "bridgeUUID": bridge["_uuid"] if bridge else None, "bridgeName": bridge["name"] if bridge else None,
                "ofport": _optional(iface["ofport"]), "error": _optional(iface["error"])})
        ovs_interfaces[node] = result
    return nb_ports, bindings, ovs_interfaces, ovs_ports, target[0]["_uuid"]
