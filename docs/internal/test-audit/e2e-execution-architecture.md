# EVPN-REVIEW-006A: execution architecture and runner rationalization

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Bounded architecture audit; Phase A remains incomplete.** No infrastructure
change is authorized. The machine-readable
[execution paths](e2e-execution-paths.csv) has one row per bounded scenario
or environment path, including selectors and proposed destination. A path is
source-reachable, not a demonstrated live PASS or final-commit reproducibility.
The [historical Go audit](historical-go-e2e.md),
[campaign migration matrix](e2e-contract-consolidation.md), and
[37 completed harness classifications](python-harness.md) remain authoritative;
their assertions are not re-audited here. The prior
[verbose offline results](python-lib-unittest-verbose.txt) are reused, not
re-run. No live or root command, image build or provisioning was performed.

## Reading the inventory

The CSV enumerates **31 execution paths**, not 31 independent laboratories.
The paths are organized as follows; source anchors also identify where to
find the production boundary, evidence and cleanup. All callers may have
unknown external consumers; do not remove or rename their CLIs, switches or
result files without a compatibility decision and a migration period.

| Paths (CSV IDs) | Entry, topology and production boundary | Evidence and cleanup / execution reachability |
|---|---|---|
| `operator-lifecycle`, `operator-type2` | `tools/run-operator-e2e.sh:1-68` installs Operator, Node-Agent and managed provider in Containerlab `cni`; `tools/run-operator-type2-e2e.sh:4-46,244-265,447-450,515-819` adds CNI, FRR and four Operator case profiles. The first is not simply a route-packet test. | Own result/case records, exact image identities and `e2e_lab_down`; `TESTING_GUIDE.md:140-164` documents Type-2; Operator lifecycle is documented at `docs/architecture/evpn-core-operator.md:176`. Static only; no current live acceptance inferred. |
| `standalone-export`, `standalone-cohost`, `standalone-multichassis` | Same Type-2 entry dispatches `standalone-export-smoke-test.sh:469-782` and `standalone-multichassis-test.sh:276-315`; progressively add cohost, second chassis and optional lifecycle. Source-built standalone Node-Agent, OVN/OVS, CNI and FRR; GoBGP is copied from the pinned provider image. Separate from Operator control. | Per-owner receipts, route/packet and survivor observations; exact auxiliary registration and scoped cleanup. Selector prerequisites enforced at wrapper `:81-94`; optional restart is not cross-chassis relocation. See prior matrix. |
| `secondary-isolated`, `secondary-operator`, `operator-inventory` | Two shell wrappers select `IsolatedSecondaryCNI`, `OperatorSecondaryCNI`, or `OperatorInventoryType2` (`operator_secondary_cni.py:1041,1620,3997-4061`). Separate Kindnet/Multus secondary OVN with two workers; latter adds Operator, distinct worker identities, speakers and FRR. | Private run records, identity, CNI/DB receipts, correlated packets and independent foreign switch; inherited scoped lab/image teardown. `TESTING_GUIDE.md:51-60,140-147` and `docs/testing/lifecycle-scenarios.md:18-30,55-67,124-167`. H052/H053/H054/M010 require explicit `--inventory-gap-cases`; baseline is not the gap suite. |
| `multus-base`, `multus-frr` | `run-cni-mvp-2.4b-multus.sh:21-68,197-268,399-462,653-721` deploys real Multus CNI, optionally export/import/continuity. `run-cni-full-lifecycle-e2e.sh:9-13` sets FRR/import/full-lifecycle flags then execs it; it is not a second cluster provisioner. | `cni-evpn-frr-interop-test.sh` provides capture, route and lifecycle evidence; Kindnet preservation and actual DEL differ from standalone synthetic endpoints. Scoped cleanup; `deploy/containerlab/README.md:76-86`. |
| `framework-netlink`, `framework-ovsdb` | `tools/run-framework-{netlink,ovsdb}-e2e.sh:1-100` share Kind/FRR and export/capture helpers but choose different live Go test and integration device vs OVSDB/localnet setup; neither runs the Multus pod fixture. OVSDB is maintenance, not selected Operator Netlink profile. | Per-gate evidence, packet attribution, receipts and scoped lab teardown. Netlink provenance bypass is a **benchmark**, not accepted secure qualification; it cannot combine with native gap closure (`run-framework-netlink-e2e.sh:5-17,775`). Documentation `docs/testing/lifecycle-scenarios.md:177-184`. |
| `native-geneve`, `external-frr`, `external-gobgp`, `external-recovery` | `run-operator-type2-e2e.sh:50-66` execs `geneve_baseline.run`; `geneve_baseline.py:465-487` dynamically chooses Baseline, FRRBaseline, ThreeDomainBaseline, RecoveryBaseline in that priority order. All use one OVN control plane; Remote2 is independent GoBGP/projector, **not another OVN domain**. | Synthetic endpoints, route/ownership/packet evidence, capture shutdown, lab ownership checks and `coordinator_teardown` (`geneve_baseline.py:491-555`). Different from real Operator Multus pod. `e2e-contract-consolidation.md` records cases and no live qualification. |
| `r3`, `r4`, `r5`, `h1`, `aggregate` | Direct Python CLIs: `remote2_restart.py:270-368`, `cross_domain.py:397-481`, `endpoint_lifecycle.py:495-596`, `final_drain.py:412-425`, `multi_node_acceptance.py:17-106`. R3 is documented in `tools/e2e/remote2/README.md:106-125`; other commands occur in historical validation records. Aggregate uses separate R4/R3/H1 fixtures, not a single combined lab. | Each writes explicit case/result/cleanup evidence; aggregate re-reads H1 and validates suite source/binary identity. Strict-RT filtering and foreign IPv4 witness need **different configurations**. R4/R5/H1/aggregate retirement is conditional on the prior matrix; R3 remains reachable research. |
| `cni-gaps` | `cni_lifecycle_gaps.py:109-110,270-286`, `--case missed-del` or `api-outage`; subclass of Operator secondary fixture. | Independent actual Pod-retirement and CNI/journal observation vs API transport failure; inventory H054 additionally protects Type-2 routes. `docs/testing/lifecycle-scenarios.md:96-167`. These are not BGP outage aliases. |
| `vm` | `tools/vm-e2e-lab.py:489-519,624-716` manages dedicated Vagrant/libvirt and delegates via `tools/e2e/vm_lab_guest.sh`; guest invokes `run-operator-secondary-cni-e2e.sh` for baseline, continuity or inventory. It is an **environment orchestrator**, not a second implementation of those functional scenarios. | Dedicated domain/disk/network receipts, guest UUID preflight, pinned source/image/ctr/gobgpd, guest exit-token agreement, private evidence; scoped lab cleanup inside guest is separate from VM stop/destroy. See `docs/testing/vm-e2e-lab.md`. |
| `type2-fixture`, `component-netlink` | `evpn-type2-fixture.py:2471-2522` CLI owns bare GoBGP/FRR `type2` lab; `netlink-acceptance.py:2629-2643` adds `bgp_ad_handler` and route helper. No Operator, CNI or OVN forwarding. | `manifest.json`, exact route UUIDs, capture and owner-label inventory; scoped fixture cleanup. `tests/e2e/type2-fixture/README.md` and `tests/e2e/netlink-acceptance/README.md`. Component forwarding is not OVN/OVS dataplane qualification. |
| `containerlab-regression`, `cross-version` | Direct Python CLIs; no maintained caller found in the tracked caller search outside their own source. `containerlab-regression.py:24-139` creates an independent witness and injects partial bootstrap failure. `cross-version-recovery.py:14-128` orchestrates root-owned compiled test binaries across two compiler versions. | First records distinct witness-before/after and exact scoped cleanup; second records binary digests, crash/upgrade/rollback and cleanup. **KEEP research/maintenance**, not confirmed dead: lack of a found caller does not disprove external use or make isolation/journal contracts obsolete. These are direct CLIs, not current live results. |
| `lab-manual`, `lab-compat`, `image-builder`, `inventory-offline` | `containerlab.py:536-543` and `deploy/containerlab/deploy-kind-frr.sh` offer documented manual environment-only operations; `build_ovn_image.py:83-88` builds a source image and receipt; `operator_secondary_cni.py:3997-4026` validates existing captures or configuration without provisioning. | **KEEP** maintenance: scoped Containerlab ownership and lease, provenance receipt and independent capture/configuration validation respectively. `deploy/containerlab/README.md:179-197`, `docs/testing/vm-e2e-lab.md:110-140`. Manual bootstrap is not a functional acceptance test; offline capture verification does not itself generate packets. |

