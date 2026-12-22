"""Adapter tests: saved real HTML/JSON (tests/fixtures) -> sahi color, size, price, tiers."""
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx

from app.pipeline import rows_for_listing, tier_quantity
from app.scrapers import blankapparel, blankstyle, shirtspace, shopify
from app.scrapers.base import PoliteClient, urls_for

FX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 1, 1)
D = Decimal


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def rows(listing):
    """Listing -> {(color, size, qty): price} (pipeline ke filters ke saath)."""
    out, _ = rows_for_listing({"id": "COMP999"}, listing, NOW)
    return {(r["color"], r["size"], r["quantity"]): r["price"] for r in out}


def test_blankapparel_prices_and_quantity_tiers():
    url = "https://www.blankapparel.com/t-shirts/short-sleeve-t-shirts/gildan/5000-heavy-cotton-t-shirt"
    assert blankapparel.item_id(read("blankapparel_page.html")) == "12568"
    listing = blankapparel.parse_options(url, "12568", json.loads(read("blankapparel_options.json")))
    assert listing.style == "5000"
    got = rows(listing)
    assert {c for c, _, _ in got} == {"White", "Black"}          # Aquatic filter ho gaya
    for size in ("S", "M", "L", "XL"):                             # White S-XL: 1 / 12 / 36
        assert got[("White", size, 1)] == D("3.19")
        assert got[("White", size, 12)] == D("2.97")
        assert got[("White", size, 36)] == D("2.66")
    assert got[("Black", "2XL", 36)] == D("5.73")
    assert got[("White", "5XL", 1)] == D("7.05")


def test_shirtspace_price_table_and_cart_tiers():
    white, black = read("shirtspace_white.html"), read("shirtspace_black.html")
    assert shirtspace.color_options(white) == {"White": "57524", "Black": "57637"}
    assert shirtspace.selected_color(white) == "White" and shirtspace.selected_color(black) == "Black"
    url = "https://www.shirtspace.com/gildan/t-shirts/1250-gildan-g500-unisex-heavy-cotton-t-shirt"
    got = rows(shirtspace.build_listing(url, {"White": white, "Black": black}))
    assert got[("White", "M", 1)] == D("2.56") and got[("White", "2XL", 1)] == D("5.15")
    assert got[("Black", "XL", 1)] == D("2.75") and got[("Black", "3XL", 1)] == D("8.00")
    assert got[("Black", "3XL", 32)] == D("7.95")                 # ceil(250 / 7.95)
    assert got[("White", "2XL", 1064)] == D("4.70")               # ceil(5000 / 4.70)


def test_blankstyle_ignores_sample_price():
    # Gildan 5000 fixture: table ke base column se 1 pc, sample $1.90 nahi (colour wala test test_blankstyle_colors.py mein)
    url = "https://www.blankstyle.com/gildan-5000-g500-heavy-weight-cotton-t-shirt"
    html = read("blankstyle_page.html")
    assert blankstyle.page_colors(html) == ["White", "Black"]
    got = rows(blankstyle.build_listing(url, {"White": ("White", html)}))
    assert got[("White", "M", 1)] == D("3.16")                    # base, sample $1.90 nahi
    assert D("1.90") not in got.values()
    assert got[("White", "2XL", 1)] == D("6.39") and got[("White", "4XL", 1)] == D("8.56")
    assert got[("White", "L", 34)] == D("3.00")                   # ceil(100 / 3.00)


