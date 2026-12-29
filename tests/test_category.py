"""
Phase 12: categories (T-Shirt / Hoodies / Sweatshirts / Long Sleeve / Tank Tops). Classifier, classify() modes, har site ke saved
listing fixtures se category, pipeline summary / rows, --category flag. Koi network nahi.
"""
import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config, pipeline
from app.normalize import CATEGORIES, classify_category
from app.pipeline import rows_for_listing
from app.scrapers import base, blankapparel, blankstyle, jiffy, shirtspace, shopify
from app.scrapers.base import ScrapedListing, ScrapedVariant, classify

FX = Path(__file__).parent / "fixtures"
ALL = config.categories()
NOW = datetime(2026, 1, 1)


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def cat(title, path="", category=""):
    return classify_category(title, path, category)[0]


# ---------- classifier ----------
def test_settings_categories_and_ui_lists_match():
    assert ALL == ["T-Shirt", "Hoodies", "Sweatshirts", "Long Sleeve", "Tank Tops"] == CATEGORIES
    from app import api
    order = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    dash = (api.STATIC / "index.html").read_text(encoding="utf-8-sig")
    for html in (order, dash):
        listed = re.search(r"const CATEGORIES = \[(.*?)\]", html).group(1)
        assert re.findall(r'["\']([^"\']+)["\']', listed) == ALL


def test_classifier_each_category():
    assert cat("Unisex Heavy Cotton T-Shirt") == "T-Shirt" and cat("Softstyle Tee with Pocket") == "T-Shirt"
    for title in ("Heavy Blend Hooded Sweatshirt", "Unisex 50/50 Hoodie", "Full-Zip Hooded Sweatshirt", "Pullover Hoody",
                  "Unisex Full Zip Hoodie", "Heavy Blend Hooded Pullover"):
        assert cat(title) == "Hoodies", title
    for title in ("Heavy Blend Crewneck Sweatshirt", "Adult Heavy Blend 50/50 Fleece Crew", "French Terry Crew", "Crew Sweatshirt"):
        assert cat(title) == "Sweatshirts", title
    for title in ("Ultra Cotton Long Sleeve T-Shirt", "Heavy Cotton Long-Sleeve T-Shirt", "Fine Jersey LS Tee"):
        assert cat(title) == "Long Sleeve", title
    for title in ("Softstyle Tank Top", "Heavy Cotton Tank", "Women's Racerback Tank", "Muscle Tank", "French Terry RacerbackTank"):
        assert cat(title) == "Tank Tops", title


def test_classifier_skip_cases_and_hooded_tee():
    for title, reason in (("Adult 50/50 Jersey Polo", "polo"), ("Heavy Blend Sweatpants", "sweatpant"), ("Fleece Joggers", "jogger"),
                          ("Performance Shorts", "short"), ("Lightweight Windbreaker Jacket", "jacket"), ("Anorak Pullover", "anorak"),
                          ("Fleece 1/4-Zip Pullover", "1/4-zip"), ("Quarter Zip Sweatshirt", "1/4-zip"), ("Ladies Maxi Dress", "dress"),
                          ("Baseball Cap", "cap"), ("Trucker Hat", "hat"), ("Throw Blanket", "blanket"), ("Face Mask", "mask")):
        got, why = classify_category(title)
        assert got is None and reason in why, (title, why)
    got, why = classify_category("Unisex Hammer Hooded T-Shirt")                       # hooded tee: Hoodies nahi, skip + reason
    assert got is None and "hooded t-shirt" in why
    assert cat("Short Sleeve T-Shirt") == "T-Shirt" and cat("Cap Sleeve Tee") == "T-Shirt"        # sleeve ki baat, shorts / hat nahi


def test_classifier_uses_url_and_collection_when_title_is_silent():
    assert cat("G185 Adult", "/products/gildan-g185", "Sweatshirts | Fleece") == "Sweatshirts"
    assert cat("Gildan 5000", "/hoodies/gildan-5000") == "Hoodies"
    assert cat("Unisex Heavy Cotton T-Shirt", "/products/x", "Hoodies") == "T-Shirt"       # title mein tee: tags / collection nahi chalte


