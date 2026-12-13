"""Publish the dashboard to Vercel, pointed at the hosted backend (the Hugging Face Space).

    python scripts/deploy_vercel.py --backend https://<user>-riskaura.hf.space

Needs `npx vercel login` done by you beforehand. Builds locally with the backend URLs baked in, then
deploys the static files (no build on Vercel, no secrets uploaded; the Mapbox token is a public pk token).
Afterwards run deploy_hf.py again with --cors <the printed Vercel URL> so the backend accepts it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", required=True, help="https URL of the Space, no trailing slash")
    ap.add_argument("--project", default="riskaura")
    a = ap.parse_args()
    base = a.backend.rstrip("/")
    if not base.startswith("https://"):
        raise SystemExit("--backend must be an https URL")
    ws = "wss://" + base.removeprefix("https://") + "/ws"
    env = {**os.environ,
           "VITE_API_URL": f"{base}/api/gateway", "VITE_CASE_API_URL": f"{base}/api/case",
           "VITE_MODEL_API_URL": f"{base}/api/scoring", "VITE_ATTACK_API_URL": f"{base}/api/attack",
           "VITE_WS_URL": ws}
    npx = shutil.which("npx") or "npx"
    # Vercel names a new project after the deployed folder, so the folder carries the project name
    out = DASH / "dist-vercel" / a.project
    subprocess.run([npx, "vite", "build", "--outDir", str(out), "--emptyOutDir"], cwd=DASH, env=env,
                   check=True, shell=os.name == "nt")
    # client-side routes (/cases, /attacks, ...) must all serve index.html
    (out / "vercel.json").write_text(json.dumps({
        "rewrites": [{"source": "/((?!assets/).*)", "destination": "/index.html"}],
        "headers": [{"source": "/assets/(.*)", "headers": [
            {"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}]}],
    }, indent=2), encoding="utf-8")
    r = subprocess.run([npx, "vercel", "deploy", str(out), "--prod", "--yes"],
                       cwd=DASH, capture_output=True, text=True, shell=os.name == "nt", check=False)
    print(r.stdout[-2000:], r.stderr[-2000:])
    if r.returncode:
        raise SystemExit("vercel deploy failed (did you run `npx vercel login`?)")
    urls = re.findall(r"https://[\w.-]+\.vercel\.app", r.stdout + r.stderr)
    if urls:
        print(f"dashboard: {urls[-1]}\nnext: python scripts/deploy_hf.py --cors {urls[-1]}")


if __name__ == "__main__":
    main()
