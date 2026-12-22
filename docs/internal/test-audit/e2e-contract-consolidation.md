# EVPN-REVIEW-005: E2E contract consolidation

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Scoped source audit; not live qualification or authorization to implement.**
The prior [EVPN-REVIEW-004 report](historical-go-e2e.md) remains the original
per-function evidence. This report supersedes its one-for-one `REWRITE`
recommendation: migrate contracts into maintained paths, then retire the
historical declarations only after the conditions below are satisfied.
No live/root test was run for this audit. A source-level assertion is not a
PASS on current HEAD. General Phase A remains incomplete.

## Current execution architecture

All commands below are entry points, not proof that provisioning or qualification
currently succeeds. Disposable, explicitly authorized guests, source/OVN image
receipts, pinned tools, and clean-room evidence are required as described in
`TESTING_GUIDE.md:92-136`. Two independent final-commit passes remain required.
`tools/run-operator-type2-e2e.sh:8-66` selects different implementations,
not additive cases; UC profiles cannot combine with the other smoke flags.

| Contract | Reachable entry / provisioning and production path | Assertions / status |
|---|---|---|
| Standalone Type-2 | `EVPN_STANDALONE_EXPORT_SMOKE=1 bash tools/run-operator-type2-e2e.sh`; `standalone_export_smoke`, `tools/lib/standalone-export-smoke-test.sh:469-782`; wrapper `:447-450` | Source-built Node-Agent, pinned GoBGP binaries copied from the provider image (`tools/run-operator-type2-e2e.sh:334-342`), real CNI/OVN plus FRR; export/import, receipts, withdrawal and independent survivor. Experimental; current final-commit live PASS not established. |
| Standalone two chassis | Same entry with `EVPN_STANDALONE_EXPORT_SMOKE=1 EVPN_STANDALONE_COHOST_SMOKE=1 EVPN_STANDALONE_MULTICHASSIS_SMOKE=1`; optional `EVPN_STANDALONE_LIFECYCLE_SMOKE=1`; wrapper `:81-94` | `standalone_multichassis` (`tools/lib/standalone-multichassis-test.sh:276-315`): two real chassis, independent receipts, attributed VXLAN, A-agent restart and exact cleanup. Not a cross-chassis endpoint move. Experimental, not freshly qualified. |
| Secondary CNI / Operator inventory | `bash tools/run-cni-isolated-secondary-e2e.sh`; `IsolatedSecondaryCNI.run`, `isolated_secondary_cni.py:1822`; Operator inventory via `deploy/operator/examples/two-worker/VALIDATION.md` and `OperatorInventoryType2.test_endpoints` (`operator_secondary_cni.py:3750`) | Kind/Multus, separate secondary OVN and CNI; inventory variant additionally deploys the Operator and Node-Agent. Endpoint identities, bindings, Geneve captures and foreign switch; H052/H053/H054 are separate opted-in inventory cases. No final-commit acceptance inferred. |
| External FRR | `EVPN_EXTERNAL_FRR_SMOKE=1 bash tools/run-operator-type2-e2e.sh`; `geneve_baseline.run:470-487` dispatches `FRRBaseline`; also `EVPN_OPERATOR_TYPE2_PROFILE=uc02` for a **different**, real pod/Operator fixture (`TESTING_GUIDE.md:142-159`) | Kind, OVN/OVS, FRR, GoBGP and Node-Agent; `external_frr.py:382-452,516-535,570-607` check route, owned receipts, captures and withdrawals. `ext-a` is not a Multus pod; workload neighbors are seeded. Current live result unverified. |
| External GoBGP | `EVPN_EXTERNAL_GOBGP_SMOKE=1` through the same shell wrapper; `geneve_baseline.run` selects `ThreeDomainBaseline` (`external_gobgp.py:61-99,364-469`) | Shared OVN with FRR/Linux Remote1 and an independently attested GoBGP/projector Remote2; exact receipts and simultaneous attributed traffic. This is not two OVN domains. Remote2 itself is test infrastructure, not an Operator. No fresh qualification. |
| Native Geneve | `EVPN_TWO_WORKER_GENEVE=1` wrapper dispatches `geneve_baseline.Baseline`; secondary-CNI entry above runs `assert_geneve_probe_evidence` (`isolated_secondary_cni.py:290-345`) | Two OVN chassis, attributed Geneve/6081 and endpoint traffic, not external VXLAN. No EVPN session needed for base Geneve. Current live outcome unverified. |
| Lifecycle / withdrawal | Operator `uc02` and `full`; `interop_verify_full_lifecycle` (`tools/run-operator-type2-e2e.sh:799-819`); standalone and inventory alternatives above | CNI lifecycle and owned withdrawal; historical F2 in `EndpointLifecycle.remote1` / `.lifecycle_remote2` adds exact source-specific retirement/recreation (`endpoint_lifecycle.py:252-397`), not demonstrated by generic ping. |
| Agent / speaker restart | `uc06-agent-restart` and `uc06-speaker-restart` wrapper profiles; `docs/testing/lifecycle-scenarios.md:34-54`; inventory H053 (`operator_secondary_cni.py:3572-3664`) | Real process identity, UUID, attestation, foreign survivor, packet recovery. H053 also tests per-worker BGP session loss. Not a guarantee of uninterrupted forwarding or host reboot. |
| Endpoint changes during BGP outage | H053 calls `inventory_trust_cases.endpoint_outage` (`inventory_trust_cases.py:16-62`) | Stops actual speaker, deletes A while unavailable, verifies deleted journal and no resurrection, starts speaker, **then** creates B. It does not create B while unavailable; that historical partition needs transfer. |
| Kubernetes API outage | `cni_lifecycle_gaps.py --case api-outage` and separately inventory H054 via two-worker validation; `inventory_api_outage.py:34-101` | Actual API transport failure; exact CNI/DB rows and foreign witness; H054 also samples both exact Type-2 paths/UUIDs, then packet recovery. Not BGP outage. |
| Exact owned cleanup | `FRRBaseline.local_withdraw/remote_withdraw`, `EndpointLifecycle.source_absent` and `FinalDrain.check_barrier` (`external_frr.py:570-607`, `endpoint_lifecycle.py:252-270`, `final_drain.py:23-133`) | H1 is uniquely stronger for simultaneous multi-owner journal and independent pre-shutdown barrier. Proposed maintained destination below, not yet implemented. |
| ARP suppression | No demonstrated maintained equivalent. Proposed focused case in `tools/e2e/operator_secondary_cni.py` under inventory owned-Netlink FRR fixture; add CLI selector and `tools/e2e/test_operator_secondary_cni.py` coverage. | Existing `FRRBaseline.import_route` seeds workload neighbors at `external_frr.py:449-452`. Its ping cannot prove ARP suppression. Native flow and capture qualification remains NOT RUN. |

