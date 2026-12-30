"""
Polite HTTP client: robots.txt check, per-domain delay, bounded retries,
403/406/429 pe backoff aur bar-bar aaye to STOP (spec 6: responsible access).
"""
import json
import math
import random
import time
import re
import urllib.robotparser
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html import unescape
from urllib.parse import urljoin, urlparse

import httpx

from app.config import PROXY_URL, SETTINGS
from app.normalize import (COMFORTWASH, NEAR_COLORS, brand_in_text, classify_category, config_styles, match_known_style, other_brand, excluded_in_text, excluded_style, expand_sizes, is_tshirt, match_brand,
                           match_style)

H = SETTINGS["http"]
BLOCK_CODES = (403, 406, 429)   # site ne rok diya (406 = bot ko "not acceptable"): backoff, phir stop
RETRY_WAIT = 5                  # timeout/5xx pe wait: 5 s, 10 s, 15 s (pehle 1-2 s tha, slow sites pe kam tha)


class Blocked(Exception):
    """Site ne 403/406/429 diya bar-bar — source band karo, admin ko alert."""


@dataclass
class ScrapedVariant:
    source_variant_id: str
    color_raw: str
    size_raw: str
    regular_price: str | None = None   # string rakho -> Decimal mein convert hoga
    sale_price: str | None = None
    msrp: str | None = None
    in_stock: bool | None = None
    pack_size: int = 1
    raw_label: str | None = None
    null_reason: str | None = None
    tiers: list[dict] = field(default_factory=list)   # sirf is color/size ke bulk tiers
    estimate: bool = False             # qty-1 price andaza (Jiffy discounted page), exact nahi


@dataclass
class ScrapedListing:
    source_product_id: str
    url: str
    title: str
    image_url: str | None = None
    variants: list[ScrapedVariant] = field(default_factory=list)
    tiers: list[dict] = field(default_factory=list)   # poore product ke bulk tiers
    method: str = "http"
    style: str | None = None   # canonical style, e.g. "5000"
    category: str | None = None   # T-Shirt / Hoodies / ... (None = pipeline classify se / RUN se nikalti hai)
    competitor_id: str | None = None   # None = run ka competitor; S&S "Our Cost" listing pe COMP010 (ssapi adapter)
    brand: str | None = None           # None = run ka brand; Hanes run mein GDH style = "ComfortWash by Hanes" (pipeline set karta hai)


class RequestCapHit(Exception):
    """Is run mein site ki max_requests poori ho gayi: run yahin rukta hai (summary request_cap_hit), agla run baaki brands karta hai."""


SITE_REQUESTS = {}           # competitor id -> is run mein ab tak ki requests (pipeline.run_competitor har site run pe 0 karta hai)
RATE_LIMIT_WAIT = 60         # 429 pe Retry-After na ho to itne seconds


def retry_after_seconds(r):
    """429 ka Retry-After: seconds ("120") ya HTTP date; na ho / samajh na aaye to RATE_LIMIT_WAIT."""
    value = ((getattr(r, "headers", None) or {}).get("retry-after") or "").strip()
    if value.isdigit():
        return int(value)
    if value:
        from email.utils import parsedate_to_datetime
        try:
            return max(0, int(parsedate_to_datetime(value).timestamp() - time.time()))
        except (TypeError, ValueError):
            pass
    return RATE_LIMIT_WAIT


