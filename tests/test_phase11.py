"""
Phase 11: Champion, AllPro, Augusta Sportswear, ComfortWash by Hanes, Independent Trading Co. x 5 competitor sites.
Fixtures = asli live pages se (brand pages / listings), chhote kiye hue: tests/fixtures/*_p11_*.
S&S style list (target) = S&S Excel mein Active + Black/White + t-shirt wale styles (COMP009 / COMP010 rows).
"""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

import import_ss_excel as imp
from app import config, pipeline
from app.db import Base, CompetitorPriceHistory as P
from app.normalize import (COMFORTWASH, NEAR_COLORS, brand_for_style, is_comfortwash_style, is_tshirt, match_brand, match_color,
                           match_style, norm_size)
from app.scrapers import base, blankstyle, jiffy, shirtspace, shopify
from app.scrapers.base import ScrapedListing, ScrapedVariant

FX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parent.parent
AP, AU, CH, CW, IN = "AllPro", "Augusta Sportswear", "Champion", COMFORTWASH, "Independent Trading Co."
NEW = [CH, AP, AU, CW, IN]
BS = "https://www.blankstyle.com"
BA = "https://www.blankapparel.com"
SS = "https://www.shirtspace.com"
SITES = ["ninja", "blankapparel", "shirtspace", "jiffy", "blankstyle"]

