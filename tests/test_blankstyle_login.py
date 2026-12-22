"""
Blankstyle login-for-pricing.
- blankstyle_pc54y_login.html: asli PC54Y page ka chhota hissa. Tag (1 pc) price $4.05 dikhta hai (XS-XL),
  sirf bulk tier cells ($250+ ...) 'Low Price' (login ke peeche). -> sirf 1 pc rows, tier rows nahi.
- blankstyle_login_tag_hidden.html: wahi page par tag price bhi 'Low Price'. -> product skip,
  reason 'login required for pricing'.
"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from app import pipeline
from app.scrapers import base, blankstyle

FX = Path(__file__).parent / "fixtures"
URL = "https://www.blankstyle.com/port-company-youth-54-oz-100-cotton-t-shirt-pc54y"
OPTION_ID = {"white": "92881", "jet-black": "92887"}       # ?color= slug -> fixture ka option value


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def page_for(name, url):
    """Fake site: ?color=<slug> pe wahi option selected (default page pe NATURAL selected)."""
    html = read(name)
    slug = url.split("?color=")[1] if "?color=" in url else None
    if slug:
        html = html.replace(' selected="selected"', "")
        oid = OPTION_ID[slug]
        html = html.replace(f'<option value="{oid}" data-content=', f'<option value="{oid}" selected="selected" data-content=')
    return html


def run(name, monkeypatch):
    """Fixture pe discover_and_extract chalao -> (listings, fetched urls)."""
    calls = []

    class FakeClient:
        def get(self, url, **kw):
            calls.append(url)
            return SimpleNamespace(url=url, text=page_for(name, url))

    monkeypatch.setattr(blankstyle, "client_for", lambda cfg: FakeClient())
    base.reset_run("Port & Company")
    return list(blankstyle.discover_and_extract({"product_urls": [URL]})), calls


def test_login_label_stripped_from_color_names():
    html = read("blankstyle_pc54y_login.html")
    names = blankstyle.color_options(html)
    assert "WHITE" in names and "JET BLACK" in names and "BLACK HEATHER" in names
    assert not any("Login" in n for n in names)
    assert blankstyle.page_colors(html) == ["White", "Black"]
    assert blankstyle.selected_color(html) == "NATURAL"


def test_tag_price_read_and_login_tiers_ignored():
    html = read("blankstyle_pc54y_login.html")
    assert blankstyle.parse_bulk_table(html) == [("XS-XL", "4.05", [])]  # 'Low Price' tiers: koi number nahi
    assert blankstyle.hidden_tiers(html) == 4                           # $250+ $500+ $1500+ $3000+
    assert not blankstyle.login_required(html)
    assert not blankstyle.login_required(read("blankstyle_29ls_white.html"))   # normal price page
    assert blankstyle.hidden_tiers(read("blankstyle_29ls_white.html")) == 0


def test_pc54y_gives_1pc_rows_only(monkeypatch):
    listings, calls = run("blankstyle_pc54y_login.html", monkeypatch)
    assert calls == [URL, f"{URL}?color=white", f"{URL}?color=jet-black"]   # login / cart kabhi nahi
    assert len(listings) == 1 and listings[0].style == "PC54Y"
    rows, _ = pipeline.rows_for_listing({"id": 1, "brand": "Port & Company"}, listings[0], datetime(2024, 1, 1))
    assert len(rows) == 10                                              # White + Black x YXS-YXL
    assert {r["quantity"] for r in rows} == {1}                         # tier rows nahi
    assert {str(r["price"]) for r in rows} == {"4.05"}
    assert {r["color"] for r in rows} == {"White", "Black"}
    assert {r["size"] for r in rows} == {"YXS", "YS", "YM", "YL", "YXL"}
    assert base.RUN["login_required"] == 0 and base.RUN["issues"] == []
    assert base.RUN["login_tiers_hidden"] == 8                          # 4 cells x 2 colour pages
    head = pipeline.summary_lines(1, len(rows))[0]
    assert "login_required=0" in head and "login_tiers_hidden=8" in head


def test_tag_hidden_product_skipped_with_reason(monkeypatch):
    html = read("blankstyle_login_tag_hidden.html")
    assert blankstyle.parse_bulk_table(html) == [] and blankstyle.login_required(html)
    listings, calls = run("blankstyle_login_tag_hidden.html", monkeypatch)
    assert listings == [] and calls == [URL]                            # colour pages / login kabhi try nahi
    assert base.RUN["issues"] == [f"{URL}: login required for pricing"]
    assert not any("not available in White/Black" in i for i in base.RUN["issues"])
    assert base.RUN["login_required"] == 1
    assert "login_required=1" in pipeline.summary_lines(0, 0)[0]
