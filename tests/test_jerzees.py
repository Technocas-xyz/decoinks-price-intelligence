"""Phase 6: JERZEES. Asli saved listings (tests/fixtures/*jerzees*) se alias mapping, youth alag, hoodie/polo skip."""
import json
from pathlib import Path

from app.normalize import match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
JZ = "JERZEES"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(items):
    """[(title, url)] ko JERZEES run ki tarah classify karo -> {style: count}."""
    base.reset_run(JZ)
    out = {}
    for title, url in items:
        s = base.classify(title, url, "")
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def test_jerzees_aliases_from_real_site_names():
    assert match_brand("Jerzees 29M Adult DRI-POWER ACTIVE T-Shirt") == JZ
    assert match_style("Jerzees 29M Adult DRI-POWER ACTIVE T-Shirt") == "29M"                       # Ninja
    assert match_style("/jerzees/t-shirts/jerzees-j363l-classics-unisex-cotton-long-sleeve-t-shirt") == "363L"   # ShirtSpace 'J' prefix
    assert match_style("/jerzees/t-shirts/jerzees-j560r-unisex-premium-blend-combed-ring-spun-3-4-sleeve-raglan") == "560RR"
    assert match_style("/t-shirts/long-sleeve-t-shirts/jerzees/29ls-dri-power-active-50-50") == "29L"      # Blank Apparel 29LS
    assert match_style("Jerzees 21MLR Dri-Power Sport Long Sleeve T-Shirt") == "21ML"              # Blankstyle R suffix
    assert match_style("560LSR - ADULT T-SHIRT LS 560LJE /jerzees-560LJE.html") == "560LSR"        # Jiffy
    assert match_style("29MP Jerzees Adult Heavyweight 50/50 Blend T-Shirt with Pocket") == "29P"  # pocket alag
    assert match_style("Jerzees 29M Tee", "Gildan") is None and match_style("Gildan G500", JZ) is None


def test_youth_and_variants_are_separate():
    assert match_style("Jerzees 29B Youth DRI-POWER ACTIVE T-Shirt") == "29B"
    assert match_style("Jerzees 29BL Youth DRI-POWER ACTIVE Long-Sleeve T-Shirt") == "29BL"
    assert match_style("Jerzees IC46B Ultimate Youth Ring Spun T-Shirt") == "IC46B"
    assert match_style("Jerzees 88WVR Women's Snow Heather Jersey V-Neck T-Shirt") == "88WV"
    assert norm_size("M", "29B") == "YM" and norm_size("L", "IC46B") == "YL" and norm_size("S", "363Y") == "YS"
    assert norm_size("M", "29M") == "M" and norm_size("XL", "IC46M") == "XL"                       # adult waise hi


def test_colors():
    assert match_color("BLACK") == "Black" and match_color("White") == "White"
    assert match_color("Black Ink") == "Black" and match_color("BLACK INK") == "Black"      # Jiffy 560MR
    for name in ("Black Heather", "Oxford", "Ash", "Black Snow Heather", "Black Ink Heather"):
        assert match_color(name) is None, name


def test_jiffy_black_ink_used_after_redirect():
    # Live: 560MR pe ?ac=Black -> redirect 'Black Ink'. Page list se 'Black Ink' (Black alias) chuna jaata hai, heather nahi
    names = ["Black Ink Heather", "Black Ink", "White"]
    pick = next(n for n in names if match_color(n) == "Black" and n.lower() != "black")
    assert pick == "Black Ink"


def test_confirmed_merges():
    # Title + fabric (live pages, ShirtSpace "Aliases") se confirm:
    assert match_style("/t-shirts/long-sleeve-t-shirts/jerzees/29ls-dri-power-active-50-50-cotton-poly-long-sleeve-t-shirt") == "29L"
    assert match_style("Jerzees 29L Adult DRI-POWER ACTIVE Long-Sleeve T-Shirt") == "29L"          # Ninja: long sleeve, ladies nahi
    assert match_style("Jerzees 29M Unisex Dri-Power 50/50 T-Shirt /29-jerzees-adult-5050-blend-t-shirt") == "29M"  # Blankstyle '29'
    assert match_style("/29-jerzees-adult-5050-blend-t-shirt") is None                             # bare '29' alias nahi (title se aata hai)
    assert match_style("Jerzees 21MR Dri-Power Sport Short Sleeve T-Shirt") == "21M"
    assert match_style("Unisex Premium Blend Ring-Spun T-Shirt 560MR /jerzees-560MR.html") == "560MR"
    assert match_style("Jerzees 560M Premium Blend") == "560MR"


def test_ninja_jerzees_collection():
    prods = json.loads(read("ninja_jerzees_collection.json"))["products"]
    base.reset_run(JZ)
    got = {}
    for p in prods:
        s = base.classify(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                          shopify.category_of(p))
        if s:
            got[p["handle"]] = s
    assert set(got.values()) == {"29M", "29L", "29B", "88MR", "560RR", "560MR", "29P", "29BL", "21ML", "21M",
                                 "21B", "570MR", "88WV"}
    assert "jerzees-996" not in got and "jerzees-437" not in got and "jerzees-973" not in got   # hoodie, polo, sweatpant
    assert base.RUN["unmatched"] == []


def test_blankapparel_jerzees_listing():
    items = base.itemlist_items(read("blankapparel_jerzees_listing.html"), "https://www.blankapparel.com")
    got = classify_all([(n, u) for u, n in items])
    assert {"29M", "363M", "29L", "21ML", "560LSR", "IC46B", "88WV", "560RR", "29P"} <= set(got)
    assert base.RUN["unmatched"] == []
    assert any("hooded" in s.lower() for s in base.RUN["skipped"])                               # 363LH hooded t-shirt


def test_shirtspace_jerzees_listing():
    items = base.itemlist_items(read("shirtspace_jerzees_listing.html"), "https://www.shirtspace.com")
    got = classify_all([(n, shirtspace.strip_product_id(u)) for u, n in items])
    assert {"29M", "363L", "560MR", "601MR", "IC46L", "88WV", "21B"} <= set(got)
    assert base.RUN["unmatched"] == []


def test_jiffy_jerzees_listing():
    items = jiffy.listing_products(read("jiffy_jerzees_listing.html"))
    got = classify_all([(f"{n} {sku}", u) for u, n, sku in items])
    assert {"29M", "29L", "560LSR", "IC46M", "363Y", "21ML"} <= set(got)
    assert "996" not in got and base.RUN["unmatched"] == []


def test_blankstyle_jerzees_listing():
    items = blankstyle.listing_products(read("blankstyle_jerzees_listing.html"), "https://www.blankstyle.com")
    got = classify_all([(t, u) for u, t in items])
    assert {"29M", "21M", "29L", "29P", "601RR", "IC46B"} <= set(got)
    assert base.RUN["unmatched"] == []
    # Known gap: in do titles mein 'T-Shirt'/'Tee' nahi, isliye t-shirt filter skip karta hai (GAP_REPORT mein)
    skipped = " ".join(base.RUN["skipped"])
    assert "21BR" in skipped and "88WVR" in skipped
