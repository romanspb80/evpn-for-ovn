<a id="014f-functional-qualification-results"></a>

# Three-profile functional qualification results

Historical campaign identifier: `014F`. It is retained in the original run
identities, evidence filenames and audit references; it is not a product feature
or a deployment profile.

**PASS — 43/43 mandatory profile-contract instances, three successful
live executions, one per profile on the same committed source.**
Owner-authorized executions took place on 2026-12-17 and 2026-12-18 UTC.
The earlier failed candidate and initial host-side launch failure remain in
the record. This is bounded functional qualification, not release approval
or a guarantee of other deployments.

## Exact source and evidence


- sourceCommit: `078bf472f19f9c7f6ea797e62b50525181267096`.
- sourceTree: `390af0f1abecf33d71cb2f9845457f8c08ebd4bf`.
- sourceArchiveSHA256: `025e377e2c57f45731570e081e3e64b96daaf635dd82a306079b1f0d7453f1ab`.
- Source receipt SHA-256: `b54c1c59fedaca36e1cec275c3ddc7221c332748c7b8db277132a964a3375478`.
- Owner review export `evpn-review-014f6a-qualification-review.zip` SHA-256: `9445dcfd2d2095570ac31bb1efdcd70ed4ee120d80f6c00b8d1d4afab1d44ac7`.
- Review summary `qualification-summary.json` SHA-256: `a835eb0826244c58f58c28a25f3e1e34f773949087dfa25986699679689b594e`.

The review export is a filtered owner-retained extract; it is not the complete
original evidence archive for each attempt. The original hashes below identify
the retained evidence. No private authorization, raw guest archive or machine
credentials are included in Git. Its summary was checked against the owner
reported verdicts, and all filtered events and viewer outputs were reviewed;
the full original independent replay was performed by the owner at run time,
not repeated from this extract.

## Accepted profile matrix

