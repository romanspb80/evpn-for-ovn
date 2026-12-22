# EVPN-REVIEW-014B-Q1 readiness report

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

Status at the historical checkpoint: **WAITING_FOR_OWNER_AUTHORIZATION**

This public-facing copy masks private workstation and execution identities and
absolute owner-specific paths. The original record remains at the parent
commit `b6f41c5d16c6fd5add7860cf5b5605aa217c17d5`; the technical findings
and artifact hashes are unchanged. Historical commands are not current procedures.

No privileged or live Lab A operation was attempted. The current environment
is not treated as a disposable VM.

## Read-only environment identity

* Source HEAD: `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`
* Source checkout: dirty; provenance validation reports
  `E2E source checkout must be clean`.
* Host: Linux (owner hostname withheld), kernel `6.8.0-151-generic`.
* Host identity SHA-256 of `/etc/machine-id`: retained privately.
* Boot ID: retained privately.
* Docker daemon: unavailable; `/var/run/docker.sock` is absent.
* Docker daemon ID: unavailable, so no mutation authorization is possible.
* Containerlab: `0.79.0`, commit `5ae50094a`.
* Conflicting Lab A containers: 0.
* Lab A management network: absent.
* Available bytes: approximately `622768922624` on the repository filesystem.

## Required tools observed

Containerlab, Docker CLI, Python 3, OVS, OVN, tcpdump, iproute2, bridge,
Git, flock, df and sha256sum are present. Host `vtysh` is absent; FRR VTY
commands run inside the pinned FRR container, not on the host.

## Source and implementation readiness

The implementation uses one OVN/Linux node and one FRR/external node.
The setup statically creates the underlay, external BGP and VXLAN interface
but does not program remote MAC/IP FDB or neighbor entries. The Node-Agent
remote importer owns those product-generated entries. Native OVN/OVS br-int
flows are not cleared.

Read-only baseline does not create captures, send traffic or update policy.
It observes control-plane and existing kernel/OVS state. Active and lifecycle
work require `--execute` plus the private one-use authorization and lease.

## Concrete blockers

1. No Docker daemon.
2. Dirty development checkout rejected by existing provenance validation.
3. No owner-identified disposable VM or owner-generated authorization.
4. No independently verified OVN/FRR/Node-Agent/GoBGP artifact receipt for
   this host.
5. No owner-approved minimum free-byte threshold.

No live-stage command was run. No container, VM, namespace or network was
created. No image was built or pulled.

## Required owner authorization

The owner must supply the exact target VM identity, artifact pins and a private
authorization JSON containing run ID, host/boot/Docker identities, scope,
expiration, one-use nonce and lease. A clean source snapshot or extracted
archive must be prepared separately.

VM preparation commands and requirements are documented in the qualification
guide. No VM has been provisioned and no SSH target was identified.

## Q1.1 disposable-VM preparation proposal

Read-only discovery found that this execution runtime has no libvirt socket,
`/dev/kvm`, Docker socket or libvirt service. It therefore cannot inventory
the owner host's domains, pools, networks or disk images. An SSH session to
the owner host is not currently supplied. No VM-affecting command was run.

Known host resources in this runtime: 32 visible CPUs, 64 GiB RAM and
622768922624 bytes available on the repository filesystem. These values do not
represent the owner-provisioned host's available libvirt
capacity. CPU/RAM/disk estimates remain subject to owner approval.

Reusable GoBGP candidates found locally:

* `<owner-workspace>/gobgp/gobgp`
  SHA-256 `8275d88a3df06c3f1e99ff63908bfc5eaa661be7433f61d55c4279bae99c5ee1`
  (owner must independently verify it).
* `<owner-workspace>/gobgp/gobgpd`
  SHA-256 `b3a1dea182b05b9418b530a0751389cc98c84685def8b1af89cf0dc0804859ac`
  (owner must independently verify it).

No complete OVN/OVS image receipt, FRR runtime pin, Node-Agent source binary,
Ubuntu 24.04 cloud image or libvirt inventory was independently verified.

### Owner-host read-only commands

