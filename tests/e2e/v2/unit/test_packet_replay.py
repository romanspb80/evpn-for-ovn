"""Offline replay of real baseline captures and a synthetic survivor fixture."""
import base64
import copy
import hashlib
import ipaddress
import struct
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from profiles.standalone_single_vtep import adapter as single_vtep
from profiles.standalone_multi_vtep import adapter as multi_vtep
from evidence import single_vtep as single_replay, multi_vtep as multi_replay
from core.suite_cases import (CONTROL_PLANE_PHASE_ACTIVE, CONTROL_PLANE_PHASE_WITHDRAWN,
                         _packet_matches_path, _validate_phase_forwarding_evidence,
                         execute_phase_attributed_forwarding, phase_forwarding_observations)

# Original capture bytes, not generated packet fixtures.
CAPTURES = {
    'baseline-ovn-underlay.pcap': (
        '1MOyoQIABAAAAAAAAAAAAAAABAABAAAAT+YZa3+WDQCUAAAAlAAAAKrBq0CFm6rBq9drGAgARQAAhi65QABAEWuDxhIKAsYS'
        'CgS1eRK1AHIAAAgAAAAAA+gAAgAA+gBlAgAA+gAKCABFAABUI3VAAEAB//0KZAEKCmQBZQgAY/kDogABT+YZawAAAABbPw0A'
        'AAAAABAREhMUFRYXGBkaGxwdHh8gISIjJCUmJygpKissLS4vMDEyMzQ1NjdP5hlruLENAJQAAACUAAAAqsGr12sYqsGrQIWb'
        'CABFAACGo70AAEARNn/GEgoExhIKArV5ErUAcphJCAAAAAAD6AACAAD6AAoCAAD6AGUIAEUAAFQErAAAQAFexwpkAWUKZAEK'
        'AABr+QOiAAFP5hlrAAAAAFs/DQAAAAAAEBESExQVFhcYGRobHB0eHyAhIiMkJSYnKCkqKywtLi8wMTIzNDU2N1DmGWs6Rw0A'
        'lAAAAJQAAACqwatAhZuqwavXaxgIAEUAAIYyO0AAQBFoAcYSCgLGEgoEtXkStQByAAAIAAAAAAPoAAIAAPoAZQIAAPoACggA'
        'RQAAVCSOQABAAf7kCmQBCgpkAWUIAMb0A6IAAlDmGWsAAAAA90INAAAAAAAQERITFBUWFxgZGhscHR4fICEiIyQlJicoKSor'
        'LC0uLzAxMjM0NTY3UOYZa3VKDQCUAAAAlAAAAKrBq9drGKrBq0CFmwgARQAAhqSBAABAETW7xhIKBMYSCgK1eRK1AHKYSQgA'
        'AAAAA+gAAgAA+gAKAgAA+gBlCABFAABUBkQAAEABXS8KZAFlCmQBCgAAzvQDogACUOYZawAAAAD3Qg0AAAAAABAREhMUFRYX'
        'GBkaGxwdHh8gISIjJCUmJygpKissLS4vMDEyMzQ1NjdR5hlr/00NAJQAAACUAAAAqsGrQIWbqsGr12sYCABFAACGNiJAAEAR'
        'ZBrGEgoCxhIKBLV5ErUAcgAACAAAAAAD6AACAAD6AGUCAAD6AAoIAEUAAFQoR0AAQAH7KwpkAQoKZAFlCABy7AOiAANR5hlr'
        'AAAAAEpKDQAAAAAAEBESExQVFhcYGRobHB0eHyAhIiMkJSYnKCkqKywtLi8wMTIzNDU2N1HmGWtHUg0AlAAAAJQAAACqwavX'
        'axiqwatAhZsIAEUAAIakggAAQBE1usYSCgTGEgoCtXkStQBymEkIAAAAAAPoAAIAAPoACgIAAPoAZQgARQAAVAiNAABAAVrm'
        'CmQBZQpkAQoAAHrsA6IAA1HmGWsAAAAASkoNAAAAAAAQERITFBUWFxgZGhscHR4fICEiIyQlJicoKSorLC0uLzAxMjM0NTY3'
        'VOYZa0IPCQCUAAAAlAAAAKrBq9drGKrBq0CFmwgARQAAhqSOAABAETWuxhIKBMYSCgK1eRK1AHKYSQgAAAAAA+gAAgAA+gAK'
        'AgAA+gBlCABFAABUDXNAAEABFgAKZAFlCmQBCggAdfgAzAAA2JSopgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAABU5hlrbxAJAJQAAACUAAAAqsGrQIWbqsGr12sYCABFAACGP/FAAEARWkvGEgoCxhIKBLV5'
        'ErUAcgAACAAAAAAD6AACAAD6AGUCAAD6AAoIAEUAAFQyowAAQAEw0ApkAQoKZAFlAAB9+ADMAADYlKimAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAFTmGWuDBQ4AXAAAAFwAAACqwavXaxiqwatAhZsIAEUA'
        'AE6lqAAAQBE0zMYSCgTGEgoCmwkStQA6iocIAAAAAAPoAAIAAPoACgIAAPoAZQgGAAEIAAYEAAECAAD6AGUKZAFlAAAAAAAA'
        'CmQBClTmGWuSHQ4AXAAAAFwAAACqwatAhZuqwavXaxgIAEUAAE5BCkAAQBFZasYSCgLGEgoEmwkStQA6AAAIAAAAAAPoAAIA'
        'APoAZQIAAPoACggGAAEIAAYEAAECAAD6AAoKZAEKAAAAAAAACmQBZVTmGWsyIA4AXAAAAFwAAACqwatAhZuqwavXaxgIAEUA'
        'AE5BC0AAQBFZacYSCgLGEgoEmwkStQA6AAAIAAAAAAPoAAIAAPoAZQIAAPoACggGAAEIAAYEAAICAAD6AAoKZAEKAgAA+gBl'
        'CmQBZVTmGWt4IA4AXAAAAFwAAACqwavXaxiqwatAhZsIAEUAAE6lqgAAQBE0ysYSCgTGEgoCmwkStQA6h4IIAAAAAAPoAAIA'
        'APoACgIAAPoAZQgGAAEIAAYEAAICAAD6AGUKZAFlAgAA+gAKCmQBClXmGWsUGgkAlAAAAJQAAACqwavXaxiqwatAhZsIAEUA'
        'AIaoHgAAQBEyHsYSCgTGEgoCtXkStQBymEkIAAAAAAPoAAIAAPoACgIAAPoAZQgARQAAVA3uQABAARWFCmQBZQpkAQoIAPKq'
        'AMwAAUzht6YAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVeYZaxMdCQCUAAAA'
        'lAAAAKrBq0CFm6rBq9drGAgARQAAhkEcQABAEVkgxhIKAsYSCgS1eRK1AHIAAAgAAAAAA+gAAgAA+gBlAgAA+gAKCABFAABU'
        'M6QAAEABL88KZAEKCmQBZQAA+qoAzAABTOG3pgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAABW5hlr9yYJAJQAAACUAAAAqsGr12sYqsGrQIWbCABFAACGq84AAEARLm7GEgoExhIKArV5ErUAcphJCAAAAAAD'
        '6AACAAD6AAoCAAD6AGUIAEUAAFQPZkAAQAEUDQpkAWUKZAEKCAALXQDMAAIkLsemAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAFbmGWtXKgkAlAAAAJQAAACqwatAhZuqwavXaxgIAEUAAIZCUEAAQBFX7MYS'
        'CgLGEgoEtXkStQByAAAIAAAAAAPoAAIAAPoAZQIAAPoACggARQAAVDbrAABAASyICmQBCgpkAWUAABNdAMwAAiQux6YAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
    ),
    'baseline-external-underlay.pcap': (
        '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'
    ),
}

