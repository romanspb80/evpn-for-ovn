# EVPN-REVIEW-006: Python harness architecture audit

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**In progress: bounded image-provenance and Containerlab batches complete;
the wider audit is not complete.** This is a source audit, not permission to
change infrastructure.
The [campaign consolidation](e2e-contract-consolidation.md) remains the source
for R3/R4/H1 contract migration. No product or research scope decision has been
assumed. Existing live outcomes are not requalified by the offline suite.

## Completed batch: source and OVN image identity

These are active safety infrastructure, not retained because their unit tests
pass. The documented VM workflow builds an OVN image and supplies its receipt
(`docs/testing/vm-e2e-lab.md:126-130,177-180`). `build_ovn_image.build`
requires a committed source archive, a new tag, a pinned version, and a
post-build tag/ID match (`tools/e2e/build_ovn_image.py:24-80`).
`build_provenance.prepare` checks source, receipt, toolchain and local image
before writing exclusive private records; `derived` records context hashes and
checks base layers (`tools/e2e/build_provenance.py:67-162`). Records are
**unsigned local evidence**, not a signed attestation. `ovn_image` binds tag to
archive config digest before loading and independently inspects every Kind
node (`tools/e2e/ovn_image.py:31-155`).

| Component | Reachability and dependencies | Disposition |
|---|---|---|
| `build_ovn_image.py` | Documented CLI in VM guide; imports `build_provenance` and `ovn_image`; consumes `deploy/kind/Dockerfile.ovn-ovs` and committed archive. Unit callers are not the only callers. | KEEP; source-built OVN provisioning. |
| `build_provenance.py` | Python imports in `build_ovn_image.py`, `geneve_baseline.py:14,154`, `isolated_secondary_cni.py:21,596`; CLI from `tools/lib/ovn-image-selection.sh:30-48`, sourced by Operator, CNI and framework runners. | KEEP; exact source, receipt and derived-image lineage. |
| `ovn_image.py` | Imported by builder, provenance, `containerlab.py:17`, `geneve_baseline.py:15`, and `isolated_secondary_cni.py:23`; CLI from `ovn-image-selection.sh:23-27,52-59`; Operator inventory validates receipt at `operator_secondary_cni.py:2946`. | KEEP; image selection, transfer and independent node identity. |
| `ovn-image-selection.sh` | Sourced by `run-operator-e2e.sh`, `run-operator-type2-e2e.sh`, `run-cni-mvp-2.4b-multus.sh` and both framework runners. It independently implements selection and invokes the Python identity/provenance checks. | KEEP; duplicate selection logic is a conditional simplification opportunity, not a removable fixture. |

Unknown external imports, scripts and environment consumers are compatibility
risks. These static callers do not prove successful live execution. Build and
load tests below use mocks or a fake Docker executable, not an actual live
image build, registry or Kind load.

### Per-method dispositions

Each row anchors the original complete method and preserves its positive and
negative input partitions. All dispositions apply to the existing declarations;
no method is removed merely because another test has a similar name.

