"""Cleanup witness replay and guarded collection; no actual Docker mutations."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from evidence import kubernetes_cleanup as ev
from profiles.kubernetes_multi_vtep import cleanup, runtime, profile as p
from unit.test_kubernetes_owned_runtime import reply, write


def fixture():
    now = datetime.now(timezone.utc)
    stamp = lambda seconds: (now+timedelta(seconds=seconds)).isoformat()
    root='/tmp/disposable'; directory=root+'/case'; cluster='cni-test'
    binding={'schema':'kubernetes-cleanup-binding-v1','profileID':p.PROFILE_ID,
        'runIdentity':'test-run','sourceSHA256':'1'*64,'authorizationSHA256':'2'*64,
        'baselineSHA256':'3'*64,'verificationSHA256':'4'*64,'expiresAt':stamp(900),
        'reservation':{'runID':'test-run','scope':p.PROFILE_ID,'profile':p.PROFILE_ID,
                       'state':'reserved','authorizationOneUseIdentity':'5'*40,'reservedAt':stamp(-10)},
        'boundary':{'scope':p.PROFILE_ID,'verified':True,'authorizationRoot':root,
                    'dockerTarget':{'host':'unix:///var/run/docker.sock','context':'default'},
                    'domain':{'uuid':'11111111-2222-4333-8444-555555555555','name':'vm'},
                    'runtimeIdentity':{'machineID':'6'*32,'hostIdentity':'7'*64,
                      'bootIdentity':'22222222-2222-4333-8444-555555555555','dockerDaemonIdentity':'daemon-1'}}}
    before={'containers':[],'networks':[a*64+' '+n for a,n in zip('abc',('bridge','host','none'))],
            'volumes':[],'kindClusters':[]}
    nodes=[cluster+'-'+n for n in ('control-plane','worker','worker2')]
    identity={'cluster':cluster,'kind_nodes':nodes,'profile':'cni-inventory-frr','owner':'case','name':'lab'}
    containers={n:c*64 for n,c in zip(nodes+[cluster+'-frr'],'1234')}
    resources={'containers':containers,'network':'e'*64}
    ownership={'schema':'kubernetes-cleanup-ownership-v1','before':before,'directory':directory,
               'startedAt':stamp(-5),'kindCreated':stamp(-4),'kindID':'d'*64,'labIdentity':identity,
               'resources':resources,'topologySHA256':'8'*64,'kubeconfigSHA256':'9'*64}
    host={'processes':[],'hostProcesses':[],'sockets':[],'ovsLinks':{}}
    base={'schema':ev.SCHEMA,'binding':binding,'labIdentity':identity,'resources':resources}
    image={'reference':'evpn4ovn/isolated-cni-agent:'+cluster,'id':'sha256:'+'f'*64,'owner':'secondary-0123456789ab',
           'tags':['evpn4ovn/isolated-cni-agent:'+cluster,'other:tag']}
    ownership['managementNetworkName']='management'
    ownership['imageIdentity']={key:image[key] for key in ('reference','id','owner')}
    pre={**base,'phase':'pre-destroy','observedAt':stamp(1),'labPhase':'ready','lease':{'directory':directory},
         'topologySHA256':ownership['topologySHA256'],'kubeconfigSHA256':ownership['kubeconfigSHA256'],
         'kindNetwork':{'Id':'d'*64,'Name':'kind','Driver':'bridge','Scope':'local','Created':stamp(-4),
                        'Containers':{containers[n]:{} for n in nodes}},
         'managementNetwork':{'Id':'e'*64,'Name':'management','Containers':{containers[n]:{} for n in containers}},
         'containerVolumes':{c:['vol-'+str(i)] for i,c in enumerate(sorted(containers.values()))},
         'image':image,'inventory':{'containers':sorted(containers.values()),'networks':before['networks']+['d'*64+' kind','e'*64+' management'],
                    'volumes':['vol-'+str(i) for i in range(4)],'kindClusters':[cluster]}}
    post={**base,'phase':'post-destroy','observedAt':stamp(2),'labPhase':'down','lease':None,'inventory':before,
          'imageReference':image['reference'],'imageAbsent':True,'preservedTags':{'other:tag':image['id']},'hostDataplane':host}
    return deepcopy(pre),deepcopy(post),deepcopy(binding),deepcopy(ownership),deepcopy(host)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.pre,self.post,self.binding,self.ownership,self.host=fixture()

    def verify(self):
        return ev.validate(self.pre,self.post,binding=self.binding,ownership=self.ownership,host_before=self.host)

    def test_exact_witness_passes(self):
        self.assertNotEqual(self.ownership['labIdentity']['owner'],self.ownership['imageIdentity']['owner'])
        self.assertTrue(self.verify()['postDestroyOwnedInventoryAbsent'])

    def test_image_owner_is_not_containerlab_owner(self):
        self.pre['image']['owner']=self.ownership['labIdentity']['owner']
        with self.assertRaisesRegex(ValueError,'setup pin'):self.verify()

    def test_reopens_records_and_rejects_missing_or_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            values={ev.BINDING:self.binding,ev.PRE:self.pre,ev.POST:self.post,
                'k8s-cleanup-ownership.json':self.ownership,'k8s-inventory-before.json':self.ownership['before'],
                'k8s-inventory-after.json':self.post['inventory']}
            for name,value in values.items():write(root/name,value)
            args=dict(binding=self.binding,ownership=self.ownership,host_before=self.host)
            self.assertTrue(ev.replay(root,**args)['postDestroyOwnedInventoryAbsent'])
            (root/ev.PRE).unlink()
            with self.assertRaises(FileNotFoundError):ev.replay(root,**args)
            (root/ev.PRE).symlink_to(root/ev.POST)
            with self.assertRaisesRegex(ValueError,'noncanonical'):ev.replay(root,**args)

    def test_rejects_replaced_image_even_if_post_agrees(self):
        self.pre['image']['id']='sha256:'+'e'*64
        self.post['preservedTags']['other:tag']=self.pre['image']['id']
        with self.assertRaisesRegex(ValueError,'setup pin'):self.verify()

    def test_rejects_foreign_pre_inventory(self):
        for key,value in [('containers','f'*64),('networks','f'*64+' foreign'),('volumes','zz-foreign'),('kindClusters','zz-foreign')]:
            with self.subTest(key=key):
                self.pre['inventory'][key].append(value)
                with self.assertRaises(ValueError): self.verify()
                self.pre['inventory'][key].pop()

    def test_rejects_replaced_kind_or_management_identity(self):
        self.pre['kindNetwork']['Containers']['f'*64]={}
        with self.assertRaisesRegex(ValueError,'Kind bridge'):self.verify()
        self.pre['kindNetwork']['Containers'].pop('f'*64)
        self.pre['managementNetwork']['Id']='f'*64
        with self.assertRaisesRegex(ValueError,'management bridge'):self.verify()

    def test_rejects_stale_binding_even_if_pre_and_post_agree(self):
        for record in (self.pre,self.post):record['binding']['boundary']['runtimeIdentity']['dockerDaemonIdentity']='foreign-daemon'
        with self.assertRaisesRegex(ValueError,'run/boundary mismatch'):self.verify()

    def test_rejects_reordered_expired_and_unaware_timestamps(self):
        for value in (self.ownership['startedAt'],self.binding['expiresAt'],'2026-01-01T00:00:00'):
            self.post['observedAt']=value
            with self.assertRaises(ValueError):self.verify()

    def test_rejects_remaining_resources_and_lease(self):
        self.post['lease']={'directory':self.ownership['directory']}
        with self.assertRaisesRegex(ValueError,'cleanup not complete'):self.verify()
        self.post['lease']=None;self.post['inventory']['volumes']=['leftover']
        with self.assertRaisesRegex(ValueError,'cleanup not complete'):self.verify()

    def test_rejects_image_and_host_state_changes(self):
        self.post['imageAbsent']=False
        with self.assertRaisesRegex(ValueError,'image reference'):self.verify()
        self.post['imageAbsent']=True;self.post['preservedTags']={}
        with self.assertRaisesRegex(ValueError,'shared tags'):self.verify()
        self.post['preservedTags']={'other:tag':self.pre['image']['id']};self.post['hostDataplane']['sockets']=['unexpected']
        with self.assertRaisesRegex(ValueError,'OVN/OVS inventory'):self.verify()

    def test_rejects_topology_drift(self):
        self.pre['kubeconfigSHA256']='a'*64
        with self.assertRaisesRegex(ValueError,'topology or lease'):self.verify()


class CollectionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.pre,self.post,self.binding,self.ownership,self.host=fixture()
        self.binding['boundary']['authorizationRoot']=str(self.root)
        self.ownership['directory']=str(self.root/'case');self.directory=self.root/'case';self.directory.mkdir()
        self.guard=Mock();self.guard.cleanup_attestation.side_effect=lambda *_:deepcopy(self.binding)
        self.lab=Mock(STATE_ROOT=self.root)
        self.state={**self.ownership['labIdentity'],'resources':self.ownership['resources'],'phase':'ready','network':'management'}
        self.lab.load.side_effect=lambda *_:deepcopy(self.state)
        self.lab.verify_owned.side_effect=lambda *_:deepcopy(self.state['resources'])
        image=self.pre['image'];self.runner=SimpleNamespace(directory=self.directory,cluster=self.state['cluster'],
            workers=self.state['kind_nodes'][1:],owner=image['owner'],image=image['reference'],image_id=image['id'],
            image_receipt=self.directory/'image-ownership.json',created_image=True,host_dataplane_before=self.host,
            inspect_run_image=Mock(return_value={'Id':image['id'],'RepoTags':image['tags'],'Config':{'Labels':{
                'evpn.e2e.owner':image['owner'],'evpn.e2e.reference':image['reference']}}}),cleanup_run_image=Mock(),verify_host_dataplane=Mock())
        write(self.runner.image_receipt,{'owner':image['owner'],'reference':image['reference'],'imageID':image['id']})
        write(self.directory/'lab.json',self.state);write(self.directory/'lab.clab.yaml',{'test':'topology'});write(self.directory/'kubeconfig',{'test':'config'})
        self.runner.verify_host_dataplane.side_effect=lambda name:write(self.directory/name,self.host)
        self.runner.cleanup_run_image.side_effect=lambda :setattr(self.runner.inspect_run_image,'return_value',None)
        self.records={};self.current=deepcopy(self.ownership['before']);self.command=Mock(side_effect=self.execute)
        self.session=cleanup.LabCleanup(guard=self.guard,command=self.command,lab=self.lab,runner=self.runner,
            persist=lambda n,v:self.records.update({n:deepcopy(v)}),independent_source_sha256='1'*64)
        self.pre['kindNetwork']['Created']=datetime.now(timezone.utc).isoformat()
        self.current=deepcopy(self.pre['inventory']);self.session.record_kind()
        write(self.root/'active.json',{'directory':str(self.directory)})
        self.lab.down.side_effect=self.destroy

    def destroy(self,*_):
        self.assertIn(ev.PRE,self.records);self.state['phase']='down';self.current=deepcopy(self.ownership['before'])
        (self.root/'active.json').unlink()

    def execute(self,*args,**kwargs):
        prefix=args[:3]
        if args[:2]==('docker','ps'):return reply('\n'.join(self.current['containers']))
        if prefix==('docker','network','ls'):return reply('\n'.join(self.current['networks']))
        if prefix==('docker','volume','ls'):return reply('\n'.join(self.current['volumes']))
        if prefix==('kind','get','clusters'):return reply('\n'.join(self.current['kindClusters']))
        if prefix==('docker','network','inspect'):return reply([self.pre['managementNetwork'] if args[3]=='e'*64 else self.pre['kindNetwork']])
        if prefix==('docker','container','inspect'):return reply([{'Type':'volume','Name':n} for n in self.pre['containerVolumes'][args[-1]]])
        if prefix==('docker','image','inspect'):return reply(self.pre['image']['id']+'\n')
        self.fail(f'unexpected command {args}')

    def test_capture_before_destroy_and_replay_after(self):
        self.assertEqual(self.session.cleanup()['status'],'PASS_DOCKER_KIND_INVENTORY')
        self.assertTrue(ev.validate(self.records[ev.PRE],self.records[ev.POST],binding=self.records[ev.BINDING],
            ownership=self.records['k8s-cleanup-ownership.json'],host_before=self.host)['preDestroyOwnedInventoryExact'])

    def test_unknown_volume_blocks_destroy(self):
        self.current['volumes'].append('zz-unowned')
        with self.assertRaisesRegex(ValueError,'unattributed'):self.session.cleanup()
        self.lab.down.assert_not_called();self.assertIn(ev.PRE,self.records);self.assertNotIn(ev.POST,self.records)

    def test_changed_boundary_blocks_destroy(self):
        self.binding['authorizationSHA256']='b'*64
        with self.assertRaisesRegex(ValueError,'boundary changed'):self.session.cleanup()
        self.lab.down.assert_not_called()

    def test_post_cleanup_host_drift_does_not_pass(self):
        self.runner.verify_host_dataplane.side_effect=lambda name:write(self.directory/name,{**self.host,'sockets':['foreign']})
        with self.assertRaisesRegex(ValueError,'OVN/OVS inventory'):self.session.cleanup()
        self.lab.down.assert_called_once();self.assertEqual(self.records['k8s-cleanup-observation.json']['status'],'INCOMPLETE')


class AttestationTests(unittest.TestCase):
    def test_no_reservation_or_mutation(self):
        guard=object.__new__(runtime.ReservedRunGuard);guard.authorization=Path('/auth.consumed')
        guard.run_identity='test-run';guard.workspace=Path('/work');guard.trust_digests=('2'*64,'3'*64)
        raw=json.dumps({'attemptBudget':{'expiresAt':'2099-01-01T00:00:00Z'}}).encode()
        import hashlib
        guard.auth_digest=hashlib.sha256(raw).hexdigest()
        guard._boundary=Mock(return_value={'verified':True})
        with patch.object(runtime,'private_bytes',return_value=raw), \
             patch.object(runtime.attempt_budget,'verify_reserved_cleanup',return_value={'runID':'test-run'}) as verify, \
             patch.object(runtime.attempt_budget,'reserve_attempt') as reserve:
            result=guard.cleanup_attestation('4'*64)
            self.assertEqual(result['sourceSHA256'],'4'*64);self.assertEqual(result['reservation']['runID'],'test-run')
            verify.assert_called_once();reserve.assert_not_called()
