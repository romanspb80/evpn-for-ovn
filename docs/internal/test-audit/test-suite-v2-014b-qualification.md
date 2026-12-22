# EVPN-REVIEW-014B: Lab A qualification record

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

## Status: LAB_A_COMMITTED_SOURCE_QUALIFIED — EVPN-REVIEW-014B complete

EVPN-REVIEW-014B is **complete**. Lab A (Standalone Single-VTEP) passed one
bounded committed-source qualification execution. EVPN-REVIEW-014C (Lab B) is
**ready to begin**.

This is qualification of the exact bounded Lab A `standalone-type2` scenario
on the commit below. It is **not** full Test Suite V2 qualification, not
independent clean-room release qualification (two clean-room runs on distinct
hosts remain required under 014F) and not general production readiness.
Lab B and Lab C remain pending (014C and 014D). D01–D34 are unchanged.

| Field | Value |
|---|---|
| Qualified commit | `57e09d2484c3def7e65bd4cd509eace9ee05bca2` |
| Source kind | `committed-source-archive-v1` (`git archive --format=tar`) |
| Committed-source archive SHA-256 | `06317a4182bf8a46d914149a70f32c837cae88f8e8ef653b1d24ac9c60d3cc72` |
| Evidence root (private guest path) | Owner-retained guest workspace; path withheld in this public-facing copy. |
| Live run | `evpn-review-014b-csqual-live-20261207t215842z` |
| Live deployment attempts consumed | 1 |

The private disposable-guest path is preserved in the original historical
record at parent commit `b6f41c5d16c6fd5add7860cf5b5605aa217c17d5`, not
repeated in this public-facing copy. The result and provenance are unchanged.

### Results and evidence basis

"Guest-verified" means the 2026-12-07 documentation review read the retained
guest logs and records read-only. "Owner-supplied" means the owner's report is
the only source; no direct evidence was inspected for it.

| Result | Basis |
|---|---|
| Starting and final Git commit identical; clean working tree | Owner-supplied. The guest holds an extracted archive without `.git`; its recorded source commit is `57e09d24…` and the bytecode scan was empty (guest-verified). The documentation checkout `HEAD` was this commit with a clean tree before this documentation change. |
| Committed-source archive and artifact provenance PASS | Guest-verified: archive SHA-256 recomputed and equal; source and artifact verification records agree with the commit, archive, OVN image receipt, FRR digest and Node-Agent/GoBGP hashes. |
| D34 runtime baseline PASS, including negative rejection gate | Guest-verified: baseline `lab-a-runtime-baseline-d34-v1` recorded; the negative gate rejected an unapproved `gobgpd` (exit 1). |
| Actual `SO_PEERPIDFD` capability PASS | Guest-verified: probe returned a pidfd descriptor on kernel 6.8.0-149. |
| Python regressions: 118 executed, 115 PASS, 3 optional SKIP, 0 FAIL | Guest-verified: `Ran 118 tests … OK (skipped=3)`; the three skips are the optional privileged-capture and retained-stabilization replays. |
| Focused Go regressions: 7 PASS, 0 FAIL, 0 SKIP | Guest-verified as root: 6 attestation/continuity/readiness tests plus the same-PID test passed. A separate non-root pass skipped root-only tests and is not the mandatory run. |
| Mandatory same-PID exec continuity regression PASS | Guest-verified: `TestSpeakerContinuityDigestReuseDetectsExecTransition` PASS. |
| Shell syntax: four scripts PASS | Guest-verified: `standalone shell syntax: PASS` (script count owner-supplied). |
| Setup, baseline, execute and cleanup exit codes 0 | Guest-verified (`phase-status.txt`). |
| Packet attribution buckets | Guest-verified: three unique identities for every mandatory bucket at both vantage points (`external`, `ovn`) and both phases (baseline, re-added); counter deltas advanced. |
| Withdrawal, re-add and survivor preservation PASS | Guest-verified (`lifecycle.status` PASS; survivor `10.100.1.11`, MAC `02:00:00:fa:00:0b`). |
| Independent cleanup PASS | Guest-verified: `PASS_INDEPENDENTLY_VERIFIED`; topology inventory empty afterwards. |
| Final acceptance | Guest-verified: `PASS`, status `CONTROL_AND_FORWARDING_AND_LIFECYCLE_OBSERVED`, scenario `standalone-type2`. |
| Live scenario duration approximately 3m32s | Guest-verified: recorded 212.48 s. |
| Qualification wall time approximately 21m54s | Owner-supplied; guest log timestamps (21:40–22:03) are consistent with it. |