`EVPN_OPERATOR_TYPE2_PROFILE` defaults to `full`; non-`full` UC profiles
reject alternate smoke selectors (`run-operator-type2-e2e.sh:4-46`).
Geneve selectors cannot combine with standalone smoke. Within Geneve dispatch,
recovery wins over GoBGP, which wins over FRR; setting more than one does not
run all selected modes. Within standalone flags, lifecycle requires
multichassis, which requires cohost, which requires export. Multus FRR
initial-only, diagnostic, no-replacement and full-lifecycle modes have
mutual exclusions (`run-cni-mvp-2.4b-multus.sh:21-65`). Inventory gaps are
CLI case selections, not Type-2 shell profile flags. The historical 12 Go live
gates and I2C0 bypass modifiers remain separately documented by REVIEW-004;
they are not reproduced in this CSV as maintained Python runner paths.

The secondary fixture has its own, shorter inheritance and virtual hooks:
`IsolatedSecondaryCNI.run` (`isolated_secondary_cni.py:1822`) invokes
`initialize`, `build_extra`, `deploy_secondary_ovn`, socket/daemonset
configuration, `endpoints_before_delete`, and result hooks on the selected
subclass. `OperatorSecondaryCNI` adds Operator build/deployment, authentication
and optional continuity; `OperatorInventoryType2` overrides build, OVN
deployment and results to add pinned inventory and peer state
(`operator_secondary_cni.py:1620-1731`). `LifecycleGaps` overrides
`endpoints_before_delete` and result hooks (`cni_lifecycle_gaps.py:109-132,260`)
to inject its selected failure. Replacing the base class without moving those
dispatch points and sequencing changes behavior. Also,
`operator_secondary_cni.py:650-651` imports `external_frr` for inventory
capture verification: the FRR module is not exclusively a historical runner,
even if its CLI orchestration were eventually extracted.

