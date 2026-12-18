"""Put Risk Aura online from this laptop: Compose stack + one proxy port + a free Cloudflare quick tunnel,
with the dashboard published on Vercel.

    python scripts/go_public.py          # start (or restart) everything and print the public links
    python scripts/go_public.py --stop   # stop the tunnel (the stack keeps running)

Needs Docker Desktop running, .local/tools/cloudflared.exe, and `npx vercel login` done by you.
Demo credentials are generated once into .deploy/public.env (git-ignored). The site is live only
while this laptop is on; the tunnel address changes on every start, so the dashboard is redeployed.
"""
from __future__ import annotations

import argparse
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".deploy" / "public.env"
CLOUDFLARED = ROOT / ".local" / "tools" / "cloudflared.exe"
TUNNEL_LOG = ROOT / ".local" / "tmp" / "cloudflared.log"
PIDFILE = ROOT / ".deploy" / "cloudflared.pid"
TUNNEL_WAIT_S = 600
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
COMPOSE = [DOCKER, "compose", "-f", "docker-compose.yml", "-f", "docker-compose.public.yml",
           "--profile", "core", "--profile", "services"]


def read_env() -> dict[str, str]:
    if not ENV.exists():
        return {}
    return dict(line.split("=", 1) for line in ENV.read_text(encoding="utf-8").splitlines() if "=" in line)


def write_env(values: dict[str, str]) -> None:
    ENV.parent.mkdir(exist_ok=True)
    ENV.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


def ensure_secrets() -> dict[str, str]:
    env = read_env()
    env.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
    env.setdefault("RISKAURA_DEV_PASSWORD", secrets.token_urlsafe(14))     # admin + analyst
    env.setdefault("RISKAURA_VIEWER_PASSWORD", secrets.token_urlsafe(10))  # shareable read-only login
    env.setdefault("CORS_ORIGINS", "http://localhost:5173")
    write_env(env)
    return env


def stop_tunnel() -> None:
    if PIDFILE.exists():
        subprocess.run(["taskkill", "/PID", PIDFILE.read_text().strip(), "/F"], capture_output=True, check=False)
        PIDFILE.unlink()


def start_tunnel() -> str:
    stop_tunnel()
    TUNNEL_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = TUNNEL_LOG.open("w", encoding="utf-8")
    # http2 (TCP): QUIC over UDP was dropped by this network after ~40 min of quiet ("no recent network
    # activity"), and a quick tunnel cannot come back on the same address
    p = subprocess.Popen([str(CLOUDFLARED), "tunnel", "--no-autoupdate", "--protocol", "http2",
                          "--url", "http://127.0.0.1:7860"],
                         stdout=log, stderr=subprocess.STDOUT,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    PIDFILE.write_text(str(p.pid))
    deadline = time.time() + 90
    while time.time() < deadline:
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", TUNNEL_LOG.read_text(encoding="utf-8", errors="ignore"))
        if m:
            return m.group(0)
        time.sleep(1)
    sys.exit(f"tunnel did not report an address; see {TUNNEL_LOG}")


def wait_ok(url: str, timeout: float = 180) -> None:
    # a new quick tunnel's DNS name can take several minutes to appear when Cloudflare is slow
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(3)
    sys.exit(f"not reachable: {url}")


def compose_up() -> None:
    subprocess.run([*COMPOSE, "up", "-d", "kafka", "kafka-init", "postgres", "redis", "gateway", "feature",
                    "scoring", "case", "realtime", "attack", "proxy"], cwd=ROOT, check=True)


def deploy_dashboard(backend: str) -> str:
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "deploy_vercel.py"), "--backend", backend],
                       cwd=ROOT, capture_output=True, text=True, check=False)
    print(r.stdout[-1500:], r.stderr[-1500:])
    if r.returncode:
        sys.exit("dashboard deploy failed")
    urls = re.findall(r"dashboard: (https://\S+)", r.stdout)
    return urls[-1] if urls else ""


def tunnel_alive(backend: str) -> bool:
    try:
        return httpx.get(f"{backend}/api/gateway/healthz", timeout=15).status_code == 200
    except httpx.HTTPError:
        return False


def watch(backend: str, every_s: int = 60, failures_to_restart: int = 3) -> None:
    """Keep the demo reachable: when the tunnel stops answering, open a new one and republish config.json."""
    print(f"watching the tunnel every {every_s}s (Ctrl+C to stop; the stack keeps running)", flush=True)
    failures = 0
    while True:
        time.sleep(every_s)
        if tunnel_alive(backend):
            failures = 0
            continue
        failures += 1
        print(f"{time.strftime('%H:%M:%S')} tunnel check failed ({failures}/{failures_to_restart})", flush=True)
        if failures < failures_to_restart:
            continue
        backend = start_tunnel()
        try:
            wait_ok(f"{backend}/api/gateway/healthz", timeout=TUNNEL_WAIT_S)
            deploy_dashboard(backend)
            print(f"{time.strftime('%H:%M:%S')} new backend {backend}; dashboard updated", flush=True)
            failures = 0
        except SystemExit as e:
            print(f"restart failed: {e}; retrying next round", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--no-watch", action="store_true", help="exit after going live instead of watching")
    ap.add_argument("--watch", metavar="BACKEND_URL", help="only watch an already-running tunnel (no restart, no deploy)")
    a = ap.parse_args()
    if a.watch:
        watch(a.watch.rstrip("/"))
        return
    if a.stop:
        stop_tunnel()
        print("tunnel stopped (stack still running: docker compose ... stop to stop it)")
        return

    env = ensure_secrets()
    print("1/4 starting the stack with demo secrets ...", flush=True)
    compose_up()
    wait_ok("http://127.0.0.1:7860/api/gateway/healthz")
    print("2/4 opening the Cloudflare tunnel ...", flush=True)
    backend = start_tunnel()
    wait_ok(f"{backend}/api/gateway/healthz", timeout=TUNNEL_WAIT_S)
    print(f"    backend: {backend}")
    print("3/4 publishing the dashboard to Vercel ...", flush=True)
    site = deploy_dashboard(backend)
    if site and site not in env["CORS_ORIGINS"].split(","):
        env["CORS_ORIGINS"] = ",".join([*env["CORS_ORIGINS"].split(","), site])
        write_env(env)
        print("4/4 allowing the dashboard's origin and restarting the APIs ...", flush=True)
        compose_up()
        wait_ok("http://127.0.0.1:7860/api/gateway/healthz")
    print(f"\nLIVE  dashboard: {site}\n      backend:   {backend}\n"
          f"      logins:    see {ENV} (viewer = RISKAURA_VIEWER_PASSWORD, analyst/admin = RISKAURA_DEV_PASSWORD)",
          flush=True)
    if not a.no_watch:
        watch(backend)


if __name__ == "__main__":
    main()
