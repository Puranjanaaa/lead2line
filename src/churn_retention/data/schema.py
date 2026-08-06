"""Single source of truth for the Dataverse `contact` schema this service touches.

A real environment would define these as custom columns on a solution-aware
publisher prefix (here `cre1_`, standing in for an org-specific one). Keeping
the field names in one place means the synthetic data generator, the mock
Dataverse server, and the real Dataverse client can never drift from each other.
"""

from __future__ import annotations

from enum import IntEnum

from pydantic import BaseModel, Field


class RiskBand(IntEnum):
    """Maps to a Dataverse choice (option set) column: cre1_churnriskband."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3

    @classmethod
    def from_score(cls, score: float, medium_threshold: float, high_threshold: float) -> RiskBand:
        if score >= high_threshold:
            return cls.HIGH
        if score >= medium_threshold:
            return cls.MEDIUM
        return cls.LOW


# Standard Dataverse `contact` columns this service reads.
FIELD_CONTACT_ID = "contactid"
FIELD_FULL_NAME = "fullname"
FIELD_MODIFIED_ON = "modifiedon"

# Custom columns (publisher prefix cre1_) carrying telco/ISP customer-health
# signals sourced from provisioning, billing and CRM case data via existing
# integrations. This service does not own these fields, only reads them.
FIELD_TENURE_MONTHS = "cre1_tenuremonths"
FIELD_MONTHLY_SPEND_GBP = "cre1_monthlyspendgbp"
FIELD_SUPPORT_TICKETS_90D = "cre1_supporttickets90d"
FIELD_AVG_RESOLUTION_HOURS = "cre1_avgresolutionhours"
FIELD_DOWNTIME_EVENTS_90D = "cre1_downtimeevents90d"
FIELD_BILLING_ISSUES_90D = "cre1_billingissues90d"
FIELD_USAGE_TREND_PCT = "cre1_usagetrendpct"
FIELD_CONTRACT_MONTHS_REMAINING = "cre1_contractmonthsremaining"
FIELD_HAS_BUNDLE = "cre1_hasbundle"

# Custom columns this service owns and writes back.
FIELD_CHURN_RISK_SCORE = "cre1_churnriskscore"
FIELD_CHURN_RISK_BAND = "cre1_churnriskband"
FIELD_CHURN_SCORED_ON = "cre1_churnscoredon"
FIELD_MODEL_VERSION = "cre1_churnmodelversion"

RAW_FEATURE_FIELDS = [
    FIELD_TENURE_MONTHS,
    FIELD_MONTHLY_SPEND_GBP,
    FIELD_SUPPORT_TICKETS_90D,
    FIELD_AVG_RESOLUTION_HOURS,
    FIELD_DOWNTIME_EVENTS_90D,
    FIELD_BILLING_ISSUES_90D,
    FIELD_USAGE_TREND_PCT,
    FIELD_CONTRACT_MONTHS_REMAINING,
    FIELD_HAS_BUNDLE,
]

WRITE_BACK_FIELDS = [
    FIELD_CHURN_RISK_SCORE,
    FIELD_CHURN_RISK_BAND,
    FIELD_CHURN_SCORED_ON,
    FIELD_MODEL_VERSION,
]


class ContactRecord(BaseModel):
    """A `contact` row as this service sees it, decoupled from the raw Dataverse JSON shape.

    Aliases are inlined as string literals (rather than referencing the
    FIELD_* constants above) because pydantic's typing requires a literal for
    static alias checking -- kept in sync with FIELD_* via `test_features.py`
    /`test_dataverse_client.py`, which exercise both against real data.
    """

    contact_id: str = Field(..., alias="contactid")
    full_name: str | None = Field(default=None, alias="fullname")
    modified_on: str | None = Field(default=None, alias="modifiedon")

    tenure_months: float = Field(..., alias="cre1_tenuremonths")
    monthly_spend_gbp: float = Field(..., alias="cre1_monthlyspendgbp")
    support_tickets_90d: float = Field(..., alias="cre1_supporttickets90d")
    avg_resolution_hours: float = Field(..., alias="cre1_avgresolutionhours")
    downtime_events_90d: float = Field(..., alias="cre1_downtimeevents90d")
    billing_issues_90d: float = Field(..., alias="cre1_billingissues90d")
    usage_trend_pct: float = Field(..., alias="cre1_usagetrendpct")
    contract_months_remaining: float = Field(..., alias="cre1_contractmonthsremaining")
    has_bundle: bool = Field(..., alias="cre1_hasbundle")

    model_config = {"populate_by_name": True}
