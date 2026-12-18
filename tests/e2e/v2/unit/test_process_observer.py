#!/usr/bin/env python3
"""Tests for bounded startup process observation classifications."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from infrastructure import process_observer


def _cp(command, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(command, returncode, stdout, stderr)


class ProcessObserverTests(unittest.TestCase):
    def _runner(self, responses):
        state = {"responses": list(responses)}

        def run(command):
            if not state["responses"]:
                raise AssertionError(f"unexpected command: {command!r}")
            return state["responses"].pop(0)

        return run

    def _observe(self, responses):
        return process_observer.observe_process_identity(
            container="clab-evpn-standalone-single-vtep-ovn",
            pid_file="/run/gobgp/gobgpd.pid",
            expected_executable="/opt/evpn-e2e/bin/gobgpd",
            expected_sha256="a" * 64,
            label="gobgpd",
            retries=3,
            retry_sleep_seconds=0,
            runner=self._runner(responses),
        )

    def _observe_failure(self, responses):
        with self.assertRaises(process_observer.ObservationError) as raised:
            self._observe(responses)
        return json.loads(str(raised.exception))

    def test_ready_observation(self):
        result = self._observe(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], stdout="/opt/evpn-e2e/bin/gobgpd\n"),
                _cp([], stdout=("a" * 64) + "  /proc/473/exe\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
            ]
        )
        self.assertEqual(result["classification"], "READY")
        self.assertEqual(result["pid"], 473)

    def test_transient_readlink_is_retried(self):
        result = self._observe(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], returncode=1, stderr="readlink: /proc/473/exe: No such file or directory\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], stdout="/opt/evpn-e2e/bin/gobgpd\n"),
                _cp([], stdout=("a" * 64) + "  /proc/473/exe\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
            ]
        )
        self.assertEqual(result["classification"], "READY")
        self.assertIn("No such file", result["transientReadlinkError"])

    def test_classifies_exited_process(self):
        failure = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], returncode=1, stderr="cat: /proc/473/stat: No such file or directory\n"),
            ]
        )
        self.assertEqual(failure["classification"], "PROCESS_EXITED")
        self.assertFalse(failure["childExitStatusAvailable"])
        self.assertIsNone(failure["childExitStatus"])

    def test_classifies_zombie_process(self):
        failure = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (gobgpd) Z 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
            ]
        )
        self.assertEqual(failure["classification"], "PROCESS_ZOMBIE")

    def test_classifies_unexpected_executable(self):
        failure = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (sleep) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], stdout="/usr/bin/sleep\n"),
            ]
        )
        self.assertEqual(failure["classification"], "UNEXPECTED_EXECUTABLE")

    def test_classifies_hash_mismatch(self):
        failure = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], stdout="/opt/evpn-e2e/bin/gobgpd\n"),
                _cp([], stdout=("b" * 64) + "  /proc/473/exe\n"),
            ]
        )
        self.assertEqual(failure["classification"], "HASH_MISMATCH")

    def test_classifies_pid_reuse(self):
        failure = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 12345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
                _cp([], stdout="/opt/evpn-e2e/bin/gobgpd\n"),
                _cp([], stdout=("a" * 64) + "  /proc/473/exe\n"),
                _cp([], stdout="473 (gobgpd) S 1 1 1 0 -1 4194560 1 0 0 0 0 0 0 0 20 0 1 0 22345 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"),
            ]
        )
        self.assertEqual(failure["classification"], "PID_REUSED")

    def test_classifies_inaccessible_and_invalid_pid(self):
        inaccessible = self._observe_failure(
            [
                _cp([], stdout="473\n"),
                _cp([], returncode=1, stderr="cat: /proc/473/stat: Permission denied\n"),
            ]
        )
        self.assertEqual(inaccessible["classification"], "PROCESS_INACCESSIBLE")

        invalid_pid = self._observe_failure([_cp([], stdout="invalid\n")])
        self.assertEqual(invalid_pid["classification"], "INVALID_PID")

    def test_real_local_process_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pid_file = root / "gobgpd.pid"
            launch_identity = root / "gobgpd.launch.identity.json"
            proc = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                start_time = Path(f"/proc/{proc.pid}/stat").read_text(encoding="utf-8").split()[21]
                pid_file.write_text(f"{proc.pid}\n", encoding="utf-8")
                launch_identity.write_text(
                    json.dumps({"pid": proc.pid, "pidStartTime": start_time}),
                    encoding="utf-8",
                )
                exe = os.readlink(f"/proc/{proc.pid}/exe")
                digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()

                def host_runner(command):
                    self.assertEqual(command[:2], ["docker", "exec"])
                    return subprocess.run(command[3:], text=True, capture_output=True, check=False)

                result = process_observer.observe_process_identity(
                    container="local",
                    pid_file=str(pid_file),
                    launch_identity_file=str(launch_identity),
                    expected_executable=exe,
                    expected_sha256=digest,
                    label="local-process",
                    retries=1,
                    retry_sleep_seconds=0,
                    runner=host_runner,
                )
                self.assertEqual(result["classification"], "READY")
                self.assertEqual(result["pid"], proc.pid)
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_real_local_process_exit_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pid_file = root / "gobgpd.pid"
            proc = subprocess.Popen(
                [sys.executable, "-c", "print('done')"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc.wait(timeout=5)
            pid_file.write_text(f"{proc.pid}\n", encoding="utf-8")

            def host_runner(command):
                self.assertEqual(command[:2], ["docker", "exec"])
                return subprocess.run(command[3:], text=True, capture_output=True, check=False)

            with self.assertRaises(process_observer.ObservationError) as raised:
                process_observer.observe_process_identity(
                    container="local",
                    pid_file=str(pid_file),
                    expected_executable="/does/not/matter",
                    expected_sha256="a" * 64,
                    label="local-process",
                    retries=1,
                    retry_sleep_seconds=0,
                    runner=host_runner,
                )
            payload = json.loads(str(raised.exception))
            self.assertEqual(payload["classification"], "PROCESS_EXITED")
            self.assertFalse(payload["childExitStatusAvailable"])
            self.assertIsNone(payload["childExitStatus"])


if __name__ == "__main__":
    unittest.main()
