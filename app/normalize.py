"""
Raw site text ko hamare standard values mein convert karna.
Original (raw) value bhi DB mein save hoti hai.
"""
import re

from app.config import SETTINGS, STYLE_ALIASES

T = SETTINGS["target"]

SIZE_MAP = {
    "xs": "XS", "s": "S", "small": "S", "m": "M", "medium": "M", "l": "L", "large": "L",
    "xl": "XL", "x-large": "XL", "2xl": "2XL", "xxl": "2XL", "3xl": "3XL", "xxxl": "3XL",
    "4xl": "4XL", "5xl": "5XL", "6xl": "6XL", "7xl": "7XL",   # 7XL: Blankstyle Shaka SHMHSS
    "x-small": "XS", "xsmall": "XS",
    "xxs": "XXS", "2xs": "XXS",       # S&S XXS (Augusta, Shaka, Independent); hamari list mein 2XS nahi, isliye XXS, XS se pehle
    "2x": "2XL", "3x": "3XL", "4x": "4XL", "5x": "5XL",   # BELLA+CANVAS labels
    # youth
    "yxs": "YXS", "ys": "YS", "ym": "YM", "yl": "YL", "yxl": "YXL",
    "youthxs": "YXS", "youths": "YS", "youthm": "YM", "youthl": "YL", "youthxl": "YXL",
    # tall
    "lt": "LT", "xlt": "XLT", "2xlt": "2XLT", "3xlt": "3XLT", "xxlt": "2XLT", "xxxlt": "3XLT",
    "2xt": "2XLT", "3xt": "3XLT",      # Blank Apparel ke tall labels
    "4xlt": "4XLT", "5xlt": "5XLT", "4xt": "4XLT", "5xt": "5XLT",   # Blankstyle SHMHSS '4XL TALL', '5XL TALL'
}
SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL", "7XL",
              "YXS", "YS", "YM", "YL", "YXL", "LT", "XLT", "2XLT", "3XLT", "4XLT", "5XLT"]
TALL_SIZES = ("LT", "XLT", "2XLT", "3XLT", "4XLT", "5XLT")
YOUTH_STYLES = {s for b in T["brands"] for s in b.get("youth_styles", [])}   # e.g. Comfort Colors 9018
TALL_STYLES = {s for b in T["brands"] for s in b.get("tall_styles", [])}     # e.g. Port & Company PC55LST


def _brand(name):
    """settings target.brands mein se ek brand dict (name se); na ho to None."""
    return next((b for b in T["brands"] if b["name"] == name), None)


def has_brand_alias(t, b):
    """
    t (lowercase text) mein brand b ka koi alias hai?
    aliases = text mein kahin bhi (lambe naam). word_aliases = sirf POORA shabd (chhote naam, e.g. LAT): 'lat' ko
    'flat' / 'platinum' / 'latte' / 'plate' mein nahi pakadta; '/lat/', 'lat-6901', 'l-a-t-apparel', 'LAT Apparel' mein pakadta hai.
    """
    if any(a in t for a in b.get("aliases", [])):
        return True
    return any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", t) for w in b.get("word_aliases", []))


def match_brand(text):
    """Text mein kaunsa brand hai (aliases se, settings order mein): 'Bella + Canvas 3001C' -> 'BELLA+CANVAS'."""
    t = (text or "").lower()
    return next((b["name"] for b in T["brands"] if has_brand_alias(t, b)), None)


def strip_bc(token):
    """BELLA+CANVAS ka 'BC' prefix hatao: 'bc3005cvc' -> '3005cvc', 'bc4810gd' -> '4810gd'. Baaki token waisa hi."""
    return token[2:] if re.match(r"bc\d", token) else token


def strip_prefix(token, brand):
    """
    Brand ka settings 'strip_prefix' (ek ya list) + digit ho to hatao: JERZEES 'j363l' -> '363l',
    Comfort Colors ['cc', 'c']: 'cc1745' -> '1745', 'c1717' -> '1717'. Pehla matching prefix lagta hai.
    """
    p = (brand or {}).get("strip_prefix") or []
    for x in [p] if isinstance(p, str) else p:
        if re.match(rf"{re.escape(x)}\d", token):
            return token[len(x):]
    return token


def strip_suffix(token, brand):
    """
    Brand ka settings 'strip_suffix' (ek ya list) digit (ya digit + ek letter, jaise youth 'Y') ke baad ho to hatao:
    Tultex 'tc': '245tc' -> '245', ShirtSpace '245ytc' -> '245y'. '602cvc' nahi katta (wahan 'tc' hai hi nahi).
    """
    s = (brand or {}).get("strip_suffix") or []
    for x in [s] if isinstance(s, str) else s:
        if re.search(rf"\d[a-z]?{re.escape(x)}$", token):
            return token[:-len(x)]
    return token


