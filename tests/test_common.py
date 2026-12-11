import json
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from services.common.auth import Principal, create_token, require_role
from services.common.models import Alert, AnalystLabel, Decision, Transaction
from services.common.pii import mask_ip, mask_phone, mask_record, mask_text, mask_vpa
from services.common.ratelimit import TokenBucketLimiter

AVRO = Path(__file__).resolve().parents[1] / "schemas" / "avro"


# ---------------- PII ----------------
@pytest.mark.parametrize("vpa,expected", [
    ("user123@oksbi", "us*****@oksbi"),
    ("ab@ybl", "a*@ybl"),
    ("a@ybl", "a*@ybl"),
    ("merchant42@okaxis", "me********@okaxis"),
])
def test_mask_vpa(vpa, expected):
    assert mask_vpa(vpa) == expected


def test_mask_phone_and_ip():
    assert mask_phone("+91 98765 43210") == "********3210"
    assert mask_phone("9876543210") == "******3210"
    assert mask_phone("12") == "**"
    assert mask_ip("49.12.200.7") == "49.12.x.x"


def test_mask_text_and_record():
    line = "payment from user123@oksbi to 9876543210 failed"
    out = mask_text(line)
    assert "user123" not in out and "9876543210" not in out
    rec = mask_record({"payer_vpa": "user123@oksbi", "amount": 10, "ip_address": "1.2.3.4"})
    assert rec["payer_vpa"] == "us*****@oksbi" and rec["amount"] == 10 and rec["ip_address"] == "1.2.x.x"


# ---------------- models mirror Avro ----------------
@pytest.mark.parametrize("schema,model", [
    ("transaction.avsc", Transaction), ("decision.avsc", Decision),
    ("label.avsc", AnalystLabel), ("alert.avsc", Alert),
])
def test_models_match_avro(schema, model):
    fields = {f["name"] for f in json.loads((AVRO / schema).read_text())["fields"]}
    assert fields == set(model.model_fields), f"{schema} and {model.__name__} differ"


def good_txn(**kw):
    t = {"txn_id": "T1", "event_time": 1_788_000_000_000, "payer_id": "U1", "payer_vpa": "user1@oksbi",
         "payee_id": "M1", "payee_vpa": "merchant1@ybl", "payee_type": "MERCHANT", "amount": 250.0,
         "txn_type": "QR", "channel": "QR", "device_id": "D1", "lat": 19.0, "lon": 72.8}
    t.update(kw)
    return t


def test_transaction_validation():
    assert Transaction.model_validate(good_txn()).amount == 250.0
    for bad in [{"amount": -5}, {"payee_id": "U1"}, {"payer_vpa": "not-a-vpa"}, {"txn_type": "WIRE"},
                {"lat": 200}, {"unknown_field": 1}]:
        with pytest.raises(ValueError):
            Transaction.model_validate(good_txn(**bad))


def test_scoring_view_hides_labels():
    t = Transaction.model_validate(good_txn(label_is_fraud=True, label_scenario="x"))
    assert "label_is_fraud" not in t.scoring_view()


# ---------------- auth ----------------
def _app():
    app = FastAPI()

    @app.get("/admin")
    def a(p: Principal = Depends(require_role("admin"))):
        return {"u": p.username}

    @app.get("/analyst")
    def b(p: Principal = Depends(require_role("analyst"))):
        return {"u": p.username}

    @app.get("/viewer")
    def c(p: Principal = Depends(require_role("viewer"))):
        return {"u": p.username}

    return TestClient(app)


@pytest.mark.parametrize("role,allowed", [
    ("admin", {"/admin", "/analyst", "/viewer"}),
    ("analyst", {"/analyst", "/viewer"}),
    ("viewer", {"/viewer"}),
])
def test_rbac(role, allowed):
    c = _app()
    h = {"Authorization": f"Bearer {create_token('u', role)}"}
    for path in ("/admin", "/analyst", "/viewer"):
        assert c.get(path, headers=h).status_code == (200 if path in allowed else 403), (role, path)


def test_bad_tokens():
    c = _app()
    assert c.get("/viewer").status_code == 401
    assert c.get("/viewer", headers={"Authorization": "Bearer junk"}).status_code == 401
    expired = create_token("u", "admin", minutes=-1)
    assert c.get("/viewer", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    forged = create_token("u", "admin", secret="other-secret-" + "y" * 40)
    assert c.get("/viewer", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


# ---------------- rate limit ----------------
def test_token_bucket():
    lim = TokenBucketLimiter(rate_per_second=10, burst=3)
    assert [lim.allow("a", now=0.0) for _ in range(4)] == [True, True, True, False]
    assert lim.allow("a", now=0.1)          # one token refilled after 100 ms
    assert lim.allow("b", now=0.1)          # separate client
