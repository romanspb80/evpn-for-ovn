import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import tarfile
import io
import shlex
import unittest
from unittest.mock import patch
import os


path = Path(__file__).resolve().parents[1] / "vm-e2e-lab.py"
spec = importlib.util.spec_from_file_location("vm_e2e_lab", path)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)

NAME = "evpn-vm-123456abcdef"
XML = f"""<domain><name>{NAME}</name><devices>
<disk type="file" device="disk"><source file="/pool/{NAME}.img"/></disk>
<interface type="network"><source network="isolated"/></interface>
</devices></domain>"""


class DomainSafetyTests(unittest.TestCase):
    def test_vagrant_home_is_dedicated_and_persisted_without_silent_redirection(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(lab.vagrant_home(), lab.DEFAULT_VAGRANT_HOME)
        with patch.dict(os.environ, {"VAGRANT_HOME": "/supplied"}):
            self.assertEqual(lab.vagrant_home(), Path("/supplied"))
            with self.assertRaisesRegex(lab.LabError, "differs"):
                lab.vagrant_home({"vagrantHome": "/recorded"})
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(lab.vagrant_home({"vagrantHome": "/recorded"}), Path("/recorded"))

    def test_vagrant_home_preflight_rejects_missing_symlink_unsafe_mode_and_write_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            lab.verify_vagrant_home(home)
            with self.assertRaisesRegex(lab.LabError, "existing dedicated"):
                lab.verify_vagrant_home(home / "missing")
            link = home / "link"
            link.symlink_to(home, target_is_directory=True)
            with self.assertRaisesRegex(lab.LabError, "nonsymlink"):
                lab.verify_vagrant_home(link)
            with patch.object(lab.os, "geteuid", return_value=-1):
                with self.assertRaisesRegex(lab.LabError, "user-owned"):
                    lab.verify_vagrant_home(home)
            home.chmod(0o777)
            with self.assertRaisesRegex(lab.LabError, "world writable"):
                lab.verify_vagrant_home(home)
            home.chmod(0o700)
            with patch.object(lab.tempfile, "TemporaryFile", side_effect=PermissionError("blocked")):
                with self.assertRaisesRegex(lab.LabError, "write preflight"):
                    lab.verify_vagrant_home(home)

    def test_guest_exit_requires_one_receipt_and_matching_vagrant_status(self):
        token = "unique"
        for output, outer, status, inner in (
                ("EVPN_GUEST_EXIT_unique=0\n", 0, "PASS", 0),
                ("EVPN_GUEST_EXIT_unique=7\n", 7, "FAIL", 7),
                ("EVPN_GUEST_EXIT_unique=0\n", 1, "EXIT_DISAGREEMENT", 0),
                ("EVPN_GUEST_EXIT_unique=7\n", 0, "EXIT_DISAGREEMENT", 7),
                ("PASS\n", 0, "INCOMPLETE", None),
                ("EVPN_GUEST_EXIT_unique=0\nEVPN_GUEST_EXIT_unique=0\n", 0, "INCOMPLETE", None),
                ("EVPN_GUEST_EXIT_unique=256\n", 0, "INCOMPLETE", None),
                ("EVPN_GUEST_EXIT_another=0\n", 0, "INCOMPLETE", None)):
            with self.subTest(output=output, outer=outer):
                result = lab.guest_exit_status(output, token, outer)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["guestExit"], inner)

    def test_guest_exit_wrapper_preserves_shell_status_and_private_evidence(self):
        config = {"uuid": "domain"}
        def execute(directory, config, remote, **kwargs):
            return lab.subprocess.run(shlex.split(remote), text=True, capture_output=True)
        with tempfile.TemporaryDirectory() as temp, patch.object(lab, "guest_command", execute):
            directory = Path(temp)
            for command, expected in (("printf 'done\\n'; exit 0", 0),
                                      ("printf 'PASS\\n'; exit 7", 7)):
                self.assertEqual(lab.run_guest_with_exit_evidence(directory, config, command), expected)
            receipts = list((directory / "orchestration").glob("*.json"))
            self.assertEqual(len(receipts), 2)
            self.assertEqual({json.loads(p.read_text())["status"] for p in receipts}, {"PASS", "FAIL"})
            for path in (directory / "orchestration").iterdir():
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_guest_exit_timeout_and_outer_mismatch_never_become_success(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(lab.uuid, "uuid4") as identifier:
            identifier.return_value.hex = "token"
            with patch.object(lab, "guest_command", return_value=lab.subprocess.CompletedProcess(
                    [], 1, "EVPN_GUEST_EXIT_token=0\n")):
                self.assertEqual(lab.run_guest_with_exit_evidence(Path(temp), {"uuid": "domain"}, "true"), 1)
            receipt = json.loads((Path(temp) / "orchestration/run-token.json").read_text())
            self.assertEqual(receipt["status"], "EXIT_DISAGREEMENT")
        with tempfile.TemporaryDirectory() as temp, patch.object(
                lab, "guest_command", side_effect=lab.subprocess.TimeoutExpired("ssh", 1, output=b"partial")):
            self.assertEqual(lab.run_guest_with_exit_evidence(Path(temp), {"uuid": "domain"}, "true"), 1)
            receipt = json.loads(next((Path(temp) / "orchestration").glob("*.json")).read_text())
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertTrue(receipt["timedOut"])

    def test_tagged_ovn_image_requires_exact_tag_and_id(self):
        reference = "example/ovn:test"
        image_id = "sha256:" + "a" * 64
        image = {"Id": image_id, "RepoTags": [reference]}
        self.assertEqual(lab.verify_tagged_image(reference, image_id, json.dumps([image])), image)
        for changed in (
            {"Id": "sha256:" + "b" * 64, "RepoTags": [reference]},
            {"Id": image_id, "RepoTags": ["example/ovn:other"]},
            {"Id": image_id, "RepoTags": reference},
        ):
            with self.subTest(changed=changed), self.assertRaises(lab.LabError):
                lab.verify_tagged_image(reference, image_id, json.dumps([changed]))

    def test_source_archive_matches_a_reproducible_clean_commit_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            repository = Path(temp) / "repository"
            repository.mkdir()
            lab.subprocess.run(["git", "init", "-q", str(repository)], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.name", "Test"],
                check=True,
            )
            (repository / "source.txt").write_text("committed source\n")
            lab.subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "commit", "-qm", "source"],
                check=True,
            )
            commit = lab.command(["git", "rev-parse", "HEAD"], cwd=repository).strip()
            archive_bytes = lab.subprocess.run(
                ["git", "archive", "--format=tar", commit], cwd=repository,
                check=True, stdout=lab.subprocess.PIPE,
            ).stdout
            archive_path = Path(temp) / "source.tar"
            archive_path.write_bytes(archive_bytes)
            first = lab.source_archive_provenance(archive_path, repository)
            second = lab.source_archive_provenance(archive_path, repository)
        self.assertEqual(first, second)
        self.assertEqual(first["commit"], commit)
        self.assertEqual(first["archiveFormat"], "tar")
        self.assertEqual(first["archiveCommand"], f"git archive --format=tar {commit}")
        self.assertEqual(first["archiveSHA256"], hashlib.sha256(archive_bytes).hexdigest())

    def test_source_archive_rejects_dirty_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            repository = Path(temp) / "repository"
            repository.mkdir()
            lab.subprocess.run(["git", "init", "-q", str(repository)], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.name", "Test"],
                check=True,
            )
            source = repository / "source.txt"
            source.write_text("committed source\n")
            lab.subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "commit", "-qm", "source"],
                check=True,
            )
            archive_path = Path(temp) / "source.tar"
            archive_path.write_bytes(lab.subprocess.run(
                ["git", "archive", "--format=tar", "HEAD"], cwd=repository,
                check=True, stdout=lab.subprocess.PIPE,
            ).stdout)
            source.write_text("uncommitted source\n")
            with self.assertRaisesRegex(lab.LabError, "must be clean"):
                lab.source_archive_provenance(archive_path, repository)

    def test_source_archive_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            repository = Path(temp) / "repository"
            repository.mkdir()
            lab.subprocess.run(["git", "init", "-q", str(repository)], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            lab.subprocess.run(
                ["git", "-C", str(repository), "config", "user.name", "Test"],
                check=True,
            )
            source = repository / "source.txt"
            source.write_text("committed source\n")
            lab.subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
            lab.subprocess.run(
                ["git", "-C", str(repository), "commit", "-qm", "source"],
                check=True,
            )
            archive_path = Path(temp) / "source.tar"
            archive_path.write_bytes(b"not the committed archive")
            with self.assertRaisesRegex(lab.LabError, "does not match"):
                lab.source_archive_provenance(archive_path, repository)

    def test_pinned_image_requires_exact_repo_digest_and_config_id(self):
        inspected = json.dumps([{
            "Id": lab.K8GOBGP_IMAGE_ID,
            "RepoDigests": [lab.K8GOBGP_IMAGE],
        }])
        self.assertEqual(
            lab.verify_pinned_image(lab.K8GOBGP_IMAGE, lab.K8GOBGP_IMAGE_ID, inspected)["Id"],
            lab.K8GOBGP_IMAGE_ID,
        )

    def test_pinned_image_rejects_tag_only_archive_load(self):
        inspected = json.dumps([{
            "Id": lab.K8GOBGP_IMAGE_ID,
            "RepoDigests": [],
        }])
        with self.assertRaisesRegex(lab.LabError, "RepoDigest"):
            lab.verify_pinned_image(lab.K8GOBGP_IMAGE, lab.K8GOBGP_IMAGE_ID, inspected)

    def test_pinned_image_rejects_config_id_mismatch(self):
        inspected = json.dumps([{
            "Id": "sha256:" + "0" * 64,
            "RepoDigests": [lab.K8GOBGP_IMAGE],
        }])
        with self.assertRaisesRegex(lab.LabError, "config ID mismatch"):
            lab.verify_pinned_image(lab.K8GOBGP_IMAGE, lab.K8GOBGP_IMAGE_ID, inspected)

    def test_pinned_image_rejects_malformed_inspect(self):
        for inspected in ("not json", "{}", "[]", "[null]"):
            with self.subTest(inspected=inspected), self.assertRaises(lab.LabError):
                lab.verify_pinned_image(lab.K8GOBGP_IMAGE, lab.K8GOBGP_IMAGE_ID, inspected)

    def test_pinned_image_rejects_malformed_repo_digests(self):
        for digests in (None, lab.K8GOBGP_IMAGE, [None]):
            inspected = json.dumps([{"Id": lab.K8GOBGP_IMAGE_ID, "RepoDigests": digests}])
            with self.subTest(digests=digests), self.assertRaisesRegex(lab.LabError, "list of strings"):
                lab.verify_pinned_image(lab.K8GOBGP_IMAGE, lab.K8GOBGP_IMAGE_ID, inspected)

    def test_kernel_reconnect_waits_for_the_pinned_release_not_just_ssh(self):
        config = {"name": NAME, "pool": "pool", "network": "isolated",
                  "gateway": "192.168.248.1", "network_address": "192.168.248.0/24",
                  "cpus": 4, "memory": 12288, "disk": 128}
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            responses = [
                lab.subprocess.CompletedProcess([], 0, "running-kernel=5.15.0-91-generic\n"),
                lab.subprocess.CompletedProcess(
                    [], 0, "running-kernel=6.8.0-149-generic\nEVPN_GUEST_KERNEL_VERIFIED\n"),
            ]
            with (patch.object(lab, "guest_command", side_effect=responses) as guest,
                  patch.object(lab.time, "sleep") as sleep):
                lab.wait_for_inventory_kernel(directory, config, directory)
            self.assertEqual(guest.call_count, 2)
            sleep.assert_called_once_with(5)
            self.assertIn("running-kernel=5.15.0-91-generic",
                          (directory / "kernel-reconnect.log").read_text())

    def test_peerpidfd_probe_result_ignores_vagrant_warnings_and_build_output(self):
        result = {
            "operation": "getsockopt(SOL_SOCKET, SO_PEERPIDFD)",
            "socket": "AF_UNIX/SOCK_STREAM",
            "level": 1,
            "option": 77,
            "peerPidFD": 5,
            "descriptor": "anon_inode:[pidfd]",
        }
        output = (
            "[fog][WARNING] Unrecognized arguments: libvirt_ip_command\n"
            "go: downloading golang.org/x/sys v0.40.0\n"
            f"{json.dumps(result)}\n"
        )
        self.assertEqual(lab.peerpidfd_probe_result(output), result)

    def test_peerpidfd_probe_result_rejects_missing_or_ambiguous_json(self):
        with self.assertRaisesRegex(lab.LabError, "exactly one JSON result"):
            lab.peerpidfd_probe_result("Vagrant warning\nnot JSON\n")
        result = json.dumps({
            "operation": "getsockopt(SOL_SOCKET, SO_PEERPIDFD)",
        })
        with self.assertRaisesRegex(lab.LabError, "exactly one JSON result"):
            lab.peerpidfd_probe_result(f"{result}\n{result}\n")

    def test_evidence_collection_reads_root_owned_guest_artifacts(self):
        command = lab.evidence_collection_command()
        self.assertTrue(command.startswith("sudo bash -o pipefail -ec "))
        self.assertIn("cni-sec-*-evidence", command)
        self.assertIn("evpn-operator-type2-e2e", command)
        self.assertIn("framework-netlink-e2e-c4k-evidence", command)
        self.assertIn("tar -C /tmp --null -T - -cf -", command)

    def test_evidence_collection_fails_if_find_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / "find"
            fake.write_text("#!/bin/sh\nexit 1\n")
            fake.chmod(0o700)
            env = dict(os.environ, PATH=temp + os.pathsep + os.environ["PATH"])
            command = shlex.split(lab.evidence_collection_command())[1:]
            result = lab.subprocess.run(command, env=env, stdout=lab.subprocess.DEVNULL,
                                        stderr=lab.subprocess.PIPE)
            self.assertNotEqual(result.returncode, 0)

    def test_evidence_archive_checks_members_and_end_marker(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "evidence.tar"
            with tarfile.open(path, "w") as archive:
                data = b"private evidence"
                item = tarfile.TarInfo("evpn-vm-run-example/result.json")
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))
            lab.verify_evidence_archive(path)
            original = path.read_bytes()
            path.write_bytes(original[:513])
            with self.assertRaisesRegex(lab.LabError, "incomplete"):
                lab.verify_evidence_archive(path)
            path.write_bytes(original[:-512] + b"x" * 512)
            with self.assertRaisesRegex(lab.LabError, "end marker"):
                lab.verify_evidence_archive(path)

    def test_evidence_archive_rejects_empty_collection(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "empty.tar"
            with tarfile.open(path, "w"):
                pass
            with self.assertRaisesRegex(lab.LabError, "no matching run"):
                lab.verify_evidence_archive(path)

    def test_operator_result_summary_preserves_skips_and_cleanup_failure(self):
        value = {"suite": "operator-managed-type2", "profile": "uc02", "status": "FAIL",
                 "testExit": 0, "cleanupExit": 1,
                 "cases": {"setup": {"status": "PASS", "detail": "private"},
                           "cleanup": {"status": "FAIL"},
                           "route": {"status": "NOT TESTED"}}}
        summary = lab.operator_result_summary(value)
        self.assertEqual(summary["cleanupExit"], 1)
        self.assertEqual(summary["cases"],
                         {"setup": "PASS", "cleanup": "FAIL", "route": "NOT TESTED"})
        self.assertNotIn("private", json.dumps(summary))
        value["cases"]["route"]["status"] = "UNKNOWN"
        with self.assertRaisesRegex(lab.LabError, "invalid.*case"):
            lab.operator_result_summary(value)

    def test_base_box_cache_is_checked_against_the_verified_disk_fingerprint(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / lab.BOX_CACHE_PATH
            path.parent.mkdir(parents=True)
            path.write_bytes(b"verified base disk")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with patch.object(lab, "BOX_DISK_SHA256", digest):
                result = lab.verify_base_box(temp)
            self.assertEqual(result["cachedDiskSHA256"], digest)
            self.assertEqual(result["archiveSHA256"], lab.BOX_ARCHIVE_SHA256)

    def test_base_box_cache_rejects_changed_disk(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / lab.BOX_CACHE_PATH
            path.parent.mkdir(parents=True)
            path.write_bytes(b"not the verified box")
            with self.assertRaisesRegex(lab.LabError, "SHA256 mismatch"):
                lab.verify_base_box(temp)

    def test_inventory_kernel_prerequisite_pins_signed_hwe_packages_and_reboots(self):
        script = lab.inventory_kernel_install_script()
        self.assertIn("apt-get update -o APT::Update::Error-Mode=any", script)
        for package in lab.KERNEL_PACKAGES:
            self.assertIn(f"{package}={lab.KERNEL_PACKAGE_VERSION}", script)
        self.assertIn("systemd-run --unit=evpn-hwe-kernel-reboot", script)
        self.assertIn("6.8.0-149-generic", script)
        self.assertNotIn("pidfd_open", script)

    def test_vagrant_cannot_redirect_state_directory(self):
        config = {"name": NAME, "pool": "pool", "network": "isolated",
                  "gateway": "192.168.248.1", "network_address": "192.168.248.0/24",
                  "cpus": 4, "memory": 12288, "disk": 128}
        with patch.dict(os.environ, {"VAGRANT_CWD": "/foreign",
                                     "VAGRANT_DOTFILE_PATH": "/foreign/.vagrant",
                                     "VAGRANT_VAGRANTFILE": "other"}):
            env = lab.environment(config)
        for key in ("VAGRANT_CWD", "VAGRANT_DOTFILE_PATH", "VAGRANT_VAGRANTFILE"):
            self.assertNotIn(key, env)

    def test_exact_owned_disk_and_network(self):
        self.assertEqual(lab.properties(XML, NAME, "/pool", "isolated"), [f"/pool/{NAME}.img"])

    def test_foreign_disk_rejected(self):
        with self.assertRaises(lab.LabError):
            lab.properties(XML.replace(f"/pool/{NAME}.img", "/pool/foreign.img"), NAME, "/pool", "isolated")

    def test_host_filesystem_rejected(self):
        with self.assertRaises(lab.LabError):
            lab.properties(XML.replace("</devices>", "<filesystem/></devices>"), NAME, "/pool", "isolated")

    def test_foreign_network_rejected(self):
        with self.assertRaises(lab.LabError):
            lab.properties(XML, NAME, "/pool", "foreign")

    def test_missing_receipt_fails_closed(self):
        with self.assertRaises(lab.LabError):
            lab.checked_domain(Path("/does-not-exist"), {"name": NAME})

    def test_refuses_changed_vagrant_configuration(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "Vagrantfile").write_text("changed")
            with self.assertRaisesRegex(lab.LabError, "Vagrant configuration changed"):
                lab.checked_domain(directory, {"name": NAME, "uuid": "id",
                                                "disks": [], "templates": {"Vagrantfile": "bad"}})

    def test_refuses_changed_vagrant_machine_id(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            id_path = directory / ".vagrant" / "machines" / NAME / "libvirt"
            id_path.mkdir(parents=True)
            (id_path / "id").write_text("foreign")
            with patch.object(lab, "virsh") as virsh:
                with self.assertRaisesRegex(lab.LabError, "machine ID"):
                    lab.checked_domain(directory, {"name": NAME, "uuid": "expected",
                                                    "disks": [], "templates": {}})
                virsh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
