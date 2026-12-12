# Threat model

Scope: the Risk Aura platform as built in this repository (gateway, feature, scoring, case, realtime services, Kafka, Redis, PostgreSQL, MLflow/Airflow, dashboard, simulator attack API, Compose/kind/AWS deployment). Method: STRIDE per trust boundary, plus fraud-specific adversary (ML evasion/poisoning) analysis. Status column is honest: **Done** = implemented and tested in this repo, **Partial**, **Open** = not yet built.

## Assets

| Asset | Why it matters |
|---|---|
| Decision integrity (approve/review/decline) | Wrong approvals lose money; wrong declines lose customers |
| Transaction + account data (VPAs, phone, device, location) | Personal data; masked in logs (`services/common/pii.py`) |
| Analyst labels | Training data; poisoning degrades the model |
| Models, rules, thresholds | Knowing them lets fraudsters evade them |
| Audit log | Evidence for disputes and regulators |
| JWT secret, DB credentials, cloud credentials | Full compromise |

## Trust boundaries and data flows

1. Payment app / simulator -> **gateway** (HTTPS, JWT) -> Kafka `txn.raw` / sync call to scoring.
2. Kafka <-> feature, scoring, case, realtime (internal network).
3. Services <-> Redis (features, idempotency) and PostgreSQL (cases, labels, audit, rules, users).
4. Analysts / admins -> dashboard -> case and realtime services (JWT, WebSocket).
5. Retraining: Airflow -> data -> MLflow/registry -> scoring (model load).
6. Operator -> cloud (Terraform, SSH, kubectl).

## STRIDE by component

### Gateway (`services/gateway`)
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Spoofing | Forged/stolen JWT used to submit or read decisions | HS256 with required `sub/role/exp`, expiry, bcrypt (cost 12) passwords, timing-equalised login | Done |
| Tampering | Malformed or oversized payload poisons the pipeline | Strict Pydantic model (`extra="forbid"`, regex ids, amount bounds); bad input -> 422 + `txn.dlq` | Done |
| Repudiation | Client denies sending a transaction | `txn_id` idempotency record + request logging | Partial (no signed client requests) |
| Information disclosure | PII in logs/errors | VPA/phone masking helpers; errors omit input values | Partial (masking must be applied at every log site) |
| Denial of service | Request flood or slow scoring path | Token-bucket rate limit (429), 120 ms scoring timeout, fail-safe to REVIEW (never silent approve) | Done (per-IP only; no WAF) |
| Elevation of privilege | Viewer calls ingest | `require_role` dependency per route | Done |
| Replay | Same txn re-submitted to get a different outcome | Redis `SET NX EX` on `txn_id` returns cached decision | Done |

### Feature service / Redis
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Tampering | Redis write access corrupts velocity/profile state, hiding fraud | Redis not exposed outside the cluster/Compose network; auth + TLS needed in production | Partial (no password/TLS in dev Compose) |
| Information disclosure | Feature keys reveal customer behaviour | Keys use opaque ids, 48 h–30 d TTLs | Done |
| Training-serving skew exploited | Attacker shapes inputs where online/offline differ | Parity test between online and offline features | Done |
| Leakage | Future data used in features | Point-in-time test | Done |

### Scoring (`services/scoring`, `ml/`)
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Evasion | Fraudster probes with small payments to learn thresholds, stays just under rule limits | Four independent layers (rules, GBM, anomaly, graph); cost-based thresholds not published; per-account velocity and new-payee features; rate limit on `/v1/score` | Partial (no query-budget detection per caller) |
| Data poisoning | Compromised analyst or label feed marks fraud as legitimate | Labels need analyst role, every label audited; retraining only promotes a challenger that beats the champion re-scored on the same test set | Partial (no label-agreement/second-reviewer check) |
| Model theft / tampering | Swapped model artifact in registry/volume | Registry write limited to pipeline; versioned models | Open (no artifact signing/hash verification at load) |
| Unsafe deserialisation | `joblib`/pickle model files execute code on load | Only load from the trusted registry directory; never from user input | Partial (document and sign artifacts) |
| Concept drift abused | Slow behaviour shift evades detector | Drift injector for testing, PSI metric, anomaly layer for unseen patterns | Partial (Evidently wiring pending) |
| Degraded mode | Scoring layer down | Missing layers are renormalised, hard DECLINE rules still apply, gateway returns REVIEW when scoring is unreachable | Done |
| Rule tampering | Malicious rule edit disables protection | Rule expressions validated before load; edits need admin and should be audited | Partial (rule CRUD API not built) |

