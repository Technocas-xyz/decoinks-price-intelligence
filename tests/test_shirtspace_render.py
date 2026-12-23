"""
ShirtSpace khaali Bulk Pricing table: Playwright fallback (sirf us ek colour page ke liye). Tests mein browser nahi chalta:
fake page / fake launcher. Rendered fixture: shirtspace_t202_white_rendered.html (asli khaali White page + asli tbody, fixture ke comment mein likha).
"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config, pipeline
from app.scrapers import base, shirtspace

FX = Path(__file__).parent / "fixtures"
URL = "https://www.shirtspace.com/tultex/t-shirts/18349-tultex-t202-unisex-fine-jersey-t-shirt"
WHITE_URL = f"{URL}?variant_id=648109"


def read(name):
    return (FX / name).read_text(encoding="utf-8")


class FakeClient:
    """PoliteClient jaisa: get() fixtures deta hai; allowed / delay / last_request / blocks render ke liye."""

    def __init__(self, white_page="shirtspace_t202_white_empty.html", allowed=True):
        self.white_page, self._allowed, self.calls = white_page, allowed, []
        self.delay, self.last_request, self.blocks = 2.0, 0.0, 0

    def allowed(self, url):
        return self._allowed

    def get(self, url, **kw):
        self.calls.append(url)
        name = self.white_page if "variant_id=648109" in url else "shirtspace_t202_black.html"
        return SimpleNamespace(text=read(name), url=url)


class FakePage:
    def __init__(self, html=None, status=200, wait_error=None):
        self.html, self.status, self.wait_error = html or read("shirtspace_t202_white_rendered.html"), status, wait_error
        self.gone, self.waited, self.events = [], [], []

    def goto(self, url, wait_until=None, timeout=None):
        self.events.append(("goto", url))
        self.gone.append(url)
        return SimpleNamespace(status=self.status)

    def wait_for_function(self, js, timeout=None):
        self.waited.append((js, timeout))
        if self.wait_error:
            raise self.wait_error

    def content(self):
        return self.html


@pytest.fixture()
def browser(monkeypatch):
    """
    Renderer._launch ko fake page se badlo (browser nahi chalta). closed = kitni baar browser band hua,
    launches = kitni baar start try hua, run(client) = ek Tultex T202 product ka discover_and_extract (render_empty_tables = True).
    """
    state = SimpleNamespace(page=FakePage(), closed=0, launches=0, error=None, client=None)

    def launch(self):
        state.launches += 1
        if state.error:
            raise state.error
        return (lambda: setattr(state, "closed", state.closed + 1)), state.page

    def run(client, **cfg):
        state.client = client
        base.reset_run("Tultex")
        return list(shirtspace.discover_and_extract({"product_urls": [URL], "render_empty_tables": True, **cfg}))

    state.run = run
    monkeypatch.setattr(shirtspace, "client_for", lambda cfg: state.client)
    monkeypatch.setattr(shirtspace.Renderer, "_launch", launch)
    monkeypatch.setattr(shirtspace.time, "sleep", lambda s: None)
    return state


def issues():
    return base.RUN["issues"]


# ---------- fallback chalta hai ----------
def test_empty_white_page_is_rendered_and_parsed_with_same_parser(browser):
    client = FakeClient()
    listings = browser.run(client)
    assert client.calls == [URL, WHITE_URL]                       # normal fetch pehle; browser sirf White ke liye
    assert browser.page.gone == [WHITE_URL] and browser.launches == 1 and browser.closed == 1
    assert {v.color_raw for v in listings[0].variants} == {"Black", "White"}
    white = [v for v in listings[0].variants if v.color_raw == "White"]
    assert white and {v.size_raw for v in white} >= {"XS", "M", "XL", "2XL", "3XL"}
    rows, _ = pipeline.rows_for_listing({"id": "COMP003", "brand": "Tultex"}, listings[0], datetime(2024, 1, 1))
    one = {r["size"]: str(r["price"]) for r in rows if r["quantity"] == 1 and r["color"] == "White"}
    assert one == {"XS": "3.66", "S": "3.66", "M": "3.66", "L": "3.66", "XL": "3.66", "2XL": "7.18", "3XL": "9.61"}
    assert not any("khaali hai" in i for i in issues())           # ab khaali nahi
    assert issues() == ["ShirtSpace Playwright fallback: 1 pages render kiye (cap 50), 1 mein table bhari, 0 ab bhi khaali "
                        "(khaali tables total 1)"]


def test_waits_for_filled_bulk_table_max_15_seconds(browser):
    browser.run(FakeClient())
    js, timeout = browser.page.waited[0]
    assert timeout == 15000 and "Guest" in js and "tbody" in js     # Bulk Pricing table ki tbody mein cells
    assert shirtspace.empty_price_table(read("shirtspace_t202_white_empty.html"))
    rendered = read("shirtspace_t202_white_rendered.html")
    assert not shirtspace.empty_price_table(rendered)
    assert shirtspace.parse_price_table(rendered)[0] == ("XS-XL", "3.66", [("250", "3.66"), ("1000", "3.66"), ("2500", "3.56"), ("5000", "3.23")])


def test_filled_pages_never_open_the_browser(browser):
    listings = browser.run(FakeClient(white_page="shirtspace_t202_black.html"))      # dono colour pages mein rows
    assert browser.launches == 0 and browser.page.gone == []
    assert {v.color_raw for v in listings[0].variants} == {"Black", "White"} and issues() == []


def test_disabled_by_default_and_in_settings():
    """Fallback band (bulk table cart ke baad bharti hai, browser se nahi): code maujood, settings mein render_empty_tables: false."""
    assert shirtspace.make_renderer(FakeClient(), {}) is None                 # product_urls / purane tests: browser nahi
    cfg = config.competitor("shirtspace")
    assert cfg["render_empty_tables"] is False and shirtspace.make_renderer(FakeClient(), cfg) is None
    r = shirtspace.make_renderer(FakeClient(), {**cfg, "render_empty_tables": True})
    assert r is not None and r.cap == 50 and r.wait_ms == 15000


def test_default_cap_and_wait():
    assert shirtspace.RENDER_CAP == 50 and shirtspace.RENDER_WAIT_SECONDS == 15


# ---------- purana behaviour (issue logged, rows nahi) ----------
def test_timeout_keeps_todays_behaviour(browser):
    browser.page = FakePage(wait_error=TimeoutError("table nahi bhari"))
    listings = browser.run(FakeClient())
    assert {v.color_raw for v in listings[0].variants} == {"Black"}
    assert any("browser se bhi table nahi bhari (TimeoutError)" in i for i in issues())
    assert any(i.endswith("White rows nahi bane") and "khaali hai" in i for i in issues())
    assert issues()[-1] == ("ShirtSpace Playwright fallback: 1 pages render kiye (cap 50), 0 mein table bhari, 1 ab bhi khaali "
                            "(khaali tables total 1)")
    assert browser.closed == 1


def test_playwright_not_available_keeps_todays_behaviour(browser):
    browser.error = ImportError("No module named 'playwright'")
    listings = browser.run(FakeClient())
    assert {v.color_raw for v in listings[0].variants} == {"Black"}
    assert any("Playwright fallback chal nahi saka (ImportError" in i for i in issues())
    assert any("khaali hai" in i for i in issues())
    assert browser.page.gone == [] and browser.launches == 1               # ek hi baar try, baar baar nahi


def test_rendered_page_still_empty_is_not_used(browser):
    browser.page = FakePage(html=read("shirtspace_t202_white_empty.html"))   # wait pass hua par table khaali
    listings = browser.run(FakeClient())
    assert {v.color_raw for v in listings[0].variants} == {"Black"} and any("khaali hai" in i for i in issues())
    assert "0 mein table bhari, 1 ab bhi khaali" in issues()[-1]


# ---------- politeness ----------
@pytest.mark.parametrize("status", [403, 406, 429])
def test_block_status_stops_the_site(browser, status):
    browser.page = FakePage(status=status)
    client = FakeClient()
    with pytest.raises(base.Blocked, match=str(status)):
        browser.run(client)
    assert client.blocks == 1 and browser.closed == 1                     # browser band, agla page nahi


def test_robots_disallow_means_no_render(browser):
    client = FakeClient(allowed=False)
    listings = browser.run(client)
    assert browser.launches == 0 and browser.page.gone == []
    assert any("robots.txt" in i for i in issues()) and {v.color_raw for v in listings[0].variants} == {"Black"}


def test_crawl_delay_before_each_render_one_page_at_a_time(browser, monkeypatch):
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        browser.page.events.append(("sleep", round(s, 1)))

    monkeypatch.setattr(shirtspace.time, "sleep", fake_sleep)
    client = FakeClient()
    client.last_request = shirtspace.time.time()                           # abhi abhi request hui thi
    r = shirtspace.Renderer(client, cap=5, wait_seconds=15)
    html = read("shirtspace_t202_white_empty.html")
    r.fill(WHITE_URL, html)
    r.fill(f"{URL}?variant_id=111", html)
    assert [e[0] for e in browser.page.events] == ["sleep", "goto", "sleep", "goto"]    # har goto se pehle delay, ek ek karke
    assert sleeps[0] > 1.5 and sleeps[1] > 1.5                             # crawl delay (client.delay = 2 s)


def test_cap_of_pages_per_run(browser):
    r = shirtspace.Renderer(FakeClient(), cap=2, wait_seconds=15)
    html = read("shirtspace_t202_white_empty.html")
    base.reset_run("Tultex")
    results = [r.fill(f"{URL}?variant_id={i}", html) for i in range(4)]
    assert len(browser.page.gone) == 2 and r.rendered == 2 and r.recovered == 2
    assert [shirtspace.empty_price_table(x) for x in results] == [False, False, True, True]
    assert sum("cap 2" in i for i in issues()) == 1                        # cap ki baat ek hi baar
    r.finish()
    assert "2 pages render kiye (cap 2), 2 mein table bhari, 2 ab bhi khaali (khaali tables total 4)" in issues()[-1]
    assert browser.closed == 1
