# ShirtSpace (COMP003) ka sabse naya scrape run + uske errors (DATABASE_URL wala DB, na ho to pip.db)
from sqlalchemy import select

from app.db import ScrapeRun, Session

with Session() as s:
    run = s.scalars(select(ScrapeRun).where(ScrapeRun.competitor_id == "COMP003").order_by(ScrapeRun.id.desc()).limit(1)).first()
    if run:
        print((run.id, run.competitor_id, run.status, run.rows, run.errors))
