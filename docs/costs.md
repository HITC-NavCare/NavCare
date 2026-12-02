# Cost tracking (v1 vs v2)

How NAVCare estimates the cost of each request and measures actual spend, per engine.

## Estimated cost per request

Every `/v1/recommendations` log line, and its `request_log` document, has:

| Field | Meaning |
| --- | --- |
| `model_cost_usd` / `model_cost_unknown` | Gemini tokens × price (v2 and v1_fallback only) |
| `route_elements`, `routes_cost_usd` / `routes_cost_unknown` | Billed Routes elements during the request × price (both engines) |
| `estimated_cost_usd` | Model + Routes. Missing if either part is unknown |

Prices live in `app/cost_estimates.py`, each with its source and the date it was checked:

| Item | Price | SKU | Checked |
| --- | --- | --- | --- |
| Gemini 3.8 Flash, global (to 2026-12-31) | $0.75 in / $3.75 out per 1M tokens | | 2026-11-24 |
| Routes Compute Route Matrix Pro (`TRAFFIC_AWARE`) | $10.00 per 1,000 elements | `2E25-887A-DAD4` | 2026-11-30 |

Estimates use list prices and **leave out free tiers** (for example the 5,000 free Routes
elements a month): they answer "what does one more request cost". Actual spend, free tiers
included, comes from billing (below). Elements served from a drive-time cache cost 0.

Run it for a time window:

```
python -m app.quality.cost_report --since 2026-12-01T14:00 --until 2026-12-01T14:10
```

It prints criterion 6 (`docs/canary.md`) and, per engine, requests, estimated cost per
request, total, and share of `latency_ms`.

## Actual cost

From the BigQuery billing export (#16), with `deployment/billing/cost_by_engine.sql`.
Gemini calls carry the Vertex AI label `engine=v2`, so v2's model spend is separate.
Routes, Cloud Run, Firestore and logging are shared by both engines.

TODO (billing admin): export enabled on <date>, dataset `<project.dataset>`. Data before that
date comes from Billing → Reports.

## Splitting shared costs between v1 and v2

Both engines run in one Cloud Run service, so labels can't split Cloud Run cost.

- **Routes:** per request, from `route_elements` (each engine pays for its own elements).
- **Cloud Run:** by each engine's share of total `latency_ms` in the window (from
  `cost_report`), since Cloud Run bills for the time instances spend handling requests.
  TODO: confirm with the team.
- **Firestore and logging:** small and not per request; reported as shared.

## Cost by project phase

TODO (billing admin): from Billing → Reports, filtered to the project, grouped by service.

| Phase | Dates | Total | Main services |
| --- | --- | --- | --- |
| Development | | | |
| Deployment | | | |
| Testing (load tests, canary) | | | |

## Limits

- Estimates use list prices, without free tiers or credits.
- Cached Gemini input is not recorded, so input cost may be overestimated.
- Firestore, Cloud Logging and Artifact Registry are not counted per request.
- The billing export only covers usage from about when it was enabled.