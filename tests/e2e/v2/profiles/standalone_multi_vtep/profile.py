"""Semantic expectations for standalone-multi-vtep."""

from core.suite_contracts import PROFILE_STANDALONE_MULTI_VTEP
from dataclasses import replace
from typing import Any, Mapping
import uuid
from infrastructure.standalone_runtime import LabError, require
from core.suite_cases import (
    CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_WITHDRAWN,
    ControlPlaneProfile, ControlPlaneRouteExpectation, ControlPlaneSpeakerExpectation,
    OwnedStateChassisExpectation, OwnedStateProfile, OwnedStateUnrelatedWitness,
    ForwardingCaptureVantage, ForwardingPathDescriptor, ForwardingProfile,
    LifecycleEndpointDescriptor, LifecyclePolicyContract, LifecycleProfile,
    RecoveryProfile, deployment_chassis_identities,
)

PROFILE_ID = PROFILE_STANDALONE_MULTI_VTEP
CLI_NAME = 'standalone-multi-vtep'

OVN_A = "clab-evpn-standalone-multi-vtep-ovn-a"

OVN_B = "clab-evpn-standalone-multi-vtep-ovn-b"

EXTERNAL = "clab-evpn-standalone-multi-vtep-external"

# Native OVN Geneve uses the inter-chassis link, not EVPN VTEP addresses.
GENEVE_A_IP = "198.18.11.2"

GENEVE_B_IP = "198.18.11.3"

MULTI_VTEP_CAPTURE_TARGETS = {
    "ovn-a-vxlan": (OVN_A, "eth1", "udp port 4789"),
    "ovn-b-vxlan": (OVN_B, "eth1", "udp port 4789"),
    "external-a-vxlan": (EXTERNAL, "eth1", "udp port 4789"),
    "external-b-vxlan": (EXTERNAL, "eth2", "udp port 4789"),
    "ovn-a-geneve": (OVN_A, "eth2", "udp port 6081"),
    "ovn-b-geneve": (OVN_B, "eth2", "udp port 6081"),
}

def multi_vtep_geneve_endpoints(chassis_key):
    if chassis_key == "speaker-a":
        return GENEVE_A_IP, GENEVE_B_IP
    if chassis_key == "speaker-b":
        return GENEVE_B_IP, GENEVE_A_IP
    raise LabError(f"unsupported Multi-VTEP Geneve chassis: {chassis_key}")

BASE_A = "/run/evpn-node-agent/multi-vtep-a"

BASE_B = "/run/evpn-node-agent/multi-vtep-b"

RT = "64512:1000"

VNI = 1000

# External FRR RD is explicitly configured, independent of router ID/next hop.
EXTERNAL_RD_ASN = 64512

EXTERNAL_RD_ASSIGNED = 1000

LOCAL_A = {"mac": "02:00:00:fb:00:0a", "ip": "10.200.1.10", "vtep": "198.18.10.2"}

SURVIVOR_A = {"mac": "02:00:00:fb:00:0b", "ip": "10.200.1.11", "vtep": "198.18.10.2"}

LOCAL_B = {"mac": "02:00:00:fb:00:14", "ip": "10.200.1.20", "vtep": "198.18.20.2"}

REMOTE_EXT = {"mac": "02:00:00:fb:00:65", "ip": "10.200.1.101"}

