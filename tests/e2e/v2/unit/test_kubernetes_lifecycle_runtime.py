"""Offline native exporter/lifecycle integration tests. No Kubernetes commands."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import lifecycle as l, profile as p
from unit.test_kubernetes_evidence import RUN, deployment, uid
from unit.test_kubernetes_speaker import provider, attestation
from unit import test_kubernetes_forwarding as ft


def envelope(record):
    body=json.dumps(record,separators=(',',':'))
    return '{"Record":'+body+',"SHA256":"'+hashlib.sha256(body.encode()).hexdigest()+'"}\n'


def fixture(expected, identities, i):
    w=expected['workers'][i]; config=provider(w,expected)['standalone']
    domain={'InstallationUID':expected['installationUID'],'NodeUID':w['nodeUID'],
            'BootID':w['cniDomain']['BootID'],'NetworkNamespace':'NS(4:'+str(123+i)+')'}
    applied=[]
    for role,identity in identities.items():
        e=p.endpoint_for_role(role)
        if e.worker_index!=i:continue
        eid=ev.endpoint_projection(identity,role=role)['endpointID']
        endpoint={'NetworkID':p.NETWORK,'EndpointID':eid,'Incarnation':ev.endpoint_projection(identity,role=role)['sandboxID'],
                  'MACAddress':e.mac,'IPAddresses':[e.ip],'VNI':p.VNI,'RouteDistinguisher':w['vtep']+':1000',
                  'RouteTargets':[p.RT],'LocalVTEP':w['vtep'],'NodeName':w['name'],'Chassis':w['chassis'],
                  'Advertise':True,'MACOnly':False}
        applied.append({'Endpoint':endpoint,'PathUUID':uid('path-'+eid)})
    status=attestation(w,config); status['Error']=''; status['Result'].update(
        DryRun=False,RecoveryState='RUNNING',Applied=applied,Desired=[a['Endpoint'] for a in applied])
    record={'Version':1,'Sequence':1,'Domain':{**domain,'ConfigDigest':'b'*64},'Pending':None,'State':{'Version':2,'Incarnation':'d'*64,'InventoryManaged':True,
        'InventoryReady':'c'*64,'Receipts':[{'Owned':deepcopy(a)} for a in applied]}}
    return status,record,domain,config


class NativeLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fixture=ft.KubernetesForwardingTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.expected=self.fixture.expected;self.identities={phase:ev.validate_cni_phase(raw,expected=self.expected,
            run_identity=RUN,phase=phase) for phase,raw in self.fixture.cni.items()}

    def validate(self, phase='before', i=0, mutate=None):
        ids=self.identities[phase];w=self.expected['workers'][i]
        status,record,domain,config=fixture(self.expected,ids,i)
        if mutate:mutate(status,record,domain,config)
        return l.validate_export_snapshot(status=status,raw_journal=envelope(record),domain=domain,worker=w,
                installation=self.expected['installationUID'],provider=config,identities=ids,worker_index=i)

    def test_exact_membership_and_uuid_transitions(self):
        a,oa=self.validate();w,ow=self.validate('withdrawn');r,orr=self.validate('restored')
        self.assertEqual(len(a),2); self.assertEqual(len(w),1);self.assertEqual(len(r),2)
        self.assertEqual({x['pathUUID'] for x in w},{x['pathUUID'] for x in a}&{x['pathUUID'] for x in r})
        self.assertEqual(ow,[x for x in oa if x in orr]);self.assertEqual(len(self.validate(i=1)[0]),1)

    def test_stale_membership_and_pending_do_not_pass(self):
        mutations=[lambda s,j,d,c:j.update(Pending={'transaction':1}),
                   lambda s,j,d,c:s['Result'].update(Applied=[]),
                   lambda s,j,d,c:s['Result'].update(Desired=[]),
                   lambda s,j,d,c:s['Result'].update(RecoveryState='RECOVERING'),
                   lambda s,j,d,c:s['Result']['Applied'][0]['Endpoint'].update(EndpointID='previous-pod')]
        for mutate in mutations:
            with self.subTest(mutate=mutate),self.assertRaises(l.NotConverged):self.validate(mutate=mutate)

    def test_corrupt_domain_and_foreign_receipt_fail_closed(self):
        mutations=[lambda s,j,d,c:j['Domain'].update(NodeUID=uid('wrong')),
                   lambda s,j,d,c:s['Result']['Applied'][0]['Endpoint'].update(MACAddress='02:00:00:00:00:ff'),
                   lambda s,j,d,c:s['Result']['Applied'][0]['Endpoint'].update(LocalVTEP=p.REMOTE_VTEP),
                   lambda s,j,d,c:s['Result']['Applied'][0].update(PathUUID='invalid'),
                   lambda s,j,d,c:s['SpeakerProcess'].update(BootID=uid('wrong'))]
        for mutate in mutations:
            with self.subTest(mutate=mutate),self.assertRaises(ValueError) as error:self.validate(mutate=mutate)
            self.assertNotIsInstance(error.exception,l.NotConverged)
        _,record,domain,_=fixture(self.expected,self.identities['before'],0)
        with self.assertRaisesRegex(ValueError,'checksum'):
            l.decode_export_journal(envelope(record).replace('"Pending":null','"Pending": {}'),domain)

    def control(self, routes):
        ribs={'speaker-a':[],'speaker-b':[]};frr=[]
        for r in routes:
            speaker=r['speakerID'];ep=r['endpoint']; vtep=p.WORKER_VTEPS['ab'.index(speaker[-1])]
            ribs[speaker].append({'mac':ep['mac'],'ip':ep['ip'],'local':True,'pathUUID':r['pathUUID']})
            frr.append({'mac':ep['mac'],'ip':ep['ip'],'peer':vtep,'nexthops':[{'ip':vtep}]})
        return {'gobgpRibBySpeaker':ribs,'frrRib':frr}

    def test_withdrawn_absence_includes_mac_only_and_both_speakers(self):
        routes=self.validate('withdrawn')[0]+self.validate('withdrawn',1)[0]
        control=self.control(routes)
        self.assertEqual(l.verify_route_bindings(control,routes,withdrawn=True),{'a-endpoint':True})
        for target in ['speaker-a','speaker-b','frr']:
            changed=deepcopy(control);rows=changed['frrRib'] if target=='frr' else changed['gobgpRibBySpeaker'][target]
            rows.append({'mac':p.endpoint_for_role('a').mac,'ip':''})
            with self.subTest(target=target),self.assertRaisesRegex(ValueError,'withdrawn MAC'):
                l.verify_route_bindings(changed,routes,withdrawn=True)

    def test_route_binding_rejects_replaced_uuid_wrong_peer(self):
        routes=self.validate()[0]+self.validate(i=1)[0];control=self.control(routes)
        self.assertEqual(l.verify_route_bindings(control,routes,withdrawn=False),{})
        for mutate in (lambda x:x['gobgpRibBySpeaker']['speaker-a'][0].update(local=False),
                       lambda x:x['gobgpRibBySpeaker']['speaker-a'][0].update(pathUUID=uid('wrong')),
                       lambda x:x['frrRib'][0].update(peer=p.REMOTE_VTEP)):
            changed=deepcopy(control);mutate(changed)
            with self.assertRaises(ValueError):l.verify_route_bindings(changed,routes,withdrawn=False)

    def runtime(self):
        phase='before';ids=self.identities[phase]
        native={w['name']:fixture(self.expected,ids,i) for i,w in enumerate(self.expected['workers'])}
        def read(node,*args,**kwargs):
            s,j,_,_=native[node]
            return SimpleNamespace(returncode=0,stdout=json.dumps(s) if args[-1].endswith('status.json') else envelope(j))
        case=SimpleNamespace(expected=self.expected,run_identity=RUN,guard=Mock(),_check_expected=Mock(),
                             identities={phase:ids},worker=Mock(side_effect=read),_persist=Mock())
        speaker=SimpleNamespace(case=case,providers={n:{'standalone':v[3]} for n,v in native.items()})
        runtime=l.LifecycleRuntime(case=case,workloads=SimpleNamespace(case=case),speaker=speaker,
                    transport=Mock(),export_domains={n:v[2] for n,v in native.items()},timeout=1,interval=.01)
        return runtime,case,native

    def test_runtime_reads_both_workers_and_preserves_original_journal(self):
        runtime,case,native=self.runtime(); routes,owned=runtime.export_state()
        self.assertEqual(len(routes),3);self.assertEqual(len(owned),3);self.assertEqual(case.worker.call_count,4)
        name,data=case._persist.call_args.args
        self.assertEqual(name,'k8s-export-0001-before.json')
        self.assertEqual(set(data['workers']),set(native))
        for n,value in native.items():self.assertEqual(data['workers'][n]['journalRaw'],envelope(value[1]))
        self.assertEqual(runtime.read_ownership_receipts(),owned);self.assertEqual(case.worker.call_count,8)

    def test_guard_failure_precedes_queries_and_no_retry_on_malformed(self):
        runtime,case,native=self.runtime();case.guard.side_effect=ValueError('guard failed')
        with self.assertRaisesRegex(ValueError,'guard failed'):runtime.export_state()
        case.worker.assert_not_called();case.guard.side_effect=None
        case.worker.side_effect=lambda *a,**k:SimpleNamespace(returncode=1,stdout='')
        with self.assertRaisesRegex(ValueError,'export observation failed'):runtime.export_state()
        self.assertEqual(case.worker.call_count,1);case._persist.assert_not_called()

    def test_phase_routes_cannot_silently_change(self):
        runtime,case,native=self.runtime();runtime.export_state()
        name=next(iter(native));s,j,_,_=native[name];changed=uid('other-path')
        s['Result']['Applied'][0]['PathUUID']=changed;j['State']['Receipts'][0]['Owned']['PathUUID']=changed;j['Sequence']+=1
        with self.assertRaisesRegex(ValueError,'identity drift'):runtime.export_state()

    def test_adapter_binds_shared_lifecycle_without_second_scenario(self):
        runtime,case,_=self.runtime()
        for name in ('delete_pod','get_nad','create_pod','await_phase'):setattr(runtime.workloads,name,Mock())
        fake=Mock();fake.read_route_receipts=runtime.read_route_receipts
        with patch.object(l,'build_lifecycle_adapter',return_value=fake) as build, patch.object(l,'replace',return_value='bound') as replace:
            self.assertEqual(runtime.adapter(),'bound')
        self.assertIs(build.call_args.args[0],case)
        self.assertEqual(build.call_args.kwargs['delete_pod'],runtime.workloads.delete_pod)
        self.assertEqual(build.call_args.kwargs['read_control_plane'],runtime.control_plane)
        self.assertEqual(replace.call_args.kwargs['read_unrelated_witnesses'],runtime.witnesses)

    def test_kernel_diagnostics_read_only_and_preserve_raw_results(self):
        runtime,case,_=self.runtime()
        case.worker.side_effect=lambda *a,**k:SimpleNamespace(returncode=0,stdout='[]',stderr='')
        runtime.kernel_diagnostics('pre-del')
        self.assertEqual(case.worker.call_count,14)
        self.assertEqual(case._persist.call_count,14)
        for call in case._persist.call_args_list:
            name,record=call.args
            self.assertTrue(name.startswith('k8s-kernel-pre-del-'))
            self.assertEqual(record['stdout'],'[]')
            self.assertLessEqual(record['startUnixNS'],record['endUnixNS'])
            self.assertIn(record['argv'][0],('bridge','ip','cat'))
        with self.assertRaises(ValueError):runtime.kernel_diagnostics('arbitrary')
        self.assertEqual(case.worker.call_count,14)

    def test_owned_state_failure_keeps_first_assertion_even_after_diagnostics(self):
        runtime,case,_=self.runtime()
        runtime.phase=Mock(return_value='withdrawn')
        runtime.kernel_diagnostics=Mock(side_effect=RuntimeError('diagnostic unavailable'))
        with patch.object(l.p,'build_owned_state_profile'),patch.object(l,'build_owned_state_adapter'),              patch.object(l.core,'execute_common_owned_state_test',side_effect=RuntimeError('missing expected remote FDB entry')):
            with self.assertRaisesRegex(RuntimeError,'missing expected remote FDB entry'):
                runtime.owned_state('withdrawn')
        runtime.kernel_diagnostics.assert_called_once_with('withdrawn-failure')

    def test_lifecycle_diagnostics_bracket_single_del(self):
        runtime,case,_=self.runtime()
        for name in ('delete_pod','get_nad','create_pod','await_phase'):setattr(runtime.workloads,name,Mock())
        events=[]
        runtime.kernel_diagnostics=lambda label:events.append(label)
        case.execute_forwarding_phase=Mock(side_effect=lambda label,**kw:events.append(label) or {'phase':'active'})
        fake=Mock();fake.remove_selected_endpoint.side_effect=lambda revision:events.append(('del',revision))
        with patch.object(l,'build_lifecycle_adapter',return_value=fake),patch.object(l,'replace',side_effect=lambda obj,**kw:kw):
            callbacks=runtime.adapter()
        callbacks['remove_selected_endpoint'](None)
        self.assertEqual(events,['pre-del','lifecycle-before',('del',None),'post-del'])
        case._persist.assert_called_once_with('k8s-survivor-before-del.json', {'phase':'active'})
        case.execute_forwarding_phase.side_effect=RuntimeError('survivor precondition failed')
        events.clear(); fake.remove_selected_endpoint.reset_mock()
        with self.assertRaisesRegex(RuntimeError,'survivor precondition failed'):
            callbacks['remove_selected_endpoint'](None)
        fake.remove_selected_endpoint.assert_not_called()
        self.assertEqual(events,['pre-del'])

    def test_exact_failing_query_is_archived_before_validation(self):
        runtime,case,_=self.runtime()
        case._guarded=lambda callback:callback
        case.runtime=Mock();case.kubectl=Mock()
        case.worker.side_effect=lambda *a,**k:SimpleNamespace(returncode=0,stdout='[]',stderr='')
        adapter=l.build_owned_state_adapter(case,persist=case._persist,diagnostic_label='withdrawn')
        profile=l.p.build_owned_state_profile(case.expected,run_identity=RUN)
        expectation=profile.chassis[1]
        rows=adapter.read_fdb_entries('speaker-b','evpnvx1000')
        with self.assertRaisesRegex(RuntimeError,'missing expected remote FDB entry'):
            l.core._select_exact_fdb(rows,expectation=expectation)
        name,data=case._persist.call_args.args
        self.assertEqual(name,'k8s-owned-query-withdrawn-001.json')
        self.assertEqual(data['speaker'],'speaker-b')
        self.assertEqual(data['stdout'],'[]')
        self.assertEqual(data['argv'],['bridge','-j','fdb','show','dev','evpnvx1000'])
        case.worker.side_effect=lambda *a,**k:SimpleNamespace(returncode=1,stdout='',stderr='not found')
        with self.assertRaisesRegex(ValueError,'kernel query failed'):
            adapter.read_fdb_entries('speaker-b','evpnvx1000')
        self.assertEqual(case._persist.call_args.args[1]['stderr'],'not found')
        self.assertEqual(case.worker.call_count,2)
