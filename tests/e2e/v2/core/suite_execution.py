#!/usr/bin/env python3
"""Shared standalone suite execution adapters for Standalone Single-VTEP and Standalone Multi-VTEP."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, Mapping, Sequence

from core.execution_events import EventStream
from core import suite_contracts  # type: ignore[no-redef]
from core.suite_cases import (  # type: ignore[no-redef]
    ExecutableCaseCallbacks,
    build_executable_case_handlers,
    validate_control_plane_observations,
    validate_forwarding_observations,
    validate_lifecycle_observations,
    lifecycle_artifact_names,
    recovery_artifact_names,
    validate_recovery_observations,
)
from core.suite_runner import EVIDENCE_SCHEMA, execute_unified_suite  # type: ignore[no-redef]


def _read_json(path: Path, label: str) -> Dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise RuntimeError(f"missing required {label}: {path.name}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"{label} must be a JSON object: {path.name}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


_HEX40_RE = re.compile(r"[0-9a-f]{40}\Z")
_SNAPSHOT_ID_RE = re.compile(r"[0-9a-f]{12,64}\Z")


def _collect_identity(evidence_dir: Path, name: str) -> Dict[str, Any]:
    path = evidence_dir / name
    if not path.is_file() or path.is_symlink():
        return {"status": "unavailable", "file": name}
    return {
        "status": "present",
        "file": name,
        "sha256": _sha256(path),
    }


def _read_optional_json_object(path: Path) -> Dict[str, Any] | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _source_identity(evidence_dir: Path, run_identity: str) -> Dict[str, Any]:
    manifest = _read_optional_json_object(evidence_dir / "artifacts-input.manifest.json")
    if manifest is None:
        return {
            "kind": "engineering-snapshot",
            "value": run_identity,
            "sourceCommit": None,
            "sourceArchiveSHA256": None,
        }

    source = manifest.get("source")
    if not isinstance(source, Mapping):
        return {
            "kind": "engineering-snapshot",
            "value": run_identity,
            "sourceCommit": None,
            "sourceArchiveSHA256": None,
        }

    commit = source.get("commit")
    archive_sha = source.get("archiveSHA256")
    if not isinstance(commit, str) or _HEX40_RE.fullmatch(commit) is None:
        commit = None
    if not isinstance(archive_sha, str) or re.fullmatch(r"[0-9a-f]{64}", archive_sha) is None:
        archive_sha = None

    source_kind = source.get("kind")
    if source_kind == "engineering-source-snapshot-v1":
        snapshot_identity = source.get("snapshotIdentity")
        base_commit = source.get("baseCommit")
        if (
            isinstance(snapshot_identity, str)
            and _SNAPSHOT_ID_RE.fullmatch(snapshot_identity) is not None
            and isinstance(base_commit, str)
            and _HEX40_RE.fullmatch(base_commit) is not None
        ):
            return {
                "kind": "engineering-snapshot",
                "value": snapshot_identity,
                "baseCommit": base_commit,
                "sourceCommit": commit,
                "sourceArchiveSHA256": archive_sha,
            }

    if commit is not None:
        return {
            "kind": "source-commit",
            "value": commit,
            "sourceCommit": commit,
            "sourceArchiveSHA256": archive_sha,
        }
    return {
        "kind": "engineering-snapshot",
        "value": run_identity,
        "sourceCommit": None,
        "sourceArchiveSHA256": archive_sha,
    }


def collect_expected_identity_snapshots(
    *,
    evidence_dir: Path,
    run_identity: str,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    source_snapshot = {
        "runIdentity": run_identity,
        "sourceIdentity": _source_identity(evidence_dir, run_identity),
        "artifactInputManifest": _collect_identity(evidence_dir, "artifacts-input.manifest.json"),
    }
    artifact_identity = {
        "verificationRecord": _collect_identity(evidence_dir, "artifacts-verification-record.json"),
    }
    return source_snapshot, artifact_identity


def _contract_artifact_identities(
    *,
    evidence_dir: Path,
    suite_evidence: Mapping[str, Any],
) -> Dict[str, Dict[str, Any]]:
    artifact_names = {
        "suite-evidence-v1.json",
        "artifacts-input.manifest.json",
        "artifacts-verification-record.json",
    }
    contracts = suite_evidence.get("contracts")
    if isinstance(contracts, list):
        for item in contracts:
            if not isinstance(item, Mapping):
                continue
            evidence_entries = item.get("evidence")
            if not isinstance(evidence_entries, list):
                continue
            for entry in evidence_entries:
                if isinstance(entry, str) and entry:
                    artifact_names.add(entry)
    # The mutable result envelope contains this index and is updated by cleanup.
    # Hash the independent evidence, never the envelope itself.
    artifact_names.difference_update({"standalone-single-vtep-result.json", "standalone-multi-vtep-result.json", "k8s-result.json"})
    return {
        name: _collect_identity(evidence_dir, name)
        for name in sorted(artifact_names)
    }


def _profile_result_file(profile_id: str) -> str:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return "standalone-single-vtep-result.json"
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        return "standalone-multi-vtep-result.json"
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        return "k8s-result.json"
    raise RuntimeError(f"unsupported profile: {profile_id}")


def _profile_scenario(profile_id: str) -> str:
    if profile_id == suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP:
        return "standalone-type2"
    if profile_id == suite_contracts.PROFILE_STANDALONE_MULTI_VTEP:
        return "standalone-multivtep-type2"
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        return "operator-cni-multivtep-type2"
    raise RuntimeError(f"unsupported profile: {profile_id}")


def _write_private_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(dict(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _build_evidence_reader_case_handlers(
    *,
    profile_id: str,
    evidence_dir: Path,
    execute: bool,
    run_identity: str,
) -> Mapping[str, Callable[[], Any]]:
    result_file = _profile_result_file(profile_id)

    def control_plane_case() -> Dict[str, Any]:
        baseline = _read_json(evidence_dir / "baseline-control-plane.json", "control-plane evidence")
        validate_control_plane_observations(baseline, execute=False)
        active_path = evidence_dir / "active-control-plane.json"
        active = None
        if active_path.is_file() and not active_path.is_symlink():
            active = _read_json(active_path, "active control-plane evidence")
            validate_control_plane_observations(active, execute=True)
        return {
            "observations": {
                "baseline": baseline,
                "active": active,
                "execute": execute,
            },
            "evidence": [
                "baseline-control-plane.json",
                *(["active-control-plane.json"] if active is not None else []),
            ],
        }

    def dataplane_case() -> Dict[str, Any]:
        baseline = _read_json(evidence_dir / "baseline-dataplane.json", "dataplane evidence")
        validate_forwarding_observations(baseline, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)

        evidence = ["baseline-dataplane.json"]
        if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
            from evidence.kubernetes_forwarding import phase_artifact_names
            evidence.extend(phase_artifact_names(baseline, label="baseline"))
        return {"observations": baseline, "evidence": evidence}

    def lifecycle_case() -> Dict[str, Any]:
        lifecycle = _read_json(evidence_dir / "lifecycle.json", "lifecycle evidence")
        validate_lifecycle_observations(lifecycle, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
        return {
            "observations": lifecycle,
            "evidence": lifecycle_artifact_names(lifecycle, profile_id=profile_id),
        }

    def recovery_case() -> Dict[str, Any]:
        restart = _read_json(evidence_dir / "restart.json", "restart evidence")
        validate_recovery_observations(restart, profile_id=profile_id, run_identity=run_identity, evidence_dir=evidence_dir)
        return {
            "observations": restart,
            "evidence": recovery_artifact_names(restart, profile_id=profile_id),
        }

    def cleanup_case() -> Dict[str, Any]:
        result = _read_json(evidence_dir / result_file, "execution result")
        if result.get("scenario") != _profile_scenario(profile_id):
            raise RuntimeError("execution result scenario does not match profile")
        return {
            "observations": {
                "scenario": result.get("scenario"),
                "executionStatus": result.get("executionStatus"),
                "cleanupStatus": result.get("cleanupStatus"),
                "finalAcceptance": result.get("finalAcceptance"),
            },
            "evidence": [result_file],
        }

    def acceptance_case() -> Dict[str, Any]:
        result = _read_json(evidence_dir / result_file, "execution result")
        return {
            "observations": {
                "executionStatus": result.get("executionStatus"),
                "cleanupStatus": result.get("cleanupStatus"),
                "finalAcceptance": result.get("finalAcceptance"),
            },
            "evidence": ["suite-evidence-v1.json", result_file],
        }

    handlers = {
        "case-control-plane-baseline": control_plane_case,
        "case-dataplane-forwarding": dataplane_case,
        "case-lifecycle": lifecycle_case,
        "case-recovery": recovery_case,
        "case-cleanup": cleanup_case,
        "case-acceptance": acceptance_case,
    }
    if profile_id == suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP:
        from evidence.kubernetes import read_case_artifact
        for case_id, contract_id in (("case-k8s-operator", "TSV2-C201"), ("case-k8s-cni", "TSV2-C202")):
            handlers[case_id] = lambda contract_id=contract_id: read_case_artifact(
                evidence_dir=evidence_dir, run_identity=run_identity, contract_id=contract_id)
    return handlers


def write_suite_execution_evidence(
    *,
    profile_id: str,
    evidence_dir: Path,
    execute: bool,
    run_identity: str,
) -> Dict[str, Any]:
    evidence_dir = Path(evidence_dir)
    case_handlers = _build_evidence_reader_case_handlers(
        profile_id=profile_id,
        evidence_dir=evidence_dir,
        execute=execute,
        run_identity=run_identity,
    )
    source_snapshot, artifact_identity = collect_expected_identity_snapshots(
        evidence_dir=evidence_dir,
        run_identity=run_identity,
    )
    suite_evidence = execute_unified_suite(
        profile_id=profile_id,
        execute=execute,
        run_identity=run_identity,
        source_snapshot=source_snapshot,
        artifact_identity=artifact_identity,
        case_handlers=case_handlers,
    )

    suite_path = evidence_dir / "suite-evidence-v1.json"
    _write_private_json(suite_path, suite_evidence)

    result_file = _profile_result_file(profile_id)
    result_path = evidence_dir / result_file
    result = _read_json(result_path, "execution result")
    artifact_identities = _contract_artifact_identities(
        evidence_dir=evidence_dir,
        suite_evidence=suite_evidence,
    )
    result["suiteEvidence"] = {
        "schema": EVIDENCE_SCHEMA,
        "path": suite_path.name,
        "runIdentity": run_identity,
        "generatedAt": suite_evidence.get("generatedAt"),
        "captureTimestamp": int(time.time()),
        "suiteEvidenceSHA256": _sha256(suite_path),
        "evidenceArtifacts": artifact_identities,
        "sourceSnapshot": source_snapshot,
        "artifactIdentity": artifact_identity,
    }
    _write_private_json(result_path, result)
    return suite_evidence


def finalize_profile_execution(
    *,
    profile_id: str,
    evidence_dir: Path,
    execute: bool,
    run_identity: str,
    execute_status: str,
) -> Dict[str, Any]:
    result_file = _profile_result_file(profile_id)
    result_payload = {
        "scenario": _profile_scenario(profile_id),
        "executionStatus": (
            "INCOMPLETE_EXECUTION_EVIDENCE" if execute else "BASELINE_READ_ONLY_OBSERVATIONS"
        ),
        "cleanupStatus": (
            "PENDING_INDEPENDENT_VERIFICATION" if execute else "NOT_RUN"
        ),
        "finalAcceptance": "INCOMPLETE",
    }
    _write_private_json(Path(evidence_dir) / result_file, result_payload)
    return result_payload


def execute_profile_workflow(
    *,
    profile_id: str,
    evidence_dir: Path,
    execute: bool,
    run_identity: str,
    preflight_containers: Sequence[str],
    assert_container_ready: Callable[[str], None],
    execute_status: str,
    case_callbacks: ExecutableCaseCallbacks,
    defer_kubernetes_finalization: bool = False,
) -> Dict[str, Any]:
    evidence_dir = Path(evidence_dir)
    events = EventStream(profile_id, "suite-workflow", run_identity)
    phase = "execute" if execute else "baseline"
    with events.span("PREFLIGHT", phase=phase, stage="container-readiness"):
        for container in preflight_containers:
            assert_container_ready(container)
    result_payload = finalize_profile_execution(
        profile_id=profile_id,
        evidence_dir=evidence_dir,
        execute=execute,
        run_identity=run_identity,
        execute_status=execute_status,
    )
    case_handlers = build_executable_case_handlers(
        profile_id=profile_id,
        execute=execute,
        callbacks=case_callbacks,
        run_identity=run_identity,
    )
    source_snapshot, artifact_identity = collect_expected_identity_snapshots(
        evidence_dir=evidence_dir,
        run_identity=run_identity,
    )
    suite_evidence = execute_unified_suite(
        profile_id=profile_id,
        execute=execute,
        run_identity=run_identity,
        source_snapshot=source_snapshot,
        artifact_identity=artifact_identity,
        case_handlers=case_handlers,
        **({"defer_kubernetes_finalization": True} if defer_kubernetes_finalization else {}),
    )
    suite_path = evidence_dir / "suite-evidence-v1.json"
    _write_private_json(suite_path, suite_evidence)

    result_path = evidence_dir / _profile_result_file(profile_id)
    result = _read_json(result_path, "execution result")
    artifact_identities = _contract_artifact_identities(
        evidence_dir=evidence_dir,
        suite_evidence=suite_evidence,
    )
    deferred = {"TSV2-C010", "TSV2-C011"} if defer_kubernetes_finalization else set()
    if execute and all(item.get("status") == "PASSED" or (item.get("id") in deferred and
                       item.get("status") == "NOT_EXECUTED") for item in suite_evidence["contracts"]):
        result["executionStatus"] = execute_status
    result["suiteEvidence"] = {
        "schema": EVIDENCE_SCHEMA,
        "path": suite_path.name,
        "runIdentity": run_identity,
        "generatedAt": suite_evidence.get("generatedAt"),
        "captureTimestamp": int(time.time()),
        "suiteEvidenceSHA256": _sha256(suite_path),
        "evidenceArtifacts": artifact_identities,
        "sourceSnapshot": source_snapshot,
        "artifactIdentity": artifact_identity,
    }
    _write_private_json(result_path, result)
    events.emit("V2.EVIDENCE.WRITTEN", phase=phase, status="RETURNED")

    if execute:
        failed = [
            contract["id"] for contract in suite_evidence.get("contracts", [])
            if isinstance(contract, dict) and contract.get("status") != "PASSED"
            and not (contract.get("id") in deferred and contract.get("status") == "NOT_EXECUTED")
        ]
        if failed:
            result["executionStatus"] = "INCOMPLETE_EXECUTION_EVIDENCE"
            _write_private_json(result_path, result)
            raise RuntimeError(
                "mandatory executable cases failed: " + ", ".join(sorted(set(failed)))
            )
    return result