`EVPN_EXTERNAL_RECOVERY=1` dynamically loads `RecoveryBaseline` from
`geneve_baseline.py:473-482`; it is a reachable research mode, not a dead
module. Current documentation for Remote2 R3 explicitly calls
`tools/e2e/remote2_restart.py` (`tools/e2e/remote2/README.md:106-125`).
Historical commands for the aggregate, R5 and R4 are recorded in
`docs/internal/validation-history/external-evpn-fabric.md:786,844,893`.
Do not treat their existence as reproducibility or an independent current PASS.

## Campaign decisions and migration matrix

Classification vocabulary: **ALREADY_COVERED** means the cited test checks
the same assertion at the stated layer; **TRANSFER** requires new assertions
in the named existing scenario; **NEW_FOCUSED_CASE** needs a bounded case in
that fixture; **RESEARCH_ONLY** preserves a distinct research boundary;
**RETIRE** removes only an obsolete assertion/coordination, not its evidence;
**BLOCKED** requires the named decision. Verification for each transfer
requires negative/offline harness tests and separately authorized isolated live
execution with retained source/image provenance, packets, exact receipts,
cleanup and failure-path evidence. No retirement occurs merely by writing
this matrix.

| Original and source | Assertion / relevance and destination | Classification, missing work and retirement condition |
|---|---|---|
| R4 `CrossDomain.case`, `cross_domain.py:210-395` | Both FRR and Remote2 GoBGP: single RT positive, wrong/dual RT peer rejected views and legitimate control; reachable but unauthorized VTEP creates no desired/kernel/OVS state and leaves exact matching foreign FDB/neighbor; precise source encoding, UUID/incarnation drain, unaffected traffic and restored complete observations. Current isolation contract. | **TRANSFER** to `FRRBaseline` / `ThreeDomainBaseline` external policy cases in `external_frr.py` / `external_gobgp.py`, retaining separate fixtures: strict RT filter also drops foreign IPv4 witnesses (`multi_node_acceptance.py:78-80`). Add symmetric cases, negative controls and offline `test_cross_domain.py` gates. R3 is not R4. Retire R4 runner only once all matrix partitions and evidence are verified. |
| R3 `Remote2Restarts.restart` / `drain_recreate`, `remote2_restart.py:133-268` | Projector-only, speaker-only and combined real restarts; attested process identity, empty fresh RIB before re-origination, stable journals/locks/foreign BGP, UUID change iff speaker changes, unaffected and recovered packets, exact drain and new generation. | **RESEARCH_ONLY**: retained documented Remote2 path; `uc06` covers a different Operator boundary. Optional **TRANSFER** into `ThreeDomainBaseline` lifecycle selector and `test_remote2_restart.py`; retain independent 3-case coverage and timing evidence, not merely `RecoveryBaseline.restart_blocker`. Until then R3 runner stays. |
| H1 `FinalDrain.check_barrier`, `.final_withdrawals`, `.finish_drain`, `final_drain.py:23-133,315-410` | A/B/Remote2 exact export/import journals, no pending intent, fresh authoritative observations, RIB/FDB/neighbor/OVS/OVN absence, preserved foreign quarantine/device identities, exact policy tombstones, owners alive and lease held; independent before/after validation, post-drain agent restart without resurrection, then six shutdown events. | **TRANSFER** to a new `ThreeDomainBaseline` focused lifecycle method in `external_gobgp.py`, preserving pure `check_barrier` validator and all six offline negative/interlock tests (`test_final_drain.py:63-180`). New method must independently reread durable evidence and refuse teardown on failure. H1 can be represented as a maintained lifecycle scenario, but not by current `external_cleanup` which stops processes first. Retire wrapper only after independently observed barrier and shutdown ordering pass. |
| F2/F4 `EndpointLifecycle.remote1`, `.lifecycle_remote2`, `.witnesses`, `.cleanup_after_withdrawals`, `endpoint_lifecycle.py:97-172,252-397,455-489` | Remote1 namespace/device identity and importer incarnation; Remote2 generation/UUID/stale-replay; exact negative traffic and unaffected paths; foreign Docker/OVS/NB/FRR/kernel witnesses surround every transition. | **TRANSFER** into `FRRBaseline` and `ThreeDomainBaseline` focused lifecycle methods plus their test modules. Current foreign switch or per-case receipt alone is not F4. Preserve independent identity checks, preallocation and exact witness-owner cleanup; then conditionally retire R5 runner and its 8 unit methods as a set, only after test migration. |
| `RecoveryBaseline` action dispatch, `external_recovery.py:74-132,705-775` | Real A/B agent recovery and LSP replacement, stale replay and no-transit; selected component tests plus separate image/source hashes. Dynamic current caller and base of R3/R4/H1. | **RESEARCH_ONLY** pending consolidation; no file retirement while `EVPN_EXTERNAL_RECOVERY=1` or subclass callers exist. Transfer missing partitions and preserve every distinct safety test, especially `test_external_recovery.py:14-105`. |
| `multi_node_acceptance.run/validate`, `multi_node_acceptance.py:17-106` | Sequential isolated R4, R3 and H1; all case results and scoped cleanup; equal source/binary digests, independently reread barrier and post-accept shutdown timestamps. Aggregate historical milestone label is not a functional product guarantee. | **RETIRE** historical aggregate after research acceptance policy decision, while **TRANSFER** provenance, failure propagation, non-promotion and cleanup interlock to maintained scenario orchestration. Keep distinct policy configurations. Source/image evidence already recorded is not a requirement to keep old executor. |

