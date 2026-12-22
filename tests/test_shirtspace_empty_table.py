"""
ShirtSpace Tultex T202 (asli pages ka chhota hissa):
- shirtspace_t202_black.html: default page, Black selected, Bulk Pricing table mein 3 size rows.
- shirtspace_t202_white_empty.html: ?variant_id=648109 (White selected), table ka sirf header: server rows nahi bhejta
  (browser JS se aate hain). White rows nahi ban sakte, par ye issue mein dikhna chahiye, chupke se drop nahi.
"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from app import pipeline
from app.scrapers import base, shirtspace

FX = Path(__file__).parent / "fixtures"
URL = "https://www.shirtspace.com/tultex/t-shirts/18349-tultex-t202-unisex-fine-jersey-t-shirt"


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def test_t202_white_variant_maps_to_white():
    black, white = read("shirtspace_t202_black.html"), read("shirtspace_t202_white_empty.html")
    assert shirtspace.color_options(black) == {"Black": "648155", "White": "648109"}   # Vintage White nahi
    assert shirtspace.selected_color(black) == "Black" and shirtspace.selected_color(white) == "White"


def test_empty_price_table_detected():
    assert shirtspace.parse_price_table(read("shirtspace_t202_white_empty.html")) == []
    assert shirtspace.empty_price_table(read("shirtspace_t202_white_empty.html"))
    assert not shirtspace.empty_price_table(read("shirtspace_t202_black.html"))
    assert shirtspace.parse_price_table(read("shirtspace_t202_black.html"))[0] == (
        "XS-XL", "3.66", [("250", "3.66"), ("1000", "3.66"), ("2500", "3.56"), ("5000", "3.23")])
    assert not shirtspace.empty_price_table(read("shirtspace_white.html"))          # Gildan White page: rows hain
    assert not shirtspace.empty_price_table("<html>no table</html>")                 # table hi nahi != khaali table


def test_t202_black_saved_white_reported(monkeypatch):
    calls = []

    class FakeClient:
        def get(self, url, **kw):
            calls.append(url)
            name = "shirtspace_t202_white_empty.html" if "variant_id=648109" in url else "shirtspace_t202_black.html"
            return SimpleNamespace(text=read(name), url=url)

    monkeypatch.setattr(shirtspace, "client_for", lambda cfg: FakeClient())
    base.reset_run("Tultex")
    listings = list(shirtspace.discover_and_extract({"product_urls": [URL]}))
    assert calls == [URL, f"{URL}?variant_id=648109"]
    assert len(listings) == 1 and listings[0].style == "202"
    assert {v.color_raw for v in listings[0].variants} == {"Black"}
    assert base.RUN["issues"] == [f"{URL}: White ka price table page HTML mein khaali hai "
                                  "(ShirtSpace prices browser JS se bharta hai), White rows nahi bane"]
    rows, _ = pipeline.rows_for_listing({"id": "COMP003", "brand": "Tultex"}, listings[0], datetime(2024, 1, 1))
    one = {r["size"]: str(r["price"]) for r in rows if r["quantity"] == 1 and r["color"] == "Black"}
    assert one == {"XS": "3.66", "S": "3.66", "M": "3.66", "L": "3.66", "XL": "3.66", "2XL": "7.18", "3XL": "9.61"}
