# Documentation

EVPN for OVN is experimental. Read the [project overview](../README.md) and
[security guidance](../SECURITY.md) before using any live example.

## Discover

- [Project purpose and networking use cases](../README.md)
- [Capabilities and limitations](project/capability-matrix.md)

## Understand

- [Single-VTEP OVN-to-External EVPN Integration](use-cases/single-vtep.md)
- [Multi-VTEP OVN-to-External EVPN Integration](use-cases/multi-vtep.md)
- [Use-case index and bounded fixture evidence](use-cases/README.md)
- [Network topologies and traffic paths](guides/network-topologies.md)

## Deploy and Operate

- [Try the use cases: E2E Quick Start](testing/quick-start.md)
- [Functional qualification results (43/43)](testing/functional-qualification-results.md) · [Actual sequence-to-log correspondence](testing/functional-qualification-log-map.md)

- [Standalone, Operator and CNI/Multus integration](guides/deployment-and-integration.md)
- [Deployment and configuration](architecture/deployment.md)
- [Kubernetes secondary CNI](solutions/kubernetes-cni/README.md)
- [Reliability and lifecycle](guides/reliability-and-lifecycle.md)
- [Security contract](security/netlink-deployment-security-contract.md)
- [Known limitations and troubleshooting](known-issues/README.md)

## Architecture

- [Component overview](architecture/component-overview.md)
- [Framework and component responsibilities](architecture/framework-architecture.md)
- [Network topology and dataplane boundaries](architecture/network-topologies.md)
- [Integration mechanisms, lineage and conceptual diagrams](architecture/integrations.md)
- [Core component boundaries](architecture/evpn-core-component-boundaries.md)
- [Operator API and lifecycle](architecture/evpn-core-operator.md)
- [CNI creation authority](architecture/cni-creation-authority.md) and
  [endpoint continuity](architecture/cni-endpoint-continuity.md)
- [Standalone endpoint authorization](architecture/standalone-endpoint-authorization.md)
- [Type-2 ownership and recovery](architecture/type2-restart-ownership.md)
- [Runtime dependencies](architecture/runtime-dependencies.md)
- [Diagram library: architecture and implementation sequences](uml/README.md#architecture)

## Develop and Validate

- [API reference](api/README.md)
- [Development and testing guide](../TESTING_GUIDE.md)
- [Testing documentation and evidence boundaries](testing/README.md)
- [Validation results](testing/validation-results.md) · [Publication candidate Go verification](testing/publication-go-results.md)
- [Lifecycle scenarios and test-specific diagrams](testing/lifecycle-scenarios.md)
- [Disposable VM workflow](testing/vm-e2e-lab.md)
- [Containerlab setup and cleanup](../deploy/containerlab/README.md)

## Maintainer Records

- [Validation results and provenance](internal/validation-history/README.md)
- [Test Suite V2 design](internal/test-audit/test-suite-v2-design.md) and
  [contract matrix](internal/test-audit/test-suite-v2-contract-matrix.csv)
- [Engineering findings and upstream contribution backlog](known-issues/engineering-findings.md)
- [Upstream contributions](project/upstream-contributions.md)
- [v0.2.0 experimental release notes](release/v0.2.0.md),
  [publication readiness](release/publication-readiness.md),
  [historical release scope](release/v0.1.0.md), [roadmap](roadmap/README.md) and
  [licensing](release/licensing.md)

Recorded results apply only to their stated source and fixture; they are not
current procedures or a substitute for Test Suite V2 qualification.
