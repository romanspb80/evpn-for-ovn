# EVPN-REVIEW-006B.3: VM, ownership and foreign-state witnesses

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Complete bounded Phase A source audit; no further Phase B is authorized.**
The prior [execution architecture](e2e-execution-architecture.md),
[path inventory](e2e-execution-paths.csv), [harness audit](python-harness.md),
[campaign migration](e2e-contract-consolidation.md), [isolated](isolated-secondary-cni.md)
and [Operator](operator-secondary-cni.md) audits remain historical. The
[bounded repair](phase-b-006b-fix-001.md), including its selector mappings and
190 current declarations, is unchanged. No live/root test, VM, build, Docker
cleanup or repeated baseline was run. Source reachability is not live
qualification.

## Exact scope and accounting

The 006A batch table and original inventory identify exactly 48 previously
`REVIEW` Python methods: 33 in `tools/e2e/test_vm_e2e_lab.py`, five in
`tools/e2e/test_foreign_witness.py`, and ten in
`tools/e2e/test_operator_ownership.py`. Their complete class-qualified
inventory and current source lines are below. File-level artifact rows and
Go tests are not included. Before this audit, all 48 corresponding inventory
rows were REVIEW. Other earlier classifications, including FIX-001
historical rows, are unchanged.

| Disposition | Methods |
|---|---:|
| KEEP | 40 |
| REWRITE | 6 |
| RENAME | 2 |
| MERGE / REMOVE / RECLASSIFY / EXPERIMENTAL / MAINTENANCE / BLOCKED | 0 |
| Total | 48 |

These are proposed one-for-one test changes, not implementation approval.
Immediately justified removals and merges: **zero**; projected retained
declarations: **48**, net reduction **zero**. No runner or helper is
immediately or quantitatively confirmed removable; the conditional extraction
options below are not a net test-count forecast. Blocked decisions concern
future infrastructure migration, not unclassified methods.

## VM execution boundary and consumers

`tools/vm-e2e-lab.py` is an experimental **host-environment and transport
orchestrator**, not a second implementation of Operator/Multus scenarios.
The maintained public workflow is documented by `TESTING_GUIDE.md:16,127`,
`docs/testing/vm-e2e-lab.md:243-345,428-434`, and
`deploy/containerlab/vagrant-secondary/README.md`. `create` verifies a
dedicated Vagrant home and pinned box cache, rejects shared/default/historical
pool/network, checks libvirt pool/network and foreign domains, creates a
unique directory/name, then records template digests, UUID and disks
(`vm-e2e-lab.py:521-598`). The administrator must choose and authorize an
unused host/pool/subnet; the wrapper cannot prove that the subnet is safe
against all surrounding infrastructure. `checked_domain` independently reads
Vagrant ID, libvirt domain/pool/network UUIDs, configuration, other attached
domains and disk XML before subsequent actions (`:135-171,601-603`).

`source`, `image`, `ctr` and `gobgpd` transfer inputs and validate identities
on their relevant sides (`:610-683`); local source/image receipts are unsigned,
not independent attestations. `run` supports `baseline`, `continuity`, `both`
and `operator-inventory-type2-two-worker` (`:510-516,684-730`). It passes the
receipt UUID, pins and provenance to `tools/e2e/vm_lab_guest.sh`; that script
checks DMI UUID and KVM/QEMU, rejects shared Docker/context/Kind state and
host-shared mounts, verifies pins, and invokes
`tools/run-operator-secondary-cni-e2e.sh --confirm-disposable-host`. The
scenario itself owns the nested Containerlab lab. VM `collect` retrieves a
private archive and checks archive structure (`:731-741`); `stop`/`destroy`
control the separately owned VM, not the inner lab. A guest marker and outer
exit must agree before the host records PASS (`:248-296`). The guide also
documents manual Framework/Type-2 procedures; these are **not** VM `run`
selectors. Inventory H052/H053/H054/M010 opt-ins are not exposed by this VM
selector; do not infer they run here.

