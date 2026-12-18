# EVPN-REVIEW-004: historical Go E2E and direct dependencies

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Focused audit complete; overall Phase A remains incomplete.** This is a
source-level assessment, not live qualification and not permission to change
tests. All nine requested files and all 16 top-level test bodies were examined.
The 12 live tests were skipped in the accepted baseline; the four offline
tests passed. The counts below are declarations, not subtests.

## Result and projections

| Metric | Before | Confirmed after this audit | Conditional cleanup proposal |
|---|---:|---:|---:|
| Scoped files | 9 | 9 | 9 if rewrites remain in place; otherwise undecided |
| Top-level tests | 16 | 16 | 16 if one-for-one rewrites and renames |
| Live opt-in gates | 12 | 12 | 0–12 after verified replacement and compatibility decision |
| Confirmed removal candidates | 0 | 0 | 0 |
| Merge candidates | 0 | 0 | 0 |
| Rename candidates | 2 | 0 implemented | 2 D22d tests |
| Rewrite candidates | 12 | 0 implemented | 12 live tests |
| Retained declarations | 16 | 16 | 16 in the one-for-one scenario |
| Experimental live contracts | 12 | 12 | 12 proposed; release-gate status is separate |
| Blocked classifications | 0 | 0 | 0 |

`REWRITE` means retain the **contract**, not certify the old runner. It is
a proposed change, contingent on an exact assertion map and safe fixture; it
does not imply a file or test reduction. `RENAME` is also conditional on caller
compatibility. The experimental count is a tier overlay, not an additional
disposition. There are additionally two I2C0 modifiers, not live opt-in gates.
No proposed merge requires an assertion-preservation mapping because none is
claimed; narrow unit overlaps below do not justify merging live cases.

## Gates, provisioning and direct dependencies

Tracked search for the 12 gate strings found their test-file checks and skip
messages, not maintained scripts or documentation invoking those strings.
Go test discovery provides a **static** entry point, e.g.
`I11B_E2E=1 go test ./pkg/evpn -run '^TestI11bRealPodLifecycleToGoBGP$'`;
this is an inferred command, not a documented provisioning procedure. Each
other live row below has the analogous gate and exact function selector. No
current documented command was found that constructs the historical fixture
and invokes any of these gates. Unknown external callers remain a compatibility
risk, not an impossibility proof. Actual live execution was not attempted.

| Gate | Direct test / topology and provisioning status |
|---|---|
| `I11B_E2E` | `TestI11bRealPodLifecycleToGoBGP`: pre-existing kind/Multus/CNI, two chassis, `ovn-system` central and control-plane OVS pods; embedded GoBGP servers. No tracked gate runner. |
| `I11C_E2E` | `TestI11cMobilityAcrossNodes`: same kind/OVN/CNI setup, control-plane plus worker and three embedded GoBGP servers. No tracked gate runner. |
| `I11C_RECOVERY_E2E` | `TestI11cRecoveryRestartAndOutage`: kind/OVN/CNI and two embedded GoBGP servers, not an actual Node-Agent process restart. No tracked gate runner. |
| `I12_E2E` | `TestGoBGPFRRType2Interop`: pre-existing Docker FRR, BGP 64512 and `br1000`/`vxlan1000`; embedded GoBGP, `vtysh`, `ip`, `bridge`. |
| `I2A_E2E` | `TestGoBGPFRRType2VXLANDataPlaneInterop`: same FRR plus route-driven FRR FDB. |
| `I2A1_E2E` | `TestGoBGPFRRType2VXLANPacketForwarding`: same plus host `ip netns`, veth/VXLAN, ping and passwordless `sudo -n`; installs static forwarding entries. |
| `I2A2_E2E` | `TestGoBGPFRRType2VXLANRouteImport`: same privileged host fixture and legacy Linux VXLAN backend/flood entry; not verified owned-Netlink importer. |
| `I2A3_E2E` | `TestGoBGPFRRType2Lifecycle`: same FRR and route/FDB fixture; `mac_mobility` subtest unconditionally skips because single VTEP cannot model a move. |
| `I2B2_E2E` | `TestGoBGPFRRType2OVNNetlinkImport`: kind/Multus, OVN native EVPN dynamic-routing fields, FRR bridge/VXLAN, `tcpdump`, `nping`, OVS table 87 and legacy unconfigured backend. Static incompatibility below. |
| `I2B3_E2E` | `TestI2B3aReverseEVPNPathAndVTEPValidation`: same topology, endpoint raw socket sender, `tcpdump`, OVS counters and SB chassis/encap. No maintained gate runner. |
| `I2B3B_E2E` | `TestI2B3bBidirectionalEVPNICMP`: same topology plus FRR endpoint namespace; legacy unconfigured backend. Static incompatibility below. |
| `I2C0_E2E` | `TestI2C0OVN2609NativeEVPNARPSuppression`: same fixture, `arping`, `tcpdump`, native `chk_evpn_arp` logical flow; legacy unconfigured backend. Default explicitly requires `ovn-controller 26.09.0`. |

