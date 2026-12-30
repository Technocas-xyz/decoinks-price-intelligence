"""
FastAPI — spec section 7.

GET /options           -> dropdowns: brands, styles, colors, sizes, quantities (?brand=&style= -> sizes ke tabs)
GET /matrix            -> dashboard table: ek exact size (?size=), quantity x competitor
GET /prices            -> selected brand/style/color/size/qty: har competitor ka latest price
                          + lowest / highest / average / median + latest scraped_at
GET /quantity-compare  -> har competitor: qty 1, 12, 72... pe unit price
GET /history           -> price over time (har competitor)
GET /runs              -> scrape runs status
GET /export.csv        -> /prices ka CSV
GET /, /order          -> static/order_compare.html (order comparison page); GET /dashboard -> static/index.html
GET /api/catalog, /api/catalog/styles?brand=, /api/catalog/variants?brand=&style=  -> order page ke dropdowns
POST /api/order-compare -> items x competitors: exact variant + qty tier ka unit price (null = us competitor ke paas nahi)
GET /api/layout?page=  -> {"layout": {...}} ya {"layout": null}; POST /api/layout {page, layout} -> upsert (team default columns layout)

Login: HTTP Basic (DASHBOARD_USER / DASHBOARD_PASSWORD) har page aur route pe. Dono set na hon to app start nahi hoti,
sirf ALLOW_NO_AUTH=1 (local dev) pe bina login chalti hai.
"""
import base64
import csv
import io
import json
import logging
import re
import secrets
import statistics
import threading
from decimal import Decimal

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, select
from sqlalchemy.exc import IntegrityError

from app import config
from app.db import CompetitorPriceHistory as P, ScrapeRun, Session, UiLayout, init_db, now
from app.pipeline import run_competitor

app = FastAPI(title="Competitor Price Intelligence")
NAMES = {c["id"]: c["name"] for c in config.competitors(enabled_only=False)}
COST_IDS = {c["id"] for c in config.competitors(enabled_only=False) if c.get("data_from")}   # S&S (Our Cost): hamari kharid, competitor nahi
SUPPLIER_IDS = {c["id"] for c in config.competitors(enabled_only=False) if c.get("supplier")}   # S&S List (COMP009) + Our Cost (COMP010)
def comp_info(cid):
    """Order page ke liye: id, name, cost (True = Our Cost COMP010), supplier (True = S&S List / Our Cost: cheapest / margin se bahar)."""
    return {"id": cid, "name": NAMES.get(cid, cid), "cost": cid in COST_IDS, "supplier": cid in SUPPLIER_IDS}
STATIC = config.ROOT / "static"

# order_compare.html file:// se khulta hai (Origin "null") ya http://127.0.0.1:8000 se: dono allowed, baaki nahi
app.add_middleware(CORSMiddleware, allow_origins=["null", "http://127.0.0.1:8000"],
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["*"])
log = logging.getLogger("api")


def load_auth(user, password, allow_no_auth):
    """
    Dashboard login (HTTP Basic). DASHBOARD_USER + DASHBOARD_PASSWORD dono set ho to login lagta hai.
    Dono khaali: sirf ALLOW_NO_AUTH=1 pe bina login (local dev), warna app start hi nahi hoti.
    """
    if user and password:
        return user, password
    if user or password:
        raise RuntimeError("DASHBOARD_USER aur DASHBOARD_PASSWORD dono set karo (abhi sirf ek set hai)")
    if allow_no_auth:
        log.warning("ALLOW_NO_AUTH=1: login band hai (sirf local dev ke liye, server pe kabhi nahi)")
        return None
    raise RuntimeError("DASHBOARD_USER / DASHBOARD_PASSWORD set nahi hain, isliye app start nahi hogi. "
                       ".env mein set karo (ya sirf local dev ke liye ALLOW_NO_AUTH=1).")


AUTH = load_auth(config.DASHBOARD_USER, config.DASHBOARD_PASSWORD, config.ALLOW_NO_AUTH)   # (user, password) ya None


def authorized(header):
    """Authorization header sahi user:password ka Basic hai? (constant-time compare). AUTH None ho to sab theek."""
    if AUTH is None:
        return True
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        user, _, password = base64.b64decode(token.strip(), validate=True).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    return secrets.compare_digest(user.encode(), AUTH[0].encode()) & secrets.compare_digest(password.encode(), AUTH[1].encode())


