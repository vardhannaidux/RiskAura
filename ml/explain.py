"""TreeSHAP reason codes: top contributions toward fraud, rendered as plain English."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

Fmt = Callable[[float], str]


def _n(v: float) -> str:
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.1f}"


# feature -> sentence builder, used when the feature pushes the score *up*.
REASON_TEMPLATES: dict[str, Fmt] = {
    "amount": lambda v: f"Large amount of Rs {_n(v)}",
    "log_amount": lambda v: f"Large amount of Rs {_n(np.expm1(v))}",
    "is_night": lambda v: "Payment made at night",
    "hour": lambda v: f"Unusual time of day ({int(v):02d}:00)",
    "hour_dev": lambda v: f"Time of day {_n(v)} hours away from the payer's usual",
    "payer_cnt_1m": lambda v: f"{_n(v)} payments in the last 1 minute",
    "payer_cnt_10m": lambda v: f"{_n(v)} payments in the last 10 minutes",
    "payer_cnt_1h": lambda v: f"{_n(v)} payments in the last hour",
    "payer_cnt_24h": lambda v: f"{_n(v)} payments in the last 24 hours",
    "payer_amt_1m": lambda v: f"Rs {_n(v)} sent in the last 1 minute",
    "payer_amt_10m": lambda v: f"Rs {_n(v)} sent in the last 10 minutes",
    "payer_amt_1h": lambda v: f"Rs {_n(v)} sent in the last hour",
    "payer_amt_24h": lambda v: f"Rs {_n(v)} sent in the last 24 hours",
    "amount_vs_ewma": lambda v: f"Amount is {_n(v)}x the payer's usual",
    "profile_n": lambda v: f"Little payment history ({_n(v)} past payments)",
    "is_new_device": lambda v: "Payment from a new device",
    "device_accounts": lambda v: f"Device shared by {_n(v)} accounts",
    "new_device_large_amount": lambda v: "Large amount from a new device",
    "distance_km": lambda v: f"{_n(v)} km from the previous payment location",
    "travel_speed_kmh": lambda v: f"Implied travel speed of {_n(v)} km/h",
    # -1 is the "unknown / first seen" sentinel in the feature pipeline: say so instead of printing it
    "secs_since_last": lambda v: ("First payment seen from this payer" if v < 0
                                  else f"Only {_n(v)} seconds since the previous payment"),
    "is_first_time_payee": lambda v: "First payment to this payee",
    "payee_account_age_days": lambda v: ("Payee account is brand new (no history)" if v < 0
                                         else f"Payee account only {_n(v)} days old"),
    "payer_account_age_days": lambda v: ("Payer account is brand new (no history)" if v < 0
                                         else f"Payer account only {_n(v)} days old"),
    "payee_fanin_24h": lambda v: f"Payee received money from {_n(v)} different payers in 24 hours",
    "pin_attempts": lambda v: f"{_n(v)} UPI PIN attempts",
    "sim_changed_recently": lambda v: "SIM card changed recently",
    "is_collect": lambda v: "Collect (pull) request",
    "is_qr": lambda v: "Payment via QR code",
    "is_refund": lambda v: "Refund transaction",
    "payee_is_merchant": lambda v: "Payee is a merchant",
}


def reason_text(feature: str, value: float) -> str:
    fmt = REASON_TEMPLATES.get(feature)
    return fmt(value) if fmt else f"{feature} = {_n(value)}"


_EXPLAINERS: dict[int, tuple[Any, Any]] = {}


def _explainer(model: Any) -> Any:
    """One TreeExplainer per model object: building it parses every tree (~100 ms), so never per request."""
    hit = _EXPLAINERS.get(id(model))
    if hit is None or hit[0] is not model:
        import shap
        hit = (model, shap.TreeExplainer(model))
        _EXPLAINERS[id(model)] = hit
    return hit[1]


def shap_values(model: Any, X: pd.DataFrame) -> np.ndarray:
    """(n_rows, n_features) SHAP values for the positive class of a fitted tree model."""
    sv = _explainer(model).shap_values(X)
    if isinstance(sv, list):          # older shap: one array per class
        sv = sv[-1]
    sv = np.asarray(sv)
    if sv.ndim == 3:                  # (rows, features, classes)
        sv = sv[:, :, -1]
    return sv


def top_reasons(model: Any, X: pd.DataFrame, k: int = 3) -> list[list[dict[str, Any]]]:
    """For each row, up to ``k`` features that push the score toward fraud, strongest first.

    Each item: {"feature", "value", "shap", "reason"}. Features with non-positive SHAP are skipped.
    """
    sv = shap_values(model, X)
    out: list[list[dict[str, Any]]] = []
    for i in range(len(X)):
        order = np.argsort(-sv[i])[:k]
        items = []
        for j in order:
            if sv[i, j] <= 0:
                break
            name = X.columns[j]
            val = float(X.iloc[i, j])
            items.append({"feature": name, "value": val, "shap": float(sv[i, j]),
                          "reason": reason_text(name, val)})
        out.append(items)
    return out


def reason_codes(model: Any, X: pd.DataFrame, k: int = 3) -> list[list[str]]:
    return [[it["reason"] for it in row] for row in top_reasons(model, X, k)]
