import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_provenance as provenance
import ovn_image


class ProvenanceTests(unittest.TestCase):
    def repository(self, root):
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "source").write_text("committed")
        subprocess.run(["git", "-C", str(root), "add", "source"], check=True)
        subprocess.run(["git", "-C", str(root), "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid", "commit", "-qm", "source"], check=True)

    def test_git_source_requires_clean_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.repository(root)
            record = provenance.source_record(root)
            self.assertEqual(len(record["commit"]), 40)
            self.assertEqual(len(record["archiveSHA256"]), 64)
            (root / "source").write_text("changed")
            with self.assertRaisesRegex(ValueError, "must be clean"):
                provenance.source_record(root)

    def test_archive_source_checks_contents_paths_and_executable_bits(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "tree"
            root.mkdir()
            archive = base / "source.tar"
            with tarfile.open(archive, "w") as stream:
                member = tarfile.TarInfo("source")
                member.size = 9
                member.mode = 0o644
                stream.addfile(member, io.BytesIO(b"committed"))
            (root / "source").write_bytes(b"committed")
            receipt = {"commit": "a" * 40, "archiveSHA256": provenance.digest_file(archive),
                       "archiveFormat": "tar", "archiveCommand": "git archive --format=tar " + "a" * 40}
            receipt_path = base / "receipt.json"
            receipt_path.write_text(json.dumps(receipt))
            with patch.dict(os.environ, {"EVPN_SOURCE_ARCHIVE_PATH": str(archive),
                                        "EVPN_SOURCE_PROVENANCE_PATH": str(receipt_path)}):
                self.assertEqual(
                    provenance.source_record(root),
                    {"kind": "committed-source-archive-v1", **receipt},
                )
                (root / "source").chmod(0o755)
                with self.assertRaisesRegex(ValueError, "executable bit"):
                    provenance.source_record(root)
                (root / "source").chmod(0o644)
                (root / "extra").touch()
                with self.assertRaisesRegex(ValueError, "extra files"):
                    provenance.source_record(root)
                (root / "extra").unlink()
                (root / "source").write_text("different")
                with self.assertRaisesRegex(ValueError, "changed source"):
                    provenance.source_record(root)

    def test_archive_source_accepts_engineering_snapshot_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "tree"
            root.mkdir()
            archive = base / "source.tar"
            with tarfile.open(archive, "w") as stream:
                member = tarfile.TarInfo("source")
                member.size = 9
                member.mode = 0o644
                stream.addfile(member, io.BytesIO(b"committed"))
            (root / "source").write_bytes(b"committed")
            receipt = {
                "kind": "engineering-source-snapshot-v1",
                "baseCommit": "a" * 40,
                "snapshotIdentity": "b" * 40,
                "archiveSHA256": provenance.digest_file(archive),
                "archiveFormat": "tar",
                "archiveCommand": "tar --sort=name --mtime=@0 -cf source.tar .",
            }
            receipt_path = base / "receipt.json"
            receipt_path.write_text(json.dumps(receipt))
            with patch.dict(os.environ, {"EVPN_SOURCE_ARCHIVE_PATH": str(archive),
                                        "EVPN_SOURCE_PROVENANCE_PATH": str(receipt_path)}):
                self.assertEqual(
                    provenance.source_record(root),
                    {
                        "kind": "engineering-source-snapshot-v1",
                        "commit": "a" * 40,
                        "baseCommit": "a" * 40,
                        "snapshotIdentity": "b" * 40,
                        "archiveSHA256": provenance.digest_file(archive),
                        "archiveFormat": "tar",
                        "archiveCommand": "tar --sort=name --mtime=@0 -cf source.tar .",
                    },
                )

    def test_archive_source_rejects_archive_digest_prefix_as_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "tree"
            root.mkdir()
            archive = base / "source.tar"
            with tarfile.open(archive, "w") as stream:
                member = tarfile.TarInfo("source")
                member.size = 9
                member.mode = 0o644
                stream.addfile(member, io.BytesIO(b"committed"))
            (root / "source").write_bytes(b"committed")
            digest = provenance.digest_file(archive)
            receipt = {
                "commit": digest[:40],
                "archiveSHA256": digest,
                "archiveFormat": "tar",
                "archiveCommand": f"git archive --format=tar {digest[:40]}",
            }
            receipt_path = base / "receipt.json"
            receipt_path.write_text(json.dumps(receipt))
            with patch.dict(os.environ, {"EVPN_SOURCE_ARCHIVE_PATH": str(archive),
                                        "EVPN_SOURCE_PROVENANCE_PATH": str(receipt_path)}):
                with self.assertRaisesRegex(ValueError, "archive SHA-256 prefix"):
                    provenance.source_record(root)

    def test_prepare_validates_receipt_before_docker_and_writes_private_record(self):
        source = {"commit": "a" * 40, "archiveSHA256": "b" * 64}
        reference, image_id = "test/runtime:source", "sha256:" + "c" * 64
        image = {"Id": image_id, "Os": "linux", "Architecture": "amd64"}
        toolchain = {"GOVERSION": "go1.27.3", "GOOS": "linux", "GOARCH": "amd64"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / "ovn.json"
            receipt.write_text("{}")
            env = {"EVPN_OVN_IMAGE": reference, "EVPN_OVN_IMAGE_ID": image_id,
                   "EVPN_OVN_RECEIPT_PATH": str(receipt),
                   "EVPN_OVN_RECEIPT_SHA256": provenance.digest_file(receipt)}
            with patch.dict(os.environ, env), \
                    patch.object(provenance, "source_record", return_value=source), \
                    patch.object(ovn_image, "validate_receipt", return_value=(reference, image_id)), \
                    patch.object(provenance.subprocess, "run", side_effect=lambda args, **kw:
                                 subprocess.CompletedProcess(args, 0, json.dumps(
                                     toolchain if args[0] == "go" else [image]))) as run:
                provenance.prepare(root)
                output = root / "source-build-provenance.json"
                self.assertEqual(output.stat().st_mode & 0o777, 0o600)
                self.assertEqual(json.loads(output.read_text())["source"], source)
                self.assertEqual((root / "source-head.txt").read_text(), source["commit"] + "\n")
                self.assertEqual((root / "source-status.txt").read_text(), "VERIFIED_COMMITTED_SOURCE\n")
                with self.assertRaises(FileExistsError):
                    provenance.prepare(root)
                for field, invalid in (("GOVERSION", "go1.26.0"), ("GOOS", "darwin"), ("GOARCH", "arm64")):
                    original = toolchain[field]
                    toolchain[field] = invalid
                    with self.subTest(field=field), self.assertRaisesRegex(ValueError, "toolchain"):
                        provenance.prepare(root)
                    toolchain[field] = original
                run.reset_mock()
                receipt.write_text('{"tampered": true}')
                with self.assertRaisesRegex(ValueError, "checksum"):
                    provenance.prepare(root)
                run.assert_not_called()

    def test_prepare_marks_engineering_snapshot_source_status(self):
        source = {
            "kind": "engineering-source-snapshot-v1",
            "commit": "a" * 40,
            "baseCommit": "a" * 40,
            "snapshotIdentity": "b" * 40,
            "archiveSHA256": "b" * 64,
            "archiveFormat": "tar",
            "archiveCommand": "tar -cf source.tar .",
        }
        reference, image_id = "test/runtime:source", "sha256:" + "c" * 64
        image = {"Id": image_id, "Os": "linux", "Architecture": "amd64"}
        toolchain = {"GOVERSION": "go1.27.3", "GOOS": "linux", "GOARCH": "amd64"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / "ovn.json"
            receipt.write_text("{}")
            env = {"EVPN_OVN_IMAGE": reference, "EVPN_OVN_IMAGE_ID": image_id,
                   "EVPN_OVN_RECEIPT_PATH": str(receipt),
                   "EVPN_OVN_RECEIPT_SHA256": provenance.digest_file(receipt)}
            with patch.dict(os.environ, env), \
                    patch.object(provenance, "source_record", return_value=source), \
                    patch.object(ovn_image, "validate_receipt", return_value=(reference, image_id)), \
                    patch.object(provenance.subprocess, "run", side_effect=lambda args, **kw:
                                 subprocess.CompletedProcess(args, 0, json.dumps(
                                     toolchain if args[0] == "go" else [image]))):
                provenance.prepare(root)
            self.assertEqual(
                (root / "source-status.txt").read_text(),
                "VERIFIED_ENGINEERING_SNAPSHOT_SOURCE\n",
            )

    def test_derived_rejects_wrong_lineage_and_records_exact_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            context = root / "context"
            context.mkdir()
            recipe = context / "Dockerfile"
            recipe.write_text("ARG RUNTIME_IMAGE\nFROM ${RUNTIME_IMAGE}\n")
            source = {"commit": "a" * 40}
            initial = {"source": source, "ovnBuild": {"imageID": "sha256:" + "b" * 64}}
            provenance.write_record(root / "source-build-provenance.json", initial)
            image_id = "sha256:" + "c" * 64
            reference = "test/agent:run"
            image = {"Id": image_id, "RepoTags": [reference], "RootFS": {"Layers": ["base", "child"]}}
            base = {"Id": initial["ovnBuild"]["imageID"], "RootFS": {"Layers": ["base"]}}
            with patch.object(provenance, "source_record", return_value=source), \
                    patch.object(provenance.subprocess, "run") as run:
                run.return_value.stdout = json.dumps([image, base])
                provenance.derived(root, reference, image_id, recipe, context)
                record = json.loads(next(root.glob("derived-image-*.json")).read_text())
                self.assertEqual(record["contextSHA256"], {"Dockerfile": provenance.digest_file(recipe)})
                image["RootFS"]["Layers"] = ["foreign"]
                run.return_value.stdout = json.dumps([image, base])
                with self.assertRaisesRegex(ValueError, "lineage"):
                    provenance.derived(root, reference, image_id, recipe, context)

    def test_source_runners_no_longer_require_historical_bases(self):
        for name in ("run-operator-e2e.sh", "run-operator-type2-e2e.sh",
                     "run-framework-netlink-e2e.sh", "run-framework-ovsdb-e2e.sh",
                     "run-cni-mvp-2.4b-multus.sh"):
            source = (provenance.ROOT / "tools" / name).read_text()
            with self.subTest(runner=name):
                self.assertNotIn("evpn4ovn/app:kind", source)
                self.assertNotIn("cni-24b-base", source)
                self.assertNotIn("f01f29f4", source)
                self.assertIn("record_e2e_build_inputs", source)
                self.assertIn("build_e2e_image", source)
                self.assertIn("load_e2e_image", source)
