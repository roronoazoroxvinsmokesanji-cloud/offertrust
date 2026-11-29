"""
app/database.py
---------------
Database engine, session management, and base model setup for OfferTrust.
Uses SQLite with SQLAlchemy 2.x for type-safe, parameterized queries.
"""

import os
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DB_PATH: str = os.getenv("DATABASE_URL", "sqlite:///./offertrust.db")

# Resolve relative sqlite path to absolute so it's stable regardless of CWD
if DB_PATH.startswith("sqlite:///./"):
    _rel = DB_PATH[len("sqlite:///./"):]
    _abs = Path(__file__).parent.parent / _rel
    DB_PATH = f"sqlite:///{_abs.as_posix()}"

engine = create_engine(
    DB_PATH,
    connect_args={"check_same_thread": False},  # required for SQLite + FastAPI
    echo=False,
)

# Enable WAL mode and foreign-key enforcement for every connection
@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:  # noqa: ANN001
    """Apply SQLite pragmas on each new connection."""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    class_=Session,
)


# ---------------------------------------------------------------------------
# Declarative Base
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a SQLAlchemy session and
    guarantees the session is closed after the request completes.
    """
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables defined in models. Called at application startup."""
    # Import models so SQLAlchemy registers them before create_all
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
