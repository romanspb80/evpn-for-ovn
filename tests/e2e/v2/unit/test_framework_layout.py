"""Offline verification of the consolidated framework entrypoints and layout."""
import contextlib
import io
import json
import re
import tempfile
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock

import yaml
import run
from core import suite_contracts
from core.suite_runner import SuiteRunner
from infrastructure.standalone_runtime import CaptureRuntime
from profiles.standalone_single_vtep import adapter as single_adapter, profile as single
from profiles.standalone_multi_vtep import adapter as multi_adapter, profile as multi
from unit.recorded_fixture import _PINS

# Scope: obsolete deployment labels, not legitimate Containerlab or peer roles.
LEGACY_PROFILE_LABEL = re.compile(r"(?<![A-Za-z0-9])lab[ _.-]?[abc](?![A-Za-z0-9])", re.I)
TEMPORARY_RUNTIME_LABEL = re.compile(
    r"(?<![A-Za-z0-9])" + r"014d" + r"-input-|local-attachment-a-" + r"r2(?![A-Za-z0-9])", re.I)
SOURCE_SUFFIXES = {".py", ".sh", ".go", ".json", ".yaml", ".yml", ".conf", ".daemons",
                   ".toml", ".ini", ".env", ".csv", ".txt", ".cfg", ".j2"}


