# EVPN for OVN

EVPN-for-OVN is an open-source networking framework that integrates OVN-based
cloud networks with external BGP EVPN/VXLAN domains.

It is designed to enable workloads within an OVN domain to communicate with
external EVPN networks through single or multiple distributed VTEPs, while
preserving native OVN networking.

Built on OVN/OVS and GoBGP, the framework provides a foundation for EVPN
integration across different cloud orchestration and deployment environments.
GoBGP is the selected BGP engine; this intent does not imply support for every
platform.

<a id="use-cases"></a>

## Networking use cases

Both use cases exchange endpoint MAC/IP reachability using BGP EVPN Type-2 and
carry external workload traffic over VXLAN. The external EVPN domain is
essential to both; BGP route exchange and workload packet forwarding are
separate paths.

### Single-VTEP OVN-to-External EVPN Integration

One OVN-side VTEP connects local OVN workloads to an external EVPN domain.
This is a straightforward integration point when one participating chassis
is sufficient.

[![Single-VTEP overview](docs/uml/single-vtep-overview.svg)](docs/use-cases/single-vtep.md)

[Understand Single-VTEP integration](docs/use-cases/single-vtep.md) ·
[Try Standalone Single-VTEP](docs/testing/quick-start.md#standalone-single-vtep).

### Multi-VTEP OVN-to-External EVPN Integration

Multiple participating OVN chassis each use their own VTEP, Node-Agent and
GoBGP speaker to process external EVPN routes. Workloads can use their
chassis-local external path while native OVN connectivity between chassis
remains intact.

[![Multi-VTEP overview](docs/uml/multi-vtep-overview.svg)](docs/use-cases/multi-vtep.md)

The bounded Standalone and Kubernetes deployments of this architecture passed
functional qualification; the diagram is not evidence for every deployment.
Distributed connectivity does not imply automatic endpoint failover or
classical EVPN multihoming.
[Understand Multi-VTEP integration](docs/use-cases/multi-vtep.md) ·
[Try Standalone Multi-VTEP](docs/testing/quick-start.md#standalone-multi-vtep) ·
[Try Kubernetes Multi-VTEP](docs/testing/quick-start.md#kubernetes-multi-vtep).

## Try the networking use cases

The [E2E Quick Start](docs/testing/quick-start.md) takes you from the selected
network topology to a disposable laboratory, profile requirements, guarded
execution, [sequence diagrams with matching highlighted log markers](docs/testing/v2-profile-execution.md)
and acceptance results. Start with the
offline profile catalog or choose a live profile after owner preparation.
All three profiles passed [three-profile functional qualification (43/43)](docs/testing/functional-qualification-results.md) on the documented committed source. See the [actual sequence-to-log correspondence](docs/testing/functional-qualification-log-map.md).

## Deployment and workload integration

The networking use cases can be approached through experimental
[standalone OVN integration](docs/guides/deployment-and-integration.md#standalone-ovn-integration)
or [Kubernetes Operator deployment](docs/guides/deployment-and-integration.md#kubernetes-operator).
[CNI/Multus](docs/solutions/kubernetes-cni/README.md) provides secondary
Kubernetes workload attachments; it does not replace the primary CNI.
The Operator currently uses `k8gobgp` as its Kubernetes speaker provider.
These are integration mechanisms, not additional networking use cases or a
promise that every combination is supported.

## Project Status

The project is **experimental**. The diagrams show intended architecture;
implemented functionality and recorded validation are bounded to their
documented configurations. OVN-Kubernetes and Neutron integrations are planned,
not implemented.

[Capability matrix](docs/project/capability-matrix.md) ·
[Validation results](docs/testing/validation-results.md) ·
[Publication candidate Go verification](docs/testing/publication-go-results.md) ·
[v0.2.0 experimental release notes](docs/release/v0.2.0.md) ·
[Publication readiness](docs/release/publication-readiness.md) ·
[Historical v0.1.0 release](docs/release/v0.1.0.md) ·
[Known limitations](docs/known-issues/README.md) ·
[Security guidance](SECURITY.md)

## Documentation

- [Use Cases](docs/use-cases/README.md)
- [Deployment & Operations](docs/guides/deployment-and-integration.md)
- [Architecture](docs/architecture/framework-architecture.md)
- [API Reference](docs/api/README.md)
- [Development & Testing](TESTING_GUIDE.md)

The [documentation index](docs/README.md) lists the available guides in detail.

<a id="project-history"></a>

## Project Origins and Evolution

EVPN-for-OVN originated in 2018 as an independently developed open-source
project exploring the integration of BGP EVPN Type-2 with OVN-based virtual
networking.

Roman Ptitcyn developed the original concept and Python prototype and released
the implementation publicly. The prototype is preserved in the
[master branch](https://github.com/romanspb80/evpn-for-ovn/tree/master).
The project represents an early open-source exploration of EVPN-based external
connectivity for OVN networks.

The current Go-based framework builds upon the original concept, evolving it
into a modular architecture with distributed EVPN integration, Kubernetes
Operator support, and CNI-based workload integration.

## Contributing

See the [development and testing guide](TESTING_GUIDE.md) when contributing.

## License

The project is licensed under [Apache 2.0](LICENSE); see [NOTICE](NOTICE).
