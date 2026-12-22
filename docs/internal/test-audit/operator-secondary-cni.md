# EVPN-REVIEW-006B.2: Operator secondary CNI tests

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Bounded source audit.** All 104 original test methods are classified below.
Phase A remains open; Phase B is not authorized. No live or root run is implied.

## Fixture and product boundary

The separately owned two-worker secondary OVN, Multus, Kindnet preservation,
socket and namespace boundaries, CNI lifecycle and Geneve witness belong to
the shared `IsolatedSecondaryCNI` fixture. `OperatorSecondaryCNI` adds
Operator deployment, worker ownership and optional authenticated continuity;
`OperatorInventoryType2` adds inventory authorization, independent VTEPs,
external FRR, Type-2 evidence and selectable gap cases. `LifecycleGaps`
overrides the pre-delete hook for missed DEL and API outage. See the completed
[base audit](isolated-secondary-cni.md) and
[architecture audit](e2e-execution-architecture.md). Provisioning, command
rendering and evidence serialization are harness obligations, not themselves
live product behavior. Synthetic packets and mocked orchestration are offline
tests, not network qualification.

## Confirmed misleading or incomplete assertions

* `OperatorRunnerTests.test_ovs_collection_rejects_missing_endpoint_flow`
  (`tools/e2e/test_operator_secondary_cni.py:1075`) supplies `"no endpoint
  flow"` for the entire flow dump and accepts any `IsolationError`. The
  implementation first rejects absence of **REMOTE_MAC**
  (`tools/e2e/operator_secondary_cni.py:2134-2135`); it never reaches the
  local endpoint-flow counting logic. Counterfactual: removing any check for
  the endpoint's MAC does not make this test fail. Further, the current
  implementation counts local endpoint flows rather than rejecting their
  absence at that point. Rewrite the test to distinguish those facts and
  establish the intended contract before proposing a production change.
* `InventoryGapTests.test_gap_selector_refuses_other_scenarios_and_offline_modes`
  (`test_operator_secondary_cni.py:2003`) tests `SystemExit` only. In the
  default-scenario case, removing the gap-option scenario guard still reaches
  the later missing-disposable-host guard (`operator_secondary_cni.py:4051-4052`),
  yielding the same exception. The offline-mode case reaches its different
  guard at `:4028-4031`. Rewrite with explicit diagnostic assertions and a
  confirmed-host or otherwise valid fixture that isolates the scenario guard,
  while ensuring the live runner and lock remain mocked.
* `InventoryGapTests.test_negative_publications_preserve_original_and_name_each_axis`
  (`test_operator_secondary_cni.py:2053`) checks names, hashes, unchanged
  original and inequality, but not that each named candidate changes its
  own intended worker, VTEP or revision field. The policy-generation label
  currently changes the inventory and publication revision to zero. Swapping the worker
  and VTEP mutation branches in `inventory_negative_publications`
  (`operator_secondary_cni.py:3781-3795`) can still satisfy the test.
  Rewrite to inspect each parsed candidate and unchanged unrelated fields.
* `OperatorRunnerTests.test_inventory_vxlan_identity_requires_interface_vni_and_underlay`
  (`test_operator_secondary_cni.py:218`) has a positive complete identity
  and a negative VNI only. Wrong interface, local VTEP, UDP port, bridge and
  down link are not independently exercised, although the implementation
  checks them (`operator_secondary_cni.py:413-438`). Rewrite with one
  isolated negative partition per advertised identity axis.
* `OperatorRunnerTests.test_inventory_result_requires_live_forwarding_for_pass`
  (`test_operator_secondary_cni.py:1728`) directly assigns
  `forwarding_status = "PASS"`. It checks result rendering, not whether live
  forwarding actually occurred or whether the status is properly earned
  (`operator_secondary_cni.py:1723-1740`). Rename or rewrite to state the
  mocked boundary; preserve independent capture validation and the separate
  forwarding pipeline. A manually assigned status is not a live witness.
* `InventoryGapTests.test_baseline_manifest_does_not_require_opt_in_gap_artifacts`
  (`test_operator_secondary_cni.py:2011`) verifies artifact-set membership,
  not execution of the final manifest writer with optional cases absent.
  Do not treat it alone as proof that baseline generation succeeds. A focused
  writer-level test with the baseline's actual required inputs would close
  that gap.
* `OperatorRunnerTests.test_inventory_workload_capture_verification_uses_endpoints_with_icmp_identifiers`
  (`test_operator_secondary_cni.py:1854`) injects an exception into the
  mocked stop method before capture verification runs. It verifies arguments
  passed to that method, not capture verification itself. Renaming it to
  reflect that boundary preserves its useful identifier propagation check.
