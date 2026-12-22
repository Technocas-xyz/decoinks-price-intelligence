"""Phase 4: Gildan saare t-shirts. Style, t-shirt filter, sizes, discovery (saved fixtures)."""
import json
from datetime import datetime
from pathlib import Path

from app.normalize import is_tshirt, match_color, match_style, norm_size
from app.pipeline import rows_for_listing
from app.scrapers import base, blankapparel, blankstyle, shirtspace, shopify

FX = Path(__file__).parent / "fixtures"


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def test_style_numbers_youth_ladies_tall_stay_separate():
    assert match_style("Gildan G500 Adult Heavy Cotton T-Shirt") == "5000"
    assert match_style("Gildan G500B Youth Heavy Cotton T-Shirt") == "5000B"      # G500B != 5000
    assert match_style("Gildan G500L Ladies' Heavy Cotton T-Shirt") == "5000L"
    assert match_style("Gildan 5000T Unisex Heavy Cotton Tall T-Shirt") == "5000T"
    assert match_style("Gildan G540 Adult Heavy Cotton Long-Sleeve T-Shirt") == "5400"
    assert match_style("Gildan G640 Softstyle") == "64000" and match_style("Gildan H000 Hammer") == "H000"
    assert match_style("Gildan G240 Long-Sleeve") == "2400" and match_style("Gildan G200 Ultra Cotton") == "2000"
    assert match_style("Gildan Mystery Tee 9999") is None                           # unmatched
    assert match_style("Bella Canvas 3001", "Gildan") is None                       # Gildan run mein Bella nahi


def test_cvc_and_performance_aliases():
    # Softstyle CVC: teeno sites ka naam alag, product ek (67000 family)
    assert match_style("Gildan G670 Unisex Softstyle CVC T-Shirt") == "67000"            # ShirtSpace
    assert match_style("Gildan 67000 Softstyle CVC T-Shirt") == "67000"                  # Blankstyle
    assert match_style("gildan/64000cvc-softstyle-cvc-t-shirt") == "67000"               # Blank Apparel
    assert match_style("Gildan 64000BCVC Youth Softstyle CVC T-Shirt") == "67000B"
    assert match_style("Gildan G670B Youth Softstyle CVC T-Shirt") == "67000B"
    assert match_style("gildan/64001lcvc-softstyle-womens-cvc-t-shirt") == "67000L"
    assert match_style("Gildan 64440CVC Softstyle CVC Long Sleeve") == "67400"
    assert match_style("Gildan G460 Performance Core T-Shirt") == "46000"
    assert match_style("Gildan G460B Youth Performance Core T-Shirt") == "46000B"
    assert match_style("Gildan G645B Youth Softstyle T-Shirt") == "64500B"                # 64000B nahi


def test_shirtspace_product_id_is_not_a_style():
    # URL ke shuru ka 1250 ShirtSpace ka product id hai, style nahi
    assert match_style("/gildan/t-shirts/1250-gildan-g500-unisex-heavy-cotton-t-shirt") == "5000"
    assert match_style("/gildan/t-shirts/2503-gildan-980-unisex-softstyle-lightweight-t-shirt") == "980"


def test_is_tshirt_filter():
    assert is_tshirt("Gildan G500 Adult Heavy Cotton 5.3 oz. T-Shirt")
    assert is_tshirt("Gildan G540 Adult Heavy Cotton Long-Sleeve T-Shirt")
    assert is_tshirt("Gildan H000 Hammer Short Sleeve T-Shirt")                     # 'short sleeve' = tee
    assert is_tshirt("Gildan 65000 Softstyle Midweight Tee")
    assert not is_tshirt("Gildan G185 Adult Heavy Blend 50/50 Hooded Sweatshirt")
    assert not is_tshirt("Gildan G180 Adult Heavy Blend Fleece Crew", "Sweatshirts | Fleece")
    assert not is_tshirt("Gildan G880 Adult 50/50 Jersey Polo", "Polos")
    assert not is_tshirt("Gildan G520 Adult Heavy Cotton Tank", "T-Shirts")         # tank skip, chahe T-Shirts category ho
    assert not is_tshirt("Gildan Hammer Sweatpant T-Shirt Style Jogger")            # exclude include se bada


def test_ladies_tee_not_skipped_by_tags():
    # Ninja G500L/G500VL ke asli tags mein 'Sleeve Style_Cap' hai -> 'cap' exclude match hota tha
    tags = ("Blank Apparel, Colors_Black, Fabric_100% Cotton, Neckline_V-Neck, short-sleeve, "
            "Sleeve Length_Short, Sleeve Style_Cap, Type_Basic, YGroup_g500vl")
    cat = f"T-Shirts {tags}"
    assert is_tshirt("Gildan G500VL Ladies' Heavy Cotton V-Neck T-Shirt", cat)
    assert is_tshirt("Gildan G500L Ladies' Heavy Cotton T-Shirt", cat)
    assert match_style("Gildan G500VL Ladies' Heavy Cotton V-Neck T-Shirt") == "5V00L"
    # title ka exclude phir bhi jeetta hai, aur title mein include na ho to tags ke exclude chalte hain
    assert not is_tshirt("Gildan G185 Hooded Sweatshirt T-Shirt Style", cat)
    assert not is_tshirt("Gildan Mystery Item", "T-Shirts Sleeve Style_Cap Hat")


