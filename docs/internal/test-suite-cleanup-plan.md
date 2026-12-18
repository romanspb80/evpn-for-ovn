# EVPN-REVIEW-003: preliminary cleanup plan

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../testing/validation-results.md) for later outcomes.

**Status: incomplete Phase A; not an approval request.** The accompanying
`test-suite-inventory.csv` is a structural inventory, not yet a completed
semantic classification. The historical batches below are investigation
plans, not blanket authorization for changes; separately authorized packages
are recorded explicitly.

**Current update:** The owner approved [D01–D09](test-audit/approved-architecture-decisions.md).
The bounded [FIX-002 package](test-audit/phase-b-006b-fix-002.md) supersedes
the historical decision and projection statements below. VM-C is the target,
not an implemented or qualified replacement. No VM or historical runner is
retired; all transferred safety, evidence and lifecycle contracts remain.

**EVPN-REVIEW-011A:** no execution infrastructure was retired. See the
[blocked migration assessment](test-audit/disposable-host-migration.md),
[cost assessment](test-audit/test-execution-cost-optimization.md), and
[conditional retirement manifest](test-audit/vm-retirement-manifest.csv).

**EVPN-REVIEW-014A strategy:** the owner approved product-driven Test Suite V2
instead of further incremental migration of each historical runner. See the
[design](test-audit/test-suite-v2-design.md), [contract matrix](test-audit/test-suite-v2-contract-matrix.csv)
and [014B handoff](test-audit/test-suite-v2-014b-plan.md). The batches below
remain historical context, not the current implementation plan. Implement
014B–014F by product contract; retire an independently replaced component only
after its exact contracts, consumers and qualification are verified, with 015
for remaining retirement. No legacy runner is removed or authorized by this
design, and VM-C does not protect legacy privileged entrypoints. Phase A stays
open; release acceptance and D01–D09 are unchanged.

**EVPN-REVIEW-014B: COMPLETE — `LAB_A_COMMITTED_SOURCE_QUALIFIED`.** Lab A passed
one bounded committed-source qualification on commit
`57e09d2484c3def7e65bd4cd509eace9ee05bca2`; see the
[qualification record](test-audit/test-suite-v2-014b-qualification.md) and
[implementation history](test-audit/test-suite-v2-014b-implementation.md). This is
not full Test Suite V2 qualification, independent clean-room release
qualification or production readiness. No historical component is replaced or
retired by this record. **EVPN-REVIEW-014C (Lab B) is ready to begin.**

## Scenario reachability findings

The presence of an entry point does not prove that its infrastructure can
currently be built or that its live assertions pass.

