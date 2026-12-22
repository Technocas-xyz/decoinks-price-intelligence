"""
Non-Shopify sites (ShirtSpace, Jiffy, Blankstyle, AllDayShirts, ApparelnBags, ShirtMax):
1. Discover: sitemap.xml se product URLs, brand + t-shirt filter.
2. Extract: Playwright se page kholo, JSON-LD Product/offers padho (har offer = ek variant SKU).
3. Agar JSON-LD mein variant-level data na ho -> null + reason (starting-at price kabhi copy nahi).

Site-specific tier tables (ShirtSpace $250/$1k/$2.5k/$5k columns, Jiffy $99 cart rule)
TIER_PARSERS mein jaate hain — selectors live page dekh ke Kiro se finalize karwao.
"""
import json
import re
from xml.etree import ElementTree

from app.normalize import match_style
from app.scrapers.base import ScrapedListing, ScrapedVariant, client_for, urls_for

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def sitemap_urls(client, url, depth=0):
    """Sitemap index ho to andar ke sitemaps bhi padho."""
    r = client.get(url)
    root = ElementTree.fromstring(r.content)
    if root.tag.endswith("sitemapindex") and depth < 2:
        for loc in root.findall("s:sitemap/s:loc", NS):
            yield from sitemap_urls(client, loc.text.strip(), depth + 1)
    else:
        for loc in root.findall("s:url/s:loc", NS):
            yield loc.text.strip()


def discover(cfg):
    client = client_for(cfg)
    seen = set()
    for u in sitemap_urls(client, cfg["base_url"] + "/sitemap.xml"):
        slug = u.rsplit("/", 1)[-1].replace("-", " ")
        if u not in seen and match_style(slug):   # sirf Gildan 5000 / G500 pages
            seen.add(u)
            yield u


def _jsonld_products(html):
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        out += [i for i in items if isinstance(i, dict) and i.get("@type") in ("Product", "ProductGroup")]
    return out


def _stock(offer):
    """JSON-LD availability -> True (InStock) / False (OutOfStock, SoldOut, Discontinued) / None (baaki ya likha nahi)."""
    a = str(offer.get("availability", ""))
    if "InStock" in a:
        return True
    return False if re.search(r"OutOfStock|SoldOut|Discontinued", a) else None


def parse_page(url, html):
    products = _jsonld_products(html)
    if not products:
        return None
    p = products[0]
    listing = ScrapedListing(
        source_product_id=str(p.get("productGroupID") or p.get("sku") or url),
        url=url, title=p.get("name", ""),
        image_url=p["image"][0] if isinstance(p.get("image"), list) else p.get("image"),
        method="jsonld",
    )
    # ProductGroup.hasVariant (best) ya Product.offers list
    variants = p.get("hasVariant") or []
    offers = p.get("offers") or []
    offers = offers if isinstance(offers, list) else [offers]
    for v in variants:
        o = v.get("offers") or {}
        o = o[0] if isinstance(o, list) else o
        listing.variants.append(ScrapedVariant(
            source_variant_id=str(v.get("sku") or v.get("@id")),
            color_raw=v.get("color", ""), size_raw=v.get("size", ""),
            regular_price=o.get("price"),
            in_stock=_stock(o),
            raw_label=json.dumps(o)[:200],
        ))
    if not variants:
        for o in offers:
            if o.get("@type") == "AggregateOffer":
                continue   # 'starting at' price — variant pe copy NAHI karna
            listing.variants.append(ScrapedVariant(
                source_variant_id=str(o.get("sku")),
                color_raw=o.get("color", "") or o.get("itemOffered", {}).get("color", ""),
                size_raw=o.get("size", "") or o.get("itemOffered", {}).get("size", ""),
                regular_price=o.get("price"),
                in_stock=_stock(o),
                raw_label=json.dumps(o)[:200],
            ))
    if not listing.variants:
        listing.variants.append(ScrapedVariant(
            source_variant_id="unknown", color_raw="", size_raw="",
            null_reason="no variant-level price in page data; needs Playwright matrix parser"))
    return listing


async def _render(urls, use_proxy):
    """Playwright se pages render karo (dynamic pages ke liye)."""
    from playwright.async_api import async_playwright
    from app.config import BROWSER_CHANNEL, PROXY_URL, SETTINGS
    import asyncio
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel=BROWSER_CHANNEL,   # env BROWSER_CHANNEL: Windows pe "msedge" (default), Linux / Docker pe khaali = Playwright Chromium
            proxy={"server": PROXY_URL} if use_proxy and PROXY_URL else None)
        page = await browser.new_page(user_agent=SETTINGS["http"]["user_agent"])
        for u in urls:
            try:
                resp = await page.goto(u, wait_until="domcontentloaded", timeout=45000)
                if resp and resp.status in (403, 429):
                    yield u, None, f"blocked {resp.status}"
                    continue
                html = await page.content()
                tiers = await TIER_PARSERS.get(_site_key(u), _no_tiers)(page)
                yield u, (html, tiers), None
            except Exception as e:  # noqa: BLE001
                yield u, None, f"error {e}"
            await asyncio.sleep(SETTINGS["http"]["delay_seconds"])
        await browser.close()


def _site_key(url):
    return "shirtspace" if "shirtspace" in url else "jiffy" if "jiffy" in url else ""


async def _no_tiers(page):
    return []


async def _shirtspace_tiers(page):
    """
    ShirtSpace product page pe cart-total columns ($250/$1,000/$2,500/$5,000).
    TODO verify selector live page pe. Abhi: table headers mein '$' wale columns padho.
    """
    rules = []
    headers = await page.locator("table th").all_inner_texts()
    for h in headers:
        m = re.search(r"\$([\d,]+)", h)
        if m:
            rules.append({"tier_type": "cart_value",
                          "min_value": m.group(1).replace(",", ""),
                          "raw_label": h.strip()})
    return rules


async def _jiffy_tiers(page):
    # Jiffy: cart-value bulk pricing, $99 eligibility (FAQ). Site-wide rule — pipeline mein
    # competitor-level rule banta hai. Live discovery TODO.
    return [{"tier_type": "cart_value", "min_value": "99",
             "raw_label": "Jiffy FAQ: bulk pricing from $99 cart (verify live)"}]


TIER_PARSERS = {"shirtspace": _shirtspace_tiers, "jiffy": _jiffy_tiers}


def discover_and_extract(cfg):
    import asyncio
    urls = urls_for(cfg, discover)

    async def run():
        results = []
        async for u, payload, err in _render(urls, cfg.get("use_proxy", False)):
            results.append((u, payload, err))
        return results

    for u, payload, err in asyncio.run(run()):
        if err:
            if err.startswith("blocked"):
                from app.scrapers.base import Blocked
                raise Blocked(err)
            yield ScrapedListing(source_product_id=u, url=u, title="", method="error",
                                 variants=[ScrapedVariant("unknown", "", "", null_reason=err)])
            continue
        html, tiers = payload
        listing = parse_page(u, html)
        if listing:
            listing.style = match_style(listing.title) or match_style(u.rsplit("/", 1)[-1])
            listing.tiers = tiers
            listing.method = "playwright+jsonld"
            yield listing