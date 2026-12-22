# EVPN-REVIEW-006B-MIN: product-driven minimality

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Phase A recommendation, not authorization to change code or tests.** This
review challenges earlier KEEP dispositions; those reports and the inventory
remain historical, not overwritten. The [candidate register](minimality-cleanup-candidates.csv)
contains actionable groups and exact current selectors. The earlier
[execution paths](e2e-execution-paths.csv), [harness](python-harness.md),
[historical Go](historical-go-e2e.md), [campaign migration](e2e-contract-consolidation.md),
[isolated](isolated-secondary-cni.md), [Operator](operator-secondary-cni.md),
[VM/witness](vm-ownership-witness.md), and [FIX-001](phase-b-006b-fix-001.md)
reports supply the underlying per-method evidence. The overall
[audit](../test-suite-audit.md), [inventory](../test-suite-inventory.csv) and
[cleanup plan](../test-suite-cleanup-plan.md) were consulted.

## Executive decision

Recommend **contract-focused B** now and **VM-C as the target environment
model**, subject to owner approval and a working, qualified replacement.
Accept an explicitly authorized disposable host or VM prepared by its owner;
run the maintained scenario entrypoints there. Keep a small project-owned
preflight and evidence/ownership boundary, not a second VM lifecycle manager.
For automated creation, use existing Vagrant/libvirt mechanisms outside the
project's acceptance path; VM-B is a transitional option when automation is
essential. Continue VM-A unchanged until migration is approved and proven.
An externally provisioned host is not automatically disposable, isolated,
authorized, correctly pinned or safe to destroy. This is a recommended
operating model, **not an approved removal or a claim that current scripts
already provide all its checks**.

Nine disjoint test-only consolidation candidates cover 26 current declarations
and project 13 declarations after transferring their cases: **238 to 225**,
before any added regression declarations. They need no runner changes, but
still need separate Phase B authorization, selector handling and validation.
They change test organization, not logical coverage; the effort saved is
mostly duplicate setup and test entrypoints, not necessarily execution time.
No top-level test is safely deleted without its mapped replacement. The
architecture-focused VM-C illustration is **200 + T + N** declarations:
200 is the non-VM remainder after the five non-VM test-only savings; `T` is
replacement test declarations for transferred VM obligations, and `N` is
additional required coverage. Neither is known. Do not count 33 VM declarations
as 33 net savings. Live qualification, especially ownership and packet
observations, remains necessary.

## 1. Product requirements and release boundary

The [capability matrix](../../project/capability-matrix.md), [release notes](../../release/v0.1.0.md),
[deployment guide](../../guides/deployment-and-integration.md), [roadmap](../../roadmap/README.md)
and [Testing Guide](../../../TESTING_GUIDE.md) distinguish:

1. **Experimental product:** OVN/OVS is the intended workload foundation,
   GoBGP the selected BGP engine, and Netlink-programmed EVPN Type-2 the
   selected integration. The primary validated use case is two chassis sharing
   NB/SB control planes; standalone Node-Agent and constrained Kubernetes
   Operator deployments are different modes. Secondary Multus/CNI is a
   separate integration and must not disturb the primary network.
2. **Required validation, not a claim of passing now:** shared-OVN Geneve;
   Type-2 import/export/withdrawal and attributed external VXLAN with FRR;
   CNI lifecycle; Operator ownership; standalone paths; agent/speaker recovery;
   missed DEL and API outage; exact scoped cleanup and independent evidence.
   The current full-qualification guide requests two independent final-commit
   clean-room environments and accounts for all applicable cases, including
   maintenance paths. It is not the missing historical final acceptance
   inventory and is not changed by this proposal.
3. **Research or incomplete:** generalized multi-VTEP, controlled mobility,
   external-fabric and vendor interoperability; independent OVN domains are
   planned, not a current release guarantee. H052/H053/H054/M010 are meaningful
   bounded opt-ins, not all exposed by VM `run`; incomplete operational
   acceptance is not a PASS. R3/R4/H1 tier is an owner decision.
