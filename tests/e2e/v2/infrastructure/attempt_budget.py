#!/usr/bin/env python3
"""Campaign-level attempt budget initialization and reservation for standalone deployments."""

from __future__ import annotations

import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
from typing import Dict, Iterable


RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}\Z")
CAMPAIGN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,127}\Z")
LEDGER_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,127}\Z")

LEDGER_SCHEMA = "evpn-attempt-budget-v1"
ANCHOR_SCHEMA = "evpn-attempt-campaign-anchor-v1"
INIT_SCHEMA = "evpn-attempt-campaign-init-v1"
RESERVATION_SCHEMA = "evpn-attempt-reservation-v1"

PROFILE_SCOPE = {
    "standalone-type2": "standalone-type2",
    "standalone-multivtep-type2": "standalone-multivtep-type2",
    "operator-cni-multivtep-type2": "operator-cni-multivtep-type2",
}


class AttemptBudgetError(RuntimeError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AttemptBudgetError(message)


def _parse_utc(value: str, field: str) -> datetime.datetime:
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise AttemptBudgetError(f"invalid {field}") from error
    if parsed.tzinfo is None:
        raise AttemptBudgetError(f"invalid {field}: timezone is required")
    return parsed.astimezone(datetime.timezone.utc)


def _read_json_object(path: Path, label: str) -> Dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise AttemptBudgetError(f"{label} is malformed: {error}") from error
    _require(isinstance(payload, dict), f"{label} root must be a JSON object")
    return payload


def _load_authorization(path: Path) -> Dict[str, object]:
    _require(path.is_file() and not path.is_symlink(), "authorization must be a regular file")
    _require((path.stat().st_mode & 0o777) == 0o600, "authorization must be mode 0600")
    return _read_json_object(path, "authorization")


def _expected_scope_for_profile(profile: str) -> str:
    expected_scope = PROFILE_SCOPE.get(profile)
    _require(expected_scope is not None, f"unsupported profile for attempt budget policy: {profile}")
    return str(expected_scope)


def _sorted_string_list(value: object, field: str) -> list[str]:
    _require(
        isinstance(value, list) and all(isinstance(item, str) and item for item in value),
        f"invalid {field}",
    )
    return sorted(set(str(item) for item in value))


def _policy(auth: Dict[str, object], profile: str) -> Dict[str, object]:
    budget = auth.get("attemptBudget")
    _require(isinstance(budget, dict), "authorization missing attemptBudget policy")

    authorization_run_id = auth.get("runID")
    authorization_scope = auth.get("scope")
    one_use_identity = auth.get("oneUseIdentity")
    _require(
        isinstance(authorization_run_id, str) and RUN_ID_RE.fullmatch(authorization_run_id) is not None,
        "invalid authorization.runID",
    )
    _require(isinstance(authorization_scope, str) and authorization_scope, "invalid authorization.scope")
    _require(isinstance(one_use_identity, str) and len(one_use_identity) >= 32, "invalid authorization.oneUseIdentity")
    _require(
        authorization_scope == _expected_scope_for_profile(profile),
        "authorization scope does not match profile",
    )

    campaign_id = budget.get("campaignID")
    max_attempts = budget.get("maxAttempts")
    authorized_profiles = _sorted_string_list(budget.get("authorizedProfiles"), "attemptBudget.authorizedProfiles")
    permitted_scopes = _sorted_string_list(budget.get("permittedScopes"), "attemptBudget.permittedScopes")
    expires_at = budget.get("expiresAt")
    ledger_path = budget.get("ledgerPath")
    ledger_identity = budget.get("ledgerIdentity")
    min_free_bytes = budget.get("minFreeBytes")

    _require(isinstance(campaign_id, str) and CAMPAIGN_ID_RE.fullmatch(campaign_id), "invalid attemptBudget.campaignID")
    _require(isinstance(max_attempts, int) and max_attempts >= 0, "invalid attemptBudget.maxAttempts")
    _require(profile in authorized_profiles, f"profile not authorized for campaign: {profile}")
    _require(authorization_scope in permitted_scopes, "authorization scope is outside campaign permitted scope")
    _require(isinstance(expires_at, str), "invalid attemptBudget.expiresAt")
    _require(isinstance(ledger_path, str) and ledger_path, "invalid attemptBudget.ledgerPath")
    _require(Path(ledger_path).is_absolute(), "attemptBudget.ledgerPath must be absolute")
    _require(
        isinstance(ledger_identity, str) and LEDGER_ID_RE.fullmatch(ledger_identity),
        "invalid attemptBudget.ledgerIdentity",
    )
    _require(isinstance(min_free_bytes, int) and min_free_bytes >= 0, "invalid attemptBudget.minFreeBytes")

    policy = {
        "campaignID": campaign_id,
        "maxAttempts": max_attempts,
        "authorizedProfiles": authorized_profiles,
        "permittedScopes": permitted_scopes,
        "expiresAt": expires_at,
        "ledgerPath": ledger_path,
        "ledgerIdentity": ledger_identity,
        "minFreeBytes": min_free_bytes,
        "authorizationRunID": authorization_run_id,
        "authorizationScope": authorization_scope,
        "authorizationOneUseIdentity": one_use_identity,
    }
    if "engineeringWindowEndsAt" in budget:
        engineering_window = budget.get("engineeringWindowEndsAt")
        _require(isinstance(engineering_window, str), "invalid attemptBudget.engineeringWindowEndsAt")
        policy["engineeringWindowEndsAt"] = engineering_window
    return policy


def _validate_time_window(policy: Dict[str, object], now: datetime.datetime) -> None:
    expires_at = _parse_utc(str(policy["expiresAt"]), "attemptBudget.expiresAt")
    _require(now < expires_at, "attempt budget campaign expired")
    if "engineeringWindowEndsAt" in policy:
        window_end = _parse_utc(str(policy["engineeringWindowEndsAt"]), "attemptBudget.engineeringWindowEndsAt")
        _require(now < window_end, "attempt budget engineering window expired")


def _resolve_free_space_target(
    *,
    policy: Dict[str, object],
    workspace_path: Path | None,
) -> Path:
    target = workspace_path if workspace_path is not None else Path(str(policy["ledgerPath"])).parent
    _require(target.exists(), f"free-space probe path does not exist: {target}")
    _require(not target.is_symlink(), f"free-space probe path must not be a symlink: {target}")
    return target


def _validate_free_space(policy: Dict[str, object], workspace_path: Path | None) -> None:
    target = _resolve_free_space_target(policy=policy, workspace_path=workspace_path)
    stats = os.statvfs(target)
    free_bytes = stats.f_bavail * stats.f_frsize
    required = int(policy["minFreeBytes"])
    _require(
        free_bytes >= required,
        f"insufficient free disk space for campaign policy: {free_bytes} < {required}",
    )


def _anchor_path_for_ledger(ledger_path: Path) -> Path:
    return Path(str(ledger_path) + ".campaign")


def _new_ledger(policy: Dict[str, object], now: datetime.datetime) -> Dict[str, object]:
    return {
        "schema": LEDGER_SCHEMA,
        "campaignID": policy["campaignID"],
        "ledgerIdentity": policy["ledgerIdentity"],
        "maxAttempts": policy["maxAttempts"],
        "authorizedProfiles": list(policy["authorizedProfiles"]),
        "permittedScopes": list(policy["permittedScopes"]),
        "expiresAt": policy["expiresAt"],
        "engineeringWindowEndsAt": policy.get("engineeringWindowEndsAt"),
        "minFreeBytes": policy["minFreeBytes"],
        "initializedAt": now.isoformat().replace("+00:00", "Z"),
        "reservations": {},
    }


def _new_anchor(policy: Dict[str, object]) -> Dict[str, object]:
    return {
        "schema": ANCHOR_SCHEMA,
        "campaignID": policy["campaignID"],
        "ledgerIdentity": policy["ledgerIdentity"],
        "ledgerPath": policy["ledgerPath"],
        "maxAttempts": policy["maxAttempts"],
        "authorizedProfiles": list(policy["authorizedProfiles"]),
        "permittedScopes": list(policy["permittedScopes"]),
        "expiresAt": policy["expiresAt"],
        "engineeringWindowEndsAt": policy.get("engineeringWindowEndsAt"),
        "minFreeBytes": policy["minFreeBytes"],
    }


def _validate_ledger_shape(doc: Dict[str, object]) -> None:
    _require(doc.get("schema") == LEDGER_SCHEMA, "ledger schema mismatch")
    _require(isinstance(doc.get("campaignID"), str), "ledger campaignID is invalid")
    _require(isinstance(doc.get("ledgerIdentity"), str), "ledger ledgerIdentity is invalid")
    _require(isinstance(doc.get("maxAttempts"), int), "ledger maxAttempts is invalid")
    _require(isinstance(doc.get("authorizedProfiles"), list), "ledger authorizedProfiles is invalid")
    _require(isinstance(doc.get("permittedScopes"), list), "ledger permittedScopes is invalid")
    _require(isinstance(doc.get("minFreeBytes"), int), "ledger minFreeBytes is invalid")
    _require(isinstance(doc.get("reservations"), dict), "ledger reservations is invalid")


def _validate_ledger_matches_policy(doc: Dict[str, object], policy: Dict[str, object]) -> None:
    _validate_ledger_shape(doc)
    _require(doc.get("campaignID") == policy["campaignID"], "attempt budget campaign mismatch")
    _require(doc.get("ledgerIdentity") == policy["ledgerIdentity"], "attempt budget ledger identity mismatch")
    _require(doc.get("maxAttempts") == policy["maxAttempts"], "attempt budget maxAttempts mismatch")
    _require(
        sorted(doc.get("authorizedProfiles") or []) == policy["authorizedProfiles"],
        "attempt budget authorized profile list mismatch",
    )
    _require(
        sorted(doc.get("permittedScopes") or []) == policy["permittedScopes"],
        "attempt budget permitted scope list mismatch",
    )
    _require(doc.get("expiresAt") == policy["expiresAt"], "attempt budget expiresAt mismatch")
    _require(doc.get("minFreeBytes") == policy["minFreeBytes"], "attempt budget minFreeBytes mismatch")
    if "engineeringWindowEndsAt" in policy:
        _require(
            doc.get("engineeringWindowEndsAt") == policy["engineeringWindowEndsAt"],
            "attempt budget engineering window mismatch",
        )


def _validate_anchor_matches_policy(doc: Dict[str, object], policy: Dict[str, object]) -> None:
    _require(doc.get("schema") == ANCHOR_SCHEMA, "campaign anchor schema mismatch")
    _require(doc.get("campaignID") == policy["campaignID"], "campaign anchor campaign mismatch")
    _require(doc.get("ledgerIdentity") == policy["ledgerIdentity"], "campaign anchor ledger identity mismatch")
    _require(doc.get("ledgerPath") == policy["ledgerPath"], "campaign anchor ledger path mismatch")
    _require(doc.get("maxAttempts") == policy["maxAttempts"], "campaign anchor maxAttempts mismatch")
    _require(
        sorted(doc.get("authorizedProfiles") or []) == policy["authorizedProfiles"],
        "campaign anchor authorized profile list mismatch",
    )
    _require(
        sorted(doc.get("permittedScopes") or []) == policy["permittedScopes"],
        "campaign anchor permitted scope list mismatch",
    )
    _require(doc.get("expiresAt") == policy["expiresAt"], "campaign anchor expiresAt mismatch")
    _require(doc.get("minFreeBytes") == policy["minFreeBytes"], "campaign anchor minFreeBytes mismatch")
    if "engineeringWindowEndsAt" in policy:
        _require(
            doc.get("engineeringWindowEndsAt") == policy["engineeringWindowEndsAt"],
            "campaign anchor engineering window mismatch",
        )


def _atomic_write(path: Path, payload: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _lock_path_for_ledger(ledger_path: Path) -> Path:
    return Path(str(ledger_path) + ".lock")


def _campaign_binding_path(*, authorization_path: Path, policy: Dict[str, object]) -> Path:
    campaign_id = str(policy["campaignID"])
    ledger_identity = str(policy["ledgerIdentity"])
    return authorization_path.parent / f".attempt-budget-campaign-{campaign_id}-{ledger_identity}.json"


def _validate_or_create_campaign_binding(
    *,
    authorization_path: Path,
    policy: Dict[str, object],
) -> None:
    binding_path = _campaign_binding_path(authorization_path=authorization_path, policy=policy)
    if binding_path.exists():
        binding = _load_existing_regular_json(binding_path, "campaign binding")
        _require(binding.get("schema") == "evpn-attempt-campaign-binding-v1", "campaign binding schema mismatch")
        _require(binding.get("campaignID") == policy["campaignID"], "campaign binding campaign mismatch")
        _require(binding.get("ledgerIdentity") == policy["ledgerIdentity"], "campaign binding ledger identity mismatch")
        _require(
            binding.get("ledgerPath") == policy["ledgerPath"],
            "campaign already initialized with a different ledger path",
        )
        return
    binding = {
        "schema": "evpn-attempt-campaign-binding-v1",
        "campaignID": policy["campaignID"],
        "ledgerIdentity": policy["ledgerIdentity"],
        "ledgerPath": policy["ledgerPath"],
    }
    _atomic_write(binding_path, binding)


def _validate_existing_reservations(*, policy: Dict[str, object], reservations: Dict[str, object]) -> None:
    seen_one_use_identities: set[str] = set()
    authorized_profiles = set(policy["authorizedProfiles"])
    permitted_scopes = set(policy["permittedScopes"])
    for reservation_key, payload in reservations.items():
        _require(
            isinstance(reservation_key, str) and RUN_ID_RE.fullmatch(reservation_key) is not None,
            "reservation key is malformed",
        )
        _require(isinstance(payload, dict), "existing reservation payload is malformed")

        payload_run_id = payload.get("runID")
        _require(payload_run_id == reservation_key, "reservation key/run identity mismatch")

        payload_profile = payload.get("profile")
        _require(
            isinstance(payload_profile, str) and payload_profile in authorized_profiles,
            "reservation profile is invalid or unauthorized",
        )

        payload_scope = payload.get("scope")
        _require(
            isinstance(payload_scope, str) and payload_scope in permitted_scopes,
            "reservation scope is invalid or unauthorized",
        )

        one_use_identity = payload.get("authorizationOneUseIdentity")
        _require(
            isinstance(one_use_identity, str) and len(one_use_identity) >= 32,
            "reservation one-use identity is malformed",
        )
        _require(
            one_use_identity not in seen_one_use_identities,
            "reservation one-use identity is duplicated across reservations",
        )
        seen_one_use_identities.add(one_use_identity)

        reserved_at = payload.get("reservedAt")
        _require(isinstance(reserved_at, str), "reservation timestamp is missing")
        _parse_utc(reserved_at, "reservation.reservedAt")

        _require(payload.get("state") == "reserved", "reservation state is invalid")


def _load_existing_regular_json(path: Path, label: str) -> Dict[str, object]:
    _require(path.exists(), f"{label} is missing")
    _require(path.is_file() and not path.is_symlink(), f"{label} is not a regular file")
    return _read_json_object(path, label)


def initialize_campaign(
    *,
    authorization_path: Path,
    profile: str,
    workspace_path: Path | None = None,
) -> Dict[str, object]:
    authorization = _load_authorization(authorization_path)
    policy = _policy(authorization, profile)
    now = datetime.datetime.now(datetime.timezone.utc)
    _validate_time_window(policy, now)
    _validate_free_space(policy, workspace_path)

    ledger_path = Path(str(policy["ledgerPath"]))
    anchor_path = _anchor_path_for_ledger(ledger_path)
    lock_path = _lock_path_for_ledger(ledger_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        os.chmod(lock_path, 0o600)
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        _validate_or_create_campaign_binding(
            authorization_path=authorization_path,
            policy=policy,
        )

        initialized = False
        if anchor_path.exists():
            anchor = _load_existing_regular_json(anchor_path, "campaign anchor")
            _validate_anchor_matches_policy(anchor, policy)
            _require(ledger_path.exists(), "attempt budget ledger is missing for initialized campaign")
            ledger = _load_existing_regular_json(ledger_path, "attempt budget ledger")
            _validate_ledger_matches_policy(ledger, policy)
        else:
            if ledger_path.exists():
                ledger = _load_existing_regular_json(ledger_path, "attempt budget ledger")
                _validate_ledger_matches_policy(ledger, policy)
            else:
                ledger = _new_ledger(policy, now)
                _atomic_write(ledger_path, ledger)
            _atomic_write(anchor_path, _new_anchor(policy))
            initialized = True

        reservations = ledger.get("reservations")
        _require(isinstance(reservations, dict), "attempt budget reservations section is malformed")
        _validate_existing_reservations(policy=policy, reservations=reservations)
        consumed = len(reservations)
        max_attempts = int(policy["maxAttempts"])
        return {
            "schema": INIT_SCHEMA,
            "campaignID": policy["campaignID"],
            "ledgerIdentity": policy["ledgerIdentity"],
            "profile": profile,
            "initialized": initialized,
            "maxAttempts": max_attempts,
            "consumedAttempts": consumed,
            "remainingAttempts": max(0, max_attempts - consumed),
            "ledgerPath": str(ledger_path),
        }


def reserve_attempt(
    *,
    authorization_path: Path,
    run_id: str,
    profile: str,
    workspace_path: Path | None = None,
) -> Dict[str, object]:
    _require(RUN_ID_RE.fullmatch(run_id) is not None, "invalid run identity")
    authorization = _load_authorization(authorization_path)
    policy = _policy(authorization, profile)
    _require(run_id == policy["authorizationRunID"], "run identity does not match owner authorization")
    now = datetime.datetime.now(datetime.timezone.utc)
    _validate_time_window(policy, now)
    _validate_free_space(policy, workspace_path)

    ledger_path = Path(str(policy["ledgerPath"]))
    anchor_path = _anchor_path_for_ledger(ledger_path)
    lock_path = _lock_path_for_ledger(ledger_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_handle:
        os.chmod(lock_path, 0o600)
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)

        _require(anchor_path.exists(), "attempt budget ledger anchor is missing")
        anchor = _load_existing_regular_json(anchor_path, "campaign anchor")
        _validate_anchor_matches_policy(anchor, policy)

        _require(ledger_path.exists(), "attempt budget ledger is missing for initialized campaign")
        ledger = _load_existing_regular_json(ledger_path, "attempt budget ledger")
        _validate_ledger_matches_policy(ledger, policy)

        reservations = ledger.get("reservations")
        _require(isinstance(reservations, dict), "attempt budget reservations section is malformed")
        _validate_existing_reservations(policy=policy, reservations=reservations)
        _require(run_id not in reservations, "duplicate run reservation is not allowed")
        one_use_identity = str(policy["authorizationOneUseIdentity"])
        for value in reservations.values():
            _require(
                value.get("authorizationOneUseIdentity") != one_use_identity,
                "authorization one-use identity is already consumed by a reservation",
            )

        consumed = len(reservations)
        max_attempts = int(policy["maxAttempts"])
        _require(consumed < max_attempts, "attempt budget exhausted")

        reserved_at = now.isoformat().replace("+00:00", "Z")
        reservations[run_id] = {
            "runID": run_id,
            "profile": profile,
            "scope": policy["authorizationScope"],
            "authorizationOneUseIdentity": one_use_identity,
            "reservedAt": reserved_at,
            "state": "reserved",
        }
        _atomic_write(ledger_path, ledger)
        consumed_after = len(reservations)
        return {
            "schema": RESERVATION_SCHEMA,
            "campaignID": policy["campaignID"],
            "ledgerIdentity": policy["ledgerIdentity"],
            "runID": run_id,
            "profile": profile,
            "scope": policy["authorizationScope"],
            "maxAttempts": max_attempts,
            "consumedAttempts": consumed_after,
            "remainingAttempts": max_attempts - consumed_after,
            "reservedAt": reserved_at,
            "ledgerPath": str(ledger_path),
        }


def verify_reserved_attempt(*, authorization_path: Path, run_id: str, profile: str,
                            workspace_path: Path | None = None) -> Dict[str, object]:
    """Read an existing D39 reservation without creating or changing any state."""
    return _verify_existing_reservation(authorization_path=authorization_path, run_id=run_id,
        profile=profile, workspace_path=workspace_path, cleanup=False)


def verify_reserved_cleanup(*, authorization_path: Path, run_id: str, profile: str,
                            workspace_path: Path | None = None) -> Dict[str, object]:
    """Read-only ledger check for exact teardown within the authorized cleanup tail.

    This is not execution authorization. The cleanup caller must independently
    verify D40, hold the exclusive run lease and restrict commands to owned
    resource teardown. Campaign expiry still applies.
    """
    _require(profile == "operator-cni-multivtep-type2", "cleanup-tail scope is Kubernetes only")
    return _verify_existing_reservation(authorization_path=authorization_path, run_id=run_id,
        profile=profile, workspace_path=workspace_path, cleanup=True)


def verify_available_attempt(*, authorization_path: Path, run_id: str, profile: str,
                             workspace_path: Path | None = None) -> Dict[str, object]:
    """Verify an existing, unused owner campaign without initializing or reserving it."""
    return _verify_existing_reservation(authorization_path=authorization_path, run_id=run_id,
        profile=profile, workspace_path=workspace_path, cleanup=False, unreserved=True)


def _verify_existing_reservation(*, authorization_path, run_id, profile, workspace_path, cleanup,
                                 unreserved=False):
    authorization_path = Path(authorization_path)
    if unreserved:
        _require(not authorization_path.name.endswith(".consumed") and
                 not os.path.lexists(str(authorization_path) + ".consumed"),
                 "unused authorization required")
    else:
        _require(authorization_path.name.endswith(".consumed"), "consumed authorization required")
        _require(not authorization_path.with_name(authorization_path.name.removesuffix(".consumed")).exists(),
                 "ambiguous consumed authorization")
    policy = _policy(_load_authorization(authorization_path), profile)
    _require(run_id == policy["authorizationRunID"], "reservation run identity mismatch")
    now = datetime.datetime.now(datetime.timezone.utc)
    if cleanup:
        _require(now < _parse_utc(str(policy["expiresAt"]), "attemptBudget.expiresAt"),
                 "attempt budget campaign expired; new owner cleanup authorization required")
    else:
        _validate_time_window(policy, now)
    # The start floor was checked at reservation. Runtime resource policy is
    # a separate D40 guard; this read-only lookup must not reapply the start floor.
    _resolve_free_space_target(policy=policy, workspace_path=workspace_path)
    ledger_path = Path(str(policy["ledgerPath"]))
    # Open only the existing lock, never create it or initialize the campaign.
    fd = os.open(_lock_path_for_ledger(ledger_path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r") as handle:
        import stat
        info = os.fstat(handle.fileno())
        _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                 stat.S_IMODE(info.st_mode) == 0o600, "unsafe attempt budget lock")
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        def private_record(path, label):
            info = path.lstat()
            _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                     stat.S_IMODE(info.st_mode) == 0o600, f"unsafe {label}")
            return _load_existing_regular_json(path, label)
        binding = private_record(_campaign_binding_path(authorization_path=authorization_path, policy=policy), "campaign binding")
        _require(binding == {"schema":"evpn-attempt-campaign-binding-v1", "campaignID":policy["campaignID"],
                            "ledgerIdentity":policy["ledgerIdentity"], "ledgerPath":policy["ledgerPath"]},
                 "campaign binding differs")
        _validate_anchor_matches_policy(private_record(_anchor_path_for_ledger(ledger_path), "campaign anchor"), policy)
        ledger = private_record(ledger_path, "attempt budget ledger")
        _validate_ledger_matches_policy(ledger, policy)
        reservations = ledger["reservations"]
        _validate_existing_reservations(policy=policy, reservations=reservations)
        _require(len(reservations) <= policy["maxAttempts"], "attempt budget exceeded")
        if unreserved:
            _require(run_id not in reservations and len(reservations) < policy["maxAttempts"] and
                     all(row["authorizationOneUseIdentity"] != policy["authorizationOneUseIdentity"]
                         for row in reservations.values()), "attempt unavailable or already consumed")
            _validate_free_space(policy, workspace_path)
            return {"campaignID": policy["campaignID"], "ledgerIdentity": policy["ledgerIdentity"],
                    "maxAttempts": policy["maxAttempts"], "consumedAttempts": len(reservations),
                    "remainingAttempts": policy["maxAttempts"] - len(reservations)}
        value = reservations.get(run_id)
        _require(isinstance(value, dict) and value.get("profile") == profile and
                 value.get("scope") == policy["authorizationScope"] and
                 value.get("authorizationOneUseIdentity") == policy["authorizationOneUseIdentity"],
                 "missing matching reserved attempt")
        if cleanup:
            reserved_at = _parse_utc(value["reservedAt"], "reservation.reservedAt")
            end = _parse_utc(str(policy.get("engineeringWindowEndsAt", policy["expiresAt"])),
                             "attemptBudget.engineeringWindowEndsAt")
            _require(reserved_at < end and reserved_at <= now, "reservation outside engineering window")
        return dict(value)


def _write_receipt(path: Path | None, payload: Dict[str, object]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("--authorization", required=True, type=Path)
    init_parser.add_argument("--profile", required=True)
    init_parser.add_argument("--workspace", type=Path)
    init_parser.add_argument("--receipt", type=Path)

    reserve_parser = subparsers.add_parser("reserve")
    reserve_parser.add_argument("--authorization", required=True, type=Path)
    reserve_parser.add_argument("--profile", required=True)
    reserve_parser.add_argument("--run-id", required=True)
    reserve_parser.add_argument("--workspace", type=Path)
    reserve_parser.add_argument("--receipt", type=Path)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "init":
            receipt = initialize_campaign(
                authorization_path=args.authorization,
                profile=args.profile,
                workspace_path=args.workspace,
            )
            _write_receipt(args.receipt, receipt)
            print(json.dumps(receipt, indent=2, sort_keys=True))
            return 0
        if args.command == "reserve":
            receipt = reserve_attempt(
                authorization_path=args.authorization,
                run_id=args.run_id,
                profile=args.profile,
                workspace_path=args.workspace,
            )
            _write_receipt(args.receipt, receipt)
            print(json.dumps(receipt, indent=2, sort_keys=True))
            return 0
    except AttemptBudgetError as error:
        print(f"attempt budget error: {error}")
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
