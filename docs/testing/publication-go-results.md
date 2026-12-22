# Publication candidate: Go verification and remaining scope

This record closes the bounded supplemental test campaign by maintainer
decision (2026-12-18). The candidate was tested before publication of v0.2.0 and was not a
production qualification. The historical campaign labels below identify
the original evidence, not current workflow names. The evidence applies to
the **exact tested tree**, not to an arbitrary later revision.

## Source and evidence identity

- Tested publication candidate tree: `5b33cccf362020990d1a934311517c4cd85a9358`.
- Offline source archive SHA256: `9ffe364f45b09fb5dce3022a29bedf9f4ed3aa4fe1b685407560c1771f5a7304`.
- Base closure commit: `b6f41c5d16c6fd5add7860cf5b5605aa217c17d5`.
  RELEASE-001 publication preparation and RELEASE-002.1 readiness
  regression correction form the tested candidate; production readiness
  logic was not changed by the latter. See [the earlier finding](../known-issues/engineering-findings.md#release-002-r4-gobgp-readiness-test).
- Go toolchain: Go 1.27.3, linux/amd64; module verification passed before
  and after the isolated run, with unchanged tracked module inputs.
  The cache preparation used 308 additional checksums in scratch only.
- Separately **live-qualified** source: `078bf472f19f9c7f6ea797e62b50525181267096`,
  with [43/43 V2 contract instances](functional-qualification-results.md) and
  [reviewed log correlation](functional-qualification-log-map.md). The publication
  candidate has not undergone another live profile run.

## Accepted results

| Scope | Recorded result |
|---|---|
| RELEASE-0022 isolated full Go invocation | 992 PASS, 224 SKIP, 0 FAIL test events; 23 package PASS, 8 package SKIP; exit zero |
| RELEASE-0022 focused readiness regression | 16/16 expected PASS events; not added to the full-suite count |
| RELEASE-0022 product builds | 7/7 PASS |
| RELEASE-0032 R2 plus focused R3 | 171/171 selected original skip events, 96/96 top-level functions PASS |
| RELEASE-0033A KERNEL_EVPN | 22/22 selected original skip events, 6/6 top-level functions PASS |
| RELEASE-0033A/B KERNEL_VETH and MOUNT_CNI | 3 BLOCKED before test start; no test verdict generated |

The same 1,216 original terminal test-event keys are reconciled below.
A parent test and its subtest are distinct event keys; this is **not**
code/branch coverage or a count of independent test functions. Supplemental
PASS events only replace their exact original SKIP keys in this accounting.
Raw Go JSON is unchanged. Extra parent or focused pass events are not added
to the denominator.

| Disposition of original events after review | Count |
|---|---:|
| PASS (992 + 171 + 22) | 1185 |
| BLOCKED (original SKIP; no execution) | 3 |
| DEFERRED (original SKIP) | 28 |
| Unresolved FAIL among executed selected keys | 0 |
| **Original total** | **1216** |

193 of the original 224 skipped events have an accepted subsequent PASS.
The prior RELEASE-002 R4 readiness failure and RELEASE-0032 R2 ancestry
failure remain in the private evidence; the former was resolved by the
test correction plus the isolated candidate run, the latter by the focused
same-binary R3 run with a persistent parent. The earlier failed preparation
and sandbox gates are not product test failures. Do not call the combined
campaign a clean all-tests-pass run.

## Remaining privileged tests

The three entries below remain original SKIP and are classified BLOCKED,
not FAIL or PASS. All are in `pkg/nodeagent`.

| Function | Required fixture | Disposition |
|---|---|---|
| `TestLinuxVethBackendLifecycle_Privileged` | Real named network namespace and veth lifecycle | BLOCKED |
| `TestLinuxVethBackendRestart_Privileged` | Real veth adoption and foreign-owner refusal after restart | BLOCKED |
| `TestCNICallerCreationChain` | Real isolated mount namespace, chroot, process ancestry and namespace descriptor | BLOCKED |

RELEASE-0033A reached the confined runtime gate but AppArmor rejected
mount propagation. RELEASE-0033B used temporary scoped enforcing profiles
and additional syscall confinement, with negative mount probes, yet the
necessary namespace bind mounts were denied before the test binaries
started. The later read-only kernel audit reported `failed srcname match`
and `srcname="/"` for both network-namespace bind operations. The
ordinary proc bind was not the reported positive failure. A source-name
rule for the root path would extend the reviewed permission boundary;
no broader rule was authorized. Owned containers were removed, original
AppArmor profiles restored, and guest identity, trust and network
inventory preserved. No production security check was weakened.

A future separately approved, disposable execution environment must
demonstrate the required namespace/veth/mount/chroot operations under
verified confinement, without access to owner trust or infrastructure
sockets. Confirm exact source and fixture identities, positive and negative
prerequisite probes, actual terminal test verdicts and scoped cleanup;
do not disable the system security policy or run tests directly on the
physical host. These results are not required to claim the bounded three-profile
functional outcomes, and their additional assertions remain unqualified.

## Deferred tests

The 28 other original SKIP events remain explicit. In the 22 live/external
entries, the selected V2 profiles cover related use-case contracts but do
not establish exact results for older harnesses or their additional
assertions. Eight have core overlap, thirteen have partial overlap, and
one is direct OVSDB maintenance. The three cross-version entries require
a separate coordinated upgrade/rollback matrix with exact old/new source
and toolchain inputs. The three subprocess helpers are intentionally
skipped as standalone entrypoints; their invoking parent tests passed.
A direct standalone PASS is not inferred.

| Package (repository-relative) | Go test | Scope / disposition |
|---|---|---|
| `cmd/evpn-node-agent` | `TestStandaloneCLIChild` | DEFERRED — standalone helper; parent `TestStandaloneCLIDoesNotStartCNIServer` PASS |
| `pkg/evpn` | `TestCrossVersionEVPN` | DEFERRED — cross-version coordinator |
| `pkg/evpn` | `TestDisposableProviderType2` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestExportRecoveryCrashChild` | DEFERRED — standalone helper; parent `TestExportRecoverySIGKILL` PASS |
| `pkg/evpn` | `TestGoBGPFRRType2Interop` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestGoBGPFRRType2Lifecycle` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestGoBGPFRRType2OVNNetlinkImport` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestGoBGPFRRType2VXLANDataPlaneInterop` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestGoBGPFRRType2VXLANPacketForwarding` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestGoBGPFRRType2VXLANRouteImport` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestI11bRealPodLifecycleToGoBGP` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestI11cMobilityAcrossNodes` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestI11cRecoveryRestartAndOutage` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestI2B3aReverseEVPNPathAndVTEPValidation` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestI2B3bBidirectionalEVPNICMP` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestI2C0OVN2609NativeEVPNARPSuppression` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestOperatorManagedType2Wire_Live` | DEFERRED — core V2 overlap |
| `pkg/evpn` | `TestOwnedNetlinkNative_Live` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestRemoteType2GapNegatives_Live` | DEFERRED — partial V2 overlap |
| `pkg/evpn` | `TestRemoteType2Import_Live` | DEFERRED — partial V2 overlap |
| `pkg/nodeagent` | `TestCNIExporterRIB_Live` | DEFERRED — partial V2 overlap |
| `pkg/nodeagent` | `TestCrossVersionCNI` | DEFERRED — cross-version coordinator |
| `pkg/nodeagent` | `TestFrameworkNetlinkEndpointLifecycle_Live` | DEFERRED — partial V2 overlap |
| `pkg/nodeagent` | `TestFrameworkOVSDBEndpointLifecycle_Live` | DEFERRED — maintenance only |
| `pkg/nodeagent` | `TestNativeLocalExporter_Live` | DEFERRED — partial V2 overlap |
| `pkg/nodeagent` | `TestSpeakerContinuityReconnect_Live` | DEFERRED — partial V2 overlap |
| `pkg/ownership` | `TestCrossVersionJournal` | DEFERRED — cross-version coordinator |
| `pkg/workerinventory` | `TestTrustRecoveryCrashHelper` | DEFERRED — standalone helper; parent `TestTrustRecoverySIGKILL` PASS |

Do not infer generalized mobility, provider-negative coverage, API outage
and reconnect recovery, ARP suppression, direct OVSDB lifecycle, upgrades,
rollback or broader interoperability solely from the accepted V2 results.

## Private evidence retention

The owner retains raw logs, exact per-attempt plans and archives outside
the tracked source tree. Public-facing documentation records only the
following evidence identifiers and bounded claims.

| Owner-reviewed evidence | SHA256 |
|---|---|
| RELEASE-0022 full Go summary | `c18b7d076eab5d36baa26456dc85336b8754b079fd8ae385d062538b5ddbb9eb` |
| RELEASE-0032 R2 supplemental archive | `0e247993ac664dd60c1fccc2ec259c27f8deff90f8464e8e3180f6da252a50dd` |
| RELEASE-0032 R3 focused archive | `103771f340555d4abfd9d2c3375581bd86cd74b372fe6873dadd4524b7138337` |
| RELEASE-0033A supplemental archive | `ce48dcb42c20b09e2dfd22e2350afe0408eac05fa276f7bf34e3174f691cd434` |
| RELEASE-0033B supplemental archive | `173480c35cffaa03b34128234de32b131fb8340d66d903a117663ddbc948d309` |

The previous source trees and raw records are not rewritten. This
documentation-only disposition does not authorize another live run,
release tag, distribution, push, or publication. See
[publication readiness](../release/publication-readiness.md) for the
remaining owner-controlled decision and source/history review.
