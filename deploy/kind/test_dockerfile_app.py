"""Check that the application image follows the OVN source-build pins."""

from pathlib import Path
import re
import unittest


HERE = Path(__file__).resolve().parent


class AppDockerfileTest(unittest.TestCase):
    def test_source_pins_match_ovn_ovs(self):
        app = (HERE / "Dockerfile.app").read_text()
        ovn = (HERE / "Dockerfile.ovn-ovs").read_text()
        for pattern in (
            r"ARG OVN_VERSION=.*",
            r"ARG BUILD_JOBS=.*",
            r"      [\d.]+\) ovn_commit=.*",
        ):
            self.assertEqual(re.findall(pattern, app), re.findall(pattern, ovn))
        self.assertEqual(
            re.findall(r"^      ([\d.]+)\) ovn_commit=", app, re.M),
            ["26.09.0"],
        )
        base = re.search(r"FROM (debian:sid-slim@sha256:\w+) AS ovn-ovs", ovn).group(1)
        self.assertIn(f"FROM {base} AS ovn-tools", app)
        self.assertIn(f"FROM {base}\n", app)
        snapshot = re.search(r"http://snapshot\.debian\.org/archive/debian/\d+T\d+Z/", ovn).group()
        self.assertEqual(app.count(snapshot), 2)
        self.assertIn('echo "$ovn_sha  /build/ovn.tar.gz" | sha256sum -c', app)
        self.assertIn('echo "$lib_sha  /build/ovs-lib.tar.gz" | sha256sum -c', app)
        self.assertIn("https://codeload.github.com/ovn-org/ovn/tar.gz/$ovn_commit", app)
        self.assertIn("https://codeload.github.com/openvswitch/ovs/tar.gz/$lib_commit", app)
        self.assertNotIn("ovn-common", app)
        self.assertIn("COPY --from=ovn-tools /usr/bin/ovn-nbctl /usr/local/bin/ovn-nbctl", app)
        self.assertIn("RUN ovn-nbctl --version", app)


if __name__ == "__main__":
    unittest.main()