## Provisioning and duplication

| Layer | Current implementations / consumers | Disposition and safe boundary |
|---|---|---|
| Host environment | VM libvirt/Vagrant and guest preflight (`vm-e2e-lab.py:489-716`, `vm_lab_guest.sh:1-45`) or an explicitly authorized disposable host. | **KEEP**. VM verifies exact VM identity, artifacts and guest exit; Containerlab owns the internal test lab. Do not equate guest destroy with scoped Docker cleanup. |
| Cluster/topology | `containerlab.init/up/down` (`containerlab.py:187-312,353-457,495-534`) renders Kind and FRR/Remote2 profiles; shell adapter `containerlab-e2e.sh:4-27`; Type-2 standalone requests internal bridge. `containerlab-regression` has a deliberately separate foreign witness. | **KEEP** common provisioner, lock and persistent lease; **REFACTOR** repeated calls into explicit existing-profile setup, not one universal topology. Independent foreign witness must not become the object under test. Documentation's five-profile table is not exhaustive: code also has `cni-inventory-frr`, `geneve`, `geneve-frr`, `geneve-full`. |
| Images and source | `build_provenance.prepare/derived`, `ovn_image.selection/load_kind_image`, `ovn-image-selection.sh` and `isolated_secondary_cni.py:610-650` create and verify identities; source-built runner inputs differ from pinned provider binary. | **REFACTOR** duplicate shell/Python selection policy only with parity and unchanged failure behavior. Keep immutable receipt, source and per-node CRI inspection independent; preserve REVIEW-006 tests. |
| OVN/runtime and CNI | Single-worker shell Operator/CNI/Framework each deploy their own runtime manifests; `IsolatedSecondaryCNI.provision` (`:670-695`) builds a separate two-worker secondary OVN, installs Multus and checks existing Kindnet. Operator subclasses add deployment. | **CONSOLIDATE** repeated preparatory operations only where state ownership and actual component boundary match. Isolated control-plane/service, worker sockets, `br-int` and primary-CNI conflict checks are not equivalent to the single-worker fixture. |
| External peers | Containerlab supplies pinned FRR/Remote2 containers; configuration and route lifecycle differ across `cni-evpn-frr-interop-test.sh`, `external_frr.py`, `external_gobgp.py` and `evpn-type2-fixture.py`. | **REFACTOR** explicit FRR/GoBGP setup functions and tuple validators after mapping protocols; keep separate strict RT and foreign IPv4 witness configurations. Bare speaker, managed speaker and attested Remote2 remain separate deployment modes. |
| Worker binaries and certificates | CNI shell staging `tools/lib/cni-worker-artifact.sh`; Python secondary/Operator fixture staging; `containerlab.tls_env` → `tools/generate-lab-certs.sh`; VM independently checks uploaded binary pins. | **REFACTOR** reusable staging only after preserving atomic publication, root ownership, versions, immutable identity and all failure partitions. **KEEP** certificate issuance and leaf verification; VM-side receipt checks are an independent trust boundary. |
| Captures and validators | Shell `cni-evpn-frr-interop-test.sh:314-1041` plus `cni-vxlan-pcap-verify.py`; `geneve_baseline.py:36` decodes Geneve; `isolated_secondary_cni.py:145-290` and `operator_secondary_cni.py:174-191,650` decode and validate their own captures. | **REFACTOR** low-level parsing or bounded command construction only after byte-order, encapsulation, VTEP, tuple and malformed/truncated-input contracts are mapped. Keep actual independent capture points, positive controls, lifecycle, status and per-run hashes; never use one observation as its own corroboration. |
| Evidence and cleanup | `lab.write`, shell `cases.tsv`/`result.json`, Python per-case JSON, VM exit-token receipts and H1 independent validator have different semantics. | **REFACTOR** narrowly duplicated serialization only, preserving private/exclusive output, error/blocked distinction, digest and independent re-read. **KEEP** exact image, network, process and fixture owners, failure propagation, active lock and lease. |

