# Proposal: Secret-backed BGP peer authentication rotation

**Unsubmitted research/design proposal**, targeting
[purelb/k8gobgp](https://github.com/purelb/k8gobgp). This restores the
substance of the
[historical proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/k8gobgp-peer-auth-rotation-proposal.md)
and its [peer-security context](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/bgp-peer-security.md).
Historical SEC-01 covers remote BGP protection and FW-02 covers sole-writer
configuration; [U-09](../../known-issues/engineering-findings.md#contribution-backlog)
is the current reproduction-dependent candidate.

## Observed source and scope

The historical source review concerned k8gobgp v0.2.8
[`71b26cb8`](https://github.com/purelb/k8gobgp/tree/71b26cb8ea5d48762c00f764e0204ce03e9b6e46),
using `purelb/gobgp-netlink/v4` v4.900.8 / daemon
`PureLB-fork:01.03.08` (`6b99046`), not the separate project GoBGP client
or Standalone Single-VTEP daemon. No live rotation failure was established.
Behavior of newer versions has not been verified here.

The v0.2.8 [types](https://github.com/purelb/k8gobgp/blob/71b26cb8ea5d48762c00f764e0204ce03e9b6e46/api/v1/types.go)
already provide `authPasswordSecretRef` for neighbors and peer groups. In the
pinned [controller](https://github.com/purelb/k8gobgp/blob/71b26cb8ea5d48762c00f764e0204ce03e9b6e46/controllers/bgpconfiguration_controller.go),
`resolveAuthPassword` reads exactly `Secret.Data[selector.key]` in the
BGPConfiguration namespace; a named missing Secret or key returns an error.
Address-based or default-key wording is not an automatic fallback.

The reviewed `SetupWithManager` watches BGPConfiguration generation and Node
labels, not referenced Secrets; successful reconciliation has no periodic
requeue. `peerConfigEqual` intentionally ignores redacted password values,
and `authPasswordDrifted` detects only set/unset state. Therefore a
nonempty-to-nonempty Secret-only change has no guaranteed event or value-change
detection for a stable neighbor, even if another event causes reconciliation.
This is a source-supported limitation, not proof of a live failure or a
current-upstream defect. Touching an unrelated configuration field is not a
validated rotation procedure.

## Proposed contract

Document exact Secret/key lookup and errors. Investigate watching only
referenced Secrets and using a safe non-secret change indicator to trigger
bounded reconciliation and deliberate peer reconfiguration. Do not compare
redacted readback passwords or expose credentials or hashes in logs, events
or retained evidence. Specify neighbor and peer-group inheritance, updates,
missing/empty keys, rollback and restart independently. Account for planned
session interruption, coordinated peer changes and reconnect rather than
promising seamless rotation.

k8gobgp remains the sole peer-configuration writer. Framework route
ownership, local speaker attestation and endpoint authorization are separate
from remote TCP MD5 authentication. Do not introduce a competing direct
peer writer or unauthenticated fallback. TCP MD5 provides authentication and
integrity, not encryption; TCP-AO, GTSM, ACLs and route policy each require
their own exact-runtime and interoperability evaluation.

## Validation and contribution prerequisites

On separately authorized disposable infrastructure, use the exact provider
and fork, and an external FRR peer:

1. Establish authenticated EVPN peering using an explicit Secret key; record
   versions, non-secret configuration and session state.
2. Change only a nonempty Secret value and coordinate the FRR peer change;
   observe reconciliation, controlled peer update and reconnect.
3. Repeat with a BGPConfiguration spec event, peer-group inheritance,
   manager restart and daemon restart; include missing, empty, matching and
   wrong-key controls.
4. Verify no unauthenticated fallback, unrelated peer or owned-path deletion,
   repeated update churn, or leaked secret values; retain sanitized evidence
   and confirm existing route ownership across reconnect.

No hot-rotation workaround is validated. A planned maintenance window is
only a candidate after independent testing, not an established procedure.
Compare newer upstream source and actual provider behavior, complete duplicate
review and agree a reproducible security-safe contract before considering a
design discussion, documentation contribution or regression test. No issue
or pull request has been submitted, and this proposal is not ready to file.
