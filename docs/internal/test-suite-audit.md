# EVPN-REVIEW-001: test-suite audit

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../testing/validation-results.md) for later outcomes.

**Status: Phase A in progress; inventory and disposition mapping are incomplete.**
The original Phase A audit did not itself approve cleanup. Its historical
findings remain below; the separately approved bounded implementations are
identified explicitly. Unapproved candidates require further investigation.

**Current update:** [D01–D09](test-audit/approved-architecture-decisions.md)
are approved, and the bounded [FIX-002 report](test-audit/phase-b-006b-fix-002.md)
supersedes historical statements below that those decisions or this package
are unapproved. Phase A remains open; implementation and live qualification
of the approved migration targets remain outstanding.

**EVPN-REVIEW-011A:** the [migration assessment](test-audit/disposable-host-migration.md)
is blocked on cross-entrypoint authorization and evidence/nonpromotion
integration; the [cost assessment](test-audit/test-execution-cost-optimization.md)
does not establish measured savings. Global Phase A remains open.

## Baseline

- Branch: `main`; HEAD: `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`.
- The worktree already contained changes removing the separate planned
  independent-OVN-domain diagrams and related current-documentation links.
  Those changes are not part of this audit and were not reverted.
- 507 tracked files at the start; no non-ignored untracked files were reported.
- Release notes and historical records do not establish acceptance of HEAD.
  `docs/release/v0.1.0.md` still describes independent OVN domains as planned,
  while the pre-existing worktree changes remove that separate planned case
  from the roadmap. This documentation discrepancy needs a separate resolution.
- The selected Operator Netlink profile excludes legacy unauthenticated
  management RPC services; direct OVSDB programming is maintenance/test-only.
  Standalone EVPN, secondary CNI/Multus, inventory-gated Operator deployments,
  and external fabric integrations have distinct experimental boundaries.
  See `SECURITY.md`, `docs/project/capability-matrix.md`, and
  `docs/release/v0.1.0.md`. Historical two-chassis evidence is not a fresh
  current-tree result.

## Measured inventory

Counts are tracked files at the baseline, not a coverage claim. Go function
counts below are top-level `Test...` declarations; subtests are not counted.
Python execution counts include discovered methods and their skip outcomes.

| Area | Tracked test files | Observed count |
|---|---:|---|
| Go overall | 112 | 558 top-level `Test` declarations; 447 passed and 111 skipped in the baseline run |
| `pkg/nodeagent` including subpackages | 40 | Trust, endpoint, CNI, export, inventory and runtime families |
| `pkg/evpn` including subpackages | 39 | Type-2, recovery, provider, Netlink, OVSDB and historical live families |
| `deploy/operator` | 9 | Operator component tests |
| `tools/e2e` Go helpers | 7 | Includes Remote2 component and helper tests |
| Python overall | 37 | 670 discovered tests across the five commands below; 30 skipped |
| `tools/lib` | 14 | 240 executed, including 30 skips |
| `tools/e2e` | 18 | 343 executed |
| `tests/e2e` | 2 | 84 executed |
| `deploy/kind` | 2 | 2 executed |
| `docs/uml` | 1 | 1 executed |

Other Go test files include `pkg/ownership` (3), `pkg/workerinventory` (2),
`pkg/endpointauth` (2), `pkg/attachment` (2), and individual `cmd`, service,
and endpoint package files. Explicit `//go:build linux` constraints occur in
`pkg/attachment/ovsdb_store_real_test.go` and three Node-Agent test files;
`_linux_test.go` filenames also impose an implicit GOOS constraint.
No tracked `.github` CI workflow was found. A complete inventory of manifests,
shell tests, golden files, helper binaries, all subtests, and dependencies is
still required.

## Baseline verification

Run on the unprivileged local host with no live-test opt-in variables observed:

| Check | Result |
|---|---|
| `go test -count=1 -json ./...` | PASS command; 447 top-level PASS, 111 top-level SKIP; subtest results not included in those counts |
| Documented Go build of CNI, Node-Agent, OVSDB, management services and Operator | PASS |
| `python3 -m unittest discover -s tools/lib -p 'test_*.py'` | PASS command: 240 tests, 30 SKIP |
| Same command for `tools/e2e`, `tests/e2e`, `deploy/kind`, `docs/uml` | PASS: 343, 84, 2 and 1 respectively |
| `go test -race -count=1 ./pkg/evpn ./pkg/nodeagent ./pkg/ownership ./pkg/workerinventory` | PASS from the IDE host terminal; the initial sandbox-shell attempt could not compile cgo because C library headers were unavailable there |
| Root-required and live tests | NOT RUN as live/root qualification; skipped cases remain SKIP |

