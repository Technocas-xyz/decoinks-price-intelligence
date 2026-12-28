"""Order page aur bulk (dashboard) page ke legend/footer notes: Ninja + Jiffy."""
import html
from pathlib import Path

STATIC = Path(__file__).parent.parent / "static"
NINJA = "Ninja: extra volume discount only on the base-price size, by that line's value (~1–4%); other sizes pay the size price."
JIFFY = ("Jiffy: cart-total % discount, capped per product (jiffy.com/shipping). ~ = estimated from the product's bulk table; "
         "exact only where the size price matches the table base.")


def test_ninja_and_jiffy_notes_on_order_and_bulk_pages():
    for name in ("order_compare.html", "index.html"):
        text = html.unescape((STATIC / name).read_text(encoding="utf-8-sig"))
        assert NINJA in text and JIFFY in text, name
        assert "Jiffy not included" not in text and "small whole-cart" not in text, name      # purane notes replace hue