@app.middleware("http")
async def basic_auth(request, call_next):
    """
    Har page / route pe login (docs + openapi bhi). OPTIONS preflight chhoot: browser usme credentials nahi bhejta,
    aur ye CORS middleware ke andar hi handle hota hai (koi data nahi deta).
    """
    if request.method != "OPTIONS" and not authorized(request.headers.get("authorization")):
        return Response("Login required", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="Price Intelligence", charset="UTF-8"'})
    return await call_next(request)


@app.on_event("startup")
def startup():
    init_db()


def page(name):
    """static/<name> bhejo; file na ho to saaf 404 (500 nahi)."""
    path = STATIC / name
    if not path.exists():
        raise HTTPException(404, f"static/{name} not found")
    return FileResponse(path)


@app.get("/", include_in_schema=False)
@app.get("/order", include_in_schema=False)
def order_page():
    """Order comparison page (static/order_compare.html)."""
    return page("order_compare.html")


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    """Purana price matrix dashboard (static/index.html); pehle '/' pe tha."""
    return page("index.html")


# Dashboard ke size tabs ka order: adult, phir tall, phir youth. Is list ke bahar ka size aakhir mein aata hai (drop nahi).
SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL", "7XL",
              "LT", "XLT", "2XLT", "3XLT", "4XLT", "5XLT",
              "YXS", "YS", "YM", "YL", "YXL"]


def size_sort_key(size):
    """Size ka dashboard order; unknown size SIZE_ORDER ke baad, naam ke hisaab se."""
    return (SIZE_ORDER.index(size), "") if size in SIZE_ORDER else (len(SIZE_ORDER), size)


# Purani rows (category NULL) = T-Shirt. literal_column: SELECT aur GROUP BY mein same SQL text ('T-Shirt' bind param nahi), warna
# Postgres har jagah alag bind param (coalesce_1 / coalesce_2) banata hai aur GroupingError deta hai.
CAT = func.coalesce(P.category, literal_column("'T-Shirt'"))


def latest_snapshots(brand=None):
    """
    Har competitor + brand + category ka latest scraped_at (subquery): ek brand ya ek category ka run (--category Hoodies)
    doosre brand / category ka latest nahi chhupata.
    """
    q = (select(P.competitor_id, P.brand, CAT.label("category"), func.max(P.scraped_at).label("latest_at"))
         .group_by(P.competitor_id, P.brand, CAT))
    if brand:
        q = q.where(P.brand == brand)
    return q.subquery()


def in_latest(latest):
    """Join condition: P ki row us (competitor, brand, category) ke latest snapshot ki hai."""
    return ((P.competitor_id == latest.c.competitor_id) & (P.brand == latest.c.brand) & (CAT == latest.c.category)
            & (P.scraped_at == latest.c.latest_at))


def style_category_map(s):
    """
    Ek style = ek category: (brand, STYLE) -> us style ki kisi bhi row ki LATEST non-T-Shirt category (Long Sleeve / Hoodies ...);
    koi na ho to T-Shirt (style_cat). Purani rows (T-Shirt backfill) aur naye runs (Long Sleeve) dono hon to style ek hi jagah dikhe.
    """
    q = (select(P.brand, func.upper(P.style_no), P.category, func.max(P.scraped_at))
         .where(P.category.is_not(None), P.category != "T-Shirt")
         .group_by(P.brand, func.upper(P.style_no), P.category))
    best = {}
    for brand, style, category, at in s.execute(q):
        if (brand, style) not in best or str(at) > str(best[(brand, style)][1]):
            best[(brand, style)] = (category, at)
    return {k: v[0] for k, v in best.items()}


def style_cat(cmap, brand, style):
    """style_category_map se ek style ki category (default T-Shirt)."""
    return cmap.get((brand, (style or "").upper()), "T-Shirt")


def latest_only(rows):
    """Ek competitor ki rows mein sirf sabse naye scraped_at wali (do category snapshots mein same style ho to purana nahi)."""
    by_comp = {}
    for r in rows:
        by_comp.setdefault(r.competitor_id, []).append(r)
    out = []
    for items in by_comp.values():
        newest = max(str(r.scraped_at) for r in items)
        out += [r for r in items if str(r.scraped_at) == newest]
    return out


