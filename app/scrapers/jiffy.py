"""
Jiffy (custom site). Browser nahi, sirf httpx. /api kabhi call nahi hota (robots.txt disallow).
- Discovery: brand_url (/brands/gildan/all-products) ke listing pages (?page=N). Product list page ke JSON-LD
  mein hoti hai (@graph -> ListItem -> Product: name, sku, url).
- Color na ho to Jiffy ?ac=Black ko 301 se doosre color (Sage, White ...) pe bhej deta hai: final URL ka ac=
  check karte hain, mismatch ho to us color ke rows nahi banate ("Pitch Black" = Black, settings colors mein).
- Product page: <url>?ac=<Color> us color ka blank page deta hai (ac param robots mein disallow nahi; size=/colorGroup= wale
  filter params hum use nahi karte). Har size ke qty input mein data-color/size/amount/variant-id hota hai = 1 pc price.
  (/custom-printed-tshirts/... pages PRINTED product hain, unke prices blank nahi: use nahi karte.)
- Bulk Buyers ("Cart above $99 / $150 ... $3,800" table): tiers SAVE NAHI hote, sirf qty-1 price. Jiffy ka bulk discount poore cart
  value pe lagta hai (checkout pe ~1-2%) aur per-item price table se nahi nikalta (cart test: $2,312 cart -> White XL 2.79 -> 2.75,
  Black XL 2.99 -> 2.93). Table sirf info ke liye parse hoti hai: RUN["jiffy_cart_discount_table"] = 1 (summary).
"""
import json
import re
from urllib.parse import parse_qs, quote, urlparse

from app.config import SETTINGS
from app.normalize import match_color
from app.scrapers.base import (RUN, ScrapedListing, ScrapedVariant, classify, client_for, crawl_listing,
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


def build_variants(html, color):
    """
    Ek color page -> ScrapedVariants: SIRF 1 pc price (qty 1). Bulk Buyers table ke tiers SAVE NAHI hote: Jiffy ka bulk discount poore
    cart value pe lagta hai (checkout pe chhota ~1-2%) aur per-item price table se nahi nikalta (cart test: $2,312 cart -> White XL
    2.79 -> 2.75, Black XL 2.99 -> 2.93; table ke "from" price / $ discount se ye match nahi hota).
    """
    if has_cart_discount_table(html):
        RUN["jiffy_cart_discount_table"] = 1
    out = []
    for i in parse_inputs(html):
        if match_color(i["color"]) != color:
            continue                                   # page fallback color (jaise Red) ya doosra color
        amount = i["amount"] if i["pack"] == "1" else ""
        out.append(ScrapedVariant(source_variant_id=i["vid"], color_raw=i["color"], size_raw=i["size"],
                                  regular_price=amount or None, in_stock=stock_flag(i["stock"]),
                                  null_reason=None if amount else "variant price page pe nahi (ya pack price)"))
    return out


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
        listing.variants += build_variants(html, color)
    return listing


def discover_gildan(cfg, client=None):
    """brand_url ke saare listing pages follow karke (url, 'name sku', category) yield karo."""
    client = client or client_for(cfg)
    seen = set()
    for _, html in crawl_listing(client, cfg["brand_url"]):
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
