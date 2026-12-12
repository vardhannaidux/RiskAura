import json

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from ml.registry_mlflow import MlflowRegistry
from services.common import audit as A
from services.scoring import ledger as L
from services.scoring.ledger import DecisionLedger, Processed


def _decision(txn_id: str) -> dict:
    return {"txn_id": txn_id, "payer_id": "P", "decided_at": 1_767_225_600_000, "decision": "APPROVE",
            "risk_score": 0.1, "layer_scores": {}, "reason_codes": [], "rules_fired": [], "model_version": "v1",
            "degraded": False, "latency_ms": 1.0}


@pytest.fixture
def log(tmp_path):
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'a.db'}")
    audit = A.AuditLog(eng)
    audit.create_all()
    return audit


def test_record_and_read_back_newest_first(log):
    log.record("ana", "CASE_ASSIGNED", "case", "C1", {"k": 1})
    log.record("system", "rules_loaded", "rules", "abc", {"count": 3})
    rows = log.entries(10)
    assert [r["action"] for r in rows] == ["rules_loaded", "CASE_ASSIGNED"]
    assert rows[1]["details"] == {"k": 1} and rows[1]["entity_id"] == "C1"
    assert [r["action"] for r in log.entries(10, action="rules_loaded")] == ["rules_loaded"]


def test_update_and_delete_are_refused_by_the_app(log):
    log.record("ana", "X", "case", "C1")
    with pytest.raises(A.AuditImmutableError):
        log.update(id=1)
    with pytest.raises(A.AuditImmutableError):
        log.delete(id=1)
    assert not hasattr(A.AuditLog, "truncate")


def test_database_refuses_raw_update_and_delete(log):
    log.record("ana", "X", "case", "C1")
    with log.engine.begin() as conn, pytest.raises(sa.exc.DBAPIError):
        conn.execute(sa.text("UPDATE audit_log SET actor = 'mallory'"))
    with log.engine.begin() as conn, pytest.raises(sa.exc.DBAPIError):
        conn.execute(sa.text("DELETE FROM audit_log"))
    assert len(log.entries(10)) == 1 and log.entries(1)[0]["actor"] == "ana"


def test_migration_0003_creates_table_and_triggers(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    eng = sa.create_engine(url)
    assert sa.inspect(eng).has_table("audit_log")
    with eng.begin() as conn:
        names = {r[0] for r in conn.execute(sa.text("SELECT name FROM sqlite_master WHERE type='trigger'"))}
    assert {"trg_audit_no_update", "trg_audit_no_delete"} <= names
    A.AuditLog(eng).record("ana", "X", "case", "C1")       # the migrated table takes inserts
    with eng.begin() as conn, pytest.raises(sa.exc.DBAPIError):
        conn.execute(sa.text("UPDATE audit_log SET action='Y'"))


def test_decision_batch_audit_is_written_with_the_decisions(tmp_path):
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'l.db'}")
    led = DecisionLedger(eng)
    led.create_all()
    led.commit([Processed("txn.features", 0, 0, _decision("T0")), Processed("txn.features", 0, 1, None),
                Processed("txn.features", 0, 2, _decision("T2"))])
    rows = A.AuditLog(eng).entries(10, action="decision_batch")
    assert len(rows) == 1
    assert rows[0]["details"] == {"records": 3, "stored": 2, "decisions": 2,
                                  "offsets": {"txn.features:0": 2}}


def test_failed_batch_leaves_no_audit_entry_either(tmp_path):
    eng = sa.create_engine(f"sqlite:///{tmp_path / 'l.db'}")
    led = DecisionLedger(eng)
    led.create_all()
    broken = _decision("T9")
    del broken["model_version"]                             # fails inside the transaction
    with pytest.raises(KeyError):
        led.commit([Processed("txn.features", 0, 0, broken)])
    assert A.AuditLog(eng).entries(10) == []
    assert led.last_offset("txn.features", 0) is None


def test_rules_fingerprint(tmp_path):
    f = tmp_path / "rules.json"
    assert L.rules_fingerprint(f) is None
    f.write_text(json.dumps([{"rule_id": "R1"}, {"rule_id": "R2"}]))
    digest, count = L.rules_fingerprint(f)
    assert count == 2 and len(digest) == 64
    f.write_text("not json")
    assert L.rules_fingerprint(f) is None


def test_registry_promotion_and_rollback_are_audited(tmp_path):
    from tests.test_registry_mlflow import FakeGBM  # reuse the constant scorer

    eng = sa.create_engine(f"sqlite:///{tmp_path / 'audit.db'}")
    audit = A.AuditLog(eng)
    audit.create_all()
    reg = MlflowRegistry(f"sqlite:///{tmp_path / 'mlflow.db'}", artifact_root=tmp_path / "art", audit=audit)
    reg.register(FakeGBM(0.1), {"pr_auc": 0.2}, {})
    reg.register(FakeGBM(0.9), {"pr_auc": 0.8}, {})
    reg.rollback()
    actions = [r["action"] for r in audit.entries(10)]
    assert actions == ["model_rollback", "model_promoted", "model_promoted"]
    last = audit.entries(1, action="model_rollback")[0]
    assert last["details"]["from_version"] == "2" and last["details"]["to_version"] == "1"
    assert last["entity_id"] == reg.name
