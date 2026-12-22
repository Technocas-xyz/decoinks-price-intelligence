"""
S&S Activewear official API adapter (ssapi): config, styles filter, SKU -> listings, tiers, COMP009 / COMP010 rows,
rate-limit headers, 401 / 403 / 429, customerPrice-empty line, rollback, aur "credentials kahin print nahi hote".
Network nahi (httpx MockTransport), asli credentials nahi (ACCT / KEY neeche nakli hain).
Fixtures tests/fixtures/ssapi_*.json hath se bane hain (documented field naam: styleID, brandName, styleName, title,
baseCategory; sku, colorName, sizeName, piecePrice, dozenPrice, casePrice, caseQty, customerPrice).
"""
import base64
import json
import logging
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import config, pipeline
from app.db import Base, CompetitorPriceHistory as P, ScrapeRun
from app.normalize import NEAR_COLORS
from app.scrapers import base, ssapi

FX = Path(__file__).parent / "fixtures"
ACCT, KEY = "TESTACCT123", "test-key-NOT-REAL-987"
CUSTOMER_EMPTY = "customerPrice empty — API customer pricing not enabled on account"


def load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


PRODUCTS = {"16": load("ssapi_products_5000.json"), "17": load("ssapi_products_5000b.json")}
NOCOST = {"16": load("ssapi_products_nocost.json"), "17": load("ssapi_products_nocost.json")}


class Clock:
    """Nakli clock + sleep: tests ko asli intezaar nahi karna, aur sleeps record hote hain."""

    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def api_transport(products, seen=None, headers=None, status=None, fail_style=None, styles=None):
    """MockTransport: styles/ -> ssapi_styles.json, products/?style=<id> -> products[id]. status = har jawab ka code."""
    def handler(request):
        if seen is not None:
            seen.append(request)
        if status:
            return httpx.Response(status, json={"message": "nope"})
        if request.url.path.endswith("/styles/"):
            return httpx.Response(200, json=load("ssapi_styles.json") if styles is None else styles, headers=headers or {})
        if request.url.path.endswith("/products/"):
            style = request.url.params["style"]
            if style == fail_style:
                return httpx.Response(429, json={"message": "slow down"})
            return httpx.Response(200, json=products.get(style, []), headers=headers or {})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def make_client(transport):
    clock = Clock()
    return ssapi.SSClient(ACCT, KEY, transport=transport, sleep=clock.sleep, now=clock.now), clock


def gildan_cfg():
    return config.brand_cfg(config.competitor("ssapi"), "Gildan")


# ---------- config ----------
def test_both_competitors_and_env_placeholders():
    a, b = config.competitor("ssapi"), config.competitor("sscost")
    assert (a["id"], a["name"], a["adapter"]) == ("COMP009", "S&S Activewear", "ssapi")
    assert (b["id"], b["name"]) == ("COMP010", "S&S (Our Cost)")
    assert a["cost_competitor_id"] == "COMP010" and b["data_from"] == "COMP009"
    assert {"COMP009", "COMP010"} <= {c["id"] for c in config.competitors()}                      # dashboard / catalog / order page
    assert set(a["brand_urls"]) <= set(config.brand_names())                                       # Excel-only brands (AllPro ...) API run mein nahi
    assert len(a["brand_urls"]) == 13
    example = (config.ROOT / ".env.example").read_text(encoding="utf-8-sig")
    assert "SS_ACCOUNT=your-" in example and "SS_API_KEY=your-" in example                         # sirf placeholder


# ---------- styles ----------
def test_styles_filtered_by_brand_tshirt_and_our_style_table():
    base.reset_run("Gildan")
    got = [(r["stylename"], style) for r, style in ssapi.tshirt_styles(load("ssapi_styles.json"), "Gildan")]
    assert got == [("5000", "5000"), ("5000B", "5000B")]                                           # youth alag style
    assert any("18500" in s for s in base.RUN["skipped"])                                          # hoodie (baseCategory Fleece)
    assert any("ZZ999" in u for u in base.RUN["unmatched"])                                        # hamari table mein nahi
    assert not any("Hanes" in x or "Bella" in x for x in base.RUN["skipped"] + base.RUN["unmatched"])  # doosre brand chupke se hate
    base.reset_run("BELLA+CANVAS")
    assert [(r["stylename"], s) for r, s in ssapi.tshirt_styles(load("ssapi_styles.json"), "BELLA+CANVAS")] == [("3001", "3001")]


