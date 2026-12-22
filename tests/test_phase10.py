"""
Phase 10: Fruit of the Loom + LAT. Asli saved pages se chhote fixtures
(tests/fixtures/*_lat_*, *_fotl_*, blankstyle_fotl_4930.html, ninja_lat_collection.json).
Kahan kaunsa brand hai (live check):
  LAT              : Ninja, Blank Apparel, ShirtSpace, Jiffy (Blankstyle pe nahi)
  Fruit of the Loom: Blankstyle (1 product, 4930); ShirtSpace + Jiffy pe brand page hai par 0 products; Ninja / Blank Apparel pe nahi
"""
import json
from datetime import datetime
from pathlib import Path

from app import config, pipeline
from app.normalize import NEAR_COLORS, is_tshirt, match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
FOTL, LAT = "Fruit of the Loom", "LAT"
NEW = {FOTL, LAT}
BS = "https://www.blankstyle.com"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(brand, items):
    """
    [(title, url, category)] ko us brand ke run ki tarah classify karo -> {style: count}.
    Fixtures brand ki apni listing se hain, isliye from_listing = True (items_for jaisa).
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
def test_brand_aliases_on_real_texts():
    # Fruit of the Loom: poora naam, slug, Blankstyle ka "fruit-loom", "FOTL" (poora shabd)
    assert match_brand("Fruit of the Loom Heavy Cotton HD Long Sleeve T-shirt 4930") == FOTL            # Blankstyle title
    assert match_brand("/4930-fruit-loom-heavy-cotton-hd-long-sleeve-t-shirt") == FOTL                  # Blankstyle URL
    assert match_brand("/fruit-of-the-loom/t-shirts/2228-fruit-of-the-loom-3931-adult-hd-cotton-t-shirt") == FOTL
    assert match_brand("FOTL 3930R Heavy Cotton HD") == FOTL and match_brand("fotl") == FOTL
    # LAT: Ninja title, ShirtSpace slug, Blank Apparel path (title mein brand nahi), Jiffy URL, "LAT Apparel"
    assert match_brand("LAT 6901 Men's Fine Jersey T-Shirt") == LAT
    assert match_brand("/lat/t-shirts/2370-lat-6901-unisex-fine-jersey-t-shirt") == LAT
    assert match_brand("/t-shirts/short-sleeve-t-shirts/l-a-t-apparel/6901-fine-jersey-t-shirt") == LAT
    assert match_brand("Unisex Fine Jersey T-Shirt 6901 https://www.jiffy.com/lat-6901.html") == LAT
    assert match_brand("LAT Apparel Fine Jersey Tee") == LAT and match_brand("L-A-T Apparel") == LAT
    assert match_brand("Gildan 5000 Heavy Cotton T-Shirt") == "Gildan"                                   # purane brand waise hi


def test_lat_and_fruit_do_not_match_inside_other_words():
    # "lat" sirf poora shabd: flat / platinum / latte / plate jaise shabdon mein nahi (ShirtSpace pe asli /platinum brand hai)
    for text in ("Platinum", "Flat", "Latte", "Plate", "Slate", "Chocolate", "Flatlock seams", "Latitude Tee", "Lattice",
                 "Template", "Escalate", "Flat Bill Hats", "/platinum/t-shirts/123-platinum-fine-jersey-tee",
                 "Platinum 6901 Fine Jersey Tee", "Relate Tee", "Collate"):
        assert match_brand(text) != LAT, text
    assert match_style("Platinum 6901 Fine Jersey T-Shirt", LAT) is None                                  # brand alias nahi -> style nahi
    assert match_style("Flat 6901 Tee", LAT) is None
    # Akela "fruit" alias nahi
    for text in ("Fruit Punch Tee", "Fruit Basket", "Fruit of the Vine Tee", "Loom Tee", "Fruitful Tee"):
        assert match_brand(text) != FOTL, text


def test_no_old_brand_fixture_matches_new_brands():
    """Phase 1-9 ke saare saved listings (Ninja / BA / ShirtSpace / Jiffy / Blankstyle): na LAT, na Fruit of the Loom."""
    texts = []
    for f in sorted(FX.glob("*listing*.html")) + sorted(FX.glob("ninja_*.json")):
        if "_lat_" in f.name or "_fotl_" in f.name:
            continue
        raw = read(f.name)
        if f.suffix == ".json":
            data = json.loads(raw)
            items = [f"{p.get('vendor', '')} {p['title']} /products/{p['handle']}"
                     for p in (data.get("products", []) if isinstance(data, dict) else [])]
        elif f.name.startswith("jiffy"):
            items = [f"{n} {sku} {u}" for u, n, sku in jiffy.listing_products(raw)]
        elif f.name.startswith("blankstyle"):
            items = [f"{t} {u}" for u, t in blankstyle.listing_products(raw, BS)]
        else:
            items = [f"{n} {u}" for u, n in base.itemlist_items(raw, "https://www.shirtspace.com")]
        texts += [(f.name, t) for t in items]
    assert len(texts) > 100                                   # khaali loop nahi
    for name, text in texts:
        assert match_brand(text) not in NEW, (name, text)


# ---------- style numbers ----------
def test_lat_style_spellings_one_example_per_site():
    # (text, style): Ninja / Blank Apparel / ShirtSpace / Jiffy ke asli title ya URL
    same = {
        "3520": ["LAT 3520 Relaxed Crew Tee", "/t-shirts/short-sleeve-t-shirts/l-a-t-apparel/3520-relaxed-crew-t-shirt",
                 "/lat/t-shirts/lat-3520-unisex-boxy-jersey-t-shirt", "Relaxed Crew Tee 3520J1 /lat-3520J1.html"],
        "3502": ["LAT 3502 Women's Relaxed Vintage Wash Tee", "/l-a-t-apparel/3502-womens-relaxed-vintage-wash-t-shirt",
                 "/lat/t-shirts/lat-l3502-womens-vintage-wash-t-shirt",
                 "Women's Relaxed Vintage Wash T-Shirt 3502LA /lat-3502LA.html"],
        "3518": ["LAT 3518 Women's Boxy Tee", "/l-a-t-apparel/3518-womens-boxy-t-shirt",
                 "/lat/t-shirts/lat-3518-womens-boxy-jersey-t-shirt", "Women's Boxy T-Shirt 3518J1 /lat-3518J1.html"],
        "3519": ["/lat/t-shirts/lat-l3519-womens-hi-lo-tee", "Women's Hi-Lo Tee 3519 /lat-3519.html"],
        "6906": ["/l-a-t-apparel/6906-unisex-heavyweight-tee", "/lat/t-shirts/lat-lat6906-unisex-luxury-heavy-tee"],
        "LA3530": ["/lat/t-shirts/lat-la3530-ladies-baseball-tee", "Women's Baseball T-Shirt LA3530 /lat-LA3530.html"],
        "L3508": ["/lat/t-shirts/lat-l3508-ladies-relaxed-long-sleeve",
                  "Women's Relaxed Fine Jersey Long Sleeve Tee 3508J1 /lat-3508J1.html"],
        "6901": ["LAT 6901 Men's Fine Jersey T-Shirt", "/l-a-t-apparel/6901-fine-jersey-t-shirt",
                 "/lat/t-shirts/lat-6901-unisex-fine-jersey-t-shirt", "Unisex Fine Jersey T-Shirt 6901 /lat-6901.html"],
    }
    for style, texts in same.items():
        for text in texts:
            assert match_style(text, LAT) == style, (style, text)


def test_lat_lookalike_styles_stay_separate():
    # ShirtSpace pe dono maujood: L3508 (relaxed long sleeve) vs 3508 (fine jersey long sleeve); L6901ECO (CVC) vs 6901ECO (eco tee)
    assert match_style("/lat/t-shirts/lat-3508-womens-fine-jersey-long-sleeve-tee", LAT) == "3508"
    assert match_style("/lat/t-shirts/lat-l3508-ladies-relaxed-long-sleeve", LAT) == "L3508"
    assert match_style("/lat/t-shirts/lat-6901eco-unisex-eco-tee", LAT) == "6901ECO"
    assert match_style("/lat/t-shirts/lat-l6901eco-unisex-cvc-recycled-blend-t-shirt", LAT) == "L6901ECO"
    assert match_style("Unisex Eco Tee 6901ECO /lat-6901ECO.html", LAT) == "6901ECO"                    # Jiffy
    assert match_style("LAT 6901 Men's Fine Jersey T-Shirt", LAT) == "6901"                               # 6901ECO se alag
    assert match_style("/lat/t-shirts/lat-6934-unisex-gameday-mashup-lng-slv", LAT) == "6934"             # 3534 / 6934 alag
    assert match_style("/lat/t-shirts/lat-3534-womens-gameday-mashup-lng-slv", LAT) == "3534"
    # style table whitelist hai: dusre brand ka ya ajeeb code nahi
    assert match_style("LAT 5000 Heavy Cotton Tee", LAT) is None
    assert match_style("Gildan 5000 Heavy Cotton T-Shirt", LAT) is None


def test_fruit_of_the_loom_styles():
    assert match_style("Fruit of the Loom Heavy Cotton HD Long Sleeve T-shirt 4930", FOTL) == "4930"
    assert match_style("/4930-fruit-loom-heavy-cotton-hd-long-sleeve-t-shirt", FOTL) == "4930"
    assert match_style("/fruit-of-the-loom/t-shirts/2228-fruit-of-the-loom-3931-adult-hd-cotton-t-shirt", FOTL) == "3931"
    assert match_style("Hanes 4930 Tee", FOTL) is None                                                  # brand alias nahi
    # purane brands ke style waise hi
    assert match_style("Gildan G500 Heavy Cotton T-Shirt") == "5000"
    assert match_style("Next Level N6210 Unisex CVC Crewneck T-Shirt") == "6210"


def test_youth_sizes_for_lat_youth_styles():
    for style in ("2616", "6101", "6102", "6130", "6137", "6201"):
        assert [norm_size(s, style) for s in ("XS", "S", "M", "L", "XL")] == ["YXS", "YS", "YM", "YL", "YXL"], style
    assert norm_size("M", "6901") == "M" and norm_size("M", "3516") == "M"                              # adult / women's
    assert norm_size("2XL", "6901") == "2XL"


# ---------- listings (asli pages) ----------
def test_ninja_lat_collection():
    got = classify_all(LAT, ninja_items("ninja_lat_collection.json"))
    assert set(got) == {"6937", "6901", "6137", "6101", "3537", "3516", "3507", "6918", "3520", "6902", "6201", "3502",
                        "3518", "6904"}
    assert all(n == 1 for n in got.values()) and base.RUN["unmatched"] == []
    assert len(base.RUN["skipped"]) == 12                                                               # 9 fleece + dress + 2 tanks
    skipped = " ".join(base.RUN["skipped"])
    for code in ("3522", "2692", "3592", "6925", "6935", "6926", "2225", "2296", "3536", "3525", "6927", "6936"):
        assert f"LAT {code} " in skipped, code


def test_blank_apparel_lat_listing():
    items = base.itemlist_items(read("blankapparel_lat_listing.html"), "https://www.blankapparel.com")
    got = classify_all(LAT, [(n, u, "") for u, n in items])
    assert set(got) == {"6901", "6101", "3537", "3516", "6937", "6201", "3502", "3518", "6902", "3507", "6918", "3520",
                        "6904", "6137", "6102", "6906"}
    assert base.RUN["unmatched"] == []
    assert any("T-Shirt Dress" in s for s in base.RUN["skipped"]) and len(base.RUN["skipped"]) == 1  # 3522 dress


def test_shirtspace_lat_listing_two_pages():
    items = base.itemlist_items(read("shirtspace_lat_listing.html"), "https://www.shirtspace.com")
    got = classify_all(LAT, [(n, shirtspace.strip_product_id(u), "") for u, n in items])
    assert set(got) == {"6901", "6101", "6201", "2616", "3516", "L3508", "6918", "3520", "3502", "3537", "3518", "3507",
                        "6904", "6902", "6102", "3616", "3519", "6934", "6906", "6930", "6130", "LA3530", "3534", "3508",
                        "L6901ECO", "6901ECO"}
    assert base.RUN["unmatched"] == [] and len(base.RUN["skipped"]) == 3
    skipped = " ".join(base.RUN["skipped"])
    assert "3525" in skipped and "3522" in skipped and "6917" in skipped                                # fleece, dress, hooded


def test_jiffy_lat_listing():
    items = jiffy.listing_products(read("jiffy_lat_listing.html"))
    got = classify_all(LAT, [(f"{n} {sku}", u, "") for u, n, sku in items])
    assert set(got) == {"6901", "6201", "3516", "6930", "6101", "6902", "6918", "3520", "3507", "6937", "6904", "3537",
                        "3502", "L3508", "3518", "3830", "3816", "3817", "3519", "6901ECO", "LA3530", "6137", "2616",
                        "3616", "LA6911", "3837", "3832", "3833"}
    assert base.RUN["unmatched"] == [] and len(base.RUN["skipped"]) == 2
    skipped = " ".join(base.RUN["skipped"])
    assert "Cover-Up" in skipped and "Hooded" in skipped


def test_blankstyle_fruit_of_the_loom_listing_and_empty_pages():
    items = blankstyle.listing_products(read("blankstyle_fotl_listing.html"), BS)
    got = classify_all(FOTL, [(t, u, "") for u, t in items])
    assert got == {"4930": 1} and base.RUN["unmatched"] == []
    # ShirtSpace Fruit of the Loom: brand page hai par ItemList khaali (0 products) -> koi item nahi, koi error nahi
    assert base.itemlist_items(read("shirtspace_fotl_empty_listing.html"), "https://www.shirtspace.com") == []


# ---------- colours ----------
def test_true_black_white_names_only():
    values = {v for p in json.loads(read("ninja_lat_collection.json"))["products"] for o in p["options"]
              if "colo" in o["name"].lower() for v in o["values"]}
    assert {v.lower() for v in values if match_color(v)} == {"black", "white"}                          # Ninja: sirf asli black / white
    assert {"Black Leopard", "Blended Black", "Washed Black", "BLACK/ WHITE", "White Reptile"} <= values  # baaki sab near (match nahi)
    assert match_color("Black") == "Black" and match_color("WHITE") == "White"


def test_near_colors_not_matched():
    near = ["BLACK/ WHITE", "VN HTHR/ BLD WHT", "Blended Black", "Blended White", "Black Leopard", "White Reptile",
            "Black Reptile", "Washed Black", "Washed Jet Black", "Washed White", "Bamboo Blackout", "Cardinal Blackout",
            "Black Heather"]
    NEAR_COLORS.clear()
    for name in near:
        assert match_color(name) is None, name
    assert set(near) <= NEAR_COLORS                                                                      # report mein jaate hain


# ---------- Blankstyle 4930: asli price table ----------
def test_fotl_4930_rows_and_cart_tiers():
    html = read("blankstyle_fotl_4930.html")
    assert set(blankstyle.page_colors(html)) == {"Black", "White"}                                      # Black Heather nahi
    assert blankstyle.hidden_tiers(html) == 0 and not blankstyle.login_required(html)
    assert blankstyle.parse_bulk_table(html)[0] == ("S-XL", "6.94", [("100", "6.59"), ("250", "6.38"), ("500", "6.24"),
                                                                   ("1500", "6.03"), ("3000", "5.82")])
    listing = blankstyle.build_listing(f"{BS}/4930-fruit-loom-heavy-cotton-hd-long-sleeve-t-shirt",
                                       {"Black": ("Black", html), "White": ("White", html)}, "4930")
    rows, notes = pipeline.rows_for_listing({"id": "COMP005", "brand": FOTL}, listing, datetime(2024, 1, 1))
    assert {r["color"] for r in rows} == {"Black", "White"} and {r["style_no"] for r in rows} == {"4930"}
    one = {(r["color"], r["size"]): str(r["price"]) for r in rows if r["quantity"] == 1}
    assert len(one) == 12 and one[("Black", "M")] == "6.94" and one[("White", "2XL")] == "8.61" and one[("Black", "3XL")] == "9.64"
    tiers = {r["quantity"]: str(r["price"]) for r in rows if r["color"] == "White" and r["size"] == "M"}
    assert tiers == {1: "6.94", 16: "6.59", 40: "6.38", 81: "6.24", 249: "6.03", 516: "5.82"}         # cart value -> quantity


# ---------- config: sirf jo combos maujood hain ----------
def test_brand_urls_only_for_listed_combos():
    expect = {
        "ninja": {LAT: "https://ninjatransfers.com/collections/lat-shirts"},
        "blankapparel": {LAT: "https://www.blankapparel.com/t-shirts/l-a-t-apparel"},
        "shirtspace": {FOTL: "https://www.shirtspace.com/fruit-of-the-loom/t-shirts", LAT: "https://www.shirtspace.com/lat/t-shirts"},
        "jiffy": {FOTL: "https://www.jiffy.com/brands/fruit-of-the-loom/t-shirts", LAT: "https://www.jiffy.com/brands/lat/t-shirts"},
        "blankstyle": {FOTL: "https://www.blankstyle.com/fruit-of-the-loom-t-shirts"},
    }
    for key, want in expect.items():
        cfg = config.competitor(key)
        assert {b: u for b, u in cfg["brand_urls"].items() if b in NEW} == want, key
        for brand in NEW - set(want):                                                                    # "not listed" -> run skip
            assert config.brand_cfg(cfg, brand) is None, (key, brand)
        for brand, url in want.items():
            assert config.brand_cfg(cfg, brand)["brand_url"] == url


# ---------- t-shirt filter ----------
def test_new_exclude_words_match_whole_words_only():
    # dress / cover up / bodysuit / onesie / creeper / romper: poora shabd (ya plural) hi, kisi aur shabd ke andar nahi
    for title in ("LAT Address Label Fine Jersey Tee", "LAT Dressy Fine Jersey T-Shirt", "LAT Dressing Room Tee",
                  "LAT Dresser Print Tee", "LAT Cover Upgrade Fine Jersey Tee", "LAT Discover Up Tee",
                  "LAT Onesies4Life Tee", "LAT Creeperz Club Tee",
                  "LAT Bodysuiting Fabric Tee", "LAT Rompers4All Tee"):
        assert is_tshirt(title), title
    # category / URL path mein bhi wahi rule
    assert is_tshirt("", "t-shirts /lat/t-shirts/123-lat-address-book-tee")
    assert is_tshirt("", "t-shirts /lat/t-shirts/123-lat-dressy-fine-jersey-tee")
    # asli shabd (aur plural / apostrophe) abhi bhi skip
    for title in ("LAT Fine Jersey Tee Dress", "LAT Fine Jersey Tee Dresses", "LAT Women's V-Neck Cover-Up Tee",
                  "LAT Cover Ups Tee", "LAT Fine Jersey Bodysuit Tee", "LAT Fine Jersey Bodysuits Tee", "LAT Onesie Tee",
                  "LAT Onesies Tee", "LAT Creeper Tee", "LAT Creepers Tee", "LAT Romper Tee", "LAT Rompers Tee",
                  "LAT Women's Romper's Tee"):
        assert not is_tshirt(title), title
    assert not is_tshirt("", "t-shirts /lat/t-shirts/123-lat-v-neck-jersey-dress")                   # ShirtSpace 3522 slug


def test_excluded_products_and_kept_products():
    for title in ("LAT Women's V-Neck Fine Jersey T-Shirt Dress", "LAT Ladies' V-Neck Cover-Up", "LAT Infant Fine Jersey Bodysuit",
                  "LAT Baby Onesie Tee", "LAT Girls' Relaxed Fine Jersey Tank", "LAT Unisex Elevated Fleece Hoodie Sweatshirt",
                  "LAT Men's Hooded Raglan Long Sleeve Fine Jersey T-Shirt", "LAT Women's Cropped Tee", "LAT Polo Shirt",
                  "LAT Toddler Fine Jersey Tee", "Fruit of the Loom Heavy Cotton HD Hooded Sweatshirt"):
        assert not is_tshirt(title), title
    for title in ("LAT Youth Fine Jersey T-Shirt", "LAT Women's Fine Jersey T-Shirt", "LAT Youth Long Sleeve Fine Jersey Tee",
                  "LAT Women's Curvy Gameday Lace Up T-Shirt", "Fruit of the Loom Heavy Cotton HD Long Sleeve T-shirt"):
        assert is_tshirt(title), title
