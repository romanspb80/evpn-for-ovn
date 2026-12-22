"""Synthetic runtime regression, not live qualification evidence."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from evidence import kubernetes as ev, kubernetes_forwarding as fw
from profiles.kubernetes_multi_vtep import adapter, deployment as dep, profile as p, workloads
from unit.test_kubernetes_evidence import RUN, deployment, operator_fixture, cni_fixture, uid
from unit.test_kubernetes_forwarding import table, u


def reply(value=None, rc=0):
    return SimpleNamespace(returncode=rc,stdout="" if value is None else value if isinstance(value,str)
                           else json.dumps(value),stderr="" if rc==0 else "simulated API failure")


def config_for(w):
    fields=("CNIExecutableSHA256","MultusExecutableSHA256","RuntimeExecutableSHA256",
            "WrapperExecutableSHA256","WrapperScriptSHA256")
    domain={k:v for k,v in w["cniDomain"].items() if k!="ConfigDigest"}
    return {"JournalDirectory":"/var/lib/evpn-node-agent/cni","Create":True,"Domain":domain,
            "NodeName":w["name"],"Kubeconfig":"","CRIEndpoint":"unix:///run/containerd/containerd.sock",
            "CTRPath":"/usr/local/libexec/evpn-ctr","CTRSHA256":"f"*64,"Networks":{"tenant-a":"tenant-a"},
            "Admission":{**{k:str(i+1)*64 for i,k in enumerate(fields)},"WrapperScriptPath":"/opt/cni/bin/evpn-cni"}}


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.expected=deployment()
        for w,ip in zip(self.expected["workers"],("172.18.0.2","172.18.0.3")):
            w["geneveIP"]=ip
        self.names=[w["name"] for w in self.expected["workers"]]
        self.by_name={w["name"]:w for w in self.expected["workers"]}
        self.rendered={"workers":{w["name"]:{**w,"cni.json":config_for(w)} for w in self.expected["workers"]}}
        self.actual=deepcopy(self.rendered)
        self.discovered={w["name"]:{k:w[k] for k in ("nodeUID","chassis","chassisUUID")} for w in self.expected["workers"]}
        obs=operator_fixture(self.expected)
        self.core=obs["core"]
        self.core["spec"]["nodeAgent"]["ovnNBEndpoint"]=dep.NB_ENDPOINT
        self.nodes={n["metadata"]["name"]:n for n in obs["nodes"]}
        for name,n in self.nodes.items():
            n["kind"]="Node"
            n["status"]["addresses"]=[{"type":"InternalIP","address":self.by_name[name]["geneveIP"]}]
        self.chassis=table(fw.CHASSIS_COLUMNS,[[u(w["chassisUUID"]),w["chassis"],w["name"],u(uid(w["name"]+"encap"))] for w in self.expected["workers"]])
        self.encaps=table(fw.ENCAP_COLUMNS,[[u(uid(w["name"]+"encap")),"geneve",w["geneveIP"],w["chassis"]] for w in self.expected["workers"]])
        self.guard=Mock()
        self.k=Mock(side_effect=self.k_impl)
        self.w=Mock(side_effect=self.w_impl)
        self.r=Mock(side_effect=self.r_impl)

    def k_impl(self,*args,**kwargs):
        if "evpncore" in args:return reply(self.core)
        if args[:2]==("get","node"):return reply(self.nodes[args[2]])
        if args[-1]=="Chassis":return reply(self.chassis)
        if args[-1]=="Encap":return reply(self.encaps)
        self.fail(f"unexpected API call {args}")

    def w_impl(self,node,*args,**kwargs):
        w=self.by_name[node]
        if args==("ip","-j","-4","addr","show"):
            return reply([{"addr_info":[{"family":"inet","local":w[key]}]} for key in ("geneveIP","vtep")])
        if args==("cat",dep.CONFIG_PATH):return reply(self.actual["workers"][node]["cni.json"])
        if args==("cat","/proc/sys/kernel/random/boot_id"):return reply(w["cniDomain"]["BootID"])
        if args==("readlink","/proc/self/ns/net"):return reply(w["cniDomain"]["NetworkNamespace"])
        self.fail(f"unexpected worker call {args}")

    def r_impl(self,node,*args,**kwargs):
        key={"external_ids:system-id":"chassis","external_ids:ovn-encap-ip":"geneveIP",
             "external_ids:ovn-evpn-local-ip":"vtep"}[args[-1]]
        return reply(json.dumps(self.by_name[node][key])+"\n")

    def collect(self):
        return dep.collect_deployment_identity(run_identity=RUN,owner=self.expected["owner"],
            installation=self.expected["installationUID"],cluster_uid=self.expected["clusterUID"],
            agent_image=self.expected["agentImage"],worker_names=self.names,discovered=self.discovered,
            rendered=self.rendered,guard=self.guard,kubectl=self.k,worker=self.w,runtime=self.r)

    def test_digest_matches_independent_go_serialization(self):
        w=self.expected["workers"][0]; cfg=config_for(w)
        # Golden digest independently calculated using the exact Go struct
        # shape and JSON tags in the product, not from a case journal.
        expected_digest="6eaa9484e7f8e82158ff7cd76fa1a3bb1610683183ed88b0684af6097de86830"
        result=dep.cni_domain(cfg,node=w["name"],node_uid=w["nodeUID"],
            installation=self.expected["installationUID"],boot=w["cniDomain"]["BootID"],netns=w["cniDomain"]["NetworkNamespace"])
        self.assertEqual(result["ConfigDigest"],expected_digest)
        cfg["Admission"]["WrapperScriptSHA256"]="0"*64
        changed=dep.cni_domain(cfg,node=w["name"],node_uid=w["nodeUID"],
            installation=self.expected["installationUID"],boot=w["cniDomain"]["BootID"],netns=w["cniDomain"]["NetworkNamespace"])
        self.assertNotEqual(changed,result)
        cfg["Domain"]["ConfigDigest"]=expected_digest
        with self.assertRaisesRegex(ValueError,"digest pin mismatch"):
            dep.cni_domain(cfg,node=w["name"],node_uid=w["nodeUID"],installation=self.expected["installationUID"],
                boot=w["cniDomain"]["BootID"],netns=w["cniDomain"]["NetworkNamespace"])

    def test_collect_and_exclusive_persist(self):
        result=self.collect()
        for actual,w in zip(result["workers"],self.expected["workers"]):
            self.assertEqual(actual["geneveIP"],w["geneveIP"])
            self.assertEqual(actual["chassisUUID"],w["chassisUUID"])
            self.assertNotEqual(actual["cniDomain"]["ConfigDigest"],w["cniDomain"]["ConfigDigest"])
        self.assertFalse(any("journal.json" in str(c) for c in self.w.call_args_list))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/p.DEPLOYMENT_ARTIFACT
            self.assertEqual(dep.persist_deployment_identity(d,result,run_identity=RUN,guard=self.guard),result)
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):dep.persist_deployment_identity(d,result,run_identity=RUN,guard=self.guard)

    def test_config_node_and_chassis_drift_fail(self):
        for mutate in (
            lambda:self.actual["workers"][self.names[0]]["cni.json"].update(CTRSHA256="0"*64),
            lambda:self.nodes[self.names[0]]["metadata"].update(uid=uid("other")),
            lambda:self.core["metadata"].update(uid=uid("other")),
        ):
            core,nodes,actual=deepcopy(self.core),deepcopy(self.nodes),deepcopy(self.actual)
            mutate()
            with self.assertRaises(ValueError):self.collect()
            self.core,self.nodes,self.actual=core,nodes,actual
        self.encaps=self.encaps.replace("172.18.0.2","172.18.0.99")
        with self.assertRaisesRegex(ValueError,"Geneve Encap differs"):self.collect()

    def test_guard_failure_precedes_queries(self):
        self.guard.side_effect=RuntimeError("D40 denied")
        with self.assertRaisesRegex(RuntimeError,"D40 denied"):self.collect()
        self.k.assert_not_called();self.w.assert_not_called();self.r.assert_not_called()


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.directory=Path(temp.name).resolve(); self.expected=deployment()
        path=self.directory/p.DEPLOYMENT_ARTIFACT;path.write_text(json.dumps(self.expected));path.chmod(0o600)
        self.phases=cni_fixture(self.expected)["phases"]
        self.phase="before"; self.objects={}; self.requests=[];self.guard=Mock()
        self.command=Mock(side_effect=self.api)
        self.case=adapter.KubernetesCaseAdapter(expected=self.expected,run_identity=RUN,evidence_dir=self.directory,
            guard=self.guard,kubectl=self.command,worker=Mock(),runtime=Mock())
        self.runtime=workloads.WorkloadRuntime(self.case,timeout=.2,interval=.001)
        for module in (adapter,workloads):
            mocked=patch.object(module,"collect_cni_phase",side_effect=lambda **kw:deepcopy(self.phases[self.phase]))
            mocked.start();self.addCleanup(mocked.stop)

    def api(self,*args,**kwargs):
        if args[:3]==("-n",p.NAMESPACE,"get"):
            return reply(self.objects.get((args[3],args[4])))
        if args[0]=="create":
            obj=json.loads(Path(args[2]).read_text());name=obj["metadata"]["name"]
            self.requests.append((args,deepcopy(obj)))
            kind={"Pod":"pod","NetworkAttachmentDefinition":"network-attachment-definition"}[obj["kind"]]
            if (kind,name) in self.objects:return reply(rc=1)
            if kind=="pod":
                phase="restored" if self.phase=="withdrawn" else "before"
                row=next(x for x in self.phases[phase]["podList"]["items"] if x["metadata"]["name"]==name)
                obj["metadata"].update({**row["metadata"],"annotations":{**obj["metadata"]["annotations"],**row["metadata"]["annotations"]}})
                obj["status"]=row["status"]
                self.phase=phase
            else:obj["metadata"]["uid"]=uid("nad-"+name)
            self.objects[(kind,name)]=deepcopy(obj);return reply(obj)
        if args[:2]==("delete","--raw"):
            name=args[2].rsplit("/",1)[-1];options=json.loads(Path(args[4]).read_text())
            self.requests.append((args,options))
            existing=self.objects[("pod",name)]
            if options["preconditions"]["uid"]!=existing["metadata"]["uid"]:return reply(rc=1)
            self.objects.pop(("pod",name));self.phase="withdrawn"
            return reply({"kind":"Status","status":"Success","details":{"uid":existing["metadata"]["uid"],"name":name}})
        self.fail(f"unexpected API command {args}")

    def withdraw(self):
        request=self.case.withdrawal_preconditions()
        self.runtime.delete_pod(request["namespace"],request["name"],request["deleteOptions"])
        self.runtime.await_phase("withdrawn"); self.case.capture_cni_phase("withdrawn")

    def test_three_roles_atomic_delete_create_only_restore(self):
        self.runtime.create_initial()
        self.assertEqual(set(self.case.bound_pod_uids),{"a","b","survivor-a"})
        self.assertEqual(len(self.requests),6)
        self.assertEqual(self.case.expected["workers"][0]["name"],self.objects[("pod",p.endpoint_for_role("survivor-a").name)]["spec"]["nodeName"])
        self.withdraw()
        request,body=self.requests[-1]
        self.assertEqual(request[:3],("delete","--raw","/api/v1/namespaces/evpn-system/pods/tenant-a-worker-a"))
        self.assertEqual(body,{"apiVersion":"v1","kind":"DeleteOptions","preconditions":{"uid":self.case.bound_pod_uids["a"]}})
        nad=self.runtime.get_nad(p.endpoint_for_role("a").name)
        self.runtime.create_pod(self.case.recreation_objects(nad))
        self.runtime.await_phase("restored");self.case.capture_cni_phase("restored")
        self.assertNotEqual(self.case.restored_pod_uid,self.case.bound_pod_uids["a"])
        self.assertEqual(self.case.cni_case()["phases"],self.phases)
        self.assertEqual(len(self.requests),8)
        self.assertEqual(self.case.identities["before"]["survivor-a"],self.case.identities["restored"]["survivor-a"])

    def test_existing_object_rejected_before_first_mutation(self):
        self.objects[("pod",p.endpoint_for_role("survivor-a").name)]={"kind":"Pod"}
        with self.assertRaisesRegex(ValueError,"already exists"):self.runtime.create_initial()
        self.assertEqual(self.requests,[])

    def test_replaced_uid_rejected_before_delete(self):
        self.runtime.create_initial();name=p.endpoint_for_role("a").name
        self.objects[("pod",name)]["metadata"]["uid"]=uid("replacement")
        req=self.case.withdrawal_preconditions()
        with self.assertRaisesRegex(ValueError,"UID changed"):
            self.runtime.delete_pod(req["namespace"],req["name"],req["deleteOptions"])
        self.assertEqual(len(self.requests),6)

    def test_api_failure_no_name_only_fallback(self):
        self.runtime.create_initial(); original=self.command.side_effect
        self.command.side_effect=lambda *a,**kw:reply(rc=1) if a[:2]==("delete","--raw") else original(*a,**kw)
        req=self.case.withdrawal_preconditions()
        for _ in range(2):
            with self.assertRaises(ValueError):self.runtime.delete_pod(req["namespace"],req["name"],req["deleteOptions"])
        deletes=[c for c in self.command.call_args_list if c.args and c.args[0]=="delete"]
        self.assertEqual(len(deletes),1);self.assertEqual(deletes[0].args[1],"--raw")

    def test_restore_rejects_changed_nad_or_missing_del(self):
        self.runtime.create_initial();name=p.endpoint_for_role("a").name
        _,pod=p.workload_objects(self.expected,run_identity=RUN,role="a")
        with self.assertRaisesRegex(ValueError,"durable DEL"):self.runtime.create_pod(pod)
        self.withdraw()
        self.objects[("network-attachment-definition",name)]["metadata"]["uid"]=uid("new-nad")
        with self.assertRaisesRegex(ValueError,"NAD identity changed"):self.runtime.create_pod(pod)
        self.assertEqual(len(self.requests),7)

    def test_guard_failure_does_not_send_mutation(self):
        self.guard.side_effect=RuntimeError("D40 blocked")
        with self.assertRaisesRegex(RuntimeError,"D40 blocked"):self.runtime.create_initial()
        self.command.assert_not_called()

    def test_bound_uid_mismatch_blocks_capture_even_for_valid_evidence(self):
        ids=ev.validate_cni_phase(self.phases["before"],expected=self.expected,run_identity=RUN,phase="before")
        self.case.bind_initial_pod_uids({role:uid("different") if role=="a" else ident["uid"] for role,ident in ids.items()})
        with self.assertRaisesRegex(ValueError,"create-response Pod UIDs"):self.case.capture_cni_phase("before")
        self.assertFalse(self.case.phases)