* `OperatorRunnerTests.test_inventory_scenario_orders_real_discovery_provision_and_activation`
  (`test_operator_secondary_cni.py:987`) mocks every stage, including
  discovery and provisioning. It proves orchestration call/data ordering,
  not real discovery or activation. Preserve the meaningful dependency
  ordering while correcting its name and avoiding a brittle total order.
* `OperatorRunnerTests.test_worker_cni_executable_staging_repairs_copy_ownership_before_activation`
  (`test_operator_secondary_cni.py:66`) mocks `lab.command` and `worker`.
  It checks the helper invocation and requested verification script but
  cannot demonstrate that the helper actually repairs ownership. Removing
  ownership repair inside the shell helper would not change this unit test.
  Keep the shell helper's separate privilege-gated coverage distinct.
* `OperatorRunnerTests.test_inventory_frr_workload_tools_are_provisioned_only_in_verified_run_owned_container`
  (`test_operator_secondary_cni.py:1898`) checks that `verify_owned` and the
  Docker command are each called but does not assert their relative order;
  the script itself is not executed. Moving the Docker call before
  `verify_owned` could still satisfy its positive-path assertions. :1947
  covers refusal for a different invalid-profile path, not this ordering.
  Rewrite to assert verified-container identity and ordering before mutation,
  while retaining the failure partition and necessary tool capability checks.

These are source-derived counterfactuals, not executed mutation tests. The
previous base-fixture PID-reuse finding is separate and remains unresolved.

## Overlap and boundaries established so far

| Operator assertion | Base assertion | Decision |
|---|---|---|
| `test_existing_worker_generator_emits_only_external_ovn` :1491 | `test_isolated_secondary_cni.py:191` | Operator's one-container manifest is distinct from base two-container, mount and readiness checks. |
| `test_inventory_endpoint_creation_uses_cni_receipts_on_each_worker` :1163 | base `PortBindingTests` :299-324 | Operator test mocks `wait_for_binding`; it cannot replace actual binding, wrong-worker, down and ambiguity checks. |
| `test_inventory_failure_capture_selects_resources_and_both_journals` :327 | base workload failure collector :18 | Inventory override selects Operator resources and journals rather than calling the base collector. |
| `InventoryGapTests.test_cross_worker_exact_packets_report_geneve_not_vxlan` :2111 | base synthetic Geneve decoder cases :1157-1269 | Gap test mocks packet decoders and adds cross-worker correlation; decoder correctness remains independently required. |

H052 observes shared-OVN Geneve, not the separate external FRR VXLAN.
H053 distinguishes agent restart, same-process speaker pause, speaker restart
and BGP session loss; its endpoint replacement is created after recovery,
not during the outage. H054 adds actual API outage and Type-2 evidence
to the CNI outage boundary. M010 checks exact deletion, survivor and foreign
state. Milestone labels do not establish obsolescence. The base pre-delete
hook runs before real DEL, and full base/subclass hook ordering is not yet
adequately unit-tested.

## Per-method classification

All rows are in `tools/e2e/test_operator_secondary_cni.py`, at the indicated
line; the headings identify the exact class. All execute offline as ordinary
unprivileged `unittest` methods. Unless specifically stated otherwise,
commands, subprocesses, Kubernetes, Docker, packet decoders and live network
observations in the row are mocked or synthetic; file tests use temporary
files. A positive or negative partition is present only when explicitly
described. A reference such as `:152` is another method in this file. The
maintained consumers are abbreviated as follows:

* **B**: shared base fixture and inherited Operator/lifecycle callers.
* **O**: Operator secondary CNI, including its lifecycle subclass where the
  relevant hook is inherited.
* **I**: Operator inventory Type-2 baseline and its selected gap cases.
* **G**: opt-in inventory gap cases. **T**: inventory-trust helper.

The implementation column identifies the actual helper reached; observable
assertions and input partitions are summarized in the same cell. Different
rows using the same helper overlap in setup, not necessarily in behavior.
No row claims live product acceptance.

### OperatorRunnerTests

