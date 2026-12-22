# EVPN-REVIEW-006B.1: isolated secondary CNI tests

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Complete bounded source audit; no Phase B approval.** All 88 original
`test_` declarations in `tools/e2e/test_isolated_secondary_cni.py` are
classified below and in the matching inventory rows. No runtime, test, runner,
production code or historical evidence was changed. This is offline
source-level evidence, not a live network result. Prior
[fixture architecture](e2e-execution-architecture.md),
[campaign contracts](e2e-contract-consolidation.md), and
[image/Containerlab findings](python-harness.md) are not repeated.

## Fixture boundary and consumers

`IsolatedSecondaryCNI` builds a separately owned OVN/OVS secondary domain in
a two-worker Kindnet cluster, installs Multus, verifies primary CNI before and
after, correlates real `net1`/Geneve captures, and validates owned CNI
ADD/CHECK/DEL and cleanup (`isolated_secondary_cni.py:569-695,1250-1510,
1690-1899`). Its image and source checks complement the already-audited
provenance and Containerlab lifecycle; they do not prove live forwarding.
Independent foreign-switch checks are not equivalent to observing arbitrary
foreign infrastructure.

Maintained consumers: `tools/run-cni-isolated-secondary-e2e.sh` uses the base;
`OperatorSecondaryCNI` extends it with Operator deployment/authentication
(`operator_secondary_cni.py:1041-1125`); `OperatorInventoryType2` adds
inventory/FRR and overrides workload failure capture (`:1620-1731,3463-3474`);
`LifecycleGaps` adds missed-DEL/API failure injection before deletion
(`cni_lifecycle_gaps.py:109-137`). Both subclasses inherit significant
base setup, identities and cleanup, but can override individual hooks.
`test_operator_secondary_cni.py:1490-1508` tests the *Operator* worker
manifest's single OVN container, not the base manifest's two-container and
namespace contracts. Its `:327-357` tests the inventory-specific failure
collector, which intentionally does not call the base collector; the
base failure collector at `test_isolated_secondary_cni.py:18-44` remains
distinct. `test_cni_lifecycle_gaps.py:168-180` tests authenticated continuity
and independent foreign-witness prerequisites; it does not prove base ADD,
CHECK, pre-delete hook and DEL ordering. Unknown external callers remain a
compatibility risk.

The base `test_endpoints` invokes primary snapshot, binding, independent
witness, CNI CHECK, traffic and `endpoints_before_delete` **before** deleting
the pods and verifying actual DEL (`isolated_secondary_cni.py:1280-1328`).
That virtual boundary is needed by Operator and lifecycle gaps, irrespective
of whether composition later replaces inheritance. Existing scoped unit
methods do **not** by themselves verify the complete hook ordering; a
future refactor must add a focused orchestration test rather than claim they
already do. `verify_cleanup` compares ADD and DEL sandbox/UID/interface,
OVN/OVS/veth absence and foreign state (`:1733-1787`); this file mostly tests
its input helpers, not an actual live ADD/DEL.

## Per-method classification

All entries in the following tables refer to the exact file
`tools/e2e/test_isolated_secondary_cni.py`; class headings plus method and
line uniquely identify each declaration. **Tier:** every row is an unprivileged
offline harness/contract test; temporary scripts, synthetic packets and mocks
do not establish live product forwarding. **Consumers:** unless otherwise
specified, the base and its Operator/inventory/gap descendants share the
fixture or its helper; the runtime-script rows apply when their inherited
worker/central deployment is selected. Operators can override individual
hooks. **Overlap:** a referenced row shares setup or a validator; stated
partitions are retained unless a precise merge is specified below. When a row
describes only a positive or only a negative partition, the other is not
asserted by that method. An expected failure is a negative assertion, not a
successful live run.

### WorkloadFailureEvidenceTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 18 `test_records_failed_and_timed_out_diagnostic_commands` | `capture_workload_failure`: emits diagnostics for both workers/OVN and failed exit; timeout recorded as error, not lost. Inventory's distinct override at Operator test `:327` is not a replacement. | KEEP |
| 46 `test_capture_happens_before_lab_teardown_and_preserves_failure` | `run`: `IsolationError` propagated; capture precedes `down`. Shares mocks with :69, but exception partition differs. | KEEP |
| 69 `test_unexpected_error_preserves_traceback_and_captures_before_cleanup` | `run`: unexpected `TypeError` retains traceback and propagates after capture-before-down; :46 lacks traceback/unexpected-error check. | KEEP |
| 94 `test_worker_forwards_check_and_preserves_nonzero_output` | `worker`: nonzero CompletedProcess returned with `check=False`, timeout forwarded; default checked failure raises. Exact docker exec worker is boundary, not a live Docker run. | KEEP |

### SecondaryCentralManifestTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 125 `test_numeric_sbdb_remote_requires_owned_service_and_ready_central_backend` | `secondary_sbdb_remote`: IPv4/IPv6 remote formatting; empty, malformed, unspecified, loopback and multicast rejected. :137 tests identity/readiness instead. | KEEP |
| 137 `test_rejects_wrong_port_owner_or_unready_foreign_backend` | Same validator: wrong owner or target port errors; foreign UID and not-ready backend retry signal. No positive assertion; :125 supplies valid control. | KEEP |
| 152 `test_central_runtime_directories_are_pod_owned_empty_dirs` | `deploy_secondary_ovn`: owned pod-local runtime/data, control-plane scheduling, no host PID/network; ready SB endpoint passed to worker. Mock manifest only, not running OVN. | KEEP |
| 191 `test_workers_keep_host_pid_and_run_scoped_runtime_mounts` | `deploy_runtime_daemonset`: host PID/network, host-to-container netns propagation, run-owned mounts and connected-only readiness; rejects disconnected/not-connected/empty grep strings. Operator manifest test :1490 has different container composition. | KEEP |
| 232 `test_worker_rejects_private_netns_source_before_deployment` | `deploy_runtime_daemonset`: private netns mount causes error before apply; :191 has shared positive. | KEEP |

### DatapathLookupTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 254 `test_exact_logical_switch_uuid` | `datapath_tunnel_key`: exact switch selects datapath UUID, tunnel key and external ID. Inventory `operator_secondary_cni.py:3474` consumes it. | KEEP |
| 260 `test_missing_or_ambiguous_datapath_rejected` | Same lookup rejects no match, duplicate and wrong switch; distinct from malformed input :270. | KEEP |
| 265 `test_invalid_key_rejected` | Same lookup rejects null, zero, negative, oversized, string, bool and OVSDB empty-set keys. | KEEP |
| 270 `test_unexpected_output_rejected` | Same lookup rejects malformed JSON/rows/map and invalid switch UUID; :260 covers well-formed absence/ambiguity. | KEEP |

### PortBindingTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 299 `test_exact_up_binding_to_expected_worker` | `wait_for_binding`: exact chassis UUID/name/worker and up binding returned; bounded `ovn-sbctl --timeout=5`, no `--wait=hv`. Inventory uses same method; its test at Operator :1196 mocks it, not replacement. | KEEP |
| 305 `test_missing_wrong_chassis_wrong_worker_and_down_timeout` | Same poller: missing binding/chassis, mismatched UUID or worker and down binding time out; :316 rejects ambiguity immediately. | KEEP |
| 316 `test_duplicate_bindings_or_chassis_rejected` | Same poller rejects duplicate bindings/chassis rather than selecting one; no positive assertion. | KEEP |
| 324 `test_poll_retries_until_binding_becomes_ready` | Same poller waits through absent binding to ready; :299 only immediate success. | KEEP |

### PrimaryOwnershipTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 340 `test_lab_rejects_missing_kernel_module_before_provisioning` | `initialize` rejects missing host OVS kernel module before `lab.init`; worker preflight :696 is a different host/namespace boundary. | KEEP |
| 366 `test_primary_inventory_accepts_additive_secondary_links` | `assert_primary_preserved` accepts extra secondary link with all primary state intact; :445 checks addresses, not links. | KEEP |
| 372 `test_primary_link_deletion_is_rejected` | Same validator rejects missing primary link; :379 checks changed identity instead. | KEEP |
| 379 `test_primary_link_mutation_is_rejected` | Same validator rejects changed primary ifindex; :372 checks absence. | KEEP |
| 386 `test_primary_cni_identity_change_is_rejected` | Same validator rejects replacement Kindnet Pod UID; not covered by link or config checks. | KEEP |
| 393 `test_primary_cni_config_change_is_rejected` | Same validator rejects changed primary conflist hash; distinct from Kindnet UID. | KEEP |
| 400 `test_primary_address_change_is_rejected` | Same validator rejects mutated primary IPv4 address, not just missing interface; :407 tests absence via restored wrapper. | KEEP |
| 407 `test_missing_primary_address_is_rejected` | `assert_primary_restored` rejects empty existing address list after DEL; :470 rejects absent interface key. | KEEP |
| 414 `test_primary_route_removal_is_rejected` | `assert_primary_preserved` rejects removal of baseline route; :463 changes route gateway. | KEEP |
| 421 `test_primary_route_addition_is_allowed_during_pod_lifecycle` | `assert_primary_preserved` allows an added route; retain as target for :427 with an added subtest invoking restored wrapper too. | KEEP |
| 427 `test_primary_routes_allow_additional_entries_after_cni_del` | `assert_primary_restored` allows the identical added route; wrapper delegates directly to `assert_primary_preserved` (`isolated_secondary_cni.py:424-425`). Move its direct wrapper call into :421 before removing declaration. | MERGE |
| 433 `test_primary_identical_state_and_reordered_addresses_and_routes` | `assert_primary_restored` accepts unchanged and reordered IPv4/IPv6 addresses and routes; not the additive partitions :427/:445. | KEEP |
| 445 `test_additional_addresses_on_primary_and_unrelated_links_are_allowed` | `assert_primary_restored` permits additional primary and unrelated-link addresses; unlike :366 tests address sets. | KEEP |
| 456 `test_changed_primary_prefix_is_rejected` | Restored wrapper rejects changed prefix, even if IP stays same; :400 changes IP. | KEEP |
| 463 `test_changed_primary_route_is_rejected` | Restored wrapper rejects mutated gateway, not merely missing route :414. | KEEP |
| 470 `test_missing_primary_address_interface_is_rejected` | Restored wrapper fails when interface key disappears; :407 checks present but empty address list. | KEEP |
| 477 `test_primary_snapshot_is_recorded_before_failed_assertion` | `verify_primary`: records both workers' observed snapshot before address failure; snapshot evidence must survive failure. | KEEP |
| 490 `test_logical_switch_port_name_matches_node_agent_identity` | `expected_lsp_name`: exact sanitized 63-character bounded name for a known UID; Operator calls helper with alternative network IDs (`operator_secondary_cni.py:2023`). This golden guards fixture naming intended to match Node-Agent (`pkg/nodeagent/server.go:409-413,966`), but does not independently execute the Go implementation. | KEEP |
| 496 `test_secondary_addresses_use_documentation_only_network` | `secondary_ip`: exact A/B addresses used by NAD and probes, both documentation prefix; gap scenario uses same helper. Constants are scenario-specific configuration, not general IPAM policy. | KEEP |
| 500 `test_host_preflight_accepts_only_empty_ovs_ovn_inventory` | `assert_host_dataplane_isolated`: empty processes/sockets/links allowed; :505 rejects foreign link and namespace tests cover unverified processes. | KEEP |
| 505 `test_host_preflight_rejects_existing_ovs_datapath` | Same guard refuses existing `br-int` on host; worker `:622` protects a different namespace. | KEEP |

### ProcessNamespaceTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 514 `test_permission_denied_uses_read_only_privileged_namespace_lookup` | `process_netns`: mocked permission failure triggers bounded `sudo -n stat` and returns observed inode; command is not executed privileged here. :522 checks unresolvable cases. | KEEP |
| 522 `test_namespace_uncertainty_remains_host_or_unknown` | Same helper distinguishes denied, missing namespace on extant process and terminated process; :535 checks downstream ownership classification. | KEEP |
| 535 `test_unverified_nonhost_process_is_not_claimed_owned` | `host_dataplane_inventory` and guard: observed non-host is unverified, denied inspection is host-or-unknown and blocks startup; no claimed owner. | KEEP |

