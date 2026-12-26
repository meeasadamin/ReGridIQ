"""Connect to the database: a SQLite file on your machine, PostgreSQL when deployed."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from regridiq.config import get_settings
from regridiq.db.models import Base


def normalise_url(url: str) -> str:
    """Use the psycopg 3 driver for PostgreSQL (hosts such as Neon hand out postgres://...)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def make_engine(url: str) -> Engine:
    """Connect, and create the tables if they are missing."""
    url = normalise_url(url)
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    return engine


@lru_cache(maxsize=1)
def default_engine() -> Engine:
    """The engine for the configured database, made once per process."""
    return make_engine(get_settings().resolved_database_url)


def get_session() -> Iterator[Session]:
    """One session per API request (a FastAPI dependency)."""
    with Session(default_engine()) as session:
        yield session
