"""Owner-operated source preparation and evidence transport for Kubernetes V2.

No SSH target discovery, authorization issuance, campaign initialization or
VM provisioning. The host workflow calls only the owner-pinned SSH endpoint.
The only live execution entrypoint remains run.py --phase run.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tarfile

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.execution_events import EventStream, exit_status, acceptance_status
from infrastructure import execution_boundary_gate as boundary
from profiles.kubernetes_multi_vtep import qualification as q, qualification_plan as qp
from evidence import kubernetes_acceptance as acceptance, kubernetes_finalization as finalization

SOURCE_MAX = 128 * 1024**2
EVIDENCE_MAX = 256 * 1024**2
FILE_MAX = 32 * 1024**2
ROOT_NAMES = set('''v2-live-result.json inventory-before.json k8s-inventory-before.json
k8s-inventory-after.json k8s-cleanup-observation.json k8s-cleanup-ownership.json
k8s-owned-kind-network.json pinned-input-observation.json source-provenance.json
ovn-build-receipt.json sbdb-probe-receipt.json ovn-build.log go-helper-tests.log sbdb-build.log
k8s-cleanup-binding.json k8s-cleanup-pre-destroy.json k8s-cleanup-post-destroy.json
k8s-finalization-anchor.json k8s-finalization-cleanup-seal.json k8s-final-acceptance.json
attempt-reservation.json boundary-verification.json network-baseline.json campaign-availability.json'''.split())
ROOT_PATTERN = re.compile(r'image-[a-f0-9]{16}-(?:save\.log|load-[0-2]\.log|bundle\.json|result\.json|diagnostics\.json)')
EVIDENCE_PATTERN = re.compile(r'(?:k8s-[a-zA-Z0-9._-]+\.json|health-[a-zA-Z0-9._-]+\.json|external-import-[a-zA-Z0-9._-]+\.json|primary-(?:before|before-v2|after-v2)\.json|(?:baseline|active|withdrawn|restored|recovery|lifecycle-(?:before|withdrawn|active|restored|recovery))[a-zA-Z0-9._-]*\.(?:json|pcap|log)|(?:suite-evidence-v1|artifacts-input\.manifest|artifacts-verification-record|source-build-provenance|external-frr-fixture|secondary-runtime-ownership|secondary-sbdb-service|runtime-pod-identities|lifecycle|recovery)\.json|host-primary-(?:before|after-experiment)\.json|derived-image-[a-f0-9]{16}\.json|restart\.json|containerlab-(?:deploy|destroy)\.log)')
require = q.require


def pin(value):
    require(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value), 'invalid SHA256 pin')
    return value


def private_directory(path):
    path = qp.canonical(str(path)); info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
            'private owner directory required')
    return path


def regular(path, maximum, *, nonempty=True):
    path = qp.canonical(str(path)); info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1 and
            not info.st_mode & 0o022 and (not nonempty or info.st_size > 0) and info.st_size <= maximum,
            'unsafe or oversized file: '+str(path))
    return path


def private_open(path, mode='xb'):
    """Exclusive creation with private permissions, independent of umask."""
    require(mode in ('x', 'xb'), 'exclusive write mode required')
    def opener(name, flags):
        fd=os.open(name,flags | os.O_NOFOLLOW,0o600)
        try:
            os.fchmod(fd,0o600)
        except BaseException:
            os.close(fd);raise
        return fd
    return open(path,mode,opener=opener)


def new_directory(path):
    path.mkdir(mode=0o700)
    # Only the directory just created is changed; never chmod existing inputs.
    path.chmod(0o700)
    return private_directory(path)


def archive_directories(root, target):
    """Create each missing component explicitly, not mkdir(parents=True)."""
    current=root
    for part in target.relative_to(root).parts:
        current=current/part
        if os.path.lexists(current):private_directory(current)
        else:new_directory(current)


def write(path, value):
    with private_open(path,'x') as out:
        json.dump(value,out,sort_keys=True,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())


def member_name(name):
    path = Path(name)
    require(path.parts and not path.is_absolute() and '..' not in path.parts and '.git' not in path.parts and
            str(path) == name and '\\' not in name, 'unsafe archive path: '+name)
    return path


def unpack(archive, directory, *, maximum, source=False):
    """Bound extraction; never extract links, devices, ownership or archive modes."""
    regular(archive, maximum)
    require(not os.path.lexists(directory), 'extraction destination exists')
    new_directory(directory)
    seen=set();files=0;total=0
    with tarfile.open(archive, 'r:' if source else 'r:gz') as stream:
        for m in stream:
            name=member_name(m.name)
            require(m.name not in seen and len(seen)<10000 and not m.mode & 0o7000 and
                    (m.isfile() or (source and m.isdir())) and
                    set(m.pax_headers)<=({'comment'} if source else set()), 'unsafe or duplicate archive member: '+m.name)
            seen.add(m.name);target=directory/name
            if m.isdir():
                archive_directories(directory,target);continue
            total+=m.size;files+=1
            require(0<=m.size<=FILE_MAX and total<=maximum,'archive extraction bound exceeded')
            archive_directories(directory,target.parent)
            with stream.extractfile(m) as inp, private_open(target) as out:
                remaining=m.size
                while remaining:
                    data=inp.read(min(remaining,1024**2));require(data,'truncated archive member');out.write(data);remaining-=len(data)
            target.chmod(0o700 if source and m.mode&0o100 else 0o600)
    require(files>0,'empty archive')
    return files


def committed_archive(archive, commit):
    # git archive records the selected commit in its global PAX comment.
    # Engineering USTAR snapshots intentionally lack this committed-source pin.
    with tarfile.open(archive,'r:') as stream:
        require(stream.next() is not None and stream.pax_headers.get('comment')==commit,
                'archive does not identify the selected Git commit')


def archive_source(repo, commit, output):
    """Use only the explicitly selected commit, never the dirty working tree."""
    repo=qp.canonical(str(repo));output=private_directory(output)
    require(re.fullmatch(r'[0-9a-f]{40}',commit),'exact commit required')
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','--verify',commit+'^{commit}'],text=True,timeout=30).strip()
    require(actual==commit,'source commit differs')
    require(not any(output.iterdir()),'source output must be empty')
    path=output/'source.tar'
    with private_open(path) as out:
        subprocess.run(['git','-C',str(repo),'archive','--format=tar',commit],stdout=out,check=True,timeout=120)
    regular(path,SOURCE_MAX);committed_archive(path,commit)
    record={'commit':commit,'archiveSHA256':qp.digest(path),'archiveFormat':'tar','archiveCommand':'git archive --format=tar '+commit}
    write(output/'source-provenance.json',record)
    return record


def guest_environment():
    require(os.geteuid()==0 and Path.home()==Path('/root'),'root in attested guest required')
    require(not any(os.environ.get(k) for k in ('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_CONFIG','DOCKER_TLS_VERIFY','DOCKER_CERT_PATH','KUBECONFIG','KIND_EXPERIMENTAL_PROVIDER','EVPN_E2E_LOCK_FD')), 'runtime target override')


def preparation_inputs(plan):
    checked,doc,policy=plan.check_available();qp.alarm_budget(policy,doc)
    plan.check_prep()
    networks=json.loads(qp.pinned_private(plan.work/'network-baseline.json',plan.doc['networkBaselineSHA256']))
    require(isinstance(networks,list) and len(networks)==3 and all(isinstance(n,str) for n in networks),'invalid owner network baseline')
    q.check_runtime(plan,checked,networks)
    plan.read_inputs(q.inputs.verify_prepared(plan.input_dir))
    provenance=qp.read_object(qp.pinned_private(plan.work/'source-provenance.json',plan.doc['sourceProvenanceSHA256']))
    commit=plan.doc['sourceCommit']; expected=plan.doc['sourceArchiveSHA256']
    require(provenance=={'commit':commit,'archiveSHA256':expected,'archiveFormat':'tar','archiveCommand':'git archive --format=tar '+commit},
            'owner preparation requires a committed source archive')
    return checked


def receive_source(path,sha,stream):
    """Publish the single owner-pinned archive only after D40 and D39 checks."""
    guest_environment();plan=qp.Plan.for_transfer(path,pin(sha))
    checked=preparation_inputs(plan)
    temporary=plan.work/'.source.tar.partial';destination=plan.work/'source.tar'
    count=0;h=hashlib.sha256()
    with private_open(temporary) as out:
        while True:
            chunk=stream.read(1024**2)
            if not chunk:break
            count+=len(chunk);require(count<=SOURCE_MAX,'source transfer size bound exceeded')
            out.write(chunk);h.update(chunk)
        out.flush();os.fsync(out.fileno())
    expected=plan.doc['sourceArchiveSHA256'];commit=plan.doc['sourceCommit']
    require(count>0 and h.hexdigest()==expected and qp.digest(temporary)==expected,'source transfer digest differs; partial retained')
    committed_archive(temporary,commit)
    # No replacement, implicit cleanup or retry of a partial transfer.
    plan.verify_static(archive_required=False)
    checked_after,doc,policy=plan.check_available();qp.alarm_budget(policy,doc);plan.check_prep()
    require(checked_after==checked,'D40 changed during source transfer')
    os.link(temporary,destination,follow_symlinks=False);temporary.unlink()
    qp.Plan.for_preparation(path,sha)
    return {'runIdentity':plan.runid,'sourceCommit':commit,'sourceArchiveSHA256':expected,
            'domainUUID':checked['domain']['uuid'],'bytes':count,'status':'SOURCE_RECEIVED'}


def prepare(path, sha):
    """All files (including plan and initialized campaign) supplied by owner."""
    guest_environment();plan=qp.Plan.for_preparation(path,pin(sha))
    checked=preparation_inputs(plan)
    commit=plan.doc['sourceCommit'];expected=plan.doc['sourceArchiveSHA256']
    archive=plan.work/'source.tar';committed_archive(archive,commit)
    count=unpack(archive,plan.source,maximum=SOURCE_MAX,source=True)
    require(qp.digest(archive)==expected,'source archive changed during extraction')
    checked_after,_,_=qp.Plan.load(path,sha,plan.source).check_available()
    require(checked_after==checked,'D40 changed during source extraction')
    return {'runIdentity':plan.runid,'sourceCommit':commit,'sourceArchiveSHA256':expected,
            'domainUUID':checked['domain']['uuid'],'files':count,'planSHA256':sha,'attemptReserved':False,'status':'PREPARED'}


def export_binding(path, sha):
    """Read-only historical check; does not require unused or unexpired authorization."""
    guest_environment()
    path=qp.canonical(str(path));work=private_directory(path.parent)
    doc=qp.read_object(qp.pinned_private(path,pin(sha),65536))
    require(path.name=='qualification-plan.json' and set(doc)==qp.FIELDS and doc['schema']==qp.SCHEMA,'invalid export plan')
    plan=qp.Plan(path,sha,doc)
    for key in ('executionBoundaryBaselineSHA256','independentGuestVerificationSHA256','authorizationSHA256'):
        pin(doc[key])
    for p,key in ((plan.baseline,'executionBoundaryBaselineSHA256'),(plan.verification,'independentGuestVerificationSHA256')):
        boundary._verify_owner_trust_file(p);qp.pinned_private(p,doc[key],65536)
    auths=[p for p in (plan.auth,work/'authorization.json.consumed') if os.path.lexists(p)]
    require(len(auths)==1,'ambiguous or missing export authorization')
    auth=qp.read_object(qp.pinned_private(auths[0],doc['authorizationSHA256'],65536))
    require(auth['runID']==plan.runid,'export authorization run differs')
    checked=boundary.verify_execution_boundary(authorization_path=auths[0],baseline_path=plan.baseline,
        verification_path=plan.verification,expected_scope=q.PROFILE,authorization_doc=auth)
    require(work.parent==Path(checked['authorizationRoot']) and
        Path('/sys/class/dmi/id/product_uuid').read_text().strip().lower()==checked['domain']['uuid'],'export VM or workspace differs')
    return plan


def evidence_files(root, runid):
    root=private_directory(root)
    result=qp.read_object(regular(root/'v2-live-result.json',FILE_MAX).read_bytes())
    require(result['runIdentity']==runid,'export result run differs')
    paths={p for p in root.iterdir() if p.name in ROOT_NAMES or ROOT_PATTERN.fullmatch(p.name)}
    required={}; directory=None
    if result.get('evidenceDirectory'):
        directory=qp.canonical(result['evidenceDirectory']);require(directory.parent==root,'foreign evidence directory')
        private_directory(directory)
        paths.update(p for p in directory.iterdir() if EVIDENCE_PATTERN.fullmatch(p.name))
    if result.get('finalAcceptance')=='PASS':
        pins=result['finalization'];anchor=acceptance._object(acceptance._read(root,finalization.ANCHOR,pins['anchorSHA256']))
        post=acceptance._object(acceptance._read(root,finalization.CLEANUP_SEAL,pins['cleanupSealSHA256']))
        require(directory is not None and anchor['evidenceDirectory']==directory.name and anchor['runIdentity']==post['runIdentity']==runid,'export seal run differs')
        groups=[(directory,anchor['seal']['hashes']),(directory,anchor['setupHashes']),(directory,anchor['buildHashes']['directory']),
                (root,anchor['buildHashes']['root']),(root,anchor['cleanupSetupHashes']),(root,post['cleanupHashes']),
                (directory,{'host-primary-after-experiment.json':post['hostAfterSHA256']}),
                (root,{finalization.ANCHOR:pins['anchorSHA256'],finalization.CLEANUP_SEAL:pins['cleanupSealSHA256'],finalization.FINAL:pins['reportSHA256']})]
        for base,hashes in groups:
            for name,sha in hashes.items():
                require(member_name(name).name==name,'nested sealed filename')
                acceptance._read(base,name,sha);p=base/name
                require(p not in required or required[p]==sha,'conflicting artifact pins');required[p]=sha
    return sorted(paths|set(required)),required


def export(root,runid,out):
    paths,required=evidence_files(root,runid);total=0;skipped=[]
    with tarfile.open(fileobj=out,mode='w|gz',format=tarfile.USTAR_FORMAT) as stream:
        for path in paths:
            info=path.lstat();require(path.resolve()==path and stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and info.st_nlink==1 and not info.st_mode&0o022,'unsafe export artifact')
            if info.st_size>FILE_MAX:
                require(path not in required,'oversized required artifact');skipped.append(str(path.relative_to(root)));continue
            data=regular(path,FILE_MAX,nonempty=False).read_bytes();require(len(data)==info.st_size,'export file changed')
            if path in required:require(hashlib.sha256(data).hexdigest()==required[path],'sealed artifact changed during export')
            total+=len(data);require(total<=EVIDENCE_MAX,'export bound exceeded')
            m=tarfile.TarInfo(str(path.relative_to(root)));m.size=len(data);m.mode=0o600;stream.addfile(m,io.BytesIO(data))
        if skipped:
            data=json.dumps({'oversizeFilesPreservedInGuest':skipped}).encode();m=tarfile.TarInfo('export-limit.json');m.size=len(data);m.mode=0o600;stream.addfile(m,io.BytesIO(data))


def marker(raw,name):
    lines=[line[len(name):] for line in raw.splitlines() if line.startswith(name)]
    require(len(lines)==1,'missing or duplicate live console marker: '+name)
    return qp.read_object(lines[0])


def replay(archive,archive_sha,source_archive,source_sha,commit,console,output):
    """Host verdict is independently pinned by the live console and source SHA."""
    output=private_directory(output);require(not any(output.iterdir()),'replay output must be empty')
    require(re.fullmatch(r'[0-9a-f]{40}',commit) and qp.digest(regular(source_archive,SOURCE_MAX))==pin(source_sha),'host source differs')
    require(qp.digest(regular(archive,EVIDENCE_MAX))==pin(archive_sha),'host evidence archive differs')
    raw=regular(console,FILE_MAX).read_text();anchor=marker(raw,'V2_FINALIZATION_ANCHOR=');post=marker(raw,'V2_FINALIZATION_CLEANUP=');result=marker(raw,'V2_LIVE_RESULT=')
    pins=result['finalization'];source=result['source'];runid=result['runIdentity']
    require(runid==anchor['runIdentity']==post['runIdentity'] and result['finalAcceptance']=='PASS' and not result['errors'] and
            source['archiveSHA256']==source_sha and source['commit']==commit and pins['anchorSHA256']==anchor['sha256'] and pins['cleanupSealSHA256']==post['sha256'],'live console identity differs')
    pin(anchor['sha256']);pin(post['sha256']);pin(pins['reportSHA256'])
    if source.get('kind')=='committed-source-archive-v1':committed_archive(source_archive,commit)
    else:require(source.get('kind')=='engineering-source-snapshot-v1','unknown replay source kind')
    evidence=output/'evidence';tree=output/'source'
    unpack(archive,evidence,maximum=EVIDENCE_MAX);unpack(source_archive,tree,maximum=SOURCE_MAX,source=True)
    require(qp.digest(source_archive)==source_sha and qp.digest(archive)==archive_sha,'archive changed during extraction')
    require(qp.read_object((evidence/'v2-live-result.json').read_bytes())==result,'exported result differs from console')
    report=acceptance._object(acceptance._read(evidence,finalization.FINAL,pins['reportSHA256']))
    entry=tree/'tests/e2e/v2/run.py'
    args=['--profile','kubernetes-multi-vtep','--phase','verify','--evidence',str(evidence),'--anchor-sha256',anchor['sha256'],'--cleanup-sha256',post['sha256']]
    check=subprocess.run([sys.executable,'-I','-B','-c','import sys,runpy;sys.path.insert(0,sys.argv[1]);sys.argv=sys.argv[2:];runpy.run_path(sys.argv[0],run_name="__main__")',str(entry.parent),str(entry),*args],capture_output=True,text=True,timeout=180)
    with private_open(output/'host-replay.stdout','x') as out:out.write(check.stdout)
    with private_open(output/'host-replay.stderr','x') as out:out.write(check.stderr)
    require(check.returncode==0,'independent host replay failed: '+check.stderr[-2000:])
    verdict=qp.read_object(check.stdout)
    require(verdict==report and verdict['runIdentity']==runid and verdict['finalAcceptance']=='PASS' and len(verdict['contracts'])==17 and verdict['sourceSnapshot']['sourceIdentity']['sourceArchiveSHA256']==source_sha,'host verdict differs')
    write(output/'host-independent-acceptance.json',verdict)
    return {'runIdentity':runid,'contracts':17,'finalAcceptance':'PASS','anchorSHA256':anchor['sha256'],'cleanupSealSHA256':post['sha256']}


def remote_path(value):
    path=Path(value)
    require(path.is_absolute() and str(path)==value and '..' not in path.parts and
            not any(ord(c)<32 or ord(c)==127 for c in value), 'invalid remote path')
    return path


# Static bootstrap only: validate the owner toolkit's imported code and data
# against the host-selected committed archive before importing anything from it.
# This is not a second execution driver. The verified entrypoint owns the run.
BOOTSTRAP = """
import hashlib,json,os,runpy,stat,sys
from pathlib import Path
root=Path(sys.argv[1]);entry=Path(sys.argv[2]);expected=json.loads(sys.argv[3])
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
need(root.is_absolute() and root.resolve()==root and entry.resolve()==entry and entry.is_relative_to(root),'unsafe toolkit root or entry')
observed={}
for prefix in ('tests/e2e/v2','tools/e2e'):
    base=root/prefix
    need(base.resolve()==base and base.is_dir(),'missing toolkit directory')
    for parent in (base,*[p for p in base.parents if p.is_relative_to(root)]):
        info=parent.lstat();need(stat.S_ISDIR(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode&0o022,'unsafe toolkit directory')
    for path in base.rglob('*'):
        info=path.lstat()
        need(info.st_uid==os.getuid() and not info.st_mode&0o022 and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)),'unsafe toolkit member')
        if stat.S_ISREG(info.st_mode):
            name=path.relative_to(root).as_posix()
            need(name in expected and info.st_size<=32*1024**2,'extra or oversized toolkit member')
            with path.open('rb') as stream: observed[name]=hashlib.file_digest(stream,'sha256').hexdigest()