def ninja_listing():
    p = json.loads(read("ninja_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "5000")
    shopify.add_cart_tiers(listing, read("ninja_page.html"))
    return listing


def test_ninja_cart_tier_becomes_quantity_for_s_to_xl_only():
    got = rows(ninja_listing())
    assert got[("White", "S", 1)] == D("2.59")
    assert got[("White", "S", 39)] == D("2.58")                   # $99 @ 2.58 -> ceil(99 / 2.58) = 39 (S = 'from' variant)
    # Black S = "Colors" column ka from-variant; $99-$500 @ 2.28 = 1 pc -> drop, $1,000 @ 2.27 -> 441 pcs
    assert ("Black", "S", 44) not in got and got[("Black", "S", 441)] == D("2.27")
    white_2xl = [q for (c, s, q) in got if (c, s) == ("White", "2XL")]
    assert white_2xl == [1]                                       # 2XL pe cart tier nahi


def test_ninja_tier_only_on_from_variant():
    # Bug 1: G500 Black M (1 pc $2.84) pe Colors $2.28 lag raha tha = nakli 19.72% discount
    got = rows(ninja_listing())
    assert got[("Black", "M", 1)] == D("2.84")
    assert [q for (c, s, q) in got if (c, s) == ("Black", "M")] == [1]
    assert [q for (c, s, q) in got if (c, s) == ("White", "M")] == [1]   # White M $2.65 != from $2.58


def test_ninja_g200_black_not_in_colors_group():
    # Bug 2: G200 Black S 1 pc $3.26, Colors column $3.85 -> ulta discount. Black S from-variant nahi -> sirf 1 pc
    p = json.loads(read("ninja_g200_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "2000")
    shopify.add_cart_tiers(listing, read("ninja_g200_page.html"))
    got = rows(listing)
    assert got[("Black", "S", 1)] == D("3.26")
    assert [q for (c, s, q) in got if c == "Black"] == [1] * 8            # Black ke kisi size pe tier nahi
    white_s = {q: p for (c, s, q), p in got.items() if (c, s) == ("White", "S")}
    assert white_s[1] == D("2.74") and all(p < D("2.74") for q, p in white_s.items() if q > 1)
    assert white_s[367] == D("2.73")                                       # $1,000+ @ 2.73 -> ceil(1000 / 2.73); $99-$500 @ 2.74 = 1 pc -> drop


def test_shirtspace_equal_price_tiers_not_saved():
    # Bug 3: ShirtSpace S-XL ke cart columns = Guest price (site discount deti hi nahi) -> rows nahi
    url = "https://www.shirtspace.com/gildan/t-shirts/1250-gildan-g500-unisex-heavy-cotton-t-shirt"
    listing = shirtspace.build_listing(url, {"Black": read("shirtspace_black.html")})
    out, notes = rows_for_listing({"id": "COMP999"}, listing, NOW)
    black_s = [r for r in out if (r["color"], r["size"]) == ("Black", "S")]
    assert [r["quantity"] for r in black_s] == [1]
    assert any("tier rows skipped (tier price >= 1 pc price)" in n for n in notes)
    assert {r["quantity"] for r in out if r["size"] == "3XL"} > {1}       # 3XL ke asli discount wale rows bache


def test_pipeline_drops_tier_not_cheaper_than_1pc():
    # Rule 4 (safety net): tier price >= 1 pc price -> row save nahi
    from app.scrapers.base import ScrapedListing, ScrapedVariant
    v = ScrapedVariant("1", "White", "M", regular_price="3.00", tiers=[
        {"tier_type": "quantity", "min_value": 12, "unit_price": "3.00"},      # barabar -> skip
        {"tier_type": "quantity", "min_value": 36, "unit_price": "3.20"},      # mehenga -> skip
        {"tier_type": "quantity", "min_value": 72, "unit_price": "2.80"}])     # sasta -> save
    listing = ScrapedListing("p", "https://x.test/p", "t", variants=[v], style="5000")
    got = rows(listing)
    assert sorted(q for (_, _, q) in got) == [1, 72]


def test_tier_quantity_formula():
    assert tier_quantity({"tier_type": "cart_value", "min_value": 99}, D("2.58")) == 39
    assert tier_quantity({"tier_type": "quantity", "min_value": 12}, D("2.97")) == 12


def test_406_is_treated_as_blocked(monkeypatch):
    import pytest

    from app.scrapers import base
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, **kw: SimpleNamespace(status_code=406, text=""))
    monkeypatch.setattr(base.time, "sleep", lambda s: None)          # backoff test mein tez
    client = PoliteClient("https://x.test")
    with pytest.raises(base.Blocked, match="406"):
        client.get("https://x.test/page")


def test_blankapparel_without_white_black_has_no_variants():
    # 880 jaise product (colors: Heather Dark Grey / Heather Grey / Navy): rows nahi, koi galat style nahi
    options = [{"color": "Navy", "sizes": [{"id": 1, "size": "S", "prices": [5.16, 4.81, 4.45]}]}]
    listing = blankapparel.parse_options("https://x.test/gildan/880-softstyle", "50662", options, style="880")
    assert listing.style == "880" and listing.variants == []


def test_crawl_delay_and_product_urls(monkeypatch):
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, **kw: SimpleNamespace(status_code=404, text=""))
    assert PoliteClient("https://x.test", crawl_delay=5).delay == 5
    assert PoliteClient("https://x.test").delay == 2.0           # settings http.delay_seconds
    assert urls_for({"product_urls": ["u1"]}, lambda cfg: ["auto"]) == ["u1"]
    assert urls_for({}, lambda cfg: ["auto"]) == ["auto"]
