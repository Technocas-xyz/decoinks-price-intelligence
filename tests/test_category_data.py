"""Phase 12: category column (SQLite ALTER + backfill), API category filter + latest snapshot per category, S&S import categories."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

import import_ss_excel as imp
from app import api, config, db
from app.db import Base, CompetitorPriceHistory as P

from .test_import_ss_excel import EXPORTED, SKUS, STYLES, build_xlsx

UTC = timezone.utc
JAN, FEB = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
ALL = config.categories()


# ---------- DB ----------
def test_category_column_added_and_old_rows_become_t_shirt(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}", future=True)
    with engine.begin() as conn:                                      # purani table: category nahi
        conn.exec_driver_sql("CREATE TABLE competitor_price_history (id INTEGER PRIMARY KEY, competitor_id VARCHAR(50) NOT NULL, "
                             "brand VARCHAR(100) NOT NULL, style_no VARCHAR(100) NOT NULL, color VARCHAR(100) NOT NULL, "
                             "size VARCHAR(30) NOT NULL, quantity INTEGER NOT NULL, price NUMERIC(12,2) NOT NULL, "
                             "scraped_at DATETIME NOT NULL, product_url TEXT)")
        conn.exec_driver_sql("INSERT INTO competitor_price_history VALUES (1,'C','B','1','White','M',1,2.5,'2026-01-01 00:00:00',NULL)")
    monkeypatch.setattr(db, "engine", engine)
    db.init_db()
    assert "category" in {c["name"] for c in inspect(engine).get_columns("competitor_price_history")}
    with engine.begin() as conn:
        assert conn.execute(text("SELECT category FROM competitor_price_history")).scalar() == "T-Shirt"
        conn.exec_driver_sql("UPDATE competitor_price_history SET category = 'Hoodies'")
    db.init_db()                                                      # dobara: backfill sirf column add hone par, Hoodies wahi
    with engine.begin() as conn:
        assert conn.execute(text("SELECT category FROM competitor_price_history")).scalar() == "Hoodies"


def test_pg_schema_has_category():
    assert db.PG_COLUMNS["category"] == ("text", "YES", None) and "category      TEXT" in db.schema_statements()[0]


# ---------- API ----------
@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Gildan: 5000 (T-Shirt, Jan), 3000 (category NULL = purani row, Jan), 18500 Hoodies (Feb: alag, naya run)."""
    engine = create_engine(f"sqlite:///{tmp_path / 'cat.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = []

    def add(style, category, at, price, color="White", size="M"):
        rows.append(P(competitor_id="COMP004", brand="Gildan", style_no=style, color=color, size=size, quantity=1,
                      price=Decimal(price), scraped_at=at, product_url="u", category=category))
    add("5000", "T-Shirt", JAN, "2.50")
    add("3000", None, JAN, "3.00")
    add("18500", "Hoodies", FEB, "9.00")
    add("18500", "Hoodies", FEB, "9.50", color="Black", size="XL")
    with sessionmaker(engine)() as s:
        s.add_all(rows)
        s.commit()
    return TestClient(api.app)


def test_catalog_filters_by_category_and_response_shape_same(client):
    assert set(client.get("/api/catalog").json()) == {"competitors", "brands"}
    assert client.get("/api/catalog", params={"category": "Hoodies"}).json()["brands"] == ["Gildan"]
    assert client.get("/api/catalog", params={"category": "Tank Tops"}).json()["brands"] == []
    assert client.get("/api/catalog/styles", params={"brand": "Gildan"}).json() == ["3000", "5000", "18500"]
    assert client.get("/api/catalog/styles", params={"brand": "Gildan", "category": "T-Shirt"}).json() == ["3000", "5000"]   # NULL = T-Shirt
    assert client.get("/api/catalog/styles", params={"brand": "Gildan", "category": "Hoodies"}).json() == ["18500"]
    v = client.get("/api/catalog/variants", params={"brand": "Gildan", "style": "18500", "category": "Hoodies"}).json()
    assert v == {"colors": ["Black", "White"], "sizes": ["M", "XL"]}
    assert client.get("/api/catalog/variants", params={"brand": "Gildan", "style": "18500", "category": "T-Shirt"}).json() == {"colors": [], "sizes": []}


def test_latest_snapshot_is_per_category_hoodie_run_does_not_hide_t_shirts(client):
    d = client.get("/matrix", params={"brand": "Gildan", "style_no": "5000", "color": "White", "size": "M",
                                      "competitors": "COMP004", "quantities": "1"}).json()
    assert [float(r["prices"][0]) for r in d["rows"]] == [2.5]                              # Feb Hoodies run ke baad bhi
    d = client.get("/matrix", params={"brand": "Gildan", "style_no": "3000", "color": "White", "size": "M",
                                      "competitors": "COMP004", "quantities": "1"}).json()
    assert [float(r["prices"][0]) for r in d["rows"]] == [3.0]                              # purani (NULL) row bhi
    body = {"competitors": ["COMP004"], "items": [{"brand": "Gildan", "style": "18500", "color": "Black", "size": "XL", "qty": 1}]}
    assert client.post("/api/order-compare", json=body).json()["lines"][0]["prices"]["COMP004"]["unit_price"] == 9.5


def test_options_category_filter_and_categories_list(client):
    o = client.get("/options", params={"category": "Hoodies"}).json()
    assert o["brands"] == ["Gildan"] and o["styles"] == ["18500"] and o["colors"] == ["Black", "White"]
    assert o["categories"] == ["T-Shirt", "Hoodies"]                                       # DB mein jo hain, config order
    t = client.get("/options", params={"brand": "Gildan", "category": "T-Shirt"}).json()
    assert t["styles"] == ["3000", "5000"] and t["sizes"] == ["M"]
    assert client.get("/options", params={"brand": "Gildan", "style": "18500", "category": "Hoodies"}).json()["sizes"] == ["M", "XL"]


# ---------- S&S import ----------
@pytest.fixture()
def ss_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'imp.db'}", future=True)
    monkeypatch.setattr(imp, "engine", engine)
    monkeypatch.setattr(imp, "Session", sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(imp, "init_db", lambda: Base.metadata.create_all(engine))
    return sessionmaker(engine, expire_on_commit=False)


def categories_by_style(factory):
    with factory() as s:
        return {(r.competitor_id, r.style_no): r.category for r in s.scalars(select(P)) if r.brand == "Gildan"}


def test_ss_import_all_categories(ss_db, tmp_path):
    res = imp.import_file(build_xlsx(tmp_path / "ss.xlsx"), EXPORTED, wanted=tuple(ALL))
    got = categories_by_style(ss_db)
    for comp in ("COMP009", "COMP010"):                                                      # list price + our cost dono mein category
        assert got[(comp, "5000")] == "T-Shirt" and got[(comp, "67400")] == "Long Sleeve"
        assert got[(comp, "18500")] == "Hoodies" and got[(comp, "64200")] == "Tank Tops"
    assert ("COMP009", "75500") not in got                                                    # hooded t-shirt: skip
    assert got[("COMP009", "9999")] == "T-Shirt" and dict(res["stats"]["unmatched_styles"]) == {}      # S&S code = known style
    assert res["stats"]["rows_by_category"]["Hoodies"] >= 2 and res["stats"]["not_tshirt"] == 1          # sirf 75500


def test_ss_import_single_category_and_default_unchanged(ss_db, tmp_path):
    xlsx = build_xlsx(tmp_path / "ss.xlsx")
    imp.import_file(xlsx, EXPORTED, wanted=("Hoodies",))
    assert set(categories_by_style(ss_db).values()) == {"Hoodies"}
    assert {k[1] for k in categories_by_style(ss_db)} == {"18500"}
    with ss_db() as s:
        s.execute(text("DELETE FROM competitor_price_history"))
        s.commit()
    res = imp.import_file(xlsx, EXPORTED)                                                     # default: purana (T-Shirt + Long Sleeve)
    assert set(categories_by_style(ss_db).values()) == {"T-Shirt", "Long Sleeve"} and res["stats"]["not_tshirt"] == 3
    assert imp.style_info("Gildan", "5000", "Unisex Heavy Cotton T-Shirt", {("Gildan", "5000"): "T-Shirts - Core"}) == ("Gildan", True, "5000")


def test_ss_cli_category_flag():
    import subprocess
    import sys
    from pathlib import Path
    out = subprocess.run([sys.executable, "import_ss_excel.py", "--help"], capture_output=True, text=True, timeout=60,
                         cwd=str(Path(__file__).parent.parent))
    assert out.returncode == 0 and "--category" in out.stdout

# ---------- UI ----------
def test_order_page_category_dropdown_filters_brand_and_style_lists():
    html = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    assert 'onchange="onCategory(${i}, this.value)"' in html and "/api/catalog?category=" in html
    assert '"/api/catalog/styles?brand=" + encodeURIComponent(brand) + (category ? "&category=" + encodeURIComponent(category) : "")' in html
    assert 'getJSON("/api/catalog")' in html and "category: it.category" in html               # Excel ke base columns mein category


def test_bulk_page_category_dropdown_before_brand_and_in_csv():
    html = (api.STATIC / "index.html").read_text(encoding="utf-8-sig")
    assert html.index('id="category"') < html.index('id="brand"')                              # Brand se pehle
    assert "new URLSearchParams({ category: $('category').value })" in html and "new URLSearchParams({ brand, category })" in html
    assert "['Category', $('category').value]" in html and "get('/options')" in html
