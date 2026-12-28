"""
Order comparison API (static/order_compare.html): /api/catalog*, POST /api/order-compare, CORS, aur pages (/, /order, /dashboard).
Temp SQLite DB; api.Session usi pe.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api
from app.db import Base, CompetitorPriceHistory as P

UTC = timezone.utc
OLD, NEW = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
C1, C2, C3 = "COMP001", "COMP002", "COMP003"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """
    Tultex: COMP001 NEW snapshot (202 White M tiers 1/12/72 = 4.00 / 3.61 / 3.20, L, 2XL, Black M / LT / YM / ZZ, 202LS, 1900),
    COMP001 OLD snapshot (superseded: White M 9.99, White XS, style OLD1), COMP002 NEW: 202 White M 3.90 (koi tier nahi).
    Gildan 5000 sirf COMP003 pe.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'oc.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(api, "Session", sessionmaker(engine, expire_on_commit=False))
    rows = []

    def add(cid, style, color, size, qty, price, at, brand="Tultex"):
        rows.append(P(competitor_id=cid, brand=brand, style_no=style, color=color, size=size, quantity=qty,
                      price=Decimal(price), scraped_at=at, product_url="u"))

    for qty, price in ((1, "4.00"), (12, "3.61"), (72, "3.20")):
        add(C1, "202", "White", "M", qty, price, NEW)
    add(C1, "202", "White", "L", 1, "4.10", NEW)
    add(C1, "202", "White", "2XL", 1, "7.00", NEW)
    add(C1, "202", "Black", "M", 1, "4.20", NEW)
    for size, price in (("LT", "5.00"), ("YM", "3.00"), ("ZZ", "1.00")):
        add(C1, "202", "Black", size, 1, price, NEW)
    add(C1, "202LS", "White", "M", 1, "5.50", NEW)
    add(C1, "1900", "White", "M", 1, "6.00", NEW)
    add(C1, "202", "White", "M", 1, "9.99", OLD)               # purana snapshot
    add(C1, "202", "White", "XS", 1, "8.88", OLD)
    add(C1, "OLD1", "White", "M", 1, "1.11", OLD)
    add(C2, "202", "White", "M", 1, "3.90", NEW)
    add(C3, "5000", "White", "M", 1, "2.50", NEW, brand="Gildan")
    with sessionmaker(engine)() as s:
        s.add_all(rows)
        s.commit()
    return TestClient(api.app)


def compare(client, items, competitors=(C1, C2), **kw):
    """POST /api/order-compare; items = [(style, color, size, qty)] Tultex ke."""
    body = {"competitors": list(competitors),
            "items": [{"brand": "Tultex", "style": st, "color": c, "size": z, "qty": q} for st, c, z, q in items]}
    return client.post("/api/order-compare", json=body, **kw)


# ---------- catalog ----------
def test_catalog_competitors_and_brands(client):
    d = client.get("/api/catalog").json()
    assert d == {"competitors": [{"id": C1, "name": "Ninja Blanks", "cost": False, "supplier": False}, {"id": C2, "name": "Blank Apparel", "cost": False, "supplier": False},
                                 {"id": C3, "name": "ShirtSpace", "cost": False, "supplier": False}],            # COMP004 / COMP005 ka data nahi
                 "brands": ["Gildan", "Tultex"]}


def test_catalog_styles_natural_sort_latest_only(client):
    assert client.get("/api/catalog/styles", params={"brand": "Tultex"}).json() == ["202", "202LS", "1900"]   # OLD1 nahi
    assert client.get("/api/catalog/styles", params={"brand": "Gildan"}).json() == ["5000"]
    assert client.get("/api/catalog/styles", params={"brand": "Nope"}).json() == []
    assert client.get("/api/catalog/styles").status_code == 422                                                  # brand zaroori


def test_catalog_variants_sizes_in_options_order(client):
    d = client.get("/api/catalog/variants", params={"brand": "Tultex", "style": "202"}).json()
    assert d["colors"] == ["Black", "White"]
    assert d["sizes"] == ["M", "L", "2XL", "LT", "YM", "ZZ"]                  # adult, tall, youth, unknown aakhir; XS (old) nahi
    d = client.get("/api/catalog/variants", params={"brand": "Tultex", "style": "202ls"}).json()   # case-insensitive
    assert d == {"colors": ["White"], "sizes": ["M"]}
    assert client.get("/api/catalog/variants", params={"brand": "Tultex", "style": "NOPE"}).json() == {"colors": [], "sizes": []}


