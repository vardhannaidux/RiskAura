# Progress

Single source of truth for where the build is. Any agent (Claude Code, Jules) must read this first and update it before finishing.

## Status by module (C = core, A = advanced)

| # | Module | State |
|---|---|---|
| 1 | Simulator (features 1–5) | 1, 2, 3 done and tested; 5 (drift injector) done; 4 has CLI `attack`, API pending (T16) |
| 2 | Ingestion & streaming (6–12) | Avro schemas + Compose for Kafka/Schema Registry written; services pending |
| 3 | Feature engineering (13–20) | pending |
| 4 | Detection engine (21–28) | pending |
| 5 | Explainability & investigation (29–33) | pending |
| 6 | MLOps (34–40) | pending |
| 7 | Monitoring (41–45) | Compose entries only |
| 8 | Security & governance (46–50) | pending |
| 9 | Dashboard (51–56) | pending |
| 10 | Reliability & infra (57–60) | Compose (57) started |

## Log

- 2026-12-11 — Repo skeleton, docs, Docker Compose (profiles), Avro schemas, Postgres schema, simulator v1 with 12 scenarios. Measured: 50k users x 7 days = 552k txns, fraud rate 0.235%, ~1.6 s per simulated day. Replay to Kafka written but not yet run (Docker not started). Next: TASKS.md T01-T07.

## Environment notes

- All work lives on D: (`D:\Risk Aura`). Do not create files on C:.
- Docker Desktop disk image must be moved to D: before running the stack.
- Use Python 3.12 for the services (PyTorch Geometric / Airflow do not support 3.14 yet).
