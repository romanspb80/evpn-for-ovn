#!/usr/bin/env python3
"""Offline tests for the endpoint namespace setup used by Standalone Single-VTEP."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "infrastructure/endpoint_netns.sh"
TOPOLOGY = ROOT / "profiles/standalone_single_vtep/topology.clab.yml"
ENDPOINTS = (
    ("clab-evpn-standalone-single-vtep-ovn", "single-vtep-local", "single-loc-eth", "single-loc-if"),
    ("clab-evpn-standalone-single-vtep-ovn", "single-vtep-survivor", "single-surv-eth", "single-surv-if"),
    ("clab-evpn-standalone-single-vtep-external", "single-vtep-external", "single-ext-eth", "single-ext-if"),
    ("clab-evpn-standalone-single-vtep-external", "single-vtep-survivor", "single-surv-eth", "single-surv-if"),
)
ENDPOINT_NAMESPACE_NODES = {
    re.sub(r"^clab-evpn-standalone-single-vtep-", "", container) for container, *_ in ENDPOINTS
}
EXPECTED_CAPABILITIES = {
    "ovn": ["NET_ADMIN", "SYS_ADMIN", "SYS_NICE", "SYS_MODULE"],
    "external": ["NET_ADMIN", "SYS_ADMIN"],
}

IP_MOCK = """#!/usr/bin/env python3
import os
from pathlib import Path
import sys

args = sys.argv[1:]
mode = os.environ["MOCK_MODE"]
state = Path(os.environ["MOCK_STATE"])
with Path(os.environ["MOCK_LOG"]).open("a", encoding="utf-8") as log:
    log.write(" ".join(args) + "\\n")
if args == ["netns", "list"]:
    if mode == "list-error" or (mode == "verify-error" and state.exists()):
        print("simulated namespace inventory failure", file=sys.stderr)
        raise SystemExit(26)
    if mode == "existing-namespace":
        print(os.environ["MOCK_NAMESPACE"] + " (id: 3)")
    elif state.exists() and mode != "missing-namespace":
        print(state.read_text(encoding="utf-8"))
elif args == ["-o", "link", "show"]:
    if mode == "links-error":
        print("simulated interface inventory failure", file=sys.stderr)
        raise SystemExit(27)
    if mode == "existing-interface":
        print("7: " + os.environ["MOCK_INTERFACE"] + "@peer: <BROADCAST> mtu 1500")
elif args[:2] == ["netns", "add"]:
    if mode == "namespace-error":
        print("mount --make-shared /run/netns failed: simulated denial", file=sys.stderr)
        raise SystemExit(23)
    state.write_text(args[2], encoding="utf-8")
elif args[:2] == ["link", "add"]:
    if mode == "veth-error":
        print("simulated veth failure", file=sys.stderr)
        raise SystemExit(24)
elif args[:2] == ["link", "set"]:
    if mode == "move-error":
        print("simulated move failure", file=sys.stderr)
        raise SystemExit(25)
else:
    print("unexpected ip invocation: " + repr(args), file=sys.stderr)
    raise SystemExit(99)
