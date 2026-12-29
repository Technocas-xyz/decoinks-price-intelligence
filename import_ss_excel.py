"""
S&S Activewear Excel export (BlankTex) -> competitor_price_history. Koi API call nahi, sirf file padhta hai.

  python import_ss_excel.py data/SS_Activewear_Full_Data.xlsx
  python import_ss_excel.py data/SS_Activewear_Full_Data.xlsx --exported-at "2026-12-22 18:24+05:00"

Filters (sab hamare normalize.py rules se): Active = Yes (--include-inactive se Active = No bhi), category (normalize.classify_category(Name, Styles sheet Category):
T-Shirt / Hoodies / Sweatshirts / Long Sleeve / Tank Tops; --category se ek; T-Shirt + Long Sleeve pe purana filter bhi: sheet Category "T-Shirts..." AND is_tshirt(Name)),
sirf Black / White (match_color), size norm_size, brand match_brand, style match_style (config/style_aliases.yaml).
Rows:
  COMP009 "S&S Activewear" : "S&S List Price" = qty 1, "Case Price" = qty "Case Qty" (missing / mehnga ho to skip)
  COMP010 "S&S (Our Cost)" : "Our Cost" = qty 1
scraped_at = export ka time (--exported-at), abhi ka time nahi. Same file dobara chalao to uq_snapshot ki wajah se 0 nayi rows.
"""
import argparse
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook
from sqlalchemy import func, select

from app.db import CompetitorPriceHistory as P, Session, describe_db, engine, init_db
from app import config
from app.normalize import (COMFORTWASH, classify_category, excluded_style, is_comfortwash_style, is_tshirt, match_brand, match_color,
                           match_style)
from app.config import SETTINGS
from app.pipeline import rows_for_listing
from app.scrapers.base import ScrapedListing, ScrapedVariant

LIST_ID, COST_ID = "COMP009", "COMP010"
DEFAULT_EXPORTED_AT = "2026-12-22 18:24+05:00"      # Read Me sheet: "22 Dec 2026 18:24 (Pakistan time)"
STYLES_SHEET, SKU_SHEET = "Styles", "SKUs - Price & Stock"
STYLE_COLS = ["Brand", "Style", "Category"]
SKU_COLS = ["Brand", "Style", "Name", "Color", "Size", "SKU", "Our Cost", "S&S List Price", "Case Price", "Case Qty", "Active"]
DEFAULT_CATEGORIES = ("T-Shirt", "Long Sleeve")   # import_file / read_listings ka default (purana behaviour); CLI default = saari categories
BATCH = 5000
PROGRESS_EVERY = 100_000


def parse_exported_at(text):
    """'2026-12-22 18:24+05:00' -> UTC datetime. Timezone zaroori (warna galat ghanta chupke se lag jaata)."""
    try:
        dt = datetime.fromisoformat(text.strip())
    except ValueError:
        raise SystemExit(f"--exported-at samajh nahi aaya: {text!r} (e.g. 2026-12-22 18:24+05:00)") from None
    if dt.tzinfo is None:
        raise SystemExit("--exported-at mein timezone do, e.g. 2026-12-22 18:24+05:00")
    return dt.astimezone(timezone.utc)


def cell(row, i):
    """Row ka ek cell text mein (None -> '')."""
    v = row[i] if i < len(row) else None
    return "" if v is None else str(v).strip()


def sheet_rows(wb, name, needed):
    """(column name -> index, baaki rows). Zaroori column na ho to saaf error."""
    if name not in wb.sheetnames:
        raise SystemExit(f"sheet '{name}' file mein nahi hai (sheets: {', '.join(wb.sheetnames)})")
    ws = wb[name]
    ws.reset_dimensions()                    # BlankTex file mein <dimension> nahi: warna openpyxl poori 99 MB sheet pehle ek baar scan karta
    rows = ws.iter_rows(values_only=True)
    idx = {str(h or "").strip(): i for i, h in enumerate(next(rows))}
    missing = [c for c in needed if c not in idx]
    if missing:
        raise SystemExit(f"sheet '{name}' mein column nahi mile: {', '.join(missing)}")
    return idx, rows


def categories(wb):
    """Styles sheet -> {(Brand, Style): Category}."""
    idx, rows = sheet_rows(wb, STYLES_SHEET, STYLE_COLS)
    return {(cell(r, idx["Brand"]), cell(r, idx["Style"])): cell(r, idx["Category"]) for r in rows if cell(r, idx["Style"])}


