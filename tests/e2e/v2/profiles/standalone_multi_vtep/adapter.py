#!/usr/bin/env python3
"""Standalone Multi-VTEP control-plane, dataplane, lifecycle and recovery verification."""

from dataclasses import replace
from datetime import datetime
import argparse
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import time
import uuid
from typing import Any, Dict, Mapping

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.suite_contracts import PROFILE_STANDALONE_MULTI_VTEP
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
    read_native_recovery_ownership,
    fresh_import_status_ready,
    recreated_port_binding_ready,
    OwnedStateChassisExpectation,
    OwnedStateObservationAdapter,
    OwnedStateProfile,
    OwnedStateUnrelatedWitness,
    RecoveryPrimitiveAdapter,
    RecoveryProfile,
    build_owned_state_observation_adapter,
    deployment_chassis_identities,
    execute_common_attributed_forwarding_test,
    execute_phase_attributed_forwarding,
    phase_forwarding_observations,
    execute_common_lifecycle_test,
    execute_common_owned_state_test,
    execute_common_recovery_test,
    execute_common_control_plane_test,
)
from core.suite_execution import execute_profile_workflow
from evidence.multi_vtep import bind_multi_vtep_geneve_context, replay_standalone_multi_vtep_underlay, validate_multi_vtep_geneve_capture_contexts


from profiles.standalone_multi_vtep.profile import (
    BASE_A,
    BASE_B,
    EXTERNAL,
    EXTERNAL_RD_ASN,
    EXTERNAL_RD_ASSIGNED,
    GENEVE_A_IP,
    GENEVE_B_IP,
    LOCAL_A,
    LOCAL_B,
    MULTI_VTEP_CAPTURE_TARGETS,
    OVN_A,
    OVN_B,
    REMOTE_EXT,
    RT,
    SURVIVOR_A,
    VNI,
    build_standalone_multi_vtep_control_plane_profile,
    build_standalone_multi_vtep_forwarding_profile,
    build_standalone_multi_vtep_lifecycle_profile,
    build_standalone_multi_vtep_owned_state_profile,
    build_standalone_multi_vtep_phase_forwarding_profile,
    build_standalone_multi_vtep_recovery_profile,
    multi_vtep_capture_descriptors,
    multi_vtep_geneve_endpoints,
    multi_vtep_transport_descriptor,
    validate_standalone_multi_vtep_geneve_context,
)
from infrastructure.standalone_runtime import (
    CaptureRuntime, LabError, require, wait_for, parse_gobgp_evpn_rib,
    parse_frr_evpn_rib, parse_ovs_interface_identity, parse_ovs_port_inventory,
    parse_tunnel_counters, parse_gobgp_neighbor_state,
)

# Keep extracted source trees bytecode-clean in offline runs.
sys.dont_write_bytecode = True


def docker_exec(container, *args, check=True, timeout=30):
    command = ["docker", "exec", container, *map(str, args)]
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise LabError(f"command failed: {' '.join(command)}: {error}") from error
    if check and result.returncode != 0:
        raise LabError(f"command failed ({result.returncode}): {' '.join(command)}\n{result.stdout}{result.stderr}")
    return result


def build_standalone_multi_vtep_control_plane_adapter(runtime: "StandaloneMultiVtep") -> ControlPlaneObservationAdapter:
    speaker_to_container = {
        "speaker-a": OVN_A,
        "speaker-b": OVN_B,
    }

    def read_bgp_neighbor(speaker_id: str, expected_peer: str) -> Mapping[str, Any]:
        container = speaker_to_container.get(speaker_id)
        require(container is not None, f"unsupported Standalone Multi-VTEP speaker identity: {speaker_id}")
        return runtime.verify_bgp_session(container, expected_peer)

    def read_gobgp_rib(speaker_id: str, label: str) -> list[Mapping[str, Any]]:
        container = speaker_to_container.get(speaker_id)
        require(container is not None, f"unsupported Standalone Multi-VTEP speaker identity: {speaker_id}")
        return runtime.gobgp_rib(container, label)

    def read_import_status(chassis_id: str) -> Mapping[str, Any]:
        if chassis_id == "speaker-a":
            return runtime.read_import_status_a()
        if chassis_id == "speaker-b":
            return runtime.read_import_status_b()
        raise LabError(f"unsupported Standalone Multi-VTEP chassis identity: {chassis_id}")

    return ControlPlaneObservationAdapter(
        read_bgp_neighbor=read_bgp_neighbor,
        read_gobgp_rib=read_gobgp_rib,
        read_frr_rib=runtime.frr_rib,
        read_import_status=read_import_status,
        persist_observation=runtime.record,
    )


def build_standalone_multi_vtep_owned_state_adapter(runtime: "StandaloneMultiVtep") -> OwnedStateObservationAdapter:
    def runtime_reader(runtime_dir: str, relative_path: str) -> Mapping[str, Any]:
        if runtime_dir == BASE_A:
            return runtime.read_runtime_json("speaker-a", runtime_dir, relative_path)
        if runtime_dir == BASE_B:
            return runtime.read_runtime_json("speaker-b", runtime_dir, relative_path)
        raise LabError(f"unsupported runtime root: {runtime_dir}")

    return build_owned_state_observation_adapter(
        contexts=(
            InfrastructureObservationContext(
                chassis_key="speaker-a",
                execute_command=runtime.ovn_a,
                runtime_config_directory=BASE_A,
            ),
            InfrastructureObservationContext(
                chassis_key="speaker-b",
                execute_command=runtime.ovn_b,
                runtime_config_directory=BASE_B,
                execute_sb_command=runtime.ovn_a,
            ),
        ),
        runtime_json_reader=runtime_reader,
        parse_ovs_interfaces=parse_ovs_interface_identity,
        parse_ovs_ports=parse_ovs_port_inventory,
        parse_tunnel_counters=parse_tunnel_counters,
        persist_observation=runtime.record,
    )