def latest_sizes(s, brand=None, style=None, category=None):
    """Latest snapshots mein is brand + style ke saare sizes, SIZE_ORDER mein; category = sirf us category ke styles."""
    latest = latest_snapshots(brand)
    q = select(P.size, P.brand, P.style_no).distinct().join(latest, in_latest(latest))
    if brand:
        q = q.where(P.brand == brand)
    if style:
        q = q.where(P.style_no == style)
    cmap = style_category_map(s) if category else {}
    return sorted({v for v, b, st in s.execute(q) if not category or style_cat(cmap, b, st) == category}, key=size_sort_key)


@app.get("/options")
def options(brand: str | None = None, style: str | None = None, category: str | None = None):
    """
    Dropdowns. brands = DB ke saare brands (Gildan, BELLA+CANVAS ...).
    brand diya ho to styles/colors/quantities sirf us brand ke (UI style list brand se filter karta hai).
    sizes = latest snapshots mein brand (+ style) ke sizes, adult -> tall -> youth order mein (size tabs ke liye).
    category diya ho to saare lists (brands, styles, colors ...) sirf us category ke ("categories" = DB ki categories, sab ke).
    """
    with Session() as s:
        cmap = style_category_map(s)

        def col(c, by_brand=True):
            q = select(c, P.brand, P.style_no).distinct()
            if brand and by_brand:
                q = q.where(P.brand == brand)
            return sorted({v for v, b, st in s.execute(q) if not category or style_cat(cmap, b, st) == category})
        cats = {style_cat(cmap, b, st) for b, st in s.execute(select(P.brand, P.style_no).distinct())}
        return {"brands": col(P.brand, by_brand=False), "styles": col(P.style_no), "colors": col(P.color),
                "sizes": latest_sizes(s, brand, style, category), "quantities": col(P.quantity),
                "categories": [c for c in config.categories() if c in cats]}


def variant_filter(brand, style_no, color, size):
    return [P.brand == brand, P.style_no == style_no, P.color == color, P.size == size]


def latest_snapshot_rows(s, brand, style_no, color, size):
    """
    Is variant ki rows (saari quantities), sirf har competitor ke LATEST snapshot (competitor + brand ka max
    scraped_at) se. Pichhle run mein jo size nahi aaya, uska purana price nahi dikhta.
    """
    latest = latest_snapshots(brand)
    q = (select(P).join(latest, in_latest(latest))
         .where(*variant_filter(brand, style_no, color, size)).order_by(P.competitor_id, P.quantity))
    return latest_only(s.scalars(q))                 # do category snapshots mein same style: competitor ka naya wala


def applicable(rows, qty):
    """
    Selected qty pe kaunsa price lagega: sabse bada tier jiska quantity <= qty.
    e.g. tiers 1, 12, 72 aur qty=24 -> 12 wala price.
    """
    ok = [r for r in rows if r.quantity <= qty]
    return max(ok, key=lambda r: r.quantity) if ok else None


@app.get("/prices")
def prices(brand: str, style_no: str, color: str, size: str, quantity: int = 1):
    with Session() as s:
        by_comp = {}
        for r in latest_snapshot_rows(s, brand, style_no, color, size):
            by_comp.setdefault(r.competitor_id, []).append(r)
        rows = []
        for cid, items in by_comp.items():
            r = applicable(items, quantity)
            if r:
                rows.append({"competitor_id": cid, "competitor": NAMES.get(cid, cid),
                             "price": r.price, "tier_quantity": r.quantity,
                             "total": Decimal(r.price) * quantity,
                             "scraped_at": r.scraped_at, "product_url": r.product_url})
        rows.sort(key=lambda r: r["price"])
        ps = [Decimal(r["price"]) for r in rows]
        stats = {"lowest": min(ps), "highest": max(ps),
                 "average": (sum(ps) / len(ps)).quantize(Decimal("0.01")),
                 "median": Decimal(statistics.median(ps)).quantize(Decimal("0.01")),
                 "competitors": len(ps),
                 "latest_scraped_at": max(r["scraped_at"] for r in rows)} if ps else None
        return {"brand": brand, "style_no": style_no, "color": color, "size": size,
                "quantity": quantity, "stats": stats, "rows": rows}


@app.get("/quantity-compare")
def quantity_compare(brand: str, style_no: str, color: str, size: str):
    with Session() as s:
        out = {}
        for r in latest_snapshot_rows(s, brand, style_no, color, size):
            out.setdefault(r.competitor_id, {"competitor": NAMES.get(r.competitor_id), "prices": {}})
            out[r.competitor_id]["prices"][r.quantity] = r.price
        qtys = sorted({q for v in out.values() for q in v["prices"]})
        return {"quantities": qtys, "rows": list(out.values())}


