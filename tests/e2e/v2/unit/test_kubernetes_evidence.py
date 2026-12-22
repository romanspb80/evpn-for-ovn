"""Synthetic regression for the Kubernetes Multi-VTEP evidence foundation; not live evidence."""
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from core import suite_contracts as contracts
from core.suite_runner import SuiteRunner
from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import profile as p

RUN = "evpn-k8s-fixture-01"


def uid(label):
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, "evpn-v2-fixture-" + label))


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def envelope(record):
    raw = compact(record)
    return '{"Record":' + raw + ',"SHA256":"' + hashlib.sha256(raw.encode()).hexdigest() + '"}'


def deployment():
    installation = uid("core")
    return {"schema": p.DEPLOYMENT_SCHEMA, "runIdentity": RUN, "profileID": p.PROFILE_ID,
            "owner": "fixture-owner", "installationUID": installation, "clusterUID": uid("cluster"),
            "agentImage": "evpn4ovn/fixture:local", "workers": [
        {"name": name, "nodeUID": uid(name), "chassis": "chassis-" + name, "chassisUUID": uid(name+"-chassis"),
         "vtep": p.WORKER_VTEPS[i], "cniDomain": {"InstallationUID": installation, "NodeUID": uid(name),
           "BootID": uid("boot"), "NetworkNamespace": f"net:[{100+i}]", "ConfigDigest": hashlib.sha256(name.encode()).hexdigest()}}
        for i, name in enumerate(("fixture-worker", "fixture-worker2"))]}


