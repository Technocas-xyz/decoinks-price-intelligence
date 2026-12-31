"""export_excel.py --full: Summary / Comparison (1 pc) / All Prices. Temp SQLite DB, koi network nahi."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import export_excel
from app.db import Base, CompetitorPriceHistory as P

UTC = timezone.utc
OLD, NEW = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
NOW = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


@pytest.fixture()
def xlsx(tmp_path):
    """
    Gildan 5000 White M: Ninja 2.60, Jiffy 2.50 (+ Jiffy tier 12 pcs 2.30 estimate, cart 99), S&S list 3.50 / cost 1.80 (qty 1).
    5000 White L: sirf S&S list (cost nahi) -> margin blank. 5000 Black S: sirf Ninja.  Hoodies 18500 White S: ShirtSpace + cost.
    Long Sleeve 2400: Blank Apparel. Purana snapshot (OLD): Ninja 5000 White M 9.99 -> export mein nahi.
    Navy color, COMP006: export mein nahi. 5000 XL aur S ka order test.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'ex.db'}", future=True)
    Base.metadata.create_all(engine)
    rows = [("COMP001", "5000", "T-Shirt", "White", "M", 1, "2.60", NEW, False, None),
            ("COMP001", "5000", "T-Shirt", "White", "M", 1, "9.99", OLD, False, None),       # purana snapshot
            ("COMP004", "5000", "T-Shirt", "White", "M", 1, "2.50", NEW, False, None),
            ("COMP004", "5000", "T-Shirt", "White", "M", 12, "2.30", NEW, True, "99"),
            ("COMP009", "5000", "T-Shirt", "White", "M", 1, "3.50", NEW, False, None),
            ("COMP010", "5000", "T-Shirt", "White", "M", 1, "1.80", NEW, False, None),
            ("COMP009", "5000", "T-Shirt", "White", "L", 1, "3.60", NEW, False, None),      # cost nahi
            ("COMP001", "5000", "T-Shirt", "Black", "S", 1, "2.70", NEW, False, None),
            ("COMP001", "5000", "T-Shirt", "White", "XL", 1, "2.80", NEW, False, None),
            ("COMP001", "5000", "T-Shirt", "White", "S", 1, "2.55", NEW, False, None),
            ("COMP003", "18500", "Hoodies", "White", "S", 1, "9.00", NEW, False, None),
            ("COMP010", "18500", "Hoodies", "White", "S", 1, "6.00", NEW, False, None),
            ("COMP002", "2400", "Long Sleeve", "White", "M", 1, "4.00", NEW, False, None),
            ("COMP001", "5000", "T-Shirt", "Navy", "M", 1, "2.00", NEW, False, None),      # color nahi
            ("COMP006", "5000", "T-Shirt", "White", "M", 1, "1.00", NEW, False, None),     # seller nahi
            ("COMP001", "3000", None, "White", "M", 1, "3.00", NEW, False, None)]          # category NULL = T-Shirt
    with sessionmaker(engine)() as s:
        for cid, style, cat, color, size, qty, price, at, est, cart in rows:
            s.add(P(competitor_id=cid, brand="Gildan", style_no=style, color=color, size=size, quantity=qty, price=Decimal(price),
                    scraped_at=at, product_url=f"https://x.test/{style}", category=cat, is_estimate=est,
                    cart_min=None if cart is None else Decimal(cart)))
        s.commit()
    path, n = export_excel.export_full(tmp_path / "out" / "all.xlsx", sessionmaker(engine), NOW)
    return load_workbook(path), n


def test_three_sheets_with_exact_names(xlsx):
    wb, _ = xlsx
    assert wb.sheetnames == ["Summary", "Comparison (1 pc)", "All Prices"]


def sheet_rows(ws):
    return [[c.value for c in row] for row in ws.iter_rows(min_row=2)]


def test_only_latest_snapshot_valid_color_and_sellers(xlsx):
    wb, n = xlsx
    prices = sheet_rows(wb["All Prices"])
    assert n == len(prices) == 13
    assert not any(r[7] == 9.99 for r in prices)                                    # purana snapshot nahi
    assert {r[3] for r in prices} == {"White", "Black"} and "Gildan" == prices[0][1]
    assert {r[5] for r in prices} == {"Ninja Blanks", "Blank Apparel", "ShirtSpace", "Jiffy", "S&S List", "S&S (Our Cost)"}   # COMP006 nahi
    assert [r[0] for r in prices if r[2] == "3000"] == ["T-Shirt"]                  # NULL category = T-Shirt


def test_all_prices_estimate_cart_min_and_sorting(xlsx):
    wb, _ = xlsx
    ws = wb["All Prices"]
    assert [c.value for c in ws[1]] == ["Category", "Brand", "Style", "Color", "Size", "Seller", "Min Qty", "Unit Price ($)",
                                        "Estimate", "Cart Min ($)", "Scraped At (UTC)", "Product URL"]
    tier = next(r for r in sheet_rows(ws) if r[6] == 12)
    assert tier[5] == "Jiffy" and tier[7] == 2.30 and tier[8] == "Yes" and tier[9] == 99 and tier[10] == "2026-02-01 00:00:00"
    assert all(r[8] in ("Yes", "", None) for r in sheet_rows(ws)) and sum(1 for r in sheet_rows(ws) if r[8] == "Yes") == 1
    order = [r[0] for r in sheet_rows(ws)]
    assert order == sorted(order, key=["T-Shirt", "Long Sleeve", "Hoodies", "Sweatshirts", "Tank Tops"].index)      # category order
    sizes = [r[4] for r in sheet_rows(ws) if r[2] == "5000" and r[3] == "White" and r[5] == "Ninja Blanks"]
    assert sizes == ["S", "M", "XL"]                                                # S, M, XL order
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref and ws["A1"].font.name == "Arial" and ws["A1"].font.bold
    assert ws["H2"].number_format == "$#,##0.00"


