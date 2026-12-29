"""
Jiffy (custom site). Browser nahi, sirf httpx. /api kabhi call nahi hota (robots.txt disallow).
- Discovery: brand_url (/brands/gildan/all-products) ke listing pages (?page=N). Product list page ke JSON-LD
  mein hoti hai (@graph -> ListItem -> Product: name, sku, url).
- Color na ho to Jiffy ?ac=Black ko 301 se doosre color (Sage, White ...) pe bhej deta hai: final URL ka ac=
  check karte hain, mismatch ho to us color ke rows nahi banate ("Pitch Black" = Black, settings colors mein).
- Product page: <url>?ac=<Color> us color ka blank page deta hai (ac param robots mein disallow nahi; size=/colorGroup= wale
  filter params hum use nahi karte). Har size ke qty input mein data-color/size/amount/variant-id hota hai = 1 pc price.
  (/custom-printed-tshirts/... pages PRINTED product hain, unke prices blank nahi: use nahi karte.)
- Jiffy policy (jiffy.com/shipping): cart total pe % discount, har product ka apna cap. Product page ki "Cart above" table + savings
  box (column base) se qty-1 aur S-XL tiers nikalte hain; jo exact nahi wo estimate (is_estimate, UI "~"). Koi cart / login nahi.
"""
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import parse_qs, quote, urlparse

from app.config import SETTINGS
from app.normalize import match_color
from app.scrapers.base import (RUN, ScrapedListing, ScrapedVariant, cart_tiers, classify, client_for, crawl_brand_listing,
                               items_for, money_in, note_issue, style_from_url, text_of, try_get)

def _products(node):
    """JSON-LD tree mein har ListItem jiska item Product ho: (url, name, sku)."""
    if isinstance(node, list):
        for n in node:
            yield from _products(n)
    elif isinstance(node, dict):
        item = node.get("item")
        if node.get("@type") == "ListItem" and isinstance(item, dict) and item.get("@type") == "Product":
            yield item.get("url", ""), item.get("name", ""), item.get("sku", "")
        for v in node.values():
            yield from _products(v)


def listing_products(html):
    """Listing page HTML -> [(product_url, name, sku)] (JSON-LD se)."""
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            out += [p for p in _products(json.loads(block, strict=False)) if p[0]]
        except json.JSONDecodeError:
            continue
    return out


def parse_inputs(html):
    """Qty inputs -> [{color, size, amount, vid, pack, stock}] (har size ka 1 pc price)."""
    out = []
    for tag in re.findall(r"<input[^>]*data-catalog-number[^>]*>", html):
        def attr(name):
            m = re.search(rf'{name}="([^"]*)"', tag)
            return m.group(1) if m else ""
        out.append({"color": attr("data-color"), "size": attr("data-size"), "amount": attr("data-amount"),
                    "vid": attr("data-variant-id"), "pack": attr("data-pack-size") or "1",
                    "stock": attr("data-stock-state")})
    return out


def stock_flag(state):
    """data-stock-state -> True (in_stock) / False (out_of_stock, sold out, unavailable) / None (pata nahi, e.g. backorder)."""
    s = (state or "").lower()
    if s == "in_stock":
        return True
    return False if re.search(r"out|sold|unavailable", s) else None


def parse_bulk_table(html):
    """
    Bulk summary table -> (columns, tiers).
    columns = [set(variant_ids)] har color-group ke liye; tiers = [(cart_min, [price per column])].
    """
    t = re.search(r'<table class="product-details-bulk-discount__summary-table.*?</table>', html, re.S)
    if not t:
        return [], []
    columns = [set(ids.split(",")) for ids in re.findall(r'<th[^>]*data-credit-variant-ids="([^"]*)"', t.group(0))]
    tiers = []
    for row in re.findall(r"<tr>\s*<td>.*?</tr>", t.group(0), re.S):
        cart = money_in(text_of(re.search(r"<td>(.*?)</td>", row, re.S).group(1)))
        prices = re.findall(r'data-credit-column="\d+"[^>]*>\s*<span class="USD">\$([\d,.]+)</span>', row)
        if cart and len(prices) == len(columns):
            tiers.append((cart, [p.replace(",", "") for p in prices]))
    return columns, tiers