need(observed==expected and entry.relative_to(root).as_posix() in expected,'toolkit source identity differs')
sys.path.insert(0,str(entry.parent));sys.argv=[str(entry),*sys.argv[4:]]
runpy.run_path(str(entry),run_name='__main__')
"""


def toolkit_manifest(archive):
    manifest={}
    with tarfile.open(archive,'r:') as stream:
        for item in stream:
            name=member_name(item.name).as_posix()
            if not name.startswith(('tests/e2e/v2/','tools/e2e/')):continue
            if item.isdir():continue
            require(item.isfile() and name not in manifest and 0<=item.size<=FILE_MAX,'unsafe toolkit archive member')
            with stream.extractfile(item) as inp:manifest[name]=hashlib.file_digest(inp,'sha256').hexdigest()
    require({'tests/e2e/v2/run.py','tests/e2e/v2/infrastructure/kubernetes_owner.py','tools/e2e/build_provenance.py'}<=set(manifest),'toolkit archive incomplete')
    raw=json.dumps(manifest,sort_keys=True,separators=(',',':'))
    require(len(raw)<=64*1024,'toolkit manifest exceeds command bound')
    return raw


def remote_argv(config, host, python, entry, manifest, *args):
    # The SSH config/alias have been independently selected and pinned by the
    # owner. No target is discovered here; the guest independently enforces D40.
    root=entry.parents[4] if entry.name=='kubernetes_owner.py' else entry.parents[3]
    command=('sudo','-n','env','-i','HOME=/root',
             'PATH=/usr/local/go/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL=C',
             python,'-I','-B','-u','-c',BOOTSTRAP,str(root),str(entry),manifest,*args)
    return ['ssh','-T','-F',str(config),'-o','BatchMode=yes','-o','ConnectTimeout=15',
            '-o','ClearAllForwardings=yes','-o','PermitLocalCommand=no',host,shlex.join(command)]


def check_domain(uuid, xml_sha):
    require(re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',uuid),'invalid owner domain UUID')
    pin(xml_sha)
    def vir(*args):
        return subprocess.check_output(['virsh','-c','qemu:///system',*args],timeout=30,env={**os.environ,'LC_ALL':'C'})
    # Some virsh versions accept only a domain name for domuuid, not a UUID.
    # Resolve the pinned UUID, then verify the name resolves back to that UUID.
    name=vir('domname',uuid).decode().strip()
    require(bool(name) and not name.startswith('-') and not any(ord(c)<32 or ord(c)==127 for c in name),
            'invalid resolved owner domain name')
    require(vir('domuuid',name).decode().strip()==uuid and vir('domstate',uuid).decode().strip()=='running','owner domain not running or identity differs')
    require(hashlib.sha256(vir('dumpxml',uuid,'--inactive')).hexdigest()==xml_sha,'owner domain configuration changed')


def launch(*, config, config_sha, host, python, toolkit, guest_plan, plan_sha, runid,
           domain_uuid, domain_sha, source_archive, source_sha, commit, output):
    """One explicit host invocation; never issues, renews or retries an attempt.

    Owner must stage the source provenance, plan, authorizations and campaign in
    the independently attested VM and install a trusted copy of this toolkit.
    The SSH config is an owner-trusted input, not a guest-generated identity.
    """
    output=private_directory(output);require(not any(output.iterdir()),'owner output must be empty')
    config=regular(config,65536);require(qp.digest(config)==pin(config_sha),'SSH config pin differs')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}',host),'invalid owner SSH alias')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{2,63}',runid),'invalid owner run identity')
    python=str(remote_path(python));toolkit=remote_path(toolkit);guest_plan=remote_path(guest_plan)
    require(toolkit.parts[-5:]==('tests','e2e','v2','infrastructure','kubernetes_owner.py') and
            guest_plan.name=='qualification-plan.json','invalid owner entrypoint or plan path')
    require(re.fullmatch(r'[0-9a-f]{40}',commit) and qp.digest(regular(source_archive,SOURCE_MAX))==pin(source_sha),'owner source pin differs')
    committed_archive(source_archive,commit);pin(plan_sha)
    manifest=toolkit_manifest(source_archive)
    def remote(entry,*args):
        check_domain(domain_uuid,domain_sha)
        require(qp.digest(config)==config_sha,'SSH config changed')
        return remote_argv(config,host,python,entry,manifest,*args)
    events=EventStream(q.PROFILE,'owner-host',runid)
    plan_args=('--plan',str(guest_plan),'--plan-sha256',plan_sha)
    with events.span('TRANSFER',phase='source-transfer') as event:
        transfer=remote(toolkit,'receive-source',*plan_args)
        with source_archive.open('rb') as src, private_open(output/'guest-transfer.stdout') as stdout, private_open(output/'guest-transfer.stderr') as stderr:
            received=subprocess.run(transfer,stdin=src,stdout=stdout,stderr=stderr,timeout=300)
        require(received.returncode==0,'source transfer failed; no live invocation')
        receipt=qp.read_object(regular(output/'guest-transfer.stdout',FILE_MAX).read_bytes())
        require(receipt=={'runIdentity':runid,'sourceCommit':commit,'sourceArchiveSHA256':source_sha,
                 'domainUUID':domain_uuid,'bytes':source_archive.stat().st_size,'status':'SOURCE_RECEIVED'},
                 'source transfer receipt differs; no live invocation')
    with events.span('PREFLIGHT',phase='guest-preparation') as event:
        pre=remote(toolkit,'prepare',*plan_args)
        with private_open(output/'guest-preparation.stdout') as stdout, private_open(output/'guest-preparation.stderr') as stderr:
            result=subprocess.run(pre,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,timeout=300)
        require(result.returncode==0,'guest preparation failed; no live invocation')
        prepared=qp.read_object(regular(output/'guest-preparation.stdout',FILE_MAX).read_bytes())
        require(prepared=={'runIdentity':runid,'sourceCommit':commit,'sourceArchiveSHA256':source_sha,
                    'domainUUID':domain_uuid,'files':prepared.get('files'),'planSHA256':plan_sha,'attemptReserved':False,'status':'PREPARED'} and
                    type(prepared['files']) is int and prepared['files']>0,'guest preparation pin differs; no live invocation')
    require(qp.digest(source_archive)==source_sha,'host source changed before execution')
    entry=guest_plan.parent/'source/tests/e2e/v2/run.py'
    console=output/'guest-live.log'
    print('Owner live console: '+str(console),flush=True)
    with events.span('RUN',phase='guest-run') as event:
        with private_open(console) as log:
            # A transport timeout/disconnect is ambiguous, not permission to retry
            # or run a second cleanup while the original guest might still be live.
            result=subprocess.run(remote(entry,'--profile','kubernetes-multi-vtep','--phase','run',*plan_args),
                                  stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=11500)
        require(0<=result.returncode<255,'SSH disconnected or interrupted; guest status unknown, preserve workspace without retry')
        event.update(exit_status(result.returncode))
    with events.span('EXPORT',phase='export') as event:
        temp=output/'v2-live-evidence.partial'
        with private_open(temp) as stream, private_open(output/'guest-export.stderr') as stderr:
            copied=subprocess.run(remote(toolkit,'export',*plan_args),stdin=subprocess.DEVNULL,stdout=stream,stderr=stderr,timeout=180)
        require(copied.returncode==0,'guest evidence export incomplete; preserve partial archive and workspace')
        require(regular(temp,EVIDENCE_MAX).stat().st_size>0,'empty guest export')
        final=output/'v2-live-evidence.tar.gz';temp.rename(final)
        sha=qp.digest(final)
        print('V2 EVIDENCE: '+str(final)+' SHA256='+sha,flush=True)
    require(result.returncode==0,'guest run failed; exported evidence preserved without final PASS')
    check_domain(domain_uuid,domain_sha)
    require(marker(regular(console,FILE_MAX).read_text(),'V2_LIVE_RESULT=')['runIdentity']==runid,'unexpected live run')
    independent=output/'independent-replay';new_directory(independent)
    with events.span('REPLAY',phase='host-replay') as event:
        verdict=replay(final,sha,source_archive,source_sha,commit,console,independent)
        event['status']=acceptance_status(verdict)
        return verdict


def main(argv=None):
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);sub=parser.add_subparsers(dest='operation',required=True)
    a=sub.add_parser('archive-source',allow_abbrev=False);a.add_argument('--repo',required=True,type=Path);a.add_argument('--commit',required=True);a.add_argument('--output',required=True,type=Path)
    for name in ('receive-source','prepare','export'):
        a=sub.add_parser(name,allow_abbrev=False);a.add_argument('--plan',required=True,type=Path);a.add_argument('--plan-sha256',required=True)
    a=sub.add_parser('replay',allow_abbrev=False)
    for name in ('archive','source-archive','console','output'):a.add_argument('--'+name,required=True,type=Path)
    a.add_argument('--source-sha256',required=True);a.add_argument('--archive-sha256',required=True);a.add_argument('--commit',required=True)
    a=sub.add_parser('launch',allow_abbrev=False)
    a.add_argument('--execute-one-attempt',action='store_true',required=True)
    for name in ('ssh-config','source-archive','output'):a.add_argument('--'+name,required=True,type=Path)
    for name in ('ssh-config-sha256','ssh-alias','guest-python','guest-toolkit','guest-plan','plan-sha256','run-id','domain-uuid','domain-xml-sha256','source-sha256','commit'):
        a.add_argument('--'+name,required=True)
    args=parser.parse_args(argv)
    try:
        if args.operation=='archive-source':result=archive_source(args.repo,args.commit,args.output)
        elif args.operation=='receive-source':result=receive_source(args.plan,args.plan_sha256,sys.stdin.buffer)
        elif args.operation=='prepare':result=prepare(args.plan,args.plan_sha256)
        elif args.operation=='export':
            require(not sys.stdout.isatty(),'redirect binary export to owner archive stream')
            plan=export_binding(args.plan,args.plan_sha256)
            record=qp.read_object(regular(plan.work/'v2-live-result.json',FILE_MAX).read_bytes())
            require(record['source']['archiveSHA256']==plan.doc['sourceArchiveSHA256'] and
                    record['source']['commit']==plan.doc['sourceCommit'],'export source differs from plan')
            export(plan.work,plan.runid,sys.stdout.buffer);return 0
        elif args.operation=='replay':
            result=replay(args.archive,args.archive_sha256,args.source_archive,args.source_sha256,args.commit,args.console,args.output)
            print('V2_HOST_REPLAY='+json.dumps(result,sort_keys=True));return 0
        else:
            result=launch(config=args.ssh_config,config_sha=args.ssh_config_sha256,host=args.ssh_alias,
                python=args.guest_python,toolkit=args.guest_toolkit,guest_plan=args.guest_plan,
                plan_sha=args.plan_sha256,runid=args.run_id,domain_uuid=args.domain_uuid,domain_sha=args.domain_xml_sha256,source_archive=args.source_archive,
                source_sha=args.source_sha256,commit=args.commit,output=args.output)
            print('V2_HOST_REPLAY='+json.dumps(result,sort_keys=True));return 0
        print(json.dumps(result,sort_keys=True));return 0
    except Exception as error:
        print('KUBERNETES_OWNER_FAILED: '+str(error),file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