# ---------- order compare ----------
def test_tier_selection_per_competitor(client):
    qtys = (1, 11, 12, 72, 100)
    d = compare(client, [("202", "White", "M", q) for q in qtys]).json()
    assert [c["id"] for c in d["competitors"]] == [C1, C2] and len(d["lines"]) == len(qtys)
    got = [(ln["prices"][C1]["unit_price"], ln["prices"][C1]["tier_qty"]) for ln in d["lines"]]
    assert got == [(4.00, 1), (4.00, 1), (3.61, 12), (3.20, 72), (3.20, 72)]    # sabse bada tier jiska qty <= item qty
    assert all(ln["prices"][C2]["unit_price"] == 3.90 and ln["prices"][C2]["tier_qty"] == 1 for ln in d["lines"])
    assert d["lines"][0]["prices"][C1]["scraped_at"].startswith("2026-02-01")


def test_null_for_missing_exact_variant(client):
    items = [("202", "White", "2XL", 1), ("202", "Black", "M", 1), ("202", "White", "L", 1), ("202", "White", "XL", 1),
             ("202", "Red", "M", 1), ("NOPE", "White", "M", 1)]
    lines = compare(client, items).json()["lines"]
    assert lines[0]["prices"] == {C1: lines[0]["prices"][C1], C2: None} and lines[0]["prices"][C1]["unit_price"] == 7.00
    assert lines[1]["prices"][C1]["unit_price"] == 4.20 and lines[1]["prices"][C2] is None   # COMP002 ka White M (3.90) nahi
    assert lines[2]["prices"][C1]["unit_price"] == 4.10 and lines[2]["prices"][C2] is None   # White L: White M ka price nahi
    assert lines[3]["prices"] == {C1: None, C2: None}                                          # XL kisi ke paas nahi
    assert lines[4]["prices"] == {C1: None, C2: None}                                          # Red
    assert lines[5]["prices"] == {C1: None, C2: None}                                          # style nahi
    for ln in lines:                                                                           # kabhi 0 nahi
        assert all(p is None or p["unit_price"] > 0 for p in ln["prices"].values())
    # brand alag: Gildan ke paas style 202 nahi
    body = {"competitors": [C3], "items": [{"brand": "Gildan", "style": "202", "color": "White", "size": "M", "qty": 1}]}
    assert client.post("/api/order-compare", json=body).json()["lines"][0]["prices"] == {C3: None}


def test_latest_snapshot_only(client):
    lines = compare(client, [("202", "White", "M", 1), ("202", "White", "XS", 1), ("OLD1", "White", "M", 1)]).json()["lines"]
    assert lines[0]["prices"][C1]["unit_price"] == 4.00                                        # purane 9.99 nahi
    assert lines[1]["prices"] == {C1: None, C2: None}                                          # XS sirf purane snapshot mein
    assert lines[2]["prices"] == {C1: None, C2: None}


def test_style_match_is_case_insensitive(client):
    lines = compare(client, [("202ls", "White", "M", 1), ("  202LS ", "White", "M", 1), ("202Ls", "White", "M", 1)]).json()["lines"]
    assert [ln["prices"][C1]["unit_price"] for ln in lines] == [5.50, 5.50, 5.50]


def test_response_shape_and_competitor_order(client):
    d = compare(client, [("202", "White", "M", 1), ("1900", "White", "M", 1)], competitors=("COMP002", "COMP001", "COMP999", "COMP002")).json()
    assert d["competitors"] == [{"id": "COMP002", "name": "Blank Apparel", "cost": False, "supplier": False}, {"id": "COMP001", "name": "Ninja Blanks", "cost": False, "supplier": False},
                                {"id": "COMP999", "name": "COMP999", "cost": False, "supplier": False}]                           # duplicate hata, order wahi
    assert [list(ln["prices"]) for ln in d["lines"]] == [["COMP002", "COMP001", "COMP999"]] * 2
    assert d["lines"][0]["prices"]["COMP999"] is None and d["lines"][1]["prices"]["COMP002"] is None
    assert set(d) == {"competitors", "lines", "cart"} and set(d["lines"][0]) == {"prices"}      # cart = cart-value sellers ka {value, tier}
    assert d["cart"] == {}                                    # Ninja ab line_value hai: cart-value seller koi nahi
    assert set(d["lines"][0]["prices"]["COMP001"]) == {"unit_price", "tier_qty", "scraped_at", "estimate", "cart_tier"}
    assert compare(client, []).json()["lines"] == []


def test_validation_422(client):
    assert compare(client, [("202", "White", "M", 0)]).status_code == 422
    assert compare(client, [("202", "White", "M", -3)]).status_code == 422
    assert compare(client, [("202", "White", "M", 1)] * 201).status_code == 422                # max 200 items
    ok = compare(client, [("202", "White", "M", 1)] * 200)
    assert ok.status_code == 200 and len(ok.json()["lines"]) == 200
    assert client.post("/api/order-compare", json={"competitors": [C1], "items": [{"brand": "Tultex"}]}).status_code == 422
    assert client.post("/api/order-compare", json={"items": []}).status_code == 422            # competitors zaroori