## VM versus Containerlab responsibilities

| Responsibility | VM layer | Containerlab / scenario layer | Consolidation boundary |
|---|---|---|---|
| Isolation and authorization | Separate guest kernel, DMI and libvirt UUID, exclusive pool/network and manual host authorization; guest checks no shared mounts. | Disposable-host confirmation, local Docker and owned network/container checks. | Complementary; containers share the guest kernel. Neither replaces host/guest verification. |
| Dependencies | `vagrant-secondary/provision.sh` installs guest packages and checksum-pinned Kind/kubectl/Go/Containerlab; inventory kernel pin/probe separately. | `containerlab.py` checks/uses local tools and pinned topology images; scenario builds/deploys OVN/CNI. | Version metadata and prerequisite checks may be shared only with per-boundary observations; guest OS and kernel installation stay distinct. |
| Source/image and binaries | Clean committed archive, transfer hash, host/guest image identity, ctr/gobgpd pins. | `build_provenance`, `ovn_image`, per-node CRI and staging validate derived artifacts. | Share pure validation policy where equivalent; never replace host, guest and node observations by one receipt. |
| Dispatch and command | Four VM aliases call the existing secondary-CNI entry after guest preflight. | Actual Operator scenarios and Containerlab profiles/locks are selected downstream. | Centralize mapping with parity and CLI adapters only; retain guest UUID and nonpromotion. |
| Evidence and failures | Private host token/log/receipt, streamed guest archive and structural check. | Per-scenario evidence, checksums, result and lab cleanup. | Shared serialization/transport adapter is conditional; retain guest/host independent evidence and failure on retrieval. Archive completeness is not semantic validity of every contained result. |
| Ownership and teardown | Vagrant/libvirt receipt, UUIDs, disks and template checks; scoped VM actions. | Persistent lab lease, owned container/network/image and internal teardown. | Separate resource identity and partial-failure recovery; destroying a VM does not prove correct nested cleanup. |

## Witness and ownership matrix

| Object / observer | Identity and actual coverage | Independence / limitation |
|---|---|---|
| `foreign_witness.ForeignSwitch` | Independently created empty OVN logical switch: UUID, name, exact owner external_ids and empty ports; before/after stage reads and transactionally guarded owner cleanup with exact UUID absence (`foreign_witness.py:25-78`). | Same OVN NB database, independently owned object, not an arbitrary preexisting foreign switch or evidence of live forwarding. Unit tests fake NB and do not execute the OVSDB transaction. |
| `require_uuid_absent` | Full syntactically valid, unique UUID list and exact target absence (`:8-22`); used also by `cni_lifecycle_gaps.py:214-218` for acknowledged LSP/other UUIDs. | Independent listing boundary in callers; mocked unit data is not an actual live database observation. |
| Operator ownership verifier | `operator_ownership.py:145-327` compares CR UID/generation, lease, actual workload metadata and receipts, placement, pod identity; inventory adds ConfigMap, node UIDs and checksummed per-worker journal domains/fences (`:41-143`). `tools/run-operator-type2-e2e.sh:453-475,834` and `operator_secondary_cni.py:1239,1282` consume it. | Kubernetes API object reads and worker journals are distinct inputs, but not independent packet/route proof. Tests pass synthetic objects; no actual Kubernetes API or journal filesystem is queried. |
| Provider after deletion | `verify_cleanup` compares independent provider UID, generation and spec, empty owned-object list, released lease; the caller must gather complete snapshots. | It does not itself delete anything, inspect foreign routes or establish completeness of the supplied API listing. |
| Foreign containers/network | `containerlab-regression.py:14-18,24-139` snapshots Docker IDs, labels, membership and attachments, compares across deliberately failed bootstrap, then checks exact receipt before witness cleanup. | Separate direct research CLI; no tracked maintained caller found in 006A, but absence of callers is not proof of no external use. Not equivalent to OVN switch. |
| Foreign BGP/FDB/neighbors and primary CNI | Campaign F2/F4/H1 independently observe FRR/GoBGP, kernel FDB/neighbor, OVN/OVS and foreign Docker (`e2e-contract-consolidation.md:60-80`); isolated base compares primary snapshots and foreign inventories. | Exact tuples and distinct snapshots are not replaceable by counts, this empty switch, or Operator status. Strict-RT and foreign IPv4 witnesses require distinct configurations. |
| Foreign processes/filesystem | VM XML excludes host filesystem/hostdev and checks exact disks; base runtime shell uses process receipt `PID:start_ticks` (FIX-001). | VM tests here do not cover PID reuse, live process termination, arbitrary foreign files or full libvirt cleanup. Containerlab ownership tests have separate container-ID and partial-bootstrap boundaries. |

