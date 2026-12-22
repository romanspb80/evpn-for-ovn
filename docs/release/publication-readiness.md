<a id="experimental-development-candidate-publication-readiness"></a>

# Experimental v0.2.0 publication readiness record

The v0.2.0 release implements two networking use cases
([Single-VTEP](../use-cases/single-vtep.md) and
[Multi-VTEP](../use-cases/multi-vtep.md)) and tests three deployment profiles.
This record preserves the publication checklist and its evidence boundary
for the experimental v0.2.0 release published on 2026-12-18. It does not
establish production readiness or extend the recorded validation scope. The [historical v0.1.0 release record](v0.1.0.md) and its
acceptance boundaries remain unchanged; the v0.2.0 scope is described in the [release notes](v0.2.0.md)
and [changelog](../../CHANGELOG.md). The owner publishes `v0.2.0` as one consolidated release
commit against upstream main. The annotated release tag identifies the
release snapshot; intermediate local development commits are not published.

## Start with a use case

Use the [README](../../README.md), then the [E2E Quick Start](../testing/quick-start.md).
The offline profile catalog and unit tests need no live authorization.
Live examples require a prepared, independently attested disposable guest
and explicit owner-issued authorization. First-time onboarding is
owner-assisted; a clone is not a ready-to-run live lab.

## Evidence and source boundary

| Check | Recorded outcome |
|---|---|
| Standalone Single-VTEP | 11/11 mandatory contracts |
| Standalone Multi-VTEP | 15/15 mandatory contracts |
| Kubernetes Multi-VTEP | 17/17 mandatory contracts |
| All three | 43/43; independent acceptance and exact cleanup |
| Actual sequence-to-log correspondence | 118/118 profile-diagram rows; 337 reviewed events |
| Qualification closure: owner offline verification | 619/619 (V2, artifact tooling, builder, legacy regressions and SVG checks); not the full Go suite |

- **Live-qualified source:** `078bf472f19f9c7f6ea797e62b50525181267096`,
  tree `390af0f1abecf33d71cb2f9845457f8c08ebd4bf`.
- **Qualification closure (historical record 014F.6):** `b6f41c5d16c6fd5add7860cf5b5605aa217c17d5`,
  tree `a83ff3af098e63368d2e23e8049544fb7cb20f3e`; documentation and
  permanent host launcher fix, separately offline-verified.

See the [qualified source, measurements and original evidence identities](../testing/functional-qualification-results.md)
and [actual diagram-to-event mapping](../testing/functional-qualification-log-map.md).
Later documentation/publication preparation must not be presented as a
fresh live qualification of a new source commit. The permanent owner-launcher
compatibility fix and GoBGP readiness regression correction are separately
recorded; the latter changes commentary and test expectations, not production
readiness logic. Final documentation reconciliation does not change product,
runtime, dependency or historical fixture inputs.

## Offline publication gate

Before public release or a version tag, retain a record of the selected
candidate tree, exact archive, toolchain versions, actual test/build results
and final owner decision. Use the existing [offline CI recipe](../../TESTING_GUIDE.md#ci-integration-example-for-test-suite-v2).
In addition to the V2, tooling and SVG suites, run the full project Go
suite on the candidate and build all documented product binaries:

- Use an unprivileged isolated executor, without access to the Docker socket,
  a shared cluster, host credentials, owner trust or live authorization.
  Use the Go version from `go.mod` and independently prepared module cache.
  Do not enable live test opt-ins, run as root, or automatically provision
  or install infrastructure.
- Run `go test -mod=readonly -count=1 -json ./...` and preserve its complete
  JSON output, exit code and counts of test pass/fail/skip events;
  package-level events are counted separately. Review every skip against
  the documented test scope. A skip is not a pass.
- Run the documented `go build` targets with `-mod=readonly`.
  Preserve source and dependency integrity and do not derive live
  qualification from either build or offline tests.
- The separate offline Python suites and the targeted qualification closure checks
  remain applicable. No additional live attempt is implied by this gate.

The [Go verification record](../testing/publication-go-results.md) records
the completed isolated full Go invocation, seven product builds, and
subsequent focused campaigns for the exact tested candidate tree.
Of 1216 original test events, 1185 have direct PASS evidence, three
remain BLOCKED at a confined mount prerequisite, and 28 remain DEFERRED
(including standalone helpers). There are no unresolved failures among
the executed selected keys. The bounded campaign is closed by maintainer
decision with these exclusions preserved; it is not an all-tests-pass
claim. The publication documentation closure required offline source and
Python verification, followed by final owner review; no Go or live rerun
was implied for unchanged tested inputs. Any change to test or runtime
inputs requires an explicit revalidation decision.

## Public source and evidence handling

Publish reviewed tracked source only, not a dirty worktree or private
owner evidence. Preserve the [security boundaries](../../SECURITY.md) and
[licensing and attribution](licensing.md). The intentionally generated
synthetic capture in the V2 fixtures is a test input, not a live capture.
Private credentials, real packet captures, raw logs, local automation
workspaces, trust material and one-use authorizations are not release assets.

Historical laboratory names and result identities remain meaningful for
provenance; do not replace them in original evidence. The two early readiness
records have a public-facing redaction of owner-specific host/boot identity
and private paths. The originals remain in the prior Git revision; these
redactions are **not a rewrite or a clearance of Git history**. An owner
review of the branches and history intended for publication remains necessary,
particularly before making a previously private history public. The
targeted main-ancestry review identified four historical commits with
local path/hostname markers or the private-key marker in a synthetic
redaction regression. The owner verified that fixture as synthetic;
the local identifiers remain in old revisions. This targeted review is
not an exhaustive secret scan, history sanitization or authorization to
publish the existing ancestry. The owner selected one consolidated release commit against upstream main
(after verifying its identity), rather than publishing intermediate local
development commits.
Preserve the complete local history and original evidence privately. A new
release commit has a new identity even when its tested inputs match; historical
source IDs and hashes remain provenance and need not be reachable in the
public release history. Verify upstream identity, final tree and the intended
version/tag separately before publication.

Repository source publication and binary/image distribution have distinct
licensing/notice obligations. Source-only review does not certify third-party
binary distributions or supply-chain security.

## Deliberately deferred

- The three blocked privileged tests and 28 deferred original Go events, with exact names, limitations and follow-up scope in the [Go verification record](../testing/publication-go-results.md).
- Independent reproduction on a distinct host by a first-time external user.
- Full cold versus cached preparation comparison, per-worker containerd
  measurements and separate IDE theme visual inspection.
- General vendor, multi-site, production and unsupported platform acceptance.
- A complete fresh-VM attestation/authorization issuer and retirement of the
  historical execution paths.

None is closed by the bounded functional qualification result. This historical
checklist is not authorization for another tag, push or publication.
