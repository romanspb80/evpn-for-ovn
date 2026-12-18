# EVPN-REVIEW-006B-FIX-001: bounded coverage repair

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

This package is the only approved Phase B work. Global Phase A remains open;
the [isolated](isolated-secondary-cni.md) and
[Operator](operator-secondary-cni.md) audits remain historical records of
the source before this package. No runner, production, Go, helper or manifest
changes were made.

## Baseline and results

HEAD: `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`; UID 1000. Before edits,
the worktree already contained:

```text
 M README.md
 M docs/README.md
 M docs/architecture/network-topologies.md
 M docs/guides/deployment-and-integration.md
 M docs/guides/network-topologies.md
 M docs/internal/validation-history/two-chassis.md
 M docs/project/capability-matrix.md
 M docs/roadmap/README.md
 M docs/uml/README.md
 D docs/uml/multidomain-gobgp-gobgp-type2.puml
 D docs/uml/multidomain-gobgp-gobgp-type2.svg
 D docs/uml/multidomain-type2-flow.puml
 D docs/uml/multidomain-type2-flow.svg
 M docs/use-cases/README.md
?? docs/internal/test-audit/
?? docs/internal/test-suite-audit.md
?? docs/internal/test-suite-cleanup-plan.md
?? docs/internal/test-suite-inventory.csv
```

| Suite | Before | After | Skips and reasons |
|---|---:|---:|---|
| isolated secondary CNI | 88 passed | 88 passed | None |
| Operator secondary CNI | 104 passed | 102 passed | None |
| Total | 192 passed | 190 passed | None |

Individual verbose before/after outcomes, including class-qualified selectors,
are recorded in [phase-b-006b-fix-001-results.txt](phase-b-006b-fix-001-results.txt).
The original pre-edit run produced the baseline totals above, but its
temporary verbose logs were not available after the session changed. The
recorded individual baseline outcomes therefore come from a repeat of only
these two suites using the original test sources reconstructed from HEAD in
temporary sibling modules; their module names differ from the originals.
The runner and production sources were not changed. There were no skipped
tests or skip reasons. These are unprivileged offline results, not live
qualification. Three declarations were removed after
assertion transfer, ten audited declarations rewritten, two additionally
renamed for accuracy, and one new regression declaration added: 192 - 3 + 1
= 190. Nine retained declarations were renamed in total: two isolated and
seven Operator, including the two rename-only dispositions and names changed
as part of rewrites or merges. These categories overlap. No other methods
were removed.

## Assertion transfer and selector mapping

Selectors below are methods in the indicated test modules; class names are
preserved. A renamed selector no longer works as a direct `unittest` selector.
Tracked files contain no external references to the old selectors; unknown
external invocations remain a compatibility risk.

| Class and original selector | Current selector / preserved assertion |
|---|---|
| isolated `PrimaryOwnershipTests.test_primary_routes_allow_additional_entries_after_cni_del` | merged into `test_primary_route_addition_is_allowed_during_pod_lifecycle`: named subtests directly call both `assert_primary_preserved` and `assert_primary_restored` on the same added primary route. |
| isolated `SecondaryRuntimeSafetyTests.test_worker_preflight_refuses_pid_reuse_with_stale_receipt` | `test_worker_cleanup_rejects_reused_pid_with_changed_start_ticks`: actual worker cleanup with receipt written by startup, unchanged PID and changed `/proc` start ticks, exact diagnostic, no OVS/controller stop, receipt and pidfiles retained. |
| isolated `SecondaryRuntimeSafetyTests.test_worker_starts_vswitchd_without_module_helper` | `test_worker_requests_scoped_vswitchd_start_after_module_preflight`: verifies the requested scoped startup, receipt and failure path; does not claim that a real helper was not executed. |
| Operator `OperatorRunnerTests.test_inventory_fdb_reports_missing_device_local_entry` and `test_inventory_fdb_accepts_externally_learned_entry_and_bridge_rows` | `test_inventory_fdb_classifies_learned_and_bridge_only_rows`: observed learned row plus bridge rows; bridge-only input returns `MISSING` and preserves the exact `bridgeMasterRows`. |
| Operator `OperatorRunnerTests.test_external_workload_bridge_fdb_reports_missing_exact_entry` and `test_external_workload_bridge_fdb_accepts_observed_bridge_row` | `test_external_workload_bridge_fdb_classifies_observed_and_missing`: observed exact row and empty input returning exactly `MISSING` with null entry. |
| Operator `OperatorRunnerTests.test_ovs_collection_rejects_missing_endpoint_flow` | `test_ovs_collection_requires_remote_flow_and_reports_local_flow_count`: both-flow control, zero local-flow observation, and exact missing remote-flow rejection. |
| Operator `OperatorRunnerTests.test_inventory_scenario_orders_real_discovery_provision_and_activation` | `test_inventory_scenario_propagates_discovery_and_orders_prerequisites`: actual orchestration with mocked stages, partial prerequisite ordering and identity propagation, not real provisioning. |
| Operator `OperatorRunnerTests.test_worker_cni_executable_staging_repairs_copy_ownership_before_activation` | `test_worker_cni_executable_staging_requests_verified_owned_destination`: requested destination, pinned digest, owner/mode and verification order; filesystem repair is not executed. |
| Operator `OperatorRunnerTests.test_inventory_result_requires_live_forwarding_for_pass` | `test_inventory_result_renders_assigned_forwarding_status`: result rendering from an assigned status, not live forwarding. |
| Operator `OperatorRunnerTests.test_inventory_workload_capture_verification_uses_endpoints_with_icmp_identifiers` | `test_inventory_capture_stop_receives_endpoints_with_icmp_identifiers`: copied endpoints and ICMP IDs passed to the mocked capture-stop boundary, not packet verification. |