@app.get("/history")
def history(brand: str, style_no: str, color: str, size: str, quantity: int = 1):
    with Session() as s:
        q = (select(P.competitor_id, P.scraped_at, P.price)
             .where(*variant_filter(brand, style_no, color, size), P.quantity == quantity)
             .order_by(P.scraped_at))
        return [{"competitor": NAMES.get(c, c), "scraped_at": a, "price": p} for c, a, p in s.execute(q)]


@app.get("/runs")
def runs():
    with Session() as s:
        return [{"id": r.id, "competitor": NAMES.get(r.competitor_id), "status": r.status,
                 "rows": r.rows, "errors": (r.errors or [])[:5], "started_at": r.started_at}
                for r in s.scalars(select(ScrapeRun).order_by(ScrapeRun.id.desc()).limit(50))]


@app.post("/scrape-jobs")
def manual_refresh(competitor_key: str, x_token: str = Header(default="")):
    """Manual scrape. API_TOKEN set na ho to endpoint band (403): koi default token nahi, khaali header se bhi nahi khulta."""
    if not config.API_TOKEN:
        raise HTTPException(403, "manual scrape disabled: API_TOKEN is not set")
    if not secrets.compare_digest(x_token.encode(), config.API_TOKEN.encode()):
        raise HTTPException(401, "bad token")
    threading.Thread(target=run_competitor, args=(competitor_key,), daemon=True).start()
    return {"started": competitor_key}


