#!/usr/bin/env python3
"""Offline regressions for Standalone Single-VTEP runtime controller and cleanup contracts."""

import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_CONTROLLER = ROOT / "infrastructure/runtime_controller.sh"
CLEANUP = ROOT / "profiles/standalone_single_vtep/cleanup.sh"


DOCKER_CONTROLLER_MOCK = """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

args = sys.argv[1:]
mode = os.environ.get("MOCK_MODE", "ready")
log = Path(os.environ["MOCK_LOG"])
with log.open("a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\\n")

if args[:2] != ["exec", "clab-evpn-standalone-single-vtep-ovn"]:
    raise SystemExit(2)
cmd = args[2:]
if cmd[:3] == ["ovs-vsctl", "set", "Open_vSwitch"]:
    raise SystemExit(0)
if cmd == ["ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:system-id"]:
    print('"13ba9795-e6e6-49ce-b47e-3b9e329042b1"')
    raise SystemExit(0)
if cmd == ["ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:ovn-encap-type"]:
    print('"vxlan"')
    raise SystemExit(0)
if cmd == ["ovs-vsctl", "--if-exists", "get", "Open_vSwitch", ".", "external_ids:ovn-encap-ip"]:
    print('"198.18.10.2"')
    raise SystemExit(0)
if cmd[:2] == ["sh", "-ec"] and "cat /var/run/ovn/ovn-controller.pid" in cmd[2]:
    print("118")
    raise SystemExit(0)
if cmd[:2] == ["sh", "-ec"] and "readlink /proc/118/exe" in cmd[2]:
    if mode == "wrong-process":
        print("/usr/bin/sleep")
    else:
        print("/usr/sbin/ovn-controller")
    raise SystemExit(0)
if cmd[:2] == ["sh", "-ec"] and "cat /proc/118/comm" in cmd[2]:
    if mode == "wrong-process":
        print("sleep")
    else:
        print("ovn-controller")
    raise SystemExit(0)
if cmd == ["kill", "-0", "118"]:
    raise SystemExit(0)
if cmd[:3] == ["ovn-sbctl", "--bare", "--columns=_uuid"]:
    if mode != "missing-chassis-uuid":
        print("fbe49009-f52f-4f90-b2d0-690302f17957")
    raise SystemExit(0)
if cmd[:5] == ["ovn-sbctl", "--format=json", "--columns=encaps", "--if-exists", "list"]:
    if cmd[:6] != ["ovn-sbctl", "--format=json", "--columns=encaps", "--if-exists", "list", "Chassis"]:
        print("unexpected Chassis list selector", file=sys.stderr)
        raise SystemExit(33)
    if mode == "fatal-chassis-query":
        print('ovn-sbctl: Chassis does not contain a column whose name matches "_uuid"', file=sys.stderr)
        raise SystemExit(1)
    if mode == "malformed-chassis-json":
        print('{"data":')
        raise SystemExit(0)
    if mode == "malformed-chassis-row":
        print('{"data":[["not-a-uuid-set"]],"headings":["encaps"]}')
        raise SystemExit(0)
    if mode == "invalid-chassis-uuid-atom":
        print('{"data":[[["set",[["uuid",12345]]]]],"headings":["encaps"]}')
        raise SystemExit(0)
    if mode != "not-ready":
        print(
            '{"data":[[["set",[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]]]],'
            '"headings":["encaps"]}'
        )
    else:
        print('{"data":[],"headings":["encaps"]}')
    raise SystemExit(0)
if cmd[:3] == ["ovn-sbctl", "--format=json", "--columns=encaps"] and "find" in cmd:
    print("legacy unsupported selector: find Chassis _uuid=...", file=sys.stderr)
    raise SystemExit(40)
if cmd[:3] == ["ovn-sbctl", "--format=json", "--columns=_uuid,type,ip"]:
    if mode == "malformed-encap-json":
        print('{"data":')
        raise SystemExit(0)
    if mode == "malformed-encap-row":
        print(
            '{"data":[[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],"vxlan"]],'
            '"headings":["_uuid","type","ip"]}'
        )
        raise SystemExit(0)
    if mode == "invalid-encap-uuid-atom":
        print(
            '{"data":[[["uuid","not-a-uuid"],"vxlan","198.18.10.2"]],'
            '"headings":["_uuid","type","ip"]}'
        )
        raise SystemExit(0)
    print(
        '{"data":[[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],"vxlan","198.18.10.2"]],'
        '"headings":["_uuid","type","ip"]}'
    )
    raise SystemExit(0)
raise SystemExit(3)
"""

DOCKER_STDIN_UPDATE_MOCK = """#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
log = Path(os.environ["MOCK_LOG"])
with log.open("a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\\n")

if len(args) < 5 or args[0] != "exec":
    raise SystemExit(2)
index = 1
stdin_attached = False
if args[index] == "-i":
    stdin_attached = True
    index += 1
if args[index] != "clab-evpn-standalone-single-vtep-ovn":
    raise SystemExit(3)
index += 1
if args[index:index + 3] != ["python3", "-B", "-"]:
    raise SystemExit(4)
if not stdin_attached:
    raise SystemExit(9)
command = ["python3", "-B", "-", *args[index + 3:]]
result = subprocess.run(command, input=sys.stdin.read(), text=True, capture_output=True, check=False)
sys.stdout.write(result.stdout)
sys.stderr.write(result.stderr)
raise SystemExit(result.returncode)
"""

