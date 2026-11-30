-- Actual Google Cloud cost for NAVCare over a time window, from the billing export (#16).
-- Gemini calls carry the label engine=v2 (app/agent_v2/ai_agent_recommender.py); everything
-- else is shared and split as described in docs/cost.md.
--
-- Run (Cloud Shell or any bash with bq), times in UTC:
--   bq query --use_legacy_sql=false \
--     --parameter=start:TIMESTAMP:2026-12-01T19:00:00Z \
--     --parameter=end:TIMESTAMP:2026-12-01T19:10:00Z \
--     "$(cat deployment/billing/cost_by_engine.sql)"
--
-- TODO (billing admin): replace the table name below once the export is enabled.
SELECT
  service.description AS service,
  sku.description AS sku,
  IFNULL((SELECT value FROM UNNEST(labels) WHERE key = 'engine'), 'shared') AS engine,
  SUM(cost) AS cost_usd,
  SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) AS c), 0)) AS credits_usd
FROM `project-69a1b17d-f37d-485c-912.billing_export.gcp_billing_export_v1_BILLING_ACCOUNT_ID`
WHERE project.id = 'project-69a1b17d-f37d-485c-912'
  AND usage_start_time >= @start
  AND usage_start_time < @end
GROUP BY service, sku, engine
ORDER BY cost_usd DESC;