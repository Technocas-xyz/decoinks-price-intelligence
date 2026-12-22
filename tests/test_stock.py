"""
Out-of-stock aur MSRP: OUT size ka row kabhi nahi, aur 1 pc price hamesha current selling price.
Fixtures asli Ninja bellacanvas-3650 data se: collection feed (available flag) + Black ?variant= grid.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from app import pipeline
from app.normalize import is_tshirt, match_style
from app.scrapers import base, jiffy, shopify

FX = Path(__file__).parent / "fixtures"
BC = "BELLA+CANVAS"
NINJA = {"base_url": "https://ninjatransfers.com"}


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


def one_pc(listing, cid="COMP001", brand=BC):
    """Listing -> {(color, size): '1 pc price'} pipeline ke rules ke saath."""
    out, notes = pipeline.rows_for_listing({"id": cid, "brand": brand}, listing, "2026-01-01")
    return {(r["color"], r["size"]): str(r["price"]) for r in out if r["quantity"] == 1}, notes


def test_ninja_3650_black_out_sizes_have_no_rows():
    # Feed: BLACK L/XL $13.55 aur 2XL $9.43 sab available=false (site pe "OUT")
    p = json.loads(read("ninja_bella_3650_product.json"))
    got, notes = one_pc(shopify.listing_from_product(NINJA, p, "3650"))
    black = {s: price for (c, s), price in got.items() if c == "Black"}
    assert black == {"XS": "6.17", "S": "6.94", "M": "6.94"}            # L/XL/2XL ka koi row nahi
    assert "13.55" not in got.values()
    assert {s for (c, s) in got if c == "White"} == {"XS", "S", "M", "L", "XL", "2XL"}   # White sab in stock
    assert any("3 out-of-stock White/Black sizes skipped" in n for n in notes)


def test_ninja_grid_has_no_out_sizes():
    # ?variant= grid mein OUT sizes ka input hi nahi hota: sirf XS/S/M
    grid = shopify.grid_variants(read("ninja_bella_3650_black_grid.html"), "BLACK", "42443059920979")
    listing = base.ScrapedListing("p", "https://x.test/3650", "t", variants=grid, style="3650")
    got, _ = one_pc(listing)
    assert got == {("Black", "XS"): "6.17", ("Black", "S"): "6.94", ("Black", "M"): "6.94"}


def test_grid_max_zero_is_out_of_stock():
    html = ('<input class="itemQuantity" data-id="1" data-label="L" data-variant-price="6.94" data-max="0">'
            '<input class="itemQuantity" data-id="2" data-label="M" data-variant-price="6.94" data-max="50">')
    vs = shopify.grid_variants(html, "BLACK", "1")
    assert [(v.size_raw, v.in_stock) for v in vs] == [("L", False), ("M", True)]


def test_compare_at_price_never_used():
    p = {"id": 1, "title": "t", "handle": "h", "options": [{"name": "Color"}, {"name": "Size"}],
         "variants": [{"id": 9, "option1": "BLACK", "option2": "M", "price": "6.94",
                       "compare_at_price": "13.55", "available": True}]}
    got, _ = one_pc(shopify.listing_from_product(NINJA, p, "3650"))
    assert got == {("Black", "M"): "6.94"}                              # MSRP 13.55 nahi


def test_jiffy_stock_states():
    assert jiffy.stock_flag("in_stock") is True
    assert jiffy.stock_flag("out_of_stock") is False and jiffy.stock_flag("sold_out") is False
    assert jiffy.stock_flag("") is None and jiffy.stock_flag("backorder") is None    # pata nahi -> row banti hai
    html = ('<input data-catalog-number="3001" data-color="Black" data-size="M" data-amount="3.50" '
            'data-variant-id="1" data-pack-size="1" data-stock-state="out_of_stock" />')
    listing = base.ScrapedListing("p", "https://x.test/p", "t", variants=jiffy.build_variants(html, "Black"), style="3001")
    assert one_pc(listing, "COMP004")[0] == {}


def test_unknown_stock_still_saved():
    # ShirtSpace / Blankstyle table-based: stock pata nahi (None) -> row banti hai
    v = base.ScrapedVariant("1", "White", "M", regular_price="3.00")
    listing = base.ScrapedListing("p", "https://x.test/p", "t", variants=[v], style="5000")
    assert one_pc(listing, "COMP003", "Gildan")[0] == {("White", "M"): "3.00"}


def test_88xx_and_other_titles():
    prods = {p["handle"]: p for p in json.loads(read("ninja_bella_collection.json"))["products"]}
    keep = ["bellacanvas-b8801", "bellacanvas-8815", "bellacanvas-8816", "bellacanvas-8821", "bellacanvas-8852",
            "bellacanvas-3425", "bella-canvas-4610", "bella-canvas-4651", "bella-canvas-4810gd", "bella-canvas-4851gd"]
    for h in keep:
        p = prods[h]
        assert is_tshirt(f"{p['vendor']} {p['title']}", p["product_type"]), p["title"]
        assert match_style(f"{p['vendor']} {p['title']}", BC), p["title"]
    p = prods["bellacanvas-8804"]                                       # Flowy Muscle T-Shirt with Rolled Cuff
    assert not is_tshirt(f"{p['vendor']} {p['title']}", p["product_type"])
    for h in ("bellacanvas-b8800", "bellacanvas-b8803", "bellacanvas-8838", "bellacanvas-6682", "bellacanvas-3483"):
        p = prods[h]                                                    # tank / muscle tank / racerback / crop
        assert not is_tshirt(f"{p['vendor']} {p['title']}", p["product_type"]), p["title"]
