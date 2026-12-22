"""Owned, create-only Kubernetes workload transport for the shared CNI lifecycle.

The caller must supply a KubernetesCaseAdapter backed by D40-checked runtime
commands and an independently captured deployment identity. This module has no
CLI, no cluster creation authority, and never programs forwarding state.
"""
from copy import deepcopy
import json
import time

from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.observations import collect_cni_phase


class WorkloadRuntime:
    def __init__(self, case, *, timeout=180, interval=1):
        p.require(type(timeout) in (float,int) and 0 < timeout <= 300 and
                  type(interval) in (float,int) and 0 < interval <= 5, "invalid CNI convergence budget")
        self.case = case
        self.timeout, self.interval = timeout, interval
        self.created = {}
        self.withdrawn_uid = None
        self.restore_attempted = False
        self.initial_started = False
        self.initial_complete = False

    def _guard(self):
        self.case.guard()
        self.case._check_expected()

    def _query(self, kind, name):
        result = self.case.kubectl("-n", p.NAMESPACE, "get", kind, name,
                  "--ignore-not-found", "-o", "json", timeout=30, check=False)
        p.require(result.returncode == 0 and isinstance(result.stdout,str), "owned workload query failed")
        if not result.stdout.strip():
            return None
        obj = json.loads(result.stdout)
        p.require(isinstance(obj,dict), "invalid workload API object")
        return obj

    def _role(self, name):
        roles = [e.role for e in p.ENDPOINTS if e.name == name]
        p.require(len(roles)==1, "unexpected workload name")
        return roles[0]

    def _objects(self, role):
        return p.workload_objects(self.case.expected,run_identity=self.case.run_identity,role=role)

    def _pod_uid(self, role, obj, *, terminating=False):
        _, wanted = self._objects(role)
        p.require(isinstance(obj,dict) and obj.get("kind") == "Pod", "invalid owned Pod object")
        metadata = obj["metadata"]
        spec = obj["spec"]
        p.require(metadata.get("name") == wanted["metadata"]["name"] and
                  metadata.get("namespace") == p.NAMESPACE and
                  metadata.get("labels",{}).get("evpn.e2e/owner") == self.case.expected["owner"] and
                  (terminating or not metadata.get("deletionTimestamp")) and
                  not metadata.get("ownerReferences") and
                  metadata.get("annotations",{}).get("k8s.v1.cni.cncf.io/networks") ==
                      wanted["metadata"]["annotations"]["k8s.v1.cni.cncf.io/networks"] and
                  spec.get("nodeName") == wanted["spec"]["nodeName"], "Pod ownership or placement differs")
        containers = spec.get("containers",[])
        expected_container = wanted["spec"]["containers"][0]
        p.require(len(containers)==1 and all(containers[0].get(k)==v for k,v in expected_container.items()),
                  "workload container configuration differs")
        return p.canonical_uuid(metadata.get("uid"), "workload Pod")

    def _create(self, obj, label):
        self._guard()
        name = obj["metadata"]["name"]
        kind = {"Pod":"pod", "NetworkAttachmentDefinition":"network-attachment-definition"}[obj["kind"]]
        p.require(self._query(kind,name) is None, "refusing pre-existing " + kind + " " + name)
        self.case._persist(label+"-request.json",obj)
        # kubectl create, never apply/replace. A concurrent create must fail at
        # the apiserver even if the earlier absence query succeeded.
        result = self.case.kubectl("create", "-f", str(self.case.directory/(label+"-request.json")),
                                  "-o", "json", timeout=45, check=False)
        p.require(result.returncode==0, "create-only workload request failed: " + label)
        value = json.loads(result.stdout)
        self.case._persist(label+"-response.json", value)
        return value

    def create_initial(self):
        """Create all three fixed roles, bind exact NAD/Pod UIDs, await durable ADD."""
        self._guard()
        p.require(not self.initial_started and not self.case.phases and not self.case.nad_uids,
                  "initial workload creation is one-shot")
        self.initial_started = True
        # Fail before any mutation if an unexpected workload/NAD exists.
        for endpoint in p.ENDPOINTS:
            for kind in ("pod", "network-attachment-definition"):
                p.require(self._query(kind,endpoint.name) is None, "initial workload object already exists")
        for endpoint in p.ENDPOINTS:
            role = endpoint.role
            nad,pod = self._objects(role)
            observed = self._create(nad,"nad-create-"+role)
            uid = self.case._nad_identity(role,observed)
            actual = self._query("network-attachment-definition",endpoint.name)
            p.require(self.case._nad_identity(role,actual)==uid, "created NAD identity changed")
            self.case.record_initial_nad(role,actual)
            response = self._create(pod,"pod-create-"+role)
            self.created[role] = self._pod_uid(role,response)
        self.case.bind_initial_pod_uids(self.created)
        self.await_phase("before")
        result = self.case.capture_cni_phase("before")
        self.initial_complete = True
        return result

    def get_nad(self, name):
        self._guard()
        role = self._role(name)
        observed = self._query("network-attachment-definition", name)
        p.require(observed is not None and self.case._nad_identity(role,observed)==self.case.nad_uids.get(role),
                  "original NAD identity changed or missing")
        return observed

    def delete_pod(self, namespace, name, options):
        """Issue an atomic UID-preconditioned Kubernetes API DELETE.

        kubectl v1.32 raw DELETE forwards the single local -f file as the HTTP
        body. Never use normal name-only delete or force/grace-period overrides.
        """
        self._guard()
        p.require(self.initial_complete and self.withdrawn_uid is None and not self.restore_attempted,
                  "withdrawal is not authorized by completed initial phase")
        request = self.case.withdrawal_preconditions()
        p.require(request == {"namespace":namespace,"name":name,"deleteOptions":options} and
                  namespace == p.NAMESPACE and self._role(name)=="a", "unexpected withdrawal request")
        uid = options["preconditions"]["uid"]
        p.require(uid == self.created["a"] and self._pod_uid("a",self._query("pod",name))==uid,
                  "selected Pod UID changed before DELETE")
        for role in self.created:
            self.get_nad(p.endpoint_for_role(role).name)
        self.case._persist("pod-delete-a-request.json",options)
        # Once DELETE is submitted, do not retry an uncertain result. Cleanup
        # has to resolve the actual state using the original ownership receipt.
        self.withdrawn_uid = uid
        result = self.case.kubectl("delete", "--raw", f"/api/v1/namespaces/{namespace}/pods/{name}",
                                  "-f", str(self.case.directory/"pod-delete-a-request.json"),
                                  timeout=45,check=False)
        p.require(result.returncode==0, "UID-preconditioned DELETE failed; do not retry")
        response = json.loads(result.stdout)
        self.case._persist("pod-delete-a-response.json",response)
        if response.get("kind")=="Pod":
            p.require(self._pod_uid("a",response,terminating=True)==uid, "DELETE returned a different Pod UID")
        else:
            details=response.get("details") or {}
            p.require(response.get("kind")=="Status" and response.get("status")=="Success" and
                      details.get("uid",uid)==uid and details.get("name",name)==name,
                      "unexpected UID-preconditioned DELETE response")
        return response

    def create_pod(self, pod):
        self._guard()
        p.require(self.withdrawn_uid is not None and not self.restore_attempted and
                  tuple(self.case.phases)==("before","withdrawn"), "restoration requires validated durable DEL")
        name=p.endpoint_for_role("a").name
        expected=self.case.recreation_objects(self.get_nad(name))
        p.require(pod==expected, "restoration Pod specification differs")
        self.restore_attempted=True
        response=self._create(expected,"pod-restore-a")
        uid=self._pod_uid("a",response)
        p.require(uid != self.withdrawn_uid and uid not in self.created.values(), "restored Pod reused UID")
        self.case.bind_restored_pod_uid(uid)
        self.created["a"]=uid
        return response

    def await_phase(self, phase):
        """Bounded read-only convergence, validated by the authoritative CNI reader.

        Only semantic not-yet-converged observations are retried. Command,
        ownership, identity and transport failures fail closed. No traffic or
        kernel-state repair is performed to manufacture convergence.
        """
        self._guard()
        sequence=("before","withdrawn","restored")
        p.require(len(self.case.phases)<3 and phase==sequence[len(self.case.phases)] and
                  (phase!="withdrawn" or self.withdrawn_uid is not None) and
                  (phase!="restored" or self.restore_attempted), "invalid CNI convergence phase")
        deadline=time.monotonic()+self.timeout
        last="no observations"
        while time.monotonic()<deadline:
            self._guard()
            ready=True
            for role,uid in self.created.items():
                endpoint=p.endpoint_for_role(role)
                self.get_nad(endpoint.name)
                obj=self._query("pod",endpoint.name)
                if phase=="withdrawn" and role=="a":
                    if obj is not None:
                        p.require(self._pod_uid(role,obj,terminating=True)==uid, "foreign replacement during withdrawal")
                        ready=False
                else:
                    p.require(obj is not None and self._pod_uid(role,obj)==uid, "owned active Pod identity changed")
                    ready &= any(c.get("type")=="Ready" and c.get("status")=="True" for c in obj.get("status",{}).get("conditions",[]))
            if ready:
                payload=collect_cni_phase(expected=self.case.expected,run_identity=self.case.run_identity,
                            kubectl=self.case.kubectl,worker=self.case.worker,runtime=self.case.runtime)
                try:
                    identities=ev.validate_cni_phase(payload,expected=self.case.expected,run_identity=self.case.run_identity,phase=phase)
                    self.case.check_bound_pod_uids(phase,identities)
                    if phase=="withdrawn":
                        ev.validate_cni_withdrawal(self.case.phases["before"],payload,
                            expected=self.case.expected,run_identity=self.case.run_identity)
                    if phase=="restored":
                        ev.validate_cni_lifecycle({"schema":ev.CNI_SCHEMA,"profileID":p.PROFILE_ID,
                            "runIdentity":self.case.run_identity,"phases":{**self.case.phases,"restored":payload}},
                            expected=self.case.expected,run_identity=self.case.run_identity)
                except (ValueError, KeyError, TypeError) as error:
                    last=str(error)
                else:
                    return deepcopy(identities)
            else:
                last="Pod readiness/deletion not yet converged"
            time.sleep(min(self.interval,max(0,deadline-time.monotonic())))
        raise TimeoutError(f"CNI {phase} convergence failed: {last}")
