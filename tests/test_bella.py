"""
Phase 5: BELLA+CANVAS. Style aliases, exact White/Black, t-shirt filter, discovery (saved real listings),
aur brand-wise latest snapshot (Gildan run ke baad Bella run: dono ka data dikhe).
"""
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import export_excel
import style_coverage
from app import api, config, pipeline
from app.db import Base
from app.normalize import NEAR_COLORS, is_tshirt, match_brand, match_color, match_style, norm_size
from app.scrapers import base, blankapparel, blankstyle, jiffy, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"
BC = "BELLA+CANVAS"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


# ---------- styles ----------
def test_bella_style_aliases():
    assert match_style("BELLA+CANVAS BC3001 Unisex Jersey Tee") == "3001"
    assert match_style("Bella + Canvas 3001C Unisex Jersey T-Shirt") == "3001"
    assert match_style("Bella Canvas 3001 Wholesale Soft Cotton Plain t shirt") == "3001"
    assert match_style("Bella + Canvas 3001CVC Unisex Heather CVC T-Shirt") == "3001CVC"     # CVC alag
    assert match_style("Bella+Canvas 3001Y Youth Jersey T-Shirt") == "3001Y"                   # youth alag
    assert match_style("BELLA+CANVAS 3001YCVC Jersey Youth T-Shirt") == "3001YCVC"
    assert match_style("/bella-canvas/t-shirts/bella-canvas-3001ycv-youth-cvc-short-sleeve-tee") == "3001YCVC"
    assert match_style("Bella + Canvas 3413C Unisex Triblend T-Shirt") == "3413"
    assert match_style("Bella + Canvas B6400 Ladies' Relaxed Jersey Short-Sleeve T-Shirt") == "6400"
    assert match_style("Bella + Canvas 6400CVC Ladies' Relaxed Heather CVC") == "6400CVC"
    assert match_style("Bella+Canvas 6004 Womens Favorite T-Shirt") == "6004"
    assert match_style("Unisex Jersey Long-Sleeve T-Shirt 3501 /bellacanvas-3501.html") == "3501"   # Jiffy
    assert match_style("Bella + Canvas 3001T Toddler Tee") is None                            # toddler alias nahi


def test_bc_prefix_stripped():
    assert match_style("BELLA+CANVAS BC3005CVC Unisex Heather CVC V-Neck Tee") == "3005CVC"
    assert match_style("BELLA+CANVAS BC6400CVC Women's Relaxed CVC Tee") == "6400CVC"
    assert match_style("BELLA+CANVAS BC3655 Textured Jersey V-Neck") == "3655"
    assert match_style("bella-canvas bc4810gd garment dyed tee") == "4810GD"
    assert match_style("bella-canvas bc4851gd garment dyed long sleeve") == "4851GD"
    assert match_style("/bella-canvas/t-shirts/bella-canvas-3655c-unisex-textured-jersey-v-neck-tee") == "3655"
    assert match_style("bella canvas bcx100 tee") is None                        # 'bc' ke baad digit nahi -> strip nahi


def test_new_bella_aliases():
    # ShirtSpace ke asli slugs (listing page 3)
    assert match_style("/bella-canvas/t-shirts/bella-canvas-3501ycv-youth-heather-cvc-long-sleeve-t-shirt") == "3501YCVC"
    assert match_style("Bella+Canvas 3501YCVC Youth Heather CVC Long Sleeve") == "3501YCVC"
    assert match_style("/bella-canvas/t-shirts/bella-canvas-3513y-youth-triblend-long-sleeve-t-shirt") == "3513Y"
    assert match_style("/bella-canvas/t-shirts/bella-canvas-3021-mens-jersey-s-s-pocket-tee") == "3021"
    assert match_style("Bella+Canvas 1201BE Women's Micro Rib Raglan Baby Tee") == "1201BE"
    assert match_style("/bella-canvas/t-shirts/bella-canvas-1201-womens-micro-rib-raglan-baby-tee") == "1201"
    assert norm_size("M", "3513Y") == "YM" and norm_size("S", "3501YCVC") == "YS"   # youth sizes


