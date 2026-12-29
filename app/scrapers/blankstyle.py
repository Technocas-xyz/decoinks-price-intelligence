"""
Blankstyle (Drupal/Ubercart).
Discovery: brand_url (/gildan-t-shirts) ke listing pages (product boxes, <link rel=next> ?page=N).
Product page ki "bulk-info-table" (Blank Bulk Savings): Size | Sample | Base (tag icon, "Starting sale price") |
$100+ | $250+ ... (cart total).
- Price COLOR PE DEPEND KARTA HAI (29LS: White S-XL $9.37, Black $11.68). Table sirf page ke selected colour ki
  hoti hai, isliye har target colour ka page alag: <url>?color=<slug> (robots mein ?color= disallowed nahi).
  Slug = dropdown ka naam lowercase + '-' ('Solid Black Blend' -> solid-black-blend). Page ka selected option
  verify hota hai (Jiffy redirect check jaisa); mismatch -> us colour ke rows nahi.
- 1 pc price = Base column; sale ho (struck price + current) to min(regular, sale), tiers min(tier, sale). Sample (shirt icon) price IGNORE: wo tabhi lagta hai jab cart mein sirf yehi item ho.
- Cart-value columns cart_value tiers hain. 2XL+ rows ("[+] Toggle Sizes") HTML mein hi hote hain.
"""
import re
from decimal import Decimal
from html import unescape
from urllib.parse import urljoin

from app.config import SETTINGS
from app.normalize import match_color
from app.scrapers.base import (RUN, ScrapedListing, classify, client_for, crawl_brand_listing, items_for,
                               money_in, note_issue, note_login_required, note_login_tiers, style_from_url,
                               text_of, try_get,
                               variants_from_rows)


PRICE_LABEL = re.compile(r"\s*(?:As low as\b.*|Login for Pricing\b.*)$", re.I)
LOGIN_TEXT = re.compile(r"Login for Pricing|log in or add this product to your cart to view pricing", re.I)


def _option_name(content):
    """Option ka data-content -> colour naam ('White As low as $7.87' / 'WHITE Login for Pricing' -> 'White' / 'WHITE')."""
    return PRICE_LABEL.sub("", text_of(unescape(content))).strip()


def login_required(html):
    """
    Tag (1 pc) price bhi login ke peeche: login text hai aur table mein ek bhi size ka tag price nahi.
    PC54Y jaise pages (tag $4.05 dikhta hai, sirf bulk cells 'Low Price') login_required NAHI hain.
    Hum login / cart kabhi try nahi karte: aisa product skip.
    """
    return bool(LOGIN_TEXT.search(html)) and not parse_bulk_table(html)


def _login_cell(cell):
    """Cell (raw html) login ke peeche hai? Koi number nahi aur 'Low Price' / login tooltip."""
    return not money_in(text_of(cell)) and bool("Low Price" in text_of(cell) or LOGIN_TEXT.search(cell))


def hidden_tiers(html):
    """Bulk tier cells jo login ke peeche hain ki ginti (summary: login_tiers_hidden)."""
    _, cart_cols, rows = _table(html)
    return sum(1 for cells in rows for i, _ in cart_cols if _login_cell(cells[i]))


def color_options(html):
    """Colour dropdown ke saare naam (page order): ['White', 'Black', 'Azalea', ...]."""
    names = re.findall(r'<option value="\d+"(?: selected="selected")? data-content="(.*?)"', html, re.S)
    return list(dict.fromkeys(_option_name(c) for c in names))


def selected_color(html):
    """Page pe abhi selected colour ka naam, warna ''."""
    m = re.search(r'<option value="\d+" selected="selected" data-content="(.*?)"', html, re.S)
    return _option_name(m.group(1)) if m else ""


def page_colors(html):
    """Dropdown mein kaunse target colours hain (canonical): ['White', 'Black']."""
    return list(dict.fromkeys(c for c in map(match_color, color_options(html)) if c))


