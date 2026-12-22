"""
GitHub + deployment files: .gitignore, .dockerignore, .env.example (har env var, sirf placeholders), Dockerfile,
docker-compose.yml, DEPLOY.md, same-origin pages, aur "repo mein koi secret nahi" ka halka scan.
"""
import os
import re
from pathlib import Path

import yaml

from app import config

ROOT = config.ROOT
REQUIRED_ENV = {"DATABASE_URL", "SS_ACCOUNT", "SS_API_KEY", "DASHBOARD_USER", "DASHBOARD_PASSWORD", "BROWSER_CHANNEL",
                "ALLOW_NO_AUTH", "DB_PASSWORD", "API_TOKEN", "PROXY_URL"}


def lines(name):
    return [l.strip() for l in (ROOT / name).read_text(encoding="utf-8-sig").splitlines()]


def env_example():
    out = {}
    for line in lines(".env.example"):
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key] = value
    return out


# ---------- ignore files ----------
def test_gitignore_has_required_entries():
    got = set(lines(".gitignore"))
    for entry in (".env", "venv/", "pip.db", "*.db", "*.bak", "*.xlsx", "data/", ".scratch/", "__pycache__/", ".pytest_cache/", "*.dump"):
        assert entry in got, entry
    assert not any(l.startswith(".env.") or l == ".env*" for l in got)                # .env.example commit hota hai


def test_dockerignore_keeps_secrets_and_data_out_of_the_image():
    got = set(lines(".dockerignore"))
    assert {".env", ".git", "venv/", "pip.db", "*.db", "*.dump", ".scratch/"} <= got


# ---------- .env.example ----------
def test_env_example_lists_every_variable_with_placeholders_only():
    env = env_example()
    assert REQUIRED_ENV <= set(env)
    for key in ("BROWSER_CHANNEL", "ALLOW_NO_AUTH", "PROXY_URL"):
        assert env[key] == "", key                                                     # khaali: Linux Chromium / login on / koi proxy nahi
    for key in REQUIRED_ENV - {"BROWSER_CHANNEL", "ALLOW_NO_AUTH", "PROXY_URL"}:
        assert env[key].startswith(("your-", "change-me")) or "change-me" in env[key], (key, "placeholder nahi")
    assert not any(" #" in v for v in env.values())                                    # inline comment nahi (docker compose env_file)


def test_every_env_var_the_code_reads_is_in_env_example():
    pattern = re.compile(r"""os\.(?:getenv|environ\.get)\(\s*["']([A-Z][A-Z0-9_]+)["']|os\.environ\[\s*["']([A-Z][A-Z0-9_]+)["']""")
    used = set()
    for path in (ROOT / "app").rglob("*.py"):
        for a, b in pattern.findall(path.read_text(encoding="utf-8-sig")):
            used.add(a or b)
    assert {"DATABASE_URL", "SS_ACCOUNT", "SS_API_KEY", "DASHBOARD_USER", "BROWSER_CHANNEL"} <= used      # scan sahi chal raha hai
    assert used <= set(env_example()), used - set(env_example())


# ---------- Docker ----------
def test_dockerfile():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8-sig")
    assert text.startswith("# ") or "FROM mcr.microsoft.com/playwright/python:v1.48" in text
    assert "FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy" in text          # requirements playwright==1.48.* se match
    assert re.search(r'CMD \["uvicorn", "app\.api:app", "--host", "0\.0\.0\.0", "--port", "8000"', text)
    assert re.search(r"^\s*BROWSER_CHANNEL=\s*$|BROWSER_CHANNEL=\s*(\\|$)", text, re.M)   # Linux: khaali = Chromium
    assert not re.search(r"^\s*(COPY|ADD)\s+.*\.env", text, re.M)                  # .env image mein kabhi nahi
    assert not re.search(r"(?i)^\s*ENV\s+.*(PASSWORD|API_KEY|TOKEN|SS_ACCOUNT)", text, re.M)   # koi secret Dockerfile mein nahi
    assert "playwright==1.48." in (ROOT / "requirements.txt").read_text(encoding="utf-8-sig")


