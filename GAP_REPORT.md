# GAP_REPORT — Phase 1 feasibility (Gildan 5000 / G500, White + Black, adult sizes)

Date: 2026-12-15. Scope: unit price per colour/size at quantity tiers (1 pc, 12+, 72+ ...). Cart-value discounts ($99+/$250+/$1000+ cart totals) are ignored, as agreed.
Method: robots.txt read with the project's own user agent, at most 1 request per 2 s per site, no CAPTCHA/WAF bypass, no proxy. `python -m app.pipeline <key>` was run for all 8 sites.

## Summary table

| Site | allowed? | platform | product URL | price kahan hai | quantity tiers kahan hain | pipeline result | kya fix chahiye |
|---|---|---|---|---|---|---|---|
| **COMP001 Ninja** | Yes. robots `Allow: /`, `/products.json` ok. robots.txt header also has "agent instructions" (https://ninjatransfers.com/agents.md): read it and decide if our bot is covered | **Shopify** | https://ninjatransfers.com/products/gildan-g500 | `/collections/gildan/products.json`: har colour x size ka variant price (colour names UPPERCASE: `WHITE`, `BLACK`; sizes S-5XL). JSON-LD sirf AggregateOffer (low/high), kaam ka nahi | **Sirf cart-value** table ($99+ ... $3,800+, "S-XL" only). Quantity tier koi nahi | **success, 16 rows** (White 8 + Black 8 sizes, qty=1 only) | settings.yaml fix kiya: collection `shop-blank-apparel` (0 products) -> `gildan` (78 products). Code fix nahi chahiye. Quantity 12+/72+ rows is site se nahi milenge |
| **COMP002 Blank Apparel** | Yes. Sirf `?color=`, `?size=` jaise query URLs disallow, product pages allowed | **Not Shopify** (custom .NET-style site; `/products.json` = 404) | https://www.blankapparel.com/t-shirts/short-sleeve-t-shirts/gildan/5000-heavy-cotton-t-shirt | (a) Page ka JSON-LD `ProductGroup.hasVariant`, lekin sirf **default colour (Tangerine)** ke 6 sizes. (b) **Best source:** page ka apna XHR `GET /item/ajaxitemoptions/12568` (item id page HTML mein `new AjaxPreload(12568)`): saare 82 colours, har size ka `prices:[1pc,12+,36+]`. White S-XL 3.19/2.97/2.66, 2XL 5.93/5.52/4.95, 3XL-5XL 7.05/6.56/5.88. Black S-XL 3.19/2.97/2.75, 2XL 6.64/6.18/5.73, 3XL-5XL 7.64/7.11/6.59 | **Haan, real quantity tiers**: 1-11, 12-35, 36+ (page table + JSON-LD `priceSpecification` + ajax `prices` array). 72+ nahi hai | **failed, 0 rows** (settings mein `shopify` tha -> products.json 404; `sitemap` karne par bhi sitemap discovery 0 match + Chromium missing) | settings.yaml: adapter `shopify` -> `sitemap` kiya. **Code chahiye:** (1) `discover()` slug mein "gildan" dhoondta hai, yahan slug `5000-heavy-cotton-t-shirt` hai (brand URL ke folder mein) -> full URL pe match karo. (2) Naya parser: item id nikalo -> `/item/ajaxitemoptions/<id>` JSON padho -> tiers 1/12/36. Playwright ki zaroorat nahi |
| **COMP003 ShirtSpace** | Yes. `Disallow: /*?` lekin `?variant_id` aur `?page` explicitly Allow; `/api/bulk_product_price` bhi Allow | Custom (React Router SSR app, Cloudflare). Shopify nahi (`/products.json` 404) | https://www.shirtspace.com/gildan/t-shirts/1250-gildan-g500-unisex-heavy-cotton-t-shirt | Page HTML mein server-rendered price table, **colour ke hisaab se**: default White (variant 57524) aur `?variant_id=57637` = Black. Rows size-group: `S-XL`, `2XL`, `3XL` (4XL/5XL ka alag price table mein nahi dikha). White guest: S-XL 2.56, 2XL 5.15, 3XL 6.98. Black guest: 2.75 / 6.11 / 8.00. **JSON-LD Product nahi hai** | **Sirf cart-value** columns ($250+/$1000+/$2500+/$5000+). Quantity tier nahi | **failed, 0 rows** (Chromium install nahi hua; waise bhi `parse_page` ko JSON-LD nahi milega -> None) | **Code chahiye:** ShirtSpace-specific parser (HTML table, har colour ke liye `?variant_id=` fetch). Colour->variant_id mapping page ke `<select name=variant>` se. 4XL/5XL price confirm karna baaki. `_shirtspace_tiers` abhi cart-value tiers banata hai jo pipeline skip karta hai, theek hai |
| **COMP004 Jiffy** | **Nahi (blocked)**. `robots.txt`, `/`, `/sitemap.xml` sab pe **403 CloudFront "Request blocked"** hamare bot UA ko. robots.txt padha hi nahi ja saka | Unknown (blocked). Shopify nahi lagta | https://www.jiffy.com/gildan-G500.html (web search se mila, live fetch nahi hua) | Verify nahi ho saka | Verify nahi ho saka. (Code mein Jiffy ka `$99` cart rule hai, wo cart-value hai = ignore) | **blocked, 0 rows** (403 x3, stop_after_blocks ne roka) | Bypass nahi kiya. `use_proxy: true` settings.yaml mein hai: proxy se block todna theek nahi, isliye ise **use mat karo**. Options: Jiffy se written permission / data feed / allow-list maango, ya site ko skip karo. Tab tak `enabled: false` karna behtar |
| **COMP005 Blankstyle** | Yes (robots allow, **`Crawl-delay: 5`**). Hamari `delay_seconds: 2.0` isse tez hai | **Drupal 7 + Ubercart** (Shopify nahi) | https://www.blankstyle.com/gildan-5000-g500-heavy-weight-cotton-t-shirt | Page HTML `table.bulk-info-table`: size-group rows (`S-XL`, `2XL`, `3XL-5XL`), **colour pe depend nahi** (har colour "As low as $2.19"). S-XL: sample $1.90, base **$3.16**; 2XL base $6.39; 3XL-5XL base $8.56. **JSON-LD ka `price: 1.90` SAMPLE price hai (cart mein sirf yehi item ho tab), use mat uthana.** JSON-LD offers mein colour/size nahi, sirf gtin | **Sirf cart-value** ($100+/$500+/$1500+/$3000+/$10000+). Quantity tier nahi | **failed, 0 rows** (Chromium missing). Discovery URL match karta hai | **Code chahiye:** HTML bulk-table parser; colours (White id 6028, Black id 4959) ko size-group price do; sample price ignore; `delay_seconds` ko Crawl-delay (5 s) tak badhao (per-site override). `parse_page` abhi JSON-LD ka sample price White/Black par chipka dega agar colour mil gaya, isliye parser ke bina chalana galat hai |
| **COMP006 AllDayShirts** | **Nahi / unknown.** `robots.txt` aur har page pe **AWS WAF CAPTCHA ("Human Verification", HTTP 405)** | Unknown (blocked). Shopify nahi (products.json bhi CAPTCHA deta hai) | Adult G500 ka exact URL nahi mila. Search se sirf category https://www.alldayshirts.com/gildan-t-shirts.html mili (G500L aur G500B ke URLs alag hain) | Verify nahi ho saka | Verify nahi ho saka | **failed, 0 rows** (`ParseError`: sitemap ki jagah CAPTCHA HTML aaya; code ise block nahi maanta) | CAPTCHA bypass nahi kiya. Permission/feed maango ya skip. **Code chahiye:** 405 + "Human Verification" ko `Blocked` maanna (abhi 405 ko normal response samajhta hai, aur robots non-200 pe "allow-all" maan leta hai) |
| **COMP007 Apparel N Bags** | Yes. Sirf admin/internal paths disallow | **AspDotNetStorefront** (`.htm`, `ASPDNSF`). Shopify nahi | https://www.apparelnbags.com/gildan/5000-heavy-cotton-100-cotton-t-shirt.htm | Page ka bada embedded JSON (har SizeVariant ka MSRP, inventory). **Sale price chhupa hua:** page "Price is so low ... Add to Cart or Login to view the sale price" dikhata hai, sirf $4.38 (cut-off/MSRP type) dikhta hai | Page pe chart `1-6 / 7-18 / 18+`. Embedded JSON mein `quantity` labels (12-23, 24-47, 48-71, 72-143, 144-239 ...) hain, lekin ye **decoration (logo) pricing lagti hai** (`DecorationMethodID`), blank ka price confirm nahi | **failed, 0 rows** (Chromium missing; discovery bhi 0: `/sitemap.xml` mein sirf 201 URLs, product URLs `sitemap_part51-53.xml` mein, aur slug mein "gildan" nahi) | **Code chahiye:** sitemap index `/sitemapindex.xml` use karo, URL path (`/gildan/5000-...`) pe match. **Blocker:** blank sale price login/cart ke baad dikhta hai; ye login ke bina nahi milega. Login/cart se price nikalna hamari rules ke bahar ho sakta hai: business decision chahiye. Tab tak `enabled: false` |
| **COMP008 ShirtMax** | **Unknown.** robots.txt 200 hai (`User-agent: *  Allow: /`, AI crawlers ke liye alag Disallow), lekin **pages/sitemap pe Cloudflare "Just a moment..." challenge (403)** | Unknown (blocked). Shopify nahi | https://www.shirtmax.com/t-shirts/gildan/g500-heavy-cotton-5-3-oz-t-shirt.html (web search se mila, live fetch nahi hua) | Verify nahi ho saka | Verify nahi ho saka | **blocked, 0 rows** (403 x3) | Challenge bypass nahi kiya. Site owner se permission/feed maango, ya skip. Tab tak `enabled: false` |

## Pipeline run summary (is machine pe)

| key | status | rows |
|---|---|---|
| ninja | success | 16 |
| blankapparel | failed | 0 |
| shirtspace | failed | 0 |
| jiffy | blocked | 0 |
| blankstyle | failed | 0 |
| alldayshirts | failed | 0 |
| apparelnbags | failed | 0 |
| shirtmax | blocked | 0 |

Note: `playwright install chromium` is failing here (download error), so every `sitemap` site fails at browser launch on this machine. This is an environment gap, not the real cause for Blank Apparel, ShirtSpace, Blankstyle and Apparel N Bags: for those four the existing JSON-LD-based `parse_page` would produce nothing useful even with a browser (see per-site notes). Ninja's 16 rows are now in `pip.db` (`competitor_price_history`, COMP001).

## What changed (config only)
- `config/settings.yaml`: COMP001 `collection: shop-blank-apparel` -> `gildan`. COMP002 `adapter: shopify` -> `sitemap` (not Shopify).
- No code, no schema changes. Only table used: `competitor_price_history` (plus the existing `scrape_runs` log).

## Phase 2 priorities
1. **Blank Apparel**: easiest win. JSON endpoint, true quantity tiers (1 / 12 / 36), all colours and sizes. No browser needed.
2. **Ninja**: already works for qty=1. Nothing more to scrape on quantity.
3. **ShirtSpace, Blankstyle**: HTML table parsers, qty=1 only (their discounts are cart-value). Needs a decision on what "1 pc price" means: ShirtSpace "Guest Pricing" and Blankstyle base ($3.16, not the $1.90 sample price).
4. **Apparel N Bags**: blocked by hidden sale price (login/cart). Decision needed.
5. **Jiffy, AllDayShirts, ShirtMax**: bot-blocked. Need permission/feed from the sites; do not use the proxy to get around it.

## Shared code gaps (for Phase 2)
- `discover()` matches brand+style on the last URL segment only. Blank Apparel and Apparel N Bags need the full path.
- Non-200 `robots.txt` (403/405 challenge pages) is treated as "allow all" in `PoliteClient`. Should be treated as blocked.
- HTTP 405 + "Human Verification" page is not detected as a block.
- `Crawl-delay` is not honoured (Blankstyle asks for 5 s).
- `parse_page` JSON-LD path can store wrong prices when JSON-LD holds a sample or "from" price (Blankstyle).
- `sitemap.discover_and_extract` launches Chromium even when zero URLs were discovered.

## Phase 2 results

Run date: 2026-12-15, `python -m app.pipeline <key>` for every enabled site. No 403/429 on any run. Tests: `pytest -q` -> 12 passed (fixtures in `tests/fixtures/`).

| site | rows | qty levels | koi masla |
|---|---|---|---|
| Ninja (COMP001) | 72 (White+Black x 8 sizes) | S-XL: 1 + 7 cart-derived (39, 59, 98, 197, 397, 698, 1520 for White; 44, 66, 110, 220, 441, 771, 1689 for Black). 2XL-5XL: 1 only | Quantity levels cart-value se nikle hain (`ceil(cart_min / unit_price)`), site ka asli quantity tier nahi. Dashboard check: White S-XL 5 pcs = $2.65, 40 pcs = $2.58 (OK). Ninja ke `agents.md` ki baat abhi open |
| Blank Apparel (COMP002) | 48 (2 colours x 8 sizes x 3) | 1, 12, 36 (asli quantity tiers) | Koi nahi. White S-XL 3.19 / 2.97 / 2.66 as expected. 72+ tier site pe hai hi nahi |
| ShirtSpace (COMP003) | 60 | S-XL, 2XL, 3XL: 1 + 4 cart-derived (e.g. Black 3XL: 32 ... 746) | 4XL/5XL ka price table mein row nahi, isliye in sizes ke rows nahi bane. S-XL ke cart columns ka price 1-pc ke barabar hai, to un levels pe price nahi badalta (extra rows, nuksaan nahi) |
| Blankstyle (COMP005) | 96 | 1 + 5 cart-derived (e.g. S-XL: 34 ... 4567), sizes S-5XL | Sample price $1.90 ignore, base $3.16 use. `crawl_delay: 5` use hua. Price table color-independent maani gayi (page har colour pe "As low as $2.19" dikhata hai); har colour ke liye alag page check nahi kiya |
| Jiffy, AllDayShirts, ShirtMax, Apparel N Bags | - | - | `enabled: false`. Run nahi kiya (bot-block/CAPTCHA/login). Jiffy se `use_proxy` hata diya |

Cart-derived quantity ek anumaan hai: maan liya jata hai ki cart mein sirf wahi item hai (cart $ = pcs x unit price). Mixed cart ya doosre sizes ke saath asli quantity alag ho sakti hai.

Code changes: `base.py` (`crawl_delay`, `product_urls`, helpers), `pipeline.py` (`tier_quantity`, cart_value -> quantity), `shopify.py` (Ninja "Buy More Save More" table), naye adapters `blankapparel.py`, `shirtspace.py`, `blankstyle.py`. `product_urls` shopify adapter mein use nahi hota (collection feed se chalta hai). Schema/table mein koi change nahi.

## Phase 4 results

Scope: Gildan, sirf t-shirts, sirf White + Black, 4 enabled sites, full discovery via `brand_url`. Auto-scrape/deploy nahi.
Pehle har site pe `--limit 5` test hua (Ninja 354, Blank Apparel 216, ShirtSpace 300, Blankstyle 466 rows), phir full run.
Rows = user ke final full runs. Found / scraped / unmatched / skipped counts pehle full run ke hain (user ne rerun ke sirf rows bataye); rerun ke `scrape_runs.errors` ki pehli `summary:` line se exact counts milte hain.

| site | t-shirts found | scraped | rows | unmatched styles (pehle run mein) | skipped (non-tshirt) | issues |
|---|---|---|---|---|---|---|
| Ninja (COMP001) | 43 | 43 | **1919** | 0 | 35 (hoodie, fleece, polo, pants, tank ...). Inme G500L aur G500VL galti se skip hue the (fix neeche) | 6 products pe Shopify feed ki 250-variant limit (G500, G200, G640, G800, G500B, 3000): White/Black rows mile, baaki colours miss ho sakte hain. Toddler G510P (2T-6T) scope se bahar |
| Blank Apparel (COMP002) | 45 | 43 -> rerun | **1413** | `64001lcvc`, `880` (dono ab aliased) | 1 | Tall `4XLT` aur toddler `2T-6T` skip |
| ShirtSpace (COMP003) | 40 | 39 -> rerun | **2235** | `g674` (ab aliased) | 0 | Pehla run 403 pe ruka tha (toota `rel=next` link). Pagination fix ke baad rerun poora hua. G570: White/Black nahi (neeche) |
| Blankstyle (COMP005) | 53 | 45 -> rerun | **2476** | 5 Anvil-brand items (880, A6755, 6752, 982, 88VL) jaan bujh ke; `42400L`, `42400B`, `46000B` ab aliased | 2 (Anvil hooded) | 5700, 5100P, 42000L, 42400L, 46000B (neeche) |

Har style_no kitni sites pe mila: `python style_coverage.py` (har competitor ka latest snapshot). Ninja aur Blank Apparel/Blankstyle ke rerun ke baad CVC styles 67000 / 67000B / 67000L / 67400 ke naam se aayenge, isliye list usi rerun ke baad final hogi.

## Phase 4 fixes

### 1. Ninja G500L / G500VL galat skip
Wajah: Ninja ke tags mein `Sleeve Style_Cap` hai (G500VL ka asli tag list: `... Sleeve Length_Short, Sleeve Style_Cap, Type_Basic ...`). Usme `cap` word exclude list ke `cap` (hat) se match hota tha.
Fix (`normalize.is_tshirt`): priority ab ye hai:
1. Title mein exclude word ho -> skip.
2. Title mein `T-Shirt` / `Tee` ho -> t-shirt. Tags/product_type ke exclude words ignore.
3. Title mein kuch na ho -> category/tags dekho.

Saath mein `sleeve style cap` phrase bhi sleeve-text maan ke hataya jaata hai. Test: `test_ladies_tee_not_skipped_by_tags`.

### 2. Naye aliases
| site naam | style_no | proof |
|---|---|---|
| G460 | 46000 | Jiffy/ApparelnBags/veetrends "G460 Performance Core T-Shirt" = S&S ka "46000 Performance Core T-Shirt" (4.7 oz, 100% poly) |
| G460B | 46000B | "G460B Youth Performance Core" = S&S "46000B Performance Youth Core T-Shirt" |
| G645B | **64500B** | "G645B Youth Softstyle 4.5 oz T-Shirt" ka retail SKU 64500B hai. Gildan code pattern ke hisaab se bhi (G640 = 64000, G644 = 64400) G645 = 64500 banta hai. Isliye ise 64000B (G640B) mein merge nahi kiya. ApparelnBags pe ye discontinued dikhta hai. Confidence medium: koi official Gildan sheet nahi mili |

### 3. Softstyle CVC = ek hi product -> 67000 family
| site | naam | weight / fabric (product page se) |
|---|---|---|
| ShirtSpace | G670 Unisex Softstyle CVC | 4.6 oz/yd², 60/40 cotton/polyester, 30 singles. Page ke "Aliases" field mein: 64000CVC, 67000, G67000, G640CVC |
| Blankstyle | Gildan 67000 Softstyle CVC | 4.6 oz, 60/40 ring-spun cotton/polyester, 30 singles. Page pe likha hai: "Previous style number 67000, no changes were made to the product". Alternate SKUs: 64000CVC |
| Blank Apparel | Gildan 64000CVC Softstyle CVC | 4.6 oz/yd², 60/40 ring-spun cotton/polyester, 30 singles. Same feature list (taped neck, rib collar, heather except Pitch Black/White) |

Variants:
- `64000BCVC` aur `G670B` -> **67000B**. Blankstyle G670B page: "Previous style number 67000B", alternate SKU 64000BCVC.
- `64001LCVC` -> **67000L**. S&S spec sheet: "Previous style number 67000L". Blank Apparel ka fabric 67000L spec jaisa hai: 4.6 oz, 60/40, semi-fitted A-line, side seams.
- `64440CVC` -> **67400** (CVC long sleeve). S&S spec sheet: "Previous style number 67400".

### 4. "no White/Black price table" products
Har product ka color dropdown aur price table check kiya:

| product | White/Black mein hai? | result |
|---|---|---|
| ShirtSpace G570 / Blankstyle 5700 (3/4 raglan) | **Nahi.** Sirf two-tone colours hain (White/Black, Black/White, White/Navy, Sport Grey/Black ...) | not available in White/Black. Two-tone ko plain White/Black nahi maana |
| Blankstyle 5100P (toddler) | **Haan** (White, Black) | Table ke sizes 2T-6T hain, jo scope se bahar hain (toddler). Rows na banna sahi hai |
| Blankstyle 42000L | **Nahi** (dropdown mein 2 colours, dono White/Black nahi) | not available in White/Black |
| Blankstyle 42400L | **Nahi** (1 colour) | not available in White/Black |
| Blankstyle 46000B | **Nahi** (dropdown khaali, 0 colours) | not available in White/Black |

Parser mein koi bug nahi mila. Run log ka message ab wajah batata hai: "not available in White/Black" ya "sizes scope mein nahi".

### 5. Youth size group
Youth group mein ab YXS-YXL hain: `api.py` SIZE_GROUPS, aur `index.html` ke tab tooltip mein bhi.

## Jiffy (COMP004)

Status: adapter ban gaya aur enabled hai. **Pipeline run + pytest main nahi chala saka** (venv Python mere liye deny hai), isliye rows aur counts neeche "run ke baad" hain. Jo likha hai wo live pages dekh ke (PowerShell se, bot UA, 3 s delay, koi 403/406/429 nahi) verify hua.

| item | detail |
|---|---|
| robots | `*.html` product pages allowed. Disallowed: `/api`, `/cart`, `/checkout`, `/account`, filter params (`?size=`, `?colorGroup=` ...), `/*.html*page=`. Hum `/api` kabhi nahi, aur sirf `?ac=<Color>` + `?page=N` (listing) use karte hain |
| discovery | `/brands/gildan/all-products`, 2 pages (`?page=2`), 50 products per page. Product list page ke JSON-LD (`@graph` -> ListItem -> Product: name, sku, url) mein hai |
| t-shirts found | Page 1: 50 products me 31 t-shirt, 19 non-tshirt (hoodie, fleece, sweatpants, polo, sweatshirt, blanket). Page 2 ginti run ke baad. Final numbers `scrape_runs.errors` ki `summary:` line se |
| 1 pc price | Product page `<url>?ac=White` / `?ac=Black` (us color ka blank page). Har size ke qty input mein `data-color`, `data-size`, `data-amount`, `data-variant-id`. G500 White: S 1.82, M/L/XL 2.79, 2XL 5.38, 3XL 7.17, 4XL/5XL 6.89. Black: S 2.28, M/L/XL 2.99, 2XL 5.96, 3XL-5XL 7.81 |
| JSON-LD offers | Sirf SKU + price hain, color/size nahi, aur sirf default color (Red) ke. Isliye inputs use kiye. Variant price na ho to `null_reason`, "starting at" copy nahi |
| bulk tier type | **cart-value** ("Cart above $99 / $150 / $250 / $500 / $1,000 / $1,750 / $3,800"), quantity tier nahi. Pipeline: quantity = ceil(cart_min / price), e.g. White S: $99 @ 1.81 -> 55 pcs (page ka `title="55 - 82"` bhi yahi kehta hai) |
| bulk table limitation | Table har color-group (White / Gray / "Colors from") ka sirf **"from" price** (sabse sasta variant) dikhati hai. Isliye tier sirf us variant pe lagta hai jiska 1 pc price column ke from-price ke barabar ho (White S, Black S). Baaki sizes (M, L, XL, 2XL+) pe sirf 1 pc row. Unka tier price sirf `/api` se milta, jo disallowed hai |
| printed pages | `/custom-printed-tshirts/gildan-G500/white` PRINTED product hai (White S = $32.55), blank price nahi. Use nahi kiya |
| expected rows | Run ke baad bharna hai |

Issues / dhyan dene wali baatein:
- Table assumption (upar) ki wajah se Jiffy ke bulk quantity levels bahut kam honge (sirf S variant pe, aur tier prices 1 pc se sirf 1-4 cent kam). Dashboard S-XL group mein max price leta hai, to 5-pc wali comparison 2.79 (M/L/XL) dikhayegi.
- White S ($1.82) ka M/L/XL ($2.79) se ek-dum kam hona site ka apna data hai; badla nahi.
- `5000TJ1` (Tall) alias add kiya; `G640CVC` -> 67000 (CVC family).
- Toddler G510P sizes (2T-6T) scope se bahar, rows nahi.
- Per product 2 page requests (White, Black), har page ~1.8 MB, `crawl_delay: 3`.

Run karna hai:
1. `pytest -q`
2. `python -m app.pipeline jiffy --limit 3`
3. Theek ho to `python -m app.pipeline jiffy`, phir `python style_coverage.py`.

## Phase 5 — BELLA+CANVAS

Scope: BELLA+CANVAS t-shirts (short/long sleeve, unisex, women's, youth). Toddler, infant, tank, crop, hoodie, sweatshirt skip. Sirf exact "White" / "Black".
Listing pages live dekhe (bot UA, crawl_delay, koi 403/406/429 nahi). **Pipeline runs aur `pytest` abhi baaki** (venv Python mere liye deny hai). Rows aur exact counts run ke baad `scrape_runs.errors` ki `summary: brand=BELLA+CANVAS ...` line se bharne hain.

| site | brand_url | t-shirts found | rows | unmatched | issues |
|---|---|---|---|---|---|
| Ninja (COMP001) | `/collections/bella-canvas` (Shopify, `vendor = "Bella + Canvas"`) | 122 products, ek hi page. Tank, crop, fleece, pants, toddler hata ke ~55 t-shirt | run ke baad | run ke baad | **250-variant cap:** `.json` aur `.js` dono 250 pe rukte hain (3001CVC: 65 colours mein se 31). Fix: product page ke colour links (`loadColor('/products/<handle>?variant=<id>', '<COLOR>')`) se missing White/Black ka `?variant=` page lo, aur uske size grid (`input.itemQuantity`: size, 1 pc price) se variants jodo. robots.txt: `Allow: /products/`, `?variant=` disallowed nahi. **Bulk:** Bella pages pe "Buy More Save More" table nahi hai (Gildan pe hai), isliye Ninja Bella pe abhi sirf 1 pc rows. Har size ke grid input mein `data-tiers` (7 cart tiers ke per-variant price, cents) hai, par cart thresholds page pe saath nahi likhe. Use karna ho to alag kaam |
| Blank Apparel (COMP002) | `/t-shirts/bella-canvas` | 51 items, 3 pages | run ke baad | run ke baad | Triblend 3413 ke naam abbreviated hain. "Sld Black TB" / "Sld White TB" ab Black / White mein ginte hain. "Black Ht TB", "Wht Fleck TB", "Char-Blk TB" skip |
| ShirtSpace (COMP003) | `/bella-canvas/t-shirts` | 4 pages (`?page=N`), page 1 pe 20 | run ke baad | run ke baad | Listing ke JSON-LD mein naam khaali hain, style URL slug se nikalta hai. Slug ke shuru ka product id (`/1998-bella-canvas-3001c-...`) ab hata diya jaata hai, taaki id style na ban jaye |
| Jiffy (COMP004) | `/brands/bella-canvas/all-products` | page 1 pe 50 products (`?page=2` bhi hai) | run ke baad | run ke baad | CVC / triblend pe "White"/"Black" naam nahi hote (3001CVC: "Solid White Blend", "Solid Black Blend"), isliye `?ac=White` redirect hota hai. Fix: redirect ho to page ki colour list (`data-color-name`) se target.colors alias wala asli naam lo aur `?ac=<naam>` se dobara request karo. Final URL check same hai |
| Blankstyle (COMP005) | `/bellacanvas-t-shirts` (`/bella-canvas-t-shirts` generic `/t-shirts` pe redirect hota hai, wo galat hai) | page 1 pe 36 products (`?page=2` bhi hai) | run ke baad | run ke baad | Listing ka sku kabhi title se alag hota hai ("3005CVC ..." ka sku `3005`). Title pehle padha jaata hai, isliye 3005CVC sahi aata hai |

### Out-of-stock aur MSRP (bellacanvas-3650 bug)
- **Bug:** Ninja 3650 Black L/XL ka feed price **$13.55** hai (2XL $9.43). Ye sizes site pe "OUT" hain, aur feed mein `available: false`. Hum ye price 1 pc maan ke save kar rahe the.
- **Fix:** pipeline ab `in_stock is False` wale variant ka row nahi banati, aur log mein "N out-of-stock White/Black sizes skipped" likhti hai. Stock pata na ho (`None`) to row pehle ki tarah banti hai.

| site | stock kahan se | MSRP / strikethrough |
|---|---|---|
| Ninja | Collection feed `available`. `?variant=` grid mein OUT size ka input hi nahi hota, aur `data-max="0"` bhi OUT maana jaata hai | Feed `price` (current). `compare_at_price` kabhi price nahi bante. Grid mein `data-variant-price` padhte hain, `<s>` retail nahi |
| Jiffy | `data-stock-state`: `in_stock` = True, `out_of_stock` / sold / unavailable = False, baaki (jaise backorder) = pata nahi | `data-amount` (current). Table ka `data-credit-msrp` nahi padhte |
| Blank Apparel | ajax `instock` | ajax `prices[0]` (current). MSRP field hai hi nahi |
| ShirtSpace | **Nahi mil sakta.** Server HTML mein saare size inputs `disabled max="0"` aate hain, asli stock JS se `/api` se load hota hai, jo robots mein disallowed hai | Guest Pricing (current). "Retails for" nahi padhte |
| Blankstyle | **Nahi mil sakta** (per-size stock HTML mein nahi) | Base column ("Starting sale price"). Sample price aur MSRP nahi |

ShirtSpace aur Blankstyle pe OUT size ka row ban sakta hai, par wahan price size-group table ka current price hai, chhupa hua price nahi.

### Style mapping (config/style_aliases.yaml -> `BELLA+CANVAS:` section)
- `3001`, `3001C`, `BC3001` -> **3001**. `3001CVC` -> **3001CVC** (alag).
- Youth: `3001Y`, `3001YCVC` (ShirtSpace naam `3001YCV`), `3413Y`, `3501Y`, `3010Y`, `3511Y`, `3200Y`. Youth sizes YXS-YXL ban jaate hain.
- Women's: `6004`, `6400` (`B6400`), `6400CVC`, `6405`, `6405CVC`, `6413`, `6415`, `8413` (`B8413`), `6110`, `6500` ...
- Triblend `3413` / `3413C`, `3415`, `3513` alag. Heavyweight `3010` / `3010C`, `4610` / `BC4610` alag. Garment-dyed (`4810GD`), USA-made (`3001U`), EcoMax (`3001ECO`) alag.
- Jaan bujh ke alias **nahi**: toddler (`3001T`, `3413T`, `3501T`), infant (`3001B`, `100B`). Filter in sabko pehle hi skip kar deta hai.
- Henley (`3150`) t-shirt filter paar kar leta hai (product_type "T-Shirts"), par alias nahi hai, isliye **unmatched** mein aayega.

### Colours
- **Black maane jaate hain:** "Black", "Solid Black Blend", "Solid Black Triblend", "Sld Black TB", "Solid Black" (aur Gildan ke "Jet Black", "Pitch Black").
- **White maane jaate hain:** "White", "Solid White Blend", "Solid White Triblend", "Sld White TB", "Solid White".
- **Skip (heather / fleck / vintage):** "Black Heather", "Black Ht TB", "Wht Fleck TB", "Char-Blk TB", "White Fleck Triblend", "Vintage White". Run inhe `summary` ke neeche `near_colors (...)` line mein likhta hai, naye naam wahin se dekhein.

### Multi-brand design
- `settings.yaml`: `target.brands` (name + aliases), aur har competitor ke `brand_urls: {Gildan: ..., BELLA+CANVAS: ...}`.
- `python -m app.pipeline <site> --brand "BELLA+CANVAS"`. Bina `--brand` ke saare brands, har brand ka **alag run**: alag `scraped_at`, alag rollback.
- Latest snapshot = competitor + brand ka max `scraped_at`: `style_coverage.py` aur `export_excel.py` badle. `api.py` pehle se brand filter karke latest leta tha.
- `/options?brand=...` us brand ke styles deta hai. Dashboard mein brand badalne par style list badalti hai, default style Gildan 5000 / Bella 3001.
- T-shirt filter mein naye exclude words: `crop`, `cropped`, `toddler`, `infant`, `muscle`, `racerback`. Ninja titles check kiye: 8804 "Flowy Muscle T-Shirt with Rolled Cuff" ab skip hai (alias bhi hata diya). B8801, 8815, 8816, 8821, 8852, 3425, 4610, 4651, 4810GD aur 4851GD t-shirts hain, rakhe. Gildan pe asar: G510P / 5100P toddler ab "skipped" mein ginte hain, rows pehle bhi 0 thi.

## Phase 6 — JERZEES

Scope: JERZEES t-shirts (short/long sleeve, adult, youth, women's, pocket, raglan). Hoodie, hooded t-shirt, sweatshirt, fleece, polo, tank, sweatpant, jogger, shorts, toddler skip. Sirf White/Black (existing colour rules). Listing pages live dekhe (bot UA, ek-ek request, koi 403/406/429 nahi). **Pipeline runs aur `pytest` abhi baaki** (venv Python mere liye deny hai). Rows/unmatched run ke baad `summary: brand=JERZEES ...` se bharne hain.

| site | brand_url | t-shirts found (listing se) | rows | unmatched | issues |
|---|---|---|---|---|---|
| Ninja (COMP001) | `/collections/jerzees` (48 products, 1 page) | 13: 29M, 29L, 29B, 29BL, 29P, 21M, 21ML, 21B, 560MR, 560RR, 570MR, 88MR, 88WV | run ke baad | 0 (listing pe) | 29M pe 250-variant cap: missing White/Black `?variant=` page se aate hain (Phase 5 fix) |
| Blank Apparel (COMP002) | `/t-shirts/jerzees` (21 items, 2 pages) | 20: 29M, 29L (29LS), 29B, 29BL, 29P (29MP), 21M, 21ML (21LS), 21B, 363M, 363L, 363Y, 560MR, 560LSR, 560RR, 570MR, 88MR, 88WV, IC46M, IC46B, IC46L | run ke baad | 0 | 363LH "Long Sleeve Hooded T-Shirt" `hooded` se skip |
| ShirtSpace (COMP003) | `/jerzees/t-shirts` (2 pages) | page 1: 19 + page 2: 601RR, 560RR (`J560R`), IC46B | run ke baad | 0 | `J` prefix (J363L, J560R) `strip_prefix` se hatta hai |
| Jiffy (COMP004) | `/brands/jerzees/all-products` | page 1: 16 t-shirts (50 products) | run ke baad | 0 | **Page 2 pe HTTP 202 + khaali body** mila (bot UA). Block code nahi, isliye run nahi rukta, par page 2 ke products miss ho sakte hain. Run ke baad dekhna |
| Blankstyle (COMP005) | `/jerzees-t-shirts` (18 products, 1 page) | 16 | run ke baad | 0 | **Colour bug (fix ho gaya, saare brands):** price colour pe depend karta hai (29LS: White S-XL $9.37, Black $11.68), par hum default colour (Azalea) ki table dono colours pe laga rahe the. Ab White/Black ka apna page `?color=<slug>` (robots allowed) se aata hai, selected option verify hota hai, aur har colour ki apni table padhi jaati hai. **2 miss:** "Jerzees 21B Youth JERZEES 21BR" aur "Jerzees 88WVR Women's Snow Heather Jersey V-Neck" ke title mein "T-Shirt"/"Tee" nahi, isliye t-shirt filter skip karta hai. Fix ke liye Blankstyle discovery ko listing ki category ("t-shirts") deni hogi. Ye shared code hai (Gildan/Bella pe bhi lagega), isliye nahi kiya |

### Style mapping (config/style_aliases.yaml -> `JERZEES:`)
- Canonical = ShirtSpace ka "Style" field. "R" suffix naya label version hai, same product. ShirtSpace product pages ke "Aliases" se confirm:
  - 560MR ~ 560M
  - 88MR ~ 88M
  - 29L ~ 29LS / 29LSR
  - 29P ~ 29MP / 29MPR
  - 21ML ~ 21LS / 21MLR
  
  Isi pattern pe 21MR -> 21M, 21BR -> 21B, 88WVR -> 88WV, 570M -> 570MR, 601M -> 601MR, 560R -> 560RR.
- Alag style_no:
  - Youth: 29B, 29BL, 21B, 363Y, IC46B
  - Long sleeve: 29L, 21ML, 363L, 560LSR, IC46L
  - Pocket: 29P
  - Women's v-neck: 88WV
  - Raglan: 560RR, 601RR
  - Triblend: 601MR
- Youth sizes: `norm_size` ab letter-prefix wale youth styles (IC46B) bhi pakadta hai. Gildan/Bella ke kisi canonical style pe asar nahi.
- Colours: existing rules. "Black Heather", "Oxford", "Ash" skip. **"Black Ink" = Black** (Jiffy 560MR pe `?ac=Black` "Black Ink" pe redirect hota tha). "Black Ink Heather" skip.

### Merge confirm (`--limit 3` ke baad; live pages + pip.db)
| site naam | style_no | proof |
|---|---|---|
| Blank Apparel 29LS | 29L | BA: Dri-Power Active 50/50 long sleeve, 5.4 oz. ShirtSpace 29L: 5.4 oz, Aliases "29LSR, 29LS" |
| Ninja 29L | 29L | Title "Adult DRI-POWER ACTIVE Long-Sleeve T-Shirt": long sleeve, ladies nahi (Jiffy 29L bhi "Men's ... Long-Sleeve") |
| Blankstyle "29" (URL `/29-jerzees-adult-5050-blend-t-shirt`) | 29M | Page title "Jerzees 29M Unisex Dri-Power 50/50", 5.4 oz, listing sku 29M. ShirtSpace 29M Aliases "29MR, 29MT" |
| Blankstyle 21MR | 21M | ShirtSpace 21M ke Aliases mein "21MR". Fabric 100% poly Dri-Power Sport. Weight 5.3 vs 5.4 oz, rounding ka fark |
| Jiffy 560MR | 560MR | 5.2 oz premium blend ring-spun. ShirtSpace 560MR: 5.2 oz, Aliases "560M" |

pip.db ke `--limit 3` snapshots mein ye sab pehle se sahi style_no (29L, 29M, 21M, 560MR) mein the. Alias change ki zaroorat nahi thi.

## Phase 7 — Comfort Colors

Scope: Comfort Colors t-shirts (short/long sleeve, pocket, adult, youth, women's, lightweight, colorblast, pima). Hoodie, sweatshirt, crewneck, tank, sweatpant, shorts, cap, tote, blanket, toddler skip. Sirf exact White/Black. Listing pages live dekhe (bot UA, ek-ek request, koi 403/406/429 nahi). **Pipeline runs aur `pytest` abhi baaki** (venv Python deny). Rows run ke baad `summary: brand=Comfort Colors ...` se bharne hain.

| site | brand_url | t-shirts found (listing se) | rows | unmatched | issues |
|---|---|---|---|---|---|
| Ninja (COMP001) | `/collections/comfort-colors` (21 products, 1 page) | 8: 1717, 6030, 6014, 4410, 9018, 1745, 1745Y, 3023CL | run ke baad | 0 | C1717 pe 250-variant cap (Phase 5 `?variant=` fix lagta hai). C9360 tank skip |
| Blank Apparel (COMP002) | `/t-shirts/comfort-colors` (11 items, 1 page) | 11: 1717, 6030, 6014, 4410, 9018, 1745, 1745Y, 6045, 3023CL, 2717, 2717L | run ke baad | 0 | - |
| ShirtSpace (COMP003) | `/comfort-colors/t-shirts` (1 page) | 11: 1717, 6014, 9018, 3023CL, 6030, 1745, 4410, 1745Y, 6045, 3199, 4017 | run ke baad | 0 | 3199 (ladies v-neck) aur 4017 (4.8 oz lightweight) sirf yahan |
| Jiffy (COMP004) | `/brands/comfort-colors/all-products` (33 products, 1 page) | 11: 1717, 6014, 9018, 3023CL, 1745, 4410, 1745Y, 2717, 2717L, 6030, 6045 | run ke baad | 0 | Titles mein brand nahi, URL (`/comfortcolors-C1717.html`) se pehchaan |
| Blankstyle (COMP005) | `/comfort-colors-t-shirts` (10 products, 1 page) | 10 | run ke baad | 0 | "6030 ... Short Sleeve Shirt with a Pocket" ab t-shirt hai: shared `is_tshirt` fix, "Short/Long Sleeve Shirt", "Pocket Shirt" aur "Shirt with a Pocket" phrases maane jaate hain. Exclude words pehle check hote hain |

### Style mapping (config/style_aliases.yaml -> `Comfort Colors:`)
Canonical = bina prefix/suffix ka number. `C` / `CC` prefix `strip_prefix: [cc, c]` se hatta hai, `CC` suffix (6030CC) alias se.

| site naam | style_no | proof |
|---|---|---|
| C1717 (Ninja, SS, Jiffy), 1717 (BA, Blankstyle) | 1717 | ShirtSpace C1717: 6.1 oz 100% ringspun cotton, Aliases "1717, CC1717" |
| 6030CC (Ninja, SS, Jiffy), 6030 (BA, Blankstyle) | 6030 | ShirtSpace 6030CC: 6.1 oz pocket tee, Aliases "6030, CC6030" |
| C9018, 9018 | 9018 | ShirtSpace C9018: 6.1 oz youth, Aliases "CC9018, 9018" |
| C4410, 4410 | 4410 | ShirtSpace C4410: 6.1 oz long sleeve pocket, Aliases "4410, CC4410" |
| CC1745 (Jiffy), 1745 | 1745 | ShirtSpace 1745: 6.1 oz colorblast, Aliases "CC1745" |
| C6014, 6014 | 6014 | Sab sites pe "Heavyweight / 6.1 oz Ringspun Long Sleeve". ShirtSpace page pe Aliases field nahi mila, isliye C-prefix pattern se merge kiya (upar ke 4 jaisa) |

Alag style_no:
- Pocket: 6030, 4410 (long sleeve pocket)
- Long sleeve: 6014, 6045 (colorblast)
- Youth: 9018, 1745Y
- Women's: 3023CL (boxy), 2717L (pima), 3199 (ladies v-neck)
- Lightweight: 4017
- Pima: 2717

**Youth sizes:** 9018 ke code mein Y/B nahi hai, isliye brand setting `youth_styles: ["9018"]` se XS-XL ko YXS-YXL banaya jaata hai. "XXS" (2XS) scope se bahar, skip + log.

**Colours:** Ninja/ShirtSpace pe exact "Black" aur "White" maujood hain (C1717, 6030CC, C9018, C4410, C4017). Isliye koi naya Black alias nahi joda. "Pepper", "Graphite", "Ivory", "Chili Pepper" skip. "Washed Black" / "White Wash" jaise naam aaye to `near_colors` mein log hote hain. Jiffy/Blankstyle pe redirect ya alag naam mile to run log mein dikhega.

## Phase 8 — Next Level, Hanes, Port & Company

Scope: har brand ke saare t-shirts (short/long sleeve, pocket, adult, youth, women's, tall). Sirf White/Black. Hoodie, hoody, hooded tee, sweatshirt, fleece, polo, tank, sleeveless, mock turtleneck, crop, sweatpant, toddler/infant, bags/caps, scrubs skip. Listing pages live dekhe (bot UA, ek-ek request, koi 403/406/429 nahi). **Pipeline runs aur `pytest` abhi baaki** (venv Python deny). Rows/unmatched run ke baad `summary: brand=...` se bharne hain.

### brand_urls
| brand | site | brand_url | listing (live) | issues |
|---|---|---|---|---|
| Next Level | Ninja | `/collections/next-level` | 74 products, 1 page | 6210, 3600 pe 250-variant cap (Phase 5 `?variant=` fix) |
| Next Level | Blank Apparel | `/t-shirts/next-level-apparel` | 50 items, 3 pages | - |
| Next Level | ShirtSpace | `/next-level/t-shirts` | 54 items, 3 pages | page 2 ka `rel=next` toota (`?page=2?page=3`), existing fix clean `?page=3` banata hai |
| Next Level | Jiffy | `/brands/next-level/all-products` | page 1: 50 | **page 2/3 = HTTP 202 khaali** (JERZEES jaisa), baaki products miss ho sakte hain |
| Next Level | Blankstyle | `/next-level-apparel/t-shirts` (`/next-level-apparel-t-shirts` yahan redirect hota hai) | 50, 2 pages | - |
| Hanes | Ninja | `/collections/hanes` | 44 | 5280, 5250T pe 250-variant cap |
| Hanes | Blank Apparel | `/t-shirts/hanes` | 20, 1 page | - |
| Hanes | ShirtSpace | `/hanes/t-shirts` | 34 | - |
| Hanes | Jiffy | `/brands/hanes/all-products` | 50, 1 page | scrubs (HSB/HMB) aur polo skip |
| Hanes | Blankstyle | `/hanes-t-shirts` | 35, 1 page | - |
| Port & Company | Ninja | `/collections/port-co` (`port-company` handle nahi hai) | 158 (product_type "Sanmar"; title se filter) | PC54, PC55, PC61, PC43, PC450 pe 250-variant cap |
| Port & Company | Blank Apparel | `/t-shirts/port-co` | 89, 5 pages | - |
| Port & Company | ShirtSpace | `/port-company/t-shirts` | 97, 5 pages | toota `rel=next` (existing fix) |
| Port & Company | Jiffy | `/brands/port-company/all-products` | page 1: 50 | **page 2/3 = HTTP 202 khaali** |
| Port & Company | Blankstyle | `/port-company-t-shirts` | 100, 3 pages | - |

Sab 15 combos mile, koi brand skip nahi. t-shirts found / rows / unmatched: run ke baad.

### Merge proof (ShirtSpace product pages ka "Aliases" field)
| site naam | style_no | proof |
|---|---|---|
| N6210 (Ninja, SS, Jiffy), 6210 (BA, Blankstyle) | 6210 | SS N6210: 60/40 CVC, Aliases "6210, NL6210" |
| 6211NL (SS, Jiffy), 6211 | 6211 | SS 6211NL: 4.3 oz 60/40, Aliases "NL6211, 6211" |
| NL7610 (SS), 7610J1 (Jiffy), 7610 | 7610 | SS NL7610: 6.8 oz 100% cotton, Aliases "7610" |
| 3600, NL3600 | 3600 | SS 3600: 4.3 oz 100% ringspun, Aliases "NL3600" |
| 5250T (Ninja, SS, Jiffy), 5250 (BA, Blankstyle) | 5250 | SS 5250T: 6 oz 100% cotton, Aliases "5250". **Yahan "T" tagless hai, tall nahi**, isliye canonical 5250 rakha (tall sizes nahi bante) |
| H5590 (Ninja, SS), 5590 | 5590 | SS H5590: 6 oz, Aliases "5590" |
| 5190P, 5190 | 5190P | SS 5190P: 6.1 oz ringspun, Aliases "5190" |
| 54500 (Ninja, SS, Jiffy), 5450 (BA, Blankstyle) | 54500 | SS 54500: 6 oz youth XS-XL, Aliases "5450" |
| H5180R, 5180R | 5180R | SS H5180R: 7 oz, Aliases "5180R" |
| 4820 | 4820 | SS 4820: Aliases "HN4820, BG4820, 482000" |
| PC54 (sab sites) | PC54 | "PC" code ka hissa hai, strip nahi. PC54 / PC54Y / PC54LS / PC54T / LPC54 alag |

Jinka Aliases field nahi mila (Next Level ke baaki codes), unhe same number + prefix/suffix pattern (`N`, `NL`, `J1`) se merge kiya. SS 7410 ka slug "power-crew" kehta hai, par BA/Blankstyle/Ninja pe 7410 = Inspired Dye aur 7410S = Power Crew hai, isliye 7410 aur 7410S alag rakhe. SS 7410 row galat product ho sakti hai, run ke baad page se confirm karna.

### Styles
- **Next Level:**
  - `strip_prefix: [nl, n]`, suffix `NL` / `J1` alias se.
  - Youth (code mein Y/B nahi): `youth_styles` = 3310, 3311, 3312, 6310, 3710, 3712, 1310.
  - Jiffy/Blankstyle titles mein "Tee" nahi hota ("Unisex Triblend Crew", "Ideal V", "Tri-Blend Scoop", "The Princess CVC"). Isliye brand `include: [crew, v, dolman, raglan, scoop, princess]` add kiya. Ye sirf tab lagta hai jab category mein exclude word na ho.
  - Jiffy ke sweatshirts jinke title mein "Crew" hai (N9000, NL9002, 9001) `exclude_styles` se skip hote hain.
- **Hanes:**
  - `strip_prefix: [h]`.
  - Tall: 518T, 5280T. Youth: 498Y, 484Y, aur `youth_styles` = 5370, 5480, 54500.
  - Brand `include: [beefy t, nano t, essential t, perfect t, authentic t, cool dri]` ("Men's Tall Beefy-T", "482L Hanes Adult Cool DRI").
- **Port & Company:**
  - 95 t-shirt codes, BA/SS/Blankstyle/Jiffy/Ninja listings se.
  - Aliases: "port & co", "port-co", "portcompany" add kiye (Ninja/BA "Port & Co", Jiffy URL "portcompany").
  - Tall: `tall_styles` = PC54T, PC55T, PC61T, PC55LST, PC55PT, PC61PT, PC61LST, PC61LSPT.
  - Youth: Y suffix (PC54Y, PC54YLS ...) existing rule se.
- **Shared exclude words (naye):** `sleeveless`, `turtleneck`, `hoody`. Pehle 4 brands ke saved fixtures pe asar nahi.

### Colours
- Next Level: "Black" / "White" exact. "Graphite Black", "Heather Black" skip.
- Hanes: "Black" / "White" exact (5250T, H5590, 5190P, 54500, 4980 pe confirm). H5180R pe sirf White, 5180R pe sirf Black dikha.
- Port & Company: PC381, PC55T pe **"Jet Black"**. Existing alias se ye Black banta hai. PC54 pe "Black" bhi hai. "Black Heather" skip.
- Koi naya black naam nahi joda.

## Phase 9 — Shaka Wear, Smart Blanks, Lane Seven, Tultex

Scope Phase 8 jaisa: har brand ke saare t-shirts, sirf White/Black. Tank, hoodie, sweatshirt, fleece, polo, crop, muscle skip. Listing pages live dekhe (bot UA, ek-ek request, 4-6 s delay, robots.txt ke allowed paths; koi 403/406/429 nahi, koi login nahi). Sample product pages pe "Login for Pricing" / "Low Price" nahi mila. **Pipeline runs aur `pytest` abhi baaki** (venv Python deny). Rows/unmatched run ke baad `summary: brand=...` se bharne hain.

### brand_urls
| brand | site | brand_url | listing (live) | notes |
|---|---|---|---|---|
| Shaka Wear | Ninja | not listed | - | `/collections/blank-apparel-brands` pe nahi |
| Shaka Wear | Blank Apparel | `/t-shirts/shaka-wear` | 7, 1 page | title mein brand nahi, URL path mein hai |
| Shaka Wear | ShirtSpace | `/shaka-wear/t-shirts` | 7, 1 page | - |
| Shaka Wear | Jiffy | not listed | - | `/blank-apparel` (All Brands, 49 brands) pe nahi |
| Shaka Wear | Blankstyle | `/shaka-wear-t-shirts` | 22, 1 page | SHMHSS table mein tall sizes ("S,M,L,XL,L TALL") |
| Smart Blanks | Ninja | not listed | - | - |
| Smart Blanks | Blank Apparel | not listed | - | `/t-shirts` brand filter list mein nahi |
| Smart Blanks | ShirtSpace | not listed | - | `/brands` pe nahi |
| Smart Blanks | Jiffy | not listed | - | - |
| Smart Blanks | Blankstyle | `/smart-blanks-t-shirts` (brand page `/smartblanks`) | 16, 1 page | M1200 title mein brand nahi, URL mein hai |
| Lane Seven | Ninja | not listed | - | - |
| Lane Seven | Blank Apparel | `/t-shirts/lane-seven` | 5, 1 page | - |
| Lane Seven | ShirtSpace | `/lane-seven/t-shirts` | 4, 1 page | - |
| Lane Seven | Jiffy | not listed | - | - |
| Lane Seven | Blankstyle | `/lane-seven-apparel-t-shirts` | 7, 1 page | - |
| Tultex | Ninja | `/collections/tultex` | 36 (feed) | tultex-202 pe 250-variant cap (Phase 5 `?variant=` fix) |
| Tultex | Blank Apparel | `/t-shirts/tultex` | 20, 1 page | - |
| Tultex | ShirtSpace | `/tultex/t-shirts` | 31, 2 pages | - |
| Tultex | Jiffy | `/brands/tultex/all-products` | 29, 1 page | 602J1 / 602W / 214LS Jiffy pe |
| Tultex | Blankstyle | `/tultex-t-shirts` | 32, 1 page | - |

20 mein se 12 combos mile, 8 "not listed". t-shirts found / rows / unmatched: run ke baad.

### Brand aliases (settings `target.brands`)
| brand | aliases | site pe kaise likha |
|---|---|---|
| Shaka Wear | `shaka wear`, `shaka-wear`, `shakawear`, `shaka` | Blankstyle "Shaka Wear SHMHSS ...", "Shaka Wear Retail SHMHO ..."; BA/SS URL `/shaka-wear/` |
| Smart Blanks | `smart blanks`, `smart-blanks`, `smartblanks` | Blankstyle "Smart Blanks 402 ...", URL `/smart-blanks-m1200-...`, brand page `/smartblanks` |
| Lane Seven | `lane seven`, `lane-seven`, `laneseven` | Blankstyle "Lane Seven Apparel LS15001 ..."; BA/SS URL `/lane-seven/` |
| Tultex | `tultex` | Ninja "Tultex 202 ...", Jiffy URL `/tultex-0202TC.html`, Blankstyle "0240 Tultex ..." |

Akela `smart`, `lane`, `seven`, `ls`, `l7` alias NAHI (LAT jaisa: chhota naam dusre shabdon mein aa jata hai). Check: purane brands ke Ninja fixtures (Next Level, Hanes, Port & Company, JERZEES) ke kisi title/URL pe naya brand match nahi hota (`test_new_brands_do_not_steal_old_brand_products`).

### Style rules aur merge proof
| site naam | style_no | sites | proof |
|---|---|---|---|
| T202, T241, T290, T516, T1900 (SS) / 202 ... (Ninja, BA, Blankstyle) | 202, 241, 290, 516, 1900 | SS vs Ninja/BA | SS T202 "Aliases: 202", 100% cotton. Rule: `strip_prefix: [t, "0"]` |
| 0245TC (SS, Jiffy, Blankstyle) / 245 (Ninja, BA) | 245 | 3 sites `0...TC` | SS 0245TC "Aliases: 245", 100% cotton. Rule: `strip_suffix: [tc]` (digit ya digit + ek letter ke baad: `245ytc` -> 245Y; 602CVC nahi katta) |
| 0202TC (Jiffy), 0213 / 0214 / 0216 / 0240 (Blankstyle), 1900TC, 0541TC ... | number | Jiffy, SS, Blankstyle | same rule |
| 245YTC (SS slug `tultex-245ytc-youth-raglan-t-shirt`, Blankstyle "Tultex 245Y - Youth Raglan Tee") | 245Y | SS, Blankstyle | youth raglan, 245 se alag. Pehle SS pe match nahi hota tha (suffix rule sirf digit ke baad tha), fix kiya |
| 602J1 (Jiffy) / 602 (Ninja, SS, Blankstyle) | 602 | Jiffy vs 3 | Jiffy page title "Combed Cotton T Shirt 602 J1"; fabric same as Ninja 602 (4.2 oz 100% combed ring-spun USA cotton, 36 singles, retail fit, tear-away label). Next Level 7610J1 = 7610 jaisa |

Shaka Wear (SHMHSS, SHGD, SHGDD, SHASS, SHMHLS, MOL) aur Lane Seven (LS15001, LS15009, LS16005, LST002) ke codes BA, SS aur Blankstyle pe same hain, isliye koi strip rule nahi. Lane Seven ka "LS" code ka hissa hai. Smart Blanks sirf ek site pe hai, isliye sku hi canonical hai.

Example titles:
| brand | Ninja | Blank Apparel | ShirtSpace | Jiffy | Blankstyle |
|---|---|---|---|---|---|
| Shaka Wear | - | "Max Heavyweight T-Shirt" `/shaka-wear/shmhss-...` | `/shaka-wear/t-shirts/20481-shaka-wear-shmhss-max-heavyweight-s-s-tee` | - | "Shaka Wear SHMHSS Adult 7.5 oz Max Heavyweight T-Shirt" |
| Smart Blanks | - | - | - | - | "Adult Premium Wholesale Heavyweight T-shirt Cotton [M1200]" |
| Lane Seven | - | "Heavyweight T-Shirt" `/lane-seven/ls15001-...` | `/lane-seven/t-shirts/17775-lane-seven-ls15001-unisex-heavyweight-t-shirt` | - | "Lane Seven Apparel LS15001 Unisex Heavyweight T-Shirt" |
| Tultex | "Tultex 245 Fine Jersey Raglan T-Shirt" | "Unisex Fine Jersey Raglan T-Shirt" `/tultex/245-...` | `/tultex/t-shirts/18406-tultex-0245tc-unisex-fine-jersey-raglan-t-shirt` | "Unisex Fine Jersey Raglan Tee" sku 0245TC | "Tultex 0245TC Unisex Fine Jersey Raglan Tee" |

### Styles
- **Shaka Wear:** 19 codes. Youth: `youth_styles` = SHSSY, SHRAGY. `include: [raglan]` ("SHRAGY Youth 6 oz., 3/4-Sleeve Raglan" mein tee nahi). Skip: MCS / SHGDC (crop), GMT (muscle), SHTANK.
- **Shaka SHMHSS (Blankstyle):** tall sizes isi product ki table mein hain ("S,M,L,XL,L TALL", "3XL TALL,4XL TALL"). Koi alag tall style code nahi, isliye style SHMHSS hi aur size LT / XLT / 2XLT / 3XLT. `expand_sizes` ab comma list samajhta hai. 4XLT, 5XLT, 7XL scope se bahar (skip). BA / SS pe SHMHSS ke tall sizes nahi.
- **Smart Blanks:** 14 codes. Youth: `youth_styles` = 3502. Skip: 4003 (crop), T100 (tank).
- **Lane Seven:** 6 codes. Skip: LS86000GD (women's cropped).
- **Tultex:** 33 codes. Youth: `youth_styles` = 235, 265, 295 (Ninja pe plain XS-XL), 245Y (Y rule). Women's (213, 214, 214LS, 216, 240, 243, 244, 253, 516, 542, 602W), long sleeve (202LS, 242, 291, 591), CVC (602CVC) alag. `include: [v neck]` (Jiffy "Women's Slim Fit Fine Jersey V-Neck"). Skip: S105, 190, S190 (tank), 260 (hooded), 320, 320Y, 331, 340 (fleece), 400, 401 (polo).

### Colours
- True black/white: "Black", "White" (BLACK / WHITE bhi) sab brands pe. Tultex 254: "Solid Black Tri Blend" (Ninja, Blankstyle) aur "Solid Black Triblend" (SS). Tultex 602CVC Jiffy: "Solid Black", "Solid White". Naya alias sirf `solid black tri blend` (solid_rule pehle se pakadta tha, list mein likh diya).
- near_colors (match NAHI): Lane Seven "Cloud Black", "Vintage Black"; Tultex "Vintage White", "Washed Black" (T1900), "Heather Black", "Black Heather", two-tone "Black/ White", "White/ Black", "Vintage White/ Black"; Smart Blanks "Washed Black" (VT400), "Mineral Black" (MT600), "Shadow Black" (RT800), "Ash Black *pigment Dye", "Mineral Black * Pigment Dye" (UH77).
- **Doubt:** Lane Seven LST002 (vintage tee) BA / SS pe "Black" naam se hai, Blankstyle pe "Vintage Black". BA / SS ka "Black" match hoga. Run ke baad dekhna ki ye real black hai ya wash.

### Brand listing pe bharosa (`from_listing`)
Blankstyle Tultex listing pe "0254TC 254 / Men's Tri Blend Tee" (`/0254tc-254-mens-tri-blend-tee`) ke title / URL mein "Tultex" nahi hai. Ab jab product us brand ke apne `brand_url` listing se aaye (`RUN["from_listing"]`, `items_for` / Ninja `products_for` set karte hain) aur text mein koi brand naam na ho, to brand listing se maana jaata hai. Style number phir bhi usi brand ki table mein hona chahiye (warna unmatched). Text mein dusre brand ka naam ho to bharosa nahi (apna alias na mile to unmatched). `product_urls` (testing) pe purana strict rule.

### ShirtSpace Tultex 202: White missing (empty price table)
- Live check: T202 default page = Black selected, 3 table rows. `?variant_id=648109` = **White selected (mapping sahi)**, par Bulk Pricing table ka sirf header aata hai: server "Calculating bulk pricing..." placeholder aur khaali table bhejta hai, White ke prices browser JS bharta hai. Do baar fetch kiya, dono baar khaali. Black `?variant_id=648155` pe rows aati hain. Size grid mein bhi White prices nahi (loading dots).
- Page data mein sirf "whites start at $3.28" (minimum) hai, size-wise price nahi. Isliye White rows nahi banaye (andaze ka price nahi).
- robots.txt `Allow: /api/bulk_product_price` deta hai, par page ka JS ye endpoint seedha call nahi karta (24 static chunks dekhe). Format pata nahi, isliye use nahi kiya.
- Fix: `shirtspace.empty_price_table()`. Jis colour ki table khaali ho uska issue log hota hai: "<url>: White ka price table page HTML mein khaali hai ...". Pehle ye chupke se drop hota tha.
- Latest snapshot (2026-12-18 17:03) mein ek hi colour wale styles: **202** (Black only) = yahi bug; **254** (Black only) = asli, sirf "Solid Black Triblend" hai, White nahi. 502 dono colours, par kam sizes (White XS, Black XS-L) = asli, live table mein bhi itne hi.

## Phase 10 — Fruit of the Loom, LAT

Scope Phase 9 jaisa: har brand ke t-shirts, sirf White/Black. Tank, hoodie, sweatshirt, fleece, polo, crop, bodysuit / onesie, dress / cover-up skip. Pages live dekhe (bot UA, ek-ek request, 4-6 s delay, robots.txt ke allowed paths; koi 403/406/429 nahi, koi login nahi, koi "Low Price" / login tier nahi mila). **Pipeline runs aur `pytest` abhi baaki** (venv Python deny). Rows / unmatched run ke baad `summary: brand=...` se bharne hain.

### brand_urls (har site ke apne brand / All Brands page se)
| brand | site | brand_url | live listing | notes |
|---|---|---|---|---|
| Fruit of the Loom | Ninja | not listed | - | `/collections/blank-apparel-brands` pe link nahi (sirf meta text mein naam); sitemap ke 525 collections mein bhi nahi |
| Fruit of the Loom | Blank Apparel | not listed | - | `/t-shirts` brand filter mein nahi; `sitemap/brands.xml` ke 1,278 URLs mein nahi (sirf marketing text mein naam) |
| Fruit of the Loom | ShirtSpace | `/fruit-of-the-loom/t-shirts` | **0 products** | `/brands` pe brand hai; ItemList khaali, `noindex`. Brand page pe ek link `.../2228-fruit-of-the-loom-3931-adult-hd-cotton-t-shirt` hai par wo isi khaali listing pe redirect hota hai. Config mein hai: abhi status `not_found`, stock aaye to apne aap uthega |
| Fruit of the Loom | Jiffy | `/brands/fruit-of-the-loom/t-shirts` | **0 products** | All Brands pe hai; page "0 results", koi product URL nahi. Config mein hai (`not_found`) |
| Fruit of the Loom | Blankstyle | `/fruit-of-the-loom-t-shirts` (brand page `/fruit-loom`) | 1 product | sirf 4930 (long sleeve). Brand page pe bhi wahi ek |
| LAT | Ninja | `/collections/lat-shirts` | 17 | `/collections/lat` mein 26 (9 fleece / sweatshirt zyada). lat-shirts mein 2 tank + 1 dress bhi (title se skip) |
| LAT | Blank Apparel | `/t-shirts/l-a-t-apparel` | 17, 1 page | title mein brand nahi, URL path mein `l-a-t-apparel` |
| LAT | ShirtSpace | `/lat/t-shirts` | 29, 2 pages (20 + 9) | `/brands` pe `/lat` (aur alag brand `/platinum`) |
| LAT | Jiffy | `/brands/lat/t-shirts` | 30, 1 page | All Brands pe hai |
| LAT | Blankstyle | not listed | - | `/shop-brand` ke 256 brand links mein nahi (sirf "Flat Bill Hats") |

20 mein se 10 combos nahi; 2 combos (ShirtSpace + Jiffy Fruit of the Loom) brand page ke saath hain par 0 products. Live data wale combos: LAT x 4 sites, Fruit of the Loom x Blankstyle.

### Brand aliases (settings `target.brands`)
| brand | aliases (kahin bhi) | word_aliases (sirf poora shabd) | site pe kaise likha |
|---|---|---|---|
| Fruit of the Loom | `fruit of the loom`, `fruit-of-the-loom`, `fruit loom`, `fruit-loom`, `fruitoftheloom` | `fotl` | Blankstyle title "Fruit of the Loom Heavy Cotton HD ...", URL `/4930-fruit-loom-heavy-cotton-...`; ShirtSpace `/fruit-of-the-loom/...` |
| LAT | (koi nahi) | `lat`, `l-a-t` | Ninja "LAT 6901 Men's Fine Jersey T-Shirt"; ShirtSpace `/lat/t-shirts/2370-lat-6901-...`; Blank Apparel `/l-a-t-apparel/6901-fine-jersey-t-shirt`; Jiffy `/lat-6901.html` |

Akela `fruit` alias nahi. `lat` sirf poora shabd hai (code: `normalize.has_brand_alias`): `flat`, `platinum`, `latte`, `plate`, `slate`, `latitude` nahi pakadte (tests mein). Purane brands ke saare saved listings (Ninja / BA / ShirtSpace / Jiffy / Blankstyle ke saare Phase 1-9 fixtures) pe dono naye brand match nahi hote (`test_no_old_brand_fixture_matches_new_brands`). Phase 9 ke test se "LAT 6901 Ladies ..." wali line hata di (LAT ab asli brand hai; wahi check ab test_phase10 mein).

### Style rules aur merge proof
Koi `strip_prefix` / `strip_suffix` NAHI. LAT ke saare codes `LAT:` table mein alag-alag likhe hain, kyunki ShirtSpace pe `L3508` aur `3508` (aur `L6901ECO` aur `6901ECO`) alag products hain: "l" prefix ya "j1" suffix ek saath hatane se do products ek style ban jaate.

| spelling (alias) | style_no | Ninja | Blank Apparel | ShirtSpace | Jiffy | proof |
|---|---|---|---|---|---|---|
| `3520j1` | 3520 | "LAT 3520 Relaxed Crew Tee" | "Relaxed Crew T-Shirt" | `lat-3520-unisex-boxy-jersey-t-shirt` | "Relaxed Crew Tee" sku `3520J1` | SS Aliases "LA3520, 3520J1" |
| `3518j1` | 3518 | "LAT 3518 Women's Boxy Tee" | "Women's Boxy T-Shirt" | `lat-3518-womens-boxy-jersey-t-shirt` | "Women's Boxy T-Shirt" sku `3518J1` | SS Aliases "LA3518, 3518J1" |
| `l3502`, `3502la` | 3502 | "LAT 3502 Women's Relaxed Vintage Wash Tee" | "Women's Relaxed Vintage Wash T-Shirt" | `lat-l3502-womens-vintage-wash-t-shirt` | "Women's Relaxed Vintage Wash T-Shirt" sku `3502LA` | SS Aliases "3502" |
| `l3519` | 3519 | - | - | `lat-l3519-womens-hi-lo-tee` | "Women's Hi-Lo Tee" sku `3519` | SS Aliases "3519" |
| `lat6906` | 6906 | - | "Unisex Heavyweight Tee" (`6906-unisex-heavyweight-tee`) | `lat-lat6906-unisex-luxury-heavy-tee` | - | SS Aliases "6906" |
| `l3508`, `3508j1` | L3508 | - | - | `lat-l3508-ladies-relaxed-long-sleeve` | "Women's Relaxed Fine Jersey Long Sleeve Tee" sku `3508J1` | titles dono "Relaxed ... Long Sleeve" (**doubt neeche**) |
| `la3530` | LA3530 | - | - | `lat-la3530-ladies-baseball-tee` (Aliases "3530") | "Women's Baseball T-Shirt" sku `LA3530` | dono sites pe same spelling |
| `6901eco` | 6901ECO | - | - | `lat-6901eco-unisex-eco-tee` | "Unisex Eco Tee" sku `6901ECO` | dono sites pe same spelling |

Alias ke bina (har site pe same spelling): 6901 ("LAT 6901 Men's Fine Jersey T-Shirt" / "Fine Jersey T-Shirt" / `lat-6901-unisex-fine-jersey-t-shirt` / "Unisex Fine Jersey T-Shirt"), 6101, 6201, 6902, 6904, 6918, 6930, 6937, 3516, 3507, 3537, 3616, 6137 aur baaki. Sirf ek site pe dikhne wale codes (Jiffy 3816 / 3817 / 3830 / 3832 / 3833 / 3837 / LA6911, ShirtSpace 3534 / 6934 / 6130 / 3508) apni spelling mein.

Fruit of the Loom: koi rule nahi. Sirf 2 codes jo asli URL / title mein dikhe: **4930** (Blankstyle "Fruit of the Loom Heavy Cotton HD Long Sleeve T-shirt") aur **3931** (ShirtSpace URL `.../fruit-of-the-loom-3931-adult-hd-cotton-t-shirt`, page ab khaali). Aapka example 3930R kisi live page pe nahi mila, isliye add nahi kiya. 2+ sites pe ek hi style alag likha hua nahi mila (Ninja / BA pe brand hi nahi, ShirtSpace / Jiffy pe 0 products).

**Doubts (run ke baad dekhna):**
- ShirtSpace `L3508` ka Aliases "3508" hai aur `L6901ECO` ka "6901ECO", par wahi site alag product `3508` ("fine jersey long sleeve", Aliases khaali) aur `6901ECO` ("eco tee", Aliases khaali) bhi bechti hai. Merge karne se ek hi site ke do products ek style bante (rows takrate), isliye `L3508`, `3508`, `L6901ECO`, `6901ECO` alag rakhe. Jiffy `3508J1` ko title ("Relaxed") ke hisaab se `L3508` mein rakha.
- `LA3530`: ShirtSpace Aliases "3530", par kisi title / URL mein plain 3530 nahi mila.

### Styles
- **Youth** (`youth_styles`, sizes plain XS-XL): 6101, 6102, 6130, 6137, 6201, 2616 (girls). Women's / curvy / long sleeve / baseball sab apne alag style_no.
- **Skip (title ke exclude words)**: 3522 (dress / cover-up, chaaron sites pe), 6917 (hooded), 3525 + Ninja ke 9 fleece / sweatshirt, 2692 / 3592 (tank). Naye shared exclude words: `bodysuit`, `onesie`, `creeper`, `romper`, `dress`, `cover up` (purane saved fixtures mein ye shabd nahi, isliye purane brands pe asar nahi).
- 3518: Ninja / BA / ShirtSpace pe sirf "Blended" aur leopard / reptile colours, sach ka Black / White nahi -> us style ke rows nahi bante (adapter issue likhta hai).

### Colours
- **Sach ka Black / White**: "Black", "White" (Ninja pe "BLACK" / "WHITE"). Fruit of the Loom 4930: "Black", "White". Naya alias koi nahi joda.
- **near_colors (match NAHI)**: "Washed Black", "Washed Jet Black", "Washed White" (vintage wash 3502 / 6902), "Blended Black", "Blended White" (6901 pe Black ke saath alag colour), "Black Leopard", "Black Reptile", "White Reptile", "Bamboo / Bermuda / Cardinal / Ice / Sangria / Surf / Wisteria Blackout", two-tone "BLACK/ WHITE", "VN HTHR/ BLD WHT" jaise team colours, Fruit of the Loom "Black Heather".

## Phase 11 — Champion, AllPro, Augusta Sportswear, ComfortWash by Hanes, Independent Trading Co.
Scope Phase 9/10 jaisa: sirf t-shirts, sirf White/Black, purane brands dobara nahi. Pages live dekhe (ek-ek request, 4-7 s delay, robots.txt ke allowed paths; koi login nahi, koi login-hidden tier nahi mila). **Pipeline runs aur `pytest` abhi baaki** (venv Python deny): rows / unmatched run ke baad `summary: brand=...` se bharne hain.
Research note: Blank Apparel (406) aur Jiffy (403) ne meri pehli requests pe mana kiya, kyunki mere client ne `Accept` header nahi bheja tha. Scraper ke httpx jaisa `Accept: */*` lagane ke baad dono 200 dene lage; uske baad koi 403/406/429 nahi aaya. Jiffy `?page=2` pe 202 + khaali body mila (ek baar, dobara nahi try kiya).
### brand_urls (har site ke apne brand / All Brands page se, koi URL guess nahi)
| brand | Ninja | Blank Apparel | ShirtSpace | Jiffy | Blankstyle |
|---|---|---|---|---|---|
| Champion | `/collections/champion` (**0 products**, collection hai par khaali) | `/t-shirts/champion` (13) | `/champion/t-shirts` (11) | `/brands/champion/all-products` (22, t-shirts link nahi) | `/champion-clothing-t-shirts` (9) |
| AllPro | `/collections/allpro` (19) | `/t-shirts/allpro` (6) | `/allpro/t-shirts` (7) | `/brands/allpro/all-products` (30, t-shirts link nahi) | `/allpro-t-shirts` (8) |
| Augusta Sportswear | `/collections/augusta-sportswear` (27) | `/t-shirts/augusta-sportswear` (13, 7 jerseys) | `/augusta-sportswear/t-shirts` (6) | `/brands/augusta-sportswear/t-shirts` (11) | `/augusta-sportswear-t-shirts` (12) |
| ComfortWash by Hanes | `/collections/comfortwash-by-hanes` (11) | `/t-shirts/comfortwash-by-hanes` (6) | `/comfortwash-by-hanes/t-shirts` (6) | **not listed** | `/comfort-wash-t-shirts` (5) |
| Independent Trading Co. | `/collections/independent-trading-co` (65, 1 t-shirt) | `/t-shirts/independent-trading` (4) | `/independent-trading-co/t-shirts` (1) | `/brands/independent-trading/all-products` (page 1 of 2) | `/independent-trading-co` (brand page, 3 pages) |
Kahan se mila: Ninja `/collections/blank-apparel-brands` ke links; Blank Apparel `sitemap/brands.xml`; ShirtSpace `/brands` -> brand page -> "<Brand> T-Shirts" link; Jiffy `/blank-apparel` (All Brands) -> brand page links; Blankstyle `/shop-brand` -> brand page links.
25 mein se **1 combo not listed**: ComfortWash x Jiffy (All Brands pe nahi; `jiffy.com/brands/hanes/t-shirts` pe koi GDH nahi mila). Champion x Ninja ka link hai par collection khaali (0 products, `not_found` status; stock aaye to apne aap uthega, FOTL jaisa).
Jiffy AllPro / Champion / Independent: brand page pe sirf `all-products` link hai (t-shirts category link nahi), isliye wahi brand page; hoodies / jackets / pants title se skip (kuch fetch nahi hota). Blankstyle Independent: brand page pe t-shirts link nahi, brand page hi (3 pages, ~65 hoodies / jackets title se skip). Jiffy Independent ka page 2 nahi dekha (202 khaali): IND50TEE wahan **unverified**.
### S&S style list (target) aur har site pe kya mila
Target = S&S Excel mein Active + sach ka Black/White + t-shirt wale styles (DB mein COMP009 / COMP010 ke saath): AllPro 48000, 48000L, 48000Y, 48400, 48400T, 48400Y; Augusta 1790, 2600, 3065, 788, 790, 791; Champion CC8C, CH1000, CH1081, CH1751, CHP130, CHP160, T105, T425; ComfortWash GDH100, GDH150, GDH175, GDH200, GDH250; Independent IND50TEE, PRM180LST, PRM180PT.
| brand | Ninja | Blank Apparel | ShirtSpace | Jiffy | Blankstyle |
|---|---|---|---|---|---|
| AllPro (6) | 5, kam: 48400T | 6 | 6 | 5, kam: 48400T | 6 |
| Augusta (6) | 4 (790, 788, 1790, 791), kam: 3065, 2600 | 5, kam: 2600 | 3 (1790, 3065, 791), kam: 788, 790, 2600 | 4 (1790, 788, 790, 791), kam: 3065, 2600 | 4 (1790, 791, 790, 3065), kam: 788, 2600 |
| Champion (8) | 0 (collection khaali) | 8 | 8 | 6, kam: CHP130, CHP160 | 6, kam: CC8C, CH1751 |
| ComfortWash (5) | 5 | 5 | 5 | not listed | 4, kam: GDH200 |
| Independent (3) | 1 (PRM180PT), kam: IND50TEE, PRM180LST | 2 (PRM180LST, PRM180PT), kam: IND50TEE | 1 (PRM180PT), kam: IND50TEE, PRM180LST | 2 (PRM180LST, PRM180PT), IND50TEE unverified | 3 |
Augusta 2600 (Hyperform compression raglan) kisi site pe nahi mila. Blankstyle Augusta 788 brand page `/augusta-sportswear` pe hai par "T-Shirts" category listing mein nahi (listing hi chuni gayi).
Sirf-site styles (S&S B/W list mein nahi, isliye comparison nahi): Augusta 710 / 3067 (S&S pe active par B/W nahi), 789, 1788, 2790 (unmatched), Champion CD100D (dip dye), ComfortWash GDH11B (unmatched, neeche).
### Style spellings (alias) — ek example har site se
| spelling | style_no (S&S) | Ninja | Blank Apparel | ShirtSpace | Jiffy | Blankstyle | proof |
|---|---|---|---|---|---|---|---|
| `cpch1000` | CH1000 | "Champion CH1000 ..." | `.../champion/ch1000-unisex-jersey-t-shirt` | `champion-cpch1000-unisex-jersey-t-shirt` | "Unisex Jersey Short Sleeve Tee CH1000" | "Champion Clothing CH1000 Unisex Jersey T-Shirt" | ShirtSpace Aliases "CH1000" |
| `cpch1081` | CH1081 | - | `.../ch1081-youth-jersey-t-shirt` | `champion-cpch1081-youth-jersey-short-sleeve-tee` | "Youth Jersey Short Sleeve Tee CH1081" | "Champion Clothing CH1081 ..." | ShirtSpace Aliases "CH1081" |
| `cpch1751` | CH1751 | - | `.../ch1751-youth-long-sleeve-t-shirt` | `champion-cpch1751-youth-long-sleeve-t-shirt` | "Youth Long Sleeve Tee CH1751" | - | ShirtSpace Aliases khaali; "cpch" pattern (1000 / 1081 jaisa) + S&S title "Youth Long Sleeve T-Shirt" |
| `t1397` | T137 | - | `.../t137-three-quarter-raglan-sleeve-baseball-t-shirt` | `champion-t1397-unisex-raglan-sleeve-baseball-t-shirt` | "Unisex Raglan T-Shirt T1397" | title "Champion T137 Raglan Baseball Tee", sku T1397 | ShirtSpace Aliases "T137"; Blankstyle title + sku ek hi page pe |
| `t525c` | T425 | - | `.../t425-6oz-t-shirt` | `champion-t425-unisex-classic-t-shirt` | "Unisex Short-Sleeve T-Shirt T525C" | "T425 Champion Adult Short-Sleeve T-Shirt T525C" | ShirtSpace Aliases "T525C"; Blankstyle title + sku |
| `ag3065`, `3065ag` | 3065 | - | `.../3065-triblend-short-sleeve-t-shirt` | `augusta-sportswear-3065-tri-blend-tee` | - | "Augusta Sportswear 3065 Triblend ..." | ShirtSpace Aliases "AG3065, 3065AG" (settings strip_prefix / strip_suffix `ag`) |
Alias ke bina (har site pe same spelling): AllPro 48000 / 48000L / 48000Y / 48400 / 48400T / 48400Y; Augusta 790, 791, 1790, 788, 710; Champion CC8C, CHP130, CHP160, T105, CD100D; ComfortWash GDH100 / 150 / 175 / 200 / 250; Independent PRM180PT, PRM180LST, IND50TEE. Koi prefix / suffix rule nahi (sirf Augusta `ag`).
### Brand aliases (settings `target.brands`)
| brand | aliases (kahin bhi) | word_aliases (sirf poora shabd) | site pe kaise likha |
|---|---|---|---|
| ComfortWash by Hanes | `comfortwash` | `comfort wash`, `comfort-wash` | Ninja / BA / ShirtSpace "ComfortWash by Hanes GDH100"; Blankstyle "Comfort Wash GDH100" |
| AllPro | - | `allpro`, `all-pro` | Ninja "AllPro 48000"; Blankstyle "Allpro 48000Y"; Jiffy / BA sirf URL (`allpro-48000.html`, `/allpro/`) |
| Augusta Sportswear | `augusta sportswear`, `augusta-sportswear`, `augustasportswear` | `augusta` | Ninja "Augusta Sportswear 790"; Blankstyle "Augusta 790 Mens ..."; Jiffy URL `augusta-790.html` |
| Champion | `champion` | - | "Champion CH1000"; Blankstyle "Champion Clothing CH1000"; Jiffy URL `champion-CH1000.html` |
| Independent Trading Co. | `independent trading`, `independent-trading`, `independenttrading` | - | Ninja "Independent Trading Co. PRM180PT"; Jiffy URL `independenttrading-PRM180PT.html` |
`comfort wash` / `augusta` / `allpro` sirf poora shabd: "Comfort Washed", "Augustan", "Allprofit", "All Products" nahi pakadte. ComfortWash settings mein Hanes se PEHLE hai (match_brand pehla match uthata hai). Purane saare saved listings pe naye brands match nahi hote (`test_no_old_brand_fixture_matches_new_brands`).
### ComfortWash vs Hanes (GDH hamesha ComfortWash)
- Competitor sites aksar GDH ko Hanes ke neeche dikhati hain (Blankstyle Hanes listing mein GDH250). Ab: Hanes run mein GDH style mile to style ComfortWash ki table se aata hai (`gdh250` Hanes table se hata di) aur DB brand `ComfortWash by Hanes` banta hai (`pipeline.run_brand` -> `item.brand`; code `normalize.brand_for_style`).
- S&S import: style code `GDH...` ho to brand hamesha `ComfortWash by Hanes` (S&S file mein Hanes ke neeche aaye tab bhi).
- DB mein pehle se Hanes ke naam se saved GDH rows: `relabel_gdh_to_comfortwash.sql` (pehle count queries, collision check, phir transaction mein UPDATE). Maine kuch chalaya nahi.
### Styles
- **Skip (settings brand `exclude`, title words)**: Augusta `jersey`, `baseball`, `football`, `pullover`, `zip` (7 jerseys BA pe, Ninja / Jiffy / Blankstyle jerseys, 2785 quarter-zip); Independent `terry`, `crew`, `flannel`, `pullover`, `zip` (SS1000C terry crew, EXP50F flannel); Champion `mesh`, `practice` (SM1000, SML260). Ye words sirf us brand ke liye: Champion "Jersey T-Shirt" (CH1000) normal t-shirt hai.
- Pehle se global exclude: hoodie / hooded (AllPro 48510, 48510Y, ComfortWash GDH280, Independent SS150J), tank (GDH300), crop (Champion T453W), sweatshirt / fleece / jacket / polo / shorts.
- **Youth** (sizes plain XS-XL -> YXS-YXL): AllPro 48000Y, 48400Y (code mein Y); Champion CH1081, CH1751; ComfortWash GDH175; Augusta 791 (+ 711, 2901) `youth_styles`. Tall: AllPro 48400T.
- **XXS**: valid size (S&S Augusta / Shaka / Independent).
- ComfortWash GDH11B (botanical dyed, unisex) table mein NAHI: code "11B" `norm_size` ke youth rule (digits + B) se youth ban jaata. Teen sites pe mila (BA, ShirtSpace, Blankstyle): unmatched list mein aayega.
### Colours
- **Sach ka Black / White**: sab 5 brands: "Black", "White" (S&S Excel + live pages). Naya alias koi nahi joda.
- **near_colors (match NAHI)**: Augusta "Black Heather", "Black/ Gold", "Black/ Grey Heather", "Athletic Heather/ Black", "Grey Heather/ Black", "Carbon Heather/ White", "Grey Heather/ White", "White/ Black", "White/ Navy" jaise team colours; Champion "Black Ombre", "White/ Black" ...; Independent "Pigment Black" (PRM180PT), "Black Camo".

## ShirtSpace khaali price table: Playwright fallback
Kuch ShirtSpace colour pages (Tultex T202 White, saare LAT, Augusta 1790 / 791) pe Bulk Pricing table server se khaali aati hai, prices browser JS bharta hai. Pehle: issue log, rows nahi. Ab (settings COMP003 `render_empty_tables: true`): sirf **us ek khaali colour page** ke liye Playwright (`BROWSER_CHANNEL` env), table bharne tak max 15 s ruko (`render_wait_seconds`), phir rendered HTML usi `parse_price_table` se parse. Normal pages pe browser nahi khulta.
- Politeness: ek page ek waqt, crawl delay (client.delay), robots.txt (`client.allowed`), 403 / 406 / 429 pe turant `Blocked` (site STOP, run rollback), login / click / add-to-cart nahi, images / fonts nahi load hote.
- Cap `render_cap: 50` pages **per run** (har brand ka alag run). Run ke issues mein ek line: `ShirtSpace Playwright fallback: N pages render kiye (cap 50), X mein table bhari, Y ab bhi khaali`.
- Playwright na ho / browser start na ho / timeout: purana behaviour (har khaali colour ke liye "khaali hai" issue, rows nahi) + ek issue line wajah ke saath.
- LAT ke ~29 products x 2 colours = ~58 khaali pages: cap 50 se kuch bachenge (summary mein "ab bhi khaali"). `render_cap` badha ke dobara chalao, ya wahi command phir chalao.
- Test fixture `shirtspace_t202_white_rendered.html` asli khaali White page + asli tbody se jodi gayi (browser tests mein nahi chalta, is session mein bhi nahi chala).

### Update: ShirtSpace bulk table = cart ke baad (Playwright fallback BAND)
`debug_shirtspace_render.py` se saaf hua: LAT / Augusta 1790 / 791 / Tultex T202 White pe Bulk Pricing table sirf quantity submit (add-to-cart) ke baad bharti hai; Playwright ne 10 pages render kiye, 0 tables bhari. Cart hum kabhi nahi karte, isliye in pages ke bulk tiers **out of scope**.
- `render_empty_tables: false` (Renderer code maujood, band).
- Khaali table + size boxes mile to: har size box ke upar ka public qty-1 price (`size__price`, server HTML mein) save, **tier rows nahi**. Server HTML mein pehle skeleton boxes aate hain jinke price span khaali hote hain: khaali / "$" ke bina size SKIP; "whites start at" / "Retails for" kabhi nahi. Test fixture: LAT 6901 Black (`shirtspace_lat6901_black_rendered.html` = debug/ss.html ka hissa, `..._raw.html` = server HTML ka hissa).
- Summary head mein `bulk_needs_cart=N` (login_tiers_hidden jaisa; product ginti mein ek baar) + har product ke liye ek issue line: `<url>: bulk tiers only after add-to-cart; saved qty-1 only`.
- Khaali table aur size prices bhi nahi: purana "khaali hai" issue, rows nahi.

## Jiffy bulk tiers: REVERT (correction)

- Jiffy ke 'Bulk Buyers' cart-value tiers ab SAVE nahi hote (upar ke tier / TIER_ONLY_FROM_VARIANT notes purane hain). Jiffy rows sirf qty 1.
- Wajah: discount poore cart value pe lagta hai (~1-2%, checkout pe) aur per-item price table se nahi nikalta (cart test: $2,312 cart -> White XL 2.79 -> 2.75, Black XL 2.99 -> 2.93).
- Table parse sirf info ke liye: run summary mein jiffy_cart_discount_table=1.
- Order page aur bulk page ke legend mein note: Jiffy whole-cart discount included nahi.

## Jiffy qty-1 + bulk tiers: naya rule (exact / estimate)

- Policy (jiffy.com/shipping): cart total pe % discount, har product ka apna cap. Product page ki 'Cart above' table + savings box (MSRP row = column base) se qty-1 aur S-XL tiers nikalte hain. Koi cart / login / extra request nahi.
- Page discounted ho (page_S < base - 0.01): factor = base_white / page_S_white (White page ho to), warna column base / page_S. White S-XL (page == page_S) qty-1 = base EXACT; baaki sizes/colors round(page * factor, 2) ESTIMATE.
- Tiers sirf S-XL: min_qty = ceil(cart_min / qty1). qty1 == base to table price EXACT, warna round(qty1 * tier / base, 2) ESTIMATE. 2XL+ pe tiers nahi.
- DB: competitor_price_history.is_estimate (nullable boolean, default false); init_db purani SQLite/Postgres table pe ALTER karta hai. API: /matrix rows[].estimates, /api/order-compare prices[].estimate. UI + Excel: estimate pe '~'.
- Savings box (base) ke bina page (purane saved fixtures) pe tiers nahi bante, sirf qty-1 (exact).
- Pichla 'tiers SAVE NAHI' correction ab is rule se replace hai.

## Order page: cart-value tier poore order se

- settings.yaml: tier_basis = cart_value (Ninja, ShirtSpace, Jiffy, Blankstyle) / quantity (Blank Apparel); S&S koi tier_basis nahi (per-line).
- /api/order-compare: cart_value = sum(line qty x qty-1 price); tier = saved cart_min thresholds mein highest <= cart_value; har line pe wahi tier (us line ka us tier pe price na ho to qty-1). Response mein prices[].cart_tier aur top-level cart {seller: {value, tier}} (naye fields).
- DB: competitor_price_history.cart_min NUMERIC(12,2) NULL (init_db purani SQLite/Postgres table pe ALTER). Purani rows (cart_min NULL) pe per-line quantity logic pehle jaisa; naye cart_min ke liye ek baar re-scrape chahiye.
- UI: seller header ke neeche 'Cart tier: $150+'.

## Ninja cart tiers: exact / estimate (Jiffy jaisa)

- Policy: 'Volume discounts up to 50% off, orders $99+' + 'Buy More Save More' table (White / Colors, sizes S - XL). Base = column ka 'Starting at' price (page pe na mile to column ka pehla tier price).
- Shared helper base.cart_tiers (Jiffy bhi): min_qty = ceil(cart_min / qty1); qty1 == base (+-0.01) to table price EXACT, warna round(qty1 * tier / base, 2) ESTIMATE (is_estimate). 'Sirf from-variant' rule hata; S-XL ke saare sizes. 2XL+ pe tiers nahi.
- Monotonic guard (Ninja): jo tier price pichle saved tier / qty1 se >= ho skip. Summary: ninja_tiers_exact / ninja_tiers_estimate / ninja_tiers_skipped_nonmonotonic.
- cart_min save hota hai, order page pe tier poore cart se (cart_value seller).

## Ninja correction: tier sirf base-price size ko, line value se

- Cart evidence (G500 White S x50 + XL x50 + 2XL x50, cart $517): S 2.59 -> 2.58, XL 2.65 / 2XL 5.11 koi discount nahi; tier us LINE ki value (qty x qty1) se, cart total se nahi (S line $129.50 -> $99 tier, $500 tier nahi).
- shopify.add_cart_tiers: sirf EXACT size (qty1 == base +-0.01) ko tiers (monotonic guard rehta hai); estimate tiers band, baaki S-XL + 2XL+ sirf qty1. ninja_tiers_estimate ab hamesha 0.
- settings.yaml: Ninja (COMP001) tier_basis: line_value (per-line min_qty = ceil(cart_min / qty1)); Jiffy / ShirtSpace / Blankstyle cart_value; Blank Apparel quantity. Pichla 'Ninja cart_value' / estimate section isse replace.

## Blankstyle: sale price + whole-cart tier (cart evidence 2026-12-28)

- G5000 White M x50 + XL x1 -> dono 3.16 -> 3.00 (whole-cart $100+ tier, sab sizes); XL x50 -> 3.00; M x10 + L x10 ($63.20) -> 3.16; Black M x1 -> 1.90 (sale, struck 3.16), bulk nahi. $9.95 = shipping per warehouse shipment (free on PrimeBlanks over $69), unit price mein nahi.
- blankstyle.py: Base cell mein struck price + current price ho to qty1 = min(regular, sale), tiers min(tier, sale); summary blankstyle_sale_prices=N. tier_basis cart_value hi. 'Login for Pricing' / 'Low Price' rule wahi.
- Dhyan: saved fixtures (blankstyle_page.html) mein struck-price markup nahi hai; wahan $1.90 sirf Sample column hai (ignore). Live Black page ka HTML save karke sale markup (<s>/<del>/line-through class) confirm karna hai.

## Phase 12: nayi categories (Hoodies, Sweatshirts, Long Sleeve, Tank Tops)

- settings.yaml target.categories: [T-Shirt, Hoodies, Sweatshirts, Long Sleeve, Tank Tops]. DB: competitor_price_history.category TEXT NULL (init_db ALTER SQLite + Postgres; purani rows UPDATE -> 'T-Shirt', sirf column add hone par). uq_snapshot wahi (ek style = ek category); latest snapshot ab (competitor, brand, COALESCE(category,'T-Shirt')) ke hisaab se, taaki `--category Hoodies` run T-shirt snapshot na chhupaye.
- normalize.classify_category(title, url, collection) -> (category, reason): skip = polo, pants / sweatpants / joggers / shorts, jackets / anorak, 1/4-zip, dresses, hats, blankets, masks, hooded T-shirt (reason log). Long-sleeve tees ab 'Long Sleeve' (purani T-Shirt rows next scrape tak T-Shirt label pe).
- base.classify: RUN['categories'] (pipeline deti hai; None = purana flow). T-Shirt / Long Sleeve pe purana is_tshirt filter + brand include / exclude + exclude_styles; baaki categories pe nahi. Style alias na ho to unmatched (guess nahi), summary mein `categories=T-Shirt:N,Hoodies:N,...`.
- Site URLs: Jiffy all-products + Ninja collection (/products.json) mein sab categories already aati hain (classifier filter). Blank Apparel (/t-shirts/gildan), ShirtSpace (/gildan/t-shirts), Blankstyle (/gildan-t-shirts) sirf t-shirt category pages hain: category collection URLs verify nahi ho sake (site fetch block), isliye settings mein `category_urls: {Hoodies: {Gildan: <url>}}` hook diya (extra_urls, brand_url ke saath crawl); URLs khali, guess nahi.
- Naye aliases (pakke): Gildan 18500 / G185 / 18500B, 18000 / G180 / 18000B, 18600 / G186 / 18600B, SF000, 64200 / G642, 2200 / G220.
- S&S import: --category (default saari), category = classify_category(Name, Styles sheet Category); T-Shirt / Long Sleeve pe sheet 'T-Shirts...' + is_tshirt bhi. import_file default (tests) purana (T-Shirt + Long Sleeve).
- UI: order page item-wise Category dropdown (5) -> brand / style list /api/catalog?category=; bulk page Category dropdown (Brand se pehle), CSV mein Category. export_excel.py: latest per category + Raw Data mein category column.

## Phase 12: category URL templates

- settings.yaml per site: `brand_slug_re` (brand_url se slug, group 1) + `category_urls.template` ({brand} = slug); per-brand override `category_urls.<Brand>.<Category>` (null = us brand ka page nahi). Ek URL do categories serve kare (ShirtSpace /{brand}/sweatshirts, Blank Apparel /hoodies-sweatshirts/{brand}) to ek entry, ek baar crawl; classifier har product ki category deta hai.
- ShirtSpace (verified): Hoodies + Sweatshirts /{brand}/sweatshirts, Tank Tops /{brand}/tank-tops-sleeveless-shirts, Long Sleeve brand_url se. Blank Apparel (verified): /hoodies-sweatshirts/{brand}, /long-sleeve-t-shirts/{brand}, /tank-tops/{brand}. Blankstyle (UNVERIFIED): /{brand}-hoodies, /{brand}-sweatshirts, /{brand}-tank-tops; Next Level + Independent Trading ka brand_url '-t-shirts' wala nahi, template nahi lagta (override chahiye). Jiffy / Ninja: all-products / products.json + classifier.
- 404 / 'Oh Snap' / 0 products / network error -> skip, summary `category_url_missing=N` + lines `category_url_missing: Brand/Category/URL`. Blocked (403/429) pehle jaisa run rokta hai.
- `--category X`: sirf wahi category pages; brand_url tab skip jab saari wanted categories category pages se aati hain. S&S API (ssapi) run purane T-shirt flow pe (categories S&S Excel import se).

## Phase 12 fixes: redirect, known styles, G-codes, sub-brand

- Blank Apparel Long Sleeve template ab `/{brand}/long-sleeve-t-shirts` (purana /long-sleeve-t-shirts/{brand} 302 deta tha). Category crawl redirect follow karta hai (Location header fallback) aur final URL se parse / next page.
- Known styles = config table (style_aliases values) + S&S rows (COMP009 / COMP010) ke style codes (pipeline.ss_known_styles, run start pe). S&S import ab table mein na ho to S&S ka apna code hi style save karta hai (9999 jaise) - isliye pehle S&S import chalao, phir scrapes.
- G-code: G + digits zero-pad 4 / 5 digit (G520 -> 5200, G120 -> 12000, G642L -> 64200L, G6422LCVC -> 64220LCVC, G185 -> 18500); sirf tab jab ek hi candidate known ho. Title ka code URL slug se pehle (Blankstyle g672l slug).
- Sub-brand: settings brand `other_brands` (Gildan: [Anvil]); title mein ho to skip 'other brand: Anvil'.

## Blank Apparel Long Sleeve: alag page nahi

- /gildan/long-sleeve-t-shirts aur /long-sleeve-t-shirts/gildan dono server-rendered 'Sort 0 items by / Sorry, no results' dete hain (parser ka masla nahi, page khali hai). Long sleeves /t-shirts/gildan listing mein hain (product URLs /t-shirts/long-sleeve-t-shirts/gildan/5400-..., 2400-..., 8400-...). Isliye Long Sleeve template hataya: brand_url + classifier (ShirtSpace jaisa). Agar browser mein us page pe products dikhte hain (JS se load), to page save karke bhejo.

## Category mismatch fix (long sleeves T-Shirt mein)

- Wajah: Phase 12 se pehle ki rows 'T-Shirt' backfill; S&S same export dobara import pe ON CONFLICT DO NOTHING tha, isliye category update nahi hui.
- import_ss_excel: category = classify_category(product Name) pehle; naam se pata na chale aur sheet 'T-Shirts - Long Sleeve' ho tabhi Long Sleeve (fallback). Duplicate (same export) pe ab sirf category UPDATE (price nahi).
- reclassify_categories.py (one-time, dry-run default, --apply, --ss-file): har (brand, style) ki category = product_url ka non-T-Shirt classify -> us style ki latest non-T-Shirt row category -> S&S naam; sirf category column UPDATE; Postgres pe backup reminder.
- API: ek style ek category (style_category_map: latest non-T-Shirt jeete); same competitor ke do category snapshots mein same style ho to sirf naya (latest_only).

## reclassify_categories.py: galat moves fix

- Bug: decision poore product_url path se hota tha. Blank Apparel / ShirtSpace ke category folder ('/hoodies-sweatshirts/', '/long-sleeve-t-shirts/') title nahi hain, par classifier ne 'hoodies' (plural) ko hood maana -> crewneck 18000 / 18000B / 12000 Hoodies; aur doosre runs ki row category copy hoti thi (Tultex 295).
- Ab: sirf product slug (URL ka aakhri hissa) + S&S product Name; row category copy nahi; saare sources ek category kahen tabhi move, warna CONFLICT (move nahi). Dry-run mein evidence column.
- Classifier: crew / crewneck / crew neck ho to kabhi Hoodies nahi (Sweatshirts).

## Long sleeve spellings + S&S priority

- Classifier: long sleeve / long-sleeve / longsleeve / long sleeves / lng slv / lng-slv / L/S -> Long Sleeve (title + slug). 'S M L XL' size list L/S nahi banti (slash chahiye).
- reclassify: S&S naam ek saaf category kahe aur alag kehne wale competitors sirf generic 'tee / t-shirt' slug hon (koi sleeve word nahi) to S&S jeetta hai (Tultex 214LS). 'short sleeve tee' slug ho to CONFLICT hi.

## Postgres GroupingError fix

- coalesce(category, 'T-Shirt') bind param ke saath SELECT aur GROUP BY mein do alag params banta tha (Postgres GroupingError). reclassify changes(): raw category pe GROUP BY, NULL -> T-Shirt Python mein. api.CAT ab literal_column("'T-Shirt'") (latest_snapshots mein bhi yahi masla tha). Test: postgresql dialect compile.

## Ninja / ShirtSpace block se bachav

- settings: Ninja crawl_delay 8 s, ShirtSpace 10 s, dono crawl_jitter 2 s (+-), max_requests 400 per run (saare brands milake).
- PoliteClient: 403 / 406 -> turant Blocked (retry nahi). 429 -> Retry-After (seconds ya HTTP date; warna 60 s) wait, sirf 1 retry, phir Blocked. Pehle 429 x3 back-to-back jaate the.
- Cap: SITE_REQUESTS[competitor id] (run_competitor har site run pe 0); cap pe RequestCapHit -> us brand ka adhura snapshot rollback, status request_cap, summary request_cap_hit=1, baaki brands skip. Cap wali sites pe brands "sabse purana data pehle" order mein chalte hain, isliye agla run chhoote hue brands pehle karta hai.

## Ninja base fix (371 styles mein sirf 14 ke tiers)

- Wajah: live page se "Starting at" parse nahi hota tha, fallback base = pehla tier price (g185: 11.45) -> qty1 11.57 se +-0.01 match nahi -> koi tier nahi.
- Ab: base = Shopify product JSON (already fetch) ke column ke S-XL variants ka minimum price (White = White variants, Colors = baaki colors). Page text parse aur "pehla tier = base" fallback hata diya; base na mile to us column pe tiers nahi, summary ninja_base_missing=N. Exact / line-value / monotonic / 2XL+ rules wahi.
- Fixtures ninja_g185_product.json + ninja_g185_page.html synthetic hain (live ke diye numbers: White 11.57, $99+ 11.45, $1,000+ 10.82, $3,800+ 9.10, Black M 13.77; baaki illustrative).
