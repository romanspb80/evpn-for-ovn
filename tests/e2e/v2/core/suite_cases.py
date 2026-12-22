#!/usr/bin/env python3
"""Common executable standalone suite cases for Standalone Single-VTEP and Standalone Multi-VTEP."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import math
import json
import ipaddress
import re
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Sequence
import uuid

from core import suite_contracts  # type: ignore[no-redef]
from core.semantic_steps import step_call


CaseCallback = Callable[[], Mapping[str, Any]]
PersistObservation = Callable[[str, Mapping[str, Any]], None]
ReadBgpNeighbor = Callable[[str, str], Mapping[str, Any]]
ReadGoBGPRib = Callable[[str, str], list[Mapping[str, Any]]]
ReadFRRRib = Callable[[str], list[Mapping[str, Any]]]
ReadImportStatus = Callable[[str], Mapping[str, Any]]
RouteDistinguisherValidator = Callable[[Any], bool]
ReadChassisIdentity = Callable[[str], str]
ReadImportConfig = Callable[[str], Mapping[str, Any]]
ReadLinkState = Callable[[str, str], list[Mapping[str, Any]]]
ReadFDBEntries = Callable[[str, str], list[Mapping[str, Any]]]
ReadNeighborEntries = Callable[[str, str], list[Mapping[str, Any]]]
ReadOwnershipJournal = Callable[[str], Mapping[str, Any]]
ReadOVSInterfaces = Callable[[str], Mapping[str, Mapping[str, Any]]]
ReadOVSPorts = Callable[[str], list[Mapping[str, Any]]]
ReadPortBridge = Callable[[str, str], str]
ReadTunnelCounters = Callable[[str], Mapping[str, Any]]
ReadRuntimeIdentity = Callable[[str], Mapping[str, str]]
ReadOwnershipMarker = Callable[[str], Mapping[str, str]]
ReadOVNSBChassisUUID = Callable[[str], str]
ReadNativeTunnelIdentity = Callable[[str, str], Mapping[str, Any]]
ReadTunnelCountersForChassis = Callable[[str], Mapping[str, Any]]
ResolveCaptureNamespaceIdentity = Callable[[str], Mapping[str, Any]]
StartBoundedPacketCapture = Callable[[str, str, Mapping[str, Any], str], Any]
WaitCaptureReadiness = Callable[[Any], None]
AssertCaptureRunning = Callable[[Any, str], None]
VerifyCaptureNamespaceIdentity = Callable[[str, Mapping[str, Any]], None]
GenerateWorkloadTraffic = Callable[["ForwardingPathDescriptor"], Mapping[str, Any]]
VerifyWorkloadConnectivity = Callable[["ForwardingPathDescriptor", Mapping[str, Any]], None]
StopPacketCapture = Callable[[list[Any]], Mapping[str, Any]]
ReadCapturedPacketData = Callable[[Any], Mapping[str, Any]]
ReadLifecycleObservation = Callable[[str], Mapping[str, Any]]
ReadRouteReceipts = Callable[[], list[Mapping[str, Any]]]
ReadUnrelatedWitnesses = Callable[[], Mapping[str, Any]]
RemoveSelectedEndpoint = Callable[[int | None], None]
RecreateSelectedEndpoint = Callable[[int | None, int | None], Mapping[str, Any]]
ReadProcessIdentity = Callable[[], Mapping[str, Any]]
RestartNodeAgent = Callable[[], None]
WaitForProcessReplacement = Callable[[Mapping[str, Any]], Mapping[str, Any]]

CONTROL_PLANE_PHASE_BASELINE = "baseline"
CONTROL_PLANE_PHASE_ACTIVE = "active"
CONTROL_PLANE_PHASE_WITHDRAWN = "withdrawn"


@dataclass(frozen=True)
class ControlPlaneSpeakerExpectation:
    speaker_id: str
    chassis_id: str
    expected_peer: str
    expected_session_state: str
    require_evpn_family: bool
    expected_afi: int
    expected_safi: int


@dataclass(frozen=True)
class ControlPlaneRouteExpectation:
    route_id: str
    speaker_id: str
    chassis_id: str
    expected_mac: str
    expected_ip: str | None
    expected_rd: Mapping[str, Any] | None
    rd_validator: RouteDistinguisherValidator | None
    expected_rt: str
    expected_vni: int
    expected_next_hop: str
    expected_encapsulation: str
    require_frr_observation: bool
    require_import_correlation: bool
    phases: frozenset[str]


@dataclass(frozen=True)
class ControlPlaneProfile:
    profile_id: str
    speakers: tuple[ControlPlaneSpeakerExpectation, ...]
    routes: tuple[ControlPlaneRouteExpectation, ...]


@dataclass(frozen=True)
class ControlPlaneObservationAdapter:
    read_bgp_neighbor: ReadBgpNeighbor
    read_gobgp_rib: ReadGoBGPRib
    read_frr_rib: ReadFRRRib
    read_import_status: ReadImportStatus
    persist_observation: PersistObservation


@dataclass(frozen=True)
class OwnedStateUnrelatedWitness:
    witness_id: str
    witness_type: str
    mac: str | None = None
    ip: str | None = None
    remote_vtep: str | None = None


@dataclass(frozen=True)
class OwnedStateChassisExpectation:
    chassis_key: str
    expected_chassis_identity: str
    network_id: str
    local_vtep: str
    remote_vtep: str
    endpoint_mac: str
    endpoint_ip: str
    vni: int
    state_bridge: str
    state_vxlan_device: str
    ownership_journal_identity: str
    expected_native_tunnel_type: str
    expected_native_tunnel_options: Mapping[str, str]
    expected_native_tunnel_bridge: str
    unrelated_state_witnesses: tuple[OwnedStateUnrelatedWitness, ...]
    phases: frozenset[str]
    expected_bgp_peer_address: str | None = None
    expected_route_next_hop: str | None = None
    expected_sb_chassis_uuid: str | None = None


@dataclass(frozen=True)
class OwnedStateProfile:
    profile_id: str
    chassis: tuple[OwnedStateChassisExpectation, ...]


@dataclass(frozen=True)
class OwnedStateObservationAdapter:
    read_chassis_identity: ReadChassisIdentity
    read_import_config: ReadImportConfig
    read_link_state: ReadLinkState
    read_fdb_entries: ReadFDBEntries
    read_neighbor_entries: ReadNeighborEntries
    read_ownership_journal: ReadOwnershipJournal
    read_ovs_interfaces: ReadOVSInterfaces
    read_ovs_ports: ReadOVSPorts
    read_port_bridge: ReadPortBridge
    read_tunnel_counters: ReadTunnelCounters
    read_runtime_identity: ReadRuntimeIdentity
    read_ownership_marker: ReadOwnershipMarker
    read_ovn_sb_chassis_uuid: ReadOVNSBChassisUUID
    persist_observation: PersistObservation


@dataclass(frozen=True)
class ForwardingCaptureVantage:
    vantage_id: str
    capture_filter: str


@dataclass(frozen=True)
class ForwardingPathDescriptor:
    path_id: str
    source_endpoint: str
    destination_endpoint: str
    source_workload_mac: str
    source_workload_ip: str
    destination_workload_mac: str
    destination_workload_ip: str
    source_chassis: str
    destination_identity: str
    expected_outer_sources: tuple[str, ...]
    expected_outer_destinations: tuple[str, ...]
    expected_encapsulation: str
    expected_vxlan_vni: int | None
    expected_geneve_context: Mapping[str, Any] | None
    required_capture_vantages: tuple[str, ...]
    required_counter_chassis: str
    required_counter_directions: tuple[str, ...]
    traffic_direction: str
    observation_phase: str


@dataclass(frozen=True)
class ForwardingProfile:
    profile_id: str
    captures: tuple[ForwardingCaptureVantage, ...]
    paths: tuple[ForwardingPathDescriptor, ...]


@dataclass(frozen=True)
class ForwardingPrimitiveAdapter:
    read_native_tunnel_identity: ReadNativeTunnelIdentity
    read_tunnel_counters: ReadTunnelCountersForChassis
    resolve_capture_namespace_identity: ResolveCaptureNamespaceIdentity
    start_bounded_packet_capture: StartBoundedPacketCapture
    wait_capture_readiness: WaitCaptureReadiness
    assert_capture_running: AssertCaptureRunning
    verify_capture_namespace_identity: VerifyCaptureNamespaceIdentity
    generate_workload_traffic: GenerateWorkloadTraffic
    verify_workload_connectivity: VerifyWorkloadConnectivity
    stop_packet_capture: StopPacketCapture
    read_captured_packet_data: ReadCapturedPacketData
    persist_observation: PersistObservation
    prime_workload_learning: GenerateWorkloadTraffic | None = None


@dataclass(frozen=True)
class LifecycleEndpointDescriptor:
    endpoint_id: str
    endpoint_mac: str
    endpoint_ip: str
    route_speaker_id: str
    route_chassis_id: str


@dataclass(frozen=True)
class LifecyclePolicyContract:
    withdraw_revision_step: int = 1
    restore_revision_step: int = 1
    restore_attachment_generation_step: int = 1


@dataclass(frozen=True)
class LifecycleProfile:
    profile_id: str
    selected_endpoint: LifecycleEndpointDescriptor
    selected_route_id: str
    survivor_route_ids: tuple[str, ...]
    sibling_route_ids: tuple[str, ...]
    unrelated_witness_ids: tuple[str, ...]
    required_forwarding_paths_by_phase: Mapping[str, tuple[str, ...]]
    policy_contract: LifecyclePolicyContract | None = field(default_factory=LifecyclePolicyContract)
    imported_route_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class LifecyclePrimitiveAdapter:
    read_endpoint_identity: Callable[[], Mapping[str, Any]]
    read_attachment_generation: Callable[[], int] | None
    read_policy_revision: Callable[[], int] | None
    read_route_receipts: ReadRouteReceipts
    read_ownership_receipts: ReadRouteReceipts
    read_control_plane: ReadLifecycleObservation
    read_owned_state: ReadLifecycleObservation
    read_forwarding: ReadLifecycleObservation
    read_unrelated_witnesses: ReadUnrelatedWitnesses
    remove_selected_endpoint: RemoveSelectedEndpoint
    recreate_selected_endpoint: RecreateSelectedEndpoint
    persist_observation: PersistObservation
    # Kubernetes uses the actual CNI ADD/DEL identity transition, not
    # fabricated Standalone policy counters. The callback validates raw phases.
    read_cni_transition: Callable[[], Mapping[str, Any]] | None = None


@dataclass(frozen=True)
class RecoveryProfile:
    profile_id: str
    selected_chassis_key: str
    required_forwarding_paths: tuple[str, ...]
    sibling_witness_ids: tuple[str, ...]
    unrelated_witness_ids: tuple[str, ...]
    expected_process_binary: str | None = None


@dataclass(frozen=True)
class RecoveryPrimitiveAdapter:
    read_process_identity: ReadProcessIdentity
    read_runtime_attestation: Callable[[], Mapping[str, Any]]
    read_speaker_state: Callable[[], Mapping[str, Any]]
    read_ownership_state: Callable[[], Mapping[str, Any]]
    read_import_state: Callable[[], Mapping[str, Any]]
    read_control_plane: ReadLifecycleObservation
    read_forwarding: Callable[[], Mapping[str, Any]]
    read_sibling_witnesses: ReadUnrelatedWitnesses
    read_unrelated_witnesses: ReadUnrelatedWitnesses
    restart_node_agent: RestartNodeAgent
    wait_for_process_replacement: WaitForProcessReplacement
    persist_observation: PersistObservation


@dataclass(frozen=True)
class ExecutableCaseCallbacks:
    control_plane_profile: ControlPlaneProfile
    control_plane_adapter: ControlPlaneObservationAdapter
    owned_state_profile: OwnedStateProfile
    owned_state_adapter: OwnedStateObservationAdapter
    forwarding_profile: ForwardingProfile
    forwarding_adapter: ForwardingPrimitiveAdapter
    cleanup: CaseCallback
    acceptance: CaseCallback
    lifecycle: CaseCallback | None = None
    lifecycle_profile: LifecycleProfile | None = None
    lifecycle_adapter: LifecyclePrimitiveAdapter | None = None
    recovery: CaseCallback | None = None
    recovery_profile: RecoveryProfile | None = None
    recovery_adapter: RecoveryPrimitiveAdapter | None = None
    kubernetes_operator: CaseCallback | None = None
    kubernetes_cni: CaseCallback | None = None
    kubernetes_evidence_dir: Path | None = None
    kubernetes_forwarding_context: Mapping[str, Any] | None = None


_REQUIRED_PATH_IDS: Dict[str, tuple[str, ...]] = {
    suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP: (
        "a-to-external-vxlan",
        "external-to-a-vxlan",
    ),
    suite_contracts.PROFILE_STANDALONE_MULTI_VTEP: (
        "a-to-b-geneve",
        "b-to-a-geneve",
        "a-to-external-vxlan",
        "external-to-a-vxlan",
        "b-to-external-vxlan",
        "external-to-b-vxlan",
    ),
    suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP: (
        "a-to-b-geneve", "b-to-a-geneve", "a-to-external-vxlan", "external-to-a-vxlan",
        "b-to-external-vxlan", "external-to-b-vxlan",
    ),
}


@dataclass(frozen=True)
class InfrastructureObservationContext:
    chassis_key: str
    execute_command: Callable[..., Any]
    runtime_config_directory: str
    execute_sb_command: Callable[..., Any] | None = None


def deployment_chassis_identities(receipt, keys, *, run_identity=None):
    _require(receipt.get("phase") == "ready", "deployment ownership is not ready")
    _require(run_identity is None or receipt.get("runID") == run_identity,
             "deployment chassis run identity mismatch")
    identities = receipt.get("chassisIdentities")
    _require(isinstance(identities, dict) and set(identities) == set(keys),
             "missing or unexpected deployment chassis identities")
    names, uuids = set(), set()
    for key in keys:
        entry = identities[key]
        _require(isinstance(entry, dict), "malformed deployment chassis identity")
        name, sb = entry.get("systemID"), entry.get("sbUUID")
        _require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9._:-]+", name),
                 "invalid deployment system-id")
        try:
            _require(isinstance(sb, str) and str(uuid.UUID(sb)) == sb,
                     "invalid deployment SB UUID")
        except ValueError as error:
            raise RuntimeError("invalid deployment SB UUID") from error
        _require(name not in names and sb not in uuids, "duplicate deployment chassis identity")
        names.add(name)
        uuids.add(sb)
    return identities


def build_owned_state_observation_adapter(
    *,
    contexts: Sequence[InfrastructureObservationContext],
    runtime_json_reader: Callable[[str, str], Mapping[str, Any]],
    parse_ovs_interfaces: Callable[[str], Mapping[str, Mapping[str, Any]]],
    parse_ovs_ports: Callable[[str], list[Mapping[str, Any]]],
    parse_tunnel_counters: Callable[[str], Mapping[str, Any]],
    persist_observation: PersistObservation,
) -> OwnedStateObservationAdapter:
    by_chassis = {context.chassis_key: context for context in contexts}

    def resolve(chassis_key: str) -> InfrastructureObservationContext:
        context = by_chassis.get(chassis_key)
        _require(context is not None, f"unsupported owned-state chassis identity: {chassis_key}")
        return context

    def read_chassis_identity(chassis_key: str) -> str:
        context = resolve(chassis_key)
        return context.execute_command(
            "ovs-vsctl",
            "--if-exists",
            "get",
            "Open_vSwitch",
            ".",
            "external_ids:system-id",
        ).stdout.strip().strip('"')

    def read_import_config(chassis_key: str) -> Mapping[str, Any]:
        context = resolve(chassis_key)
        payload = runtime_json_reader(context.runtime_config_directory, "import.json")
        _require(isinstance(payload, Mapping), "import configuration observation is malformed")
        return payload

    def read_link_state(chassis_key: str, device_name: str) -> list[Mapping[str, Any]]:
        context = resolve(chassis_key)
        payload = json.loads(context.execute_command("ip", "-j", "-d", "link", "show", "dev", device_name).stdout)
        _require(isinstance(payload, list), "link-state observation is malformed")
        return payload

    def read_fdb_entries(chassis_key: str, device_name: str) -> list[Mapping[str, Any]]:
        context = resolve(chassis_key)
        payload = json.loads(context.execute_command("bridge", "-j", "fdb", "show", "dev", device_name).stdout)
        _require(isinstance(payload, list), "FDB observation is malformed")
        return payload

    def read_neighbor_entries(chassis_key: str, device_name: str) -> list[Mapping[str, Any]]:
        context = resolve(chassis_key)
        payload = json.loads(context.execute_command("ip", "-j", "neigh", "show", "dev", device_name).stdout)
        _require(isinstance(payload, list), "neighbor observation is malformed")
        return payload

    def read_ownership_journal(chassis_key: str) -> Mapping[str, Any]:
        context = resolve(chassis_key)
        payload = runtime_json_reader(context.runtime_config_directory, "import-receipts/receipts-v1/journal.json")
        _require(isinstance(payload, Mapping), "ownership journal observation is malformed")
        return payload

    def read_ovs_interfaces(chassis_key: str) -> Mapping[str, Mapping[str, Any]]:
        context = resolve(chassis_key)
        raw = context.execute_command(
            "ovs-vsctl",
            "--format=json",
            "--columns=_uuid,name,type,ofport,options,error",
            "list",
            "Interface",
        ).stdout
        return parse_ovs_interfaces(raw)

    def read_ovs_ports(chassis_key: str) -> list[Mapping[str, Any]]:
        context = resolve(chassis_key)
        raw = context.execute_command(
            "ovs-vsctl",
            "--format=json",
            "--columns=name,interfaces,external_ids",
            "list",
            "Port",
        ).stdout
        return parse_ovs_ports(raw)

    def read_port_bridge(chassis_key: str, port_name: str) -> str:
        context = resolve(chassis_key)
        return context.execute_command("ovs-vsctl", "port-to-br", port_name).stdout.strip()

    def read_tunnel_counters(chassis_key: str) -> Mapping[str, Any]:
        context = resolve(chassis_key)
        return parse_tunnel_counters(context.execute_command("ovs-ofctl", "dump-ports", "br-int").stdout)

    def read_runtime_identity(chassis_key: str) -> Mapping[str, str]:
        context = resolve(chassis_key)
        runtime = runtime_json_reader(context.runtime_config_directory, "runtime.json")
        _require(isinstance(runtime, Mapping), "runtime identity observation is malformed")
        local_chassis = runtime.get("localChassis")
        installation_uid = runtime.get("installationUID")
        node_uid = runtime.get("nodeUID")
        _require(
            isinstance(local_chassis, str) and local_chassis,
            f"{context.runtime_config_directory}/runtime.json localChassis is missing",
        )
        _require(
            isinstance(installation_uid, str) and installation_uid and isinstance(node_uid, str) and node_uid,
            f"{context.runtime_config_directory}/runtime.json installation/node identity is missing",
        )
        return {
            "localChassis": local_chassis,
            "installationUID": installation_uid,
            "nodeUID": node_uid,
        }

    def read_ownership_marker(chassis_key: str) -> Mapping[str, str]:
        context = resolve(chassis_key)
        import_config = read_import_config(chassis_key)
        netlink = import_config.get("Netlink") or {}
        state_directory = netlink.get("StateDirectory")
        _require(
            isinstance(state_directory, str) and state_directory,
            "remote import netlink state directory is missing",
        )
        marker_raw = context.execute_command("cat", f"{state_directory}/remote-netlink-owner").stdout
        lines = marker_raw.splitlines()
        _require(len(lines) >= 2, "ownership marker is malformed")
        controller = lines[0].strip()
        target = lines[1].strip()
        _require(controller and target, "ownership marker controller or target is missing")
        return {"controller": controller, "target": target}

    def read_ovn_sb_chassis_uuid(chassis_key: str) -> str:
        context = resolve(chassis_key)
        system_id = read_chassis_identity(chassis_key)
        _require(re.fullmatch(r"[A-Za-z0-9._:-]+", system_id) is not None,
                 f"invalid OVS system-id for {chassis_key}")
        query = context.execute_sb_command or context.execute_command
        raw = query("ovn-sbctl", "--bare", "--no-heading", "--columns=_uuid",
                    "find", "Chassis", f"name={system_id}").stdout
        rows = [line.strip() for line in raw.splitlines() if line.strip()]
        _require(len(rows) == 1, f"expected exactly one OVN SB chassis for {chassis_key}")
        try:
            return str(uuid.UUID(rows[0]))
        except ValueError as error:
            raise RuntimeError(f"invalid OVN SB chassis UUID for {chassis_key}") from error

    return OwnedStateObservationAdapter(
        read_chassis_identity=read_chassis_identity,
        read_import_config=read_import_config,
        read_link_state=read_link_state,
        read_fdb_entries=read_fdb_entries,
        read_neighbor_entries=read_neighbor_entries,
        read_ownership_journal=read_ownership_journal,
        read_ovs_interfaces=read_ovs_interfaces,
        read_ovs_ports=read_ovs_ports,
        read_port_bridge=read_port_bridge,
        read_tunnel_counters=read_tunnel_counters,
        read_runtime_identity=read_runtime_identity,
        read_ownership_marker=read_ownership_marker,
        read_ovn_sb_chassis_uuid=read_ovn_sb_chassis_uuid,
        persist_observation=persist_observation,
    )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _require_observation_dict(payload: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    value = payload.get(field)
    _require(isinstance(value, dict), f"missing required observation object: {field}")
    return value


def _normalize_rd_component(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return value


def _route_distinguisher_matches(observed: Any, expected: Mapping[str, Any]) -> bool:
    if not isinstance(observed, dict):
        return False
    for key, expected_value in expected.items():
        if key not in observed:
            return False
        if _normalize_rd_component(observed.get(key)) != _normalize_rd_component(expected_value):
            return False
    return True


def _select_gobgp_route(
    routes: list[Mapping[str, Any]],
    expectation: ControlPlaneRouteExpectation,
) -> Mapping[str, Any]:
    def ip_matches(route: Mapping[str, Any]) -> bool:
        observed_ip = route.get("ip", "")
        if expectation.expected_ip is None:
            return observed_ip in ("", None)
        return observed_ip == expectation.expected_ip

    matches = [
        route for route in routes
        if route.get("mac") == expectation.expected_mac and ip_matches(route)
    ]
    identity = (
        f"{expectation.expected_mac}/{expectation.expected_ip}"
        if expectation.expected_ip is not None
        else expectation.expected_mac
    )
    _require(matches, f"missing Type-2 route {identity} on speaker {expectation.speaker_id}")
    identities = {
        (
            json.dumps(route.get("rd"), sort_keys=True),
            route.get("nexthop"),
            route.get("peer"),
            tuple(route.get("routeTargets") or []),
            tuple(route.get("labels") or []),
            route.get("afi"),
            route.get("safi"),
            bool(route.get("vxlan")),
        )
        for route in matches
    }
    _require(
        len(identities) == 1,
        f"conflicting duplicate Type-2 paths for {identity} on speaker {expectation.speaker_id}",
    )
    return matches[0]


def _assert_gobgp_route_attributes(
    route: Mapping[str, Any],
    *,
    expectation: ControlPlaneRouteExpectation,
    speaker: ControlPlaneSpeakerExpectation,
) -> None:
    identity = (
        f"{expectation.expected_mac}/{expectation.expected_ip}"
        if expectation.expected_ip is not None
        else expectation.expected_mac
    )
    _require(
        route.get("labels") == [expectation.expected_vni],
        f"wrong VNI/label for {identity} on speaker {expectation.speaker_id}",
    )
    _require(
        route.get("afi") == speaker.expected_afi and route.get("safi") == speaker.expected_safi,
        f"wrong EVPN address family for {identity} on speaker {expectation.speaker_id}",
    )
    route_targets = route.get("routeTargets")
    _require(
        isinstance(route_targets, list) and expectation.expected_rt in route_targets,
        f"wrong RT for {identity} on speaker {expectation.speaker_id}",
    )
    if expectation.expected_encapsulation == "vxlan":
        _require(
            route.get("vxlan") is True,
            f"wrong encapsulation for {identity} on speaker {expectation.speaker_id}",
        )
    _require(
        route.get("nexthop") == expectation.expected_next_hop,
        f"wrong next hop for {identity} on speaker {expectation.speaker_id}",
    )
    if expectation.expected_rd is not None:
        _require(
            _route_distinguisher_matches(route.get("rd"), expectation.expected_rd),
            f"wrong route distinguisher for {identity} on speaker {expectation.speaker_id}",
        )
    if expectation.rd_validator is not None:
        _require(
            expectation.rd_validator(route.get("rd")),
            f"wrong route distinguisher for {identity} on speaker {expectation.speaker_id}",
        )


def _select_frr_route(
    routes: list[Mapping[str, Any]],
    expectation: ControlPlaneRouteExpectation,
) -> Mapping[str, Any]:
    expected_ip = "" if expectation.expected_ip is None else expectation.expected_ip
    matches = [
        route for route in routes
        if route.get("mac") == expectation.expected_mac and route.get("ip", "") == expected_ip
    ]
    identity = f"{expectation.expected_mac}/{expected_ip}"
    _require(
        len(matches) == 1,
        f"missing or conflicting FRR Type-2 route {identity}",
    )
    route = matches[0]
    nexthops = route.get("nexthops")
    _require(
        isinstance(nexthops, list) and nexthops,
        f"FRR route {identity} lacks next hop",
    )
    communities = route.get("communities")
    _require(
        expectation.expected_rt in str(communities) and "ET:8" in str(communities),
        f"FRR route {identity} lacks RT/VXLAN evidence",
    )
    return route


def _select_import_receipt(
    import_status: Mapping[str, Any],
    *,
    expectation: ControlPlaneRouteExpectation,
) -> Mapping[str, Any]:
    snapshot = import_status.get("Snapshot") or {}
    endpoints = snapshot.get("Endpoints") or []
    _require(isinstance(endpoints, list), "import-status endpoint inventory is malformed")

    expected_ip = expectation.expected_ip or ""
    endpoint = next(
        (
            candidate for candidate in endpoints
            if candidate.get("MAC") == expectation.expected_mac
            and (candidate.get("IP") or "") == expected_ip
        ),
        None,
    )
    _require(
        endpoint is not None,
        f"missing import-status endpoint for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    routes = endpoint.get("Routes") or []
    _require(
        isinstance(routes, list) and routes,
        f"missing import-status route receipt for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    normalized_routes = []
    for candidate in routes:
        route = (candidate or {}).get("Route") or {}
        _require(isinstance(route, Mapping), "import-status route payload is malformed")
        labels = route.get("Labels") or []
        targets = route.get("RouteTargets") or []
        encap = tuple(str(value).lower() for value in (route.get("Encapsulation") or []))
        normalized_routes.append(
            (
                tuple(labels) if isinstance(labels, list) else labels,
                tuple(targets) if isinstance(targets, list) else targets,
                encap,
                route.get("NextHop"),
            )
        )
    _require(
        len(set(normalized_routes)) == 1,
        f"conflicting duplicate import-status routes for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    route = (routes[0] or {}).get("Route") or {}
    labels = route.get("Labels") or []
    _require(
        labels == [expectation.expected_vni],
        f"wrong import-status VNI/label for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    route_targets = route.get("RouteTargets") or []
    _require(
        expectation.expected_rt in route_targets,
        f"missing import-status RT for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    encapsulation = [str(value).lower() for value in (route.get("Encapsulation") or [])]
    _require(
        expectation.expected_encapsulation.lower() in encapsulation,
        f"missing import-status encapsulation for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    _require(
        route.get("NextHop") == expectation.expected_next_hop,
        f"import-status next hop mismatch for {expectation.expected_mac}/{expected_ip}"
        f" on chassis {expectation.chassis_id}",
    )
    return {
        "NextHop": route.get("NextHop"),
        "VNI": labels[0] if labels else None,
        "IP": endpoint.get("IP") or "",
    }


def execute_common_control_plane_test(
    *,
    label: str,
    phase: str,
    profile: ControlPlaneProfile,
    adapter: ControlPlaneObservationAdapter,
) -> Dict[str, Any]:
    _require(
        phase in {CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN},
        f"unsupported control-plane phase: {phase}",
    )
    speakers_by_id = {speaker.speaker_id: speaker for speaker in profile.speakers}
    sessions: Dict[str, Any] = {}
    gobgp_by_speaker: Dict[str, list[Mapping[str, Any]]] = {}

    for speaker in profile.speakers:
        session = adapter.read_bgp_neighbor(speaker.speaker_id, speaker.expected_peer)
        _require(
            isinstance(session, Mapping),
            f"BGP session observation for speaker {speaker.speaker_id} is malformed",
        )
        _require(
            session.get("peer") == speaker.expected_peer,
            f"unexpected BGP peer on speaker {speaker.speaker_id}",
        )
        expected_state = speaker.expected_session_state.strip().upper()
        observed_state = str(session.get("sessionState", "")).strip().upper()
        _require(
            (expected_state == "ESTABLISHED" and observed_state in {"6", "SESSION_STATE_ESTABLISHED"})
            or observed_state == expected_state,
            f"GoBGP EVPN peer {speaker.expected_peer} on speaker {speaker.speaker_id}"
            f" is not in expected state {speaker.expected_session_state!r}",
        )
        if speaker.require_evpn_family:
            _require(
                "evpnFamilyReady" in session,
                f"missing EVPN family readiness evidence on speaker {speaker.speaker_id}",
            )
            _require(
                isinstance(session.get("evpnFamilyReady"), bool),
                f"malformed EVPN family readiness evidence on speaker {speaker.speaker_id}",
            )
            _require(
                bool(session.get("evpnFamilyReady")),
                f"EVPN family is not ready on speaker {speaker.speaker_id}",
            )
        sessions[speaker.speaker_id] = dict(session)

        gobgp_routes = adapter.read_gobgp_rib(speaker.speaker_id, label)
        _require(
            isinstance(gobgp_routes, list),
            f"GoBGP EVPN RIB for speaker {speaker.speaker_id} is malformed",
        )
        _require(gobgp_routes, f"empty GoBGP EVPN RIB for speaker {speaker.speaker_id}")
        if speaker.require_evpn_family:
            has_expected_family = any(
                route.get("afi") == speaker.expected_afi and route.get("safi") == speaker.expected_safi
                for route in gobgp_routes
            )
            _require(
                has_expected_family,
                f"missing EVPN family routes in GoBGP RIB for speaker {speaker.speaker_id}",
            )
        gobgp_by_speaker[speaker.speaker_id] = gobgp_routes

    frr_rib = adapter.read_frr_rib(label)
    _require(isinstance(frr_rib, list), "FRR EVPN RIB observation is malformed")
    _require(frr_rib, "empty FRR EVPN RIB observation")

    import_status_by_speaker: Dict[str, Any] = {}
    import_receipt_chassis_ids = {
        expectation.chassis_id
        for expectation in profile.routes
        if phase in expectation.phases and expectation.require_import_correlation
    }
    for chassis_id in sorted(import_receipt_chassis_ids):
        receipt = adapter.read_import_status(chassis_id)
        _require(
            isinstance(receipt, Mapping),
            f"import-status observation for chassis {chassis_id} is malformed",
        )
        import_status_by_speaker[chassis_id] = dict(receipt)

    route_checks: Dict[str, Any] = {}
    for expectation in profile.routes:
        if phase not in expectation.phases:
            continue
        speaker = speakers_by_id.get(expectation.speaker_id)
        _require(
            speaker is not None,
            f"missing expected speaker for route {expectation.route_id}: {expectation.speaker_id}",
        )
        gobgp_routes = gobgp_by_speaker.get(expectation.speaker_id, [])
        gobgp_route = _select_gobgp_route(gobgp_routes, expectation)
        _assert_gobgp_route_attributes(
            gobgp_route,
            expectation=expectation,
            speaker=speaker,
        )

        frr_route = (
            _select_frr_route(frr_rib, expectation)
            if expectation.require_frr_observation
            else None
        )
        import_receipt = None
        if expectation.require_import_correlation:
            receipt = import_status_by_speaker.get(expectation.chassis_id)
            _require(
                isinstance(receipt, Mapping),
                f"missing import-status receipt for chassis {expectation.chassis_id}",
            )
            import_receipt = _select_import_receipt(receipt, expectation=expectation)

        route_checks[expectation.route_id] = {
            "speaker": expectation.speaker_id,
            "chassis": expectation.chassis_id,
            "gobgp": dict(gobgp_route),
            "frr": dict(frr_route) if isinstance(frr_route, Mapping) else None,
            "importReceipt": dict(import_receipt) if isinstance(import_receipt, Mapping) else None,
        }

    payload: Dict[str, Any] = {
        "profileID": profile.profile_id,
        "phase": phase,
        "sessions": sessions,
        "gobgpRibBySpeaker": gobgp_by_speaker,
        "frrRib": frr_rib,
        "routeChecks": route_checks,
        "importStatusBySpeaker": import_status_by_speaker,
    }
    adapter.persist_observation(f"{label}-control-plane.json", payload)
    return payload


def _expect_single_link(
    rows: list[Mapping[str, Any]],
    *,
    device_name: str,
    expected_kind: str,
) -> Mapping[str, Any]:
    _require(len(rows) == 1, f"configured Linux {expected_kind} device is missing: {device_name}")
    link = rows[0]
    _require(
        link.get("ifname") == device_name,
        f"configured Linux {expected_kind} device identity mismatch: {device_name}",
    )
    _require(
        link.get("linkinfo", {}).get("info_kind") == expected_kind,
        f"configured Linux {device_name} is not a {expected_kind} device",
    )
    _require("UP" in set(link.get("flags") or []), f"configured Linux {device_name} is not operationally up")
    return link


def _select_import_network(
    import_config: Mapping[str, Any],
    *,
    expectation: OwnedStateChassisExpectation,
) -> Mapping[str, Any]:
    networks = (((import_config.get("Netlink") or {}).get("Networks")) or [])
    _require(
        isinstance(networks, list),
        f"remote import mapping is malformed on chassis {expectation.chassis_key}",
    )
    matches = [
        network for network in networks
        if isinstance(network, Mapping) and network.get("NetworkID") == expectation.network_id
    ]
    _require(
        len(matches) == 1,
        f"missing or conflicting remote import mapping for network {expectation.network_id}"
        f" on chassis {expectation.chassis_key}",
    )
    network = matches[0]
    _require(
        network.get("BridgeDevice") == expectation.state_bridge,
        f"wrong state bridge mapping for network {expectation.network_id}"
        f" on chassis {expectation.chassis_key}",
    )
    _require(
        network.get("VXLANDevice") == expectation.state_vxlan_device,
        f"wrong state VXLAN mapping for network {expectation.network_id}"
        f" on chassis {expectation.chassis_key}",
    )
    _require(
        network.get("VNI") == expectation.vni,
        f"wrong import VNI mapping for network {expectation.network_id}"
        f" on chassis {expectation.chassis_key}",
    )
    return network


def _select_native_tunnel(
    interfaces: Mapping[str, Mapping[str, Any]],
    ports: list[Mapping[str, Any]],
    *,
    expectation: OwnedStateChassisExpectation,
) -> Mapping[str, Any]:
    _require(
        expectation.state_vxlan_device not in interfaces,
        "state-only Linux VXLAN is incorrectly attached to the native OVS forwarding pipeline",
    )
    candidates = []
    for port in ports:
        _require(isinstance(port, Mapping), "OVS Port inventory row is malformed")
        external_ids = port.get("external_ids") or {}
        if str(external_ids.get("ovn-evpn-tunnel", "")).lower() != "true":
            continue
        for interface_uuid in port.get("interfaces") or []:
            iface = next(
                (value for value in interfaces.values() if value.get("uuid") == interface_uuid),
                None,
            )
            _require(
                isinstance(iface, Mapping),
                f"OVS Port {port.get('name')} references unknown Interface UUID {interface_uuid}",
            )
            candidates.append({"portName": port.get("name"), "tunnel": iface})
    _require(candidates, "missing expected ovn-evpn-tunnel=true native tunnel")
    unique = {
        (candidate["portName"], candidate["tunnel"].get("uuid"))
        for candidate in candidates
    }
    _require(len(unique) == 1, "native EVPN OVS tunnel identity is ambiguous")
    selected = candidates[0]
    tunnel = selected["tunnel"]
    _require(
        tunnel.get("type") == expectation.expected_native_tunnel_type,
        "native EVPN OVS tunnel type is invalid",
    )
    _require((tunnel.get("error") or "") == "", f"native EVPN OVS tunnel reports an error: {tunnel.get('error')}")
    options = tunnel.get("options") or {}
    for key, value in expectation.expected_native_tunnel_options.items():
        _require(
            str(options.get(key, "")).lower() == str(value).lower(),
            f"native EVPN OVS tunnel {key} must be {value}",
        )
    ofport = tunnel.get("ofport")
    if ofport is None:
        return {
            "ready": False,
            "pendingReason": "native EVPN OVS tunnel ofport is pending assignment",
            "portName": selected["portName"],
            "tunnel": dict(tunnel),
        }
    _require(isinstance(ofport, int) and ofport > 0, "native EVPN OVS tunnel ofport is invalid")
    return {
        "ready": True,
        "portName": selected["portName"],
        "tunnel": dict(tunnel),
    }


def _select_exact_fdb(
    rows: list[Mapping[str, Any]],
    *,
    expectation: OwnedStateChassisExpectation,
) -> Mapping[str, Any]:
    same_mac = [row for row in rows if row.get("mac") == expectation.endpoint_mac]
    conflicting_mac = [row for row in same_mac if row.get("dst") != expectation.remote_vtep]
    _require(
        not conflicting_mac,
        f"conflicting remote FDB ownership for MAC {expectation.endpoint_mac}"
        f" on chassis {expectation.chassis_key}",
    )
    matches = [
        row for row in rows
        if row.get("mac") == expectation.endpoint_mac and row.get("dst") == expectation.remote_vtep
    ]
    _require(
        matches,
        f"missing expected remote FDB entry {expectation.endpoint_mac}->{expectation.remote_vtep}"
        f" on chassis {expectation.chassis_key}",
    )
    identities = {
        (
            row.get("mac"),
            row.get("dst"),
            row.get("state"),
            tuple(sorted(str(flag) for flag in (row.get("flags") or []))),
        )
        for row in matches
    }
    _require(
        len(identities) == 1,
        f"conflicting duplicate remote FDB entries for {expectation.endpoint_mac}->{expectation.remote_vtep}"
        f" on chassis {expectation.chassis_key}",
    )
    selected = matches[0]
    _require(selected.get("state") == "permanent", "remote FDB entry is not permanent")
    flags = {str(flag) for flag in (selected.get("flags") or [])}
    _require({"self", "extern_learn"} <= flags, "remote FDB entry is missing expected ownership flags")
    return selected


def _select_exact_neighbor(
    rows: list[Mapping[str, Any]],
    *,
    expectation: OwnedStateChassisExpectation,
) -> Mapping[str, Any]:
    same_ip = [row for row in rows if row.get("dst") == expectation.endpoint_ip]
    conflicting_ip = [row for row in same_ip if row.get("lladdr") != expectation.endpoint_mac]
    _require(
        not conflicting_ip,
        f"conflicting remote neighbor ownership for IP {expectation.endpoint_ip}"
        f" on chassis {expectation.chassis_key}",
    )
    matches = [
        row for row in rows
        if row.get("dst") == expectation.endpoint_ip and row.get("lladdr") == expectation.endpoint_mac
    ]
    _require(
        matches,
        f"missing expected remote neighbor {expectation.endpoint_ip}->{expectation.endpoint_mac}"
        f" on chassis {expectation.chassis_key}",
    )
    identities = {
        (
            row.get("dst"),
            row.get("lladdr"),
            tuple(sorted(str(state) for state in (row.get("state") or []))),
        )
        for row in matches
    }
    _require(
        len(identities) == 1,
        f"conflicting duplicate remote neighbor entries for {expectation.endpoint_ip}->{expectation.endpoint_mac}"
        f" on chassis {expectation.chassis_key}",
    )
    selected = matches[0]
    _require("NOARP" in set(selected.get("state") or []), "remote neighbor is missing expected NOARP state")
    return selected


def _select_journal_receipt(
    journal: Mapping[str, Any],
    *,
    expectation: OwnedStateChassisExpectation,
    expected_controller: str,
    expected_target: str,
    expected_installation_uid: str,
    expected_node_uid: str,
) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    record = _require_observation_dict(journal, "Record")
    _require(
        record.get("Pending") is None,
        f"ownership journal {expectation.ownership_journal_identity} has pending operations"
        f" on chassis {expectation.chassis_key}",
    )
    domain = _require_observation_dict(record, "Domain")
    _require(
        domain.get("InstallationUID") == expected_installation_uid,
        f"ownership journal installation identity mismatch on chassis {expectation.chassis_key}",
    )
    _require(
        domain.get("NodeUID") == expected_node_uid,
        f"ownership journal node identity mismatch on chassis {expectation.chassis_key}",
    )
    network_namespace = domain.get("NetworkNamespace")
    _require(
        isinstance(network_namespace, str) and network_namespace,
        "ownership journal network namespace identity is missing",
    )
    boot_id = domain.get("BootID")
    _require(
        isinstance(boot_id, str) and boot_id,
        "ownership journal boot identity is missing",
    )
    _require(
        expected_target == f"{boot_id}/{network_namespace}",
        f"ownership marker target identity mismatch on chassis {expectation.chassis_key}",
    )
    state = _require_observation_dict(record, "State")
    snapshot = _require_observation_dict(state, "Snapshot")
    _require(
        snapshot.get("Authoritative") is True,
        f"ownership journal snapshot is not authoritative on chassis {expectation.chassis_key}",
    )
    receipts_field = state.get("Receipts")
    if isinstance(receipts_field, Mapping):
        receipts = list(receipts_field.values())
    elif isinstance(receipts_field, list):
        receipts = receipts_field
    else:
        _require(False, f"ownership journal receipts are malformed on chassis {expectation.chassis_key}")
    _require(receipts, f"ownership journal has no receipts on chassis {expectation.chassis_key}")

    matches = []
    for receipt in receipts:
        _require(isinstance(receipt, Mapping), "ownership journal receipt entry is malformed")
        endpoint = _require_observation_dict(receipt, "Endpoint")
        if endpoint.get("MAC") == expectation.endpoint_mac and endpoint.get("IP") == expectation.endpoint_ip:
            matches.append(receipt)
    _require(
        len(matches) == 1,
        f"missing or conflicting ownership receipt for {expectation.endpoint_mac}/{expectation.endpoint_ip}"
        f" on chassis {expectation.chassis_key}",
    )
    receipt = matches[0]
    endpoint = _require_observation_dict(receipt, "Endpoint")
    _require(
        endpoint.get("RemoteVTEP") == expectation.remote_vtep,
        f"ownership receipt has wrong remote VTEP for {expectation.endpoint_mac}/{expectation.endpoint_ip}"
        f" on chassis {expectation.chassis_key}",
    )
    network = _require_observation_dict(receipt, "Network")
    _require(
        network.get("NetworkID") == expectation.network_id
        and network.get("VNI") == expectation.vni
        and network.get("BridgeDevice") == expectation.state_bridge
        and network.get("VXLANDevice") == expectation.state_vxlan_device,
        f"ownership receipt network identity mismatch on chassis {expectation.chassis_key}",
    )
    routes = endpoint.get("Routes") or []
    _require(isinstance(routes, list) and routes, "ownership receipt routes are missing")
    for route_ref in routes:
        route = _require_observation_dict(route_ref, "Route")
        _require(route.get("Classification") == "remote", "ownership receipt route is not classified as remote")
        source = _require_observation_dict(route, "Source")
        expected_peer = expectation.expected_bgp_peer_address or expectation.remote_vtep
        _require(
            source.get("NeighborIP") == expected_peer,
            f"ownership receipt source neighbor mismatch on chassis {expectation.chassis_key}",
        )
        if expectation.expected_route_next_hop is not None and "NextHop" in route:
            _require(
                route.get("NextHop") == expectation.expected_route_next_hop,
                f"ownership receipt route next-hop mismatch on chassis {expectation.chassis_key}",
            )
    for field in ("FDB", "Neighbor"):
        object_receipt = _require_observation_dict(receipt, field)
        _require(
            object_receipt.get("ACK") is True and object_receipt.get("Status") == "confirmed",
            f"ownership receipt {field} confirmation missing on chassis {expectation.chassis_key}",
        )
    _require(receipt.get("Controller") == expected_controller, "ownership receipt controller identity mismatch")
    _require(receipt.get("Target") == expected_target, "ownership receipt target identity mismatch")
    _require(state.get("Controller") == expected_controller, "ownership state controller identity mismatch")
    _require(state.get("Target") == expected_target, "ownership state target identity mismatch")
    return receipt, domain


def _assert_unrelated_state_preserved(
    *,
    expectation: OwnedStateChassisExpectation,
    fdb: list[Mapping[str, Any]],
    neighbor: list[Mapping[str, Any]],
    journal_receipts: list[Mapping[str, Any]],
) -> None:
    for witness in expectation.unrelated_state_witnesses:
        if witness.witness_type == "fdb_absent":
            _require(isinstance(witness.mac, str) and witness.mac, f"invalid witness {witness.witness_id} MAC")
            remote_vtep = witness.remote_vtep or expectation.remote_vtep
            _require(
                not any(row.get("mac") == witness.mac and row.get("dst") == remote_vtep for row in fdb),
                f"unrelated-state witness violated ({witness.witness_id}): unexpected FDB ownership transfer",
            )
            continue
        if witness.witness_type == "neighbor_absent":
            _require(isinstance(witness.ip, str) and witness.ip, f"invalid witness {witness.witness_id} IP")
            _require(isinstance(witness.mac, str) and witness.mac, f"invalid witness {witness.witness_id} MAC")
            _require(
                not any(row.get("dst") == witness.ip and row.get("lladdr") == witness.mac for row in neighbor),
                f"unrelated-state witness violated ({witness.witness_id}): unexpected neighbor ownership transfer",
            )
            continue
        if witness.witness_type == "journal_mac_absent":
            _require(isinstance(witness.mac, str) and witness.mac, f"invalid witness {witness.witness_id} MAC")
            _require(
                not any(
                    (receipt.get("Endpoint") or {}).get("MAC") == witness.mac
                    for receipt in journal_receipts
                    if isinstance(receipt, Mapping)
                ),
                f"unrelated-state witness violated ({witness.witness_id}): unexpected journal ownership transfer",
            )
            continue
        _require(False, f"unsupported unrelated-state witness type: {witness.witness_type}")


def execute_common_owned_state_test(
    *,
    label: str,
    phase: str,
    profile: OwnedStateProfile,
    adapter: OwnedStateObservationAdapter,
) -> Dict[str, Any]:
    _require(
        phase in {CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_ACTIVE},
        f"unsupported owned-state phase: {phase}",
    )
    observed_chassis: Dict[str, Any] = {}
    controller_ids = set()
    network_namespaces = set()
    selected = [expectation for expectation in profile.chassis if phase in expectation.phases]
    _require(selected, f"no owned-state expectations apply for phase {phase}")

    for expectation in selected:
        chassis_identity = adapter.read_chassis_identity(expectation.chassis_key)
        _require(
            isinstance(chassis_identity, str) and chassis_identity,
            f"actual chassis identity is malformed on chassis {expectation.chassis_key}",
        )
        _require(
            chassis_identity == expectation.expected_chassis_identity,
            f"wrong chassis identity on chassis {expectation.chassis_key}",
        )
        runtime_identity = adapter.read_runtime_identity(expectation.chassis_key)
        _require(
            runtime_identity.get("localChassis") == expectation.expected_chassis_identity,
            f"runtime local chassis identity mismatch on chassis {expectation.chassis_key}",
        )
        try:
            uuid.UUID(str(runtime_identity.get("installationUID")))
            uuid.UUID(str(runtime_identity.get("nodeUID")))
        except (ValueError, AttributeError) as error:
            raise RuntimeError(f"runtime installation/node identity is malformed on chassis {expectation.chassis_key}") from error
        ownership_marker = adapter.read_ownership_marker(expectation.chassis_key)
        owner_controller = ownership_marker.get("controller")
        owner_target = ownership_marker.get("target")
        _require(
            isinstance(owner_controller, str) and owner_controller,
            f"ownership marker controller identity is missing on chassis {expectation.chassis_key}",
        )
        try:
            uuid.UUID(owner_controller)
        except ValueError as error:
            raise RuntimeError(f"ownership marker controller identity is malformed on chassis {expectation.chassis_key}") from error
        _require(
            isinstance(owner_target, str) and owner_target and "/" in owner_target,
            f"ownership marker target identity is malformed on chassis {expectation.chassis_key}",
        )
        sb_chassis_uuid = adapter.read_ovn_sb_chassis_uuid(expectation.chassis_key)
        _require(
            isinstance(sb_chassis_uuid, str) and sb_chassis_uuid,
            f"OVN SB chassis UUID is missing on chassis {expectation.chassis_key}",
        )
        try:
            uuid.UUID(sb_chassis_uuid)
        except ValueError as error:
            raise RuntimeError(f"OVN SB chassis UUID is malformed on chassis {expectation.chassis_key}") from error

        _require(expectation.expected_sb_chassis_uuid is None or
                 sb_chassis_uuid == expectation.expected_sb_chassis_uuid,
                 f"OVN SB chassis UUID mismatch on {expectation.chassis_key}")

        import_config = adapter.read_import_config(expectation.chassis_key)
        _require(isinstance(import_config, Mapping), "import configuration observation is malformed")
        import_network = _select_import_network(import_config, expectation=expectation)
        recovery_domain = (((import_config.get("Netlink") or {}).get("Recovery") or {}).get("Domain") or {})
        _require(
            recovery_domain.get("InstallationUID") == runtime_identity.get("installationUID")
            and recovery_domain.get("NodeUID") == runtime_identity.get("nodeUID"),
            f"remote import recovery domain identity mismatch on chassis {expectation.chassis_key}",
        )

        bridge_rows = adapter.read_link_state(expectation.chassis_key, expectation.state_bridge)
        _require(isinstance(bridge_rows, list), "bridge link observation is malformed")
        state_bridge = _expect_single_link(
            bridge_rows,
            device_name=expectation.state_bridge,
            expected_kind="bridge",
        )

        vxlan_rows = adapter.read_link_state(expectation.chassis_key, expectation.state_vxlan_device)
        _require(isinstance(vxlan_rows, list), "state VXLAN link observation is malformed")
        state_vxlan = _expect_single_link(
            vxlan_rows,
            device_name=expectation.state_vxlan_device,
            expected_kind="vxlan",
        )
        _require(
            state_vxlan.get("master") == expectation.state_bridge,
            f"state VXLAN device is not attached to bridge {expectation.state_bridge}"
            f" on chassis {expectation.chassis_key}",
        )
        vxlan_data = state_vxlan.get("linkinfo", {}).get("info_data", {})
        _require(
            int(vxlan_data.get("id", -1)) == expectation.vni,
            f"wrong state VXLAN VNI on chassis {expectation.chassis_key}",
        )
        _require(
            vxlan_data.get("local") == expectation.local_vtep,
            f"wrong state VXLAN local VTEP on chassis {expectation.chassis_key}",
        )
        _require(
            int(vxlan_data.get("port", -1)) == 60100,
            f"wrong state VXLAN UDP destination port on chassis {expectation.chassis_key}",
        )
        state_remote = vxlan_data.get("remote")
        _require(
            state_remote in (None, "", "0.0.0.0", "::", "any"),
            f"state VXLAN must not include a static remote VTEP on chassis {expectation.chassis_key}",
        )

        ovs_interfaces = adapter.read_ovs_interfaces(expectation.chassis_key)
        ovs_ports = adapter.read_ovs_ports(expectation.chassis_key)
        _require(isinstance(ovs_interfaces, Mapping), "OVS Interface observation is malformed")
        _require(isinstance(ovs_ports, list), "OVS Port observation is malformed")
        native_tunnel = _select_native_tunnel(
            ovs_interfaces,
            ovs_ports,
            expectation=expectation,
        )
        _require(
            native_tunnel.get("ready") is True,
            native_tunnel.get("pendingReason", "native EVPN OVS tunnel is not ready"),
        )
        port_name = native_tunnel.get("portName")
        _require(isinstance(port_name, str) and port_name, "native EVPN OVS tunnel port identity is missing")
        tunnel = native_tunnel.get("tunnel") or {}
        _require(
            tunnel.get("name") != expectation.state_vxlan_device,
            "native EVPN tunnel must be distinct from Linux state VXLAN",
        )
        _require(
            adapter.read_port_bridge(expectation.chassis_key, port_name) == expectation.expected_native_tunnel_bridge,
            f"native EVPN OVS tunnel is not attached to {expectation.expected_native_tunnel_bridge}"
            f" on chassis {expectation.chassis_key}",
        )

        fdb = adapter.read_fdb_entries(expectation.chassis_key, expectation.state_vxlan_device)
        neighbor = adapter.read_neighbor_entries(expectation.chassis_key, expectation.state_bridge)
        _require(isinstance(fdb, list), "FDB observation is malformed")
        _require(isinstance(neighbor, list), "neighbor observation is malformed")
        _select_exact_fdb(fdb, expectation=expectation)
        _select_exact_neighbor(neighbor, expectation=expectation)

        journal = adapter.read_ownership_journal(expectation.chassis_key)
        _require(isinstance(journal, Mapping), "ownership journal observation is malformed")
        receipt, domain = _select_journal_receipt(
            journal,
            expectation=expectation,
            expected_controller=owner_controller,
            expected_target=owner_target,
            expected_installation_uid=str(runtime_identity.get("installationUID")),
            expected_node_uid=str(runtime_identity.get("nodeUID")),
        )
        network_namespaces.add(domain.get("NetworkNamespace"))
        controller_ids.add(receipt.get("Controller"))

        state_receipts = (_require_observation_dict(_require_observation_dict(journal, "Record"), "State")
                          .get("Receipts"))
        receipt_list = list(state_receipts.values()) if isinstance(state_receipts, Mapping) else (state_receipts or [])
        _assert_unrelated_state_preserved(
            expectation=expectation,
            fdb=fdb,
            neighbor=neighbor,
            journal_receipts=receipt_list,
        )

        counters = adapter.read_tunnel_counters(expectation.chassis_key)
        _require(isinstance(counters, Mapping), "native tunnel counters observation is malformed")
        tunnel_ofport = str(tunnel.get("ofport", ""))
        _require(tunnel_ofport and tunnel_ofport in counters, "native tunnel counters are missing expected ofport")
        ofport_counters = counters.get(tunnel_ofport) or {}
        _require(
            isinstance(ofport_counters.get("rx packets"), int) and isinstance(ofport_counters.get("tx packets"), int),
            "native tunnel counters are malformed for expected ofport",
        )

        observed_chassis[expectation.chassis_key] = {
            "status": "PASS",
            "expected": {
                "chassisIdentity": expectation.expected_chassis_identity,
                "ovnSBChassisUUID": expectation.expected_sb_chassis_uuid,
                "networkID": expectation.network_id,
                "localVTEP": expectation.local_vtep,
                "remoteVTEP": expectation.remote_vtep,
                "endpoint": {"mac": expectation.endpoint_mac, "ip": expectation.endpoint_ip},
                "vni": expectation.vni,
                "stateBridge": expectation.state_bridge,
                "stateVXLANDevice": expectation.state_vxlan_device,
                "ownershipJournalIdentity": expectation.ownership_journal_identity,
                "nativeTunnelType": expectation.expected_native_tunnel_type,
                "nativeTunnelOptions": dict(expectation.expected_native_tunnel_options),
                "nativeTunnelBridge": expectation.expected_native_tunnel_bridge,
                "ownershipController": owner_controller,
                "ownershipTarget": owner_target,
                "unrelatedWitnesses": [witness.__dict__ for witness in expectation.unrelated_state_witnesses],
            },
            "observed": {
                "profileChassisKey": expectation.chassis_key,
                "chassisIdentity": chassis_identity,
                "runtimeIdentity": dict(runtime_identity),
                "ownershipMarker": dict(ownership_marker),
                "ovnSBChassisUUID": sb_chassis_uuid,
                "importConfig": dict(import_config),
                "importNetwork": dict(import_network),
                "stateBridge": dict(state_bridge),
                "stateVXLAN": dict(state_vxlan),
                "fdb": list(fdb),
                "neighbor": list(neighbor),
                "ownershipJournal": dict(journal),
                "nativeTunnel": dict(tunnel),
                "nativeTunnelPort": port_name,
                "nativeTunnelCounters": dict(counters),
                "ovsInterfaces": dict(ovs_interfaces),
                "ovsPorts": list(ovs_ports),
            },
            "assertions": [
                "chassis-identity",
                "network-and-vni-attribution",
                "state-bridge-identity",
                "state-vxlan-identity",
                "remote-fdb-mapping",
                "remote-neighbor-mapping",
                "ownership-journal-correlation",
                "independent-ownership-controller-target",
                "independent-domain-identity",
                "native-ovs-tunnel-identity",
                "remote-vtep-attribution",
                "unrelated-state-preservation",
                "no-unintended-ownership-transfer",
            ],
        }

    _require(
        len(observed_chassis) == len(selected),
        "missing required sibling owned-state observations",
    )
    if len(selected) > 1:
        _require(
            len(network_namespaces) == len(selected),
            "owned-state observations are not independent per chassis",
        )
        _require(
            len(controller_ids) == len(selected),
            "ownership controller identities are not independent per chassis",
        )

    payload: Dict[str, Any] = {
        "profileID": profile.profile_id,
        "phase": phase,
        "status": "PASS",
        "chassis": observed_chassis,
        "ownershipControllers": sorted(str(value) for value in controller_ids),
        "networkNamespaces": sorted(str(value) for value in network_namespaces),
    }
    adapter.persist_observation(f"{label}-owned-state.json", payload)
    return payload


def _trusted_single_vtep_forwarding_profile(phase: str) -> ForwardingProfile:
    # Import lazily: the Standalone Single-VTEP adapter imports the shared case engine.
    from profiles.standalone_single_vtep.profile import build_standalone_single_vtep_forwarding_profile
    return build_standalone_single_vtep_forwarding_profile(phase)


def _forwarding_path_expectations(path: ForwardingPathDescriptor) -> dict[str, Any]:
    return {
        "encapsulation": path.expected_encapsulation,
        "trafficDirection": path.traffic_direction,
        "requiredCaptureVantages": list(path.required_capture_vantages),
        "outerSourceCandidates": list(path.expected_outer_sources),
        "outerDestinationCandidates": list(path.expected_outer_destinations),
        "vxlanVNI": path.expected_vxlan_vni,
        "geneveContext": dict(path.expected_geneve_context or {}),
        "requiredCounterDirections": list(path.required_counter_directions),
    }


def _multi_vtep_transport_descriptor(path_id):
    from profiles.standalone_multi_vtep.profile import multi_vtep_transport_descriptor
    return multi_vtep_transport_descriptor(path_id)


def _multi_vtep_capture_descriptors(required_paths):
    from profiles.standalone_multi_vtep.profile import multi_vtep_capture_descriptors
    return multi_vtep_capture_descriptors(required_paths)


def _validate_native_tunnel_options(options, *, encapsulation, path_id, trusted_descriptor=None):
    _require(isinstance(options, Mapping), f"native tunnel options are malformed for {path_id}")
    if encapsulation == "geneve":
        trusted = trusted_descriptor or _multi_vtep_transport_descriptor(path_id)
        _require(trusted.expected_encapsulation == "geneve", f"unexpected Geneve path: {path_id}")
        local_ip, remote_ip = trusted.expected_outer_sources[0], trusted.expected_outer_destinations[0]
        _require(options.get("local_ip") == local_ip, f"native Geneve local_ip option mismatch for {path_id}")
        _require(options.get("remote_ip") == remote_ip, f"native Geneve remote_ip option mismatch for {path_id}")
        _require(str(options.get("dst_port", "6081")) == "6081", f"native Geneve dst_port option mismatch for {path_id}")
    else:
        _require(str(options.get("local_ip", "")).lower() == "flow", f"native tunnel local_ip option mismatch for {path_id}")
        _require(str(options.get("remote_ip", "")).lower() == "flow", f"native tunnel remote_ip option mismatch for {path_id}")
        _require(str(options.get("dst_port", "")) == "4789", f"native VXLAN dst_port option mismatch for {path_id}")
    _require(str(options.get("key", "")).lower() == "flow", f"native tunnel key option mismatch for {path_id}")


def _validate_forwarding_profile(profile: ForwardingProfile, *, phase=CONTROL_PLANE_PHASE_ACTIVE, required_paths=None,
                                 kubernetes_context=None, label=None) -> dict[str, ForwardingPathDescriptor]:
    _require(profile.profile_id in _REQUIRED_PATH_IDS, f"unsupported forwarding profile: {profile.profile_id}")
    if profile.profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes_forwarding import build_profile
        _require(kubernetes_context is not None, "Kubernetes forwarding requires independent phase context")
        trusted = build_profile(kubernetes_context, label=label)
        _require(profile == trusted, "Kubernetes forwarding profile differs from independent phase context")
        _require(set(required_paths if required_paths is not None else _REQUIRED_PATH_IDS[profile.profile_id])
                 == {path.path_id for path in trusted.paths}, "Kubernetes required forwarding paths differ from phase context")
    captures = {capture.vantage_id: capture for capture in profile.captures}
    _require(captures, "missing capture vantage descriptors")
    paths_by_id: dict[str, ForwardingPathDescriptor] = {}
    for path in profile.paths:
        _require(path.observation_phase == phase, f"unsupported forwarding phase: {path.path_id}")
        _require(path.path_id not in paths_by_id, f"duplicate forwarding path identifier: {path.path_id}")
        _require(path.expected_encapsulation in {"vxlan", "geneve"}, f"unsupported forwarding encapsulation: {path.path_id}")
        _require(path.required_capture_vantages, f"missing required capture vantage points for {path.path_id}")
        for vantage_id in path.required_capture_vantages:
            _require(vantage_id in captures, f"missing required capture vantage point: {vantage_id}")
        _require(path.required_counter_directions, f"missing required counter observations for {path.path_id}")
        for direction in path.required_counter_directions:
            _require(direction in {"rx", "tx"}, f"unsupported counter direction {direction} for {path.path_id}")
        if path.expected_encapsulation == "vxlan":
            _require(path.expected_vxlan_vni is not None, f"missing expected VXLAN VNI for {path.path_id}")
        if path.expected_encapsulation == "geneve":
            _require(path.expected_geneve_context is not None, f"missing expected Geneve context for {path.path_id}")
        if profile.profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            trusted = _multi_vtep_transport_descriptor(path.path_id)
            _require((path.expected_encapsulation, path.expected_outer_sources, path.expected_outer_destinations,
                      path.required_capture_vantages, path.source_chassis, path.required_counter_chassis)
                     == (trusted.expected_encapsulation, trusted.expected_outer_sources, trusted.expected_outer_destinations,
                         trusted.required_capture_vantages, trusted.source_chassis, trusted.required_counter_chassis),
                     f"Multi-VTEP path transport differs from trusted topology: {path.path_id}")
        paths_by_id[path.path_id] = path
    for required in (_REQUIRED_PATH_IDS[profile.profile_id] if required_paths is None else required_paths):
        _require(required in paths_by_id, f"missing required forwarding path descriptor: {required}")
    if profile.profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        trusted = _trusted_single_vtep_forwarding_profile(phase)
        _require(profile == trusted, "Standalone Single-VTEP forwarding profile differs from trusted phase topology")
        _require(set(required_paths if required_paths is not None else _REQUIRED_PATH_IDS[profile.profile_id])
                 == {path.path_id for path in trusted.paths}, "Standalone Single-VTEP required forwarding paths differ from trusted phase topology")
    return paths_by_id


def _prime_active_phase_learning(
    *,
    profile: ForwardingProfile,
    adapter: ForwardingPrimitiveAdapter,
    kubernetes_context=None,
) -> None:
    paths_by_id = _validate_forwarding_profile(profile, kubernetes_context=kubernetes_context, label="baseline")
    # Preserve qualified Standalone Single-VTEP/Standalone Multi-VTEP behavior: run deterministic external
    # endpoint fixture provisioning and natural neighbor discovery before
    # active control-plane assertions.
    # External-source paths provision the local FRR endpoint binding first.
    # Learning traffic is not a connectivity assertion; strict checks follow convergence.
    for path in sorted(paths_by_id.values(), key=lambda p: ("external" not in p.source_endpoint, p.path_id)):
        prime = adapter.prime_workload_learning or adapter.generate_workload_traffic
        prime(path)


def _geneve_context_for_packet(context: Mapping[str, Any], packet_type: int) -> dict[str, Any]:
    result = dict(context)
    if packet_type == 0:
        for source, destination in (("sourceLogicalPort", "destinationLogicalPort"),
                                    ("sourcePortBindingUUID", "destinationPortBindingUUID")):
            if source in result and destination in result:
                result[source], result[destination] = result[destination], result[source]
    return result


def _packet_matches_path(packet: Mapping[str, Any], path: ForwardingPathDescriptor) -> bool:
    if packet.get("encapsulation") != path.expected_encapsulation:
        return False
    packet_type = packet.get("type")
    if packet_type not in {0, 8}:
        return False
    forward_identity = (
        packet.get("outerSource") in path.expected_outer_sources
        and packet.get("outerDestination") in path.expected_outer_destinations
        and packet.get("sourceMac") == path.source_workload_mac
        and packet.get("sourceIp") == path.source_workload_ip
        and packet.get("destinationMac") == path.destination_workload_mac
        and packet.get("destinationIp") == path.destination_workload_ip
    )
    reverse_identity = (
        packet.get("outerSource") in path.expected_outer_destinations
        and packet.get("outerDestination") in path.expected_outer_sources
        and packet.get("sourceMac") == path.destination_workload_mac
        and packet.get("sourceIp") == path.destination_workload_ip
        and packet.get("destinationMac") == path.source_workload_mac
        and packet.get("destinationIp") == path.source_workload_ip
    )
    if packet_type == 8 and not forward_identity:
        return False
    if packet_type == 0 and not reverse_identity:
        return False
    if path.expected_encapsulation == "vxlan":
        return packet.get("vni") == path.expected_vxlan_vni
    context = _geneve_context_for_packet(path.expected_geneve_context or {}, packet_type)
    for key, expected_value in context.items():
        observed_value = packet.get(key)
        if expected_value == "present":
            if observed_value in (None, "", 0):
                return False
            continue
        if expected_value == "nonzero":
            if not isinstance(observed_value, int) or observed_value <= 0:
                return False
            continue
        if observed_value != expected_value:
            return False
    return True


def execute_common_attributed_forwarding_test(
    *,
    label: str,
    control_plane_profile: ControlPlaneProfile,
    control_plane_adapter: ControlPlaneObservationAdapter,
    owned_state_profile: OwnedStateProfile,
    owned_state_adapter: OwnedStateObservationAdapter,
    forwarding_profile: ForwardingProfile,
    forwarding_adapter: ForwardingPrimitiveAdapter,
    kubernetes_context=None,
    active_control_plane=None,
) -> Dict[str, Any]:
    paths_by_id = _validate_forwarding_profile(forwarding_profile, kubernetes_context=kubernetes_context, label=label)
    if active_control_plane is not None:
        _require(forwarding_profile.profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP and
                 active_control_plane.get("profileID") == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP and
                 active_control_plane.get("phase") == CONTROL_PLANE_PHASE_ACTIVE,
                 "invalid shared Kubernetes active observation")
        validate_control_plane_observations(active_control_plane, execute=True)
    else:
        active_control_plane = step_call("CONTROL.ACTIVE", execute_common_control_plane_test,
            label=CONTROL_PLANE_PHASE_ACTIVE,
            phase=CONTROL_PLANE_PHASE_ACTIVE,
            profile=control_plane_profile,
            adapter=control_plane_adapter,
        )
    owned_state = step_call("FORWARD.OWNED", execute_common_owned_state_test,
        label=CONTROL_PLANE_PHASE_ACTIVE,
        phase=CONTROL_PLANE_PHASE_ACTIVE,
        profile=owned_state_profile,
        adapter=owned_state_adapter,
    )
    payload = step_call("FORWARD.PACKETS", execute_phase_attributed_forwarding,
        label=label, phase=CONTROL_PLANE_PHASE_ACTIVE,
        forwarding_profile=forwarding_profile, forwarding_adapter=forwarding_adapter,
        required_paths=_REQUIRED_PATH_IDS[forwarding_profile.profile_id],
        kubernetes_context=kubernetes_context,
    )
    payload.update(ownedState=owned_state, activeControlPlane=active_control_plane)
    forwarding_adapter.persist_observation(f"{label}-dataplane.json", payload)
    return payload


def _validate_multi_vtep_capture_contexts(captures, *, phase, label, run_identity=None, required_paths=None):
    from evidence.multi_vtep import validate_multi_vtep_geneve_capture_contexts
    return validate_multi_vtep_geneve_capture_contexts(captures, phase=phase, label=label,
                                                      run_identity=run_identity, required_paths=required_paths)


def execute_phase_attributed_forwarding(*, label: str, phase: str,
                                        forwarding_profile: ForwardingProfile,
                                        forwarding_adapter: ForwardingPrimitiveAdapter,
                                        required_paths: tuple[str, ...],
                                        kubernetes_context=None) -> Dict[str, Any]:
    _require(phase in {CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN}, "invalid forwarding phase")
    _require(required_paths and len(set(required_paths)) == len(required_paths), "invalid required forwarding paths")
    paths_by_id = _validate_forwarding_profile(forwarding_profile, phase=phase, required_paths=required_paths,
                                               kubernetes_context=kubernetes_context, label=label)
    _require(set(paths_by_id) == set(required_paths), "unexpected phase forwarding paths")
    active_captures = forwarding_profile.captures
    if forwarding_profile.profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        active_captures = _multi_vtep_capture_descriptors(required_paths)
        _require(all(capture in forwarding_profile.captures for capture in active_captures),
                 "Multi-VTEP capture descriptors differ from trusted topology")
    capture_targets: dict[str, Mapping[str, Any]] = {}
    capture_entries: list[tuple[str, Any]] = []
    capture_data: dict[str, Mapping[str, Any]] = {}
    path_results: list[dict[str, Any]] = []
    tunnel_identity_by_path: dict[str, Mapping[str, Any]] = {}
    counters_before_by_chassis: dict[str, Mapping[str, Any]] = {}
    counters_before_by_tunnel: dict[tuple[str, str], Mapping[str, Any]] = {}
    counter_requirements_by_tunnel: dict[tuple[str, str], set[str]] = {}
    counters_after_by_chassis: dict[str, Mapping[str, Any]] = {}
    primary_error: Exception | None = None
    cleanup_error: Exception | None = None

    for path in paths_by_id.values():
        if path.path_id in tunnel_identity_by_path:
            continue
        tunnel_identity = forwarding_adapter.read_native_tunnel_identity(path.source_chassis, path.expected_encapsulation)
        _require(isinstance(tunnel_identity, Mapping), f"native tunnel identity observation is malformed for {path.path_id}")
        _require(
            isinstance(tunnel_identity.get("name"), str) and tunnel_identity.get("name"),
            f"native tunnel name is missing for {path.path_id}",
        )
        _require(
            tunnel_identity.get("type") == path.expected_encapsulation,
            f"native tunnel encapsulation mismatch for {path.path_id}",
        )
        _require(
            isinstance(tunnel_identity.get("ofport"), int) and tunnel_identity["ofport"] > 0,
            f"native tunnel ofport is missing for {path.path_id}",
        )
        _require(
            isinstance(tunnel_identity.get("portName"), str) and tunnel_identity.get("portName"),
            f"native tunnel port identity is missing for {path.path_id}",
        )
        _require(
            tunnel_identity.get("bridge") == "br-int",
            f"native tunnel bridge membership mismatch for {path.path_id}",
        )
        _validate_native_tunnel_options(tunnel_identity.get("options"),
                                        encapsulation=path.expected_encapsulation, path_id=path.path_id,
                                        trusted_descriptor=path if forwarding_profile.profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else None)
        if path.expected_encapsulation == "geneve":
            _require(tunnel_identity.get("sourceChassis") == path.source_chassis,
                     f"native Geneve chassis mismatch for {path.path_id}")
        tunnel_identity_by_path[path.path_id] = tunnel_identity
        tunnel_key = (path.required_counter_chassis, str(tunnel_identity["ofport"]))
        if tunnel_key not in counters_before_by_tunnel:
            if path.required_counter_chassis not in counters_before_by_chassis:
                counters_before_by_chassis[path.required_counter_chassis] = forwarding_adapter.read_tunnel_counters(
                    path.required_counter_chassis
                )
            counters_before = counters_before_by_chassis[path.required_counter_chassis]
            _require(
                isinstance(counters_before, Mapping),
                f"native tunnel counters observation is malformed for {path.path_id}",
            )
            counters_before_by_tunnel[tunnel_key] = dict(counters_before.get(str(tunnel_identity["ofport"])) or {})
        requirement = counter_requirements_by_tunnel.setdefault(tunnel_key, set())
        requirement.update(path.required_counter_directions)

    try:
        for capture in active_captures:
            target = forwarding_adapter.resolve_capture_namespace_identity(capture.vantage_id)
            _require(isinstance(target, Mapping), f"capture namespace identity is malformed for {capture.vantage_id}")
            capture_targets[capture.vantage_id] = target
            handle = forwarding_adapter.start_bounded_packet_capture(
                label,
                capture.vantage_id,
                target,
                capture.capture_filter,
            )
            capture_entries.append((capture.vantage_id, handle))
        for _vantage_id, handle in capture_entries:
            forwarding_adapter.wait_capture_readiness(handle)

        for path in paths_by_id.values():
            for vantage_id in path.required_capture_vantages:
                forwarding_adapter.verify_capture_namespace_identity(vantage_id, capture_targets[vantage_id])
            connectivity = forwarding_adapter.generate_workload_traffic(path)
            forwarding_adapter.verify_workload_connectivity(path, connectivity)
            for _vantage_id, handle in capture_entries:
                forwarding_adapter.assert_capture_running(handle, path.path_id)
            path_results.append({"pathID": path.path_id, "sourceEndpointID": path.source_endpoint, "destinationEndpointID": path.destination_endpoint, "connectivity": dict(connectivity), "trafficEvidence": dict(connectivity)})

        stop_result = forwarding_adapter.stop_packet_capture([handle for _vantage_id, handle in capture_entries])
        _require(isinstance(stop_result, Mapping), "capture termination observation is malformed")
        _require(stop_result.get("complete") is True, "failed or incomplete capture termination")
        for vantage_id, handle in capture_entries:
            data = forwarding_adapter.read_captured_packet_data(handle)
            _require(isinstance(data, Mapping), f"captured packet observation is malformed for {vantage_id}")
            sha = data.get("sha256")
            _require(
                isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None,
                f"captured packet integrity hash is missing for {vantage_id}",
            )
            packets = data.get("packets")
            _require(isinstance(packets, list), f"captured packet list is malformed for {vantage_id}")
            capture_data[vantage_id] = data
        if forwarding_profile.profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            context = _validate_multi_vtep_capture_contexts(capture_data, phase=phase, label=label, required_paths=required_paths)
            for path in paths_by_id.values():
                if path.expected_encapsulation == "geneve":
                    key = (path.expected_geneve_context or {}).get("tunnelKey")
                    _require(type(key) is int and key == context["a-to-b-geneve"]["tunnelKey"],
                             f"Geneve SBDB tunnel key changed during capture: {path.path_id}")
    except Exception as error:  # noqa: BLE001
        primary_error = error
    finally:
        if primary_error is not None:
            try:
                forwarding_adapter.stop_packet_capture([handle for _vantage_id, handle in capture_entries])
            except Exception as error:  # noqa: BLE001
                cleanup_error = error
    if primary_error is not None:
        if cleanup_error is not None:
            raise RuntimeError(f"{primary_error}\ncleanup failure: {cleanup_error}") from primary_error
        raise RuntimeError(str(primary_error)) from primary_error

    packets_by_vantage = {
        vantage: list(payload.get("packets") or [])
        for vantage, payload in capture_data.items()
    }

    by_id = {entry["pathID"]: entry for entry in path_results}
    for path_id, path in paths_by_id.items():
        matches: list[Mapping[str, Any]] = []
        matched_vantages = set()
        matched_by_vantage = {}
        for vantage_id in path.required_capture_vantages:
            vantage_packets = packets_by_vantage.get(vantage_id) or []
            vantage_matches = [
                packet for packet in vantage_packets
                if isinstance(packet, Mapping) and _packet_matches_path(packet, path)
            ]
            if vantage_matches:
                matched_vantages.add(vantage_id)
                matched_by_vantage[vantage_id] = vantage_matches
                matches.extend(vantage_matches)
        _require(matches, f"missing packet attribution for {path_id}")
        _require(
            matched_vantages == set(path.required_capture_vantages),
            f"missing required capture vantage point for {path_id}",
        )
        tunnel_identity = tunnel_identity_by_path[path_id]
        request_packets = [packet for packet in matches if packet.get("type") == 8]
        reply_packets = [packet for packet in matches if packet.get("type") == 0]
        _require(request_packets, f"missing ICMP request packet attribution for {path_id}")
        _require(reply_packets, f"missing ICMP reply packet attribution for {path_id}")
        for packet in matches:
            _require(
                isinstance(packet.get("id"), int) and isinstance(packet.get("seq"), int),
                f"missing ICMP identifier/sequence attribution for {path_id}",
            )
        _require_icmp_pair(request_packets, reply_packets, path_id)
        _require_common_vantage_pair(matched_by_vantage, path.required_capture_vantages, path_id)
        observed_sources = sorted({str(packet.get("outerSource")) for packet in matches})
        observed_destinations = sorted({str(packet.get("outerDestination")) for packet in matches})
        by_id[path_id].update({
            "expected": _forwarding_path_expectations(path),
            "observed": {
                "packetEvidence": matches,
                "matchedCaptureVantages": sorted(matched_vantages),
                "outerSources": observed_sources,
                "outerDestinations": observed_destinations,
                "nativeTunnel": {
                    "name": tunnel_identity.get("name"),
                    "uuid": tunnel_identity.get("uuid"),
                    "type": tunnel_identity.get("type"),
                    "ofport": tunnel_identity.get("ofport"),
                    "portName": tunnel_identity.get("portName"),
                    "bridge": tunnel_identity.get("bridge"),
                    "options": tunnel_identity.get("options"),
                    "sourceChassis": tunnel_identity.get("sourceChassis"),
                },
                "icmpBuckets": {
                    "requestPackets": len(request_packets),
                    "replyPackets": len(reply_packets),
                },
            },
            "assertions": [
                "capture-vantage-coverage",
                "outer-endpoint-attribution",
                "inner-endpoint-attribution",
                "icmp-request-reply-buckets",
                "icmp-identifier-sequence-correlation",
                "native-tunnel-identity-correlation",
            ],
        })

    tunnel_counter_assertions: list[dict[str, Any]] = []
    for (chassis, tunnel_port), before in sorted(counters_before_by_tunnel.items()):
        if chassis not in counters_after_by_chassis:
            counters_after_by_chassis[chassis] = forwarding_adapter.read_tunnel_counters(chassis)
        counters_after = counters_after_by_chassis[chassis]
        _require(tunnel_port in counters_after, f"missing post-traffic counter observation for tunnel {tunnel_port} on {chassis}")
        after = counters_after.get(tunnel_port) or {}
        before_rx = before.get("rx packets")
        before_tx = before.get("tx packets")
        after_rx = after.get("rx packets")
        after_tx = after.get("tx packets")
        _require(
            isinstance(before_rx, int) and isinstance(before_tx, int)
            and isinstance(after_rx, int) and isinstance(after_tx, int),
            f"malformed tunnel counters for tunnel {tunnel_port} on {chassis}",
        )
        required_directions = counter_requirements_by_tunnel.get((chassis, tunnel_port), set())
        if "rx" in required_directions:
            _require(
                after_rx > before_rx,
                f"tunnel RX counter did not advance for tunnel {tunnel_port} on {chassis}",
            )
        if "tx" in required_directions:
            _require(
                after_tx > before_tx,
                f"tunnel TX counter did not advance for tunnel {tunnel_port} on {chassis}",
            )
        tunnel_counter_assertions.append({
            "chassis": chassis,
            "ofport": tunnel_port,
            "requiredDirections": sorted(required_directions),
            "before": {"rx": before_rx, "tx": before_tx},
            "after": {"rx": after_rx, "tx": after_tx},
            "sharedAggregateCounter": True,
            "assertions": [
                "exact-native-tunnel-counter-correlation",
                "no-per-path-aggregate-counter-overclaim",
            ],
        })

    payload: Dict[str, Any] = {
        "profileID": forwarding_profile.profile_id,
        "phase": phase,
        "captureVantages": [capture.__dict__ for capture in active_captures],
        "packetEvidenceByCapture": {key: dict(value) for key, value in capture_data.items()},
        "tunnelCounterAssertions": tunnel_counter_assertions,
        "paths": [by_id[path_id] for path_id in sorted(by_id)],
    }
    return payload


def phase_forwarding_observations(payload: Mapping[str, Any]) -> Dict[str, Any]:
    return {**payload, "observations": payload["paths"], "observedPathIDs": [item["pathID"] for item in payload["paths"]]}


def validate_control_plane_observations(payload: Mapping[str, Any], *, execute: bool) -> None:
    _require(
        isinstance(payload.get("gobgpRibBySpeaker"), dict) and payload["gobgpRibBySpeaker"],
        "missing independent GoBGP RIB observations",
    )
    for speaker, routes in payload["gobgpRibBySpeaker"].items():
        _require(isinstance(speaker, str) and speaker, "invalid GoBGP speaker identity")
        _require(isinstance(routes, list), f"malformed GoBGP routes for speaker {speaker}")
    _require(isinstance(payload.get("frrRib"), list) and payload["frrRib"], "missing independent FRR RIB observations")

    sessions = payload.get("sessions")
    _require(isinstance(sessions, dict) and sessions, "missing BGP readiness sessions")
    if execute:
        _require(
            isinstance(payload.get("importStatusBySpeaker"), dict) and payload["importStatusBySpeaker"],
            "missing import-status receipts for execute phase",
        )


def _validate_forwarding_path_observation(item: Mapping[str, Any], *, trusted_descriptor=None) -> str:
    path_id = item.get("pathID")
    _require(isinstance(path_id, str) and path_id, "missing forwarding pathID")
    expected = item.get("expected") if isinstance(item.get("expected"), Mapping) else item
    observed = item.get("observed") if isinstance(item.get("observed"), Mapping) else item

    _require(expected.get("encapsulation") in {"vxlan", "geneve"}, f"invalid encapsulation for {path_id}")
    _require(
        expected.get("trafficDirection") in {"to-remote", "to-local", "east-west"},
        f"invalid traffic direction for {path_id}",
    )
    required_vantages = expected.get("requiredCaptureVantages")
    _require(
        isinstance(required_vantages, list) and required_vantages,
        f"missing required capture vantage declaration for {path_id}",
    )

    packets = observed.get("packetEvidence")
    _require(isinstance(packets, list) and packets, f"missing packet attribution for {path_id}")
    request_packets = [packet for packet in packets if isinstance(packet, Mapping) and packet.get("type") == 8]
    reply_packets = [packet for packet in packets if isinstance(packet, Mapping) and packet.get("type") == 0]
    _require(request_packets, f"missing ICMP request packet attribution for {path_id}")
    _require(reply_packets, f"missing ICMP reply packet attribution for {path_id}")
    for packet in packets:
        _require(isinstance(packet, Mapping), f"malformed packet attribution for {path_id}")
        _require(
            isinstance(packet.get("outerSource"), str) and packet.get("outerSource")
            and isinstance(packet.get("outerDestination"), str) and packet.get("outerDestination"),
            f"missing outer tunnel identity for {path_id}",
        )
        _require(
            isinstance(packet.get("sourceMac"), str) and packet.get("sourceMac")
            and isinstance(packet.get("destinationMac"), str) and packet.get("destinationMac")
            and isinstance(packet.get("sourceIp"), str) and packet.get("sourceIp")
            and isinstance(packet.get("destinationIp"), str) and packet.get("destinationIp"),
            f"missing inner workload identity for {path_id}",
        )
        _require(packet.get("type") in {0, 8}, f"unexpected traffic protocol for {path_id}")
        _require(
            isinstance(packet.get("id"), int) and isinstance(packet.get("seq"), int),
            f"missing ICMP identifier/sequence attribution for {path_id}",
        )

    _require_icmp_pair(request_packets, reply_packets, path_id)
    tunnel = observed.get("nativeTunnel") if isinstance(observed.get("nativeTunnel"), Mapping) else {}
    _require(tunnel, f"missing tunnel identity for {path_id}")
    _require(isinstance(tunnel.get("name"), str) and tunnel["name"], f"missing tunnel name for {path_id}")
    _require(isinstance(tunnel.get("uuid"), str) and tunnel.get("uuid"), f"missing tunnel interface UUID for {path_id}")
    _require(tunnel.get("type") == expected.get("encapsulation"), f"tunnel encapsulation mismatch for {path_id}")
    _require(isinstance(tunnel.get("ofport"), int) and tunnel["ofport"] > 0, f"missing tunnel ofport for {path_id}")
    _require(isinstance(tunnel.get("portName"), str) and tunnel.get("portName"), f"missing tunnel port identity for {path_id}")
    _require(tunnel.get("bridge") == "br-int", f"unexpected tunnel bridge membership for {path_id}")
    _validate_native_tunnel_options(tunnel.get("options"), encapsulation=expected["encapsulation"], path_id=path_id,
                                    trusted_descriptor=trusted_descriptor)
    if expected.get("encapsulation") == "vxlan":
        _require(
            isinstance(expected.get("vxlanVNI"), int) and expected.get("vxlanVNI", 0) > 0,
            f"missing VXLAN VNI expectation for {path_id}",
        )
    if expected.get("encapsulation") == "geneve":
        trusted = trusted_descriptor or _multi_vtep_transport_descriptor(path_id)
        local_ip, remote_ip = trusted.expected_outer_sources[0], trusted.expected_outer_destinations[0]
        _require(tunnel.get("sourceChassis") == trusted.source_chassis,
                 f"native Geneve chassis mismatch for {path_id}")
        _require(expected.get("outerSourceCandidates") == [local_ip]
                 and expected.get("outerDestinationCandidates") == [remote_ip],
                 f"Geneve outer endpoints differ from trusted topology: {path_id}")
        for packet in packets:
            outer_pair = (local_ip, remote_ip) if packet["type"] == 8 else (remote_ip, local_ip)
            _require((packet["outerSource"], packet["outerDestination"]) == outer_pair,
                     f"Geneve packet outer endpoints mismatch for {path_id}")
        context = expected.get("geneveContext")
        _require(isinstance(context, dict) and context, f"missing Geneve context expectation for {path_id}")
        for packet in packets:
            for key, expected_value in _geneve_context_for_packet(context, packet.get("type")).items():
                observed_value = packet.get(key)
                if expected_value == "present":
                    _require(observed_value not in (None, "", 0), f"missing Geneve context field {key} for {path_id}")
                elif expected_value == "nonzero":
                    _require(
                        isinstance(observed_value, int) and observed_value > 0,
                        f"invalid Geneve context field {key} for {path_id}",
                    )
                else:
                    _require(observed_value == expected_value, f"Geneve context mismatch for {path_id}: {key}")
    matched_vantages = observed.get("matchedCaptureVantages")
    _require(
        isinstance(matched_vantages, list) and set(matched_vantages) == set(required_vantages),
        f"missing required capture vantage coverage for {path_id}",
    )
    return path_id


def validate_forwarding_observations(payload: Mapping[str, Any], *, profile_id: str, run_identity: str | None = None, evidence_dir=None) -> None:
    _require(payload.get("profileID") == profile_id, "forwarding profile identity mismatch")
    owned_state = _require_observation_dict(payload, "ownedState")
    validate_owned_state_observations(owned_state, profile_id=profile_id)
    active_control_plane = _require_observation_dict(payload, "activeControlPlane")
    validate_control_plane_observations(active_control_plane, execute=True)
    _validate_phase_forwarding_evidence(payload, profile_id=profile_id, required_paths=_REQUIRED_PATH_IDS[profile_id], phase=CONTROL_PLANE_PHASE_ACTIVE,
                                        label=CONTROL_PLANE_PHASE_BASELINE, run_identity=run_identity, evidence_dir=evidence_dir)


def _capture_replay_path(capture_payload, *, capture_id, label, evidence_dir=None):
    path = capture_payload.get("pcapPath")
    _require(isinstance(path, str) and path and Path(path).is_absolute()
             and ".." not in Path(path).parts and Path(path).name == f"{label}-{capture_id}.pcap",
             f"missing or invalid original PCAP path for {capture_id}")
    # The archive may be relocated explicitly by the caller. Never follow a
    # path from evidence outside the independently supplied evidence directory.
    source = Path(path) if evidence_dir is None else Path(evidence_dir) / Path(path).name
    _require(source.is_file() and not source.is_symlink(), f"independent PCAP replay failed: missing or invalid original PCAP for {capture_id}")
    return source


def _replay_single_vtep_capture(capture_id: str, capture_payload: Mapping[str, Any], *, phase: str = CONTROL_PLANE_PHASE_ACTIVE,
                          label: str | None = None, evidence_dir=None) -> Mapping[str, Any]:
    """Reopen the original capture without consulting a live runtime."""
    path = capture_payload.get("pcapPath")
    _require(isinstance(path, str) and path and Path(path).is_absolute(),
             f"missing or invalid original PCAP path for {capture_id}")
    try:
        from evidence.single_vtep import replay_single_vtep_vxlan
        source = (Path(path) if label is None and evidence_dir is None else
                  _capture_replay_path(capture_payload, capture_id=capture_id, label=label, evidence_dir=evidence_dir))
        replayed = replay_single_vtep_vxlan(source, phase=phase)
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        raise RuntimeError(f"independent PCAP replay failed for {capture_id}: {error}") from error

    for field in ("sha256", "pcapIntegrity", "packets"):
        _require(field in replayed and field in capture_payload
                 and _canonical(replayed[field]) == _canonical(capture_payload[field]),
                 f"independent PCAP replay {field} mismatch for {capture_id}")
    return replayed


def _replay_multi_vtep_capture(capture_id, capture_payload, *, phase, label, context, evidence_dir=None):
    source = _capture_replay_path(capture_payload, capture_id=capture_id, label=label, evidence_dir=evidence_dir)
    try:
        from evidence.multi_vtep import replay_standalone_multi_vtep_underlay
        replayed = replay_standalone_multi_vtep_underlay(source, geneve_context_by_path=context,
                                         survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN)
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        raise RuntimeError(f"independent Multi-VTEP PCAP replay failed for {capture_id}: {error}") from error
    for field in ("sha256", "pcapIntegrity", "packets", "geneveSBDBContext"):
        _require(field in replayed and field in capture_payload
                 and _canonical(replayed[field]) == _canonical(capture_payload[field]),
                 f"independent Multi-VTEP PCAP replay {field} mismatch for {capture_id}")
    return replayed


def _validate_phase_forwarding_evidence(payload, *, profile_id, required_paths, phase=CONTROL_PLANE_PHASE_ACTIVE,
                                        label=CONTROL_PLANE_PHASE_BASELINE, run_identity=None, evidence_dir=None):
    _require(payload.get("profileID") == profile_id, "forwarding profile identity mismatch")
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes_forwarding import validate_phase
        _require(evidence_dir is not None and run_identity, "Kubernetes forwarding requires original phase evidence and run identity")
        profile = validate_phase(payload, evidence_dir=evidence_dir, run_identity=run_identity, label=label)
        _require(set(required_paths) == {path.path_id for path in profile.paths}
                 and all(path.observation_phase == phase for path in profile.paths),
                 "Kubernetes forwarding required paths or phase mismatch")
        return
    capture_vantages = payload.get("captureVantages")
    _require(isinstance(capture_vantages, list) and capture_vantages, "missing capture vantage observations")
    packet_by_capture = payload.get("packetEvidenceByCapture")
    _require(isinstance(packet_by_capture, dict) and packet_by_capture, "missing captured packet observations")
    trusted_paths = None
    replayed_by_capture = {}
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        _require(payload.get("phase") == phase, "Standalone Single-VTEP forwarding phase identity mismatch")
        trusted = _trusted_single_vtep_forwarding_profile(phase)
        trusted_paths = {path.path_id: path for path in trusted.paths}
        _require(set(required_paths) == set(trusted_paths), "Standalone Single-VTEP required forwarding paths differ from trusted phase topology")
        _require(_canonical(capture_vantages) == _canonical([capture.__dict__ for capture in trusted.captures]),
                 "Standalone Single-VTEP capture vantage descriptors differ from trusted phase topology")
        _require(set(packet_by_capture) == {capture.vantage_id for capture in trusted.captures},
                 "Standalone Single-VTEP capture coverage differs from trusted phase topology")
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        _require(payload.get("phase") == phase, "Multi-VTEP forwarding phase identity mismatch")
        context = _validate_multi_vtep_capture_contexts(packet_by_capture, phase=phase, label=label,
                                                       run_identity=run_identity, required_paths=required_paths)
        _require(_canonical(capture_vantages) == _canonical([v.__dict__ for v in _multi_vtep_capture_descriptors(required_paths)]),
                 "Multi-VTEP capture vantage descriptors differ from topology")
        from profiles.standalone_multi_vtep.profile import build_standalone_multi_vtep_phase_forwarding_profile
        trusted = build_standalone_multi_vtep_phase_forwarding_profile(context, phase=phase, required_paths=required_paths)
        trusted_paths = {path.path_id: path for path in trusted.paths}
    for capture_id, capture_payload in packet_by_capture.items():
        _require(isinstance(capture_id, str) and capture_id, "captured packet vantage identity is malformed")
        _require(isinstance(capture_payload, Mapping), f"captured packet payload is malformed for {capture_id}")
        _require(
            isinstance(capture_payload.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", capture_payload["sha256"]) is not None,
            f"captured packet integrity hash is missing for {capture_id}",
        )
        _require(
            isinstance(capture_payload.get("packets"), list),
            f"captured packet list is malformed for {capture_id}",
        )
        integrity = capture_payload.get("pcapIntegrity")
        _require(isinstance(integrity, Mapping), f"captured packet integrity details are missing for {capture_id}")
        _require(
            integrity.get("structurallyValid") is True,
            f"captured packet structure is invalid for {capture_id}",
        )
        record_count = integrity.get("recordCount")
        decoded_count = integrity.get("decodedPacketCount")
        _require(
            isinstance(record_count, int) and record_count > 0,
            f"captured packet record count is invalid for {capture_id}",
        )
        _require(
            isinstance(decoded_count, int) and decoded_count >= 0 and decoded_count <= record_count,
            f"captured packet decoded count is invalid for {capture_id}",
        )
        if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            replayed_by_capture[capture_id] = _replay_single_vtep_capture(capture_id, capture_payload, phase=phase,
                                                                   label=label, evidence_dir=evidence_dir)
        elif profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            replayed_by_capture[capture_id] = _replay_multi_vtep_capture(capture_id, capture_payload, phase=phase,
                                                                   label=label, context=context, evidence_dir=evidence_dir)
    tunnel_counter_assertions = payload.get("tunnelCounterAssertions")
    _require(
        isinstance(tunnel_counter_assertions, list) and tunnel_counter_assertions,
        "missing native tunnel counter correlation assertions",
    )
    for assertion in tunnel_counter_assertions:
        _require(isinstance(assertion, Mapping), "malformed native tunnel counter assertion")
        required_directions = assertion.get("requiredDirections")
        _require(
            isinstance(required_directions, list) and required_directions,
            "native tunnel counter assertion is missing required directions",
        )
        before = _require_observation_dict(assertion, "before")
        after = _require_observation_dict(assertion, "after")
        _require(
            isinstance(before.get("rx"), int) and isinstance(before.get("tx"), int)
            and isinstance(after.get("rx"), int) and isinstance(after.get("tx"), int),
            "native tunnel counter assertion is malformed",
        )
        if "rx" in required_directions:
            _require(after["rx"] > before["rx"], "native tunnel RX counter did not advance")
        if "tx" in required_directions:
            _require(after["tx"] > before["tx"], "native tunnel TX counter did not advance")
    paths = payload.get("paths")
    _require(isinstance(paths, list) and paths, "missing attributed forwarding path observations")
    by_id = {}
    for item in paths:
        _require(isinstance(item, Mapping), "malformed forwarding path observation")
        path_id = _validate_forwarding_path_observation(item)
        _require(path_id not in by_id, f"conflicting forwarding observation pathID: {path_id}")
        observed = item["observed"]
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            trusted = _multi_vtep_transport_descriptor(path_id)
            _require(item["expected"]["encapsulation"] == trusted.expected_encapsulation
                     and item["expected"]["requiredCaptureVantages"] == list(trusted.required_capture_vantages),
                     f"Multi-VTEP path capture or encapsulation differs from trusted topology: {path_id}")
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP and item["expected"]["encapsulation"] == "geneve":
            key = context["a-to-b-geneve"]["tunnelKey"]
            expected_key = item["expected"]["geneveContext"].get("tunnelKey")
            _require(type(expected_key) is int and expected_key == key and all(type(p.get("tunnelKey")) is int and p["tunnelKey"] == key
                     for p in observed["packetEvidence"]), f"Geneve context tunnel key differs from attribution: {path_id}")
        required_vantages = item["expected"]["requiredCaptureVantages"]
        attributed = observed["packetEvidence"]
        if trusted_paths is not None:
            descriptor = trusted_paths.get(path_id)
            identity = "Standalone Single-VTEP" if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP else "Multi-VTEP"
            _require(descriptor is not None, f"unexpected {identity} forwarding path: {path_id}")
            _require(item.get("sourceEndpointID") == descriptor.source_endpoint
                     and item.get("destinationEndpointID") == descriptor.destination_endpoint,
                     f"{identity} endpoint identity differs from trusted phase topology: {path_id}")
            _require(_canonical(item["expected"]) == _canonical(_forwarding_path_expectations(descriptor)),
                     f"{identity} path expectations differ from trusted phase topology: {path_id}")
            if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
                _require(observed["nativeTunnel"].get("sourceChassis") == descriptor.source_chassis,
                         f"Multi-VTEP tunnel chassis differs from trusted topology: {path_id}")
            replay_matches = {v: [p for p in replayed_by_capture[v]["packets"] if _packet_matches_path(p, descriptor)]
                              for v in descriptor.required_capture_vantages}
            _require_common_vantage_pair(replay_matches, descriptor.required_capture_vantages, path_id)
            _require(_canonical(attributed) == _canonical([p for v in descriptor.required_capture_vantages for p in replay_matches[v]]),
                     f"{identity} path packet attribution differs from trusted phase replay: {path_id}")
        matched = {v: [p for p in packet_by_capture.get(v, {}).get("packets", []) if p in attributed]
                   for v in required_vantages}
        _require_common_vantage_pair(matched, required_vantages, path_id)
        _require(all(any(p in records for records in matched.values()) for p in attributed),
                 f"attributed packet missing from capture observations for {path_id}")
        by_id[path_id] = item
    _require(set(by_id) == set(required_paths), "missing or unexpected required forwarding path observation")
    if "observations" in payload:
        _require(_canonical(payload["observations"]) == _canonical(paths), "forwarding observation aliases disagree")


def validate_owned_state_observations(payload: Mapping[str, Any], *, profile_id: str) -> None:
    _require(payload.get("status") == "PASS", "owned-state status is not PASS")
    _require(payload.get("profileID") == profile_id, "owned-state profile identity mismatch")
    _require(payload.get("phase") in {CONTROL_PLANE_PHASE_BASELINE, CONTROL_PLANE_PHASE_ACTIVE}, "owned-state phase is invalid")
    chassis = payload.get("chassis")
    _require(isinstance(chassis, dict) and chassis, "missing owned-state chassis observations")
    expected_count = 1 if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP else 2
    _require(
        len(chassis) == expected_count,
        f"owned-state chassis observation count mismatch for profile {profile_id}",
    )
    for chassis_key, observation in chassis.items():
        _require(isinstance(chassis_key, str) and chassis_key, "owned-state chassis key is invalid")
        _require(isinstance(observation, dict), f"owned-state observation is malformed for chassis {chassis_key}")
        _require(observation.get("status") == "PASS", f"owned-state chassis status is not PASS for {chassis_key}")
        expected = _require_observation_dict(observation, "expected")
        observed = _require_observation_dict(observation, "observed")
        assertions = observation.get("assertions")
        _require(isinstance(assertions, list) and assertions, f"missing owned-state assertions for {chassis_key}")
        _require(
            observed.get("chassisIdentity") == expected.get("chassisIdentity"),
            f"owned-state chassis identity mismatch for {chassis_key}",
        )
        runtime_identity = _require_observation_dict(observed, "runtimeIdentity")
        _require(
            runtime_identity.get("localChassis") == expected.get("chassisIdentity"),
            f"runtime local chassis mismatch for {chassis_key}",
        )
        ownership_marker = _require_observation_dict(observed, "ownershipMarker")
        _require(
            ownership_marker.get("controller") == expected.get("ownershipController")
            and ownership_marker.get("target") == expected.get("ownershipTarget"),
            f"ownership marker mismatch for {chassis_key}",
        )
        _require(
            isinstance(observed.get("ovnSBChassisUUID"), str) and observed.get("ovnSBChassisUUID"),
            f"missing OVN SB chassis UUID for {chassis_key}",
        )
        _require(expected.get("ovnSBChassisUUID") is None or
                 observed.get("ovnSBChassisUUID") == expected["ovnSBChassisUUID"],
                 f"OVN SB chassis UUID mismatch for {chassis_key}")
        fdb = observed.get("fdb")
        neighbor = observed.get("neighbor")
        _require(isinstance(fdb, list), f"owned-state FDB observation is malformed for {chassis_key}")
        _require(isinstance(neighbor, list), f"owned-state neighbor observation is malformed for {chassis_key}")
        _require(isinstance(observed.get("nativeTunnel"), dict), f"owned-state native tunnel is missing for {chassis_key}")
        counters = observed.get("nativeTunnelCounters")
        _require(isinstance(counters, dict), f"owned-state native tunnel counters are missing for {chassis_key}")
        tunnel_port = str(observed.get("nativeTunnel", {}).get("ofport", ""))
        _require(tunnel_port and tunnel_port in counters, f"owned-state native tunnel counters are unrelated for {chassis_key}")


def _require_uuid(value: Any, label: str) -> str:
    _require(isinstance(value, str) and value, f"{label} is missing")
    try:
        return str(uuid.UUID(value))
    except ValueError as error:
        raise RuntimeError(f"{label} is not a valid UUID: {value!r}") from error


def read_export_route_receipts(status: Mapping[str, Any], *, speaker_id: str) -> list[Mapping[str, Any]]:
    """Adapt Go ExportResult.Applied (OwnedType2Route) to lifecycle observations."""
    _require(isinstance(status, Mapping), "export status is malformed")
    _require(not status.get("Error"), "export status reports an error")
    result = status.get("Result")
    _require(isinstance(result, Mapping), "export result is missing")
    applied = result.get("Applied")
    _require("Applied" in result and (applied is None or isinstance(applied, list)),
             "route receipt observations are malformed")
    receipts = []
    for item in applied or []:
        _require(isinstance(item, Mapping), "route receipt observation is malformed")
        endpoint = item.get("Endpoint")
        _require(isinstance(endpoint, Mapping), "route receipt endpoint is missing")
        addresses = endpoint.get("IPAddresses")
        _require(isinstance(addresses, list) and all(isinstance(a, str) for a in addresses),
                 "route receipt IPAddresses is malformed")
        _require(endpoint.get("MACOnly") is False, "lifecycle export receipt is not a MAC/IP endpoint")
        ip = None
        # Match domain.PrimaryIP: first parseable address, preserving host bits in CIDR.
        for address in addresses:
            address = address.strip()
            try:
                if "%" in address:
                    continue
                if "/" in address:
                    host, prefix = address.split("/", 1)
                    if not prefix.isascii() or not prefix.isdecimal():
                        continue
                    parsed = ipaddress.ip_interface(address).ip
                else:
                    parsed = ipaddress.ip_address(address)
                ip = str(getattr(parsed, "ipv4_mapped", None) or parsed)
                break
            except ValueError:
                continue
        _require(ip is not None, "route receipt endpoint IP is missing")
        receipts.append({
            "pathUUID": item.get("PathUUID"),
            "speakerID": speaker_id,
            "chassisID": speaker_id,
            "endpoint": {"id": endpoint.get("EndpointID"), "mac": endpoint.get("MACAddress"), "ip": ip},
        })
    return _normalize_route_receipts(receipts)


def _normalize_route_receipts(receipts: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    normalized: list[Mapping[str, Any]] = []
    seen_path_ids: set[str] = set()
    for receipt in receipts:
        _require(isinstance(receipt, Mapping), "route receipt observation is malformed")
        endpoint = receipt.get("endpoint") if isinstance(receipt.get("endpoint"), Mapping) else {}
        path_uuid = _require_uuid(receipt.get("pathUUID"), "route receipt pathUUID")
        endpoint_mac = endpoint.get("mac")
        endpoint_ip = endpoint.get("ip")
        endpoint_id = endpoint.get("id")
        _require(isinstance(endpoint_id, str) and endpoint_id, "route receipt endpoint ID is missing")
        _require(isinstance(endpoint_mac, str) and endpoint_mac, "route receipt endpoint MAC is missing")
        _require(isinstance(endpoint_ip, str) and endpoint_ip, "route receipt endpoint IP is missing")
        _require(path_uuid not in seen_path_ids, f"conflicting duplicate route pathUUID observations: {path_uuid}")
        seen_path_ids.add(path_uuid)

        speaker_id = receipt.get("speakerID")
        chassis_id = receipt.get("chassisID")
        if speaker_id is not None:
            _require(isinstance(speaker_id, str) and speaker_id, "route receipt speaker identity is malformed")
        if chassis_id is not None:
            _require(isinstance(chassis_id, str) and chassis_id, "route receipt chassis identity is malformed")

        normalized.append(
            {
                "pathUUID": path_uuid,
                "endpoint": {
                    "id": endpoint_id,
                    "mac": endpoint_mac,
                    "ip": endpoint_ip,
                },
                "speakerID": speaker_id,
                "chassisID": chassis_id,
                "raw": dict(receipt),
            }
        )
    return normalized


def _find_selected_route_receipt(
    receipts: list[Mapping[str, Any]],
    *,
    profile: LifecycleProfile,
) -> Mapping[str, Any]:
    matches = [
        receipt for receipt in receipts
        if (receipt.get("endpoint") or {}).get("mac") == profile.selected_endpoint.endpoint_mac
        and (receipt.get("endpoint") or {}).get("ip") == profile.selected_endpoint.endpoint_ip
    ]
    _require(matches, "missing selected endpoint route receipt")
    _require(len(matches) == 1, "conflicting selected endpoint route receipts")
    return matches[0]


def _extract_forwarding_observations(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    observations = payload.get("observations")
    _require(isinstance(observations, list) and observations, "forwarding observations are missing")
    by_id: dict[str, Mapping[str, Any]] = {}
    for item in observations:
        _require(isinstance(item, Mapping), "forwarding observation item is malformed")
        path_id = item.get("pathID")
        _require(isinstance(path_id, str) and path_id, "forwarding observation pathID is missing")
        _require(path_id not in by_id, f"conflicting forwarding observation pathID: {path_id}")
        by_id[path_id] = item
    return by_id


def _route_identity_from_checks(
    route_checks: Mapping[str, Any],
    *,
    route_id: str,
) -> Mapping[str, str]:
    entry = route_checks.get(route_id)
    _require(isinstance(entry, Mapping), f"missing route check observation for {route_id}")
    gobgp = entry.get("gobgp")
    _require(isinstance(gobgp, Mapping), f"missing GoBGP route check observation for {route_id}")
    mac = gobgp.get("mac")
    ip = gobgp.get("ip")
    _require(isinstance(mac, str) and mac, f"route check MAC is missing for {route_id}")
    _require(isinstance(ip, str) and ip, f"route check IP is missing for {route_id}")
    speaker = entry.get("speaker")
    chassis = entry.get("chassis")
    _require(isinstance(speaker, str) and speaker, f"route check speaker is missing for {route_id}")
    _require(isinstance(chassis, str) and chassis, f"route check chassis is missing for {route_id}")
    return {
        "routeID": route_id,
        "mac": mac,
        "ip": ip,
        "speakerID": speaker,
        "chassisID": chassis,
    }


def _receipt_exists_for_identity(
    receipts: list[Mapping[str, Any]],
    *,
    identity: Mapping[str, str],
) -> bool:
    for receipt in receipts:
        endpoint = receipt.get("endpoint") if isinstance(receipt.get("endpoint"), Mapping) else {}
        if endpoint.get("mac") != identity.get("mac") or endpoint.get("ip") != identity.get("ip"):
            continue
        speaker_id = receipt.get("speakerID")
        chassis_id = receipt.get("chassisID")
        if speaker_id is not None and speaker_id != identity.get("speakerID"):
            continue
        if chassis_id is not None and chassis_id != identity.get("chassisID"):
            continue
        return True
    return False


def read_native_runtime_network(runtime, exporter, policy, status, *, base):
    """Correlate the single-network standalone lab's native configuration and routes."""
    for value in (runtime, exporter, policy, status):
        _require(isinstance(value, Mapping), "native runtime document is malformed")
    _require(runtime.get("exporterConfigPath") == f"{base}/export.json" and
             runtime.get("authorizationPolicyPath") == f"{base}/policy.json",
             "runtime configuration paths mismatch")
    _require(runtime.get("enabled") is True and exporter.get("Enabled") is True,
             "native exporter is not enabled")
    for key in ("localChassis", "installationUID", "nodeUID"):
        value = runtime.get(key)
        _require(isinstance(value, str) and value and policy.get(key) == value,
                 f"runtime/policy identity mismatch: {key}")
    _require(exporter.get("LocalChassis") == runtime["localChassis"], "exporter chassis mismatch")
    recovery = exporter.get("Recovery")
    domain = recovery.get("Domain") if isinstance(recovery, Mapping) else None
    _require(isinstance(domain, Mapping) and domain.get("InstallationUID") == runtime["installationUID"]
             and domain.get("NodeUID") == runtime["nodeUID"], "exporter recovery domain mismatch")
    networks = exporter.get("Networks")
    _require(isinstance(networks, list) and len(networks) == 1 and isinstance(networks[0], Mapping),
             "standalone lab requires exactly one exporter network")
    network = networks[0]
    network_id = network.get("NetworkID")
    _require(isinstance(network_id, str) and network_id and network.get("Enabled") is True,
             "exporter network identity is missing or disabled")
    endpoints = policy.get("endpoints")
    _require(isinstance(endpoints, list) and endpoints, "policy endpoints missing")
    ids = set()
    for endpoint in endpoints:
        _require(isinstance(endpoint, Mapping) and endpoint.get("networkID") == network_id,
                 "policy network identity mismatch")
        eid = endpoint.get("endpointID")
        _require(isinstance(eid, str) and eid and eid not in ids, "invalid policy endpoint identity")
        ids.add(eid)
    receipts = read_export_route_receipts(status, speaker_id="runtime-network-witness")
    _require({r["endpoint"]["id"] for r in receipts} == ids, "exported/policy endpoint identities mismatch")
    for receipt in status["Result"]["Applied"]:
        endpoint = receipt["Endpoint"]
        _require(endpoint.get("NetworkID") == network_id and endpoint.get("VNI") == network.get("VNI"),
                 "exported route network identity mismatch")
    return network_id


