import json
import re
from pathlib import Path

import pytest

from services.feature.features import FEATURE_NAMES
from services.scoring.rules import Blocklist, Rule, RuleError, RulesEngine

SQL = (Path(__file__).resolve().parents[1] / "db" / "init" / "001_schema.sql").read_text()


def seed_rules():
    """Parse the seed INSERT in the SQL file so tests and DB never drift apart."""
    rows = re.findall(r"\('(R\d+)','(\w+)','[^']*','(\{.*?\})','(\w+)',([\d.]+)\)", SQL)
    assert len(rows) == 6
    return [Rule.from_row({"rule_id": r, "name": n, "expression": json.loads(e), "action": a,
                           "weight": float(w)}, set(FEATURE_NAMES)) for r, n, e, a, w in rows]


def feats(**kw):
    f = {k: 0.0 for k in FEATURE_NAMES}
    f.update(amount=100.0, pin_attempts=1.0)
    f.update(kw)
    return f


TXN = {"payer_id": "U1", "payee_id": "P1", "payer_vpa": "u1@ybl", "payee_vpa": "p1@ybl", "device_id": "D1"}


def test_seed_rules_load_and_quiet_on_normal_txn():
    r = RulesEngine(seed_rules()).evaluate(feats(), TXN)
    assert r.fired == [] and r.score == 0 and r.action is None


@pytest.mark.parametrize("kw,rule,action", [
    ({"payer_cnt_1m": 6}, "R002", "REVIEW"),
    ({"amount": 60000, "is_first_time_payee": 1}, "R003", "REVIEW"),
    ({"travel_speed_kmh": 2000}, "R004", "REVIEW"),
    ({"pin_attempts": 3}, "R005", "REVIEW"),
    ({"sim_changed_recently": 1, "amount": 20000}, "R006", "DECLINE"),
])
def test_each_seed_rule(kw, rule, action):
    r = RulesEngine(seed_rules()).evaluate(feats(**kw), TXN)
    assert rule in r.rule_ids and r.action == action


def test_all_requires_every_condition():
    r = RulesEngine(seed_rules()).evaluate(feats(amount=60000, is_first_time_payee=0), TXN)
    assert "R003" not in r.rule_ids


def test_blocklist_declines():
    bl = Blocklist()
    bl.add("DEVICE", "D1")
    r = RulesEngine(seed_rules(), bl).evaluate(feats(), TXN)
    assert r.rule_ids == ["R001"] and r.action == "DECLINE" and r.score == 1.0


def test_score_combines_weights():
    r = RulesEngine(seed_rules()).evaluate(feats(payer_cnt_1m=9, pin_attempts=4), TXN)
    assert r.score == pytest.approx(1 - 0.4 * 0.4)


def test_any_and_operators():
    rule = Rule.from_row({"rule_id": "X", "name": "x", "action": "SCORE", "weight": 0.5, "expression":
                          {"any": [{"feature": "amount", "lte": 1}, {"feature": "hour", "ne": 12}]}})
    eng = RulesEngine([rule])
    assert eng.evaluate({"amount": 5, "hour": 12}, {}).fired == []
    assert eng.evaluate({"amount": 1, "hour": 12}, {}).rule_ids == ["X"]
    assert eng.evaluate({"amount": 5, "hour": 3}, {}).rule_ids == ["X"]


def test_missing_feature_never_fires():
    rule = Rule.from_row({"rule_id": "X", "name": "x", "action": "REVIEW", "expression": {"feature": "zzz", "lt": 5}})
    assert RulesEngine([rule]).evaluate({}, {}).fired == []


def test_disabled_rule_ignored():
    rule = Rule.from_row({"rule_id": "X", "name": "x", "action": "REVIEW", "enabled": False,
                          "expression": {"feature": "amount", "gt": 0}})
    assert RulesEngine([rule]).evaluate({"amount": 5}, {}).fired == []


@pytest.mark.parametrize("bad", [
    {}, {"feature": "amount"}, {"feature": "amount", "gt": 1, "lt": 2}, {"feature": "amount", "like": 1},
    {"feature": "amount", "gt": "big"}, {"all": []}, {"all": [{"feature": "amount", "gt": 1}], "x": 1},
    {"op": "drop_table"}, {"feature": "not_a_feature", "gt": 1},
])
def test_invalid_expressions_rejected(bad):
    with pytest.raises(RuleError):
        Rule.from_row({"rule_id": "X", "name": "x", "action": "REVIEW", "expression": bad}, set(FEATURE_NAMES))


def test_invalid_action_and_weight_rejected():
    with pytest.raises(RuleError):
        Rule.from_row({"rule_id": "X", "name": "x", "action": "NUKE", "expression": {"op": "blocklisted"}})
    with pytest.raises(RuleError):
        Rule.from_row({"rule_id": "X", "name": "x", "action": "REVIEW", "weight": 3,
                       "expression": {"op": "blocklisted"}})
