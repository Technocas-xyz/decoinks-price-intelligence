"""
Order page columns layout: GET / POST /api/layout (team default), table ui_layouts.
conftest ki temp SQLite pe (init_db() table banata hai); har test se pehle table khaali.
"""
import base64

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.exc import IntegrityError

from app import api
from app.db import UiLayout, engine, init_db

LAYOUT = {"version": 1, "columns": [{"id": "num", "visible": True, "frozen": False},
                                    {"id": "ss", "visible": False, "frozen": True},
                                    {"id": "comp_COMP001", "visible": True, "frozen": False}]}


@pytest.fixture()
def client():
    init_db()
    with api.Session() as s:
        s.execute(delete(UiLayout))
        s.commit()
    return TestClient(api.app)


def get(client, page="order_compare"):
    return client.get("/api/layout", params={"page": page})


def post(client, layout, page="order_compare"):
    return client.post("/api/layout", json={"page": page, "layout": layout})


def rows():
    with api.Session() as s:
        return s.scalar(select(func.count()).select_from(UiLayout))


# ---------- basic flow ----------
def test_get_empty_returns_null(client):
    r = get(client)
    assert r.status_code == 200 and r.json() == {"layout": None}


def test_post_then_get_returns_same_layout(client):
    r = post(client, LAYOUT)
    assert r.status_code == 200 and r.json() == {"ok": True, "page": "order_compare"}
    got = get(client)
    assert got.status_code == 200 and got.json() == {"layout": LAYOUT}
    unicode_layout = {"version": 1, "columns": [{"id": "x", "visible": True, "frozen": False, "label": "Ünït — ✓"}]}
    post(client, unicode_layout)
    assert get(client).json() == {"layout": unicode_layout}


def test_second_post_overwrites_same_row(client):
    other = {"version": 1, "columns": [{"id": "qty", "visible": False, "frozen": False}]}
    post(client, LAYOUT)
    assert post(client, other).status_code == 200
    assert get(client).json() == {"layout": other}               # purana nahi
    assert rows() == 1                                           # upsert: page ke liye ek hi row


def test_pages_are_independent(client):
    other = {"version": 1, "columns": []}
    post(client, LAYOUT)
    post(client, other, page="other_page")
    assert get(client).json() == {"layout": LAYOUT} and get(client, "other_page").json() == {"layout": other}
    assert get(client, "never_saved").json() == {"layout": None} and rows() == 2


# ---------- validation ----------
@pytest.mark.parametrize("page", ["Order-Compare", "order compare", "page1", "ORDER", "../etc", "", "a" * 51, "order.compare"])
def test_bad_page_name_is_400(client, page):
    assert get(client, page).status_code == 400
    assert post(client, LAYOUT, page=page).status_code == 400
    assert rows() == 0 and get(client).json() == {"layout": None}


def test_valid_page_names_pass(client):
    for page in ("order_compare", "a", "_", "a" * 50):
        assert post(client, LAYOUT, page=page).status_code == 200, page


def test_layout_must_be_a_json_object(client):
    assert client.post("/api/layout", json={"page": "order_compare", "layout": [1, 2]}).status_code == 422
    assert client.post("/api/layout", json={"page": "order_compare", "layout": "x"}).status_code == 422
    assert client.post("/api/layout", json={"layout": LAYOUT}).status_code == 422          # page nahi
    assert client.get("/api/layout").status_code == 422                                     # page query nahi
    assert rows() == 0


def test_oversized_layout_is_413_and_nothing_saved(client):
    assert post(client, {"columns": [{"id": "x" * 25000}]}).status_code == 413
    assert rows() == 0 and get(client).json() == {"layout": None}
    post(client, LAYOUT)
    assert post(client, {"blob": "y" * 30000}).status_code == 413
    assert get(client).json() == {"layout": LAYOUT}                                         # purana bacha raha


def test_size_limit_is_exactly_under_20_kb(client):
    # compact JSON {"b":"zzz..."} = n + 8 bytes: 20479 theek, 20480 (= 20 KB) 413
    assert post(client, {"b": "z" * (20 * 1024 - 1 - 8)}).status_code == 200
    assert post(client, {"b": "z" * (20 * 1024 - 8)}).status_code == 413


# ---------- table / login ----------
def test_init_db_creates_table_and_page_is_unique(client):
    assert inspect(engine).has_table("ui_layouts")
    cols = {c["name"] for c in inspect(engine).get_columns("ui_layouts")}
    assert cols == {"id", "page", "layout_json", "updated_at"}
    with api.Session() as s:
        s.add(UiLayout(page="dup", layout_json="{}"))
        s.commit()
        s.add(UiLayout(page="dup", layout_json="{}"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_corrupt_row_reads_as_null(client):
    with api.Session() as s:
        s.add(UiLayout(page="order_compare", layout_json="not json {"))
        s.commit()
    assert get(client).json() == {"layout": None}


def test_layout_endpoints_need_login(monkeypatch):
    monkeypatch.setattr(api, "AUTH", ("admin", "s3cret"))
    c = TestClient(api.app)
    assert c.get("/api/layout", params={"page": "order_compare"}).status_code == 401
    assert c.post("/api/layout", json={"page": "order_compare", "layout": LAYOUT}).status_code == 401
    ok = {"Authorization": "Basic " + base64.b64encode(b"admin:s3cret").decode()}
    init_db()
    assert c.get("/api/layout", params={"page": "order_compare"}, headers=ok).status_code == 200


def test_existing_catalog_response_format_unchanged(client):
    d = client.get("/api/catalog").json()
    assert set(d) == {"competitors", "brands"}


# ---------- page wiring ----------
def test_order_page_uses_layout_api_and_storage_key():
    html = (api.STATIC / "order_compare.html").read_text(encoding="utf-8-sig")
    assert 'const LAYOUT_KEY = "orderCompareLayout_v1";' in html
    assert 'getJSON("/api/layout?page=" + LAYOUT_PAGE)' in html and 'getJSON("/api/layout", {method: "POST"' in html
    assert 'const LAYOUT_PAGE = "order_compare";' in html
    assert "loadLocalLayout() || await loadTeamLayout() || builtinLayout()" in html              # load order
    assert "const team = await loadTeamLayout();" in html and "layout = team || builtinLayout();" in html    # reset order
    for fn in ("openColPanel", "saveMyLayout", "saveTeamLayout", "resetLayout", "applySticky"):
        assert f"function {fn}(" in html or f"async function {fn}(" in html, fn
    assert "const displayCols" not in html and "function displayCols(" in html
    # Excel bhi wahi visible columns / order
    export = html[html.index("function downloadExcel()"):]
    assert "displayCols(columnDefs(comps))" in export
