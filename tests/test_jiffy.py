"""Jiffy adapter: saved real HTML (tests/fixtures/jiffy_*.html) -> listing, 1 pc price, bulk cart tiers."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from types import SimpleNamespace

from app.normalize import match_color, match_style, norm_size
from app.scrapers import base, jiffy

FX = Path(__file__).parent / "fixtures"
D = Decimal


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def rows(listing):
    """Listing -> {(color, size, qty): price} (pipeline ke filters ke saath)."""
    from app.pipeline import rows_for_listing
    out, _ = rows_for_listing({"id": "COMP004"}, listing, datetime(2026, 1, 1))
    return {(r["color"], r["size"], r["quantity"]): r["price"] for r in out}


def test_listing_products_and_tshirt_filter():
    html = read("jiffy_listing.html")
    items = jiffy.listing_products(html)
    assert len(items) == 50
    assert any(u == "https://www.jiffy.com/gildan-G500.html" and sku == "G500" and name.startswith("Unisex Heavy Cotton")
               for u, name, sku in items)
    assert base.next_page_url(html, "https://www.jiffy.com/brands/gildan/all-products") == \
        "https://www.jiffy.com/brands/gildan/all-products?page=2"
    base.reset_run()
    styles = {sku: base.classify(f"{name} {sku}", url, "") for url, name, sku in items}
    assert styles["G500"] == "5000" and styles["G500B"] == "5000B" and styles["G500L"] == "5000L"
    assert styles["G640CVC"] == "67000" and styles["5000TJ1"] == "5000T" and styles["G540"] == "5400"
    assert styles["G185"] is None and styles["G180"] is None and styles["G880"] is None   # hoodie, fleece, polo skip
    assert styles["G182"] is None and styles["SF000"] is None                              # sweatpants, sweatshirt skip
    assert base.RUN["unmatched"] == []


def test_white_prices_and_bulk_tier():
    html = read("jiffy_white.html")
    listing = jiffy.build_listing("https://www.jiffy.com/gildan-G500.html", {"White": html}, style="5000")
    got = rows(listing)
    assert got[("White", "M", 1)] == D("2.79") and got[("White", "S", 1)] == D("1.82")
    assert got[("White", "2XL", 1)] == D("5.38") and got[("White", "5XL", 1)] == D("6.89")
    # $99 cart @ $1.81 -> ceil(99 / 1.81) = 55 pcs (page ki title="55 - 82" se match)
    assert got[("White", "S", 55)] == D("1.81")
    # M ka tier price page pe nahi (table sirf 'from' variant dikhati hai): M pe sirf 1 pc row
    assert [q for (c, s, q) in got if (c, s) == ("White", "M")] == [1]


def test_black_uses_colors_column_and_ignores_other_colors():
    html = read("jiffy_black.html")
    listing = jiffy.build_listing("https://www.jiffy.com/gildan-G500.html", {"Black": html}, style="5000")
    got = rows(listing)
    assert got[("Black", "XL", 1)] == D("2.99") and got[("Black", "S", 1)] == D("2.28")
    # "Colors from" column: $99-$500 @ 2.28 = 1 pc price -> rule 4 se drop; $1,000 @ 2.27 -> ceil(1000 / 2.27) = 441
    assert ("Black", "S", 44) not in got and got[("Black", "S", 441)] == D("2.27")
    assert jiffy.build_variants(html, "White") == []             # page fallback/doosra color: koi variant nahi


def test_redirected_color_is_detected():
    # ?ac=Black -> 301 -> ?ac=Sage (G650B): final URL ka color requested se alag
    assert jiffy.final_color("https://www.jiffy.com/gildan-G650B.html?ac=Sage") == "Sage"
    assert jiffy.final_color("https://www.jiffy.com/gildan-G650.html?ac=Pitch%20Black") == "Pitch Black"
    assert jiffy.final_color("https://www.jiffy.com/gildan-G640CVC.html") == ""
    assert match_color("Pitch Black") == "Black" and match_color("Sage") is None


def test_redirect_skips_color_in_discover(monkeypatch):
    # Black maanga, Sage mila -> Black rows nahi + issue log; White theek
    white = read("jiffy_white.html")
    pages = {"White": ("https://www.jiffy.com/gildan-G500.html?ac=White", white),
             "Black": ("https://www.jiffy.com/gildan-G500.html?ac=Sage", white.replace('"White"', '"Sage"'))}

    class FakeClient:
        def get(self, url, **kw):
            final, text = pages[url.split("ac=")[1]]
            return SimpleNamespace(url=final, text=text)

    monkeypatch.setattr(jiffy, "client_for", lambda cfg: FakeClient())
    base.reset_run()
    cfg = {"product_urls": ["https://www.jiffy.com/gildan-G500.html"]}
    listing = next(jiffy.discover_and_extract(cfg))
    assert {v.color_raw for v in listing.variants} == {"White"}
    assert any("Black not available, redirected to Sage" in i for i in base.RUN["issues"])


def test_tall_style_and_jiffy_tall_sizes():
    assert match_style("Gildan Unisex Ultra Cotton Tall T-Shirt G200T") == "2000T"      # 2000 mein merge nahi
    assert match_style("Gildan Unisex DryBlend Tall T-Shirt 8000TJ1") == "8000T"
    assert norm_size("XLT") == "XLT" and norm_size("XL", "2000T") == "XLT"
    assert norm_size("XL TALL", "2000T") == "XLT" and norm_size("L TALL") == "LT"       # Jiffy labels
    assert norm_size("3XL TALL") == "3XLT" and norm_size("4XL TALL") == "4XLT"         # Phase 9: 4XLT bhi rakhte hain


def test_jiffy_cvc_aliases():
    assert match_style("Gildan Youth Softstyle CVC T-Shirt G640BCVC") == "67000B"
    assert match_style("Gildan Women's Softstyle CVC T-Shirt G641LCVC") == "67000L"
    assert match_style("Gildan Unisex Softstyle CVC Long Sleeve T-Shirt G6444CVC") == "67400"
    assert match_style("Gildan Women's Triblend T-Shirt 6750L") == "6750L"             # S&S Excel import se alias aaya


def test_missing_price_gets_null_reason_not_a_copied_price():
    html = '<input data-catalog-number="G500" data-color="White" data-size="M" data-variant-id="1" data-pack-size="1" />'
    v = jiffy.build_variants(html, "White")[0]
    assert v.regular_price is None and v.null_reason
    assert match_style("Gildan 5000TJ1 Unisex Heavy Cotton Tall T-Shirt") == "5000T"