# ---------- CORS ----------
def test_cors_allows_file_page_and_local_origin(client):
    for origin in ("null", "http://127.0.0.1:8000"):
        r = client.get("/api/catalog", headers={"Origin": origin})
        assert r.headers["access-control-allow-origin"] == origin, origin
        r = compare(client, [("202", "White", "M", 1)], headers={"Origin": origin})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == origin
    pre = client.options("/api/order-compare", headers={"Origin": "null", "Access-Control-Request-Method": "POST",
                                                        "Access-Control-Request-Headers": "content-type"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "null"
    assert "POST" in pre.headers["access-control-allow-methods"]
    other = client.get("/api/catalog", headers={"Origin": "http://evil.example"})               # baaki origins ko header nahi
    assert "access-control-allow-origin" not in other.headers


# ---------- pages ----------
def test_pages_served(client, tmp_path, monkeypatch):
    (tmp_path / "order_compare.html").write_text("<html>ORDER PAGE</html>", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>DASHBOARD</html>", encoding="utf-8")
    monkeypatch.setattr(api, "STATIC", tmp_path)
    for path in ("/", "/order"):
        r = client.get(path)
        assert r.status_code == 200 and "ORDER PAGE" in r.text, path
    assert "DASHBOARD" in client.get("/dashboard").text
    (tmp_path / "order_compare.html").unlink()
    assert client.get("/").status_code == 404 and client.get("/order").status_code == 404   # file na ho to 404, 500 nahi


def test_real_order_page_uses_these_endpoints():
    html = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    for path in ("/api/catalog", "/api/catalog/styles", "/api/catalog/variants", "/api/order-compare"):
        assert path in html, path

# ---------- S&S (Our Cost) ----------
def test_ss_list_and_our_cost_are_suppliers(client):
    """COMP009 (S&S List) + COMP010 (Our Cost) = supplier: page unhe cheapest / margin se bahar rakhta hai. 5 sites competitor."""
    d = compare(client, [("202", "White", "M", 1)], competitors=("COMP001", "COMP002", "COMP003", "COMP004", "COMP005", "COMP009", "COMP010")).json()
    flags = {c["id"]: (c["supplier"], c["cost"]) for c in d["competitors"]}
    assert flags == {"COMP001": (False, False), "COMP002": (False, False), "COMP003": (False, False), "COMP004": (False, False),
                     "COMP005": (False, False), "COMP009": (True, False), "COMP010": (True, True)}
    assert next(c for c in d["competitors"] if c["id"] == "COMP009")["name"] == "S&S Activewear"


def test_order_page_keeps_suppliers_out_of_cheapest_and_margin(client):
    """Page JS: cheapest / margin sirf supplier:false se; ek "S&S" group = Unit | Amount | Margin; S&S List / Our Cost naam nahi."""
    html = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    assert "const isRival = c => !c.supplier;" in html
    assert html.count("rivals.map(c => ln.prices[c.id]?.unit_price)") >= 2          # per-line cheapest (table + Excel) sirf rivals se
    assert "fullIds = rivals.filter(" in html                                         # total cheapest sirf rivals se
    assert 'const SS_LABEL = "S&S";' in html and "S&S List" not in html and "Our Cost" not in html
    assert 'colspan="3" class="seller ours"' in html and "esc(SS_LABEL)" in html     # header sirf "S&S", 3 sub-columns
    assert ('<th class="sub-h first-of-seller ours">Unit</th><th class="sub-h ours">Amount</th>'
            '<th class="sub-h ours">Margin</th>') in html
    assert "const shownComps = comps => comps.filter(c => !c.supplier || c.cost);" in html     # COMP009 (S&S list) kabhi nahi dikhta
    assert 'class="sellerCb"' in html and "esc(c.supplier ? SS_LABEL : c.name)" in html       # seller checkbox: "S&S" (COMP010)
    assert "S&amp;S = our supplier price (what S&amp;S charges us). Never marked cheapest." in html
    assert '<td class="na ours">—</td>' in html                                       # competitor price nahi -> margin "—"

def test_our_cost_competitor_is_flagged(client):
    """COMP010 (data_from) = hamari kharid: cost True, baaki False. Page isse alag 'Our Cost' column banata hai."""
    d = compare(client, [("202", "White", "M", 1)], competitors=(C1, "COMP010")).json()
    assert d["competitors"] == [{"id": C1, "name": "Ninja Blanks", "cost": False, "supplier": False}, {"id": "COMP010", "name": "S&S (Our Cost)", "cost": True, "supplier": True}]
    assert d["lines"][0]["prices"]["COMP010"] is None                                  # is fixture mein COMP010 ka data nahi
