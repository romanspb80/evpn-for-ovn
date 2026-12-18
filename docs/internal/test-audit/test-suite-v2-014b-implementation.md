# EVPN-REVIEW-014B: implementation status — COMPLETE

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Closure:** Lab A is `LAB_A_COMMITTED_SOURCE_QUALIFIED` for commit
`57e09d2484c3def7e65bd4cd509eace9ee05bca2`; see the
[qualification record](test-suite-v2-014b-qualification.md). This bounded result
is not full Test Suite V2 qualification, independent clean-room release
qualification or production readiness. EVPN-REVIEW-014C is ready to begin. The
sections below preserve the earlier partial-implementation history, including
statements that were true at their checkpoint.

EVPN-REVIEW-014B.1 adds the primary standalone topology and functional test
deliverables. The complete VM-C runner and independent semantic result
validator are still not implemented. The topology and setup/cleanup/test
entrypoints are concrete; live forwarding, complete live runtime identity and
authorization qualification remain pending.

## 014B.3 engineering smoke readiness

At the 014B.3 checkpoint, status was `WAITING_FOR_OWNER_AUTHORIZATION` for
the actual live environment. The implementation was ready for a manually
prepared and explicitly authorized host, but the development host was not
disposable and had no Docker daemon. That status was not live or release
qualification.
The later [Engineering Run #6](../../known-issues/engineering-findings.md#lab-a-cli-alignment-and-engineering-run-6)
passed the mandatory GoBGP readiness gate as inferred from control flow, then
failed setup; full Lab A qualification remains pending.

The independent survivor is now a local OVN endpoint:
`lab-a-survivor`, MAC `02:00:00:fa:00:0b`, IP `10.100.1.11`. Its LSP has an
independent UUID and veth. Withdrawal retains only this endpoint in policy;
the selected `lab-a-local` endpoint is withdrawn exactly.

## 014B.2 corrections

Synthetic product state was removed:

* setup no longer installs the remote MAC/IP FDB or neighbor.
* setup no longer installs the external endpoint FDB for the selected route.
* setup no longer executes `ovs-ofctl del-flows br-int` or writes the br-int
  pipeline.
* setup no longer installs the OVS VXLAN interface manually; the
  standalone remote Netlink importer owns that interface and is asserted
  only after reconciliation.

Native OVN is preserved: the local workload veth is attached to br-int with
the OVN Port_Binding identity `external_ids:iface-id=lab-a-local`. The
Containerlab node has one explicit management network and one underlay link.
OVN 26.09 startup is retained; the external tunnel is discovered from the
actual OVS Interface inventory and matched to its remote IP/ofport.

The test uses the maintained `tools/e2e/external_frr.py` VXLAN decoder for
binary PCAP evidence and existing FRR/GoBGP JSON parsing conventions. It no
longer compares MAC/IP dictionaries alone: duplicate GoBGP paths are
complete identities and conflicting paths fail. OVS flow records are parsed,
and counters are compared only on the exact resolved tunnel ofport. The
live capture path starts each tcpdump with a recorded PID and copies PCAP via
`docker cp`; it does not use `killall`.

Survivor coverage uses two lightweight external namespaces:
`lab-a-external` and `lab-a-survivor` with MACs/IPs `02:00:00:fa:00:65 /
10.100.1.101` and `02:00:00:fa:00:66 / 10.100.1.102`. The lifecycle test
withdraws only the selected local route and requires both survivor route
identity and survivor traffic to remain. Re-add requires a new UUID and
restored attributed dataplane verification.

## Lab A topology and functional test

`tests/e2e/v2/standalone/topology.clab.yml` defines exactly two Linux nodes:
`ovn` and `external`, linked on one point-to-point underlay. The OVN node uses
the existing source-built OVN/OVS image interface and the external node uses
the digest-pinned FRR image. The directory contains actual GoBGP, FRR, exporter,
remote-import, standalone-runtime and endpoint-policy JSON/configuration.

`setup.sh` is a mutating, fail-closed prepared-lab entrypoint. It requires a
private 0600 authorization file and private 0700 evidence directory, validates
scope/expiry/one-use nonce, host/boot/Docker identities and pinned GoBGP
executables, atomically consumes the authorization, deploys the exact
`evpn-lab-a` topology and configures OVN/OVS, FRR and the standalone agent/
GoBGP processes. It is manual safety support, not VM-C qualification.

`test_standalone.py` is the functional test. In read-only baseline mode it
asserts GoBGP Established state, exact local/remote GoBGP and independent FRR
Type-2 identities, owned Netlink FDB/neighbor state, one external OVS tunnel,
remote flow identity and both tunnel RX/TX counter advancement. With
`--execute` and authorization it revokes the exact local policy revision,
checks route absence and exact export-journal UUID removal, preserves the
remote survivor, re-adds with a new receipt/UUID and rechecks restored
GoBGP/FRR routes. Packet capture commands collect attributed underlay PCAP
at both ends; packet semantic decoding is an existing live observation
boundary and is not claimed by offline mocks. Local OVS endpoint-flow count
is not used as an acceptance requirement.

`cleanup.sh` requires the exact ownership receipt and invokes Containerlab
only for the exact `evpn-lab-a` topology, then independently checks the two
receipt-bound containers. This is a prepared-lab cleanup primitive, not live
qualification or host destruction.

## What exists

`tools/e2e/v2/artifacts.py` checks an explicitly supplied source commit and
archive SHA-256 using `build_provenance.source_record`, verifies a separately
pinned OVN receipt using `ovn_image.validate_receipt`, requires independently
supplied OVN image reference/ID and a digest-qualified FRR reference, and
hashes the supplied executable Node-Agent and GoBGP files. It rejects missing,
changed, symlinked or mismatched local inputs. It reports
`local-input-check-not-runtime-identity`, not PASS for a lab. For an unpacked
source tree, `source_record` uses `EVPN_SOURCE_ARCHIVE_PATH` and
`EVPN_SOURCE_PROVENANCE_PATH`; for a checkout it rejects a dirty worktree.
The receipt is an unsigned local record, not a publisher signature.

`tools/e2e/v2/test_artifacts.py` exercises the real artifact check and CLI
with a temporary unpacked archive, actual receipt validator and synthetic
executables, including source/content/identity negatives. The dirty-source
CLI case mocks the existing source validator; the other selected existing
test exercises the actual source archive verifier. These checks do not prove
the files used by a future container or process are the files inspected here.
Future runtime and mutation-boundary checks must revalidate them.

## Concrete missing dependencies

The only identified standalone smoke entrypoint,
`tools/lib/standalone-export-smoke-test.sh`, is sourced by the
Operator/Kind runner and relies on an existing Kubernetes pod, OVN runtime,
CNI-created LSP, FRR helpers and provider configuration. It does not provide
a self-contained non-Kind OVN chassis, endpoint, underlay, VTEP and teardown.
`tools/e2e/external_frr.py` similarly inherits the Kind/Geneve fixture; its
`decode_vxlan` is reusable but importing the fixture is not authorization or
topology creation. The existing Containerlab lifecycle is an independently
callable unguarded privileged path, and its lease is not host authorization.
The standalone agent additionally requires protected endpoint authorization,
durable fence/journal, current NB/SB binding and a locally attested GoBGP Unix
peer with actual process/executable/config identity.

A safe completion needs an independently executable non-Kubernetes fixture,
actual OVN/OVS dataplane configuration, explicit authorized creation and
scoped deletion, plus route/receipt/packet/flow observations. It also needs
host/run/boot/daemon authorization and its real mutation-boundary enforcement,
conflict/disk preflight, interruption handling, semantic results and independent
absence/foreign-state verification. None can be inferred from this artifact
check or obtained safely by calling the unguarded legacy CLI. The next
implementation step is to implement that guarded Lab A boundary and fixture,
then connect this check and verify the actual runtime identities. There is no
working Lab A invocation or old-to-new executable mapping yet.

## Offline verification and accounting

Baseline HEAD was `d0cced5a944dad3386b7c477f2e0b8ab4c5d4c74`; existing dirty
worktree and untracked audit/design files were preserved.

* `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/e2e/v2 -p 'test_*.py' -v`: **6 passed, 0 failed, 0 skipped**.
* `PYTHONPATH=tools/e2e PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v test_build_provenance.ProvenanceTests.test_archive_source_checks_contents_paths_and_executable_bits test_ovn_image.ImageSelectionTests.test_archive_rejects_retargeted_tag_and_bad_config`: **2 passed, 0 failed, 0 skipped**.
* `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests/e2e/v2/standalone -p 'test_*.py' -v`: **7 passed, 0 failed, 0 skipped**.
* After 014B.2 correction: **9 passed, 0 failed, 0 skipped**.
* 014B.3 engineering-smoke correction: **9 passed, 0 failed, 0 skipped**.
* Reused FRR/PCAP validator tests: **11 passed, 0 failed, 0 skipped**.
* Artifact checker: **6 passed, 0 failed, 0 skipped**.
* `bash -n tests/e2e/v2/standalone/setup.sh tests/e2e/v2/standalone/cleanup.sh`: success.
* Topology YAML and referenced JSON configs parsed successfully; `speaker.json.template` and JSON values passed JSON decoding.
* `python3 -B tools/e2e/v2/artifacts.py --help`: success.
* `python3 -B tools/e2e/v2/artifacts.py`: exits 2 for missing arguments.
* `python3 -B -c 'from pathlib import Path; files=(Path("tools/e2e/v2/artifacts.py"), Path("tools/e2e/v2/test_artifacts.py")); [compile(f.read_bytes(), str(f), "exec") for f in files]; print("Syntax OK")'`: success without bytecode generation.
* `git diff --check`: success for tracked changes. IDE build reported success
  with limited diagnostics; no live/build-image action was performed.

Added standalone source/config/test: **1839 physical lines** across topology,
configs, shared context, setup/cleanup and tests after the 014B.2 correction.
The separately added artifact checker remains 114 source lines and 143 test
lines. Existing source/test lines modified or removed for this package: **0**.
No legacy declarations or
infrastructure were removed. The prior 16-hour report remains the only time
reference; resource savings, phase times and disk use are unknown.

## Qualification and retirement

The [qualification notes](test-suite-v2-014b-qualification.md) document the
one actual input-check command, and explicitly block live commands until the
runner exists. Two separately authorized independent clean-room runs on the
same final candidate commit, distinct host/run identities and evidence, and
actual product/security/cleanup evidence remain required for release-level
qualification (014F); they are not required for the bounded Lab A closure.

Portions of `tools/lib/standalone-export-smoke-test.sh` and corresponding
historical Type-2 gates are only conditional candidates: current consumers,
co-host isolation, coverage, real replacement, invocation mapping and live
qualification remain unresolved. `applyRoutes` and other shared consumers
remain untouched. The VM CLI, Vagrant files and VM tests cannot retire after
Lab A alone. D01/D02 remain `APPROVED_NOT_IMPLEMENTED`; global Phase A stays
open. No release criteria changed.