4. **Maintenance:** direct OVSDB and selected legacy components are outside
   the release deployment profile, but are not automatically unsupported.
   Historical campaign outcomes are immutable evidence, not a perpetual
   executable acceptance requirement. The historical revised release inventory
   and final evidence bundle are unavailable, so their composition is unknown.

## 2. Minimum E2E architecture

Requirement -> scenario -> infrastructure -> contract -> minimum coverage:

| Requirement | Necessary scenario and infrastructure | Contract and minimum test layer |
|---|---|---|
| Secure, repeatable execution | Authorized disposable host/guest; pinned OS/tools and independently inspected source, binaries and images. Containerlab plus Kind/FRR is a practical topology provider, not a mandatory product component. | Explicit authorization, actual host identity, no shared privileged state, immutable input checks and fail-before-mutation. Offline negative preflight tests plus authorized live host qualification. External provisioner owns VM creation/destruction; project still owns its fixture resources. |
| Shared OVN secondary lifecycle | Two workers, Multus, Node-Agent, primary CNI and OVN/OVS; independent workload/underlay captures. | Real ADD/CHECK/pre-delete/DEL and exact sandbox, namespace, socket and endpoint identity; primary preservation. Offline dispatch and validator partitions; live root caller `SO_PEERCRED`/`SO_PEERPIDFD`, actual lifecycle and packet tests. |
| Standalone and Operator | Explicit separate deployment paths; Operator `EvpnCore`, leases, managed resources and inventory, or standalone authorized runtime. | Independent API observations, exact UIDs/generation, fencing, journal integrity and provider preservation. Table-driven read-only verifier negatives plus live actions; readiness is not route/forwarding evidence. |
| Type-2 and dataplane | Shared OVN, GoBGP and external FRR; distinct native Geneve and external VXLAN paths. | Exact worker/VTEP/VNI, route import/export/withdrawal and survivors, independent correlated packets and counters. Synthetic decoder positive/negative tests plus real captures; no self-reported state substitutes. |
| Recovery and uncertainty | Agent and speaker restart; missed DEL; Kubernetes API outage; inventory identity/security injections when selected. | Exact receipts, PID/start identity, durable journal, authority and failure nonpromotion. Separate outage mechanisms and live observations; a mock sequence cannot prove recovery. |
| Safe teardown / foreign state | Run-owned Containerlab resources and process/image/OVN receipts; separately owned switch and other relevant exact witnesses. | Independent before/after identity and fail-closed scoped cleanup, including partial failure. Offline guard/action tests and live transactions; neither counts nor deletion of the containing VM prove success. |
| Evidence integrity | Private per-run result, status, checksums and manifest, independent capture/route/cleanup sources. | Correct exit and case aggregation, complete required artifacts, no symlink escape and digest validation. Test the actual writer and promotion boundary, not formatting alone; a syntactically valid tar is not semantic validation of its contents. |

These are minimum **responsibilities**, not a requirement for each existing
script. Standard Vagrant/libvirt can allocate/destroy a VM and standard
archive tools can transport bytes, but neither proves the project's identity,
authorization, complete results or nested resource cleanup. Use existing
`containerlab.py`, `build_provenance.py`, `ovn_image.py`, scenario and
evidence validators where their contracts match; no new generic framework.

## 3. VM architecture options

