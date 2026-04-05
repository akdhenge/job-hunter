import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

_scheduler = AsyncIOScheduler(timezone="UTC")


def setup_scheduler(scan_func):
    """Register and start the periodic job scan."""
    interval_hours = int(os.getenv("SCAN_INTERVAL_HOURS", "8"))

    _scheduler.add_job(
        scan_func,
        IntervalTrigger(hours=interval_hours),
        id="periodic_scan",
        replace_existing=True,
        name=f"Job scan every {interval_hours}h",
    )
    _scheduler.start()
    print(f"[scheduler] Scan scheduled every {interval_hours} hours")


def shutdown_scheduler():
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
