PHASE 9 APIS DONE (cloud)

Cloud agent finished T35-T50 on night/tasks-3 (T51-T56 are left to the local agent). Phase 6 done.

# Progress

Single source of truth for where the build is. Any agent (Claude Code, Jules) must read this first and update it before finishing.



## 2026-12-12 — T54, T55 (local)
- T54: `dashboard/e2e` Playwright test (own package; `RISKAURA_E2E=1 npx playwright test`): sign in, launch Velocity burst, live decisions appear on Transactions — passes in 28 s against Compose.
- T55: Locust in the Compose network (`scripts/load.ps1`, `loadgen` service); ~200 req/s on one laptop, results and limits in README "Load test". Scoring made ~9x faster (cached SHAP explainer, direct booster calls, tree-walk Isolation Forest). 6 gateway/scoring workers.
- CORS added to every service (the dashboard's browser calls were blocked before). Vitest no longer picks up the Playwright folder.

## 2026-12-12 — T35 concept-drift injector (cloud)
- `simulator/drift.py` `apply_fraud_drift`: fraud rows drift with probability = strength across amount mix, hour (+8 h max, same day), APP->INTENT channel and payee = aged mule (>=120 days). Wired into `Simulator.day`/`inject`; `SimConfig.drift_rate` + CLI `--drift-rate`. Tests: `tests/test_sim_drift.py` (PSI of amount/hour rises with strength).

## 2026-12-12 — T36 drift reports + drift-triggered retraining (cloud)
- `ml/drift_report.py`: PSI + KS per feature and score drift -> `drift.json` + `drift.html`. Evidently 0.4 fails to import with the pinned pandas on 3.12, so the pandas/scipy fallback is used (scipy added to the ml extra). CLI `python -m ml.drift_report`.
- `services/common/retrain_trigger.py`: firing `FeatureDriftPSI` on `/internal/alertmanager` POSTs a dagRun to Airflow REST (`AIRFLOW_API_URL/USER/PASSWORD`, DAG `retrain_gbm`); no-op when URL unset; errors logged, webhook unaffected. Tests mock HTTP.

## 2026-12-12 — T37 validation gate + one-command rollback (cloud)
- `ml/retrain.promote_if_better` now also requires expected cost (frozen policy review 0.35 / decline 0.80, `ml.thresholds.total_cost`) to be strictly lower on the same test week. `ml/registry_mlflow.py`: each champion stores `previous_champion` tag; `rollback()` restores it and appends JSONL audit. `python -m ml.cli rollback` (exit 1 if nothing to roll back to). Tests: `tests/test_validation_gate.py`, rollback tests in `tests/test_registry_mlflow.py`.

## 2026-12-12 — T38 training-serving skew check (cloud)
- `ml/skew.py`: replays txns through `OnlineFeatureStore` (event-time order) and compares sampled txn_ids with `build_features` per feature; fails if any feature mismatch rate > 0.1%. CLI `python -m ml.skew --redis-url .../15` refuses a non-empty DB. Tests with fakeredis, including an injected serving bug that must fail.

## 2026-12-12 — T39 graph features + better GBM choice (cloud)
- `ml/graph_features.py`: point-in-time graph features (PageRank, in/out degree, flow-through, hops to known mules) per payer and payee; graph and known mules built only from earlier days. `build_features(graph=True)`; used by `ml/evaluate.py`. Offline only: the Redis scorer keeps `FEATURE_NAMES`, so the served model does not use them yet.
- LightGBM root cause of 0.36 vs 0.99: `scale_pos_weight` (~370 at 0.27% fraud) broke it. Removed for LightGBM (measured 0.08 with weight vs 0.93 without, 8k-user sim); calibration handles probabilities.
- `ml/train_gbm.select_best` picks the GBM by validation PR-AUC; `evaluate.run` feeds that model to the combiner (`gbm_selected`). Cost: graph features take ~30 s for 28 days / 8k users (per-day rebuild).

## 2026-12-12 — T40 harder simulated fraud (cloud)
- `simulator/camouflage.py` + `SimConfig.camouflage` + CLI `--camouflage`: a share of fraud (by level) mimics the victim's amount, active hour, channel and device, pays aged mule accounts, and spreads each incident's hops by up to 4 h. Measured XGBoost test PR-AUC on a 4k-user/28-day sim: 0.97 at 0, 0.91 at 0.5, 0.86 at 1 (test `test_pr_auc_falls_as_camouflage_rises`). Note: amount/hour/channel alone barely moved PR-AUC; device and aged-mule mimicry were needed.

## 2026-12-12 — T41 data-quality checks (cloud)
- `ml/quality.py`: pandas fallback (Great Expectations not installed on this stack): no nulls in key fields, amount > 0, fraud rate in band, per-payer event-time monotonic, and a point-in-time leakage check (early rows' features unchanged when later rows are added). Run in `ml/evaluate.run` and in `ml.retrain.build_features_step` (the Airflow DAG's feature task), which raises `QualityError` on failure. Tests in `tests/test_quality.py`.

## 2026-12-12 — T42 public benchmarks (cloud)
- `ml/benchmarks.py`: PaySim (`RISKAURA_PAYSIM_CSV`) and IEEE-CIS (`RISKAURA_IEEE_DIR`) loaders mapped onto the simulator column set (no device/geo in PaySim or IEEE: device = payer id / DeviceInfo, lat/lon 0), chronological 70/15/15 split, LightGBM, PR-AUC; `python -m ml.benchmarks paysim|ieee`. CSVs never committed (`reports/benchmarks/` ignored). Tests use tiny CSVs written in the test.

## 2026-12-12 — T43 exactly-once decisions to PostgreSQL (cloud)
- `services/scoring/ledger.py`: each batch writes `decisions` (txn_id PK, ON CONFLICT DO NOTHING) and the `processed_offsets` row in ONE transaction; replayed records below the stored offset are skipped; a failed batch is rolled back and replayed; decisions reach Kafka only after commit (outbox). Alembic `0002_exactly_once` adds `processed_offsets` (and `decisions` if missing). Opt-in in the scoring service with `SCORING_EXACTLY_ONCE=1`. Tests on SQLite (`tests/test_exactly_once.py`): crash mid-batch, full replay, decision-without-offset. Partitioning of `decisions` by day not done (optional in the task).

## 2026-12-12 — T44 append-only audit log (cloud)
- `services/common/audit.py`: one `audit_log` table (same shape as the case service's). Written by: `decision_batch` (in the same transaction as the decisions, `services/scoring/ledger.py`), `rules_loaded` (scoring worker start, rules.json sha256), `model_promoted` / `model_rollback` (`ml/registry_mlflow.py`, `ml/cli.py rollback --audit-db`). Append-only: trigger in PostgreSQL (init SQL + migration; now also TRUNCATE), SQLite triggers via Alembic `0003_audit_log`, and no update/delete methods in the app. Tests: `tests/test_audit.py`.

## 2026-12-12 — T45 OpenTelemetry tracing (cloud)
- `services/common/tracing.py`: off unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set (compose passes it through, default empty). Spans: `gateway.ingest` -> Kafka headers (W3C traceparent) -> `feature.handle`/`feature.compute` -> `scoring.score` -> `db.decisions.commit`. Jaeger was already in the `monitoring` profile. `EventProducer.produce` takes optional `headers`. Tests with the in-memory exporter (`tests/test_tracing.py`).

## 2026-12-12 — T46 SLOs and error budgets (cloud)
- `monitoring/prometheus/slo.yml` (loaded by prometheus.yml): latency SLI (share <= 150 ms, 99% target) and availability SLI (non-5xx per component, 99.9%), windows 5m..1d, 30-day budgets, six multi-window burn-rate alerts (14.4x page, 6x page, 3x ticket), runbook sections added. `docs/slo.md` has targets and policy. Grafana gets two budget gauges. `tests/test_slo.py` checks parse, metric names, thresholds, runbook anchors and the dashboard. promtool is not on the image, so PromQL is checked by structure only.

## 2026-12-12 — T47 DVC pipeline (cloud)
- `dvc.yaml` (simulate -> features -> train -> evaluate) + `params.yaml`; stage commands in `ml/pipeline.py` (features/train/evaluate) and `simulator.cli generate`. DVC itself is not installed here, so `dvc repro` was not run; the test checks the stage wiring (modules, flags, params, deps) and runs the stage functions on a tiny simulation. README section added; generated models/metrics ignored in .gitignore.

## 2026-12-12 — T48 PyFlink velocity job (cloud, optional)
- `streaming/velocity.py`: pure-Python event-time velocity windows (1m/10m/1h/24h, payer-scoped, watermark = max event time - 30 s, late events dropped and counted, state evicted past 24 h). Same definition as the Redis online store; a test checks parity with `OnlineFeatureStore` on a random in-order stream. `streaming/flink_velocity.py`: thin PyFlink wrapper (keyed process function, bounded out-of-orderness watermarks), imports pyflink lazily, marked no-cover; pyflink is not installed here, so the job itself was not run.

## 2026-12-12 — T49 investigation API (cloud)
- `GET /v1/accounts/{id}` (viewer+) in `services/case/investigation.py`: timeline (newest first, with decisions), devices with other accounts seen on them, linked-accounts subgraph within 2 hops (money edges and shared-device edges, breadth-first, frontier capped at 50 accounts per hop), latest decision's reason codes. Non-admin roles get VPAs, IPs and device ids masked (`services/common/pii.mask_identifier` added). Sources: in-memory (default) and `SqlInvestigationSource` over `transactions`/`decisions` (run in a thread). Tests in `tests/test_investigation.py`.

## 2026-12-12 — T56 chaos tests (local)
- `tests/chaos/` + `scripts/chaos.ps1`: malformed event, scoring down, Redis down, Kafka restart; 4/4 pass, nothing lost or double-scored (README "Failure testing").
- Fixed: scoring consumer died on commit errors during a broker restart (`services/common/kafka_commit.py` retries; scoring `/healthz` 503 when the consumer stops; decisions flushed before commit); gateway answers 503 + Retry-After when Redis or the Kafka queue is down.
- Scoring container now loads real models: `python -m ml.export_models --out models` (GBM picked by validation PR-AUC: XGBoost 0.68 vs LightGBM 0.02), `serving` extra pinned to training versions, `./models` mounted read-only. SHAP reason codes now use the tree model inside the calibration wrapper.
- Simulator no longer emits self-payments (contacts excluded the payer). Attack API added to Compose (:8006).

## 2026-12-12 — T34 integration smoke test (local)
- `tests/integration/test_smoke.py` (marker `integration`, skipped unless `RISKAURA_INTEGRATION=1`) + `scripts/smoke.ps1`: 4/4 pass against Compose core+services.
- Bugs it found and fixed:
  - feature service published `{**txn, features}` but scoring expected `{txn, features}`: every record went to the DLQ. Scoring now accepts both (new unit test).
  - `txn.features` topic was never created by `create-topics.sh`.
  - consumers started before topics existed and waited 5 min for metadata: services now depend on `kafka-init`, consumers refresh metadata every 10 s.
  - feature container ran uvicorn on a module with no `app`: now runs the consumer loop with `/metrics` on :8000; scoring container now sets `SCORING_CONSUMER=1`; gateway gets `SCORING_URL`.
  - service image: dependency layer shared across the five services, pip retries for flaky networks.
- Docker Desktop data moved from C: to `D:\DockerDesktopWSL` (checksum-verified; C: copy removed).

## Status by module (C = core, A = advanced)

| # | Module | State |
|---|---|---|
| 1 | Simulator (features 1–5) | 1, 2, 3 done and tested; 5 (drift injector) done; 4 has CLI `attack`, API pending (T16) |
| 2 | Ingestion & streaming (6–12) | Gateway (6) done with idempotency, DLQ, rate limit, fail-safe sync scoring; tested with fakes, not yet against real Kafka/Redis |
| 3 | Feature engineering (13–20) | 13–17 online features on Redis done + leakage test; feature-service consumer loop pending |
| 4 | Detection engine (21–28) | 21 rules engine done (validated JSON rules, blocklist) |
| 5 | Explainability & investigation (29–33) | pending |
| 6 | MLOps (34–40) | pending |
| 7 | Monitoring (41–45) | Compose entries only |
| 8 | Security & governance (46–50) | 46 JWT+RBAC, 47 PII masking, 49 rate limiting done; DB-backed users pending |
| 9 | Dashboard (51–56) | pending |
| 10 | Reliability & infra (57–60) | Compose (57) started |

## Log

- 2026-12-11 — Repo skeleton, docs, Docker Compose (profiles), Avro schemas, Postgres schema, simulator v1 with 12 scenarios. Measured: 50k users x 7 days = 552k txns, fraud rate 0.235%, ~1.6 s per simulated day. Replay to Kafka written but not yet run (Docker not started). Next: TASKS.md T01-T07.
- 2026-12-11 — T01-T05, T07: shared settings/logging/PII masking, Pydantic models matched to Avro, JWT+RBAC, gateway service, Redis online features, rules engine. 60 tests pass (Python 3.12.10 venv). Next: scoring service + feature consumer, then Docker integration once Docker data is on D:.
- 2026-12-12 (cloud) — T23: scoring service `services/scoring/{engine,main}.py`: rules+GBM+anomaly layers, missing/failing layer skipped (degraded), POST /v1/score (sync, read-only Redis features), `txn.features` consumer -> `txn.decision` with bad records to `txn.dlq`. Message format `{"txn": {...}, "features": {...}}`. Models from `MODEL_DIR` (`gbm.joblib`, `anomaly.joblib`, `rules.json`); no auth on /v1/score (internal only). 18 tests. Left out: GNN layer (needs graph state), T28 challenger.
- 2026-12-12 (cloud) — T25: `services/case/repo_pg.py` SQLAlchemy async repo on the db/init tables (cases joined to decisions; audit insert-only), `services/case/consumer.py` txn.decision consumer (persists decisions, opens REVIEW cases, idempotent). Case repo API is now async (InMemory too). 8 new tests on aiosqlite. Left out: labels table write (label flow still via Kafka `labels`).
- 2026-12-12 (cloud) — T26: `ml/registry_mlflow.py` MlflowRegistry (champion/challenger aliases, `promote_challenger`, metrics on each version's run). Uses a SQLite-backed MLflow in a tmp dir, not the file store: MLflow 3 refuses the file store by default. 6 tests.
- 2026-12-12 (cloud) — T28: shadow challenger (`challenger.joblib`) scored on every txn in `ScoringEngine._shadow`; stored as `challenger_score`, Prometheus `riskaura_shadow_*`, never enters the combiner; failures silent. `services/scoring/shadow.py` has `agreement_report` (agreement rate + confusion matrix). 7 new tests.

## Environment notes

- All work lives on D: (`D:\Risk Aura`). Do not create files on C:.
- Docker Desktop disk image must be moved to D: before running the stack.
- Use Python 3.12 for the services (PyTorch Geometric / Airflow do not support 3.14 yet).
- T06 done: ml/features_offline.py (pandas, point-in-time) + online/offline parity test on simulated data. Decision: added ruff ignore B008/PERF102 in pyproject (FastAPI Depends idiom) and autofixed import style.
- T08 done: ml/train_gbm.py (LightGBM/XGBoost/CatBoost, isotonic calibration on valid week, MLflow with local mlruns/ via MLFLOW_ALLOW_FILE_STORE), PR-AUC + recall@0.5/1/2% review; small-data test ~10 s. Decision: Louvain will use networkx built-in (python-louvain fails to build here).
- T09 done: ml/train_anomaly.py (IsolationForest + torch autoencoder on legit only, unseen_fraud_experiment per-layer recall on synthetic_identity/dormant_account_revival). Real numbers need a full simulator run; not measured here.
- T10 done: services/scoring/combiner.py (weighted, missing-layer renormalised, rule DECLINE override) + ml/thresholds.py (cost grid search).
- T11 done: ml/explain.py (TreeSHAP top-k positive contributions -> template reason codes).
- T12 done: ml/graph.py (money+device graph, PageRank, degrees, flow-through, BFS distance to known mules, networkx Louvain, precision@k). Small simulator check (3k users, 4 days, boosted mule rates, 20% mules revealed): precision@20=1.0, @100=0.36 (48 hidden mules) vs 1.5% base rate - toy scale, not a benchmark.
- T13 done: ml/gnn.py (PyG GraphSAGE, label-free node features from ml.graph, train on earlier window / precision@k on later-window graph). Toy-scale test only; torch + torch_geometric are not in pyproject extras yet (added to ml extra).
- T14 done: services/case (queue by uncertainty priority, assign/label endpoints, labels topic, append-only audit via repository interface; in-memory repo, Postgres repo + decision consumer still to do). Decision: only REVIEW decisions open cases.
- T15 done: services/realtime (Hub with bounded per-client queues, /ws with JWT query token + topic filter, Kafka source injectable; Kafka consumer path untested without a broker).
- T16 done: simulator/api.py (POST /v1/attacks/{scenario}?count=, analyst role, shifts event times to now, strips labels, produces to txn.raw; all 12 scenarios validated against Transaction).
- T17 done: airflow/dags/retrain.py (thin DAG, Airflow not installed so only AST-checked) + ml/retrain.py (features -> train -> compare champion re-scored on same test set -> register; FileRegistry, MLflow registry adapter still to do).
- T18 done: dashboard/ (Vite+React+TS+Tailwind, shadcn-style Button/Card by hand, 5 routed pages on placeholder data, Mapbox via VITE_MAPBOX_TOKEN with fallback notice). npm run build passes. No tests/WebSocket wiring yet. Token only in .env.local (gitignored).
- T19 done: infra/k8s (kind config, kustomize, redis/postgres/kafka single-node, 5 service Deployments, scoring HPA 2-8 @60% CPU + PDB). Secrets created by kubectl, not committed. Not applied to a real cluster; YAML structure tests only.
- T20 done: infra/terraform (EC2 Compose host, private S3, RDS Postgres db.t4g.micro w/ Secrets Manager password, us-east-1 billing alarm). NOT applied and not terraform-validated (binary unavailable); static text tests only. allowed_cidr required, never 0.0.0.0/0.
- T21 done: docs/threat-model.md (STRIDE per component with honest Done/Partial/Open status, ML evasion/poisoning, top residual risks) + coverage test.
- T22 done: .github/workflows/ci.yml (ruff + pytest on 3.12, docker build matrix for 5 services without pushing, dashboard build; read-only permissions, no secrets). Not run on GitHub yet. Follow-ups: scoring/feature service mains, Postgres case repo, MLflow registry adapter, real benchmark numbers.
- T32 done (local): dashboard attack launcher page + ControlRoom widget (src/lib/api.ts JWT client shared with T31, src/lib/attacks.ts, sign-in form, offline fallback to known scenarios, count clamp 1-20), MapView creates the map once and refreshes markers with popups + legend, list fallback without token. Vitest + Testing Library (10 tests), npm test added to CI. New env VITE_ATTACK_API_URL (default :8006; attack API is not in Compose yet).
- T31 done (local): dashboard live wiring - useLiveFeed hook (realtime /ws with JWT, topic frames, de-dup + cap, exponential reconnect), live Transactions table, Control-room KPIs (txns/min, declined, in review, p99 latency) + alerts list, Case queue against case service (filter, take, fraud / not fraud), shared SignIn + api client. 22 vitest tests. Ports fixed in .env.example (realtime 8005, case 8003). Map still uses sample points: decisions carry no coordinates.
- T30 done (local): services/common/users.py SqlUserStore (sync SQLAlchemy over users table; psycopg in prod, SQLite in tests), add/set_role/set_password/list_users/seed_admin (idempotent, never resets), default_user_store() used by gateway, case and attack API (fixes case + attack API starting with an empty user store, so login was impossible). Alembic: alembic.ini + db/migrations, revision 0001_users (no-op if init SQL already made the table). New env USERS_BACKEND/ADMIN_USERNAME/ADMIN_PASSWORD; psycopg[binary] added to services extra. Decision: sync engine because login() and UserStore are sync; aiosqlite not needed.
- 2026-12-12 T24 (cloud): feature loop in services/feature/main.py — FeatureProcessor (pure handle) + run() loop; output txn.features = scoring view + features, keyed payer_id; bad records → txn.dlq; Redis errors retried without commit; manual commit after flush. Tests: tests/test_feature_service.py. ML tests (4) fail here only on missing sklearn/community modules in sandbox.
- 2026-12-12 T27 (cloud): ml/drift.py — psi() (reference-quantile bins, NaN-safe), DriftMonitor.evaluate → per-feature + score PSI, Prometheus gauges (riskaura_feature_psi, new riskaura_score_psi), DRIFT alert record (services.common.models.Alert shape) published to alerts topic on breach (>0.2). Tests use simulator stable windows (no alert) vs injected fraud burst (alert).
- T29 done (local): monitoring/ - per-service scrape targets with a component label, 9 alerts (latency, degraded, review rate, service down, 5xx ratio, DLQ, rate limiting, consumer lag, PSI drift) each with a docs/runbook.md section, Grafana overview dashboard (12 panels) provisioned from file, Alertmanager -> realtime /internal/alertmanager webhook (new endpoint; maps to alert.avsc, optional ALERT_WEBHOOK_TOKEN bearer). Fixed: alert used decision="review" but scoring emits REVIEW; realtime also counted decisions (double counting), now only scoring does. Static tests check every alert/panel metric exists in services/common/metrics.py. Not run against a live Prometheus.
- T33 done (local): ml/evaluate.py end-to-end evaluation (simulate -> features -> rules, 3 GBMs, IsolationForest, autoencoder, combined engine with cost thresholds, per-scenario recall, unseen-fraud, mule precision@100 incl. GraphSAGE). Full run 50k users x 56 days = 4.2M txns in 30 min on the laptop; results in docs/evaluation.md + reports/eval/results.json, summary in README. Honest caveats: XGBoost/CatBoost PR-AUC ~0.99 means simulated fraud is too easy; LightGBM weak (class weight ~430:1) and the combiner uses it, so combined < XGBoost alone. Follow-up: pick GBM by validation PR-AUC; make simulator fraud harder. Also sped up ml/features_offline.py (hours -> ~1 min at 4.2M rows, parity test unchanged).

## 2026-12-12 — T50 model-health API (cloud)
- `ml/model_health.py`: PR curve (thinned to 200 pts), confusion at the review threshold, GBM calibration bins, champion vs challenger (champion = `gbm_selected`, challenger = best other GBM by validation PR-AUC; null when no validation record), PSI per feature from the drift report; NaN made strict JSON. `ml/evaluate.py` now writes `curves` and `champion_challenger` into results.json (existing results.json has neither, so those sections are null until the next evaluate run).
- `GET /v1/models/health` mounted on the scoring service (`services/scoring/model_health_api.py`, viewer role; paths `EVAL_RESULTS_PATH` / `DRIFT_REPORT_PATH`). Missing files give null sections. Tests: `tests/test_model_health.py` (14 pass).
- Env note: torch not installed in this cloud run, so `tests/test_gnn.py`, `tests/test_evaluate.py` and the autoencoder tests in `tests/test_train_anomaly.py` could not run here; evaluate changes are verified by import only.

## 2026-12-12 — T51 animations + landing page (cloud)
- Framer Motion entrance on alert list items (AlertList), AutoAnimate reflow on alert list and case queue, GSAP ScrollTrigger reveals on the new Overview page (route /overview, nav link). All durations 200 ms; prefers-reduced-motion disables tweens/transforms (tests stub matchMedia). Vitest: src/test/motion.test.tsx (6 tests). npm test + npm run build pass.
- T52 done (cloud): Models page = PR curve (Recharts), confusion matrix, calibration (Recharts), PSI heatmap (ECharts), champion vs challenger, all from GET /v1/models/health (lib/modelHealth.ts, VITE_MODEL_API_URL, default :8002) with fallback to src/lib/model-health.sample.json. Sample curves/confusion/PSI/champion labels are illustrative (only PR-AUC numbers copied from results.json) and the page says so. Vitest: src/test/models.test.tsx (6 tests).
- T53 done (cloud): Investigation page (/investigate?account=, timeline, devices, latest decision reasons, linked accounts, sign-in) and Mule rings page (/graph, Cytoscape ring graph with communities from a deterministic modularity pass in lib/graph.ts; sample ring when the case service is down). Deviation: the decisions table stores layer scores, not per-feature SHAP, so the "SHAP waterfall" is a layer-score bar breakdown; GET /v1/accounts/{id} now also returns risk_score and layer_scores in reason_codes (services/case/investigation.py, test updated). Vitest: src/test/investigation.test.tsx (cytoscape mocked). pytest tests/test_investigation.py 12 pass.
- T57 done (cloud): feature service falls back to Postgres feature_history when Redis is unreachable (features_source=postgres, FeatureStoreFallback alert, migration 0004); shared pure feature core gives Redis/Postgres parity (tests/test_feature_fallback.py).
- T58 done (cloud): HPA on CPU for scoring and feature (min 2, max 12, fast scale-up), optional KEDA ScaledObjects on Kafka lag (infra/k8s/optional/keda.yaml), load/spike.py 5x spike shape (pure arithmetic in load/shapes.py), docs/scaling.md with the kind demo; tests/test_scaling.py.
- 2026-12-13 T59 done (cloud): `GET /v1/transactions` + `/{txn_id}` on the case service (services/case/transactions_api.py, pure; tests/test_transactions_api.py, 11 pass). Params: page, page_size<=200, sort=event_time|amount|risk_score, order=asc|desc (default desc, null risk_score last), decision, min_score/max_score, payer_id, payee_id, q (case-insensitive substring on txn/payer/payee ids), since/until ms. Rows: join of txn.raw + txn.decision; undecided rows have null decision fields. Detail adds layer_scores, rules_fired; 404 if unknown. VPAs masked for non-admin. Env: full pytest needs torch/catboost (not installed here): test_gnn, test_evaluate, test_train_anomaly, test_train_gbm are not runnable in this cloud sandbox.
- 2026-12-13 T60 done (cloud): services/case/geo_graph.py (pure). `GET /v1/geo/transactions?since=&decision=&limit<=5000` (GeoJSON, newest first, undecided = null decision/risk), `GET /v1/geo/impossible-travel?limit<=500` (payer pairs > 900 km/h, 1 s floor on the time gap, sorted fastest first; from/to = txn_id, city, lat, lon, event_time; km, kmh), `GET /v1/graph/rings?min_size>=2&limit<=100` (flagged = REVIEW/DECLINE money edges + shared devices with <= 25 accounts; deterministic label propagation; rings: id, size, members, edges{source,target,kind,amount,count}, total_inr, flagged_share, central[{account_id,degree,pagerank}] top 5). Pure Python, no networkx. Tests: tests/test_geo_graph.py (12 pass).
- 2026-12-13 T61 done (cloud): gateway `GET /v1/system/health` (viewer) and `GET /v1/system/metrics` (viewer), probes in services/gateway/system_health.py. Service /healthz concurrently at 1 s timeout (scoring, feature, case, realtime; gateway self = ok); feature has no /healthz so it reports `unknown` (ignored in overall status). Redis PING, Postgres SELECT 1 (sync psycopg), Kafka consumer lag for groups feature-*, scoring*, case-live-* via AdminClient. Overall ok|degraded|down (down = Redis/Postgres/Kafka down or all services down). Metrics: PROMETHEUS_URL unset -> {available:false}; unreachable -> {available:false, reason}; else p99_latency_ms, requests_per_s, error_rate, decisions_per_s (null for NaN). New settings FEATURE_URL, CASE_URL, REALTIME_URL, PROMETHEUS_URL; docker-compose gateway env updated. Tests: tests/test_system_health.py (23 with gateway tests pass).
- 2026-12-13 T62 done (cloud): scoring `GET /v1/models/registry` (viewer; services/scoring/registry_api.py): MLflow versions (name, version, stage = champion|challenger|none from aliases, aliases, run_id, metrics, created_at, newest first) via new read-only `ml.registry_mlflow.list_model_versions` (creates no experiment/model); tracking server unreachable (1 s /health check) or mlflow missing -> `{available:false, reason}`; always includes `local` (models/meta.json: chosen_gbm, candidates, data, exported_at; or available:false + reason). Case `GET /v1/audit?entity_id=` filter (in-memory and Postgres repos). Realtime relays the `labels` topic (TOPICS now decision, alerts, labels). Tests: tests/test_registry_api.py (incl. real sqlite MLflow). Full suite: 401 pass; only test_train_gbm fails here (catboost not installed in this sandbox, pre-existing).
- 2026-12-13 PHASE 9 APIS DONE (cloud): T59-T62 all [x]. Endpoint summary for the local frontend: case :8003 `/v1/transactions`, `/v1/transactions/{id}`, `/v1/geo/transactions`, `/v1/geo/impossible-travel`, `/v1/graph/rings`, `/v1/audit?entity_id=`; gateway :8000 `/v1/system/health`, `/v1/system/metrics`; scoring :8002 `/v1/models/registry`; realtime :8005 `/ws` now also carries `labels`. All viewer role except audit (admin).
