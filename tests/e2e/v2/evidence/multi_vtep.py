"""Offline packet evidence replay; no live runtime access."""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
from typing import Any, Mapping
from core.suite_cases import CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN
from core.suite_contracts import PROFILE_STANDALONE_MULTI_VTEP
from infrastructure.standalone_runtime import LabError, require
from profiles.standalone_multi_vtep.profile import (
    LOCAL_A, LOCAL_B, SURVIVOR_A, build_standalone_multi_vtep_forwarding_profile,
    multi_vtep_capture_descriptors, validate_standalone_multi_vtep_geneve_context,
)


# The raw SBDB observations remain distinct from the packet decoder's output.
# This digest binds evidence fields together; it is not a signature or proof
# that SBDB itself was truthful. The suite's independent run identity and
# artifact integrity checks are still required.
_GENEVE_CONTEXT_SCHEMA = "standalone-multi-vtep-geneve-context-v1"

def _context_digest(value: Mapping[str, Any]) -> str:
    try:
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise LabError("malformed Geneve context digest input") from error
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def bind_multi_vtep_geneve_context(capture: Mapping[str, Any], *, run_identity: str,
                                   phase: str, label: str, vantage_id: str,
                                   pcap_path: str) -> dict[str, Any]:
    """Bind the exact SBDB input to a phase-specific capture and its byte digest."""
    require(isinstance(run_identity, str) and bool(run_identity.strip()), "missing Geneve run identity")
    require(phase in {CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN}, "invalid Geneve phase")
    require(isinstance(label, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", label) is not None,
            "invalid Geneve capture label")
    require(isinstance(vantage_id, str) and vantage_id in {v.vantage_id for v in build_standalone_multi_vtep_forwarding_profile().captures},
            "invalid Geneve capture vantage")
    require(isinstance(pcap_path, str) and Path(pcap_path).is_absolute()
            and ".." not in Path(pcap_path).parts
            and Path(pcap_path).name == f"{label}-{vantage_id}.pcap", "invalid Geneve PCAP identity")
    sha = capture.get("sha256")
    require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None,
            "invalid Geneve PCAP digest")
    context = validate_standalone_multi_vtep_geneve_context(capture.get("geneveSBDBContext"),
                                             survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN)
    binding = {"schema": _GENEVE_CONTEXT_SCHEMA, "runIdentity": run_identity,
               "profileID": PROFILE_STANDALONE_MULTI_VTEP, "phase": phase, "captureLabel": label,
               "vantageID": vantage_id, "pcapPath": pcap_path, "pcapSHA256": sha,
               "contextSHA256": _context_digest(context)}
    return {**capture, "pcapPath": pcap_path, "geneveSBDBContext": context,
            "geneveContextReceipt": {**binding, "bindingSHA256": _context_digest(binding)}}

def validate_multi_vtep_geneve_capture_contexts(captures: Mapping[str, Any], *, phase: str,
                                                label: str, run_identity: str | None = None,
                                                required_paths=None
                                                ) -> dict[str, dict[str, Any]]:
    """Validate persisted bindings without OVN or decoding PCAP bytes again.

    Callers performing authoritative acceptance supply the independently
    expected run identity. Raw-byte replay is a separate verification step.
    """
    require(isinstance(captures, Mapping) and set(captures) ==
            {v.vantage_id for v in multi_vtep_capture_descriptors(required_paths)},
            "Geneve capture vantage coverage mismatch")
    common = None
    common_parent = None
    expected_run = run_identity
    for vantage_id, capture in captures.items():
        require(isinstance(capture, Mapping), "malformed Geneve capture evidence")
        receipt = capture.get("geneveContextReceipt")
        require(isinstance(receipt, Mapping), "missing Geneve context receipt")
        if expected_run is None:
            expected_run = receipt.get("runIdentity")
        require(isinstance(expected_run, str) and bool(expected_run.strip()), "missing Geneve run identity")
        expected = bind_multi_vtep_geneve_context(capture, run_identity=expected_run,
                                                 phase=phase, label=label, vantage_id=vantage_id,
                                                 pcap_path=capture.get("pcapPath"))
        require(_context_digest(receipt) == _context_digest(expected["geneveContextReceipt"]),
                f"Geneve context binding mismatch: {vantage_id}")
        context = expected["geneveSBDBContext"]
        parent = Path(expected["pcapPath"]).parent
        if common is None:
            common, common_parent = context, parent
        require(_context_digest(context) == _context_digest(common), "Geneve context differs across capture vantages")
        require(parent == common_parent, "Geneve PCAP evidence directories differ across capture vantages")
    return common

def _underlay_decoder_module():
    spec = importlib.util.spec_from_file_location(
        "pcap_decoder",
        Path(__file__).resolve().parents[4] / "tools/lib/cni-vxlan-pcap-verify.py",
    )
    if spec is None or spec.loader is None:
        raise LabError("underlay decoder specification is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def replay_standalone_multi_vtep_underlay(
    path: Path, *, geneve_context_by_path: Mapping[str, Mapping[str, Any]], survivor: bool = False,
) -> Mapping[str, Any]:
    """Decode saved Ethernet PCAP using explicit SBDB context; no runtime access.

    Preserve the existing packet attribution schema: SBDB UUIDs are context
    observations and remain unqualified in the packet itself.
    """
    geneve_context_by_path = validate_standalone_multi_vtep_geneve_context(geneve_context_by_path, survivor=survivor)
    endpoint_a = SURVIVOR_A if survivor else LOCAL_A
    port_a = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
    return replay_multi_vtep_underlay(path, geneve_context_by_path=geneve_context_by_path,
                                     endpoint_a=endpoint_a, endpoint_b=LOCAL_B,
                                     port_a=port_a, port_b="multi-vtep-local-b")