class PoliteClient:
    """
    HTTP client: robots.txt check, har request ke beech crawl_delay (+- jitter), aur block pe saavdhaan:
      403 / 406 -> koi retry nahi, Blocked (site ka run stop).
      429 -> Retry-After (warna 60 s) wait, sirf 1 retry; phir bhi 429 -> Blocked.
      max_requests (site ka cap, ek run mein saare brands milake; key = competitor id) -> RequestCapHit.
    """

    def __init__(self, base_url, use_proxy=False, crawl_delay=None, jitter=0, max_requests=None, key=None):
        self.base_url = base_url.rstrip("/")
        self.delay = crawl_delay or H["delay_seconds"]   # site ka crawl_delay, warna default
        self.jitter = jitter or 0
        self.max_requests, self.key = max_requests, key or self.base_url
        self.blocks = 0
        self.last_request = 0.0
        self.client = httpx.Client(
            headers={"User-Agent": H["user_agent"]},
            timeout=H["timeout_seconds"],
            follow_redirects=True,
            proxy=PROXY_URL if use_proxy and PROXY_URL else None,
        )
        self.robots = urllib.robotparser.RobotFileParser()
        try:
            r = self.client.get(self.base_url + "/robots.txt")
            self.robots.parse(r.text.splitlines() if r.status_code == 200 else [])
        except httpx.HTTPError:
            self.robots.parse([])

    def allowed(self, url):
        return self.robots.can_fetch(H["user_agent"], url)

    def pause(self):
        """Pichli request se crawl_delay (+- jitter) ka gap."""
        gap = max(0.0, self.delay + random.uniform(-self.jitter, self.jitter)) if self.jitter else self.delay
        wait = gap - (time.time() - self.last_request)
        if wait > 0:
            time.sleep(wait)

    def count_request(self):
        """Site cap: is request se pehle check (cap poora -> RequestCapHit), phir ginti."""
        used = SITE_REQUESTS.get(self.key, 0)
        if self.max_requests and used >= self.max_requests:
            RUN["request_cap_hit"] = 1
            raise RequestCapHit(f"request cap {self.max_requests} hit on {self.base_url}")
        SITE_REQUESTS[self.key] = used + 1

    def get(self, url, **kw):
        if not self.allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        last = ""                                  # aakhri failure ki wajah (error message ke liye)
        rate_limited = 0
        attempt = 0
        while attempt < H["max_retries"]:
            self.pause()
            self.count_request()
            self.last_request = time.time()
            try:
                r = self.client.get(url, **kw)
            except httpx.TransportError as e:      # timeout / connection reset
                last = type(e).__name__
                time.sleep(RETRY_WAIT * (attempt + 1))
                attempt += 1
                continue
            if r.status_code in (403, 406):        # site ne mana kar diya: retry se block aur bigadta hai
                self.blocks += 1
                raise Blocked(f"{r.status_code} on {self.base_url} (no retry)")
            if r.status_code == 429:
                self.blocks += 1
                rate_limited += 1
                if rate_limited > 1:               # Retry-After ke baad bhi 429: ruk jao
                    raise Blocked(f"429 x{rate_limited} on {self.base_url} (Retry-After ke baad bhi)")
                time.sleep(retry_after_seconds(r))
                self.last_request = time.time()
                continue                           # sirf 1 retry (attempt nahi badhta, rate_limited guard karta hai)
            if r.status_code >= 500:
                last = f"HTTP {r.status_code}"
                time.sleep(RETRY_WAIT * (attempt + 1))
                attempt += 1
                continue
            return r
        raise httpx.HTTPError(f"gave up after retries ({last}): {url}")


def is_from_variant(price_1pc, from_price):
    """
    Bulk table ka price color-group ke sabse saste ('from') variant ka hota hai (Ninja, Jiffy).
    Tier sirf usi variant pe lagta hai jiska 1 pc price table ke pehle (sabse chhote cart) price ke
    barabar ho (+-$0.01). Baaki sizes/colors ka asli tier price page pe nahi -> unpe sirf 1 pc row.
    """
    try:
        return abs(Decimal(str(price_1pc)) - Decimal(str(from_price))) <= Decimal("0.01")
    except (InvalidOperation, TypeError):
        return False


