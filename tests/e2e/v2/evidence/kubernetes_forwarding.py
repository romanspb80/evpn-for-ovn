"""Independent per-phase Kubernetes forwarding evidence, not final acceptance.

Reconstruct paths from fixed profile expectations and separate raw API/CNI/SB
observations. The raw topology inputs must come from the owned runtime. No
packet or counter observation is allowed to define its own expected endpoints.
"""
import hashlib
import ipaddress
import json
import re
from pathlib import Path

from core.suite_cases import (ForwardingCaptureVantage, ForwardingPathDescriptor,
    ForwardingProfile, CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN,
    _canonical, _packet_matches_path, _require_common_vantage_pair,
    _forwarding_path_expectations, _validate_forwarding_path_observation, _capture_replay_path)
from evidence.kubernetes import validate_cni_phase
from evidence.kubernetes_ovsdb import _rows, _map, _uuid, _uuidset, _optional
from evidence.multi_vtep import replay_multi_vtep_underlay
from profiles.kubernetes_multi_vtep import profile as p

SCHEMA = "kubernetes-forwarding-context-v1"
CAPTURE_SCHEMA = "kubernetes-forwarding-capture-v1"
PHASES = {"baseline": "before", "lifecycle-before": "before", "lifecycle-withdrawn": "withdrawn",
          "lifecycle-active": "restored", "recovery-active": "restored"}
PB_COLUMNS = ("_uuid", "logical_port", "chassis", "up", "datapath")
DP_COLUMNS = ("_uuid", "external_ids", "tunnel_key")
CHASSIS_COLUMNS = ("_uuid", "name", "hostname", "encaps")
ENCAP_COLUMNS = ("_uuid", "type", "ip", "chassis_name")
CAPTURES = tuple(ForwardingCaptureVantage(name, f"udp port {port}") for name, port in (
    ("worker-a-vxlan", 4789), ("worker-b-vxlan", 4789), ("external-vxlan", 4789),
    ("worker-a-geneve", 6081), ("worker-b-geneve", 6081)))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _one(rows, predicate, label):
    selected = [r for r in rows if predicate(r)]
    p.require(len(selected) == 1, f"missing or ambiguous {label}")
    return selected[0]


def _ipv4(value):
    ip = ipaddress.IPv4Address(value)
    p.require(str(ip) == value and not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local),
              "invalid worker Geneve IPv4")
    return value


def _read_json(directory, name):
    path = Path(directory) / name
    p.require(path.is_file() and not path.is_symlink(), f"missing or unsafe {name}")
    value = json.loads(path.read_text(encoding="utf-8"))
    p.require(isinstance(value, dict), f"malformed {name}")
    return value