# ---------- classify() modes ----------
def test_legacy_mode_unchanged_and_new_mode_wants_categories():
    base.reset_run("Gildan")                                                          # categories None = purana flow
    assert classify("Gildan G185 Heavy Blend Hooded Sweatshirt", "https://x.test/g185", "") is None
    assert classify("Gildan 2400 Ultra Cotton Long Sleeve T-Shirt", "https://x.test/2400", "") == "2400"      # LS purane flow mein bhi
    assert base.RUN["by_category"] == {"Long Sleeve": 1}
    base.reset_run("Gildan", ["Hoodies"])
    assert classify("Gildan G185 Heavy Blend Hooded Sweatshirt", "https://x.test/g185", "") == "18500"
    assert classify("Gildan 5000 Heavy Cotton T-Shirt", "https://x.test/5000", "") is None          # doosri category: chupchap
    assert base.RUN["found"] == 1 and base.RUN["by_category"] == {"Hoodies": 1} and base.RUN["cat_of_style"] == {"18500": "Hoodies"}
    assert not base.RUN["skipped"]


def test_hooded_tee_logged_and_unknown_style_goes_to_unmatched_not_guessed():
    base.reset_run("Gildan", ALL)
    assert classify("Gildan 75500 Hammer Hooded T-Shirt", "https://x.test/75500", "") is None
    assert any("hooded t-shirt" in s for s in base.RUN["skipped"])
    assert classify("Gildan G999 Mystery Hooded Sweatshirt", "https://x.test/g999", "") is None
    assert base.RUN["unmatched"] == ["Gildan G999 Mystery Hooded Sweatshirt | https://x.test/g999 [Hoodies]"]
    assert classify("Gildan 5000 Heavy Cotton T-Shirt", "https://x.test/5000", "") == "5000"
    assert base.RUN["cat_of_style"]["5000"] == "T-Shirt"


def test_rows_and_summary_carry_category():
    base.reset_run("Gildan", ALL)
    style = classify("Gildan G185 Heavy Blend Hooded Sweatshirt", "https://x.test/g185", "")
    v = ScrapedVariant("1", "White", "M", regular_price="20.00")
    listing = ScrapedListing("p", "https://x.test/g185", "Gildan G185 Heavy Blend Hooded Sweatshirt", variants=[v], style=style)
    rows, _ = rows_for_listing({"id": "COMP004"}, listing, NOW)
    assert [(r["style_no"], r["category"]) for r in rows] == [("18500", "Hoodies")]
    head = pipeline.summary_lines(1, 1)[0]
    assert "categories=T-Shirt:0,Hoodies:1,Sweatshirts:0,Long Sleeve:0,Tank Tops:0" in head
    listing.category = "Tank Tops"                                                    # listing ki apni category jeetti hai
    assert rows_for_listing({"id": "COMP004"}, listing, NOW)[0][0]["category"] == "Tank Tops"
    plain = ScrapedListing("p", "https://x.test/5000", "Heavy Cotton T-Shirt", variants=[v], style="5000")
    base.reset_run("Gildan")
    assert rows_for_listing({"id": "COMP004"}, plain, NOW)[0][0]["category"] == "T-Shirt"


# ---------- har site ke saved listing fixtures se ----------
def run_all_categories(items, from_listing=True):
    """[(title, url, category, sku)] ko Gildan ke all-categories run ki tarah classify -> {sku/title: style}."""
    base.reset_run("Gildan", ALL)
    base.RUN["from_listing"] = from_listing
    return {(sku or title): classify(title, url, cat_, sku) for title, url, cat_, sku in items}


def test_jiffy_listing_hoodies_crews_long_sleeves_and_skips():
    items = [(f"{name} {sku}", url, "", sku) for url, name, sku in jiffy.listing_products(read("jiffy_listing.html"))]
    got = run_all_categories(items)
    assert got["G185"] == "18500" and got["G180"] == "18000" and got["G185B"] == "18500B" and got["G180B"] == "18000B"
    assert got["G186"] == "18600" and got["G186B"] == "18600B"                         # full-zip hoodies bhi Hoodies
    assert got["G540"] == "5400" and got["G880"] is None and got["G182"] is None and got["G184"] is None
    cats = base.RUN["cat_of_style"]
    assert cats["18500"] == "Hoodies" and cats["18000"] == "Sweatshirts" and cats["5400"] == "Long Sleeve" and cats["5000"] == "T-Shirt"
    assert any("skip: polo" in s for s in base.RUN["skipped"]) and any("skip: sweatpant" in s for s in base.RUN["skipped"])
    assert sum(base.RUN["by_category"].values()) == base.RUN["found"]
    assert set(base.RUN["by_category"]) <= set(ALL)