def build_standalone_multi_vtep_forwarding_adapter(runtime: "StandaloneMultiVtep", *, survivor=False) -> ForwardingPrimitiveAdapter:
    capture_runtime = CaptureRuntime(runtime.evidence, execute=True, run_identity=runtime.run_identity)
    receipt_cache: Mapping[str, Any] | None = None

    def resolve_query(chassis_key: str):
        if chassis_key == "speaker-a":
            return runtime.ovn_a
        if chassis_key == "speaker-b":
            return runtime.ovn_b
        raise LabError(f"unsupported Standalone Multi-VTEP chassis identity: {chassis_key}")

    def resolve_capture_namespace_identity(vantage_id: str) -> Mapping[str, Any]:
        nonlocal receipt_cache
        capture_runtime.verify_capture_prereqs()
        if receipt_cache is None:
            receipt_cache = runtime.load_ownership_receipt()
        target = MULTI_VTEP_CAPTURE_TARGETS.get(vantage_id)
        require(target is not None, f"unsupported capture vantage: {vantage_id}")
        return capture_runtime.resolve_capture_target(receipt_cache, target[0])

    def start_bounded_packet_capture(
        label: str,
        vantage_id: str,
        target: Mapping[str, Any],
        capture_filter: str,
    ) -> Mapping[str, Any]:
        pcap_path = runtime.evidence / f"{label}-{vantage_id}.pcap"
        expected = MULTI_VTEP_CAPTURE_TARGETS.get(vantage_id)
        require(expected is not None and target.get("container") == expected[0]
                and capture_filter == expected[2], f"capture target mismatch: {vantage_id}")
        capture = capture_runtime.start_vm_capture(target, vantage_id, label, pcap_path, capture_filter,
                                                   capture_interface=expected[1])
        return {
            "vantageID": vantage_id,
            "captureLabel": label,
            "capture": capture,
            "pcapPath": str(pcap_path),
        }

    def wait_capture_readiness(handle: Mapping[str, Any]) -> None:
        capture_runtime.wait_capture_ready(handle["capture"], timeout=30)

    def assert_capture_running(handle: Mapping[str, Any], reason: str) -> None:
        capture_runtime.assert_capture_active(handle["capture"], reason)

    def verify_capture_namespace_identity(_vantage_id: str, target: Mapping[str, Any]) -> None:
        capture_runtime.verify_capture_target_identity(target)

    def generate_workload_traffic(path: ForwardingPathDescriptor, *, learning=False) -> Mapping[str, Any]:
        namespace = {
            "multi-vtep-local-endpoint-a": "multi-vtep-local-a",
            "multi-vtep-local-endpoint-b": "multi-vtep-local-b",
            "multi-vtep-external-endpoint": "multi-vtep-external",
        }.get(path.source_endpoint)
        require(namespace is not None, f"unsupported forwarding endpoint: {path.source_endpoint}")
        if path.source_endpoint == "multi-vtep-external-endpoint":
            runtime.external(
                "ip", "neigh", "replace",
                path.source_workload_ip, "lladdr", path.source_workload_mac,
                "dev", "br1000", "nud", "permanent",
            )
            source_container = EXTERNAL
        else:
            source_container = {
                "speaker-a": OVN_A,
                "speaker-b": OVN_B,
            }.get(path.source_chassis)
            if source_container is None:
                raise LabError(
                    f"unsupported Standalone Multi-VTEP forwarding source: {path.path_id}:{path.source_chassis}/{path.source_endpoint}"
                )
        if learning:
            result = docker_exec(source_container, "ip", "netns", "exec", namespace,
                                 "ping", "-n", "-c", "2", "-W", "3", path.destination_workload_ip,
                                 check=False, timeout=30)
            return {"pathID": path.path_id, "returncode": result.returncode}
        return runtime.ping(source_container, namespace, path.destination_workload_ip)

    def verify_workload_connectivity(path: ForwardingPathDescriptor, connectivity: Mapping[str, Any]) -> None:
        require(isinstance(connectivity, Mapping), f"workload connectivity result is malformed for {path.path_id}")

    def stop_packet_capture(handles: list[Any]) -> Mapping[str, Any]:
        captures = [handle["capture"] for handle in handles if isinstance(handle, Mapping) and "capture" in handle]
        capture_runtime.stop_capture_processes(captures)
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
        # Keep runtime observation at the existing capture-read boundary.
        context = runtime.read_geneve_path_context(survivor=survivor)
        path = Path(handle["pcapPath"])
        decoded = replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context, survivor=survivor)
        return bind_multi_vtep_geneve_context(
            decoded, run_identity=runtime.run_identity,
            phase=CONTROL_PLANE_PHASE_WITHDRAWN if survivor else CONTROL_PLANE_PHASE_ACTIVE,
            label=handle.get("captureLabel"), vantage_id=handle.get("vantageID"),
            pcap_path=str(path.absolute()))

    def read_native_tunnel_identity(chassis_key: str, encapsulation: str) -> Mapping[str, Any]:
        query = resolve_query(chassis_key)
        interfaces = parse_ovs_interface_identity(
            query(
                "ovs-vsctl",
                "--format=json",
                "--columns=_uuid,name,type,ofport,options,error",
                "list",
                "Interface",
            ).stdout
        )
        ports = parse_ovs_port_inventory(
            query(
                "ovs-vsctl",
                "--format=json",
                "--columns=name,interfaces,external_ids",
                "list",
                "Port",
            ).stdout
        )
        if encapsulation == "vxlan":
            tunnel = runtime._pick_tunnel(  # noqa: SLF001
                [iface for iface in interfaces.values() if iface.get("type") == "vxlan"],
                "vxlan",
            )
        elif encapsulation == "geneve":
            local_ip, remote_ip = multi_vtep_geneve_endpoints(chassis_key)
            candidates = [iface for iface in interfaces.values() if iface.get("type") == "geneve"
                          and (iface.get("options") or {}).get("local_ip") == local_ip
                          and (iface.get("options") or {}).get("remote_ip") == remote_ip]
            require(len(candidates) == 1, f"missing or ambiguous native Geneve peer tunnel for {chassis_key}")
            tunnel = candidates[0]
            require(type(tunnel.get("ofport")) is int and tunnel["ofport"] > 0
                    and tunnel.get("error") == "" and tunnel["options"].get("key") == "flow",
                    f"native Geneve peer tunnel is not ready for {chassis_key}")
        else:
            raise LabError(f"unsupported encapsulation: {encapsulation}")
        interface_uuid = tunnel.get("uuid")
        require(isinstance(interface_uuid, str) and interface_uuid, "native tunnel interface UUID is malformed")
        candidates = [port for port in ports if interface_uuid in (port.get("interfaces") or [])]
        require(candidates, "native tunnel OVS Port identity is missing")
        require(len(candidates) == 1, "native tunnel OVS Port identity is ambiguous")
        port_name = candidates[0].get("name")
        require(isinstance(port_name, str) and port_name, "native tunnel port name is malformed")
        bridge = query("ovs-vsctl", "port-to-br", port_name).stdout.strip()
        require(bridge == "br-int", f"native tunnel port {port_name} is not attached to br-int")
        return {
            "name": tunnel.get("name"),
            "uuid": interface_uuid,
            "type": tunnel.get("type"),
            "ofport": tunnel.get("ofport"),
            "options": dict(tunnel.get("options") or {}),
            "error": tunnel.get("error"),
            "portName": port_name,
            "bridge": bridge,
            "sourceChassis": chassis_key,
        }

    def read_tunnel_counters(chassis_key: str) -> Mapping[str, Any]:
        query = resolve_query(chassis_key)
        return parse_tunnel_counters(query("ovs-ofctl", "dump-ports", "br-int").stdout)

    return ForwardingPrimitiveAdapter(
        read_native_tunnel_identity=read_native_tunnel_identity,
        read_tunnel_counters=read_tunnel_counters,
        resolve_capture_namespace_identity=resolve_capture_namespace_identity,
        start_bounded_packet_capture=start_bounded_packet_capture,
        wait_capture_readiness=wait_capture_readiness,
        assert_capture_running=assert_capture_running,
        verify_capture_namespace_identity=verify_capture_namespace_identity,
        generate_workload_traffic=generate_workload_traffic,
        prime_workload_learning=lambda path: generate_workload_traffic(path, learning=True),
        verify_workload_connectivity=verify_workload_connectivity,
        stop_packet_capture=stop_packet_capture,
        read_captured_packet_data=read_captured_packet_data,
        persist_observation=runtime.record,
    )