def test_8804_skipped_on_shirtspace_slug():
    # ShirtSpace slug 'musc' pe kata hai, 'muscle' word nahi -> exclude_styles se skip (unmatched nahi)
    url = "https://shirtspace.com/bella-canvas/t-shirts/7162-bella-canvas-8804-womens-flowy-rolled-cuff-musc"
    base.reset_run(BC)
    assert base.classify("", shirtspace.strip_product_id(url), "") is None
    assert base.RUN["unmatched"] == [] and base.RUN["found"] == 0
    assert any("exclude_styles: 8804" in s for s in base.RUN["skipped"])


def test_brand_tables_are_separate():
    assert match_brand("Bella + Canvas 3001C") == BC and match_brand("Gildan G500") == "Gildan"
    assert match_style("Gildan 3000 Unisex Light Cotton T-Shirt") == "3000"                  # Gildan table
    assert match_style("Gildan 3001 Tee", "Gildan") is None                                  # 3001 Bella ka hai
    assert match_style("Bella + Canvas 3001C Unisex Jersey", "Gildan") is None               # brand alias nahi
    assert match_style("Gildan G500 Heavy Cotton", BC) is None


def test_shirtspace_product_id_stripped():
    url = "https://shirtspace.com/bella-canvas/t-shirts/1998-bella-canvas-3001c-jersey-tee"
    assert shirtspace.strip_product_id(url).endswith("/bella-canvas-3001c-jersey-tee")
    assert match_style(shirtspace.strip_product_id(url), BC) == "3001"


# ---------- colors / sizes / t-shirt filter ----------
def test_solid_blends_count_heathers_do_not():
    NEAR_COLORS.clear()
    assert match_color("Black") == "Black" and match_color("White") == "White"
    for name in ("Solid Black Blend", "Solid Black Triblend", "Sld Black TB", "Solid Black"):
        assert match_color(name) == "Black", name
    for name in ("Solid White Blend", "Solid White Triblend", "Sld White TB", "Solid White"):
        assert match_color(name) == "White", name
    for name in ("Black Heather", "Black Ht TB", "Wht Fleck TB", "Char-Blk TB", "Vintage White"):
        assert match_color(name) is None, name                                               # heather / fleck skip
    assert {"Black Heather", "Black Ht TB", "Wht Fleck TB"} <= NEAR_COLORS                   # doubt list mein
    assert "Solid Black Blend" not in NEAR_COLORS                                            # match hua, doubt nahi


def test_bella_sizes():
    assert norm_size("2X") == "2XL" and norm_size("XXL") == "2XL" and norm_size("3X") == "3XL"
    assert norm_size("M", "3001Y") == "YM" and norm_size("XL", "3001YCVC") == "YXL"          # youth
    assert norm_size("M", "3001") == "M"


def test_bella_tshirt_filter():
    assert is_tshirt("Bella + Canvas 3001C Unisex Jersey T-Shirt")
    assert is_tshirt("Bella + Canvas 3501 Unisex Jersey Long-Sleeve T-Shirt")
    assert is_tshirt("Bella + Canvas 6004 Ladies' Slim Fit T-Shirt")
    assert not is_tshirt("Bella + Canvas B8800 Ladies' Flowy Racerback Tank", "T-Shirts")
    assert not is_tshirt("Bella + Canvas B8882 Ladies' Flowy Cropped T-Shirt", "T-Shirts")
    assert not is_tshirt("BELLA + CANVAS 6482 Women's Jersey Crop Tee")
    assert not is_tshirt("Bella + Canvas 3512 Unisex Jersey Long-Sleeve Hoodie", "T-Shirts")
    assert not is_tshirt("Bella + Canvas 3001T Toddler Jersey Short-Sleeve T-Shirt")
    assert not is_tshirt("Bella + Canvas 3001B Infant Jersey Short Sleeve T-Shirt")
    assert not is_tshirt("Bella + Canvas 3901 Unisex Sponge Fleece Crewneck Sweatshirt")


