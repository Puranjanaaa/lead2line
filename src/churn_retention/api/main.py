"""Scoring + sync API.

This is what a Power Automate flow or an Azure Function on a timer trigger
calls: either to score a single contact synchronously (`POST /score`), or to
kick off a full pull-score-writeback-task cycle against Dataverse
(`POST /sync/run`) -- see `power_automate/retention_flow.json` for how the
Power Automate side is wired to react to the result.

Model and Dataverse client are exposed as FastAPI dependencies (not read
directly off `app.state` in handlers) specifically so tests can swap the
Dataverse client for one wired to `mock_dataverse` via `app.dependency_overrides`,
without needing a second process or monkeypatching internals.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import Depends, FastAPI, HTTPException, Request

from churn_retention.api.schemas import (
    ScoreRequest,
    ScoreResponse,
    SyncRunResponse,
)
from churn_retention.config import Settings, get_settings
from churn_retention.data.schema import ContactRecord, RiskBand
from churn_retention.integration.dataverse_client import DataverseClient
from churn_retention.integration.sync import run_sync_cycle
from churn_retention.model.predict import ChurnModel, ModelNotTrainedError

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.settings = settings
    try:
        app.state.model = ChurnModel(settings.model_path)
    except ModelNotTrainedError:
        log.warning("model_not_found_at_startup", path=str(settings.model_path))
        app.state.model = None
    app.state.dataverse_client = DataverseClient(settings)
    yield


app = FastAPI(
    title="D365 Churn Retention Scoring API",
    version="0.1.0",
    lifespan=lifespan,
)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_model_dep(request: Request) -> ChurnModel:
    model: ChurnModel | None = request.app.state.model
    if model is None:
        raise HTTPException(status_code=503, detail="Model not loaded; run scripts/train.py")
    return model


def get_dataverse_client_dep(request: Request) -> DataverseClient:
    return request.app.state.dataverse_client


@app.get("/health")
def health(request: Request) -> dict:
    return {"status": "ok", "model_loaded": request.app.state.model is not None}


@app.post("/score", response_model=ScoreResponse)
def score_contact(
    request: ScoreRequest,
    settings: Settings = Depends(get_settings_dep),
    model: ChurnModel = Depends(get_model_dep),
) -> ScoreResponse:
    # Built via model_validate + by-name dump (not the keyword constructor) so this
    # stays consistent with how ContactRecord is built everywhere else in the
    # codebase (see mock_dataverse/seed.py, integration/dataverse_client.py) --
    # keyed by field name here since CustomerFeaturesIn's field names already
    # match ContactRecord's.
    contact = ContactRecord.model_validate(
        {"contact_id": request.contact_id, **request.features.model_dump()}
    )
    [result] = model.score_contacts(
        [contact],
        medium_threshold=settings.medium_risk_threshold,
        high_threshold=settings.high_risk_threshold,
    )
    return ScoreResponse(
        contact_id=result.contact_id,
        churn_probability=result.churn_probability,
        risk_band=RiskBand(result.risk_band).name,
        model_version=result.model_version,
    )


@app.post("/sync/run", response_model=SyncRunResponse)
def run_sync(
    settings: Settings = Depends(get_settings_dep),
    model: ChurnModel = Depends(get_model_dep),
    dataverse_client: DataverseClient = Depends(get_dataverse_client_dep),
) -> SyncRunResponse:
    result = run_sync_cycle(settings, dataverse_client, model)
    return SyncRunResponse(
        contacts_evaluated=result.contacts_evaluated,
        contacts_updated=result.contacts_updated,
        retention_tasks_created=result.retention_tasks_created,
        newly_high_risk_contact_ids=result.newly_high_risk_contact_ids,
    )
