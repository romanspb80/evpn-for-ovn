#!/usr/bin/env python3
"""Focused regressions for bounded startup diagnostics."""

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

from infrastructure import startup_diagnostics


def _record(command, classification="success", stdout="", stderr="", returncode=0):
    return {
        "command": list(command),
        "classification": classification,
        "timedOut": classification == "timeout",
        "returncode": returncode if classification != "timeout" else None,
        "stdout": stdout,
        "stderr": stderr,
        "stdoutTruncated": False,
        "stderrTruncated": False,
        "timeoutSeconds": 1.0,
        "elapsedSeconds": 0.001,
    }


class StartupDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir(mode=0o700)
        self.ownership = self.evidence / "standalone-single-vtep-ownership.json"
        self.ownership.write_text(
            json.dumps(
                {
                    "dockerDaemonIdentity": "daemon-1",
                    "containers": {
                        "clab-evpn-standalone-single-vtep-ovn": "a" * 64,
                        "clab-evpn-standalone-single-vtep-external": "b" * 64,
                    },
                }
            ),
            encoding="utf-8",
        )
        self.ownership.chmod(0o600)

    def _run_capture(self, run_impl):
        with mock.patch.object(startup_diagnostics, "_run_command", side_effect=run_impl), \
                mock.patch.object(
                    startup_diagnostics.process_observer,
                    "observe_process_identity",
                    return_value={"classification": "READY", "pid": 42, "sha256": "a" * 64},
                ):
            return startup_diagnostics.capture_startup_diagnostics(
                evidence_dir=self.evidence,
                ownership_receipt=self.ownership,
                manifest_path=None,
                failed_command="setup-stage",
                failed_status=1,
                failed_stage="preflight",
            )

    def test_rejects_wrong_docker_daemon_identity(self):
        def fake_run(command, *, timeout_seconds, deadline, command_records):
            if command[:3] == ["docker", "info", "--format"]:
                rec = _record(command, stdout="daemon-2\n")
            else:
                rec = _record(command)
            command_records.append(rec)
            return rec

        summary = self._run_capture(fake_run)
        self.assertFalse(summary["ownershipValidated"])
        self.assertTrue(any("Docker daemon identity mismatch" in item for item in summary["captureFailures"]))

    def test_rejects_wrong_container_identity(self):
        def fake_run(command, *, timeout_seconds, deadline, command_records):
            if command[:3] == ["docker", "info", "--format"]:
                rec = _record(command, stdout="daemon-1\n")
            elif command[:2] == ["docker", "inspect"]:
                rec = _record(command, stdout=("z" * 64) + " /clab-evpn-standalone-single-vtep-ovn true\n")
            else:
                rec = _record(command)
            command_records.append(rec)
            return rec

        summary = self._run_capture(fake_run)
        self.assertFalse(summary["ownershipValidated"])
        self.assertTrue(any("owned container identity mismatch" in item for item in summary["captureFailures"]))

    def test_records_timeout_and_unavailable_observation(self):
        def fake_run(command, *, timeout_seconds, deadline, command_records):
            if command[:3] == ["docker", "info", "--format"]:
                rec = _record(command, stdout="daemon-1\n")
            elif command[:2] == ["docker", "inspect"]:
                expected = "a" * 64 if command[-1] == "a" * 64 else "b" * 64
                name = "/clab-evpn-standalone-single-vtep-ovn" if expected == "a" * 64 else "/clab-evpn-standalone-single-vtep-external"
                rec = _record(command, stdout=f"{expected} {name} true\n")
            elif command[:5] == ["docker", "exec", "clab-evpn-standalone-single-vtep-ovn", "cat", "/run/evpn-node-agent/single-vtep/agent.log"]:
                rec = _record(command, classification="timeout", stderr="timed out")
            else:
                rec = _record(command, stdout="{}\n")
            command_records.append(rec)
            return rec

        summary = self._run_capture(fake_run)
        self.assertTrue(summary["ownershipValidated"])
        self.assertTrue(
            any(entry["observation"] == "node-agent.log" for entry in summary["unavailableObservations"])
        )

    def test_records_truncation_and_missing_host_evidence(self):
        (self.evidence / "gobgp-neighbor-ready.json").write_text("x" * (300 * 1024), encoding="utf-8")
        (self.evidence / "gobgp-global-ready.json").write_text("{}", encoding="utf-8")
        # pre-advertisement-state.json intentionally absent

        def fake_run(command, *, timeout_seconds, deadline, command_records):
            if command[:3] == ["docker", "info", "--format"]:
                rec = _record(command, stdout="daemon-1\n")
            elif command[:2] == ["docker", "inspect"]:
                expected = "a" * 64 if command[-1] == "a" * 64 else "b" * 64
                name = "/clab-evpn-standalone-single-vtep-ovn" if expected == "a" * 64 else "/clab-evpn-standalone-single-vtep-external"
                rec = _record(command, stdout=f"{expected} {name} true\n")
            else:
                rec = _record(command, stdout="{}\n")
            command_records.append(rec)
            return rec

        summary = self._run_capture(fake_run)
        self.assertTrue(summary["ownershipValidated"])
        self.assertTrue(
            any(entry["observation"] == "gobgp-neighbor-ready" for entry in summary["truncatedObservations"])
        )
        self.assertTrue(
            any(entry["observation"] == "pre-advertisement-state" for entry in summary["unavailableObservations"])
        )

    def test_rejects_existing_diagnostics_directory(self):
        (self.evidence / "startup-diagnostics").mkdir(mode=0o700)
        with self.assertRaises(startup_diagnostics.DiagnosticsError):
            startup_diagnostics.capture_startup_diagnostics(
                evidence_dir=self.evidence,
                ownership_receipt=self.ownership,
                manifest_path=None,
                failed_command="setup-stage",
                failed_status=1,
                failed_stage="preflight",
            )

