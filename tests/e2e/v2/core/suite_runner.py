#!/usr/bin/env python3
"""Common standalone suite runner and evidence validator."""

from __future__ import annotations

from dataclasses import dataclass
import datetime
import json
from pathlib import Path
import re
from typing import Any, Callable, Dict, Iterable, List, Mapping, MutableMapping

from core.execution_events import EventStream
from core.semantic_steps import semantic_scope
from core import suite_contracts  # type: ignore[no-redef]
from core.suite_cases import (  # type: ignore[no-redef]
    validate_control_plane_observations,
    validate_forwarding_observations,
    validate_lifecycle_observations,
    validate_recovery_observations,
)


STATUS_PASSED = "PASSED"
STATUS_FAILED = "FAILED"
STATUS_NOT_APPLICABLE = "NOT_APPLICABLE"
STATUS_NOT_EXECUTED = "NOT_EXECUTED"
STATUS_SKIPPED = "SKIPPED"

EVIDENCE_SCHEMA = "evpn-unified-suite-evidence-v1"
EVIDENCE_PHASE_EXECUTE = "EXECUTE"
EVIDENCE_PHASE_READ_ONLY = "READ_ONLY"

_ALLOWED_STATUSES = {
    STATUS_PASSED,
    STATUS_FAILED,
    STATUS_NOT_APPLICABLE,
    STATUS_NOT_EXECUTED,
    STATUS_SKIPPED,
}

_PROFILE_SCENARIO = {
    suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP: "standalone-type2",
    suite_contracts.PROFILE_STANDALONE_MULTI_VTEP: "standalone-multivtep-type2",
    suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP: "operator-cni-multivtep-type2",
}

