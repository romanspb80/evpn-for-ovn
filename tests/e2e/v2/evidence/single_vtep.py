"""Offline packet evidence replay; no live runtime access."""

from pathlib import Path
import sys
from typing import Any, Mapping
from core.suite_cases import CONTROL_PLANE_PHASE_ACTIVE
from infrastructure.standalone_runtime import LabError, require
from profiles.standalone_single_vtep.profile import build_standalone_single_vtep_forwarding_profile


def replay_single_vtep_vxlan(pcap_path: Path, *, phase: str = CONTROL_PLANE_PHASE_ACTIVE) -> Mapping[str, Any]:
    """Replay a Standalone Single-VTEP capture without accessing the live runtime."""
    tools = Path(__file__).resolve().parents[4] / "tools" / "e2e"
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    try:
        from external_frr import decode_vxlan
    except (ImportError, AttributeError) as error:
        raise LabError(f"maintained VXLAN decoder unavailable: {error}") from error
    outbound = build_standalone_single_vtep_forwarding_profile(phase).paths[0]
    decoded = decode_vxlan(
        pcap_path,
        vni=outbound.expected_vxlan_vni,
        local_vtep=outbound.expected_outer_sources[0],
        remote_vtep=outbound.expected_outer_destinations[0],
        local_mac=outbound.source_workload_mac,
        remote_mac=outbound.destination_workload_mac,
        local_ip=outbound.source_workload_ip,
        remote_ip=outbound.destination_workload_ip,
    )
    packets = decoded.get("packets")
    integrity = decoded.get("pcapIntegrity")
    require(isinstance(packets, list) and isinstance(integrity, Mapping),
            "VXLAN decoder did not supply PCAP integrity evidence")
    require(integrity.get("structurallyValid") is True
            and type(integrity.get("recordCount")) is int
            and integrity["recordCount"] > 0
            and type(integrity.get("decodedPacketCount")) is int
            and integrity["decodedPacketCount"] == len(packets)
            and len(packets) <= integrity["recordCount"],
            "invalid VXLAN PCAP integrity evidence")
    decoded["packets"] = [dict(packet, encapsulation="vxlan") for packet in packets]
    return decoded