| Line / exact method | Actual path, input partitions and observed assertion; consumer / overlap | Disposition |
|---|---|---|
| 47 `test_local_identity_injection_waits_for_a_new_durable_security_denial` | `inventory_trust_cases.has_new_security_denial`: only fenced, security=true, incremented denial accepted; unchanged, pending, unfenced/security-false rejected. T/G; authorization diagnostic, not injection itself. | KEEP |
| 66 `test_worker_cni_executable_staging_repairs_copy_ownership_before_activation` | Base `stage_worker_executable`: pinned temporary source leads to stage helper, target, uid/mode/digest verification, no direct Docker; exact argument layout is asserted. B; paired negative :315; shell is mocked. Preserve destination, pinned digest and root ownership but relax incidental argument layout. | REWRITE |
| 92 `test_inventory_capture_names_match_published_inventory_prefix` | `start_inventory_capture`: mocked inspect PIDs produce worker/FRR capture names, output prefix and serialized capture state. I; complements startup failure :1741; command/evidence adapter. | KEEP |
| 127 `test_inventory_forwarding_records_fdb_before_refusing_wrong_vtep` | `seed_forwarding_state`: conflicting external FDB causes named error and persists offending row before refusal; no successful dataplane assertion. I; contrasts classifier :163 and cleanup :240. | KEEP |
| 152 `test_inventory_fdb_accepts_externally_learned_entry_and_bridge_rows` | `classify_external_vxlan_fdb`: route-learned device entry accepted, two bridge-master rows retained. I; same classifier as :163/:172/:211. | KEEP |
| 163 `test_inventory_fdb_rejects_multiple_device_local_entries` | Same classifier: two local entries including conflicting VTEP rejected. I; positive :152, malformed :211. | KEEP |
| 172 `test_inventory_fdb_reports_missing_device_local_entry` | Same classifier: bridge-only row gives MISSING and preserves bridge row. I; same fixture and classifier as :152; transfer this exact negative assertion into :152 before removing declaration. | MERGE |
| 180 `test_external_workload_bridge_fdb_accepts_observed_bridge_row` | `classify_external_workload_bridge_fdb`: exact interface/bridge/MAC produces OBSERVED_EXISTING with original row. I; same classifier as :187/:197/:207. | KEEP |
| 187 `test_external_workload_bridge_fdb_rejects_wrong_interface_or_bridge` | Same classifier: wrong interface and wrong bridge each rejected. I; positive :180. | KEEP |
| 197 `test_external_workload_bridge_fdb_rejects_duplicate_or_malformed_rows` | Same classifier: duplicate exact rows and flags of wrong type rejected. I; unique negative partitions distinct from :187. | KEEP |
| 207 `test_external_workload_bridge_fdb_reports_missing_exact_entry` | Same classifier: empty input returns MISSING and null entry. I; transfer exact assertion into :180 before deleting declaration. | MERGE |
| 211 `test_inventory_fdb_rejects_malformed_route_learned_state` | `classify_external_vxlan_fdb`: external-learned/permanent combination without expected self flag rejected as ambiguous. I; distinct malformed partition from :163. | KEEP |
| 218 `test_inventory_vxlan_identity_requires_interface_vni_and_underlay` | `validate_external_vxlan_identity`: valid link and wrong VNI only; no independent interface/underlay negative. I; see finding above. | REWRITE |
| 226 `test_inventory_fdb_cleanup_preserves_route_learned_and_bridge_entries` | `cleanup_inventory_forwarding_fdb`: not-owned external device row gives PRESERVED_EXISTING and no Docker calls. I; owned deletion :240 is different. | KEEP |
| 240 `test_inventory_fdb_cleanup_deletes_only_fixture_owned_device_row` | Same cleanup: exact owned device row removed, command includes MAC/device/destination/self; remaining bridge row observed. I; differs from :277 bridge deletion. | KEEP |
| 262 `test_inventory_bridge_fdb_cleanup_preserves_observed_existing_entry` | Same cleanup: unowned workload bridge entry preserved without Docker call. I; distinct from device FDB :226. | KEEP |
| 277 `test_inventory_bridge_fdb_cleanup_removes_only_exact_fixture_entry` | Same cleanup: owned bridge entry removed using exact MAC/device/master and empty after state. I; changed identity :298. | KEEP |
| 298 `test_inventory_bridge_fdb_cleanup_refuses_changed_entry_identity` | Same cleanup: changed flags cause identity error; only read command issued. I; protects foreign state, complements :277. | KEEP |
| 315 `test_worker_cni_executable_staging_rejects_unexpected_destination` | Base `stage_worker_executable`: foreign destination rejected before worker or Docker calls. B; positive :66. | KEEP |
| 327 `test_inventory_failure_capture_selects_resources_and_both_journals` | Inventory override `capture_workload_failure`: mocked core, ConfigMap, DaemonSet/pods and two journals; one journal missing produces parseError; both logs present. I; not base collector replacement. | KEEP |
| 363 `test_inventory_comparison_handles_uncommitted_null_state` | `inventory_evidence_comparisons`: null worker journal State classified uncommitted. I; revision/digest mismatch :371. | KEEP |
| 371 `test_inventory_comparison_exposes_revision_and_digest_mismatches` | Same comparison: expected revision vs changed published revision and recomputed digest mismatch; worker expected/observed digest equal. I; diagnostic not acceptance. | KEEP |
| 383 `test_inventory_redacts_secrets_and_multiline_private_keys` | `redact_inventory_evidence`: structured env, nested password, PEM and bearer removed; normal text and nonsecret value retained. I; evidence-safety boundary. | KEEP |
| 395 `test_inventory_configuration_renders_each_real_identity_without_peer_crosslink` | `inventory_configuration`: two node/chassis/VTEP identities, per-worker config, external-only peer, pinned config hash, disabled core and separate VXLAN ports rendered. I; duplicate/malformed inputs :436; provisioning is not live. | KEEP |
| 427 `test_export_recovery_namespace_uses_fstat_device_and_inode_identity` | `export_recovery_namespace_identity`: matching inode converts netns string to device/inode form; mismatch raises. I; namespace identity differs from socket :2031. | KEEP |
| 436 `test_inventory_configuration_refuses_untrusted_shapes_and_duplicate_identities` | `inventory_configuration`: duplicate worker name/UID/chassis/VTEP/service UID and invalid speaker hash rejected. I; positive :395. | KEEP |
| 452 `test_inventory_addresses_are_not_rewritten_after_template_expansion` | Same renderer: nondefault worker and peer addresses survive into export/import/speaker configs. I; :395 uses defaults and does not prove arbitrary address preservation. | KEEP |
| 464 `test_inventory_check_is_offline_and_live_mode_refuses_to_launch` | `main`: offline input returns CONFIGURATION_ONLY without lock/run; confirmed inventory with no binary pins exits before lock. I; :525 tests authorized dispatch. | KEEP |
| 481 `test_inventory_collector_checks_each_host_fence_and_agent` | `verify_inventory_operator`: fixture resources, two journal reads, records runtimeHealth UNCONFIRMED. I; mocks live API/host and does not establish health. | KEEP |
| 510 `test_inventory_collector_rejects_changed_discovered_chassis_before_evidence` | Same verifier: discovered chassis mismatch raises before worker reads. I; distinct identity guard from :481. | KEEP |
| 525 `test_inventory_entry_point_runs_explicit_authorized_scenario` | `main`: temporary binary and valid pins with explicit confirmation call inventory runner under lock. I; :464 covers offline/missing-pin branch. | KEEP |
| 539 `test_inventory_peerpidfd_probe_runs_in_each_ready_agent_container` | `verify_agent_peerpidfd`: two ready agents get probe command and per-worker evidence names. I; missing operation :563. | KEEP |
| 563 `test_inventory_peerpidfd_probe_rejects_missing_kernel_operation` | Same probe: pidfd_open instead of SO_PEERPIDFD rejected. I; valid :539, no actual syscall. | KEEP |
| 578 `test_inventory_forwarding_parsers_require_tunnel_counters_and_zero_loss` | Port parser exact port, ping parser success/loss/setup failure; failure classifications BLOCKED vs FAIL checked. I; link counters :629 and deltas :718 cover other formats. | KEEP |
| 629 `test_linux_link_counter_parser_requires_exact_link_and_complete_stats` | `parse_linux_link_counters`: exact interface complete rx/tx accepted; wrong link and missing tx bytes rejected. I; not OVS port format :578. | KEEP |
| 644 `test_inventory_capture_statistics_require_kernel_zero_drop_and_all_counters` | Capture stats parser/validator: complete zero-drop accepted, dropped, missing counter and incomplete packet count rejected. I; complements packet identity, not equivalent to it. | KEEP |
| 665 `test_inventory_workload_identity_parser_and_counter_delta_require_exact_identity` | Workload snapshot and delta: matching netns/MAC/IP/net1 produces positive rx/tx; changed namespace and no advance rejected. I; distinct from integration delta :700. | KEEP |
| 700 `test_worker_linux_integration_counter_deltas_allow_zero` | `worker_linux_counter_delta`: identical before/after bridge/VXLAN counters yield zero; corroborative counters need not advance. I; contrasts required workload/OVS advance :665/:718. | KEEP |
| 718 `test_expected_ovs_counters_must_advance` | `inventory_ovs_counter_delta`: positive tunnel/flow delta accepted; unchanged rejected. I; no packet decoder exercised. | KEEP |
| 728 `test_inventory_workload_packet_correlation_requires_request_reply_identity_pairs` | `verify_inventory_workload_packets`: both directions and three sequences accepted; extra unrelated ICMP identifier rejected. I; VXLAN capture correlation :886 is independent. | KEEP |
| 754 `test_inventory_evidence_manifest_enforces_allowlisted_regular_files` | `evidence_file_manifest`: allowed files listed; traversal, private-key name and symlink rejected. I; :2022 hashes optional allowlisted file. | KEEP |
| 778 `test_inventory_ovs_evidence_uses_worker_aliases_for_complete_final_manifest` | `collect_ovs_dataplane` and manifest: two real worker names mapped to a/b before/after artifacts, complete set accepted, missing file/foreign node rejected. I; mocks OVS and writes evidence; :754 covers path security. | KEEP |
| 824 `test_inventory_manifest_has_separate_final_checksum` | `write_inventory_manifest_checksum`: digest matches manifest bytes; pre-existing checksum rejected. I; distinct from file allowlisting :754. | KEEP |
| 836 `test_inventory_source_provenance_requires_receipt_archive_and_matching_hash` | `verify_inventory_source_provenance`: commit and worktree receipts accepted; altered archive, mismatched/missing environment, missing diff and missing receipt rejected. I; independent from image provenance. | KEEP |
| 886 `test_inventory_capture_verification_correlates_both_icmp_directions` | `verify_inventory_forwarding_captures`: mocked VXLAN decoder supplies four correlated captures for two workers; changed identifier rejected. I; :941 isolates worker/FRR mismatch. | KEEP |
| 941 `test_inventory_capture_verification_rejects_worker_frr_identity_mismatch` | Same verifier: one worker capture has wrong ID while FRR remains intact; named incomplete worker capture error. I; independent observer partition not replaced by :886. | KEEP |
| 987 `test_inventory_scenario_orders_real_discovery_provision_and_activation` | Inventory `test_endpoints`: all stages mocked; exact total call list covers install, discovery, disabled core, provisioning, acceptance, import, endpoint/export/RIB/OVS and forwarding. I; :1125 covers early failures. Keep safety partial orders and data identities rather than unrelated total ordering; not real discovery. | REWRITE |
| 1031 `test_local_rib_rejects_mismatched_paths` | `verify_local_rib`: exact local path accepted; wrong label, MAC, IP, RD, next hop or receipt UUID rejected. I; :1087 checks distinct export/journal/FRR evidence. | KEEP |
| 1055 `test_speaker_rib_uses_attested_pid_and_receipt` | `verify_speaker_rib`: matching pre/post mocked speaker state invokes type2rib with PID and delegates returned paths/receipt; evidence recorded. I; real RIB matcher covered :1031. | KEEP |
| 1075 `test_ovs_collection_rejects_missing_endpoint_flow` | `collect_ovs_dataplane`: currently fails on missing remote MAC, not the named local endpoint-flow condition; broad exception. I; see counterfactual above. | REWRITE |
| 1087 `test_local_export_requires_exact_owned_route_and_frr_peer` | `verify_local_export_evidence`: matching status/journal/FRR receipt yields UUID; wrong FRR peer/IP/RT, journal receipt or node identity rejected. I; speaker-local RIB :1031 is independent. | KEEP |
| 1125 `test_inventory_scenario_stops_after_every_failed_stage` | Inventory `test_endpoints`: eight mocked setup stages each throw in turn; all later stages not called. I; :1141 tests later first-worker import specifically. | KEEP |
| 1141 `test_inventory_stops_if_first_worker_import_fails` | Same orchestration: first import error propagated, second import and endpoint creation not reached. I; later failure partition beyond :1125. | KEEP |
| 1163 `test_inventory_endpoint_creation_uses_cni_receipts_on_each_worker` | `create_inventory_endpoints`: mocked K8s and binding, each worker gets exact active CNI LSP receipt, creationIdentity and tenant NAD/pod. I; base actual binding validator is separate. | KEEP |
| 1211 `test_inventory_activation_uses_operator_reservations_then_gated_cr` | `activate_inventory_core`: reservations create precedes RBAC and enabled owned inventory core. I; gate order protects activation, not interchangeable with :987 mocks. | KEEP |
| 1224 `test_inventory_worker_provision_renders_discovered_identity_and_observed_speaker` | `prepare_inventory_workers`: pinned temporary executables; mocked host commands establish secure bootstrap before config copy, owner/mode, node/chassis/speaker identity and rendered file. I; negative bootstrap :1306. | KEEP |
| 1306 `test_inventory_worker_bootstrap_failure_stops_config_copy` | Same provisioner: secure runtime bootstrap throws before Docker copy. I; :1224 supplies positive path. | KEEP |
| 1331 `test_inventory_external_peer_uses_owned_lab_and_no_agent` | `provision_external_frr`: ready owned lab verified, VXLAN/FRR neighbor commands emitted, no Node-Agent, scope says not established. I; unowned :1355. | KEEP |
| 1355 `test_inventory_external_peer_refuses_unowned_lab` | Same provisioner: mismatched FRR identity errors before Docker. I; positive :1331. | KEEP |
| 1364 `test_external_import_evidence_rejects_unconfirmed_or_foreign_state` | `verify_external_import_evidence`: matching status/export/journal/FDB/neighbor accepted; foreign speaker, nonauthoritative snapshot, missing FDB or neighbor rejected. I; independent export :1087. | KEEP |
| 1401 `test_requires_explicit_disposable_host_confirmation` | `main([])`: SystemExit before exclusive lock. O; inventory-specific pins :464. | KEEP |
| 1408 `test_external_worker_has_no_agent_and_uses_local_paths` | `configure_runtime_daemonset`: removes agent container, sets worker OVS/OVN host paths, checks both workers and agent socket. O; manifest generation :1491 differs. | KEEP |
| 1423 `test_install_uses_real_operator_manifest_and_cr_not_agent_daemonset` | `install_operator`: rendered CRD/RBAC manifest and external-OVN core/owned selector; mocked apply, no direct daemonset request. O; disabled baseline mode :1442. | KEEP |
| 1442 `test_operator_can_be_installed_without_ungated_core` | Same installer with `create_baseline_core=False`: CRD awaited, no core applied. I/O; complements :1423. | KEEP |
| 1452 `test_discovers_two_worker_node_uids_and_sb_chassis` | `discover_inventory_workers`: two mocked ready owned nodes plus chassis and SB UUIDs; node UID/chassis returned and recorded. I; negative :1471. | KEEP |
| 1471 `test_discovery_rejects_duplicate_or_missing_chassis` | Same discovery: missing SB chassis and duplicate UUID rejected before record. I; :1452 positive. | KEEP |
| 1491 `test_existing_worker_generator_emits_only_external_ovn` | Operator `deploy_runtime_daemonset`: rendered secondary runtime has only OVN and maps both runtime pods. O; base two-container manifest is distinct. | KEEP |
| 1510 `test_live_objects_are_passed_to_ownership_verifier_and_persisted` | `verify_operator`: mocked API objects passed to real `verify_external_ovn`, pods persisted, continuity=false. O; :1527 foreign ownership failure. | KEEP |
| 1527 `test_foreign_pod_evidence_never_passes` | Same verifier: foreign pod owner UID times out with Pod ownership diagnostic and no record. O; :1510 positive. | KEEP |
| 1541 `test_changed_external_resources_prevent_baseline` | Operator `test_endpoints`: changed external inventory raises before base test. O; separate from independent foreign-state witness. | KEEP |
| 1551 `test_endpoint_deletion_stops_when_survivor_is_missing` | `delete_pods`: mocked deletion of pod-a is followed by empty survivor port/interface observations; raises before deletion of pod-b or success record. O; does not execute actual DEL. | KEEP |
| 1565 `test_baseline_and_continuity_results_are_separate` | Operator `test_endpoints`: mocked base success, no authenticated continuity produces BLOCKED continuity and overall acceptance. O; :1582 failure partition. | KEEP |
| 1582 `test_baseline_failure_does_not_report_continuity_or_pass` | Same orchestration: base CNI exception propagates, no continuity-stage record. O; :1565 positive base call. | KEEP |
| 1598 `test_journal_requires_exact_domain_receipt_and_integrity` | `journal`: valid checksum/domain/receipt accepted; foreign node, pending operation, admission mismatch and tampered checksum rejected. O/I; receipt integrity not equivalent to route evidence. | KEEP |
| 1635 `test_restart_rejects_replacing_both_agents` | `endpoints_before_delete`: authenticated path sees both agent UIDs change and raises only-worker-A error. O; hook's full pre-delete/DEL order remains untested. | KEEP |
| 1653 `test_rejects_remote_docker_before_initializing_lab` | `initialize`: remote Docker endpoint rejected before base initialization. O/I; :1401 checks CLI consent, different guard. | KEEP |
| 1663 `test_bad_ctr_pin_fails_before_rbac_or_worker_mutations` | `provision_continuity`: mismatched local ctr digest rejected before apply/worker calls. O; good provisioning :1679. | KEEP |
| 1679 `test_provisioning_binds_distinct_nodes_and_limited_observer_rbac` | Same provisioner: two distinct node domains and secure copy, namespace-specific get-only RBAC and scoped nodes; mocks host. O; :1224 has separate inventory speaker provisioning. | KEEP |
| 1728 `test_inventory_result_requires_live_forwarding_for_pass` | Inventory `result_status`/`result_details`: partial default then PASS after directly assigning forwarding_status. I; result rendering only, not live forwarding. | RENAME |
| 1741 `test_inventory_capture_start_failure_records_stderr_command_and_exit_status` | `start_inventory_workload_captures`: mocked tcpdump process exits 2, emits named failure with command/stderr/status, owned kubeconfig and bounded capture command. I; :1798 ready path. | KEEP |
| 1798 `test_inventory_workload_capture_timeout_prefix_is_portable_for_all_targets` | Same capture starter: two pod and one FRR ready mocks use timeout, limits, target interfaces and scoped ICMP filters. I; exact filters distinguish observations; no process actually run. | KEEP |
| 1854 `test_inventory_workload_capture_verification_uses_endpoints_with_icmp_identifiers` | `verify_inventory_forwarding`: mock pipeline intentionally stops at capture stop; asserts copied endpoint identities and per-worker IDs, original endpoints unmodified. I; does not execute verifier, :886 does. Rename for argument propagation. | RENAME |
| 1898 `test_inventory_frr_workload_tools_are_provisioned_only_in_verified_run_owned_container` | `ensure_inventory_frr_workload_tools`: mocks owned-lab verification and command, without asserting their order; tool versions/package/identifier option recorded; asserts many shell substrings. I; retain ownership, capability, bounded operation and evidence, avoid incidental shell layout. | REWRITE |
| 1947 `test_inventory_frr_workload_tools_refuse_unowned_lab_before_install` | Same tool provisioner: foreign profile fails before Docker. I; positive :1898. | KEEP |

