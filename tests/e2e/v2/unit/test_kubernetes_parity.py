"""Synthetic parity regression. No cluster or real runtime is mutated."""
import copy
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from core import suite_cases as core, suite_execution
from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import adapter as a, profile as p
from infrastructure.kubernetes_inputs import PROVIDER
from unit import test_kubernetes_forwarding as ft, test_suite_execution as st
from unit.test_kubernetes_evidence import RUN, uid, envelope


class KubernetesParityTests(TestCase):
    def setUp(self):
        self.fixture = ft.KubernetesForwardingTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.directory = self.fixture.directory
        (self.directory / p.DEPLOYMENT_ARTIFACT).chmod(0o600)
        self.expected = self.fixture.expected
        self.phases = self.fixture.cni
        self.cni = {"schema": ev.CNI_SCHEMA, "profileID": p.PROFILE_ID,
                    "runIdentity": RUN, "phases": self.phases}
        self.transition = ev.lifecycle_transition(self.cni, expected=self.expected, run_identity=RUN)

    def receipts(self, phase):
        return [{"pathUUID": uid("path-"+i["endpointID"]), "endpoint": {"id": i["endpointID"],
                 "mac": i["macAddress"], "ip": i["ipAddress"]},
                 "speakerID": "speaker-"+"ab"[p.endpoint_for_role(role).worker_index],
                 "chassisID": "speaker-"+"ab"[p.endpoint_for_role(role).worker_index]}
                for role, i in self.transition[phase].items()]

    def control(self, phase):
        checks = {}
        for route in p.build_control_plane_profile().routes:
            if phase not in route.phases:
                continue
            item = {"speaker": route.speaker_id, "chassis": route.chassis_id,
                    "gobgp": {"mac": route.expected_mac, "ip": route.expected_ip}}
            if route.require_import_correlation:
                item["importReceipt"] = {"test-fixture": route.route_id}
            checks[route.route_id] = item
        return {"routeChecks": checks,
                "routeAbsenceChecks": {"a-endpoint": True} if phase == "withdrawn" else {}}

    def lifecycle(self):
        # Original raw phases are persisted by the actual case adapter; the
        # synthetic capture fixture has created copies for replay, so remove
        # those copies before calling the create-only collector.
        for phase in self.phases:
            (self.directory/f"k8s-cni-phase-{phase}.json").unlink()
        guard = Mock()
        forbidden = Mock(side_effect=AssertionError("unexpected live command"))
        case = a.KubernetesCaseAdapter(expected=self.expected, run_identity=RUN,
            evidence_dir=self.directory.resolve(), guard=guard, kubectl=forbidden,
            worker=forbidden, runtime=forbidden)
        nads = {}
        for e in p.ENDPOINTS:
            nad, _ = p.workload_objects(self.expected, run_identity=RUN, role=e.role)
            nad["metadata"]["uid"] = uid("nad-"+e.role)
            nads[e.role] = nad
        for role, nad in nads.items():
            case.record_initial_nad(role, nad)
        def current():
            return next(reversed(case.identities))
        deleted, created = Mock(), Mock()
        def forwarding(phase):
            label = "lifecycle-withdrawn" if phase == "withdrawn" else "lifecycle-active"
            return core.phase_forwarding_observations(self.fixture.observe(label)[0])
        primitive = a.build_lifecycle_adapter(case, delete_pod=deleted,
            get_nad=lambda name: nads["a"], create_pod=created, await_phase=Mock(),
            read_route_receipts=lambda: self.receipts(current()),
            read_ownership_receipts=lambda: [{"pathUUID": r["pathUUID"]} for r in self.receipts(current())],
            read_control_plane=self.control, read_owned_state=lambda phase: {"phase":phase},
            read_forwarding=forwarding, persist=case._persist)
        with patch.object(a,"collect_cni_phase",side_effect=[self.phases[x] for x in ("before","withdrawn","restored")]):
            case.capture_cni_phase("before")
            callbacks=Mock(lifecycle_profile=p.build_lifecycle_profile(), lifecycle_adapter=primitive,
                           kubernetes_evidence_dir=self.directory)
            result=core.build_executable_case_handlers(profile_id=p.PROFILE_ID,execute=True,
                        callbacks=callbacks,run_identity=RUN)["case-lifecycle"]()
        self.assertEqual(deleted.call_args.args[2]["preconditions"]["uid"],self.transition["before"]["a"]["podUID"])
        self.assertEqual(created.call_count,1)
        return result, case

    def test_common_lifecycle_dispatch_and_replay(self):
        result, case = self.lifecycle()
        payload=result["observations"]
        self.assertNotIn("policyRevision",payload)
        self.assertNotIn("attachmentGeneration",payload)
        self.assertEqual(payload["cniTransition"],self.transition)
        self.assertEqual(case.cni_case(), self.cni)
        readers=suite_execution._build_evidence_reader_case_handlers(profile_id=p.PROFILE_ID,
                              evidence_dir=self.directory,execute=True,run_identity=RUN)
        self.assertEqual(readers["case-lifecycle"](),result)
        self.assertIn("lifecycle-active-worker-a-vxlan.pcap",result["evidence"])
        for change in (lambda x: x.update(policyRevision={}),
                       lambda x: x["routeReceiptsByPhase"]["restored"][1].update(pathUUID=uid("replaced")),
                       lambda x: x["unrelatedWitnesses"]["after"].update(survivorCNI={"fake": True}),
                       lambda x: x["selectedEndpoint"]["identityAfter"].update(podUID=uid("stale"))):
            bad=copy.deepcopy(payload); change(bad)
            with self.assertRaises((ValueError,RuntimeError)):
                core.validate_lifecycle_observations(bad,profile_id=p.PROFILE_ID,evidence_dir=self.directory,run_identity=RUN)

    def test_withdrawal_requires_durable_del_before_add(self):
        worker=self.expected["workers"][0]["name"]
        bad=copy.deepcopy(self.phases["withdrawn"])
        record=json.loads(bad["journals"][worker])["Record"]
        record["State"]["Endpoints"]={k:v for k,v in record["State"]["Endpoints"].items() if v["State"]!="deleted"}
        bad["journals"][worker]=envelope(record)
        # A complete active-only phase is insufficient to authorize recreate.
        ev.validate_cni_phase(bad,expected=self.expected,run_identity=RUN,phase="withdrawn")
        with self.assertRaises(ValueError):
            ev.validate_cni_withdrawal(self.phases["before"],bad,expected=self.expected,run_identity=RUN)

    def recovery(self):
        payload=st._valid_recovery_payload()
        profile=p.build_recovery_profile()
        payload.update(profileID=p.PROFILE_ID,selectedChassis=profile.selected_chassis_key)
        worker=self.expected["workers"][0]
        for phase in ("Before","After"):
            payload["process"+phase]["executable"]=profile.expected_process_binary
            payload["runtimeAttestation"+phase].update(runtimeLocalChassis=worker["chassis"],
                runtimeNetworkID=p.NETWORK,runtimeNodeUID=worker["nodeUID"],
                runtimeInstallationUID=self.expected["installationUID"],binaryPath=profile.expected_process_binary)
            payload["speaker"+phase]["peer"]=p.REMOTE_VTEP
            payload["unrelatedWitnesses"][phase.lower()]={"survivorCNI":self.transition["restored"]["survivor-a"],
                                                           "siblingCNI":self.transition["restored"]["b"]}
        payload["mandatoryUnrelatedWitnessIDs"]=list(profile.unrelated_witness_ids)
        for phase in ("Before","After"):
            status=payload["processAfter"]["exportStatus"+phase]
            for i,role in enumerate(("a","survivor-a")):
                ep=p.endpoint_for_role(role); identity=self.transition["restored"][role]
                applied=status["Result"]["Applied"][i]
                applied["Endpoint"].update(EndpointID=identity["endpointID"],MACAddress=ep.mac,
                    IPAddresses=[ep.cidr],LocalVTEP=worker["vtep"],RouteDistinguisher=f'{worker["vtep"]}:{p.VNI}',
                    Chassis=worker["chassis"],NetworkID=p.NETWORK)
            status["Result"]["Desired"]=[copy.deepcopy(item["Endpoint"]) for item in status["Result"]["Applied"]]
            speaker=status["SpeakerProcess"]
            speaker.update(BootID=worker["cniDomain"]["BootID"],Executable=PROVIDER.binary,ExecutableSHA256=PROVIDER.binary_sha256)
            speaker["standalone"].update(installationUID=self.expected["installationUID"],nodeUID=worker["nodeUID"],
                routerID=worker["vtep"],executablePath=PROVIDER.binary,executableSHA256=PROVIDER.binary_sha256)
        for phase in ("Before", "After"):
            raw=json.dumps(payload["import"+phase]).replace("10.200.1.101",p.REMOTE_IP).replace("02:00:00:fb:00:65",p.REMOTE_MAC).replace("198.18.10.4",p.REMOTE_VTEP).replace("198.18.10.2",p.WORKER_VTEPS[0]).replace("multi-vtep-ext",p.NETWORK).replace("ls-multi-vtep",p.NETWORK)
            payload["import"+phase]=json.loads(raw)
        self.fixture.write("k8s-cni-phase-recovery.json",self.phases["restored"])
        payload["forwardingEvidence"]=core.phase_forwarding_observations(self.fixture.observe("recovery-active")[0])
        payload["restoredForwarding"]=payload["forwardingEvidence"]["paths"]
        payload["controlPlaneAfter"]=self.control("active")
        return payload

    def test_common_recovery_uses_restored_cni_and_pinned_speaker(self):
        payload=self.recovery()
        def validate(value):
            return core.validate_recovery_observations(value,profile_id=p.PROFILE_ID,run_identity=RUN,evidence_dir=self.directory)
        validate(payload)
        for change in (
                lambda x: x["processAfter"]["exportStatusAfter"]["Result"]["Applied"][0]["Endpoint"].update(EndpointID=self.transition["before"]["a"]["endpointID"]),
                lambda x: x["processAfter"]["exportStatusAfter"]["SpeakerProcess"].update(ExecutableSHA256="0"*64),
                lambda x: x["runtimeAttestationAfter"].update(runtimeNodeUID=uid("wrong-node")),
                lambda x: x["runtimeAttestationAfter"]["peerPIDFDProbe"].update(descriptor="unknown"),
                lambda x: x["unrelatedWitnesses"]["after"].update(survivorCNI={"fake": True})):
            bad=copy.deepcopy(payload); change(bad)
            with self.assertRaises((RuntimeError,ValueError)):
                validate(bad)
        self.fixture.write("restart.json",payload)
        readers=suite_execution._build_evidence_reader_case_handlers(profile_id=p.PROFILE_ID,
                   evidence_dir=self.directory,execute=True,run_identity=RUN)
        self.assertEqual(readers["case-recovery"]()["observations"],payload)
        self.assertIn("recovery-active-worker-a-vxlan.pcap",readers["case-recovery"]()["evidence"])
        self.assertIn("k8s-cni-phase-recovery.json",readers["case-recovery"]()["evidence"])
        self.fixture.write("k8s-cni-phase-recovery.json",self.phases["before"])
        with self.assertRaises((ValueError,RuntimeError)):
            validate(payload)

    def test_owned_state_adapter_reads_worker_mounts_and_ovn_not_standalone(self):
        from types import SimpleNamespace
        worker = self.expected["workers"][0]
        domain = {"InstallationUID": self.expected["installationUID"], "NodeUID": worker["nodeUID"]}
        configs = {
            "/run/evpn-node-agent/export.json": {"Enabled":True,"LocalChassis":worker["chassis"],"Recovery":{"Domain":domain}},
            "/run/evpn-node-agent/import.json": {"Enabled":True,"Netlink":{"Recovery":{"Domain":domain},"StateDirectory":"/var/lib/evpn-node-agent/import"}},
            "/var/lib/evpn-worker/import/receipts-v1/journal.json": {"Record":{}},
        }
        calls=[]
        def host(node,*args,**kwargs):
            calls.append((node,args))
            self.assertEqual(node,worker["name"])
            if args[0]=="cat":
                if args[1]=="/var/lib/evpn-worker/import/remote-netlink-owner":
                    return SimpleNamespace(stdout="controller\nboot/ns\n")
                return SimpleNamespace(stdout=json.dumps(configs[args[1]]))
            return SimpleNamespace(stdout="[]")
        ovs=Mock(return_value=SimpleNamespace(stdout='"'+worker["chassis"]+'"\n'))
        sb=Mock(return_value=SimpleNamespace(stdout=worker["chassisUUID"]+'\n'))
        guard=Mock()
        case=a.KubernetesCaseAdapter(expected=self.expected,run_identity=RUN,evidence_dir=self.directory.resolve(),
                                    guard=guard,kubectl=sb,worker=host,runtime=ovs)
        owned=a.build_owned_state_adapter(case,persist=Mock())
        prof=p.build_owned_state_profile(self.expected,run_identity=RUN)
        self.assertEqual(len(prof.chassis),2)
        self.assertEqual(owned.read_chassis_identity("speaker-a"),worker["chassis"])
        self.assertEqual(owned.read_ovn_sb_chassis_uuid("speaker-a"),worker["chassisUUID"])
        self.assertEqual(owned.read_runtime_identity("speaker-a"),{"localChassis":worker["chassis"],"installationUID":domain["InstallationUID"],"nodeUID":domain["NodeUID"]})
        self.assertEqual(owned.read_ownership_journal("speaker-a"),{"Record":{}})
        self.assertEqual(owned.read_ownership_marker("speaker-a"),{"controller":"controller","target":"boot/ns"})
        self.assertEqual(owned.read_link_state("speaker-a","evpnvx1000"),[])
        self.assertIn((worker["name"],("ip","-j","-d","link","show","dev","evpnvx1000")),calls)
        self.assertTrue(all("runtime.json" not in str(c) for c in calls))
        configs["/run/evpn-node-agent/export.json"]["LocalChassis"]="foreign"
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            owned.read_runtime_identity("speaker-a")
        guard.side_effect=RuntimeError("blocked")
        with self.assertRaisesRegex(RuntimeError,"blocked"):
            owned.read_fdb_entries("speaker-a","evpnvx1000")