| | VM-A full runner | VM-B minimal adapter | VM-C externally provisioned |
|---|---|---|---|
| Workflows | Current `create`, source/image/binary transfer, `run` four selectors, `collect`, `summary`, `stop`, `destroy`; manual Framework workflows separately. | Existing scenarios plus compatibility aliases where approved; external Vagrant/libvirt lifecycle and a small adapter for preflight, pins and result handoff. | Existing scenario entrypoints on authorized guest/host; explicit manual/CI provisioning and evidence export. No project-managed VM CLI assumed. |
| Project-owned | `tools/vm-e2e-lab.py`, `tools/e2e/vm_lab_guest.sh`, `deploy/containerlab/vagrant-secondary/{Vagrantfile,provision.sh}` and existing secondary runners. | Adapter and guest prerequisite/identity checks, existing scenario entrypoint and evidence validation; reuse `ovn_image`/`build_provenance` only after input/semantics parity. | Host/guest preflight, scenario and owned Containerlab lifecycle, provenance and semantic evidence validation. External party owns VM resources and access/transport; exact implementation of the retained preflight is not yet designed. |
| Removed/delegated | Nothing; custom Vagrant home, box fingerprint, XML, kernel install/reboot, staging, dispatch and transport remain. | Delegate VM allocation, box cache, template, libvirt pool/network/disk and VM destruction; reduce duplicated provisioning, selector mapping and transfer to verified adapters. Which CLI aliases survive requires decision. | Additionally delegate VM-specific SSH exit-token wrapper, VM archive collection and VM provisioning scripts. Retain equivalent trustworthy status and validated result collection at the actual host/CI boundary. |
| Safety | `checked_domain`/receipts guard destructive VM actions; guest DMI, KVM/QEMU and shared-state preflight; nested Containerlab ownership. | If adapter never destroys host resources, provider owns and tests that action. Independently validate the selected guest and authorization before project mutations, and preserve nested cleanup. If adapter can destroy anything, exact identity and partial-init safeguards still apply. | Explicit operator/CI authority bound to the exact host and run, isolated kernel/privileged context, dedicated Docker/network state, independently inspected pins and scoped fixture cleanup. A bare boolean, IP address or CI label alone is insufficient proof; no VM identity receipt is needed for an external VM only if project code never manages it. Define positive/negative evidence for the replacement preflight. |
| Tests / obsolete groups | 33 VM tests, plus missing action-boundary, failed-collection and partial-create coverage. | Host preflight/adapter, transport and pin checks; Vagrant-home, box, XML and custom destroy tests may retire only when those actions leave project code. | Host preflight, input and independent evidence verification, scenario ownership/failure tests. VM-specific Vagrant, libvirt XML, box, script generation, SSH framing and archive wrapper tests can retire with their code; their shared contracts transfer, not disappear. |
| Reproducibility / DX / risk | Highest packaged automation; largest custom safety and provisioning maintenance surface. | Medium complexity; standard tooling reduces project ownership but adapter and old/new paths may coexist during migration. | Lowest project-owned lifecycle complexity; higher operator/CI burden and risk of configuration drift or false disposable claims. Require pinned environment specification and separately verified clean-room runs. |
| Compatibility / qualification | Existing documented VM guide and four selectors preserved; inventory gap selectors still absent. | Preserve/bridge documented `baseline`, `continuity`, `both` and `operator-inventory-type2-two-worker` as agreed; `both` currently aggregates both runs even after the first fails. Prove mapping and exits. | Announce migration of documented CLI, evidence and `summary` workflows, offer explicit scenario commands and evidence format, retain history; unknown external usage is a risk, not a veto. |

For B/C, require separately authorized two clean-room runs on the same final
commit, including independent host/guest identity evidence, wrong-host and
shared-state refusal, image/source/tool pin failures, scenario outcomes,
failure/interrupt paths, evidence retrieval/semantic validation and exact
nested cleanup. If VM deletion remains project-owned, additionally exercise
changed domain/pool/network/disk identity and partial provisioning before
destruction. Host/guest isolation is not replaceable by Containerlab, which
shares the guest kernel.

## 4. Contract-level reassessment

Classes use `REQUIRED_PRODUCT`, `REQUIRED_SAFETY`, `REQUIRED_EVIDENCE`,
`REQUIRED_COMPATIBILITY`, `USEFUL_CONSOLIDATABLE`,
`INCIDENTAL_IMPLEMENTATION`, `OBSOLETE_CONTRACT`,
`CONDITIONAL_ON_ARCHITECTURE`, `RESEARCH_ONLY` and `UNRESOLVED`. A class applies
to the specified contract, not every assertion in a test. Exact group members
and proposed counts are in the CSV; broader rows overlap the nine counted
groups and are **not additive**.

