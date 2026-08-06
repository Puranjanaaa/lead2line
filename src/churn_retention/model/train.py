"""Train the churn-risk model and persist it with metadata for reproducible inference.

Run via `scripts/train.py`, or `python -m churn_retention.model.train`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import structlog
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import train_test_split

from churn_retention import __version__ as package_version
from churn_retention.config import Settings, get_settings
from churn_retention.data.synthetic import TARGET_COLUMN, generate_customers
from churn_retention.features.engineering import FEATURE_COLUMNS, build_feature_frame
from churn_retention.model.evaluate import compute_metrics

log = structlog.get_logger(__name__)


def train_and_save(
    settings: Settings | None = None,
    n_samples: int = 5000,
    seed: int = 42,
    output_path: Path | None = None,
) -> dict:
    """Train on synthetic data, evaluate on a held-out split, and persist the model.

    Returns the evaluation metrics dict (also written alongside the model as
    metadata) so callers -- including tests and CI -- can assert on quality.
    """
    settings = settings or get_settings()
    output_path = output_path or settings.model_path

    raw = generate_customers(n=n_samples, seed=seed)
    y = raw[TARGET_COLUMN].to_numpy()
    features = build_feature_frame(raw.drop(columns=[TARGET_COLUMN]))
    X = features[FEATURE_COLUMNS]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=seed, stratify=y
    )

    base_estimator = HistGradientBoostingClassifier(
        max_depth=4,
        learning_rate=0.08,
        max_iter=200,
        l2_regularization=1.0,
        random_state=seed,
    )
    # Gradient-boosted trees are not natively probability-calibrated; since the
    # sync job acts on the raw score against a fixed threshold (not a rank),
    # calibration matters more here than squeezing extra AUC.
    model = CalibratedClassifierCV(base_estimator, method="isotonic", cv=5)
    model.fit(X_train, y_train)

    y_prob = model.predict_proba(X_test)[:, 1]
    metrics = compute_metrics(y_test, y_prob, high_risk_threshold=settings.high_risk_threshold)
    log.info("model_evaluated", **metrics)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output_path)

    metadata = {
        "model_version": package_version,
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "n_samples": n_samples,
        "seed": seed,
        "feature_columns": FEATURE_COLUMNS,
        "estimator": "HistGradientBoostingClassifier + isotonic calibration",
        "metrics": metrics,
    }
    metadata_path = output_path.with_suffix(".metadata.json")
    metadata_path.write_text(json.dumps(metadata, indent=2))
    log.info("model_saved", path=str(output_path), metadata_path=str(metadata_path))

    return metrics


if __name__ == "__main__":
    train_and_save()
