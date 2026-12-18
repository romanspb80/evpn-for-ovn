# EVPN-REVIEW-011A: disposable-host migration — BLOCKED

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

This package records the mandatory publication policy and a bounded migration
assessment. It does **not** implement an authorized VM-C execution path.
Neither D01 nor D02 is qualified or retired. Global Phase A remains open.
The [FIX-002 handoff](phase-b-006b-fix-002.md) and
[approved decisions](approved-architecture-decisions.md) remain authoritative.

## Baseline and boundary

HEAD: `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`. The baseline worktree
already contained all changes recorded in FIX-002, including its modified Go
and Python sources, documentation, deleted diagrams, and untracked audit
files. No pre-existing changes were reverted. The five Python suites contain
84/103/33/6/9 declarations, respectively; the previous FIX-002 results are
in [individual outcomes](phase-b-006b-fix-002-outcomes.md). No existing test
module or executable was modified by this assessment.

011A actual change in production/test infrastructure and test declarations:
**0 LOC and 0 declarations removed**. The project-owned VM CLI, guest script,
Vagrantfile and provisioner total 1,055 lines; the VM test file adds 425 lines
and 33 declarations. These are gross conditional retirement candidates, not
net savings: replacement code, retained contracts and all consumers must first
be accounted for. FIX-002 previously passed 202 affected non-VM offline tests
without skips; its selected Go live test skipped and the VM suite was not
rerun. Those are historical results, not tests performed by 011A.

Proposed implementation boundary, not implemented: a small authorization and
host-preflight component invoked at the **actual privileged scenario entry
boundary**, plus narrowly scoped scenario/result adaptations and offline
tests. A wrapper alone would be insufficient. No additional orchestration
module was created: until the boundary and evidence contract are implemented
end-to-end, such a wrapper could falsely imply safe authorization.

### Specific blockers

1. `tools/e2e/operator_secondary_cni.py:main` accepts the
   `--confirm-disposable-host` flag for live runs. The direct
   `tools/e2e/isolated_secondary_cni.py:main` invokes its live runner without
   that flag; `tools/e2e/containerlab.py` and several other maintained shell
   and Python entrypoints have their own execution paths. A new front-end
   cannot prevent direct invocation from bypassing authorization. All
   applicable mutation boundaries must enforce a shared run/host-bound
   authorization and account for nested callers and the existing VM-A path.
2. The existing lock and retained Containerlab lease protect ownership and
   concurrency, not external operator authorization, host identity, local
   daemon identity, token freshness or pre-mutation isolation.
   `vm_lab_guest.sh` checks a VM-specific DMI UUID and guest state, but it does
   not establish authorization of an externally provisioned host. A flag,
   hostname or DMI value alone is not sufficient.
3. Inventory manifest construction in `operator_secondary_cni.py` validates
   the configured archive but also emits `guestVerified: true` and the fixed
   `sha256sum /tmp/evpn-vm-source.tar` command. That VM-specific evidence
   cannot truthfully describe an arbitrary external-host delivery path.
   Its writer and consumers need a verified, compatible migration; no
   production semantics were changed here.
4. Existing `result.json` and inventory manifests, the VM guest exit marker,
   cleanup outcomes and required artifacts have different schemas and
   consumers. No existing single validator was established to reject every
   requested inconsistent PASS, interruption, missing artifact and cleanup
   failure for all replacement scenarios. A nonpromotion claim requires
   real writer/reader integration and negative tests, not a new summary that
   merely echoes status.

These are implementation and qualification gaps, not evidence that a
specific existing VM-A action has performed unauthorized deletion. In
particular, the old caller-level destroy/partial-initialization boundary is
unverified; do not use project-managed destroy for partial or ambiguous state.
The safe response is to leave VM-C **blocked**, not claim a working replacement
or silently weaken the requested boundary. No VM, containers or images were
launched, provisioned, built or removed.

## Required responsibility and trust model

The external provisioner owns host creation, OS provisioning, allocation,
disks, networks, destruction, and partial-creation recovery. The project owns
explicit operator authorization, run and host identity checks, preflight,
source and artifact verification, scenario setup, independent observations,
evidence, and exact run-owned cleanup. Host destruction is not proof of
correct scoped cleanup.

