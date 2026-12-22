# Deploying Competitor Price Intelligence

What runs: a web app (dashboard at `/dashboard`, order comparison page at `/`, JSON API under `/api/...`), a daily scrape
worker, and a PostgreSQL database. The app scrapes competitor sites politely (robots.txt, delays, stops on 403/406/429)
and uses the official S&S Activewear API. Nothing here logs in to any competitor site.

## 1. Requirements

| | Docker route (recommended) | Without Docker |
|---|---|---|
| OS | any Linux server with Docker | Linux / Windows / macOS |
| Software | Docker Engine + Compose v2 (`docker compose version`) | Python 3.10+, PostgreSQL 17 (server and client tools `pg_restore`, `psql`, version 17 or newer) |
| Network | outbound HTTPS; inbound TCP 8000 (or a reverse proxy) | same |
| Disk | ~1 GB image + database | ~200 MB + database |

Playwright / Chromium is only used by the (currently disabled) browser-based competitors. The Docker image already contains it.

## 2. Environment variables

Copy `.env.example` to `.env` and fill it in. **`.env` must never be committed** (it is in `.gitignore`).

| Variable | Required | Meaning |
|---|---|---|
| `DB_PASSWORD` | Docker | Postgres password. Letters and digits only (it is placed inside a URL). |
| `DATABASE_URL` | no Docker | `postgresql+psycopg://user:password@host:5432/pip`. Empty = local SQLite file `pip.db`. With Docker it is set automatically. |
| `DASHBOARD_USER`, `DASHBOARD_PASSWORD` | **yes** | HTTP Basic login for every page and API route. |
| `ALLOW_NO_AUTH` | no | `1` = run without login. **Local development only.** Without the two variables above and without this, the app refuses to start. |
| `API_TOKEN` | to use manual scrape | Token (header `x-token`) for `POST /scrape-jobs`. **Set a long random value.** There is no default: if it is not set, `POST /scrape-jobs` is disabled and always answers 403. The daily worker does not need it. |
| `SS_ACCOUNT`, `SS_API_KEY` | for S&S | S&S Activewear account number and API key. |
| `BROWSER_CHANNEL` | no | Playwright browser. **Leave empty on Linux/Docker** (bundled Chromium). `msedge` only on a Windows machine with Edge. |
| `PROXY_URL` | no | Optional proxy used for Jiffy. |

## 3. Run with Docker

```bash
cp .env.example .env          # then edit .env: DB_PASSWORD, DASHBOARD_USER, DASHBOARD_PASSWORD, API_TOKEN, SS_*
docker compose up -d --build
docker compose ps             # db (healthy), api, worker should be Up
docker compose logs -f api    # first line shows the database in use, e.g. "DB: postgresql (db/pip)"
```

Open `http://<server>:8000/` and sign in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.
`http://<server>:8000/dashboard` is the price-matrix dashboard.

Services: `db` (Postgres 17, data in the `pgdata` volume, not exposed), `api` (uvicorn on `0.0.0.0:8000`),
`worker` (daily scrape at 03:00 UTC, see `schedule.daily_cron` in `config/settings.yaml`).

Update after a code change: `git pull && docker compose up -d --build`.

## 4. Restore the database backup (`pip_backup.dump`)

The backup is a PostgreSQL custom-format dump (`pg_dump -Fc`) made with pg_dump 17. It can only be restored into
PostgreSQL **17 or newer**: a dump from a newer version fails on an older server, which is why the compose file uses
`postgres:17`. Restore it into the empty `pip` database:

```bash
docker compose up -d db
docker compose cp pip_backup.dump db:/tmp/pip_backup.dump
docker compose exec db pg_restore -U pip -d pip --no-owner --clean --if-exists /tmp/pip_backup.dump
docker compose exec db rm /tmp/pip_backup.dump
docker compose up -d
```

Check it worked (row counts per competitor and brand):

```bash
docker compose exec db psql -U pip -d pip -c "select competitor_id, brand, count(*) from competitor_price_history group by 1,2 order by 1,2;"
```

