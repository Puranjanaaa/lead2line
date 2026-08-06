"""Load the persisted model and score contacts, wrapped so callers never touch raw joblib/numpy."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from churn_retention.data.schema import ContactRecord, RiskBand
from churn_retention.features.engineering import FEATURE_COLUMNS, build_feature_frame


@dataclass(frozen=True)
class ScoredContact:
    contact_id: str
    churn_probability: float
    risk_band: RiskBand
    model_version: str


class ModelNotTrainedError(RuntimeError):
    """Raised when the model artifact is missing -- run scripts/train.py first."""


class ChurnModel:
    def __init__(self, model_path: Path):
        if not model_path.exists():
            raise ModelNotTrainedError(
                f"No model artifact at {model_path}. Run `python scripts/train.py` first."
            )
        self._model = joblib.load(model_path)
        metadata_path = model_path.with_suffix(".metadata.json")
        self._metadata = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
        self.model_version: str = self._metadata.get("model_version", "unknown")

    def score_contacts(
        self,
        contacts: list[ContactRecord],
        medium_threshold: float,
        high_threshold: float,
    ) -> list[ScoredContact]:
        if not contacts:
            return []

        raw = pd.DataFrame(
            [c.model_dump(by_alias=True, exclude={"full_name", "modified_on"}) for c in contacts]
        ).set_index("contactid")
        features = build_feature_frame(raw)[FEATURE_COLUMNS]

        probabilities = self._model.predict_proba(features)[:, 1]

        return [
            ScoredContact(
                contact_id=contact_id,
                churn_probability=float(prob),
                risk_band=RiskBand.from_score(prob, medium_threshold, high_threshold),
                model_version=self.model_version,
            )
            for contact_id, prob in zip(features.index, probabilities, strict=True)
        ]


@lru_cache(maxsize=1)
def get_model(model_path: Path) -> ChurnModel:
    """Process-wide cached model load -- avoids re-reading the joblib file per request."""
    return ChurnModel(model_path)
