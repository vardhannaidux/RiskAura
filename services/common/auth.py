"""JWT login and role-based access control (feature 46). Roles: admin > analyst > viewer."""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .settings import get_settings

ROLE_RANK = {"viewer": 0, "analyst": 1, "admin": 2}
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


@dataclass(frozen=True)
class Principal:
    username: str
    role: str


def create_token(username: str, role: str, secret: str | None = None, minutes: int | None = None) -> str:
    if role not in ROLE_RANK:
        raise ValueError(f"unknown role {role!r}")
    s = get_settings()
    now = int(time.time())
    payload = {"sub": username, "role": role, "iat": now,
               "exp": now + 60 * (minutes if minutes is not None else s.jwt_expire_minutes)}
    return jwt.encode(payload, secret or s.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str | None = None) -> Principal:
    try:
        data = jwt.decode(token, secret or get_settings().jwt_secret, algorithms=[ALGORITHM],
                          options={"require": ["sub", "role", "exp"]})
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {e.__class__.__name__}") from e
    if data["role"] not in ROLE_RANK:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid role")
    return Principal(data["sub"], data["role"])


class UserStore(Protocol):
    def get(self, username: str) -> tuple[str, str] | None:
        """Return (password_hash, role) or None."""


class InMemoryUserStore:
    def __init__(self, users: dict[str, tuple[str, str]] | None = None):
        self._users = dict(users or {})

    def add(self, username: str, password: str, role: str) -> None:
        self._users[username] = (hash_password(password), role)

    def get(self, username: str) -> tuple[str, str] | None:
        return self._users.get(username)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("timing-equaliser")


def login(store: UserStore, username: str, password: str) -> str:
    rec = store.get(username)
    # Always run a bcrypt check so response time does not reveal whether the user exists.
    ok = verify_password(password, rec[0] if rec else _dummy_hash())
    if not rec or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
    return create_token(username, rec[1])


_bearer = HTTPBearer(auto_error=False)


def current_principal(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return decode_token(creds.credentials)


def require_role(minimum: str) -> Callable[[Principal], Principal]:
    if minimum not in ROLE_RANK:
        raise ValueError(f"unknown role {minimum!r}")

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if ROLE_RANK[p.role] < ROLE_RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires role {minimum}")
        return p

    return dep
