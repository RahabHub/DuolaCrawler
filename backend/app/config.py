"""
应用配置，从 .env 文件和环境变量中加载。
Author: Rahab
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 加载项目根目录下的 .env 文件
load_dotenv(Path(__file__).parent.parent / ".env")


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
        return (
            f"mysql+asyncmy://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
            f"?charset=utf8mb4"
        )

    @property
    def database_url_sync(self) -> str:
        """Alembic 迁移用的同步连接。"""
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
            f"?charset=utf8mb4"
        )

    # ========== Redis (Celery broker) ==========
    REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
    REDIS_DB: int = int(os.getenv("REDIS_DB", "0"))

    @property
    def celery_broker_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # ========== 爬虫 ==========
    CRAWL_INTERVAL_MINUTES: int = int(os.getenv("CRAWL_INTERVAL_MINUTES", "5"))
    SCHOOL_ID: int = 15  # 哆啦校圈中学校对应的 scId

    # ========== DeepSeek API ==========
    DEEPSEEK_API_KEY: str = os.getenv("API_KEY", "")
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

    # ========== 系统 ==========
    API_KEY: str = os.getenv("API_KEY", "duola-admin-key-change-me")
    DATA_RETENTION_DAYS: int = int(os.getenv("DATA_RETENTION_DAYS", "90"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
