# EVPN-REVIEW-006B-FIX-002: bounded implementation

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

The [owner-approved D01–D09](approved-architecture-decisions.md) supersede
the decision requests in historical audits; approval is not qualification.
Global Phase A remains open. This package does not implement VM-C, retire a VM
or historical runner/gate, remove a backend, change release requirements, or
modify OVN dataplane behavior.

## Baseline and scope

HEAD was `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`. Before this package
the worktree already had modified `README.md`, `docs/README.md`,
`docs/architecture/network-topologies.md`, both deployment/network guides,
`docs/internal/validation-history/two-chassis.md`, the capability matrix,
roadmap, UML and use-case READMEs; four `docs/uml/multidomain-{gobgp-gobgp-type2,type2-flow}.{puml,svg}`
files were deleted. Both secondary-CNI test files included prior FIX-001
changes. `docs/internal/test-audit/`, `test-suite-audit.md`,
`test-suite-cleanup-plan.md` and `test-suite-inventory.csv` were untracked
prior audit artifacts. All were retained.

The baseline had 88 isolated, 102 Operator secondary-CNI, 33 VM, five foreign
witness and ten Operator ownership declarations: **238**. The four affected
Python suites were run before changes. The unchanged VM suite and full Go
baseline were not rerun.

## Assertion and selector mapping

Each old name below is relative to the indicated test class and file. Existing
selectors are not compatibility aliases; external consumers need to update.

| Group and original declarations | Retained selector and exact partitions |
|---|---|
| M-01 `DatapathLookupTests.test_exact_logical_switch_uuid` | Unchanged: exact logical-switch UUID, returned datapath UUID, key 42 and external ID. |
| M-01 `test_missing_or_ambiguous_datapath_rejected`, `test_invalid_key_rejected`, `test_unexpected_output_rejected` | `test_datapath_rejects_missing_ambiguous_invalid_or_malformed_input`: missing, duplicate and wrong switch; seven invalid key shapes; six malformed outputs and invalid switch UUID, with named subtests and `found` / `tunnel_key` / output diagnostics. |
| M-02 `PortBindingTests.test_missing_wrong_chassis_wrong_worker_and_down_timeout`, `test_duplicate_bindings_or_chassis_rejected` | `test_binding_identity_and_ambiguity_fail_with_specific_diagnostics`: absent binding/chassis, wrong chassis/worker, down, duplicate binding/chassis; timeout versus ambiguity remains distinct. Immediate success and polling retry remain separate. |
| M-08 `OwnershipReceiptTests.test_foreign_witness_is_unavailable_without_preexisting_inventory`, `test_foreign_witness_only_reports_preexisting_resources` | `test_foreign_resource_report_distinguishes_unavailable_captured_and_preserved`: exact unavailable, captured and comparison-complete preserved output. `test_foreign_resource_comparison_requires_exact_preexisting_identity` remains separate; formatting is not independent verification. |
| M-09 `OperatorOwnershipTests.test_valid_chain`, `test_rejects_stale_or_foreign_evidence` | `test_owned_chain_accepts_valid_and_rejects_stale_or_foreign_evidence`: valid fixture and ten fresh mutated fixtures for generation, lease, owner, receipt, rollout, image, config path, host path, pod owner and placement, retaining each diagnostic. Separate journal, fence, inventory, CLI, provider and cleanup tests remain. |
| Foreign witness `test_exact_identity_across_lifecycle_and_atomic_owner_cleanup` | `test_exact_identity_lifecycle_guarded_command_and_absence_observation`; wording intentionally no longer claims mocked atomicity. |
| D09 `InventoryGapTests.test_negative_publications_preserve_original_and_name_each_axis` | `test_negative_publications_preserve_original_and_inventory_revision_axes`. |
| D09 candidate `untrusted-policy-generation` | `untrusted-inventory-revision`. The old label is not an alias; historical evidence retains its original terminology. |
| Historical Go `TestGoBGPFRRType2Lifecycle/mac_mobility` | Removed only this unconditional `t.Skip` subtest, which had no executable assertion. Parent, gate, lifecycle subtests and historical evidence remain. No mobility validation is claimed. |

## Foreign witness, D08 and D09

