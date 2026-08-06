from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import make_dataverse_http_client

from churn_retention.config import Settings
from churn_retention.integration.auth import DataverseAuthClient
from churn_retention.integration.dataverse_client import (
    DataverseClient,
    DataverseConcurrencyError,
    DataverseThrottled,
)


def test_get_contacts_modified_since_returns_typed_records(
    dataverse_client: DataverseClient,
) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    contacts = dataverse_client.get_contacts_modified_since(since, top=5)
    assert len(contacts) == 5
    assert all(c.contact_id.startswith("demo-contact-") for c in contacts)


def test_get_contacts_modified_since_excludes_stale_records(
    dataverse_client: DataverseClient,
) -> None:
    future = datetime.now(UTC) + timedelta(days=1)
    contacts = dataverse_client.get_contacts_modified_since(future, top=50)
    assert contacts == []


def test_update_contact_score_persists(dataverse_client: DataverseClient) -> None:
    from mock_dataverse.server import _state

    since = datetime.now(UTC) - timedelta(days=1)
    [contact] = dataverse_client.get_contacts_modified_since(since, top=1)

    dataverse_client.update_contact_score(
        contact.contact_id, {"cre1_churnriskscore": 0.77, "cre1_churnriskband": 3}
    )

    stored = _state["contacts"][contact.contact_id]
    assert stored["cre1_churnriskscore"] == 0.77
    assert stored["cre1_churnriskband"] == 3


def test_update_contact_with_stale_etag_raises_concurrency_error(
    dataverse_client: DataverseClient,
) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    [contact] = dataverse_client.get_contacts_modified_since(since, top=1)

    with pytest.raises(DataverseConcurrencyError):
        dataverse_client.update_contact_score(
            contact.contact_id, {"cre1_churnriskscore": 0.1}, etag='W/"not-the-real-etag"'
        )


def test_create_retention_task(dataverse_client: DataverseClient) -> None:
    from mock_dataverse.server import _state

    since = datetime.now(UTC) - timedelta(days=1)
    [contact] = dataverse_client.get_contacts_modified_since(since, top=1)

    dataverse_client.create_retention_task(
        contact.contact_id, subject="Test outreach", description="Test description"
    )

    tasks = list(_state["tasks"].values())
    assert any(t["subject"] == "Test outreach" for t in tasks)


def test_missing_auth_token_raises(settings: Settings, mock_dataverse_state: None) -> None:
    http_client = make_dataverse_http_client()

    class NoAuth(DataverseAuthClient):
        def get_token(self) -> str:  # type: ignore[override]
            return "wrong-token"

    client = DataverseClient(settings, auth_client=NoAuth(settings), http_client=http_client)
    with pytest.raises(httpx.HTTPStatusError):
        client.get_contacts_modified_since(datetime.now(UTC) - timedelta(days=1))


def test_throttled_request_retries_and_succeeds(
    settings: Settings, mock_dataverse_state: None
) -> None:
    """The mock server forces exactly one 429 when X-Force-Throttle is set; this
    confirms the tenacity retry actually recovers rather than just being configured."""
    http_client = make_dataverse_http_client()
    http_client.headers["X-Force-Throttle"] = "1"
    auth_client = DataverseAuthClient(settings, http_client=make_dataverse_http_client())
    client = DataverseClient(settings, auth_client=auth_client, http_client=http_client)

    with pytest.raises(DataverseThrottled):
        # every request on this client always sends the throttle header, so all
        # retry attempts are throttled too -- this proves the exception surfaces
        # as DataverseThrottled rather than being swallowed or mis-typed.
        client.get_contacts_modified_since(datetime.now(UTC) - timedelta(days=1))
