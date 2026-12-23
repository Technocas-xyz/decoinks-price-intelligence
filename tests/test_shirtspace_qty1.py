"""
ShirtSpace: bulk table sirf add-to-cart ke baad bharti hai (LAT, Augusta 1790 / 791, Tultex T202 White). Cart hum kabhi nahi karte:
sirf size box ke upar ka public qty-1 price save hota hai, tier rows nahi; summary mein bulk_needs_cart.
Fixtures (asli LAT 6901 Black page ke hisse): shirtspace_lat6901_black_rendered.html (debug/ss.html, browser ke baad),
shirtspace_lat6901_black_raw.html (server HTML: pehle 7 khaali-price skeleton boxes, phir 10 priced boxes, khaali table).
"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config, pipeline
from app.scrapers import base, shirtspace

FX = Path(__file__).parent / "fixtures"
URL = "https://www.shirtspace.com/lat/t-shirts/2370-lat-6901-unisex-fine-jersey-t-shirt"
PRICES = [("XS", "5.40"), ("S", "5.40"), ("M", "5.40"), ("L", "5.40"), ("XL", "5.40"), ("2XL", "7.27"),
          ("3XL", "11.44"), ("4XL", "11.44"), ("5XL", "12.22"), ("6XL", "12.22")]


def read(name):
    return (FX / name).read_text(encoding="utf-8")


# ---------- parser ----------
def test_rendered_page_qty1_per_size():
    html = read("shirtspace_lat6901_black_rendered.html")                # debug/ss.html ka hissa
    assert shirtspace.size_prices(html) == [(s, p, []) for s, p in PRICES]
    assert shirtspace.empty_price_table(html)                            # table browser mein bhi khaali: bulk tiers out of scope
    assert shirtspace.parse_price_table(html) == []


def test_raw_server_html_skips_empty_skeleton_boxes():
    html = read("shirtspace_lat6901_black_raw.html")
    assert html.count('data-testid="quantitySizeContainer"') == 17       # 7 skeleton (price khaali) + 10 asli
    assert shirtspace.empty_price_table(html)
    assert shirtspace.size_prices(html) == [(s, p, []) for s, p in PRICES]
    assert shirtspace.selected_color(html) == "Black"
    assert shirtspace.color_options(html) == {"Black": "28348", "White": "28253"}      # Blended / Reptile near colours nahi


def test_never_uses_start_at_prices():
    html = read("shirtspace_lat6901_black_raw.html")
    got = {p for _, p, _ in shirtspace.size_prices(html)}
    assert not got & {"5.39", "7.25"}                                    # "whites start at $5.39" / "Retails for $7.25"
    no_price = html.replace(">$7.27<", "><")                             # 2XL ka price span khaali
    sizes = [s for s, _, _ in shirtspace.size_prices(no_price)]
    assert "2XL" not in sizes and sizes == ["XS", "S", "M", "L", "XL", "3XL", "4XL", "5XL", "6XL"]     # sirf wohi size skip
    assert shirtspace.size_prices("<html>no size boxes</html>") == []


def test_size_prices_markup_variations():
    """Parser attribute order / quotes / extra classes / newlines / nested tags / comments / &nbsp; se nahi tootta."""
    html = """
    <div class='q' data-testid='quantitySizeContainer'>
      <span class="size__price  big" data-x=1>
         $<!-- -->6.55&nbsp;
      </span>
      <span
         class="size__label" data-testid='quantitySizeLabel'><b>XL</b></span>
      <input id="x" class="size-field__input">
    </div>
    <div data-testid="quantitySizeContainer"><span data-testid="quantitySizeLabel">2XL</span><span class="size__price"></span></div>
    <div data-testid="quantitySizeContainer"><span data-testid="quantitySizeLabel">3XL</span><span class="x size__price y">Sold out</span></div>
    <div data-testid="quantitySizeContainer"><span data-testid="quantitySizeLabel">4XL</span><span class="size__price">$ 11.44</span></div>
    """
    assert shirtspace.size_prices(html) == [("XL", "6.55", []), ("4XL", "11.44", [])]       # khaali / "Sold out" size skip

# ---------- product end-to-end ----------
class FakeClient:
    """Black = default page (selected), White = ?variant_id=28253 (price $5.10, taaki colour alag dikhe)."""

    def __init__(self, html=None):
        self.html, self.calls = html or read("shirtspace_lat6901_black_raw.html"), []

    def get(self, url, **kw):
        self.calls.append(url)
        text = self.html.replace(">$5.40<", ">$5.10<") if "variant_id=28253" in url else self.html
        return SimpleNamespace(text=text, url=url)


@pytest.fixture()
def run(monkeypatch):
    def go(client):
        monkeypatch.setattr(shirtspace, "client_for", lambda cfg: client)
        base.reset_run("LAT")
        return list(shirtspace.discover_and_extract({"product_urls": [URL]}))
    return go


def test_product_saves_qty1_rows_only_and_counts_bulk_needs_cart(run):
    client = FakeClient()
    listings = run(client)
    assert client.calls == [URL, f"{URL}?variant_id=28253"]
    assert len(listings) == 1 and listings[0].style == "6901"
    assert all(not v.tiers for v in listings[0].variants)                # tier nahi
    rows, _ = pipeline.rows_for_listing({"id": "COMP003", "brand": "LAT"}, listings[0], datetime(2024, 1, 1))
    assert {r["quantity"] for r in rows} == {1} and len(rows) == 20       # 10 sizes x Black / White
    black = {r["size"]: str(r["price"]) for r in rows if r["color"] == "Black"}
    assert black == dict(PRICES)
    white = {r["size"]: str(r["price"]) for r in rows if r["color"] == "White"}
    assert white["XL"] == "5.10" and white["2XL"] == "7.27" and set(white) == set(black)
    assert base.RUN["bulk_needs_cart"] == 1                              # product ek (2 colours hone par bhi ek)
    assert base.RUN["issues"] == [f"{URL}: bulk tiers only after add-to-cart; saved qty-1 only"]
    assert "bulk_needs_cart=1" in pipeline.summary_lines(1, 20)[0]


def test_size_without_price_is_skipped_in_rows(run):
    listings = run(FakeClient(read("shirtspace_lat6901_black_raw.html").replace(">$7.27<", "><")))
    rows, _ = pipeline.rows_for_listing({"id": "COMP003", "brand": "LAT"}, listings[0], datetime(2024, 1, 1))
    assert "2XL" not in {r["size"] for r in rows} and {r["size"] for r in rows} >= {"XS", "XL", "3XL", "6XL"}


def test_no_size_prices_keeps_old_empty_table_issue(run):
    page = read("shirtspace_t202_white_empty.html")                      # khaali table, size boxes hi nahi
    listings = run(FakeClient(page))
    assert base.RUN["bulk_needs_cart"] == 0 and not listings[0].variants
    assert any("khaali hai" in i for i in base.RUN["issues"])


def test_filled_bulk_table_still_gives_tiers(monkeypatch):
    client = SimpleNamespace(get=lambda url, **kw: SimpleNamespace(text=read("shirtspace_t202_black.html"), url=url))
    monkeypatch.setattr(shirtspace, "client_for", lambda cfg: client)
    base.reset_run("Tultex")
    url = "https://www.shirtspace.com/tultex/t-shirts/18349-tultex-t202-unisex-fine-jersey-t-shirt"
    listing = list(shirtspace.discover_and_extract({"product_urls": [url]}))[0]
    assert any(v.tiers for v in listing.variants) and base.RUN["bulk_needs_cart"] == 0     # purana rasta waisa hi


# ---------- Playwright fallback band ----------
def test_playwright_fallback_is_off_but_code_remains():
    cfg = config.competitor("shirtspace")
    assert cfg["render_empty_tables"] is False
    assert shirtspace.make_renderer(SimpleNamespace(), cfg) is None
    assert shirtspace.make_renderer(SimpleNamespace(), {**cfg, "render_empty_tables": True}) is not None      # code maujood
