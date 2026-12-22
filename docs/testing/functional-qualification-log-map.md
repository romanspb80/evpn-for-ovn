<a id="014f-actual-sequence-to-log-correspondence"></a>

# Actual sequence-to-log correspondence

The original evidence belongs to the final three-profile functional qualification
(historical campaign `014F`); the original event identities and row mappings
are retained unchanged.

The [functional qualification record](functional-qualification-results.md) identifies
the exact source and owner-retained review archive. All 118 rows of the three
[profile sequence diagrams](v2-profile-execution.md) were matched to actual
events in that archive (29 + 37 + 52). This is an evidence review, not a new
live execution.

Each table uses the row order in
[sequence-sources.json](diagrams/sequence-sources.json). References are
one-based lines of the filtered JSONL records under the profile directory
inside the review ZIP, not the original console line numbers. Paired events
match operation identity, phase, sequence and applicable step/stage. The
Kubernetes owner RUN brackets the guest stream: owner transfer, preflight
and RUN.START precede guest events; owner RUN.END, export and host replay
follow them. Do not globally sort independent clocks. Nested elapsed times
overlap and must not be added as wall time.

## Follow along with highlighted logs

Use the existing read-only viewer on your actual console logs; for example:

```bash
python3 -B tests/e2e/v2/show_events.py "$LIVE_LOG" --color always --summary
```

For the retained review ZIP, extract into a private directory first. Its
filtered JSONL lines contain JSON without the console prefix, so prepend
`V2_EVENT ` for replay into the viewer, in the order listed below. No lab
or authorization is needed for this read-only operation.

```bash
# From the repository root, with REVIEW_DIR pointing to the extracted review:
sed 's/^/V2_EVENT /' "$REVIEW_DIR"/standalone-single-vtep/events-{setup,baseline,execute,cleanup}.jsonl |
    python3 -B tests/e2e/v2/show_events.py - --color always --summary
sed 's/^/V2_EVENT /' "$REVIEW_DIR"/standalone-multi-vtep/events-{setup,baseline,execute,cleanup}.jsonl |
    python3 -B tests/e2e/v2/show_events.py - --color always --summary
sed 's/^/V2_EVENT /' "$REVIEW_DIR"/kubernetes-multi-vtep/events-{owner,guest}.jsonl |
    python3 -B tests/e2e/v2/show_events.py - --color always --summary
```

With `--color never --summary` the three rendered views reproduced the
retained `correlated-events.log` files byte for byte: 91, 110 and 136 records
respectively (337 total), zero malformed. ANSI color highlights event/step IDs
and status; it is not acceptance. STARTED and RETURNED describe boundaries,
not proofs of successful forwarding. Final acceptance is independently checked.

The generic [case engine diagram](diagrams/case-engine.svg) is conditional,
not an additional sequential live scenario. CASE.START/END, CASE.REUSE and
NOT_RUN were observed. Kubernetes C010 and C011 were initially NOT_EXECUTED
in the case workflow and finalized as PASSED only by independent acceptance.
The following diagrams describe instrumented operations, not individual
network packets. Follow the actual evidence for each contract.

## Standalone Single-VTEP

[Sequence diagram](diagrams/standalone-single-vtep.svg) · 29/29 rows observed.

