"""Offline drift checks; documentation is never runtime acceptance input."""
import re
import ast
import json
import shlex
import unittest
from unittest.mock import patch

import run
from core import suite_contracts
from core.execution_events import EVENT_IDS
from core.semantic_steps import STEP_LABELS
from show_events import PROFILE_NAMES


ROOT = run.ROOT.parents[2]
DOCS = ROOT / "docs/testing"


def table_rows(text, prefix):
    return [tuple(field.strip() for field in line.strip().strip("|").split("|"))
            for line in text.splitlines() if line.startswith(prefix)]


class DocumentationConsistencyTests(unittest.TestCase):
    def test_contract_matrix_matches_executable_catalog(self):
        rows = table_rows((DOCS / "test-suite-v2-framework.md").read_text(), "| `TSV2-")
        profiles = (suite_contracts.PROFILE_STANDALONE_SINGLE_VTEP,
                    suite_contracts.PROFILE_STANDALONE_MULTI_VTEP,
                    suite_contracts.PROFILE_KUBERNETES_MULTI_VTEP)
        resolved = {pid: {c.id for c in suite_contracts.applicable_contracts(pid) if c.mandatory}
                    for pid in profiles}
        expected = set().union(*resolved.values())
        self.assertEqual(len(rows), len(expected))
        self.assertEqual({row[0].strip("`") for row in rows}, expected)
        self.assertEqual([len(resolved[pid]) for pid in profiles], [11, 15, 17])
        for row in rows:
            contract = suite_contracts.CATALOG[row[0].strip("`")]
            with self.subTest(contract=contract.id):
                self.assertEqual(row[1], contract.purpose)
                self.assertEqual(row[2:5], tuple("yes" if contract.id in resolved[pid] else "—"
                                                 for pid in profiles))
                self.assertEqual(row[5].strip("`"), contract.case_id)
                self.assertEqual(tuple(re.findall(r"TSV2-C\d+", row[6])), contract.dependencies)
                self.assertEqual(row[7], "yes" if contract.requires_execute else "no")

    def test_cli_profile_table_matches_registry(self):
        rows = table_rows((run.ROOT / "README.md").read_text(), "| Single-VTEP OVN-to-External EVPN Integration |")
        rows += table_rows((run.ROOT / "README.md").read_text(), "| Multi-VTEP OVN-to-External EVPN Integration |")
        self.assertEqual(len(rows), len(run.PROFILES))
        self.assertEqual({row[2].strip("`") for row in rows}, set(run.PROFILES))
        for use_case, title, selector, count in rows:
            profile = suite_contracts.profile(run.PROFILES[selector.strip("`")][0])
            self.assertEqual((use_case, title), (profile.use_case, profile.title))
            self.assertEqual(int(count), sum(c.mandatory for c in suite_contracts.applicable_contracts(profile.id)))

    def test_terminology_maps_permanent_profiles_and_legacy_selectors(self):
        text = (DOCS / "terminology.md").read_text()
        rows = (table_rows(text, "| Single-VTEP OVN-to-External EVPN Integration |") +
                table_rows(text, "| Multi-VTEP OVN-to-External EVPN Integration |"))
        self.assertEqual(len(rows), len(run.PROFILES))
        self.assertEqual({row[2].strip("`") for row in rows}, set(run.PROFILES))
        for use_case, title, selector, persisted, historical in rows:
            profile = suite_contracts.profile(run.PROFILES[selector.strip("`")][0])
            self.assertEqual((use_case, title, persisted.strip("`")),
                             (profile.use_case, profile.title, profile.id))
            self.assertTrue(historical.startswith("Lab" + " "))
        section = text.split("## Legacy Operator Type-2 selectors", 1)[1].split(
            "## Legacy external EVPN fabric cases", 1)[0]
        self.assertEqual({row[0].strip("`") for row in table_rows(section, "| `")},
                         {"uc02", "uc06-agent-restart", "uc06-speaker-restart", "full"})
        self.assertIn("terminology.md", (DOCS / "README.md").read_text())
        self.assertIn("docs/testing/terminology.md", (ROOT / "TESTING_GUIDE.md").read_text())
        self.assertIn("docs/testing/terminology.md", (run.ROOT / "README.md").read_text())

    def test_quick_start_navigation_and_profile_sequences(self):
        quick_start = (DOCS / "quick-start.md").read_text()
        root_readme = (ROOT / "README.md").read_text()
        for selector, (identity, _, _) in run.PROFILES.items():
            profile = suite_contracts.profile(identity)
            with self.subTest(profile=selector):
                self.assertIn(f"### {profile.title}\n", quick_start)
                self.assertIn(f"docs/testing/quick-start.md#{selector}", root_readme)
                use_case = "single-vtep" if selector == "standalone-single-vtep" else "multi-vtep"
                self.assertIn(f"../testing/quick-start.md#{selector}",
                              (ROOT / "docs/use-cases" / f"{use_case}.md").read_text())
                self.assertIn(f"v2-profile-execution.md#{selector}", quick_start)
                self.assertIn(f"## {profile.title}\n", (DOCS / "v2-profile-execution.md").read_text())

    def test_quick_start_cli_examples_match_supported_phases(self):
        text = (DOCS / "quick-start.md").read_text().replace("\\\n", " ")
        examples = re.findall(r"^python3 -B tests/e2e/v2/run.py (--profile .*?)(?: 2>&1|$)", text, re.M)
        standalone = {name: [] for name, (_, _, split) in run.PROFILES.items() if split}
        kubernetes = []
        for example in examples:
            if '"$PROFILE"' in example:
                for name, phases in standalone.items():
                    args = shlex.split(example.replace('"$PROFILE"', name))
                    parser = run._parser()
                    parsed = parser.parse_args(args)
                    command = run._phase_command(parsed, parser)
                    self.assertIn(run.PROFILES[name][1], str(command))
                    phases.append(parsed.phase)
                    if parsed.phase in ("execute", "cleanup"):
                        self.assertEqual(parsed.authorization, "$AUTHORIZATION.consumed")
            else:
                args = shlex.split(example.replace('"$GUEST_PLAN"', '/private/plan.json')
                                          .replace('"$OWNER_PLAN_SHA256"', 'a' * 64))
                with patch.object(run, "_invoke", return_value=0) as invoke:
                    self.assertEqual(run.main(args), 0)
                    self.assertEqual(invoke.call_args.args[2], "run")
                kubernetes.append(args)
        for phases in standalone.values():
            self.assertEqual(phases, ["setup", "baseline", "execute", "cleanup"])
        self.assertEqual(len(kubernetes), 1)

    def test_event_catalog_and_sequence_diagrams_reference_registered_ids(self):
        text = (DOCS / "v2-profile-execution.md").read_text()
        rows = table_rows(text, "| `V2.")
        ids = [event for row in rows for event in re.findall(r"V2\.[A-Z_]+\.[A-Z_]+", row[0])]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), EVENT_IDS)
        diagrams = json.loads((DOCS / "diagrams/sequence-sources.json").read_text())
        self.assertEqual(set(diagrams) - {"case-engine"}, set(run.PROFILES))
        all_steps = set()
        for selector in run.PROFILES:
            spec = diagrams[selector]
            self.assertIn(f"diagrams/{selector}.svg", text)
            self.assertEqual(spec["title"], suite_contracts.profile(run.PROFILES[selector][0]).title)
            steps = []
            for row in spec["rows"]:
                reference = row["event"]
                self.assertTrue(reference, row)
                event = reference.split(" · ")[0]
                self.assertIn(event.replace("START/END", "START"), EVENT_IDS)
                if event.endswith("START/END"):
                    self.assertIn(event.replace("START/END", "END"), EVENT_IDS)
                if event == "V2.STEP.START/END":
                    step = reference.split(" · ")[1]
                    self.assertIn(step, STEP_LABELS)
                    steps.append(step)
            self.assertEqual(any(step.startswith("RECOVERY.") for step in steps), selector != "standalone-single-vtep")
            self.assertEqual(any(step.startswith("K8S.") for step in steps), selector == "kubernetes-multi-vtep")
            all_steps.update(steps)
        self.assertEqual(all_steps, set(STEP_LABELS))
        self.assertEqual(PROFILE_NAMES, {pid: suite_contracts.profile(pid).title for pid in suite_contracts.PROFILES})
        self.assertNotIn("```mermaid", text)
        self.assertNotIn("```mermaid", (DOCS / "test-suite-v2-framework.md").read_text())

    def test_semantic_catalog_matches_documentation_and_actual_call_sites(self):
        text = (DOCS / "v2-profile-execution.md").read_text()
        section = text.split("### Semantic step catalog", 1)[1]
        rows = table_rows(section, "| `")
        table = {row[0].strip("`"): row[1] for row in rows
                 if row[0].strip("`") in STEP_LABELS}
        self.assertEqual(table, STEP_LABELS)
        used = set()
        for path in (run.ROOT / "core/suite_cases.py",
                     run.ROOT / "profiles/kubernetes_multi_vtep/workflow.py",
                     run.ROOT / "profiles/kubernetes_multi_vtep/qualification.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "step_call":
                    used.add(ast.literal_eval(node.args[0]))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "span":
                    for keyword in node.keywords:
                        if keyword.arg == "step_id":
                            used.add(ast.literal_eval(keyword.value))
        self.assertEqual(used, set(STEP_LABELS))


if __name__ == "__main__":
    unittest.main()
