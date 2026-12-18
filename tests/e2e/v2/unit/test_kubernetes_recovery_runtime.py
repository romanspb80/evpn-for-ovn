"""Synthetic recovery transport regressions; no Kubernetes or CRI writes."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from profiles.kubernetes_multi_vtep import recovery as r
from unit.test_kubernetes_evidence import RUN, deployment, operator_fixture, uid


def fixture(index=0):
    expected=deployment(); operator=operator_fixture(expected)
    ds=operator['daemonset']; ds['spec']['template']['spec']['containers'][0]['command']=[r.BINARY]
    for i,pod in enumerate(operator['pods']):
        pod['metadata']['name']='agent-fixture-'+str(i)
        pod['spec']['containers'][0]['command']=[r.BINARY]
        pod['status'].update(phase='Running', containerStatuses=[{'name':'agent','ready':True,
            'containerID':'containerd://'+str(i+1)*64,'imageID':'sha256:'+'a'*64,
            'state':{'running':{'startedAt':'2026-12-14T12:00:00Z'}}}])
    pod=operator['pods'][index]; node=operator['nodes'][index]; worker=expected['workers'][index]
    cid=str(index+1)*64;pid=str(101+index)
    info={'ID':cid,'Labels':{'io.kubernetes.pod.uid':pod['metadata']['uid'],
        'io.kubernetes.pod.name':pod['metadata']['name'],'io.kubernetes.pod.namespace':r.p.NAMESPACE,
        'io.kubernetes.container.name':'agent'}}
    raw=dict(pod=pod,daemonset=ds,node=node,worker=worker,expected=expected,ctr_info=info,
             tasks='TASK PID STATUS\n'+cid+' '+pid+' RUNNING\n',
             proc_stat=pid+' (evpn node) S '+' '.join(['0']*18+['1000']),executable=r.BINARY,
             executable_hash='b'*64,boot=worker['cniDomain']['BootID'],agent_sha256='b'*64)
    return raw,operator


class ProcessTests(unittest.TestCase):
    def test_exact_native_process_identity(self):
        raw,_=fixture(); result=r.validate_process(**raw)
        self.assertEqual(result['pid'],'101');self.assertEqual(result['startTime'],'1000')
        self.assertEqual(result['containerID'],'1'*64)
        self.assertEqual(result['podUID'],raw['pod']['metadata']['uid'])

    def test_drift_rejected(self):
        for mutate in [lambda x:x['pod']['metadata']['ownerReferences'][0].update(uid=uid('wrong')),
                       lambda x:x['pod']['spec'].update(hostPID=False),
                       lambda x:x['pod']['spec']['containers'][0].update(command=['/bin/sh']),
                       lambda x:x['node']['metadata'].update(uid=uid('wrong')),
                       lambda x:x['ctr_info']['Labels'].update({'io.kubernetes.pod.uid':uid('wrong')}),
                       lambda x:x.update(executable='/bin/sh'),lambda x:x.update(executable_hash='c'*64),
                       lambda x:x.update(boot=uid('wrong'))]:
            raw,_=fixture();mutate(raw)
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):r.validate_process(**raw)

    def test_duplicate_task_and_pid_rejected(self):
        raw,_=fixture();raw['tasks']+=raw['tasks'].splitlines()[1]+'\n'
        with self.assertRaisesRegex(ValueError,'duplicate'):r.validate_process(**raw)
        raw,_=fixture();raw['tasks']=raw['tasks'].replace('101','1')
        with self.assertRaisesRegex(ValueError,'unsafe agent PID'):r.validate_process(**raw)

    def test_nonrunning_process_is_not_ready(self):
        raw,_=fixture();raw['tasks']=raw['tasks'].replace('RUNNING','STOPPED')
        with self.assertRaises(r.NotConverged):r.validate_process(**raw)
        raw,_=fixture();raw['proc_stat']=raw['proc_stat'].replace(') S ',') Z ')
        with self.assertRaises(r.NotConverged):r.validate_process(**raw)


class RestartTests(unittest.TestCase):
    def setUp(self):
        raw,operator=fixture();self.before=r.validate_process(**raw);self.sibling=r.validate_process(**fixture(1)[0])
        self.case=SimpleNamespace(expected=raw['expected'],run_identity=RUN,guard=Mock(),_check_expected=Mock(),
            phases={'before':1,'withdrawn':2,'restored':3},directory=Path('/fixture'),_persist=Mock(),kubectl=Mock(),worker=Mock())
        self.transport=r.AgentRestartTransport(case=self.case,operator_observation=operator,agent_sha256='b'*64,timeout=.1,interval=.01)
        self.transport.observe=Mock(side_effect=lambda i:self.before if i==0 else self.sibling)
        self.case.kubectl.return_value=SimpleNamespace(returncode=0,stdout=json.dumps({'kind':'Status','status':'Success'}))

    def test_atomic_delete_exact_uid_once(self):
        self.transport.restart(self.before,self.sibling)
        args=self.case.kubectl.call_args.args
        self.assertEqual(args,('delete','--raw',f'/api/v1/namespaces/{r.p.NAMESPACE}/pods/{self.before["podName"]}',
                              '-f','/fixture/k8s-agent-restart-request.json'))
        self.assertEqual(self.case._persist.call_args_list[0].args[1]['preconditions'],{'uid':self.before['podUID']})
        with self.assertRaises(ValueError):self.transport.restart(self.before,self.sibling)
        self.assertEqual(self.case.kubectl.call_count,1)

    def test_stale_uid_blocks_delete(self):
        self.transport.observe.side_effect=lambda i:dict(self.before,podUID=uid('changed')) if i==0 else self.sibling
        with self.assertRaises(ValueError):self.transport.restart(self.before,self.sibling)
        self.case.kubectl.assert_not_called()

    def test_failed_delete_not_retried(self):
        self.case.kubectl.return_value.returncode=1
        with self.assertRaisesRegex(ValueError,'do not retry'):self.transport.restart(self.before,self.sibling)
        with self.assertRaises(ValueError):self.transport.restart(self.before,self.sibling)
        self.assertEqual(self.case.kubectl.call_count,1)

    def replacement(self):
        self.transport.restart(self.before,self.sibling);self.transport.request_time=0
        new=dict(self.before,podUID=uid('new'),containerID='3'*64,pid='201',startTime='2000')
        self.transport.observe.side_effect=lambda i:new if i==0 else self.sibling
        self.transport._old_gone=Mock()
        return new

    def test_wait_requires_exact_new_process_and_preserved_sibling(self):
        new=self.replacement();self.assertEqual(self.transport.wait(self.before),new)
        self.transport._old_gone.assert_called_once()
        self.assertEqual(self.transport.new,new)

    def test_wrong_boot_image_or_sibling_rejected(self):
        for key,value in [('bootID',uid('changed')),('imageID','sha256:'+'c'*64),('pid',self.before['pid'])]:
            self.setUp();new=self.replacement();new[key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'replacement process identity mismatch'):
                self.transport.wait(self.before)
        self.setUp();new=self.replacement();self.transport.observe.side_effect=lambda i:new if i==0 else dict(self.sibling,pid='301')
        with self.assertRaisesRegex(ValueError,'sibling agent changed'):self.transport.wait(self.before)

    def test_old_process_checks(self):
        self.transport.old=self.before;cid=self.before['containerID'];self.transport._ctr=Mock(return_value='TASK PID STATUS\n'+cid+' 101 RUNNING\n')
        with self.assertRaises(r.NotConverged):self.transport._old_gone()
        self.transport._ctr.return_value='TASK PID STATUS\n';self.transport._worker=Mock(return_value=SimpleNamespace(returncode=1,stdout='',stderr=''))
        self.transport._old_gone()
        self.transport._worker.side_effect=[SimpleNamespace(returncode=0,stdout='',stderr=''),SimpleNamespace(stdout=fixture()[0]['proc_stat'])]
        with self.assertRaises(r.NotConverged):self.transport._old_gone()

    def test_actual_probe_contract_and_identity_drift(self):
        report={'operation':'getsockopt(SOL_SOCKET, SO_PEERPIDFD)','socket':'AF_UNIX/SOCK_STREAM','level':1,'option':77,'peerPidFD':7,'descriptor':'anon_inode:[pidfd]'}
        self.case.kubectl.return_value.stdout=json.dumps(report)
        self.assertEqual(self.transport.probe(self.before),report)
        self.case.kubectl.return_value.stdout=json.dumps(dict(report,level=True))
        with self.assertRaises(ValueError):self.transport.probe(self.before)
        self.case.kubectl.return_value.stdout=json.dumps(report)
        self.transport.observe.side_effect=[self.before,dict(self.before,pid='301')]
        with self.assertRaisesRegex(ValueError,'changed during'):self.transport.probe(self.before)


class RecoveryPublicationTests(unittest.TestCase):
    def setUp(self):
        from unit.test_suite_execution import _recorded_import_recovery_statuses
        self.old_import,self.new_import,launch=_recorded_import_recovery_statuses()
        self.launch=launch
        self.old_export={'Time':'2026-12-12T16:12:03Z','SpeakerProcess':{'PID':10},
                         'Result':{'Applied':[{'PathUUID':'first'},{'PathUUID':'second'}]}}
        self.new_export=deepcopy(self.old_export);self.new_export['Time']='2026-12-12T16:12:05Z'
        self.new_export['Result']['Applied'].reverse()
        expected=deployment();node=expected['workers'][0]['name'];self.node=node
        case=SimpleNamespace(expected=expected,guard=Mock(),_check_expected=Mock(),_persist=Mock())
        self.life=SimpleNamespace(case=case,export_state=Mock(),last_native={node:{'status':self.new_export}})
        self.identity={'pid':'201','startedAt':'2026-12-12T16:12:04Z'}
        self.sibling={'pid':'102'}
        self.agents=SimpleNamespace(case=case,timeout=.06,interval=.01,wait=Mock(return_value=self.identity),
              observe=Mock(side_effect=lambda i:self.identity if i==0 else self.sibling))
        self.runtime=r.RecoveryRuntime(lifecycle=self.life,agents=self.agents,
               rendered={'workers':{w['name']:{'export.json':{}} for w in expected['workers']}})
        self.runtime.export_before=deepcopy(self.old_export);self.runtime.import_before=deepcopy(self.old_import)
        self.runtime.sibling_before=self.sibling;self.runtime._worker_json=Mock(return_value=self.new_import)

    def test_requires_fresh_publications_after_replacement_and_same_applied_set(self):
        with patch.object(r.time,'time',return_value=self.launch+.5):
            value=self.runtime.wait({'pid':'101'})
        self.assertEqual(value['exportLaunchTime'],self.launch)
        self.assertEqual(value['exportStatusAfter'],self.new_export)
        self.assertEqual(self.runtime.after,self.identity)
        self.assertIn('deadline',self.life.export_state.call_args.kwargs)

    def test_rejects_stale_publication(self):
        self.life.last_native[self.node]['status']=self.old_export
        with patch.object(r.time,'time',return_value=self.launch+.5), self.assertRaises(TimeoutError):
            self.runtime.wait({'pid':'101'})
        self.assertIsNone(self.runtime.after)

    def test_rejects_speaker_or_ownership_drift(self):
        for key in ('SpeakerProcess','Result'):
            self.setUp();self.new_export[key]={'PID':20} if key=='SpeakerProcess' else {'Applied':[]}
            with self.subTest(key=key),patch.object(r.time,'time',return_value=self.launch+.5),self.assertRaisesRegex(ValueError,'ownership changed'):
                self.runtime.wait({'pid':'101'})

    def test_adapter_binds_all_shared_recovery_callbacks(self):
        adapter=self.runtime.adapter()
        self.assertEqual(adapter.restart_node_agent,self.runtime.restart)
        self.assertEqual(adapter.wait_for_process_replacement,self.runtime.wait)
        self.assertEqual(adapter.read_control_plane,self.runtime.control_plane)
        self.assertEqual(adapter.read_unrelated_witnesses,self.runtime.unrelated_witnesses)


if __name__=='__main__':unittest.main()
