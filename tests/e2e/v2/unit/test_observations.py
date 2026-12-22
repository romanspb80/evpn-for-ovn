import copy
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

from profiles.standalone_single_vtep import adapter as lab


class GoBGPEVPNObservationTests(unittest.TestCase):
    def route(self, mac, ip, peer, nexthop):
        return {
            "peer-address": peer,
            "nlri": {"type": 2, "value": {
                "mac": mac, "ip": ip,
                "rd": {"type": 1, "admin": nexthop, "assigned": 1000},
                "etag": 0, "esi": "single-homed", "labels": [1000],
            }},
            "attrs": [
                {"type": 14, "nexthop": nexthop, "afi": 25, "safi": 70},
                {"type": 16, "value": [{"value": "64512:1000"}, {"tunnel_type": 8}]},
            ],
        }

    def test_exact_local_remote_and_malformed_control(self):
        raw = json.dumps({
            "local": [self.route(lab.LOCAL_MAC, lab.LOCAL_IP, lab.LOCAL_VTEP, lab.LOCAL_VTEP)],
            "remote": [self.route(lab.REMOTE_MAC, lab.REMOTE_IP, lab.REMOTE_VTEP, lab.REMOTE_VTEP)],
        })
        routes = lab.parse_gobgp_evpn_rib(raw)
        self.assertTrue(lab.find_type2(routes, lab.LOCAL_MAC, lab.LOCAL_IP))
        self.assertTrue(lab.find_type2(routes, lab.REMOTE_MAC, lab.REMOTE_IP))
        wrong = copy.deepcopy(json.loads(raw))
        wrong["remote"][0]["attrs"][0]["nexthop"] = lab.LOCAL_VTEP
        routes = lab.parse_gobgp_evpn_rib(json.dumps(wrong))
        remote = lab.find_type2(routes, lab.REMOTE_MAC, lab.REMOTE_IP)
        self.assertNotEqual(remote["nexthop"], lab.REMOTE_VTEP)
        for bad_vni in (2000, "0x7d0"):
            duplicate = copy.deepcopy(json.loads(raw))
            duplicate["remote"][0]["nlri"]["value"]["labels"] = [bad_vni]
            bad_routes = lab.parse_gobgp_evpn_rib(json.dumps(duplicate))
            with self.subTest(bad_vni=bad_vni), self.assertRaises(lab.LabError):
                lab.find_type2(bad_routes, lab.REMOTE_MAC, lab.REMOTE_IP)
        for bad in ("{}", "[]"):
            with self.subTest(bad=bad):
                if bad == "[]":
                    with self.assertRaises(lab.LabError):
                        lab.parse_gobgp_evpn_rib(bad)
                else:
                    self.assertEqual(lab.parse_gobgp_evpn_rib(bad), [])

    def test_frr_route_parser_and_ovs_counter_advancement(self):
        frr = json.dumps({
            "route": {"198.18.10.2:1000": {"paths": [{
                "routeType": 2, "mac": lab.LOCAL_MAC, "ip": lab.LOCAL_IP,
                "peerId": lab.LOCAL_VTEP,
                "nexthops": [{"ip": lab.LOCAL_VTEP}],
                "extendedCommunity": {"string": "RT:64512:1000 ET:8"},
            }]},
            "198.18.10.4:1000": {"paths": [{
                "routeType": 2, "mac": lab.REMOTE_MAC, "ip": lab.REMOTE_IP,
                "peerId": lab.REMOTE_VTEP,
                "nexthops": [{"ip": lab.REMOTE_VTEP}],
                "extendedCommunity": {"string": "RT:64512:1000 ET:8"},
            }]}}
        })
        routes = lab.parse_frr_evpn_rib(frr)
        lab.find_frr_type2(routes, lab.LOCAL_MAC, lab.LOCAL_IP)
        lab.find_frr_type2(routes, lab.REMOTE_MAC, lab.REMOTE_IP)
        before = lab.parse_tunnel_counters("port  1: rx packets:10 tx packets:10")
        after = lab.parse_tunnel_counters("port  1: rx packets:11 tx packets:12")
        self.assertGreater(after["1"]["rx packets"], before["1"]["rx packets"])
        self.assertGreater(after["1"]["tx packets"], before["1"]["tx packets"])


class OwnedFixtureMixin:
    def _owned_fixture(self, *, execute):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        evidence = Path(directory.name)
        run_id = "offline-owned-state"
        fixture = lab.StandaloneSingleVtep(evidence, execute=execute, run_identity=run_id)
        (evidence / "standalone-single-vtep-ownership.json").write_text(json.dumps({
            "runID": run_id,
            "phase": "ready",
            "containers": {lab.OVN: "a" * 64, lab.EXTERNAL: "b" * 64},
            "chassisIdentities": {"speaker": {
                "systemID": "chassis-a",
                "sbUUID": "55555555-5555-5555-5555-555555555555",
            }},
        }))
        (evidence / f"{run_id}.lease").write_text(run_id)
        return fixture


