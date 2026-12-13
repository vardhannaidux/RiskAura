import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from services.common.auth import InMemoryUserStore, decode_token, login
from services.common.settings import Settings
from services.common.users import SqlUserStore, UserExistsError, default_user_store, metadata, sync_dsn

PW = "correct-horse-battery"


@pytest.fixture
def engine():
    e = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    metadata.create_all(e)
    return e


def test_add_get_and_login(engine):
    store = SqlUserStore(engine)
    store.add("asha", PW, "analyst")
    pw_hash, role = store.get("asha")
    assert role == "analyst" and pw_hash != PW and pw_hash.startswith("$2")
    assert decode_token(login(store, "asha", PW)).role == "analyst"
    with pytest.raises(HTTPException):
        login(store, "asha", "wrong-password-x")
    with pytest.raises(HTTPException):
        login(store, "nobody", PW)


def test_validation_and_duplicates(engine):
    store = SqlUserStore(engine)
    with pytest.raises(ValueError, match="role"):
        store.add("x", PW, "root")
    with pytest.raises(ValueError, match="at least"):
        store.add("x", "short", "viewer")
    store.add("x", PW, "viewer")
    with pytest.raises(UserExistsError):
        store.add("x", PW, "viewer")


def test_role_and_password_changes(engine):
    store = SqlUserStore(engine)
    store.add("v", PW, "viewer")
    assert store.set_role("v", "admin") and store.get("v")[1] == "admin"
    assert store.set_password("v", "another-long-password")
    assert decode_token(login(store, "v", "another-long-password")).username == "v"
    assert not store.set_role("ghost", "viewer")
    assert [u["username"] for u in store.list_users()] == ["v"]
    assert "password_hash" not in store.list_users()[0]


def test_seed_admin_is_idempotent_and_never_resets(engine):
    store = SqlUserStore(engine)
    assert store.seed_admin("root", PW)
    assert not store.seed_admin("root", "different-password-1")
    assert decode_token(login(store, "root", PW)).role == "admin"


def test_default_store_backends(engine):
    dev = default_user_store(Settings(users_backend="dev"))
    assert isinstance(dev, InMemoryUserStore) and dev.get("analyst")[1] == "analyst"
    db = default_user_store(Settings(users_backend="db", admin_username="boss", admin_password=PW), engine=engine)
    assert isinstance(db, SqlUserStore) and db.get("boss")[1] == "admin"
    assert default_user_store(Settings(users_backend="db"), engine=engine).get("nobody") is None
    with pytest.raises(ValueError):
        default_user_store(Settings(users_backend="ldap"))


def test_sync_dsn_uses_psycopg():
    assert sync_dsn(Settings(postgres_host="db", postgres_port=5433)).startswith("postgresql+psycopg://")


def test_alembic_upgrade_creates_table_and_is_idempotent(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    cols = {c["name"] for c in inspect(create_engine(url)).get_columns("users")}
    assert cols == {"user_id", "username", "password_hash", "role", "created_at"}
    command.downgrade(cfg, "base")
    assert not inspect(create_engine(url)).has_table("users")
    metadata.create_all(create_engine(url))          # table made by init SQL instead of Alembic
    command.upgrade(cfg, "head")                      # must not fail
    SqlUserStore(url).add("after", PW, "viewer")


def test_dev_store_role_password_override(monkeypatch):
    from services.common.users import dev_user_store

    monkeypatch.setenv("RISKAURA_DEV_PASSWORD", "shared-dev-password")
    monkeypatch.setenv("RISKAURA_VIEWER_PASSWORD", "viewer-only-password")
    from services.common.auth import verify_password

    store = dev_user_store()
    viewer_hash, admin_hash = store.get("viewer")[0], store.get("admin")[0]
    assert verify_password("viewer-only-password", viewer_hash)
    assert not verify_password("shared-dev-password", viewer_hash)
    assert verify_password("shared-dev-password", admin_hash)
