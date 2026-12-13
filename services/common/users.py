"""DB-backed user accounts (feature 46) for JWT login.

``SqlUserStore`` implements ``auth.UserStore`` over the ``users`` table (db/init/001_schema.sql,
Alembic revision 0001). Login is synchronous, so this uses a sync SQLAlchemy engine:
``postgresql+psycopg`` in production, SQLite in tests.

``default_user_store()`` is what every service uses:
- ``USERS_BACKEND=db``  -> users table; an admin is seeded from ``ADMIN_USERNAME`` / ``ADMIN_PASSWORD``
  if that user does not exist yet (the password is never logged or stored in plain text).
- ``USERS_BACKEND=dev`` (default) -> in-memory admin/analyst/viewer with ``RISKAURA_DEV_PASSWORD``.
"""
from __future__ import annotations

import os
import uuid
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    MetaData,
    Table,
    Text,
    create_engine,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .auth import ROLE_RANK, InMemoryUserStore, UserStore, hash_password
from .settings import Settings, get_settings

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("user_id", Text, primary_key=True),
    Column("username", Text, unique=True, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

MIN_PASSWORD_LEN = 10


class UserExistsError(ValueError):
    pass


def _check(role: str, password: str | None = None) -> None:
    if role not in ROLE_RANK:
        raise ValueError(f"unknown role {role!r}")
    if password is not None and len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")


class SqlUserStore:
    def __init__(self, engine: Engine | str):
        self.engine = create_engine(engine, pool_pre_ping=True) if isinstance(engine, str) else engine

    def get(self, username: str) -> tuple[str, str] | None:
        with self.engine.connect() as c:
            row = c.execute(select(users.c.password_hash, users.c.role).where(users.c.username == username)).first()
        return (row.password_hash, row.role) if row else None

    def add(self, username: str, password: str, role: str) -> str:
        _check(role, password)
        user_id = f"usr_{uuid.uuid4().hex[:16]}"
        try:
            with self.engine.begin() as c:
                c.execute(insert(users).values(user_id=user_id, username=username,
                                               password_hash=hash_password(password), role=role))
        except IntegrityError as e:
            raise UserExistsError(f"user {username!r} already exists") from e
        return user_id

    def set_password(self, username: str, password: str) -> bool:
        _check("viewer", password)
        with self.engine.begin() as c:
            n = c.execute(update(users).where(users.c.username == username)
                          .values(password_hash=hash_password(password))).rowcount
        return n == 1

    def set_role(self, username: str, role: str) -> bool:
        _check(role)
        with self.engine.begin() as c:
            return c.execute(update(users).where(users.c.username == username).values(role=role)).rowcount == 1

    def list_users(self) -> list[dict[str, Any]]:
        """Usernames and roles only; hashes never leave the store through this method."""
        with self.engine.connect() as c:
            rows = c.execute(select(users.c.user_id, users.c.username, users.c.role).order_by(users.c.username))
            return [dict(r._mapping) for r in rows]

    def seed_admin(self, username: str, password: str) -> bool:
        """Create the admin if missing. Returns True when a user was created. Never resets a password."""
        if self.get(username) is not None:
            return False
        try:
            self.add(username, password, "admin")
        except UserExistsError:   # another replica seeded it first
            return False
        return True


def sync_dsn(s: Settings) -> str:
    return (f"postgresql+psycopg://{s.postgres_user}:{s.postgres_password}"
            f"@{s.postgres_host}:{s.postgres_port}/{s.postgres_db}")


def dev_user_store() -> InMemoryUserStore:
    """Local-dev users admin/analyst/viewer, all with RISKAURA_DEV_PASSWORD (default riskaura-dev).

    RISKAURA_<ROLE>_PASSWORD overrides one role (e.g. a shareable viewer password on a public demo).
    """
    pw = os.environ.get("RISKAURA_DEV_PASSWORD", "riskaura-dev")
    store = InMemoryUserStore()
    for name, role in (("admin", "admin"), ("analyst", "analyst"), ("viewer", "viewer")):
        store.add(name, os.environ.get(f"RISKAURA_{role.upper()}_PASSWORD") or pw, role)
    return store


def default_user_store(settings: Settings | None = None, engine: Engine | str | None = None) -> UserStore:
    s = settings or get_settings()
    if s.users_backend == "dev":
        return dev_user_store()
    if s.users_backend != "db":
        raise ValueError(f"USERS_BACKEND must be 'db' or 'dev', not {s.users_backend!r}")
    store = SqlUserStore(engine or sync_dsn(s))
    if s.admin_password:
        store.seed_admin(s.admin_username, s.admin_password)
    return store
