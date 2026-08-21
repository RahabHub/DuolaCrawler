"""单机启动自动迁移测试。

Author: Rahab
"""

from app.services.startup import upgrade_database


def test_startup_upgrade_targets_current_alembic_head(monkeypatch):
    captured = {}

    def fake_upgrade(config, revision):
        captured["url"] = config.get_main_option("sqlalchemy.url")
        captured["revision"] = revision

    monkeypatch.setattr("app.services.startup.command.upgrade", fake_upgrade)

    upgrade_database(database_url="sqlite:///startup.db")

    assert captured == {
        "url": "sqlite:///startup.db",
        "revision": "head",
    }


def test_startup_upgrade_accepts_percent_encoded_credentials(monkeypatch):
    captured = {}
    database_url = (
        "mysql+pymysql://duolaManage:password%21@localhost:3306/duola"
        "?charset=utf8mb4"
    )

    def fake_upgrade(config, revision):
        captured["url"] = config.get_main_option("sqlalchemy.url")
        captured["revision"] = revision

    monkeypatch.setattr("app.services.startup.command.upgrade", fake_upgrade)

    upgrade_database(database_url=database_url)

    assert captured == {
        "url": database_url,
        "revision": "head",
    }
