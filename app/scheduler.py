"""
Daily auto-scrape worker. Docker ki 'worker' service ise chalati hai.
Roz settings.yaml ke daily_cron pe (default 3 AM UTC) saari enabled sites scrape hoti hain.
max_instances=1 -> agar pichla run abhi chal raha ho to naya start nahi hota.
"""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import SETTINGS
from app.db import describe_db
from app.pipeline import run_all

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

if __name__ == "__main__":
    sch = BlockingScheduler(timezone="UTC")
    sch.add_job(run_all, CronTrigger.from_crontab(SETTINGS["schedule"]["daily_cron"]),
                id="daily", max_instances=1, coalesce=True)
    logging.info(describe_db())
    logging.info("Scheduler started: %s", SETTINGS["schedule"])
    sch.start()
