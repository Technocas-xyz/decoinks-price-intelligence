"""
Block se bachav (Ninja / ShirtSpace): 429 -> Retry-After (warna 60 s) wait + sirf 1 retry; 403 -> koi retry nahi; crawl_delay +- jitter;
site ka max_requests cap (summary request_cap_hit, adhura brand rollback, agla run purane-data wale brands pehle). Koi network nahi.
"""
from types import SimpleNamespace

import httpx
import pytest

from app import config, pipeline
from app.scrapers import base


@pytest.fixture()
def sleeps(monkeypatch):
    got = []
    monkeypatch.setattr(base.time, "sleep", lambda s: got.append(s))
    return got


def client_with(monkeypatch, responses, **kw):
    """httpx.Client.get ki jagah responses list (ek ek karke); robots.txt ke liye 404. calls = asli page requests."""
    calls = []

    def fake_get(self, url, **kws):
        if url.endswith("/robots.txt"):
            return SimpleNamespace(status_code=404, text="", headers={})
        calls.append(url)
        return responses.pop(0)
    monkeypatch.setattr(httpx.Client, "get", fake_get)
    return base.PoliteClient("https://x.test", **kw), calls


def resp(status, headers=None, text="ok"):
    return SimpleNamespace(status_code=status, headers=headers or {}, text=text)


def test_429_waits_retry_after_then_one_retry(monkeypatch, sleeps):
    client, calls = client_with(monkeypatch, [resp(429, {"retry-after": "120"}), resp(200)], crawl_delay=0.001)
    assert client.get("https://x.test/p").status_code == 200
    assert len(calls) == 2 and 120 in sleeps                                         # Retry-After ka wait, turant nahi


def test_429_without_header_waits_60_and_second_429_stops(monkeypatch, sleeps):
    client, calls = client_with(monkeypatch, [resp(429), resp(429), resp(200)], crawl_delay=0.001)
    with pytest.raises(base.Blocked, match="429"):
        client.get("https://x.test/p")
    assert len(calls) == 2 and sleeps.count(60) == 1                                 # sirf 1 retry, back-to-back 3 nahi


def test_retry_after_http_date():
    from email.utils import format_datetime
    from datetime import datetime, timedelta, timezone
    when = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=90), usegmt=True)
    assert 80 <= base.retry_after_seconds(resp(429, {"retry-after": when})) <= 90
    assert base.retry_after_seconds(resp(429, {"retry-after": "kal"})) == 60


@pytest.mark.parametrize("status", [403, 406])
def test_403_and_406_no_retry(monkeypatch, sleeps, status):
    client, calls = client_with(monkeypatch, [resp(status), resp(200)], crawl_delay=0.001)
    with pytest.raises(base.Blocked, match=str(status)):
        client.get("https://x.test/p")
    assert len(calls) == 1 and not [s for s in sleeps if s >= 10]                    # ek hi request, koi backoff nahi


def test_crawl_delay_with_jitter(monkeypatch, sleeps):
    client, _ = client_with(monkeypatch, [resp(200), resp(200)], crawl_delay=8, jitter=2)
    monkeypatch.setattr(base.random, "uniform", lambda a, b: b)                       # +2 s
    client.get("https://x.test/a")
    client.last_request = base.time.time()
    client.get("https://x.test/b")
    assert sleeps and 9.5 < max(sleeps) <= 10.0                                       # 8 + 2


def test_request_cap_across_clients_of_same_site(monkeypatch, sleeps):
    base.SITE_REQUESTS["COMP001"] = 0
    base.reset_run("Gildan")
    a, calls = client_with(monkeypatch, [resp(200)] * 5, crawl_delay=0.001, max_requests=3, key="COMP001")
    b = base.PoliteClient("https://x.test", crawl_delay=0.001, max_requests=3, key="COMP001")   # doosre brand ka client, same cap
    a.get("https://x.test/1")
    a.get("https://x.test/2")
    b.get("https://x.test/3")
    with pytest.raises(base.RequestCapHit):
        b.get("https://x.test/4")
    assert len(calls) == 3 and base.RUN["request_cap_hit"] == 1


def test_settings_ninja_and_shirtspace():
    ninja, ss = config.competitor("ninja"), config.competitor("shirtspace")
    assert (ninja["crawl_delay"], ninja["crawl_jitter"], ninja["max_requests"]) == (8, 2, 400)
    assert (ss["crawl_delay"], ss["crawl_jitter"], ss["max_requests"]) == (10, 2, 400)


def test_client_for_passes_delay_jitter_cap_and_key(monkeypatch):
    got = []
    monkeypatch.setattr(base, "PoliteClient", lambda *a: got.append(a))
    base.client_for(config.competitor("ninja"))
    assert got == [("https://ninjatransfers.com", False, 8, 2, 400, "COMP001")]


# ---------- pipeline: cap pe run rukta hai ----------
def test_cap_hit_stops_site_rolls_back_brand_and_summary(monkeypatch, tmp_path):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from app.db import Base, CompetitorPriceHistory as P, ScrapeRun
    from app.scrapers.base import ScrapedListing, ScrapedVariant
    engine = create_engine(f"sqlite:///{tmp_path / 'cap.db'}", future=True)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(pipeline, "Session", sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(pipeline, "init_db", lambda: None)
    cfg = {"id": "COMPX", "key": "fakecap", "name": "Fake", "adapter": "fakecap", "base_url": "https://x.test", "max_requests": 1,
           "brand_urls": {"Gildan": "https://x.test/g", "BELLA+CANVAS": "https://x.test/b"}}
    monkeypatch.setattr(config, "competitor", lambda key: cfg)
    seen = []

    def discover(c):
        seen.append(c["brand"])
        v = ScrapedVariant("1", "White", "M", regular_price="3.00")
        yield ScrapedListing("p", "https://x.test/p", "Heavy Cotton T-Shirt", variants=[v], style="5000")
        base.RUN["request_cap_hit"] = 1
        raise base.RequestCapHit("request cap 1 hit on https://x.test")
    monkeypatch.setitem(pipeline.ADAPTERS, "fakecap", SimpleNamespace(discover_and_extract=discover))
    ids = pipeline.run_competitor("fakecap")
    with sessionmaker(engine)() as s:
        runs = [s.get(ScrapeRun, i) for i in ids]
        assert list(s.scalars(select(P))) == []                                      # adhura brand rollback
    assert len(ids) == 1 and len(seen) == 1                                          # cap ke baad agla brand nahi
    assert runs[0].status == "request_cap" and any("request_cap_hit=1" in line for line in runs[0].errors)


def test_stalest_brands_first(monkeypatch, tmp_path):
    from datetime import datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db import Base, CompetitorPriceHistory as P
    engine = create_engine(f"sqlite:///{tmp_path / 's.db'}", future=True)
    Base.metadata.create_all(engine)
    with sessionmaker(engine)() as s:
        for brand, day in (("Gildan", 5), ("BELLA+CANVAS", 1)):
            s.add(P(competitor_id="COMP001", brand=brand, style_no="1", color="White", size="M", quantity=1, price=Decimal("2"),
                    scraped_at=datetime(2026, 1, day, tzinfo=timezone.utc)))
        s.commit()
    monkeypatch.setattr(pipeline, "Session", sessionmaker(engine))
    assert pipeline.stalest_first("COMP001", ["Gildan", "BELLA+CANVAS", "JERZEES"]) == ["JERZEES", "BELLA+CANVAS", "Gildan"]