### SecondaryRuntimeSafetyTests

These execute the worker shell scripts against fake commands and temporary
files; they do not launch OVS/OVN. Preflight directory checks precede process
and namespace inspection (`deploy/containerlab/secondary-ovn-worker-preflight.sh:14-32`).

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 622 `test_worker_preflight_rejects_foreign_br_int_before_ovs_start` | Worker rejects foreign bridge before OVS start and retains directories; host guard :505 is separate. | KEEP |
| 631 `test_worker_exports_default_directories_to_child_preflight` | Worker with substituted default paths exposes directories to child preflight and reaches OVS call; text-substitution fixture is implementation-coupled. Reassess upon composition, preserving child environment behavior. | KEEP |
| 646 `test_worker_rejects_missing_directory_before_start` | Missing runtime directory prevents OVS start; distinct from occupied directory. | KEEP |
| 652 `test_worker_preflight_rejects_conflicting_process_before_ovs_start` | Foreign `ovs-vswitchd` blocks start and preserves directories; :663 additionally checks diagnostics. | KEEP |
| 663 `test_worker_preflight_reports_exact_foreign_process_identity` | Conflicting PID, namespaces, executable, parent/start time, command and cgroup appear in error; no start. :652 does not assert these diagnostics. | KEEP |
| 683 `test_worker_preflight_rejects_ambiguous_process_identity` | Conflict with inaccessible identity reports unavailable start/namespace and prevents startup, rather than claiming ownership. | KEEP |
| 691 `test_worker_preflight_accepts_empty_runtime_before_startup` | Empty preflight succeeds without invoking OVS; positive control for failures. | KEEP |
| 696 `test_worker_refuses_missing_kernel_module_before_mutation` | Worker kernel module absence prevents both OVS commands and filesystem changes; separate from host initialization :340. | KEEP |
| 706 `test_worker_starts_vswitchd_without_module_helper` | Checks mocked `ovs-ctl` argv and vswitchd socket/pidfile, but fails later on missing process identity; exact entire argv includes incidental spelling/order and does **not** directly observe that no module helper ran. Retain safe startup/socket semantics, replace over-specific assertion and instrument helper invocation. | REWRITE |
| 715 `test_worker_preflight_refuses_receipted_partial_startup` | Existing owner receipt and pidfile cause nonempty-directory refusal before OVS call; directories unchanged. This first guard also rejects the :727 fixture. | KEEP |
| 727 `test_worker_preflight_refuses_pid_reuse_with_stale_receipt` | Injects stale recorded start ticks but exits at the **same nonempty-directory guard** as :715, before reading `/proc/42/stat`. Does not prove cleanup detects PID reuse. Rewrite as receipt created during this invocation, mutate process start time before cleanup, assert no unowned stop; :715 retains the existing preflight rejection. | REWRITE |
| 741 `test_worker_preflight_rejects_conflicting_socket_before_ovs_start` | Occupied runtime path named `db.sock` blocks startup; the fixture is a regular file, so this is not an actual socket inspection. | KEEP |
| 750 `test_worker_preflight_rejects_stale_ownership_receipt` | Stale owner file in an otherwise empty directory blocks startup with no mutation. | KEEP |
| 759 `test_worker_preflight_fails_closed_when_inspection_tool_is_missing` | Missing `ps` command fails closed with no start or mutations; :767 is a link-command failure. | KEEP |
| 767 `test_worker_preflight_fails_closed_when_link_inspection_fails` | `ip` command nonzero emits inspection failure and leaves runtime untouched. | KEEP |
| 777 `test_worker_start_failure_does_not_run_unowned_stop` | Mock OVS start failure keeps `phase=starting` receipt and does not issue stop; :790 fails later at vswitchd. | KEEP |
| 790 `test_worker_vswitchd_failure_preserves_partial_runtime` | Failed vswitchd after OVS start retains partial receipt and avoids unowned stop; unique crash cut vs :777. | KEEP |
| 801 `test_missing_southbound_database_stops_only_receipted_ovs_processes` | Controller start failure after fake exact OVS process receipts results in start then scoped stop; does not demonstrate a real database outage. :840 checks changed controller prevents stop. | KEEP |
| 840 `test_changed_controller_identity_prevents_ovs_cleanup` | Controller PID file changes after startup: error and no OVS stop. It changes PID, **not** same-PID start time; does not replace the :727 rewrite. | KEEP |
| 894 `test_network_namespace_ambiguity_fails_closed` | Mismatched self/PID-1 network namespace refuses startup with no mutation; distinct from process namespace inventory on host. | KEEP |

