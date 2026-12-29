"""
ShirtSpace: product page HTML mein "Bulk Pricing Guide" table (Size | Guest Pricing | Cart Total $250+ ...).
Discovery: brand_url (/gildan/t-shirts) ke listing pages (JSON-LD ItemList, ?page=N).
Table abhi selected color ki hoti hai; dusre color ke liye ?variant_id=<id> (robots.txt mein allowed).
Guest Pricing = 1 pc price. Cart Total columns cart_value tiers hain.
Kuch pages (Tultex T202 White, LAT, Augusta 1790 / 791) pe Bulk table sirf add-to-cart ke baad bharti hai (cart hum kabhi nahi
karte): tab bulk tiers out of scope, size boxes ke upar ka qty-1 price (size_prices) save hota hai, tier rows nahi
(summary: bulk_needs_cart). Renderer (Playwright) fallback code maujood hai par settings mein band (render_empty_tables: false).
"""
import re
import time
from html.parser import HTMLParser

from app.config import SETTINGS
from app.normalize import match_color
from app.scrapers.base import (BLOCK_CODES, Blocked, ScrapedListing, classify, client_for, crawl_brand_listing, items_for,
                               itemlist_items, money_in, note_bulk_needs_cart, note_issue, style_from_url, text_of,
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


class _SizeBoxes(HTMLParser):
    """
    Size boxes ka parser (stdlib HTMLParser: attribute ka order / quotes / extra classes / newlines / nested tags / &nbsp; sab sambhalta hai).
    Box = data-testid="quantitySizeContainer". Us ke andar label = data-testid="quantitySizeLabel", price = class "size__price".
    Label / price ka text us element ke end tag tak (andar ke nested tags ka text bhi), comments ignore.
    """
    VOID = {"input", "br", "img", "hr", "meta", "link", "source", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.boxes, self._cap, self._nest = [], None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("data-testid") == "quantitySizeContainer":
            self.boxes.append({"label": "", "price": ""})
            self._cap = None
        elif self._cap:
            if tag not in self.VOID:
                self._nest += 1                      # capture ke andar ka nested tag
        elif self.boxes and a.get("data-testid") == "quantitySizeLabel":
            self._cap, self._nest = "label", 0
        elif self.boxes and "size__price" in (a.get("class") or "").split():
            self._cap, self._nest = "price", 0

    def handle_startendtag(self, tag, attrs):        # <input ... /> / <span ... />: koi text nahi, capture nahi badalta
        pass

    def handle_endtag(self, tag):
        if self._cap:
            if self._nest == 0:
                self._cap = None
            else:
                self._nest -= 1

    def handle_data(self, data):
        if self._cap:
            self.boxes[-1][self._cap] += data


def size_prices(html):
    """
    Har size box ke upar dikhne wala qty-1 price (page data): [(size_label, "6.55", []), ...] (variants_from_rows format).
    Server HTML mein pehle skeleton boxes aate hain (price span mein sirf loading dots, text nahi), phir asli boxes:
    khaali / "$" ke bina price wala size SKIP (kabhi "start at" price nahi). Ek size ek hi baar (pehla priced).
    """
    parser = _SizeBoxes()
    parser.feed(html)
    parser.close()
    out, seen = [], set()
    for box in parser.boxes:
        size, amount = " ".join(box["label"].split()), money_in(box["price"])
        if size and amount and size not in seen:
            seen.add(size)
            out.append((size, amount, []))
    return out

def strip_product_id(url):
    """
    ShirtSpace slug ke shuru ka product id hatao: '/1998-bella-canvas-3001c-jersey-tee' -> '/bella-canvas-3001c-...'.
    Taaki id (1998, 8496 ...) galti se style number na ban jaye (Bella ke styles bhi 4-digit hain).
    """
    return re.sub(r"/\d+-(?=[a-z])", "/", url)


def build_listing(url, pages, style=None, qty1=None):
    """pages = {'White': html, 'Black': html} -> ScrapedListing. qty1 = {colour: [(size, price, [])]}: bulk table khaali, sirf qty-1 rows."""
    listing = ScrapedListing(source_product_id=url.rsplit("/", 1)[-1], url=url,
                             title=url.rsplit("/", 1)[-1], method="shirtspace_html")
    listing.style = style or style_from_url(url)
    for color, html in pages.items():
        rows = (qty1 or {}).get(color)
        listing.variants += variants_from_rows(color, rows if rows is not None else parse_price_table(html))
    return listing


RENDER_CAP = 50                  # ek run mein browser se zyada se zyada itne page
RENDER_WAIT_SECONDS = 15         # table bharne ka intezar (max)
PAGE_TIMEOUT_MS = 45000
# Bulk Pricing table (jisme "Guest" column ho) ki tbody mein kam az kam ek cell aa gaya?
FILLED_JS = """() => [...document.querySelectorAll('table')].some(
    t => t.textContent.includes('Guest') && t.querySelectorAll('tbody td').length > 0)"""


class Renderer:
    """
    Khaali Bulk Pricing table wale EK colour page ko Playwright se kholo, table bharne tak ruko, rendered HTML do.
    Sirf fallback: normal page pehle httpx se aata hai. Politeness client jaisi: ek page ek waqt, crawl delay (client.delay),
    robots.txt (client.allowed), 403/406/429 pe turant Blocked (site STOP). Login nahi, click nahi, add-to-cart nahi.
    Playwright na ho / browser start na ho / table na bhare: None (purana behaviour: issue logged, rows nahi).
    """

    def __init__(self, client, cap=RENDER_CAP, wait_seconds=RENDER_WAIT_SECONDS):
        self.client, self.cap, self.wait_ms = client, cap, int(wait_seconds * 1000)
        self.rendered = 0          # browser se kitne page khole
        self.empty_seen = 0        # kitne colour pages pe table khaali mili (fallback ki zaroorat)
        self.recovered = 0         # un mein se kitnon ki table render ke baad bhari mili
        self._page, self._close, self._cap_noted = None, None, False
        self.unavailable = None    # Playwright kyun nahi chala (ek baar issue)

    def _launch(self):
        """(close_fn, page). Windows pe BROWSER_CHANNEL (msedge), Linux / Docker pe khaali = Playwright Chromium."""
        from playwright.sync_api import sync_playwright
        from app.config import BROWSER_CHANNEL
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch(channel=BROWSER_CHANNEL, headless=True)
            page = browser.new_page(user_agent=SETTINGS["http"]["user_agent"])
            page.route("**/*", lambda route: route.abort() if route.request.resource_type in ("image", "media", "font")
                       else route.continue_())                                  # images / fonts nahi (halka); XHR chalne do

            def close():
                browser.close()
                pw.stop()
            return close, page
        except Exception:
            pw.stop()
            raise

    def render(self, url):
        """Rendered HTML (str) ya None. Blocked 403/406/429 pe raise (run rukta hai)."""
        if self.unavailable:
            return None
        if self.rendered >= self.cap:
            if not self._cap_noted:
                self._cap_noted = True
                note_issue(f"ShirtSpace Playwright fallback: cap {self.cap} pages poora, baaki khaali tables ke rows nahi bane")
            return None
        if not self.client.allowed(url):
            note_issue(f"{url}: robots.txt ne browser fallback ki ijazat nahi di, render nahi kiya")
            return None
        if self._page is None:
            try:
                self._close, self._page = self._launch()
            except Exception as e:  # noqa: BLE001  (Playwright install nahi / browser nahi mila)
                self.unavailable = f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}"
                note_issue(f"ShirtSpace Playwright fallback chal nahi saka ({self.unavailable}), khaali tables ke rows nahi bane")
                return None
        wait = self.client.delay - (time.time() - self.client.last_request)     # crawl delay, normal requests ki tarah
        if wait > 0:
            time.sleep(wait)
        self.rendered += 1
        try:
            resp = self._page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            if resp is not None and resp.status in BLOCK_CODES:
                self.client.blocks += 1
                raise Blocked(f"{resp.status} on {url} (Playwright fallback)")
            self._page.wait_for_function(FILLED_JS, timeout=self.wait_ms)
            return self._page.content()
        except Blocked:
            raise
        except Exception as e:  # noqa: BLE001  (timeout / navigation error)
            note_issue(f"{url}: browser se bhi table nahi bhari ({type(e).__name__})")
            return None
        finally:
            self.client.last_request = time.time()

    def fill(self, url, html):
        """
        html (khaali table) ke liye rendered page lo; table bhari ho to wahi HTML, warna original html wapas.
        Counters yahin: empty_seen / recovered.
        """
        self.empty_seen += 1
        rendered = self.render(url)
        if rendered and not empty_price_table(rendered) and parse_price_table(rendered):
            self.recovered += 1
            return rendered
        return html

    def finish(self):
        """Browser band karo; run ke issues mein ek summary line (kitne render hue, kitne ab bhi khaali)."""
        if self._close:
            try:
                self._close()
            except Exception:  # noqa: BLE001
                pass
            self._close = self._page = None
        if self.empty_seen:
            note_issue(f"ShirtSpace Playwright fallback: {self.rendered} pages render kiye (cap {self.cap}), "
                       f"{self.recovered} mein table bhari, {self.empty_seen - self.recovered} ab bhi khaali "
                       f"(khaali tables total {self.empty_seen})")


def make_renderer(client, cfg):
    """Settings mein render_empty_tables: true ho tabhi (default band: tests / product_urls runs browser nahi kholte)."""
    if not cfg.get("render_empty_tables", False):
        return None
    return Renderer(client, int(cfg.get("render_cap", RENDER_CAP)), float(cfg.get("render_wait_seconds", RENDER_WAIT_SECONDS)))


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
    """Har Gildan t-shirt: selected color ka page + baaki target colors ke ?variant_id pages (+ khaali table pe browser fallback)."""
    client = client_for(cfg)
    renderer = make_renderer(client, cfg)
    try:
        for url, title, category in items_for(cfg, discover_gildan, client):
            style = classify(title, strip_product_id(url), category)
            if not style:
                continue
            r = try_get(client, url)
            if r is None:
                continue                        # product page nahi mila: issue note ho gaya, agla product
            html = r.text
            selected = selected_color(html)
            pages, page_urls = {}, {}
            for color, vid in color_options(html).items():
                if color == selected:
                    pages[color], page_urls[color] = html, url
                    continue
                v = try_get(client, f"{url}?variant_id={vid}")
                if v is not None:               # ek color ka page fail = sirf us color ke rows nahi
                    pages[color], page_urls[color] = v.text, f"{url}?variant_id={vid}"
            if renderer:
                for color, page in list(pages.items()):
                    if empty_price_table(page):     # sirf khaali table wala ek page, ek ek karke
                        pages[color] = renderer.fill(page_urls[color], page)
            qty1 = {}
            for color, page in pages.items():
                if not empty_price_table(page):
                    continue
                rows = size_prices(page)        # table cart ke baad bharti hai: size box ke upar ka qty-1 price, tiers nahi
                if rows:
                    qty1[color] = rows
                else:                           # na table, na size prices: report, chupke se drop nahi
                    note_issue(f"{url}: {color} ka price table page HTML mein khaali hai "
                               f"(ShirtSpace prices browser JS se bharta hai), {color} rows nahi bane")
            if qty1:
                note_bulk_needs_cart(url)       # product ginti mein ek baar (chahe 2 colours hon) + ek issue line
            listing = build_listing(url, pages, style, qty1)
            if not listing.variants and not any(empty_price_table(p) for p in pages.values()):
                reason = "not available in White/Black" if not pages else "White/Black hai par price table nahi mili"
                note_issue(f"{url}: {reason}")
            yield listing
    finally:
        if renderer:
            renderer.finish()                   # browser band + summary line