def reconstruct_context(raw, *, expected, cni_phase, run_identity, label):
    p.validate_deployment_identity(expected, run_identity=run_identity)
    p.require(label in PHASES and raw.get("schema") == SCHEMA and raw.get("runIdentity") == run_identity
              and raw.get("profileID") == p.PROFILE_ID and raw.get("label") == label,
              "Kubernetes forwarding context identity mismatch")
    phase = PHASES[label]
    p.require(raw.get("cniPhaseSHA256") == digest(cni_phase), "Kubernetes forwarding CNI phase digest mismatch")
    identities = validate_cni_phase(cni_phase, expected=expected, run_identity=run_identity, phase=phase)
    role_a = "survivor-a" if label in ("lifecycle-before", "lifecycle-withdrawn") else "a"
    nodes = raw.get("nodes")
    p.require(isinstance(nodes, list) and len(nodes) == 2, "expected two worker Node observations")
    chassis_rows = _rows(raw["chassis"], CHASSIS_COLUMNS)
    encap_rows = _rows(raw["encaps"], ENCAP_COLUMNS)
    outer = []
    for w in expected["workers"]:
        node = _one(nodes, lambda n: n.get("metadata", {}).get("name") == w["name"], "worker Node")
        meta = node["metadata"]
        p.require(node.get("kind") == "Node" and meta.get("uid") == w["nodeUID"]
                  and meta.get("labels", {}).get("evpn.e2e/owner") == expected["owner"]
                  and not meta.get("deletionTimestamp"), "worker Node identity changed")
        address = _one(node["status"]["addresses"], lambda a: a.get("type") == "InternalIP"
                       and ":" not in a.get("address", ""), "worker InternalIPv4")
        ip = _ipv4(address["address"])
        p.require(ip == _ipv4(w.get("geneveIP")), "worker Geneve IP differs from setup identity")
        chassis = _one(chassis_rows, lambda c: c["name"] == w["chassis"], "SB Chassis")
        p.require(chassis["_uuid"] == w["chassisUUID"] and chassis["hostname"] == w["name"],
                  "SB Chassis identity changed")
        encap_ids = _uuidset(chassis["encaps"])
        encap = _one(encap_rows, lambda e: e["_uuid"] in encap_ids and e["type"] == "geneve", "SB Geneve Encap")
        p.require(encap["chassis_name"] == w["chassis"] and encap["ip"] == ip,
                  "SB Geneve Encap differs from worker InternalIP")
        outer.append(ip)
    p.require(len(set(outer)) == 2 and not set(outer) & (set(p.WORKER_VTEPS) | {p.REMOTE_VTEP}),
              "Geneve and EVPN endpoint identities overlap")
    # Bind the datapath to independently validated CNI NB receipts, not an
    # arbitrary nonzero tunnel key or a datapath chosen by packet evidence.
    bindings = _rows(raw["portBindings"], PB_COLUMNS)
    datapaths = _rows(raw["datapaths"], DP_COLUMNS)
    # Compare complete binding inventory at the CNI boundary: filtering only
    # selected roles would hide a stale binding for the deleted Pod A.
    previous_bindings = _rows(cni_phase["sbTables"]["Port_Binding"],
                              ("_uuid", "logical_port", "chassis", "up"))
    p.require(_canonical(sorted(previous_bindings, key=lambda x: x["_uuid"])) ==
              _canonical(sorted(({k: v for k, v in b.items() if k != "datapath"} for b in bindings),
                                key=lambda x: x["_uuid"])), "SB binding inventory changed since CNI phase")
    selected = []
    for role in (role_a, "b"):
        identity = identities[role]
        w = expected["workers"][p.endpoint_for_role(role).worker_index]
        binding = _one(bindings, lambda b: b["logical_port"] == identity["binding"]["logicalPort"], "SB Port_Binding")
        p.require(binding["_uuid"] == identity["binding"]["uuid"] and _optional(binding["up"]) is True
                  and _uuid(_optional(binding["chassis"])) == w["chassisUUID"], "SB Port_Binding differs from CNI phase")
        selected.append(binding)
    a, b = selected
    dp_id = _uuid(a["datapath"])
    p.require(dp_id == _uuid(b["datapath"]), "workload datapath mismatch")
    switch = identities[role_a]["nb"]["switchUUID"]
    p.require(switch == identities["b"]["nb"]["switchUUID"], "workload NB switch mismatch")
    dp = _one(datapaths, lambda d: _map(d["external_ids"]).get("logical-switch") == switch, "SB logical-switch datapath")
    key = dp["tunnel_key"]
    p.require(dp["_uuid"] == dp_id and type(key) is int and 0 < key <= 0xffffff, "SB datapath identity/key mismatch")
    context = {}
    for name, src, dst in (("a-to-b-geneve", a, b), ("b-to-a-geneve", b, a)):
        context[name] = {"tunnelKey": key, "datapathUUID": dp_id, "sourceLogicalPort": src["logical_port"],
                         "destinationLogicalPort": dst["logical_port"], "sourcePortBindingUUID": src["_uuid"],
                         "destinationPortBindingUUID": dst["_uuid"]}
    return {"geneveContext": context, "geneveIPs": tuple(outer), "roleA": role_a}


def build_profile(context, *, label):
    p.require(label in PHASES, "unknown Kubernetes forwarding label")
    withdrawn = PHASES[label] == "withdrawn"
    survivor = label in ("lifecycle-before", "lifecycle-withdrawn")
    role_a = "survivor-a" if survivor else "a"
    p.require(context["roleA"] == role_a, "wrong Kubernetes forwarding role")
    a, b = p.endpoint_for_role(role_a), p.endpoint_for_role("b")
    phase = CONTROL_PLANE_PHASE_WITHDRAWN if withdrawn else CONTROL_PLANE_PHASE_ACTIVE
    ip_a, ip_b = context["geneveIPs"]
    paths = []
    for source, dest, ips, key in ((a, b, (ip_a, ip_b), "a-to-b-geneve"),
                                   (b, a, (ip_b, ip_a), "b-to-a-geneve")):
        if label == "recovery-active" or (survivor and source == a):
            continue
        geneve = {**context["geneveContext"][key], "datapathUUID": "unqualified",
                  "sourcePortBindingUUID": "unqualified", "destinationPortBindingUUID": "unqualified"}
        chassis = "speaker-" + "ab"[source.worker_index]
        paths.append(ForwardingPathDescriptor(f"{source.role}-to-{dest.role}-geneve", source.role, dest.role,
            source.mac, source.ip, dest.mac, dest.ip, chassis, "speaker-"+"ab"[dest.worker_index],
            (ips[0],), (ips[1],), "geneve", None, geneve, ("worker-a-geneve", "worker-b-geneve"),
            chassis, ("rx", "tx"), "east-west", phase))
    for endpoint in (a, b):
        suffix = "ab"[endpoint.worker_index]
        vtep = p.WORKER_VTEPS[endpoint.worker_index]
        chassis = "speaker-" + suffix
        for external_source in (False, True):
            src, dst = ("external", endpoint.role) if external_source else (endpoint.role, "external")
            smac, dmac = (p.REMOTE_MAC, endpoint.mac) if external_source else (endpoint.mac, p.REMOTE_MAC)
            sip, dip = (p.REMOTE_IP, endpoint.ip) if external_source else (endpoint.ip, p.REMOTE_IP)
            outer_src, outer_dst = (p.REMOTE_VTEP, vtep) if external_source else (vtep, p.REMOTE_VTEP)
            paths.append(ForwardingPathDescriptor(f"{src}-to-{dst}-vxlan", src, dst, smac, sip, dmac, dip,
                chassis, outer_dst, (outer_src,), (outer_dst,), "vxlan", p.VNI, None,
                (f"worker-{suffix}-vxlan", "external-vxlan"), chassis, ("rx", "tx"),
                "to-local" if external_source else "to-remote", phase))
    required = {v for path in paths for v in path.required_capture_vantages}
    return ForwardingProfile(p.PROFILE_ID, tuple(v for v in CAPTURES if v.vantage_id in required), tuple(paths))


