"""One guarded Kubernetes Multi-VTEP qualification based on the historical 014D run 6 workflow.

Only an owner-prepared source archive, pinned launch plan and initialized unused
campaign can reach this entrypoint. No authorizations or campaigns are created
here; no VM provisioning, SSH, history-specific or physical-host actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import signal
import sys
import traceback

V2 = Path(__file__).resolve().parents[2]
SOURCE_ROOT = V2.parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(V2))

from infrastructure import attempt_budget, execution_boundary_gate as boundary, kubernetes_inputs as inputs
from infrastructure.kubernetes_image_transfer import bounded_transfer, bundle_loader, command, write
from infrastructure.kubernetes_health import PinnedSBDBProbe
from profiles.kubernetes_multi_vtep import runtime, cleanup, workflow
from profiles.kubernetes_multi_vtep.qualification_plan import Plan, START_MIN, alarm_budget, digest, peerpidfd_check, pinned_private
from evidence import kubernetes_finalization as finalization
from core.suite_runner import SuiteRunner
from core.execution_events import EventStream, exit_status, acceptance_status

PROFILE = 'operator-cni-multivtep-type2'

STAGE_IDS = {
    'verify prepared immutable inputs': 'verify-inputs',
    'build current-source OVN image (cached)': 'build-ovn-image',
    'Go helper tests': 'go-helper-tests',
    'build current-source SBDB probe': 'build-sbdb-probe',
    'initialize owned topology': 'initialize-topology',
    'build run-specific agent and operator image': 'build-agent-operator',
    'Kind + Multus + secondary OVN provisioning': 'provision-kind-multus-ovn',
    'guarded Kubernetes setup': 'guarded-setup',
    'Kindnet before workloads': 'primary-before',
    'unified V2 executable cases': 'execute-cases',
    'Kindnet after executable cases': 'primary-after',
    'seal independent setup and functional evidence before teardown': 'collect-anchor',
    'seal actual cleanup witnesses': 'collect-cleanup-seal',
    'independent post-teardown replay': 'independent-replay',
}


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def alarm(*_):
    raise KeyboardInterrupt('owner interruption or execution deadline')


def check_runtime(plan, checked, expected_networks):
    """Retain the independently verified Kubernetes Multi-VTEP preflight checks; no historical VM IDs or paths are embedded."""
    require(not set(command('findmnt','-rn','-o','FSTYPE').stdout.splitlines()) & {'9p','virtiofs'},
            'unsafe host-sharing mount')
    docker_root=command('docker','info','--format','{{.DockerRootDir}}').stdout.strip()
    require(Path(docker_root).is_absolute() and Path(docker_root).stat().st_dev==plan.work.stat().st_dev==Path('/').stat().st_dev,
            'Docker/workspace/root not on same filesystem')
    auth_root=Path(checked['authorizationRoot'])
    info=auth_root.lstat()
    require(auth_root.resolve()==auth_root and auth_root.is_dir() and info.st_uid!=0 and info.st_mode&0o777==0o700,
            'unsafe authorization root')
    owner=pwd.getpwuid(info.st_uid)
    require(not command('runuser','-u',owner.pw_name,'--','kind','get','clusters').stdout.strip(),
            'owner Kind inventory not empty')
    for home in (Path.home(),Path(owner.pw_dir)):
        require(not os.path.lexists(home/'.local/state/evpn-for-ovn/containerlab/active.json'), 'active lease')
    networks=json.loads(command('docker','network','inspect','bridge','host','none').stdout)
    require(len(networks)==3 and {n['Name']:n['Driver'] for n in networks}=={'bridge':'bridge','host':'host','none':'null'}
            and all(not n.get('Containers') for n in networks),'unexpected base network details')
    value=cleanup.empty_baseline(cleanup.inventory(command))
    require(value['networks']==sorted(expected_networks),'independent network baseline differs')
    boundary.ensure_guest_free_space(path=plan.work,minimum_bytes=START_MIN)
    peerpidfd_check()
    return value


def run(plan):
    events=EventStream(PROFILE,'kubernetes-qualification')
    with events.span('RUN',phase='run') as event:
        code=_run(plan,events)
        event.update(exit_status(code))
        return code


def _run(plan,events):
    os.umask(0o077)
    with events.span('PREFLIGHT',phase='initial'):
        require(os.geteuid()==0 and Path.home()==Path(pwd.getpwuid(0).pw_dir),'root in independently attested VM required')
        require(sys.version_info>=(3,11),'Python >=3.11 required')
        require(not any(os.environ.get(k) for k in ('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_CONFIG','DOCKER_TLS_VERIFY','DOCKER_CERT_PATH','KUBECONFIG','KIND_EXPERIMENTAL_PROVIDER','EVPN_E2E_LOCK_FD')), 'runtime target override')
        WORK, SOURCE, INPUT = plan.work, plan.source, plan.input_dir
        checked, auth_doc, policy=plan.check_available()
        alarm_budget(policy,auth_doc)
        events.run_identity=plan.runid
        plan.check_prep()
        expected_networks=json.loads(pinned_private(WORK/'network-baseline.json',plan.doc['networkBaselineSHA256'],65536))
        require(isinstance(expected_networks,list) and len(expected_networks)==3 and all(isinstance(n,str) for n in expected_networks),'invalid independent network inventory')
        before_preflight=check_runtime(plan,checked,expected_networks)
        os.chdir(SOURCE);sys.path.insert(0,str(SOURCE/'tools/e2e'))
        os.environ.update(EVPN_SOURCE_ARCHIVE_PATH=str(WORK/'source.tar'),EVPN_SOURCE_PROVENANCE_PATH=str(WORK/'source-provenance.json'),GOTOOLCHAIN='local',GOFLAGS='-mod=readonly',PYTHONDONTWRITEBYTECODE='1',CGO_ENABLED='0')
        import build_provenance, ovn_image, containerlab as lab
        source=build_provenance.source_record(SOURCE)
        require(source['commit']==plan.doc['sourceCommit'] and source['archiveSHA256']==plan.doc['sourceArchiveSHA256'], 'source provenance mismatch')
        require(command('go','version').stdout.strip()=='go version go1.27.3 linux/amd64','wrong toolchain')
    def baseline_inventory():
        value=cleanup.empty_baseline(cleanup.inventory(command))
        require(value==before_preflight,'independent inventory differs')
        require(not os.path.lexists(lab.STATE_ROOT/'active.json'),'retained lease')
        return value
    runid=plan.runid
    result={'schema':'kubernetes-v2-live-execution-v1','runIdentity':runid,'source':source,'attemptReserved':False,
            'executionStatus':'NOT_RUN','cleanup':'NOT_RUN','finalAcceptance':'INCOMPLETE','stages':{},'errors':[]}
    runner=None;clean=None;guard=None;anchor=None;anchor_sha=None;outcome=None
    def stage(name,fn,*args,**kwargs):
        print('=== '+name+' ===',flush=True);result['stages'][name]='STARTED'
        key=STAGE_IDS.get(name,'external-type2-import' if name.startswith('external Type-2 import ') else 'other')
        with events.span('STAGE',phase='run',stage=key):
            try:
                value=fn(*args,**kwargs)
            except BaseException:
                result['stages'][name]='FAILED';raise
            result['stages'][name]='PASS';return value
    def runtime_stage(name,fn,*args,**kwargs):
        guard();value=stage(name,fn,*args,**kwargs);guard();return value
    signal.signal(signal.SIGALRM,alarm);signal.signal(signal.SIGTERM,alarm);signal.signal(signal.SIGINT,alarm)
    try:
        with lab.exclusive():
            before=baseline_inventory();write(WORK/'inventory-before.json',before)
            prep=WORK/'artifact-preparation-boundary.json'
            require(prep==plan.prep,'preparation authorization path differs')
            def prep_guard():
                plan.check_prep()
            prep_guard();boundary.ensure_guest_free_space(path=WORK,minimum_bytes=START_MIN)
            pinned=plan.read_inputs(stage('verify prepared immutable inputs',inputs.verify_prepared,INPUT));write(WORK/'pinned-input-observation.json',pinned)
            # Use the normal source-built Docker recipe, with caching. Previous
            # images and all historical receipts are untouched. No cross-source reattestation.
            ref='evpn4ovn/ovn-ovs:v2-'+source['archiveSHA256'][:12]+'-'+hashlib.sha256(runid.encode()).hexdigest()[:12]
            receipt_path=WORK/'ovn-build-receipt.json'
            stage('build current-source OVN image (cached)',bounded_transfer,
                  [sys.executable,'-B',str(SOURCE/'tools/e2e/build_ovn_image.py'),'--reference',ref,'--ovn-version','26.09.0','--receipt',str(receipt_path)],
                  3300,WORK/'ovn-build.log',prep_guard)
            prep_guard();receipt=json.loads(receipt_path.read_text());selected=ovn_image.validate_receipt(receipt,source)
            require(selected[0]==ref,'OVN receipt tag mismatch');image_id=selected[1]
            observed=json.loads(command('docker','image','inspect',ref).stdout)
            require(len(observed)==1 and observed[0]['Id']==image_id and (observed[0]['Os'],observed[0]['Architecture'])==('linux','amd64'),'OVN image identity mismatch')
            probe_bin=WORK/'sbdb-probe';probe_receipt=WORK/'sbdb-probe-receipt.json'
            stage('Go helper tests',bounded_transfer,['go','test','./tools/e2e/type2rib','./tools/e2e/sbdbprobe'],180,WORK/'go-helper-tests.log',prep_guard)
            stage('build current-source SBDB probe',bounded_transfer,['go','build','-trimpath','-o',str(probe_bin),'./tools/e2e/sbdbprobe'],300,WORK/'sbdb-build.log',prep_guard)
            probe_bin.chmod(0o700)
            write(probe_receipt,{'schema':'engineering-sbdb-probe-build-v1','status':'PREPARED','projectArchiveSHA256':source['archiveSHA256'],'binarySHA256':digest(probe_bin),'goVersion':'go1.27.3'})
            probe=PinnedSBDBProbe.load(probe_bin,probe_receipt,receipt_sha256=digest(probe_receipt),project_archive_sha256=source['archiveSHA256'])
            require(build_provenance.source_record(SOURCE)==source and baseline_inventory()==before,'artifact preparation changed source or lab inventory')
            prep_guard();plan.read_inputs(inputs.verify_prepared(INPUT));prep_guard();boundary.ensure_guest_free_space(path=WORK,minimum_bytes=START_MIN)
            auth=WORK/'authorization.json';consumed=WORK/'authorization.json.consumed'
            plan.verify_static()
            checked, auth_doc, policy=plan.check_available()
            limit=alarm_budget(policy,auth_doc)
            write(WORK/'boundary-verification.json',checked)
            write(WORK/'campaign-availability.json',attempt_budget.verify_available_attempt(authorization_path=auth,run_id=runid,profile=PROFILE,workspace_path=WORK))
            with events.span("STEP", phase="run", step_id="K8S.RESERVATION"):
                reservation=attempt_budget.reserve_attempt(authorization_path=auth,run_id=runid,profile=PROFILE,workspace_path=WORK)
            result['attemptReserved']=True;write(WORK/'attempt-reservation.json',reservation)
            os.link(auth,consumed,follow_symlinks=False);auth.unlink()
            require(digest(consumed)==plan.doc['authorizationSHA256'],'consumed authorization differs from owner pin')
            guard=runtime.ReservedRunGuard(authorization=consumed,baseline=plan.baseline,verification=plan.verification,workspace=WORK,run_identity=runid)
            binding=guard.cleanup_attestation(source['archiveSHA256'])
            require(binding['authorizationSHA256']==plan.doc['authorizationSHA256'] and
                    binding['baselineSHA256']==plan.doc['executionBoundaryBaselineSHA256'] and
                    binding['verificationSHA256']==plan.doc['independentGuestVerificationSHA256'],
                    'reserved binding differs from independent plan pins')
            reserved=binding['reservation']
            require(all(reserved[k]==reservation[k] for k in ('runID','profile','scope','reservedAt')) and
                    reservation['maxAttempts']==reservation['consumedAttempts']==1 and reservation['remainingAttempts']==0,
                    'D39 reserved attempt differs from ledger')
            print('D39 one attempt reserved; D40 verified; final acceptance deferred until replay',flush=True)
            os.environ.update(EVPN_OVN_IMAGE=ref,EVPN_OVN_IMAGE_ID=image_id,EVPN_OVN_RECEIPT_PATH=str(receipt_path),EVPN_OVN_RECEIPT_SHA256=digest(receipt_path),EVPN_INVENTORY_EVIDENCE_ROOT=str(WORK))
            # Import only now: legacy module reads explicit image environment on import.
            import operator_secondary_cni as old
            runner=old.OperatorInventoryType2(INPUT/'ctr',inputs.KIND.binary_sha256,INPUT/'gobgpd',inputs.PROVIDER.binary_sha256)
            result['evidenceDirectory']=str(runner.directory)
            clean=cleanup.LabCleanup(guard=guard,cleanup_guard=guard.cleanup_guard,command=command,lab=lab,runner=runner,persist=lambda name,value:write(WORK/name,value),independent_source_sha256=source['archiveSHA256'])
            require(clean.binding==binding,'cleanup binding differs from verified campaign')
            signal.alarm(limit)
            try:
                runtime_stage('initialize owned topology',runner.initialize)
                runtime_stage('build run-specific agent and operator image',runner.build)
                # Explicit Kubernetes-specific artifact manifest: the standalone
                # verifier requires a different GoBGP CLI, unused here. Do not
                # pretend these records are standalone or final acceptance receipts.
                directory=Path(runner.directory)
                initial=runtime.private_json(directory/'source-build-provenance.json')
                derived_name='derived-image-'+hashlib.sha256(runner.image.encode()).hexdigest()[:16]+'.json'
                derived=runtime.private_json(directory/derived_name)
                require(initial['source']==derived['source']==source and initial['ovnBuild']==receipt and initial['ovnReceiptSHA256']==digest(receipt_path) and derived['reference']==runner.image and derived['imageID']==runner.image_id,'run build provenance differs')
                verified={}
                for name,sha in derived['contextSHA256'].items():
                    path=directory/'build'/name
                    require(path.resolve()==path and path.is_relative_to(directory/'build') and path.is_file() and digest(path)==sha,'build context changed: '+name)
                    verified[name]=sha
                require({'evpn-node-agent','evpn-cni','type2rib','peerpidfd-probe','operator','core-resources.yaml','Dockerfile'}<=set(verified),'run build context incomplete')
                actual=json.loads(command('docker','image','inspect',runner.image,ref).stdout)
                require(len(actual)==2 and actual[0]['Id']==runner.image_id and actual[1]['Id']==image_id and actual[0]['RootFS']['Layers'][:len(actual[1]['RootFS']['Layers'])]==actual[1]['RootFS']['Layers'],'derived image lineage differs')
                require(build_provenance.source_record(SOURCE)==source,'source changed after build')
                guard();plan.read_inputs(inputs.verify_prepared(INPUT));guard()
                manifest={'schema':'kubernetes-artifact-input-v1','source':{'root':str(SOURCE),**source},'ovn':{'reference':ref,'id':image_id,'receipt':str(receipt_path),'receiptSHA256':digest(receipt_path)},
                          'frr':{'reference':inputs.FRR.reference,'id':inputs.FRR.image_id},'provider':{'reference':inputs.PROVIDER.reference,'sha256':inputs.PROVIDER.binary_sha256},
                          'nodeAgent':{'path':str(directory/'build/evpn-node-agent'),'sha256':verified['evpn-node-agent']},'derivedImage':{'reference':runner.image,'id':runner.image_id,'receiptSHA256':digest(directory/derived_name)},
                          'sbdbProbe':{'path':str(probe_bin),'sha256':probe.digest,'receiptSHA256':digest(probe_receipt)}}
                write(directory/'artifacts-input.manifest.json',manifest)
                write(directory/'artifacts-verification-record.json',{'schema':'kubernetes-local-artifact-verification-v1','kind':'local-input-check-not-runtime-identity','source':source,'manifestSHA256':digest(directory/'artifacts-input.manifest.json'),'pinnedInputs':pinned,'verifiedBuildContext':verified,'derivedImageID':runner.image_id,'ovnImageID':image_id,'status':'VERIFIED_LOCAL_INPUTS'})
                verified_build_hashes=finalization.build_hashes(directory,WORK)
                image_results=None;requested=[]
                images={ref:image_id,runner.image:runner.image_id}
                def verify_nodes(cluster,nodes):
                    guard();clean.verify_kind();require(cluster==runner.cluster and set(nodes)=={runner.cluster+'-control-plane',*runner.workers},'unexpected image targets')
                def load(reference,identity,cluster,nodes):
                    nonlocal image_results
                    verify_nodes(cluster,nodes);require(images.get(reference)==identity and reference not in requested,'unexpected or repeated image load')
                    if image_results is None:
                        require(reference==ref,'unexpected initial image load');image_results=bundle_loader(WORK,ovn_image,images,cluster,nodes,guard,verify_nodes,inputs.KIND.binary_sha256)
                    requested.append(reference);return image_results[reference]
                runtime_stage('Kind + Multus + secondary OVN provisioning',runner.provision,after_up=clean.record_kind,image_loader=load)
                require(requested==[ref,runner.image],'incomplete image load')
                transport,case,workloads=runtime_stage('guarded Kubernetes setup',runtime.complete_provisioning,runner,guard=guard,lab=lab,kind_guard=clean.verify_kind,probe=probe,run_identity=runid)
                with transport.guarded_setup():
                    for node in runner.workers:
                        runtime_stage('external Type-2 import '+node,runner.await_external_import,node,runner.inventory_identities[node],case.expected['installationUID'],runner.inventory_rendered['workers'][node]['vtep'])
                    runtime_stage('Kindnet before workloads',runner.verify_primary,'primary-before-v2.json')
                result['executionStatus']='STARTED'
                execution,seal=runtime_stage('unified V2 executable cases',workflow.execute_cases,transport,case,workloads,prepare_finalization=True)
                result['executionStatus']=execution.get('executionStatus','INCOMPLETE')
                with transport.guarded_setup():
                    runtime_stage('Kindnet after executable cases',runner.verify_primary,'primary-after-v2.json')
                require(execution.get('executionStatus')==workflow.EXECUTE_STATUS and guard.cleanup_attestation(source['archiveSHA256'])==binding,
                        'functional execution or reserved binding differs')
                anchor=runtime_stage('seal independent setup and functional evidence before teardown',finalization.collect_anchor,
                    directory,WORK,seal=seal,binding=binding,ownership=clean.ownership_receipt,
                    host_before=runner.host_dataplane_before,primary_before=runner.primary_before,
                    reservation=reserved,source_sha256=source['archiveSHA256'],verified_build_hashes=verified_build_hashes)
                write(WORK/finalization.ANCHOR,anchor);anchor_sha=digest(WORK/finalization.ANCHOR)
                events.emit('V2.EVIDENCE.SEALED',phase='execute',stage='anchor',status='RETURNED')
                print('V2_FINALIZATION_ANCHOR='+json.dumps({'runIdentity':runid,'sha256':anchor_sha},sort_keys=True),flush=True)
            except BaseException as e:
                if result['executionStatus']=='STARTED':result['executionStatus']='INCOMPLETE'
                result['errors'].append(type(e).__name__+': '+str(e)[:8000]);print(traceback.format_exc(),flush=True)
            finally:
                signal.alarm(0)
                # No additional attempt or name-based cleanup. If the receipt
                # was not established or changed, preserve resources for owner review.
                try:
                    signal.alarm(14*60)
                    with events.span('CLEANUP',phase='cleanup') as event:
                        outcome=clean.cleanup();result['cleanup']=outcome['status']
                        event['status']='PASS' if outcome['status']=='PASS_DOCKER_KIND_INVENTORY' else 'INCOMPLETE'
                except BaseException as e:
                    result['cleanup']='INCOMPLETE';result['errors'].append('cleanup: '+str(e)[:8000]);print(traceback.format_exc(),flush=True)
                finally:signal.alarm(0)
                if runner is not None:
                    path=runner.directory/'suite-evidence-v1.json'
                    if path.is_file() and not path.is_symlink():
                        suite=json.loads(path.read_text())
                        result['contracts']=[{'id':item.get('id'),'engineStatus':item.get('status'),'status':('NOT_EVALUATED' if item.get('id') in ('TSV2-C010','TSV2-C011') else item.get('status')),'error':item.get('error')} for item in suite.get('contracts',[])]
                        result['deferredIndependentContracts']=['TSV2-C010','TSV2-C011']
                # No status-only promotion. Keep the sealed execution suite intact.
                if not result['errors'] and anchor is not None and outcome is not None:
                    try:
                        signal.alarm(120)
                        post_seal=stage('seal actual cleanup witnesses',finalization.collect_cleanup_seal,
                            directory,WORK,anchor=anchor,anchor_sha256=anchor_sha,
                            pre=clean.pre_destroy,post=clean.post_destroy,outcome=outcome)
                        write(WORK/finalization.CLEANUP_SEAL,post_seal);cleanup_sha=digest(WORK/finalization.CLEANUP_SEAL)
                        events.emit('V2.EVIDENCE.SEALED',phase='cleanup',stage='cleanup-seal',status='RETURNED')
                        print('V2_FINALIZATION_CLEANUP='+json.dumps({'runIdentity':runid,'sha256':cleanup_sha},sort_keys=True),flush=True)
                        with events.span('ACCEPTANCE',phase='verify') as event:
                            verdict=stage('independent post-teardown replay',SuiteRunner().validate_kubernetes_finalization,
                                evidence_dir=WORK,anchor_sha256=anchor_sha,cleanup_sha256=cleanup_sha)
                            require(verdict['finalAcceptance']=='PASS' and verdict['runIdentity']==runid and len(verdict['contracts'])==17,
                                    'independent finalization did not pass')
                            write(WORK/finalization.FINAL,verdict)
                            event['status']=acceptance_status(verdict)
                        statuses={x['id']:x for x in verdict['contracts']}
                        for item in result['contracts']:
                            item['status']=statuses[item['id']]['status'];item['error']=statuses[item['id']]['error']
                        result['deferredIndependentContracts']=[]
                        result['independentCleanup']=verdict['cleanupStatus']
                        result['finalization']={'anchorSHA256':anchor_sha,'cleanupSealSHA256':cleanup_sha,'reportSHA256':digest(WORK/finalization.FINAL)}
                        result['finalAcceptance']='PASS'
                    except BaseException as e:
                        result['errors'].append('finalization: '+str(e)[:8000]);print(traceback.format_exc(),flush=True)
                    finally:signal.alarm(0)
    except BaseException as e:
        result['errors'].append(type(e).__name__+': '+str(e)[:8000]);print(traceback.format_exc(),flush=True)
    finally:
        signal.alarm(0);write(WORK/'v2-live-result.json',result);print('V2_LIVE_RESULT='+json.dumps(result,sort_keys=True),flush=True)
    # The owner collector must independently replay exported evidence as well.
    return 0 if not result['errors'] and result['cleanup']=='PASS_DOCKER_KIND_INVENTORY' and result['finalAcceptance']=='PASS' else 1


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--plan',required=True)
    parser.add_argument('--plan-sha256',required=True)
    args=parser.parse_args(argv)
    try:
        plan=Plan.load(args.plan,args.plan_sha256,SOURCE_ROOT)
        return run(plan)
    except (Exception,KeyboardInterrupt) as error:
        print('KUBERNETES_QUALIFICATION_FAILED: '+str(error),file=sys.stderr,flush=True)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
