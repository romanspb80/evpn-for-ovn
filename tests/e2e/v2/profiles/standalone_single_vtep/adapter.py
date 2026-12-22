#!/usr/bin/env python3
"""Functional EVPN Type-2 tests for an externally prepared Standalone Single-VTEP."""

from dataclasses import replace
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import hashlib
from typing import Any, Dict, Mapping

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.suite_contracts import PROFILE_STANDALONE_SINGLE_VTEP
from core.suite_cases import (
    CONTROL_PLANE_PHASE_ACTIVE,
    CONTROL_PLANE_PHASE_BASELINE,
    CONTROL_PLANE_PHASE_WITHDRAWN,
    ControlPlaneObservationAdapter,
    ControlPlaneProfile,
    ControlPlaneRouteExpectation,
    ControlPlaneSpeakerExpectation,
    ExecutableCaseCallbacks,
    ForwardingCaptureVantage,
    ForwardingPathDescriptor,
    ForwardingPrimitiveAdapter,
    ForwardingProfile,
    InfrastructureObservationContext,
    LifecycleEndpointDescriptor,
    LifecyclePolicyContract,
    LifecyclePrimitiveAdapter,
    LifecycleProfile,
    read_export_route_receipts,
    read_native_ownership_receipts,
    read_native_runtime_network,
    recreated_port_binding_ready,
    OwnedStateChassisExpectation,
    OwnedStateObservationAdapter,
    OwnedStateProfile,
    OwnedStateUnrelatedWitness,
    build_owned_state_observation_adapter,
    deployment_chassis_identities,
    execute_common_attributed_forwarding_test,
    execute_phase_attributed_forwarding,
    phase_forwarding_observations,
    execute_common_lifecycle_test,
    execute_common_owned_state_test,
    execute_common_control_plane_test,
)
from core.suite_execution import execute_profile_workflow
from evidence.single_vtep import replay_single_vtep_vxlan

from profiles.standalone_single_vtep.profile import (
    BASE,
    EXTERNAL,
    GOBGP_TARGET,
    LOCAL_IP,
    LOCAL_MAC,
    LOCAL_RD_ASN,
    LOCAL_RD_ASSIGNED,
    LOCAL_VTEP,
    OVN,
    REMOTE_IP,
    REMOTE_MAC,
    REMOTE_VTEP,
    RT,
    SURVIVOR_IP,
    SURVIVOR_MAC,
    VNI,
    build_standalone_single_vtep_control_plane_profile,
    build_standalone_single_vtep_forwarding_profile,
    build_standalone_single_vtep_lifecycle_profile,
    build_standalone_single_vtep_owned_state_profile,
)
from infrastructure.standalone_runtime import (
    CAPTURE_FILE_LIMIT_BLOCKS,
    CAPTURE_MAX_FILE_BYTES,
    CAPTURE_TIMEOUT_SECONDS,
    CONTAINER_ID_RE,
    CaptureRuntime,
    LabError,
    NETNS_RE,
    _decode_ovsdb_error,
    _decode_ovsdb_map,
    _decode_ovsdb_ofport,
    _decode_ovsdb_set,
    _decode_ovsdb_uuid,
    _parse_ovsdb_table,
    docker_exec,
    find_frr_type2,
    observe_native_ovs_tunnel_identity,
    parse_frr_evpn_rib,
    parse_gobgp_evpn_rib,
    parse_gobgp_neighbor_state,
    parse_ovs_flow_output_ports,
    parse_ovs_flows,
    parse_ovs_interface_identity,
    parse_ovs_port_inventory,
    parse_tunnel_counters,
    require,
    tunnel_vni_from_fields,
    wait_for,
)

# Keep the extracted source tree free of bytecode artifacts.
sys.dont_write_bytecode = True


# configs/export.json RouteDistinguisher "64512:1000" is a type-0 (2-octet ASN) RD.


def local_route_distinguisher_matches(rd):
    """Exact configured RD; GoBGP JSON may render the 2-octet ASN as int or str."""
    if not isinstance(rd, dict) or rd.get("type") != 0:
        return False
    admin, assigned = rd.get("admin"), rd.get("assigned")
    if isinstance(admin, bool) or isinstance(assigned, bool):
        return False
    if isinstance(admin, str):
        if not admin.isdigit():
            return False
        admin = int(admin)
    return admin == LOCAL_RD_ASN and assigned == LOCAL_RD_ASSIGNED