SURVIVOR_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic-survivor-vxlan.pcap"


def _synthetic_survivor_pcap(*, local_mac="02:00:00:fa:00:0b", local_ip="10.100.1.11",
                            local_vtep="198.18.10.2", vni=1000, timestamp=1700000000):
    """Preserve the exact deterministic Standalone Single-VTEP fixture."""
    return _synthetic_icmp_pcap(local_mac=local_mac, local_ip=local_ip, local_vtep=local_vtep,
                               remote_mac="02:00:00:fa:00:65", remote_ip="10.100.1.101",
                               remote_vtep="198.18.10.4", tunnel_key=vni, timestamp=timestamp)


def _synthetic_icmp_pcap(*, local_mac, local_ip, local_vtep, remote_mac, remote_ip, remote_vtep,
                         tunnel_key, timestamp=1700000000, encapsulation="vxlan"):
    """Deterministic Ethernet/IPv4/UDP tunnel records, not live evidence.

    Twelve frames: three echo exchanges initiated by each endpoint.
    """
    def checksum(data):
        if len(data) % 2:
            data += b"\0"
        total = sum(struct.unpack(f"!{len(data) // 2}H", data))
        while total >> 16:
            total = (total & 0xffff) + (total >> 16)
        return (~total) & 0xffff

    def ipv4(source, destination, protocol, payload):
        header = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), 0, 0, 64, protocol, 0,
                             ipaddress.IPv4Address(source).packed, ipaddress.IPv4Address(destination).packed)
        return header[:10] + struct.pack("!H", checksum(header)) + header[12:] + payload

    def ethernet(source, destination, payload):
        return bytes.fromhex(destination.replace(":", "")) + bytes.fromhex(source.replace(":", "")) + b"\x08\x00" + payload

    endpoints = ((local_mac, local_ip, local_vtep, "02:00:00:00:00:02"),
                 (remote_mac, remote_ip, remote_vtep, "02:00:00:00:00:04"))
    result = bytearray(struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1))
    for initiator in (0, 1):
        for seq in (1, 2, 3):
            for kind in (8, 0):
                direction = initiator if kind == 8 else 1 - initiator
                smac, sip, svtep, outer_smac = endpoints[direction]
                dmac, dip, dvtep, outer_dmac = endpoints[1 - direction]
                echo = struct.pack("!BBHHH", kind, 0, 0, 100 + initiator, seq) + b"synthetic-survivor"
                echo = echo[:2] + struct.pack("!H", checksum(echo)) + echo[4:]
                inner = ethernet(smac, dmac, ipv4(sip, dip, 1, echo))
                if encapsulation == "vxlan":
                    tunnel = b"\x08\0\0\0" + tunnel_key.to_bytes(3, "big") + b"\0" + inner
                    port = 4789
                elif encapsulation == "geneve":
                    # One four-byte OVN-style option payload (8 bytes including option header).
                    option = bytes.fromhex("0102800100000001")
                    tunnel = b"\x02\0\x65\x58" + tunnel_key.to_bytes(3, "big") + b"\0" + option + inner
                    port = 6081
                else:
                    raise ValueError(encapsulation)
                udp = struct.pack("!HHHH", 49152, port, 8 + len(tunnel), 0) + tunnel
                frame = ethernet(outer_smac, outer_dmac, ipv4(svtep, dvtep, 17, udp))
                result.extend(struct.pack("<IIII", timestamp, 0, len(frame), len(frame)))
                result.extend(frame)
                timestamp += 1
    return bytes(result)


# Distinct synthetic UUIDs and a non-VXLAN tunnel key, independent of runtime.
_GENEVE_DP = "11111111-1111-4111-8111-111111111111"
_GENEVE_A = "22222222-2222-4222-8222-222222222222"
_GENEVE_B = "33333333-3333-4333-8333-333333333333"
_GENEVE_SURVIVOR = "44444444-4444-4444-8444-444444444444"
_GENEVE_KEY = 731


