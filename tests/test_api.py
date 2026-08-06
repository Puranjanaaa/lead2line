from __future__ import annotations

from pathlib import Path

import pytest
from conftest import MOCK_DATAVERSE_BASE_URL, make_dataverse_http_client
from fastapi.testclient import TestClient

from churn_retention.api.main import app, get_dataverse_client_dep
from churn_retention.config import Settings
from churn_retention.integration.auth import DataverseAuthClient
from churn_retention.integration.dataverse_client import DataverseClient
from mock_dataverse.server import reset_state


@pytest.fixture
def api_client(monkeypatch: pytest.MonkeyPatch, trained_model_path: Path) -> TestClient:
    monkeypatch.setenv("CHURN_MODEL_PATH", str(trained_model_path))
    monkeypatch.setenv("CHURN_DATAVERSE_BASE_URL", MOCK_DATAVERSE_BASE_URL)
    monkeypatch.setenv("CHURN_USE_MOCK_AUTH", "true")
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_health_reports_model_loaded(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model_loaded": True}


def test_score_endpoint_returns_probability_and_band(api_client: TestClient) -> None:
    payload = {
        "contact_id": "api-test-1",
        "features": {
            "tenure_months": 2.0,
            "monthly_spend_gbp": 40.0,
            "support_tickets_90d": 9.0,
            "avg_resolution_hours": 40.0,
            "downtime_events_90d": 7.0,
            "billing_issues_90d": 5.0,
            "usage_trend_pct": -70.0,
            "contract_months_remaining": 0.5,
            "has_bundle": False,
        },
    }
    response = api_client.post("/score", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["contact_id"] == "api-test-1"
    assert 0.0 <= body["churn_probability"] <= 1.0
    assert body["risk_band"] in {"LOW", "MEDIUM", "HIGH"}


def test_score_endpoint_rejects_invalid_payload(api_client: TestClient) -> None:
    response = api_client.post("/score", json={"contact_id": "bad", "features": {}})
    assert response.status_code == 422


def test_sync_run_endpoint_scores_and_updates_mock_dataverse(
    api_client: TestClient, trained_model_path: Path
) -> None:
    reset_state(n=15, seed=11)
    settings = Settings(
        dataverse_base_url=MOCK_DATAVERSE_BASE_URL,
        use_mock_auth=True,
        model_path=trained_model_path,
        sync_batch_size=100,
        sync_lookback_hours=24 * 365,
    )
    http_client = make_dataverse_http_client()
    auth_client = DataverseAuthClient(settings, http_client=http_client)
    mock_client = DataverseClient(settings, auth_client=auth_client, http_client=http_client)

    app.dependency_overrides[get_dataverse_client_dep] = lambda: mock_client

    response = api_client.post("/sync/run")

    assert response.status_code == 200
    body = response.json()
    assert body["contacts_evaluated"] == 15
    assert body["contacts_updated"] == 15
    assert body["retention_tasks_created"] == len(body["newly_high_risk_contact_ids"])
