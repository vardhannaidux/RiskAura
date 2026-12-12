"""Alembic environment: sync engine, URL from settings unless `-x url=...` is given."""
from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from services.common.settings import get_settings
from services.common.users import sync_dsn

url = context.get_x_argument(as_dictionary=True).get("url") or context.config.get_main_option("sqlalchemy.url") \
    or sync_dsn(get_settings())

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url).connect() as conn:
        context.configure(connection=conn)
        with context.begin_transaction():
            context.run_migrations()