Campaign runner details: R4's `CrossDomain` inherits `Remote2Restarts`, which
inherits `RecoveryBaseline`, then `ThreeDomainBaseline` → `FRRBaseline` →
`geneve_baseline.Baseline`; R5 `EndpointLifecycle` inherits R4 and H1
`FinalDrain` inherits R5. The R4 command does **not** call R3 `restart`; it
shares its fixture and helper methods (`cross_domain.py:118-151,397-447`).
`multi_node_acceptance.py` separately invokes all three with new evidence
directories and a shared `containerlab.exclusive()` lease; a failed suite
blocks aggregate promotion. `FinalDrain.inputs` hashes all Python E2E sources
(`final_drain.py:148-157`); base input code builds/records binaries and pins
image identities (`external_frr.py:44-83`, `external_recovery.py:89-112`).
These old source and image constraints must not be blindly converted into
claims that historical campaigns run on HEAD.

## Historical Go assertion migration

All entries below are **conditional retirement of the old declaration**, not
implemented migrations. Source ranges and individual assertions are detailed
in EVPN-REVIEW-004. Destinations marked planned identify methods/files where
the missing case should be implemented, not an existing passing test.

| Original / source | Original assertions → destination and relevance | Classification / missing work |
|---|---|---|
| I11b `TestI11bRealPodLifecycleToGoBGP`, `i11b_ovn_endpoint_gobgp_e2e_test.go:121-526` | local route, repeat reconcile, delete/LSP/binding absence → `standalone_export_smoke` and `FRRBaseline.export/local_withdraw`; stale plan → `TestRouteReconcilerHandlesRelocationAndStaleIncarnation` (`type2_test.go:133-157`). | **ALREADY_COVERED** for the listed bounded assertions at their layers; **TRANSFER** remote-chassis, disabled network and unbound negatives into `OperatorInventoryType2.test_endpoints` / `inventory_trust_cases.py`, plus actual stale authorization replay in existing `RecoveryBaseline.local_replacements`. Require owner identities, no route/receipt/mutation and positive control, not a mock alone. |
| I11c mobility `TestI11cMobilityAcrossNodes`, `i11c_mobility_e2e_test.go:100-439` | real same MAC/IP A→B, exclusive next hop, old observer cannot remove B; ordered in-memory plan → `type2_test.go:133-157`; two independent chassis → `standalone_multichassis`. | **BLOCKED** whether real controlled relocation is a research objective. If yes, **NEW_FOCUSED_CASE** in `standalone-multichassis-test.sh:standalone_multichassis` (or inventory fixture if CNI is required), assert old withdrawal/new sole VTEP and old observer; never call same-node replacement equivalent or claim zero loss. If no, retire live move only with explicit decision; preserve ordering unit. |
| I11c recovery `TestI11cRecoveryRestartAndOutage`, `i11c_recovery_e2e_test.go:106-454` | verified adoption/fail-closed and process restart → `uc06` / H053; A disappears and B appears while GoBGP unavailable, then only B; final withdrawal. | **TRANSFER** B creation during outage to `inventory_trust_cases.endpoint_outage` (`:16-62`) and H053. Existing H053 creates B only after recovery. Assert old UUID/route absent, B unique and exact survivor after recovery. API H054 is not a substitute. |
| I12 `TestGoBGPFRRType2Interop`, `i12_gobgp_frr_e2e_test.go:418-563` | both directions, actual type/MAC/IP/VNI/RT and withdrawal → `FRRBaseline.export`, `.import_route`, `.local_withdraw`, `.remote_withdraw` (`external_frr.py:382-452,570-607`). | **ALREADY_COVERED** for exact exchange and withdrawal at cited live boundaries; **TRANSFER** FRR source bridge-IP remove/re-add with established session and exact route restored to `FRRBaseline.remote_withdraw` / a new recreation phase. No assertion is claimed for historical log-only RD/next-hop. |
| I2A `TestGoBGPFRRType2VXLANDataPlaneInterop`, `i12_gobgp_frr_e2e_test.go:565-632` | route-driven FRR FDB MAC/VTEP and route withdrawal; no packet assertion. | **TRANSFER** exact tuple match to `FRRBaseline.import_route/local_withdraw` (`external_frr.py:449-455,570-590`): current FRR FDB presence is string-based, not exact VTEP. Check tuple and its absence with decoded JSON. |
| I2A1 `TestGoBGPFRRType2VXLANPacketForwarding`, `i12_gobgp_frr_e2e_test.go:634-783` | Linux-only namespace ping with manually seeded FDB/neighbor; tunnel VNI/port/remote and route withdrawal. | **ALREADY_COVERED** for bidirectional attributed OVN/FRR packets by `FRRBaseline.forwarding` (`external_frr.py:516-535`); **TRANSFER** exact tunnel tuple and relevant route removal to `forwarding/local_withdraw`. **RETIRE** separate hand-programmed Linux-only topology/setup as a product acceptance contract: static configuration does not show dynamic EVPN programming. This does not retire the separate backend contract in the next row. |
| I2A3 `TestGoBGPFRRType2Lifecycle`, `i12_gobgp_frr_e2e_test.go:785-929` | add, withdraw/reannounce, duplicate count and session recovery with explicit AddPath. | **TRANSFER** count=1 after duplicate and explicit reannouncement after session restoration into `FRRBaseline` route lifecycle; `OperatorInventoryType2.run_inventory_recovery_gaps` covers actual speaker and BGP recovery separately (`operator_secondary_cni.py:3572-3664`). **RETIRE** unconditional skipped `mac_mobility` subtest (`i12:926-928`): it asserts nothing; retain the uncovered dual-VTEP limitation in documentation. |
| I2A2 `TestGoBGPFRRType2VXLANRouteImport`, `i12_gobgp_frr_e2e_test.go:931-1129` | legacy `LinuxVXLANBackend` MAC and zero-MAC flood entry add/delete/re-add and packet paths; implementation remains exported production Go (`route_importer.go:149-171`), though tracked construction found only in this test. | **BLOCKED** product owner must decide if this public direct host backend is supported or retained for research. If retained, **NEW_FOCUSED_CASE** in `pkg/evpn/route_importer_test.go` plus isolated real-kernel integration case verifying exact MAC/flood add/delete/re-add and foreign preservation; injectable/unit coverage alone is not real FDB. If retired, change production support only under separate authorization; never count a test deletion as evidence that backend is unused externally. Owned-Netlink is a different contract. |
| I2B2 `TestGoBGPFRRType2OVNNetlinkImport`, `i2b2_gobgp_ovn_evpn_import_e2e_test.go:19-253` | exact remote import/withdraw FDB, neighbor, VNI and OVS, positive packet then negative UDP signature/counter and re-add. Bare backend rejects apply. | **ALREADY_COVERED** exact owned withdrawal at `FRRBaseline.import_route/remote_withdraw`; **TRANSFER** positive-control capture and identified negative packet/counter after withdrawal, followed by attributed reannouncement into `OperatorInventoryType2` `inventory_probe` / `verify_inventory_forwarding` and an added lifecycle case. Empty capture alone is not negative evidence. |
| I2B3a `TestI2B3aReverseEVPNPathAndVTEPValidation`, `i2b3_bidirectional_e2e_test.go:18-305` | worker chassis/VTEP identity, FRR route/FDB, packet at two underlays and real pod-port TX/ingress; SB encap comparison historically conditional. | **TRANSFER** unconditionally verified SB chassis/encap-to-VTEP and attributed FRR→pod packet plus port counter to `OperatorInventoryType2.collect_ovs_dataplane` / `verify_inventory_forwarding` (`operator_secondary_cni.py:2116-2179,3114-3400`); current `ext-a` FRR case is not the pod. Use exact positive capture control. |
| I2B3b `TestI2B3bBidirectionalEVPNICMP`, `i2b3_bidirectional_e2e_test.go:307-665` | simultaneous bidirectional routes, both FDB/neighbor, 3/3 real pod/FRR requests and replies at underlays. Bare backend rejects apply. | **TRANSFER** simultaneous exact route/owned state and correlated packets into `OperatorInventoryType2.verify_inventory_forwarding`; `FRRBaseline.forwarding` already covers a different synthetic endpoint. Preserve packet attribution, not just ping. |
| I2C0 `TestI2C0OVN2609NativeEVPNARPSuppression`, `i2c0_ovn2609_arp_suppression_e2e_test.go:16-331` | `chk_evpn_arp`, local reply, no matching broadcast, 3/3 bidirectional traffic, exact route/FDB/neighbor withdrawal and no stale proxy reply. Bare backend rejects apply. | **NEW_FOCUSED_CASE** in `OperatorInventoryType2.test_endpoints` via a separately selected ARP case, with `test_operator_secondary_cni.py` harness negatives. Provision owned Netlink using real Node-Agent and FRR, remove/avoid seeded endpoint neighbor for this case only, prove capture active with positive controls, check logical flow and exact ARP signatures on both surfaces, post-withdrawal no reply and all durable receipts. No `I2C0_SKIP_ARP_ASSERTS` or version bypass as qualification; feature/version gate must fail or explicitly skip. |

