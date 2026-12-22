# Diagram library

PlantUML sources (`.puml`) are canonical and are kept beside generated SVG
previews. The diagrams describe intended architecture, implementation
contracts or bounded fixtures as labeled; a diagram is not acceptance evidence
by itself. No diagram files are physically separated by navigation level.

## Discover and Understand

- [Single-VTEP overview](single-vtep-overview.svg) — one participating
  chassis with an OVN/OVS VXLAN VTEP, common NBDB/SBDB and an external EVPN
  domain.
- [Multi-VTEP overview](multi-vtep-overview.svg) — per-chassis external
  paths, a common OVN control plane and native Geneve forwarding; intended
  topology, not full qualification.
- [Multi-VTEP Kubernetes overview](multi-vtep-kubernetes-overview.svg) —
  Kubernetes Operator deployment of the Multi-VTEP architecture; intended
  Test Suite V2 profile; 17/17 PASS on the [live-qualified source](../testing/functional-qualification-results.md).

The [deployment profiles](../testing/README.md#test-suite-v2-deployment-profiles)
map the three overviews to Standalone Single-VTEP, Standalone Multi-VTEP
and Kubernetes Multi-VTEP respectively. [Three-profile functional qualification](../testing/functional-qualification-results.md) is source-specific (43/43); see [actual sequence-to-log events](../testing/functional-qualification-log-map.md). Profiles are deployment mechanisms, not additional use cases.

The three overviews share one legend: blue dashed lines are BGP EVPN control
plane; green solid lines are external VXLAN workload forwarding; gray solid
lines are native OVN/OVS workload forwarding, including Geneve; gray dotted or
dashed lines are OVN state and orchestration. External BGP speaker and VTEP
roles may be co-located. The detailed runtime and bounded fixture diagrams
use the same color and line conventions; their legends qualify VXLAN as
external or direct according to the actual topology.

## Architecture

| Subject | Diagrams and related description |
|---|---|
| Components | [Component overview](component-overview.svg), [modular architecture](evpn-modular-architecture.svg), [runtime architecture](evpn-runtime-architecture.svg); [framework responsibilities](../architecture/framework-architecture.md). |
| OVN and external dataplane | [Integration comparison](evpn-dataplane-comparison.svg), [Netlink Type-2 path](netlink-programmed-type2.svg), [external fabric](external-evpn-fabric.svg); [network topology](../architecture/network-topologies.md). |
| Route exchange and withdrawal | [Type-2 exchange](external-evpn-type2-exchange.svg), [withdrawal](external-evpn-withdrawal.svg); [ownership and recovery](../architecture/type2-restart-ownership.md). The withdrawal diagram is a proposed sequence. |
| Agent and speaker recovery | [Node-Agent restart](node-agent-restart-sequence.svg), [GoBGP speaker restart](gobgp-speaker-restart-sequence.svg); [ownership and recovery](../architecture/type2-restart-ownership.md). These are separate contracts, not an availability guarantee. |
| CNI lifecycle | [CNI lifecycle](evpn-cni-lifecycle-sequence.svg), [orphan/API recovery](cni-orphan-api-recovery-sequence.svg); [CNI endpoint continuity](../architecture/cni-endpoint-continuity.md). Operational acceptance of orphan/API recovery is incomplete. |

The runtime architecture shows the worker-local stack once, repeated on each
participating OVN chassis. The separate [Kubernetes Multi-VTEP overview](multi-vtep-kubernetes-overview.svg) shows the replicated external paths.
The other chassis in the runtime diagram represents the same worker runtime,
not a different OVN domain or a separate BGP engine. Multus/EVPN CNI is a
node-local integration, and k8gobgp is an independently managed provider;
the EVPN Operator does not install either dependency.

GoBGP supplies the BGP/EVPN control plane; OVN/OVS forwards workload packets.
Linux bridge and Netlink state support integration, not an independent
workload-forwarding dataplane. Direct OVSDB programming is maintenance/test
only for the candidate release.

## Develop and Validate

- [Framework Netlink lifecycle](evpn-framework-netlink-e2e-sequence.svg):
  one-chassis non-CNI test contract.
- [OVN secondary networking](multinode-secondary-external-domains.svg):
  solid Geneve baseline; dashed external fixtures were not validated as one
  combined topology.
- [Testing Guide](../../TESTING_GUIDE.md#live-test-scenarios-and-expected-behavior)
  and [lifecycle scenarios](../testing/lifecycle-scenarios.md): procedures,
  actual harnesses and qualification gaps.

## Bounded fixture evidence

- [Directly peered two-chassis Type-2](two-chassis-evpn-type2.svg): distinct
  switches and VTEPs in the OVN domain with common NB/SB; not a distinct external EVPN domain
  or current-tree acceptance. The dotted OVN control-plane links terminate
  at chassis boundaries: the detailed NB/SB observation and programming
  paths are in the runtime architecture. Direct BGP and VXLAN between the
  chassis are specific to this fixture, not the external Multi-VTEP use case.
- [Operator two-worker fixture](operator-inventory-type2-two-worker.svg):
  bounded per-worker external forwarding; no lifecycle acceptance. FRR
  speaker and external VTEP are co-located roles of the fixture. The drawing
  abstracts node-local CNI RPC and exact endpoint values; it does not add
  inter-worker Geneve, restart, withdrawal or recovery assertions. The
  original annotated drawing used VNI 1000, workload IPs `10.244.240.11`
  and `10.244.240.12`, external endpoint `10.244.240.30` and external
  FRR/VTEP `198.18.30.4`. See the [Operator acceptance record](../internal/validation-history/operator-acceptance.md) for the original
  source archive digest and bounded evidence.
- [GoBGP/FRR one-chassis fixture](multidomain-gobgp-frr-type2.svg): bounded
  reference, not v0.1.0 acceptance.

The [validation results](../testing/validation-results.md) link the records,
source qualifications and limitations of each fixture.

## Rendering

From the repository root, render and verify all diagrams with:

```sh
python3 docs/uml/render-diagrams.py
python3 -m unittest discover -s docs/uml -p 'test_*.py'
```

The renderer adds an opaque white SVG canvas and uses the component overview's
Graphviz layout helper for its alignment and canvas corrections. Rendering with
PlantUML alone omits those corrections. Python 3, PlantUML and Graphviz
(`dot` with JSON output support) are required.


## Testing sequence previews

The [profile execution timelines](../testing/v2-profile-execution.md) and
[Test Suite V2 component/engine diagrams](../testing/test-suite-v2-framework.md)
use separate white-background SVGs under `docs/testing/diagrams/`. Regenerate
the deterministic sequences from the maintained JSON source using Python 3;
the component graph additionally requires Graphviz.

From the repository root:

```bash
python3 -B docs/testing/diagrams/render_sequences.py
python3 -B docs/testing/diagrams/render_sequences.py --flowchart
python3 -B docs/testing/diagrams/render_sequences.py --check
```

Open the full-size SVG rather than a theme-dependent inline renderer.
