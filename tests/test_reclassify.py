"""
Category mismatch fix: S&S naam se Long Sleeve (sheet sirf fallback, dobara import pe category update), reclassify_categories.py
(dry-run vs --apply, sirf category badle), API mein ek style ek hi category mein (latest non-T-Shirt jeete).
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

import import_ss_excel as imp
import reclassify_categories as rc
from app import api
from app.db import Base, CompetitorPriceHistory as P

from .test_import_ss_excel import EXPORTED, build_xlsx

UTC = timezone.utc
JAN, FEB = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)


# ---------- S&S import ----------
@pytest.fixture()
def ss_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'imp.db'}", future=True)
    monkeypatch.setattr(imp, "engine", engine)
    monkeypatch.setattr(imp, "Session", sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(imp, "init_db", lambda: Base.metadata.create_all(engine))
    return engine


LS_STYLES = [("Gildan", "2400", "Ultra Cotton Long Sleeve T-Shirt", "T-Shirts - Core"),          # naam: Long Sleeve
             ("Gildan", "5400", "Heavy Cotton Tee", "T-Shirts - Long Sleeve"),                    # naam se nahi: sheet fallback
             ("Gildan", "5000", "Heavy Cotton T-Shirt", "T-Shirts - Core")]
LS_SKUS = [("Gildan", "2400", "Black", "L", 3.0, 4.0, None, None), ("Gildan", "5400", "White", "M", 3.0, 4.0, None, None),
           ("Gildan", "5000", "Black", "S", 1.8, 2.5, None, None)]


def cats(engine):
    with engine.connect() as c:
        return {(r[0], r[1]): r[2] for r in c.execute(text("SELECT competitor_id, style_no, category FROM competitor_price_history"))}


def test_ss_long_sleeve_name_wins_and_sheet_is_fallback(ss_db, tmp_path):
    imp.import_file(build_xlsx(tmp_path / "ls.xlsx", LS_STYLES, LS_SKUS), EXPORTED)
    got = cats(ss_db)
    for comp in ("COMP009", "COMP010"):
        assert (got[(comp, "2400")], got[(comp, "5400")], got[(comp, "5000")]) == ("Long Sleeve", "Long Sleeve", "T-Shirt")


def test_reimport_same_export_fixes_old_t_shirt_category_without_new_rows(ss_db, tmp_path):
    path = build_xlsx(tmp_path / "ls.xlsx", LS_STYLES, LS_SKUS)
    imp.import_file(path, EXPORTED)
    with ss_db.begin() as c:                                                           # purana import: sab T-Shirt tha
        c.exec_driver_sql("UPDATE competitor_price_history SET category = 'T-Shirt', price = price")
    before = {k: v for k, v in cats(ss_db).items()}
    assert set(before.values()) == {"T-Shirt"}
    res = imp.import_file(path, EXPORTED)
    assert res["new"] == 0                                                             # nayi rows nahi
    assert cats(ss_db)[("COMP009", "2400")] == "Long Sleeve" and cats(ss_db)[("COMP009", "5000")] == "T-Shirt"


# ---------- reclassify_categories.py ----------
BA, SS = "https://www.blankapparel.com", "https://www.shirtspace.com"


@pytest.fixture()
def mixed(tmp_path):
    """
    2400: purani T-Shirt row; Blank Apparel slug "...-long-sleeve-t-shirt" (evidence Long Sleeve).
    5400: Jiffy Long Sleeve (Feb) + Blank Apparel T-Shirt + S&S NULL; kisi slug mein saboot nahi.
    18000: crewneck sweatshirt, URL Blank Apparel ke "/hoodies-sweatshirts/" folder mein; ek row galti se Hoodies.
    3000: CONFLICT (ek slug Long Sleeve, doosra T-Shirt). Tultex 295: youth jersey T-Shirt (folder long-sleeve wala, slug T-Shirt).
    5000: T-Shirt, 18500: Hoodies (sahi).
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'rc.db'}", future=True)
    Base.metadata.create_all(engine)
    rows = [("COMP002", "Gildan", "2400", "T-Shirt", JAN, "4.00", f"{BA}/t-shirts/long-sleeve-t-shirts/gildan/2400-ultra-cotton-long-sleeve-t-shirt"),
            ("COMP004", "Gildan", "5400", "Long Sleeve", FEB, "5.00", "https://www.jiffy.com/gildan-G540.html"),
            ("COMP002", "Gildan", "5400", "T-Shirt", JAN, "4.50", f"{BA}/t-shirts/gildan/x"),
            ("COMP009", "Gildan", "5400", None, JAN, "6.00", None),
            ("COMP001", "Gildan", "5000", "T-Shirt", JAN, "2.50", "https://ninjatransfers.com/products/gildan-g500"),
            ("COMP004", "Gildan", "18500", "Hoodies", FEB, "9.00", "https://www.jiffy.com/gildan-G185.html"),
            ("COMP002", "Gildan", "18000", "Sweatshirts", JAN, "8.00", f"{BA}/hoodies-sweatshirts/gildan/18000-heavy-blend-crewneck-sweatshirt"),
            ("COMP003", "Gildan", "18000", "Sweatshirts", JAN, "8.10", f"{SS}/gildan/sweatshirts/77-gildan-18000-heavy-blend-crewneck-sweatshirt"),
            ("COMP004", "Gildan", "18000", "Hoodies", FEB, "8.20", "https://www.jiffy.com/gildan-G180.html"),
            ("COMP002", "Gildan", "3000", "T-Shirt", JAN, "3.00", f"{BA}/t-shirts/gildan/3000-light-cotton-long-sleeve-t-shirt"),
            ("COMP003", "Gildan", "3000", "T-Shirt", JAN, "3.10", f"{SS}/gildan/t-shirts/55-gildan-3000-light-cotton-t-shirt"),
            ("COMP002", "Tultex", "295", "T-Shirt", JAN, "4.00", f"{BA}/t-shirts/long-sleeve-t-shirts/tultex/295-youth-heavyweight-jersey-t-shirt")]
    with sessionmaker(engine)() as s:
        for cid, brand, style, cat, at, price, url in rows:
            s.add(P(competitor_id=cid, brand=brand, style_no=style, color="White", size="M", quantity=1, price=Decimal(price),
                    scraped_at=at, product_url=url, category=cat))
        s.commit()
    return engine


