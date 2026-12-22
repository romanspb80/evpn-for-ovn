"""Semantic diagnostic boundaries. No new runtime operations or evidence."""
from contextlib import contextmanager
from contextvars import ContextVar

# Stable public correlation IDs. Descriptions name actual operations, not outcomes.
STEP_LABELS = {
    "CONTROL.BASELINE": "Observe baseline EVPN sessions and routes",
    "CONTROL.ACTIVE": "Observe active GoBGP/FRR EVPN routes and import",
    "FORWARD.LEARN": "Prime workload learning",
    "FORWARD.OWNED": "Observe owned tunnel, FDB and neighbor state",
    "FORWARD.PACKETS": "Capture and attribute workload forwarding",
    "ENDPOINT.REMOVE": "Remove selected endpoint",
    "ENDPOINT.WITHDRAW_RIB": "Observe withdrawn EVPN routes",
    "ENDPOINT.WITHDRAW_STATE": "Observe owned state after withdrawal",
    "ENDPOINT.WITHDRAW_WITNESSES": "Observe unrelated witnesses during withdrawal",
    "ENDPOINT.SURVIVOR": "Observe survivor forwarding",
    "ENDPOINT.RECREATE": "Recreate selected endpoint",
    "ENDPOINT.RESTORE_RIB": "Observe restored EVPN routes",
    "ENDPOINT.RESTORE_PACKETS": "Observe restored forwarding",
    "ENDPOINT.RESTORE_STATE": "Observe restored owned state",
    "ENDPOINT.RESTORE_WITNESSES": "Observe unrelated witnesses after restore",
    "RECOVERY.RESTART": "Restart selected Node-Agent",
    "RECOVERY.PROCESS": "Wait for replacement Node-Agent process",
    "RECOVERY.ATTEST": "Observe replacement runtime attestation",
    "RECOVERY.SPEAKER": "Observe speaker continuity",
    "RECOVERY.IMPORT": "Observe import state after restart",
    "RECOVERY.RIB": "Observe recovered EVPN routes",
    "RECOVERY.PACKETS": "Observe recovered forwarding",
    "RECOVERY.SIBLING": "Observe sibling witnesses after restart",
    "K8S.RESERVATION": "Reserve one attempt in the D39 ledger",
    "K8S.OPERATOR": "Observe initial Operator reconciliation",
    "K8S.WORKLOADS": "Create initial secondary-CNI workloads",
    "K8S.EXPORT": "Observe initial native export state",
    "K8S.CNI_EVIDENCE": "Read CNI lifecycle observations",
}

_scope = ContextVar("semantic_step_scope", default=None)


@contextmanager
def semantic_scope(stream, *, phase, **fields):
    token = _scope.set((stream, phase, fields))
    try:
        yield
    finally:
        _scope.reset(token)


def step_call(step_id, callback, /, *args, **kwargs):
    """Call the original operation exactly once; emit a nested diagnostic span.

    Outside an executing workflow (for example during read-only replay), no
    step event is produced. RETURNED only describes the callback boundary;
    surrounding validation can still fail.
    """
    scope = _scope.get()
    if scope is None or step_id not in STEP_LABELS:
        return callback(*args, **kwargs)
    stream, phase, fields = scope
    with stream.span("STEP", phase=phase, step_id=step_id, **fields):
        return callback(*args, **kwargs)
