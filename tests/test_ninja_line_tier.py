"""
Ninja (tier_basis: line_value): tier sirf base-price size ko, us LINE ki value (qty x qty1) se; order page pe per-line.
Cart evidence: G500 White S x50 + XL x50 + 2XL x50 (cart $517): S 2.59 -> 2.58, XL 2.65 (no discount), 2XL 5.11.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api
from app.db import Base, CompetitorPriceHistory as P
from app.pipeline import rows_for_listing
from app.scrapers import shopify

FX = Path(__file__).parent / "fixtures"
AT = datetime(2026, 2, 1, tzinfo=timezone.utc)
NINJA = "COMP001"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Ninja G500 fixture (ninja_product.json + ninja_page.html) ke pipeline rows, temp SQLite mein."""
    p = json.loads((FX / "ninja_product.json").read_text(encoding="utf-8"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "5000")
    shopify.add_cart_tiers(listing, (FX / "ninja_page.html").read_text(encoding="utf-8"))
    rows, _ = rows_for_listing({"id": NINJA}, listing, AT)
    engine = create_engine(f"sqlite:///{tmp_path / 'nl.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    with sessionmaker(engine)() as s:
        s.add_all([P(**r) for r in rows])
        s.commit()
    global BRAND
    BRAND = rows[0]["brand"]
    return TestClient(api.app)


def compare(client, items):
    body = {"competitors": [NINJA],
            "items": [{"brand": BRAND, "style": "5000", "color": "White", "size": z, "qty": q} for z, q in items]}
    r = client.post("/api/order-compare", json=body)
    assert r.status_code == 200
    return r.json()


def test_cart_evidence_s50_xl50_2xl50(client):
    d = compare(client, [("S", 50), ("XL", 50), ("2XL", 50)])
    s, xl, xxl = (ln["prices"][NINJA] for ln in d["lines"])
    assert s["unit_price"] == 2.58 and s["tier_qty"] == 39                       # S line $129.50 -> $99 tier; $500 tier (2.55) nahi
    assert xl["unit_price"] == 2.65 and xl["tier_qty"] == 1 and xl["estimate"] is False       # base-price size nahi: koi tier nahi
    assert xxl["unit_price"] == 5.11 and xxl["tier_qty"] == 1
    assert d["cart"] == {} and all(p["cart_tier"] is None for p in (s, xl, xxl))             # cart-value seller nahi


def test_s100_line_259_gets_250_tier(client):
    d = compare(client, [("S", 100)])
    p = d["lines"][0]["prices"][NINJA]
    assert p["unit_price"] == 2.56 and p["tier_qty"] == 97                           # ceil(250 / 2.59) = 97 <= 100


def test_line_value_not_cart_total(client):
    # S x40 ($103.60 line) akela $99 tier; saath mein bade XL line se cart $500+ ho jaye to bhi S pe $500 tier nahi
    d = compare(client, [("S", 40), ("XL", 400)])
    s = d["lines"][0]["prices"][NINJA]
    assert s["unit_price"] == 2.58 and d["lines"][1]["prices"][NINJA]["unit_price"] == 2.65


def test_ninja_page_note_and_settings():
    from app import config
    assert {c["id"]: c.get("tier_basis") for c in config.competitors(enabled_only=False)}["COMP001"] == "line_value"
    for name in ("order_compare.html", "index.html"):
        html = (api.STATIC / name).read_text(encoding="utf-8-sig")
        assert "Ninja: extra volume discount only on the base-price size, by that line's value (~1&ndash;4%); other sizes pay the size price." in html
