# Changelog

The versioned entries describe their historical experimental release scope.
Versioned candidate entries describe their intended release scope; the
existence of a changelog entry alone does not establish publication.

## v0.2.0 Experimental

- Consolidate Test Suite V2 into three documented deployment profiles covering
  the two networking use cases, with shared contracts and guarded execution.
- Record [three-profile functional qualification](docs/testing/functional-qualification-results.md):
  Standalone Single-VTEP 11/11, Standalone Multi-VTEP 15/15, Kubernetes
  Multi-VTEP 17/17 on the exact qualified source; exact cleanup and independent
  acceptance completed. This is not a new qualification of the historical release.
- Document the [E2E Quick Start](docs/testing/quick-start.md), observed
  preparation/run measurements and [actual sequence-to-log correspondence](docs/testing/functional-qualification-log-map.md).
- Maintain GoBGP as the selected control plane, OVN/OVS as the workload
  dataplane, and the scoped Netlink-programmed Type-2 integration.
- Record the [bounded Go verification campaign](docs/testing/publication-go-results.md): 1185/1216 original events with direct PASS evidence, 3 blocked and 28 deferred; seven product builds passed. No new live qualification is claimed.
- Retain the experimental security and deployment limitations, including
  owner-assisted fresh-VM preparation and deferred independent reproduction.
  See [publication-readiness scope](docs/release/publication-readiness.md).

See [the release notes](docs/release/v0.2.0.md).

## v0.1.0 Experimental

- Selects the Netlink-programmed EVPN integration for the candidate profile.
- Keeps GoBGP as the BGP/EVPN control plane and OVN/OVS as the workload
  forwarding dataplane.
- Requires root:root Unix peer authentication for the real OVN/OVS plus
  Linux-veth CNI transport, independent of optional continuity checks.
- Provides isolated lab scenarios for secondary-CNI, external Type-2/VXLAN
  and restart recovery.
- Retains direct OVSDB code for maintenance and testing only; advanced OVSDB
  acceptance is deferred.
- Does not claim production readiness, arbitrary foreign-state preservation,
  missed-DEL/orphan recovery, or Kubernetes API-outage acceptance.

See [the release notes](docs/release/v0.1.0.md).
