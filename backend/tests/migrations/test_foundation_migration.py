"""安全底座迁移测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.services.auth_tokens import digest_token


def test_foundation_migration_creates_secure_user_columns(tmp_path: Path):
    database_path = tmp_path / "empty.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")

    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    columns = {column["name"] for column in inspect(engine).get_columns("users")}
    assert {"token_hash", "token_prefix"}.issubset(columns)


def test_foundation_migration_backfills_and_clears_legacy_tokens(tmp_path: Path):
    database_path = tmp_path / "legacy.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64) NOT NULL UNIQUE,
                nickname VARCHAR(100),
                email VARCHAR(200),
                role VARCHAR(20),
                is_active BOOLEAN,
                created_by INTEGER,
                created_at DATETIME,
                updated_at DATETIME
            )
        """))
        connection.execute(
            text("INSERT INTO users (token, role, is_active) VALUES (:token, 'admin', 1)"),
            {"token": "legacy-admin-token"},
        )

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT token, token_hash, token_prefix FROM users")
        ).mappings().one()
    assert row["token"] is None
    assert row["token_hash"] == digest_token("legacy-admin-token")
    assert row["token_prefix"] == "legacy-a..."


def test_foundation_migration_adds_comment_checkpoints_to_existing_posts(
    tmp_path: Path,
):
    database_path = tmp_path / "legacy-posts.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE posts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                createtime DATETIME NOT NULL,
                commentsum INTEGER
            )
        """))

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    columns = {
        column["name"] for column in inspect(engine).get_columns("posts")
    }
    assert {
        "remote_comment_count",
        "comments_last_checked_at",
        "comments_last_reconciled_at",
    }.issubset(columns)


def test_report_delivery_migration_upgrades_existing_reports(tmp_path: Path):
    database_path = tmp_path / "legacy-reports.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_type VARCHAR(20) NOT NULL,
                period_start DATETIME NOT NULL,
                period_end DATETIME NOT NULL,
                title VARCHAR(200) NOT NULL,
                email_sent INTEGER
            )
        """))

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    report_columns = {
        column["name"] for column in inspector.get_columns("reports")
    }
    assert {
        "period_key",
        "version",
        "content_format",
        "generation_status",
    }.issubset(report_columns)
    assert "report_deliveries" in inspector.get_table_names()


def test_conversation_migration_adds_event_memory_and_message_metadata(
    tmp_path: Path,
):
    database_path = tmp_path / "legacy-conversations.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title VARCHAR(200),
                created_at DATETIME,
                updated_at DATETIME
            )
        """))
        connection.execute(text("""
            CREATE TABLE conversation_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role VARCHAR(20) NOT NULL,
                content TEXT NOT NULL,
                created_at DATETIME
            )
        """))

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    conversation_columns = {
        column["name"] for column in inspector.get_columns("conversations")
    }
    message_columns = {
        column["name"]
        for column in inspector.get_columns("conversation_messages")
    }
    assert {"event_id", "context_summary"}.issubset(conversation_columns)
    assert "extra_data" in message_columns


def test_report_subscription_migration_enables_existing_users_by_default(
    tmp_path: Path,
):
    database_path = tmp_path / "legacy-users.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            INSERT INTO users (token, role)
            VALUES ('legacy-user-token', 'analyst')
        """))

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("users")}
    assert {
        "daily_report_enabled",
        "weekly_report_enabled",
        "monthly_report_enabled",
    }.issubset(columns)
    with engine.connect() as connection:
        preferences = connection.execute(text("""
            SELECT daily_report_enabled,
                   weekly_report_enabled,
                   monthly_report_enabled
            FROM users
        """)).mappings().one()
    assert preferences == {
        "daily_report_enabled": 1,
        "weekly_report_enabled": 1,
        "monthly_report_enabled": 1,
    }


