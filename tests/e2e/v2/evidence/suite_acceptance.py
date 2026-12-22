#!/usr/bin/env python3
"""Shared standalone cleanup-time evidence acceptance updater."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Dict, Mapping

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.execution_events import EventStream, acceptance_status
from core import suite_contracts  # type: ignore[no-redef]
from core.suite_execution import _profile_result_file, collect_expected_identity_snapshots  # type: ignore[no-redef]
from core.suite_runner import SuiteRunner  # type: ignore[no-redef]


def _read_json(path: Path) -> Dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"JSON object expected: {path}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _profile_scenario(profile_id: str) -> str:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return "standalone-type2"
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        return "standalone-multivtep-type2"
    raise RuntimeError(f"unknown profile: {profile_id}")


def _load_result_doc(path: Path) -> tuple[Dict[str, object], list[str]]:
    issues: list[str] = []
    if not path.exists():
        return {
            "scenario": "unknown",
            "executionStatus": "MISSING_OR_INVALID_EXECUTION_EVIDENCE",
            "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
            "finalAcceptance": "INCOMPLETE",
        }, [f"missing execution result: {path.name}"]
    if path.is_symlink() or not path.is_file():
        issues.append(f"invalid execution result file type: {path.name}")
        return {
            "scenario": "unknown",
            "executionStatus": "MISSING_OR_INVALID_EXECUTION_EVIDENCE",
            "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
            "finalAcceptance": "INCOMPLETE",
        }, issues
    try:
        payload = _read_json(path)
    except (OSError, json.JSONDecodeError, RuntimeError) as error:
        issues.append(f"invalid execution result JSON: {error}")
        return {
            "scenario": "unknown",
            "executionStatus": "MISSING_OR_INVALID_EXECUTION_EVIDENCE",
            "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
            "finalAcceptance": "INCOMPLETE",
        }, issues
    return payload, issues


def _profile_scope(profile_id: str) -> str:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return "standalone-type2"
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        return "standalone-multivtep-type2"
    raise RuntimeError(f"unknown profile: {profile_id}")


def _owned_receipt_name(profile_id: str) -> str:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return "standalone-single-vtep-ownership.json"
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        return "standalone-multi-vtep-ownership.json"
    raise RuntimeError(f"unknown profile: {profile_id}")


def _load_expected_run_identity(
    *,
    profile_id: str,
    evidence_dir: Path,
) -> tuple[str | None, list[str]]:
    issues: list[str] = []
    scope = _profile_scope(profile_id)
    reservation_run: str | None = None
    ownership_run: str | None = None

    reservation_path = evidence_dir / "attempt-reservation.json"
    if not reservation_path.exists():
        issues.append("missing attempt reservation receipt: attempt-reservation.json")
    elif reservation_path.is_symlink() or not reservation_path.is_file():
        issues.append("invalid attempt reservation receipt file type: attempt-reservation.json")
    else:
        try:
            reservation = _read_json(reservation_path)
        except (OSError, json.JSONDecodeError, RuntimeError) as error:
            issues.append(f"invalid attempt reservation receipt: {error}")
        else:
            run_id = reservation.get("runID")
            profile_scope = reservation.get("profile")
            if not isinstance(run_id, str) or not run_id:
                issues.append("attempt reservation run identity is missing")
            else:
                reservation_run = run_id
            if profile_scope != scope:
                issues.append(
                    "attempt reservation profile scope mismatch: "
                    f"expected {scope!r}, got {profile_scope!r}"
                )

    ownership_path = evidence_dir / _owned_receipt_name(profile_id)
    if not ownership_path.exists():
        issues.append(f"missing ownership receipt: {ownership_path.name}")
    elif ownership_path.is_symlink() or not ownership_path.is_file():
        issues.append(f"invalid ownership receipt file type: {ownership_path.name}")
    else:
        try:
            ownership = _read_json(ownership_path)
        except (OSError, json.JSONDecodeError, RuntimeError) as error:
            issues.append(f"invalid ownership receipt: {error}")
        else:
            run_id = ownership.get("runID")
            ownership_scope = ownership.get("scope")
            if not isinstance(run_id, str) or not run_id:
                issues.append("ownership receipt run identity is missing")
            else:
                ownership_run = run_id
            if ownership_scope != scope:
                issues.append(
                    "ownership scope mismatch: "
                    f"expected {scope!r}, got {ownership_scope!r}"
                )

    if reservation_run is not None and ownership_run is not None and reservation_run != ownership_run:
        issues.append("reservation and ownership run identities conflict")

    return reservation_run or ownership_run, issues


def _validate_persisted_artifacts(
    *,
    evidence_dir: Path,
    suite_path: Path,
    result_doc: Mapping[str, object],
) -> list[str]:
    issues: list[str] = []
    suite_metadata = result_doc.get("suiteEvidence")
    if not isinstance(suite_metadata, Mapping):
        issues.append("missing suiteEvidence metadata in execution result")
        return issues

    expected_path = suite_metadata.get("path")
    if expected_path != suite_path.name:
        issues.append(
            "suite evidence path metadata mismatch: "
            f"expected {suite_path.name!r}, got {expected_path!r}"
        )

    expected_suite_sha = suite_metadata.get("suiteEvidenceSHA256")
    if isinstance(expected_suite_sha, str):
        actual_suite_sha = _sha256(suite_path)
        if actual_suite_sha != expected_suite_sha:
            issues.append("suite evidence checksum mismatch")
    else:
        issues.append("suite evidence checksum metadata is missing")

    evidence_artifacts = suite_metadata.get("evidenceArtifacts")
    if not isinstance(evidence_artifacts, Mapping):
        issues.append("suite evidence artifact identity metadata is missing")
        return issues

    for artifact_name, expected in evidence_artifacts.items():
        if (not isinstance(artifact_name, str) or not artifact_name
                or Path(artifact_name).name != artifact_name or artifact_name in {".", ".."}):
            issues.append("invalid artifact identity entry key")
            continue
        if not isinstance(expected, Mapping):
            issues.append(f"invalid artifact identity metadata for {artifact_name}")
            continue
        status = expected.get("status")
        expected_sha = expected.get("sha256")
        artifact_path = evidence_dir / artifact_name
        if status == "present":
            if not artifact_path.exists():
                issues.append(f"missing persisted evidence artifact: {artifact_name}")
                continue
            if artifact_path.is_symlink() or not artifact_path.is_file():
                issues.append(f"invalid persisted evidence artifact type: {artifact_name}")
                continue
            if not isinstance(expected_sha, str) or len(expected_sha) != 64:
                issues.append(f"invalid persisted evidence checksum metadata: {artifact_name}")
                continue
            actual_sha = _sha256(artifact_path)
            if actual_sha != expected_sha:
                issues.append(f"persisted evidence artifact checksum mismatch: {artifact_name}")
        elif status == "unavailable":
            if artifact_path.exists():
                issues.append(f"unexpected persisted artifact presence conflict: {artifact_name}")
        else:
            issues.append(f"invalid persisted artifact status metadata: {artifact_name}")

    return issues


def _load_cleanup_observations(
    *,
    profile_id: str,
    evidence_dir: Path,
    expected_run_identity: str | None,
    cleanup_status: str,
) -> tuple[Dict[str, object] | None, list[str]]:
    issues: list[str] = []
    cleanup_path = evidence_dir / "cleanup-observations-v1.json"
    if cleanup_status != "PASS_INDEPENDENTLY_VERIFIED":
        return None, issues
    if not cleanup_path.exists():
        return None, ["missing cleanup observations: cleanup-observations-v1.json"]
    if cleanup_path.is_symlink() or not cleanup_path.is_file():
        return None, ["invalid cleanup observations file type: cleanup-observations-v1.json"]
    try:
        payload = _read_json(cleanup_path)
    except (OSError, json.JSONDecodeError, RuntimeError) as error:
        return None, [f"invalid cleanup observations: {error}"]

    run_identity = payload.get("runIdentity")
    if expected_run_identity is not None and run_identity != expected_run_identity:
        issues.append("cleanup observation run identity mismatch")
    if payload.get("profileScope") != _profile_scope(profile_id):
        issues.append("cleanup observation profile scope mismatch")
    for key in (
        "ownedResourceIdentityVerified",
        "preparedTopologyIdentityVerified",
        "dockerDaemonIdentityVerified",
        "preDestroyOwnedInventoryExact",
        "postDestroyOwnedInventoryAbsent",
    ):
        if payload.get(key) is not True:
            issues.append(f"cleanup observation is not true: {key}")
    failures = payload.get("inventoryCommandFailures")
    if failures not in (None, []):
        issues.append("cleanup observation reports inventory command failures")
    return payload, issues


def _expected_execution_phase(result_doc: Mapping[str, object]) -> str | None:
    execute_status = result_doc.get("executionStatus")
    if execute_status == "BASELINE_READ_ONLY_OBSERVATIONS":
        return "READ_ONLY"
    if isinstance(execute_status, str) and execute_status:
        return "EXECUTE"
    return None


def update_cleanup_acceptance(
    *,
    profile_id: str,
    evidence_dir: Path,
    cleanup_status: str,
) -> Dict[str, object]:
    evidence_dir = Path(evidence_dir)
    result_path = evidence_dir / _profile_result_file(profile_id)
    suite_path = evidence_dir / "suite-evidence-v1.json"
    result_doc, doc_issues = _load_result_doc(result_path)
    result_doc["scenario"] = _profile_scenario(profile_id)
    result_doc.setdefault("executionStatus", "MISSING_OR_INVALID_EXECUTION_EVIDENCE")
    result_doc.setdefault("finalAcceptance", "INCOMPLETE")
    expected_run_identity, identity_issues = _load_expected_run_identity(
        profile_id=profile_id,
        evidence_dir=evidence_dir,
    )
    doc_issues.extend(identity_issues)

    runner = SuiteRunner()
    suite_issues: list[str] = []
    suite_evidence: Dict[str, object] | None = None
    if not suite_path.exists():
        suite_issues.append(f"missing suite evidence: {suite_path.name}")
    elif suite_path.is_symlink():
        suite_issues.append(f"invalid suite evidence file type (symlink): {suite_path.name}")
    elif not suite_path.is_file():
        suite_issues.append(f"invalid suite evidence file type: {suite_path.name}")
    else:
        try:
            suite_evidence = _read_json(suite_path)
        except (OSError, json.JSONDecodeError, RuntimeError) as error:
            suite_issues.append(f"invalid suite evidence: {error}")

    if suite_evidence is not None:
        suite_issues.extend(
            _validate_persisted_artifacts(
                evidence_dir=evidence_dir,
                suite_path=suite_path,
                result_doc=result_doc,
            )
        )
        # A passed contract must refer to persisted, hashed evidence, not merely
        # a filename or an index entry marked unavailable. The mutable result
        # envelope is validated separately and must never hash itself.
        metadata = result_doc.get("suiteEvidence")
        index = metadata.get("evidenceArtifacts", {}) if isinstance(metadata, Mapping) else {}
        contracts = suite_evidence.get("contracts")
        for contract in contracts if isinstance(contracts, list) else []:
            if not isinstance(contract, Mapping) or contract.get("status") != "PASSED":
                continue
            names = contract.get("evidence")
            for name in names if isinstance(names, list) else []:
                if not isinstance(name, str) or name == result_path.name:
                    continue
                entry = index.get(name) if isinstance(index, Mapping) else None
                if not isinstance(entry, Mapping) or entry.get("status") != "present":
                    suite_issues.append(f"passed contract evidence is not persisted and indexed: {name}")
        cleanup_observations, cleanup_observation_issues = _load_cleanup_observations(
            profile_id=profile_id,
            evidence_dir=evidence_dir,
            expected_run_identity=expected_run_identity,
            cleanup_status=cleanup_status,
        )
        suite_issues.extend(cleanup_observation_issues)
        expected_snapshot_run = expected_run_identity or "missing-run-identity"
        expected_source_snapshot, expected_artifact_identity = collect_expected_identity_snapshots(
            evidence_dir=evidence_dir,
            run_identity=expected_snapshot_run,
        )
        verdict = runner.validate_evidence(
            profile_id=profile_id,
            evidence=suite_evidence,
            cleanup_status=cleanup_status,
            expected_run_identity=expected_run_identity,
            expected_execution_phase=_expected_execution_phase(result_doc),
            expected_source_snapshot=expected_source_snapshot,
            expected_artifact_identity=expected_artifact_identity,
            independent_cleanup_observation=cleanup_observations,
            evidence_dir=evidence_dir,
        )
        if doc_issues or suite_issues:
            verdict = {
                **verdict,
                "issues": [*verdict["issues"], *doc_issues, *suite_issues],
            }
            if verdict["executionEvidenceStatus"] == "VALID_COMPLETE":
                verdict = {
                    **verdict,
                    "executionEvidenceStatus": "INVALID_EVIDENCE",
                    "finalAcceptance": (
                        "FAIL" if cleanup_status in {"FAILED", "CLEANUP_FAILED"} else "INCOMPLETE"
                    ),
                }
    else:
        mandatory_ids = [contract.id for contract in runner.resolve(profile_id) if contract.mandatory]
        execution_evidence_status = "MISSING_EVIDENCE" if any("missing suite evidence" in issue for issue in suite_issues) else "INVALID_EVIDENCE"
        final_acceptance = "FAIL" if cleanup_status in {"FAILED", "CLEANUP_FAILED"} else "INCOMPLETE"
        verdict = {
            "executionEvidenceStatus": execution_evidence_status,
            "cleanupStatus": cleanup_status,
            "finalAcceptance": final_acceptance,
            "mandatoryContracts": mandatory_ids,
            "issues": [*doc_issues, *suite_issues],
        }

    result_doc["cleanupEvidence"] = {
        "executionEvidenceStatus": verdict["executionEvidenceStatus"],
        "mandatoryContracts": verdict["mandatoryContracts"],
        "issues": verdict["issues"],
    }
    result_doc["cleanupStatus"] = verdict["cleanupStatus"]
    result_doc["finalAcceptance"] = verdict["finalAcceptance"]

    tmp = result_path.with_suffix(result_path.suffix + ".tmp")
    tmp.write_text(json.dumps(result_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, result_path)
    return verdict


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--cleanup-status", default="PASS_INDEPENDENTLY_VERIFIED")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    events = EventStream(args.profile, "standalone-acceptance")
    with events.span("ACCEPTANCE", phase="cleanup") as event:
        verdict = update_cleanup_acceptance(
            profile_id=args.profile,
            evidence_dir=args.evidence_dir,
            cleanup_status=args.cleanup_status,
        )
        event["status"] = acceptance_status(verdict)
    print(json.dumps(verdict, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