def _geneve_context(*, survivor=False, key=_GENEVE_KEY):
    port_a = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
    binding_a = _GENEVE_SURVIVOR if survivor else _GENEVE_A
    return {
        "a-to-b-geneve": {"tunnelKey": key, "datapathUUID": _GENEVE_DP,
                          "sourceLogicalPort": port_a, "destinationLogicalPort": "multi-vtep-local-b",
                          "sourcePortBindingUUID": binding_a, "destinationPortBindingUUID": _GENEVE_B},
        "b-to-a-geneve": {"tunnelKey": key, "datapathUUID": _GENEVE_DP,
                          "sourceLogicalPort": "multi-vtep-local-b", "destinationLogicalPort": port_a,
                          "sourcePortBindingUUID": _GENEVE_B, "destinationPortBindingUUID": binding_a},
    }


def _synthetic_geneve_pcap(*, survivor=False, key=_GENEVE_KEY):
    return _synthetic_icmp_pcap(local_mac="02:00:00:fb:00:0b" if survivor else "02:00:00:fb:00:0a",
                               local_ip="10.200.1.11" if survivor else "10.200.1.10",
                               local_vtep="198.18.11.2", remote_mac="02:00:00:fb:00:14",
                               remote_ip="10.200.1.20", remote_vtep="198.18.11.3",
                               tunnel_key=key, encapsulation="geneve")


