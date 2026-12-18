#!/usr/bin/env python3
"""Tests for standalone attempt-budget campaign initialization and reservation semantics."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
import tempfile
import threading
import unittest

from infrastructure.attempt_budget import AttemptBudgetError, initialize_campaign, reserve_attempt


def _iso_after(hours: int) -> str:
    value = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
    return value.isoformat().replace("+00:00", "Z")


class AttemptBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.auth = self.root / "authorization.json"
        self.ledger = self.root / "attempt-budget-ledger.json"
        self.default_expires_at = _iso_after(4)

    def write_authorization(
        self,
        *,
        auth_path: Path | None = None,
        run_id: str = "multi-vtep-fixture-run-1",
        one_use_identity: str = "a" * 40,
        scope: str = "standalone-type2",
        max_attempts: int,
        profiles: list[str],
        permitted_scopes: list[str] | None = None,
        expires_at: str | None = None,
        min_free_bytes: int = 0,
        ledger_path: Path | None = None,
        ledger_identity: str = "ledger-campaign-standalone-unified",
    ) -> None:
        payload = {
            "runID": run_id,
            "scope": scope,
            "oneUseIdentity": one_use_identity,
            "attemptBudget": {
                "campaignID": "campaign-standalone-unified",
                "maxAttempts": max_attempts,
                "authorizedProfiles": profiles,
                "permittedScopes": permitted_scopes or [scope],
                "expiresAt": expires_at or self.default_expires_at,
                "ledgerPath": str(ledger_path or self.ledger),
                "ledgerIdentity": ledger_identity,
                "minFreeBytes": min_free_bytes,
            },
        }
        target = auth_path or self.auth
        target.write_text(json.dumps(payload), encoding="utf-8")
        target.chmod(0o600)

    def test_reservation_and_exhaustion(self) -> None:
        self.write_authorization(
            run_id="run-a1",
            max_attempts=1,
            profiles=["standalone-type2"],
        )
        init_receipt = initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        self.assertTrue(init_receipt["initialized"])

        first = reserve_attempt(
            authorization_path=self.auth,
            run_id="run-a1",
            profile="standalone-type2",
            workspace_path=self.root,
        )
        self.assertEqual(first["remainingAttempts"], 0)

        with self.assertRaisesRegex(AttemptBudgetError, "duplicate run reservation is not allowed"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-a1",
                profile="standalone-type2",
                workspace_path=self.root,
            )

        self.write_authorization(
            run_id="run-a2",
            one_use_identity="b" * 40,
            max_attempts=1,
            profiles=["standalone-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "attempt budget exhausted"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-a2",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_missing_ledger_fail_closed_without_implicit_creation(self) -> None:
        self.write_authorization(
            run_id="run-a3",
            max_attempts=2,
            profiles=["standalone-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "ledger anchor is missing"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-a3",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_unauthorized_profile_and_expired_campaign(self) -> None:
        self.write_authorization(
            run_id="run-b1",
            scope="standalone-multivtep-type2",
            max_attempts=2,
            profiles=["standalone-type2"],
            permitted_scopes=["standalone-multivtep-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "profile not authorized"):
            initialize_campaign(
                authorization_path=self.auth,
                profile="standalone-multivtep-type2",
                workspace_path=self.root,
            )

        self.write_authorization(
            run_id="run-a4",
            max_attempts=2,
            profiles=["standalone-type2"],
            expires_at=_iso_after(-1),
        )
        with self.assertRaisesRegex(AttemptBudgetError, "campaign expired"):
            initialize_campaign(
                authorization_path=self.auth,
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_corrupt_ledger_and_policy_mismatch_rejected(self) -> None:
        self.write_authorization(
            run_id="run-a5",
            max_attempts=2,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )

        self.ledger.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(AttemptBudgetError, "ledger is malformed"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-a5",
                profile="standalone-type2",
                workspace_path=self.root,
            )

        campaign_anchor = Path(str(self.ledger) + ".campaign")
        if self.ledger.exists():
            self.ledger.unlink()
        if campaign_anchor.exists():
            campaign_anchor.unlink()
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        self.write_authorization(
            run_id="run-a6",
            one_use_identity="c" * 40,
            max_attempts=99,
            profiles=["standalone-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "maxAttempts mismatch"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-a6",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_concurrent_reservations_consume_single_slot(self) -> None:
        self.write_authorization(
            auth_path=self.auth,
            run_id="run-c1",
            one_use_identity="d" * 40,
            max_attempts=1,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        auth_second = self.root / "authorization-second.json"
        self.write_authorization(
            auth_path=auth_second,
            run_id="run-c2",
            one_use_identity="e" * 40,
            max_attempts=1,
            profiles=["standalone-type2"],
        )

        outcomes = []
        errors = []

        def reserve(auth_path: Path, run_id: str) -> None:
            try:
                outcomes.append(
                    reserve_attempt(
                        authorization_path=auth_path,
                        run_id=run_id,
                        profile="standalone-type2",
                        workspace_path=self.root,
                    )
                )
            except AttemptBudgetError as error:
                errors.append(str(error))

        threads = [
            threading.Thread(target=reserve, args=(self.auth, "run-c1")),
            threading.Thread(target=reserve, args=(auth_second, "run-c2")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(outcomes), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("attempt budget exhausted", errors[0])

    def test_unauthorized_budget_increase_rejected_by_existing_ledger(self) -> None:
        self.write_authorization(
            run_id="run-z1",
            max_attempts=1,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        reserve_attempt(
            authorization_path=self.auth,
            run_id="run-z1",
            profile="standalone-type2",
            workspace_path=self.root,
        )

        self.write_authorization(
            run_id="run-z2",
            one_use_identity="f" * 40,
            max_attempts=2,
            profiles=["standalone-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "maxAttempts mismatch"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-z2",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_initialized_campaign_missing_ledger_is_rejected(self) -> None:
        self.write_authorization(
            run_id="run-d1",
            max_attempts=2,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        self.ledger.unlink()
        with self.assertRaisesRegex(AttemptBudgetError, "ledger is missing for initialized campaign"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-d1",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_alternative_ledger_path_cannot_reset_campaign(self) -> None:
        self.write_authorization(
            run_id="run-e1",
            max_attempts=2,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        reserve_attempt(
            authorization_path=self.auth,
            run_id="run-e1",
            profile="standalone-type2",
            workspace_path=self.root,
        )

        other_ledger = self.root / "alternate" / "attempt-budget-ledger.json"
        self.write_authorization(
            run_id="run-e2",
            one_use_identity="g" * 40,
            max_attempts=2,
            profiles=["standalone-type2"],
            ledger_path=other_ledger,
        )
        with self.assertRaisesRegex(AttemptBudgetError, "different ledger path"):
            initialize_campaign(
                authorization_path=self.auth,
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_run_identity_and_scope_binding_are_enforced(self) -> None:
        self.write_authorization(
            run_id="run-f1",
            max_attempts=2,
            profiles=["standalone-type2"],
            permitted_scopes=["standalone-type2"],
            scope="standalone-type2",
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        with self.assertRaisesRegex(AttemptBudgetError, "run identity does not match owner authorization"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-f2",
                profile="standalone-type2",
                workspace_path=self.root,
            )

        self.write_authorization(
            run_id="run-f3",
            one_use_identity="h" * 40,
            max_attempts=2,
            profiles=["standalone-type2"],
            permitted_scopes=["standalone-type2"],
            scope="standalone-multivtep-type2",
        )
        with self.assertRaisesRegex(AttemptBudgetError, "authorization scope does not match profile"):
            initialize_campaign(
                authorization_path=self.auth,
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_free_space_policy_is_enforced(self) -> None:
        self.write_authorization(
            run_id="run-g1",
            max_attempts=2,
            profiles=["standalone-type2"],
            min_free_bytes=10**30,
        )
        with self.assertRaisesRegex(AttemptBudgetError, "insufficient free disk space"):
            initialize_campaign(
                authorization_path=self.auth,
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_one_use_identity_cannot_reserve_twice_with_new_run_identity(self) -> None:
        self.write_authorization(
            run_id="run-h1",
            one_use_identity="z" * 40,
            max_attempts=3,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        reserve_attempt(
            authorization_path=self.auth,
            run_id="run-h1",
            profile="standalone-type2",
            workspace_path=self.root,
        )

        self.write_authorization(
            run_id="run-h2",
            one_use_identity="z" * 40,
            max_attempts=3,
            profiles=["standalone-type2"],
        )
        with self.assertRaisesRegex(AttemptBudgetError, "one-use identity is already consumed"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="run-h2",
                profile="standalone-type2",
                workspace_path=self.root,
            )

    def test_existing_reservation_entries_must_be_well_formed(self) -> None:
        self.write_authorization(
            run_id="fixture-run-first-attempt",
            one_use_identity="j" * 40,
            max_attempts=5,
            profiles=["standalone-type2"],
        )
        initialize_campaign(
            authorization_path=self.auth,
            profile="standalone-type2",
            workspace_path=self.root,
        )
        ledger_payload = json.loads(self.ledger.read_text(encoding="utf-8"))
        base_entry = {
            "runID": "run-prev",
            "profile": "standalone-type2",
            "scope": "standalone-type2",
            "authorizationOneUseIdentity": "k" * 40,
            "reservedAt": _iso_after(1),
            "state": "reserved",
        }
        cases = [
            ("reservation key/run identity mismatch", "runID mismatch", lambda entry: {**entry, "runID": "other-run"}),
            ("reservation profile is invalid or unauthorized", "profile mismatch", lambda entry: {**entry, "profile": "standalone-multivtep-type2"}),
            ("reservation scope is invalid or unauthorized", "scope mismatch", lambda entry: {**entry, "scope": "standalone-multivtep-type2"}),
            ("reservation timestamp is missing", "timestamp missing", lambda entry: {key: value for key, value in entry.items() if key != "reservedAt"}),
            ("reservation state is invalid", "state mismatch", lambda entry: {**entry, "state": "released"}),
        ]
        for expected_error, _case_name, mutate in cases:
            with self.subTest(error=expected_error):
                mutated = json.loads(json.dumps(ledger_payload))
                mutated["reservations"] = {"run-prev": mutate(dict(base_entry))}
                self.ledger.write_text(json.dumps(mutated, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(AttemptBudgetError, expected_error):
                    reserve_attempt(
                        authorization_path=self.auth,
                        run_id="fixture-run-first-attempt",
                        profile="standalone-type2",
                        workspace_path=self.root,
                    )

        duplicate = json.loads(json.dumps(ledger_payload))
        duplicate["reservations"] = {
            "run-prev": dict(base_entry),
            "run-prev-2": {
                **base_entry,
                "runID": "run-prev-2",
            },
        }
        self.ledger.write_text(json.dumps(duplicate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(AttemptBudgetError, "reservation one-use identity is duplicated"):
            reserve_attempt(
                authorization_path=self.auth,
                run_id="fixture-run-first-attempt",
                profile="standalone-type2",
                workspace_path=self.root,
            )


if __name__ == "__main__":
    unittest.main()
