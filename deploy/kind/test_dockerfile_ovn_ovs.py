"""Verify runtime dependencies required by the secondary OVN fixture."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class OvnImageTest(unittest.TestCase):
    def test_includes_process_inspection_dependency(self):
        dockerfile = (ROOT / "deploy/kind/Dockerfile.ovn-ovs").read_text()
        central = (ROOT / "deploy/containerlab/secondary-ovn-central.sh").read_text()
        self.assertRegex(dockerfile, r"\bprocps\b")
        self.assertRegex(central, r'PS="\$\{PS:-ps\}"')


if __name__ == "__main__":
    unittest.main()
