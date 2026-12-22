"""Phase 7: Comfort Colors. Asli saved listings (tests/fixtures/*_cc_*) se alias mapping, pocket/youth alag, skip rules."""
import json
from pathlib import Path

from app.normalize import NEAR_COLORS, is_tshirt, match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
CC = "Comfort Colors"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(items):
    """[(title, url)] ko Comfort Colors run ki tarah classify karo -> {style: count}."""
    base.reset_run(CC)
    out = {}
    for title, url in items:
        s = base.classify(title, url, "")
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def test_aliases_from_real_site_names():
    assert match_brand("Comfort Colors C1717 Adult Heavyweight T-Shirt") == CC
    assert match_style("Comfort Colors C1717 Adult Heavyweight T-Shirt") == "1717"                  # Ninja 'C'
    assert match_style("Unisex Heavyweight Color Blast T-Shirt CC1745 /comfortcolors-CC1745.html") == "1745"   # Jiffy 'CC'
    assert match_style("Comfort Colors 6030CC Adult Heavyweight Pocket T-Shirt") == "6030"          # 'CC' suffix
    assert match_style("/comfort-colors/t-shirts/comfort-colors-c4410-unisex-garment-dyed-long-sleeve-pocket-t-shirt") == "4410"
    assert match_style("Comfort Colors 1717 Garment Dyed Heavyweight Plain T-Shirt") == "1717"      # Blankstyle
    assert match_style("Comfort Colors C1717 Tee", "Gildan") is None and match_style("Gildan G500", CC) is None


def test_pocket_youth_women_lightweight_separate():
    styles = {match_style(t) for t in (
        "Comfort Colors C1717 Heavyweight T-Shirt", "Comfort Colors 6030CC Heavyweight Pocket T-Shirt",
        "Comfort Colors C6014 Heavyweight Long-Sleeve T-Shirt", "Comfort Colors C4410 Long-Sleeve Pocket T-Shirt",
        "Comfort Colors C9018 Youth Midweight T-Shirt", "Comfort Colors 1745Y Youth Colorblast T-Shirt",
        "Comfort Colors 3023CL Women's Boxy T-Shirt", "Comfort Colors 2717L Women's Pima Cotton T-Shirt",
        "/comfort-colors/t-shirts/comfort-colors-c4017-4-8-oz-adult-tee")}
    assert styles == {"1717", "6030", "6014", "4410", "9018", "1745Y", "3023CL", "2717L", "4017"}


def test_youth_sizes():
    assert norm_size("M", "9018") == "YM" and norm_size("XS", "9018") == "YXS"     # settings youth_styles
    assert norm_size("L", "1745Y") == "YL"
    assert norm_size("M", "1717") == "M" and norm_size("XXS", "9018") == "XXS"     # XXS ab valid size (S&S import); youth rule sirf XS-XL pe


def test_colors_garment_dyed():
    NEAR_COLORS.clear()
    assert match_color("Black") == "Black" and match_color("WHITE") == "White"
    for name in ("Washed Black", "Pepper", "Graphite", "Ivory", "Chili Pepper", "White Wash"):
        assert match_color(name) is None, name
    assert {"Washed Black", "White Wash"} <= NEAR_COLORS                             # near_colors log


def test_ninja_cc_collection():
    prods = json.loads(read("ninja_cc_collection.json"))["products"]
    base.reset_run(CC)
    got = {}
    for p in prods:
        s = base.classify(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                          shopify.category_of(p))
        if s:
            got[p["handle"]] = s
    assert set(got.values()) == {"1717", "9018", "6014", "4410", "6030", "1745", "1745Y", "3023CL"}
    assert "comfort-colors-c9360" not in got                                         # tank
    assert "comfort-colors-1567" not in got and "comfort-colors-1566" not in got     # hoodie, crewneck sweatshirt
    assert base.RUN["unmatched"] == []


def test_blankapparel_cc_listing():
    items = base.itemlist_items(read("blankapparel_cc_listing.html"), "https://www.blankapparel.com")
    got = classify_all([(n, u) for u, n in items])
    assert set(got) == {"1717", "6030", "6014", "9018", "4410", "1745", "3023CL", "1745Y", "6045", "2717", "2717L"}
    assert base.RUN["unmatched"] == []


def test_shirtspace_cc_listing():
    items = base.itemlist_items(read("shirtspace_cc_listing.html"), "https://www.shirtspace.com")
    got = classify_all([(n, shirtspace.strip_product_id(u)) for u, n in items])
    assert {"1717", "6014", "9018", "3023CL", "6030", "1745", "4410", "1745Y", "6045", "3199", "4017"} == set(got)
    assert base.RUN["unmatched"] == []


def test_jiffy_cc_listing():
    items = jiffy.listing_products(read("jiffy_cc_listing.html"))
    got = classify_all([(f"{n} {sku}", u) for u, n, sku in items])
    assert {"1717", "6014", "9018", "3023CL", "1745", "4410", "1745Y", "2717L", "2717", "6030", "6045"} == set(got)
    assert base.RUN["unmatched"] == []                                               # hoodie, cap, tote, tank skip


def test_blankstyle_cc_listing():
    items = blankstyle.listing_products(read("blankstyle_cc_listing.html"), "https://www.blankstyle.com")
    got = classify_all([(t, u) for u, t in items])
    # "6030 Comfort Colors - Pigment-Dyed Short Sleeve Shirt with a Pocket" ab t-shirt (SHIRT_PHRASES)
    assert {"1717", "6014", "4410", "1745", "9018", "3023CL", "1745Y", "2717L", "2717", "6030"} == set(got)
    assert base.RUN["skipped"] == []


def test_shirt_phrases():
    assert is_tshirt("6030 Comfort Colors - Pigment-Dyed Short Sleeve Shirt with a Pocket")
    assert is_tshirt("Comfort Colors Long Sleeve Shirt") and is_tshirt("Heavyweight Pocket Shirt")
    for title in ("Comfort Colors Crewneck Sweatshirt", "Jerzees Polo Shirt", "Short Sleeve Polo Shirt",
                  "Button Down Short Sleeve Shirt", "Woven Short Sleeve Shirt", "Short Sleeve Dress Shirt",
                  "Hooded Long Sleeve Shirt", "Tank Shirt with a Pocket"):
        assert not is_tshirt(title), title                                           # exclude pehle, hamesha skip
    assert not is_tshirt("Comfort Colors Shirt")                                     # sirf 'shirt' kaafi nahi
