# EVPN-REVIEW-014A: product-driven Test Suite V2 design

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Design and partial implementation; not qualified.** Lab A has partial
offline-verified work; Labs B and C remain proposed. Global Phase A remains
open. The earlier owner-reported Q1.10.9b checkpoint suspended Test Suite V2
implementation and live qualification at
`APPARMOR_CAUSAL_EFFECT_CONFIRMED`: AppArmor confinement affected the
isolated diagnostic configuration. This does not qualify Lab A or prove that
the original Containerlab failure had exactly the same cause.
Subsequent [Engineering Run #6](../../known-issues/engineering-findings.md#lab-a-cli-alignment-and-engineering-run-6)
reached the mandatory GoBGP readiness gate but failed afterward; full
qualification remains pending.
The [contract matrix](test-suite-v2-contract-matrix.csv) and
[014B handoff](test-suite-v2-014b-plan.md) are part of this proposal.
The owner's V2 strategy supersedes the incremental historical-runner approach,
not the [approved D01–D09](approved-architecture-decisions.md), existing
release acceptance or historical evidence. D01/D02 remain
`APPROVED_NOT_IMPLEMENTED`. The [011A assessment](disposable-host-migration.md)
records unresolved VM-C gaps; none is claimed fixed here.

## 014C.4 implementation update (offline)

Current standalone implementation uses a unified Lab A/Lab B suite architecture
under `tests/e2e/v2/standalone/`:

- `suite_contracts.py`: one authoritative contract catalog and applicability
  matrix for Lab A, Lab B and future Lab C profile boundaries.
- `suite_runner.py`: one common contract resolver/executor and one shared D38
  semantic acceptance validator.
- `suite_cases.py`: shared executable product test implementations and strict
  observation validators consumed by both Lab A and Lab B.
- `suite_execution.py`: shared executable-case wiring consumed by both
  `test_standalone.py` and `test_lab_b.py`.
- `suite_acceptance.py`: common cleanup-time acceptance update for both
  `cleanup.sh` and `cleanup_lab_b.sh`.
- `attempt_budget.py`: shared D39 campaign attempt-reservation enforcement used
  by `setup.sh` and `setup_lab_b.sh` before live topology mutation.

Lab C remains a documented future boundary only in this milestone; no
Kubernetes deployment implementation or live qualification is claimed here.
Default Gateway EVPN extended-community semantics remain outside the approved
product contract in this milestone (D36); standalone FRR profiles keep ordinary
workload Type-2 advertisement (`advertise-all-vni`) and intentionally do not
enable `advertise-svi-ip`.

## Product use cases and boundaries

Primary sources: [use cases](../../use-cases/README.md),
[capabilities](../../project/capability-matrix.md),
[deployment](../../guides/deployment-and-integration.md),
[topologies](../../guides/network-topologies.md),
[reliability](../../guides/reliability-and-lifecycle.md), and
[v0.1.0 release](../../release/v0.1.0.md). The release is **experimental**,
not production-qualified. The reported historical final acceptance inventory,
revision and bundle are not present; its reported pass is not a V2 result.

| User objective / maturity | Deployment, topology and dependencies | Control plane, dataplane and lifecycle boundary |
|---|---|---|
| Single-VTEP OVN-to-External EVPN Integration: intended architecture; experimental implementation and bounded external-peer results | One participating OVN-side VTEP, local workload, Node-Agent and attested GoBGP speaker, plus one distinct external EVPN domain. External BGP speaker and VTEP are distinct roles even when co-located. | Authorized Type-2 export and policy-checked import; attributed bidirectional external VXLAN packets and exact owned retirement. Importer manages owned Netlink integration state, not SBDB or OVS flow programming. |
| Multi-VTEP OVN-to-External EVPN Integration: intended architecture; full use-case qualification remains open | One OVN domain and common logical network/NBDB/SBDB, multiple chassis with per-chassis VTEPs, Node-Agents and GoBGP speakers, plus one distinct external EVPN domain. | Distributed external Type-2 processing and VXLAN through each participating VTEP; native OVN intra-domain forwarding remains independent. The directly peered two-chassis fixture lacks a distinct external domain and is supporting evidence, not equivalent qualification. |
| Kubernetes Operator and CNI integration: experimental deployment and workload mechanisms for the above, not a third networking use case | Kind-like Kubernetes, project-owned OVN/OVS (one OVN domain), Multus, CNI-serving Node-Agent, NAD and Operator with `k8gobgp`; external-OVN profile requires agent. | ADD/CHECK/DEL and native OVN Geneve are distinct from selected Type-2/VXLAN. Preserve primary CNI and installation-owned resources. Operator readiness alone proves neither BGP nor forwarding. Bounded two-worker per-external forwarding does not qualify the full Multi-VTEP lifecycle. |

`cmd/evpn-node-agent/main.go` exposes separate standalone import/export and CNI
modes; `cmd/evpn-cni` and `deploy/operator/main.go` are distinct production
entrypoints. Standalone does not start a CNI service. GoBGP is the selected
engine, OVN/OVS the forwarding foundation; platform independence concerns
orchestration, not removal of OVN. OVN-Kubernetes and Neutron adapters,
independent OVN-domain interconnection and Type-5 are planned/out of scope;
do not promote them. Mobility is research, not seamless or zero-loss support.
API-unavailability and orphan/missed-DEL acceptance remain incomplete.

## Layers and scenario allocation

Required below means a proposed V2 scenario's selected contract. The Lab B
release-profile contracts below are owner-specified; other release profile
composition remains an owner decision. R4 and H1 are not automatically mandatory.

* **Unit:** preserve current Go/Python tests for Type-2 encoding, RD/RT/VNI,
  parsing, route choice, policy, fencing, ownership/incarnation, revision,
  reconcile/journal/retry, CNI input, configuration, cleanup selection and
  result validation. Fakes establish decision logic only.
* **Focused real integration:** actual GoBGP API/AddPath/withdrawal, kernel
  Netlink/peer credentials and peer-pidfd/process identity, Kubernetes API
  semantics, privileged CNI staging and a guarded OVSDB transaction with an
  independent UUID read. Use the smallest separately authorized fixture;
  fakes do not prove transaction atomicity, kernel or packets.
* **Full E2E:** only paths combining deployment, real control plane and
  forwarding whose interaction cannot be established at lower layers.

| Family | V2 location and distinct justification |
|---|---|
| E2E-01 standalone Type-2 | Lab A: actual non-CNI runtime, attested GoBGP, authorized OVN endpoint, distinct external domain with peer and VTEP, bidirectional attributed VXLAN, exact withdrawal/re-add, survivor and independently verified cleanup; individual mocked route or API tests cannot establish the complete path. |
| E2E-02 Multi-VTEP external integration | Lab B: two independently identified chassis with separate agent/speaker identities and endpoint ownership on common NB/SB, plus a distinct external EVPN domain. Both per-VTEP external paths and native OVN inter-chassis forwarding are independently mandatory. Single-node tests cannot establish these contracts. |
| E2E-03 Operator / secondary CNI | Lab C: real Operator reconciliation, worker inventory/activation, authenticated CNI ADD/CHECK/DEL, primary preservation and selected worker-local external forwarding. Real pods, process/peer identity, control plane and packets interact; unit reconciliation cannot establish it. Inter-worker Geneve is separate; do not assert generalized EVPN worker-to-worker lifecycle. |
| E2E-04 recovery | Node-Agent restart with independent route/receipt/packet observation is mandatory in B; speaker restart and other profiles are selected separately where full interaction is needed. Identity decisions and stale replay are unit; actual peer/process and API semantics are focused integration. API outage/missed DEL remain separately selected incomplete cases, not a new general availability guarantee. |
| E2E-05 security | Strict RT R4 and unauthorized node/VTEP/revision H054 use focused security integration with actual enforcement and independent no-mutation observations. Select full C only when publication, worker and dataplane interaction needs it. R4/H054 retain existing opt-in/acceptance boundaries. |
| E2E-06 withdrawal/drain | Ordinary exact withdrawal/re-add and survivor packet observation inline in A and B; exact cleanup real transactions in focused integration and independently verified absence in each E2E fixture. H1 drain/shutdown has an independent observer/barrier, separately selected; no automatic release promotion. |

The [matrix](test-suite-v2-contract-matrix.csv) groups migration contracts and
their observations. Local OVS endpoint-flow count is diagnostic (D08); the
remote flow, required tunnel counter advances, attributed bidirectional
packets and other forwarding invariants remain mandatory when applicable.
Historical OVN-version-specific ARP suppression/no-stale-reply is not implied
by ping with static neighbor bootstrap; retain as separately selected
version-feature integration pending a verified replacement and scope decision.

## Minimal topology proposal: three profiles, not six deployments

Three is a design sufficiency hypothesis; concrete fixture feasibility and
minimum resources require 014B–014D verification. Small real integrations are
not additional always-on E2E laboratories.

| Lab | Nodes and networks / pins | Order, reset, privilege and independent observations |
|---|---|---|
| A — Single-VTEP OVN-to-External EVPN Integration | One participating OVN/OVS chassis/VTEP, NB/SB and northd, actual standalone agent and GoBGP, one local workload, and one distinct external EVPN domain with BGP speaker, VTEP and workload on an isolated underlay. Peer and VTEP may coexist but have independently observed roles. Use existing pinned OVN receipt and FRR image digest from `ovn_image.py` and `containerlab.py`; pin agent/GoBGP executable and configuration. No Kind required in the target design; feasibility of extracting existing Kind-dependent shell fixture is unproven. | Preflight, provision owned fixture, verify identities, real session/import/export, bidirectional VXLAN, exact withdrawal/re-add, scoped survivor and exact cleanup with independent absence. Root/network namespace, local Docker and OVN/OVS capabilities required. Observe route at peer, owned Netlink, endpoint-attributed underlay/endpoint captures and counters separately. Revalidate identity and receipts before every mutation; no broad deletion. |
| B — Multi-VTEP OVN-to-External EVPN Integration | One OVN domain with common logical network, NB/SB and northd; at least two independently identified OVN/OVS chassis, each with a local workload, Node-Agent, GoBGP speaker and VTEP. One distinct external EVPN domain contains external BGP speaker, VTEP and workloads; the speaker and VTEP are distinct roles and may be co-located. Native OVN and external VXLAN underlays are independently observable. Pinned images and binaries as A. | Both chassis must connect externally through their own VTEPs; native inter-chassis OVN forwarding is separately required. Use one coherent lifecycle with focused assertions, independent observers and controlled failure boundaries as specified below. Reuse an A-compatible template only when its non-CNI identity and ownership are genuine; otherwise use a separate fixture. |
| C — Kubernetes Operator and CNI Integration | One Kind control plane and two workers, one OVN domain with OVN/OVS, actual Operator, CNI-serving agents, Multus/NAD, `k8gobgp`/GoBGP, external FRR peer and VTEP for selected external connectivity; primary CNI intact. Existing `kindest/node`/FRR digests and OVN receipt, pinned CNI/ctr/GoBGP identities as applicable. | Privileged local Docker/namespaces and kernel peer-pidfd. Provision once for compatible baseline, check Operator lifecycle, workload and resource ownership and ADD/CHECK/DEL with Geneve then selected Type-2 packets. For injections use a verified reset or fresh isolated fixture; verify primary and independent foreign switch, route/DB/OVS/kernel identities and scoped cleanup with independent observations. Do not equate pod readiness with connectivity. |

### Lab B mandatory release-profile contracts

The three traffic pairs below are independently required, in both directions.
Capture attributed endpoint and underlay packets and the associated tunnel
identities/counter advances; verify the expected external VTEP path, not just
endpoint reachability.

| Traffic pair | Required path |
|---|---|
| Workload A and external workload | External VXLAN through OVN-side VTEP A and the external VTEP |
| Workload B and external workload | External VXLAN through OVN-side VTEP B and the external VTEP |
| Workload A and workload B | Native OVN intra-domain forwarding between chassis, independently of external EVPN |

Independently observe each chassis's advertisement and exact endpoint route
ownership, and the external route imported on each participating chassis.
Check OVN/native forwarding state remains intact and that neither chassis
attributes another chassis's endpoints to itself. Do not infer native
forwarding from external connectivity, or the reverse.

In the same lifecycle, withdraw and re-add the exact affected route, verify
independent route absence and reappearance, and check unaffected sibling
routes and connectivity throughout. Restart a Node-Agent, verify identity,
ownership and route reconciliation and restored affected packet paths while
independently checking unaffected sibling connectivity. Do not assume the
affected endpoint automatically fails over through another VTEP. Finish with
exact receipt-scoped cleanup and independent verification of owned-resource
absence and foreign survivors. A failure or uncertain reset blocks later
mutations rather than promoting partial observations.

Classical EVPN multihoming, ESI/DF, automatic endpoint failover through
another VTEP and generalized cross-chassis endpoint mobility are outside
baseline release acceptance; controlled mobility remains research-only.

Reusing B for A is conditional on a true independent non-CNI single-chassis
entrypoint, not merely running a standalone helper inside Operator. Existing
`standalone-export-smoke-test.sh` is an opt-in extension of an already
provisioned Operator/Kind fixture; copying its assumptions does not create A.
R4 strict RT and foreign-route IPv4 witness need incompatible policies and
separate mutable fixtures. No mutable state crosses independent clean-room
qualification runs. Each group rechecks isolation, lease, baseline and
owned-resource absence after failure before proceeding; otherwise next case is
BLOCKED, not skipped as successful.

## Execution, safety and proposed files

Python is a pragmatic fit for existing provenance, evidence and Containerlab
validators; Go continues for product unit and real integration tests. A small
shell launcher may delegate to a Python entrypoint; no new framework or
dependency is needed. Proposed files are a ceiling of responsibilities, not
implemented APIs:

| Proposed file | Responsibility / reuse and necessity |
|---|---|
| `tools/e2e/v2/standalone.py` | One explicit Lab A scenario and the only V2 live entrypoint in 014B. Extract small applicable standalone/FRR observations, not the existing 800-line inherited Operator setup. |
| `tools/e2e/v2/host.py` | Shared host/run authorization, read-only preflight and lease context. Existing `containerlab.exclusive`/ownership lease is useful but lacks authorization; VM DMI and confirmation flags are insufficient. |
| `tools/e2e/v2/result.py` | One small producer/semantic validator for the V2 result and checksum references. Existing per-scenario result/manifest validators supply primitives but no one current reader enforces the cross-scenario acceptance contract. |
| `tools/e2e/v2/test_host.py`, `test_result.py`, `test_standalone.py` | Offline tests of real boundaries, mutation spies, result producer/reader and scenario identity wiring. Reuse existing unit tests; do not reproduce the legacy suite. |
| Later `tools/e2e/v2/multichassis.py`, `operator.py` | Two independent explicit entrypoints only when their slices are implemented; import shared primitives rather than a runner hierarchy. |

Use `build_provenance.py` clean source/archive validation, `ovn_image.py`
receipt and runtime/CRI inspection, `containerlab.py` lease/owned inventory
and scoped teardown only after validating their call assumptions. Reuse
`external_frr.py` packet decoding/route validation and `foreign_witness.py`
guarded command construction plus independent read where compatible; extract
small functions if import would pull in an entire fixture hierarchy.
Historical code is not protected merely because V2 imports it.

External provisioner supplies and destroys a dedicated Linux host/VM, network
and disks. The project verifies identity, isolation, local Docker, provenance,
lease, run-owned setup/cleanup and evidence; neither VM creation nor software
inspection proves disposability. Operator issues a fresh one-use explicit
authorization bound to an independently obtained host identity, unique run
ID, scope, expiry and nonce. Store in a root-controlled private location; reject
symlinks, wrong owner/mode, stale/reused credentials and ambiguous identity.
Host identity must include boot-scoped kernel identity and a verified local
Docker endpoint/daemon identity, not hostname, environment, DMI or flag alone.
External provisioning attests the dedicated kernel/host, no shared mounts or
resources; fail closed if observable namespace, daemon or isolation checks
cannot support that assertion. The exact platform identity primitives and
privileged/unprivileged handoff must be proven in 014B, not assumed portable.

The V2 scenario obtains an exclusive lease, atomically consumes authorization,
then verifies immutable run-bound context at **each project-controlled
privileged mutation function**, including build, lab up/down, process,
network, OVN and evidence cleanup actions. Nested helpers receive a validated
context bound to the held lock, boot/daemon, scope and process lifetime; an
environment variable or inherited descriptor alone is not proof. Direct calls
to V2 mutators without that context must fail before subprocess or mutation.
Revalidate before each scenario and before teardown; identity changes stop
mutation and retain evidence/resources for manual handling. Crash leaves a
non-reusable nonce and an unresolved lease; never automatically release or
delete ambiguous state. A separate explicitly authorized recovery protocol is
needed for interrupted runs.

V2 must not call legacy public CLI or shell functions that mutate outside this
boundary: extract guarded operations or keep them unqualified until migrated.
`tools/e2e/containerlab.py` CLI, isolated/Operator secondary CNI entrypoints,
`tools/run-operator*.sh`, `tools/run-cni*.sh`, framework, historical
aggregate/research runners and VM CLI are **not protected by V2**. Restrict
their use operationally to separately authorized legacy environments; migrate
or retire each relevant consumer before claiming whole-suite protection.
Arbitrary root can bypass test controls: this is a trusted-operator safety
boundary, not a security sandbox against a malicious administrator.

Offline negatives: missing/wrong/stale/reused authorization, host/boot/daemon
change, remote/shared Docker, shared namespace/mount, conflicting workloads
including stopped containers, invalid lease or nested context, concurrent
run, insufficient disk, unavailable inspection, invalid provenance, direct
mutator invocation and interruption. Assert no privileged subprocess or state
mutation; include good control and actual entrypoint/mutator dispatch tests.
The external guarantees cannot be tested into existence.

## Results, evidence and resources

One versioned `result.json` per scenario references an immutable private
manifest of required artifact paths, sizes and SHA-256; reuse existing manifest
hash/regular-file validation after semantic compatibility is proven. It
contains scenario/run ID, source commit/archive and dirty status, pinned and
observed executable/image identities, individual required contract outcomes
and independent observation references, exit/interruption state, required
artifact set, exact cleanup outcome/independent absence, final status and
phase timing/disk measurements with unavailable values explicit. No
`guestVerified` or fixed VM archive path on external hosts. A local receipt
is not an independent publisher signature.

Producer starts `INCOMPLETE`; atomically finalizes only after evidence and
cleanup. Validator takes the scenario's fixed required-contract and artifact
set, checks status/exit consistency, identity, manifest checksum, files and
actual observations; self-reported PASS or archive integrity alone is not
acceptance. PASS requires every required contract PASS, successful execution,
complete independent evidence and successful independently verified cleanup.
FAILED, SKIPPED, BLOCKED, interrupted, absent, tampered or unknown required
work cannot pass. Optional diagnostics are distinct; truncation of required
captures is incomplete/failure. For a `both` replacement preserve individual
results/exits, revalidate safety after baseline failure and attempt continuity
only when safe; blocked or partial aggregate is never PASS. Historical formats
remain untouched, and qualification results are distinct from release decisions.

Reuse immutable commit archives, exact image digests and verified binaries
across compatible groups, with independent runtime identity checks; build once
per verified identity, never share mutable state across clean-room runs.
Avoid duplicate archives only when both delivery and integrity boundaries
remain verified; avoid image tars only with an equally verified Kind/CRI load.
`ovn_image.load_kind_image` currently validates tar and each node; do not drop
that evidence. Containerlab lab state, labeled images, ports, networks, process
and namespace resources are run-owned by exact receipt/ID. Collect diagnostics
before exact teardown; independently inventory absence and foreign survivors.
Foreign state, shared images, caches and historical evidence are never pruned.
Optional PCAP/log limits must mark truncation and cannot suppress required
evidence. The [cost report](test-execution-cost-optimization.md) specifies
retention classes and measurement limitations.

Instrument monotonic provision/build/validation/cleanup/total boundaries;
record filesystem/device free bytes before/after, sampled peak and interval,
owned evidence bytes, observed cache/images and residual delta without
claiming shared Docker layers are project-owned. Minimum free-byte threshold
must be set by the owner from measurements; fail closed when unknown.
Owner reports ~16 hours; phase times, peak/residual disk and achieved savings
are unknown. Provisional targets: offline ~10 minutes or less, smoke 10–20
minutes, one release cycle 2–4 hours, measurable peak reduction >=50%, no
unexplained residual growth. None is established or changes acceptance.

## Implementation and retirement sequence

| Package | Deliverable and bounded retirement opportunity |
|---|---|
| 014B — **complete; Lab A committed-source qualified** ([record](test-suite-v2-014b-qualification.md)) | Lab A standalone vertical slice, VM-C boundary, provenance, result and exact cleanup; offline verification then separately approved live qualification. Retire only individually replaced standalone helpers/gates after contract, consumers and qualification match. |
| 014C — **ready to begin** | Lab B distinct external domain, both per-VTEP external paths, independent native OVN forwarding and chassis/speaker ownership, lifecycle and control/packet observations; then mapped multichassis legacy pieces may retire. |
| 014D | Lab C Operator, secondary CNI, primary preservation and inventory with separately selected gaps; then mapped Operator/isolated runners may retire only after coverage and qualification. |
| 014E | Required focused real integration for security, recovery, transaction and H1 barrier; R3/mobility remain research. Migrate aggregate contracts before retiring `multi_node_acceptance.py` or its dependencies. |
| 014F | Coverage closure, separately authorized two independent clean-room runs at the same final candidate commit, distinct host/run identities and evidence, no shared mutable state; independently verify semantic results and cost. This is separate from changing release acceptance. |
| 015 | Remove remaining replaced historical runners/gates and VM CLI/guest/Vagrant/VM tests only after their individual contracts, compatibility mapping, consumers, safety and qualification are verified; preserve historical records. D06 backend removal remains a separate package. |

Concrete migration targets, not claims of equivalent coverage today:

| Existing entry/contract | V2 destination before conditional retirement |
|---|---|
| `EVPN_STANDALONE_EXPORT_SMOKE`, `EVPN_STANDALONE_COHOST_SMOKE` and `tools/lib/standalone-export-smoke-test.sh` | 014B Lab A non-CNI identity, Type-2, packets, exact withdrawal/re-add and survivor; co-host isolation needs its own verified control, not inferred from A. |
| `EVPN_STANDALONE_MULTICHASSIS_SMOKE` / `EVPN_STANDALONE_LIFECYCLE_SMOKE` and `standalone-multichassis-test.sh` | 014C Lab B distinct chassis/speaker/receipt, packets, restart and cleanup; controlled move remains research, not a routine requirement. |
| `run-cni-isolated-secondary-e2e.sh`, `run-operator-secondary-cni-e2e.sh` and VM `baseline` / `continuity` / `both` / `operator-inventory-type2-two-worker` | 014D Lab C CNI, authenticated continuity, inventory and per-worker forwarding; 014B result primitives plus later per-case semantic results and safety revalidation for `both`. H052/H053/H054/M010 remain explicit selections. |
| `EVPN_OPERATOR_TYPE2_PROFILE` uc02 and uc06; `run-operator-e2e.sh`; CNI gap runners | 014D real deployment/CNI/primary preservation, 014E independent agent/speaker restart, outage and missed-DEL boundaries; retain uncovered profile-specific semantics. |
| `cross_domain.py` R4; `endpoint_lifecycle.py` R5; `final_drain.py` H1; `multi_node_acceptance.py` | 014E separate strict RT, source-specific lifecycle/foreign witnesses and independent H1 barrier; result validation retains aggregate nonpromotion. R3 remains opt-in research, not replaced by R4. |
| Historical `I11B/I11C/I11C_RECOVERY`, `I12`, `I2A*`, `I2B*`, `I2C0` live gates | 014B–014E product contracts and research case mappings in the existing [consolidation matrix](e2e-contract-consolidation.md); preserve unique outage partitions and version-specific ARP until specifically replaced or decided. Document selector removal; no permanent alias required. |

The [011A retirement manifest](vm-retirement-manifest.csv) is a conditional
candidate list, not a net saving; shared validators may remain. Keep known
historical incompatibilities and regression observations in
[contract consolidation](e2e-contract-consolidation.md),
[historical Go](historical-go-e2e.md), [execution architecture](e2e-execution-architecture.md),
[minimality](secondary-cni-minimality-review.md), and
[FIX-001](phase-b-006b-fix-001.md)/[FIX-002](phase-b-006b-fix-002.md).

## Open decisions and blockers

1. 014B must demonstrate a small non-Kind A fixture without importing the
   old privileged unguarded orchestration; if it cannot, explicitly reassess
   the topology before expanding a framework.
2. Exact stable host/daemon identity, secure authorization transport and
   crash recovery need concrete platform-specific verification; explicit
   external dedicated-host guarantees and owner-approved free-space minimum
   remain mandatory. No 014B live action is authorized by this design.
3. Missing historical final-release inventory, timing/disk baselines and some
   independent existing evidence prevent claiming full release equivalence or
   cost targets. Owner must approve any future release profile changes and
   separately authorize live/root work.
4. Strict RT vs foreign-witness isolation, version-specific ARP requirement,
   known outage/missed-DEL gaps and legacy external consumers require
   contract-specific verification before retirement. D01–D09 are not reopened.