| Functional group | Requirement / classification and minimum tests | Challenge to previous KEEP |
|---|---|---|
| Secondary SBDB and worker manifests; Operator config | Safety/product: exact owned service/worker and identity, mount/namespace authority, disabled core and authorized activation. One contract test per distinct deployment mode plus focused untrusted-input cases; live deployment separately. | Exact YAML layout, container counts or helper order are not independent product goals. Keep such checks only where they enforce actual isolation/identity or an agreed consumer format. |
| Inventory comparison and ownership | Safety/evidence: compare independently observed worker UID, revision, digest and journal/fence against publication, and require correct mismatch classification. Use small named mutation tables; retain redaction. | Separate test functions for every similar comparison are not required. Never infer authorization from a diagnostic rendering or inventory acceptance alone. |
| Artifact names, manifests, checksums | Evidence/compatibility: allowlisted regular files, required-vs-optional inputs, exact checksums, private output and consumers that open named artifacts. Actual inventory manifest writer and VM collector have different boundaries. | Cosmetic directory or filename spelling is incidental unless the current collector, parser or documented interface needs it. Eliminate duplicated spelling assertions only after consumer migration, not hashes or allowlists. |
| Results, diagnostics and failure capture | Evidence: failed/incomplete/blocked/skipped cannot be promoted. Preserve diagnostic information, redaction and capture-before-cleanup; diagnostic text/layout alone is useful, not inherently a product API. | `test_inventory_result_renders_assigned_forwarding_status` checks rendering, not real qualification; an exact PASS word is not proof. Test actual scenario/outer promotion separately. `summary` is a documented manual workflow; its necessity is unresolved, not automatically mandatory forever. |
| Captures and parser/argument adapters | Product/evidence: probe identity, endpoint/ICMP propagation, complete captures, drop counters and correct encapsulation. Use shared synthetic positive/wrong identity/truncation cases, and independent live packet sources. | Exact capture command formatting and duplicated invocation assertions are incidental if equivalent capability, endpoint propagation and failure semantics are tested at an actual adapter boundary. Preserve separate Geneve and VXLAN observations. |
| Worker staging and runtime commands | Safety: pinned source, permitted destination, owner/mode, verification before activation, exact process start-time/namespace/socket identity and no unauthorized mutation. Keep root-gated shell-helper tests and a thin adapter contract; controlled negative subprocess fakes for fail-before-mutation. | Two tests of the exact shell text or call layout do not prove actual file repair or no module-helper execution. Test outcomes and safety properties, not incidental argv ordering. |
| Selector and orchestration | Safety/product: explicit disposable authorization, bounded valid scenarios and invalid/offline negatives, discovery before provisioning, authorization before activation, pre-delete hook and cleanup/failure propagation. | One focused dispatch test per materially different hook plus parameterized guard/failure cases; an inheritance chain, total order or one test per internal call is not a product requirement. FIX-001 hook regression verifies actual base/subclass dispatch, not live CNI. |
| VM home/box/XML and host identity | Conditional on A/B project-owned actions: dedicated Vagrant state, exact domain/pool/network/disk and receipt, action boundary no-destroy. Box pin is supply-chain identity, not proof of publisher signature. | Full Vagrant/libvirt manager is optional automation, not a product capability. Under C retire its implementation-specific tests only with delegated responsibility and independently verified host authorization. |
| VM exit, source, image, kernel and peerpidfd | Exit nonpromotion, independently verified source/image/binary identities and required kernel capability are safety/evidence requirements under every option. The Vagrant marker, specific script strings and parser are conditional implementation. | Replace redundant VM-specific policy/transport tests when common boundary coverage exists; actual kernel peer authentication requires root integration. An apt command mentioning signed packages does not verify signatures, installation or reboot. |
| VM archive and summary | Archive structure, empty/truncated/error and private output are evidence requirements while this collector is used; semantic results need separate verification. Summary status formatting is compatibility/conditional, not a success decision. | If external transport replaces the collector, move integrity and failure evidence tests to it. Do not force renderer consistency without tracing the actual promotion boundary; `operator_result_summary` copies fields. |
| Foreign switch witness / UUID absence | Safety: independent owned sentinel exact UUID/name/owner/ports, guarded deletion and post-delete absence; UUID-list validity is also consumed by lifecycle gaps. | Require two focused offline tests for exact action/failure and read validator, plus live OVSDB qualification. The fake NB does not prove atomicity; its checks of command construction alone are not transaction evidence. |
| Operator ownership chain | Safety/product: exact API UIDs, lease, placement, journal checksums/fences and independent provider preservation. Table-driven tests with fresh fixtures and diagnostics plus live API/cleanup observations. | One dedicated positive function for every negative table is not necessary; combine valid and invalid `verify` inputs (candidate M-09), while retaining CLI/inventory and cleanup boundaries. |
| Historical experiments | Research/conditional: R4 strict RT, R3 Remote2, H1 drain and mobility are not equivalent to current basic E2E. | Retire historical aggregate or paths after explicit scope decision and migration of required safety/functional cases. Historical names and unique assertions alone are not reasons to keep an executor. |

