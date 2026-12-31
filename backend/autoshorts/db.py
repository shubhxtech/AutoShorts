from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache

from pydantic_core import PydanticUndefined
from sqlalchemy import JSON, event
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine

from .config import paths


@lru_cache
def engine():
    db_path = paths().db
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    return eng


def init_db() -> None:
    from . import models  # noqa: F401 - registers tables

    try:
        SQLModel.metadata.create_all(engine())
    except OperationalError as exc:
        # The API and the worker start together: the other process may create a table between our check and ours.
        if "already exists" not in str(exc):
            raise
        SQLModel.metadata.create_all(engine())
    add_missing_columns(engine())
    try:
        os.chmod(paths().db, 0o600)
    except OSError:
        pass
    from . import settings

    settings.repair_shadowed_env()


def add_missing_columns(eng) -> list[str]:
    """Upgrade a database made by an older version: `create_all` makes new tables but never touches existing ones.

    Only ever adds columns, filled with the model's default, so existing rows stay readable. Safe when two
    processes start at once: whoever loses the race finds the column already there."""
    added = []
    with eng.connect() as conn:
        for mapper in SQLModel._sa_registry.mappers:
            table = mapper.local_table
            have = {r[1] for r in conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")')}
            for col in table.columns:
                if not have or col.name in have:
                    continue
                sql = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(eng.dialect)}'
                default = _sql_default(mapper.class_.model_fields[col.name], isinstance(col.type, JSON))
                if default is not None:
                    sql += f" DEFAULT {default}" + ("" if col.nullable else " NOT NULL")
                try:
                    conn.exec_driver_sql(sql)
                    conn.commit()
                    added.append(f"{table.name}.{col.name}")
                except OperationalError as exc:
                    conn.rollback()
                    if "duplicate column" not in str(exc).lower():
                        raise
    return added


def _sql_default(field, is_json: bool) -> str | None:
    """A model field's default as an SQL literal. None (so NULL) when old rows have no honest value, e.g. "now"."""
    value = field.get_default(call_default_factory=True)
    if value is None or value is PydanticUndefined or isinstance(value, datetime):
        return None
    if is_json:
        value = json.dumps(value)
    if isinstance(value, bool | int | float):
        return repr(int(value) if isinstance(value, bool) else value)
    return "'" + str(value).replace("'", "''") + "'"


@contextmanager
def session() -> Iterator[Session]:
    with Session(engine(), expire_on_commit=False) as s:
        yield s


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with Session(engine(), expire_on_commit=False) as s:
        yield s


def save(obj, s: Session | None = None):
    """Add, commit and refresh a single object."""
    if hasattr(obj, "updated_at"):
        from .models import utcnow
        obj.updated_at = utcnow()
    if s is not None:
        s.add(obj)
        s.commit()
        s.refresh(obj)
        return obj
    with session() as s2:
        s2.add(obj)
        s2.commit()
        s2.refresh(obj)
        return obj
