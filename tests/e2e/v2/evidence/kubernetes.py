"""Pure Kubernetes reconciliation and CNI lifecycle evidence validators.

No subprocess, Kubernetes API, Docker, or OVN runtime access. Collection and
execution authorization are separate, still-to-be-integrated runtime concerns.
"""
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import re

from profiles.kubernetes_multi_vtep.profile import (
    PROFILE_ID, NAMESPACE, NETWORK, ATTACHMENT, VNI, ASN, ENDPOINTS,
    canonical_uuid, require, token, validate_deployment_identity,
)

from evidence.kubernetes_ovsdb import decode_phase_tables

OPERATOR_SCHEMA = "kubernetes-operator-reconciliation-v1"
CNI_SCHEMA = "kubernetes-cni-lifecycle-v1"
OPERATOR_ARTIFACT = "k8s-operator-reconciliation.json"
CNI_ARTIFACT = "k8s-cni-lifecycle.json"


def _ownership_verifier():
    # Reuse the existing pure semantic verifier, not the historical runner.
    path = Path(__file__).resolve().parents[4] / "tools/e2e/operator_ownership.py"
    spec = importlib.util.spec_from_file_location("evpn_operator_ownership_verifier", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("operator ownership verifier unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bind(observation, expected, run_identity, schema):
    validate_deployment_identity(expected, run_identity=run_identity)
    require(isinstance(observation, dict) and observation.get("schema") == schema and
            observation.get("profileID") == PROFILE_ID and observation.get("runIdentity") == run_identity,
            "Kubernetes case evidence schema/run/profile mismatch")


def _by_key(items, key, label):
    require(isinstance(items, list), f"{label} must be a list")
    result = {}
    for item in items:
        require(isinstance(item, dict), f"malformed {label} row")
        name = key(item)
        require(isinstance(name, str) and name and name not in result, f"duplicate/missing {label} identity")
        result[name] = item
    return result


def validate_operator_reconciliation(observation, *, expected, run_identity):
    """C201: current publication, exact ownership and committed local fences.

    InventoryAccepted/RuntimeReady are intentionally Unknown in inventory mode.
    This validates reconciliation, not C001-C104 network or runtime readiness.
    """
    _bind(observation, expected, run_identity, OPERATOR_SCHEMA)
    workers = {w["name"]: w for w in expected["workers"]}
    core, lease, ds = (observation[key] for key in ("core", "lease", "daemonset"))
    publication, journals = observation["publication"], observation["journals"]
    nodes = _by_key(observation["nodes"], lambda n: n["metadata"]["name"], "Node")
    pods = _by_key(observation["pods"], lambda p: p["spec"]["nodeName"], "agent Pod placement")
    require(set(nodes) == set(pods) == set(journals) == set(workers), "worker/agent/fence membership differs")
    metadata = core["metadata"]
    require(core.get("apiVersion") == "evpn.romanspb80.github.io/v1alpha1" and core.get("kind") == "EvpnCore" and
            metadata.get("name") == "evpn-core" and metadata.get("namespace") == NAMESPACE and
            metadata.get("uid") == expected["installationUID"] and not metadata.get("deletionTimestamp"),
            "EvpnCore installation identity differs")
    lease_meta = lease["metadata"]
    require(lease.get("kind") == "Lease" and lease.get("apiVersion") == "coordination.k8s.io/v1" and
            lease_meta.get("namespace") == "evpn-operator-system" and lease_meta.get("name") == "evpn-core-installation" and
            not lease_meta.get("deletionTimestamp"), "installation Lease identity differs")
    canonical_uuid(lease_meta.get("uid"), "Lease")
    spec = core["spec"]
    agent = spec["nodeAgent"]
    require(spec.get("appNamespace", NAMESPACE) == NAMESPACE and spec.get("bgp", {}).get("provider") == "k8gobgp" and
            agent.get("image") == expected["agentImage"] and agent.get("type2JournalHostPath") == "/var/lib/evpn-worker",
            "unexpected operator runtime configuration")
    inventory = spec["workerInventory"]
    require(inventory.get("clusterUID") == expected["clusterUID"] and type(inventory.get("revision")) is int and
            inventory["revision"] > 0, "inventory cluster or revision mismatch")
    assignments = _by_key(inventory["workers"], lambda w: w["nodeName"], "published worker")
    require(set(assignments) == set(workers), "inventory assignment membership differs")
    selector = {"evpn.e2e/owner": expected["owner"]}
    for name, worker in workers.items():
        node, assignment, pod = nodes[name], assignments[name], pods[name]
        nm, pm = node["metadata"], pod["metadata"]
        require(nm.get("uid") == worker["nodeUID"] and not nm.get("deletionTimestamp") and
                nm.get("labels", {}).get("evpn.e2e/owner") == expected["owner"] and
                "node-role.kubernetes.io/control-plane" not in nm.get("labels", {}) and any(
                    c.get("type") == "Ready" and c.get("status") == "True"
                    for c in node.get("status", {}).get("conditions", [])), "unexpected worker identity/readiness")
        require(assignment.get("nodeUID") == worker["nodeUID"] and assignment.get("chassis") == worker["chassis"] and
                assignment.get("localVTEP") == assignment.get("speakerRouterID") == worker["vtep"] and
                type(assignment.get("speakerASN")) is int and assignment["speakerASN"] == ASN and
                assignment.get("networks") == [{"id": NETWORK, "logicalSwitch": NETWORK, "vni": VNI}],
                "inventory worker/network expectation mismatch")
        canonical_uuid(pm.get("uid"), "agent Pod")
        require(pod["spec"].get("serviceAccountName") == "evpn-provider-observer" and
                pod["spec"].get("automountServiceAccountToken") is True,
                "agent Pod service account identity mismatch")
    canonical_uuid(ds["metadata"].get("uid"), "DaemonSet")
    canonical_uuid(publication["metadata"].get("uid"), "inventory publication")
    require(not ds["metadata"].get("deletionTimestamp"), "DaemonSet deleting")
    template = ds["spec"]["template"]["spec"]
    require(template.get("serviceAccountName") == "evpn-provider-observer" and
            template.get("automountServiceAccountToken") is True, "agent template service account mismatch")
    args = template["containers"][0]["args"]
    for field, flag in (("exportConfigPath", "--evpn-export-config="), ("remoteConfigPath", "--evpn-remote-config=")):
        require(isinstance(agent.get(field), str) and agent[field] and args.count(flag + agent[field]) == 1,
                f"inventory agent {field} not configured")
    for pod in pods.values():
        containers = [c for c in pod["spec"].get("containers", []) if c.get("name") == "agent"]
        require(len(containers) == 1 and containers[0].get("args") == args and
                containers[0].get("image") == expected["agentImage"], "agent Pod args/image mismatch")
    require(observation.get("agentNodeNames") == {name: name for name in workers}, "missing/mismatched observed NODE_NAME")
    _ownership_verifier().verify_external_ovn(core, lease, ds, list(pods.values()), list(nodes.values()), selector,
        inventory_publication=publication, inventory_journals=journals)


def _timestamp(value):
    require(isinstance(value, str), "missing CNI timestamp")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None and result.year > 1, "invalid CNI timestamp")
    return result


def _journal(raw, domain):
    require(isinstance(raw, str) and raw.startswith('{"Record":'), "malformed CNI journal envelope")
    prefix = len('{"Record":')
    record, end = json.JSONDecoder().raw_decode(raw, prefix)
    # Reject duplicate JSON keys rather than silently accepting the last value.
    def no_duplicates(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, "duplicate CNI journal JSON key")
            result[k] = v
        return result
    envelope = json.loads(raw, object_pairs_hook=no_duplicates)
    require(set(envelope) == {"Record", "SHA256"} and envelope["Record"] == record and
            hashlib.sha256(raw[prefix:end].encode("utf-8")).hexdigest() == envelope["SHA256"],
            "CNI journal checksum mismatch")
    require(type(record.get("Version")) is int and record["Version"] == 1 and record.get("Domain") == domain and
            type(record.get("Sequence")) is int and record["Sequence"] > 0 and "Pending" in record and record["Pending"] is None,
            "CNI journal domain, sequence or pending intent mismatch")
    state = record["State"]
    require(type(state.get("Version")) is int and state["Version"] == 1 and isinstance(state.get("Endpoints"), dict),
            "invalid CNI journal state")
    return record


def _endpoint_key(uid):
    endpoint = f"{NETWORK}|{ATTACHMENT}|{uid}"
    return f"{NETWORK}|{ATTACHMENT}|{endpoint}", endpoint


def _host_veth_name(key):
    # Mirror the product's FNV-1a naming rule (network_backend.go), not
    # the container-side interface name net1.
    def fnv(value):
        digest = 2166136261
        for byte in value.encode("utf-8"):
            digest = ((digest ^ byte) * 16777619) & 0xffffffff
        return digest
    return "evp" + (f"{fnv(key):08x}{fnv(key + '-alt'):08x}")[:12]


def _lsp_name(uid):
    _, endpoint = _endpoint_key(uid)
    return "-".join(("net1", NETWORK, ATTACHMENT, re.sub(r"[^a-z0-9-]", "", endpoint.lower())))[:63]


def _ack(record, *, endpoint, worker, uid, state):
    key, endpoint_id = _endpoint_key(uid)
    matches = [item for item in record["State"]["Endpoints"].values() if item["Identity"].get("workload_uid") == uid]
    require(len(matches) == 1 and record["State"]["Endpoints"].get(key) == matches[0], "missing/duplicate exact CNI ACK")
    ack = matches[0]
    ident, runtime, attachment, spec, receipt = (ack[k] for k in ("Identity", "Runtime", "Attachment", "Spec", "Receipt"))
    require(ack.get("State") == state and ident.get("endpoint_id") == endpoint_id and
            ident.get("network_id") == NETWORK and ident.get("attachment_id") == ATTACHMENT,
            "CNI ACK identity or state mismatch")
    container = token(runtime.get("container_id"), r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", "sandbox container ID")
    require(runtime.get("if_name") == "net1" and isinstance(runtime.get("netns_path"), str) and
            runtime["netns_path"].startswith("/") and ident.get("incarnation") == container,
            "CNI runtime incarnation mismatch")
    require(attachment.get("logical_switch") == NETWORK and attachment.get("ovs_interface_name") == "net1" and
            attachment.get("static_ip_cidr") == endpoint.cidr and attachment.get("static_mac") == endpoint.mac,
            "CNI attachment expectation mismatch")
    require(spec.get("ID") == endpoint_id and spec.get("NetworkID") == NETWORK and spec.get("AttachmentID") == ATTACHMENT and
            spec.get("Incarnation") == container and spec.get("Workload") == {"Kind": "pod", "UID": uid,
                "Name": endpoint.name, "Namespace": NAMESPACE, "NodeName": worker["name"]} and
            spec.get("LogicalSwitch") == NETWORK and spec.get("LogicalSwitchPort") == _lsp_name(uid) and
            spec.get("OVSInterfaceName") == _host_veth_name(key) and spec.get("MACAddress") == endpoint.mac and spec.get("IPAddresses") == [endpoint.cidr],
            "CNI endpoint spec mismatch")
    for field in ("SwitchUUID", "LSPUUID", "InterfaceUUID", "PortUUID", "BridgeUUID"):
        canonical_uuid(receipt.get(field), field)
    for field in ("HostIfIndex", "NetNSDevice", "NetNSInode"):
        require(type(receipt.get(field)) is int and receipt[field] > 0, f"invalid CNI receipt {field}")
    admission = ack["Admission"]
    require(admission.get("ContainerID") == container and admission.get("PodUID") == uid and
            all(type(admission.get(f)) is int and admission[f] == receipt[f] for f in ("NetNSDevice", "NetNSInode")),
            "CNI admission/receipt mismatch")
    processes = admission.get("Processes")
    require(isinstance(processes, list) and len(processes) in (3, 4) and admission.get("Caller") == processes[0],
            "CNI admission chain missing")
    pids = set()
    for process in processes:
        pid = process.get("PID")
        require(type(pid) is int and pid > 0 and pid not in pids and process.get("BootID") == worker["cniDomain"]["BootID"],
                "invalid CNI admission process identity")
        pids.add(pid)
        token(process.get("StartTicks"), r"[1-9][0-9]*", "CNI process start ticks")
        token(process.get("ExecutableSHA256"), r"[0-9a-f]{64}", "CNI process hash")
    created, verified, deadline = (_timestamp(ack[k]) for k in ("CreatedAt", "VerifiedAt", "VerifyBy"))
    require(created <= verified <= deadline and 0 < (deadline - created).total_seconds() <= 120,
            "CNI activation acknowledgement outside creation window")
    result = ack["Result"]
    require(isinstance(runtime.get("cni_version"), str) and runtime["cni_version"] and
            result.get("cni_version") == runtime["cni_version"] and result.get("interfaces") == [
                {"name": "net1", "mac": endpoint.mac, "sandbox": runtime["netns_path"]}],
            "CNI result interface mismatch")
    ips = result.get("ips")
    require(isinstance(ips, list) and len(ips) == 1 and ips[0].get("address") == endpoint.cidr and
            type(ips[0].get("interface", 0)) is int and ips[0].get("interface", 0) == 0,
            "CNI result IP mismatch")
    return ack


def _pod_uid(pod, endpoint, worker, owner):
    meta = pod["metadata"]
    uid = canonical_uuid(meta.get("uid"), "workload Pod")
    require(meta.get("name") == endpoint.name and meta.get("namespace") == NAMESPACE and
            meta.get("labels", {}).get("evpn.e2e/owner") == owner and not meta.get("deletionTimestamp") and
            pod["spec"].get("nodeName") == worker["name"] and any(
                c.get("type") == "Ready" and c.get("status") == "True" for c in pod.get("status", {}).get("conditions", [])),
            "workload Pod ownership, placement or readiness mismatch")
    attachments = json.loads(meta["annotations"]["k8s.v1.cni.cncf.io/network-status"])
    matches = [entry for entry in attachments if entry.get("interface") == "net1"]
    require(len(matches) == 1 and matches[0].get("ips") == [endpoint.ip] and
            matches[0].get("mac", endpoint.mac) == endpoint.mac, "Multus attachment identity mismatch")
    return uid


def _phase(payload, *, expected, roles):
    workers = {w["name"]: w for w in expected["workers"]}
    # The actual collector retains the complete Kubernetes namespace PodList.
    # Only the three fixed workload names participate in CNI lifecycle; a
    # foreign Pod with one of those names must still be rejected.
    document = payload["podList"]
    require(isinstance(document, dict) and document.get("kind") in ("PodList", "List") and not document.get("metadata", {}).get("continue") and isinstance(document.get("items"), list),
            "missing complete Kubernetes PodList")
    all_pods = _by_key(document["items"], lambda p: p["metadata"]["name"], "namespace Pod")
    pods = {name: pod for name, pod in all_pods.items() if name in {e.name for e in ENDPOINTS}}
    require(set(pods) == {e.name for e in roles} and set(payload["journals"]) == set(workers), "unexpected CNI phase membership")
    records = {name: _journal(payload["journals"][name], worker["cniDomain"]) for name, worker in workers.items()}
    nb_rows, sb_rows, ovs_rows, port_ids, switch_uuid = decode_phase_tables(payload, expected=expected)
    nb = _by_key(nb_rows, lambda p: p["name"], "NB LSP")
    sb = _by_key(sb_rows, lambda p: p["logicalPort"], "SB binding")
    ovs = {name: _by_key(rows, lambda p: p["uuid"], "OVS Interface") for name, rows in ovs_rows.items()}
    active = {}
    for endpoint in roles:
        worker = expected["workers"][endpoint.worker_index]
        uid = _pod_uid(pods[endpoint.name], endpoint, worker, expected["owner"])
        ack = _ack(records[worker["name"]], endpoint=endpoint, worker=worker, uid=uid, state="active")
        receipt = ack["Receipt"]
        lsp = _lsp_name(uid)
        ident = ack["Identity"]
        required_ids = {"evpn.framework/managed-by": "evpn-node-agent", "evpn.framework/endpoint-id": ident["endpoint_id"],
            "evpn.framework/network-id": NETWORK, "evpn.framework/attachment-id": ATTACHMENT,
            "evpn.framework/workload-uid": uid, "evpn.framework/incarnation": ident["incarnation"], "iface-id": lsp}
        require(nb.get(lsp, {}).get("uuid") == receipt["LSPUUID"] and nb[lsp].get("switchUUID") == receipt["SwitchUUID"] == switch_uuid and
                all(nb[lsp]["externalIDs"].get(k) == v for k, v in required_ids.items()) and
                nb[lsp]["addresses"] in ([f"{endpoint.mac} {endpoint.ip}"], [f"{endpoint.mac} {endpoint.cidr}"]),
                "CNI NB LSP ownership/address receipt mismatch")
        binding = sb.get(lsp, {})
        require(binding.get("up") is True and binding.get("chassisUUID") == worker["chassisUUID"], "CNI SB binding/chassis mismatch")
        canonical_uuid(binding.get("uuid"), "SB Port_Binding")
        iface = ovs[worker["name"]].get(receipt["InterfaceUUID"], {})
        require(iface.get("name") == ack["Spec"]["OVSInterfaceName"] and
                iface.get("workloadUID") == uid and iface.get("logicalPort") == lsp and
                iface.get("portUUID") == receipt["PortUUID"] and iface.get("bridgeUUID") == receipt["BridgeUUID"] and
                iface.get("portName") == ack["Spec"]["OVSInterfaceName"] and iface.get("portInterfaceCount") == 1 and
                iface.get("bridgeName") == "br-int" and type(iface.get("ofport")) is int and iface["ofport"] > 0 and
                iface.get("error") in (None, "") and all(iface["externalIDs"].get(k) == v for k, v in required_ids.items()),
                "CNI OVS Interface/Port/Bridge receipt mismatch")
        require(all(other == worker["name"] or all(row.get("workloadUID") != uid for row in rows.values())
                    for other, rows in ovs.items()), "endpoint present on wrong worker")
        active[endpoint.role] = {"uid": uid, "ack": ack, "binding": binding, "nb": nb[lsp], "interface": iface}
    require(len({value["uid"] for value in active.values()}) == len(active), "duplicate active Pod UID")
    for field in ("LSPUUID", "InterfaceUUID", "PortUUID"):
        require(len({value["ack"]["Receipt"][field] for value in active.values()}) == len(active), f"duplicate active {field}")
    require(len({value["binding"]["uuid"] for value in active.values()}) == len(active), "duplicate active SB binding")
    for name, record in records.items():
        expected_uids = {value["uid"] for role, value in active.items()
                         if expected["workers"][next(e.worker_index for e in roles if e.role == role)]["name"] == name}
        live = [ack["Identity"]["workload_uid"] for ack in record["State"]["Endpoints"].values() if ack["State"] != "deleted"]
        require(len(live) == len(expected_uids) and set(live) == expected_uids, "unexpected live/pending/quarantined CNI ACK")
    return active, records, nb, sb, ovs, port_ids


def validate_cni_lifecycle(observation, *, expected, run_identity):
    """C202: real workload identities, durable DEL/ADD, exact NB/SB/OVS and survivors.

    Traffic/route continuity and cleanup are still mandatory C001-C104/C010.
    The collector must obtain complete, successful scoped inventories; this
    validator cannot independently prove the provenance of those observations.
    """
    _bind(observation, expected, run_identity, CNI_SCHEMA)
    phases = observation.get("phases")
    require(isinstance(phases, dict) and set(phases) == {"before", "withdrawn", "restored"}, "missing CNI phases")
    all_roles = ENDPOINTS
    survivor_roles = tuple(e for e in ENDPOINTS if e.role != "a")
    before = _phase(phases["before"], expected=expected, roles=all_roles)
    withdrawn = _phase(phases["withdrawn"], expected=expected, roles=survivor_roles)
    restored = _phase(phases["restored"], expected=expected, roles=all_roles)
    old, new = before[0]["a"], restored[0]["a"]
    require(old["uid"] != new["uid"] and old["ack"]["Runtime"]["container_id"] != new["ack"]["Runtime"]["container_id"],
            "CNI restoration reused old Pod/sandbox identity")
    for field in ("LSPUUID", "InterfaceUUID", "PortUUID"):
        require(old["ack"]["Receipt"][field] != new["ack"]["Receipt"][field], f"CNI restoration reused old {field}")
    require(old["binding"]["uuid"] != new["binding"]["uuid"], "CNI restoration reused old SB binding")
    for role in ("survivor-a", "b"):
        require(before[0][role] == withdrawn[0][role] == restored[0][role], "survivor/sibling CNI ownership changed")
    for phase in (withdrawn, restored):
        _validate_deleted_endpoint(before, phase, expected=expected)
    for first, second in ((before, withdrawn), (withdrawn, restored)):
        _validate_cni_sequence(first, second, expected=expected)


def _validate_deleted_endpoint(before, phase, *, expected):
    a = expected["workers"][0]
    old = before[0]["a"]
    old_lsp = _lsp_name(old["uid"])
    deleted = _ack(phase[1][a["name"]], endpoint=ENDPOINTS[0], worker=a, uid=old["uid"], state="deleted")
    require(all(deleted.get(k) == old["ack"].get(k) for k in ("Identity", "Runtime", "Attachment", "Spec", "Receipt", "Admission")),
            "deleted CNI receipt differs from original ownership")
    require(old_lsp not in phase[2] and all(row.get("uuid") != old["ack"]["Receipt"]["LSPUUID"] and row["externalIDs"].get("evpn.framework/workload-uid") != old["uid"] for row in phase[2].values()) and
            old_lsp not in phase[3] and all(row.get("uuid") != old["binding"]["uuid"] for row in phase[3].values()) and
            all(row.get("workloadUID") != old["uid"] and row.get("uuid") != old["ack"]["Receipt"]["InterfaceUUID"] and
                row.get("portUUID") != old["ack"]["Receipt"]["PortUUID"] for rows in phase[4].values() for row in rows.values()),
            "deleted endpoint remains in NB/SB/OVS inventory")
    require(all(old["ack"]["Receipt"]["PortUUID"] not in ports for ports in phase[5].values()),
            "deleted endpoint OVS Port UUID remains")


def _validate_cni_sequence(first, second, *, expected):
    for i, worker in enumerate(expected["workers"]):
        name = worker["name"]
        prev, current = first[1][name]["Sequence"], second[1][name]["Sequence"]
        require(current >= prev and (i != 0 or current > prev), "CNI journal sequence did not advance or rolled back")


def validate_cni_withdrawal(before, withdrawn, *, expected, run_identity):
    """Require durable DEL and absence before authorizing a subsequent ADD."""
    validate_deployment_identity(expected, run_identity=run_identity)
    first = _phase(before, expected=expected, roles=ENDPOINTS)
    second = _phase(withdrawn, expected=expected, roles=tuple(e for e in ENDPOINTS if e.role != "a"))
    for role in ("survivor-a", "b"):
        require(first[0][role] == second[0][role], "survivor/sibling CNI ownership changed")
    _validate_deleted_endpoint(first, second, expected=expected)
    _validate_cni_sequence(first, second, expected=expected)


def validate_cni_phase(payload, *, expected, run_identity, phase):
    """Validate complete phase evidence before a common lifecycle transition."""
    validate_deployment_identity(expected, run_identity=run_identity)
    require(phase in ("before", "withdrawn", "restored"), "invalid CNI phase")
    roles = tuple(e for e in ENDPOINTS if phase != "withdrawn" or e.role != "a")
    return _phase(payload, expected=expected, roles=roles)[0]

def read_case_artifact(*, evidence_dir, run_identity, contract_id, observation=None):
    """Live and archived case readers share the authoritative semantic validators."""
    from profiles.kubernetes_multi_vtep.profile import DEPLOYMENT_ARTIFACT
    choices = {"TSV2-C201": (OPERATOR_ARTIFACT, validate_operator_reconciliation),
               "TSV2-C202": (CNI_ARTIFACT, validate_cni_lifecycle)}
    require(contract_id in choices, "unsupported Kubernetes contract")
    name, validate = choices[contract_id]
    directory = Path(evidence_dir)
    paths = [directory / item for item in (DEPLOYMENT_ARTIFACT, name)]
    require(all(path.is_file() and not path.is_symlink() for path in paths),
              "missing or unsafe Kubernetes case/deployment artifact")
    expected, persisted = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    if observation is not None:
        require(json.dumps(persisted, sort_keys=True) == json.dumps(observation, sort_keys=True),
                "persisted Kubernetes case observations differ from suite evidence")
    validate(persisted, expected=expected, run_identity=run_identity)
    return {"observations": persisted, "evidence": [name, DEPLOYMENT_ARTIFACT]}


def endpoint_projection(identity, *, role):
    """Project real CNI receipt identity without inventing policy revisions."""
    from profiles.kubernetes_multi_vtep.profile import endpoint_for_role
    endpoint = endpoint_for_role(role)
    ack = identity["ack"]
    return {"role": role, "endpointID": ack["Identity"]["endpoint_id"],
            "macAddress": endpoint.mac, "ipAddress": endpoint.ip,
            "attachmentID": ack["Identity"]["attachment_id"],
            "logicalSwitchPort": ack["Spec"]["LogicalSwitchPort"],
            "logicalSwitchPortUUID": ack["Receipt"]["LSPUUID"],
            "podUID": identity["uid"], "sandboxID": ack["Runtime"]["container_id"]}


def lifecycle_transition(observation, *, expected, run_identity):
    validate_cni_lifecycle(observation, expected=expected, run_identity=run_identity)
    phases = observation["phases"]
    return {phase: {role: endpoint_projection(identity, role=role) for role, identity in
            validate_cni_phase(phases[phase], expected=expected, run_identity=run_identity, phase=phase).items()}
            for phase in ("before", "withdrawn", "restored")}


def read_lifecycle_transition(*, evidence_dir, run_identity):
    from profiles.kubernetes_multi_vtep.profile import DEPLOYMENT_ARTIFACT
    require(evidence_dir is not None and run_identity, "missing independent CNI lifecycle evidence directory/run")
    directory = Path(evidence_dir)
    def read(name):
        path = directory / name
        require(path.is_file() and not path.is_symlink(), "missing or unsafe CNI lifecycle artifact: " + name)
        return json.loads(path.read_text(encoding="utf-8"))
    expected = read(DEPLOYMENT_ARTIFACT)
    phases = {phase: read(f"k8s-cni-phase-{phase}.json") for phase in ("before", "withdrawn", "restored")}
    observation = {"schema": CNI_SCHEMA, "profileID": PROFILE_ID, "runIdentity": run_identity, "phases": phases}
    if (directory / CNI_ARTIFACT).exists() or (directory / CNI_ARTIFACT).is_symlink():
        require(read(CNI_ARTIFACT) == observation, "C202 differs from raw CNI phases")
    return lifecycle_transition(observation, expected=expected, run_identity=run_identity)


def correlate_common_lifecycle(payload, transition):
    """Bind common route/ownership proof to real CNI identities, not roles alone."""
    require("policyRevision" not in payload and "attachmentGeneration" not in payload,
            "Kubernetes lifecycle cannot use Standalone policy counters")
    require(payload.get("cniTransition") == transition, "CNI transition differs from raw evidence")
    selected = payload["selectedEndpoint"]
    require(payload.get("selectedRouteReceiptIdentity") == {"speakerID": "speaker-a", "chassisID": "speaker-a"},
            "selected CNI speaker identity mismatch")
    for label, phase in (("before", "before"), ("withdrawn", "withdrawn"), ("after", "restored")):
        require(payload["unrelatedWitnesses"][label] == {"survivorCNI": transition[phase]["survivor-a"], "siblingCNI": transition[phase]["b"]},
                "CNI survivor witnesses differ from raw phases")
    require(selected.get("identityBefore") == transition["before"]["a"] and
            selected.get("identityAfter") == transition["restored"]["a"], "common selected identity differs from CNI transition")
    from core.suite_cases import _normalize_route_receipts
    paths = {}
    for phase in ("before", "withdrawn", "restored"):
        roles = transition[phase]
        receipts = _normalize_route_receipts(payload["routeReceiptsByPhase"][phase])
        require(len(receipts) == len(roles), "unexpected CNI export receipt membership")
        paths[phase] = {}
        for role, identity in roles.items():
            from profiles.kubernetes_multi_vtep.profile import endpoint_for_role
            speaker = "speaker-" + "ab"[endpoint_for_role(role).worker_index]
            matches = [r for r in receipts if r["endpoint"] == {"id": identity["endpointID"],
                       "mac": identity["macAddress"], "ip": identity["ipAddress"]} and
                       r["speakerID"] == r["chassisID"] == speaker]
            require(len(matches) == 1, "export receipt does not match CNI endpoint: " + role)
            paths[phase][role] = matches[0]["pathUUID"]
        from core.suite_cases import _collect_owned_path_ids
        require(_collect_owned_path_ids(payload["ownershipReceiptsByPhase"][phase]) == set(paths[phase].values()),
                "CNI export and durable ownership paths differ")
    require(paths["before"]["a"] == payload["withdrawnUUID"] and paths["restored"]["a"] == payload["readdedUUID"] and
            paths["before"]["a"] != paths["restored"]["a"] and paths["before"]["a"] not in paths["withdrawn"].values(),
            "selected CNI export identity did not transition")
    for role in ("b", "survivor-a"):
        require(paths["before"][role] == paths["withdrawn"][role] == paths["restored"][role],
                "preserved CNI export path changed: " + role)



def recovery_witnesses(restored, recovery, *, expected, run_identity):
    """Re-observe all active CNI identities after a Node-Agent restart."""
    first = validate_cni_phase(restored, expected=expected, run_identity=run_identity, phase="restored")
    second = validate_cni_phase(recovery, expected=expected, run_identity=run_identity, phase="restored")
    require(first == second, "CNI ownership changed after Node-Agent restart")
    for worker in expected["workers"]:
        name = worker["name"]
        old = _journal(restored["journals"][name], worker["cniDomain"])
        new = _journal(recovery["journals"][name], worker["cniDomain"])
        require(old["State"] == new["State"] and new["Sequence"] >= old["Sequence"],
                "CNI durable state changed or rolled back after Node-Agent restart")
    return {"survivorCNI": endpoint_projection(second["survivor-a"], role="survivor-a"),
            "siblingCNI": endpoint_projection(second["b"], role="b")}


def read_recovery_witnesses(*, evidence_dir, run_identity):
    from profiles.kubernetes_multi_vtep.profile import DEPLOYMENT_ARTIFACT
    require(evidence_dir is not None and run_identity, "missing Kubernetes recovery raw evidence directory")
    def read(name):
        path = Path(evidence_dir) / name
        require(path.is_file() and not path.is_symlink(), "missing or unsafe recovery CNI artifact: " + name)
        return json.loads(path.read_text(encoding="utf-8"))
    return recovery_witnesses(read("k8s-cni-phase-restored.json"), read("k8s-cni-phase-recovery.json"),
                              expected=read(DEPLOYMENT_ARTIFACT), run_identity=run_identity)