class FrameworkLayoutTests(unittest.TestCase):
    def test_profile_registry_preserves_contracts_and_runtime_scope(self):
        runner = SuiteRunner()
        for name, profile, expected in (("standalone-single-vtep", single, 11),
                                        ("standalone-multi-vtep", multi, 15)):
            self.assertEqual(run.PROFILES[name][0], profile.PROFILE_ID)
            self.assertEqual(sum(c.mandatory for c in runner.resolve(profile.PROFILE_ID)), expected)
            self.assertEqual(name, profile.CLI_NAME)
        self.assertEqual(run.PROFILES["kubernetes-multi-vtep"][0], suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP)
        self.assertFalse(run.PROFILES["kubernetes-multi-vtep"][2])

    def test_permanent_use_cases_profile_titles_and_exact_contract_catalog(self):
        expected = (
            ("standalone-single-vtep", "standalone-type2", "Standalone Single-VTEP",
             "Single-VTEP OVN-to-External EVPN Integration", set(range(1, 12))),
            ("standalone-multi-vtep", "standalone-multivtep-type2", "Standalone Multi-VTEP",
             "Multi-VTEP OVN-to-External EVPN Integration", set(range(1, 12)) | set(range(101, 105))),
            ("kubernetes-multi-vtep", "operator-cni-multivtep-type2", "Kubernetes Multi-VTEP",
             "Multi-VTEP OVN-to-External EVPN Integration", set(range(1, 12)) | set(range(101, 105)) | {201, 202}),
        )
        self.assertEqual(set(run.PROFILES), {row[0] for row in expected})
        self.assertEqual(set(suite_contracts.PROFILES), {row[1] for row in expected})
        for cli, persisted, title, use_case, numbers in expected:
            with self.subTest(profile=cli):
                self.assertEqual(run.PROFILES[cli][0], persisted)
                profile = suite_contracts.profile(persisted)
                self.assertEqual((profile.id, profile.title, profile.use_case), (persisted, title, use_case))
                self.assertEqual({c.id for c in SuiteRunner().resolve(persisted) if c.mandatory},
                                 {f"TSV2-C{n:03d}" for n in numbers})

    def test_runtime_diagnostics_use_permanent_profile_terminology(self):
        import re
        legacy_label = re.compile(r"\b" + "Lab" + r" [ABC]\b")
        legacy_domain_label = re.compile(r"\b" + "shared" + r"[- ]OVN\b", re.I)
        roots = [run.ROOT / name for name in ("core", "evidence", "infrastructure", "profiles")]
        paths = [path for root in roots for path in root.rglob("*")
                 if path.is_file() and path.suffix in {".py", ".sh", ".daemons"}]
        paths.append(run.ROOT.parents[2] / "tools/e2e/operator_secondary_cni.py")
        for path in paths:
            with self.subTest(path=path):
                content = path.read_text()
                self.assertIsNone(legacy_label.search(content))
                self.assertIsNone(legacy_domain_label.search(content))
        config = run.ROOT / "infrastructure/standalone_configs"
        for name in ("multi-vtep-frr.conf", "multi-vtep-frr-startup.sh", "multi-vtep-ovn-b-start.sh"):
            self.assertTrue((config / name).is_file())

    def test_semantic_runtime_names_and_kernel_interface_lengths(self):
        import re
        for folder, profile, expected_topology in (
                ("standalone_single_vtep", single, "evpn-standalone-single-vtep"),
                ("standalone_multi_vtep", multi, "evpn-standalone-multi-vtep")):
            directory = run.ROOT / "profiles" / folder
            doc = yaml.safe_load((directory / "topology.clab.yml").read_text())
            self.assertEqual(doc["name"], expected_topology)
            self.assertEqual(doc["mgmt"]["network"], expected_topology + "-mgmt")
            setup = (directory / "setup.sh").read_text()
            endpoints = re.findall(r"sh -s -- (\S+) (\S+) (\S+)", setup)
            self.assertTrue(endpoints)
            for namespace, host_if, peer_if in endpoints:
                self.assertIn(namespace.split("-vtep-")[0], ("single", "multi"))
                self.assertLessEqual(len(host_if.encode()), 15)
                self.assertLessEqual(len(peer_if.encode()), 15)

    def test_obsolete_label_matcher_covers_variants_not_legitimate_names(self):
        for letter in "abc":
            for separator in ("", " ", "-", "_", "."):
                for label in ("lab" + separator + letter, "LAB" + separator + letter.upper()):
                    with self.subTest(label=label):
                        self.assertIsNotNone(LEGACY_PROFILE_LABEL.search(label))
                        self.assertIsNotNone(LEGACY_PROFILE_LABEL.search("prefix-" + label + "-suffix"))
        for label in ("Containerlab", "lab-cleanup", "lab_certs", "LabCleanup",
                      "external-a", "standalone-multi-vtep"):
            self.assertIsNone(LEGACY_PROFILE_LABEL.search(label))

    def test_no_obsolete_profile_names_in_active_sources_and_configs(self):
        repo = run.ROOT.parents[2]
        exceptions = {run.ROOT / "unit/recorded_fixture.py"}
        exceptions.update(run.ROOT / "fixtures" / name for name in _PINS)
        for directory in (repo / name for name in ("tests", "tools", "cmd", "pkg", "services", "deploy", "frr")):
            for path in sorted(directory.rglob("*")):
                if not path.is_file() or path.suffix not in SOURCE_SUFFIXES or path in exceptions:
                    continue
                with self.subTest(path=path.relative_to(repo)):
                    content = path.read_text(encoding="utf-8")
                    self.assertIsNone(LEGACY_PROFILE_LABEL.search(str(path.relative_to(repo))))
                    self.assertIsNone(LEGACY_PROFILE_LABEL.search(content))
        # Campaign-specific names previously used as live resource identities
        # are not permitted in new V2 runtime files.
        for dirname in ("core", "evidence", "infrastructure", "profiles"):
            for path in (run.ROOT / dirname).rglob("*"):
                if path.is_file() and path.suffix in SOURCE_SUFFIXES:
                    with self.subTest(path=path.relative_to(repo)):
                        self.assertIsNone(TEMPORARY_RUNTIME_LABEL.search(path.read_text(encoding="utf-8")))

    def test_multi_vtep_readd_uses_same_semantic_identity_in_ovn_and_policy(self):
        runtime = multi_adapter.StandaloneMultiVtep(Path("/unused"), execute=True)
        uuid = "11111111-1111-4111-8111-111111111111"
        observed = Mock(return_value=subprocess.CompletedProcess([], 0, uuid, ""))
        owned = Mock()
        owned.read_ovn_sb_chassis_uuid.return_value = uuid
        with patch.object(runtime, "ovn_a", observed), \
                patch.object(multi_adapter, "build_standalone_multi_vtep_owned_state_adapter",
                             return_value=owned), patch.object(multi_adapter, "wait_for"):
            self.assertEqual(runtime.readd_a_selected_endpoint(5, 3), uuid)
        calls = [call.args for call in observed.call_args_list]
        semantic = "multi-vtep-local-attachment-a-readded"
        identity = "external_ids:evpn.framework/attachment-id=" + semantic
        generation = "external_ids:evpn.framework/attachment-generation=3"
        self.assertTrue(any(identity in call and generation in call for call in calls))
        scripts = [call[2] for call in calls if call[:2] == ("sh", "-ec")]
        self.assertEqual(len(scripts), 1)
        self.assertIn("'attachmentID':'" + semantic + "'", scripts[0])
        self.assertIn("'attachmentGeneration':3", scripts[0])
        self.assertIn("d['revision']=5", scripts[0])

    def test_historical_fixture_projection_preserves_originals(self):
        from unit.recorded_fixture import load_original_fixture, load_projected_fixture, _FIXTURES, _PINS
        import hashlib
        for name, digest in _PINS.items():
            with self.subTest(name=name):
                raw = (_FIXTURES / name).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
                self.assertEqual(load_original_fixture(name), json.loads(raw))
                projected = load_projected_fixture(name)
                self.assertIsInstance(projected, dict)
                self.assertEqual((_FIXTURES / name).read_bytes(), raw)
        with self.assertRaises(ValueError):
            load_projected_fixture("unknown.json")
        with self.assertRaises(ValueError):
            load_original_fixture("unknown.json")

    def test_recorded_fixture_raw_reader_rejects_mutation(self):
        from unit import recorded_fixture
        name = "multi-vtep-external-rd-regression.json"
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / name).write_text("{}")
            with patch.object(recorded_fixture, "_FIXTURES", Path(directory)):
                with self.assertRaisesRegex(ValueError, "historical fixture changed"):
                    recorded_fixture.load_original_fixture(name)

    def test_cli_dispatches_all_phases_without_creating_authorization(self):
        for name, (_, folder, ready) in run.PROFILES.items():
            if not ready:
                continue
            for phase, required in run.PHASE_INPUTS.items():
                values = {k: f"value-{k}" for k in required}
                argv = ["--profile", name, "--phase", phase]
                for key, value in values.items():
                    argv += ["--" + key.replace("_", "-"), value]
                with self.subTest(profile=name, phase=phase), patch.object(run.subprocess, "run") as invoke:
                    invoke.return_value.returncode = 17
                    self.assertEqual(run.main(argv), 17)
                    (command,), kwargs = invoke.call_args
                    directory = run.ROOT / "profiles" / folder
                    if phase in ("setup", "cleanup"):
                        self.assertEqual(command[:2], ["bash", str(directory / (phase + ".sh"))])
                    else:
                        self.assertEqual(command[:3], [sys.executable, "-B", str(directory / "adapter.py")])
                        self.assertEqual("--execute" in command, phase == "execute")
                    for key, value in values.items():
                        self.assertIn(value, command)
                        self.assertEqual(command[command.index("--" + key.replace("_", "-")) + 1], value)
                    self.assertEqual(kwargs, {"check": False})

    def test_cli_rejects_unimplemented_profile_and_incomplete_phase(self):
        cases = (["--profile", "kubernetes-multi-vtep", "--phase", "setup"],
                 ["--profile", "standalone-single-vtep", "--phase", "execute", "--evidence", "/tmp/e"],
                 ["--profile", "standalone-multi-vtep", "--phase", "baseline", "--evidence", "/tmp/e", "--authorization", "/tmp/a"],
                 ["--profile", "standalone-single-vtep"],
                 ["--unit", "--phase", "setup"])
        for argv in cases:
            with self.subTest(argv=argv), patch.object(run.subprocess, "run") as invoke, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    run.main(argv)
                self.assertEqual(exc.exception.code, 2)
                invoke.assert_not_called()

    def test_topology_relative_binds_resolve_to_relocated_configs(self):
        for name, (_, folder, ready) in run.PROFILES.items():
            if not ready:
                continue
            directory = run.ROOT / "profiles" / folder
            doc = yaml.safe_load((directory / "topology.clab.yml").read_text())
            for node in doc["topology"]["nodes"].values():
                for bind in node.get("binds", ()):
                    source, destination, *mode = bind.split(":")
                    if not Path(source).is_absolute():
                        resolved = (directory / source).resolve(strict=True)
                        self.assertTrue(resolved.is_relative_to(run.ROOT / "infrastructure" / "standalone_configs"))
                        self.assertEqual(mode, ["ro"])
            for phase in ("setup", "cleanup"):
                path = directory / (phase + ".sh")
                result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                help_result = subprocess.run(["bash", str(path), "--help"], capture_output=True, text=True)
                self.assertEqual(help_result.returncode, 0, help_result.stderr)
            help_result = subprocess.run([sys.executable, "-B", str(directory / "adapter.py"), "--help"],
                                         capture_output=True, text=True)
            self.assertEqual(help_result.returncode, 0, help_result.stderr)

    def test_common_runtime_does_not_depend_on_single_vtep_adapter(self):
        self.assertTrue(issubclass(single_adapter.StandaloneSingleVtep, CaptureRuntime))
        self.assertIs(multi_adapter.CaptureRuntime, CaptureRuntime)
        self.assertIs(single_adapter.build_standalone_single_vtep_forwarding_profile, single.build_standalone_single_vtep_forwarding_profile)
        self.assertIs(multi_adapter.build_standalone_multi_vtep_forwarding_profile, multi.build_standalone_multi_vtep_forwarding_profile)
