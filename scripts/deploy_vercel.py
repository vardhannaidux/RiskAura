"""Publish the dashboard to Vercel, pointed at the hosted backend (the Hugging Face Space).

    python scripts/deploy_vercel.py --backend https://<user>-riskaura.hf.space

Needs `npx vercel login` done by you beforehand. Builds locally (no backend address in the bundle), writes
the backend origin to config.json and deploys the static files. Vercel skips files it already has, so a
new backend address re-uploads only config.json. No secrets are uploaded (the Mapbox token is a public
pk token).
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
# staged at the drive root, outside any git repository, and removed after every deploy
SHIP_ROOT = Path(ROOT.anchor) / "riskaura-vercel-ship"
LINK_ROOT = ROOT / ".local" / "vercel-link"   # Vercel project link, kept between deploys (git-ignored)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", required=True, help="https URL of the Space, no trailing slash")
    ap.add_argument("--project", default="riskaura")
    a = ap.parse_args()
    base = a.backend.rstrip("/")
    if not base.startswith("https://"):
        raise SystemExit("--backend must be an https URL")
    # no backend in the bundle: identical builds dedupe on Vercel; the address lives in config.json
    env = {k: v for k, v in os.environ.items()
           if k not in {"VITE_API_URL", "VITE_CASE_API_URL", "VITE_MODEL_API_URL", "VITE_ATTACK_API_URL",
                        "VITE_WS_URL"}}
    npx = shutil.which("npx") or "npx"
    # Vercel names a new project after the deployed folder, so the folder carries the project name
    out = DASH / "dist-vercel" / a.project
    subprocess.run([npx, "vite", "build", "--outDir", str(out), "--emptyOutDir"], cwd=DASH, env=env,
                   check=True, shell=os.name == "nt")
    (out / "config.json").write_text(json.dumps({"backend": base}), encoding="utf-8")
    # client-side routes (/cases, /attacks, ...) must all serve index.html
    (out / "vercel.json").write_text(json.dumps({
        "rewrites": [{"source": "/((?!assets/|config\\.json).*)", "destination": "/index.html"}],
        "headers": [{"source": "/assets/(.*)", "headers": [
            {"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}]},
                    {"source": "/config.json", "headers": [{"key": "Cache-Control", "value": "no-store"}]}],
    }, indent=2), encoding="utf-8")
    # Deploy from outside the git repo: inside it the CLI links the project to the repo root and ships the
    # source tree instead of this folder (the site then answers 404).
    ship = SHIP_ROOT / a.project
    if ship.exists():
        shutil.rmtree(ship, ignore_errors=True)
    shutil.copytree(out, ship, ignore=shutil.ignore_patterns(".vercel"))
    link = LINK_ROOT / a.project
    if link.exists():                      # keep the project link between deploys
        shutil.copytree(link, ship / ".vercel")
    try:
        r = subprocess.run([npx, "vercel", "deploy", ".", "--prod", "--yes"],
                           cwd=ship, capture_output=True, text=True, shell=os.name == "nt", check=False)
        if (ship / ".vercel").exists():
            shutil.rmtree(link, ignore_errors=True)
            shutil.copytree(ship / ".vercel", link)
    finally:
        shutil.rmtree(SHIP_ROOT, ignore_errors=True)
    print(r.stdout[-2000:], r.stderr[-2000:])
    if r.returncode:
        raise SystemExit("vercel deploy failed (did you run `npx vercel login`?)")
    urls = re.findall(r"https://[\w.-]+\.vercel\.app", r.stdout + r.stderr)
    if urls:
        print(f"dashboard: {urls[-1]}\nnext: python scripts/deploy_hf.py --cors {urls[-1]}")


if __name__ == "__main__":
    main()
