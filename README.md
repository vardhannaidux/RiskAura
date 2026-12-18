# Risk Aura

**Real-time UPI fraud and mule-ring detection platform.**

### 🔗 Live demo: **[riskaura.vercel.app](https://riskaura.vercel.app)**

Risk Aura decides **approve / review / decline** for each UPI transaction in milliseconds, explains every
decision with reason codes, and links accounts into the **mule rings** that move stolen money. It runs on its own
agent-based UPI simulator with 12 labelled fraud scenarios and is benchmarked on PaySim and IEEE-CIS.

[![Risk Aura landing page: sign-in over a 3D globe of India](docs/images/landing-hero.jpg)](https://riskaura.vercel.app)

> **About the live demo:** the dashboard is hosted on Vercel and its landing page (which explains the whole
> system) is always online. The backend (Kafka, Postgres, Redis and five services) runs on the author's laptop
> behind a free Cloudflare tunnel, so **sign-in and live data work only while that laptop is online**. To run
> everything yourself, see [Quick start](#quick-start-local).

## How it works

1. **Ingest.** A payment reaches the **gateway** (JWT auth, rate limits, idempotency) and is published to
   **Kafka**. Under pressure it answers `503 Retry-After` rather than dropping anything.
2. **Enrich.** The **feature service** adds rolling payer velocity (1 minute to 24 hours), device and account
   history from **Redis**.
3. **Score.** The **scoring service** runs four layers and combines them into one calibrated risk score:

   | Layer | Weight | What it catches |
   |---|---|---|
   | Rules (editable) | 0.15 | new-payee amount caps, PIN testing, SIM swap, impossible travel, blocklists |
   | Gradient boosting | 0.55 | learned fraud patterns, with SHAP reasons |
   | Isolation forest | 0.10 | behaviour unlike anything the payer has done before |
   | Graph | 0.20 | payees inside or near mule rings |

   Below **0.30** the payment is approved, from **0.30 to 0.80** it goes to review, at **0.80** and above it is
   declined; a blocklist hit declines outright. If a layer is down the others are re-weighted and the decision
   is marked as degraded, so scoring never stops.
4. **Connect.** The **case service** turns money flows and shared devices into a graph. Label propagation finds
   communities, PageRank finds their hubs, and rings are ranked by money moved.
5. **Act.** REVIEW decisions become a priority-ranked **case queue**; the **realtime service** pushes every
   decision and alert to the dashboard over a websocket in under a second. Analyst labels feed retraining.

| Ingest | Score | Connect |
|---|---|---|
| ![Payments from across India](docs/images/journey-ingest.jpg) | ![Scored in milliseconds](docs/images/journey-score.jpg) | ![Linked into mule rings](docs/images/journey-rings.jpg) |

**One payment, step by step** (the real weights and thresholds) and the **12 fraud patterns** it catches:

![Worked decision example](docs/images/decision.jpg)
![Twelve UPI fraud patterns](docs/images/fraud-patterns.jpg)

**Docker images:** every service is published on Docker Hub under
[`jayanavardhannaidu`](https://hub.docker.com/u/jayanavardhannaidu) (`riskaura-gateway`, `-feature`,
`-scoring`, `-case`, `-realtime`, `-attack`, `-migrate`, `-loadgen`). They contain code only: no keys,
passwords or data.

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
- Needs `.local\tools\cloudflared.exe` (git-ignored; download it from Cloudflare) and a one-time `npx vercel login`. `deploy/hf/` holds an all-in-one
  image for a Hugging Face Docker Space, which needs a paid plan.

## Frontend (dashboard/)

React 18 + TypeScript + Vite, Tailwind with design tokens (dark-first, light theme available), Radix UI
primitives, TanStack Query for server data, Zustand for client state, ECharts + Recharts, Cytoscape (dagre
layout), Mapbox GL + Turf. Every page is a lazy route; Mapbox, ECharts and Cytoscape load only with the pages
that use them.

```powershell
cd dashboard
npm ci
npm run dev          # http://localhost:5173 (needs the Compose stack for data)
npm test             # Vitest + Testing Library + axe
npm run lint         # ESLint (TypeScript, React hooks, jsx-a11y)
npm run build        # type-check + production build
powershell -File ..\scripts\e2e.ps1   # Playwright against the running stack
```

**Environment** (repo-root `.env`, only `VITE_*` reach the browser; never put secrets here):

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8000` | gateway (login, system health) |
| `VITE_CASE_API_URL` | `http://localhost:8003` | cases, transactions, investigation, geo, rings |
| `VITE_MODEL_API_URL` | `http://localhost:8002` | model health and registry |
| `VITE_ATTACK_API_URL` | `http://localhost:8006` | attack simulator |
| `VITE_WS_URL` | `ws://localhost:8005/ws` | live feed (`/ws` works behind a proxy) |
| `VITE_MAPBOX_TOKEN` | empty | public `pk.` token; without it maps show the same data as tables |
| `VITE_GRAFANA_URL` | empty | adds a Grafana link on System health |

A hosted build reads `/config.json` (`{"backend": "https://..."}`) at startup instead, so a new backend address
needs no rebuild.

**Modules:** Control room, Transactions (server-side paging/sorting/filters, virtualised rows, detail drawer),
System health, Cases (priority queue, assign, confirm-before-label, evidence, admin audit trail),
Investigate (timeline, SHAP reasons, layer scores, devices, network, map), Graph intelligence (detected rings or
any account, four layouts, filters, node inspector with money in/out), Models & MLOps (PR, calibration,
confusion, PSI drift, registry), Attack simulator (12 scenarios, live detection timeline, results comparison).

**Real-time:** Kafka → realtime service → `/ws` → `services/realtime.ts` (backoff with jitter, heartbeat
watchdog: the server sends a heartbeat after 20 s idle and 45 s of silence forces a reconnect, validation,
250 ms batching) → Zustand live store (bounded, de-duplicated) → components.

**Security:** JWT bearer tokens (the backend does not issue cookies), session expiry handled client-side,
protected routes and role-gated controls (viewer / analyst / admin) that mirror, never replace, the API's own
checks; PII masked by the API for non-admins; post-login redirects limited to same-app paths.

**Dependencies left out on purpose:** `motion` (framer-motion is the same library, already installed),
graphology (Cytoscape provides the graph algorithms used), D3 (ECharts + Recharts cover the charts), Lottie (no
vector animation assets). Lenis smooth scrolling and three.js 3D scenes are used only on the landing and About
pages, never on pages with scrollable tables or maps. See
`docs/frontend-plan.md`.