DOCKER_TUNNEL_OBSERVATION_MOCK = """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

args = sys.argv[1:]
mode = os.environ.get("MOCK_MODE", "ready")
log = Path(os.environ["MOCK_LOG"])
with log.open("a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\\n")

if args[:2] != ["exec", "clab-evpn-standalone-single-vtep-ovn"]:
    raise SystemExit(2)
cmd = args[2:]
if cmd[:3] == ["ovs-vsctl", "--format=json", "--columns=_uuid,name,type,ofport,options,error"]:
    if mode == "query-failure":
        print("ovs-vsctl command failed", file=sys.stderr)
        raise SystemExit(1)
    if mode == "malformed-interface-json":
        print('{"data":')
        raise SystemExit(0)
    if mode == "ambiguous":
        print(
            '{"headings":["_uuid","name","type","ofport","options","error"],'
            '"data":['
            '[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],"ovn-evpn-1000","vxlan",7,'
            '["map",[["local_ip","flow"],["remote_ip","flow"],["key","flow"],["dst_port","4789"]]],["set",[]]],'
            '[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2828"],"ovn-evpn-1000-b","vxlan",8,'
            '["map",[["local_ip","flow"],["remote_ip","flow"],["key","flow"],["dst_port","4789"]]],["set",[]]]'
            ']}'
        )
        raise SystemExit(0)
    ofport = 7
    if mode == "pending-ofport":
        ofport = '["set",[]]'
    error = '["set",[]]'
    if mode == "interface-error":
        error = '["set",["tx queue down"]]'
    options = '[["local_ip","flow"],["remote_ip","flow"],["key","flow"],["dst_port","4789"]]'
    if mode == "invalid-config":
        options = '[["local_ip","flow"],["remote_ip","flow"],["key","flow"],["dst_port","60000"]]'
    print(
        '{"headings":["_uuid","name","type","ofport","options","error"],'
        '"data":[[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"],"ovn-evpn-1000","vxlan",'
        f'{ofport},["map",{options}],{error}]]}}'
    )
    raise SystemExit(0)
if cmd[:3] == ["ovs-vsctl", "--format=json", "--columns=name,interfaces,external_ids"]:
    if mode == "malformed-port-json":
        print('{"data":')
        raise SystemExit(0)
    if mode == "missing-tunnel":
        print(
            '{"headings":["name","interfaces","external_ids"],'
            '"data":[["ovn-evpn-1000",["set",[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],["map",[]]]]}'
        )
        raise SystemExit(0)
    if mode == "ambiguous":
        print(
            '{"headings":["name","interfaces","external_ids"],'
            '"data":['
            '["ovn-evpn-1000",["set",[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],["map",[["ovn-evpn-tunnel","true"]]]],'
            '["ovn-evpn-1000-b",["set",[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2828"]]],["map",[["ovn-evpn-tunnel","true"]]]]'
            ']}'
        )
        raise SystemExit(0)
    print(
        '{"headings":["name","interfaces","external_ids"],'
        '"data":[["ovn-evpn-1000",["set",[["uuid","f7f35ac2-8fbe-41f0-b1a0-c7628fbe2827"]]],'
        '["map",[["ovn-evpn-tunnel","true"]]]]]}'
    )
    raise SystemExit(0)
if cmd[:2] == ["ovs-vsctl", "port-to-br"]:
    if mode == "wrong-bridge":
        print("br-ex")
    else:
        print("br-int")
    raise SystemExit(0)
raise SystemExit(3)
"""


DOCKER_CLEANUP_MOCK = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
state_path = Path(os.environ["MOCK_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8"))
daemon = os.environ.get("MOCK_DAEMON_ID", "mock-daemon-id")

if args[:2] == ["info", "--format"]:
    print(daemon)
    raise SystemExit(0)

if args[:2] == ["inspect", "--format"]:
    name = args[3]
    value = state["containers"].get(name)
    if value is None:
        raise SystemExit(1)
    print(value)
    raise SystemExit(0)

if args[:3] == ["network", "inspect", "--format"]:
    name = args[4]
    value = state["networks"].get(name)
    if value is None:
        raise SystemExit(1)
    print(value)
    raise SystemExit(0)

if args[:3] == ["container", "ls", "-a"]:
    fail_mode = os.environ.get("MOCK_INVENTORY_FAIL")
    destroyed = bool(state.get("destroyed"))
    if fail_mode == "container":
        raise SystemExit(23)
    if fail_mode == "container-pre" and not destroyed:
        raise SystemExit(23)
    if fail_mode == "container-post" and destroyed:
        raise SystemExit(23)
    for name, value in state["containers"].items():
        print(f"{value} {name}")
    raise SystemExit(0)

if args[:2] == ["network", "ls"]:
    fail_mode = os.environ.get("MOCK_INVENTORY_FAIL")
    destroyed = bool(state.get("destroyed"))
    if fail_mode == "network":
        raise SystemExit(24)
    if fail_mode == "network-pre" and not destroyed:
        raise SystemExit(24)
    if fail_mode == "network-post" and destroyed:
        raise SystemExit(24)
    for name, value in state["networks"].items():
        print(f"{value} {name}")
    raise SystemExit(0)

raise SystemExit(4)
"""


CONTAINERLAB_CLEANUP_MOCK = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

state_path = Path(os.environ["MOCK_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8"))
mode = os.environ.get("MOCK_CLEANUP_MODE", "success")

if mode == "success":
    state["containers"] = {}
    state["networks"] = {}
elif mode == "retained-network":
    state["containers"] = {}
    state["networks"] = {"evpn-standalone-single-vtep-mgmt": "9" * 64}
else:
    raise SystemExit(2)
state["destroyed"] = True

state_path.write_text(json.dumps(state), encoding="utf-8")
raise SystemExit(0)
"""


DOCKER_RUNTIME_CONTRACT_MOCK = """#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
log = Path(os.environ["MOCK_LOG"])
with log.open("a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\\n")

if not args or args[0] != "exec":
    raise SystemExit(2)
index = 1
stdin_attached = False
if args[index] == "-i":
    stdin_attached = True
    index += 1
if args[index] != "clab-evpn-standalone-single-vtep-ovn":
    raise SystemExit(3)
index += 1
cmd = args[index:]

if cmd[:2] == ["sh", "-ec"]:
    script = cmd[2]
    script_args = cmd[3:]
    result = subprocess.run(["sh", "-ec", script, *script_args], text=True, capture_output=True, check=False)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    raise SystemExit(result.returncode)

if cmd[:3] == ["python3", "-B", "-c"]:
    if not stdin_attached:
        raise SystemExit(9)
    result = subprocess.run(
        ["python3", "-B", "-c", cmd[3], *cmd[4:]],
        text=True,
        input=sys.stdin.read(),
        capture_output=True,
        check=False,
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    raise SystemExit(result.returncode)

if cmd[:3] == ["python3", "-B", "-"]:
    if not stdin_attached:
        raise SystemExit(9)
    result = subprocess.run(
        ["python3", "-B", "-", *cmd[3:]],
        text=True,
        input=sys.stdin.read(),
        capture_output=True,
        check=False,
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    raise SystemExit(result.returncode)

raise SystemExit(4)
"""

DOCKER_SETUP_FAILURE_MOCK = """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = Path(os.environ["MOCK_LOG"])
with log.open("a", encoding="utf-8") as f:
    f.write(" ".join(args) + "\\n")

if args[:3] == ["info", "--format", "{{.ID}}"]:
    print(os.environ.get("MOCK_DAEMON_ID", "mock-daemon-id"))
    raise SystemExit(0)
if args[:2] == ["context", "show"]:
    print("default")
    raise SystemExit(0)
if args[:3] == ["context", "inspect", "default"]:
    print('[{"Name":"default","Endpoints":{"docker":{"Host":"unix:///var/run/docker.sock"}}}]')
    raise SystemExit(0)
if args[:3] == ["container", "ls", "-a"]:
    print("clab-evpn-standalone-single-vtep-ovn")
    raise SystemExit(0)
if args[:2] == ["network", "ls"]:
    print("evpn-standalone-single-vtep-mgmt")
    raise SystemExit(0)
raise SystemExit(0)
"""


