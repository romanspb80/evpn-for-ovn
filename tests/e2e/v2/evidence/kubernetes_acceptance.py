"""Read-only Kubernetes functional replay for the future cleanup-time finalizer.

The caller supplies setup identities and a manifest pinned before teardown;
this module deliberately does not derive trust from the result under review.
It neither grants authorization nor emits final acceptance.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from core import suite_cases as core, suite_execution
from evidence import kubernetes_forwarding as forwarding, kubernetes_cleanup as cleanup
from profiles.kubernetes_multi_vtep.lifecycle import verify_route_bindings
from core.suite_runner import SuiteRunner, _required_evidence_for_contract
from infrastructure.standalone_runtime import parse_frr_evpn_rib
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.speaker import validate_speaker_receipt

FINAL_IDS = {'TSV2-C010', 'TSV2-C011'}
SPEAKER_FILE = re.compile(r'k8s-speaker-(\d{4})-(neighbor|rib|frr)\.json\Z')
PHASES = ('baseline', 'active', 'lifecycle-before', 'lifecycle-withdrawn',
          'lifecycle-restored', 'recovery-active')


def _raw(directory, name):
    p.require(isinstance(name, str) and Path(name).name == name and name not in ('.','..'),
              'unsafe replay artifact name')
    path = directory / name
    p.require(path.resolve() == path, 'noncanonical replay artifact')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                  not info.st_mode & 0o022 and 0 < info.st_size <= 32*1024**2,
                  'unsafe replay artifact')
        raw = stream.read(32*1024**2+1)
    p.require(len(raw) == info.st_size, 'replay artifact size changed: '+name)
    return raw

def _read(directory, name, digest):
    p.token(digest, r'[0-9a-f]{64}', 'independent replay digest')
    raw=_raw(directory,name)
    p.require(hashlib.sha256(raw).hexdigest()==digest,'replay artifact digest mismatch: '+name)
    return raw


def _object(raw):
    def unique(pairs):
        value = {}
        for k,v in pairs:
            p.require(k not in value, 'duplicate replay JSON key')
            value[k] = v
        return value
    value = json.loads(raw, object_pairs_hook=unique)
    p.require(isinstance(value, dict), 'replay JSON object required')
    return value


def setup_pins(*, expected, rendered, helper_sha256, external_id, run_identity):
    """Called from verified setup, never with a provider inferred from RPC status."""
    p.validate_deployment_identity(expected, run_identity=run_identity)
    workers = expected['workers']
    p.require(set(rendered['workers']) == {w['name'] for w in workers}, 'provider pin membership differs')
    providers = {}
    for w in workers:
        provider = rendered['workers'][w['name']]['provider.json']
        p.require(provider['mode']=='standalone', 'unexpected provider pin mode')
        c = provider['standalone']
        p.require(c['nodeUID']==w['nodeUID'] and c['routerID']==w['vtep'] and
                  c['installationUID']==expected['installationUID'], 'provider pin identity differs')
        providers[w['name']] = deepcopy(c)
    return {'runIdentity':run_identity, 'deployment':deepcopy(expected), 'providers':providers,
            'helperSHA256':p.token(helper_sha256,r'[0-9a-f]{64}','helper pin'),
            'externalID':p.token(external_id,r'[0-9a-f]{64}','FRR pin')}


def replay_speakers(*, read_json, receipt_names, pins, observations, recovery):
    """Re-decode every ordered raw RPC and re-run the common route assertions."""
    run = pins['runIdentity']; expected = pins['deployment']
    p.validate_deployment_identity(expected, run_identity=run)
    workers = dict(zip(('speaker-a','speaker-b'), expected['workers']))
    p.require(set(pins['providers']) == {w['name'] for w in workers.values()}, 'speaker pin membership differs')
    names = sorted(receipt_names)
    p.require(len(names)==32 and len(set(names))==32 and all(
        SPEAKER_FILE.fullmatch(n) and int(SPEAKER_FILE.fullmatch(n)[1])==i
        for i,n in enumerate(names,1)), 'incomplete or ambiguous speaker query sequence')
    p.require(set(observations)==set(PHASES), 'incomplete control-plane phases')
    pos = 0; identities = {}; extra = []

    def take(mode, label, key=None):
        nonlocal pos
        name = names[pos]; pos += 1
        p.require(SPEAKER_FILE.fullmatch(name)[2]==mode,'unexpected speaker query mode')
        raw = read_json(name)
        if mode=='frr':
            p.require(raw['schema']=='kubernetes-owned-frr-query-v1' and raw['runIdentity']==run and
                      raw['containerID']==pins['externalID'] and raw['label']==label and
                      type(raw['startUnixNS']) is int and type(raw['endUnixNS']) is int and
                      0 < raw['startUnixNS'] <= raw['endUnixNS'], 'FRR query identity differs')
            return parse_frr_evpn_rib(json.dumps(raw['response']))
        w=workers[key]
        value=validate_speaker_receipt(raw,worker=w,installation=expected['installationUID'],
              config=pins['providers'][w['name']],run_identity=run,helper_sha256=pins['helperSHA256'],
              mode=mode,label=label)
        identity=raw['before']
        p.require(identities.setdefault(key,identity)==identity,'speaker process changed across phases')
        return value

    for label in PHASES:
        target=observations[label]
        if label=='recovery-active':
            for k in ('speakerBefore','speakerAfter'):
                session=take('neighbor','neighbor','speaker-a')
                state={'peer':session['peer'], 'sessionReady':str(session['sessionState']).upper() in
                       ('6','SESSION_STATE_ESTABLISHED'), 'evpnFamilyReady':session['evpnFamilyReady']}
                p.require(state==recovery[k], 'recovery speaker witness differs: '+k)
                extra.append(k)
        phase='baseline' if label=='baseline' else 'withdrawn' if label=='lifecycle-withdrawn' else 'active'
        adapter=core.ControlPlaneObservationAdapter(
            lambda key,peer:take('neighbor','neighbor',key),
            lambda key,observed_label:take('rib',observed_label,key),
            lambda observed_label:take('frr',observed_label),
            lambda key:deepcopy(target['importStatusBySpeaker'][key]),
            lambda name,value:None)
        # Import-status observations come from the pinned phase file. The raw
        # RPCs, session readiness and route checks are independently re-decoded.
        actual=core.execute_common_control_plane_test(label=label,phase=phase,
                  profile=p.build_control_plane_profile(),adapter=adapter)
        projected={k:v for k,v in target.items() if k!='routeAbsenceChecks'}
        p.require(actual==projected,'control-plane projection differs: '+label)
    p.require(pos==len(names), 'unconsumed speaker evidence')
    return {'phases':list(PHASES),'speakerQueries':pos,'recoverySpeakerWitnesses':extra}


def collect_functional_hashes(directory):
    """Seal required originals immediately after successful functional execution.

    Call under the live guard in the owned private workspace; retain returned
    pins outside the mutable result. This is not a historical trust bootstrap.
    """
    directory=Path(directory)
    p.require(directory.is_absolute() and directory.resolve()==directory,'noncanonical replay directory')
    suite=_object(_raw(directory,'suite-evidence-v1.json'))
    result=_object(_raw(directory,'k8s-result.json'))
    names={'suite-evidence-v1.json','artifacts-input.manifest.json','artifacts-verification-record.json',
           p.DEPLOYMENT_ARTIFACT,'k8s-survivor-before-del.json'}
    for item in suite['contracts']:
        if item['id'] not in FINAL_IDS:
            p.require(item['status']=='PASSED','cannot seal incomplete functional execution')
            names.update(item['evidence'])
    names.update(label+'-control-plane.json' for label in PHASES)
    names.update('k8s-lifecycle-control-'+phase+'.json' for phase in ('before','withdrawn','restored'))
    before=_object(_raw(directory,'k8s-survivor-before-del.json'))
    names.update(forwarding.phase_artifact_names(before,label='lifecycle-before'))
    names.update(x.name for x in directory.iterdir() if SPEAKER_FILE.fullmatch(x.name))
    p.require(len([n for n in names if SPEAKER_FILE.fullmatch(n)])==32,'incomplete speaker collection')
    p.require('k8s-result.json' not in names,'cannot seal mutable result as independent evidence')
    hashes={name:hashlib.sha256(_raw(directory,name)).hexdigest() for name in sorted(names)}
    metadata=result['suiteEvidence']; index=metadata['evidenceArtifacts']
    p.require(metadata['suiteEvidenceSHA256']==hashes['suite-evidence-v1.json'] and
              all(v['status']=='present' and hashes.get(n)==v['sha256'] for n,v in index.items()),
              'functional collection differs from original result index')
    return hashes


def replay_functional(directory, *, pins, hashes, expected_source_snapshot, expected_artifact_identity):
    """Validate all 15 functional cases, independently of C010/C011 markers.

    hashes must be anchored by the caller at live collection, not reconstructed
    from the mutable result. Historical 014D Kubernetes Multi-VTEP run 5 archives are diagnostic only.
    """
    directory=Path(directory)
    p.require(directory.is_absolute() and directory.resolve()==directory,'noncanonical replay directory')
    run=pins['runIdentity']
    def read(name):
        p.require(name in hashes,'missing independent artifact digest: '+name)
        return _object(_read(directory,name,hashes[name]))
    p.require(read(p.DEPLOYMENT_ARTIFACT)==pins['deployment'],'deployment differs from setup pin')
    suite=read('suite-evidence-v1.json')
    p.require(suite['schema']=='evpn-unified-suite-evidence-v1' and suite['schemaVersion']==1 and
              suite['deploymentProfile']==p.PROFILE_ID and suite['runIdentity']==run and
              suite['executionPhase']=='EXECUTE' and suite['execute'] is True,'functional suite identity differs')
    source,artifact=suite_execution.collect_expected_identity_snapshots(evidence_dir=directory,run_identity=run)
    p.require(source==expected_source_snapshot==suite['sourceSnapshot'] and
              artifact==expected_artifact_identity==suite['artifactIdentity'], 'functional source or artifact pin differs')
    for name in ('artifacts-input.manifest.json','artifacts-verification-record.json'):
        read(name)
    runner=SuiteRunner(); resolved=runner.resolve(p.PROFILE_ID)
    catalog={c.id:c for c in resolved}; ids=list(catalog)
    p.require(suite['resolvedContractIDs']==ids,'functional contract catalog differs')
    outcomes=suite['contracts']
    p.require(len(outcomes)==len(ids) and set(x['id'] for x in outcomes)==set(ids),'duplicate or missing contract outcome')
    by_id={x['id']:x for x in outcomes}; by_case={}; checked=[]
    # Hash every independently indexed artifact before the semantic readers
    # reopen it, and again afterwards. The finalizer must ensure a private,
    # nonconcurrently writable directory throughout replay.
    for name,digest in hashes.items(): _read(directory,name,digest)
    for cid in ids:
        item=by_id[cid]; contract=catalog[cid]
        p.require(item['caseID']==contract.case_id,'functional case identity differs')
        if cid in FINAL_IDS: continue
        p.require(item['status']=='PASSED' and item['error']=='' and item['observations'], 'functional case not passed: '+cid)
        names=item['evidence']
        p.require(isinstance(names,list) and _required_evidence_for_contract(contract,p.PROFILE_ID)<=set(names) and
                  set(names)<=set(hashes),'functional case artifacts incomplete: '+cid)
        payload=item['observations']
        start=cleanup._time(item['startedAt']); end=cleanup._time(item['finishedAt'])
        p.require(start<=end<=cleanup._time(suite['generatedAt']),'functional case time order differs')
        if contract.case_id=='case-dataplane-forwarding':
            required=set(forwarding.phase_artifact_names(payload,label='baseline'))|{'active-owned-state.json','active-control-plane.json','baseline-dataplane.json'}
        elif contract.case_id=='case-lifecycle':
            required=set(core.lifecycle_artifact_names(payload,profile_id=p.PROFILE_ID))
        elif contract.case_id=='case-recovery':
            required=set(core.recovery_artifact_names(payload,profile_id=p.PROFILE_ID))
        else:
            required=set()
        p.require(required<=set(names),'functional case lacks required raw artifacts: '+cid)
        prior=by_case.setdefault(contract.case_id,(payload,names))
        p.require(prior==(payload,names),'equivalent functional outcomes differ: '+cid)
        runner._validate_contract_semantics(contract_id=cid,observations=payload,profile_id=p.PROFILE_ID,
              evidence_phase='EXECUTE',run_identity=run,evidence_dir=directory)
        checked.append(cid)
    cp=by_id['TSV2-C001']['observations']; lifecycle=by_id['TSV2-C007']['observations']; recovery=by_id['TSV2-C104']['observations']
    observations={'baseline':cp['baseline'],'active':cp['active'],
                  **{'lifecycle-'+k:v for k,v in lifecycle['controlPlaneByPhase'].items()},
                  'recovery-active':recovery['controlPlaneAfter']}
    for label,value in observations.items():
        name=('k8s-lifecycle-control-'+label.removeprefix('lifecycle-')+'.json'
              if label.startswith('lifecycle-') else label+'-control-plane.json')
        p.require(read(name)==value,'persisted control-plane observation differs: '+label)
    # Keep the unprojected common observation distinct from lifecycle's
    # additional route-absence assertions, and rerun those against receipts.
    for phase in ('before','withdrawn','restored'):
        value=observations['lifecycle-'+phase]
        p.require(read('lifecycle-'+phase+'-control-plane.json')=={
            k:v for k,v in value.items() if k!='routeAbsenceChecks'}, 'raw lifecycle projection differs')
        p.require(verify_route_bindings(value,lifecycle['routeReceiptsByPhase'][phase],
                  withdrawn=phase=='withdrawn')==value['routeAbsenceChecks'], 'lifecycle route binding differs')
    verify_route_bindings(recovery['controlPlaneAfter'],lifecycle['routeReceiptsByPhase']['restored'],withdrawn=False)
    dataplane=by_id['TSV2-C004']['observations']
    p.require(read('active-owned-state.json')==dataplane['ownedState'] and
              dataplane['activeControlPlane']==cp['active'],'active owned/control plane projection differs')
    before=read('k8s-survivor-before-del.json')
    p.require(set(forwarding.phase_artifact_names(before,label='lifecycle-before'))<=set(hashes),
              'missing independently pinned pre-DEL artifacts')
    forwarding.validate_phase(before,evidence_dir=directory,run_identity=run,label='lifecycle-before')
    receipt_names=[n for n in hashes if SPEAKER_FILE.fullmatch(n)]
    speakers=replay_speakers(read_json=read,receipt_names=receipt_names,pins=pins,observations=observations,recovery=recovery)
    for name,digest in hashes.items(): _read(directory,name,digest)
    return {'functionalContracts':checked,'speakerReplay':speakers,'finalAcceptance':'INCOMPLETE'}


def replay_for_finalization(directory, *, pins, hashes, expected_source_snapshot, expected_artifact_identity,
                            cleanup_directory, binding, ownership, host_before):
    """Join independent functional and cleanup replays, without publishing a verdict.

    All arguments are independently held collection/setup expectations. The next
    integration must persist those pins and bind them to the verified D39/D40
    records before using this result to finalize the shared suite.
    """
    run=pins['runIdentity']; deployment=pins['deployment']
    p.require(binding['runIdentity']==run and
              binding['sourceSHA256']==expected_source_snapshot['sourceIdentity']['sourceArchiveSHA256'],
              'functional/cleanup source or run differs')
    lab=ownership['labIdentity']; containers=ownership['resources']['containers']
    p.require(ownership['imageIdentity']['owner']==deployment['owner'] and
              {w['name'] for w in deployment['workers']}==set(lab['kind_nodes'])-{lab['cluster']+'-control-plane'} and
              containers[lab['cluster']+'-frr']==pins['externalID'] and
              ownership['imageIdentity']['reference']==deployment['agentImage'], 'functional/cleanup ownership differs')
    functional=replay_functional(directory,pins=pins,hashes=hashes,
        expected_source_snapshot=expected_source_snapshot,expected_artifact_identity=expected_artifact_identity)
    observed=cleanup.replay(cleanup_directory,binding=binding,ownership=ownership,host_before=host_before)
    suite=_object(_read(Path(directory),'suite-evidence-v1.json',hashes['suite-evidence-v1.json']))
    pre=cleanup._read(Path(cleanup_directory)/cleanup.PRE)
    p.require(cleanup._time(binding['reservation']['reservedAt'])<=cleanup._time(suite['generatedAt'])<=
              cleanup._time(pre['observedAt']), 'functional suite does not precede teardown')
    return {**functional,'independentCleanup':observed,'eligibleForFinalization':True}