def operator_fixture(expected):
    """Construct the same raw publication/journal chain as the legacy verifier tests.

    All UUIDs and the publication payload are synthetic; no status-only proof.
    """
    owner_key = "evpn.romanspb80.github.io/installation-uid"
    applied_key = "evpn.romanspb80.github.io/last-applied"
    install, cluster = expected["installationUID"], expected["clusterUID"]
    ds_uid, cm_uid = uid("daemonset"), uid("publication")
    selector = {"evpn.e2e/owner": expected["owner"]}
    assignments = [{"nodeName": w["name"], "nodeUID": w["nodeUID"], "chassis": w["chassis"],
                    "localVTEP": w["vtep"], "speakerRouterID": w["vtep"], "speakerASN": p.ASN,
                    "networks": [{"id": p.NETWORK, "logicalSwitch": p.NETWORK, "vni": p.VNI}]}
                   for w in expected["workers"]]
    agent = {"enabled": True, "image": expected["agentImage"], "nodeSelector": selector,
             "providerAttestation": True, "cniContinuityConfigPath": "/run/evpn-node-agent/cni.json",
             "type2JournalHostPath": "/var/lib/evpn-worker", "exportConfigPath": "/run/evpn-node-agent/export.json",
             "remoteConfigPath": "/run/evpn-node-agent/import.json"}
    core = {"apiVersion": "evpn.romanspb80.github.io/v1alpha1", "kind": "EvpnCore",
            "metadata": {"uid": install, "generation": 2, "namespace": p.NAMESPACE, "name": "evpn-core"},
            "spec": {"enabled": True, "dataplaneMode": "external-ovn", "bgp": {"provider": "k8gobgp"},
                     "appNamespace": p.NAMESPACE, "nodeAgent": agent,
                     "workerInventory": {"clusterUID": cluster, "revision": 1, "workers": assignments}},
            "status": {"dataplaneMode": "external-ovn", "ready": False, "phase": "Reconciling", "observedGeneration": 2,
                       "conditions": [{"type": n, "status": s, "observedGeneration": 2} for n,s in (
                           ("InventoryPublished", "True"), ("InventoryRolloutReady", "True"),
                           ("InventoryAccepted", "Unknown"), ("RuntimeReady", "Unknown"), ("MigrationRequired", "False"))],
                       "managedResources": [{"apiVersion": api, "kind": kind, "namespace": p.NAMESPACE,
                                             "name": name, "uid": ident, "state": "Observed"} for api,kind,name,ident in (
                           ("apps/v1","DaemonSet","evpn-node-agent",ds_uid), ("v1","ConfigMap","evpn-worker-inventory",cm_uid))]}}
    args = ["--ovsdb-endpoint=unix:/var/run/openvswitch/db.sock", "--cni-continuity-config="+agent["cniContinuityConfigPath"],
            "--evpn-export-config="+agent["exportConfigPath"], "--evpn-remote-config="+agent["remoteConfigPath"],
            "--worker-inventory-namespace="+p.NAMESPACE, "--worker-inventory-uid="+cm_uid,
            "--worker-inventory-cluster-uid="+cluster, "--worker-inventory-installation-uid="+install,
            "--worker-inventory-journal=/var/lib/evpn-node-agent/inventory"]
    template = {"hostNetwork": True, "hostPID": True, "nodeSelector": selector,
                "serviceAccountName": "evpn-provider-observer", "automountServiceAccountToken": True,
                "containers": [{"name": "agent", "image": expected["agentImage"], "args": args}]}
    ds = {"apiVersion": "apps/v1", "kind": "DaemonSet", "metadata": {"name": "evpn-node-agent", "namespace": p.NAMESPACE,
          "uid": ds_uid, "generation": 3, "labels": {owner_key: install}, "annotations": {owner_key: install}},
          "spec": {"template": {"spec": template}}, "status": {"observedGeneration": 3,
              "desiredNumberScheduled": 2, "updatedNumberScheduled": 2, "numberReady": 2, "numberAvailable": 2}}
    nodes, pods = [], []
    for w in expected["workers"]:
        name = w["name"]
        nodes.append({"metadata": {"name": name, "uid": w["nodeUID"], "labels": selector},
                      "status": {"conditions": [{"type": "Ready", "status": "True"}]}})
        pods.append({"metadata": {"uid": uid(name+"-agent"), "namespace": p.NAMESPACE, "ownerReferences": [
            {"apiVersion": "apps/v1", "kind": "DaemonSet", "name": "evpn-node-agent", "uid": ds_uid, "controller": True}]},
            "spec": {**copy.deepcopy(template), "nodeName": name}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}})
    publication_text = compact({"version": 1, "revision": 1, "clusterUID": cluster, "installationUID": install, "workers": assignments})
    digest = hashlib.sha256(publication_text.encode()).hexdigest()
    data = {"inventory.json": publication_text, "revision": "1", "installationUID": install, "sha256": digest}
    applied = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "evpn-worker-inventory", "namespace": p.NAMESPACE,
               "annotations": {owner_key: install}}, "data": data}
    publication = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "evpn-worker-inventory", "namespace": p.NAMESPACE,
         "uid": cm_uid, "labels": {"app.kubernetes.io/managed-by": "evpn-core-operator", owner_key: install},
         "annotations": {owner_key: install, applied_key: compact(applied)}}, "data": data}
    journals = {}
    for assignment in assignments:
        name = assignment["nodeName"]
        domain = {"InstallationUID": install, "NodeUID": assignment["nodeUID"],
                  "BootID": str(uuid.uuid5(uuid.NAMESPACE_OID, "worker-inventory-fence-v1")),
                  "NetworkNamespace": "worker-inventory:"+cluster,
                  "ConfigDigest": hashlib.sha256(("worker-inventory-v1:"+cluster).encode()).hexdigest()}
        state = {"version": 1, "clusterUID": cluster, "installationUID": install, "nodeName": name,
                 "nodeUID": assignment["nodeUID"], "revision": 1, "digest": digest,
                 "workerDigest": hashlib.sha256(compact(assignment).encode()).hexdigest()}
        journals[name] = envelope({"Version": 1, "Domain": domain, "Sequence": 1, "State": state, "Pending": None})
    return {"schema": ev.OPERATOR_SCHEMA, "runIdentity": RUN, "profileID": p.PROFILE_ID, "core": core,
            "lease": {"apiVersion": "coordination.k8s.io/v1", "kind": "Lease", "metadata": {"uid": uid("lease"),
                 "name": "evpn-core-installation", "namespace": "evpn-operator-system"}, "spec": {"holderIdentity": install}},
            "daemonset": ds, "pods": pods, "nodes": nodes, "publication": publication, "journals": journals,
            "agentNodeNames": {w["name"]: w["name"] for w in expected["workers"]}}


