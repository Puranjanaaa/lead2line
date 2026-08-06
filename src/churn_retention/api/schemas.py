"""Request/response models for the scoring API. Kept separate from the
Dataverse-facing `ContactRecord` in `data/schema.py` -- this is the public,
versioned contract external callers (Power Automate, a future dashboard) see,
and it's free to diverge from the internal Dataverse field-naming convention.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CustomerFeaturesIn(BaseModel):
    tenure_months: float = Field(..., ge=0)
    monthly_spend_gbp: float = Field(..., ge=0)
    support_tickets_90d: float = Field(..., ge=0)
    avg_resolution_hours: float = Field(..., ge=0)
    downtime_events_90d: float = Field(..., ge=0)
    billing_issues_90d: float = Field(..., ge=0)
    usage_trend_pct: float
    contract_months_remaining: float = Field(..., ge=0)
    has_bundle: bool


class ScoreRequest(BaseModel):
    contact_id: str
    features: CustomerFeaturesIn


class ScoreResponse(BaseModel):
    contact_id: str
    churn_probability: float
    risk_band: str
    model_version: str


class SyncRunResponse(BaseModel):
    contacts_evaluated: int
    contacts_updated: int
    retention_tasks_created: int
    newly_high_risk_contact_ids: list[str]