def test_solid_rule():
    assert match_color("SLD BLK TRIBLEND") == "Black"
    assert match_color("SOLID WHT TRBLND") == "White"
    assert match_color("BLK HTHR TRIBLND") is None                 # 'solid'/'sld' nahi + hthr
    assert match_color("Solid Black Slub") is None                 # slub skip
    assert match_color("Sld Blk Heather") is None and match_color("Solid Char Blk") is None
    assert match_color("Solid Wht Flck TB") is None and match_color("Solid Vintage White") is None
    assert match_color("Solid Black/White") is None                # dono colour: doubt
    assert match_color("Solid Asphalt Blend") is None              # solid hai par black/white nahi


def test_wht_blk_abbreviations_case_insensitive():
    for name in ("SOLID WHT BLEND", "Solid Wht Blend", "solid wht triblend", "SLD WHT BLEND", "Solid  White  Blend"):
        assert match_color(name) == "White", name
    for name in ("SOLID BLK BLEND", "Solid Blk Triblend", "Sld Blk Blend", "SOLID BLACK BLEND"):
        assert match_color(name) == "Black", name
    for name in ("Black Slub", "HTHR BLACK", "Black Heather", "Vintage Black", "Vintage White", "White Fleck Triblend",
                 "Oxblood Black", "Char Black Triblend", "Char-Blk TB"):
        assert match_color(name) is None, name                                               # skip hi rahen


# ---------- Ninja 250-variant cap ----------
class CountingClient:
    """Fake client: URL ke hisaab se saved page do, aur requests gino."""
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, **kw):
        self.calls.append(url)
        for key, (final, text) in self.pages.items():
            if key in url:
                return SimpleNamespace(url=final or url, text=text)
        raise AssertionError(f"unexpected request {url}")


def ninja_cvc_listing():
    """Asli 3001CVC feed (sirf SOLID WHT BLEND + BLACK HEATHER; SOLID BLK BLEND 250 ke cap mein kat gaya)."""
    p = json.loads(read("ninja_bella_cvc_product.json"))
    return shopify.listing_from_product({"base_url": "https://ninjatransfers.com"}, p, "3001CVC")


def test_ninja_capped_product_gets_missing_black_from_variant_page():
    listing = ninja_cvc_listing()
    assert {match_color(v.color_raw) for v in listing.variants} - {None} == {"White"}      # Black feed mein nahi
    client = CountingClient({"variant=42484274921555": (None, read("ninja_bella_cvc_blk.html"))})
    base.reset_run(BC)
    shopify.add_missing_colors(client, {"base_url": "https://ninjatransfers.com"}, listing,
                               read("ninja_bella_cvc_page.html"))
    assert client.calls == ["https://ninjatransfers.com/products/bellacanvas-3001cvc?variant=42484274921555"]
    out, _ = pipeline.rows_for_listing({"id": "COMP001", "brand": BC}, listing, "2026-01-01")
    black = {r["size"]: str(r["price"]) for r in out if r["color"] == "Black" and r["quantity"] == 1}
    assert black == {"XS": "4.73", "S": "5.82", "M": "5.82", "L": "5.82", "XL": "5.82",
                     "2XL": "7.41", "3XL": "9.31", "4XL": "11.33"}
    assert {r["size"] for r in out if r["color"] == "White"} >= {"S", "M", "L", "XL"}       # White feed se hi


def test_ninja_variant_page_with_other_color_grid_is_rejected():
    listing = ninja_cvc_listing()
    wrong = read("ninja_bella_cvc_blk.html").replace("42484274921555", "11111111111111")   # grid mein requested id nahi
    client = CountingClient({"variant=42484274921555": (None, wrong)})
    base.reset_run(BC)
    shopify.add_missing_colors(client, {"base_url": "https://ninjatransfers.com"}, listing,
                               read("ninja_bella_cvc_page.html"))
    assert all(v.color_raw != "SOLID BLK BLEND" for v in listing.variants)
    assert any("SOLID BLK BLEND (Black) ka size grid nahi mila" in i for i in base.RUN["issues"])


def test_color_links_parsed_from_page():
    links = shopify.color_links(read("ninja_bella_cvc_page.html"))
    assert len(links) == 65 and links["SOLID BLK BLEND"].endswith("?variant=42484274921555")


