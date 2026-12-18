"""Offline runtime-transport tests; no Docker, Kubernetes or network mutations."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from evidence import kubernetes_forwarding as ev
from infrastructure import kubernetes_health as health
from infrastructure import standalone_runtime as runtime
from profiles.kubernetes_multi_vtep import forwarding as fw
from profiles.kubernetes_multi_vtep import profile as p
from unit.test_kubernetes_evidence import RUN, deployment, cni_fixture, uid
from unit.test_kubernetes_forwarding import context_fixture
from evidence.kubernetes import validate_cni_phase


def reply(value="", rc=0):
    return SimpleNamespace(returncode=rc, stdout=value if isinstance(value, str) else json.dumps(value), stderr="")


def health_fixture():
    pod_uid, service_uid = uid("central"), uid("service")
    central = {"metadata": {"uid": pod_uid, "labels": {"evpn.e2e/owner": "owner"}},
               "spec": {"nodeName": "control-plane"}, "status": {"podIP": "10.244.0.4",
                   "conditions": [{"type": "Ready", "status": "True"}]}}
    port = {"name": "southbound", "port": 6642, "targetPort": 6642, "protocol": "TCP"}
    svc = {"metadata": {"uid": service_uid, "labels": {"evpn.e2e/owner": "owner"}},
           "spec": {"clusterIP": "10.96.0.5", "ports": [port]}}
    endpoints = {"subsets": [{"ports": [port], "addresses": [{"ip": "10.244.0.4", "targetRef": {"uid": pod_uid, "kind": "Pod"}}]}]}
    slices = {"items": [{"metadata": {"labels": {"kubernetes.io/service-name": "secondary-ovn"}},
        "ports": [port], "endpoints": [{"addresses": ["10.244.0.4"], "targetRef": {"uid": pod_uid}, "conditions": {"ready": True}}]}]}
    return dict(central=central, service=svc, endpoints=endpoints, slices=slices,
        baseline={"centralPodUID": pod_uid, "service": deepcopy(svc), "ovnRemote": "tcp:10.96.0.5:6642"},
        owner="owner", control_plane="control-plane")


def probe_report(vip, identity):
    return {"returncode": 0, "stdout": json.dumps({"schema": health.PROBE_SCHEMA, "status": "PASS",
        "endpoint": "tcp:secondary-ovn.cni-test.svc:6642", "expectedVIP": vip,
        "expectedName": identity["chassis"], "expectedUUID": identity["chassisUUID"],
        "dnsAddresses": [vip], "dnsStatus": "PASS", "sbdbStatus": "PASS",
        "rows": [{"name": identity["chassis"], "uuid": identity["chassisUUID"]}]})}


class HealthTests(unittest.TestCase):
    def test_exact_service_identity_and_drift(self):
        data = health_fixture()
        self.assertEqual(health.validate_service_identity(**data), ("10.96.0.5", "10.244.0.4"))
        for mutate in (
            lambda d: d["service"]["spec"].update(clusterIP="10.96.0.6"),
            lambda d: d["central"]["metadata"].update(uid=uid("foreign")),
            lambda d: d["slices"]["items"][0]["endpoints"][0]["targetRef"].update(uid=uid("foreign")),
            lambda d: d["endpoints"]["subsets"][0]["addresses"].append(deepcopy(d["endpoints"]["subsets"][0]["addresses"][0])),
            lambda d: d["central"]["status"]["conditions"][0].update(status="False"),
        ):
            bad = deepcopy(data); mutate(bad)
            with self.assertRaises(ValueError):
                health.validate_service_identity(**bad)

    def test_go_report_requires_dns_endpoint_exact_rows_and_vip(self):
        identity = {"chassis": "worker-a", "chassisUUID": uid("chassis-a")}
        good = probe_report("10.96.0.5", identity)
        self.assertTrue(health.verify_go_probe_report(good, "10.96.0.5", identity))
        for field, value in (("endpoint", "tcp:10.96.0.5:6642"), ("dnsAddresses", ["10.244.0.4"]),
                             ("rows", []), ("sbdbStatus", "FAILED")):
            bad = json.loads(good["stdout"]); bad[field] = value
            self.assertFalse(health.verify_go_probe_report({"returncode": 0, "stdout": json.dumps(bad)}, "10.96.0.5", identity))

    def test_health_checks_both_workers_and_no_pod_fallback(self):
        data = health_fixture()
        answers = {"pods": {"items": [data["central"]]}, "service": data["service"], "endpoints": data["endpoints"],
                   "endpointslices": data["slices"]}
        def k(*args, **kwargs):
            return reply("ok" if "--raw=/readyz" in args else answers[args[args.index("get")+1]])
        identities = {n: {"chassis": n, "chassisUUID": uid(n)} for n in ("worker-a", "worker-b")}
        worker = Mock(return_value=reply()); guard = Mock(); persist = Mock()
        cli = Mock(side_effect=lambda node, *a, **k: reply(identities[node]["chassisUUID"]))
        probe = Mock(side_effect=lambda n,v,i,d: probe_report(v,i))
        args = dict(guard=guard, kubectl=k, worker=worker, runtime=cli, probe=probe,
                    baseline=data["baseline"], owner=data["owner"], control_plane=data["control_plane"],
                    workers=list(identities), identities=identities, label="after-config", deadline=time.monotonic()+60, persist=persist)
        health.health_gate(**args)
        self.assertEqual(worker.call_count, 8); self.assertEqual(cli.call_count, 2); self.assertEqual(probe.call_count, 2)
        self.assertTrue(all("--db=tcp:10.96.0.5:6642" in c.args for c in cli.call_args_list))
        self.assertEqual(persist.call_args.args[0]["status"], "PASS")
        probe.side_effect = lambda n,v,i,d: {"returncode": 1, "stdout": ""}
        with self.assertRaisesRegex(ValueError, "go-dns-query"):
            health.health_gate(**args)
        self.assertEqual(persist.call_args.args[0]["status"], "FAILED")

    def test_probe_receipt_pin_and_stream_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); b = root / "probe"; r = root / "receipt.json"
            b.write_bytes(b"probe binary"); sha = hashlib.sha256(b.read_bytes()).hexdigest()
            archive = "a"*64
            r.write_text(json.dumps({"schema": "engineering-sbdb-probe-build-v1", "status": "PREPARED",
                "projectArchiveSHA256": archive, "binarySHA256": sha}))
            # Fixture permissions must not depend on the caller's umask.
            b.chmod(0o600)
            r.chmod(0o600)
            pin = hashlib.sha256(r.read_bytes()).hexdigest()
            probe = health.PinnedSBDBProbe.load(b, r, receipt_sha256=pin, project_archive_sha256=archive)
            transport = Mock(return_value=reply()); identity = {"chassis": "a", "chassisUUID": uid("chassis")}
            probe.query("worker-a", "10.96.0.5", identity, time.monotonic()+60, guard=Mock(), exec_input=transport)
            node, container, argv, payload = transport.call_args.args
            self.assertEqual((node, container, payload), ("worker-a", "ovn", b"probe binary"))
            self.assertEqual(argv[-4:], (sha, "10.96.0.5", "a", identity["chassisUUID"]))
            self.assertIn("sha256sum -c", argv[2]); self.assertIn("trap", argv[2])
            with self.assertRaisesRegex(ValueError, "provenance"):
                health.PinnedSBDBProbe.load(b, r, receipt_sha256=pin, project_archive_sha256="b"*64)
            for path in (b, r):
                for mode in (0o620, 0o602):
                    with self.subTest(path=path.name, mode=oct(mode)):
                        path.chmod(mode)
                        try:
                            with self.assertRaisesRegex(ValueError, "unsafe probe input"):
                                health.PinnedSBDBProbe.load(b, r, receipt_sha256=pin,
                                                           project_archive_sha256=archive)
                        finally:
                            path.chmod(0o600)
            b.write_bytes(b"tamper")
            with self.assertRaisesRegex(ValueError, "binary digest"):
                health.PinnedSBDBProbe.load(b, r, receipt_sha256=pin, project_archive_sha256=archive)

    def test_guard_failure_precedes_command(self):
        guard = Mock(side_effect=RuntimeError("denied")); cmd = Mock()
        with self.assertRaisesRegex(RuntimeError, "denied"):
            health.observe_command(guard, cmd, ("read",), time.monotonic()+10)
        cmd.assert_not_called()


class CaptureTests(unittest.TestCase):
    def test_binary_pipe_real_process_and_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture"
            payload = bytes(range(256))*1024
            proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes(range(256))*1024)"], stdout=subprocess.PIPE)
            receipt = {}
            runtime.CaptureRuntime._drain_capture_output(proc.stdout, path.open("xb"), receipt)
            self.assertEqual(proc.wait(timeout=5), 0); self.assertEqual(path.read_bytes(), payload); self.assertFalse(receipt)
            with patch.object(runtime, "CAPTURE_MAX_FILE_BYTES", 3):
                runtime.CaptureRuntime._drain_capture_output(io.BytesIO(b"1234"), (Path(directory)/"bounded").open("xb"), receipt)
            self.assertIn("bounded", receipt["writerError"])

    def test_capture_window_is_bounded_and_standalone_default_unchanged(self):
        target = {"pid": 12, "pidStartTime": "99", "netns": {"link": "net:[101]", "inode": "101"}}
        with tempfile.TemporaryDirectory() as directory:
            cap = runtime.CaptureRuntime(Path(directory), execute=True, run_identity=RUN)
            with patch.object(runtime.subprocess, "Popen") as popen:
                popen.return_value.poll.return_value = 0
                for index, seconds in enumerate((None, fw.KUBERNETES_CAPTURE_TIMEOUT_SECONDS)):
                    kwargs = {} if seconds is None else {"timeout_seconds": seconds}
                    item = cap.start_vm_capture(target, f"side-{index}", "baseline",
                        Path(directory) / f"capture-{index}.pcap", "udp port 4789", **kwargs)
                    try:
                        command = popen.call_args.args[0]
                        expected = 45 if seconds is None else 600
                        self.assertIn(f"--kill-after=5 {expected} ", command[command.index("-ec")+1])
                        self.assertEqual(item["timeoutSeconds"], expected)
                        self.assertIsInstance(item["startedMonotonic"], float)
                    finally:
                        cap.stop_capture_processes([item])
                popen.reset_mock()
                for invalid in (True, 0, 44, 601, 600.0, "600", None):
                    with self.subTest(invalid=invalid), self.assertRaisesRegex(RuntimeError, "outside permitted bounds"):
                        cap.start_vm_capture(target, "bad", "baseline", Path(directory)/"bad.pcap",
                                             "udp port 4789", timeout_seconds=invalid)
                popen.assert_not_called()
                self.assertFalse((Path(directory)/"bad.pcap").exists())

    def test_expired_capture_still_fails_with_elapsed_time(self):
        with tempfile.TemporaryDirectory() as directory:
            cap = runtime.CaptureRuntime(Path(directory), execute=True, run_identity=RUN)
            log = Path(directory)/"capture.log"
            log.write_text("0 packets captured\n")
            process = Mock(); process.poll.return_value = 124
            with patch.object(runtime.time, "monotonic", return_value=700.5):
                with self.assertRaisesRegex(RuntimeError, r"exit 124.*600.5s.*limit 600s"):
                    cap.assert_capture_active({"side":"worker-a-vxlan", "process":process,
                        "logPath":log, "startedMonotonic":100.0,"timeoutSeconds":600}, "b-to-a-geneve")

    def test_capture_output_exclusive(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"capture"
            path.write_bytes(b"historic")
            with self.assertRaises(FileExistsError):
                runtime.CaptureRuntime._open_private_output(path, exclusive=True)
            self.assertEqual(path.read_bytes(), b"historic")

    def test_capture_statistics_reject_truncation_or_drops(self):
        text = "26 packets captured\n28 packets received by filter\n0 packets dropped by kernel\n"
        self.assertEqual(ev.capture_statistics(text, 26)["captured"], 26)
        for log, count in ((text, 25), (text.replace("0 packets dropped", "1 packets dropped"), 26), ("", 26)):
            with self.assertRaises(ValueError):
                ev.capture_statistics(log, count)

    def test_underlay_requires_unique_live_interface(self):
        row = {"ifname": "eth0", "ifindex": 8, "flags": ["UP"], "addr_info": [{"family": "inet", "local": p.REMOTE_VTEP}]}
        self.assertEqual(fw.interface_for_address([row], p.REMOTE_VTEP), ("eth0", 8))
        for rows in ([], [row,row], [{**row,"ifname":"any"}], [{**row,"flags":[]} ]):
            with self.assertRaises(ValueError):
                fw.interface_for_address(rows, p.REMOTE_VTEP)

    def test_ping_requires_full_replies(self):
        path = SimpleNamespace(path_id="a-to-external", destination_workload_ip=p.REMOTE_IP)
        good = reply("3 packets transmitted, 3 received, 0% packet loss")
        self.assertEqual(fw.ping_observation(good,path=path,interface="net1")["received"],3)
        for bad in (reply("3 packets transmitted, 2 received, 33% packet loss"), reply(good.stdout,1), reply("")):
            with self.assertRaises(ValueError):
                fw.ping_observation(bad,path=path,interface="net1")

    def test_survivor_failed_ping_retains_raw_result_and_readonly_diagnostics(self):
        expected = deployment()
        for w, ip in zip(expected["workers"], ("172.18.0.3", "172.18.0.4")):
            w["geneveIP"] = ip
        cni = cni_fixture(expected)["phases"]["before"]
        label = "lifecycle-before"
        raw = context_fixture(expected, cni, label)
        context = ev.reconstruct_context(raw, expected=expected, cni_phase=cni, run_identity=RUN, label=label)
        identities = validate_cni_phase(cni, expected=expected, run_identity=RUN, phase="before")
        survivor = p.endpoint_for_role("survivor-a")
        def k(*args, **kwargs):
            if "get" in args:
                return reply({"metadata": {"uid": identities["survivor-a"]["uid"],
                    "labels": {"evpn.e2e/owner": expected["owner"]}},
                    "spec": {"nodeName": expected["workers"][0]["name"]}})
            if "ping" in args:
                return SimpleNamespace(returncode=1, stdout="3 packets transmitted, 0 received, 100% packet loss", stderr="unreachable")
            return reply("[]")
        def native(*args, **kwargs):
            if "ovs-vsctl" in args:
                return reply(str(identities["survivor-a"]["interface"]["ofport"]))
            return reply("diagnostic")
        with tempfile.TemporaryDirectory() as directory:
            case = SimpleNamespace(expected=expected, run_identity=RUN, phases={"before":cni},
                identities={"before":identities}, directory=Path(directory), guard=Mock(),
                _check_expected=Mock(), _persist=Mock(), kubectl=Mock(side_effect=k), runtime=Mock(side_effect=native))
            (case.directory/f"k8s-forwarding-context-{label}.json").write_text(json.dumps(raw))
            adapter = fw.build_forwarding_adapter(case, label=label, raw=raw, context=context,
                ownership=Mock(), external_container="frr", external=Mock(), capture_runtime=Mock())
            path = next(x for x in ev.build_profile(context, label=label).paths if x.source_endpoint==survivor.role and x.destination_endpoint=="external")
            with self.assertRaisesRegex(ValueError, "workload ping failed"):
                adapter.generate_workload_traffic(path)
            records = dict(call.args for call in case._persist.call_args_list)
            result = records[f"k8s-ping-{label}-001-{path.path_id}.json"]
            self.assertEqual(result["returncode"], 1)
            self.assertEqual(result["stderr"], "unreachable")
            self.assertEqual(sum(name.endswith("-arp-trace.json") for name in records), 2)
            self.assertEqual(sum("vtep-arp.json" in name for name in records), 4)
            self.assertTrue(all("-generate" not in call.args for call in case.runtime.call_args_list))

    def test_external_capture_target_uses_exact_owner_and_interface(self):
        with tempfile.TemporaryDirectory() as directory:
            expected = deployment()
            for w, ip in zip(expected["workers"], ("172.18.0.3", "172.18.0.4")):
                w["geneveIP"] = ip
            cni = cni_fixture(expected)["phases"]["before"]
            raw = context_fixture(expected, cni, "baseline")
            context = ev.reconstruct_context(raw, expected=expected, cni_phase=cni, run_identity=RUN, label="baseline")
            case = SimpleNamespace(expected=expected, run_identity=RUN, phases={"before":cni},
                identities={"before":validate_cni_phase(cni,expected=expected,run_identity=RUN,phase="before")},
                directory=Path(directory), guard=Mock(), _check_expected=Mock(), _persist=Mock(), worker=Mock(), kubectl=Mock(),runtime=Mock())
            (case.directory/"k8s-forwarding-context-baseline.json").write_text(json.dumps(raw))
            cap=Mock(); cap.resolve_capture_target.return_value={"container":"frr","containerID":"a"*64,
                "pid":12,"pidStartTime":"99","netns":{"inode":"101"}}
            cap.privileged_host.return_value=reply("1")
            external=Mock(return_value=reply([{"ifname":"eth0","ifindex":8,"flags":["UP"],
                "addr_info":[{"family":"inet","local":p.REMOTE_VTEP}]}]))
            ownership=Mock(return_value={"containers":{"frr":"a"*64}})
            adapter=fw.build_forwarding_adapter(case,label="baseline",raw=raw,context=context,
                ownership=ownership,external_container="frr",external=external,capture_runtime=cap)
            target=adapter.resolve_capture_namespace_identity("external-vxlan")
            self.assertEqual(target["interface"],"eth0")
            adapter.start_bounded_packet_capture("baseline","external-vxlan",target,"udp port 4789")
            self.assertEqual(cap.start_vm_capture.call_args.kwargs,{"capture_interface":"eth0","exclusive":True,"stream_output":True,
                 "timeout_seconds":600})
            self.assertTrue(all(call.args[0]=="a"*64 for call in external.call_args_list))
            ownership.return_value={"containers":{"frr":"b"*64}}
            with self.assertRaisesRegex(ValueError,"ownership changed"):
                adapter.verify_capture_namespace_identity("external-vxlan",target)
            with self.assertRaisesRegex(ValueError,"unexpected capture vantage"):
                adapter.resolve_capture_namespace_identity("unknown")


if __name__ == "__main__":
    unittest.main()
