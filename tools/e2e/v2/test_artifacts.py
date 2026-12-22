import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout, redirect_stderr

import artifacts
import ovn_image


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "source"
        self.root.mkdir()
        self.dockerfile = Path("deploy/kind/Dockerfile.ovn-ovs")
        self.dockerfile_bytes = b"FROM scratch AS ovn-ovs\n"
        files = {Path("file"): b"source", self.dockerfile: self.dockerfile_bytes}
        self.archive = self.base / "source.tar"
        with tarfile.open(self.archive, "w") as archive:
            for relative, content in files.items():
                target = self.root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                target.chmod(0o644)
                member = tarfile.TarInfo(relative.as_posix())
                member.size = len(content)
                member.mode = 0o644
                archive.addfile(member, io.BytesIO(content))
        archive_hash = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        commit = "a" * 40
        self.source_receipt = self.base / "source.json"
        self.source_receipt.write_text(json.dumps({
            "commit": commit, "archiveSHA256": archive_hash, "archiveFormat": "tar",
            "archiveCommand": "git archive --format=tar " + commit,
        }))
        self.env = mock.patch.dict(os.environ, {
            "EVPN_SOURCE_ARCHIVE_PATH": str(self.archive),
            "EVPN_SOURCE_PROVENANCE_PATH": str(self.source_receipt),
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        version = "26.09.0"
        receipt = {
            "reference": "evpn4ovn/ovn-ovs:test", "imageID": "sha256:" + "b" * 64,
            "projectCommit": commit, "projectArchiveSHA256": archive_hash,
            "ovnVersion": version, "ovnSource": ovn_image.VERSIONS[version],
            "ovsVersion": "4.0.0", "ovsCommit": ovn_image.OVS_COMMIT,
            "ovsArchiveSHA256": ovn_image.OVS_ARCHIVE_SHA256,
            "debianBaseDigest": ovn_image.DEBIAN_BASE_DIGEST,
            "debianSnapshot": "20261022T000000Z", "goVersion": "1.27.3",
            "dockerfile": "deploy/kind/Dockerfile.ovn-ovs",
            "buildArgs": {"OVN_VERSION": version, "BUILD_JOBS": "4"},
            "noCache": False,
        }
        receipt_path = self.base / "ovn.json"
        receipt_path.write_text(json.dumps(receipt))
        agent = self.base / "agent"
        speaker = self.base / "gobgpd"
        cli = self.base / "gobgp"
        for path, content in ((agent, b"agent"), (speaker, b"speaker"), (cli, b"gobgp")):
            path.write_bytes(content)
            path.chmod(0o700)
        self.args = {
            "source_root": self.root, "commit": commit, "archive_sha256": archive_hash,
            "receipt": receipt_path, "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
            "ovn_reference": receipt["reference"], "ovn_id": receipt["imageID"],
            "frr_reference": "quay.io/frrouting/frr:10.7.1@sha256:" + "c" * 64,
            "agent": agent, "agent_sha256": hashlib.sha256(b"agent").hexdigest(),
            "gobgpd": speaker, "gobgpd_sha256": hashlib.sha256(b"speaker").hexdigest(),
            "gobgp": cli, "gobgp_sha256": hashlib.sha256(b"gobgp").hexdigest(),
            "approved_gobgpd_sha256": hashlib.sha256(b"speaker").hexdigest(),
            "approved_gobgp_sha256": hashlib.sha256(b"gobgp").hexdigest(),
            "approved_frr_digest": "c" * 64,
        }

    def test_verified_local_inputs_and_no_runtime_claim(self):
        result = artifacts.verify(**self.args)
        self.assertEqual(result["kind"], "local-input-check-not-runtime-identity")
        self.assertEqual(result["source"]["commit"], self.args["commit"])
        self.assertEqual(result["nodeAgent"]["sha256"], self.args["agent_sha256"])
        self.assertEqual(result["runtimeBaseline"]["gobgpdSHA256"],
                         self.args["approved_gobgpd_sha256"])
        self.assertEqual(result["runtimeBaseline"]["id"],
                         artifacts.EXPLICIT_OVERRIDE_BASELINE_ID)

    def test_current_runtime_pins_reject_historical_pair(self):
        args = {
            "frr_reference": "quay.io/frrouting/frr:10.7.1@sha256:" + artifacts.APPROVED_FRR_DIGEST,
            "gobgpd_digest": artifacts.APPROVED_GOBGPD_SHA256,
            "gobgp_digest": artifacts.APPROVED_GOBGP_SHA256,
            "approved_gobgpd_sha256": artifacts.APPROVED_GOBGPD_SHA256,
            "approved_gobgp_sha256": artifacts.APPROVED_GOBGP_SHA256,
            "approved_frr_digest": artifacts.APPROVED_FRR_DIGEST,
        }
        artifacts.require_standalone_runtime_baseline(**args)
        self.assertNotEqual(artifacts.STANDALONE_RUNTIME_BASELINE_ID,
                            artifacts.HISTORICAL_STANDALONE_RUNTIME_BASELINE_ID)
        with self.assertRaisesRegex(ValueError, "unapproved gobgpd"):
            artifacts.require_standalone_runtime_baseline(
                **(args | {"gobgpd_digest": artifacts.HISTORICAL_GOBGPD_SHA256}))
        with self.assertRaisesRegex(ValueError, "unapproved gobgp"):
            artifacts.require_standalone_runtime_baseline(
                **(args | {"gobgp_digest": artifacts.HISTORICAL_GOBGP_SHA256}))

    def test_engineering_snapshot_source_receipt_is_supported(self):
        source = {
            "kind": "engineering-source-snapshot-v1",
            "baseCommit": self.args["commit"],
            "snapshotIdentity": "c" * 40,
            "archiveSHA256": self.args["archive_sha256"],
            "archiveFormat": "tar",
            "archiveCommand": "tar --sort=name --mtime=@0 -cf source.tar .",
        }
        self.source_receipt.write_text(json.dumps(source))
        result = artifacts.verify(**self.args)
        self.assertEqual(result["source"]["kind"], "engineering-source-snapshot-v1")
        self.assertEqual(result["source"]["baseCommit"], self.args["commit"])
        self.assertEqual(result["source"]["commit"], self.args["commit"])

    def test_identity_failures(self):
        cases = {
            "commit": "d" * 40, "archive_sha256": "e" * 64,
            "receipt_sha256": "f" * 64, "ovn_id": "sha256:" + "f" * 64,
            "ovn_reference": "other/image:tag", "frr_reference": "quay.io/frrouting/frr:latest",
            "agent_sha256": "f" * 64, "gobgpd_sha256": "bad",
        }
        for field, value in cases.items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                artifacts.verify(**(self.args | {field: value}))

    def test_unapproved_runtime_binary_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unapproved gobgpd runtime artifact"):
            artifacts.verify(**(self.args | {"approved_gobgpd_sha256": "f" * 64}))
        with self.assertRaisesRegex(ValueError, "unapproved gobgp runtime artifact"):
            artifacts.verify(**(self.args | {"approved_gobgp_sha256": "f" * 64}))
        with self.assertRaisesRegex(ValueError, "unapproved FRR runtime artifact"):
            artifacts.verify(**(self.args | {"approved_frr_digest": "f" * 64}))

    def test_missing_modified_and_symlinked_inputs(self):
        with self.subTest("missing"), self.assertRaises(OSError):
            artifacts.verify(**(self.args | {"agent": self.base / "missing"}))
        (self.root / "file").write_bytes(b"changed")
        with self.subTest("changed source"), self.assertRaisesRegex(ValueError, "changed source"):
            artifacts.verify(**self.args)
        (self.root / "file").write_bytes(b"source")
        link = self.base / "link"
        link.symlink_to(self.args["agent"])
        with self.subTest("symlink"), self.assertRaisesRegex(ValueError, "symlinks"):
            artifacts.verify(**(self.args | {"agent": link}))
        self.args["agent"].chmod(0o600)
        with self.subTest("not executable"), self.assertRaisesRegex(ValueError, "executable"):
            artifacts.verify(**self.args)

    def test_receipt_source_and_contents_revalidated(self):
        path = self.args["receipt"]
        receipt = json.loads(path.read_text())
        for field, value in (("projectCommit", "f" * 40), ("ovsVersion", "invalid")):
            with self.subTest(field=field):
                changed = dict(receipt, **{field: value})
                path.write_text(json.dumps(changed))
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                with self.assertRaises(ValueError):
                    artifacts.verify(**(self.args | {"receipt_sha256": digest}))

    def test_cli_failure_is_explicit(self):
        args = []
        for key, value in self.args.items():
            args += ["--" + key.replace("_", "-"), str(value)]
        args[args.index("--agent-sha256") + 1] = "0" * 64
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as result:
            artifacts.main(args)
        self.assertEqual(result.exception.code, 1)
        self.assertIn("SHA-256 mismatch", errors.getvalue())

    def test_cli_success_and_dirty_source_rejection(self):
        args = []
        for key, value in self.args.items():
            args += ["--" + key.replace("_", "-"), str(value)]
        output = io.StringIO()
        with redirect_stdout(output):
            artifacts.main(args)
        self.assertEqual(json.loads(output.getvalue())["kind"],
                         "local-input-check-not-runtime-identity")
        with mock.patch.object(artifacts.build_provenance, "source_record",
                               side_effect=ValueError("E2E source checkout must be clean")):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                artifacts.main(args)
        self.assertEqual(result.exception.code, 1)

    def test_infrastructure_only_receipt_success(self):
        import build_ovn_image

        # Reuse the verified, isolated archive fixture from setUp.
        # Only the builder's source location and Docker boundary are substituted.
        reference = "evpn4ovn/ovn-ovs:test-builder"
        image_id = "sha256:" + "b" * 64
        receipt_path = self.base / "infra-build-receipt.json"
        original_run = subprocess.run
        calls = []
        contexts = []

        def docker_only(command, **kwargs):
            if command[0] != "docker":
                return original_run(command, **kwargs)
            calls.append(command)
            self.assertEqual(kwargs["cwd"], self.root)
            if command == ["docker", "image", "inspect", reference]:
                return subprocess.CompletedProcess(command, 1, stderr=b"No such image")
            if command[:2] == ["docker", "build"]:
                iidfile = Path(command[command.index("--iidfile") + 1])
                context = Path(command[-1])
                self.assertEqual(command, [
                    "docker", "build", "--platform", "linux/amd64",
                    "--target", "ovn-ovs", "--iidfile", str(iidfile),
                    "-f", "deploy/kind/Dockerfile.ovn-ovs", "-t", reference,
                    "--build-arg=OVN_VERSION=26.09.0", "--build-arg=BUILD_JOBS=4",
                    str(iidfile.parent / "context"),
                ])
                self.assertNotIn("stdin", kwargs)
                self.assertTrue(context.is_absolute())
                self.assertNotEqual(context.resolve(), self.root.resolve())
                self.assertTrue(context.is_dir())
                self.assertFalse(context.is_symlink())
                expected = {Path("file"): b"source", self.dockerfile: self.dockerfile_bytes}
                actual = {p.relative_to(context) for p in context.rglob("*") if p.is_file()}
                self.assertEqual(actual, set(expected))
                for relative, content in expected.items():
                    target = context / relative
                    self.assertFalse(target.is_symlink())
                    self.assertEqual(target.read_bytes(), content)
                    self.assertEqual(target.stat().st_mode & 0o777, 0o644)
                contexts.append(context)
                iidfile.write_text(image_id + "\n")
                return subprocess.CompletedProcess(command, 0)
            if command == ["docker", "image", "inspect", reference, "--format", "{{.Id}}"]:
                return subprocess.CompletedProcess(command, 0, stdout=image_id + "\n")
            self.fail(f"Unexpected Docker command: {command!r}")

        with mock.patch.object(build_ovn_image, "ROOT", self.root), \
                mock.patch.object(subprocess, "run", side_effect=docker_only):
            build_ovn_image.build_infrastructure_only(reference, receipt_path)
            self.assertEqual(len(calls), 3)
            self.assertEqual(len(contexts), 1)
            self.assertFalse(contexts[0].exists())
            args = self.args | {
                "receipt": receipt_path,
                "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
                "ovn_reference": reference, "ovn_id": image_id,
            }
            result = artifacts.verify(**args)
            self.assertEqual(result["ovn"]["receiptSchema"], "infrastructure-only")
            self.assertEqual(result["ovn"]["reference"], reference)
            self.assertEqual(result["ovn"]["imageID"], image_id)
            self.assertEqual(json.loads(receipt_path.read_text())["noCache"], False)
            with self.assertRaisesRegex(ValueError, "imageID does not match"):
                artifacts.verify(**(args | {"ovn_id": "sha256:" + "c" * 64}))

    def test_build_rejects_verified_context_without_dockerfile(self):
        import build_ovn_image

        # A self-consistent source archive can still lack the required recipe.
        (self.root / self.dockerfile).unlink()
        with tarfile.open(self.archive, "w") as archive:
            member = tarfile.TarInfo("file")
            member.size = 6
            member.mode = 0o644
            archive.addfile(member, io.BytesIO(b"source"))
        source = json.loads(self.source_receipt.read_text())
        source["archiveSHA256"] = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.source_receipt.write_text(json.dumps(source))
        self.assertEqual(build_ovn_image.build_provenance.source_record(self.root)["archiveSHA256"],
                         source["archiveSHA256"])
        reference = "evpn4ovn/ovn-ovs:test-missing-recipe"
        original_run = subprocess.run
        calls = []

        def docker_only(command, **kwargs):
            if command[0] != "docker":
                return original_run(command, **kwargs)
            calls.append(command)
            self.assertEqual(command, ["docker", "image", "inspect", reference])
            return subprocess.CompletedProcess(command, 1, stderr=b"No such image")

        builders = {
            "infrastructure": lambda output: build_ovn_image.build_infrastructure_only(reference, output),
            "combined": lambda output: build_ovn_image.build(reference, "26.09.0", output),
        }
        with mock.patch.object(build_ovn_image, "ROOT", self.root), \
                mock.patch.object(subprocess, "run", side_effect=docker_only):
            for name, builder in builders.items():
                with self.subTest(target=name):
                    output = self.base / (name + "-missing-recipe.json")
                    with self.assertRaisesRegex(ValueError, "verified source context is missing"):
                        builder(output)
                    self.assertFalse(output.exists())
        self.assertEqual(calls, [["docker", "image", "inspect", reference]] * 2)

    def test_infrastructure_only_receipt_wrong_reference_rejected(self):
        """Test that wrong independently expected image identity is rejected."""
        # Create receipt with different reference
        infra_receipt = {
            "schema": "infrastructure-only",
            "reference": "wrong/image:tag",
            "imageID": self.args["ovn_id"],
            "targetStage": "ovn-ovs",
            "originalProjectCommit": self.args["commit"],
            "originalProjectArchiveSHA256": self.args["archive_sha256"],
        }

        infra_path = self.base / "infrastructure_wrong_ref.json"
        infra_path.write_text(json.dumps(infra_receipt))
        infra_sha256 = hashlib.sha256(infra_path.read_bytes()).hexdigest()

        # Should be rejected
        with mock.patch.object(artifacts.build_provenance, "source_record",
                               return_value={"commit": self.args["commit"],
                                             "archiveSHA256": self.args["archive_sha256"]}):
            with self.assertRaisesRegex(ValueError, "reference does not match"):
                artifacts.verify(
                    source_root=self.args["source_root"],
                    commit=self.args["commit"],
                    archive_sha256=self.args["archive_sha256"],
                    receipt=infra_path,
                    receipt_sha256=infra_sha256,
                    ovn_reference=self.args["ovn_reference"],
                    ovn_id=self.args["ovn_id"],
                    frr_reference=self.args["frr_reference"],
                    agent=self.args["agent"],
                    agent_sha256=self.args["agent_sha256"],
                    gobgpd=self.args["gobgpd"],
                    gobgpd_sha256=self.args["gobgpd_sha256"],
                    gobgp=self.args["gobgp"],
                    gobgp_sha256=self.args["gobgp_sha256"],
                    approved_gobgpd_sha256=self.args["approved_gobgpd_sha256"],
                    approved_gobgp_sha256=self.args["approved_gobgp_sha256"],
                    approved_frr_digest=self.args["approved_frr_digest"],
                )

    def test_infrastructure_only_receipt_wrong_commit_rejected(self):
        """Test that wrong source commit is rejected."""
        # Receipt with wrong originalProjectCommit
        infra_receipt = {
            "schema": "infrastructure-only",
            "reference": self.args["ovn_reference"],
            "imageID": self.args["ovn_id"],
            "targetStage": "ovn-ovs",
            "originalProjectCommit": "b" * 40,  # Different commit
            "originalProjectArchiveSHA256": self.args["archive_sha256"],
        }

        infra_path = self.base / "infrastructure_wrong_commit.json"
        infra_path.write_text(json.dumps(infra_receipt))
        infra_sha256 = hashlib.sha256(infra_path.read_bytes()).hexdigest()

        with mock.patch.object(artifacts.build_provenance, "source_record",
                               return_value={"commit": self.args["commit"],
                                             "archiveSHA256": self.args["archive_sha256"]}):
            with self.assertRaisesRegex(ValueError, "project commit mismatch"):
                artifacts.verify(
                    source_root=self.args["source_root"],
                    commit=self.args["commit"],
                    archive_sha256=self.args["archive_sha256"],
                    receipt=infra_path,
                    receipt_sha256=infra_sha256,
                    ovn_reference=self.args["ovn_reference"],
                    ovn_id=self.args["ovn_id"],
                    frr_reference=self.args["frr_reference"],
                    agent=self.args["agent"],
                    agent_sha256=self.args["agent_sha256"],
                    gobgpd=self.args["gobgpd"],
                    gobgpd_sha256=self.args["gobgpd_sha256"],
                    gobgp=self.args["gobgp"],
                    gobgp_sha256=self.args["gobgp_sha256"],
                    approved_gobgpd_sha256=self.args["approved_gobgpd_sha256"],
                    approved_gobgp_sha256=self.args["approved_gobgp_sha256"],
                    approved_frr_digest=self.args["approved_frr_digest"],
                )

    def test_infrastructure_only_receipt_wrong_archive_rejected(self):
        """Test that wrong archive digest is rejected."""
        # Receipt with wrong archive SHA256
        infra_receipt = {
            "schema": "infrastructure-only",
            "reference": self.args["ovn_reference"],
            "imageID": self.args["ovn_id"],
            "targetStage": "ovn-ovs",
            "originalProjectCommit": self.args["commit"],
            "originalProjectArchiveSHA256": "0" * 64,  # Different archive
        }

        infra_path = self.base / "infrastructure_wrong_archive.json"
        infra_path.write_text(json.dumps(infra_receipt))
        infra_sha256 = hashlib.sha256(infra_path.read_bytes()).hexdigest()

        with mock.patch.object(artifacts.build_provenance, "source_record",
                               return_value={"commit": self.args["commit"],
                                             "archiveSHA256": self.args["archive_sha256"]}):
            with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch"):
                artifacts.verify(
                    source_root=self.args["source_root"],
                    commit=self.args["commit"],
                    archive_sha256=self.args["archive_sha256"],
                    receipt=infra_path,
                    receipt_sha256=infra_sha256,
                    ovn_reference=self.args["ovn_reference"],
                    ovn_id=self.args["ovn_id"],
                    frr_reference=self.args["frr_reference"],
                    agent=self.args["agent"],
                    agent_sha256=self.args["agent_sha256"],
                    gobgpd=self.args["gobgpd"],
                    gobgpd_sha256=self.args["gobgpd_sha256"],
                    gobgp=self.args["gobgp"],
                    gobgp_sha256=self.args["gobgp_sha256"],
                    approved_gobgpd_sha256=self.args["approved_gobgpd_sha256"],
                    approved_gobgp_sha256=self.args["approved_gobgp_sha256"],
                    approved_frr_digest=self.args["approved_frr_digest"],
                )

    def test_missing_or_unsupported_schema_rejected(self):
        """Test that missing or unknown receipt schema is rejected."""
        # Receipt with unknown schema
        infra_receipt = {
            "schema": "unknown-schema",
            "reference": self.args["ovn_reference"],
            "imageID": self.args["ovn_id"],
        }

        infra_path = self.base / "infrastructure_unknown_schema.json"
        infra_path.write_text(json.dumps(infra_receipt))
        infra_sha256 = hashlib.sha256(infra_path.read_bytes()).hexdigest()

        with mock.patch.object(artifacts.build_provenance, "source_record",
                               return_value={"commit": self.args["commit"],
                                             "archiveSHA256": self.args["archive_sha256"]}):
            with self.assertRaisesRegex(ValueError, "unsupported receipt schema"):
                artifacts.verify(
                    source_root=self.args["source_root"],
                    commit=self.args["commit"],
                    archive_sha256=self.args["archive_sha256"],
                    receipt=infra_path,
                    receipt_sha256=infra_sha256,
                    ovn_reference=self.args["ovn_reference"],
                    ovn_id=self.args["ovn_id"],
                    frr_reference=self.args["frr_reference"],
                    agent=self.args["agent"],
                    agent_sha256=self.args["agent_sha256"],
                    gobgpd=self.args["gobgpd"],
                    gobgpd_sha256=self.args["gobgpd_sha256"],
                    gobgp=self.args["gobgp"],
                    gobgp_sha256=self.args["gobgp_sha256"],
                    approved_gobgpd_sha256=self.args["approved_gobgpd_sha256"],
                    approved_gobgp_sha256=self.args["approved_gobgp_sha256"],
                    approved_frr_digest=self.args["approved_frr_digest"],
                )

    def test_receipt_checksum_mismatch_rejected(self):
        """Test that incorrect receipt checksum is rejected."""
        actual_digest = "c" * 64

        infra_receipt = {
            "schema": "infrastructure-only",
            "reference": self.args["ovn_reference"],
            "imageID": self.args["ovn_id"],
            "targetStage": "ovn-ovs",
            "infrastructureComponentDigest": actual_digest,
            "originalProjectCommit": self.args["commit"],
            "originalProjectArchiveSHA256": self.args["archive_sha256"],
        }

        infra_path = self.base / "infrastructure.json"
        infra_path.write_text(json.dumps(infra_receipt))
        # Provide wrong checksum
        wrong_sha256 = "0" * 64

        with mock.patch.object(artifacts.build_provenance, "source_record",
                               return_value={"commit": self.args["commit"],
                                             "archiveSHA256": self.args["archive_sha256"]}):
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                artifacts.verify(
                    source_root=self.args["source_root"],
                    commit=self.args["commit"],
                    archive_sha256=self.args["archive_sha256"],
                    receipt=infra_path,
                    receipt_sha256=wrong_sha256,
                    ovn_reference=self.args["ovn_reference"],
                    ovn_id=self.args["ovn_id"],
                    frr_reference=self.args["frr_reference"],
                    agent=self.args["agent"],
                    agent_sha256=self.args["agent_sha256"],
                    gobgpd=self.args["gobgpd"],
                    gobgpd_sha256=self.args["gobgpd_sha256"],
                    gobgp=self.args["gobgp"],
                    gobgp_sha256=self.args["gobgp_sha256"],
                    approved_gobgpd_sha256=self.args["approved_gobgpd_sha256"],
                    approved_gobgp_sha256=self.args["approved_gobgp_sha256"],
                    approved_frr_digest=self.args["approved_frr_digest"],
                )

    def test_combined_image_validation_still_works(self):
        """Test that historical combined-image validation remains accepted."""
        result = artifacts.verify(**self.args)
        self.assertEqual(result["kind"], "local-input-check-not-runtime-identity")
        self.assertEqual(result["ovn"]["receiptSchema"], "combined-image")
        self.assertEqual(result["ovn"]["reference"], self.args["ovn_reference"])


if __name__ == "__main__":
    unittest.main()
