"""Seed data for the mock Dataverse store, shaped like real Dataverse Web API entities."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np

from churn_retention.data.schema import (
    FIELD_CONTACT_ID,
    FIELD_FULL_NAME,
    FIELD_MODIFIED_ON,
)
from churn_retention.data.synthetic import TARGET_COLUMN, generate_customers

_FIRST_NAMES = [
    "Olivia", "Noah", "Amelia", "Jack", "Isla", "George", "Ava", "Leo", "Freya", "Oscar",
]
_LAST_NAMES = ["Trevithick", "Polkinghorne", "Tremaine", "Angove", "Rowe", "Pascoe", "Rundle"]


def _to_native(value: Any) -> Any:
    """pandas/numpy scalar -> plain Python scalar, so FastAPI can JSON-encode it."""
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    return value


def seed_contacts(n: int = 60, seed: int = 7) -> dict[str, dict]:
    """Build an in-memory contacts table keyed by contactid, Dataverse-entity-shaped."""
    raw = generate_customers(n=n, seed=seed).drop(columns=[TARGET_COLUMN])
    now = datetime.now(UTC).isoformat()

    contacts: dict[str, dict] = {}
    for i, (contact_id, row) in enumerate(raw.iterrows()):
        entity = {k: _to_native(v) for k, v in row.to_dict().items()}
        entity[FIELD_CONTACT_ID] = contact_id
        first = _FIRST_NAMES[i % len(_FIRST_NAMES)]
        last = _LAST_NAMES[i % len(_LAST_NAMES)]
        entity[FIELD_FULL_NAME] = f"{first} {last}"
        entity[FIELD_MODIFIED_ON] = now
        # Write-back fields start unset, as they would for a contact never scored before.
        entity["cre1_churnriskscore"] = None
        entity["cre1_churnriskband"] = None
        entity["cre1_churnscoredon"] = None
        entity["cre1_churnmodelversion"] = None
        contacts[str(contact_id)] = entity
    return contacts