All 12 checks are in their respective test bodies; see the individual anchors
below. `KUBECTL_CONTEXT`, `OVN_NAMESPACE`, per-case node overrides and
`FRR_CONTAINER`, `FRR_NEIGHBOR_IP`, `FRR_VTEP_IP`, `GOBGP_LOCAL_IP` are
configuration, not top-level opt-in gates (`i11b:121-143`, `i12:20-123`).
`I2C0_ALLOW_NON2609=1` bypasses the version check (`i2c0:46-53`);
`I2C0_SKIP_ARP_ASSERTS=1` disables positive ARP reply and suppression
assertions (`i2c0:286-299`) and must not be interpreted as ARP qualification.
The post-withdrawal no-stale-reply assertion remains active.

**Important static incompatibility:** B2, B3b and C0 instantiate
`&OVNNetlinkBackend{...}` without an owned backend (`i2b2:109-130`,
`i2b3:522-535`, `i2c0:242-256`). `ownedApply` rejects a nil `owned` state
(`pkg/evpn/owned_netlink.go:770-774`) and requires validated proof and route
incarnation (`:748-767`). Consequently, once a matching import is applied,
these paths cannot satisfy their asserted import; an empty initial snapshot
can delay the failure. This is source-level evidence, not a live result. The
historical `NewRemoteType2ImporterFromSnapshot` applies its validator output
directly (`pkg/evpn/route_importer.go:313-392`), whereas current owned import
requires explicit proof and ownership configuration. I2A2 instead uses
`LinuxVXLANBackend`, which directly modifies FDB/flood state (`route_importer.go:
149-171`): its historical forwarding experiment is not an owned-state test.

The shared helper `configureFRRNeighbor` calls `clearFRRNeighbors`, which
removes every parseable neighbor from FRR ASN 64512 (`i12:125-172`).
Several tests delete fixed namespace/link names before setup and cleanup.
The fixture must therefore be isolated; its current reachability does not make
it safe on a shared host. Historical defaults assume `kind-kind0`, specific
pod labels/containers, `br1000`, `vxlan1000`, `eth1` and `172.19.0.x`
(`i11b:127-175`, `i12:20-123`, `i2b2:25-45`). These are not shown to be
constructed by a maintained entry point.

The module pins Go 1.27.3 and GoBGP v4.7.0 (`go.mod:3,10`); historical tests
use that embedded library, not independently pinned `gobgpd`. Except C0's
exact OVN check, the tests do not enforce numeric OVN, OVS or FRR versions;
they require the specific commands, EVPN AFI/SAFI, Linux VXLAN/FDB and native
OVN features shown in their bodies. The current Operator interop helper pins
FRR 10.7.1 (`tools/lib/cni-evpn-frr-interop-test.sh:4-5`) and the current
acceptance guide specifies OVN 26.09.0 (`TESTING_GUIDE.md:103-110`): neither
pin proves compatibility with the historical fixture. Current documented
replacement entry points are `TESTING_GUIDE.md:142-170`; their independent
fixture is not a gate invocation for these tests.

