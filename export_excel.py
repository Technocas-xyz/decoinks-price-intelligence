"""
Database (DATABASE_URL, na ho to pip.db) se Excel report banata hai (har competitor ka LATEST snapshot).

Sheets:
  1. Summary         - har competitor: rows, styles, last scrape time
  2. Price Compare   - qty 1: har style/color/size pe saare competitors + lowest/highest/avg
  3. Bulk Pricing    - quantity tiers (qty > 1) har competitor ka
  4. Style Coverage  - har style kitni sites pe mila
  5. Raw Data        - latest snapshot ki saari rows

Run:  python export_excel.py                (purana 5-sheet report)
      python export_excel.py --full [--out PATH]   (Summary / Comparison (1 pc) / All Prices; data/exports/Competitor_Prices_All_<date>.xlsx)
"""
import argparse
import re
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select, text

from app import config
from app.db import CompetitorPriceHistory as P, engine

NAMES = {c["id"]: c["name"] for c in config.competitors(enabled_only=False)}
SIZE_ORDER = ["YXS", "YS", "YM", "YL", "YXL", "XXS", "XS", "S", "M", "L", "XL", "2XL", "3XL",
              "4XL", "5XL", "6XL", "7XL", "LT", "XLT", "2XLT", "3XLT", "4XLT", "5XLT"]
HEADER_FILL = PatternFill("solid", fgColor="14243A")
LOW_FILL = PatternFill("solid", fgColor="E8F7EE")


def size_rank(s):
    return SIZE_ORDER.index(s) if s in SIZE_ORDER else 99


def latest_rows(con):
    """Har competitor + brand + category ka sirf latest scraped_at wala data (ek brand / category ka run doosre ko nahi chhupata)."""
    q = """
    SELECT p.competitor_id, p.brand, p.style_no, p.color, p.size, p.quantity, p.price, p.scraped_at, p.product_url,
           COALESCE(p.category, 'T-Shirt')
    FROM competitor_price_history p
    JOIN (SELECT competitor_id, brand, COALESCE(category, 'T-Shirt') AS category, MAX(scraped_at) AS latest_at
          FROM competitor_price_history GROUP BY competitor_id, brand, COALESCE(category, 'T-Shirt')) l
      ON p.competitor_id = l.competitor_id AND p.brand = l.brand AND COALESCE(p.category, 'T-Shirt') = l.category
         AND p.scraped_at = l.latest_at
    """      # portable SQL: SQLite + PostgreSQL
    return [dict(zip(["cid", "brand", "style", "color", "size", "qty", "price", "at", "url", "category"], r))
            for r in con.execute(text(q))]


def write_sheet(ws, headers, rows, widths=None):
    """Header row (dark blue) + data rows + column widths + freeze top row."""
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths or [14] * len(headers), start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def money_format(ws, first_col, last_col):
    for row in ws.iter_rows(min_row=2, min_col=first_col, max_col=last_col):
        for c in row:
            if isinstance(c.value, (int, float)):
                c.number_format = '"$"#,##0.00'


