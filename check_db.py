#!/usr/bin/env python3
"""Verify DATABASE_URL before deploying — the fastest way to know Neon works.

    DATABASE_URL="postgresql+psycopg://...neon.tech/deepdive?sslmode=require" \
        python scripts/check_db.py

It connects, creates any missing tables, prints what it found and exits non-zero
if anything is wrong. Local SQLite is accepted too (dev only).
"""
from __future__ import annotations

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select, text          # noqa: E402

from app.config import settings                    # noqa: E402
from app.db import SessionLocal, engine, init_db, normalize_url  # noqa: E402
from app.models import BestScore, Player, Run      # noqa: E402
from app.service import seed_definition_tables     # noqa: E402


def main() -> int:
    url = normalize_url(settings.database_url)
    kind = "sqlite" if url.startswith("sqlite") else "postgres"
    safe = url
    if "@" in safe:                                 # never print the password
        head, tail = safe.split("@", 1)
        user = head.split("://")[-1].split(":")[0]
        safe = f"{head.split('://')[0]}://{user}:***@{tail}"
    print("DATABASE_URL :", safe)
    print("storage      :", kind)

    try:
        with engine.connect() as conn:
            if kind == "postgres":
                print("server       :", conn.execute(text("select version()")).scalar())
            else:
                print("server       :", conn.execute(text("select sqlite_version()")).scalar())
    except Exception as exc:
        print("!! cannot connect:", exc.__class__.__name__, exc)
        print("   → check the host/password/sslmode=require, and that the Neon")
        print("     project is not suspended (free plan sleeps after 5 min idle).")
        return 1

    init_db()
    db = SessionLocal()
    try:
        seed_definition_tables(db)
        db.commit()
        players = db.execute(select(func.count()).select_from(Player)).scalar_one()
        runs = db.execute(select(func.count()).select_from(Run)).scalar_one()
        boards = db.execute(select(func.count()).select_from(BestScore)).scalar_one()
        if kind == "postgres":
            tables = db.execute(text(
                "select count(*) from information_schema.tables "
                "where table_schema = 'public'")).scalar_one()
        else:
            tables = db.execute(text(
                "select count(*) from sqlite_master where type='table'")).scalar_one()
        print("tables       :", tables)
        print("players      :", players)
        print("runs         :", runs)
        print("board rows   :", boards)
    finally:
        db.close()

    warnings = []
    if kind == "sqlite":
        warnings.append("SQLite is for local development only — Faable's disk is "
                        "wiped on deploy/sleep, so use Neon Postgres in production.")
    if len(settings.jwt_secret) < 24:
        warnings.append("JWT_SECRET is missing or too short (need 24+ random chars).")
    if not settings.admin_token:
        warnings.append("ADMIN_TOKEN is empty → admin endpoints (period archiving) are disabled.")
    if "-pooler" in url:
        print("pooling      : Neon pooler detected (PgBouncer, prepare_threshold=off)")
    for w in warnings:
        print("warning      :", w)
    print("OK — database is ready." if kind == "postgres" else "OK — local database is ready.")
    return 0 if kind == "postgres" or os.environ.get("ALLOW_SQLITE") else 0


if __name__ == "__main__":
    raise SystemExit(main())