| Row | Diagram action | Registered marker | Actual records (file:line — status, elapsed if recorded) |
|---:|---|---|---|
| 1 | Launch authorized setup | `V2.PHASE.START/END · phase=setup` | `events-setup.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-setup.jsonl:15` — `V2.PHASE.END` `EXIT_ZERO`, 11420 ms |
| 2 | Check independent execution boundary | `V2.SETUP.CHECKPOINT · stage=execution-boundary-verification` | `events-setup.jsonl:2` — `V2.SETUP.CHECKPOINT stage=execution-boundary-verification` `STARTED` |
| 3 | Verify inputs before topology changes | `V2.SETUP.CHECKPOINT · stage=artifact-input-validation` | `events-setup.jsonl:3` — `V2.SETUP.CHECKPOINT stage=artifact-input-validation` `STARTED` |
| 4 | Reserve one authorized attempt | `V2.SETUP.CHECKPOINT · stage=attempt-budget-reservation` | `events-setup.jsonl:6` — `V2.SETUP.CHECKPOINT stage=attempt-budget-reservation` `STARTED` |
| 5 | Start owned topology deployment | `V2.SETUP.CHECKPOINT · stage=containerlab-deploy` | `events-setup.jsonl:8` — `V2.SETUP.CHECKPOINT stage=containerlab-deploy` `STARTED` |
| 6 | Run read-only baseline; observe control plane | `V2.PHASE.START/END · phase=baseline` | `events-baseline.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-baseline.jsonl:19` — `V2.PHASE.END` `EXIT_ZERO`, 468 ms |
| 7 | Observe baseline EVPN sessions and routes | `V2.STEP.START/END · CONTROL.BASELINE` | `events-baseline.jsonl:5` — `V2.STEP.START CONTROL.BASELINE` `STARTED`; `events-baseline.jsonl:6` — `V2.STEP.END CONTROL.BASELINE` `RETURNED`, 241 ms |
| 8 | Persist baseline suite and profile results | `V2.EVIDENCE.WRITTEN · phase=baseline` | `events-baseline.jsonl:18` — `V2.EVIDENCE.WRITTEN` `RETURNED` |
| 9 | Launch authorized functional execution | `V2.PHASE.START/END · phase=execute` | `events-execute.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-execute.jsonl:53` — `V2.PHASE.END` `EXIT_ZERO`, 29584 ms |
| 10 | Observe baseline EVPN sessions and routes | `V2.STEP.START/END · CONTROL.BASELINE` | `events-execute.jsonl:5` — `V2.STEP.START CONTROL.BASELINE` `STARTED`; `events-execute.jsonl:6` — `V2.STEP.END CONTROL.BASELINE` `RETURNED`, 218 ms |
| 11 | Prime workload learning | `V2.STEP.START/END · FORWARD.LEARN` | `events-execute.jsonl:7` — `V2.STEP.START FORWARD.LEARN` `STARTED`; `events-execute.jsonl:8` — `V2.STEP.END FORWARD.LEARN` `RETURNED`, 4283 ms |
| 12 | Observe active GoBGP/FRR EVPN routes and import | `V2.STEP.START/END · CONTROL.ACTIVE` | `events-execute.jsonl:9` — `V2.STEP.START CONTROL.ACTIVE` `STARTED`; `events-execute.jsonl:10` — `V2.STEP.END CONTROL.ACTIVE` `RETURNED`, 307 ms |
| 13 | Recheck active control plane in forwarding case | `V2.STEP.START/END · CONTROL.ACTIVE` | `events-execute.jsonl:15` — `V2.STEP.START CONTROL.ACTIVE` `STARTED`; `events-execute.jsonl:16` — `V2.STEP.END CONTROL.ACTIVE` `RETURNED`, 282 ms |
| 14 | Observe owned tunnel, FDB and neighbor state | `V2.STEP.START/END · FORWARD.OWNED` | `events-execute.jsonl:17` — `V2.STEP.START FORWARD.OWNED` `STARTED`; `events-execute.jsonl:18` — `V2.STEP.END FORWARD.OWNED` `RETURNED`, 1124 ms |
| 15 | Capture and attribute workload forwarding | `V2.STEP.START/END · FORWARD.PACKETS` | `events-execute.jsonl:19` — `V2.STEP.START FORWARD.PACKETS` `STARTED`; `events-execute.jsonl:20` — `V2.STEP.END FORWARD.PACKETS` `RETURNED`, 5336 ms |
| 16 | Remove selected endpoint | `V2.STEP.START/END · ENDPOINT.REMOVE` | `events-execute.jsonl:25` — `V2.STEP.START ENDPOINT.REMOVE` `STARTED`; `events-execute.jsonl:26` — `V2.STEP.END ENDPOINT.REMOVE` `RETURNED`, 1210 ms |
| 17 | Observe withdrawn EVPN routes | `V2.STEP.START/END · ENDPOINT.WITHDRAW_RIB` | `events-execute.jsonl:27` — `V2.STEP.START ENDPOINT.WITHDRAW_RIB` `STARTED`; `events-execute.jsonl:28` — `V2.STEP.END ENDPOINT.WITHDRAW_RIB` `RETURNED`, 475 ms |
| 18 | Observe owned state after withdrawal | `V2.STEP.START/END · ENDPOINT.WITHDRAW_STATE` | `events-execute.jsonl:29` — `V2.STEP.START ENDPOINT.WITHDRAW_STATE` `STARTED`; `events-execute.jsonl:30` — `V2.STEP.END ENDPOINT.WITHDRAW_STATE` `RETURNED`, 0 ms |
| 19 | Observe survivor forwarding | `V2.STEP.START/END · ENDPOINT.SURVIVOR` | `events-execute.jsonl:31` — `V2.STEP.START ENDPOINT.SURVIVOR` `STARTED`; `events-execute.jsonl:32` — `V2.STEP.END ENDPOINT.SURVIVOR` `RETURNED`, 5336 ms |
| 20 | Observe unrelated witnesses during withdrawal | `V2.STEP.START/END · ENDPOINT.WITHDRAW_WITNESSES` | `events-execute.jsonl:33` — `V2.STEP.START ENDPOINT.WITHDRAW_WITNESSES` `STARTED`; `events-execute.jsonl:34` — `V2.STEP.END ENDPOINT.WITHDRAW_WITNESSES` `RETURNED`, 266 ms |
| 21 | Recreate selected endpoint | `V2.STEP.START/END · ENDPOINT.RECREATE` | `events-execute.jsonl:35` — `V2.STEP.START ENDPOINT.RECREATE` `STARTED`; `events-execute.jsonl:36` — `V2.STEP.END ENDPOINT.RECREATE` `RETURNED`, 2015 ms |
| 22 | Observe restored EVPN routes | `V2.STEP.START/END · ENDPOINT.RESTORE_RIB` | `events-execute.jsonl:37` — `V2.STEP.START ENDPOINT.RESTORE_RIB` `STARTED`; `events-execute.jsonl:38` — `V2.STEP.END ENDPOINT.RESTORE_RIB` `RETURNED`, 281 ms |
| 23 | Observe restored forwarding | `V2.STEP.START/END · ENDPOINT.RESTORE_PACKETS` | `events-execute.jsonl:39` — `V2.STEP.START ENDPOINT.RESTORE_PACKETS` `STARTED`; `events-execute.jsonl:40` — `V2.STEP.END ENDPOINT.RESTORE_PACKETS` `RETURNED`, 5407 ms |
| 24 | Observe restored owned state | `V2.STEP.START/END · ENDPOINT.RESTORE_STATE` | `events-execute.jsonl:41` — `V2.STEP.START ENDPOINT.RESTORE_STATE` `STARTED`; `events-execute.jsonl:42` — `V2.STEP.END ENDPOINT.RESTORE_STATE` `RETURNED`, 1149 ms |
| 25 | Observe unrelated witnesses after restore | `V2.STEP.START/END · ENDPOINT.RESTORE_WITNESSES` | `events-execute.jsonl:43` — `V2.STEP.START ENDPOINT.RESTORE_WITNESSES` `STARTED`; `events-execute.jsonl:44` — `V2.STEP.END ENDPOINT.RESTORE_WITNESSES` `RETURNED`, 216 ms |
| 26 | Persist suite and profile results | `V2.EVIDENCE.WRITTEN` | `events-execute.jsonl:52` — `V2.EVIDENCE.WRITTEN` `RETURNED` |
| 27 | Begin ownership-aware cleanup subprocess | `V2.CLEANUP.START` | `events-cleanup.jsonl:1` — `V2.CLEANUP.START` `STARTED` |
| 28 | Run existing independent acceptance | `V2.ACCEPTANCE.START/END` | `events-cleanup.jsonl:2` — `V2.ACCEPTANCE.START` `STARTED`; `events-cleanup.jsonl:3` — `V2.ACCEPTANCE.END` `PASS`, 106 ms |
| 29 | Cleanup subprocess exits | `V2.CLEANUP.END` | `events-cleanup.jsonl:4` — `V2.CLEANUP.END` `EXIT_ZERO`, 1349 ms |