### CentralRuntimeSafetyTests

These execute central shell logic against fake processes and temporary files;
they are not real OVN process lifecycle evidence.

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 992 `test_existing_database_fails_before_ovn_start` | `secondary-ovn-central.sh` detects pre-existing NB DB and does not start or mutate run dir. | KEEP |
| 1001 `test_stale_central_receipt_fails_before_ovn_start` | Existing owner receipt blocks start; distinct from pre-existing DB :992. | KEEP |
| 1008 `test_central_preflight_fails_closed_when_process_inspection_fails` | Failed `ps` inspection blocks start; not equivalent to worker's failure namespace. | KEEP |
| 1016 `test_partial_ovn_startup_failure_does_not_stop_unverified_processes` | Partial fake NB startup and failed start preserve recorded NB identity, absent northd receipt and no broad stop. | KEEP |
| 1030 `test_successful_ovn_runtime_is_stopped_only_after_exact_identity_check` | Fake complete startup reaches stop; :1038 changes identity before cleanup. | KEEP |
| 1038 `test_changed_process_identity_refuses_ovn_stop` | Changed NB PID during fake startup blocks stop; failure partition not supplied by :1030. | KEEP |

### GeneveEvidenceTests

The validator receives independently collected worker-underlay and `net1`
captures in the live scenario; these methods construct synthetic frames and
cannot substitute for capture lifecycle or live forwarding. Inventory also
uses `decode_geneve_pcap` (`operator_secondary_cni.py:3948`); its separate
validation has different VXLAN/external evidence.

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 1157 `test_bidirectional_geneve_and_net1_receiver_evidence_passes` | `decode_geneve_pcap`, `decode_icmp_pcap`, `assert_geneve_probe_evidence`: matching bidirectional three-sequence packets at both workers and receivers pass. | KEEP |
| 1165 `test_linux_cooked_v1_and_v2_geneve_captures_are_decoded` | Decoder supports Linux cooked v1 and v2, verifies packet count and VNI; :1157 uses Ethernet. | KEEP |
| 1179 `test_arbitrary_udp_6081_is_not_geneve_evidence` | Fake UDP on port 6081 is not sufficient protocol evidence; distinct from valid wrong VNI. | KEEP |
| 1185 `test_wrong_vni_is_rejected` | All packets with incorrect VNI rejected; :1194 adds conflicting traffic alongside valid probes. | KEEP |
| 1194 `test_conflicting_vni_evidence_is_rejected_even_with_valid_packets` | Invalid matching VNI cannot be hidden among valid packets; distinct from all-wrong :1185. | KEEP |
| 1203 `test_wrong_vtep_is_rejected` | Incorrect outer source VTEP rejects otherwise matching probes; not equivalent to inner IP :1214. | KEEP |
| 1214 `test_wrong_inner_endpoint_is_rejected` | Wrong inner destination rejects a matching packet; outer VTEPs alone are insufficient. | KEEP |
| 1225 `test_missing_direction_or_receiver_capture_is_rejected` | Missing one probe direction or entire receiver capture rejects; :1235 has present but insufficient receiver packets. | KEEP |
| 1235 `test_short_receiver_capture_is_rejected` | Present but too-short receiver packet list fails exact triplet evidence. | KEEP |
| 1239 `test_marker_at_pattern_offset_is_required` | Confirms 16-byte iputils timestamp offset and rejects altered payload marker; generic ICMP ID is insufficient. | KEEP |
| 1249 `test_duplicate_packet_is_rejected` | Duplicate receiver and underlay packet independently rejected; do not merge observation locations. | KEEP |
| 1257 `test_wrong_identifier_and_sequence_are_rejected` | Wrong ICMP identifier and unexpected sequence separately reject otherwise valid receiver frames. | KEEP |
| 1264 `test_unrelated_geneve_traffic_does_not_replace_probe` | Unrelated identifier cannot replace probe evidence, unlike merely wrong VNI/VTEP. | KEEP |
| 1269 `test_truncated_pcap_is_rejected_as_inconclusive` | Truncated packet header raises rather than reporting absent traffic or PASS; no valid-PCAP claim. | KEEP |

