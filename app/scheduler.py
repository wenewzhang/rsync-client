import os

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .i18n import t


class SyncScheduler:
    def __init__(self, db, runner):
        self.db = db
        self.runner = runner
        self.timezone = os.environ.get("TZ", "Asia/Shanghai")
        self.scheduler = BackgroundScheduler(
            timezone=self.timezone,
            job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300},
        )

    def start(self):
        self.reload()
        if not self.scheduler.running:
            self.scheduler.start()

    def shutdown(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def reload(self):
        self.scheduler.remove_all_jobs()
        for task in self.db.list_tasks():
            expression = str(task.get("schedule") or "").strip()
            if not task.get("enabled") or not expression:
                continue
            try:
                trigger = CronTrigger.from_crontab(expression, timezone=self.timezone)
            except (ValueError, TypeError):
                continue
            self.scheduler.add_job(
                self.runner.run,
                trigger,
                args=[task["id"]],
                id="task-{}".format(task["id"]),
                replace_existing=True,
            )

    def jobs(self):
        return {job.id: job for job in self.scheduler.get_jobs()}


def validate_cron(expression):
    expression = (expression or "").strip()
    if not expression:
        return None
    try:
        CronTrigger.from_crontab(expression)
    except (ValueError, TypeError) as exc:
        return t("flash.cron_invalid", error=exc)
    return None
