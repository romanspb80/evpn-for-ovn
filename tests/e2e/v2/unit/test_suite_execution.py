#!/usr/bin/env python3
"""Behavioral tests for executable standalone suite cases."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
from dataclasses import replace

from core import suite_contracts
from unit.recorded_fixture import load_original_fixture, load_projected_fixture
from core.suite_cases import (
    CONTROL_PLANE_PHASE_ACTIVE,
    CONTROL_PLANE_PHASE_BASELINE,
    CONTROL_PLANE_PHASE_WITHDRAWN,
    ControlPlaneObservationAdapter,
    ControlPlaneProfile,
    ControlPlaneRouteExpectation,
    ExecutableCaseCallbacks,
    ForwardingCaptureVantage,
    ForwardingPathDescriptor,
    ForwardingPrimitiveAdapter,
    ForwardingProfile,
    LifecycleEndpointDescriptor,
    LifecyclePolicyContract,
    LifecyclePrimitiveAdapter,
    LifecycleProfile,
    OwnedStateChassisExpectation,
    OwnedStateObservationAdapter,
    OwnedStateProfile,
    OwnedStateUnrelatedWitness,
    RecoveryPrimitiveAdapter,
    RecoveryProfile,
    execute_common_lifecycle_test,
    validate_lifecycle_observations,
    validate_recovery_observations,
    recreated_port_binding_ready,
    execute_common_owned_state_test,
    execute_common_recovery_test,
    execute_common_control_plane_test,
    _forwarding_path_expectations,
    _packet_matches_path,
)
from core.suite_execution import execute_profile_workflow
from core.suite_runner import SuiteRunner
from profiles.standalone_multi_vtep import adapter as multi_vtep
from profiles.standalone_single_vtep import adapter as single_vtep


def _valid_control_plane(*, execute: bool, dual_speaker: bool) -> dict:
    gobgp = [{"mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"}]
    return {
        "sessions": (
            {"speaker-a": {"state": "ESTABLISHED"}, "speaker-b": {"state": "ESTABLISHED"}}
            if dual_speaker else {"speaker": {"state": "ESTABLISHED"}}
        ),
        "gobgpRibBySpeaker": (
            {"speaker-a": gobgp, "speaker-b": gobgp} if dual_speaker else {"speaker": gobgp}
        ),
        "frrRib": [{"mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"}],
        "importStatusBySpeaker": (
            {"speaker-a": {"status": "ok"}, "speaker-b": {"status": "ok"}}
            if execute and dual_speaker
            else ({"speaker": {"status": "ok"}} if execute else {})
        ),
    }


def _base_forwarding_path(path_id: str, encap: str, *, source_endpoint_id: str = "endpoint-a") -> dict:
    packet_base = {
        "outerSource": "198.18.10.2",
        "outerDestination": "198.18.10.4",
        "sourceMac": "02:00:00:aa:00:01",
        "destinationMac": "02:00:00:aa:00:02",
        "sourceIp": "10.10.0.10",
        "destinationIp": "10.10.0.11",
        "id": 100,
        "seq": 1,
    }
    geneve_context = {
        "tunnelKey": 1000,
        "datapathUUID": "present",
        "sourceLogicalPort": "multi-vtep-local-a",
        "destinationLogicalPort": "multi-vtep-local-b",
        "sourcePortBindingUUID": "present",
        "destinationPortBindingUUID": "present",
    }
    expected = {
        "encapsulation": encap,
        "trafficDirection": "east-west" if "geneve" in path_id else "to-remote",
        "requiredCaptureVantages": ["vantage-a"],
    }
    if encap == "vxlan":
        expected["vxlanVNI"] = 1000
    else:
        expected["geneveContext"] = dict(geneve_context)
    observed_packets = [
        {**packet_base, "type": 8},
        {**packet_base, "type": 0},
    ]
    if encap == "geneve":
        trusted = multi_vtep.multi_vtep_transport_descriptor(path_id)
        source, destination = trusted.expected_outer_sources[0], trusted.expected_outer_destinations[0]
        expected.update(outerSourceCandidates=[source], outerDestinationCandidates=[destination])
        observed_packets[0].update(outerSource=source, outerDestination=destination)
        observed_packets[1].update(outerSource=destination, outerDestination=source)
        for packet in observed_packets:
            packet.update({
                "tunnelKey": 1000,
                "datapathUUID": "dp-1",
                "sourceLogicalPort": "multi-vtep-local-a",
                "destinationLogicalPort": "multi-vtep-local-b",
                "sourcePortBindingUUID": "pb-src",
                "destinationPortBindingUUID": "pb-dst",
            })
        observed_packets[1]["sourceLogicalPort"], observed_packets[1]["destinationLogicalPort"] = observed_packets[1]["destinationLogicalPort"], observed_packets[1]["sourceLogicalPort"]
        observed_packets[1]["sourcePortBindingUUID"], observed_packets[1]["destinationPortBindingUUID"] = observed_packets[1]["destinationPortBindingUUID"], observed_packets[1]["sourcePortBindingUUID"]
    return {
        "pathID": path_id,
        "expected": expected,
        "observed": {
            "packetEvidence": observed_packets,
            "nativeTunnel": {
                "name": f"ovn-evpn-{path_id}",
                "uuid": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "type": encap,
                "ofport": 7,
                "portName": f"port-{path_id}",
                "bridge": "br-int",
                "sourceChassis": trusted.source_chassis if encap == "geneve" else "speaker",
                "options": ({"local_ip": source, "remote_ip": destination, "key": "flow"}
                            if encap == "geneve" else {"local_ip": "flow", "remote_ip": "flow", "key": "flow", "dst_port": "4789"}),
            },
            "matchedCaptureVantages": ["vantage-a"],
        },
        "sourceEndpointID": source_endpoint_id,
        "counters": {"before": {"rx": 10, "tx": 20}, "after": {"rx": 11, "tx": 21}},
    }


def _valid_owned_state(profile_id: str) -> dict:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        chassis = {
            "speaker": {
                "status": "PASS",
                "expected": {"chassisIdentity": "chassis-a"},
                "observed": {
                    "chassisIdentity": "chassis-a",
                    "fdb": [{"mac": "02:00:00:aa:00:65", "dst": "198.18.10.4"}],
                    "neighbor": [{"dst": "10.10.0.101", "lladdr": "02:00:00:aa:00:65"}],
                    "nativeTunnel": {"name": "ovn-evpn-1000"},
                    "nativeTunnelCounters": {"7": {"rx packets": 1, "tx packets": 1}},
                },
                "assertions": ["owned-state"],
            }
        }
    else:
        chassis = {
            "speaker-a": {
                "status": "PASS",
                "expected": {"chassisIdentity": "chassis-a"},
                "observed": {
                    "chassisIdentity": "chassis-a",
                    "fdb": [{"mac": "02:00:00:aa:00:65", "dst": "198.18.10.4"}],
                    "neighbor": [{"dst": "10.10.0.101", "lladdr": "02:00:00:aa:00:65"}],
                    "nativeTunnel": {"name": "ovn-evpn-1000-a"},
                    "nativeTunnelCounters": {"7": {"rx packets": 1, "tx packets": 1}},
                },
                "assertions": ["owned-state"],
            },
            "speaker-b": {
                "status": "PASS",
                "expected": {"chassisIdentity": "chassis-b"},
                "observed": {
                    "chassisIdentity": "chassis-b",
                    "fdb": [{"mac": "02:00:00:aa:00:65", "dst": "198.18.20.4"}],
                    "neighbor": [{"dst": "10.10.0.101", "lladdr": "02:00:00:aa:00:65"}],
                    "nativeTunnel": {"name": "ovn-evpn-1000-b"},
                    "nativeTunnelCounters": {"8": {"rx packets": 1, "tx packets": 1}},
                },
                "assertions": ["owned-state"],
            },
        }
    return {
        "profileID": profile_id,
        "phase": "active",
        "status": "PASS",
        "chassis": chassis,
        "ownershipControllers": ["controller-a", "controller-b"],
        "networkNamespaces": ["ns-a", "ns-b"],
    }


def _valid_forwarding_payload(profile_id: str) -> dict:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return {**_fixture_single_vtep_phase_forwarding(), "ownedState": _valid_owned_state(profile_id),
                "activeControlPlane": _valid_control_plane(execute=True, dual_speaker=False)}
    else:
        paths = [
            _base_forwarding_path("a-to-b-geneve", "geneve"),
            _base_forwarding_path("b-to-a-geneve", "geneve"),
            _base_forwarding_path("a-to-external-vxlan", "vxlan"),
            _base_forwarding_path("external-to-a-vxlan", "vxlan"),
            _base_forwarding_path("b-to-external-vxlan", "vxlan"),
            _base_forwarding_path("external-to-b-vxlan", "vxlan"),
        ]
        active = _valid_control_plane(execute=True, dual_speaker=True)
    return {
        "ownedState": _valid_owned_state(profile_id),
        "paths": paths,
        "activeControlPlane": active,
    }


def _fixture_single_vtep_phase_forwarding(phase=CONTROL_PLANE_PHASE_ACTIVE, *, captures=None):
    """Topology-correct workflow fixture; raw captures are supplied by replay tests."""
    profile = single_vtep.build_standalone_single_vtep_forwarding_profile(phase)
    if captures is None:
        packets = []
        for index, path in enumerate(profile.paths):
            request = {"encapsulation": "vxlan", "vni": path.expected_vxlan_vni,
                       "outerSource": path.expected_outer_sources[0],
                       "outerDestination": path.expected_outer_destinations[0],
                       "sourceMac": path.source_workload_mac, "destinationMac": path.destination_workload_mac,
                       "sourceIp": path.source_workload_ip, "destinationIp": path.destination_workload_ip,
                       "type": 8, "id": 100 + index, "seq": 1}
            reply = dict(request, type=0)
            for source, destination in (("outerSource", "outerDestination"), ("sourceMac", "destinationMac"),
                                        ("sourceIp", "destinationIp")):
                reply[source], reply[destination] = request[destination], request[source]
            packets.extend((request, reply))
        captures = {v.vantage_id: {"sha256": "a" * 64, "packets": [dict(p) for p in packets],
                    "pcapIntegrity": {"structurallyValid": True, "recordCount": len(packets),
                                      "decodedPacketCount": len(packets)}} for v in profile.captures}
    paths = []
    for path in profile.paths:
        item = _base_forwarding_path(path.path_id, "vxlan", source_endpoint_id=path.source_endpoint)
        item["destinationEndpointID"] = path.destination_endpoint
        item["expected"] = _forwarding_path_expectations(path)
        item["observed"]["matchedCaptureVantages"] = sorted(path.required_capture_vantages)
        item["observed"]["packetEvidence"] = [p for v in path.required_capture_vantages
            for p in captures[v]["packets"] if _packet_matches_path(p, path)]
        item["observed"]["nativeTunnel"]["sourceChassis"] = path.source_chassis
        paths.append(item)
    return {"profileID": profile.profile_id, "phase": phase, "paths": paths, "observations": paths,
            "captureVantages": [v.__dict__ for v in profile.captures], "packetEvidenceByCapture": captures,
            "tunnelCounterAssertions": [{"requiredDirections": ["rx", "tx"], "before": {"rx": 1, "tx": 1},
                                         "after": {"rx": 2, "tx": 2}}]}


def _fixture_phase_forwarding(profile_id, paths, *, phase=CONTROL_PLANE_PHASE_ACTIVE, label="baseline"):
    # Synthetic workflow observations, not live evidence; binary replay has separate tests.
    from unit.test_packet_replay import _geneve_context
    context = _geneve_context(survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN, key=1000)
    profile = multi_vtep.build_standalone_multi_vtep_phase_forwarding_profile(context, phase=phase,
                          required_paths=tuple(p["pathID"] for p in paths))
    captures_desc = multi_vtep.multi_vtep_capture_descriptors(tuple(p.path_id for p in profile.paths))
    by_vantage = {v.vantage_id: [] for v in captures_desc}
    for index, (item, path) in enumerate(zip(paths, profile.paths)):
        request = {"encapsulation": path.expected_encapsulation, "outerSource": path.expected_outer_sources[0],
                   "outerDestination": path.expected_outer_destinations[0], "sourceMac": path.source_workload_mac,
                   "destinationMac": path.destination_workload_mac, "sourceIp": path.source_workload_ip,
                   "destinationIp": path.destination_workload_ip, "type": 8, "id": 100 + index, "seq": 1}
        if path.expected_encapsulation == "vxlan": request["vni"] = path.expected_vxlan_vni
        else: request.update(path.expected_geneve_context)
        reply = dict(request, type=0)
        for source, dest in (("outerSource", "outerDestination"), ("sourceMac", "destinationMac"),
                             ("sourceIp", "destinationIp"), ("sourceLogicalPort", "destinationLogicalPort"),
                             ("sourcePortBindingUUID", "destinationPortBindingUUID")):
            if source in request: reply[source], reply[dest] = request[dest], request[source]
        for v in path.required_capture_vantages: by_vantage[v].extend((request, reply))
        item.update(sourceEndpointID=path.source_endpoint, destinationEndpointID=path.destination_endpoint,
                    expected=_forwarding_path_expectations(path))
        item["observed"]["nativeTunnel"]["sourceChassis"] = path.source_chassis
        item["observed"]["matchedCaptureVantages"] = list(path.required_capture_vantages)
    captures = {v: multi_vtep.bind_multi_vtep_geneve_context(
        {"sha256": "a" * 64, "packets": packets,
         "pcapIntegrity": {"structurallyValid": True, "recordCount": len(packets), "decodedPacketCount": len(packets)},
         "geneveSBDBContext": context}, run_identity=f"run-{profile_id}", phase=phase, label=label, vantage_id=v,
        pcap_path=f"/synthetic/{label}-{v}.pcap") for v, packets in by_vantage.items()}
    for item, path in zip(paths, profile.paths):
        item["observed"]["packetEvidence"] = [p for v in path.required_capture_vantages for p in by_vantage[v]
                                                 if _packet_matches_path(p, path)]
    return {"profileID": profile_id, "phase": phase, "paths": paths, "observations": paths,
            "captureVantages": [v.__dict__ for v in captures_desc], "packetEvidenceByCapture": captures,
            "tunnelCounterAssertions": [{"requiredDirections": ["rx", "tx"], "before": {"rx": 1, "tx": 1}, "after": {"rx": 2, "tx": 2}}]}


def _valid_lifecycle_payload(*, profile_id: str, include_sibling: bool) -> dict:
    withdrawn_uuid = "11111111-1111-4111-8111-111111111111"
    readded_uuid = "22222222-2222-4222-8222-222222222222"
    payload = {
        "status": "PASS",
        "profileID": profile_id,
        "withdrawnUUID": withdrawn_uuid,
        "readdedUUID": readded_uuid,
        "withdrawObserved": True,
        "readdObserved": True,
        "survivorEvidence": [{"mac": "02:00:00:aa:00:02"}],
        "selectedEndpoint": {
            "id": "endpoint-a",
            "mac": "02:00:00:aa:00:01",
            "ip": "10.10.0.10",
            "routeID": "selected-route",
            "identityBefore": {"logicalSwitchPortUUID": "33333333-3333-4333-8333-333333333333"},
            "identityAfter": {"logicalSwitchPortUUID": "44444444-4444-4444-8444-444444444444"},
        },
        "ownershipReceiptsByPhase": {
            "before": [{"pathUUID": withdrawn_uuid}],
            "withdrawn": [],
            "restored": [{"pathUUID": readded_uuid}],
        },
        "forwardingByPhase": {
            "withdrawn": {
                "observations": [
                    _base_forwarding_path("withdrawn-forwarding", "vxlan", source_endpoint_id="endpoint-survivor")
                ]
            },
            "restored": {
                "observations": [
                    _base_forwarding_path("active-forwarding", "vxlan", source_endpoint_id="endpoint-a")
                ]
            },
        },
        "controlPlaneByPhase": {
            "before": {
                "routeChecks": {
                    "selected-route": {
                        "speaker": "speaker-a",
                        "chassis": "speaker-a",
                        "gobgp": {"mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"},
                    },
                    "survivor-route": {
                        "speaker": "speaker-a",
                        "chassis": "speaker-a",
                        "gobgp": {"mac": "02:00:00:aa:00:02", "ip": "10.10.0.11"},
                    },
                },
                "routeAbsenceChecks": {},
            },
            "withdrawn": {
                "routeChecks": {
                    "survivor-route": {
                        "speaker": "speaker-a",
                        "chassis": "speaker-a",
                        "gobgp": {"mac": "02:00:00:aa:00:02", "ip": "10.10.0.11"},
                    },
                },
                "routeAbsenceChecks": {"selected-route": True},
            },
            "restored": {
                "routeChecks": {
                    "selected-route": {
                        "speaker": "speaker-a",
                        "chassis": "speaker-a",
                        "gobgp": {"mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"},
                    },
                    "survivor-route": {
                        "speaker": "speaker-a",
                        "chassis": "speaker-a",
                        "gobgp": {"mac": "02:00:00:aa:00:02", "ip": "10.10.0.11"},
                    },
                },
                "routeAbsenceChecks": {},
            },
        },
        "selectedRouteReceiptIdentity": {"speakerID": "speaker-a", "chassisID": "speaker-a"},
        "policyRevision": {"before": 10, "afterWithdraw": 11, "afterRestore": 12},
        "attachmentGeneration": {"before": 1, "afterRestore": 2},
        "preservedRouteIdentities": [{"routeID": "survivor-route"}],
        "mandatoryUnrelatedWitnessIDs": ["marker"],
        "unrelatedWitnesses": {
            "before": {"marker": "stable"},
            "withdrawn": {"marker": "stable"},
            "after": {"marker": "stable"},
        },
    }
    profile = (multi_vtep.build_standalone_multi_vtep_lifecycle_profile() if include_sibling else single_vtep.build_standalone_single_vtep_lifecycle_profile())
    selected = profile.selected_endpoint
    payload["selectedEndpoint"].update(id=selected.endpoint_id, mac=selected.endpoint_mac,
                                       ip=selected.endpoint_ip, routeID=profile.selected_route_id)
    payload["selectedRouteReceiptIdentity"] = {"speakerID": selected.route_speaker_id, "chassisID": selected.route_chassis_id}
    for phase, control in payload["controlPlaneByPhase"].items():
        checks = control["routeChecks"]
        if "selected-route" in checks:
            checks[profile.selected_route_id] = checks.pop("selected-route")
        if phase == "withdrawn":
            control["routeAbsenceChecks"] = {profile.selected_route_id: True}
        survivor = checks.pop("survivor-route")
        for route_id in (*profile.survivor_route_ids, *profile.sibling_route_ids):
            checks[route_id] = {**survivor, "importReceipt": {"route": route_id}}
    for phase, key in (("withdrawn", CONTROL_PLANE_PHASE_WITHDRAWN), ("restored", CONTROL_PLANE_PHASE_ACTIVE)):
        payload["forwardingByPhase"][phase]["observations"] = [
            _base_forwarding_path(path, "geneve" if path.endswith("geneve") else "vxlan", source_endpoint_id="survivor")
            for path in profile.required_forwarding_paths_by_phase[key]]
    for phase, key in (("withdrawn", CONTROL_PLANE_PHASE_WITHDRAWN), ("restored", CONTROL_PLANE_PHASE_ACTIVE)):
        payload["forwardingByPhase"][phase] = (
            _fixture_single_vtep_phase_forwarding(key) if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP
            else _fixture_phase_forwarding(profile_id, payload["forwardingByPhase"][phase]["observations"],
                                           phase=key, label=f"lifecycle-{key}"))
    payload["mandatoryUnrelatedWitnessIDs"] = list(profile.unrelated_witness_ids)
    payload["unrelatedWitnesses"] = {phase: {key: "stable" for key in profile.unrelated_witness_ids}
                                     for phase in ("before", "withdrawn", "after")}
    if include_sibling:
        payload["siblingEvidence"] = [{"mac": "02:00:00:aa:00:03"}]
    return payload


def _recorded_import_recovery_statuses() -> tuple[dict, dict, float]:
    """Project historical Standalone Multi-VTEP run 4 observations with synthetic fresh status/reset."""
    from copy import deepcopy
    from datetime import datetime
    fixture = load_projected_fixture("multi-vtep-import-recovery-regression.json")
    before = deepcopy(fixture["lifecycleStatus"])
    before["Time"] = "2026-12-12T16:12:03Z"
    after = {**deepcopy(before), **deepcopy(fixture["postExecuteDurableState"]),
             "Time": "2026-12-12T16:12:05Z", "Withdrawals": None}
    launch = datetime.fromisoformat("2026-12-12T16:12:04+00:00").timestamp()
    return before, after, launch


def _valid_recovery_payload() -> dict:
    import_before, import_after, launch = _recorded_import_recovery_statuses()
    payload = {
        "status": "PASS",
        "oldPid": "100",
        "newPid": "101",
        "oldStartTime": "1000",
        "newStartTime": "2000",
        "processReplaced": True,
        "ownershipRecovered": True,
        "siblingPreserved": True,
        "processBefore": {"pid": "100", "startTime": "1000", "executable": "/usr/local/bin/evpn_node_agent"},
        "processAfter": {"pid": "101", "startTime": "2000", "executable": "/usr/local/bin/evpn_node_agent", "exportLaunchTime": launch},
        "runtimeAttestationBefore": {
            "peerPIDFDReady": True,
            "processPID": "100",
            "processStartTime": "1000",
            "binaryPath": "/usr/local/bin/evpn_node_agent",
        },
        "runtimeAttestationAfter": {
            "peerPIDFDReady": True,
            "processPID": "101",
            "processStartTime": "2000",
            "binaryPath": "/usr/local/bin/evpn_node_agent",
        },
        "speakerBefore": {"sessionReady": True, "evpnFamilyReady": True, "peer": "198.18.10.4"},
        "speakerAfter": {"sessionReady": True, "evpnFamilyReady": True, "peer": "198.18.10.4"},
        "ownershipBefore": {"foreignOwnershipAdopted": False},
        "ownershipAfter": {"foreignOwnershipAdopted": False},
        "importBefore": import_before,
        "importAfter": import_after,
        "controlPlaneAfter": {"routeChecks": {"selected-route": {"status": "present"}}},
        "restoredForwarding": [
            _base_forwarding_path("a-to-b-geneve", "geneve", source_endpoint_id="endpoint-a")
        ],
        "siblingWitnesses": {"before": {"sibling-a": "stable"}, "after": {"sibling-a": "stable"}},
        "unrelatedWitnesses": {"before": {"marker": "stable"}, "after": {"marker": "stable"}},
        "mandatorySiblingWitnessIDs": ["sibling-a"],
        "mandatoryUnrelatedWitnessIDs": ["marker"],
    }
    profile = multi_vtep.build_standalone_multi_vtep_recovery_profile()
    payload.update(profileID=profile.profile_id, selectedChassis=profile.selected_chassis_key)
    for key in ("runtimeAttestationBefore", "runtimeAttestationAfter"):
        payload[key].update({name: "stable" for name in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID")})
    payload["restoredForwarding"] = [_base_forwarding_path(path, "vxlan") for path in profile.required_forwarding_paths]
    payload["forwardingEvidence"] = _fixture_phase_forwarding(profile.profile_id, payload["restoredForwarding"], label="recovery-active")
    payload["mandatorySiblingWitnessIDs"] = list(profile.sibling_witness_ids)
    payload["mandatoryUnrelatedWitnessIDs"] = list(profile.unrelated_witness_ids)
    for phase in ("before", "after"):
        payload["siblingWitnesses"][phase] = {"siblingPid": "200", "siblingRunning": True, "siblingImportStatus": {"status": "ok"}}
        payload["unrelatedWitnesses"][phase] = {"policyARevision": 1, "policyBRevision": 1}

    recorded = load_projected_fixture("multi-vtep-export-recovery-regression.json")
    for key in ("ownershipBefore", "ownershipAfter", "importBefore", "importAfter"):
        payload[key] = recorded[key]
    for key in ("exportStatusBefore", "exportStatusAfter", "exportLaunchTime"):
        payload["processAfter"][key] = recorded["processAfter"][key]
    for key in ("runtimeLocalChassis", "runtimeNetworkID", "runtimeNodeUID", "runtimeInstallationUID"):
        for attestation in ("runtimeAttestationBefore", "runtimeAttestationAfter"):
            payload[attestation][key] = recorded["runtimeAttestationAfter"][key]
    for attestation in ("runtimeAttestationBefore", "runtimeAttestationAfter"):
        payload[attestation]["peerPIDFDProbe"] = dict(recorded["runtimeAttestationAfter"]["peerPIDFDProbe"])
    return payload


def _valid_independent_cleanup_observation(*, profile_id: str, run_identity: str) -> dict:
    scope_by_profile = {
        suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP: "standalone-type2",
        suite_contracts.PROFILE_STANDALONE_MULTI_VTEP: "standalone-multivtep-type2",
    }
    return {
        "runIdentity": run_identity,
        "profileScope": scope_by_profile[profile_id],
        "ownedResourceIdentityVerified": True,
        "preparedTopologyIdentityVerified": True,
        "dockerDaemonIdentityVerified": True,
        "preDestroyOwnedInventoryExact": True,
        "postDestroyOwnedInventoryAbsent": True,
        "inventoryCommandFailures": [],
    }


class _Callbacks:
    def __init__(self, *, profile_id: str, mutate=None):
        self.control_calls = 0
        self.forwarding_calls = 0
        self.lifecycle_calls = 0
        self.recovery_calls = 0
        self.event_log: list[tuple[str, str]] = []
        self._profile_id = profile_id
        self._mutate = mutate
        self._active_import_override = None
        self._disable_owned_state = False

    @staticmethod
    def _route_for_expectation(expectation: ControlPlaneRouteExpectation) -> dict:
        rd = expectation.expected_rd
        if rd is None and expectation.rd_validator is not None:
            rd = {"type": 0, "admin": 64512, "assigned": 1000}
        if rd is None:
            rd = {"type": 1, "admin": expectation.expected_next_hop, "assigned": expectation.expected_vni}
        return {
            "mac": expectation.expected_mac,
            "ip": expectation.expected_ip or "",
            "rd": dict(rd),
            "labels": [expectation.expected_vni],
            "vni": expectation.expected_vni,
            "nexthop": expectation.expected_next_hop,
            "afi": 25,
            "safi": 70,
            "routeTargets": [expectation.expected_rt],
            "vxlan": expectation.expected_encapsulation == "vxlan",
            "peer": expectation.expected_next_hop,
        }

    @staticmethod
    def _profile_for_id(profile_id: str) -> ControlPlaneProfile:
        if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            return single_vtep.build_standalone_single_vtep_control_plane_profile()
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            return multi_vtep.build_standalone_multi_vtep_control_plane_profile()
        raise AssertionError(f"unsupported test profile: {profile_id}")

    def _build_control_plane_adapter(self, profile: ControlPlaneProfile) -> ControlPlaneObservationAdapter:
        sessions = {
            speaker.speaker_id: {
                "peer": speaker.expected_peer,
                "sessionState": 6,
                "peerASN": 64512,
                "evpnFamilyReady": True,
            }
            for speaker in profile.speakers
        }
        gobgp_by_speaker = {speaker.speaker_id: [] for speaker in profile.speakers}
        for expectation in profile.routes:
            gobgp_by_speaker[expectation.speaker_id].append(self._route_for_expectation(expectation))

        frr_rib = []
        seen_frr = set()
        for expectation in profile.routes:
            if not expectation.require_frr_observation:
                continue
            key = (expectation.expected_mac, expectation.expected_ip or "")
            if key in seen_frr:
                continue
            seen_frr.add(key)
            frr_rib.append(
                {
                    "mac": expectation.expected_mac,
                    "ip": expectation.expected_ip or "",
                    "nexthops": [{"ip": expectation.expected_next_hop}],
                    "communities": f"RT:{expectation.expected_rt} ET:8",
                }
            )

        import_status = {}
        for expectation in profile.routes:
            if not expectation.require_import_correlation:
                continue
            import_status[expectation.chassis_id] = {
                "Snapshot": {
                    "Endpoints": [
                        {
                            "MAC": expectation.expected_mac,
                            "IP": expectation.expected_ip or "",
                            "Routes": [
                                {
                                    "Route": {
                                        "Labels": [expectation.expected_vni],
                                        "RouteTargets": [expectation.expected_rt],
                                        "Encapsulation": [expectation.expected_encapsulation],
                                        "NextHop": expectation.expected_next_hop,
                                    }
                                }
                            ],
                        }
                    ]
                }
            }
        if self._active_import_override is not None:
            import_status = dict(self._active_import_override)

        if self._mutate:
            control_payload = {
                "sessions": sessions,
                "gobgpRibBySpeaker": gobgp_by_speaker,
                "frrRib": frr_rib,
                "importStatusBySpeaker": import_status,
            }
            mutated = self._mutate("control", control_payload)
            sessions = mutated["sessions"]
            gobgp_by_speaker = mutated["gobgpRibBySpeaker"]
            frr_rib = mutated["frrRib"]
            import_status = mutated["importStatusBySpeaker"]

        def read_bgp_neighbor(speaker_id: str, _peer: str):
            return sessions[speaker_id]

        def read_gobgp_rib(speaker_id: str, label: str):
            self.event_log.append(("read_gobgp_rib", label))
            return list(gobgp_by_speaker[speaker_id])

        def read_frr_rib(_label: str):
            return list(frr_rib)

        def read_import_status(chassis_id: str):
            return dict(import_status[chassis_id])

        def persist_observation(name: str, _payload: dict):
            if name == "baseline-control-plane.json":
                self.control_calls += 1

        return ControlPlaneObservationAdapter(
            read_bgp_neighbor=read_bgp_neighbor,
            read_gobgp_rib=read_gobgp_rib,
            read_frr_rib=read_frr_rib,
            read_import_status=read_import_status,
            persist_observation=persist_observation,
        )

    def _build_owned_state_profile(self) -> OwnedStateProfile:
        def expectation(
            *,
            chassis_key: str,
            chassis_identity: str,
            local_vtep: str,
            remote_vtep: str,
            endpoint_mac: str,
            endpoint_ip: str,
        ) -> OwnedStateChassisExpectation:
            return OwnedStateChassisExpectation(
                chassis_key=chassis_key,
                expected_chassis_identity=chassis_identity,
                network_id="test-net",
                local_vtep=local_vtep,
                remote_vtep=remote_vtep,
                endpoint_mac=endpoint_mac,
                endpoint_ip=endpoint_ip,
                vni=1000,
                state_bridge="evpnbr1000",
                state_vxlan_device="evpnvx1000",
                ownership_journal_identity=f"/tmp/{chassis_key}/journal.json",
                expected_native_tunnel_type="vxlan",
                expected_native_tunnel_options={
                    "local_ip": "flow",
                    "remote_ip": "flow",
                    "key": "flow",
                    "dst_port": "4789",
                },
                expected_native_tunnel_bridge="br-int",
                expected_bgp_peer_address=remote_vtep,
                expected_route_next_hop=remote_vtep,
                unrelated_state_witnesses=(),
                phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
            )

        if self._profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            chassis = (
                expectation(
                    chassis_key="speaker",
                    chassis_identity="chassis-a",
                    local_vtep="198.18.10.2",
                    remote_vtep="198.18.10.4",
                    endpoint_mac="02:00:00:aa:00:65",
                    endpoint_ip="10.10.0.101",
                ),
            )
        else:
            chassis = (
                expectation(
                    chassis_key="speaker-a",
                    chassis_identity="chassis-a",
                    local_vtep="198.18.10.2",
                    remote_vtep="198.18.10.4",
                    endpoint_mac="02:00:00:aa:00:65",
                    endpoint_ip="10.10.0.101",
                ),
                expectation(
                    chassis_key="speaker-b",
                    chassis_identity="chassis-b",
                    local_vtep="198.18.20.2",
                    remote_vtep="198.18.20.4",
                    endpoint_mac="02:00:00:aa:00:65",
                    endpoint_ip="10.10.0.101",
                ),
            )
        return OwnedStateProfile(profile_id=self._profile_id, chassis=chassis)

    def _build_owned_state_adapter(self, profile: OwnedStateProfile) -> OwnedStateObservationAdapter:
        data = {}
        for index, expectation in enumerate(profile.chassis, start=1):
            installation_uid = str(uuid.uuid4())
            node_uid = str(uuid.uuid4())
            controller = str(uuid.uuid4())
            boot_id = str(uuid.uuid4())
            network_namespace = f"ns-{expectation.chassis_key}"
            tunnel_uuid = str(uuid.uuid4())
            ofport = 10 + index
            data[expectation.chassis_key] = {
                "expectation": expectation,
                "installationUID": installation_uid,
                "nodeUID": node_uid,
                "controller": controller,
                "bootID": boot_id,
                "networkNamespace": network_namespace,
                "target": f"{boot_id}/{network_namespace}",
                "tunnelUUID": tunnel_uuid,
                "ofport": ofport,
            }

        def chassis_data(chassis_key: str) -> dict:
            if self._disable_owned_state:
                raise RuntimeError("missing owned-state observations")
            return data[chassis_key]

        def read_chassis_identity(chassis_key: str) -> str:
            entry = chassis_data(chassis_key)
            return entry["expectation"].expected_chassis_identity

        def read_import_config(chassis_key: str) -> Mapping[str, Any]:
            entry = chassis_data(chassis_key)
            expectation = entry["expectation"]
            return {
                "Netlink": {
                    "StateDirectory": f"/tmp/{chassis_key}/state",
                    "Networks": [
                        {
                            "NetworkID": expectation.network_id,
                            "BridgeDevice": expectation.state_bridge,
                            "VXLANDevice": expectation.state_vxlan_device,
                            "VNI": expectation.vni,
                        }
                    ],
                    "Recovery": {
                        "Domain": {
                            "InstallationUID": entry["installationUID"],
                            "NodeUID": entry["nodeUID"],
                        }
                    },
                }
            }

        def read_link_state(chassis_key: str, device_name: str) -> list[Mapping[str, Any]]:
            entry = chassis_data(chassis_key)
            expectation = entry["expectation"]
            if device_name == expectation.state_bridge:
                return [{"ifname": expectation.state_bridge, "flags": ["UP"], "linkinfo": {"info_kind": "bridge"}}]
            if device_name == expectation.state_vxlan_device:
                return [
                    {
                        "ifname": expectation.state_vxlan_device,
                        "flags": ["UP"],
                        "master": expectation.state_bridge,
                        "linkinfo": {
                            "info_kind": "vxlan",
                            "info_data": {
                                "id": expectation.vni,
                                "local": expectation.local_vtep,
                                "remote": "0.0.0.0",
                                "port": 60100,
                            },
                        },
                    }
                ]
            return []

        def read_fdb_entries(chassis_key: str, _device_name: str) -> list[Mapping[str, Any]]:
            expectation = chassis_data(chassis_key)["expectation"]
            return [
                {
                    "mac": expectation.endpoint_mac,
                    "dst": expectation.remote_vtep,
                    "state": "permanent",
                    "flags": ["self", "extern_learn"],
                }
            ]

        def read_neighbor_entries(chassis_key: str, _device_name: str) -> list[Mapping[str, Any]]:
            expectation = chassis_data(chassis_key)["expectation"]
            return [{"dst": expectation.endpoint_ip, "lladdr": expectation.endpoint_mac, "state": ["NOARP"]}]

        def read_ownership_journal(chassis_key: str) -> Mapping[str, Any]:
            entry = chassis_data(chassis_key)
            expectation = entry["expectation"]
            return {
                "Record": {
                    "Pending": None,
                    "Domain": {
                        "InstallationUID": entry["installationUID"],
                        "NodeUID": entry["nodeUID"],
                        "NetworkNamespace": entry["networkNamespace"],
                        "BootID": entry["bootID"],
                    },
                    "State": {
                        "Snapshot": {"Authoritative": True},
                        "Controller": entry["controller"],
                        "Target": entry["target"],
                        "Receipts": [
                            {
                                "Controller": entry["controller"],
                                "Target": entry["target"],
                                "Endpoint": {
                                    "MAC": expectation.endpoint_mac,
                                    "IP": expectation.endpoint_ip,
                                    "RemoteVTEP": expectation.remote_vtep,
                                    "Routes": [
                                        {
                                            "Route": {
                                                "Classification": "remote",
                                                "Source": {
                                                    "NeighborIP": (
                                                        expectation.expected_bgp_peer_address
                                                        or expectation.remote_vtep
                                                    )
                                                },
                                                "NextHop": expectation.expected_route_next_hop or expectation.remote_vtep,
                                            }
                                        }
                                    ],
                                },
                                "Network": {
                                    "NetworkID": expectation.network_id,
                                    "VNI": expectation.vni,
                                    "BridgeDevice": expectation.state_bridge,
                                    "VXLANDevice": expectation.state_vxlan_device,
                                },
                                "FDB": {"ACK": True, "Status": "confirmed"},
                                "Neighbor": {"ACK": True, "Status": "confirmed"},
                            }
                        ],
                    },
                }
            }

        def read_ovs_interfaces(chassis_key: str) -> Mapping[str, Any]:
            entry = chassis_data(chassis_key)
            expectation = entry["expectation"]
            return {
                f"ovn-evpn-{chassis_key}": {
                    "name": f"ovn-evpn-{chassis_key}",
                    "uuid": entry["tunnelUUID"],
                    "type": expectation.expected_native_tunnel_type,
                    "ofport": entry["ofport"],
                    "options": dict(expectation.expected_native_tunnel_options),
                    "error": "",
                }
            }

        def read_ovs_ports(chassis_key: str) -> list[Mapping[str, Any]]:
            entry = chassis_data(chassis_key)
            return [
                {
                    "name": f"port-{chassis_key}",
                    "interfaces": [entry["tunnelUUID"]],
                    "external_ids": {"ovn-evpn-tunnel": "true"},
                }
            ]

        def read_port_bridge(_chassis_key: str, _port_name: str) -> str:
            return "br-int"

        def read_tunnel_counters(chassis_key: str) -> Mapping[str, Any]:
            entry = chassis_data(chassis_key)
            return {str(entry["ofport"]): {"rx packets": 1, "tx packets": 1}}

        def read_runtime_identity(chassis_key: str) -> Mapping[str, str]:
            entry = chassis_data(chassis_key)
            expectation = entry["expectation"]
            return {
                "localChassis": expectation.expected_chassis_identity,
                "installationUID": entry["installationUID"],
                "nodeUID": entry["nodeUID"],
            }

        def read_ownership_marker(chassis_key: str) -> Mapping[str, str]:
            entry = chassis_data(chassis_key)
            return {"controller": entry["controller"], "target": entry["target"]}

        def read_ovn_sb_chassis_uuid(chassis_key: str) -> str:
            return str(uuid.uuid4())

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
            persist_observation=lambda _name, _payload: None,
        )

    def _build_forwarding_profile(self) -> ForwardingProfile:
        if self._profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            return single_vtep.build_standalone_single_vtep_forwarding_profile()
        if self._profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            from unit.test_packet_replay import _geneve_context
            return multi_vtep.build_standalone_multi_vtep_forwarding_profile(_geneve_context(key=100))
        raise AssertionError(f"unsupported test profile: {self._profile_id}")

    @staticmethod
    def _forwarding_payload_from_profile(profile: ForwardingProfile, profile_id: str) -> dict:
        paths = []
        for path in profile.paths:
            tunnel = {
                "source": path.expected_outer_sources[0],
                "destination": path.expected_outer_destinations[0],
                "vni": path.expected_vxlan_vni,
                "geneveContext": dict(path.expected_geneve_context or {}),
            }
            paths.append(
                {
                    "pathID": path.path_id,
                    "encapsulation": path.expected_encapsulation,
                    "trafficDirection": path.traffic_direction,
                    "requiredCaptureVantages": list(path.required_capture_vantages),
                    "packetEvidence": [{"id": f"{path.path_id}-pkt"}],
                    "tunnel": tunnel,
                    "counters": {"before": {"rx": 10, "tx": 20}, "after": {"rx": 11, "tx": 21}},
                }
            )
        return {
            "profileID": profile_id,
            "ownedState": _valid_owned_state(profile_id),
            "activeControlPlane": _valid_control_plane(
                execute=True,
                dual_speaker=profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            ),
            "paths": paths,
        }

    def _build_forwarding_adapter(self, profile: ForwardingProfile) -> tuple[ForwardingProfile, ForwardingPrimitiveAdapter]:
        payload = self._forwarding_payload_from_profile(profile, self._profile_id)
        if self._mutate:
            payload = self._mutate("forwarding", payload)
        if not isinstance(payload.get("ownedState"), dict):
            self._disable_owned_state = True
        active = payload.get("activeControlPlane")
        if isinstance(active, dict):
            override = active.get("importStatusBySpeaker")
            if self._mutate and isinstance(override, dict):
                self._active_import_override = dict(override)

        mutated_by_id = {
            item.get("pathID"): item
            for item in payload.get("paths") or []
            if isinstance(item, dict) and isinstance(item.get("pathID"), str)
        }
        updated_paths = []
        packet_enabled: dict[str, bool] = {}
        counter_override: dict[str, tuple[int, int, int, int]] = {}
        for path in profile.paths:
            mutated = mutated_by_id.get(path.path_id, {})
            encapsulation = mutated.get("encapsulation", path.expected_encapsulation)
            if isinstance(encapsulation, str):
                path = replace(path, expected_encapsulation=encapsulation)
            tunnel = mutated.get("tunnel") if isinstance(mutated.get("tunnel"), dict) else {}
            source = tunnel.get("source")
            destination = tunnel.get("destination")
            if isinstance(source, str):
                path = replace(path, expected_outer_sources=(source,))
            if isinstance(destination, str):
                path = replace(path, expected_outer_destinations=(destination,))
            if isinstance(tunnel.get("vni"), int):
                path = replace(path, expected_vxlan_vni=tunnel["vni"])
            if isinstance(tunnel.get("geneveContext"), dict) and (path.expected_geneve_context is not None or tunnel["geneveContext"]):
                path = replace(path, expected_geneve_context=dict(tunnel["geneveContext"]))
            updated_paths.append(path)
            packet_enabled[path.path_id] = bool(mutated.get("packetEvidence"))
            counters = mutated.get("counters") if isinstance(mutated.get("counters"), dict) else {}
            before = counters.get("before") if isinstance(counters.get("before"), dict) else {}
            after = counters.get("after") if isinstance(counters.get("after"), dict) else {}
            counter_override[path.path_id] = (
                int(before.get("rx", 10)),
                int(before.get("tx", 20)),
                int(after.get("rx", 11)),
                int(after.get("tx", 21)),
            )

        profile = ForwardingProfile(profile_id=profile.profile_id, captures=profile.captures, paths=tuple(updated_paths))
        ofports = {}
        next_port = 30
        for path in profile.paths:
            key = (path.source_chassis, path.expected_encapsulation)
            if key not in ofports:
                ofports[key] = next_port
                next_port += 1

        before_by_chassis: dict[str, dict[str, dict[str, int]]] = {}
        after_by_chassis: dict[str, dict[str, dict[str, int]]] = {}
        for path in profile.paths:
            ofport = str(ofports[(path.source_chassis, path.expected_encapsulation)])
            before_rx, before_tx, after_rx, after_tx = counter_override[path.path_id]
            before_by_chassis.setdefault(path.source_chassis, {})[ofport] = {
                "rx packets": before_rx,
                "tx packets": before_tx,
            }
            after_by_chassis.setdefault(path.source_chassis, {})[ofport] = {
                "rx packets": after_rx,
                "tx packets": after_tx,
            }
        counter_calls = {}

        packets_by_vantage = {capture.vantage_id: [] for capture in profile.captures}
        for path in profile.paths:
            if not packet_enabled.get(path.path_id, True):
                continue
            request_packet = {
                "encapsulation": path.expected_encapsulation,
                "outerSource": path.expected_outer_sources[0],
                "outerDestination": path.expected_outer_destinations[0],
                "sourceMac": path.source_workload_mac,
                "destinationMac": path.destination_workload_mac,
                "sourceIp": path.source_workload_ip,
                "destinationIp": path.destination_workload_ip,
                "type": 8,
                "id": 1000,
                "seq": 1,
            }
            reply_packet = {
                "encapsulation": path.expected_encapsulation,
                "outerSource": path.expected_outer_destinations[0],
                "outerDestination": path.expected_outer_sources[0],
                "sourceMac": path.destination_workload_mac,
                "destinationMac": path.source_workload_mac,
                "sourceIp": path.destination_workload_ip,
                "destinationIp": path.source_workload_ip,
                "type": 0,
                "id": 1000,
                "seq": 1,
            }
            if path.expected_encapsulation == "vxlan":
                request_packet["vni"] = path.expected_vxlan_vni
                reply_packet["vni"] = path.expected_vxlan_vni
            else:
                context = dict(path.expected_geneve_context or {})
                tunnel_key = context.get("tunnelKey")
                resolved_key = tunnel_key if isinstance(tunnel_key, int) and tunnel_key > 0 else 100
                request_packet["tunnelKey"] = resolved_key
                reply_packet["tunnelKey"] = resolved_key
                for key in ("datapathUUID", "sourceLogicalPort", "destinationLogicalPort", "sourcePortBindingUUID", "destinationPortBindingUUID"):
                    expected_value = context.get(key)
                    if expected_value == "present":
                        request_packet[key] = f"present-{path.path_id}-{key}"
                        reply_packet[key] = f"present-{path.path_id}-{key}"
                    elif expected_value not in (None, ""):
                        request_packet[key] = expected_value
                        reply_packet[key] = expected_value
                for source, destination in (("sourceLogicalPort", "destinationLogicalPort"), ("sourcePortBindingUUID", "destinationPortBindingUUID")):
                    if source in reply_packet and destination in reply_packet:
                        reply_packet[source], reply_packet[destination] = reply_packet[destination], reply_packet[source]
            for vantage in path.required_capture_vantages:
                packets_by_vantage.setdefault(vantage, []).append(dict(request_packet))
                packets_by_vantage.setdefault(vantage, []).append(dict(reply_packet))

        def read_native_tunnel_identity(chassis_key: str, encapsulation: str) -> Mapping[str, Any]:
            ofport = ofports[(chassis_key, encapsulation)]
            options = {"local_ip": "flow", "remote_ip": "flow", "key": "flow"}
            if encapsulation == "vxlan":
                options["dst_port"] = "4789"
            else:
                options["local_ip"], options["remote_ip"] = multi_vtep.multi_vtep_geneve_endpoints(chassis_key)
            return {
                "name": f"{encapsulation}-{chassis_key}",
                "uuid": f"uuid-{encapsulation}-{chassis_key}",
                "type": encapsulation,
                "ofport": ofport,
                "portName": f"port-{encapsulation}-{chassis_key}",
                "bridge": "br-int",
                "options": options,
                "error": "",
                "sourceChassis": chassis_key,
            }

        def read_tunnel_counters(chassis_key: str) -> Mapping[str, Any]:
            call = counter_calls.get(chassis_key, 0) + 1
            counter_calls[chassis_key] = call
            if call == 1:
                return before_by_chassis.get(chassis_key, {})
            return after_by_chassis.get(chassis_key, {})

        def resolve_capture_namespace_identity(vantage_id: str) -> Mapping[str, Any]:
            return {"vantageID": vantage_id, "target": f"target-{vantage_id}"}

        def start_bounded_packet_capture(label: str, vantage_id: str, target: Mapping[str, Any], capture_filter: str) -> Mapping[str, Any]:
            return {"label": label, "vantageID": vantage_id, "target": dict(target), "filter": capture_filter}

        def wait_capture_readiness(_handle: Mapping[str, Any]) -> None:
            return None

        def assert_capture_running(_handle: Mapping[str, Any], _reason: str) -> None:
            return None

        def verify_capture_namespace_identity(vantage_id: str, target: Mapping[str, Any]) -> None:
            if target.get("vantageID") != vantage_id:
                raise RuntimeError("capture namespace identity changed")

        def generate_workload_traffic(path: ForwardingPathDescriptor) -> Mapping[str, Any]:
            self.event_log.append(("generate_workload_traffic", path.path_id))
            return {"pathID": path.path_id, "status": "ok"}

        def verify_workload_connectivity(_path: ForwardingPathDescriptor, _connectivity: Mapping[str, Any]) -> None:
            return None

        def stop_packet_capture(_handles: list[Any]) -> Mapping[str, Any]:
            self.forwarding_calls += 1
            return {"complete": True}

        def read_captured_packet_data(handle: Mapping[str, Any]) -> Mapping[str, Any]:
            vantage = handle.get("vantageID")
            packets = list(packets_by_vantage.get(vantage, []))
            captured = {
                "sha256": "a" * 64,
                "packets": packets,
                "pcapIntegrity": {
                    "structurallyValid": True,
                    "recordCount": max(1, len(packets)),
                    "decodedPacketCount": len(packets),
                },
            }
            if self._profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
                from unit.test_packet_replay import _geneve_context
                label = handle["label"]
                phase = CONTROL_PLANE_PHASE_WITHDRAWN if "withdrawn" in label else CONTROL_PLANE_PHASE_ACTIVE
                captured["geneveSBDBContext"] = _geneve_context(survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN, key=100)
                return multi_vtep.bind_multi_vtep_geneve_context(captured, run_identity=f"run-{self._profile_id}",
                    phase=phase, label=label, vantage_id=vantage, pcap_path=f"/synthetic/{label}-{vantage}.pcap")
            return captured

        def persist_observation(name: str, _payload: Mapping[str, Any]) -> None:
            if name == "baseline-dataplane.json":
                self.forwarding_calls += 0

        adapter = ForwardingPrimitiveAdapter(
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
            persist_observation=persist_observation,
        )
        return profile, adapter

    def build(self) -> ExecutableCaseCallbacks:
        include_sibling = self._profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
        profile = self._profile_for_id(self._profile_id)
        owned_state_profile = self._build_owned_state_profile()
        owned_state_adapter = self._build_owned_state_adapter(owned_state_profile)
        forwarding_profile = self._build_forwarding_profile()
        forwarding_profile, forwarding_adapter = self._build_forwarding_adapter(forwarding_profile)
        adapter = self._build_control_plane_adapter(profile)

        def lifecycle():
            self.lifecycle_calls += 1
            payload = _valid_lifecycle_payload(profile_id=self._profile_id, include_sibling=include_sibling)
            return self._mutate("lifecycle", payload) if self._mutate else payload

        def recovery():
            self.recovery_calls += 1
            payload = _valid_recovery_payload()
            return self._mutate("recovery", payload) if self._mutate else payload

        return ExecutableCaseCallbacks(
            control_plane_profile=profile,
            control_plane_adapter=adapter,
            owned_state_profile=owned_state_profile,
            owned_state_adapter=owned_state_adapter,
            forwarding_profile=forwarding_profile,
            forwarding_adapter=forwarding_adapter,
            lifecycle=lifecycle,
            recovery=recovery if include_sibling else None,
            cleanup=lambda: {
                "scenario": self._profile_id,
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED"
                    if self._profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
                    else "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
                "finalAcceptance": "INCOMPLETE",
            },
            acceptance=lambda: {
                "scenario": self._profile_id,
                "executionStatus": (
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED"
                    if self._profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
                    else "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED"
                ),
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
                "finalAcceptance": "INCOMPLETE",
            },
        )


class SuiteExecutionTests(unittest.TestCase):
    def setUp(self):
        # These workflow tests use synthetic packet observations, not raw PCAPs.
        # Actual replay and fail-closed behavior are covered in test_packet_replay.
        replay = patch("core.suite_cases._replay_single_vtep_capture", side_effect=lambda _id, payload, **_kwargs: payload)
        replay.start()
        self.addCleanup(replay.stop)
        multi_replay = patch("core.suite_cases._replay_multi_vtep_capture", side_effect=lambda _id, payload, **_kwargs: payload)
        multi_replay.start()
        self.addCleanup(multi_replay.stop)

    def test_multi_vtep_recorded_native_tunnel_contract(self):
        from core.suite_cases import _validate_native_tunnel_options
        from unittest.mock import Mock
        from types import SimpleNamespace
        fixture = json.loads((Path(__file__).resolve().parents[1] / "fixtures/multi-vtep-native-tunnel-regression.json").read_text())
        for chassis, path_id, pair in (("speaker-a", "a-to-b-geneve", ("198.18.11.2", "198.18.11.3")),
                                      ("speaker-b", "b-to-a-geneve", ("198.18.11.3", "198.18.11.2"))):
            recorded = fixture["chassis"][chassis]
            geneve = next(i for i in recorded["interfaces"].values() if i["type"] == "geneve")
            vxlan = next(i for i in recorded["interfaces"].values() if i["type"] == "vxlan")
            self.assertEqual((geneve["options"]["local_ip"], geneve["options"]["remote_ip"]), pair)
            self.assertNotEqual(geneve["options"]["local_ip"], "flow")  # reproduces the former assertion failure
            _validate_native_tunnel_options(geneve["options"], encapsulation="geneve", path_id=path_id)
            _validate_native_tunnel_options(vxlan["options"], encapsulation="vxlan", path_id="external-vxlan")
            runtime = Mock(evidence=Path("/synthetic"), run_identity="offline")
            query = runtime.ovn_a if chassis == "speaker-a" else runtime.ovn_b
            # Reconstruct OVSDB response shape from actual normalized observations.
            def response(*args):
                if args[-1] == "Interface":
                    rows = [[['uuid', i['uuid']], i['name'], i['type'], i['ofport'],
                             ['map', list(i['options'].items())], i['error']]
                            for i in recorded['interfaces'].values()]
                    return SimpleNamespace(stdout=json.dumps({'headings': ['_uuid','name','type','ofport','options','error'], 'data': rows}))
                if args[-1] == "Port":
                    rows = [[i['name'], ['set', [['uuid', u] for u in i['interfaces']]],
                             ['map', list(i['external_ids'].items())]] for i in recorded['ports']]
                    return SimpleNamespace(stdout=json.dumps({'headings': ['name','interfaces','external_ids'], 'data': rows}))
                if args[-2] == "port-to-br":
                    self.assertEqual(args[-1], geneve['name'])
                    return SimpleNamespace(stdout='br-int\n')
                raise AssertionError(args)
            query.side_effect = response
            adapter = multi_vtep.build_standalone_multi_vtep_forwarding_adapter(runtime)
            identity = adapter.read_native_tunnel_identity(chassis, "geneve")
            self.assertEqual(identity["uuid"], geneve["uuid"])
            self.assertEqual(identity["options"], geneve["options"])
            self.assertEqual(identity["sourceChassis"], chassis)
            for field, value in (("local_ip", "flow"), ("remote_ip", "198.18.20.2"), ("key", "1000"), ("dst_port", "4789")):
                with self.subTest(chassis=chassis, field=field):
                    with self.assertRaises(RuntimeError):
                        _validate_native_tunnel_options({**geneve["options"], field: value}, encapsulation="geneve", path_id=path_id)
            with self.assertRaises(RuntimeError):
                _validate_native_tunnel_options(geneve["options"], encapsulation="vxlan", path_id="external-vxlan")
            # Never silently fall back to a tunnel for the wrong peer or accept two matches.
            recorded["interfaces"]["duplicate"] = {**geneve, "name": "duplicate", "uuid": "11111111-2222-4333-8444-555555555555"}
            with self.assertRaisesRegex(RuntimeError, "missing or ambiguous native Geneve peer"):
                adapter.read_native_tunnel_identity(chassis, "geneve")
            del recorded["interfaces"]["duplicate"]
            geneve["options"]["remote_ip"] = "198.18.20.2"
            with self.assertRaisesRegex(RuntimeError, "missing or ambiguous native Geneve peer"):
                adapter.read_native_tunnel_identity(chassis, "geneve")

    def test_multi_vtep_physical_capture_selection_and_phase_coverage(self):
        from unittest.mock import Mock
        targets = {"ovn-a-vxlan": (multi_vtep.OVN_A, "eth1", "udp port 4789"),
                   "ovn-b-vxlan": (multi_vtep.OVN_B, "eth1", "udp port 4789"),
                   "external-a-vxlan": (multi_vtep.EXTERNAL, "eth1", "udp port 4789"),
                   "external-b-vxlan": (multi_vtep.EXTERNAL, "eth2", "udp port 4789"),
                   "ovn-a-geneve": (multi_vtep.OVN_A, "eth2", "udp port 6081"),
                   "ovn-b-geneve": (multi_vtep.OVN_B, "eth2", "udp port 6081")}
        self.assertEqual(multi_vtep.MULTI_VTEP_CAPTURE_TARGETS, targets)
        self.assertEqual({v.vantage_id for v in multi_vtep.multi_vtep_capture_descriptors()}, set(targets))
        withdrawn = multi_vtep.build_standalone_multi_vtep_lifecycle_profile().required_forwarding_paths_by_phase[CONTROL_PLANE_PHASE_WITHDRAWN]
        recovered = multi_vtep.build_standalone_multi_vtep_recovery_profile().required_forwarding_paths
        self.assertEqual({v.vantage_id for v in multi_vtep.multi_vtep_capture_descriptors(withdrawn)},
                         {"ovn-b-vxlan", "external-b-vxlan", "ovn-a-geneve", "ovn-b-geneve"})
        self.assertEqual({v.vantage_id for v in multi_vtep.multi_vtep_capture_descriptors(recovered)},
                         {"ovn-a-vxlan", "external-a-vxlan", "ovn-b-vxlan", "external-b-vxlan"})
        runtime = Mock(evidence=Path("/synthetic"), run_identity="offline")
        with patch.object(multi_vtep, "CaptureRuntime") as capture_class:
            cap = capture_class.return_value
            adapter = multi_vtep.build_standalone_multi_vtep_forwarding_adapter(runtime)
            for vantage, (container, interface, filter_) in targets.items():
                target = {"container": container}
                cap.resolve_capture_target.return_value = target
                self.assertEqual(adapter.resolve_capture_namespace_identity(vantage), target)
                cap.resolve_capture_target.assert_called_with(runtime.load_ownership_receipt.return_value, container)
                adapter.start_bounded_packet_capture("baseline", vantage, target, filter_)
                cap.start_vm_capture.assert_called_with(target, vantage, "baseline", Path(f"/synthetic/baseline-{vantage}.pcap"), filter_, capture_interface=interface)
                with self.assertRaisesRegex(RuntimeError, "capture target mismatch"):
                    adapter.start_bounded_packet_capture("baseline", vantage, {"container": "wrong"}, filter_)
                with self.assertRaisesRegex(RuntimeError, "capture target mismatch"):
                    adapter.start_bounded_packet_capture("baseline", vantage, target, "udp")
        # The external Linux test VTEP must not be bound exclusively to eth1.
        setup = (Path(__file__).resolve().parents[1] / "profiles/standalone_multi_vtep/setup.sh").read_text()
        self.assertIn("ip link add vxlan1000 type vxlan id 1000 local 198.18.10.4 dstport 4789 nolearning", setup)
        self.assertNotIn("local 198.18.10.4 dev eth1 dstport 4789", setup)
        self.assertIn('ip route get 198.18.20.2 from 198.18.10.4 | grep -Eq " dev eth2( |$)"', setup)

    def test_multi_vtep_persisted_geneve_transport_rejects_substitutions(self):
        import copy
        from core.suite_cases import _validate_phase_forwarding_evidence
        profile_id = suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
        payload = _valid_lifecycle_payload(profile_id=profile_id, include_sibling=True)
        for phase, label in (("withdrawn", "lifecycle-withdrawn"), ("restored", "lifecycle-active")):
            observed = payload["forwardingByPhase"][phase]
            phase_id = "withdrawn" if phase == "withdrawn" else "active"
            required = multi_vtep.build_standalone_multi_vtep_lifecycle_profile().required_forwarding_paths_by_phase[phase_id]
            validate = lambda value: _validate_phase_forwarding_evidence(value, profile_id=profile_id,
                required_paths=required, phase=phase_id, label=label, run_identity=f"run-{profile_id}")
            validate(observed)
            for mutation in ("tunnel", "outer", "vantages", "missingCapture", "encapsulation"):
                with self.subTest(phase=phase, mutation=mutation):
                    bad = copy.deepcopy(observed)
                    path = next(p for p in bad["paths"] if p["expected"]["encapsulation"] == "geneve")
                    if mutation == "tunnel":
                        path["observed"]["nativeTunnel"]["options"]["local_ip"] = "flow"
                    elif mutation == "outer":
                        path["observed"]["packetEvidence"][0]["outerSource"] = "198.18.10.2"
                    elif mutation == "vantages":
                        path["expected"]["requiredCaptureVantages"] = ["ovn-b-vxlan"]
                        path["observed"]["matchedCaptureVantages"] = ["ovn-b-vxlan"]
                    elif mutation == "missingCapture":
                        del bad["packetEvidenceByCapture"]["ovn-a-geneve"]
                    else:
                        path["expected"]["encapsulation"] = "vxlan"
                        path["expected"]["vxlanVNI"] = 1000
                        path["observed"]["nativeTunnel"].update(type="vxlan", options={"local_ip":"flow", "remote_ip":"flow", "key":"flow", "dst_port":"4789"})
                    with self.assertRaises(RuntimeError):
                        validate(bad)

    def test_import_semantics_only_ignores_top_level_time(self):
        from core.suite_cases import _import_state_semantics, _recovery_sibling_semantics
        before = {"Time": "before", "Snapshot": {"Generation": 1}, "Receipts": [{"Generation": 2}]}
        after = {**before, "Time": "after"}
        self.assertEqual(_import_state_semantics(before), _import_state_semantics(after))
        self.assertEqual(_recovery_sibling_semantics({"siblingImportStatus": before}),
                         _recovery_sibling_semantics({"siblingImportStatus": after}))
        for changed in ({**after, "Snapshot": {"Generation": 2}},
                        {**after, "Receipts": []}, {**after, "Error": "failed"}):
            self.assertNotEqual(_import_state_semantics(before), _import_state_semantics(changed))

    def test_restarted_importer_allows_only_completed_diagnostic_reset(self):
        from copy import deepcopy
        from core.suite_cases import require_restarted_import_state, fresh_import_status_ready
        before, after, launch = _recorded_import_recovery_statuses()
        self.assertTrue(before["Withdrawals"])
        self.assertNotEqual(before["Withdrawals"], after["Withdrawals"])
        require_restarted_import_state(before, after, launch_time=launch)
        require_restarted_import_state(before, {**after, "Withdrawals": []}, launch_time=launch)
        require_restarted_import_state(before, {**after, "Withdrawals": before["Withdrawals"]}, launch_time=launch)
        self.assertFalse(fresh_import_status_ready(before, before, launch))
        self.assertFalse(fresh_import_status_ready(after, before, launch + 10))
        for mutation in ("generation", "route", "receipt", "owner", "error", "health", "authority",
                         "missingHistory", "newHistory", "invalidHistory", "stale", "unknown"):
            with self.subTest(mutation=mutation):
                bad = deepcopy(after)
                if mutation == "generation": bad["Snapshot"]["Generation"] += 1
                elif mutation == "route": bad["Snapshot"]["Endpoints"][0]["RemoteVTEP"] = "198.18.10.99"
                elif mutation == "receipt": bad["Receipts"] = []
                elif mutation == "owner": bad["Receipts"][0]["Controller"] = "different"
                elif mutation == "error": bad["Error"] = "failed"
                elif mutation == "health": bad["RecoveryState"] = "RECOVERY_PARTIAL"
                elif mutation == "authority": bad["Snapshot"]["Authoritative"] = False
                elif mutation == "missingHistory": del bad["Withdrawals"]
                elif mutation == "newHistory":
                    bad["Withdrawals"] = deepcopy(before["Withdrawals"])
                    bad["Withdrawals"][0]["Generation"] += 1
                elif mutation == "invalidHistory": bad["Withdrawals"] = [{"Status": "applied", "Retiring": False}]
                elif mutation == "stale": bad["Time"] = before["Time"]
                else: bad["Unexpected"] = True
                with self.assertRaises(RuntimeError):
                    require_restarted_import_state(before, bad, launch_time=launch)

    def test_persisted_recovery_rejects_durable_import_drift_and_sibling_reset(self):
        from copy import deepcopy
        payload = _valid_recovery_payload()
        profile_id = suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
        validate_recovery_observations(payload, profile_id=profile_id)
        for mutation in ("receipt", "generation", "stale", "launch", "siblingHistory"):
            with self.subTest(mutation=mutation):
                bad = deepcopy(payload)
                if mutation == "receipt": bad["importAfter"]["Receipts"][0]["Generation"] += 1
                elif mutation == "generation": bad["importAfter"]["Snapshot"]["Generation"] += 1
                elif mutation == "stale": bad["importAfter"]["Time"] = bad["importBefore"]["Time"]
                elif mutation == "launch": del bad["processAfter"]["exportLaunchTime"]
                else:
                    bad["siblingWitnesses"]["before"]["siblingImportStatus"] = deepcopy(bad["importBefore"])
                    bad["siblingWitnesses"]["after"]["siblingImportStatus"] = deepcopy(bad["importAfter"])
                with self.assertRaises(RuntimeError):
                    validate_recovery_observations(bad, profile_id=profile_id)

    def test_persisted_exporter_recovery_rejects_stale_unhealthy_or_foreign_state(self):
        from copy import deepcopy
        payload = _valid_recovery_payload()
        validate_recovery_observations(payload, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
        for mutation in ("stale", "missing", "dryRun", "pending", "path", "endpoint", "speaker", "desired", "unverified", "launch", "probe"):
            with self.subTest(mutation=mutation):
                bad = deepcopy(payload)
                process = bad["processAfter"]
                after = process["exportStatusAfter"]
                if mutation == "stale": after["Time"] = process["exportStatusBefore"]["Time"]
                elif mutation == "missing": del process["exportStatusBefore"]
                elif mutation == "dryRun": after["Result"]["DryRun"] = True
                elif mutation == "pending":
                    for key in ("ownershipBefore", "ownershipAfter"): bad[key]["pending"] = {"unexpected": True}
                elif mutation == "path": after["Result"]["Applied"][0]["PathUUID"] = "11111111-1111-4111-8111-111111111111"
                elif mutation == "endpoint": after["Result"]["Applied"][0]["Endpoint"]["MACAddress"] = "02:00:00:fb:00:ff"
                elif mutation == "speaker": after["SpeakerProcess"]["PID"] += 1
                elif mutation == "desired": after["Result"]["Desired"] = []
                elif mutation == "unverified": after["Result"]["OwnershipUnverified"] = True
                elif mutation == "probe": bad["runtimeAttestationAfter"]["peerPIDFDProbe"]["descriptor"] = "not-pidfd"
                else: process["exportLaunchTime"] = float("nan")
                with self.assertRaises(RuntimeError):
                    validate_recovery_observations(bad, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)

    def test_persisted_phase_capture_evidence_required(self):
        from core.suite_cases import validate_lifecycle_observations, validate_recovery_observations
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            for phase in ("withdrawn", "restored"):
                payload = _valid_lifecycle_payload(profile_id=profile_id, include_sibling=profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
                payload["forwardingByPhase"][phase]["packetEvidenceByCapture"] = {}
                with self.assertRaisesRegex(RuntimeError, "missing captured packet"):
                    validate_lifecycle_observations(payload, profile_id=profile_id)
        payload = _valid_recovery_payload()
        payload["forwardingEvidence"]["packetEvidenceByCapture"] = {}
        with self.assertRaisesRegex(RuntimeError, "missing captured packet"):
            validate_recovery_observations(payload, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)

    def test_common_icmp_exchange_across_vantages(self):
        from core.suite_cases import _require_common_vantage_pair
        pair = [{"type": 8, "id": 1, "seq": 2}, {"type": 0, "id": 1, "seq": 2}]
        other = [{**p, "seq": 3} for p in pair]
        _require_common_vantage_pair({"a": pair, "b": pair}, ("a", "b"), "path")
        for captures in ({"a": pair, "b": other}, {"a": pair[:1], "b": pair[1:]}, {"a": pair}):
            with self.assertRaisesRegex(RuntimeError, "common ICMP exchange"):
                _require_common_vantage_pair(captures, ("a", "b"), "path")

    def test_persisted_packet_pair_and_tunnel_type(self):
        from core.suite_cases import _validate_forwarding_path_observation
        for encap in ("vxlan", "geneve"):
            path_id = "a-to-b-geneve" if encap == "geneve" else "test"
            path = _base_forwarding_path(path_id, encap)
            self.assertEqual(_validate_forwarding_path_observation(path), path_id)
            path["observed"]["packetEvidence"][1]["seq"] = 999
            with self.assertRaisesRegex(RuntimeError, "correlated ICMP"):
                _validate_forwarding_path_observation(path)
            path["observed"]["packetEvidence"][1]["seq"] = 1
            path["observed"]["nativeTunnel"]["type"] = "wrong"
            with self.assertRaisesRegex(RuntimeError, "encapsulation mismatch"):
                _validate_forwarding_path_observation(path)

    def test_phase_forwarding_engine_uses_selected_paths(self):
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            with self.subTest(profile=profile_id):
                callbacks = _Callbacks(profile_id=profile_id)
                base = callbacks._build_forwarding_profile()
                if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
                    profile = single_vtep.build_standalone_single_vtep_forwarding_profile(CONTROL_PLANE_PHASE_WITHDRAWN)
                else:
                    profile = replace(base, paths=(replace(base.paths[0], observation_phase="withdrawn"),))
                required = tuple(p.path_id for p in profile.paths)
                profile, adapter = callbacks._build_forwarding_adapter(profile)
                result = single_vtep.execute_phase_attributed_forwarding(
                    label="test-withdrawn", phase="withdrawn", forwarding_profile=profile,
                    forwarding_adapter=adapter, required_paths=required)
                self.assertEqual(result["phase"], "withdrawn")
                self.assertEqual({p["pathID"]: p["sourceEndpointID"] for p in result["paths"]},
                                 {p.path_id: p.source_endpoint for p in profile.paths})
                self.assertTrue(all(p["observed"]["packetEvidence"] for p in result["paths"]))
                with self.assertRaisesRegex(RuntimeError, "missing required forwarding path"):
                    single_vtep.execute_phase_attributed_forwarding(
                        label="missing", phase="withdrawn", forwarding_profile=profile,
                        forwarding_adapter=adapter, required_paths=required + ("missing",))

    def _run_profile(self, *, profile_id: str, execute: bool, callbacks: ExecutableCaseCallbacks) -> tuple[dict, dict]:
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            evidence.chmod(0o700)
            (evidence / "artifacts-input.manifest.json").write_text(
                json.dumps({"runIdentity": f"run-{profile_id}"}, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            (evidence / "artifacts-verification-record.json").write_text(
                json.dumps({"runIdentity": f"run-{profile_id}", "status": "verified"}, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            payload = execute_profile_workflow(
                profile_id=profile_id,
                evidence_dir=evidence,
                execute=execute,
                run_identity=f"run-{profile_id}",
                preflight_containers=("ovn",),
                assert_container_ready=lambda _name: None,
                execute_status=(
                    "CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED"
                    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
                    else "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED"
                ),
                case_callbacks=callbacks,
            )
            suite_payload = json.loads((evidence / "suite-evidence-v1.json").read_text(encoding="utf-8"))
            return payload, suite_payload

    def test_both_profiles_use_same_executable_case_mapping(self) -> None:
        callbacks_a = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        callbacks_b = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
        _payload_a, suite_a = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=True,
            callbacks=callbacks_a.build(),
        )
        _payload_b, suite_b = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            execute=True,
            callbacks=callbacks_b.build(),
        )
        self.assertEqual(callbacks_a.control_calls, 1)
        self.assertEqual(callbacks_b.control_calls, 1)
        self.assertEqual(callbacks_a.forwarding_calls, 1)
        self.assertEqual(callbacks_b.forwarding_calls, 1)
        self.assertEqual(callbacks_a.lifecycle_calls, 1)
        self.assertEqual(callbacks_b.lifecycle_calls, 1)
        self.assertEqual(callbacks_a.recovery_calls, 0)
        self.assertEqual(callbacks_b.recovery_calls, 1)
        statuses_a = {item["id"]: item["status"] for item in suite_a["contracts"]}
        statuses_b = {item["id"]: item["status"] for item in suite_b["contracts"]}
        for contract_id in ("TSV2-C001", "TSV2-C002", "TSV2-C003", "TSV2-C004", "TSV2-C005", "TSV2-C006"):
            self.assertEqual(statuses_a[contract_id], "PASSED")
            self.assertEqual(statuses_b[contract_id], "PASSED")

    def test_active_rib_collection_happens_after_active_phase_traffic_priming(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=True,
            callbacks=callbacks.build(),
        )
        first_active_rib_read = next(
            index
            for index, event in enumerate(callbacks.event_log)
            if event == ("read_gobgp_rib", "active")
        )
        first_traffic_priming = next(
            index
            for index, event in enumerate(callbacks.event_log)
            if event[0] == "generate_workload_traffic"
        )
        self.assertLess(first_traffic_priming, first_active_rib_read)

    def test_learning_failure_does_not_prevent_external_fixture_or_active_rib(self):
        from core.suite_cases import _prime_active_phase_learning
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP).build()
        calls = []
        def traffic(path):
            calls.append(path.source_endpoint)
            return {"returncode": 1}
        def strict(*args):
            self.fail("learning must not assert connectivity")
        adapter = replace(callbacks.forwarding_adapter,
                          generate_workload_traffic=traffic,
                          verify_workload_connectivity=strict)
        _prime_active_phase_learning(profile=callbacks.forwarding_profile, adapter=adapter)
        self.assertIn("external", calls[0])
        self.assertEqual(len(calls), len(callbacks.forwarding_profile.paths))

    def test_mutable_result_is_not_self_hashed(self):
        from core.suite_execution import _contract_artifact_identities
        from evidence.suite_acceptance import _validate_persisted_artifacts
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            suite = evidence / "suite-evidence-v1.json"
            suite.write_text("{}")
            result = evidence / "standalone-single-vtep-result.json"
            result.write_text("{}")
            for name in ("artifacts-input.manifest.json", "artifacts-verification-record.json", "active-control-plane.json"):
                (evidence / name).write_text("{}")
            index = _contract_artifact_identities(evidence_dir=evidence, suite_evidence={
                "contracts": [{"evidence": [result.name, "active-control-plane.json"]}]})
            self.assertNotIn(result.name, index)
            doc = {"suiteEvidence": {"path": suite.name,
                   "suiteEvidenceSHA256": hashlib.sha256(suite.read_bytes()).hexdigest(),
                   "evidenceArtifacts": index}}
            result.write_text(json.dumps(doc))
            self.assertEqual(_validate_persisted_artifacts(evidence_dir=evidence, suite_path=suite, result_doc=doc), [])
            (evidence / "active-control-plane.json").write_text("tampered")
            self.assertIn("persisted evidence artifact checksum mismatch: active-control-plane.json",
                          _validate_persisted_artifacts(evidence_dir=evidence, suite_path=suite, result_doc=doc))

    def test_real_policy_field_names_in_lifecycle_adapters(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        for module, endpoint_id, method in ((single_vtep, "single-vtep-local-endpoint", "ovn"),
                                            (multi_vtep, "multi-vtep-local-endpoint-a", "ovn_a")):
            runtime = Mock()
            endpoint = {"endpointID": endpoint_id, "mac": "02:00:00:fa:00:0a", "ip": "10.100.1.10"}
            getattr(runtime, method).return_value = SimpleNamespace(stdout=json.dumps({"endpoints": [endpoint]}))
            adapter = (module.build_standalone_single_vtep_lifecycle_adapter(runtime) if module is single_vtep
                       else module.build_standalone_multi_vtep_lifecycle_adapter(runtime))
            identity = adapter.read_endpoint_identity()
            self.assertEqual(identity["macAddress"], endpoint["mac"])
            self.assertEqual(identity["ipAddress"], endpoint["ip"])

    def test_native_export_receipt_schema_in_both_lifecycle_adapters(self):
        from unittest.mock import Mock
        from copy import deepcopy
        for module, method, speaker in ((single_vtep, "read_export_status", "speaker"),
                                         (multi_vtep, "read_export_status_a", "speaker-a")):
            with self.subTest(speaker=speaker):
                runtime = Mock()
                adapter = (module.build_standalone_single_vtep_lifecycle_adapter(runtime) if module is single_vtep
                           else module.build_standalone_multi_vtep_lifecycle_adapter(runtime))
                receipt = {"PathUUID": "12345678-1234-1234-1234-123456789abc",
                           "Endpoint": {"EndpointID": "local", "MACAddress": "02:00:00:fa:00:0a",
                                        "IPAddresses": ["invalid", "10.100.1.10/24", "10.100.1.11"],
                                        "MACOnly": False}}
                status = {"Result": {"Applied": [receipt]}, "Error": ""}
                getattr(runtime, method).return_value = status
                if module is multi_vtep:
                    runtime.read_export_status_b.return_value = {"Result": {"Applied": []}}
                observed = adapter.read_route_receipts()
                self.assertEqual(observed[0]["endpoint"]["ip"], "10.100.1.10")
                self.assertEqual(observed[0]["speakerID"], speaker)
                self.assertEqual(observed[0]["pathUUID"], receipt["PathUUID"])
                for key, value in (("IPAddresses", None), ("IPAddresses", []),
                                   ("IPAddresses", ["invalid"]), ("IPAddresses", "10.100.1.10"),
                                   ("IPAddresses", [123]), ("MACOnly", True)):
                    bad = deepcopy(status)
                    bad["Result"]["Applied"][0]["Endpoint"][key] = value
                    getattr(runtime, method).return_value = bad
                    with self.assertRaises(RuntimeError):
                        adapter.read_route_receipts()
                bad = deepcopy(status)
                del bad["Result"]["Applied"][0]["Endpoint"]["IPAddresses"]
                getattr(runtime, method).return_value = bad
                with self.assertRaises(RuntimeError):
                    adapter.read_route_receipts()
                getattr(runtime, method).return_value = {"Result": {"Applied": [receipt, receipt]}}
                with self.assertRaises(RuntimeError):
                    adapter.read_route_receipts()

    def test_native_ownership_journal_in_both_lifecycle_adapters(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        from core.suite_cases import _collect_owned_path_ids
        path = "12345678-1234-1234-1234-123456789abc"
        receipt = {"Owned": {"PathUUID": path}, "Incarnation": "synthetic"}
        for module, method in ((single_vtep, "ovn"), (multi_vtep, "ovn_a")):
            runtime = Mock()
            adapter = (module.build_standalone_single_vtep_lifecycle_adapter(runtime) if module is single_vtep
                       else module.build_standalone_multi_vtep_lifecycle_adapter(runtime))
            def read(state):
                getattr(runtime, method).return_value = SimpleNamespace(
                    stdout=json.dumps({"Record": {"State": state}}))
                return adapter.read_ownership_receipts()
            self.assertEqual(_collect_owned_path_ids(read({"Receipts": [receipt]})), {path})
            self.assertEqual(read({"Receipts": None}), [])
            self.assertEqual(read({"Receipts": []}), [])
            for state in ({}, {"Receipts": {}}, {"Receipts": [receipt, receipt]},
                          {"Receipts": [{"owned": {"pathUUID": path}}]},
                          {"Receipts": [{"Owned": {}}]},
                          {"Receipts": [{"Owned": {"PathUUID": "invalid"}}]}):
                with self.subTest(module=module.__name__, state=state), self.assertRaises(RuntimeError):
                    read(state)
        for malformed in ({}, {"owned": {}}, {"pathUUID": None}):
            with self.assertRaises(RuntimeError):
                _collect_owned_path_ids([malformed])

    def test_native_runtime_network_witness_and_recovery_ownership(self):
        from copy import deepcopy
        from unittest.mock import Mock
        from types import SimpleNamespace
        from pathlib import Path
        from core.suite_cases import read_native_runtime_network, read_native_recovery_ownership
        root = Path(__file__).resolve().parents[1]
        fixture = load_projected_fixture("native-runtime-014c6k16.json")
        config = {name: json.loads((root / "infrastructure/standalone_configs" / name).read_text())
                  for name in ("runtime.json", "export.json", "policy.json")}
        status = fixture["status"]
        journal = fixture["journal"]
        def observe(c, st):
            return read_native_runtime_network(c["runtime.json"], c["export.json"], c["policy.json"], st, base=single_vtep.BASE)
        self.assertEqual(observe(config, status), "single-vtep-ext")
        for document, key, value in (("runtime.json", "exporterConfigPath", "/wrong"),
                                     ("runtime.json", "nodeUID", "wrong"),
                                     ("export.json", "Networks", []),
                                     ("export.json", "LocalChassis", "wrong")):
            bad = deepcopy(config)
            bad[document][key] = value
            with self.assertRaises(RuntimeError):
                observe(bad, status)
        bad = deepcopy(status)
        bad["Result"]["Applied"][0]["Endpoint"]["NetworkID"] = "foreign"
        with self.assertRaises(RuntimeError):
            observe(config, bad)
        for module, base, method in ((single_vtep, single_vtep.BASE, "ovn"), (multi_vtep, multi_vtep.BASE_B, "ovn_b")):
            runtime = Mock()
            c = deepcopy(config)
            for key in ("exporterConfigPath", "authorizationPolicyPath"):
                c["runtime.json"][key] = c["runtime.json"][key].replace(single_vtep.BASE, base)
            runtime.read_runtime_json.side_effect = lambda *args: c[args[-1]]
            getattr(runtime, method).return_value = SimpleNamespace(stdout=json.dumps(c["policy.json"]))
            runtime.read_export_status.return_value = status
            runtime.read_export_status_b.return_value = status
            adapter = (module.build_standalone_single_vtep_lifecycle_adapter(runtime) if module is single_vtep
                       else module.build_standalone_multi_vtep_lifecycle_adapter(runtime))
            witness = adapter.read_unrelated_witnesses()
            self.assertEqual(witness["runtimeNetworkID" if module is single_vtep else "speakerBNetworkID"], "single-vtep-ext")
        allowed = {"02:00:00:fa:00:0a", "02:00:00:fa:00:0b"}
        self.assertFalse(read_native_recovery_ownership(journal, allowed_macs=allowed)["foreignOwnershipAdopted"])
        self.assertTrue(read_native_recovery_ownership(journal, allowed_macs=set())["foreignOwnershipAdopted"])
        bad = deepcopy(journal)
        del bad["Record"]["State"]["Receipts"][0]["Owned"]["Endpoint"]
        with self.assertRaises(RuntimeError):
            read_native_recovery_ownership(bad, allowed_macs=allowed)

    def test_readonly_mode_skips_execute_only_cases(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        _payload, suite = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=False,
            callbacks=callbacks.build(),
        )
        self.assertEqual(callbacks.control_calls, 1)
        self.assertEqual(callbacks.forwarding_calls, 0)
        statuses = {item["id"]: item["status"] for item in suite["contracts"]}
        self.assertEqual(statuses["TSV2-C004"], "NOT_EXECUTED")

    def test_missing_packet_observations_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload["paths"][0]["packetEvidence"] = []
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_incorrect_tunnel_endpoints_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload["paths"][0]["tunnel"]["destination"] = ""
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_incorrect_encapsulation_fails(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload["paths"][0]["encapsulation"] = "icmp"
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_missing_counter_advances_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload["paths"][0]["counters"]["after"]["rx"] = payload["paths"][0]["counters"]["before"]["rx"]
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_missing_independent_route_observations_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload["activeControlPlane"]["importStatusBySpeaker"] = {}
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_missing_owned_state_observations_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "forwarding":
                payload.pop("ownedState", None)
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_missing_survivor_evidence_fails(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "lifecycle":
                payload["survivorEvidence"] = []
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_missing_required_sibling_evidence_fails(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "lifecycle":
                payload["siblingEvidence"] = []
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_invalid_endpoint_identity_transition_fails(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "lifecycle":
                payload["readdedUUID"] = payload["withdrawnUUID"]
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_incomplete_recovery_observations_fail(self) -> None:
        def mutate(kind: str, payload: dict) -> dict:
            if kind == "recovery":
                payload["newPid"] = ""
            return payload

        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP, mutate=mutate)
        with self.assertRaisesRegex(RuntimeError, "mandatory executable cases failed"):
            self._run_profile(
                profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                execute=True,
                callbacks=callbacks.build(),
            )

    def test_persisted_cleanup_finalization_for_both_profiles(self):
        from evidence.suite_acceptance import update_cleanup_acceptance
        from core.suite_execution import _profile_result_file
        for profile in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                run = f"run-{profile}"
                cleanup = _valid_independent_cleanup_observation(profile_id=profile, run_identity=run)
                scope = cleanup["profileScope"]
                def persist(name, payload):
                    (root / name).write_text(json.dumps(payload))
                persist("artifacts-input.manifest.json", {"source": {"commit": "a" * 40, "archiveSHA256": "b" * 64}})
                persist("artifacts-verification-record.json", {"runIdentity": run, "status": "verified"})
                persist("attempt-reservation.json", {"runID": run, "profile": scope})
                persist("standalone-single-vtep-ownership.json" if profile == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP else "standalone-multi-vtep-ownership.json", {"runID": run, "scope": scope})
                callbacks = _Callbacks(profile_id=profile).build()
                # Existing synthetic case adapters supply observations; persist their outputs.
                for name in ("control_plane_adapter", "owned_state_adapter", "forwarding_adapter", "lifecycle_adapter", "recovery_adapter"):
                    adapter = getattr(callbacks, name, None)
                    if adapter is not None and hasattr(adapter, "persist_observation"):
                        callbacks = replace(callbacks, **{name: replace(adapter, persist_observation=persist)})
                def persist_case(name, callback):
                    def run_case():
                        payload = callback()
                        persist(name, payload)
                        return payload
                    return run_case
                callbacks = replace(callbacks, lifecycle=persist_case("lifecycle.json", callbacks.lifecycle),
                                    recovery=persist_case("restart.json", callbacks.recovery) if callbacks.recovery else None)
                result = execute_profile_workflow(profile_id=profile, evidence_dir=root, execute=True, run_identity=run, preflight_containers=(), assert_container_ready=lambda _: None, execute_status="OBSERVED", case_callbacks=callbacks)
                self.assertEqual(result["finalAcceptance"], "INCOMPLETE")
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")
                persist("cleanup-observations-v1.json", cleanup)
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertEqual(verdict["finalAcceptance"], "PASS", verdict)
                self.assertEqual(json.loads((root / _profile_result_file(profile)).read_text())["finalAcceptance"], "PASS")
                # Missing or tampered mandatory evidence cannot be accepted.
                lifecycle = root / "lifecycle.json"
                original = lifecycle.read_bytes()
                lifecycle.unlink()
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")
                lifecycle.write_bytes(original + b" ")
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")
                lifecycle.write_bytes(original)
                # Even a correctly rehashed artifact must agree with the inline case.
                import hashlib
                result_path = root / _profile_result_file(profile)
                envelope = json.loads(result_path.read_text())
                changed = json.loads(original)
                changed["unexpectedEvidenceField"] = "changed"
                persist("lifecycle.json", changed)
                envelope["suiteEvidence"]["evidenceArtifacts"]["lifecycle.json"]["sha256"] = hashlib.sha256(lifecycle.read_bytes()).hexdigest()
                persist(result_path.name, envelope)
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")
                self.assertTrue(any("persisted case observations differ" in i for i in verdict["issues"]), verdict)
                lifecycle.write_bytes(original)
                envelope["suiteEvidence"]["evidenceArtifacts"]["lifecycle.json"]["sha256"] = hashlib.sha256(original).hexdigest()
                persist(result_path.name, envelope)
                persist("cleanup-observations-v1.json", dict(cleanup, postDestroyOwnedInventoryAbsent=False))
                verdict = update_cleanup_acceptance(profile_id=profile, evidence_dir=root, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")

    def test_authoritative_acceptance_passes_for_valid_single_vtep_and_multi_vtep_evidence(self) -> None:
        runner = SuiteRunner()
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            with self.subTest(profile_id=profile_id):
                callbacks = _Callbacks(profile_id=profile_id)
                _payload, suite = self._run_profile(
                    profile_id=profile_id,
                    execute=True,
                    callbacks=callbacks.build(),
                )
                verdict = runner.validate_evidence(
                    profile_id=profile_id,
                    evidence=suite,
                    cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
                    expected_run_identity=f"run-{profile_id}",
                    expected_execution_phase="EXECUTE",
                    expected_source_snapshot=suite.get("sourceSnapshot"),
                    expected_artifact_identity=suite.get("artifactIdentity"),
                    independent_cleanup_observation=_valid_independent_cleanup_observation(
                        profile_id=profile_id,
                        run_identity=f"run-{profile_id}",
                    ),
                )
                self.assertEqual(verdict["executionEvidenceStatus"], "VALID_COMPLETE")
                self.assertEqual(verdict["finalAcceptance"], "PASS")
                self.assertEqual(verdict["issues"], [])

    def test_authoritative_acceptance_rejects_rebound_context_from_other_run_in_every_phase(self):
        import copy
        profile_id = suite_contracts.PROFILE_STANDALONE_MULTI_VTEP
        run = f"run-{profile_id}"
        _payload, suite = self._run_profile(profile_id=profile_id, execute=True,
                                           callbacks=_Callbacks(profile_id=profile_id).build())
        for contract_id, nested in (("TSV2-C004", ()), ("TSV2-C007", ("forwardingByPhase", "withdrawn")),
                                    ("TSV2-C007", ("forwardingByPhase", "restored")),
                                    ("TSV2-C104", ("forwardingEvidence",))):
            with self.subTest(contract=contract_id, nested=nested):
                bad = copy.deepcopy(suite)
                contract = next(c for c in bad["contracts"] if c["id"] == contract_id)
                observation = contract["observations"]
                for field in nested:
                    observation = observation[field]
                for vantage, capture in observation["packetEvidenceByCapture"].items():
                    receipt = capture["geneveContextReceipt"]
                    # Even a complete, internally rehashed set from a different run
                    # cannot satisfy the independently expected run identity.
                    observation["packetEvidenceByCapture"][vantage] = multi_vtep.bind_multi_vtep_geneve_context(
                        capture, run_identity="old-run", phase=receipt["phase"], label=receipt["captureLabel"],
                        vantage_id=vantage, pcap_path=capture["pcapPath"])
                verdict = SuiteRunner().validate_evidence(
                    profile_id=profile_id, evidence=bad, cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
                    expected_run_identity=run, expected_execution_phase="EXECUTE",
                    expected_source_snapshot=suite["sourceSnapshot"], expected_artifact_identity=suite["artifactIdentity"],
                    independent_cleanup_observation=_valid_independent_cleanup_observation(profile_id=profile_id, run_identity=run))
                self.assertEqual(verdict["executionEvidenceStatus"], "INVALID_EVIDENCE")
                self.assertNotEqual(verdict["finalAcceptance"], "PASS")
                self.assertTrue(any(f"semantic validation failed for {contract_id}: Geneve context binding mismatch" in issue
                                    for issue in verdict["issues"]), verdict)

    def test_collection_rejects_context_drift_across_vantages_and_from_profile(self):
        from unit.test_packet_replay import _geneve_context
        for affected, message in (({"ovn-b-geneve"}, "Geneve context differs across capture vantages"),
                                  (set(multi_vtep.MULTI_VTEP_CAPTURE_TARGETS), "Geneve SBDB tunnel key changed during capture")):
            with self.subTest(vantages=affected):
                callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
                profile, adapter = callbacks._build_forwarding_adapter(callbacks._build_forwarding_profile())
                original = adapter.read_captured_packet_data
                def changed(handle):
                    capture = original(handle)
                    if handle["vantageID"] in affected:
                        receipt = capture["geneveContextReceipt"]
                        capture = multi_vtep.bind_multi_vtep_geneve_context(
                            {**capture, "geneveSBDBContext": _geneve_context(key=101)},
                            run_identity=receipt["runIdentity"], phase=receipt["phase"], label=receipt["captureLabel"],
                            vantage_id=receipt["vantageID"], pcap_path=capture["pcapPath"])
                    return capture
                with self.assertRaisesRegex(RuntimeError, message):
                    multi_vtep.execute_phase_attributed_forwarding(label="baseline", phase="active", forwarding_profile=profile,
                        forwarding_adapter=replace(adapter, read_captured_packet_data=changed),
                        required_paths=tuple(p.path_id for p in profile.paths))

    def test_authoritative_acceptance_rejects_self_reported_cleanup_without_independent_observation(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        _payload, suite = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=True,
            callbacks=callbacks.build(),
        )
        for contract in suite["contracts"]:
            if contract["id"] == "TSV2-C010":
                contract["observations"] = _valid_independent_cleanup_observation(
                    profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                    run_identity=f"run-{suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP}",
                )
                break
        verdict = SuiteRunner().validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            evidence=suite,
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
            expected_run_identity=f"run-{suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP}",
            expected_execution_phase="EXECUTE",
            expected_source_snapshot=suite.get("sourceSnapshot"),
            expected_artifact_identity=suite.get("artifactIdentity"),
        )
        self.assertEqual(verdict["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertEqual(verdict["finalAcceptance"], "INCOMPLETE")
        self.assertTrue(
            any("independent cleanup observations are required" in issue for issue in verdict["issues"])
        )

    def test_authoritative_acceptance_rejects_stale_run_identity(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        _payload, suite = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=True,
            callbacks=callbacks.build(),
        )
        verdict = SuiteRunner().validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            evidence=suite,
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
            expected_run_identity="stale-run-id",
            expected_execution_phase="EXECUTE",
            expected_source_snapshot=suite.get("sourceSnapshot"),
            expected_artifact_identity=suite.get("artifactIdentity"),
        )
        self.assertEqual(verdict["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertEqual(verdict["finalAcceptance"], "INCOMPLETE")
        self.assertTrue(any("stale evidence run identity mismatch" in issue for issue in verdict["issues"]))

    def test_recreated_port_binding_requires_unique_up_expected_chassis(self):
        from types import SimpleNamespace
        chassis = "11111111-1111-4111-8111-111111111111"
        binding = "22222222-2222-4222-8222-222222222222"
        def query(*args):
            self.assertIn("up=true", args)
            self.assertIn(f"chassis={chassis}", args)
            self.assertIn("logical_port=selected", args)
            return SimpleNamespace(stdout=binding)
        self.assertTrue(recreated_port_binding_ready(query, "selected", chassis))
        self.assertFalse(recreated_port_binding_ready(lambda *a: SimpleNamespace(stdout=""), "selected", chassis))
        for raw in ("invalid", binding + "\n" + binding):
            with self.assertRaises(RuntimeError):
                recreated_port_binding_ready(lambda *a: SimpleNamespace(stdout=raw), "selected", chassis)

    def test_persisted_lifecycle_requires_profile_paths_and_imports(self):
        for profile in (single_vtep.build_standalone_single_vtep_lifecycle_profile(), multi_vtep.build_standalone_multi_vtep_lifecycle_profile()):
            for phase in ("withdrawn", "restored"):
                for defect in ("path", "import", "route"):
                    with self.subTest(profile=profile.profile_id, phase=phase, defect=defect):
                        payload = _valid_lifecycle_payload(profile_id=profile.profile_id, include_sibling=bool(profile.sibling_route_ids))
                        validate_lifecycle_observations(payload, profile_id=profile.profile_id)
                        checks = payload["controlPlaneByPhase"][phase]["routeChecks"]
                        if defect == "path":
                            payload["forwardingByPhase"][phase]["observations"].pop()
                        elif defect == "import":
                            checks[profile.imported_route_ids[0]]["importReceipt"] = {}
                        else:
                            checks.pop(profile.survivor_route_ids[0])
                        with self.assertRaises(RuntimeError):
                            validate_lifecycle_observations(payload, profile_id=profile.profile_id)

    def test_recovery_rejects_self_declared_witnesses_and_dead_sibling(self):
        from copy import deepcopy
        from core.suite_cases import validate_recovery_observations
        for mutation in ("missing", "dead"):
            payload = deepcopy(_valid_recovery_payload())
            if mutation == "missing":
                payload["mandatorySiblingWitnessIDs"] = []
            else:
                for phase in ("before", "after"):
                    payload["siblingWitnesses"][phase]["siblingRunning"] = False
            with self.assertRaises(RuntimeError):
                validate_recovery_observations(payload, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)

    def test_fresh_export_status_requires_new_healthy_owned_result(self):
        from copy import deepcopy
        path = "11111111-1111-4111-8111-111111111111"
        old = {"Time": "2026-12-10T00:00:00Z"}
        status = {"Time": "2026-12-10T00:00:02Z", "Error": "", "Result": {
            "RecoveryState": "RUNNING", "OwnershipUnverified": False, "DryRun": False,
            "Applied": [{"PathUUID": path, "Endpoint": {"EndpointID": "endpoint",
                "MACAddress": "02:00:00:fb:00:0a", "IPAddresses": ["10.200.1.10"], "MACOnly": False}}]}}
        launch = 1796860801
        ready = multi_vtep.fresh_export_status_ready
        self.assertTrue(ready(status, old, launch, [path]))
        for field, value in (("RecoveryState", "RECOVERY_BLOCKED"), ("OwnershipUnverified", True),
                             ("DryRun", True), ("Applied", [])):
            broken = deepcopy(status)
            broken["Result"][field] = value
            self.assertFalse(ready(broken, old, launch, [path]))
        self.assertFalse(ready(status, status, launch, [path]))
        self.assertFalse(ready(status, old, launch + 10, [path]))
        self.assertFalse(ready(status, old, launch, []))

    def test_recovery_adapter_never_launches_while_old_process_alive(self):
        from unittest.mock import Mock, patch
        from types import SimpleNamespace
        runtime = Mock()
        def query(*args, **kwargs):
            if args[0] == "cat" and args[1].endswith("agent.pid"):
                return SimpleNamespace(stdout="100", returncode=0)
            if args[0] == "cat" and args[1] == "/proc/100/stat":
                return SimpleNamespace(stdout="100 (agent) S " + "0 " * 18 + "1000", returncode=0)
            if args[0] == "readlink":
                return SimpleNamespace(stdout="/usr/local/bin/evpn_node_agent", returncode=0)
            return SimpleNamespace(stdout="", returncode=0)
        runtime.ovn_a.side_effect = query
        with patch.object(multi_vtep.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "replacement prohibited"):
                multi_vtep.build_standalone_multi_vtep_recovery_adapter(runtime).restart_node_agent()
        self.assertFalse(any("echo $!" in str(call) for call in runtime.ovn_a.call_args_list))

    def test_persisted_recovery_requires_paths_and_runtime_correlation(self):
        for defect in ("path", "pid", "identity"):
            with self.subTest(defect=defect):
                payload = _valid_recovery_payload()
                validate_recovery_observations(payload, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
                if defect == "path":
                    payload["restoredForwarding"].pop()
                elif defect == "pid":
                    payload["runtimeAttestationAfter"]["processPID"] = "999"
                else:
                    payload["runtimeAttestationAfter"]["runtimeNodeUID"] = "different"
                with self.assertRaises(RuntimeError):
                    validate_recovery_observations(payload, profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)

    def test_persisted_lifecycle_rejects_lost_survivor_ownership(self) -> None:
        survivor = {"pathUUID": "55555555-5555-4555-8555-555555555555"}
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            for phase in ("withdrawn", "restored"):
                with self.subTest(profile=profile_id, phase=phase):
                    payload = _valid_lifecycle_payload(
                        profile_id=profile_id, include_sibling=profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
                    for receipts in payload["ownershipReceiptsByPhase"].values():
                        receipts.append(dict(survivor))
                    validate_lifecycle_observations(payload, profile_id=profile_id)
                    payload["ownershipReceiptsByPhase"][phase].remove(survivor)
                    with self.assertRaisesRegex(RuntimeError, "survivor ownership receipts"):
                        validate_lifecycle_observations(payload, profile_id=profile_id)

    def test_authoritative_acceptance_rejects_status_only_lifecycle_record(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)
        _payload, suite = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=True,
            callbacks=callbacks.build(),
        )
        for contract in suite["contracts"]:
            if contract["id"] == "TSV2-C007":
                contract["observations"] = {"status": "PASS"}
                break
        verdict = SuiteRunner().validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            evidence=suite,
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
            expected_run_identity=f"run-{suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP}",
            expected_execution_phase="EXECUTE",
            expected_source_snapshot=suite.get("sourceSnapshot"),
            expected_artifact_identity=suite.get("artifactIdentity"),
        )
        self.assertEqual(verdict["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertTrue(any("semantic validation failed for TSV2-C007" in issue for issue in verdict["issues"]))

    def test_authoritative_acceptance_rejects_duplicate_conflicting_contract_outcomes(self) -> None:
        callbacks = _Callbacks(profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
        _payload, suite = self._run_profile(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            execute=True,
            callbacks=callbacks.build(),
        )
        conflicting = dict(suite["contracts"][0])
        conflicting["status"] = "FAILED"
        suite["contracts"].append(conflicting)
        verdict = SuiteRunner().validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            evidence=suite,
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
            expected_run_identity=f"run-{suite_contracts.PROFILE_STANDALONE_MULTI_VTEP}",
            expected_execution_phase="EXECUTE",
            expected_source_snapshot=suite.get("sourceSnapshot"),
            expected_artifact_identity=suite.get("artifactIdentity"),
        )
        self.assertEqual(verdict["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertTrue(any("conflicting duplicate contract outcome" in issue for issue in verdict["issues"]))


class CommonLifecycleAndRecoveryBehaviorTests(unittest.TestCase):
    @staticmethod
    def _build_lifecycle_fixture(*, include_sibling: bool) -> tuple[LifecycleProfile, LifecyclePrimitiveAdapter, dict]:
        state = {
            "policy_revision": 10,
            "attachment_generation": 2,
            "recreated": False,
            "withdrawn_uuid": "11111111-1111-4111-8111-111111111111",
            "readded_uuid": "22222222-2222-4222-8222-222222222222",
            "lsp_uuid_before": "33333333-3333-4333-8333-333333333333",
            "lsp_uuid_after": "44444444-4444-4444-8444-444444444444",
            "route_receipts": [
                {
                    "pathUUID": "11111111-1111-4111-8111-111111111111",
                    "speakerID": "speaker-a",
                    "chassisID": "speaker-a",
                    "endpoint": {"id": "endpoint-a", "mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"},
                },
                {
                    "pathUUID": "55555555-5555-4555-8555-555555555555",
                    "speakerID": "speaker-a",
                    "chassisID": "speaker-a",
                    "endpoint": {"id": "endpoint-survivor", "mac": "02:00:00:aa:00:02", "ip": "10.10.0.11"},
                },
            ],
            "ownership_receipts": [{"owned": {"pathUUID": "11111111-1111-4111-8111-111111111111"}}],
            "forwarding": {
                CONTROL_PLANE_PHASE_WITHDRAWN: ["withdrawn-forwarding"],
                CONTROL_PLANE_PHASE_ACTIVE: ["active-forwarding"],
            },
            "unrelated_before": {"marker": "stable"},
            "unrelated_after": {"marker": "stable"},
            "drop_survivor_on_withdraw": False,
            "drop_sibling_on_withdraw": False,
            "drop_selected_on_restore": False,
            "keep_selected_receipt_on_withdraw": False,
            "keep_selected_ownership_on_withdraw": False,
            "reuse_route_identity": False,
            "stale_generation_after_restore": False,
            "bad_policy_progression": False,
            "wrong_endpoint_withdrawal": False,
            "malformed_route_receipts": False,
        }
        if include_sibling:
            state["route_receipts"].append(
                {
                    "pathUUID": "66666666-6666-4666-8666-666666666666",
                    "speakerID": "speaker-b",
                    "chassisID": "speaker-b",
                    "endpoint": {"id": "endpoint-sibling", "mac": "02:00:00:aa:00:03", "ip": "10.10.0.20"},
                }
            )

        profile = LifecycleProfile(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP if include_sibling else suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            selected_endpoint=LifecycleEndpointDescriptor(
                endpoint_id="endpoint-a",
                endpoint_mac="02:00:00:aa:00:01",
                endpoint_ip="10.10.0.10",
                route_speaker_id="speaker-a",
                route_chassis_id="speaker-a",
            ),
            selected_route_id="selected-route",
            survivor_route_ids=("survivor-route",),
            sibling_route_ids=("sibling-route",) if include_sibling else (),
            unrelated_witness_ids=("marker",),
            required_forwarding_paths_by_phase={
                CONTROL_PLANE_PHASE_WITHDRAWN: ("withdrawn-forwarding",),
                CONTROL_PLANE_PHASE_ACTIVE: ("active-forwarding",),
            },
            policy_contract=LifecyclePolicyContract(),
        )

        def read_endpoint_identity() -> Mapping[str, Any]:
            return {
                "endpointID": "endpoint-a",
                "macAddress": "02:00:00:aa:00:01",
                "ipAddress": "10.10.0.10",
                "attachmentID": "attachment-a",
                "logicalSwitchPort": "lsp-endpoint-a",
                "logicalSwitchPortUUID": (
                    state["lsp_uuid_after"] if state["recreated"] else state["lsp_uuid_before"]
                ),
            }

        def read_attachment_generation() -> int:
            return int(state["attachment_generation"])

        def read_policy_revision() -> int:
            return int(state["policy_revision"])

        def read_route_receipts() -> list[Mapping[str, Any]]:
            if state["malformed_route_receipts"]:
                return [{"pathUUID": "", "endpoint": {"id": "", "mac": "", "ip": ""}}]
            return json.loads(json.dumps(state["route_receipts"]))

        def read_ownership_receipts() -> list[Mapping[str, Any]]:
            return json.loads(json.dumps(state["ownership_receipts"]))

        def read_control_plane(phase: str) -> Mapping[str, Any]:
            survivor = {
                "gobgp": {"mac": "02:00:00:aa:00:02", "ip": "10.10.0.11"},
                "speaker": "speaker-a",
                "chassis": "speaker-a",
            }
            sibling = {
                "gobgp": {"mac": "02:00:00:aa:00:03", "ip": "10.10.0.20"},
                "speaker": "speaker-b",
                "chassis": "speaker-b",
            }
            selected = {
                "gobgp": {"mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"},
                "speaker": "speaker-a",
                "chassis": "speaker-a",
            }
            if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
                checks: dict[str, Any] = {}
                if not state["drop_survivor_on_withdraw"]:
                    checks["survivor-route"] = survivor
                if include_sibling and not state["drop_sibling_on_withdraw"]:
                    checks["sibling-route"] = sibling
                return {
                    "phase": phase,
                    "routeChecks": checks,
                    "routeAbsenceChecks": {"selected-route": not state["keep_selected_receipt_on_withdraw"]},
                }
            checks = {"survivor-route": survivor}
            if include_sibling:
                checks["sibling-route"] = sibling
            if not (state["recreated"] and state["drop_selected_on_restore"]):
                checks["selected-route"] = selected
            return {"phase": phase, "routeChecks": checks, "routeAbsenceChecks": {}}

        def read_owned_state(phase: str) -> Mapping[str, Any]:
            return {"status": "PASS", "phase": phase}

        def read_forwarding(phase: str) -> Mapping[str, Any]:
            path_ids = list(state["forwarding"].get(phase, []))
            source = "endpoint-survivor" if phase == CONTROL_PLANE_PHASE_WITHDRAWN else "endpoint-a"
            observations = [
                {"pathID": path_id, "sourceEndpointID": source, "trafficEvidence": {"ok": True}}
                for path_id in path_ids
            ]
            return {"observations": observations, "observedPathIDs": path_ids}

        def read_unrelated_witnesses() -> Mapping[str, Any]:
            return dict(state["unrelated_after"] if state["recreated"] else state["unrelated_before"])

        def remove_selected_endpoint(revision: int) -> None:
            state["policy_revision"] = revision - 1 if state["bad_policy_progression"] else revision
            if state["wrong_endpoint_withdrawal"]:
                state["route_receipts"] = [
                    item for item in state["route_receipts"]
                    if item.get("pathUUID") != "55555555-5555-4555-8555-555555555555"
                ]
            elif not state["keep_selected_receipt_on_withdraw"]:
                state["route_receipts"] = [
                    item for item in state["route_receipts"]
                    if item.get("pathUUID") != "11111111-1111-4111-8111-111111111111"
                ]
            if not state["keep_selected_ownership_on_withdraw"]:
                state["ownership_receipts"] = [
                    item for item in state["ownership_receipts"]
                    if (item.get("owned") or {}).get("pathUUID") != "11111111-1111-4111-8111-111111111111"
                ]

        def recreate_selected_endpoint(revision: int, generation: int) -> Mapping[str, Any]:
            state["recreated"] = True
            state["policy_revision"] = revision
            state["attachment_generation"] = generation - 1 if state["stale_generation_after_restore"] else generation
            path_uuid = state["withdrawn_uuid"] if state["reuse_route_identity"] else state["readded_uuid"]
            state["route_receipts"] = [item for item in state["route_receipts"] if item.get("endpoint", {}).get("id") != "endpoint-a"]
            state["route_receipts"].append(
                {
                    "pathUUID": path_uuid,
                    "speakerID": "speaker-a",
                    "chassisID": "speaker-a",
                    "endpoint": {"id": "endpoint-a", "mac": "02:00:00:aa:00:01", "ip": "10.10.0.10"},
                }
            )
            state["ownership_receipts"] = [{"owned": {"pathUUID": path_uuid}}]
            return read_endpoint_identity()

        adapter = LifecyclePrimitiveAdapter(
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
            persist_observation=lambda _name, _payload: None,
        )
        return profile, adapter, state

    @staticmethod
    def _build_recovery_fixture() -> tuple[RecoveryProfile, RecoveryPrimitiveAdapter, dict]:
        import_before, import_after, launch = _recorded_import_recovery_statuses()
        state = {
            "process_before": {"pid": "100", "startTime": "1000", "executable": "/usr/local/bin/evpn_node_agent"},
            "process_after": {"pid": "101", "startTime": "2000", "executable": "/usr/local/bin/evpn_node_agent", "exportLaunchTime": launch},
            "runtime_before": {
                "peerPIDFDReady": True,
                "processPID": "100",
                "processStartTime": "1000",
                "binaryPath": "/usr/local/bin/evpn_node_agent",
                "runtimeLocalChassis": "chassis-a",
                "runtimeNetworkID": "net-a",
                "runtimeNodeUID": "node-a",
                "runtimeInstallationUID": "inst-a",
            },
            "runtime_after": {
                "peerPIDFDReady": True,
                "processPID": "101",
                "processStartTime": "2000",
                "binaryPath": "/usr/local/bin/evpn_node_agent",
                "runtimeLocalChassis": "chassis-a",
                "runtimeNetworkID": "net-a",
                "runtimeNodeUID": "node-a",
                "runtimeInstallationUID": "inst-a",
            },
            "speaker_before": {"peer": "198.18.10.4", "sessionReady": True, "evpnFamilyReady": True},
            "speaker_after": {"peer": "198.18.10.4", "sessionReady": True, "evpnFamilyReady": True},
            "ownership_before": {"foreignOwnershipAdopted": False},
            "ownership_after": {"foreignOwnershipAdopted": False},
            "import_before": import_before,
            "import_after": import_after,
            "forwarding_paths": ["forwarding-a", "forwarding-b"],
            "sibling_before": {"sibling": "same"},
            "sibling_after": {"sibling": "same"},
            "unrelated_before": {"unrelated": "same"},
            "unrelated_after": {"unrelated": "same"},
            "restart_failed": False,
            "restarted": False,
        }

        profile = RecoveryProfile(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            selected_chassis_key="speaker-a",
            required_forwarding_paths=("forwarding-a", "forwarding-b"),
            sibling_witness_ids=("sibling",),
            unrelated_witness_ids=("unrelated",),
            expected_process_binary="/usr/local/bin/evpn_node_agent",
        )

        def read_process_identity() -> Mapping[str, Any]:
            return dict(state["process_before"])

        def read_runtime_attestation() -> Mapping[str, Any]:
            return dict(state["runtime_after"] if state["restarted"] else state["runtime_before"])

        def read_speaker_state() -> Mapping[str, Any]:
            return dict(state["speaker_after"] if state["restarted"] else state["speaker_before"])

        def read_ownership_state() -> Mapping[str, Any]:
            return dict(state["ownership_after"] if state["restarted"] else state["ownership_before"])

        def read_import_state() -> Mapping[str, Any]:
            return dict(state["import_after"] if state["restarted"] else state["import_before"])

        def read_control_plane(_phase: str) -> Mapping[str, Any]:
            return {"routeChecks": {"selected": {"ok": True}}}

        def read_forwarding() -> Mapping[str, Any]:
            observations = [
                {"pathID": path_id, "sourceEndpointID": "endpoint-a", "trafficEvidence": {"ok": True}}
                for path_id in state["forwarding_paths"]
            ]
            return {"observations": observations, "observedPathIDs": list(state["forwarding_paths"])}

        def read_sibling_witnesses() -> Mapping[str, Any]:
            return dict(state["sibling_after"] if state["restarted"] else state["sibling_before"])

        def read_unrelated_witnesses() -> Mapping[str, Any]:
            return dict(state["unrelated_after"] if state["restarted"] else state["unrelated_before"])

        def restart_node_agent() -> None:
            state["restarted"] = True

        def wait_for_process_replacement(_before: Mapping[str, Any]) -> Mapping[str, Any]:
            if state["restart_failed"]:
                return dict(state["process_before"])
            return dict(state["process_after"])

        adapter = RecoveryPrimitiveAdapter(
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
            persist_observation=lambda _name, _payload: None,
        )
        return profile, adapter, state

    def test_semantic_lifecycle_and_recovery_follow_real_callback_order(self):
        import contextlib
        import io
        from core.execution_events import EventStream
        from core.semantic_steps import semantic_scope
        from unit.test_execution_events import records
        for sibling in (False, True):
            profile, adapter, _ = self._build_lifecycle_fixture(include_sibling=sibling)
            stream = io.StringIO()
            with contextlib.redirect_stderr(stream), semantic_scope(
                    EventStream(profile.profile_id, "offline-test"), phase="execute"):
                execute_common_lifecycle_test(profile=profile, adapter=adapter)
            actual = [event["stepId"] for event in records(stream) if event["eventId"] == "V2.STEP.START"]
            self.assertEqual(actual, ["ENDPOINT.REMOVE", "ENDPOINT.WITHDRAW_RIB",
                "ENDPOINT.WITHDRAW_STATE", "ENDPOINT.SURVIVOR", "ENDPOINT.WITHDRAW_WITNESSES",
                "ENDPOINT.RECREATE", "ENDPOINT.RESTORE_RIB", "ENDPOINT.RESTORE_PACKETS",
                "ENDPOINT.RESTORE_STATE", "ENDPOINT.RESTORE_WITNESSES"])
        profile, adapter, _ = self._build_recovery_fixture()
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream), semantic_scope(
                EventStream(profile.profile_id, "offline-test"), phase="execute"):
            execute_common_recovery_test(profile=profile, adapter=adapter)
        self.assertEqual([event["stepId"] for event in records(stream) if event["eventId"] == "V2.STEP.START"],
            ["RECOVERY.RESTART", "RECOVERY.PROCESS", "RECOVERY.ATTEST", "RECOVERY.SPEAKER",
             "RECOVERY.IMPORT", "RECOVERY.RIB", "RECOVERY.PACKETS", "RECOVERY.SIBLING"])

    def test_failed_withdrawal_does_not_create_restore_events(self):
        import contextlib
        import io
        from core.execution_events import EventStream
        from core.semantic_steps import semantic_scope
        from unit.test_execution_events import records
        profile, adapter, state = self._build_lifecycle_fixture(include_sibling=True)
        state["keep_selected_receipt_on_withdraw"] = True
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream), semantic_scope(
                EventStream(profile.profile_id, "offline-test"), phase="execute"):
            with self.assertRaisesRegex(RuntimeError, "selected route receipt was not withdrawn"):
                execute_common_lifecycle_test(profile=profile, adapter=adapter)
        self.assertEqual([event["stepId"] for event in records(stream) if event["eventId"] == "V2.STEP.START"],
                         ["ENDPOINT.REMOVE"])

    def test_common_lifecycle_negative_coverage(self) -> None:
        cases = [
            ("wrong endpoint withdrawal", {"wrong_endpoint_withdrawal": True}, "selected route receipt was not withdrawn"),
            ("missing route withdrawal", {"keep_selected_receipt_on_withdraw": True}, "selected route receipt was not withdrawn"),
            ("stale ownership receipts", {"keep_selected_ownership_on_withdraw": True}, "stale selected ownership receipt remained"),
            ("survivor advertisement loss", {"drop_survivor_on_withdraw": True}, "survivor route was lost"),
            ("sibling state modification", {"drop_sibling_on_withdraw": True}, "sibling route was lost"),
            ("missing attributed forwarding", {"forwarding": {CONTROL_PLANE_PHASE_WITHDRAWN: [], CONTROL_PLANE_PHASE_ACTIVE: ["active-forwarding"]}}, "forwarding observations are missing"),
            ("reused endpoint identity", {"reuse_route_identity": True}, "route identity was reused"),
            ("stale attachment generation", {"stale_generation_after_restore": True}, "attachment generation did not progress"),
            ("incorrect policy revision progression", {"bad_policy_progression": True}, "policy revision did not progress"),
            ("missing restored advertisement", {"drop_selected_on_restore": True}, "selected route was not restored"),
            ("unrelated-state modification", {"unrelated_after": {"marker": "changed"}}, "unrelated-state witness observations changed"),
            ("malformed mandatory observation", {"malformed_route_receipts": True}, "route receipt pathUUID is missing"),
        ]
        for name, updates, expected in cases:
            with self.subTest(name=name):
                profile, adapter, state = self._build_lifecycle_fixture(include_sibling=True)
                state.update(updates)
                with self.assertRaisesRegex(RuntimeError, expected):
                    execute_common_lifecycle_test(profile=profile, adapter=adapter)

    def test_live_recovery_accepts_diagnostic_reset_but_not_current_state_drift(self) -> None:
        from copy import deepcopy
        profile, adapter, state = self._build_recovery_fixture()
        result = execute_common_recovery_test(profile=profile, adapter=adapter)
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["importBefore"]["Withdrawals"])
        self.assertIsNone(result["importAfter"]["Withdrawals"])
        profile, adapter, state = self._build_recovery_fixture()
        state["import_after"] = deepcopy(state["import_after"])
        state["import_after"]["Receipts"][0]["Incarnation"] += 1
        with self.assertRaisesRegex(RuntimeError, "import-state observation changed"):
            execute_common_recovery_test(profile=profile, adapter=adapter)

    def test_common_recovery_negative_coverage(self) -> None:
        cases = [
            ("failed restart replacement", {"restart_failed": True}, "process identity did not change"),
            ("missing runtime attestation", {"runtime_after": {"peerPIDFDReady": False}}, "missing positive SO_PEERPIDFD readiness after restart"),
            (
                "incorrect process identity",
                {"process_after": {"pid": "100", "startTime": "1000", "executable": "/usr/local/bin/evpn_node_agent"}},
                "process identity did not change",
            ),
            ("missing EVPN readiness", {"speaker_after": {"sessionReady": False, "evpnFamilyReady": False}}, "missing positive EVPN readiness after restart"),
            ("missing recovered forwarding", {"forwarding_paths": ["forwarding-a"]}, "missing recovered forwarding attribution"),
            ("foreign ownership adoption", {"ownership_after": {"foreignOwnershipAdopted": True}}, "foreign ownership adoption detected"),
            ("sibling modification", {"sibling_after": {"sibling": "changed"}}, "sibling-state witness observations changed"),
            ("unrelated-state modification", {"unrelated_after": {"unrelated": "changed"}}, "unrelated-state witness observations changed"),
            ("missing mandatory observations", {"runtime_before": {}}, "missing positive SO_PEERPIDFD readiness before restart"),
        ]
        for name, updates, expected in cases:
            with self.subTest(name=name):
                profile, adapter, state = self._build_recovery_fixture()
                state.update(updates)
                with self.assertRaisesRegex(RuntimeError, expected):
                    execute_common_recovery_test(profile=profile, adapter=adapter)


class CommonControlPlaneImplementationTests(unittest.TestCase):
    @staticmethod
    def _profile(profile_id: str) -> ControlPlaneProfile:
        if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            return single_vtep.build_standalone_single_vtep_control_plane_profile()
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            return multi_vtep.build_standalone_multi_vtep_control_plane_profile()
        raise AssertionError(f"unsupported profile: {profile_id}")

    @staticmethod
    def _route_for_expectation(expectation: ControlPlaneRouteExpectation) -> dict:
        rd = expectation.expected_rd
        if rd is None and expectation.rd_validator is not None:
            rd = {"type": 0, "admin": 64512, "assigned": 1000}
        if rd is None:
            rd = {"type": 1, "admin": expectation.expected_next_hop, "assigned": expectation.expected_vni}
        return {
            "mac": expectation.expected_mac,
            "ip": expectation.expected_ip or "",
            "rd": dict(rd),
            "labels": [expectation.expected_vni],
            "vni": expectation.expected_vni,
            "nexthop": expectation.expected_next_hop,
            "afi": 25,
            "safi": 70,
            "routeTargets": [expectation.expected_rt],
            "vxlan": expectation.expected_encapsulation == "vxlan",
            "peer": expectation.expected_next_hop,
        }

    def _build_state(self, profile: ControlPlaneProfile) -> dict:
        sessions = {
            speaker.speaker_id: {
                "peer": speaker.expected_peer,
                "sessionState": 6,
                "peerASN": 64512,
                "evpnFamilyReady": True,
            }
            for speaker in profile.speakers
        }
        gobgp = {speaker.speaker_id: [] for speaker in profile.speakers}
        for expectation in profile.routes:
            gobgp[expectation.speaker_id].append(self._route_for_expectation(expectation))

        frr = []
        seen_frr = set()
        for expectation in profile.routes:
            if not expectation.require_frr_observation:
                continue
            key = (expectation.expected_mac, expectation.expected_ip or "")
            if key in seen_frr:
                continue
            seen_frr.add(key)
            frr.append(
                {
                    "mac": expectation.expected_mac,
                    "ip": expectation.expected_ip or "",
                    "nexthops": [{"ip": expectation.expected_next_hop}],
                    "communities": f"RT:{expectation.expected_rt} ET:8",
                }
            )

        import_status = {}
        for expectation in profile.routes:
            if not expectation.require_import_correlation:
                continue
            import_status[expectation.chassis_id] = {
                "Snapshot": {
                    "Endpoints": [
                        {
                            "MAC": expectation.expected_mac,
                            "IP": expectation.expected_ip or "",
                            "Routes": [
                                {
                                    "Route": {
                                        "Labels": [expectation.expected_vni],
                                        "RouteTargets": [expectation.expected_rt],
                                        "Encapsulation": [expectation.expected_encapsulation],
                                        "NextHop": expectation.expected_next_hop,
                                    }
                                }
                            ],
                        }
                    ]
                }
            }
        return {
            "sessions": sessions,
            "gobgp": gobgp,
            "frr": frr,
            "import_status": import_status,
        }

    def _expectation(self, profile: ControlPlaneProfile, route_id: str) -> ControlPlaneRouteExpectation:
        for expectation in profile.routes:
            if expectation.route_id == route_id:
                return expectation
        raise AssertionError(f"missing expectation: {route_id}")

    def _run_common(
        self,
        *,
        profile_id: str,
        phase: str,
        label: str,
        mutate=None,
    ) -> tuple[dict, dict]:
        profile = self._profile(profile_id)
        state = self._build_state(profile)
        if mutate is not None:
            mutate(profile, state)
        persisted = {}

        def read_bgp_neighbor(speaker_id: str, _peer: str):
            if speaker_id not in state["sessions"]:
                raise RuntimeError(f"missing expected speaker: {speaker_id}")
            return state["sessions"][speaker_id]

        def read_gobgp_rib(speaker_id: str, _label: str):
            if speaker_id not in state["gobgp"]:
                raise RuntimeError(f"missing expected speaker: {speaker_id}")
            return list(state["gobgp"][speaker_id])

        def read_frr_rib(_label: str):
            return list(state["frr"])

        def read_import_status(chassis_id: str):
            return dict(state["import_status"][chassis_id])

        def persist_observation(name: str, payload: dict):
            persisted[name] = payload

        payload = execute_common_control_plane_test(
            label=label,
            phase=phase,
            profile=profile,
            adapter=ControlPlaneObservationAdapter(
                read_bgp_neighbor=read_bgp_neighbor,
                read_gobgp_rib=read_gobgp_rib,
                read_frr_rib=read_frr_rib,
                read_import_status=read_import_status,
                persist_observation=persist_observation,
            ),
        )
        return payload, persisted

    def test_baseline_and_active_are_valid_for_single_vtep_and_multi_vtep(self) -> None:
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            with self.subTest(profile_id=profile_id, phase="baseline"):
                payload, persisted = self._run_common(
                    profile_id=profile_id,
                    phase="baseline",
                    label="baseline",
                )
                self.assertEqual(payload["phase"], "baseline")
                self.assertIn("baseline-control-plane.json", persisted)
            with self.subTest(profile_id=profile_id, phase="active"):
                payload, persisted = self._run_common(
                    profile_id=profile_id,
                    phase="active",
                    label="active",
                )
                self.assertEqual(payload["phase"], "active")
                self.assertIn("active-control-plane.json", persisted)
                self.assertTrue(payload["importStatusBySpeaker"])

    def _recorded_multi_vtep_control_plane(self, mutate=None):
        # The RIBs are from the failed engineering run. Baseline sessions and
        # projected ownership journal routes are supporting fixture inputs;
        # this offline test is not a reconstruction of live acceptance.
        fixture = load_original_fixture("multi-vtep-external-rd-regression.json")
        routes = {speaker: single_vtep.parse_gobgp_evpn_rib(json.dumps(raw))
                  for speaker, raw in fixture["gobgpRibBySpeaker"].items()}
        if mutate is not None:
            mutate(routes)
        persisted = {}
        return execute_common_control_plane_test(
            label="recorded-active", phase=CONTROL_PLANE_PHASE_ACTIVE,
            profile=multi_vtep.build_standalone_multi_vtep_control_plane_profile(),
            adapter=ControlPlaneObservationAdapter(
                read_bgp_neighbor=lambda speaker, peer: fixture["sessions"][speaker],
                read_gobgp_rib=lambda speaker, label: routes[speaker],
                read_frr_rib=lambda label: single_vtep.parse_frr_evpn_rib(json.dumps(fixture["frrRib"])),
                read_import_status=lambda chassis: fixture["importStatusProjection"][chassis],
                persist_observation=lambda name, payload: persisted.update({name: payload}),
            ),
        )

    def test_multi_vtep_external_rd_matches_configured_frr_rd(self):
        config = Path(__file__).resolve().parents[1] / "infrastructure/standalone_configs" / "multi-vtep-frr.conf"
        rd_lines = [line.strip() for line in config.read_text().splitlines()
                    if line.strip().startswith("rd ")]
        self.assertEqual(rd_lines, ["rd 64512:1000"])
        profile = multi_vtep.build_standalone_multi_vtep_control_plane_profile()
        for route_id in ("external-endpoint-on-a", "external-endpoint-on-b"):
            expected = self._expectation(profile, route_id)
            self.assertEqual(expected.expected_rd, {"type": 0, "admin": 64512, "assigned": 1000})
            self.assertEqual(expected.expected_next_hop, "198.18.10.4")
        for route_id, vtep in (("local-a-endpoint", "198.18.10.2"),
                               ("survivor-a-endpoint", "198.18.10.2"),
                               ("local-b-endpoint", "198.18.20.2")):
            self.assertEqual(self._expectation(profile, route_id).expected_rd,
                             {"type": 1, "admin": vtep, "assigned": 1000})

    def test_multi_vtep_recorded_active_ribs_match_strict_rd_contract(self):
        result = self._recorded_multi_vtep_control_plane()
        checks = result["routeChecks"]
        self.assertEqual(set(checks), {"local-a-endpoint", "survivor-a-endpoint", "local-b-endpoint",
                                       "external-endpoint-on-a", "external-endpoint-on-b"})
        for suffix in ("a", "b"):
            route = checks[f"external-endpoint-on-{suffix}"]
            self.assertEqual(route["gobgp"]["rd"], {"type": 0, "admin": 64512, "assigned": 1000})
            self.assertEqual(route["gobgp"]["nexthop"], "198.18.10.4")
            self.assertEqual(route["importReceipt"]["NextHop"], "198.18.10.4")
            self.assertEqual(route["importReceipt"]["VNI"], 1000)

    def test_multi_vtep_recorded_ribs_reject_wrong_or_missing_rd(self):
        invalid = ({"type": 1, "admin": "198.18.10.4", "assigned": 1000},
                   {"type": 0, "admin": 64513, "assigned": 1000},
                   {"type": 0, "admin": 64512, "assigned": 1001},
                   {"type": 0, "admin": 64512}, None)
        for speaker in ("speaker-a", "speaker-b"):
            for rd in invalid:
                with self.subTest(speaker=speaker, rd=rd):
                    def mutate(routes):
                        route = next(r for r in routes[speaker]
                                     if r["mac"] == "02:00:00:fb:00:65" and r["ip"] == "10.200.1.101")
                        route["rd"] = rd
                    with self.assertRaisesRegex(RuntimeError, f"wrong route distinguisher.*{speaker}"):
                        self._recorded_multi_vtep_control_plane(mutate)
        for speaker, mac in (("speaker-a", "02:00:00:fb:00:0a"),
                             ("speaker-a", "02:00:00:fb:00:0b"),
                             ("speaker-b", "02:00:00:fb:00:14")):
            with self.subTest(speaker=speaker, mac=mac):
                def mutate(routes):
                    next(r for r in routes[speaker] if r["mac"] == mac)["rd"] = {
                        "type": 0, "admin": 64512, "assigned": 1000}
                with self.assertRaisesRegex(RuntimeError, f"wrong route distinguisher.*{speaker}"):
                    self._recorded_multi_vtep_control_plane(mutate)

    def test_common_control_plane_failure_modes(self) -> None:
        def remove_route(state, *, speaker_id, mac, ip):
            state["gobgp"][speaker_id] = [
                route for route in state["gobgp"][speaker_id]
                if not (route.get("mac") == mac and route.get("ip") == ip)
            ]

        cases = [
            (
                "missing expected speaker",
                suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                "baseline",
                lambda profile, state: state["sessions"].pop("speaker-b", None),
                "missing expected speaker",
            ),
            (
                "unexpected or non-established bgp session",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["sessions"]["speaker"].update({"sessionState": 3}),
                "not in expected state",
            ),
            (
                "missing evpn readiness",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["sessions"]["speaker"].update({"evpnFamilyReady": False}),
                "EVPN family is not ready",
            ),
            (
                "missing evpn readiness evidence",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["sessions"]["speaker"].pop("evpnFamilyReady", None),
                "missing EVPN family readiness evidence",
            ),
            (
                "empty gobgp rib",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"].update({"speaker": []}),
                "empty GoBGP EVPN RIB",
            ),
            (
                "empty frr rib",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state.update({"frr": []}),
                "empty FRR EVPN RIB observation",
            ),
            (
                "missing expected route",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: remove_route(
                    state,
                    speaker_id="speaker",
                    mac=self._expectation(profile, "local-endpoint").expected_mac,
                    ip=self._expectation(profile, "local-endpoint").expected_ip,
                ),
                "missing Type-2 route",
            ),
            (
                "incorrect mac ip identity",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update({"ip": "10.100.1.254"}),
                "missing Type-2 route",
            ),
            (
                "incorrect rd",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update(
                    {"rd": {"type": 1, "admin": "198.18.10.2", "assigned": 1000}}
                ),
                "wrong route distinguisher",
            ),
            (
                "incorrect rt",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update({"routeTargets": ["64512:2000"]}),
                "wrong RT",
            ),
            (
                "incorrect vni",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update({"labels": [2000]}),
                "wrong VNI/label",
            ),
            (
                "incorrect next hop",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update({"nexthop": "198.18.10.99"}),
                "wrong next hop",
            ),
            (
                "incorrect encapsulation",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"][0].update({"vxlan": False}),
                "wrong encapsulation",
            ),
            (
                "conflicting duplicate paths",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: state["gobgp"]["speaker"].append(
                    {
                        **state["gobgp"]["speaker"][0],
                        "nexthop": "198.18.10.250",
                    }
                ),
                "conflicting duplicate Type-2 paths",
            ),
            (
                "missing survivor advertisement",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "baseline",
                lambda profile, state: remove_route(
                    state,
                    speaker_id="speaker",
                    mac=self._expectation(profile, "survivor-endpoint").expected_mac,
                    ip=self._expectation(profile, "survivor-endpoint").expected_ip,
                ),
                "missing Type-2 route",
            ),
            (
                "missing independent external route observation",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                "active",
                lambda profile, state: state.update(
                    {
                        "frr": [
                            route for route in state["frr"]
                            if route.get("mac") != self._expectation(profile, "external-endpoint").expected_mac
                        ]
                    }
                ),
                "missing or conflicting FRR Type-2 route",
            ),
            (
                "incorrect chassis attribution",
                suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                "active",
                lambda profile, state: state["gobgp"]["speaker-b"][-1].update({"nexthop": "198.18.20.4"}),
                "wrong next hop",
            ),
            (
                "import receipt inconsistent",
                suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                "active",
                lambda profile, state: state["import_status"]["speaker-a"]["Snapshot"]["Endpoints"][0]["Routes"][0]["Route"].update(
                    {"NextHop": "198.18.20.4"}
                ),
                "import-status next hop mismatch",
            ),
        ]

        for name, profile_id, phase, mutate, expected_error in cases:
            with self.subTest(name=name):
                with self.assertRaisesRegex(RuntimeError, expected_error):
                    self._run_common(
                        profile_id=profile_id,
                        phase=phase,
                        label=f"failure-{name.replace(' ', '-')}",
                        mutate=mutate,
                    )


class CommonOwnedStateImplementationTests(unittest.TestCase):
    @staticmethod
    def _profile(profile_id: str, *, duplicate_keys: bool = False) -> OwnedStateProfile:
        if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            return OwnedStateProfile(
                profile_id=profile_id,
                chassis=(
                    OwnedStateChassisExpectation(
                        chassis_key="speaker",
                        expected_chassis_identity="chassis-a",
                        network_id="single-vtep-ext",
                        local_vtep="198.18.10.2",
                        remote_vtep="198.18.10.4",
                        endpoint_mac="02:00:00:fa:00:65",
                        endpoint_ip="10.100.1.101",
                        vni=1000,
                        state_bridge="evpnbr1000",
                        state_vxlan_device="evpnvx1000",
                        ownership_journal_identity="/run/evpn-node-agent/single-vtep/import-receipts/receipts-v1/journal.json",
                        expected_native_tunnel_type="vxlan",
                        expected_native_tunnel_options={
                            "local_ip": "flow",
                            "remote_ip": "flow",
                            "key": "flow",
                            "dst_port": "4789",
                        },
                        expected_native_tunnel_bridge="br-int",
                        unrelated_state_witnesses=(
                            OwnedStateUnrelatedWitness(
                                witness_id="survivor-fdb-absent",
                                witness_type="fdb_absent",
                                mac="02:00:00:fa:00:0b",
                                remote_vtep="198.18.10.4",
                            ),
                        ),
                        phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
                    ),
                ),
            )
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            speaker_b_key = "speaker-a" if duplicate_keys else "speaker-b"
            speaker_b_identity = "chassis-a" if duplicate_keys else "chassis-b"
            speaker_b_local_vtep = "198.18.10.2" if duplicate_keys else "198.18.20.2"
            speaker_b_remote_vtep = "198.18.10.4" if duplicate_keys else "198.18.20.4"
            return OwnedStateProfile(
                profile_id=profile_id,
                chassis=(
                    OwnedStateChassisExpectation(
                        chassis_key="speaker-a",
                        expected_chassis_identity="chassis-a",
                        network_id="multi-vtep-ext",
                        local_vtep="198.18.10.2",
                        remote_vtep="198.18.10.4",
                        endpoint_mac="02:00:00:fb:00:65",
                        endpoint_ip="10.200.1.101",
                        vni=1000,
                        state_bridge="evpnbr1000",
                        state_vxlan_device="evpnvx1000",
                        ownership_journal_identity="/run/evpn-node-agent/multi-vtep-a/import-receipts/receipts-v1/journal.json",
                        expected_native_tunnel_type="vxlan",
                        expected_native_tunnel_options={
                            "local_ip": "flow",
                            "remote_ip": "flow",
                            "key": "flow",
                            "dst_port": "4789",
                        },
                        expected_native_tunnel_bridge="br-int",
                        unrelated_state_witnesses=(
                            OwnedStateUnrelatedWitness(
                                witness_id="speaker-a-local-b-fdb-absent",
                                witness_type="fdb_absent",
                                mac="02:00:00:fb:00:14",
                                remote_vtep="198.18.10.4",
                            ),
                        ),
                        phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
                    ),
                    OwnedStateChassisExpectation(
                        chassis_key=speaker_b_key,
                        expected_chassis_identity=speaker_b_identity,
                        network_id="multi-vtep-ext",
                        local_vtep=speaker_b_local_vtep,
                        remote_vtep=speaker_b_remote_vtep,
                        endpoint_mac="02:00:00:fb:00:65",
                        endpoint_ip="10.200.1.101",
                        vni=1000,
                        state_bridge="evpnbr1000",
                        state_vxlan_device="evpnvx1000",
                        ownership_journal_identity="/run/evpn-node-agent/multi-vtep-b/import-receipts/receipts-v1/journal.json",
                        expected_native_tunnel_type="vxlan",
                        expected_native_tunnel_options={
                            "local_ip": "flow",
                            "remote_ip": "flow",
                            "key": "flow",
                            "dst_port": "4789",
                        },
                        expected_native_tunnel_bridge="br-int",
                        unrelated_state_witnesses=(
                            OwnedStateUnrelatedWitness(
                                witness_id="speaker-b-local-a-fdb-absent",
                                witness_type="fdb_absent",
                                mac="02:00:00:fb:00:0a",
                                remote_vtep=speaker_b_remote_vtep,
                            ),
                        ),
                        phases=frozenset({CONTROL_PLANE_PHASE_ACTIVE}),
                    ),
                ),
            )
        raise AssertionError(f"unsupported profile: {profile_id}")

    def _base_state(self, profile: OwnedStateProfile) -> dict:
        state = {
            "chassis_identity": {},
            "runtime_identity": {},
            "ownership_marker": {},
            "ovn_sb_chassis_uuid": {},
            "import_config": {},
            "links": {},
            "fdb": {},
            "neighbor": {},
            "journal": {},
            "ovs_interfaces": {},
            "ovs_ports": {},
            "port_bridge": {},
            "counters": {},
        }
        for index, expectation in enumerate(profile.chassis, start=1):
            port_name = f"ovn-evpn-{index}"
            iface_uuid = f"00000000-0000-0000-0000-00000000000{index}"
            installation_uid = str(uuid.uuid4())
            node_uid = str(uuid.uuid4())
            controller_id = str(uuid.uuid4())
            boot_id = str(uuid.uuid4())
            network_namespace = f"ns-{expectation.chassis_key}"
            ownership_target = f"{boot_id}/{network_namespace}"
            state["chassis_identity"][expectation.chassis_key] = expectation.expected_chassis_identity
            state["runtime_identity"][expectation.chassis_key] = {
                "localChassis": expectation.expected_chassis_identity,
                "installationUID": installation_uid,
                "nodeUID": node_uid,
            }
            state["ownership_marker"][expectation.chassis_key] = {
                "controller": controller_id,
                "target": ownership_target,
            }
            state["ovn_sb_chassis_uuid"][expectation.chassis_key] = str(uuid.uuid4())
            state["import_config"][expectation.chassis_key] = {
                "Netlink": {
                    "StateDirectory": f"/tmp/{expectation.chassis_key}/state",
                    "Networks": [{
                        "NetworkID": expectation.network_id,
                        "BridgeDevice": expectation.state_bridge,
                        "VXLANDevice": expectation.state_vxlan_device,
                        "VNI": expectation.vni,
                    }],
                    "Recovery": {
                        "Domain": {
                            "InstallationUID": installation_uid,
                            "NodeUID": node_uid,
                        }
                    },
                }
            }
            state["links"][(expectation.chassis_key, expectation.state_bridge)] = [{
                "ifname": expectation.state_bridge,
                "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
                "linkinfo": {"info_kind": "bridge", "info_data": {}},
            }]
            state["links"][(expectation.chassis_key, expectation.state_vxlan_device)] = [{
                "ifname": expectation.state_vxlan_device,
                "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
                "master": expectation.state_bridge,
                "linkinfo": {
                    "info_kind": "vxlan",
                    "info_data": {
                        "id": expectation.vni,
                        "local": expectation.local_vtep,
                        "port": 60100,
                        "remote": "0.0.0.0",
                    },
                },
            }]
            state["fdb"][expectation.chassis_key] = [{
                "mac": expectation.endpoint_mac,
                "dst": expectation.remote_vtep,
                "state": "permanent",
                "flags": ["self", "extern_learn"],
            }]
            state["neighbor"][expectation.chassis_key] = [{
                "dst": expectation.endpoint_ip,
                "lladdr": expectation.endpoint_mac,
                "state": ["PERMANENT", "NOARP"],
            }]
            state["journal"][expectation.chassis_key] = {
                "Record": {
                    "Pending": None,
                    "Domain": {
                        "InstallationUID": installation_uid,
                        "NodeUID": node_uid,
                        "BootID": boot_id,
                        "NetworkNamespace": network_namespace,
                    },
                    "State": {
                        "Snapshot": {"Authoritative": True},
                        "Controller": controller_id,
                        "Target": ownership_target,
                        "Receipts": [{
                            "Controller": controller_id,
                            "Target": ownership_target,
                            "Endpoint": {
                                "MAC": expectation.endpoint_mac,
                                "IP": expectation.endpoint_ip,
                                "RemoteVTEP": expectation.remote_vtep,
                                "Routes": [{
                                    "Route": {
                                        "Classification": "remote",
                                        "Source": {
                                            "NeighborIP": expectation.expected_bgp_peer_address or expectation.remote_vtep,
                                        },
                                        "NextHop": expectation.expected_route_next_hop or expectation.remote_vtep,
                                    }
                                }],
                            },
                            "Network": {
                                "NetworkID": expectation.network_id,
                                "VNI": expectation.vni,
                                "BridgeDevice": expectation.state_bridge,
                                "VXLANDevice": expectation.state_vxlan_device,
                            },
                            "FDB": {"ACK": True, "Status": "confirmed"},
                            "Neighbor": {"ACK": True, "Status": "confirmed"},
                        }],
                    },
                },
            }
            state["ovs_interfaces"][expectation.chassis_key] = {
                port_name: {
                    "name": port_name,
                    "uuid": iface_uuid,
                    "type": expectation.expected_native_tunnel_type,
                    "ofport": 6 + index,
                    "options": dict(expectation.expected_native_tunnel_options),
                    "error": "",
                },
            }
            state["ovs_ports"][expectation.chassis_key] = [{
                "name": port_name,
                "interfaces": [iface_uuid],
                "external_ids": {"ovn-evpn-tunnel": "true"},
            }]
            state["port_bridge"][(expectation.chassis_key, port_name)] = expectation.expected_native_tunnel_bridge
            state["counters"][expectation.chassis_key] = {
                str(6 + index): {"rx packets": 1, "tx packets": 1}
            }
        return state

    def _run_common(self, *, profile_id: str, mutate=None, duplicate_keys: bool = False) -> tuple[dict, dict]:
        profile = self._profile(profile_id, duplicate_keys=duplicate_keys)
        state = self._base_state(profile)
        if mutate is not None:
            mutate(profile, state)
        persisted = {}

        def _expect_chassis(chassis_key: str):
            if chassis_key not in state["chassis_identity"]:
                raise RuntimeError(f"missing expected chassis observation: {chassis_key}")

        def read_chassis_identity(chassis_key: str) -> str:
            _expect_chassis(chassis_key)
            return state["chassis_identity"][chassis_key]

        def read_import_config(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["import_config"][chassis_key]

        def read_runtime_identity(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["runtime_identity"][chassis_key]

        def read_ownership_marker(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["ownership_marker"][chassis_key]

        def read_ovn_sb_chassis_uuid(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["ovn_sb_chassis_uuid"][chassis_key]

        def read_link_state(chassis_key: str, device_name: str):
            _expect_chassis(chassis_key)
            return state["links"][(chassis_key, device_name)]

        def read_fdb_entries(chassis_key: str, _device_name: str):
            _expect_chassis(chassis_key)
            return state["fdb"][chassis_key]

        def read_neighbor_entries(chassis_key: str, _device_name: str):
            _expect_chassis(chassis_key)
            return state["neighbor"][chassis_key]

        def read_ownership_journal(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["journal"][chassis_key]

        def read_ovs_interfaces(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["ovs_interfaces"][chassis_key]

        def read_ovs_ports(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["ovs_ports"][chassis_key]

        def read_port_bridge(chassis_key: str, port_name: str):
            _expect_chassis(chassis_key)
            return state["port_bridge"][(chassis_key, port_name)]

        def read_tunnel_counters(chassis_key: str):
            _expect_chassis(chassis_key)
            return state["counters"][chassis_key]

        def persist_observation(name: str, payload: dict):
            persisted[name] = payload

        payload = execute_common_owned_state_test(
            label="active",
            phase=CONTROL_PLANE_PHASE_ACTIVE,
            profile=profile,
            adapter=OwnedStateObservationAdapter(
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
            ),
        )
        return payload, persisted

    def test_active_owned_state_is_valid_for_single_vtep_and_multi_vtep(self) -> None:
        for profile_id in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            with self.subTest(profile_id=profile_id):
                payload, persisted = self._run_common(profile_id=profile_id)
                self.assertEqual(payload["status"], "PASS")
                self.assertEqual(payload["phase"], "active")
                self.assertIn("active-owned-state.json", persisted)

    def test_common_owned_state_failure_modes(self) -> None:
        cases = [
            (
                "missing expected chassis",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["chassis_identity"].pop(profile.chassis[0].chassis_key, None),
                "missing expected chassis observation",
            ),
            (
                "incorrect chassis identity",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["chassis_identity"].update({profile.chassis[0].chassis_key: "wrong"}),
                "wrong chassis identity",
            ),
            (
                "missing fdb entry",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["fdb"].update({profile.chassis[0].chassis_key: []}),
                "missing expected remote FDB entry",
            ),
            (
                "incorrect remote mac",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["fdb"][profile.chassis[0].chassis_key][0].update({"mac": "02:00:00:fa:ff:ff"}),
                "missing expected remote FDB entry",
            ),
            (
                "incorrect remote vtep",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["fdb"][profile.chassis[0].chassis_key][0].update({"dst": "198.18.10.200"}),
                "conflicting remote FDB ownership",
            ),
            (
                "missing neighbor entry",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["neighbor"].update({profile.chassis[0].chassis_key: []}),
                "missing expected remote neighbor",
            ),
            (
                "incorrect neighbor mapping",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["neighbor"][profile.chassis[0].chassis_key][0].update({"lladdr": "02:00:00:fa:ff:ff"}),
                "conflicting remote neighbor ownership",
            ),
            (
                "incorrect vni mapping",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["import_config"][profile.chassis[0].chassis_key]["Netlink"]["Networks"][0].update({"VNI": 2000}),
                "wrong import VNI mapping",
            ),
            (
                "missing ownership journal",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["journal"].update({profile.chassis[0].chassis_key: {}}),
                "missing required observation object: Record",
            ),
            (
                "inconsistent ownership journal",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["journal"][profile.chassis[0].chassis_key]["Record"]["State"]["Receipts"][0]["Network"].update({"VNI": 2000}),
                "ownership receipt network identity mismatch",
            ),
            (
                "foreign ownership",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["journal"][profile.chassis[0].chassis_key]["Record"]["State"]["Receipts"][0].update({"Controller": "foreign"}),
                "ownership receipt controller identity mismatch",
            ),
            (
                "missing native tunnel",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["ovs_ports"].update({profile.chassis[0].chassis_key: []}),
                "missing expected ovn-evpn-tunnel=true native tunnel",
            ),
            (
                "incorrect native tunnel attributes",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: next(iter(state["ovs_interfaces"][profile.chassis[0].chassis_key].values()))["options"].update({"dst_port": "4790"}),
                "dst_port must be 4789",
            ),
            (
                "incorrect state bridge membership",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["links"][(profile.chassis[0].chassis_key, profile.chassis[0].state_vxlan_device)][0].update({"master": "wrong-br"}),
                "state VXLAN device is not attached",
            ),
            (
                "state vxlan attached to forwarding",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["ovs_interfaces"][profile.chassis[0].chassis_key].update({
                    profile.chassis[0].state_vxlan_device: {
                        "name": profile.chassis[0].state_vxlan_device,
                        "uuid": "11111111-1111-1111-1111-111111111111",
                        "type": "vxlan",
                        "ofport": 9,
                        "options": {"local_ip": "flow", "remote_ip": "flow", "key": "flow", "dst_port": "4789"},
                        "error": "",
                    }
                }),
                "state-only Linux VXLAN is incorrectly attached",
            ),
            (
                "unrelated state modified",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["fdb"][profile.chassis[0].chassis_key].append({
                    "mac": "02:00:00:fa:00:0b",
                    "dst": "198.18.10.4",
                    "state": "permanent",
                    "flags": ["self", "extern_learn"],
                }),
                "unexpected FDB ownership transfer",
            ),
            (
                "malformed neighbor observation",
                suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                lambda profile, state: state["neighbor"].update({profile.chassis[0].chassis_key: {}}),
                "neighbor observation is malformed",
            ),
        ]
        for name, profile_id, mutate, expected_error in cases:
            with self.subTest(name=name):
                with self.assertRaisesRegex(RuntimeError, expected_error):
                    self._run_common(profile_id=profile_id, mutate=mutate)

    def test_missing_required_sibling_observations_fail(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "missing required sibling owned-state observations"):
            self._run_common(
                profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                duplicate_keys=True,
            )

if __name__ == "__main__":
    unittest.main()

class DeploymentChassisIdentityTests(unittest.TestCase):
    def test_profiles_use_setup_identity_and_reject_stale_or_duplicate(self):
        from types import SimpleNamespace
        from core.suite_cases import deployment_chassis_identities
        names = [str(uuid.uuid4()), str(uuid.uuid4())]
        ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        entries = {k: {"systemID": names[i], "sbUUID": ids[i]}
                   for i, k in enumerate(("speaker-a", "speaker-b"))}
        receipt = {"phase": "ready", "runID": "run", "chassisIdentities": entries}
        runtime = SimpleNamespace(execute=True, run_identity="run", load_ownership_receipt=lambda: receipt)
        profile = multi_vtep.build_standalone_multi_vtep_owned_state_profile(runtime)
        self.assertEqual([c.expected_chassis_identity for c in profile.chassis], names)
        self.assertEqual([c.expected_sb_chassis_uuid for c in profile.chassis], ids)
        with self.assertRaisesRegex(RuntimeError, "run identity mismatch"):
            deployment_chassis_identities(receipt, tuple(entries), run_identity="old")
        entries["speaker-b"]["sbUUID"] = ids[0]
        with self.assertRaisesRegex(RuntimeError, "duplicate"):
            multi_vtep.build_standalone_multi_vtep_owned_state_profile(runtime)
        receipt["chassisIdentities"] = {"speaker": entries["speaker-a"]}
        self.assertEqual(single_vtep.build_standalone_single_vtep_owned_state_profile(runtime).chassis[0].expected_sb_chassis_uuid, ids[0])

    def test_uuid_shaped_system_id_still_queries_sb(self):
        from types import SimpleNamespace
        from core.suite_cases import InfrastructureObservationContext, build_owned_state_observation_adapter
        name, sb = str(uuid.uuid4()), str(uuid.uuid4())
        calls = []
        rows = [sb]
        def query(*args):
            calls.append(args)
            return SimpleNamespace(stdout="\n".join(rows))
        adapter = build_owned_state_observation_adapter(
            contexts=(InfrastructureObservationContext("speaker", lambda *a: SimpleNamespace(stdout=name), "/runtime", query),),
            runtime_json_reader=lambda *a: {}, parse_ovs_interfaces=lambda *a: {},
            parse_ovs_ports=lambda *a: [], parse_tunnel_counters=lambda *a: {},
            persist_observation=lambda *a: None)
        self.assertEqual(adapter.read_ovn_sb_chassis_uuid("speaker"), sb)
        self.assertIn(f"name={name}", calls[0])
        for invalid in ([], [sb, sb], ["invalid"]):
            rows[:] = invalid
            with self.assertRaises(RuntimeError):
                adapter.read_ovn_sb_chassis_uuid("speaker")