## Standalone Multi-VTEP

[Sequence diagram](diagrams/standalone-multi-vtep.svg) · 37/37 rows observed.

| Row | Diagram action | Registered marker | Actual records (file:line — status, elapsed if recorded) |
|---:|---|---|---|
| 1 | Launch authorized setup | `V2.PHASE.START/END · phase=setup` | `events-setup.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-setup.jsonl:9` — `V2.PHASE.END` `EXIT_ZERO`, 13393 ms |
| 2 | Check independent execution boundary | `V2.SETUP.CHECKPOINT · stage=execution-boundary-verification` | `events-setup.jsonl:2` — `V2.SETUP.CHECKPOINT stage=execution-boundary-verification` `STARTED` |
| 3 | Verify inputs before topology changes | `V2.SETUP.CHECKPOINT · stage=artifact-input-validation` | `events-setup.jsonl:3` — `V2.SETUP.CHECKPOINT stage=artifact-input-validation` `STARTED` |
| 4 | Reserve one authorized attempt | `V2.SETUP.CHECKPOINT · stage=attempt-budget-reservation` | `events-setup.jsonl:6` — `V2.SETUP.CHECKPOINT stage=attempt-budget-reservation` `STARTED` |
| 5 | Start owned topology deployment | `V2.SETUP.CHECKPOINT · stage=containerlab-deploy` | `events-setup.jsonl:8` — `V2.SETUP.CHECKPOINT stage=containerlab-deploy` `STARTED` |
| 6 | Run read-only baseline; observe control plane | `V2.PHASE.START/END · phase=baseline` | `events-baseline.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-baseline.jsonl:23` — `V2.PHASE.END` `EXIT_ZERO`, 1005 ms |
| 7 | Observe baseline EVPN sessions and routes | `V2.STEP.START/END · CONTROL.BASELINE` | `events-baseline.jsonl:5` — `V2.STEP.START CONTROL.BASELINE` `STARTED`; `events-baseline.jsonl:6` — `V2.STEP.END CONTROL.BASELINE` `RETURNED`, 354 ms |
| 8 | Persist baseline suite and profile results | `V2.EVIDENCE.WRITTEN · phase=baseline` | `events-baseline.jsonl:22` — `V2.EVIDENCE.WRITTEN` `RETURNED` |
| 9 | Launch authorized functional execution | `V2.PHASE.START/END · phase=execute` | `events-execute.jsonl:1` — `V2.PHASE.START` `STARTED`; `events-execute.jsonl:74` — `V2.PHASE.END` `EXIT_ZERO`, 61978 ms |
| 10 | Observe baseline EVPN sessions and routes | `V2.STEP.START/END · CONTROL.BASELINE` | `events-execute.jsonl:5` — `V2.STEP.START CONTROL.BASELINE` `STARTED`; `events-execute.jsonl:6` — `V2.STEP.END CONTROL.BASELINE` `RETURNED`, 366 ms |
| 11 | Prime workload learning | `V2.STEP.START/END · FORWARD.LEARN` | `events-execute.jsonl:7` — `V2.STEP.START FORWARD.LEARN` `STARTED`; `events-execute.jsonl:8` — `V2.STEP.END FORWARD.LEARN` `RETURNED`, 9771 ms |
| 12 | Observe active GoBGP/FRR EVPN routes and import | `V2.STEP.START/END · CONTROL.ACTIVE` | `events-execute.jsonl:9` — `V2.STEP.START CONTROL.ACTIVE` `STARTED`; `events-execute.jsonl:10` — `V2.STEP.END CONTROL.ACTIVE` `RETURNED`, 562 ms |
| 13 | Recheck active control plane in forwarding case | `V2.STEP.START/END · CONTROL.ACTIVE` | `events-execute.jsonl:15` — `V2.STEP.START CONTROL.ACTIVE` `STARTED`; `events-execute.jsonl:16` — `V2.STEP.END CONTROL.ACTIVE` `RETURNED`, 498 ms |
| 14 | Observe owned tunnel, FDB and neighbor state | `V2.STEP.START/END · FORWARD.OWNED` | `events-execute.jsonl:17` — `V2.STEP.START FORWARD.OWNED` `STARTED`; `events-execute.jsonl:18` — `V2.STEP.END FORWARD.OWNED` `RETURNED`, 2184 ms |
| 15 | Capture and attribute workload forwarding | `V2.STEP.START/END · FORWARD.PACKETS` | `events-execute.jsonl:19` — `V2.STEP.START FORWARD.PACKETS` `STARTED`; `events-execute.jsonl:20` — `V2.STEP.END FORWARD.PACKETS` `RETURNED`, 11609 ms |
| 16 | Remove selected endpoint | `V2.STEP.START/END · ENDPOINT.REMOVE` | `events-execute.jsonl:27` — `V2.STEP.START ENDPOINT.REMOVE` `STARTED`; `events-execute.jsonl:28` — `V2.STEP.END ENDPOINT.REMOVE` `RETURNED`, 2320 ms |
| 17 | Observe withdrawn EVPN routes | `V2.STEP.START/END · ENDPOINT.WITHDRAW_RIB` | `events-execute.jsonl:29` — `V2.STEP.START ENDPOINT.WITHDRAW_RIB` `STARTED`; `events-execute.jsonl:30` — `V2.STEP.END ENDPOINT.WITHDRAW_RIB` `RETURNED`, 814 ms |
| 18 | Observe owned state after withdrawal | `V2.STEP.START/END · ENDPOINT.WITHDRAW_STATE` | `events-execute.jsonl:31` — `V2.STEP.START ENDPOINT.WITHDRAW_STATE` `STARTED`; `events-execute.jsonl:32` — `V2.STEP.END ENDPOINT.WITHDRAW_STATE` `RETURNED`, 0 ms |
| 19 | Observe survivor forwarding | `V2.STEP.START/END · ENDPOINT.SURVIVOR` | `events-execute.jsonl:33` — `V2.STEP.START ENDPOINT.SURVIVOR` `STARTED`; `events-execute.jsonl:34` — `V2.STEP.END ENDPOINT.SURVIVOR` `RETURNED`, 6566 ms |
| 20 | Observe unrelated witnesses (including sibling where applicable) | `V2.STEP.START/END · ENDPOINT.WITHDRAW_WITNESSES` | `events-execute.jsonl:35` — `V2.STEP.START ENDPOINT.WITHDRAW_WITNESSES` `STARTED`; `events-execute.jsonl:36` — `V2.STEP.END ENDPOINT.WITHDRAW_WITNESSES` `RETURNED`, 239 ms |
| 21 | Recreate selected endpoint | `V2.STEP.START/END · ENDPOINT.RECREATE` | `events-execute.jsonl:37` — `V2.STEP.START ENDPOINT.RECREATE` `STARTED`; `events-execute.jsonl:38` — `V2.STEP.END ENDPOINT.RECREATE` `RETURNED`, 2188 ms |
| 22 | Observe restored EVPN routes | `V2.STEP.START/END · ENDPOINT.RESTORE_RIB` | `events-execute.jsonl:39` — `V2.STEP.START ENDPOINT.RESTORE_RIB` `STARTED`; `events-execute.jsonl:40` — `V2.STEP.END ENDPOINT.RESTORE_RIB` `RETURNED`, 531 ms |
| 23 | Observe restored forwarding | `V2.STEP.START/END · ENDPOINT.RESTORE_PACKETS` | `events-execute.jsonl:41` — `V2.STEP.START ENDPOINT.RESTORE_PACKETS` `STARTED`; `events-execute.jsonl:42` — `V2.STEP.END ENDPOINT.RESTORE_PACKETS` `RETURNED`, 9011 ms |
| 24 | Observe restored owned state | `V2.STEP.START/END · ENDPOINT.RESTORE_STATE` | `events-execute.jsonl:43` — `V2.STEP.START ENDPOINT.RESTORE_STATE` `STARTED`; `events-execute.jsonl:44` — `V2.STEP.END ENDPOINT.RESTORE_STATE` `RETURNED`, 2263 ms |
| 25 | Observe restored unrelated and sibling witnesses | `V2.STEP.START/END · ENDPOINT.RESTORE_WITNESSES` | `events-execute.jsonl:45` — `V2.STEP.START ENDPOINT.RESTORE_WITNESSES` `STARTED`; `events-execute.jsonl:46` — `V2.STEP.END ENDPOINT.RESTORE_WITNESSES` `RETURNED`, 251 ms |
| 26 | Restart selected Node-Agent | `V2.STEP.START/END · RECOVERY.RESTART` | `events-execute.jsonl:52` — `V2.STEP.START RECOVERY.RESTART` `STARTED`; `events-execute.jsonl:53` — `V2.STEP.END RECOVERY.RESTART` `RETURNED`, 620 ms |
| 27 | Wait for replacement Node-Agent process | `V2.STEP.START/END · RECOVERY.PROCESS` | `events-execute.jsonl:54` — `V2.STEP.START RECOVERY.PROCESS` `STARTED`; `events-execute.jsonl:55` — `V2.STEP.END RECOVERY.PROCESS` `RETURNED`, 431 ms |
| 28 | Observe replacement runtime attestation | `V2.STEP.START/END · RECOVERY.ATTEST` | `events-execute.jsonl:56` — `V2.STEP.START RECOVERY.ATTEST` `STARTED`; `events-execute.jsonl:57` — `V2.STEP.END RECOVERY.ATTEST` `RETURNED`, 767 ms |
| 29 | Observe speaker continuity | `V2.STEP.START/END · RECOVERY.SPEAKER` | `events-execute.jsonl:58` — `V2.STEP.START RECOVERY.SPEAKER` `STARTED`; `events-execute.jsonl:59` — `V2.STEP.END RECOVERY.SPEAKER` `RETURNED`, 64 ms |
| 30 | Observe import state after restart | `V2.STEP.START/END · RECOVERY.IMPORT` | `events-execute.jsonl:60` — `V2.STEP.START RECOVERY.IMPORT` `STARTED`; `events-execute.jsonl:61` — `V2.STEP.END RECOVERY.IMPORT` `RETURNED`, 492 ms |
| 31 | Observe recovered EVPN routes | `V2.STEP.START/END · RECOVERY.RIB` | `events-execute.jsonl:62` — `V2.STEP.START RECOVERY.RIB` `STARTED`; `events-execute.jsonl:63` — `V2.STEP.END RECOVERY.RIB` `RETURNED`, 520 ms |
| 32 | Observe recovered forwarding | `V2.STEP.START/END · RECOVERY.PACKETS` | `events-execute.jsonl:64` — `V2.STEP.START RECOVERY.PACKETS` `STARTED`; `events-execute.jsonl:65` — `V2.STEP.END RECOVERY.PACKETS` `RETURNED`, 5175 ms |
| 33 | Observe sibling witnesses after restart | `V2.STEP.START/END · RECOVERY.SIBLING` | `events-execute.jsonl:66` — `V2.STEP.START RECOVERY.SIBLING` `STARTED`; `events-execute.jsonl:67` — `V2.STEP.END RECOVERY.SIBLING` `RETURNED`, 174 ms |
| 34 | Persist suite and profile results | `V2.EVIDENCE.WRITTEN` | `events-execute.jsonl:73` — `V2.EVIDENCE.WRITTEN` `RETURNED` |
| 35 | Begin ownership-aware cleanup subprocess | `V2.CLEANUP.START` | `events-cleanup.jsonl:1` — `V2.CLEANUP.START` `STARTED` |
| 36 | Run existing independent acceptance | `V2.ACCEPTANCE.START/END` | `events-cleanup.jsonl:2` — `V2.ACCEPTANCE.START` `STARTED`; `events-cleanup.jsonl:3` — `V2.ACCEPTANCE.END` `PASS`, 326 ms |
| 37 | Cleanup subprocess exits | `V2.CLEANUP.END` | `events-cleanup.jsonl:4` — `V2.CLEANUP.END` `EXIT_ZERO`, 1490 ms |