# S&S style numbers (Active, White/Black, t-shirt) jo DB mein COMP009 / COMP010 ke saath hain: comparison inhi pe hota hai
TARGET = {
    AP: {"48000", "48000L", "48000Y", "48400", "48400T", "48400Y"},
    AU: {"1790", "2600", "3065", "788", "790", "791"},
    CH: {"CC8C", "CH1000", "CH1081", "CH1751", "CHP130", "CHP160", "T105", "T425"},
    CW: {"GDH100", "GDH150", "GDH175", "GDH200", "GDH250"},
    IN: {"IND50TEE", "PRM180LST", "PRM180PT"},
}
# Live pages pe jo S&S styles mile (target ke andar): (brand, site) -> set
FOUND = {
    (AP, "ninja"): {"48000", "48000L", "48000Y", "48400", "48400Y"},
    (AP, "blankapparel"): TARGET[AP], (AP, "shirtspace"): TARGET[AP], (AP, "blankstyle"): TARGET[AP],
    (AP, "jiffy"): {"48000", "48000L", "48000Y", "48400", "48400Y"},
    (AU, "ninja"): {"1790", "788", "790", "791"},
    (AU, "blankapparel"): {"1790", "3065", "788", "790", "791"},
    (AU, "shirtspace"): {"1790", "3065", "791"},
    (AU, "jiffy"): {"1790", "788", "790", "791"},
    (AU, "blankstyle"): {"1790", "3065", "790", "791"},
    (CH, "ninja"): set(),
    (CH, "blankapparel"): TARGET[CH], (CH, "shirtspace"): TARGET[CH],
    (CH, "jiffy"): {"CC8C", "CH1000", "CH1081", "CH1751", "T105", "T425"},
    (CH, "blankstyle"): {"CH1000", "CH1081", "CHP130", "CHP160", "T105", "T425"},
    (CW, "ninja"): TARGET[CW], (CW, "blankapparel"): TARGET[CW], (CW, "shirtspace"): TARGET[CW],
    (CW, "blankstyle"): {"GDH100", "GDH150", "GDH175", "GDH250"},
    (IN, "ninja"): {"PRM180PT"}, (IN, "blankapparel"): {"PRM180LST", "PRM180PT"}, (IN, "shirtspace"): {"PRM180PT"},
    (IN, "jiffy"): {"PRM180LST", "PRM180PT"}, (IN, "blankstyle"): TARGET[IN],
}
BRAND_URLS = {
    "ninja": {CH: "https://ninjatransfers.com/collections/champion", AP: "https://ninjatransfers.com/collections/allpro",
                       AU: "https://ninjatransfers.com/collections/augusta-sportswear",
                       CW: "https://ninjatransfers.com/collections/comfortwash-by-hanes",
                       IN: "https://ninjatransfers.com/collections/independent-trading-co"},
    "blankapparel": {CH: f"{BA}/t-shirts/champion", AP: f"{BA}/t-shirts/allpro", AU: f"{BA}/t-shirts/augusta-sportswear",
                     CW: f"{BA}/t-shirts/comfortwash-by-hanes", IN: f"{BA}/t-shirts/independent-trading"},
    "shirtspace": {CH: f"{SS}/champion/t-shirts", AP: f"{SS}/allpro/t-shirts", AU: f"{SS}/augusta-sportswear/t-shirts",
                   CW: f"{SS}/comfortwash-by-hanes/t-shirts", IN: f"{SS}/independent-trading-co/t-shirts"},
    "jiffy": {CH: "https://www.jiffy.com/brands/champion/all-products", AP: "https://www.jiffy.com/brands/allpro/all-products",
              AU: "https://www.jiffy.com/brands/augusta-sportswear/t-shirts",
              IN: "https://www.jiffy.com/brands/independent-trading/all-products"},            # ComfortWash: All Brands pe nahi
    "blankstyle": {CH: f"{BS}/champion-clothing-t-shirts", AP: f"{BS}/allpro-t-shirts", AU: f"{BS}/augusta-sportswear-t-shirts",
                   CW: f"{BS}/comfort-wash-t-shirts", IN: f"{BS}/independent-trading-co"},
}
FX_KEY = {AP: "allpro", AU: "augusta", CH: "champion", CW: "comfortwash", IN: "independent"}


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def classify_all(brand, items):
    """[(title, url, category)] ko us brand ke run ki tarah classify -> {style: count}. Fixtures brand ki apni listing se hain."""
    base.reset_run(brand)
    base.RUN["from_listing"] = True
    out = {}
    for title, url, cat in items:
        s = base.classify(title, url, cat)
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def site_items(site, brand):
    """Ek (site, brand) ka saved listing -> classify ke items, jaise us site ka adapter deta hai."""
    k = FX_KEY[brand]
    if site == "ninja":
        prods = json.loads(read(f"ninja_p11_{k}.json"))["products"]
        return [(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}", shopify.category_of(p)) for p in prods]
    if site == "blankapparel":
        return [(n, u, "") for u, n in base.itemlist_items(read(f"blankapparel_p11_{k}.html"), BA)]
    if site == "shirtspace":
        return [(n, shirtspace.strip_product_id(u), "") for u, n in base.itemlist_items(read(f"shirtspace_p11_{k}.html"), SS)]
    if site == "jiffy":
        return [(f"{n} {sku}", u, "") for u, n, sku in jiffy.listing_products(read(f"jiffy_p11_{k}.html"))]
    items = [(t, u, "") for u, t in blankstyle.listing_products(read(f"blankstyle_p11_{k}.html"), BS)]
    if brand == IN:                                                                           # IND50TEE brand page 3 pe
        items += [(t, u, "") for u, t in blankstyle.listing_products(read("blankstyle_p11_independent_p3.html"), BS)]
    return items


# ---------- brand_urls: sirf site ke apne brand pages se ----------
def test_brand_urls_for_new_brands_exactly_the_listed_combos():
    got = {}
    for c in config.competitors(enabled_only=False):
        urls = {b: u for b, u in (c.get("brand_urls") or {}).items() if b in NEW}
        if urls:
            got[c["key"]] = urls
    assert got == BRAND_URLS
    for key in ("ssapi", "sscost", "alldayshirts", "apparelnbags", "shirtmax"):               # supplier / disabled sites pe nahi
        assert not set(config.competitor(key).get("brand_urls") or {}) & set(NEW), key
    assert CW not in config.competitor("jiffy")["brand_urls"]                                 # not listed (GAP_REPORT)


def test_safety_settings_unchanged_for_new_urls():
    assert config.competitor("jiffy")["crawl_delay"] == 3 and config.competitor("blankstyle")["crawl_delay"] == 5
    assert base.BLOCK_CODES == (403, 406, 429)                                                # in pe site STOP
    for site in SITES:
        for brand, url in config.competitor(site)["brand_urls"].items():
            assert url.startswith("https://") and "?" not in url and "login" not in url.lower(), (site, brand)


# ---------- brand aliases ----------
def test_brand_aliases_on_real_texts():
    for text_, want in (("ComfortWash by Hanes GDH100 Men's Garment-Dyed T-Shirt", CW),
                        ("/comfortwash-by-hanes/t-shirts/7337-comfortwash-by-hanes-gdh100-mens-garment-dyed-t-shirt", CW),
                        ("Comfort Wash GDH100 Garment Dyed Short Sleeve T-Shirt", CW),
                        ("/comfort-wash-gdh11b-unisex-botanical-dye-t-shirt", CW),
                        ("Hanes 5180 Beefy-T", "Hanes"),
                        ("Allpro 48000Y Pro-Lock Youth Performance T-Shirt", AP), ("/allpro-48000.html", AP),
                        ("/t-shirts/short-sleeve-t-shirts/allpro/48000-pro-lock-performance-t-shirt", AP),
                        ("Augusta Sportswear 3065 Triblend Short Sleeve T-Shirt", AU), ("Augusta 790 Mens Wicking T-Shirt", AU),
                        ("/augusta-790.html", AU), ("/t-shirts/short-sleeve-t-shirts/augusta-sportswear/790-100-polyester", AU),
                        ("Champion Clothing CH1000 Unisex Jersey T-Shirt", CH), ("/champion-CH1000.html", CH),
                        ("Independent Trading PRM180PT Unisex Premium Pigment-Dyed T-Shirt", IN),
                        ("/independenttrading-PRM180PT.html", IN), ("/independent-trading-co/t-shirts/26061-x", IN),
                        ("Independent Trading Co. SS4500 Midweight Hoodie", IN)):
        assert match_brand(text_) == want, text_


def test_short_aliases_are_whole_words_only():
    for text_ in ("All Products", "All professionals", "Allprofit tee", "Augustan tee", "Comfort Washed Tee", "Comfort Colors 1717",
                  "Independence Day Tee"):
        assert match_brand(text_) not in (AP, AU, CW, IN), text_
    assert match_brand("Comfort Colors 1717 Garment-Dyed") == "Comfort Colors"                # ComfortWash se alag
    assert match_style("All Products 48000", AP) is None                                       # brand alias nahi -> style nahi


def test_no_old_brand_fixture_matches_new_brands():
    """Phase 1-10 ke saare saved listings: na Champion / AllPro / Augusta / ComfortWash / Independent (brand badalne ka asar nahi)."""
    texts = []
    for f in sorted(FX.glob("*listing*.html")) + sorted(FX.glob("ninja_*.json")):
        if "_p11_" in f.name:
            continue
        raw = read(f.name)
        if f.suffix == ".json":
            data = json.loads(raw)
            items = [f"{p.get('vendor', '')} {p['title']} /products/{p['handle']}" for p in (data.get("products", []) if isinstance(data, dict) else [])]
        elif f.name.startswith("jiffy"):
            items = [f"{n} {sku} {u}" for u, n, sku in jiffy.listing_products(raw)]
        elif f.name.startswith("blankstyle"):
            items = [f"{t} {u}" for u, t in blankstyle.listing_products(raw, BS)]
        else:
            items = [f"{n} {u}" for u, n in base.itemlist_items(raw, SS)]
        texts += [(f.name, t) for t in items]
    assert len(texts) > 100
    for name, text_ in texts:
        assert match_brand(text_) not in NEW, (name, text_)


# ---------- S&S styles: har site pe kya mila ----------
@pytest.mark.parametrize("brand", NEW)
@pytest.mark.parametrize("site", SITES)
def test_ss_styles_found_per_site(brand, site):
    if (brand, site) == (CW, "jiffy"):
        pytest.skip("Jiffy pe ComfortWash brand page nahi")
    got = classify_all(brand, site_items(site, brand))
    assert set(got) & TARGET[brand] == FOUND[(brand, site)], (brand, site, sorted(got))


def test_not_found_styles_are_the_documented_ones():
    """GAP_REPORT ki 'missing' list: kis S&S style ko kis site pe nahi dekha."""
    missing = {}
    for (brand, site), found in FOUND.items():
        gap = TARGET[brand] - found
        if gap:
            missing[(brand, site)] = gap
    assert missing[(AP, "ninja")] == {"48400T"} and missing[(AP, "jiffy")] == {"48400T"}
    assert missing[(AU, "blankstyle")] == {"788", "2600"} and missing[(AU, "shirtspace")] == {"788", "790", "2600"}
    assert missing[(CH, "ninja")] == TARGET[CH] and missing[(CH, "blankstyle")] == {"CC8C", "CH1751"}
    assert missing[(CW, "blankstyle")] == {"GDH200"}
    assert missing[(IN, "ninja")] == {"IND50TEE", "PRM180LST"} and missing[(IN, "shirtspace")] == {"IND50TEE", "PRM180LST"}
    assert (CW, "ninja") not in missing and (AP, "blankapparel") not in missing


def test_site_spellings_one_example_per_site():
    """Har alias ka asli title / URL / sku example (merge proof: ShirtSpace 'Aliases' field + same title on S&S)."""
    cases = [
        # (brand, site, text, url, style)
        (CH, "shirtspace", "", "/champion/t-shirts/champion-cpch1000-unisex-jersey-t-shirt", "CH1000"),      # Aliases: CH1000
        (CH, "shirtspace", "", "/champion/t-shirts/champion-cpch1081-youth-jersey-short-sleeve-tee", "CH1081"),   # Aliases: CH1081
        (CH, "shirtspace", "", "/champion/t-shirts/champion-cpch1751-youth-long-sleeve-t-shirt", "CH1751"),
        (CH, "shirtspace", "", "/champion/t-shirts/champion-t1397-unisex-raglan-sleeve-baseball-t-shirt", "T137"),   # Aliases: T137
        (CH, "shirtspace", "", "/champion/t-shirts/champion-t425-unisex-classic-t-shirt", "T425"),            # Aliases: T525C
        (CH, "jiffy", "Unisex Short-Sleeve T-Shirt T525C", "https://www.jiffy.com/champion-T525C.html", "T425"),
        (CH, "jiffy", "Unisex Raglan T-Shirt T1397", "https://www.jiffy.com/champion-T1397.html", "T137"),
        (CH, "blankstyle", "T425 Champion Adult Short-Sleeve T-Shirt T525C", f"{BS}/t425-champion-adult-short-sleeve-t-shirt-t525c", "T425"),
        (CH, "blankapparel", "6oz T-Shirt", f"{BA}/t-shirts/short-sleeve-t-shirts/champion/t425-6oz-t-shirt", "T425"),
        (CH, "ninja", "Champion CH1000 Unisex Jersey T-Shirt", "https://ninjatransfers.com/products/champion-ch1000", "CH1000"),
        (AU, "shirtspace", "", "/augusta-sportswear/t-shirts/augusta-sportswear-ag3065-tri-blend-tee", "3065"),    # Aliases: AG3065
        (AU, "shirtspace", "", "/augusta-sportswear/t-shirts/augusta-sportswear-3065ag-tri-blend-tee", "3065"),    # Aliases: 3065AG
        (AU, "ninja", "Augusta Sportswear 790 Adult NexGen Wicking T-Shirt", "https://ninjatransfers.com/products/augusta-sportswear-790", "790"),
        (AU, "jiffy", "Unisex Wicking T-Shirt 790", "https://www.jiffy.com/augusta-790.html", "790"),
        (AU, "blankstyle", "Augusta 790 Mens Wicking T-Shirt 790", f"{BS}/790-augusta-mens-wicking-t-shirt", "790"),
        (AP, "jiffy", "Pro-Lock Performance T-Shirt 48000", "https://www.jiffy.com/allpro-48000.html", "48000"),
        (AP, "ninja", "AllPro 48400Y Pro-Lock Youth Performance Long Sleeve T-Shirt", "https://ninjatransfers.com/products/allpro-48400y", "48400Y"),
        (IN, "jiffy", "Premium Pigment-Dyed T-Shirt PRM180PT", "https://www.jiffy.com/independenttrading-PRM180PT.html", "PRM180PT"),
        (IN, "blankstyle", "Independent Trading IND50TEE Men's Lux Heavyweight T-Shirt IND50TEE", f"{BS}/independent-trading-ind50tee-lux", "IND50TEE"),
        (CW, "blankstyle", "Comfort Wash GDH250 Garment Dyed Long Sleeve T-Shirt With a Pocket GDH250", f"{BS}/comfort-wash-gdh250-x", "GDH250"),
        (CW, "blankapparel", "Garment Dyed Long Sleeve T-Shirt With a Pocket",
         f"{BA}/t-shirts/long-sleeve-t-shirts/comfortwash-by-hanes/gdh250-garment-dyed-long-sleeve-t-shirt-with-a-pocket", "GDH250"),
    ]
    for brand, site, title, url, want in cases:
        base.reset_run(brand)
        base.RUN["from_listing"] = True
        assert base.classify(title, url, "") == want, (brand, site, url)
    # brand ke saath prefix wala aur bina prefix wala spelling ek hi style
    assert match_style("champion cpch1000", CH) == "CH1000" and match_style("champion ch1000", CH) == "CH1000"


def test_look_alike_styles_stay_separate():
    for text_, brand, want in (("champion ch1081 youth", CH, "CH1081"), ("champion ch1000", CH, "CH1000"),
                               ("champion t105 heritage", CH, "T105"), ("champion t425", CH, "T425"),
                               ("augusta sportswear 790", AU, "790"), ("augusta sportswear 791", AU, "791"),
                               ("augusta sportswear 1790", AU, "1790"), ("allpro 48400t", AP, "48400T"), ("allpro 48400", AP, "48400"),
                               ("independent trading prm180pt", IN, "PRM180PT"), ("independent trading prm180lst", IN, "PRM180LST")):
        assert match_style(text_, brand) == want, text_


# ---------- sirf asli t-shirts ----------
def test_jerseys_tanks_hoodies_fleece_excluded():
    base.reset_run(AU)
    for title in ("Augusta Sportswear 1522 Women's Cutter Jersey", "Augusta Sportswear AG4420 Adult 3/4-Sleeve Baseball Jersey",
                  "Augusta Sportswear 2785 Adult Attain Quarter-Zip Pullover", "Augusta Sportswear 361 Youth V-Neck Football Tee",
                  "Augusta Sportswear 6884 Unisex Gameday Vintage Hooded T-Shirt", "Augusta Sportswear 1202 Women's Racerback Tank Top"):
        assert not is_tshirt(title, "T-Shirts", (), config_exclude(AU)), title
    assert is_tshirt("Augusta Sportswear 790 Adult NexGen Wicking T-Shirt", "T-Shirts", (), config_exclude(AU))
    for title in ("Independent Trading Co. EXP50F Flannel Shirt", "Independent Trading Co. SS1000C Icon Terry Crew",
                  "Independent Trading Co. SS150J Lightweight Hooded Pullover T-Shirt", "Independent Trading Co. SS3000 Midweight Crewneck Sweatshirt",
                  "Independent Trading Co. EXP54LWZ Lightweight Windbreaker Full-Zip Jacket"):
        assert not is_tshirt(title, "T-Shirts", (), config_exclude(IN)), title
    assert is_tshirt("Independent Trading Co. PRM180PT Unisex Premium T-Shirt", "T-Shirts", (), config_exclude(IN))
    assert not is_tshirt("Champion SM1000 Unisex V-Neck Practice Mesh Jersey", "T-Shirts", (), config_exclude(CH))
    assert is_tshirt("Champion CH1000 Unisex Jersey T-Shirt", "T-Shirts", (), config_exclude(CH))        # "jersey" Champion tee ka hissa hai
    assert is_tshirt("Fine Jersey Tee", "", (), config_exclude("LAT"))                                    # purane brands pe exclude nahi


def config_exclude(brand):
    return next((b.get("exclude", []) for b in config.SETTINGS["target"]["brands"] if b["name"] == brand), [])


def test_old_brands_have_no_extra_exclude_words():
    for b in config.SETTINGS["target"]["brands"]:
        assert ("exclude" in b) == (b["name"] in (AU, CH, IN)), b["name"]


def test_live_listings_skip_non_tshirts():
    got = classify_all(IN, site_items("jiffy", IN))
    assert set(got) == {"PRM180LST", "PRM180PT"}                 # 49 hoodie / jacket / pants / sweatshirt, SS150J hooded: skip
    assert not base.RUN["unmatched"] and any("SS150J" in s or "Hooded" in s for s in base.RUN["skipped"])
    got = classify_all(AU, site_items("blankapparel", AU))
    assert set(got) == {"1790", "791", "3065", "788", "710", "790"}   # 7 jerseys (1517, 1518, 1522, 1523, 360, 423, 4420) skip
    assert sum("Jersey" in s for s in base.RUN["skipped"]) == 7 and base.RUN["unmatched"] == []
    got = classify_all(CH, site_items("blankapparel", CH))
    assert "SM1000" not in got and "SML260" not in got and "T453W" not in got           # mesh jersey, crop skip
    assert base.RUN["unmatched"] == []


def test_comfortwash_unmatched_is_only_botanical_gdh11b():
    classify_all(CW, site_items("blankapparel", CW))
    assert [u for u in base.RUN["unmatched"] if "gdh11b" in u.lower()] and len(base.RUN["unmatched"]) == 1


# ---------- colours ----------
def test_true_black_white_names_per_brand():
    for raw, want in (("Black", "Black"), ("White", "White"), ("BLACK", "Black"), ("WHITE", "White"), ("  white ", "White")):
        assert match_color(raw) == want, raw


def test_heather_vintage_two_tone_go_to_near_colors():
    NEAR_COLORS.clear()
    near = ["Black Heather", "Black Ombre", "Black Camo", "Pigment Black", "White/ Black", "Black/ Gold", "Athletic Heather/ Black",
            "Grey Heather/ White", "Carbon Heather/ White", "White/ Navy", "Black/ Grey Heather"]
    for raw in near:
        assert match_color(raw) is None, raw
    assert set(near) <= NEAR_COLORS


# ---------- youth sizes ----------
def test_youth_and_xxs_sizes_for_new_brands():
    assert [norm_size(s, "791") for s in ("XS", "S", "M", "L", "XL")] == ["YXS", "YS", "YM", "YL", "YXL"]
    assert [norm_size(s, "CH1081") for s in ("XS", "XL")] == ["YXS", "YXL"] and norm_size("S", "CH1000") == "S"
    assert norm_size("S", "GDH175") == "YS" and norm_size("S", "GDH100") == "S"
    assert norm_size("S", "48000Y") == "YS" and norm_size("L", "48400T") == "LT" and norm_size("XXS", "791") == "XXS"


# ---------- ComfortWash <-> Hanes ----------
def test_gdh_styles_always_map_to_comfortwash_brand():
    assert is_comfortwash_style("GDH250") and is_comfortwash_style("gdh100") and not is_comfortwash_style("5180")
    assert brand_for_style("Hanes", "GDH250") == CW and brand_for_style(CW, "GDH100") == CW
    assert brand_for_style("Hanes", "5180") is None and brand_for_style("Hanes", "BT100") is None
    assert "gdh250" not in config.STYLE_ALIASES["Hanes"]                                       # ab sirf ComfortWash table mein
    assert set(config.STYLE_ALIASES[CW]) == {"gdh100", "gdh150", "gdh175", "gdh200", "gdh250"}


def test_hanes_run_classifies_gdh_via_comfortwash_table():
    base.reset_run("Hanes")
    base.RUN["from_listing"] = True
    assert base.classify("Hanes GDH250 Garment Dyed Long Sleeve T-Shirt", f"{BS}/hanes-gdh250-x", "") == "GDH250"
    assert base.classify("Hanes 5180 Beefy-T T-Shirt", f"{BS}/hanes-5180", "") == "5180"
    assert base.RUN["unmatched"] == []


def test_s_and_s_import_maps_gdh_to_comfortwash_even_under_hanes():
    cats = {("Hanes", "GDH100"): "T-Shirts - Premium", (CW, "GDH100"): "T-Shirts - Premium", ("Hanes", "5180"): "T-Shirts - Core"}
    assert imp.style_info("Hanes", "GDH100", "Men's Garment-Dyed T-Shirt", cats) == (CW, True, "GDH100")
    assert imp.style_info(CW, "GDH100", "Men's Garment-Dyed T-Shirt", cats) == (CW, True, "GDH100")
    assert imp.style_info("Hanes", "5180", "Unisex Beefy-T T-Shirt", cats)[0] == "Hanes"


@pytest.fixture()
def memdb(monkeypatch):
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(pipeline, "Session", session)
    monkeypatch.setattr(pipeline, "init_db", lambda: None)
    monkeypatch.setattr(pipeline.config, "competitor", lambda key: {"id": "COMP999", "name": "Test", "adapter": "fake",
                                                                      "brand_urls": {"Hanes": "https://x.test/hanes", CW: "https://x.test/cw"}})
    return session


def listing(style, price="5.00"):
    return ScrapedListing(source_product_id=style, url=f"https://x.test/{style}", title=f"Hanes {style}", style=style,
                          variants=[ScrapedVariant("1", "Black", "M", regular_price=price)])


def test_pipeline_saves_gdh_under_comfortwash_even_from_hanes_run(memdb, monkeypatch):
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=lambda cfg: iter([listing("GDH250"), listing("5180", "4.00")])))
    pipeline.run_competitor("fake", brand="Hanes")
    with memdb() as s:
        rows = {(r.brand, r.style_no): float(r.price) for r in s.scalars(select(P))}
    assert rows == {(CW, "GDH250"): 5.00, ("Hanes", "5180"): 4.00}