## Historical class-to-method dependency matrix

Depth is **8 class nodes / 7 inheritance edges**, excluding `object`.
Columns list the methods that cross a class boundary and the externally
observable orchestration. Methods not individually named here are grouped
with their owning scenario; the row identifies the methods needed to remove a
specific inheritance edge. Parent initializer state and runtime-created state
must be supplied explicitly in any proposed extraction.

| Class, constructor and state | Hooks and methods used by descendants / callers | Execution ordering and disposition |
|---|---|---|
| `Baseline` (`geneve_baseline.py:98-200`) requires directory/cluster; initializes cases, index, pods, captures, UUIDs and port IDs; `provision/ovs/endpoints/bindings` subsequently create nodes, identities, foreign snapshot and tunnel key. | All descendants use `command/k/rt/nb/sb/wait`, `inputs/provision`, `ovs/chassis/endpoints/bindings`, `capture_start/stop`, `connectivity/packets`, `remove_endpoints/foreign`; `geneve_baseline.run` calls in that order. | **REFACTOR** into explicit owned base topology/context plus native Geneve scenario. Directory and lock must exist before side effects; never weaken foreign checks. |
| `FRRBaseline` (`external_frr.py:28-88,133-233`) calls super, replaces case map and adds `frr`, `processes`, captures, phase/round; `fixture` later creates connections, endpoint/LSP and foreign route; `runtime` creates installation/node/service. | Overrides `inputs`, `provision`, `no_evpn`, `capture_start`, `diagnostics`; exposes `fr/vty/put/read_json/wait_json`, `fixture/runtime`, `policy/rib/snapshot`, `export/import_route/forwarding`, withdrawal and `foreign_kernel/external_cleanup`, `launch/stop_process`. `external_actions` is consumed dynamically by base runner. | **REFACTOR** a configurable FRR fixture and independent export/import/packet scenarios. Baseline OVS/chassis/binding must precede FRR fixture; do not substitute seeded-neighbor ping for ARP suppression. |
| `ThreeDomainBaseline` (`external_gobgp.py:61-99,145-364`) calls super and replaces case map; adds Remote2 name and B/Remote2 process maps; `b_fixture/b_runtime` introduce B endpoint, attested service and generation/incarnation/UUID state. | Overrides `inputs/provision/external_actions/stop_external_capture/non_owner/diagnostics`. Descendants use `r2/bput/bread/rread/bwait`, `recreate_r2_generation`, `b_fixture/b_runtime/b_policy/b_rib`, `b_export/b_import`, `three_packets`, `b_withdraw/r_withdraw`, `b_foreign/bstop/b_cleanup`; `a_survives` depends on FRR's `rib/read_json`. | **REFACTOR** explicit optional Remote2 capability. `b_runtime` follows both A and B fixtures; B/R2 exact ownership and fresh generation cannot be manufactured from A state. |
| `RecoveryBaseline` (`external_recovery.py:74-150`) calls super; replaces case map; adds policy `revisions`, `phase_capture`, `restarts`, retirement flag and scenario-status map. | Overrides `inputs/external_actions/policy/b_policy/bput/remote_withdraw/r_withdraw/b_withdraw`; downstream use `save_state/probes/converge_pair/start_phase/stop_phase`, `focused/identities_case/foreign_binding/no_transit`, `restart_agent_recovery/restart_speaker`, `local_replacements`, `local_reader/publish_policy/activate_next_generation/disable_restore/retire_a`. `finish` persists research status. | **REFACTOR**, retain `EVPN_EXTERNAL_RECOVERY` current dispatch. Revisions and UUIDs mutate during recovery; captures surround each transition. Initial owner/speaker state precedes crash/replay and withdrawal. |
| `Remote2Restarts` (`remote2_restart.py:21-268`) inherits constructor and overrides `inputs`; no separate constructor state. `baseline/restart` use Recovery captures/probes and Remote2 process and journal state. | Descendant R4/R5 use `status/ready` and inherited `inputs`; R3 CLI uses `witness`, `drain_recreate`, `launch_projector/launch_speaker`, `restart`. R3 calls `ThreeDomainBaseline.b_withdraw/r_withdraw` directly (`:311-312`) to bypass Recovery overrides. | **REFACTOR** R3 as independent scenarios using Remote2 and recovery helpers. R4 does not invoke `restart`; its inheritance of all R3 methods is historical coupling, not proof it needs the R3 campaign. Preserve actual process restart and journal witnesses. |
| `CrossDomain` (`cross_domain.py:118-151,156-395`) inherits constructors; `fixture` adds `frr_bridge_mac`; overrides `inputs`, `put`, `bput`. | R4 uses `prepare/frr_add/case`; R5/H1 use `local_rib/import_status/fresh_import/kernel`, plus `owned_state` and the bridge MAC. These call Recovery `local_reader/save_state/probes`, FRR `vty/fr`, Remote2 state and phase captures. | **CONDITIONAL_RETIRE** wrapper, after symmetric RT/VTEP cases are transferred. Extract shared import observation/FRR helpers; R5 does not need R4 policy campaign to execute, but currently needs these specific methods and fixture override. |
| `EndpointLifecycle` (`endpoint_lifecycle.py:60-86,97-491`) calls super, adds mutable foreign expected/check list, Docker witness, local processes and transition; `setup_witnesses` populates them. | Overrides `inputs/save_state/publish_policy/probes`; H1 uses `witnesses/export_continuity/source_absent/remote2_retire/cleanup_after_withdrawals`, `setup_witnesses`, `teardown_allowed`, `final_withdrawals`. R5 `run` explicitly sequences setup, F1/F2/F3/F4 then withdrawal. | **CONDITIONAL_RETIRE** campaign class after independent lifecycle cases and witness-owner cleanup migrate. Its method overrides automatically insert witness checks into inherited recovery calls; extraction must preserve those interception points explicitly, not merely invoke setup. |
| `FinalDrain` (`final_drain.py:23-133,135-158,271-410`) calls super; initializes `draining=False`, `barrier=None`; setup runs five inherited recovery cases before foreign setup. | Overrides `inputs/setup_witnesses/teardown_allowed/stop_process/bstop/final_withdrawals`; `inventory` gathers independent durable/process/kernel observations; `finish_drain` re-reads persisted before/after into module-level `check_barrier`. `final_drain.run` calls `endpoint_lifecycle.run(..., FinalDrain)`; `multi_node_acceptance.validate` independently reads barrier and calls `check_barrier` again. | **CONDITIONAL_RETIRE** wrapper only after independently observed focused lifecycle exists. `stop_process/bstop` block final shutdown until barrier; initial empty barrier separately permits bounded retired-agent restart, then final barrier is revalidated. `teardown_allowed` must fail closed even on failed scenario. Six shutdown events and all negative tests remain required. |

