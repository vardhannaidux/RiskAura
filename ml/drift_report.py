"""Drift report: PSI and KS per feature plus prediction (score) drift, written as JSON and HTML.

Evidently does not import on the pandas version in the 3.12 env, so this uses the plain
pandas/scipy fallback the task allows: PSI from ``ml.drift.psi``, KS from ``scipy.stats.ks_2samp``.

CLI: ``python -m ml.drift_report --reference ref.parquet --current cur.parquet --out reports/drift``
An optional ``score`` column in either file drives the prediction-drift section.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

from ml.drift import DEFAULT_BINS, DEFAULT_THRESHOLD, MIN_SAMPLES, psi
from services.feature.features import FEATURE_NAMES


def _clean(x: float) -> float | None:
    """NaN becomes None so the JSON stays strict."""
    return None if x is None or math.isnan(x) else float(x)


def ks(reference: Any, current: Any) -> float:
    """Two-sample Kolmogorov-Smirnov statistic (NaNs dropped); NaN when either side is too small."""
    a = np.asarray(reference, dtype=float)
    b = np.asarray(current, dtype=float)
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < MIN_SAMPLES or len(b) < MIN_SAMPLES:
        return float("nan")
    return float(ks_2samp(a, b).statistic)


def _row(name: str, reference: Any, current: Any, threshold: float, bins: int) -> dict[str, Any]:
    p = psi(reference, current, bins)
    breach = not math.isnan(p) and p > threshold
    return {"name": name, "psi": _clean(p), "ks": _clean(ks(reference, current)), "breach": breach}


def build_report(reference: pd.DataFrame, current: pd.DataFrame, *,
                 reference_scores: Any = None, current_scores: Any = None,
                 features: list[str] | None = None, threshold: float = DEFAULT_THRESHOLD,
                 bins: int = DEFAULT_BINS, generated_at: int | None = None) -> dict[str, Any]:
    """Drift report dict. A feature breaches when its PSI is above ``threshold``; so does the score."""
    names = [f for f in (features or FEATURE_NAMES) if f in reference.columns and f in current.columns]
    feats = [_row(f, reference[f], current[f], threshold, bins) for f in names]

    prediction = None
    if reference_scores is not None and current_scores is not None:
        prediction = _row("score", reference_scores, current_scores, threshold, bins)

    breaches = [r["name"] for r in feats if r["breach"]]
    if prediction is not None and prediction["breach"]:
        breaches.append("score")
    psis = [r["psi"] for r in feats if r["psi"] is not None]
    return {
        "generated_at": generated_at or int(time.time() * 1000),
        "threshold": threshold,
        "bins": bins,
        "n_reference": len(reference),
        "n_current": len(current),
        "features": feats,
        "prediction": prediction,
        "breaches": breaches,
        "drifted": bool(breaches),
        "max_feature_psi": max(psis) if psis else None,
    }


_CSS = """
body{font-family:system-ui,sans-serif;margin:16px;color:#1d1d1f;background:#fff}
table{border-collapse:collapse;min-width:420px}th,td{padding:6px 10px;border-bottom:1px solid #ddd;text-align:right}
th:first-child,td:first-child{text-align:left}.breach{color:#b42318;font-weight:600}.ok{color:#067647}
@media (prefers-color-scheme:dark){body{background:#111;color:#eee}th,td{border-color:#333}}
"""


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.4f}"


def render_html(report: dict[str, Any]) -> str:
    def status(breach: bool) -> str:
        return '<span class="breach">drifted</span>' if breach else '<span class="ok">stable</span>'

    rows = [f"<tr><td>{html.escape(r['name'])}</td><td>{_fmt(r['psi'])}</td><td>{_fmt(r['ks'])}</td>"
            f"<td>{status(r['breach'])}</td></tr>" for r in report["features"]]
    if report["prediction"] is not None:
        p = report["prediction"]
        rows.append(f"<tr><td><b>prediction (score)</b></td><td>{_fmt(p['psi'])}</td><td>{_fmt(p['ks'])}</td>"
                    f"<td>{status(p['breach'])}</td></tr>")
    verdict = "DRIFT DETECTED" if report["drifted"] else "no drift above threshold"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Drift report</title>
<style>{_CSS}</style></head><body>
<h1>Drift report</h1>
<p>{html.escape(verdict)} &middot; threshold PSI {report['threshold']:g} &middot;
reference n={report['n_reference']} &middot; current n={report['n_current']}</p>
<table><thead><tr><th>feature</th><th>PSI</th><th>KS</th><th>status</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p>Breaches: {html.escape(', '.join(report['breaches']) or 'none')}</p>
</body></html>
"""


def write_report(report: dict[str, Any], out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "drift.json"
    html_path = out / "drift.html"
    json_path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")
    return {"json": json_path, "html": html_path}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="ml.drift_report", description="PSI/KS drift report (JSON + HTML)")
    p.add_argument("--reference", required=True, help="Parquet of feature rows (reference window)")
    p.add_argument("--current", required=True, help="Parquet of feature rows (current window)")
    p.add_argument("--out", default="reports/drift")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = p.parse_args(argv)
    ref = pd.read_parquet(args.reference)
    cur = pd.read_parquet(args.current)
    has_scores = "score" in ref.columns and "score" in cur.columns
    report = build_report(
        ref, cur,
        reference_scores=ref["score"] if has_scores else None,
        current_scores=cur["score"] if has_scores else None,
        threshold=args.threshold,
    )
    paths = write_report(report, args.out)
    print(f"drifted={report['drifted']} breaches={report['breaches']} -> {paths['html']}")


if __name__ == "__main__":
    main()
