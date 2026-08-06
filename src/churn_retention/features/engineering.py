"""Turn raw Dataverse-shaped customer fields into a model-ready feature frame.

This is the one place feature logic lives. Both training (`model/train.py`,
over the synthetic dataset) and inference (`api/main.py`, over live contacts
pulled from Dataverse) call `build_feature_frame`, so the two paths can never
silently diverge -- a common source of train/serve skew.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from churn_retention.data.schema import (
    FIELD_AVG_RESOLUTION_HOURS,
    FIELD_BILLING_ISSUES_90D,
    FIELD_CONTRACT_MONTHS_REMAINING,
    FIELD_DOWNTIME_EVENTS_90D,
    FIELD_HAS_BUNDLE,
    FIELD_MONTHLY_SPEND_GBP,
    FIELD_SUPPORT_TICKETS_90D,
    FIELD_TENURE_MONTHS,
    FIELD_USAGE_TREND_PCT,
)

# Fixed column order the model was trained on. Inference builds this exact
# set in this exact order -- a mismatch here is the classic silent bug that
# makes a model score garbage without ever raising an exception.
FEATURE_COLUMNS: list[str] = [
    "tenure_months",
    "tenure_months_log",
    "monthly_spend_gbp",
    "support_tickets_90d",
    "ticket_rate_per_month",
    "avg_resolution_hours",
    "downtime_events_90d",
    "downtime_rate_per_month",
    "billing_issues_90d",
    "billing_issue_rate_per_month",
    "usage_trend_pct",
    "contract_months_remaining",
    "near_contract_end",
    "has_bundle",
    "ticket_to_downtime_ratio",
]

# Dataverse columns are nullable; a support/case integration outage can leave
# these blank for a batch of contacts. Missingness itself can be predictive
# (e.g. a customer with no logged tickets because the integration lagged, not
# because they're happy) so we impute *and* keep an explicit flag per field
# rather than silently zero-filling.
_NULLABLE_RAW_FIELDS = [
    FIELD_SUPPORT_TICKETS_90D,
    FIELD_DOWNTIME_EVENTS_90D,
    FIELD_BILLING_ISSUES_90D,
    FIELD_AVG_RESOLUTION_HOURS,
]


def build_feature_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Build the model feature matrix from raw Dataverse-field-named columns.

    `raw` must contain the columns in `churn_retention.data.schema.RAW_FEATURE_FIELDS`,
    indexed by contactid. Missing values in nullable source fields are median-imputed
    with an accompanying `<field>_was_missing` diagnostic column (not fed to the
    model, but returned for monitoring/logging).
    """
    missing_cols = set([FIELD_TENURE_MONTHS, FIELD_MONTHLY_SPEND_GBP, *_NULLABLE_RAW_FIELDS,
                         FIELD_USAGE_TREND_PCT, FIELD_CONTRACT_MONTHS_REMAINING,
                         FIELD_HAS_BUNDLE]) - set(raw.columns)
    if missing_cols:
        raise ValueError(f"raw frame is missing required source columns: {sorted(missing_cols)}")

    df = raw.copy()
    missingness = {}
    for field in _NULLABLE_RAW_FIELDS:
        was_missing = df[field].isna()
        if was_missing.any():
            df[field] = df[field].fillna(df[field].median())
        missingness[f"{field}_was_missing"] = was_missing

    out = pd.DataFrame(index=df.index)
    out["tenure_months"] = df[FIELD_TENURE_MONTHS].astype(float)
    out["tenure_months_log"] = np.log1p(out["tenure_months"].clip(lower=0))
    out["monthly_spend_gbp"] = df[FIELD_MONTHLY_SPEND_GBP].astype(float)

    out["support_tickets_90d"] = df[FIELD_SUPPORT_TICKETS_90D].astype(float)
    out["ticket_rate_per_month"] = out["support_tickets_90d"] / 3.0

    out["avg_resolution_hours"] = df[FIELD_AVG_RESOLUTION_HOURS].astype(float)

    out["downtime_events_90d"] = df[FIELD_DOWNTIME_EVENTS_90D].astype(float)
    out["downtime_rate_per_month"] = out["downtime_events_90d"] / 3.0

    out["billing_issues_90d"] = df[FIELD_BILLING_ISSUES_90D].astype(float)
    out["billing_issue_rate_per_month"] = out["billing_issues_90d"] / 3.0

    out["usage_trend_pct"] = df[FIELD_USAGE_TREND_PCT].astype(float)
    out["contract_months_remaining"] = df[FIELD_CONTRACT_MONTHS_REMAINING].astype(float)
    out["near_contract_end"] = (out["contract_months_remaining"] < 3).astype(float)

    out["has_bundle"] = df[FIELD_HAS_BUNDLE].astype(float)

    out["ticket_to_downtime_ratio"] = out["support_tickets_90d"] / (
        out["downtime_events_90d"] + 1.0
    )

    for name, flag in missingness.items():
        out[name] = flag.astype(bool)

    ordered = out[FEATURE_COLUMNS + list(missingness.keys())]
    return ordered