# ---------- relabel SQL (sirf test mein, SQLite pe; asli DB pe tum chalaoge) ----------
def sql_statements():
    body = re.sub(r"--.*", "", (ROOT / "relabel_gdh_to_comfortwash.sql").read_text(encoding="utf-8"))
    return [s.strip() for s in body.split(";") if s.strip() and s.strip().upper() not in ("BEGIN", "COMMIT", "ROLLBACK")]


def test_relabel_sql_counts_first_then_updates_safely():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    at, later = datetime(2026, 12, 1, tzinfo=timezone.utc), datetime(2026, 12, 2, tzinfo=timezone.utc)

    def row(brand, style, size="M", qty=1, when=at, cid="COMP001"):
        return P(competitor_id=cid, brand=brand, style_no=style, color="Black", size=size, quantity=qty, price=Decimal("5.00"), scraped_at=when)

    with sessionmaker(engine)() as s:
        s.add_all([row("Hanes", "GDH250"), row("Hanes", "GDH250", "L"), row("Hanes", "GDH250", cid="COMP002"),
                   row("Hanes", "5180"), row("Hanes", "GDH100", when=later),
                   row(CW, "GDH100", when=later),                       # collision: Hanes GDH100 (same key) pehle se ComfortWash ke naam pe
                   row(CW, "GDH150")])
        s.commit()
    stmts = sql_statements()
    assert [s.split()[0].upper() for s in stmts] == ["SELECT", "SELECT", "SELECT", "UPDATE", "SELECT"]          # 3 count queries, phir UPDATE
    with engine.begin() as conn:
        by_style = conn.execute(text(stmts[0])).all()
        total = conn.execute(text(stmts[1])).scalar()
        collide = conn.execute(text(stmts[2])).scalar()
    assert by_style == [("COMP001", "GDH100", 1), ("COMP001", "GDH250", 2), ("COMP002", "GDH250", 1)]      # count query pehle
    assert total == 4 and collide == 1
    assert stmts[3].upper().startswith("UPDATE") and "DELETE" not in " ".join(stmts).upper()
    with engine.begin() as conn:
        n = conn.execute(text(stmts[3])).rowcount
        after = dict(conn.execute(text(stmts[4])).all())
    assert n == 3                                                    # collision wali row chhodi, baaki 3 badli
    assert after == {CW: 5, "Hanes": 1}                              # ComfortWash: 3 moved + 2 pehle se; Hanes: sirf collision wali
