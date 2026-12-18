"""Offline boundary regressions; no Docker, Kind, or Kubernetes commands run."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from infrastructure import attempt_budget as budget
from profiles.kubernetes_multi_vtep import cleanup, runtime, profile as p


def reply(value):
    return SimpleNamespace(returncode=0, stdout=value if isinstance(value,str) else json.dumps(value), stderr='')


def write(path, value):
    path.write_text(json.dumps(value)); path.chmod(0o600)


class ReservedAttemptTests(unittest.TestCase):
    def test_consumed_ledger_read_only_and_negative(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); auth=root/'auth.json'; ledger=root/'ledger.json'; run='kubernetes-multi-vtep-run-1'
            expires='2099-01-01T00:00:00Z'
            document={'runID':run,'scope':p.PROFILE_ID,'oneUseIdentity':'a'*40,
                'attemptBudget':{'campaignID':'campaign-c','maxAttempts':1,'authorizedProfiles':[p.PROFILE_ID],
                'permittedScopes':[p.PROFILE_ID],'expiresAt':expires,'ledgerPath':str(ledger),
                'ledgerIdentity':'ledger-c','minFreeBytes':0}}
            write(auth,document)
            budget.initialize_campaign(authorization_path=auth,profile=p.PROFILE_ID,workspace_path=root)
            budget.reserve_attempt(authorization_path=auth,run_id=run,profile=p.PROFILE_ID,workspace_path=root)
            consumed=auth.with_name(auth.name+'.consumed'); auth.rename(consumed)
            args=dict(authorization_path=consumed,run_id=run,profile=p.PROFILE_ID,workspace_path=root)
            original=ledger.read_bytes(); self.assertEqual(budget.verify_reserved_attempt(**args)['runID'],run)
            self.assertEqual(ledger.read_bytes(),original)
            with self.assertRaises(budget.AttemptBudgetError):budget.verify_reserved_attempt(**{**args,'run_id':'kubernetes-multi-vtep-run-2'})
            write(auth,document)
            with self.assertRaisesRegex(budget.AttemptBudgetError,'ambiguous'):budget.verify_reserved_attempt(**args)
            auth.unlink(); ledger.chmod(0o664)
            with self.assertRaisesRegex(budget.AttemptBudgetError,'unsafe attempt budget ledger'):budget.verify_reserved_attempt(**args)
            ledger.chmod(0o600); document['oneUseIdentity']='b'*40;write(consumed,document)
            with self.assertRaisesRegex(budget.AttemptBudgetError,'missing matching'):budget.verify_reserved_attempt(**args)
            self.assertEqual(ledger.read_bytes(),original)


class OwnedRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.cluster='cni-test'; self.workers=['cni-test-worker','cni-test-worker2']; self.frr='cni-test-frr'
        self.names=['cni-test-control-plane',*self.workers,self.frr]
        self.resources={'containers':{name:str(i+1)*64 for i,name in enumerate(self.names)},'network':'a'*64}
        self.state={'phase':'ready','cluster':self.cluster,'name':'lab-test','owner':'owner-test','profile':'cni-inventory-frr',
                    'kind_nodes':self.names[:3],'resources':deepcopy(self.resources)}
        self.pods={n:{'pod':n+'-ovn','uid':str(i),'containers':[{'name':'ovn','containerID':'containerd://'+str(i),'ready':True}]} for i,n in enumerate(self.workers)}
        write(self.root/'runtime-pod-identities.json',self.pods);write(self.root/'kubeconfig',{'test':'fixture'})
        self.guard=Mock();self.kind_guard=Mock();self.lab=Mock()
        self.lab.load.side_effect=lambda *a:deepcopy(self.state)
        self.lab.verify_owned.side_effect=lambda *a:deepcopy(self.resources)
        self.runner=SimpleNamespace(directory=self.root,cluster=self.cluster,workers=self.workers,frr=self.frr,
            owner='owner-test',context='kind-'+self.cluster,kubeconfig=self.root/'kubeconfig',
            k=Mock(),docker=Mock(),worker=Mock(),runtime=Mock())
        self.transport=runtime.OwnedKindRuntime(self.runner,guard=self.guard,lab=self.lab,kind_guard=self.kind_guard)

    def test_exact_container_and_no_override(self):
        self.transport.worker(self.workers[0],'ip','link');self.assertEqual(self.runner.docker.call_args.args[:2],('exec','2'*64))
        with self.assertRaisesRegex(ValueError,'unknown worker'):self.transport.worker('foreign','ip')
        with self.assertRaisesRegex(ValueError,'external FRR'):self.transport.external('1'*64,'ip')
        with self.assertRaisesRegex(ValueError,'target override'):self.transport.kubectl('--context=foreign','get','pods')
        self.runner.k.assert_not_called();self.kind_guard.assert_called()

    def test_drift_before_commands(self):
        self.resources['containers'][self.workers[0]]='b'*64
        with self.assertRaisesRegex(ValueError,'ownership drift'):self.transport.worker(self.workers[0],'ip')
        self.runner.docker.assert_not_called()

    def test_kubeconfig_drift_before_commands(self):
        write(self.root/'kubeconfig',{'test':'changed'})
        with self.assertRaisesRegex(ValueError,'kubeconfig identity'):self.transport.kubectl('get','pods')
        self.runner.k.assert_not_called()

    def test_secondary_runtime_uid_and_container_drift(self):
        n=self.workers[0]; expected=self.pods[n]
        pod={'metadata':{'uid':expected['uid'],'name':expected['pod'],'namespace':'cni-test','labels':{'evpn.e2e/owner':'owner-test'}},
             'spec':{'nodeName':n},'status':{'containerStatuses':deepcopy(expected['containers'])}}
        self.runner.k.side_effect=[reply(pod),reply('ok'),reply(pod)]
        self.assertEqual(self.transport.runtime(n,'ovn','true').stdout,'ok')
        pod['status']['containerStatuses'][0]['containerID']='foreign';self.runner.k.side_effect=None;self.runner.k.return_value=reply(pod)
        with self.assertRaisesRegex(ValueError,'container identity drift'):self.transport.runtime(n,'ovn','true')
        pod['metadata']['uid']='foreign';self.runner.k.return_value=reply(pod)
        with self.assertRaisesRegex(ValueError,'Pod ownership drift'):self.transport.runtime(n,'ovn','true')

    def test_granular_context_restores_and_scopes_copy(self):
        original=self.runner.docker
        with self.assertRaisesRegex(ValueError,'unowned setup copy'):
            with self.transport.guarded_setup():
                self.runner.docker('cp','file',self.workers[0]+':/tmp/file')
                self.assertEqual(original.call_args.args,('cp','file','2'*64+':/tmp/file'))
                self.runner.docker('cp','file','foreign:/tmp/file')
        self.assertIs(self.runner.docker,original)

    def test_kind_guard_blocks_commands(self):
        self.kind_guard.side_effect=ValueError('bridge changed')
        with self.assertRaisesRegex(ValueError,'bridge changed'):self.transport.worker(self.workers[0],'true')
        self.runner.docker.assert_not_called()


    def test_external_fixture_ageing_exact_owned_bridge_and_readback(self):
        bridge={'ifname':'br1000','ifindex':3,'address':'02:00:00:00:00:01',
                'linkinfo':{'info_kind':'bridge','info_data':{'ageing_time':30000}}}
        port={'ifname':'frr-host0','ifindex':5,'master':'br1000','learning':True}
        after=deepcopy(bridge);after['linkinfo']['info_data']['ageing_time']=720000
        self.runner.record=Mock()
        self.runner.docker.side_effect=[reply([bridge]),reply([port]),reply(''),reply([after]),reply([port])]
        runtime.configure_external_fixture_ageing(self.transport,run_identity='run')
        self.assertEqual(self.runner.docker.call_args_list[2].args,
            ('exec','4'*64,'ip','link','set','dev','br1000','type','bridge','ageing_time','720000'))
        self.assertEqual(self.runner.record.call_args.args[1]['observation']['ageingCentiseconds'],720000)
        self.assertEqual(self.runner.docker.call_count,5)

    def test_external_fixture_ageing_rejects_learning_or_timer_drift(self):
        bridge={'ifname':'br1000','ifindex':3,'address':'02:00:00:00:00:01',
                'linkinfo':{'info_kind':'bridge','info_data':{'ageing_time':30000}}}
        port={'ifname':'frr-host0','ifindex':5,'master':'br1000','learning':True}
        self.runner.record=Mock()
        self.runner.docker.side_effect=[reply([bridge]),reply([{**port,'learning':False}])]
        with self.assertRaisesRegex(ValueError,'dynamic learning'):
            runtime.configure_external_fixture_ageing(self.transport,run_identity='run')
        self.assertEqual(self.runner.docker.call_count,2)
        self.runner.docker.reset_mock()
        self.runner.docker.side_effect=[reply([bridge]),reply([port]),reply(''),reply([bridge]),reply([port])]
        with self.assertRaisesRegex(ValueError,'readback'):
            runtime.configure_external_fixture_ageing(self.transport,run_identity='run')
        self.assertEqual(self.runner.docker.call_count,5)


class CleanupTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.networks=[f'{i*64} {n}' for i,n in zip('abc',('bridge','host','none'))]
        self.before={'containers':[],'networks':self.networks,'volumes':[],'kindClusters':[]}
        self.current=deepcopy(self.before);self.bridge_id='d'*64
        self.guard=Mock(); self.lab=Mock(STATE_ROOT=self.root)
        self.runner=SimpleNamespace(directory=self.root,cluster='cni',workers=['cni-worker','cni-worker2'],created_image=False,host_dataplane_before=None)
        self.members={n:str(i)*64 for i,n in enumerate(['cni-control-plane',*self.runner.workers],1)}
        self.lab.verify_owned.return_value={'containers':self.members}
        self.lab.load.return_value={'phase':'ready','cluster':'cni','profile':'cni-inventory-frr','kind_nodes':list(self.members),
                                    'name':'lab','owner':'owner','resources':deepcopy(self.lab.verify_owned.return_value)}
        write(self.root/'lab.clab.yaml', {'name':'lab'})
        write(self.root/'kubeconfig', {'kind':'Config'})
        self.records={};self.command=Mock(side_effect=self.execute)
        self.session=cleanup.LabCleanup(guard=self.guard,command=self.command,lab=self.lab,runner=self.runner,
                                        persist=lambda n,v:self.records.update({n:deepcopy(v)}))
        self.bridge={'Name':'kind','Driver':'bridge','Scope':'local','Id':self.bridge_id,
                     'Created':datetime.now(timezone.utc).isoformat(),'Containers':{v:{} for v in self.members.values()}}

    def execute(self,*args,**kwargs):
        if args[:2]==('docker','ps'):return reply('\n'.join(self.current['containers']))
        if args[:3]==('docker','network','ls'):return reply('\n'.join(self.current['networks']))
        if args[:3]==('docker','volume','ls'):return reply('\n'.join(self.current['volumes']))
        if args[:3]==('kind','get','clusters'):return reply('\n'.join(self.current['kindClusters']))
        if args[:3]==('docker','network','inspect'):return reply([self.bridge])
        if args[:3]==('docker','network','rm'):
            self.assertEqual(args[3],self.bridge_id);self.current=deepcopy(self.before);return reply('removed')
        self.fail(f'unexpected command {args}')

    def record(self):
        self.session.record_kind();self.bridge['Containers']={};self.current['networks'].append(self.bridge_id+' kind')

    def test_exact_empty_bridge_removed(self):
        self.record();self.assertEqual(self.session.cleanup()['status'],'PASS_DOCKER_KIND_INVENTORY')
        self.assertEqual(self.records['k8s-inventory-after.json'],self.before)

    def test_foreign_inventory_preserved(self):
        self.record();self.current['volumes']=['foreign']
        with self.assertRaisesRegex(ValueError,'unexpected post-teardown'):self.session.cleanup()
        self.assertEqual(self.records['k8s-cleanup-observation.json']['status'],'INCOMPLETE')
        self.assertFalse(any(c.args[:3]==('docker','network','rm') for c in self.command.call_args_list))

    def test_changed_bridge_preserved(self):
        self.record();self.bridge['Id']='e'*64
        with self.assertRaises(ValueError):self.session.cleanup()
        self.assertFalse(any(c.args[:3]==('docker','network','rm') for c in self.command.call_args_list))

    def test_extra_member_rejected_at_record(self):
        self.bridge['Containers']['f'*64]={}
        with self.assertRaisesRegex(ValueError,'membership differs'):self.session.record_kind()

    def test_cleanup_uses_separate_guard(self):
        self.record()
        self.guard.side_effect=ValueError('execution window expired')
        self.session.cleanup_guard=Mock()
        self.assertEqual(self.session.cleanup()['status'],'PASS_DOCKER_KIND_INVENTORY')
        self.session.cleanup_guard.assert_called()

    def test_topology_change_blocks_destroy(self):
        self.session.record_kind()
        write(self.root/'lab.json', {})
        write(self.root/'lab.clab.yaml', {'name':'changed'})
        with self.assertRaisesRegex(ValueError,'topology or kubeconfig changed'):
            self.session.cleanup()
        self.lab.down.assert_not_called()

    def test_kind_bridge_identity_drift(self):
        self.session.record_kind();self.bridge['Containers']={}
        with self.assertRaisesRegex(ValueError,'membership differs'):self.session.verify_kind()


class NativeRIBTests(unittest.TestCase):
    def test_native_shape_and_mac_only(self):
        from profiles.kubernetes_multi_vtep.rib import parse_native_type2_rib
        path={'PathUUID':'','Local':False,'NLRI':{'RD':'198.18.30.4:1000','ESI':'0'*20,
            'EthernetTag':0,'MAC':'02:00:00:00:00:30','IP':'','Labels':[1000]},
            'PathAttributes':{'Origin':'igp','NextHop':'198.18.30.4','ExtendedCommunities':[
                {'Kind':'route-target','Value':'64512:1000','Sequence':0,'Sticky':False},
                {'Kind':'encapsulation','Value':'vxlan','Sequence':0,'Sticky':False}]}}
        result=parse_native_type2_rib(json.dumps([path]))[0]
        self.assertEqual(result['rd'],{'type':1,'admin':'198.18.30.4','assigned':1000})
        self.assertEqual(result['ip'],''); self.assertEqual(result['labels'],[1000]);self.assertTrue(result['vxlan'])
        self.assertIsNone(result['peer']);self.assertEqual(result['pathUUID'],'');self.assertEqual(parse_native_type2_rib('null'),[])
        path['NLRI']['RD']='64512:1000'
        with self.assertRaises(ValueError):parse_native_type2_rib(json.dumps([path]))
        path['NLRI']['RD']='198.18.30.4:1000';del path['NLRI']['IP']
        with self.assertRaises(KeyError):parse_native_type2_rib(json.dumps([path]))
