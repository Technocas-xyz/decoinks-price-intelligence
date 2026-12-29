"""
Spec: COMPETITOR PRICE INTELLIGENCE — ek hi minimal table.

Har row = ek competitor ka price, ek brand + style + color + size + quantity ke liye,
ek scrape time pe. Har snapshot NAYA row, purane kabhi overwrite nahi.

scrape_runs sirf operations log hai (kaunsi site chali/fail hui) — pricing data nahi.
"""
import re
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, CheckConstraint, DateTime, Integer, Numeric, String,
                        Text, UniqueConstraint, create_engine, false, func, inspect)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import DATABASE_URL, DATABASE_URL_SET, ROOT

engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)   # pre_ping: Postgres ka purana connection toot jaye to retry
Session = sessionmaker(engine, expire_on_commit=False)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class CompetitorPriceHistory(Base):
    __tablename__ = "competitor_price_history"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="qty_positive"),
        CheckConstraint("price >= 0", name="price_non_negative"),
        # Rule 10: same snapshot mein duplicate row nahi
        UniqueConstraint("competitor_id", "brand", "style_no", "color", "size",
                         "quantity", "scraped_at", name="uq_snapshot"),
    )
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    competitor_id: Mapped[str] = mapped_column(String(50), index=True)   # COMP001
    brand: Mapped[str] = mapped_column(String(100))                      # Gildan
    style_no: Mapped[str] = mapped_column(String(100))                   # 5000
    color: Mapped[str] = mapped_column(String(100))                      # Black
    size: Mapped[str] = mapped_column(String(30))                        # 2XL
    quantity: Mapped[int] = mapped_column(Integer)                       # 1, 12, 72...
    price: Mapped[float] = mapped_column(Numeric(12, 2))                 # UNIT price USD
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    product_url: Mapped[str | None] = mapped_column(Text)
    is_estimate: Mapped[bool | None] = mapped_column(Boolean, default=False, server_default=false())   # Jiffy: table se andaza, exact nahi
    category: Mapped[str | None] = mapped_column(Text)                   # T-Shirt / Hoodies / Sweatshirts / Long Sleeve / Tank Tops; NULL = purani row = T-Shirt
    cart_min: Mapped[float | None] = mapped_column(Numeric(12, 2))       # cart-value tier ka cart_min ($150); NULL = qty-1 / quantity tier / purani row


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    competitor_id: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="running")
    rows: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list | None] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UiLayout(Base):
    """Page ka team-default layout (abhi: order page ke columns). page = "order_compare", layout_json = JSON text."""
    __tablename__ = "ui_layouts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    page: Mapped[str] = mapped_column(String(50), unique=True)
    layout_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
# competitor_price_history ke columns jaise schema.sql mein: (data_type, is_nullable, varchar length / numeric 'p,s')
PG_COLUMNS = {
    "id": ("bigint", "NO", None), "competitor_id": ("character varying", "NO", "50"),
    "brand": ("character varying", "NO", "100"), "style_no": ("character varying", "NO", "100"),
    "color": ("character varying", "NO", "100"), "size": ("character varying", "NO", "30"),
    "quantity": ("integer", "NO", None), "price": ("numeric", "NO", "12,2"),
    "scraped_at": ("timestamp with time zone", "NO", None), "product_url": ("text", "YES", None),
    "is_estimate": ("boolean", "YES", None), "cart_min": ("numeric", "YES", "12,2"), "category": ("text", "YES", None),
}


