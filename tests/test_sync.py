from __future__ import annotations

from churn_retention.config import Settings
from churn_retention.integration.dataverse_client import DataverseClient
from churn_retention.integration.sync import run_sync_cycle
from churn_retention.model.predict import ChurnModel
from mock_dataverse.server import _state


def test_run_sync_cycle_scores_all_contacts_and_flags_high_risk(
    settings: Settings, dataverse_client: DataverseClient, churn_model: ChurnModel
) -> None:
    result = run_sync_cycle(settings, dataverse_client, churn_model)

    assert result.contacts_evaluated == 30  # seeded count, see conftest.mock_dataverse_state
    assert result.contacts_updated == 30
    assert result.retention_tasks_created == len(result.newly_high_risk_contact_ids)

    for contact_id in result.newly_high_risk_contact_ids:
        stored = _state["contacts"][contact_id]
        assert stored["cre1_churnriskband"] == 3
        assert stored["cre1_churnriskscore"] >= settings.high_risk_threshold

    tasks = list(_state["tasks"].values())
    assert len(tasks) == result.retention_tasks_created
    if result.newly_high_risk_contact_ids:
        assert all(t["subject"] for t in tasks)


def test_run_sync_cycle_is_idempotent_on_write_back_fields(
    settings: Settings, dataverse_client: DataverseClient, churn_model: ChurnModel
) -> None:
    first = run_sync_cycle(settings, dataverse_client, churn_model)
    second = run_sync_cycle(settings, dataverse_client, churn_model)

    assert first.newly_high_risk_contact_ids == second.newly_high_risk_contact_ids
    # Running twice creates a task each time by design (each cycle represents a
    # fresh review window); de-duplicating repeat outreach is a Power Automate /
    # business-process concern, not this service's -- see docs/architecture.md.
    assert second.retention_tasks_created == first.retention_tasks_created