Historical I11b helper `applyRoutes` is also called by
`pkg/evpn/live_type2_test.go:179`; before removing the I11b file, move that
helper to a shared test helper or eliminate the call with equivalent behavior.
This is not an exclusive historical dependency. The two offline tests
`TestD22dUnsupportedSVIIPv6OverlapFreezesImport` and
`TestD22dNonOverlappingUnsupportedRoutePreservesWorkloadImport` remain:
rename descriptively only and preserve old identifiers in evidence; their
initial-empty/non-overlap partitions are not eliminated by the newer
mixed-state tests (`historical-go-e2e.md`).

## Go retirement and helper dependency chains

| Artifact / direct consumers | Proposed action and condition |
|---|---|
| Seven live files: I11b; two I11c; I12; I2B2; I2B3; I2C0 | **Conditional retire**, 12 declarations and 12 gate checks, after all relevant rows above and decisions are resolved, isolated live verification succeeds, and `applyRoutes` is relocated. Do not repair bare backends. Preserve original names, source revisions and validation records. |
| `i12_topology_discovery_test.go`, `TestResolveFRRNeighborIPPrefersKindNetwork` and `TestResolveGoBGPLocalIPUsesRouteSource`; `resolveFRRNeighborIP` / `resolveGoBGPLocalIP` (`i12:39-123`) | **Conditional retire** both tests and helpers only after I12, I2B2/B3 and I2C0 consumers retire. They test historical topology discovery, not a production contract. |
| `configureFRRNeighbor` → `clearFRRNeighbors` (`i12:125-172`) | Only historical live callers found in scoped Go files; destructive clear of all parseable ASN 64512 neighbors. Eliminate with their consumers; never invoke on shared host. |
| `runCmd`, `mustKubectl`, `waitFor`, reconciliation and FRR helpers across seven files | Cross-file users exist inside the historical chain; `applyRoutes` has the external user above. Enumerate calls again at implementation and move any remaining live dependency before deletion. Fixed host namespaces/links, kind network and direct FDB operations are not safe fixtures. |
| 12 gates in `historical-go-e2e.md` and `I2C0_ALLOW_NON2609`, `I2C0_SKIP_ARP_ASSERTS` | No tracked maintained gate callers established; Go discovery makes the tests statically reachable. Compatibility with external callers unknown. After migration, retire corresponding gate checks/modifiers with release notes and report old IDs. Skip-bypass success is not ARP qualification. |
| `LinuxVXLANBackend` / legacy snapshot importer (`route_importer.go:149-171,308-392`) | Production symbol, not a test helper. The only tracked construction found is I2A2; external Go consumers remain unknown. Retain regression until support decision; no production removal is proposed here. |
| D22d file | Keep file and both tests, rename only with historical traceability. |

