"""Offline fault-injection safety checks, not live qualification."""

import copy
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

import cni_lifecycle_gaps as gaps
import isolated_secondary_cni as fixture


class LifecycleGapTests(unittest.TestCase):
    def test_api_rule_rejects_ambiguous_endpoint_or_non_host_network_agent(self):
        obj = Mock(owner="unique-owner")
        endpoint = {"subsets": [{"addresses": [{"ip": "192.0.2.1"}], "ports": [{"port": 6443}]}]}
        agents = [{"spec": {"nodeName": "worker-a", "hostNetwork": True}}]
        obj.get_json.return_value = endpoint
        self.assertIn("unique-owner-api-outage", gaps.api_outage_rule(obj, "worker-a", agents))
        for candidates in ([], agents * 2, [{"spec": {"nodeName": "worker-a", "hostNetwork": False}}]):
            with self.subTest(agents=candidates), self.assertRaises(fixture.IsolationError):
                gaps.api_outage_rule(obj, "worker-a", candidates)
        for port in (True, 0, 65536, "6443"):
            invalid = copy.deepcopy(endpoint)
            invalid["subsets"][0]["ports"][0]["port"] = port
            obj.get_json.return_value = invalid
            with self.subTest(port=port), self.assertRaises(fixture.IsolationError):
                gaps.api_outage_rule(obj, "worker-a", agents)
        obj.get_json.return_value = {"subsets": endpoint["subsets"] * 2}
        with self.assertRaises(fixture.IsolationError):
            gaps.api_outage_rule(obj, "worker-a", agents)
        obj.worker.assert_not_called()

    def test_api_rule_cleanup_covers_uncertain_insertions_and_refuses_disappearing_rules(self):
        for installed, present, passes in ((True, 0, True), (True, 1, False), (True, 2, False),
                                          (False, 0, False), (False, 1, False)):
            obj = Mock(owner="unique-owner")
            def worker(*args, **kwargs):
                if "-I" in args and not installed:
                    raise RuntimeError("insert result unavailable")
                return subprocess.CompletedProcess([], present if "-C" in args else 0, "", "")
            obj.worker.side_effect = worker
            with self.subTest(installed=installed, present=present):
                if passes:
                    with gaps.worker_api_outage(obj, "worker-a", ["exact-owned-rule"]) as cleanup:
                        self.assertEqual(cleanup["status"], "BLOCKED")
                    self.assertEqual(cleanup["status"], "PASS")
                else:
                    with self.assertRaises((RuntimeError, fixture.IsolationError)):
                        with gaps.worker_api_outage(obj, "worker-a", ["exact-owned-rule"]):
                            pass
                removed = [call.args for call in obj.worker.call_args_list if "-D" in call.args]
                self.assertEqual(len(removed), int(present == 0))
                if removed:
                    self.assertEqual(removed[0][-1], "exact-owned-rule")

    def test_api_rule_refuses_preexisting_owner_marker_without_modification(self):
        obj = Mock(owner="unique-owner")
        obj.worker.return_value = subprocess.CompletedProcess([], 0, "unique-owner-api-outage", "")
        with self.assertRaisesRegex(fixture.IsolationError, "pre-existing"):
            with gaps.worker_api_outage(obj, "worker-a", ["exact-owned-rule"]):
                self.fail("pre-existing injection was accepted")
        self.assertEqual(obj.worker.call_count, 1)

    def test_api_rule_records_cleanup_when_the_proof_fails(self):
        obj = Mock(owner="unique-owner")
        obj.worker.return_value = subprocess.CompletedProcess([], 0, "", "")
        with self.assertRaisesRegex(ValueError, "proof failed"):
            with gaps.worker_api_outage(obj, "worker-a", ["exact-owned-rule"]) as cleanup:
                raise ValueError("proof failed")
        self.assertEqual(cleanup["status"], "PASS")
        self.assertTrue(any("-D" in call.args for call in obj.worker.call_args_list))

    def test_api_outage_must_be_an_observed_transport_failure_not_an_auth_error(self):
        for error in ('Get "https://api/api/v1/pods": connect: connection refused',
                      'Get "https://api/api/v1/pods": read: connection reset by peer',
                      'Get "https://api/api/v1/nodes/worker": net/http: request canceled '
                      '(Client.Timeout exceeded while awaiting headers)'):
            gaps.require_api_transport_failure(subprocess.CompletedProcess([], 1, "", error))
        for code, error in ((0, "https://api: connection refused"),
                            (1, "https://api: Forbidden"), (1, "CNI attachment unready"),
                            (1, "https://api: Unauthorized")):
            with self.subTest(error=error), self.assertRaises(fixture.IsolationError):
                gaps.require_api_transport_failure(subprocess.CompletedProcess([], code, "", error))

    def test_api_errors_cannot_change_endpoint_set_receipts_state_or_domain(self):
        before = {"a": {"Record": {"Domain": {"NodeUID": "a"}, "Pending": None,
                                    "State": {"Endpoints": {"ep": {
                                        "Receipt": {"LSPUUID": "exact"},
                                        "Identity": {"workload_uid": "uid"},
                                        "State": "active", "VerifiedAt": "old",
                                    }}}}}}
        gaps.assert_receipts_preserved(before, copy.deepcopy(before))
        after = copy.deepcopy(before)
        after["a"]["Record"]["State"]["Endpoints"]["ep"]["VerifiedAt"] = "new"
        gaps.assert_receipts_preserved(before, after)
        for mutation in ("domain", "pending", "endpoint", "receipt", "state"):
            after = copy.deepcopy(before)
            record = after["a"]["Record"]
            if mutation == "domain":
                record["Domain"]["NodeUID"] = "foreign"
            elif mutation == "pending":
                record["Pending"] = {"Operation": "cni-orphan-del"}
            elif mutation == "endpoint":
                record["State"]["Endpoints"].clear()
            elif mutation == "receipt":
                record["State"]["Endpoints"]["ep"]["Receipt"]["LSPUUID"] = "replacement"
            else:
                record["State"]["Endpoints"]["ep"]["State"] = "deleted"
            with self.subTest(mutation=mutation), self.assertRaises(fixture.IsolationError):
                gaps.assert_receipts_preserved(before, after)

    def test_del_injection_is_opt_in_and_only_suppresses_exact_sandbox_uid(self):
        obj = object.__new__(gaps.LifecycleGaps)
        obj.gap_case = "api-outage"
        self.assertEqual(obj.cni_wrapper_fault_injection(), "")
        self.assertEqual(fixture.IsolatedSecondaryCNI.cni_wrapper_fault_injection(obj), "")
        obj.gap_case = "missed-del"
        fragment = obj.cni_wrapper_fault_injection()
        container = "a" * 64
        uid = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        for command, marker, claimed_uid, sandbox, expected, suppressed in (
                ("DEL", True, uid, container, 0, True),
                ("DEL", False, uid, container, 17, False),
                ("CHECK", True, uid, container, 17, False),
                ("ADD", True, uid, container, 17, False),
                ("DEL", True, "different", container, 1, False),
                ("DEL", True, uid, "../escape", 1, False)):
            with self.subTest(command=command, marker=marker, uid=claimed_uid, sandbox=sandbox), \
                    tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                if marker:
                    (directory / ("suppress-del-" + container)).write_text(uid + "\n")
                script = 'dir="$1"\n' + fragment.replace(
                    "/run/evpn-cni-evidence/", temp + "/") + '\necho real > "$dir/real"; exit 17\n'
                result = subprocess.run(
                    ["sh", "-c", script, "sh", temp], text=True, capture_output=True,
                    env={**os.environ, "CNI_COMMAND": command, "CNI_CONTAINERID": sandbox,
                         "CNI_ARGS": f"IgnoreUnknown=1;K8S_POD_UID={claimed_uid};K8S_POD_NAME=pod-a"})
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual((directory / "suppressed").exists(), suppressed)
                self.assertEqual((directory / "real").exists(), expected == 17)

    def test_api_injection_failure_always_removes_only_the_owned_rule(self):
        obj = object.__new__(gaps.LifecycleGaps)
        obj.workers = ["worker-a", "worker-b"]
        obj.owner = "unique-owner"
        obj.verify_operator = Mock(return_value=(None, None, [
            {"spec": {"nodeName": "worker-a", "hostNetwork": True}}], None))
        obj.get_json = Mock(return_value={"subsets": [
            {"addresses": [{"ip": "192.0.2.1"}], "ports": [{"port": 6443}]}]})
        obj.read_journal = Mock(return_value={})
        obj.db_snapshot = Mock(return_value={})
        obj.record = Mock()
        obj.worker = Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        obj.cni_attachment_ids = {"a": {"wrapperCallDirectory": "original-call"}}
        obj.check_from_original_call = Mock(side_effect=RuntimeError("observation failed"))
        with self.assertRaisesRegex(RuntimeError, "observation failed"):
            obj.api_outage({})
        calls = [call.args for call in obj.worker.call_args_list]
        inserted = next(call for call in calls if "-I" in call)
        removed = next(call for call in calls if "-D" in call)
        self.assertEqual(inserted[7:], removed[6:])
        self.assertIn("unique-owner-api-outage", removed)
        self.assertNotIn("-F", sum((list(call) for call in calls), []))
        obj.record.assert_called_once()

    def test_gap_requires_both_authenticated_continuity_and_independent_witness(self):
        obj = object.__new__(gaps.LifecycleGaps)
        obj.authenticated = False
        obj.foreign_witness = Mock()
        with self.assertRaises(fixture.IsolationError):
            obj.endpoints_before_delete({})
        obj.authenticated = True
        obj.foreign_witness = None
        with self.assertRaises(fixture.IsolationError):
            obj.endpoints_before_delete({})

    def test_result_refuses_unexecuted_case(self):
        obj = object.__new__(gaps.LifecycleGaps)
        obj.gap_case = "missed-del"
        obj.gap_results = {}
        with self.assertRaisesRegex(fixture.IsolationError, "did not pass"):
            obj.result_details()

    def test_recovery_requires_all_three_packets_not_a_loss_substring(self):
        obj = object.__new__(gaps.LifecycleGaps)
        obj.verify_bindings = Mock()
        obj.check_cni = Mock()
        obj.record = Mock()
        pods = {suffix: {"metadata": {"uid": suffix}} for suffix in ("a", "b")}
        for output, passes in (("3 packets transmitted, 3 received, 0% packet loss", True),
                               ("3 packets transmitted, 3 received, 0.0% packet loss", True),
                               ("3 packets transmitted, 0 received, 100% packet loss", False),
                               ("3 packets transmitted, 2 received, 33.3% packet loss", False),
                               ("0% packet loss", False)):
            obj.record.reset_mock()
            obj.k = Mock(return_value=subprocess.CompletedProcess([], 0, output))
            with self.subTest(output=output):
                if passes:
                    obj.check_recovery(pods, "recovered")
                    obj.record.assert_called_once()
                else:
                    with self.assertRaises(fixture.IsolationError):
                        obj.check_recovery(pods, "recovered")
                    obj.record.assert_not_called()