No evidence proves any *entire* currently supported scenario unnecessary.
The obsolete candidate is the permanently skipped, assertion-free
`TestGoBGPFRRType2Lifecycle/mac_mobility` subtest (outside the 238), with its
coverage gap documented. No other obsolete contract is asserted as fact.

## 5. Confirmed test-only consolidation

All rows below are proposals, **not implemented**. They target existing calls
to the same boundary. Use fresh fixtures per input and named `subTest`s with
distinct expected diagnostics. Splitting positives from negatives where shown
keeps methods short; binding immediate success and retry remain separate.
Selectors and exact transferred partitions are machine-readable in the CSV.

| ID | Boundary | Current -> proposed | Retain |
|---|---|---:|---|
| M-01 | Datapath lookup | 4 -> 2 | Exact UUID/key plus no match, duplicate, wrong switch, invalid key and malformed input. |
| M-02 | Binding negative cases | 2 -> 1 | Timeout identity/down cases versus duplicate ambiguity diagnostics; immediate success and polling retry stay separate outside this pair. |
| M-03 | VM committed archive | 3 -> 2 | Deterministic clean archive success; dirty tree and wrong digest each with exact failure and fresh fixture. |
| M-04 | VM pinned image parser | 5 -> 2 | Exact RepoDigest/config success; missing digest, wrong config and both malformed input families as named cases. |
| M-05 | VM peerpidfd output parser | 2 -> 1 | One result amid warnings, missing and duplicate results. Real syscall is a separate root boundary. |
| M-06 | VM box fingerprint | 2 -> 1 | Matching and changed cached disk; no claim about downloaded archive signatures. |
| M-07 | VM XML properties | 4 -> 2 | Exact owned control and independent foreign disk, host filesystem and foreign network rejection with specific diagnostics. Add action-boundary no-destroy separately; do not claim this table supplies it. |
| M-08 | Foreign resource report | 2 -> 1 | Unavailable, captured and preserved rendering. Exact identity comparator remains separate. |
| M-09 | Operator owned-chain verifier | 2 -> 1 | Valid chain plus all ten fresh-fixture stale/foreign mutations and diagnostics; no live API or deletion claim. |
| **Total** | Nine disjoint groups | **26 -> 13** | **13 fewer declarations; logical inputs retained**, before additional coverage. |

For M-03 and M-04, each negative fixture must remain otherwise valid so the
intended guard is reached. For M-07 use the current actual diagnostics, not
generic exceptions; this overlaps three of the six earlier VM rewrites and
must not be counted again. `unittest` selector names may change; map old
selectors and assess tracked automation and external invocation.

