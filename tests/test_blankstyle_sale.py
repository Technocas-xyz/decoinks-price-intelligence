"""
Blankstyle (COMP005): sale price (struck + current, jaise 1.90) qty-1 banta hai, tiers min(tier, sale); bulk tier whole cart pe,
sab sizes ko (tier_basis: cart_value). Cart evidence (2026-12-28): G5000 White M x50 + XL x1 -> dono 3.00; XL x50 -> 3.00;
M x10 + L x10 ($63.20) -> 3.16; Black M x1 -> 1.90 (sale), bulk discount nahi. $9.95 shipping unit price mein nahi.
"""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api, config, pipeline
from app.db import Base, CompetitorPriceHistory as P
from app.pipeline import rows_for_listing
from app.scrapers import base, blankstyle

FX = Path(__file__).parent / "fixtures"
URL = "https://www.blankstyle.com/gildan-5000-g500-heavy-weight-cotton-t-shirt"
AT = datetime(2026, 2, 1, tzinfo=timezone.utc)
D = Decimal
BASE_CELL = '<span class="uc-price uc-price">$3.16</span>'          # S-XL row ka Base cell (sample $1.90 alag column hai)


def page():
    return (FX / "blankstyle_page.html").read_text(encoding="utf-8")


def sale_page(current="1.90"):
    """Base cell mein struck $3.16 + current price (sale)."""
    html = page()
    assert BASE_CELL in html
    return html.replace(BASE_CELL, f'<span class="uc-price uc-price"><del>$3.16</del> ${current}</span>', 1)


def rows_of(pages):
    base.reset_run()
    listing = blankstyle.build_listing(URL, pages, style="5000")
    out, _ = rows_for_listing({"id": "COMP005"}, listing, AT)
    return out


def test_sale_price_becomes_qty1_and_no_bulk_when_sale_below_every_tier():
    out = rows_of({"Black": ("Black", sale_page())})
    m = [r for r in out if r["size"] == "M"]
    assert [(r["quantity"], r["price"]) for r in m] == [(1, D("1.90"))]               # min(3.16, 1.90); tier min(tier, sale) = 1.90 = no discount
    assert base.RUN["blankstyle_sale_prices"] == 1                                   # S-XL row (2XL+ rows sale nahi)
    assert any(r["size"] == "2XL" and r["quantity"] > 1 for r in out)                # 2XL ke asli tiers bache
    assert "blankstyle_sale_prices=1" in pipeline.summary_lines(1, len(out))[0]


def test_parse_bulk_table_applies_min_of_tier_and_sale():
    label, qty1, carts = blankstyle.parse_bulk_table(sale_page())[0]
    assert (label, qty1) == ("S-XL", "1.90") and carts and all(price == "1.90" for _, price in carts)
    # sale tier se mehnga: tier price rehta hai (min(3.00, 3.10)), qty1 = sale
    label, qty1, carts = blankstyle.parse_bulk_table(sale_page("3.10"))[0]
    assert qty1 == "3.10" and carts[0] == ("100", "3.00")


def test_sale_above_tier_keeps_tier_price():
    out = rows_of({"White": ("White", sale_page("3.10"))})
    m = {r["quantity"]: r["price"] for r in out if r["size"] == "M"}
    assert m[1] == D("3.10") and m[34] == D("3.00")                                  # ceil(100 / 3.00)


def test_no_struck_markup_keeps_old_behaviour_sample_ignored():
    out = rows_of({"White": ("White", page())})
    got = {(r["size"], r["quantity"]): r["price"] for r in out}
    assert got[("M", 1)] == D("3.16") and D("1.90") not in got.values()
    assert base.RUN["blankstyle_sale_prices"] == 0
    assert blankstyle.cell_prices('<span class="uc-price">$3.16</span>') == ("3.16", None)
    assert blankstyle.cell_prices('<span class="uc-price"><s>$3.16</s> $1.90</span>') == ("3.16", "1.90")
    assert blankstyle.cell_prices('<span class="uc-price"><span class="line-through">$3.16</span> $1.90</span>') == ("3.16", "1.90")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'bs.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = rows_of({"White": ("White", page()), "Black": ("Black", sale_page())})
    with sessionmaker(engine)() as s:
        s.add_all([P(**r) for r in rows])
        s.commit()
    global BRAND
    BRAND = rows[0]["brand"]
    return TestClient(api.app)


def compare(client, items):
    body = {"competitors": ["COMP005"],
            "items": [{"brand": BRAND, "style": "5000", "color": c, "size": z, "qty": q} for c, z, q in items]}
    r = client.post("/api/order-compare", json=body)
    assert r.status_code == 200
    return r.json()


def prices(d):
    return [ln["prices"]["COMP005"]["unit_price"] for ln in d["lines"]]


def test_whole_cart_tier_applies_to_all_sizes(client):
    d = compare(client, [("White", "M", 50), ("White", "XL", 1)])                     # cart $161.16 -> $100 tier
    assert prices(d) == [3.00, 3.00] and d["cart"]["COMP005"]["tier"] == 100
    assert all(ln["prices"]["COMP005"]["cart_tier"] == 100 for ln in d["lines"])
    assert prices(compare(client, [("White", "XL", 50)])) == [3.00]                   # $158 cart


def test_small_cart_has_no_bulk_discount(client):
    d = compare(client, [("White", "M", 10), ("White", "L", 10)])                     # $63.20
    assert prices(d) == [3.16, 3.16] and d["cart"]["COMP005"]["tier"] is None


def test_black_m_sale_price_no_bulk_discount(client):
    d = compare(client, [("Black", "M", 1)])
    assert prices(d) == [1.90] and d["lines"][0]["prices"]["COMP005"]["cart_tier"] is None


def test_settings_and_notes():
    basis = {c["id"]: c.get("tier_basis") for c in config.competitors(enabled_only=False)}
    assert basis["COMP005"] == "cart_value"
    note = ("Blankstyle: bulk tier on whole cart, all sizes; shipping $9.95 per warehouse shipment (free on PrimeBlanks over $69) — enter in Shipping. "
            "1-piece sample price (e.g. $1.90) not used — sample only, 2+ pcs pay regular price.")
    import html as htmllib
    for name in ("order_compare.html", "index.html"):
        text = htmllib.unescape((api.STATIC / name).read_text(encoding="utf-8-sig"))
        assert note in text, name