## Python runner and fixture dependency chains

| Candidate | Direct callers / dependencies | Proposed disposition and retirement condition |
|---|---|---|
| `multi_node_acceptance.py` | Historical documentation; shell subprocess dispatch of R4/R3/H1; imports H1 validator and coordinator (`:13-19,83-106`). | **Conditional retire** one aggregate runner after policy decision and transfer of provenance/negative promotion and interlocks; no dedicated `test_multi_node_acceptance.py` found. |
| `cross_domain.py` and `test_cross_domain.py` (11 methods) | Aggregate subprocess; `EndpointLifecycle` subclass/import; historical command; uses `tools/e2e/inject` and Remote2. | **Conditional retire** runner and original 11 method declarations after R4 policy and harness negative checks move to maintained FRR/GoBGP test modules and R5/H1 no longer inherit it. Exact RT policy and reachability controls must survive. |
| `endpoint_lifecycle.py` and its test file (8 methods) | Historical direct R5 command; `FinalDrain` subclass and `run(..., fixture_type=...)`; imports R4 and R3 helpers. | **Conditional retire** after F2/F4 witnesses, fail-closed cleanup and associated tests transfer; do not remove inherited capabilities with the CLI. |
| `final_drain.py` and its test file (6 methods) | Aggregate imports `check_barrier`, launches H1; inherits R5. | **Conditional retire** wrapper only after maintained H1 lifecycle and independent validator/test cases transfer. Pure validator may move; losing it is not simplification. |
| `remote2_restart.py` and its test file (4 methods) | Documented live R3; aggregate subprocess; R4 inherits it, R5 imports `foreign_paths`. | **RETAIN RESEARCH** for now. A later consolidation can retire it only with three exact live cases and foreign comparison migrated and documented Remote2 entry revised. |
| `external_recovery.py` and its test file (9 methods) | Dynamic `EVPN_EXTERNAL_RECOVERY` dispatch, R3 and R5 imports, R4 helper imports, H1 inheritance. | **RETAIN RESEARCH**; removing it would break a reachable mode, not just historical aggregation. |
| `containerlab.py`, `geneve_baseline.py`, `external_frr.py`, `external_gobgp.py`, `tools/e2e/remote2/*`, `tools/e2e/inject/*`, packet decoders and image/source manifests | Shared between historical and active experiment paths; `operator_secondary_cni.py:651-674` imports external FRR decoder; dynamic dispatch at `geneve_baseline.py:473-482`. | **KEEP**. No fixture, helper binary, manifest or provisioning path is confirmed exclusive to a retired runner. `inject` may become removable only after searching all remaining callers and replacement tests. |