Independent conflicting, duplicate, malformed and wrong-identity FDB tests
remain separate. Exact selector outcomes are in the results file. The
inventory preserves original rows, source locations and audit dispositions
for traceability; affected rows identify the current selector and
implementation, and the added regression has its own current row.

## Repaired boundaries and limitations

* PID identity uses the supported `PID:start_ticks` receipt and synthetic
  `/proc` files. The unchanged-identity control is the existing
  `SecondaryRuntimeSafetyTests.test_missing_southbound_database_stops_only_receipted_ovs_processes`,
  which exercises the same worker cleanup with matching identities and
  confirms the exact receipted OVS stop. All process control commands are
  fixture fakes. The old preflight test stopped earlier at the nonempty
  runtime guard, and did not verify PID reuse.
* Module preflight failure remains independently tested by
  `test_worker_refuses_missing_kernel_module_before_mutation`; mocked
  `ovs-ctl` cannot establish whether a real module helper executes.
* VXLAN identity has a valid control and separate interface, VNI, local VTEP,
  UDP port, bridge and link-state violations. Gap-selector failures reach
  their own scenario/offline guards with confirmation supplied, and runner
  and lock mocked; the later confirmation guard cannot satisfy the assertion.
* Negative publication candidates are parsed and compared field-by-field:
  worker identity, VTEP identity, and inventory/publication revision,
  including unrelated-field preservation, immutable input and hashes. An
  in-memory mocked counterfactual swapping worker/VTEP candidates caused
  both respective subtests to fail.
* FRR tooling checks verified exact owned container before mocked Docker
  execution, checks capabilities and evidence, and performs no mutation if
  ownership or container identity fails. Executable staging checks requested
  helper arguments and verification, and the separate invalid-destination
  test forbids the helper, Docker and worker calls. Neither proves actual
  filesystem ownership repair; the separate privileged shell tests remain.
  Source order is `run` → `provision` → `install_multus` → staging and
  verification, before inventory `test_endpoints` activates the core. The
  staging unit test itself does not execute this whole cross-boundary chain.
* The baseline manifest test calls the real writer in a temporary directory
  with required synthetic artifacts, validates content digests and manifest
  checksum, and confirms a missing required file fails. Provenance and Docker
  observations are mocked. Existing tests independently retain allowlist and
  regular-file/symlink checks.
* New `EndpointDispatchTests.test_base_dispatch_checks_then_calls_subclass_hook_before_deletion`
  invokes the real base orchestration and a real overriding subclass hook.
  Synthetic pod creation and mocked CHECK/DEL boundaries establish identity
  propagation and the order ADD boundary → CHECK boundary → hook → DEL
  boundary. An injected hook exception prevents DEL, cleanup and success
  evidence. This does not execute actual CNI ADD/CHECK/DEL or live endpoints.

## Blocked decisions and remaining qualification

1. **Local OVS flow acceptance:** `collect_ovs_dataplane` rejects absence of
   the imported remote MAC but only records the local-flow count;
   `verify_inventory_forwarding` requires remote flow and tunnel counter
   deltas, not local-flow advance. Whether a missing local flow should block
   acceptance requires a product decision; no new rejection was invented.
2. **Policy generation:** the candidate named `untrusted-policy-generation`
   changes inventory and publication revision to zero, not a policy-generation
   field. Decide whether a true policy-generation mutation is required.
3. Live/root qualification remains necessary for actual helper execution,
   CNI lifecycle and hook integration, owned container/filesystem mutation,
   independent Geneve/VXLAN packets and forwarding, recovery, journals,
   receipts, API outage and missed DEL. No live/root runs, infrastructure,
   image builds or Docker cleanup were performed here.

## Verification commands

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
  -s tools/e2e -p 'test_isolated_secondary_cni.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
  -s tools/e2e -p 'test_operator_secondary_cni.py' -v
git diff --check
```

The two commands passed as shown above; the final whitespace check and
individual recorded outcomes apply to this bounded package only.