def endpoint_fixture(endpoint, worker, owner, incarnation):
    key = endpoint.role + incarnation
    pod_uid = uid("pod-"+key)
    container = hashlib.sha256(key.encode()).hexdigest()
    ep_id = f"{p.NETWORK}|{p.ATTACHMENT}|{pod_uid}"
    # Host name computed by the same FNV algorithm as the Go fixture.
    host_key = f"{p.NETWORK}|{p.ATTACHMENT}|{ep_id}"
    def h(value):
        result = 2166136261
        for byte in value.encode():
            result = ((result ^ byte) * 16777619) % 2**32
        return f"{result:08x}"
    host = "evp" + (h(host_key) + h(host_key + "-alt"))[:12]
    import re
    lsp = "-".join(("net1", p.NETWORK, p.ATTACHMENT, re.sub(r"[^a-z0-9-]", "", ep_id.lower())))[:63]
    pod = {"metadata": {"uid": pod_uid, "name": endpoint.name, "namespace": p.NAMESPACE,
            "labels": {"evpn.e2e/owner": owner}, "annotations": {"k8s.v1.cni.cncf.io/network-status": compact([
                {"interface": "net1", "ips": [endpoint.ip], "mac": endpoint.mac}])}},
           "spec": {"nodeName": worker["name"]}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}
    receipt = {"SwitchUUID": uid("switch"), "LSPUUID": uid("lsp-"+key), "InterfaceUUID": uid("iface-"+key),
               "PortUUID": uid("port-"+key), "BridgeUUID": uid("bridge-"+worker["name"]), "HostIfIndex": 10,
               "NetNSDevice": 4, "NetNSInode": 99}
    processes = [{"PID": i, "StartTicks": "123", "ExecutableSHA256": "a"*64, "BootID": worker["cniDomain"]["BootID"]} for i in (101,102,103,104)]
    ack = {"Identity": {"endpoint_id": ep_id, "network_id": p.NETWORK, "attachment_id": p.ATTACHMENT,
                        "workload_uid": pod_uid, "incarnation": container},
           "Runtime": {"cni_version": "1.0.0", "container_id": container, "netns_path": "/var/run/netns/"+key, "if_name": "net1"},
           "Attachment": {"logical_switch": p.NETWORK, "ovs_interface_name": "net1", "static_ip_cidr": endpoint.cidr, "static_mac": endpoint.mac},
           "Spec": {"ID": ep_id, "NetworkID": p.NETWORK, "AttachmentID": p.ATTACHMENT, "Incarnation": container,
                    "Workload": {"Kind": "pod", "UID": pod_uid, "Name": endpoint.name, "Namespace": p.NAMESPACE, "NodeName": worker["name"]},
                    "LogicalSwitch": p.NETWORK, "LogicalSwitchPort": lsp, "OVSInterfaceName": host, "MACAddress": endpoint.mac, "IPAddresses": [endpoint.cidr]},
           "Result": {"cni_version": "1.0.0", "interfaces": [{"name": "net1", "mac": endpoint.mac, "sandbox": "/var/run/netns/"+key}], "ips": [{"address": endpoint.cidr}]}, "Receipt": receipt, "State": "active",
           "Admission": {"Caller": processes[0], "Processes": processes, "ContainerID": container, "PodUID": pod_uid,
                         "NetNSDevice": receipt["NetNSDevice"], "NetNSInode": receipt["NetNSInode"]},
           "CreatedAt": "2026-12-12T10:00:00Z", "VerifiedAt": "2026-12-12T10:00:03Z", "VerifyBy": "2026-12-12T10:01:00Z"}
    return {"pod": pod, "key": f"{p.NETWORK}|{p.ATTACHMENT}|{ep_id}", "ack": ack, "node": worker["name"],
            "nb": {"name": lsp, "uuid": receipt["LSPUUID"], "switchUUID": receipt["SwitchUUID"]},
            "sb": {"logicalPort": lsp, "uuid": uid("pb-"+key), "chassisUUID": worker["chassisUUID"], "up": True},
            "ovs": {"name": host, "uuid": receipt["InterfaceUUID"], "portUUID": receipt["PortUUID"], "bridgeUUID": receipt["BridgeUUID"],
                    "workloadUID": pod_uid, "logicalPort": lsp}}


