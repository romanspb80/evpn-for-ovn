# EVPN-REVIEW-011A: execution cost and lifecycle

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

The owner reports approximately **16 hours** for the full execution cycle.
Its exact scope, component wall times, peak/residual disk, retained-evidence
size and current hardware are **UNKNOWN**; no fresh live measurement was run.
This is not a measured improvement, a new release policy or authorization to
remove coverage. The proposed targets below require measurement and owner
approval. The [VM-C report](disposable-host-migration.md) records why the
replacement is not yet implemented.

## Bounded cost-driver evidence

| Driver | Evidence and classification | Runtime / disk effect |
|---|---|---|
| VM provisioning | `tools/vm-e2e-lab.py` creates Vagrant/libvirt guests and `deploy/containerlab/vagrant-secondary/provision.sh` installs and pins tools. `vm_lab_guest.sh` invokes the underlying scenarios. **CONFIRMED_BY_SOURCE**. | Repeated per VM creation, not necessarily per scenario. Duration and allocated/used disk **UNKNOWN**. |
| Source transfer | VM source command writes/transfers a committed archive; `build_provenance.source_record` also creates a temporary Git archive to hash clean checkout. **CONFIRMED_BY_SOURCE**. | Duplicate work when both boundaries execute; byte and time savings **UNKNOWN**. Separate observations may still be necessary. |
| Base OVN builds | `build_ovn_image.py` builds on invocation and offers `--no-cache`; scenarios inspect and reuse an existing exact base image. **CONFIRMED_BY_SOURCE**. | Rebuilding the base for every scenario is **not established**. Docker layer reuse and measured costs **UNKNOWN**. |
| Derived images and Go builds | `IsolatedSecondaryCNI.build` compiles Node-Agent and CNI and builds a separately owner-labelled agent image each run. **CONFIRMED_BY_SOURCE**. | Baseline plus continuity repeat this work; Go/Docker caches may reduce actual work. Duration and unique layer cost **UNKNOWN**. Reuse requires identity and ownership redesign. |
| Kind / Containerlab / OVN | `IsolatedSecondaryCNI.provision` calls `lab.up`, loads exact OVN and agent image archives on Kind nodes, and deploys secondary OVN. Each separate run repeats setup. **CONFIRMED_BY_SOURCE**. | Potential savings **ESTIMATED**, unquantified. Mutable topology reuse is not approved and may contaminate lifecycle evidence. |
| Historical aggregate | `multi_node_acceptance.py` sequentially invokes separate R4/R3/H1 labs and records start/end timestamps. R4 strict RT and foreign IPv4 witnesses have incompatible policy needs. **CONFIRMED_BY_SOURCE**. | Do not merge these fixtures merely to save time. Historical component timing totals are **UNKNOWN** absent a comparable retained execution bundle. |
| Image/archive transfer | `ovn_image.load_kind_image` creates a temporary Docker image tar per call, validates its config digest and independently checks each Kind node CRI identity. **CONFIRMED_BY_SOURCE**. | Temporary disk amplification **ESTIMATED**, peak bytes **UNKNOWN**. Removing per-node observation would weaken evidence. |
| Polls, retries and captures | One-second polling, bounded retries and capture duration exist in the source; inventory capture limits include `INVENTORY_CAPTURE_LIMIT=12` and `INVENTORY_CAPTURE_MAX_SECONDS=120`. **CONFIRMED_BY_SOURCE**. | Whether waits dominate runtime and whether all evidence is bounded in size are **UNKNOWN**. Never reduce completeness checks by assuming a faster convergence. |
| Retained VM disks, images and diagnostics | VM guide defines a 128 GiB *sparse* guest disk and box cache; scenario code retains evidence and uses exact owned image cleanup after lab teardown. **CONFIRMED_BY_SOURCE**. | Allocated and residual bytes **UNKNOWN**. Host Docker/libvirt space cannot be attributed to this project by default. Failed cleanup or retained lease requires manual inspection. |

No evidence examined establishes the owner's 16-hour breakdown as a measured
per-phase time or a measured peak disk figure. Declaration consolidation is
not runtime optimization.

## Proposed execution tiers

These are proposed labels and budgets, not a change to release acceptance.
The [execution-path inventory](e2e-execution-paths.csv) contains actual
entrypoints and dependencies.

| Tier | Proposed scope and entrypoints | Target |
|---|---|---|
| T0 unit | Go protocol/state/configuration and pure Python parser/ownership tests | 1–3 min |
| T1 offline integration | reconciliation, synthetic inventory/evidence and component-interaction tests | 3–10 min |
| T2 live smoke | future separately selected BGP, Type-2, OVN/OVS, bidirectional forwarding and scoped cleanup; existing component fixture alone is not equivalent | 10–20 min |
| T3 functional E2E | `run-operator-e2e.sh`, `run-operator-type2-e2e.sh`, standalone flags, isolated and Operator secondary CNI, and required FRR/GoBGP interoperability | 30–60 min |
| T4 security/lifecycle integration | `cross_domain.py` R4 strict RT; H054 and outage cases; `final_drain.py` H1; foreign preservation, withdrawal and cleanup | 30–90 min |
| T5 opt-in research | R3 `remote2_restart.py`, controlled cross-chassis mobility and other explicitly experimental paths | No fixed target |