def build_standalone_multi_vtep_lifecycle_adapter(runtime: "StandaloneMultiVtep") -> LifecyclePrimitiveAdapter:
    def _read_policy_a() -> Mapping[str, Any]:
        payload = json.loads(runtime.ovn_a("cat", f"{BASE_A}/policy.json").stdout)
        require(isinstance(payload, dict), "speaker-a policy observation is malformed")
        return payload

    def read_policy_revision() -> int:
        policy = _read_policy_a()
        revision = int(policy.get("revision") or 0)
        require(revision > 0, "speaker-a policy revision observation is malformed")
        return revision

    def read_attachment_generation() -> int:
        raw = runtime.ovn_a(
            "ovn-nbctl",
            "get",
            "Logical_Switch_Port",
            "multi-vtep-local-a",
            "external_ids:evpn.framework/attachment-generation",
        ).stdout.strip().strip('"')
        generation = int(raw)
        require(generation > 0, "speaker-a attachment generation observation is malformed")
        return generation

    def read_endpoint_identity() -> Mapping[str, Any]:
        policy = _read_policy_a()
        endpoints = policy.get("endpoints") or []
        require(isinstance(endpoints, list), "speaker-a endpoint list observation is malformed")
        selected = [
            item for item in endpoints
            if isinstance(item, dict) and item.get("endpointID") == "multi-vtep-local-endpoint-a"
        ]
        require(len(selected) == 1, "selected Standalone Multi-VTEP endpoint identity is missing from policy")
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
        return (read_export_route_receipts(runtime.read_export_status_a(), speaker_id="speaker-a")
                + read_export_route_receipts(runtime.read_export_status_b(), speaker_id="speaker-b"))

    def read_ownership_receipts() -> list[Mapping[str, Any]]:
        journal = json.loads(runtime.ovn_a("cat", f"{BASE_A}/export-receipts/journal.json").stdout)
        return read_native_ownership_receipts(journal)

    def read_control_plane(phase: str) -> Mapping[str, Any]:
        payload = execute_common_control_plane_test(
            label=f"lifecycle-{phase}",
            phase=phase,
            profile=build_standalone_multi_vtep_control_plane_profile(),
            adapter=build_standalone_multi_vtep_control_plane_adapter(runtime),
        )
        route_absence: Dict[str, Any] = {}
        if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
            gobgp_a = runtime.gobgp_rib(OVN_A, "lifecycle-withdrawn-a")
            gobgp_b = runtime.gobgp_rib(OVN_B, "lifecycle-withdrawn-b")
            frr = runtime.frr_rib("lifecycle-withdrawn-frr")
            route_absence["local-a-endpoint"] = (
                not any(route.get("mac") == LOCAL_A["mac"] and route.get("ip") == LOCAL_A["ip"] for route in gobgp_a)
                and not any(route.get("mac") == LOCAL_A["mac"] and route.get("ip") == LOCAL_A["ip"] for route in gobgp_b)
                and not any(route.get("mac") == LOCAL_A["mac"] and route.get("ip") == LOCAL_A["ip"] for route in frr)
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
            profile=build_standalone_multi_vtep_owned_state_profile(runtime),
            adapter=build_standalone_multi_vtep_owned_state_adapter(runtime),
        )

    def read_forwarding(phase: str) -> Mapping[str, Any]:
        withdrawn = phase == CONTROL_PLANE_PHASE_WITHDRAWN
        context = runtime.read_geneve_path_context(survivor=withdrawn)
        required = build_standalone_multi_vtep_lifecycle_profile().required_forwarding_paths_by_phase[phase]
        profile = build_standalone_multi_vtep_phase_forwarding_profile(context, phase=phase, required_paths=required)
        return phase_forwarding_observations(execute_phase_attributed_forwarding(
            label=f"lifecycle-{phase}", phase=phase, forwarding_profile=profile,
            forwarding_adapter=build_standalone_multi_vtep_forwarding_adapter(runtime, survivor=withdrawn), required_paths=required))

    def read_unrelated_witnesses() -> Mapping[str, Any]:
        policy_b = json.loads(runtime.ovn_b("cat", f"{BASE_B}/policy.json").stdout)
        endpoints_b = policy_b.get("endpoints") or []
        require(isinstance(endpoints_b, list), "speaker-b policy endpoint witness observation is malformed")
        endpoint_ids = sorted(
            item.get("endpointID")
            for item in endpoints_b
            if isinstance(item, dict)
        )
        runtime_b = runtime.read_runtime_json("speaker-b", BASE_B, "runtime.json")
        return {
            "speakerBEndpointIDs": endpoint_ids,
            "speakerBLocalChassis": runtime_b.get("localChassis"),
            "speakerBNetworkID": read_native_runtime_network(
                runtime_b, runtime.read_runtime_json("speaker-b", BASE_B, "export.json"),
                policy_b, runtime.read_export_status_b(), base=BASE_B),
        }

    def remove_selected_endpoint(revision: int) -> None:
        runtime.withdraw_a_selected_endpoint(revision)

    def recreate_selected_endpoint(revision: int, generation: int) -> Mapping[str, Any]:
        runtime.readd_a_selected_endpoint(revision, generation)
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


def fresh_export_status_ready(status, previous, launch_time, expected_paths):
    """Require a newly published, healthy export result with preserved ownership."""
    try:
        stamp = datetime.fromisoformat(status["Time"].replace("Z", "+00:00"))
        old = datetime.fromisoformat(previous["Time"].replace("Z", "+00:00"))
        result = status["Result"]
        receipts = read_export_route_receipts(status, speaker_id="speaker-a")
        return (stamp > old and stamp.timestamp() >= launch_time
                and status.get("Error") == ""
                and result.get("RecoveryState") == "RUNNING"
                and result.get("OwnershipUnverified") is False
                and result.get("DryRun") is False
                and bool(expected_paths)
                and {r["pathUUID"] for r in receipts} == set(expected_paths))
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError, OverflowError):
        return False


