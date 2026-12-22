#!/usr/bin/env python3
"""Capture bounded startup diagnostics before ownership-scoped cleanup."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Dict, Iterable, List, Optional, Sequence

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evidence import artifact_input_manifest
from infrastructure import process_observer


_CONTAINER_ID_RE = re.compile(r"[0-9a-f]{64}")
_OVN_CONTAINER = "clab-evpn-standalone-single-vtep-ovn"
_EXTERNAL_CONTAINER = "clab-evpn-standalone-single-vtep-external"
_CAPTURE_LIMIT_BYTES = 256 * 1024
_PER_COMMAND_TIMEOUT_SECONDS = 10.0
_TOTAL_CAPTURE_TIMEOUT_SECONDS = 90.0
_STREAM_READ_CHUNK_BYTES = 8192
_TERMINATE_GRACE_SECONDS = 0.5
_KILL_GRACE_SECONDS = 0.5


class DiagnosticsError(RuntimeError):
    """Raised when bounded diagnostics collection cannot proceed safely."""


def _truncate_text(text: str, *, limit_bytes: int = _CAPTURE_LIMIT_BYTES) -> tuple[str, bool]:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit_bytes:
        return text, False
    clipped = encoded[:limit_bytes].decode("utf-8", errors="ignore")
    marker = f"\n[TRUNCATED bytes={len(encoded)} limit={limit_bytes}]\n"
    return clipped + marker, True


def _bounded_marker(*, observed_bytes: int, limit_bytes: int) -> str:
    return f"\n[TRUNCATED bytes={observed_bytes} limit={limit_bytes}]\n"


class _BoundedStreamCollector:
    def __init__(self, *, limit_bytes: int) -> None:
        self._limit_bytes = limit_bytes
        self._stored = bytearray()
        self._observed = 0
        self._lock = threading.Lock()

    def append(self, chunk: bytes) -> bool:
        if not chunk:
            return False
        with self._lock:
            self._observed += len(chunk)
            if len(self._stored) < self._limit_bytes:
                remaining = self._limit_bytes - len(self._stored)
                self._stored.extend(chunk[:remaining])
            return self._observed > self._limit_bytes

    def render(self) -> tuple[str, bool]:
        with self._lock:
            observed = self._observed
            data = bytes(self._stored)
        text = data.decode("utf-8", errors="replace")
        truncated = observed > self._limit_bytes
        if truncated:
            text = text + _bounded_marker(observed_bytes=observed, limit_bytes=self._limit_bytes)
        return text, truncated


def _read_stream_to_collector(
    stream: object,
    collector: _BoundedStreamCollector,
    overflow: threading.Event,
) -> None:
    try:
        while True:
            chunk = stream.read(_STREAM_READ_CHUNK_BYTES)
            if not chunk:
                return
            if collector.append(chunk):
                overflow.set()
    finally:
        try:
            stream.close()
        except Exception:  # noqa: BLE001
            return


def _wait_with_cap(process: subprocess.Popen[bytes], wait_seconds: float) -> bool:
    if wait_seconds <= 0:
        return process.poll() is not None
    try:
        process.wait(timeout=wait_seconds)
        return True
    except subprocess.TimeoutExpired:
        return False


def _terminate_and_reap(
    process: subprocess.Popen[bytes],
    *,
    deadline: float,
) -> tuple[bool, bool]:
    terminated = False
    killed = False
    if process.poll() is None:
        terminated = True
        process.terminate()
        if not _wait_with_cap(process, min(_TERMINATE_GRACE_SECONDS, max(0.0, deadline - time.monotonic()))):
            if process.poll() is None:
                killed = True
                process.kill()
                _wait_with_cap(process, min(_KILL_GRACE_SECONDS, max(0.0, deadline - time.monotonic())))
    if process.poll() is None:
        _wait_with_cap(process, max(0.0, deadline - time.monotonic()))
    return terminated, killed


def _ensure_private_evidence_dir(path: Path) -> None:
    if path.is_symlink():
        raise DiagnosticsError(f"evidence path must not be a symlink: {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.is_dir():
        raise DiagnosticsError(f"evidence path is not a directory: {path}")
    os.chmod(path, 0o700)


def _exclusive_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise DiagnosticsError(f"evidence path must not be a symlink: {path}")
    try:
        os.mkdir(path, 0o700)
    except FileExistsError as error:
        raise DiagnosticsError(f"diagnostic evidence path already exists: {path}") from error
    os.chmod(path, 0o700)


def _exclusive_private_write(path: Path, text: str) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def _exclusive_private_write_json(path: Path, payload: dict) -> None:
    _exclusive_private_write(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _run_command(
    command: Sequence[str],
    *,
    timeout_seconds: float,
    deadline: float,
    command_records: List[dict],
) -> dict:
    now = time.monotonic()
    if now >= deadline:
        record = {
            "command": list(command),
            "classification": "deadline-exceeded",
            "timedOut": False,
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "stdoutTruncated": False,
            "stderrTruncated": False,
            "timeoutSeconds": timeout_seconds,
            "elapsedSeconds": 0.0,
        }
        command_records.append(record)
        return record
    effective_timeout = min(timeout_seconds, max(0.1, deadline - now))
    started = time.monotonic()
    command_deadline = min(deadline, started + effective_timeout)
    stdout_collector = _BoundedStreamCollector(limit_bytes=_CAPTURE_LIMIT_BYTES)
    stderr_collector = _BoundedStreamCollector(limit_bytes=_CAPTURE_LIMIT_BYTES)
    overflow = threading.Event()
    timed_out = False
    deadline_exceeded = False
    overflowed = False
    terminated = False
    killed = False

    process = subprocess.Popen(
        list(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdout is not None
    assert process.stderr is not None
    stdout_thread = threading.Thread(
        target=_read_stream_to_collector,
        args=(process.stdout, stdout_collector, overflow),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=_read_stream_to_collector,
        args=(process.stderr, stderr_collector, overflow),
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()
    while True:
        returncode = process.poll()
        if returncode is not None:
            break
        now = time.monotonic()
        if overflow.is_set():
            overflowed = True
            term_deadline = min(deadline, now + _TERMINATE_GRACE_SECONDS + _KILL_GRACE_SECONDS)
            term_terminated, term_killed = _terminate_and_reap(process, deadline=term_deadline)
            terminated = terminated or term_terminated
            killed = killed or term_killed
            break
        if now >= command_deadline:
            timed_out = True
            term_deadline = min(deadline, now + _TERMINATE_GRACE_SECONDS + _KILL_GRACE_SECONDS)
            term_terminated, term_killed = _terminate_and_reap(process, deadline=term_deadline)
            terminated = terminated or term_terminated
            killed = killed or term_killed
            break
        if now >= deadline:
            deadline_exceeded = True
            term_deadline = min(deadline, now + _TERMINATE_GRACE_SECONDS + _KILL_GRACE_SECONDS)
            term_terminated, term_killed = _terminate_and_reap(process, deadline=term_deadline)
            terminated = terminated or term_terminated
            killed = killed or term_killed
            break
        time.sleep(0.01)

    if process.poll() is None:
        term_terminated, term_killed = _terminate_and_reap(process, deadline=deadline)
        terminated = terminated or term_terminated
        killed = killed or term_killed
    returncode = process.poll()
    if returncode is None:
        returncode = -9

    join_timeout = max(0.0, deadline - time.monotonic())
    stdout_thread.join(timeout=join_timeout)
    join_timeout = max(0.0, deadline - time.monotonic())
    stderr_thread.join(timeout=join_timeout)

    stdout, stdout_truncated = stdout_collector.render()
    stderr, stderr_truncated = stderr_collector.render()
    if overflowed and not stdout_truncated and not stderr_truncated:
        if stdout:
            stdout = stdout + _bounded_marker(observed_bytes=_CAPTURE_LIMIT_BYTES + 1, limit_bytes=_CAPTURE_LIMIT_BYTES)
            stdout_truncated = True
        else:
            stderr = stderr + _bounded_marker(observed_bytes=_CAPTURE_LIMIT_BYTES + 1, limit_bytes=_CAPTURE_LIMIT_BYTES)
            stderr_truncated = True

    if deadline_exceeded:
        classification = "deadline-exceeded"
    elif timed_out:
        classification = "timeout"
    elif overflowed:
        classification = "output-limit-exceeded"
    else:
        classification = "success" if returncode == 0 else "command-failed"

    record = {
        "command": list(command),
        "classification": classification,
        "timedOut": timed_out,
        "returncode": int(returncode),
        "stdout": stdout,
        "stderr": stderr,
        "stdoutTruncated": stdout_truncated,
        "stderrTruncated": stderr_truncated,
        "timeoutSeconds": effective_timeout,
        "elapsedSeconds": time.monotonic() - started,
        "terminated": terminated,
        "killed": killed,
        "deadlineExceeded": deadline_exceeded,
        "outputLimitExceeded": overflowed,
    }
    command_records.append(record)
    return record


def _record_unavailable(summary: dict, observation: str, reason: str) -> None:
    summary.setdefault("unavailableObservations", []).append({"observation": observation, "reason": reason})


def _record_truncation(summary: dict, observation: str, *, stdout: bool, stderr: bool) -> None:
    if not stdout and not stderr:
        return
    summary.setdefault("truncatedObservations", []).append(
        {"observation": observation, "stdoutTruncated": stdout, "stderrTruncated": stderr}
    )


def _write_observation_note(destination: Path, observation: str, record: dict) -> None:
    suffix = "timeout" if record["classification"] == "timeout" else "unavailable"
    _exclusive_private_write_json(
        destination.with_name(destination.name + f".{suffix}.json"),
        {
            "observation": observation,
            "classification": record["classification"],
            "returncode": record["returncode"],
            "timedOut": record["timedOut"],
            "stdout": record["stdout"],
            "stderr": record["stderr"],
            "stdoutTruncated": record["stdoutTruncated"],
            "stderrTruncated": record["stderrTruncated"],
            "terminated": record.get("terminated", False),
            "killed": record.get("killed", False),
            "deadlineExceeded": record.get("deadlineExceeded", False),
            "outputLimitExceeded": record.get("outputLimitExceeded", False),
        },
    )


def _capture_host_file(
    source: Path,
    destination: Path,
    *,
    observation: str,
    summary: dict,
) -> None:
    if not source.exists() or source.is_symlink():
        _record_unavailable(summary, observation, f"host evidence is unavailable: {source}")
        _exclusive_private_write_json(
            destination.with_name(destination.name + ".unavailable.json"),
            {"observation": observation, "reason": "missing host evidence", "source": str(source)},
        )
        return
    with source.open("rb") as handle:
        data = handle.read(_CAPTURE_LIMIT_BYTES + 1)
    truncated = len(data) > _CAPTURE_LIMIT_BYTES
    bounded_data = data[:_CAPTURE_LIMIT_BYTES]
    text = bounded_data.decode("utf-8", errors="replace")
    if truncated:
        text += _bounded_marker(observed_bytes=len(data), limit_bytes=_CAPTURE_LIMIT_BYTES)
    _exclusive_private_write(destination, text)
    if truncated:
        _record_truncation(summary, observation, stdout=True, stderr=False)


def _capture_container_file(
    container: str,
    source: str,
    destination: Path,
    *,
    observation: str,
    summary: dict,
    deadline: float,
    command_records: List[dict],
) -> None:
    record = _run_command(
        ["docker", "exec", container, "cat", source],
        timeout_seconds=_PER_COMMAND_TIMEOUT_SECONDS,
        deadline=deadline,
        command_records=command_records,
    )
    _record_truncation(summary, observation, stdout=record["stdoutTruncated"], stderr=record["stderrTruncated"])
    if record["classification"] != "success":
        _record_unavailable(summary, observation, record["classification"])
        _write_observation_note(destination, observation, record)
        return
    _exclusive_private_write(destination, record["stdout"])


def _capture_container_command(
    container: str,
    command: Sequence[str],
    destination: Path,
    *,
    observation: str,
    summary: dict,
    deadline: float,
    command_records: List[dict],
) -> None:
    record = _run_command(
        ["docker", "exec", container, *command],
        timeout_seconds=_PER_COMMAND_TIMEOUT_SECONDS,
        deadline=deadline,
        command_records=command_records,
    )
    _record_truncation(summary, observation, stdout=record["stdoutTruncated"], stderr=record["stderrTruncated"])
    if record["classification"] != "success":
        _record_unavailable(summary, observation, record["classification"])
        _write_observation_note(destination, observation, record)
        return
    _exclusive_private_write(destination, record["stdout"])


def _validate_receipt(ownership_receipt: Path) -> dict:
    if not ownership_receipt.is_file() or ownership_receipt.is_symlink():
        raise DiagnosticsError("missing ownership receipt")
    try:
        receipt = json.loads(ownership_receipt.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise DiagnosticsError(f"invalid ownership receipt: {error}") from error
    if not isinstance(receipt, dict):
        raise DiagnosticsError("ownership receipt must be a JSON object")
    containers = receipt.get("containers")
    daemon_identity = receipt.get("dockerDaemonIdentity")
    if not isinstance(containers, dict):
        raise DiagnosticsError("ownership receipt has no containers map")
    if not isinstance(daemon_identity, str) or not daemon_identity:
        raise DiagnosticsError("ownership receipt has no dockerDaemonIdentity")
    for name in (_OVN_CONTAINER, _EXTERNAL_CONTAINER):
        container_id = containers.get(name)
        if not isinstance(container_id, str) or not _CONTAINER_ID_RE.fullmatch(container_id):
            raise DiagnosticsError(f"invalid owned container identity for {name}")
    return receipt


def _validate_runtime_ownership(
    receipt: dict,
    *,
    summary: dict,
    deadline: float,
    command_records: List[dict],
) -> bool:
    daemon = _run_command(
        ["docker", "info", "--format", "{{.ID}}"],
        timeout_seconds=_PER_COMMAND_TIMEOUT_SECONDS,
        deadline=deadline,
        command_records=command_records,
    )
    if daemon["classification"] != "success":
        summary["captureFailures"].append("Docker daemon identity inspection failed")
        return False
    observed_daemon = daemon["stdout"].strip()
    if observed_daemon != receipt["dockerDaemonIdentity"]:
        summary["captureFailures"].append(
            "Docker daemon identity mismatch: "
            f"observed={observed_daemon!r} expected={receipt['dockerDaemonIdentity']!r}"
        )
        return False
    for name in (_OVN_CONTAINER, _EXTERNAL_CONTAINER):
        expected_id = receipt["containers"][name]
        inspect = _run_command(
            [
                "docker",
                "inspect",
                "--type",
                "container",
                "--format",
                "{{.Id}} {{.Name}} {{.State.Running}}",
                expected_id,
            ],
            timeout_seconds=_PER_COMMAND_TIMEOUT_SECONDS,
            deadline=deadline,
            command_records=command_records,
        )
        if inspect["classification"] != "success":
            summary["captureFailures"].append(f"owned container is unavailable: {name}")
            return False
        fields = inspect["stdout"].strip().split(maxsplit=2)
        if len(fields) != 3:
            summary["captureFailures"].append(f"owned container inspection is malformed: {name}")
            return False
        if fields[0] != expected_id or fields[1] != f"/{name}":
            summary["captureFailures"].append(f"owned container identity mismatch: {name}")
            return False
    return True


def capture_startup_diagnostics(
    *,
    evidence_dir: Path,
    ownership_receipt: Path,
    manifest_path: Optional[Path],
    failed_command: str,
    failed_status: int,
    failed_stage: str,
) -> dict:
    started = time.monotonic()
    deadline = started + _TOTAL_CAPTURE_TIMEOUT_SECONDS
    _ensure_private_evidence_dir(evidence_dir)
    diagnostics_dir = evidence_dir / "startup-diagnostics"
    _exclusive_private_dir(diagnostics_dir)

    summary: dict = {
        "stage": failed_stage,
        "failedCommand": failed_command,
        "failedStatus": failed_status,
        "ownershipValidated": False,
        "captureFailures": [],
        "unavailableObservations": [],
        "truncatedObservations": [],
        "deadlineSeconds": _TOTAL_CAPTURE_TIMEOUT_SECONDS,
    }
    command_records: List[dict] = []
    _exclusive_private_write_json(diagnostics_dir / "failure-context.json", summary)

    try:
        receipt = _validate_receipt(ownership_receipt)
    except DiagnosticsError as error:
        summary["captureFailures"].append(str(error))
        _exclusive_private_write_json(diagnostics_dir / "ownership-validation.json", {"status": "failed", "error": str(error)})
        summary["durationSeconds"] = time.monotonic() - started
        _exclusive_private_write_json(diagnostics_dir / "summary.json", summary)
        return summary

    ownership_ok = _validate_runtime_ownership(receipt, summary=summary, deadline=deadline, command_records=command_records)
    summary["ownershipValidated"] = ownership_ok
    if not ownership_ok:
        _exclusive_private_write_json(diagnostics_dir / "ownership-validation.json", {"status": "failed"})
        summary["durationSeconds"] = time.monotonic() - started
        _exclusive_private_write_json(diagnostics_dir / "command-records.json", {"commands": command_records})
        _exclusive_private_write_json(diagnostics_dir / "summary.json", summary)
        return summary
    _exclusive_private_write_json(diagnostics_dir / "ownership-validation.json", {"status": "ok"})

    manifest_doc = None
    if manifest_path is not None and manifest_path.exists():
        try:
            manifest_doc = artifact_input_manifest.load_manifest(manifest_path, require_paths_exist=False)
        except Exception as error:  # noqa: BLE001
            summary["captureFailures"].append(f"manifest validation failed during diagnostics: {error}")
    expected_hashes = {
        "gobgpd": manifest_doc["gobgpd"]["sha256"] if manifest_doc else "",
        "nodeAgent": manifest_doc["nodeAgent"]["sha256"] if manifest_doc else "",
    }

    _capture_container_file(
        _OVN_CONTAINER,
        "/run/evpn-node-agent/single-vtep/agent.log",
        diagnostics_dir / "node-agent.log",
        observation="node-agent.log",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_file(
        _OVN_CONTAINER,
        "/run/gobgp/gobgpd.log",
        diagnostics_dir / "gobgpd.log",
        observation="gobgpd.log",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_file(
        _OVN_CONTAINER,
        "/run/evpn-node-agent/single-vtep/agent.pid",
        diagnostics_dir / "node-agent.pid",
        observation="node-agent.pid",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_file(
        _OVN_CONTAINER,
        "/run/gobgp/gobgpd.pid",
        diagnostics_dir / "gobgpd.pid",
        observation="gobgpd.pid",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )

    process_observations = {}
    for label, pid_file, launch_file, executable, expected_hash in (
        (
            "gobgpd",
            "/run/gobgp/gobgpd.pid",
            "/run/gobgp/gobgpd.launch.identity.json",
            "/opt/evpn-e2e/bin/gobgpd",
            expected_hashes["gobgpd"],
        ),
        (
            "node-agent",
            "/run/evpn-node-agent/single-vtep/agent.pid",
            "/run/evpn-node-agent/single-vtep/agent.launch.identity.json",
            "/usr/local/bin/evpn_node_agent",
            expected_hashes["nodeAgent"],
        ),
    ):
        remaining = max(1.0, deadline - time.monotonic())
        try:
            process_observations[label] = process_observer.observe_process_identity(
                container=_OVN_CONTAINER,
                pid_file=pid_file,
                launch_identity_file=launch_file,
                expected_executable=executable,
                expected_sha256=expected_hash or "0" * 64,
                label=label,
                retries=3,
                retry_sleep_seconds=0.1,
                command_timeout_seconds=_PER_COMMAND_TIMEOUT_SECONDS,
                deadline_seconds=remaining,
            )
        except process_observer.ObservationError as error:
            try:
                process_observations[label] = json.loads(str(error))
            except json.JSONDecodeError:
                process_observations[label] = {
                    "classification": "COMMAND_FAILURE",
                    "label": label,
                    "message": str(error),
                }
    _exclusive_private_write_json(diagnostics_dir / "process-observations.json", process_observations)

    _capture_host_file(
        evidence_dir / "pre-advertisement-state.json",
        diagnostics_dir / "pre-advertisement-state.json",
        observation="pre-advertisement-state",
        summary=summary,
    )
    _capture_host_file(
        evidence_dir / "gobgp-neighbor-ready.json",
        diagnostics_dir / "gobgp-neighbor-ready.json",
        observation="gobgp-neighbor-ready",
        summary=summary,
    )
    _capture_host_file(
        evidence_dir / "gobgp-global-ready.json",
        diagnostics_dir / "gobgp-global-ready.json",
        observation="gobgp-global-ready",
        summary=summary,
    )

    for target, command in (
        ("gobgp-global-live.json", ("/opt/evpn-e2e/bin/gobgp", "--target", "unix:///run/gobgp/gobgp.sock", "global", "-j")),
        ("gobgp-neighbor-live.json", ("/opt/evpn-e2e/bin/gobgp", "--target", "unix:///run/gobgp/gobgp.sock", "neighbor", "-j")),
        ("speaker.json", ("cat", "/run/evpn-node-agent/single-vtep/speaker.json")),
    ):
        _capture_container_command(
            _OVN_CONTAINER,
            command,
            diagnostics_dir / target,
            observation=target,
            summary=summary,
            deadline=deadline,
            command_records=command_records,
        )

    _capture_container_command(
        _OVN_CONTAINER,
        ("sh", "-ec", "test -S /run/gobgp/gobgp.sock && echo PRESENT || echo ABSENT"),
        diagnostics_dir / "gobgp-socket.state",
        observation="gobgp-socket.state",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_command(
        _OVN_CONTAINER,
        ("sh", "-ec", "test -S /var/run/openvswitch/db.sock && echo PRESENT || echo ABSENT"),
        diagnostics_dir / "ovsdb-socket.state",
        observation="ovsdb-socket.state",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_command(
        _OVN_CONTAINER,
        ("ovs-vsctl", "--format=json", "--columns=name,type,ofport,options,error", "list", "Interface"),
        diagnostics_dir / "ovs-interfaces.json",
        observation="ovs-interfaces.json",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_command(
        _OVN_CONTAINER,
        ("ovn-sbctl", "--format=json", "--columns=logical_port,chassis,type,up,mac", "list", "Port_Binding"),
        diagnostics_dir / "ovn-sb-port-binding.json",
        observation="ovn-sb-port-binding.json",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_command(
        _OVN_CONTAINER,
        ("bridge", "-j", "fdb", "show", "dev", "evpnvx1000"),
        diagnostics_dir / "linux-fdb.json",
        observation="linux-fdb.json",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )
    _capture_container_command(
        _OVN_CONTAINER,
        ("ip", "-j", "neigh", "show", "dev", "evpnbr1000"),
        diagnostics_dir / "linux-neigh.json",
        observation="linux-neigh.json",
        summary=summary,
        deadline=deadline,
        command_records=command_records,
    )

    summary["durationSeconds"] = time.monotonic() - started
    _exclusive_private_write_json(diagnostics_dir / "command-records.json", {"commands": command_records})
    _exclusive_private_write_json(diagnostics_dir / "summary.json", summary)
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--ownership", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--failed-command", required=True)
    parser.add_argument("--failed-status", required=True, type=int)
    parser.add_argument("--stage", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        capture_startup_diagnostics(
            evidence_dir=args.evidence,
            ownership_receipt=args.ownership,
            manifest_path=args.manifest,
            failed_command=args.failed_command,
            failed_status=args.failed_status,
            failed_stage=args.stage,
        )
        return 0
    except Exception as error:  # noqa: BLE001
        _ensure_private_evidence_dir(args.evidence)
        path = args.evidence / f"startup-diagnostics-error-{int(time.time())}.json"
        _exclusive_private_write_json(
            path,
            {
                "stage": args.stage,
                "failedCommand": args.failed_command,
                "failedStatus": args.failed_status,
                "captureFailure": str(error),
            },
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