def snapshot(engine):
    with engine.connect() as c:
        return sorted(c.execute(text("SELECT competitor_id, brand, style_no, category, price, scraped_at FROM competitor_price_history")))


def test_crewneck_never_hoodies_even_in_hoodies_folder():
    from app.normalize import classify_category
    assert classify_category("Heavy Blend Crewneck Sweatshirt")[0] == "Sweatshirts"
    assert classify_category("hoodies sweatshirts gildan 18000 heavy blend crewneck sweatshirt")[0] == "Sweatshirts"
    assert classify_category("Heavy Blend Crew Neck Sweatshirt")[0] == "Sweatshirts"
    assert classify_category("Heavy Blend Hooded Sweatshirt")[0] == "Hoodies"                    # hood hai, crew nahi
    assert rc.slug_text(f"{BA}/hoodies-sweatshirts/gildan/18000-heavy-blend-crewneck-sweatshirt") == "18000 heavy blend crewneck sweatshirt"
    assert rc.title_category("gildan G180") is None and rc.title_category("Youth Heavyweight Jersey T-Shirt") == "T-Shirt"


def test_reclassify_dry_run_evidence_and_conflict_changes_nothing(mixed):
    before = snapshot(mixed)
    todo, updated, conflicts = rc.run(apply=False, eng=mixed)
    assert todo == [("Gildan", "18000", "Hoodies", "Sweatshirts", 1, "Blank Apparel:Sweatshirts; ShirtSpace:Sweatshirts"),
                    ("Gildan", "2400", "T-Shirt", "Long Sleeve", 1, "Blank Apparel:Long Sleeve")]
    # 18000 Sweatshirts hi (Hoodies nahi); 5400: slug mein saboot nahi, Jiffy row ki Long Sleeve copy NAHI; Tultex 295 T-Shirt hi
    assert conflicts == [("Gildan", "3000", "Blank Apparel:Long Sleeve; ShirtSpace:T-Shirt")]          # move nahi
    assert updated == 0 and snapshot(mixed) == before


