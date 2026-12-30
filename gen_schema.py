"""Print the DDL for a target dialect (used to verify the PostgreSQL path).

    python scripts/gen_schema.py postgresql > docs/schema_postgres.sql
    python scripts/gen_schema.py sqlite     > docs/schema_sqlite.sql
"""
import pathlib
import sys

from sqlalchemy.schema import CreateIndex, CreateTable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.models import Base  # noqa: E402

dialect = sys.argv[1] if len(sys.argv) > 1 else "postgresql"
engine_dialect = Base.metadata.bind = None
from sqlalchemy.dialects import postgresql, sqlite  # noqa: E402

d = {"postgresql": postgresql.dialect(), "sqlite": sqlite.dialect()}[dialect]

for table in Base.metadata.sorted_tables:
    print(str(CreateTable(table).compile(dialect=d)).strip() + ";")
    for idx in table.indexes:
        print(str(CreateIndex(idx).compile(dialect=d)).strip() + ";")