## Per-method semantic classifications

All rows are **offline unprivileged tests**: temporary files and subprocesses,
synthetic data or mocked collaborators, not live qualification. `+` is a
positive/control partition and `-` a negative partition; absence of a partition
means the method does not assert it. VM methods are consumed by the documented
VM CLI; foreign witness methods by isolated secondary CNI, lifecycle gaps and
inventory outage; Operator methods by the secondary inventory and Type-2
callers above. Identically named helpers across layers are not replacements
without migrating their exact partitions and independent observations.
References in the first column are exact declarations.

### VM: `tools/e2e/test_vm_e2e_lab.py`, `DomainSafetyTests`

| Line / method | Actual call, partitions and assertions; overlap and relevance | Disposition |
|---|---|---|
| 27 `test_vagrant_home_is_dedicated_and_persisted_without_silent_redirection` | `vagrant_home`: + default, supplied and recorded; - conflicting supplied/recorded value has `differs` diagnostic. Distinct from actual directory checks :37. VM ownership. | KEEP |
| 37 `test_vagrant_home_preflight_rejects_missing_symlink_unsafe_mode_and_write_failure` | `verify_vagrant_home`: + temporary directory; - missing, symlink, simulated wrong UID, world-writable and simulated write failure with diagnostics. Directory safety, not actual Vagrant launch. | KEEP |
| 58 `test_guest_exit_requires_one_receipt_and_matching_vagrant_status` | `guest_exit_status`: + 0/0 and 7/7; - disagreement both directions, missing, duplicate, out-of-range and wrong-token marker. Exact status/guestExit. Distinct from wrapper :74. | KEEP |
| 74 `test_guest_exit_wrapper_preserves_shell_status_and_private_evidence` | `run_guest_with_exit_evidence`: local shell via mocked guest call, 0 and 7, receipt statuses and mode 0600. No SSH/VM. Complements :58. | KEEP |
| 89 `test_guest_exit_timeout_and_outer_mismatch_never_become_success` | Same wrapper: mocked outer mismatch or timeout, nonzero return, disagreement/incomplete receipt and timeout flag. Not a real interruption or remote cleanup. | KEEP |
| 104 `test_tagged_ovn_image_requires_exact_tag_and_id` | `verify_tagged_image`: + tag/ID; - changed ID/tag and non-list tags raise. Does not inspect real Docker; independent from pinned RepoDigest :205. | KEEP |
| 117 `test_source_archive_matches_a_reproducible_clean_commit_archive` | Real temporary Git init/commit and two `source_archive_provenance` calls; + commit, command, format and digest equal. Does not transfer to guest. `test_build_provenance` validates a different build boundary. | KEEP |
| 151 `test_source_archive_rejects_dirty_checkout` | Real temp Git archive then edited tracked source; `source_archive_provenance` - `must be clean`. :117 supplies +; unrelated to mismatched archive :180. | KEEP |
| 180 `test_source_archive_rejects_hash_mismatch` | Clean temp Git repo and wrong archive bytes reach digest check, `does not match`. :117 supplies +; distinct from dirty guard. | KEEP |
| 205 `test_pinned_image_requires_exact_repo_digest_and_config_id` | `verify_pinned_image`: + exact provider RepoDigest and config ID. :215–240 retain distinct negative partitions. No registry access. | KEEP |
| 215 `test_pinned_image_rejects_tag_only_archive_load` | Same validator, valid ID but empty RepoDigests; - `RepoDigest`, + :205. It does not actually load an archive. | KEEP |
| 223 `test_pinned_image_rejects_config_id_mismatch` | Same validator, correct RepoDigest/wrong ID; - exact config ID diagnostic, + :205. | KEEP |
| 231 `test_pinned_image_rejects_malformed_inspect` | Same validator: invalid JSON, object, empty list, null entry raise `LabError`. + :205; no exact per-case diagnostic. Input parsing, not Docker. | KEEP |
| 236 `test_pinned_image_rejects_malformed_repo_digests` | Correct ID and null/string/non-string digests reach list-of-strings guard; + :205. | KEEP |
| 242 `test_kernel_reconnect_waits_for_the_pinned_release_not_just_ssh` | `wait_for_inventory_kernel`: mocked old-kernel output then pinned success; two calls, sleep and logged first response. Not a reboot or proof of marker provenance. | KEEP |
| 261 `test_peerpidfd_probe_result_ignores_vagrant_warnings_and_build_output` | `peerpidfd_probe_result`: + ignores warning/build lines, returns sole matching JSON. It does not invoke socket operation; `ensure_inventory_kernel` checks fields separately. | KEEP |
| 277 `test_peerpidfd_probe_result_rejects_missing_or_ambiguous_json` | Same parser: - no/duplicate matching JSON, exact diagnostic. + :261; does not validate all result fields. | KEEP |
| 286 `test_evidence_collection_reads_root_owned_guest_artifacts` | `evidence_collection_command`: only checks rendered sudo, path patterns and tar pipeline; does **not** read a guest artifact. Keep command assertions, rename for construction boundary. | RENAME |
| 294 `test_evidence_collection_fails_if_find_fails` | Executes generated shell locally without sudo with a fake `find` returning 1; pipeline fails. Does not call SSH or verify partial output unlink in `main`. + archive :305. | KEEP |
| 305 `test_evidence_archive_checks_members_and_end_marker` | `verify_evidence_archive`: + one matching tar member; - truncation and damaged 1024-byte end marker, diagnostics. No per-artifact result/digest semantic verification. | KEEP |
| 322 `test_evidence_archive_rejects_empty_collection` | Same verifier: - valid empty tar reaches `no matching run`; + :305. Different from damaged archive. | KEEP |
| 330 `test_operator_result_summary_preserves_skips_and_cleanup_failure` | `operator_result_summary`: FAIL fixture retains cleanupExit=1 and case statuses, drops private detail; unknown case fails. It does not assert overall status nor enforce consistent PASS/exit/case combinations. Renderer only; :58–89 test a different guest-exit boundary. | KEEP |
| 345 `test_base_box_cache_is_checked_against_the_verified_disk_fingerprint` | `verify_base_box`: + temporary matching cached disk with patched expected digest and returned archive pin. Does not verify publisher or download archive. | KEEP |
| 356 `test_base_box_cache_rejects_changed_disk` | Same validator: - changed cached disk SHA diagnostic; + :345. No actual Vagrant box install. | KEEP |
| 364 `test_inventory_kernel_prerequisite_pins_signed_hwe_packages_and_reboots` | `inventory_kernel_install_script`: checks rendered apt update, exact package versions, reboot command/kernel and absence of pidfd_open. Does not install, verify signatures or reboot; rename to script construction. | RENAME |
| 373 `test_vagrant_cannot_redirect_state_directory` | `environment`: removes three injected Vagrant override variables from resulting environment. Tests constructed environment, not Vagrant behavior. | KEEP |
| 384 `test_exact_owned_disk_and_network` | `properties`: + one valid named file disk under pool, expected network returns exact disk list. No virsh action; separate from completed receipt checks. | KEEP |
| 387 `test_foreign_disk_rejected` | `properties`: valid XML except foreign filename, `LabError`; :384 is +. No diagnostic or caller-side no-destroy check. Rewrite with exact diagnostic and mocked action boundary. | REWRITE |
| 391 `test_host_filesystem_rejected` | Same valid XML plus `<filesystem/>`; generic `LabError`, + :384. No diagnostic or no-action assertion. Rewrite at guard and action boundary. | REWRITE |
| 395 `test_foreign_network_rejected` | Same XML, expected network changed; generic `LabError`, + :384. No diagnostic or no-action assertion. Rewrite with the precise network mismatch. | REWRITE |
| 399 `test_missing_receipt_fails_closed` | Calls `checked_domain` with config **missing uuid/disks**, so its first guard rejects before reading nonexistent directory; generic error only. Does not exercise missing `lab.json` or CLI/no-destroy. Rewrite/rename to match actual receipt and add separate real `read_config` failure. | REWRITE |
| 403 `test_refuses_changed_vagrant_configuration` | `checked_domain` with completed receipt and changed template; exact `Vagrant configuration changed` before machine ID or virsh. No direct action mock; a template digest mismatch is the intended guard. | KEEP |
| 411 `test_refuses_changed_vagrant_machine_id` | `checked_domain` with existing ID `foreign` vs receipt `expected`; diagnostic `machine ID`; mocked `virsh` not called. Tests earlier guard, not libvirt UUID comparison. | KEEP |