class StartupDiagnosticsBoundedCommandTests(unittest.TestCase):
    def _run_local(self, command, *, timeout_seconds=2.0, deadline_seconds=5.0):
        records = []
        record = startup_diagnostics._run_command(  # noqa: SLF001
            command,
            timeout_seconds=timeout_seconds,
            deadline=time.monotonic() + deadline_seconds,
            command_records=records,
        )
        self.assertEqual(len(records), 1)
        self.assertIs(records[0], record)
        return record

    def test_bounded_streaming_normal_stdout_stderr(self):
        record = self._run_local(
            [
                sys.executable,
                "-u",
                "-c",
                "import sys; sys.stdout.write('hello-out\\n'); sys.stderr.write('hello-err\\n')",
            ]
        )
        self.assertEqual(record["classification"], "success")
        self.assertEqual(record["returncode"], 0)
        self.assertFalse(record["stdoutTruncated"])
        self.assertFalse(record["stderrTruncated"])
        self.assertIn("hello-out", record["stdout"])
        self.assertIn("hello-err", record["stderr"])

    def test_oversized_stdout_terminates_with_bounded_capture(self):
        with mock.patch.object(startup_diagnostics, "_CAPTURE_LIMIT_BYTES", 1024):
            record = self._run_local(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    "import os,time\nwhile True:\n os.write(1,b'A'*512)\n time.sleep(0.001)\n",
                ],
                timeout_seconds=4.0,
                deadline_seconds=4.0,
            )
        self.assertEqual(record["classification"], "output-limit-exceeded")
        self.assertTrue(record["stdoutTruncated"])
        self.assertTrue(record["terminated"] or record["killed"])
        self.assertTrue(record["outputLimitExceeded"])

    def test_oversized_stderr_terminates_with_bounded_capture(self):
        with mock.patch.object(startup_diagnostics, "_CAPTURE_LIMIT_BYTES", 1024):
            record = self._run_local(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    "import os,time\nwhile True:\n os.write(2,b'B'*512)\n time.sleep(0.001)\n",
                ],
                timeout_seconds=4.0,
                deadline_seconds=4.0,
            )
        self.assertEqual(record["classification"], "output-limit-exceeded")
        self.assertTrue(record["stderrTruncated"])
        self.assertTrue(record["terminated"] or record["killed"])
        self.assertTrue(record["outputLimitExceeded"])

    def test_concurrent_oversized_stdout_stderr_no_deadlock(self):
        with mock.patch.object(startup_diagnostics, "_CAPTURE_LIMIT_BYTES", 1024):
            record = self._run_local(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    (
                        "import os,time\n"
                        "while True:\n"
                        " os.write(1,b'O'*256)\n"
                        " os.write(2,b'E'*256)\n"
                        " time.sleep(0.001)\n"
                    ),
                ],
                timeout_seconds=4.0,
                deadline_seconds=4.0,
            )
        self.assertEqual(record["classification"], "output-limit-exceeded")
        self.assertTrue(record["stdoutTruncated"] or record["stderrTruncated"])
        self.assertTrue(record["terminated"] or record["killed"])

    def test_timeout_preserves_partial_output(self):
        record = self._run_local(
            [
                sys.executable,
                "-u",
                "-c",
                "import sys,time; sys.stdout.write('partial\\n'); sys.stdout.flush(); time.sleep(60)",
            ],
            timeout_seconds=0.2,
            deadline_seconds=3.0,
        )
        self.assertEqual(record["classification"], "timeout")
        self.assertTrue(record["timedOut"])
        self.assertIn("partial", record["stdout"])
        self.assertTrue(record["terminated"] or record["killed"])

    def test_timeout_terminates_and_reaps_subprocess(self):
        record = self._run_local(
            [
                sys.executable,
                "-u",
                "-c",
                "import os,time; print(os.getpid(), flush=True); time.sleep(60)",
            ],
            timeout_seconds=0.2,
            deadline_seconds=3.0,
        )
        self.assertEqual(record["classification"], "timeout")
        pid = int(record["stdout"].strip())
        self.assertFalse(Path(f"/proc/{pid}").exists())

    def test_bounded_host_file_capture_reads_limited_bytes_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.log"
            destination = root / "captured.log"
            source_bytes = (b"\xff\xfe" + b"x" * 8192)
            source.write_bytes(source_bytes)
            source_before = source.read_bytes()
            summary = {"truncatedObservations": [], "unavailableObservations": []}
            read_sizes = []
            original_open = Path.open

            class _TrackedReader:
                def __init__(self, data: bytes):
                    self._data = data

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def read(self, size=-1):
                    read_sizes.append(size)
                    if size < 0:
                        return self._data
                    return self._data[:size]

                def close(self):
                    return None

            def open_side_effect(path_obj, *args, **kwargs):
                mode = args[0] if args else kwargs.get("mode", "r")
                if path_obj == source and mode == "rb":
                    return _TrackedReader(source_bytes)
                return original_open(path_obj, *args, **kwargs)

            with mock.patch.object(startup_diagnostics, "_CAPTURE_LIMIT_BYTES", 1024), \
                    mock.patch.object(Path, "open", autospec=True, side_effect=open_side_effect):
                startup_diagnostics._capture_host_file(  # noqa: SLF001
                    source,
                    destination,
                    observation="host-file",
                    summary=summary,
                )

            self.assertEqual(read_sizes, [1025])
            self.assertEqual(source.read_bytes(), source_before)
            captured = destination.read_text(encoding="utf-8")
            self.assertIn("[TRUNCATED bytes=", captured)
            self.assertTrue(
                any(entry["observation"] == "host-file" for entry in summary["truncatedObservations"])
            )


if __name__ == "__main__":
    unittest.main()