def color_slug(name):
    """'Solid Black Blend' -> 'solid-black-blend' (?color= param)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def pick_name(html, color):
    """Dropdown mein is canonical colour ka naam: exact ('White') pehle, warna alias ('Solid White Blend', 'Pitch Black')."""
    names = [n for n in color_options(html) if match_color(n) == color]
    return next((n for n in names if n.lower() == color.lower()), names[0] if names else None)


def _table(html):
    """bulk-info-table -> (base_col, [(col, cart_min), ...], [row ke raw td cells, ...]); table na ho to (None, [], [])."""
    t = re.search(r'<table class="table bulk-info-table">(.*?)</table>', html, re.S)
    if not t:
        return None, [], []
    heads = re.findall(r"<th[^>]*>(.*?)</th>", t.group(1), re.S)
    base_col = next((i for i, h in enumerate(heads) if "Starting sale price" in h), None)
    cart_cols = [(i, money_in(text_of(h))) for i, h in enumerate(heads) if "$" in text_of(h)]
    rows = [re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)
            for r in re.findall(r"<tr data-oid.*?</tr>", t.group(1), re.S)]
    rows = [c for c in rows if len(c) >= len(heads)]
    return base_col, cart_cols, rows


STRUCK = re.compile(r"<(s|del|strike)\b[^>]*>(.*?)</\1>"
                    r"|<[^>]*class=\"[^\"]*(?:line-through|strike|list-price|old-price)[^\"]*\"[^>]*>(.*?)</", re.I | re.S)


def cell_prices(cell):
    """
    Price cell (raw html) -> (regular, sale). Sale hone par cell mein struck (cut) price + current price hota hai
    (<s>$3.16</s> $1.90): regular = struck, sale = current. Struck na ho to (price, None).
    """
    m = STRUCK.search(cell)
    if not m:
        return money_in(text_of(cell)), None
    struck = money_in(text_of(m.group(2) or m.group(3) or ""))
    current = money_in(text_of(cell[:m.start()] + cell[m.end():]))
    return (struck, current) if struck and current else (current or struck, None)


def _rows(html):
    """
    bulk-info-table -> [(size_label, regular, sale | None, [(cart_min, price), ...]), ...] (strings). Sample column skip.
    Tier cell mein number nahi ('Low Price' = login ke peeche) -> wo tier skip, koi fake number nahi.
    Tag (1 pc) price hi na ho -> wo size row nahi. Tier price = min(tier, sale): sale tier se sasta ho to sale hi.
    """
    base_col, cart_cols, rows = _table(html)
    if base_col is None:
        return []
    out = []
    for raw in rows:
        regular, sale = cell_prices(raw[base_col])
        if not regular:
            continue
        cap = Decimal(sale) if sale else None
        carts = []
        for i, m in cart_cols:
            reg, cur = cell_prices(raw[i])
            price = cur or reg
            if price:
                carts.append((m, str(min(Decimal(price), cap)) if cap is not None else price))
        out.append((text_of(raw[0]), regular, sale, carts))
    return out


def parse_bulk_table(html):
    """
    bulk-info-table -> [(size_label, qty1, [(cart_min, price), ...]), ...]. qty1 = min(regular, sale) (sale = struck price ke saath
    current price, jaise 1.90); tiers min(tier, sale). Sample column skip. Login ke peeche ('Low Price') tier skip.
    """
    return [(label, str(min(Decimal(regular), Decimal(sale))) if sale else regular, carts)
            for label, regular, sale, carts in _rows(html)]


def build_listing(url, pages, style=None):
    """
    pages = {'White': (naam, html), 'Black': (naam, html)}: har colour ka APNA page.
    Har colour ke variants usi page ki table se (1 pc base + cart tiers).
    """
    listing = ScrapedListing(source_product_id=url.rsplit("/", 1)[-1], url=url,
                             title=url.rsplit("/", 1)[-1], method="blankstyle_html")
    listing.style = style or style_from_url(url)
    for _, (name, html) in pages.items():
        RUN["blankstyle_sale_prices"] += sum(1 for _, _, sale, _ in _rows(html) if sale)      # summary: sale price wali size rows
        listing.variants += variants_from_rows(name, parse_bulk_table(html))
    return listing


def color_pages(client, url, html):
    """
    Har target colour ka (naam, page html). Default page ka selected colour wahi ho to dobara fetch nahi.
    Warna <url>?color=<slug> lo aur selected option verify karo; mismatch -> issue + skip.
    """
    pages = {}
    for color in SETTINGS["target"]["colors"]:
        name = pick_name(html, color)
        if not name:
            continue                                         # product is colour mein hai hi nahi
        if selected_color(html) == name:
            pages[color] = (name, html)
            continue
        r = try_get(client, f"{url}?color={color_slug(name)}")
        if r is None:
            continue
        got = selected_color(r.text)
        if got != name:
            note_issue(f"{url}: {color} ({name}) page nahi khula, selected = {got or 'kuch nahi'}")
            continue
        pages[color] = (name, r.text)
    return pages


def listing_products(html, base_url):
    """Listing page ke product boxes -> [(url, 'title sku')]."""
    out = []
    for box in re.split(r'(?=<div id="node-\d+-\d+" class="catalog-product-box)', html)[1:]:
        href = re.search(r'product-box-lower-link"\s+href="([^"]+)"', box)
        title = re.search(r'class="product_listing_title">(.*?)<span class="product-box-sku">(.*?)</span>', box, re.S)
        if href:
            name = f"{text_of(title.group(1))} {text_of(title.group(2))}" if title else ""
            out.append((urljoin(base_url, href.group(1)), name))
    return out


def discover_gildan(cfg, client=None):
    """brand_url ke saare listing pages follow karke (url, title, category) yield karo."""
    client = client or client_for(cfg)
    seen = set()
    for _, html in crawl_brand_listing(client, cfg, lambda h: len(listing_products(h, cfg["base_url"]))):
        for url, name in listing_products(html, cfg["base_url"]):
            if url not in seen:
                seen.add(url)
                yield url, name, ""


def discover_and_extract(cfg):
    """Har t-shirt: default page -> White/Black ke apne pages -> har colour ki apni table."""
    client = client_for(cfg)
    for url, title, category in items_for(cfg, discover_gildan, client):
        style = classify(title, url, category)
        if not style:
            continue
        r = try_get(client, url)
        if r is None:
            continue                        # page nahi mila: issue note ho gaya, agla product
        if page_colors(r.text) and login_required(r.text):
            note_login_required(url)        # tag price bhi login ke peeche: skip, colour pages bhi nahi
            continue
        pages = color_pages(client, url, r.text)
        note_login_tiers(sum(hidden_tiers(html) for _, html in pages.values()))   # 'Low Price' tiers: rows nahi
        listing = build_listing(url, pages, style)
        if not listing.variants and any(login_required(html) for _, html in pages.values()):
            note_login_required(url)        # colour page pe tag price login ke peeche
            continue
        if not listing.variants:
            note_issue(f"{url}: {missing_reason(r.text)}")
        yield listing


def missing_reason(html):
    """Rows kyun nahi bane: product White/Black mein hai hi nahi, ya table ke sizes scope se bahar (2T-6T)."""
    if not page_colors(html):
        return "not available in White/Black"
    return "White/Black hai par price table ke sizes scope mein nahi (e.g. toddler 2T-6T)"
