"""CORS for the dashboard: it runs on its own origin (Vite, :5173) and calls every service directly."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.common.settings import get_settings


def add_cors(app: FastAPI, origins: str | None = None) -> None:
    raw = origins if origins is not None else get_settings().cors_origins
    allowed = [o.strip() for o in raw.split(",") if o.strip()]
    if not allowed:
        return
    # Bearer tokens travel in the Authorization header (no cookies), so credentials stay off.
    app.add_middleware(CORSMiddleware, allow_origins=allowed, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"], max_age=600)
