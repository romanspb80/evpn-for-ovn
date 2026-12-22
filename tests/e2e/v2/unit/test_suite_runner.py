#!/usr/bin/env python3
"""Behavioral tests for unified suite catalog and runner semantics."""

from __future__ import annotations

import unittest

from core import suite_contracts
from core.suite_runner import EVIDENCE_SCHEMA, STATUS_FAILED, STATUS_PASSED, SuiteRunner


class SuiteRunnerTests(unittest.TestCase):
    def test_multi_vtep_extends_single_vtep_contract_set(self):
        runner = SuiteRunner()
        single_vtep = {contract.id for contract in runner.resolve(suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)}
        multi_vtep = {contract.id for contract in runner.resolve(suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)}
        self.assertTrue(single_vtep.issubset(multi_vtep))
        self.assertIn("TSV2-C101", multi_vtep)
        self.assertNotIn("TSV2-C101", single_vtep)

    def test_equivalent_contracts_use_one_case_execution(self):
        runner = SuiteRunner()
        calls = {"control": 0}

        def control_case():
            calls["control"] += 1
            return {"observations": {"ok": True}, "evidence": ["baseline-control-plane.json"]}

        evidence = runner.execute(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            execute=False,
            run_identity="readonly-suite-runner",
            source_snapshot={"status": "test"},
            artifact_identity={"status": "test"},
            case_handlers={
                "case-control-plane-baseline": control_case,
                "case-cleanup": lambda: {"observations": {"ok": True}, "evidence": ["standalone-single-vtep-result.json"]},
                "case-acceptance": lambda: {"observations": {"ok": True}, "evidence": ["suite-evidence-v1.json"]},
            },
        )
        self.assertEqual(calls["control"], 1)
        statuses = {
            item["id"]: item["status"]
            for item in evidence["contracts"]
            if item["id"] in {"TSV2-C001", "TSV2-C002", "TSV2-C003"}
        }
        self.assertEqual(statuses, {
            "TSV2-C001": STATUS_PASSED,
            "TSV2-C002": STATUS_PASSED,
            "TSV2-C003": STATUS_PASSED,
        })

    def test_failed_prerequisites_block_mutating_and_finalization_cases(self):
        for profile in (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP, suite_contracts.PROFILE_STANDALONE_MULTI_VTEP):
            calls = []
            def fail():
                calls.append("control")
                raise RuntimeError("primary failure")
            def forbidden():
                calls.append("dependent")
                raise AssertionError("dependent case must not execute")
            handlers = {case: forbidden for case in ("case-dataplane-forwarding", "case-lifecycle", "case-recovery", "case-cleanup", "case-acceptance")}
            handlers["case-control-plane-baseline"] = fail
            result = SuiteRunner().execute(profile_id=profile, execute=True,
                run_identity="failure-run", source_snapshot={}, artifact_identity={}, case_handlers=handlers)
            self.assertEqual(calls, ["control"])
            outcomes = {item["id"]: item for item in result["contracts"]}
            self.assertEqual(outcomes["TSV2-C001"]["status"], "FAILED")
            for contract in ("TSV2-C004", "TSV2-C007", "TSV2-C010", "TSV2-C011"):
                self.assertEqual(outcomes[contract]["status"], "NOT_EXECUTED")
                self.assertIn("blocked by prerequisites", outcomes[contract]["error"])

    def test_missing_profile_capability_fails_explicitly(self):
        original_profile = suite_contracts.PROFILES[suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP]
        suite_contracts.PROFILES[suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP] = suite_contracts.DeploymentProfile(
            id=original_profile.id,
            title=original_profile.title,
            use_case=original_profile.use_case,
            capabilities=frozenset(),
            notes=original_profile.notes,
        )
        try:
            evidence = SuiteRunner().execute(
                profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                execute=False,
                run_identity="readonly-missing-cap",
                source_snapshot={"status": "test"},
                artifact_identity={"status": "test"},
                case_handlers={},
            )
        finally:
            suite_contracts.PROFILES[suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP] = original_profile

        c001 = next(item for item in evidence["contracts"] if item["id"] == "TSV2-C001")
        self.assertEqual(c001["status"], STATUS_FAILED)
        self.assertIn("missing required capabilities", c001["error"])

    def test_profile_cannot_silently_disable_shared_mandatory_contract(self):
        contract = suite_contracts.CATALOG["TSV2-C001"]
        original = contract.applicability
        suite_contracts.CATALOG["TSV2-C001"] = suite_contracts.TestContract(
            id=contract.id,
            purpose=contract.purpose,
            applicability=frozenset({suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP}),
            required_inputs=contract.required_inputs,
            required_observations=contract.required_observations,
            semantic_assertions=contract.semantic_assertions,
            mandatory_evidence=contract.mandatory_evidence,
            acceptance_criteria=contract.acceptance_criteria,
            dependencies=contract.dependencies,
            required_capabilities=contract.required_capabilities,
            case_id=contract.case_id,
            requires_execute=contract.requires_execute,
            mandatory=contract.mandatory,
        )
        try:
            with self.assertRaisesRegex(RuntimeError, "missing shared mandatory contracts"):
                SuiteRunner().resolve(suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)
        finally:
            suite_contracts.CATALOG["TSV2-C001"] = suite_contracts.TestContract(
                id=contract.id,
                purpose=contract.purpose,
                applicability=original,
                required_inputs=contract.required_inputs,
                required_observations=contract.required_observations,
                semantic_assertions=contract.semantic_assertions,
                mandatory_evidence=contract.mandatory_evidence,
                acceptance_criteria=contract.acceptance_criteria,
                dependencies=contract.dependencies,
                required_capabilities=contract.required_capabilities,
                case_id=contract.case_id,
                requires_execute=contract.requires_execute,
                mandatory=contract.mandatory,
            )

    def test_invalid_evidence_rejected_consistently(self):
        runner = SuiteRunner()
        base = {
            "schema": EVIDENCE_SCHEMA,
            "schemaVersion": 1,
            "executionPhase": "EXECUTE",
            "runIdentity": "run-invalid",
            "sourceSnapshot": {
                "runIdentity": "run-invalid",
                "sourceIdentity": {"kind": "engineering-snapshot", "value": "run-invalid"},
                "artifactInputManifest": {
                    "status": "present",
                    "file": "artifacts-input.manifest.json",
                    "sha256": "a" * 64,
                },
            },
            "artifactIdentity": {
                "verificationRecord": {
                    "status": "present",
                    "file": "artifacts-verification-record.json",
                    "sha256": "b" * 64,
                },
            },
            "resolvedContractIDs": [contract.id for contract in runner.resolve(suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP)],
            "contracts": [],
        }

        verdict_a = runner.validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
            evidence={**base, "deploymentProfile": suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP},
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
        )
        verdict_b = runner.validate_evidence(
            profile_id=suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
            evidence={
                **base,
                "deploymentProfile": suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                "resolvedContractIDs": [contract.id for contract in runner.resolve(suite_contracts.PROFILE_STANDALONE_MULTI_VTEP)],
            },
            cleanup_status="PASS_INDEPENDENTLY_VERIFIED",
        )

        self.assertEqual(verdict_a["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertEqual(verdict_b["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertEqual(verdict_a["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(verdict_b["finalAcceptance"], "INCOMPLETE")


if __name__ == "__main__":
    unittest.main()
