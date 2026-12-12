"""Attack-control API (simulator feature 4): launch a fraud scenario into the live pipeline.

POST /v1/attacks/{scenario}?count=N  -> injects scenario, shifts event times to "now",
produces the transactions (without ground-truth labels) to Kafka `txn.raw` keyed by payer_id.
"""
from __future__ import annotations

import time
import uuid
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query

from services.common.auth import Principal, UserStore, login, require_role
from services.common.cors import add_cors
from services.common.events import TOPIC_RAW, EventProducer, KafkaEventProducer
from services.common.models import Transaction
from services.common.settings import get_settings
from services.common.users import default_user_store

from .config import SimConfig
from .engine import Simulator
from .scenarios import SCENARIOS

LABEL_COLUMNS = ["label_is_fraud", "label_scenario", "incident_id"]
MAX_COUNT = 50


def records_for_stream(df: pd.DataFrame, now_ms: int) -> list[dict[str, Any]]:
    """Convert injected rows to Transaction-valid dicts, shifted so the first event happens at ``now_ms``."""
    if df.empty:
        return []
    ts = pd.to_datetime(df["event_time"])
    first = int(ts.min().value // 1_000_000)
    out = []
    for rec in df.drop(columns=LABEL_COLUMNS, errors="ignore").to_dict(orient="records"):
        rec["event_time"] = int(pd.Timestamp(rec["event_time"]).value // 1_000_000) - first + now_ms
        rec = {k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in rec.items()}
        rec["amount"] = float(rec["amount"])
        rec["pin_attempts"] = int(rec["pin_attempts"])
        rec["sim_changed_recently"] = bool(rec["sim_changed_recently"])
        out.append(Transaction.model_validate(rec).scoring_view())
    return out


def create_app(producer: EventProducer | None = None, simulator: Simulator | None = None,
               users: UserStore | None = None, n_users: int = 5_000) -> FastAPI:
    state: dict[str, Any] = {"producer": producer, "sim": simulator, "users": users}
    app = FastAPI(title="Risk Aura attack control", version="0.1.0")
    add_cors(app)

    def sim() -> Simulator:
        if state["sim"] is None:
            state["sim"] = Simulator(SimConfig(n_users=n_users, days=1))
        return state["sim"]

    def prod() -> EventProducer:
        if state["producer"] is None:
            state["producer"] = KafkaEventProducer(get_settings().kafka_bootstrap, client_id="attack-control")
        return state["producer"]

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "service": "attack-control"}

    @app.post("/v1/auth/login")
    def do_login(body: dict[str, str]) -> dict:
        if state["users"] is None:
            state["users"] = default_user_store()
        return {"access_token": login(state["users"], body.get("username", ""), body.get("password", "")),
                "token_type": "bearer"}

    @app.get("/v1/attacks")
    def list_attacks(_: Principal = Depends(require_role("viewer"))) -> list[str]:
        return sorted(SCENARIOS)

    @app.post("/v1/attacks/{scenario}")
    def launch(scenario: str, count: int = Query(1, ge=1, le=MAX_COUNT),
               p: Principal = Depends(require_role("analyst"))) -> dict:
        if scenario not in SCENARIOS:
            raise HTTPException(404, f"unknown scenario {scenario!r}")
        df = sim().inject(scenario, count=count)
        recs = records_for_stream(df, int(time.time() * 1000))
        # The simulator numbers injected rows from 1 on every launch; make ids unique per launch so a new
        # attack is never mistaken for a replay of an earlier one (cases and investigation key on txn_id).
        launch_id = uuid.uuid4().hex[:6]
        for r in recs:
            r["txn_id"] = f"{r['txn_id'][:20]}A{launch_id}"
        producer_ = prod()
        for r in recs:
            producer_.produce(TOPIC_RAW, r["payer_id"], r)
        producer_.flush()
        return {"scenario": scenario, "incidents": count, "transactions": len(recs),
                "txn_ids": [r["txn_id"] for r in recs][:500], "launched_by": p.username}

    return app


app = create_app()
