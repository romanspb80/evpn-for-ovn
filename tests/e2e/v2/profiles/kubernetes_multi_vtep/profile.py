"""Kubernetes Multi-VTEP profile expectations, independent of collected case evidence.

The runtime ID stays unchanged until D41. No deployment is performed here.
"""
from core.suite_contracts import PROFILE_KUBERNETES_MULTI_VTEP
from dataclasses import dataclass
import re
import uuid

PROFILE_ID = PROFILE_KUBERNETES_MULTI_VTEP
CLI_NAME = "kubernetes-multi-vtep"
NAMESPACE = "evpn-system"
NETWORK = "tenant-a"
ATTACHMENT = "secondary"
VNI = 1000
ASN = 64512
REMOTE_VTEP = "198.18.30.4"
WORKER_VTEPS = ("198.18.30.2", "198.18.30.3")


@dataclass(frozen=True)
class EndpointExpectation:
    role: str
    worker_index: int
    name: str
    ip: str
    mac: str

    @property
    def cidr(self):
        return self.ip + "/24"


# Preserve the existing two-worker inventory addresses. A distinct survivor
# on A is required by C009, not supplied by the historical two-Pod runner.
ENDPOINTS = (
    EndpointExpectation("a", 0, "tenant-a-worker-a", "10.244.240.11", "02:00:00:00:00:11"),
    EndpointExpectation("b", 1, "tenant-a-worker-b", "10.244.240.12", "02:00:00:00:00:12"),
    EndpointExpectation("survivor-a", 0, "tenant-a-survivor-a", "10.244.240.13", "02:00:00:00:00:13"),
)
DEPLOYMENT_SCHEMA = "kubernetes-multi-vtep-deployment-identity-v1"
DEPLOYMENT_ARTIFACT = "k8s-deployment-identity.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_uuid(value, label):
    try:
        parsed = uuid.UUID(value)
        require(parsed.int != 0 and str(parsed) == value, f"invalid {label} UUID")
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError(f"invalid {label} UUID") from error
    return value


def token(value, pattern, label):
    require(isinstance(value, str) and re.fullmatch(pattern, value) is not None, f"invalid {label}")
    return value


