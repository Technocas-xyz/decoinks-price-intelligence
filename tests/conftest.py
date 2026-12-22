"""
Tests kabhi asli DB (.env ka Postgres ya pip.db) nahi chhute.
DATABASE_URL yahan, app modules import hone se PEHLE, ek temp SQLite file pe set hota hai. app/config.py ka
load_dotenv() override nahi karta (asli environment variable jeetta hai), isliye .env ka URL ab use nahi ho sakta.
IMPORTANT: is file mein `app` ya uske modules import mat karo (env set hone se pehle).
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="pip_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
# Login aur S&S credentials: tests mein kabhi asli values nahi (khaali set = load_dotenv .env se override nahi karta).
# ALLOW_NO_AUTH=1: app.api import ho sake; auth ke tests apna AUTH khud set karte hain.
os.environ.update(DASHBOARD_USER="", DASHBOARD_PASSWORD="", ALLOW_NO_AUTH="1", SS_ACCOUNT="", SS_API_KEY="", API_TOKEN="")
