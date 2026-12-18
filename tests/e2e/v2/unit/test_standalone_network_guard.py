"""Name-independent collision rejection for renamed standalone topologies."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, call

import yaml
from infrastructure.standalone_network_guard import require_free_subnet


class StandaloneNetworkGuardTests(unittest.TestCase):
    def test_exact_identity_and_no_mutating_commands(self):
        identity = "a" * 64
        run = Mock(side_effect=[identity + "\n", json.dumps([
            {"Id": identity, "IPAM": {"Config": [{"Subnet": "172.17.0.0/16"}, {"Subnet": "fd00::/64"}]}}
        ])])
        require_free_subnet("172.30.245.0/24", run=run)
        self.assertEqual(run.call_args_list, [
            call(["docker", "network", "ls", "--quiet", "--no-trunc"], text=True, timeout=15),
            call(["docker", "network", "inspect", identity], text=True, timeout=15)])

    def test_refuses_overlap_regardless_of_name_and_bad_inventory(self):
        identity = "a" * 64
        for row in ({"Id": identity, "Name": "foreign", "IPAM": {"Config": [{"Subnet": "172.30.0.0/16"}]}},
                    {"Id": "b" * 64, "IPAM": {"Config": []}},
                    {"Id": identity, "IPAM": {}},
                    {"Id": identity, "IPAM": {"Config": [{}]}}):
            with self.subTest(row=row), self.assertRaises(RuntimeError):
                require_free_subnet("172.30.245.0/24", run=Mock(side_effect=[identity, json.dumps([row])]))
        for ids in ("", "unknown", identity + "\n" + identity):
            with self.subTest(ids=ids), self.assertRaises(RuntimeError):
                require_free_subnet("172.30.245.0/24", run=Mock(return_value=ids))

    def test_both_profiles_check_configured_subnet_before_reservation(self):
        root = Path(__file__).resolve().parents[1] / "profiles"
        for profile in ("standalone_single_vtep", "standalone_multi_vtep"):
            directory = root / profile
            subnet = yaml.safe_load((directory / "topology.clab.yml").read_text())["mgmt"]["ipv4-subnet"]
            setup = (directory / "setup.sh").read_text()
            self.assertLess(setup.index(f'standalone_network_guard.py" --subnet {subnet}'),
                            setup.index('attempt_budget.py" reserve'))
