# Service level objectives and error budgets

Rules: `monitoring/prometheus/slo.yml` (recording rules, burn-rate alerts). Dashboard: the two
"Error budget remaining (30d)" gauges on the Risk Aura overview in Grafana.

## Objectives

| SLO | Target (30 days) | SLI (what is counted) | Metric |
|---|---|---|---|
| Decision latency | 99% of decisions within 150 ms | share of `riskaura_decision_latency_seconds` observations <= 0.15 s | `riskaura_decision_latency_seconds` |
| Availability | 99.9% of requests not 5xx, per component | 1 - share of `riskaura_http_requests_total{status=~"5.."}` | `riskaura_http_requests_total` |

The latency SLI uses the 0.15 s histogram bucket (it is in `LATENCY_BUCKETS`), so the 150 ms
threshold is exact, not interpolated.

## Error budget

- Latency budget = 1% of decisions may be slower than 150 ms.
- Availability budget = 0.1% of requests may be 5xx.
- Remaining budget (30 days) = `1 - (average bad ratio over 30 days) / (allowed bad ratio)`.
  1.0 means untouched, 0 means spent, negative means the SLO was missed.

## Burn-rate alerts

A burn rate is how fast the budget is spent relative to the rate that would use it exactly over 30
days. Each alert needs a long window and a short window above the threshold, so it fires quickly and
resets quickly.

| Alert | Burn rate | Windows | Severity |
|---|---|---|---|
| `*BudgetBurnFast` | 14.4x (2% of the 30-day budget in 1 h) | 1 h and 5 m | page |
| `*BudgetBurnSlow` | 6x (5% in 6 h) | 6 h and 30 m | page |
| `*BudgetBurnTrend` | 3x (about 10% in a day) | 1 d and 2 h | ticket |

The same thresholds are used for latency (`DecisionLatencyBudget*`) and for each component's
availability (`AvailabilityBudget*`). Runbook sections are in `docs/runbook.md`.

## Policy

- Budget above 50%: normal release pace.
- Budget between 25% and 50%: releases need a rollback plan and a check of the burn-rate panels.
- Budget below 25%: only fixes and reliability work until the budget recovers.
- Budget exhausted (negative): freeze feature releases; the post-incident review is required.

## Checks

`tests/test_slo.py` checks that the rule file parses, that every metric it names exists in
`services/common/metrics.py`, that the burn-rate thresholds match this document, that every alert has a
runbook anchor, and that the dashboard budget panels query recording rules that exist. `promtool` is not
installed on the build image, so the PromQL itself is checked by Prometheus at startup (the `rule_files`
load fails loudly if a rule does not parse).