def cni_fixture(expected):
    initial = [endpoint_fixture(e, expected["workers"][e.worker_index], expected["owner"], "old") for e in p.ENDPOINTS]
    new = endpoint_fixture(p.ENDPOINTS[0], expected["workers"][0], expected["owner"], "new")
    deleted = copy.deepcopy(initial[0]); deleted["ack"]["State"] = "deleted"
    def phase(active, tombstones, index):
        def u(value): return ["uuid", value]
        def st(values): return ["set", list(values)]
        def mp(value): return ["map", list(map(list, value.items()))]
        def table(headings, rows): return compact({"headings": headings, "data": rows})
        def ids(item):
            ident = item["ack"]["Identity"]
            return mp({"evpn.framework/managed-by": "evpn-node-agent", "evpn.framework/endpoint-id": ident["endpoint_id"],
                "evpn.framework/network-id": p.NETWORK, "evpn.framework/attachment-id": p.ATTACHMENT,
                "evpn.framework/workload-uid": ident["workload_uid"], "evpn.framework/incarnation": ident["incarnation"],
                "iface-id": item["nb"]["name"]})
        payload = {"podList": {"kind": "PodList", "items": [copy.deepcopy(i["pod"]) for i in active]},
                   "nbTables": {"Logical_Switch": table(["_uuid","name","ports"], [[u(uid("switch")),p.NETWORK,st(u(i["nb"]["uuid"]) for i in active)]]),
                     "Logical_Switch_Port": table(["_uuid","name","external_ids","addresses"], [[u(i["nb"]["uuid"]),i["nb"]["name"],ids(i),st([i["ack"]["Spec"]["MACAddress"]+" "+i["ack"]["Spec"]["IPAddresses"][0]])] for i in active])},
                   "sbTables": {"Chassis": table(["_uuid","name","hostname"], [[u(w["chassisUUID"]),w["chassis"],w["name"]] for w in expected["workers"]]),
                     "Port_Binding": table(["_uuid","logical_port","chassis","up"], [[u(i["sb"]["uuid"]),i["sb"]["logicalPort"],u(i["sb"]["chassisUUID"]),True] for i in active])},
                   "ovsTables": {}, "journals": {}}
        for w in expected["workers"]:
            name=w["name"]; items=[i for i in active if i["node"]==name]
            payload["ovsTables"][name] = {
                "Open_vSwitch": table(["_uuid","external_ids"], [[u(uid("ovs-"+name)),mp({"system-id":w["chassis"]})]]),
                "Interface": table(["_uuid","name","external_ids","ofport","error"], [[u(i["ovs"]["uuid"]),i["ovs"]["name"],ids(i),10,st([])] for i in items]),
                "Port": table(["_uuid","name","interfaces"], [[u(i["ovs"]["portUUID"]),i["ovs"]["name"],u(i["ovs"]["uuid"])] for i in items]),
                "Bridge": table(["_uuid","name","ports"], [[u(uid("bridge-"+name)),"br-int",st(u(i["ovs"]["portUUID"]) for i in items)]])}
            entries = {item["key"]: item["ack"] for item in active + tombstones if item["node"] == name}
            payload["journals"][name] = envelope({"Version": 1, "Domain": w["cniDomain"], "Sequence": 10+index,
                                                         "State": {"Version": 1, "Endpoints": entries}, "Pending": None})
        return payload
    return {"schema": ev.CNI_SCHEMA, "runIdentity": RUN, "profileID": p.PROFILE_ID, "phases": {
        "before": phase(initial, [], 0), "withdrawn": phase(initial[1:], [deleted], 1),
        "restored": phase([new]+initial[1:], [deleted], 2)}}


class KubernetesEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.expected = deployment()

    def operator(self, value):
        return ev.validate_operator_reconciliation(value, expected=self.expected, run_identity=RUN)

    def cni(self, value):
        return ev.validate_cni_lifecycle(value, expected=self.expected, run_identity=RUN)

    def test_operator_exact_publication_and_fences_not_runtime_claim(self):
        value = operator_fixture(self.expected)
        self.operator(value)
        self.assertEqual(value["core"]["status"]["phase"], "Reconciling")
        for mutate in (
            lambda d: d["core"]["status"].update(ready=True, phase="Ready"),
            lambda d: d["core"]["status"].update(observedGeneration=1),
            lambda d: d["lease"]["spec"].update(holderIdentity=uid("other")),
            lambda d: d["publication"]["data"].update(sha256="0"*64),
            lambda d: d["pods"][0]["spec"].update(nodeName=d["pods"][1]["spec"]["nodeName"]),
            lambda d: d["agentNodeNames"].clear(),
            lambda d: d["nodes"][0]["metadata"].update(uid=uid("foreign-node")),
            lambda d: d["core"]["spec"]["workerInventory"]["workers"][0].update(localVTEP="198.18.30.99"),
        ):
            altered = copy.deepcopy(value); mutate(altered)
            with self.subTest(altered=mutate), self.assertRaises((ValueError, KeyError)):
                self.operator(altered)

    def test_operator_rejects_rehashed_stale_local_fence(self):
        value = operator_fixture(self.expected)
        name = self.expected["workers"][0]["name"]
        record = json.loads(value["journals"][name])["Record"]
        record["State"]["revision"] = 0
        value["journals"][name] = envelope(record)
        with self.assertRaisesRegex(ValueError, "fence"):
            self.operator(value)

    def test_deployment_identity_rejects_stale_and_duplicate_worker(self):
        p.validate_deployment_identity(self.expected, run_identity=RUN)
        with self.assertRaisesRegex(ValueError, "run/profile"):
            p.validate_deployment_identity(self.expected, run_identity="different-run")
        altered = copy.deepcopy(self.expected)
        altered["workers"][1]["chassisUUID"] = altered["workers"][0]["chassisUUID"]
        with self.assertRaisesRegex(ValueError, "duplicate worker"):
            p.validate_deployment_identity(altered, run_identity=RUN)

    def test_cni_del_add_and_survivor_receipts(self):
        self.cni(cni_fixture(self.expected))

    def test_cni_rejects_invalid_journals_even_with_valid_hash(self):
        base = cni_fixture(self.expected)
        node = self.expected["workers"][0]["name"]
        for change in (lambda r: r.update(Pending={"intent": "DEL"}),
                       lambda r: r["Domain"].update(NodeUID=uid("foreign")),
                       lambda r: r.update(Sequence=1),
                       lambda r: next(iter(r["State"]["Endpoints"].values()))["Admission"].update(NetNSInode=666),
                       lambda r: next(iter(r["State"]["Endpoints"].values()))["Admission"]["Processes"][1].update(PID=101),
                       lambda r: next(iter(r["State"]["Endpoints"].values())).update(VerifiedAt="2026-12-12T11:00:00Z")):
            value = copy.deepcopy(base)
            r = json.loads(value["phases"]["restored"]["journals"][node])["Record"]; change(r)
            value["phases"]["restored"]["journals"][node] = envelope(r)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.cni(value)
        value = copy.deepcopy(base); value["phases"]["before"]["journals"][node] += "x"
        with self.assertRaises(ValueError): self.cni(value)

    def test_cni_rejects_survivor_changes_and_stale_runtime_resources(self):
        base = cni_fixture(self.expected)
        for field, table in (("nbTables", "Logical_Switch_Port"), ("sbTables", "Port_Binding")):
            value = copy.deepcopy(base)
            old = json.loads(value["phases"]["before"][field][table])["data"][0]
            doc = json.loads(value["phases"]["withdrawn"][field][table]); doc["data"].append(old)
            value["phases"]["withdrawn"][field][table] = compact(doc)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "deleted endpoint remains"):
                self.cni(value)
        node = self.expected["workers"][0]["name"]
        for table in ("Interface", "Port"):
            value = copy.deepcopy(base)
            old = json.loads(value["phases"]["before"]["ovsTables"][node][table])["data"][0]
            doc = json.loads(value["phases"]["restored"]["ovsTables"][node][table]); doc["data"].append(old)
            value["phases"]["restored"]["ovsTables"][node][table] = compact(doc)
            with self.assertRaisesRegex(ValueError, "deleted endpoint"):
                self.cni(value)
        value = copy.deepcopy(base); doc = json.loads(value["phases"]["restored"]["sbTables"]["Port_Binding"])
        doc["data"][1][0] = ["uuid",uid("replaced-sibling-binding")]
        value["phases"]["restored"]["sbTables"]["Port_Binding"] = compact(doc)
        with self.assertRaisesRegex(ValueError, "survivor/sibling"):
            self.cni(value)
        value = copy.deepcopy(base); doc = json.loads(value["phases"]["before"]["sbTables"]["Port_Binding"])
        doc["data"][0][3] = False; value["phases"]["before"]["sbTables"]["Port_Binding"] = compact(doc)
        with self.assertRaisesRegex(ValueError, "SB binding"):
            self.cni(value)

    def test_raw_inventory_rejects_wrong_owner_duplicate_and_incomplete_table(self):
        base = cni_fixture(self.expected)
        node = self.expected["workers"][0]["name"]
        for change in (lambda d: d["nbTables"].pop("Logical_Switch"),
                       lambda d: d["podList"].update(metadata={"continue":"more"}),
                       lambda d: d["ovsTables"][node].pop("Port")):
            value=copy.deepcopy(base); change(value["phases"]["before"])
            with self.assertRaises(ValueError): self.cni(value)
        for duplicate in (True,False):
            value=copy.deepcopy(base); doc=json.loads(value["phases"]["before"]["nbTables"]["Logical_Switch_Port"])
            if duplicate: doc["data"].append(doc["data"][0])
            else: doc["data"][0][2] = ["map",[]]
            value["phases"]["before"]["nbTables"]["Logical_Switch_Port"]=compact(doc)
            with self.assertRaises(ValueError): self.cni(value)

    def test_cni_rejects_stale_pod_uid_and_missing_del(self):
        base = cni_fixture(self.expected)
        value = copy.deepcopy(base); value["phases"]["restored"] = value["phases"]["before"]
        with self.assertRaisesRegex(ValueError, "reused old Pod"):
            self.cni(value)
        value = copy.deepcopy(base); node = self.expected["workers"][0]["name"]
        r = json.loads(value["phases"]["withdrawn"]["journals"][node])["Record"]
        r["State"]["Endpoints"] = {key: ack for key, ack in r["State"]["Endpoints"].items() if ack["State"] != "deleted"}
        value["phases"]["withdrawn"]["journals"][node] = envelope(r)
        with self.assertRaisesRegex(ValueError, "exact CNI ACK"):
            self.cni(value)

    def test_catalog_requires_both_kubernetes_contracts_and_blocks_cleanup(self):
        runner = SuiteRunner()
        ordered = [c.id for c in runner.resolve(p.PROFILE_ID)]
        self.assertEqual(len(ordered), 17)
        self.assertLess(ordered.index("TSV2-C201"), ordered.index("TSV2-C202"))
        self.assertLess(ordered.index("TSV2-C202"), ordered.index("TSV2-C010"))
        self.assertLess(ordered.index("TSV2-C010"), ordered.index("TSV2-C011"))
        for cid in ("TSV2-C101", "TSV2-C201", "TSV2-C202"):
            with patch.dict(contracts.CATALOG, {cid: replace(contracts.CATALOG[cid], mandatory=False)}):
                with self.assertRaisesRegex(RuntimeError, cid): runner.resolve(p.PROFILE_ID)
        calls = []
        def failed_operator(): raise ValueError("bad publication")
        handlers = {c.case_id: lambda: {"observations": {"test": True}} for c in runner.resolve(p.PROFILE_ID)}
        handlers["case-k8s-operator"] = failed_operator
        handlers["case-cleanup"] = lambda: calls.append("cleanup")
        result = runner.execute(profile_id=p.PROFILE_ID, execute=True, run_identity=RUN,
                                source_snapshot={}, artifact_identity={}, case_handlers=handlers)
        by_id = {c["id"]: c for c in result["contracts"]}
        self.assertEqual(by_id["TSV2-C201"]["status"], "FAILED")
        for cid in ("TSV2-C202", "TSV2-C010", "TSV2-C011"):
            self.assertEqual(by_id[cid]["status"], "NOT_EXECUTED")
        self.assertEqual(calls, [])

    def test_runner_reopens_kubernetes_artifacts_not_status_only(self):
        runner = SuiteRunner()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/p.DEPLOYMENT_ARTIFACT).write_text(compact(self.expected))
            for cid, filename, observation in (("TSV2-C201", ev.OPERATOR_ARTIFACT, operator_fixture(self.expected)),
                                              ("TSV2-C202", ev.CNI_ARTIFACT, cni_fixture(self.expected))):
                path = root/filename
                path.write_text(compact(observation))
                def check(data):
                    runner._validate_contract_semantics(contract_id=cid, observations=data, profile_id=p.PROFILE_ID,
                        evidence_phase="EXECUTE", run_identity=RUN, evidence_dir=root)
                check(observation)
                with self.assertRaisesRegex(RuntimeError, "persisted Kubernetes"):
                    check({"status": "PASS"})
                path.unlink(); path.symlink_to(root/p.DEPLOYMENT_ARTIFACT)
                with self.assertRaisesRegex(RuntimeError, "missing or unsafe"):
                    check(observation)

    def test_kubernetes_acceptance_stays_fail_closed_until_live_adapter(self):
        runner = SuiteRunner()
        result = runner.validate_evidence(profile_id=p.PROFILE_ID, evidence={}, cleanup_status="PASS_INDEPENDENTLY_VERIFIED")
        self.assertNotEqual(result["finalAcceptance"], "PASS")
        self.assertIn("Kubernetes final acceptance requires pinned post-teardown replay", result["issues"])