def cart_tiers(qty1, base, est, tiers, monotonic=False):
    """
    Cart-value table (Jiffy / Ninja) -> ek size ke tiers (quantity type + cart_min). Sirf S-XL sizes ke liye call karo.
    tiers = [(cart_min, tier_price)] us size ke column ki; base = column ka base; est = qty1 khud andaza hai?
      min_qty = ceil(cart_min / qty1)
      qty1 == base (+-0.01): table price seedha (EXACT), warna round(qty1 * tier / base, 2) (ESTIMATE)
      price >= qty1 (ya min_qty <= 1): skip
      monotonic=True: cart_min order mein, jo price pichle saved tier (ya qty1) se >= ho wo skip (stats["skipped"]).
    Returns (tier dicts, {"exact": n, "estimate": n, "skipped": n}).
    """
    qty1, base = Decimal(str(qty1)), Decimal(str(base))
    exact = abs(qty1 - base) <= Decimal("0.01")
    by_qty, last, stats = {}, qty1, {"exact": 0, "estimate": 0, "skipped": 0}
    for cart, tier_price in sorted(tiers, key=lambda t: Decimal(str(t[0]))):
        table_price = Decimal(str(tier_price))
        price = table_price if exact else (qty1 * table_price / base).quantize(Decimal("0.01"), ROUND_HALF_UP)
        qty = math.ceil(Decimal(str(cart)) / qty1)
        if monotonic and price >= last:
            stats["skipped"] += 1
            continue
        if price >= qty1 or qty <= 1:
            continue                                   # discount nahi: skip
        if qty not in by_qty or price < by_qty[qty]["unit_price"]:         # same min_qty: sasta rakho
            by_qty[qty] = {"tier_type": "quantity", "min_value": qty, "unit_price": price, "raw_label": f"Cart ${cart}+",
                           "cart_min": Decimal(str(cart)), "estimate": est or not exact}
        last = price
    out = [by_qty[q] for q in sorted(by_qty)]
    for t in out:
        stats["estimate" if t["estimate"] else "exact"] += 1
    return out, stats