The witness fake exercises exact create lookup and receipt UUID/name/owner,
the exact single guarded `wait-until`/`destroy` argument sequence and a
separate UUID-list read, followed by the cleanup record. Four otherwise valid
fixtures mutate UUID, name, owner or ports and reach the specific identity
diagnostic without destroy or a cleanup success record. A simulated transaction
failure cannot proceed to absence observation or report success. The new
retained-UUID regression confirms a nominal transaction followed by an
independent list still containing the receipt UUID fails without reporting
success. This fake unconditionally models deletion on `destroy`: it checks
command construction and failure boundaries, **not OVSDB transaction
atomicity**. A real guarded transaction and independent post-transaction
observations remain live qualification requirements.

D08: the existing collector checks the imported remote MAC and records local
flow counts, while the actual forwarding verifier requires remote-flow and
RX/TX tunnel advances. The collector test retains the missing remote negative
and zero local observation. The added offline forwarding control runs the
forwarding verifier with zero local flow and valid advancing remote/tunnel
counters; capture, external commands and some observations are mocked, so it
does not prove live packet attribution. Distinct nonadvancing RX, TX and remote
flow negatives remain; packet-correlation checks remain unchanged. Current
documentation states that local flow is diagnostic.

D09: `inventory_negative_publications` sets `inventory.json`'s numeric
`revision` and the outer publication `revision` to zero, then recomputes
SHA-256 over compact JSON. Its worker and VTEP cases modify only their named
axis, preserve the original input and unrelated keys, and recompute the digest.
No separate production policy-generation field was found in the scoped
`pkg`/`deploy/operator` search; this is not a new policy API. Tracked search
found the generator consumed by its offline test only, not H054. H054 instead
constructs its own `stale-revision`, node-UID, VTEP and other proposals, checks
rejection and unchanged publication/reservation, journals and survivor
observations in `inventory_trust_cases.py`. Those independent security
observations are unchanged; neither their existence nor this rename proves
that the generator is exercised live. Unknown external selector consumers
remain a compatibility risk.

## Verification and accounting

Individual before/after test results and skip reasons are recorded in
[FIX-002 offline outcomes](phase-b-006b-fix-002-outcomes.md). No live/root
execution was requested or performed.

| Check | Before | After |
|---|---|---|
| isolated secondary CNI | 88 PASS, 0 SKIP | 84 PASS, 0 SKIP |
| Operator secondary CNI | 102 PASS, 0 SKIP | 103 PASS, 0 SKIP |
| foreign witness | 5 PASS, 0 SKIP | 6 PASS, 0 SKIP |
| Operator ownership | 10 PASS, 0 SKIP | 9 PASS, 0 SKIP |
| `go test ./pkg/evpn -run '^TestGoBGPFRRType2Lifecycle$' -count=1 -v` | command succeeds; selected live test **SKIP**, `I2A3_E2E=1` not set | same; **SKIP**, not PASS |

In-memory counterfactuals bypassed, one at a time, datapath and binding
rejection, owned-chain verification, UUID absence and OVS counter rejection;
the corresponding focused tests failed as intended. No production source was
modified for these checks. `git diff --check` succeeded. The IDE build reported
success with limited build diagnostics; it is not live qualification.

Four consolidations transfer five Python declarations: M-01 −2, M-02 −1,
M-08 −1, M-09 −1. Two new regressions add +2 (forwarding control and
post-transaction UUID presence). Therefore 238 − 5 + 2 = **235**, with
84/103/33/6/9 in the five files. VM count is static; no VM test ran.
The four consolidated groups preserve their mapped logical cases. Two witness
tests and one transaction-failure test were rewritten/strengthened; D08
counter partitions were strengthened. D09 renamed one Python test and one
candidate label; witness renamed one Python test; consolidation selector
changes are listed above. One assertion-free Go subtest was removed, not a
top-level Go declaration. No deferred VM retirement is counted as a saving.

## Deferred VM work and action safety

M-03 through M-07 are
`SUPERSEDED_BY_APPROVED_ARCHITECTURE_MIGRATION`, not implemented. Their source,
pin, identity and evidence contracts are not retired.