## 6. Repairs conditioned on architecture

| Finding | Disposition and destination |
|---|---|
| Missing receipt false coverage and destructive caller on changed VM/host/disk/UUID | **REPAIR_IF_RETAINED** for a project-owned VM destroy path; real `lab.json` absence and valid control, action mock must prove no destroy. **TRANSFER** to provider/action boundary if delegated; provider must supply verifiable safety evidence. Under C project preflight must still reject wrong or unauthorized host (**REPAIR_NOW**). |
| Three XML negative tests | **REPAIR_IF_RETAINED** with valid control, specific diagnostics and no-destroy action coverage; M-07 consolidates these but is not the action test. **RETIRE_WITH_COMPONENT** only if no project XML/destructive VM action remains. |
| Foreign switch fake transaction target and broad exception | **REPAIR_NOW** exact UUID and guard arguments, intended changed-row diagnostic, no destroy and no success; **LIVE_QUALIFICATION** for real atomic wait/destroy and independent UUID absence. This is not a mocked atomicity proof. |
| Partial creation, interruption, failed collection | **REPAIR_IF_RETAINED** at VM action/transport boundary; **TRANSFER** fail-closed partial initialization, private incomplete evidence and status to replacement where applicable. Partial VM creation currently may require manual recovery; do not infer automatic cleanup. |
| Two misleading VM script/collection names | **REPAIR_IF_RETAINED**: rename/replace with behavior-level checks; **RETIRE_WITH_COMPONENT** if the scripts disappear. Real package signature/install/reboot or SSH retrieval requires **LIVE_QUALIFICATION**, not a rendered-script test. |
| Result summary consistency | **PRODUCT_DECISION** on `summary` compatibility. **REPAIR_NOW** nonpromotion at the real scenario plus outer orchestration/CI result boundary; **TRANSFER** if replaced. Only assert renderer consistency if its consumers actually promote on that representation. Archive validation checks structure, not each result. |
| Local OVS endpoint flow and policy-generation candidate | **PRODUCT_DECISION**: should local-flow absence block acceptance; should the negative mutate actual policy generation? Current local count is diagnostic and the named candidate mutates publication/inventory revision. Do not invent a current contract. |

## 7. Suite alternatives and accounting

Counts are static top-level `test_` declarations, not cases or passes. Current
AST: isolated 88, Operator 102, VM 33, witness 5, ownership 10 = **238**.
Original 240: 217 KEEP, 3 MERGE, 16 REWRITE, 4 RENAME. FIX-001 removes three
originals and adds one: 240 - 3 + 1 = 238. Inventory retains 240 historical
identities plus the added identity for these files (218 KEEP, 3 MERGE, 16 REWRITE,
4 RENAME), not 241 current methods. Rewrites/renames overlap: nine renamed
retained declarations, not nine extra removals. The six VM/witness rewrites
and two renames remain proposals.

The whole current scope, including groups without an immediate count reduction,
is assessed as follows. Class totals are disjoint; M-candidates are subsets
and are not extra tests.