# ---------- SKUs -> listings -> rows ----------
def test_white_black_only_tiers_and_rows():
    base.reset_run("Gildan")
    NEAR_COLORS.clear()
    rec = ssapi.lower_keys(load("ssapi_styles.json")[0])
    cost, listing, cost_seen = ssapi.build_listings(gildan_cfg(), rec, "5000", PRODUCTS["16"])
    assert cost_seen
    assert [(v.color_raw, v.size_raw) for v in listing.variants] == [("White", "S"), ("White", "M"), ("White", "3XL"),
                                                                     ("Black", "S"), ("Black", "2XL")]   # Red / Black Heather nahi
    assert "Black Heather" in NEAR_COLORS and "Red" not in NEAR_COLORS
    assert listing.competitor_id is None and listing.style == "5000" and listing.url == "https://www.ssactivewear.com/p/gildan/5000"
    tiers = {(v.color_raw, v.size_raw): [(t["min_value"], Decimal(t["unit_price"])) for t in v.tiers] for v in listing.variants}
    assert tiers[("White", "S")] == [(12, Decimal("3.20")), (72, Decimal("2.90"))]
    assert tiers[("Black", "2XL")] == [(36, Decimal("4.80"))]                                      # dozenPrice 0 -> tier nahi
    # pipeline: piece = qty 1, dozen = 12, case = caseQty; case price piece ke barabar (Black S) -> skip
    rows, _ = pipeline.rows_for_listing({"id": "COMP009", "brand": "Gildan"}, listing, datetime(2026, 1, 1))
    by = {}
    for r in rows:
        by.setdefault((r["color"], r["size"]), {})[r["quantity"]] = str(r["price"])
    assert by[("White", "S")] == {1: "3.50", 12: "3.20", 72: "2.90"}
    assert by[("White", "3XL")] == {1: "6.20", 12: "5.90", 24: "5.50"}
    assert by[("Black", "S")] == {1: "3.60", 12: "3.30"}
    assert by[("Black", "2XL")] == {1: "5.50", 36: "4.80"}
    assert {r["competitor_id"] for r in rows} == {"COMP009"} and {r["product_url"] for r in rows} == {listing.url}
    # COMP010: customerPrice qty 1, alag competitor
    assert cost.competitor_id == "COMP010"
    crows, _ = pipeline.rows_for_listing({"id": "COMP009", "brand": "Gildan"}, cost, datetime(2026, 1, 1))
    assert {r["competitor_id"] for r in crows} == {"COMP010"} and {r["quantity"] for r in crows} == {1} and len(crows) == 5
    assert sorted(str(r["price"]) for r in crows if r["color"] == "White") == ["2.10", "2.10", "4.10"]


def test_number_and_whole_helpers():
    assert ssapi.number("3.5") == Decimal("3.5") and ssapi.number(2) == Decimal("2")
    for bad in (None, "", 0, "0", -1, "abc", "N/A"):
        assert ssapi.number(bad) is None, bad
    assert ssapi.whole(72) == 72 and ssapi.whole("36") == 36 and ssapi.whole(None) == 0 and ssapi.whole("x") == 0
    # field naam ka case farq (PiecePrice / pieceprice) bhi chalta hai
    assert ssapi.lower_keys({"PiecePrice": 1, "colorName": "Black"}) == {"pieceprice": 1, "colorname": "Black"}


# ---------- discovery: kaun si requests, kaun se credentials ----------
def test_discover_requests_order_and_basic_auth(monkeypatch):
    base.reset_run("Gildan")
    seen = []
    client, clock = make_client(api_transport(PRODUCTS, seen))
    monkeypatch.setattr(ssapi, "client_for", lambda cfg: client)
    items = list(ssapi.discover_and_extract(gildan_cfg()))
    assert [(i.style, i.competitor_id) for i in items] == [("5000", "COMP010"), ("5000", None),
                                                           ("5000B", "COMP010"), ("5000B", None)]   # cost listing pehle
    assert [i.url for i in items if i.competitor_id is None] == ["https://www.ssactivewear.com/p/gildan/5000",
                                                                 "https://www.ssactivewear.com/p/gildan/5000b"]
    assert [(r.url.path, dict(r.url.params)) for r in seen] == [("/v2/styles/", {"search": "Gildan"}),
                                                                ("/v2/products/", {"style": "16"}),
                                                                ("/v2/products/", {"style": "17"})]   # hoodie / Hanes / Bella ke liye nahi
    assert seen[0].headers["authorization"] == "Basic " + base64.b64encode(f"{ACCT}:{KEY}".encode()).decode()
    assert all(ACCT not in str(r.url) and KEY not in str(r.url) for r in seen)                    # credentials URL mein nahi
    assert clock.sleeps == [ssapi.MIN_GAP, ssapi.MIN_GAP]                                          # 60/min se tez nahi
    assert CUSTOMER_EMPTY not in base.RUN["issues"]


