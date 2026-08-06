# Model card: ISP churn risk score

## Summary

Binary classifier estimating the probability that a residential/business
broadband customer churns, trained to support a proactive retention workflow
in Dynamics 365: contacts scoring above the high-risk threshold get a
retention Task logged automatically (`src/churn_retention/integration/sync.py`).

| | |
|---|---|
| Task | Binary classification, calibrated probability output |
| Estimator | `HistGradientBoostingClassifier` wrapped in `CalibratedClassifierCV` (isotonic, 5-fold) |
| Training data | 5,000-row **synthetic** ISP customer dataset, seed 42 (`src/churn_retention/data/synthetic.py`) |
| Features | 15 (see `src/churn_retention/features/engineering.py::FEATURE_COLUMNS`) |
| Evaluation | 25% held-out split, stratified on the label |

## Why calibration, not just ranking

The sync job doesn't rank-order contacts and take the top N — it compares the
raw score to a fixed threshold (`CHURN_HIGH_RISK_THRESHOLD`, default `0.5`) to
decide whether to open a Task. Gradient-boosted trees are not
probability-calibrated by construction, so an uncalibrated model's "0.5" and
a calibrated model's "0.5" can mean different things. Isotonic calibration
was chosen over Platt scaling because the dataset is large enough (5,000 rows,
3,750 in the training fold) that isotonic's non-parametric flexibility doesn't
overfit, and there was no reason to assume a sigmoid-shaped miscalibration.

## Metrics (held-out split, `n=1,250`)

Reproduced by `uv run python scripts/train.py`; also written to
`models/churn_model.metadata.json` alongside the model artifact.

| Metric | Value |
|---|---|
| ROC-AUC | 0.722 |
| PR-AUC (average precision) | 0.549 |
| Brier score | 0.189 |
| Base churn rate (held-out) | 32.2% |

### At the operating threshold that actually drives an action

The threshold that matters is the one the sync job compares the score
against, not an abstract 0.5. At `high_risk_threshold = 0.5`:

| Metric | Value | What it means operationally |
|---|---|---|
| Precision | 0.667 | ~2 in 3 contacts flagged HIGH actually go on to churn |
| Recall | 0.284 | ~28% of customers who will churn get flagged before they do |
| Flagged rate | 13.7% | ~1 in 7 scored contacts gets a retention Task opened |

**This threshold is a deliberate choice, not a leftover default.** Sweeping
it (`docs/model_card.md` numbers below, all on the same held-out split)
shows the precision/recall trade-off is real and roughly monotonic:

| Threshold | Precision | Recall | Flagged rate |
|---|---|---|---|
| 0.35 | 0.51 | 0.58 | 36.6% |
| 0.40 | 0.54 | 0.48 | 28.6% |
| 0.45 | 0.58 | 0.40 | 22.2% |
| **0.50** | **0.67** | **0.28** | **13.7%** |
| 0.55 | 0.69 | 0.19 | 8.8% |
| 0.60 | 0.74 | 0.12 | 5.3% |
| 0.65 | 0.76 | 0.07 | 3.1% |

0.65 (this project's first default) turned out to flag too small a slice of
the base to be a useful retention program at this churn rate; 0.5 was chosen
as a better match for a plausible retention-team outreach capacity (roughly
1 in 7 scored contacts). **In a real deployment this is a business decision,
not an ML one** — it should be set by whoever owns retention-team capacity,
and `CHURN_HIGH_RISK_THRESHOLD` is an environment variable specifically so it
can be tuned without a redeploy.

## Data-generating process (synthetic data honesty)

There's no real Dataverse tenant behind this project, so training data is
synthetic with a **documented, inspectable** generating process (see
`generate_customers()` in `src/churn_retention/data/synthetic.py`): a logistic
churn probability driven by support ticket volume, resolution time, network
downtime, billing issues, usage trend, contract position, bundle status and
tenure, plus independent noise on every feature. Coefficients are
illustrative, chosen to produce plausible relative feature importance, not
fit to any real dataset. **The metrics above describe how well the model
recovers a known synthetic signal, not real-world predictive power.** Going
live (`docs/going_live.md`) requires retraining on real, labelled historical
churn data before these numbers mean anything operationally.

## Features

15 numeric/boolean features engineered from 9 raw Dataverse fields (see
`build_feature_frame` for the full derivation): tenure (raw + log), monthly
spend, support ticket count and rate, average resolution time, downtime count
and rate, billing issue count and rate, usage trend, contract months
remaining, a near-contract-end flag, bundle status, and a ticket-to-downtime
ratio. Four source fields (`support_tickets_90d`, `downtime_events_90d`,
`billing_issues_90d`, `avg_resolution_hours`) are treated as nullable —
Dataverse integrations can legitimately be lagging or down for a batch of
contacts — and are median-imputed with an accompanying `*_was_missing` flag
returned for monitoring, rather than silently zero-filled.

## Limitations

- **Synthetic training data.** See above; this is a methodology
  demonstration, not a validated production model.
- **No demographic or protected-characteristic features** were included by
  design, even synthetically — a real deployment would need a fairness
  review (e.g. disparate impact across postcode-derived deprivation deciles)
  before launch, given postcode/address data would plausibly be available in
  a real Dataverse `contact` record.
- **No temporal validation.** The held-out split is a random row split, not
  a time-based split. A real deployment should validate on a strictly later
  time window to catch temporal drift the random split can't detect.
- **Static threshold.** `high_risk_threshold` is a fixed config value, not
  auto-tuned to retention-team capacity or churn seasonality. A production
  version might set it dynamically (e.g. "flag the top 15% by score this
  week") instead.

## Monitoring / retraining (what a real deployment would need)

Not implemented here, but scoped for going live:

- Track score distribution and flagged-rate drift per sync cycle (a jump in
  `flagged_rate_at_threshold`-equivalent in production is the cheapest
  leading indicator that either customer behaviour or an upstream data feed
  has shifted).
- Track realised outcomes (did flagged contacts actually churn within N
  months?) to compute *live* precision/recall, not just the held-out numbers
  above, and to detect calibration drift.
- Retrain on a rolling window; version each model (`model_version` is already
  written back to `cre1_churnmodelversion` on every contact, and stamped
  into `models/churn_model.metadata.json`) so any regression can be traced to
  a specific model version.