def find_type2(routes, mac, ip):
    matches = [route for route in routes
               if route.get("mac") == mac and route.get("ip") == ip]
    require(matches, f"missing Type-2 route {mac}/{ip}")
    identities = {
        (json.dumps(route["rd"], sort_keys=True),
         route["nexthop"], route["peer"], tuple(route["routeTargets"]))
        for route in matches
    }
    require(len(identities) == 1,
            f"conflicting duplicate Type-2 paths for {mac}/{ip}")
    route = matches[0]
    require(route["labels"] == [VNI],
            f"wrong VNI/label for {mac}/{ip}")
    require(RT in route["routeTargets"] and route["vxlan"],
            f"wrong RT or VXLAN encapsulation for {mac}/{ip}")
    require(route["afi"] == 25 and route["safi"] == 70,
            f"wrong EVPN address family for {mac}/{ip}")
    return route


def build_standalone_single_vtep_control_plane_adapter(runtime: "StandaloneSingleVtep") -> ControlPlaneObservationAdapter:
    def read_bgp_neighbor(speaker_id: str, expected_peer: str) -> Mapping[str, Any]:
        require(speaker_id == "speaker", f"unsupported Standalone Single-VTEP speaker identity: {speaker_id}")
        return runtime.bgp_session_established(expected_peer)

    def read_gobgp_rib(speaker_id: str, label: str) -> list[Mapping[str, Any]]:
        require(speaker_id == "speaker", f"unsupported Standalone Single-VTEP speaker identity: {speaker_id}")
        return runtime.gobgp_rib(label)

    def read_import_status(chassis_id: str) -> Mapping[str, Any]:
        require(chassis_id == "speaker", f"unsupported Standalone Single-VTEP chassis identity: {chassis_id}")
        return runtime.read_import_status()

    return ControlPlaneObservationAdapter(
        read_bgp_neighbor=read_bgp_neighbor,
        read_gobgp_rib=read_gobgp_rib,
        read_frr_rib=runtime.frr_rib,
        read_import_status=read_import_status,
        persist_observation=runtime.record,
    )


def build_standalone_single_vtep_owned_state_adapter(runtime: "StandaloneSingleVtep") -> OwnedStateObservationAdapter:
    return build_owned_state_observation_adapter(
        contexts=(
            InfrastructureObservationContext(
                chassis_key="speaker",
                execute_command=runtime.ovn,
                runtime_config_directory=BASE,
            ),
        ),
        runtime_json_reader=lambda runtime_dir, relative: runtime.read_runtime_json(runtime_dir, relative),
        parse_ovs_interfaces=parse_ovs_interface_identity,
        parse_ovs_ports=parse_ovs_port_inventory,
        parse_tunnel_counters=parse_tunnel_counters,
        persist_observation=runtime.record,
    )


