#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from infrastructure import execution_boundary_gate as gate

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools" / "e2e"))
import build_provenance


class ExecutionBoundaryGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.auth_root = self.root / "auth"
        self.auth_root.mkdir(mode=0o700)
        self.authorization = self.auth_root / "run.json"
        self.authorization.write_text("{}", encoding="utf-8")
        self.authorization.chmod(0o600)
        self.machine_id = "1262cc35e3144bb088a56e3092cfbc76"
        self.host_identity = hashlib.sha256(self.machine_id.encode("utf-8")).hexdigest()
        self.boot_id = "aca0bb93-fe1b-41b9-ab55-6ddf8043d26f"
        self.daemon_id = "86f3395f-aba8-447d-a2b8-e5297ba5937d"
        self.runtime_identity = {
            "machineID": self.machine_id,
            "hostIdentity": self.host_identity,
            "bootIdentity": self.boot_id,
            "dockerDaemonIdentity": self.daemon_id,
            "hostname": "evpn-cni-e2e",
            "virtualization": "qemu",
        }
        self.docker_target = {
            "context": "default",
            "host": "unix:///var/run/docker.sock",
        }
        self.authorization_doc = {
            "scope": "standalone-type2",
            "hostIdentity": self.host_identity,
            "bootIdentity": self.boot_id,
            "dockerDaemonIdentity": self.daemon_id,
        }

    def _write_json_600(self, path: Path, payload: dict) -> None:
        path.write_text(json.dumps(payload), encoding="utf-8")
        path.chmod(0o600)

    def _baseline_payload(self) -> dict:
        return {
            "schema": "standalone-execution-boundary-baseline-v1",
            "domain": "evpn-v2-single-vtep",
            "domainUUID": "1262cc35-e314-4bb0-88a5-6e3092cfbc76",
            "machineID": self.machine_id,
            "hostIdentity": self.host_identity,
            "bootIdentity": self.boot_id,
            "dockerDaemonIdentity": self.daemon_id,
            "hostname": "evpn-cni-e2e",
            "virtualization": "qemu",
            "authorizationRoot": str(self.auth_root),
            "dockerContext": "default",
            "dockerHost": "unix:///var/run/docker.sock",
            "forbiddenDockerDaemonIdentities": ["bea377dd-2a56-455f-9b1e-b8fdfcfef88a"],
        }

    def _verification_payload(self) -> dict:
        payload = self._baseline_payload()
        payload["schema"] = "standalone-domain-guest-verification-v1"
        payload["verificationMethod"] = "libvirt-ssh-independent-v1"
        return payload

    def test_wrong_host_is_rejected(self) -> None:
        baseline = self.root / "baseline.json"
        verification = self.root / "verification.json"
        self._write_json_600(baseline, self._baseline_payload())
        self._write_json_600(verification, self._verification_payload())
        wrong_runtime = dict(self.runtime_identity)
        wrong_runtime["machineID"] = "00000000000000000000000000000000"
        wrong_runtime["hostIdentity"] = hashlib.sha256(wrong_runtime["machineID"].encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(gate.ExecutionBoundaryError, "runtime host identity differs from approved baseline"):
            gate.verify_execution_boundary(
                authorization_path=self.authorization,
                baseline_path=baseline,
                verification_path=verification,
                expected_scope="standalone-type2",
                runtime_identity=wrong_runtime,
                docker_target=self.docker_target,
                authorization_doc=self.authorization_doc,
            )

    def test_unauthorized_docker_host_override_is_rejected(self) -> None:
        original = os.environ.get("DOCKER_HOST")
        os.environ["DOCKER_HOST"] = "unix:///tmp/other.sock"
        try:
            with self.assertRaisesRegex(gate.ExecutionBoundaryError, "DOCKER_HOST override is not authorized"):
                gate._docker_target()
        finally:
            if original is None:
                os.environ.pop("DOCKER_HOST", None)
            else:
                os.environ["DOCKER_HOST"] = original

    def test_self_generated_authorization_mismatch_is_rejected(self) -> None:
        baseline = self.root / "baseline.json"
        verification = self.root / "verification.json"
        self._write_json_600(baseline, self._baseline_payload())
        self._write_json_600(verification, self._verification_payload())
        self_generated_auth = dict(self.authorization_doc)
        self_generated_auth["hostIdentity"] = "f" * 64
        with self.assertRaisesRegex(gate.ExecutionBoundaryError, "authorization host identity differs from approved baseline"):
            gate.verify_execution_boundary(
                authorization_path=self.authorization,
                baseline_path=baseline,
                verification_path=verification,
                expected_scope="standalone-type2",
                runtime_identity=self.runtime_identity,
                docker_target=self.docker_target,
                authorization_doc=self_generated_auth,
            )

    def test_owner_trust_rejects_writable_parent(self):
        path = self.root / "baseline.json"
        self._write_json_600(path, self._baseline_payload())
        with patch.object(Path, "lstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40777)):
            with self.assertRaisesRegex(gate.ExecutionBoundaryError, "group/world writable"):
                gate._verify_owner_trust_file(path)

    def test_disk_floor_cannot_be_lowered(self):
        with patch.object(gate.os, "statvfs", return_value=SimpleNamespace(f_bavail=1, f_frsize=4096)):
            with self.assertRaisesRegex(gate.ExecutionBoundaryError, "insufficient guest free disk space"):
                gate.ensure_guest_free_space(path=self.root, minimum_bytes=1)

    def test_remote_docker_target_rejected_even_if_baseline_matches(self):
        baseline = self.root / "baseline.json"
        verification = self.root / "verification.json"
        for path, payload in ((baseline, self._baseline_payload()), (verification, self._verification_payload())):
            payload["dockerHost"] = "tcp://example.invalid:2375"
            self._write_json_600(path, payload)
        with self.assertRaisesRegex(gate.ExecutionBoundaryError, "local default Unix socket"):
            gate.verify_execution_boundary(authorization_path=self.authorization, baseline_path=baseline,
                verification_path=verification, expected_scope="standalone-type2",
                runtime_identity=self.runtime_identity, docker_target={"context":"default", "host":"tcp://example.invalid:2375"},
                authorization_doc=self.authorization_doc)

    def test_insufficient_guest_disk_space_is_rejected(self) -> None:
        with self.assertRaisesRegex(gate.ExecutionBoundaryError, "insufficient guest free disk space"):
            gate.ensure_guest_free_space(path=self.root, minimum_bytes=10**30)


class D40OrderingAndSourceSafetyTests(unittest.TestCase):
    def test_setup_order_reserves_after_preflight_and_before_deploy(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for script in ("profiles/standalone_single_vtep/setup.sh", "profiles/standalone_multi_vtep/setup.sh"):
            text = (root / script).read_text(encoding="utf-8")
            idx_boundary = text.index("execution-boundary-verification")
            idx_artifacts = text.index("artifact-input-validation")
            idx_disk = text.index("guest-free-space-post-artifacts")
            idx_reserve = text.index("attempt-budget-reservation")
            idx_recheck = text.index("pre-deploy-recheck-critical-inputs")
            idx_deploy = text.index("containerlab deploy")
            self.assertLess(idx_boundary, idx_artifacts, script)
            self.assertLess(idx_artifacts, idx_disk, script)
            self.assertLess(idx_disk, idx_reserve, script)
            self.assertLess(idx_reserve, idx_recheck, script)
            self.assertLess(idx_recheck, idx_deploy, script)

    def test_source_archive_receipt_missing_or_unsafe_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dummy").write_text("x", encoding="utf-8")
            original_archive = os.environ.get("EVPN_SOURCE_ARCHIVE_PATH")
            original_receipt = os.environ.get("EVPN_SOURCE_PROVENANCE_PATH")
            try:
                os.environ["EVPN_SOURCE_ARCHIVE_PATH"] = str(root / "missing.tar")
                os.environ["EVPN_SOURCE_PROVENANCE_PATH"] = str(root / "missing.json")
                with self.assertRaisesRegex(ValueError, "source archive/receipt missing or unsafe"):
                    build_provenance.source_record(root=root)

                archive = root / "source.tar"
                archive.write_bytes(b"x")
                receipt = root / "source.json"
                receipt.write_text("{}", encoding="utf-8")
                bad_archive = root / "source-link.tar"
                bad_archive.symlink_to(archive)
                os.environ["EVPN_SOURCE_ARCHIVE_PATH"] = str(bad_archive)
                os.environ["EVPN_SOURCE_PROVENANCE_PATH"] = str(receipt)
                with self.assertRaisesRegex(ValueError, "source archive/receipt missing or unsafe"):
                    build_provenance.source_record(root=root)
            finally:
                if original_archive is None:
                    os.environ.pop("EVPN_SOURCE_ARCHIVE_PATH", None)
                else:
                    os.environ["EVPN_SOURCE_ARCHIVE_PATH"] = original_archive
                if original_receipt is None:
                    os.environ.pop("EVPN_SOURCE_PROVENANCE_PATH", None)
                else:
                    os.environ["EVPN_SOURCE_PROVENANCE_PATH"] = original_receipt


if __name__ == "__main__":
    unittest.main()
