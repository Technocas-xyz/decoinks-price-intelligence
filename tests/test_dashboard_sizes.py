"""
Dashboard size tabs: /options sizes ka order, /matrix ek exact size ke prices, missing size = null,
aur SIZE_GROUPS ka naam-o-nishan nahi. Temp SQLite DB, api.Session usi pe.
"""
import inspect
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api
from app.db import Base, CompetitorPriceHistory as P

UTC = timezone.utc
OLD, NEW = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """
    Gildan 5000 White. COMP001 ka NEW snapshot: S 3.00 (12+ = 2.50), 2XL 4.50 (12+ = 4.00) + order test ke sizes.
    COMP002 ka NEW snapshot: S 3.20, M 3.40 (2XL nahi). COMP001 ke OLD snapshot mein S 9.99 aur 3XL (ab nahi).
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = []

    def add(cid, size, qty, price, at, style="5000", brand="Gildan", color="White"):
        rows.append(P(competitor_id=cid, brand=brand, style_no=style, color=color, size=size, quantity=qty,
                      price=Decimal(price), scraped_at=at, product_url="u"))

    for size, p1, p12 in [("S", "3.00", "2.50"), ("2XL", "4.50", "4.00")]:
        add("COMP001", size, 1, p1, NEW)
        add("COMP001", size, 12, p12, NEW)
    for size in ("XS", "M", "7XL", "LT", "XLT", "5XLT", "YS", "YXL", "ZZ9", "ABC"):      # order test (tall, youth, unknown)
        add("COMP001", size, 1, "5.00", NEW)
    add("COMP001", "S", 1, "9.99", OLD)                       # purana snapshot: dikhna nahi chahiye
    add("COMP001", "3XL", 1, "7.00", OLD)
    add("COMP002", "S", 1, "3.20", NEW)
    add("COMP002", "M", 1, "3.40", NEW)
    add("COMP001", "YS", 1, "2.00", NEW, style="5000B")       # dusra style
    add("COMP001", "4XL", 1, "6.00", NEW, style="3001", brand="BELLA+CANVAS")   # dusra brand
    with sessionmaker(engine)() as s:
        s.add_all(rows)
        s.commit()
    return TestClient(api.app)


def matrix(client, size, quantities="1,12,24,5"):
    d = client.get("/matrix", params={"brand": "Gildan", "style_no": "5000", "color": "White", "size": size,
                                      "competitors": "COMP001,COMP002", "quantities": quantities}).json()
    cols = [[None if r["prices"][i] is None else float(r["prices"][i]) for r in d["rows"]] for i in range(2)]
    return d, cols                                            # cols = [COMP001 prices, COMP002 prices] (qty order)


def test_options_sizes_order(client):
    d = client.get("/options", params={"brand": "Gildan", "style": "5000"}).json()
    # adult, phir tall, phir youth; unknown (ABC, ZZ9) aakhir mein, drop nahi
    assert d["sizes"] == ["XS", "S", "M", "2XL", "7XL", "LT", "XLT", "5XLT", "YS", "YXL", "ABC", "ZZ9"]
    assert "3XL" not in d["sizes"]                            # sirf purane snapshot mein tha
    assert client.get("/options", params={"brand": "Gildan", "style": "5000B"}).json()["sizes"] == ["YS"]
    brand_only = client.get("/options", params={"brand": "Gildan"}).json()["sizes"]
    assert "4XL" not in brand_only and "YS" in brand_only     # Bella ka size Gildan mein nahi
    assert client.get("/options", params={"brand": "Gildan", "style": "NOPE"}).json()["sizes"] == []


def test_size_sort_key_full_order():
    order = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL", "7XL", "LT", "XLT", "2XLT", "3XLT", "4XLT",
             "5XLT", "YXS", "YS", "YM", "YL", "YXL"]
    assert sorted(reversed(order + ["Q1", "A9"]), key=api.size_sort_key) == order + ["A9", "Q1"]


def test_matrix_returns_price_of_that_exact_size(client):
    d, (c1, c2) = matrix(client, "S")
    assert d["size"] == "S" and "size_group" not in d
    assert [r["quantity"] for r in d["rows"]] == [1, 12, 24, 5]
    assert c1 == [3.00, 2.50, 2.50, 3.00]                     # 12+ tier: qty 24 -> 12 wala; purana 9.99 nahi
    assert c2 == [3.20, 3.20, 3.20, 3.20]                     # COMP002 ka sirf qty 1 tier
    d, (c1, c2) = matrix(client, "2XL")
    assert c1 == [4.50, 4.00, 4.00, 4.50]                     # S se alag price
    d, (c1, c2) = matrix(client, "M")
    assert c1 == [5.00] * 4 and c2 == [3.40] * 4


def test_matrix_missing_size_is_null_not_zero_or_other_size(client):
    d, (c1, c2) = matrix(client, "2XL")
    assert c2 == [None] * 4                                   # COMP002 ke paas 2XL nahi (S ka 3.20 nahi aata)
    d, (c1, c2) = matrix(client, "XL")                        # kisi ke paas nahi
    assert c1 == [None] * 4 and c2 == [None] * 4
    d, (c1, c2) = matrix(client, "3XL")                       # sirf purane snapshot mein tha
    assert c1 == [None] * 4
    assert 0 not in c1 + c2 and 0.0 not in c1 + c2


def test_no_size_groups_left():
    api_src = (ROOT / "app" / "api.py").read_text(encoding="utf-8-sig")
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8-sig")
    for banned in ("SIZE_GROUPS", "size_group"):
        assert banned not in api_src and banned not in html, banned
    params = inspect.signature(api.matrix).parameters
    assert "size" in params and "size_group" not in params
    assert "S-XL" not in html and "highest price" not in html          # footer line hata di
    assert 'id="sizeTabs"></div>' in html                              # tabs ab JS (/options) se bante hain
    assert "&mdash;" in html and ">N/A<" not in html                   # khaali cell "—"
