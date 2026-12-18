#!/usr/bin/env python3
import datetime
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from infrastructure import context


class LoadAuthorizationScopeTests(unittest.TestCase):
    def write_authorization(self, path: Path, scope: str) -> None:
        payload = {
            "runID": "multi-vtep-fixture-run-1",
            "hostIdentity": "host-id",
            "bootIdentity": "boot-id",
            "dockerDaemonIdentity": "daemon-id",
            "scope": scope,
            "expiresAt": (
                datetime.datetime.now(datetime.timezone.utc)
                + datetime.timedelta(hours=1)
            ).isoformat().replace("+00:00", "Z"),
            "oneUseIdentity": "x" * 32,
            "lease": "lease-id",
        }
        path.write_text(json.dumps(payload))
        os.chmod(path, 0o600)

    def test_default_scope_accepts_single_vtep_authorization(self):
        with tempfile.TemporaryDirectory() as directory:
            auth = Path(directory) / "auth.json"
            self.write_authorization(auth, "standalone-type2")
            with patch.object(context, "host_id", return_value="host-id"), \
                    patch.object(context, "boot_id", return_value="boot-id"), \
                    patch.object(context, "docker_daemon_id", return_value="daemon-id"):
                loaded = context.load_authorization(auth)
        self.assertEqual(loaded["scope"], "standalone-type2")

    def test_explicit_scope_accepts_multi_vtep_authorization(self):
        with tempfile.TemporaryDirectory() as directory:
            auth = Path(directory) / "auth.json"
            self.write_authorization(auth, "standalone-multivtep-type2")
            with patch.object(context, "host_id", return_value="host-id"), \
                    patch.object(context, "boot_id", return_value="boot-id"), \
                    patch.object(context, "docker_daemon_id", return_value="daemon-id"):
                loaded = context.load_authorization(
                    auth, expected_scope="standalone-multivtep-type2"
                )
        self.assertEqual(loaded["scope"], "standalone-multivtep-type2")

    def test_wrong_scope_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            auth = Path(directory) / "auth.json"
            self.write_authorization(auth, "standalone-type2")
            with patch.object(context, "host_id", return_value="host-id"), \
                    patch.object(context, "boot_id", return_value="boot-id"), \
                    patch.object(context, "docker_daemon_id", return_value="daemon-id"):
                with self.assertRaisesRegex(context.ContextError, "wrong authorization scope"):
                    context.load_authorization(
                        auth, expected_scope="standalone-multivtep-type2"
                    )


if __name__ == "__main__":
    unittest.main()