### InventoryGapTests

| Line / exact method | Actual path, input partitions and observed assertion; consumer / overlap | Disposition |
|---|---|---|
| 1960 `test_candidate_rejection_requires_current_generation_condition` | `inventory_trust_cases.candidate_rejected`: current degraded condition/status accepted; stale condition or stale status rejected. T/G; not live reconciliation. | KEEP |
| 1973 `test_recovery_capture_payload_requires_exact_marker_and_reply` | `inventory_trust_cases.assert_probe_payloads`: complete identified marker pairs accepted; changed payload and missing packet rejected. T/G; distinct packet identity from :2111. | KEEP |
| 1987 `test_inventory_evidence_root_keeps_owned_paths_together` | Inventory constructor: configured root contains evidence directory, kubeconfig and image receipt. I; path arrangement not provenance validation :836. | KEEP |
| 1995 `test_gap_selector_is_explicit_and_bounded` | `parse_inventory_gap_cases`: case normalized, empty/duplicate/unknown rejected, default empty. G; main scenario guard :2003. | KEEP |
| 2003 `test_gap_selector_refuses_other_scenarios_and_offline_modes` | `main`: two SystemExit cases, but first also passes via later missing confirmation if its scenario guard is removed. G; see finding. | REWRITE |
| 2011 `test_baseline_manifest_does_not_require_opt_in_gap_artifacts` | Artifact constants: baseline excludes gap/cross-worker names; allowlist union includes per-case probe IDs. I/G; does not call manifest writer; strengthen actual baseline manifest generation. | REWRITE |
| 2022 `test_optional_ovn_receipt_is_allowed_and_hashed` | `evidence_file_manifest`: optional OVN receipt accepted with exact size/hash. I; :754 tests rejection and other names. | KEEP |
| 2031 `test_operator_secondary_socket_requires_owned_receipt_and_exact_inode` | `secondary_ovs_socket_check`: owned receipt and numeric device/inode produce script comparing mounted socket identity; foreign owner and malformed identity rejected. O/I; base socket tests use another identity boundary. | KEEP |
| 2047 `test_creation_identity_is_enabled_only_for_authenticated_cni` | `cni_creation_identity`: false legacy, true authenticated. O/I; :1163 checks inventory creation config. | KEEP |
| 2053 `test_negative_publications_preserve_original_and_name_each_axis` | `inventory_negative_publications`: original unchanged, three names and hashes/differences; actual axis mutation not asserted. G; see finding. | REWRITE |
| 2064 `test_geneve_counters_require_identity_and_both_directions` | `inventory_geneve_counter_deltas`: positive rx/tx advance; zero rx, backwards tx and changed ofport rejected. G/H052; distinct from VXLAN OVS :718. | KEEP |
| 2111 `test_cross_worker_exact_packets_report_geneve_not_vxlan` | `verify_inventory_cross_worker_captures`: mocked decoders and synthetic exact bidirectional packets produce Geneve protocol/VNI and separate expected VXLAN. G/H052; base decoder remains independent. | KEEP |
| 2119 `test_cross_worker_rejects_missing_reverse_wrong_id_and_duplicates` | Same verifier: truncated reverse probes, duplicate packet and wrong identifiers rejected; no specific diagnostic asserted. G/H052; negative endpoint capture partition. | KEEP |
| 2125 `test_cross_worker_rejects_wrong_vni_outer_identity_and_missing_capture` | Same verifier: wrong Geneve VNI, outer IP, sequence or missing second underlay capture rejected. G/H052; :2119 endpoint-capture negatives. | KEEP |
| 2133 `test_gap_probe_propagates_identifier_and_uses_owned_kubectl_wrapper` | `inventory_probe`: valid registered ID reaches owned pod wrapper, positive mocked ping and OVS counter delta, evidence named by ID. G; failure :2153. | KEEP |
| 2153 `test_gap_probe_failure_is_not_reported_pass` | Same probe: packet loss raises and records FAIL, not PASS; fails before after-counter collection. G; :2133 positive. | KEEP |
| 2176 `test_survivor_assertion_checks_route_kernel_export_and_cni_receipts` | `assert_inventory_survivor`: identical survivor accepted; changed FDB, neighbor, FRR route, export UUID or CNI LSP receipt rejected. G/H053/M010; foreign all-row guard :2197 differs. | KEEP |
| 2197 `test_negative_no_mutation_checks_new_foreign_rows_not_just_existing_endpoint` | `assert_inventory_no_mutation`: unchanged accepted; new FDB, neighbor, route or foreign Type-2 path rejected. G/H054; independent from survivor-only :2176. | KEEP |
| 2212 `test_recovery_reverses_roles_and_restores_each_speaker_and_bgp_session` | `run_inventory_recovery_gaps`: mocked snapshots, both roles, registered probe IDs, speaker/BGP calls and endpoint-outage invocation, status PASS. G/H053; no actual process/network recovery. | KEEP |
| 2263 `test_recovery_failure_records_failed_case_and_starts_stopped_speaker` | Same recovery: injected route-withdrawal failure after stop triggers start in finally, FAIL and failure snapshot. G/H053; distinct cleanup path from :2212. | KEEP |