## Per-test decisions and assertion mapping

References below are relative to the repository root. Unless stated otherwise,
**verification** for each rewrite is: first produce an assertion-by-assertion
mapping, preserve all still-relevant negative cases and add owned, isolated
fixtures; then run the mapped offline tests and, only under separate
authorization, the corresponding live scenario in a disposable guest. Live
compatibility and external invocation remain unverified. RIB checks, packet
checks and mocked unit checks are not interchangeable.

### I11b: local endpoint lifecycle

**`pkg/evpn/i11b_ovn_endpoint_gobgp_e2e_test.go:121` —
`TestI11bRealPodLifecycleToGoBGP`: REWRITE (experimental).** A real
three-pod/two-chassis Multus setup feeds `OVNCtlSource`,
`OVNEndpointObserver`, `RouteReconciler` and two in-process GoBGP speakers.
It requires local-only desired state and route presence, excludes remote
chassis, disabled network and an unbound orphan, checks repeat reconciliation,
then verifies route, LSP and binding disappearance; an in-memory stale
incarnation plans withdraw then advertise (`:299-526`). The observed route
attributes are logged, not all independently asserted.

Current partial coverage: `standalone_export_smoke`
(`tools/lib/standalone-export-smoke-test.sh:469-560`) uses a real CNI pod and
actual agent; `ExternalFRR.export` and `.local_withdraw`
(`tools/e2e/external_frr.py:382-413,570-591`) check stronger exact route,
receipt and retirement. `TestRouteReconcilerHandlesRelocationAndStaleIncarnation`
(`pkg/evpn/type2_test.go:133-157`) covers the in-memory ordering. Neither
reference establishes all three old negative fixtures in one live topology.
Rewrite them against current authorization/ownership with separately verified
negative cases; the stale unit fragment must not be confused with an actual
stale delete. Risk: dropping remote/disabled/unbound partitions.

### I11c: controlled move and recovery

**`pkg/evpn/i11c_mobility_e2e_test.go:100` —
`TestI11cMobilityAcrossNodes`: REWRITE (experimental).** A single pod is
deleted and recreated with the same MAC/IP across two real SB chassis; two
manual observers export to a third in-process GoBGP peer. Assertions require
old route absence, exclusively old then new VTEP, post-move type/RD/MAC/IP/VNI,
three old-observer reconciliations that leave the new next hop, and an
in-memory withdraw-before-advertise plan (`:282-439`). It does **not** prove
seamless mobility or inject a real stale delete.

`standalone_multichassis` (`tools/lib/standalone-multichassis-test.sh:276-315`)
checks two chassis, exact receipts, packet paths and agent restart but does not
perform this same endpoint move. `ExternalRecovery.local_replacements`
(`tools/e2e/external_recovery.py:705-775`) rejects stale generations and
checks new UUID on each side, not a cross-chassis pod move.
`TestRouteReconcilerHandlesRelocationAndStaleIncarnation` checks only an
in-memory plan. Preserve move and stale-observer assertions in a safer
fixture. Risk: mistaking same-node replacement for relocation.

**`pkg/evpn/i11c_recovery_e2e_test.go:106` —
`TestI11cRecoveryRestartAndOutage`: REWRITE (experimental).** Real CNI pod
observation plus embedded advertiser/receiver: one path after reconciler
resync, either verified adoption without duplicate changes **or** fail-closed
unverified writes; on GoBGP stop the peer loses the route, restart republishes
it; pod A is deleted and B created during BGP outage, recovery leaves only B,
and final delete withdraws B (`:276-454`). The initial reconciler restart is
in-process, not a process crash or persisted journal test.

