#!/usr/bin/env python3
"""Opt-in missed-DEL and Kubernetes API-outage fixtures in a disposable guest."""

import argparse
from contextlib import contextmanager
import ipaddress
import json
from pathlib import Path
import re
import time

import containerlab as lab
import isolated_secondary_cni as fixture
from foreign_witness import require_uuid_absent
from operator_secondary_cni import OperatorSecondaryCNI


def assert_receipts_preserved(before, after):
    for node, envelope in before.items():
        old = envelope["Record"]
        new = after[node]["Record"]
        if new["Domain"] != old["Domain"] or new["Pending"] is not None:
            raise fixture.IsolationError("API outage changed journal domain or created an intent")
        old_endpoints = old["State"]["Endpoints"]
        new_endpoints = new["State"]["Endpoints"]
        if old_endpoints.keys() != new_endpoints.keys():
            raise fixture.IsolationError("API outage changed the owned endpoint set")
        for key, ack in old_endpoints.items():
            if any(new_endpoints[key].get(field) != ack.get(field) for field in
                   ("Identity", "Runtime", "Receipt", "State", "Spec", "Admission")):
                raise fixture.IsolationError("API outage changed an active endpoint or its ownership")


def require_api_transport_failure(result):
    error = (result.stdout + result.stderr).lower()
    if (result.returncode == 0 or "https://" not in error or
            not any(token in error for token in (
                "connection refused", "deadline exceeded", "i/o timeout", "connection reset",
                "network is unreachable", "no route to host", "client connection lost",
                "use of closed network connection", "client.timeout exceeded while awaiting headers"))):
        raise fixture.IsolationError("CHECK did not prove the injected Kubernetes API failure")


