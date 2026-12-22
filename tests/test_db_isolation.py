"""Safety net: tests asli Postgres (.env) ya pip.db pe nahi chalne chahiye. Ye test tab fail hota hai jab engine SQLite nahi."""
import os
from pathlib import Path

from app import config, db


def test_engine_is_temp_sqlite_not_real_db():
    assert db.engine.dialect.name == "sqlite", f"tests ne {db.engine.dialect.name} use kiya: asli DB chhoo sakta hai!"
    assert db.Session.kw["bind"].dialect.name == "sqlite"                       # sessions bhi wahi engine
    assert config.DATABASE_URL.startswith("sqlite:///") and "postgres" not in str(db.engine.url)
    path = Path(db.engine.url.database).resolve()
    assert path != (config.ROOT / "pip.db").resolve()                           # asli pip.db nahi
    assert path.parent.name.startswith("pip_tests_")                            # conftest ki temp dir
    assert os.environ["DATABASE_URL"] == config.DATABASE_URL == db.DATABASE_URL  # .env ne override nahi kiya