def brand_forms(token, brand):
    """Token ke prefix/suffix-strip roop: Tultex 't202' -> '202', '0245tc' -> '245'; BELLA 'bc3001' -> '3001'."""
    p = strip_prefix(token, brand)
    return [token, strip_bc(token), p, strip_suffix(p, brand)]


def excluded_style(style, brand):
    """settings target.exclude_styles mein ye style hai? (title se pakad na aaye, jaise ShirtSpace 8804 '...-musc')."""
    return style in (T.get("exclude_styles") or {}).get(brand, [])


def _brand_tokens(text, brand):
    """Text ke tokens + unke prefix-strip roop (bc / brand strip_prefix): 'n6933' -> {'n6933', '6933'}."""
    b = _brand(brand) or {}
    out = set()
    for token in re.findall(r"[a-z0-9]+", (text or "").lower()):
        out |= set(brand_forms(token, b))
    return out


def excluded_in_text(text, brand):
    """Brand ke exclude_styles ka koi code text mein hai? (alias na ho tab bhi: Ninja '6933 ... RacerbackTank')."""
    codes = {c.lower() for c in (T.get("exclude_styles") or {}).get(brand, [])}
    hit = codes & _brand_tokens(text, brand)
    return next(iter(hit)).upper() if hit else None


def match_style(text, brand=None, need_alias=True):
    """
    Title/URL/SKU se style_no nikalo (us brand ki config/style_aliases.yaml table ke tokens se).
    brand na diya ho to text se pehchano. Brand ka alias text mein hona chahiye.
    Gildan: 'Gildan G500' -> '5000', 'G500B' -> '5000B'. BELLA+CANVAS: 'BC3001' / '3001C' -> '3001',
    '3001CVC' -> '3001CVC' (alag). Match na ho to None. target.styles = "all" ya allowed list.
    need_alias=False (brand setting trust_listing): text mein brand ka naam na ho tab bhi match (Blankstyle Hanes
    listing ka "S04V Nano-T Women's V Neck T Shirts"), kyunki listing page khud us brand ka hai.
    """
    t = (text or "").lower()
    b = _brand(brand or match_brand(t))
    if not b or (need_alias and not has_brand_alias(t, b)):   # need_alias=False: brand listing pe bharosa
        return None
    table = STYLE_ALIASES.get(b["name"], {})
    for token in re.findall(r"[a-z0-9]+", t):
        style = next((table[f] for f in brand_forms(token, b) if f in table), None)
        if style and (T["styles"] == "all" or style in T["styles"]):
            return style
    return None


def note_category_url_missing(cfg, entry):
    """Category page nahi mila (404 / "Oh Snap" / 0 products): har category ke liye "Brand/Category/URL" (summary: category_url_missing)."""
    for category in entry["categories"]:
        RUN["category_url_missing"].append(f"{cfg.get('brand', '?')}/{category}/{entry['url']}")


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
            r = client.get(url)
            if page_missing(r):
                break
            total += count(r.text) if count else 1
            yield url, r.text
            url = next_page_url(r.text, url)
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


def brand_in_text(text, brand):
    """Brand ka alias text mein hai? ('Gildan Unisex ...' -> True)."""
    b = _brand(brand)
    return bool(b) and has_brand_alias((text or "").lower(), b)


def other_brand(title, brand):
    """Brand settings ke other_brands (sub-brand, e.g. Gildan ka Anvil) mein se jo title mein POORA shabd ho: 'Anvil'; warna None."""
    t = _words(title)
    return next((o for o in (_brand(brand) or {}).get("other_brands", []) if _has_word(t, o)), None)


def config_styles(brand):
    """Brand ki style_aliases.yaml table ke canonical styles (known styles ka config hissa)."""
    return set(STYLE_ALIASES.get(brand, {}).values())


def g_code_candidates(token):
    """
    Jiffy / site G-code -> S&S code ke candidates (zeros pad karke 4 aur 5 digit): G520 -> 5200 / 52000, G120 -> 1200 / 12000,
    G642L -> 6420L / 64200L, G6422LCVC -> 6422LCVC / 64220LCVC, G185 -> 1850 / 18500. Sirf candidates: faisla known styles se.
    """
    m = re.fullmatch(r"g(\d{3,4})([a-z]*)", token)
    if not m:
        return []
    digits, suffix = m.groups()
    return [f"{digits.ljust(n, '0')}{suffix}".upper() for n in (4, 5) if len(digits) <= n]


