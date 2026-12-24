"""Order page aur bulk (dashboard) page ke legend mein Ninja & Jiffy whole-cart discount note."""
import html
from pathlib import Path

STATIC = Path(__file__).parent.parent / "static"
NOTE = ("Ninja & Jiffy: whole-cart bulk discount (~1–4%) applied at checkout; "
        "Ninja includes it only for exact-match sizes, Jiffy not included.")


def test_cart_discount_note_on_order_and_bulk_pages():
    for name in ("order_compare.html", "index.html"):
        text = html.unescape((STATIC / name).read_text(encoding="utf-8-sig"))
        assert NOTE in text, name
        assert "small whole-cart bulk discount" not in text, name          # purana Jiffy note replace hua
