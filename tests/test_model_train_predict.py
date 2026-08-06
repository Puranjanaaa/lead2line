from __future__ import annotations

from pathlib import Path

import numpy as np

from churn_retention.config import Settings
from churn_retention.data.schema import ContactRecord, RiskBand
from churn_retention.model.evaluate import compute_metrics
from churn_retention.model.predict import ChurnModel
from churn_retention.model.train import train_and_save


def test_compute_metrics_perfect_separation_gives_auc_one() -> None:
    y_true = np.array([0, 0, 0, 1, 1, 1])
    y_prob = np.array([0.05, 0.1, 0.2, 0.8, 0.9, 0.95])
    metrics = compute_metrics(y_true, y_prob, high_risk_threshold=0.65)
    assert metrics["roc_auc"] == 1.0
    assert metrics["precision_at_high_risk_threshold"] == 1.0
    assert metrics["recall_at_high_risk_threshold"] == 1.0


def test_training_produces_a_meaningfully_better_than_random_model(
    trained_model_path: Path,
) -> None:
    """The model card reports the real number; this just guards against a silent
    regression (e.g. a feature/label leak fixed, or a bug reintroduced) dropping
    the model to noise."""
    import json

    metadata = json.loads(trained_model_path.with_suffix(".metadata.json").read_text())
    assert metadata["metrics"]["roc_auc"] > 0.65
    assert metadata["feature_columns"]


def _contact(contact_id: str, **overrides: object) -> ContactRecord:
    defaults = dict(
        contactid=contact_id,
        cre1_tenuremonths=24.0,
        cre1_monthlyspendgbp=45.0,
        cre1_supporttickets90d=0.0,
        cre1_avgresolutionhours=2.0,
        cre1_downtimeevents90d=0.0,
        cre1_billingissues90d=0.0,
        cre1_usagetrendpct=5.0,
        cre1_contractmonthsremaining=18.0,
        cre1_hasbundle=True,
    )
    defaults.update(overrides)
    return ContactRecord.model_validate(defaults)


def test_low_risk_profile_scores_lower_than_high_risk_profile(churn_model: ChurnModel) -> None:
    healthy = _contact("healthy-1")
    at_risk = _contact(
        "at-risk-1",
        cre1_supporttickets90d=8.0,
        cre1_downtimeevents90d=6.0,
        cre1_billingissues90d=4.0,
        cre1_usagetrendpct=-60.0,
        cre1_contractmonthsremaining=1.0,
        cre1_hasbundle=False,
        cre1_tenuremonths=2.0,
    )

    results = {
        r.contact_id: r
        for r in churn_model.score_contacts(
            [healthy, at_risk], medium_threshold=0.35, high_threshold=0.65
        )
    }

    assert results["healthy-1"].churn_probability < results["at-risk-1"].churn_probability
    assert results["at-risk-1"].risk_band == RiskBand.HIGH


def test_score_contacts_empty_list_returns_empty(churn_model: ChurnModel) -> None:
    assert churn_model.score_contacts([], medium_threshold=0.35, high_threshold=0.65) == []


def test_train_and_save_writes_model_and_metadata(tmp_path: Path) -> None:
    model_path = tmp_path / "model.joblib"
    settings = Settings(model_path=model_path)
    metrics = train_and_save(settings=settings, n_samples=400, seed=1, output_path=model_path)

    assert model_path.exists()
    assert model_path.with_suffix(".metadata.json").exists()
    assert "roc_auc" in metrics