# Execute the actual Unix socket API in the OVN container, rather than relying
# on a guest-only helper binary or the kernel version. The pinned OVN image
# already includes Python 3; no image, capability or security-policy change.
_CONTAINER_PEERPIDFD_PROBE = """\
import json, os, socket, struct
if os.uname().machine != "x86_64":
    raise RuntimeError("unsupported architecture for SO_PEERPIDFD capability probe")
option = getattr(socket, "SO_PEERPIDFD", 77)
if option != 77:
    raise RuntimeError("unexpected SO_PEERPIDFD constant")
left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
with left, right:
    fd = struct.unpack("i", left.getsockopt(socket.SOL_SOCKET, option, 4))[0]
    try:
        descriptor = os.readlink(f"/proc/self/fd/{fd}")
        if descriptor != "anon_inode:[pidfd]":
            raise RuntimeError(f"unexpected SO_PEERPIDFD descriptor: {descriptor}")
        print(json.dumps({"operation": "getsockopt(SOL_SOCKET, SO_PEERPIDFD)",
                          "socket": "AF_UNIX/SOCK_STREAM", "level": socket.SOL_SOCKET,
                          "option": option, "peerPidFD": fd, "descriptor": descriptor}))
    finally:
        os.close(fd)
"""


def read_container_peerpidfd_probe(runtime: "StandaloneMultiVtep", *, phase: str) -> Mapping[str, Any]:
    require(phase in {"before", "after"}, "invalid recovery capability probe phase")
    record = {"phase": phase, "runIdentity": runtime.run_identity, "container": OVN_A}
    try:
        probe = runtime.ovn_a("/usr/bin/python3", "-I", "-c", _CONTAINER_PEERPIDFD_PROBE,
                              check=False, timeout=30)
    except (LabError, RuntimeError, subprocess.SubprocessError) as error:
        record.update(returncode=None, error=str(error)[:4096])
        runtime.record(f"recovery-peerpidfd-{phase}.json", record)
        raise
    record.update(returncode=probe.returncode, stdout=probe.stdout[:4096], stderr=probe.stderr[:4096])
    runtime.record(f"recovery-peerpidfd-{phase}.json", record)
    require(probe.returncode == 0,
            f"SO_PEERPIDFD container probe failed {phase} restart ({probe.returncode}): {probe.stderr[:4096]}")
    try:
        payload = json.loads(probe.stdout)
    except (ValueError, TypeError) as error:
        raise LabError(f"malformed SO_PEERPIDFD container probe output {phase} restart") from error
    require(isinstance(payload, dict) and set(payload) == {
        "operation", "socket", "level", "option", "peerPidFD", "descriptor"
    } and payload["operation"] == "getsockopt(SOL_SOCKET, SO_PEERPIDFD)"
       and payload["socket"] == "AF_UNIX/SOCK_STREAM"
       and type(payload["level"]) is int and payload["level"] == 1
       and type(payload["option"]) is int and payload["option"] == 77
       and type(payload["peerPidFD"]) is int and payload["peerPidFD"] >= 0
       and payload["descriptor"] == "anon_inode:[pidfd]",
       f"invalid SO_PEERPIDFD container probe result {phase} restart")
    return payload