def validate_standalone_multi_vtep_geneve_context(
    context: Mapping[str, Mapping[str, Any]], *, survivor: bool = False,
) -> dict[str, dict[str, Any]]:
    """Validate the in-memory SBDB observation without querying the runtime.

    This checks shape and mutual consistency, not authenticity or freshness.
    The UUIDs are observations of SBDB state, not decoded packet fields.
    """
    require(type(survivor) is bool, "Standalone Multi-VTEP Geneve survivor selector is malformed")
    require(isinstance(context, Mapping) and set(context) == {"a-to-b-geneve", "b-to-a-geneve"},
            "Standalone Multi-VTEP Geneve context must contain both directional observations")
    port_a = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
    fields = {"tunnelKey", "datapathUUID", "sourceLogicalPort", "destinationLogicalPort",
              "sourcePortBindingUUID", "destinationPortBindingUUID"}
    result = {}
    for path_id, source, destination in (("a-to-b-geneve", port_a, "multi-vtep-local-b"),
                                         ("b-to-a-geneve", "multi-vtep-local-b", port_a)):
        entry = context[path_id]
        require(isinstance(entry, Mapping) and set(entry) == fields,
                f"Standalone Multi-VTEP Geneve context fields are malformed: {path_id}")
        key = entry["tunnelKey"]
        require(type(key) is int and 0 < key <= 0xffffff,
                f"Standalone Multi-VTEP Geneve tunnel key is invalid: {path_id}")
        require(entry["sourceLogicalPort"] == source and entry["destinationLogicalPort"] == destination,
                f"Standalone Multi-VTEP Geneve context logical ports differ from selected endpoints: {path_id}")
        for field in ("datapathUUID", "sourcePortBindingUUID", "destinationPortBindingUUID"):
            value = entry[field]
            try:
                valid = isinstance(value, str) and str(uuid.UUID(value)) == value and uuid.UUID(value).int != 0
            except ValueError:
                valid = False
            require(valid, f"Standalone Multi-VTEP Geneve context UUID is invalid: {path_id}/{field}")
        require(entry["sourcePortBindingUUID"] != entry["destinationPortBindingUUID"],
                f"Standalone Multi-VTEP Geneve context port bindings are not distinct: {path_id}")
        result[path_id] = dict(entry)
    forward, reverse = result["a-to-b-geneve"], result["b-to-a-geneve"]
    require(forward["tunnelKey"] == reverse["tunnelKey"] and forward["datapathUUID"] == reverse["datapathUUID"]
            and forward["sourcePortBindingUUID"] == reverse["destinationPortBindingUUID"]
            and forward["destinationPortBindingUUID"] == reverse["sourcePortBindingUUID"],
            "Standalone Multi-VTEP Geneve context directional observations disagree")
    return result

def build_standalone_multi_vtep_control_plane_profile() -> ControlPlaneProfile:
    return ControlPlaneProfile(
        profile_id=PROFILE_STANDALONE_MULTI_VTEP,
        speakers=(
            ControlPlaneSpeakerExpectation(
                speaker_id="speaker-a",
                chassis_id="speaker-a",
                expected_peer="198.18.10.4",
                expected_session_state="ESTABLISHED",
                require_evpn_family=True,
                expected_afi=25,
                expected_safi=70,
            ),
            ControlPlaneSpeakerExpectation(
                speaker_id="speaker-b",
                chassis_id="speaker-b",
                expected_peer="198.18.20.4",
                expected_session_state="ESTABLISHED",
                require_evpn_family=True,
                expected_afi=25,
                expected_safi=70,
            ),
        ),
        routes=(
            ControlPlaneRouteExpectation(
                route_id="local-a-endpoint",
                speaker_id="speaker-a",
                chassis_id="speaker-a",
                expected_mac=LOCAL_A["mac"],
                expected_ip=LOCAL_A["ip"],
                expected_rd={"type": 1, "admin": LOCAL_A["vtep"], "assigned": VNI},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=LOCAL_A["vtep"],
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=False,
                phases=frozenset({CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_ACTIVE}),
            ),
            ControlPlaneRouteExpectation(
                route_id="survivor-a-endpoint",
                speaker_id="speaker-a",
                chassis_id="speaker-a",
                expected_mac=SURVIVOR_A["mac"],
                expected_ip=SURVIVOR_A["ip"],
                expected_rd={"type": 1, "admin": SURVIVOR_A["vtep"], "assigned": VNI},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=SURVIVOR_A["vtep"],
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=False,
                phases=frozenset({
                    CONTROL_PLANE_PHASE_BASELINE,
                    CONTROL_PLANE_PHASE_ACTIVE,
                    CONTROL_PLANE_PHASE_WITHDRAWN,
                }),
            ),
            ControlPlaneRouteExpectation(
                route_id="local-b-endpoint",
                speaker_id="speaker-b",
                chassis_id="speaker-b",
                expected_mac=LOCAL_B["mac"],
                expected_ip=LOCAL_B["ip"],
                expected_rd={"type": 1, "admin": LOCAL_B["vtep"], "assigned": VNI},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=LOCAL_B["vtep"],
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=False,
                phases=frozenset({
                    CONTROL_PLANE_PHASE_BASELINE,
                    CONTROL_PLANE_PHASE_ACTIVE,
                    CONTROL_PLANE_PHASE_WITHDRAWN,
                }),
            ),
            ControlPlaneRouteExpectation(
                route_id="external-endpoint-on-a",
                speaker_id="speaker-a",
                chassis_id="speaker-a",
                expected_mac=REMOTE_EXT["mac"],
                expected_ip=REMOTE_EXT["ip"],
                expected_rd={"type": 0, "admin": EXTERNAL_RD_ASN, "assigned": EXTERNAL_RD_ASSIGNED},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop="198.18.10.4",
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=True,
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN}),
            ),
            ControlPlaneRouteExpectation(
                route_id="external-endpoint-on-b",
                speaker_id="speaker-b",
                chassis_id="speaker-b",
                expected_mac=REMOTE_EXT["mac"],
                expected_ip=REMOTE_EXT["ip"],
                expected_rd={"type": 0, "admin": EXTERNAL_RD_ASN, "assigned": EXTERNAL_RD_ASSIGNED},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop="198.18.10.4",
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=True,
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN}),
            ),
        ),
    )

