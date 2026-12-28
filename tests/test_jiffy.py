"""Jiffy adapter: saved real HTML (tests/fixtures/jiffy_*.html) -> listing, sirf qty-1 price (bulk tiers SAVE nahi)."""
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


URL = "https://www.jiffy.com/gildan-G500.html"


def test_white_rows_are_qty1_only():
    html = read("jiffy_white.html")
    base.reset_run()
    got = rows(jiffy.build_listing(URL, {"White": html}, style="5000"))
    assert got[("White", "M", 1)] == D("2.79") and got[("White", "S", 1)] == D("1.82")
    assert got[("White", "2XL", 1)] == D("5.38") and got[("White", "5XL", 1)] == D("6.89")
    assert {q for (c, s, q) in got} == {1}                        # bulk tiers SAVE nahi: sirf qty 1
    assert base.RUN["jiffy_cart_discount_table"] == 1             # table mili: sirf info


def test_black_rows_are_qty1_only():
    html = read("jiffy_black.html")
    base.reset_run()
    got = rows(jiffy.build_listing(URL, {"Black": html}, style="5000"))
    assert got[("Black", "XL", 1)] == D("2.99") and got[("Black", "S", 1)] == D("2.28")
    assert {q for (c, s, q) in got} == {1}
    assert jiffy.build_variants(html, "White") == []             # doosra color: koi variant nahi


def test_no_table_means_no_info_flag():
    html = read("jiffy_white.html").replace("product-details-bulk-discount__summary-table", "x")
    base.reset_run()
    got = rows(jiffy.build_listing(URL, {"White": html}, style="5000"))
    assert {q for (c, s, q) in got} == {1} and base.RUN["jiffy_cart_discount_table"] == 0


def test_run_summary_has_jiffy_info_flag():
    from app import pipeline
    base.reset_run()
    jiffy.build_listing(URL, {"White": read("jiffy_white.html")}, style="5000")
    assert "jiffy_cart_discount_table=1" in pipeline.summary_lines(1, 1)[0]
    base.reset_run()
    assert base.RUN["jiffy_cart_discount_table"] == 0             # har run pe reset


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


# ---------- jiffy_g500_bulk.html: browser se saved (rendered DOM) page ----------
# Default colour Red ke inputs + poori Bulk Buyers table. Rendered DOM mein tooltip attrs badal jaate hain
# (title -> data-original-title, attribute order alag): parser attribute-order pe nahi bandha.
def bulk_table_html():
    import re
    return re.search(r'<table class="product-details-bulk-discount__summary-table.*?</table>', read("jiffy_g500_bulk.html"), re.S).group(0)


def page_with(color_fixture):
    """color_fixture (jiffy_white / jiffy_black) ke asli inputs + browser-saved page ki table."""
    import re
    inputs = "".join(re.findall(r"<input[^>]*data-catalog-number[^>]*>", read(color_fixture)))
    return f"<html><body>{inputs}{bulk_table_html()}</body></html>"


def test_browser_saved_table_parses():
    columns, tiers = jiffy.parse_bulk_table(read("jiffy_g500_bulk.html"))
    assert tiers == jiffy.parse_bulk_table(read("jiffy_white.html"))[1]                              # same prices, rendered markup pe bhi
    assert [len(c) for c in columns] == [8, 36, 284] and len(tiers) == 7
    assert tiers[0] == ("99", ["1.81", "2.98", "2.28"]) and tiers[-1] == ("3800", ["1.75", "2.54", "2.24"])


def test_only_white_and_gray_have_their_own_column_other_colors_share_colors_from():
    html = read("jiffy_g500_bulk.html")
    columns, _ = jiffy.parse_bulk_table(html)
    red = {i["vid"] for i in jiffy.parse_inputs(html) if i["color"] == "Red" and i["size"] in ("S", "M", "L", "XL")}
    assert len(red) == 4 and red <= columns[2] and not red & columns[0] and not red & columns[1]    # Red = "Colors from"
    white = {i["vid"] for i in jiffy.parse_inputs(read("jiffy_white.html")) if i["size"] in ("S", "M", "L", "XL")}
    assert white <= columns[0]                                                                      # White = White column


def test_browser_saved_page_rows_are_qty1_only():
    base.reset_run()
    got = rows(jiffy.build_listing(URL, {"White": page_with("jiffy_white.html"), "Black": page_with("jiffy_black.html")}, style="5000"))
    assert {q for (c, s, q) in got} == {1}
    assert got[("White", "XL", 1)] == D("2.79") and got[("Black", "XL", 1)] == D("2.99")
    assert base.RUN["jiffy_cart_discount_table"] == 1


# ---------- Jiffy qty-1 + bulk tiers (exact / estimate) ----------
def qtys(got, color, size):
    return sorted(q for (c, s, q) in got if (c, s) == (color, size))


def rows_full(listing):
    from app.pipeline import rows_for_listing
    out, _ = rows_for_listing({"id": "COMP004"}, listing, datetime(2026, 1, 1))
    return out


def savings_html():
    """g500_bulk page ka savings box (MSRP row): White base 1.82, Gray 2.99, Colors from 2.28. Class order / spaces / CRLF se bandha nahi."""
    import re
    html = read("jiffy_g500_bulk.html")
    for m in re.finditer(r'<table\b[^>]*product-details-savings__summary(?![\w-])[^>]*>.*?</table>', html, re.S | re.I):
        if "original-amount" in m.group(0):            # desktop table (mobile wali mein base nahi)
            return m.group(0)
    raise AssertionError("jiffy_g500_bulk.html mein savings box (table class product-details-savings__summary + original-amount) nahi mila")

