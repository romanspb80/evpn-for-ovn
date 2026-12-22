# Try EVPN-for-OVN: E2E Quick Start

Choose the networking use case first, then the deployment profile. These
laboratories demonstrate the experimental Type-2 integration and exercise
its regression contracts. They are not production installation recipes.

| Networking use case | Try this deployment profile | What you will observe |
|---|---|---|
| [Single-VTEP](../use-cases/single-vtep.md) | [Standalone Single-VTEP](#standalone-single-vtep) | Local and external endpoint connectivity through a participating VTEP; exact withdrawal and re-add. |
| [Multi-VTEP](../use-cases/multi-vtep.md) | [Standalone Multi-VTEP](#standalone-multi-vtep) | Two chassis with independent external VXLAN paths, native OVN Geneve, sibling preservation and Node-Agent recovery. |
| [Multi-VTEP](../use-cases/multi-vtep.md) | [Kubernetes Multi-VTEP](#kubernetes-multi-vtep) | The same distributed topology, with Operator inventory and secondary CNI workload lifecycle. |

All three profiles passed [three-profile functional qualification](functional-qualification-results.md) on the documented committed source (11, 15 and 17 contracts, 43/43 total). Follow the [actual sequence-to-log correspondence](functional-qualification-log-map.md) and see [validation results](validation-results.md) for earlier source-specific results.

## 1. Explore without a lab

From the repository root, an unprivileged user can list the available profiles
and run the V2 offline regression tests. These commands require the documented offline development
dependencies (including the Go toolchain), not a live lab authorization.

```bash
python3 -B tests/e2e/v2/run.py --list-profiles
python3 -B tests/e2e/v2/run.py --unit
```

These are offline tests, not live BGP or forwarding verification. The live
instructions below require administrator preparation and explicit owner
approval; a clone by itself is not a prepared live environment.

## 2. Prepare a disposable environment

The physical host is used for VM administration, source selection and evidence
retention, not live topology execution. Use an independently attested
x86-64 Linux guest with its own local Docker daemon and a non-overlapping
network. Never run the live phases on a workstation or shared cluster.

| Planning resource | Standalone profiles | Kubernetes Multi-VTEP |
|---|---:|---:|
| VM vCPU | 4 | 24 |
| VM RAM | 8 GiB | 32 GiB |
| Virtual disk | 128 GiB | 160 GiB |
| Free filesystem space at start | at least 80 GiB | at least 110 GiB |
| Runtime free-space floor | 80 GiB | 80 GiB |

These are planning baselines, not measured minimum CPU/RAM requirements.
Use higher owner-approved limits where applicable. Account for physical host
capacity as well as guest free space; Kubernetes also stores image layers in
per-worker containerd. See [sizing and disk accounting](v2-profile-execution.md#guest-sizing-and-disk-accounting).

The administrator can use the [VM preparation guide](vm-e2e-lab.md#host-prerequisites)
and its [VM creation example](vm-e2e-lab.md#quick-start) to provision dedicated
libvirt resources and a guest with the selected sizing. The legacy `run`
scenarios there are **not** the V2 profiles. The guest needs Python 3 (including
PyYAML), the pinned toolchain and local Docker, Containerlab, working OVN/OVS
kernel support and the actual
[Unix peer pidfd capability (D31)](../architecture/runtime-dependencies.md#kernel-unix-peer-pidfd-capability-requirement-d31).
Standalone capture additionally requires guest `tcpdump`, `nsenter`, `timeout`
and the scoped privileges described in the [V2 runner guide](../../tests/e2e/v2/README.md#standalone-single-vtep-topology).
Kubernetes uses the pinned Kind/Multus/provider inputs and helper tools.

### Owner preparation checklist

Before using either live recipe, obtain these inputs from the lab owner (you
may be that owner). Do not use a previous campaign's authorization, private
paths, trust receipts or source hashes as examples to copy. See the
[security guidance](../../SECURITY.md) and
[execution boundary implementation](../../tests/e2e/v2/infrastructure/execution_boundary_gate.py).

| Input | Where it comes from |
|---|---|
| Independently verified VM identity and SSH mapping | Owner verifies domain UUID, guest identity, SSH host key, boot, local Docker and isolation; retains the execution-boundary baseline (D40) and independent guest-verification records in the trusted root. |
| Immutable source | Exact selected Git commit, committed tar archive, archive SHA-256 and provenance JSON; keep the archive and receipts outside the extracted source tree. |
| Standalone runtime inputs | Current-source Node-Agent and OVN/OVS infrastructure build receipt, exact pinned GoBGP daemon/CLI and digest-pinned FRR image; canonical artifact manifest. |
| Kubernetes runtime inputs | Independently verified Kind, FRR, k8gobgp, Multus, ctr and speaker inputs, plus the same-source toolkit and fresh qualification plan. |
| One-use authorization and budget | Owner supplies the correct profile scope, fresh run identity, unused initialized attempt-budget campaign (D39), execution/cleanup validity and disk minimum. Kubernetes also requires a distinct preparation authorization. |
| Private run workspace | Fresh paths bound to that run; original evidence and logs retained separately from source. |

**Current onboarding limit:** the repository supplies guarded execution,
artifact verification, budget initialization and Kubernetes source/evidence
transport, but not a complete fresh-VM attestation/authorization issuer.
Acquire the pinned public v4.12.0 Standalone pair using the
[portable runtime bundle](standalone-runtime-bundle.md), or verify a bundle
supplied by the owner. This runtime baseline was qualified on the [documented candidate](functional-qualification-results.md); changed inputs require their own qualification.
A matching version number,
locally generated self-attestation or a copied historical authorization is
not a substitute. See the [owner preparation contracts](../../tests/e2e/v2/README.md#common-standalone-framework-boundary-standalone-single-vtep--standalone-multi-vtep)
and [Kubernetes owner envelope](../../tests/e2e/v2/README.md#owner-side-committed-source-preparation-and-evidence-transport).

### Select the source

On the physical host, from the repository root, select the reviewed commit
and create a fresh private archive directory. This read-only helper archives
committed files, not dirty or untracked content.

```bash
umask 077
COMMIT=$(git rev-parse HEAD)
SOURCE_OUT=$(mktemp -d)
python3 -B tests/e2e/v2/infrastructure/kubernetes_owner.py archive-source \
  --repo "$PWD" --commit "$COMMIT" --output "$SOURCE_OUT"
SOURCE_SHA=$(sha256sum "$SOURCE_OUT/source.tar" | cut -d' ' -f1)
```

Retain the commit, digest and `source-provenance.json` on the owner host.
For Kubernetes the owner envelope performs source transfer and extraction.
For Standalone follow the explicit transfer below.

### Standalone source transfer

The owner creates a new private directory on the verified guest and supplies
its absolute path as `GUEST_SOURCE_INPUTS`. On the physical host, using the
independently verified SSH alias and configuration, transfer only the two
original files (no host-key-checking override):

```bash
scp -F "$SSH_CONFIG" "$SOURCE_OUT/source.tar" "$SOURCE_OUT/source-provenance.json" \
  "$SSH_ALIAS:$GUEST_SOURCE_INPUTS/"
ssh -F "$SSH_CONFIG" "$SSH_ALIAS"
```

Inside the guest set `GUEST_SOURCE_INPUTS`, `COMMIT` and `SOURCE_SHA` to the
values independently retained by the owner; do not derive expected pins from
the received files. The following recipe validates the archive before
extracting it; it does not provision infrastructure or authorize execution.

```bash
set -euo pipefail
umask 077
export EVPN_SOURCE_ARCHIVE_PATH="$GUEST_SOURCE_INPUTS/source.tar"
export EVPN_SOURCE_PROVENANCE_PATH="$GUEST_SOURCE_INPUTS/source-provenance.json"
SOURCE_ROOT="$GUEST_SOURCE_INPUTS/source"
test -f "$EVPN_SOURCE_ARCHIVE_PATH"
test ! -L "$EVPN_SOURCE_ARCHIVE_PATH"
test -f "$EVPN_SOURCE_PROVENANCE_PATH"
test ! -L "$EVPN_SOURCE_PROVENANCE_PATH"
printf '%s  %s\n' "$SOURCE_SHA" "$EVPN_SOURCE_ARCHIVE_PATH" | sha256sum -c -
test "$(git get-tar-commit-id < "$EVPN_SOURCE_ARCHIVE_PATH")" = "$COMMIT"
python3 -B - "$EVPN_SOURCE_ARCHIVE_PATH" "$EVPN_SOURCE_PROVENANCE_PATH" "$COMMIT" "$SOURCE_SHA" <<'PY'
import json, re, sys, tarfile
from pathlib import PurePosixPath
archive, receipt, commit, sha = sys.argv[1:]
def require(condition, message):
    if not condition:
        raise SystemExit(message)
require(re.fullmatch(r"[a-f0-9]{40}", commit) and
        re.fullmatch(r"[a-f0-9]{64}", sha), "invalid source pin")
with open(receipt) as stream:
    require(json.load(stream) == {
        "commit": commit, "archiveSHA256": sha, "archiveFormat": "tar",
        "archiveCommand": "git archive --format=tar " + commit,
    }, "source receipt mismatch")
with tarfile.open(archive, "r:") as stream:
    seen, files = set(), 0
    for member in stream:
        path = PurePosixPath(member.name)
        require(path.parts and not path.is_absolute() and
                str(path) == member.name and chr(92) not in member.name and
                not {"..", ".git", ".copilot"}.intersection(path.parts) and
                member.name not in seen and not member.mode & 0o7000 and
                (member.isfile() or member.isdir()) and
                member.pax_headers == {"comment": commit},
                "unsafe source member: " + member.name)
        seen.add(member.name)
        files += int(member.isfile())
    require(files > 0, "empty source archive")
PY
mkdir -m 700 "$SOURCE_ROOT"
tar --extract --file "$EVPN_SOURCE_ARCHIVE_PATH" --directory "$SOURCE_ROOT" \
  --no-same-owner --no-same-permissions
cd "$SOURCE_ROOT"
PYTHONPATH=tools/e2e python3 -B -c 'import build_provenance; print(build_provenance.source_record())'
```

Keep originals and extracted files private and unchanged throughout
preparation and execution. Do not write build products or logs into the
extracted source tree. Stop on any mismatch; do not extract over an existing
directory.

## 3. Choose and run the profile

### Standalone Single-VTEP

[![Standalone Single-VTEP](../uml/single-vtep-overview.svg)](../use-cases/single-vtep.md)

- **Expected result:** EVPN Type-2 exchange and attributed bidirectional
  external VXLAN forwarding; exact endpoint withdrawal, re-add and survivor
  preservation; 11 mandatory contracts including cleanup and acceptance.
- **Observed qualification timing:** 47.360 s owner total with verified prepared
  runtime inputs; shared Standalone preparation was 26.849 s separately.
  [Measurements and cache state](functional-qualification-results.md#measured-elapsed-time).
- **Follow along:** [execution sequence and milestones](v2-profile-execution.md#standalone-single-vtep) · [actual log events](functional-qualification-log-map.md#standalone-single-vtep).

Select this profile on the guest before following the
[shared Standalone recipe](#shared-standalone-run-recipe):

```bash
PROFILE=standalone-single-vtep
SCOPE=standalone-type2
```

### Standalone Multi-VTEP

[![Standalone Multi-VTEP](../uml/multi-vtep-overview.svg)](../use-cases/multi-vtep.md)

- **Expected result:** independent external forwarding via each chassis,
  native inter-chassis Geneve, per-chassis route ownership, withdrawal/re-add,
  sibling preservation and selected Node-Agent restart recovery; 15 mandatory
  contracts including cleanup and acceptance.
- **Observed qualification timing:** 82.855 s owner total with verified prepared
  runtime inputs; shared Standalone preparation was 26.849 s separately.
  [Measurements and cache state](functional-qualification-results.md#measured-elapsed-time).
- **Follow along:** [execution sequence and milestones](v2-profile-execution.md#standalone-multi-vtep) · [actual log events](functional-qualification-log-map.md#standalone-multi-vtep).

Select this profile instead, using its own authorization and evidence paths,
then follow the [shared Standalone recipe](#shared-standalone-run-recipe):

```bash
PROFILE=standalone-multi-vtep
SCOPE=standalone-multivtep-type2
```

### Shared Standalone run recipe

Connect from the physical host using the owner-verified SSH configuration
and alias (`ssh -F "$SSH_CONFIG" "$SSH_ALIAS"`); do not disable host-key
checking. Run **only inside the independently verified disposable guest**, in the
extracted source root, as the authorized executing user. The owner supplies
these absolute, private paths and verified values before the run:

| Variable | Required value |
|---|---|
| `SOURCE_ROOT`, `EVPN_SOURCE_ARCHIVE_PATH`, `EVPN_SOURCE_PROVENANCE_PATH` | Extracted committed tree and original archive/receipt outside it |
| `AUTHORIZATION`, `EVIDENCE` | Fresh owner authorization (0600) and its new evidence directory (0700) |
| `BOUNDARY`, `GUEST_VERIFICATION` | Independently retained execution-boundary trust inputs (D40) |
| `ARTIFACTS` | Canonical manifest for the current source, not a verifier output |
| `OWNER_APPROVED_MIN_FREE_BYTES` | Exact owner-approved decimal byte floor |

For a first run, follow the [owner-side Standalone preparation](#standalone-artifact-and-campaign-preparation) below.
For the detailed artifact contracts use the
[image builder instructions](vm-e2e-lab.md#building-ovnovs-from-source),
[Verified Standalone runtime inputs (D34)](../architecture/runtime-dependencies.md#standalone-single-vtep-inputs)
and [Standalone runtime contract](../../tests/e2e/v2/README.md#standalone-single-vtep-topology).
Build `cmd/evpn-node-agent` with the Go toolchain required by `go.mod`, with
`-mod=readonly`, for linux/amd64; use `tools/e2e/build_ovn_image.py --target infrastructure`
with a fresh reference and receipt on the approved guest. The manifest binds
these artifacts to the same committed source and the pinned daemon, CLI and
FRR digest. Do not copy the Kubernetes provider binary into this profile.

Use a new campaign initialized by the owner through `attempt_budget.py init`;
setup reserves its authorized attempt and never initializes or renews it.
Do not use the CLI selector in place of its stable authorization scope.

```bash
set -euo pipefail
umask 077
export EVPN_SOURCE_ARCHIVE_PATH EVPN_SOURCE_PROVENANCE_PATH
cd "$SOURCE_ROOT"
python3 -B tests/e2e/v2/evidence/artifact_input_manifest.py validate --input "$ARTIFACTS"
```

Save each phase's full output separately in a fresh private directory **outside
source and evidence** (use a private temporary directory on the authorized
guest, not a path under the extracted tree). Run the following steps in the same Bash session, one
step at a time; stop on a nonzero exit. `pipefail` preserves the runner status.

```bash
LOG_DIR=$(mktemp -d /tmp/evpn-v2-logs.XXXXXX)
python3 -B tests/e2e/v2/run.py --profile "$PROFILE" --phase setup \
  --authorization "$AUTHORIZATION" --evidence "$EVIDENCE" \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES" --artifacts "$ARTIFACTS" \
  --execution-boundary-baseline "$BOUNDARY" \
  --independent-guest-verification "$GUEST_VERIFICATION" \
  2>&1 | tee "$LOG_DIR/setup.log"
```

Setup verifies Unix peer pidfd capability, pinned runtime inputs, the attempt budget and the execution boundary (D31/D34/D39/D40), reserves the attempt, consumes the
authorization and creates the owned topology. After successful setup:

```bash
python3 -B tests/e2e/v2/run.py --profile "$PROFILE" --phase baseline \
  --evidence "$EVIDENCE" 2>&1 | tee "$LOG_DIR/baseline.log"
python3 -B tests/e2e/v2/run.py --profile "$PROFILE" --phase execute \
  --authorization "$AUTHORIZATION.consumed" --evidence "$EVIDENCE" \
  2>&1 | tee "$LOG_DIR/execute.log"
```

After successful execution, perform the authorized cleanup while its receipt
is still valid:

```bash
python3 -B tests/e2e/v2/run.py --profile "$PROFILE" --phase cleanup \
  --authorization "$AUTHORIZATION.consumed" --evidence "$EVIDENCE" \
  2>&1 | tee "$LOG_DIR/cleanup.log"
```

If setup, baseline or execution fails, stop and retain the original logs and
receipts. Do not repeat setup or reserve another attempt. The owner may run
the guarded cleanup only if the existing consumed authorization and complete
ownership receipt permit it. If that cannot be established, retain the guest
for investigation; never force removal. The cleanup command's exit code alone
is not final acceptance. Inspect the result after cleanup (read-only):

```bash
python3 -B - "$EVIDENCE/$PROFILE-result.json" <<'PY'
import json, sys
with open(sys.argv[1]) as result:
    record = json.load(result)
for key in ("executionStatus", "cleanupStatus", "finalAcceptance", "cleanupEvidence"):
    print(f"{key}: {record.get(key)}")
if record.get("finalAcceptance") != "PASS":
    raise SystemExit(1)
PY
```

Retain the full original evidence, phase logs, source and artifact pins; the
owner reviews the independent cleanup-time semantic acceptance and complete
mandatory contract set. This summary reader is not a new independent verifier.

### Kubernetes Multi-VTEP

[![Kubernetes Multi-VTEP](../uml/multi-vtep-kubernetes-overview.svg)](../use-cases/multi-vtep.md)

- **Expected result:** the Multi-VTEP packet paths and lifecycle/recovery
  contracts, plus Operator reconciliation and secondary CNI DEL/ADD with
  durable identity and unchanged survivor/sibling resources; 17 mandatory
  contracts including cleanup and acceptance. The primary CNI is unchanged.
- **Observed qualification timing:** 67m 15.881s owner total including guest run,
  cleanup, export and host replay on the verified 24 vCPU / 32 GiB VM.
  [Measurements and cache state](functional-qualification-results.md#measured-elapsed-time);
  cold-start duration is not measured.
- **Follow along:** [execution sequence and milestones](v2-profile-execution.md#kubernetes-multi-vtep) · [actual log events](functional-qualification-log-map.md#kubernetes-multi-vtep).

Use the [owner-side preparation and launch recipe](../../tests/e2e/v2/README.md#owner-side-committed-source-preparation-and-evidence-transport)
on the physical host, after selecting the source in step 2. It lists all
required owner-supplied variables, the exact `kubernetes_owner.py launch`
command, and the fresh workspace, toolkit, pins, plan and authorizations.
From the physical host repository, with the owner inputs from that recipe:

```bash
set -euo pipefail
umask 077
OUT=$(mktemp -d)
OWNER_LOG_DIR=$(mktemp -d)
python3 -B tests/e2e/v2/infrastructure/kubernetes_owner.py launch \
  --execute-one-attempt \
  --ssh-config "$SSH_CONFIG" --ssh-config-sha256 "$SSH_CONFIG_SHA256" \
  --ssh-alias "$SSH_ALIAS" --domain-uuid "$DOMAIN_UUID" \
  --domain-xml-sha256 "$DOMAIN_XML_SHA256" \
  --guest-python "$GUEST_PYTHON" --guest-toolkit "$GUEST_TOOLKIT" \
  --guest-plan "$GUEST_PLAN" --plan-sha256 "$OWNER_PLAN_SHA256" \
  --run-id "$RUN_ID" --commit "$COMMIT" \
  --source-archive "$SOURCE_OUT/source.tar" --source-sha256 "$SOURCE_SHA" \
  --output "$OUT" 2>&1 | tee "$OWNER_LOG_DIR/owner-console.log"
```

The wrapper transfers source, prepares the guest, invokes the guarded runtime
once, exports original evidence and independently replays it on the owner
host. It does not create or attest a new VM or issue authorization.

For an already prepared, independently verified guest with the exact source
and fresh pinned plan, the underlying CLI from the extracted source root is
run as root (home `/root`) **inside that guest**, not on the physical host:

```bash
python3 -B tests/e2e/v2/run.py --profile kubernetes-multi-vtep --phase run \
  --plan "$GUEST_PLAN" --plan-sha256 "$OWNER_PLAN_SHA256"
```

This is the same live driver used by the owner envelope, **not** an additional
step after `launch`. Do not run both. Export and independent host replay
remain mandatory. Use the owner recipe rather than manually attempting a
second live run or manually reproducing its cleanup.

With the owner envelope, follow `$OUT/guest-live.log` and retain the separate
owner console, exported archive and pins. Check `V2_HOST_REPLAY` for the
independent verdict and all 17 contracts. A guest `PASS` alone is not final
host acceptance. See the [plan and cleanup contract](../../tests/e2e/v2/README.md#guarded-kubernetes-qualification-entrypoint).

## 4. Follow the network operations in the logs

Keep the selected [profile sequence diagram](v2-profile-execution.md) open
while running. The white SVG preview shows the exact stable marker for each
significant action. Open the full-size image to read it in a dark IDE theme.
Keep the original logs from the recipes above; use the viewer to highlight
the correlated diagnostic records in a second terminal or after the run.

For Standalone, from the repository root, view all four phase logs in order:

```bash
python3 -B tests/e2e/v2/show_events.py --color always --summary \
  "$LOG_DIR/setup.log" "$LOG_DIR/baseline.log" "$LOG_DIR/execute.log" "$LOG_DIR/cleanup.log"
```

For Kubernetes, use the retained guest log (and the separately retained owner
console for transfer, export and host replay):

```bash
python3 -B tests/e2e/v2/show_events.py --color always --summary "$OUT/guest-live.log"
python3 -B tests/e2e/v2/show_events.py --color always --summary "$OWNER_LOG_DIR/owner-console.log"
```

To follow an already-created log during execution in a second terminal:

```bash
tail -n +1 -F "$LOG_DIR/execute.log" | python3 -B tests/e2e/v2/show_events.py --color always -
```

Use the appropriate existing log path for your profile. Stop the viewer
independently when finished. Do not pipe its output back into the original log.
Identifiers and statuses are highlighted; redirected output defaults to plain
text unless color is explicitly forced. For example, find the diagram's
`ENDPOINT.REMOVE` and `ENDPOINT.WITHDRAW_RIB` step IDs in the view, followed by
`ENDPOINT.SURVIVOR` and `ENDPOINT.RECREATE`. These registered markers can be compared with the [actual qualification events](functional-qualification-log-map.md). A `RETURNED` callback can
still be followed by failed validation. Match the profile, run, phase and case
when steps recur. The displayed UTC timestamps and measured duration ranges
are diagnostic; the summary is not a qualification verdict.

The [contract matrix](test-suite-v2-framework.md) explains what is proven;
the [milestone table](v2-profile-execution.md#execution-milestones-and-retained-evidence)
locates the evidence. For troubleshooting start with the first failed phase
and [known limitations](../known-issues/README.md#safe-troubleshooting).
Never bypass a failed trust, provenance, resource or ownership check.

The [functional qualification results](functional-qualification-results.md) report observed cache state, sampled peak disk usage and owner-operated end-to-end timings: 47.360 s and 82.855 s for the Standalone runs (shared preparation 26.849 s separately), and 67m 15.881s for Kubernetes. These are observed totals, not promises. A full cold/cached comparison and independent first-time external-user reproduction remain deferred; use the [qualification checklist](final-qualification.md) for future candidates.

## Standalone artifact and campaign preparation

This is the owner's preparation recipe for both Standalone profiles, not an
implicit part of setup. It requires the independently attested VM and exact
source/archive/receipt selected above, sufficient free space, a trusted
Go toolchain matching `go.mod`, exact pinned executable GoBGP binaries and an
approved local FRR digest reference. Perform all Docker builds and pulls
inside that guest. Recheck the execution boundary and free space at preparation boundaries;
do not start a build if the required capacity is unavailable.

Set `SOURCE_ROOT`, `EVPN_SOURCE_ARCHIVE_PATH`, `EVPN_SOURCE_PROVENANCE_PATH`,
`COMMIT`, `SOURCE_SHA` from the owner-retained source pins. Set `ARTIFACT_DIR`
to a new private absolute directory outside the source tree, `OVN_REFERENCE`
to a new image tag, `GOBGPD` and `GOBGP` to the approved executable paths in a
[verified portable runtime bundle](standalone-runtime-bundle.md).
`FRR_REFERENCE` is the exact digest-qualified reference in the profile
configuration; it must already be present in the guest with its verified
identity. `GOBGPD_SHA` and `GOBGP_SHA` are the approved SHA-256 values in the
[current verified runtime dependency contract (D34)](../architecture/runtime-dependencies.md#standalone-single-vtep-inputs),
not values chosen from the binaries just downloaded. Verify their expected
hashes before executing them. Keep these owner inputs independent of the run.

Before acquisition or building, the owner must also provide `AUTHORIZATION`,
`SCOPE`, `BOUNDARY`, `GUEST_VERIFICATION` and `OWNER_APPROVED_MIN_FREE_BYTES`
as in the shared recipe. The artifact parent directory must already exist.
Run the read-only preparation checks in the same Bash session inside the
guest. They do not consume authorization or reserve an attempt; they also do
not replace the live setup checks. An owner-approved preparation window and
sufficient space for the actual build are still required.

```bash
set -euo pipefail
umask 077
cd "$SOURCE_ROOT"
prepare_guard() {
  python3 -B tests/e2e/v2/infrastructure/execution_boundary_gate.py verify \
    --authorization "$AUTHORIZATION" --scope "$SCOPE" \
    --execution-boundary-baseline "$BOUNDARY" --independent-guest-verification "$GUEST_VERIFICATION"
  python3 -B tests/e2e/v2/infrastructure/execution_boundary_gate.py disk \
    --path "$(dirname "$ARTIFACT_DIR")" --min-bytes "$OWNER_APPROVED_MIN_FREE_BYTES"
  DOCKER_ROOT=$(docker info --format '{{.DockerRootDir}}')
  python3 -B tests/e2e/v2/infrastructure/execution_boundary_gate.py disk \
    --path "$DOCKER_ROOT" --min-bytes "$OWNER_APPROVED_MIN_FREE_BYTES"
}
prepare_guard
```

For a new bundle, acquire the pinned official release first, from the reviewed
source root (use the bundle guide for a cached archive or owner transfer).
Check space again after acquisition:

```bash
umask 077
prepare_guard
BUNDLE_ROOT=$(mktemp -d "$(dirname "$ARTIFACT_DIR")/evpn-bundle.XXXXXX")
BUNDLE="$BUNDLE_ROOT/standalone-runtime"
python3 -B tools/e2e/v2/runtime_bundle.py acquire --directory "$BUNDLE"
python3 -B tools/e2e/v2/runtime_bundle.py verify --directory "$BUNDLE"
GOBGPD="$BUNDLE/gobgpd"
GOBGP="$BUNDLE/gobgp"
prepare_guard
```

```bash
set -euo pipefail
umask 077
export EVPN_SOURCE_ARCHIVE_PATH EVPN_SOURCE_PROVENANCE_PATH
cd "$SOURCE_ROOT"
prepare_guard
mkdir -m 700 "$ARTIFACT_DIR"
printf '%s  %s\n' "$SOURCE_SHA" "$EVPN_SOURCE_ARCHIVE_PATH" | sha256sum -c -
printf '%s  %s\n' "$GOBGPD_SHA" "$GOBGPD" "$GOBGP_SHA" "$GOBGP" | sha256sum -c -
PYTHONPATH=tools/e2e python3 -B -c 'import build_provenance; print(build_provenance.source_record())'
GOTOOLCHAIN=local GOENV=off GOWORK=off GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
  GOCACHE="$ARTIFACT_DIR/go-build-cache" GOPATH="$ARTIFACT_DIR/go-path" \
  GOMODCACHE="$ARTIFACT_DIR/go-mod-cache" GOFLAGS=-mod=readonly \
  go build -trimpath -o "$ARTIFACT_DIR/evpn_node_agent" ./cmd/evpn-node-agent
prepare_guard
python3 -B tools/e2e/build_ovn_image.py --target infrastructure \
  --reference "$OVN_REFERENCE" --receipt "$ARTIFACT_DIR/ovn-receipt.json"
prepare_guard
OVN_ID=$(docker image inspect "$OVN_REFERENCE" --format '{{.Id}}')
```

Compare the image ID to the builder receipt, retain the build log and
artifact hashes on the owner side, and confirm the same-source identity.
Do not overwrite an existing receipt or reuse a receipt for a different
commit. Create the canonical manifest with the maintained producer:

```bash
ARTIFACTS="$ARTIFACT_DIR/standalone-artifacts.json"
python3 -B tests/e2e/v2/evidence/artifact_input_manifest.py create \
  --output "$ARTIFACTS" --source-root "$SOURCE_ROOT" \
  --source-commit "$COMMIT" --source-archive-sha256 "$SOURCE_SHA" \
  --ovn-receipt "$ARTIFACT_DIR/ovn-receipt.json" \
  --ovn-receipt-sha256 "$(sha256sum "$ARTIFACT_DIR/ovn-receipt.json" | cut -d' ' -f1)" \
  --ovn-reference "$OVN_REFERENCE" --ovn-id "$OVN_ID" \
  --frr-reference "$FRR_REFERENCE" \
  --node-agent-path "$ARTIFACT_DIR/evpn_node_agent" \
  --node-agent-sha256 "$(sha256sum "$ARTIFACT_DIR/evpn_node_agent" | cut -d' ' -f1)" \
  --gobgpd-path "$GOBGPD" --gobgpd-sha256 "$GOBGPD_SHA" \
  --gobgp-path "$GOBGP" --gobgp-sha256 "$GOBGP_SHA"
python3 -B tests/e2e/v2/evidence/artifact_input_manifest.py validate --input "$ARTIFACTS"
```

Manifest creation/validation is not an execution-boundary check or final runtime acceptance.
Setup runs the actual artifact verifier before reservation and deployment.
Retain this manifest and its digest; the same prepared set may serve both
Standalone profiles when the source and artifact identities remain unchanged.
Each profile still requires its own unused authorization, campaign binding
and evidence directory.

If the owner has issued the fresh authorization and has not yet initialized
its campaign, initialize it explicitly once inside the verified guest as the
same authorized user. The owner selects the correct `SCOPE` above and provides
`AUTHORIZATION` and `EVIDENCE`. The workspace must be fresh, private and match
the authorization. This command does not create authorization or reserve a run.

```bash
mkdir -m 700 "$EVIDENCE"
python3 -B tests/e2e/v2/infrastructure/attempt_budget.py init \
  --authorization "$AUTHORIZATION" --profile "$SCOPE" --workspace "$EVIDENCE"
```

If a campaign is already initialized, retain its existing ledger and anchor;
do not run initialization as a recovery from a missing or exhausted ledger.
Proceed to the [shared Standalone run recipe](#shared-standalone-run-recipe)
only after owner preparation is confirmed. First-time onboarding remains
owner-assisted: a verified portable bundle removes the need to recover files
from historical campaigns on each VM, but an owner must supply the exact
approved bytes and independent trust inputs.
