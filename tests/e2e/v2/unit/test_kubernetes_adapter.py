"""Offline adapter integration; fixtures are synthetic, never live proof."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import suite_cases, suite_execution
from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import adapter as a, profile as p
from infrastructure.attempt_budget import initialize_campaign, reserve_attempt, AttemptBudgetError
from unit.test_kubernetes_evidence import RUN, deployment, operator_fixture, cni_fixture, uid


class KubernetesAdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.expected = deployment()
        self.write(p.DEPLOYMENT_ARTIFACT, self.expected)
        self.guard = Mock()
        self.command = Mock(side_effect=AssertionError("unexpected runtime command"))
        self.adapter = a.KubernetesCaseAdapter(expected=self.expected, run_identity=RUN,
            evidence_dir=self.directory, guard=self.guard, kubectl=self.command,
            worker=self.command, runtime=self.command)

    def write(self, name, value):
        path = self.directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        path.chmod(0o600)

    def test_role_keyed_manifests_and_exact_rd(self):
        objects = {e.role: p.workload_objects(self.expected, run_identity=RUN, role=e.role) for e in p.ENDPOINTS}
        self.assertEqual(len({pod['metadata']['name'] for _, pod in objects.values()}), 3)
        self.assertEqual(objects['a'][1]['spec']['nodeName'], objects['survivor-a'][1]['spec']['nodeName'])
        self.assertNotEqual(objects['a'][1]['spec']['nodeName'], objects['b'][1]['spec']['nodeName'])
        for role, (nad, pod) in objects.items():
            config = json.loads(nad['spec']['config'])
            self.assertEqual(config['nodeAgentSocket'], '/run/evpn-node-agent/agent.sock')
            self.assertEqual(config['ipAddress'], p.endpoint_for_role(role).cidr)
            self.assertEqual(config['creationIdentity'], True)
            self.assertEqual(pod['spec']['containers'][0]['imagePullPolicy'], 'Never')
        control = p.build_control_plane_profile()
        self.assertEqual(len(control.routes), 5)
        self.assertEqual(len(control.speakers), 2)
        self.assertEqual([r.expected_rd for r in control.routes if r.require_import_correlation],
                         [{'type': 1, 'admin': p.REMOTE_VTEP, 'assigned': p.VNI}]*2)
        self.assertEqual({r.route_id for r in control.routes if 'withdrawn' in r.phases},
                         {'b-endpoint','survivor-a-endpoint','external-endpoint-on-a','external-endpoint-on-b'})
        with self.assertRaises(ValueError):
            p.workload_objects(self.expected, run_identity=RUN, role='foreign')

    def test_guard_and_setup_identity_checked_before_commands(self):
        self.guard.side_effect = RuntimeError('boundary failed')
        with self.assertRaisesRegex(RuntimeError, 'boundary failed'):
            self.adapter.kubectl('get', 'nodes')
        self.command.assert_not_called()
        self.guard.side_effect = None
        self.expected['owner'] = 'foreign'
        self.write(p.DEPLOYMENT_ARTIFACT, self.expected)
        with self.assertRaisesRegex(ValueError, 'identity drift'):
            self.adapter.worker('fixture-worker', 'cat', '/tmp/anything')
        self.command.assert_not_called()

    def test_cni_phases_uid_delete_and_recreation(self):
        fixture = cni_fixture(self.expected)
        nads = {}
        for endpoint in p.ENDPOINTS:
            nad, _ = p.workload_objects(self.expected, run_identity=RUN, role=endpoint.role)
            nad['metadata']['uid'] = uid('nad-'+endpoint.role)
            self.adapter.record_initial_nad(endpoint.role,nad)
            nads[endpoint.role] = nad
        with patch.object(a, 'collect_cni_phase', side_effect=list(fixture['phases'].values())) as collect:
            before = self.adapter.capture_cni_phase('before')
            self.assertEqual(set(before), {'a','b','survivor-a'})
            self.assertEqual(self.adapter.withdrawal_preconditions()['deleteOptions']['preconditions'],
                             {'uid':before['a']['uid']})
            with self.assertRaisesRegex(ValueError, 'out of order'):
                self.adapter.capture_cni_phase('restored')
            self.adapter.capture_cni_phase('withdrawn')
            nad = nads['a']
            wrong = copy.deepcopy(nad); wrong['metadata']['labels']['evpn.e2e/owner'] = 'foreign'
            with self.assertRaisesRegex(ValueError, 'NAD ownership'):
                self.adapter.recreation_objects(wrong)
            other = copy.deepcopy(nad); other['metadata']['uid'] = uid('replacement-nad')
            with self.assertRaisesRegex(ValueError, 'NAD UID changed'):
                self.adapter.recreation_objects(other)
            pod = self.adapter.recreation_objects(nad)
            self.assertEqual(pod['metadata']['name'],p.ENDPOINTS[0].name)
            self.assertNotIn('uid',pod['metadata'])
            restored = self.adapter.capture_cni_phase('restored')
            self.assertNotEqual(restored['a']['uid'],before['a']['uid'])
            self.assertEqual(collect.call_count,3)
        self.assertEqual(self.adapter.cni_case(), fixture)
        result = ev.read_case_artifact(evidence_dir=self.directory, run_identity=RUN, contract_id='TSV2-C202')
        self.assertEqual(result['observations'],fixture)
        with self.assertRaises(FileExistsError): self.adapter.cni_case()

    def test_invalid_phase_preserved_and_does_not_authorize_transition(self):
        fixture = cni_fixture(self.expected)['phases']['before']
        fixture['podList']['items'].pop()
        with patch.object(a,'collect_cni_phase',return_value=fixture):
            with self.assertRaisesRegex(ValueError,'phase membership'):
                self.adapter.capture_cni_phase('before')
        self.assertTrue((self.directory/'k8s-cni-phase-before.json').is_file())
        with self.assertRaisesRegex(ValueError,'before evidence'):
            self.adapter.withdrawal_preconditions()
        with self.assertRaisesRegex(ValueError,'incomplete'):
            self.adapter.cni_case()

    def test_operator_and_cni_cases_use_common_dispatch_and_archived_readers(self):
        op, cni = operator_fixture(self.expected), cni_fixture(self.expected)
        callbacks = SimpleNamespace(kubernetes_operator=self.adapter.operator_case,
                                    kubernetes_cni=lambda: cni, kubernetes_evidence_dir=self.directory)
        handlers = suite_cases.build_executable_case_handlers(profile_id=p.PROFILE_ID,execute=True,
                                callbacks=callbacks,run_identity=RUN)
        with patch.object(a,'collect_operator_reconciliation',return_value=op):
            self.assertEqual(handlers['case-k8s-operator']()['observations'],op)
        with self.assertRaisesRegex(ValueError,'missing or unsafe'):
            handlers['case-k8s-cni']()
        self.write(ev.CNI_ARTIFACT,cni)
        self.assertEqual(handlers['case-k8s-cni']()['observations'],cni)
        readers = suite_execution._build_evidence_reader_case_handlers(profile_id=p.PROFILE_ID,
                           evidence_dir=self.directory,execute=True,run_identity=RUN)
        self.assertEqual(readers['case-k8s-operator']()['observations'],op)
        self.assertEqual(readers['case-k8s-cni']()['observations'],cni)
        callbacks.kubernetes_cni=lambda: {'status':'PASS'}
        with self.assertRaisesRegex(ValueError,'differ from suite'):
            handlers['case-k8s-cni']()

    def test_control_plane_adapter_binds_worker_and_parses_real_shapes(self):
        neighbor = Mock(return_value=json.dumps([{"conf": {"neighbor_address": p.REMOTE_VTEP},
                    "state": {"session_state": 6, "peer_asn": p.ASN},
                    "afi_safis": [{"state": {"family": {"afi": 25, "safi": 70}, "active": True}}]}]))
        raw = {"prefix": [{"nlri": {"type":2,"value":{"mac":p.ENDPOINTS[0].mac,"ip":p.ENDPOINTS[0].ip,
               "rd":{"type":1,"admin":p.WORKER_VTEPS[0],"assigned":1000},"labels":[1000]}},
               "attrs":[{"type":14,"nexthop":p.WORKER_VTEPS[0],"afi":25,"safi":70},
                        {"type":16,"value":[{"value":p.RT},{"tunnel_type":8}]}]}]}
        rib = Mock(return_value=json.dumps(raw))
        frr = Mock(return_value=json.dumps({"paths":[{"routeType":2,"mac":p.REMOTE_MAC,"ip":p.REMOTE_IP,
                         "nexthops":[{"ip":p.REMOTE_VTEP}],"extendedCommunity":{"string":"RT:64512:1000 ET:8"}}]}))
        worker = Mock(return_value=SimpleNamespace(returncode=0,stdout='{"RecoveryState":"RUNNING"}'))
        cp = a.build_control_plane_adapter(expected=self.expected,run_identity=RUN,guard=self.guard,
                    read_neighbor_json=neighbor,read_rib_json=rib,read_frr_json=frr,worker=worker,persist=Mock())
        self.assertTrue(cp.read_bgp_neighbor('speaker-a',p.REMOTE_VTEP)['evpnFamilyReady'])
        self.assertEqual(neighbor.call_args.args[0],self.expected['workers'][0])
        self.assertEqual(cp.read_gobgp_rib('speaker-b','active')[0]['vni'],1000)
        self.assertEqual(rib.call_args.args[0],self.expected['workers'][1])
        self.assertEqual(cp.read_frr_rib('active')[0]['mac'],p.REMOTE_MAC)
        self.assertEqual(cp.read_import_status('speaker-b')['RecoveryState'],'RUNNING')
        self.assertEqual(worker.call_args.args[0],self.expected['workers'][1]['name'])
        with self.assertRaisesRegex(ValueError,'unknown Kubernetes speaker'):
            cp.read_gobgp_rib('foreign','active')
        with self.assertRaisesRegex(ValueError,'unexpected Kubernetes BGP peer'):
            cp.read_bgp_neighbor('speaker-a','198.18.30.99')
        self.guard.side_effect = RuntimeError('D40 blocked')
        with self.assertRaisesRegex(RuntimeError,'D40 blocked'):
            cp.read_frr_rib('active')
        self.assertEqual(frr.call_count,1)

    def test_kubernetes_attempt_scope_cannot_reuse_standalone(self):
        from datetime import datetime, timedelta, timezone
        auth=self.directory/'authorization.json'
        doc={'runID': RUN, 'scope': p.PROFILE_ID, 'oneUseIdentity': 'a'*40,
             'attemptBudget': {'campaignID':'k8s-campaign','maxAttempts':1,'authorizedProfiles':[p.PROFILE_ID],
                'permittedScopes':[p.PROFILE_ID],'expiresAt':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
                'ledgerPath':str(self.directory/'ledger.json'),'ledgerIdentity':'k8s-ledger','minFreeBytes':0}}
        self.write(auth.name,doc)
        with self.assertRaisesRegex(AttemptBudgetError,'scope does not match'):
            initialize_campaign(authorization_path=auth,profile='standalone-type2',workspace_path=self.directory)
        initialize_campaign(authorization_path=auth,profile=p.PROFILE_ID,workspace_path=self.directory)
        receipt=reserve_attempt(authorization_path=auth,profile=p.PROFILE_ID,run_id=RUN,workspace_path=self.directory)
        self.assertEqual(receipt['remainingAttempts'],0)
        with self.assertRaises(AttemptBudgetError):
            reserve_attempt(authorization_path=auth,profile=p.PROFILE_ID,run_id=RUN,workspace_path=self.directory)