# ---------- Jiffy: ?ac=White redirect -> asli naam 'Solid White Blend' ----------
def test_jiffy_uses_real_color_name_after_redirect(monkeypatch):
    u = "https://www.jiffy.com/bellacanvas-3001CVC.html"
    default = read("jiffy_bella_cvc_default.html")                       # active colour Heather Autumn + poori list
    client = CountingClient({
        "ac=Solid%20White%20Blend": (f"{u}?ac=Solid%20White%20Blend", read("jiffy_bella_cvc_solid_white_blend.html")),
        "ac=Solid%20Black%20Blend": (f"{u}?ac=Solid%20Black%20Blend", read("jiffy_bella_cvc_solid_black_blend.html")),
        "ac=White": (f"{u}?ac=Heather%20Autumn", default),                # 301 redirect
        "ac=Black": (f"{u}?ac=Heather%20Autumn", default),
    })
    monkeypatch.setattr(jiffy, "client_for", lambda cfg: client)
    base.reset_run(BC)
    listing = next(jiffy.discover_and_extract({"product_urls": [u]}))
    assert listing.style == "3001CVC"
    assert {v.color_raw for v in listing.variants} == {"Solid White Blend", "Solid Black Blend"}
    out, _ = pipeline.rows_for_listing({"id": "COMP004", "brand": BC}, listing, "2026-01-01")
    one = {(r["color"], r["size"]): str(r["price"]) for r in out if r["quantity"] == 1}
    assert one[("White", "M")] == "5.82" and one[("Black", "4XL")] == "11.93"
    assert not any("not available" in i for i in base.RUN["issues"])
    assert len(client.calls) == 4                                          # White, Solid White Blend, Black, Solid Black Blend


def test_jiffy_page_color_names():
    names = jiffy.page_color_names(read("jiffy_bella_cvc_default.html"))
    assert "Solid White Blend" in names and "Solid Black Blend" in names and "Heather Black" in names


# ---------- discovery (saved real listings) ----------
def classify_all(items):
    """(title, url) list ko Bella run ki tarah classify karo -> {style: count}."""
    base.reset_run(BC)
    out = {}
    for title, url in items:
        s = base.classify(title, url, "")
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def test_ninja_bella_collection():
    prods = json.loads(read("ninja_bella_collection.json"))["products"]
    base.reset_run(BC)
    styles = {}
    for p in prods:
        s = base.classify(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                          shopify.category_of(p))
        if s:
            styles[p["handle"]] = s
    assert styles["bellacanvas-3001c"] == "3001" and styles["bellacanvas-3001cvc"] == "3001CVC"
    assert styles["bellacanvas-3001y"] == "3001Y" and styles["bellacanvas-b6400"] == "6400"
    assert "bellacanvas-b8800" not in styles and "bellacanvas-3719" not in styles               # tank, hoodie
    assert "bellacanvas-3001t" not in styles and "bellacanvas-b8882" not in styles             # toddler, crop


def test_jiffy_bella_listing():
    items = jiffy.listing_products(read("jiffy_bella_listing.html"))
    got = classify_all([(f"{n} {sku}", u) for u, n, sku in items])
    assert got.get("3001") == 1 and got.get("3001CVC") == 1 and got.get("3001YCVC") == 1
    assert "3719" not in got                                                                   # hoodie skip


def test_blankstyle_bella_listing():
    items = blankstyle.listing_products(read("blankstyle_bella_listing.html"), "https://www.blankstyle.com")
    got = classify_all([(t, u) for u, t in items])
    assert got.get("3001") and got.get("3005CVC") and got.get("3001U")
    assert "3001T" not in got


def test_shirtspace_bella_listing():
    items = base.itemlist_items(read("shirtspace_bella_listing.html"), "https://www.shirtspace.com")
    got = classify_all([(n, shirtspace.strip_product_id(u)) for u, n in items])
    assert got.get("3001") and got.get("3001CVC") and got.get("3001YCVC") and got.get("4610")


