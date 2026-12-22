<a id="final-committed-source-qualification-014f"></a>

# Three-profile functional qualification checklist

**Status: three-profile functional qualification passed (43/43).** See the [exact accepted source, observations and measurements](functional-qualification-results.md) and [actual diagram/log correspondence](functional-qualification-log-map.md). This checklist remains the procedure for subsequent candidates. Use the [Quick Start](quick-start.md)
for the actual commands and the [execution sequences](v2-profile-execution.md)
for the operation-to-log correspondence.

## 1. Freeze the candidate and plan independent attempts

| Deployment profile | Mandatory contracts per successful execution |
|---|---:|
| Standalone Single-VTEP | 11 |
| Standalone Multi-VTEP | 15 |
| Kubernetes Multi-VTEP | 17 |
| All three profiles | 43 profile-contract instances |

The [owner-approved three-profile scope](../internal/test-audit/approved-architecture-decisions.md#014f0--three-profile-functional-qualification)
is three planned live attempts: one successful execution of each profile
against the same final committed candidate, with all 43 mandatory
profile-contract instances independently accepted. Run Standalone Single-VTEP,
then Standalone Multi-VTEP, then Kubernetes Multi-VTEP sequentially. Do not
start another profile until the preceding attempt's cleanup and evidence
review are complete.

The [original distinct-host clean-room requirement](../internal/test-audit/test-suite-v2-014b-qualification.md)
is deferred for independent external reproduction, not part of this
functional acceptance gate. The same independently attested disposable VM
may be reused sequentially if every new attempt has its own authorization,
run ID, campaign, verified baseline and evidence workspace, and all prior
owned runtime resources have been removed. Verified immutable input caches
may be reused; shared mutable fixture state may not. A cold/cached
comparison is optional; observe and report the actual cache state and
measure each planned run. No claim of independent distinct-host reproduction
or unmeasured cold/cached performance follows from three successful runs.

For each planned attempt, retain:

- Exact final commit, Git tree, committed archive and its independently
  retained SHA-256/provenance; source inputs unchanged during execution.
- Independently verified host identity and unique run identity, verified SSH
  endpoint, boot, private
  local Docker, network and inventory; independent execution-boundary records and actual
  Unix peer pidfd capability (D40 and D31 respectively).
- The [verified runtime inputs (D34)](../architecture/runtime-dependencies.md),
  same-source build receipts and independently pinned binaries/images.
  Standalone uses the current v4.12.0 pair; Kubernetes retains its
  separately pinned provider inputs and exercises the same-source client.
- Correct owner authorization scope, expiry and cleanup window, unused attempt-budget (D39)
  campaign and unique evidence workspace, sufficient capacity and an
  approved preparation window. Kubernetes additionally needs its separately
  authorized preparation and pinned plan/toolkit.
- Guest sizing, available disk, physical-host storage capacity and cache
  state. Apply the [profile-specific floors](quick-start.md#2-prepare-a-disposable-environment).

No automatic retry, implicit budget renewal, physical-host Docker mutation
or shared cluster deployment. A guest that cannot be positively verified is
not an execution target. The owner supplies the independent trust records
and issues authorization; the repository does not yet automate that entire
fresh-VM process.

## 2. Exercise the documented user journey

For each profile, start at the main README, select the networking use case,
open the topology and profile sequence, and follow the Quick Start in a
prepared disposable guest. Record whether the instructions are sufficient,
including prerequisites, source transport, artifact preparation, scoped
execution, result review and cleanup. Record any manual intervention or
undocumented dependency; do not silently repair a failing candidate.

Retain raw console logs. In a separate terminal, use the read-only
`show_events.py` viewer as described in the
[Quick Start](quick-start.md#4-follow-the-network-operations-in-the-logs).
Verify the operation/marker correspondence and actual order for each profile,
including withdrawal/re-add, survivor preservation, profile-specific
recovery and Kubernetes lifecycle steps where applicable. Open the actual
SVGs in both light and dark IDE themes. A returned callback, highlighted log
line or screenshot is diagnostic, not independent evidence of success.

## 3. Capture measurements

Distinguish a cold preparation (document precisely which source/build caches
and local images were absent) from a cached preparation (record the verified
reused identities and cache state). Do not clear shared Docker or containerd
state to manufacture a cold run. Use owner-approved disposable environments
and independently authorized attempts. Record the observed cache state of
each of the three runs; do not require extra cold/cached runs for this qualification. If a
class of measurements is missing, state that explicitly instead of estimating
it from historical timings.

| Measurement | Retained record |
|---|---|
| Preparation | Source transfer/extraction, acquisition/build, image transfer and preflight; UTC boundaries and elapsed time. |
| Live workflow | Monotonic elapsed phase and whole-attempt time, including setup, baseline, functional execution and cleanup; event IDs with run/phase/case context. |
| Evidence and verification | Export and independent review/replay time, separately from live workflow; total owner wall time. |
| Guest disk | Initial free/used bytes, sampled minimum free / peak used bytes and final residual use; mount or filesystem, sample interval and evidence size. Check the artifact/work and Docker filesystems; report shared mounts once. |
| Physical-host storage | VM backing storage/pool capacity before, sampled during and after; use read-only owner-side observations. |
| Kubernetes storage | Record measured per-worker containerd storage where available and guest filesystem peak; do not infer worker bytes from host Docker image inventory. |

Nested event durations can overlap and must not be summed as whole-attempt
wall time. A sampled peak is not guaranteed to be the absolute peak.
If a measurement cannot be collected within the authorized boundary, mark
it unavailable rather than extending the live scope.

## 4. Independently evaluate and retain

- Require the complete mandatory contract set and independent runtime
  evidence (route/withdrawal/re-add, observed forwarding and provenance,
  preservation and exact cleanup), not just runner exit status.
- For Standalone retain the original evidence tree, phase logs,
  artifact/source pins, cleanup-time acceptance record and result.
  For Kubernetes retain the original exported archive, source archive,
  owner/guest logs and independent owner-host replay verdict and pins. See
  the [current V2 runner guide](../../tests/e2e/v2/README.md).
- Stop on failure or ambiguity; retain original records and mark the
  attempt FAIL, BLOCKED or incomplete as actually established. Guarded
  cleanup requires the existing valid authorization and complete ownership
  proof. Do not force deletion or retry automatically. Read-only replay
  does not consume another live attempt.
- Review each attempt and the approved full matrix, then update the
  [validation results](validation-results.md) with exact source and evidence
  identities, measured durations, observed cache state and resource observations.
  Release claims and removal of historical paths remain separate decisions.

The owner-operated three-profile journey, actual event appearance and measured cache/resource observations are recorded in the [functional qualification results](functional-qualification-results.md). Independent distinct-host and first-time external-user reproduction, unmeasured cold/cached performance, release claims and retirement remain separate.
