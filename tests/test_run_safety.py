"""
Run safety: (1) ek page ka timeout/5xx poora run nahi rokta, (2) failed/blocked run ka adhura snapshot save nahi hota.
DB test in-memory SQLite pe chalta hai (pip.db ko chhuta nahi).
"""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app import pipeline
from app.db import Base, CompetitorPriceHistory, ScrapeRun
from app.scrapers import base, blankapparel, shirtspace

FX = Path(__file__).parent / "fixtures"
SS_URL = "https://www.shirtspace.com/gildan/t-shirts/1265-gildan-g800-50-50-5-6-oz-t-shirt"


def read(name):
    return (FX / name).read_text(encoding="utf-8")


def test_gave_up_error_says_why(monkeypatch):
    # 503 x3 -> HTTPError mein wajah ('HTTP 503') dikhni chahiye (pehle sirf 'gave up after retries' tha)
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, **kw: SimpleNamespace(status_code=503, text=""))
    monkeypatch.setattr(base.time, "sleep", lambda s: None)
    client = base.PoliteClient("https://x.test")
    with pytest.raises(httpx.HTTPError, match="HTTP 503"):
        client.get("https://x.test/p")


def test_shirtspace_variant_page_failure_does_not_stop_run(monkeypatch):
    # Bug: ?variant_id=59005 (Black) pe 'gave up after retries' -> pura run 'failed'. Ab: Black skip, White rows, agla product.
    white = read("shirtspace_white.html")

    class FakeClient:
        def get(self, url, **kw):
            if "variant_id=" in url:
                raise httpx.HTTPError(f"gave up after retries (ReadTimeout): {url}")
            return SimpleNamespace(text=white, url=url)

    monkeypatch.setattr(shirtspace, "client_for", lambda cfg: FakeClient())
    base.reset_run()
    cfg = {"product_urls": [SS_URL, SS_URL.replace("1265", "1266")]}
    listings = list(shirtspace.discover_and_extract(cfg))
    assert len(listings) == 2                                     # dusra product bhi scrape hua
    assert {v.color_raw for v in listings[0].variants} == {"White"}
    assert any("variant_id=57637" in i and "skipped" in i for i in base.RUN["issues"])


def test_blocked_still_stops_run(monkeypatch):
    # 403/406/429 (Blocked) try_get se nahi pakda jaata: run rukna chahiye
    class Blocking:
        def get(self, url, **kw):
            raise base.Blocked("403 x3")

    with pytest.raises(base.Blocked):
        base.try_get(Blocking(), "https://x.test/p")


@pytest.fixture()
def memdb(monkeypatch):
    """pipeline ko in-memory DB + fake competitor config do."""
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(pipeline, "Session", session)
    monkeypatch.setattr(pipeline, "init_db", lambda: None)
    monkeypatch.setattr(pipeline.config, "competitor",          # sirf Gildan ka brand_url: ek hi run chale
                        lambda key: {"id": "COMP999", "name": "Test", "adapter": "fake",
                                     "brand_urls": {"Gildan": "https://x.test/gildan"}})
    return session


def ba_listing():
    """Fixture se ek asli listing (Blank Apparel 5000, White/Black)."""
    return blankapparel.parse_options("https://x.test/gildan/5000-heavy", "1",
                                      json.loads(read("blankapparel_options.json")), style="5000")


def counts(session):
    """(price rows, latest run status, latest run rows, errors)."""
    with session() as s:
        n = s.scalar(select(func.count()).select_from(CompetitorPriceHistory))
        run = s.scalars(select(ScrapeRun).order_by(ScrapeRun.id.desc())).first()
        return n, run.status, run.rows, run.errors


def test_failed_run_rolls_back_rows(memdb, monkeypatch):
    def gen(cfg):
        yield ba_listing()
        raise RuntimeError("site ne beech mein jawab dena band kar diya")

    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=gen))
    pipeline.run_competitor("fake")
    n, status, rows, errors = counts(memdb)
    assert status == "failed" and n == 0 and rows == 0          # adhura snapshot DB mein nahi
    assert any(e.startswith("rolled back 48 rows") for e in errors)


def test_blocked_run_rolls_back_rows(memdb, monkeypatch):
    def gen(cfg):
        yield ba_listing()
        raise base.Blocked("403 x3 on https://x.test")

    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=gen))
    pipeline.run_competitor("fake")
    n, status, rows, _ = counts(memdb)
    assert status == "blocked" and n == 0 and rows == 0


def test_success_run_commits_rows(memdb, monkeypatch):
    monkeypatch.setitem(pipeline.ADAPTERS, "fake", SimpleNamespace(discover_and_extract=lambda cfg: iter([ba_listing()])))
    pipeline.run_competitor("fake")
    n, status, rows, _ = counts(memdb)
    assert status == "success" and n == rows == 48