Current Operator agent/speaker restart procedures
(`docs/testing/lifecycle-scenarios.md:34-54`) check attested process identity
and durable UUIDs, a stronger but different process boundary.
`TestExportRecoveryCrashBoundaries` and `TestExportRecoverySIGKILL`
(`pkg/evpn/export_recovery_test.go:44,312`) cover crash mechanics. No cited
replacement demonstrates the identical pod A-to-B outage sequence. Preserve
that partition; risk: conflating speaker outage with Kubernetes API outage.

### I12 / I2A: FRR and Linux VXLAN

**`pkg/evpn/i12_gobgp_frr_e2e_test.go:418` —
`TestGoBGPFRRType2Interop`: REWRITE (experimental).** `GoBGP_to_FRR` checks
session, GoBGP-generated Type-2 MAC/IP and RD presence then route withdrawal.
`FRR_to_GoBGP` checks route type, MAC, IP, VNI and RT, FRR removal, session
still established and reappearance (`:418-563`). It logs RD and next hop in
the second direction without checking both. Current `ExternalFRR.export`
and `.import_route` (`tools/e2e/external_frr.py:382-452`) provide real FRR
peering and stronger route/owned-receipt checks; `.local_withdraw` and
`.remote_withdraw` (`:570-607`) cover both retirements but do not by
themselves establish the historical FRR bridge-IP re-add sequence. Rewrite
using an isolated FRR peer and retain both directions. Risk: accidental loss
of restoration or control-plane-only interoperability coverage.

**Same file `:565` — `TestGoBGPFRRType2VXLANDataPlaneInterop`:
REWRITE (experimental).** Advertises Type-2 then checks FRR RIB and
MAC-to-VTEP FDB install; withdrawal removes both (`:565-632`). Despite its
name it sends no packet. `ExternalFRR.export`, `.import_route` and
`.local_withdraw` (`external_frr.py:382-455,570-591`) cover route, FDB and
exact ownership more strongly in a different fixture. Preserve explicit
MAC/VTEP matching, not just string presence. Risk: overclaiming dataplane.

**Same file `:634` — `TestGoBGPFRRType2VXLANPacketForwarding`:
REWRITE (experimental).** Host namespace and FRR bridge exchange pings in
both directions; it checks tunnel VNI/port/remote, FRR learned and static FDB,
and route withdrawal (`:634-783`). The test explicitly seeds permanent FDB
and neighbor entries; its trace file is logged if available, not asserted.
It therefore proves this manually programmed packet topology, not automatic
route-driven forwarding. `ExternalFRR.forwarding` (`external_frr.py:516-535`)
checks bidirectional packets and decoded captures with owned import/export,
but its endpoint neighbor bootstrap differs. Preserve explicit static-versus-
dynamic distinction if retaining the Linux-only experiment. Risk: misleading
claims that EVPN alone programmed all forwarding.

**Same file `:785` — `TestGoBGPFRRType2Lifecycle`:
REWRITE (experimental).** `announce`, `withdraw_and_reannounce`,
`duplicate_advertisement` and `session_recovery` check FRR route/FDB and
count. Session recovery explicitly calls AddPath again, so it is not automatic
replay. `mac_mobility` is an unconditional skip and asserts nothing
(`:872-929`). `ExternalFRR` covers exact retirements, while
`ExternalRecovery.restart_speaker` (`external_recovery.py:576-615`) concerns
an attested external speaker; neither by itself proves this exact FRR
duplicate-count and explicit reannouncement sequence. Preserve those inputs
or explicitly retire the Linux/FRR micro-scenario with replacement evidence.
Risk: treating the skipped mobility case as covered.