### OwnershipReceiptTests

| Line / method | Tested implementation and observed positive / negative partition; overlap | Disposition |
|---|---|---|
| 1294 `test_image_cleanup_removes_only_the_run_owned_tag` | `cleanup_image_reference`: remove exact owned tag, record preserved shared tag. Actual Docker and post-removal check belong to runner, not this mock. | KEEP |
| 1304 `test_image_cleanup_is_idempotent_when_owned_tag_is_absent` | Valid receipt plus absent image returns already-absent without remove; :1311 rejects absent receipt even if cleanup otherwise possible. | KEEP |
| 1311 `test_image_cleanup_refuses_stale_or_missing_receipts` | Missing or different owner receipt blocks callback; distinct from changed image identity :1322. | KEEP |
| 1322 `test_image_cleanup_refuses_changed_identity_without_removing_any_tag` | Image ID change prevents any removal; does not independently cover all label/tag mutations. | KEEP |
| 1330 `test_foreign_witness_is_unavailable_without_preexisting_inventory` | `foreign_resource_report` reports unavailable and empty list rather than claiming preserved; :1335 has a witness. | KEEP |
| 1335 `test_foreign_witness_only_reports_preexisting_resources` | Nonempty inventory yields CAPTURED then PRESERVED only when comparison complete; :1330 is empty partition. | KEEP |
| 1344 `test_foreign_resource_comparison_requires_exact_preexisting_identity` | `assert_foreign_resources_preserved` accepts exact identity and rejects changed or missing scope; status serialization alone :1335 is not comparison. | KEEP |

## Overlap and actionable candidates

| Original declarations and overlap | Retained assertion / change and rationale | Dependencies, verification and risk |
|---|---|---|
| :421 and :427, added route during lifecycle and after DEL | **Immediate MERGE, one declaration retired:** extend :421 with two subtests calling `assert_primary_preserved` and `assert_primary_restored`, retaining identical before/after route addition and no-exception assertions. The second function is currently only a direct delegation to the first, so these assertions use the same execution path; preserve the wrapper call because `verify_primary` selects it for after-DEL output. No negative partition exists in either. | No production/runner change needed. Run `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e -p 'test_isolated_secondary_cni.py' -v` and a targeted selector using `PYTHONPATH=tools/e2e python3 -B -m unittest test_isolated_secondary_cni.PrimaryOwnershipTests` after an authorized change. Risk: later divergence of wrappers; both direct calls remain, but these tests do not themselves prove live DEL or `verify_primary` dispatch. |
| :715 and :727, same receipted nonempty directory | **Not an immediate merge:** :727's PID-reuse name overclaims. Preserve :715's preflight rejection and **rewrite :727** to exercise same-PID changed start time in `secondary-ovn-worker.sh` cleanup with exact recorded identity and no stop; test must demonstrate the cleanup branch was reached. Also retain the nonempty stale-receipt partition currently present in :727 via :715. | No runner change necessarily required; same offline test-file command and focused `PYTHONPATH=tools/e2e python3 -B -m unittest test_isolated_secondary_cni.SecondaryRuntimeSafetyTests` after authorization. Risk: fake `/proc` timing must be staged so startup really records the original ticks; no live process-safety qualification. |
| :652 and :663, conflicting worker process | Both reject before start, but :663 additionally checks exact namespace, cgroup, executable and start diagnostics; :652 independently checks unchanged directories. Shared setup can be factored, no deletion justified without preserving both. | No change now. |
| :191 and Operator `test_operator_secondary_cni.py:1490` | Same inherited manifest generator, but base expects two containers, propagation and owned mounts; Operator subclass asserts the different one-container result. | Keep both; after an approved composition refactor, replace inheritance-layout assertions only when generated deployment's observable namespace/ownership and descendant hook behavior remain covered. |
| :18 and Operator `test_operator_secondary_cni.py:327` | Base diagnostics vs inventory-specific journal/core collector; distinct dynamic overrides and failure evidence. | Keep both; do not merge. |
| :299–324 and Operator `test_operator_secondary_cni.py:1196` | Descendant uses a **mocked** binding helper in its inventory flow; base tests include polling and ambiguity. | Keep base validator tests; the descendant flow asserts different integration. |
| :1157–1269 and inventory `test_operator_secondary_cni.py:2107` | Inventory mocks shared Geneve decoder while exercising its own capture path. Synthetic decode and capture attribution partitions in this file are not made redundant by that mock. | Keep both; revisit only after packet decoder extraction with all exact negative cases and independent observation points. |