| Class (file abbreviated) | Count | Minimum contract / proposed treatment |
|---|---:|---|
| isolated `WorkloadFailureEvidenceTests` | 4 | Truthful failures and capture before teardown; preserve distinct exception paths, remove only incidental formatting after consumer review. |
| isolated `EndpointDispatchTests` | 1 | Retain FIX-001 real base/subclass dispatch regression; composition must replace the hook contract, not its class shape. |
| isolated `SecondaryCentralManifestTests` | 5 | Verify service authority and central/worker namespace/mount safety rather than arbitrary manifest layout. |
| isolated `DatapathLookupTests` | 4 | M-01: 4 to 2 with all lookup partitions. |
| isolated `PortBindingTests` | 4 | M-02: 4 to 3, keeping success and retry separate. |
| isolated `PrimaryOwnershipTests` | 20 | Keep primary identity and additive-versus-destructive comparisons; parameterize coherent mutation families after diagnostic/fixture mapping, count unknown. |
| isolated `ProcessNamespaceTests` | 3 | Retain independent uncertainty and no-claim boundaries; no automatic equivalence with guest VM identity. |
| isolated `SecondaryRuntimeSafetyTests` | 20 | Retain exact process/PID, socket, namespace and partial failure guards; reduce duplicated setup, not no-stop/no-cleanup assertions. |
| isolated `CentralRuntimeSafetyTests` | 6 | Retain central preflight and receipt-bound stop; shared fixture possible, no count established. |
| isolated `GeneveEvidenceTests` | 14 | Keep attributed positive and malformed/wrong-packet cases; named parameter tables possible, no count established. |
| isolated `OwnershipReceiptTests` | 7 | M-08: 7 to 6; retain exact image cleanup and foreign identity comparator. |
| Operator `OperatorRunnerTests` | 82 | Keep config, inventory/forwarding, ownership, failure and staging contracts. Simplify incidental serialization and orchestration only after reader/adapter checks; no additional count established. |
| Operator `InventoryGapTests` | 20 | Keep individually diagnosed selectors, publication/security and packet/recovery partitions; actual policy-generation decision open. |
| VM `DomainSafetyTests` | 33 | M-03..07: 33 to 25 under VM-A before missing-coverage additions. Under VM-C transfer common obligations and conditionally retire VM-only implementation tests. |
| witness `ForeignWitnessTests` | 5 | Retain exact independent identity, guarded action and UUID absence; repair mock overclaim and qualify transaction live. |
| ownership `OperatorOwnershipTests` | 10 | M-09: 10 to 9, retaining inventory, security fence, provider cleanup and CLI cases. |
| **Total** | **238** | **225** after all nine transfers, before added coverage. |

| Alternative | Retained declarations | Logical cases and required additions | Infrastructure / cost / risk |
|---|---|---|---|
| A conservative | **225 + N_A**, contingent on M-01..09; otherwise 238 + N_A. `N_A` is new declarations for action/partial-failure gaps, not estimated. | Retains all current logical partitions in the nine groups and all others; add action-boundary no-destroy, false/missing receipt, collection and interruption checks and real transaction qualification. VM six rewrites/two renames overlap M-07 and must not be added as separate counts. | Existing five files and full VM-A plus all other runners. Low architectural risk; implementation-specific coverage still burdens maintenance. Moderate confidence in 13 test-only consolidation savings; unknown exact added count. |
| B contract-focused | **225 + N_B** as a concrete initial floor-model, not a final measured minimum; further reductions unknown. | Keep positive/negative product, safety and evidence partitions, but remove incidental command/order assertions where actual boundary behavior replaces them. New `N_B` covers missing action and promotion checks. No aggregate logical case count was measured: loops, subtests and conditional fixtures make an exact total unsupported. | Existing scenarios, bounded composition and shared fixtures/validators after parity. Small code reduction beyond M-01..09 cannot be quantified; medium confidence. Risk: falsely equating different observers or deleting useful diagnostics. |
| C architecture-focused | VM-B: **225 + N_B + T_B**, less any subsequently proved VM-specific retirements. VM-C: **200 + T_C + N_C** if all 33 old VM declarations leave this five-file scope and the five non-VM savings are made. `T_B/T_C` are replacement declarations; may be in different files. These are models, not bounds or claims that 200 suffices. | Transfer applicable source/image/host authorization, evidence, nonpromotion and cleanup cases; retire only project-owned VM implementation tests whose actions are truly externalized. New negative/preflight tests and separate live qualification remain; exact logical case totals unknown. | B adapter or C external host, existing Containerlab and scenarios; historical executor retirement only after approved transfer. Higher migration and compatibility risk, potentially lowest long-term project-owned provisioning complexity under C; low confidence in exact net count. |