class PacketReplayTests(unittest.TestCase):
    def test_real_captures_through_single_vtep_adapter(self):
        lab_runtime = Mock()
        adapter = single_vtep.build_standalone_single_vtep_forwarding_adapter(lab_runtime)
        paths = single_vtep.build_standalone_single_vtep_forwarding_profile().paths
        identities = []
        with tempfile.TemporaryDirectory() as directory:
            for name, encoded in CAPTURES.items():
                with self.subTest(capture=name):
                    path = Path(directory) / name
                    path.write_bytes(base64.b64decode(encoded))
                    decoded = adapter.read_captured_packet_data({"pcapPath": str(path)})
                    self.assertEqual({**single_vtep.replay_single_vtep_vxlan(path), "pcapPath": str(path)}, decoded)
                    self.assertEqual(lab_runtime.mock_calls, [])
                    self.assertEqual(decoded["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
                    self.assertEqual(len(decoded["packets"]), 12)
                    self.assertEqual(decoded["pcapIntegrity"], {
                        "structurallyValid": True, "recordCount": 16,
                        "decodedPacketCount": 12})
                    # The multi-VTEP decoder already supplies the same VXLAN schema.
                    multi = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=_geneve_context())
                    self.assertEqual(decoded["packets"], multi["packets"])
                    groups = {}
                    for descriptor in paths:
                        for kind in (0, 8):
                            matches = [p for p in decoded["packets"] if p["type"] == kind and _packet_matches_path(p, descriptor)]
                            group = {(p["id"], p["seq"]) for p in matches}
                            self.assertEqual(len(group), 3)
                            groups[descriptor.path_id, kind] = group
                            for field, wrong in (("encapsulation", "geneve"), ("vni", 999), ("sourceMac", "00:00:00:00:00:00"), ("outerSource", "192.0.2.1")):
                                self.assertFalse(_packet_matches_path(dict(matches[0], **{field: wrong}), descriptor))
                    identities.append(groups)
        self.assertEqual(identities[0], identities[1])

    def test_invalid_capture_structure_rejected(self):
        data = base64.b64decode(next(iter(CAPTURES.values())))
        cases = {
            "empty": b"", "header-only": data[:24],
            "bad-magic": b"BAD!" + data[4:],
            "bad-version": data[:4] + b"\x03\x00" + data[6:],
            "zero-snaplen": data[:16] + bytes(4) + data[20:],
            "truncated-header": data[:30], "truncated-frame": data[:-1],
            "bad-timestamp": data[:28] + b"\xff" * 4 + data[32:],
            "trailing-byte": data + b"\x00",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.pcap"
            with self.assertRaises(FileNotFoundError):
                single_vtep.replay_single_vtep_vxlan(path)
            for name, payload in cases.items():
                with self.subTest(case=name):
                    path.write_bytes(payload)
                    with self.assertRaises(ValueError):
                        single_vtep.replay_single_vtep_vxlan(path)

    def test_missing_decoder_integrity_rejected(self):
        import external_frr
        with patch("external_frr.decode_vxlan", return_value={"packets": []}):
            with self.assertRaisesRegex(single_vtep.LabError, "integrity evidence"):
                single_vtep.replay_single_vtep_vxlan(Path("unused.pcap"))

    def _phase_capture_payload(self, directory, phase, *, label="baseline"):
        from unit.test_suite_execution import _Callbacks
        profile = single_vtep.build_standalone_single_vtep_forwarding_profile(phase)
        runtime = Mock()
        real_adapter = single_vtep.build_standalone_single_vtep_forwarding_adapter(runtime, phase=phase)
        files = {}
        for index, vantage in enumerate(profile.captures):
            path = Path(directory) / f"{label}-{vantage.vantage_id}.pcap"
            if phase == CONTROL_PLANE_PHASE_WITHDRAWN:
                path.write_bytes(SURVIVOR_FIXTURE.read_bytes() if index == 0 else
                                 _synthetic_survivor_pcap(timestamp=1700000100))
            else:
                path.write_bytes(base64.b64decode(list(CAPTURES.values())[index]))
            files[vantage.vantage_id] = path
        callbacks = _Callbacks(profile_id=profile.profile_id)
        _, synthetic_adapter = callbacks._build_forwarding_adapter(profile)
        adapter = replace(synthetic_adapter, read_captured_packet_data=lambda handle:
                          real_adapter.read_captured_packet_data({"pcapPath": str(files[handle["vantageID"]])}))
        required = tuple(p.path_id for p in profile.paths)
        payload = phase_forwarding_observations(execute_phase_attributed_forwarding(
            label=label, phase=phase, forwarding_profile=profile, forwarding_adapter=adapter, required_paths=required))
        self.assertEqual(runtime.mock_calls, [])
        return payload, files, required

    def test_binary_survivor_fixture_is_deterministic_and_phase_specific(self):
        self.assertEqual(SURVIVOR_FIXTURE.read_bytes(), _synthetic_survivor_pcap())
        decoded = single_vtep.replay_single_vtep_vxlan(SURVIVOR_FIXTURE, phase=CONTROL_PLANE_PHASE_WITHDRAWN)
        self.assertEqual(decoded["pcapIntegrity"], {"structurallyValid": True, "recordCount": 12, "decodedPacketCount": 12})
        for path in single_vtep.build_standalone_single_vtep_forwarding_profile(CONTROL_PLANE_PHASE_WITHDRAWN).paths:
            for kind in (0, 8):
                self.assertEqual(len([p for p in decoded["packets"] if p["type"] == kind and _packet_matches_path(p, path)]), 3)
        with self.assertRaisesRegex(RuntimeError, "missing attributed external VXLAN packets"):
            single_vtep.replay_single_vtep_vxlan(SURVIVOR_FIXTURE, phase=CONTROL_PLANE_PHASE_ACTIVE)

    def test_phase_forwarding_collection_and_independent_replay(self):
        # Standalone Single-VTEP recovery is not a standalone suite capability. The recovery
        # label exercises re-use of the active forwarding contract only.
        for label, phase in (("baseline", CONTROL_PLANE_PHASE_ACTIVE),
                             ("withdrawn", CONTROL_PLANE_PHASE_WITHDRAWN),
                             ("restored", CONTROL_PLANE_PHASE_ACTIVE),
                             ("recovery-forwarding", CONTROL_PLANE_PHASE_ACTIVE)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                payload, _, required = self._phase_capture_payload(directory, phase, label=label)
                # Round-trip independently persisted JSON; no runtime or replay mocks.
                import json
                payload = json.loads(json.dumps(payload))
                _validate_phase_forwarding_evidence(payload, profile_id=single_vtep.PROFILE_STANDALONE_SINGLE_VTEP,
                                                    required_paths=required, phase=phase, label=label)
                self.assertEqual(len(payload["paths"]), 2)
                self.assertTrue(all(len(p["observed"]["packetEvidence"]) == 12 for p in payload["paths"]))

    def test_independent_validator_reopens_original_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            payload, files, required = self._phase_capture_payload(directory, CONTROL_PLANE_PHASE_ACTIVE)
            path = files["ovn-underlay"]
            capture = payload["packetEvidenceByCapture"]["ovn-underlay"]
            validate = lambda: _validate_phase_forwarding_evidence(payload, profile_id=single_vtep.PROFILE_STANDALONE_SINGLE_VTEP, required_paths=required)
            validate()
            with patch.object(single_replay, "replay_single_vtep_vxlan", side_effect=ValueError("decoder failure")):
                with self.assertRaisesRegex(RuntimeError, "independent PCAP replay failed"):
                    validate()
            path.write_bytes(b"corrupt")
            with self.assertRaisesRegex(RuntimeError, "independent PCAP replay failed"):
                validate()
            path.unlink()
            with self.assertRaisesRegex(RuntimeError, "independent PCAP replay failed"):
                validate()
            del capture["pcapPath"]
            with self.assertRaisesRegex(RuntimeError, "original PCAP path"):
                validate()

    def test_wrong_phase_endpoint_vni_vtep_rejected_from_raw_capture(self):
        phase = CONTROL_PLANE_PHASE_WITHDRAWN
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong.pcap"
            for name, data in (("primary-in-withdrawn", base64.b64decode(next(iter(CAPTURES.values())))),
                               ("wrong-mac", _synthetic_survivor_pcap(local_mac="02:00:00:fa:00:ff")),
                               ("wrong-ip", _synthetic_survivor_pcap(local_ip="10.100.1.99")),
                               ("wrong-vni", _synthetic_survivor_pcap(vni=999)),
                               ("wrong-vtep", _synthetic_survivor_pcap(local_vtep="198.18.10.99"))):
                with self.subTest(case=name):
                    path.write_bytes(data)
                    with self.assertRaises(RuntimeError):
                        single_vtep.replay_single_vtep_vxlan(path, phase=phase)
                    from core.suite_cases import _replay_single_vtep_capture
                    with self.assertRaisesRegex(RuntimeError, "independent PCAP replay failed"):
                        _replay_single_vtep_capture("ovn-underlay", {"pcapPath": str(path)}, phase=phase)

    def test_forged_path_descriptors_and_attribution_rejected(self):
        phase = CONTROL_PLANE_PHASE_WITHDRAWN
        with tempfile.TemporaryDirectory() as directory:
            payload, _, required = self._phase_capture_payload(directory, phase, label="withdrawn")
            def validate(doc):
                _validate_phase_forwarding_evidence(doc, profile_id=single_vtep.PROFILE_STANDALONE_SINGLE_VTEP,
                                                    required_paths=required, phase=phase, label="withdrawn")
            validate(payload)
            for field, value in (("vxlanVNI", 999), ("outerSourceCandidates", ["192.0.2.1"]),
                                 ("outerDestinationCandidates", ["192.0.2.1"]), ("trafficDirection", "east-west"),
                                 ("requiredCaptureVantages", ["ovn-underlay"]), ("requiredCounterDirections", ["rx"])):
                with self.subTest(expectation=field):
                    forged = copy.deepcopy(payload)
                    item = forged["paths"][0]
                    item["expected"][field] = value
                    if field == "requiredCaptureVantages":
                        item["observed"]["matchedCaptureVantages"] = value
                    with self.assertRaisesRegex(RuntimeError, "trusted phase topology"):
                        validate(forged)
            for field in ("sourceEndpointID", "destinationEndpointID"):
                forged = copy.deepcopy(payload)
                forged["paths"][0][field] = "single-vtep-local-endpoint"
                with self.assertRaisesRegex(RuntimeError, "endpoint identity"):
                    validate(forged)
            forged = copy.deepcopy(payload)
            forged["paths"][0]["observed"]["packetEvidence"] = forged["paths"][1]["observed"]["packetEvidence"]
            with self.assertRaisesRegex(RuntimeError, "trusted phase replay"):
                validate(forged)
            forged = copy.deepcopy(payload)
            forged["phase"] = CONTROL_PLANE_PHASE_ACTIVE
            with self.assertRaisesRegex(RuntimeError, "phase identity"):
                validate(forged)
            forged = copy.deepcopy(payload)
            forged["captureVantages"][0]["capture_filter"] = "udp"
            with self.assertRaisesRegex(RuntimeError, "capture vantage descriptors"):
                validate(forged)
            forged = copy.deepcopy(payload)
            del forged["packetEvidenceByCapture"]["external-underlay"]
            with self.assertRaisesRegex(RuntimeError, "capture coverage"):
                validate(forged)

    def test_collection_rejects_forged_single_vtep_profile_before_runtime_access(self):
        from core.suite_cases import _validate_forwarding_profile
        profile = single_vtep.build_standalone_single_vtep_forwarding_profile(CONTROL_PLANE_PHASE_WITHDRAWN)
        required = tuple(p.path_id for p in profile.paths)
        for changes in ({"source_workload_mac": single_vtep.LOCAL_MAC}, {"source_workload_ip": single_vtep.LOCAL_IP},
                        {"expected_vxlan_vni": 999}, {"expected_outer_sources": ("192.0.2.1",)}):
            forged = replace(profile, paths=(replace(profile.paths[0], **changes), profile.paths[1]))
            with self.assertRaisesRegex(RuntimeError, "trusted phase topology"):
                _validate_forwarding_profile(forged, phase=CONTROL_PLANE_PHASE_WITHDRAWN, required_paths=required)

    def test_independent_validator_rejects_inconsistent_evidence(self):
        from core.suite_cases import _replay_single_vtep_capture
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.pcap"
            first, second = map(base64.b64decode, CAPTURES.values())
            path.write_bytes(first)
            original = {**single_vtep.replay_single_vtep_vxlan(path), "pcapPath": str(path)}
            _replay_single_vtep_capture("ovn-underlay", original)
            for field in ("sha256", "pcapIntegrity", "packets"):
                with self.subTest(missing=field):
                    changed = copy.deepcopy(original)
                    del changed[field]
                    with self.assertRaisesRegex(RuntimeError, field + " mismatch"):
                        _replay_single_vtep_capture("ovn-underlay", changed)
            changed = copy.deepcopy(original)
            changed["sha256"] = "0" * 64
            with self.assertRaisesRegex(RuntimeError, "sha256 mismatch"):
                _replay_single_vtep_capture("ovn-underlay", changed)
            for field in ("recordCount", "decodedPacketCount", "structurallyValid"):
                with self.subTest(integrity=field):
                    changed = copy.deepcopy(original)
                    changed["pcapIntegrity"][field] = 1
                    with self.assertRaisesRegex(RuntimeError, "pcapIntegrity mismatch"):
                        _replay_single_vtep_capture("ovn-underlay", changed)
            for field in ("vni", "outerSource", "outerDestination", "sourceMac",
                          "destinationMac", "sourceIp", "destinationIp", "type", "id", "seq", "encapsulation"):
                with self.subTest(packet=field):
                    changed = copy.deepcopy(original)
                    changed["packets"][0][field] = "forged"
                    with self.assertRaisesRegex(RuntimeError, "packets mismatch"):
                        _replay_single_vtep_capture("ovn-underlay", changed)
            path.write_bytes(second)
            self.assertEqual(single_vtep.replay_single_vtep_vxlan(path)["packets"], original["packets"])
            with self.assertRaisesRegex(RuntimeError, "sha256 mismatch"):
                _replay_single_vtep_capture("ovn-underlay", original)


class StandaloneMultiVTEPGeneveContextTests(unittest.TestCase):
    def test_runtime_context_collector_for_active_and_survivor(self):
        for survivor in (False, True):
            with self.subTest(survivor=survivor):
                context = _geneve_context(survivor=survivor)
                runtime = multi_vtep.StandaloneMultiVtep(Path("/unused"), execute=False)
                binding_a = _GENEVE_SURVIVOR if survivor else _GENEVE_A
                port_a = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
                responses = [Mock(stdout=value) for value in (binding_a, _GENEVE_B, _GENEVE_DP,
                                                               _GENEVE_DP, str(_GENEVE_KEY))]
                with patch.object(runtime, "ovn_a", side_effect=responses) as sb:
                    self.assertEqual(runtime.read_geneve_path_context(survivor=survivor), context)
                    from unittest.mock import call
                    self.assertEqual(sb.call_args_list, [
                        call("ovn-sbctl", "--bare", "--columns=_uuid", "find", "Port_Binding", f"logical_port={port_a}", "up=true"),
                        call("ovn-sbctl", "--bare", "--columns=_uuid", "find", "Port_Binding", "logical_port=multi-vtep-local-b", "up=true"),
                        call("ovn-sbctl", "--bare", "--columns=datapath", "find", "Port_Binding", f"logical_port={port_a}", "up=true"),
                        call("ovn-sbctl", "--bare", "--columns=datapath", "find", "Port_Binding", "logical_port=multi-vtep-local-b", "up=true"),
                        call("ovn-sbctl", "--if-exists", "get", "Datapath_Binding", _GENEVE_DP, "tunnel_key"),
                    ])

    def test_geneve_replay_without_runtime_for_active_and_survivor(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "geneve.pcap"
            for survivor in (False, True):
                with self.subTest(survivor=survivor):
                    context = _geneve_context(survivor=survivor)
                    raw = _synthetic_geneve_pcap(survivor=survivor)
                    path.write_bytes(raw)
                    # Real binary decode; any runtime call is a test failure.
                    with patch.object(multi_vtep.StandaloneMultiVtep, "read_geneve_path_context", side_effect=AssertionError("runtime access")), \
                         patch.object(multi_vtep, "docker_exec", side_effect=AssertionError("runtime access")), \
                         patch.object(multi_vtep.subprocess, "run", side_effect=AssertionError("runtime access")):
                        result = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context, survivor=survivor)
                    self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
                    self.assertEqual(result["pcapIntegrity"], {"structurallyValid": True, "recordCount": 12, "decodedPacketCount": 12})
                    self.assertEqual(result["geneveSBDBContext"], context)
                    self.assertEqual(result["packets"], multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context, survivor=survivor)["packets"])
                    port_a = "multi-vtep-survivor-a" if survivor else "multi-vtep-local-a"
                    a_ip = "10.200.1.11" if survivor else "10.200.1.10"
                    pairs = {}
                    for packet in result["packets"]:
                        self.assertEqual(packet["encapsulation"], "geneve")
                        self.assertEqual(packet["tunnelKey"], _GENEVE_KEY)
                        self.assertEqual(packet["datapathUUID"], "unqualified")
                        self.assertEqual(packet["sourcePortBindingUUID"], "unqualified")
                        self.assertEqual(packet["destinationPortBindingUUID"], "unqualified")
                        a_to_b = packet["sourceIp"] == a_ip
                        self.assertEqual(packet["sourceLogicalPort"], port_a if a_to_b else "multi-vtep-local-b")
                        self.assertEqual(packet["destinationLogicalPort"], "multi-vtep-local-b" if a_to_b else port_a)
                        pairs.setdefault((a_to_b, packet["type"]), set()).add((packet["id"], packet["seq"]))
                    self.assertEqual(len(pairs), 4)
                    self.assertTrue(all(len(group) == 3 for group in pairs.values()))
                    self.assertEqual(pairs[True, 8], pairs[False, 0])
                    self.assertEqual(pairs[False, 8], pairs[True, 0])
                    if not survivor:
                        for descriptor in multi_vtep.build_standalone_multi_vtep_forwarding_profile(context).paths[:2]:
                            self.assertEqual(sum(_packet_matches_path(p, descriptor) for p in result["packets"]), 6)

    def test_geneve_attribution_rejects_evpn_vtep_addresses(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "geneve.pcap"
            context = _geneve_context()
            raw = _synthetic_geneve_pcap()
            path.write_bytes(raw)
            decoded = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context)
            for descriptor in multi_vtep.build_standalone_multi_vtep_forwarding_profile(context).paths[:2]:
                self.assertEqual(sum(_packet_matches_path(p, descriptor) for p in decoded["packets"]), 6)
            path.write_bytes(_synthetic_icmp_pcap(local_mac="02:00:00:fb:00:0a", local_ip="10.200.1.10",
                local_vtep="198.18.10.2", remote_mac="02:00:00:fb:00:14", remote_ip="10.200.1.20",
                remote_vtep="198.18.20.2", tunnel_key=_GENEVE_KEY, encapsulation="geneve"))
            decoded = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context)
            self.assertEqual(len(decoded["packets"]), 12)
            for descriptor in multi_vtep.build_standalone_multi_vtep_forwarding_profile(context).paths[:2]:
                self.assertFalse(any(_packet_matches_path(p, descriptor) for p in decoded["packets"]))

    def test_live_adapter_collects_explicit_context_and_preserves_output(self):
        with tempfile.TemporaryDirectory() as directory:
            for survivor in (False, True):
                with self.subTest(survivor=survivor):
                    label = "lifecycle-withdrawn" if survivor else "baseline"
                    vantage = "ovn-a-geneve"
                    path = Path(directory) / f"{label}-{vantage}.pcap"
                    path.write_bytes(_synthetic_geneve_pcap(survivor=survivor))
                    runtime = Mock(evidence=Path(directory), run_identity="offline")
                    context = _geneve_context(survivor=survivor)
                    runtime.read_geneve_path_context.return_value = context
                    adapter = multi_vtep.build_standalone_multi_vtep_forwarding_adapter(runtime, survivor=survivor)
                    result = adapter.read_captured_packet_data({"pcapPath": str(path), "captureLabel": label, "vantageID": vantage})
                    decoded = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context, survivor=survivor)
                    self.assertEqual({k: result[k] for k in decoded}, decoded)
                    self.assertEqual(result["pcapPath"], str(path))
                    self.assertEqual(result["geneveContextReceipt"]["runIdentity"], "offline")
                    self.assertEqual(result["geneveContextReceipt"]["pcapSHA256"], hashlib.sha256(path.read_bytes()).hexdigest())
                    from unittest.mock import call
                    self.assertEqual(runtime.mock_calls, [call.read_geneve_path_context(survivor=survivor)])

    def _bound_captures(self, directory, *, phase="active", label="baseline", run="run-1"):
        survivor = phase == "withdrawn"
        context = _geneve_context(survivor=survivor)
        captures = {}
        for vantage in multi_vtep.build_standalone_multi_vtep_forwarding_profile().captures:
            v = vantage.vantage_id
            path = Path(directory) / f"{label}-{v}.pcap"
            path.write_bytes(_synthetic_geneve_pcap(survivor=survivor))
            decoded = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=context, survivor=survivor)
            captures[v] = multi_vtep.bind_multi_vtep_geneve_context(decoded, run_identity=run, phase=phase,
                                                              label=label, vantage_id=v, pcap_path=str(path))
        return captures

    def test_persisted_context_json_round_trip_all_forwarding_phases(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            for phase, label in (("active", "baseline"), ("withdrawn", "lifecycle-withdrawn"),
                                 ("active", "lifecycle-active"), ("active", "recovery-active")):
                with self.subTest(label=label):
                    captures = self._bound_captures(directory, phase=phase, label=label)
                    persisted = json.loads(json.dumps(captures))
                    self.assertEqual(multi_vtep.validate_multi_vtep_geneve_capture_contexts(
                        persisted, phase=phase, label=label, run_identity="run-1"),
                        _geneve_context(survivor=phase == "withdrawn"))

    def _binary_multi_vtep_phase(self, directory, *, phase, label, required):
        from unit.test_suite_execution import _Callbacks
        context = _geneve_context(survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN, key=100)
        profile = multi_vtep.build_standalone_multi_vtep_phase_forwarding_profile(context, phase=phase, required_paths=required)
        _, synthetic = _Callbacks(profile_id=profile.profile_id)._build_forwarding_adapter(profile)
        captures = {}
        for vantage in multi_vtep.multi_vtep_capture_descriptors(required):
            v = vantage.vantage_id
            path = next(p for p in profile.paths if v in p.required_capture_vantages)
            raw = _synthetic_icmp_pcap(local_mac=path.source_workload_mac, local_ip=path.source_workload_ip,
                         local_vtep=path.expected_outer_sources[0], remote_mac=path.destination_workload_mac,
                         remote_ip=path.destination_workload_ip, remote_vtep=path.expected_outer_destinations[0],
                         tunnel_key=100 if path.expected_encapsulation == "geneve" else path.expected_vxlan_vni,
                         encapsulation=path.expected_encapsulation)
            capture = Path(directory) / f"{label}-{v}.pcap"
            capture.write_bytes(raw)
            replay = multi_vtep.replay_standalone_multi_vtep_underlay(capture, geneve_context_by_path=context,
                         survivor=phase == CONTROL_PLANE_PHASE_WITHDRAWN)
            captures[v] = multi_vtep.bind_multi_vtep_geneve_context(replay, run_identity="run-binary", phase=phase,
                          label=label, vantage_id=v, pcap_path=str(capture))
        adapter = replace(synthetic, read_captured_packet_data=lambda handle: captures[handle["vantageID"]])
        return phase_forwarding_observations(execute_phase_attributed_forwarding(
            label=label, phase=phase, forwarding_profile=profile, forwarding_adapter=adapter, required_paths=required))

    def test_independent_multi_vtep_binary_replay_all_four_phases(self):
        lifecycle = multi_vtep.build_standalone_multi_vtep_lifecycle_profile().required_forwarding_paths_by_phase
        for label, phase, required in (("baseline", "active", lifecycle["active"]),
              ("lifecycle-withdrawn", "withdrawn", lifecycle["withdrawn"]),
              ("lifecycle-active", "active", lifecycle["active"]),
              ("recovery-active", "active", multi_vtep.build_standalone_multi_vtep_recovery_profile().required_forwarding_paths)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                payload = self._binary_multi_vtep_phase(directory, phase=phase, label=label, required=required)
                # Relocation is explicit, never a rewrite of the archived evidence.
                import shutil, json
                relocated = Path(directory) / "relocated"
                relocated.mkdir()
                for path in Path(directory).glob("*.pcap"): shutil.move(path, relocated / path.name)
                doc = json.loads(json.dumps(payload))
                with patch.object(multi_vtep.subprocess, "run", side_effect=AssertionError("runtime access")):
                    _validate_phase_forwarding_evidence(doc, profile_id=multi_vtep.PROFILE_STANDALONE_MULTI_VTEP,
                        required_paths=required, phase=phase, label=label, run_identity="run-binary", evidence_dir=relocated)

    def test_independent_multi_vtep_binary_replay_rejects_changed_files_and_attribution(self):
        required = multi_vtep.build_standalone_multi_vtep_lifecycle_profile().required_forwarding_paths_by_phase["active"]
        with tempfile.TemporaryDirectory() as directory:
            payload = self._binary_multi_vtep_phase(directory, phase="active", label="baseline", required=required)
            def validate(doc):
                _validate_phase_forwarding_evidence(doc, profile_id=multi_vtep.PROFILE_STANDALONE_MULTI_VTEP,
                    required_paths=required, run_identity="run-binary", evidence_dir=directory)
            validate(payload)
            capture = Path(directory) / "baseline-ovn-a-geneve.pcap"
            raw = capture.read_bytes()
            for corrupted in (b"truncated", raw[:4] + b"\x03\x00" + raw[6:],
                              raw[:28] + struct.pack("<I", 1000000) + raw[32:], raw[:-1],
                              _synthetic_geneve_pcap(key=101)):
                capture.write_bytes(corrupted)
                with self.assertRaises(RuntimeError): validate(payload)
            capture.unlink()
            with self.assertRaises(RuntimeError): validate(payload)
            capture.symlink_to(Path(directory) / "baseline-ovn-b-geneve.pcap")
            with self.assertRaises(RuntimeError): validate(payload)
            capture.unlink()
            capture.write_bytes(raw)
            for mutation in ("packets", "expected", "sourceEndpointID", "attribution"):
                forged = copy.deepcopy(payload)
                if mutation == "packets": forged["packetEvidenceByCapture"]["ovn-a-geneve"]["packets"][0]["id"] += 1
                elif mutation == "expected": forged["paths"][0]["expected"]["vxlanVNI"] = 999
                elif mutation == "sourceEndpointID": forged["paths"][0]["sourceEndpointID"] = "foreign"
                else: forged["paths"][0]["observed"]["packetEvidence"].pop()
                with self.assertRaises(RuntimeError): validate(forged)
            validate(payload)

    def test_persisted_context_rejects_missing_corrupt_or_substituted_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            captures = self._bound_captures(directory)
            v = "ovn-a-geneve"
            for field in ("geneveContextReceipt", "geneveSBDBContext", "pcapPath", "sha256"):
                with self.subTest(missing=field):
                    bad = copy.deepcopy(captures)
                    del bad[v][field]
                    with self.assertRaises(RuntimeError):
                        multi_vtep.validate_multi_vtep_geneve_capture_contexts(bad, phase="active", label="baseline", run_identity="run-1")
            for field, value in (("runIdentity", "old-run"), ("profileID", single_vtep.PROFILE_STANDALONE_SINGLE_VTEP),
                                 ("phase", "withdrawn"), ("captureLabel", "recovery-active"),
                                 ("vantageID", "ovn-b-geneve"), ("pcapSHA256", "0" * 64),
                                 ("contextSHA256", "0" * 64), ("bindingSHA256", "0" * 64)):
                with self.subTest(field=field):
                    bad = copy.deepcopy(captures)
                    bad[v]["geneveContextReceipt"][field] = value
                    with self.assertRaisesRegex(RuntimeError, "binding mismatch"):
                        multi_vtep.validate_multi_vtep_geneve_capture_contexts(bad, phase="active", label="baseline", run_identity="run-1")
            for field, value in (("sha256", "0" * 64), ("pcapPath", captures["ovn-b-geneve"]["pcapPath"])):
                bad = copy.deepcopy(captures)
                bad[v][field] = value
                with self.assertRaises(RuntimeError):
                    multi_vtep.validate_multi_vtep_geneve_capture_contexts(bad, phase="active", label="baseline", run_identity="run-1")
            bad = copy.deepcopy(captures)
            bad[v]["geneveSBDBContext"] = _geneve_context(key=732)
            with self.assertRaisesRegex(RuntimeError, "binding mismatch"):
                multi_vtep.validate_multi_vtep_geneve_capture_contexts(bad, phase="active", label="baseline", run_identity="run-1")
            bad = copy.deepcopy(captures)
            del bad[v]
            with self.assertRaisesRegex(RuntimeError, "vantage coverage"):
                multi_vtep.validate_multi_vtep_geneve_capture_contexts(bad, phase="active", label="baseline", run_identity="run-1")

    def test_persisted_context_rejects_consistently_rehashed_wrong_run_and_phase(self):
        with tempfile.TemporaryDirectory() as directory:
            old = self._bound_captures(directory, run="old-run")
            restored = self._bound_captures(directory, label="lifecycle-active")
            withdrawn = self._bound_captures(directory, phase="withdrawn", label="lifecycle-withdrawn")
            for captures in (old, restored, withdrawn):
                with self.subTest(receipt=next(iter(captures.values()))["geneveContextReceipt"]):
                    with self.assertRaises(RuntimeError):
                        multi_vtep.validate_multi_vtep_geneve_capture_contexts(captures, phase="active", label="baseline", run_identity="run-1")

    def test_persisted_context_rejects_valid_but_different_vantage_context(self):
        with tempfile.TemporaryDirectory() as directory:
            v = "ovn-b-geneve"
            different_binding = _geneve_context()
            different_binding["a-to-b-geneve"]["sourcePortBindingUUID"] = _GENEVE_SURVIVOR
            different_binding["b-to-a-geneve"]["destinationPortBindingUUID"] = _GENEVE_SURVIVOR
            for context in (_geneve_context(key=732), different_binding):
                captures = self._bound_captures(directory)
                capture = {**captures[v], "geneveSBDBContext": context}
                captures[v] = multi_vtep.bind_multi_vtep_geneve_context(capture, run_identity="run-1", phase="active",
                    label="baseline", vantage_id=v, pcap_path=capture["pcapPath"])
                with self.assertRaisesRegex(RuntimeError, "differs across capture vantages"):
                    multi_vtep.validate_multi_vtep_geneve_capture_contexts(captures, phase="active", label="baseline", run_identity="run-1")

    def test_persisted_context_rejects_mixed_capture_directories(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as other:
            captures = self._bound_captures(directory)
            v = "ovn-b-geneve"
            captures[v] = self._bound_captures(other)[v]
            with self.assertRaisesRegex(RuntimeError, "evidence directories differ"):
                multi_vtep.validate_multi_vtep_geneve_capture_contexts(captures, phase="active", label="baseline", run_identity="run-1")

    def test_missing_malformed_or_wrong_phase_context_fails_before_decode(self):
        cases = [None, {}, {"a-to-b-geneve": _geneve_context()["a-to-b-geneve"]}, _geneve_context(survivor=True)]
        for field, value in (("tunnelKey", True), ("tunnelKey", "731"), ("tunnelKey", 0),
                             ("tunnelKey", 0x1000000), ("tunnelKey", 732), ("datapathUUID", "invalid"),
                             ("datapathUUID", _GENEVE_A), ("sourcePortBindingUUID", _GENEVE_B),
                             ("sourcePortBindingUUID", _GENEVE_SURVIVOR), ("sourceLogicalPort", "wrong")):
            ctx = _geneve_context()
            ctx["a-to-b-geneve"][field] = value
            cases.append(ctx)
        for context in cases:
            with self.subTest(context=context), patch.object(multi_replay, "_underlay_decoder_module") as loader:
                with self.assertRaises(multi_vtep.LabError):
                    multi_vtep.replay_standalone_multi_vtep_underlay(Path("/unused.pcap"), geneve_context_by_path=context)
                loader.assert_not_called()

    def test_wrong_tunnel_key_and_wrong_endpoint_are_not_attributed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "geneve.pcap"
            for raw in (_synthetic_geneve_pcap(key=_GENEVE_KEY + 1), _synthetic_geneve_pcap(survivor=True)):
                path.write_bytes(raw)
                result = multi_vtep.replay_standalone_multi_vtep_underlay(path, geneve_context_by_path=_geneve_context())
                self.assertEqual(result["packets"], [])
                self.assertEqual(result["pcapIntegrity"]["recordCount"], 12)
                self.assertEqual(result["pcapIntegrity"]["decodedPacketCount"], 0)

    def test_collector_rejects_mismatched_datapaths_and_out_of_range_key(self):
        runtime = multi_vtep.StandaloneMultiVtep(Path("/unused"), execute=False)
        for datapath_b, key in ((_GENEVE_A, _GENEVE_KEY), (_GENEVE_DP, 0x1000000)):
            responses = [Mock(stdout=value) for value in (_GENEVE_A, _GENEVE_B, _GENEVE_DP, datapath_b, str(key))]
            with self.subTest(datapath_b=datapath_b, key=key), patch.object(runtime, "ovn_a", side_effect=responses):
                with self.assertRaises(multi_vtep.LabError):
                    runtime.read_geneve_path_context()
