import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from infrastructure import kubernetes_inputs as k


class KubernetesInputTests(unittest.TestCase):
    def image(self, pin=k.KIND):
        return {"Id": pin.image_id, "Os": "linux", "Architecture": "amd64",
                "RepoDigests": [k.repo_digest(pin.reference)], "Size": 1024}

    def test_exact_pins_and_platform(self):
        for pin in (k.KIND, k.PROVIDER, k.FRR):
            image = self.image(pin)
            self.assertEqual(k.validate_image(json.dumps([image]), pin)["imageID"], pin.image_id)
            for field, wrong in (("Id", "sha256:" + "a"*64), ("Os", "windows"),
                                 ("Architecture", "arm64"), ("RepoDigests", []), ("Size", True)):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    k.validate_image(json.dumps([dict(image, **{field: wrong})]), pin)

    def test_file_rejects_tamper_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"file"
            p.write_bytes(b"valid")
            digest = k.sha256(p)
            k.verify_file(p, digest)
            p.write_bytes(b"changed")
            with self.assertRaises(ValueError): k.verify_file(p, digest)
            link = Path(d)/"link"
            link.symlink_to(p)
            with self.assertRaises(ValueError): k.sha256(link)

    def test_pull_only_when_exact_reference_missing(self):
        for missing in (False, True):
            calls = []
            def command(*args, **kw):
                calls.append(args)
                if len(calls) == 1 and missing:
                    return SimpleNamespace(returncode=1, stdout="", stderr="Error: No such image")
                return SimpleNamespace(returncode=0, stdout=json.dumps([self.image()]))
            with patch.object(k, "check_free", return_value=k.MIN_FREE):
                k.prepare_image(k.KIND, Path("/unused"), command)
            self.assertEqual(any(c[:2] == ("docker", "pull") for c in calls), missing)
            if missing: self.assertIn(("docker", "pull", "--platform", "linux/amd64", k.KIND.reference), calls)

    def test_extraction_never_starts_and_removes_only_exact_id(self):
        for valid in (True, False):
            calls = []
            cid = "a"*64
            owner = None
            def command(*args, **kw):
                nonlocal owner
                calls.append(args)
                if args[:3] == ("docker", "image", "inspect"):
                    raw = [self.image()]
                elif args[:2] == ("docker", "create"):
                    owner = args[3]
                    return SimpleNamespace(stdout=cid)
                elif args[:2] == ("docker", "inspect"):
                    raw = [{"Id":cid, "Image":k.KIND.image_id, "Name":"/"+owner,
                            "Config":{"Labels":{"evpn.e2e.owner":owner if valid else "foreign"}},
                            "State":{"Status":"created","Running":False}}]
                else:
                    if args[:2] == ("docker", "cp"): Path(args[-1]).write_bytes(b"binary")
                    raw = []
                return SimpleNamespace(stdout=json.dumps(raw))
            with tempfile.TemporaryDirectory() as d, patch.object(k, "verify_file"):
                if valid:
                    k.extract_binary(k.KIND, Path(d)/"ctr", command)
                    self.assertIn(("docker", "rm", cid), calls)
                else:
                    with self.assertRaises(ValueError): k.extract_binary(k.KIND, Path(d)/"ctr", command)
                    self.assertFalse(any(c[:2] in (("docker","cp"),("docker","rm")) for c in calls))
            self.assertRegex(owner, r"^evpn-kubernetes-input-[0-9a-f]{32}$")
            create = next(c for c in calls if c[:2] == ("docker", "create"))
            self.assertEqual(create[create.index("--label") + 1], "evpn.e2e.owner=" + owner)
            self.assertFalse(any(c[:2] == ("docker","start") for c in calls))

    def test_disk_floor_remains_80_gib(self):
        with patch.object(k.shutil, "disk_usage", return_value=SimpleNamespace(free=k.MIN_FREE-1)):
            with self.assertRaises(ValueError): k.check_free("/")

    def test_prepared_input_is_rechecked_not_trusted_from_receipt(self):
        def command(*args, **kw):
            ref = args[-1]
            for pin in (k.KIND, k.PROVIDER, k.FRR):
                if ref == pin.reference:
                    return SimpleNamespace(stdout=json.dumps([self.image(pin)]))
            return SimpleNamespace(stdout=json.dumps([{"Id":k.OVN_ID,"Os":"linux","Architecture":"amd64"}]))
        with tempfile.TemporaryDirectory() as d, patch.object(k, "check_free", return_value=k.MIN_FREE):
            root = Path(d)
            for n in ("ctr","gobgpd"):
                (root/n).write_bytes(b"not approved")
                (root/n).chmod(0o700)
            (root/"pinned-inputs.json").write_text('{"status":"PASS"}')
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                k.verify_prepared(root, command)
