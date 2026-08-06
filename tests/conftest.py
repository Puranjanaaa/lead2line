from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from churn_retention.config import Settings
from churn_retention.integration.auth import DataverseAuthClient
from churn_retention.integration.dataverse_client import DataverseClient
from churn_retention.model.predict import ChurnModel
from churn_retention.model.train import train_and_save
from mock_dataverse.server import app as mock_app
from mock_dataverse.server import reset_state

MOCK_DATAVERSE_BASE_URL = "http://mockserver"


def make_dataverse_http_client() -> TestClient:
    """A `starlette.testclient.TestClient` is a real `httpx.Client` subclass whose
    transport runs an ASGI app in-process (via a background portal), so it's a
    drop-in for the `httpx.Client` our sync `DataverseClient`/`DataverseAuthClient`
    expect -- no real network, no second process, but genuinely exercised HTTP
    request/response handling (headers, status codes, JSON bodies).
    """
    return TestClient(mock_app, base_url=MOCK_DATAVERSE_BASE_URL)


@pytest.fixture(scope="session")
def trained_model_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Train a small-but-real model once per test session; reused by every test that scores."""
    model_dir = tmp_path_factory.mktemp("model")
    model_path = model_dir / "churn_model.joblib"
    settings = Settings(model_path=model_path)
    train_and_save(settings=settings, n_samples=1500, seed=42, output_path=model_path)
    return model_path


@pytest.fixture
def churn_model(trained_model_path: Path) -> ChurnModel:
    return ChurnModel(trained_model_path)


@pytest.fixture
def settings(trained_model_path: Path) -> Settings:
    return Settings(
        dataverse_base_url=MOCK_DATAVERSE_BASE_URL,
        use_mock_auth=True,
        model_path=trained_model_path,
        sync_batch_size=100,
        sync_lookback_hours=24 * 365,  # generous, so seeded fixtures are always "recent enough"
    )


@pytest.fixture
def mock_dataverse_state():
    """Fresh, deterministic mock Dataverse store for each test."""
    reset_state(n=30, seed=7)
    yield
    reset_state(n=30, seed=7)


@pytest.fixture
def dataverse_client(settings: Settings, mock_dataverse_state: None) -> DataverseClient:
    http_client = make_dataverse_http_client()
    auth_client = DataverseAuthClient(settings, http_client=http_client)
    return DataverseClient(settings, auth_client=auth_client, http_client=http_client)