Python was invoked with `PYTHONDONTWRITEBYTECODE=1` and `-B`. The race
result is not a substitute for root or live execution. Baseline raw output in
the shell temporary directory is session-local, not a committed evidence bundle.

## EVPN-REVIEW-003 progress and evidence limitations

The inventory `test-suite-inventory.csv` contains 1,953 data rows:
558 Go top-level tests, 619 Go subtests observed in the saved JSON, 670
Python test methods, and 106 candidate test artifacts. It was generated from
Go and Python ASTs, the saved Go JSON and tracked paths. Runtime Go subtest
rows anchor to their parent function, not necessarily the case declaration;
subtests not reached in the baseline are not comprehensively enumerated.
The artifact selection and wider semantic analysis are incomplete.
EVPN-REVIEW-004 classified 16 historical Go declarations; EVPN-REVIEW-005
revises those and classifies 38 associated Python methods and six campaign
assets. Other rows remain structural leads, not completed test-specific
dispositions.

## EVPN-REVIEW-006A execution architecture

The bounded [execution architecture audit](test-audit/e2e-execution-architecture.md)
and [31-path CSV](test-audit/e2e-execution-paths.csv) map maintained entry
points, provisioning and the eight-class historical inheritance chain. They
identify shared setup and conditional campaign extraction, but no immediately
retirable runner. The proposed architecture preserves distinct Operator,
standalone, secondary-CNI, Framework Netlink/OVSDB, FRR/GoBGP, VM and H1
independent-observation boundaries. This is source reachability, not fresh
live qualification; product and research scope decisions were open at that
audit's completion and are now addressed by D01–D09.

The report defines a bounded subsequent review surface of 23 files and 444
Python methods: 75 have existing classifications, leaving 369 in that surface
for assertion-level review at the time of 006A. This did not classify the
remaining Python suite or authorize Phase B.

## EVPN-REVIEW-006B.3 VM and witness audit

The [VM, ownership and witness audit](test-audit/vm-ownership-witness.md)
classifies all 48 original methods: 40 KEEP, six REWRITE and two RENAME.
No immediate test or runner removal is supported, and the projected net test
reduction is zero. VM is a separate host/guest isolation and transport boundary
for maintained secondary-CNI scenarios, not another scenario implementation.
Mocked witness and identity checks do not establish live qualification. Phase A
remains open; the later FIX-002 is separately authorized. Of the
original 006A selected 369-method review surface, 129 original methods remain
unclassified after 006B.1, 006B.2 and this batch; within the original
four-directory 594-method REVIEW scope, 354 remain. These historical-scope
counts do not treat FIX-001's added regression as an original REVIEW item.

## EVPN-REVIEW-006B-FIX-001 bounded implementation

The explicitly approved [bounded repair](test-audit/phase-b-006b-fix-001.md)
transfers assertions in three merges, rewrites ten audited methods, applies
two rename-only dispositions and adds one offline hook-dispatch regression.
The current suites contain 88 and 102 declarations, respectively; all pass
offline without skips. The earlier audits below retain their original
classifications and describe the pre-change state. Global Phase A remains
open; the later FIX-002 is separately authorized.

## EVPN-REVIEW-006B.2 Operator secondary CNI

The [Operator secondary CNI audit](test-audit/operator-secondary-cni.md)
classifies all 104 original methods: 92 KEEP, two MERGE, eight REWRITE and
two RENAME. The corresponding inventory rows are updated. The two merges
would reduce declarations to 102 only after transferring the exact
missing-FDB assertions; no pure removal or additional refactor-dependent
reduction is established. Ten source-level misleading/incomplete assertion
findings include a missing-flow test that fails on a different earlier
condition, and a scenario-selector test that can fail at the host-confirmation
guard instead. Mocked success is not live forwarding qualification.

The 006A 369-method review surface now has 177 methods awaiting initial
assertion-level review. The previous 594-method four-directory Python REVIEW
scope had 402 remaining at audit completion. Phase A remained incomplete;
that audit did not authorize Phase B. Product and research decisions and
complete subclass hook-order coverage remained open at that time.