class KernelIdentityContractTests(OwnedFixtureMixin, unittest.TestCase):
    @staticmethod
    def _ovs_response(payload):
        return lab.subprocess.CompletedProcess([], 0, payload, "")

    def test_parse_ovs_interface_inventory_handles_system_and_vxlan_rows(self):
        raw = json.dumps({
            "headings": ["_uuid", "name", "type", "ofport", "options", "error"],
            "data": [
                [["uuid", "11111111-1111-1111-1111-111111111111"], "evpnvx1000", "system", 7, ["map", []], ["set", []]],
                [["uuid", "22222222-2222-2222-2222-222222222222"], "tunnel-a", "vxlan", 8,
                 ["map", [["remote_ip", lab.REMOTE_VTEP], ["key", "1000"]]],
                 ["set", []]],
            ],
        })
        parsed = lab.parse_ovs_interface_identity(raw)
        self.assertEqual(parsed["evpnvx1000"]["type"], "system")
        self.assertEqual(parsed["evpnvx1000"]["ofport"], 7)
        self.assertEqual(parsed["evpnvx1000"]["options"], {})
        self.assertEqual(parsed["tunnel-a"]["options"]["remote_ip"], lab.REMOTE_VTEP)

    def test_verify_kernel_state_uses_explicit_import_mapping(self):
        fixture = self._owned_fixture(execute=False)
        installation_uid = "11111111-1111-1111-1111-111111111111"
        node_uid = "22222222-2222-2222-2222-222222222222"
        controller_id = "33333333-3333-3333-3333-333333333333"
        boot_id = "44444444-4444-4444-4444-444444444444"
        ownership_target = f"{boot_id}/ns-single-vtep"
        import_config = json.dumps({
            "Netlink": {
                "StateDirectory": "/tmp/single-vtep-state",
                "Recovery": {"Domain": {"InstallationUID": installation_uid, "NodeUID": node_uid}},
                "Networks": [{
                    "NetworkID": "single-vtep-ext",
                    "LogicalSwitch": "ls-single-vtep",
                    "VNI": 1000,
                    "BridgeDevice": "evpnbr1000",
                    "VXLANDevice": "evpnvx1000",
                }]
            }
        })
        bridge_state = json.dumps([{
            "ifname": "evpnbr1000",
            "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
            "linkinfo": {
                "info_kind": "bridge",
                "info_data": {},
            },
        }])
        state_vxlan = json.dumps([{
            "ifname": "evpnvx1000",
            "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
            "master": "evpnbr1000",
            "linkinfo": {
                "info_kind": "vxlan",
                "info_data": {
                    "id": 1000,
                    "local": lab.LOCAL_VTEP,
                    "port": 60100,
                },
            },
        }])
        ovs_inventory = json.dumps({
            "headings": ["_uuid", "name", "type", "ofport", "options", "error"],
            "data": [[
                ["uuid", "f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],
                "ovn-evpn-1000",
                "vxlan",
                7,
                ["map", [
                    ["local_ip", "flow"],
                    ["remote_ip", "flow"],
                    ["key", "flow"],
                    ["dst_port", "4789"],
                ]],
                ["set", []],
            ]],
        })
        ovs_ports = json.dumps({
            "headings": ["name", "interfaces", "external_ids"],
            "data": [[
                "ovn-evpn-1000",
                ["set", [["uuid", "f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],
                ["map", [["ovn-evpn-tunnel", "true"]]],
            ]],
        })
        runtime_config = json.dumps({
            "localChassis": "chassis-a",
            "installationUID": installation_uid,
            "nodeUID": node_uid,
        })
        import_journal = json.dumps({
            "Record": {
                "Pending": None,
                "Domain": {
                    "InstallationUID": installation_uid,
                    "NodeUID": node_uid,
                    "BootID": boot_id,
                    "NetworkNamespace": "ns-single-vtep",
                },
                "State": {
                    "Snapshot": {"Authoritative": True},
                    "Controller": controller_id,
                    "Target": ownership_target,
                    "Receipts": [{
                        "Controller": controller_id,
                        "Target": ownership_target,
                        "Endpoint": {
                            "MAC": lab.REMOTE_MAC,
                            "IP": lab.REMOTE_IP,
                            "RemoteVTEP": lab.REMOTE_VTEP,
                            "Routes": [{
                                "Route": {
                                    "Classification": "remote",
                                    "Source": {"NeighborIP": lab.REMOTE_VTEP},
                                    "NextHop": lab.REMOTE_VTEP,
                                }
                            }],
                        },
                        "Network": {
                            "NetworkID": "single-vtep-ext",
                            "VNI": 1000,
                            "BridgeDevice": "evpnbr1000",
                            "VXLANDevice": "evpnvx1000",
                        },
                        "FDB": {"ACK": True, "Status": "confirmed"},
                        "Neighbor": {"ACK": True, "Status": "confirmed"},
                    }],
                },
            },
        })
        responses = {
            ("cat", f"{lab.BASE}/runtime.json"): runtime_config,
            ("cat", f"{lab.BASE}/import.json"): import_config,
            ("cat", f"{lab.BASE}/import-receipts/receipts-v1/journal.json"): import_journal,
            ("cat", "/tmp/single-vtep-state/remote-netlink-owner"): f"{controller_id}\n{ownership_target}\n",
            ("ip", "-j", "-d", "link", "show", "dev", "evpnbr1000"): bridge_state,
            ("ip", "-j", "-d", "link", "show", "dev", "evpnvx1000"): state_vxlan,
            ("ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:system-id"): "\"chassis-a\"\n",
            ("ovn-sbctl", "--bare", "--no-heading", "--columns=_uuid",
             "find", "Chassis", "name=chassis-a"): "55555555-5555-5555-5555-555555555555\n",
            ("ovs-vsctl", "--format=json", "--columns=_uuid,name,type,ofport,options,error",
             "list", "Interface"): ovs_inventory,
            ("ovs-vsctl", "--format=json", "--columns=name,interfaces,external_ids",
             "list", "Port"): ovs_ports,
            ("ovs-vsctl", "port-to-br", "ovn-evpn-1000"): "br-int\n",
            ("bridge", "-j", "fdb", "show", "dev", "evpnvx1000"): json.dumps([{
                "mac": lab.REMOTE_MAC,
                "dst": lab.REMOTE_VTEP,
                "state": "permanent",
                "flags": ["self", "extern_learn"],
            }]),
            ("ip", "-j", "neigh", "show", "dev", "evpnbr1000"): json.dumps([{
                "dst": lab.REMOTE_IP,
                "lladdr": lab.REMOTE_MAC,
                "state": ["PERMANENT", "NOARP"],
            }]),
            ("ovs-ofctl", "dump-ports", "br-int"): "port 7: rx packets:0 tx packets:0\n",
        }

        def fake_ovn(*args, **kwargs):
            key = tuple(args)
            if key not in responses:
                raise AssertionError(f"unexpected OVN command: {key}")
            return self._ovs_response(responses[key])

        with mock.patch.object(fixture, "ovn", side_effect=fake_ovn):
            state = fixture.verify_kernel_state("baseline")
        self.assertEqual(state["name"], "evpnvx1000")
        self.assertEqual(state["bridgeDevice"], "evpnbr1000")
        self.assertEqual(state["nativeTunnel"]["name"], "ovn-evpn-1000")
        self.assertEqual(state["tunnel"]["ofport"], 7)

    def test_verify_kernel_state_rejects_missing_or_invalid_ovs_mapping(self):
        fixture = self._owned_fixture(execute=False)
        installation_uid = "11111111-1111-1111-1111-111111111111"
        node_uid = "22222222-2222-2222-2222-222222222222"
        controller_id = "33333333-3333-3333-3333-333333333333"
        boot_id = "44444444-4444-4444-4444-444444444444"
        ownership_target = f"{boot_id}/ns-single-vtep"
        import_config = json.dumps({
            "Netlink": {
                "StateDirectory": "/tmp/single-vtep-state",
                "Recovery": {"Domain": {"InstallationUID": installation_uid, "NodeUID": node_uid}},
                "Networks": [{
                    "NetworkID": "single-vtep-ext",
                    "LogicalSwitch": "ls-single-vtep",
                    "VNI": 1000,
                    "BridgeDevice": "evpnbr1000",
                    "VXLANDevice": "evpnvx1000",
                }],
            }
        })
        bridge_state = json.dumps([{
            "ifname": "evpnbr1000",
            "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
            "linkinfo": {"info_kind": "bridge", "info_data": {}},
        }])
        state_vxlan = json.dumps([{
            "ifname": "evpnvx1000",
            "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"],
            "master": "evpnbr1000",
            "linkinfo": {
                "info_kind": "vxlan",
                "info_data": {"id": 1000, "local": lab.LOCAL_VTEP, "port": 60100},
            },
        }])
        missing_inventory = json.dumps({
            "headings": ["_uuid", "name", "type", "ofport", "options", "error"],
            "data": [[
                ["uuid", "11111111-1111-1111-1111-111111111111"],
                "other-port", "vxlan", 3,
                ["map", [["remote_ip", "flow"], ["local_ip", "flow"], ["key", "flow"], ["dst_port", "4789"]]],
                ["set", []],
            ]],
        })
        missing_ports = json.dumps({
            "headings": ["name", "interfaces", "external_ids"],
            "data": [[
                "other-port",
                ["set", [["uuid", "11111111-1111-1111-1111-111111111111"]]],
                ["map", []],
            ]],
        })
        invalid_ofport_inventory = json.dumps({
            "headings": ["_uuid", "name", "type", "ofport", "options", "error"],
            "data": [[
                ["uuid", "f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],
                "ovn-evpn-1000", "vxlan", ["set", []],
                ["map", [["remote_ip", "flow"], ["local_ip", "flow"], ["key", "flow"], ["dst_port", "4789"]]],
                ["set", []],
            ]],
        })
        invalid_ofport_ports = json.dumps({
            "headings": ["name", "interfaces", "external_ids"],
            "data": [[
                "ovn-evpn-1000",
                ["set", [["uuid", "f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],
                ["map", [["ovn-evpn-tunnel", "true"]]],
            ]],
        })
        runtime_config = json.dumps({
            "localChassis": "chassis-a",
            "installationUID": installation_uid,
            "nodeUID": node_uid,
        })
        import_journal = json.dumps({
            "Record": {
                "Pending": None,
                "Domain": {
                    "InstallationUID": installation_uid,
                    "NodeUID": node_uid,
                    "BootID": boot_id,
                    "NetworkNamespace": "ns-single-vtep",
                },
                "State": {
                    "Snapshot": {"Authoritative": True},
                    "Controller": controller_id,
                    "Target": ownership_target,
                    "Receipts": [{
                        "Controller": controller_id,
                        "Target": ownership_target,
                        "Endpoint": {
                            "MAC": lab.REMOTE_MAC,
                            "IP": lab.REMOTE_IP,
                            "RemoteVTEP": lab.REMOTE_VTEP,
                            "Routes": [{
                                "Route": {
                                    "Classification": "remote",
                                    "Source": {"NeighborIP": lab.REMOTE_VTEP},
                                    "NextHop": lab.REMOTE_VTEP,
                                }
                            }],
                        },
                        "Network": {
                            "NetworkID": "single-vtep-ext",
                            "VNI": 1000,
                            "BridgeDevice": "evpnbr1000",
                            "VXLANDevice": "evpnvx1000",
                        },
                        "FDB": {"ACK": True, "Status": "confirmed"},
                        "Neighbor": {"ACK": True, "Status": "confirmed"},
                    }],
                },
            },
        })
        base_responses = {
            ("cat", f"{lab.BASE}/runtime.json"): runtime_config,
            ("cat", f"{lab.BASE}/import.json"): import_config,
            ("cat", f"{lab.BASE}/import-receipts/receipts-v1/journal.json"): import_journal,
            ("cat", "/tmp/single-vtep-state/remote-netlink-owner"): f"{controller_id}\n{ownership_target}\n",
            ("ip", "-j", "-d", "link", "show", "dev", "evpnbr1000"): bridge_state,
            ("ip", "-j", "-d", "link", "show", "dev", "evpnvx1000"): state_vxlan,
            ("ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:system-id"): "\"chassis-a\"\n",
            ("ovn-sbctl", "--bare", "--no-heading", "--columns=_uuid",
             "find", "Chassis", "name=chassis-a"): "55555555-5555-5555-5555-555555555555\n",
            ("bridge", "-j", "fdb", "show", "dev", "evpnvx1000"): json.dumps([{
                "mac": lab.REMOTE_MAC,
                "dst": lab.REMOTE_VTEP,
                "state": "permanent",
                "flags": ["self", "extern_learn"],
            }]),
            ("ip", "-j", "neigh", "show", "dev", "evpnbr1000"): json.dumps([{
                "dst": lab.REMOTE_IP,
                "lladdr": lab.REMOTE_MAC,
                "state": ["PERMANENT", "NOARP"],
            }]),
            ("ovs-ofctl", "dump-ports", "br-int"): "port 7: rx packets:0 tx packets:0\n",
        }

        def run_with_inventory(inventory, ports):
            responses = dict(base_responses)
            responses[("ovs-vsctl", "--format=json", "--columns=_uuid,name,type,ofport,options,error",
                   "list", "Interface")] = inventory
            responses[("ovs-vsctl", "--format=json", "--columns=name,interfaces,external_ids",
                   "list", "Port")] = ports

            def fake_ovn(*args, **kwargs):
                key = tuple(args)
                if key not in responses:
                    raise AssertionError(f"unexpected OVN command: {key}")
                return self._ovs_response(responses[key])

            with mock.patch.object(fixture, "ovn", side_effect=fake_ovn):
                fixture.verify_kernel_state("baseline")

        with self.assertRaisesRegex(lab.LabError, "missing expected ovn-evpn-tunnel=true native tunnel"):
            run_with_inventory(missing_inventory, missing_ports)
        with self.assertRaisesRegex(lab.LabError, "native EVPN OVS tunnel ofport is pending assignment"):
            run_with_inventory(invalid_ofport_inventory, invalid_ofport_ports)

    def test_native_tunnel_observer_rejects_ambiguous_invalid_and_error_states(self):
        state_vxlan_name = "evpnvx1000"
        interfaces = {
            "headings": ["_uuid", "name", "type", "ofport", "options", "error"],
            "data": [[
                ["uuid", "a7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],
                "ovn-evpn-1000", "vxlan", 7,
                ["map", [["local_ip", "flow"], ["remote_ip", "flow"], ["key", "flow"], ["dst_port", "4789"]]],
                ["set", []],
            ]],
        }
        ports = {
            "headings": ["name", "interfaces", "external_ids"],
            "data": [[
                "ovn-evpn-1000",
                ["set", [["uuid", "a7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],
                ["map", [["ovn-evpn-tunnel", "true"]]],
            ]],
        }
        pending_interfaces = copy.deepcopy(interfaces)
        pending_interfaces["data"][0][3] = ["set", []]
        pending = lab.observe_native_ovs_tunnel_identity(
            json.dumps(pending_interfaces),
            json.dumps(ports),
            state_vxlan_name,
        )
        self.assertFalse(pending["ready"])
        self.assertIn("pending assignment", pending["pendingReason"])

        with_error = copy.deepcopy(interfaces)
        with_error["data"][0][5] = ["set", ["tx queue down"]]
        with self.assertRaisesRegex(lab.LabError, "reports an error"):
            lab.observe_native_ovs_tunnel_identity(
                json.dumps(with_error),
                json.dumps(ports),
                state_vxlan_name,
            )

        wrong_config = copy.deepcopy(interfaces)
        wrong_config["data"][0][4] = ["map", [["local_ip", "flow"], ["remote_ip", "flow"], ["key", "flow"], ["dst_port", "60000"]]]
        with self.assertRaisesRegex(lab.LabError, "dst_port must be 4789"):
            lab.observe_native_ovs_tunnel_identity(
                json.dumps(wrong_config),
                json.dumps(ports),
                state_vxlan_name,
            )

        ambiguous_interfaces = copy.deepcopy(interfaces)
        ambiguous_interfaces["data"].append([
            ["uuid", "b7f35ac2-8fbe-41f0-b1a0-c7628fbe2828"],
            "ovn-evpn-1000-second", "vxlan", 8,
            ["map", [["local_ip", "flow"], ["remote_ip", "flow"], ["key", "flow"], ["dst_port", "4789"]]],
            ["set", []],
        ])
        ambiguous_ports = copy.deepcopy(ports)
        ambiguous_ports["data"].append([
            "ovn-evpn-1000-second",
            ["set", [["uuid", "b7f35ac2-8fbe-41f0-b1a0-c7628fbe2828"]]],
            ["map", [["ovn-evpn-tunnel", "true"]]],
        ])
        with self.assertRaisesRegex(lab.LabError, "identity is ambiguous"):
            lab.observe_native_ovs_tunnel_identity(
                json.dumps(ambiguous_interfaces),
                json.dumps(ambiguous_ports),
                state_vxlan_name,
            )

    def test_exact_output_port_parsing_does_not_confuse_suffix_ports(self):
        self.assertEqual(lab.parse_ovs_flow_output_ports("set_field:1->reg0,output:7,output:70"), [7, 70])
        ports = lab.parse_ovs_flow_output_ports("mod_dl_dst:00:11:22:33:44:55,output:70")
        self.assertNotIn(7, ports)

    def test_structured_gobgp_neighbor_state_observation(self):
        established = json.dumps([
            {
                "conf": {"neighbor_address": lab.REMOTE_VTEP},
                "state": {"session_state": 6, "peer_asn": 64512},
            }
        ])
        state = lab.parse_gobgp_neighbor_state(established, lab.REMOTE_VTEP)
        self.assertEqual(state["peer"], lab.REMOTE_VTEP)
        self.assertEqual(state["sessionState"], 6)
        not_established = json.dumps([
            {
                "conf": {"neighbor_address": lab.REMOTE_VTEP},
                "state": {"session_state": 3},
            }
        ])
        with self.assertRaisesRegex(lab.LabError, "not established"):
            lab.parse_gobgp_neighbor_state(not_established, lab.REMOTE_VTEP)

    def test_numeric_afi_safi_evpn_family_is_accepted(self):
        established = json.dumps([
            {
                "conf": {"neighbor_address": lab.REMOTE_VTEP},
                "state": {"session_state": 6, "peer_asn": 64512},
                "afi_safis": [
                    {
                        "config": {"family": {"afi": 25, "safi": 70}, "enabled": True},
                        "state": {"family": {"afi": 25, "safi": 70}, "enabled": True},
                    }
                ],
            }
        ])
        state = lab.parse_gobgp_neighbor_state(established, lab.REMOTE_VTEP)
        self.assertTrue(state["evpnFamilyReady"])

    def test_execute_authorization_accepts_consumed_path_when_source_was_renamed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            authorization = root / "single-vtep.json"
            consumed = root / "single-vtep.json.consumed"
            consumed.write_text("{\"runID\":\"single-vtep-fixture-attempt03\"}")
            consumed.chmod(0o600)
            fake_context = types.ModuleType("infrastructure.context")
            observed = {}

            class FakeContextError(RuntimeError):
                pass

            def fake_load_authorization(path, consumed=False, expected_scope="standalone-type2"):
                observed["path"] = Path(path)
                observed["consumed"] = consumed
                observed["expected_scope"] = expected_scope
                return {"runID": "single-vtep-fixture-attempt03"}

            fake_context.ContextError = FakeContextError
            fake_context.load_authorization = fake_load_authorization
            fake_context.ExclusiveLease = object
            with mock.patch.dict(lab.sys.modules, {"infrastructure.context": fake_context}):
                doc = lab.parse_authorization(authorization, root)
            self.assertEqual(doc["runID"], "single-vtep-fixture-attempt03")
            self.assertEqual(observed["path"], consumed)
            self.assertTrue(observed["consumed"])


class LifecycleFailurePropagationTests(OwnedFixtureMixin, unittest.TestCase):
    class _FakeProcess:
        def __init__(self, *, pid=1234, running=False, returncode=0):
            self.pid = pid
            self._running = running
            self._returncode = returncode
            self.returncode = None if running else returncode
            self.signal_sent = None
            self.killed = False

        def poll(self):
            return None if self._running else self._returncode

        def wait(self, timeout=None):
            self._running = False
            self.returncode = self._returncode
            return self._returncode

        def send_signal(self, sig):
            self.signal_sent = sig
            self._running = False
            self.returncode = self._returncode

        def kill(self):
            self.killed = True
            self._running = False
            self.returncode = self._returncode

    def _write_receipt(self, evidence, *, container_id=None):
        cid = container_id or ("a" * 64)
        run_id = "q1104a1"
        (evidence / "standalone-single-vtep-ownership.json").write_text(json.dumps({
            "runID": run_id,
            "containers": {
                lab.OVN: cid,
                lab.EXTERNAL: "b" * 64,
            },
        }))
        (evidence / f"{run_id}.lease").write_text(run_id)

    def test_vm_side_capture_command_uses_nsenter_and_underlay_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = lab.StandaloneSingleVtep(Path(directory), execute=True)
            target = {
                "container": lab.OVN,
                "containerID": "a" * 64,
                "pid": 4321,
                "pidStartTime": "99",
                "netns": {"path": "/proc/4321/ns/net", "link": "net:[123]", "inode": "123"},
            }
            captured_commands = []
            fake_process = self._FakeProcess(pid=9876, running=False, returncode=0)

            def fake_popen(command, **kwargs):
                captured_commands.append((command, kwargs))
                return fake_process

            with mock.patch.object(lab.subprocess, "Popen", side_effect=fake_popen):
                capture = fixture.start_vm_capture(
                    target=target,
                    side="ovn",
                    label="baseline",
                    pcap_path=Path(directory) / "baseline-ovn-underlay.pcap",
                    capture_filter="udp port 4789",
                )
            command = captured_commands[0][0]
            self.assertIn("/bin/sh", command)
            script = command[command.index("-ec") + 1]
            self.assertIn("/usr/bin/nsenter --net=/proc/self/fd/3 --", script)
            self.assertIn("/usr/bin/tcpdump", script)
            self.assertNotIn("-c 12", script)
            self.assertIn(f"ulimit -f {lab.CAPTURE_FILE_LIMIT_BLOCKS}", script)
            self.assertIn(f"--kill-after=5 {lab.CAPTURE_TIMEOUT_SECONDS}", script)
            self.assertEqual(command[-1], "udp port 4789")
            self.assertTrue(str(capture["logPath"]).endswith("baseline-ovn-capture.log"))
            fixture.stop_capture_processes([capture])

    def test_vm_side_capture_selects_second_underlay_interface_and_readiness(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = lab.StandaloneSingleVtep(Path(directory), execute=True)
            target = {"container": lab.OVN, "containerID": "a" * 64, "pid": 4321,
                      "pidStartTime": "99", "netns": {"link": "net:[123]", "inode": "123"}}
            fake_process = self._FakeProcess(pid=9876, running=False, returncode=0)
            with mock.patch.object(lab.subprocess, "Popen", return_value=fake_process) as popen:
                capture = fixture.start_vm_capture(target, "geneve", "baseline", Path(directory) / "geneve.pcap",
                                                   "udp port 6081", capture_interface="eth2")
                command = popen.call_args.args[0]
                self.assertEqual(command[-2:], ["eth2", "udp port 6081"])
                self.assertIn('-i "$capture_interface"', command[command.index("-ec") + 1])
                self.assertEqual(capture["interface"], "eth2")
                with self.assertRaisesRegex(RuntimeError, "unsupported underlay capture interface"):
                    fixture.start_vm_capture(target, "bad", "baseline", Path(directory) / "bad.pcap",
                                             "udp port 6081", capture_interface="any")
            fixture.stop_capture_processes([capture])
            capture["process"] = mock.Mock()
            capture["process"].poll.return_value = None
            with mock.patch.object(fixture, "_capture_log_tail", return_value="listening on eth2, link-type EN10MB"):
                fixture.wait_capture_ready(capture, timeout=1)
            with mock.patch.object(fixture, "_capture_log_tail", return_value="listening on eth1, link-type EN10MB"), \
                 mock.patch.object(lab.time, "monotonic", side_effect=[0, 0, 2]), mock.patch.object(lab.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "timed out waiting"):
                    fixture.wait_capture_ready(capture, timeout=1)

    def test_capture_active_guard_rejects_early_termination(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)
        with tempfile.TemporaryDirectory() as directory:
            fixture.evidence = Path(directory)
            log_path = fixture.evidence / "ovn-capture.log"
            log_path.write_text("capture exited unexpectedly\n", encoding="utf-8")
            capture = {
                "side": "ovn",
                "logPath": log_path,
                "process": self._FakeProcess(running=False, returncode=1),
            }
            with self.assertRaisesRegex(lab.LabError, "terminated before reverse traffic generation"):
                fixture.assert_capture_active(capture, "reverse traffic generation")

    def test_invalid_or_mismatched_owned_container_identity_blocks_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            fixture = lab.StandaloneSingleVtep(evidence, execute=True)
            self._write_receipt(evidence, container_id="not-a-full-id")
            receipt = fixture.load_ownership_receipt()
            with self.assertRaisesRegex(lab.LabError, "invalid owned container identity"):
                fixture.resolve_capture_target(receipt, lab.OVN)

            self._write_receipt(evidence, container_id="a" * 64)
            receipt = fixture.load_ownership_receipt()
            outputs = [
                lab.subprocess.CompletedProcess([], 0, f"{'a'*64} true 222 /{lab.OVN}\n", ""),
                lab.subprocess.CompletedProcess([], 0, f"{'b'*64}\n", ""),
            ]
            with mock.patch.object(fixture, "host", side_effect=outputs), \
                    mock.patch.object(fixture, "_proc_start_time", return_value="10"), \
                    mock.patch.object(fixture, "_proc_netns_identity", return_value={
                "path": "/proc/222/ns/net", "link": "net:[10]", "inode": "10"
                    }):
                with self.assertRaisesRegex(lab.LabError, "owned container identity mismatch"):
                    fixture.resolve_capture_target(receipt, lab.OVN)

    def test_stale_pid_or_namespace_identity_blocks_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = lab.StandaloneSingleVtep(Path(directory), execute=True)
            target = {
                "container": lab.OVN,
                "containerID": "a" * 64,
                "pid": 999,
                "pidStartTime": "12345",
                "netns": {
                    "path": "/proc/999/ns/net",
                    "link": "net:[999]",
                    "inode": "999",
                },
            }
            with mock.patch.object(fixture, "host", return_value=lab.subprocess.CompletedProcess(
                    [], 0, f"{'a'*64} true 999\n", "")), \
                    mock.patch.object(fixture, "_proc_start_time", return_value="12346"):
                with self.assertRaisesRegex(lab.LabError, "process identity changed"):
                    fixture.verify_capture_target_identity(target)
            with mock.patch.object(fixture, "host", return_value=lab.subprocess.CompletedProcess(
                    [], 0, f"{'a'*64} true 999\n", "")), \
                    mock.patch.object(fixture, "_proc_start_time", return_value="12345"), \
                    mock.patch.object(fixture, "_proc_netns_identity",
                                      return_value={"path": "/proc/999/ns/net",
                                                    "link": "net:[9999]",
                                                    "inode": "9999"}):
                with self.assertRaisesRegex(lab.LabError, "network namespace identity changed"):
                    fixture.verify_capture_target_identity(target)

    def test_capture_cleanup_runs_when_dataplane_capture_fails(self):
        fixture = self._owned_fixture(execute=True)
        with mock.patch.object(fixture, "external",
                               return_value=lab.subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(fixture, "gobgp_rib",
                                  return_value=[{"mac": lab.REMOTE_MAC, "ip": lab.REMOTE_IP}]), \
                mock.patch.object(
                    lab,
                    "execute_common_attributed_forwarding_test",
                    side_effect=RuntimeError("capture completion failure"),
                ):
            with self.assertRaisesRegex(lab.LabError, "capture completion failure"):
                fixture.verify_dataplane("failure")

    def test_decode_path_uses_captured_evidence_files(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)
        with tempfile.TemporaryDirectory() as directory:
            fixture.evidence = Path(directory)
            local = fixture.evidence / "baseline-ovn-underlay.pcap"
            remote = fixture.evidence / "baseline-external-underlay.pcap"
            local.write_bytes(b"\xd4\xc3\xb2\xa1" + b"\x00" * 64)
            remote.write_bytes(b"\xd4\xc3\xb2\xa1" + b"\x00" * 64)
            packet_evidence = {
                "sha256": "deadbeef",
                "pcapIntegrity": {"structurallyValid": True, "recordCount": 2,
                                  "decodedPacketCount": 2},
                "packets": [
                    {
                        "outerSource": lab.LOCAL_VTEP,
                        "outerDestination": lab.REMOTE_VTEP,
                        "sourceMac": lab.LOCAL_MAC,
                        "destinationMac": lab.REMOTE_MAC,
                        "sourceIp": lab.LOCAL_IP,
                        "destinationIp": lab.REMOTE_IP,
                        "vni": lab.VNI,
                        "type": 8,
                        "id": 1,
                        "seq": 1,
                    },
                    {
                        "outerSource": lab.REMOTE_VTEP,
                        "outerDestination": lab.LOCAL_VTEP,
                        "sourceMac": lab.REMOTE_MAC,
                        "destinationMac": lab.LOCAL_MAC,
                        "sourceIp": lab.REMOTE_IP,
                        "destinationIp": lab.LOCAL_IP,
                        "vni": lab.VNI,
                        "type": 0,
                        "id": 1,
                        "seq": 1,
                    },
                ],
            }
            fake_module = types.SimpleNamespace(
                decode_vxlan=mock.Mock(return_value=packet_evidence)
            )
            adapter = lab.build_standalone_single_vtep_forwarding_adapter(fixture)
            with mock.patch.dict("sys.modules", {"external_frr": fake_module}):
                adapter.read_captured_packet_data({"pcapPath": str(local)})
                adapter.read_captured_packet_data({"pcapPath": str(remote)})
            called_paths = [Path(call.args[0]) for call in fake_module.decode_vxlan.call_args_list]
            self.assertEqual(called_paths, [local, remote])

    def test_multistage_remote_forwarding_observation_is_accepted(self):
        fixture = self._owned_fixture(execute=True)
        expected = {"paths": [{"pathID": "a-to-external-vxlan"}], "status": "PASS"}
        with mock.patch.object(fixture, "external",
                               return_value=lab.subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(fixture, "gobgp_rib",
                                  return_value=[{"mac": lab.REMOTE_MAC, "ip": lab.REMOTE_IP}]), \
                mock.patch.object(
                    lab,
                    "execute_common_attributed_forwarding_test",
                    return_value=expected,
                ):
            self.assertEqual(fixture.verify_dataplane("baseline"), expected)

    def test_proc_stat_parser_handles_spaces_in_comm(self):
        raw = "999 (tcpdump worker) " + " ".join(["S"] + ["0"] * 18 + ["12345"])
        self.assertEqual(lab.StandaloneSingleVtep._parse_proc_start_time(raw, 999), "12345")

    def test_unrelated_port_advancement_is_rejected(self):
        before = lab.parse_tunnel_counters("port 7: rx packets:10 tx packets:10")
        after = lab.parse_tunnel_counters("port 7: rx packets:11 tx packets:11")
        exact_before = lab.parse_tunnel_counters("port 9: rx packets:20 tx packets:20")
        exact_after = lab.parse_tunnel_counters("port 9: rx packets:20 tx packets:20")
        unrelated_advanced = after["7"]["rx packets"] > before["7"]["rx packets"]
        exact_advanced = exact_after["9"]["rx packets"] > exact_before["9"]["rx packets"]
        self.assertTrue(unrelated_advanced)
        self.assertFalse(exact_advanced)

    def test_local_flow_zero_is_valid_with_actual_remote_forwarding(self):
        flow_dump = "cookie=0, duration=1.0s, table=0, n_packets=3, "
        flow_dump += "in_port=1,dl_dst=02:00:00:fa:00:65 actions=set_field:198.18.10.4->tun_dst,output:7"
        flows = lab.parse_ovs_flows(flow_dump)
        local_flow_count = 0
        remote = [flow for flow in flows
                  if flow["match"].get("dl_dst") == lab.REMOTE_MAC]
        self.assertTrue(remote)
        self.assertIn("output:7", remote[0]["actions"])
        self.assertEqual(local_flow_count, 0)

    def test_missing_container_or_missing_tunnel_state_fails(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=False)
        with mock.patch.object(lab, "docker_exec",
                               return_value=lab.subprocess.CompletedProcess([], 1, "", "missing")):
            with self.assertRaises(lab.LabError):
                fixture.run()

    def test_withdraw_and_readd_require_execute_authorization(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=False)
        with self.assertRaisesRegex(lab.LabError, "--execute"):
            fixture.withdraw(2)
        with self.assertRaisesRegex(lab.LabError, "--execute"):
            fixture.readd(3, 2)

    def test_packet_capture_decode_failure_is_not_passed_through(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)
        with tempfile.TemporaryDirectory() as directory:
            fixture.evidence = Path(directory)
            self._write_receipt(fixture.evidence)
            state = {"fdb": [{"mac": lab.REMOTE_MAC, "dst": lab.REMOTE_VTEP}],
                     "neighbor": [{"dst": lab.REMOTE_IP, "lladdr": lab.REMOTE_MAC}],
                     "tunnel": {"ofport": 7, "name": "ovn-evpn-1000"},
                     "countersBefore": {"7": {"rx packets": 0, "tx packets": 0}},
                     "name": "evpnvx1000"}
            with mock.patch.object(fixture, "verify_kernel_state",
                                   return_value=state), \
                    mock.patch.object(fixture, "verify_capture_prereqs"), \
                    mock.patch.object(fixture, "load_ownership_receipt",
                                      return_value=fixture.load_ownership_receipt()), \
                    mock.patch.object(fixture, "resolve_capture_target",
                                      side_effect=lab.LabError("capture unavailable")), \
                    mock.patch.object(lab, "docker_exec",
                                      side_effect=lab.LabError("capture unavailable")):
                with self.assertRaisesRegex(lab.LabError, "capture unavailable"):
                    fixture.verify_dataplane("failure")

    def test_missing_or_invalid_packet_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = lab.StandaloneSingleVtep(Path(directory), execute=True)
            with mock.patch.object(fixture, "verify_kernel_state",
                                   return_value={"fdb":[],"neighbor":[],"tunnel":{"ofport":7},
                                                 "countersBefore":{}, "name":"evpnvx"}), \
                    mock.patch.object(fixture, "external",
                                   return_value=lab.subprocess.CompletedProcess([],0,"","")), \
                    mock.patch.object(fixture, "gobgp_rib",
                                   return_value=[{"mac":lab.REMOTE_MAC,"ip":lab.REMOTE_IP}]), \
                    mock.patch.object(fixture, "verify_control_plane"):
                with self.assertRaises(lab.LabError):
                    fixture.verify_dataplane("missing")


    def test_authorization_is_regular_private_and_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auth.json"
            path.write_text(json.dumps({"scope": "standalone-type2"}))
            path.chmod(0o600)
            evidence = Path(directory)/"evidence"
            evidence.mkdir(mode=0o700)
            with self.assertRaises(lab.LabError):
                lab.parse_authorization(path, evidence)
            path.write_text(json.dumps({"scope": "multi-vtep"}))
            with self.assertRaises(lab.LabError):
                lab.parse_authorization(path, evidence)


class RouteDistinguisherContractTests(unittest.TestCase):
    def test_only_the_configured_type0_distinguisher_is_accepted(self):
        for rd in ({"type": 0, "admin": 64512, "assigned": 1000},
                   {"type": 0, "admin": "64512", "assigned": 1000}):
            self.assertTrue(lab.local_route_distinguisher_matches(rd), rd)
        for rd in (
            None, "64512:1000", [], {},
            {"type": 1, "admin": lab.LOCAL_VTEP, "assigned": 1000},
            {"type": 1, "admin": "64512", "assigned": 1000},
            {"type": 2, "admin": 64512, "assigned": 1000},
            {"type": 0, "admin": 64513, "assigned": 1000},
            {"type": 0, "admin": "64512x", "assigned": 1000},
            {"type": 0, "admin": True, "assigned": 1000},
            {"type": 0, "admin": 64512, "assigned": 1001},
            {"type": 0, "admin": 64512, "assigned": "1000"},
            {"type": 0, "admin": 64512, "assigned": True},
            {"type": 0, "admin": 64512},
        ):
            self.assertFalse(lab.local_route_distinguisher_matches(rd), rd)

    def test_configured_rd_matches_exported_route_distinguisher(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "infrastructure/standalone_configs" / "export.json").read_text())
        asn, assigned = config["Networks"][0]["RouteDistinguisher"].split(":")
        self.assertEqual((int(asn), int(assigned)), (lab.LOCAL_RD_ASN, lab.LOCAL_RD_ASSIGNED))

    def test_control_plane_rejects_wrong_local_or_survivor_distinguisher(self):
        def route(mac, ip, rd):
            return {"mac": mac, "ip": ip, "rd": rd, "nexthop": lab.LOCAL_VTEP, "afi": 25, "safi": 70,
                    "labels": [lab.VNI], "routeTargets": [lab.RT], "vxlan": True, "peer": ""}
        good = {"type": 0, "admin": 64512, "assigned": 1000}
        bad = {"type": 1, "admin": lab.LOCAL_VTEP, "assigned": 1000}
        for local_rd, survivor_rd, accepted in ((good, good, True), (bad, good, False), (good, bad, False)):
            fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=False)
            routes = [route(lab.LOCAL_MAC, lab.LOCAL_IP, local_rd),
                      route(lab.SURVIVOR_MAC, lab.SURVIVOR_IP, survivor_rd)]
            frr = [{"mac": mac, "ip": ip, "nexthops": [lab.LOCAL_VTEP],
                    "communities": "RT:64512:1000 ET:8"}
                   for mac, ip in ((lab.LOCAL_MAC, lab.LOCAL_IP), (lab.SURVIVOR_MAC, lab.SURVIVOR_IP))]
            with mock.patch.object(
                    fixture,
                    "bgp_session_established",
                    return_value={
                        "peer": lab.REMOTE_VTEP,
                        "sessionState": 6,
                        "peerASN": 64512,
                        "evpnFamilyReady": True,
                    },
            ), \
                    mock.patch.object(fixture, "gobgp_rib", return_value=routes), \
                    mock.patch.object(fixture, "frr_rib", return_value=frr):
                if accepted:
                    fixture.verify_control_plane("baseline", require_remote=False)
                else:
                    with self.assertRaisesRegex(lab.LabError, "route distinguisher"):
                        fixture.verify_control_plane("baseline", require_remote=False)


class DynamicLifecyclePolicyTests(unittest.TestCase):
    UUID_LOCAL = "5d2cbfb5-5d8b-4c63-9f27-0d3f8a1f1d11"
    UUID_SURVIVOR = "9a7c0f06-1b0e-4a62-8f0a-7d9c3b4e2a22"

    def policy(self, revision=1, generation=1):
        return {"revision": revision, "endpoints": [
            {"endpointID": "single-vtep-local-endpoint", "attachmentGeneration": generation},
            {"endpointID": "single-vtep-survivor-endpoint", "attachmentGeneration": 1},
        ]}

    def test_revisions_and_generation_strictly_increase_from_live_policy(self):
        self.assertEqual(lab.lifecycle_plan(self.policy()), (2, 3, 2))
        self.assertEqual(lab.lifecycle_plan(self.policy(revision=3, generation=2)), (4, 5, 3))

    def test_invalid_live_policy_fails_closed_with_lab_error(self):
        missing_local = self.policy()
        missing_local["endpoints"] = missing_local["endpoints"][1:]
        duplicate_local = self.policy()
        duplicate_local["endpoints"].append(dict(duplicate_local["endpoints"][0]))
        for policy in (
            None, [], {}, self.policy(revision=0), self.policy(revision="1"),
            self.policy(revision=True), self.policy(generation=0), self.policy(generation="1"),
            self.policy(generation=None), missing_local, duplicate_local,
        ):
            with self.assertRaises(lab.LabError, msg=policy):
                lab.lifecycle_plan(policy)

    def test_readd_bumps_ovn_generation_before_authorizing_it(self):
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)
        calls = []
        def ovn(*args, **kw):
            calls.append(args)
            value = "11111111-1111-4111-8111-111111111111" if args[0] == "cat" else "22222222-2222-4222-8222-222222222222"
            return lab.subprocess.CompletedProcess(args, 0, value, "")
        with mock.patch.object(fixture, "ovn", side_effect=ovn), \
                mock.patch.object(lab, "wait_for"):
            fixture.readd(5, 3)
        self.assertIn(("ovn-nbctl", "lsp-del", "single-vtep-local"), calls)
        self.assertIn(("ovn-nbctl", "lsp-add", "ls-single-vtep", "single-vtep-local"), calls)
        self.assertTrue(any(args[:2] == ("sh", "-ec") and "22222222-2222-4222-8222-222222222222" in args[2] for args in calls[:-1]))
        self.assertTrue(any(args[0] == "ovn-sbctl" and "Chassis" in args for args in calls[:-1]))
        self.assertIn("'attachmentGeneration':3", calls[-1][2])
        calls.clear()
        for revision, generation in ((0, 2), (True, 2), (3, 0), (3, True), (3, "2"), (3, None)):
            with self.assertRaises(lab.LabError):
                fixture.readd(revision, generation)
        self.assertEqual(calls, [], "invalid generation reached OVN")

    def run_readd_script(self, revision, generation, local_uuid, survivor_uuid):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "policy.json").write_text(json.dumps(
                {"revision": 2, "version": 1, "endpoints": []}))
            (base / "port.uuid").write_text(local_uuid)
            (base / "survivor.port.uuid").write_text(survivor_uuid)
            script = lab.readd_policy_script(revision, generation, base=str(base))
            body = script.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
            result = lab.subprocess.run(["python3", "-B", "-"], input=body, text=True,
                                        capture_output=True, check=False)
            policy = json.loads((base / "policy.json").read_text()) if result.returncode == 0 else None
            return result, policy

    def test_readd_policy_uses_exact_uuid_evidence_revision_and_generation(self):
        for suffix in ("", "\n"):
            result, policy = self.run_readd_script(
                4, 2, self.UUID_LOCAL + suffix, self.UUID_SURVIVOR + suffix)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(policy["revision"], 4)
            local, survivor = policy["endpoints"]
            self.assertEqual((local["attachmentGeneration"], local["logicalSwitchPortUUID"]),
                             (2, self.UUID_LOCAL))
            self.assertEqual((survivor["attachmentGeneration"], survivor["logicalSwitchPortUUID"]),
                             (1, self.UUID_SURVIVOR))

    def test_readd_policy_rejects_malformed_uuid_evidence(self):
        for bad in (self.UUID_LOCAL + "n", self.UUID_LOCAL.upper(), "\"" + self.UUID_LOCAL + "\"",
                    "x" + self.UUID_LOCAL, "", self.UUID_LOCAL[:-1]):
            result, policy = self.run_readd_script(4, 2, bad, self.UUID_SURVIVOR)
            self.assertNotEqual(result.returncode, 0, bad)
            self.assertIn("invalid LSP UUID evidence", result.stderr)

    def test_setup_provisions_exact_uuid_files_and_mac_ip_advertisement(self):
        setup = (Path(__file__).resolve().parents[1] / "profiles/standalone_single_vtep/setup.sh").read_text()
        self.assertIn("printf '%s' '\"$port_uuid\"' >/run/evpn-node-agent/single-vtep/port.uuid", setup)
        self.assertIn("printf '%s' '\"$survivor_port_uuid\"' >/run/evpn-node-agent/single-vtep/survivor.port.uuid", setup)
        self.assertNotIn("printf '%s\\n' '\"$port_uuid\"'", setup)
        self.assertIn('-c "neighbor 198.18.10.2 activate" -c "advertise-all-vni"', setup)
        self.assertNotIn('-c "advertise-svi-ip"', setup)
        self.assertIn('-c "no advertise-svi-ip"', setup)
        self.assertIn('-c "no advertise-default-gw"', setup)

    def test_dataplane_publishes_endpoint_neighbor_before_waiting_for_remote_import(self):
        order = []
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)
        def external(*args, **kwargs):
            order.append(args)
            return lab.subprocess.CompletedProcess([], 0, "", "")
        def wait_for(predicate, description, timeout=120):
            order.append(("wait", description))
            raise lab.LabError("stop after remote import wait")
        with mock.patch.object(fixture, "external", side_effect=external), \
                mock.patch.object(lab, "wait_for", side_effect=wait_for):
            with self.assertRaisesRegex(lab.LabError, "stop after remote import wait"):
                fixture.verify_dataplane("active")
        self.assertIn(("ip", "neigh", "replace", lab.REMOTE_IP, "lladdr", lab.REMOTE_MAC,
                       "dev", "br1000", "nud", "permanent"), order)
        self.assertLess(order.index(("ip", "neigh", "replace", lab.REMOTE_IP, "lladdr", lab.REMOTE_MAC,
                                     "dev", "br1000", "nud", "permanent")),
                        next(i for i, item in enumerate(order) if item[0] == "wait"))

    def test_shared_adapter_provisions_external_neighbor_before_external_ping(self):
        order = []
        fixture = lab.StandaloneSingleVtep(Path("/tmp"), execute=True)

        def ovn(*_args, **_kwargs):
            return lab.subprocess.CompletedProcess([], 0, "", "")

        def external(*args, **_kwargs):
            order.append(args)
            return lab.subprocess.CompletedProcess([], 0, "", "")

        with mock.patch.object(fixture, "ovn", side_effect=ovn), \
                mock.patch.object(fixture, "external", side_effect=external):
            adapter = lab.build_standalone_single_vtep_forwarding_adapter(fixture)
            profile = lab.build_standalone_single_vtep_forwarding_profile()
            path = next(item for item in profile.paths if item.path_id == "external-to-a-vxlan")
            adapter.generate_workload_traffic(path)

        replace_call = (
            "ip", "neigh", "replace",
            path.source_workload_ip, "lladdr", path.source_workload_mac,
            "dev", "br1000", "nud", "permanent",
        )
        ping_call = (
            "ip", "netns", "exec", "single-vtep-external",
            "ping", "-n", "-c", "3", "-W", "3", path.destination_workload_ip,
        )
        self.assertIn(replace_call, order)
        self.assertIn(ping_call, order)
        self.assertLess(order.index(replace_call), order.index(ping_call))


if __name__ == "__main__":
    unittest.main()
