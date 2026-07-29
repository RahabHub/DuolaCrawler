"""
报告与系统管理模型。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    Text,
    JSON,
    Float,
)

from app.database import Base


class Report(Base):
    """AI 生成的周报/月报。"""

    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_type = Column(
        String(20), nullable=False, comment="weekly / monthly"
    )
    period_start = Column(DateTime, nullable=False)
    period_end = Column(DateTime, nullable=False)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=True, comment="AI 摘要 (200 字以内)")
    full_content = Column(Text, nullable=True, comment="完整报告 Markdown")
    stats = Column(JSON, nullable=True, comment="统计数据快照")
    generated_at = Column(DateTime, default=datetime.now)
    email_sent = Column(Integer, default=0)

    __table_args__ = (
        Index("idx_reports_period", "report_type", "period_start"),
    )


class HourlyTrend(Base):
    """每小时聚合统计，预计算后供看板快速查询。"""

    __tablename__ = "hourly_trends"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hour_bucket = Column(DateTime, nullable=False, comment="整点时间")
    post_count = Column(Integer, default=0)
    xinke_post_count = Column(Integer, default=0, comment="信科院相关帖子数")
    comment_count = Column(Integer, default=0)
    avg_sentiment_score = Column(Float, nullable=True)
    positive_count = Column(Integer, default=0)
    negative_count = Column(Integer, default=0)
    neutral_count = Column(Integer, default=0)
    urgent_count = Column(Integer, default=0)
    topic_distribution = Column(JSON, nullable=True)
    alert_count = Column(Integer, default=0)
    hot_score_sum = Column(Float, default=0)

    __table_args__ = (
        Index("idx_hourly_bucket", "hour_bucket", unique=True),
    )


class CrawlLog(Base):
    """爬取执行日志。"""

    __tablename__ = "crawl_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    crawl_type = Column(
        String(30), nullable=False,
        comment="posts / comments / topics / hot_ranking / full_sync"
    )
    status = Column(
        String(20), nullable=False,
        comment="running / success / failed / partial"
    )
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    items_processed = Column(Integer, default=0)
    items_new = Column(Integer, default=0)
    items_updated = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)

    __table_args__ = (
        Index("idx_crawl_logs_type_time", "crawl_type", "started_at"),
    )


class AdminConfig(Base):
    """系统配置项，运行时可从管理后台修改。"""

    __tablename__ = "admin_config"

    id = Column(Integer, primary_key=True, autoincrement=True)
    config_key = Column(String(100), unique=True, nullable=False)
    config_value = Column(Text, nullable=False)
    description = Column(String(500), nullable=True)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