def ss_code(style_raw):
    """S&S style code jaisa hai ("5200", "64220LCVC") to uppercase, warna None (khali / ajeeb characters: unmatched)."""
    code = (style_raw or "").strip().upper()
    return code if re.fullmatch(r"[A-Z0-9]+", code) else None


def style_decision(brand_raw, style_raw, name, cats, wanted=DEFAULT_CATEGORIES):
    """Ek (brand, style) ka faisla: (hamara brand | None, wanted category | None, hamara style_no | None)."""
    brand = COMFORTWASH if is_comfortwash_style(style_raw) else match_brand(brand_raw)    # GDH styles hamesha ComfortWash by Hanes
    if not brand:
        return None, None, None
    bcfg = next((b for b in SETTINGS["target"]["brands"] if b["name"] == brand), {})
    extra, extra_exclude = bcfg.get("include", []), bcfg.get("exclude", [])
    # style code alone (brand alias text mein nahi chahiye). Table mein na ho to S&S ka apna code hi style (S&S = known styles ka source,
    # guess nahi): scrapers ke liye ye codes "known styles" bante hain (pipeline.ss_known_styles).
    style = match_style(style_raw, brand, need_alias=False) or ss_code(style_raw)
    sheet_cat = cats.get((brand_raw, style_raw), "")             # Styles sheet Category ("Fleece - Core - Hood" ...)
    cat, _ = classify_category(name, "", sheet_cat)              # PRODUCT NAME pehle ("... Long Sleeve T-Shirt" -> Long Sleeve), sheet sirf fallback
    if cat == "T-Shirt" and "long sleeve" in sheet_cat.lower():  # naam se pata nahi chala, sheet "T-Shirts - Long Sleeve" kehti hai
        cat = "Long Sleeve"
    ok = cat in wanted
    if ok and cat in ("T-Shirt", "Long Sleeve"):                 # purana T-shirt filter: sheet "T-Shirts..." + title rules (crop / hooded out)
        ok = (sheet_cat.startswith("T-Shirts") and is_tshirt(name, "", extra, extra_exclude)
              and not (style and excluded_style(style, brand)))
    return brand, (cat if ok else None), style


def style_info(brand_raw, style_raw, name, cats):
    """Purana form: (hamara brand | None, t-shirt (T-Shirt / Long Sleeve) hai?, hamara style_no | None)."""
    brand, category, style = style_decision(brand_raw, style_raw, name, cats)
    return brand, bool(category), style


def money(value):
    """Cell -> positive Decimal ya None."""
    try:
        n = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return n if n > 0 else None


def whole(value):
    """Case Qty jaisa int (24 / 24.0 / '24'), warna 0."""
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return 0


def skip(stats, reason, brand_raw):
    """Skip count: total + brand-wise (summary mein "kis brand ke rows kyun gaye")."""
    stats[reason] += 1
    stats["by_brand"][(brand_raw, reason)] += 1


