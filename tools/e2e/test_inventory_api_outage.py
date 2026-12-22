"""Offline invariants for the separate real-inventory API outage subcase."""

import copy
import unittest

import inventory_api_outage as outage
import isolated_secondary_cni as fixture
import operator_secondary_cni as contract


def snapshot():
    result = {"frrRIB": {}, "workers": {}}
    for index, node in enumerate(("worker-a", "worker-b")):
        endpoint = {"vtep": f"198.18.30.{index + 2}", "mac": f"02:00:00:00:00:0{index}",
                    "ip": f"10.244.240.{index + 11}"}
        route = {"routeType": 2, "mac": endpoint["mac"], "ip": endpoint["ip"]}
        result["frrRIB"][endpoint["vtep"] + ":1000"] = {"route": {"paths": [[route]]}}
        applied = [{"PathUUID": node + "-exact-uuid", "Endpoint": endpoint}]
        result["workers"][node] = {
            "endpoint": endpoint,
            "fdb": [{"mac": contract.REMOTE_MAC, "dst": contract.REMOTE_VTEP, "flags": ["self"]}],
            "neighbors": [{"dst": contract.REMOTE_IP, "lladdr": contract.REMOTE_MAC,
                           "state": ["PERMANENT"]}],
            "export": {"Result": {"Applied": applied}},
            "exportJournal": {"Record": {"Domain": {"NodeUID": node}, "Pending": None,
                                         "State": {"Receipts": [{"Owned": applied[0]}]}}},
            "cni": {"Record": {"Domain": {"NodeUID": node}, "Pending": None, "State": {"Endpoints": {
                "owned": {"Identity": {"workload_uid": node}, "Runtime": {"container_id": node},
                          "Receipt": {"LSPUUID": node + "-lsp"}, "State": "active",
                          "Spec": {"MAC": endpoint["mac"]}, "Admission": {"PodUID": node}}}}}},
        }
    return result


class InventoryAPIOutageTests(unittest.TestCase):
    def test_exact_type2_and_cni_receipts_survive(self):
        before = snapshot()
        outage.assert_preserved(before, copy.deepcopy(before))

    def test_api_error_cannot_authorize_withdrawal_or_change_any_workers_receipt(self):
        for node in ("worker-a", "worker-b"):
            for mutation in ("route", "path-uuid", "durable-receipt", "pending", "domain",
                             "withdrawal-required", "cni-receipt", "cni-state", "foreign-fdb",
                             "foreign-neighbor", "missing-worker"):
                before = snapshot()
                after = copy.deepcopy(before)
                worker = after["workers"][node]
                if mutation == "route":
                    after["frrRIB"].pop(worker["endpoint"]["vtep"] + ":1000")
                elif mutation == "path-uuid":
                    worker["export"]["Result"]["Applied"] = []
                elif mutation == "durable-receipt":
                    worker["exportJournal"]["Record"]["State"]["Receipts"] = []
                elif mutation == "pending":
                    worker["exportJournal"]["Record"]["Pending"] = {"withdraw": "owned"}
                elif mutation == "domain":
                    worker["exportJournal"]["Record"]["Domain"]["NodeUID"] = "foreign"
                elif mutation == "withdrawal-required":
                    worker["exportJournal"]["Record"]["State"]["WithdrawalRequired"] = True
                elif mutation == "cni-receipt":
                    worker["cni"]["Record"]["State"]["Endpoints"]["owned"]["Receipt"] = {}
                elif mutation == "cni-state":
                    worker["cni"]["Record"]["State"]["Endpoints"]["owned"]["State"] = "deleted"
                elif mutation == "foreign-fdb":
                    worker["fdb"] = []
                elif mutation == "foreign-neighbor":
                    worker["neighbors"] = []
                else:
                    after["workers"].pop(node)
                with self.subTest(node=node, mutation=mutation), self.assertRaises(fixture.IsolationError):
                    outage.assert_preserved(before, after)

    def test_h054_requires_outage_and_recovery_capture_artifacts(self):
        artifacts = contract.INVENTORY_GAP_ARTIFACTS["H054"]
        self.assertIn("inventory-api-outage.json", artifacts)
        self.assertIn("API-recovered-inventory-worker-a-net1.pcap", artifacts)
        self.assertIn("API-recovered-inventory-frr-workload-decoded.json", artifacts)
        self.assertIn("API-recovered-inventory-cross-worker-captures.json", artifacts)
        self.assertTrue(artifacts <= contract.INVENTORY_EVIDENCE_ARTIFACTS)
        self.assertNotIn("inventory-api-outage.json", contract.INVENTORY_BASE_ARTIFACTS)
