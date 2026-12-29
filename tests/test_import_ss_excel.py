"""
import_ss_excel.py: S&S Excel export -> COMP009 + COMP010. Chhoti fixture xlsx (test mein banti hai, repo mein xlsx nahi)
+ temp SQLite DB. Koi API call nahi.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import import_ss_excel as imp
from app import config
from app.db import Base, CompetitorPriceHistory as P
from app import api
from app.normalize import expand_sizes, match_brand, norm_size
from app.normalize import SIZE_ORDER as NORMALIZE_SIZE_ORDER

EXPORTED = datetime(2026, 12, 22, 13, 24, tzinfo=timezone.utc)            # 18:24 +05:00
SKU_HEAD = ["Brand", "Style", "Name", "Color", "Color Family", "Size", "SKU", "GTIN (barcode)", "Our Cost", "S&S List Price",
            "Sale Price", "Sale Ends", "Case Price", "Case Qty", "Suggested Retail", "Total Stock"] + [f"Stock {i}" for i in range(12)] + \
           ["Weight (lb)", "Country of Origin", "Active", "Updated"]
STYLE_HEAD = ["Brand", "Style", "Part Number", "Name", "Category", "Gender", "Fabric", "Description", "Sizes", "Colors", "Active"]
STYLES = [
    ("Gildan", "64000CVC", "Unisex Softstyle CVC T-Shirt", "T-Shirts - Premium"),
    ("Gildan", "64440CVC", "Unisex Softstyle CVC Long Sleeve T-Shirt", "T-Shirts - Long Sleeve"),
    ("Gildan", "5000", "Unisex Heavy Cotton T-Shirt", "T-Shirts - Core"),
    ("Gildan", "64200", "Unisex Softstyle Tank Top", "T-Shirts - Premium"),                  # tank: hamara rule out
    ("Gildan", "75500", "Unisex Hammer Hooded T-Shirt", "T-Shirts - Premium"),               # hooded: out
    ("Gildan", "18500", "Heavy Blend Hooded Sweatshirt", "Fleece - Core - Hood"),            # category T-Shirts nahi
    ("Gildan", "9999", "Unisex Mystery T-Shirt", "T-Shirts - Premium"),                      # table mein nahi: S&S code hi style (known)
    ("BELLA + CANVAS", "3001", "Unisex Jersey Tee", "T-Shirts - Premium"),
    ("Champion", "CH1000", "Unisex Jersey T-Shirt", "T-Shirts - Premium"),                   # naya brand
    ("ComfortWash by Hanes", "GDH100", "Men's Garment-Dyed T-Shirt", "T-Shirts - Premium"),  # naya brand (Hanes se alag)
    ("Acme", "1", "Acme Tee", "T-Shirts - Premium"),                                         # unknown brand
]
# (brand, style, name, color, size, our cost, list, case price, case qty, active)
SKUS = [
    ("Gildan", "64000CVC", "Black", "XL", 3.00, 4.00, 3.50, 72),          # list 4.00 + case 3.50 @72, cost 3.00
    ("Gildan", "64000CVC", "White", "XL", 3.00, 4.00, 4.00, 72),          # case price lower nahi -> tier skip
    ("Gildan", "64000CVC", "Navy", "XL", 3.00, 4.00, 3.50, 72),           # not black/white
    ("Gildan", "64000CVC", "Black", "M", 3.00, 4.00, 3.50, 72, "No"),     # inactive
    ("Gildan", "64440CVC", "Black", "L", 5.00, 7.00, 6.00, 24),
    ("Gildan", "5000", "Black", "S", 1.80, 2.50, None, None),             # case price nahi
    ("Gildan", "5000", "Black Heather", "S", 1.80, 2.50, None, None),     # near color: not black/white
    ("Gildan", "64200", "Black", "S", 1.0, 2.0, None, None),
    ("Gildan", "75500", "Black", "S", 1.0, 2.0, None, None),
    ("Gildan", "18500", "Black", "S", 1.0, 2.0, None, None),
    ("Gildan", "9999", "Black", "S", 1.0, 2.0, None, None),
    ("BELLA + CANVAS", "3001", "White", "2XL", 3.90, 5.00, 4.50, 36),
    ("Champion", "CH1000", "Black", "M", 4.10, 6.00, 5.50, 24),
    ("ComfortWash by Hanes", "GDH100", "White", "S", 5.00, 8.00, None, None),
    ("Acme", "1", "Black", "S", 1.0, 2.0, None, None),
]


def build_xlsx(path, styles_rows=None, sku_rows=None):
    wb = Workbook()
    wb.active.title = "Read Me"
    wb["Read Me"].append(["S&S Activewear data", "Exported from BlankTex on 22 Dec 2026 18:24 (Pakistan time)."])
    styles = wb.create_sheet("Styles")
    styles.append(STYLE_HEAD)
    styles_rows, sku_rows = styles_rows or STYLES, sku_rows or SKUS
    for brand, style, name, cat in styles_rows:
        styles.append([brand, style, "", name, cat, "Unisex", "", "", "S, M, L", 3, "Yes"])
    wb.create_sheet("Colors").append(["Brand", "Style", "Color"])
    skus = wb.create_sheet("SKUs - Price & Stock")
    skus.append(SKU_HEAD)
    names = {(b, s): n for b, s, n, _ in styles_rows}
    for rec in sku_rows:
        brand, style, color, size, cost, lst, case_price, case_qty = rec[:8]
        active = rec[8] if len(rec) > 8 else "Yes"
        row = [None] * len(SKU_HEAD)
        for head, value in (("Brand", brand), ("Style", style), ("Name", names[(brand, style)]), ("Color", color), ("Size", size),
                            ("SKU", f"{style}-{color}-{size}"), ("Our Cost", cost), ("S&S List Price", lst), ("Sale Price", lst),
                            ("Case Price", case_price), ("Case Qty", case_qty), ("Active", active), ("Updated", "2026-12-15")):
            row[SKU_HEAD.index(head)] = value
        skus.append(row)
    wb.save(path)
    return path


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Import script apni temp SQLite DB pe (engine / Session / init_db patch)."""
    engine = create_engine(f"sqlite:///{tmp_path / 'imp.db'}", future=True)
    monkeypatch.setattr(imp, "engine", engine)
    monkeypatch.setattr(imp, "Session", sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(imp, "init_db", lambda: Base.metadata.create_all(engine))
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture()
def xlsx(tmp_path):
    return build_xlsx(tmp_path / "ss.xlsx")


def rows_of(session_factory):
    with session_factory() as s:
        return {(r.competitor_id, r.brand, r.style_no, r.color, r.size, r.quantity): float(r.price) for r in s.scalars(select(P))}


def test_rows_for_both_competitors_with_our_filters(db, xlsx):
    res = imp.import_file(xlsx, EXPORTED)
    got = rows_of(db)
    assert got == {
        # COMP009: list price qty 1, case price qty = Case Qty (CVC naam hamare style_no mein: 64000CVC -> 67000, 64440CVC -> 67400)
        ("COMP009", "Gildan", "67000", "Black", "XL", 1): 4.00, ("COMP009", "Gildan", "67000", "Black", "XL", 72): 3.50,
        ("COMP009", "Gildan", "67000", "White", "XL", 1): 4.00,                       # case price lower nahi: sirf qty 1
        ("COMP009", "Gildan", "67400", "Black", "L", 1): 7.00, ("COMP009", "Gildan", "67400", "Black", "L", 24): 6.00,
        ("COMP009", "Gildan", "5000", "Black", "S", 1): 2.50,                         # case price nahi: sirf qty 1
        ("COMP009", "Gildan", "9999", "Black", "S", 1): 2.00,                         # alias nahi: S&S ka apna code (known style)
        ("COMP009", "BELLA+CANVAS", "3001", "White", "2XL", 1): 5.00, ("COMP009", "BELLA+CANVAS", "3001", "White", "2XL", 36): 4.50,
        ("COMP009", "Champion", "CH1000", "Black", "M", 1): 6.00, ("COMP009", "Champion", "CH1000", "Black", "M", 24): 5.50,
        ("COMP009", "ComfortWash by Hanes", "GDH100", "White", "S", 1): 8.00,
        # COMP010: Our Cost, sirf qty 1
        ("COMP010", "Gildan", "67000", "Black", "XL", 1): 3.00, ("COMP010", "Gildan", "67000", "White", "XL", 1): 3.00,
        ("COMP010", "Gildan", "67400", "Black", "L", 1): 5.00, ("COMP010", "Gildan", "5000", "Black", "S", 1): 1.80,
        ("COMP010", "Gildan", "9999", "Black", "S", 1): 1.00,
        ("COMP010", "BELLA+CANVAS", "3001", "White", "2XL", 1): 3.90, ("COMP010", "Champion", "CH1000", "Black", "M", 1): 4.10,
        ("COMP010", "ComfortWash by Hanes", "GDH100", "White", "S", 1): 5.00,
    }
    assert res["rows"] == res["new"] == 20


def test_skip_counts_and_per_brand_summary(db, xlsx):
    s = imp.import_file(xlsx, EXPORTED)["stats"]
    assert s["rows_read"] == len(SKUS)
    assert s["inactive"] == 1
    assert s["unknown_brand"] == 1 and dict(s["unknown_brand_names"]) == {"Acme": 1}
    assert s["not_tshirt"] == 3                                                       # tank, hooded, fleece
    assert s["not_black_white"] == 2                                                  # Navy, Black Heather
    assert s["unmatched_style"] == 0 and dict(s["unmatched_styles"]) == {}             # 9999: S&S code hi style
    assert s["case_not_lower"] == 1
    per = imp.import_file(xlsx, EXPORTED)["per_brand"]
    assert per[("COMP009", "Gildan")] == (7, 0) and per[("COMP010", "Gildan")] == (5, 0)   # dobara chalane pe nayi 0


def test_scraped_at_is_export_time_and_reimport_adds_nothing(db, xlsx):
    imp.import_file(xlsx, EXPORTED)
    with db() as s:
        stamps = {r.scraped_at.replace(tzinfo=None) for r in s.scalars(select(P))}
        count = len(list(s.scalars(select(P))))
    assert stamps == {datetime(2026, 12, 22, 13, 24)}                                 # abhi ka time nahi
    again = imp.import_file(xlsx, EXPORTED)
    assert again["rows"] == 20 and again["new"] == 0
    with db() as s:
        assert len(list(s.scalars(select(P)))) == count
    other = imp.import_file(xlsx, datetime(2026, 12, 23, tzinfo=timezone.utc))        # naya export time = naya snapshot
    assert other["new"] == 20


def test_prices_are_decimal_two_places(db, xlsx):
    imp.import_file(xlsx, EXPORTED)
    with db() as s:
        assert {r.price for r in s.scalars(select(P))} >= {Decimal("3.50"), Decimal("1.80")}


def test_exported_at_parsing():
    assert imp.parse_exported_at(imp.DEFAULT_EXPORTED_AT) == EXPORTED
    assert imp.parse_exported_at("2026-12-22 13:24+00:00") == EXPORTED
    with pytest.raises(SystemExit):
        imp.parse_exported_at("2026-12-22 18:24")                                     # timezone zaroori
    with pytest.raises(SystemExit):
        imp.parse_exported_at("kal")


def test_missing_column_or_sheet_is_a_clear_error(db, tmp_path):
    wb = Workbook()
    wb.active.title = "Styles"
    wb.active.append(["Brand", "Style"])                                              # Category nahi
    wb.save(tmp_path / "bad.xlsx")
    with pytest.raises(SystemExit, match="Category"):
        imp.import_file(tmp_path / "bad.xlsx", EXPORTED)


def test_cli_prints_summary(db, xlsx, capsys):
    imp.main([str(xlsx), "--exported-at", "2026-12-22 18:24+05:00"])
    out = capsys.readouterr().out
    assert "TOTAL" in out and "unmatched style:" not in out and "inactive" in out
    # CLI default = saari categories: 20 (T-Shirt + Long Sleeve, 9999 S&S code ke saath) + 64200 Tank Top (COMP009 + COMP010 qty 1)
    # + 18500 Hoodie (dono qty 1) = 24. 75500 Hammer Hooded T-Shirt skip.
    assert "new rows inserted: 24" in out


# ---------- config: naye brands ----------
NEW_BRANDS = ["AllPro", "Augusta Sportswear", "Champion", "ComfortWash by Hanes", "Independent Trading Co.", "Richardson"]


def test_new_brands_in_settings_and_not_in_s_and_s_api_run():
    assert set(NEW_BRANDS) <= set(config.brand_names())
    for key in ("ssapi", "sscost"):                                                    # S&S API run mein nahi (Excel se aate hain)
        assert not set(NEW_BRANDS) & set(config.competitor(key).get("brand_urls") or {}), key


def test_brand_aliases_for_new_and_existing_brands():
    for raw, want in (("BELLA + CANVAS", "BELLA+CANVAS"), ("ComfortWash by Hanes", "ComfortWash by Hanes"), ("Hanes", "Hanes"),
                      ("AllPro", "AllPro"), ("Augusta Sportswear", "Augusta Sportswear"), ("Champion", "Champion"),
                      ("Independent Trading Co.", "Independent Trading Co."), ("Richardson", "Richardson"),
                      ("Comfort Colors", "Comfort Colors"), ("All Products", None)):
        assert match_brand(raw) == want, raw


def test_style_tables_for_new_brands_and_cvc():
    from app.normalize import match_style, norm_size
    assert match_style("64000CVC", "Gildan", need_alias=False) == "67000"
    assert match_style("64440CVC", "Gildan", need_alias=False) == "67400"
    assert match_style("PRM180PT", "Independent Trading Co.", need_alias=False) == "PRM180PT"
    assert match_style("48000Y", "AllPro", need_alias=False) == "48000Y"
    assert match_style("GDH11B", "ComfortWash by Hanes", need_alias=False) is None     # unisex, par "11B" youth ban jaata
    assert norm_size("S", "GDH175") == "YS" and norm_size("S", "CH1081") == "YS" and norm_size("S", "GDH100") == "S"

# ---------- LAT, inactive, XXS ----------
LAT_STYLES = [("LAT", "6901", "Unisex Fine Jersey Tee", "T-Shirts - Premium"),
              ("LAT", "6101", "Youth Fine Jersey Tee", "T-Shirts - Premium")]


def test_lat_6901_black_row_imports(db, tmp_path):
    """LAT (word alias 'lat') + 6901 Black: COMP009 list + case tier, COMP010 cost; youth 6101 S -> YS."""
    skus = [("LAT", "6901", "Black", "L", 3.10, 4.50, 4.00, 36), ("LAT", "6101", "White", "S", 2.00, 3.00, None, None)]
    imp.import_file(build_xlsx(tmp_path / "lat.xlsx", LAT_STYLES, skus), EXPORTED)
    assert rows_of(db) == {
        ("COMP009", "LAT", "6901", "Black", "L", 1): 4.50, ("COMP009", "LAT", "6901", "Black", "L", 36): 4.00,
        ("COMP010", "LAT", "6901", "Black", "L", 1): 3.10,
        ("COMP009", "LAT", "6101", "White", "YS", 1): 3.00, ("COMP010", "LAT", "6101", "White", "YS", 1): 2.00,
    }


def test_inactive_rows_skipped_unless_flag(db, tmp_path):
    """S&S ne LAT band kiya (Active = No): default skip (brand-wise count), --include-inactive se import."""
    path = build_xlsx(tmp_path / "lat_off.xlsx", LAT_STYLES, [("LAT", "6901", "Black", "L", 3.10, 4.50, None, None, "No")])
    res = imp.import_file(path, EXPORTED)
    assert res["rows"] == 0 and res["stats"]["by_brand"][("LAT", "inactive")] == 1
    res = imp.import_file(path, EXPORTED, include_inactive=True)
    assert res["rows"] == res["new"] == 2 and res["stats"]["inactive_included"] == 1 and res["stats"]["inactive"] == 0


def test_cli_include_inactive_flag(db, tmp_path, capsys):
    path = build_xlsx(tmp_path / "lat_off.xlsx", LAT_STYLES, [("LAT", "6901", "Black", "L", 3.10, 4.50, None, None, "No")])
    imp.main([str(path)])
    assert "new rows inserted: 0" in capsys.readouterr().out
    imp.main([str(path), "--include-inactive"])
    out = capsys.readouterr().out
    assert "new rows inserted: 2" in out and "skipped SKU rows by brand" in out


def test_xxs_is_a_valid_size_before_xs(db, tmp_path):
    assert norm_size("XXS") == "XXS" and norm_size("2XS") == "XXS" and norm_size("XS") == "XS"
    assert NORMALIZE_SIZE_ORDER.index("XXS") + 1 == NORMALIZE_SIZE_ORDER.index("XS")
    assert api.size_sort_key("XXS") < api.size_sort_key("XS") < api.size_sort_key("S")
    assert expand_sizes("XXS-S") == ["XXS", "XS", "S"]
    path = build_xlsx(tmp_path / "xxs.xlsx", None, [("Champion", "CH1000", "Black", "XXS", 4.10, 6.00, None, None)])
    imp.import_file(path, EXPORTED)
    assert rows_of(db) == {("COMP009", "Champion", "CH1000", "Black", "XXS", 1): 6.00,
                           ("COMP010", "Champion", "CH1000", "Black", "XXS", 1): 4.10}