| Profile | Run identity | Contracts passed | Cleanup | Final acceptance |
|---|---|---:|---|---|
| [Standalone Single-VTEP](functional-qualification-log-map.md#standalone-single-vtep) | `evpn-014f4c-single-vtep-078bf472f19f` | 11/11 | Independently verified | PASS |
| [Standalone Multi-VTEP](functional-qualification-log-map.md#standalone-multi-vtep) | `evpn-014f4d-multi-vtep-078bf472f19f` | 15/15 | Independently verified | PASS |
| [Kubernetes Multi-VTEP](functional-qualification-log-map.md#kubernetes-multi-vtep) | `evpn-014f5-kubernetes-multi-vtep-078bf472f19f` | 17/17 | Independently verified | PASS |
| **Total** | Three consumed attempts against this candidate | **43/43** | PASS | PASS |

All execution evidence statuses were `VALID_COMPLETE`; control-plane,
forwarding and lifecycle were observed in all three profiles, with restart
observed in both Multi-VTEP profiles. Kubernetes independent host replay
accepted all 17 contracts including C010 and C011. See the
[actual diagram-to-event mapping](functional-qualification-log-map.md).
The earlier candidate failed Multi-VTEP and was cleaned up without acceptance;
the [FRR fixture correction](../known-issues/engineering-findings.md#014f4-external-frr-advertisement-scope)
was included in the subsequently qualified commit. No product contract was relaxed.

## Measured elapsed time

The two Standalone runs reused the same verified runtime inputs (GoBGP v4.12.0
bundle reused, fresh Go caches for preparation, existing Docker cache allowed).
Shared preparation was 26.849 s total: transfer 0.957 s, archive extraction
and verification 0.204 s, GoBGP bundle copy/verification 0.352 s, Node-Agent
build 17.000 s, OVN infrastructure build 0.414 s. This is preparation once,
not part of either profile's owner total.

| Standalone phase | Single-VTEP | Multi-VTEP |
|---|---:|---:|
| setup | 11.495 s | 13.469 s |
| baseline | 0.538 s | 1.063 s |
| execute | 29.641 s | 62.037 s |
| cleanup | 1.406 s | 1.549 s |
| Export and review | 0.791 s | 0.990 s |
| Owner total | 47.360 s | 82.855 s |

Kubernetes owner total **67m 15.881s** (including preparation, guest run,
export and replay). The measured guest run was 67m 5.237s; build logs record
seven OVN cache hits, so this was not a demonstrated cold run.

| Kubernetes owner phase | Elapsed |
|---|---:|
| export | 1.114 s |
| guest-preparation | 1.600 s |
| guest-run | 4025.237 s |
| host-replay | 1.002 s |
| source-transfer | 1.779 s |


Selected nested guest stages (from actual event records, not additional
wall time):

| Guest stage | Elapsed |
|---|---:|
| OVN image build | 40.393 s |
| Go helper tests | 4.694 s |
| Agent and Operator image build | 7.600 s |
| Kind provisioning | 143.307 s |
| Guarded setup | 306.815 s |
| Execute cases | 3471.525 s |
| Cleanup | 6.670 s |
| Guest replay | 0.509 s |


For detailed stage/step boundaries and elapsed times, use the
[matched events](functional-qualification-log-map.md). The measured totals are for
the observed owner workflow and hardware; cold/cached comparison and
distinct-host reproduction were deferred under the approved scope.

## Observed guest disk footprint

Samples refer to the guest filesystem, not individual Kind containerd stores.
Values below are GiB (bytes / 2^30); the reviewed summary retains exact bytes.
Peaks are sampled values, not continuous maxima.

| Profile | Samples | Start free | Min free | Start used | Max used | Final used | Increment to sampled peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standalone Single-VTEP | 7 | 121.355 | 121.353 | 25.944 | 25.946 | 25.946 | 0.002 |
| Standalone Multi-VTEP | 10 | 121.353 | 121.349 | 25.946 | 25.950 | 25.950 | 0.004 |
| Kubernetes Multi-VTEP | 134 | 121.217 | 109.417 | 26.083 | 37.882 | 28.013 | 11.800 |


The same owner-verified disposable VM was used sequentially (24 vCPU,
32 GiB assigned RAM, 160 GiB virtual disk); Kubernetes started above
110 GiB free and stayed above the 80 GiB floor at the observed samples.
The Kubernetes peak increment was about 11.8 GiB; residual use after
cleanup was about 1.93 GiB above the start, not a claim that cached images
are removed. Standalone samples were approximately 10 s apart and Kubernetes
approximately 30 s apart, including boundary samples. Per-worker containerd
usage was not separately measured. No additional cold runs were required by the approved qualification scope.

## Independent evidence identities

### Standalone Single-VTEP

- evidenceArchiveSHA256: `7c891a4fd9651a20715226dee33418f1be905e0b3eeae0fd0df401710bbdb0aa`.
- ownerLogSHA256: `998e409d6d7b96e927d6cf8943b4f24e51f2b9f07f897423a80f97d7377b58b9`.
- resultSHA256: `2634738b495f66749b2c8d1a2b006e26ecacde2a3d375fb1e450dbc099c71dad`.
- suiteEvidenceSHA256: `eb3e9b204b4fe7f3ad1dcb04f6d38ad57e4c52634916158f190c7e23187d4968`.
- correlatedEventsSHA256: `f2b33790edc2f04654e7d18dc1a2e1360a80e36e14a14064329f2bf740c8cc97`.
- Mandatory contract IDs: `TSV2-C001`, `TSV2-C002`, `TSV2-C003`, `TSV2-C004`, `TSV2-C005`, `TSV2-C006`, `TSV2-C007`, `TSV2-C008`, `TSV2-C009`, `TSV2-C010`, `TSV2-C011`.

### Standalone Multi-VTEP

- evidenceArchiveSHA256: `cc45f5f426ccc446c4a7847b304fac80e93a7b834a42bf06abacaa4725e330d3`.
- ownerLogSHA256: `3aa76bb2c9499d2b258318d1e7b4cc28fe7e18e2d5edbf22062d863f59dacb22`.
- resultSHA256: `9d0cebf9c6b2677f346b314545196b3b5e5a75dcfe37ddee8a9ae5619e122a06`.
- suiteEvidenceSHA256: `95f7bddfb798ceeab194a5745215098b81abcc047ae72b4a34cdce4186a32c42`.
- correlatedEventsSHA256: `07272711751432987d2a26e3809df63d84e9d7a1bd72061bab679a8909f0516b`.
- Mandatory contract IDs: `TSV2-C001`, `TSV2-C002`, `TSV2-C003`, `TSV2-C004`, `TSV2-C005`, `TSV2-C006`, `TSV2-C101`, `TSV2-C102`, `TSV2-C007`, `TSV2-C008`, `TSV2-C009`, `TSV2-C103`, `TSV2-C104`, `TSV2-C010`, `TSV2-C011`.

### Kubernetes Multi-VTEP

- evidenceArchiveSHA256: `b8d419b1124db456cfc154e917787fc2c5dbc0b6c68126d11f890636e5be2840`.
- ownerLogSHA256: `325deb6171fd93ecceca7a535a8f95a7043d66b9e318db9e402f812e2a622014`.
- hostReplayReportSHA256: `3c117c78e6b4771d1748e3462b31277d2220b6d1c60bf438e47c6f2c03ab51f9`.
- anchorSHA256: `b37473a1aacb01b669c2e906d2e764714b372d86040d1a7af045a388dc7201d8`.
- cleanupSealSHA256: `9a3b8ab4849f7d314cfb1320b472f46d121b28a243a4107a67718aba6633d3b7`.
- correlatedEventsSHA256: `105389d7c96947423570d881e8c43014f018fafbcd29590452dea6d5014478ac`.
- Mandatory contract IDs: `TSV2-C001`, `TSV2-C002`, `TSV2-C003`, `TSV2-C004`, `TSV2-C005`, `TSV2-C006`, `TSV2-C101`, `TSV2-C102`, `TSV2-C007`, `TSV2-C008`, `TSV2-C009`, `TSV2-C103`, `TSV2-C104`, `TSV2-C201`, `TSV2-C202`, `TSV2-C010`, `TSV2-C011`.

## Host-launcher compatibility and closure scope

The initial Kubernetes owner-host launch (historical record 014F5B) failed before source transfer because
`virsh domuuid UUID` was rejected by the installed libvirt CLI. It did not
consume an attempt or reach the guest run. The owner verified an exact
host-only correction and resumed the original unused authorization; R2
used the original plan, source archive, guest toolkit and runtime inputs.
The owner-verified launcher digests were:


- originalHostLauncherSHA256: `4846f033160ea6fb58cf162a74856094ca32fb2923fe45d3dd52d65274d83c3f`.
- correctedHostLauncherSHA256: `047df93f0e8fe5cddb1f9ce8718b241c342016d58539abd945fa5ce530f16c38`.

The permanent host-side correction resolves the pinned UUID to its domain
name and verifies the reverse name-to-UUID lookup, retaining the pinned
running-state and inactive-XML hash checks. Offline regressions cover
argument identity, invalid names, mismatch, state and XML drift. It is not
a change to the tested guest source, product code or contract acceptance.
The exact live-qualified source remains the commit above; the documentation
and permanent host compatibility correction do not inherit a new live
qualification identity.

## Remaining boundaries

The three owner-operated live journeys and their log mappings are established.
The review does not prove first-time setup by an unrelated user, a fresh
distinct host, unmeasured cold-start performance, IDE-specific rendering,
arbitrary external vendors/topologies, generalized production readiness or
release approval. The repository's opaque-white SVG previews are checked
offline; no independent IDE visual session was recorded. Historical fixtures,
dependency pins and legacy acceptance records remain unchanged.