| File and method (`tools/e2e/`) | Contract / important partition and overlap | Disposition |
|---|---|---|
| `test_build_provenance.py:23` `test_git_source_requires_clean_checkout` | Git commit and archive digest; dirty tree rejected. Archive path at `:34` is different. | KEEP |
| `test_build_provenance.py:34` `test_archive_source_checks_contents_paths_and_executable_bits` | Valid archive plus changed executable bit, extra file and changed contents rejected. | KEEP |
| `test_build_provenance.py:65` `test_prepare_validates_receipt_before_docker_and_writes_private_record` | Private exclusive records, pinned toolchain and receipt checksum; tamper prevents Docker call. | KEEP |
| `test_build_provenance.py:103` `test_derived_rejects_wrong_lineage_and_records_exact_inputs` | Context hash and base-layer ancestry, foreign lineage rejected. | KEEP |
| `test_build_provenance.py:128` `test_source_runners_no_longer_require_historical_bases` | Five shell callers reject old base identifiers and require all three provenance handoffs; source-shape guard, not build proof. | KEEP |
| `test_ovn_image.py:31` `test_archive_rejects_retargeted_tag_and_bad_config` | Valid saved archive, wrong digest and wrong tag. | KEEP |
| `test_ovn_image.py:44` `test_kind_load_verifies_each_node_and_stops_before_load_on_retarget` | Two node IDs, expected load ordering; mismatch stops before Kind load. | KEEP |
| `test_ovn_image.py:66` `test_kind_load_rejects_wrong_node_identity` | Successful inspection returning a wrong ID; differs from inspection failure. | KEEP |
| `test_ovn_image.py:79` `test_kind_load_waits_only_for_missing_cri_image_and_keeps_retry_evidence` | Missing image eventually available or exhausted; wrong ID and transport fail immediately; retry evidence. | KEEP |
| `test_ovn_image.py:111` `test_kind_load_propagates_node_inspection_failure` | Failing inspection propagates error; distinct from wrong successful identity. | KEEP |
| `test_ovn_image.py:126` `test_cli_writes_evidence_and_refuses_existing_file` | Exact evidence and exclusive no-overwrite before load on retry. | KEEP |
| `test_ovn_image.py:142` `test_shell_runners_use_verified_ovn_transfer` | Five shell handoffs use checked transfer, not unverified OVN docker-image loading. | KEEP |
| `test_ovn_image.py:152` `test_only_supported_ovn_version_is_available` | Supported set and old version rejection; not an authorization to change policy. | KEEP |
| `test_ovn_image.py:157` `test_legacy_and_explicit_selection` | Default legacy pair and explicit pair; legacy name alone is not proof of an obsolete interface. | KEEP |
| `test_ovn_image.py:162` `test_rejects_missing_or_malformed_selection` | Missing, empty, malformed ID and injected/malformed reference inputs. | KEEP |
| `test_ovn_image.py:173` `test_receipt_must_match_source` | Exact source and pinned receipt fields, each absent/invalid plus nested OVN commit change. | KEEP |
| `test_ovn_image.py:192` `test_shell_and_python_agree` | Shell/Python selection parity over default, valid, partial and malformed pairs. | KEEP |
| `test_ovn_image.py:212` `test_build_records_committed_archive_and_image_identity` | Git repository and fake executable integration; exact output, cached vs clean build flags. Distinct from mocked failure paths in builder tests. | KEEP |
| `test_build_ovn_image.py:75` `test_builds_exact_archive_without_git` | Verified uploaded archive handed to builder with exclusive private receipt. | KEEP |
| `test_build_ovn_image.py:78` `test_builds_exact_committed_git_archive` | Git archive path, exact build input and receipt. | KEEP |
| `test_build_ovn_image.py:81` `test_changed_archive_never_reaches_docker_build` | Changed uploaded archive fails before Docker build. | KEEP |
| `test_build_ovn_image.py:84` `test_retag_does_not_attest_a_different_image` | Post-build retag mismatch prevents issuance of receipt. | KEEP |
| `test_build_ovn_image.py:87` `test_failed_build_does_not_issue_a_receipt` | Build subprocess failure propagates and leaves no receipt. | KEEP |

### Incremental simplification candidate

`select_ovn_image` in `tools/lib/ovn-image-selection.sh:3-22` duplicates
`ovn_image.selection` default, pair validation and regex rules. A narrowly
scoped adapter to the Python selector could eliminate the second policy
implementation, but only after preserving shell failure/exit behavior, exact
exported values and the parity test's default, explicit and invalid
partitions. Avoid adding a generic framework or replacing the independent
archive digest and CRI observations with an assertion against builder state.
Shell startup/subprocess effects and external source consumers are migration
risks. **Conditional architecture simplification, not a confirmed removal or
net test-count reduction.**

## Completed batch: Containerlab ownership boundary

`containerlab.py` is active shared provisioning infrastructure, not a
test-only helper. `geneve_baseline.py:183,491,546` and
`isolated_secondary_cni.py:673,1858,1893` invoke it directly; the
Operator-inventory, recovery, R3/R4/H1 and lifecycle paths import its lock or
errors. The Type-2 fixture invokes its CLI (`evpn-type2-fixture.py:2121,2441`),
and standalone multichassis registers auxiliary containers
(`tools/lib/standalone-multichassis-test.sh:65-67`). Shell
`containerlab-e2e.sh:4-27` is sourced by the Operator, CNI and framework
runners listed in the previous table. `cni-evpn-frr-interop-test.sh:187`
uses the status action. Documentation: `TESTING_GUIDE.md:12-15,205` and
`deploy/containerlab/README.md`. Unknown external callers remain a risk.

The fixture includes pinned Kind and FRR images and profile-dependent Kind,
FRR and Remote2 nodes (`containerlab.py:19-23,187-312`), topology and optional
Kind-config digests, outside-source evidence, and exact resource receipts.
It does not itself constitute proof of packet forwarding or of a clean live
run. `exclusive` protects an inherited lock while `lease` survives an
interrupted/retained run (`:37-63,341-353`): these are complementary, not
duplicates. `up` persists partial inventory in `finally` and `down` checks
exact IDs, labels, membership and underlays before destroying, then observes
the remaining resources before releasing the lease (`:355-463,493-534`).
Refactoring must preserve this order, independent post-destruction reads, and
failure propagation. Status/collect themselves require owned-state checks.