def g500_page(color_fixture):
    """color_fixture ke asli inputs + g500 ki Bulk Buyers table + savings box (column base)."""
    import re
    inputs = "".join(re.findall(r"<input[^>]*data-catalog-number[^>]*>", read(color_fixture)))
    return f"<html><body>{inputs}{savings_html()}{bulk_table_html()}</body></html>"


def variant(variants, size):
    return next(v for v in variants if v.size_raw == size)


def min_qty(cart, qty1):
    import math
    return math.ceil(D(cart) / D(qty1))


def test_parse_column_bases_from_savings_box():
    assert jiffy.parse_column_bases(g500_page("jiffy_white.html")) == [D("1.82"), D("2.99"), D("2.28")]
    assert jiffy.parse_column_bases(read("jiffy_cc8c.html")) == [D("10.16"), D("8.11"), D("9.79")]
    assert jiffy.parse_column_bases(read("jiffy_white.html")) == []


def test_g500_white_s_qty1_exact_and_tiers_exact_from_table():
    v = variant(jiffy.build_variants(g500_page("jiffy_white.html"), "White"), "S")
    assert v.regular_price == "1.82" and v.estimate is False
    table = {c: p[0] for c, p in jiffy.parse_bulk_table(read("jiffy_g500_bulk.html"))[1]}            # White column
    assert {t["min_value"]: t["unit_price"] for t in v.tiers} == {min_qty(c, "1.82"): D(p) for c, p in table.items()}
    assert [t["min_value"] for t in v.tiers][:2] == [55, 83] and all(t["estimate"] is False for t in v.tiers)
    assert v.tiers[-1]["unit_price"] == D("1.75")                                                      # $3,800 tier


def test_g500_white_xl_qty1_exact_tiers_estimate():
    v = variant(jiffy.build_variants(g500_page("jiffy_white.html"), "White"), "XL")
    assert v.regular_price == "2.79" and v.estimate is False                  # page 2.79 = cart qty-1
    t = next(t for t in v.tiers if t["min_value"] == min_qty(1750, "2.79"))      # $1,750 tier
    assert t["unit_price"] == (D("2.79") * D("1.76") / D("1.82")).quantize(D("0.01")) == D("2.70")
    assert t["estimate"] is True and all(x["estimate"] for x in v.tiers)
    assert all(x["unit_price"] < D("2.79") for x in v.tiers)


def test_g500_no_tiers_on_2xl_and_bigger():
    base.reset_run()
    listing = jiffy.build_listing(URL, {"White": g500_page("jiffy_white.html")}, style="5000")
    for size in ("2XL", "3XL", "4XL", "5XL"):
        assert variant(listing.variants, size).tiers == [], size
    got = rows(listing)
    assert qtys(got, "White", "2XL") == [1] and got[("White", "2XL", 1)] == D("5.38")
    assert len(qtys(got, "White", "S")) == 8 and len(qtys(got, "White", "XL")) == 8       # qty 1 + 7 tiers


def cc8c(white_amount=None):
    html = read("jiffy_cc8c.html")
    return html if white_amount is None else html.replace('data-amount="10.16"', f'data-amount="{white_amount}"')


def cc8c_black(amount="9.08"):
    """CC8C White page ke inputs ko Black bana do: S-XL variant ids "Colors from" column ke (32427-32430), page price = amount."""
    import re
    ids = {"32417": "32427", "32418": "32428", "32419": "32429", "32420": "32430"}
    html = cc8c().replace('data-color="White"', 'data-color="Black"').replace('data-amount="10.16"', f'data-amount="{amount}"')
    return re.sub(r'data-variant-id="(\d+)"', lambda m: f'data-variant-id="{ids.get(m.group(1), m.group(1))}"', html)


def test_cc8c_white_m_qty1_exact_and_1750_tier_exact():
    for page_price in (None, "9.34"):                                    # as-is page, aur "already discounted" page (9.34)
        v = variant(jiffy.build_variants(cc8c(page_price), "White"), "M")
        assert v.regular_price == "10.16" and v.estimate is False, page_price
        t = next(t for t in v.tiers if t["min_value"] == min_qty(1750, "10.16"))
        assert t["unit_price"] == D("9.34") and t["estimate"] is False and t["min_value"] == 173, page_price
    assert variant(jiffy.build_variants(cc8c("9.34"), "White"), "2XL").tiers == []


def test_cc8c_black_m_qty1_is_estimate_from_white_factor():
    pages = {"White": cc8c("9.34"), "Black": cc8c_black()}
    base.reset_run()
    listing = jiffy.build_listing("https://www.jiffy.com/champion-CC8C.html", pages, style="CC8C")
    v = next(v for v in listing.variants if v.color_raw == "Black" and v.size_raw == "M")
    assert v.estimate is True and D("9.88") <= D(v.regular_price) <= D("9.89")        # cart: 9.89
    assert D(v.regular_price) == (D("9.08") * D("10.16") / D("9.34")).quantize(D("0.01"))
    assert v.tiers and all(t["estimate"] for t in v.tiers) and all(t["unit_price"] < D(v.regular_price) for t in v.tiers)
    got = {(r["color"], r["size"], r["quantity"]): r for r in rows_full(listing)}
    assert got[("Black", "M", 1)]["is_estimate"] is True and "is_estimate" not in got[("White", "M", 1)]
    assert got[("White", "M", 173)]["price"] == D("9.34") and "is_estimate" not in got[("White", "M", 173)]


def test_cc8c_black_without_white_page_uses_own_column_base():
    v = variant(jiffy.build_variants(cc8c_black(), "Black"), "M")                       # factor = 9.79 / 9.08
    assert v.estimate is True and v.regular_price == "9.79"