def test_compose_has_app_worker_and_postgres():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8-sig"))
    services = compose["services"]
    assert set(services) == {"db", "api", "worker"} and "pgdata" in compose["volumes"]
    assert services["db"]["image"] == "postgres:17"                                               # backup pg_dump 17 se bana: 16 mein restore fail
    assert "ports" not in services["db"]                                                           # DB bahar expose nahi
    assert "healthcheck" in services["db"]
    for name in ("api", "worker"):
        svc = services[name]
        env = svc["environment"]
        assert svc["env_file"] in (".env", [".env"]), name
        assert env["BROWSER_CHANNEL"] == ""                                                        # Linux Chromium
        assert env["DATABASE_URL"].startswith("postgresql+psycopg://pip:") and env["DATABASE_URL"].endswith("@db:5432/pip")
        assert "DB_PASSWORD" in env["DATABASE_URL"] and svc["depends_on"]["db"]["condition"] == "service_healthy"
    assert services["api"]["ports"] == ["8000:8000"]
    assert services["worker"]["command"] == "python -m app.scheduler"


# ---------- pages: same-origin ----------
def test_pages_call_the_api_same_origin():
    order = (ROOT / "static" / "order_compare.html").read_text(encoding="utf-8-sig")
    dash = (ROOT / "static" / "index.html").read_text(encoding="utf-8-sig")
    assert 'const API = "";' in order
    for name, html in (("order_compare.html", order), ("index.html", dash)):
        assert "127.0.0.1" not in html and "localhost" not in html, name
        assert not re.search(r"""fetch\(\s*["'`]https?://""", html), name
    assert "get('/options')" in dash and 'getJSON("/api/catalog")' in order


# ---------- DEPLOY.md ----------
def test_deploy_guide_covers_the_essentials():
    text = (ROOT / "DEPLOY.md").read_text(encoding="utf-8-sig")
    for needle in ("pg_restore", "pip_backup.dump", "docker compose up -d --build", "python -m app.pipeline",
                   "whitelist", "ALLOW_NO_AUTH", "DASHBOARD_USER", "BROWSER_CHANNEL", "SS_ACCOUNT", "uvicorn app.api:app",
                   "--brand", "HTTPS"):
        assert needle in text, needle
    assert "pg_restore -U pip -d pip" in text and "S&S" in text
    assert "PostgreSQL 17" in text and "Postgres 17" in text and "postgres:17" in text
    assert "Postgres 16" not in text.replace("created by Postgres 16", "") and "PostgreSQL 16" not in text     # 16 sirf purane volume ke note mein
    assert "API_TOKEN" in text and "403" in text and "no default" in text                          # API_TOKEN set na ho to /scrape-jobs band


# ---------- koi secret nahi ----------
TEXT = {".py", ".md", ".yml", ".yaml", ".txt", ".example", ".sql", ".html", ".toml", ".cfg", ".ini"}
PLACEHOLDER = re.compile(r"(?i)^(change-me|pass|password|your[-_].*|<.*>|\$\{.*|x+|\*+)$")
URL_WITH_PASSWORD = re.compile(r"""[a-z][a-z0-9+.\-]*://[^/\s:@"'`<>]+:([^@\s"'`<>/]+)@""")


def repo_text_files():
    skip = {"venv", ".venv", ".git", ".scratch", "__pycache__", ".pytest_cache", "tests"}      # tests: nakli data (u:p@h)
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for name in files:
            p = Path(dirpath, name)
            if name != ".env" and (p.suffix in TEXT or name in {"Dockerfile", ".gitignore", ".dockerignore"}) and p.stat().st_size < 3_000_000:
                yield p


def test_no_credentials_in_repo_files():
    found = [(str(p.relative_to(ROOT)), m.group(1)[:2] + "...")
             for p in repo_text_files()
             for m in URL_WITH_PASSWORD.finditer(p.read_text(encoding="utf-8", errors="ignore"))
             if not PLACEHOLDER.match(m.group(1))]
    assert found == [], found                                                            # kisi file mein URL ke saath asli password
    assert ".env" in lines(".gitignore")
    ss_check = (ROOT / "ss_check.py").read_text(encoding="utf-8-sig")
    assert 'os.environ.get("SS_ACCOUNT"' in ss_check and not re.search(r"""(SS_API_KEY|SS_ACCOUNT)\s*=\s*["'][^"']+["']""", ss_check)
