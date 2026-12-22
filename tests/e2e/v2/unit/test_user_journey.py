"""Offline checks for the maintained user journey; never execute live commands."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import run
from evidence import artifact_input_manifest
from infrastructure import attempt_budget, execution_boundary_gate, kubernetes_owner

ROOT = run.ROOT.parents[2]
QUICK = ROOT / "docs/testing/quick-start.md"
RUNNER = run.ROOT / "README.md"
PAGES = (
    "README.md", "TESTING_GUIDE.md", "docs/README.md",
    "docs/use-cases/README.md", "docs/use-cases/single-vtep.md",
    "docs/use-cases/multi-vtep.md", "docs/testing/README.md",
    "docs/testing/quick-start.md", "docs/testing/standalone-runtime-bundle.md",
    "docs/testing/v2-profile-execution.md", "docs/testing/test-suite-v2-framework.md",
    "docs/testing/validation-results.md", "docs/testing/final-qualification.md",
    "tests/e2e/v2/README.md", "docs/uml/README.md",
    "docs/testing/functional-qualification-results.md", "docs/testing/functional-qualification-log-map.md",
    "CHANGELOG.md", "docs/release/publication-readiness.md", "docs/release/v0.1.0.md",
)


def prose(text):
    return re.sub(r"^\x60{3}[^\n]*\n.*?^\x60{3}[^\n]*$", "", text, flags=re.M | re.S)


def anchors(text):
    result, counts = set(), {}
    for heading in re.findall(r"^#{1,6}\s+(.+)$", prose(text), re.M):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        result.add(f"{slug}-{count}" if count else slug)
    result.update(re.findall(r'<a\s+(?:name|id)="([^"]+)"', text))
    return result


def commands(path, program):
    content = path.read_text().replace("\\" + "\n", " ")
    results = []
    for line in content.splitlines():
        # This is deliberately limited to maintained, single command examples.
        line = line.strip()
        prefix = "python3 -B " + program + " "
        if line.startswith(prefix):
            args = line[len(prefix):].split(" 2>&1", 1)[0]
            args = re.sub(r'"\$\(sha256sum .*?\)"', '"synthetic-sha"', args)
            results.append(shlex.split(args))
    return results


class UserJourneyTests(unittest.TestCase):
    def test_local_navigation_targets_and_anchors(self):
        for relative in PAGES:
            path = ROOT / relative
            for link in re.findall(r"\]\(([^)]+)\)", prose(path.read_text())):
                if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", link):
                    continue
                target, _, fragment = unquote(link).partition("#")
                resolved = path.parent / target if target else path
                with self.subTest(page=relative, link=link):
                    self.assertTrue(resolved.exists(), link)
                    if fragment and resolved.suffix.lower() == ".md":
                        self.assertIn(fragment, anchors(resolved.read_text()))

    def test_shell_examples_parse_without_execution(self):
        for relative in PAGES:
            content = (ROOT / relative).read_text()
            for idx, block in enumerate(re.findall(r"^\x60{3}(?:sh|bash)\s*\n(.*?)^\x60{3}", content, re.M | re.S)):
                with self.subTest(page=relative, block=idx):
                    result = subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    for code in re.findall(r"<<'PY'\n(.*?)\nPY(?:\n|$)", block, re.S):
                        compile(code, relative, "exec")

    def test_owner_examples_use_actual_parser_only(self):
        program = "tests/e2e/v2/infrastructure/kubernetes_owner.py"
        for page, expected in ((QUICK, ["archive-source", "launch"]),
                               (RUNNER, ["archive-source", "launch", "replay"])):
            examples = commands(page, program)
            self.assertEqual([args[0] for args in examples], expected)
            for args in examples:
                with self.subTest(page=page.name, operation=args[0]), \
                     patch.object(kubernetes_owner, "archive_source", return_value={}) as archive, \
                     patch.object(kubernetes_owner, "launch", return_value={}) as launch, \
                     patch.object(kubernetes_owner, "replay", return_value={}) as replay, \
                     patch.object(kubernetes_owner.os, "umask"), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(kubernetes_owner.main(args), 0)
                    action = {"archive-source": archive, "launch": launch, "replay": replay}[args[0]]
                    action.assert_called_once()
                    if args[0] == "launch":
                        self.assertEqual(args.count("--execute-one-attempt"), 1)
                        self.assertEqual(launch.call_args.kwargs["runid"], "$RUN_ID")
                        self.assertEqual(launch.call_args.kwargs["source_sha"], "$SOURCE_SHA")

    def test_standalone_preparation_examples_use_current_cli(self):
        cases = (
            ("tests/e2e/v2/infrastructure/execution_boundary_gate.py", execution_boundary_gate._parser,
             ["verify", "disk", "disk"]),
            ("tests/e2e/v2/infrastructure/attempt_budget.py", attempt_budget._parser, ["init"]),
            ("tests/e2e/v2/evidence/artifact_input_manifest.py", artifact_input_manifest._build_parser,
             ["validate", "create", "validate"]),
        )
        for program, factory, expected in cases:
            examples = commands(QUICK, program)
            self.assertEqual([args[0] for args in examples], expected)
            for args in examples:
                with self.subTest(program=program, operation=args[0]):
                    args = [arg.replace("$OWNER_APPROVED_MIN_FREE_BYTES", "85899345920")
                            for arg in args]
                    parsed = factory().parse_args(args)
                    self.assertEqual(parsed.command, args[0])
                    if args[0] == "verify":
                        self.assertEqual(parsed.scope, "$SCOPE")
                    if args[0] == "init":
                        self.assertEqual(parsed.profile, "$SCOPE")
                    if args[0] == "create":
                        self.assertIsNone(parsed.source_kind)
                        self.assertEqual(parsed.source_commit, "$COMMIT")

    def test_documented_source_archive_validation(self):
        code = re.search(
            r'python3 -B - "\$EVPN_SOURCE_ARCHIVE_PATH"[^\n]+<<\'PY\'\n(.*?)\nPY',
            QUICK.read_text(), re.S).group(1)
        commit = "a" * 40
        with tempfile.TemporaryDirectory() as work:
            for name, kind, receipt_ok, expected in (
                ("README.md", tarfile.REGTYPE, True, True),
                ("../escape", tarfile.REGTYPE, True, False),
                ("link", tarfile.SYMTYPE, True, False),
                (".git/config", tarfile.REGTYPE, True, False),
                (".copilot/private", tarfile.REGTYPE, True, False),
                ("README.md", tarfile.REGTYPE, False, False),
            ):
                with self.subTest(name=name, kind=kind, receipt_ok=receipt_ok):
                    archive = Path(work) / "source.tar"
                    receipt = Path(work) / "source-provenance.json"
                    with tarfile.open(archive, "w", format=tarfile.PAX_FORMAT,
                                      pax_headers={"comment": commit}) as stream:
                        member = tarfile.TarInfo(name)
                        member.type = kind
                        if kind == tarfile.REGTYPE:
                            member.size = 1
                            stream.addfile(member, io.BytesIO(b"x"))
                        else:
                            member.linkname = "/outside"
                            stream.addfile(member)
                    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
                    receipt.write_text(json.dumps({
                        "commit": commit, "archiveSHA256": sha,
                        "archiveFormat": "tar",
                        "archiveCommand": "git archive --format=tar " + (commit if receipt_ok else "b" * 40),
                    }))
                    result = subprocess.run(
                        [sys.executable, "-B", "-", str(archive), str(receipt), commit, sha],
                        input=code, text=True, capture_output=True)
                    self.assertEqual(result.returncode == 0, expected, result.stderr)


    def test_qualification_log_map_matches_profile_sequence_rows(self):
        diagrams = json.loads((ROOT / "docs/testing/diagrams/sequence-sources.json").read_text())
        mapping = (ROOT / "docs/testing/functional-qualification-log-map.md").read_text()
        for profile in ("standalone-single-vtep", "standalone-multi-vtep", "kubernetes-multi-vtep"):
            diagram = diagrams[profile]
            section = mapping.split("## " + diagram["title"] + "\n", 1)[1].split("\n## ", 1)[0]
            lines = re.findall(r"^\| (\d+) \| (.*?) \| `(.*?)` \| (.*?) \|$", section, re.M)
            self.assertEqual(len(lines), len(diagram["rows"]), profile)
            for i, (number, action, event, evidence) in enumerate(lines, 1):
                row = diagram["rows"][i-1]
                self.assertEqual((int(number), action, event), (i, row["action"], row["event"]))
                self.assertRegex(evidence, r"`events-[a-z]+\.jsonl:[1-9][0-9]*`")
        # A recorded mapping is documentation, not a substitute for live acceptance.
