from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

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
from churn_retention.data.synthetic import TARGET_COLUMN, generate_customers
from churn_retention.features.engineering import FEATURE_COLUMNS, build_feature_frame


def test_build_feature_frame_produces_expected_columns_in_order() -> None:
    raw = generate_customers(n=50, seed=3).drop(columns=[TARGET_COLUMN])
    features = build_feature_frame(raw)
    assert list(features.columns[: len(FEATURE_COLUMNS)]) == FEATURE_COLUMNS
    assert len(features) == 50
    assert features.index.equals(raw.index)


def test_build_feature_frame_raises_on_missing_required_column() -> None:
    raw = generate_customers(n=10, seed=3).drop(columns=[TARGET_COLUMN, FIELD_TENURE_MONTHS])
    with pytest.raises(ValueError, match="missing required source columns"):
        build_feature_frame(raw)


def test_build_feature_frame_imputes_nullable_fields_and_flags_missingness() -> None:
    raw = generate_customers(n=20, seed=3).drop(columns=[TARGET_COLUMN])
    raw.loc[raw.index[0], FIELD_SUPPORT_TICKETS_90D] = np.nan

    features = build_feature_frame(raw)

    assert not features["support_tickets_90d"].isna().any()
    assert features.loc[raw.index[0], f"{FIELD_SUPPORT_TICKETS_90D}_was_missing"] == True  # noqa: E712
    assert features.loc[raw.index[1], f"{FIELD_SUPPORT_TICKETS_90D}_was_missing"] == False  # noqa: E712


def test_near_contract_end_flag() -> None:
    raw = pd.DataFrame(
        {
            FIELD_TENURE_MONTHS: [10.0, 10.0],
            FIELD_MONTHLY_SPEND_GBP: [40.0, 40.0],
            FIELD_SUPPORT_TICKETS_90D: [1.0, 1.0],
            FIELD_AVG_RESOLUTION_HOURS: [5.0, 5.0],
            FIELD_DOWNTIME_EVENTS_90D: [1.0, 1.0],
            FIELD_BILLING_ISSUES_90D: [0.0, 0.0],
            FIELD_USAGE_TREND_PCT: [0.0, 0.0],
            FIELD_CONTRACT_MONTHS_REMAINING: [1.0, 12.0],
            FIELD_HAS_BUNDLE: [True, True],
        },
        index=["a", "b"],
    )
    features = build_feature_frame(raw)
    assert features.loc["a", "near_contract_end"] == 1.0
    assert features.loc["b", "near_contract_end"] == 0.0