def main():
    with engine.connect() as con:
        rows = latest_rows(con)
    comps = sorted({r["cid"] for r in rows})
    wb = Workbook()

    # ---------- 1. Summary ----------
    ws = wb.active
    ws.title = "Summary"
    brands = sorted({r["brand"] for r in rows})
    ws.append([f"DECOINKS Market Intelligence — {' + '.join(brands)} T-Shirts / Hoodies / Sweatshirts / Long Sleeve / Tank Tops (White & Black)"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Generated: {datetime.now():%Y-%m-%d %H:%M}  |  Prices: USD unit price  |  Source: latest scrape per competitor + brand"])
    ws.append([])
    ws.append(["Competitor", "ID", "Brand", "Rows", "Styles", "Last scrape (UTC)"])
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
    for cid in comps:
        for brand in brands:
            mine = [r for r in rows if r["cid"] == cid and r["brand"] == brand]
            if mine:
                ws.append([NAMES.get(cid, cid), cid, brand, len(mine), len({r["style"] for r in mine}),
                           str(max(r["at"] for r in mine))[:19]])
    ws.append([])
    ws.append(["Notes:"])
    ws.append(["• Quantity 1 = single piece price. Higher quantities = bulk tier unit price."])
    ws.append(["• Ninja, ShirtSpace, Blankstyle give cart-value discounts; converted to quantity = cart minimum ÷ tier price (assumes only this item in cart)."])
    ws.append(["• Blank Apparel has real quantity tiers (1, 12, 36)."])
    ws.append(["• Not included: AllDayShirts, ShirtMax (bot protection), Apparel N Bags (price needs login)."])
    for col, w in zip("ABCDEF", [22, 10, 14, 10, 10, 22]):
        ws.column_dimensions[col].width = w

    # ---------- 2. Price Compare (qty 1) ----------
    single = {}
    for r in rows:
        if r["qty"] == 1:
            single[(r["brand"], r["style"], r["color"], r["size"], r["cid"])] = float(r["price"])
    keys = sorted({(b, s, c, z) for b, s, c, z, _ in single},
                  key=lambda k: (k[0], k[1], k[2], size_rank(k[3])))
    out = []
    for brand, style, color, size in keys:
        prices = [single.get((brand, style, color, size, cid)) for cid in comps]
        valid = [p for p in prices if p is not None]
        low = min(valid)
        cheapest = ", ".join(NAMES.get(cid, cid) for cid, p in zip(comps, prices) if p == low)
        out.append([brand, style, color, size, *prices, low, max(valid),
                    round(sum(valid) / len(valid), 2), round(median(valid), 2), len(valid), cheapest])
    ws = wb.create_sheet("Price Compare (1 pc)")
    headers = ["Brand", "Style", "Color", "Size", *[NAMES.get(c, c) for c in comps],
               "Lowest", "Highest", "Average", "Median", "# Sites", "Cheapest"]
    write_sheet(ws, headers, out, [14, 11, 8, 7] + [14] * len(comps) + [10, 10, 10, 10, 8, 24])
    first, last = 5, 4 + len(comps)
    money_format(ws, first, last + 4)
    for row in ws.iter_rows(min_row=2, min_col=first, max_col=last):   # lowest price green
        vals = [c.value for c in row if c.value is not None]
        for c in row:
            if vals and c.value == min(vals):
                c.fill = LOW_FILL

    # ---------- 3. Bulk Pricing ----------
    base = {(r["cid"], r["brand"], r["style"], r["color"], r["size"]): float(r["price"])
            for r in rows if r["qty"] == 1}
    bulk = []
    for r in sorted(rows, key=lambda r: (r["brand"], r["style"], r["color"], size_rank(r["size"]), r["cid"], r["qty"])):
        if r["qty"] > 1:
            one = base.get((r["cid"], r["brand"], r["style"], r["color"], r["size"]))
            pct = round((one - float(r["price"])) / one * 100, 2) if one else None
            bulk.append([NAMES.get(r["cid"], r["cid"]), r["brand"], r["style"], r["color"], r["size"],
                         r["qty"], one, float(r["price"]), pct])
    ws = wb.create_sheet("Bulk Pricing")
    write_sheet(ws, ["Competitor", "Brand", "Style", "Color", "Size", "Min Qty",
                     "1 pc Price", "Bulk Unit Price", "Discount %"], bulk,
                [18, 14, 11, 8, 7, 9, 11, 14, 11])
    money_format(ws, 7, 8)

    # ---------- 4. Style Coverage ----------
    cov = {}
    for r in rows:
        cov.setdefault((r["brand"], r["style"]), set()).add(r["cid"])
    cov_rows = [[b, s, len(c), ", ".join(NAMES.get(x, x) for x in sorted(c))]
                for (b, s), c in sorted(cov.items(), key=lambda kv: (kv[0][0], -len(kv[1]), kv[0][1]))]
    ws = wb.create_sheet("Style Coverage")
    write_sheet(ws, ["Brand", "Style", "# Sites", "Competitors"], cov_rows, [14, 12, 9, 60])

    # ---------- 5. Raw Data ----------
    raw = [[r["cid"], NAMES.get(r["cid"], r["cid"]), r["brand"], r["style"], r["color"], r["size"],
            r["qty"], float(r["price"]), str(r["at"])[:19], r["url"], r["category"]]
           for r in sorted(rows, key=lambda r: (r["cid"], r["brand"], r["style"], r["color"], size_rank(r["size"]), r["qty"]))]
    ws = wb.create_sheet("Raw Data")
    write_sheet(ws, ["competitor_id", "Competitor", "brand", "style_no", "color", "size",
                     "quantity", "price", "scraped_at (UTC)", "product_url", "category"], raw,
                [13, 16, 9, 11, 8, 7, 9, 9, 20, 60, 14])
    money_format(ws, 8, 8)

    name = f"Competitor_Prices_{datetime.now():%Y-%m-%d}.xlsx"
    wb.save(name)
    print(f"Saved {name}: {len(keys)} compare rows, {len(bulk)} bulk rows, {len(raw)} raw rows")


# ===================== --full: poora export (Summary / Comparison (1 pc) / All Prices) =====================
COMPETITORS = [("COMP001", "Ninja Blanks"), ("COMP002", "Blank Apparel"), ("COMP003", "ShirtSpace"),
               ("COMP004", "Jiffy"), ("COMP005", "Blankstyle")]
LIST_ID, COST_ID = "COMP009", "COMP010"
SELLER_NAMES = {**dict(COMPETITORS), LIST_ID: "S&S List", COST_ID: "S&S (Our Cost)"}
SELLER_ORDER = list(SELLER_NAMES)                      # sheet 3 ka seller order
COLORS = ("Black", "White")
CATEGORY_ORDER = ["T-Shirt", "Long Sleeve", "Hoodies", "Sweatshirts", "Tank Tops"]      # sab sheets mein yahi order
FULL_SIZES = ["XXS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL"]
CONFIDENTIAL = "CONFIDENTIAL: S&S (Our Cost) is private \u2013 do not share outside the company."
ARIAL = Font(name="Arial", size=10)
HEADER_FONT = Font(name="Arial", size=10, bold=True, color="FFFFFF")
PRICE_FMT, PCT_FMT = "$#,##0.00", "0.0%"


def full_size_rank(size):
    """XXS, XS, S, M, L, XL, 2XL..6XL pehle; baaki (youth / tall) uske baad purane order mein."""
    if size in FULL_SIZES:
        return FULL_SIZES.index(size)
    return len(FULL_SIZES) + (SIZE_ORDER.index(size) if size in SIZE_ORDER else 99)


def natural(text_):
    """'202LS' < '1900' : number wale hisse number ki tarah."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text_ or "")]


def full_rows(s):
    """
    Har competitor + brand + category ka LATEST snapshot (api.latest_snapshots / in_latest: wahi helper), sirf Black / White, 7 sellers.
    Category = api.style_cat (ek style ek category: purani T-Shirt rows + naya Long Sleeve run dono ho to latest non-T-Shirt jeete);
    same (seller, style, color, size, qty) do category snapshots mein ho to naya scraped_at. Sorted: category, brand, style, color, size.
    """
    from app.api import in_latest, latest_snapshots, style_cat, style_category_map
    cats = CATEGORY_ORDER
    cmap = style_category_map(s)
    latest = latest_snapshots()
    best = {}
    for r in s.scalars(select(P).join(latest, in_latest(latest)).where(P.color.in_(COLORS))):
        cat = style_cat(cmap, r.brand, r.style_no)
        if cat not in cats or r.competitor_id not in SELLER_NAMES:
            continue
        key = (r.competitor_id, r.brand, r.style_no.upper(), r.color, r.size, r.quantity)
        if key not in best or str(r.scraped_at) > str(best[key]["at"]):
            best[key] = {"category": cat, "brand": r.brand, "style": r.style_no, "color": r.color, "size": r.size, "cid": r.competitor_id,
                         "qty": r.quantity, "price": float(r.price), "estimate": bool(r.is_estimate),
                         "cart_min": None if r.cart_min is None else float(r.cart_min), "at": r.scraped_at, "url": r.product_url}
    return sorted(best.values(), key=lambda r: (cats.index(r["category"]), r["brand"], natural(r["style"]), r["color"],
                                                full_size_rank(r["size"]), SELLER_ORDER.index(r["cid"]), r["qty"]))


def format_sheet(ws, widths, header_row=1, freeze=True, filter_=True):
    """Arial 10 sab cells pe; header dark-blue bold white; top row freeze; autofilter; column widths."""
    for row in ws.iter_rows():
        for c in row:
            c.font = ARIAL
    for c in ws[header_row]:
        c.font, c.fill = HEADER_FONT, HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    if freeze:
        ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    if filter_:
        ws.auto_filter.ref = ws.dimensions


def summary_sheet(wb, rows, source, exported_at):
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "DECOINKS Market Intelligence \u2013 Full Competitor Price Export"
    ws["A2"] = f"Source: {source} | Exported {exported_at:%Y-%m-%d %H:%M} UTC | latest snapshot per competitor + brand + category | Black / White only"
    ws["A3"] = CONFIDENTIAL
    ws.append([])
    sellers = [cid for cid, _ in COMPETITORS] + [COST_ID]
    ws.append(["Category (distinct brand + style)"] + [SELLER_NAMES[c] for c in sellers])
    head = ws.max_row
    cats = CATEGORY_ORDER
    for cat in cats:
        counts = [len({(r["brand"], r["style"].upper()) for r in rows if r["category"] == cat and r["cid"] == cid}) for cid in sellers]
        ws.append([cat] + counts)
    first, last = head + 1, head + len(cats)
    ws.append(["Total"] + [f"=SUM({get_column_letter(i)}{first}:{get_column_letter(i)}{last})" for i in range(2, len(sellers) + 2)])
    ws.append([])
    ws.append(["Seller", "Latest scrape (UTC)"])
    scrape_head = ws.max_row
    for cid in SELLER_ORDER:
        times = [r["at"] for r in rows if r["cid"] == cid]
        ws.append([SELLER_NAMES[cid], str(max(times, key=str))[:19] if times else "no data"])
    ws.append([])
    for line in ("Sheets:",
                 "  Comparison (1 pc): qty-1 price, ek row = category + brand + style + color + size. Cheapest Competitor = MIN of the 5 competitor columns "
                 "(S&S never counts). Margin = Cheapest \u2212 S&S Our Cost; Margin % = Margin / Cheapest.",
                 "  All Prices: every latest-snapshot row incl. bulk tiers (Min Qty, Cart Min $). Estimate = Yes when the tier is estimated from the product's bulk table.",
                 "  Category = our classification; a style appears in one category only."):
        ws.append([line])
    format_sheet(ws, [38, 15, 15, 15, 15, 15, 17], header_row=head, freeze=False, filter_=False)
    for c in ws[scrape_head]:
        c.font, c.fill = HEADER_FONT, HEADER_FILL
    ws["A1"].font = Font(name="Arial", size=14, bold=True)
    ws["A3"].font = Font(name="Arial", size=10, bold=True, color="C00000")           # red bold
    for c in ws[last + 1]:
        c.font = Font(name="Arial", size=10, bold=True)


def comparison_sheet(wb, rows):
    ws = wb.create_sheet("Comparison (1 pc)")
    ws.append(["Category", "Brand", "Style", "Color", "Size"] + [n for _, n in COMPETITORS]
              + ["Cheapest Competitor ($)", "S&S Our Cost ($)", "S&S List ($)", "Margin ($)", "Margin %"])
    groups = {}
    for r in rows:
        if r["qty"] == 1:
            groups.setdefault((r["category"], r["brand"], r["style"], r["color"], r["size"]), {})[r["cid"]] = r["price"]
    for key, prices in groups.items():                 # rows pehle se sorted, dict insertion order wahi
        comp = [prices.get(cid) for cid, _ in COMPETITORS]
        cost, lst = prices.get(COST_ID), prices.get(LIST_ID)
        if all(p is None for p in comp) and cost is None and lst is None:
            continue
        n = ws.max_row + 1
        ws.append([*key, *comp,
                   f'=IF(COUNT(F{n}:J{n})=0,"",MIN(F{n}:J{n}))', cost, lst,         # S&S (L, M) cheapest mein kabhi nahi
                   f'=IF(OR(K{n}="",L{n}=""),"",K{n}-L{n})', f'=IF(OR(K{n}="",L{n}=""),"",N{n}/K{n})'])
    format_sheet(ws, [13, 20, 11, 8, 7, 13, 13, 13, 13, 13, 16, 14, 12, 11, 10])
    for row in ws.iter_rows(min_row=2, min_col=6, max_col=14):
        for c in row:
            c.number_format = PRICE_FMT
    for row in ws.iter_rows(min_row=2, min_col=15, max_col=15):
        for c in row:
            c.number_format = PCT_FMT


def all_prices_sheet(wb, rows):
    ws = wb.create_sheet("All Prices")
    ws.append(["Category", "Brand", "Style", "Color", "Size", "Seller", "Min Qty", "Unit Price ($)", "Estimate", "Cart Min ($)",
               "Scraped At (UTC)", "Product URL"])
    for r in rows:
        ws.append([r["category"], r["brand"], r["style"], r["color"], r["size"], SELLER_NAMES[r["cid"]], r["qty"], r["price"],
                   "Yes" if r["estimate"] else "", r["cart_min"], str(r["at"])[:19], r["url"]])
    format_sheet(ws, [13, 20, 11, 8, 7, 16, 9, 13, 10, 12, 20, 70])
    for col in (8, 10):
        for row in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            for c in row:
                c.number_format = PRICE_FMT


def export_full(out=None, session_factory=None, now=None):
    """Poora export -> xlsx path. Default data/exports/Competitor_Prices_All_<date>.xlsx (data/ gitignored). DATABASE_URL (.env)."""
    from app.db import Session, describe_db
    now = now or datetime.now(timezone.utc)
    out = Path(out) if out else config.ROOT / "data" / "exports" / f"Competitor_Prices_All_{now:%Y-%m-%d}.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    with (session_factory or Session)() as s:
        rows = full_rows(s)
    wb = Workbook()
    summary_sheet(wb, rows, describe_db(), now)
    comparison_sheet(wb, rows)
    all_prices_sheet(wb, rows)
    wb.save(out)
    return out, len(rows)


def cli(argv=None):
    ap = argparse.ArgumentParser(description="DB se Excel report (latest snapshot)")
    ap.add_argument("--full", action="store_true", help="poora export: Summary + Comparison (1 pc) + All Prices (5 categories, Black / White)")
    ap.add_argument("--out", help="--full ka output path (default data/exports/Competitor_Prices_All_<date>.xlsx)")
    args = ap.parse_args(argv)
    if args.out and not args.full:
        ap.error("--out sirf --full ke saath")
    if args.full:
        path, n = export_full(args.out)
        print(f"Saved {path}: {n} price rows")
    else:
        main()




if __name__ == "__main__":
    cli()
