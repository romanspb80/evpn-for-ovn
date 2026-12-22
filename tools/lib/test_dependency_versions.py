"""Offline release-pin and managed-provider evidence regression tests."""
import copy
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
FRR = "quay.io/frrouting/frr:10.7.1@sha256:e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2"
PROVIDER = "ghcr.io/purelb/k8gobgp@sha256:55da7e8c3d09fef10fc819203904acb84e43bce1011dde66031dad501e1185de"
IMAGE_ID = "sha256:5210e18534979372154487954bad4fc00ad14758923b4ae058e6b0a5be10a7d0"
SPEAKER = "gobgpd version PureLB-fork:01.03.08 (commit: 6b99046) [base: gobgp-4.9.0]"


class DependencyVersionsTest(unittest.TestCase):
    def test_ovsdb_counter_delta_waits_for_publication_without_accepting_stale_or_replaced_rows(self):
        helper = ROOT / "tools/lib/framework-ovsdb-gap-cases.sh"
        def table(packets=2, size=140, identity="owned"):
            return {"headings": ["_uuid", "name", "type", "options", "external_ids", "statistics"],
                    "data": [[["uuid", identity], "tunnel", "vxlan",
                              ["map", [["key", "1000"], ["remote_ip", "198.18.0.4"]]],
                              ["map", [["evpn4ovn-network-id", "framework-ovsdb-e2e"]]],
                              ["map", [["rx_packets", packets], ["tx_packets", packets],
                                       ["rx_bytes", size], ["tx_bytes", size]]]]]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("before", "after"):
                (root / "ovsdb-gap" / name).mkdir(parents=True)
                (root / "ovsdb-gap" / name / "ovs-interfaces.json").write_text(json.dumps(table()))
            for label, candidate, accepted in (
                    ("published", table(3, 210), True),
                    ("stale", table(), False),
                    ("packets-only", table(3, 140), False),
                    ("bytes-only", table(2, 210), False),
                    ("reset", table(1, 70), False),
                    ("replaced", table(3, 210, "replacement"), False)):
                after = root / "ovsdb-gap/after"
                for path in after.glob("*"):
                    if path.name != "ovs-interfaces.json":
                        path.unlink()
                fresh = root / "fresh.json"
                fresh.write_text(json.dumps(candidate))
                script = (
                    "set -euo pipefail\nsource " + shlex.quote(str(helper)) + "\n"
                    "EVIDENCE_DIR=" + shlex.quote(directory) + "\n"
                    "sleep() { SECONDS=$((SECONDS+31)); }\n"
                    "rt() { cat " + shlex.quote(str(fresh)) + "; }\n"
                    "framework_ovsdb_gap_assert_counter_delta before after\n"
                )
                result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                with self.subTest(label=label):
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)
                    self.assertEqual((after / "counter-delta.json").exists(), accepted)
                    self.assertEqual(json.loads((after / "ovs-interfaces.json").read_text()), table())
                    if accepted:
                        proof = json.loads((after / "counter-delta.json").read_text())
                        self.assertTrue(proof["after"].endswith("counter-observation-1.json"))
                        self.assertEqual(proof["afterCounters"]["rx_packets"], 3)

    def test_ovsdb_gap_source_metadata_works_without_a_git_checkout(self):
        helper = ROOT / "tools/lib/framework-ovsdb-gap-cases.sh"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for commit in ("a" * 40, "invalid"):
                (path / "source-head.txt").write_text(commit + "\n")
                script = (
                    "set -euo pipefail\nsource " + shlex.quote(str(helper)) + "\n"
                    "EVIDENCE_DIR=" + shlex.quote(directory) + "\n"
                    "FRAMEWORK_OVSDB_GAP_CLOSURE=supplemental\n"
                    "framework_ovsdb_gap_supplemental() { :; }\n"
                    "framework_ovsdb_gap_cases\n"
                )
                result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                with self.subTest(commit=commit):
                    self.assertEqual(result.returncode == 0, commit == "a" * 40, result.stderr)
                    if not result.returncode:
                        self.assertIn("source=" + commit,
                                      (path / "ovsdb-gap/case-results.txt").read_text())

    def test_ovsdb_speaker_restart_requires_fencing_then_controlled_reattestation(self):
        helper = (ROOT / "tools/lib/framework-ovsdb-gap-cases.sh").read_text()
        self.assertLess(helper.index("framework_ovsdb_gap_wait_exporter_incarnation fenced"),
                        helper.index("rollout restart ds/framework-node-agent"))
        self.assertLess(helper.index("rollout restart ds/framework-node-agent"),
                        helper.index("framework_ovsdb_gap_wait_exporter_incarnation recovered"))
        script = helper.split("<<'EXPORT_RECOVERY_PY' >/dev/null 2>&1\n")[1].split(
            "\nEXPORT_RECOVERY_PY")[0]
        workload = {"NodeUID": "node", "DaemonSetUID": "ds", "ImageDigest": "digest",
                    "ConfigUID": "config", "ConfigDigest": "hash",
                    "PodUID": "old-pod", "ContainerID": "old-container"}
        routes = [{"Endpoint": {"EndpointID": endpoint}, "PathUUID": "old-" + endpoint}
                  for endpoint in ("a", "b")]
        before = {"SpeakerProcess": {"Workload": workload}, "Result": {
            "Desired": [r["Endpoint"] for r in routes], "Applied": routes}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "before.json").write_text(json.dumps(before))
            (path / "provider.json").write_text(json.dumps({"metadata": {"uid": "new-pod"}}))
            for phase in ("fenced", "recovered"):
                expected = copy.deepcopy(before)
                expected["Error"] = "speaker continuity lost; no writes: changed provider"
                expected["Result"]["OwnershipUnverified"] = True
                if phase == "recovered":
                    expected["Error"] = ""
                    expected["Result"]["OwnershipUnverified"] = False
                    expected["SpeakerProcess"]["Workload"].update(
                        PodUID="new-pod", ContainerID="new-container")
                    for route in expected["Result"]["Applied"]:
                        route["PathUUID"] = route["PathUUID"].replace("old-", "new-")
                for mutation in ("unchanged", "restart-fence", "uuid", "provider", "policy", "endpoint", "error"):
                    after = copy.deepcopy(expected)
                    if mutation == "restart-fence":
                        after["Error"] = "speaker continuity lost; restart/resync required: changed provider"
                    elif mutation == "uuid":
                        after["Result"]["Applied"][0]["PathUUID"] = (
                            "changed" if phase == "fenced" else routes[0]["PathUUID"])
                    elif mutation == "provider":
                        after["SpeakerProcess"]["Workload"]["PodUID"] = "unverified-pod"
                    elif mutation == "policy":
                        after["SpeakerProcess"]["Workload"]["ConfigDigest"] = "unapproved"
                    elif mutation == "endpoint":
                        after["Result"]["Applied"][0]["Endpoint"]["EndpointID"] = "foreign"
                    elif mutation == "error":
                        after["Error"] = "unrelated error"
                    (path / "after.json").write_text(json.dumps(after))
                    result = subprocess.run(
                        [sys.executable, "-c", script, str(path / "before.json"),
                         str(path / "after.json"), str(path / "provider.json"), phase],
                        capture_output=True, text=True)
                    with self.subTest(phase=phase, mutation=mutation):
                        self.assertEqual(result.returncode == 0,
                                         mutation == "unchanged" or (phase == "fenced" and mutation == "restart-fence"),
                                         result.stderr)

    def test_framework_ovsdb_runtime_shares_the_endpoint_veth_network_namespace(self):
        runner = (ROOT / "tools/run-framework-ovsdb-e2e.sh").read_text()
        manifest = runner.split('cat >"${EVIDENCE_DIR}/ovn-runtime.yaml" <<EOF\n')[1].split("\nEOF")[0]
        self.assertIn("hostNetwork: true", manifest)
        self.assertIn("dnsPolicy: ClusterFirstWithHostNet", manifest)
        self.assertIn('nodeSelector: {kubernetes.io/hostname: "${WORKER}"}', manifest)

    def test_operator_restored_journal_requires_exact_netlink_resource_uids(self):
        runner = (ROOT / "tools/run-operator-e2e.sh").read_text()
        script = runner.split("<<'INVENTORY_PY'\n")[1].split("\nINVENTORY_PY")[0]
        rows = [{"apiVersion": version, "kind": kind, "namespace": namespace, "name": name, "uid": kind}
                for version, kind, namespace, name in (
                    ("v1", "Service", "operator-ovn", "ovn-ovs"),
                    ("apps/v1", "Deployment", "operator-ovn", "ovn-ovs"),
                    ("apps/v1", "DaemonSet", "operator-apps", "evpn-node-agent"))]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "core-ready.json").write_text(json.dumps({"status": {"managedResources": rows}}))
            for mutation in ("unchanged", "uid", "namespace", "extra", "missing", "duplicate"):
                altered = copy.deepcopy(rows)
                if mutation in ("uid", "namespace"):
                    altered[0][mutation] = "foreign"
                elif mutation == "extra":
                    altered.append(dict(rows[0], kind="Deployment", name="ovsdb-mgmt"))
                elif mutation == "duplicate":
                    altered.append(copy.deepcopy(rows[0]))
                elif mutation == "missing":
                    altered.pop()
                (root / "journal-restored.json").write_text(json.dumps({"status": {"managedResources": altered}}))
                result = subprocess.run([sys.executable, "-c", script, directory],
                                        capture_output=True, text=True)
                with self.subTest(mutation=mutation):
                    self.assertEqual(result.returncode == 0, mutation == "unchanged", result.stderr)

    def test_ovsdb_service_readiness_gates_the_actual_management_listener(self):
        runner = (ROOT / "tools/run-framework-ovsdb-e2e.sh").read_text()
        deployment = runner.split('cat >"${EVIDENCE_DIR}/ovsdb-mgmt.yaml" <<EOF\n')[1].split("\nEOF")[0]
        self.assertIn('command: ["/usr/local/bin/ovsdb_mgmt"]', deployment)
        self.assertRegex(deployment, r"readinessProbe:\n\s+tcpSocket: \{port: 50053\}")
        self.assertIn('rollout status deployment/ovsdb-mgmt --timeout=120s', runner)

    def test_operator_runner_initializes_pinned_artifact_fetcher_before_lab_acquisition(self):
        prefix = (ROOT / "tools/run-operator-e2e.sh").read_text().split("\ne2e_lab_acquire\n")[0]
        prefix = prefix.replace('ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"',
                                "ROOT=" + shlex.quote(str(ROOT)))
        result = subprocess.run(
            ["bash", "-ec", prefix + "\ndeclare -F e2e_fetch_pinned_artifact"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("e2e_fetch_pinned_artifact", result.stdout)

    def test_active_pins_are_consistent(self):
        helper = (ROOT / "tools/lib/cni-evpn-frr-interop-test.sh").read_text()
        self.assertIn(f"FRR_IMAGE='{FRR}'", helper)
        self.assertIn("frr version 10.7.1", (ROOT / "frr/frr.conf").read_text())
        for path in ("deploy/operator/examples/evpncore.yaml",
                     "tools/lib/cni-evpn-export-test.sh"):
            text = (ROOT / path).read_text()
            self.assertIn(PROVIDER, text)
            self.assertNotIn("releases/latest", text)
            self.assertNotIn("k8gobgp:0.2.5", text)
        self.assertIn(FRR, (ROOT / "tools/e2e/containerlab.py").read_text())
        for path in ("tools/run-framework-netlink-e2e.sh",
                     "tools/run-framework-ovsdb-e2e.sh",
                     "tools/lib/cni-evpn-frr-interop-test.sh"):
            self.assertIn("\n" + ("  " if "/lib/" in path else "") + "export_record_provider\n",
                          (ROOT / path).read_text())

    def test_frr_startup_has_explicit_configuration(self):
        helper = (ROOT / "tools/lib/cni-evpn-frr-interop-test.sh").read_text()
        lifecycle = (ROOT / "tools/e2e/containerlab.py").read_text()
        for name in ("daemons", "vtysh.conf", "frr.conf"):
            self.assertIn(f'"{name}"', lifecycle)
        self.assertIn(':/etc/frr/{target}:ro', lifecycle)
        self.assertIn("FRR runtime is not the required 10.7.1 release", helper)
        pattern = r"^FRRouting 10\.7\.1(_git)?[ (]"
        for version in ("FRRouting 10.7.1 (frr)", "FRRouting 10.7.1_git (frr)"):
            self.assertRegex(version, pattern)
        for version in ("FRRouting 8.4_git (frr)", "FRRouting 10.7.10 (frr)"):
            self.assertNotRegex(version, pattern)

    def test_interop_runtime_requires_actual_provider_attestation(self):
        helper = (ROOT / "tools/lib/cni-evpn-frr-interop-test.sh").read_text()
        runner = (ROOT / "tools/run-cni-mvp-2.4b-multus.sh").read_text()
        for value in (
                'k get node "${WORKER}" -o jsonpath=',
                'get ds/k8gobgp -o jsonpath=',
                'local config_name="${1:-cni-export}" observer_namespace="${2:-cni-test}"',
                'k -n k8gobgp-system get "bgpconfig/${config_name}" -o json',
                "provider-attestation.yaml",
                '"AttestationConfigPath":"/etc/evpn/provider-attestation/provider.json"',
                'serviceAccountName: evpn-provider-observer',
                'runtimeSocket":"/run/containerd/containerd.sock"',
                'ctrPath":"/usr/local/libexec/evpn-ctr"',
                'executableSHA256',
                '--evpn-export-timeout=90s',
                'name: provider-containerd',
                'name: provider-ctr',
                'mountPath: /etc/evpn/provider-attestation'):
            self.assertIn(value, helper)
        self.assertEqual(
            helper.count('"AttestationConfigPath":"/etc/evpn/provider-attestation/provider.json"'),
            2)
        self.assertIn('${EXPORT_SERVICE_ACCOUNT}', runner)
        self.assertIn('${EXPORT_MOUNTS}', runner)
        self.assertIn('${EXPORT_VOLUMES}', runner)

    def evidence(self):
        return {
            "provider-pod.json": {
                "spec": {"containers": [{"name": "k8gobgp", "image": PROVIDER}]},
                "status": {"containerStatuses": [{"name": "k8gobgp", "ready": True,
                                                   "imageID": IMAGE_ID}]}},
            "provider-daemonset.json": {"status": {"desiredNumberScheduled": 1, "numberReady": 1}},
            "provider-image.json": [{"Id": IMAGE_ID, "RepoDigests": [PROVIDER],
                                      "Config": {"Labels": {"org.opencontainers.image.version": "0.2.8"}}}],
            "provider-crd.json": {"spec": {"versions": [{"name": "v1", "served": True, "storage": True}]}},
            "provider-configs.json": {"items": [{"spec": {"global": {"asn": 64512}}}]},
        }

    def validate(self, evidence, processes="/usr/local/bin/manager\n/usr/local/bin/gobgpd",
                 version=SPEAKER):
        helper = (ROOT / "tools/lib/cni-evpn-export-test.sh").read_text()
        script = re.search(r"<<'PY'\n(.*?)\nPY", helper, re.S).group(1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for name, value in evidence.items():
                (path / name).write_text(json.dumps(value))
            (path / "provider-processes.txt").write_text(processes)
            (path / "speaker-version.txt").write_text(version)
            return subprocess.run([sys.executable, "-c", script, directory, PROVIDER, IMAGE_ID],
                                  capture_output=True, text=True)

    def test_managed_provider_evidence_passes(self):
        result = self.validate(self.evidence())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("managed-k8gobgp-v0.2.8-runtime=PASS", result.stdout)

    def test_pipe_only_kubectl_captures_and_propagates_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for name, value in self.evidence().items():
                (path / name).write_text(json.dumps(value))
            (path / "provider-processes.txt").write_text("/usr/local/bin/manager /usr/local/bin/gobgpd")
            (path / "speaker-version.txt").write_text(SPEAKER)
            (path / "speaker-global.txt").write_text("AS: 64512")
            (path / "provider-startup.log").write_text("started")
            captures = path / "capture"
            captures.mkdir()
            body = r'''
source "$1"
EVIDENCE_DIR="$2/capture"; PROVIDER_POD=test; FIXTURES="$2"
k() {
  case "$*" in *"rollout status"*) return 0;; esac
  [[ -p /dev/stdout ]] || return 79
  local file
  case "$*" in
    *"get ds"*) [[ "${FAIL_CAPTURE:-0}" == 0 ]] || return 23; file=provider-daemonset.json;;
    *"get pod"*) file=provider-pod.json;;
    *"get crd"*) file=provider-crd.json;;
    *"get bgpconfig"*) file=provider-configs.json;;
    *"gobgpd --version"*) file=speaker-version.txt;;
    *"ps -o"*) file=provider-processes.txt;;
    *"gobgp global"*) file=speaker-global.txt;;
    *"logs"*) file=provider-startup.log;;
    *) return 99;;
  esac
  cat "$FIXTURES/$file"
}
docker() { cat "$FIXTURES/provider-image.json"; }
export_record_provider
'''
            helper = str(ROOT / "tools/lib/cni-evpn-export-test.sh")
            result = subprocess.run(["bash", "-euo", "pipefail", "-c", body, "_", helper, directory],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            broken = "FAIL_CAPTURE=1\n" + body
            result = subprocess.run(["bash", "-euo", "pipefail", "-c", broken, "_", helper, directory],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 23, result.stderr)

    def test_mismatch_unready_standalone_and_competing_writer_fail(self):
        base = self.evidence()
        for case in ("image", "ready", "image-id", "release", "daemonset", "crd", "configs", "netlink"):
            data = copy.deepcopy(base)
            status = data["provider-pod.json"]["status"]["containerStatuses"][0]
            if case == "image":
                data["provider-pod.json"]["spec"]["containers"][0]["image"] = "unverified"
            elif case == "ready":
                status["ready"] = False
            elif case == "image-id":
                status["imageID"] = "sha256:other"
            elif case == "release":
                data["provider-image.json"][0]["Config"]["Labels"]["org.opencontainers.image.version"] = "0.2.5"
            elif case == "daemonset":
                data["provider-daemonset.json"]["status"]["numberReady"] = 0
            elif case == "crd":
                data["provider-crd.json"]["spec"]["versions"][0]["served"] = False
            elif case == "configs":
                data["provider-configs.json"]["items"] *= 2
            elif case == "netlink":
                data["provider-configs.json"]["items"][0]["spec"]["netlinkExport"] = {"enabled": True}
            with self.subTest(case=case):
                self.assertNotEqual(self.validate(data).returncode, 0)
        self.assertNotEqual(self.validate(base, processes="/usr/local/bin/gobgpd").returncode, 0)
        self.assertNotEqual(self.validate(base, version="gobgpd version 4.5.0").returncode, 0)


if __name__ == "__main__":
    unittest.main()