| Scenario | Current implementation / documented path | Audit status |
|---|---|---|
| Standalone Type-2 | Standalone Node-Agent exporter/importer; `tools/lib/standalone-export-smoke-test.sh` | Current experimental contract; inspect all callers and exact packet coverage |
| Shared-control-plane two chassis | `tools/lib/standalone-multichassis-test.sh`; `docs/internal/validation-history/two-chassis.md` | Historical bounded evidence; assess whether current runner reproduces every documented assertion |
| Operator Netlink | `tools/run-operator-e2e.sh`, `tools/run-operator-type2-e2e.sh` | Current experimental profile; legacy management services excluded |
| Secondary CNI / Multus | `tools/run-cni-isolated-secondary-e2e.sh` and `tools/e2e/isolated_secondary_cni.py` | Current experimental lifecycle; independent witness is not arbitrary foreign-state coverage |
| Inventory and authorization | `tools/e2e/operator_secondary_cni.py`, `inventory_trust_cases.py`, `inventory_api_outage.py` | Current experimental, including H052/H053/H054/M010; preserve exact identity and outage checks |
| External FRR | `tools/e2e/external_frr.py`, Operator Type-2 runner and `tests/e2e/type2-fixture/` | Experimental; control-plane fixture is not packet forwarding |
| External GoBGP | `tools/e2e/external_gobgp.py` and `tools/e2e/remote2_restart.py` | Experimental external peer; not proof of two independent OVN domains |
| Native OVN Geneve | `tools/e2e/geneve_baseline.py`, secondary CNI fixture | Native local forwarding; no EVPN required |
| Agent / speaker restart | Operator Type-2 `uc06-agent-restart`, `uc06-speaker-restart`; separate Remote2 R3 | Distinct speaker identity, receipt and topology boundaries |
| Endpoint lifecycle / exact withdrawal | `tools/e2e/endpoint_lifecycle.py`, Type-2 exporter and CNI runners | Historical campaign plus current lifecycle; compare individual assertions before consolidation |
| API outage / missed DEL | `tools/e2e/cni_lifecycle_gaps.py`; H054 via `inventory_api_outage.py` | Current safety contract; CNI DB retention and Type-2 route retention are different assertions |
| Controlled mobility | `pkg/evpn/i11c_mobility_e2e_test.go`; `endpoint_lifecycle.py` | Experimental; exact incarnation and stale-event comparisons still need assessment |
| Two independent OVN domains | No executable scenario established by this investigation; separate planned diagrams removed in pre-existing worktree | Do not remove `cross_domain.py` based on its name: R4 uses FRR/Linux and a GoBGP external peer |
| Legacy RPCs | Services remain in tree; standalone component Netlink acceptance uses `bgp_ad_handler` | Maintenance only; production removal would be a separate task |
| Direct OVSDB | `tools/run-framework-ovsdb-e2e.sh` and `framework-ovsdb-gap-cases.sh` | Maintenance, not Operator release profile |
| Historical campaigns | `multi_node_acceptance.py` invokes R4 `cross_domain.py`, R3 `remote2_restart.py`, H1 `final_drain.py` | Research/qualification; conditional contract migration per REVIEW-005/006A, not an existing equivalent replacement |
| OVN-version-specific ARP | `pkg/evpn/i2c0_ovn2609_arp_suppression_e2e_test.go`, `I2C0_E2E` | Checks logical flows, captures, ARP suppression and withdrawal; generic connectivity is not equivalent |

## Seven reviewable batches

### Batch 1: obsolete scenario chains

- **EVPN-REVIEW-005:** [contract migration matrix](test-audit/e2e-contract-consolidation.md)
  proposes conditional retirement of `multi_node_acceptance.py`,
  `cross_domain.py`, `endpoint_lifecycle.py`, `final_drain.py` and the
  original 25 methods in their three associated test files, **only after**
  transferring R4 policy, F2/F4 foreign-state and H1 independently validated
  drain/shutdown assertions and their negative tests. The 25 is a count of
  original declarations, not a net test reduction.
- `remote2_restart.py` and `external_recovery.py` remain reachable research
  paths; R3 is not R4 or H1. Preserve distinct strict-RT and foreign-BGP
  witness fixtures, current callers, evidence, and source/image consistency.
  FinalDrain's independent barrier can be transferred into a maintained
  lifecycle case but does not already exist there. No campaign runner is
  immediately removable based on existing coverage. Risk: high.

### Batch 2: historical milestone tests

- **Completed focused audit:** [historical-go-e2e.md](test-audit/historical-go-e2e.md)
  records each of 16 declarations, direct dependencies, assertions, relevant
  current tests and explicit dispositions. Twelve live tests are conditional
  rewrite candidates, two D22d tests are conditional renames and two topology
  helper tests remain until their live helper consumers retire. No removal or
  merge is established. All 16 declarations and nine files remain in the
  confirmed projection; a one-for-one rewrite/rename also retains 16 and nine.
- **EVPN-REVIEW-005 revision:** prefer transferring contracts to maintained
  scenarios over one-for-one rewrites. The new
  [matrix](test-audit/e2e-contract-consolidation.md) assigns destinations and
  conditions per assertion. Conditional upper bound: retire 12 live tests and
  their gates plus the two exclusive topology discovery tests, in eight files;
  relocate `applyRoutes`, used by `pkg/evpn/live_type2_test.go:179`, first.
  Keep the two D22d tests. No top-level removal is immediately established.
  The unconditional skipped `mac_mobility` subtest may be retired immediately
  if its missing coverage remains documented. Controlled cross-chassis
  mobility is research-only and direct LinuxVXLANBackend retirement needs a
  separate implementation and dependency-verification package (D05–D06).
