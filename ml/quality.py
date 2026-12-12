"""Data-quality checks run before training (T41).

Great Expectations does not install on this 3.12 stack, so these are plain pandas checks (the
fallback the task allows). Each check returns a ``CheckResult``; ``run_checks`` collects them into a
``QualityReport`` and ``assert_quality`` raises ``QualityError`` when any check fails.

Checks:
  * no nulls in key fields (txn_id, event_time, payer_id, payee_id, amount, device_id);
  * amount > 0;
  * fraud rate inside a configured band (guards against label leakage or a broken label join);
  * event times non-decreasing per payer, in file order;
  * no feature uses future data: features of the rows before a cutoff must be identical whether or
    not the later rows are present (point-in-time check on the offline feature builder).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

KEY_FIELDS = ["txn_id", "event_time", "payer_id", "payee_id", "amount", "device_id"]
FRAUD_RATE_BAND = (0.0005, 0.05)


class QualityError(RuntimeError):
    """Raised when a blocking data-quality check fails."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


@dataclass
class QualityReport:
    results: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]


def check_no_nulls(txns: pd.DataFrame, fields: list[str] = KEY_FIELDS) -> CheckResult:
    missing = {f: int(txns[f].isna().sum()) for f in fields if f in txns.columns}
    absent = [f for f in fields if f not in txns.columns]
    bad = {k: v for k, v in missing.items() if v}
    if absent:
        return CheckResult("no_nulls_in_key_fields", False, f"missing columns: {absent}")
    return CheckResult("no_nulls_in_key_fields", not bad, f"nulls: {bad}" if bad else "no nulls")


def check_amounts_positive(txns: pd.DataFrame) -> CheckResult:
    amt = pd.to_numeric(txns["amount"], errors="coerce")
    bad = int((~(amt > 0)).sum())
    return CheckResult("amount_positive", bad == 0, f"{bad} amounts <= 0 or non-numeric")


def check_fraud_rate(txns: pd.DataFrame, band: tuple[float, float] = FRAUD_RATE_BAND) -> CheckResult:
    if "label_is_fraud" not in txns.columns or len(txns) == 0:
        return CheckResult("fraud_rate_in_band", True, "no labels (skipped)")
    rate = float(txns["label_is_fraud"].astype(bool).mean())
    lo, hi = band
    return CheckResult("fraud_rate_in_band", lo <= rate <= hi,
                       f"fraud rate {rate:.4%} (band {lo:.2%}-{hi:.2%})")


def check_monotonic_per_payer(txns: pd.DataFrame) -> CheckResult:
    t = pd.to_datetime(txns["event_time"])
    d = t.groupby(txns["payer_id"].to_numpy(), sort=False).diff()
    bad = int((d < pd.Timedelta(0)).sum())
    return CheckResult("event_time_monotonic_per_payer", bad == 0, f"{bad} out-of-order events")


def check_no_future_leak(txns: pd.DataFrame, accounts: pd.DataFrame | None,
                         build: Callable[..., pd.DataFrame] | None = None, cutoff_quantile: float = 0.5
                         ) -> CheckResult:
    """Features of rows before the cutoff must not change when later rows are added."""
    from ml.features_offline import build_features
    from services.feature.features import FEATURE_NAMES

    build = build or build_features
    t = pd.to_datetime(txns["event_time"])
    cutoff = t.quantile(cutoff_quantile)
    early = txns[t < cutoff]
    if early.empty:
        return CheckResult("no_future_data_in_features", True, "no rows before cutoff (skipped)")
    names = list(FEATURE_NAMES)
    full = build(txns, accounts).set_index("txn_id")
    prefix = build(early, accounts).set_index("txn_id")
    a = full.loc[prefix.index, names].to_numpy(dtype=float)
    b = prefix[names].to_numpy(dtype=float)
    diff = ~np.isclose(a, b, rtol=1e-6, atol=1e-6, equal_nan=True)
    bad_cols = [n for j, n in enumerate(names) if diff[:, j].any()]
    return CheckResult("no_future_data_in_features", not bad_cols,
                       f"features changed by later rows: {bad_cols}" if bad_cols else
                       f"{len(prefix)} early rows unchanged by later data")


def run_checks(txns: pd.DataFrame, accounts: pd.DataFrame | None = None, *,
               band: tuple[float, float] = FRAUD_RATE_BAND, leakage: bool = True) -> QualityReport:
    report = QualityReport()
    report.results.append(check_no_nulls(txns))
    if "amount" in txns.columns:
        report.results.append(check_amounts_positive(txns))
    report.results.append(check_fraud_rate(txns, band))
    report.results.append(check_monotonic_per_payer(txns))
    if leakage:
        report.results.append(check_no_future_leak(txns, accounts))
    return report


def assert_quality(report: QualityReport) -> QualityReport:
    if not report.passed:
        lines = "; ".join(f"{r.name}: {r.detail}" for r in report.failures)
        raise QualityError(f"data-quality checks failed: {lines}")
    return report


def report_as_dict(report: QualityReport) -> dict[str, Any]:
    return {"passed": report.passed,
            "checks": [{"name": r.name, "passed": r.passed, "detail": r.detail} for r in report.results]}
