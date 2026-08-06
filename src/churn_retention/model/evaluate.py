"""Evaluation metrics, including ones tied to the actual downstream action.

ROC-AUC and PR-AUC describe the model in the abstract. Precision/recall *at
the configured high-risk threshold* describe what actually happens in
production: that threshold is what decides whether a Task gets created for
the retention team, so it's the number that determines wasted retention-team
effort (false positives) versus missed at-risk customers (false negatives).
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)


def compute_metrics(y_true: np.ndarray, y_prob: np.ndarray, high_risk_threshold: float) -> dict:
    y_pred_at_threshold = (y_prob >= high_risk_threshold).astype(int)
    flagged_rate = float(y_pred_at_threshold.mean())

    return {
        "roc_auc": float(roc_auc_score(y_true, y_prob)),
        "pr_auc": float(average_precision_score(y_true, y_prob)),
        "brier_score": float(brier_score_loss(y_true, y_prob)),
        "precision_at_high_risk_threshold": float(
            precision_score(y_true, y_pred_at_threshold, zero_division=0)
        ),
        "recall_at_high_risk_threshold": float(
            recall_score(y_true, y_pred_at_threshold, zero_division=0)
        ),
        "high_risk_threshold": high_risk_threshold,
        "flagged_rate_at_threshold": flagged_rate,
        "base_rate": float(np.mean(y_true)),
    }
