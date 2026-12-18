"""Offline assembly and cleanup-tail regressions; no lab commands."""
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import contextlib
import io
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import suite_cases as core
from core.execution_events import EventStream
from core.semantic_steps import semantic_scope
from unit.test_execution_events import records
from infrastructure import attempt_budget as budget
from profiles.kubernetes_multi_vtep import profile as p, workflow as w, runtime
from unit.test_kubernetes_owned_runtime import write


class CleanupTailTests(unittest.TestCase):
    def test_existing_reservation_only_during_cleanup_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); auth=root/'auth.json'; ledger=root/'ledger.json'; run='kubernetes-multi-vtep-tail-1'
            now=datetime.now(timezone.utc); end=now+timedelta(minutes=1); expiry=now+timedelta(minutes=2)
            document={'runID':run,'scope':p.PROFILE_ID,'oneUseIdentity':'a'*40,
                'attemptBudget':{'campaignID':'campaign-tail','maxAttempts':1,'authorizedProfiles':[p.PROFILE_ID],
                'permittedScopes':[p.PROFILE_ID],'expiresAt':expiry.isoformat(),
                'engineeringWindowEndsAt':end.isoformat(),'ledgerPath':str(ledger),
                'ledgerIdentity':'ledger-tail','minFreeBytes':0}}
            write(auth,document)
            budget.initialize_campaign(authorization_path=auth,profile=p.PROFILE_ID,workspace_path=root)
            budget.reserve_attempt(authorization_path=auth,run_id=run,profile=p.PROFILE_ID,workspace_path=root)
            consumed=auth.with_name(auth.name+'.consumed'); auth.rename(consumed)
            args=dict(authorization_path=consumed,run_id=run,profile=p.PROFILE_ID,workspace_path=root)
            original=ledger.read_bytes()
            class Clock(datetime):
                current=end+timedelta(seconds=1)
                @classmethod
                def now(cls,tz=None):return cls.current
            with patch.object(budget.datetime,'datetime',Clock):
                with self.assertRaisesRegex(budget.AttemptBudgetError,'engineering window expired'):
                    budget.verify_reserved_attempt(**args)
                self.assertEqual(budget.verify_reserved_cleanup(**args)['runID'],run)
                with self.assertRaises(budget.AttemptBudgetError):budget.verify_reserved_cleanup(**{**args,'run_id':'kubernetes-multi-vtep-tail-2'})
                Clock.current=expiry+timedelta(seconds=1)
                with self.assertRaisesRegex(budget.AttemptBudgetError,'campaign expired'):
                    budget.verify_reserved_cleanup(**args)
            self.assertEqual(ledger.read_bytes(),original)

    def test_cleanup_guard_does_not_authorize_execution_or_check_disk(self):
        g=object.__new__(runtime.ReservedRunGuard);g.cleanup_only=True
        g.authorization=Path('/auth.consumed');g.run_identity='run-1';g.workspace=Path('/work')
        g._boundary=Mock(return_value={'verified':True})
        with patch.object(budget,'verify_reserved_cleanup') as verify, patch.object(runtime.boundary,'ensure_guest_free_space') as disk:
            self.assertEqual(g.cleanup_guard(),{'verified':True})
            verify.assert_called_once();disk.assert_not_called()
            with self.assertRaisesRegex(ValueError,'cannot authorize execution'):g()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.directory=Path(tmp.name)
        self.runner=SimpleNamespace(directory=self.directory,image='test:image',image_id='sha256:'+'1'*64,
            frr='frr',inventory_rendered={'workers':{}},export_domains={})
        self.transport=SimpleNamespace(directory=self.directory,runner=self.runner,ownership=Mock(return_value={'containers':{'frr':'a'*64}}),external=Mock())
        self.case=Mock(directory=self.directory,phases={},expected={},run_identity='run-1')
        self.workloads=Mock(case=self.case)

    def test_build_pins_bind_local_build_record(self):
        root=self.directory; (root/'build').mkdir(); source={'commit':'a'*40}; inputs={}
        for n in ('type2rib','evpn-node-agent'):
            raw=n.encode(); path=root/'build'/n;path.write_bytes(raw);path.chmod(0o700)
            inputs[n]=hashlib.sha256(raw).hexdigest()
        write(root/'source-build-provenance.json',{'source':source})
        record=root/('derived-image-'+hashlib.sha256(self.runner.image.encode()).hexdigest()[:16]+'.json')
        write(record,{'source':source,'reference':self.runner.image,'imageID':self.runner.image_id,'contextSHA256':inputs})
        self.assertEqual(w.verified_build_pins(self.transport),inputs)
        (root/'build/type2rib').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'same-source binary differs'):w.verified_build_pins(self.transport)

    def test_no_workload_mutation_without_provenance(self):
        with self.assertRaisesRegex(ValueError,'missing verified artifact provenance'):
            w.execute_cases(self.transport,self.case,self.workloads)
        self.workloads.create_initial.assert_not_called()

    def test_assemble_once_and_reuse_operator_observation(self):
        self.case.operator_case.return_value={'operator':'observation'}
        self.case.forwarding_context.return_value=({'raw':1},{'context':1})
        with patch.object(w,'AuthenticatedSpeakerQueries') as speaker, patch.object(w.ev,'validate_operator_reconciliation'), \
             patch.object(w,'AgentRestartTransport') as agents, patch.object(w,'LifecycleRuntime') as lifecycle, \
             patch.object(w,'RecoveryRuntime') as recovery, patch.object(w,'build_forwarding_adapter') as forwarding, \
             patch.object(w,'build_owned_state_adapter'), patch.object(w.p,'build_owned_state_profile'), \
             patch.object(w.forwarding_evidence,'build_profile'):
            sink = io.StringIO()
            with contextlib.redirect_stderr(sink), semantic_scope(EventStream(p.PROFILE_ID, "offline-test"), phase="execute"):
                callbacks=w.build_callbacks(self.transport,self.case,self.workloads,pins={'type2rib':'a'*64,'evpn-node-agent':'b'*64})
            self.assertEqual([e["stepId"] for e in records(sink) if e["eventId"] == "V2.STEP.START"],
                             ["K8S.OPERATOR", "K8S.WORKLOADS", "K8S.EXPORT"])
            self.workloads.create_initial.assert_called_once();lifecycle.return_value.export_state.assert_called_once()
            self.case.operator_case.assert_called_once();self.assertEqual(callbacks.kubernetes_operator(),{'operator':'observation'})
            self.case.operator_case.assert_called_once();self.assertEqual(callbacks.cleanup()['finalAcceptance'],'INCOMPLETE')
            self.assertIs(callbacks.lifecycle_adapter,lifecycle.return_value.adapter.return_value)
            self.assertIs(callbacks.recovery_adapter,recovery.return_value.adapter.return_value)
            self.assertIs(callbacks.forwarding_adapter,forwarding.return_value)
            self.assertEqual(speaker.call_args.kwargs['external_id'],'a'*64)
            self.assertEqual(agents.call_args.kwargs['operator_observation'],{'operator':'observation'})

    def test_shared_runner_does_not_overwrite_active_observation(self):
        callbacks=Mock();baseline={'profileID':p.PROFILE_ID,'phase':'baseline'};active={'profileID':p.PROFILE_ID,'phase':'active'}
        handlers=core.build_executable_case_handlers(profile_id=p.PROFILE_ID,execute=True,callbacks=callbacks,run_identity='run-1')
        with patch.object(core,'execute_common_control_plane_test',side_effect=[baseline,active]) as cp, \
             patch.object(core,'validate_control_plane_observations'), patch.object(core,'_prime_active_phase_learning'), \
             patch.object(core,'execute_common_attributed_forwarding_test',return_value={}) as forward, \
             patch.object(core,'validate_forwarding_observations'), patch.object(w.forwarding_evidence,'phase_artifact_names',return_value=[]):
            with self.assertRaisesRegex(RuntimeError,'must precede forwarding'):handlers['case-dataplane-forwarding']()
            sink = io.StringIO()
            with contextlib.redirect_stderr(sink), semantic_scope(EventStream(p.PROFILE_ID, "offline-test"), phase="execute"):
                handlers['case-control-plane-baseline'](); handlers['case-dataplane-forwarding']()
            self.assertEqual([e["stepId"] for e in records(sink) if e["eventId"] == "V2.STEP.START"],
                             ["CONTROL.BASELINE", "FORWARD.LEARN", "CONTROL.ACTIVE"])
            self.assertEqual(cp.call_count,2);self.assertIs(forward.call_args.kwargs['active_control_plane'],active)

    def test_opt_in_pins_precede_workloads_and_seal_follows_execution(self):
        from evidence import kubernetes_acceptance as acceptance
        source={'artifactInputManifest':{'status':'present'},'sourceIdentity':{'sourceArchiveSHA256':'1'*64}}
        artifacts={'verificationRecord':{'status':'present'}}
        with patch.object(w.suite_execution,'collect_expected_identity_snapshots',return_value=(source,artifacts)), \
             patch.object(w,'verified_build_pins',return_value={'type2rib':'a'*64,'evpn-node-agent':'b'*64}), \
             patch.object(acceptance,'setup_pins',return_value={'trusted':True}), \
             patch.object(w,'build_callbacks') as callbacks, \
             patch.object(w.suite_execution,'execute_profile_workflow',return_value={'status':'complete'}) as execute, \
             patch.object(acceptance,'collect_functional_hashes',return_value={'record.json':'c'*64}) as seal:
            def check_before(*args,**kwargs):
                self.assertEqual(self.case._persist.call_args.args[0],'k8s-functional-setup-pins.json')
                return Mock()
            callbacks.side_effect=check_before
            def check_after(*args):
                execute.assert_called_once()
                return {'record.json':'c'*64}
            seal.side_effect=check_after
            result,receipt=w.execute_cases(self.transport,self.case,self.workloads,prepare_finalization=True)
            self.assertEqual(result,{'status':'complete'})
            self.assertEqual(receipt['pins'],{'trusted':True})
            self.assertEqual(self.case._persist.call_args.args,('k8s-functional-seal.json',receipt))