### OVN witness: `tools/e2e/test_foreign_witness.py`, `ForeignWitnessTests`

| Line / method | Actual call, partitions and assertions; overlap and relevance | Disposition |
|---|---|---|
| 37 `test_exact_identity_across_lifecycle_and_atomic_owner_cleanup` | `create`, three `verify` calls, `cleanup` against fake NB; checks constructed wait-until, owner, empty ports, no ls-del, final record name. Fake sets deleted on `destroy` and does not model atomic execution; test does not assert exact transaction target UUID or all stage records. Preserve exact identity while adding these assertions; real atomicity needs separate isolated live qualification. | REWRITE |
| 51 `test_changed_identity_or_foreign_port_blocks_cleanup` | Valid created receipt then independently changes UUID/name/owner/ports; snapshot should reject and fake sees no destroy. Generic `ValueError` may also be raised by another snapshot failure; assert identity diagnostic and no success record with named subtests. | REWRITE |
| 64 `test_preexisting_name_and_missing_receipt_fail_closed` | Mocked find returns preexisting name, exact diagnostic and one query; missing in-memory receipt blocks cleanup. Does not test persisted stale receipt. Separate from :51 changed live row. | KEEP |
| 74 `test_transaction_failure_does_not_claim_cleanup_success` | Valid fake snapshot then injected `destroy` failure; exact error and no cleanup success record. Does not execute OVSDB transaction or prove rollback. | KEEP |
| 90 `test_exact_uuid_absence_needs_a_complete_valid_inventory` | `require_uuid_absent`: + other UUID; - missing headings, target present, invalid/duplicate/untyped UUID. Generic ValueError/TypeError; valid inventory only, no live database. Separate from transaction. | KEEP |