### Case service (`services/case`)
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Spoofing / EoP | Viewer labels cases | Label/assign need `analyst`, case creation and audit read need `admin` | Done |
| Repudiation | Analyst denies a label | Append-only audit entry per action (DB trigger blocks UPDATE/DELETE); in-memory repository today | Partial (Postgres repository pending) |
| Tampering | Re-labelling a resolved case | 409 once resolved | Done |
| Insider abuse | Analyst waves through own/collusive transactions | Audit trail; four-eyes review and conflict-of-interest checks | Open |

### Realtime service and dashboard
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Unauthorised stream access | Anyone connects to `/ws` | JWT required (viewer+), topic allow-list | Done |
| Token in URL | Query-string tokens end up in logs/proxies | Short expiry; move to subprotocol/cookie and redact query strings in access logs | Partial |
| Resource exhaustion | Slow client stalls broadcast | Bounded per-client queue, oldest dropped | Done |
| XSS | Reason codes or VPAs rendered as HTML | React escapes by default; never use `dangerouslySetInnerHTML` | Done (scaffold) |
| Secret in bundle | Mapbox token committed or leaked | Public-scoped token from `VITE_MAPBOX_TOKEN` in `.env.local` (gitignored); URL-restrict the token | Done |
| CORS / CSRF | Cross-site calls | Bearer tokens (not cookies); explicit CORS allow-list needed when serving the dashboard | Open |

### Attack-control API (`simulator/api.py`)
| Threat | Scenario | Mitigation | Status |
|---|---|---|---|
| Synthetic fraud injected into production | Analyst or leaked token floods `txn.raw` | `analyst` role, count capped at 50, events carry no labels; **must not be deployed in production** | Partial (add an environment flag that disables the router, and tag simulated events) |

### Kafka, PostgreSQL, MLflow, Airflow
| Threat | Mitigation | Status |
|---|---|---|
| Unauthenticated broker/DB access | Internal network only, no host ports in AWS/k8s; SASL/TLS and least-privilege DB roles for production | Open (dev defaults) |
| Poison messages block consumers | DLQ topic, schema-validated models | Partial |
| Secrets in repo/images | `.env`, `*.tfvars`, state files gitignored; k8s secrets created with `kubectl`; RDS password generated into Secrets Manager | Done |
| MLflow/Airflow UI exposed | Compose profile only; restrict by security group (`allowed_cidr`) | Partial (no auth in front of MLflow) |

### Infrastructure (Compose / kind / AWS)
| Threat | Mitigation | Status |
|---|---|---|
| Open ports | SG ingress restricted to one `/32` (`0.0.0.0/0` rejected by validation); RDS not public | Done (unapplied) |
| Instance credential theft | IMDSv2 required; IAM role limited to the artifacts bucket | Done (unapplied) |
| Data at rest | Encrypted EBS, RDS and S3, public access blocked | Done (unapplied) |
| Runaway cloud cost (denial of wallet) | Billing alarm to email | Done (unapplied) |
| Supply chain | Pinned image tags in Compose; dependency scanning and image signing in CI | Open |

## Fraud-specific adversary notes

- **Mule rings** deliberately look normal per transaction; the graph layer and fan-in/flow-through features target this. Residual risk: rings that split across many low-degree accounts.
- **Probing / UPI PIN testing** is itself a labelled scenario (`pin_attempts`, velocity); attackers adapt, so drift monitoring and periodic retraining are part of the defence, not an add-on.
- **Social engineering of analysts** (pressure to release reviewed payments) is out of scope technically; audit logs and four-eyes review are the control.

## Top residual risks (priority order)

1. Dev-default credentials and open internal services outside a locked network (Redis, Kafka, Postgres, MLflow).
2. No verification of model artifacts before load (pickle execution risk).
3. Label poisoning has no second-reviewer control.
4. Attack-control API reachable in a non-simulated deployment.
5. PII masking is a convention, not enforced centrally.

## Compliance notes (informational, not legal advice)

Handling Indian payment data may fall under RBI and DPDP Act obligations (data localisation, retention, purpose limitation, grievance handling for automated declines). Confirm with counsel before any real-data use; this project uses synthetic data only.