```sh
sudo virsh --readonly list --all
sudo virsh --readonly pool-list --all
sudo virsh --readonly net-list --all
sudo virsh --readonly nodedev-list pci 2>/dev/null

lscpu
free -b
df -PB1 /
sudo find /var/lib/libvirt/images /var/lib/libvirt/boot -maxdepth 2 \
  -type f \( -name '*.qcow2' -o -name '*.img' -o -name '*.iso' \) -printf '%p %s\n'

for pool in $(sudo virsh --readonly pool-list --all --name); do
  echo "POOL=$pool"
  sudo virsh --readonly pool-info "$pool"
  sudo virsh --readonly pool-dumpxml "$pool"
done

for network in $(sudo virsh --readonly net-list --all --name); do
  echo "NETWORK=$network"
  sudo virsh --readonly net-info "$network"
  sudo virsh --readonly net-dumpxml "$network"
done

for domain in $(sudo virsh --readonly list --all --name); do
  echo "DOMAIN=$domain"
  sudo virsh --readonly dominfo "$domain"
done
```

### Proposed resource/VM command

Owner must substitute an existing verified pool, network and Ubuntu cloud image
and verify there is no name, MAC, IP or disk conflict.

```sh
POOL=default
NETWORK=default
BASE=/var/lib/libvirt/images/noble-server-cloudimg-amd64.img
DISK=/var/lib/libvirt/images/evpn-v2-lab-a.qcow2
PUBKEY=/secure/private/evpn-v2-lab-a.pub

test "$(sudo virsh --readonly dominfo evpn-v2-lab-a 2>/dev/null)" &&
  echo "NAME CONFLICT" || true
sudo test ! -e "$DISK"
sudo test -r "$BASE"
sudo test -n "$(sudo virsh --readonly pool-dumpxml "$POOL")"
sudo test -n "$(sudo virsh --readonly net-dumpxml "$NETWORK")"

qemu-img create -f qcow2 -F qcow2 -b "$BASE" "$DISK" 120G
sudo qemu-img resize "$DISK" 120G
```

The proposed 120 GiB disk is an independent writable overlay. The base remains
the existing verified Ubuntu 24.04 cloud image. Cloud-init may be generated
with standard `cloud-localds` if installed; otherwise use a small ISO through
`genisoimage` and `cloud-init user-data/meta-data`.

Owner-approved guest identity example:

```sh
cat > "$HOME/evpn-v2-lab-a-user-data" <<'EOF'
#cloud-config
hostname: evpn-v2-lab-a
preserve_hostname: false
ssh_pwauth: false
users:
  - name: evpn
    groups: [sudo, docker]
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    ssh_authorized_keys:
      - SSH_PUBLIC_KEY_APPROVED_BY_OWNER
package_update: false
package_upgrade: false
EOF

cat > "$HOME/evpn-v2-lab-a-meta-data" <<'EOF'
instance-id: evpn-v2-lab-a
local-hostname: evpn-v2-lab-a
EOF

genisoimage -output /tmp/evpn-v2-lab-a-cidata.iso -volid cidata \
  -joliet -rock "$HOME/evpn-v2-lab-a-user-data" \
  "$HOME/evpn-v2-lab-a-meta-data"
```

Only after the owner approves pool/network/base image values:

```sh
sudo virt-install \
  --name evpn-v2-lab-a \
  --memory 8192 --vcpus 4 \
  --disk "path=$DISK,format=qcow2,bus=virtio" \
  --disk "path=/tmp/evpn-v2-lab-a-cidata.iso,device=cdrom" \
  --network "network=$NETWORK,model=virtio" \
  --graphics none --console pty,target_type=serial \
  --osinfo ubuntu24.04 --import --noautoconsole
```

No command above creates, starts or modifies a VM until the owner explicitly
authorizes it.

### Guest preparation after owner SSH access

The external provisioner/owner installs approved packages and pins artifacts.
Read-only identity first:

```sh
hostname
cat /proc/sys/kernel/random/boot_id
sha256sum /etc/machine-id
uname -a
docker info --format '{{.ID}}'
containerlab version
df -PB1 /
```