def test_reclassify_apply_updates_only_category(mixed):
    before = {(r[0], r[1], r[2]): (r[4], r[5]) for r in snapshot(mixed)}                  # (competitor, brand, style) har row ka unique
    todo, updated, _ = rc.run(apply=True, eng=mixed)
    assert updated == 2
    after = {(r[0], r[1], r[2]): r[3] for r in snapshot(mixed)}
    assert after[("COMP002", "Gildan", "2400")] == "Long Sleeve"
    assert {v for k, v in after.items() if k[2] == "18000"} == {"Sweatshirts"}
    assert {v for k, v in after.items() if k[2] == "3000"} == {"T-Shirt"}                     # conflict: chhua nahi
    assert after[("COMP002", "Tultex", "295")] == "T-Shirt" and after[("COMP004", "Gildan", "5400")] == "Long Sleeve"
    assert after[("COMP002", "Gildan", "5400")] == "T-Shirt"                                  # saboot nahi: row copy nahi
    assert {(r[0], r[1], r[2]): (r[4], r[5]) for r in snapshot(mixed)} == before              # price / scraped_at wahi
    assert rc.run(apply=True, eng=mixed)[:2] == ([], 0)                                       # dobara: kuch nahi


def test_reclassify_uses_ss_names_as_evidence(mixed):
    todo, _, conflicts = rc.run(apply=False, eng=mixed, ss={("Gildan", "5400"): "Heavy Cotton Long Sleeve T-Shirt",
                                                            ("Gildan", "3000"): "Light Cotton T-Shirt"})
    assert ("Gildan", "5400", "T-Shirt", "Long Sleeve", 2, "S&S name:'Heavy Cotton Long Sleeve T-Shirt'") in todo   # NULL = T-Shirt
    assert [c[1] for c in conflicts] == ["3000"] and "S&S name:'Light Cotton T-Shirt'" in conflicts[0][2]


def test_reclassify_cli_dry_run_default_and_postgres_reminder(capsys, monkeypatch, mixed):
    monkeypatch.setattr(rc, "engine", mixed)
    monkeypatch.setattr(rc, "init_db", lambda: None)
    rc.main([])
    out = capsys.readouterr().out
    assert "DRY-RUN: 2 rows" in out and "evidence" in out and "CONFLICT" in out and "ShirtSpace:T-Shirt" in out
    src = open(rc.__file__, encoding="utf-8").read()
    assert "pg_dump" in src and "REMINDER" in src


# ---------- API: ek style ek category ----------
@pytest.fixture()
def client(mixed, monkeypatch):
    with mixed.begin() as c:                                                           # COMP002 ka naya Long Sleeve run (Feb) bhi
        c.exec_driver_sql("INSERT INTO competitor_price_history (competitor_id, brand, style_no, color, size, quantity, price, scraped_at, "
                          "product_url, category) VALUES ('COMP002', 'Gildan', '5400', 'White', 'M', 1, 4.20, '2026-02-01 00:00:00.000000', 'u', 'Long Sleeve')")
    monkeypatch.setattr(api, "Session", sessionmaker(mixed, expire_on_commit=False))
    return TestClient(api.app)


def test_style_shows_in_one_category_only(client):
    styles = lambda cat=None: client.get("/api/catalog/styles", params={"brand": "Gildan", **({"category": cat} if cat else {})}).json()
    assert styles() == ["2400", "3000", "5000", "5400", "18000", "18500"]               # har style ek baar
    assert styles("Long Sleeve") == ["5400"] and "5400" not in styles("T-Shirt")        # latest non-T-Shirt (Long Sleeve) jeeti
    assert styles("T-Shirt") == ["2400", "3000", "5000"]                                # 2400: row abhi T-Shirt (reclassify se pehle)
    o = client.get("/options", params={"category": "Long Sleeve"}).json()
    assert o["styles"] == ["5400"] and o["categories"] == ["T-Shirt", "Hoodies", "Long Sleeve"]      # 18000: latest non-T-Shirt row Hoodies (reclassify se pehle)
    assert client.get("/api/catalog/variants", params={"brand": "Gildan", "style": "5400", "category": "T-Shirt"}).json() == {"colors": [], "sizes": []}


def test_same_competitor_two_category_snapshots_latest_wins(client):
    body = {"competitors": ["COMP002", "COMP004"], "items": [{"brand": "Gildan", "style": "5400", "color": "White", "size": "M", "qty": 1}]}
    prices = client.post("/api/order-compare", json=body).json()["lines"][0]["prices"]
    assert prices["COMP002"]["unit_price"] == 4.2 and prices["COMP004"]["unit_price"] == 5.0     # COMP002 ka purana 4.50 nahi
    d = client.get("/matrix", params={"brand": "Gildan", "style_no": "5400", "color": "White", "size": "M",
                                      "competitors": "COMP002", "quantities": "1"}).json()
    assert [float(r["prices"][0]) for r in d["rows"]] == [4.2]
