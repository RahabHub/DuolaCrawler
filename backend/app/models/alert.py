"""
告警规则与告警记录模型。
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
    Boolean,
    JSON,
)
from sqlalchemy.orm import relationship

from app.database import Base


class AlertRule(Base):
    """
    告警规则配置。
    支持多种规则类型: 关键词匹配、情感阈值、发帖量异常、LLM 分类。
    """

    __tablename__ = "alert_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, comment="规则名称")
    description = Column(Text, nullable=True)
    rule_type = Column(
        String(30), nullable=False,
        comment="keyword / sentiment / volume / llm_classified / composite"
    )
    severity = Column(
        String(20), nullable=False,
        comment="critical / high / medium / low"
    )
    config = Column(JSON, nullable=False, comment="规则参数 JSON")
    is_enabled = Column(Boolean, default=True)
    cooldown_minutes = Column(
        Integer, default=60, comment="同一规则连续触发的最小间隔 (分钟)"
    )
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    alerts = relationship("Alert", back_populates="rule")


class Alert(Base):
    """告警记录。"""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id"), nullable=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=True)
    title = Column(String(200), nullable=False, comment="告警标题")
    description = Column(Text, nullable=True, comment="告警详情")
    severity = Column(
        String(20), nullable=False,
        comment="critical / high / medium / low"
    )
    status = Column(
        String(20), default="new",
        comment="new / acknowledged / resolved / false_positive"
    )
    triggered_at = Column(DateTime, nullable=False)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by = Column(String(100), nullable=True)
    resolution_note = Column(Text, nullable=True)
    email_sent = Column(Boolean, default=False)
    email_sent_at = Column(DateTime, nullable=True)

    rule = relationship("AlertRule", back_populates="alerts")
    post = relationship("Post", lazy="selectin")

    __table_args__ = (
        Index("idx_alerts_status", "status"),
        Index("idx_alerts_severity", "severity"),
        Index("idx_alerts_triggered", "triggered_at"),
    )
