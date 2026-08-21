"""连接配置安全回归测试。

Author: Rahab
"""

from alembic.config import Config
from sqlalchemy.engine import make_url

from app.config import Settings, alembic_option_value


def test_database_urls_escape_credentials_with_reserved_characters():
    settings = Settings()
    settings.DB_HOST = "database.internal"
    settings.DB_PORT = 3307
    settings.DB_NAME = "duola"
    settings.DB_USER = "user@school"
    settings.DB_PASSWORD = "p@ss:/?#[]"

    async_url = make_url(settings.database_url)
    sync_url = make_url(settings.database_url_sync)

    assert async_url.drivername == "mysql+aiomysql"
    assert sync_url.drivername == "mysql+pymysql"
    assert async_url.username == "user@school"
    assert async_url.password == "p@ss:/?#[]"
    assert sync_url.username == "user@school"
    assert sync_url.password == "p@ss:/?#[]"
    assert async_url.host == "database.internal"
    assert async_url.port == 3307


def test_alembic_accepts_percent_encoded_database_passwords():
    settings = Settings()
    settings.DB_PASSWORD = "password!with%sign"
    config = Config()

    config.set_main_option(
        "sqlalchemy.url",
        alembic_option_value(settings.database_url_sync),
    )

    parsed_url = make_url(config.get_main_option("sqlalchemy.url"))
    assert parsed_url.password == "password!with%sign"
