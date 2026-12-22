#!/usr/bin/env python3
"""Historical and active authorization state reporting for standalone execution receipts."""

from __future__ import annotations

import argparse
import datetime
import json
import re
from pathlib import Path
import sys

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.context import ContextError, boot_id, docker_daemon_id, host_id, load_authorization


_RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}\Z")
_HEX_RE = re.compile(r"[0-9a-f]{64}\Z")
_DAEMON_RE = re.compile(r"[A-Za-z0-9_-]{8,128}\Z")


def _presence(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _historical_validate(
    payload: dict,
    *,
    scope: str,
    expected_run_id: str | None,
    location: str,
) -> dict:
    errors = []
    required = {
        "runID",
        "scope",
        "oneUseIdentity",
        "hostIdentity",
        "bootIdentity",
        "dockerDaemonIdentity",
        "expiresAt",
    }
    missing = sorted(required - set(payload))
    if missing:
        errors.append(f"{location}: missing field(s): {', '.join(missing)}")
    run_id = payload.get("runID")
    if not isinstance(run_id, str) or not _RUN_ID_RE.fullmatch(run_id):
        errors.append(f"{location}: invalid runID")
    if expected_run_id is not None and run_id != expected_run_id:
        errors.append(f"{location}: runID mismatch: expected {expected_run_id!r}, got {run_id!r}")
    one_use = payload.get("oneUseIdentity")
    if not isinstance(one_use, str) or len(one_use) < 32:
        errors.append(f"{location}: invalid oneUseIdentity")
    if payload.get("scope") != scope:
        errors.append(f"{location}: scope mismatch: expected {scope!r}, got {payload.get('scope')!r}")
    if not isinstance(payload.get("hostIdentity"), str) or not _HEX_RE.fullmatch(payload["hostIdentity"]):
        errors.append(f"{location}: invalid recorded hostIdentity")
    if not isinstance(payload.get("bootIdentity"), str) or not payload["bootIdentity"]:
        errors.append(f"{location}: invalid recorded bootIdentity")
    if not isinstance(payload.get("dockerDaemonIdentity"), str) or not _DAEMON_RE.fullmatch(payload["dockerDaemonIdentity"]):
        errors.append(f"{location}: invalid recorded dockerDaemonIdentity")
    try:
        datetime.datetime.fromisoformat(str(payload.get("expiresAt", "")).replace("Z", "+00:00"))
    except ValueError:
        errors.append(f"{location}: invalid expiresAt")
    return {
        "ok": not errors,
        "errors": errors,
        "recordedIdentity": {
            "hostIdentity": payload.get("hostIdentity"),
            "bootIdentity": payload.get("bootIdentity"),
            "dockerDaemonIdentity": payload.get("dockerDaemonIdentity"),
        },
        "runID": payload.get("runID"),
        "scope": payload.get("scope"),
        "oneUseIdentity": payload.get("oneUseIdentity"),
        "expiresAt": payload.get("expiresAt"),
    }


def _read_payload(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ContextError(f"{path}: authorization payload must be a JSON object")
    return raw


def inspect_authorization_state(
    original: Path,
    consumed: Path,
    *,
    scope: str,
    expected_run_id: str | None = None,
) -> dict:
    original_present = _presence(original)
    consumed_present = _presence(consumed)
    if original_present and consumed_present:
        state = "both-present"
    elif original_present:
        state = "original-only"
    elif consumed_present:
        state = "consumed-only"
    else:
        state = "both-absent"

    report = {
        "schema": "standalone-authorization-state-v1",
        "scopeExpected": scope,
        "expectedRunID": expected_run_id,
        "state": state,
        "currentRuntimeIdentity": {
            "hostIdentity": None,
            "bootIdentity": None,
            "dockerDaemonIdentity": None,
            "errors": [],
        },
        "original": {"path": str(original), "present": original_present},
        "consumed": {"path": str(consumed), "present": consumed_present},
        "errors": [],
    }
    if state == "both-present":
        report["errors"].append("authorization state is ambiguous: both original and consumed files are present")

    try:
        report["currentRuntimeIdentity"]["hostIdentity"] = host_id()
    except ContextError as error:
        report["currentRuntimeIdentity"]["errors"].append(str(error))
    try:
        report["currentRuntimeIdentity"]["bootIdentity"] = boot_id()
    except ContextError as error:
        report["currentRuntimeIdentity"]["errors"].append(str(error))
    try:
        report["currentRuntimeIdentity"]["dockerDaemonIdentity"] = docker_daemon_id()
    except ContextError as error:
        report["currentRuntimeIdentity"]["errors"].append(str(error))

    for label, path, consumed_flag in (
        ("original", original, False),
        ("consumed", consumed, True),
    ):
        if not report[label]["present"]:
            continue
        try:
            payload = _read_payload(path)
        except (OSError, json.JSONDecodeError, ContextError) as error:
            report[label]["historicalValidation"] = {"ok": False, "errors": [str(error)]}
            report["errors"].append(str(error))
            continue
        report[label]["historicalValidation"] = _historical_validate(
            payload,
            scope=scope,
            expected_run_id=expected_run_id,
            location=label,
        )
        if not report[label]["historicalValidation"]["ok"]:
            report["errors"].extend(report[label]["historicalValidation"]["errors"])
        if label == "original":
            try:
                # Active authorization validation remains strict and expiry-sensitive.
                active = load_authorization(path, consumed=consumed_flag)
                report[label]["activeValidation"] = {"ok": True, "runID": active["runID"]}
            except ContextError as error:
                report[label]["activeValidation"] = {"ok": False, "error": str(error)}
                report["errors"].append(f"original active validation failed: {error}")
        else:
            report[label]["activeValidation"] = {
                "ok": False,
                "notApplicable": "consumed historical receipts are inspect-only and never authorize execution",
            }

    report["ok"] = not report["errors"]
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorization", required=True, type=Path)
    parser.add_argument("--consumed", required=True, type=Path)
    parser.add_argument("--scope", default="standalone-type2")
    parser.add_argument("--expected-run-id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report = inspect_authorization_state(
        args.authorization,
        args.consumed,
        scope=args.scope,
        expected_run_id=args.expected_run_id,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