def build_standalone_multi_vtep_owned_state_profile(runtime) -> OwnedStateProfile:
    identities = deployment_chassis_identities(
        runtime.load_ownership_receipt(), ('speaker-a', 'speaker-b'),
        run_identity=runtime.run_identity if runtime.execute else None,
    )
    return OwnedStateProfile(
        profile_id=PROFILE_STANDALONE_MULTI_VTEP,
        chassis=(
            OwnedStateChassisExpectation(
                chassis_key="speaker-a",
                expected_chassis_identity=identities["speaker-a"]["systemID"],
                expected_sb_chassis_uuid=identities["speaker-a"]["sbUUID"],
                network_id="multi-vtep-ext",
                local_vtep=LOCAL_A["vtep"],
                remote_vtep="198.18.10.4",
                endpoint_mac=REMOTE_EXT["mac"],
                endpoint_ip=REMOTE_EXT["ip"],
                vni=VNI,
                state_bridge="evpnbr1000",
                state_vxlan_device="evpnvx1000",
                ownership_journal_identity=f"{BASE_A}/import-receipts/receipts-v1/journal.json",
                expected_native_tunnel_type="vxlan",
                expected_native_tunnel_options={
                    "local_ip": "flow",
                    "remote_ip": "flow",
                    "key": "flow",
                    "dst_port": "4789",
                },
                expected_native_tunnel_bridge="br-int",
                expected_bgp_peer_address="198.18.10.4",
                expected_route_next_hop="198.18.10.4",
                unrelated_state_witnesses=(
                    OwnedStateUnrelatedWitness(
                        witness_id="speaker-a-local-b-fdb-absent",
                        witness_type="fdb_absent",
                        mac=LOCAL_B["mac"],
                        remote_vtep="198.18.10.4",
                    ),
                    OwnedStateUnrelatedWitness(
                        witness_id="speaker-a-local-b-neighbor-absent",
                        witness_type="neighbor_absent",
                        ip=LOCAL_B["ip"],
                        mac=LOCAL_B["mac"],
                    ),
                ),
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
            ),
            OwnedStateChassisExpectation(
                chassis_key="speaker-b",
                expected_chassis_identity=identities["speaker-b"]["systemID"],
                expected_sb_chassis_uuid=identities["speaker-b"]["sbUUID"],
                network_id="multi-vtep-ext",
                local_vtep=LOCAL_B["vtep"],
                remote_vtep="198.18.10.4",
                endpoint_mac=REMOTE_EXT["mac"],
                endpoint_ip=REMOTE_EXT["ip"],
                vni=VNI,
                state_bridge="evpnbr1000",
                state_vxlan_device="evpnvx1000",
                ownership_journal_identity=f"{BASE_B}/import-receipts/receipts-v1/journal.json",
                expected_native_tunnel_type="vxlan",
                expected_native_tunnel_options={
                    "local_ip": "flow",
                    "remote_ip": "flow",
                    "key": "flow",
                    "dst_port": "4789",
                },
                expected_native_tunnel_bridge="br-int",
                expected_bgp_peer_address="198.18.20.4",
                expected_route_next_hop="198.18.10.4",
                unrelated_state_witnesses=(
                    OwnedStateUnrelatedWitness(
                        witness_id="speaker-b-local-a-fdb-absent",
                        witness_type="fdb_absent",
                        mac=LOCAL_A["mac"],
                        remote_vtep="198.18.10.4",
                    ),
                    OwnedStateUnrelatedWitness(
                        witness_id="speaker-b-local-a-neighbor-absent",
                        witness_type="neighbor_absent",
                        ip=LOCAL_A["ip"],
                        mac=LOCAL_A["mac"],
                    ),
                    OwnedStateUnrelatedWitness(
                        witness_id="speaker-b-survivor-a-neighbor-absent",
                        witness_type="neighbor_absent",
                        ip=SURVIVOR_A["ip"],
                        mac=SURVIVOR_A["mac"],
                    ),
                ),
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
            ),
        ),
    )