def test_product_url_only_for_verified_slugs():
    base.reset_run("Hanes")
    assert ssapi.product_url({"brand": "Hanes", "product_slugs": {"Gildan": "gildan"}}, "5250") is None
    assert ssapi.product_url({"brand": "JERZEES", "product_slugs": {"JERZEES": "jerzees"}}, "29MR") == \
        "https://www.ssactivewear.com/p/jerzees/29mr"
    assert config.competitor("ssapi")["product_slugs"] == {"Gildan": "gildan", "JERZEES": "jerzees"}


# ---------- customerPrice khaali ----------
def test_customer_price_empty_gives_no_cost_rows_and_one_line(monkeypatch):
    base.reset_run("Gildan")
    client, _ = make_client(api_transport(NOCOST))
    monkeypatch.setattr(ssapi, "client_for", lambda cfg: client)
    items = list(ssapi.discover_and_extract(gildan_cfg()))
    assert [(i.style, i.competitor_id) for i in items] == [("5000", None), ("5000B", None)]       # COMP010 listing nahi
    assert base.RUN["issues"].count(CUSTOMER_EMPTY) == 1
    # --limit pe generator beech mein band ho to bhi wahi ek line
    base.reset_run("Gildan")
    client, _ = make_client(api_transport(NOCOST))
    monkeypatch.setattr(ssapi, "client_for", lambda cfg: client)
    gen = ssapi.discover_and_extract(gildan_cfg())
    next(gen)
    gen.close()
    assert base.RUN["issues"].count(CUSTOMER_EMPTY) == 1


def test_empty_styles_search_is_reported(monkeypatch):
    base.reset_run("Gildan")
    client, _ = make_client(api_transport(PRODUCTS, styles=[]))
    monkeypatch.setattr(ssapi, "client_for", lambda cfg: client)
    assert list(ssapi.discover_and_extract(gildan_cfg())) == []
    assert any("returned nothing" in i for i in base.RUN["issues"]) and CUSTOMER_EMPTY not in base.RUN["issues"]


# ---------- rate limit ----------
def test_slows_down_when_close_to_the_limit():
    client, clock = make_client(api_transport(PRODUCTS, headers={"X-Rate-Limit-Remaining": "3", "X-Rate-Limit-Reset": "7"}))
    client.get("styles/", search="Gildan")
    assert clock.sleeps == [7.0]                                                                   # reset tak ruka
    client, clock = make_client(api_transport(PRODUCTS, headers={"x-rate-limit-remaining": "40"}))
    client.get("styles/", search="Gildan")
    assert clock.sleeps == []                                                                      # bahut bacha hai: koi extra wait nahi
    client, clock = make_client(api_transport(PRODUCTS, headers={"X-Rate-Limit-Remaining": "0"}))
    client.get("styles/", search="Gildan")
    assert clock.sleeps == [ssapi.DEFAULT_WINDOW]                                                  # reset header nahi: poori minute
    client, clock = make_client(api_transport(PRODUCTS, headers={"X-Rate-Limit-Remaining": "1", "Retry-After": "9999"}))
    client.get("styles/", search="Gildan")
    assert clock.sleeps == [ssapi.MAX_WAIT]                                                        # cap


def test_reset_seconds_formats():
    assert ssapi.reset_seconds({"x-rate-limit-reset": "7"}) == 7.0
    assert ssapi.reset_seconds({"x-rate-limit-reset": "1800000020"}, wall=lambda: 1_800_000_000.0) == 20.0   # epoch
    assert ssapi.reset_seconds({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}, wall=lambda: 1445412470.0) == 10.0
    assert ssapi.reset_seconds({}) is None and ssapi.reset_seconds({"x-rate-limit-reset": "soon"}) is None


# ---------- 401 / 403 / 429 ----------
@pytest.mark.parametrize("code,needle", [(401, "SS_ACCOUNT"), (403, "access denied"), (429, "rate limit")])
def test_stop_codes_raise_blocked_with_clear_message(code, needle):
    seen = []
    client, _ = make_client(api_transport(PRODUCTS, seen, status=code))
    with pytest.raises(base.Blocked) as err:
        client.get("styles/", search="Gildan")
    msg = str(err.value)
    assert msg.startswith(f"S&S API {code}") and needle in msg
    assert ACCT not in msg and KEY not in msg and len(seen) == 1                                   # retry nahi, secrets nahi