def test_color_and_youth_tall_sizes():
    assert match_color("Jet Black") == "Black" and match_color("Sport Grey") is None
    assert norm_size("YM") == "YM" and norm_size("YXL") == "YXL"
    assert norm_size("XLT") == "XLT" and norm_size("2XLT") == "2XLT"
    assert norm_size("M", "5000B") == "YM" and norm_size("M", "5000") == "M"        # youth style pe plain size -> Y
    assert norm_size("XL", "5000T") == "XLT"
    assert norm_size("2T") is None                                                    # toddler: skip


def test_ninja_collection_filter_and_style():
    base.reset_run()
    found = {}
    for p in json.loads(read("ninja_collection.json"))["products"]:
        style = base.classify(f"{p['vendor']} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}",
                              shopify.category_of(p))
        if style:
            found[p["title"].split()[1]] = style
    assert found == {"G500": "5000", "G500B": "5000B", "G540": "5400", "G200T": "2000T", "G670L": "67000L"}
    # hoodie, fleece crew, polo, tank, sweatpant + toddler G510P (Phase 5 se 'toddler' exclude; pehle bhi 0 rows thi)
    assert len(base.RUN["skipped"]) == 6
    assert base.RUN["unmatched"] == []


def test_unmatched_style_is_recorded():
    base.reset_run()
    assert base.classify("Gildan Mystery Tee 9999", "https://x.test/p/mystery-tee", "") is None
    assert len(base.RUN["unmatched"]) == 1 and base.RUN["found"] == 1


def test_listing_pages_blankapparel():
    html = read("blankapparel_listing.html")
    items = base.itemlist_items(html, "https://www.blankapparel.com")
    assert items[0][0] == "https://www.blankapparel.com/t-shirts/short-sleeve-t-shirts/gildan/5000-heavy-cotton-t-shirt"
    assert len(items) == 20
    assert base.next_page_url(html, "https://www.blankapparel.com/t-shirts/gildan") == \
        "https://www.blankapparel.com/t-shirts/gildan?page=2"


def test_listing_pages_shirtspace():
    html = read("shirtspace_listing.html")
    items = base.itemlist_items(html, "https://www.shirtspace.com")
    assert items and all(u.startswith("https://www.shirtspace.com/gildan/t-shirts/") for u, _ in items)
    assert base.next_page_url(html, "https://www.shirtspace.com/gildan/t-shirts").endswith("/gildan/t-shirts?page=2")


def test_next_page_ignores_broken_link():
    # ShirtSpace page 3 ka rel=next kabhi '?page=2?page=3' hota hai -> clean URL banao
    html = '<link href="https://www.shirtspace.com/gildan/t-shirts?page=2?page=3" rel="next" />'
    assert base.next_page_url(html, "https://www.shirtspace.com/gildan/t-shirts?page=2") == \
        "https://www.shirtspace.com/gildan/t-shirts?page=3"
    assert base.next_page_url("<html></html>", "https://x.test/a") is None


def test_listing_pages_blankstyle():
    html = read("blankstyle_listing.html")
    items = blankstyle.listing_products(html, "https://www.blankstyle.com")
    assert len(items) == 6
    url, title = items[0]
    assert url == "https://www.blankstyle.com/gildan-64000-g640-soft-style-30-singles-ring-spun-t-shirt"
    assert match_style(f"{title} {url}") == "64000"
    assert base.next_page_url(html, "https://www.blankstyle.com/gildan-t-shirts") == \
        "https://www.blankstyle.com/gildan-t-shirts?page=2"


def test_youth_style_gets_youth_sizes_in_rows():
    options = json.loads(read("blankapparel_options.json"))
    listing = blankapparel.parse_options("https://x.test/gildan/5000b-youth", "1", options, style="5000B")
    out, notes = rows_for_listing({"id": "COMP999"}, listing, datetime(2026, 1, 1))
    sizes = {r["size"] for r in out}
    assert "YS" in sizes and "S" not in sizes and {r["style_no"] for r in out} == {"5000B"}


def test_unknown_size_is_skipped_and_logged():
    listing = blankapparel.parse_options("https://x.test/p", "1", [
        {"color": "White", "sizes": [{"id": 1, "size": "2T", "prices": [3.0, 2.5, 2.0]},
                                     {"id": 2, "size": "M", "prices": [3.0, 2.5, 2.0]}]}], style="5000")
    out, notes = rows_for_listing({"id": "COMP999"}, listing, datetime(2026, 1, 1))
    assert {r["size"] for r in out} == {"M"} and any("unknown size '2T'" in n for n in notes)