def has_cart_discount_table(html):
    """Page pe "Bulk Buyers" (Cart above $99 ...) table hai? Sirf info: run summary mein jiffy_cart_discount_table=1."""
    columns, tiers = parse_bulk_table(html)
    return bool(columns and tiers)


TIER_SIZES = {"S", "M", "L", "XL"}                     # bulk table sirf "For sizes S - XL" pe
CENT = Decimal("0.01")


def d2(x):
    return Decimal(str(x)).quantize(CENT, ROUND_HALF_UP)


def parse_column_bases(html):
    """Savings box ("MSRP" row): har column (White / Gray / Colors from) ka base = original-amount -> [Decimal] (table order)."""
    def cls(name):                                     # class attribute mein kahin bhi (order / extra classes / newline chalte hain)
        return rf'<div[^>]*class="[^"]*{name}(?![\w-])[^"]*"[^>]*>'
    rx = (cls("product-details-savings__color") + r'\s*[^<]*?\s*</div>\s*' + cls("product-details-savings__msrp_value")
          + r'.*?</div>\s*' + cls("product-details-savings__original-amount") + r'\s*\$([\d,.]+)')
    return [Decimal(m.replace(",", "")) for m in re.findall(rx, html, re.S | re.I)]

def column_base(columns, bases, vid):
    """Variant id kis table column mein hai -> (column index, us column ka base); nahi to (None, None)."""
    col = next((n for n, ids in enumerate(columns) if vid in ids), None)
    ok = col is not None and len(bases) == len(columns)
    return (col, bases[col]) if ok else (None, None)


def page_s_and_base(html, color):
    """Is color ka S size page price aur uske table column ka base: (page_S, base) (jo na mile None)."""
    columns, _ = parse_bulk_table(html)
    bases = parse_column_bases(html)
    for i in parse_inputs(html):
        if match_color(i["color"]) == color and i["size"].upper() == "S" and i["pack"] == "1" and i["amount"]:
            return Decimal(i["amount"]), column_base(columns, bases, i["vid"])[1]
    return None, None


def build_variants(html, color, white_html=None):
    """
    Ek color page -> ScrapedVariants: qty-1 price + (S-XL ke) bulk tiers. Jiffy cart-total pe % discount deta hai (product ka apna cap,
    jiffy.com/shipping); product page ki "Cart above" table usi product ke tiers dikhati hai (column base ke liye). Sirf is page ka HTML.
    1. base = column ka base (savings box), page_S = us color ka S price. Page discounted (page_S < base - 0.01) ho to
       factor = base_white / page_S_white (White page ho to), warna base / page_S. Warna page seedha qty-1 (EXACT).
       White S-XL jinka page == page_S: qty-1 = base (EXACT). Baaki sab = round(page * factor, 2) (ESTIMATE).
    2. Tiers (sirf S-XL): min_qty = ceil(cart_min / qty1). qty1 == base (+-0.01): table price seedha (EXACT),
       warna round(qty1 * tier / base, 2) (ESTIMATE). Tier price qty1 se kam na ho to skip.
    """
    columns, tiers = parse_bulk_table(html)
    bases = parse_column_bases(html)
    if columns and tiers:
        RUN["jiffy_cart_discount_table"] = 1
    page_s, base_c = page_s_and_base(html, color)
    discounted = base_c is not None and page_s is not None and page_s < base_c - CENT
    factor = base_c / page_s if discounted else None
    if discounted and color != "White" and white_html:       # White page ho to uska factor (cart evidence se match)
        w_s, w_base = page_s_and_base(white_html, "White")
        if w_s and w_base and w_s < w_base - CENT:
            factor = w_base / w_s
    out = []
    for i in parse_inputs(html):
        if match_color(i["color"]) != color:
            continue                                   # page fallback color (jaise Red) ya doosra color
        amount = i["amount"] if i["pack"] == "1" else ""
        qty1, est, vtiers = amount or None, False, []
        if amount:
            page = Decimal(amount)
            if discounted:
                if color == "White" and i["size"].upper() in TIER_SIZES and page == page_s:
                    qty1 = base_c                      # EXACT
                else:
                    qty1, est = d2(page * factor), True
            else:
                qty1 = page                            # normal page: EXACT
            col, base = column_base(columns, bases, i["vid"])
            if tiers and base and i["size"].upper() in TIER_SIZES:
                vtiers = size_tiers(qty1, base, est, col, tiers)
        out.append(ScrapedVariant(source_variant_id=i["vid"], color_raw=i["color"], size_raw=i["size"],
                                  regular_price=str(qty1) if qty1 is not None else None, in_stock=stock_flag(i["stock"]),
                                  null_reason=None if amount else "variant price page pe nahi (ya pack price)",
                                  tiers=vtiers, estimate=est))
    return out


