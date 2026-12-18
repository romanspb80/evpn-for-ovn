"""Verify builder inputs and handoff without invoking Docker."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_ovn_image as builder


class SourceImageBuildTests(unittest.TestCase):
    @staticmethod
    def archive_bytes():
        payload = b"exact committed archive"
        dockerfile = b"FROM scratch\n"
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            info = tarfile.TarInfo(name="testdata/source.txt")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
            dockerfile_info = tarfile.TarInfo(name="deploy/kind/Dockerfile.ovn-ovs")
            dockerfile_info.size = len(dockerfile)
            archive.addfile(dockerfile_info, io.BytesIO(dockerfile))
        return stream.getvalue(), payload

    def build_case(self, *, git=False, changed_archive=False, retagged=False, fail_build=False):
        image_id = "sha256:" + "b" * 64
        reference = "test/ovn:source"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source_tree = root / "source"
            source_tree.mkdir()
            if git:
                (source_tree / ".git").mkdir()
            archive = root / "source.tar"
            data, payload = self.archive_bytes()
            archive.write_bytes((b"x" + data[1:]) if changed_archive else data)
            source = {"commit": "a" * 40, "archiveSHA256": hashlib.sha256(data).hexdigest()}
            receipt = root / "receipt.json"
            calls = []

            def execute(args, **kwargs):
                calls.append(args)
                if args[:2] == ["git", "archive"]:
                    kwargs["stdout"].write(data)
                    return subprocess.CompletedProcess(args, 0)
                if args[:2] == ["docker", "build"]:
                    self.assertNotIn("stdin", kwargs)
                    context = Path(args[-1])
                    self.assertTrue(context.is_dir())
                    self.assertEqual((context / "testdata" / "source.txt").read_bytes(), payload)
                    if fail_build:
                        raise subprocess.CalledProcessError(1, args)
                    Path(args[args.index("--iidfile") + 1]).write_text(image_id)
                    return subprocess.CompletedProcess(args, 0)
                if args[:3] == ["docker", "image", "inspect"]:
                    if "--format" in args:
                        return subprocess.CompletedProcess(
                            args, 0, ("sha256:" + "c" * 64 if retagged else image_id) + "\n")
                    return subprocess.CompletedProcess(args, 1, stderr=b"No such image")
                self.fail(f"unexpected command: {args}")

            with patch.object(builder, "ROOT", source_tree), \
                    patch.object(builder.build_provenance, "source_record", return_value=source), \
                    patch.object(builder.subprocess, "run", side_effect=execute), \
                    patch.dict(os.environ, {"EVPN_SOURCE_ARCHIVE_PATH": str(archive)}):
                if changed_archive or retagged:
                    with self.assertRaisesRegex(ValueError, "changed|builder identity"):
                        builder.build(reference, "26.09.0", receipt, no_cache=True)
                    self.assertFalse(receipt.exists())
                elif fail_build:
                    with self.assertRaises(subprocess.CalledProcessError):
                        builder.build(reference, "26.09.0", receipt, no_cache=True)
                    self.assertFalse(receipt.exists())
                else:
                    result = builder.build(reference, "26.09.0", receipt, no_cache=True)
                    self.assertEqual(result["imageID"], image_id)
                    self.assertEqual(result["projectArchiveSHA256"], source["archiveSHA256"])
                    self.assertEqual(json.loads(receipt.read_text()), result)
                    self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
                    command = next(call for call in calls if call[:2] == ["docker", "build"])
                    self.assertIn("--no-cache", command)
                    self.assertIn("--pull", command)
                    self.assertIn("--platform", command)
                    self.assertIn("linux/amd64", command)
            if changed_archive:
                self.assertFalse(any(call[:2] == ["docker", "build"] for call in calls))
            self.assertEqual(any(call[:2] == ["git", "archive"] for call in calls), git)

    def test_builds_exact_archive_without_git(self):
        self.build_case()

    def test_builds_exact_committed_git_archive(self):
        self.build_case(git=True)

    def test_changed_archive_never_reaches_docker_build(self):
        self.build_case(changed_archive=True)

    def test_retag_does_not_attest_a_different_image(self):
        self.build_case(retagged=True)

    def test_failed_build_does_not_issue_a_receipt(self):
        self.build_case(fail_build=True)

    def test_extract_rejects_duplicate_member_paths(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            first = tarfile.TarInfo(name="dup/file.txt")
            first.size = 1
            archive.addfile(first, io.BytesIO(b"a"))
            second = tarfile.TarInfo(name="dup/file.txt")
            second.size = 1
            archive.addfile(second, io.BytesIO(b"b"))
        stream.seek(0)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "duplicate member path"):
                builder.extract_verified_context(stream, Path(directory))

    def test_extract_rejects_symlink_entries(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            link = tarfile.TarInfo(name="bad-link")
            link.type = tarfile.SYMTYPE
            link.linkname = "target"
            archive.addfile(link)
        stream.seek(0)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "uses link entry"):
                builder.extract_verified_context(stream, Path(directory))


    def test_real_git_archive_builds_both_targets(self):
        # Use actual git archive output, not a synthetic tar without the
        # global commit comment. Only Docker is mocked.
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            repo = base / "repo"
            repo.mkdir()
            recipe = repo / "deploy/kind/Dockerfile.ovn-ovs"
            recipe.parent.mkdir(parents=True)
            recipe.write_text("FROM scratch AS ovn-ovs\n")
            (repo / "payload").write_bytes(b"committed source")
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test",
                            "-c", "user.email=test@example.invalid", "-c",
                            "commit.gpgsign=false", "commit", "-qm", "fixture"], check=True)
            commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            archive = base / "source.tar"
            archive.write_bytes(subprocess.check_output(["git", "-C", str(repo), "archive", "--format=tar", commit]))
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            source = base / "source"
            source.mkdir()
            with archive.open("rb") as stream:
                builder.extract_verified_context(stream, source, expected_commit=commit)
            provenance = base / "source.json"
            provenance.write_text(json.dumps({"commit": commit, "archiveSHA256": digest,
                "archiveFormat": "tar", "archiveCommand": f"git archive --format=tar {commit}"}))
            real_run = subprocess.run
            image_id = "sha256:" + "b" * 64
            reference = "test/ovn:source"
            calls = []

            def docker_only(args, **kwargs):
                if args[0] != "docker":
                    return real_run(args, **kwargs)
                if args[:2] == ["docker", "build"]:
                    context = Path(args[-1])
                    self.assertEqual((context / "payload").read_bytes(), b"committed source")
                    self.assertEqual((context / "deploy/kind/Dockerfile.ovn-ovs").read_bytes(), recipe.read_bytes())
                    self.assertFalse((context / ".git").exists())
                    calls.append("infrastructure" if "--target" in args else "combined")
                    Path(args[args.index("--iidfile") + 1]).write_text(image_id)
                    return subprocess.CompletedProcess(args, 0)
                if args[:3] == ["docker", "image", "inspect"]:
                    if "--format" in args:
                        return subprocess.CompletedProcess(args, 0, stdout=image_id + "\n")
                    return subprocess.CompletedProcess(args, 1, stderr=b"No such image")
                self.fail(f"unexpected Docker command: {args}")

            with patch.dict(os.environ, {"EVPN_SOURCE_ARCHIVE_PATH": str(archive),
                                        "EVPN_SOURCE_PROVENANCE_PATH": str(provenance)}), \
                    patch.object(builder.subprocess, "run", side_effect=docker_only):
                for name, root in (("git", repo), ("archive", source)):
                    with patch.object(builder, "ROOT", root):
                        combined = builder.build(reference, "26.09.0", base / (name + "-combined.json"))
                        infra = builder.build_infrastructure_only(reference, base / (name + "-infra.json"))
                        self.assertEqual(combined["projectCommit"], commit)
                        self.assertEqual(combined["projectArchiveSHA256"], digest)
                        self.assertEqual(infra["originalProjectCommit"], commit)
                        self.assertEqual(infra["originalProjectArchiveSHA256"], digest)
            self.assertEqual(calls, ["combined", "infrastructure"] * 2)

    def test_extract_rejects_unexpected_pax_metadata(self):
        commit = "a" * 40
        cases = (
            ({"comment": "b" * 40}, {}, commit),
            ({"comment": commit}, {}, None),
            ({"comment": commit, "path": "override"}, {}, commit),
            ({"comment": commit}, {"path": "override"}, commit),
            ({"comment": commit}, {"comment": "b" * 40}, commit),
            ({}, {"comment": commit}, commit),
        )
        for global_pax, member_pax, expected in cases:
            with self.subTest(global_pax=global_pax, member_pax=member_pax, expected=expected):
                stream = io.BytesIO()
                with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT,
                                  pax_headers=global_pax) as archive:
                    member = tarfile.TarInfo("payload")
                    member.size = 1
                    member.pax_headers = member_pax
                    archive.addfile(member, io.BytesIO(b"x"))
                stream.seek(0)
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaisesRegex(ValueError, "unsupported .*PAX metadata"):
                        builder.extract_verified_context(stream, Path(directory), expected_commit=expected)
                    self.assertEqual(list(Path(directory).iterdir()), [])
