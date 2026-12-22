# Kiro prompts — Gildan 5000 phase

DB: sirf ek table competitor_price_history (schema.sql) — COMPETITOR_PRICE_INTELLIGENCE spec ke mutabiq. Naye columns/tables mat banana.

Repo already MVP hai (README.md padho). Kiro ko bolo extend kare, rewrite nahi. Code simple rakho.

## Phase 1 — Har site pe Gildan 5000 dhoondo
```
config/settings.yaml ki 8 sites ke liye:
1. robots.txt check karo. Platform pehchaano: Shopify ho to adapter 'shopify' + sahi collection, warna 'sitemap'.
2. Har site pe Gildan 5000 / G500 adult t-shirt ka product URL dhoondo. Agar sitemap se nahi milta to site search page use karo (sirf allowed pages). URL GAP_REPORT.md mein likho.
3. Us page pe check karo: White aur Black ke har size ka price kahan hai (JSON-LD, page JSON, ya color/size select karne ke baad DOM).
4. Bulk discount kahan dikhta hai: quantity table (12+, 72+), cart-value columns ($250/$1000), ya cart page.
Har site ke liye `python -m app.pipeline <key>` chala ke output GAP_REPORT.md mein daalo. CAPTCHA/rate limit bypass mat karo.
```

## Phase 2 — White/Black × har size ka price
```
Jin sites pe JSON-LD/feed mein variant prices nahi milte, unke liye app/scrapers/ mein ek simple site-specific function likho jo Playwright se: White select -> har size select -> price padho (selection ke BAAD) -> ScrapedVariant banao. Phir Black ke liye same. Jo size exist nahi karta usko skip karo. Price na mile to null_reason. Har site ke saved HTML fixture ke saath ek test.
```

## Phase 3 — Bulk pricing
```
Har site ke Gildan 5000 page se bulk tiers nikalo:
- quantity tiers (e.g. 1-11, 12-71, 72+) -> tier_type 'quantity', min_value, max_value, unit_price
- cart-value tiers (ShirtSpace $250/$1,000/$2,500/$5,000 columns, Jiffy $99) -> tier_type 'cart_value'
Agar tier har size/color pe alag price deta hai to ScrapedVariant.tiers mein daalo, poore product pe same ho to ScrapedListing.tiers. Har quantity tier DB mein alag row banta hai (quantity = tier ka min qty, price = unit price). Site ka original text raw_label mein. Tier price pe dobara discount mat lagao. Tier boundary pe test (11 vs 12 pcs).
```

## Phase 4 — Saare Gildan styles
```
settings.yaml mein target.styles ko 'all' support karo: Gildan ke saare adult t-shirt styles discover karo (title se style number nikal ke), style_aliases ko site names ke hisaab se grow karo, youth (B) / tall (T) ko alag style rakho. Dashboard mein style dropdown add karo.
```
