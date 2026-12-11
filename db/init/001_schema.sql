-- Risk Aura core schema. Bootstrap only; later changes go through Alembic migrations.

CREATE TABLE IF NOT EXISTS transactions (
    txn_id            TEXT        NOT NULL,
    event_time        TIMESTAMPTZ NOT NULL,
    payer_id          TEXT        NOT NULL,
    payee_id          TEXT        NOT NULL,
    payee_type        TEXT        NOT NULL,
    amount            NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    txn_type          TEXT        NOT NULL,
    channel           TEXT        NOT NULL,
    device_id         TEXT        NOT NULL,
    lat               DOUBLE PRECISION,
    lon               DOUBLE PRECISION,
    city              TEXT,
    merchant_category TEXT,
    payload           JSONB       NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (txn_id, event_time)
) PARTITION BY RANGE (event_time);

-- Default partition so inserts never fail; daily partitions are added by a maintenance job.
CREATE TABLE IF NOT EXISTS transactions_default PARTITION OF transactions DEFAULT;
CREATE INDEX IF NOT EXISTS ix_txn_payer_time ON transactions (payer_id, event_time);
CREATE INDEX IF NOT EXISTS ix_txn_payee_time ON transactions (payee_id, event_time);

CREATE TABLE IF NOT EXISTS decisions (
    txn_id           TEXT PRIMARY KEY,
    payer_id         TEXT        NOT NULL,
    decided_at       TIMESTAMPTZ NOT NULL,
    decision         TEXT        NOT NULL CHECK (decision IN ('APPROVE','REVIEW','DECLINE')),
    risk_score       DOUBLE PRECISION NOT NULL,
    layer_scores     JSONB       NOT NULL,
    reason_codes     TEXT[]      NOT NULL DEFAULT '{}',
    rules_fired      TEXT[]      NOT NULL DEFAULT '{}',
    model_version    TEXT        NOT NULL,
    challenger_score DOUBLE PRECISION,
    degraded         BOOLEAN     NOT NULL DEFAULT FALSE,
    latency_ms       DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_dec_payer_time ON decisions (payer_id, decided_at);
CREATE INDEX IF NOT EXISTS ix_dec_decision ON decisions (decision, decided_at);

CREATE TABLE IF NOT EXISTS cases (
    case_id      TEXT PRIMARY KEY,
    txn_id       TEXT        NOT NULL REFERENCES decisions (txn_id),
    status       TEXT        NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','IN_REVIEW','CONFIRMED_FRAUD','FALSE_POSITIVE')),
    priority     DOUBLE PRECISION NOT NULL DEFAULT 0,   -- higher = more uncertain (active learning)
    assigned_to  TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at  TIMESTAMPTZ,
    notes        TEXT
);
CREATE INDEX IF NOT EXISTS ix_cases_open ON cases (status, priority DESC);

CREATE TABLE IF NOT EXISTS labels (
    txn_id      TEXT PRIMARY KEY,
    case_id     TEXT,
    analyst_id  TEXT        NOT NULL,
    is_fraud    BOOLEAN     NOT NULL,
    fraud_type  TEXT,
    labelled_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rules (
    rule_id     TEXT PRIMARY KEY,
    name        TEXT        NOT NULL,
    description TEXT,
    expression  JSONB       NOT NULL,    -- declarative condition, evaluated by the rules engine
    action      TEXT        NOT NULL CHECK (action IN ('DECLINE','REVIEW','SCORE')),
    weight      DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    enabled     BOOLEAN     NOT NULL DEFAULT TRUE,
    updated_by  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS blocklist (
    entity_type TEXT NOT NULL CHECK (entity_type IN ('ACCOUNT','VPA','DEVICE','IP')),
    entity_id   TEXT NOT NULL,
    reason      TEXT,
    added_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (entity_type, entity_id)
);

-- Append-only audit log: UPDATE/DELETE are blocked by trigger.
CREATE TABLE IF NOT EXISTS audit_log (
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor       TEXT        NOT NULL,
    action      TEXT        NOT NULL,
    entity_type TEXT        NOT NULL,
    entity_id   TEXT        NOT NULL,
    details     JSONB       NOT NULL DEFAULT '{}'
);

CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_immutable ON audit_log;
CREATE TRIGGER trg_audit_immutable BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

CREATE TABLE IF NOT EXISTS users (
    user_id       TEXT PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin','analyst','viewer')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Seed rules (editable at runtime).
INSERT INTO rules (rule_id, name, description, expression, action, weight) VALUES
 ('R001','blocklisted_entity','Payer, payee, device or IP on blocklist','{"op":"blocklisted"}','DECLINE',1.0),
 ('R002','velocity_1m','More than 5 payments by payer in 1 minute','{"feature":"payer_cnt_1m","gt":5}','REVIEW',0.6),
 ('R003','amount_cap_new_payee','Over 50,000 to a first-time payee','{"all":[{"feature":"amount","gt":50000},{"feature":"is_first_time_payee","eq":1}]}','REVIEW',0.7),
 ('R004','impossible_travel','Implied travel speed over 900 km/h','{"feature":"travel_speed_kmh","gt":900}','REVIEW',0.8),
 ('R005','pin_testing','3+ PIN attempts on one payment','{"feature":"pin_attempts","gte":3}','REVIEW',0.6),
 ('R006','sim_swap_large','SIM changed recently and amount over 10,000','{"all":[{"feature":"sim_changed_recently","eq":1},{"feature":"amount","gt":10000}]}','DECLINE',0.9)
ON CONFLICT (rule_id) DO NOTHING;