### Boundaries

* One host, one live deployment, one scenario: Lab A `standalone-type2`.
* No second clean-room run, no distinct-host reproduction and no release claim.
* Lab B (014C) and Lab C (014D) have no qualification evidence from this run.
* Historical Run26 below remains engineering evidence and is not replaced.

## Engineering readiness record (historical, retained)

The following sections are the pre-qualification readiness record and the
exact operator interfaces. They are retained as written; the status above is
authoritative.

## Pre-qualification readiness statement

This text predates the qualification above; its statements about missing
runner and verifier components describe that earlier state.

The standalone topology and functional test entrypoints now exist, but there
is **no complete VM-C runner, read-only host preflight, semantic result
verifier or complete automated crash-recovery boundary**. The commands below
are exact interfaces for an externally prepared, separately authorized host.
Do not invoke them without the external provisioner and owner authorization.
Do not invoke historical privileged entrypoints as substitutes.

The [immutable engineering execution contract](approved-architecture-decisions.md#d32--immutable-engineering-execution-contract)
applies to acceptance eligibility. In particular, do not overwrite verified
source during a run or promote diagnostic or contaminated executions to
qualification evidence; corrections require a fresh authorized clean run.

## Engineering record: immutable Run26 (successful evidence run)

Run `evpn-review-014b-run26-exec-20261207t210311Z` is the current successful
engineering evidence run for EVPN-REVIEW-014B:

| Field | Value |
|---|---|
| Run ID | `evpn-review-014b-run26-exec-20261207t210311Z` |
| Base commit | `5aedf859ea48114fa52e8438a4449584001f9cf1` |
| Source kind | `engineering-source-snapshot-v1` |
| Engineering snapshot identity | `a8bcb3adcdd6607ec2442012999aa672073cd600efc32c0ea8721f9ff3c47fd9` |
| Setup / execute / cleanup exit codes | `0 / 0 / 0` |
| Final acceptance (run result) | `PASS` |
| Dataplane packet attribution buckets | all mandatory buckets `3/3` at both vantage points (external + ovn) and both phases (baseline + readded) |
| Independent cleanup | `PASS` |
| Focused offline regressions | `100 PASS, 0 FAIL, 0 SKIP` |

Run `evpn-review-014b-run25-exec-20261207t205829Z` was rejected **before
deployment** by the source-hygiene gate (`bytecodeFiles` / `__pycache__`
present in the immutable source tree), then replaced by the clean tracked-file
snapshot used by Run26.

Run26 remains engineering evidence under D32/D34. It is **not** committed-source
qualification, complete Test Suite V2 qualification, or release qualification.

## Actual read-only local input check

After an owner separately prepares a clean source checkout or verified
extracted archive, OVN receipt, pinned executables and independently obtained
expected identities, the implemented command is:

```sh
python3 -B tools/e2e/v2/artifacts.py \
  --source-root "$SOURCE_ROOT" --commit "$SOURCE_COMMIT" \
  --archive-sha256 "$SOURCE_ARCHIVE_SHA256" \
  --receipt "$OVN_RECEIPT" --receipt-sha256 "$OVN_RECEIPT_SHA256" \
  --ovn-reference "$OVN_REFERENCE" --ovn-id "$OVN_IMAGE_ID" \
  --frr-reference "$FRR_DIGEST_REFERENCE" \
  --agent "$NODE_AGENT" --agent-sha256 "$NODE_AGENT_SHA256" \
  --gobgpd "$GOBGPD" --gobgpd-sha256 "$GOBGPD_SHA256" \
  --gobgp "$GOBGP" --gobgp-sha256 "$GOBGP_SHA256"
```

For a source tree without `.git`, set `EVPN_SOURCE_ARCHIVE_PATH` to the
absolute tar path and `EVPN_SOURCE_PROVENANCE_PATH` to its source receipt as
required by `build_provenance.source_record`. For a checkout, the existing
validator creates a temporary Git archive to compute its identity; it refuses
dirty or untracked content. The receipt and executables must be absolute
non-symlink regular files, and executables must have an execute bit. FRR must
be a digest-qualified `quay.io/frrouting/frr` reference. This check neither
inspects the Docker daemon/image nor proves binary build origin or actual
runtime identity; it is not host preflight, authorization or qualification.
The source and image receipts are unsigned local records. The owner must
independently obtain and approve expected digests; deriving all expected values
from the same untrusted artifacts would not establish their intended identity.

## Exact prepared-lab interfaces

After the external provisioner has prepared a dedicated host and independently
approved the private authorization, the implemented mutating setup interface is:

```sh
tests/e2e/v2/standalone/setup.sh \
  --authorization /secure/private/lab-a.json \
  --evidence /secure/private/lab-a-evidence \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES" \
  --artifacts /secure/private/lab-a-artifacts.json
```

The read-only baseline test interface uses:

```sh
tests/e2e/v2/standalone/test_standalone.py \
  --evidence /secure/private/lab-a-evidence
```

Withdrawal/re-add is a separately authorized lifecycle operation:

```sh
tests/e2e/v2/standalone/test_standalone.py \
  --execute \
  --authorization /secure/private/lab-a.consumed \
  --evidence /secure/private/lab-a-evidence
```

Exact topology cleanup is:

```sh
tests/e2e/v2/standalone/cleanup.sh \
  --authorization /secure/private/lab-a.consumed \
  --evidence /secure/private/lab-a-evidence
```

These commands are not enabled by `--help`, a local hostname or a confirmation
flag. `setup.sh` rejects missing private authorization, wrong/expired identity,
reuse, missing pinned binaries and private evidence path violations. It does
not complete VM-C, install packages or perform a live qualification.

## Copy-paste engineering smoke sequence

Run each command as the owner-authorized operator on the externally prepared
dedicated host.

```sh
# 1. Read-only host and tool inspection
uname -a
cat /proc/sys/kernel/random/boot_id
sha256sum /etc/machine-id
docker info --format '{{.ID}}'
docker version
containerlab version
for tool in containerlab docker python3 sha256sum flock df ovs-vsctl \
  ovs-ofctl ovn-nbctl ovn-sbctl tcpdump ip bridge git; do
  command -v "$tool" || exit 1
done
df -PB1 /secure/private/lab-a-evidence
```

Prepare `/secure/private/lab-a-artifacts.json` outside the source tree with
independently obtained values in this implemented shape:

```json
{
  "source": {"root": "/path/to/clean/source", "commit": "40-hex", "archiveSHA256": "64-hex"},
  "ovn": {"receipt": "/secure/private/ovn-receipt.json", "receiptSHA256": "64-hex",
          "reference": "evpn4ovn/ovn-ovs:kind-26.09", "id": "sha256:64-hex"},
  "frr": {"reference": "quay.io/frrouting/frr:10.7.1@sha256:64-hex"},
  "nodeAgent": {"path": "/secure/private/evpn-node-agent", "sha256": "64-hex"},
  "gobgpd": {"path": "/secure/private/gobgpd", "sha256": "64-hex"},
  "gobgp": {"path": "/secure/private/gobgp", "sha256": "64-hex"}
}
```

The receipt and executable hashes are independently obtained by the owner; the
repository does not generate trusted expected values.

```sh
# 2. Read-only artifact verification
python3 -B tools/e2e/v2/artifacts.py \
  --source-root "$SOURCE_ROOT" --commit "$SOURCE_COMMIT" \
  --archive-sha256 "$SOURCE_ARCHIVE_SHA256" \
  --receipt "$OVN_RECEIPT" --receipt-sha256 "$OVN_RECEIPT_SHA256" \
  --ovn-reference "$OVN_REFERENCE" --ovn-id "$OVN_IMAGE_ID" \
  --frr-reference "$FRR_REFERENCE" \
  --agent "$NODE_AGENT_PATH" --agent-sha256 "$NODE_AGENT_SHA256" \
  --gobgpd "$GOBGPD_PATH" --gobgpd-sha256 "$GOBGPD_SHA256" \
  --gobgp "$GOBGP_PATH" --gobgp-sha256 "$GOBGP_SHA256"
sha256sum "$GOBGP_PATH"

# 3. Setup: the owner supplies an existing private authorization file
tests/e2e/v2/standalone/setup.sh \
  --authorization /secure/private/lab-a.json \
  --evidence /secure/private/lab-a-evidence \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES" \
  --artifacts /secure/private/lab-a-artifacts.json

# 4. Read-only control-plane and existing-state observations
tests/e2e/v2/standalone/test_standalone.py \
  --evidence /secure/private/lab-a-evidence

# 5. Authorized active forwarding and lifecycle
tests/e2e/v2/standalone/test_standalone.py \
  --execute \
  --authorization /secure/private/lab-a.consumed \
  --evidence /secure/private/lab-a-evidence

# 6. Exact cleanup
tests/e2e/v2/standalone/cleanup.sh \
  --authorization /secure/private/lab-a.consumed \
  --evidence /secure/private/lab-a-evidence

# 7. Independent absence verification
docker inspect clab-evpn-lab-a-ovn >/dev/null 2>&1 && exit 1 || test "$?" -eq 1
docker inspect clab-evpn-lab-a-external >/dev/null 2>&1 && exit 1 || test "$?" -eq 1
docker network inspect evpn-lab-a-mgmt >/dev/null 2>&1 && exit 1 || test "$?" -eq 1
find /secure/private/lab-a-evidence -maxdepth 1 -type f -printf '%f %s\n'
```

## First-run diagnostics

| Symptom | First evidence to inspect | Stop condition |
|---|---|---|
| OVN/OVS startup failure | Containerlab logs; `docker logs clab-evpn-lab-a-ovn`; `/var/log/ovn`, `/var/log/openvswitch` | Identity or namespace prerequisite ambiguous |
| Missing chassis/binding | `ovn-sbctl list Chassis`; `ovn-sbctl list Port_Binding`; `ovs-vsctl get Open_vSwitch . external_ids` | Binding absent or wrong chassis |
| GoBGP attestation failure | `/run/gobgp/gobgpd.log`; `/proc/$pid/exe`; config and executable SHA evidence | PID/executable/config mismatch |
| BGP session failure | `gobgp neighbor 198.18.10.4`; `vtysh -c 'show bgp summary'`; underlay addresses | Session not Established |
| Missing Type-2 export/import | `gobgp global rib -a evpn -j`; `show bgp l2vpn evpn route json`; export/import status | RIB conflict or missing exact path |
| Missing imported dataplane | `bridge -j fdb show`; `ip -j neigh show`; `ovs-vsctl list Interface`; import status/journal | Product state remains absent |
| Failed VXLAN traffic | Capture PIDs/logs/PCAP; `ovs-ofctl dump-ports br-int`; exact tunnel port | Required RX/TX or inner/outer evidence absent |
| Withdrawal/re-add failure | Export status and journal; FRR/GoBGP RIB at each phase | Empty Applied or stale receipt accepted |
| Cleanup mismatch | Ownership receipt, Docker `inspect`, network/container and namespace inventory | Replaced foreign or ambiguous resource |

Independent cleanup absence requires three outcomes from Docker: return 0
with the exact expected ID (`confirmed present`), return 1 and known `"No such
object"`/network-not-found text (`confirmed absent`), or any other return
(`inspection failed`, never interpreted as absence). Record Docker stderr and
exit status. Containerlab destroy failure, API timeout and ambiguous identity
always retain evidence and block success.

Authorization is created for one short owner-approved execution window, e.g.
30-120 minutes, not a multi-year interval. Do not execute cleanup after
authorization expiry unless the owner issues a separately scoped cleanup
authorization with the same host/boot/Docker/run/lease identities. Expiration
must not silently convert an active run authorization into cleanup permission.

Record phase timing using one monotonic clock in nanoseconds:
`start_ns=$(date +%s%N)` and `elapsed_ns=$(( $(date +%s%N) - start_ns ))`.
Print elapsed milliseconds via `awk`. Apply this boundary around setup,
baseline, active/lifecycle and cleanup. Record `df -PB1` before and after and
evidence size with `du -sb /secure/private/lab-a-evidence`. No sampled peak
monitor is required; report peak only if an existing host facility already
provides it. Do not claim improvements from these measurements.

## External disposable-VM preparation requirements

The external operator prepares the VM. This repository provides no VM manager
and no provisioning command. A Linux host is required; Ubuntu 24.04 with the
running kernel and Docker Containerd runtime is the known-compatible baseline
of the development environment, not a release compatibility claim.

Engineering estimates, not established requirements:

* 4 vCPU.
* 8 GiB RAM.
* 80 GiB free filesystem plus evidence and artifact retention.
* Docker Containerd/local Unix socket and `/var/run/docker.sock` access.

Required host/kernel support:

* Linux namespaces, veth, bridge, VXLAN, Netlink FDB and neighbor operations.
* Kernel modules `veth`, `vxlan`, `bridge`, `nf_conntrack` and `br_netfilter`
  when the kernel packages expose them.
* NET_ADMIN for Containerlab nodes and OVN/OVS; SYS_ADMIN and SYS_NICE are
  declared by the topology for the OVN node.
* Docker daemon and Containerlab 0.79.x. Containerlab must use the local Docker
  daemon and exact lab name `evpn-lab-a`.
* Host commands: Docker CLI, Containerlab, Python 3, Bash, GNU `flock`, `df`,
  `sha256sum`, `git`, `ip`, `bridge`, `ovs-vsctl`, `ovs-ofctl`, `ovn-nbctl`,
  `ovn-sbctl` and `tcpdump`.

No package installation or module loading is performed by Lab A setup.
The owner or external provisioner independently installs these prerequisites.
The current implementation does not require host `vtysh`; it is executed inside
the pinned FRR container.

After SSH access is granted, perform only read-only identity inspection:

```sh
hostname
cat /proc/sys/kernel/random/boot_id
sha256sum /etc/machine-id
uname -r
docker info --format '{{.ID}}'
docker context show
ls -l /var/run/docker.sock
containerlab version
df -PB1 /
```

Verify required modules/capabilities without loading or changing anything:

```sh
for module in veth vxlan bridge nf_conntrack br_netfilter; do
  printf '%s=' "$module"
  grep -w "$module" /proc/modules >/dev/null && echo loaded || echo not-loaded
done
for tool in docker containerlab python3 ovs-vsctl ovs-ofctl ovn-nbctl \
  ovn-sbctl tcpdump ip bridge git flock df sha256sum; do
  command -v "$tool" >/dev/null || echo "MISSING:$tool"
done
```

The owner/operator prepares private directories with:

```sh
sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" \
  /secure/private/lab-a-evidence
sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" \
  /secure/private/lab-a-artifacts
```

Artifact transfer must use owner-verified source files and exact checksums.
No image build or repository archive rebuild is performed by this run.
The following template is manually created only after the owner independently
obtains every identity:

```json
{
  "runID": "lab-a-owner-supplied-run-id",
  "hostIdentity": "sha256-of-machine-id",
  "bootIdentity": "owner-observed-boot-id",
  "dockerDaemonIdentity": "owner-observed-docker-daemon-id",
  "scope": "standalone-type2",
  "expiresAt": "<UTC-owner-approved-short-execution-window-end>",
  "oneUseIdentity": "owner-generated-one-use-nonce-at-least-32-chars",
  "lease": "owner-observed-exclusive-lease-id"
}
```

The JSON file must be a private regular file:

```sh
sudo install -m 600 -o "$(id -u)" -g "$(id -g)" \
  /secure/private/lab-a.json-template /secure/private/lab-a.json
```

The repository does not generate the template values or consume the
authorization. The owner must approve the target VM, artifacts, disk threshold,
scope and execution window before setup is invoked.

## Before any future live execution

### External disposable-host checklist

* Linux host with kernel/network namespaces, veth, bridge, VXLAN, Netlink
  FDB/neighbor and OVS support. OVN 26.09/OVS 4.0 compatibility is required.
* Docker daemon reachable only through the local Unix endpoint; Docker and
  Containerlab must be independently installed and pinned. Containerlab 0.79
  or a compatibility-verified version is the current fixture assumption.
* Kernel capabilities required by Containerlab/OVN/OVS: NET_ADMIN and the
  node-specific SYS_ADMIN/SYS_NICE capabilities declared in the topology.
* Required commands: `containerlab`, `docker`, `flock`, `df`, `sha256sum`,
  `python3`, `ovs-vsctl`, `ovs-ofctl`, `ovn-nbctl`, `ovn-sbctl`,
  `vtysh`, `tcpdump`, `ip`, `bridge`, `git` or an already verified archive.
* A clean source checkout or extracted source archive verified by
  `tools/e2e/v2/artifacts.py`. Pinned OVN/OVS receipt and OVN image ID, pinned
  digest FRR image, pinned Node-Agent and both GoBGP executable hashes.
* Private evidence directory mode 0700 and private authorization file mode
  0600, owned by the executing operator. Evidence and authorization must not
  be symlinks.
* Owner-approved free-byte threshold passed as `--min-free-bytes`. No measured
  threshold or CPU/RAM/disk sizing is established. Engineering estimates must
  not be presented as requirements.

An external provisioner must supply an isolated dedicated Linux host, local
Docker, required OVN/OVS kernel and namespace capabilities, pinned compatible
tools, exact source and runtime artifacts, private evidence storage, and an
owner-approved minimum free-byte threshold. No numerical threshold has been
established. The implementation must provide explicit one-use authorization
bound to independently inspected host, boot, daemon and run identity, a held
lease and guarded mutation/cleanup, plus documented exact commands for
preparation, read-only preflight, execution, result verification and
separately authorized recovery. Software inspection alone cannot prove host
disposability.

Only after that implementation and explicit owner authorization, plan two
independent clean-room executions on the same final candidate commit with
distinct host/run identities, authorization and evidence paths; never share
mutable fixture state. Independently observe BGP session and exact peer RIB,
route receipts/withdrawal/re-add, remote OVS flow, tunnel RX/TX advances,
attributed bidirectional endpoint and underlay VXLAN traffic, survivor and
foreign-state preservation, exact cleanup and resource absence. Record
monotonic phase times and filesystem before/sampled peak/after with sample
interval and evidence size; do not attribute shared Docker usage by default.
Stop on ambiguous host identity, authorization, isolation, conflicting state,
missing pins, insufficient space, incomplete capture, foreign mutation or
cleanup uncertainty. Preserve receipts/evidence for separately authorized
manual investigation; host destruction is not cleanup evidence.