def test_blankapparel_triblend_solid_colors_kept_heather_skipped():
    # Asli data (3413): 'Sld Black TB' -> Black, 'Sld White TB' -> White, 'Black Ht TB' (heather) -> skip
    opts = json.loads(read("blankapparel_bella_3413_options.json"))
    listing = blankapparel.parse_options("https://x.test/bella-canvas/3413-tri-blend", "38672", opts, style="3413")
    assert {v.color_raw for v in listing.variants} == {"Sld Black TB", "Sld White TB"}
    out, _ = pipeline.rows_for_listing({"id": "COMP002", "brand": BC}, listing, "2026-01-01")
    one_pc = {(r["color"], r["size"]): r["price"] for r in out if r["quantity"] == 1}
    assert {c for c, _ in one_pc} == {"Black", "White"} and len(one_pc) == 14     # 2 colors x XS-3XL (7 sizes)
    assert str(one_pc[("Black", "M")]) == "8.34" and str(one_pc[("White", "3XL")]) == "11.75"


# ---------- brand-wise latest snapshot ----------
@pytest.fixture()
def filedb(tmp_path, monkeypatch):
    """Temp file DB (sqlite3 + SQLAlchemy dono se padh sakein) + fake competitor jisme dono brands."""
    path = tmp_path / "t.db"
    engine = create_engine(f"sqlite:///{path}", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(pipeline, "Session", session)
    monkeypatch.setattr(pipeline, "init_db", lambda: None)
    monkeypatch.setattr(pipeline.config, "competitor", lambda key: {
        "id": "COMP999", "name": "Test", "adapter": "fake",
        "brand_urls": {"Gildan": "https://x.test/gildan", BC: "https://x.test/bella"}})
    return path, session


def fake_listing(brand_cfg):
    """Brand ke hisaab se ek listing: Gildan 5000 ya Bella 3001 (White M)."""
    style = "5000" if brand_cfg["brand"] == "Gildan" else "3001"
    v = base.ScrapedVariant("1", "White", "M", regular_price="3.00")
    return base.ScrapedListing("p", f"https://x.test/{style}", "t", variants=[v], style=style)


def test_brand_runs_have_separate_latest_snapshots(filedb, monkeypatch):
    path, session = filedb
    ok = SimpleNamespace(discover_and_extract=lambda cfg: iter([fake_listing(cfg)]))
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", ok)
    pipeline.run_competitor("fake", brand="Gildan")
    pipeline.run_competitor("fake", brand=BC)                       # Bella baad mein: naya scraped_at

    def boom(cfg):                                                   # Gildan ka agla run fail -> rollback
        yield fake_listing(cfg)
        raise RuntimeError("down")
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=boom))
    pipeline.run_competitor("fake", brand="Gildan")

    engine = create_engine(f"sqlite:///{path}", future=True)         # coverage / latest_rows ko SQLAlchemy connection chahiye
    with engine.connect() as con:
        cov = {(b, s) for b, s, _, _ in style_coverage.coverage(con)}
        assert cov == {("Gildan", "5000"), (BC, "3001")}             # dono brands dikhte hain
        assert {r["brand"] for r in export_excel.latest_rows(con)} == {"Gildan", BC}
    engine.dispose()
    with session() as s:
        assert len(api.latest_snapshot_rows(s, "Gildan", "5000", "White", "M")) == 1
        assert len(api.latest_snapshot_rows(s, BC, "3001", "White", "M")) == 1


def test_all_brands_run_by_default(filedb, monkeypatch):
    path, _ = filedb
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=lambda cfg: iter([fake_listing(cfg)])))
    ids = pipeline.run_competitor("fake")
    assert len(ids) == 2
    brands = {b for (b,) in sqlite3.connect(path).execute("select distinct brand from competitor_price_history")}
    assert brands == {"Gildan", BC}


def test_blocked_brand_stops_other_brands_on_same_site(filedb, monkeypatch):
    def blocked(cfg):
        raise base.Blocked("403 x3")
        yield                                                       # generator banane ke liye
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=blocked))
    assert len(pipeline.run_competitor("fake")) == 1                 # Gildan blocked -> Bella chala hi nahi


def test_brand_cfg_skips_brand_without_url():
    cfg = {"id": "X", "brand_urls": {"Gildan": "https://x.test/g"}}
    assert config.brand_cfg(cfg, BC) is None
    assert config.brand_cfg(cfg, "Gildan")["brand_url"] == "https://x.test/g"
    assert config.brand_names()[:2] == ["Gildan", BC]          # Phase 6 se JERZEES bhi (teesra)
