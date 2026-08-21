"""
报告与系统管理模型。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    JSON,
    Float,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Report(Base):
    """每日简报与事件级周期报告。"""

    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_type = Column(
        String(20), nullable=False, comment="daily / weekly / monthly"
    )
    period_key = Column(
        String(30),
        nullable=True,
        comment="稳定周期标识，如 2026-W35 或 2026-08",
    )
    version = Column(Integer, default=1, nullable=False)
    content_format = Column(String(30), default="event_markdown", nullable=False)
    generation_status = Column(String(20), default="ready", nullable=False)
    period_start = Column(DateTime, nullable=False)
    period_end = Column(DateTime, nullable=False)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=True, comment="AI 摘要 (200 字以内)")
    full_content = Column(Text, nullable=True, comment="完整报告 Markdown")
    stats = Column(JSON, nullable=True, comment="统计数据快照")
    generated_at = Column(DateTime, default=datetime.now)
    email_sent = Column(Integer, default=0)

    deliveries = relationship(
        "ReportDelivery",
        back_populates="report",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_reports_period", "report_type", "period_start"),
        Index(
            "idx_reports_version",
            "report_type",
            "period_key",
            "version",
            unique=True,
        ),
    )


class ReportDelivery(Base):
    """一份报告对一个收件人的独立投递状态。"""

    __tablename__ = "report_deliveries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_id = Column(
        Integer,
        ForeignKey("reports.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    recipient_email = Column(String(200), nullable=False)
    status = Column(String(20), default="pending", nullable=False)
    attempt_count = Column(Integer, default=0, nullable=False)
    last_attempt_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    error_message = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False,
    )

    report = relationship("Report", back_populates="deliveries")
    recipient = relationship("User", lazy="selectin")

    __table_args__ = (
        UniqueConstraint(
            "report_id",
            "recipient_email",
            name="uq_report_delivery_recipient",
        ),
        Index("idx_report_delivery_status", "status", "last_attempt_at"),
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
