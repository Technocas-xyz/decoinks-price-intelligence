"""Adapter tests: saved real HTML/JSON (tests/fixtures) -> sahi color, size, price, tiers."""
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx

from app.pipeline import rows_for_listing, tier_quantity
from app.scrapers import base, blankapparel, blankstyle, shirtspace, shopify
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


def ninja_flags():
    """Ninja fixture rows: {(color, size, qty): is_estimate} (pipeline rows)."""
    out, _ = rows_for_listing({"id": "COMP001"}, ninja_listing(), NOW)
    return {(r["color"], r["size"], r["quantity"]): r.get("is_estimate", False) for r in out}


def ceil_div(a, b):
    import math
    return math.ceil(D(a) / D(b))


def test_ninja_exact_case_qty1_equals_base_gets_table_prices():
    # White S qty1 2.59, base (column ka pehla tier / Starting at) 2.58 (+-0.01): table price seedha, monotonic guard ke saath
    base.reset_run()
    got, flags = rows(ninja_listing()), ninja_flags()
    assert got[("White", "S", 1)] == D("2.59")
    assert got[("White", "S", ceil_div(99, "2.59"))] == D("2.58")                       # 39
    assert ("White", "S", ceil_div(150, "2.59")) not in got                              # $150 @ 2.58 = pichle jaisa -> skip
    assert got[("White", "S", ceil_div(250, "2.59"))] == D("2.56") and got[("White", "S", ceil_div(3800, "2.59"))] == D("2.50")
    assert not any(flags[k] for k in flags if k[:2] == ("White", "S"))                   # EXACT: is_estimate false
    # Black S = Colors column, qty1 2.28 = base: $99-$500 @ 2.28 (qty1 se sasta nahi) skip, $1,000 @ 2.27, $1,750 @ 2.27 skip, $3,800 @ 2.25
    assert got[("Black", "S", ceil_div(1000, "2.28"))] == D("2.27") and got[("Black", "S", ceil_div(3800, "2.28"))] == D("2.25")
    assert [q for (c, s, q) in got if (c, s) == ("Black", "S")] == [1, ceil_div(1000, "2.28"), ceil_div(3800, "2.28")]
    assert not flags[("Black", "S", ceil_div(1000, "2.28"))]


def test_ninja_non_base_sizes_get_no_tiers_and_no_estimates():
    # Cart evidence: White S (base 2.58) ko tier, XL 2.65 / 2XL 5.11 ko koi discount nahi. Estimate tiers band: sirf qty-1 rows.
    base.reset_run()
    got, flags = rows(ninja_listing()), ninja_flags()
    for key in (("Black", "M"), ("White", "M"), ("White", "L"), ("White", "XL"), ("Black", "XL")):
        assert [q for (c, s, q) in got if (c, s) == key] == [1], key
    assert got[("White", "XL", 1)] == D("2.65") and got[("Black", "M", 1)] == D("2.84")
    assert not any(flags.values())                                                     # koi estimate row nahi
    assert base.RUN["ninja_tiers_estimate"] == 0


def test_ninja_2xl_and_bigger_only_qty1():
    got = rows(ninja_listing())
    for size in ("2XL", "3XL", "4XL", "5XL"):
        qs = [q for (c, s, q) in got if s == size]
        assert qs and set(qs) == {1}, size