def replay_capture(path, *, context):
    a, b = p.endpoint_for_role(context["roleA"]), p.endpoint_for_role("b")
    geneve = context["geneveContext"]
    return replay_multi_vtep_underlay(path, geneve_context_by_path=geneve,
        endpoint_a={"mac": a.mac, "ip": a.ip}, endpoint_b={"mac": b.mac, "ip": b.ip},
        port_a=geneve["a-to-b-geneve"]["sourceLogicalPort"], port_b=geneve["a-to-b-geneve"]["destinationLogicalPort"])


def capture_statistics(log, record_count):
    result = {}
    for key, pattern in (("captured", r"(?m)^(\d+) packets? captured"),
                         ("receivedByFilter", r"(?m)^(\d+) packets? received by filter"),
                         ("droppedByKernel", r"(?m)^(\d+) packets? dropped by kernel")):
        matches = re.findall(pattern, log)
        p.require(len(matches) == 1, "missing or ambiguous tcpdump statistic " + key)
        result[key] = int(matches[0])
    p.require(result["captured"] == record_count > 0 and result["receivedByFilter"] >= record_count
              and result["droppedByKernel"] == 0, "incomplete or dropped packet capture")
    return result


def capture_receipt(data, *, raw, run_identity, label, vantage, pcap_path):
    p.require(label in PHASES and vantage in {v.vantage_id for v in CAPTURES}
              and raw.get("runIdentity") == run_identity and raw.get("label") == label,
              "invalid Kubernetes capture context identity")
    p.require(isinstance(pcap_path, str) and Path(pcap_path).is_absolute() and ".." not in Path(pcap_path).parts
              and Path(pcap_path).name == f"{label}-{vantage}.pcap", "Kubernetes PCAP identity mismatch")
    p.token(data.get("sha256"), r"[0-9a-f]{64}", "PCAP digest")
    p.token(data.get("captureLogSHA256"), r"[0-9a-f]{64}", "capture log digest")
    binding = {"schema": CAPTURE_SCHEMA, "profileID": p.PROFILE_ID, "runIdentity": run_identity,
               "label": label, "vantage": vantage, "contextSHA256": digest(raw),
               "pcapPath": pcap_path, "pcapSHA256": data["sha256"], "captureLogSHA256": data["captureLogSHA256"]}
    return {**data, "pcapPath": pcap_path, "contextReceipt": {**binding, "bindingSHA256": digest(binding)}}


def phase_artifact_names(payload, *, label):
    """Use only after independent phase validation; include raw captures in manifest."""
    p.require(label in PHASES, "unknown Kubernetes forwarding label")
    return [p.DEPLOYMENT_ARTIFACT, f"k8s-cni-phase-{PHASES[label]}.json",
            f"k8s-forwarding-context-{label}.json",
            *(name for v in sorted(payload["packetEvidenceByCapture"])
              for name in (f"{label}-{v}.pcap", f"{label}-{v}-capture.log"))]