Without Docker (database `pip` and its user must exist: `createdb -U postgres pip`):

```bash
pg_restore --no-owner --clean --if-exists -d "postgresql://pip:YOUR_PASSWORD@localhost:5432/pip" pip_backup.dump
```

`pg_restore` may print "does not exist, skipping" notices on a fresh database. That is normal. The app also creates and
verifies its tables from `schema.sql` on start, so an empty database works too (you just have no history yet).

Make a new backup any time:

```bash
docker compose exec db pg_dump -U pip -Fc -f /tmp/pip_backup.dump pip
docker compose cp db:/tmp/pip_backup.dump ./pip_backup.dump
```

## 5. Run without Docker

```bash
python3 -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install --with-deps chromium                 # only if you enable the browser-based competitors
cp .env.example .env                                     # edit it: DATABASE_URL, DASHBOARD_*, API_TOKEN, SS_*
uvicorn app.api:app --host 0.0.0.0 --port 8000           # web app
python -m app.scheduler                                  # daily scrape worker (separate process)
```

Run both as services (systemd, supervisor, ...). On Windows keep `BROWSER_CHANNEL=msedge` or empty.

## 6. Put HTTPS in front

HTTP Basic sends the password with every request, so serve the app over HTTPS. Example Caddy file:

```
prices.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

## 7. Run a scrape

Inside Docker prefix with `docker compose exec api`; without Docker run from the project folder.

```bash
python -m app.pipeline <site> --brand "Gildan" --limit 3     # quick test: 3 products
python -m app.pipeline <site> --brand "Gildan"               # full brand
python -m app.pipeline <site>                                # all brands of one site
python -m app.pipeline                                       # every enabled site, every brand (what the worker does daily)
```

Sites: `ninja`, `blankapparel`, `shirtspace`, `jiffy`, `blankstyle`, `ssapi` (S&S API).
Brands: Gildan, BELLA+CANVAS, JERZEES, Comfort Colors, Next Level, Hanes, Port & Company, Shaka Wear, Smart Blanks,
Lane Seven, Tultex, Fruit of the Loom, LAT. Each run prints a `summary:` line (t-shirts found, rows, unmatched, issues).
A blocked site (403/406/429) stops that site's run and the partial data is rolled back; nothing is bypassed.

## 8. S&S Activewear API: IP whitelist

The S&S API only accepts requests from IP addresses that S&S has approved. **Before the first S&S run, send the server's
public IP to S&S (your rep / API support) and ask for it to be whitelisted**; otherwise you get 401 or 403 even with a
correct account and key. Check from the server:

```bash
docker compose exec api python ss_check.py       # without Docker: python ss_check.py
```

It prints only lengths and status codes (never the key). "with auth: 200" means the account, key and IP are fine.
401 = wrong account number / key or IP not whitelisted, 403 = access not enabled, 429 = rate limit (60 requests/minute;
the app already slows down). If `customerPrice` stays empty, S&S has not enabled API customer pricing on the account
and the run says so ("S&S (Our Cost)" gets no rows).

## 9. Tests

```bash
pip install -r requirements.txt && pytest -q
```

Tests use a temporary SQLite database and saved JSON/HTML fixtures. They never touch your database, the network or real credentials.

## 10. Troubleshooting

- **App exits with "DASHBOARD_USER / DASHBOARD_PASSWORD set nahi..."**: set both in `.env`.
- **Browser keeps asking for a login**: wrong `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.
- **`db` container restarts with "database files are incompatible with server"**: that machine already has a data volume created by Postgres 16. On a fresh deployment this cannot happen. If the data is disposable: `docker compose down -v` (this deletes the database), then `up -d` and restore the backup again.
- **`POST /scrape-jobs` answers 403**: `API_TOKEN` is not set. Set it in `.env`, restart, and send it as header `x-token`.
- **`docker compose` says "set DB_PASSWORD in .env"**: add `DB_PASSWORD=` to `.env`.
- **Which database am I on?** The first log line of the api / a pipeline run: `DB: postgresql (host/db)` or `DB: SQLite pip.db`.
