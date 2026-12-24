"""Transaction-scoped advisory locks for check-then-write sequences.

Two requests that each check "is anything running?" and then insert can both pass the check
under READ COMMITTED. Taking one of these locks before the check makes the second request wait
until the first commits; its check then sees the first one's rows. The lock is released at
commit or rollback, and needs no table privilege, so it works for the app roles under RLS.
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


class Scope(enum.IntEnum):
    """The first key of the two-key lock, so different kinds of lock never collide."""

    # Starting an analysis, and deleting records or imports (which refuse while one runs).
    PIPELINE = 1
    # Writing an opportunity's current score inputs (one current value per input).
    SCORE_INPUTS = 2
    # Starting a PRD, its stories or a report, and saving a PRD version: one at a time per
    # item, document or workspace (the keys are different IDs).
    DOCUMENTS = 3


def lock(db: Session, scope: Scope, key: uuid.UUID) -> None:
    """Wait for, then hold until the transaction ends, the lock on (scope, key)."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(:scope, hashtext(:key))"),
        {"scope": int(scope), "key": str(key)},
    )
