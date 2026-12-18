#!/usr/bin/env python3
"""Tests for historical and active authorization state reporting."""

import datetime
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from infrastructure import authorization_state


DOCKER_INFO_MOCK = """#!/usr/bin/env python3
import sys

if sys.argv[1:] == ["info", "--format", "{{.ID}}"]:
    print("mock-daemon-id")
    raise SystemExit(0)
raise SystemExit(2)
"""


class AuthorizationStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bindir = self.root / "bin"
        self.bindir.mkdir()
        docker = self.bindir / "docker"
        docker.write_text(DOCKER_INFO_MOCK, encoding="utf-8")
        docker.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{self.bindir}:{os.environ['PATH']}"}

    @staticmethod
    def _host_identity():
        return authorization_state.host_id()

    @staticmethod
    def _boot_identity():
        return authorization_state.boot_id()

    def _auth_doc(self, *, expires_in_hours=2):
        return {
            "runID": "q11025-auth-state",
            "hostIdentity": self._host_identity(),
            "bootIdentity": self._boot_identity(),
            "dockerDaemonIdentity": "mock-daemon-id",
            "scope": "standalone-type2",
            "expiresAt": (
                datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=expires_in_hours)
            ).isoformat().replace("+00:00", "Z"),
            "oneUseIdentity": "a" * 40,
            "lease": "owner-approved",
        }

    @staticmethod
    def _write_private(path: Path, payload: dict):
        path.write_text(json.dumps(payload), encoding="utf-8")
        path.chmod(0o600)

    def test_consumed_and_original_state_reporting(self):
        original = self.root / "authorization.json"
        consumed = self.root / "authorization.json.consumed"
        self._write_private(consumed, self._auth_doc())
        with mock.patch.dict(os.environ, self.env, clear=False):
            consumed_state = authorization_state.inspect_authorization_state(
                original, consumed, scope="standalone-type2"
            )
        self.assertEqual(consumed_state["state"], "consumed-only")
        self.assertTrue(consumed_state["consumed"]["present"])
        self.assertFalse(consumed_state["original"]["present"])
        self.assertTrue(consumed_state["consumed"]["historicalValidation"]["ok"])
        self.assertFalse(consumed_state["consumed"]["activeValidation"]["ok"])

        consumed.unlink()
        self._write_private(original, self._auth_doc())
        with mock.patch.dict(os.environ, self.env, clear=False):
            original_state = authorization_state.inspect_authorization_state(
                original, consumed, scope="standalone-type2"
            )
        self.assertEqual(original_state["state"], "original-only")
        self.assertTrue(original_state["original"]["present"])
        self.assertTrue(original_state["original"]["activeValidation"]["ok"])

    def test_reports_ambiguous_and_missing_states(self):
        original = self.root / "authorization.json"
        consumed = self.root / "authorization.json.consumed"
        self._write_private(original, self._auth_doc())
        self._write_private(consumed, self._auth_doc())
        with mock.patch.dict(os.environ, self.env, clear=False):
            both_state = authorization_state.inspect_authorization_state(
                original, consumed, scope="standalone-type2"
            )
        self.assertEqual(both_state["state"], "both-present")
        self.assertFalse(both_state["ok"])

        original.unlink()
        consumed.unlink()
        with mock.patch.dict(os.environ, self.env, clear=False):
            absent_state = authorization_state.inspect_authorization_state(
                original, consumed, scope="standalone-type2"
            )
        self.assertEqual(absent_state["state"], "both-absent")
        self.assertTrue(absent_state["ok"])

    def test_consumed_expired_receipt_is_historically_inspectable(self):
        original = self.root / "authorization.json"
        consumed = self.root / "authorization.json.consumed"
        self._write_private(consumed, self._auth_doc(expires_in_hours=-1))
        with mock.patch.dict(os.environ, self.env, clear=False):
            report = authorization_state.inspect_authorization_state(
                original, consumed, scope="standalone-type2"
            )
        self.assertEqual(report["state"], "consumed-only")
        self.assertTrue(report["consumed"]["historicalValidation"]["ok"])
        self.assertFalse(report["consumed"]["activeValidation"]["ok"])

    def test_historical_validation_catches_malformed_identity_and_runid_mismatch(self):
        original = self.root / "authorization.json"
        consumed = self.root / "authorization.json.consumed"
        bad = self._auth_doc()
        bad["hostIdentity"] = "not-hex"
        self._write_private(consumed, bad)
        with mock.patch.dict(os.environ, self.env, clear=False):
            report = authorization_state.inspect_authorization_state(
                original,
                consumed,
                scope="standalone-type2",
                expected_run_id="expected-run-id",
            )
        self.assertFalse(report["ok"])
        self.assertTrue(
            any("runID mismatch" in error for error in report["consumed"]["historicalValidation"]["errors"])
        )
        self.assertTrue(
            any("invalid recorded hostIdentity" in error for error in report["consumed"]["historicalValidation"]["errors"])
        )


if __name__ == "__main__":
    unittest.main()