def test_ninja_collection_categories():
    products = json.loads(read("ninja_collection.json"))["products"]
    items = [(f"{p.get('vendor', '')} {p['title']}", f"https://ninjatransfers.com/products/{p['handle']}", shopify.category_of(p),
              (p["variants"][0].get("sku") or "") if p.get("variants") else "") for p in products]
    base.reset_run("Gildan", ALL)
    base.RUN["from_listing"] = True
    styles = {url.rsplit("/", 1)[-1]: classify(*it) for it in items for url in [it[1]]}
    assert styles["gildan-g185"] == "18500" and styles["gildan-g180"] == "18000" and styles["gildan-g540"] == "5400"
    assert styles["gildan-g880"] is None and styles["gildan-g182"] is None                  # polo, sweatpant skip
    cats = base.RUN["cat_of_style"]
    assert (cats["18500"], cats["18000"], cats["5400"]) == ("Hoodies", "Sweatshirts", "Long Sleeve")
    assert base.RUN["by_category"].get("Tank Tops", 0) >= 1                                  # G520 tank: alias nahi -> unmatched, guess nahi


class FakeClient:
    """url -> html (ya (status, html)); jo URL map mein nahi uska khali page. get() requested urls yaad rakhta hai."""
    def __init__(self, pages):
        self.pages, self.seen = pages, []

    def get(self, url, **kw):
        self.seen.append(url)
        page = self.pages.get(url, "<html></html>")
        status, text = page if isinstance(page, tuple) else (200, page)
        return SimpleNamespace(url=url, text=text, status_code=status)


def site_cfg(key, brand="Gildan"):
    """settings.yaml ka asli competitor config -> us brand ka cfg (brand_url + extra_urls template se)."""
    return config.brand_cfg(config.competitor(key), brand)


def test_blank_apparel_listing_long_sleeve_and_category_pages_crawled():
    cfg = site_cfg("blankapparel")
    hoodies = "https://www.blankapparel.com/hoodies-sweatshirts/gildan"
    client = FakeClient({cfg["brand_url"]: read("blankapparel_listing.html"), hoodies: read("blankapparel_listing.html")})
    base.reset_run("Gildan", ALL)
    items = [(name, url, cat_, "") for url, name, cat_ in blankapparel.discover_gildan(cfg, client)]
    assert client.seen[0] == cfg["brand_url"] and client.seen.count(hoodies) == 1            # Hoodies + Sweatshirts: ek hi baar
    assert len(items) == len({u for _, u, _, _ in items})                                     # same product dobara nahi
    run_all_categories(items)
    assert "Long Sleeve" in base.RUN["cat_of_style"].values() and "T-Shirt" in base.RUN["cat_of_style"].values()


def test_blankstyle_listing_long_sleeve():
    html = read("blankstyle_listing.html")
    items = [(name, url, "", "") for url, name in blankstyle.listing_products(html, "https://www.blankstyle.com")]
    run_all_categories(items)
    assert base.RUN["cat_of_style"].get("2400") == "Long Sleeve" and base.RUN["cat_of_style"].get("5000") == "T-Shirt"


# ---------- category URL templates ----------
def urls_by_category(cfg):
    return {tuple(e["categories"]): e["url"] for e in cfg.get("extra_urls", [])}


def test_template_expansion_shirtspace():
    assert urls_by_category(site_cfg("shirtspace")) == {
        ("Hoodies", "Sweatshirts"): "https://www.shirtspace.com/gildan/sweatshirts",          # ek URL, do categories
        ("Tank Tops",): "https://www.shirtspace.com/gildan/tank-tops-sleeveless-shirts"}      # Long Sleeve: brand_url se
    assert urls_by_category(site_cfg("shirtspace", "Port & Company"))[("Tank Tops",)] == \
        "https://www.shirtspace.com/port-company/tank-tops-sleeveless-shirts"
    assert urls_by_category(site_cfg("shirtspace", "Independent Trading Co."))[("Hoodies", "Sweatshirts")] == \
        "https://www.shirtspace.com/independent-trading-co/sweatshirts"


