"""
ShirtSpace: product page HTML mein "Bulk Pricing Guide" table (Size | Guest Pricing | Cart Total $250+ ...).
Discovery: brand_url (/gildan/t-shirts) ke listing pages (JSON-LD ItemList, ?page=N).
Table abhi selected color ki hoti hai; dusre color ke liye ?variant_id=<id> (robots.txt mein allowed).
Guest Pricing = 1 pc price. Cart Total columns cart_value tiers hain.
"""
import re

from app.normalize import match_color
from app.scrapers.base import (ScrapedListing, classify, client_for, crawl_listing, items_for,
                               itemlist_items, money_in, note_issue, style_from_url, text_of,
                               try_get, variants_from_rows)


def color_options(html):
    """Variant dropdown se target colors ki ids: {'White': '57524', 'Black': '57637'}."""
    out = {}
    for vid, name in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', html):
        color = match_color(name)
        if color:
            out[color] = vid
    return out


def selected_color(html):
    """Page pe abhi kaunsa color selected hai (canonical), warna None."""
    m = re.search(r'<option value="\d+" selected="">([^<]+)</option>', html)
    return match_color(m.group(1)) if m else None


def _guest_table(html):
    """Bulk Pricing Guide ki table (jisme 'Guest' Pricing column ho), warna ''."""
    return next((t for t in re.findall(r"<table.*?</table>", html, re.S) if "Guest</span>" in t), "")


def empty_price_table(html):
    """
    Table ka header hai par size rows nahi? (Tultex T202 White ?variant_id=648109: server sirf header bhejta hai,
    prices browser JS se aate hain.) True ho to us colour ke rows nahi bante: issue log hota hai, chupke se nahi.
    """
    return bool(_guest_table(html)) and not parse_price_table(html)


def parse_price_table(html):
    """Bulk Pricing Guide table -> [(size_label, base_1pc, [(cart_min, price), ...]), ...]."""
    table = _guest_table(html)
    rows = re.findall(r"<tr.*?</tr>", table, re.S)
    if not rows:
        return []
    head = [text_of(c) for c in re.findall(r"<th.*?</th>", rows[0], re.S)]
    out = []
    for r in rows[1:]:
        cells = [text_of(c) for c in re.findall(r"<td.*?</td>", r, re.S)]
        if len(cells) != len(head):
            continue
        carts = [(money_in(h), money_in(c)) for h, c in zip(head[2:], cells[2:]) if money_in(h) and money_in(c)]
        out.append((cells[0], money_in(cells[1]), carts))
    return out


def strip_product_id(url):
    """
    ShirtSpace slug ke shuru ka product id hatao: '/1998-bella-canvas-3001c-jersey-tee' -> '/bella-canvas-3001c-...'.
    Taaki id (1998, 8496 ...) galti se style number na ban jaye (Bella ke styles bhi 4-digit hain).
    """
    return re.sub(r"/\d+-(?=[a-z])", "/", url)


def build_listing(url, pages, style=None):
    """pages = {'White': html, 'Black': html} -> ScrapedListing."""
    listing = ScrapedListing(source_product_id=url.rsplit("/", 1)[-1], url=url,
                             title=url.rsplit("/", 1)[-1], method="shirtspace_html")
    listing.style = style or style_from_url(url)
    for color, html in pages.items():
        listing.variants += variants_from_rows(color, parse_price_table(html))
    return listing


def discover_gildan(cfg, client=None):
    """brand_url ke saare listing pages follow karke (url, name, category) yield karo."""
    client = client or client_for(cfg)
    seen = set()
    for _, html in crawl_listing(client, cfg["brand_url"]):
        for url, name in itemlist_items(html, cfg["base_url"]):
            if url not in seen:
                seen.add(url)
                yield url, name, ""


def discover_and_extract(cfg):
    """Har Gildan t-shirt: selected color ka page + baaki target colors ke ?variant_id pages."""
    client = client_for(cfg)
    for url, title, category in items_for(cfg, discover_gildan, client):
        style = classify(title, strip_product_id(url), category)
        if not style:
            continue
        r = try_get(client, url)
        if r is None:
            continue                        # product page nahi mila: issue note ho gaya, agla product
        html = r.text
        selected = selected_color(html)
        pages = {}
        for color, vid in color_options(html).items():
            if color == selected:
                pages[color] = html
                continue
            v = try_get(client, f"{url}?variant_id={vid}")
            if v is not None:               # ek color ka page fail = sirf us color ke rows nahi
                pages[color] = v.text
        for color, page in pages.items():
            if empty_price_table(page):     # page mila par us colour ki table khaali: report, chupke se drop nahi
                note_issue(f"{url}: {color} ka price table page HTML mein khaali hai "
                           f"(ShirtSpace prices browser JS se bharta hai), {color} rows nahi bane")
        listing = build_listing(url, pages, style)
        if not listing.variants and not any(empty_price_table(p) for p in pages.values()):
            reason = "not available in White/Black" if not pages else "White/Black hai par price table nahi mili"
            note_issue(f"{url}: {reason}")
        yield listing
