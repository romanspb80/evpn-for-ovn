"""Semantic expectations for standalone-single-vtep."""

from core.suite_contracts import PROFILE_STANDALONE_SINGLE_VTEP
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

PROFILE_ID = PROFILE_STANDALONE_SINGLE_VTEP
CLI_NAME = 'standalone-single-vtep'

OVN = "clab-evpn-standalone-single-vtep-ovn"

EXTERNAL = "clab-evpn-standalone-single-vtep-external"

VNI = 1000

RT = "64512:1000"

LOCAL_RD_ASN = 64512

LOCAL_RD_ASSIGNED = 1000

LOCAL_VTEP = "198.18.10.2"

REMOTE_VTEP = "198.18.10.4"

LOCAL_MAC = "02:00:00:fa:00:0a"

REMOTE_MAC = "02:00:00:fa:00:65"

LOCAL_IP = "10.100.1.10"

REMOTE_IP = "10.100.1.101"

SURVIVOR_MAC = "02:00:00:fa:00:0b"

SURVIVOR_IP = "10.100.1.11"

BASE = "/run/evpn-node-agent/single-vtep"

GOBGP_TARGET = "unix:///run/gobgp/gobgp.sock"

def build_standalone_single_vtep_control_plane_profile() -> ControlPlaneProfile:
    return ControlPlaneProfile(
        profile_id=PROFILE_STANDALONE_SINGLE_VTEP,
        speakers=(
            ControlPlaneSpeakerExpectation(
                speaker_id="speaker",
                chassis_id="speaker",
                expected_peer=REMOTE_VTEP,
                expected_session_state="ESTABLISHED",
                require_evpn_family=True,
                expected_afi=25,
                expected_safi=70,
            ),
        ),
        routes=(
            ControlPlaneRouteExpectation(
                route_id="local-endpoint",
                speaker_id="speaker",
                chassis_id="speaker",
                expected_mac=LOCAL_MAC,
                expected_ip=LOCAL_IP,
                expected_rd={"type": 0, "admin": LOCAL_RD_ASN, "assigned": LOCAL_RD_ASSIGNED},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=LOCAL_VTEP,
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=False,
                phases=frozenset({CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_ACTIVE}),
            ),
            ControlPlaneRouteExpectation(
                route_id="survivor-endpoint",
                speaker_id="speaker",
                chassis_id="speaker",
                expected_mac=SURVIVOR_MAC,
                expected_ip=SURVIVOR_IP,
                expected_rd={"type": 0, "admin": LOCAL_RD_ASN, "assigned": LOCAL_RD_ASSIGNED},
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=LOCAL_VTEP,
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
                route_id="external-endpoint",
                speaker_id="speaker",
                chassis_id="speaker",
                expected_mac=REMOTE_MAC,
                expected_ip=REMOTE_IP,
                expected_rd=None,
                rd_validator=None,
                expected_rt=RT,
                expected_vni=VNI,
                expected_next_hop=REMOTE_VTEP,
                expected_encapsulation="vxlan",
                require_frr_observation=True,
                require_import_correlation=True,
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN}),
            ),
        ),
    )

def build_standalone_single_vtep_owned_state_profile(runtime) -> OwnedStateProfile:
    identities = deployment_chassis_identities(
        runtime.load_ownership_receipt(), ('speaker',),
        run_identity=runtime.run_identity if runtime.execute else None,
    )
    return OwnedStateProfile(
        profile_id=PROFILE_STANDALONE_SINGLE_VTEP,
        chassis=(
            OwnedStateChassisExpectation(
                chassis_key="speaker",
                expected_chassis_identity=identities["speaker"]["systemID"],
                expected_sb_chassis_uuid=identities["speaker"]["sbUUID"],
                network_id="single-vtep-ext",
                local_vtep=LOCAL_VTEP,
                remote_vtep=REMOTE_VTEP,
                endpoint_mac=REMOTE_MAC,
                endpoint_ip=REMOTE_IP,
                vni=VNI,
                state_bridge="evpnbr1000",
                state_vxlan_device="evpnvx1000",
                ownership_journal_identity=f"{BASE}/import-receipts/receipts-v1/journal.json",
                expected_native_tunnel_type="vxlan",
                expected_native_tunnel_options={
                    "local_ip": "flow",
                    "remote_ip": "flow",
                    "key": "flow",
                    "dst_port": "4789",
                },
                expected_native_tunnel_bridge="br-int",
                expected_bgp_peer_address=REMOTE_VTEP,
                expected_route_next_hop=REMOTE_VTEP,
                unrelated_state_witnesses=(
                    OwnedStateUnrelatedWitness(
                        witness_id="survivor-fdb-absent",
                        witness_type="fdb_absent",
                        mac=SURVIVOR_MAC,
                        remote_vtep=REMOTE_VTEP,
                    ),
                    OwnedStateUnrelatedWitness(
                        witness_id="survivor-neighbor-absent",
                        witness_type="neighbor_absent",
                        ip=SURVIVOR_IP,
                        mac=SURVIVOR_MAC,
                    ),
                    OwnedStateUnrelatedWitness(
                        witness_id="survivor-journal-absent",
                        witness_type="journal_mac_absent",
                        mac=SURVIVOR_MAC,
                    ),
                ),
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
            ),
        ),
    )

