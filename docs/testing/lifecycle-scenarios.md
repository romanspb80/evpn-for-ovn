# Live scenario diagrams and qualification boundaries

Start with the [Testing Guide scenario table](../../TESTING_GUIDE.md#live-test-scenarios-and-expected-behavior)
and [topology boundaries](../architecture/network-topologies.md). These
diagrams explain contracts; none establishes current-release live acceptance.
All infrastructure procedures remain restricted to an authorized disposable
guest. No combined topology or generalized recovery guarantee is implied.

For the networking goals behind these tests, see the
[user-facing use cases](../use-cases/README.md). User goals and verification
scenarios are separate; not every goal has complete live acceptance.
The [terminology reference](terminology.md#legacy-operator-type-2-selectors)
explains the retained legacy Operator selectors; they are not V2 deployment profiles.

## Secondary CNI and external Type-2

The [OVN secondary-networking topology](../uml/multinode-secondary-external-domains.svg)
explains secondary CNI traffic only along its solid Geneve path. Dashed
external paths are separate fixtures, not a combined test. The
[CNI sequence](../uml/evpn-cni-lifecycle-sequence.svg) illustrates endpoint
ADD/CHECK/DEL plus an optional external Type-2 lifecycle; its external VXLAN
packets do not describe the ordinary Geneve-only secondary-network scenario.
Use `tools/run-cni-isolated-secondary-e2e.sh` and its
[implementation](../../tools/e2e/isolated_secondary_cni.py) for that scenario.

The [Netlink diagram](../uml/netlink-programmed-type2.svg) distinguishes
GoBGP route exchange, supporting Linux state and OVN/OVS external packets.
The [Framework sequence](../uml/evpn-framework-netlink-e2e-sequence.svg)
is a non-CNI variant; it is not the Operator CNI fixture.
For the latter, use the Testing Guide's `uc02` profile of
[the baseline Operator Type-2 runner](../../tools/run-operator-type2-e2e.sh).
The [bare-speaker fixture](../../tests/e2e/type2-fixture/README.md)
is control-plane-only and cannot replace forwarding tests.

## Agent and speaker restart

[Agent restart](../uml/node-agent-restart-sequence.svg) and
[speaker restart](../uml/gobgp-speaker-restart-sequence.svg) depict
`restart_agent_with_endpoints` and `restart_speaker_with_endpoints` in the
[Operator runner](../../tools/run-operator-type2-e2e.sh), with traffic,
withdrawal and survivor checks from
[the interop helper](../../tools/lib/cni-evpn-frr-interop-test.sh).
Use the exact `uc06-agent-restart` and `uc06-speaker-restart` selectors in
the [Testing Guide](../../TESTING_GUIDE.md#prepare-and-execute-the-scoped-scenarios).

Agent-only replacement retains the attested speaker and exact four export
receipts, restores verified endpoint state, compares captured ADD calls to
reject replay, checks one imported route and runs CHECK and packet probes.
Speaker-only replacement requires a changed attested process, four fresh
UUIDs disjoint from the old set and unchanged provider configuration
UID/spec/generation. Subsequent lifecycle assertions verify exact withdrawal,
survivors and owned cleanup. Neither diagram promises uninterrupted traffic,
bounded convergence time, combined restart or power-loss recovery.
The [ownership contract](../architecture/type2-restart-ownership.md) defines
identity and uncertainty gates.

## Foreign-state witness

The secondary-CNI runner now creates an independently owned empty OVN switch
with its own [witness receipt](../../tools/e2e/foreign_witness.py).
It compares UUID/name/external-IDs/ports through ADD/CHECK/DEL, separately
from primary-CNI preservation. Owner cleanup conditions the exact UUID's
destruction on its full expected state in a single NBDB transaction.
Failure or ownership uncertainty stops that cleanup, rather than deleting by
a matching name. `foreign-switch-*.json` contains the separate observations.
Live qualification must retain these records on the final commit in both
independent environments; offline tests do not prove a real switch lifecycle.
Earlier external-fabric witnesses cover different resources and scenarios;
they do not fill this operational gap.

## Root CNI transport

No dedicated transport diagram is needed to replace the precise
[creation-authority contract](../architecture/cni-creation-authority.md).
Root:root `SO_PEERCRED` and kernel `SO_PEERPIDFD` bind the actual connected
Unix peer; peer exit invalidates process authority. These checks apply even
with continuity disabled. Continuity-enabled creation additionally verifies
the pinned invocation chain, held namespace and direct Kubernetes identity.

Use the exact isolated-guest root test command in the
[Testing Guide](../../TESTING_GUIDE.md#prepare-and-execute-the-scoped-scenarios).
Its entry points are `TestCNICallerActualGRPCTransport` and
`TestCNICallerPeerExit` in
[the transport tests](../../pkg/nodeagent/cni_caller_linux_test.go).
Non-root skips leave this boundary unchecked; neither a socket probe nor
the existing CNI lifecycle diagram proves caller authentication.

## Multi-worker and multi-VTEP

The [Attempt 8 diagram](../uml/operator-inventory-type2-two-worker.svg)
records an inventory-gated fixture in the OVN domain. Its cited forwarding does
not assert worker-to-worker packets, restart, withdrawal or recovery.
The [external-fabric topology](../uml/external-evpn-fabric.svg) is proposed;
it is not acceptance of that combined topology. Use the
[two-worker validation procedure](../../deploy/operator/examples/two-worker/VALIDATION.md),
[external-fabric engineering record](../internal/validation-history/external-evpn-fabric.md), and separate
[Remote2 restart procedure](../../tools/e2e/remote2/README.md#bounded-live-r3-runner)
without merging their scopes. Independent OVN domains and generalized
multi-VTEP lifecycle remain unqualified.

## Orphan and API-unavailability

The [orphan/API sequence](../uml/cni-orphan-api-recovery-sequence.svg)
is grounded in `cleanupOrphanLocked` / `rescanCNIReceiptsLocked` in
[continuity code](../../pkg/nodeagent/cni_continuity.go) and
[orphan regression tests](../../pkg/nodeagent/cni_orphan_recovery_test.go),
plus API-error negatives in
[continuity tests](../../pkg/nodeagent/cni_continuity_test.go).
The [detailed contract](../architecture/cni-endpoint-continuity.md#recovery-and-acknowledgements)
specifies exact DB cleanup and the orphan path's host-veth no-delete rule.

The opt-in [lifecycle gap runner](../../tools/e2e/cni_lifecycle_gaps.py)
executes these as separate disposable labs, not as aliases for the scoped
Operator profiles' NBDB/OVSDB pauses:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools/e2e \
  python3 tools/e2e/cni_lifecycle_gaps.py \
    --confirm-disposable-host \
    --continuity-ctr "$HOME/evpn-trust/ctr" \
    --continuity-ctr-sha256 "$CTR_SHA256" \
    --case missed-del
# Repeat in a clean lab with --case api-outage.
```

Both require the same verified source/OVN receipt and pinned tools as the
authenticated secondary-CNI fixture. Each first exercises normal
authenticated agent restart. `missed-del` arms only the original Pod A's
captured sandbox/UID in the pre-attested wrapper, records the withheld DEL,
independently confirms Pod absence and waits for the exact journal tombstone.
It requires owned NB/OVS rows and the host link to be absent without issuing
host-link deletion. An `orphan_host_unresolved` outcome fails this acceptance
case; it must not be hidden or forcibly cleared. Pod B's exact rows and the
independently owned switch must survive. Pod A is then recreated with a new
UID so its ordinary final DEL is independently checked as well.

`api-outage` places a run-marked OUTPUT rejection rule only in worker A's
host-network namespace for the observed API endpoint. CHECK must fail with
an API transport error while host-side observation remains available.
This includes the standard HTTP-client timeout while awaiting API headers,
but never an authorization rejection or a generic CNI readiness error.
The fixture checks journal identities, endpoint set, ownership receipts,
exact NB/OVS rows and the independent switch, removes only that exact rule,
and requires successful CHECK and bidirectional traffic after recovery.
It does **not** attest Type-2 withdrawal behavior.

The inventory two-worker scenario's opt-in `H054` suite independently runs
[an API-outage subcase](../../tools/e2e/inventory_api_outage.py) before its
authorization/security injections. With both real GoBGP advertisements present
at the external FRR neighbor, it blocks worker A's observed API endpoint and
requires an actual CNI CHECK transport failure. Three observations over at
least 15 seconds must retain both workers' exact FRR Type-2 paths, acknowledged
UUIDs, durable export and CNI receipts, DB rows and imported foreign endpoint.
An independent switch witness must survive as well. After exact rule removal,
CHECK, external VXLAN traffic and cross-worker Geneve traffic are checked again
with packet captures and OVS counters. `inventory-api-outage.json` and the
`API-recovered-*` artifacts are required in the H054 evidence manifest.
For inventory forwarding, the local endpoint's OVS flow count is recorded as
diagnostic evidence: its absence alone is not a failure. The imported remote
endpoint flow, advancing remote-flow and VXLAN tunnel counters, and attributed
packet observations remain required; no particular internal OVN pipeline
representation is prescribed.
The injection's exact-rule cleanup result is retained even if a proof assertion
fails; cleanup success does not turn that failed assertion into a passing case.
Client-go's local rate-limiter refusal when its wait exceeds the request
deadline is likewise an unavailable observation: it blocks mutation without
withdrawing routes or changing the durable trust grant. Other rate-limit,
authorization and integrity errors are not treated as this deadline case.
Later identity injections require a new durable `FENCED` denial, not merely
the earlier `Security` flag retained after an authorized recovery.
The pinned GoBGP shutdown response (`Unknown: server stopped`) is an
availability observation only with independent kernel-bound peer attestation
or verified peer-exit evidence. Other `Unknown` errors and identity failures
remain security failures; the response text alone never authorizes recovery.
Use the inventory procedure's pinned ctr/GoBGP inputs and explicit source
provenance, with `--inventory-gap-cases H054` (or the full gap-case set).

These are bounded observations, not generalized API/service-availability
guarantees. Each case must satisfy the final-commit two-environment baseline
gate; executable assertions or earlier runs alone do not close it.

## Direct OVSDB maintenance

Reuse the [programming-mode comparison](../uml/evpn-dataplane-comparison.svg)
only for architecture scope. There is no dedicated direct-OVSDB lifecycle
sequence. Use the isolated-guest
[acceptance-gap procedure](vm-e2e-lab.md#acceptance-gap-overlays) for
`tools/run-framework-ovsdb-e2e.sh` and its
[gap helper](../../tools/lib/framework-ovsdb-gap-cases.sh).
These maintenance tests concern receipt-owned OVSDB/OVN resources, snapshot
outages, restart, withdrawal and foreign conflicts; they are not the
selected Netlink deployment profile. Advanced operational qualification
remains deferred.
