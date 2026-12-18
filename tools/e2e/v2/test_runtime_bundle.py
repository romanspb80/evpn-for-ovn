import hashlib
import io
import json
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch

import artifacts
import runtime_bundle as bundle


class RuntimeBundleTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.speaker = self.root / "speaker"
        self.cli = self.root / "cli"
        self.directory = self.root / "bundle"
        for path, data in ((self.speaker, b"speaker fixture"), (self.cli, b"cli fixture")):
            path.write_bytes(data)
            path.chmod(0o700)
        for name, path in (("APPROVED_GOBGPD_SHA256", self.speaker), ("APPROVED_GOBGP_SHA256", self.cli)):
            override = patch.object(artifacts, name, hashlib.sha256(path.read_bytes()).hexdigest())
            override.start()
            self.addCleanup(override.stop)

    def create(self):
        return bundle.create(self.directory, self.speaker, self.cli)

    def test_round_trip_and_portability(self):
        expected = self.create()
        moved = self.root / "moved"
        self.directory.rename(moved)
        self.assertEqual(bundle.verify(moved), expected)
        self.assertEqual((moved / "gobgpd").read_bytes(), self.speaker.read_bytes())
        self.assertEqual((moved / "gobgp").read_bytes(), self.cli.read_bytes())
        self.assertEqual(expected["frrDigest"], "sha256:" + artifacts.APPROVED_FRR_DIGEST)

    def test_wrong_input_rejected_before_creation(self):
        self.speaker.write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            self.create()
        self.assertFalse(self.directory.exists())

    def test_existing_directory_never_replaced(self):
        self.create()
        with self.assertRaises(ValueError):
            self.create()
        bundle.verify(self.directory)

    def test_changed_binary_and_self_consistent_manifest_rejected(self):
        self.create()
        target = self.directory / "gobgp"
        target.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)
        manifest = self.directory / bundle.MANIFEST
        data = json.loads(manifest.read_text())
        data["files"]["gobgp"] = hashlib.sha256(target.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)

    def test_symlink_input_rejected(self):
        link = self.root / "link"
        link.symlink_to(self.speaker)
        with self.assertRaises(ValueError):
            bundle.create(self.directory, link, self.cli)
        self.assertFalse(self.directory.exists())

    def test_symlink_output_binary_rejected(self):
        self.create()
        target = self.directory / "gobgp"
        target.unlink()
        target.symlink_to(self.cli)
        with self.assertRaises((ValueError, OSError)):
            bundle.verify(self.directory)

    def test_extra_or_missing_file_rejected(self):
        self.create()
        extra = self.directory / "extra"
        extra.touch()
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)
        extra.unlink()
        (self.directory / "gobgp").unlink()
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)

    def test_unsafe_permissions_rejected(self):
        self.create()
        (self.directory / bundle.MANIFEST).chmod(0o644)
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)
        (self.directory / bundle.MANIFEST).chmod(0o600)
        self.directory.chmod(0o755)
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)

    def test_copy_failure_never_publishes_manifest(self):
        with patch.object(bundle, "copy_binary", side_effect=OSError("injected copy failure")):
            with self.assertRaises(OSError):
                self.create()
        self.assertFalse((self.directory / bundle.MANIFEST).exists())
        with self.assertRaises(ValueError):
            bundle.verify(self.directory)

    def test_historical_bundle_requires_explicit_selection(self):
        for name, path in (("HISTORICAL_GOBGPD_SHA256", self.speaker),
                           ("HISTORICAL_GOBGP_SHA256", self.cli)):
            override = patch.object(artifacts, name, hashlib.sha256(path.read_bytes()).hexdigest())
            override.start()
            self.addCleanup(override.stop)
        historical = artifacts.HISTORICAL_STANDALONE_RUNTIME_BASELINE_ID
        bundle.create(self.directory, self.speaker, self.cli, historical)
        with self.assertRaisesRegex(ValueError, "selected pinned baseline"):
            bundle.verify(self.directory)
        self.assertEqual(bundle.verify(self.directory, historical)["baselineID"], historical)

    def test_unknown_baseline_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown runtime baseline"):
            bundle.expected_manifest("unknown")

    def release_fixture(self, extra=None, omit=None, changed=None):
        archive = self.root / "release.tar.gz"
        sizes = {}
        with tarfile.open(archive, "w:gz") as package:
            for name, source in (("gobgpd", self.speaker), ("gobgp", self.cli)):
                content = source.read_bytes()
                sizes[name] = len(content)
                if name == omit:
                    continue
                if name == changed:
                    content = b"x" * len(content)
                member = tarfile.TarInfo(name)
                member.size = len(content)
                package.addfile(member, io.BytesIO(content))
            if extra:
                member, content = extra
                package.addfile(member, io.BytesIO(content) if content else None)
        archive_bytes = archive.read_bytes()
        digest = hashlib.sha256(archive_bytes).hexdigest()
        manifest = (f"{digest}  {bundle.RELEASE_ARCHIVE}\n").encode()
        for name, value in (
                ("RELEASE_ARCHIVE_SHA256", digest),
                ("RELEASE_ARCHIVE_SIZE", len(archive_bytes)),
                ("RELEASE_BINARY_SIZES", sizes),
                ("RELEASE_CHECKSUMS_SHA256", hashlib.sha256(manifest).hexdigest()),
                ("RELEASE_CHECKSUMS_SIZE", len(manifest))):
            override = patch.object(bundle, name, value)
            override.start()
            self.addCleanup(override.stop)
        return archive, manifest

    def test_acquire_cached_archive_no_network(self):
        archive, _ = self.release_fixture()
        with patch.object(bundle, "download_release_asset") as download:
            result = bundle.acquire(self.directory, archive)
        download.assert_not_called()
        self.assertEqual(result, bundle.verify(self.directory))
        self.assertEqual(result["baselineID"], artifacts.STANDALONE_RUNTIME_BASELINE_ID)
        self.assertEqual(archive.parent, self.root)

    def test_acquire_online_checks_manifest_archive_and_binaries(self):
        archive, manifest = self.release_fixture()
        data = {bundle.RELEASE_ARCHIVE: archive.read_bytes(), bundle.RELEASE_CHECKSUMS: manifest}

        def download(name, path, size):
            self.assertEqual(size, len(data[name]))
            path.write_bytes(data[name])

        with patch.object(bundle, "download_release_asset", side_effect=download) as fetch:
            bundle.acquire(self.directory)
        self.assertEqual([call.args[0] for call in fetch.call_args_list],
                         [bundle.RELEASE_CHECKSUMS, bundle.RELEASE_ARCHIVE])
        self.assertEqual(bundle.verify(self.directory)["files"],
                         bundle.expected_manifest()["files"])

    def test_acquire_wrong_archive_digest_rejected_without_output(self):
        archive, _ = self.release_fixture()
        with patch.object(bundle, "RELEASE_ARCHIVE_SHA256", "0" * 64):
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())

    def test_acquire_wrong_published_checksum_stops_before_archive(self):
        _, good = self.release_fixture()
        bad = b"0" * 64 + good[64:]
        with patch.object(bundle, "RELEASE_CHECKSUMS_SHA256", hashlib.sha256(bad).hexdigest()):
            with patch.object(bundle, "download_release_asset",
                              side_effect=lambda name, path, size: path.write_bytes(bad)) as fetch:
                with self.assertRaisesRegex(ValueError, "published checksum"):
                    bundle.acquire(self.directory)
        self.assertEqual(fetch.call_count, 1)
        self.assertFalse(self.directory.exists())

    def test_acquire_wrong_binary_rejected_even_with_matching_archive_hash(self):
        archive, _ = self.release_fixture(changed="gobgp")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())

    def test_acquire_missing_binary_rejected(self):
        archive, _ = self.release_fixture(omit="gobgp")
        with self.assertRaisesRegex(ValueError, "both pinned binaries"):
            bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())

    def test_acquire_unsafe_archive_path_rejected(self):
        member = tarfile.TarInfo("../escape")
        member.size = 1
        archive, _ = self.release_fixture(extra=(member, b"x"))
        with self.assertRaisesRegex(ValueError, "unsafe"):
            bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())
        self.assertFalse((self.root / "escape").exists())

    def test_acquire_duplicate_binary_rejected(self):
        member = tarfile.TarInfo("nested/gobgpd")
        content = self.speaker.read_bytes()
        member.size = len(content)
        archive, _ = self.release_fixture(extra=(member, content))
        with self.assertRaisesRegex(ValueError, "unexpected release binary member"):
            bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())

    def test_acquire_symlink_binary_rejected(self):
        member = tarfile.TarInfo("gobgpd")
        member.type = tarfile.SYMTYPE
        member.linkname = "/etc/passwd"
        archive, _ = self.release_fixture(omit="gobgpd", extra=(member, b""))
        with self.assertRaisesRegex(ValueError, "unexpected release binary member"):
            bundle.acquire(self.directory, archive)
        self.assertFalse(self.directory.exists())

    def test_acquire_bad_manifest_digest_stops_before_archive(self):
        _, good = self.release_fixture()
        with patch.object(bundle, "RELEASE_CHECKSUMS_SHA256", "0" * 64):
            with patch.object(bundle, "download_release_asset",
                              side_effect=lambda name, path, size: path.write_bytes(good)) as fetch:
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    bundle.acquire(self.directory)
        self.assertEqual(fetch.call_count, 1)
        self.assertFalse(self.directory.exists())

    def test_download_uses_pinned_https_release(self):
        destination = self.root / "download"
        with patch.object(bundle.subprocess, "run") as run:
            bundle.download_release_asset(bundle.RELEASE_ARCHIVE, destination,
                                          bundle.RELEASE_ARCHIVE_SIZE)
        command = run.call_args.args[0]
        self.assertEqual(command[-1],
                         f"https://github.com/osrg/gobgp/releases/download/{bundle.RELEASE_TAG}/{bundle.RELEASE_ARCHIVE}")
        self.assertEqual(command[command.index("--proto") + 1], "=https")
        self.assertEqual(command[command.index("--proto-redir") + 1], "=https")
        self.assertEqual(command[command.index("--max-filesize") + 1],
                         str(bundle.RELEASE_ARCHIVE_SIZE))
        self.assertTrue(run.call_args.kwargs["check"])

    def test_acquire_existing_directory_never_replaced(self):
        self.directory.mkdir(mode=0o700)
        with patch.object(bundle, "download_release_asset") as download:
            with self.assertRaisesRegex(ValueError, "refusing existing"):
                bundle.acquire(self.directory)
        download.assert_not_called()
        self.assertEqual(list(self.directory.iterdir()), [])

if __name__ == "__main__":
    unittest.main()
