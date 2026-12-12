"""Layer 1: editable rules engine (feature 21).

Rules live in the `rules` table as JSON expressions, e.g.
  {"feature": "payer_cnt_1m", "gt": 5}
  {"all": [{"feature": "amount", "gt": 50000}, {"feature": "is_first_time_payee", "eq": 1}]}
  {"any": [...]}
  {"op": "blocklisted"}
Expressions are validated when loaded, so a bad edit is rejected instead of failing at scoring time.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

COMPARATORS = {
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
}
ACTIONS = ("DECLINE", "REVIEW", "SCORE")


class RuleError(ValueError):
    pass


def validate_expression(expr: Any, known_features: set[str] | None = None) -> None:
    if not isinstance(expr, dict) or not expr:
        raise RuleError(f"expression must be a non-empty object: {expr!r}")
    if "all" in expr or "any" in expr:
        key = "all" if "all" in expr else "any"
        if len(expr) != 1 or not isinstance(expr[key], list) or not expr[key]:
            raise RuleError(f"'{key}' must be the only key and hold a non-empty list")
        for sub in expr[key]:
            validate_expression(sub, known_features)
        return
    if "op" in expr:
        if expr != {"op": "blocklisted"}:
            raise RuleError(f"unknown op {expr!r}")
        return
    if "feature" not in expr:
        raise RuleError(f"leaf needs 'feature': {expr!r}")
    if known_features is not None and expr["feature"] not in known_features:
        raise RuleError(f"unknown feature {expr['feature']!r}")
    ops = [k for k in expr if k != "feature"]
    if len(ops) != 1 or ops[0] not in COMPARATORS:
        raise RuleError(f"leaf needs exactly one comparator of {sorted(COMPARATORS)}: {expr!r}")
    if not isinstance(expr[ops[0]], (int, float)):
        raise RuleError(f"comparator value must be a number: {expr!r}")


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    expression: dict
    action: str
    weight: float = 1.0
    enabled: bool = True

    @classmethod
    def from_row(cls, row: dict, known_features: set[str] | None = None) -> Rule:
        validate_expression(row["expression"], known_features)
        if row["action"] not in ACTIONS:
            raise RuleError(f"bad action {row['action']!r}")
        w = float(row.get("weight", 1.0))
        if not 0.0 <= w <= 1.0:
            raise RuleError("weight must be within 0..1")
        return cls(row["rule_id"], row["name"], row["expression"], row["action"], w, bool(row.get("enabled", True)))


@dataclass
class Blocklist:
    entries: set[tuple[str, str]] = field(default_factory=set)

    def add(self, entity_type: str, entity_id: str) -> None:
        self.entries.add((entity_type, entity_id))

    def hit(self, txn: dict) -> bool:
        checks = [("ACCOUNT", txn.get("payer_id")), ("ACCOUNT", txn.get("payee_id")),
                  ("VPA", txn.get("payer_vpa")), ("VPA", txn.get("payee_vpa")),
                  ("DEVICE", txn.get("device_id")), ("IP", txn.get("ip_address"))]
        return any((t, v) in self.entries for t, v in checks if v)


@dataclass
class RulesResult:
    fired: list[Rule]
    score: float              # 1 - prod(1 - weight) over fired rules
    action: str | None        # strongest action among fired rules

    @property
    def rule_ids(self) -> list[str]:
        return [r.rule_id for r in self.fired]

    @property
    def reason_codes(self) -> list[str]:
        return [f"RULE_{r.name.upper()}" for r in self.fired]


class RulesEngine:
    def __init__(self, rules: Iterable[Rule], blocklist: Blocklist | None = None):
        self.rules = [r for r in rules if r.enabled]
        self.blocklist = blocklist or Blocklist()

    def _eval(self, expr: dict, feats: dict, txn: dict) -> bool:
        if "all" in expr:
            return all(self._eval(e, feats, txn) for e in expr["all"])
        if "any" in expr:
            return any(self._eval(e, feats, txn) for e in expr["any"])
        if "op" in expr:
            return self.blocklist.hit(txn)
        name = expr["feature"]
        val = feats.get(name, txn.get(name))
        if val is None:
            return False                     # missing data never fires a rule
        op = next(k for k in expr if k != "feature")
        return COMPARATORS[op](float(val), float(expr[op]))

    def evaluate(self, feats: dict[str, float], txn: dict[str, Any]) -> RulesResult:
        fired = [r for r in self.rules if self._eval(r.expression, feats, txn)]
        keep = 1.0
        for r in fired:
            keep *= 1.0 - r.weight
        actions = {r.action for r in fired}
        action = "DECLINE" if "DECLINE" in actions else "REVIEW" if "REVIEW" in actions else None
        return RulesResult(fired, round(1.0 - keep, 6), action)