def test_comparison_columns_and_cheapest_formula_ignores_ss(xlsx):
    wb, _ = xlsx
    ws = wb["Comparison (1 pc)"]
    assert [c.value for c in ws[1]] == ["Category", "Brand", "Style", "Color", "Size", "Ninja Blanks", "Blank Apparel", "ShirtSpace", "Jiffy",
                                        "Blankstyle", "Cheapest Competitor ($)", "S&S Our Cost ($)", "S&S List ($)", "Margin ($)", "Margin %"]
    rows = {(r[2], r[3], r[4]): i for i, r in enumerate(sheet_rows(ws), start=2)}
    m = rows[("5000", "White", "M")]
    assert [ws.cell(m, c).value for c in range(6, 11)] == [2.60, None, None, 2.50, None]       # qty 1 hi (tier 2.30 nahi)
    assert ws.cell(m, 11).value == f'=IF(COUNT(F{m}:J{m})=0,"",MIN(F{m}:J{m}))'                # sirf F:J: S&S (L, M) nahi
    assert ws.cell(m, 12).value == 1.80 and ws.cell(m, 13).value == 3.50
    assert ws.cell(m, 14).value == f'=IF(OR(K{m}="",L{m}=""),"",K{m}-L{m})'
    assert ws.cell(m, 15).value == f'=IF(OR(K{m}="",L{m}=""),"",N{m}/K{m})'
    assert ws.cell(m, 11).number_format == "$#,##0.00" and ws.cell(m, 15).number_format == "0.0%"


def test_margin_blank_when_our_cost_missing_and_rows_without_prices_skipped(xlsx):
    wb, _ = xlsx
    ws = wb["Comparison (1 pc)"]
    rows = {(r[2], r[3], r[4]): i for i, r in enumerate(sheet_rows(ws), start=2)}
    lrow = rows[("5000", "White", "L")]                                            # sirf S&S List: competitor nahi, cost nahi
    assert ws.cell(lrow, 12).value is None and ws.cell(lrow, 13).value == 3.60
    assert f'L{lrow}=""' in ws.cell(lrow, 14).value and f'K{lrow}=""' in ws.cell(lrow, 14).value     # formula blank deti hai
    assert all(ws.cell(lrow, c).value is None for c in range(6, 11))
    assert ("5000", "Black", "S") in rows and ("18500", "White", "S") in rows and ("2400", "White", "M") in rows
    assert ("5000", "White", "M") in rows and len(rows) == 8
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref


def test_summary_counts_totals_confidential_and_latest_times(xlsx):
    wb, _ = xlsx
    ws = wb["Summary"]
    text = [c.value for row in ws.iter_rows() for c in row if c.value]
    assert any("CONFIDENTIAL: S&S (Our Cost) is private" in str(v) for v in text)
    conf = next(c for row in ws.iter_rows() for c in row if c.value and str(c.value).startswith("CONFIDENTIAL"))
    assert conf.font.bold and conf.font.color.rgb.endswith("C00000")
    head = next(i for i, row in enumerate(ws.iter_rows(), start=1) if row[1].value == "Ninja Blanks")
    assert [c.value for c in ws[head]][1:] == ["Ninja Blanks", "Blank Apparel", "ShirtSpace", "Jiffy", "Blankstyle", "S&S (Our Cost)"]
    table = {ws.cell(r, 1).value: [ws.cell(r, c).value for c in range(2, 8)] for r in range(head + 1, head + 7)}
    assert table["T-Shirt"] == [2, 0, 0, 1, 0, 1]                  # Ninja: 5000 + 3000 (NULL), Jiffy: 5000, cost: 5000
    assert table["Long Sleeve"] == [0, 1, 0, 0, 0, 0] and table["Hoodies"] == [0, 0, 1, 0, 0, 1]
    assert table["Sweatshirts"] == [0] * 6 and table["Tank Tops"] == [0] * 6
    assert table["Total"][0] == f"=SUM(B{head + 1}:B{head + 5})"
    assert "Source:" in str(ws["A2"].value) and "2026-03-01" in str(ws["A2"].value)
    assert any(v == "2026-02-01 00:00:00" for v in text) and any(v == "no data" for v in text)       # Blankstyle: koi data nahi
    assert any("Comparison (1 pc)" in str(v) for v in text) and any("All Prices" in str(v) for v in text)       # legend


def test_cli_flags_and_default_path(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(export_excel, "export_full", lambda out=None, **kw: calls.append(out) or (tmp_path / "x.xlsx", 0))
    export_excel.cli(["--full", "--out", str(tmp_path / "a.xlsx")])
    export_excel.cli(["--full"])
    assert calls == [str(tmp_path / "a.xlsx"), None] and "Saved" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        export_excel.cli(["--out", "a.xlsx"])                                       # --out sirf --full ke saath
    old = []
    monkeypatch.setattr(export_excel, "main", lambda: old.append(1))
    export_excel.cli([])
    assert old == [1]                                                               # purana behaviour same


def test_default_out_is_under_gitignored_data_dir():
    import inspect
    from app import config
    src = inspect.getsource(export_excel.export_full)
    assert '"data" / "exports"' in src and "Competitor_Prices_All_" in src
    ignore = (config.ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "data/" in ignore.splitlines() and "*.xlsx" in ignore.splitlines()
