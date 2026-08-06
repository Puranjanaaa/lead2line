# Going live: pointing this at a real Dynamics 365 environment

Everything below is configuration and Dataverse setup, not a code rewrite —
that's the point of building `DataverseClient` against a Web-API-shaped mock
in the first place (see `README.md#why-a-mock-dataverse-and-what-changes-for-a-real-tenant`).

## 1. Dataverse solution: add the custom columns

Create (or import via solution) these columns on the `contact` table, publisher
prefix adjusted to the target environment's actual prefix (`cre1_` here is a
placeholder — see `src/churn_retention/data/schema.py` for the full list):

| Column | Type | Written by |
|---|---|---|
| `cre1_tenuremonths` | Whole Number | existing integration (billing) |
| `cre1_monthlyspendgbp` | Currency | existing integration (billing) |
| `cre1_supporttickets90d` | Whole Number | existing integration (case mgmt) |
| `cre1_avgresolutionhours` | Decimal | existing integration (case mgmt) |
| `cre1_downtimeevents90d` | Whole Number | existing integration (network monitoring) |
| `cre1_billingissues90d` | Whole Number | existing integration (billing) |
| `cre1_usagetrendpct` | Decimal | existing integration (network monitoring) |
| `cre1_contractmonthsremaining` | Decimal | existing integration (billing) |
| `cre1_hasbundle` | Yes/No | existing integration (billing) |
| `cre1_churnriskscore` | Decimal (0-1) | **this service** |
| `cre1_churnriskband` | Choice: Low=1/Medium=2/High=3 | **this service** |
| `cre1_churnscoredon` | Date and Time | **this service** |
| `cre1_churnmodelversion` | Single Line of Text | **this service** |

The first nine are assumed to already exist (fed by other integrations this
project doesn't own); the last four are this service's write surface.

## 2. Azure AD app registration + Dataverse application user

1. Register an app in Azure AD (App registrations > New registration). No
   redirect URI needed — this is a service-to-service client-credentials flow.
2. Create a client secret; note the tenant ID, client ID and secret.
3. In the Power Platform admin center, create an **application user** for
   this app registration against the target environment.
4. Assign that application user a security role scoped to exactly what this
   service needs: read on `contact` (the raw feature columns + the four
   write-back columns), write on the four write-back columns, and create on
   `task`. Do not grant broader CRM access — this is a service account, not
   an interactive user.

## 3. Configuration

Set as environment variables (or a `.env` file, see `config.py`):

```bash
CHURN_DATAVERSE_BASE_URL=https://yourorg.crm11.dynamics.com
CHURN_AZURE_TENANT_ID=<tenant id>
CHURN_AZURE_CLIENT_ID=<app registration client id>
CHURN_AZURE_CLIENT_SECRET=<client secret>
CHURN_USE_MOCK_AUTH=false
```

`DataverseAuthClient` (`src/churn_retention/integration/auth.py`) switches
from POSTing to the mock server's `/token` stand-in to the real
`login.microsoftonline.com/{tenant}/oauth2/v2.0/token` endpoint based on
`CHURN_USE_MOCK_AUTH` alone — no other code path changes.

## 4. Retrain on real data

The shipped model is trained on synthetic data (see
`docs/model_card.md#data-generating-process-synthetic-data-honesty`) — it
should not be trusted for real scoring decisions. Before going live:

1. Export historical `contact` records with a known churn outcome (e.g.
   cancelled within the observation window) alongside the nine raw feature
   columns above, at the point in time just before the outcome was known.
2. Replace `generate_customers()` in `scripts/train.py` with a loader for
   that export, keeping the same `build_feature_frame` call so training and
   inference stay on identical feature logic.
3. Re-run `docs/model_card.md`'s threshold sweep against the real base rate
   and real precision/recall — the synthetic numbers in that document will
   not transfer.

## 5. Import the Power Automate flow

1. Power Automate > My flows > Import > Import Package, using
   `src/churn_retention/power_automate/retention_flow.json`.
2. On import, Power Automate will prompt to re-map the two connection
   references (`shared_commondataserviceforapps`, `shared_teams`) to real
   connections in the target environment/tenant.
3. Update the `environmentUrl` variable referenced in the adaptive card's
   "Open contact record" action to the real environment URL.
4. Turn the flow on. It fires from Dataverse's own change-tracking (the
   `SubscribeWebhookTrigger` trigger), independent of how or when this
   service's sync job runs.

## 6. Deploy the service and schedule the sync

Any environment that can run a container and reach both Azure AD and the
Dataverse environment works. An Azure Function on a timer trigger calling
`POST /sync/run`, or a Container App / App Service running
`churn_retention.api.main:app` behind a scheduler, are both reasonable —
this project doesn't prescribe one, since that choice depends on what's
already in the target Azure subscription.
