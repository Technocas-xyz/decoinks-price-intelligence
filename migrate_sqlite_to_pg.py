r"""
pip.db (SQLite) -> PostgreSQL. competitor_price_history ki saari rows batches mein copy hoti hain.
Jo row Postgres mein pehle se hai (uq_snapshot) wo skip: script dobara chalana safe hai.
SQLite file sirf read-only khulti hai. Aakhir mein competitor + brand ke row counts dono DB ke print hote hain.

Run (PowerShell):
    $env:DATABASE_URL = "postgresql+psycopg://user:pass@host:5432/pip"
    python migrate_sqlite_to_pg.py            # ya: python migrate_sqlite_to_pg.py D:\path\to\pip.db

scrape_runs (operations log, pricing data nahi) copy nahi hota; id nayi Postgres BIGSERIAL se aati hai.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from app.config import ROOT
from app.db import CompetitorPriceHistory as P, engine, init_db

BATCH = 5000
COLUMNS = ["competitor_id", "brand", "style_no", "color", "size", "quantity", "price", "scraped_at", "product_url"]
COUNT_SQL = "SELECT competitor_id, brand, COUNT(*) FROM competitor_price_history GROUP BY competitor_id, brand"


def to_utc(value):
    """
    SQLite ka scraped_at ('2026-12-18 17:03:42.263143') -> timezone-aware UTC datetime.
    SQLAlchemy SQLite mein timezone hata ke UTC wall time likhta hai (app now() UTC hai), isliye naive = UTC.
    """
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def to_row(record):
    """SQLite ki ek row (COLUMNS order) -> Postgres insert dict (price Decimal 2 digits, scraped_at UTC)."""
    row = dict(zip(COLUMNS, record))
    row["quantity"] = int(row["quantity"])
    row["price"] = Decimal(str(row["price"])).quantize(Decimal("0.01"))
    row["scraped_at"] = to_utc(row["scraped_at"])
    return row


def copy_rows(src):
    """SQLite se batches mein padh ke Postgres mein daalo (har batch alag transaction). Padhi gayi rows return."""
    cur = src.execute(f"SELECT {', '.join(COLUMNS)} FROM competitor_price_history ORDER BY id")
    stmt = insert(P.__table__).on_conflict_do_nothing(constraint="uq_snapshot")
    done = 0
    while True:
        batch = cur.fetchmany(BATCH)
        if not batch:
            return done
        with engine.begin() as conn:
            conn.execute(stmt, [to_row(r) for r in batch])
        done += len(batch)
        print(f"  {done} rows processed", flush=True)


def counts_sqlite(src):
    """{(competitor_id, brand): rows} SQLite se."""
    return {(c, b): n for c, b, n in src.execute(COUNT_SQL)}


def counts_pg():
    """{(competitor_id, brand): rows} Postgres se."""
    with engine.connect() as conn:
        return {(c, b): n for c, b, n in conn.execute(text(COUNT_SQL))}


def print_counts(a, b):
    """Dono DB ke counts side by side; return True agar Postgres mein kisi group ki rows SQLite se kam hain."""
    print(f"\n{'competitor_id':14}{'brand':18}{'sqlite':>10}{'postgres':>10}  status")
    short = False
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key, 0), b.get(key, 0)
        status = "OK" if x == y else "postgres has more" if y > x else "MISSING IN POSTGRES"
        short = short or y < x
        print(f"{key[0]:14}{key[1]:18}{x:>10}{y:>10}  {status}")
    print(f"{'TOTAL':32}{sum(a.values()):>10}{sum(b.values()):>10}")
    return short


def main():
    if engine.dialect.name != "postgresql":
        sys.exit('DATABASE_URL PostgreSQL ka set karo, e.g. $env:DATABASE_URL = "postgresql+psycopg://user:pass@host:5432/pip"')
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "pip.db"
    if not path.exists():
        sys.exit(f"SQLite file nahi mili: {path}")
    print(f"SQLite     : {path}\nPostgreSQL : {engine.url.render_as_string(hide_password=True)}")
    init_db()                                                  # table schema.sql se, agar nahi hai
    src = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    before = sum(counts_pg().values())
    read = copy_rows(src)
    sqlite_counts, pg_counts = counts_sqlite(src), counts_pg()
    src.close()
    print(f"\nSQLite rows read: {read} | new rows inserted: {sum(pg_counts.values()) - before} "
          f"| already in Postgres (skipped): {read - (sum(pg_counts.values()) - before)}")
    sys.exit(1 if print_counts(sqlite_counts, pg_counts) else 0)


if __name__ == "__main__":
    main()
