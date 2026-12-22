"""
Blankstyle: price colour pe depend karta hai. Asli JERZEES 29LS pages (default = Azalea, ?color=white, ?color=black).
Screenshot: White S-XL sample 5.63 | regular 9.37 | $100+ 8.90 ... $3000+ 7.87; Black regular 11.68 ... $3000+ 9.81.
"""
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

from app import pipeline
from app.scrapers import base, blankstyle

FX = Path(__file__).parent / "fixtures"
URL = "https://www.blankstyle.com/29ls-jerzees-adult-long-sleeve-heavyweight-5050-blend-t-shirt"


def read(name):
    return (FX / name).read_text(encoding="utf-8-sig")


class FakeClient:
    """URL ke ?color= se saved page do; requests gino."""
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, **kw):
        self.calls.append(url)
        key = url.split("?color=")[1] if "?color=" in url else ""
        return SimpleNamespace(url=url, text=self.pages[key])


def run(client, monkeypatch):
    """discover_and_extract ko fake client ke saath chalao -> {(color, size, qty): price}."""
    monkeypatch.setattr(blankstyle, "client_for", lambda cfg: client)
    base.reset_run("JERZEES")
    listing = next(blankstyle.discover_and_extract({"product_urls": [URL]}))
    out, _ = pipeline.rows_for_listing({"id": "COMP005", "brand": "JERZEES"}, listing, "2026-01-01")
    return {(r["color"], r["size"], r["quantity"]): r["price"] for r in out}


def pages():
    return {"": read("blankstyle_29ls_default.html"), "white": read("blankstyle_29ls_white.html"),
            "black": read("blankstyle_29ls_black.html")}


def test_page_helpers():
    assert blankstyle.selected_color(read("blankstyle_29ls_default.html")) == "Azalea"
    assert blankstyle.selected_color(read("blankstyle_29ls_white.html")) == "White"
    assert blankstyle.selected_color(read("blankstyle_29ls_black.html")) == "Black"
    assert blankstyle.color_slug("Solid Black Blend") == "solid-black-blend"
    assert blankstyle.pick_name(read("blankstyle_29ls_default.html"), "White") == "White"


def test_each_color_uses_its_own_table(monkeypatch):
    client = FakeClient(pages())
    got = run(client, monkeypatch)
    assert client.calls == [URL, f"{URL}?color=white", f"{URL}?color=black"]
    for size in ("S", "M", "L", "XL"):
        assert got[("White", size, 1)] == D("9.37")             # regular (tag icon), sample 5.63 nahi
        assert got[("Black", size, 1)] == D("11.68")
    white_m = {q: p for (c, s, q), p in got.items() if (c, s) == ("White", "M")}
    assert white_m == {1: D("9.37"), 12: D("8.90"), 30: D("8.62"), 60: D("8.43"), 185: D("8.15"), 382: D("7.87")}
    assert got[("Black", "L", 306)] == D("9.81")                # ceil(3000 / 9.81): Black ki apni table
    assert got[("White", "2XL", 1)] == D("11.91") and got[("Black", "2XL", 1)] == D("13.89")   # Toggle Sizes rows
    assert got[("White", "3XL", 1)] == D("15.49")
    assert D("5.63") not in got.values() and D("7.01") not in got.values()                      # sample kabhi nahi


def test_wrong_selected_color_is_skipped(monkeypatch):
    p = pages()
    p["black"] = read("blankstyle_29ls_default.html")           # ?color=black pe Azalea khula
    got = run(FakeClient(p), monkeypatch)
    assert {c for c, _, _ in got} == {"White"}
    assert any("Black (Black) page nahi khula, selected = Azalea" in i for i in base.RUN["issues"])


def test_alias_name_used_for_param():
    html = ('<option value="1" selected="selected" data-content="Dark Grey Heather As low as $4.90"></option>'
            '<option value="2" data-content="Solid Black Blend As low as $4.90"></option>'
            '<option value="3" data-content="Black Heather As low as $4.90"></option>'
            '<option value="4" data-content="Solid White Blend As low as $4.90"></option>')
    assert blankstyle.pick_name(html, "Black") == "Solid Black Blend"          # heather nahi
    assert blankstyle.color_slug(blankstyle.pick_name(html, "White")) == "solid-white-blend"