The common prerequisite action lists are repeated in R3
(`remote2_restart.py:286-302`), R4 (`cross_domain.py:410-425`) and R5
(`endpoint_lifecycle.py:509-527`); the lists have different final setup and
cleanup, so factor an **explicit shared prerequisite sequence** only after
matching failure, evidence and state initialization. `EndpointLifecycle.run`
uses virtual overrides, including `FinalDrain.setup_witnesses`,
`final_withdrawals`, `stop_process`, `bstop` and `teardown_allowed`; the
subclass also calls `EndpointLifecycle.stop_process/bstop` directly for the
separately accepted retired-agent restart (`final_drain.py:379-391`). A naive
move of those calls or `external_cleanup` would change shutdown safety.
Cases are registered by constructors and zipped with action lists
(`geneve_baseline.py:492-504`); ensure matching case/result schemas on migration.

## Overlap and runner dispositions

Categories: **A** distinct product boundary, **B** necessary alternate
topology, **C** equivalent orchestration candidate, **D** milestone
coordination, **E** maintenance/experimental backend, **F** no found
maintained caller (not evidence of no external consumer).

| Comparison | Classification and evidence | Disposition / migration and retirement condition |
|---|---|---|
| Operator Type-2 vs inventory vs isolated secondary | A/B: one-worker Operator/FRR vs two-worker inventory/FRR vs independent secondary OVN without EVPN; `operator_secondary_cni.py:1620,3750`; `run-operator-type2-e2e.sh:447-450`. | **KEEP** contracts; **REFACTOR** shared build, staged CNI and independent validators. No runner retirement until identity, primary, packets and failure cases are mapped and verified. |
| Multus baseline/FRR vs Operator Type-2 | A plus C setup: real Multus boundary overlaps, but legacy direct Node-Agent vs Operator are distinct. Shared `interop` helper alone does not establish parity (`run-cni-mvp-2.4b-multus.sh:365-376,514-531`). | **CONSOLIDATE** duplicate setup, conditionally consider removing old orchestration only after preserving non-Operator export/import/continuity, actual DEL, negative and lifecycle paths. No confirmed retirement. |
| Standalone vs Operator; multi-chassis vs single-worker | A/B: standalone lacks Operator; multi-chassis adds a second chassis, independent owners and optional agent restart. | **KEEP**, extract only common inputs/FRR capture. No claim that two chassis equals cross-chassis mobility. |
| FRR vs GoBGP vs Geneve | B/A: shared synthetic OVN setup; FRR and independently attested Remote2 add different peer/routing state. Geneve has no required EVPN session. | **REFACTOR** shared topology context and small scenarios; do not remove either peer or conflate Geneve and VXLAN captures. |
| Framework Netlink vs OVSDB vs component Netlink | E/A: both Framework paths use distinct backend/runtime, while component path uses legacy `bgp_ad_handler` and Linux only. | **REFACTOR** shared Framework preparatory operations; **KEEP** OVSDB and component regression until separately authorized scope decision. Never retire `LinuxVXLANBackend` by inference from runner cleanup. |
| R3/R4/R5/H1 and aggregate | D/C with unique functional and safety partitions. R4 is not R3; H1 barrier is not ordinary post-stop cleanup. | **REFACTOR** R3; **CONDITIONAL_RETIRE** R4/R5/H1/aggregate only under REVIEW-005 per-contract transfer, durable evidence, independent negative validation and separately authorized isolated live verification. Preserve R3/recovery entry points until equivalent research selectors exist. |
| VM vs secondary/Operator runners | B environment wrapper, not separate functional implementation; VM protects host/guest identity, transport and exit status. | **KEEP**; remove duplication only inside safe source/image parsing, never drop independent guest evidence. |
| Containerlab regression and cross-version coordinator | F/E: direct CLIs; no maintained tracked caller found; each tests an independent isolation or durable compatibility boundary. | **KEEP** research/maintenance until a concrete scope decision and replacement. External callers unknown. |

