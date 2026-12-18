"""Synthetic packet regression, not live qualification evidence."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from dataclasses import replace

from core import suite_cases as core
from evidence import kubernetes_forwarding as f
from evidence.kubernetes import validate_cni_phase
from profiles.kubernetes_multi_vtep import profile as p
from unit.test_kubernetes_evidence import RUN, deployment, cni_fixture, uid
from unit.test_packet_replay import _synthetic_icmp_pcap


def table(columns, rows):
    return json.dumps({"headings": list(columns), "data": rows})


def u(value):
    return ["uuid", value]


def context_fixture(expected, cni, label):
    identities = validate_cni_phase(cni, expected=expected, run_identity=RUN, phase=f.PHASES[label])
    dp = uid("k8s-datapath")
    return {"schema": f.SCHEMA, "profileID": p.PROFILE_ID, "runIdentity": RUN, "label": label,
            "cniPhaseSHA256": f.digest(cni), "nodes": [{"kind": "Node", "metadata": {"name": w["name"],
                "uid": w["nodeUID"], "labels": {"evpn.e2e/owner": expected["owner"]}}, "status": {"addresses": [
                    {"type": "InternalIP", "address": w["geneveIP"]}]}} for w in expected["workers"]],
            "chassis": table(f.CHASSIS_COLUMNS, [[u(w["chassisUUID"]), w["chassis"], w["name"], u(uid(w["name"]+"-encap"))] for w in expected["workers"]]),
            "encaps": table(f.ENCAP_COLUMNS, [[u(uid(w["name"]+"-encap")), "geneve", w["geneveIP"], w["chassis"]] for w in expected["workers"]]),
            "portBindings": table(f.PB_COLUMNS, [[u(i["binding"]["uuid"]), i["binding"]["logicalPort"],
                u(i["binding"]["chassisUUID"]), True, u(dp)] for i in identities.values()]),
            "datapaths": table(f.DP_COLUMNS, [[u(dp), ["map", [["logical-switch", uid("switch")]]], 71]])}


class KubernetesForwardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.expected = deployment()
        for w, ip in zip(self.expected["workers"], ("172.18.0.3", "172.18.0.4")):
            w["geneveIP"] = ip
        self.cni = cni_fixture(self.expected)["phases"]
        self.write(p.DEPLOYMENT_ARTIFACT, self.expected)
        for phase, value in self.cni.items():
            self.write(f"k8s-cni-phase-{phase}.json", value)

    def write(self, name, value):
        (self.directory / name).write_text(json.dumps(value), encoding="utf-8")

    def context(self, label):
        cni = self.cni[f.PHASES[label]]
        raw = context_fixture(self.expected, cni, label)
        self.write(f"k8s-forwarding-context-{label}.json", raw)
        return raw, f.reconstruct_context(raw, expected=self.expected, cni_phase=cni, run_identity=RUN, label=label)

    def capture(self, label, profile, context, raw):
        # One synthetic bidirectional ICMP stream per endpoint pair. Capture
        # precisely those streams which belong to each required vantage.
        streams = {}
        for path in profile.paths:
            pair = tuple(sorted((path.source_endpoint, path.destination_endpoint)))
            if pair not in streams:
                streams[pair] = (_synthetic_icmp_pcap(local_mac=path.source_workload_mac, local_ip=path.source_workload_ip,
                    local_vtep=path.expected_outer_sources[0], remote_mac=path.destination_workload_mac,
                    remote_ip=path.destination_workload_ip, remote_vtep=path.expected_outer_destinations[0],
                    tunnel_key=path.expected_vxlan_vni or context["geneveContext"]["a-to-b-geneve"]["tunnelKey"],
                    encapsulation=path.expected_encapsulation), path.required_capture_vantages)
        results = {}
        for v in profile.captures:
            chunks = [raw for raw, vantages in streams.values() if v.vantage_id in vantages]
            self.assertTrue(chunks)
            path = self.directory / f"{label}-{v.vantage_id}.pcap"
            path.write_bytes(chunks[0][:24]+b"".join(chunk[24:] for chunk in chunks))
            replayed = f.replay_capture(path, context=context)
            count = replayed["pcapIntegrity"]["recordCount"]
            log = f"{count} packets captured\n{count} packets received by filter\n0 packets dropped by kernel\n"
            (self.directory / f"{label}-{v.vantage_id}-capture.log").write_text(log)
            replayed["captureLogSHA256"] = hashlib.sha256(log.encode()).hexdigest()
            replayed["captureStatistics"] = f.capture_statistics(log, count)
            results[v.vantage_id] = f.capture_receipt(replayed, raw=raw, run_identity=RUN, label=label,
                                                       vantage=v.vantage_id, pcap_path=str(path))
        return results

    def observe(self, label):
        raw, context = self.context(label)
        profile = f.build_profile(context, label=label)
        captures = self.capture(label, profile, context, raw)
        def native(chassis, encapsulation):
            path = next(p for p in profile.paths if p.source_chassis == chassis and p.expected_encapsulation == encapsulation)
            options = {"key": "flow", "local_ip": "flow", "remote_ip": "flow", "dst_port": "4789"}
            if path.expected_encapsulation == "geneve":
                options = {"key": "flow", "local_ip": path.expected_outer_sources[0], "remote_ip": path.expected_outer_destinations[0]}
            key = path.source_chassis + path.expected_encapsulation
            return {"name": "tunnel-"+key, "uuid": uid(key), "type": path.expected_encapsulation,
                "portName": "port-"+key, "ofport": 5 if path.expected_encapsulation == "vxlan" else 6,
                "bridge": "br-int", "options": options, "sourceChassis": path.source_chassis}
        counter = Mock(side_effect=[{str(port): {"rx packets": n, "tx packets": n} for port in (5,6)} for n in (10,10,20,20)])
        adapter = core.ForwardingPrimitiveAdapter(read_native_tunnel_identity=native, read_tunnel_counters=counter,
            resolve_capture_namespace_identity=lambda vantage: {"vantage": vantage},
            start_bounded_packet_capture=lambda label, vantage, target, flt: vantage,
            wait_capture_readiness=Mock(), assert_capture_running=Mock(), verify_capture_namespace_identity=Mock(),
            generate_workload_traffic=lambda path: {"received": 3}, verify_workload_connectivity=Mock(),
            stop_packet_capture=lambda handles: {"complete": True}, read_captured_packet_data=lambda handle: captures[handle],
            persist_observation=Mock())
        required = tuple(path.path_id for path in profile.paths)
        result = core.execute_phase_attributed_forwarding(label=label, phase=profile.paths[0].observation_phase,
            forwarding_profile=profile, forwarding_adapter=adapter, required_paths=required, kubernetes_context=context)
        self.assertEqual(adapter.verify_workload_connectivity.call_count, len(profile.paths))
        self.verify(result, label, profile)
        return result, profile, raw, context

    def verify(self, result, label, profile):
        core._validate_phase_forwarding_evidence(result, profile_id=p.PROFILE_ID,
            required_paths=tuple(path.path_id for path in profile.paths), phase=profile.paths[0].observation_phase,
            label=label, run_identity=RUN, evidence_dir=self.directory)

    def test_all_phases_shared_engine_and_independent_replay(self):
        for label, count in (("baseline",6), ("lifecycle-before",5), ("lifecycle-withdrawn",5), ("lifecycle-active",6), ("recovery-active",4)):
            with self.subTest(label=label):
                result, profile, raw, context = self.observe(label)
                self.assertEqual(len(result["paths"]),count)
                self.assertEqual(len(profile.captures),3 if label=="recovery-active" else 5)
                if label in ("lifecycle-before", "lifecycle-withdrawn"):
                    self.assertTrue(all(path.source_endpoint != "a" and path.destination_endpoint != "a" for path in profile.paths))

    def test_archived_capture_log_must_match_raw_pcap_and_receipt(self):
        result, profile, _, _ = self.observe("baseline")
        path = self.directory / "baseline-worker-a-vxlan-capture.log"
        path.write_text(path.read_text().replace("0 packets dropped", "1 packets dropped"))
        with self.assertRaisesRegex(ValueError, "capture log hash mismatch"):
            self.verify(result, "baseline", profile)
        # Even a self-consistent rehash cannot turn dropped packets into valid evidence.
        data = result["packetEvidenceByCapture"]["worker-a-vxlan"]
        data["captureLogSHA256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        raw = json.loads((self.directory / "k8s-forwarding-context-baseline.json").read_text())
        data.update(f.capture_receipt(data, raw=raw, run_identity=RUN, label="baseline",
            vantage="worker-a-vxlan", pcap_path=data["pcapPath"]))
        with self.assertRaisesRegex(ValueError, "incomplete or dropped"):
            self.verify(result, "baseline", profile)

    def test_context_rejects_stale_node_port_datapath_and_rehash(self):
        raw, _ = self.context("baseline")
        for mutate in (
            lambda r: r["nodes"][0]["metadata"].update(uid=uid("other")),
            lambda r: r["nodes"][0]["status"]["addresses"][0].update(address="172.18.0.99"),
            lambda r: r.update(cniPhaseSHA256="0"*64),
            lambda r: r.update(portBindings=r["portBindings"].replace(uid("k8s-datapath"),uid("other-dp"))),
            lambda r: r.update(datapaths=r["datapaths"].replace(uid("switch"),uid("other-switch"))),
            lambda r: r.update(encaps=r["encaps"].replace("172.18.0.3","172.18.0.99")),
        ):
            invalid=copy.deepcopy(raw); mutate(invalid)
            with self.assertRaises((ValueError,RuntimeError)):
                f.reconstruct_context(invalid, expected=self.expected,cni_phase=self.cni["before"],run_identity=RUN,label="baseline")
        changed=copy.deepcopy(raw)
        changed["nodes"][0]["status"]["addresses"][0]["address"]="172.18.0.99"
        changed["encaps"]=changed["encaps"].replace("172.18.0.3","172.18.0.99")
        with self.assertRaisesRegex(ValueError,"setup identity"):
            f.reconstruct_context(changed,expected=self.expected,cni_phase=self.cni["before"],run_identity=RUN,label="baseline")

    def test_withdrawn_and_restored_cannot_reuse_old_port_binding(self):
        baseline, _=self.context("baseline")
        for label in ("lifecycle-withdrawn", "lifecycle-active"):
            raw, _=self.context(label)
            raw["portBindings"]=baseline["portBindings"]
            with self.assertRaises((ValueError,RuntimeError)):
                f.reconstruct_context(raw,expected=self.expected,cni_phase=self.cni[f.PHASES[label]],run_identity=RUN,label=label)

    def test_replay_rejects_packet_or_counter_substitution(self):
        result, profile, raw, context = self.observe("baseline")
        for change in (
            lambda x: x["packetEvidenceByCapture"]["worker-a-vxlan"]["packets"].pop(),
            lambda x: x["tunnelCounterAssertions"].pop(),
            lambda x: x["tunnelCounterAssertions"][0].update(chassis="foreign"),
            lambda x: x["paths"][0]["observed"]["nativeTunnel"].update(sourceChassis="foreign"),
            lambda x: x["paths"][0]["expected"].update(outerSourceCandidates=["198.18.30.99"]),
            lambda x: x["packetEvidenceByCapture"].pop("worker-a-vxlan"),
        ):
            bad=copy.deepcopy(result); change(bad)
            with self.assertRaises((ValueError,RuntimeError)):
                self.verify(bad,"baseline",profile)
        path=self.directory/"baseline-worker-a-vxlan.pcap"
        original=path.read_bytes()
        path.write_bytes(original[:-1])
        with self.assertRaises((ValueError,RuntimeError)):
            self.verify(result,"baseline",profile)
        path.unlink()
        other=self.directory/"baseline-worker-b-vxlan.pcap"
        path.symlink_to(other)
        with self.assertRaises((ValueError,RuntimeError)):
            self.verify(result,"baseline",profile)

    def test_forged_profile_rejected_before_runtime(self):
        _,context=self.context("baseline")
        profile=f.build_profile(context,label="baseline")
        forged=replace(profile,paths=(replace(profile.paths[0],source_workload_mac="02:00:00:ff:ff:ff"),)+profile.paths[1:])
        adapter=Mock()
        for supplied in (None,context):
            with self.assertRaises(RuntimeError):
                core.execute_phase_attributed_forwarding(label="baseline",phase="active",forwarding_profile=forged,
                    forwarding_adapter=adapter,required_paths=tuple(path.path_id for path in profile.paths),kubernetes_context=supplied)
        self.assertEqual(adapter.mock_calls,[])
