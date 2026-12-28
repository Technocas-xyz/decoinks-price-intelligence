"""
Order page: cart-value sellers (tier_basis: cart_value) ka tier poore order ke cart total se; Blank Apparel per-line quantity tier;
cart_min NULL wali purani rows pe purana per-line behaviour. Temp SQLite DB.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app import api, config, db
from app.db import Base, CompetitorPriceHistory as P
from app.pipeline import rows_for_listing
from app.scrapers.base import ScrapedListing, ScrapedVariant

UTC = timezone.utc
AT = datetime(2026, 2, 1, tzinfo=UTC)
NINJA, BA, JIFFY = "COMP001", "COMP002", "COMP004"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """
    Jiffy (cart_value) Gildan 5000 White: M qty1 2.80 + tiers cart $99 -> 2.79, $150 -> 2.78; XL qty1 2.85, $99 -> 2.84, $150 -> 2.78;
    L qty1 2.90 + sirf $99 -> 2.89 ($150 pe L ka price nahi).
    Blank Apparel (quantity): M 1 -> 4.00, 12 -> 3.61. Ninja (line_value, PURANI rows cart_min NULL): M 1 -> 5.00, 12 -> 4.50.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'ct.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = []

    def add(cid, size, qty, price, cart=None):
        rows.append(P(competitor_id=cid, brand="Gildan", style_no="5000", color="White", size=size, quantity=qty,
                      price=Decimal(price), scraped_at=AT, product_url="u", cart_min=None if cart is None else Decimal(cart)))

    for size, q1, t99, t150 in (("M", "2.80", "2.79", "2.78"), ("XL", "2.85", "2.84", "2.78")):
        add(JIFFY, size, 1, q1)
        add(JIFFY, size, 36, t99, 99)
        add(JIFFY, size, 54, t150, 150)
    add(JIFFY, "L", 1, "2.90")
    add(JIFFY, "L", 35, "2.89", 99)
    add(BA, "M", 1, "4.00")
    add(BA, "M", 12, "3.61")
    add(NINJA, "M", 1, "5.00")
    add(NINJA, "M", 12, "4.50")
    with sessionmaker(engine)() as s:
        s.add_all(rows)
        s.commit()
    return TestClient(api.app)


def compare(client, items, competitors=(JIFFY, BA, NINJA)):
    body = {"competitors": list(competitors),
            "items": [{"brand": "Gildan", "style": "5000", "color": "White", "size": z, "qty": q} for z, q in items]}
    r = client.post("/api/order-compare", json=body)
    assert r.status_code == 200
    return r.json()


def test_settings_tier_basis():
    basis = {c["id"]: c.get("tier_basis") for c in config.competitors(enabled_only=False)}
    assert [basis[i] for i in ("COMP003", "COMP004", "COMP005")] == ["cart_value"] * 3 and basis["COMP001"] == "line_value"      # Ninja: per-line
    assert basis["COMP002"] == "quantity" and basis.get("COMP009") is None and basis.get("COMP010") is None
    assert api.CART_SELLERS == {"COMP003", "COMP004", "COMP005"}


def test_jiffy_m55_plus_xl1_both_lines_get_150_tier(client):
    d = compare(client, [("M", 55), ("XL", 1)])
    m, xl = (ln["prices"][JIFFY] for ln in d["lines"])
    assert m["unit_price"] == 2.78 and xl["unit_price"] == 2.78                      # XL qty 1 hai, phir bhi $150 tier
    assert m["cart_tier"] == 150 and xl["cart_tier"] == 150
    assert d["cart"][JIFFY]["tier"] == 150 and d["cart"][JIFFY]["value"] == pytest.approx(55 * 2.80 + 2.85)


def test_cart_below_every_threshold_uses_qty1(client):
    d = compare(client, [("M", 1), ("XL", 1)])                                        # cart 5.65 < $99
    assert [ln["prices"][JIFFY]["unit_price"] for ln in d["lines"]] == [2.80, 2.85]
    assert d["cart"][JIFFY]["tier"] is None and all(ln["prices"][JIFFY]["cart_tier"] is None for ln in d["lines"])


def test_cart_tier_picks_highest_threshold_not_above_cart(client):
    d = compare(client, [("M", 36)])                                                  # 36 x 2.80 = 100.80 -> $99 tier, $150 nahi
    assert d["lines"][0]["prices"][JIFFY]["unit_price"] == 2.79 and d["cart"][JIFFY]["tier"] == 99