def replay_multi_vtep_underlay(path, *, geneve_context_by_path, endpoint_a, endpoint_b, port_a, port_b):
    """Shared byte decoder. Caller validates the profile and directional SBDB context.

    UUIDs are observations, not wire fields. Keep the historical packet schema.
    No runtime commands, no inference of endpoint identity from captured traffic.
    """
    decoder = _underlay_decoder_module()
    expected_geneve_key = geneve_context_by_path["a-to-b-geneve"]["tunnelKey"]
    raw_capture, records = decoder.read_pcap(path)
    require(isinstance(records, list) and records, f"pcap capture is empty or malformed: {path.name}")
    byte_order, fraction_scale = decoder.PCAP_MAGICS[raw_capture[:4]]
    major, minor, _, _, snaplen, _ = struct.unpack_from(byte_order + "HHIIII", raw_capture, 4)
    if (major, minor) != (2, 4) or snaplen == 0:
        raise ValueError(f"{path}: invalid PCAP global header")
    offset = 24
    for record in records:
        _, fraction, captured_len, _ = struct.unpack_from(byte_order + "IIII", raw_capture, offset)
        if fraction >= fraction_scale or captured_len < 14:
            raise ValueError(f"{path}: invalid PCAP timestamp or Ethernet length")
        offset += 16 + captured_len
    packets = []
    for record in records:
        frame = record.get("frame")
        if not isinstance(frame, (bytes, bytearray)):
            continue
        eth = decoder.ethernet_packet(frame)
        if not eth or eth[2] != 0x0800:
            continue
        outer = decoder.ipv4_packet(frame, eth[3])
        if not outer or outer.get("protocol") != 17:
            continue
        udp = outer["payloadOffset"]
        if outer["end"] < udp + 16:
            continue
        _src_port, dst_port, length = struct.unpack_from("!HHH", frame, udp)
        if length < 16 or udp + length > outer["end"]:
            continue

        encapsulation = None
        metadata = {}
        if dst_port == 4789:
            vxlan = udp + 8
            if frame[vxlan] & 8 == 0:
                continue
            metadata["vni"] = int.from_bytes(frame[vxlan + 4:vxlan + 7], "big")
            inner_offset = vxlan + 8
            encapsulation = "vxlan"
        elif dst_port == 6081:
            geneve = udp + 8
            version = frame[geneve] >> 6
            if version != 0:
                continue
            protocol = struct.unpack_from("!H", frame, geneve + 2)[0]
            if protocol != 0x6558:
                continue
            metadata["tunnelKey"] = int.from_bytes(frame[geneve + 4:geneve + 7], "big")
            options_len = (frame[geneve] & 0x3F) * 4
            inner_offset = geneve + 8 + options_len
            encapsulation = "geneve"
        else:
            continue

        inner = decoder.inner_packet(frame[:udp + length], inner_offset)
        if not inner or "icmp" not in inner:
            continue
        icmp = inner["icmp"]
        if icmp.get("type") not in (0, 8) or icmp.get("code") != 0:
            continue
        if encapsulation == "geneve":
            if metadata.get("tunnelKey") != expected_geneve_key:
                continue
            source_mac = inner.get("sourceMac")
            source_ip = inner.get("sourceIp")
            destination_mac = inner.get("destinationMac")
            destination_ip = inner.get("destinationIp")
            if (
                source_mac == endpoint_a["mac"]
                and source_ip == endpoint_a["ip"]
                and destination_mac == endpoint_b["mac"]
                and destination_ip == endpoint_b["ip"]
            ):
                metadata.update(
                    {
                        "sourceLogicalPort": port_a,
                        "destinationLogicalPort": port_b,
                        "datapathUUID": "unqualified",
                        "sourcePortBindingUUID": "unqualified",
                        "destinationPortBindingUUID": "unqualified",
                    }
                )
            elif (
                source_mac == endpoint_b["mac"]
                and source_ip == endpoint_b["ip"]
                and destination_mac == endpoint_a["mac"]
                and destination_ip == endpoint_a["ip"]
            ):
                metadata.update(
                    {
                        "sourceLogicalPort": port_b,
                        "destinationLogicalPort": port_a,
                        "datapathUUID": "unqualified",
                        "sourcePortBindingUUID": "unqualified",
                        "destinationPortBindingUUID": "unqualified",
                    }
                )
            else:
                continue
        packets.append({
            "encapsulation": encapsulation,
            "outerSource": outer.get("source"),
            "outerDestination": outer.get("destination"),
            "sourceMac": inner.get("sourceMac"),
            "destinationMac": inner.get("destinationMac"),
            "sourceIp": inner.get("sourceIp"),
            "destinationIp": inner.get("destinationIp"),
            "type": icmp.get("type"),
            "id": icmp.get("identifier"),
            "seq": icmp.get("sequence"),
            **metadata,
        })
    return {
        "sha256": hashlib.sha256(raw_capture).hexdigest(),
        "packets": packets,
        "pcapIntegrity": {
            "structurallyValid": True,
            "recordCount": len(records),
            "decodedPacketCount": len(packets),
        },
        "geneveSBDBContext": {
            path_id: dict(context)
            for path_id, context in geneve_context_by_path.items()
        },
    }
