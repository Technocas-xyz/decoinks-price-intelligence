"""
Blank Apparel (custom site, Shopify nahi). Browser nahi, sirf httpx.
Discovery: brand_url (/t-shirts/gildan) ke listing pages (JSON-LD ItemList, ?page=N) se product URLs.
Product page mein item id hota hai (`new AjaxPreload(12568)`); wahi page khud
/item/ajaxitemoptions/<id> call karta hai -> har color x size ka prices = [1 pc, 12+, 36+].
"""
import re

from app.normalize import match_color
from app.scrapers.base import (ScrapedListing, ScrapedVariant, classify, client_for, crawl_brand_listing,
                               items_for, itemlist_items, note_issue, style_from_url, try_get)

TIER_QTYS = (1, 12, 36)   # default: 1-11, 12-35, 36+ (page ke column headers se bhi parse hota hai)


def item_id(html):
    """Product page HTML se item id nikalo (AjaxPreload(<id>))."""
    m = re.search(r"AjaxPreload\((\d+)\)", html)
    return m.group(1) if m else None


def tier_qtys(html, count):
    """Page ke price columns (id="col-12-35") se tier quantities; na mile to default TIER_QTYS."""
    qtys = [int(q) for q in re.findall(r'id="col-(\d+)', html)]
    return qtys if len(qtys) == count else list(TIER_QTYS)[:count]


def parse_options(url, item, options, style=None, html=""):
    """ajaxitemoptions JSON -> ScrapedListing (sirf target colors; 1 pc price + quantity tiers)."""
    listing = ScrapedListing(source_product_id=str(item), url=url, title=url.rsplit("/", 1)[-1],
                             method="blankapparel_ajax")
    listing.style = style or style_from_url(url)
    for c in options:
        if not match_color(c["color"]):
            continue
        for s in c["sizes"]:
            prices = s["prices"]
            qtys = tier_qtys(html, len(prices)) if html else list(TIER_QTYS)[:len(prices)]
            tiers = [{"tier_type": "quantity", "min_value": q, "unit_price": str(p),
                      "raw_label": f"{q}+ pcs"} for q, p in zip(qtys[1:], prices[1:])]
            listing.variants.append(ScrapedVariant(
                source_variant_id=str(s["id"]), color_raw=c["color"], size_raw=s["size"],
                regular_price=str(prices[0]), in_stock=s.get("instock"), tiers=tiers))   # instock False -> pipeline skip
    return listing


def discover_gildan(cfg, client=None):
    """brand_url ke saare listing pages follow karke (url, name, category) yield karo."""
    client = client or client_for(cfg)
    seen = set()
    for _, html in crawl_brand_listing(client, cfg, lambda h: len(itemlist_items(h, cfg["base_url"]))):
        for url, name in itemlist_items(html, cfg["base_url"]):
            if url not in seen:
                seen.add(url)
                yield url, name, ""


def discover_and_extract(cfg):
    """Har Gildan t-shirt product: page -> item id -> ajax options -> listing."""
    client = client_for(cfg)
    for url, title, category in items_for(cfg, discover_gildan, client):
        style = classify(title, url, category)
        if not style:
            continue
        r = try_get(client, url)
        if r is None:
            continue                        # page nahi mila: issue note ho gaya, agla product
        html = r.text
        item = item_id(html)
        if not item:
            note_issue(f"{url}: item id not found")
            continue
        r = try_get(client, f"{cfg['base_url']}/item/ajaxitemoptions/{item}")
        if r is None:
            continue
        options = r.json()
        listing = parse_options(url, item, options, style, html)
        if not listing.variants:
            colors = ", ".join(c["color"] for c in options[:6])
            note_issue(f"{url}: not available in White/Black (colors: {colors})")
        yield listing
