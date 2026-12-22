"""
S&S Activewear OFFICIAL REST API (scraping nahi): https://api.ssactivewear.com/v2/
Auth: HTTP Basic, username = SS_ACCOUNT, password = SS_API_KEY (.env se). Credentials kabhi print / log / URL mein nahi jaate.
Rate limit: 60 requests / minute; header X-Rate-Limit-Remaining. Har request ke beech >= MIN_GAP, aur remaining kam ho to
reset tak ruk jaate hain. 401 / 403 / 429 -> run ruk jaata hai (Blocked) saaf message ke saath, rows rollback (pipeline).

Har brand ke liye:
  GET styles/?search=<brand term>   -> brandName, styleName, title, baseCategory; classify() = our is_tshirt + style table
  GET products/?style=<styleID>     -> SKUs: colorName, sizeName, piecePrice, dozenPrice, casePrice, caseQty, customerPrice
Rows:
  COMP009 "S&S Activewear"  : piecePrice qty 1, dozenPrice qty 12, casePrice qty caseQty (missing / 0 / mehnga tier skip)
  COMP010 "S&S (Our Cost)"  : customerPrice qty 1 (sab SKUs pe khaali ho to rows nahi + ek saaf issue line)
"""
import logging
import os
import time
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

import httpx

from app.config import SETTINGS
from app.normalize import match_brand, match_color
from app.scrapers.base import RETRY_WAIT, Blocked, ScrapedListing, ScrapedVariant, classify, note_issue

log = logging.getLogger("ssapi")
H = SETTINGS["http"]
API = "https://api.ssactivewear.com/v2/"
SITE = "https://www.ssactivewear.com"
MIN_GAP = 1.1                  # 60 requests/min => kam se kam ~1 s ka gap
SAFE_REMAINING = 5             # X-Rate-Limit-Remaining itna ya kam ho to reset tak ruko
DEFAULT_WINDOW = 60            # reset header na mile to ek poori minute
MAX_WAIT = 120
REMAINING_HEADERS = ("x-rate-limit-remaining", "x-ratelimit-remaining", "ratelimit-remaining")
RESET_HEADERS = ("x-rate-limit-reset", "x-ratelimit-reset", "ratelimit-reset", "retry-after")
STOP = {401: "S&S API 401: wrong account number or API key (check SS_ACCOUNT / SS_API_KEY in .env)",
        403: "S&S API 403: access denied (API access not enabled for this account?)",
        429: "S&S API 429: rate limit exceeded (60 requests/minute), stopped"}
CUSTOMER_EMPTY = "customerPrice empty — API customer pricing not enabled on account"


def credentials():
    """(account, key) .env / environment se. Na mile to saaf error (values kabhi message mein nahi)."""
    account, key = os.getenv("SS_ACCOUNT", "").strip(), os.getenv("SS_API_KEY", "").strip()
    if not account or not key:
        raise RuntimeError("SS_ACCOUNT / SS_API_KEY set nahi: .env mein daalo (.env.example dekho)")
    return account, key


def header_number(headers, names):
    """Pehla maujood header number ke roop mein (httpx headers case-insensitive); na ho / number na ho to None."""
    for name in names:
        value = headers.get(name)
        if value is not None:
            try:
                return float(str(value).strip())
            except ValueError:
                return None
    return None


def reset_seconds(headers, wall=time.time):
    """Reset hint -> kitne second rukna hai: seconds, ya epoch timestamp, ya HTTP date. Na mile to None."""
    for name in RESET_HEADERS:
        value = headers.get(name)
        if value is None:
            continue
        try:
            n = float(str(value).strip())
            return max(0.0, n - wall()) if n > 1e9 else max(0.0, n)
        except ValueError:
            try:
                return max(0.0, parsedate_to_datetime(str(value)).timestamp() - wall())
            except (TypeError, ValueError):
                continue
    return None