## EVPN-REVIEW-006B.1 isolated secondary CNI

The [bounded semantic audit](test-audit/isolated-secondary-cni.md) classifies
all 88 methods in `test_isolated_secondary_cni.py`: 85 KEEP, one MERGE and
two REWRITE. The corresponding 88 inventory rows are updated; unrelated rows
are unchanged. One proposed merge preserves direct calls to both pre- and
post-DEL validation wrappers and would reduce original declarations by one
only after implementation. A test named for PID reuse currently stops at an
earlier nonempty-directory guard, so it must be rewritten to exercise the
cleanup identity check; this is a coverage gap, not evidence of a live failure.

At completion of 006B.1, the 369-method 006A review surface had 281 methods
still awaiting initial assertion-level review. Within the earlier 594-method
four-directory REVIEW scope, 506 remained. Prior baseline results remain
historical; no live or root test was run and that audit did not authorize Phase B.

The saved Go JSON provides the actual messages for all 111 observed top-level
skips, recorded individually in the CSV. These include root-owned journal,
credential and PIDFD checks; explicitly gated live fixtures and historical
milestones; subprocess-only helpers; cross-version coordinator cases; and an
optional OVN NB schema. The actual environment, continuing relevance and
replacement coverage still need individual analysis.

The Python baseline recorded only 30 suite-level skips, without individual
results. Source inspection finds 27 methods with an effective UID/GID 0 gate in
`tools/lib/test_cni_worker_staging.py` and three separately gated capture or
retained-evidence methods in `tools/lib/test_cni_capture_lifecycle.py`.
These 30 were plausible candidates under the baseline conditions, but the
quiet logs cannot prove which individual tests skipped. A further class gate
in `tools/lib/test_lab_certs.py` depends on OpenSSL. EVPN-REVIEW-006 repeated
the requested offline `tools/lib` discovery on unchanged scoped sources,
unprivileged and with no observed live opt-ins. It passed 240 tests with 30
skips: the 27 worker cases, two privileged capture cases and one retained-PCAP
replay. [Per-test output and exact reasons](test-audit/python-lib-unittest-verbose.txt)
record the new run, not the individual outcomes of the old quiet run.

`test-suite-cleanup-plan.md` records preliminary scenario boundaries and the
seven requested batches. The focused historical batch has a justified scoped
projection but the wider plan does not establish a safe removal, assertion-level
merge, or defensible suite-wide after-count; overall Phase A remains incomplete.

## EVPN-REVIEW-004 focused historical audit

The [historical Go audit](test-audit/historical-go-e2e.md) covers all 16
declarations in the nine requested files: 12 experimental live rewrite
candidates, two D22d rename candidates, and two retained offline helper tests.
There are no established removal or merge candidates. All 16 tests and all
nine files remain in the confirmed projection. The original one-for-one rewrite proposal is superseded by EVPN-REVIEW-005
below; changes to the 12 opt-in gates require verified replacement and
compatibility decisions.

Three historical OVN import tests construct an unconfigured owned Netlink
backend, which statically rejects an attempted apply. The 12 live tests remain
unqualified; no live test was run during this audit. Actual per-test
assertions and comparison limitations are recorded in the focused report.

## EVPN-REVIEW-005 campaign and contract consolidation

The [migration matrix](test-audit/e2e-contract-consolidation.md) maps the 12
live historical Go tests and R3/R4/H1 to current or proposed exact cases.
R3 remains a documented research path; R4 policy and H1's pre-destruction
barrier are not replaced by R3. H053 deletes the old endpoint during BGP
outage but creates its replacement after recovery; the older during-outage
creation still requires transfer. API outage is a different contract.

Immediately justified: retire only the unconditional no-assertion
`mac_mobility` subtest, preserving its documented coverage gap. No top-level
test or campaign runner has an immediately established safe removal.
Conditional upper bound after implementing and verifying replacements and
the approved research/product decisions: eight historical Go files, 14 old Go
declarations and 12 gates; four campaign modules and 25 original Python
test declarations, with replacements required. Net reduction is unknown.
`applyRoutes` must be preserved for `live_type2_test.go:179`; shared fixtures,
Remote2, and the dynamic recovery mode are not counted as removable.

## EVPN-REVIEW-006B-MIN product-driven reassessment

