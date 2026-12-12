# Runbook

One section per Prometheus alert (`monitoring/prometheus/alerts.yml`). Grafana: *Risk Aura → Risk Aura overview*.
Severity `page` = act now; `ticket` = handle during working hours.

## ScoringLatencyP99High

Decision p99 above 150 ms for 5 minutes.

1. Grafana "Decision latency" and "Feature computation p99": is the time in features (Redis) or in scoring (models)?
2. Redis slow → check `redis-cli --latency`, memory, evictions. Scoring slow → check CPU of the scoring pods; on kind the HPA should add replicas (`kubectl get hpa scoring`).
3. If a new model was just promoted, roll back to the previous champion (MLflow registry alias) and restart scoring.

## ScoringDegraded

Scoring is deciding with rules only (models missing or timing out).

1. `docker compose logs scoring` / `kubectl logs deploy/scoring`: look for model load errors or timeouts.
2. Check `MODEL_DIR` holds the champion artefacts; reload by restarting scoring.
3. Fraud loss risk is higher while degraded: tell the fraud-ops lead.

## ReviewRateDoubled

Share of REVIEW decisions doubled versus the same hour yesterday.

1. Is there an attack? Check the Control room map and alerts, and "Feature drift (PSI)".
2. A new model or rule change? Check the audit log (`GET /v1/audit`) and MLflow.
3. If analysts cannot keep up, raise the review threshold temporarily and record why.

## ServiceDown

Prometheus cannot scrape a service for 2 minutes.

1. `docker compose ps` / `kubectl get pods`; restart the service.
2. Gateway down = no payments scored: page immediately. Realtime/case down = dashboard only.

## HighErrorRate

More than 2% of a service's requests return 5xx.

1. Logs of that `component` (JSON logs, search `"level": "ERROR"`).
2. Usual causes: Kafka or Redis unreachable, Postgres connection limit, bad deploy. Roll back a bad deploy first, debug second.

## DeadLetterSpike

More than 5 events per minute are sent to `txn.dlq`.

1. Read a few messages from `txn.dlq`; the `reason` label says which check failed.
2. Malformed payloads from one client → contact that client; schema mismatch after a deploy → roll back.

## RateLimiting

The gateway is answering 429.

1. Real traffic growth → raise `RATE_LIMIT_PER_SECOND` / add gateway replicas.
2. One client flooding (retry loop, abuse) → block it at the edge.

## ConsumerLagHigh

A consumer is more than 10 000 messages behind.

1. Is the consumer running and not crash-looping? Restart it.
2. Scale consumers up to the number of partitions of the topic.
3. Lag on `txn.raw` delays asynchronous decisions only; the synchronous `/v1/score` path is unaffected.

## FeatureDriftPSI

A monitored feature's PSI is above 0.2 versus the reference window.

1. Grafana "Feature drift (PSI)": which feature? Is it a real behaviour change (festival, new merchant) or a data bug (null spike, unit change)?
2. Data bug → fix the producer. Real change → trigger the `retrain_gbm` Airflow DAG; the challenger runs in shadow before promotion.

## DecisionLatencyBudgetBurnFast
Decision latency is burning the 30-day budget at 14x (more than 2% of the budget in an hour). Check the p99 panel first, then the degraded-decision rate (`ScoringDegraded`) and the Kafka consumer lag. See [docs/slo.md](slo.md).

## DecisionLatencyBudgetBurnSlow
Latency is burning the budget at 6x over six hours. Usually a slow dependency (Redis, PostgreSQL, the model layers). Compare traces in Jaeger (`db.decisions.commit`, `scoring.score`) if tracing is on.

## DecisionLatencyBudgetBurnTrend
Slow leak: 3x over a day. Ticket, not a page. Review the latency trend and plan capacity or a model-size change before the budget runs out.

## AvailabilityBudgetBurnFast
A component returns 5xx at 14x the allowed rate for an hour. Treat as an incident: `HighErrorRate` and `ServiceDown` usually fire with it. Check the component's logs and the dead-letter topic.

## AvailabilityBudgetBurnSlow
A component returns 5xx at 6x the allowed rate for six hours. Find the route that fails (`riskaura_http_requests_total` by route and status) and fix it in this sprint.

## AvailabilityBudgetBurnTrend
Slow availability leak over a day (3x). Ticket. Look for a deploy or a dependency that started failing a few percent of requests.

## FeatureStoreFallback

**Meaning:** Redis is unreachable from the feature service. Features are computed from the Postgres
`feature_history` table instead (records carry `features_source: "postgres"`). Scores stay correct, but
the Redis velocity and profile state stops advancing and is not back-filled after recovery.

**Check:** Redis pod and endpoint (`kubectl -n riskaura get pods,endpoints -l app=redis`); the feature
logs for `redis unavailable`; `riskaura_feature_history_errors_total` (history writes failing, so the
fallback has gaps).

**Fix:** restore Redis. When it is back, the alert clears on its own. Do not delete `feature_history`.