| Classification | Findings |
|---|---|
| `TRANSFER_TO_VM_C` | Host authorization and identity; source/image/binary pins; isolation; failure, interruption, evidence transport and nonpromotion; independent witness and scoped inner-lab cleanup. |
| `RETIRE_WITH_VM_COMPONENT` | Vagrant transport parsing, dedicated box cache, libvirt XML and project-managed VM lifecycle tests, only after no project action depends on them and provider responsibility is established. |
| `TEMPORARILY_REQUIRED_UNTIL_MIGRATION` | Existing VM-A receipts, DMI/host checks, preflight, CLI, source/image verification, collection and guarded stop/destroy. No existing safeguard is weakened. |
| `REQUIRED_INDEPENDENT_OF_VM` | Foreign witness exact identity, independent absence reads, Operator ownership/journals, packets and required forwarding counters; real kernel peer authentication. |

`checked_domain` requires a completed receipt and checks Vagrant machine ID,
libvirt domain/pool/network, other attachments and disks before dispatched
actions. Incomplete creation fails closed and may need manual inspection;
caller-side no-destroy tests and interruption coverage are missing. This is
an unverified action boundary, not a demonstrated unauthorized destroy:
do not use project `destroy` for partial or ambiguous state, or treat a
guard-only unit test as proof of safe cleanup. `operator_result_summary`
copies an inconsistent `PASS` and nonzero cleanup exit; it is a renderer,
not proof that the scenario promotes failure. Do not treat summary alone as
an acceptance decision. Replacement must independently reject inconsistent
or incomplete evidence.

## EVPN-REVIEW-011A handoff: disposable host migration

Do not implement this handoff in FIX-002. Reuse the guest preflight in
`tools/e2e/vm_lab_guest.sh` as source material: DMI identity, local/default
Docker, empty Docker/Kind/Kubernetes state, no host-shared mounts, source,
image and executable digest checks, kernel and peer-pidfd requirements.
Existing `--confirm-disposable-host`, `containerlab.py` lease/ownership and
`checked_domain` are useful but none alone proves external host authorization.
Define explicit authorization bound to host and run, isolation/dedicated
kernel and daemon, wrong-host/shared-state refusal and private evidence before
any privileged action. Current VM DMI assumptions cannot simply authorize an
arbitrary external host.

Document migration when qualified; these are **existing scenario entrypoints**,
not a ready VM-C safety replacement:

| Old VM `run` selector | Existing scenario invocation on an authorized host |
|---|---|
| `baseline` | `tools/run-operator-secondary-cni-e2e.sh --confirm-disposable-host` |
| `continuity` | same plus `--continuity-ctr <path> --continuity-ctr-sha256 <sha256>` |
| `both` | execute both above, even if the first fails, aggregate both outcomes without false PASS |
| `operator-inventory-type2-two-worker` | same plus `--scenario operator-inventory-type2-two-worker --continuity-ctr <path> --continuity-ctr-sha256 <sha256> --inventory-gobgpd <path> --inventory-gobgpd-sha256 <sha256>` |

Specify the guest OS, kernel/module and peer-pidfd capabilities, Docker,
Kind, kubectl, Containerlab, Go, source commit/archive and exact OVN image
identity/receipt, ctr and GoBGP pins for each scenario; reuse existing
`build_provenance.py`, `ovn_image.py`, inventory evidence manifest/checksum
and per-node identity validators. Source receipts are not independent
publisher signatures. Preserve independent host, runtime and API observations.
Replace VM `collect` and `summary` with private, integrity-checked evidence
export and semantic validation of statuses, exits, skips, cleanup and required
artifacts; failed collection/interrupt must not promote success.

External provisioner owns creation, destruction, VM disks/network and any
recovery of partial VM creation. After replacement and qualification only,
review `tools/vm-e2e-lab.py`, `tools/e2e/vm_lab_guest.sh`,
`tools/e2e/test_vm_e2e_lab.py`, `deploy/containerlab/vagrant-secondary/`
and the current VM guide for retirement/migration; shared validators may
remain. Verify offline positive/negative authorization, wrong host, pins,
failure aggregation, evidence tampering and no-mutation boundaries; separately
authorize root/kernel tests and two clean-room live runs on the same final
commit, including independent observation and scoped cleanup. Historical gates,
R4/H1 and cross-chassis mobility need their own contract transfer/qualification.