def read_native_recovery_ownership(journal, *, allowed_macs):
    """Inspect native Owned.Endpoint rather than silently ignoring missing MACs."""
    normalized = read_native_ownership_receipts(journal)
    record = journal["Record"]
    _require("Pending" in record, "ownership journal Pending is missing")
    foreign = False
    for receipt in record["State"]["Receipts"] or []:
        endpoint = receipt["Owned"].get("Endpoint")
        _require(isinstance(endpoint, Mapping), "native ownership endpoint missing")
        mac = endpoint.get("MACAddress")
        _require(isinstance(mac, str) and re.fullmatch(r"[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}", mac),
                 "native ownership MAC missing or malformed")
        foreign = foreign or mac.lower() not in allowed_macs
    return {"pending": record["Pending"], "receiptCount": len(normalized), "pathUUIDs": sorted(_collect_owned_path_ids(normalized)), "foreignOwnershipAdopted": foreign}


def read_native_ownership_receipts(journal: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Normalize Go exportRecoveryState.Receipts without dropping malformed entries."""
    _require(isinstance(journal, Mapping), "ownership journal is malformed")
    record = journal.get("Record")
    _require(isinstance(record, Mapping), "ownership journal Record is missing")
    state = record.get("State")
    _require(isinstance(state, Mapping), "ownership journal State is missing")
    receipts = state.get("Receipts")
    _require("Receipts" in state and (receipts is None or isinstance(receipts, list)),
             "ownership journal Receipts is malformed")
    normalized = []
    for item in receipts or []:
        _require(isinstance(item, Mapping), "native ownership receipt is malformed")
        owned = item.get("Owned")
        _require(isinstance(owned, Mapping), "native ownership receipt Owned is missing")
        normalized.append({"pathUUID": _require_uuid(owned.get("PathUUID"), "ownership receipt pathUUID")})
    _collect_owned_path_ids(normalized)
    return normalized


def _collect_owned_path_ids(receipts: list[Mapping[str, Any]]) -> set[str]:
    owned: set[str] = set()
    for item in receipts:
        _require(isinstance(item, Mapping), "ownership receipt observation entry is malformed")
        if "owned" in item:
            nested = item["owned"]
            _require(isinstance(nested, Mapping) and "pathUUID" not in item,
                     "ownership receipt observation is ambiguous or malformed")
            candidate = nested.get("pathUUID")
        else:
            candidate = item.get("pathUUID")
        path = _require_uuid(candidate, "ownership receipt pathUUID")
        _require(path not in owned, "duplicate ownership receipt pathUUID")
        owned.add(path)
    return owned


def _require_witness_observation(
    witnesses: Mapping[str, Any],
    *,
    witness_ids: tuple[str, ...],
    label: str,
) -> None:
    _require(isinstance(witnesses, Mapping) and witnesses, f"{label} witness observations are missing")
    for witness_id in witness_ids:
        value = witnesses.get(witness_id)
        _require(
            value not in (None, "", [], {}, ()),
            f"missing mandatory unrelated-state witness observation: {witness_id}",
        )


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _import_state_semantics(value: Mapping[str, Any]) -> dict[str, Any]:
    # Only the native top-level observation timestamp is volatile.
    return {key: item for key, item in value.items() if key != "Time"}


def _healthy_import_status_time(value: Mapping[str, Any]) -> float:
    """Native importer status, not a self-reported recovery summary."""
    _require(isinstance(value, Mapping), "import status is malformed")
    _require(value.get("RecoveryState") == "RUNNING" and value.get("Error", "") == ""
             and value.get("Disabled", False) is False, "import status is not healthy")
    snapshot = value.get("Snapshot")
    _require(isinstance(snapshot, Mapping) and snapshot.get("Authoritative") is True
             and type(snapshot.get("Generation")) is int and snapshot["Generation"] > 0
             and isinstance(snapshot.get("Endpoints"), list) and snapshot["Endpoints"],
             "import snapshot is not authoritative or has no endpoints")
    receipts = value.get("Receipts")
    _require(isinstance(receipts, list) and receipts and all(
        isinstance(item, Mapping) and item.get("Status") == "applied"
        and item.get("Retiring") is False for item in receipts), "import receipts are not active")
    # Withdrawals() in owned_netlink.go is explicitly a bounded diagnostic
    # journal, never restart ownership proof. Its entries are completed
    # withdrawals, not current receipts or pending mutations.
    history = value.get("Withdrawals")
    _require("Withdrawals" in value and (history is None or (
        isinstance(history, list) and len(history) <= 64 and all(
            isinstance(item, Mapping) and item.get("Status") == "withdrawn"
            and item.get("Retiring") is True for item in history))),
        "invalid import withdrawal diagnostic history")
    try:
        stamp = datetime.fromisoformat(value["Time"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("timezone required")
        result = stamp.timestamp()
        if not math.isfinite(result):
            raise ValueError("non-finite timestamp")
        return result
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError) as exc:
        raise RuntimeError("invalid import status timestamp") from exc


def fresh_import_status_ready(status: Mapping[str, Any], previous: Mapping[str, Any], launch_time: Any) -> bool:
    """Require a genuinely new healthy importer observation after launch."""
    try:
        return (type(launch_time) in (int, float) and math.isfinite(launch_time)
                and _healthy_import_status_time(status) > _healthy_import_status_time(previous)
                and _healthy_import_status_time(status) >= launch_time
                and launch_time >= _healthy_import_status_time(previous))
    except (RuntimeError, TypeError, ValueError, OverflowError):
        return False


def require_restarted_import_state(before: Mapping[str, Any], after: Mapping[str, Any], *, launch_time: Any) -> None:
    """Preserve all native semantic state; allow only process-local history reset.

    The restarted importer may lose its completed diagnostic Withdrawals list.
    This is not permission to change current routes, receipts, generations,
    recovery state or the non-restarted sibling's diagnostic history.
    """
    _require(fresh_import_status_ready(after, before, launch_time),
             "missing fresh healthy import-state observation after restart")
    left, right = _import_state_semantics(before), _import_state_semantics(after)
    if right.get("Withdrawals") in (None, []):
        # Only a complete reset to an empty diagnostic history is allowed.
        # Both raw observations are retained. Any new/changed nonempty history
        # must compare exactly, as must every other field.
        right["Withdrawals"] = left["Withdrawals"]
    _require(_canonical(left) == _canonical(right), "import-state observation changed after restart")


def _recovery_sibling_semantics(value: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(value)
    if isinstance(result.get("siblingImportStatus"), Mapping):
        result["siblingImportStatus"] = _import_state_semantics(result["siblingImportStatus"])
    return result


def _require_icmp_pair(requests, replies, path_id):
    _require(bool({(p["id"], p["seq"]) for p in requests} &
                  {(p["id"], p["seq"]) for p in replies}),
             f"missing correlated ICMP request/reply for {path_id}")


def _require_common_vantage_pair(packets_by_vantage, required_vantages, path_id):
    common = None
    for vantage in required_vantages:
        packets = packets_by_vantage.get(vantage, [])
        requests = {(p.get("id"), p.get("seq")) for p in packets if p.get("type") == 8}
        replies = {(p.get("id"), p.get("seq")) for p in packets if p.get("type") == 0}
        pairs = requests & replies
        common = pairs if common is None else common & pairs
    _require(bool(common), f"missing common ICMP exchange across capture vantages for {path_id}")


def _extract_forwarding_path_ids(payload: Mapping[str, Any]) -> list[str]:
    observed_ids = payload.get("observedPathIDs")
    if isinstance(observed_ids, list):
        return [str(item) for item in observed_ids if isinstance(item, str) and item]
    paths = payload.get("paths")
    if isinstance(paths, list):
        return [
            str(item.get("pathID"))
            for item in paths
            if isinstance(item, Mapping) and isinstance(item.get("pathID"), str) and item.get("pathID")
        ]
    return []


def execute_common_lifecycle_test(
    *,
    profile: LifecycleProfile,
    adapter: LifecyclePrimitiveAdapter,
) -> Dict[str, Any]:
    cni = profile.profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP
    _require(cni == (profile.policy_contract is None), "lifecycle identity mode/profile mismatch")
    if cni:
        _require(adapter.read_policy_revision is None and adapter.read_attachment_generation is None
                 and adapter.read_cni_transition is not None, "Kubernetes requires real CNI transitions, not policy counters")
        policy_before = generation_before = None
    else:
        _require(adapter.read_policy_revision is not None and adapter.read_attachment_generation is not None,
                 "missing Standalone policy observations")
        policy_before = adapter.read_policy_revision()
        _require(isinstance(policy_before, int) and policy_before > 0, "policy revision observation is malformed")
        generation_before = adapter.read_attachment_generation()
        _require(isinstance(generation_before, int) and generation_before > 0,
                 "attachment generation observation is malformed")
    endpoint_before = adapter.read_endpoint_identity()
    _require(isinstance(endpoint_before, Mapping), "endpoint identity observation is malformed")
    _require(
        (endpoint_before.get("role") if cni else endpoint_before.get("endpointID")) == profile.selected_endpoint.endpoint_id,
        "selected endpoint identity does not match expected endpoint ID before withdrawal",
    )
    _require(
        endpoint_before.get("macAddress") == profile.selected_endpoint.endpoint_mac,
        "selected endpoint identity does not match expected MAC before withdrawal",
    )
    _require(
        endpoint_before.get("ipAddress") == profile.selected_endpoint.endpoint_ip,
        "selected endpoint identity does not match expected IP before withdrawal",
    )
    lsp_uuid_before = _require_uuid(
        endpoint_before.get("logicalSwitchPortUUID"),
        "selected endpoint logical switch port UUID before withdrawal",
    )
    _require(
        isinstance(endpoint_before.get("logicalSwitchPort"), str) and endpoint_before.get("logicalSwitchPort"),
        "selected endpoint logical switch port identity is missing before withdrawal",
    )
    _require(
        isinstance(endpoint_before.get("attachmentID"), str) and endpoint_before.get("attachmentID"),
        "selected endpoint attachment identity is missing before withdrawal",
    )

    route_receipts_before = _normalize_route_receipts(adapter.read_route_receipts())
    selected_before = _find_selected_route_receipt(route_receipts_before, profile=profile)
    _require(
        (selected_before.get("endpoint") or {}).get("id") == endpoint_before.get("endpointID"),
        "selected route receipt endpoint identity mismatch before withdrawal",
    )
    _require(
        selected_before.get("speakerID") == profile.selected_endpoint.route_speaker_id,
        "selected route receipt speaker identity mismatch before withdrawal",
    )
    _require(
        selected_before.get("chassisID") == profile.selected_endpoint.route_chassis_id,
        "selected route receipt chassis identity mismatch before withdrawal",
    )
    selected_path_before = _require_uuid(selected_before.get("pathUUID"), "selected route path UUID before withdrawal")

    control_plane_before = adapter.read_control_plane(CONTROL_PLANE_PHASE_ACTIVE)
    _require(isinstance(control_plane_before, Mapping), "control-plane baseline lifecycle observation is malformed")
    route_checks_before = control_plane_before.get("routeChecks")
    _require(isinstance(route_checks_before, Mapping), "control-plane route check observation is malformed")
    _require(
        profile.selected_route_id in route_checks_before,
        "selected route is missing before lifecycle withdrawal",
    )
    _route_identity_from_checks(route_checks_before, route_id=profile.selected_route_id)
    preserved_route_identities = [
        _route_identity_from_checks(route_checks_before, route_id=route_id)
        for route_id in (*profile.survivor_route_ids, *profile.sibling_route_ids)
    ]
    for route_id in profile.survivor_route_ids:
        _require(route_id in route_checks_before, f"missing survivor route observation before withdrawal: {route_id}")
    for route_id in profile.sibling_route_ids:
        _require(route_id in route_checks_before, f"missing sibling route observation before withdrawal: {route_id}")

    for route_id in profile.imported_route_ids:
        _require(route_id in (*profile.survivor_route_ids, *profile.sibling_route_ids),
                 "imported route is not a preserved route")
        _require(isinstance(route_checks_before[route_id].get("importReceipt"), Mapping)
                 and route_checks_before[route_id]["importReceipt"], "missing baseline import receipt")

    ownership_before = adapter.read_ownership_receipts()
    _require(isinstance(ownership_before, list), "ownership receipt observation is malformed before withdrawal")
    owned_before = _collect_owned_path_ids(ownership_before)
    _require(selected_path_before in owned_before, "selected ownership receipt is missing before withdrawal")
    survivor_owned_before = owned_before - {selected_path_before}

    unrelated_before = adapter.read_unrelated_witnesses()
    _require(isinstance(unrelated_before, Mapping), "unrelated witness observation is malformed before withdrawal")
    _require_witness_observation(
        unrelated_before,
        witness_ids=profile.unrelated_witness_ids,
        label="before-withdraw",
    )

    withdraw_revision = None if cni else policy_before + profile.policy_contract.withdraw_revision_step
    step_call("ENDPOINT.REMOVE", adapter.remove_selected_endpoint, withdraw_revision)
    policy_after_withdraw = None if cni else adapter.read_policy_revision()
    if not cni:
        _require(policy_after_withdraw == withdraw_revision,
                 "policy revision did not progress to the expected withdrawal revision")

    route_receipts_withdrawn = _normalize_route_receipts(adapter.read_route_receipts())
    _require(
        all(str(item.get("pathUUID")) != selected_path_before for item in route_receipts_withdrawn),
        "selected route receipt was not withdrawn",
    )
    for identity in preserved_route_identities:
        if identity["routeID"] in profile.imported_route_ids:
            continue
        _require(
            _receipt_exists_for_identity(route_receipts_withdrawn, identity=identity),
            f"preserved route receipt disappeared during withdrawal: {identity.get('routeID')}",
        )

    control_plane_withdrawn = step_call("ENDPOINT.WITHDRAW_RIB", adapter.read_control_plane, CONTROL_PLANE_PHASE_WITHDRAWN)
    _require(isinstance(control_plane_withdrawn, Mapping), "withdrawn control-plane observation is malformed")
    route_checks_withdrawn = control_plane_withdrawn.get("routeChecks")
    _require(isinstance(route_checks_withdrawn, Mapping), "withdrawn control-plane route check observation is malformed")
    route_absence_withdrawn = control_plane_withdrawn.get("routeAbsenceChecks")
    _require(
        isinstance(route_absence_withdrawn, Mapping),
        "withdrawn control-plane route absence observation is malformed",
    )
    _require(
        route_absence_withdrawn.get(profile.selected_route_id) is True,
        "selected route withdrawal is not independently attested in control-plane observations",
    )
    _require(
        profile.selected_route_id not in route_checks_withdrawn,
        "selected route remained advertised during withdrawal phase",
    )
    for route_id in profile.survivor_route_ids:
        _require(route_id in route_checks_withdrawn, f"survivor route was lost during withdrawal: {route_id}")
    for route_id in profile.sibling_route_ids:
        _require(route_id in route_checks_withdrawn, f"sibling route was lost during withdrawal: {route_id}")

    for route_id in profile.imported_route_ids:
        _require(_route_identity_from_checks(route_checks_withdrawn, route_id=route_id)
                 == _route_identity_from_checks(route_checks_before, route_id=route_id),
                 f"imported route identity changed: {route_id}")
        _require(_canonical(route_checks_withdrawn[route_id].get("importReceipt"))
                 == _canonical(route_checks_before[route_id]["importReceipt"]),
                 f"imported route receipt changed: {route_id}")

    ownership_withdrawn = adapter.read_ownership_receipts()
    _require(isinstance(ownership_withdrawn, list), "ownership receipt observation is malformed after withdrawal")
    owned_withdrawn = _collect_owned_path_ids(ownership_withdrawn)
    _require(selected_path_before not in owned_withdrawn, "stale selected ownership receipt remained after withdrawal")
    _require(
        survivor_owned_before <= owned_withdrawn,
        "survivor ownership receipts were not preserved during withdrawal",
    )

    owned_state_withdrawn = step_call("ENDPOINT.WITHDRAW_STATE", adapter.read_owned_state, CONTROL_PLANE_PHASE_WITHDRAWN)
    _require(isinstance(owned_state_withdrawn, Mapping), "owned-state observation is malformed after withdrawal")
    if "phase" in owned_state_withdrawn:
        _require(
            owned_state_withdrawn.get("phase") == CONTROL_PLANE_PHASE_WITHDRAWN,
            "withdrawn owned-state observation phase mismatch",
        )

    forwarding_withdrawn = step_call("ENDPOINT.SURVIVOR", adapter.read_forwarding, CONTROL_PLANE_PHASE_WITHDRAWN)
    _require(isinstance(forwarding_withdrawn, Mapping), "withdrawn forwarding observation is malformed")
    required_withdraw_paths = set(profile.required_forwarding_paths_by_phase.get(CONTROL_PLANE_PHASE_WITHDRAWN, ()))
    observed_withdraw = _extract_forwarding_observations(forwarding_withdrawn)
    observed_withdraw_paths = set(observed_withdraw.keys())
    _require(
        required_withdraw_paths <= observed_withdraw_paths,
        "missing attributed forwarding during withdrawal phase",
    )
    for path_id in required_withdraw_paths:
        observation = observed_withdraw[path_id]
        source_endpoint_id = observation.get("sourceEndpointID")
        _require(
            isinstance(source_endpoint_id, str) and source_endpoint_id,
            f"withdrawn forwarding source endpoint identity is missing for {path_id}",
        )
        _require(
            source_endpoint_id not in {profile.selected_endpoint.endpoint_id, endpoint_before.get("endpointID")},
            f"withdrawal forwarding path depends on withdrawn endpoint: {path_id}",
        )

    unrelated_withdrawn = step_call("ENDPOINT.WITHDRAW_WITNESSES", adapter.read_unrelated_witnesses)
    _require(isinstance(unrelated_withdrawn, Mapping), "unrelated witness observation is malformed during withdrawal")
    _require_witness_observation(
        unrelated_withdrawn,
        witness_ids=profile.unrelated_witness_ids,
        label="withdrawn-phase",
    )
    _require(
        _canonical(unrelated_withdrawn) == _canonical(unrelated_before),
        "unrelated-state witness observations changed during withdrawal",
    )

    restore_revision = None if cni else withdraw_revision + profile.policy_contract.restore_revision_step
    restore_generation = None if cni else generation_before + profile.policy_contract.restore_attachment_generation_step
    endpoint_after_recreate = step_call("ENDPOINT.RECREATE", adapter.recreate_selected_endpoint, restore_revision, restore_generation)
    _require(isinstance(endpoint_after_recreate, Mapping), "recreated endpoint identity observation is malformed")
    _require(
        (endpoint_after_recreate.get("role") if cni else endpoint_after_recreate.get("endpointID")) == profile.selected_endpoint.endpoint_id,
        "selected endpoint identity does not match expected endpoint ID after recreation",
    )
    _require(
        endpoint_after_recreate.get("macAddress") == profile.selected_endpoint.endpoint_mac,
        "selected endpoint identity does not match expected MAC after recreation",
    )
    _require(
        endpoint_after_recreate.get("ipAddress") == profile.selected_endpoint.endpoint_ip,
        "selected endpoint identity does not match expected IP after recreation",
    )
    lsp_uuid_after = _require_uuid(
        endpoint_after_recreate.get("logicalSwitchPortUUID"),
        "selected endpoint logical switch port UUID after recreation",
    )
    _require(
        lsp_uuid_after != lsp_uuid_before,
        "selected endpoint logical switch port identity was reused after recreation",
    )

    policy_after_restore = None if cni else adapter.read_policy_revision()
    generation_after_restore = None if cni else adapter.read_attachment_generation()
    if not cni:
        _require(policy_after_restore == restore_revision,
                 "policy revision did not progress to the expected restore revision")
        _require(generation_after_restore == restore_generation,
                 "attachment generation did not progress to the expected restored generation")
    route_receipts_restored = _normalize_route_receipts(adapter.read_route_receipts())
    selected_after = _find_selected_route_receipt(route_receipts_restored, profile=profile)
    _require(
        (selected_after.get("endpoint") or {}).get("id") == endpoint_after_recreate.get("endpointID"),
        "selected route receipt endpoint identity mismatch after recreation",
    )
    _require(
        selected_after.get("speakerID") == profile.selected_endpoint.route_speaker_id,
        "selected route receipt speaker identity mismatch after recreation",
    )
    _require(
        selected_after.get("chassisID") == profile.selected_endpoint.route_chassis_id,
        "selected route receipt chassis identity mismatch after recreation",
    )
    selected_path_after = _require_uuid(selected_after.get("pathUUID"), "selected route path UUID after recreation")
    _require(selected_path_after != selected_path_before, "selected endpoint route identity was reused after restore")
    for identity in preserved_route_identities:
        if identity["routeID"] in profile.imported_route_ids:
            continue
        _require(
            _receipt_exists_for_identity(route_receipts_restored, identity=identity),
            f"preserved route receipt disappeared after recreation: {identity.get('routeID')}",
        )

    ownership_restored = adapter.read_ownership_receipts()
    _require(isinstance(ownership_restored, list), "ownership receipt observation is malformed after recreation")
    owned_restored = _collect_owned_path_ids(ownership_restored)
    _require(
        selected_path_after in owned_restored,
        "restored ownership receipt is missing after endpoint recreation",
    )
    _require(
        survivor_owned_before <= owned_restored,
        "survivor ownership receipts were not preserved after endpoint recreation",
    )

    control_plane_restored = step_call("ENDPOINT.RESTORE_RIB", adapter.read_control_plane, CONTROL_PLANE_PHASE_ACTIVE)
    _require(isinstance(control_plane_restored, Mapping), "restored control-plane observation is malformed")
    route_checks_restored = control_plane_restored.get("routeChecks")
    _require(isinstance(route_checks_restored, Mapping), "restored control-plane route check observation is malformed")
    _require(profile.selected_route_id in route_checks_restored, "selected route was not restored")
    for route_id in profile.survivor_route_ids:
        _require(route_id in route_checks_restored, f"survivor route was not restored: {route_id}")
    for route_id in profile.sibling_route_ids:
        _require(route_id in route_checks_restored, f"sibling route was not restored: {route_id}")
    for route_id in profile.imported_route_ids:
        _require(_route_identity_from_checks(route_checks_restored, route_id=route_id)
                 == _route_identity_from_checks(route_checks_before, route_id=route_id),
                 f"imported route identity changed: {route_id}")
        _require(_canonical(route_checks_restored[route_id].get("importReceipt"))
                 == _canonical(route_checks_before[route_id]["importReceipt"]),
                 f"imported route receipt changed: {route_id}")

    forwarding_restored = step_call("ENDPOINT.RESTORE_PACKETS", adapter.read_forwarding, CONTROL_PLANE_PHASE_ACTIVE)
    _require(isinstance(forwarding_restored, Mapping), "restored forwarding observation is malformed")
    required_restored_paths = set(profile.required_forwarding_paths_by_phase.get(CONTROL_PLANE_PHASE_ACTIVE, ()))
    observed_restored_paths = set(_extract_forwarding_observations(forwarding_restored).keys())
    _require(
        required_restored_paths <= observed_restored_paths,
        "missing restored attributed forwarding after endpoint recreation",
    )

    owned_state_restored = step_call("ENDPOINT.RESTORE_STATE", adapter.read_owned_state, CONTROL_PLANE_PHASE_ACTIVE)
    _require(isinstance(owned_state_restored, Mapping), "restored owned-state observation is malformed")
    if "phase" in owned_state_restored:
        _require(
            owned_state_restored.get("phase") == CONTROL_PLANE_PHASE_ACTIVE,
            "restored owned-state observation phase mismatch",
        )

    unrelated_after = step_call("ENDPOINT.RESTORE_WITNESSES", adapter.read_unrelated_witnesses)
    _require(isinstance(unrelated_after, Mapping), "unrelated witness observation is malformed after restore")
    _require_witness_observation(
        unrelated_after,
        witness_ids=profile.unrelated_witness_ids,
        label="after-restore",
    )
    _require(
        _canonical(unrelated_after) == _canonical(unrelated_before),
        "unrelated-state witness observations changed across lifecycle operations",
    )

    payload: Dict[str, Any] = {
        "profileID": profile.profile_id,
        "selectedEndpoint": {
            "id": profile.selected_endpoint.endpoint_id,
            "mac": profile.selected_endpoint.endpoint_mac,
            "ip": profile.selected_endpoint.endpoint_ip,
            "routeID": profile.selected_route_id,
            "identityBefore": dict(endpoint_before),
            "identityAfter": dict(endpoint_after_recreate),
        },
        "selectedRouteReceiptIdentity": {
            "speakerID": profile.selected_endpoint.route_speaker_id,
            "chassisID": profile.selected_endpoint.route_chassis_id,
        },
        **({"cniTransition": dict(adapter.read_cni_transition())} if cni else {
            "policyRevision": {"before": policy_before, "afterWithdraw": policy_after_withdraw,
                               "afterRestore": policy_after_restore},
            "attachmentGeneration": {"before": generation_before, "afterRestore": generation_after_restore},
        }),
        "withdrawnUUID": selected_path_before,
        "readdedUUID": selected_path_after,
        "withdrawObserved": True,
        "readdObserved": True,
        "survivorEvidence": [{"routeID": route_id} for route_id in profile.survivor_route_ids],
        "siblingEvidence": [{"routeID": route_id} for route_id in profile.sibling_route_ids],
        "controlPlaneByPhase": {
            "before": dict(control_plane_before),
            "withdrawn": dict(control_plane_withdrawn),
            "restored": dict(control_plane_restored),
        },
        "ownedStateAfterWithdraw": dict(owned_state_withdrawn),
        "forwardingByPhase": {
            "withdrawn": dict(forwarding_withdrawn),
            "restored": dict(forwarding_restored),
        },
        "routeReceiptsByPhase": {
            "before": route_receipts_before,
            "withdrawn": route_receipts_withdrawn,
            "restored": route_receipts_restored,
        },
        "ownershipReceiptsByPhase": {
            "before": ownership_before,
            "withdrawn": ownership_withdrawn,
            "restored": ownership_restored,
        },
        "unrelatedWitnesses": {
            "before": dict(unrelated_before),
            "withdrawn": dict(unrelated_withdrawn),
            "after": dict(unrelated_after),
        },
        "mandatoryUnrelatedWitnessIDs": list(profile.unrelated_witness_ids),
        "preservedRouteIdentities": preserved_route_identities,
        "assertions": [
            "endpoint-identity-correlation",
            "selected-route-receipt-correlation",
            "selected-route-withdrawn",
            "survivor-route-preserved",
            "sibling-route-preserved",
            "ownership-receipt-withdrawn",
            "ownership-receipt-restored",
            *(["cni-add-del-identity-transition"] if cni else
              ["policy-revision-progression", "attachment-generation-progression"]),
            "logical-switch-port-identity-progression",
            "selected-route-restored-with-new-identity",
            "phase-specific-forwarding-attribution",
            "unrelated-state-preserved",
        ],
        "status": "PASS",
    }
    if cni:
        from evidence.kubernetes import correlate_common_lifecycle
        correlate_common_lifecycle(payload, payload["cniTransition"])
    adapter.persist_observation("lifecycle.json", payload)
    return payload


def execute_common_recovery_test(
    *,
    profile: RecoveryProfile,
    adapter: RecoveryPrimitiveAdapter,
) -> Dict[str, Any]:
    process_before = adapter.read_process_identity()
    _require(isinstance(process_before, Mapping), "process identity observation is malformed before restart")
    pid_before = process_before.get("pid")
    start_before = process_before.get("startTime")
    executable_before = process_before.get("executable")
    _require(isinstance(pid_before, str) and pid_before, "missing pre-restart process PID")
    _require(isinstance(start_before, str) and start_before, "missing pre-restart process start time")
    _require(isinstance(executable_before, str) and executable_before, "missing pre-restart process executable identity")
    if profile.expected_process_binary is not None:
        _require(
            executable_before == profile.expected_process_binary,
            "pre-restart process executable identity mismatch",
        )

    runtime_attestation_before = adapter.read_runtime_attestation()
    _require(isinstance(runtime_attestation_before, Mapping), "runtime attestation observation is malformed before restart")
    _require(
        runtime_attestation_before.get("peerPIDFDReady") is True,
        "missing positive SO_PEERPIDFD readiness before restart",
    )
    for key in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID"):
        _require(
            isinstance(runtime_attestation_before.get(key), str) and runtime_attestation_before.get(key),
            f"missing runtime attestation field before restart: {key}",
        )
    observed_pid_before = runtime_attestation_before.get("processPID")
    observed_start_before = runtime_attestation_before.get("processStartTime")
    _require(
        observed_pid_before == pid_before and observed_start_before == start_before,
        "runtime attestation does not correlate with pre-restart process identity",
    )
    observed_binary_before = runtime_attestation_before.get("binaryPath")
    if observed_binary_before is not None:
        _require(
            observed_binary_before == executable_before,
            "runtime attestation binary identity mismatch before restart",
        )

    speaker_before = adapter.read_speaker_state()
    _require(isinstance(speaker_before, Mapping), "speaker state observation is malformed before restart")
    _require(
        speaker_before.get("sessionReady") is True and speaker_before.get("evpnFamilyReady") is True,
        "missing positive EVPN readiness before restart",
    )
    _require(
        isinstance(speaker_before.get("peer"), str) and speaker_before.get("peer"),
        "missing BGP peer identity before restart",
    )

    ownership_before = adapter.read_ownership_state()
    _require(isinstance(ownership_before, Mapping), "ownership state observation is malformed before restart")
    _require(
        "foreignOwnershipAdopted" in ownership_before,
        "missing foreign ownership attestation before restart",
    )
    _require(
        ownership_before.get("foreignOwnershipAdopted") is False,
        "foreign ownership adoption detected before restart",
    )

    import_before = adapter.read_import_state()
    _require(isinstance(import_before, Mapping), "import-state observation is malformed before restart")
    _require(import_before, "empty import-state observation before restart")
    _healthy_import_status_time(import_before)

    sibling_before = adapter.read_sibling_witnesses()
    unrelated_before = adapter.read_unrelated_witnesses()
    _require(isinstance(sibling_before, Mapping), "sibling witness observation is malformed before restart")
    _require(isinstance(unrelated_before, Mapping), "unrelated witness observation is malformed before restart")
    _require(sibling_before, "empty sibling witness observation before restart")
    _require(unrelated_before, "empty unrelated witness observation before restart")
    _require_witness_observation(
        sibling_before,
        witness_ids=profile.sibling_witness_ids,
        label="recovery-sibling-before",
    )
    _require_witness_observation(
        unrelated_before,
        witness_ids=profile.unrelated_witness_ids,
        label="recovery-unrelated-before",
    )

    if "siblingRunning" in profile.sibling_witness_ids:
        _require(sibling_before.get("siblingRunning") is True, "sibling process is not running before restart")
    step_call("RECOVERY.RESTART", adapter.restart_node_agent)
    process_after = step_call("RECOVERY.PROCESS", adapter.wait_for_process_replacement, process_before)
    _require(isinstance(process_after, Mapping), "process identity observation is malformed after restart")
    pid_after = process_after.get("pid")
    start_after = process_after.get("startTime")
    executable_after = process_after.get("executable")
    _require(isinstance(pid_after, str) and pid_after, "missing post-restart process PID")
    _require(isinstance(start_after, str) and start_after, "missing post-restart process start time")
    _require(isinstance(executable_after, str) and executable_after, "missing post-restart process executable identity")
    if profile.expected_process_binary is not None:
        _require(
            executable_after == profile.expected_process_binary,
            "post-restart process executable identity mismatch",
        )
    _require(
        pid_after != pid_before and start_after != start_before,
        "process identity did not change after restart",
    )

    runtime_attestation_after = step_call("RECOVERY.ATTEST", adapter.read_runtime_attestation)
    _require(isinstance(runtime_attestation_after, Mapping), "runtime attestation observation is malformed after restart")
    _require(
        runtime_attestation_after.get("peerPIDFDReady") is True,
        "missing positive SO_PEERPIDFD readiness after restart",
    )
    for key in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID"):
        _require(
            isinstance(runtime_attestation_after.get(key), str) and runtime_attestation_after.get(key),
            f"missing runtime attestation field after restart: {key}",
        )
    _require(
        runtime_attestation_after.get("processPID") == pid_after
        and runtime_attestation_after.get("processStartTime") == start_after,
        "runtime attestation does not correlate with post-restart process identity",
    )
    for key in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID"):
        _require(runtime_attestation_before[key] == runtime_attestation_after[key], f"runtime identity changed: {key}")
    observed_binary_after = runtime_attestation_after.get("binaryPath")
    if observed_binary_after is not None:
        _require(
            observed_binary_after == executable_after,
            "runtime attestation binary identity mismatch after restart",
        )

    speaker_after = step_call("RECOVERY.SPEAKER", adapter.read_speaker_state)
    _require(isinstance(speaker_after, Mapping), "speaker state observation is malformed after restart")
    _require(
        speaker_after.get("sessionReady") is True and speaker_after.get("evpnFamilyReady") is True,
        "missing positive EVPN readiness after restart",
    )
    _require(
        speaker_after.get("peer") == speaker_before.get("peer"),
        "BGP peer identity changed across recovery",
    )

    ownership_after = adapter.read_ownership_state()
    _require(isinstance(ownership_after, Mapping), "ownership state observation is malformed after restart")
    _require(
        "foreignOwnershipAdopted" in ownership_after,
        "missing foreign ownership attestation after restart",
    )
    _require(
        ownership_after.get("foreignOwnershipAdopted") is False,
        "foreign ownership adoption detected after restart",
    )
    ownership_recovered = _canonical(ownership_after) == _canonical(ownership_before)
    _require(ownership_recovered, "ownership state changed after restart")

    import_after = step_call("RECOVERY.IMPORT", adapter.read_import_state)
    _require(isinstance(import_after, Mapping), "import-state observation is malformed after restart")
    _require(import_after, "empty import-state observation after restart")
    require_restarted_import_state(import_before, import_after,
                                   launch_time=process_after.get("exportLaunchTime"))

    control_plane_after = step_call("RECOVERY.RIB", adapter.read_control_plane, CONTROL_PLANE_PHASE_ACTIVE)
    _require(isinstance(control_plane_after, Mapping), "control-plane observation is malformed after restart")
    route_checks_after = control_plane_after.get("routeChecks")
    _require(isinstance(route_checks_after, Mapping) and route_checks_after, "missing recovered control-plane route observations")

    forwarding_after = step_call("RECOVERY.PACKETS", adapter.read_forwarding)
    _require(isinstance(forwarding_after, Mapping), "forwarding observation is malformed after restart")
    observed_forwarding = _extract_forwarding_observations(forwarding_after)
    observed_paths = set(observed_forwarding.keys())
    _require(
        set(profile.required_forwarding_paths) <= observed_paths,
        "missing recovered forwarding attribution after restart",
    )
    for path_id in profile.required_forwarding_paths:
        observation = observed_forwarding.get(path_id) or {}
        _require(
            isinstance(observation.get("trafficEvidence"), Mapping) and observation.get("trafficEvidence"),
            f"missing recovered forwarding traffic evidence for {path_id}",
        )

    sibling_after = step_call("RECOVERY.SIBLING", adapter.read_sibling_witnesses)
    unrelated_after = adapter.read_unrelated_witnesses()
    _require(isinstance(sibling_after, Mapping), "sibling witness observation is malformed after restart")
    _require(isinstance(unrelated_after, Mapping), "unrelated witness observation is malformed after restart")
    _require_witness_observation(
        sibling_after,
        witness_ids=profile.sibling_witness_ids,
        label="recovery-sibling-after",
    )
    _require_witness_observation(
        unrelated_after,
        witness_ids=profile.unrelated_witness_ids,
        label="recovery-unrelated-after",
    )
    if "siblingRunning" in profile.sibling_witness_ids:
        _require(sibling_after.get("siblingRunning") is True, "sibling process is not running after restart")
    sibling_preserved = _canonical(_recovery_sibling_semantics(sibling_after)) == _canonical(_recovery_sibling_semantics(sibling_before))
    _require(
        sibling_preserved,
        "sibling-state witness observations changed after restart",
    )
    _require(
        _canonical(unrelated_after) == _canonical(unrelated_before),
        "unrelated-state witness observations changed after restart",
    )

    payload: Dict[str, Any] = {
        "profileID": profile.profile_id,
        "selectedChassis": profile.selected_chassis_key,
        "oldPid": pid_before,
        "newPid": pid_after,
        "oldStartTime": start_before,
        "newStartTime": start_after,
        "processReplaced": True,
        "ownershipRecovered": ownership_recovered,
        "siblingPreserved": sibling_preserved,
        "forwardingEvidence": dict(forwarding_after),
        "restoredForwarding": [dict(observed_forwarding[path_id]) for path_id in sorted(observed_paths)],
        "processBefore": dict(process_before),
        "processAfter": dict(process_after),
        "runtimeAttestationBefore": dict(runtime_attestation_before),
        "runtimeAttestationAfter": dict(runtime_attestation_after),
        "speakerBefore": dict(speaker_before),
        "speakerAfter": dict(speaker_after),
        "ownershipBefore": dict(ownership_before),
        "ownershipAfter": dict(ownership_after),
        "importBefore": dict(import_before),
        "importAfter": dict(import_after),
        "controlPlaneAfter": dict(control_plane_after),
        "siblingWitnesses": {"before": dict(sibling_before), "after": dict(sibling_after)},
        "unrelatedWitnesses": {"before": dict(unrelated_before), "after": dict(unrelated_after)},
        "mandatorySiblingWitnessIDs": list(profile.sibling_witness_ids),
        "mandatoryUnrelatedWitnessIDs": list(profile.unrelated_witness_ids),
        "assertions": [
            "process-replacement-attested",
            "exact-process-identity-correlation",
            "runtime-attestation-preserved",
            "positive-evpn-readiness-preserved",
            "ownership-recovered-without-foreign-adoption",
            "import-current-state-recovered-exactly",
            "fresh-import-status-after-launch",
            "only-completed-withdrawal-diagnostic-reset-permitted",
            "control-plane-state-restored",
            "forwarding-restored",
            "sibling-state-preserved",
            "unrelated-state-preserved",
        ],
        "status": "PASS",
    }
    adapter.persist_observation("restart.json", payload)
    return payload


def recreated_port_binding_ready(query, logical_port: str, chassis_uuid: str) -> bool:
    """Require a unique up Port_Binding on the expected SB chassis."""
    chassis_uuid = _require_uuid(chassis_uuid, "expected SB chassis")
    raw = query("ovn-sbctl", "--bare", "--no-heading", "--columns=_uuid", "find",
                "Port_Binding", f"logical_port={logical_port}", "up=true",
                f"chassis={chassis_uuid}").stdout
    rows = [line.strip() for line in raw.splitlines() if line.strip()]
    if not rows:
        return False
    _require(len(rows) == 1, "ambiguous recreated Port_Binding")
    _require_uuid(rows[0], "recreated Port_Binding")
    return True


def _persisted_lifecycle_profile(profile_id: str) -> LifecycleProfile:
    # Use the same trusted profile builders as active execution, not evidence-supplied requirements.
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        from profiles.standalone_single_vtep.profile import build_standalone_single_vtep_lifecycle_profile as build
    elif profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        from profiles.standalone_multi_vtep.profile import build_standalone_multi_vtep_lifecycle_profile as build
    elif profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from profiles.kubernetes_multi_vtep.profile import build_lifecycle_profile as build
    else:
        raise RuntimeError(f"unsupported lifecycle profile: {profile_id}")
    return build()


def validate_lifecycle_observations(payload: Mapping[str, Any], *, profile_id: str, run_identity: str | None = None, evidence_dir=None) -> None:
    _require(payload.get("status") == "PASS", "lifecycle status is not PASS")
    _require(payload.get("profileID") == profile_id, "lifecycle profile identity mismatch")
    profile = _persisted_lifecycle_profile(profile_id)
    withdrawn_uuid = payload.get("withdrawnUUID")
    readded_uuid = payload.get("readdedUUID")
    withdrawn_uuid = _require_uuid(withdrawn_uuid, "withdrawn route identity")
    readded_uuid = _require_uuid(readded_uuid, "re-added route identity")
    _require(withdrawn_uuid != readded_uuid, "invalid endpoint identity transition: route identity unchanged")
    _require(payload.get("withdrawObserved") is True, "missing observed route withdrawal evidence")
    _require(payload.get("readdObserved") is True, "missing observed route re-add evidence")

    selected = _require_observation_dict(payload, "selectedEndpoint")
    selected_route_id = selected.get("routeID")
    _require(isinstance(selected_route_id, str) and selected_route_id, "selected route identity is missing")
    _require(
        isinstance(selected.get("id"), str) and selected.get("id")
        and isinstance(selected.get("mac"), str) and selected.get("mac")
        and isinstance(selected.get("ip"), str) and selected.get("ip"),
        "selected endpoint identity evidence is incomplete",
    )
    selected_receipt_identity = _require_observation_dict(payload, "selectedRouteReceiptIdentity")
    _require(
        isinstance(selected_receipt_identity.get("speakerID"), str) and selected_receipt_identity.get("speakerID")
        and isinstance(selected_receipt_identity.get("chassisID"), str) and selected_receipt_identity.get("chassisID"),
        "selected route receipt identity evidence is incomplete",
    )
    identity_before = _require_observation_dict(selected, "identityBefore")
    identity_after = _require_observation_dict(selected, "identityAfter")
    lsp_before = _require_uuid(
        identity_before.get("logicalSwitchPortUUID"),
        "selected endpoint logical switch port UUID before withdrawal",
    )
    lsp_after = _require_uuid(
        identity_after.get("logicalSwitchPortUUID"),
        "selected endpoint logical switch port UUID after recreation",
    )
    _require(lsp_before != lsp_after, "logical switch port identity did not change across lifecycle recreation")

    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes import read_lifecycle_transition, correlate_common_lifecycle
        transition = read_lifecycle_transition(evidence_dir=evidence_dir, run_identity=run_identity)
        correlate_common_lifecycle(payload, transition)
    else:
        policy_revision = _require_observation_dict(payload, "policyRevision")
        policy_before = policy_revision.get("before")
        policy_withdraw = policy_revision.get("afterWithdraw")
        policy_restore = policy_revision.get("afterRestore")
        _require(
            isinstance(policy_before, int) and isinstance(policy_withdraw, int) and isinstance(policy_restore, int),
            "policy revision progression evidence is malformed",
        )
        _require(policy_withdraw > policy_before, "policy revision did not advance after withdrawal")
        _require(policy_restore > policy_withdraw, "policy revision did not advance after restore")

        attachment_generation = _require_observation_dict(payload, "attachmentGeneration")
        generation_before = attachment_generation.get("before")
        generation_after = attachment_generation.get("afterRestore")
        _require(
            isinstance(generation_before, int) and isinstance(generation_after, int),
            "attachment generation progression evidence is malformed",
        )
        _require(generation_after > generation_before, "attachment generation did not advance after restore")

    _require(
        isinstance(payload.get("survivorEvidence"), list) and payload["survivorEvidence"],
        "missing survivor preservation evidence",
    )
    preserved_route_identities = payload.get("preservedRouteIdentities")
    _require(
        isinstance(preserved_route_identities, list) and preserved_route_identities,
        "missing preserved route identity observations",
    )
    unrelated = _require_observation_dict(payload, "unrelatedWitnesses")
    before_witnesses = unrelated.get("before")
    withdrawn_witnesses = unrelated.get("withdrawn")
    after_witnesses = unrelated.get("after")
    _require(isinstance(before_witnesses, Mapping) and before_witnesses, "missing unrelated-state witness observations before lifecycle mutation")
    _require(isinstance(withdrawn_witnesses, Mapping) and withdrawn_witnesses, "missing unrelated-state witness observations during withdrawal")
    _require(isinstance(after_witnesses, Mapping) and after_witnesses, "missing unrelated-state witness observations after lifecycle mutation")
    mandatory_unrelated = payload.get("mandatoryUnrelatedWitnessIDs")
    _require(
        isinstance(mandatory_unrelated, list) and all(isinstance(item, str) and item for item in mandatory_unrelated),
        "missing mandatory unrelated witness identity list",
    )
    _require_witness_observation(
        before_witnesses,
        witness_ids=tuple(mandatory_unrelated),
        label="before-lifecycle",
    )
    _require_witness_observation(
        withdrawn_witnesses,
        witness_ids=tuple(mandatory_unrelated),
        label="withdrawn-lifecycle",
    )
    _require_witness_observation(
        after_witnesses,
        witness_ids=tuple(mandatory_unrelated),
        label="after-lifecycle",
    )
    _require(
        _canonical(before_witnesses) == _canonical(withdrawn_witnesses) == _canonical(after_witnesses),
        "unrelated-state witness observations changed across lifecycle phases",
    )

    control_plane = _require_observation_dict(payload, "controlPlaneByPhase")
    before_control = _require_observation_dict(control_plane, "before")
    withdrawn_control = _require_observation_dict(control_plane, "withdrawn")
    restored_control = _require_observation_dict(control_plane, "restored")
    for label, control in (
        ("before", before_control),
        ("withdrawn", withdrawn_control),
        ("restored", restored_control),
    ):
        route_checks = control.get("routeChecks")
        _require(isinstance(route_checks, Mapping), f"{label} control-plane route checks are missing")
    _route_identity_from_checks(_require_observation_dict(before_control, "routeChecks"), route_id=selected_route_id)
    _route_identity_from_checks(_require_observation_dict(restored_control, "routeChecks"), route_id=selected_route_id)
    withdrawn_checks = _require_observation_dict(withdrawn_control, "routeChecks")
    withdrawn_absence = _require_observation_dict(withdrawn_control, "routeAbsenceChecks")
    _require(
        selected_route_id not in withdrawn_checks and withdrawn_absence.get(selected_route_id) is True,
        "selected route withdrawal is not independently attested in withdrawn control-plane state",
    )

    _require(selected_route_id == profile.selected_route_id, "selected route profile mismatch")
    for key, expected in (("id", profile.selected_endpoint.endpoint_id),
                          ("mac", profile.selected_endpoint.endpoint_mac),
                          ("ip", profile.selected_endpoint.endpoint_ip)):
        _require(selected.get(key) == expected, f"selected endpoint profile mismatch: {key}")
    before_checks = _require_observation_dict(before_control, "routeChecks")
    restored_checks = _require_observation_dict(restored_control, "routeChecks")
    for route_id in (*profile.survivor_route_ids, *profile.sibling_route_ids):
        identity = _route_identity_from_checks(before_checks, route_id=route_id)
        for checks in (withdrawn_checks, restored_checks):
            _require(_route_identity_from_checks(checks, route_id=route_id) == identity,
                     f"preserved route identity changed: {route_id}")
        if route_id in profile.imported_route_ids:
            receipt = before_checks[route_id].get("importReceipt")
            _require(isinstance(receipt, Mapping) and receipt, "missing baseline import receipt")
            for checks in (withdrawn_checks, restored_checks):
                _require(_canonical(checks[route_id].get("importReceipt")) == _canonical(receipt),
                         f"imported route receipt changed: {route_id}")
    _require(set(profile.unrelated_witness_ids) <= set(mandatory_unrelated),
             "mandatory unrelated witness profile mismatch")

    ownership_by_phase = _require_observation_dict(payload, "ownershipReceiptsByPhase")
    ownership_before = ownership_by_phase.get("before")
    ownership_withdrawn = ownership_by_phase.get("withdrawn")
    ownership_restored = ownership_by_phase.get("restored")
    _require(isinstance(ownership_before, list) and ownership_before, "missing ownership receipts before withdrawal")
    _require(isinstance(ownership_withdrawn, list), "missing ownership receipts after withdrawal")
    _require(isinstance(ownership_restored, list) and ownership_restored, "missing ownership receipts after recreation")
    owned_before = _collect_owned_path_ids(ownership_before)
    owned_withdrawn = _collect_owned_path_ids(ownership_withdrawn)
    owned_restored = _collect_owned_path_ids(ownership_restored)
    _require(withdrawn_uuid in owned_before, "selected ownership receipt is missing before withdrawal")
    _require(withdrawn_uuid not in owned_withdrawn, "selected ownership receipt remained after withdrawal")
    _require(readded_uuid in owned_restored, "selected ownership receipt is missing after recreation")
    survivor_owned_before = owned_before - {withdrawn_uuid}
    _require(survivor_owned_before <= owned_withdrawn,
             "survivor ownership receipts were not preserved during withdrawal")
    _require(survivor_owned_before <= owned_restored,
             "survivor ownership receipts were not preserved after endpoint recreation")

    forwarding_by_phase = _require_observation_dict(payload, "forwardingByPhase")
    withdrawn_forwarding = _require_observation_dict(forwarding_by_phase, "withdrawn")
    restored_forwarding = _require_observation_dict(forwarding_by_phase, "restored")
    observed_withdrawn = _extract_forwarding_observations(withdrawn_forwarding)
    observed_restored = _extract_forwarding_observations(restored_forwarding)
    _require(set(profile.required_forwarding_paths_by_phase[CONTROL_PLANE_PHASE_WITHDRAWN]) <= set(observed_withdrawn),
             "missing mandatory withdrawn forwarding paths")
    _require(set(profile.required_forwarding_paths_by_phase[CONTROL_PLANE_PHASE_ACTIVE]) <= set(observed_restored),
             "missing mandatory restored forwarding paths")
    _validate_phase_forwarding_evidence(withdrawn_forwarding, profile_id=profile_id, required_paths=profile.required_forwarding_paths_by_phase[CONTROL_PLANE_PHASE_WITHDRAWN], phase=CONTROL_PLANE_PHASE_WITHDRAWN,
                                        label="lifecycle-withdrawn", run_identity=run_identity, evidence_dir=evidence_dir)
    _validate_phase_forwarding_evidence(restored_forwarding, profile_id=profile_id, required_paths=profile.required_forwarding_paths_by_phase[CONTROL_PLANE_PHASE_ACTIVE], phase=CONTROL_PLANE_PHASE_ACTIVE,
                                        label="lifecycle-active", run_identity=run_identity, evidence_dir=evidence_dir)
    for observation in observed_withdrawn.values():
        path_id = observation["pathID"] if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else _validate_forwarding_path_observation(observation)
        source_endpoint_id = observation.get("sourceEndpointID")
        _require(
            isinstance(source_endpoint_id, str) and source_endpoint_id and source_endpoint_id not in {selected.get("id"), identity_before.get("endpointID")},
            f"withdrawn forwarding path depends on withdrawn endpoint: {path_id}",
        )
    for observation in observed_restored.values():
        path_id = observation["pathID"] if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else _validate_forwarding_path_observation(observation)
        source_endpoint_id = observation.get("sourceEndpointID")
        _require(
            isinstance(source_endpoint_id, str) and source_endpoint_id,
            f"restored forwarding source endpoint is missing for {path_id}",
        )

    if profile_id in (suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP):
        _require(
            isinstance(payload.get("siblingEvidence"), list) and payload["siblingEvidence"],
            "missing required sibling preservation evidence",
        )


def require_restarted_export_state(process_after, ownership_before, ownership_after, runtime_after, *,
                                  profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, evidence_dir=None, run_identity=None):
    """Re-evaluate saved exporter statuses against durable receipts and topology.

    This is an offline semantic check, not a new live attestation.
    """
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from profiles.kubernetes_multi_vtep import profile as p
        from evidence.kubernetes import read_lifecycle_transition
        from infrastructure.kubernetes_inputs import PROVIDER
        _require(evidence_dir is not None and run_identity, "missing Kubernetes recovery identity evidence")
        path = Path(evidence_dir) / p.DEPLOYMENT_ARTIFACT
        _require(path.is_file() and not path.is_symlink(), "missing Kubernetes deployment identity")
        expected = p.validate_deployment_identity(json.loads(path.read_text(encoding="utf-8")), run_identity=run_identity)
        worker = expected["workers"][0]
        transition = read_lifecycle_transition(evidence_dir=evidence_dir, run_identity=run_identity)
        expected_endpoints = {transition["restored"][role]["endpointID"]:
                              (p.endpoint_for_role(role).mac, p.endpoint_for_role(role).ip)
                              for role in ("a", "survivor-a")}
        local_vtep, VNI = worker["vtep"], p.VNI
        for key, value in (("runtimeLocalChassis", worker["chassis"]), ("runtimeNetworkID", p.NETWORK),
                           ("runtimeNodeUID", worker["nodeUID"]), ("runtimeInstallationUID", expected["installationUID"])):
            _require(runtime_after.get(key) == value, "Kubernetes recovery runtime/deployment mismatch: " + key)
        speaker_pin = PROVIDER
    else:
        _require(profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, "unsupported exporter recovery profile")
        from profiles.standalone_multi_vtep.profile import LOCAL_A, SURVIVOR_A, VNI
        expected_endpoints = {"multi-vtep-local-endpoint-a": (LOCAL_A["mac"], LOCAL_A["ip"]),
                              "multi-vtep-survivor-endpoint-a": (SURVIVOR_A["mac"], SURVIVOR_A["ip"])}
        local_vtep, speaker_pin = LOCAL_A["vtep"], None
    before = _require_observation_dict(process_after, "exportStatusBefore")
    after = _require_observation_dict(process_after, "exportStatusAfter")
    launch = process_after.get("exportLaunchTime")
    _require(type(launch) in (int, float) and math.isfinite(launch), "invalid exporter launch time")
    def timestamp(status):
        try:
            stamp = datetime.fromisoformat(status["Time"].replace("Z", "+00:00"))
            if stamp.tzinfo is None or not math.isfinite(stamp.timestamp()):
                raise ValueError("invalid timestamp")
            return stamp.timestamp()
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError) as exc:
            raise RuntimeError("invalid exporter status time") from exc
    old, new = timestamp(before), timestamp(after)
    _require(old <= launch <= new and new > old, "missing fresh exporter status after launch")
    expected_paths = None
    for ownership in (ownership_before, ownership_after):
        paths = ownership.get("pathUUIDs")
        _require(isinstance(paths, list) and len(paths) == len(expected_endpoints)
                 and ownership.get("receiptCount") == len(paths) and "pending" in ownership
                 and ownership["pending"] is None and ownership.get("foreignOwnershipAdopted") is False,
                 "invalid durable exporter ownership")
        ids = {_require_uuid(path, "recovery export pathUUID") for path in paths}
        _require(len(ids) == len(paths), "duplicate durable exporter path UUID")
        _require(expected_paths is None or ids == expected_paths, "durable exporter path UUIDs changed")
        expected_paths = ids
    applied_by_phase = []
    speakers = []
    for status in (before, after):
        result = _require_observation_dict(status, "Result")
        _require(status.get("Error") == "" and result.get("RecoveryState") == "RUNNING"
                 and result.get("OwnershipUnverified") is False and result.get("DryRun") is False,
                 "unhealthy exporter recovery status")
        receipts = read_export_route_receipts(status, speaker_id="speaker-a")
        _require({r["pathUUID"] for r in receipts} == expected_paths
                 and len(receipts) == len(expected_endpoints)
                 and {r["endpoint"]["id"]: (r["endpoint"]["mac"], r["endpoint"]["ip"]) for r in receipts} == expected_endpoints,
                 "exporter route receipts differ from topology or durable ownership")
        applied = result["Applied"]
        desired = result.get("Desired")
        _require(isinstance(desired, list) and sorted(_canonical(item) for item in desired)
                 == sorted(_canonical(item["Endpoint"]) for item in applied),
                 "exporter desired/applied state mismatch")
        for item in applied:
            endpoint = item["Endpoint"]
            _require(endpoint.get("Advertise") is True and endpoint.get("VNI") == VNI
                     and endpoint.get("LocalVTEP") == local_vtep
                     and endpoint.get("RouteDistinguisher") == f"{local_vtep}:{VNI}"
                     and endpoint.get("RouteTargets") == [f"64512:{VNI}"]
                     and endpoint.get("Chassis") == runtime_after["runtimeLocalChassis"]
                     and endpoint.get("NetworkID") == runtime_after["runtimeNetworkID"],
                     "exporter endpoint runtime identity mismatch")
        applied_by_phase.append(sorted(_canonical(item) for item in applied))
        speaker = _require_observation_dict(status, "SpeakerProcess")
        standalone = _require_observation_dict(speaker, "standalone")
        _require(type(speaker.get("PID")) is int and speaker["PID"] > 0
                 and all(isinstance(speaker.get(k), str) and speaker[k] for k in ("BootID", "StartTicks", "PIDNamespace", "Executable"))
                 and re.fullmatch(r"[0-9a-f]{64}", str(speaker.get("ExecutableSHA256", ""))) is not None
                 and standalone.get("installationUID") == runtime_after["runtimeInstallationUID"]
                 and standalone.get("nodeUID") == runtime_after["runtimeNodeUID"]
                 and standalone.get("routerID") == local_vtep
                 and standalone.get("asn") == 64512
                 and standalone.get("executablePath") == speaker["Executable"]
                 and standalone.get("executableSHA256") == speaker["ExecutableSHA256"],
                 "exporter speaker identity mismatch")
        if speaker_pin is not None:
            _require(speaker["Executable"] == speaker_pin.binary and speaker["ExecutableSHA256"] == speaker_pin.binary_sha256
                     and speaker["BootID"] == worker["cniDomain"]["BootID"], "Kubernetes speaker pin/boot identity mismatch")
        speakers.append(speaker)
    _require(applied_by_phase[0] == applied_by_phase[1], "exporter applied ownership state changed")
    _require(_canonical(speakers[0]) == _canonical(speakers[1]), "GoBGP speaker identity changed during restart")


def validate_recovery_observations(payload: Mapping[str, Any], *, profile_id: str, run_identity: str | None = None, evidence_dir=None) -> None:
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from profiles.kubernetes_multi_vtep.profile import build_recovery_profile
        profile = build_recovery_profile()
    else:
        _require(profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, "unsupported recovery profile")
        from profiles.standalone_multi_vtep.profile import build_standalone_multi_vtep_recovery_profile
        profile = build_standalone_multi_vtep_recovery_profile()
    _require(payload.get("profileID") == profile_id, "recovery profile identity mismatch")
    _require(payload.get("selectedChassis") == profile.selected_chassis_key, "recovery chassis mismatch")
    _require(payload.get("status") == "PASS", "recovery status is not PASS")
    _require(isinstance(payload.get("oldPid"), str) and payload["oldPid"], "missing old process identity")
    _require(isinstance(payload.get("newPid"), str) and payload["newPid"], "missing new process identity")
    _require(isinstance(payload.get("oldStartTime"), str) and payload["oldStartTime"], "missing old process start identity")
    _require(isinstance(payload.get("newStartTime"), str) and payload["newStartTime"], "missing new process start identity")
    _require(payload["oldPid"] != payload["newPid"], "process identity did not change after restart")
    _require(payload["oldStartTime"] != payload["newStartTime"], "process start identity did not change after restart")
    _require(payload.get("processReplaced") is True, "missing process replacement attestation")
    process_before = _require_observation_dict(payload, "processBefore")
    process_after = _require_observation_dict(payload, "processAfter")
    _require(process_before.get("pid") == payload.get("oldPid"), "pre-restart process PID correlation mismatch")
    _require(process_after.get("pid") == payload.get("newPid"), "post-restart process PID correlation mismatch")
    _require(
        process_before.get("startTime") == payload.get("oldStartTime"),
        "pre-restart process start-time correlation mismatch",
    )
    _require(
        process_after.get("startTime") == payload.get("newStartTime"),
        "post-restart process start-time correlation mismatch",
    )
    _require(isinstance(process_before.get("executable"), str) and process_before.get("executable"), "missing pre-restart process binary identity")
    _require(isinstance(process_after.get("executable"), str) and process_after.get("executable"), "missing post-restart process binary identity")
    runtime_before = _require_observation_dict(payload, "runtimeAttestationBefore")
    runtime_after = _require_observation_dict(payload, "runtimeAttestationAfter")
    _require(runtime_before.get("peerPIDFDReady") is True, "missing pre-restart positive SO_PEERPIDFD readiness")
    _require(runtime_after.get("peerPIDFDReady") is True, "missing post-restart positive SO_PEERPIDFD readiness")
    for runtime, process in ((runtime_before, process_before), (runtime_after, process_after)):
        probe = _require_observation_dict(runtime, "peerPIDFDProbe")
        _require(probe.get("operation") == "getsockopt(SOL_SOCKET, SO_PEERPIDFD)"
                 and probe.get("socket") == "AF_UNIX/SOCK_STREAM"
                 and type(probe.get("level")) is int and probe["level"] == 1
                 and type(probe.get("option")) is int and probe["option"] == 77
                 and type(probe.get("peerPidFD")) is int and probe["peerPidFD"] >= 0
                 and probe.get("descriptor") == "anon_inode:[pidfd]", "invalid persisted SO_PEERPIDFD probe")
        for key in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID"):
            _require(isinstance(runtime.get(key), str) and runtime[key], f"missing runtime attestation: {key}")
            _require(runtime_before.get(key) == runtime_after.get(key), f"runtime identity changed: {key}")
        _require(runtime.get("processPID") == process.get("pid") and
                 runtime.get("processStartTime") == process.get("startTime"), "runtime process correlation mismatch")
        _require(process.get("executable") == profile.expected_process_binary, "recovery executable mismatch")
        if runtime.get("binaryPath") is not None:
            _require(runtime["binaryPath"] == process["executable"], "runtime binary mismatch")
    ownership_before = _require_observation_dict(payload, "ownershipBefore")
    ownership_after = _require_observation_dict(payload, "ownershipAfter")
    _require(
        ownership_before.get("foreignOwnershipAdopted") is False,
        "missing strict pre-restart foreign ownership non-adoption observation",
    )
    _require(
        ownership_after.get("foreignOwnershipAdopted") is False,
        "missing strict post-restart foreign ownership non-adoption observation",
    )
    _require(payload.get("ownershipRecovered") is True, "missing owned-state recovery evidence")
    _require(_canonical(ownership_before) == _canonical(ownership_after), "ownership state changed after restart")
    require_restarted_export_state(process_after, ownership_before, ownership_after, runtime_after,
                                   profile_id=profile_id, evidence_dir=evidence_dir, run_identity=run_identity)

    speaker_before = _require_observation_dict(payload, "speakerBefore")
    speaker_after = _require_observation_dict(payload, "speakerAfter")
    for label, speaker in (("before", speaker_before), ("after", speaker_after)):
        _require(
            speaker.get("sessionReady") is True and speaker.get("evpnFamilyReady") is True,
            f"missing positive EVPN readiness {label} restart",
        )
        _require(isinstance(speaker.get("peer"), str) and speaker.get("peer"), f"missing BGP peer identity {label} restart")
    _require(speaker_after.get("peer") == speaker_before.get("peer"), "BGP peer identity changed across restart")

    import_before = _require_observation_dict(payload, "importBefore")
    import_after = _require_observation_dict(payload, "importAfter")
    _require(import_before and import_after, "import-state recovery observation is missing")
    require_restarted_import_state(import_before, import_after,
                                   launch_time=process_after.get("exportLaunchTime"))
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from profiles.kubernetes_multi_vtep import profile as k8s
        expected_import = next(r for r in k8s.build_control_plane_profile().routes
                               if r.route_id == "external-endpoint-on-a")
        _require(speaker_before["peer"] == speaker_after["peer"] == k8s.REMOTE_VTEP,
                 "Kubernetes recovery peer mismatch")
        for status in (import_before, import_after):
            _select_import_receipt(status, expectation=expected_import)
            for receipt in status["Receipts"]:
                endpoint = receipt["Endpoint"]
                _require(endpoint.get("MAC") == k8s.REMOTE_MAC and endpoint.get("IP") == k8s.REMOTE_IP
                         and endpoint.get("NetworkID") == k8s.NETWORK and endpoint.get("RemoteVTEP") == k8s.REMOTE_VTEP
                         and endpoint.get("VNI") == k8s.VNI, "Kubernetes recovery imported ownership mismatch")

    control_plane_after = _require_observation_dict(payload, "controlPlaneAfter")
    route_checks = control_plane_after.get("routeChecks")
    _require(isinstance(route_checks, Mapping) and route_checks, "missing recovered control-plane route observations")
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        routes = [r for r in k8s.build_control_plane_profile().routes if CONTROL_PLANE_PHASE_ACTIVE in r.phases]
        _require(set(route_checks) == {r.route_id for r in routes}, "Kubernetes recovery route membership mismatch")
        for route in routes:
            _require(_route_identity_from_checks(route_checks, route_id=route.route_id) == {
                "routeID": route.route_id, "mac": route.expected_mac, "ip": route.expected_ip,
                "speakerID": route.speaker_id, "chassisID": route.chassis_id}, "Kubernetes recovered route identity mismatch")

    _require(
        isinstance(payload.get("restoredForwarding"), list) and payload["restoredForwarding"],
        "missing restored forwarding evidence after recovery",
    )
    recovered_paths = _extract_forwarding_observations({"observations": payload["restoredForwarding"]})
    _require(set(profile.required_forwarding_paths) <= set(recovered_paths), "missing mandatory recovery forwarding paths")
    forwarding_evidence = _require_observation_dict(payload, "forwardingEvidence")
    _validate_phase_forwarding_evidence(forwarding_evidence, profile_id=profile_id, required_paths=profile.required_forwarding_paths,
                                        label="recovery-active", run_identity=run_identity, evidence_dir=evidence_dir)
    _require(_canonical(forwarding_evidence["paths"]) == _canonical(payload["restoredForwarding"]), "recovery forwarding aliases disagree")
    for item in payload["restoredForwarding"]:
        _require(isinstance(item, Mapping), "restored forwarding observation is malformed")
        if profile_id != suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            _validate_forwarding_path_observation(item)
        source_endpoint_id = item.get("sourceEndpointID")
        _require(
            isinstance(source_endpoint_id, str) and source_endpoint_id,
            "restored forwarding source endpoint identity is missing",
        )
    _require(payload.get("siblingPreserved") is True, "missing sibling preservation evidence after recovery")
    sibling = _require_observation_dict(payload, "siblingWitnesses")
    unrelated = _require_observation_dict(payload, "unrelatedWitnesses")
    sibling_before = sibling.get("before")
    sibling_after = sibling.get("after")
    unrelated_before = unrelated.get("before")
    unrelated_after = unrelated.get("after")
    _require(isinstance(sibling_before, Mapping) and sibling_before, "missing sibling witness observations before restart")
    _require(isinstance(sibling_after, Mapping) and sibling_after, "missing sibling witness observations after restart")
    _require(isinstance(unrelated_before, Mapping) and unrelated_before, "missing unrelated witness observations before restart")
    _require(isinstance(unrelated_after, Mapping) and unrelated_after, "missing unrelated witness observations after restart")
    mandatory_sibling = payload.get("mandatorySiblingWitnessIDs")
    mandatory_unrelated = payload.get("mandatoryUnrelatedWitnessIDs")
    _require(
        isinstance(mandatory_sibling, list) and all(isinstance(item, str) and item for item in mandatory_sibling),
        "missing mandatory sibling witness identity list",
    )
    _require(
        isinstance(mandatory_unrelated, list) and all(isinstance(item, str) and item for item in mandatory_unrelated),
        "missing mandatory unrelated witness identity list",
    )
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes import read_recovery_witnesses
        expected_witnesses = read_recovery_witnesses(evidence_dir=evidence_dir, run_identity=run_identity)
        _require(unrelated_before == expected_witnesses and unrelated_after == expected_witnesses,
                 "Kubernetes recovery witnesses differ from actual CNI phases")
    _require(set(mandatory_sibling) == set(profile.sibling_witness_ids), "mandatory sibling witness profile mismatch")
    _require(set(mandatory_unrelated) == set(profile.unrelated_witness_ids), "mandatory unrelated witness profile mismatch")
    _require(sibling_before.get("siblingRunning") is True and sibling_after.get("siblingRunning") is True, "sibling process is not running")
    _require_witness_observation(
        sibling_before,
        witness_ids=tuple(mandatory_sibling),
        label="recovery-sibling-before",
    )
    _require_witness_observation(
        sibling_after,
        witness_ids=tuple(mandatory_sibling),
        label="recovery-sibling-after",
    )
    _require_witness_observation(
        unrelated_before,
        witness_ids=tuple(mandatory_unrelated),
        label="recovery-unrelated-before",
    )
    _require_witness_observation(
        unrelated_after,
        witness_ids=tuple(mandatory_unrelated),
        label="recovery-unrelated-after",
    )
    _require(_canonical(_recovery_sibling_semantics(sibling_before)) == _canonical(_recovery_sibling_semantics(sibling_after)), "sibling witness observations changed across restart")
    _require(
        _canonical(unrelated_before) == _canonical(unrelated_after),
        "unrelated witness observations changed across restart",
    )


def lifecycle_artifact_names(payload, *, profile_id):
    names = ["lifecycle.json"]
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes_forwarding import phase_artifact_names
        names.append("k8s-cni-phase-before.json")
        for phase, label in (("withdrawn", "lifecycle-withdrawn"), ("restored", "lifecycle-active")):
            names.extend(phase_artifact_names(payload["forwardingByPhase"][phase], label=label))
    return list(dict.fromkeys(names))


def recovery_artifact_names(payload, *, profile_id):
    names = ["restart.json"]
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes_forwarding import phase_artifact_names
        names.extend(("k8s-cni-phase-before.json", "k8s-cni-phase-withdrawn.json", "k8s-cni-phase-recovery.json"))
        names.extend(phase_artifact_names(payload["forwardingEvidence"], label="recovery-active"))
    return list(dict.fromkeys(names))


def build_executable_case_handlers(
    *,
    profile_id: str,
    execute: bool,
    callbacks: ExecutableCaseCallbacks,
    run_identity: str | None = None,
) -> Mapping[str, Callable[[], Any]]:
    result_file = {suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP: "standalone-single-vtep-result.json",
                   suite_contracts.PROFILE_STANDALONE_MULTI_VTEP: "standalone-multi-vtep-result.json",
                   suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP: "k8s-result.json"}[profile_id]

    active_observation = None

    def control_plane_case() -> Dict[str, Any]:
        nonlocal active_observation
        baseline = step_call("CONTROL.BASELINE", execute_common_control_plane_test,
            label=CONTROL_PLANE_PHASE_BASELINE,
            phase=CONTROL_PLANE_PHASE_BASELINE,
            profile=callbacks.control_plane_profile,
            adapter=callbacks.control_plane_adapter,
        )
        validate_control_plane_observations(baseline, execute=False)
        observations: Dict[str, Any] = {"baseline": dict(baseline)}
        evidence = ["baseline-control-plane.json"]
        if execute:
            step_call("FORWARD.LEARN", _prime_active_phase_learning,
                profile=callbacks.forwarding_profile,
                adapter=callbacks.forwarding_adapter,
                kubernetes_context=getattr(callbacks, "kubernetes_forwarding_context", None),
            )
            active = step_call("CONTROL.ACTIVE", execute_common_control_plane_test,
                label=CONTROL_PLANE_PHASE_ACTIVE,
                phase=CONTROL_PLANE_PHASE_ACTIVE,
                profile=callbacks.control_plane_profile,
                adapter=callbacks.control_plane_adapter,
            )
            validate_control_plane_observations(active, execute=True)
            observations["active"] = dict(active)
            if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
                active_observation = active
            evidence.append("active-control-plane.json")
        return {"observations": observations, "evidence": evidence}

    def dataplane_case() -> Dict[str, Any]:
        extra = {}
        if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            _require(active_observation is not None, "Kubernetes active control-plane case must precede forwarding")
            extra["active_control_plane"] = active_observation
        payload = execute_common_attributed_forwarding_test(
            label=CONTROL_PLANE_PHASE_BASELINE,
            control_plane_profile=callbacks.control_plane_profile,
            control_plane_adapter=callbacks.control_plane_adapter,
            owned_state_profile=callbacks.owned_state_profile,
            owned_state_adapter=callbacks.owned_state_adapter,
            forwarding_profile=callbacks.forwarding_profile,
            forwarding_adapter=callbacks.forwarding_adapter,
            kubernetes_context=getattr(callbacks, "kubernetes_forwarding_context", None),
            **extra,
        )
        evidence_dir = callbacks.kubernetes_evidence_dir if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else None
        validate_forwarding_observations(payload, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
        evidence = ["baseline-dataplane.json", "active-control-plane.json", "active-owned-state.json"]
        if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            from evidence.kubernetes_forwarding import phase_artifact_names
            evidence.extend(phase_artifact_names(payload, label="baseline"))
        return {
            "observations": dict(payload),
            "evidence": evidence,
        }

    def lifecycle_case() -> Dict[str, Any]:
        if callbacks.lifecycle_profile is not None and callbacks.lifecycle_adapter is not None:
            payload = execute_common_lifecycle_test(
                profile=callbacks.lifecycle_profile,
                adapter=callbacks.lifecycle_adapter,
            )
        else:
            _require(callbacks.lifecycle is not None, "missing common lifecycle case implementation")
            payload = callbacks.lifecycle()
        evidence_dir = callbacks.kubernetes_evidence_dir if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else None
        validate_lifecycle_observations(payload, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
        return {"observations": dict(payload), "evidence": lifecycle_artifact_names(payload, profile_id=profile_id)}

    def recovery_case() -> Dict[str, Any]:
        if callbacks.recovery_profile is not None and callbacks.recovery_adapter is not None:
            payload = execute_common_recovery_test(
                profile=callbacks.recovery_profile,
                adapter=callbacks.recovery_adapter,
            )
        else:
            _require(callbacks.recovery is not None, "missing common recovery case implementation")
            payload = callbacks.recovery()
        evidence_dir = callbacks.kubernetes_evidence_dir if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP else None
        validate_recovery_observations(payload, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
        return {"observations": dict(payload), "evidence": recovery_artifact_names(payload, profile_id=profile_id)}

    def cleanup_case() -> Dict[str, Any]:
        payload = callbacks.cleanup()
        return {"observations": dict(payload), "evidence": [result_file]}

    def acceptance_case() -> Dict[str, Any]:
        payload = callbacks.acceptance()
        return {"observations": dict(payload), "evidence": ["suite-evidence-v1.json", result_file]}

    handlers = {
        "case-control-plane-baseline": control_plane_case,
        "case-dataplane-forwarding": dataplane_case,
        "case-lifecycle": lifecycle_case,
        "case-recovery": recovery_case,
        "case-cleanup": cleanup_case,
        "case-acceptance": acceptance_case,
    }
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes import read_case_artifact

        def kubernetes_case(contract_id, callback):
            _require(callback is not None and callbacks.kubernetes_evidence_dir is not None and run_identity,
                     "Kubernetes case adapter/evidence/run identity missing")
            observation = step_call("K8S.CNI_EVIDENCE", callback) if contract_id == "TSV2-C202" else callback()
            _require(isinstance(observation, Mapping), "Kubernetes case observation missing")
            return read_case_artifact(evidence_dir=callbacks.kubernetes_evidence_dir,
                run_identity=run_identity, contract_id=contract_id, observation=observation)

        handlers["case-k8s-operator"] = lambda: kubernetes_case("TSV2-C201", callbacks.kubernetes_operator)
        handlers["case-k8s-cni"] = lambda: kubernetes_case("TSV2-C202", callbacks.kubernetes_cni)
    return handlers