def test_server_errors_retry_then_give_up_and_404_is_empty():
    seen = []
    client, clock = make_client(api_transport(PRODUCTS, seen, status=503))
    with pytest.raises(httpx.HTTPError, match="gave up after retries"):
        client.get("styles/", search="Gildan")
    assert len(seen) == ssapi.H["max_retries"] and len(clock.sleeps) >= 2
    client, _ = make_client(api_transport(PRODUCTS, status=404))
    assert client.get("products/", style="nope") == []


def test_credentials_from_environment(monkeypatch):
    monkeypatch.delenv("SS_ACCOUNT", raising=False)
    monkeypatch.delenv("SS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SS_ACCOUNT"):
        ssapi.credentials()
    monkeypatch.setenv("SS_ACCOUNT", f" {ACCT} ")
    monkeypatch.setenv("SS_API_KEY", KEY)
    assert ssapi.credentials() == (ACCT, KEY)
    monkeypatch.setenv("SS_API_KEY", "")
    with pytest.raises(RuntimeError) as err:
        ssapi.credentials()
    assert KEY not in str(err.value) and ACCT not in str(err.value)


# ---------- pipeline: DB rows, --limit, rollback, no secrets ----------
@pytest.fixture()
def db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ss.db'}", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(pipeline, "Session", session)
    monkeypatch.setattr(pipeline, "init_db", lambda: None)
    return session


def use_api(monkeypatch, **kw):
    client, _ = make_client(api_transport(kw.pop("products", PRODUCTS), **kw))
    monkeypatch.setattr(ssapi, "client_for", lambda cfg: client)


def test_run_saves_both_competitors_and_never_prints_credentials(db, monkeypatch, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    use_api(monkeypatch)
    ids = pipeline.run_competitor("ssapi", brand="Gildan")
    with db() as s:
        rows, run = list(s.scalars(select(P))), s.get(ScrapeRun, ids[0])
    assert Counter(r.competitor_id for r in rows) == {"COMP009": 19, "COMP010": 7}               # 13 + 6, 5 + 2
    assert (run.competitor_id, run.status, run.rows) == ("COMP009", "success", 26)
    assert {r.brand for r in rows} == {"Gildan"} and len({r.scraped_at for r in rows}) == 1        # ek snapshot
    white_s = {(r.competitor_id, r.quantity): float(r.price) for r in rows if (r.style_no, r.color, r.size) == ("5000", "White", "S")}
    assert white_s == {("COMP009", 1): 3.50, ("COMP009", 12): 3.20, ("COMP009", 72): 2.90, ("COMP010", 1): 2.10}
    youth = {(r.size, r.competitor_id) for r in rows if r.style_no == "5000B"}
    assert youth == {("YS", "COMP009"), ("YM", "COMP009"), ("YS", "COMP010"), ("YM", "COMP010")}   # youth sizes
    assert {r.product_url for r in rows if r.style_no == "5000B"} == {"https://www.ssactivewear.com/p/gildan/5000b"}
    out = capsys.readouterr()
    for text in (caplog.text, out.out, out.err, " ".join(run.errors)):
        assert ACCT not in text and KEY not in text


def test_limit_counts_only_the_main_competitor(db, monkeypatch):
    use_api(monkeypatch)
    pipeline.run_competitor("ssapi", limit=1, brand="Gildan")
    with db() as s:
        rows = list(s.scalars(select(P)))
    assert Counter(r.competitor_id for r in rows) == {"COMP009": 13, "COMP010": 5}                 # sirf style 5000, cost rows saath
    assert {r.style_no for r in rows} == {"5000"}


def test_no_customer_price_means_no_comp010_rows_and_a_clear_line(db, monkeypatch):
    use_api(monkeypatch, products=NOCOST)
    ids = pipeline.run_competitor("ssapi", brand="Gildan")
    with db() as s:
        rows, run = list(s.scalars(select(P))), s.get(ScrapeRun, ids[0])
    assert {r.competitor_id for r in rows} == {"COMP009"}
    assert any(CUSTOMER_EMPTY in line for line in run.errors) and sum(CUSTOMER_EMPTY in line for line in run.errors) == 1


@pytest.mark.parametrize("kw,needle", [({"status": 401}, "SS_ACCOUNT"), ({"fail_style": "17"}, "429")])
def test_blocked_run_rolls_back_everything(db, monkeypatch, kw, needle):
    use_api(monkeypatch, **kw)
    ids = pipeline.run_competitor("ssapi", brand="Gildan")
    with db() as s:
        rows, run = list(s.scalars(select(P))), s.get(ScrapeRun, ids[0])
    assert rows == [] and run.status == "blocked"                                                  # adhura snapshot save nahi
    assert any(needle in line for line in run.errors)
    assert all(ACCT not in line and KEY not in line for line in run.errors)
