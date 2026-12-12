"""Operational commands for the model registry.

    python -m ml.cli rollback [--tracking-uri URI] [--artifact-root DIR] [--audit PATH]

``rollback`` sets the champion alias back to the version it replaced (one command, no retraining)
and appends an audit record as JSON lines (default: ``<artifact-root>/audit/registry.jsonl``).
Exit status 1 when there is nothing to roll back to.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

DEFAULT_ARTIFACTS = os.environ.get("RISKAURA_MLFLOW_ARTIFACTS", "models/mlartifacts")


def main(argv: list[str] | None = None) -> int:
    from services.common.settings import get_settings

    p = argparse.ArgumentParser(prog="ml.cli", description="Risk Aura model registry operations")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rollback", help="restore the previous champion version")
    r.add_argument("--tracking-uri", default=get_settings().mlflow_tracking_uri)
    r.add_argument("--artifact-root", default=DEFAULT_ARTIFACTS)
    r.add_argument("--audit", default=None, help="audit JSONL path (default: <artifact-root>/audit/registry.jsonl)")
    args = p.parse_args(argv)

    if args.cmd == "rollback":
        from ml.registry_mlflow import MlflowRegistry

        reg = MlflowRegistry(args.tracking_uri, artifact_root=args.artifact_root)
        audit = args.audit or Path(args.artifact_root) / "audit" / "registry.jsonl"
        try:
            rec = reg.rollback(audit_path=audit)
        except RuntimeError as exc:
            print(f"rollback failed: {exc}", file=sys.stderr)
            return 1
        print(f"champion v{rec['from_version']} -> v{rec['to_version']} (audit: {audit})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
