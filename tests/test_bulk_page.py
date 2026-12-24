"""
Bulk page (static/index.html): nav tabs, quantities, single S&S column, S&S kabhi lowest nahi, margin, Excel order.
Logic = BULK-LOGIC block (pure JS): node mein chalta hai, node na ho to skip.
"""
import html as htmllib
import json
import shutil
import subprocess

import pytest

from app import api

NODE = shutil.which("node")
DASH = (api.STATIC / "index.html").read_text(encoding="utf-8-sig")
ORDER = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
BLOCK = DASH[DASH.index("/* BULK-LOGIC-START"):DASH.index("/* BULK-LOGIC-END */")]
needs_node = pytest.mark.skipif(not NODE, reason="node nahi mila")
QTYS = [1, 6, 12, 24, 36, 48, 72, 100, 144, 200, 288, 400, 500, 750, 1000]


def run_js(expr):
    script = BLOCK + f"\nconsole.log(JSON.stringify({expr}));"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def matrix(rows, ids=("COMP001", "COMP002", "COMP009", "COMP010")):
    """rows = [(qty, [prices in ids order])] -> /matrix jaisa jawab (names backend wale)."""
    names = {"COMP001": "Alpha", "COMP002": "Beta", "COMP009": "S&S Activewear", "COMP010": "S&S (Our Cost)"}
    return {"competitors": [{"id": i, "name": names[i]} for i in ids],
            "rows": [{"quantity": q, "prices": p} for q, p in rows]}


def model(d):
    return run_js(f"buildModel({json.dumps(d)})")


def test_nav_tabs_on_both_pages_with_current_highlighted():
    for html, current, other in ((ORDER, "/order", "/dashboard"), (DASH, "/dashboard", "/order")):
        assert f'<a href="{current}" class="active">' in html
        assert f'<a href="{other}">' in html
    assert "Order Comparison</a>" in DASH and "Bulk Pricing</a>" in ORDER
    assert 'id="status"' in DASH and 'id="status"' in ORDER                  # badge rehta hai


def test_bulk_quantities_and_custom_qty_input():
    assert "const QTYS = [1, 6, 12, 24, 36, 48, 72, 100, 144, 200, 288, 400, 500, 750, 1000];" in DASH
    assert 'id="customQty"' in DASH and 'id="addQtyBtn"' in DASH
    assert "5,10,15,20" not in DASH


@needs_node
def test_quantity_list_and_custom_rows_sorted():
    assert run_js("allQtys()") == QTYS
    assert run_js("(extraQty.add(30), extraQty.add(6), extraQty.add(2000), allQtys())") == sorted(set(QTYS) | {30, 2000})


@needs_node
def test_only_one_ss_column_and_comp009_hidden():
    shown = run_js('shownComps([{id:"COMP001",name:"Alpha"},{id:"COMP009",name:"S&S Activewear"},{id:"COMP010",name:"S&S (Our Cost)"}])')
    assert [(c["id"], c["name"]) for c in shown] == [("COMP001", "Alpha"), ("COMP010", "S&S")]
    m = model(matrix([(1, ["3.00", "2.50", "1.00", "1.90"])]))
    assert m["head"] == ["Alpha", "Beta", "S&S", "Margin"] and m["hasSS"] is True
    assert [c["price"] for c in m["rows"][0]["cells"]] == [3.0, 2.5] and m["rows"][0]["ss"]["price"] == 1.9      # COMP010 ka price, COMP009 ka nahi


@needs_node
def test_ss_is_never_lowest_even_when_cheapest():
    m = model(matrix([(1, ["3.00", "2.50", "1.00", "0.50"])]))
    r = m["rows"][0]
    assert [c["low"] for c in r["cells"]] == [False, True]           # green sirf competitors mein
    assert r["ss"]["low"] is False
    # sirf S&S ka price ho: koi green nahi
    m = model(matrix([(1, [None, None, "1.00", "0.50"])]))
    assert m["rows"][0]["ss"]["low"] is False and [c["low"] for c in m["rows"][0]["cells"]] == [False, False]
    assert "ss.low" not in BLOCK and "low: false" in BLOCK


@needs_node
def test_margin_is_cheapest_competitor_minus_ss_and_percent():
    m = model(matrix([(1, ["3.00", "2.50", "1.00", "2.00"]), (6, ["3.00", "2.50", "1.00", "2.60"]), (12, [None, None, "1.00", "2.00"]),
                      (24, ["3.00", "2.50", "1.00", None])]))
    r1, r2, r3, r4 = m["rows"]
    assert r1["margin"]["amt"] == pytest.approx(0.50) and r1["margin"]["pct"] == pytest.approx(20.0)      # 2.50 - 2.00; 0.5/2.5
    assert r2["margin"]["amt"] == pytest.approx(-0.10) and r2["margin"]["pct"] == pytest.approx(-4.0)     # negative: competitor sasta
    assert r3["margin"] is None and r4["margin"] is None                  # competitor ya S&S price nahi
    assert "td.neg" in DASH and "r.margin.amt < 0 ? 'neg'" in DASH        # negative laal


@needs_node
def test_no_ss_column_without_comp010_and_no_margin():
    m = model(matrix([(1, ["3.00", "2.50"])], ids=("COMP001", "COMP002")))
    assert m["hasSS"] is False and m["head"] == ["Alpha", "Beta"] and m["rows"][0]["ss"] is None and m["rows"][0]["margin"] is None


@needs_node
def test_down_arrow_when_price_below_previous_row():
    m = model(matrix([(1, ["3.00", "2.50", "1.00", "2.00"]), (6, ["3.00", "2.40", "1.00", "1.90"]), (12, ["3.10", None, "1.00", "1.90"]),
                      (24, ["3.00", "2.30", "1.00", "1.80"])]))
    down = [[c["down"] for c in r["cells"]] + [r["ss"]["down"]] for r in m["rows"]]
    assert down == [[False, False, False], [False, True, True], [False, False, False], [True, False, True]]
    # row 24: Beta ka pichli row (12) null tha -> arrow nahi


def test_excel_export_same_columns_and_order_as_table():
    export = DASH[DASH.index("$('downloadBtn').addEventListener"):]
    assert "buildModel(d)" in export                                       # table wala hi model
    assert "['Quantity', ...m.head.slice(0, m.hasSS ? -1 : undefined)]" in export
    assert "head.push('Margin ($/unit)', 'Margin (%)')" in export


def test_footer_note_and_no_old_ss_labels():
    text = htmllib.unescape(DASH)
    assert "S&S = our supplier price (what S&S charges us), never marked lowest." in text
    assert "Our Cost" not in DASH.replace("S&S (Our Cost)", "").replace("(Our Cost)", "")
    assert "S&S Activewear" not in DASH.replace("name: 'S&S Activewear'", "")