The [minimality review](test-audit/secondary-cni-minimality-review.md) challenges
the earlier KEEP decisions at product-contract level without changing their
historical inventory rows. Its five-file baseline had 238 declarations.
The review originally projected 26 to 13 declarations, or 225 before new
coverage. Five VM-specific candidates have since been superseded, not
implemented. The [candidate register](test-audit/minimality-cleanup-candidates.csv)
distinguishes these from overlapping and architecture-dependent opportunities.
The recommended long-term boundary is an externally provisioned authorized
disposable host with project-owned preflight, scenario ownership and evidence
validation. Owner approval is recorded in D01–D09; VM automation retirement
still requires implementation, replacement and qualification. FIX-002 now
contains 235 declarations, including two new regressions; see its report.
Previous FIX-001 changes remain intact. Global Phase A remains open.

## EVPN-REVIEW-006 Python harness: partial bounded batch

The [Python harness audit](test-audit/python-harness.md) classifies all 37
methods across source provenance, OVN image selection, the image builder and
Containerlab ownership tests as KEEP, after tracing their non-test callers.
The duplicate shell/Python
selection policy is a conditional architecture simplification, not a proven
removal. All other scoped methods, broader runner reachability and inheritance
analysis remain incomplete; no suite-wide cleanup counts are established.

## Preliminary contract mapping and proposed dispositions

Except where superseded by EVPN-REVIEW-004's focused report, these are
group-level findings, not the requested complete per-test inventory.
No removal is established merely from overlap in names or historical gates.

| Group and entry point | Preliminary disposition | Evidence and boundaries |
|---|---|---|
| `pkg/evpn/type2_test.go`, `type2_golden_test.go`, `type2_gobgp_test.go`, `type2_maconly_test.go`, `type2_provider_contract_test.go`, `type2_safety_test.go` | KEEP / REVIEW for overlap | Encoding/golden-wire, MAC-only behavior, provider completeness, ownership, replacement and concurrency cover different layers. An assertion-by-assertion comparison is still needed before any merge. |
| `pkg/evpn/remote_type2_test.go`, `_mixed_test.go`, `_d22d_test.go`, `_integration_test.go`, `_gap_integration_test.go` | KEEP; RENAME candidate for D22d | D22d tests distinguish unsupported SVI/IPv6 overlap from non-overlap. Live tests require separate disposable opt-in environments. No equivalent replacement has yet been proven. |
| `export_recovery_test.go`, `exporter_recovery_test.go`, `exporter_partial_recovery_test.go`, `export_inventory_recovery_test.go`, `export_authority_test.go`, `export_withdrawal_fence_test.go`, `remote_recovery_test.go` | KEEP; REVIEW shared setup | Crash cuts, partial receipts, inventory grants, exact withdrawal, foreign routes and importer quarantine are distinct. Common fixture extraction must not replace real crash or journal behavior. |
| `pkg/nodeagent/cni_caller_linux_test.go`, `cni_pidfd_ownership_test.go`, continuity/CRI/Multus/sandbox and endpoint-authorization tests | KEEP | Different caller, process, sandbox, API and durable-ownership boundaries; mocks cannot replace actual root transport. |
| `pkg/nodeagent/inventory_recovery_test.go`, `worker_inventory_test.go`, speaker/standalone attestation tests | KEEP | Separate trusted inventory, API-outage, local identity and speaker attestation cases. The new `d0cced5` root/live cases remain unqualified. |
| `tools/e2e/test_operator_secondary_cni.py`, `test_isolated_secondary_cni.py`, `test_vm_e2e_lab.py`, `tools/lib/test_*.py` | KEEP / REVIEW | Harness tests include ownership, immutable inputs, provenance, isolation, exit reporting and cleanup; large file size alone does not establish duplication. |
| `tests/e2e/test_type2_fixture.py`, `test_netlink_acceptance.py` | MAINTENANCE / REVIEW | Type-2 fixture is a control-plane GoBGP/FRR test; standalone Netlink acceptance exercises legacy `bgp_ad_handler`, not OVN/OVS dataplane. It explicitly reports outstanding sibling-preservation risk. |
| `tools/e2e/multi_node_acceptance.py`, `cross_domain.py`, `endpoint_lifecycle.py`, `external_recovery.py`, `final_drain.py`, `remote2_restart.py` and matching tests | Conditional contract migration; retain R3/recovery | See EVPN-REVIEW-005: R4, R3 and H1 protect different assertions, and strict policy and foreign-route fixtures remain separate. |
| OVSDB tests and `tools/run-framework-ovsdb-e2e.sh` | MAINTENANCE | Retained production functionality, outside the selected Operator Netlink profile; do not silently remove regression coverage. |

