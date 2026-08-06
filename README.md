# D365 Churn Retention

An ML churn-risk scoring service wired into a Dynamics 365 (Dataverse) customer
lifecycle for an ISP/telco CRM: it pulls recently-changed contacts from
Dataverse, scores churn risk, writes the score back onto the contact record,
and opens a retention Task for anyone who crosses into the high-risk band — with
a Power Automate flow reacting to that change to notify the owning account
manager.

Built as a portfolio project demonstrating the combination this kind of role
actually needs: ML engineering (reproducible training, calibrated
probabilities, an evaluation metric tied to the real downstream decision) and
Dynamics 365 systems integration (Dataverse Web API, OAuth2 client
credentials, optimistic concurrency, throttling-aware retries, Power
Automate). There's no live Dynamics 365 tenant behind this — see
[*Why a mock Dataverse, and what changes for a real tenant*](#why-a-mock-dataverse-and-what-changes-for-a-real-tenant) below.

## Architecture

```mermaid
flowchart LR
    subgraph Dataverse["Dynamics 365 / Dataverse"]
        Contact[(contact table\ncre1_* custom columns)]
        Task[(task table)]
    end

    subgraph Service["This project"]
        Sync[Sync orchestrator]
        Model[Churn model\nHistGradientBoosting + isotonic calibration]
        API[FastAPI: /score, /sync/run]
    end

    PA[Power Automate flow\nretention_flow.json]
    Teams[Teams notification\nto account manager]

    Contact -- "GET contacts modified since T\n(Dataverse Web API)" --> Sync
    Sync --> Model
    Model -- churn probability + risk band --> Sync
    Sync -- "PATCH contact\n(If-Match ETag)" --> Contact
    Sync -- "POST task\n(if HIGH risk)" --> Task
    API --> Sync
    Task -- "trigger: row added/modified,\nfilter cre1_churnriskband" --> PA
    PA --> Teams
```

The split between the Python service and the Power Automate flow is
deliberate: the service owns **system-of-record operations** (the score
write-back, the Task creation) — unit-tested, source-controlled,
idempotent-by-design. Power Automate owns the **human notification step** —
owned by the business, editable by an admin without a code deploy. See
[`docs/architecture.md`](docs/architecture.md) for the full reasoning,
including why a batch pull-based sync was chosen over a Dataverse plugin.

## What's in here

| Path | What |
|---|---|
| `src/churn_retention/data/` | Domain schema (`schema.py`, the single source of truth for Dataverse field names) + synthetic ISP customer data generator |
| `src/churn_retention/features/` | Feature engineering shared by training and inference |
| `src/churn_retention/model/` | Training, calibration, evaluation, persisted-artifact loading |
| `src/churn_retention/integration/` | Dataverse Web API client: OAuth2 client-credentials auth, throttling-aware retries, ETag concurrency, and the sync orchestrator |
| `src/churn_retention/api/` | FastAPI service exposing `/score` and `/sync/run` |
| `src/churn_retention/power_automate/retention_flow.json` | Reference export of the downstream notification flow |
| `mock_dataverse/` | A minimal FastAPI app implementing the slice of the real Dataverse Web API contract this project needs (OData response shape, ETags, bearer auth, 429 throttling) |
| `tests/` | Unit tests + integration tests running the Dataverse client against the mock server over an in-process ASGI transport (no network, no real tenant) |
| `docs/` | Architecture notes, model card, and exactly what changes to point this at a real Dynamics 365 environment |

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev

# Train the model on synthetic data (writes models/churn_model.joblib + a
# metadata.json sidecar with the metrics reported in docs/model_card.md)
uv run python scripts/train.py

# Run the test suite (unit tests + integration tests against the mock
# Dataverse server, no network required)
uv run pytest

# Lint / type-check
uv run ruff check .
uv run mypy src mock_dataverse
```

Run the full demo end-to-end (mock Dataverse + scoring API + one sync cycle):

```bash
./scripts/run_demo.sh
```

This starts the mock Dataverse on `:8001` and the scoring API on `:8000`,
triggers `POST /sync/run`, and prints the resulting scores and the retention
Tasks it created in the mock store.

Or via Docker Compose:

```bash
docker compose up --build
```

### API

```bash
curl -X POST localhost:8000/score -H 'Content-Type: application/json' -d '{
  "contact_id": "demo-1",
  "features": {
    "tenure_months": 3, "monthly_spend_gbp": 35,
    "support_tickets_90d": 6, "avg_resolution_hours": 30,
    "downtime_events_90d": 5, "billing_issues_90d": 3,
    "usage_trend_pct": -45, "contract_months_remaining": 1,
    "has_bundle": false
  }
}'
```

## Why a mock Dataverse, and what changes for a real tenant

There's no live Dynamics 365 environment behind this project, so
`mock_dataverse/` implements the real Web API contract (OData query shape,
`@odata.etag` optimistic concurrency, bearer-token auth, `429` throttling with
`Retry-After`) closely enough that `DataverseClient` is genuinely
production-shaped, not a stub. Swapping in a real tenant is a configuration
change, not a rewrite — see [`docs/going_live.md`](docs/going_live.md) for the
exact steps (Azure AD app registration, Dataverse application user + security
role, custom column solution, Power Automate flow import).

## Model

HistGradientBoostingClassifier wrapped in isotonic calibration, trained on a
synthetic ISP customer dataset with a documented, inspectable
data-generating process (support load, network reliability, billing
friction, usage trend and contract position drive a logistic churn
probability — see `src/churn_retention/data/synthetic.py`). Evaluated on
ROC-AUC/PR-AUC/Brier score *and* on precision/recall at the actual operating
threshold used to trigger a retention Task, since that's the number that
determines wasted retention-team effort versus missed at-risk customers. Full
write-up in [`docs/model_card.md`](docs/model_card.md).

## License

MIT