### Operator: `tools/e2e/test_operator_ownership.py`, `OperatorOwnershipTests`

| Line / method | Actual call, partitions and assertions; overlap and relevance | Disposition |
|---|---|---|
| 147 `test_valid_chain` | `verify` accepts synthetic managed core, lease, Deployment, DaemonSet and ready owned pod. Positive control for :150; no API call. | KEEP |
| 150 `test_rejects_stale_or_foreign_evidence` | `verify` on fresh valid fixture per - generation, lease, label, receipt UID, rollout, image, config path, host path, pod owner and placement; diagnostic regex per axis. Pure validator performs no mutation. | KEEP |
| 169 `test_cleanup_rejects_owned_resources_held_lease_or_provider_changes` | `verify_cleanup`: + empty list/released lease/identical provider; - resources remain, held lease, provider spec changed with distinct diagnostics. Does not perform deletion or establish completeness of list. | KEEP |
| 184 `test_external_ovn_ownership_chain` | `verify_external_ovn` accepts synthetic two-node external-OVN lease/DS/pods chain. Positive control for :265; no live recovery. | KEEP |
| 187 `test_inventory_external_ovn_evidence` | Same verifier with valid publication, per-node checksummed journal envelopes and absent ready key; + no exception. Hash is integrity, not a signature; :242 supplies negatives. | KEEP |
| 192 `test_inventory_condition_reports_exact_mismatch` | Two distinct - stale generation/mismatched status reach condition comparison; parses type, classification, expected status/revision, reason/message, published digest. + :187. | KEEP |
| 210 `test_new_publication_acceptance_does_not_authorize_security_recovery` | Synthetic v2 trust fences: - unauthorized normal path, + explicitly required fenced path, - security flag removed with recomputed checksum. Exact diagnostics; not a live security transition. | KEEP |
| 230 `test_inventory_evidence_cli` | Subprocess loads eight synthetic JSON files via actual `--external-inventory` CLI; + exit zero and `runtime and forwarding not established`. Does not test CLI failure. | KEEP |
| 242 `test_inventory_external_ovn_rejects_bad_evidence` | Fresh valid fixture per - core/condition generation, publication UID and apply journal, Node UID, checksum vs recomputed pending intent, journal domain, two digests and resource UID; diagnostic regex. + :187. Validator is read-only. | KEEP |
| 265 `test_external_ovn_rejects_incomplete_or_foreign_evidence` | Fresh valid fixture per - generation/mode/lease, DS owner/receipt/selector/continuity/socket/rollout, pod count/owner/placement and duplicate node UID/selector; diagnostic regex. + :184. No live ownership action. | KEEP |

