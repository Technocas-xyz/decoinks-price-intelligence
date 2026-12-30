"""
Pipeline: site scrape -> filter (brand/style/color/size) -> competitor_price_history mein rows.

Ek variant (e.g. Black / XL) se kitne rows bante hain:
  quantity=1  -> single piece price
  quantity=12 -> 12+ tier ka UNIT price
  quantity=72 -> 72+ tier ka UNIT price ... (jitne quantity tiers site pe hain)

Cart-value tiers ($99 cart pe $2.58) ko quantity mein badalte hain:
quantity = ceil(cart_min / tier_unit_price) (tier_quantity()), table wahi rehti hai.

Ek run ke saare rows ka scraped_at SAME hota hai = ek snapshot.
"""
import logging
import math
from decimal import Decimal, InvalidOperation

from app import config
from sqlalchemy import func, select

from app.db import CompetitorPriceHistory, ScrapeRun, Session, describe_db, init_db, now
from app.normalize import NEAR_COLORS, brand_for_style, classify_category, match_color, norm_size
from app.scrapers import blankapparel, blankstyle, jiffy, shirtspace, shopify, sitemap, ssapi
from app.scrapers.base import RUN, SITE_REQUESTS, Blocked, RequestCapHit, reset_run

log = logging.getLogger("pipeline")
ADAPTERS = {"shopify": shopify, "sitemap": sitemap, "blankapparel": blankapparel,
            "shirtspace": shirtspace, "blankstyle": blankstyle, "jiffy": jiffy, "ssapi": ssapi}
MIN_PRICE, MAX_PRICE = Decimal("0.50"), Decimal("50")   # blank tee ke liye realistic range


