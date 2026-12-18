#!/usr/bin/env python3
"""Unified EVPN-for-OVN E2E V2 entrypoint.

Each live phase retains its original authorization and isolation checks.
The caller supplies an independently provisioned execution boundary and budget.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
import subprocess
import sys
import unittest

from core.suite_contracts import PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP

from core.execution_events import EventStream, acceptance_status, exit_status

ROOT = Path(__file__).resolve().parent
PROFILES = {
    "standalone-single-vtep": (PROFILE_STANDALONE_SINGLE_VTEP, "standalone_single_vtep", True),
    "standalone-multi-vtep": (PROFILE_STANDALONE_MULTI_VTEP, "standalone_multi_vtep", True),
    "kubernetes-multi-vtep": (PROFILE_KUBERNETES_MULTI_VTEP, "kubernetes_multi_vtep", False),
}
SETUP_INPUTS = ("authorization", "evidence", "min_free_bytes", "artifacts",
                "execution_boundary_baseline", "independent_guest_verification")
PHASE_INPUTS = {
    "setup": SETUP_INPUTS,
    "baseline": ("evidence",),
    "execute": ("authorization", "evidence"),
    "cleanup": ("authorization", "evidence"),
}


def _parser():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list-profiles", action="store_true")
    mode.add_argument("--unit", action="store_true", help="offline harness regression")
    mode.add_argument("--profile", choices=tuple(PROFILES))
    parser.add_argument("--phase", choices=(*PHASE_INPUTS, "verify", "run"))
    for key in SETUP_INPUTS:
        parser.add_argument("--" + key.replace("_", "-"))
    parser.add_argument("--anchor-sha256")
    parser.add_argument("--cleanup-sha256")
    parser.add_argument("--plan")
    parser.add_argument("--plan-sha256")
    return parser


def _phase_command(args, parser):
    if args.phase is None:
        parser.error("--phase is required with --profile")
    profile_id, folder, executable = PROFILES[args.profile]
    if not executable:
        parser.error(f"{args.profile} requires one guarded --phase run (or read-only --phase verify); split phases are unsupported ({profile_id})")
    required = PHASE_INPUTS[args.phase]
    for key in SETUP_INPUTS:
        value = getattr(args, key)
        flag = "--" + key.replace("_", "-")
        if key in required and not value:
            parser.error(f"{flag} is required for {args.phase}")
        if key not in required and value is not None:
            parser.error(f"{flag} is not valid for {args.phase}")
    directory = ROOT / "profiles" / folder
    if args.phase in ("setup", "cleanup"):
        cmd = ["bash", str(directory / (args.phase + ".sh"))]
    else:
        cmd = [sys.executable, "-B", str(directory / "adapter.py")]
        if args.phase == "execute":
            cmd.append("--execute")
    for key in required:
        cmd.extend(("--" + key.replace("_", "-"), getattr(args, key)))
    return cmd


def _invoke(command, profile_id, phase):
    events = EventStream(profile_id, "cli")
    kind = "RUN" if phase == "run" else "CLEANUP" if phase == "cleanup" else "PHASE"
    with events.span(kind, phase=phase) as event:
        code = subprocess.run(command, check=False).returncode
        event.update(exit_status(code))
        return code


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    if args.phase == "run":
        if (args.profile != "kubernetes-multi-vtep" or not args.plan or not args.plan_sha256
                or re.fullmatch(r"[0-9a-f]{64}", args.plan_sha256) is None
                or not Path(args.plan).is_absolute()
                or args.anchor_sha256 is not None or args.cleanup_sha256 is not None
                or any(getattr(args, key) is not None for key in SETUP_INPUTS)):
            parser.error("Kubernetes run requires an absolute --plan and --plan-sha256 only")
        return _invoke([sys.executable, "-B", str(ROOT / "profiles" / "kubernetes_multi_vtep" / "qualification.py"),
                        "--plan", args.plan, "--plan-sha256", args.plan_sha256],
                       PROFILE_KUBERNETES_MULTI_VTEP, "run")
    if args.plan is not None or args.plan_sha256 is not None:
        parser.error("qualification plan requires --phase run")
    if args.phase == "verify":
        if (args.profile != "kubernetes-multi-vtep" or not args.evidence or not args.anchor_sha256
                or not args.cleanup_sha256 or any(getattr(args, key) is not None for key in SETUP_INPUTS if key != "evidence")):
            parser.error("Kubernetes verify requires --evidence, --anchor-sha256 and --cleanup-sha256 only")
        import json
        from core.suite_runner import SuiteRunner
        events = EventStream(PROFILE_KUBERNETES_MULTI_VTEP, "cli-verify")
        try:
            with events.span("ACCEPTANCE", phase="verify") as event:
                verdict = SuiteRunner().validate_kubernetes_finalization(evidence_dir=Path(args.evidence),
                            anchor_sha256=args.anchor_sha256, cleanup_sha256=args.cleanup_sha256)
                events.run_identity = verdict.get("runIdentity")
                event["status"] = acceptance_status(verdict)
        except Exception as error:
            print(json.dumps({"finalAcceptance":"INCOMPLETE","issues":[str(error)]},sort_keys=True))
            return 1
        print(json.dumps(verdict,sort_keys=True))
        return 0 if verdict["finalAcceptance"] == "PASS" else 1
    if args.anchor_sha256 is not None or args.cleanup_sha256 is not None:
        parser.error("finalization digests require --phase verify")
    if args.profile:
        # Do not initialize campaigns, alter authorizations, or skip any guard.
        return _invoke(_phase_command(args, parser), PROFILES[args.profile][0], args.phase)
    if args.phase or any(getattr(args, key) is not None for key in SETUP_INPUTS):
        parser.error("phase arguments require --profile")
    if args.list_profiles:
        for name, (identity, _, executable) in PROFILES.items():
            state = "available" if executable else "guarded full run (--phase run); offline verify available"
            print(f"{name} | {identity} | {state}")
        return 0
    suite = unittest.defaultTestLoader.discover(str(ROOT / "unit"), top_level_dir=str(ROOT), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