## Cleanup decisions and verification

Two **test-only merges**, not removals of contracts, are justified after
transferring assertions:

1. Move :172's bridge-only `MISSING` status and retained `bridgeMasterRows`
   assertion into :152, then remove `test_inventory_fdb_reports_missing_device_local_entry`.
   The retained test directly invokes the same classifier and must include
   both route-learned and missing-device cases; :163/:211 continue to cover
   conflicting and malformed rows. No production/runner change is needed.
2. Move :207's exact empty-input `{"status": "MISSING", "entry": None}`
   assertion into :180, then remove
   `test_external_workload_bridge_fdb_reports_missing_exact_entry`. The
   retained test invokes the same classifier for observed and empty cases;
   :187/:197 retain wrong-identity, duplicate and malformed negatives. No
   production/runner change is needed.

The replacements are equivalent **only after transfer**; the current tests do
not yet contain the missing assertions. These helpers feed inventory
forwarding seeding and scoped cleanup; deleting their missing-state checks
would be unsafe. Remaining risk is an external unittest selector naming a
removed method. Verify after an approved change:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e -p 'test_operator_secondary_cni.py'
```

In the current unmodified tree, the same command validates the original
methods, not the proposed replacement. Focused rewrite checks should include
the rewritten methods, a valid positive control, the intended diagnostic,
and a counterfactual in which the targeted guard is disabled *in a mock or
isolated test fixture*, not by editing production during this audit.

During this audit, seven focused unprivileged methods were run: :152, :172,
:180, :207, :1075, :2003 and :2053; all passed. A separate mocked call
reproduced :1075's actual `imported endpoint is absent from OVS flows`
diagnostic. These checks do not qualify live networking or establish that a
future merged or rewritten test is correct.

Eight REWRITE declarations are :66, :218, :987, :1075, :1898, :2003,
:2011 and :2053. Their rewrites are one-for-one and must preserve existing
partitions. Two RENAME declarations, :1728 and :1854, clarify respectively
result rendering and argument propagation; neither replaces a forwarding
witness. No immediate pure removal is established.
The inventory manifest and OVS-local-flow findings require a product/harness
contract decision before claiming behavior that the current implementation
does not provide.

## Conditional simplification and retained contracts

The exact full orchestration order at :987 and implementation-level shell
assertions at :66/:1898 are candidates for behavior-focused assertions now;
composition could later extract common worker setup, manifest construction,
capture and evidence adapters. Any resulting retirement is **conditional on
an approved design, migrated assertions and verified callers**; no specific
additional declaration is proved redundant and no numeric reduction is
claimed. Preserve ordered disabled-core/authorization/activation, source and
image provenance, authenticated CNI, exact worker/chassis/socket/netns and
VTEP ownership, primary Kindnet, ADD/CHECK/pre-delete/DEL, independent
Geneve and external VXLAN packet witnesses, Type-2 import/export/withdrawal,
foreign resources and routes, durable journal/receipt identity, speaker and
agent recovery, API outage and missed DEL, failure evidence and scoped cleanup.
No passing mocked orchestration test substitutes for a live test.

Product decisions remain open for historical R4/H1 migration, controlled
cross-chassis mobility and the public LinuxVXLANBackend. Preserve the
distinct H052/H053/H054/M010 scenarios and external selectors until their
specific contracts and compatibility have approved replacements. Also
resolve whether a missing local endpoint flow is required to fail and add
complete virtual-hook-order coverage; neither can be assumed from :1075.

## Projection

104 original / 104 classified: 92 KEEP, 2 MERGE, 8 REWRITE, 2 RENAME.
Immediate pure removals 0; two merges retire two declarations after transfer.
Projected retained declarations 102, net reduction 2; all 104 remain today.
Conditional additional removals/merges 0 quantified, with no claimed net
reduction from possible infrastructure refactoring. Three explicitly
implementation-specific rewrite candidates (:66/:987/:1898) are affected
by the proposed adapter refactoring; other impacts are not yet quantified.
Ten misleading/incomplete assertions are described above. No classification
is BLOCKED, although the product decisions and coverage gaps above remain
open. Counts are separate from the previous base-fixture merge.
