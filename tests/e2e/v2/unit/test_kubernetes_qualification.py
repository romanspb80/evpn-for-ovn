"""Offline tests of the Kubernetes Multi-VTEP owner-plan CLI and guarded image transfer helpers."""
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

import run as cli
from infrastructure import attempt_budget, kubernetes_image_transfer as transfer
from profiles.kubernetes_multi_vtep import qualification as q, qualification_plan as qp


def put(path, data):
    path.write_bytes(data); path.chmod(0o600)
    return hashlib.sha256(data).hexdigest()


def put_json(path, value):
    return put(path, json.dumps(value, sort_keys=True).encode())


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.work=Path(tmp.name)
        self.source=self.work/'source';self.source.mkdir(mode=0o700)
        inputs=self.work/'inputs';inputs.mkdir(mode=0o700)
        self.path=self.work/'qualification-plan.json'
        self.doc={'schema':qp.SCHEMA,'runIdentity':'test-qualification-01','sourceCommit':'a'*40,
                  'preparedInputsDirectory':str(inputs),'executionBoundaryBaseline':str(self.work/'baseline.json'),
                  'independentGuestVerification':str(self.work/'verification.json')}
        self.files=[]
        for path,key in ((self.work/'source.tar','sourceArchiveSHA256'),
                         (self.work/'source-provenance.json','sourceProvenanceSHA256'),
                         (self.work/'baseline.json','executionBoundaryBaselineSHA256'),
                         (self.work/'verification.json','independentGuestVerificationSHA256'),
                         (self.work/'network-baseline.json','networkBaselineSHA256'),
                         (self.work/'artifact-preparation-boundary.json','preparationAuthorizationSHA256'),
                         (self.work/'authorization.json','authorizationSHA256'),
                         (inputs/'pinned-inputs.json','preparedInputsReceiptSHA256')):
            self.doc[key]=put_json(path,{'fixture':path.name});self.files.append(path)
        self.sha=put_json(self.path,self.doc)
        trust=patch.object(qp.boundary,'_verify_owner_trust_file');trust.start();self.addCleanup(trust.stop)

    def load(self):
        return qp.Plan.load(self.path,self.sha,self.source)

    def test_owner_plan_static_pins_and_readonly(self):
        before={p:p.read_bytes() for p in self.files+[self.path]}
        plan=self.load();self.assertEqual(plan.runid,self.doc['runIdentity']);plan.verify_static()
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_transfer_is_read_only_and_requires_empty_source_destination(self):
        self.source.rmdir();archive=self.work/'source.tar';original=archive.read_bytes();archive.unlink()
        plan=qp.Plan.for_transfer(self.path,self.sha)
        self.assertEqual(plan.runid,self.doc['runIdentity']);self.assertFalse(archive.exists())
        with self.assertRaises(Exception):qp.Plan.load(self.path,self.sha,self.source)
        partial=self.work/'.source.tar.partial';put(partial,b'partial')
        with self.assertRaises(Exception):qp.Plan.for_transfer(self.path,self.sha)
        partial.unlink();put(archive,original)
        with self.assertRaises(Exception):qp.Plan.for_transfer(self.path,self.sha)
        self.assertEqual(qp.Plan.for_preparation(self.path,self.sha).source,self.source)
        self.source.mkdir(mode=0o700)
        with self.assertRaises(Exception):qp.Plan.for_preparation(self.path,self.sha)

    def test_each_pinned_input_tamper_rejected(self):
        for path in self.files:
            with self.subTest(path=path):
                original=path.read_bytes();put(path,b'changed')
                with self.assertRaises(Exception):self.load()
                put(path,original)

    def test_bad_plan_digest_fields_duplicate_keys(self):
        put_json(self.path,{**self.doc,'runIdentity':'different-run'})
        with self.assertRaises(Exception):self.load()
        self.sha=put_json(self.path,{**self.doc,'allowRemoteDocker':True})
        with self.assertRaises(Exception):self.load()
        self.sha=put(self.path,b'{"schema":"one","schema":"two"}')
        with self.assertRaises(Exception):self.load()

    def test_rejects_symlink_wrong_source_and_used_workspace(self):
        alias=self.work/'alias';alias.symlink_to(self.path)
        with self.assertRaises(Exception):qp.Plan.load(alias,self.sha,self.source)
        with self.assertRaises(Exception):qp.Plan.load(self.path,self.sha,self.work)
        (self.source/'.git').mkdir()
        with self.assertRaises(Exception):self.load()
        (self.source/'.git').rmdir();put(self.work/'authorization.json.consumed',b'used')
        with self.assertRaises(Exception):self.load()

    def test_pinned_input_replay_except_free_space(self):
        receipt={'images':{'frr':'pinned'},'freeBytes':10}
        self.doc['preparedInputsReceiptSHA256']=put_json(self.files[-1],receipt)
        self.sha=put_json(self.path,self.doc);plan=self.load()
        self.assertEqual(plan.read_inputs({**receipt,'freeBytes':20})['freeBytes'],20)
        with self.assertRaises(Exception):plan.read_inputs({**receipt,'images':{'frr':'wrong'}})

    def test_bounded_owner_window_keeps_cleanup_tail(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        iso=lambda n:(now+timedelta(minutes=n)).isoformat()
        policy={'engineeringWindowEndsAt':iso(105),'expiresAt':iso(120)}
        self.assertEqual(qp.alarm_budget(policy,{'expiresAt':iso(120)},now),104*60)
        self.assertEqual(qp.alarm_budget(policy,{'expiresAt':iso(90)},now),75*60)
        with self.assertRaises(Exception):qp.alarm_budget(policy,{'expiresAt':iso(14)},now)

    def test_owner_campaign_policy_must_bind_exact_workspace_and_budget(self):
        expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
        profile='operator-cni-multivtep-type2'
        auth={'runID':self.doc['runIdentity'],'scope':profile,'oneUseIdentity':'x'*40,
              'lease':str(self.work/(self.doc['runIdentity']+'.lease')),'expiresAt':expiry,
              'attemptBudget':{'campaignID':'owner-campaign-01','ledgerIdentity':'owner-ledger-01',
                  'maxAttempts':1,'authorizedProfiles':[profile],'permittedScopes':[profile],
                  'expiresAt':expiry,'engineeringWindowEndsAt':expiry,
                  'ledgerPath':str(self.work/'attempt-ledger.json'),'minFreeBytes':qp.START_MIN}}
        self.doc['authorizationSHA256']=put_json(self.work/'authorization.json',auth)
        self.sha=put_json(self.path,self.doc);plan=self.load()
        available={'maxAttempts':1,'remainingAttempts':1,'consumedAttempts':0}
        with patch.object(qp.Plan,'check_boundary',return_value={'verified':True}), \
             patch.object(qp.context,'load_authorization',return_value=auth), \
             patch.object(qp.attempt_budget,'verify_available_attempt',return_value=available) as check:
            self.assertEqual(plan.check_available()[1],auth)
            check.assert_called_once()
            for key,value in [('maxAttempts',2),('minFreeBytes',qp.FLOOR),('ledgerPath',str(self.work/'other-ledger.json'))]:
                original=auth['attemptBudget'][key];auth['attemptBudget'][key]=value
                check.reset_mock()
                with self.assertRaises(Exception):plan.check_available()
                check.assert_not_called();auth['attemptBudget'][key]=original

    def test_d31_requires_actual_capability_no_version_fallback(self):
        a,b=Mock(),Mock();a.getsockopt.side_effect=OSError('unsupported')
        with patch.object(qp.socket,'socketpair',return_value=(a,b)):
            with self.assertRaises(OSError):qp.peerpidfd_check()
        a.close.assert_called_once();b.close.assert_called_once()


class AvailableAttemptTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.work=Path(tmp.name)
        self.auth=self.work/'authorization.json';self.ledger=self.work/'attempt-ledger.json'
        self.profile='operator-cni-multivtep-type2';self.runid='qualified-run-01'
        expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
        put_json(self.auth,{'runID':self.runid,'scope':self.profile,'oneUseIdentity':'x'*40,'attemptBudget':{
            'campaignID':'owner-campaign-01','ledgerIdentity':'owner-ledger-01','maxAttempts':1,
            'authorizedProfiles':[self.profile],'permittedScopes':[self.profile],'expiresAt':expiry,
            'engineeringWindowEndsAt':expiry,'ledgerPath':str(self.ledger),'minFreeBytes':0}})
        self.kw={'authorization_path':self.auth,'profile':self.profile,'workspace_path':self.work}

    def available(self):
        return attempt_budget.verify_available_attempt(run_id=self.runid,**self.kw)

    def test_available_check_does_not_initialize_or_modify_campaign(self):
        with self.assertRaises(Exception):self.available()
        self.assertEqual(list(self.work.iterdir()),[self.auth]);attempt_budget.initialize_campaign(**self.kw)
        before={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in self.work.iterdir()}
        self.assertEqual(self.available()['remainingAttempts'],1)
        self.assertEqual(before,{p:(p.read_bytes(),p.stat().st_mtime_ns) for p in self.work.iterdir()})

    def test_exhausted_or_consumed_campaign_rejected(self):
        attempt_budget.initialize_campaign(**self.kw);attempt_budget.reserve_attempt(run_id=self.runid,**self.kw)
        with self.assertRaisesRegex(Exception,'unavailable|consumed'):self.available()
        put(self.work/'authorization.json.consumed',b'receipt')
        with self.assertRaisesRegex(Exception,'unused authorization'):self.available()

    def test_bad_existing_binding_rejected(self):
        attempt_budget.initialize_campaign(**self.kw)
        put_json(next(self.work.glob('.attempt-budget-campaign-*.json')),{'schema':'wrong'})
        with self.assertRaisesRegex(Exception,'binding differs'):self.available()


class CLITests(unittest.TestCase):
    def test_run_dispatch_exact_only_kubernetes(self):
        args=['--profile','kubernetes-multi-vtep','--phase','run','--plan','/owner/qualification-plan.json','--plan-sha256','a'*64]
        with patch.object(cli.subprocess,'run') as invoke:
            invoke.return_value.returncode=13;self.assertEqual(cli.main(args),13)
            invoke.assert_called_once_with([sys.executable,'-B',str(cli.ROOT/'profiles/kubernetes_multi_vtep/qualification.py'),
                '--plan','/owner/qualification-plan.json','--plan-sha256','a'*64],check=False)

    def test_invalid_cli_combinations_fail_before_subprocess(self):
        base=['--profile','kubernetes-multi-vtep','--phase','run']
        full=base+['--plan','/owner/qualification-plan.json','--plan-sha256','a'*64]
        for argv in (base,base+['--plan','relative','--plan-sha256','a'*64],full+['--authorization','/tmp/auth'],
                     full+['--anchor-sha256','b'*64],['--profile','standalone-multi-vtep',*full[2:]],
                     ['--unit','--plan','/owner/qualification-plan.json'],['--list-profiles','--plan-sha256','a'*64]):
            with self.subTest(argv=argv),patch.object(cli.subprocess,'run') as invoke,contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:cli.main(argv)
                self.assertEqual(exc.exception.code,2);invoke.assert_not_called()

    def test_plan_rejection_cannot_enter_qualification(self):
        with patch.object(q.Plan,'load',side_effect=ValueError('bad owner pin')),patch.object(q,'run') as execute,contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(q.main(['--plan','/owner/qualification-plan.json','--plan-sha256','a'*64]),1);execute.assert_not_called()

    def test_no_external_command_after_unavailable_campaign(self):
        plan=Mock();plan.check_available.side_effect=ValueError('no unused campaign')
        old=os.umask(0o077);self.addCleanup(os.umask,old)
        sink=io.StringIO()
        with patch.object(q.os,'geteuid',return_value=0),patch.object(q.Path,'home',return_value=Path(q.pwd.getpwuid(0).pw_dir)),patch.dict(os.environ,{},clear=True),patch.object(q,'command') as command,contextlib.redirect_stderr(sink):
            with self.assertRaisesRegex(ValueError,'no unused campaign'):q.run(plan)
            command.assert_not_called()
        events=[json.loads(line[len('V2_EVENT '):]) for line in sink.getvalue().splitlines() if line.startswith('V2_EVENT ')]
        self.assertEqual([x['eventId'] for x in events],['V2.RUN.START','V2.PREFLIGHT.START','V2.PREFLIGHT.END','V2.RUN.END'])
        self.assertEqual([x['status'] for x in events],['STARTED','STARTED','ERROR','ERROR'])
        self.assertTrue(all(x['runIdentity'] is None for x in events))
        self.assertNotIn('no unused campaign',sink.getvalue())


class ImageTransferTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.work=Path(tmp.name)

    def bundle(self,*,duplicate=False,unsafe=False):
        refs=['evpn4ovn/base:test','evpn4ovn/derived:test']
        roots={refs[0]:['sha256:'+'1'*64],refs[1]:['sha256:'+'1'*64,'sha256:'+'2'*64]}
        expected={};files={};manifest=[]
        for ref,layers in roots.items():
            cfg=json.dumps({'os':'linux','architecture':'amd64','rootfs':{'diff_ids':layers}}).encode()
            digest=hashlib.sha256(cfg).hexdigest();expected[ref]='sha256:'+digest
            files[digest+'.json']=cfg;names=[x[7:]+'.tar' for x in layers]
            for name in names:files[name]=b'layer'
            manifest.append({'RepoTags':[ref],'Config':digest+'.json','Layers':names})
        files['manifest.json']=json.dumps(manifest).encode();archive=self.work/'images.tar.gz'
        with tarfile.open(archive,'w:gz') as t:
            for name,data in list(files.items())+([('manifest.json',b'{}')] if duplicate else [])+([('../outside',b'x')] if unsafe else []):
                info=tarfile.TarInfo(name);info.size=len(data);t.addfile(info,io.BytesIO(data))
        return archive,expected,roots

    def test_bundle_replay_exact_refs_layers_and_config_ids(self):
        archive,expected,roots=self.bundle();self.assertEqual(transfer.verify_bundle(archive,expected,roots)['references'],expected)
        wrong=dict(expected);wrong[next(iter(wrong))]='sha256:'+'a'*64
        with self.assertRaises(Exception):transfer.verify_bundle(archive,wrong,roots)

    def test_bundle_rejects_unsafe_and_duplicate_members(self):
        for extra in ({'duplicate':True},{'unsafe':True}):
            archive,expected,roots=self.bundle(**extra)
            with self.assertRaisesRegex(Exception,'unsafe or duplicate'):transfer.verify_bundle(archive,expected,roots)

    def test_guard_before_process_start_and_existing_log_preserved(self):
        path=self.work/'command.log'
        with patch.object(transfer.subprocess,'Popen') as spawn:
            with self.assertRaises(ValueError):transfer.bounded_transfer(['true'],1,path,Mock(side_effect=ValueError('guard')))
            spawn.assert_not_called();self.assertFalse(path.exists());put(path,b'original')
            with self.assertRaises(FileExistsError):transfer.bounded_transfer(['true'],1,path,lambda:None)
            spawn.assert_not_called();self.assertEqual(path.read_bytes(),b'original')

    def test_real_bounded_transfer_captures_output_and_times_out(self):
        path=self.work/'command.log';transfer.bounded_transfer([sys.executable,'-c','print("hello")'],5,path,lambda:None)
        self.assertEqual(path.read_text().strip(),'hello')
        with self.assertRaises(subprocess.TimeoutExpired):
            transfer.bounded_transfer(['bash','-c','printf before; sleep 20'],2,self.work/'timeout.log',lambda:None)
        self.assertIn('before',(self.work/'timeout.log').read_text())