"""


class EndpointNamespaceTests(unittest.TestCase):
    @staticmethod
    def topology_node_blocks():
        blocks = {}
        current = None
        in_nodes = False
        for line in TOPOLOGY.read_text(encoding="utf-8").splitlines():
            if line == "  nodes:":
                in_nodes = True
                continue
            if not in_nodes:
                continue
            if line == "  links:":
                break
            if re.match(r"^    [^ ].*:$", line):
                current = line.strip()[:-1]
                blocks[current] = []
                continue
            if current is not None:
                blocks[current].append(line)
        return {name: "\n".join(lines) for name, lines in blocks.items()}

    @staticmethod
    def node_list_field(block, field):
        values = []
        collecting = False
        for line in block.splitlines():
            if line.strip() == f"{field}:":
                collecting = True
                continue
            if collecting:
                if line.startswith("        - "):
                    values.append(line[len("        - "):])
                    continue
                if line.startswith("      "):
                    break
                break
        return values

    def run_helper(self, endpoint, mode="success", existing_interface=""):
        _, namespace, host_if, peer_if = endpoint
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ip = root / "ip"
            ip.write_text(IP_MOCK, encoding="utf-8")
            ip.chmod(0o755)
            log = root / "calls"
            result = subprocess.run(
                ["sh", str(HELPER), namespace, host_if, peer_if],
                env={
                    **os.environ,
                    "PATH": f"{root}:{os.environ['PATH']}",
                    "MOCK_MODE": mode,
                    "MOCK_STATE": str(root / "state"),
                    "MOCK_LOG": str(log),
                    "MOCK_NAMESPACE": namespace,
                    "MOCK_INTERFACE": existing_interface,
                },
                text=True,
                capture_output=True,
                check=False,
            )
            calls = log.read_text(encoding="utf-8").splitlines()
            return result, calls

    def test_all_endpoint_paths_use_helper_and_verify_before_move(self):
        setup = (ROOT / "profiles/standalone_single_vtep/setup.sh").read_text(encoding="utf-8")
        for endpoint in ENDPOINTS:
            container, namespace, host_if, peer_if = endpoint
            with self.subTest(endpoint=endpoint):
                self.assertIn(
                    f"docker exec -i {container} sh -s -- {namespace} {host_if} {peer_if} \\\n"
                    '  < "$INFRA/endpoint_netns.sh"',
                    setup,
                )
                self.assertLessEqual(len(host_if.encode()), 15)
                self.assertLessEqual(len(peer_if.encode()), 15)
                result, calls = self.run_helper(endpoint)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [
                    "netns list",
                    "-o link show",
                    f"netns add {namespace}",
                    "netns list",
                    f"link add {host_if} type veth peer name {peer_if}",
                    f"link set {peer_if} netns {namespace}",
                ])

    def test_namespace_failure_preserves_stderr_and_stops_before_veth(self):
        for endpoint in ENDPOINTS:
            with self.subTest(endpoint=endpoint):
                result, calls = self.run_helper(endpoint, "namespace-error")
                self.assertEqual(result.returncode, 23)
                self.assertIn("simulated denial", result.stderr)
                self.assertIn(f"failed to create network namespace {endpoint[1]}", result.stderr)
                self.assertEqual(calls, [
                    "netns list", "-o link show", f"netns add {endpoint[1]}",
                ])

    def test_missing_namespace_after_success_stops_before_veth(self):
        endpoint = ENDPOINTS[0]
        result, calls = self.run_helper(endpoint, "missing-namespace")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"network namespace {endpoint[1]} missing after creation", result.stderr)
        self.assertEqual(calls, [
            "netns list", "-o link show", f"netns add {endpoint[1]}", "netns list",
        ])

    def test_topology_scopes_apparmor_relaxation_to_namespace_nodes(self):
        blocks = self.topology_node_blocks()
        nodes_with_apparmor = {
            node for node, block in blocks.items()
            if "security-opts:" in block and "apparmor=unconfined" in block
        }
        self.assertEqual(nodes_with_apparmor, ENDPOINT_NAMESPACE_NODES)
        for node in ENDPOINT_NAMESPACE_NODES:
            with self.subTest(node=node):
                self.assertEqual(
                    self.node_list_field(blocks[node], "security-opts"),
                    ["apparmor=unconfined"],
                )

    def test_topology_keeps_non_privileged_seccomp_and_capability_contract(self):
        blocks = self.topology_node_blocks()
        for node in ENDPOINT_NAMESPACE_NODES:
            with self.subTest(node=node):
                self.assertIn("privileged: false", blocks[node])
                self.assertEqual(
                    self.node_list_field(blocks[node], "cap-add"),
                    EXPECTED_CAPABILITIES[node],
                )
                self.assertNotIn("seccomp=unconfined", blocks[node])

    def test_existing_namespace_or_interface_is_rejected(self):
        endpoint = ENDPOINTS[0]
        result, calls = self.run_helper(endpoint, "existing-namespace")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"unexpected existing network namespace: {endpoint[1]}", result.stderr)
        self.assertEqual(calls, ["netns list"])
        for interface in endpoint[2:]:
            with self.subTest(interface=interface):
                result, calls = self.run_helper(endpoint, "existing-interface", interface)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"unexpected existing interface {interface}", result.stderr)
                self.assertEqual(calls, ["netns list", "-o link show"])

    def test_veth_and_move_failures_preserve_stderr_and_context(self):
        endpoint = ENDPOINTS[0]
        for mode, code, error, context in (
            ("veth-error", 24, "simulated veth failure", "failed to create endpoint interfaces"),
            ("move-error", 25, "simulated move failure", "failed to move interface"),
        ):
            with self.subTest(mode=mode):
                result, calls = self.run_helper(endpoint, mode)
                self.assertEqual(result.returncode, code)
                self.assertIn(error, result.stderr)
                self.assertIn(context, result.stderr)
                if mode == "veth-error":
                    self.assertFalse(any(call.startswith("link set ") for call in calls))

    def test_inventory_failure_stops_and_preserves_stderr(self):
        endpoint = ENDPOINTS[0]
        for mode, code, error, context, expected_calls in (
            ("list-error", 26, "simulated namespace inventory failure",
             "cannot inspect network namespaces", ["netns list"]),
            ("links-error", 27, "simulated interface inventory failure",
             "cannot inspect interfaces", ["netns list", "-o link show"]),
            ("verify-error", 26, "simulated namespace inventory failure",
             "cannot verify network namespace",
             ["netns list", "-o link show", f"netns add {endpoint[1]}", "netns list"]),
        ):
            with self.subTest(mode=mode):
                result, calls = self.run_helper(endpoint, mode)
                self.assertEqual(result.returncode, code)
                self.assertIn(error, result.stderr)
                self.assertIn(context, result.stderr)
                self.assertEqual(calls, expected_calls)


if __name__ == "__main__":
    unittest.main()
