"""H054 API transport-outage subcase with real Type-2 and durable receipts."""

import time

import containerlab as lab
import isolated_secondary_cni as fixture
import operator_secondary_cni as contract
from cni_lifecycle_gaps import (
    api_outage_rule, assert_receipts_preserved, check_from_original_call,
    endpoint_database_snapshot, require_api_transport_failure, worker_api_outage,
)
from foreign_witness import ForeignSwitch


def assert_preserved(before, after):
    if before["workers"].keys() != after["workers"].keys():
        raise fixture.IsolationError("API outage changed the observed worker set")
    if contract.inventory_all_type2_paths(before["frrRIB"]) != contract.inventory_all_type2_paths(after["frrRIB"]):
        raise fixture.IsolationError("API outage changed the Type-2 RIB")
    assert_receipts_preserved(
        {node: worker["cni"] for node, worker in before["workers"].items()},
        {node: worker["cni"] for node, worker in after["workers"].items()},
    )
    for node in before["workers"]:
        contract.assert_inventory_survivor(before, after, node)
        old = before["workers"][node]["exportJournal"]["Record"]
        new = after["workers"][node]["exportJournal"]["Record"]
        receipts = old["State"]["Receipts"]
        if (len(receipts) != 1 or old["Pending"] is not None or new["Pending"] is not None or
                old["Domain"] != new["Domain"] or old["State"] != new["State"]):
            raise fixture.IsolationError("API outage changed the durable Type-2 receipt or created an intent")


def run(test, endpoints, identities, installation):
    report = {"status": "IN_PROGRESS", "injectionCleanup": "NOT_REACHED", "samples": [],
              "scope": "worker A API outage; both workers' exact Type-2 UUIDs, FRR routes, CNI/DB receipts and foreign state"}
    test.record("inventory-api-outage.json", report)
    pods = {suffix: test.get_json("-n", "evpn-system", "get", "pod", endpoints[node]["pod"])
            for suffix, node in zip(("a", "b"), test.workers)}
    test.check_cni(pods)
    before = test.gap_snapshot(endpoints)
    for node in test.workers:
        contract.verify_local_export_evidence(
            before["workers"][node]["export"], before["workers"][node]["exportJournal"],
            before["frrRIB"], endpoints[node], identities[node], installation)
    node = test.workers[0]
    rule = api_outage_rule(test, node, before["workers"][node]["agentPods"])
    database_before = endpoint_database_snapshot(test, pods)
    report.update(before=before, databasesBefore=database_before, rule=rule)
    witness = ForeignSwitch(
        lambda *args: test.k("-n", "cni-test", "exec", "deploy/secondary-ovn-central",
                             "--", "ovn-nbctl", *args).stdout, test.record)
    witness.create()
    report["foreignReceipt"] = witness.receipt
    try:
        with worker_api_outage(test, node, rule) as injection:
            report["injection"] = injection
            result = check_from_original_call(
                test, node, test.cni_attachment_ids["a"]["wrapperCallDirectory"], check=False)
            report["checkFailure"] = {"returncode": result.returncode,
                                      "stdout": result.stdout, "stderr": result.stderr}
            test.record("inventory-api-outage.json", report)
            require_api_transport_failure(result)
            for index in range(3):
                time.sleep(5)
                sample = test.gap_snapshot(endpoints)
                report["samples"].append(sample)
                test.record("inventory-api-outage.json", report)
                assert_preserved(before, sample)
                if endpoint_database_snapshot(test, pods) != database_before:
                    raise fixture.IsolationError("API outage changed the exact owned NB/OVS rows")
                witness.verify(f"api-type2-{index}")
        report["injectionCleanup"] = "PASS"
        test.check_cni(pods)
        for node in test.workers:
            test.await_local_export(node, endpoints[node], identities[node], installation)
        after = test.gap_snapshot(endpoints)
        assert_preserved(before, after)
        if endpoint_database_snapshot(test, pods) != database_before:
            raise fixture.IsolationError("API restoration changed the exact owned NB/OVS rows")
        for node in test.workers:
            contract.verify_local_export_evidence(
                after["workers"][node]["export"], after["workers"][node]["exportJournal"],
                after["frrRIB"], endpoints[node], identities[node], installation)
        witness.verify("api-type2-restored")
        report["after"] = after
        report["dataplane"] = test.verify_inventory_recovered_dataplane(endpoints, "API")
    except (fixture.IsolationError, lab.LabError, OSError, ValueError, KeyError, TypeError,
            fixture.subprocess.TimeoutExpired) as error:
        report.update(status="FAIL", error=str(error))
        raise
    finally:
        if "injection" in report:
            report["injectionCleanup"] = report["injection"]["status"]
        try:
            witness.cleanup()
            report["foreignCleanup"] = "PASS"
        finally:
            test.record("inventory-api-outage.json", report)
    report["status"] = "PASS"
    test.record("inventory-api-outage.json", report)
    return report
