"""Phase 8: Next Level, Hanes, Port & Company. Asli saved listings (tests/fixtures/*_nl_*, *_hn_*, *_pc_*) se."""
import json
from pathlib import Path

from app.normalize import is_tshirt, match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
NL, HN, PC = "Next Level", "Hanes", "Port & Company"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(brand, items):
    """[(title, url, category)] ko us brand ke run ki tarah classify karo -> {style: count}."""
    base.reset_run(brand)
    out = {}
    for title, url, cat in items:
        s = base.classify(title, url, cat)
        if s:
            out[s] = out.get(s, 0) + 1
    return out


# ---------- Next Level ----------
def test_next_level_aliases():
    assert match_brand("Next Level N6210 Unisex CVC Crewneck T-Shirt") == NL
    assert match_style("Next Level N6210 Unisex CVC Crewneck T-Shirt") == "6210"                   # Ninja 'N'
    assert match_style("/next-level/t-shirts/next-level-nl7610-womens-heavyweight-boxy-tee") == "7610"   # ShirtSpace 'NL'
    assert match_style("Unisex CVC Long-Sleeve T-Shirt 6211NL /nextlevel-6211NL.html") == "6211"   # Jiffy 'NL' suffix
    assert match_style("Women's Heavyweight Boxy T-Shirt 7610J1 /nextlevel-7610J1.html") == "7610" # Jiffy 'J1'
    assert match_style("Next Level 3600SW Unisex Soft Wash T-Shirt") == "3600SW"                    # soft wash alag
    assert match_style("Next Level 7410S Adult Power Crew T-Shirt") == "7410S"
    assert norm_size("M", "3310") == "YM" and norm_size("S", "3712") == "YS"                       # youth_styles


def test_next_level_jiffy_crew_titles_and_sweatshirts():
    items = jiffy.listing_products(read("jiffy_nl_listing.html"))
    got = classify_all(NL, [(f"{n} {sku}", u, "") for u, n, sku in items])
    assert {"3600", "6210", "6010", "6200", "1540", "6240", "3605", "6760", "3312"} <= set(got)    # 'Crew' / 'V' / 'Dolman'
    assert base.RUN["unmatched"] == []
    skipped = " ".join(base.RUN["skipped"])
    assert "exclude_styles: 9000" in skipped                                                       # French Terry Raglan Crew
    assert "Hoodie" in skipped and "Tank" in skipped


def test_next_level_blankstyle_listing():
    items = blankstyle.listing_products(read("blankstyle_nl_listing.html"), "https://www.blankstyle.com")
    got = classify_all(NL, [(t, u, "") for u, t in items])
    assert {"3600", "6210", "3310", "6710", "6730", "3712", "6051", "3605"} <= set(got)            # Crew / Scoop / Princess
    assert base.RUN["unmatched"] == []
    assert "5080" not in got and "1580" not in got                                                 # crop skip


def test_next_level_ninja_collection():
    prods = json.loads(read("ninja_nl_collection.json"))["products"]
    got = classify_all(NL, [(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                            shopify.category_of(p)) for p in prods])
    assert {"6210", "3600", "6010", "1510", "3900", "3310", "3601"} <= set(got)
    assert "1533" not in got and "6021" not in got and "5040" not in got                          # tank, hoody, sleeveless
    assert base.RUN["unmatched"] == []


def test_excluded_code_without_alias_is_skipped_not_unmatched():
    # Ninja ka asli title: shabd jude hue ("RacerbackTank"), isliye t-shirt filter paar; 6933 exclude_styles se skip
    base.reset_run(NL)
    t = "Next Level Next Level 6933 Ladies' French Terry RacerbackTank"
    assert base.classify(t, "https://ninjatransfers.com/products/next-level-6933", "T-Shirts") is None
    assert base.RUN["unmatched"] == [] and base.RUN["found"] == 0
    assert any("exclude_styles: 6933" in s for s in base.RUN["skipped"])


# ---------- Hanes ----------
def test_hanes_aliases():
    assert match_style("Hanes 5250T Men's Authentic-T T-Shirt") == "5250"                          # T = tagless, tall nahi
    assert norm_size("L", "5250") == "L"
    assert match_style("Hanes H5590 Men's Authentic-T Pocket T-Shirt") == "5590"                   # 'H' prefix
    assert match_style("/hanes/t-shirts/hanes-h5180r-unisex-retro-beefy-t-shirt") == "5180R"
    assert match_style("Hanes 5190 Beefy-T with Pocket") == "5190P"
    assert match_style("Hanes 5450 Authentic Tagless Youth T-shirt") == "54500"
    assert match_style("/hanes/t-shirts/hanes-4820-b-tech-tee") == "4820"
    assert match_style("Hanes 518T Men's Tall Beefy-T") == "518T" and norm_size("L", "518T") == "LT"   # tall
    assert norm_size("M", "54500") == "YM" and norm_size("M", "498Y") == "YM"                     # youth