Owner-approved package installation, if needed:

```sh
sudo apt-get update
sudo apt-get install -y docker.io containerlab openssh-server iproute2 \
  bridge-utils iputils-ping tcpdump jq python3
sudo systemctl enable --now docker
sudo usermod -aG docker evpn
```

Kernel module check only, no module loading:

```sh
grep -wE 'veth|vxlan|bridge|nf_conntrack|br_netfilter|openvswitch' /proc/modules
for tool in docker containerlab python3 ovs-vsctl ovs-ofctl ovn-nbctl \
  ovn-sbctl tcpdump ip bridge sha256sum; do
  command -v "$tool" || echo "MISSING:$tool"
done
```

### Source snapshot strategy

Do not commit, stash, reset or revert. The current dirty/untracked worktree
cannot be accepted as a provenance-clean checkout.

The owner has two separate choices:

1. **Recommended, requires separate local commit authorization:** create a
   single local commit on the current branch containing the Lab A and report
   changes, then verify `git status --porcelain` is empty and transfer:

```sh
git archive --format=tar HEAD > /secure/private/evpn-for-ovn-source.tar
sha256sum /secure/private/evpn-for-ovn-source.tar
git rev-parse HEAD
git status --porcelain=v1 --untracked-files=all
```

2. **No commit:** create an owner-labeled immutable tar snapshot including
   tracked and untracked files while excluding `.git` internals, and require a
   separately documented source archive SHA/commit receipt. The existing
   `build_provenance.source_record` still rejects dirty checkouts and its
   extracted-tree receipt format cannot be silently weakened:

```sh
sudo mkdir -p /secure/private/lab-a-snapshot
tar --exclude=.git --exclude='__pycache__' --exclude='*.pyc' \
  -cf /secure/private/lab-a-snapshot/evpn-for-ovn-worktree.tar \
  -C "$OWNER_WORKSPACE" evpn-for-ovn-article
sha256sum /secure/private/lab-a-snapshot/evpn-for-ovn-worktree.tar
git rev-parse HEAD > /secure/private/lab-a-snapshot/head.txt
git status --porcelain=v1 --untracked-files=all \
  > /secure/private/lab-a-snapshot/dirty-status.txt
```

The no-commit snapshot is a preserved working source archive, not
`build_provenance.source_record` qualification. Use it only if the owner
explicitly approves this source identity contract.

### Artifact transfer

Existing GoBGP candidates should be copied only after the owner independently
verifies the full hashes and image provenance:

```sh
scp /secure/private/gobgp evpn@EVPN_V2_HOST:/secure/private/gobgp
scp /secure/private/gobgpd evpn@EVPN_V2_HOST:/secure/private/gobgpd
ssh evpn@EVPN_V2_HOST 'sha256sum /secure/private/gobgp /secure/private/gobgpd'
```

OVN receipt/image, FRR image and Node-Agent executable require explicit owner
supplied source paths or a prepared artifact directory. Do not substitute
other paths or rebuild them:

```sh
scp /secure/private/ovn-receipt.json evpn@EVPN_V2_HOST:/secure/private/
scp /secure/private/evpn-node-agent evpn@EVPN_V2_HOST:/secure/private/
scp /secure/private/lab-a-artifacts.json evpn@EVPN_V2_HOST:/secure/private/

ssh evpn@EVPN_V2_HOST
sudo docker pull "$OVN_IMAGE_REFERENCE"
sudo docker inspect --format '{{.Id}}' "$OVN_IMAGE_REFERENCE"
sudo docker pull "$FRR_IMAGE_REFERENCE"
sudo docker inspect --format '{{.Id}}' "$FRR_IMAGE_REFERENCE"
```

The VM-specific values `$OVN_IMAGE_REFERENCE`, `$OVN_IMAGE_ID`,
`$FRR_IMAGE_REFERENCE` and executable hashes must come from independent
owner-approved artifact receipts, not local guesses.

## Offline verification

The prior focused Lab A suite and its directly affected artifact/FRR tests
remain the only readiness evidence. No live result is reported.