def build_standalone_multi_vtep_recovery_adapter(runtime: "StandaloneMultiVtep") -> RecoveryPrimitiveAdapter:
    restart_evidence = {}

    def process_identity(pid: str) -> Mapping[str, Any]:
        require(pid.isdigit() and int(pid) > 1, "invalid Standalone Multi-VTEP node-agent A PID")
        stat = runtime.ovn_a("cat", f"/proc/{pid}/stat").stdout.strip()
        prefix, sep, suffix = stat.rpartition(") ")
        fields = suffix.split()
        require(sep and prefix.startswith(f"{pid} (") and len(fields) >= 20,
                "malformed Standalone Multi-VTEP node-agent A process stat")
        start = fields[19]
        require(start.isdigit() and fields[0] not in {"Z", "X", "x"}, "invalid Standalone Multi-VTEP node-agent A process state")
        executable = runtime.ovn_a("readlink", f"/proc/{pid}/exe").stdout.strip()
        require(executable == build_standalone_multi_vtep_recovery_profile().expected_process_binary,
                "invalid Standalone Multi-VTEP node-agent A executable identity")
        return {"pid": pid, "startTime": start, "executable": executable}

    def read_process_identity() -> Mapping[str, Any]:
        return process_identity(runtime.ovn_a("cat", f"{BASE_A}/agent.pid").stdout.strip())

    def read_runtime_attestation() -> Mapping[str, Any]:
        process = read_process_identity()
        runtime_json = runtime.read_runtime_json("speaker-a", BASE_A, "runtime.json")
        probe = read_container_peerpidfd_probe(runtime, phase="after" if "launch_time" in restart_evidence else "before")
        require(read_process_identity() == process, "node-agent identity changed during SO_PEERPIDFD probe")
        return {
            "peerPIDFDReady": True,
            "peerPIDFDProbe": dict(probe),
            "processPID": process.get("pid"),
            "processStartTime": process.get("startTime"),
            "binaryPath": process.get("executable"),
            "runtimeLocalChassis": runtime_json.get("localChassis"),
            "runtimeNetworkID": read_native_runtime_network(
                runtime_json, runtime.read_runtime_json("speaker-a", BASE_A, "export.json"),
                runtime.read_runtime_json("speaker-a", BASE_A, "policy.json"),
                runtime.read_export_status_a(), base=BASE_A),
            "runtimeNodeUID": runtime_json.get("nodeUID"),
            "runtimeInstallationUID": runtime_json.get("installationUID"),
        }

    def read_speaker_state() -> Mapping[str, Any]:
        session = runtime.verify_bgp_session(OVN_A, "198.18.10.4")
        return {
            "peer": session.get("peer"),
            "sessionReady": str(session.get("sessionState", "")).strip().upper() in {"6", "SESSION_STATE_ESTABLISHED"},
            "evpnFamilyReady": bool(session.get("evpnFamilyReady")),
        }

    def read_ownership_state() -> Mapping[str, Any]:
        journal = json.loads(runtime.ovn_a("cat", f"{BASE_A}/export-receipts/journal.json").stdout)
        return read_native_recovery_ownership(journal, allowed_macs={LOCAL_A["mac"], SURVIVOR_A["mac"]})

    def read_import_state() -> Mapping[str, Any]:
        if "launch_time" not in restart_evidence:
            status = runtime.read_import_status_a()
            runtime.record("recovery-import-before.json", {
                "runIdentity": runtime.run_identity, "phase": "before",
                "status": status, "process": dict(read_process_identity()),
            })
            restart_evidence["import_before"] = status
            return status
        require("import_before" in restart_evidence, "missing pre-restart importer observation")
        result: Dict[str, Any] = {}

        def observe() -> bool:
            process = read_process_identity()
            status = runtime.read_import_status_a()
            runtime.record("recovery-import-after.json", {
                "runIdentity": runtime.run_identity, "phase": "after",
                "status": status, "process": dict(process),
                "launchTime": restart_evidence["launch_time"],
            })
            if not fresh_import_status_ready(status, restart_evidence["import_before"],
                                             restart_evidence["launch_time"]):
                return False
            require(read_process_identity() == process, "node-agent changed during import observation")
            result.update(status)
            return True

        # Poll only for a new healthy observation, never for a match to the
        # previous semantic state. Compare the first qualifying status outside
        # the readiness loop, and retain the final raw status even on timeout.
        wait_for(observe, "fresh healthy importer status after restart")
        return result

    def read_control_plane(_phase: str) -> Mapping[str, Any]:
        return execute_common_control_plane_test(
            label="recovery-active",
            phase=CONTROL_PLANE_PHASE_ACTIVE,
            profile=build_standalone_multi_vtep_control_plane_profile(),
            adapter=build_standalone_multi_vtep_control_plane_adapter(runtime),
        )

    def read_forwarding() -> Mapping[str, Any]:
        base = build_standalone_multi_vtep_forwarding_profile(runtime.read_geneve_path_context())
        required = build_standalone_multi_vtep_recovery_profile().required_forwarding_paths
        return phase_forwarding_observations(execute_phase_attributed_forwarding(
            label="recovery-active", phase=CONTROL_PLANE_PHASE_ACTIVE,
            forwarding_profile=replace(base, paths=tuple(path for path in base.paths if path.path_id in required)),
            forwarding_adapter=build_standalone_multi_vtep_forwarding_adapter(runtime), required_paths=required))

    def read_sibling_witnesses() -> Mapping[str, Any]:
        pid_b = runtime.ovn_b("cat", f"{BASE_B}/agent.pid").stdout.strip()
        require(pid_b.isdigit(), "invalid Standalone Multi-VTEP node-agent B PID")
        alive = runtime.ovn_b("sh", "-ec", f"kill -0 {pid_b}", check=False).returncode == 0
        return {
            "siblingPid": pid_b,
            "siblingRunning": alive,
            "siblingImportStatus": runtime.read_import_status_b(),
        }

    def read_unrelated_witnesses() -> Mapping[str, Any]:
        policy_a = json.loads(runtime.ovn_a("cat", f"{BASE_A}/policy.json").stdout)
        policy_b = json.loads(runtime.ovn_b("cat", f"{BASE_B}/policy.json").stdout)
        return {"policyARevision": policy_a.get("revision"), "policyBRevision": policy_b.get("revision")}

    def restart_node_agent() -> None:
        old_pid = read_process_identity()["pid"]
        runtime.ovn_a("kill", "-TERM", old_pid)
        for _ in range(60):
            exists = runtime.ovn_a("sh", "-ec", f"kill -0 {old_pid}", check=False).returncode == 0
            if not exists:
                break
            time.sleep(1)
        else:
            raise LabError("old Standalone Multi-VTEP node-agent did not exit; replacement prohibited")
        previous_status = runtime.read_export_status_a()
        ownership = read_ownership_state()
        require(ownership.get("foreignOwnershipAdopted") is False and not ownership.get("pending")
                and ownership.get("pathUUIDs"), "invalid ownership before replacement")
        restart_evidence.update(previous=previous_status, paths=ownership["pathUUIDs"],
                                launch_time=float(runtime.ovn_a("date", "+%s.%N").stdout.strip()))
        runtime.ovn_a("sh", "-ec", f"""
          /usr/local/bin/evpn_node_agent \
            --mode=real-ovn-ovs --network-backend=linux-veth \
            --ovn-nb-endpoint=unix:/var/run/ovn/ovnnb_db.sock \
            --ovn-sb-endpoint=unix:/var/run/ovn/ovnsb_db.sock \
            --ovsdb-endpoint=unix:/var/run/openvswitch/db.sock \
            --standalone-evpn-export-config={BASE_A}/runtime.json \
            --evpn-export-status={BASE_A}/export-status.json \
            --evpn-export-interval=1s --evpn-export-timeout=3s \
            --evpn-remote-config={BASE_A}/import.json \
            --evpn-remote-status={BASE_A}/import-status.json \
            --evpn-remote-interval=1s --evpn-remote-timeout=3s \
            >{BASE_A}/agent.log 2>&1 &
          echo $! >{BASE_A}/agent.pid
        """)

    def wait_for_process_replacement(previous: Mapping[str, Any]) -> Mapping[str, Any]:
        old_pid = str(previous.get("pid", ""))
        old_start = str(previous.get("startTime", ""))
        result: Dict[str, Any] = {}

        def replaced() -> bool:
            pid = runtime.ovn_a("cat", f"{BASE_A}/agent.pid").stdout.strip()
            if not pid.isdigit():
                return False
            if pid == old_pid:
                return False
            try:
                identity = process_identity(pid)
            except (LabError, RuntimeError, subprocess.CalledProcessError):
                return False
            if identity["startTime"] == old_start:
                return False
            if not restart_evidence:
                return False
            status = runtime.read_export_status_a()
            if not fresh_export_status_ready(status, restart_evidence["previous"],
                                             restart_evidence["launch_time"], restart_evidence["paths"]):
                return False
            if process_identity(pid) != identity:
                return False
            result.update(identity, exportStatusAfter=status,
                          exportStatusBefore=restart_evidence["previous"],
                          exportLaunchTime=restart_evidence["launch_time"])
            return True

        wait_for(replaced, "Standalone Multi-VTEP node-agent A replacement")
        return result

    return RecoveryPrimitiveAdapter(
        read_process_identity=read_process_identity,
        read_runtime_attestation=read_runtime_attestation,
        read_speaker_state=read_speaker_state,
        read_ownership_state=read_ownership_state,
        read_import_state=read_import_state,
        read_control_plane=read_control_plane,
        read_forwarding=read_forwarding,
        read_sibling_witnesses=read_sibling_witnesses,
        read_unrelated_witnesses=read_unrelated_witnesses,
        restart_node_agent=restart_node_agent,
        wait_for_process_replacement=wait_for_process_replacement,
        persist_observation=runtime.record,
    )


