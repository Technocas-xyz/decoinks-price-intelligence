"""
Order page: ek "S&S" group (COMP010 data; Unit | Amount | Margin), purane saved layouts migrate.
Layout logic = static/order_compare.html ka LAYOUT-LOGIC block (pure JS): node mein chalta hai, node na ho to skip.
"""
import json
import shutil
import subprocess

import pytest

from app import api

NODE = shutil.which("node")
HTML = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
START, END = "/* LAYOUT-LOGIC-START", "/* LAYOUT-LOGIC-END */"
BLOCK = HTML[HTML.index(START):HTML.index(END) + len(END)]
DEFS = [{"id": i} for i in ("num", "qty", "ss", "comp_COMP001")]


def run_js(expr):
    """LAYOUT-LOGIC block + ek expression (JSON ban ke wapas)."""
    script = BLOCK + f"\nconst defs = {json.dumps(DEFS)};\nconsole.log(JSON.stringify({expr}));"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def col(i, visible=True, frozen=False):
    return {"id": i, "visible": visible, "frozen": frozen}


needs_node = pytest.mark.skipif(not NODE, reason="node nahi mila")


@needs_node
def test_old_our_cost_becomes_ss_with_same_visible_frozen_and_position():
    legacy = {"version": 1, "columns": [col("num"), col("our_cost", visible=False), col("qty")]}
    got = run_js(f"completeLayout({json.dumps(legacy)}, defs)")
    assert got["columns"] == [col("num"), col("ss", visible=False), col("qty"), col("comp_COMP001")]    # position wahi, naya end mein

    frozen = {"version": 1, "columns": [col("num"), col("qty"), col("our_cost", frozen=True)]}
    got = run_js(f"completeLayout({json.dumps(frozen)}, defs)")
    assert got["columns"][0] == col("ss", frozen=True) and [c["id"] for c in got["columns"]] == ["ss", "num", "qty", "comp_COMP001"]


@needs_node
def test_old_ss_list_is_ignored():
    legacy = {"version": 1, "columns": [col("num"), col("ss_list", visible=False, frozen=True), col("qty")]}
    got = run_js(f"completeLayout({json.dumps(legacy)}, defs)")
    assert "ss_list" not in [c["id"] for c in got["columns"]]
    assert [c["id"] for c in got["columns"]] == ["num", "qty", "ss", "comp_COMP001"]     # ss (naya) end mein visible, frozen nahi
    assert got["columns"][2] == col("ss")


@needs_node
def test_both_old_ids_only_our_cost_counts_and_no_duplicates():
    legacy = {"version": 1, "columns": [col("ss_list", frozen=True), col("our_cost", visible=False), col("our_cost"), col("ss")]}
    got = run_js(f"completeLayout({json.dumps(legacy)}, defs)")
    ids = [c["id"] for c in got["columns"]]
    assert ids.count("ss") == 1 and "ss_list" not in ids and "our_cost" not in ids
    assert next(c for c in got["columns"] if c["id"] == "ss")["visible"] is False        # pehla our_cost jeeta


@needs_node
def test_garbage_entries_do_not_crash():
    for bad in ("null", "[]", '{"columns": null}', '{"columns": [null, {}, {"id": 5}, "x", {"id": "qty", "visible": false}]}'):
        got = run_js(f"completeLayout({bad}, defs)")
        assert got["version"] == 1 and {c["id"] for c in got["columns"]} >= {"num", "qty", "ss", "comp_COMP001"}, bad
    got = run_js('completeLayout({"columns": [null, {}, {"id": 5}, {"id": "qty", "visible": false}]}, defs)')
    assert col("qty", visible=False) in got["columns"]
    assert run_js('migrateColumns(undefined)') == []


@needs_node
def test_load_paths_migrate_via_clean_layout():
    """localStorage aur /api/layout dono loaders cleanLayout se guzarte hain (our_cost -> ss, ss_list ignore)."""
    assert "const cleanLayout = l => ({version: 1, columns: migrateColumns(l.columns)});" in HTML
    assert "validLayout(l) ? cleanLayout(l) : null" in HTML and "validLayout(d.layout) ? cleanLayout(d.layout) : null" in HTML
    assert 'const BUILTIN_IDS = [...BASE_COLS.map(c => c[0]), "ss"];' in HTML              # default: base, S&S, phir competitors
    assert run_js('completeLayout({"version":1,"columns":[]}, defs)')["columns"] == [col(d["id"]) for d in DEFS]


def test_old_ids_exist_only_inside_migration_block():
    outside = HTML.replace(BLOCK, "")
    for needle in ('"our_cost"', '"ss_list"', "our_cost", "ss_list"):
        assert needle not in outside, needle


def test_single_ss_group_in_column_defs_and_excel():
    assert 'comps.filter(c => c.supplier && c.cost).forEach(c => defs.push({id: "ss", label: SS_LABEL, kind: "sup", n: 3, comp: c}));' in HTML
    export = HTML[HTML.index("function downloadExcel()"):]
    assert "shownComps(res.competitors)" in export and "displayCols(columnDefs(comps))" in export        # layout ke hisaab se, COMP009 nahi
    assert "`${SS_LABEL} Unit`" in export and "`${SS_LABEL} Amount`" in export and "Margin vs cheapest competitor ($/unit)" in export
    assert "S&S List" not in HTML and "Our Cost" not in HTML
