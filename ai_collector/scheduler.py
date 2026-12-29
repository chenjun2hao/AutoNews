from apscheduler.schedulers.blocking import BlockingScheduler
from .service import fetch_source, sync_sources

def run_scheduler(sources):
    sync_sources(sources)
    scheduler = BlockingScheduler(timezone="UTC")
    for cfg in sources:
        if not cfg.get("enabled", True):
            continue
        scheduler.add_job(
            fetch_source, "interval",
            seconds=max(60, int(cfg.get("update_interval", 3600))),
            args=[cfg],
            id=cfg["source_id"],
            replace_existing=True,
            max_instances=1,
            coalesce=True
        )
    print(f"Scheduler started with {sum(1 for s in sources if s.get('enabled', True))} enabled sources.")
    scheduler.start()