class StandaloneMultiVtep:
    def __init__(self, evidence: Path, execute: bool, run_identity: str | None = None):
        self.evidence = evidence
        self.execute = execute
        self.run_identity = run_identity or f"readonly-{int(time.time())}"

    def record(self, name, value):
        self.evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.evidence / name
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
        path.chmod(0o600)

    def read_runtime_json(self, chassis_key: str, base: str, relative_path: str) -> Mapping[str, Any]:
        query = self.ovn_a if chassis_key == "speaker-a" else self.ovn_b
        payload = json.loads(query("cat", f"{base}/{relative_path}").stdout)
        require(isinstance(payload, dict), f"{base}/{relative_path} observation is malformed")
        return payload

    def runtime_local_chassis(self, base: str, chassis_key: str) -> str:
        runtime = self.read_runtime_json(chassis_key, base, "runtime.json")
        value = runtime.get("localChassis")
        require(isinstance(value, str) and value, f"{base}/runtime.json localChassis is missing")
        return value

    def ovn_a(self, *args, **kwargs):
        return docker_exec(OVN_A, *args, **kwargs)

    def ovn_b(self, *args, **kwargs):
        return docker_exec(OVN_B, *args, **kwargs)

    def external(self, *args, **kwargs):
        return docker_exec(EXTERNAL, *args, **kwargs)

    def gobgp_rib(self, container, label):
        raw = docker_exec(container, "/opt/evpn-e2e/bin/gobgp", "--target", "unix:///run/gobgp/gobgp.sock",
                          "global", "rib", "-a", "evpn", "-j").stdout
        (self.evidence / f"{label}-{container}-gobgp-rib.json").write_text(raw)
        return parse_gobgp_evpn_rib(raw)

    def frr_rib(self, label):
        raw = self.external("vtysh", "-c", "show bgp l2vpn evpn route json").stdout
        (self.evidence / f"{label}-external-frr-rib.json").write_text(raw)
        return parse_frr_evpn_rib(raw)

    def verify_bgp_session(self, container, peer):
        raw = docker_exec(container, "/opt/evpn-e2e/bin/gobgp", "--target", "unix:///run/gobgp/gobgp.sock",
                          "neighbor", peer, "-j").stdout
        return parse_gobgp_neighbor_state(raw, peer)

    def verify_control_plane(self, label, require_external_route=True):
        phase = CONTROL_PLANE_PHASE_ACTIVE if require_external_route else CONTROL_PLANE_PHASE_BASELINE
        try:
            return execute_common_control_plane_test(
                label=label,
                phase=phase,
                profile=build_standalone_multi_vtep_control_plane_profile(),
                adapter=build_standalone_multi_vtep_control_plane_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error

    def load_ownership_receipt(self):
        path = self.evidence / "standalone-multi-vtep-ownership.json"
        require(path.is_file() and not path.is_symlink(),
                "missing exact Standalone Multi-VTEP ownership receipt")
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            raise LabError(f"invalid Standalone Multi-VTEP ownership receipt: {error}") from error
        require(isinstance(doc, dict), "Standalone Multi-VTEP ownership receipt is malformed")
        containers = doc.get("containers")
        require(isinstance(containers, dict), "Standalone Multi-VTEP ownership receipt containers are missing")
        run_id = doc.get("runID")
        require(isinstance(run_id, str) and run_id,
                "Standalone Multi-VTEP ownership receipt run identity is missing")
        if self.execute:
            lease_path = self.evidence / f"{run_id}.lease"
            require(lease_path.is_file() and not lease_path.is_symlink(),
                    "Standalone Multi-VTEP ownership lease for current run is missing")
            require(lease_path.read_text().strip() == run_id,
                    "Standalone Multi-VTEP ownership lease identity differs from ownership receipt")
        return doc

    @staticmethod
    def _single_uuid_from_sb_find(raw: str, *, label: str) -> str:
        rows = [line.strip().strip('"') for line in raw.splitlines() if line.strip()]
        require(len(rows) == 1, f"malformed SBDB {label} observation")
        try:
            return str(uuid.UUID(rows[0]))
        except ValueError as error:
            raise LabError(f"invalid SBDB UUID for {label}: {rows[0]}") from error

    def read_geneve_path_context(self, *, survivor=False) -> Mapping[str, Mapping[str, Any]]:
        """Collect directional SBDB observations while Standalone Multi-VTEP is running."""
        local_a_port = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
        local_b_port = "multi-vtep-local-b"
        pb_a_uuid = self._single_uuid_from_sb_find(
            self.ovn_a(
                "ovn-sbctl",
                "--bare",
                "--columns=_uuid",
                "find",
                "Port_Binding",
                f"logical_port={local_a_port}",
                "up=true",
            ).stdout,
            label=f"Port_Binding _uuid {local_a_port}",
        )
        pb_b_uuid = self._single_uuid_from_sb_find(
            self.ovn_a(
                "ovn-sbctl",
                "--bare",
                "--columns=_uuid",
                "find",
                "Port_Binding",
                f"logical_port={local_b_port}",
                "up=true",
            ).stdout,
            label=f"Port_Binding _uuid {local_b_port}",
        )
        datapath_a = self._single_uuid_from_sb_find(
            self.ovn_a(
                "ovn-sbctl",
                "--bare",
                "--columns=datapath",
                "find",
                "Port_Binding",
                f"logical_port={local_a_port}",
                "up=true",
            ).stdout,
            label=f"Port_Binding datapath {local_a_port}",
        )
        datapath_b = self._single_uuid_from_sb_find(
            self.ovn_a(
                "ovn-sbctl",
                "--bare",
                "--columns=datapath",
                "find",
                "Port_Binding",
                f"logical_port={local_b_port}",
                "up=true",
            ).stdout,
            label=f"Port_Binding datapath {local_b_port}",
        )
        require(datapath_a == datapath_b, "Standalone Multi-VTEP local endpoints map to different SBDB datapaths")
        tunnel_key_raw = self.ovn_a(
            "ovn-sbctl",
            "--if-exists",
            "get",
            "Datapath_Binding",
            datapath_a,
            "tunnel_key",
        ).stdout.strip().strip('"')
        require(tunnel_key_raw.isdigit(), "Datapath_Binding tunnel_key observation is malformed")
        tunnel_key = int(tunnel_key_raw)
        require(tunnel_key > 0, "Datapath_Binding tunnel_key is invalid")
        return validate_standalone_multi_vtep_geneve_context({
            "a-to-b-geneve": {
                "tunnelKey": tunnel_key,
                "datapathUUID": datapath_a,
                "sourceLogicalPort": local_a_port,
                "destinationLogicalPort": local_b_port,
                "sourcePortBindingUUID": pb_a_uuid,
                "destinationPortBindingUUID": pb_b_uuid,
            },
            "b-to-a-geneve": {
                "tunnelKey": tunnel_key,
                "datapathUUID": datapath_a,
                "sourceLogicalPort": local_b_port,
                "destinationLogicalPort": local_a_port,
                "sourcePortBindingUUID": pb_b_uuid,
                "destinationPortBindingUUID": pb_a_uuid,
            },
        }, survivor=survivor)

    @staticmethod
    def _pick_tunnel(candidates, tunnel_type):
        require(candidates, f"missing Standalone Multi-VTEP native {tunnel_type} tunnel identity")
        for iface in candidates:
            if (
                isinstance(iface.get("ofport"), int)
                and iface["ofport"] > 0
                and iface.get("error", "") == ""
                and str((iface.get("options") or {}).get("remote_ip", "")).lower() == "flow"
            ):
                return iface
        for iface in candidates:
            if isinstance(iface.get("ofport"), int) and iface["ofport"] > 0 and iface.get("error", "") == "":
                return iface
        raise LabError(f"no usable Standalone Multi-VTEP native {tunnel_type} tunnel identity")

    def observe_tunnel_state(self):
        observations = {}
        for chassis, query in (("speaker-a", self.ovn_a), ("speaker-b", self.ovn_b)):
            interfaces = parse_ovs_interface_identity(
                query(
                    "ovs-vsctl", "--format=json",
                    "--columns=_uuid,name,type,ofport,options,error",
                    "list", "Interface",
                ).stdout
            )
            vxlan = self._pick_tunnel(
                [iface for iface in interfaces.values() if iface.get("type") == "vxlan"],
                "vxlan",
            )
            geneve = self._pick_tunnel(
                [iface for iface in interfaces.values() if iface.get("type") == "geneve"],
                "geneve",
            )
            counters = parse_tunnel_counters(query("ovs-ofctl", "dump-ports", "br-int").stdout)
            observations[chassis] = {
                "tunnels": {
                    "vxlan": {
                        "name": vxlan.get("name"),
                        "ofport": vxlan.get("ofport"),
                        "options": vxlan.get("options"),
                    },
                    "geneve": {
                        "name": geneve.get("name"),
                        "ofport": geneve.get("ofport"),
                        "options": geneve.get("options"),
                    },
                },
                "counters": counters,
            }
        return observations

    def verify_owned_state(self, label):
        try:
            return execute_common_owned_state_test(
                label=label,
                phase=CONTROL_PLANE_PHASE_ACTIVE,
                profile=build_standalone_multi_vtep_owned_state_profile(self),
                adapter=build_standalone_multi_vtep_owned_state_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error

    def ping(self, container, namespace, destination, source_if=None):
        command = ["ip", "netns", "exec", namespace, "ping", "-n", "-c", "2", "-W", "3"]
        if source_if:
            command += ["-I", source_if]
        command.append(destination)
        attempts = 10
        result = None
        for attempt in range(1, attempts + 1):
            result = docker_exec(container, *command, check=False, timeout=30)
            if result.returncode == 0:
                break
            if attempt < attempts:
                time.sleep(1)
        require(result is not None and result.returncode == 0,
                f"ping failed from {container}/{namespace} to {destination}: "
                f"returncode={result.returncode if result is not None else None}, "
                f"stdout={result.stdout if result is not None else None!r}, "
                f"stderr={result.stderr if result is not None else None!r}")
        return {"container": container, "namespace": namespace, "destination": destination}

    def verify_dataplane(self, label, active_control_plane=None):
        require(self.execute, "Standalone Multi-VTEP attributed forwarding requires --execute")
        try:
            return execute_common_attributed_forwarding_test(
                label=label,
                control_plane_profile=build_standalone_multi_vtep_control_plane_profile(),
                control_plane_adapter=build_standalone_multi_vtep_control_plane_adapter(self),
                owned_state_profile=build_standalone_multi_vtep_owned_state_profile(self),
                owned_state_adapter=build_standalone_multi_vtep_owned_state_adapter(self),
                forwarding_profile=build_standalone_multi_vtep_forwarding_profile(self.read_geneve_path_context()),
                forwarding_adapter=build_standalone_multi_vtep_forwarding_adapter(self),
            )
        except RuntimeError as error:
            raise LabError(str(error)) from error

    def read_export_status_a(self):
        return json.loads(self.ovn_a("cat", f"{BASE_A}/export-status.json").stdout)

    def read_export_status_b(self):
        return json.loads(self.ovn_b("cat", f"{BASE_B}/export-status.json").stdout)

    def read_import_status_a(self):
        return json.loads(self.ovn_a("cat", f"{BASE_A}/import-status.json").stdout)

    def read_import_status_b(self):
        return json.loads(self.ovn_b("cat", f"{BASE_B}/import-status.json").stdout)

    def withdraw_a_selected_endpoint(self, revision):
        script = (
            "python3 -B - <<'PY'\n"
            "import json, os\n"
            f"p='{BASE_A}/policy.json'\n"
            "d=json.load(open(p))\n"
            f"d['revision']={revision}\n"
            "d['endpoints']=[e for e in d['endpoints'] if e['endpointID']!='multi-vtep-local-endpoint-a']\n"
            "tmp=p+'.next'\n"
            "open(tmp,'w').write(json.dumps(d, separators=(',', ':'))+'\\n')\n"
            "os.chmod(tmp,0o600)\n"
            "os.replace(tmp,p)\n"
            "PY"
        )
        self.ovn_a("sh", "-ec", script)

        def withdrawn():
            status = self.read_export_status_a()
            result = status.get("Result") or {}
            observations = status.get("Observations") or []
            return (not status.get("Error") and len(result.get("Applied") or []) == 1
                    and any(o.get("State") == "ineligible" for o in observations))

        wait_for(withdrawn, "Standalone Multi-VTEP selected endpoint withdrawal")

    def readd_a_selected_endpoint(self, revision, generation):
        chassis = self.ovn_a("ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:system-id").stdout.strip().strip('"')
        self.ovn_a("ovn-nbctl", "--if-exists", "lsp-del", "multi-vtep-local-a")
        self.ovn_a("ovn-nbctl", "--may-exist", "lsp-add", "ls-multi-vtep", "multi-vtep-local-a")
        self.ovn_a("ovn-nbctl", "lsp-set-addresses", "multi-vtep-local-a", f"{LOCAL_A['mac']} {LOCAL_A['ip']}")
        self.ovn_a("ovn-nbctl", "lsp-set-port-security", "multi-vtep-local-a", f"{LOCAL_A['mac']} {LOCAL_A['ip']}")
        self.ovn_a("ovn-nbctl", "set", "Logical_Switch_Port", "multi-vtep-local-a", f"options:requested-chassis={chassis}")
        self.ovn_a(
            "ovn-nbctl", "set", "Logical_Switch_Port", "multi-vtep-local-a",
            "external_ids:evpn.framework/network-id=multi-vtep-ext",
            "external_ids:evpn.framework/endpoint-id=multi-vtep-local-endpoint-a",
            "external_ids:evpn.framework/attachment-id=multi-vtep-local-attachment-a-readded",
            f"external_ids:evpn.framework/attachment-generation={generation}",
        )
        new_uuid = self.ovn_a("ovn-nbctl", "--bare", "--columns=_uuid",
                              "find", "Logical_Switch_Port", "name=multi-vtep-local-a").stdout.strip()
        require(len(new_uuid) == 36, "failed to get re-added logical port UUID for Standalone Multi-VTEP endpoint")
        self.ovn_a("ovs-vsctl", "set", "Interface", "multi-a-eth", "external_ids:iface-id=multi-vtep-local-a")

        script = (
            "python3 -B - <<'PY'\n"
            "import json, os\n"
            f"p='{BASE_A}/policy.json'\n"
            "d=json.load(open(p))\n"
            f"d['revision']={revision}\n"
            "d['endpoints']=[\n"
            "  {\n"
            "    'networkID':'multi-vtep-ext','endpointID':'multi-vtep-local-endpoint-a',\n"
            "    'attachmentID':'multi-vtep-local-attachment-a-readded','attachmentGeneration':" + str(generation) + ",\n"
            "    'logicalSwitchPort':'multi-vtep-local-a','logicalSwitchPortUUID':'" + new_uuid + "',\n"
            "    'mac':'" + LOCAL_A["mac"] + "','ip':'" + LOCAL_A["ip"] + "'\n"
            "  },\n"
            "  {\n"
            "    'networkID':'multi-vtep-ext','endpointID':'multi-vtep-survivor-endpoint-a',\n"
            "    'attachmentID':'multi-vtep-survivor-attachment-a','attachmentGeneration':1,\n"
            "    'logicalSwitchPort':'multi-vtep-survivor-a','logicalSwitchPortUUID':"
            + json.dumps(self.ovn_a("ovn-nbctl", "--bare", "--columns=_uuid",
                                    "find", "Logical_Switch_Port", "name=multi-vtep-survivor-a").stdout.strip()) + ",\n"
            "    'mac':'" + SURVIVOR_A["mac"] + "','ip':'" + SURVIVOR_A["ip"] + "'\n"
            "  }\n"
            "]\n"
            "tmp=p+'.next'\n"
            "open(tmp,'w').write(json.dumps(d, separators=(',', ':'))+'\\n')\n"
            "os.chmod(tmp,0o600)\n"
            "os.replace(tmp,p)\n"
            "PY"
        )
        chassis_uuid = build_standalone_multi_vtep_owned_state_adapter(self).read_ovn_sb_chassis_uuid("speaker-a")
        wait_for(lambda: recreated_port_binding_ready(self.ovn_a, "multi-vtep-local-a", chassis_uuid),
                 "recreated endpoint Port_Binding on expected chassis")
        self.ovn_a("sh", "-ec", script)

        def readded():
            status = self.read_export_status_a()
            result = status.get("Result") or {}
            return not status.get("Error") and len(result.get("Applied") or []) == 2

        wait_for(readded, "Standalone Multi-VTEP selected endpoint re-add")
        return new_uuid

    def verify_lifecycle(self):
        require(self.execute, "lifecycle verification requires --execute")
        return execute_common_lifecycle_test(
            profile=build_standalone_multi_vtep_lifecycle_profile(),
            adapter=build_standalone_multi_vtep_lifecycle_adapter(self),
        )

    def restart_node_agent_a(self):
        require(self.execute, "restart verification requires --execute")
        return execute_common_recovery_test(
            profile=build_standalone_multi_vtep_recovery_profile(),
            adapter=build_standalone_multi_vtep_recovery_adapter(self),
        )

    def run(self):
        def assert_container_ready(container):
            require(docker_exec(container, "true", check=False).returncode == 0,
                    f"prepared container is unavailable: {container}")

        callbacks = ExecutableCaseCallbacks(
            control_plane_profile=build_standalone_multi_vtep_control_plane_profile(),
            control_plane_adapter=build_standalone_multi_vtep_control_plane_adapter(self),
            owned_state_profile=build_standalone_multi_vtep_owned_state_profile(self),
            owned_state_adapter=build_standalone_multi_vtep_owned_state_adapter(self),
            forwarding_profile=build_standalone_multi_vtep_forwarding_profile(self.read_geneve_path_context()),
            forwarding_adapter=build_standalone_multi_vtep_forwarding_adapter(self),
            lifecycle_profile=build_standalone_multi_vtep_lifecycle_profile(),
            lifecycle_adapter=build_standalone_multi_vtep_lifecycle_adapter(self),
            recovery_profile=build_standalone_multi_vtep_recovery_profile(),
            recovery_adapter=build_standalone_multi_vtep_recovery_adapter(self),
            cleanup=lambda: {
                "scenario": "standalone-multivtep-type2",
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED"
                    if self.execute else "BASELINE_READ_ONLY_OBSERVATIONS"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION" if self.execute else "NOT_RUN",
                "finalAcceptance": "INCOMPLETE",
            },
            acceptance=lambda: {
                "scenario": "standalone-multivtep-type2",
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED"
                    if self.execute else "BASELINE_READ_ONLY_OBSERVATIONS"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION" if self.execute else "NOT_RUN",
                "finalAcceptance": "INCOMPLETE",
            },
        )

        try:
            execute_profile_workflow(
                profile_id=PROFILE_STANDALONE_MULTI_VTEP,
                evidence_dir=self.evidence,
                execute=self.execute,
                run_identity=self.run_identity,
                preflight_containers=(OVN_A, OVN_B, EXTERNAL),
                assert_container_ready=assert_container_ready,
                execute_status="CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED",
                case_callbacks=callbacks,
            )
        except RuntimeError as error:
            raise LabError(f"shared suite evidence update failed: {error}") from error


def parse_authorization(path):
    if not path:
        raise LabError("--authorization is required for --execute")
    from infrastructure.context import ContextError, load_authorization
    try:
        return load_authorization(path, consumed=True, expected_scope="standalone-multivtep-type2")
    except ContextError as error:
        raise LabError(str(error)) from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--authorization", type=Path)
    args = parser.parse_args()

    evidence = args.evidence.resolve()
    require(evidence.is_dir() and not evidence.is_symlink(),
            "evidence directory must already exist and not be a symlink")
    require((evidence.stat().st_mode & 0o777) == 0o700,
            "evidence directory must be mode 0700")

    lease = None
    run_identity = f"readonly-{int(time.time())}"
    if args.execute:
        doc = parse_authorization(args.authorization)
        run_identity = doc["runID"]
        from infrastructure.context import ExclusiveLease
        lease = ExclusiveLease(evidence, doc["runID"])

    lab = StandaloneMultiVtep(evidence, execute=args.execute, run_identity=run_identity)
    try:
        lab.run()
    finally:
        if lease is not None:
            lease.close()
    print("Standalone Multi-VTEP observations complete")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (LabError, json.JSONDecodeError, OSError) as error:
        print(f"Standalone Multi-VTEP test failed: {error}", file=sys.stderr)
        raise SystemExit(1)