def validate_phase(payload, *, evidence_dir, run_identity, label):
    """Replay original PCAP independently using separate raw phase artifacts.

    This is the forwarding sub-contract, not C011 or proof of cluster cleanup.
    """
    p.require(label in PHASES, "unknown Kubernetes forwarding label")
    expected = _read_json(evidence_dir, p.DEPLOYMENT_ARTIFACT)
    raw = _read_json(evidence_dir, f"k8s-forwarding-context-{label}.json")
    cni = _read_json(evidence_dir, f"k8s-cni-phase-{PHASES[label]}.json")
    context = reconstruct_context(raw, expected=expected, cni_phase=cni, run_identity=run_identity, label=label)
    profile = build_profile(context, label=label)
    paths = {v.path_id: v for v in profile.paths}
    p.require(payload.get("profileID") == p.PROFILE_ID and payload.get("phase") == profile.paths[0].observation_phase
              and _canonical(payload.get("captureVantages")) == _canonical([v.__dict__ for v in profile.captures]),
              "Kubernetes forwarding profile or capture coverage mismatch")
    captures = payload["packetEvidenceByCapture"]
    p.require(set(captures) == {v.vantage_id for v in profile.captures}, "Kubernetes capture set mismatch")
    replayed = {}
    parents = set()
    for vantage, data in captures.items():
        receipt = capture_receipt(data, raw=raw, run_identity=run_identity, label=label,
                                  vantage=vantage, pcap_path=data.get("pcapPath"))
        p.require(_canonical(data.get("contextReceipt")) == _canonical(receipt["contextReceipt"]), "Kubernetes capture binding mismatch")
        parents.add(Path(data["pcapPath"]).parent)
        source = _capture_replay_path(data, capture_id=vantage, label=label, evidence_dir=evidence_dir)
        replayed[vantage] = replay_capture(source, context=context)
        log = Path(evidence_dir) / f"{label}-{vantage}-capture.log"
        p.require(log.is_file() and not log.is_symlink() and 0 < log.stat().st_size <= 1024**2,
                  "missing or unsafe Kubernetes capture log")
        log_raw = log.read_bytes()
        p.require(hashlib.sha256(log_raw).hexdigest() == data["captureLogSHA256"], "Kubernetes capture log hash mismatch")
        statistics = capture_statistics(log_raw.decode(errors="replace"), replayed[vantage]["pcapIntegrity"]["recordCount"])
        p.require(_canonical(statistics) == _canonical(data.get("captureStatistics")), "Kubernetes capture statistics mismatch")
        for field in ("sha256", "pcapIntegrity", "packets", "geneveSBDBContext"):
            p.require(_canonical(data.get(field)) == _canonical(replayed[vantage][field]), f"Kubernetes raw PCAP {field} mismatch")
    p.require(len(parents) == 1, "mixed Kubernetes capture directories")
    observed_paths = payload["paths"]
    p.require(isinstance(observed_paths, list) and len(observed_paths) == len(paths), "Kubernetes forwarding path count mismatch")
    seen, counters = set(), {}
    for item in observed_paths:
        path_id = item.get("pathID")
        p.require(path_id in paths and path_id not in seen, "unexpected/duplicate Kubernetes forwarding path")
        seen.add(path_id)
        desc = paths[path_id]
        p.require(item.get("sourceEndpointID") == desc.source_endpoint and item.get("destinationEndpointID") == desc.destination_endpoint
                  and _canonical(item.get("expected")) == _canonical(_forwarding_path_expectations(desc)), "Kubernetes forwarding expectations mismatch")
        _validate_forwarding_path_observation(item, trusted_descriptor=desc)
        observed = item["observed"]
        tunnel = observed["nativeTunnel"]
        p.require(tunnel.get("sourceChassis") == desc.source_chassis, "Kubernetes native tunnel chassis mismatch")
        p.canonical_uuid(tunnel.get("uuid"), "native tunnel")
        matches = {v: [pkt for pkt in replayed[v]["packets"] if _packet_matches_path(pkt, desc)] for v in desc.required_capture_vantages}
        _require_common_vantage_pair(matches, desc.required_capture_vantages, path_id)
        p.require(_canonical(observed["packetEvidence"]) == _canonical([pkt for v in desc.required_capture_vantages for pkt in matches[v]]),
                  "Kubernetes packet attribution differs from raw replay")
        key = (desc.required_counter_chassis, str(tunnel["ofport"]))
        identity = (tunnel["uuid"], tunnel["name"], tunnel["type"])
        if key in counters:
            p.require(counters[key][0] == identity, "Kubernetes tunnel ofport identity conflict")
        counters.setdefault(key, (identity, set()))[1].update(desc.required_counter_directions)
    actual = set()
    for assertion in payload["tunnelCounterAssertions"]:
        key = (assertion.get("chassis"), assertion.get("ofport"))
        p.require(key in counters and key not in actual and set(assertion.get("requiredDirections", [])) == counters[key][1],
                  "Kubernetes counter correlation mismatch")
        actual.add(key)
        for direction in counters[key][1]:
            before, after = assertion["before"][direction], assertion["after"][direction]
            p.require(type(before) is int and type(after) is int and 0 <= before < after, "Kubernetes native tunnel counter did not advance")
    p.require(actual == set(counters), "missing Kubernetes native tunnel counter evidence")
    if "observations" in payload:
        p.require(_canonical(payload["observations"]) == _canonical(observed_paths), "Kubernetes forwarding aliases disagree")
    return profile
