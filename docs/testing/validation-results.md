# Validation results

Validation results apply only to their documented source, inputs, topology and
observations. They are distinct from intended use cases, current procedures
and Test Suite V2 qualification.

- **Three-profile functional qualification (2026-12-17/18):** [43/43 PASS](functional-qualification-results.md) on commit `078bf472f19f9c7f6ea797e62b50525181267096`, with three consumed attempts, exact cleanup and independent acceptance. The [actual sequence-to-log map](functional-qualification-log-map.md) covers 118 rows.
- **Publication candidate Go verification (2026-12-18):** [1185 PASS, 3 BLOCKED, 28 DEFERRED](publication-go-results.md) reconciled against 1216 original Go test events on the separately tested candidate tree, across the full and supplemental campaigns. Seven product builds passed. This is neither a fresh three-profile functional qualification nor production qualification.
- **Standalone Single-VTEP (Test Suite V2):** one bounded committed-source qualification of the
  standalone Single-VTEP `standalone-type2` scenario passed on commit
  `57e09d2484c3def7e65bd4cd509eace9ee05bca2`, covering control-plane,
  forwarding, withdrawal/re-add and exact cleanup. It does not qualify either Multi-VTEP profile, does not constitute full Test Suite V2 or independent clean-room
  release qualification, and leaves the historical v0.1.0 release claims
  unchanged. See the [deployment profiles](README.md#test-suite-v2-deployment-profiles).
- All three V2 profiles subsequently passed their respective engineering live
  verification and independent acceptance (11, 15 and 17 contracts). See the
  [V2 implementation record](../../tests/e2e/v2/README.md). These are
  source-specific engineering results, not final functional qualification of the
  consolidated source, including the renamed runtime resources and current
  GoBGP baseline. The subsequent functional qualification record is listed above.
- **Initial functional qualification candidate** (`a36b8b4067761317b5c5e0ec5f1d0cba36ed7e8b`,
  2026-12-17): Standalone Single-VTEP passed 11/11; Standalone Multi-VTEP
  failed TSV2-C001/C002/C003 and was stopped, independently cleaned up and
  preserved with final acceptance `INCOMPLETE`. Kubernetes Multi-VTEP was
  not executed in this qualification campaign. See the
  [external FRR fixture finding](../known-issues/engineering-findings.md#014f4-external-frr-advertisement-scope).
  This attempt did not qualify the corrective candidate; the later functional qualification record above did.
- The [two-chassis record](../internal/validation-history/two-chassis.md)
  documents a bounded directly peered fixture with an OVN domain and a
  common NBDB/SBDB control plane. It does not establish a distinct external EVPN domain.
- The [external-fabric evidence](../internal/validation-history/external-evpn-fabric.md)
  records bounded external-peer and forwarding checks, failures and remaining
  acceptance gaps.
- The [Operator record](../internal/validation-history/operator-acceptance.md)
  documents bounded per-worker external forwarding, not full Multi-VTEP
  lifecycle qualification.
- The [release acceptance record](../internal/validation-history/release-evidence.md)
  preserves reported outcomes and source qualifications. The final revised
  v0.1.0 inventory, exact tested source and evidence bundle are unavailable.

The [maintainer validation index](../internal/validation-history/README.md)
retains the complete provenance and result evolution. Use the
[Testing Guide](../../TESTING_GUIDE.md) for current procedures, not the
recorded outcomes. The separately tracked Test Suite V2 design and
qualification do not turn an earlier result into a current PASS.