## Target architecture and incremental sequence

1. Keep existing Containerlab lifecycle as owned environment provider. Use
   explicit profiles for native Geneve, strict-RT FRR, foreign-witness Remote2,
   independent secondary CNI, single-worker Operator and OVSDB maintenance.
   Do not add a generic framework or force incompatible profiles together.
2. Extract a small base context from `Baseline.command/provision/ovs/chassis`
   and ordered baseline helper shared by R3/R4/R5. Inputs: run directory,
   cluster, images, identities, captures and resource receipts. Retain
   `lab.exclusive`, persistent lease and failure cleanup; add explicit
   post-creation state rather than relying on constructor side effects.
3. Compose FRR/Remote2 helpers from `FRRBaseline.fixture/runtime` and
   `ThreeDomainBaseline.b_fixture/b_runtime`, and explicit independent
   scenarios for route, policy, restart and lifecycle. Recovering A/B/R2
   requires process maps, revisions, journals, endpoint IDs, UUIDs and capture
   state. Transfer exact assertions per REVIEW-005, including negative probes.
4. Move `CrossDomain.fresh_import/kernel`, `EndpointLifecycle.witnesses` and
   `FinalDrain.check_barrier` into narrowly scoped existing or focused helpers;
   pass observations/receipts explicitly. Keep barrier pure and independently
   reread persisted evidence; retain H1 negative tests and shutdown interlocks.
   Failure must leave owners and lease intact. Confirm aggregate acceptance
   policy before replacing its independent validation.
