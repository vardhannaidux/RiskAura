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
- [~] cloud (started 05:53) **T24 — Feature service loop** (`services/feature/main.py`): consume `txn.raw`, compute T05 features, update Redis, produce `txn.features` (txn + features). Graceful shutdown, DLQ on bad records. Tests with fake consumer/producer and fakeredis.
- [~] cloud (started 05:55) **T25 — Postgres case repository** (`services/case/repo_pg.py`): SQLAlchemy async implementation of `CaseRepository` against `db/init/001_schema.sql` tables, plus a `txn.decision` consumer that opens cases for REVIEW. Tests on aiosqlite.
- [ ] **T26 — MLflow registry adapter** (`ml/registry_mlflow.py`): implements `ModelRegistry` from `ml/retrain.py` with champion/challenger aliases. Tests against a local file-store MLflow in a tmp dir.
- [ ] **T27 — Drift monitoring** (`ml/drift.py`, feature 41): PSI per feature + score-distribution drift vs a reference window, Prometheus gauges, threshold → alert record. Tests with the simulator drift injector.
- [ ] **T28 — Shadow deployment** (scoring, feature 38): challenger model scores every txn, logged + Prometheus metric, never affects the decision. Agreement-rate report function. Tests.
- [ ] **T29 — Monitoring config** (`monitoring/`): Prometheus scrape config for the 5 services, Alertmanager rules (latency p99, error rate, drift, consumer lag), Grafana dashboard JSON (provisioned). Static validation tests (YAML/JSON parse, every alert has a runbook line).
- [ ] **T30 — DB-backed users** (`services/common/users.py` + Alembic migration): users table, bcrypt hashes, admin seed from env, login uses DB. Tests on aiosqlite.
- [~] local (started 05:54) **T31 — Dashboard live wiring** (`dashboard/`): API client with JWT, live transaction feed over the realtime WebSocket, case queue page against the case service. Vitest tests with mocked fetch/WebSocket; `npm run build` passes.
- [x] **T32 — Dashboard map + attack launcher** (`dashboard/`): Mapbox fraud map (token from `VITE_MAPBOX_TOKEN`, fallback when missing), attack launcher page calling `POST /v1/attacks/{scenario}`. Vitest tests.
- [~] local (started 05:46) **T33 — Evaluation report** (`docs/evaluation.md`, `ml/evaluate.py`): full simulator run (50k users), train all layers, real PR-AUC / recall@review-rate / cost numbers per layer and combined, unseen-fraud table, mule precision@100. Fill README "Measured results".
- [ ] **T34 — Integration smoke test** (`tests/integration/`, `scripts/smoke.ps1`): Compose `core` profile up, send 100 txns through gateway, assert decisions arrive on `txn.decision`. Marked `integration`, skipped in CI unless `RISKAURA_INTEGRATION=1`.