_CONTROL_CONTRACTS = {"TSV2-C001", "TSV2-C002", "TSV2-C003"}
_FORWARDING_CONTRACTS = {"TSV2-C004", "TSV2-C005", "TSV2-C006", "TSV2-C101", "TSV2-C102"}
_LIFECYCLE_CONTRACTS = {"TSV2-C007", "TSV2-C008", "TSV2-C009", "TSV2-C103"}
_RECOVERY_CONTRACTS = {"TSV2-C104"}


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _is_hex40(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def _is_snapshot_identity(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{5,127}", value) is not None


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _required_evidence_for_contract(contract: suite_contracts.TestContract, profile_id: str) -> set[str]:
    if contract.id == "TSV2-C010":
        if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
            return {"standalone-single-vtep-result.json"}
        if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
            return {"standalone-multi-vtep-result.json"}
        if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            return {"k8s-result.json"}
    return set(contract.mandatory_evidence)


@dataclass(frozen=True)
class ContractOutcome:
    contract_id: str
    case_id: str
    status: str
    error: str
    observations: Mapping[str, Any]
    evidence: Iterable[str]
    started_at: str
    finished_at: str


class SuiteRunnerError(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_case_payload(value: Any) -> Dict[str, Any]:
    if value is None:
        return {"observations": {}, "evidence": []}
    if isinstance(value, dict):
        observations = value.get("observations")
        evidence = value.get("evidence")
        return {
            "observations": observations if isinstance(observations, dict) else value,
            "evidence": list(evidence) if isinstance(evidence, (list, tuple)) else [],
        }
    return {"observations": {"value": value}, "evidence": []}


def _topological_contract_order(contracts: List[suite_contracts.TestContract]) -> List[suite_contracts.TestContract]:
    by_id = {contract.id: contract for contract in contracts}
    visited: Dict[str, bool] = {}
    result: List[suite_contracts.TestContract] = []

    def visit(contract_id: str, stack: List[str]) -> None:
        state = visited.get(contract_id)
        if state is True:
            return
        if state is False:
            cycle = " -> ".join([*stack, contract_id])
            raise SuiteRunnerError(f"contract dependency cycle: {cycle}")
        if contract_id not in by_id:
            raise SuiteRunnerError(f"contract dependency outside applicability set: {contract_id}")
        visited[contract_id] = False
        contract = by_id[contract_id]
        for dep in contract.dependencies:
            if dep in by_id:
                visit(dep, [*stack, contract_id])
        visited[contract_id] = True
        result.append(contract)

    for contract in sorted(contracts, key=lambda item: item.id):
        visit(contract.id, [])
    return result


class SuiteRunner:
    def __init__(self) -> None:
        self.catalog = suite_contracts.CATALOG

    def resolve(self, profile_id: str) -> List[suite_contracts.TestContract]:
        return _topological_contract_order(suite_contracts.applicable_contracts(profile_id))

    def execute(
        self,
        *,
        profile_id: str,
        execute: bool,
        run_identity: str,
        source_snapshot: Mapping[str, Any],
        artifact_identity: Mapping[str, Any],
        case_handlers: Mapping[str, Callable[[], Any]],
        defer_kubernetes_finalization: bool = False,
    ) -> Dict[str, Any]:
        if defer_kubernetes_finalization and (profile_id != suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP or not execute):
            raise SuiteRunnerError("deferred finalization requires Kubernetes EXECUTE")
        profile = suite_contracts.profile(profile_id)
        contracts = self.resolve(profile_id)
        case_cache: Dict[str, ContractOutcome] = {}
        outcomes: List[ContractOutcome] = []

        events = EventStream(profile_id, "suite-runner", run_identity)
        phase = "execute" if execute else "baseline"
        for contract in contracts:
            fields = {"contract_id": contract.id, "case_id": contract.case_id}
            started_at = _utc_now()
            if defer_kubernetes_finalization and contract.id in {"TSV2-C010", "TSV2-C011"}:
                events.emit("V2.CASE.NOT_RUN", phase=phase, status=STATUS_NOT_EXECUTED, reason="deferred-finalization", **fields)
                outcomes.append(ContractOutcome(
                    contract_id=contract.id, case_id=contract.case_id,
                    status=STATUS_NOT_EXECUTED, error="deferred until independent teardown replay",
                    observations={}, evidence=(), started_at=started_at, finished_at=_utc_now(),
                ))
                continue
            missing = sorted(contract.required_capabilities - profile.capabilities)
            if missing:
                events.emit("V2.CASE.NOT_RUN", phase=phase, status=STATUS_FAILED, reason="missing-capability", **fields)
                outcomes.append(
                    ContractOutcome(
                        contract_id=contract.id,
                        case_id=contract.case_id,
                        status=STATUS_FAILED,
                        error=(
                            "profile is missing required capabilities: "
                            + ", ".join(missing)
                        ),
                        observations={},
                        evidence=(),
                        started_at=started_at,
                        finished_at=_utc_now(),
                    )
                )
                continue

            if contract.requires_execute and not execute:
                events.emit("V2.CASE.NOT_RUN", phase=phase, status=STATUS_NOT_EXECUTED, reason="requires-execute", **fields)
                outcomes.append(
                    ContractOutcome(
                        contract_id=contract.id,
                        case_id=contract.case_id,
                        status=STATUS_NOT_EXECUTED,
                        error="contract requires --execute",
                        observations={},
                        evidence=(),
                        started_at=started_at,
                        finished_at=_utc_now(),
                    )
                )
                continue

            cached = case_cache.get(contract.case_id)
            if cached is not None:
                events.emit("V2.CASE.REUSE", phase=phase, status=cached.status, reused_from=cached.contract_id, **fields)
                outcomes.append(
                    ContractOutcome(
                        contract_id=contract.id,
                        case_id=contract.case_id,
                        status=cached.status,
                        error=cached.error,
                        observations=cached.observations,
                        evidence=cached.evidence,
                        started_at=started_at,
                        finished_at=_utc_now(),
                    )
                )
                continue

            applicable = {item.id for item in contracts}
            prior = {item.contract_id: item.status for item in outcomes}
            blocked = [dep for dep in contract.dependencies
                       if dep in applicable and prior.get(dep) != STATUS_PASSED]
            if blocked:
                events.emit("V2.CASE.NOT_RUN", phase=phase, status=STATUS_NOT_EXECUTED, reason="blocked-prerequisites", **fields)
                outcomes.append(ContractOutcome(
                    contract_id=contract.id, case_id=contract.case_id,
                    status=STATUS_NOT_EXECUTED,
                    error="blocked by prerequisites: " + ", ".join(blocked),
                    observations={}, evidence=(), started_at=started_at,
                    finished_at=_utc_now(),
                ))
                continue

            handler = case_handlers.get(contract.case_id)
            if handler is None:
                events.emit("V2.CASE.NOT_RUN", phase=phase, status=STATUS_FAILED, reason="missing-handler", **fields)
                outcome = ContractOutcome(
                    contract_id=contract.id,
                    case_id=contract.case_id,
                    status=STATUS_FAILED,
                    error=f"missing case handler for {contract.case_id}",
                    observations={},
                    evidence=(),
                    started_at=started_at,
                    finished_at=_utc_now(),
                )
            else:
                with events.span("CASE", phase=phase, **fields) as event:
                    try:
                        with semantic_scope(events, phase=phase, **fields):
                            payload = _normalize_case_payload(handler())
                    except Exception as error:  # noqa: BLE001
                        outcome = ContractOutcome(
                            contract_id=contract.id,
                            case_id=contract.case_id,
                            status=STATUS_FAILED,
                            error=str(error),
                            observations={},
                            evidence=(),
                            started_at=started_at,
                            finished_at=_utc_now(),
                        )
                    else:
                        outcome = ContractOutcome(
                            contract_id=contract.id,
                            case_id=contract.case_id,
                            status=STATUS_PASSED,
                            error="",
                            observations=payload["observations"],
                            evidence=payload["evidence"],
                            started_at=started_at,
                            finished_at=_utc_now(),
                        )
                    event["status"] = outcome.status

            case_cache[contract.case_id] = outcome
            outcomes.append(outcome)

        evidence = {
            "schema": EVIDENCE_SCHEMA,
            "schemaVersion": 1,
            "executionPhase": EVIDENCE_PHASE_EXECUTE if execute else EVIDENCE_PHASE_READ_ONLY,
            "runIdentity": run_identity,
            "deploymentProfile": profile.id,
            "sourceSnapshot": dict(source_snapshot),
            "artifactIdentity": dict(artifact_identity),
            "execute": execute,
            "contracts": [
                {
                    "id": outcome.contract_id,
                    "caseID": outcome.case_id,
                    "status": outcome.status,
                    "error": outcome.error,
                    "observations": dict(outcome.observations),
                    "evidence": list(outcome.evidence),
                    "startedAt": outcome.started_at,
                    "finishedAt": outcome.finished_at,
                }
                for outcome in outcomes
            ],
            "resolvedContractIDs": [contract.id for contract in contracts],
            "generatedAt": _utc_now(),
        }
        return evidence

    def validate_evidence(
        self,
        *,
        profile_id: str,
        evidence: Mapping[str, Any],
        cleanup_status: str,
        expected_run_identity: str | None = None,
        expected_execution_phase: str | None = None,
        expected_source_snapshot: Mapping[str, Any] | None = None,
        expected_artifact_identity: Mapping[str, Any] | None = None,
        independent_cleanup_observation: Mapping[str, Any] | None = None,
        evidence_dir=None,
    ) -> Dict[str, Any]:
        issues: List[str] = []
        profile = suite_contracts.profile(profile_id)
        # Kubernetes needs the dedicated pinned post-teardown replay. The
        # generic execution-only API cannot qualify a self-reported cleanup.
        if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            issues.append("Kubernetes final acceptance requires pinned post-teardown replay")
        resolved_contracts = self.resolve(profile.id)
        contract_by_id = {contract.id: contract for contract in resolved_contracts}
        mandatory_ids = [contract.id for contract in resolved_contracts if contract.mandatory]

        schema = evidence.get("schema")
        if schema != EVIDENCE_SCHEMA:
            issues.append(f"invalid evidence schema: expected {EVIDENCE_SCHEMA!r}, got {schema!r}")
        if evidence.get("schemaVersion") != 1:
            issues.append("unsupported evidence schema version")
        if evidence.get("deploymentProfile") != profile.id:
            issues.append(
                "evidence deployment profile mismatch: "
                f"expected {profile.id!r}, got {evidence.get('deploymentProfile')!r}"
            )

        run_identity = evidence.get("runIdentity")
        if not isinstance(run_identity, str) or not run_identity:
            issues.append("missing evidence run identity")
        if expected_run_identity is not None and run_identity != expected_run_identity:
            issues.append(
                "stale evidence run identity mismatch: "
                f"expected {expected_run_identity!r}, got {run_identity!r}"
            )

        phase = evidence.get("executionPhase")
        if phase not in {EVIDENCE_PHASE_EXECUTE, EVIDENCE_PHASE_READ_ONLY}:
            issues.append(f"unsupported evidence execution phase: {phase!r}")
        if expected_execution_phase is not None and phase != expected_execution_phase:
            issues.append(
                "evidence execution phase mismatch: "
                f"expected {expected_execution_phase!r}, got {phase!r}"
            )

        source_snapshot = evidence.get("sourceSnapshot")
        if not isinstance(source_snapshot, Mapping):
            issues.append("missing source snapshot identity")
            source_snapshot = {}
        else:
            source_run = source_snapshot.get("runIdentity")
            if source_run != run_identity:
                issues.append("source snapshot run identity does not match evidence run identity")
            source_id = source_snapshot.get("sourceIdentity")
            if not isinstance(source_id, Mapping):
                issues.append("missing source identity (commit or engineering snapshot)")
            else:
                kind = source_id.get("kind")
                value = source_id.get("value")
                if kind not in {"source-commit", "engineering-snapshot"}:
                    issues.append("source identity kind is unsupported")
                if not isinstance(value, str) or not value:
                    issues.append("source identity value is missing")
                elif kind == "source-commit" and not _is_hex40(value):
                    issues.append("source identity commit must be a 40-hex commit identifier")
                elif kind == "engineering-snapshot" and not _is_snapshot_identity(value):
                    issues.append("source snapshot identity is malformed")
                source_commit = source_id.get("sourceCommit")
                if source_commit is not None and not _is_hex40(source_commit):
                    issues.append("source commit identity in source snapshot is malformed")
                source_archive = source_id.get("sourceArchiveSHA256")
                if source_archive is not None and not _is_sha256(source_archive):
                    issues.append("source archive checksum identity is malformed")
            source_manifest = source_snapshot.get("artifactInputManifest")
            if not isinstance(source_manifest, Mapping):
                issues.append("missing source artifact input manifest identity")
            else:
                if source_manifest.get("status") != "present":
                    issues.append("source artifact input manifest is missing")
                if not _is_sha256(source_manifest.get("sha256")):
                    issues.append("source artifact input manifest checksum is invalid")

        artifact_identity = evidence.get("artifactIdentity")
        if not isinstance(artifact_identity, Mapping):
            issues.append("missing artifact identity")
            artifact_identity = {}
        else:
            verification = artifact_identity.get("verificationRecord")
            if not isinstance(verification, Mapping):
                issues.append("missing artifact verification record identity")
            else:
                if verification.get("status") != "present":
                    issues.append("artifact verification record is missing")
                if not _is_sha256(verification.get("sha256")):
                    issues.append("artifact verification record checksum is invalid")

        if expected_source_snapshot is not None and _canonical(source_snapshot) != _canonical(expected_source_snapshot):
            issues.append("source snapshot identity mismatch")
        if expected_artifact_identity is not None and _canonical(artifact_identity) != _canonical(expected_artifact_identity):
            issues.append("artifact identity mismatch")

        resolved_ids = evidence.get("resolvedContractIDs")
        if not isinstance(resolved_ids, list) or not all(isinstance(item, str) and item for item in resolved_ids):
            issues.append("resolved contract identity list is missing or malformed")
        else:
            expected_ids = [contract.id for contract in resolved_contracts]
            if resolved_ids != expected_ids:
                issues.append("resolved contract identity list mismatch")

        outcomes: MutableMapping[str, str] = {}
        contracts_value = evidence.get("contracts")
        if not isinstance(contracts_value, list):
            issues.append("evidence contracts payload is missing or malformed")
            contracts_value = []
        independent_cleanup = (
            independent_cleanup_observation
            if isinstance(independent_cleanup_observation, Mapping) and independent_cleanup_observation
            else None
        )

        seen_contracts: Dict[str, Mapping[str, Any]] = {}
        for item in contracts_value:
            if not isinstance(item, Mapping):
                issues.append("evidence contract item is malformed")
                continue
            contract_id = item.get("id")
            case_id = item.get("caseID")
            status = item.get("status")
            observations = item.get("observations")
            listed_evidence = item.get("evidence")
            if not isinstance(contract_id, str) or not contract_id:
                issues.append("evidence contract item missing id")
                continue
            if not isinstance(case_id, str) or not case_id:
                issues.append(f"missing case identity for contract {contract_id}")
                continue
            if not isinstance(status, str):
                issues.append(f"missing status for contract {contract_id}")
                continue
            if status not in _ALLOWED_STATUSES:
                issues.append(f"invalid contract status for {contract_id}: {status!r}")
            outcomes[contract_id] = status

            if contract_id in seen_contracts:
                if _canonical(item) != _canonical(seen_contracts[contract_id]):
                    issues.append(f"conflicting duplicate contract outcome: {contract_id}")
                else:
                    issues.append(f"duplicate contract outcome: {contract_id}")
                continue
            seen_contracts[contract_id] = dict(item)

            contract = contract_by_id.get(contract_id)
            if contract is None:
                issues.append(f"contract outcome is not applicable to profile {profile.id}: {contract_id}")
                continue
            if case_id != contract.case_id:
                issues.append(f"contract case identity mismatch for {contract_id}: expected {contract.case_id!r}, got {case_id!r}")

            if not isinstance(listed_evidence, list) or not all(isinstance(name, str) and name for name in listed_evidence):
                issues.append(f"malformed evidence list for contract {contract_id}")
                listed_evidence = []
            required_artifacts = _required_evidence_for_contract(contract, profile.id)
            missing_artifacts = sorted(required_artifacts - set(listed_evidence))
            if missing_artifacts:
                issues.append(
                    f"missing mandatory evidence artifacts for {contract_id}: " + ", ".join(missing_artifacts)
                )

            if not isinstance(item.get("startedAt"), str) or not item.get("startedAt"):
                issues.append(f"missing startedAt for contract {contract_id}")
            if not isinstance(item.get("finishedAt"), str) or not item.get("finishedAt"):
                issues.append(f"missing finishedAt for contract {contract_id}")

            if status != STATUS_PASSED:
                continue

            if not isinstance(observations, Mapping) or not observations:
                issues.append(f"missing semantic observations for passed contract {contract_id}")
                continue
            semantic_observations = observations
            if contract_id == "TSV2-C010" and cleanup_status == "PASS_INDEPENDENTLY_VERIFIED":
                if independent_cleanup is None:
                    issues.append(
                        "independent cleanup observations are required for TSV2-C010 final acceptance"
                    )
                    continue
                semantic_observations = independent_cleanup
            try:
                self._validate_contract_semantics(
                    contract_id=contract_id,
                    observations=semantic_observations,
                    profile_id=profile.id,
                    evidence_phase=phase if isinstance(phase, str) else None,
                    run_identity=expected_run_identity if expected_run_identity is not None else run_identity,
                    evidence_dir=evidence_dir,
                )
            except Exception as error:  # noqa: BLE001
                issues.append(f"semantic validation failed for {contract_id}: {error}")

        missing_contracts = [contract_id for contract_id in mandatory_ids if contract_id not in outcomes]
        if missing_contracts:
            issues.append("missing mandatory contract outcomes: " + ", ".join(missing_contracts))

        execution_evidence_status = "VALID_COMPLETE"
        if missing_contracts:
            execution_evidence_status = "MISSING_EVIDENCE"
        elif issues:
            execution_evidence_status = "INVALID_EVIDENCE"
        else:
            mandatory_statuses = [outcomes[contract_id] for contract_id in mandatory_ids]
            if any(status == STATUS_FAILED for status in mandatory_statuses):
                execution_evidence_status = "EXECUTION_FAILED"
            elif any(status in {STATUS_NOT_EXECUTED, STATUS_SKIPPED} for status in mandatory_statuses):
                execution_evidence_status = "INCOMPLETE_EXECUTION"
            elif any(status == STATUS_NOT_APPLICABLE for status in mandatory_statuses):
                execution_evidence_status = "INVALID_EVIDENCE"

        if cleanup_status == "PASS_INDEPENDENTLY_VERIFIED" and phase == EVIDENCE_PHASE_READ_ONLY:
            issues.append("READ_ONLY evidence cannot be used for final acceptance")
            execution_evidence_status = "INVALID_EVIDENCE"

        if cleanup_status == "PASS_INDEPENDENTLY_VERIFIED" and execution_evidence_status == "VALID_COMPLETE":
            pass_blockers: list[str] = []
            if expected_run_identity is None:
                pass_blockers.append("independent expected run identity is required for final acceptance")
            if expected_execution_phase is None:
                pass_blockers.append("independent expected execution phase is required for final acceptance")
            if expected_source_snapshot is None:
                pass_blockers.append("independent expected source snapshot identity is required for final acceptance")
            if expected_artifact_identity is None:
                pass_blockers.append("independent expected artifact identity is required for final acceptance")
            if independent_cleanup is None:
                pass_blockers.append(
                    "independent cleanup observations are required for final acceptance"
                )
            if phase != EVIDENCE_PHASE_EXECUTE:
                pass_blockers.append("final acceptance requires EXECUTE-phase evidence")
            if pass_blockers:
                issues.extend(pass_blockers)
                execution_evidence_status = "INVALID_EVIDENCE"

        final_acceptance = "INCOMPLETE"
        if cleanup_status in {"FAILED", "CLEANUP_FAILED"}:
            final_acceptance = "FAIL"
        elif execution_evidence_status == "VALID_COMPLETE" and cleanup_status == "PASS_INDEPENDENTLY_VERIFIED":
            final_acceptance = "PASS"

        return {
            "executionEvidenceStatus": execution_evidence_status,
            "cleanupStatus": cleanup_status,
            "finalAcceptance": final_acceptance,
            "mandatoryContracts": mandatory_ids,
            "issues": issues,
        }

    def validate_kubernetes_finalization(self, *, evidence_dir, anchor_sha256, cleanup_sha256):
        """Use the same catalog and semantic readers with independently pinned teardown evidence.

        The generic execution-evidence validator cannot accept a Kubernetes
        result based only on caller-supplied cleanup flags.
        """
        from evidence.kubernetes_finalization import replay
        return replay(evidence_dir, anchor_sha256=anchor_sha256, cleanup_sha256=cleanup_sha256)

    def _validate_contract_semantics(
        self,
        *,
        contract_id: str,
        observations: Mapping[str, Any],
        profile_id: str,
        evidence_phase: str | None,
        run_identity: str | None = None,
        evidence_dir=None,
    ) -> None:
        if contract_id in {"TSV2-C201", "TSV2-C202"}:
            from evidence.kubernetes import read_case_artifact
            if profile_id != suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP or evidence_dir is None or not run_identity:
                raise RuntimeError("independent Kubernetes case artifacts and run identity required")
            try:
                read_case_artifact(evidence_dir=evidence_dir, run_identity=run_identity,
                                   contract_id=contract_id, observation=observations)
            except ValueError as error:
                raise RuntimeError(str(error)) from error
            return
        if contract_id in _CONTROL_CONTRACTS:
            baseline = observations.get("baseline")
            _baseline = baseline if isinstance(baseline, Mapping) else observations
            validate_control_plane_observations(_baseline, execute=False)
            if evidence_phase == EVIDENCE_PHASE_EXECUTE:
                active = observations.get("active")
                if not isinstance(active, Mapping):
                    raise RuntimeError("active execute-phase control-plane observations are missing")
                validate_control_plane_observations(active, execute=True)
            return
        # Compare the suite's inline observations to the original persisted
        # case artifact, not just its hash in the mutable result envelope.
        artifact = ("baseline-dataplane.json" if contract_id in _FORWARDING_CONTRACTS else
                    "lifecycle.json" if contract_id in _LIFECYCLE_CONTRACTS else
                    "restart.json" if contract_id in _RECOVERY_CONTRACTS else None)
        if artifact is not None and evidence_dir is not None:
            source = Path(evidence_dir) / artifact
            if source.is_symlink() or not source.is_file():
                raise RuntimeError(f"missing or unsafe case evidence artifact: {artifact}")
            if _canonical(json.loads(source.read_text(encoding="utf-8"))) != _canonical(observations):
                raise RuntimeError(f"persisted case observations differ from suite evidence: {artifact}")
        if contract_id in _FORWARDING_CONTRACTS:
            validate_forwarding_observations(observations, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
            return
        if contract_id in _LIFECYCLE_CONTRACTS:
            validate_lifecycle_observations(observations, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
            return
        if contract_id in _RECOVERY_CONTRACTS:
            validate_recovery_observations(observations, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
            return
        if contract_id == "TSV2-C010":
            if all(key in observations for key in (
                "runIdentity",
                "profileScope",
                "ownedResourceIdentityVerified",
                "preparedTopologyIdentityVerified",
                "dockerDaemonIdentityVerified",
                "preDestroyOwnedInventoryExact",
                "postDestroyOwnedInventoryAbsent",
            )):
                if not isinstance(observations.get("runIdentity"), str) or not observations.get("runIdentity"):
                    raise RuntimeError("cleanup run identity observation is missing")
                if observations.get("profileScope") != _PROFILE_SCENARIO.get(profile_id):
                    raise RuntimeError("cleanup profile scope observation mismatch")
                for key in (
                    "ownedResourceIdentityVerified",
                    "preparedTopologyIdentityVerified",
                    "dockerDaemonIdentityVerified",
                    "preDestroyOwnedInventoryExact",
                    "postDestroyOwnedInventoryAbsent",
                ):
                    if observations.get(key) is not True:
                        raise RuntimeError(f"cleanup independent observation is not true: {key}")
                failures = observations.get("inventoryCommandFailures")
                if failures not in (None, []):
                    raise RuntimeError("cleanup inventory command failure observations are present")
                return
            scenario = observations.get("scenario")
            expected = _PROFILE_SCENARIO.get(profile_id)
            if expected is not None and scenario != expected:
                raise RuntimeError(f"cleanup scenario mismatch: expected {expected!r}, got {scenario!r}")
            if observations.get("executionStatus") in (None, ""):
                raise RuntimeError("cleanup execution status observation is missing")
            if observations.get("cleanupStatus") in (None, ""):
                raise RuntimeError("cleanup status observation is missing")
            if observations.get("finalAcceptance") in (None, ""):
                raise RuntimeError("cleanup final acceptance observation is missing")
            if evidence_phase == EVIDENCE_PHASE_EXECUTE:
                if observations.get("cleanupStatus") != "PENDING_INDEPENDENT_VERIFICATION":
                    raise RuntimeError("execution-phase cleanup contract must remain pending before independent cleanup")
                if observations.get("finalAcceptance") != "INCOMPLETE":
                    raise RuntimeError("execution-phase cleanup contract cannot finalize acceptance")
            return
        if contract_id == "TSV2-C011":
            execution_status = observations.get("executionStatus")
            cleanup_status = observations.get("cleanupStatus")
            final_acceptance = observations.get("finalAcceptance")
            if not isinstance(execution_status, str) or not execution_status:
                raise RuntimeError("acceptance execution status observation is missing")
            if not isinstance(cleanup_status, str) or not cleanup_status:
                raise RuntimeError("acceptance cleanup status observation is missing")
            if not isinstance(final_acceptance, str) or not final_acceptance:
                raise RuntimeError("acceptance final decision observation is missing")
            if final_acceptance == "PASS" and cleanup_status != "PASS_INDEPENDENTLY_VERIFIED":
                raise RuntimeError("acceptance PASS without independently verified cleanup")
            if evidence_phase == EVIDENCE_PHASE_EXECUTE and final_acceptance != "INCOMPLETE":
                raise RuntimeError("execution-phase acceptance evidence must remain incomplete before cleanup")


def execute_unified_suite(**kwargs: Any) -> Dict[str, Any]:
    return SuiteRunner().execute(**kwargs)


def validate_unified_evidence(**kwargs: Any) -> Dict[str, Any]:
    return SuiteRunner().validate_evidence(**kwargs)