class SSClient:
    """S&S API client: Basic auth, request pacing, rate-limit headers, 401/403/429 pe Blocked."""

    def __init__(self, account, key, transport=None, sleep=time.sleep, now=time.monotonic):
        self.http = httpx.Client(auth=(account, key), transport=transport, follow_redirects=True,
                                 headers={"User-Agent": H["user_agent"], "Accept": "application/json"},
                                 timeout=H["timeout_seconds"])
        self._sleep, self._now, self._last = sleep, now, None

    def _pace(self):
        """Pichhli request se MIN_GAP se kam ho to ruko."""
        if self._last is not None:
            wait = MIN_GAP - (self._now() - self._last)
            if wait > 0:
                self._sleep(wait)

    def _slow_down(self, headers):
        """X-Rate-Limit-Remaining kam bacha ho to reset tak ruko (limit se pehle, 429 aane se pehle)."""
        remaining = header_number(headers, REMAINING_HEADERS)
        if remaining is not None and remaining <= SAFE_REMAINING:
            reset = reset_seconds(headers)
            wait = min(MAX_WAIT, DEFAULT_WINDOW if reset is None else reset)
            log.info("S&S rate limit: %d requests left, waiting %.0f s", remaining, wait)
            if wait > 0:
                self._sleep(wait)

    def get(self, path, **params):
        """
        GET v2/<path>?params -> JSON. 401 / 403 / 429 -> Blocked (saaf message); 404 -> [];
        5xx / timeout pe retry, phir HTTPError. Message mein sirf path, credentials kabhi nahi.
        """
        url, last = urljoin(API, path), ""
        for attempt in range(H["max_retries"]):
            self._pace()
            try:
                r = self.http.get(url, params=params or None)
            except httpx.TransportError as e:
                self._last, last = self._now(), type(e).__name__
                self._sleep(RETRY_WAIT * (attempt + 1))
                continue
            self._last = self._now()
            if r.status_code in STOP:
                raise Blocked(STOP[r.status_code])
            if r.status_code == 404:
                return []
            if r.status_code >= 500:
                last = f"HTTP {r.status_code}"
                self._sleep(RETRY_WAIT * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise httpx.HTTPError(f"S&S API HTTP {r.status_code}: {path}")
            self._slow_down(r.headers)
            try:
                return r.json()
            except ValueError:
                raise httpx.HTTPError(f"S&S API returned invalid JSON: {path}") from None
        raise httpx.HTTPError(f"gave up after retries ({last}): {path}")


def client_for(cfg):
    """Credentials .env se -> SSClient (tests isi ko patch karte hain)."""
    return SSClient(*credentials())


# ---------- JSON -> our listings ----------
def lower_keys(record):
    """API ke field naam lowercase: piecePrice / PiecePrice dono chalein."""
    return {str(k).lower(): v for k, v in record.items()}


def pick(rec, *names):
    """rec (lowercase keys) mein pehla non-empty field."""
    for name in names:
        value = rec.get(name)
        if value not in (None, ""):
            return value
    return None


def number(value):
    """Positive Decimal, warna None (None / '' / 0 / negative / text)."""
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return n if n > 0 else None


def whole(value):
    """caseQty jaisa int, warna 0."""
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def tshirt_styles(styles, brand):
    """
    /styles response -> (record, our style_no): sirf is brand ke T-shirts. Search doosre brands ke styles bhi la sakta hai
    (match_brand se hata dete hain). classify() = is_tshirt (title + baseCategory) + hamari style table + run stats.
    """
    for raw in [styles] if isinstance(styles, dict) else (styles or []):
        rec = lower_keys(raw)
        brand_name = str(pick(rec, "brandname", "brand") or "")
        if match_brand(brand_name) != brand:
            continue
        name = str(pick(rec, "stylename", "style") or "")
        title = str(pick(rec, "title") or "")
        style = classify(f"{brand_name} {name} {title}", "", str(pick(rec, "basecategory", "category") or ""))
        if style:
            yield rec, style


def product_url(cfg, style_name):
    """Product page sirf un brands ka jinka slug verify hua (config product_slugs); warna None."""
    slug = (cfg.get("product_slugs") or {}).get(cfg["brand"])
    return f"{SITE}/p/{slug}/{style_name.lower()}" if slug and style_name else None


def build_listings(cfg, rec, style, products):
    """
    Ek style ke SKUs -> (cost_listing | None, listing, customer_price_seen).
    Sirf White / Black (match_color). customer_price_seen: koi bhi SKU (kisi bhi colour ka) customerPrice ke saath.
    """
    brand_name = str(pick(rec, "brandname", "brand") or "")
    name = str(pick(rec, "stylename", "style") or "")
    sale, cost, cost_seen = [], [], False
    for raw in [products] if isinstance(products, dict) else (products or []):
        p = lower_keys(raw)
        customer = number(pick(p, "customerprice"))
        cost_seen = cost_seen or customer is not None
        color = str(pick(p, "colorname", "color") or "")
        if not match_color(color):
            continue                                       # Black / White ke ilawa sab (near colours NEAR_COLORS mein)
        size = str(pick(p, "sizename", "size") or "")
        sku = str(pick(p, "sku", "skuid") or f"{color}-{size}")
        piece = number(pick(p, "pieceprice"))
        tiers = {}                                         # qty -> sabse sasta price (dozen aur case ek hi qty pe ho to)
        for qty, price in ((12, pick(p, "dozenprice")), (whole(pick(p, "caseqty")), pick(p, "caseprice"))):
            price = number(price)
            if qty > 1 and price is not None:              # missing / 0 / qty<=1 skip; "mehnga" tier pipeline hata deti hai
                tiers[qty] = min(price, tiers.get(qty, price))
        sale.append(ScrapedVariant(sku, color, size, regular_price=str(piece) if piece else None,
                                   tiers=[{"tier_type": "quantity", "min_value": q, "unit_price": str(pr), "raw_label": f"{q}+"}
                                          for q, pr in sorted(tiers.items())]))
        if customer is not None:
            cost.append(ScrapedVariant(sku, color, size, regular_price=str(customer)))
    base = dict(source_product_id=str(pick(rec, "styleid", "id") or name), url=product_url(cfg, name),
                title=f"{brand_name} {name} {pick(rec, 'title') or ''}".strip(), method="ssapi", style=style)
    cost_id = cfg.get("cost_competitor_id")
    cost_listing = ScrapedListing(variants=cost, competitor_id=cost_id, **base) if cost and cost_id else None
    return cost_listing, ScrapedListing(variants=sale, **base), cost_seen


def discover_and_extract(cfg):
    """
    Brand ke T-shirt styles -> har style ke liye listing(s). COMP010 (cost) listing PEHLE yield hoti hai: --limit
    COMP009 wali listing ke baad rukta hai, to cost rows kabhi chhoot nahi jaati.
    """
    client = client_for(cfg)
    term = cfg["brand_url"]                                # brand_urls mein URL nahi, S&S search term
    styles = client.get("styles/", search=term)
    if not styles:
        note_issue(f"S&S styles search '{term}' returned nothing (brand S&S pe nahi, ya search term galat)")
    skus, cost_seen = 0, False
    try:
        for rec, style in tshirt_styles(styles, cfg["brand"]):
            ref = pick(rec, "styleid") or f"{pick(rec, 'brandname')} {pick(rec, 'stylename')}"   # StyleID ya "Brand Name"
            products = client.get("products/", style=ref)
            skus += len(products) if isinstance(products, list) else 1
            cost_listing, listing, has_cost = build_listings(cfg, rec, style, products)
            cost_seen = cost_seen or has_cost
            if not listing.variants:
                note_issue(f"{listing.title}: not available in White/Black")
            if cost_listing:
                yield cost_listing
            yield listing
    finally:                                               # --limit pe break / poora run: dono mein ek hi baar
        if skus and not cost_seen:
            note_issue(CUSTOMER_EMPTY)
