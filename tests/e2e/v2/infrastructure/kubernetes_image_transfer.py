"""Bounded, guarded Kind image transfer from the historical 014D Kubernetes Multi-VTEP qualification, run 6.

No campaign creation, topology mutation or acceptance here. The caller provides
its reserved-run guard and exact Kind identity checks.
"""
import hashlib
import json
from pathlib import Path
import os
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time
import tomllib


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def write(path, value):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as out:
        json.dump(value,out,sort_keys=True,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())


def command(*args, timeout=60, check=True):
    return subprocess.run(list(map(str,args)),text=True,capture_output=True,check=check,timeout=timeout)


def bounded_transfer(argv, timeout, log_path, check_space):
    # Capture actual command output, not unbounded PIPE; terminate owned process
    # group on timeout/interruption before the caller can tear down the lab.
    check_space()
    start=time.monotonic()
    fd=os.open(log_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as out:
        p=subprocess.Popen(argv,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            while True:
                remaining=timeout-(time.monotonic()-start)
                if remaining<=0:
                    raise subprocess.TimeoutExpired(argv,timeout)
                try:
                    rc=p.wait(timeout=min(30,remaining))
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic()-start>=timeout:
                        raise subprocess.TimeoutExpired(argv,timeout)
                    check_space()
                    print(f'Image transfer progress: {log_path.name} {time.monotonic()-start:.1f}s; free={shutil.disk_usage(log_path.parent).free}',flush=True)
            if rc:
                raise subprocess.CalledProcessError(rc,argv)
            check_space()
        except BaseException:
            # The subprocess group is created by this invocation, not discovered by name.
            if p.poll() is None:
                try: os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                p.wait(timeout=10)
            raise
        finally:
            print(f'Image transfer command finished: {log_path.name} elapsed={time.monotonic()-start:.1f}s',flush=True)


def import_diagnostics(work, nodes, label, verify_targets):
    records={}
    def observe(key,*args):
        try:
            verify_targets()
            r=command(*args,timeout=12,check=False)
            records[key]={'returncode':r.returncode,'stdout':r.stdout[-30000:],'stderr':r.stderr[-4000:]}
        except Exception as e:
            records[key]={'error':str(e)}
    observe('disk','df','-PB1','/',str(work))
    observe('memory','free','-h')
    observe('docker-stats','docker','stats','--no-stream',*nodes)
    for node in nodes:
        observe(node+'-containerd','docker','exec',node,'journalctl','-u','containerd','--no-pager','-n','100')
        observe(node+'-images','docker','exec',node,'crictl','images','-o','json')
    write(work/(label+'-diagnostics.json'),records)


def verify_bundle(archive, expected, roots):
    """Verify a compressed Docker-save bundle in one sequential pass."""
    require(set(expected)==set(roots) and len(expected)==2,'expected two distinct image identities')
    require(len(set(expected.values()))==2,'image IDs are not distinct')
    digests={value.split(':',1)[1] for value in expected.values()}
    files=set(); configs={}; manifest=None
    with tarfile.open(archive,'r|gz') as stream:
        for member in stream:
            name=member.name
            require(not name.startswith('/') and '..' not in Path(name).parts and name not in files,
                    'unsafe or duplicate archive member: '+name)
            files.add(name)
            leaf=Path(name).name
            if name=='manifest.json' or leaf in digests or leaf.removesuffix('.json') in digests:
                require(member.isfile() and 0<member.size<=8*1024**2,'invalid archive metadata: '+name)
                with stream.extractfile(member) as f: data=f.read()
                if name=='manifest.json': manifest=json.loads(data)
                else: configs[name]=('sha256:'+hashlib.sha256(data).hexdigest(),json.loads(data))
    require(isinstance(manifest,list) and len(manifest)==2,'bundle must have exactly two image manifests')
    seen=set(); manifest_layers={}
    for item in manifest:
        require(isinstance(item,dict) and isinstance(item.get('RepoTags'),list) and len(item['RepoTags'])==1,
                'unexpected image tags in bundle')
        ref=item['RepoTags'][0]
        require(ref in expected and ref not in seen,'unexpected or duplicate bundle reference')
        seen.add(ref)
        require(item.get('Config') in configs,'missing exact image config in bundle')
        digest,config=configs[item['Config']]
        require(digest==expected[ref] and config.get('os')=='linux' and config.get('architecture')=='amd64' and
                config.get('rootfs',{}).get('diff_ids')==roots[ref],'archive config/OS/layers mismatch: '+ref)
        layers=item.get('Layers')
        require(isinstance(layers,list) and len(layers)==len(roots[ref]) and len(set(layers))==len(layers) and
                all(isinstance(p,str) and p in files for p in layers),'bundle layer paths missing or duplicate')
        manifest_layers[ref]=layers
    require(seen==set(expected),'bundle reference set differs')
    return {'references':expected,'rootFSLayers':roots,'manifestLayers':manifest_layers,
            'compressedBytes':archive.stat().st_size}


def bundle_loader(work, ovn_image, images, cluster, nodes, check_space, verify_nodes, ctr_sha):
    require(len(images)==2 and len(set(images.values()))==2,'expected base and derived images')
    require(len(nodes)==3 and len(set(nodes))==3,'expected exact three Kind nodes')
    verify_nodes(cluster,nodes)
    refs=list(images)
    roots={}
    for ref,expected_id in images.items():
        ovn_image.selection({'EVPN_OVN_IMAGE':ref,'EVPN_OVN_IMAGE_ID':expected_id})
        observed=json.loads(command('docker','image','inspect',ref).stdout)
        require(len(observed)==1 and observed[0]['Id']==expected_id and observed[0]['Os']=='linux' and
                observed[0]['Architecture']=='amd64' and ref in observed[0].get('RepoTags',[]),'host image identity changed: '+ref)
        roots[ref]=observed[0]['RootFS']['Layers']
        require(isinstance(roots[ref],list) and bool(roots[ref]),'missing host image layers')
    require(roots[refs[1]][:len(roots[refs[0]])]==roots[refs[0]],'derived image does not inherit base layers')
    label='image-'+hashlib.sha256('\n'.join(refs).encode()).hexdigest()[:16]
    start=time.monotonic()
    results={ref:{'reference':ref,'imageID':images[ref],'nodes':{},'inspectionRetries':{}} for ref in refs}
    try:
        check_space()
        with tempfile.TemporaryDirectory(prefix='evpn-image-bundle-',dir=work) as directory:
            archive=Path(directory)/'images.tar.gz'
            # No uncompressed temporary tar on the guest filesystem. Both images
            # are exported together so common layers are transferred once per node.
            bounded_transfer(['bash','-euo','pipefail','-c',
                'docker image save "$1" "$2" | gzip -1 > "$3"','bundle-save',*refs,str(archive)],
                1200,work/(label+'-save.log'),check_space)
            receipt=verify_bundle(archive,images,roots)
            write(work/(label+'-bundle.json'),receipt)
            print('Verified compressed image bundle: '+str(receipt['compressedBytes'])+' bytes',flush=True)
            check_space()
            for i,node in enumerate(nodes):
                verify_nodes(cluster,nodes)
                actual_ctr=command('docker','exec',node,'sha256sum','/usr/local/bin/ctr').stdout.split()
                require(len(actual_ctr)==2 and actual_ctr[0]==ctr_sha and actual_ctr[1]=='/usr/local/bin/ctr',
                        'pinned ctr identity mismatch on '+node)
                config=tomllib.loads(command('docker','exec',node,'containerd','config','dump').stdout)
                plugin={2:'io.containerd.grpc.v1.cri',3:'io.containerd.cri.v1.images'}.get(config.get('version'))
                require(plugin is not None,'unsupported containerd config version on '+node)
                settings=config['plugins'][plugin]
                snapshotter=(settings['containerd']['snapshotter'] if config['version']==2 else settings['snapshotter'])
                require(snapshotter=='overlayfs','unexpected snapshotter on '+node+': '+str(snapshotter))
                # Same import flags as Kind v0.27.0, but serial and streaming
                # decompression. No host ctr or alternate containerd endpoint.
                bounded_transfer(['bash','-euo','pipefail','-c',
                    'gzip -dc -- "$1" | docker exec -i "$2" /usr/local/bin/ctr --namespace=k8s.io images import --all-platforms --digests --snapshotter=overlayfs -',
                    'bundle-import',str(archive),node],1200,work/(label+f'-load-{i}.log'),check_space)
                verify_nodes(cluster,nodes)
                for ref,expected_id in images.items():
                    retries=[]
                    for attempt in range(30):
                        r=command('docker','exec',node,'crictl','inspecti','-o','json',ref,check=False)
                        if r.returncode==0: break
                        retries.append({'attempt':attempt+1,'exit':r.returncode,'stderr':r.stderr})
                        require(r.returncode==1 and 'no such image' in r.stderr.lower() and attempt<29,
                                'CRI image inspection failed: '+node+': '+r.stderr)
                        time.sleep(1)
                    actual=json.loads(r.stdout)['status']['id']
                    require(actual==expected_id,'CRI image identity mismatch on '+node+': '+ref)
                    results[ref]['nodes'][node]=actual
                    results[ref]['inspectionRetries'][node]=retries
                check_space()
        # Temporary compressed archive has been removed. Keep receipts only.
        check_space()
        for ref in refs: require(set(results[ref]['nodes'])==set(nodes),'incomplete CRI identity coverage')
        write(work/(label+'-result.json'),{'status':'PASS','images':results,'elapsedSeconds':time.monotonic()-start})
        return results
    except BaseException as e:
        write(work/(label+'-result.json'),{'status':'FAILED','error':str(e),'images':results,'elapsedSeconds':time.monotonic()-start})
        if not isinstance(e,KeyboardInterrupt):
            try:
                verify_nodes(cluster,nodes)
                import_diagnostics(work,nodes,label,lambda: verify_nodes(cluster,nodes))
            except Exception as diag:
                print('IMAGE_DIAGNOSTICS_FAILED: '+str(diag),flush=True)
        raise
