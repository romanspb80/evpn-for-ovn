#!/usr/bin/env python3
"""Read-only, human-readable view of V2_EVENT lines in existing console logs."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
from itertools import chain
from datetime import datetime
import json
import sys

from core.execution_events import EVENT_IDS, PREFIX, SCHEMA, _STATUSES, _token
from core.semantic_steps import STEP_LABELS

PROFILE_NAMES = {
    "standalone-type2": "Standalone Single-VTEP",
    "standalone-multivtep-type2": "Standalone Multi-VTEP",
    "operator-cni-multivtep-type2": "Kubernetes Multi-VTEP",
}
ERROR_STATUSES = {"ERROR", "INTERRUPTED", "FAILED", "FAIL", "EXIT_NONZERO"}
SUCCESS_STATUSES = {"PASSED", "PASS", "EXIT_ZERO"}
MAX_EVENT_LENGTH = 16384


def format_event(record, *, color=False):
    """Render only bounded allowlisted fields; never echo arbitrary raw JSON."""
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise ValueError("invalid event schema")
    event = _token(record.get("eventId"))
    status = _token(record.get("status"))
    if event not in EVENT_IDS or status not in _STATUSES:
        raise ValueError("unknown event or status")
    step = _token(record.get("stepId"))
    if event.startswith("V2.STEP.") and step not in STEP_LABELS:
        raise ValueError("unknown semantic step")
    if not event.startswith("V2.STEP.") and "stepId" in record:
        raise ValueError("stepId outside STEP event")
    timestamp = record.get("timestamp")
    if not isinstance(timestamp, str) or len(timestamp) > 40 or not timestamp.endswith("Z"):
        raise ValueError("invalid timestamp")
    parsed = datetime.fromisoformat(timestamp[:-1] + "+00:00")
    timestamp = parsed.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    profile = PROFILE_NAMES.get(_token(record.get("profileId")), "profile unknown")
    operation = _token(record.get("operationId"))
    sequence = record.get("sequence")
    if operation is None or type(sequence) is not int or sequence < 1:
        raise ValueError("invalid operation identity")
    identity = f"{operation}#{sequence}"
    details = []
    for key in ("runIdentity", "component", "phase", "contractId", "caseId", "stage", "reason", "reusedFrom"):
        if (value := _token(record.get(key))) is not None:
            details.append(f"{key}={value}")
    for key in ("elapsedMs", "returncode"):
        if type(record.get(key)) is int:
            details.append(f"{key}={record[key]}")
    label = event + (" " + step if step else "")
    if color:
        label = f"\x1b[1;36m{label}\x1b[0m"
        code = 31 if status in ERROR_STATUSES else 32 if status in SUCCESS_STATUSES else 33
        status = f"\x1b[1;{code}m{status}\x1b[0m"
    description = f" — {STEP_LABELS[step]}" if step else ""
    return f"{timestamp} | {profile} | {label} | {status}{description} | {identity} {' '.join(details)}".rstrip()


def render_lines(lines, output, errors, *, color=False, summary=False):
    count = malformed = 0
    counts = Counter()
    durations = {}
    for line in lines:
        if not line.startswith(PREFIX):
            continue
        try:
            if len(line) > MAX_EVENT_LENGTH:
                raise ValueError("event too long")
            record = json.loads(line[len(PREFIX):])
            message = format_event(record, color=color)
        except (ValueError, TypeError, RecursionError, OverflowError):
            malformed += 1
            continue
        print(message, file=output, flush=True)
        count += 1
        if summary:
            status = record["status"]
            counts[status] += 1
            elapsed = record.get("elapsedMs")
            if record["eventId"].endswith(".END") and type(elapsed) is int and elapsed >= 0:
                key = (PROFILE_NAMES.get(_token(record.get("profileId")), "profile unknown"),
                       _token(record.get("runIdentity")) or "run unknown",
                       _token(record.get("component")) or "component unknown",
                       record["eventId"], _token(record.get("stepId")) or _token(record.get("stage")) or "-",
                       _token(record.get("phase")) or "-")
                n, low, high = durations.get(key, (0, elapsed, elapsed))
                durations[key] = (n+1, min(low, elapsed), max(high, elapsed))
    if summary:
        print("\nDiagnostic statistics (records, not verdicts; nested spans overlap)", file=output)
        print(f"Rendered: {count}; malformed: {malformed}", file=output)
        for status, n in sorted(counts.items()):
            print(f"{status}: {n}", file=output)
        for key, (n, low, high) in sorted(durations.items()):
            print(" | ".join(key)+f" | measured ends={n}, min={low} ms, max={high} ms", file=output)
    if malformed or not count:
        print(f"Diagnostic viewer: {count} rendered, {malformed} malformed; no acceptance verdict inferred.",
              file=errors)
    return 2 if malformed or not count else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", help="Raw logs in supplied order, or - for stdin")
    parser.add_argument("--summary", action="store_true", help="Append diagnostic counts and per-boundary measured ranges")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    args = parser.parse_args(argv)
    color = args.color == "always" or (args.color == "auto" and sys.stdout.isatty())
    try:
        if "-" in args.logs and len(args.logs) != 1:
            parser.error("stdin must be the only input")
        with ExitStack() as stack:
            sources = [sys.stdin if name == "-" else stack.enter_context(
                open(name, encoding="utf-8", errors="replace")) for name in args.logs]
            return render_lines(chain.from_iterable(sources), sys.stdout, sys.stderr,
                                color=color, summary=args.summary)
    except BrokenPipeError:
        return 2
    except OSError as error:
        print(f"Cannot read console log (errno={error.errno})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