def build_standalone_single_vtep_forwarding_profile(phase: str = CONTROL_PLANE_PHASE_ACTIVE) -> ForwardingProfile:
    require(phase in {CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN},
            f"unsupported Standalone Single-VTEP forwarding phase: {phase}")
    profile = ForwardingProfile(
        profile_id=PROFILE_STANDALONE_SINGLE_VTEP,
        captures=(
            ForwardingCaptureVantage(
                vantage_id="ovn-underlay",
                capture_filter="udp port 4789",
            ),
            ForwardingCaptureVantage(
                vantage_id="external-underlay",
                capture_filter="udp port 4789",
            ),
        ),
        paths=(
            ForwardingPathDescriptor(
                path_id="a-to-external-vxlan",
                source_endpoint="single-vtep-local-endpoint",
                destination_endpoint="single-vtep-external-endpoint",
                source_workload_mac=LOCAL_MAC,
                source_workload_ip=LOCAL_IP,
                destination_workload_mac=REMOTE_MAC,
                destination_workload_ip=REMOTE_IP,
                source_chassis="speaker",
                destination_identity=REMOTE_VTEP,
                expected_outer_sources=(LOCAL_VTEP,),
                expected_outer_destinations=(REMOTE_VTEP,),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-underlay", "external-underlay"),
                required_counter_chassis="speaker",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-remote",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
            ForwardingPathDescriptor(
                path_id="external-to-a-vxlan",
                source_endpoint="single-vtep-external-endpoint",
                destination_endpoint="single-vtep-local-endpoint",
                source_workload_mac=REMOTE_MAC,
                source_workload_ip=REMOTE_IP,
                destination_workload_mac=LOCAL_MAC,
                destination_workload_ip=LOCAL_IP,
                source_chassis="speaker",
                destination_identity=LOCAL_VTEP,
                expected_outer_sources=(REMOTE_VTEP,),
                expected_outer_destinations=(LOCAL_VTEP,),
                expected_encapsulation="vxlan",
                expected_vxlan_vni=VNI,
                expected_geneve_context=None,
                required_capture_vantages=("ovn-underlay", "external-underlay"),
                required_counter_chassis="speaker",
                required_counter_directions=("rx", "tx"),
                traffic_direction="to-local",
                observation_phase=CONTROL_PLANE_PHASE_ACTIVE,
            ),
        ),
    )

    if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
        outbound, inbound = profile.paths
        return replace(profile, paths=(
            replace(outbound, path_id="survivor-to-external-vxlan", source_endpoint="single-vtep-survivor-endpoint",
                    source_workload_mac=SURVIVOR_MAC, source_workload_ip=SURVIVOR_IP, observation_phase=phase),
            replace(inbound, path_id="external-to-survivor-vxlan", destination_endpoint="single-vtep-survivor-endpoint",
                    destination_workload_mac=SURVIVOR_MAC, destination_workload_ip=SURVIVOR_IP, observation_phase=phase),
        ))
    return profile

def build_standalone_single_vtep_lifecycle_profile() -> LifecycleProfile:
    return LifecycleProfile(
        profile_id=PROFILE_STANDALONE_SINGLE_VTEP,
        selected_endpoint=LifecycleEndpointDescriptor(
            endpoint_id="single-vtep-local-endpoint",
            endpoint_mac=LOCAL_MAC,
            endpoint_ip=LOCAL_IP,
            route_speaker_id="speaker",
            route_chassis_id="speaker",
        ),
        selected_route_id="local-endpoint",
        survivor_route_ids=("survivor-endpoint", "external-endpoint"),
        sibling_route_ids=(),
        imported_route_ids=("external-endpoint",),
        unrelated_witness_ids=("survivorEndpointIDs", "runtimeLocalChassis", "runtimeNetworkID"),
        required_forwarding_paths_by_phase={
            CONTROL_PLANE_PHASE_WITHDRAWN: ("survivor-to-external-vxlan", "external-to-survivor-vxlan"),
            CONTROL_PLANE_PHASE_ACTIVE: ("a-to-external-vxlan", "external-to-a-vxlan"),
        },
        policy_contract=LifecyclePolicyContract(
            withdraw_revision_step=1,
            restore_revision_step=1,
            restore_attachment_generation_step=1,
        ),
    )
