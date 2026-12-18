#!/usr/bin/env python3
"""Tests for canonical Standalone Single-VTEP artifact input manifest contract."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
import io

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools" / "e2e"))
import ovn_image

from evidence import artifact_input_manifest as manifest


class ArtifactInputManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source_root = self.root / "source"
        self.source_root.mkdir()
        self.node_agent = self.root / "evpn_node_agent"
        self.node_agent.write_bytes(b"node-agent")
        self.gobgpd = self.root / "gobgpd"
        self.gobgpd.write_bytes(b"gobgpd")
        self.gobgp = self.root / "gobgp"
        self.gobgp.write_bytes(b"gobgp")
        self.receipt = self.root / "ovn-receipt.json"
        self.receipt.write_text(json.dumps({"schema": "combined-image"}), encoding="utf-8")
        self.manifest_path = self.root / "single-vtep-artifacts.json"

        self.doc = {
            "source": {
                "root": str(self.source_root),
                "commit": "a" * 40,
                "archiveSHA256": "b" * 64,
            },
            "ovn": {
                "receipt": str(self.receipt),
                "receiptSHA256": hashlib.sha256(self.receipt.read_bytes()).hexdigest(),
                "reference": "evpn4ovn/ovn-ovs:v0.0.0-test",
                "id": "sha256:" + ("c" * 64),
            },
            "frr": {"reference": "quay.io/frrouting/frr:v10.2.1@sha256:" + ("d" * 64)},
            "nodeAgent": {
                "path": str(self.node_agent),
                "sha256": hashlib.sha256(self.node_agent.read_bytes()).hexdigest(),
            },
            "gobgpd": {
                "path": str(self.gobgpd),
                "sha256": hashlib.sha256(self.gobgpd.read_bytes()).hexdigest(),
            },
            "gobgp": {
                "path": str(self.gobgp),
                "sha256": hashlib.sha256(self.gobgp.read_bytes()).hexdigest(),
            },
        }

    def _write_manifest(self, payload):
        self.manifest_path.write_text(json.dumps(payload), encoding="utf-8")
        return self.manifest_path

    def test_load_manifest_accepts_canonical_input(self):
        path = self._write_manifest(self.doc)
        loaded = manifest.load_manifest(path)
        self.assertEqual(loaded["source"]["root"], str(self.source_root))
        self.assertEqual(loaded["nodeAgent"]["sha256"], self.doc["nodeAgent"]["sha256"])

    def test_load_manifest_accepts_engineering_snapshot_source(self):
        source = json.loads(json.dumps(self.doc))
        source["source"]["kind"] = "engineering-source-snapshot-v1"
        source["source"]["baseCommit"] = source["source"]["commit"]
        source["source"]["snapshotIdentity"] = "f" * 40
        loaded = manifest.load_manifest(self._write_manifest(source))
        self.assertEqual(loaded["source"]["kind"], "engineering-source-snapshot-v1")
        self.assertEqual(loaded["source"]["baseCommit"], loaded["source"]["commit"])
        self.assertEqual(loaded["source"]["snapshotIdentity"], "f" * 40)

    def test_rejects_verification_record_shape(self):
        verification_record = {
            "kind": "local-input-check-not-runtime-identity",
            "source": {
                "commit": "a" * 40,
                "archiveSHA256": "b" * 64,
            },
            "ovn": {"reference": "evpn4ovn/ovn-ovs:v0.0.0-test", "imageID": "sha256:" + ("c" * 64)},
            "frr": {"reference": "quay.io/frrouting/frr:v10.2.1@sha256:" + ("d" * 64)},
            "nodeAgent": {"sha256": self.doc["nodeAgent"]["sha256"]},
            "gobgpd": {"sha256": self.doc["gobgpd"]["sha256"]},
            "gobgp": {"sha256": self.doc["gobgp"]["sha256"]},
        }
        path = self._write_manifest(verification_record)
        with self.assertRaisesRegex(manifest.ManifestError, "verification records are not valid"):
            manifest.load_manifest(path)

    def test_rejects_missing_fields_wrong_types_and_path_errors(self):
        missing = dict(self.doc)
        missing.pop("nodeAgent")
        with self.assertRaisesRegex(manifest.ManifestError, "missing required field"):
            manifest.load_manifest(self._write_manifest(missing))

        wrong_type = json.loads(json.dumps(self.doc))
        wrong_type["source"]["commit"] = 123
        with self.assertRaisesRegex(manifest.ManifestError, "source.commit must be a non-empty string"):
            manifest.load_manifest(self._write_manifest(wrong_type))

        path_error = json.loads(json.dumps(self.doc))
        path_error["gobgp"]["path"] = "relative/path"
        with self.assertRaisesRegex(manifest.ManifestError, "must be an absolute path"):
            manifest.load_manifest(self._write_manifest(path_error))

    def test_rejects_identity_mismatches(self):
        mismatch = json.loads(json.dumps(self.doc))
        mismatch["nodeAgent"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(manifest.ManifestError, "nodeAgent.sha256 mismatch"):
            manifest.load_manifest(self._write_manifest(mismatch))

    def test_rejects_archive_digest_prefix_commit_without_engineering_kind(self):
        bad = json.loads(json.dumps(self.doc))
        bad["source"]["archiveSHA256"] = "e" * 64
        bad["source"]["commit"] = "e" * 40
        with self.assertRaisesRegex(manifest.ManifestError, "archive SHA-256 prefix"):
            manifest.load_manifest(self._write_manifest(bad))

    def test_rejects_non_digest_frr_reference_and_invalid_ovn_id(self):
        wrong_frr = json.loads(json.dumps(self.doc))
        wrong_frr["frr"]["reference"] = "quay.io/frrouting/frr:v10.2.1"
        with self.assertRaisesRegex(manifest.ManifestError, "digest-pinned FRR reference"):
            manifest.load_manifest(self._write_manifest(wrong_frr))

        wrong_ovn = json.loads(json.dumps(self.doc))
        wrong_ovn["ovn"]["id"] = "not-a-sha256"
        with self.assertRaisesRegex(manifest.ManifestError, "ovn identity is invalid"):
            manifest.load_manifest(self._write_manifest(wrong_ovn))

    def test_create_and_verifier_args_round_trip(self):
        created = manifest.create_manifest_document(
            source_root=self.doc["source"]["root"],
            source_commit=self.doc["source"]["commit"],
            source_archive_sha256=self.doc["source"]["archiveSHA256"],
            ovn_receipt=self.doc["ovn"]["receipt"],
            ovn_receipt_sha256=self.doc["ovn"]["receiptSHA256"],
            ovn_reference=self.doc["ovn"]["reference"],
            ovn_id=self.doc["ovn"]["id"],
            frr_reference=self.doc["frr"]["reference"],
            node_agent_path=self.doc["nodeAgent"]["path"],
            node_agent_sha256=self.doc["nodeAgent"]["sha256"],
            gobgpd_path=self.doc["gobgpd"]["path"],
            gobgpd_sha256=self.doc["gobgpd"]["sha256"],
            gobgp_path=self.doc["gobgp"]["path"],
            gobgp_sha256=self.doc["gobgp"]["sha256"],
        )
        output = self.root / "canonical.json"
        manifest.write_private_json_exclusive(output, created)
        loaded = manifest.load_manifest(output)
        args = manifest.verifier_args(loaded, "/tmp/artifacts.py")
        self.assertIn("--source-root", args)
        self.assertIn("--ovn-id", args)
        self.assertIn(self.doc["gobgpd"]["sha256"], args)
        self.assertEqual(args[:2], [sys.executable, "-B"])

    def test_component_integration_runs_real_verifier_via_setup_command_path(self):
        source_root = self.root / "source-real"
        source_root.mkdir()
        (source_root / "file").write_bytes(b"source")
        archive = self.root / "source.tar"
        with tarfile.open(archive, "w") as archive_stream:
            member = tarfile.TarInfo("file")
            member.size = 6
            member.mode = 0o644
            archive_stream.addfile(member, io.BytesIO(b"source"))
        archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        source_receipt = self.root / "source.json"
        source_receipt.write_text(
            json.dumps(
                {
                    "commit": "a" * 40,
                    "archiveSHA256": archive_sha,
                    "archiveFormat": "tar",
                    "archiveCommand": "git archive --format=tar " + ("a" * 40),
                }
            ),
            encoding="utf-8",
        )

        ovn_receipt = {
            "reference": "evpn4ovn/ovn-ovs:test",
            "imageID": "sha256:" + ("b" * 64),
            "projectCommit": "a" * 40,
            "projectArchiveSHA256": archive_sha,
            "ovnVersion": "26.09.0",
            "ovnSource": ovn_image.VERSIONS["26.09.0"],
            "ovsVersion": "4.0.0",
            "ovsCommit": ovn_image.OVS_COMMIT,
            "ovsArchiveSHA256": ovn_image.OVS_ARCHIVE_SHA256,
            "debianBaseDigest": ovn_image.DEBIAN_BASE_DIGEST,
            "debianSnapshot": "20261022T000000Z",
            "goVersion": "1.27.3",
            "dockerfile": "deploy/kind/Dockerfile.ovn-ovs",
            "buildArgs": {"OVN_VERSION": "26.09.0", "BUILD_JOBS": "4"},
            "noCache": False,
        }
        receipt_path = self.root / "ovn.json"
        receipt_path.write_text(json.dumps(ovn_receipt), encoding="utf-8")
        receipt_sha = hashlib.sha256(receipt_path.read_bytes()).hexdigest()

        node_agent = self.root / "agent"
        gobgpd = self.root / "gobgpd"
        gobgp = self.root / "gobgp"
        for path, content in ((node_agent, b"agent"), (gobgpd, b"speaker"), (gobgp, b"cli")):
            path.write_bytes(content)
            path.chmod(0o700)

        input_manifest = self.root / "input.json"
        input_manifest.write_text(
            json.dumps(
                {
                    "source": {
                        "root": str(source_root),
                        "commit": "a" * 40,
                        "archiveSHA256": archive_sha,
                    },
                    "ovn": {
                        "receipt": str(receipt_path),
                        "receiptSHA256": receipt_sha,
                        "reference": ovn_receipt["reference"],
                        "id": ovn_receipt["imageID"],
                    },
                    "frr": {"reference": "quay.io/frrouting/frr:10.7.1@sha256:" + ("c" * 64)},
                    "nodeAgent": {
                        "path": str(node_agent),
                        "sha256": hashlib.sha256(node_agent.read_bytes()).hexdigest(),
                    },
                    "gobgpd": {
                        "path": str(gobgpd),
                        "sha256": hashlib.sha256(gobgpd.read_bytes()).hexdigest(),
                    },
                    "gobgp": {
                        "path": str(gobgp),
                        "sha256": hashlib.sha256(gobgp.read_bytes()).hexdigest(),
                    },
                }
            ),
            encoding="utf-8",
        )

        verifier = Path(__file__).resolve().parents[4] / "tools" / "e2e" / "v2" / "artifacts.py"
        canonical_manifest = self.root / "canonical.json"
        verification_record = self.root / "verification.json"

        canonical_doc = manifest.load_manifest(str(input_manifest), require_paths_exist=True)
        manifest.write_private_json_exclusive(canonical_manifest, canonical_doc)
        result = manifest.run_verifier(
            canonical_doc,
            str(verifier),
            env={
                "EVPN_SOURCE_ARCHIVE_PATH": str(archive),
                "EVPN_SOURCE_PROVENANCE_PATH": str(source_receipt),
            },
            approved_gobgpd_sha256=canonical_doc["gobgpd"]["sha256"],
            approved_gobgp_sha256=canonical_doc["gobgp"]["sha256"],
            approved_frr_digest="c" * 64,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)
        manifest.write_private_json_exclusive(verification_record, record)

        self.assertEqual(record["kind"], "local-input-check-not-runtime-identity")
        self.assertEqual(record["source"]["commit"], "a" * 40)
        self.assertEqual(record["nodeAgent"]["sha256"], canonical_doc["nodeAgent"]["sha256"])


if __name__ == "__main__":
    unittest.main()
