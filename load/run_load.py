"""Run the Locust load test at several target rates and record what was actually achieved.

    python -m load.run_load --rates 100 500 1000 --seconds 60

Writes reports/load/results.json and prints a Markdown table (achieved RPS, p50/p95/p99 per endpoint,
failure rate). Locust measures end-to-end HTTP latency from this machine, which includes the client.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PER_USER = 5.0   # requests per second per simulated user


def run_stage(rate: int, seconds: int, host: str, out: Path, processes: int = 1) -> list[dict]:
    users = max(1, round(rate / PER_USER))
    prefix = out / f"rate{rate}"
    env = {**os.environ, "RISKAURA_LOAD_RATE": str(PER_USER), "PYTHONPATH": str(ROOT)}
    cmd = [sys.executable, "-m", "locust", "-f", str(ROOT / "load" / "locustfile.py"), "--headless",
           "-u", str(users), "-r", str(max(1, users // 5)), "-t", f"{seconds}s", "--host", host,
           "--csv", str(prefix), "--only-summary", "--stop-timeout", "5"]
    if processes > 1:              # Linux only (fork): one Locust worker per process
        cmd += ["--processes", str(processes)]
    subprocess.run(cmd, env=env, cwd=ROOT, check=False, capture_output=True, timeout=seconds + 300)
    rows = []
    with open(f"{prefix}_stats.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            n = int(r["Request Count"])
            if not n or r["Name"] in ("/v1/auth/login", "Aggregated"):
                continue
            rows.append({
                "target_rps": rate, "users": users, "endpoint": r["Name"], "requests": n,
                "failures": int(r["Failure Count"]), "rps": round(float(r["Requests/s"]), 1),
                "p50_ms": float(r["50%"]), "p95_ms": float(r["95%"]), "p99_ms": float(r["99%"]),
                "avg_ms": round(float(r["Average Response Time"]), 1),
            })
    return rows


def to_markdown(rows: list[dict]) -> str:
    lines = ["| Target RPS | Endpoint | Achieved RPS | p50 ms | p95 ms | p99 ms | Failures |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        fail = f"{100 * r['failures'] / max(1, r['requests']):.1f}%"
        lines.append(f"| {r['target_rps']} | {r['endpoint']} | {r['rps']} | {r['p50_ms']:.0f} | "
                     f"{r['p95_ms']:.0f} | {r['p99_ms']:.0f} | {fail} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rates", type=int, nargs="+", default=[100, 500, 1000])
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--host", default="http://localhost:8000")
    ap.add_argument("--out", default="reports/load")
    ap.add_argument("--processes", type=int, default=1, help="Locust worker processes (Linux only)")
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for rate in a.rates:
        print(f"rate {rate}/s for {a.seconds}s ...", flush=True)
        rows += run_stage(rate, a.seconds, a.host, out, a.processes)
        print(to_markdown([r for r in rows if r["target_rps"] == rate]), flush=True)
    (out / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(to_markdown(rows))


if __name__ == "__main__":
    main()