Some entrypoints contain more than one tier; listing them does not make all
their subcases routine or mandatory. Do not silently include T5 or make R4/H1
new release gates. Target routine validation 10–30 minutes, one release cycle
2–4 hours, peak disk at least 50% lower, no unexplained residual growth, and
eventual net infrastructure reduction. All are **unachieved and unmeasured**;
independent clean-room repetitions are accounted separately.

## Reuse and isolation

First consider reusing clean commit archives, exact image digests and pinned
executables with independent verification; immutable artifacts can be reused
without copying when access and identity are trustworthy. Separate host and
runtime/CRI observations remain required. Reusing the owner-labelled derived
image would require a new ownership/cleanup contract, not simply omitting its
build. Mutable Kind/Containerlab reuse requires explicit reset, identity,
lease, isolation and no cross-test contamination verification. Strict RT and
foreign-route witness fixtures remain separate. Never share mutable state
between independent clean-room qualification runs. No reuse improvement was
implemented in this package; runtime and disk savings are unknown.

## Resource lifecycle and retention

| Category | Ownership / creation / lifetime | Reuse, cleanup, failure and verification |
|---|---|---|
| A immutable cache | Verified source archives, pinned images and executables, provisioned outside or explicitly owned by a run. | Reuse only after digest/identity verification. External owner controls cache retention; never prune shared layers. Failed verification blocks execution. |
| B run-owned temporary | Containerlab/Kind resources, run-owned image/tag, namespace/process receipts, temporary transfer tar and staging. | Exact IDs/labels/receipt and lease, scoped cleanup after evidence; preserve ambiguous resources and report failure. Independently re-inventory; never infer cleanup from command exit alone. |
| C qualification evidence | Required manifests, checksum, attributed packets, source/runtime identity, ownership and cleanup observations; private run directory. | Preserve until owner retention policy permits removal; verify checksums and semantic completeness. Failure/incomplete capture cannot pass. |
| D optional diagnostics | Logs and extra PCAPs in run-owned evidence. | Propose operator-configured size/time limits and explicit truncation markers, retaining failed-run diagnostics. If a limit affects required observations, report incomplete/failure, never PASS. No limit is newly implemented. |
| E historical evidence | Existing validation records and owner-retained archives. | Never automatically delete or rewrite; external owner manages retention. |
| F foreign resources | Non-run-owned Docker, OVN/OVS, namespace, process and host state. | Never change/delete; independently compare applicable before/after identities. Abort on ambiguous ownership. |

Do not delete by age, name prefix or inactivity. No global Docker prune,
image/cache wipe, host/network reset, VM disk/snapshot deletion or destructive
cleanup was executed.

## Lightweight measurement plan

Future authorized runs should record monotonic start/end for provisioning,
build, validation and cleanup, plus total wall time. Use existing scenario
logs and result files, `/usr/bin/time`, `df -B1` for the relevant filesystems
before and after, and a low-frequency external read-only `df` sample for a
peak *observed* value. Record mount/device and sample interval; filesystem
usage is not project-attributed and sampling can miss transient peaks.
After the run, use `du -sb` only on the exact owned evidence/staging
directories; preserve evidence and avoid recurrent full-tree scans. If
available, `docker system df -v` is a read-only aggregate snapshot, but shared
layers and cache make attribution and summation uncertain; do not double
count layers. Capture before/after Docker image, writable-layer, build-cache
and volume observations and record reused versus built IDs from receipts.
Use existing phase logs or instrument actual phase boundaries in a separately
verified implementation; do not invent absent timing measurements.

Measure each run's retained evidence size, cleanup result, known retained
resources and unexplained residual delta. Repeat independently on the same
candidate commit. None of these live measurements were executed here.

## Prioritized subsequent work

| Priority / package | Burden and expected effect | Retained contracts / prerequisites |
|---|---|---|
| P0 / 011A completion then 011B | VM orchestration footprint potentially removable after replacement; timing/disk benefit **UNKNOWN**. | Host authorization, semantic evidence, nonpromotion, exact scoped cleanup and two separately authorized live clean-room runs. |
| P0 / 012A | Reduce repeated derived builds and compatible provisioning; runtime and peak disk benefit **ESTIMATED**, not measured; LOC impact unknown. | Exact image/source ownership, independent observations and safe reset; no reuse across clean-room runs. |
| P0 / 012B | Retire historical aggregate/runners only after contracts transfer; runtime/disk and LOC savings unknown. | R4 strict RT, R3, foreign witnesses and independent H1 barrier; migration/compatibility and live qualification. |
| P1 | Keep research opt-in, bound optional evidence, consider safe topology reuse and separately verify legacy direct backend dependencies. | No release-scope changes or lost captures; backend removal separate package. Benefits unknown. |
| P2 | Cosmetic test consolidation/naming or small helper refactors. | Preserve meaningful logical cases; no runtime claim based on declaration count. |

## D09 follow-up

`inventory_negative_publications` has only its offline test as tracked caller.
Its worker, VTEP and numeric inventory/publication revision mutations and
digest recomputation are checked offline. H054 independently constructs
node-UID, VTEP, stale-revision and same-revision-digest proposals, verifies
rejection and unchanged publication/reservation/journals, and checks survivor
state. These are related but not identical invocation boundaries. The helper
is a **separate conditional cleanup candidate**, not proven independently
required live coverage and not removed or rewritten here. Check external
consumers and map exact offline validation before any later removal.