The five Python test files have 38 top-level methods total: 11+8+9+6+4.
Of these, 25 in the three conditionally retired wrapper test files are
**transfer/reclassify candidates**, not permission to remove negative checks.
The R3 and recovery 13 remain with their current consumers. Test-only matrix
membership assertions may be retired only after the historical coordinator is
retired; tests for validators, fail-closed barriers, actual provenance,
foreign identity and cleanup require destination tests, not deletion by count.

## Retained research scenarios

| Scenario | Retained boundary and entry | Reason / decision |
|---|---|---|
| Remote2 R3 | `remote2_restart.py:186-268`, documented `tools/e2e/remote2/README.md:106-125` | Keep projector-only, speaker-only and combined real restart until an equivalent focused external GoBGP case exists; product Operator restart is a different boundary. |
| External recovery | `EVPN_EXTERNAL_RECOVERY=1` dispatch to `RecoveryBaseline` | Current dynamic consumer and base of the campaign chain; retain A/B ownership, replay and foreign-state contracts during consolidation. |
| R4 policy and H1 drain contracts | `CrossDomain.case`, `FinalDrain.check_barrier` | Retain the assertions, isolated fixtures and failure behavior; their current wrappers are conditional retirement candidates, not permanently required executors. Tier and aggregate acceptance require an explicit decision. |
| Controlled cross-chassis move | `TestI11cMobilityAcrossNodes` | **BLOCKED** pending research-scope decision. If retained, replace the fixture with a focused two-chassis case without asserting zero loss. |
| Direct Linux VXLAN flood import | `LinuxVXLANBackend`, `TestGoBGPFRRType2VXLANRouteImport` | **BLOCKED** pending public backend support decision. Retain regression until the backend contract is explicitly resolved; external users remain unknown. |

