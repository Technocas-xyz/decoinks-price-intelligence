"""
PostgreSQL support: DATABASE_URL, schema.sql, migration conversions, aur portable report queries.
Asli Postgres yahan nahi chalta: SQL SQLite pe check hota hai (GROUP_CONCAT jaisa SQLite-only SQL nahi hona chahiye).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import migrate_sqlite_to_pg as mig
import style_coverage
from app import config, db

UTC = timezone.utc


def test_database_url_default_and_normalising():
    assert config.database_url(None).startswith("sqlite:///") and config.database_url("").endswith("pip.db")
    assert config.database_url("  ").endswith("pip.db")                                       # khaali env var
    assert config.database_url("postgresql+psycopg://u:p@h:5432/pip") == "postgresql+psycopg://u:p@h:5432/pip"
    assert config.database_url("postgresql://u:p@h:5432/pip") == "postgresql+psycopg://u:p@h:5432/pip"
    assert config.database_url("postgres://u:p@h/pip") == "postgresql+psycopg://u:p@h/pip"     # Heroku / Railway style
    assert config.database_url("sqlite:///other.db") == "sqlite:///other.db"


def test_schema_sql_statements():
    stmts = db.schema_statements()
    assert len(stmts) == 3 and all(s.startswith("CREATE") for s in stmts)                      # table + 2 index
    assert not any("--" in s for s in stmts)                                                    # comments / example query nahi
    table = stmts[0]
    for part in ("BIGSERIAL PRIMARY KEY", "NUMERIC(12,2)", "TIMESTAMPTZ", "CONSTRAINT uq_snapshot UNIQUE",
                 "CHECK (quantity > 0)", "CHECK (price >= 0)"):
        assert part in table, part
    assert set(db.PG_COLUMNS) == {c.strip().split()[0] for c in table.split("(", 1)[1].split("\n")
                                  if c.strip() and c.strip().split()[0] in db.PG_COLUMNS}      # har column ka expected type


def test_migration_conversions():
    dt = mig.to_utc("2026-12-18 17:03:42.263143")                                               # SQLite naive string = UTC
    assert dt == datetime(2026, 12, 18, 17, 3, 42, 263143, tzinfo=UTC) and dt.utcoffset() == timedelta(0)
    aware = datetime(2026, 1, 1, 5, 0, tzinfo=timezone(timedelta(hours=5)))
    assert mig.to_utc(aware) == datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    row = mig.to_row(("COMP001", "Gildan", "5000", "Black", "XL", "12", 3.6600000000000001, "2026-12-18 17:03:42.263143", None))
    assert row["price"] == Decimal("3.66") and row["quantity"] == 12 and row["product_url"] is None
    assert row["scraped_at"].tzinfo is not None and list(row) == mig.COLUMNS
    assert mig.to_row(("C", "B", "S", "W", "M", 1, "4.5", "2026-01-01 00:00:00", "u"))["price"] == Decimal("4.50")


@pytest.fixture
def con(tmp_path):
    """Temp SQLite DB (same models) jisme do snapshots: purana + naya; do brands, do competitors."""
    engine = create_engine(f"sqlite:///{tmp_path / 't.db'}", future=True)
    db.Base.metadata.create_all(engine)
    old, new = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)

    def row(cid, brand, style, at, price="5.00"):
        return db.CompetitorPriceHistory(competitor_id=cid, brand=brand, style_no=style, color="Black", size="M",
                                         quantity=1, price=Decimal(price), scraped_at=at, product_url="u")

    with Session(engine) as s:
        s.add_all([row("COMP001", "Gildan", "OLDSTYLE", old), row("COMP001", "Gildan", "5000", new),     # purana snapshot nahi
                   row("COMP002", "Gildan", "5000", old), row("COMP002", "Gildan", "5000L", old),
                   row("COMP001", "BELLA+CANVAS", "3001", old)])                                          # apna latest
        s.commit()
    with engine.connect() as connection:
        yield connection


def test_style_coverage_latest_snapshot_only(con):
    assert style_coverage.coverage(con) == [
        ("BELLA+CANVAS", "3001", 1, "COMP001"),
        ("Gildan", "5000", 2, "COMP001,COMP002"),        # COMP001 ka naya + COMP002 ka (uska latest wahi) snapshot
        ("Gildan", "5000L", 1, "COMP002")]                # OLDSTYLE latest nahi: nahi aata


def test_export_latest_rows(con):
    pytest.importorskip("openpyxl")                       # export_excel openpyxl import karta hai
    import export_excel
    rows = export_excel.latest_rows(con)
    assert sorted((r["cid"], r["brand"], r["style"]) for r in rows) == [
        ("COMP001", "BELLA+CANVAS", "3001"), ("COMP001", "Gildan", "5000"),
        ("COMP002", "Gildan", "5000"), ("COMP002", "Gildan", "5000L")]
    assert float(rows[0]["price"]) == 5.0 and set(rows[0]) == {"cid", "brand", "style", "color", "size", "qty", "price", "at", "url", "category"}


def test_db_label_never_shows_password():
    assert db.db_label("postgresql+psycopg://pip:s3cret@localhost:5432/pip") == "DB: postgresql (localhost/pip)"
    assert db.db_label("postgresql+psycopg://pip:s3cret@db.example.com/pip") == "DB: postgresql (db.example.com/pip)"
    for url in ("postgresql+psycopg://pip:s3cret@localhost:5432/pip", "sqlite:///pip.db"):
        assert "s3cret" not in db.db_label(url) and "pip:" not in db.db_label(url)
    assert db.db_label(config.database_url(None), url_set=False) == "DB: SQLite pip.db (DATABASE_URL not set)"
    assert db.db_label("sqlite:///D:\\Pricing_Comp\\pip.db", url_set=False) == "DB: SQLite pip.db (DATABASE_URL not set)"
    assert db.db_label("sqlite:///other.db", url_set=True) == "DB: SQLite other.db"


def test_env_file_loaded_before_database_url_is_read():
    from pathlib import Path
    src = (Path(config.__file__)).read_text(encoding="utf-8-sig")
    assert "load_dotenv(ROOT / \".env\")" in src                       # override=False (default): asli env jeetta hai
    assert src.index("load_dotenv(") < src.index("DATABASE_URL = database_url(")
    assert "override=True" not in src
    gitignore = (Path(config.ROOT) / ".gitignore").read_text(encoding="utf-8-sig").split()
    assert ".env" in gitignore and ".env.example" not in gitignore      # .env ignored, example commit hota hai
    example = (Path(config.ROOT) / ".env.example").read_text(encoding="utf-8-sig")
    assert "change-me" in example and "DATABASE_URL=" in example


def test_no_sqlite_only_sql_left():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for name in ("style_coverage.py", "export_excel.py", "app/api.py", "app/pipeline.py", "last_errors.py"):
        src = (root / name).read_text(encoding="utf-8-sig").lower()
        for banned in ("sqlite3", "group_concat", "pragma", "julianday", "strftime"):
            assert banned not in src, f"{name}: {banned}"
