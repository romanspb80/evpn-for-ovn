# Architecture and engineering decision registry

This is the consolidated repository-local registry of architectural, security,
ownership and testing decisions. A recorded constraint is not proof of
implementation, owner approval of unrecovered text, or live qualification.
Proposals and unresolved historical records must not be presented as approved
decisions. Preserve traceability and update the status only with evidence.

## D01–D09: owner-approved targets

The owner approved these targets for EVPN-REVIEW-006B-FIX-002. Approval is
not implementation or live qualification. Historical audits retain their
original findings; global Phase A remains open. See the
[implementation report](phase-b-006b-fix-002.md) for mappings and evidence.

Statuses used below: `APPROVED_NOT_IMPLEMENTED`, `IMPLEMENTATION_IN_PROGRESS`,
`IMPLEMENTED_OFFLINE_VERIFIED`, `LIVE_QUALIFICATION_PENDING`, `QUALIFIED`,
and `RETIRED`. None implies a later status.

EVPN-REVIEW-011A assessed the migration but did not implement an authorized
VM-C execution path; D01/D02 remain `APPROVED_NOT_IMPLEMENTED`. See the
[blocked migration assessment](disposable-host-migration.md) and its
[retirement manifest](vm-retirement-manifest.csv). No VM asset was retired.

| ID / status | Approved target and scope | Retained contracts; prerequisites, migration and verification | Related findings |
|---|---|---|---|
| D01 `APPROVED_NOT_IMPLEMENTED` | VM-C: execute maintained scenarios on an externally provisioned, explicitly authorized disposable host or VM; project does not manage VM lifecycle in the target. | Explicit authority bound to host/run, identity, privileged isolation, pins/provenance, independent evidence and scoped fixture cleanup. Implement and negatively test preflight, then independently qualify authorized clean-room runs before replacing VM-A. Provisioning alone is not authorization. | 006A; MIN H-07; VM witness audit |
| D02 `APPROVED_NOT_IMPLEMENTED` | Retire project VM CLI, selectors and summary after a qualified replacement. | Preserve status, failure aggregation including `both`, evidence integrity and no false promotion. Document old/new commands and compatibility risk; permanent aliases are not required. Verify failure, incomplete collection and independent evidence offline and live before retirement. | MIN H-03/H-07; VM witness audit |
| D03 `APPROVED_NOT_IMPLEMENTED` | Retire historical aggregate after its contracts and safety barriers transfer. | Preserve independent H1 barrier, failure aggregation, provenance and nonpromotion; migrate documented commands and retain historical evidence. Verify replacement offline and live before removal; unknown consumers are a risk, not a veto. | 005; MIN H-10 |
| D04 `APPROVED_NOT_IMPLEMENTED` | R3 opt-in research, R4 strict RT security integration, H1 final-drain lifecycle integration. | Preserve distinct strict-RT, foreign-state and independently observed drain contracts; migrate cases/entrypoints and verify each. Do not silently make R4/H1 mandatory release gates. | 005; MIN H-10 |
| D05 `LIVE_QUALIFICATION_PENDING` | Controlled cross-chassis mobility is research-only; obsolete no-assertion single-VTEP subtest removed. | Focused research must demonstrate movement, old-route withdrawal, new VTEP ownership and stale-owner protection. Document selector migration and qualify separately; no seamless/zero-loss/production live-migration claim. | 004; 005; MIN H-11 |
| D06 `APPROVED_NOT_IMPLEMENTED` | Deprecate then retire the legacy direct `LinuxVXLANBackend` in a separate package after dependency verification. | Preserve OVN/OVS foundation, maintained owned Netlink integration and selected GoBGP engine. Assess API callers, announce migration, verify replacement and separately qualify before removal. No backend has been removed. | 004/005; MIN |
| D07 `APPROVED_NOT_IMPLEMENTED` | Retire historical live-gates after transferred contracts are verified. | Map old to new invocations, retain historical evidence, communicate compatibility risk; permanent aliases not required. Verify each transferred offline and live contract first. | 004/005; MIN H-11 |
| D08 `IMPLEMENTED_OFFLINE_VERIFIED` | Local OVS endpoint-flow count is diagnostic, not an acceptance prerequisite. | Retain observation, mandatory remote flow, attributed packets, tunnel counters and other forwarding checks. Mocked forwarding control and missing-remote negative pass offline; live qualification is pending. No OVN pipeline shape is required. | 006B.2; FIX-001; MIN |
| D09 `IMPLEMENTATION_IN_PROGRESS` | Name and validate actual inventory/publication revision, not an invented policy generation. | Generator selector renamed; preserve worker/VTEP and revision partitions, digest and immutable inputs. H054 independently checks rejection/no mutation for its own cases; the generator has no live caller found. Check external consumers, verify live security observations separately. No independent production policy-generation field was found in the scoped source search. | 006B.2; FIX-001; MIN H-09 |