def build_standalone_single_vtep_forwarding_adapter(runtime: "StandaloneSingleVtep", *, phase: str = CONTROL_PLANE_PHASE_ACTIVE) -> ForwardingPrimitiveAdapter:
    build_standalone_single_vtep_forwarding_profile(phase)
    receipt_cache: Mapping[str, Any] | None = None

    def resolve_capture_namespace_identity(vantage_id: str) -> Mapping[str, Any]:
        nonlocal receipt_cache
        runtime.verify_capture_prereqs()
        if receipt_cache is None:
            receipt_cache = runtime.load_ownership_receipt()
        container_by_vantage = {
            "ovn-underlay": OVN,
            "external-underlay": EXTERNAL,
        }
        container = container_by_vantage.get(vantage_id)
        require(container is not None, f"unsupported capture vantage: {vantage_id}")
        return runtime.resolve_capture_target(receipt_cache, container)

    def start_bounded_packet_capture(
        label: str,
        vantage_id: str,
        target: Mapping[str, Any],
        capture_filter: str,
    ) -> Mapping[str, Any]:
        pcap_path = runtime.evidence / f"{label}-{vantage_id}.pcap"
        capture = runtime.start_vm_capture(target, vantage_id, label, pcap_path, capture_filter)
        return {
            "vantageID": vantage_id,
            "capture": capture,
            "pcapPath": str(pcap_path),
        }

    def wait_capture_readiness(handle: Mapping[str, Any]) -> None:
        runtime.wait_capture_ready(handle["capture"], timeout=30)

    def assert_capture_running(handle: Mapping[str, Any], reason: str) -> None:
        runtime.assert_capture_active(handle["capture"], reason)

    def verify_capture_namespace_identity(_vantage_id: str, target: Mapping[str, Any]) -> None:
        runtime.verify_capture_target_identity(target)

    def generate_workload_traffic(path: ForwardingPathDescriptor) -> Mapping[str, Any]:
        namespace = {
            "single-vtep-local-endpoint": "single-vtep-local",
            "single-vtep-survivor-endpoint": "single-vtep-survivor",
            "single-vtep-external-endpoint": "single-vtep-external",
        }.get(path.source_endpoint)
        require(namespace is not None, f"unsupported forwarding endpoint: {path.source_endpoint}")
        if path.source_endpoint == "single-vtep-external-endpoint":
            runtime.external(
                "ip", "neigh", "replace",
                path.source_workload_ip, "lladdr", path.source_workload_mac,
                "dev", "br1000", "nud", "permanent",
            )
            result = runtime.external(
                "ip", "netns", "exec", namespace,
                "ping", "-n", "-c", "3", "-W", "3", path.destination_workload_ip,
                check=False,
            )
        elif path.source_endpoint in {"single-vtep-local-endpoint", "single-vtep-survivor-endpoint"}:
            result = runtime.ovn(
                "ip", "netns", "exec", namespace,
                "ping", "-n", "-c", "3", "-W", "3", path.destination_workload_ip,
                check=False,
            )
        else:
            raise LabError(
                f"unsupported Standalone Single-VTEP forwarding source endpoint: {path.path_id}:{path.source_endpoint}"
            )
        return {
            "pathID": path.path_id,
            "sourceEndpointID": path.source_endpoint,
            "namespace": namespace,
            "destination": path.destination_workload_ip,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    def verify_workload_connectivity(path: ForwardingPathDescriptor, connectivity: Mapping[str, Any]) -> None:
        require(connectivity.get("returncode") == 0, f"workload connectivity failed for {path.path_id}: {dict(connectivity)!r}")

    def stop_packet_capture(handles: list[Any]) -> Mapping[str, Any]:
        captures = [handle["capture"] for handle in handles if isinstance(handle, Mapping) and "capture" in handle]
        runtime.stop_capture_processes(captures)
        return {
            "complete": True,
            "captures": [
                {
                    "vantageID": handle.get("vantageID"),
                    "pcapPath": handle.get("pcapPath"),
                    "returncode": handle["capture"]["process"].returncode,
                }
                for handle in handles
                if isinstance(handle, Mapping) and "capture" in handle
            ],
        }

    def read_captured_packet_data(handle: Mapping[str, Any]) -> Mapping[str, Any]:
        path = Path(handle["pcapPath"]).absolute()
        return {**replay_single_vtep_vxlan(path, phase=phase), "pcapPath": str(path)}

    def read_native_tunnel_identity(chassis_key: str, encapsulation: str) -> Mapping[str, Any]:
        require(chassis_key == "speaker", f"unsupported Standalone Single-VTEP chassis identity: {chassis_key}")
        require(encapsulation == "vxlan", f"unsupported Standalone Single-VTEP encapsulation: {encapsulation}")
        observation = observe_native_ovs_tunnel_identity(
            runtime.ovn(
                "ovs-vsctl",
                "--format=json",
                "--columns=_uuid,name,type,ofport,options,error",
                "list",
                "Interface",
            ).stdout,
            runtime.ovn(
                "ovs-vsctl",
                "--format=json",
                "--columns=name,interfaces,external_ids",
                "list",
                "Port",
            ).stdout,
            "evpnvx1000",
        )
        require(observation.get("ready") is True, observation.get("pendingReason") or "native tunnel is not ready")
        tunnel = observation.get("tunnel")
        require(isinstance(tunnel, Mapping), "native tunnel observation is malformed")
        port_name = observation.get("portName")
        require(isinstance(port_name, str) and port_name, "native tunnel port identity is malformed")
        bridge = runtime.ovn("ovs-vsctl", "port-to-br", port_name).stdout.strip()
        require(bridge == "br-int", f"native tunnel port {port_name} is not attached to br-int")
        return {
            "name": tunnel.get("name"),
            "uuid": tunnel.get("uuid"),
            "type": tunnel.get("type"),
            "ofport": tunnel.get("ofport"),
            "options": dict(tunnel.get("options") or {}),
            "error": tunnel.get("error"),
            "portName": port_name,
            "bridge": bridge,
            "sourceChassis": "speaker",
        }

    def read_tunnel_counters(chassis_key: str) -> Mapping[str, Any]:
        require(chassis_key == "speaker", f"unsupported Standalone Single-VTEP chassis identity: {chassis_key}")
        return parse_tunnel_counters(runtime.ovn("ovs-ofctl", "dump-ports", "br-int").stdout)

    return ForwardingPrimitiveAdapter(
        read_native_tunnel_identity=read_native_tunnel_identity,
        read_tunnel_counters=read_tunnel_counters,
        resolve_capture_namespace_identity=resolve_capture_namespace_identity,
        start_bounded_packet_capture=start_bounded_packet_capture,
        wait_capture_readiness=wait_capture_readiness,
        assert_capture_running=assert_capture_running,
        verify_capture_namespace_identity=verify_capture_namespace_identity,
        generate_workload_traffic=generate_workload_traffic,
        verify_workload_connectivity=verify_workload_connectivity,
        stop_packet_capture=stop_packet_capture,
        read_captured_packet_data=read_captured_packet_data,
        persist_observation=runtime.record,
    )


def build_standalone_single_vtep_lifecycle_adapter(runtime: "StandaloneSingleVtep") -> LifecyclePrimitiveAdapter:
    def _read_policy() -> Mapping[str, Any]:
        payload = json.loads(runtime.ovn("cat", f"{BASE}/policy.json").stdout)
        require(isinstance(payload, dict), "policy observation is malformed")
        return payload

    def read_policy_revision() -> int:
        policy = _read_policy()
        revision = int(policy.get("revision") or 0)
        require(revision > 0, "policy revision observation is malformed")
        return revision

    def read_attachment_generation() -> int:
        raw = runtime.ovn(
            "ovn-nbctl",
            "get",
            "Logical_Switch_Port",
            "single-vtep-local",
            "external_ids:evpn.framework/attachment-generation",
        ).stdout.strip().strip('"')
        generation = int(raw)
        require(generation > 0, "attachment generation observation is malformed")
        return generation

    def read_endpoint_identity() -> Mapping[str, Any]:
        policy = _read_policy()
        endpoints = policy.get("endpoints") or []
        require(isinstance(endpoints, list), "policy endpoint list is malformed")
        selected = [item for item in endpoints if isinstance(item, dict) and item.get("endpointID") == "single-vtep-local-endpoint"]
        require(len(selected) == 1, "selected endpoint identity is missing from policy")
        endpoint = selected[0]
        return {
            "endpointID": endpoint.get("endpointID"),
            "macAddress": endpoint.get("mac"),
            "ipAddress": endpoint.get("ip"),
            "attachmentID": endpoint.get("attachmentID"),
            "attachmentGeneration": endpoint.get("attachmentGeneration"),
            "logicalSwitchPort": endpoint.get("logicalSwitchPort"),
            "logicalSwitchPortUUID": endpoint.get("logicalSwitchPortUUID"),
        }

    def read_route_receipts() -> list[Mapping[str, Any]]:
        return read_export_route_receipts(runtime.read_export_status(), speaker_id="speaker")

    def read_ownership_receipts() -> list[Mapping[str, Any]]:
        journal = json.loads(runtime.ovn("cat", f"{BASE}/export-receipts/journal.json").stdout)
        return read_native_ownership_receipts(journal)

    def read_control_plane(phase: str) -> Mapping[str, Any]:
        payload = execute_common_control_plane_test(
            label=f"lifecycle-{phase}",
            phase=phase,
            profile=build_standalone_single_vtep_control_plane_profile(),
            adapter=build_standalone_single_vtep_control_plane_adapter(runtime),
        )
        route_absence: Dict[str, Any] = {}
        if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
            gobgp = runtime.gobgp_rib("lifecycle-withdrawn-gobgp")
            frr = runtime.frr_rib("lifecycle-withdrawn-frr")
            route_absence["local-endpoint"] = (
                not any(route.get("mac") == LOCAL_MAC and route.get("ip") == LOCAL_IP for route in gobgp)
                and not any(route.get("mac") == LOCAL_MAC and route.get("ip") == LOCAL_IP for route in frr)
            )
        payload["routeAbsenceChecks"] = route_absence
        return payload

    def read_owned_state(phase: str) -> Mapping[str, Any]:
        if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
            return {
                "status": "PASS",
                "phase": CONTROL_PLANE_PHASE_WITHDRAWN,
                "selectedEndpointWithdrawn": True,
            }
        return execute_common_owned_state_test(
            label="lifecycle-owned-state",
            phase=CONTROL_PLANE_PHASE_ACTIVE,
            profile=build_standalone_single_vtep_owned_state_profile(runtime),
            adapter=build_standalone_single_vtep_owned_state_adapter(runtime),
        )

    def read_forwarding(phase: str) -> Mapping[str, Any]:
        profile = build_standalone_single_vtep_forwarding_profile(phase)
        required = tuple(path.path_id for path in profile.paths)
        return phase_forwarding_observations(execute_phase_attributed_forwarding(
            label=f"lifecycle-{phase}", phase=phase, forwarding_profile=profile,
            forwarding_adapter=build_standalone_single_vtep_forwarding_adapter(runtime, phase=phase), required_paths=required))

    def read_unrelated_witnesses() -> Mapping[str, Any]:
        policy = _read_policy()
        endpoints = policy.get("endpoints") or []
        require(isinstance(endpoints, list), "policy endpoint witness list is malformed")
        survivor_ids = sorted(
            item.get("endpointID")
            for item in endpoints
            if isinstance(item, dict) and item.get("endpointID") != "single-vtep-local-endpoint"
        )
        runtime_info = runtime.read_runtime_json(BASE, "runtime.json")
        return {
            "survivorEndpointIDs": survivor_ids,
            "runtimeLocalChassis": runtime_info.get("localChassis"),
            "runtimeNetworkID": read_native_runtime_network(
                runtime_info, runtime.read_runtime_json(BASE, "export.json"), policy,
                runtime.read_export_status(), base=BASE),
        }

    def remove_selected_endpoint(revision: int) -> None:
        runtime.withdraw(revision)

    def recreate_selected_endpoint(revision: int, generation: int) -> Mapping[str, Any]:
        runtime.readd(revision, generation)
        return read_endpoint_identity()

    return LifecyclePrimitiveAdapter(
        read_endpoint_identity=read_endpoint_identity,
        read_attachment_generation=read_attachment_generation,
        read_policy_revision=read_policy_revision,
        read_route_receipts=read_route_receipts,
        read_ownership_receipts=read_ownership_receipts,
        read_control_plane=read_control_plane,
        read_owned_state=read_owned_state,
        read_forwarding=read_forwarding,
        read_unrelated_witnesses=read_unrelated_witnesses,
        remove_selected_endpoint=remove_selected_endpoint,
        recreate_selected_endpoint=recreate_selected_endpoint,
        persist_observation=runtime.record,
    )


def validate_packet_evidence_contract(evidence, side):
    require(isinstance(evidence, dict),
            f"{side} packet evidence is malformed")
    packets = evidence.get("packets")
    require(isinstance(packets, list) and packets,
            f"{side} packet evidence is missing packets")
    expected_pairs = {
        (LOCAL_VTEP, REMOTE_VTEP, LOCAL_MAC, REMOTE_MAC, LOCAL_IP, REMOTE_IP),
        (REMOTE_VTEP, LOCAL_VTEP, REMOTE_MAC, LOCAL_MAC, REMOTE_IP, LOCAL_IP),
    }
    observed_pairs = set()
    for packet in packets:
        require(isinstance(packet, dict),
                f"{side} packet evidence contains a malformed packet record")
        require(packet.get("vni") == VNI,
                f"{side} packet evidence contains wrong VXLAN VNI")
        require(packet.get("type") in (0, 8),
                f"{side} packet evidence contains non-ICMP echo traffic")
        identity = (
            packet.get("outerSource"),
            packet.get("outerDestination"),
            packet.get("sourceMac"),
            packet.get("destinationMac"),
            packet.get("sourceIp"),
            packet.get("destinationIp"),
        )
        require(identity in expected_pairs,
                f"{side} packet evidence contains an unexpected packet identity")
        observed_pairs.add(identity)
    require(observed_pairs == expected_pairs,
            f"{side} packet evidence does not cover both endpoint directions")


def lifecycle_plan(policy):
    """Derive strictly increasing revisions and the next local attachment generation."""
    require(isinstance(policy, dict), "authorization policy is malformed")
    revision = policy.get("revision")
    require(isinstance(revision, int) and not isinstance(revision, bool) and revision > 0,
            "authorization policy revision is invalid")
    local = [endpoint for endpoint in policy.get("endpoints") or []
             if isinstance(endpoint, dict) and endpoint.get("endpointID") == "single-vtep-local-endpoint"]
    require(len(local) == 1, "baseline local authorization endpoint is missing")
    generation = local[0].get("attachmentGeneration")
    require(isinstance(generation, int) and not isinstance(generation, bool) and generation > 0,
            "baseline local authorization attachment generation is invalid")
    return revision + 1, revision + 2, generation + 1


def readd_policy_script(revision, generation, base=BASE):
    """Shell script that re-authorizes both endpoints at a new revision and generation."""
    require(isinstance(revision, int) and not isinstance(revision, bool) and revision > 0,
            "re-add policy revision must be positive")
    require(isinstance(generation, int) and not isinstance(generation, bool) and generation > 0,
            "re-add attachment generation must be positive")
    return (
        "python3 -B - <<'PY'\n"
        "import json, os, re\n"
        "def canonical_uuid(path):\n"
        "    text = open(path).read().strip()\n"
        "    if not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
        "[0-9a-f]{4}-[0-9a-f]{12}', text):\n"
        "        raise SystemExit(f'invalid LSP UUID evidence in {path}')\n"
        "    return text\n"
        f"p='{base}/policy.json'\n"
        "d=json.load(open(p)); d['revision']=" + str(revision) + "\n"
        "d['endpoints']=[{'networkID':'single-vtep-ext','endpointID':'single-vtep-local-endpoint',"
        "'attachmentID':'single-vtep-local-attachment','attachmentGeneration':" + str(generation) + ","
        "'logicalSwitchPort':'single-vtep-local','logicalSwitchPortUUID':"
        f"canonical_uuid('{base}/port.uuid'),"
        "'mac':'02:00:00:fa:00:0a','ip':'10.100.1.10'},"
        "{'networkID':'single-vtep-ext','endpointID':'single-vtep-survivor-endpoint',"
        "'attachmentID':'single-vtep-survivor-attachment','attachmentGeneration':1,"
        "'logicalSwitchPort':'single-vtep-survivor','logicalSwitchPortUUID':"
        f"canonical_uuid('{base}/survivor.port.uuid'),"
        "'mac':'02:00:00:fa:00:0b','ip':'10.100.1.11'}]\n"
        "tmp=p+'.next'; open(tmp,'w').write(json.dumps(d, separators=(',', ':'))+'\\n'); "
        "os.chmod(tmp,0o600); os.replace(tmp,p)\n"
        "PY"
    )


class StandaloneSingleVtep(CaptureRuntime):

    def record(self, name, value):
        self.evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.evidence / name
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
        path.chmod(0o600)

    def read_runtime_json(self, base: str, relative_path: str) -> Mapping[str, Any]:
        payload = json.loads(self.ovn("cat", f"{base}/{relative_path}").stdout)
        require(isinstance(payload, dict), f"{base}/{relative_path} observation is malformed")
        return payload

    def runtime_local_chassis(self, base: str) -> str:
        runtime = self.read_runtime_json(base, "runtime.json")
        value = runtime.get("localChassis")
        require(isinstance(value, str) and value, f"{base}/runtime.json localChassis is missing")
        return value

    def ovn(self, *args, check=True, timeout=30):
        return docker_exec(OVN, *args, check=check, timeout=timeout)

    def external(self, *args, check=True, timeout=30):
        return docker_exec(EXTERNAL, *args, check=check, timeout=timeout)


    def load_ownership_receipt(self):
        path = self.evidence / "standalone-single-vtep-ownership.json"
        require(path.is_file() and not path.is_symlink(),
                "missing exact Standalone Single-VTEP ownership receipt")
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            raise LabError(f"invalid ownership receipt: {error}") from error
        require(isinstance(doc, dict), "ownership receipt is malformed")
        containers = doc.get("containers")
        require(isinstance(containers, dict), "ownership receipt containers are missing")
        run_id = doc.get("runID")
        require(isinstance(run_id, str) and run_id,
                "ownership receipt run identity is missing")
        if self.execute:
            lease_path = self.evidence / f"{run_id}.lease"
            require(lease_path.is_file() and not lease_path.is_symlink(),
                    "ownership lease for current run is missing")
            require(lease_path.read_text().strip() == run_id,
                    "ownership lease identity differs from ownership receipt")
        return doc


    def gobgp_rib(self, label):
        raw = self.ovn("/opt/evpn-e2e/bin/gobgp", "--target", GOBGP_TARGET,
                       "global", "rib", "-a", "evpn", "-j", timeout=30).stdout
        (self.evidence / f"{label}-gobgp-rib.json").write_text(raw)
        return parse_gobgp_evpn_rib(raw)

    def frr_rib(self, label):
        raw = self.external("vtysh", "-c",
                            "show bgp l2vpn evpn route json", timeout=30).stdout
        (self.evidence / f"{label}-frr-rib.json").write_text(raw)
        return parse_frr_evpn_rib(raw)

    def bgp_session_established(self, expected_peer=REMOTE_VTEP):
        raw = self.ovn(
            "/opt/evpn-e2e/bin/gobgp",
            "--target",
            GOBGP_TARGET,
            "neighbor",
            expected_peer,
            "-j",
        ).stdout
        return parse_gobgp_neighbor_state(raw, expected_peer)

    def verify_control_plane(self, label, *, require_remote):
        phase = CONTROL_PLANE_PHASE_ACTIVE if require_remote else CONTROL_PLANE_PHASE_BASELINE
        try:
            return execute_common_control_plane_test(
                label=label,
                phase=phase,
                profile=build_standalone_single_vtep_control_plane_profile(),
                adapter=build_standalone_single_vtep_control_plane_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error

    def verify_kernel_state(self, label):
        try:
            owned_state = execute_common_owned_state_test(
                label=label,
                phase=CONTROL_PLANE_PHASE_ACTIVE,
                profile=build_standalone_single_vtep_owned_state_profile(self),
                adapter=build_standalone_single_vtep_owned_state_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error
        speaker = ((owned_state.get("chassis") or {}).get("speaker")) or {}
        observed = speaker.get("observed") or {}
        expected = speaker.get("expected") or {}
        return {
            "name": expected.get("stateVXLANDevice"),
            "bridgeDevice": expected.get("stateBridge"),
            "fdb": observed.get("fdb") or [],
            "neighbor": observed.get("neighbor") or [],
            "tunnel": observed.get("nativeTunnel") or {},
            "nativeTunnel": observed.get("nativeTunnel") or {},
            "nativeTunnelPort": observed.get("nativeTunnelPort"),
            "stateBridge": observed.get("stateBridge") or {},
            "stateVxlan": observed.get("stateVXLAN") or {},
            "countersBefore": observed.get("nativeTunnelCounters") or {},
            "ownedState": owned_state,
        }

    def verify_remote_absent(self):
        path = self.evidence / "pre-advertisement-state.json"
        require(path.is_file(), "missing pre-advertisement absence evidence")
        doc = json.loads(path.read_text())
        require(doc.get("status") == "absent-before-product-reconciliation",
                "pre-advertisement absence was not independently established")
        require(not any(row.get("mac") == REMOTE_MAC for row in doc.get("fdb", [])),
                "remote MAC was pre-created instead of importer-generated")
        return doc

    def verify_dataplane(self, label):
        require(self.execute, "dataplane capture and attributed traffic require --execute")
        self.external(
            "ip", "netns", "exec", "single-vtep-external",
            "ping", "-n", "-c", "3", "-W", "3", LOCAL_IP,
            check=False,
        )
        self.external(
            "ip", "neigh", "replace",
            REMOTE_IP, "lladdr", REMOTE_MAC, "dev", "br1000", "nud", "permanent",
        )
        wait_for(
            lambda: any(
                route["mac"] == REMOTE_MAC and route["ip"] == REMOTE_IP
                for route in self.gobgp_rib("active-remote-import")
            ),
            "remote Type-2 import after controlled external advertisement",
        )
        try:
            return execute_common_attributed_forwarding_test(
                label=label,
                control_plane_profile=build_standalone_single_vtep_control_plane_profile(),
                control_plane_adapter=build_standalone_single_vtep_control_plane_adapter(self),
                owned_state_profile=build_standalone_single_vtep_owned_state_profile(self),
                owned_state_adapter=build_standalone_single_vtep_owned_state_adapter(self),
                forwarding_profile=build_standalone_single_vtep_forwarding_profile(),
                forwarding_adapter=build_standalone_single_vtep_forwarding_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error

    def read_export_status(self):
        result = self.ovn("cat", f"{BASE}/export-status.json")
        return json.loads(result.stdout)

    def read_import_status(self):
        result = self.ovn("cat", f"{BASE}/import-status.json")
        return json.loads(result.stdout)

    def withdraw(self, revision):
        require(self.execute, "lifecycle mutation requires --execute")
        script = (
            "python3 -B - <<'PY'\n"
            "import json, os\n"
            "p='/run/evpn-node-agent/single-vtep/policy.json'\n"
            "d=json.load(open(p)); d['revision']=" + str(revision) + "\n"
            "d['endpoints']=[e for e in d['endpoints'] "
            "if e['endpointID']=='single-vtep-survivor-endpoint']\n"
            "tmp=p+'.next'; open(tmp,'w').write(json.dumps(d, separators=(',', ':'))+'\\n'); "
            "os.chmod(tmp,0o600); os.replace(tmp,p)\n"
            "PY"
        )
        self.ovn("sh", "-ec", script)
        def withdrawn():
            status = self.read_export_status()
            result = status.get("Result") or {}
            observations = status.get("Observations") or []
            return (not status.get("Error") and
                    len(result.get("Applied") or []) == 1 and
                    any(o.get("State") == "ineligible" for o in observations))
        wait_for(withdrawn, "exact local route withdrawal")

    def readd(self, revision, generation):
        require(self.execute, "lifecycle mutation requires --execute")
        script = readd_policy_script(revision, generation)
        old_uuid = self.ovn("cat", f"{BASE}/port.uuid").stdout.strip()
        self.ovn("ovn-nbctl", "lsp-del", "single-vtep-local")
        self.ovn("ovn-nbctl", "lsp-add", "ls-single-vtep", "single-vtep-local")
        self.ovn("ovn-nbctl", "lsp-set-addresses", "single-vtep-local", f"{LOCAL_MAC} {LOCAL_IP}")
        self.ovn("ovn-nbctl", "lsp-set-port-security", "single-vtep-local", f"{LOCAL_MAC} {LOCAL_IP}")
        self.ovn(
            "ovn-nbctl", "set", "Logical_Switch_Port", "single-vtep-local",
            "external_ids:evpn.framework/network-id=single-vtep-ext",
            "external_ids:evpn.framework/endpoint-id=single-vtep-local-endpoint",
            "external_ids:evpn.framework/attachment-id=single-vtep-local-attachment",
            f"external_ids:evpn.framework/attachment-generation={generation}",
        )
        new_uuid = self.ovn("ovn-nbctl", "--bare", "--columns=_uuid", "find",
                            "Logical_Switch_Port", "name=single-vtep-local").stdout.strip()
        require(bool(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", new_uuid))
                and new_uuid != old_uuid, "selected LSP was not recreated")
        self.ovn("sh", "-ec", f"umask 077; printf '%s\\n' '{new_uuid}' > {BASE}/port.uuid")
        chassis_uuid = build_standalone_single_vtep_owned_state_adapter(self).read_ovn_sb_chassis_uuid("speaker")
        wait_for(lambda: recreated_port_binding_ready(self.ovn, "single-vtep-local", chassis_uuid),
                 "recreated endpoint Port_Binding on expected chassis")
        self.ovn("sh", "-ec", script)

        def readded():
            status = self.read_export_status()
            result = status.get("Result") or {}
            applied = result.get("Applied") or []
            return (not status.get("Error") and len(applied) == 2 and
                    any(o.get("State") == "eligible" for o in
                        status.get("Observations") or []))
        wait_for(readded, "exact local route re-add")

    def verify_lifecycle(self):
        require(self.execute, "lifecycle verification requires --execute")
        return execute_common_lifecycle_test(
            profile=build_standalone_single_vtep_lifecycle_profile(),
            adapter=build_standalone_single_vtep_lifecycle_adapter(self),
        )

    def run(self):
        def assert_container_ready(container):
            result = docker_exec(container, "true", check=False)
            require(result.returncode == 0, f"prepared container is unavailable: {container}")

        callbacks = ExecutableCaseCallbacks(
            control_plane_profile=build_standalone_single_vtep_control_plane_profile(),
            control_plane_adapter=build_standalone_single_vtep_control_plane_adapter(self),
            owned_state_profile=build_standalone_single_vtep_owned_state_profile(self),
            owned_state_adapter=build_standalone_single_vtep_owned_state_adapter(self),
            forwarding_profile=build_standalone_single_vtep_forwarding_profile(),
            forwarding_adapter=build_standalone_single_vtep_forwarding_adapter(self),
            lifecycle_profile=build_standalone_single_vtep_lifecycle_profile(),
            lifecycle_adapter=build_standalone_single_vtep_lifecycle_adapter(self),
            cleanup=lambda: {
                "scenario": "standalone-type2",
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED"
                    if self.execute else "BASELINE_READ_ONLY_OBSERVATIONS"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION" if self.execute else "NOT_RUN",
                "finalAcceptance": "INCOMPLETE",
                "remoteAbsence": self.verify_remote_absent(),
            },
            acceptance=lambda: {
                "scenario": "standalone-type2",
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED"
                    if self.execute else "BASELINE_READ_ONLY_OBSERVATIONS"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION" if self.execute else "NOT_RUN",
                "finalAcceptance": "INCOMPLETE",
            },
        )

        try:
            execute_profile_workflow(
                profile_id=PROFILE_STANDALONE_SINGLE_VTEP,
                evidence_dir=self.evidence,
                execute=self.execute,
                run_identity=self.run_identity,
                preflight_containers=(OVN, EXTERNAL),
                assert_container_ready=assert_container_ready,
                execute_status="CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED",
                case_callbacks=callbacks,
            )
        except RuntimeError as error:
            raise LabError(f"shared suite evidence update failed: {error}") from error


def parse_authorization(path, evidence):
    if not path:
        raise LabError("--authorization is required for --execute")
    path = Path(path)
    consumed_path = Path(str(path) + ".consumed")
    if not (path.is_file() and not path.is_symlink()):
        if consumed_path.is_file() and not consumed_path.is_symlink():
            path = consumed_path
        else:
            raise LabError("authorization must be a private regular file")
    require((path.stat().st_mode & 0o777) == 0o600, "authorization must be mode 0600")
    try:
        from infrastructure.context import ExclusiveLease, load_authorization
        from infrastructure.context import ContextError
    except ImportError as error:
        raise LabError(f"shared execution context unavailable: {error}") from error
    try:
        doc = load_authorization(path, consumed=True)
    except ContextError as error:
        raise LabError(str(error)) from error
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--execute", action="store_true",
                        help="allow endpoint withdrawal/re-add after prepared-lab authorization")
    parser.add_argument("--authorization", type=Path)
    args = parser.parse_args()
    evidence = args.evidence.resolve()
    require(evidence.is_dir() and not evidence.is_symlink(),
            "evidence directory must already exist and not be a symlink")
    require(evidence.stat().st_mode & 0o777 == 0o700,
            "evidence directory must be mode 0700")
    lease = None
    run_identity = f"readonly-{int(time.time())}"
    if args.execute:
        doc = parse_authorization(args.authorization, evidence)
        run_identity = doc["runID"]
        from infrastructure.context import ExclusiveLease
        lease = ExclusiveLease(evidence, doc["runID"])
    lab = StandaloneSingleVtep(evidence, execute=args.execute, run_identity=run_identity)
    try:
        lab.run()
    finally:
        if lease is not None:
            lease.close()
    print("Standalone Single-VTEP Type-2 baseline observations complete")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (LabError, json.JSONDecodeError, OSError) as error:
        print(f"Standalone Single-VTEP test failed: {error}", file=sys.stderr)
        sys.exit(1)
