"""Config load karta hai: settings.yaml + environment variables."""
import os
import re
from pathlib import Path
from urllib.parse import urljoin

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")        # sabse pehle: DATABASE_URL waghera .env se. override=False: asli env variable jeetta hai


def load_yaml(name):
    """config/<name> padho. utf-8-sig: file ke shuru mein BOM ho to bhi YAML parse ho jaye."""
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8-sig"))


SETTINGS = load_yaml("settings.yaml")
# Brand-wise: {brand: {site naam (lowercase) -> canonical style_no}} (config/style_aliases.yaml)
STYLE_ALIASES = {brand: {str(k).lower(): str(v) for k, v in (table or {}).items()}
                 for brand, table in load_yaml("style_aliases.yaml").items()}

def database_url(raw):
    """
    DATABASE_URL env value -> SQLAlchemy URL. Khaali / set nahi -> sqlite:///pip.db (purana behaviour).
    'postgres://' / 'postgresql://' ko 'postgresql+psycopg://' banao (psycopg3 driver; psycopg2 install nahi hai).
    """
    raw = (raw or "").strip()
    if not raw:
        return f"sqlite:///{ROOT / 'pip.db'}"
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix):]
    return raw


DATABASE_URL = database_url(os.getenv("DATABASE_URL"))
DATABASE_URL_SET = bool((os.getenv("DATABASE_URL") or "").strip())   # env ya .env mein diya gaya? (sirf label ke liye)
PROXY_URL = os.getenv("PROXY_URL")            # Jiffy ke liye
API_TOKEN = os.getenv("API_TOKEN", "")            # POST /scrape-jobs ka x-token. Khaali = endpoint band (403), koi default nahi
BROWSER_CHANNEL = os.getenv("BROWSER_CHANNEL", "msedge") or None   # Playwright: "msedge" (Windows dev), khaali = bundled Chromium (Linux / Docker)
DASHBOARD_USER = os.getenv("DASHBOARD_USER", "")                   # HTTP Basic login: saare pages + routes
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
ALLOW_NO_AUTH = os.getenv("ALLOW_NO_AUTH", "").strip() == "1"      # 1 = bina login chalao (sirf local dev)


def competitors(enabled_only=True):
    items = SETTINGS["competitors"]
    return [c for c in items if c.get("enabled")] if enabled_only else items


def competitor(key):
    return next(c for c in SETTINGS["competitors"] if c["key"] == key)


def brand_names():
    """settings.yaml target.brands ke naam, order wahi: ['Gildan', 'BELLA+CANVAS']."""
    return [b["name"] for b in SETTINGS["target"]["brands"]]


def brand_cfg(cfg, brand):
    """
    Competitor config ka ek brand wala copy: brand, brand_url (brand_urls se) aur product_urls (agar diye hon).
    Site pe us brand ka brand_url na ho to None (us brand ka run skip).
    """
    url = (cfg.get("brand_urls") or {}).get(brand)
    urls = (cfg.get("product_urls") or {}).get(brand) if isinstance(cfg.get("product_urls"), dict) else None
    if not url and not urls:
        return None
    out = {**cfg, "brand": brand, "brand_url": url, "product_urls": urls}
    extra = category_url_entries(cfg, brand, url)
    if extra:
        out["extra_urls"] = extra                     # [{"url", "categories"}]: brand_url ke saath crawl (scrapers.base.crawl_brand_listing)
    return out


def brand_slug(cfg, brand_url):
    """Brand ka us site ka slug, brand_url se (competitor ka brand_slug_re ka pehla group): ".../gildan/t-shirts" -> "gildan". Na mile to None."""
    m = re.search(cfg["brand_slug_re"], brand_url or "") if cfg.get("brand_slug_re") else None
    return m.group(1) if m else None


def category_url_entries(cfg, brand, brand_url):
    """
    Phase 12: competitor ke category_urls se is brand ke category pages -> [{"url": absolute, "categories": [..]}].
      category_urls.template: {Category: "/{brand}/sweatshirts"}  ({brand} = brand_slug)
      category_urls[<Brand>]: {Category: url}  per-brand override (slug alag ho); None = us brand ke liye is category ka page nahi
    Ek URL do categories serve kare (sweatshirts page: Hoodies + Sweatshirts) to ek hi entry (ek hi baar crawl).
    """
    spec = cfg.get("category_urls") or {}
    slug = brand_slug(cfg, brand_url)
    per_cat = {}
    for category, tpl in (spec.get("template") or {}).items():
        if slug and tpl:
            per_cat[category] = tpl.replace("{brand}", slug)
    for category, tpl in (spec.get(brand) or {}).items():
        if tpl:
            per_cat[category] = tpl.replace("{brand}", slug or "")
        else:
            per_cat.pop(category, None)
    entries = {}
    for category, tpl in per_cat.items():
        entries.setdefault(urljoin(cfg.get("base_url", "").rstrip("/") + "/", tpl), []).append(category)
    return [{"url": u, "categories": c} for u, c in entries.items()]


def categories():
    """settings.yaml target.categories: ['T-Shirt', 'Hoodies', ...] (--category / UI dropdown isi order mein)."""
    return SETTINGS["target"].get("categories") or ["T-Shirt"]