def build_standalone_multi_vtep_forwarding_profile(
    geneve_by_path: Mapping[str, Mapping[str, Any]] | None = None,
) -> ForwardingProfile:
    raw_geneve = dict(geneve_by_path or {})

    def geneve_expectation(path_id: str, *, src_lsp: str, dst_lsp: str) -> Mapping[str, Any]:
        context = raw_geneve.get(path_id) if isinstance(raw_geneve.get(path_id), Mapping) else {}
        tunnel_key = context.get("tunnelKey", "present")
        return {
            "tunnelKey": tunnel_key,
            "datapathUUID": "unqualified",
            "sourceLogicalPort": src_lsp,
            "destinationLogicalPort": dst_lsp,
            "sourcePortBindingUUID": "unqualified",
            "destinationPortBindingUUID": "unqualified",
        }

    geneve_by_path = {
        "a-to-b-geneve": geneve_expectation(
            "a-to-b-geneve",
            src_lsp="multi-vtep-local-a",
            dst_lsp="multi-vtep-local-b",
        ),
        "b-to-a-geneve": geneve_expectation(
            "b-to-a-geneve",
            src_lsp="multi-vtep-local-b",
            dst_lsp="multi-vtep-local-a",
        ),
    }
    return ForwardingProfile(
        profile_id=PROFILE_STANDALONE_MULTI_VTEP,
        captures=tuple(ForwardingCaptureVantage(vantage_id=name, capture_filter=target[2])
                       for name, target in MULTI_VTEP_CAPTURE_TARGETS.items()),
        paths=(
            ForwardingPathDescriptor(
                path_id="a-to-b-geneve",
                source_endpoint="multi-vtep-local-endpoint-a",
                destination_endpoint="multi-vtep-local-endpoint-b",
                source_workload_mac=LOCAL_A["mac"],
                source_workload_ip=LOCAL_A["ip"],
                destination_workload_mac=LOCAL_B["mac"],
                destination_workload_ip=LOCAL_B["ip"],
                source_chassis="speaker-a",
                destination_identity="speaker-b",
                expected_outer_sources=(GENEVE_A_IP,),
                expected_outer_destinations=(GENEVE_B_IP,),
                expected_encapsulation="geneve",
                expected_vxlan_vni=None,
                expected_geneve_context=geneve_by_path["a-to-b-geneve"],
                required_capture_vantages=("ovn-a-geneve", "ovn-b-geneve"),
                required_counter_chassis="speaker-a",
                required_counter_directions=("rx", "tx"),
                traffic_direction="east-west",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="b-to-a-geneve",
                source_endpoint="multi-vtep-local-endpoint-b",
                destination_endpoint="multi-vtep-local-endpoint-a",
                source_workload_mac=LOCAL_B["mac"],
                source_workload_ip=LOCAL_B["ip"],
                destination_workload_mac=LOCAL_A["mac"],
                destination_workload_ip=LOCAL_A["ip"],
                source_chassis="speaker-b",
                destination_identity="speaker-a",
                expected_outer_sources=(GENEVE_B_IP,),
                expected_outer_destinations=(GENEVE_A_IP,),
                expected_encapsulation="geneve",
                expected_vxlan_vni=None,
                expected_geneve_context=geneve_by_path["b-to-a-geneve"],
                required_capture_vantages=("ovn-a-geneve", "ovn-b-geneve"),
                required_counter_chassis="speaker-b",
                required_counter_directions=("rx", "tx"),
                traffic_direction="east-west",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="a-to-external-vxlan",
                source_endpoint="multi-vtep-local-endpoint-a",
                destination_endpoint="multi-vtep-external-endpoint",
                source_workload_mac=LOCAL_A["mac"],
                source_workload_ip=LOCAL_A["ip"],
                destination_workload_mac=REMOTE_EXT["mac"],
                destination_workload_ip=REMOTE_EXT["ip"],
                source_chassis="speaker-a",
                destination_identity="198.18.10.4",
                expected_outer_sources=(LOCAL_A["vtep"],),
                expected_outer_destinations=("198.18.10.4",),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-a-vxlan", "external-a-vxlan"),
                required_counter_chassis="speaker-a",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-remote",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="external-to-a-vxlan",
                source_endpoint="multi-vtep-external-endpoint",
                destination_endpoint="multi-vtep-local-endpoint-a",
                source_workload_mac=REMOTE_EXT["mac"],
                source_workload_ip=REMOTE_EXT["ip"],
                destination_workload_mac=LOCAL_A["mac"],
                destination_workload_ip=LOCAL_A["ip"],
                source_chassis="speaker-a",
                destination_identity=LOCAL_A["vtep"],
                expected_outer_sources=("198.18.10.4",),
                expected_outer_destinations=(LOCAL_A["vtep"],),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-a-vxlan", "external-a-vxlan"),
                required_counter_chassis="speaker-a",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-local",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="b-to-external-vxlan",
                source_endpoint="multi-vtep-local-endpoint-b",
                destination_endpoint="multi-vtep-external-endpoint",
                source_workload_mac=LOCAL_B["mac"],
                source_workload_ip=LOCAL_B["ip"],
                destination_workload_mac=REMOTE_EXT["mac"],
                destination_workload_ip=REMOTE_EXT["ip"],
                source_chassis="speaker-b",
                destination_identity="198.18.10.4",
                expected_outer_sources=(LOCAL_B["vtep"],),
                expected_outer_destinations=("198.18.10.4",),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-b-vxlan", "external-b-vxlan"),
                required_counter_chassis="speaker-b",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-remote",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="external-to-b-vxlan",
                source_endpoint="multi-vtep-external-endpoint",
                destination_endpoint="multi-vtep-local-endpoint-b",
                source_workload_mac=REMOTE_EXT["mac"],
                source_workload_ip=REMOTE_EXT["ip"],
                destination_workload_mac=LOCAL_B["mac"],
                destination_workload_ip=LOCAL_B["ip"],
                source_chassis="speaker-b",
                destination_identity=LOCAL_B["vtep"],
                expected_outer_sources=("198.18.10.4",),
                expected_outer_destinations=(LOCAL_B["vtep"],),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-b-vxlan", "external-b-vxlan"),
                required_counter_chassis="speaker-b",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-local",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
        ),
    )

def build_standalone_multi_vtep_phase_forwarding_profile(context, *, phase, required_paths):
    """Construct the expected paths from topology and validated SBDB context."""
    withdrawn = phase == CONTROL_PLANE_PHASE_WITHDRAWN
    require(phase in {CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN},
            "invalid Multi-VTEP forwarding phase")
    context = validate_standalone_multi_vtep_geneve_context(context, survivor=withdrawn)
    base = build_standalone_multi_vtep_forwarding_profile(context)
    paths = {path.path_id: path for path in base.paths}
    if withdrawn:
        original = paths["b-to-a-geneve"]
        paths["b-to-survivor-a-geneve"] = replace(
            original, path_id="b-to-survivor-a-geneve",
            destination_endpoint="multi-vtep-survivor-endpoint-a",
            destination_workload_mac=SURVIVOR_A["mac"], destination_workload_ip=SURVIVOR_A["ip"],
            expected_geneve_context={**original.expected_geneve_context,
                                     "destinationLogicalPort": "multi-vtep-survivor-a"})
    require(required_paths and len(set(required_paths)) == len(required_paths)
            and set(required_paths) <= paths.keys(), "invalid Multi-VTEP required paths")
    return replace(base, paths=tuple(replace(paths[key], observation_phase=phase) for key in required_paths))

def multi_vtep_transport_descriptor(path_id):
    # The withdrawn survivor path has the same transport as B-to-A.
    base_id = "b-to-a-geneve" if path_id == "b-to-survivor-a-geneve" else path_id
    for path in build_standalone_multi_vtep_forwarding_profile().paths:
        if path.path_id == base_id:
            return path
    raise LabError(f"unknown Multi-VTEP forwarding path: {path_id}")

def multi_vtep_capture_descriptors(required_paths=None):
    profile = build_standalone_multi_vtep_forwarding_profile()
    if required_paths is None:
        return profile.captures
    needed = {v for path_id in required_paths
              for v in multi_vtep_transport_descriptor(path_id).required_capture_vantages}
    return tuple(v for v in profile.captures if v.vantage_id in needed)

def build_standalone_multi_vtep_lifecycle_profile() -> LifecycleProfile:
    return LifecycleProfile(
        profile_id=PROFILE_STANDALONE_MULTI_VTEP,
        selected_endpoint=LifecycleEndpointDescriptor(
            endpoint_id="multi-vtep-local-endpoint-a",
            endpoint_mac=LOCAL_A["mac"],
            endpoint_ip=LOCAL_A["ip"],
            route_speaker_id="speaker-a",
            route_chassis_id="speaker-a",
        ),
        selected_route_id="local-a-endpoint",
        survivor_route_ids=("survivor-a-endpoint", "external-endpoint-on-a"),
        sibling_route_ids=("local-b-endpoint", "external-endpoint-on-b"),
        imported_route_ids=("external-endpoint-on-a", "external-endpoint-on-b"),
        unrelated_witness_ids=("speakerBEndpointIDs", "speakerBLocalChassis", "speakerBNetworkID"),
        required_forwarding_paths_by_phase={
            CONTROL_PLANE_PHASE_WITHDRAWN: (
                "b-to-external-vxlan",
                "external-to-b-vxlan",
                "b-to-survivor-a-geneve",
            ),
            CONTROL_PLANE_PHASE_ACTIVE: (
                "a-to-b-geneve",
                "b-to-a-geneve",
                "a-to-external-vxlan",
                "b-to-external-vxlan",
            ),
        },
        policy_contract=LifecyclePolicyContract(
            withdraw_revision_step=1,
            restore_revision_step=1,
            restore_attachment_generation_step=1,
        ),
    )

def build_standalone_multi_vtep_recovery_profile() -> RecoveryProfile:
    return RecoveryProfile(
        profile_id=PROFILE_STANDALONE_MULTI_VTEP,
        selected_chassis_key="speaker-a",
        required_forwarding_paths=("a-to-external-vxlan", "b-to-external-vxlan"),
        sibling_witness_ids=("siblingPid", "siblingRunning", "siblingImportStatus"),
        unrelated_witness_ids=("policyARevision", "policyBRevision"),
        expected_process_binary="/usr/local/bin/evpn_node_agent",
    )