def schema_statements():
    """schema.sql ke statements (comment lines hata ke ';' pe split)."""
    text = (ROOT / "schema.sql").read_text(encoding="utf-8-sig")
    body = "\n".join(l for l in text.splitlines() if not l.strip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def pg_schema_problems(conn):
    """Postgres pe competitor_price_history schema.sql se alag hai? Farq ki list (khaali = theek)."""
    cols = {r[0]: r[1:] for r in conn.exec_driver_sql(
        "SELECT column_name, data_type, is_nullable, character_maximum_length, numeric_precision, numeric_scale, "
        "column_default FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'competitor_price_history'")}
    problems = []
    for name, (dtype, nullable, detail) in PG_COLUMNS.items():
        got = cols.get(name)
        if got is None:
            problems.append(f"column {name} missing")
            continue
        got_detail = str(got[2]) if got[0] == "character varying" else f"{got[3]},{got[4]}" if got[0] == "numeric" else None
        if (got[0], got[1], got_detail) != (dtype, nullable, detail):
            problems.append(f"column {name}: {got[0]} {got[1]} {got_detail}, expected {dtype} {nullable} {detail}")
    if "id" in cols and not str(cols["id"][5] or "").startswith("nextval"):
        problems.append("column id has no BIGSERIAL default")
    if "scraped_at" in cols and "now()" not in str(cols["scraped_at"][5] or "").lower():
        problems.append("column scraped_at has no DEFAULT NOW()")
    cons = list(conn.exec_driver_sql(
        "SELECT conname, contype FROM pg_constraint WHERE conrelid = to_regclass('competitor_price_history')"))
    if ("uq_snapshot", "u") not in {(n, t) for n, t in cons}:
        problems.append("unique constraint uq_snapshot missing")
    if sum(1 for _, t in cons if t == "c") != 2:
        problems.append("expected 2 CHECK constraints (quantity > 0, price >= 0)")
    return problems


def db_label(url, url_set=True):
    """
    Log line ke liye DB ka naam, password KABHI nahi: 'DB: postgresql (localhost/pip)' ya
    'DB: SQLite pip.db (DATABASE_URL not set)'. url_set = DATABASE_URL env / .env mein diya gaya tha?
    """
    u = make_url(url)
    if u.get_backend_name() == "sqlite":
        name = re.split(r"[\\/]", u.database or ":memory:")[-1]
        return f"DB: SQLite {name}" + ("" if url_set else " (DATABASE_URL not set)")
    return f"DB: {u.get_backend_name()} ({u.host or 'local'}/{u.database})"


def describe_db():
    """Abhi use ho rahe DB ka label (db_label)."""
    return db_label(DATABASE_URL, DATABASE_URL_SET)


def init_db():
    """
    SQLite: create_all. Postgres: pehle schema.sql (BIGSERIAL, NUMERIC(12,2), TIMESTAMPTZ, uq_snapshot, CHECKs,
    indexes; IF NOT EXISTS), phir verify (table pehle se alag bani ho to RuntimeError), phir baaki tables (scrape_runs).
    """
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for stmt in schema_statements():
                conn.exec_driver_sql(stmt)
            conn.exec_driver_sql("ALTER TABLE competitor_price_history ADD COLUMN IF NOT EXISTS is_estimate BOOLEAN DEFAULT FALSE")   # purani table
            conn.exec_driver_sql("ALTER TABLE competitor_price_history ADD COLUMN IF NOT EXISTS cart_min NUMERIC(12,2)")
            had_category = conn.exec_driver_sql(
                "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
                "AND table_name = 'competitor_price_history' AND column_name = 'category'").first()
            conn.exec_driver_sql("ALTER TABLE competitor_price_history ADD COLUMN IF NOT EXISTS category TEXT")
            if not had_category:                                  # purani table: ab tak sab T-shirts the
                conn.exec_driver_sql("UPDATE competitor_price_history SET category = 'T-Shirt' WHERE category IS NULL")
            problems = pg_schema_problems(conn)
        if problems:
            raise RuntimeError("PostgreSQL competitor_price_history schema.sql se match nahi karti: " + "; ".join(problems))
    Base.metadata.create_all(engine)       # existing tables skip hote hain
    if engine.dialect.name == "sqlite":    # purani SQLite table mein is_estimate nahi: ALTER
        have = {c["name"] for c in inspect(engine).get_columns("competitor_price_history")}
        for name, ddl in (("is_estimate", "BOOLEAN DEFAULT 0"), ("cart_min", "NUMERIC(12,2)"), ("category", "TEXT")):
            if name not in have:
                with engine.begin() as conn:
                    conn.exec_driver_sql(f"ALTER TABLE competitor_price_history ADD COLUMN {name} {ddl}")
                    if name == "category":                        # purani table: ab tak sab T-shirts the
                        conn.exec_driver_sql("UPDATE competitor_price_history SET category = 'T-Shirt' WHERE category IS NULL")
