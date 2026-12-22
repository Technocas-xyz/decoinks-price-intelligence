"""
Login (HTTP Basic) har page / route pe; app bina credentials ke start nahi hoti (ALLOW_NO_AUTH=1 ke bina).
tests/conftest.py ALLOW_NO_AUTH=1 set karta hai (taaki app.api import ho sake); yahan AUTH ko monkeypatch karte hain.
"""
import base64

import pytest
from fastapi.testclient import TestClient

from app import api

USER, PW = "admin", "s3cret pass:word"                      # password mein ':' aur space bhi chalna chahiye


def basic(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


@pytest.fixture()
def secured(monkeypatch):
    monkeypatch.setattr(api, "AUTH", (USER, PW))
    return TestClient(api.app)


# ---------- start-up rule ----------
def test_load_auth_rules():
    assert api.load_auth("u", "p", False) == ("u", "p")
    assert api.load_auth("u", "p", True) == ("u", "p")                       # credentials hon to login hamesha lagta hai
    assert api.load_auth("", "", True) is None                               # ALLOW_NO_AUTH=1: bina login (local dev)
    with pytest.raises(RuntimeError) as err:                                 # kuch set nahi: app start nahi hoti
        api.load_auth("", "", False)
    assert "DASHBOARD_USER" in str(err.value) and "ALLOW_NO_AUTH" in str(err.value)
    for bad in (("u", ""), ("", "p")):                                       # sirf ek set: galti, chupke se open nahi
        with pytest.raises(RuntimeError, match="dono"):
            api.load_auth(*bad, True)


def test_config_reads_env_names():
    from app import config
    assert config.ALLOW_NO_AUTH is True and config.DASHBOARD_USER == "" and config.DASHBOARD_PASSWORD == ""   # conftest ki values
    assert api.AUTH is None                                                  # tests bina login chalte hain


# ---------- har route login ke peeche ----------
def test_every_route_requires_login(secured):
    routes = [(m, r.path) for r in api.app.routes for m in (getattr(r, "methods", None) or ()) if m != "HEAD"]
    assert len(routes) >= 18 and ("GET", "/") in routes and ("POST", "/api/order-compare") in routes
    assert ("GET", "/docs") in routes and ("GET", "/openapi.json") in routes
    for method, path in routes:
        assert "{" not in path, path                                         # is app mein path params nahi
        r = secured.request(method, path)
        assert r.status_code == 401, (method, path)
        assert r.headers["www-authenticate"].startswith("Basic"), path
    assert secured.get("/api/catalog").text == "Login required"              # koi data nahi


@pytest.mark.parametrize("headers", [
    {},                                                                      # header nahi
    basic(USER, "wrong"), basic("other", PW), basic("", ""), basic(USER, ""),
    {"Authorization": "Bearer abc"}, {"Authorization": "Basic"},
    {"Authorization": "Basic !!!not-base64!!!"},
    {"Authorization": "Basic " + base64.b64encode(b"nocolon").decode()},
    {"Authorization": "Basic " + base64.b64encode(b"\xff\xfe:\xff").decode()},   # utf-8 nahi
])
def test_bad_credentials_rejected(secured, headers):
    assert secured.get("/competitors", headers=headers).status_code == 401


def test_correct_credentials_pass(secured):
    r = secured.get("/competitors", headers=basic(USER, PW))
    assert r.status_code == 200 and {"COMP001", "COMP009"} <= {c["id"] for c in r.json()}
    assert basic(USER, PW)["Authorization"].lower().startswith("basic ")
    assert secured.get("/competitors", headers={"authorization": basic(USER, PW)["Authorization"]}).status_code == 200


def test_pages_served_only_after_login(secured, tmp_path, monkeypatch):
    (tmp_path / "order_compare.html").write_text("<html>ORDER</html>", encoding="utf-8")
    (tmp_path / "index.html").write_text("<html>DASH</html>", encoding="utf-8")
    monkeypatch.setattr(api, "STATIC", tmp_path)
    for path, word in (("/", "ORDER"), ("/order", "ORDER"), ("/dashboard", "DASH")):
        assert secured.get(path).status_code == 401
        r = secured.get(path, headers=basic(USER, PW))
        assert r.status_code == 200 and word in r.text, path


def test_cors_preflight_is_not_blocked_by_login(secured):
    pre = secured.options("/api/order-compare", headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "POST",
                                                          "Access-Control-Request-Headers": "authorization,content-type"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "http://127.0.0.1:8000"
    assert secured.post("/api/order-compare", json={"competitors": [], "items": []}).status_code == 401   # asli request pe login


def test_no_auth_mode_leaves_everything_open(monkeypatch):
    monkeypatch.setattr(api, "AUTH", None)
    assert TestClient(api.app).get("/competitors").status_code == 200
