"""
Phase 9: Shaka Wear, Smart Blanks, Lane Seven, Tultex. Asli saved listings se chhote fixtures
(tests/fixtures/*_sw_*, *_sb_*, *_l7_*, *_tx_*, blankstyle_shmhss.html).
Kahan kaunsa brand hai: Ninja / Jiffy sirf Tultex; Blank Apparel / ShirtSpace Shaka + Lane Seven + Tultex;
Blankstyle chaaron (Smart Blanks sirf Blankstyle pe).
"""
import json
from datetime import datetime
from pathlib import Path

from app import pipeline
from app.normalize import expand_sizes, is_tshirt, match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
SW, SB, L7, TX = "Shaka Wear", "Smart Blanks", "Lane Seven", "Tultex"
NEW = {SW, SB, L7, TX}
BS = "https://www.blankstyle.com"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(brand, items):
    """
    [(title, url, category)] ko us brand ke run ki tarah classify karo -> {style: count}.
    Sab fixtures brand ki apni listing (brand_url) se hain, isliye from_listing = True (items_for jaisa).
    """
    base.reset_run(brand)
    base.RUN["from_listing"] = True
    out = {}
    for title, url, cat in items:
        s = base.classify(title, url, cat)
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def ninja_items(name):
    """Ninja collection fixture -> [(vendor + title, product url, category)]."""
    prods = json.loads(read(name))["products"]
    return [(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
             shopify.category_of(p)) for p in prods]


# ---------- brand matching ----------
def test_new_brand_aliases():
    assert match_brand("Shaka Wear SHMHSS Adult 7.5 oz Max Heavyweight T-Shirt") == SW              # Blankstyle
    assert match_brand("/t-shirts/short-sleeve-t-shirts/shaka-wear/shmhss-max-heavyweight-t-shirt") == SW   # BA URL
    assert match_brand("Smart Blanks 402 MEN'S PREMIUM SIDE-SEAM TEE") == SB
    assert match_brand("Adult Premium Wholesale Heavyweight T-shirt /smart-blanks-m1200-adult-prem-heavy-wt-ss-tee") == SB
    assert match_brand("Lane Seven Apparel LS15001 Unisex Heavyweight T-Shirt") == L7
    assert match_brand("/lane-seven/t-shirts/lane-seven-ls15001-unisex-heavyweight-t-shirt") == L7
    assert match_brand("Tultex 202 Unisex Fine Jersey T-Shirt") == TX
    assert match_brand("Unisex Fine Jersey Tee 0202TC /tultex-0202TC.html") == TX                  # Jiffy


def test_short_words_do_not_match_a_brand():
    # Akela 'smart' / 'lane' / 'seven' / 'ls' alias nahi: LAT jaise chhote naam dusre shabdon mein bhi hote hain
    # (Phase 10: LAT ab asli brand hai, uska "LAT 6901 ..." test test_phase10.py mein; yahan baaki chhote naam)
    for t in ("Smart Fit Tee", "Seven Lane Highway Tee", "LS Long Sleeve Tee",
              "Shake It Off Tee", "Flat Hem Tee"):
        assert match_brand(t) is None, t


def test_new_brands_do_not_steal_old_brand_products():
    for name in ("ninja_nl_collection.json", "ninja_hn_collection.json", "ninja_pc_collection.json",
                 "ninja_jerzees_collection.json"):
        for title, url, _ in ninja_items(name):
            assert match_brand(f"{title} {url}") not in NEW, title
    for title, url, _ in ninja_items("ninja_tx_collection.json"):
        assert match_brand(f"{title} {url}") == TX, title


