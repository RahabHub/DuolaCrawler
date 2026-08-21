"""
应用配置，从 .env 文件和环境变量中加载。
Author: Rahab
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.engine import URL

# 加载项目根目录下的 .env 文件
load_dotenv(Path(__file__).parent.parent / ".env")


def alembic_option_value(value: str) -> str:
    """转义 ConfigParser 会解释的百分号，供 Alembic 配置使用。"""
    return value.replace("%", "%%")


class Settings:
    """全局配置，所有敏感信息从环境变量读取。"""

    # ========== 数据库 ==========
    DB_HOST: str = os.getenv("DATABASE_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DATABASE_PORT", "3306"))
    DB_NAME: str = os.getenv("DATABASE_NAME", "duola")
    DB_USER: str = os.getenv("DATABASE_USER", "root")
    DB_PASSWORD: str = os.getenv("DATABASE_PASSWORD", "")

    @property
    def database_url(self) -> str:
        return URL.create(
            "mysql+aiomysql",
            username=self.DB_USER,
            password=self.DB_PASSWORD,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query={"charset": "utf8mb4"},
        ).render_as_string(hide_password=False)

    @property
    def database_url_sync(self) -> str:
        """Alembic 迁移用的同步连接。"""
        return URL.create(
            "mysql+pymysql",
            username=self.DB_USER,
            password=self.DB_PASSWORD,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query={"charset": "utf8mb4"},
        ).render_as_string(hide_password=False)

    # ========== Redis (Celery broker) ==========
    REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
    REDIS_DB: int = int(os.getenv("REDIS_DB", "0"))
    CELERY_RESULT_DB: int = int(os.getenv("CELERY_RESULT_DB", "1"))

    @property
    def celery_broker_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def celery_result_backend(self) -> str:
        return (
            f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/"
            f"{self.CELERY_RESULT_DB}"
        )

    # ========== 爬虫 ==========
    CRAWL_INTERVAL_MINUTES: int = int(os.getenv("CRAWL_INTERVAL_MINUTES", "5"))
    SCHOOL_ID: int = 15  # 哆啦校圈中学校对应的 scId

    # ========== DeepSeek API ==========
    DEEPSEEK_API_KEY: str = os.getenv(
        "DEEPSEEK_API_KEY",
        os.getenv("API_KEY", ""),
    )
    DEEPSEEK_BASE_URL: str = os.getenv(
        "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
    )
    LLM_MODEL_SIMPLE: str = os.getenv("LLM_MODEL_SIMPLE", "deepseek-chat")
    LLM_MODEL_REASONING: str = os.getenv(
        "LLM_MODEL_REASONING", "deepseek-reasoner"
    )

    # ========== 邮件告警 ==========
    SMTP_HOST: str = os.getenv("MAIL_SEND_HOST", "")
    SMTP_PORT: int = int(os.getenv("MAIL_PORT", "465"))
    SMTP_USER: str = os.getenv("MAIL_USERNAME", "")
    SMTP_PASSWORD: str = os.getenv("MAIL_PASSWORD", "")
    ALERT_EMAIL_TO: str = os.getenv("ALERT_EMAIL_TO", "")
    ALERT_EMAIL_FROM: str = os.getenv("ALERT_EMAIL_FROM", "")
    FRONTEND_BASE_URL: str = os.getenv(
        "FRONTEND_BASE_URL",
        "http://localhost:5173",
    ).rstrip("/")
    AUTH_COOKIE_SECURE: bool = os.getenv(
        "AUTH_COOKIE_SECURE",
        "false",
    ).lower() in {"1", "true", "yes", "on"}

    # ========== 系统 ==========
    DATA_RETENTION_DAYS: int = int(os.getenv("DATA_RETENTION_DAYS", "90"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    BACKUP_DIR: str = os.getenv(
        "BACKUP_DIR",
        str(Path(__file__).parent.parent / "backups"),
    )
    BACKUP_RETENTION_DAYS: int = int(
        os.getenv("BACKUP_RETENTION_DAYS", "30")
    )
    BACKUP_MIN_COPIES: int = int(os.getenv("BACKUP_MIN_COPIES", "7"))
    MYSQLDUMP_PATH: str = os.getenv("MYSQLDUMP_PATH", "mysqldump")
    MYSQL_PATH: str = os.getenv("MYSQL_PATH", "mysql")


settings = Settings()