`IMPLEMENTED_OFFLINE_VERIFIED` is not `QUALIFIED`: real OVSDB transaction,
independent post-transaction observations, packet/ownership behavior, host
authorization and migration remain separately authorized live work.

### Later implementation checkpoint (014D–014F preparation)

The D01–D09 table above records the earlier decision/implementation checkpoint,
not the latest status of each target. Subsequent engineering verification of
all three V2 deployment profiles (11, 15 and 17 mandatory contract instances)
provides bounded evidence for D01's external disposable execution path. It does
not retire the historical VM CLI or qualify the final consolidated source.
D08 remains the diagnostic-only local endpoint-flow contract; V2 forwarding
acceptance requires independent remote-flow, packet and tunnel evidence. D04,
D06 and D09 require a consumer/contract review before declaring their migration
complete. D02, D03 and D07 remain retirement targets, not completed removals;
D05 remains research-only. The original qualification requirement and historical
reports are preserved.

## D10–D31: owner-provided historical reconstructions

The owner supplied these authoritative semantic reconstructions for
EVPN-REVIEW-014B decision registry completion. They are not verbatim historical
quotations; the original wording, dates and supporting approval records are not
reconstructed here. The classifications identify scope, not implementation
or qualification status. A historical authorization is not standing authority.

| ID | Classification | Decision |
|---|---|---|
| D10 | Historical retention | Retain the eleven commits from the earlier engineering campaign. Retention does not retroactively approve unauthorized actions. |
| D11 | Security contract | Reject a missing-lock fallback when `create=false`; preserve fail-closed journal behavior. See [journal open](../../../pkg/ownership/journal.go). |
| D12 | Provenance contract | Maintain independently identifiable infrastructure and product artifact provenance. Independent identity is not, by itself, proof of build origin. |
| D13 | Security contract | Reject provenance verification overrides and bypasses. |
| D14 | Historical scoped authorization | SSH recovery was authorized for the specific historical Standalone Single-VTEP VM. This is not standing authorization for infrastructure mutation. |
| D15 | Provenance contract; deferred proposal | Use component-level artifact identity. Cross-revision artifact reuse remains deferred; preserve strict same-source qualification requirements. The [artifact verifier](../../../tools/e2e/v2/artifacts.py) checks source and infrastructure receipt identities; checking an executable hash alone does not establish its build origin. |
| D16 | Standalone Single-VTEP artifact decision | Use an independently built and pinned Node-Agent artifact, separate from the OVN infrastructure image. The [qualification guide](test-suite-v2-014b-qualification.md#actual-read-only-local-input-check) distinguishes local input checks from build and runtime identity evidence. |
| D17 | Implementation direction | Extend existing artifact manifest and verification infrastructure instead of creating a parallel general-purpose framework. |
| D18 | Historical deferral | Live execution was deferred until preparation and appropriate owner authorization. Interpret subsequent execution authority according to later approved mandates, not this historical deferral alone. |
| D19 | Security contract | Restore and preserve strict fail-closed journal behavior. D11 separately records the rejected missing-lock fallback. |
| D20 | Testing contract | Retain additional regression tests when they provide independently meaningful coverage. |
| D21 | Historical retention | Preserve the historical experimental OVN infrastructure image without classifying it as qualified absent valid provenance. |
| D22 | Implementation decision | Select the exact Chassis UUID and use supported OVSDB query semantics. See [standalone readiness](../../../tests/e2e/v2/infrastructure/runtime_controller.sh). |
| D23 | Readiness contract | Distinguish transient readiness conditions from fatal query, configuration and structural errors. The [standalone readiness helper](../../../tests/e2e/v2/infrastructure/runtime_controller.sh) and its offline regression tests implement this distinction; offline verification does not itself qualify the live result. |
| D24 | Architecture contract | Use native OVN/OVS EVPN workload forwarding only. Linux bridge and VXLAN state objects represent control-plane-derived state and must not become an alternative workload dataplane; external FRR may use its native Linux dataplane. Do not attach state VXLAN devices to `br-int` as system ports or introduce the deprecated `LinuxVXLANBackend`. See the [integration record](../../architecture/integrations.md), introduced in Git commit `181cb81`. |
| D25 | Standalone Single-VTEP transport decision | Align the GoBGP CLI and daemon at v4.5.0 and preserve standard Unix socket transport without TCP fallback or unrelated project dependency changes. This is not a project-wide version pin. See the [runtime dependencies](../../architecture/runtime-dependencies.md#standalone-single-vtep-inputs) and [upstream roadmap](../../roadmap/upstream/gobgp.md). |
| D26 | Ownership contract | Product-owned journal leaf directories and lock metadata must be initialized by the product, not fabricated by the harness. |
| D27 | Authorization contract | OVN logical endpoint identity and attachment generation must correlate with the applicable authorization policy. See [standalone runtime preparation](../../../tests/e2e/v2/infrastructure/runtime_controller.sh) and the [endpoint authorization implementation](../../../pkg/nodeagent/endpoint_authorization_linux.go). |
| D28 | Testing contract | Collect bounded, time-limited and size-limited failure diagnostics before cleanup. Preserve the actual first failure and distinguish unavailable evidence. The [V2 guide](../../../tests/e2e/v2/README.md) describes the current startup capture boundary; its existence does not guarantee every diagnostic is available. |
| D29 | Standalone Single-VTEP artifact contract | Use a canonical artifact input manifest and a separate verification output record; never substitute one for the other. See the [V2 manifest instructions](../../../tests/e2e/v2/README.md). |
| D30 | Security contract | Provision and verify trusted administrative inputs according to product security contracts, including root ownership, regular-file identity and safe permissions. Do not weaken product validation. See [standalone trusted input handling](../../../tests/e2e/v2/infrastructure/runtime_controller.sh). |
| D31 | Security and runtime contract | Require actual `SO_PEERPIDFD` capability for strict speaker continuity attestation; fail closed without a weaker fallback. The [runtime requirement](../../architecture/runtime-dependencies.md#kernel-unix-peer-pidfd-capability-requirement-d31) covers standalone and Kubernetes profiles and retains a bootable rollback kernel when replacing the host kernel. |

## D32 — Immutable Engineering Execution Contract

`OWNER_DIRECTED` — autonomous engineering iterations and diagnostic
experiments are permitted. Every acceptance-eligible execution must use an
immutable, independently verified source snapshot and exact artifact
identities. Never overwrite verified source files during execution.

Manual runtime modifications outside the declared scenario, repeated execution
on contaminated state, or unverified artifact substitutions invalidate
acceptance eligibility and classify the run as diagnostic-only. After
corrections, acceptance requires a fresh run identity, fresh authorization,
clean topology, immutable source and exact ownership-scoped cleanup. Diagnostic
experiments must never be represented as clean-room or qualification evidence.

Source: owner instruction for EVPN-REVIEW-014B final pre-commit consolidation.
This contract does not by itself implement missing enforcement or qualify a run.

## D33 — Consolidated Architecture Decision Registry

`OWNER_DIRECTED` — maintain accepted architectural, security, ownership and
testing decisions in the repository. Repository-specific Copilot instructions
must reference this registry as a mandatory source of constraints. Keep records
concise and traceable, and distinguish approved decisions from proposals and
unresolved historical records.

Source: owner instruction for EVPN-REVIEW-014B final pre-commit consolidation.

## D34 — Authoritative Runtime Artifact Baseline

`OWNER_DIRECTED` — runtime artifact verification for Standalone Single-VTEP must enforce both
manifest integrity and conformance to an independently approved runtime
baseline. A self-consistent manifest for unapproved binaries is not sufficient.

For EVPN-REVIEW-014B Standalone Single-VTEP runs, verification must reject any mismatch from
the approved GoBGP daemon SHA-256, GoBGP CLI SHA-256 and pinned FRR digest.
Node-Agent and OVN infrastructure artifacts remain bound to exact source and
receipt provenance under the existing verification framework.

D34 extends D33 through explicit acceptance-gate semantics for runtime
artifacts; it does not relax D32 immutable-source execution constraints and
does not classify engineering evidence as committed-source qualification.

Source: owner instruction for EVPN-REVIEW-014B runtime baseline restoration and
final dataplane closure.

## D35 — Unified E2E Contract Catalog, Applicability Matrix and Runner

`OWNER_DIRECTED` — maintain one authoritative Test Suite V2 contract catalog
and one applicability matrix across Standalone Single-VTEP, Standalone Multi-VTEP and Kubernetes Multi-VTEP.
Equivalent product functionality must resolve to one reusable test
implementation, one common runner, one common evidence model and one common
acceptance validator.

Profile adapters may differ only where topology or infrastructure operations
genuinely differ (for example Single-VTEP versus Multi-VTEP inventory,
container identities, native Geneve requirements, and Kubernetes
reconciliation/CNI boundaries). Shared mandatory contracts must not be silently
weakened, skipped or reimplemented in profile-specific assertion logic.

This decision preserves independent profile qualification and forbids treating
utility-sharing alone as architectural unification. D35 authorizes extraction
and delegation to shared implementations; it does not authorize live execution
outside owner-approved run boundaries.

Source: owner instruction for EVPN-REVIEW-014C.4 unified standalone suite.

## D36 — EVPN Extended Community Semantic Validation (Conservative)

`OWNER_DIRECTED` — restore and preserve conservative remote Type-2 validation:
unsupported semantically significant EVPN extended communities (for example MAC
Mobility, Default Gateway, ESI Label, ES-Import, Router’s MAC) are rejected
until explicitly supported by approved semantic design.

Route identity, RT, VNI, encapsulation, next hop, ownership semantics and
malformed-attribute validation remain mandatory. Interoperability limitations
for unsupported semantics are recorded as limitations, not bypassed by silent
acceptance.

Source: owner instruction for EVPN-REVIEW-014C.4 D36 restoration.

## D37 — Positive EVPN Speaker Readiness with Fail-Closed Family Semantics

`OWNER_DIRECTED` — preserve qualified readiness semantics:

- explicit EVPN family present: continue readiness checks;
- empty family list: require positive EVPN table probe;
- non-empty family list without EVPN: fail closed;
- failed required probe: fail closed.

Runtime attestation and Unix socket identity protections remain mandatory and
must not be weakened to achieve permissive startup behavior.

Source: owner instruction for EVPN-REVIEW-014C.4 D37 restoration.

RELEASE-002.1 evidence clarification (no change to D37): in stock GoBGP
v4.12.0 the positive global EVPN table probe establishes local RIB availability,
not configured or negotiated per-peer address families. `GetBgp` omits
`Global.Families`, while `StartBgp` constructs local RIBs independently of that
startup list. The IPv4-only startup case is therefore not a valid negative
table-availability fixture. Explicit non-EVPN API responses, failed required
probes, identity mismatch and attestation failures remain fail-closed. See
[the engineering finding](../../known-issues/engineering-findings.md#release-002-r4-gobgp-readiness-test).

## D38 — Evidence-Based Acceptance (Semantic, Shared, Profile-Aware)

`OWNER_DIRECTED` — final acceptance is derived from semantic validation of
persisted evidence against the authoritative contract catalog and resolved
applicability, not from file existence or status strings alone.

The shared validator must distinguish execution failure, incomplete execution,
missing/invalid evidence and cleanup state. Final PASS requires valid evidence
for every applicable mandatory contract plus independently verified cleanup.
Cleanup cannot upgrade incomplete or invalid execution evidence to PASS.

Source: owner instruction for EVPN-REVIEW-014C.4 D38 acceptance contract.

## D39 — Enforced Engineering Attempt Budget (Campaign-Scoped)

`OWNER_DIRECTED` — deployment entry points consume a campaign-scoped,
authorization-bound attempt reservation before topology mutation. Reservations
are persistent, atomic, concurrency-protected and non-refundable after failed
deployment attempts.

Ledger validation is fail-closed for malformed or mismatched state. Campaign
identity, ledger identity, permitted scope, max attempts, authorized profiles,
expiration and minimum free-space policy are enforced from owner authorization.
Campaign initialization is explicit (`attempt_budget.py init`); execution-time
reservation (`attempt_budget.py reserve`) never creates missing ledgers.
Trust boundary: local enforcement protects against
accidental reset and concurrent races, but cannot prevent deliberate bypass by
an unrestricted privileged administrator.

Source: owner instruction for EVPN-REVIEW-014C.4 D39 attempt-budget contract.

## D40 — Independently Verified Execution Boundary and Pre-Reservation Validation

`OWNER_DIRECTED` — deployment entry points must enforce a shared fail-closed
execution-boundary gate before campaign execution. The gate must validate the
actual local guest identity and actual Docker target against an owner-approved
baseline and an independent domain-to-guest verification record produced by
the established libvirt/SSH workflow.

Trusted VM identity must remain explicitly owner-approved and environment
specific; it must not be auto-derived from the current runtime and must not be
embedded as portable project defaults. Reject physical-host execution,
missing/unsafe identity evidence, mismatched identities and unauthorized
Docker context/socket overrides.

Required order: boundary verification, immutable source/provenance/artifact
verification (including D34 runtime baseline), post-artifact guest free-space
verification (minimum 85899345920 bytes), D39 reservation immediately before
first topology mutation, critical pre-deploy rechecks, then execution and
ownership-scoped cleanup. Preflight failures do not consume attempts;
post-reservation failures are non-refundable.

Source: owner instruction for EVPN-REVIEW-014C.6j D40 minimal implementation.

## D41 — Semantic Naming Migration

`OWNER_DIRECTED` — use two permanent networking use cases and three deployment
profiles in the active code, CLI, runtime names, new evidence and documentation:

| Networking use case | Deployment profiles |
|---|---|
| Single-VTEP OVN-to-External EVPN Integration | Standalone Single-VTEP |
| Multi-VTEP OVN-to-External EVPN Integration | Standalone Multi-VTEP; Kubernetes Multi-VTEP |

Do not use temporary campaign labels or classify OVN deployment architecture
by the number of OVN domains. The OVN domain is the architectural scope of
every supported deployment profile; Single-VTEP and Multi-VTEP distinguish
participating OVN-side VTEPs, not domains. Use "OVN domain" in architecture
diagram labels without a numeric qualifier. Common NBDB/SBDB and reusable
framework components may be described as common or shared where technically
accurate.

Preserve original historical evidence, engineering reports, recorded source
identities and hashes. Historical fixture projections are test-only, never
runtime acceptance or historical evidence conversion. Preserve exact contract
IDs, profile scope values, D34 input pins and all security/acceptance rules.
Use fresh authorization and runtime resources for new executions; replay
historical evidence against its original source. Final qualification of the
renamed resources requires 014F, not a transfer of an earlier PASS.

Source: owner-directed D41 semantic migration (D41a–D41d), December 2026.

The historical 014A–014C.4 [design record](test-suite-v2-design.md), its
[original contract migration matrix](test-suite-v2-contract-matrix.csv),
014B [plan](test-suite-v2-014b-plan.md), [implementation](test-suite-v2-014b-implementation.md),
[qualification](test-suite-v2-014b-qualification.md) and [Q1 record](test-suite-v2-014b-q1.md),
and the [preliminary cleanup plan](../test-suite-cleanup-plan.md) retain their
original terminology, historical paths and checkpoint statuses. They are not
current execution instructions. The historical sections of the
[engineering findings](../../known-issues/engineering-findings.md) likewise
retain original identifiers. The [maintained V2 guide](../../../tests/e2e/v2/README.md)
and executable catalog are authoritative for current profile names and paths.

## D42 — Independent disposable VM trust installation

`OWNER_DIRECTED` / `HISTORICAL_SCOPED_AUTHORIZATION` — approve the independently
attested replacement disposable KVM guest for Kubernetes Multi-VTEP engineering
execution, with 24 vCPU, 32 GiB RAM and a 160 GiB virtual disk. Preserve D31 and
D40 without fallback. Require at least 110 GiB available at Kubernetes start
and the unchanged 80 GiB runtime floor. Exclude the physical host and the
previous historical execution environment from new authorizations; preserve
historical evidence, attempt ledgers and the previous archive unchanged.

Installation is tied to independently obtained domain/guest/Docker identity
and the approved candidate trust-file digests. It is not a portable trust
baseline, does not transfer authorization to another host or profile, and does
not reserve a D39 attempt. New executions require their own owner-approved
scope and identity. Do not copy or regenerate trust merely to pass a gate.

Source: owner approval of D42 on 14 December 2026 in the engineering conversation;
owner execution result `D42 TRUST INSTALLED; NO LIVE ATTEMPT CREATED; R7 NOT RUN`.
The two installed trust records matched their approved candidates:

| Record | SHA256 |
|---|---|
| `execution-boundary-baseline.json` | `2f17d83fdd1838ae7a618ef11c281fc9d152bf65eef77fc10596a771cb0eac4e` |
| `independent-guest-verification.json` | `69112238294166608adfd71ace14df4a7e763ff2d65121c691ccc30dad320587` |

The owner subsequently reverified these bytes, guest identity, D31 and Docker
identity in 014F.1. This is historical trust-installation evidence, not final
qualification or authorization of a Standalone profile. Operational identity
and evidence remain in the private owner records, not in runtime defaults.

## DOCS-009 — Implementation record (D41 follow-up)

This records the documentation and diagnostic implementation, not a new
numbered owner decision or additional live authorization.

- DOCS-009a (`be7db070fdc2f0d4bd332b979f6cadd29b1602bd`): framework architecture,
  exact contract applicability, profile execution timelines, sizing and historical
  durations; owner offline verification 481/481. BFD and disposable VM disk
  optimization remain roadmap items.
- DOCS-009b (`20f51b84d0c2f9482b52b3728d9ee4441068c718`): diagnostic execution
  events, phase/case correlation and monotonic durations; owner offline verification
  489/489. Events are not evidence or a substitute for D38 independent acceptance.
- DOCS-009c: case-specific R4 provenance uses a validated versioned descriptor
  rather than public prose; retain all inherited source/binary pins, original
  historical archives and strict RT, foreign-preservation and cleanup assertions.
  Documentation consistency tests compare the maintained contract matrix, CLI
  selectors and event catalog to executable definitions. Owner offline verification
  passed 562/562; committed as `9dd18fe178a5072c760ef3d06ef59619ca972125`.

See the [framework guide](../../testing/test-suite-v2-framework.md) and
[execution guide](../../testing/v2-profile-execution.md). D31, D34, D38, D39,
D40 and D41 remain in force. D42 remains a scoped historical authorization.
Final committed-source qualification of all 43 mandatory V2 profile-contract
instances (014F) is pending; legacy retirement
and release acceptance are separate gates. Earlier engineering PASS records
remain scoped to their original source and evidence.

## DOCS-009d — Completion scope and qualification hold

The accepted DOCS-009a/b/c packages do not close every original documentation
item. Finish the remaining architecture diagram sources and SVGs, capability
and deployment guide consistency, known-issue status, links and anchors, and
CI integration guidance. Live event capture, cold/cached durations, measured
resource peaks and validation records remain dependent on actual executions.
Keep the [original 014F qualification requirement](test-suite-v2-014b-qualification.md)
(two clean-room executions on distinct hosts) unchanged until a separate owner
decision explicitly changes it. Agreement to finish documentation first does
not authorize a live attempt or waive that requirement.

The 014F.2c builder correction (`7d2266cb5681697cfb2f03a7ab9cda39d65b8d82`)
passed 564 Python offline tests and real Standalone artifact preparation
(014F.2e). These are historical preparation results for that exact commit,
not qualification of a later documentation commit. Preserve that archive and
receipts; regenerate and reverify the final same-source artifacts when the
candidate is frozen. No legacy retirement or release PASS is recorded here.

## DOCS-009e — User-facing documentation and execution observability scope

Owner-approved follow-up to DOCS-009 (16 December 2026): use-case-first
navigation and progressive disclosure are acceptance requirements, not only
presentation preferences. A new network/SDN engineer should understand the
project and choose a networking use case in approximately two to three
minutes of reading the root README. Keep two networking use cases and three
deployment profiles. The OVN domain is the architectural scope, not a
profile dimension. Diagram labels use `OVN domain` without a numeric qualifier.

Complete DOCS-009f with direct links from the use cases to profile-specific
Quick Starts, prerequisites, topology, expected results, duration estimates,
execution instructions and ownership-aware cleanup. Users should not need
historical engineering reports to prepare and run the maintained V2 profiles.
Do not simplify launch instructions by bypassing provenance, authorization,
execution-boundary, speaker-attestation or independent acceptance gates.

Complete DOCS-009g with semantic event correlation between each significant
step in the three profile sequence diagrams and the actual execution logs.
Use stable identifiers from a common catalog, readable event names, status,
UTC timestamps and measured durations. Highlight key events in an interactive
terminal without altering structured events or plain redirected logs. Provide
a consolidated event timeline and execution statistics; distinguish cached
observations and diagnostic events from measured operations and acceptance
evidence. Document cold and cached start durations from actual observations,
not timeouts. Retain raw component diagnostics and evidence.

DOCS-009h must verify this end-to-end user journey and offline consistency of
the documentation and executable event catalog. Final live qualification must
verify actual event appearance and correlation; offline tests and mock logs
alone cannot establish that result. The original 014F scope remains unchanged
until a separate owner decision. No live execution or new authorization is
approved by this documentation change.

## DOCS-009f — User-facing navigation and prepared-lab Quick Start

The maintained Quick Start maps the two use cases to three profile entrypoints,
explains expected packet paths and lifecycle, separates historical timing from
new measurements, links the sequence diagrams and documents source selection,
artifact and campaign preparation, guarded execution and result inspection.
The offline consistency suite checks profile navigation and CLI examples.
This package does not create authorization or change execution safety contracts.

A complete first-time onboarding path still requires independently verified
VM trust and approved runtime inputs, including the exact Standalone D34
binaries. The repository does not yet provide a complete fresh-VM attestation
and authorization issuer or a public distribution mechanism for those exact
binaries. Do not mark the user journey accepted merely because the prepared-
lab instructions or mocked CLI dispatch tests pass. Resolve the preparation
workflow and document any remaining owner/admin responsibilities explicitly
before DOCS-009h acceptance. DOCS-009g semantic event correlation and real
014F live verification remain pending.

## DOCS-009f.1a — Portable Standalone D34 runtime inputs

The preparation helper packages the exact approved `gobgpd` and `gobgp`
bytes into a path-independent private directory and verifies both against
the executable D34 pins. The manifest is descriptive, not a trust source;
a matching version or self-consistent replacement is rejected. The pinned
FRR digest is recorded but the image must still be verified independently.
No pins, live runtime gates or source provenance contracts are changed.

Owner-provided distribution of these exact bytes remains necessary until
a public artifact or independently qualified reproducible build is available.
Creating a portable bundle does not authorize publication, assert the
source lineage of the daemon, or qualify a new runtime. Fresh-VM provisioning,
independent guest attestation, authorization issuance, and end-to-end live
user journey acceptance remain open.

## DOCS-009f.1b.4b.2 — Versioned public Standalone runtime inputs

For subsequent qualification select the official GoBGP v4.12.0 linux/amd64
release pair and align the Framework client module to v4.12.0. The reviewed
candidate tag resolves to `e78a9d035be175006bd7da28a1af13464f8ee3a1`.
The owner candidate evidence archive SHA-256 is
`63e03ac8f2e8e2acde7815b21bdfa9dd993cabe1a9a97cdb462a14e29ab3f6ec`.
The release archive, published checksum manifest, binary sizes and hashes
are pinned by the acquisition helper. The inspected binaries report
`v4.12.0+dirty` / `vcs.modified=true`; their pinned published bytes and
embedded revision are verified, not a signed attestation or reproducible build.
The candidate Go module and checksum files reproduce the owner-reviewed
compile and test-compilation inputs. The protobuf review finds no removed
RPCs used by the project, but includes additions and other schema changes;
compilation is not proof of wire compatibility or functional behavior.

Keep the historical `standalone-runtime-baseline-d34-v2` identities for
explicit bundle review and replay on original source. New verification
uses `standalone-runtime-baseline-gobgp-v4.12.0-v1`; explicit digest
overrides must not be labeled as that pinned baseline. The unchanged FRR
and Kubernetes provider identities remain independently verified. Neither
D31, D39, D40 nor live profile/contract semantics are relaxed. No
historical receipts, fixtures or acceptance results are migrated.

The public acquisition path reduces manual artifact preparation. It does
not issue authorizations, attest guests, execute binaries or provision labs.
The exact new committed inputs still require offline verification and fresh
owner-authorized live qualification of all three profiles, including the
unchanged Kubernetes daemon with the new Framework client. DOCS-009g and
DOCS-009h user-journey acceptance remain open.

## DOCS-009f.2 — Final D41 terminology audit

Owner requests the final audit before committed-source live qualification.
The maintained [testing terminology reference](../../testing/terminology.md)
maps the three historical profile labels, stable V2 identities, original
Operator selectors, and legacy external EVPN fabric case/campaign keys.
Historical scopes, hashes, evidence, and schema keys are not converted.

Use semantic new runtime names for the Kubernetes input-extraction container
and Standalone Multi-VTEP re-added attachment. The UUID, generation,
owner-label, exact-container cleanup, and policy identity checks remain
unchanged. Clarify remaining campaign-specific comments and synthetic run
identities. The offline source/configuration guard covers spelling variants
and path names across tests, tools, Go source and deployment configurations
with only explicit pinned archive
exceptions. The fourth recorded JSON fixture receives a pin and a raw reader;
no historical bytes are changed. Legacy CLI aliases and recorded result keys
remain intact; their meanings do not establish V2 contract equivalence.

No change to the profile registry, mandatory contract catalog, dependency
pins, authorization or live qualification boundary. Semantic E2E event/log
correlation (DOCS-009g) must use these permanent profile names. Live testing
remains separately authorized and qualified.


## DOCS-009g — Semantic execution observability and white diagram previews

Keep the existing raw diagnostic JSON stream, independent evidence and all
acceptance/authorization gates. Add registered semantic step IDs for actual
callbacks, and the Kubernetes D39 reservation boundary. Nested steps report
START and END with monotonic elapsed milliseconds; RETURNED denotes a
callback return, not a passing contract. A failed operation must not generate
synthetic subsequent step events. Read-only replay does not execute live steps.
The viewer processes existing console logs without writing to them and adds
optional terminal highlighting and diagnostic event/duration statistics.
It cannot issue authorizations or independently establish acceptance.

The three profile sequence diagrams map significant action boundaries to
actual event/step IDs. Use opaque white SVG canvases for dark and light IDE
themes, including the five previously inline Mermaid diagrams. The static
sequences are generated from maintained declarative sources; the component
graph uses Graphviz. Retain the original architecture SVG/PlantUML sources.
Offline checks establish catalog and preview consistency, not live event
appearance. DOCS-009h and final owner-authorized qualification must confirm
the actual user journey, event order and duration/resource measurements
(cold and cached), including the current GoBGP baseline.


## DOCS-009h — Offline user journey review and qualification checklist

Complete the documented path from committed-source selection to Standalone
guest transfer and verification, read-only preparation checks, guarded
execution, semantic log viewing and evidence retention. Clarify the
Kubernetes owner envelope and historical development checkpoints. Add
offline regression checks of the documented command and navigation
contracts. The [final qualification checklist](../../testing/final-qualification.md)
collects actual measurements and review requirements without replacing any
runtime acceptance gate. No live authorization, profile/contract semantics,
runtime dependencies or historical evidence are changed.

The exact cold/cached and independent distinct-host execution matrix requires
a separate owner decision before live execution. Offline review cannot
establish end-to-end live user journey acceptance or qualify the updated
GoBGP baseline; final 014F remains pending.


## 014F.0 — Three-profile functional qualification

Owner decision (2026-12-17): supersede the 014F execution-count and
distinct-host requirements in the historical 014B plan and DOCS-009d hold
for the current functional qualification. Plan one live attempt per
permanent deployment profile on the same final committed source:
Standalone Single-VTEP (11), Standalone Multi-VTEP (15), Kubernetes
Multi-VTEP (17), for 43 mandatory profile-contract instances. All must
pass independent evidence acceptance, ownership-aware cleanup and real
user-journey/log-diagram verification. No earlier PASS substitutes for
current-source results. The owner may reuse one independently attested
disposable VM sequentially after reviewed cleanup and a fresh verified
baseline; each run requires its own authorization, campaign, run identity
and evidence workspace. Immutable verified cache inputs may be reused.

Record actual cache state, elapsed times and sampled resource usage for
each attempt; mark unavailable measurements and do not infer unobserved
cold/cached performance. A separate cold/cached comparison and independent
distinct-host reproduction are deferred, not claimed as passed. They may
be pursued during later external evaluation or research. Additional live
attempts require explicit owner approval after a failed/incomplete attempt
or for an additional measurement. Do not retry automatically.

This decision changes only the functional qualification matrix. All D31,
D34, D39, D40 and other security, provenance, resource, exact cleanup and
independent evidence/replay constraints remain unchanged. No live execution
authorization, release certification or legacy retirement is implied.
See the [current qualification checklist](../../testing/final-qualification.md).


## 014F.6 — functional qualification record and closure review

The approved 014F.0 scope was met on commit
`078bf472f19f9c7f6ea797e62b50525181267096`: 11/11, 15/15 and 17/17,
one consumed live attempt per profile, independently verified cleanup,
Kubernetes replay PASS including C010/C011. The initial candidate failure
and pre-transfer launcher failure remain historical evidence. See [results
and provenance](../../testing/functional-qualification-results.md) and the [actual
sequence-to-log mapping](../../testing/functional-qualification-log-map.md).
Earlier pending statements in this registry describe their historical
checkpoints. The permanent host lookup fix retains trust, authorization
and identity checks. No change to D36, D39, D40, D42, product runtime or
historical fixtures follows. Distinct-host reproduction, cold/cached
comparison, release acceptance and legacy retirement remain separate.


## RELEASE-004 — bounded publication verification closure

Maintainer decision (2026-12-18): preserve the 014F three-profile functional
qualification, exact tested publication candidate tree, and full/supplemental
Go evidence. Of 1216 original Go terminal test-event keys, 1185 have direct
PASS evidence, three are BLOCKED before test start by the mount prerequisite
and 28 remain DEFERRED. The distinction between original SKIP, subsequent
PASS, and a blocked or deferred test is mandatory. The three blocked tests
are retained; no broader AppArmor rule, unconfined execution or automatic
retry is authorized. The additional claims remain unqualified.

The [publication Go verification record](../../testing/publication-go-results.md)
identifies the exact source and preserved evidence; 014F still applies to
its own qualified commit. RELEASE-004 is documentation-only relative to
the tested candidate. Reuse its Go/build and prior live evidence without
another execution of those suites, conditional on exact protected input
identity. Verify the final documentation and tracked source offline;
review history and the publication scope separately before the local
release-preparation commit. No tag, remote push or production certification
is implied.