def test_hanes_title_without_brand_name():
    # Blankstyle: "S04V Nano-T Women's V Neck T Shirts" + sku S04V, title/URL mein "Hanes" nahi
    title, url = "S04V Nano-T Women's V Neck T Shirts S04V", "https://www.blankstyle.com/s04v-nano-t-womens-v-neck-t-shirt"
    assert match_style(title) is None                                   # brand pata nahi -> pehle jaisa None
    assert match_style(title, HN, need_alias=False) == "S04V"
    base.reset_run(HN)
    assert base.classify(title, url, "") == "S04V" and base.RUN["unmatched"] == []
    base.reset_run(NL)                                                   # Next Level pe trust_listing nahi
    assert base.classify("Mystery Crew 6010", "https://x.test/p/mystery", "") is None
    assert len(base.RUN["unmatched"]) == 1


def test_hanes_jiffy_and_blankstyle_titles():
    assert is_tshirt("Men's Tall Beefy-T®", "", ["beefy t"]) and not is_tshirt("Men's Tall Beefy-T®")
    items = jiffy.listing_products(read("jiffy_hn_listing.html"))
    got = classify_all(HN, [(f"{n} {sku}", u, "") for u, n, sku in items])
    assert {"518T", "5480", "S04V", "5280", "5180", "4820"} <= set(got)
    assert "P170" not in got and base.RUN["unmatched"] == []                                       # hoodie, scrubs skip
    items = blankstyle.listing_products(read("blankstyle_hn_listing.html"), "https://www.blankstyle.com")
    got = classify_all(HN, [(t, u, "") for u, t in items])
    assert {"5180", "482L", "4830", "54500", "5190P", "BT100", "GDH250"} <= set(got)
    assert base.RUN["unmatched"] == []


# ---------- Port & Company ----------
def test_port_company_pc_not_stripped():
    assert match_brand("Port & Co PC54 Core Cotton Tee") == PC
    assert match_style("Port & Co PC54 Core Cotton Tee") == "PC54"                                 # 'PC' code ka hissa
    assert match_style("Port & Co PC54Y Youth Core Cotton Tee") == "PC54Y"
    assert match_style("Port & Co PC54LS Long Sleeve Core Cotton Tee") == "PC54LS"
    assert match_style("Port & Company LPC54 Ladies 5.4-oz Cotton T-Shirt") == "LPC54"
    assert match_style("Unisex Core Cotton Tee PC54 /portcompany-PC54.html") == "PC54"             # Jiffy
    assert match_style("Port & Co 54 Tee") is None                                                 # bare number alias nahi
    assert norm_size("M", "PC54Y") == "YM" and norm_size("XL", "PC55LST") == "XLT"                # youth, tall_styles
    assert norm_size("XL", "PC54") == "XL"
    assert match_color("Jet Black") == "Black"


def test_port_company_skips():
    for t in ("Port & Co PC54H Core Cotton Pullover Hooded Tee", "Port & Co PC54SL Core Cotton Sleeveless Tee",
              "Port & Company Mock Turtleneck PC61M", "Port & Co PC450TD Toddler Fan Favorite Tee",
              "Port & Co PC78H Core Fleece Pullover Hooded Sweatshirt"):
        assert not is_tshirt(t), t


def test_port_company_listings():
    prods = json.loads(read("ninja_pc_collection.json"))["products"]
    got = classify_all(PC, [(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                            shopify.category_of(p)) for p in prods])
    assert {"PC54", "PC54Y", "PC55LST", "LPC450V", "PC61LSPT", "PC099"} <= set(got)
    assert "PC78H" not in got and base.RUN["unmatched"] == []
    items = base.itemlist_items(read("shirtspace_pc_listing.html"), "https://www.shirtspace.com")
    got = classify_all(PC, [(n, shirtspace.strip_product_id(u), "") for u, n in items])
    assert {"PC380", "PC54", "PC55", "PC54LS"} <= set(got) and base.RUN["unmatched"] == []


# ---------- colours ----------
def test_near_black_names_skipped():
    for name in ("Graphite Black", "Heather Black", "Black Heather", "Vintage Black", "Washed Black"):
        assert match_color(name) is None, name
