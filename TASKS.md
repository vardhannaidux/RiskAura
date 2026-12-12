# Task queue

Self-contained tasks an agent (Jules, Claude Code cloud) can do without running the full Docker stack.
**Rules for every task**
1. Read `README.md`, `PROGRESS.md` and the files named in the task first.
2. Work on a new branch named `task/<number>-<short-name>`. Never commit to `main`.
3. Add or update Pytest tests; `pytest -q` must pass. Do not need Kafka/Postgres to run tests (mock them).
4. Never commit `.env`, tokens or data files. Update `PROGRESS.md` with one line describing what you did.
5. Keep to Python 3.12-compatible code, type hints, `ruff` clean.

Status: `[ ]` open · `[~]` in progress (put branch name) · `[x]` merged

---

## Phase 2 — Ingestion (needs nothing running)

- [x] **T01 — Shared settings and logging** (`services/common/`)
  Create `services/common/settings.py` (pydantic-settings reading `.env.example` keys), `services/common/logging.py` (JSON logs) and `services/common/pii.py` with `mask_vpa("user123@oksbi") -> "us*****@oksbi"` and `mask_phone`. Tests for masking edge cases.

- [x] **T02 — Transaction Pydantic model** (`services/common/models.py`)
  Pydantic v2 models `Transaction`, `Decision`, `AnalystLabel`, `Alert` that mirror `schemas/avro/*.avsc` exactly (same field names, enums). Test: every Avro field exists in the model and vice versa (parse the .avsc JSON in the test).

- [x] **T03 — Gateway service** (`services/gateway/main.py`)
  FastAPI app: `POST /v1/transactions` (validate, idempotency via Redis `SET NX EX 86400` on `txn_id`, produce to `txn.raw` keyed by `payer_id`), `POST /v1/score` (synchronous path: calls scoring service over HTTP, timeout 120 ms), `GET /healthz`, `/metrics` (prometheus-client). Kafka producer and Redis behind small interfaces so tests use fakes. Malformed payloads → 422 and a copy to `txn.dlq`.

- [x] **T04 — JWT auth + RBAC** (`services/common/auth.py`)
  Login endpoint helper, `require_role("admin"|"analyst"|"viewer")` FastAPI dependency, bcrypt password hashing. Tests for each role.

## Phase 3 — Features

- [x] **T05 — Online feature functions** (`services/feature/features.py`)
  Pure functions over a `FeatureStore` interface (Redis in prod, dict in tests): velocity count+amount per payer for 1m/10m/1h/24h (Redis sorted sets keyed `vel:{payer}`), EWMA profile (amount, hour), device features (new device, accounts per device, device change before large amount), location (haversine distance from last txn, travel speed km/h), payee features (first-time payee, payee account age, payee fan-in 24h). Must only use data **at or before** the event time (test for leakage).

- [x] **T06 — Offline feature builder** (`ml/features_offline.py`)
  Build the same features in pandas from simulator Parquet for training, point-in-time correct. Test: for a small simulated day, online (T05 with a dict store, replayed in order) and offline features are equal (training-serving skew check, feature 20).

## Phase 4 — Detection

- [x] **T07 — Rules engine** (`services/scoring/rules.py`)
  Evaluate the JSON `expression` format used in `db/init/001_schema.sql` seed rules (`gt`, `gte`, `lt`, `eq`, `all`, `any`, `blocklisted`). Returns fired rule ids, actions and a rules score. Tests per operator.

- [x] **T08 — Training script, supervised layer** (`ml/train_gbm.py`)
  Time split (weeks 1–6 train, 7 valid, 8 test) on simulator output; LightGBM with class weights vs XGBoost vs CatBoost; isotonic calibration; log to MLflow if `MLFLOW_TRACKING_URI` set else local `mlruns/`. Report PR-AUC and recall at 0.5/1/2 % review rate. Small-data test that runs in < 60 s.

- [x] **T09 — Anomaly layer** (`ml/train_anomaly.py`)
  Isolation Forest + PyTorch autoencoder (reconstruction error) trained on legitimate traffic only. Unseen-fraud experiment: hold out `synthetic_identity` and `dormant_account_revival` from GBM training, report recall of each layer on them.

