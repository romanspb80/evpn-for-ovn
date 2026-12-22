# Known limitations and troubleshooting

This page is a practical summary of the experimental candidate's known limits,
not an upstream issue tracker or a promise of production support.

Use [engineering findings](engineering-findings.md) for verified compatibility
boundaries and unresolved local investigations, and
[Upstream Contributions](../project/upstream-contributions.md)
for accepted project-author work. Recorded evidence has a separate
[validation archive](../internal/validation-history/README.md).

## Known limitations

- **Management RPCs:** legacy `evpn-mgmt` and `ovsdb-mgmt` lack transport
  authentication and authorization. The legacy Kind profile uses ClusterIP,
  which does not authenticate permitted in-cluster callers. The supported
  Operator Netlink profile excludes these services.
- **CNI recovery:** root:root peer authentication is mandatory in real
  OVN/OVS plus Linux-veth mode. Continuity provides additional identity and
  lifecycle checks. Missed-DEL/orphan recovery and Kubernetes API outages
  have incomplete operational acceptance.
- **Foreign resources:** receipt-owned withdrawal must preserve unrelated
  state, but arbitrary pre-existing production resources are outside the
  release guarantees. The secondary-network runner implements an independently owned empty-switch
  [witness](../testing/lifecycle-scenarios.md#foreign-state-witness) with exact
  receipt-fenced observations and cleanup. Full live acceptance of that
  separate witness in independent environments remains open.
- **OVSDB path:** direct OVSDB programming is maintenance/test-only for this
  candidate. Advanced restart and withdrawal scenarios are deferred.
- **Deployment:** the Operator and examples are experimental; production
  privileges, RBAC, upgrades, rollback and supported-platform policy are not
  established.
- **Pinned speaker startup:** upstream k8gobgp v0.2.8 has a reported stale
  Unix-socket failure after an unclean stop with persistent socket storage.
  The later upstream fix is not in the selected input. Pod replacement with
  fresh emptyDir is an upstream-reported recovery, not a general recipe for
  this project's host-mounted socket fixtures; see the
  [provider startup evidence](engineering-findings.md#pinned-provider-startup).
  Investigate exact storage/process
  ownership and reattestation rather than unlinking a potentially live socket.

## V2 lab onboarding and troubleshooting

The [E2E Quick Start](../testing/quick-start.md) describes the supported
profile path and the inputs that still require independent owner preparation.
For a failed setup, retain preflight and startup diagnostics; for a failed
functional case, retain raw route, state and packet observations. Review the
[execution milestones](../testing/v2-profile-execution.md#execution-milestones-and-retained-evidence)
and distinguish a failed operation, a blocked prerequisite, an incomplete
acceptance and an unknown guest outcome after transport interruption. Never
renew an authorization, reset a ledger, substitute a binary or force cleanup
to resolve a failed test. The subsequent [three-profile functional qualification](../testing/functional-qualification-results.md) passed for the documented source; the same controls apply to future attempts.

The supplemental Go campaign left [three privileged tests BLOCKED](../testing/publication-go-results.md#remaining-privileged-tests) before execution by the confined runtime mount prerequisite. This is not a product test failure; the specific assertions remain unqualified.

## Safe troubleshooting

1. Confirm the selected integration, source/image identity and test scope.
2. Check Node-Agent/Operator status, GoBGP peer state, route snapshots, OVN
   bindings and OVS port/flow state without mutating them.
3. Distinguish control-plane evidence from packet-forwarding evidence. Use
   packet captures on the actual underlay to distinguish OVN Geneve from
   external EVPN VXLAN traffic.
4. On incomplete observations, authorization errors, pending journal intents
   or ownership conflicts, stop and preserve evidence. Do not delete routes,
   interfaces, journals or foreign database objects to force convergence.
5. For live tests, use the [isolated lab and cleanup procedure](../../deploy/containerlab/README.md).

The earlier Standalone Single-VTEP GoBGP CLI Unix resolver failure is resolved in the exercised
readiness path after CLI/daemon alignment to v4.5.0, not an active blocker for
that aligned environment. The current v4.12.0 baseline passed both Standalone
profiles in [three-profile functional qualification](../testing/functional-qualification-results.md). See the [engineering finding](engineering-findings.md#standalone-single-vtep-cli-alignment-and-engineering-run-6)
for the historical error and the limits of that run.

See [release scope](../release/publication-readiness.md),
[security guidance](../../SECURITY.md), and [testing procedures](../../TESTING_GUIDE.md).