The 13-savings model reduces declarations, not the number of logical
positive/negative cases or assertions, and does not include the earlier
already-implemented three merges. Assertions that exist only for incidental
formatting may later be dropped, but no additional numeric saving is claimed
without a consumer and replacement check. No full-suite after-count or guaranteed
runtime improvement is implied.

## 8. Prioritized migration and owner decisions

1. **Choose VM-C/B/A and authorize a separate change.** Define the disposable
   host trust model, independent identity evidence, environment pins, operator
   responsibility for external cleanup and CI failure semantics. Inventory
   current guide, templates, CLI/selector/`summary` users and evidence readers;
   propose compatibility aliases or a documented deprecation window. Keep
   `both` failure aggregation until deliberately migrated.
2. **Under separate Phase B approval**, implement M-01..09 with exact
   old-to-new selector/partition mapping and individual subtest diagnostics.
   Check non-overlap, run the five focused offline suites and failure
   counterfactuals, preserve FIX-001 mappings and check `git diff --check`.
   Add or transfer the necessary action-boundary regressions rather than
   representing estimated 225 as complete.
3. Retain scenarios and actual observations while simplifying repeated
   `ovn-image-selection.sh`/`ovn_image.py` policy, archive validation,
   staging and capture adapters. Preserve independently observed host/guest/CRI
   image identities, positive controls, negative cases and exact cleanup.
   Do not merge `external_frr.py`'s packet decoder into a historical runner
   retirement: inventory imports it.
4. Decide whether to retire `multi_node_acceptance.py` (historical aggregate,
   no dedicated matching test file), then `cross_domain.py` (11 original
   tests), `endpoint_lifecycle.py` (8) and `final_drain.py` (6). Their tracked
   inheritance/aggregate consumers, source/binary identity, strict-RT policy,
   F2/F4 foreign witnesses and independent H1 barrier are in
   [REVIEW-005](e2e-contract-consolidation.md). Move required contracts and
   negative tests into maintained FRR/GoBGP/lifecycle scenarios before retiring
   wrappers; keep R3 and dynamic `external_recovery.py` until their own tier
   decision. These 25 old declarations are outside the 238; replacement
   declarations make net savings unknown. Preserve historical evidence and
   announce old selector changes rather than proving absence of all users.
5. Before historical Go gates/fixtures retire, transfer selected required
   contracts and relocate `applyRoutes` used by `pkg/evpn/live_type2_test.go`.
   The historical matrix's up-to-14 old declarations / 12 gates is not a
   net saving. Resolve `LinuxVXLANBackend` public support first. Controlled
   cross-chassis mobility should be research-only unless explicitly selected;
   no zero-loss claim. Preserve independent foreign-BGP/FDB/neighbor, OVN,
   container/network, process/filesystem and primary-network observations
   whenever relevant, not a single self-report.
6. Require separately authorized root/live qualification for actual CNI
   caller authentication, lifecycle and independent packet paths, real OVN
   witness transactions, recovery and negative ownership actions. Re-run
   two independent clean-room environments after any execution architecture
   migration; offline mock success is not release acceptance.

**Owner decisions:** VM A/B/C; documented VM CLI/selectors and `summary`
compatibility; scope of controlled cross-chassis mobility; public
LinuxVXLANBackend support; historical aggregate retirement; R3/R4/H1 tier
and exact migration; historical live-gate compatibility; local OVS-flow
acceptance; and actual policy-generation mutation. Recommended defaults are
VM-C after qualification, bounded mobility/R3/R4/H1 as opt-in research, and
retire historical aggregate after its safety barrier is transferred; these are
not approvals. Retain `LinuxVXLANBackend` regression as maintenance until its
public API is explicitly deprecated; do not make a local OVS-flow count an
acceptance gate without a defined product requirement. Preserve the current
publication-revision negative label accurately and decide whether an additional
actual policy-generation test is needed. A release owner must separately decide
acceptance tiers and whether existing full-qualification guide obligations
change.

No baseline, tests, VM, provisioning, image build, root/live action or Docker
cleanup was run for this review. Phase A remains open; no additional Phase B is
authorized.