- [x] **T10 — Cost-based threshold + combiner** (`services/scoring/combiner.py`, `ml/thresholds.py`)
  Weighted combination of layer scores → approve/review/decline. Threshold search minimising cost: missed fraud = amount, false decline = ₹50, review = ₹20. Tests with synthetic scores.

- [x] **T11 — SHAP reason codes** (`ml/explain.py`)
  TreeSHAP top-3 contributions → plain-English reason codes via a mapping table (e.g. `payer_cnt_1m` high → "9 payments in 1 minute").

- [x] **T12 — Graph features + Louvain** (`ml/graph.py`)
  networkx graph payer–payee–device from a time window: PageRank, in/out degree, flow-through ratio (out/in amount), shortest path to known mule, Louvain communities; evaluate mule precision@100 against `accounts.parquet` (`is_mule`).

- [x] **T13 — GraphSAGE mule classifier** (`ml/gnn.py`)
  PyTorch Geometric GraphSAGE on the account graph (node features from T12). Time-respecting train/test. Report precision@100.

## Phase 5+ (later)

- [x] **T14 — Case service** (`services/case/`): queue API, label endpoint → `labels` topic, audit log writes, active-learning priority = closeness of score to threshold.
- [x] **T15 — Realtime service** (`services/realtime/`): WebSocket fan-out of `txn.decision` and `alerts`.
- [x] **T16 — Attack-control API** (simulator feature 4): FastAPI endpoint `POST /v1/attacks/{scenario}` that calls `Simulator.inject` and produces to `txn.raw`.
- [x] **T17 — Airflow DAG** (`airflow/dags/retrain.py`): build features → train → evaluate vs champion → register if better.
- [x] **T18 — Dashboard scaffold** (`dashboard/`): Vite + React + TS + Tailwind + shadcn/ui, five routed pages with placeholder data, Mapbox token from `VITE_MAPBOX_TOKEN`.
- [x] **T19 — Kubernetes manifests** (`infra/k8s/`) for kind, HPA on scoring.
- [x] **T20 — Terraform** (`infra/terraform/`): one EC2 running Compose, S3 bucket, RDS free tier, billing alarm. **Do not apply.**
- [x] **T21 — Threat model** (`docs/threat-model.md`).
- [x] **T22 — GitHub Actions CI**: ruff, pytest, docker build.

## Phase 6 — Wiring, MLOps, monitoring (parallel: cloud agent takes from T23 upward, local agent from T34 downward; claim with `[~] <who> (started <UTC time>)` before starting)

- [x] **T23 — Scoring service** (`services/scoring/main.py`): FastAPI `POST /v1/score` + Kafka consumer `txn.features` → `txn.decision`. Loads rules (T07), GBM/anomaly models from a model dir (joblib), combiner (T10), SHAP reasons (T11). Missing model → that layer skipped, never crash. p99 latency test with fakes.
- [x] **T24 — Feature service loop** (`services/feature/main.py`): consume `txn.raw`, compute T05 features, update Redis, produce `txn.features` (txn + features). Graceful shutdown, DLQ on bad records. Tests with fake consumer/producer and fakeredis.
- [x] **T25 — Postgres case repository** (`services/case/repo_pg.py`): SQLAlchemy async implementation of `CaseRepository` against `db/init/001_schema.sql` tables, plus a `txn.decision` consumer that opens cases for REVIEW. Tests on aiosqlite.
- [x] **T26 — MLflow registry adapter** (`ml/registry_mlflow.py`): implements `ModelRegistry` from `ml/retrain.py` with champion/challenger aliases. Tests against a local file-store MLflow in a tmp dir.
- [x] **T27 — Drift monitoring** (`ml/drift.py`, feature 41): PSI per feature + score-distribution drift vs a reference window, Prometheus gauges, threshold → alert record. Tests with the simulator drift injector.
- [x] **T28 — Shadow deployment** (scoring, feature 38): challenger model scores every txn, logged + Prometheus metric, never affects the decision. Agreement-rate report function. Tests.
- [x] **T29 — Monitoring config** (`monitoring/`): Prometheus scrape config for the 5 services, Alertmanager rules (latency p99, error rate, drift, consumer lag), Grafana dashboard JSON (provisioned). Static validation tests (YAML/JSON parse, every alert has a runbook line).
- [x] **T30 — DB-backed users** (`services/common/users.py` + Alembic migration): users table, bcrypt hashes, admin seed from env, login uses DB. Tests on aiosqlite.
- [x] **T31 — Dashboard live wiring** (`dashboard/`): API client with JWT, live transaction feed over the realtime WebSocket, case queue page against the case service. Vitest tests with mocked fetch/WebSocket; `npm run build` passes.
- [x] **T32 — Dashboard map + attack launcher** (`dashboard/`): Mapbox fraud map (token from `VITE_MAPBOX_TOKEN`, fallback when missing), attack launcher page calling `POST /v1/attacks/{scenario}`. Vitest tests.
- [x] **T33 — Evaluation report** (`docs/evaluation.md`, `ml/evaluate.py`): full simulator run (50k users), train all layers, real PR-AUC / recall@review-rate / cost numbers per layer and combined, unseen-fraud table, mule precision@100. Fill README "Measured results".
- [x] **T34 — Integration smoke test** (`tests/integration/`, `scripts/smoke.ps1`): Compose `core` profile up, send 100 txns through gateway, assert decisions arrive on `txn.decision`. Marked `integration`, skipped in CI unless `RISKAURA_INTEGRATION=1`.

