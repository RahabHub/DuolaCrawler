"""MySQL 单机备份、完整性校验与恢复保护。

Author: Rahab
"""

import gzip
import hashlib
import json
import os
import shutil
# 固定参数列表调用数据库客户端，不启用 shell。
import subprocess  # nosec B404
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from app.config import settings


Runner = Callable[..., object]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_dump(path: Path) -> bool:
    try:
        with gzip.open(path, "rb") as stream:
            head = stream.read(128 * 1024)
    except (OSError, EOFError):
        return False
    return bool(head) and (
        b"MySQL dump" in head
        or b"CREATE TABLE" in head
        or b"INSERT INTO" in head
    )


def create_database_backup(
    *,
    backup_dir: str | Path | None = None,
    database_name: str | None = None,
    database_host: str | None = None,
    database_port: int | None = None,
    database_user: str | None = None,
    database_password: str | None = None,
    now: datetime | None = None,
    runner: Runner = subprocess.run,
) -> dict:
    """调用 mysqldump 生成压缩备份，并以校验清单原子落盘。"""
    current = now or datetime.now()
    target_dir = Path(backup_dir or settings.BACKUP_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    db_name = database_name or settings.DB_NAME
    host = database_host or settings.DB_HOST
    port = int(database_port or settings.DB_PORT)
    user = database_user or settings.DB_USER
    password = (
        settings.DB_PASSWORD if database_password is None else database_password
    )
    filename = f"{db_name}-{current.strftime('%Y%m%d-%H%M%S')}.sql.gz"
    final_path = target_dir / filename
    partial_path = target_dir / f"{filename}.partial"
    raw_partial_path = target_dir / f"{filename.removesuffix('.gz')}.partial"
    manifest_path = target_dir / f"{filename}.json"
    temporary_manifest = manifest_path.with_suffix(".json.partial")
    command = [
        settings.MYSQLDUMP_PATH,
        "--host", host,
        "--port", str(port),
        "--user", user,
        "--single-transaction",
        "--quick",
        "--routines",
        "--events",
        "--default-character-set=utf8mb4",
        db_name,
    ]
    environment = os.environ.copy()
    environment["MYSQL_PWD"] = password

    try:
        # 子进程只能可靠地写普通文件句柄；压缩必须由父进程完成，否则在
        # Windows 上会绕过 GzipFile 的编码层，生成扩展名正确但内容损坏的文件。
        with raw_partial_path.open("wb") as stream:
            completed = runner(
                command,
                stdout=stream,
                stderr=subprocess.PIPE,
                env=environment,
                check=False,
            )
        if int(getattr(completed, "returncode", 1)) != 0:
            error = getattr(completed, "stderr", b"") or b""
            raise RuntimeError(
                "mysqldump 执行失败: "
                + error.decode("utf-8", errors="replace")[:500]
            )
        with raw_partial_path.open("rb") as source, gzip.open(
            partial_path,
            "wb",
            compresslevel=6,
        ) as destination:
            shutil.copyfileobj(source, destination, length=1024 * 1024)
        if not _validate_dump(partial_path):
            raise RuntimeError("备份文件未通过 SQL 内容校验")
        os.replace(partial_path, final_path)
        checksum = _sha256(final_path)
        manifest = {
            "database": db_name,
            "created_at": current.isoformat(),
            "filename": filename,
            "size_bytes": final_path.stat().st_size,
            "sha256": checksum,
            "verified": True,
        }
        temporary_manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary_manifest, manifest_path)
        return {"status": "success", "path": str(final_path), **manifest}
    except Exception:
        partial_path.unlink(missing_ok=True)
        temporary_manifest.unlink(missing_ok=True)
        raise
    finally:
        raw_partial_path.unlink(missing_ok=True)


