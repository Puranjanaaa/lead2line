"""Synthetic ISP customer-health dataset.

A real ISP's signals would come from provisioning, billing and case systems
already flowing into Dataverse. There's no such tenant here, so this module
generates a dataset with a known, documented data-generating process: a
logistic churn probability driven by support load, network reliability,
billing friction, usage trend and contract position, with independent
Gaussian/Bernoulli noise on every feature. This makes the "true" signal
inspectable, which is what lets `docs/model_card.md` report honest metrics
instead of metrics on a dataset engineered to make the model look good.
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

TARGET_COLUMN = "churned"


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def generate_customers(n: int = 5000, seed: int = 42) -> pd.DataFrame:
    """Generate `n` synthetic ISP customers with a churn label.

    Returns a DataFrame keyed by the raw Dataverse field names in
    `churn_retention.data.schema` so downstream feature engineering and the
    mock Dataverse server can consume it without translation.
    """
    rng = np.random.default_rng(seed)

    tenure_months = rng.gamma(shape=2.0, scale=14.0, size=n).clip(0, 120)
    monthly_spend = rng.normal(45, 15, size=n).clip(15, 150)
    support_tickets = rng.poisson(lam=0.6 + 0.9 * (monthly_spend < 30), size=n).clip(0, 15)
    downtime_events = rng.poisson(lam=0.8, size=n).clip(0, 20)
    avg_resolution_hours = rng.gamma(shape=2.0, scale=6.0, size=n).clip(0.5, 96)
    billing_issues = rng.poisson(lam=0.25, size=n).clip(0, 8)
    usage_trend_pct = rng.normal(0, 18, size=n).clip(-90, 120)
    contract_months_remaining = rng.uniform(0, 24, size=n)
    has_bundle = rng.binomial(1, p=0.4, size=n)

    # Standardised drivers feeding a logistic churn probability. Coefficients
    # are illustrative, not fit to real data -- documented as such in the
    # model card so the "true" relationship is never overstated.
    z = (
        -1.6
        + 0.55 * (support_tickets / (support_tickets.std() + 1e-6))
        + 0.35 * (avg_resolution_hours / (avg_resolution_hours.std() + 1e-6))
        + 0.45 * (downtime_events / (downtime_events.std() + 1e-6))
        + 0.30 * (billing_issues / (billing_issues.std() + 1e-6))
        - 0.40 * (usage_trend_pct / (usage_trend_pct.std() + 1e-6))
        - 0.25 * (contract_months_remaining / (contract_months_remaining.std() + 1e-6))
        - 0.30 * has_bundle
        - 0.20 * (tenure_months / (tenure_months.std() + 1e-6))
        + rng.normal(0, 0.5, size=n)  # irreducible noise
    )
    churn_prob = _sigmoid(z)
    churned = rng.binomial(1, churn_prob)

    df = pd.DataFrame(
        {
            FIELD_TENURE_MONTHS: tenure_months,
            FIELD_MONTHLY_SPEND_GBP: monthly_spend,
            FIELD_SUPPORT_TICKETS_90D: support_tickets.astype(float),
            FIELD_AVG_RESOLUTION_HOURS: avg_resolution_hours,
            FIELD_DOWNTIME_EVENTS_90D: downtime_events.astype(float),
            FIELD_BILLING_ISSUES_90D: billing_issues.astype(float),
            FIELD_USAGE_TREND_PCT: usage_trend_pct,
            FIELD_CONTRACT_MONTHS_REMAINING: contract_months_remaining,
            FIELD_HAS_BUNDLE: has_bundle.astype(bool),
            TARGET_COLUMN: churned,
        }
    )
    df.index = [f"demo-contact-{i:05d}" for i in range(n)]
    df.index.name = "contactid"
    return df