OVN_NBCTL_IDENTITY_MOCK = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

state_path = Path(os.environ["MOCK_STATE"])
if state_path.exists():
    state = json.loads(state_path.read_text(encoding="utf-8"))
else:
    state = {}

args = sys.argv[1:]
uuids = {
    "single-vtep-local": "fbe49009-f52f-4f90-b2d0-690302f17957",
    "single-vtep-survivor": "6f55d8d1-84b3-4f5d-95d2-8d930fcb5f31",
}
if args[:2] == ["set", "Logical_Switch_Port"]:
    lsp = args[2]
    entry = state.setdefault(lsp, {})
    for token in args[3:]:
        if not token.startswith("external_ids:") or "=" not in token:
            print("invalid set token", file=sys.stderr)
            raise SystemExit(31)
        key, value = token[len("external_ids:"):].split("=", 1)
        entry[key] = value
    state_path.write_text(json.dumps(state), encoding="utf-8")
    raise SystemExit(0)

if args[:4] == ["--format=json", "--columns=_uuid,external_ids", "find", "Logical_Switch_Port"]:
    selector = args[4]
    if not selector.startswith("name="):
        print("unexpected selector", file=sys.stderr)
        raise SystemExit(33)
    lsp = selector.split("=", 1)[1]
    entry = dict(state.get(lsp, {}))
    if os.environ.get("MOCK_STALE_LSP") == lsp:
        entry["evpn.framework/attachment-generation"] = "9999"
    observed_uuid = uuids.get(lsp, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    if os.environ.get("MOCK_REPLACED_UUID_LSP") == lsp:
        observed_uuid = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    rows = [[[ "uuid", observed_uuid ], ["map", [[k, v] for k, v in sorted(entry.items())]]]]
    if os.environ.get("MOCK_AMBIGUOUS_LSP") == lsp:
        rows.append([["uuid", "cccccccc-cccc-4ccc-8ccc-cccccccccccc"], ["map", []]])
    payload = {
        "headings": ["_uuid", "external_ids"],
        "data": rows,
    }
    print(json.dumps(payload))
    raise SystemExit(0)

print("unexpected ovn-nbctl call", file=sys.stderr)
raise SystemExit(32)
"""


class ControllerLifecycleTests(unittest.TestCase):
    def test_invalid_vxlan_port_list_is_rejected(self):
        result = subprocess.run(
            [
                "bash",
                "-ec",
                (
                    f'source "{RUNTIME_CONTROLLER}"; '
                    "standalone_prepare_existing_controller "
                    "clab-evpn-standalone-single-vtep-ovn 198.18.10.2 4789,invalid 3 0"
                ),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid OVN EVPN VXLAN UDP port list", result.stderr)

    def run_controller_helper(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            docker = bindir / "docker"
            docker.write_text(DOCKER_CONTROLLER_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_prepare_existing_controller clab-evpn-standalone-single-vtep-ovn 198.18.10.2 4789 3 0; "
                        'echo "${SINGLE_VTEP_LOCAL_CHASSIS}:${SINGLE_VTEP_LOCAL_CHASSIS_UUID}"'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_MODE": mode,
                    "MOCK_LOG": str(log),
                },
                text=True,
                capture_output=True,
                check=False,
            )
            calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
            return result, calls

    def test_existing_controller_is_configured_without_duplicate_start(self):
        result, calls = self.run_controller_helper("ready")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "13ba9795-e6e6-49ce-b47e-3b9e329042b1:fbe49009-f52f-4f90-b2d0-690302f17957",
            result.stdout.strip(),
        )
        self.assertFalse(any("start_controller" in call for call in calls))
        self.assertFalse(any("ovs-appctl -t ovn-controller exit" in call for call in calls))
        self.assertTrue(any("--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call
                            for call in calls))
        self.assertFalse(any("find Chassis _uuid=" in call for call in calls))

    def test_transient_not_ready_uses_bounded_polling(self):
        result, _ = self.run_controller_helper("not-ready")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("OVN chassis binding did not become ready", result.stderr)

    def test_wrong_controller_process_is_rejected(self):
        result, _ = self.run_controller_helper("wrong-process")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("OVN chassis binding did not become ready", result.stderr)

    def test_transient_not_ready_polls_all_attempts(self):
        result, calls = self.run_controller_helper("not-ready")
        self.assertNotEqual(result.returncode, 0)
        chassis_calls = [call for call in calls
                         if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(chassis_calls), 3)

    def test_fatal_chassis_query_error_is_propagated_without_full_polling(self):
        result, calls = self.run_controller_helper("fatal-chassis-query")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('failed to query Chassis by UUID', result.stderr)
        self.assertIn('does not contain a column whose name matches "_uuid"', result.stderr)
        chassis_calls = [call for call in calls
                         if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(chassis_calls), 1)

    def test_malformed_chassis_observation_is_fatal(self):
        result, calls = self.run_controller_helper("malformed-chassis-json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", result.stderr)
        self.assertIn("not valid JSON", result.stderr)
        chassis_calls = [call for call in calls
                         if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(chassis_calls), 1)

    def test_malformed_encap_observation_is_fatal(self):
        result, calls = self.run_controller_helper("malformed-encap-json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", result.stderr)
        self.assertIn("not valid JSON", result.stderr)
        chassis_calls = [call for call in calls
                         if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(chassis_calls), 1)

    def test_malformed_chassis_row_or_uuid_is_fatal(self):
        malformed_result, malformed_calls = self.run_controller_helper("malformed-chassis-row")
        self.assertNotEqual(malformed_result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", malformed_result.stderr)
        self.assertIn("malformed OVSDB UUID set", malformed_result.stderr)
        malformed_chassis_calls = [call for call in malformed_calls
                                   if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(malformed_chassis_calls), 1)

        invalid_result, invalid_calls = self.run_controller_helper("invalid-chassis-uuid-atom")
        self.assertNotEqual(invalid_result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", invalid_result.stderr)
        self.assertIn("invalid OVSDB UUID representation", invalid_result.stderr)
        invalid_chassis_calls = [call for call in invalid_calls
                                 if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(invalid_chassis_calls), 1)

    def test_malformed_encap_row_or_uuid_is_fatal(self):
        malformed_result, malformed_calls = self.run_controller_helper("malformed-encap-row")
        self.assertNotEqual(malformed_result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", malformed_result.stderr)
        self.assertIn("malformed Encap row", malformed_result.stderr)
        malformed_chassis_calls = [call for call in malformed_calls
                                   if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(malformed_chassis_calls), 1)

        invalid_result, invalid_calls = self.run_controller_helper("invalid-encap-uuid-atom")
        self.assertNotEqual(invalid_result.returncode, 0)
        self.assertIn("invalid OVN SB readiness observation", invalid_result.stderr)
        self.assertIn("invalid OVSDB UUID representation", invalid_result.stderr)
        invalid_chassis_calls = [call for call in invalid_calls
                                 if "--if-exists list Chassis fbe49009-f52f-4f90-b2d0-690302f17957" in call]
        self.assertEqual(len(invalid_chassis_calls), 1)


class NativeTunnelReadinessTests(unittest.TestCase):
    def run_tunnel_helper(self, mode, attempts=3):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            docker = bindir / "docker"
            docker.write_text(DOCKER_TUNNEL_OBSERVATION_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_wait_for_native_tunnel_ready "
                        f"clab-evpn-standalone-single-vtep-ovn evpnvx1000 {attempts} 0; "
                        'echo "${SINGLE_VTEP_NATIVE_TUNNEL_NAME}:${SINGLE_VTEP_NATIVE_TUNNEL_PORT}:${SINGLE_VTEP_NATIVE_TUNNEL_OFPORT}"'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_MODE": mode,
                    "MOCK_LOG": str(log),
                },
                text=True,
                capture_output=True,
                check=False,
            )
            calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
            return result, calls

    def test_native_tunnel_readiness_succeeds_when_identity_is_ready(self):
        result, calls = self.run_tunnel_helper("ready")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ovn-evpn-1000:ovn-evpn-1000:7", result.stdout.strip())
        self.assertTrue(any("ovs-vsctl port-to-br ovn-evpn-1000" in call for call in calls))

    def test_native_tunnel_readiness_retries_pending_and_reports_last_state(self):
        result, calls = self.run_tunnel_helper("pending-ofport", attempts=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("native EVPN OVS tunnel did not become ready within bounds", result.stderr)
        self.assertIn("pending assignment", result.stderr)
        interface_calls = [call for call in calls if "--columns=_uuid,name,type,ofport,options,error" in call]
        self.assertEqual(len(interface_calls), 3)

    def test_native_tunnel_readiness_rejects_malformed_and_ambiguous_observations(self):
        malformed_result, _ = self.run_tunnel_helper("malformed-interface-json")
        self.assertNotEqual(malformed_result.returncode, 0)
        self.assertIn("not valid JSON", malformed_result.stderr)
        ambiguous_result, _ = self.run_tunnel_helper("ambiguous")
        self.assertNotEqual(ambiguous_result.returncode, 0)
        self.assertIn("identity is ambiguous", ambiguous_result.stderr)

    def test_native_tunnel_readiness_rejects_invalid_configuration_and_error_state(self):
        invalid_result, _ = self.run_tunnel_helper("invalid-config")
        self.assertNotEqual(invalid_result.returncode, 0)
        self.assertIn("dst_port must be 4789", invalid_result.stderr)
        error_result, _ = self.run_tunnel_helper("interface-error")
        self.assertNotEqual(error_result.returncode, 0)
        self.assertIn("reports an error", error_result.stderr)

    def test_native_tunnel_readiness_rejects_wrong_bridge_membership(self):
        result, _ = self.run_tunnel_helper("wrong-bridge")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not attached to br-int", result.stderr)


class SetupChassisConfigTests(unittest.TestCase):
    def test_chassis_update_uses_stdin_and_updates_all_required_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            docker = bindir / "docker"
            docker.write_text(DOCKER_STDIN_UPDATE_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            runtime = root / "runtime.json"
            policy = root / "policy.json"
            export = root / "export.json"
            runtime.write_text(json.dumps({"localChassis": "evpn-standalone-single-vtep-chassis"}), encoding="utf-8")
            policy.write_text(json.dumps({"localChassis": "evpn-standalone-single-vtep-chassis"}), encoding="utf-8")
            export.write_text(json.dumps({"LocalChassis": "evpn-standalone-single-vtep-chassis"}), encoding="utf-8")
            chassis = "13ba9795-e6e6-49ce-b47e-3b9e329042b1"
            result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_update_chassis_fields "
                        f'clab-evpn-standalone-single-vtep-ovn "{chassis}" '
                        f'"{runtime}" "{policy}" "{export}"'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = log.read_text(encoding="utf-8").splitlines()
            self.assertTrue(any(line.startswith("exec -i clab-evpn-standalone-single-vtep-ovn") for line in calls))
            self.assertEqual(json.loads(runtime.read_text(encoding="utf-8"))["localChassis"], chassis)
            self.assertEqual(json.loads(policy.read_text(encoding="utf-8"))["localChassis"], chassis)
            self.assertEqual(json.loads(export.read_text(encoding="utf-8"))["LocalChassis"], chassis)


class RuntimePreparationContractTests(unittest.TestCase):
    def _run_runtime_helper(self, command, *, env=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            docker = bindir / "docker"
            docker.write_text(DOCKER_RUNTIME_CONTRACT_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            result = subprocess.run(
                ["bash", "-ec", f'source "{RUNTIME_CONTROLLER}"; {command}'],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    **(env or {}),
                },
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
            )
            calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
            return result, calls, root

    def test_prepare_runtime_directories_creates_only_safe_parents(self):
        command = (
            'lab_root="$PWD/single-vtep-runtime"; gobgp_root="$PWD/gobgp-runtime"; '
            'standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$lab_root" "$gobgp_root"; '
            'for path in "$lab_root" "$gobgp_root" "$lab_root/import-receipts"; do '
            '  [ -d "$path" ] || exit 91; '
            '  [ "$(stat -c "%a" "$path")" = "700" ] || exit 92; '
            'done; '
            '[ ! -e "$lab_root/authorization-fence" ] || exit 93; '
            '[ ! -e "$lab_root/export-receipts" ] || exit 94; '
            '[ ! -e "$lab_root/import-receipts/receipts-v1" ] || exit 95; '
            'echo "runtime-dirs-ready"'
        )
        result, calls, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("sh -ec" in call for call in calls))
        self.assertIn("runtime-dirs-ready", result.stdout)

    def test_prepare_runtime_directories_rejects_existing_final_dirs(self):
        command = (
            'lab_root="$PWD/single-vtep-runtime"; gobgp_root="$PWD/gobgp-runtime"; '
            'mkdir -p "$lab_root/authorization-fence"; '
            'standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$lab_root" "$gobgp_root"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected existing runtime journal path", result.stderr)

    def test_prepare_runtime_directories_rejects_dangling_final_symlink_without_mutation(self):
        command = (
            'lab_root="$PWD/single-vtep-runtime"; gobgp_root="$PWD/gobgp-runtime"; '
            'mkdir -p "$lab_root" "$PWD/target"; '
            'printf "sentinel" >"$PWD/target/sentinel"; '
            'ln -s "$PWD/target/missing-target" "$lab_root/authorization-fence"; '
            'before="$(sha256sum "$PWD/target/sentinel" | awk \'{print $1}\')"; '
            'if standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$lab_root" "$gobgp_root"; then exit 90; fi; '
            'after="$(sha256sum "$PWD/target/sentinel" | awk \'{print $1}\')"; '
            '[ "$before" = "$after" ] || exit 91; '
            'echo "dangling-symlink-rejected"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("dangling-symlink-rejected", result.stdout)
        self.assertIn("unexpected existing runtime journal path", result.stderr)

    def test_prepare_runtime_directories_rejects_symlinked_parent_without_chmod_target(self):
        command = (
            'mkdir -p "$PWD/target-root"; chmod 755 "$PWD/target-root"; '
            'printf "keep" >"$PWD/target-root/marker"; '
            'ln -s "$PWD/target-root" "$PWD/single-vtep-runtime"; '
            'gobgp_root="$PWD/gobgp-runtime"; '
            'before_mode="$(stat -c "%a" "$PWD/target-root")"; '
            'if standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$PWD/single-vtep-runtime" "$gobgp_root"; then exit 90; fi; '
            'after_mode="$(stat -c "%a" "$PWD/target-root")"; '
            '[ "$before_mode" = "$after_mode" ] || exit 91; '
            'echo "symlinked-parent-rejected"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("symlinked-parent-rejected", result.stdout)
        self.assertIn("unsafe symlinked runtime path component", result.stderr)

    def test_provision_trusted_admin_file_preserves_contents_and_mode(self):
        command = (
            'src="$PWD/speaker-source.json"; dst="$PWD/runtime/speaker.json"; '
            'mkdir -p "$PWD/runtime"; chmod 700 "$PWD/runtime"; '
            'printf \'{"mode":"standalone","standalone":{"asn":64512}}\\n\' >"$src"; '
            'chmod 600 "$src"; '
            'meta="$(standalone_provision_trusted_admin_file clab-evpn-standalone-single-vtep-ovn "$src" "$dst" '
            '"$(id -u)" "$(id -g)" "$PWD")" || exit $?; '
            'src_sha="$(sha256sum "$src" | awk \'{print $1}\')"; '
            'dst_sha="$(sha256sum "$dst" | awk \'{print $1}\')"; '
            '[ "$src_sha" = "$dst_sha" ] || exit 91; '
            '[ "$(stat -c "%a" "$dst")" = "600" ] || exit 92; '
            'printf "%s\\n" "$meta"'
        )
        result, calls, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("exec -i clab-evpn-standalone-single-vtep-ovn python3 -B -" in call for call in calls))
        metadata = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(metadata["fileType"], "regular")
        self.assertEqual(metadata["mode"], "0600")
        self.assertEqual(metadata["validationResult"], "ok")
        self.assertTrue(metadata["path"].endswith("/runtime/speaker.json"))

    def test_provision_trusted_admin_file_rejects_existing_symlink_destination(self):
        command = (
            'src="$PWD/speaker-source.json"; dst="$PWD/runtime/speaker.json"; '
            'mkdir -p "$PWD/runtime" "$PWD/target"; chmod 700 "$PWD/runtime"; '
            'printf \'{"mode":"standalone"}\\n\' >"$src"; '
            'printf "sentinel" >"$PWD/target/marker"; '
            'ln -s "$PWD/target/missing" "$dst"; '
            'before="$(sha256sum "$PWD/target/marker" | awk \'{print $1}\')"; '
            'if standalone_provision_trusted_admin_file clab-evpn-standalone-single-vtep-ovn "$src" "$dst" '
            '"$(id -u)" "$(id -g)" "$PWD"; then exit 90; fi; '
            'after="$(sha256sum "$PWD/target/marker" | awk \'{print $1}\')"; '
            '[ "$before" = "$after" ] || exit 91; '
            'echo "symlink-destination-rejected"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("symlink-destination-rejected", result.stdout)
        self.assertIn("existing destination is not a regular file", result.stderr)

    def test_provision_trusted_admin_file_rejects_untrusted_ownership_scope(self):
        command = (
            'src="$PWD/speaker-source.json"; dst="$PWD/runtime/speaker.json"; '
            'mkdir -p "$PWD/runtime"; '
            'printf \'{"mode":"standalone"}\\n\' >"$src"; '
            'if standalone_provision_trusted_admin_file clab-evpn-standalone-single-vtep-ovn "$src" "$dst" 0 0 "$PWD"; then exit 90; fi; '
            'echo "ownership-scope-rejected"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ownership-scope-rejected", result.stdout)
        self.assertIn("unexpected ownership", result.stderr)

    def test_verify_trusted_admin_files_records_metadata_without_precreating_journal_dirs(self):
        command = (
            'lab_root="$PWD/single-vtep-runtime"; gobgp_root="$PWD/gobgp-runtime"; '
            'standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$lab_root" "$gobgp_root"; '
            'for name in speaker runtime export import policy; do '
            '  printf \'{"name":"%s"}\\n\' "$name" >"$lab_root/$name.json"; '
            '  chmod 600 "$lab_root/$name.json"; '
            'done; '
            'printf "global:\\n  config:\\n    as: 64512\\n" >"$gobgp_root/gobgpd.yaml"; '
            'chmod 600 "$gobgp_root/gobgpd.yaml"; '
            'meta="$(standalone_verify_trusted_admin_files clab-evpn-standalone-single-vtep-ovn "$(id -u)" "$(id -g)" "$PWD" '
            '"$lab_root/speaker.json" "$lab_root/runtime.json" "$lab_root/export.json" "$lab_root/import.json" '
            '"$lab_root/policy.json" "$gobgp_root/gobgpd.yaml")" || exit $?; '
            '[ ! -e "$lab_root/authorization-fence" ] || exit 93; '
            '[ ! -e "$lab_root/export-receipts" ] || exit 94; '
            '[ ! -e "$lab_root/import-receipts/receipts-v1" ] || exit 95; '
            'printf "%s\\n" "$meta"'
        )
        result, calls, root = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("exec -i clab-evpn-standalone-single-vtep-ovn python3 -B -" in call for call in calls))
        metadata = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(metadata["trustedRoot"], str(root))
        self.assertEqual(len(metadata["files"]), 6)
        self.assertTrue(all(entry["validationResult"] == "ok" for entry in metadata["files"]))

    def test_verify_trusted_admin_files_rejects_group_writable_before_launch(self):
        command = (
            'lab_root="$PWD/single-vtep-runtime"; gobgp_root="$PWD/gobgp-runtime"; '
            'standalone_prepare_runtime_directories clab-evpn-standalone-single-vtep-ovn "$lab_root" "$gobgp_root"; '
            'for name in speaker runtime export import policy; do '
            '  printf \'{"name":"%s"}\\n\' "$name" >"$lab_root/$name.json"; '
            '  chmod 600 "$lab_root/$name.json"; '
            'done; '
            'printf "global:\\n  config:\\n    as: 64512\\n" >"$gobgp_root/gobgpd.yaml"; '
            'chmod 600 "$gobgp_root/gobgpd.yaml"; '
            'chmod 666 "$lab_root/policy.json"; '
            'if standalone_verify_trusted_admin_files clab-evpn-standalone-single-vtep-ovn "$(id -u)" "$(id -g)" "$PWD" '
            '"$lab_root/speaker.json" "$lab_root/runtime.json" "$lab_root/export.json" "$lab_root/import.json" '
            '"$lab_root/policy.json" "$gobgp_root/gobgpd.yaml"; then exit 90; fi; '
            'echo "invalid-metadata-rejected"'
        )
        result, _, _ = self._run_runtime_helper(command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("invalid-metadata-rejected", result.stdout)
        self.assertIn("must be mode 0600", result.stderr)

    def test_apply_authorized_lsp_identity_sets_both_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            state = root / "ovn-state.json"
            docker = bindir / "docker"
            docker.write_text(DOCKER_RUNTIME_CONTRACT_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            ovn_nbctl = bindir / "ovn-nbctl"
            ovn_nbctl.write_text(OVN_NBCTL_IDENTITY_MOCK, encoding="utf-8")
            ovn_nbctl.chmod(0o755)
            policy = root / "policy.json"
            policy.write_text(
                json.dumps(
                    {
                        "endpoints": [
                            {
                                "networkID": "single-vtep-ext",
                                "endpointID": "single-vtep-local-endpoint",
                                "attachmentID": "single-vtep-local-attachment",
                                "attachmentGeneration": 7,
                                "logicalSwitchPort": "single-vtep-local",
                                "logicalSwitchPortUUID": "fbe49009-f52f-4f90-b2d0-690302f17957",
                            },
                            {
                                "networkID": "single-vtep-ext",
                                "endpointID": "single-vtep-survivor-endpoint",
                                "attachmentID": "single-vtep-survivor-attachment",
                                "attachmentGeneration": 8,
                                "logicalSwitchPort": "single-vtep-survivor",
                                "logicalSwitchPortUUID": "6f55d8d1-84b3-4f5d-95d2-8d930fcb5f31",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_apply_authorized_lsp_identity "
                        f'clab-evpn-standalone-single-vtep-ovn "{policy}" single-vtep-local single-vtep-survivor'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_STATE": str(state),
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            identities = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(
                identities["single-vtep-local"]["evpn.framework/endpoint-id"],
                "single-vtep-local-endpoint",
            )
            self.assertEqual(
                identities["single-vtep-survivor"]["evpn.framework/endpoint-id"],
                "single-vtep-survivor-endpoint",
            )
            self.assertEqual(
                identities["single-vtep-local"]["evpn.framework/attachment-generation"],
                "7",
            )
            self.assertEqual(
                identities["single-vtep-survivor"]["evpn.framework/attachment-generation"],
                "8",
            )

    def test_apply_authorized_lsp_identity_rejects_missing_or_stale_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            log = root / "docker-calls.log"
            state = root / "ovn-state.json"
            docker = bindir / "docker"
            docker.write_text(DOCKER_RUNTIME_CONTRACT_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            ovn_nbctl = bindir / "ovn-nbctl"
            ovn_nbctl.write_text(OVN_NBCTL_IDENTITY_MOCK, encoding="utf-8")
            ovn_nbctl.chmod(0o755)
            missing_policy = root / "policy-missing.json"
            missing_policy.write_text(
                json.dumps(
                    {
                        "endpoints": [
                            {
                                "networkID": "single-vtep-ext",
                                "endpointID": "single-vtep-local-endpoint",
                                "attachmentID": "single-vtep-local-attachment",
                                "attachmentGeneration": 1,
                                "logicalSwitchPort": "single-vtep-local",
                                "logicalSwitchPortUUID": "fbe49009-f52f-4f90-b2d0-690302f17957",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            missing_result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_apply_authorized_lsp_identity "
                        f'clab-evpn-standalone-single-vtep-ovn "{missing_policy}" single-vtep-local single-vtep-survivor'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_STATE": str(state),
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(missing_result.returncode, 0)
            self.assertIn("missing authorized endpoint policy record for single-vtep-survivor", missing_result.stderr)

            stale_policy = root / "policy-stale.json"
            stale_policy.write_text(
                json.dumps(
                    {
                        "endpoints": [
                            {
                                "networkID": "single-vtep-ext",
                                "endpointID": "single-vtep-local-endpoint",
                                "attachmentID": "single-vtep-local-attachment",
                                "attachmentGeneration": 1,
                                "logicalSwitchPort": "single-vtep-local",
                                "logicalSwitchPortUUID": "fbe49009-f52f-4f90-b2d0-690302f17957",
                            },
                            {
                                "networkID": "single-vtep-ext",
                                "endpointID": "single-vtep-survivor-endpoint",
                                "attachmentID": "single-vtep-survivor-attachment",
                                "attachmentGeneration": 2,
                                "logicalSwitchPort": "single-vtep-survivor",
                                "logicalSwitchPortUUID": "6f55d8d1-84b3-4f5d-95d2-8d930fcb5f31",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            stale_result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_apply_authorized_lsp_identity "
                        f'clab-evpn-standalone-single-vtep-ovn "{stale_policy}" single-vtep-local single-vtep-survivor'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_STATE": str(state),
                    "MOCK_STALE_LSP": "single-vtep-survivor",
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(stale_result.returncode, 0)
            self.assertIn("authoritative external_ids mismatch for single-vtep-survivor", stale_result.stderr)

            replaced_result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_apply_authorized_lsp_identity "
                        f'clab-evpn-standalone-single-vtep-ovn "{stale_policy}" single-vtep-local single-vtep-survivor'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_STATE": str(state),
                    "MOCK_REPLACED_UUID_LSP": "single-vtep-survivor",
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(replaced_result.returncode, 0)
            self.assertIn("UUID mismatch for single-vtep-survivor", replaced_result.stderr)

            ambiguous_result = subprocess.run(
                [
                    "bash",
                    "-ec",
                    (
                        f'source "{RUNTIME_CONTROLLER}"; '
                        "standalone_apply_authorized_lsp_identity "
                        f'clab-evpn-standalone-single-vtep-ovn "{stale_policy}" single-vtep-local single-vtep-survivor'
                    ),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_STATE": str(state),
                    "MOCK_AMBIGUOUS_LSP": "single-vtep-survivor",
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(ambiguous_result.returncode, 0)
            self.assertIn("identity is ambiguous for single-vtep-survivor", ambiguous_result.stderr)


class SetupFailureHandlerTests(unittest.TestCase):
    @staticmethod
    def _host_identity():
        return hashlib.sha256(Path("/etc/machine-id").read_bytes().strip()).hexdigest()

    @staticmethod
    def _boot_identity():
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()

    def test_explicit_exit_preserves_status_and_captures_diagnostics_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / "bin"
            bindir.mkdir()
            docker = bindir / "docker"
            docker.write_text(DOCKER_SETUP_FAILURE_MOCK, encoding="utf-8")
            docker.chmod(0o755)
            log = root / "docker.log"
            evidence = root / "evidence"
            evidence.mkdir(mode=0o700)
            artifacts = root / "artifacts.json"
            artifacts.write_text("{}", encoding="utf-8")
            auth_root = root / "authorization-root"
            auth_root.mkdir(mode=0o700)

            expires = (
                datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)
            ).isoformat().replace("+00:00", "Z")
            authorization = auth_root / "authorization.json"
            authorization.write_text(
                json.dumps(
                    {
                        "runID": "q11025-failure-handler",
                        "hostIdentity": self._host_identity(),
                        "bootIdentity": self._boot_identity(),
                        "dockerDaemonIdentity": "mock-daemon-id",
                        "scope": "standalone-type2",
                        "expiresAt": expires,
                        "oneUseIdentity": "f" * 40,
                        "lease": "owner-approved",
                    }
                ),
                encoding="utf-8",
            )
            authorization.chmod(0o600)
            # Isolate the post-preflight failure-handler test from D40's
            # real owner-controlled trust files and guest identity checks.
            # Only the temporary copy has a stub gate; production is unchanged.
            fixture = root / "repo" / "tests" / "e2e" / "v2"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT.parents[2] / "tools" / "e2e", root / "repo" / "tools" / "e2e", ignore=shutil.ignore_patterns("__pycache__"))
            (fixture / "infrastructure/execution_boundary_gate.py").write_text(
                "import sys\nraise SystemExit(0 if sys.argv[1:] and sys.argv[1] == 'verify' else 99)\n",
                encoding="utf-8",
            )
            baseline = root / "mock-baseline.json"
            verification = root / "mock-verification.json"
            containerlab = bindir / "containerlab"
            containerlab.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
            containerlab.chmod(0o755)

            result = subprocess.run(
                [
                    "bash",
                    str(fixture / "profiles/standalone_single_vtep/setup.sh"),
                    "--authorization",
                    str(authorization),
                    "--evidence",
                    str(evidence),
                    "--min-free-bytes",
                    "1",
                    "--artifacts",
                    str(artifacts),
                    "--execution-boundary-baseline",
                    str(baseline),
                    "--independent-guest-verification",
                    str(verification),
                ],
                env={
                    **os.environ,
                    "PATH": f"{bindir}:{os.environ['PATH']}",
                    "MOCK_LOG": str(log),
                    "MOCK_DAEMON_ID": "mock-daemon-id",
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            events = [json.loads(line[len("V2_EVENT "):]) for line in result.stderr.splitlines()
                      if line.startswith("V2_EVENT ")]
            self.assertTrue(any(event["eventId"] == "V2.SETUP.CHECKPOINT" and
                                event.get("stage") == "execution-boundary-verification" for event in events))
            self.assertFalse(any(event.get("stage") == "containerlab-deploy" for event in events))
            self.assertNotIn(str(authorization), "\n".join(json.dumps(event) for event in events))
            diag_dir = evidence / "startup-diagnostics"
            self.assertTrue(diag_dir.is_dir())
            summary = json.loads((diag_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["failedStatus"], 1)
            self.assertIn("conflicting Standalone Single-VTEP resources", summary["failedCommand"])
            self.assertTrue(
                summary["stage"].startswith("execution-boundary-verification")
                or summary["stage"].startswith("preflight")
            )
            self.assertFalse((evidence / "startup-diagnostics-error.json").exists())
            calls = log.read_text(encoding="utf-8").splitlines()
            self.assertTrue(any(line.startswith("info --format") for line in calls))
            self.assertTrue(any("container ls -a" in line for line in calls))
            self.assertFalse(any("inspect --format" in line for line in calls))


class CleanupContractTests(unittest.TestCase):
    @staticmethod
    def _execution_result_fixture(*, execute=True):
        if execute:
            return {
                "scenario": "standalone-type2",
                "executionStatus": "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED",
                "cleanupStatus": "PENDING_INDEPENDENT_VERIFICATION",
                "finalAcceptance": "INCOMPLETE",
            }
        return {
            "scenario": "standalone-type2",
            "executionStatus": "BASELINE_READ_ONLY_OBSERVATIONS",
            "cleanupStatus": "NOT_RUN",
            "finalAcceptance": "INCOMPLETE",
        }

    @staticmethod
    def _host_identity():
        machine_id = Path("/etc/machine-id").read_bytes().strip()
        return hashlib.sha256(machine_id).hexdigest()

    @staticmethod
    def _boot_identity():
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()

    def _write_private_json(self, path, payload):
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        path.chmod(0o600)

    def _make_harness(self, cleanup_mode, *, with_result=None, raw_result_text=None, inventory_fail=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        bindir = root / "bin"
        bindir.mkdir()
        evidence = root / "evidence"
        evidence.mkdir(mode=0o700)

        docker = bindir / "docker"
        docker.write_text(DOCKER_CLEANUP_MOCK, encoding="utf-8")
        docker.chmod(0o755)
        clab = bindir / "containerlab"
        clab.write_text(CONTAINERLAB_CLEANUP_MOCK, encoding="utf-8")
        clab.chmod(0o755)

        run_id = "q1101-runtime-fix-test"
        daemon_id = "mock-daemon-id"
        now = datetime.datetime.now(datetime.timezone.utc)
        authorization = root / "authorization.json.consumed"
        self._write_private_json(authorization, {
            "runID": run_id,
            "hostIdentity": self._host_identity(),
            "bootIdentity": self._boot_identity(),
            "dockerDaemonIdentity": daemon_id,
            "scope": "standalone-type2",
            "expiresAt": (now + datetime.timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "oneUseIdentity": "x" * 40,
            "lease": "owner-approved",
        })

        topology = evidence / "topology-prepared.clab.yml"
        topology.write_text("name: evpn-standalone-single-vtep\n", encoding="utf-8")
        topology_sha = hashlib.sha256(topology.read_bytes()).hexdigest()
        self._write_private_json(evidence / "standalone-single-vtep-ownership.json", {
            "name": "evpn-standalone-single-vtep",
            "scope": "standalone-type2",
            "runID": run_id,
            "dockerDaemonIdentity": daemon_id,
            "containers": {
                "clab-evpn-standalone-single-vtep-ovn": "a" * 64,
                "clab-evpn-standalone-single-vtep-external": "b" * 64,
            },
            "networks": {
                "evpn-standalone-single-vtep-mgmt": "c" * 64,
            },
            "namespaces": {},
            "preparedTopology": {
                "filePath": str(topology),
                "sha256": topology_sha,
            },
        })

        if raw_result_text is not None:
            result_path = evidence / "standalone-single-vtep-result.json"
            result_path.write_text(raw_result_text, encoding="utf-8")
            result_path.chmod(0o600)
        elif with_result is not None:
            self._write_private_json(evidence / "standalone-single-vtep-result.json", with_result)

        state = root / "state.json"
        state.write_text(json.dumps({
            "containers": {
                "clab-evpn-standalone-single-vtep-ovn": "a" * 64,
                "clab-evpn-standalone-single-vtep-external": "b" * 64,
            },
            "networks": {
                "evpn-standalone-single-vtep-mgmt": "c" * 64,
            },
            "destroyed": False,
        }), encoding="utf-8")

        env = {
            **os.environ,
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "MOCK_STATE": str(state),
            "MOCK_DAEMON_ID": daemon_id,
            "MOCK_CLEANUP_MODE": cleanup_mode,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if inventory_fail is not None:
            env["MOCK_INVENTORY_FAIL"] = inventory_fail
        return evidence, authorization, env

    def _run_cleanup(self, evidence, authorization, env):
        return subprocess.run(
            ["bash", str(CLEANUP), "--authorization", str(authorization), "--evidence", str(evidence)],
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )

    def test_cleanup_succeeds_when_execution_result_is_missing(self):
        evidence, authorization, env = self._make_harness("success", with_result=None)
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PASS_INDEPENDENTLY_VERIFIED")
        self.assertEqual(doc["executionStatus"], "MISSING_OR_INVALID_EXECUTION_EVIDENCE")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertTrue(any("missing execution result" in issue for issue in doc["cleanupEvidence"]["issues"]))

    def test_cleanup_succeeds_with_malformed_result_and_keeps_acceptance_incomplete(self):
        evidence, authorization, env = self._make_harness(
            "success",
            raw_result_text="{not-valid-json\n",
        )
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PASS_INDEPENDENTLY_VERIFIED")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertTrue(any("invalid execution result JSON" in issue for issue in doc["cleanupEvidence"]["issues"]))

    def test_incomplete_execution_marker_only_does_not_promote_pass(self):
        evidence, authorization, env = self._make_harness("success", with_result={
            "executionStatus": "CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED",
        })
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PASS_INDEPENDENTLY_VERIFIED")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertTrue(any("missing suite evidence" in issue for issue in doc["cleanupEvidence"]["issues"]))

    def test_cleanup_retained_owned_resource_stays_nonzero_and_never_promotes_pass(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness("retained-network", with_result=prior)
        result = self._run_cleanup(evidence, authorization, env)
        self.assertNotEqual(result.returncode, 0)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PENDING_INDEPENDENT_VERIFICATION")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")

    def test_cleanup_pre_destroy_inventory_failure_returns_nonzero(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness(
            "success",
            with_result=prior,
            inventory_fail="network-pre",
        )
        result = self._run_cleanup(evidence, authorization, env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pre-destroy", result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PENDING_INDEPENDENT_VERIFICATION")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")

    def test_cleanup_post_destroy_inventory_failure_returns_nonzero(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness(
            "success",
            with_result=prior,
            inventory_fail="network-post",
        )
        result = self._run_cleanup(evidence, authorization, env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("post-destroy", result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PENDING_INDEPENDENT_VERIFICATION")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")

    def test_successful_execution_is_not_promoted_without_suite_evidence(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness("success", with_result=prior)
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cleanupStatus"], "PASS_INDEPENDENTLY_VERIFIED")
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "MISSING_EVIDENCE")
        self.assertTrue(any("missing suite evidence" in issue for issue in doc["cleanupEvidence"]["issues"]))

    def test_cleanup_rejects_corrupt_suite_evidence(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness("success", with_result=prior)
        suite = evidence / "suite-evidence-v1.json"
        suite.write_text("{not-valid-json\n", encoding="utf-8")
        suite.chmod(0o600)
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertTrue(any("invalid suite evidence" in issue for issue in doc["cleanupEvidence"]["issues"]))

    def test_cleanup_rejects_symlinked_suite_evidence(self):
        prior = self._execution_result_fixture()
        evidence, authorization, env = self._make_harness("success", with_result=prior)
        suite = evidence / "suite-evidence-v1.json"
        suite.symlink_to(evidence / "standalone-single-vtep-result.json")
        result = self._run_cleanup(evidence, authorization, env)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads((evidence / "standalone-single-vtep-result.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["finalAcceptance"], "INCOMPLETE")
        self.assertEqual(doc["cleanupEvidence"]["executionEvidenceStatus"], "INVALID_EVIDENCE")
        self.assertTrue(
            any("invalid suite evidence file type (symlink)" in issue for issue in doc["cleanupEvidence"]["issues"])
        )


if __name__ == "__main__":
    unittest.main()