# ---------- style numbers ----------
def test_tultex_style_forms():
    # Canonical = Ninja / Blank Apparel number. ShirtSpace 'T202' (Aliases: 202), '0245TC' (Aliases: 245)
    assert match_style("/tultex/t-shirts/tultex-t202-unisex-fine-jersey-t-shirt", TX) == "202"     # ShirtSpace
    assert match_style("Unisex Fine Jersey Raglan Tee 0245TC /tultex-0245TC.html", TX) == "245"   # Jiffy
    assert match_style("Tultex 0213 Juniors Tee with a Tear-Away Tag 0213", TX) == "213"           # Blankstyle
    assert match_style("Tultex 1900 - Unisex Heritage Tee 1900TC", TX) == "1900"
    assert match_style("Tultex 245Y - Youth Raglan Tee 245YTC", TX) == "245Y"                       # youth raglan alag
    assert match_style("/tultex/t-shirts/tultex-245ytc-youth-raglan-t-shirt", TX) == "245Y"         # ShirtSpace 245YTC
    assert match_style("Combed Cotton T-Shirt 602J1 /tultex-602J1.html", TX) == "602"              # Jiffy J1
    assert match_style("Tultex 602CVC Combed CVC T-Shirt", TX) == "602CVC"                          # 'tc' suffix nahi
    assert match_style("Tultex 202LS Fine Jersey Long Sleeve T-Shirt", TX) == "202LS"
    assert match_style("Tultex 214LS Women's Fine Jersey T-Shirt", TX) == "214LS"


def test_other_brands_keep_their_codes():
    # Tultex ke t / 0 / tc rules sirf Tultex pe: purane brands waise hi
    assert match_style("Next Level N6210 Unisex CVC Crewneck T-Shirt") == "6210"
    assert match_style("Port & Co PC54 Core Cotton Tee") == "PC54"
    assert match_style("Lane Seven LS15001 Unisex Heavyweight T-Shirt") == "LS15001"               # 'LS' strip nahi
    assert match_style("Shaka Wear Retail SHMHO Men's Max Heavyweight Oversized T-Shirt") == "SHMHO"


def test_youth_sizes():
    assert norm_size("M", "235") == "YM" and norm_size("XS", "265") == "YXS" and norm_size("XL", "295") == "YXL"
    assert norm_size("M", "245Y") == "YM"
    assert norm_size("S", "SHSSY") == "YS" and norm_size("L", "SHRAGY") == "YL"
    assert norm_size("XL", "3502") == "YXL"
    assert norm_size("M", "202") == "M" and norm_size("M", "SHMHSS") == "M"                          # adult


# ---------- listings ----------
def test_ninja_tultex_collection():
    got = classify_all(TX, ninja_items("ninja_tx_collection.json"))
    assert {"202", "202LS", "235", "245", "246", "254", "602", "602CVC", "1900", "293", "299", "542"} <= set(got)
    assert base.RUN["unmatched"] == []
    skipped = " ".join(base.RUN["skipped"])
    for s in ("S105", "190", "340", "331", "260", "320Y", "400", "401"):                             # tank, fleece, hoodie, polo
        assert f"Tultex {s} " in skipped, s


def test_blankapparel_listings():
    def styles(fixture, brand):
        items = base.itemlist_items(read(fixture), "https://www.blankapparel.com")
        return classify_all(brand, [(n, u, "") for u, n in items])

    assert set(styles("blankapparel_sw_listing.html", SW)) == {"SHMHSS", "SHGDD", "MOL", "SHGD", "SHMHLS", "SHASS"}
    assert any("Cropped" in s for s in base.RUN["skipped"]) and base.RUN["unmatched"] == []          # MCS crop
    assert set(styles("blankapparel_l7_listing.html", L7)) == {"LS16005", "LST002", "LS15009", "LS15001"}
    assert base.RUN["unmatched"] == []                                                               # LS86000GD crop skip
    got = styles("blankapparel_tx_listing.html", TX)
    assert len(got) == 20 and {"241", "202", "245", "235", "213", "293", "516", "299"} <= set(got)
    assert base.RUN["unmatched"] == []


def test_shirtspace_listings():
    def styles(fixture, brand):
        items = base.itemlist_items(read(fixture), "https://www.shirtspace.com")
        return classify_all(brand, [(n, shirtspace.strip_product_id(u), "") for u, n in items])

    assert set(styles("shirtspace_sw_listing.html", SW)) == {"SHGD", "SHMHSS", "SHMHLS", "SHGDD", "SHASS", "MOL"}
    assert base.RUN["unmatched"] == []
    assert set(styles("shirtspace_l7_listing.html", L7)) == {"LST002", "LS16005", "LS15001", "LS15009"}
    got = styles("shirtspace_tx_listing.html", TX)                                                    # page 1 + 2
    assert {"202", "241", "290", "245", "235", "265", "293", "213", "516", "1900", "245Y", "254", "602CVC"} <= set(got)
    assert base.RUN["unmatched"] == []


