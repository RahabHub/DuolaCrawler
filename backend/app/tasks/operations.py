"""单机运维周期任务。

Author: Rahab
"""

from app.services.backups import (
    create_database_backup,
    prune_database_backups,
)
from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.operations.create_database_backup_task")
def create_database_backup_task() -> dict:
    """生成已校验的数据库备份并清理过期副本。"""
    backup = create_database_backup()
    retention = prune_database_backups()
    return {"status": "success", "backup": backup, "retention": retention}