Authorization must be explicit, fresh, one-use and bound to the intended run
and observable host identity; it must be revalidated at the mutation boundary
and before a second scenario. Identity changes, ambiguous inspection, remote
Docker, conflicting workloads, stale state and concurrent operations must
block execution. An operator/provisioner guarantee remains necessary:
software cannot prove the absence of all shared resources or certify that a
host is disposable. Preflight must not install, load modules, prune, clean up,
or reconfigure anything.

## Environment and reusable components

The current documented VM fixture uses Ubuntu 22.04 on linux/amd64, Kind
0.27.0, kubectl 1.32.3, Containerlab 0.79.0 and Go 1.27.3, as pinned in
`deploy/containerlab/vagrant-secondary/provision.sh`. The inventory guest
requires the documented 6.8.0-149 kernel package set and peer-pidfd probe;
other scenarios must not inherit that requirement without justification.
Open vSwitch kernel module, namespaces, local Docker and privileged container
capabilities are required where used. External provisioner prepares them;
the project checks them without mutating the host.

Reuse `build_provenance.source_record` for clean source identity,
`ovn_image.selection` and `validate_receipt` for selected image identity,
runtime/CRI observations, existing ctr and GoBGP digest checks, Containerlab
lease/ownership and exact cleanup, and the inventory artifact manifest.
Local unsigned receipts are not publisher signatures. Evidence directories
must be private, owned and non-symlinked. Minimum free disk is **not yet
established**; the future qualification plan must set an explicit
operator-approved byte threshold after measuring required images, builds,
captures and headroom, and block when it is unavailable or not met.

## Existing command mappings — not authorized VM-C commands

The commands in [FIX-002](phase-b-006b-fix-002.md#evpn-review-011a-handoff-disposable-host-migration)
map `baseline`, `continuity`, `both` and `operator-inventory-type2-two-worker`
to `tools/run-operator-secondary-cni-e2e.sh` and its current arguments.
They remain old scenario entrypoints, **not sufficient VM-C authorization**.
The `both` replacement must retain each exit, attempt continuity after a
baseline failure only when identity, isolation and cleanup still pass, and
report failed/blocked/incomplete distinctly; no aggregate PASS is possible
unless both required outcomes and cleanup evidence validate.
Gap cases H052/H053/H054/M010 remain explicit opt-in.

No artifact reuse, lifecycle improvement, new performance instrumentation, or
execution-time reduction was implemented. The [cost report](test-execution-cost-optimization.md)
records existing reusable pins and a measurement plan. The
[retirement manifest](vm-retirement-manifest.csv) is a projection, not a
deletion authorization.

## EVPN-REVIEW-011B qualification handoff

**Not executable yet:** first implement and offline-verify the missing
authorization, scenario enforcement, source/evidence migration and semantic
nonpromotion boundaries above. Obtain separate owner approval for the exact
external host and all privileged/live actions. Specify an operator-approved
minimum free-byte threshold; do not invent one from the historical 128 GiB
sparse-disk setting.

For each of two independent clean-room runs on the same final candidate
commit, use a distinct fresh authorization/run identity and private evidence
directory, no mutable runtime sharing, and independently verify:

1. Host/run authorization; wrong/stale/reused authorization, changed host,
   remote Docker, existing workloads and failed inspection reject before any
   mutation. Verify local daemon, kernel, namespace and peer-pidfd capability.
2. Source commit/archive and image receipt/actual runtime identity; explicit
   ctr and GoBGP digest pins; free space and existing lease/ownership state.
3. Baseline, continuity and the combined outcome contract, including a failed
   first scenario and a blocked second when cleanup or preflight is unsafe.
4. Inventory Type-2 two-worker run with its normal default gap scope; verify
   required artifacts, checksums, independent packet/runtime observations,
   no false PASS and cleanup. Exercise selected gaps only with explicit
   authorization and selection.
5. Real guarded OVSDB transaction and independently observed UUID absence;
   exact foreign-state preservation and run-owned fixture cleanup. Offline
   mocks do not establish atomicity.
6. Interrupt/failure paths, evidence retention, elapsed times, filesystem
   before/peak/after, attributable Docker/cache usage where possible,
   evidence size, immutable artifact reuse and residual-growth explanation.

Stop on insufficient disk, failed authorization, conflicting or ambiguous
environment, unexpected growth, cleanup failure, foreign mutation, or invalid
or incomplete evidence. Never destroy the host as a substitute for these
checks. Migration qualification is distinct from release qualification.
