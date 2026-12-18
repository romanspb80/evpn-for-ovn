"""Post-teardown finalization for the Kubernetes profile.

Two digests must be retained by the independently guarded collector: an anchor
before teardown and a cleanup seal after teardown. Replay never derives trust
from the mutable result, never writes evidence and never authorizes commands.
The original execution suite remains immutable, with C010/C011 deferred.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import stat
import os

from core.suite_runner import SuiteRunner
from evidence import kubernetes_acceptance as a, kubernetes_cleanup as c
from profiles.kubernetes_multi_vtep import profile as p
from infrastructure import kubernetes_inputs as inputs

ANCHOR = 'k8s-finalization-anchor.json'
CLEANUP_SEAL = 'k8s-finalization-cleanup-seal.json'
FINAL = 'k8s-final-acceptance.json'
PRIMARY = ('primary-before.json','primary-before-v2.json','primary-after-v2.json')
HOST = ('host-primary-before.json','host-primary-after-experiment.json')
CLEANUP_FILES = (c.BINDING,'k8s-cleanup-ownership.json','k8s-inventory-before.json',
                 c.PRE,c.POST,'k8s-inventory-after.json','k8s-cleanup-observation.json')
SETUP_FILES = ('k8s-functional-setup-pins.json','k8s-functional-seal.json',*PRIMARY,HOST[0])
BUILD_ROOT = ('source-provenance.json','ovn-build-receipt.json','sbdb-probe-receipt.json')


def _dir(path):
    path=Path(path)
    p.require(path.is_absolute() and path.resolve()==path and path.is_dir(), 'noncanonical finalization directory')
    info=path.lstat()
    p.require(stat.S_ISDIR(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode&0o022,
              'unsafe finalization directory')
    return path


def _json(directory,name):
    return a._object(a._raw(directory,name))


def _digest(directory,name):
    return hashlib.sha256(a._raw(directory,name)).hexdigest()


def _hashes(directory,names):
    return {name:_digest(directory,name) for name in sorted(names)}


def _check(directory,hashes,names):
    p.require(set(hashes)==set(names),'finalization evidence index differs')
    for name,digest in hashes.items(): a._read(directory,name,digest)


def _primary(before,after,workers):
    """Pure replay of the Kindnet preservation contract (no runtime import)."""
    p.require(set(before)==set(after)==set(workers),'primary worker membership differs')
    for node in workers:
        initial,current=before[node],after[node]
        p.require(initial['node']==current['node']==node and
                  initial['kindnet']==current['kindnet'] and initial['cni_config_sha256']==current['cni_config_sha256'],
                  'primary Kindnet or CNI identity differs')
        p.require(bool(initial['links']) and all(current['links'].get(n)==v for n,v in initial['links'].items()),
                  'primary worker links differ')
        for name,addresses in initial['addresses'].items():
            p.require(name in current['addresses'] and all(row in current['addresses'][name] for row in addresses),
                      'primary worker addresses differ')
        p.require(all(row in current['routes'] for row in initial['routes']), 'primary worker routes differ')


def _build_names(directory):
    manifest=_json(directory,'artifacts-input.manifest.json')
    reference=manifest['derivedImage']['reference']
    derived='derived-image-'+hashlib.sha256(reference.encode()).hexdigest()[:16]+'.json'
    return ('artifacts-input.manifest.json','artifacts-verification-record.json','source-build-provenance.json',derived)


def build_hashes(directory,root):
    """Record verified build inputs at setup, before workload mutation."""
    return {'directory':_hashes(directory,_build_names(directory)),'root':_hashes(root,BUILD_ROOT)}


def _build(directory,root,build,seal,binding,ownership):
    names=_build_names(directory)
    _check(directory,build['directory'],names);_check(root,build['root'],BUILD_ROOT)
    manifest,verification,initial,derived=(_json(directory,name) for name in names)
    source=verification['source']; source_sha=binding['sourceSHA256']
    p.require(manifest['schema']=='kubernetes-artifact-input-v1' and
              verification['schema']=='kubernetes-local-artifact-verification-v1' and
              verification['status']=='VERIFIED_LOCAL_INPUTS' and
              verification['manifestSHA256']==build['directory'][names[0]] and
              source['archiveSHA256']==source_sha==seal['sourceSnapshot']['sourceIdentity']['sourceArchiveSHA256'] and
              initial['source']==derived['source']==source and
              {k:v for k,v in manifest['source'].items() if k!='root'}==source,
              'verified source or build input identity differs')
    provenance=_json(root,'source-provenance.json')
    p.require(all(source.get(k)==v for k,v in provenance.items()),'source provenance receipt differs')
    ovn=_json(root,'ovn-build-receipt.json');probe=_json(root,'sbdb-probe-receipt.json')
    p.require(ovn==initial['ovnBuild'] and ovn['projectArchiveSHA256']==source_sha and
              manifest['ovn']['id']==ovn['imageID']==verification['ovnImageID'] and
              manifest['ovn']['reference']==ovn['reference'] and
              manifest['ovn']['receiptSHA256']==initial['ovnReceiptSHA256']==build['root']['ovn-build-receipt.json'] and
              manifest['sbdbProbe']['receiptSHA256']==build['root']['sbdb-probe-receipt.json'] and
              probe['projectArchiveSHA256']==source_sha and probe['binarySHA256']==manifest['sbdbProbe']['sha256'],
              'OVN or SBDB build receipt differs')
    pinned=verification['pinnedInputs']
    p.require(manifest['frr']=={'id':inputs.FRR.image_id,'reference':inputs.FRR.reference} and
              manifest['provider']=={'reference':inputs.PROVIDER.reference,'sha256':inputs.PROVIDER.binary_sha256} and
              pinned['ovnImageID']==inputs.OVN_ID and pinned['multus']=={'url':inputs.MULTUS_URL,'sha256':inputs.MULTUS_SHA256},
              'pinned infrastructure inputs differ')
    for key,pin in (('kind',inputs.KIND),('provider',inputs.PROVIDER),('frr',inputs.FRR)):
        image_pin=pinned['images'][key]
        p.require(image_pin['imageID']==pin.image_id and image_pin['reference']==pin.reference and
                  image_pin['os']=='linux' and image_pin['architecture']=='amd64','pinned image differs: '+key)
    for key,pin in (('ctr',inputs.KIND),('gobgpd',inputs.PROVIDER)):
        binary=pinned['binaries'][key]
        p.require(binary=={'sha256':pin.binary_sha256,'sourceImageID':pin.image_id,'sourcePath':pin.binary},
                  'pinned runtime executable differs: '+key)
    context=verification['verifiedBuildContext'];image=ownership['imageIdentity']
    p.require(manifest['derivedImage']['receiptSHA256']==build['directory'][names[3]] and
              manifest['derivedImage']['id']==verification['derivedImageID']==derived['imageID']==image['id'] and
              manifest['derivedImage']['reference']==derived['reference']==image['reference'] and
              derived['buildArgs']=={'RUNTIME_IMAGE':ovn['imageID']} and
              context==derived['contextSHA256'] and derived['dockerfile']['sha256']==context['Dockerfile'] and
              context['type2rib']==seal['pins']['helperSHA256'] and
              context['evpn-node-agent']==manifest['nodeAgent']['sha256'], 'derived image or helper pin differs')
    for name in names[:2]:p.require(seal['hashes'][name]==build['directory'][name], 'sealed build inputs differ')


def collect_anchor(directory, cleanup_directory, *, seal, binding, ownership, host_before, primary_before,
                   reservation, source_sha256, verified_build_hashes):
    """Called in the same guarded run, before teardown; expectations held in memory."""
    directory=_dir(directory); root=_dir(cleanup_directory)
    p.require(directory.parent==root and directory.name==Path(ownership['directory']).name,
              'finalization directory ownership differs')
    p.require(binding['reservation']==reservation and binding['sourceSHA256']==source_sha256 and
              seal['sourceSnapshot']['sourceIdentity']['sourceArchiveSHA256']==source_sha256,
              'finalization source or reservation differs')
    _build(directory,root,verified_build_hashes,seal,binding,ownership)
    c._binding(binding);c._ownership(ownership)
    p.require(_json(root,c.BINDING)==binding and _json(root,'k8s-cleanup-ownership.json')==ownership,
              'cleanup setup records differ')
    p.require(_json(directory,'k8s-functional-seal.json')==seal and
              _json(directory,'k8s-functional-setup-pins.json')=={k:seal[k] for k in ('pins','sourceSnapshot','artifactIdentity')},
              'functional setup or seal differs')
    p.require(_json(directory,HOST[0])==host_before and _json(directory,PRIMARY[0])==primary_before,
              'host or primary setup records differ')
    workers=[w['name'] for w in seal['pins']['deployment']['workers']]
    for name in PRIMARY[1:]:_primary(primary_before,_json(directory,name),workers)
    for name,sha in seal['hashes'].items():a._read(directory,name,sha)
    return {'schema':'kubernetes-finalization-anchor-v1','runIdentity':binding['runIdentity'],
            'evidenceDirectory':directory.name,'seal':deepcopy(seal),'binding':deepcopy(binding),
            'ownership':deepcopy(ownership),'hostBefore':deepcopy(host_before),
            'setupHashes':_hashes(directory,SETUP_FILES),'buildHashes':deepcopy(verified_build_hashes),
            'cleanupSetupHashes':_hashes(root,(c.BINDING,'k8s-cleanup-ownership.json','k8s-inventory-before.json'))}


def collect_cleanup_seal(directory, cleanup_directory, *, anchor, anchor_sha256, pre, post, outcome):
    """Called after teardown using observations held by the live collector."""
    directory=_dir(directory);root=_dir(cleanup_directory)
    p.require(a._object(a._read(root,ANCHOR,anchor_sha256))==anchor,'pre-teardown anchor changed')
    p.require(_json(root,c.PRE)==pre and _json(root,c.POST)==post and
              _json(root,'k8s-cleanup-observation.json')==outcome=={'status':'PASS_DOCKER_KIND_INVENTORY','errors':[]},
              'actual cleanup observations differ')
    p.require(_json(directory,HOST[1])==post['hostDataplane'],'host post-cleanup observation differs')
    c.validate(pre,post,binding=anchor['binding'],ownership=anchor['ownership'],host_before=anchor['hostBefore'])
    return {'schema':'kubernetes-finalization-cleanup-seal-v1','runIdentity':anchor['runIdentity'],
            'anchorSHA256':anchor_sha256,'cleanupHashes':_hashes(root,CLEANUP_FILES),
            'hostAfterSHA256':_digest(directory,HOST[1])}


def replay(cleanup_directory, *, anchor_sha256, cleanup_sha256):
    """Independent read-only final verdict from pinned originals, never from status flags."""
    root=_dir(cleanup_directory)
    anchor=a._object(a._read(root,ANCHOR,anchor_sha256))
    post=a._object(a._read(root,CLEANUP_SEAL,cleanup_sha256))
    p.require(anchor['schema']=='kubernetes-finalization-anchor-v1' and post['schema']=='kubernetes-finalization-cleanup-seal-v1' and
              post['anchorSHA256']==anchor_sha256 and post['runIdentity']==anchor['runIdentity']==anchor['binding']['runIdentity'],
              'finalization anchor identity differs')
    name=anchor['evidenceDirectory'];p.require(Path(name).name==name and name not in ('.','..'),'unsafe evidence directory name')
    directory=_dir(root/name)
    p.require(name==Path(anchor['ownership']['directory']).name,'finalization ownership directory differs')
    _check(directory,anchor['setupHashes'],SETUP_FILES)
    _check(root,anchor['cleanupSetupHashes'],(c.BINDING,'k8s-cleanup-ownership.json','k8s-inventory-before.json'))
    _check(root,post['cleanupHashes'],CLEANUP_FILES)
    a._read(directory,HOST[1],post['hostAfterSHA256'])
    seal=anchor['seal']
    _build(directory,root,anchor['buildHashes'],seal,anchor['binding'],anchor['ownership'])
    p.require(_json(directory,'k8s-functional-seal.json')==seal and
              _json(directory,'k8s-functional-setup-pins.json')=={k:seal[k] for k in ('pins','sourceSnapshot','artifactIdentity')},
              'functional setup differs from anchor')
    p.require(_json(directory,HOST[0])==anchor['hostBefore'] and
              _json(directory,HOST[1])==_json(root,c.POST)['hostDataplane'] and
              _json(root,'k8s-cleanup-observation.json')=={'status':'PASS_DOCKER_KIND_INVENTORY','errors':[]},
              'cleanup observations differ from anchored result')
    workers=[w['name'] for w in seal['pins']['deployment']['workers']]
    for name in PRIMARY[1:]:_primary(_json(directory,PRIMARY[0]),_json(directory,name),workers)
    suite=a._object(a._read(directory,'suite-evidence-v1.json',seal['hashes']['suite-evidence-v1.json']))
    for item in suite['contracts']:
        if item['id'] in a.FINAL_IDS:
            p.require(item['status']=='NOT_EXECUTED' and not item['observations'] and not item['evidence'] and
                      item['error']=='deferred until independent teardown replay','execution prematurely finalized contract')
    checked=a.replay_for_finalization(directory,pins=seal['pins'],hashes=seal['hashes'],
        expected_source_snapshot=seal['sourceSnapshot'],expected_artifact_identity=seal['artifactIdentity'],
        cleanup_directory=root,binding=anchor['binding'],ownership=anchor['ownership'],host_before=anchor['hostBefore'])
    ids=[contract.id for contract in SuiteRunner().resolve(p.PROFILE_ID)]
    p.require(checked['eligibleForFinalization'] is True and checked['functionalContracts']==[n for n in ids if n not in a.FINAL_IDS],
              'functional replay did not cover exact mandatory catalog')
    p.require(checked['independentCleanup']['runIdentity']==anchor['runIdentity'], 'cleanup replay identity differs')
    # Detect changes while replay was in progress; the directory must be private
    # and not concurrently writable by other principals/processes.
    _check(directory,anchor['setupHashes'],SETUP_FILES);_check(root,post['cleanupHashes'],CLEANUP_FILES)
    _build(directory,root,anchor['buildHashes'],seal,anchor['binding'],anchor['ownership'])
    a._read(root,ANCHOR,anchor_sha256);a._read(root,CLEANUP_SEAL,cleanup_sha256)
    a._read(directory,HOST[1],post['hostAfterSHA256'])
    return {'schema':'kubernetes-final-acceptance-v1','runIdentity':anchor['runIdentity'],
            'deploymentProfile':p.PROFILE_ID,'sourceSnapshot':seal['sourceSnapshot'],
            'artifactIdentity':seal['artifactIdentity'],'anchorSHA256':anchor_sha256,'cleanupSealSHA256':cleanup_sha256,
            'executionEvidenceStatus':'VALID_COMPLETE','cleanupStatus':'PASS_INDEPENDENTLY_VERIFIED',
            'mandatoryContracts':ids,'contracts':[{'id':n,'status':'PASSED','error':''} for n in ids],
            'independentCleanup':checked['independentCleanup'],'speakerReplay':checked['speakerReplay'],
            'issues':[],'finalAcceptance':'PASS'}