5. Factor only proven-identical worker staging, shell selection and packet
   decoders after a subsequent assertion-level audit. Test positive and
   negative partitions and independent capture sources; do not merge image,
   journal, VM and Docker observations into single self-assertions.
6. Only after scenario parity, offline failure-injection tests and separately
   authorized disposable live evidence, address compatibility of old CLI,
   selector, results and historical source references; then conditionally
   retire R4/R5/H1/aggregate wrappers. Preserve historical evidence.

Functional, research and maintenance are suggested *selectors*, not a claim
that research is mandatory release acceptance. Exact tier/promotion policy
requires a product decision. The intended target is shallower composition,
but no exact future inheritance depth or net module count can be proven before
implementation; a target of one fixture layer plus independent scenario
functions would remove the eight-class chain only after all callers migrate.

## Downstream impact and review batches

The following is a **conservative affected surface**, not a proposed test
deletion. Method counts are original Python declarations from the existing
inventory; existing REVIEW-005 and REVIEW-006 classifications remain intact.
The 23 unique listed files contain 444 methods; 75 already classified (38
campaign + 37 provenance/Containerlab), leaving **369 methods** requiring
subsequent assertion-level review in this selected surface. The 369 is not
the entire set of 594 remaining scoped methods. Other helper tests may also
be affected by a later implementation, so this is not a suite-wide bound.

| Subsequent batch / likely impact | Files and method counts | What must be preserved or reviewed |
|---|---|---|
| 006B: two-worker secondary and VM | `test_isolated_secondary_cni.py` 88, `test_operator_secondary_cni.py` 104, `test_vm_e2e_lab.py` 33, `test_foreign_witness.py` 5, `test_operator_ownership.py` 10 | Functional CNI, Operator and VM boundaries; separately compare runner-specific setup/error partitions. Foreign ownership and VM/guest independence cannot be inferred from lifecycle success. |
| 006C: staging and packets | `test_cni_worker_staging.py` 38, `test_cni_capture_lifecycle.py` 18, `test_cni_vxlan_pcap_verify.py` 20, `test_cni_evpn_acceptance.py` 11 | Atomic root-owned publication, real capture lifecycle, packet attribution and failure promotion. Similar parsers are not necessarily equivalent. Root-skipped tests remain unqualified. |
| 006D: scenario and recovery composition | `test_geneve_baseline.py` 8, `test_external_frr.py` 11, `test_external_gobgp.py` 9, `test_cni_lifecycle_gaps.py` 11, `test_inventory_api_outage.py` 3 | Distinct encapsulation, peers and outage types. Review reusable validators versus fixture-specific assertions; preserve observations and exact negatives. |
| 006E: historical migration and compatibility | `test_external_recovery.py` 9, `test_remote2_restart.py` 4, `test_cross_domain.py` 11, `test_endpoint_lifecycle.py` 8, `test_final_drain.py` 6 | Existing classifications already recorded; review only mapping to changed structure. Six H1 methods and independent barrier remain; no assertion deletion approved here. |
| Shared safety regression impact | `test_containerlab_e2e.py` 14, `test_build_provenance.py` 5, `test_ovn_image.py` 13, `test_build_ovn_image.py` 5 | Already classified KEEP. Rerun/review compatibility if their interfaces change; no automatic reclassification. |