## Projection and decisions

Counts are scope-limited and distinguish original source declarations from
net suite reduction. Current baseline is the nine Go files/16 functions/12
gates and six Python modules/38 directly corresponding Python methods above.

| Metric | A: immediately justified, with existing coverage | B: conditional after implementation, verification and decisions |
|---|---|---|
| Go test files | 0 removed | Up to **8 of 9**: seven live files plus topology helper test file; D22d remains. Relocate `applyRoutes`; destination tests may add files. |
| Go top-level tests | 0 removed | Up to **14 of 16** old declarations: 12 live plus two helper tests; D22d remains. New focused/unit tests reduce net savings; unknown until implemented. |
| Historical live gates | 0 removed | Up to **12 of 12** after complete mapping, product decisions and compatibility notice; experimental selectors may replace them. |
| Python runner modules | 0 removed | Up to **4 of 6**: aggregate, R4, R5, H1; R3 and `external_recovery.py` retained. Count assumes moving inherited functionality, not deleting it. |
| Python test methods | 0 removed | Up to **25 of 38 original declarations** migrate/reclassify with those three test files; safety assertions need replacement tests, so **net method reduction unknown**. |
| Test-only helpers / fixtures | 0 removed | **2 named topology discovery helpers** and their two tests conditional on all consumers disappearing. No count for other helpers, fixtures, binaries or manifests until their complete caller chain is retired. `applyRoutes` moves, not a reduction. |
| Independently maintained provisioning paths | 0 removed | No numerical net reduction justified: the aggregate's three isolated invocations can use a common lifecycle fixture, but strict-RT and foreign-BGP-witness policies still require independent configurations and implementation does not exist. |
| Unconditional skipped Go subtests | **1** `TestGoBGPFRRType2Lifecycle/mac_mobility` may be removed with documented missing-coverage note; no top-level count change. | Included within parent retirement; do not double count. |

| Decision | Consequence |
|---|---|
| Is controlled delete/recreate of one MAC/IP across two chassis an explicit research goal? | Yes: build focused two-chassis case and retain single-VTEP skip limitation; no: document retirement of the experiment. No zero-loss mobility claim. |
| Is the exported direct `LinuxVXLANBackend` a supported or retained research API? | If yes, preserve/add live flood-FDB regression independently; if no, product deprecation/removal is a separate authorized change, with external-consumer risk. |
| Must the historical aggregate's full milestone manifest remain executable? | If yes retain coordinator or a compatible research entry point. If no, retire after transferring safety/provenance and preserve Git/history. |
| Which maintained tier runs R4 policy, R3 Remote2 and H1 drain? | Decide release vs explicitly opt-in research; none is silently replaced by another or by mocked tests. |
| Compatibility for the 12 old environment gates and test selectors? | Record external-consumer uncertainty; announce/bridge or retire them after verified migration. |

Historical source (`38f0821`, `2549c1c`, and Git history) and validation records
provide traceability, not a reproducible environment or proof of a particular
gate result. Retain original evidence unchanged. A future reproducibility claim
needs the exact source revision, image identities, fixture and run evidence.
