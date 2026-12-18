"""Bind the live Kubernetes primitives to the existing common V2 case engine.

This is the execute-stage assembly, not independent launch authorization or
final acceptance. The caller must own the complete setup and cleanup lifetime,
including a new source/artifact attestation. Never call historical aggregate
runner.run() or seed_forwarding_state().
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import stat

from core.execution_events import EventStream
from core.semantic_steps import semantic_scope, step_call
from core import suite_cases as core, suite_execution
from evidence import kubernetes as ev, kubernetes_forwarding as forwarding_evidence
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.adapter import build_owned_state_adapter
from profiles.kubernetes_multi_vtep.forwarding import build_forwarding_adapter
from profiles.kubernetes_multi_vtep.lifecycle import LifecycleRuntime
from profiles.kubernetes_multi_vtep.recovery import AgentRestartTransport, RecoveryRuntime
from profiles.kubernetes_multi_vtep.runtime import private_json, private_bytes
from profiles.kubernetes_multi_vtep.speaker import AuthenticatedSpeakerQueries

EXECUTE_STATUS = 'CONTROL_AND_FORWARDING_AND_LIFECYCLE_AND_RESTART_OBSERVED'


def verified_build_pins(transport):
    """Use the already verified run-built image record, not runtime self-report."""
    transport.ownership()
    runner = transport.runner
    directory = Path(runner.directory)
    record_name = hashlib.sha256(runner.image.encode()).hexdigest()[:16]
    record = private_json(directory / ('derived-image-'+record_name+'.json'))
    initial = private_json(directory / 'source-build-provenance.json')
    p.require(record['reference']==runner.image and record['imageID']==runner.image_id and
              record['source']==initial['source'], 'derived image provenance differs')
    pins = {}
    for name in ('type2rib','evpn-node-agent'):
        wanted = p.token(record['contextSHA256'][name], r'[0-9a-f]{64}', name+' build digest')
        binary = directory/'build'/name
        mode = stat.S_IMODE(binary.lstat().st_mode)
        p.require(mode in (0o700,0o755), 'unsafe same-source executable mode')
        raw = private_bytes(binary, 128*1024**2, mode=mode)
        p.require(hashlib.sha256(raw).hexdigest()==wanted, 'same-source binary differs: '+name)
        pins[name] = wanted
    return pins


def build_callbacks(transport, case, workloads, *, pins):
    """Prepare real initial workloads, converge native export, and bind callbacks."""
    transport.ownership()
    runner=transport.runner
    p.require(workloads.case is case and case.directory==transport.directory and
              not case.phases, 'invalid or repeated live workflow binding')
    p.require(set(pins)=={'type2rib','evpn-node-agent'}, 'incomplete same-source build pins')
    rendered=deepcopy(runner.inventory_rendered)
    speaker=AuthenticatedSpeakerQueries(case=case,rendered=rendered,helper_sha256=pins['type2rib'],
        external=transport.external,external_id=transport.ownership()['containers'][runner.frr])
    # C201 is observed before the destructive recovery step, not regenerated
    # after the DaemonSet has replaced the initial agent Pod.
    operator=step_call("K8S.OPERATOR", case.operator_case)
    ev.validate_operator_reconciliation(operator,expected=case.expected,run_identity=case.run_identity)
    agents=AgentRestartTransport(case=case,operator_observation=operator,agent_sha256=pins['evpn-node-agent'])
    lifecycle=LifecycleRuntime(case=case,workloads=workloads,speaker=speaker,transport=transport,
                               export_domains=runner.export_domains)
    step_call("K8S.WORKLOADS", workloads.create_initial)
    step_call("K8S.EXPORT", lifecycle.export_state)
    raw, context=case.forwarding_context('baseline')
    forwarding=build_forwarding_adapter(case,label='baseline',raw=raw,context=context,
        ownership=transport.ownership,external_container=runner.frr,external=transport.external)
    recovery=RecoveryRuntime(lifecycle=lifecycle,agents=agents,rendered=rendered)
    def pending():
        # Shared runner's cleanup and acceptance cases only register the
        # execution phase. Independent cleanup must still be executed outside
        # the live runtime and may never be inferred from these markers.
        return {'scenario':p.PROFILE_ID,'executionStatus':EXECUTE_STATUS,
                'cleanupStatus':'PENDING_INDEPENDENT_VERIFICATION','finalAcceptance':'INCOMPLETE'}
    return core.ExecutableCaseCallbacks(
        control_plane_profile=p.build_control_plane_profile(), control_plane_adapter=speaker.adapter(),
        owned_state_profile=p.build_owned_state_profile(case.expected,run_identity=case.run_identity),
        owned_state_adapter=build_owned_state_adapter(case,persist=case._persist),
        forwarding_profile=forwarding_evidence.build_profile(context,label='baseline'),
        forwarding_adapter=forwarding, lifecycle_profile=p.build_lifecycle_profile(),
        lifecycle_adapter=lifecycle.adapter(), recovery_profile=p.build_recovery_profile(),
        recovery_adapter=recovery.adapter(), kubernetes_operator=lambda:deepcopy(operator),
        kubernetes_cni=case.cni_case, kubernetes_evidence_dir=case.directory,
        kubernetes_forwarding_context=context,cleanup=pending,acceptance=pending)


def execute_cases(transport, case, workloads, *, prepare_finalization=False):
    """Use the unified suite once; do not make a release acceptance claim."""
    transport.ownership()
    # Fail before ADD if artifact inputs are missing. Independent verification
    # must already have happened at the setup boundary.
    source, artifacts=suite_execution.collect_expected_identity_snapshots(
        evidence_dir=case.directory,run_identity=case.run_identity)
    p.require(source['artifactInputManifest']['status']=='present' and
              artifacts['verificationRecord']['status']=='present' and
              source['sourceIdentity'].get('sourceArchiveSHA256'), 'missing verified artifact provenance')
    pins=verified_build_pins(transport)
    p.require(type(prepare_finalization) is bool, 'invalid finalization preparation flag')
    if prepare_finalization:
        from evidence import kubernetes_acceptance as acceptance
        setup=acceptance.setup_pins(expected=case.expected,rendered=transport.runner.inventory_rendered,
                  helper_sha256=pins['type2rib'],external_id=transport.ownership()['containers'][transport.runner.frr],
                  run_identity=case.run_identity)
        case._persist('k8s-functional-setup-pins.json',{'pins':setup,'sourceSnapshot':source,'artifactIdentity':artifacts})
    with semantic_scope(EventStream(p.PROFILE_ID, "kubernetes-workflow", case.run_identity), phase="execute"):
        callbacks=build_callbacks(transport,case,workloads,pins=pins)
    def assert_ready(name):
        p.require(name in transport.ownership()['containers'], 'owned topology member missing')
    result=suite_execution.execute_profile_workflow(profile_id=p.PROFILE_ID,
        evidence_dir=case.directory,execute=True,run_identity=case.run_identity,
        preflight_containers=tuple(transport.ownership()['containers']),assert_container_ready=assert_ready,
        execute_status=EXECUTE_STATUS,case_callbacks=callbacks,
        **({"defer_kubernetes_finalization":True} if prepare_finalization else {}))
    if prepare_finalization:
        transport.ownership()
        hashes=acceptance.collect_functional_hashes(case.directory)
        # Return the independently held in-memory pins as well as a persisted
        # copy. The guarded driver must anchor them before teardown; never
        # reconstruct them from the final mutable result.
        seal={'pins':setup,'sourceSnapshot':source,'artifactIdentity':artifacts,'hashes':hashes}
        case._persist('k8s-functional-seal.json',seal)
        transport.ownership()
        return result,seal
    return result