@app.get("/export.csv")
def export(brand: str, style_no: str, color: str, size: str, quantity: int = 1):
    d = prices(brand, style_no, color, size, quantity)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["competitor_id", "competitor", "brand", "style_no", "color", "size",
                "quantity", "tier_quantity", "unit_price", "total", "scraped_at", "product_url"])
    for r in d["rows"]:
        w.writerow([r["competitor_id"], r["competitor"], brand, style_no, color, size, quantity,
                    r["tier_quantity"], r["price"], r["total"], r["scraped_at"], r["product_url"]])
    buf.seek(0)
    return StreamingResponse(buf, media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=prices.csv"})



# ---------------- DECOINKS UI ke liye ----------------
@app.get("/competitors")
def competitors_list():
    """UI ke checkboxes: config ke saare enabled competitors."""
    return [{"id": c["id"], "name": c["name"]} for c in config.competitors()]


@app.get("/matrix")
def matrix(brand: str, style_no: str, color: str, size: str,
           competitors: str = "", quantities: str = "5,10,15,20,25,30,35,40,45,50,55,60,65,70,75,80,85,90,95,100"):
    """
    UI ki main table: rows = quantity, columns = competitors, cell = unit price us EXACT size ka.
    1. Har competitor ka latest snapshot
    2. Qty pe wo tier jiska quantity <= qty
    3. Competitor ke paas ye size na ho (ya koi tier na lage) to None: na 0, na kisi aur size ka price (UI '—' dikhata hai)
    """
    ids = [c for c in competitors.split(",") if c] or [c["id"] for c in config.competitors()]
    qtys = [int(q) for q in quantities.split(",") if q]
    by_comp = {}
    with Session() as s:
        for r in latest_snapshot_rows(s, brand, style_no, color, size):
            by_comp.setdefault(r.competitor_id, []).append(r)
    latest_at = None
    table, est = {}, {}
    for cid in ids:
        rows = by_comp.get(cid, [])
        if rows:
            at = rows[0].scraped_at
            latest_at = at if latest_at is None or at > latest_at else latest_at
        table[cid], est[cid] = {}, {}
        for q in qtys:
            hit = applicable(rows, q)                      # us size ki rows se hi tier; row na ho to None
            table[cid][q] = Decimal(hit.price) if hit else None
            est[cid][q] = bool(hit and hit.is_estimate)    # Jiffy: table se andaza (UI "~")
    return {
        "brand": brand, "style_no": style_no, "color": color, "size": size,
        "competitors": [{"id": c, "name": NAMES.get(c, c)} for c in ids],
        "rows": [{"quantity": q, "prices": [table[c][q] for c in ids], "estimates": [est[c][q] for c in ids]} for q in qtys],
        "latest_scraped_at": latest_at,
    }


# ---------------- Order comparison (static/order_compare.html) ----------------
MAX_ORDER_ITEMS = 200


def natural_key(text):
    """Style ka sort: '202' < '202LS' < '1900' (number wale hisse number ki tarah, sirf string sort nahi)."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]


@app.get("/api/catalog")
def catalog(category: str | None = None):
    """Competitors aur brands jinka data latest snapshots mein hai (order page ke dropdowns); category = sirf us category ke."""
    latest = latest_snapshots()
    q = select(P.competitor_id, P.brand, P.style_no).distinct().join(latest, in_latest(latest))
    with Session() as s:
        cmap = style_category_map(s) if category else {}
        pairs = [(c, b) for c, b, st in s.execute(q) if not category or style_cat(cmap, b, st) == category]
    return {"competitors": [comp_info(c) for c in sorted({c for c, _ in pairs})],
            "brands": sorted({b for _, b in pairs})}


@app.get("/api/catalog/styles")
def catalog_styles(brand: str, category: str | None = None):
    """Is brand ke styles (latest snapshots; category diya ho to us category ke), natural order mein."""
    latest = latest_snapshots(brand)
    with Session() as s:
        q = select(P.style_no).distinct().join(latest, in_latest(latest)).where(P.brand == brand)
        cmap = style_category_map(s) if category else {}
        return sorted({v for (v,) in s.execute(q) if not category or style_cat(cmap, brand, v) == category}, key=natural_key)


@app.get("/api/catalog/variants")
def catalog_variants(brand: str, style: str, category: str | None = None):
    """Brand + style (case-insensitive) ke colors aur sizes (latest snapshots); sizes /options wale order mein."""
    latest = latest_snapshots(brand)
    q = (select(P.color, P.size).distinct().join(latest, in_latest(latest))
         .where(P.brand == brand, func.lower(P.style_no) == style.strip().lower()))
    with Session() as s:
        if category and style_cat(style_category_map(s), brand, style.strip()) != category:
            return {"colors": [], "sizes": []}                     # ye style doosri category ka hai
        rows = list(s.execute(q))
    return {"colors": sorted({c for c, _ in rows}), "sizes": sorted({z for _, z in rows}, key=size_sort_key)}


class OrderItem(BaseModel):
    brand: str
    style: str
    color: str
    size: str
    qty: int = Field(..., ge=1)             # qty < 1 -> 422


class OrderCompareBody(BaseModel):
    competitors: list[str]
    items: list[OrderItem]


def variant_rows_by_competitor(s, brand, style, color, size, ids):
    """Exact brand + style (case-insensitive) + color + size ki latest-snapshot rows: {competitor_id: [rows by qty]}."""
    if not ids:
        return {}
    latest = latest_snapshots(brand)
    q = (select(P).join(latest, in_latest(latest))
         .where(P.brand == brand, func.lower(P.style_no) == style, P.color == color, P.size == size,
                P.competitor_id.in_(ids))
         .order_by(P.competitor_id, P.quantity))
    out = {}
    for r in latest_only(s.scalars(q)):              # do category snapshots mein same style: competitor ka naya wala
        out.setdefault(r.competitor_id, []).append(r)
    return out


# ---------- UI layout (order page ke columns: team default) ----------
LAYOUT_MAX_BYTES = 20 * 1024                        # layout_json isse chhota (< 20 KB), warna 413
LAYOUT_PAGE_RE = re.compile(r"[a-z_]{1,50}")        # page naam sirf a-z aur _


def check_layout_page(name):
    if not LAYOUT_PAGE_RE.fullmatch(name or ""):
        raise HTTPException(400, "page name sirf a-z aur _ (max 50 characters)")
    return name


class LayoutBody(BaseModel):
    page: str
    layout: dict


@app.get("/api/layout")
def get_layout(page: str):
    """Team default layout (ya null). Login: wahi Basic auth middleware."""
    check_layout_page(page)
    with Session() as s:
        row = s.scalar(select(UiLayout).where(UiLayout.page == page))
    if row is None:
        return {"layout": None}
    try:
        return {"layout": json.loads(row.layout_json)}
    except ValueError:                              # kharab text DB mein: null (page built-in default pe girta hai)
        return {"layout": None}


@app.post("/api/layout")
def save_layout(body: LayoutBody):
    """Team default save (upsert, page ke hisaab se ek row). < 20 KB, page naam [a-z_]."""
    page = check_layout_page(body.page)
    raw = json.dumps(body.layout, separators=(",", ":"), ensure_ascii=False)
    if len(raw.encode("utf-8")) >= LAYOUT_MAX_BYTES:
        raise HTTPException(413, f"layout {LAYOUT_MAX_BYTES // 1024} KB se chhota hona chahiye")
    with Session() as s:
        for attempt in (1, 2):                      # do saath POST pe unique error aaye to dusri baar update
            row = s.scalar(select(UiLayout).where(UiLayout.page == page))
            if row is None:
                s.add(UiLayout(page=page, layout_json=raw))
            else:
                row.layout_json, row.updated_at = raw, now()
            try:
                s.commit()
                break
            except IntegrityError:
                s.rollback()
                if attempt == 2:
                    raise
    return {"ok": True, "page": page}


CART_SELLERS = {c["id"] for c in config.competitors(enabled_only=False) if c.get("tier_basis") == "cart_value"}   # Ninja, ShirtSpace, Jiffy, Blankstyle


def qty1_row(rows):
    return next((r for r in rows if r.quantity == 1), None)


def cart_info(cid, items, cache):
    """
    Cart-value seller: tier poore order ke cart total se. cart_value = sum(line qty x qty-1 price) (jin lines ka price hai);
    tier = rows mein saved cart_min thresholds mein se highest jo <= cart_value (None = koi nahi / cart_min saved nahi).
    """
    value, thresholds = Decimal(0), set()
    for it in items:
        rows = cache[(it.brand, it.style.strip().lower(), it.color, it.size)].get(cid, [])
        q1 = qty1_row(rows)
        if q1 is not None:
            value += it.qty * Decimal(str(q1.price))
        thresholds |= {Decimal(str(r.cart_min)) for r in rows if r.cart_min is not None}
    return value, max((t for t in thresholds if t <= value), default=None)


def pick_row(cid, rows, qty, tier):
    """
    (row, cart_tier). Cart-value seller + line ke rows mein cart_min ho: chuna hua cart tier ka price, line ka us tier pe price na
    ho to qty-1. cart_min wali rows na ho (purani rows) ya quantity seller: pehle jaisa per-line tier (applicable).
    """
    tiers = [r for r in rows if r.cart_min is not None]
    if cid not in CART_SELLERS or not tiers:
        return applicable(rows, qty), None
    hit = next((r for r in tiers if tier is not None and Decimal(str(r.cart_min)) == tier), None)
    if hit is not None:
        return hit, tier
    return qty1_row(rows) or applicable(rows, qty), None


@app.post("/api/order-compare")
def order_compare(body: OrderCompareBody):
    """
    Har item x har competitor: us EXACT variant ka unit price. Quantity sellers (Blank Apparel, S&S): qty tak ka sabse bada tier
    (quantity <= qty). Cart-value sellers (tier_basis: cart_value): tier poore order ke cart total se, har line pe wahi tier
    (discount whole-cart pe lagta hai). Competitor ke paas wo variant na ho to None (kabhi 0 ya doosre size / color ka price nahi).
    Lines item order mein. "cart": {seller: {value, tier}} sirf cart-value sellers ka.
    """
    if len(body.items) > MAX_ORDER_ITEMS:
        raise HTTPException(422, f"max {MAX_ORDER_ITEMS} items")
    ids = list(dict.fromkeys(body.competitors))              # duplicate ids hata ke order wahi
    cache, lines = {}, []                                    # ek jaisa variant dobara query nahi hota
    with Session() as s:
        for it in body.items:
            key = (it.brand, it.style.strip().lower(), it.color, it.size)
            if key not in cache:
                cache[key] = variant_rows_by_competitor(s, *key, ids)
    carts = {cid: cart_info(cid, body.items, cache) for cid in ids if cid in CART_SELLERS}
    for it in body.items:
        key = (it.brand, it.style.strip().lower(), it.color, it.size)
        prices = {}
        for cid in ids:
            hit, tier = pick_row(cid, cache[key].get(cid, []), it.qty, carts.get(cid, (0, None))[1])
            prices[cid] = None if hit is None else {
                "unit_price": float(hit.price), "tier_qty": hit.quantity, "scraped_at": hit.scraped_at.isoformat(),
                "estimate": bool(hit.is_estimate), "cart_tier": float(tier) if tier is not None else None}
        lines.append({"prices": prices})
    cart = {cid: {"value": float(v), "tier": float(t) if t is not None else None} for cid, (v, t) in carts.items()}
    return {"competitors": [comp_info(c) for c in ids], "lines": lines, "cart": cart}
