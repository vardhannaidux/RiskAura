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
- [~] night/tasks-1 (run started 05:15 UTC) **T20 — Terraform** (`infra/terraform/`): one EC2 running Compose, S3 bucket, RDS free tier, billing alarm. **Do not apply.**
- [~] night/tasks-1 (run started 05:16 UTC) **T21 — Threat model** (`docs/threat-model.md`).
- [ ] **T22 — GitHub Actions CI**: ruff, pytest, docker build.
