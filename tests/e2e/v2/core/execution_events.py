"""Bounded diagnostic events, deliberately outside acceptance evidence.

Only explicit identifiers and outcomes enter this stream, never command lines,
exceptions, environment, paths, observations or authorization contents.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import re
import sys
import time
import uuid

SCHEMA = "evpn-v2-execution-event-v1"
PREFIX = "V2_EVENT "
EVENT_KINDS = frozenset({"RUN", "PHASE", "PREFLIGHT", "STAGE", "CASE", "CLEANUP",
                         "ACCEPTANCE", "EXPORT", "REPLAY", "TRANSFER", "STEP"})
EVENT_IDS = frozenset(f"V2.{kind}.{edge}" for kind in EVENT_KINDS for edge in ("START", "END")) | {
    "V2.CASE.REUSE", "V2.CASE.NOT_RUN", "V2.EVIDENCE.WRITTEN", "V2.EVIDENCE.SEALED", "V2.SETUP.CHECKPOINT",
}
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_PROFILES = frozenset({"standalone-type2", "standalone-multivtep-type2", "operator-cni-multivtep-type2"})
_STATUSES = frozenset({"STARTED", "RETURNED", "EXIT_ZERO", "EXIT_NONZERO", "ERROR", "INTERRUPTED",
                       "PASSED", "FAILED", "NOT_EXECUTED", "PASS", "FAIL", "INCOMPLETE"})


def _token(value):
    return value if isinstance(value, str) and _TOKEN.fullmatch(value) else None


class EventStream:
    """One operation-local sequence; runIdentity may be unknown before trust checks."""

    def __init__(self, profile_id, component, run_identity=None):
        self.profile_id = profile_id if profile_id in _PROFILES else None
        self.component = _token(component)
        self.run_identity = _token(run_identity)
        self.operation_id = uuid.uuid4().hex
        self.sequence = 0

    def emit(self, event_id, *, phase, status, elapsed_ms=None, contract_id=None,
             case_id=None, stage=None, reason=None, returncode=None, reused_from=None, step_id=None):
        # Do not let a broken diagnostic sink change the execution/cleanup result.
        try:
            if event_id not in EVENT_IDS or status not in _STATUSES:
                return
            if event_id.startswith("V2.STEP."):
                from core.semantic_steps import STEP_LABELS
                if step_id not in STEP_LABELS:
                    return
            elif step_id is not None:
                return
            self.sequence += 1
            doc = {"schema": SCHEMA, "eventId": event_id,
                   "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                   "operationId": self.operation_id, "sequence": self.sequence,
                   "profileId": self.profile_id, "runIdentity": _token(self.run_identity),
                   "component": self.component, "phase": _token(phase), "status": status}
            for key, value in (("contractId", contract_id), ("caseId", case_id),
                               ("stage", stage), ("stepId", step_id), ("reason", reason), ("reusedFrom", reused_from)):
                if _token(value) is not None:
                    doc[key] = value
            if type(elapsed_ms) is int and elapsed_ms >= 0:
                doc["elapsedMs"] = elapsed_ms
            if type(returncode) is int:
                doc["returncode"] = returncode
            sys.stderr.write(PREFIX + json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
            sys.stderr.flush()
        except Exception:
            pass

    @contextmanager
    def span(self, kind, *, phase, **fields):
        started = time.monotonic_ns()
        result = {"status": "RETURNED"}
        self.emit(f"V2.{kind}.START", phase=phase, status="STARTED", **fields)
        try:
            yield result
        except BaseException as error:
            result["status"] = "INTERRUPTED" if isinstance(error, (KeyboardInterrupt, SystemExit)) else "ERROR"
            raise
        finally:
            self.emit(f"V2.{kind}.END", phase=phase, elapsed_ms=(time.monotonic_ns()-started)//1_000_000,
                      **fields, **result)


def exit_status(code):
    return {"status": "EXIT_ZERO" if code == 0 else "EXIT_NONZERO", "returncode": code}


def acceptance_status(verdict):
    status = verdict.get("finalAcceptance")
    return status if status in {"PASS", "FAIL", "INCOMPLETE"} else "INCOMPLETE"


if __name__ == "__main__":
    # Called only by the existing standalone setup checkpoint functions. Each
    # checkpoint is a point observation; no synthetic duration is reported.
    if len(sys.argv) == 4:
        profile, stage, run_identity = sys.argv[1:]
        EventStream(profile, "standalone-setup", run_identity).emit(
            "V2.SETUP.CHECKPOINT", phase="setup", stage=stage, status="STARTED")