def test_line_without_price_at_chosen_tier_uses_qty1(client):
    d = compare(client, [("M", 55), ("L", 1)])                                        # $150 tier: L ka price nahi -> qty1
    m, l = (ln["prices"][JIFFY] for ln in d["lines"])
    assert m["unit_price"] == 2.78 and l["unit_price"] == 2.90 and l["cart_tier"] is None


def test_blank_apparel_stays_per_line_quantity_tier(client):
    d = compare(client, [("M", 12), ("M", 1)], competitors=(BA, JIFFY))
    a, b = (ln["prices"][BA] for ln in d["lines"])
    assert a["unit_price"] == 3.61 and a["tier_qty"] == 12 and b["unit_price"] == 4.00 and b["tier_qty"] == 1
    assert a["cart_tier"] is None and BA not in d["cart"]


def test_old_rows_without_cart_min_keep_per_line_logic(client):
    d = compare(client, [("M", 12), ("M", 1)], competitors=(NINJA,))                  # Ninja line_value seller, cart_min NULL
    a, b = (ln["prices"][NINJA] for ln in d["lines"])
    assert (a["unit_price"], a["tier_qty"]) == (4.50, 12) and (b["unit_price"], b["tier_qty"]) == (5.00, 1)
    assert a["cart_tier"] is None and NINJA not in d["cart"]                           # Ninja = line_value (cart seller nahi)


def test_old_response_fields_still_there(client):
    d = compare(client, [("M", 1)])
    assert set(d["lines"][0]["prices"][JIFFY]) >= {"unit_price", "tier_qty", "scraped_at", "estimate"}
    assert [c["id"] for c in d["competitors"]] == [JIFFY, BA, NINJA]


# ---------- cart_min save (pipeline) + DB column ----------
def listing(tiers):
    v = ScrapedVariant("1", "White", "M", regular_price="4.00", tiers=tiers)
    return ScrapedListing(source_product_id="x", url="u", title="t", variants=[v], style="202")


def test_pipeline_saves_cart_min_for_cart_value_tiers_not_for_quantity_tiers():
    cart = {"tier_type": "cart_value", "min_value": 99, "unit_price": "3.80"}
    qty = {"tier_type": "quantity", "min_value": 12, "unit_price": "3.60"}
    rows, _ = rows_for_listing({"id": NINJA}, listing([cart, qty]), AT)
    by_qty = {r["quantity"]: r for r in rows}
    assert by_qty[27]["cart_min"] == Decimal("99.00") and by_qty[27]["price"] == Decimal("3.80")      # ceil(99 / 3.80)
    assert "cart_min" not in by_qty[1] and "cart_min" not in by_qty[12]


def test_cart_min_column_created_on_new_and_old_sqlite(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'n.db'}", future=True)
    Base.metadata.create_all(engine)
    assert "cart_min" in {c["name"] for c in inspect(engine).get_columns("competitor_price_history")}
    old = create_engine(f"sqlite:///{tmp_path / 'o.db'}", future=True)
    with old.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE competitor_price_history (id INTEGER PRIMARY KEY, competitor_id VARCHAR(50) NOT NULL, "
                             "brand VARCHAR(100) NOT NULL, style_no VARCHAR(100) NOT NULL, color VARCHAR(100) NOT NULL, "
                             "size VARCHAR(30) NOT NULL, quantity INTEGER NOT NULL, price NUMERIC(12,2) NOT NULL, "
                             "scraped_at DATETIME NOT NULL, product_url TEXT)")
    monkeypatch.setattr(db, "engine", old)
    db.init_db()
    assert {"is_estimate", "cart_min"} <= {c["name"] for c in inspect(old).get_columns("competitor_price_history")}


def test_pg_schema_has_cart_min():
    assert "cart_min" in db.PG_COLUMNS and "cart_min      NUMERIC(12,2)" in db.schema_statements()[0]


def test_order_page_shows_cart_tier_header():
    html = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    assert 'Cart tier: $${Number(t).toLocaleString("en-US")}+' in html
    assert "${esc(def.comp.name.toUpperCase())}${cartTier(def.comp.id)}" in html
    assert "p.tier_qty > 1 && p.cart_tier == null" in html