def money(x):
    try:
        return None if x in (None, "") else Decimal(str(x)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def tier_price(tier, base_price):
    """Tier ka UNIT price: site pe likha price, ya % off se calculate."""
    if tier.get("unit_price") is not None:
        return money(tier["unit_price"])
    if tier.get("percent_off") is not None and base_price:
        return (base_price * (1 - money(tier["percent_off"]) / 100)).quantize(Decimal("0.01"))
    return None


def tier_quantity(tier, price):
    """
    Tier kis quantity se lagta hai.
    quantity tier: min_value seedha.
    cart_value tier: quantity = ceil(cart_min / tier_unit_price)
        e.g. $99 cart @ $2.58 -> ceil(99 / 2.58) = 39 pcs (itne pcs se cart $99 paar hota hai).
    Baaki type -> None (skip).
    """
    if tier["tier_type"] == "quantity":
        return int(Decimal(str(tier["min_value"])))
    if tier["tier_type"] == "cart_value":
        return math.ceil(Decimal(str(tier["min_value"])) / price)
    return None


def rows_for_listing(cfg, item, snapshot_at):
    """Ek product page -> list of row dicts. Galat data yahin filter hota hai."""
    rows, notes, not_cheaper, out_of_stock = [], [], 0, 0
    brand = getattr(item, "brand", None) or cfg.get("brand") or config.brand_names()[0]   # DB brand column (item.brand: Hanes run ke GDH = ComfortWash)
    category = (getattr(item, "category", None) or RUN["cat_of_style"].get(item.style)       # listing ki / classify ki category
                or classify_category(item.title or "", item.url or "")[0] or "T-Shirt")
    for v in item.variants:
        color, size = match_color(v.color_raw), norm_size(v.size_raw, item.style)
        if not color:
            continue                                   # target color nahi
        if v.in_stock is False:                        # OUT size: site ka price chhupa/galat hota hai (Ninja 3650 L $13.55)
            out_of_stock += 1
            continue                                   # None = stock pata nahi (table-based sites) -> row banti hai
        if not size:
            note = f"unknown size '{v.size_raw}' skipped"   # youth/tall/toddler waghera ke ajeeb labels
            if note not in notes:
                notes.append(note)
            continue
        base = money(v.sale_price) or money(v.regular_price)
        if base is None or not (MIN_PRICE <= base <= MAX_PRICE):
            notes.append(f"{color}/{size}: price missing/invalid ({base})")
            continue                                   # price nahi to row nahi (NOT NULL)

        common = dict(competitor_id=getattr(item, "competitor_id", None) or cfg["id"], brand=brand, style_no=item.style, category=category,
                      color=color, size=size, scraped_at=snapshot_at, product_url=item.url)
        est = {"is_estimate": True} if getattr(v, "estimate", False) else {}      # sirf andaze wali rows pe flag (baaki default False)
        rows.append({**common, "quantity": 1, "price": base, **est})

        for t in v.tiers + item.tiers:                 # variant ke + poore product ke tiers
            cart = t.get("cart_min", t["min_value"] if t["tier_type"] == "cart_value" else None)   # cart-value tier ka $ threshold
            price = tier_price(t, base)
            if price is None or not (MIN_PRICE <= price <= MAX_PRICE):
                continue
            if price >= base:                          # safety net: bulk price 1 pc se sasta nahi = discount nahi
                not_cheaper += 1
                continue
            qty = tier_quantity(t, price)
            if qty is None:
                notes.append(f"skipped {t['tier_type']} tier: {t.get('raw_label')}")
            elif qty > 1:
                rows.append({**common, "quantity": qty, "price": price, **({"is_estimate": True} if t.get("estimate") else {}),
                             **({"cart_min": money(cart)} if cart is not None else {})})
    if not_cheaper:
        notes.append(f"{not_cheaper} tier rows skipped (tier price >= 1 pc price)")
    if out_of_stock:
        notes.append(f"{out_of_stock} out-of-stock White/Black sizes skipped")
    return rows, notes


def category_counts():
    """Run ke category-wise product counts: "T-Shirt:12,Hoodies:3" (wanted categories, 0 bhi dikhte hain)."""
    cats = RUN["categories"] or list(RUN["by_category"])
    return ",".join(f"{c}:{RUN['by_category'].get(c, 0)}" for c in cats) or "-"


def summary_lines(scraped, rows):
    """Run stats (t-shirts found / scraped / skipped / unmatched / issues) -> errors list ki lines."""
    head = (f"summary: brand={RUN['brand']} tshirts_found={RUN['found']} scraped={scraped} rows={rows} "
            f"skipped_non_tshirt={len(RUN['skipped'])} unmatched={len(RUN['unmatched'])} "
            f"login_required={RUN['login_required']} login_tiers_hidden={RUN['login_tiers_hidden']} "
            f"bulk_needs_cart={RUN['bulk_needs_cart']} jiffy_cart_discount_table={RUN['jiffy_cart_discount_table']} "
            f"blankstyle_sale_prices={RUN['blankstyle_sale_prices']} ninja_base_missing={RUN['ninja_base_missing']} ninja_tiers_exact={RUN['ninja_tiers_exact']} ninja_tiers_estimate={RUN['ninja_tiers_estimate']} "
            f"ninja_tiers_skipped_nonmonotonic={RUN['ninja_tiers_skipped_nonmonotonic']} "
            f"categories={category_counts()} category_url_missing={len(RUN['category_url_missing'])} "
            f"request_cap_hit={RUN['request_cap_hit']}")
    near = [f"near_colors (Black/White NAHI maane): {', '.join(sorted(NEAR_COLORS))}"] if NEAR_COLORS else []
    return ([head] + near + [f"unmatched: {u}" for u in RUN["unmatched"]]
            + [f"category_url_missing: {m}" for m in RUN["category_url_missing"]]
            + [f"issue: {i}" for i in RUN["issues"]]
            + [f"skipped: {t}" for t in RUN["skipped"]])


def discard_rows(s, run):
    """
    Failed/blocked run: is run ke abhi tak jode (uncommitted) rows rollback karo, taaki adhura snapshot
    'latest' na bane (dashboard / Excel / style_coverage pichhla poora snapshot hi dikhate rahein).
    """
    n = run.rows
    s.rollback()
    run.rows = 0
    return f"rolled back {n} rows (adhura snapshot save nahi hua)"


def run_competitor(key, limit=None, brand=None, category=None):
    """
    Ek site scrape karo: diya hua brand, ya (brand=None) settings ke saare brands.
    Har brand ka ALAG run = alag snapshot (scraped_at) + alag rollback, isliye BELLA+CANVAS ka fail
    Gildan ke latest snapshot ko nahi chhuta. Site pe brand ka brand_url na ho to wo brand skip.
    Returns: run ids ki list.
    """
    cfg = config.competitor(key)
    ids = []
    SITE_REQUESTS[cfg["id"]] = 0             # max_requests cap: is site run ki ginti (saare brands milake)
    brands = [brand] if brand else config.brand_names()
    if cfg.get("max_requests") and not brand:
        brands = stalest_first(cfg["id"], brands)   # cap pe ruke to agla run pehle wo brands kare jo is baar chhoot gaye
    for b in brands:
        bcfg = config.brand_cfg(cfg, b)
        if not bcfg:
            log.info("%s %s: %s ka brand_url nahi -> skip", cfg["id"], cfg["name"], b)
            continue
        # S&S API (ssapi) abhi purane T-shirt flow pe (Phase 12 categories S&S ke liye Excel import se aati hain)
        cats = None if cfg.get("adapter") == "ssapi" else [category] if category else config.categories()
        ids.append(run_brand(bcfg, limit, cats))
        if RUN["blocked"]:                  # site ne rok diya: isi site pe agla brand mat chalao
            log.error("ALERT %s blocked: baaki brands skip", cfg["id"])
            break
        if RUN["request_cap_hit"]:          # is run ki max_requests poori: baaki brands agle run mein (stalest_first)
            log.warning("%s request cap %s hit: baaki brands agle run mein", cfg["id"], cfg.get("max_requests"))
            break
    return ids


def stalest_first(competitor_id, brands):
    """Brands is site pe sabse purane data wale pehle (kabhi scrape nahi hue -> sabse pehle); DB na ho to config order."""
    P = CompetitorPriceHistory
    q = (select(P.brand, func.max(P.scraped_at)).where(P.competitor_id == competitor_id)      # category filter nahi: NULL bhi ginta hai
         .group_by(P.brand))
    try:
        with Session() as s:
            last = {brand: utc_naive(at) for brand, at in s.execute(q).all() if at is not None}
    except Exception as e:  # noqa: BLE001  (DB nahi: config order, par chupke se nahi)
        log.warning("stalest_first(%s): brand order DB se nahi mila, config order (%r)", competitor_id, e)
        return list(brands)
    never = [b for b in brands if b not in last]                      # kabhi scrape nahi hue: sabse pehle (config order)
    return never + sorted((b for b in brands if b in last), key=lambda b: last[b])   # phir sabse purana max(scraped_at)


def utc_naive(at):
    """scraped_at (aware / naive datetime ya SQLite string) -> naive UTC datetime: aware aur naive aapas mein compare na hon."""
    from datetime import datetime, timezone
    if isinstance(at, str):
        at = datetime.fromisoformat(at.strip().replace("Z", "+00:00"))
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


SS_IDS = ("COMP009", "COMP010")      # S&S export / API rows: brand ke known style codes


def ss_known_styles(brand):
    """S&S (COMP009 / COMP010) rows mein is brand ke saare style codes (uppercase). DB / table na ho to khali set."""
    P = CompetitorPriceHistory
    try:
        with Session() as s:
            q = select(P.style_no).distinct().where(P.brand == brand, P.competitor_id.in_(SS_IDS))
            return {str(v).upper() for (v,) in s.execute(q)}
    except Exception:  # noqa: BLE001  (known styles sirf madad hai: na milen to purana alias-only matching)
        return set()


def run_brand(cfg, limit=None, categories=None):
    """
    Ek (site, brand) scrape karo. limit = sirf itne products (test ke liye), None = saare.
    categories = wanted list (run_competitor deti hai); None = purana flow (sirf T-shirt / Long Sleeve, is_tshirt filter).
    Rows ek hi transaction mein: sirf poora run (success/partial/not_found) commit hota hai; failed/blocked pe rollback.
    """
    init_db()
    reset_run(cfg["brand"], categories)
    RUN["known_styles"] = ss_known_styles(cfg["brand"])     # config table + ye = known styles (base.classify)
    key = f"{cfg['id']} [{cfg['brand']}]"
    snapshot_at = now()                     # is (site, brand) run ka ek hi timestamp
    seen = set()                            # duplicate rows rokne ke liye
    with Session() as s:
        run = ScrapeRun(competitor_id=cfg["id"], errors=[])
        s.add(run)
        s.commit()
        errors, found = [], 0
        try:
            for item in ADAPTERS[cfg["adapter"]].discover_and_extract(cfg):
                if not item.style:
                    continue
                own = getattr(item, "competitor_id", None) in (None, cfg["id"])   # S&S: COMP010 listing alag competitor ki
                item.brand = brand_for_style(cfg["brand"], item.style) or getattr(item, "brand", None)   # GDH -> ComfortWash by Hanes
                found += own                # sirf run ke apne competitor ki listings ginte hain (--limit ke liye)
                rows, notes = rows_for_listing(cfg, item, snapshot_at)
                errors += [f"{item.url or item.title}: {n}" for n in notes]
                for r in rows:
                    key_ = (r["competitor_id"], r["color"], r["size"], r["style_no"], r["quantity"])
                    if key_ in seen:
                        continue            # same snapshot mein do baar same row nahi
                    seen.add(key_)
                    s.add(CompetitorPriceHistory(**r))
                    run.rows += 1
                # Yahan commit NAHI: rows sirf run poora hone par (neeche) ek saath save hote hain.
                if own and limit and found >= limit:
                    break                   # --limit: itne products ho gaye, aage fetch nahi
            run.status = "not_found" if found == 0 else "success" if run.rows else "partial"
        except RequestCapHit as e:            # cap: is brand ka adhura snapshot save nahi (pichhla poora latest rehta hai)
            errors.append(discard_rows(s, run))
            run.status = "request_cap"
            errors.append(str(e))
        except (Blocked, PermissionError) as e:
            errors.append(discard_rows(s, run))
            run.status = "blocked"
            RUN["blocked"] = True
            errors.append(str(e))
            log.error("ALERT %s blocked: %s", key, e)   # TODO: email/Slack alert
        except Exception as e:  # noqa: BLE001
            errors.append(discard_rows(s, run))
            run.status = "failed"
            errors.append(repr(e))
        head = summary_lines(found, run.rows)
        run.errors = (head + errors)[:200]
        run.ended_at = now()
        s.add(run)
        s.commit()
        log.info("%s %s [%s]: %s (%s rows) | %s", cfg["id"], cfg["name"], cfg["brand"], run.status, run.rows, head[0])
        for line in head[1:]:
            log.info("  %s", line)
        return run.id


def run_all(limit=None, brand=None, category=None):
    """Saare enabled competitors, har ek ke saare brands (ya sirf diya hua brand)."""
    for c in config.competitors():
        if c.get("data_from"):              # COMP010 (S&S Our Cost): rows COMP009 ke run se aati hain
            continue
        run_competitor(c["key"], limit, brand, category)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(
        description='Competitor scrape. e.g. python -m app.pipeline ninja --brand "BELLA+CANVAS" --limit 3')
    ap.add_argument("key", nargs="?", help="competitor key (khali = saare enabled)")
    ap.add_argument("--limit", type=int, help="sirf itne products scrape karo (test)")
    ap.add_argument("--brand", choices=config.brand_names(), help="sirf ye brand (khali = saare brands)")
    ap.add_argument("--category", choices=config.categories(), help="sirf ye category (khali = saari categories)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    print(describe_db())                                   # kaunsa DB (password kabhi nahi)
    run_competitor(args.key, args.limit, args.brand, args.category) if args.key else run_all(args.limit, args.brand, args.category)
