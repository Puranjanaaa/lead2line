#!/usr/bin/env python3
"""Train the churn model on synthetic data and print the evaluation metrics.

Usage: python scripts/train.py
"""

from __future__ import annotations

import json
import sys

from churn_retention.model.train import train_and_save


def main() -> int:
    metrics = train_and_save(n_samples=5000, seed=42)
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