**Conditional simplification only:** parameterizing shared setup for :652/:663,
the primary mutation cases or packet rejection cases may reduce duplication of
fixtures, but is not a net test reduction until each distinct input and
observable outcome survives. A future composition refactor affects at least
the two manifest tests :152/:191, private mount :232, binding tests :299–324,
`verify_primary` :477 and run failure tests :46/:69 (**10 original
declarations**); this is an identified lower bound, not an upper bound or a
claim that they become obsolete. None is conditionally removable without
the replacement passing and subclass hook ordering verified. Other tests may
also require relocation or rewriting.

## Required retained contracts and migration

1. Keep primary Kindnet Pod/config/link/address/route snapshots before,
   during and after; retain additions vs missing/mutated negatives separately.
   The route-wrapper merge must retain calls to both public helper names.
2. Keep isolated central/worker namespace and socket paths, exact worker,
   chassis, logical port and Geneve VNI/VTEP identities. Avoid preserving
   command ordering that is not safety-relevant, but preserve fail-before-
   mutation, evidence-before-down and exact owner shutdown order.
3. Keep actual ADD, CHECK, pre-delete hooks, DEL receipt correlation, scoped
   cleanup and independent foreign switch/host observations in live paths.
   Add explicit hook-order tests if refactoring; fake startup and generated
   manifest tests alone are not end-to-end proofs.
4. Preserve source/OVN image provenance and independent observations from
   REVIEW-006; run-owned image deletion must not become broad Docker cleanup.
   Keep independent underlay and receiver captures, positive and negative
   packet controls, and propagate capture/evidence failures.
5. After separately approved implementation, execute the focused offline
   commands above, test descendant hook/negative partitions separately, and
   perform only separately authorized isolated live qualification. Unknown
   external unittest method selectors may break after merge/rename; document
   compatibility before changing a declaration.

## Quantitative projection and blockers

| Measure | Result |
|---|---|
| Original / classified methods | 88 / 88 |
| Dispositions | 85 KEEP, 1 MERGE, 2 REWRITE; all other requested categories 0 |
| Immediate removals / merges | 0 direct removals; 1 merge retires :427 after transferring its wrapper assertion into :421 |
| Confirmed proposed retained original declarations | 87: 85 KEEP plus 2 rewritten originals; execution remains 88 until a separately approved implementation |
| Conditional removals or merges | 0 established beyond the immediate merge; fixture sharing may change implementation without reducing declarations |
| Projected net reduction | 1 method if the specified merge succeeds, with 87 retained; no test-file or live scenario reduction |
| Fixture-refactor affected | At least 10 identified above; complete impact is unknown |
| BLOCKED dispositions / open decisions | 0 method dispositions blocked. Approval of Phase B and external unittest-selector compatibility remain required before actual change; live qualification is not established. |

The PID-reuse rewrite is an identified coverage gap, not evidence that
current runtime is exploitable or that the missing negative test passed.