def validate_deployment_identity(value, *, run_identity):
    """Validate setup-produced expectations; callers must supply the trusted run ID.

    This is not a D40 authorization or evidence of live resource ownership.
    Setup must obtain Node, chassis, installation and runtime-domain identities
    independently of case observations and protect the artifact at collection.
    """
    require(isinstance(value, dict) and value.get("schema") == DEPLOYMENT_SCHEMA,
            "missing Kubernetes deployment identity schema")
    token(run_identity, r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}", "expected run identity")
    require(value.get("runIdentity") == run_identity and value.get("profileID") == PROFILE_ID,
            "Kubernetes deployment run/profile mismatch")
    token(value.get("owner"), r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", "run owner label")
    canonical_uuid(value.get("installationUID"), "installation")
    canonical_uuid(value.get("clusterUID"), "cluster")
    require(value["installationUID"] != value["clusterUID"], "cluster and installation identities overlap")
    token(value.get("agentImage"), r"[A-Za-z0-9][A-Za-z0-9._:/@-]*", "agent image")
    workers = value.get("workers")
    require(isinstance(workers, list) and len(workers) == 2, "exactly two expected workers required")
    for i, worker in enumerate(workers):
        require(isinstance(worker, dict), "malformed worker identity")
        token(worker.get("name"), r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", "Node name")
        canonical_uuid(worker.get("nodeUID"), "Node")
        canonical_uuid(worker.get("chassisUUID"), "SB Chassis")
        token(worker.get("chassis"), r"[A-Za-z0-9][A-Za-z0-9_.-]*", "chassis")
        require(worker.get("vtep") == WORKER_VTEPS[i], "unexpected worker VTEP")
        domain = worker.get("cniDomain")
        require(isinstance(domain, dict) and set(domain) == {
            "InstallationUID", "NodeUID", "BootID", "NetworkNamespace", "ConfigDigest"},
            "incomplete expected CNI journal domain")
        require(domain["InstallationUID"] == value["installationUID"] and domain["NodeUID"] == worker["nodeUID"],
                "CNI domain installation/Node mismatch")
        canonical_uuid(domain["BootID"], "boot")
        token(domain["NetworkNamespace"], r"net:\[[1-9][0-9]*\]", "host netns")
        token(domain["ConfigDigest"], r"[0-9a-f]{64}", "CNI config digest")
    for key in ("name", "nodeUID", "chassisUUID", "chassis", "vtep"):
        require(len({worker[key] for worker in workers}) == 2, f"duplicate worker {key}")
    return value


# Source: deploy/operator/examples/two-worker/{export.json,frr.conf}.
# Kubernetes FRR uses an IPv4-address RD, unlike the Standalone FRR fixture.
REMOTE_IP = "10.244.240.30"
REMOTE_MAC = "02:00:00:00:00:30"
RT = f"{ASN}:{VNI}"


def build_control_plane_profile():
    """Fixed semantic expectations, never derived from observed RIB contents."""
    from core.suite_cases import (
        ControlPlaneProfile, ControlPlaneRouteExpectation, ControlPlaneSpeakerExpectation,
        CONTROL_PLANE_PHASE_BASELINE as baseline, CONTROL_PLANE_PHASE_ACTIVE as active,
        CONTROL_PLANE_PHASE_WITHDRAWN as withdrawn,
    )
    speakers = tuple(ControlPlaneSpeakerExpectation(s, s, REMOTE_VTEP, "ESTABLISHED", True, 25, 70)
                     for s in ("speaker-a", "speaker-b"))
    routes = []
    for endpoint in ENDPOINTS:
        speaker = speakers[endpoint.worker_index].speaker_id
        vtep = WORKER_VTEPS[endpoint.worker_index]
        phases = {baseline, active} if endpoint.role == "a" else {baseline, active, withdrawn}
        routes.append(ControlPlaneRouteExpectation(
            f"{endpoint.role}-endpoint", speaker, speaker, endpoint.mac, endpoint.ip,
            {"type": 1, "admin": vtep, "assigned": VNI}, None, RT, VNI, vtep,
            "vxlan", True, False, frozenset(phases)))
    for speaker in speakers:
        routes.append(ControlPlaneRouteExpectation(
            f"external-endpoint-on-{speaker.speaker_id[-1]}", speaker.speaker_id,
            speaker.chassis_id, REMOTE_MAC, REMOTE_IP,
            {"type": 1, "admin": REMOTE_VTEP, "assigned": VNI}, None, RT, VNI,
            REMOTE_VTEP, "vxlan", True, True, frozenset({active, withdrawn})))
    return ControlPlaneProfile(PROFILE_ID, speakers, tuple(routes))


def endpoint_for_role(role):
    matches = [endpoint for endpoint in ENDPOINTS if endpoint.role == role]
    require(len(matches) == 1, "unknown Kubernetes workload role")
    return matches[0]


def workload_objects(expected, *, run_identity, role):
    """Create-only NAD and Pod specifications. No kubectl or mutation here."""
    import json
    validate_deployment_identity(expected, run_identity=run_identity)
    endpoint = endpoint_for_role(role)
    node = expected["workers"][endpoint.worker_index]["name"]
    metadata = {"name": endpoint.name, "namespace": NAMESPACE,
                "labels": {"evpn.e2e/owner": expected["owner"]}}
    config = {"cniVersion": "1.0.0", "name": endpoint.name, "type": "evpn-cni",
              "nodeAgentSocket": "/run/evpn-node-agent/agent.sock", "networkID": NETWORK,
              "attachmentID": ATTACHMENT, "logicalSwitch": NETWORK,
              "ipAddress": endpoint.cidr, "macAddress": endpoint.mac, "creationIdentity": True}
    # The historical inventory fixture uses the same run-built image for clients.
    nad = {"apiVersion": "k8s.cni.cncf.io/v1", "kind": "NetworkAttachmentDefinition",
           "metadata": metadata, "spec": {"config": json.dumps(config, separators=(",", ":"))}}
    pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {**metadata,
           "annotations": {"k8s.v1.cni.cncf.io/networks": endpoint.name}},
           "spec": {"nodeName": node, "containers": [{"name": "client", "image": expected["agentImage"],
                     "imagePullPolicy": "Never", "securityContext": {"capabilities": {"add": ["NET_RAW", "NET_ADMIN"]}},
                     "command": ["/bin/sh", "-c", "sleep infinity"]}]}}
    return nad, pod


def build_lifecycle_profile():
    from core.suite_cases import (LifecycleProfile, LifecycleEndpointDescriptor,
                                  CONTROL_PLANE_PHASE_ACTIVE as active,
                                  CONTROL_PLANE_PHASE_WITHDRAWN as withdrawn)
    a = endpoint_for_role("a")
    return LifecycleProfile(PROFILE_ID, LifecycleEndpointDescriptor(a.role, a.mac, a.ip, "speaker-a", "speaker-a"),
        "a-endpoint", ("survivor-a-endpoint", "external-endpoint-on-a"),
        ("b-endpoint", "external-endpoint-on-b"), ("survivorCNI", "siblingCNI"),
        {withdrawn: ("b-to-survivor-a-geneve", "survivor-a-to-external-vxlan", "external-to-survivor-a-vxlan",
                     "b-to-external-vxlan", "external-to-b-vxlan"),
         active: ("a-to-b-geneve", "b-to-a-geneve", "a-to-external-vxlan", "external-to-a-vxlan",
                  "b-to-external-vxlan", "external-to-b-vxlan")},
        policy_contract=None, imported_route_ids=("external-endpoint-on-a", "external-endpoint-on-b"))


def build_recovery_profile():
    from core.suite_cases import RecoveryProfile
    return RecoveryProfile(PROFILE_ID, "speaker-a", ("a-to-external-vxlan", "external-to-a-vxlan",
                           "b-to-external-vxlan", "external-to-b-vxlan"),
                           ("siblingPid", "siblingRunning", "siblingImportStatus"),
                           ("survivorCNI", "siblingCNI"), "/usr/local/bin/evpn-node-agent")


def build_owned_state_profile(expected, *, run_identity):
    from core.suite_cases import (OwnedStateProfile, OwnedStateChassisExpectation, OwnedStateUnrelatedWitness,
                                  CONTROL_PLANE_PHASE_ACTIVE as active)
    validate_deployment_identity(expected, run_identity=run_identity)
    chassis = []
    for i, worker in enumerate(expected["workers"]):
        speaker = "speaker-" + "ab"[i]
        witnesses = tuple(OwnedStateUnrelatedWitness(f"{speaker}-{endpoint.role}-{kind}", kind,
                         mac=endpoint.mac, ip=endpoint.ip, remote_vtep=REMOTE_VTEP)
                         for endpoint in ENDPOINTS if endpoint.worker_index != i
                         for kind in ("fdb_absent", "neighbor_absent", "journal_mac_absent"))
        chassis.append(OwnedStateChassisExpectation(
            chassis_key=speaker, expected_chassis_identity=worker["chassis"], network_id=NETWORK,
            local_vtep=worker["vtep"], remote_vtep=REMOTE_VTEP, endpoint_mac=REMOTE_MAC, endpoint_ip=REMOTE_IP,
            vni=VNI, state_bridge="evpnbr1000", state_vxlan_device="evpnvx1000",
            ownership_journal_identity="/var/lib/evpn-worker/import/receipts-v1/journal.json",
            expected_native_tunnel_type="vxlan",
            expected_native_tunnel_options={"local_ip": "flow", "remote_ip": "flow", "key": "flow", "dst_port": "4789"},
            expected_native_tunnel_bridge="br-int", unrelated_state_witnesses=witnesses,
            phases=frozenset({active}), expected_bgp_peer_address=REMOTE_VTEP,
            expected_route_next_hop=REMOTE_VTEP, expected_sb_chassis_uuid=worker["chassisUUID"]))
    return OwnedStateProfile(PROFILE_ID, tuple(chassis))