def size_tiers(qty1, base, est, col, tiers):
    """Ek size ke Jiffy tiers: shared base.cart_tiers (column col ke prices); monotonic guard nahi (Jiffy ki table decreasing hai)."""
    return cart_tiers(qty1, base, est, [(cart, prices[col]) for cart, prices in tiers])[0]


def page_color_names(html):
    """Product page ke swatches ke asli colour naam (data-color-name): ['Solid White Blend', 'Heather Black', ...]."""
    return list(dict.fromkeys(re.findall(r'data-color-name="([^"]+)"', html)))


def fetch_color(client, url, name):
    """<url>?ac=<name> lo -> (response ya None, redirect ke baad final URL ka ac= naam)."""
    r = try_get(client, f"{url}?ac={quote(name)}")
    return r, (final_color(str(r.url)) if r is not None else "")


def color_page(client, url, color):
    """
    Ek canonical colour (White/Black) ka page HTML, ya None.
    1) ?ac=<White> try. 2) Redirect ho (3001CVC pe 'White' nahi, 'Solid White Blend' hai) to redirect wale page ki
       colour list (har page pe poori list hoti hai) se target.colors ke kisi alias wala asli naam lo, ?ac=<naam> se dobara.
    Dono baar final URL ka ac= check; mismatch -> us colour ke rows nahi + issue log.
    """
    r, got = fetch_color(client, url, color)
    if r is None:
        return None                                   # page hi nahi mila (issue note ho gaya)
    if match_color(got) == color:
        return r.text
    alias = next((n for n in page_color_names(r.text)
                  if match_color(n) == color and n.lower() != color.lower()), None)
    if alias:
        r2, got2 = fetch_color(client, url, alias)
        if r2 is not None and match_color(got2) == color:
            return r2.text
        got = got2 or got
    note_issue(f"{url}: {color} not available, redirected to {got or 'default page'}")
    return None


def final_color(final_url):
    """Redirect ke baad final URL ka ac= value ('...?ac=Pitch%20Black' -> 'Pitch Black'); na ho to ''."""
    return parse_qs(urlparse(final_url).query).get("ac", [""])[0]


def build_listing(url, pages, style=None, title=""):
    """pages = {'White': html, 'Black': html} -> ScrapedListing."""
    listing = ScrapedListing(source_product_id=url.rsplit("/", 1)[-1], url=url,
                             title=title or url.rsplit("/", 1)[-1], method="jiffy_html")
    listing.style = style or style_from_url(url)
    for color, html in pages.items():
        listing.variants += build_variants(html, color, pages.get("White") if color != "White" else None)
    return listing


def discover_gildan(cfg, client=None):
    """brand_url ke saare listing pages follow karke (url, 'name sku', category) yield karo."""
    client = client or client_for(cfg)
    seen = set()
    for _, html in crawl_brand_listing(client, cfg, lambda h: len(listing_products(h))):
        for url, name, sku in listing_products(html):
            if url not in seen:
                seen.add(url)
                yield url, f"{name} {sku}", ""


def discover_and_extract(cfg):
    """Har Gildan t-shirt: White aur Black ke liye <url>?ac=<Color> page lo aur parse karo."""
    client = client_for(cfg)
    for url, title, category in items_for(cfg, discover_gildan, client):
        style = classify(title, url, category)
        if not style:
            continue
        pages = {}
        for color in SETTINGS["target"]["colors"]:
            html = color_page(client, url, color)
            if html is not None:
                pages[color] = html
        listing = build_listing(url, pages, style, title)
        if not listing.variants:
            note_issue(f"{url}: not available in White/Black")
        yield listing
