import copy
import json
import unittest
from unittest.mock import Mock

from foreign_witness import ForeignSwitch, require_uuid_absent


class ForeignWitnessTests(unittest.TestCase):
    def fixture(self):
        identity = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        calls = []
        record = Mock()
        witness = ForeignSwitch(None, record)
        row = {"_uuid": ["uuid", identity], "name": witness.name,
               "external_ids": ["map", [["evpn.e2e.owner", witness.owner]]],
               "ports": ["set", []]}
        deleted = False

        def nb(*args):
            nonlocal deleted
            calls.append(args)
            if "destroy" in args:
                deleted = True
            if "--columns=_uuid" in args and "list" in args:
                return json.dumps({"headings": ["_uuid"],
                                   "data": [] if deleted else [[["uuid", identity]]]})
            if "create" in args:
                return identity
            if "list" in args:
                return json.dumps({"headings": list(row), "data": [list(row.values())]})
            return ""

        witness.nb = nb
        return witness, row, calls, record

    def test_exact_identity_lifecycle_guarded_command_and_absence_observation(self):
        witness, row, calls, record = self.fixture()
        witness.create()
        identity = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        self.assertEqual(witness.receipt, {"uuid": identity, "name": witness.name,
                                          "owner": witness.owner, "snapshot": row})
        self.assertEqual(calls[:3], [
            ("--bare", "--columns=_uuid", "find", "Logical_Switch", f"name={witness.name}"),
            ("create", "Logical_Switch", f"name={witness.name}",
             f"external_ids:evpn.e2e.owner={witness.owner}"),
            ("--format=json", "--columns=_uuid,name,external_ids,ports",
             "list", "Logical_Switch", identity),
        ])
        for stage in ("after-add", "after-check", "after-del"):
            witness.verify(stage)
            self.assertEqual(record.call_args.args,
                             (f"foreign-switch-{stage}.json",
                              {"status": "PASS", "receipt": witness.receipt}))
        witness.cleanup()
        self.assertEqual(calls[-3:], [
            ("--format=json", "--columns=_uuid,name,external_ids,ports", "list", "Logical_Switch", identity),
            ("--timeout=5", "--", "wait-until", "Logical_Switch", identity,
             f"name={witness.name}", 'external_ids={"evpn.e2e.owner"="' + witness.owner + '"}',
             "ports=[]", "--", "destroy", "Logical_Switch", identity),
            ("--format=json", "--columns=_uuid", "list", "Logical_Switch"),
        ])
        self.assertEqual(record.call_args.args, ("foreign-switch-owner-cleanup.json",
                                                {"status": "PASS", "receipt": witness.receipt}))

    def test_changed_identity_or_foreign_port_blocks_cleanup(self):
        for field in ("_uuid", "name", "external_ids", "ports"):
            witness, row, calls, record = self.fixture()
            witness.create()
            witness.verify("positive-control")
            row[field] = copy.deepcopy({
                "_uuid": ["uuid", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"],
                "name": "replaced", "external_ids": ["map", []],
                "ports": ["set", [["uuid", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"]]],
            }[field])
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "foreign switch identity, owner or empty state changed"):
                    witness.cleanup()
                self.assertFalse(any("destroy" in args for args in calls))
                self.assertNotIn("foreign-switch-owner-cleanup.json",
                                 [call.args[0] for call in record.call_args_list])

    def test_preexisting_name_and_missing_receipt_fail_closed(self):
        witness, _, calls, _ = self.fixture()
        witness.nb = Mock(return_value="pre-existing")
        with self.assertRaisesRegex(ValueError, "pre-existing"):
            witness.create()
        witness.nb.assert_called_once()
        with self.assertRaisesRegex(ValueError, "missing"):
            witness.cleanup()
        self.assertFalse(calls)

    def test_transaction_failure_does_not_claim_cleanup_success(self):
        witness, _, calls, record = self.fixture()
        witness.create()
        original = witness.nb

        def nb(*args):
            if "destroy" in args:
                raise ValueError("guard timed out")
            return original(*args)

        witness.nb = nb
        with self.assertRaisesRegex(ValueError, "guard timed out"):
            witness.cleanup()
        self.assertFalse(any("--columns=_uuid" in call and "list" in call for call in calls))
        self.assertNotIn("foreign-switch-owner-cleanup.json",
                         [call.args[0] for call in record.call_args_list])

    def test_cleanup_rejects_receipt_uuid_still_present_after_transaction(self):
        witness, _, calls, record = self.fixture()
        witness.create()
        original = witness.nb

        def nb(*args):
            if "--columns=_uuid" in args and "list" in args:
                calls.append(args)
                return json.dumps({"headings": ["_uuid"], "data": [[["uuid", witness.receipt["uuid"]]]]})
            return original(*args)

        witness.nb = nb
        with self.assertRaisesRegex(ValueError, "exact receipt UUID remains"):
            witness.cleanup()
        self.assertEqual(sum("destroy" in call for call in calls), 1)
        self.assertNotIn("foreign-switch-owner-cleanup.json",
                         [call.args[0] for call in record.call_args_list])

    def test_exact_uuid_absence_needs_a_complete_valid_inventory(self):
        identity = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        survivor = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        require_uuid_absent(json.dumps({"headings": ["_uuid"],
                                        "data": [[["uuid", survivor]]]}), identity)
        for document in (
                {}, {"headings": ["name"], "data": []},
                {"headings": ["_uuid"], "data": [[["uuid", identity]]]},
                {"headings": ["_uuid"], "data": [[["uuid", "malformed"]]]},
                {"headings": ["_uuid"], "data": [[["uuid", survivor]], [["uuid", survivor]]]},
                {"headings": ["_uuid"], "data": [["untyped-uuid"]]}):
            with self.subTest(document=document), self.assertRaises((ValueError, TypeError)):
                require_uuid_absent(json.dumps(document), identity)
