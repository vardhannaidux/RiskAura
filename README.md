# Risk Aura

**Real-time UPI fraud and mule-ring detection platform.**

Risk Aura decides **approve / review / decline** for each UPI transaction (target: p99 < 150 ms) and flags accounts that act as money mules. It runs on transactions from its own agent-based UPI simulator with 12 labelled fraud scenarios, and is benchmarked on PaySim and IEEE-CIS.

> Status: under construction — see [PROGRESS.md](PROGRESS.md). Performance numbers below are **targets**, not measured results.

## Why it is different

| Common student project | Risk Aura |
|---|---|
| Kaggle credit-card CSV (PCA V1–V28) | Own agent-based UPI simulator, 12 labelled fraud scenarios, plus PaySim and IEEE-CIS benchmarks |
| One XGBoost model in a notebook | Four-layer hybrid engine: rules, gradient boosting, anomaly detection, graph neural network |
| Scores one transaction at a time | Graph analysis catches mule rings that look normal one transaction at a time |
| Accuracy on a random split | Time-based splits, cost-based thresholds, calibration, drift monitoring, shadow deployment |
| Static charts | Live control room: launch a fraud attack and watch it get caught |

## Architecture

```
 Simulator / Payment app
        │  POST /v1/score (sync)        Kafka txn.raw (async, replay)
        ▼                                         ▼
 ┌──────────────┐   txn.raw   ┌──────────────┐  txn.enriched  ┌──────────────┐
 │   Gateway    │────────────▶│ Feature svc  │───────────────▶│ Scoring svc  │
 │ JWT, RBAC,   │             │ Redis online │                │ rules + GBM +│
 │ idempotency  │             │ features     │                │ anomaly + GNN│
 └──────────────┘             └──────────────┘                └──────┬───────┘
                                                        txn.decision │ alerts
                          ┌──────────────┐◀──────────────────────────┤
                          │  Case svc    │  labels ─▶ Airflow/MLflow  │
                          │ review queue │  retraining loop           ▼
                          └──────────────┘                    ┌──────────────┐
                                                              │ Realtime svc │─▶ React dashboard
                                                              └──────────────┘    (WebSocket)
 Stores: PostgreSQL (records, audit) · Redis (features, idempotency) · MLflow · DVC
 Cross-cutting: Prometheus/Grafana · Evidently · OpenTelemetry/Jaeger
```

## Repository layout

| Path | What |
|---|---|
| `simulator/` | Agent-based UPI simulator, 12 fraud scenarios, replay to Kafka |
| `services/` | Five FastAPI services: gateway, feature, scoring, case, realtime (+ shared `common`) |
| `ml/` | Training, evaluation, calibration, SHAP, GNN |
| `schemas/avro/` | Kafka event schemas (Schema Registry) |
| `db/` | PostgreSQL schema / Alembic migrations |
| `airflow/dags/` | Retraining DAG |
| `dashboard/` | React + TypeScript control room |
| `monitoring/` | Prometheus, Grafana, Alertmanager config |
| `infra/` | Docker, Kubernetes (kind), Terraform (AWS) |
| `docs/` | Design notes, evaluation report, threat model |

## Quick start (local)

Requirements: Docker Desktop (16 GB RAM recommended), Python 3.12, Node 20+.

```powershell
copy .env.example .env          # then edit values
docker compose --profile core up -d
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m simulator.cli generate --users 50000 --days 56 --out data/simulated
```

Compose profiles: `core` (Kafka, Schema Registry, Postgres, Redis), `services`, `mlops` (MLflow, Airflow), `monitoring` (Prometheus, Grafana, Jaeger), `all`.

## Fraud scenarios (simulator)

UPI-PIN testing · account takeover · SIM-swap takeover · impossible travel · collect-request scam · fake QR merchant · mule-ring layering · synthetic identity · refund abuse · velocity burst · dormant-account revival · cash-out fan-out.

## Measured results

To be filled in from Locust and the evaluation report. No number goes here until it is measured.
