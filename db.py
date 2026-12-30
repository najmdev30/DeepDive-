"""Engine, session helper and one-time schema creation.

Works with two very different deployments:

* Local dev / the test suite → SQLite file (`sqlite:///./deepdive.db`).
* Production on Faable → a network Postgres such as Neon's free tier.
  Faable's filesystem is ephemeral, so a SQLite file there loses everything on
  the next deploy or sleep-wake. `/health` warns when that is the case.

Neon notes that matter here:
  * the pooled host ends in `-pooler` and runs PgBouncer in transaction mode,
    which does not allow SQL-level prepared statements → we turn psycopg's
    automatic preparation off for pooled URLs,
  * compute scales to zero after 5 idle minutes → `pool_pre_ping` + a short
    `pool_recycle` keep the first request after a pause from failing,
  * `sslmode=require` (or verify-full) is mandatory; it is part of the URL.
"""
from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from .config import settings
from .models import Base


def normalize_url(raw: str) -> str:
    """Accept what Neon/Vercel/Heroku hand out and make SQLAlchemy happy."""
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("postgresql+psycopg2://"):
        url = "postgresql+psycopg://" + url[len("postgresql+psycopg2://"):]
    return url


_url = normalize_url(settings.database_url)
_is_sqlite = _url.startswith("sqlite")

_kwargs: dict = {"echo": settings.sql_echo, "pool_pre_ping": True}
if _is_sqlite:
    _kwargs["connect_args"] = {"check_same_thread": False}
else:
    # small, honest pool for a 0.5 vCPU / 512 MB free instance
    _kwargs.update({
        "pool_size": 5,
        "max_overflow": 5,
        "pool_recycle": 300,
        "pool_timeout": 15,
        "connect_args": {"connect_timeout": 10},
    })
    try:
        parsed = make_url(_url)
        pooled = "-pooler" in (parsed.host or "")
        if pooled and parsed.drivername.endswith("+psycopg"):
            # PgBouncer (transaction mode) can't keep SQL-level prepared
            # statements between transactions. Protocol-level ones are fine,
            # but disabling automatic preparation removes every doubt.
            _kwargs["connect_args"]["prepare_threshold"] = None
            _kwargs["pool_size"] = 3
            _kwargs["max_overflow"] = 3
    except Exception:                                  # pragma: no cover - infra
        pass

engine = create_engine(_url, **_kwargs)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _rec):        # pragma: no cover - infra
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_db():
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
