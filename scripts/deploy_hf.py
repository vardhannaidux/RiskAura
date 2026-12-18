"""Deploy Risk Aura to a free Hugging Face Docker Space (and optionally test the image locally first).

    python scripts/deploy_hf.py --local-test        # build + run the Space image on http://localhost:7860
    python scripts/deploy_hf.py --space riskaura    # upload to <your-hf-user>/riskaura and set its secrets

Needs `hf auth login` done by you beforehand (the token never passes through this script).
Generated demo passwords are written to .deploy/secrets.env (git-ignored) and stored as Space secrets.
"""
from __future__ import annotations

import argparse
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = Path(__file__).resolve().parents[1] / ".local" / "hf-space"
SECRETS_FILE = ROOT / ".deploy" / "secrets.env"
INCLUDE = ["pyproject.toml", "services", "simulator", "ml", "db/init", "models", "reports/eval/results.json",
           "reports/drift/drift.json", "deploy/hf", "dashboard"]
SKIP_DIRS = {"node_modules", "dist", "__pycache__", "e2e", "test-results", ".vite"}


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    for item in INCLUDE:
        src = ROOT / item
        if not src.exists():
            sys.exit(f"missing {item}: run `python -m ml.export_models --out models` / the evaluation first")
        dst = STAGE / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n in SKIP_DIRS
                                                                 or n.endswith((".pyc", ".tsbuildinfo"))
                                                                 or n.startswith(".env")])
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    shutil.copy2(ROOT / "deploy/hf/Dockerfile", STAGE / "Dockerfile")
    shutil.copy2(ROOT / "deploy/hf/README.md", STAGE / "README.md")
    (STAGE / ".dockerignore").write_text("**/node_modules\n**/__pycache__\n", encoding="utf-8")
    return STAGE


def demo_secrets() -> dict[str, str]:
    """Create once, reuse after: JWT secret, admin/analyst password, shareable viewer password."""
    if SECRETS_FILE.exists():
        return dict(line.split("=", 1) for line in SECRETS_FILE.read_text().splitlines() if "=" in line)
    values = {"JWT_SECRET": secrets.token_urlsafe(48),
              "RISKAURA_DEV_PASSWORD": secrets.token_urlsafe(14),
              "RISKAURA_VIEWER_PASSWORD": secrets.token_urlsafe(10)}
    SECRETS_FILE.parent.mkdir(exist_ok=True)
    SECRETS_FILE.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    print(f"demo credentials written to {SECRETS_FILE} (admin/analyst use RISKAURA_DEV_PASSWORD, "
          "viewer uses RISKAURA_VIEWER_PASSWORD)")
    return values


def mapbox_token() -> str:
    env = ROOT / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        if line.startswith("VITE_MAPBOX_TOKEN="):
            return line.split("=", 1)[1].strip()
    return ""


def local_test(path: Path) -> None:
    docker = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
    s = demo_secrets()
    subprocess.run([docker, "build", "-t", "riskaura-space", "--build-arg", f"VITE_MAPBOX_TOKEN={mapbox_token()}",
                    str(path)], check=True)
    subprocess.run([docker, "rm", "-f", "riskaura-space"], capture_output=True, check=False)
    env = [a for k, v in s.items() for a in ("-e", f"{k}={v}")]
    subprocess.run([docker, "run", "-d", "--name", "riskaura-space", "-p", "7860:7860", "--memory", "8g",
                    "--cpus", "2", *env, "-e", "CORS_ORIGINS=http://localhost:7860", "riskaura-space"], check=True)
    print("running: http://localhost:7860  (logs: docker logs -f riskaura-space)")


def deploy(path: Path, space: str, cors: str) -> str:
    from huggingface_hub import HfApi

    api = HfApi()
    user = api.whoami()["name"]
    repo_id = f"{user}/{space}"
    api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
    for k, v in demo_secrets().items():
        api.add_space_secret(repo_id, k, v)
    origins = ",".join(o for o in [f"https://{user}-{space}.hf.space".lower(), cors] if o)
    api.add_space_variable(repo_id, "CORS_ORIGINS", origins)
    token = mapbox_token()
    if token:
        api.add_space_variable(repo_id, "VITE_MAPBOX_TOKEN", token)   # public pk token, used at build time
    api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=str(path),
                      commit_message="Deploy Risk Aura", delete_patterns=["*"])
    url = f"https://{user}-{space}.hf.space".lower()
    print(f"uploaded: https://huggingface.co/spaces/{repo_id}  -> app: {url} (first build takes ~10 min)")
    return url


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--local-test", action="store_true")
    ap.add_argument("--space", default="riskaura")
    ap.add_argument("--cors", default="", help="extra allowed origin, e.g. https://riskaura.vercel.app")
    a = ap.parse_args()
    path = stage()
    if a.local_test:
        local_test(path)
    else:
        deploy(path, a.space, a.cors)


if __name__ == "__main__":
    main()
