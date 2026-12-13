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

From `python -m ml.evaluate` (50,000 simulated users, 8 weeks, 4.2M transactions, 0.23% fraud; test = week 8).
Full tables and caveats: [docs/evaluation.md](docs/evaluation.md). Latency and throughput: see "Load test" below.

| Policy (test week) | Cost (₹) | Fraud caught | Review rate | False declines |
|---|---|---|---|---|
| Approve everything | 3.68 crore | 0% | 0% | 0% |
| Rules only | 1.21 crore | 27.8% | 1.5% | 0% |
| Combined engine | 4.95 lakh | 96.5% | 1.0% | 0% |

- Unseen fraud: with `synthetic_identity` held out of GBM training, the GBM still flags 88.9% at a 1% review rate.
- Mule accounts: graph heuristic precision@100 = 52% against a 1.4% base rate.
- These are simulator numbers: the simulated fraud is easier to separate than real fraud (see caveats).

## Reproducible pipeline (DVC)

`dvc.yaml` runs four stages, each a plain CLI command, with hyperparameters in `params.yaml`:

| Stage | Command | Output |
|---|---|---|
| simulate | `python -m simulator.cli generate` | `data/simulated/` |
| features | `python -m ml.pipeline features` (data-quality gate, point-in-time graph features) | `data/processed/features.parquet` |
| train | `python -m ml.pipeline train` (LightGBM by default) | `data/models/`, `reports/train/metrics.json` |
| evaluate | `python -m ml.pipeline evaluate` (test PR-AUC and expected cost) | `reports/eval/metrics.json` |

```bash
pip install -e '.[ml]' dvc      # DVC is not in the extras; install it for `dvc repro`
dvc init                        # once per clone
dvc repro                       # runs only the stages whose inputs changed
dvc exp run -S train.trees=400  # try a parameter change as an experiment
```

Without DVC, run the same commands by hand in the order above. `tests/test_dvc_pipeline.py` checks that
every stage references real modules and flags, and runs the stage functions end to end on a tiny simulation.

## Failure testing (chaos)

`scripts/chaos.ps1` brings up Compose (core + services, models from `python -m ml.export_models`), runs the
smoke test, then breaks one dependency at a time (`tests/chaos/`, skipped unless `RISKAURA_CHAOS=1`).
Measured on a 16 GB laptop, 2026-12-12; all 4 pass.

| Failure | What happened |
|---|---|
| Malformed event on `txn.raw` | Sent to `txn.dlq`; the next 20 valid transactions were scored exactly once |
| Scoring service stopped | `POST /v1/score` answered REVIEW with `degraded: true` and `SCORING_UNAVAILABLE`; 30 transactions queued in Kafka were scored exactly once after restart |
| Redis stopped | Gateway answered 503 + `Retry-After` (nothing accepted, safe to retry); 20 transactions streamed in meanwhile were held by the feature service and scored exactly once when Redis returned |
| Kafka broker restarted | 60 transactions (30 before, 30 during/after) scored exactly once; consumers resumed from committed offsets |

Bugs these tests found and fixed: the scoring consumer thread died on a `NOT_COORDINATOR` commit error
during the broker restart while `/healthz` still said ok (commits now retry; `/healthz` returns 503 if the
consumer stops); the scoring container shipped with no models, so every decision was rules-less;
SHAP reason codes failed on the calibrated model wrapper; the simulator could emit self-payments.
Not yet covered from the spec: computing features from PostgreSQL while Redis is down (today the
pipeline waits for Redis instead), and the 5x traffic spike / autoscaling scenario.

## Load test (Locust)

`scripts/load.ps1` runs Locust in a container on the Compose network (`loadgen` service; from Windows the
Docker port forwarding dominated every number). Half the requests are `POST /v1/score` (synchronous decision),
half `POST /v1/transactions` (202, scored through Kafka). One 16 GB, 12-core laptop running the whole stack
(6 gateway and 6 scoring workers), 60 s per step, 2026-12-12:

| Target req/s | Endpoint | Achieved req/s | p50 ms | p95 ms | p99 ms | Failed |
|---|---|---|---|---|---|---|
| 100 | POST /v1/score | 40.7 | 56 | 150 | 200 | 12.1% (degraded) |
| 100 | POST /v1/transactions | 41.0 | 8 | 32 | 69 | 0% |
| 250 | POST /v1/score | 100.9 | 170 | 300 | 400 | 99% (degraded) |
| 250 | POST /v1/transactions | 99.2 | 28 | 120 | 230 | 0% |
| 500 | POST /v1/score | 100.1 | 270 | 580 | 780 | 100% (degraded) |
| 500 | POST /v1/transactions | 102.6 | 94 | 330 | 480 | 0% |

What this says, plainly:
- The stack tops out near **200 requests/s** on one laptop, far below the 1,000 TPS target. Ingestion stays
  fast (p99 69 ms at ~40 req/s, 230 ms at ~100 req/s) and never loses a request.
- The synchronous score path meets the p99 < 150 ms goal only at low load. Above ~40 sync req/s the gateway's
  120 ms budget runs out and it answers REVIEW with `degraded: true` (fail safe, never a silent approve).
  "Failed" above counts those degraded answers.
- Scoring alone answers in 7 ms p50 / 18 ms p99 (measured inside the network, sequential). The limit is CPU:
  every ingested transaction is scored again from Kafka in the same scoring processes, and Kafka, Postgres,
  Redis and Locust share the same 12 cores. Scaling scoring out (Kubernetes HPA, `docs/scaling.md`) is the
  next step; one laptop cannot show 1,000 TPS.
- Optimisations that got here: SHAP explainer cached (110 -> 13 ms), XGBoost booster called directly
  (11 -> 5 ms), Isolation Forest scored by walking trees directly (43 -> 11 ms; identical scores, tested).

## Public demo (free: laptop backend + Vercel dashboard)

Dashboard: **https://riskaura.vercel.app**. The backend runs on this laptop and is reached through a free
Cloudflare quick tunnel, so the site works only while the laptop is on with Docker Desktop running.

```powershell
.\.venv\Scripts\python.exe scripts\go_public.py       # start stack + tunnel, publish, then watch the tunnel
.\.venv\Scripts\python.exe scripts\go_public.py --stop  # close the tunnel
```

- One proxy port (`127.0.0.1:7860`, `deploy/public/nginx.conf`) serves `/api/<service>/` and `/ws`; metrics
  stay private. CORS allows only the Vercel site.
- Demo logins are generated once into `.deploy/public.env` (git-ignored): `viewer` uses
  `RISKAURA_VIEWER_PASSWORD` (safe to share), `analyst`/`admin` use `RISKAURA_DEV_PASSWORD`.
- The dashboard reads its backend from `/config.json`, so when the tunnel restarts (new address) the watcher
  republishes only that file.
- Needs `D:\tools\cloudflared.exe` and a one-time `npx vercel login`. `deploy/hf/` holds an all-in-one
  image for a Hugging Face Docker Space, which needs a paid plan.
