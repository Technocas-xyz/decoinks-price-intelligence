"""
Phase 12 fixes: known styles (config table + S&S export codes), Jiffy G-code -> S&S code (sirf known ho to), Blankstyle title code
URL slug se pehle, sub-brand (Anvil) skip, category page redirect follow (Blank Apparel Long Sleeve). Koi network / DB nahi.
"""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import config, pipeline
from app.db import Base, CompetitorPriceHistory as P
from app.normalize import g_code_candidates, match_known_style, other_brand
from app.scrapers import base, blankapparel
from app.scrapers.base import classify

ALL = config.categories()
SS_GILDAN = {"5200", "12000", "64200L", "64220LCVC", "18000", "18500", "5000", "52000X"}   # S&S export ke Gildan codes (test)


def run(known=SS_GILDAN, categories=ALL):
    base.reset_run("Gildan", categories)
    base.RUN["known_styles"] = set(known)
    base.RUN["from_listing"] = True


# ---------- G-code rule ----------
def test_g_code_candidates_pad_to_4_and_5_digits():
    assert g_code_candidates("g520") == ["5200", "52000"] and g_code_candidates("g120") == ["1200", "12000"]
    assert g_code_candidates("g642l") == ["6420L", "64200L"] and g_code_candidates("g6422lcvc") == ["6422LCVC", "64220LCVC"]
    assert g_code_candidates("g180") == ["1800", "18000"] and g_code_candidates("g185") == ["1850", "18500"]
    assert g_code_candidates("5000") == [] and g_code_candidates("g5") == []


def test_g_code_only_when_result_is_known():
    for code, want in (("G520", "5200"), ("G120", "12000"), ("G642L", "64200L"), ("G6422LCVC", "64220LCVC"),
                       ("G180", "18000"), ("G185", "18500")):
        assert match_known_style([f"Gildan Unisex Tee {code}"], "Gildan", SS_GILDAN) == want, code
    assert match_known_style(["Gildan Tee G777"], "Gildan", SS_GILDAN) is None              # 7770 / 77700 known nahi: guess nahi
    assert match_known_style(["Gildan Tee G520"], "Gildan", set()) is None                  # S&S data nahi: kuch nahi
    assert match_known_style(["Gildan 5.3 oz 50/50 Tee"], "Gildan", {"50", "530"}) is None   # chhote / oz numbers token nahi


def test_jiffy_titles_match_via_known_styles():
    run()
    assert classify("Unisex Heavy Cotton Tank Top G520", "https://www.jiffy.com/gildan-G520.html", "", "G520") == "5200"
    assert classify("Unisex Light Cotton T-Shirt G120", "https://www.jiffy.com/gildan-G120.html", "", "G120") == "12000"
    assert classify("Women's Softstyle Racerback Tank G642L", "https://www.jiffy.com/gildan-G642L.html", "", "G642L") == "64200L"
    assert classify("Women's Softstyle CVC Racerback Tank G6422LCVC", "https://www.jiffy.com/gildan-G6422LCVC.html", "", "G6422LCVC") == "64220LCVC"
    assert base.RUN["unmatched"] == []
    cats = base.RUN["cat_of_style"]
    assert cats["5200"] == "Tank Tops" and cats["12000"] == "T-Shirt" and cats["64220LCVC"] == "Tank Tops"
    assert classify("Unisex Mystery Tee G777", "https://www.jiffy.com/gildan-G777.html", "", "G777") is None
    assert len(base.RUN["unmatched"]) == 1                                                  # known nahi: unmatched (report)


def test_alias_still_wins_and_s_and_s_code_direct():
    run()
    assert classify("Gildan G185 Heavy Blend Hooded Sweatshirt", "https://x.test/g185", "") == "18500"   # alias table
    run(known={"5200"})
    assert classify("Gildan 5200 Heavy Cotton Tank", "https://x.test/p", "") == "5200"                 # S&S code seedha


def test_blankstyle_title_code_beats_url_slug():
    run()
    title = "Gildan 64220LCVC Women's Softstyle CVC Racerback Tank 64220LCVC"
    url = "https://www.blankstyle.com/gildan-g672l-womens-racerback-tank"       # slug ka code alag (g672l)
    assert classify(title, url, "") == "64220LCVC"
    run()
    assert classify("Gildan 5000 Heavy Cotton T-Shirt", "https://www.blankstyle.com/gildan-g640-x", "") == "5000"   # title alias, slug ka 64000 nahi


def test_no_known_styles_means_old_behaviour():
    run(known=set())
    assert classify("Unisex Heavy Cotton Tank Top G520", "https://www.jiffy.com/gildan-G520.html", "", "G520") is None
    assert base.RUN["unmatched"]