def read_listings(wb, stats, include_inactive=False, wanted=DEFAULT_CATEGORIES):
    """SKU sheet stream karo -> {(brand, style_no): (COMP009 listing, COMP010 listing)}; stats (Counter etc.) bharte hue."""
    cats = categories(wb)
    idx, rows = sheet_rows(wb, SKU_SHEET, SKU_COLS)
    col = {c: idx[c] for c in SKU_COLS}
    cache, listings = {}, {}
    for n, r in enumerate(rows, 1):
        if n % PROGRESS_EVERY == 0:
            print(f"  ... {n:,} SKU rows padhi", flush=True)
        brand_raw, style_raw = cell(r, col["Brand"]), cell(r, col["Style"])
        if not style_raw:
            continue
        stats["rows_read"] += 1
        if cell(r, col["Active"]).lower() != "yes":
            if not include_inactive:                              # default: sirf jo S&S abhi bechta hai
                skip(stats, "inactive", brand_raw)
                continue
            stats["inactive_included"] += 1
        key = (brand_raw, style_raw)
        if key not in cache:
            cache[key] = style_decision(brand_raw, style_raw, cell(r, col["Name"]), cats, wanted)
        brand, category, style = cache[key]
        color = cell(r, col["Color"])
        if not brand:
            skip(stats, "unknown_brand", brand_raw)
            stats["unknown_brand_names"][brand_raw] += 1
        elif not category:
            skip(stats, "not_tshirt", brand_raw)                  # (naam purana: ab "wanted category nahi")
        elif not match_color(color):
            skip(stats, "not_black_white", brand_raw)
        elif not style:
            skip(stats, "unmatched_style", brand_raw)
            stats["unmatched_styles"][f"{brand_raw} {style_raw}"] += 1
        else:
            size, sku = cell(r, col["Size"]), cell(r, col["SKU"]) or f"{style_raw}-{color}-{size}"
            cost, price, case_price, case_qty = (money(cell(r, col[c])) if c != "Case Qty" else whole(cell(r, col[c]))
                                                 for c in ("Our Cost", "S&S List Price", "Case Price", "Case Qty"))
            tiers = []
            if case_price and case_qty > 1:                       # missing ho to tier nahi; mehnga ho to pipeline hata deti hai
                tiers = [{"tier_type": "quantity", "min_value": case_qty, "unit_price": str(case_price), "raw_label": f"case {case_qty}"}]
            if (brand, style) not in listings:
                base = dict(source_product_id=style_raw, url=None, title=f"{brand_raw} {style_raw}", method="excel", style=style, category=category)
                listings[(brand, style)] = (ScrapedListing(**base), ScrapedListing(competitor_id=COST_ID, **base))
            sale, own_cost = listings[(brand, style)]
            sale.variants.append(ScrapedVariant(sku, color, size, regular_price=str(price) if price else None, tiers=tiers))
            if cost:
                own_cost.variants.append(ScrapedVariant(sku, color, size, regular_price=str(cost)))
            else:
                stats["no_our_cost"] += 1
    return listings


def make_rows(listings, scraped_at, stats):
    """Listings -> DB rows (pipeline.rows_for_listing: price range, tier-not-cheaper, norm_size). Same key dobara nahi."""
    out, seen = [], set()
    for (brand, _style), pair in sorted(listings.items()):
        for item in pair:
            rows, notes = rows_for_listing({"id": LIST_ID, "brand": brand}, item, scraped_at)
            for note in notes:
                if note.startswith("unknown size"):
                    stats["unknown_sizes"][note.split("'")[1]] += 1
                elif "price missing/invalid" in note:
                    stats["bad_price"] += 1
                elif "tier rows skipped" in note:
                    stats["case_not_lower"] += int(note.split()[0])
            for row in rows:
                k = (row["competitor_id"], row["brand"], row["style_no"], row["color"], row["size"], row["quantity"])
                if k in seen:
                    stats["duplicate_in_file"] += 1
                    continue
                seen.add(k)
                out.append(row)
    return out


def snapshot_counts(scraped_at):
    """{(competitor_id, brand): rows} jo is scraped_at pe DB mein abhi hain (COMP009 + COMP010)."""
    q = (select(P.competitor_id, P.brand, func.count()).where(P.scraped_at == scraped_at, P.competitor_id.in_([LIST_ID, COST_ID]))
         .group_by(P.competitor_id, P.brand))
    with Session() as s:
        return {(c, b): n for c, b, n in s.execute(q)}


def insert_rows(rows):
    """
    Ek transaction mein. Duplicate (uq_snapshot: same export dobara) pe price nahi badalta, sirf category update hoti hai
    (purane import ki T-Shirt rows naye rule se Long Sleeve ho jaayein). Postgres: ON CONFLICT (uq_snapshot); SQLite (tests): same.
    """
    keys = ["competitor_id", "brand", "style_no", "color", "size", "quantity", "scraped_at"]
    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
        base = insert(P.__table__)
        stmt = base.on_conflict_do_update(constraint="uq_snapshot", set_={"category": base.excluded.category})
    else:
        from sqlalchemy.dialects.sqlite import insert
        base = insert(P.__table__)
        stmt = base.on_conflict_do_update(index_elements=keys, set_={"category": base.excluded.category})
    with engine.begin() as conn:
        for i in range(0, len(rows), BATCH):
            conn.execute(stmt, rows[i:i + BATCH])