**Same file `:931` — `TestGoBGPFRRType2VXLANRouteImport`:
REWRITE (experimental).** Real FRR route next hop is checked; host Linux
namespace uses the legacy importer, and the zero-MAC flood entry appears,
disappears on FRR route deletion and returns on re-advertisement; pings are
checked in both directions initially and host-to-FRR after restoration
(`:1004-1129`). Current `ExternalFRR.import_route` / `.remote_withdraw`
(`external_frr.py:415-452,593-607`) check exact owned FDB/neighbor receipts
and removal, while `EndpointLifecycle.remote1`
(`tools/e2e/endpoint_lifecycle.py:280-332`) checks endpoint recreation and
new incarnation. Neither explicitly checks that old zero-MAC flood entry
contract on a host `LinuxVXLANBackend`; decide whether that legacy backend
remains a supported experiment before transferring that assertion. Risk:
raw flood-FDB semantics and ownership are distinct.

### Historical topology helper tests

**`pkg/evpn/i12_topology_discovery_test.go:17` —
`TestResolveFRRNeighborIPPrefersKindNetwork`: KEEP.** Mock `docker` output
contains bridge, kind and default networks; it checks preference for `kind`
(`:17-28`) in `resolveFRRNeighborIP` (`i12_gobgp_frr_e2e_test.go:39-77`).
This only protects the legacy helper and is retained while its callers
remain; it is not a product networking assertion. No current replacement is
claimed. Verification: offline targeted test; on retiring every helper caller,
reassess both helper and test together. Risk: preserving test-only tooling
after removal of its live consumers.

**Same file `:31` — `TestResolveGoBGPLocalIPUsesRouteSource`: KEEP.** Mock
`ip route get` checks exact destination and selects `src`
(`:31-43`, helper `i12_gobgp_frr_e2e_test.go:98-123`). Same dependency,
verification and retirement condition as above; no assertion that fallback
or production peer selection is correct.

### I2B: OVN/FRR packet paths

**`pkg/evpn/i2b2_gobgp_ovn_evpn_import_e2e_test.go:19` —
`TestGoBGPFRRType2OVNNetlinkImport`: REWRITE (experimental).** Intended
FRR route → GoBGP snapshot → OVN worker FDB/neighbor/cache, then a UDP
probe increases table-87 counter and produces VNI 1000 capture; after
withdrawal FDB/neighbor disappear, counter does not increase and the exact
withdrawn probe signature is absent; re-add captures VNI traffic
(`:90-159,205-253`). The last check is VNI presence, not a fully decoded
restored packet. The current bare backend prevents the intended apply as
explained above.

`ExternalFRR.import_route`/`.remote_withdraw` (`external_frr.py:415-452,
593-607`) check stronger owned FDB/neighbor, receipts and absence of OVS
remote-MAC flow; `EndpointLifecycle.source_absent` (`endpoint_lifecycle.py:
252-270`) checks negative ping, but does not assert the identical UDP
signature and table-87 counter. Preserve a matching negative probe and
re-advertisement with exact packet attribution. Risk: empty capture can make
a negative signature check appear satisfied.

**`pkg/evpn/i2b3_bidirectional_e2e_test.go:18` —
`TestI2B3aReverseEVPNPathAndVTEPValidation`: REWRITE (experimental).**
Reads OVS system ID, encap IP and SB chassis; compares SB Encap IP only if
nonempty; manually observes and exports a real pod, checks FRR route/RT/VTEP
and FDB, then sends one raw frame from FRR and asserts source, both underlay
VNI captures, br-int pod-port TX increase and pod ingress (`:46-74,191-305`).
`ExternalFRR.export`/`.forwarding` (`external_frr.py:382-413,516-535`)
check route provenance and decoded bidirectional packets, but `ext-a` is not
the same Multus pod/raw-frame path. `isolated_secondary_cni.py:290-345`
checks a different Geneve path. Preserve pod ingress and counter assertions;
risk: loose capture matching and optional SB encap comparison.