def text_of(html):
    """HTML tags hata ke saaf text do."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def money_in(text):
    """'Cart Total $1,000+' ya '$3.16' se number string do ('1000' / '3.16'); na mile to None."""
    m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)", text or "")
    return m.group(1).replace(",", "") if m else None


def variants_from_rows(color, rows):
    """
    Price-table rows -> ScrapedVariants (ek color x har size).
    rows = [(size_label, base_price_1pc, [(cart_min, cart_unit_price), ...]), ...]
    1-pc price = base; cart columns cart_value tiers bante hain (pipeline unhe quantity mein badalti hai).
    Size label (ya uska koi hissa) samajh na aaye to issue log hota hai, chupke se drop nahi.
    """
    out = []
    for label, base, carts in rows:
        tiers = [{"tier_type": "cart_value", "min_value": m, "unit_price": p, "raw_label": f"Cart ${m}+"}
                 for m, p in carts]
        bad = []
        sizes = expand_sizes(label, bad)
        for b in bad:
            note_issue(f"{color}: size label '{b}' samajh nahi aaya (row '{label}'), skip")
        for size in sizes:
            out.append(ScrapedVariant(source_variant_id=f"{color}-{size}", color_raw=color,
                                      size_raw=size, regular_price=base, tiers=list(tiers)))
    return out


def client_for(cfg):
    """Competitor config se PoliteClient banao (proxy + crawl_delay settings ke saath)."""
    return PoliteClient(cfg["base_url"], cfg.get("use_proxy", False), cfg.get("crawl_delay"),
                        cfg.get("crawl_jitter", 0), cfg.get("max_requests"), cfg.get("id"))


def urls_for(cfg, discover):
    """Config mein product_urls ho to wahi lo (discovery skip), warna discover(cfg) chalao."""
    return list(cfg.get("product_urls") or discover(cfg))


# ---------- Phase 4: Gildan t-shirts discovery + run stats ----------
RUN = {"found": 0, "skipped": [], "unmatched": [], "issues": [], "brand": None, "blocked": False,
       "login_required": 0, "login_tiers_hidden": 0, "bulk_needs_cart": 0,   # ek (site, brand) run
       "blankstyle_sale_prices": 0, "ninja_base_missing": 0, "ninja_tiers_exact": 0, "ninja_tiers_estimate": 0, "ninja_tiers_skipped_nonmonotonic": 0,   # Ninja cart tiers (summary)
       "categories": None, "by_category": {}, "cat_of_style": {}, "category_url_missing": [], "known_styles": None, "request_cap_hit": 0,           # Phase 12: wanted categories (None = purana flow), category-wise counts
       "jiffy_cart_discount_table": 0,                                    # Jiffy: page pe whole-cart "Bulk Buyers" table mili (info, tiers save nahi)
       "from_listing": False}   # True = products isi brand ke brand_url listing se aaye (product_urls se nahi)


def reset_run(brand=None, categories=None):
    """Naye run se pehle stats khali karo; brand = is run ka brand (classify isi brand ki style table use karta hai); categories = wanted list (None = purana flow)."""
    RUN.update(found=0, skipped=[], unmatched=[], issues=[], brand=brand, blocked=False, login_required=0,
               login_tiers_hidden=0, bulk_needs_cart=0, jiffy_cart_discount_table=0,
               blankstyle_sale_prices=0, ninja_base_missing=0, ninja_tiers_exact=0, ninja_tiers_estimate=0, ninja_tiers_skipped_nonmonotonic=0,
               categories=categories, by_category={}, cat_of_style={}, category_url_missing=[], known_styles=None, request_cap_hit=0, from_listing=False)
    NEAR_COLORS.clear()


def note_issue(msg):
    """Run ka masla note karo (run errors + report mein jaata hai)."""
    RUN["issues"].append(msg)


def note_login_required(url):
    """Product ka price login ke peeche hai: issue + summary count. Login kabhi try nahi hota."""
    RUN["login_required"] += 1
    note_issue(f"{url}: login required for pricing")


def note_bulk_needs_cart(url):
    """Product ke bulk tiers sirf add-to-cart ke baad bharte hain (cart hum kabhi nahi karte): summary count + ek issue line."""
    RUN["bulk_needs_cart"] += 1
    note_issue(f"{url}: bulk tiers only after add-to-cart; saved qty-1 only")


def note_login_tiers(n):
    """Login ke peeche chhupe bulk tier cells ginno (unke rows nahi bante, sirf summary count)."""
    RUN["login_tiers_hidden"] += n


def try_get(client, url):
    """
    Product/variant page lo. Retries ke baad bhi na mile (timeout/5xx) to None + issue: ek page ki wajah se
    poora run nahi rukta. Blocked (403/406/429) aur robots PermissionError upar jaate hain (run rukta hai).
    """
    try:
        return client.get(url)
    except httpx.HTTPError as e:
        note_issue(f"{url}: skipped ({e})")
        return None


def classify(title, url, category="", sku=""):
    """
    Product is run ke brand (RUN['brand']) ki wanted category mein hai? Style_no return karo.
    Category = normalize.classify_category (T-Shirt / Hoodies / Sweatshirts / Long Sleeve / Tank Tops; polo, pants, jackets ... skip).
    RUN['categories'] = wanted list (pipeline deti hai); None = purana flow (sirf is_tshirt wale: T-Shirt + Long Sleeve), label sirf record.
    T-Shirt / Long Sleeve pe purana is_tshirt filter (brand include / exclude words) lagta hai; baaki categories pe nahi.
    Skip -> None (RUN['skipped']); style na mile -> None (RUN['unmatched']); style mile to RUN['cat_of_style'][style] = category.
    Brand ki apni listing (RUN['from_listing']) se aaya ho aur text mein KOI brand naam na ho (Blankstyle
    "0254TC 254 / Men's Tri Blend Tee"), to brand listing se maana jaata hai; style number phir bhi us brand ki
    table mein hona chahiye. Text mein DUSRE brand ka naam ho to bharosa nahi: apna alias na mile to unmatched.
    """
    path = urlparse(url).path
    bcfg = next((b for b in SETTINGS["target"]["brands"] if b["name"] == RUN["brand"]), {})
    extra, extra_exclude = bcfg.get("include", []), bcfg.get("exclude", [])
    sub = other_brand(title, RUN["brand"]) if RUN["brand"] else None
    if sub:                                                # Gildan listing pe "Anvil 980 ...": doosra (sub) brand, skip
        RUN["skipped"].append(f"{title or path} (other brand: {sub})")
        return None
    cat, why = classify_category(title, path, category)
    tee_like = cat in ("T-Shirt", "Long Sleeve")
    wanted = RUN["categories"]
    if wanted is None:                                     # purana flow: label sirf record, faisla is_tshirt ka
        cat, tee_like = (cat if tee_like else "T-Shirt"), True
    elif cat not in wanted:
        if cat is None:
            RUN["skipped"].append(f"{title or path} ({why})")      # polo / pants / hooded t-shirt ... (log)
        return None                                        # doosri category: is run mein nahi
    if tee_like and not is_tshirt(title, f"{category} {path}", extra, extra_exclude):
        RUN["skipped"].append(title or path)
        return None
    RUN["found"] += 1
    RUN["by_category"][cat] = RUN["by_category"].get(cat, 0) + 1
    text = f"{title} {path} {sku}"
    trusted = bcfg.get("trust_listing") or (RUN["from_listing"] and match_brand(text) is None)
    style = match_style(text, RUN["brand"], need_alias=not trusted)   # brand None = text se pehchano
    if RUN["brand"] and (trusted or brand_in_text(text, RUN["brand"])):
        # Known styles = config table + S&S export (COMP009 / COMP010) ke codes; G-code (G520 -> 5200) sirf jab result known ho.
        known = config_styles(RUN["brand"]) | (RUN["known_styles"] or set())
        title_style = match_style(title, RUN["brand"], need_alias=False) or match_known_style([title], RUN["brand"], known)
        if title_style:
            style = title_style                            # title ka code URL slug (Blankstyle g672l...) se pehle
        elif not style:
            style = match_known_style([sku, path], RUN["brand"], known)
    if not style and RUN["brand"] == "Hanes":              # Hanes listing mein GDH = ComfortWash by Hanes (pipeline brand badalta hai)
        style = match_style(text, COMFORTWASH, need_alias=False)

    def not_counted(note):                                 # found se wapas (exclude_styles)
        RUN["found"] -= 1
        RUN["by_category"][cat] -= 1
        RUN["skipped"].append(note)

    if not style:
        code = excluded_in_text(text, RUN["brand"] or match_brand(text)) if tee_like else None
        if code:                                                   # exclude_styles ka code: skip, unmatched NAHI
            not_counted(f"{title or path} (exclude_styles: {code})")
        else:
            RUN["unmatched"].append(f"{title} | {url}" + (f" [{cat}]" if cat != "T-Shirt" else ""))   # alias nahi: guess nahi karte, report mein
    elif tee_like and excluded_style(style, RUN["brand"] or match_brand(f"{title} {path}")):
        not_counted(f"{title or path} (exclude_styles: {style})")
        return None
    else:
        RUN["cat_of_style"][style] = cat
    return style


def items_for(cfg, discover_gildan, client):
    """
    (url, title, category) items: config product_urls ho to wahi (testing),
    warna discover_gildan(cfg, client) se brand_url ke saare products (tab RUN['from_listing'] = True).
    """
    RUN["from_listing"] = not cfg.get("product_urls")
    if cfg.get("product_urls"):
        return [(u, "", "t-shirt") for u in cfg["product_urls"]]
    return discover_gildan(cfg, client)


def next_page_url(html, base):
    """
    Listing page ka 'next' link (<link rel=next> ya <a rel=next>); na ho to None.
    Link mein page number ho to clean '<base path>?page=N' banate hain: ShirtSpace ka next link
    kabhi toota hota hai ('?page=2?page=3') aur aisa URL 403 deta hai.
    """
    for tag in re.findall(r"<(?:link|a)\b[^>]*>", html):
        if re.search(r"rel=[\"']next[\"']", tag):
            m = re.search(r"href=[\"']([^\"']+)", tag)
            if not m:
                continue
            href = unescape(m.group(1))
            pages = re.findall(r"page=(\d+)", href)
            if pages:
                p = urlparse(base)
                return f"{p.scheme}://{p.netloc}{p.path}?page={pages[-1]}"
            return urljoin(base, href)
    return None


def note_category_url_missing(cfg, entry):
    """Category page nahi mila (404 / "Oh Snap" / 0 products): har category ke liye "Brand/Category/URL" (summary: category_url_missing)."""
    for category in entry["categories"]:
        RUN["category_url_missing"].append(f"{cfg.get('brand', '?')}/{category}/{entry['url']}")


REDIRECTS = (301, 302, 303, 307, 308)


def get_following(client, url, hops=5):
    """client.get + redirects follow (Location header): (final_url, response). PoliteClient khud follow karta hai; ye fallback hai."""
    r = client.get(url)
    while getattr(r, "status_code", 200) in REDIRECTS and hops:
        loc = (getattr(r, "headers", None) or {}).get("location")
        if not loc:
            break
        url, hops = urljoin(url, loc), hops - 1
        r = client.get(url)
    return str(getattr(r, "url", "") or url), r


def page_missing(r):
    """404 ya "Oh Snap" error page (status 200 ke saath bhi aa sakta hai)."""
    return getattr(r, "status_code", 200) == 404 or bool(re.search(r"oh snap", (getattr(r, "text", "") or "")[:20000], re.I))


def crawl_category_pages(client, cfg, entry, count=None):
    """
    Ek category page (+ uske next pages): (page_url, html). 404 / "Oh Snap" / 0 products / robots disallow / network error ->
    skip, RUN['category_url_missing'] mein note (run crash nahi). Blocked (403 / 429) upar jaata hai (site ne rok diya).
    count(html) = us page ke products (adapter ki listing parse); None = khali page nahi to 1.
    """
    url, seen, total = entry["url"], set(), 0
    try:
        while url and url not in seen:
            seen.add(url)
            final, r = get_following(client, url)        # 302 (Blank Apparel /long-sleeve-t-shirts/{brand}) -> final page
            if page_missing(r) or getattr(r, "status_code", 200) in REDIRECTS:
                break
            seen.add(final)
            total += count(r.text) if count else 1
            yield final, r.text
            url = next_page_url(r.text, final)           # next page final URL ke hisaab se
    except Blocked:
        raise
    except (PermissionError, httpx.HTTPError) as e:
        note_issue(f"{url}: category page skipped ({e})")
    if total == 0:
        note_category_url_missing(cfg, entry)


def crawl_brand_listing(client, cfg, count=None):
    """
    Brand ki listing (brand_url) + config ke category pages (extra_urls: Hoodies / Sweatshirts / Tank Tops ...): (page_url, html).
    RUN['categories'] (wanted) ho to sirf wahi category pages jo wanted categories serve karte hain; brand_url tab chhoot jaata hai jab
    saari wanted categories category pages se hi aati hain (--category Hoodies). Ek URL do categories serve kare to ek hi baar crawl.
    """
    wanted = RUN["categories"]
    extras = [e for e in cfg.get("extra_urls", []) if wanted is None or set(e["categories"]) & set(wanted)]
    covered = {c for e in extras for c in e["categories"]}
    if not (wanted and covered >= set(wanted)):
        yield from crawl_listing(client, cfg["brand_url"])
    for entry in extras:
        yield from crawl_category_pages(client, cfg, entry, count)


def crawl_listing(client, first_url):
    """Listing pages ek ek karke (next link follow) yield karo: (page_url, html)."""
    url, seen = first_url, set()
    while url and url not in seen:
        seen.add(url)
        html = client.get(url).text
        yield url, html
        url = next_page_url(html, url)


def itemlist_items(html, base_url):
    """JSON-LD ItemList se [(product_url, name)] (host base_url wala kar dete hain)."""
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block, strict=False)
        except json.JSONDecodeError:
            continue
        for d in (data if isinstance(data, list) else [data]):
            if isinstance(d, dict) and d.get("@type") == "ItemList":
                out += [(urljoin(base_url, urlparse(i["url"]).path), i.get("name", ""))
                        for i in d.get("itemListElement", []) if i.get("url")]
    return out


def style_from_url(url):
    """URL ke path se style nikalo (kuch sites ke slug mein 'gildan' folder mein hota hai)."""
    return match_style(urlparse(url).path.replace("/", " ").replace(".html", " "))
