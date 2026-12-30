"""
Shopify stores (Ninja): public /products.json feed.
Har variant (color x size) ka apna 1-pc price hota hai.
Ninja ke product page pe "Buy More Save More" cart-value table bhi hoti hai:
usse S-XL variants pe cart_value tiers lagte hain (pipeline unhe quantity mein badalti hai).
Yahan sirf Gildan 5000 dhoondte hain; color filter pipeline karti hai.
"""
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urljoin, urlparse

from app.normalize import expand_sizes, match_color, norm_size
import httpx

from app.scrapers.base import (RUN, ScrapedListing, ScrapedVariant, cart_tiers, classify, client_for,
                               note_category_url_missing, note_issue, try_get)


def _option(product, variant, names):
    """Shopify options mein 'Color' / 'Size' kis number pe hai, wo value do."""
    for i, opt in enumerate(product.get("options", []), start=1):
        if opt.get("name", "").strip().lower() in names:
            return variant.get(f"option{i}") or ""
    return ""


def listing_from_product(cfg, p, style):
    """
    Shopify product JSON -> ScrapedListing (har variant ka 1-pc price).
    Price = variant 'price' (current selling). compare_at_price (strikethrough / MSRP) sirf raw_label mein, price kabhi nahi.
    in_stock = collection feed ka 'available' (False = OUT, pipeline row nahi banati; <handle>.json mein ye field nahi -> None).
    """
    listing = ScrapedListing(source_product_id=str(p["id"]),
                             url=f"{cfg['base_url']}/products/{p['handle']}",
                             title=p["title"], method="shopify_json")
    listing.style = style
    for v in p["variants"]:
        compare = v.get("compare_at_price")
        on_sale = bool(compare) and float(compare) > float(v["price"])
        listing.variants.append(ScrapedVariant(
            source_variant_id=str(v["id"]),
            color_raw=_option(p, v, {"color", "colour"}),
            size_raw=_option(p, v, {"size"}),
            regular_price=v["price"],
            sale_price=v["price"] if on_sale else None,
            in_stock=v.get("available"),
            raw_label=f"price={v['price']} compare_at={compare}"))
    return listing