- **Concrete incompatibility:** three tests construct an unconfigured
  `OVNNetlinkBackend`; `ownedApply` rejects it. A replacement must exercise
  the verified owned importer rather than bypassing ownership. Other tests
  mutate the FRR neighbor configuration and fixed host fixture names; rewrite
  only in isolated, owned infrastructure.
- Preserve the report's per-test assertion maps, including I11b's three
  negative partitions, I11c's cross-chassis move and outage changes, I2A's
  static-versus-dynamic FDB distinction and FRR duplicate count, I2B's
  post-withdrawal probe and ingress evidence, and I2C0's positive suppression
  and no-stale-reply checks. The D22d cases cover initial-empty and
  nonoverlapping unsupported-SVI partitions not completely covered by their
  nearest current tests.
- Twelve opt-in gates are statically discoverable but lack a found maintained
  provisioning-and-invocation path; changing any requires external-caller
  compatibility handling. Historical source and evidence must remain
  traceable. Risk: high. Verification requires focused offline checks and,
  separately authorized, isolated live qualification for each migrated
  contract. Phase B is not authorized by this report.

### Batch 3: assertions and fixtures

- **Confirmed duplicate removals:** none established.
- `pkg/evpn/remote_type2_d22d_test.go` checks that an overlapping unsupported
  IPv6 SVI quarantines the observation without kernel mutation, while a
  non-overlapping unsupported SVI preserves MAC/IP plus MAC-only import.
  These are not replaced by `type2_maconly_test.go`, which validates encoding
  and real GoBGP API round-trip. Functional renaming is a candidate.
- `export_recovery_test.go` models crash cuts and actual SIGKILL;
  `exporter_partial_recovery_test.go` covers partial receipts;
  `export_inventory_recovery_test.go` covers inventory grant binding;
  `export_withdrawal_fence_test.go` covers persisted exact withdrawal and
  foreign routes. Shared setup may be consolidated only after mapping every
  affected assertion. Expected reduction: unknown; risk: medium to high.

### Batch 4: harness simplification

- **EVPN-REVIEW-006B-MIN:** the
  [product-driven review](test-audit/secondary-cni-minimality-review.md) and
  [candidate register](test-audit/minimality-cleanup-candidates.csv) revise
  the maintenance recommendation, not the historical classifications below.
  At review time nine disjoint candidates mapped 26 declarations to 13.
  FIX-002 implements M-01, M-02, M-08 and M-09, and adds two regressions:
  238 -> 235. M-03–M-07 are superseded by approved VM-C migration; their
  contracts remain. VM-C is the target, but VM-A remains in place until a
  replacement is qualified. No VM or historical runner has been retired or
  counted as a net saving.
- **EVPN-REVIEW-006B.3:** the [VM and witness audit](test-audit/vm-ownership-witness.md)
  classifies all 48 methods: 40 KEEP, six REWRITE and two RENAME, with no
  immediate removal or merge and no projected net test reduction. Retain the
  separate VM, Containerlab, Operator and foreign-witness identity boundaries;
  provisioning and transport extraction remain conditional on parity,
  independent observations and compatibility decisions.
- **EVPN-REVIEW-006B-FIX-001 implemented:** the
  [bounded repair report](test-audit/phase-b-006b-fix-001.md) records the
  three assertion-preserving merges, ten rewrites, two rename-only dispositions
  and one new hook-dispatch regression. The resulting suites have 88 and 102
  methods at that point. The then-blocked local-flow and policy-generation
  questions are now resolved by D08/D09; broader refactoring remains conditional.
- **EVPN-REVIEW-006B.2:** the [Operator secondary CNI semantic
  audit](test-audit/operator-secondary-cni.md) classifies all 104 methods:
  92 KEEP, two MERGE, eight REWRITE and two RENAME. Two missing-FDB
  declarations can be merged into tests of the same respective classifiers
  only after their exact negative assertions are transferred. Projected
  reduction: two declarations; no production/runner changes are needed.
  At audit time the declarations remained in place. Ten misleading or incomplete
  checks, including OVS flow and scenario-guard false coverage, require
  precise treatment; no additional infrastructure-dependent test reduction
  is quantified. Keep separate H052/H053/H054/M010 contracts, independent
  forwarding evidence and all pre-delete hooks. This audit did not itself approve Phase B.
