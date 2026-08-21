"""单机数据库备份、校验与恢复保护测试。

Author: Rahab
"""

import gzip
import os
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.backups import (
    create_database_backup,
    inspect_backup_health,
    prune_database_backups,
    restore_database_backup,
)


def test_database_backup_is_atomic_verified_and_reported_healthy(tmp_path: Path):
    now = datetime(2026, 8, 21, 3, 30)
    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs["env"]))
        kwargs["stdout"].write(b"-- MySQL dump\nCREATE TABLE posts (id INT);\n")
        return SimpleNamespace(returncode=0, stderr=b"")

    result = create_database_backup(
        backup_dir=tmp_path,
        database_name="duola",
        database_host="127.0.0.1",
        database_port=3306,
        database_user="root",
        database_password="secret",
        now=now,
        runner=fake_runner,
    )

    backup_path = Path(result["path"])
    assert backup_path.suffixes[-2:] == [".sql", ".gz"]
    assert backup_path.exists()
    assert not list(tmp_path.glob("*.partial"))
    assert calls[0][1]["MYSQL_PWD"] == "secret"
    assert "secret" not in " ".join(calls[0][0])
    with gzip.open(backup_path, "rt", encoding="utf-8") as stream:
        assert "CREATE TABLE posts" in stream.read()

    health = inspect_backup_health(tmp_path, now=now)
    assert health["status"] == "healthy"
    assert health["verified"] is True
    assert health["latest_backup_at"] == now.isoformat()


def test_database_backup_compresses_output_written_through_file_descriptor(
    tmp_path: Path,
):
    """真实子进程按文件句柄写入时，产物仍必须是有效的 gzip 文件。"""

    def descriptor_runner(command, **kwargs):
        os.write(
            kwargs["stdout"].fileno(),
            b"-- MySQL dump\nCREATE TABLE events (id INT);\n",
        )
        return SimpleNamespace(returncode=0, stderr=b"")

    result = create_database_backup(
        backup_dir=tmp_path,
        database_name="duola",
        database_password="secret",
        now=datetime(2026, 8, 21, 3, 31),
        runner=descriptor_runner,
    )

    with gzip.open(result["path"], "rt", encoding="utf-8") as stream:
        assert "CREATE TABLE events" in stream.read()


def test_backup_retention_keeps_recent_and_minimum_copies(tmp_path: Path):
    now = datetime(2026, 8, 21, 4)
    for days_ago in (60, 50, 40, 2, 1):
        created_at = now - timedelta(days=days_ago)
        name = f"duola-{created_at.strftime('%Y%m%d-%H%M%S')}.sql.gz"
        (tmp_path / name).write_bytes(b"backup")
        (tmp_path / f"{name}.json").write_text(
            f'{{"created_at": "{created_at.isoformat()}"}}',
            encoding="utf-8",
        )

    outcome = prune_database_backups(
        tmp_path,
        now=now,
        retention_days=30,
        minimum_copies=2,
    )

    assert outcome == {"removed": 3, "retained": 2}
    assert len(list(tmp_path.glob("*.sql.gz"))) == 2


def test_restore_requires_database_name_confirmation_and_verified_backup(
    tmp_path: Path,
):
    def fake_dump(command, **kwargs):
        kwargs["stdout"].write(b"-- MySQL dump\nCREATE TABLE posts (id INT);\n")
        return SimpleNamespace(returncode=0, stderr=b"")

    backup = create_database_backup(
        backup_dir=tmp_path,
        database_name="duola",
        database_password="secret",
        now=datetime(2026, 8, 21, 3, 30),
        runner=fake_dump,
    )
    restore_calls = []

    def fake_restore(command, **kwargs):
        restore_calls.append((command, kwargs["stdin"].read(), kwargs["env"]))
        return SimpleNamespace(returncode=0, stderr=b"")

    with pytest.raises(ValueError, match="数据库名称"):
        restore_database_backup(
            backup["path"],
            confirm_database_name="wrong",
            database_name="duola",
            runner=fake_restore,
        )

    result = restore_database_backup(
        backup["path"],
        confirm_database_name="duola",
        database_name="duola",
        database_password="secret",
        runner=fake_restore,
    )

    assert result["status"] == "restored"
    assert restore_calls[0][0][-1] == "duola"
    assert b"CREATE TABLE posts" in restore_calls[0][1]
    assert restore_calls[0][2]["MYSQL_PWD"] == "secret"
    assert "secret" not in " ".join(restore_calls[0][0])