## Phase 7 — Remaining spec features (parallel: cloud agent takes from T35 upward, local agent from T56 downward; claim with `[~] <who> (started <UTC time>)` before starting; branch `night/tasks-3`)

Spec feature numbers in brackets. Every task: unit tests that run without Docker, `ruff` clean, one PROGRESS line.

- [x] **T35 — Concept-drift injector** [5] (`simulator/drift.py`, CLI flag): over N days, slowly shift fraud behaviour (amount mix, hour, channel, payee age) at a set rate. Test: PSI of the shifted features rises with the drift rate.
- [x] **T36 — Drift reports + drift-triggered retraining** [40, 43] (`ml/drift_report.py`): PSI and KS per feature plus prediction drift, written as JSON and HTML (Evidently if it installs on 3.12, otherwise plain pandas/scipy). `POST /internal/alertmanager` on `FeatureDriftPSI` triggers the Airflow `retrain` DAG through its REST API (URL/credentials from settings, no-op when unset). Tests mock HTTP.
- [x] **T37 — Validation gate + one-command rollback** [37, 39] (`ml/registry_mlflow.py`, `ml/cli.py rollback`): promotion needs the challenger to beat the champion on PR-AUC **and** expected cost on the same frozen test week; `rollback` sets the previous version back to Production and writes an audit record. Tests with a fake registry.
- [x] **T38 — Training–serving skew check** [20] (`ml/skew.py`): for a sample of txn_ids, compare online features (Redis store) with offline features (`ml/features_offline.py`) and report per-feature mismatch rate; fail above a tolerance. Tests with fakeredis/dict store.
- [x] **T39 — Graph features in the supervised model + better GBM choice** [18]: add PageRank, in/out degree, flow-through ratio and hop distance to known mules (point-in-time: graph built only from earlier days) to the offline features; combiner uses the GBM with the best validation PR-AUC (today it is LightGBM at 0.36 vs XGBoost 0.99). Re-run `ml/evaluate.py` small config in tests.
- [x] **T40 — Harder simulated fraud** (`simulator/`): a `camouflage` setting (0–1) that makes fraudsters mimic the victim's usual amount/hour/channel and spreads mule hops over longer gaps, so supervised PR-AUC is no longer ~0.99. Test: PR-AUC of a quick model falls as camouflage rises.
- [x] **T41 — Data-quality checks** (`ml/quality.py`, Great Expectations if it installs cleanly, otherwise plain pandas): no nulls in key fields, amounts > 0, fraud rate in range, event times monotonic per payer, no feature uses future data. Run in `ml/evaluate.py` and the Airflow DAG before training.
- [x] **T42 — Public benchmarks** (`ml/benchmarks.py`): loaders that map PaySim and IEEE-CIS CSVs (paths from env; never committed) onto our feature/label shape, plus an eval entry point. Tests use tiny fixture CSVs written in the test.
- [x] **T43 — Exactly-once decisions to PostgreSQL** [11]: scoring writes decisions to a `decisions` table (Alembic migration, partition by day optional) in the same transaction as the processed-offset record; on restart it resumes without duplicates. Tests with SQLite or a fake session.
- [x] **T44 — Append-only audit log everywhere** [48] (`services/common/audit.py`): one `audit_log` table (Alembic) written for every decision batch, rule change and model promotion/rollback; DB trigger or app check that refuses UPDATE/DELETE. Tests.
- [x] **T45 — OpenTelemetry tracing** [44]: traces gateway → Kafka (context in headers) → feature → scoring → DB with `opentelemetry-sdk`; Jaeger service in Compose `monitoring` profile; disabled unless `OTEL_EXPORTER_OTLP_ENDPOINT` set. Tests with the in-memory span exporter.
- [x] **T46 — SLOs and error budgets** [45] (`monitoring/prometheus/slo.yml`, `docs/slo.md`): recording rules for latency (p99 < 150 ms) and availability SLOs, multi-window burn-rate alerts, a Grafana error-budget panel. Test that the rules parse and reference existing metrics.
- [x] **T47 — DVC pipeline** [35] (`dvc.yaml`, `params.yaml`): stages simulate → features → train → evaluate with params and outputs under `data/`/`reports/`; README section. Test that `dvc.yaml` stages reference real CLIs/files (no DVC run needed in CI).
- [x] **T48 — PyFlink windowed velocity job (optional)** [10] (`streaming/flink_velocity.py`): event-time windows with watermarks computing the 1m/10m/1h/24h payer velocity features; pure-Python window logic unit-tested; job itself not run in CI.
- [x] **T49 — Investigation API** [31] (`services/case/`): `GET /v1/accounts/{id}` returns timeline, linked devices, linked accounts subgraph (≤2 hops) and the latest SHAP reason codes; PII masked for non-admin roles. Tests.
- [x] **T50 — Model-health API** [53]: `GET /v1/models/health` (scoring or a small endpoint) serving PR curve, confusion matrix, calibration curve, PSI per feature and champion vs challenger from `reports/eval/results.json` and drift reports. Tests.
- [x] **T51 — Animations + landing page**: Framer Motion for alert entrances, AutoAnimate for alert list and case queue, GSAP ScrollTrigger landing page explaining the architecture; all under 300 ms and respecting `prefers-reduced-motion`. Vitest.
- [x] **T52 — Model health page** [53] (`dashboard/src/pages/Models.tsx`): PR curve, confusion matrix, calibration curve (Recharts), PSI heatmap (ECharts), champion vs challenger, from the T50 API with fallback to bundled sample JSON. Vitest.
- [x] **T53 — Investigation page + mule-ring graph** [31, 54] (`dashboard/src/pages/Investigation.tsx`, `Graph.tsx`): account timeline, linked devices, SHAP waterfall bars, Cytoscape.js ring graph (communities coloured). Vitest.
- [~] local (started 13:09) **T54 — Playwright end to end** (`dashboard/e2e/`): log in, open Attack lab, launch a scenario, assert alerts appear (runs against the Compose stack; skipped in CI unless `RISKAURA_E2E=1`).
- [~] local (started 13:09) **T55 — Locust load test** (`load/locustfile.py`, `scripts/load.ps1`): 100/500/1000 TPS against `/v1/score` and `/v1/transactions`; record p50/p99 and throughput in `docs/evaluation.md` and README.
- [x] **T56 — Chaos tests** [60] (`tests/chaos/`, `scripts/chaos.ps1`): stop Kafka, scoring models, Redis in turn and show safe degradation (rules-only + degraded flag, Postgres fallback, resume from committed offsets without duplicates, DLQ keeps pipeline running); attack API added to Compose. Results table in README.

## Phase 8 — Remaining failure scenarios (cloud takes these; local finishes T54-T55)

- [x] **T57 — Redis-down feature fallback** [spec failure table]: when Redis is unreachable the feature service computes features from PostgreSQL (recent transactions per payer/payee/device, same definitions as `services/feature/features.py`), marks the record `features_source: "postgres"`, and a `FeatureStoreFallback` Prometheus alert fires. Parity test: Redis path and Postgres path give the same features on the same history (SQLite or fake session in tests).
- [~] cloud (started 15:41) **T58 — 5x traffic spike / autoscaling** [spec failure table]: Kubernetes HPA for scoring and feature on CPU plus Kafka consumer lag (KEDA ScaledObject manifest, optional), `docs/scaling.md` with the plan and how to demo it on kind, and a Locust `spike` shape in `load/` (steady then 5x for 2 min). Tests check manifests parse and reference real deployments.