## Misleading coverage and missing failure boundaries

1. The VM missing-receipt name overstates its path: `checked_domain` immediately
   rejects missing dictionary fields before reading `Path("/does-not-exist")`.
   Removing `read_config`'s missing-file check would not change the test. The
   three XML negative tests reach `properties` with otherwise valid XML but
   accept any `LabError` and never exercise `main`/`destroy`; a guard-level
   exception is not proof that a destructive caller was not invoked.
2. The witness lifecycle test sends a single intended `wait-until ... destroy`
   command to a fake that unconditionally deletes when it sees `destroy`;
   it does not simulate OVSDB atomicity and does not check the precise target
   argument. A wrong target with the same guard strings could still satisfy
   its assertions. Its changed-row test does reach snapshot with a valid
   receipt and verifies no `destroy`, but any `ValueError` can satisfy it.
3. Guest evidence and kernel test names imply effects but inspect only rendered
   command/script. The local fake-find test confirms pipe failure, not that
   actual root-owned guest files were retrieved or partial archives unlinked.
   The exit wrapper's timeout mock verifies no PASS, but not cleanup after an
   interrupted VM/guest. Neither test runs the DMI identity preflight.
4. `operator_result_summary` copies `status`, `testExit` and `cleanupExit`
   after type/range validation; it does not enforce consistency. The test only
   asserts cleanupExit/case output and redaction, not overall status. A
   hypothetical input with `status=PASS` and `cleanupExit=1` is accepted by
   this renderer; this is not evidence that the actual scenario promotes a
   failure. Test the real promotion boundary separately before making a
   product claim or changing runner behavior.
5. `create` writes a partial `lab.json` before `vagrant up`, records UUID/disks
   only after success, and `checked_domain` refuses incomplete receipts
   (`vm-e2e-lab.py:570-603`); this deliberately fails closed and may require
   manual inspection, not automatically safe cleanup. No scoped test drives
   partial creation, changed libvirt UUID/pool/network, another attached VM,
   failed collection unlink, guest DMI mismatch, or signal interruption
   through the action dispatch. Nor do these tests cover process PID reuse:
   FIX-001's worker-specific receipt test protects a different boundary.