def test_template_expansion_blank_apparel():
    assert urls_by_category(site_cfg("blankapparel")) == {
        ("Hoodies", "Sweatshirts"): "https://www.blankapparel.com/hoodies-sweatshirts/gildan",
        ("Tank Tops",): "https://www.blankapparel.com/tank-tops/gildan"}
    assert urls_by_category(site_cfg("blankapparel", "LAT"))[("Tank Tops",)] == "https://www.blankapparel.com/tank-tops/l-a-t-apparel"
    assert urls_by_category(site_cfg("blankapparel", "Next Level"))[("Tank Tops",)] == \
        "https://www.blankapparel.com/tank-tops/next-level-apparel"


def test_template_expansion_blankstyle_and_slugless_brands_skipped():
    assert urls_by_category(site_cfg("blankstyle")) == {
        ("Hoodies",): "https://www.blankstyle.com/gildan-hoodies", ("Sweatshirts",): "https://www.blankstyle.com/gildan-sweatshirts",
        ("Tank Tops",): "https://www.blankstyle.com/gildan-tank-tops"}
    assert urls_by_category(site_cfg("blankstyle", "BELLA+CANVAS"))[("Hoodies",)] == "https://www.blankstyle.com/bellacanvas-hoodies"
    assert urls_by_category(site_cfg("blankstyle", "Champion"))[("Tank Tops",)] == "https://www.blankstyle.com/champion-clothing-tank-tops"
    for brand in ("Next Level", "Independent Trading Co."):                                    # brand_url '-t-shirts' wala nahi: slug nahi
        assert "extra_urls" not in site_cfg("blankstyle", brand), brand


def test_jiffy_and_ninja_have_no_category_pages():
    assert "extra_urls" not in site_cfg("jiffy") and "extra_urls" not in site_cfg("ninja")


def test_per_brand_override_and_none_removes():
    cfg = {"id": "X", "base_url": "https://s.test", "brand_urls": {"Gildan": "https://s.test/gildan/t-shirts", "Odd": "https://s.test/odd/t-shirts"},
           "brand_slug_re": r"s\.test/([^/]+)/t-shirts",
           "category_urls": {"template": {"Hoodies": "/{brand}/sweatshirts", "Sweatshirts": "/{brand}/sweatshirts", "Tank Tops": "/{brand}/tanks"},
                             "Odd": {"Hoodies": "/odd-brand/hoodies", "Tank Tops": None}}}
    assert urls_by_category(config.brand_cfg(cfg, "Gildan")) == {("Hoodies", "Sweatshirts"): "https://s.test/gildan/sweatshirts",
                                                                 ("Tank Tops",): "https://s.test/gildan/tanks"}
    assert urls_by_category(config.brand_cfg(cfg, "Odd")) == {("Hoodies",): "https://s.test/odd-brand/hoodies",
                                                              ("Sweatshirts",): "https://s.test/odd/sweatshirts"}      # tanks: None = nahi
    assert "extra_urls" not in config.brand_cfg({"id": "X", "brand_urls": {"Gildan": "https://s.test/gildan"}}, "Gildan")


def test_shared_url_crawled_once_and_only_wanted_category_pages():
    cfg = site_cfg("shirtspace")
    sweat, tanks = "https://www.shirtspace.com/gildan/sweatshirts", "https://www.shirtspace.com/gildan/tank-tops-sleeveless-shirts"
    pages = {cfg["brand_url"]: read("shirtspace_listing.html"), sweat: read("shirtspace_listing.html"), tanks: read("shirtspace_listing.html")}
    client = FakeClient(pages)
    base.reset_run("Gildan", ALL)
    list(shirtspace.discover_gildan(cfg, client))
    assert [u for u in client.seen if "?page" not in u].count(sweat) == 1 and cfg["brand_url"] in client.seen and tanks in client.seen
    client = FakeClient(pages)
    base.reset_run("Gildan", ["Hoodies"])                                                     # --category Hoodies: sirf sweatshirts page
    list(shirtspace.discover_gildan(cfg, client))
    assert sweat in client.seen and cfg["brand_url"] not in client.seen and tanks not in client.seen
    client = FakeClient(pages)
    base.reset_run("Gildan", ["Long Sleeve"])                                                 # LS ka page nahi: brand_url
    list(shirtspace.discover_gildan(cfg, client))
    assert client.seen[0] == cfg["brand_url"] and sweat not in client.seen


