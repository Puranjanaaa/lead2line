"""Orchestrates one sync cycle: pull recently-changed contacts, score them, write back,
and open a retention task for anyone who just crossed into the high-risk band.

This is what an Azure Function on a timer trigger (or a Power Automate flow
calling out to `api/main.py`'s `/sync/run`) would invoke on a schedule.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog

from churn_retention.config import Settings
from churn_retention.data.schema import (
    FIELD_CHURN_RISK_BAND,
    FIELD_CHURN_RISK_SCORE,
    FIELD_CHURN_SCORED_ON,
    FIELD_MODEL_VERSION,
    RiskBand,
)
from churn_retention.integration.dataverse_client import DataverseClient
from churn_retention.model.predict import ChurnModel, ScoredContact

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class SyncResult:
    contacts_evaluated: int
    contacts_updated: int
    retention_tasks_created: int
    newly_high_risk_contact_ids: list[str]


def run_sync_cycle(
    settings: Settings,
    dataverse_client: DataverseClient,
    model: ChurnModel,
) -> SyncResult:
    since = datetime.now(UTC) - timedelta(hours=settings.sync_lookback_hours)
    contacts = dataverse_client.get_contacts_modified_since(since, top=settings.sync_batch_size)

    scored = model.score_contacts(
        contacts,
        medium_threshold=settings.medium_risk_threshold,
        high_threshold=settings.high_risk_threshold,
    )

    updated = 0
    tasks_created = 0
    newly_high_risk: list[str] = []

    for result in scored:
        _write_back(dataverse_client, result)
        updated += 1

        if result.risk_band == RiskBand.HIGH:
            newly_high_risk.append(result.contact_id)
            dataverse_client.create_retention_task(
                contact_id=result.contact_id,
                subject="Proactive retention outreach recommended",
                description=(
                    f"Churn model flagged this customer as HIGH risk "
                    f"(probability={result.churn_probability:.2f}, "
                    f"model_version={result.model_version}). "
                    "Review recent support tickets, downtime events and billing "
                    "issues before contacting the customer."
                ),
            )
            tasks_created += 1

    log.info(
        "sync_cycle_complete",
        contacts_evaluated=len(contacts),
        contacts_updated=updated,
        retention_tasks_created=tasks_created,
    )
    return SyncResult(
        contacts_evaluated=len(contacts),
        contacts_updated=updated,
        retention_tasks_created=tasks_created,
        newly_high_risk_contact_ids=newly_high_risk,
    )


def _write_back(dataverse_client: DataverseClient, result: ScoredContact) -> None:
    dataverse_client.update_contact_score(
        contact_id=result.contact_id,
        fields={
            FIELD_CHURN_RISK_SCORE: round(result.churn_probability, 4),
            FIELD_CHURN_RISK_BAND: int(result.risk_band),
            FIELD_CHURN_SCORED_ON: datetime.now(UTC).isoformat(),
            FIELD_MODEL_VERSION: result.model_version,
        },
    )