6. Tests of synthetic Operator objects validate comparisons but cannot prove
   independently retrieved live observations, full foreign-resource absence,
   or forwarding. The existing real-source status output explicitly says so.

## Cleanup opportunities and conditional retirements

**Immediate, test-only proposals (not implemented):** six one-for-one rewrites
above, and two accurate names for rendered commands. Add focused, mocked
action-boundary regression coverage for wrong libvirt/domain/host identity,
partial initialization, failed collection and no false success; these are
new coverage, not assumed free from count impact. No existing test can be
removed on current evidence.

**Conditional infrastructure simplification:** (1) centralize OVN selection
policy in `ovn_image.selection`, retaining shell adapter and parity checks
described by 006A; keep distinct host inspect, guest inspect and Kind CRI
verification. (2) Extract a shared pure source-archive validator from
`source_archive_provenance` / `build_provenance` only after preserving clean
Git check, exact `git archive` bytes, unsafe tar rejection, guest extracted
tree/executable checks, and both trust boundaries. (3) Extract a common
private evidence envelope or transport utility only after preserving
exclusive output, stream failure unlink, archive checks, guest/outer exit
agreement, independent scenario artifacts and compatibility.
(4) A future generic execution adapter may replace the VM-specific scenario
mapping, **not** `checked_domain`, guest preflight, or the actual nested
scenario: retain all four selectors and exact arguments/status markers.
All have unknown external callers and no measured net runner/test reduction.

Tracked consumers are the documented CLI and dynamic guest invocation above;
VM-only helper functions are called by `tools/vm-e2e-lab.py` and its tests,
with image policy additionally shared through `ovn_image`; guest dependencies
include its template, pinned package versions, guest preflight, the secondary
runner and `ovn-image-selection.sh`. Foreign witness callers and Operator
imports/CLI callers are enumerated in the matrix. Existing `both` invokes both
scenarios even if the first fails and aggregates nonzero status; it is a
documented CLI selector, not proven superseded. The `summary` action parses a
restricted guest result path for manually run Operator Type-2 workflows and
is documented at `docs/testing/vm-e2e-lab.md:601`: it is not evidence of an
extra VM-run scenario. Older pinned box/kernel/image defaults are compatibility
and environment dependencies, not proven obsolete. No unused helper or
historic provisioning path is confirmed removable. Unknown external direct
CLI users, selectors, evidence paths and historical receipts require a
compatibility/deprecation decision before retirement.

## Retained contracts, verification and blockers

Keep explicit disposable-host authorization, administrator-selected dedicated
host resources, exact host/guest VM identity and privileged-operation
isolation; source/image/binary pins and independent node observations;
Containerlab lease and exact resource ownership; independently observed
foreign routes/FDB/neighbors, OVN switch, containers/networks, processes,
files and primary CNI where applicable; scoped cleanup and fail-closed partial
failure; distinct scenario and VM exits, evidence integrity and no promotion
of incomplete runs. No aggregate resource count substitutes for exact identity.

For any separately approved repair, run focused offline selectors first,
then the three scoped suites and `git diff --check`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e -p 'test_vm_e2e_lab.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e -p 'test_foreign_witness.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e -p 'test_operator_ownership.py' -v
git diff --check
```

Migration additionally requires separately authorized disposable-VM/guest and
Containerlab qualification, deliberate identity and partial-failure
injections, exact independent before/after observations and evidence hashes;
offline mocks alone do not suffice. Remaining decisions: owner approval for
VM CLI/selector compatibility, which acceptance workflow requires the
`summary` path, and whether a shared provisioner/transport is desired after
the above parity evidence. FIX-001 local OVS-flow acceptance and actual
policy-generation mutation remain separate unresolved product decisions.
Global Phase A remains open.
