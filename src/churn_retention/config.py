"""Runtime configuration, sourced from environment variables / .env.

Kept as a single Settings object so every module (API, sync job, scripts)
resolves configuration the same way rather than reading os.environ ad hoc.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHURN_", env_file=".env", extra="ignore")

    # --- Dataverse / Azure AD (client credentials flow) ---
    dataverse_base_url: str = Field(
        default="http://localhost:8001",
        description="Environment URL, e.g. https://org.crm11.dynamics.com. "
        "Points at the mock server by default so the project runs with no tenant.",
    )
    azure_tenant_id: str = Field(default="demo-tenant")
    azure_client_id: str = Field(default="demo-client")
    azure_client_secret: str = Field(default="demo-secret")
    dataverse_api_version: str = Field(default="v9.2")
    use_mock_auth: bool = Field(
        default=True,
        description="True while pointed at mock_dataverse. Set False for a real Azure AD tenant.",
    )

    # --- Scoring / model ---
    model_path: Path = Field(default=REPO_ROOT / "models" / "churn_model.joblib")
    # 0.5 flags roughly the top 15% of contacts by predicted risk against this
    # dataset's ~32% base churn rate (precision ~0.6, recall ~0.3 -- see
    # docs/model_card.md) -- picked to match a plausible retention-team outreach
    # capacity, not a default that happened to come out of training.
    high_risk_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    medium_risk_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

    # --- Sync job ---
    sync_batch_size: int = Field(default=50, gt=0)
    sync_lookback_hours: int = Field(default=24, gt=0)

    @property
    def dataverse_api_base(self) -> str:
        return f"{self.dataverse_base_url.rstrip('/')}/api/data/{self.dataverse_api_version}"


def get_settings() -> Settings:
    return Settings()