- **EVPN-REVIEW-006B.1:** the
  [isolated secondary CNI semantic audit](test-audit/isolated-secondary-cni.md)
  classifies all 88 methods: 85 KEEP, one MERGE and two REWRITE. The single
  proposed merge would retire the post-DEL additional-route declaration only
  after moving its direct wrapper assertion into the retained test; both
  lifecycle wrappers remain exercised. A PID-reuse test requires a real
  same-PID/start-time cleanup-branch test, and startup command assertions
  need a behavior-focused rewrite. These are audit dispositions, not
  implementation approval; the confirmed net reduction after the specified
  merge would be one, with all declarations still present at audit time.
- **EVPN-REVIEW-006A:** the
  [architecture audit](test-audit/e2e-execution-architecture.md) and
  [execution-path inventory](test-audit/e2e-execution-paths.csv) identify
  shared provisioning and repeated orchestration without equating distinct
  product boundaries. The eight-class chain is an extraction candidate;
  up to four historical Python campaign modules remain **conditional** on
  contract migration, independent H1 barrier validation, qualification and
  compatibility decisions. No net test reduction or immediate runner
  retirement is established. The report scopes 006B–006E follow-up review;
  this does not approve any implementation.
- **EVPN-REVIEW-006 partial batch:** [Python harness audit](test-audit/python-harness.md)
  classifies 37 provenance, image selection, builder and Containerlab ownership
  methods; all remain KEEP. The shell/Python selection policy is duplicated and could be
  consolidated only with parity and failure behavior preserved. No immediate
  deletion or net reduction is established for this batch.
- The VM (33), foreign-witness (5), Operator-ownership (10) and Operator
  secondary-CNI methods are classified above; file size alone does not
  establish redundant coverage.
- Map CLI invocation, imports, subclass calls, shell sourcing and dynamically
  constructed paths before proposing dead helper removal. Include
  `tools/e2e/containerlab.py`, `tools/lib/containerlab-e2e.sh`,
  `tools/e2e/build_provenance.py` and `tools/e2e/ovn_image.py`.
  No proven removable helper or expected reduction yet. Risk: high.

### Batch 5: names and gates

- Conditional functional rename of the two `TestD22d*` tests and historical
  milestone tests whose continued purpose is verified. Preserve historical
  identifiers in `docs/internal/validation-history/` and test invocation
  compatibility until external callers have been assessed.
- No environment variable is confirmed retireable. Risk: low for additive
  documentation, higher for renames and gate changes.

### Batch 6: execution tiers

- Retain offline suite commands in `TESTING_GUIDE.md`; propose separately
  selectable root, component, release E2E, research and maintenance profiles.
- Reducing how often long research and maintenance suites run is a scheduling
  decision, not evidence that their assertions can be removed. Determine a
  release acceptance policy with the user only after completing the mapping.
  Risk: coverage gaps if dependencies are misclassified.

### Batch 7: documentation and generated artifacts

- Existing ignored Python bytecode is covered by `.gitignore`; it was not
  removed. No private evidence should be deleted.
- Existing diagram-cleanup changes leave `docs/release/v0.1.0.md` describing
  independent domains as planned while the working-tree roadmap removes that
  case. Reconciliation belongs to EVPN-REVIEW-002, not this audit.

## Verification for any approved batch

Preserve all original input partitions, assertion identities and failure
semantics; record exact replacement mappings and historical source/evidence.
Run the relevant existing offline Go/Python suites, full offline baseline and
race checks as applicable, check reference and gate consumers, and inspect
`git diff --check`. Root/live tests require separate authorization and an
isolated guest. A skip is never a pass.

## Remaining work before Phase A completion

The structural CSV has focused dispositions for 16 historical Go declarations,
38 campaign test methods, six campaign assets and 37 image/provenance and
Containerlab test methods; other rows still require
individual contract/relevance decisions. Complete dependency reachability including
dynamic dispatch, classify remaining tests and compare remaining
prioritized families assertion by assertion, and verify fixture/manifests and
helper binaries. Only then can removal/merge candidates, their precise
replacement mappings, projected counts and user decisions be stated.
