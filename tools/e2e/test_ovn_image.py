import os
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_ovn_image
import ovn_image

ROOT = Path(__file__).resolve().parents[2]
REF = "evpn4ovn/ovn-ovs:source-test"
IMAGE_ID = "sha256:" + "a" * 64


def image_archive(path, config, tags):
    with tarfile.open(path, "w") as archive:
        manifest = json.dumps([{"Config": "config.json", "RepoTags": tags, "Layers": []}]).encode()
        for name, data in (("manifest.json", manifest), ("config.json", config)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


class ImageSelectionTests(unittest.TestCase):
    def test_archive_rejects_retargeted_tag_and_bad_config(self):
        config = b'{"architecture":"amd64"}'
        image_id = "sha256:" + hashlib.sha256(config).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "image.tar"
            image_archive(path, config, [REF])
            ovn_image.verify_image_archive(path, REF, image_id)
            with self.assertRaisesRegex(ValueError, "digest"):
                ovn_image.verify_image_archive(path, REF, IMAGE_ID)
            image_archive(path, config, ["other:tag"])
            with self.assertRaisesRegex(ValueError, "tag"):
                ovn_image.verify_image_archive(path, REF, image_id)

    def test_kind_load_verifies_each_node_and_stops_before_load_on_retarget(self):
        config = b'{"architecture":"amd64"}'
        image_id = "sha256:" + hashlib.sha256(config).hexdigest()
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            if args[:3] == ["docker", "image", "save"]:
                image_archive(Path(args[4]), config, [REF])
            if args[:2] == ["docker", "exec"]:
                return subprocess.CompletedProcess(args, 0, json.dumps({"status": {"id": image_id}}))
            return subprocess.CompletedProcess(args, 0)

        with patch.object(ovn_image.subprocess, "run", side_effect=fake_run):
            result = ovn_image.load_kind_image(REF, image_id, "cluster", ["node1", "node2"])
            self.assertEqual(result["nodes"], {"node1": image_id, "node2": image_id})
            self.assertEqual(calls[1][0:3], ["kind", "load", "image-archive"])
            calls.clear()
            with self.assertRaisesRegex(ValueError, "digest"):
                ovn_image.load_kind_image(REF, IMAGE_ID, "cluster", ["node1"])
            self.assertEqual(len(calls), 1)

    def test_kind_load_rejects_wrong_node_identity(self):
        config = b'{"architecture":"amd64"}'
        image_id = "sha256:" + hashlib.sha256(config).hexdigest()

        def fake_run(args, **kwargs):
            if args[:3] == ["docker", "image", "save"]:
                image_archive(Path(args[4]), config, [REF])
            return subprocess.CompletedProcess(args, 0, json.dumps({"status": {"id": IMAGE_ID}}))

        with patch.object(ovn_image.subprocess, "run", side_effect=fake_run), \
                self.assertRaisesRegex(ValueError, "identity mismatch"):
            ovn_image.load_kind_image(REF, image_id, "cluster", ["node1"])

    def test_kind_load_waits_only_for_missing_cri_image_and_keeps_retry_evidence(self):
        config = b'{"architecture":"amd64"}'
        image_id = "sha256:" + hashlib.sha256(config).hexdigest()
        for scenario in ("published", "missing", "wrong-id", "transport"):
            attempts = []
            def fake_run(args, **kwargs):
                if args[:3] == ["docker", "image", "save"]:
                    image_archive(Path(args[4]), config, [REF])
                if args[:2] == ["docker", "exec"]:
                    attempts.append(args)
                    if scenario == "published" and len(attempts) > 1:
                        return subprocess.CompletedProcess(args, 0, json.dumps({"status": {"id": image_id}}))
                    if scenario == "wrong-id":
                        return subprocess.CompletedProcess(args, 0, json.dumps({"status": {"id": IMAGE_ID}}))
                    raise subprocess.CalledProcessError(
                        1, args, stderr="no such image" if scenario != "transport" else "connection refused")
                return subprocess.CompletedProcess(args, 0)
            with self.subTest(scenario=scenario), \
                    patch.object(ovn_image.subprocess, "run", side_effect=fake_run), \
                    patch.object(ovn_image.time, "sleep"), \
                    patch.object(ovn_image.sys, "stderr", io.StringIO()):
                if scenario == "published":
                    proof = ovn_image.load_kind_image(REF, image_id, "cluster", ["node1"])
                    self.assertEqual(proof["nodes"], {"node1": image_id})
                    self.assertEqual(proof["inspectionRetries"]["node1"], [
                        {"attempt": 1, "exit": 1, "stderr": "no such image"}])
                    self.assertEqual(len(attempts), 2)
                else:
                    with self.assertRaises(ValueError):
                        ovn_image.load_kind_image(REF, image_id, "cluster", ["node1"])
                    self.assertEqual(len(attempts), 30 if scenario == "missing" else 1)

    def test_kind_load_propagates_node_inspection_failure(self):
        config = b'{"architecture":"amd64"}'
        image_id = "sha256:" + hashlib.sha256(config).hexdigest()

        def fake_run(args, **kwargs):
            if args[:3] == ["docker", "image", "save"]:
                image_archive(Path(args[4]), config, [REF])
            if args[:2] == ["docker", "exec"]:
                raise subprocess.CalledProcessError(1, args, stderr="image not found")
            return subprocess.CompletedProcess(args, 0)

        with patch.object(ovn_image.subprocess, "run", side_effect=fake_run), \
                self.assertRaisesRegex(ValueError, "image not found"):
            ovn_image.load_kind_image(REF, image_id, "cluster", ["node1"])

    def test_cli_writes_evidence_and_refuses_existing_file(self):
        image_id = IMAGE_ID
        expected = {"reference": REF, "imageID": image_id, "nodes": {"node1": image_id}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "identity.json"
            args = ["ovn_image.py", "--reference", REF, "--image-id", image_id,
                    "--cluster", "cluster", "--evidence", str(path), "node1"]
            with patch.object(sys, "argv", args), \
                    patch.object(ovn_image, "load_kind_image", return_value=expected) as load:
                ovn_image.main()
                self.assertEqual(json.loads(path.read_text()), expected)
                load.assert_called_once_with(REF, image_id, "cluster", ["node1"])
                with self.assertRaises(FileExistsError):
                    ovn_image.main()
                self.assertEqual(load.call_count, 1)

    def test_shell_runners_use_verified_ovn_transfer(self):
        for name in ("run-operator-e2e.sh", "run-cni-mvp-2.4b-multus.sh",
                     "run-framework-netlink-e2e.sh", "run-framework-ovsdb-e2e.sh",
                     "run-operator-type2-e2e.sh"):
            source = (ROOT / "tools" / name).read_text()
            with self.subTest(runner=name):
                self.assertIn("\nload_ovn_kind_image\n", source)
                self.assertFalse(any("kind load docker-image" in line and "${OVN_IMAGE}" in line
                                     for line in source.splitlines()))

    def test_only_supported_ovn_version_is_available(self):
        self.assertEqual(set(build_ovn_image.VERSIONS), {"26.09.0"})
        with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(ValueError, "unsupported OVN version"):
            build_ovn_image.build(REF, "26.03.1", Path(temp) / "receipt.json")

    def test_legacy_and_explicit_selection(self):
        self.assertEqual(ovn_image.selection({}), (ovn_image.LEGACY_REFERENCE, ovn_image.LEGACY_ID))
        self.assertEqual(ovn_image.selection({"EVPN_OVN_IMAGE": REF, "EVPN_OVN_IMAGE_ID": IMAGE_ID}),
                         (REF, IMAGE_ID))

    def test_rejects_missing_or_malformed_selection(self):
        for env in (
            {"EVPN_OVN_IMAGE": REF}, {"EVPN_OVN_IMAGE_ID": IMAGE_ID},
            {"EVPN_OVN_IMAGE": "", "EVPN_OVN_IMAGE_ID": IMAGE_ID},
            {"EVPN_OVN_IMAGE": None, "EVPN_OVN_IMAGE_ID": None},
            {"EVPN_OVN_IMAGE": REF, "EVPN_OVN_IMAGE_ID": "sha256:abc"},
            {"EVPN_OVN_IMAGE": "image:tag\nFROM other", "EVPN_OVN_IMAGE_ID": IMAGE_ID},
        ):
            with self.subTest(env=env), self.assertRaises(ValueError):
                ovn_image.selection(env)

    def test_receipt_must_match_source(self):
        source = {"commit": "b" * 40, "archiveSHA256": "c" * 64}
        receipt = {"reference": REF, "imageID": IMAGE_ID, "projectCommit": source["commit"],
                   "projectArchiveSHA256": source["archiveSHA256"], "ovnVersion": "26.09.0",
                   "ovnSource": dict(ovn_image.VERSIONS["26.09.0"]), "ovsVersion": "4.0.0",
                   "ovsCommit": ovn_image.OVS_COMMIT, "ovsArchiveSHA256": ovn_image.OVS_ARCHIVE_SHA256,
                   "debianBaseDigest": ovn_image.DEBIAN_BASE_DIGEST, "debianSnapshot": "20261022T000000Z",
                   "goVersion": "1.27.3", "dockerfile": "deploy/kind/Dockerfile.ovn-ovs",
                   "buildArgs": {"OVN_VERSION": "26.09.0", "BUILD_JOBS": "4"}, "noCache": True}
        self.assertEqual(ovn_image.validate_receipt(receipt, source), (REF, IMAGE_ID))
        for field in receipt:
            altered = dict(receipt)
            altered[field] = None
            with self.subTest(field=field), self.assertRaises(ValueError):
                ovn_image.validate_receipt(altered, source)
        altered = dict(receipt, ovnSource=dict(receipt["ovnSource"], commit="d" * 40))
        with self.assertRaises(ValueError):
            ovn_image.validate_receipt(altered, source)

    def test_shell_and_python_agree(self):
        command = (
            'source tools/lib/ovn-image-selection.sh; select_ovn_image || exit; '
            'printf "%s\\n%s\\n" "$OVN_IMAGE" "$OVN_ID"'
        )
        for values in ({}, {"EVPN_OVN_IMAGE": REF, "EVPN_OVN_IMAGE_ID": IMAGE_ID},
                       {"EVPN_OVN_IMAGE": REF},
                       {"EVPN_OVN_IMAGE": REF, "EVPN_OVN_IMAGE_ID": "invalid"}):
            env = {key: value for key, value in os.environ.items()
                   if key not in ("EVPN_OVN_IMAGE", "EVPN_OVN_IMAGE_ID")}
            result = subprocess.run(["bash", "-c", command], cwd=ROOT, env={**env, **values},
                                    text=True, capture_output=True)
            try:
                expected = ovn_image.selection(values)
            except ValueError:
                self.assertNotEqual(result.returncode, 0)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), list(expected))

    def test_build_records_committed_archive_and_image_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            repository = Path(temp)
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.email",
                            "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(repository), "config", "user.name", "Test"], check=True)
            (repository / "input").write_text("committed")
            subprocess.run(["git", "-C", str(repository), "add", "input"], check=True)
            subprocess.run(["git", "-C", str(repository), "commit", "-qm", "source"], check=True)
            docker = repository / "docker"
            docker.write_text(
                "#!/bin/sh\n"
                "if [ \"$1\" = image ] && [ \"$#\" = 3 ]; then echo 'No such image' >&2; exit 1; fi\n"
                f"if [ \"$1\" = image ]; then echo '{IMAGE_ID}'; exit 0; fi\n"
                "if [ \"$1\" = build ]; then printf '%s\\n' \"$@\" > build-args; "
                f"while [ \"$#\" -gt 0 ]; do if [ \"$1\" = --iidfile ]; then echo '{IMAGE_ID}' > \"$2\"; fi; shift; done; "
                "cat >/dev/null; exit 0; fi\n"
                "exit 1\n"
            )
            docker.chmod(0o700)
            (repository / ".gitignore").write_text("/docker\n/.gitignore\n/build-args\n")
            with tempfile.TemporaryDirectory() as output, \
                    patch.object(build_ovn_image, "ROOT", repository), \
                    patch.dict(os.environ, {"PATH": f"{repository}:{os.environ['PATH']}"}):
                receipt = build_ovn_image.build(REF, "26.09.0", Path(output) / "receipt.json")
                self.assertEqual(receipt["reference"], REF)
                self.assertEqual(receipt["imageID"], IMAGE_ID)
                self.assertEqual(receipt["ovnVersion"], "26.09.0")
                self.assertEqual(receipt["buildArgs"], {"OVN_VERSION": "26.09.0", "BUILD_JOBS": "4"})
                self.assertFalse(receipt["noCache"])
                self.assertNotIn("--no-cache", (repository / "build-args").read_text().splitlines())
                self.assertEqual(len(receipt["projectArchiveSHA256"]), 64)
                clean_receipt = build_ovn_image.build(
                    REF, "26.09.0", Path(output) / "clean-receipt.json", no_cache=True)
                self.assertTrue(clean_receipt["noCache"])
                args = (repository / "build-args").read_text().splitlines()
                self.assertIn("--no-cache", args)
                self.assertIn("--pull", args)
