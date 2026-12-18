#!/usr/bin/env python3
"""Bounded process identity observation for Standalone Single-VTEP startup checks."""

from __future__ import annotations

import argparse
import inspect
import json
import re
import subprocess
import time
from typing import Callable, Dict, List, Sequence


_PID_RE = re.compile(r"[1-9][0-9]*")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class ObservationError(RuntimeError):
    """Raised when process identity observation fails."""


def _result_record(
    command: Sequence[str],
    result: subprocess.CompletedProcess[str],
    *,
    timed_out: bool = False,
    elapsed_seconds: float | None = None,
    timeout_seconds: float | None = None,
) -> dict:
    record = {
        "command": list(command),
        "returncode": int(result.returncode),
        "stdout": result.stdout,
        "stderr": result.stderr,
        "timedOut": timed_out,
    }
    if elapsed_seconds is not None:
        record["elapsedSeconds"] = elapsed_seconds
    if timeout_seconds is not None:
        record["timeoutSeconds"] = timeout_seconds
    return record


def _default_runner(command: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, capture_output=True, check=False, timeout=timeout)


def _runner_accepts_timeout(
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> bool:
    try:
        signature = inspect.signature(runner)
    except (TypeError, ValueError):
        return False
    return len(signature.parameters) >= 2


def _run(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    command: Sequence[str],
    command_log: List[dict],
    *,
    timeout_seconds: float,
    runner_accepts_timeout: bool,
) -> subprocess.CompletedProcess[str]:
    started = time.monotonic()
    try:
        if runner_accepts_timeout:
            result = runner(command, timeout_seconds)
        else:
            result = runner(command)
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout if isinstance(error.stdout, str) else (error.stdout or "")
        stderr = error.stderr if isinstance(error.stderr, str) else (error.stderr or "")
        timed_out = subprocess.CompletedProcess(command, 124, stdout, stderr)
        command_log.append(
            _result_record(
                command,
                timed_out,
                timed_out=True,
                elapsed_seconds=time.monotonic() - started,
                timeout_seconds=timeout_seconds,
            )
        )
        raise ObservationError(
            json.dumps(
                {
                    "classification": "COMMAND_TIMEOUT",
                    "message": f"command timed out after {timeout_seconds:.3f}s",
                    "command": list(command),
                    "stderr": stderr,
                    "stdout": stdout,
                    "commands": command_log,
                }
            )
        ) from error
    command_log.append(
        _result_record(
            command,
            result,
            timed_out=False,
            elapsed_seconds=time.monotonic() - started,
            timeout_seconds=timeout_seconds,
        )
    )
    return result


def _proc_start_and_state(stat_text: str, pid: str) -> tuple[str, str]:
    line = stat_text.strip()
    prefix, sep, suffix = line.rpartition(") ")
    if not sep or not prefix.startswith(f"{pid} ("):
        raise ObservationError(f"malformed /proc/{pid}/stat")
    fields = suffix.split()
    if len(fields) < 20:
        raise ObservationError(f"incomplete /proc/{pid}/stat")
    return fields[19], fields[0]


def _classify_absent_or_inaccessible(stderr: str) -> str:
    lowered = stderr.lower()
    if "no such file or directory" in lowered:
        return "PROCESS_EXITED"
    if "permission denied" in lowered:
        return "PROCESS_INACCESSIBLE"
    return "COMMAND_FAILURE"


def _with_exit_status_availability(payload: dict) -> dict:
    if payload.get("classification") == "PROCESS_EXITED":
        payload["childExitStatusAvailable"] = False
        payload["childExitStatus"] = None
    return payload


def _parse_launch_identity(payload: str, *, label: str, command_log: List[dict]) -> tuple[int, str]:
    try:
        doc = json.loads(payload)
    except json.JSONDecodeError as error:
        raise ObservationError(
            json.dumps(
                {
                    "classification": "COMMAND_FAILURE",
                    "label": label,
                    "message": f"launch identity is not valid JSON: {error}",
                    "commands": command_log,
                }
            )
        ) from error
    if not isinstance(doc, dict):
        raise ObservationError(
            json.dumps(
                {
                    "classification": "COMMAND_FAILURE",
                    "label": label,
                    "message": "launch identity must be a JSON object",
                    "commands": command_log,
                }
            )
        )
    pid = doc.get("pid")
    start = doc.get("pidStartTime")
    if not isinstance(pid, int) or pid <= 0 or not isinstance(start, str) or not start.isdigit():
        raise ObservationError(
            json.dumps(
                {
                    "classification": "COMMAND_FAILURE",
                    "label": label,
                    "message": "launch identity must contain pid and pidStartTime",
                    "commands": command_log,
                }
            )
        )
    return pid, start


def observe_process_identity(
    *,
    container: str,
    pid_file: str,
    expected_executable: str,
    expected_sha256: str,
    label: str,
    launch_identity_file: str | None = None,
    retries: int = 5,
    retry_sleep_seconds: float = 0.1,
    command_timeout_seconds: float = 5.0,
    deadline_seconds: float = 30.0,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> Dict[str, object]:
    command_log: List[dict] = []
    run = runner or _default_runner
    accepts_timeout = _runner_accepts_timeout(run)
    started_at = time.monotonic()

    def command_timeout() -> float:
        elapsed = time.monotonic() - started_at
        remaining = deadline_seconds - elapsed
        if remaining <= 0:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "DEADLINE_EXCEEDED",
                        "label": label,
                        "message": f"observation exceeded overall deadline ({deadline_seconds:.3f}s)",
                        "commands": command_log,
                    }
                )
            )
        return min(command_timeout_seconds, remaining)

    def docker(*args: str) -> subprocess.CompletedProcess[str]:
        return _run(
            run,
            ["docker", "exec", container, *args],
            command_log,
            timeout_seconds=command_timeout(),
            runner_accepts_timeout=accepts_timeout,
        )

    pid_read = docker("cat", pid_file)
    if pid_read.returncode != 0:
        raise ObservationError(
            json.dumps(
                {
                    "classification": "PID_FILE_UNREADABLE",
                    "label": label,
                    "message": f"unable to read PID file: {pid_file}",
                    "commands": command_log,
                }
            )
        )
    pid_tokens = pid_read.stdout.strip().split()
    if not pid_tokens or not _PID_RE.fullmatch(pid_tokens[0]):
        raise ObservationError(
            json.dumps(
                {
                    "classification": "INVALID_PID",
                    "label": label,
                    "message": f"PID file does not contain a valid PID: {pid_read.stdout.strip()!r}",
                    "commands": command_log,
                }
            )
        )
    pid = pid_tokens[0]
    launch_hint_start = pid_tokens[1] if len(pid_tokens) >= 2 and pid_tokens[1].isdigit() else None

    launch_expected_pid = None
    launch_expected_start = None
    if launch_identity_file:
        launch_identity = docker("cat", launch_identity_file)
        if launch_identity.returncode != 0:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PID_FILE_UNREADABLE",
                        "label": label,
                        "message": f"unable to read launch identity file: {launch_identity_file}",
                        "commands": command_log,
                    }
                )
            )
        launch_expected_pid, launch_expected_start = _parse_launch_identity(
            launch_identity.stdout,
            label=label,
            command_log=command_log,
        )
        if str(launch_expected_pid) != pid:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PID_REUSED",
                        "label": label,
                        "message": (
                            f"launch identity PID mismatch for {label}: "
                            f"pid-file={pid} launch={launch_expected_pid}"
                        ),
                        "commands": command_log,
                    }
                )
            )

    last_transient_error = None
    for attempt in range(1, max(retries, 1) + 1):
        stat_before = docker("cat", f"/proc/{pid}/stat")
        if stat_before.returncode != 0:
            classification = _classify_absent_or_inaccessible(stat_before.stderr)
            raise ObservationError(
                json.dumps(
                    _with_exit_status_availability(
                        {
                            "classification": classification,
                            "label": label,
                            "message": f"unable to read /proc/{pid}/stat",
                            "commands": command_log,
                        }
                    )
                )
            )

        try:
            start_before, proc_state = _proc_start_and_state(stat_before.stdout, pid)
        except ObservationError as error:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "COMMAND_FAILURE",
                        "label": label,
                        "message": str(error),
                        "commands": command_log,
                    }
                )
            ) from error

        expected_start = launch_expected_start or launch_hint_start
        if expected_start is not None and start_before != expected_start:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PID_REUSED",
                        "label": label,
                        "message": (
                            f"launch identity start time mismatch for PID {pid}: "
                            f"observed={start_before} expected={expected_start}"
                        ),
                        "commands": command_log,
                    }
                )
            )
        if proc_state == "Z":
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PROCESS_ZOMBIE",
                        "label": label,
                        "message": f"process {pid} is a zombie",
                        "commands": command_log,
                    }
                )
            )
        if proc_state in {"X", "x"}:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PROCESS_DEAD",
                        "label": label,
                        "message": f"process {pid} is in dead state",
                        "commands": command_log,
                    }
                )
            )

        exe_result = docker("readlink", f"/proc/{pid}/exe")
        if exe_result.returncode != 0:
            lowered = exe_result.stderr.lower()
            if "no such file or directory" in lowered and attempt < retries:
                last_transient_error = exe_result.stderr.strip() or "missing /proc/<pid>/exe"
                time.sleep(retry_sleep_seconds)
                continue
            classification = _classify_absent_or_inaccessible(exe_result.stderr)
            raise ObservationError(
                json.dumps(
                    _with_exit_status_availability(
                        {
                            "classification": classification,
                            "label": label,
                            "message": f"unable to read /proc/{pid}/exe",
                            "commands": command_log,
                        }
                    )
                )
            )
        observed_exe = exe_result.stdout.strip()
        if not observed_exe:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "COMMAND_FAILURE",
                        "label": label,
                        "message": f"empty /proc/{pid}/exe observation",
                        "commands": command_log,
                    }
                )
            )
        if observed_exe != expected_executable:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "UNEXPECTED_EXECUTABLE",
                        "label": label,
                        "message": (
                            f"unexpected executable for PID {pid}: "
                            f"observed={observed_exe} expected={expected_executable}"
                        ),
                        "commands": command_log,
                    }
                )
            )

        hash_result = docker("sha256sum", f"/proc/{pid}/exe")
        if hash_result.returncode != 0:
            classification = _classify_absent_or_inaccessible(hash_result.stderr)
            raise ObservationError(
                json.dumps(
                    _with_exit_status_availability(
                        {
                            "classification": classification,
                            "label": label,
                            "message": f"unable to compute executable digest for PID {pid}",
                            "commands": command_log,
                        }
                    )
                )
            )
        hash_tokens = hash_result.stdout.split()
        if not hash_tokens or not _SHA256_RE.fullmatch(hash_tokens[0]):
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "COMMAND_FAILURE",
                        "label": label,
                        "message": f"invalid sha256sum output for PID {pid}: {hash_result.stdout!r}",
                        "commands": command_log,
                    }
                )
            )
        observed_sha = hash_tokens[0].strip()
        if observed_sha != expected_sha256:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "HASH_MISMATCH",
                        "label": label,
                        "message": (
                            f"unexpected executable hash for PID {pid}: "
                            f"observed={observed_sha} expected={expected_sha256}"
                        ),
                        "commands": command_log,
                    }
                )
            )

        stat_after = docker("cat", f"/proc/{pid}/stat")
        if stat_after.returncode != 0:
            classification = _classify_absent_or_inaccessible(stat_after.stderr)
            raise ObservationError(
                json.dumps(
                    _with_exit_status_availability(
                        {
                            "classification": classification,
                            "label": label,
                            "message": f"unable to re-read /proc/{pid}/stat",
                            "commands": command_log,
                        }
                    )
                )
            )
        try:
            start_after, proc_state_after = _proc_start_and_state(stat_after.stdout, pid)
        except ObservationError as error:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "COMMAND_FAILURE",
                        "label": label,
                        "message": str(error),
                        "commands": command_log,
                    }
                )
            ) from error
        if proc_state_after == "Z":
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PROCESS_ZOMBIE",
                        "label": label,
                        "message": f"process {pid} became a zombie",
                        "commands": command_log,
                    }
                )
            )
        if proc_state_after in {"X", "x"}:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PROCESS_DEAD",
                        "label": label,
                        "message": f"process {pid} moved to dead state",
                        "commands": command_log,
                    }
                )
            )
        if start_before != start_after:
            raise ObservationError(
                json.dumps(
                    {
                        "classification": "PID_REUSED",
                        "label": label,
                        "message": f"PID {pid} start identity changed during observation",
                        "commands": command_log,
                    }
                )
            )

        return {
            "classification": "READY",
            "label": label,
            "pid": int(pid),
            "pidStartTime": start_after,
            "executable": observed_exe,
            "sha256": observed_sha,
            "attempt": attempt,
            "transientReadlinkError": last_transient_error,
            "launchIdentityFile": launch_identity_file,
            "commands": command_log,
        }

    raise ObservationError(
        json.dumps(
            {
                "classification": "COMMAND_FAILURE",
                "label": label,
                "message": "process identity observation retries exhausted",
                "commands": command_log,
            }
        )
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--pid-file", required=True)
    parser.add_argument("--launch-identity-file")
    parser.add_argument("--expected-executable", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--retries", type=int, default=5)
    parser.add_argument("--retry-sleep-seconds", type=float, default=0.1)
    parser.add_argument("--command-timeout-seconds", type=float, default=5.0)
    parser.add_argument("--deadline-seconds", type=float, default=30.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = observe_process_identity(
            container=args.container,
            pid_file=args.pid_file,
            launch_identity_file=args.launch_identity_file,
            expected_executable=args.expected_executable,
            expected_sha256=args.expected_sha256,
            label=args.label,
            retries=args.retries,
            retry_sleep_seconds=args.retry_sleep_seconds,
            command_timeout_seconds=args.command_timeout_seconds,
            deadline_seconds=args.deadline_seconds,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except ObservationError as error:
        payload = json.loads(str(error))
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