def test_jiffy_tultex_listing():
    assert is_tshirt("Women's Slim Fit Fine Jersey V-Neck", "", ["v neck"])                         # 0214TC: tee shabd nahi
    items = jiffy.listing_products(read("jiffy_tx_listing.html"))
    got = classify_all(TX, [(f"{n} {sku}", u, "") for u, n, sku in items])
    assert {"202", "241", "245", "235", "214", "213", "602", "602CVC", "602W", "202LS", "214LS", "299"} <= set(got)
    assert got["602"] == 1                                                                           # 602J1
    assert base.RUN["unmatched"] == []
    skipped = " ".join(base.RUN["skipped"])
    assert "Fleece" in skipped and "Hoodie" in skipped and "Tank" in skipped


def test_blankstyle_listings():
    def styles(fixture, brand):
        items = blankstyle.listing_products(read(fixture), BS)
        return classify_all(brand, [(t, u, "") for u, t in items])

    got = styles("blankstyle_sw_listing.html", SW)
    assert {"SHMHSS", "SHGD", "SHVEE", "SHRAG", "SHSSY", "SHRAGY", "SHMHO", "SHGTL"} <= set(got)       # SHRAGY: 'Raglan'
    assert not {"MCS", "GMT", "SHGDC"} & set(got) and base.RUN["unmatched"] == []                     # crop, muscle
    got = styles("blankstyle_sb_listing.html", SB)
    assert {"402", "M1200", "501", "UH77", "3502", "4002", "MT600", "SB5300"} <= set(got)               # M1200: brand URL mein
    assert not {"4003", "T100"} & set(got) and base.RUN["unmatched"] == []                            # crop, tank
    got = styles("blankstyle_l7_listing.html", L7)
    assert set(got) == {"LST002", "LS16005", "LS15001", "LS15009", "LS15000", "LS24005"}
    assert base.RUN["unmatched"] == []
    got = styles("blankstyle_tx_listing.html", TX)
    assert {"241", "202", "207", "213", "290", "1900", "245Y", "214LS", "541", "602W", "254"} <= set(got)
    assert base.RUN["unmatched"] == []                       # "0254TC 254 / Men's Tri Blend Tee" (Tultex naam nahi)


# ---------- brand listing pe bharosa (from_listing) ----------
TRI = ("0254TC 254 / Men's Tri Blend Tee 0254TC", f"{BS}/0254tc-254-mens-tri-blend-tee")


def test_unbranded_title_needs_brand_listing():
    base.reset_run(TX)                                       # product_urls / direct: purana strict rule
    assert base.classify(*TRI) is None and len(base.RUN["unmatched"]) == 1
    base.reset_run(TX)
    base.RUN["from_listing"] = True                          # Tultex ki apni listing se
    assert base.classify(*TRI) == "254" and base.RUN["unmatched"] == []


def test_brand_listing_still_checks_style_and_other_brands():
    base.reset_run(TX)
    base.RUN["from_listing"] = True
    assert base.classify("Mystery Heavyweight Tee", f"{BS}/mystery-heavyweight-tee") is None   # style table mein nahi
    # Dusre brand ka naam: Tultex table ka '202' token hone par bhi Tultex NAHI banta
    assert base.classify("Port & Company PC54 Core Cotton Tee 202", f"{BS}/port-company-pc54-core-cotton-tee-202") is None
    assert base.classify("Gildan 5000 Heavy Cotton T-Shirt 290", f"{BS}/gildan-5000-heavy-cotton-t-shirt") is None
    assert len(base.RUN["unmatched"]) == 3                   # chupke se drop nahi, unmatched mein dikhte hain
    base.reset_run(SB)                                       # Smart Blanks listing pe Tultex product nahi ghusta
    base.RUN["from_listing"] = True
    assert base.classify("Tultex 202 Wholesale Cotton Plain T Shirt", f"{BS}/tultex-0202-unisex-tee") is None


