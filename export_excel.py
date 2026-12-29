"""
Database (DATABASE_URL, na ho to pip.db) se Excel report banata hai (har competitor ka LATEST snapshot).

Sheets:
  1. Summary         - har competitor: rows, styles, last scrape time
  2. Price Compare   - qty 1: har style/color/size pe saare competitors + lowest/highest/avg
  3. Bulk Pricing    - quantity tiers (qty > 1) har competitor ka
  4. Style Coverage  - har style kitni sites pe mila
  5. Raw Data        - latest snapshot ki saari rows

Run:  python export_excel.py
"""
from datetime import datetime
from statistics import median

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from app import config
from app.db import engine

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


if __name__ == "__main__":
    main()