# ---------- sub-brand ----------
def test_anvil_sub_brand_skipped_with_reason():
    assert other_brand("Anvil 980 Lightweight T-shirt by Gildan", "Gildan") == "Anvil"
    assert other_brand("Gildan 980 Softstyle Lightweight", "Gildan") is None
    run()
    assert classify("Anvil 980 Lightweight T-shirt by Gildan 980", "https://www.blankstyle.com/anvil-980-lightweight", "") is None
    assert classify("Anvil 986 Ringspun Tee by Gildan", "https://x.test/anvil-986", "") is None
    assert base.RUN["skipped"][-2:] == ["Anvil 980 Lightweight T-shirt by Gildan 980 (other brand: Anvil)",
                                        "Anvil 986 Ringspun Tee by Gildan (other brand: Anvil)"]
    assert base.RUN["unmatched"] == [] and base.RUN["found"] == 0
    assert classify("Gildan 980 Softstyle Lightweight T-Shirt", "https://x.test/980", "") == "980"


# ---------- known styles DB se ----------
def test_ss_known_styles_from_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'k.db'}", future=True)
    Base.metadata.create_all(engine)
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with sessionmaker(engine)() as s:
        for cid, style, brand in (("COMP009", "5200", "Gildan"), ("COMP010", "64220lcvc", "Gildan"), ("COMP001", "9999", "Gildan"),
                                  ("COMP009", "3001", "BELLA+CANVAS")):
            s.add(P(competitor_id=cid, brand=brand, style_no=style, color="White", size="M", quantity=1, price=Decimal("2"), scraped_at=at))
        s.commit()
    monkeypatch.setattr(pipeline, "Session", sessionmaker(engine))
    assert pipeline.ss_known_styles("Gildan") == {"5200", "64220LCVC"}                      # sirf S&S rows, is brand ke
    monkeypatch.setattr(pipeline, "Session", lambda: (_ for _ in ()).throw(RuntimeError("no db")))
    assert pipeline.ss_known_styles("Gildan") == set()                                      # DB nahi: khali, crash nahi


# ---------- category page redirect ----------
class RedirectClient:
    """Blank Apparel: /long-sleeve-t-shirts/gildan -> 302 -> /gildan/long-sleeve-t-shirts (200, products)."""
    def __init__(self, listing_html):
        self.html, self.seen = listing_html, []

    def get(self, url, **kw):
        self.seen.append(url)
        if url.endswith("/long-sleeve-t-shirts/gildan"):
            return SimpleNamespace(url=url, status_code=302, text="", headers={"location": "/gildan/long-sleeve-t-shirts"})
        if url.endswith("/gildan/long-sleeve-t-shirts") or url.endswith("/t-shirts/gildan"):
            return SimpleNamespace(url=url, status_code=200, text=self.html, headers={})
        return SimpleNamespace(url=url, status_code=200, text="<html></html>", headers={})


def test_redirected_category_page_is_parsed_not_missing():
    from pathlib import Path
    html = (Path(__file__).parent / "fixtures" / "blankapparel_listing.html").read_text(encoding="utf-8")
    cfg = {"brand": "Gildan", "base_url": "https://www.blankapparel.com", "brand_url": "https://www.blankapparel.com/t-shirts/gildan",
           "extra_urls": [{"url": "https://www.blankapparel.com/long-sleeve-t-shirts/gildan", "categories": ["Long Sleeve"]}]}
    client = RedirectClient(html)
    base.reset_run("Gildan", ["Long Sleeve"])
    items = list(blankapparel.discover_gildan(cfg, client))
    assert "https://www.blankapparel.com/gildan/long-sleeve-t-shirts" in client.seen and items
    assert base.RUN["category_url_missing"] == []                                           # redirect follow: missing nahi


def test_blank_apparel_long_sleeve_comes_from_brand_url_listing():
    """
    Blank Apparel ka Long Sleeve page (/gildan/long-sleeve-t-shirts) server pe "Sorry, no results" (0 items) deta hai: template nahi.
    Long sleeves /t-shirts/gildan listing mein hain (/t-shirts/long-sleeve-t-shirts/gildan/5400-...): --category "Long Sleeve" pe
    brand_url crawl hota hai aur classifier 2400 / 5400 / 8400 ko Long Sleeve deta hai.
    """
    from pathlib import Path
    cfg = config.brand_cfg(config.competitor("blankapparel"), "Gildan")
    assert not [e for e in cfg["extra_urls"] if "Long Sleeve" in e["categories"]]
    html = (Path(__file__).parent / "fixtures" / "blankapparel_listing.html").read_text(encoding="utf-8")
    client = RedirectClient(html)
    base.reset_run("Gildan", ["Long Sleeve"])
    base.RUN["from_listing"] = True
    items = list(blankapparel.discover_gildan(cfg, client))
    assert client.seen[0] == cfg["brand_url"] and not any("tank-tops" in u or "hoodies" in u for u in client.seen)
    styles = {classify(title, url, cat) for url, title, cat in items} - {None}
    assert styles == {"2400", "5400", "8400"}                                              # baaki short-sleeve tees: is run mein nahi
    assert set(base.RUN["cat_of_style"].values()) == {"Long Sleeve"} and base.RUN["category_url_missing"] == []