def test_ninja_non_monotonic_tier_skipped_and_counted():
    # Ninja ki table kabhi bade tier pe zyada price dikhati hai: $1,000+ ko $500+ (2.55) se mehnga (2.58) kar do
    html = read("ninja_page.html").replace("$2.52", "$2.58")
    p = json.loads(read("ninja_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "5000")
    listing.variants = [v for v in listing.variants if (v.color_raw.title(), v.size_raw) == ("White", "S")]      # feed mein color_raw "WHITE"
    base.reset_run()
    shopify.add_cart_tiers(listing, html)
    got = rows(listing)
    assert ("White", "S", ceil_div(1000, "2.59")) not in got                           # 2.58 >= pichla saved 2.55
    assert got[("White", "S", ceil_div(500, "2.59"))] == D("2.55") and got[("White", "S", ceil_div(1750, "2.59"))] == D("2.51")
    assert base.RUN["ninja_tiers_skipped_nonmonotonic"] == 2                           # $150 (barabar) + $1,000
    assert base.RUN["ninja_tiers_exact"] == 5 and base.RUN["ninja_tiers_estimate"] == 0   # 99, 250, 500, 1750, 3800
    from app import pipeline
    head = pipeline.summary_lines(1, 1)[0]
    assert "ninja_tiers_exact=5 ninja_tiers_estimate=0 ninja_tiers_skipped_nonmonotonic=2" in head
    base.reset_run()
    assert base.RUN["ninja_tiers_exact"] == base.RUN["ninja_tiers_estimate"] == base.RUN["ninja_tiers_skipped_nonmonotonic"] == 0


def test_ninja_g200_black_no_tiers_white_exact():
    p = json.loads(read("ninja_g200_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "2000")
    shopify.add_cart_tiers(listing, read("ninja_g200_page.html"))
    out, _ = rows_for_listing({"id": "COMP001"}, listing, NOW)
    black = [r for r in out if r["color"] == "Black"]
    assert black and {r["quantity"] for r in black} == {1}                            # Colors base 3.85 != 3.26: tier nahi, estimate nahi
    assert any(r["size"] == "S" and r["price"] == D("3.26") for r in black)
    white_s = {r["quantity"]: r for r in out if (r["color"], r["size"]) == ("White", "S")}
    assert white_s[ceil_div(1000, "2.74")]["price"] == D("2.73") and not white_s[ceil_div(1000, "2.74")].get("is_estimate")
    assert sorted(white_s) == [1, ceil_div(1000, "2.74")]                              # 2.74 x4 aur baad ke 2.73 repeat skip


def test_ninja_base_comes_from_product_json_not_page_text():
    # Base = product JSON ke column ke S-XL variants ka min price: White 2.59 (S), Colors 2.28 (Black S). Page pe "Starting at" nahi.
    p = json.loads(read("ninja_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "5000")
    cols, sizes = shopify.parse_cart_tiers(read("ninja_page.html"))
    assert shopify.column_bases(listing, cols, sizes) == {"white": D("2.59"), "colors": D("2.28")}
    assert not hasattr(shopify, "parse_starting_at")                                  # page text se base nahi


def test_ninja_no_base_means_no_tiers_and_counter():
    # Table ka White column hai par product JSON mein White S-XL variant nahi: "pehla tier = base" fallback NAHI, tiers nahi
    p = json.loads(read("ninja_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "5000")
    listing.variants = [v for v in listing.variants if v.color_raw.title() == "Black"]
    base.reset_run()
    shopify.add_cart_tiers(listing, read("ninja_page.html"))
    assert base.RUN["ninja_base_missing"] == 1                                         # White column ka base nahi
    from app import pipeline
    assert "ninja_base_missing=1" in pipeline.summary_lines(1, 1)[0]
    black_s = next(v for v in listing.variants if v.size_raw == "S")
    assert black_s.tiers                                                               # Colors base (2.28) mila: Black S ko tiers


def g185_listing():
    p = json.loads(read("ninja_g185_product.json"))
    listing = shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "18500")
    shopify.add_cart_tiers(listing, read("ninja_g185_page.html"))
    return listing


def test_ninja_g185_white_s_to_xl_get_exact_tiers():
    # Live (gildan-g185): White S-XL page 11.57 = "Starting at" White 11.57; table $99+ 11.45 ... $1,000+ 10.82, $3,800+ 9.10.
    # Pehle base = pehla tier (11.45) -> 11.57 se match nahi -> koi tier nahi tha.
    base.reset_run()
    got = rows(g185_listing())
    for size in ("S", "M", "L", "XL"):
        assert got[("White", size, 1)] == D("11.57"), size
        assert got[("White", size, ceil_div(99, "11.57"))] == D("11.45"), size              # 9 pcs
        assert got[("White", size, ceil_div(1000, "11.57"))] == D("10.82"), size            # 87 pcs
        assert got[("White", size, ceil_div(3800, "11.57"))] == D("9.10"), size             # 329 pcs
    assert [q for (c, s, q) in got if (c, s) == ("White", "2XL")] == [1]                    # 2XL+ sirf qty-1
    assert base.RUN["ninja_base_missing"] == 0 and base.RUN["ninja_tiers_estimate"] == 0


def test_ninja_g185_black_m_not_colors_base_no_tiers():
    got = rows(g185_listing())
    assert got[("Black", "M", 1)] == D("13.77")
    assert [q for (c, s, q) in got if (c, s) == ("Black", "M")] == [1]                      # 13.77 != Colors base (12.95)
    assert len([q for (c, s, q) in got if c == "Black"]) == 5                               # S-XL + 2XL, sab qty-1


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