def test_items_for_sets_listing_flag():
    base.reset_run(TX)
    base.items_for({"product_urls": ["https://x.test/p"]}, lambda cfg, client: iter([]), None)
    assert base.RUN["from_listing"] is False
    base.items_for({"brand_url": "https://x.test/tultex"}, lambda cfg, client: iter([]), None)
    assert base.RUN["from_listing"] is True


# ---------- colours ----------
def test_true_black_white_names():
    for name in ("Black", "BLACK", "White", "WHITE", "Solid Black", "Solid White", "Solid Black Triblend",
                 "Solid Black Tri Blend"):
        assert match_color(name) in ("Black", "White"), name


def test_near_colors_not_matched():
    for name in ("Cloud Black", "Vintage Black", "Vintage White", "Washed Black", "Mineral Black", "Shadow Black",
                 "Ash Black *pigment Dye", "Mineral Black * Pigment Dye", "Heather Black", "Black Heather",
                 "Black/ White", "White/ Black", "Vintage White/ Black"):
        assert match_color(name) is None, name


# ---------- Blankstyle SHMHSS: comma size list (tall sizes same table mein) ----------
def test_comma_size_labels():
    assert expand_sizes("S,M,L,XL,L TALL") == ["S", "M", "L", "XL", "LT"]
    assert expand_sizes("3XL TALL,4XL TALL") == ["3XLT", "4XLT"]                                     # 4XLT drop nahi
    assert expand_sizes("5XL TALL") == ["5XLT"] and expand_sizes("7XL") == ["7XL"]
    assert expand_sizes("3XL-4XL") == ["3XL", "4XL"] and expand_sizes("5XL-7XL") == ["5XL", "6XL", "7XL"]


def test_unparsed_size_label_is_reported_not_dropped():
    bad = []
    assert expand_sizes("S,M,9XL TALL", bad) == ["S", "M"] and bad == ["9XL TALL"]                   # hissa bhi report
    bad = []
    assert expand_sizes("2T-6T", bad) == [] and bad == ["2T-6T"]
    base.reset_run(SW)
    variants = base.variants_from_rows("Black", [("S-M", "5.00", []), ("Weird Size", "6.00", [])])
    assert [v.size_raw for v in variants] == ["S", "M"]
    assert base.RUN["issues"] == ["Black: size label 'Weird Size' samajh nahi aaya (row 'Weird Size'), skip"]


def test_blankstyle_shmhss_rows():
    html = read("blankstyle_shmhss.html")
    assert blankstyle.page_colors(html) == ["White", "Black"] or blankstyle.page_colors(html) == ["Black", "White"]
    assert blankstyle.hidden_tiers(html) == 0 and not blankstyle.login_required(html)
    base.reset_run(SW)
    listing = blankstyle.build_listing(f"{BS}/shaka-wear-shmhss-adult-75-oz-max-heavyweight-t-shirt",
                                       {"Black": ("Black", html)}, "SHMHSS")
    sizes = [v.size_raw for v in listing.variants]
    assert sizes == ["S", "M", "L", "XL", "LT", "XLT", "2XL", "2XLT", "3XL", "4XL", "3XLT", "4XLT",
                     "5XL", "5XLT", "7XL"]                                                           # koi size drop nahi
    assert base.RUN["issues"] == []
    rows, notes = pipeline.rows_for_listing({"id": "COMP005", "brand": SW}, listing, datetime(2024, 1, 1))
    assert not any("unknown size" in n for n in notes)
    one = {r["size"]: str(r["price"]) for r in rows if r["quantity"] == 1}
    assert one["M"] == "6.37" and one["LT"] == "6.37" and one["XLT"] == "7.83" and one["3XLT"] == "9.96"
    assert one["4XLT"] == "9.96" and one["5XL"] == "10.88" and one["5XLT"] == "11.28" and one["7XL"] == "11.53"
    assert all(r["style_no"] == "SHMHSS" and r["color"] == "Black" for r in rows)
    assert any(r["quantity"] > 1 for r in rows)                                                      # cart tiers bhi
