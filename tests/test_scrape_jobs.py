"""
POST /scrape-jobs (manual scrape): API_TOKEN ka koi default nahi. Set na ho to endpoint band (403), warna x-token chahiye.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import api, config


class SyncThread:
    """threading.Thread ki jagah: start() seedha target chalata hai (test mein asli thread nahi)."""

    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


@pytest.fixture()
def jobs(monkeypatch):
    calls = []
    monkeypatch.setattr(api, "run_competitor", lambda key, *a: calls.append(key))
    monkeypatch.setattr(api, "threading", SimpleNamespace(Thread=SyncThread))          # sirf api module ka reference (stdlib nahi)
    return TestClient(api.app), calls


def test_no_default_token_in_code_or_env_example():
    assert config.API_TOKEN == ""                                                     # conftest API_TOKEN="" (aur code mein default nahi)
    src = Path(config.__file__).read_text(encoding="utf-8-sig")
    assert 'API_TOKEN = os.getenv("API_TOKEN", "")' in src and "change-me" not in src
    example = (config.ROOT / ".env.example").read_text(encoding="utf-8-sig")
    assert "API_TOKEN=your-" in example and "disabled (403)" in example


def test_disabled_with_403_when_token_not_set(jobs):
    client, calls = jobs
    for headers in ({}, {"x-token": ""}, {"x-token": "change-me"}, {"x-token": "anything"}):     # khaali header se bhi nahi khulta
        r = client.post("/scrape-jobs", params={"competitor_key": "ninja"}, headers=headers)
        assert r.status_code == 403, headers
        assert "API_TOKEN" in r.json()["detail"]
    assert calls == []                                                                 # koi scrape start nahi hua


def test_token_required_when_set(jobs, monkeypatch):
    client, calls = jobs
    monkeypatch.setattr(config, "API_TOKEN", "s3cr3t-token")
    for headers in ({}, {"x-token": ""}, {"x-token": "wrong"}, {"x-token": "s3cr3t-toke"}, {"x-token": "S3CR3T-TOKEN"}):
        assert client.post("/scrape-jobs", params={"competitor_key": "ninja"}, headers=headers).status_code == 401, headers
    assert calls == []
    r = client.post("/scrape-jobs", params={"competitor_key": "ninja"}, headers={"x-token": "s3cr3t-token"})
    assert r.status_code == 200 and r.json() == {"started": "ninja"} and calls == ["ninja"]


def test_login_still_applies_before_the_token(jobs, monkeypatch):
    client, calls = jobs
    monkeypatch.setattr(config, "API_TOKEN", "tok")
    monkeypatch.setattr(api, "AUTH", ("admin", "pw"))
    assert client.post("/scrape-jobs", params={"competitor_key": "ninja"}, headers={"x-token": "tok"}).status_code == 401   # dashboard login nahi
    assert calls == []