def match_known_style(texts, brand, known):
    """
    Alias table mein na mile to: text ka code brand ke KNOWN styles (config + S&S export ke codes) mein ho to wahi style (guess nahi).
    texts = priority order (title pehle, phir sku / URL). Token mein digit ho aur 3+ characters (oz / 50/50 jaise numbers nahi).
    G-code: padding ka sirf ek candidate known mein ho tabhi (dono hon to doubt -> agla token).
    """
    if not known:
        return None
    b = _brand(brand) or {}
    for text in texts:
        for token in re.findall(r"[a-z0-9]+", (text or "").lower()):
            if len(token) < 3 or not re.search(r"\d", token):
                continue
            direct = next((f.upper() for f in brand_forms(token, b) if f.upper() in known), None)
            if direct:
                return direct
            hits = {c for c in g_code_candidates(token) if c in known}
            if len(hits) == 1:
                return hits.pop()
    return None


def _words(text):
    """Lowercase, '-' '/' ko space: 'Short-Sleeve T-Shirts' -> 'short sleeve t shirts'."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def _has_word(text, word):
    """
    Poora word (plural ke saath) text mein hai? 'dress' -> 'dresses' (jo 's' pe khatam ho uska plural 'es'),
    baaki 's'. Kisi aur shabd ke andar nahi: 'Address' / 'Dressy' / 'Cover Upgrade' match nahi hote.
    """
    w = re.escape(_words(word))
    plural = "(?:es)?" if w.endswith("s") else "s?"
    return re.search(rf"\b{w}{plural}\b", text) is not None


# Title mein 'T-Shirt'/'Tee' na ho tab bhi t-shirt: "Short/Long Sleeve Shirt", "Pocket Shirt", "Shirt with a Pocket"
SHIRT_PHRASES = re.compile(r"\b(?:short|long) sleeve shirts?\b|\bpocket shirts?\b|\bshirts? with (?:a )?pocket\b")


COMFORTWASH = "ComfortWash by Hanes"
def is_comfortwash_style(style):
    """GDH123 jaisa style code = ComfortWash by Hanes (competitor sites aksar ise Hanes ke neeche dikhati hain)."""
    return bool(re.match(r"gdh\d", (style or "").strip(), re.I))
def brand_for_style(run_brand, style):
    """Hanes / ComfortWash run mein GDH style ho to brand ComfortWash by Hanes (DB brand column); warna None = run ka brand."""
    return COMFORTWASH if run_brand in ("Hanes", COMFORTWASH) and is_comfortwash_style(style) else None
def is_tshirt(title, category="", extra=(), exclude=()):
    """
    T-shirt hai? Priority: (1) title mein exclude word (hoodie, polo, tank ...) -> False,
    (2) title mein include word (t-shirt, tee) -> True, tags/product_type ke exclude words ignore
    (Ninja G500L ke tag 'Sleeve Style_Cap' se 'cap' match ho raha tha), (3) title mein SHIRT_PHRASES
    ('Short Sleeve Shirt with a Pocket') -> True, (4) extra = brand ke 'include' words (title mein, aur category
    mein exclude na ho), (5) title mein kuch nahi to category dekho.
    'short sleeve' / 'cap sleeve' / tags 'Sleeve Length_Short', 'Sleeve Style_Cap' sleeve ki baat hain, shorts/hat nahi.
    """
    def clean(s):
        s = _words(s)
        for phrase in ("short sleeve", "cap sleeve", "sleeve length short", "sleeve style cap"):
            s = s.replace(phrase, " ")                     # sleeve ki baat, shorts/hat nahi
        return s

    def hit(text, words):
        return any(_has_word(text, w) for w in words)

    t, c = clean(title), clean(category)
    if hit(t, T["category_exclude"]):                      # title ka exclude sabse upar (sweatshirt, polo, button, woven ...)
        return False
    if exclude and hit(t, exclude):                        # sirf us brand ke words (Augusta jersey, Independent zip ...)
        return False
    if hit(t, T["category_include"]):                      # title mein T-Shirt/Tee: tags ke exclude words ignore
        return True
    if SHIRT_PHRASES.search(_words(title)):                # 'Short Sleeve Shirt with a Pocket' (Blankstyle 6030)
        return True
    if extra and hit(t, extra) and not hit(c, T["category_exclude"]):   # brand 'include' (Next Level 'Crew', Hanes 'Beefy-T')
        return True
    return not hit(c, T["category_exclude"]) and hit(c, T["category_include"])   # title mein kuch nahi: category dekho


# ---------- Phase 12: category (T-Shirt / Hoodies / Sweatshirts / Long Sleeve / Tank Tops) ----------
CATEGORIES = T.get("categories") or ["T-Shirt"]                # settings.yaml target.categories (order wahi)
SKIP_WORDS = ["polo", "pant", "sweatpant", "jogger", "short", "jacket", "anorak", "windbreaker", "coat", "vest", "dress",
              "hat", "cap", "beanie", "blanket", "mask"]       # in sab ko skip (kisi category mein nahi)
QUARTER_ZIP = re.compile(r"\b1 4 zip\b|\bquarter zip\b")        # 1/4-zip pullover: skip
# long sleeve / long-sleeve / longsleeve / lng slv / lng-slv (LAT slug) / "LS Tee"; "L/S" _category_text mein "longsleeve" ban jaata hai
LONG_SLEEVE = re.compile(r"\blong ?sleeves?\b|\blng ?slv\b|\b(?:ls|l s) (?:t shirt|tshirt|tee)\b")
LS_SLASH = re.compile(r"\bl\s*/\s*s\b", re.I)          # "L/S Tee" (words mein todne se pehle; "l s" size list se alag rahe)


def _category_text(s):
    """Lowercase words; 'short sleeve' / 'cap sleeve' sleeve ki baat hain, shorts / hat nahi (is_tshirt jaisa). "L/S" -> longsleeve."""
    s = _words(LS_SLASH.sub(" longsleeve ", s or ""))
    for phrase in ("short sleeve", "cap sleeve", "sleeve length short", "sleeve style cap"):
        s = s.replace(phrase, " ")
    return s


def _category_rules(t):
    """Text mein koi keyword mile to (category, reason): category None = SKIP (reason). Kuch na mile to None."""
    for w in SKIP_WORDS:
        if _has_word(t, w):
            return None, f"skip: {w}"
    if QUARTER_ZIP.search(t):
        return None, "skip: 1/4-zip"
    tee = _has_word(t, "tee") or "t shirt" in t or "tshirt" in t
    hood = _has_word(t, "hood") or _has_word(t, "hooded") or _has_word(t, "hoodie") or _has_word(t, "hoody")
    crew = re.search(r"\bcrew(?:neck)?\b|\bcrew neck\b", t)
    if hood and crew:
        hood = False                                       # crew / crewneck kabhi Hoodies nahi ("hoodies-sweatshirts/...-crewneck-sweatshirt")
    if hood:
        if tee and not re.search(r"sweat ?shirt|pullover|fleece|zip|hoodie|hoody", t):
            return None, "skip: hooded t-shirt"              # Hammer Hooded T-Shirt: hoodie nahi, tee bhi nahi
        return "Hoodies", ""
    if re.search(r"sweat ?shirt|crewneck sweat|crew sweat|fleece crew|terry crew", t) or \
            (re.search(r"\bcrew(?:neck)?\b", t) and re.search(r"fleece|terry|sweat", t)):
        return "Sweatshirts", ""
    if "racerback" in t or _has_word(t, "tank"):
        return "Tank Tops", ""
    if LONG_SLEEVE.search(t):
        return "Long Sleeve", ""
    return None


def classify_category(title, url_path="", category=""):
    """
    Product -> (category, reason). Title pehle; title mein koi keyword na ho (aur tee word bhi na) to URL path / collection / tags.
    Hoodies (hooded sweatshirt, zip hoodie) | Sweatshirts (crewneck / fleece crew) | Long Sleeve | Tank Tops | T-Shirt (baaki tees).
    category None = SKIP: polo, pants / joggers / shorts, jackets, 1/4-zip, dresses, hats, blankets, masks, hooded t-shirt (reason mein).
    """
    t = _category_text(title)
    hit = _category_rules(t)
    if hit is None and not (_has_word(t, "tee") or "t shirt" in t or "tshirt" in t):
        hit = _category_rules(_category_text(f"{category} {url_path}"))
    return hit if hit is not None else ("T-Shirt", "")


NEAR_COLORS = set()   # 'black'/'white' wale naam jo match NAHI hue (e.g. 'Black Heather') -> report mein
SOLID_SKIP = {"heather", "hthr", "vintage", "fleck", "flck", "slub", "oxblood", "char"}


def solid_rule(name):
    """
    Aliases list ke baad ka simple rule (name lowercase): 'solid'/'sld' + 'black'/'blk' -> Black,
    'solid'/'sld' + 'white'/'wht' -> White. Skip word (heather, hthr, vintage, fleck, flck, slub, oxblood, char)
    ho to None. Words '-' / '/' pe bhi alag hote hain: 'Char-Blk' -> char, blk.
    'SLD BLK TRIBLEND' -> Black, 'SOLID WHT TRBLND' -> White, 'BLK HTHR TRIBLND' -> None, 'Solid Black Slub' -> None.
    """
    words = set(re.findall(r"[a-z]+", name))
    if not words & {"solid", "sld"} or words & SOLID_SKIP:
        return None
    black, white = bool(words & {"black", "blk"}), bool(words & {"white", "wht"})
    if black != white:                                    # dono ho (e.g. 'Solid Black/White') to doubt -> None
        return "Black" if black else "White"
    return None


def match_color(raw):
    """
    Sirf settings target.colors ki list ke exact naam: 'Jet Black' / 'Solid Black Blend' / 'Sld Black TB' -> 'Black'.
    Heathers ('Black Heather', 'Black Ht TB') aur baaki black/white wale naam -> None, aur NEAR_COLORS mein
    note hote hain taaki GAP_REPORT mein doubt wali list ban sake.
    """
    r = " ".join((raw or "").lower().split())                # case-insensitive, extra spaces ek
    for canonical, names in T["colors"].items():
        if r in names:
            return canonical
    solid = solid_rule(r)
    if solid:
        return solid
    if re.search(r"black|white|\bblk\b|\bwht\b", r):      # Blank Apparel: 'Sld Black TB', 'Wht Fleck TB', 'Char-Blk TB'
        NEAR_COLORS.add((raw or "").strip())
    return None


def norm_size(raw, style=None):
    """
    Size text -> standard size; unknown -> None (skip).
    Youth style (Gildan 5000B, Bella 3001Y) pe plain XS-XL -> YXS-YXL; tall style (5000T) pe L-3XL -> LT-3XLT.
    Bella '2X' / 'XXL' -> 2XL.
    Jiffy / Blankstyle ke 'L TALL' / '4XL TALL' / '5XL TALL' labels -> LT / 4XLT / 5XLT.
    """
    key = (raw or "").strip().lower().replace(" ", "")
    if key.endswith("tall") and SIZE_MAP.get(key[:-4] + "t") in TALL_SIZES:   # Jiffy: 'L TALL', '2XL TALL'
        return SIZE_MAP[key[:-4] + "t"]
    size = SIZE_MAP.get(key)
    if size and style:
        # youth: Gildan 5000B, Bella 3001Y / 3001YCVC, JERZEES 29B / 29BL / 363Y / IC46B (letter prefix bhi)
        # + brand settings ke youth_styles (Comfort Colors 9018: code mein Y/B nahi)
        youth = re.match(r"[A-Z]*\d+[BY]", style) or style in YOUTH_STYLES
        if youth and size in ("XS", "S", "M", "L", "XL"):
            return "Y" + size
        tall = re.match(r"\d+T$", style) or style in TALL_STYLES                # 5000T, 8000T, Port & Company PC55LST
        if tall and size in ("L", "XL", "2XL", "3XL"):
            return size + "T"
    return size


def expand_sizes(label, bad=None):
    """
    Table row label -> sizes list. 'S-XL' -> S,M,L,XL; '2XL' -> 2XL; '3XL-5XL' -> 3XL,4XL,5XL.
    Comma list (Blankstyle Shaka SHMHSS): 'S,M,L,XL,L TALL' -> S,M,L,XL,LT; '3XL TALL,4XL TALL' -> 3XLT,4XLT.
    Jo hissa samajh na aaye wo chupke se nahi girta: bad (list) di ho to usme jaata hai (caller issue log karta hai).
    """
    if "," in (label or ""):
        return [s for part in label.split(",") for s in expand_sizes(part, bad)]
    text = (label or "").strip()
    parts = [norm_size(p) for p in re.split(r"\s*-\s*", text)]
    sizes = []
    if len(parts) == 2 and all(parts):
        sizes = SIZE_ORDER[SIZE_ORDER.index(parts[0]):SIZE_ORDER.index(parts[1]) + 1]   # ulta range -> [] -> bad
    elif len(parts) == 1 and parts[0]:
        sizes = [parts[0]]
    if not sizes and text and bad is not None:
        bad.append(text)
    return sizes


def size_rank(size):
    """Size ka order (dropdown sorting ke liye)."""
    return SIZE_ORDER.index(size) if size in SIZE_ORDER else 99