def test_comment_thread_migration_adds_relationship_and_backfill_fields(
    tmp_path: Path,
):
    database_path = tmp_path / "legacy-comments.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE posts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                createtime DATETIME NOT NULL,
                commentsum INTEGER
            )
        """))
        connection.execute(text("""
            CREATE TABLE comments (
                id INTEGER PRIMARY KEY,
                post_id INTEGER NOT NULL,
                user_id INTEGER,
                name TEXT NOT NULL,
                username VARCHAR(100),
                createtime DATETIME
            )
        """))

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    inspector = inspect(engine)
    post_columns = {
        column["name"] for column in inspector.get_columns("posts")
    }
    comment_columns = {
        column["name"] for column in inspector.get_columns("comments")
    }
    assert {
        "comment_structure_cursor",
        "comment_structure_synced_at",
    }.issubset(post_columns)
    assert {
        "root_comment_id",
        "reply_to_user_id",
        "reply_to_username",
    }.issubset(comment_columns)


def test_attention_reanalysis_migration_only_resets_recent_active_posts(
    tmp_path: Path,
):
    database_path = tmp_path / "attention-reanalysis.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    now = datetime.now()
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE posts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                createtime DATETIME NOT NULL,
                commentsum INTEGER,
                sharenum INTEGER,
                hot FLOAT,
                is_deleted BOOLEAN,
                ai_analyzed_at DATETIME
            )
        """))
        connection.execute(text("""
            INSERT INTO posts (
                id, user_id, name, createtime, commentsum, sharenum,
                hot, is_deleted, ai_analyzed_at
            ) VALUES
                (1, 1, '高互动争议', :recent, 18, 18, 4047, 0, :analyzed),
                (2, 2, '普通帖子', :recent, 1, 0, 100, 0, :analyzed),
                (3, 3, '过期热帖', :old, 30, 20, 5000, 0, :analyzed)
        """), {
            "recent": now - timedelta(days=2),
            "old": now - timedelta(days=40),
            "analyzed": now - timedelta(days=1),
        })

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, ai_analyzed_at FROM posts ORDER BY id"
        )).mappings().all()
    assert rows[0]["ai_analyzed_at"] is None
    assert rows[1]["ai_analyzed_at"] is not None
    assert rows[2]["ai_analyzed_at"] is not None


def test_risk_separation_migration_only_resets_normal_information_posts(
    tmp_path: Path,
):
    database_path = tmp_path / "risk-separation.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    now = datetime.now()
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token VARCHAR(64),
                role VARCHAR(20)
            )
        """))
        connection.execute(text("""
            CREATE TABLE posts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                createtime DATETIME NOT NULL,
                commentsum INTEGER,
                sharenum INTEGER,
                hot FLOAT,
                is_deleted BOOLEAN,
                sentiment_label VARCHAR(20),
                risk_level VARCHAR(20),
                risk_categories JSON,
                ai_analyzed_at DATETIME
            )
        """))
        connection.execute(text("""
            INSERT INTO posts (
                id, user_id, name, createtime, commentsum, sharenum, hot,
                is_deleted, sentiment_label, risk_level, risk_categories,
                ai_analyzed_at
            ) VALUES
                (11, 1, '瑞幸开店', :recent, 1, 0, 100, 0,
                 'positive', 'high', '["normal"]', :analyzed),
                (12, 2, '人身安全风险', :recent, 1, 0, 100, 0,
                 'urgent', 'high', '["safety"]', :analyzed),
                (13, 3, '很久以前的普通信息', :old, 1, 0, 100, 0,
                 'neutral', 'high', '["normal"]', :analyzed)
        """), {
            "recent": now - timedelta(days=2),
            "old": now - timedelta(days=60),
            "analyzed": now - timedelta(days=1),
        })

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")

    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, ai_analyzed_at FROM posts ORDER BY id"
        )).mappings().all()
    assert rows[0]["ai_analyzed_at"] is None
    assert rows[1]["ai_analyzed_at"] is not None
    assert rows[2]["ai_analyzed_at"] is not None