**Same file `:307` — `TestI2B3bBidirectionalEVPNICMP`:
REWRITE (experimental).** Intended simultaneous pod export/FRR import checks
both FDBs, neighbor, VTEPs and FRR route; sends 3/3 ICMP each way and asserts
endpoint request/reply and both underlay VNI captures (`:492-665`). Trace
and several diagnostic capture dumps are logged, not pass predicates. Its
unconfigured owned backend statically blocks intended import.
`TESTING_GUIDE.md:154-159` and
`tools/lib/cni-evpn-frr-interop-test.sh` supply a current pod/FRR profile;
`ExternalFRR.forwarding` checks decoded bidirectional external packets.
Neither citation proves every historical simultaneous state assertion on the
same production path without further mapping. Risk: generic ping alone is
not packet attribution.

### I2C: version-specific ARP

**`pkg/evpn/i2c0_ovn2609_arp_suppression_e2e_test.go:16` —
`TestI2C0OVN2609NativeEVPNARPSuppression`: REWRITE (experimental).**
Requires OVN 26.09.0 unless bypassed; sets up an FRR workload and OVN pod,
intends to import the remote route, asserts `chk_evpn_arp`, local ARP reply,
no matching remote/underlay broadcast, both-direction 3-reply ping, then
route/FDB/neighbor removal and no stale proxy reply (`:46-53,242-331`).
Diagnostics `i2c2SinglePacketLocalization` and `i2c5ABMatrixInvestigation`
run only on failed pod ping (`:303-305,333-659`) and are not separate pass
assertions. The bare backend blocks intended apply as above.

Current bidirectional external connectivity (`external_frr.py:516-535`)
uses explicit endpoint neighbor bootstrap (`:449-452`) and is not equivalent
to ARP suppression. No cited current scenario asserts both broadcast absence
and post-withdrawal no-proxy behavior. Preserve both in a version-feature
qualified fixture without either bypass. Risk: false confidence from a
successful ping, a disabled assertion, or incomplete capture.

### D22d: unsupported SVI conflicts

**`pkg/evpn/remote_type2_d22d_test.go:28` —
`TestD22dUnsupportedSVIIPv6OverlapFreezesImport`: RENAME.** Fake complete
RIB contains workload, overlapping SVI IPv4 and unsupported same-MAC IPv6;
requires conflict error, non-authoritative empty snapshot with exact issue
reason, zero kernel mutations and zero receipts (`:28-50`).
`TestReadOnlyType2MixedConflictsFreezeOwnedState`
(`pkg/evpn/remote_type2_mixed_test.go:100-132`) uses already-applied
MAC-only/MAC-IP state and checks link-local/IPv6 conflict, non-authoritative
state and unchanged receipts; stronger for preexisting state but not the same
initial-empty SVI fixture or exact reason. Keep the specific initial-state
partition. Rename to describe unsupported overlapping SVI without changing
the assertion; run both focused offline tests. Risk: losing both initial and
preexisting-state partitions.

**Same file `:53` —
`TestD22dNonOverlappingUnsupportedRoutePreservesWorkloadImport`: RENAME.**
One workload's MAC/IP and MAC-only routes plus a non-overlapping unsupported
IPv6 SVI must yield one endpoint, exact IP, two route references and one
unsupported issue (`:53-73`). `TestReadOnlyType2ImporterMergesMACOnlyAndMACIP`
(`pkg/evpn/remote_type2_test.go:300-343`) checks both orders but has no
independent unsupported route. Keep the combination; rename function while
preserving traceability and run both offline tests. Risk: unexpected
quarantine suppressing otherwise valid workload state.

## Provenance and disposition boundary

Original milestone identifiers and source remain in Git. For example
`git log` identifies initial source revision `38f0821` and later I2C0 source
revision `2549c1c`; those source revisions alone are not evidence of a
particular successful run. `docs/internal/validation-history/release-evidence.md`
and `external-evpn-fabric.md` record later, differently scoped evidence; no
tracked current documentation was found that supplies per-gate historical
commands or proves a result for each scoped test. Historical source, existing
records and Git can preserve provenance **if** an experiment is later retired;
they do not independently reproduce its unrecorded infrastructure. No
historical executable infrastructure is retained solely because a record
exists. Exact fixture revision, image identity and evidence would be required
for reproducibility claims.