## Kubernetes Multi-VTEP

[Sequence diagram](diagrams/kubernetes-multi-vtep.svg) · 52/52 rows observed.

| Row | Diagram action | Registered marker | Actual records (file:line — status, elapsed if recorded) |
|---:|---|---|---|
| 1 | Transfer pinned source and inputs | `V2.TRANSFER.START/END` | `events-owner.jsonl:1` — `V2.TRANSFER.START` `STARTED`; `events-owner.jsonl:2` — `V2.TRANSFER.END` `RETURNED`, 1779 ms |
| 2 | Prepare and verify guest | `V2.PREFLIGHT.START/END · phase=guest-preparation` | `events-owner.jsonl:3` — `V2.PREFLIGHT.START` `STARTED`; `events-owner.jsonl:4` — `V2.PREFLIGHT.END` `RETURNED`, 1600 ms |
| 3 | Invoke one guarded guest run | `V2.RUN.START/END · phase=guest-run` | `events-owner.jsonl:5` — `V2.RUN.START` `STARTED`; `events-owner.jsonl:6` — `V2.RUN.END` `EXIT_ZERO`, 4025237 ms |
| 4 | Check guarded guest runtime | `V2.PREFLIGHT.START/END · phase=initial` | `events-guest.jsonl:3` — `V2.PREFLIGHT.START` `STARTED`; `events-guest.jsonl:4` — `V2.PREFLIGHT.END` `RETURNED`, 613 ms |
| 5 | Verify immutable inputs | `V2.STAGE.START/END · stage=verify-inputs` | `events-guest.jsonl:5` — `V2.STAGE.START stage=verify-inputs` `STARTED`; `events-guest.jsonl:6` — `V2.STAGE.END stage=verify-inputs` `RETURNED`, 173 ms |
| 6 | Prepare current-source OVN image | `V2.STAGE.START/END · stage=build-ovn-image` | `events-guest.jsonl:7` — `V2.STAGE.START stage=build-ovn-image` `STARTED`; `events-guest.jsonl:8` — `V2.STAGE.END stage=build-ovn-image` `RETURNED`, 40393 ms |
| 7 | Run Go helper tests | `V2.STAGE.START/END · stage=go-helper-tests` | `events-guest.jsonl:9` — `V2.STAGE.START stage=go-helper-tests` `STARTED`; `events-guest.jsonl:10` — `V2.STAGE.END stage=go-helper-tests` `RETURNED`, 4694 ms |
| 8 | Build current-source helper | `V2.STAGE.START/END · stage=build-sbdb-probe` | `events-guest.jsonl:11` — `V2.STAGE.START stage=build-sbdb-probe` `STARTED`; `events-guest.jsonl:12` — `V2.STAGE.END stage=build-sbdb-probe` `RETURNED`, 743 ms |
| 9 | Reserve one attempt in the D39 ledger | `V2.STEP.START/END · K8S.RESERVATION` | `events-guest.jsonl:13` — `V2.STEP.START K8S.RESERVATION` `STARTED`; `events-guest.jsonl:14` — `V2.STEP.END K8S.RESERVATION` `RETURNED`, 1 ms |
| 10 | Initialize the owned topology | `V2.STAGE.START/END · stage=initialize-topology` | `events-guest.jsonl:15` — `V2.STAGE.START stage=initialize-topology` `STARTED`; `events-guest.jsonl:16` — `V2.STAGE.END stage=initialize-topology` `RETURNED`, 190 ms |
| 11 | Build Agent and Operator image | `V2.STAGE.START/END · stage=build-agent-operator` | `events-guest.jsonl:17` — `V2.STAGE.START stage=build-agent-operator` `STARTED`; `events-guest.jsonl:18` — `V2.STAGE.END stage=build-agent-operator` `RETURNED`, 7600 ms |
| 12 | Provision Kind, Multus and secondary OVN | `V2.STAGE.START/END · stage=provision-kind-multus-ovn` | `events-guest.jsonl:19` — `V2.STAGE.START stage=provision-kind-multus-ovn` `STARTED`; `events-guest.jsonl:20` — `V2.STAGE.END stage=provision-kind-multus-ovn` `RETURNED`, 143307 ms |
| 13 | Complete guarded Kubernetes setup | `V2.STAGE.START/END · stage=guarded-setup` | `events-guest.jsonl:21` — `V2.STAGE.START stage=guarded-setup` `STARTED`; `events-guest.jsonl:22` — `V2.STAGE.END stage=guarded-setup` `RETURNED`, 306815 ms |
| 14 | Observe external Type-2 import per worker | `V2.STAGE.START/END · stage=external-type2-import` | `events-guest.jsonl:23` — `V2.STAGE.START stage=external-type2-import` `STARTED`; `events-guest.jsonl:24` — `V2.STAGE.END stage=external-type2-import` `RETURNED`, 3197 ms; `events-guest.jsonl:25` — `V2.STAGE.START stage=external-type2-import` `STARTED`; `events-guest.jsonl:26` — `V2.STAGE.END stage=external-type2-import` `RETURNED`, 3249 ms |
| 15 | Verify primary CNI before workloads | `V2.STAGE.START/END · stage=primary-before` | `events-guest.jsonl:27` — `V2.STAGE.START stage=primary-before` `STARTED`; `events-guest.jsonl:28` — `V2.STAGE.END stage=primary-before` `RETURNED`, 14257 ms |
| 16 | Enter unified V2 executable cases | `V2.STAGE.START/END · stage=execute-cases` | `events-guest.jsonl:29` — `V2.STAGE.START stage=execute-cases` `STARTED`; `events-guest.jsonl:110` — `V2.STAGE.END stage=execute-cases` `RETURNED`, 3471525 ms |
| 17 | Observe initial Operator reconciliation | `V2.STEP.START/END · K8S.OPERATOR` | `events-guest.jsonl:30` — `V2.STEP.START K8S.OPERATOR` `STARTED`; `events-guest.jsonl:31` — `V2.STEP.END K8S.OPERATOR` `RETURNED`, 14456 ms |
| 18 | Create initial secondary-CNI workloads | `V2.STEP.START/END · K8S.WORKLOADS` | `events-guest.jsonl:32` — `V2.STEP.START K8S.WORKLOADS` `STARTED`; `events-guest.jsonl:33` — `V2.STEP.END K8S.WORKLOADS` `RETURNED`, 116595 ms |
| 19 | Observe initial native export state | `V2.STEP.START/END · K8S.EXPORT` | `events-guest.jsonl:34` — `V2.STEP.START K8S.EXPORT` `STARTED`; `events-guest.jsonl:35` — `V2.STEP.END K8S.EXPORT` `RETURNED`, 6546 ms |
| 20 | Observe baseline EVPN sessions and routes | `V2.STEP.START/END · CONTROL.BASELINE` | `events-guest.jsonl:39` — `V2.STEP.START CONTROL.BASELINE` `STARTED`; `events-guest.jsonl:40` — `V2.STEP.END CONTROL.BASELINE` `RETURNED`, 110284 ms |
| 21 | Prime workload learning | `V2.STEP.START/END · FORWARD.LEARN` | `events-guest.jsonl:41` — `V2.STEP.START FORWARD.LEARN` `STARTED`; `events-guest.jsonl:42` — `V2.STEP.END FORWARD.LEARN` `RETURNED`, 45214 ms |
| 22 | Observe active GoBGP/FRR EVPN routes and import | `V2.STEP.START/END · CONTROL.ACTIVE` | `events-guest.jsonl:43` — `V2.STEP.START CONTROL.ACTIVE` `STARTED`; `events-guest.jsonl:44` — `V2.STEP.END CONTROL.ACTIVE` `RETURNED`, 113191 ms |
| 23 | Observe owned tunnel, FDB and neighbor state | `V2.STEP.START/END · FORWARD.OWNED` | `events-guest.jsonl:49` — `V2.STEP.START FORWARD.OWNED` `STARTED`; `events-guest.jsonl:50` — `V2.STEP.END FORWARD.OWNED` `RETURNED`, 78687 ms |
| 24 | Capture and attribute workload forwarding | `V2.STEP.START/END · FORWARD.PACKETS` | `events-guest.jsonl:51` — `V2.STEP.START FORWARD.PACKETS` `STARTED`; `events-guest.jsonl:52` — `V2.STEP.END FORWARD.PACKETS` `RETURNED`, 207632 ms |
| 25 | Delete selected secondary-CNI workload | `V2.STEP.START/END · ENDPOINT.REMOVE` | `events-guest.jsonl:59` — `V2.STEP.START ENDPOINT.REMOVE` `STARTED`; `events-guest.jsonl:60` — `V2.STEP.END ENDPOINT.REMOVE` `RETURNED`, 438787 ms |
| 26 | Observe withdrawn EVPN routes | `V2.STEP.START/END · ENDPOINT.WITHDRAW_RIB` | `events-guest.jsonl:61` — `V2.STEP.START ENDPOINT.WITHDRAW_RIB` `STARTED`; `events-guest.jsonl:62` — `V2.STEP.END ENDPOINT.WITHDRAW_RIB` `RETURNED`, 133897 ms |
| 27 | Observe owned state after withdrawal | `V2.STEP.START/END · ENDPOINT.WITHDRAW_STATE` | `events-guest.jsonl:63` — `V2.STEP.START ENDPOINT.WITHDRAW_STATE` `STARTED`; `events-guest.jsonl:64` — `V2.STEP.END ENDPOINT.WITHDRAW_STATE` `RETURNED`, 113563 ms |
| 28 | Observe survivor forwarding | `V2.STEP.START/END · ENDPOINT.SURVIVOR` | `events-guest.jsonl:65` — `V2.STEP.START ENDPOINT.SURVIVOR` `STARTED`; `events-guest.jsonl:66` — `V2.STEP.END ENDPOINT.SURVIVOR` `RETURNED`, 248598 ms |
| 29 | Observe unrelated witnesses (including sibling where applicable) | `V2.STEP.START/END · ENDPOINT.WITHDRAW_WITNESSES` | `events-guest.jsonl:67` — `V2.STEP.START ENDPOINT.WITHDRAW_WITNESSES` `STARTED`; `events-guest.jsonl:68` — `V2.STEP.END ENDPOINT.WITHDRAW_WITNESSES` `RETURNED`, 31376 ms |
| 30 | Recreate selected secondary-CNI workload | `V2.STEP.START/END · ENDPOINT.RECREATE` | `events-guest.jsonl:69` — `V2.STEP.START ENDPOINT.RECREATE` `STARTED`; `events-guest.jsonl:70` — `V2.STEP.END ENDPOINT.RECREATE` `RETURNED`, 85237 ms |
| 31 | Observe restored EVPN routes | `V2.STEP.START/END · ENDPOINT.RESTORE_RIB` | `events-guest.jsonl:71` — `V2.STEP.START ENDPOINT.RESTORE_RIB` `STARTED`; `events-guest.jsonl:72` — `V2.STEP.END ENDPOINT.RESTORE_RIB` `RETURNED`, 131878 ms |
| 32 | Observe restored forwarding | `V2.STEP.START/END · ENDPOINT.RESTORE_PACKETS` | `events-guest.jsonl:73` — `V2.STEP.START ENDPOINT.RESTORE_PACKETS` `STARTED`; `events-guest.jsonl:74` — `V2.STEP.END ENDPOINT.RESTORE_PACKETS` `RETURNED`, 218782 ms |
| 33 | Observe restored owned state | `V2.STEP.START/END · ENDPOINT.RESTORE_STATE` | `events-guest.jsonl:75` — `V2.STEP.START ENDPOINT.RESTORE_STATE` `STARTED`; `events-guest.jsonl:76` — `V2.STEP.END ENDPOINT.RESTORE_STATE` `RETURNED`, 84277 ms |
| 34 | Observe restored unrelated and sibling witnesses | `V2.STEP.START/END · ENDPOINT.RESTORE_WITNESSES` | `events-guest.jsonl:77` — `V2.STEP.START ENDPOINT.RESTORE_WITNESSES` `STARTED`; `events-guest.jsonl:78` — `V2.STEP.END ENDPOINT.RESTORE_WITNESSES` `RETURNED`, 32724 ms |
| 35 | Restart selected Node-Agent | `V2.STEP.START/END · RECOVERY.RESTART` | `events-guest.jsonl:84` — `V2.STEP.START RECOVERY.RESTART` `STARTED`; `events-guest.jsonl:85` — `V2.STEP.END RECOVERY.RESTART` `RETURNED`, 92832 ms |
| 36 | Wait for replacement Node-Agent process | `V2.STEP.START/END · RECOVERY.PROCESS` | `events-guest.jsonl:86` — `V2.STEP.START RECOVERY.PROCESS` `STARTED`; `events-guest.jsonl:87` — `V2.STEP.END RECOVERY.PROCESS` `RETURNED`, 194924 ms |
| 37 | Observe replacement runtime attestation | `V2.STEP.START/END · RECOVERY.ATTEST` | `events-guest.jsonl:88` — `V2.STEP.START RECOVERY.ATTEST` `STARTED`; `events-guest.jsonl:89` — `V2.STEP.END RECOVERY.ATTEST` `RETURNED`, 91172 ms |
| 38 | Observe speaker continuity | `V2.STEP.START/END · RECOVERY.SPEAKER` | `events-guest.jsonl:90` — `V2.STEP.START RECOVERY.SPEAKER` `STARTED`; `events-guest.jsonl:91` — `V2.STEP.END RECOVERY.SPEAKER` `RETURNED`, 25245 ms |
| 39 | Observe import state after restart | `V2.STEP.START/END · RECOVERY.IMPORT` | `events-guest.jsonl:92` — `V2.STEP.START RECOVERY.IMPORT` `STARTED`; `events-guest.jsonl:93` — `V2.STEP.END RECOVERY.IMPORT` `RETURNED`, 1323 ms |
| 40 | Observe recovered EVPN routes | `V2.STEP.START/END · RECOVERY.RIB` | `events-guest.jsonl:94` — `V2.STEP.START RECOVERY.RIB` `STARTED`; `events-guest.jsonl:95` — `V2.STEP.END RECOVERY.RIB` `RETURNED`, 119884 ms |
| 41 | Observe recovered forwarding | `V2.STEP.START/END · RECOVERY.PACKETS` | `events-guest.jsonl:96` — `V2.STEP.START RECOVERY.PACKETS` `STARTED`; `events-guest.jsonl:97` — `V2.STEP.END RECOVERY.PACKETS` `RETURNED`, 169343 ms |
| 42 | Observe sibling witnesses after restart | `V2.STEP.START/END · RECOVERY.SIBLING` | `events-guest.jsonl:98` — `V2.STEP.START RECOVERY.SIBLING` `STARTED`; `events-guest.jsonl:99` — `V2.STEP.END RECOVERY.SIBLING` `RETURNED`, 45656 ms |
| 43 | Validate previously observed Operator evidence | `V2.CASE.START/END · caseId=case-k8s-operator` | `events-guest.jsonl:101` — `V2.CASE.START` `STARTED`; `events-guest.jsonl:102` — `V2.CASE.END` `PASSED`, 4 ms |
| 44 | Read CNI lifecycle observations | `V2.STEP.START/END · K8S.CNI_EVIDENCE` | `events-guest.jsonl:104` — `V2.STEP.START K8S.CNI_EVIDENCE` `STARTED`; `events-guest.jsonl:105` — `V2.STEP.END K8S.CNI_EVIDENCE` `RETURNED`, 689 ms |
| 45 | Persist suite and profile results | `V2.EVIDENCE.WRITTEN` | `events-guest.jsonl:109` — `V2.EVIDENCE.WRITTEN` `RETURNED` |
| 46 | Verify primary CNI after cases | `V2.STAGE.START/END · stage=primary-after` | `events-guest.jsonl:111` — `V2.STAGE.START stage=primary-after` `STARTED`; `events-guest.jsonl:112` — `V2.STAGE.END stage=primary-after` `RETURNED`, 15709 ms |
| 47 | Write and hash pre-cleanup anchor | `V2.EVIDENCE.SEALED · stage=anchor` | `events-guest.jsonl:115` — `V2.EVIDENCE.SEALED stage=anchor` `RETURNED` |
| 48 | Execute owned cleanup | `V2.CLEANUP.START/END` | `events-guest.jsonl:116` — `V2.CLEANUP.START` `STARTED`; `events-guest.jsonl:117` — `V2.CLEANUP.END` `PASS`, 6670 ms |
| 49 | Write and hash cleanup seal | `V2.EVIDENCE.SEALED · stage=cleanup-seal` | `events-guest.jsonl:120` — `V2.EVIDENCE.SEALED stage=cleanup-seal` `RETURNED` |
| 50 | Independently replay post-cleanup evidence | `V2.ACCEPTANCE.START/END` | `events-guest.jsonl:121` — `V2.ACCEPTANCE.START` `STARTED`; `events-guest.jsonl:124` — `V2.ACCEPTANCE.END` `PASS`, 516 ms |
| 51 | Export original evidence and local archive hash | `V2.EXPORT.START/END` | `events-owner.jsonl:7` — `V2.EXPORT.START` `STARTED`; `events-owner.jsonl:8` — `V2.EXPORT.END` `RETURNED`, 1114 ms |
| 52 | Independent host replay | `V2.REPLAY.START/END` | `events-owner.jsonl:9` — `V2.REPLAY.START` `STARTED`; `events-owner.jsonl:10` — `V2.REPLAY.END` `PASS`, 1002 ms |