def parse_cart_tiers(html):
    """
    'Buy More Save More' table padho.
    Returns ({'white': [(99, '2.58'), ...], 'colors': [...]}, ['S','M','L','XL']).
    Sizes note ("Prices are for sizes S - XL") se aate hain; note na mile to sizes = [] (tier nahi lagega).
    """
    t = re.search(r'<table class="tierPricingBulkGridTable">(.*?)</table>', html, re.S)
    if not t:
        return {}, []
    head = re.search(r"<thead>(.*?)</thead>", t.group(1), re.S).group(1)
    names = [" ".join(re.sub(r"<[^>]+>", " ", c).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", head, re.S)]
    cols = {n.lower(): [] for n in names[1:]}
    for row in re.findall(r'<tr class="tierRow[^>]*>(.*?)</tr>', t.group(1), re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        cart = re.search(r"\$([\d,]+)\+", cells[0])
        for name, cell in zip(names[1:], cells[1:]):
            price = re.search(r'class="?money"?>\s*\$([\d,.]+)', cell)
            if cart and price:
                cols[name.lower()].append((int(cart.group(1).replace(",", "")), price.group(1).replace(",", "")))
    note = re.search(r"sizes\s+(\w+)\s*-\s*(\w+)", html, re.I)
    return cols, (expand_sizes(f"{note.group(1)}-{note.group(2)}") if note else [])


def price_of(v):
    """Variant ka 1 pc price (sale ho to sale) Decimal mein; na ho / ajeeb ho to None."""
    try:
        return Decimal(str(v.sale_price or v.regular_price))
    except (InvalidOperation, TypeError, ValueError):
        return None


def column_of(v, cols):
    """Variant kis table column ka: 'white' (agar table mein White column hai aur color White ho), warna 'colors'."""
    c = v.color_raw.lower()
    return c if c in cols else "colors"


def column_bases(listing, cols, sizes):
    """
    Har table column ka base = Shopify product JSON (listing.variants) mein us column ke S-XL variants ka MINIMUM 1 pc price
    (= page ka "Starting at"): White = White variants, Colors = baaki saare colors. Column ke S-XL variant hi na hon to base nahi.
    """
    bases = {}
    for v in listing.variants:
        p = price_of(v)
        if p is None or norm_size(v.size_raw) not in sizes:
            continue
        col = column_of(v, cols)
        if col in cols:
            bases[col] = min(bases.get(col, p), p)
    return bases


def add_cart_tiers(listing, html):
    """
    Ninja "Buy More Save More" (orders $99+): tiers SIRF base-price size ko (cart evidence: G500 White S x50 -> 2.58, XL 2.65 / 2XL 5.11
    ko koi discount nahi) aur us LINE ki value (qty x qty1) se lagte hain (order page: tier_basis line_value, per-line min_qty).
    base = column ("White" / "Colors") ka "Starting at" = product JSON ke us column ke S-XL variants ka minimum price (column_bases).
    Page text se base NAHI (live page pe "Starting at" parse nahi hota tha), aur "pehla tier price = base" fallback bhi NAHI: base na
    mile to us column pe tiers nahi (summary ninja_base_missing). Variant ka 1 pc price base ke +-0.01 mein ho (EXACT) to hi table
    prices (base.cart_tiers); baaki sizes (S-XL ke bhi, 2XL+ ke bhi) sirf qty-1. Monotonic guard: jo tier price pichle saved tier /
    qty1 se >= ho skip (Ninja ki table kabhi bade tier pe zyada price dikhati hai).
    """
    cols, sizes = parse_cart_tiers(html)
    bases = column_bases(listing, cols, sizes)
    RUN["ninja_base_missing"] += sum(1 for col, tiers in cols.items() if tiers and col not in bases)
    for v in listing.variants:
        if norm_size(v.size_raw) not in sizes:
            continue
        col = column_of(v, cols)
        tiers, base, qty1 = cols.get(col, []), bases.get(col), price_of(v)
        if not tiers or base is None or qty1 is None:
            continue
        if abs(qty1 - base) > Decimal("0.01"):
            continue                                   # base-price size nahi: sirf qty-1 (estimate tiers band)
        out, stats = cart_tiers(qty1, base, False, tiers, monotonic=True)
        v.tiers += out
        RUN["ninja_tiers_exact"] += stats["exact"]
        RUN["ninja_tiers_estimate"] += stats["estimate"]
        RUN["ninja_tiers_skipped_nonmonotonic"] += stats["skipped"]


def discover_gildan(cfg, client=None):
    """brand_url (collection) + category_urls (extra_urls) ke /products.json ke saare pages se product dicts yield karo."""
    client = client or client_for(cfg)
    wanted = RUN["categories"]
    extras = [e for e in cfg.get("extra_urls", []) if wanted is None or set(e["categories"]) & set(wanted)]
    for entry in [{"url": cfg["brand_url"], "categories": []}, *extras]:
        page, n = 1, 0
        try:
            while True:
                r = client.get(entry["url"].rstrip("/") + "/products.json", params={"limit": 250, "page": page})
                products = r.json().get("products", [])
                if not products:
                    break
                n += len(products)
                yield from products
                page += 1
        except (ValueError, PermissionError, httpx.HTTPError):       # category collection nahi mili / JSON nahi: skip (brand_url pe pehle jaisa)
            if not entry["categories"]:
                raise
        if entry["categories"] and n == 0:
            note_category_url_missing(cfg, entry)

def products_for(cfg, client):
    """product_urls ho to har URL ka <url>.json (testing), warna collection ke saare products (from_listing)."""
    RUN["from_listing"] = not cfg.get("product_urls")
    if cfg.get("product_urls"):
        return (client.get(u.rstrip("/") + ".json").json()["product"] for u in cfg["product_urls"])
    return discover_gildan(cfg, client)


def category_of(p):
    """Shopify product_type + tags ek text mein (t-shirt filter ke liye)."""
    tags = p.get("tags") or []
    return f"{p.get('product_type', '')} {' '.join(tags) if isinstance(tags, list) else tags}"


FEED_CAP = 250   # Shopify .json / .js dono max 250 variants dete hain (Ninja pe Bella 3001C, 3001CVC, 3413C)


def color_links(html):
    """Product page ke colour swatches: {'SOLID BLK BLEND': '/products/x?variant=123', ...} (loadColor(...) links)."""
    return {name: path for path, name in re.findall(r"loadColor\('([^']+)','([^']+)'\)", html)}


def grid_variants(html, color_name, variant_id):
    """
    ?variant=<id> page ka size grid (input.itemQuantity: data-id, data-label = size, data-variant-price = 1 pc).
    Grid us colour ka hai, ye tabhi maante hain jab requested variant id grid mein ho; warna [] (galat colour).
    """
    out = []
    for tag in re.findall(r"<input[^>]*itemQuantity[^>]*>", html):
        def attr(name):
            m = re.search(rf'{name}="([^"]*)"', tag)
            return m.group(1) if m else ""
        # OUT sizes ka input hi nahi hota (sirf 'OUT' label); data-max="0" ho to bhi stock nahi.
        # Price = data-variant-price (current); <s> wala strikethrough (retail) kabhi nahi padhte.
        out.append(ScrapedVariant(source_variant_id=attr("data-id"), color_raw=color_name, size_raw=attr("data-label"),
                                  regular_price=attr("data-variant-price") or None,
                                  in_stock=attr("data-max") != "0",
                                  raw_label=f"grid price={attr('data-variant-price')}"))
    return out if any(v.source_variant_id == variant_id for v in out) else []


def add_missing_colors(client, cfg, listing, html):
    """
    Feed cap (250 variants) se jo target colour chhoot gaye (e.g. 3001CVC 'SOLID BLK BLEND'), unke liye
    page ke colour link ka ?variant= page lo (robots: /products/ allowed, ?variant= disallowed nahi) aur size grid se
    variants jodo. Ek canonical colour (White/Black) ka ek hi naam liya jaata hai.
    """
    have = {match_color(v.color_raw) for v in listing.variants} - {None}
    for name, path in color_links(html).items():
        color = match_color(name)
        if not color or color in have:
            continue
        r = try_get(client, urljoin(cfg["base_url"], path))
        if r is None:
            continue
        found = grid_variants(r.text, name, parse_qs(urlparse(path).query).get("variant", [""])[0])
        if found:
            listing.variants += found
            have.add(color)
        else:
            note_issue(f"{listing.url}: {name} ({color}) ka size grid nahi mila")


def discover_and_extract(cfg):
    """
    Collection ke har product ko t-shirt filter + style match se guzaro.
    Product page lo jab: White/Black variant ho (cart tiers ke liye) ya feed 250 pe kata ho (missing colours ke liye).
    """
    client = client_for(cfg)
    for p in products_for(cfg, client):
        url = f"{cfg['base_url']}/products/{p['handle']}"
        sku = (p["variants"][0].get("sku") or "") if p.get("variants") else ""
        style = classify(f"{p.get('vendor', '')} {p['title']}", url, category_of(p), sku)
        if not style:
            continue
        listing = listing_from_product(cfg, p, style)
        capped = len(p["variants"]) >= FEED_CAP
        if capped or any(match_color(v.color_raw) for v in listing.variants):
            r = try_get(client, listing.url)            # page fail = sirf cart tiers / missing colours nahi
            if r is not None:
                if capped:
                    add_missing_colors(client, cfg, listing, r.text)
                add_cart_tiers(listing, r.text)
        yield listing