## Scoped quantitative projection

Counts are explicit enumeration units, not an extrapolation to all shell
scripts, all repository selectors or test functions. CSV rows can be filtered
and re-counted. The two shell scenario libraries below are nested under one
shell runner; the eight Geneve classes are not eight independent provisioners.

| Measure | Current scoped count and definition | Confirmed after | Conditional target |
|---|---|---|---|
| Execution implementation units | 26 distinct CSV `runner` values: 19 Python modules, five primary shell coordinators, two nested standalone scenario libraries. This is not a count of independent functional runners: it includes VM, maintenance and provisioner units. | 26; **zero confirmed retirements** | Up to four original Python wrapper/coordinator units retired after migration (`cross_domain`, `endpoint_lifecycle`, `final_drain`, `multi_node_acceptance`): 22 old units remain, plus any new extracted modules. Net count unknown. |
| Shell entry points | 9 distinct `.sh` CSV `entry_point` paths; includes thin wrappers, excludes sourced libraries | 9 | No shell entry retirement established; retain compatibility until assessed. |
| Python execution modules | 19 distinct `.py` CSV `runner` paths including VM, manual Containerlab, image builder and research component CLIs; excludes helper-only modules | 19 | Up to 4 old modules conditionally retired; net count unknown. |
| Environment selectors | 22 distinct `EVPN_*` **scenario/mode selectors named in CSV**, including diagnostic and benchmark/image mode; not all input paths or historical Go gates | 22 | No numeric reduction established; aliases might remain for compatibility. |
| Topology provisioners | 1 common Containerlab topology lifecycle; plus 1 libvirt/Vagrant host-environment provisioner and 1 independent foreign-witness bootstrap in regression | 1+1+1 | No deletion established: witness is independent and VM is a different layer. Repeated scenario-specific OVN/CNI/peer deployments are not independently counted as cluster provisioners. |
| Fixture families | 8 counted configurations: single-worker cni; isolated secondary; inventory+FRR; Framework Netlink; Framework OVSDB; native Geneve; Geneve+FRR; Geneve+FRR+Remote2; plus separate bare Type-2 and regression witness = 10 | 10 | Preserve all required configurations; composition may reduce code without reducing fixture diversity. |
| Historical orchestration classes | 8 chain classes, of which 4 are campaign-oriented `Remote2Restarts/CrossDomain/EndpointLifecycle/FinalDrain` | 8 | All 8 potentially replaced by composed contexts/scenarios; no net class count established. R3/recovery contracts remain. |
| Maximum chain depth | 8 class nodes / 7 inheritance edges | 8 / 7 | Proposed shallow fixture context and functions; exact depth unknown until designed and verified. |
| Affected Python test files / methods | 23 / 444 in table above | 23 / 444 | 369 require first assertion-level review; 75 have prior dispositions. No net test reduction claimed. |

## Explicit decisions and compatibility risks

- Controlled cross-chassis relocation research scope, public
  `LinuxVXLANBackend` support, whether aggregate milestone acceptance remains
  executable, and R3/R4/H1 release vs research tiers are unresolved. Do not
  assume authorization for any product removal.
- Historical CLI result names, 12 Go gates, shell flags and environment
  inputs may have unknown external consumers. Preserve old invocation
  adapters until compatibility and deprecation decisions are made.
- Strict RT policy removes foreign IPv4 witness coverage, so H1/R3 and R4
  cannot silently share one policy configuration.
- Image and source receipts are local unsigned evidence, not cryptographic
  source attestation. Independent CRI, VM, ownership and post-cleanup reads
  must remain independent.
- Reachability is based on current sources and tracked callers, not successful
  execution. Existing historical results are not fresh qualification.
