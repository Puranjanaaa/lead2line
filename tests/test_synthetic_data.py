from __future__ import annotations

from churn_retention.data.schema import RAW_FEATURE_FIELDS
from churn_retention.data.synthetic import TARGET_COLUMN, generate_customers


def test_generate_customers_shape_and_columns() -> None:
    df = generate_customers(n=200, seed=1)
    assert len(df) == 200
    assert set(RAW_FEATURE_FIELDS) <= set(df.columns)
    assert TARGET_COLUMN in df.columns
    assert df[TARGET_COLUMN].isin([0, 1]).all()


def test_generate_customers_is_deterministic_given_seed() -> None:
    a = generate_customers(n=100, seed=99)
    b = generate_customers(n=100, seed=99)
    assert a.equals(b)


def test_generate_customers_seed_changes_output() -> None:
    a = generate_customers(n=100, seed=1)
    b = generate_customers(n=100, seed=2)
    assert not a[TARGET_COLUMN].equals(b[TARGET_COLUMN])


def test_churn_rate_is_plausible_not_degenerate() -> None:
    """A sanity check on the data-generating process itself: if this dataset's
    base rate collapses to ~0 or ~1, the model would learn nothing useful, and
    every downstream metric would be meaningless."""
    df = generate_customers(n=5000, seed=42)
    churn_rate = df[TARGET_COLUMN].mean()
    assert 0.05 < churn_rate < 0.5