## Historical milestone candidates

The table records EVPN-REVIEW-004's original dispositions; the later
EVPN-REVIEW-005 matrix revises them to conditional contract migration and
retirement instead of one-for-one rewrites. The three
unconfigured owned-backend paths are statically incompatible with
successful apply; other live fixture executability is unverified.
Candidate functional renames are proposals only; preserve identifiers in
`docs/internal/validation-history/` and inspect external callers before changing
names or gates.

| File / test | Gate or tier | Proposed disposition |
|---|---|---|
| `i11b_ovn_endpoint_gobgp_e2e_test.go` / `TestI11bRealPodLifecycleToGoBGP` | `I11B_E2E` | REWRITE; experimental pod lifecycle to GoBGP |
| `i11c_mobility_e2e_test.go` / `TestI11cMobilityAcrossNodes` | `I11C_E2E` | REWRITE; experimental controlled mobility, not zero-loss mobility |
| `i11c_recovery_e2e_test.go` / `TestI11cRecoveryRestartAndOutage` | `I11C_RECOVERY_E2E` | REWRITE; experimental in-process restart and outage |
| `i12_gobgp_frr_e2e_test.go` / five `TestGoBGPFRRType2*` tests | `I12_E2E`, `I2A_E2E`, `I2A1_E2E`, `I2A2_E2E`, `I2A3_E2E` | REWRITE; experimental route, VXLAN, packet, lifecycle and import contracts differ |
| `i12_topology_discovery_test.go` / two `TestResolve*` tests | Offline | KEEP while historical helper callers remain |
| `i2b2_gobgp_ovn_evpn_import_e2e_test.go` / `TestGoBGPFRRType2OVNNetlinkImport` | `I2B2_E2E` | REWRITE; experimental import and withdrawal |
| `i2b3_bidirectional_e2e_test.go` / `TestI2B3aReverseEVPNPathAndVTEPValidation`, `TestI2B3bBidirectionalEVPNICMP` | `I2B3_E2E`, `I2B3B_E2E` | REWRITE; experimental reverse and bidirectional packet paths |
| `i2c0_ovn2609_arp_suppression_e2e_test.go` / `TestI2C0OVN2609NativeEVPNARPSuppression` | `I2C0_E2E` | REWRITE; experimental ARP behavior is not replaced by generic ping |
| `remote_type2_d22d_test.go` / two `TestD22d*` tests | Offline | RENAME while preserving distinct conflict partitions |

Tracked-text search for the listed milestone environment gates found direct
references in their test files; it did not establish absence of dynamic or
external consumers. No gate removal is proposed yet.

## Proposed tier structure

1. Offline unit, protocol and harness contracts (`go test ./...` and the
   documented Python discovery commands).
2. Root-required security and kernel contracts, in an authorized disposable
   guest only; distinguish skips in offline runs.
3. Component integration: real peer/provider and isolated components.
4. Selected release E2E: documented Netlink, CNI, Operator and two-chassis
   contracts, with packet and ownership evidence.
5. Experimental/research: external domains, controlled mobility, campaign
   combinations, and incomplete operational qualification.
6. Maintenance/compatibility: direct OVSDB and legacy retained components.
7. Historical evidence: documents and retained evidence, not an executable
   tier or a current-HEAD PASS.

These tiers are a proposal, not yet stable new commands or a reduced acceptance
gate. They do not authorize omitting unique checks.

## Generated files and unresolved work

Ignored local `__pycache__` and `.pyc` files exist under `deploy/kind`, `tools`,
`tools/e2e`, and `tools/lib`. They are already covered by `.gitignore`; none
were deleted. No private evidence or unrelated files were removed.

Outstanding Phase A work: complete per-function and fixture inventory with
unique assertions and environment/dependency mapping; inspect shell scripts,
test-only images/manifests, all gates and generated/untracked artifacts; compare
duplicate groups against actual production contracts and current runners;
specify exact supported, experimental and maintenance entry points; map each
proposed merge/removal to replacement assertions and preserved historical
evidence; and calculate a justified suite-wide projected after-inventory.
The separately approved FIX-001 and FIX-002 changes do not authorize any
additional removal or merge.
