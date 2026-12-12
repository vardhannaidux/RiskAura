from itertools import pairwise

import numpy as np
import pandas as pd

from ml.explain import reason_codes, reason_text, top_reasons
from ml.train_gbm import make_model


def test_reason_text_templates():
    assert reason_text("payer_cnt_1m", 9) == "9 payments in the last 1 minute"
    assert reason_text("is_new_device", 1) == "Payment from a new device"
    assert reason_text("amount", 75000) == "Large amount of Rs 75,000"
    assert reason_text("unknown_feat", 2.5) == "unknown_feat = 2.5"


def test_top3_reasons_from_trained_tree_model():
    rng = np.random.default_rng(0)
    n = 3000
    X = pd.DataFrame({"payer_cnt_1m": rng.poisson(0.3, n).astype(float),
                      "amount": rng.lognormal(6, 1, n),
                      "is_new_device": (rng.random(n) < 0.05).astype(float),
                      "hour": rng.uniform(0, 24, n)})
    y = ((X["payer_cnt_1m"] >= 3) | ((X["is_new_device"] == 1) & (X["amount"] > 1000))).astype(int)
    m = make_model("lightgbm", pos_weight=3.0, n_estimators=60)
    m.fit(X, y)
    row = pd.DataFrame([{"payer_cnt_1m": 9.0, "amount": 500.0, "is_new_device": 0.0, "hour": 12.0}])
    items = top_reasons(m, row, k=3)[0]
    assert 1 <= len(items) <= 3
    assert items[0]["feature"] == "payer_cnt_1m"
    assert items[0]["reason"] == "9 payments in the last 1 minute"
    assert all(a["shap"] >= b["shap"] for a, b in pairwise(items))
    assert reason_codes(m, row)[0][0] == "9 payments in the last 1 minute"
    benign = pd.DataFrame([{"payer_cnt_1m": 0.0, "amount": 200.0, "is_new_device": 0.0, "hour": 12.0}])
    assert all(i["feature"] != "payer_cnt_1m" for i in top_reasons(m, benign)[0])


def test_unknown_sentinel_is_not_printed_as_a_number():
    from ml.explain import reason_text

    assert reason_text("payee_account_age_days", -1) == "Payee account is brand new (no history)"
    assert reason_text("payee_account_age_days", 2) == "Payee account only 2 days old"
    assert reason_text("secs_since_last", -1) == "First payment seen from this payer"
