#!/usr/bin/env python3
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml
from profiles.standalone_multi_vtep import adapter as multi_vtep


ROOT = Path(__file__).resolve().parents[1] / "profiles/standalone_multi_vtep"


class StandaloneMultiVTEPStaticTests(unittest.TestCase):
    def test_external_frr_advertisement_scope_across_profiles(self):
        v2 = ROOT.parents[1]
        repo = v2.parents[2]
        for profile in ("standalone_single_vtep", "standalone_multi_vtep"):
            with self.subTest(profile=profile):
                setup = (v2 / "profiles" / profile / "setup.sh").read_text()
                for command in ("advertise-default-gw", "advertise-svi-ip"):
                    self.assertNotIn(f'-c "{command}"', setup)
                    self.assertIn(f'-c "no {command}"', setup)
                container = "clab-evpn-" + profile.replace("_", "-") + "-external"
                self.assertIn(
                    f'standalone_verify_external_frr_type2_config {container} "$EVIDENCE" ||',
                    setup,
                )
                self.assertLess(setup.index('-c "no advertise-svi-ip"'),
                                setup.index("standalone_verify_external_frr_type2_config"))
        # Kubernetes renders and applies this actual example, not either
        # Standalone setup script. Keep the existing workload-only config.
        for path in (
            v2 / "infrastructure/standalone_configs/frr.conf",
            v2 / "infrastructure/standalone_configs/multi-vtep-frr.conf",
            repo / "deploy/operator/examples/two-worker/frr.conf",
        ):
            with self.subTest(path=path):
                config = path.read_text()
                self.assertNotRegex(
                    config, r"(?m)^\s*advertise-(?:default-gw|svi-ip)(?:\s|$)")
                if path.name == "multi-vtep-frr.conf" or "two-worker" in path.parts:
                    self.assertRegex(config, r"(?m)^\s*advertise-all-vni\s*$")

    def _run_frr_config_guard(self, config, *, query_rc=0, preexisting=False):
        controller = ROOT.parents[1] / "infrastructure/runtime_controller.sh"
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            path = evidence / "frr-running-config.txt"
            if preexisting:
                path.write_text("original evidence\n")
            result = subprocess.run(
                ["bash", "-ec", """
                    source "$1"
                    docker() {
                        [[ "$*" == "exec owned-external vtysh -c show running-config" ]] || return 99
                        printf '%s' "$FRR_CONFIG"
                        return "$FRR_RC"
                    }
                    standalone_verify_external_frr_type2_config owned-external "$2"
                """, "guard", str(controller), str(evidence)],
                env={**os.environ, "FRR_CONFIG": config, "FRR_RC": str(query_rc)},
                capture_output=True, text=True, check=False,
            )
            return result, path.read_text() if path.exists() else None

    def test_external_frr_running_config_accepts_workload_scope_and_preserves_readback(self):
        config = ("router bgp 64512\n address-family l2vpn evpn\n"
                  "  advertise-all-vni\n  no advertise-default-gw\n"
                  "  no advertise-svi-ip\n exit-address-family\n")
        result, record = self._run_frr_config_guard(config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(record, config)
        self.assertIn("EXTERNAL_FRR_WORKLOAD_TYPE2_SCOPE_VERIFIED", result.stdout)

    def test_external_frr_running_config_rejects_out_of_scope_and_missing_workload(self):
        for config in ("", "router bgp 64512\n",
                       "  advertise-all-vni\n  advertise-default-gw\n",
                       "  advertise-all-vni\n   advertise-svi-ip\n",
                       "  advertise-all-vni\n   advertise-default-gw 1000\n"):
            with self.subTest(config=config):
                result, record = self._run_frr_config_guard(config)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(record, config)
                self.assertIn("advertisement scope is invalid (D36)", result.stderr)
                self.assertNotIn("EXTERNAL_FRR_WORKLOAD_TYPE2_SCOPE_VERIFIED", result.stdout)

    def test_external_frr_running_config_fails_closed_on_query_or_existing_evidence(self):
        config = "  advertise-all-vni\n"
        result, record = self._run_frr_config_guard(config, query_rc=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(record, config)
        self.assertIn("cannot read external FRR running configuration", result.stderr)
        result, record = self._run_frr_config_guard(config, preexisting=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(record, "original evidence\n")
        self.assertIn("unexpected existing FRR running-config evidence", result.stderr)

    def test_multi_vtep_topology_shape(self):
        data = yaml.safe_load((ROOT / "topology.clab.yml").read_text())
        self.assertEqual(data["name"], "evpn-standalone-multi-vtep")
        nodes = data["topology"]["nodes"]
        self.assertEqual(set(nodes.keys()), {"ovn-a", "ovn-b", "external"})
        links = data["topology"]["links"]
        self.assertEqual(len(links), 3)
        endpoints = {tuple(link["endpoints"]) for link in links}
        self.assertIn(("ovn-a:eth1", "external:eth1"), endpoints)
        self.assertIn(("ovn-b:eth1", "external:eth2"), endpoints)
        self.assertIn(("ovn-a:eth2", "ovn-b:eth2"), endpoints)

    def test_multi_vtep_scope_isolation(self):
        setup = (ROOT / "setup.sh").read_text()
        cleanup = (ROOT / "cleanup.sh").read_text()
        test = (ROOT / "adapter.py").read_text()
        self.assertIn("standalone-multivtep-type2", setup)
        self.assertIn("standalone-multivtep-type2", cleanup)
        self.assertIn("standalone-multivtep-type2", test)

    def test_recovery_probe_executes_actual_container_api_and_preserves_receipt(self):
        import json
        runtime = mock.Mock()
        runtime.run_identity = "test-run"
        payload = {"operation": "getsockopt(SOL_SOCKET, SO_PEERPIDFD)",
                   "socket": "AF_UNIX/SOCK_STREAM", "level": 1, "option": 77,
                   "peerPidFD": 5, "descriptor": "anon_inode:[pidfd]"}
        runtime.ovn_a.return_value = multi_vtep.subprocess.CompletedProcess([], 0, json.dumps(payload), "")
        for phase in ("before", "after"):
            self.assertEqual(multi_vtep.read_container_peerpidfd_probe(runtime, phase=phase), payload)
            runtime.ovn_a.assert_called_with("/usr/bin/python3", "-I", "-c",
                multi_vtep._CONTAINER_PEERPIDFD_PROBE, check=False, timeout=30)
            self.assertIn("left.getsockopt", multi_vtep._CONTAINER_PEERPIDFD_PROBE)
            self.assertIn("os.readlink", multi_vtep._CONTAINER_PEERPIDFD_PROBE)
            compile(multi_vtep._CONTAINER_PEERPIDFD_PROBE, "<container-probe>", "exec")
            name, record = runtime.record.call_args.args
            self.assertEqual(name, f"recovery-peerpidfd-{phase}.json")
            self.assertEqual(record["runIdentity"], "test-run")
            self.assertEqual(record["container"], multi_vtep.OVN_A)
            self.assertEqual(json.loads(record["stdout"]), payload)

    def test_recovery_probe_rejects_failed_and_malformed_results(self):
        import json
        runtime = mock.Mock()
        runtime.run_identity = "test-run"
        good = {"operation": "getsockopt(SOL_SOCKET, SO_PEERPIDFD)",
                "socket": "AF_UNIX/SOCK_STREAM", "level": 1, "option": 77,
                "peerPidFD": 5, "descriptor": "anon_inode:[pidfd]"}
        for rc, stdout, stderr in ((127, "", "missing interpreter"),
                                   (1, "", "ENOPROTOOPT"), (0, "not-json", ""),
                                   (0, "{}", ""),
                                   (0, json.dumps(dict(good, descriptor="socket:[123]")), ""),
                                   (0, json.dumps(dict(good, option=17)), ""),
                                   (0, json.dumps(dict(good, peerPidFD=True)), "")):
            with self.subTest(rc=rc, stdout=stdout):
                runtime.ovn_a.return_value = multi_vtep.subprocess.CompletedProcess([], rc, stdout, stderr)
                with self.assertRaises(RuntimeError):
                    multi_vtep.read_container_peerpidfd_probe(runtime, phase="before")
                name, record = runtime.record.call_args.args
                self.assertEqual(name, "recovery-peerpidfd-before.json")
                self.assertEqual(record["returncode"], rc)
                self.assertEqual(record["stderr"], stderr)

    def test_recovery_import_adapter_retains_raw_stale_and_fresh_observations(self):
        import json
        from unit.test_suite_execution import _recorded_import_recovery_statuses
        before, after, launch = _recorded_import_recovery_statuses()
        runtime = mock.Mock()
        runtime.run_identity = "test-run"
        runtime.read_import_status_a.side_effect = [before, before, after]
        runtime.read_export_status_a.return_value = {"Time": before["Time"]}
        state = {"pid": "100", "start": "1000"}
        def query(*args, **kwargs):
            rc, stdout = 0, ""
            if args[0] == "cat" and args[1].endswith("agent.pid"):
                stdout = state["pid"]
            elif args[0] == "cat" and args[1].endswith("/stat"):
                stdout = state["pid"] + " (agent) S " + "0 " * 18 + state["start"]
            elif args[0] == "readlink":
                stdout = "/usr/local/bin/evpn_node_agent"
            elif args[0] == "cat" and args[1].endswith("journal.json"):
                stdout = json.dumps({})
            elif args[0] == "date":
                stdout = str(launch)
            elif args[0] == "sh" and "kill -0" in args[-1]:
                rc = 1
            elif args[0] == "sh" and "echo $!" in args[-1]:
                state.update(pid="101", start="2000")
            return multi_vtep.subprocess.CompletedProcess(args, rc, stdout, "")
        runtime.ovn_a.side_effect = query
        with mock.patch.object(multi_vtep, "read_native_recovery_ownership", return_value={
                "foreignOwnershipAdopted": False, "pending": None, "pathUUIDs": ["test-path"]}), \
                mock.patch.object(multi_vtep.time, "sleep"):
            adapter = multi_vtep.build_standalone_multi_vtep_recovery_adapter(runtime)
            self.assertEqual(adapter.read_import_state(), before)
            adapter.restart_node_agent()
            self.assertEqual(adapter.read_import_state(), after)
        records = [call.args for call in runtime.record.call_args_list]
        self.assertEqual([name for name, _ in records], ["recovery-import-before.json",
                         "recovery-import-after.json", "recovery-import-after.json"])
        self.assertEqual([record["status"] for _, record in records], [before, before, after])
        self.assertEqual([record["process"]["pid"] for _, record in records], ["100", "101", "101"])
        self.assertTrue(all(record["runIdentity"] == "test-run" for _, record in records))
        self.assertEqual(records[-1][1]["launchTime"], launch)

    def test_external_paths_use_profile_identity_for_neighbor_fixture(self):
        order = []

        runtime = mock.Mock()
        runtime.record = mock.Mock()
        runtime.evidence = ROOT
        runtime.run_identity = "test-run"

        def external(*args, **_kwargs):
            order.append(("external", args))
            return multi_vtep.subprocess.CompletedProcess([], 0, "", "")

        def ping(container, namespace, destination):
            order.append(("ping", (container, namespace, destination)))
            return {"pathID": "ok", "returncode": 0}

        runtime.external.side_effect = external
        runtime.ping.side_effect = ping

        adapter = multi_vtep.build_standalone_multi_vtep_forwarding_adapter(runtime)
        profile = multi_vtep.build_standalone_multi_vtep_forwarding_profile()
        path = next(item for item in profile.paths if item.path_id == "external-to-a-vxlan")
        adapter.generate_workload_traffic(path)

        replace_call = (
            "ip", "neigh", "replace",
            path.source_workload_ip, "lladdr", path.source_workload_mac,
            "dev", "br1000", "nud", "permanent",
        )
        ping_call = ("ping", (multi_vtep.EXTERNAL, "multi-vtep-external", path.destination_workload_ip))

        self.assertIn(("external", replace_call), order)
        self.assertIn(ping_call, order)
        self.assertLess(order.index(("external", replace_call)), order.index(ping_call))


if __name__ == "__main__":
    unittest.main()