def import_file(path, scraped_at, include_inactive=False, wanted=DEFAULT_CATEGORIES):
    """File -> DB. Returns dict: stats, rows (parsed), per_brand {(competitor, brand): (parsed, new)}."""
    stats = Counter()
    stats["unknown_brand_names"], stats["unmatched_styles"], stats["unknown_sizes"], stats["by_brand"] = Counter(), Counter(), Counter(), Counter()
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        listings = read_listings(wb, stats, include_inactive, wanted)
    finally:
        wb.close()
    rows = make_rows(listings, scraped_at, stats)
    init_db()
    before = snapshot_counts(scraped_at)
    insert_rows(rows)
    after = snapshot_counts(scraped_at)
    parsed = Counter((r["competitor_id"], r["brand"]) for r in rows)
    per_brand = {k: (n, after.get(k, 0) - before.get(k, 0)) for k, n in parsed.items()}
    stats["rows_by_category"] = Counter(r["category"] for r in rows)
    return {"stats": stats, "rows": len(rows), "per_brand": per_brand, "new": sum(v[1] for v in per_brand.values())}


def print_summary(result, scraped_at):
    s = result["stats"]
    print(f"\nscraped_at (UTC): {scraped_at:%Y-%m-%d %H:%M}")
    print(f"{'brand':<26}{'COMP009 rows':>13}{'COMP010 rows':>13}{'new in DB':>11}")
    for brand in sorted({b for _, b in result["per_brand"]}):
        a, b = result["per_brand"].get((LIST_ID, brand), (0, 0)), result["per_brand"].get((COST_ID, brand), (0, 0))
        print(f"{brand:<26}{a[0]:>13}{b[0]:>13}{a[1] + b[1]:>11}")
    print(f"{'TOTAL':<26}{sum(v[0] for k, v in result['per_brand'].items() if k[0] == LIST_ID):>13}"
          f"{sum(v[0] for k, v in result['per_brand'].items() if k[0] == COST_ID):>13}{result['new']:>11}")
    print(f"\nrows built: {result['rows']} | new rows inserted: {result['new']} | already in DB (skipped): {result['rows'] - result['new']}")
    print("rows by category: " + ", ".join(f"{c}={n}" for c, n in sorted(s["rows_by_category"].items())))
    print("\nskipped (SKU rows):")
    print(f"  total SKU rows read      {s['rows_read']}")
    print(f"  inactive (Active != Yes) {s['inactive']}" + (f"  (included anyway: {s['inactive_included']})" if s["inactive_included"] else ""))
    print(f"  category not wanted / skip {s['not_tshirt']}  (polo, pants, hooded t-shirt ... ya --category se bahar)")
    print(f"  not Black/White          {s['not_black_white']}")
    print(f"  unknown brand            {s['unknown_brand']}" + (f"  {dict(s['unknown_brand_names'])}" if s["unknown_brand_names"] else ""))
    print(f"  style not in our list    {s['unmatched_style']}")
    for name, n in sorted(s["unmatched_styles"].items()):
        print(f"      unmatched style: {name} ({n} rows)")
    print("\nskipped SKU rows by brand:")
    print(f"  {'brand':<26}{'inactive':>9}{'not tee':>9}{'not B/W':>9}{'no style':>9}")
    for brand in sorted({b for b, _ in s["by_brand"]}):
        n = lambda reason: s["by_brand"][(brand, reason)]
        print(f"  {brand:<26}{n('inactive'):>9}{n('not_tshirt'):>9}{n('not_black_white'):>9}{n('unmatched_style'):>9}")
    print("other:")
    print(f"  case price not lower     {s['case_not_lower']}")
    print(f"  bad / missing list price {s['bad_price']}")
    print(f"  no Our Cost              {s['no_our_cost']}")
    print(f"  duplicate inside file    {s['duplicate_in_file']}")
    if s["unknown_sizes"]:
        print(f"  unknown sizes            {dict(s['unknown_sizes'])}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="S&S Excel export -> competitor_price_history (COMP009 + COMP010)")
    ap.add_argument("path", help="SS_Activewear_Full_Data.xlsx")
    ap.add_argument("--exported-at", default=DEFAULT_EXPORTED_AT, help=f'export ka time, timezone ke saath (default "{DEFAULT_EXPORTED_AT}")')
    ap.add_argument("--include-inactive", action="store_true",
                    help="Active = No wale SKUs bhi lo (S&S ne band kiye, e.g. LAT). Default: sirf Active = Yes")
    ap.add_argument("--category", choices=config.categories(), help="sirf ye category (khali = saari categories)")
    args = ap.parse_args(argv)
    scraped_at = parse_exported_at(args.exported_at)
    print(describe_db())                                   # kaunsa DB (password kabhi nahi)
    result = import_file(args.path, scraped_at, args.include_inactive, (args.category,) if args.category else tuple(config.categories()))
    print_summary(result, scraped_at)
    return result


if __name__ == "__main__":
    main()
