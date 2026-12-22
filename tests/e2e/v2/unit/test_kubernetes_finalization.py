"""Finalization ordering and anti-promotion tests, no live resources."""
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core.suite_runner import SuiteRunner
from evidence import kubernetes_finalization as f, kubernetes_acceptance as a, kubernetes_cleanup as c
from profiles.kubernetes_multi_vtep import profile as p
from unit.test_kubernetes_cleanup_witness import fixture
from unit.test_kubernetes_owned_runtime import write
import run


class FinalizationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name).resolve()
        self.directory=self.root/'case';self.directory.mkdir(mode=0o700)
        self.pre,self.post,self.binding,self.ownership,self.host=fixture()
        # Original runtime paths remain pinned, even when evidence is exported.
        self.workers=self.ownership['labIdentity']['kind_nodes'][1:]
        self.ids=[item.id for item in SuiteRunner().resolve(p.PROFILE_ID)]
        self.functional=[n for n in self.ids if n not in a.FINAL_IDS]
        self.suite={'contracts':[{'id':n,'status':'NOT_EXECUTED' if n in a.FINAL_IDS else 'PASSED',
                        'observations':{},'evidence':[],'error':'deferred until independent teardown replay' if n in a.FINAL_IDS else ''}
                       for n in self.ids]}
        self.primary={n:{'node':n,'kindnet':{'uid':'uid'},'cni_config_sha256':'1'*64,
                         'links':{'eth0':{'ifindex':2}},'addresses':{'eth0':[{'local':'192.0.2.1'}]},'routes':[{'dst':'default'}]} for n in self.workers}
        write(self.directory/'suite-evidence-v1.json',self.suite)
        self.seal={'pins':{'runIdentity':self.binding['runIdentity'],'deployment':{'workers':[{'name':n} for n in self.workers]}},
                   'sourceSnapshot':{'sourceIdentity':{'sourceArchiveSHA256':self.binding['sourceSHA256']}},'artifactIdentity':{},
                   'hashes':{'suite-evidence-v1.json':f._digest(self.directory,'suite-evidence-v1.json')}}
        for name,value in {c.BINDING:self.binding,'k8s-cleanup-ownership.json':self.ownership,
               'k8s-inventory-before.json':self.ownership['before'],c.PRE:self.pre,c.POST:self.post,
               'k8s-inventory-after.json':self.post['inventory'],'k8s-cleanup-observation.json':{'status':'PASS_DOCKER_KIND_INVENTORY','errors':[]}}.items():
            write(self.root/name,value)
        for name,value in {'k8s-functional-setup-pins.json':{k:self.seal[k] for k in ('pins','sourceSnapshot','artifactIdentity')},
             'k8s-functional-seal.json':self.seal,**{n:self.primary for n in f.PRIMARY},**{n:self.host for n in f.HOST}}.items():
            write(self.directory/name,value)
        self.build=patch.object(f,'_build');self.build.start();self.addCleanup(self.build.stop)
        self.anchor=self.collect_anchor();write(self.root/f.ANCHOR,self.anchor)
        self.anchor_sha=f._digest(self.root,f.ANCHOR)
        self.cleanup_seal=f.collect_cleanup_seal(self.directory,self.root,anchor=self.anchor,anchor_sha256=self.anchor_sha,
              pre=self.pre,post=self.post,outcome={'status':'PASS_DOCKER_KIND_INVENTORY','errors':[]})
        write(self.root/f.CLEANUP_SEAL,self.cleanup_seal);self.cleanup_sha=f._digest(self.root,f.CLEANUP_SEAL)

    def collect_anchor(self):
        return f.collect_anchor(self.directory,self.root,seal=self.seal,binding=self.binding,ownership=self.ownership,
                   host_before=self.host,primary_before=self.primary,reservation=self.binding['reservation'],
                   source_sha256=self.binding['sourceSHA256'],verified_build_hashes={})

    def replay(self):
        # Only functional semantic replay is mocked here; real cleanup validation
        # and artifact binding run again, including missing/tampered file cases.
        def joined(*args,**kwargs):
            observed=c.replay(kwargs['cleanup_directory'],binding=kwargs['binding'],ownership=kwargs['ownership'],host_before=kwargs['host_before'])
            return {'functionalContracts':self.functional,'speakerReplay':{'speakerQueries':32},
                    'eligibleForFinalization':True,'independentCleanup':observed}
        with patch.object(a,'replay_for_finalization',side_effect=joined):
            return SuiteRunner().validate_kubernetes_finalization(evidence_dir=self.root,anchor_sha256=self.anchor_sha,cleanup_sha256=self.cleanup_sha)

    def test_exact_final_catalog_and_immutable_execution_suite(self):
        result=self.replay();self.assertEqual(result['finalAcceptance'],'PASS')
        self.assertEqual([x['id'] for x in result['contracts']],self.ids)
        self.assertTrue(all(x['status']=='PASSED' for x in result['contracts']))
        self.assertEqual(f._json(self.directory,'suite-evidence-v1.json'),self.suite)
        self.assertFalse((self.root/f.FINAL).exists())

    def test_missing_post_witness_rejects(self):
        (self.root/c.POST).unlink()
        with self.assertRaises(FileNotFoundError):self.replay()

    def test_changed_anchor_rejects(self):
        self.anchor['runIdentity']='other';write(self.root/f.ANCHOR,self.anchor)
        with self.assertRaisesRegex(ValueError,'digest mismatch'):self.replay()

    def test_wrong_cleanup_seal_digest_rejects(self):
        self.cleanup_sha='0'*64
        with self.assertRaisesRegex(ValueError,'digest mismatch'):self.replay()

    def test_cleanup_rehashed_but_incomplete_rejects(self):
        self.post['inventory']['volumes']=['foreign'];write(self.root/c.POST,self.post)
        self.cleanup_seal['cleanupHashes'][c.POST]=f._digest(self.root,c.POST)
        write(self.root/f.CLEANUP_SEAL,self.cleanup_seal);self.cleanup_sha=f._digest(self.root,f.CLEANUP_SEAL)
        with self.assertRaises(ValueError):self.replay()

    def test_setup_primary_drift_rejects(self):
        current=deepcopy(self.primary);current[self.workers[0]]['kindnet']['uid']='new'
        write(self.directory/f.PRIMARY[2],current)
        with self.assertRaisesRegex(ValueError,'Kindnet'):self.collect_anchor()

    def test_actual_cleanup_result_not_self_reported(self):
        with self.assertRaisesRegex(ValueError,'actual cleanup'):
            f.collect_cleanup_seal(self.directory,self.root,anchor=self.anchor,anchor_sha256=self.anchor_sha,
                       pre=self.pre,post=self.post,outcome={'status':'INCOMPLETE','errors':[]})

    def test_no_final_pass_on_incomplete_functional_catalog(self):
        self.functional.pop()
        with self.assertRaisesRegex(ValueError,'mandatory catalog'):self.replay()

    def test_generic_runner_still_rejects_cleanup_flag_only(self):
        result=SuiteRunner().validate_evidence(profile_id=p.PROFILE_ID,evidence={},cleanup_status='PASS_INDEPENDENTLY_VERIFIED')
        self.assertNotEqual(result['finalAcceptance'],'PASS')

    def test_cli_replays_and_propagates_failure(self):
        args=['--profile','kubernetes-multi-vtep','--phase','verify','--evidence',str(self.root),
              '--anchor-sha256',self.anchor_sha,'--cleanup-sha256',self.cleanup_sha]
        with patch.object(SuiteRunner,'validate_kubernetes_finalization',return_value={'finalAcceptance':'PASS'}) as replay, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run.main(args),0);replay.assert_called_once()
        with patch.object(SuiteRunner,'validate_kubernetes_finalization',side_effect=ValueError('bad witness')), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(run.main(args),1);self.assertEqual(json.loads(out.getvalue())['finalAcceptance'],'INCOMPLETE')

    def test_cli_verify_rejects_missing_digest_and_authorization(self):
        args=['--profile','kubernetes-multi-vtep','--phase','verify','--evidence',str(self.root)]
        with contextlib.redirect_stderr(io.StringIO()):
            for extra in ([],['--anchor-sha256',self.anchor_sha,'--cleanup-sha256',self.cleanup_sha,'--authorization','/unused']):
                with self.assertRaises(SystemExit) as exc:run.main(args+extra)
                self.assertEqual(exc.exception.code,2)

    def test_runner_does_not_invoke_final_callbacks_during_execution(self):
        runner=SuiteRunner();called=[]
        callbacks={contract.case_id:lambda: {'observations':{'ok':True},'evidence':[]} for contract in runner.resolve(p.PROFILE_ID)}
        callbacks.update({'case-cleanup':lambda:called.append('cleanup'),'case-acceptance':lambda:called.append('acceptance')})
        result=runner.execute(profile_id=p.PROFILE_ID,execute=True,run_identity='test-run',source_snapshot={},artifact_identity={},
                             case_handlers=callbacks,defer_kubernetes_finalization=True)
        self.assertEqual(called,[])
        self.assertEqual({x['id']:x['status'] for x in result['contracts'] if x['id'] in a.FINAL_IDS},
                         {n:'NOT_EXECUTED' for n in a.FINAL_IDS})
