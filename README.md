# Competitor Price Intelligence (Gildan 5000 se shuru)

8 competitors se blank apparel prices scrape karke spec wali **ek table** `competitor_price_history` mein daalta hai, roz khud chalta hai, aur dashboard pe compare dikhata hai.

## Table (spec ke mutabiq)
`competitor_id, brand, style_no, color, size, quantity, price (unit, USD), scraped_at, product_url`
- Exact SQL: `schema.sql`
- Har variant ke rows: `quantity=1` (single price) + har quantity tier (12, 72...) ka UNIT price
- Har run = naya snapshot (same `scraped_at`), purana data kabhi overwrite nahi
- Same snapshot mein duplicate row nahi (unique key + pipeline check)
- Cart-value tiers ($250 cart) kisi quantity se linked nahi -> save nahi hote, `scrape_runs.errors` mein note
- `scrape_runs` = sirf operations log (pricing data nahi)

## Competitor IDs (`config/settings.yaml`)
COMP001 Ninja · COMP002 Blank Apparel · COMP003 ShirtSpace · COMP004 Jiffy · COMP005 Blankstyle · COMP006 AllDayShirts · COMP007 Apparel N Bags · COMP008 ShirtMax

## Dashboard (spec section 7)
Brand / Style / Color / Size / Qty select -> Lowest, Highest, Average, Median, latest scrape time, competitor-wise table, quantity-wise table, history.
Selected qty pe wo tier lagta hai jiska quantity <= selected qty (24 pcs -> 12+ tier).

## Scope abhi
Gildan 5000 (G500), White + Black. Aur styles/colors: `settings.yaml` -> `target`.

## Run
```bash
pip install -r requirements.txt && playwright install chromium
python -m app.pipeline shirtspace     # ek competitor
uvicorn app.api:app --reload          # http://127.0.0.1:8000  (order page; price matrix dashboard: /dashboard)
pytest -q
```
Order page: `static/order_compare.html` (`/` ya `/order`) -> API `/api/catalog`, `/api/catalog/styles?brand=`, `/api/catalog/variants?brand=&style=`, `POST /api/order-compare`. File se khol-ne (Origin `null`) aur `http://127.0.0.1:8000` ke liye CORS allowed.
Server: `cp .env.example .env` -> `docker compose up -d --build` (api + daily worker + postgres).

## Deployment
Server pe lagane ke liye (Docker, env vars, DB restore, login, S&S IP whitelist): **DEPLOY.md**. Local dev: `.env` mein `ALLOW_NO_AUTH=1` (bina login); server pe `DASHBOARD_USER` / `DASHBOARD_PASSWORD` zaroori, warna app start nahi hoti.

## S&S Activewear (official API, scraping nahi)
- `.env` mein `SS_ACCOUNT` aur `SS_API_KEY` (HTTP Basic; kabhi print / log nahi hote). Run: `python -m app.pipeline ssapi --brand "Gildan" --limit 3`.
- COMP009 "S&S Activewear" = piecePrice (qty 1), dozenPrice (12), casePrice (qty caseQty). COMP010 "S&S (Our Cost)" = customerPrice (qty 1); sab SKUs pe khaali ho to rows nahi aur issue line "customerPrice empty — API customer pricing not enabled on account".
- Rate limit 60 requests/min: X-Rate-Limit-Remaining dekh kar ruk jaata hai. 401 = galat account / key, 403 = access nahi, 429 = limit: run ruk jaata hai, rows rollback.

## PostgreSQL
- `DATABASE_URL` set ho (e.g. `postgresql+psycopg://user:pass@host:5432/pip`) to Postgres use hota hai, warna `sqlite:///pip.db`.
- Project root ki `.env` file se apne aap load hoti hai (`.env.example` copy karo; `.env` git mein nahi jaati). Asli environment variable `.env` se upar rehta hai: PowerShell `$env:DATABASE_URL = "..."` us window mein `.env` ko override karta hai.
- Pipeline start par ek line print hoti hai: `DB: postgresql (localhost/pip)` ya `DB: SQLite pip.db (DATABASE_URL not set)`; password kabhi nahi.
- Table `schema.sql` se banti hai (pehli baar `init_db()` chalne par) aur har baar verify hoti hai.
- Purana `pip.db` copy karna: `python migrate_sqlite_to_pg.py` (dobara chalana safe, duplicate rows skip, aakhir mein counts compare).
- `tests/conftest.py` pytest ke liye `DATABASE_URL` ko temp SQLite pe force karta hai (import se pehle), isliye tests `.env` ka Postgres ya `pip.db` kabhi nahi chhute; `tests/test_db_isolation.py` ise check karta hai.
