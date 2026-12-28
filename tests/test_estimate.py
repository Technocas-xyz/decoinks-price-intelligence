"""is_estimate: DB column (SQLite), API flags (/matrix, /api/order-compare), UI "~" (dono pages + Excel)."""
import json
import shutil
import subprocess
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app import api, db
from app.db import Base, CompetitorPriceHistory as P

UTC = timezone.utc
AT = datetime(2026, 2, 1, tzinfo=UTC)
NODE = shutil.which("node")
ORDER = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
DASH = (api.STATIC / "index.html").read_text(encoding="utf-8-sig")


def columns(engine):
    return {c["name"] for c in inspect(engine).get_columns("competitor_price_history")}


def test_is_estimate_column_created_on_sqlite(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}", future=True)
    Base.metadata.create_all(engine)
    assert "is_estimate" in columns(engine)
    with sessionmaker(engine)() as s:
        s.add(P(competitor_id="C", brand="B", style_no="1", color="White", size="M", quantity=1, price=Decimal("1.00"), scraped_at=AT))
        s.commit()
        assert s.query(P).one().is_estimate is False                 # default false


def test_init_db_adds_column_to_existing_sqlite_table(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}", future=True)
    with engine.begin() as conn:                                      # purani table: is_estimate nahi
        conn.exec_driver_sql("CREATE TABLE competitor_price_history (id INTEGER PRIMARY KEY, competitor_id VARCHAR(50) NOT NULL, "
                             "brand VARCHAR(100) NOT NULL, style_no VARCHAR(100) NOT NULL, color VARCHAR(100) NOT NULL, "
                             "size VARCHAR(30) NOT NULL, quantity INTEGER NOT NULL, price NUMERIC(12,2) NOT NULL, "
                             "scraped_at DATETIME NOT NULL, product_url TEXT)")
        conn.exec_driver_sql("INSERT INTO competitor_price_history VALUES (1,'C','B','1','White','M',1,2.5,'2026-01-01 00:00:00',NULL)")
    assert "is_estimate" not in columns(engine)
    monkeypatch.setattr(db, "engine", engine)
    db.init_db()
    db.init_db()                                                      # dobara chalane pe error nahi
    assert "is_estimate" in columns(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT is_estimate FROM competitor_price_history")).scalar() in (0, False)   # purani row = exact


def test_pg_schema_has_is_estimate():
    assert "is_estimate" in db.PG_COLUMNS and "is_estimate" in db.schema_statements()[0]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'est.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = [P(competitor_id="COMP004", brand="Gildan", style_no="5000", color="Black", size="M", quantity=q, price=Decimal(pr),
              scraped_at=AT, product_url="u", is_estimate=est)
            for q, pr, est in ((1, "9.88", True), (12, "9.50", True))]
    rows.append(P(competitor_id="COMP001", brand="Gildan", style_no="5000", color="Black", size="M", quantity=1,
                  price=Decimal("3.00"), scraped_at=AT, product_url="u"))
    with sessionmaker(engine)() as s:
        s.add_all(rows)
        s.commit()
    return TestClient(api.app)


def test_matrix_returns_estimate_flags_and_old_fields(client):
    d = client.get("/matrix", params={"brand": "Gildan", "style_no": "5000", "color": "Black", "size": "M",
                                      "competitors": "COMP001,COMP004", "quantities": "1,12"}).json()
    assert [[float(x) for x in r["prices"]] for r in d["rows"]] == [[3.0, 9.88], [3.0, 9.5]]       # purane fields wahi
    assert [r["estimates"] for r in d["rows"]] == [[False, True], [False, True]]
    assert set(d) >= {"brand", "style_no", "color", "size", "competitors", "rows", "latest_scraped_at"}


def test_order_compare_returns_estimate_flag(client):
    body = {"competitors": ["COMP001", "COMP004"], "items": [{"brand": "Gildan", "style": "5000", "color": "Black", "size": "M", "qty": 24}]}
    prices = client.post("/api/order-compare", json=body).json()["lines"][0]["prices"]
    assert prices["COMP004"]["estimate"] is True and prices["COMP004"]["unit_price"] == 9.5 and prices["COMP004"]["tier_qty"] == 12
    assert prices["COMP001"]["estimate"] is False and prices["COMP001"]["unit_price"] == 3.0


def test_order_page_shows_tilde_and_notes():
    assert 'const tilde = p => p && p.estimate ? "~" : "";' in ORDER
    assert "${tilde(p)}${money(p.unit_price)}" in ORDER and ".cmp td.est{font-style:italic" in ORDER
    assert 'unit = "~" + p.unit_price.toFixed(2)' in ORDER                                  # Excel
    assert "Jiffy: cart-total % discount, capped per product (jiffy.com/shipping)." in ORDER


def test_bulk_page_shows_tilde_and_notes():
    assert "${c.est ? '~' : ''}$${c.price.toFixed(2)}" in DASH and ".est{font-style:italic" in DASH
    assert "(c.est ? '~' : '') + c.price.toFixed(2)" in DASH                               # Excel / CSV
    assert "Jiffy: cart-total % discount, capped per product (jiffy.com/shipping)." in DASH


@pytest.mark.skipif(not NODE, reason="node nahi mila")
def test_bulk_model_marks_estimate_and_keeps_it_in_lowest():
    block = DASH[DASH.index("/* BULK-LOGIC-START"):DASH.index("/* BULK-LOGIC-END */")]
    d = {"competitors": [{"id": "COMP001", "name": "A"}, {"id": "COMP004", "name": "Jiffy"}],
         "rows": [{"quantity": 1, "prices": ["3.00", "2.50"], "estimates": [False, True]}]}
    out = subprocess.run([NODE, "-e", block + f"\nconsole.log(JSON.stringify(buildModel({json.dumps(d)})));"],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    cells = json.loads(out.stdout)["rows"][0]["cells"]
    assert [c["est"] for c in cells] == [False, True]
    assert [c["low"] for c in cells] == [False, True]                      # estimate bhi lowest ginta hai
