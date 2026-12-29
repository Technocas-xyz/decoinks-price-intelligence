"""Long sleeve spellings (lng slv, l/s, long-sleeve, longsleeve) + reclassify: S&S naam generic 'tee' slug pe jeete."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import reclassify_categories as rc
from app.db import Base, CompetitorPriceHistory as P
from app.normalize import classify_category

AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


def cat(text, path=""):
    return classify_category(text, path)[0]


def test_long_sleeve_spellings_in_title_and_slug():
    for title in ("Youth Lng Slv Fine Jersey Tee", "Lng-Slv Tee", "L/S Fine Jersey Tee", "Heavy Cotton L / S T-Shirt",
                  "Long-Sleeve Tee", "Unisex Longsleeve Tee", "Long Sleeves Tee"):
        assert cat(title) == "Long Sleeve", title
    assert rc.title_category(rc.slug_text("https://www.blankapparel.com/t-shirts/lat/6201-youth-lng-slv-fine-jersey-tee")) == "Long Sleeve"
    assert cat("6201", "/lat/youth-lng-slv-fine-jersey") == "Long Sleeve"               # title chup: slug se
    assert cat("Fine Jersey Tee S M L XL") == "T-Shirt"                                  # size list "l s" nahi pakadta
    assert cat("Short Sleeve Tee") == "T-Shirt"


@pytest.fixture()
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'ls.db'}", future=True)
    Base.metadata.create_all(eng)
    rows = [("COMP002", "LAT", "6201", "https://www.blankapparel.com/t-shirts/lat/6201-youth-lng-slv-fine-jersey-tee"),
            ("COMP003", "Tultex", "214LS", "https://www.shirtspace.com/tultex/t-shirts/9-tultex-214ls-womens-fine-jersey-tee"),
            ("COMP002", "Tultex", "202", "https://www.blankapparel.com/t-shirts/tultex/202-short-sleeve-fine-jersey-tee")]
    with sessionmaker(eng)() as s:
        for cid, brand, style, url in rows:
            s.add(P(competitor_id=cid, brand=brand, style_no=style, color="White", size="M", quantity=1, price=Decimal("4"),
                    scraped_at=AT, product_url=url, category="T-Shirt"))
        s.commit()
    return eng


def test_lat_6201_lng_slv_moves_to_long_sleeve(engine):
    todo, _, conflicts = rc.run(apply=False, eng=engine)
    assert ("LAT", "6201", "T-Shirt", "Long Sleeve", 1, "Blank Apparel:Long Sleeve") in todo and not conflicts


def test_tultex_214ls_ss_name_beats_generic_tee_slug(engine):
    ss = {("Tultex", "214LS"): "Women's Fine Jersey Long Sleeve Tee", ("Tultex", "202"): "Unisex Fine Jersey Long Sleeve Tee"}
    todo, updated, conflicts = rc.run(apply=True, eng=engine, ss=ss)
    moved = {(t[1], t[3]) for t in todo}
    assert ("214LS", "Long Sleeve") in moved                                             # slug sirf "tee": S&S jeeta
    assert [c[1] for c in conflicts] == ["202"]                                          # "short sleeve tee" slug generic nahi: CONFLICT
    assert ("202", "Long Sleeve") not in moved and updated == 2                          # 6201 + 214LS
