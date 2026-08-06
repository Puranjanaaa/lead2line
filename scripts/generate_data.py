#!/usr/bin/env python3
"""Write the synthetic ISP customer dataset to data/raw/ for inspection/EDA.

Usage: python scripts/generate_data.py
"""

from __future__ import annotations

from churn_retention.config import REPO_ROOT
from churn_retention.data.synthetic import generate_customers


def main() -> None:
    df = generate_customers(n=5000, seed=42)
    out_path = REPO_ROOT / "data" / "raw" / "synthetic_customers.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path)
    print(f"Wrote {len(df)} rows to {out_path}")
    print(df.describe(include="all").T)


if __name__ == "__main__":
    main()
