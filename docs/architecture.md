# Architecture

## The problem this solves

A typical ISP/telco CRM: customer health signals (support tickets, network
downtime, billing issues, usage trend) already flow into Dynamics 365 from
provisioning, billing and case systems. Nothing turns those signals into a
proactive action before a customer calls to cancel. This project closes that
loop: score churn risk, write it back onto the contact so it's visible to
anyone looking at the record in Dynamics, and trigger retention outreach for
the customers who need it most — without anyone having to build a
custom Dataverse plugin or touch the CRM's core entities.

## Component diagram

```mermaid
flowchart LR
    subgraph Dataverse["Dynamics 365 / Dataverse"]
        Contact[(contact table\ncre1_* custom columns)]
        Task[(task table)]
    end

    subgraph Service["This project"]
        direction TB
        API["FastAPI\n/score  /sync/run"]
        Sync[sync.run_sync_cycle]
        Model[ChurnModel\nHistGB + isotonic calibration]
        Client[DataverseClient\nauth, retry, ETag concurrency]
    end

    PA["Power Automate flow\nretention_flow.json"]
    Teams[Teams notification]

    API --> Sync
    Sync --> Model
    Sync --> Client
    Client -- "GET contacts\nmodifiedon gt T" --> Contact
    Client -- "PATCH contact\nIf-Match ETag" --> Contact
    Client -- "POST task\n(if HIGH risk)" --> Task
    Task -- "trigger: row added/modified,\nfilter cre1_churnriskband" --> PA
    PA --> Teams
```

## Key decisions, and why

### Batch pull-sync, not a Dataverse plugin

Dataverse supports synchronous plugins that fire on entity events (e.g. "on
contact create/update, call this webhook"). That was considered and rejected
for the *scoring* path:

- A plugin firing inline on every contact update means the ML scoring call is
  now on the critical path of every save in the CRM UI — a slow or
  unavailable scoring service starts blocking colleagues' day-to-day work.
- Plugins run in Dataverse's sandboxed execution environment with tight
  timeout and dependency constraints; a Python ML stack doesn't run there
  directly, so it would need a synchronous outbound HTTP call anyway (a
  "webhook" step registered against the plugin pipeline), inheriting the
  latency problem above.
- Churn risk doesn't need second-by-second freshness. A batch job on a
  schedule (`/sync/run`, intended to be called by an Azure Function on a
  timer trigger, or the Power Automate flow's recurrence trigger) that pulls
  everything modified in the last N hours is simpler, easier to reason about
  under load, and trivially retriable if it fails partway through.

The one-line cost: score latency is "next scheduled run," not instant. That's
an acceptable trade for this use case; it would not be for, say, real-time
fraud scoring.

### Python service owns writes; Power Automate owns notification

The split in the diagram above is deliberate:

| Owned by | What | Why |
|---|---|---|
| Python service | Score computation, contact write-back, Task creation | System-of-record correctness: unit-tested, code-reviewed, runs the same way every time. Getting this wrong corrupts CRM data. |
| Power Automate flow | Notifying the account manager | Business-owned: the retention team should be able to change *who* gets notified, *how* (Teams vs. email vs. both), and *what the message says* without waiting on a code deploy or involving engineering. |

This mirrors how these platforms are usually split well in practice: code
owns data integrity, low-code owns business process that changes often and
is owned by non-engineers.

### Throttling-aware retries, not blind exponential backoff

`DataverseClient._send` retries on `429`/`503` by reading the `Retry-After`
header the Dataverse Web API actually returns under its service-protection
API limits, rather than a fixed or naively exponential backoff
(`src/churn_retention/integration/dataverse_client.py::_wait_respecting_retry_after`).
Ignoring `Retry-After` and retrying on your own schedule is a common way
client code makes throttling *worse* under load — every retrying client
converges on hammering the API again at the same moment.

### Optimistic concurrency on write-back

`update_contact_score` accepts an optional `If-Match` ETag. The sync job
currently writes back unconditionally (a churn score overwrite losing a race
with another field update is low-stakes), but the client supports it because
Dataverse's own concurrency model is ETag-based, and any future write path
that touches shared fields should use it — see
`tests/test_dataverse_client.py::test_update_contact_with_stale_etag_raises_concurrency_error`.

### Missing-data handling in features, not silently zero-filled

Four raw fields the scoring pulls in (`support_tickets_90d`,
`downtime_events_90d`, `billing_issues_90d`, `avg_resolution_hours`) come from
*other* integrations feeding Dataverse (case management, network monitoring,
billing). Those integrations can lag or fail independently of this service.
`build_feature_frame` median-imputes and flags missingness explicitly
(`*_was_missing` columns) rather than zero-filling silently — a customer with
zero logged tickets because the case-sync integration is down looks
identical to a genuinely happy customer unless that distinction is preserved
somewhere inspectable.

## What's deliberately not here

- **A real Dataverse tenant.** See `README.md#why-a-mock-dataverse` and
  `docs/going_live.md`.
- **A model registry / feature store.** At this scale (one model, retrained
  ad hoc) a versioned joblib artifact + metadata JSON sidecar
  (`models/churn_model.metadata.json`) is proportionate; a registry would be
  over-engineering for a single-model service.
- **Auto-tuned thresholds.** See `docs/model_card.md#limitations` — the
  high-risk threshold is a business capacity decision, made explicit as
  config rather than hidden inside the model.