def test_missing_category_page_skipped_and_counted():
    cfg = site_cfg("blankstyle")
    hoodies, sweats, tanks = (f"https://www.blankstyle.com/gildan-{s}" for s in ("hoodies", "sweatshirts", "tank-tops"))
    client = FakeClient({cfg["brand_url"]: read("blankstyle_listing.html"),
                         hoodies: (404, "<html>Not found</html>"),
                         sweats: "<html><h1>Oh Snap! Page not found</h1></html>",
                         tanks: "<html><body>no products here</body></html>"})                # 0 products
    base.reset_run("Gildan", ALL)
    items = list(blankstyle.discover_gildan(cfg, client))                                    # crash nahi
    assert items and all(u.startswith("https://www.blankstyle.com/") for u, _, _ in items)
    assert base.RUN["category_url_missing"] == [f"Gildan/Hoodies/{hoodies}", f"Gildan/Sweatshirts/{sweats}", f"Gildan/Tank Tops/{tanks}"]
    head = pipeline.summary_lines(1, 1)
    assert "category_url_missing=3" in head[0] and f"category_url_missing: Gildan/Hoodies/{hoodies}" in head


def test_category_page_network_error_does_not_crash():
    import httpx
    cfg = site_cfg("blankapparel")

    class Flaky(FakeClient):
        def get(self, url, **kw):
            if "tank-tops" in url:
                raise httpx.ConnectError("boom")
            return super().get(url, **kw)
    base.reset_run("Gildan", ALL)
    list(blankapparel.discover_gildan(cfg, Flaky({cfg["brand_url"]: read("blankapparel_listing.html")})))
    assert "Gildan/Tank Tops/https://www.blankapparel.com/tank-tops/gildan" in base.RUN["category_url_missing"]
    assert any("category page skipped" in i for i in base.RUN["issues"])


def test_shopify_category_collection_crawl_and_missing():
    class JsonClient(FakeClient):
        def get(self, url, **kw):
            self.seen.append(url)
            body = {"products": [{"handle": "h"}]} if (url.endswith("/hoodies/products.json") and kw["params"]["page"] == 1) else {"products": []}
            return SimpleNamespace(json=lambda: body)
    jc = JsonClient({})
    scfg = {"brand": "Gildan", "base_url": "https://ninjatransfers.com", "brand_url": "https://ninjatransfers.com/collections/gildan",
            "extra_urls": [{"url": "https://ninjatransfers.com/collections/hoodies", "categories": ["Hoodies"]},
                           {"url": "https://ninjatransfers.com/collections/tanks", "categories": ["Tank Tops"]}]}
    base.reset_run("Gildan", ALL)
    got = list(shopify.discover_gildan(scfg, jc))
    assert got == [{"handle": "h"}] and any("/collections/gildan/products.json" in u for u in jc.seen)
    assert base.RUN["category_url_missing"] == ["Gildan/Tank Tops/https://ninjatransfers.com/collections/tanks"]


# ---------- pipeline flag ----------
def test_run_competitor_passes_category_list(monkeypatch):
    seen = []
    monkeypatch.setattr(pipeline, "run_brand", lambda cfg, limit=None, categories=None: seen.append((cfg["brand"], limit, categories)) or 1)
    pipeline.run_competitor("jiffy", limit=3, brand="Gildan", category="Hoodies")
    pipeline.run_competitor("jiffy", brand="Gildan")
    assert seen == [("Gildan", 3, ["Hoodies"]), ("Gildan", None, ALL)]                    # default = saari categories
    seen.clear()
    pipeline.run_competitor("ssapi", brand="Gildan", category="Hoodies")
    assert seen == [("Gildan", None, None)]                                               # S&S API: purana T-shirt flow


def test_cli_category_choices_are_the_five():
    import subprocess
    import sys
    out = subprocess.run([sys.executable, "-m", "app.pipeline", "--help"], capture_output=True, text=True, timeout=60,
                         cwd=str(Path(__file__).parent.parent))
    assert out.returncode == 0 and "--category" in out.stdout and "Tank Tops" in out.stdout