| `tools/lib/test_containerlab_e2e.py` method | Assertion and distinct partition | Disposition |
|---|---|---|
| `:54` `test_native_kind_and_linux_peer_share_one_topology` | Pinned Kind/FRR topology, nonprivileged peer, certificates and read-only mounts; persisted state loads. | KEEP |
| `:70` `test_changed_topology_is_not_authorized` | Edited reserved topology blocks lifecycle. | KEEP |
| `:76` `test_reserved_preflight_does_not_delete_anything` | A refused reserved preflight never invokes inspection or deletion. | KEEP |
| `:82` `test_exact_receipts_allow_teardown_and_missing_resources_are_idempotent` | Exact owned identities verify, vanished objects are idempotent. | KEEP |
| `:91` `test_changed_id_label_subnet_or_membership_blocks_teardown` | Eight container/network identity, label, subnet and membership mutations fail closed without destroy. | KEEP |
| `:121` `test_preexisting_target_is_never_claimed` | Existing foreign container prevents start and leaves phase reserved. | KEEP |
| `:128` `test_partial_deploy_removes_only_the_exact_owned_empty_management_network` | Only unchanged recorded empty network is deleted; replacement and foreign membership prevent deletion. | KEEP |
| `:162` `test_deploy_failure_keeps_partial_receipts_for_scoped_cleanup` | Failed deploy preserves partial receipts and error log, without broad reconfigure/destroy. | KEEP |
| `:188` `test_retained_lab_lease_blocks_other_suites` | Retained lease rejects another directory until explicitly released. | KEEP |
| `:196` `test_docker_inspection_error_is_not_resource_absence` | Permission error is propagated, not treated as missing. | KEEP |
| `:201` `test_source_tree_evidence_is_rejected_before_creation` | Generated lab evidence cannot be reserved inside the checkout. | KEEP |
| `:205` `test_successful_deploy_with_missing_or_stopped_nodes_is_not_ready` | Successful deploy exit is insufficient when nodes are missing or stopped; phase stays deploying. | KEEP |
| `:226` `test_auxiliary_requires_matching_labels_and_exact_identity` | Unregistered foreign membership rejected; registered exact auxiliary accepted; replacement and label change rejected. | KEEP |
| `:250` `test_exclusive_lock_is_inherited_but_blocks_independent_operations` | Nested inherited lock works; competing process fails; environment restored. | KEEP |

These are offline tests using mocked container commands and temporary state;
the cleanup PASS line in the verbose log is printed by a mocked partial-deploy
case, not an actual Docker cleanup or live qualification. Retain the distinct
negative cases even if fixture setup is later shared. No obsolete Containerlab
component, safe merge, or immediately removable provisioning path is
established by this batch.

## Individual offline skip evidence

On the same HEAD `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`, with no
tracked or untracked changes in the four requested source directories, uid
1000, Python 3.12.3, OpenSSL available and no observed EVPN/I-number opt-in
environment variables, the exact requested unprivileged discovery command
completed: 240 tests, 210 passed and 30 skipped. The complete per-test output,
including exact skip reasons, is
[`python-lib-unittest-verbose.txt`](python-lib-unittest-verbose.txt).
This is a new run, not retroactive proof of individual outcomes in the earlier
quiet baseline. The 30 consist of 27 root-owned worker artifact cases, two
privileged capture cases and one retained-PCAP replay case. No root/live
qualification is implied; the enabled OpenSSL-dependent tests ran offline.

## Bounded projection and remaining work

For the completed 37-method batches: immediately justified removals or merges
are **zero** files, methods, runners, helpers, fixtures, provisioning paths
and selectors. Conditional retirement counts are also **zero established**.
The selector consolidation above is an architecture-only candidate with
unknown count and no established inheritance-depth change. Do not extrapolate
these counts to the rest of the suite.

Still unclassified: every method in `test_operator_secondary_cni.py` (104),
`test_isolated_secondary_cni.py` (88), `test_vm_e2e_lab.py` (33),
`test_cni_worker_staging.py` (38), `test_cni_capture_lifecycle.py` (18),
plus remaining scoped test families and fixtures. Every still-unclassified
individual method in the four requested directories is identified by its
`REVIEW` row and exact file/function in
[`../test-suite-inventory.csv`](../test-suite-inventory.csv); this includes
other non-priority files, not only the five named above. There are 594 such
`REVIEW` method rows in 27 files; filter `language=Python`, those directory
prefixes and `proposed_disposition=REVIEW` to obtain the exact remaining
file/class/method list. The 38 previously classified campaign methods are not
reopened by this count. Still required:
complete the remaining containerlab and campaign inheritance/caller maps,
state/lifecycle/cleanup and dynamic-dispatch tracing, independent H1 barrier
preservation, per-method assertion comparisons, complete fixture and selector
reachability, and justified whole-scope A/B/C counts and maximum depth.
Existing R3/R4/H1 migration dispositions in EVPN-REVIEW-005 are not repeated
or implicitly approved. Phase A and EVPN-REVIEW-006 remain incomplete.
