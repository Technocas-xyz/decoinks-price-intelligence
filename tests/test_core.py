from decimal import Decimal

from app.normalize import match_color, match_style, norm_size
from app.pricing import discount_percent, price_for_qty, target_price
from app.scrapers.sitemap import parse_page


def test_spec_math():
    assert target_price("2.00", 25) == Decimal("2.67")
    assert discount_percent("3.20", "2.75") == Decimal("14.06")


def test_style_match_basic():
    assert match_style("Gildan G500 Heavy Cotton T-Shirt") == "5000"
    assert match_style("gildan-5000-heavy-cotton-t-shirt") == "5000"
    assert match_style("Bella Canvas 3001", "Gildan") is None  # Gildan run mein Bella product nahi
    assert match_style("Acme Z999 Tee", "Gildan") is None      # style Gildan ki table mein nahi
    assert match_style("Champion T425 Tee") == "T425"          # Champion ab config brand hai (S&S Excel import)


def test_color_and_size():
    assert match_color("Jet Black") == "Black"
    assert match_color("WHITE") == "White"
    assert match_color("Sport Grey") is None
    assert norm_size("XXL") == "2XL"
    assert norm_size("YM") == "YM"                             # youth size ab supported
    assert norm_size("2T") is None                             # toddler: unknown -> skip


def test_quantity_tier_boundary():
    tiers = [{"tier_type": "quantity", "min_value": 12, "max_value": 71, "unit_price": "2.99"}]
    assert price_for_qty("3.19", 11, tiers)[0] == Decimal("3.19")
    assert price_for_qty("3.19", 12, tiers)[0] == Decimal("2.99")
    assert price_for_qty("3.19", 72, tiers)[0] == Decimal("3.19")


def test_cart_tier_needs_cart_total():
    tiers = [{"tier_type": "cart_value", "min_value": 250, "discount_pct": "10"}]
    unit, used, note = price_for_qty("3.00", 24, tiers)
    assert unit == Decimal("3.00") and used is None and note
    assert price_for_qty("3.00", 24, tiers, cart_subtotal=300)[0] == Decimal("2.70")


def test_never_copy_starting_at_price():
    html = ('<script type="application/ld+json">{"@type":"Product","name":"Gildan 5000",'
            '"offers":{"@type":"AggregateOffer","lowPrice":"2.50"}}</script>')
    v = parse_page("https://x/p", html).variants[0]
    assert v.regular_price is None and v.null_reason