def inspect_backup_health(
    backup_dir: str | Path | None = None,
    *,
    now: datetime | None = None,
    stale_after: timedelta = timedelta(hours=26),
) -> dict:
    """检查最新备份的新鲜度、清单和校验和。"""
    current = now or datetime.now()
    target_dir = Path(backup_dir or settings.BACKUP_DIR).resolve()
    backup_paths = sorted(target_dir.glob("*.sql.gz"), reverse=True)
    if not backup_paths:
        return {
            "status": "missing",
            "verified": False,
            "latest_backup_at": None,
            "age_seconds": None,
        }
    latest = backup_paths[0]
    manifest_path = target_dir / f"{latest.name}.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        created_at = datetime.fromisoformat(manifest["created_at"])
        verified = (
            bool(manifest.get("verified"))
            and manifest.get("sha256") == _sha256(latest)
            and _validate_dump(latest)
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        created_at = datetime.fromtimestamp(latest.stat().st_mtime)
        verified = False
    age_seconds = max(0, int((current - created_at).total_seconds()))
    status = (
        "healthy"
        if verified and age_seconds <= int(stale_after.total_seconds())
        else "degraded"
    )
    return {
        "status": status,
        "verified": verified,
        "latest_backup_at": created_at.isoformat(),
        "age_seconds": age_seconds,
        "path": str(latest),
        "size_bytes": latest.stat().st_size,
    }


def prune_database_backups(
    backup_dir: str | Path | None = None,
    *,
    now: datetime | None = None,
    retention_days: int | None = None,
    minimum_copies: int | None = None,
) -> dict[str, int]:
    """清理超过保留期的备份，同时始终保留最近若干份。"""
    current = now or datetime.now()
    target_dir = Path(backup_dir or settings.BACKUP_DIR).resolve()
    keep_days = int(retention_days or settings.BACKUP_RETENTION_DAYS)
    keep_count = int(minimum_copies or settings.BACKUP_MIN_COPIES)
    backups = sorted(target_dir.glob("*.sql.gz"), reverse=True)
    removed = 0
    for index, backup_path in enumerate(backups):
        if index < keep_count:
            continue
        manifest_path = target_dir / f"{backup_path.name}.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            created_at = datetime.fromisoformat(manifest["created_at"])
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            created_at = datetime.fromtimestamp(backup_path.stat().st_mtime)
        if current - created_at <= timedelta(days=keep_days):
            continue
        backup_path.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        removed += 1
    return {"removed": removed, "retained": len(backups) - removed}


def restore_database_backup(
    backup_path: str | Path,
    *,
    confirm_database_name: str,
    database_name: str | None = None,
    database_host: str | None = None,
    database_port: int | None = None,
    database_user: str | None = None,
    database_password: str | None = None,
    runner: Runner = subprocess.run,
) -> dict:
    """校验备份后恢复数据库；必须显式输入目标数据库名称确认。"""
    db_name = database_name or settings.DB_NAME
    if confirm_database_name != db_name:
        raise ValueError("确认数据库名称不匹配，已拒绝恢复")
    source_path = Path(backup_path).resolve()
    if not source_path.is_file() or source_path.suffixes[-2:] != [".sql", ".gz"]:
        raise ValueError("备份文件不存在或格式不正确")
    manifest_path = source_path.parent / f"{source_path.name}.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("备份缺少有效校验清单") from exc
    if manifest.get("database") != db_name:
        raise ValueError("备份来源数据库与恢复目标不一致")
    if manifest.get("sha256") != _sha256(source_path) or not _validate_dump(
        source_path
    ):
        raise ValueError("备份完整性校验失败")

    password = (
        settings.DB_PASSWORD if database_password is None else database_password
    )
    command = [
        settings.MYSQL_PATH,
        "--host", database_host or settings.DB_HOST,
        "--port", str(database_port or settings.DB_PORT),
        "--user", database_user or settings.DB_USER,
        "--default-character-set=utf8mb4",
        db_name,
    ]
    environment = os.environ.copy()
    environment["MYSQL_PWD"] = password
    with gzip.open(source_path, "rb") as stream:
        completed = runner(
            command,
            stdin=stream,
            stderr=subprocess.PIPE,
            env=environment,
            check=False,
        )
    if int(getattr(completed, "returncode", 1)) != 0:
        error = getattr(completed, "stderr", b"") or b""
        raise RuntimeError(
            "数据库恢复失败: "
            + error.decode("utf-8", errors="replace")[:500]
        )
    return {
        "status": "restored",
        "database": db_name,
        "path": str(source_path),
        "sha256": manifest["sha256"],
    }