def api_outage_rule(runner, node, agents):
    matches = [pod for pod in agents if pod["spec"]["nodeName"] == node]
    if len(matches) != 1 or matches[0]["spec"].get("hostNetwork") is not True:
        raise fixture.IsolationError("API outage requires the exact host-network agent on the worker")
    endpoints = runner.get_json("-n", "default", "get", "endpoints", "kubernetes")
    subsets = endpoints.get("subsets", [])
    if (len(subsets) != 1 or len(subsets[0].get("addresses", [])) != 1 or
            len(subsets[0].get("ports", [])) != 1):
        raise fixture.IsolationError("ambiguous Kubernetes API endpoint")
    address = str(ipaddress.IPv4Address(subsets[0]["addresses"][0]["ip"]))
    port = subsets[0]["ports"][0]["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise fixture.IsolationError("invalid Kubernetes API endpoint port")
    return ["-d", address, "-p", "tcp", "--dport", str(port),
            "-m", "comment", "--comment", runner.owner + "-api-outage", "-j", "REJECT"]


@contextmanager
def worker_api_outage(runner, node, rule):
    marker = runner.owner + "-api-outage"
    if marker in runner.worker(node, "iptables", "-w", "5", "-S", "OUTPUT").stdout:
        raise fixture.IsolationError("refusing a pre-existing API outage rule")
    installed = False
    cleanup = {"status": "BLOCKED", "worker": node, "rule": rule}
    try:
        runner.worker(node, "iptables", "-w", "5", "-I", "OUTPUT", "1", *rule)
        installed = True
        yield cleanup
    finally:
        present = runner.worker(node, "iptables", "-w", "5", "-C", "OUTPUT", *rule, check=False)
        if present.returncode == 0:
            runner.worker(node, "iptables", "-w", "5", "-D", "OUTPUT", *rule)
        elif present.returncode != 1 or installed:
            raise fixture.IsolationError("owned API outage rule cleanup is unproven")
        if marker in runner.worker(node, "iptables", "-w", "5", "-S", "OUTPUT").stdout:
            raise fixture.IsolationError("owned API outage rule remains")
        cleanup["status"] = "PASS"


def endpoint_database_snapshot(runner, pods):
    result = {}
    for suffix, node in zip(("a", "b"), runner.workers):
        _, ack = runner.journal(node, pods[suffix]["metadata"]["uid"], "active")
        receipt = ack["Receipt"]
        nb = runner.k("-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--",
                      "ovn-nbctl", "--format=json",
                      "--columns=_uuid,name,external_ids,addresses,port_security",
                      "list", "Logical_Switch_Port", receipt["LSPUUID"]).stdout
        ovs = runner.runtime(node, "ovn", "ovs-vsctl", "--format=json",
                             "--columns=_uuid,name,external_ids,type,ofport,options",
                             "list", "Interface", receipt["InterfaceUUID"]).stdout
        result[suffix] = {"nb": json.loads(nb), "ovs": json.loads(ovs)}
    return result


def check_from_original_call(runner, node, call, check=True):
    if not re.fullmatch(r"/run/evpn-cni-evidence/call\.[a-zA-Z0-9]+", call):
        raise fixture.IsolationError("unexpected CNI call directory")
    return runner.worker(
        node, "sh", "-ec",
        'while IFS= read -r line; do export "$line"; done < "$1/env"; '
        'export CNI_COMMAND=CHECK; exec /opt/cni/bin/evpn-cni.real < "$1/config"',
        "sh", call, check=check)


class LifecycleGaps(OperatorSecondaryCNI):
    def __init__(self, ctr, ctr_sha256, case):
        super().__init__(ctr, ctr_sha256)
        self.gap_case = case
        self.gap_results = {}

    def cni_wrapper_fault_injection(self):
        if self.gap_case != "missed-del":
            return ""
        return (
            'if [ "${CNI_COMMAND:-}" = DEL ]; then\n'
            '  case "${CNI_CONTAINERID:-}" in ""|*[!a-f0-9]*) exit 1;; esac\n'
            '  marker="/run/evpn-cni-evidence/suppress-del-$CNI_CONTAINERID"\n'
            '  if [ -f "$marker" ]; then\n'
            '    uid=$(cat "$marker") || exit 1\n'
            '    case ";${CNI_ARGS:-};" in *";K8S_POD_UID=$uid;"*) ;;\n'
            '      *) echo "DEL injection UID mismatch" >&2; exit 1;; esac\n'
            '    printf "%s\\n" "$uid" > "$dir/suppressed" || exit 1\n'
            '    echo 0 > "$dir/rc"\n'
            '    exit 0\n'
            '  fi\n'
            'fi\n')

    def endpoints_before_delete(self, pods):
        if not self.authenticated or self.foreign_witness is None:
            raise fixture.IsolationError("gap fixtures require authenticated continuity and foreign witness")
        for suffix, node in zip(("a", "b"), self.workers):
            self.wait_journal(node, pods[suffix]["metadata"]["uid"], "active")
        super().endpoints_before_delete(pods)
        if self.gap_case == "api-outage":
            self.api_outage(pods)
        else:
            self.missed_del(pods)

    def db_snapshot(self, pods):
        return endpoint_database_snapshot(self, pods)

    def check_from_original_call(self, node, call, check=True):
        return check_from_original_call(self, node, call, check)

    def api_outage(self, pods):
        node = self.workers[0]
        _, _, agents, _ = self.verify_operator()
        rule = api_outage_rule(self, node, agents)
        before = {worker: self.read_journal(worker) for worker in self.workers}
        db_before = self.db_snapshot(pods)
        self.record("api-outage-before.json", {"journals": before, "databases": db_before,
                                               "worker": node, "rule": rule})
        with worker_api_outage(self, node, rule):
            result = self.check_from_original_call(
                node, self.cni_attachment_ids["a"]["wrapperCallDirectory"], check=False)
            self.record("api-outage-check.json", {"returncode": result.returncode,
                                                 "stdout": result.stdout, "stderr": result.stderr})
            require_api_transport_failure(result)
            time.sleep(15)
            after = {worker: self.read_journal(worker) for worker in self.workers}
            assert_receipts_preserved(before, after)
            db_after = self.db_snapshot(pods)
            if db_after != db_before:
                raise fixture.IsolationError("API outage changed the exact owned NB/OVS rows")
            self.foreign_witness.verify("api-outage")
            self.record("api-outage-during.json", {"journals": after, "databases": db_after})
        self.check_recovery(pods, "api-restored")
        self.foreign_witness.verify("api-restored")
        self.gap_results["api-outage"] = "PASS"
        self.record("api-outage-result.json", {"status": "PASS", "injectionCleanup": "PASS",
                                               "type2Withdrawal": "NOT_TESTED"})

    def missed_del(self, pods):
        node = self.workers[0]
        original = pods["a"]
        uid = original["metadata"]["uid"]
        attachment = self.cni_attachment_ids["a"]
        container = attachment["sandboxID"]
        if not re.fullmatch("[a-f0-9]{64}", container) or not re.fullmatch("[a-f0-9-]{36}", uid):
            raise fixture.IsolationError("unexpected exact missed-DEL identity")
        before, ack = self.journal(node, uid, "active")
        survivor_before = self.db_snapshot(pods)["b"]
        marker = "/run/evpn-cni-evidence/suppress-del-" + container
        self.worker(node, "sh", "-ec", 'umask 077; set -C; printf "%s\\n" "$2" > "$1"',
                    "sh", marker, uid)
        self.record("missed-del-before.json", {"journal": before, "ack": ack,
                                              "attachment": attachment, "pod": original})
        try:
            self.k("-n", "cni-test", "delete", "pod", "pod-a", "--wait=true", "--timeout=120s")
            retired = self.k("-n", "cni-test", "get", "pod", "pod-a",
                             "--ignore-not-found", "-o", "json").stdout.strip()
            if retired:
                raise fixture.IsolationError("original Pod retirement was not independently confirmed")
            calls = self.worker(
                node, "sh", "-ec",
                'for d in /run/evpn-cni-evidence/call.*; do '
                'grep -Fxq "CNI_CONTAINERID=$1" "$d/env" && '
                'grep -Fxq "CNI_COMMAND=DEL" "$d/env" || continue; '
                'test -f "$d/suppressed" && test "$(cat "$d/suppressed")" = "$2" || exit 1; '
                'echo "$d"; done', "sh", container, uid).stdout.split()
            if not calls:
                raise fixture.IsolationError("no exact withheld DEL invocation was observed")
            after, tombstone = self.wait_journal(node, uid, "deleted")
            if tombstone["Receipt"] != ack["Receipt"]:
                raise fixture.IsolationError("orphan tombstone changed the original resource receipt")
            remaining = self.k(
                "-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--",
                "ovn-nbctl", "--format=json", "--columns=_uuid",
                "list", "Logical_Switch_Port").stdout
            require_uuid_absent(remaining, ack["Receipt"]["LSPUUID"])
            for table, field in (("Interface", "InterfaceUUID"), ("Port", "PortUUID")):
                remaining = self.runtime(node, "ovn", "ovs-vsctl", "--format=json",
                                         "--columns=_uuid", "list", table).stdout
                require_uuid_absent(remaining, ack["Receipt"][field])
            links = json.loads(self.worker(node, "ip", "-j", "-d", "link", "show").stdout)
            if any(link["ifindex"] == ack["Receipt"]["HostIfIndex"] or
                   link["ifname"] == ack["Spec"]["OVSInterfaceName"] for link in links):
                raise fixture.IsolationError("orphan host-link absence was not established")
            self.foreign_witness.verify("missed-del")
            self.record("missed-del-after.json", {
                "journal": after, "withheldDELCalls": calls, "podRetired": True,
                "exactOwnedRowsAbsent": True, "hostLinkAbsent": True,
            })
        finally:
            self.worker(node, "sh", "-ec",
                        'test -f "$1" && test "$(cat "$1")" = "$2" && rm -- "$1"',
                        "sh", marker, uid)
        manifest = json.loads((self.directory / "pod-a.json").read_text())
        self.apply("missed-del-recreated-a.json", manifest)
        self.k("-n", "cni-test", "wait", "--for=condition=Ready", "pod/pod-a", "--timeout=180s")
        pods["a"] = self.get_json("-n", "cni-test", "get", "pod", "pod-a")
        if pods["a"]["metadata"]["uid"] == uid:
            raise fixture.IsolationError("missed-DEL fixture did not recreate Pod A with a fresh UID")
        self.wait_journal(node, pods["a"]["metadata"]["uid"], "active")
        if self.db_snapshot(pods)["b"] != survivor_before:
            raise fixture.IsolationError("missed-DEL recovery changed the survivor's exact NB/OVS rows")
        self.check_recovery(pods, "missed-del-recreated")
        self.gap_results["missed-del"] = "PASS"
        self.record("missed-del-result.json", {"status": "PASS", "injectionCleanup": "PASS",
                                              "recreatedPodUID": pods["a"]["metadata"]["uid"]})

    def check_recovery(self, pods, stage):
        self.verify_bindings(pods)
        self.check_cni(pods)
        probes = {}
        for source, destination in (("a", "b"), ("b", "a")):
            output = self.k("-n", "cni-test", "exec", "pod-" + source, "--",
                            "ping", "-I", "net1", "-c", "3", "-W", "2",
                            fixture.secondary_ip(destination), timeout=30).stdout
            if not re.search(r"\b3 packets transmitted, 3 (?:packets )?received,\s*0(?:\.0+)?% packet loss\b",
                             output):
                raise fixture.IsolationError("post-fault net1 connectivity failed")
            probes[source] = {"podUID": pods[source]["metadata"]["uid"], "ping": output}
        self.record(stage + "-connectivity.json", {"status": "PASS", "probes": probes})

    def result_status(self):
        return "OPERATOR_CNI_LIFECYCLE_GAP_PASS"

    def result_details(self):
        if self.gap_results != {self.gap_case: "PASS"}:
            raise fixture.IsolationError("lifecycle gap case did not pass")
        return {**super().result_details(), "gapCases": self.gap_results,
                "foreignWitness": self.foreign_status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-disposable-host", action="store_true", required=True)
    parser.add_argument("--continuity-ctr", required=True, type=Path)
    parser.add_argument("--continuity-ctr-sha256", required=True)
    parser.add_argument("--case", required=True, choices=("missed-del", "api-outage"))
    args = parser.parse_args()
    if (args.continuity_ctr.is_symlink() or not args.continuity_ctr.is_file() or
            not re.fullmatch("[a-f0-9]{64}", args.continuity_ctr_sha256) or
            fixture.hashlib.sha256(args.continuity_ctr.read_bytes()).hexdigest() !=
            args.continuity_ctr_sha256):
        parser.error("ctr must be a regular file matching the explicit SHA256 pin")
    with lab.exclusive():
        LifecycleGaps(args.continuity_ctr, args.continuity_ctr_sha256, args.case).run()


if __name__ == "__main__":
    main()
